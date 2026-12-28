"""Open the vault while the computer starts, and watch it while it is open."""
import json
import os
import re
import subprocess
import sys
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path

from . import device
from .items import Item, load_items
from .mounts import Mount, plan_mounts
from .seed import seed, sync_presets
from .state import load_enabled

PROMPT = "Open vault? Password (leave blank for a clean session):"
LOST = ("Vault disconnected", "Changes are no longer being saved. Save your work somewhere else, then restart.")


def live_user(conf: Path = Path("/etc/casper.conf")) -> str:
    """The account that casper makes for the session."""
    try:
        return re.search(r'^export USERNAME="([a-z][a-z0-9_-]*)"$', conf.read_text(), re.M)[1]
    except (OSError, TypeError):
        return "bi"


@dataclass(frozen=True)
class System:
    """The places in the running system that the vault touches."""
    state: Path = Path("/run/bi-vault")
    items: Path = Path("/usr/share/bi-os/vault-items.toml")
    image: Path = Path("/rofs")  # the read-only image under the live session
    home: Path = field(default_factory=lambda: Path("/home", live_user()))
    owner: tuple[int, int] = (1000, 1000)
    user: str = field(default_factory=live_user)
    # The scrambled password that the owner has built into the image with account.sh, if any.
    password: Path = Path("/etc/bi-os/account")
    # What lets the live user become root without a password: written by casper...
    passwordless: tuple[Path, ...] = (
        Path("/etc/sudoers.d/casper"),
        Path("/var/lib/polkit-1/localauthority/10-vendor.d/10-live-cd.pkla"),
    )
    # ...and by us, because polkit no longer reads casper's file.
    live_rule: Path = Path("/run/polkit-1/rules.d/40-bi-live.rules")
    cmdline: Path = Path("/proc/cmdline")

    @property
    def data(self) -> Path:
        return self.state / "data"


def use_own_password(system: System, runner) -> None:
    """An account with a password from the start is asked for it, like any other."""
    try:
        runner.run(["chpasswd", "-e"], input=f"{system.user}:{system.password.read_text().strip()}\n")
    except Exception as error:  # then nobody may be asked for it either
        print(f"bi-vault: could not set the password of this account: {error}", file=sys.stderr)
        return
    ask_for_passwords(system)


def ask_for_passwords(system: System) -> None:
    for path in (*system.passwordless, system.live_rule):
        path.unlink(missing_ok=True)


LIVE_RULE = """// A clean live session has no password, so do not ask for one.
polkit.addRule(function(action, subject) {{
    if (subject.user == "{user}" && subject.local && subject.active) return polkit.Result.YES;
}});
"""


def write_status(system: System, state: str, partition=None, items=(), error: str | None = None) -> None:
    system.state.mkdir(parents=True, exist_ok=True)
    temp = system.state / ".status.tmp"
    temp.write_text(json.dumps({"state": state, "device": str(partition) if partition else None,
                                "items": list(items), "error": error}))
    temp.chmod(0o644)
    os.rename(temp, system.state / "status.json")


def read_status(system: System) -> dict:
    try:
        return json.loads((system.state / "status.json").read_text())
    except FileNotFoundError:
        return {"state": "none", "device": None, "items": [], "error": None}


def _make_folder(system: System, path: Path, user_owned: bool) -> None:
    if path.exists():
        return
    _make_folder(system, path.parent, user_owned)
    path.mkdir(mode=0o700 if user_owned else 0o755)
    if user_owned:
        os.chown(path, *system.owner)


def attach(system: System, runner, item: Item, mount: Mount) -> None:
    """Make one folder of the running system live in the vault."""
    _make_folder(system, mount.target, mount.user_owned)
    seed(mount.target, mount.source)
    if item.presets:
        shipped = system.image / str(mount.target)[1:]
        record = mount.source.parent / f"presets-{mount.source.name}.json"
        try:
            sync_presets(shipped if shipped.is_dir() else mount.target, mount.source, item.presets, record)
        except OSError as error:  # yesterday's shipped rules are better than a vault that stays shut
            print(f"bi-vault: could not update the shipped files of {item.id}: {error}", file=sys.stderr)
    runner.run(["mount", "--bind", mount.source, mount.target])


def attach_all(system: System, runner, items: list[Item], enabled: dict[str, bool]) -> list[Mount]:
    """Attach every enabled item, or none."""
    by_id = {item.id: item for item in items}
    done: list[Mount] = []
    try:
        for mount in plan_mounts(items, enabled, system.data, system.home):
            attach(system, runner, by_id[mount.item], mount)
            done.append(mount)
    except BaseException:
        detach(runner, done)
        raise
    return done


