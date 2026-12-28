"""What a click on "AI machine" does: make it at the first one, and open a terminal in it at every other."""
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from bi_get.app import DIALOG, follow

from . import machine
from .root import LOG, memory

NAME, CLEAN = machine.NAME, machine.CLEAN
VIRSH = ("virsh", "-c", "qemu:///system")

QUESTION = """The AI machine has not been made yet.

It is an Ubuntu of its own inside this computer, with Claude Code in it. There an AI may install and change whatever it \
likes. Your files and programs are out of its reach, and one click brings it back to a clean state.

Good to know:
  - It gets to the internet without the firewall asking, but not to bi-os, your home network or Tailscale.
  - What you put into it can be sent out by the AI. Give it only the projects it needs, and keys that open nothing else.
  - While it is on, it takes up to {memory} GB of memory. Its disk can grow to {disk} GB.{live}

Download about {megabytes} MB and make it now? That takes some minutes."""

KEPT = """The vault has kept your AI machine. Only KVM, which runs it, is missing in this session.

Install it now? If the vault has kept its installer too, next to nothing is downloaded, and otherwise 110 MB."""


@dataclass
class Desk:
    virsh: Callable[..., tuple[int, str]]   # virsh(*words) -> exit status and what it printed
    ask: Callable[[str, str, str], bool]
    tell: Callable[[str], None]
    root: Callable[[str], int]              # "make" or "remove", as administrator
    window: Callable[[], None]
    files: Callable[[], None]
    pause: Callable[[float], None]
    ready: Callable[[], bool]               # was it finished?
    kvm: bool                               # can this computer run machines at full speed?
    free: float                             # room for its disk, in GB
    memory: int                             # of this computer, in MB
    threads: int
    live: bool
    why: Callable[[], str] = lambda: ""     # the last line of the log

    def _state(self) -> str | None:
        status, text = self.virsh("domstate", NAME) if self.ready() else (1, "")
        return text.strip() if status == 0 else None

    def _there(self) -> bool:
        if self._state() is None:
            self.tell('The AI machine has not been made yet. Click "AI machine" in the menu to make it.')
            return False
        return True

    def open(self) -> None:
        if self._state() is None and not self._make():
            return
        self.window()

    def _make(self) -> bool:
        if not self.kvm:
            self.tell("This computer does not let bi-os run machines inside it.\n\n"
                      'Restart it, open its BIOS settings and switch on "Intel VT-x", "Virtualization" or "SVM". Then click again.')
        elif self.memory < 6000:
            self.tell(f"The AI machine needs a computer with at least 8 GB of memory. This one has {round(self.memory / 1024)} GB.")
        elif self.free < (room := 5 if self.live else 10):
            self.tell(f"The AI machine needs {room} GB of free room to begin with, and there are {int(self.free)} GB."
                      + (" In a session that runs in memory, its disk is in memory too." if self.live else ""))
        elif self.ask(self._question(), "Install" if self.ready() else "Make it", "Cancel"):
            result = self.root("make")
            if result == 3:
                self.tell("The download did not work out. Check your connection, then click again: it goes on where it stopped.")
            elif result == 4:
                self.tell("The AI machine is already being made. Click again when that is done.")
            elif result not in (0, 126, 127):  # these two: the question for the password was closed
                self.tell(f"The AI machine could not be made.\n\n{self.why()}\n\nThe details are in {LOG}.")
            return result == 0
        return False

    def _question(self) -> str:
        if self.ready():
            return KEPT
        live = "\n  - It goes into memory, and is gone when you shut down, unless the vault keeps your virtual machines." if self.live else ""
        megabytes = 750 if self.virsh("--version")[0] == 0 else 850  # with KVM itself
        return QUESTION.format(megabytes=megabytes, memory=round(machine.size(self.memory, self.threads)[0] / 1024), disk=machine.DISK, live=live)

    def start(self) -> bool:
        if self._state() == "running":
            return True
        if machine.NETWORK not in self.virsh("net-list", "--name")[1].split():
            self.virsh("net-start", machine.NETWORK)
        status, text = self.virsh("start", NAME)
        if status != 0:
            self.tell(f"The AI machine did not start.\n\n{text.strip()}")
        return status == 0

    def _off(self) -> bool:
        self.virsh("shutdown", NAME)
        for _ in range(60):
            if self._state() == "shut off":
                return True
            self.pause(2)
        self.tell("The AI machine does not shut down. Open it and see what it is busy with.")
        return False

    def stop(self) -> None:
        if self._there() and self._state() != "shut off":
            self._off()

    def open_files(self) -> None:
        if self._there() and self.start():
            self.files()

    def reset(self) -> None:
        if self._there() and self.ask("This throws away everything that was done in the AI machine since its clean state, "
                                      "projects and sign-ins too.\n\nPush or copy what you want to keep first.", "Go back", "Cancel"):
            if self.virsh("snapshot-revert", NAME, CLEAN, "--running", "--force")[0] != 0:
                return self.tell("The clean state cannot be brought back. Remove the AI machine and make it again.")
            self.window()

    def keep(self) -> None:
        if not self._there() or not self.ask(
                'From now on, "Back to the clean state" brings back the AI machine as it is at this moment, with your sign-ins and projects.'
                "\n\nIt shuts down for this: what an AI is doing in it stops.\n\nDo this only while you trust everything in it.", "Keep it", "Cancel"):
            return
        if self._state() != "shut off" and not self._off():
            return
        # There is a clean state at every moment, even should the power fail.
        for words in (("create-as", "new", "As you kept it"), ("delete", CLEAN), ("create-as", CLEAN, "As you kept it"), ("delete", "new")):
            if self.virsh(f"snapshot-{words[0]}", NAME, *words[1:])[0] != 0:
                return self.tell("The present state could not be kept. Is there enough room on the disk?")
        self.tell("Kept.")

    def remove(self) -> None:
        if self._there() and self.ask("This deletes the AI machine and everything in it.\n\nPush or copy what you want to keep first.", "Delete", "Cancel"):
            self.root("remove")


