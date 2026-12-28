"""Who looks up names for the whole system.

Quad9 unless the user chooses otherwise (10-bi-os.conf); or the user's own profile at NextDNS.
Both only over TLS, and neither falls back to anyone else. Free and paid NextDNS accounts work
the same: the profile ID is all it takes, never the account's password or an API key.
"""
import json
import re
import secrets
import subprocess
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

# After 10-bi-os.conf, which it overrules; before 90-bi-portal.conf, which overrules it.
CONF = Path("/etc/systemd/resolved.conf.d/50-bi-dns.conf")
SERVERS = ("45.90.28.0", "2a07:a8c0::", "45.90.30.0", "2a07:a8c1::")
ID = r"[0-9a-z]{4,20}"
FORMS = (rf"({ID})", rf"(?:[\w-]+-)?({ID})\.dns\.nextdns\.io", rf"(?:https://)?dns\.nextdns\.io/({ID})(?:/[^\s#]*)?",
         rf"(?:https://)?my\.nextdns\.io/({ID})(?:/[\w/-]*)?")
ROOT_HELPER = "/usr/lib/bi-os/bi-dns-root"
Choice = tuple[str, str]  # profile, device name


class Refused(Exception):
    """What was typed cannot be used; the message is for the user."""


def profile(typed: str) -> str:
    """The profile ID, out of anything one may have copied from my.nextdns.io."""
    text = typed.strip()
    for form in FORMS:
        if found := re.fullmatch(form, text, re.I):
            return found[1].lower()
    raise Refused("That is not a NextDNS profile ID. It is the short code, such as abc123, under Setup at my.nextdns.io.")


def device(name: str) -> str:
    """The computer's name as NextDNS takes it: plain letters, with two dashes for a space."""
    plain = unicodedata.normalize("NFKD", name.replace("đ", "d").replace("Đ", "D")).encode("ascii", "ignore").decode()
    return "--".join(re.sub(r"[^A-Za-z0-9 -]", "", plain).split())


def host(profile: str, device: str = "") -> str:
    room = 63 - len(profile) - 1  # one part of a name cannot be longer
    return f"{device[:room].rstrip('-') + '-' if device else ''}{profile}.dns.nextdns.io"


def write(file: Path, profile_id: str, device_name: str = "") -> None:
    name = host(profile(profile_id), device(device_name.replace("--", " ")))
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("# Made by bi-dns. The empty line takes back the servers of 10-bi-os.conf.\n[Resolve]\nDNS=\n"
                    f"DNS={' '.join(f'{server}#{name}' for server in SERVERS)}\n")
    file.chmod(0o644)


def clear(file: Path) -> None:
    file.unlink(missing_ok=True)


def current(file: Path = CONF) -> Choice | None:
    """The NextDNS profile in use, or None for Quad9."""
    try:
        found = re.search(rf"#(?:([\w-]+)-)?({ID})\.dns\.nextdns\.io", file.read_text())
    except OSError:
        return None
    return (found[2], found[1] or "") if found else None


def check(profile_id: str, get: Callable[[str], str | None]) -> str:
    """Ask NextDNS which profile looked this very name up: "ok", "other", or "none" for no answer."""
    answer = get(f"https://{secrets.token_hex(8)}-{profile_id}.test.nextdns.io/")
    try:
        return "ok" if json.loads(answer or "")["status"] == "ok" else "other"
    except (ValueError, KeyError, TypeError):
        return "none"


def switch(wanted: Choice | None, before: Choice | None, apply: Callable, check: Callable, tell: Callable, ask: Callable) -> bool:
    if not apply(wanted):
        return False
    if wanted is None:
        tell("Names are looked up by Quad9 again, encrypted.")
        return True
    result = check(wanted[0])
    if result == "ok":
        tell(f"Names are now looked up by NextDNS, encrypted, with profile {wanted[0]}.\n\n"
             "What it blocks and what it logs is up to your settings at my.nextdns.io.")
        return True
    problem = (f"NextDNS answers, but not with profile {wanted[0]}. Is the profile ID right? A VPN with its own DNS has this effect too."
               if result == "other" else
               "NextDNS did not answer. Either there is no connection right now, or this network blocks encrypted DNS.")
    if ask(f"{problem}\n\nKeep NextDNS anyway?"):
        return True
    apply(before)
    return False


# --- the real world ------------------------------------------------------------
def _get(url: str) -> str | None:
    for _ in range(3):  # the lookup service has only just started again
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "bi-os"}), timeout=5) as answer:
                return answer.read(10_000).decode("utf-8", "replace")
        except (urllib.error.URLError, OSError):
            continue
    return None


def _apply(wanted: Choice | None) -> bool:
    words = ["nextdns", *wanted] if wanted else ["quad9"]
    return subprocess.run(["pkexec", ROOT_HELPER, *words]).returncode == 0


def _dialog(*args: str) -> bool:
    return subprocess.run(["/usr/lib/bi-os/bi-dialog", "--desktopfile", "bi-dns", "--title", "DNS", *args]).returncode == 0


def describe(now: Choice | None) -> str:
    return f"nextdns: profile {now[0]}{f', as {now[1]}' if now[1] else ''}" if now else "quad9"


def main() -> int:
    words = sys.argv[1:]
    before = current()
    try:
        if words == ["status"]:
            print(describe(before))
            return 0
        if words == ["quad9"]:
            wanted = None
        elif words[:1] == ["nextdns"] and len(words) in (2, 3):
            wanted = profile(words[1]), device("".join(words[2:]))
        elif words:
            print("usage: bi-dns [status | quad9 | nextdns PROFILE [NAME OF THIS COMPUTER]]", file=sys.stderr)
            return 2
        else:
            from .window import choose  # needs a screen
            if (answer := choose(before)) is None:
                return 0
            wanted = answer[0]
            done = switch(wanted, before, _apply, lambda p: check(p, _get), lambda text: _dialog("--msgbox", text),
                          lambda text: _dialog("--yes-label", "Keep NextDNS", "--no-label", "Go back", "--warningyesno", text))
            return 0 if done else 1
        done = switch(wanted, before, _apply, lambda p: check(p, _get), print,
                      lambda text: input(f"{text} [y/N] ").strip().lower() in ("y", "yes"))
        return 0 if done else 1
    except Refused as error:
        print(error, file=sys.stderr)
        return 2


def main_root() -> int:
    """bi-dns-root quad9 | nextdns PROFILE DEVICE"""
    words = sys.argv[1:]
    try:
        if words == ["quad9"]:
            clear(CONF)
        elif words[:1] == ["nextdns"] and len(words) == 3:
            write(CONF, words[1], words[2])
        else:
            return 2
    except Refused as error:
        print(error, file=sys.stderr)
        return 2
    return subprocess.run(["systemctl", "restart", "systemd-resolved.service"]).returncode