def detach(runner, mounts: list[Mount]) -> None:
    for mount in reversed(mounts):
        runner.run(["umount", mount.target])


def open_vault(system: System, runner, partition, password: str) -> None:
    """Unlock the vault and put it to use. On any failure, leave no trace of it."""
    device.unlock(runner, partition, password, system.data)
    done: list[Mount] = []
    try:
        items = load_items(system.items)
        enabled = load_enabled(system.data, items)
        done = attach_all(system, runner, items, enabled)
        set_login_password(system, runner, password)
    except BaseException:
        detach(runner, done)
        device.lock(runner, system.data)
        raise
    ask_for_passwords(system)
    write_status(system, "open", partition, [i.label for i in items if enabled[i.id]])


def also_unlocks(system: System, what: str) -> str:
    return "The password of your account stays as it is." if system.password.exists() else f"Its password now also unlocks {what}."


def set_login_password(system: System, runner, password: str) -> None:
    """The vault's password is the one of the account too, unless that has its own."""
    if system.password.exists():
        return
    runner.run(["chpasswd"], input=f"{system.user}:{password}\n")


def start(system: System, runner, ask) -> None:
    """ask(prompt) returns what the user typed; blank means a clean session."""
    partition = None
    try:
        system.live_rule.parent.mkdir(parents=True, exist_ok=True)
        system.live_rule.write_text(LIVE_RULE.format(user=system.user))
        if "bi.install" in system.cmdline.read_text().split():
            # The installer needs a session that is allowed to change disks, and nothing from the vault.
            return write_status(system, "clean")
        if system.password.exists():
            use_own_password(system, runner)
        runner.run(["udevadm", "settle", "--timeout=10"], ok=(0, 1))
        vaults = device.find_vaults(runner)
        if not vaults:
            return write_status(system, "none")
        if len(vaults) > 1:
            return write_status(system, "error", error="Two vaults found. Unplug one and restart.")
        partition, prompt = vaults[0], PROMPT
        if not device.is_vault(runner, partition):
            return write_status(system, "error", partition,
                                error=f"The vault on {partition} is unfinished or damaged. "
                                      "If you never finished making it, run: sudo bi-vault create")
        while password := ask(prompt):
            try:
                return open_vault(system, runner, partition, password)
            except device.WrongPassword:
                prompt = "Wrong password. Try again (leave blank for a clean session):"
        write_status(system, "clean", partition)
    except Exception as error:
        traceback.print_exc()
        write_status(system, "error", partition, error=str(error) or type(error).__name__)


def watch(system: System, exists, sleep, warn) -> None:
    """Wait until the vault's partition disappears, then say so."""
    status = read_status(system)
    while exists():
        sleep(1)
    write_status(system, "lost", status["device"], status["items"])
    warn(*LOST)


def ask_password(prompt: str) -> str:
    """Put the question on the boot screen, or on the console if there is none.

    systemd-ask-password could do both. But on the boot screen it takes a blank answer for
    "cancelled", tells nobody, and the computer waits for ever."""
    if subprocess.run(["plymouth", "--ping"], check=False).returncode == 0:
        done = subprocess.run(["plymouth", "ask-for-password", f"--prompt={prompt}"], stdout=subprocess.PIPE, text=True, check=False)
        if done.returncode == 0:
            return done.stdout.removesuffix("\n")
    done = subprocess.run(["systemd-ask-password", "--timeout=0", "--id=bi-vault", "--icon=plasmavault",
                           "-n", prompt], stdout=subprocess.PIPE, text=True, check=True)
    return done.stdout


def warn_user(system: System, title: str, body: str) -> None:
    uid = system.owner[0]
    subprocess.run(["runuser", "-u", system.user, "--", "env", f"XDG_RUNTIME_DIR=/run/user/{uid}",
                    f"DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{uid}/bus", "notify-send", "--app-name=bi-os",
                    "--icon=dialog-warning", "--urgency=critical", title, body], check=False)


def main() -> int:
    system = System()
    if sys.argv[1:] == ["start"]:
        start(system, device.Runner(), ask_password)
    elif sys.argv[1:] == ["watch"]:
        status = read_status(system)
        if status["state"] == "open":
            node = Path("/sys/class/block") / Path(status["device"]).name
            # The same name may come back for another drive, so follow this one.
            serial = os.stat(node).st_ino
            watch(system, lambda: _inode(node) == serial, time.sleep, lambda t, b: warn_user(system, t, b))
    else:
        print("usage: bi-vault-boot {start|watch}", file=sys.stderr)
        return 2
    return 0


def _inode(path: Path) -> int | None:
    try:
        return os.stat(path).st_ino
    except OSError:
        return None