# --- the real world ------------------------------------------------------------
def _words(*args: str) -> list[str]:
    return [DIALOG, "--desktopfile", "bi-ai", "--title", "AI machine", *args]


def _virsh(*words: str) -> tuple[int, str]:
    try:
        done = subprocess.run([*VIRSH, *words], stdin=subprocess.DEVNULL, capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"})
    except FileNotFoundError:  # a session without KVM
        return 127, ""
    return done.returncode, done.stdout if done.returncode == 0 else done.stderr


def _window(desk: Desk) -> None:
    # The terminal must not tell the machine what is in the clipboard; to put something there is fine.
    subprocess.run(["foot", "--app-id=bi-ai", "--title=AI machine", "--override=security.osc52=copy-enabled", "bi-ai", "shell"])
    if desk._state() == "running":
        subprocess.run(["notify-send", "--app-name=AI machine", "--icon=preferences-virtualization-vm", "The AI machine is still on",
                        "What runs in it goes on. To shut it down, right-click it in the menu."])


def _why() -> str:
    try:
        return LOG.read_text(errors="replace").strip().splitlines()[-1][:300]
    except (OSError, IndexError):
        return ""


def _refusal() -> str:
    """Wait until the machine lets people in. Returns why it does not, or nothing.

    That it answers is not enough: it does so before it has started, and turns everybody away until then.
    """
    print("Waiting for the AI machine to let you in. This can take a minute …", flush=True)
    why, end = "", time.monotonic() + 90
    while time.monotonic() < end:
        done = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", NAME, "true"],
                              stdin=subprocess.DEVNULL, capture_output=True, text=True)
        if done.returncode == 0:
            return ""
        if done.stderr.strip() not in ("", why):
            why = done.stderr.strip()
            print(f"  {why.splitlines()[-1]}", flush=True)
        if "Permission denied" in why or "Host key" in why:  # waiting does not change these
            break
        time.sleep(1)
    return why or "It does not answer."


def _shell(desk: Desk) -> int:
    """Inside a terminal: start the machine if need be, and go in."""
    desk.tell = lambda text: input(f"{text}\n\nPress Enter to close this window. ")
    if not desk._there():
        return 1
    if desk._state() != "running":
        print("Starting the AI machine …", flush=True)
    if not desk.start():
        return 1
    if why := _refusal():
        desk.tell(f"The AI machine does not let anybody in:\n\n{why}\n\nVirtual machines, in the menu, shows its screen.")
        return 1
    if subprocess.run(["ssh", "-t", NAME, "ai-session"]).returncode != 0:
        desk.tell("\nThe line to the AI machine ended. What runs in it goes on: click it again to go back.")
        return 1
    return 0


def _files() -> None:
    _refusal()
    subprocess.Popen(["dolphin", "--new-window", f"sftp://{NAME}/home/{machine.USER}/work"], start_new_session=True)


def main() -> int:
    words = {"files": "open_files", "reset": "reset", "keep": "keep", "stop": "stop", "remove": "remove"}
    if len(sys.argv) > 2 or sys.argv[1:] and sys.argv[1] not in (*words, "shell"):
        print("usage: bi-ai [shell|files|reset|keep|stop|remove]", file=sys.stderr)
        return 2
    place = next(p for p in (machine.FOLDER, *machine.FOLDER.parents) if p.exists())
    desk = Desk(_virsh, lambda question, yes, no: subprocess.run(_words("--yes-label", yes, "--no-label", no, "--yesno", question)).returncode == 0,
                lambda text: subprocess.run(_words("--msgbox", text)) and None,
                lambda word: follow(["pkexec", "/usr/lib/bi-os/bi-ai-root", word], _words, "Making the AI machine …" if word == "make" else "Removing it …"),
                lambda: _window(desk), _files, time.sleep, (machine.FOLDER / machine.READY).exists, os.path.exists("/dev/kvm"),
                shutil.disk_usage(place).free / 1e9, memory(), os.cpu_count() or 2, "boot=casper" in Path("/proc/cmdline").read_text().split(), _why)
    if sys.argv[1:] == ["shell"]:
        return _shell(desk)
    getattr(desk, words[sys.argv[1]] if sys.argv[1:] else "open")()
    return 0
