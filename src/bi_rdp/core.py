"""Remote desktop: who may connect, and where to.

The server itself is lamco-rdp-server, a program of the user's own session. It asks for the
password of this account. Two things keep strangers out besides: ufw lets nobody in but the
networks below, and bi-rdp-ready does not let the server start in an account without a password,
which is what a session in memory has.
"""
import ipaddress
import json
import os
import pwd
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

MODE = Path("/etc/ufw/bi-rdp")  # among the firewall's settings, which the vault keeps
PORT = "3389"
# Signing in by itself at the start, and the lock that has to come with it.
LOGIN = Path("/etc/sddm.conf.d/bi-rdp-startup.conf")
LOCK = Path("/etc/xdg/kscreenlockerrc")
OURS = "# Written by bi-rdp: see \"Remote desktop\" in the menu.\n"
SERVICE = "app-io.lamco.rdp-server.service"
ROOT_HELPER = "/usr/lib/bi-os/bi-rdp-root"
MODES = {
    "lan": "My local network and Tailscale",
    "tailscale": "Only my devices in Tailscale",
    "off": "Nobody",
}
# Addresses that are only used inside a network, never on the internet.
LAN = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fe80::/10", "fc00::/7")
TAILNET = ("allow", "in", "on", "tailscale0", "to", "any", "port", PORT, "proto", "tcp")
# What the server says about itself (its property Status), in our words.
STATES = {"open": "open", "blocked": "closed after too many wrong passwords, until you start it again", "stopped": "not running"}


def rules(mode: str) -> list[tuple[str, ...]]:
    from_lan = [("allow", "from", net, "to", "any", "port", PORT, "proto", "tcp") for net in LAN]
    return {"lan": [TAILNET, *from_lan], "tailscale": [TAILNET], "off": []}[mode]


def current(file: Path = MODE) -> str:
    try:
        mode = file.read_text().strip()
    except OSError:
        return "off"
    return mode if mode in MODES else "off"


def switch(mode: str, run: Callable, file: Path = MODE, ipv6: bool = True) -> None:
    if mode not in MODES:
        raise ValueError(f"unknown choice: {mode}")
    # Without IPv6 in the kernel ufw refuses such rules, and nobody can come that way.
    possible = [words for words in rules("lan") if ipv6 or not any("::" in word for word in words)]
    for words in possible:
        if words not in rules(mode):
            run("ufw", "delete", *words)
    for words in possible:
        if words in rules(mode):
            run("ufw", *words, "comment", "bi-rdp")
    file.write_text(mode + "\n")
    file.chmod(0o644)


def startup(on: bool, user: str, login: Path = LOGIN, lock: Path = LOCK) -> None:
    """The server is part of the user's session, so there has to be one before anybody can connect.
    Never the one file without the other: whoever is in the room would find an open desktop."""
    ours = lock.exists() and lock.read_text().startswith(OURS)
    if not on:
        login.unlink(missing_ok=True)
        if ours:
            lock.unlink()
        return
    if lock.exists() and not ours:
        raise FileExistsError(f"{lock} has settings of somebody else")
    # [$i]: the settings in the user's home do not count.
    for file, text in ((lock, "[Daemon]\nLockOnStart[$i]=true\n"), (login, f"[Autologin]\nUser={user}\nSession=plasma.desktop\n")):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(OURS + text)
        file.chmod(0o644)


def encrypted(types: str) -> bool:
    """From "lsblk -s": what the disk with the system on it is made of."""
    return "crypt" in types.split()


def state(status: str) -> str:
    return {"": "stopped", "login-disabled": "blocked"}.get(status, "open")


def blank(user: str, shadow: Path = Path("/etc/shadow")) -> bool:
    """Has this account no password at all? An empty one counts as none, which a session in memory has."""
    for line in shadow.read_text().splitlines():
        name, secret, *_ = line.split(":")
        if name == user:
            return secret in ("", "!", "!!", "*", "!*", "U6aMy0wojraho")
    return False


def addresses(listed: str) -> dict[str, list[str]]:
    """What to type on the other computer, from "ip -json address"."""
    found: dict[str, list[str]] = {"lan": [], "tailscale": []}
    for link in json.loads(listed or "[]"):
        name = link["ifname"]
        if "LOWER_UP" not in link["flags"] or name == "lo" or name.startswith(("docker", "br-", "veth", "virbr")):
            continue
        for address in (a["local"] for a in link["addr_info"] if a["family"] == "inet"):
            if name == "tailscale0":
                found["tailscale"].append(address)
            elif any(ipaddress.ip_address(address) in ipaddress.ip_network(net) for net in LAN[:3]):
                found["lan"].append(address)
    return found


# --- the real world ------------------------------------------------------------
def here() -> dict[str, list[str]]:
    return addresses(subprocess.run(["ip", "-json", "address"], capture_output=True, text=True).stdout)


def has_password() -> bool:
    return subprocess.run(["/usr/lib/bi-os/bi-rdp-ready", "password"]).returncode == 0


def now() -> str:
    if subprocess.run(["systemctl", "--user", "--quiet", "is-active", SERVICE]).returncode:
        return "stopped"
    asked = subprocess.run(["busctl", "--user", "get-property", "io.lamco.RdpServer", "/io/lamco/RdpServer", "io.lamco.RdpServer.Manager", "Status"], capture_output=True, text=True)
    return state(asked.stdout.strip().removeprefix("s ").strip('"') or "starting")


