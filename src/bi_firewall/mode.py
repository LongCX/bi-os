"""The three modes for outgoing connections.

strict  ask about everything except the system's own plumbing (the 000-bi rules)
normal  also let installed programs reach well-known sites
open    let everything out

Each mode but the strict one is a rule in the firewall's folder, which the vault keeps.
A block that the user has made wins over both, because the firewall lets blocks win.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

from .rules import INTERPRETERS, WINDOWS


def _test(kind: str, operand: str, data: str, *more: dict) -> dict:
    return {"type": kind, "operand": operand, "data": data, "sensitive": False, "list": list(more)}


RULES = Path("/etc/opensnitchd/rules")
# Installed, but they send whatever another program tells them to.
ERRANDS = r"/(curl|wget|aria2c|lftp|nc(\.[a-z]+)?|ncat|netcat|socat|openssl|busybox|gawk|tclsh|luajit|deno|bun|pwsh)[\d.]*$"
MODES = {
    "strict": ("Ask me about every connection", None),
    # "!" stands for "not"; that is ours, see build/patches/opensnitch.patch. Without it the test
    # would never hold, and the firewall would ask.
    "normal": ("Allow well-known sites, ask about the rest", _test(
        "list", "list", "",
        _test("lists", "lists.domains", "/run/bi-firewall/trusted"),
        _test("regexp", "process.path", "^/(usr|opt)/"),
        *(_test("regexp", "process.path", f"!{no}") for no in (INTERPRETERS.pattern, WINDOWS.pattern, ERRANDS)))),
    "open": ("Allow everything (not protected)", _test("simple", "true", "")),
}
WARNING = ("<b>Open the firewall?</b><br><br>Every program on this computer will be able to send anything to anyone, without a question. "
           "Harmful software would not be stopped either.<br><br>Use this only for a short while, for instance to find out whether the "
           "firewall is what stops something from working. Blocks that you made yourself still count.")


def _file(folder: Path, name: str) -> Path:
    return folder / f"010-bi-mode-{name}.json"


def current(folder: Path = RULES) -> str:
    return next((name for name in ("open", "normal") if _file(folder, name).exists()), "strict")


def _rule(folder: Path, name: str) -> str:
    about, operator = MODES[name]
    return json.dumps({"created": "2026-12-22T00:00:00Z", "updated": "2026-12-22T00:00:00Z", "name": _file(folder, name).stem, "description": about,
                       "action": "allow", "duration": "always", "enabled": True, "precedence": False, "nolog": False, "operator": operator}, indent=2) + "\n"


def renew(folder: Path = RULES) -> None:
    """The vault keeps the mode as a file, which an older image may have written."""
    name = current(folder)
    if MODES[name][1] and _file(folder, name).read_text() != _rule(folder, name):
        switch(name, folder)


def switch(name: str, folder: Path = RULES) -> None:
    if name not in MODES:
        raise ValueError(f"unknown mode: {name}")
    if MODES[name][1]:
        # Written in place: the daemon reloads for that, but not for a file moved here.
        _file(folder, name).write_text(_rule(folder, name))
    for other in MODES:
        if other != name:
            _file(folder, other).unlink(missing_ok=True)


def confirm_open() -> bool:
    return subprocess.run(["/usr/lib/bi-os/bi-dialog", "--desktopfile", "bi-outbound", "--title", "Outgoing connections", "--warningcontinuecancel", WARNING,
                           "--continue-label", "Allow everything"]).returncode == 0


def request(name: str) -> int:
    """Switch as a normal user: asks first where it matters, and for the password where there is one."""
    if name == "open" and not confirm_open():
        return 1
    return subprocess.run(["pkexec", "/usr/lib/bi-os/bi-outbound-root", name]).returncode


def main() -> int:
    if len(sys.argv) > 2 or sys.argv[1:] and sys.argv[1] not in (*MODES, "status"):
        print(f"usage: bi-outbound [{'|'.join(MODES)}|status]", file=sys.stderr)
        return 2
    if sys.argv[1:] == ["status"]:
        print(f"{current()}: {MODES[current()][0]}")
        return 0
    if sys.argv[1:]:
        wanted = sys.argv[1]
    else:
        from .chooser import choose  # needs a screen
        wanted = choose(current())
    return request(wanted) if wanted else 0


def main_root() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in MODES or os.geteuid() != 0:
        return 2
    switch(sys.argv[1])
    return 0
