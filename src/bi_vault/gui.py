"""Windows for the bi-vault command, made with bi-dialog."""
import contextlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from .boot import System, also_unlocks
from .items import Item, load_items

TITLE = "bi-os vault"
DIALOG = "/usr/lib/bi-os/bi-dialog"
MAKING = "Making the vault. This takes about a minute; keep the USB drive plugged in."
CREATE = """There is no vault on this USB drive, so everything is forgotten when you shut down.

A vault is an encrypted place on the drive that keeps the things you choose. \
Without its password, nobody can read it, and nobody can recover it either.

Make a vault now?"""
EXPLAIN = {
    "lost": "The USB drive was unplugged. Changes are no longer being saved.\n\n"
            "Save your work somewhere else, then restart.",
}


class Refused(Exception):
    """bi-vault said no; the message is for the user."""


def run(status: dict, items: list[Item], dialog, vault) -> None:
    """dialog(kind, text, *more) returns the answer, or None when cancelled."""
    try:
        if status["state"] == "none":
            _create(dialog, vault)
        elif status["state"] == "open":
            _manage(status, items, dialog, vault)
        elif status["state"] == "clean":
            _closed(dialog, vault)
        else:
            dialog("sorry", EXPLAIN.get(status["state"]) or f"The vault did not open:\n{status['error']}")
    except Refused as error:
        dialog("error", str(error))


def _create(dialog, vault) -> None:
    if dialog("yesno", CREATE) is None:
        return
    password = dialog("newpassword", "Choose the vault password, at least 8 characters:")
    if password is None:
        return
    vault("create", input=f"{password}\n{password}\n", waiting=MAKING)
    dialog("msgbox", "The vault is ready and open. Keep the USB drive plugged in.\n\n" + also_unlocks(System(), "the screen and administrator tasks"))


def _closed(dialog, vault) -> None:
    choice = dialog("menu", "The vault is closed, so everything is forgotten when you shut down.\n\n"
                            "Restart and type its password to open it.", "ok", "All right", "erase", "I forgot the password")
    if choice != "erase":
        return
    word = dialog("inputbox", "Nobody can open the vault without its password. You can only start over with an empty one.\n\n"
                              "Everything in it will be lost for good. Type ERASE to go on:")
    password = word == "ERASE" and dialog("newpassword", "Choose the new vault password, at least 8 characters:")
    if password:
        vault("create", "--erase", input=f"ERASE\n{password}\n{password}\n", waiting=MAKING)
        dialog("msgbox", "The new, empty vault is ready and open. Keep the USB drive plugged in.")


def _manage(status, items, dialog, vault) -> None:
    choice = dialog("menu", "The vault is open.", "items", "Choose what to keep", "passwd", "Change the password")
    if choice == "items":
        _choose(status, items, dialog, vault)
    elif choice == "passwd":
        old = dialog("password", "Current vault password:")
        new = old and dialog("newpassword", "New vault password, at least 8 characters:")
        if new:
            vault("passwd", input=f"{old}\n{new}\n{new}\n")
            dialog("msgbox", "The password has changed.")


def _choose(status, items, dialog, vault) -> None:
    on = {i.id for i in items if i.label in status["items"]}
    rows = [word for i in items for word in (i.id, i.label, "on" if i.id in on else "off")]
    answer = dialog("checklist", "Keep between sessions:", *rows)
    if answer is None:
        return
    wanted = set(answer.replace('"', "").split())
    removed = [i for i in items if i.id in on - wanted]
    purge = ()
    if removed:
        names = "\n".join(f"  {i.label}" for i in removed)
        decision = dialog("radiolist", f"These will no longer be kept:\n{names}\n\nWhat about the copy already in the vault?",
                          "keep", "Leave it in the vault", "on", "purge", "Delete it now", "off")
        if decision is None:
            return
        purge = ("--purge",) if decision == "purge" else ()
    added = [i for i in items if i.id in wanted - on]
    for item in added:
        vault("enable", item.id)
    for item in removed:
        vault("disable", item.id, *purge)
    if added or removed:
        dialog("msgbox", "Saved.")


def _words(kind: str, text: str, *more: str) -> list[str]:
    return [DIALOG, "--desktopfile", "bi-vault", "--title", TITLE, f"--{kind}", text, *more]


def _dialog(kind: str, text: str, *more: str) -> str | None:
    done = subprocess.run(_words(kind, text, *more), stdout=subprocess.PIPE, text=True)
    return done.stdout.rstrip("\n") if done.returncode == 0 else None


def _bi_vault(*argv: str, input: str | None = None, waiting: str | None = None) -> str:
    said, window = [], contextlib.nullcontext()
    with tempfile.TemporaryFile("w+") as errors:
        process = subprocess.Popen(["pkexec", "/usr/bin/bi-vault", *argv], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors, text=True)
        with contextlib.suppress(BrokenPipeError), process.stdin:
            process.stdin.write(input or "")
        # Its first word means that the password was right. Any sooner, and the window would lie
        # over the question for it, and take what is typed.
        if first := process.stdout.readline():
            said.append(first)
            if waiting:
                window = subprocess.Popen(_words("progressbar", waiting), stdin=subprocess.PIPE)
        with window:
            said.extend(process.stdout)
            status = process.wait()
        errors.seek(0)
        wrong = errors.read().strip()
    if status == 126:
        raise Refused("Nothing was changed.")
    if status:
        raise Refused(wrong or "bi-vault failed.")
    return "".join(said)


def main() -> int:
    status = json.loads(subprocess.run(["bi-vault", "status", "--json"], capture_output=True, text=True, check=True).stdout)
    run(status, load_items(Path("/usr/share/bi-os/vault-items.toml")), _dialog, _bi_vault)
    return 0


if __name__ == "__main__":
    sys.exit(main())