def in_memory() -> bool:
    return "boot=casper" in Path("/proc/cmdline").read_text().split()


def disk_is_encrypted() -> bool:
    disk = subprocess.run(["findmnt", "-nro", "SOURCE", "/"], capture_output=True, text=True).stdout.strip()
    return bool(disk) and encrypted(subprocess.run(["lsblk", "-snro", "TYPE", disk], capture_output=True, text=True).stdout)


def set_startup(on: bool) -> bool:
    return subprocess.run(["pkexec", ROOT_HELPER, "startup", "on" if on else "off"]).returncode == 0


def apply(mode: str) -> bool:
    if subprocess.run(["pkexec", ROOT_HELPER, mode]).returncode:
        return False
    start(mode)
    return True


def start(mode: str) -> None:
    subprocess.run(["systemctl", "--user", "reset-failed", SERVICE], capture_output=True)
    subprocess.run(["systemctl", "--user", "stop" if mode == "off" else "restart", SERVICE])


def _dialog(*args: str) -> str | None:
    done = subprocess.run(["/usr/lib/bi-os/bi-dialog", "--desktopfile", "bi-rdp", "--title", "Remote desktop", *args], stdout=subprocess.PIPE, text=True)
    return done.stdout.rstrip("\n") if done.returncode == 0 else None


def choose_password() -> bool:
    password = _dialog("--newpassword", "This account has no password, so remote desktop stays closed.\n\n"
                       "Choose one, at least 8 characters. It also unlocks the screen from now on"
                       + (", until you shut down." if Path("/run/bi-vault/status.json").exists() else "."))
    if password is None:
        return False
    if len(password) < 8:
        _dialog("--sorry", "That is shorter than 8 characters. Nothing was changed.")
        return False
    return subprocess.run(["pkexec", ROOT_HELPER, "password"], input=password + "\n", text=True).returncode == 0


def report() -> str:
    mode, where = current(), here()
    lines = [f"{mode}: {MODES[mode]}"]
    if mode != "off" and not has_password():
        lines.append("closed: this account has no password")
    elif mode != "off":
        reach = (where["lan"] if mode == "lan" else []) + where["tailscale"]
        lines.append(f"{STATES[now()]}: {' or '.join(reach) or 'no network'}, as {pwd.getpwuid(os.getuid()).pw_name}")
    if mode != "off" and not in_memory():
        lines.append("after a restart: " + ("within reach at once" if LOGIN.exists() else "once somebody has signed in here"))
    return "\n".join(lines)


def main() -> int:
    words = sys.argv[1:]
    if words == ["status"]:
        print(report())
        return 0
    if words in (["startup", "on"], ["startup", "off"]):
        return 0 if set_startup(words[1] == "on") else 1
    if len(words) > 1 or words and words[0] not in MODES:
        print(f"usage: bi-rdp [status|{'|'.join(MODES)}|startup on|startup off]", file=sys.stderr)
        return 2
    if words:
        return 0 if apply(words[0]) else 1
    from .window import choose  # needs a screen
    while True:
        password = has_password()
        at_start = LOGIN.exists() if password and not in_memory() else None  # None: there is no such choice
        answer = choose(current(), here(), password, now(), at_start, at_start is not None and disk_is_encrypted())
        if not answer:
            return 0
        picked, wanted = answer
        if picked == "password":
            if choose_password():
                apply(current())
            continue
        done = True
        if picked != current():
            done = apply(picked)
        elif wanted == at_start:  # "Start again": who may connect stays the same
            start(picked)
        if done and picked != "off" and wanted != at_start:
            done = set_startup(wanted)
        return 0 if done else 1


def main_root() -> int:
    """bi-rdp-root lan|tailscale|off, startup on|off, or password with the new one on standard input"""
    words = sys.argv[1:]
    if os.geteuid() != 0 or not words:
        return 2
    user = pwd.getpwuid(int(os.environ.get("PKEXEC_UID") or os.environ.get("SUDO_UID") or 0)).pw_name
    if words[0] == "startup":
        if words[1:] not in (["on"], ["off"]):
            return 2
        # The lock would open for anybody without a password. In memory it signs in by itself anyway.
        if words[1] == "on" and (user == "root" or blank(user) or in_memory() or current(MODE) == "off"):
            print("Not possible here.", file=sys.stderr)
            return 1
        try:
            startup(words[1] == "on", user, LOGIN, LOCK)
        except OSError as error:
            print(error, file=sys.stderr)
            return 1
        return 0
    if len(words) != 1:
        return 2
    if words == ["password"]:
        password = sys.stdin.readline().rstrip("\n")
        if user == "root" or len(password) < 8:
            return 2
        if not blank(user):  # only passwd changes one, and asks for the old one first
            print("This account has a password already.", file=sys.stderr)
            return 1
        return subprocess.run(["chpasswd"], input=f"{user}:{password}\n", text=True).returncode
    if words[0] not in MODES:
        return 2
    try:
        switch(words[0], lambda *command: subprocess.run(command, stdout=subprocess.DEVNULL, check=True), ipv6=Path("/proc/sys/net/ipv6").exists())
    except subprocess.CalledProcessError as error:
        print(f"The firewall did not take it: {error}", file=sys.stderr)
        return 1
    if words[0] == "off":
        startup(False, user, LOGIN, LOCK)
    return 0
