"""What happens when someone clicks the icon of an app that may not be installed yet."""
import contextlib
import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from .catalog import App, load
from .root import CATALOG, LOG, STORE


@dataclass
class Getter:
    there: Callable[[App], bool]
    ask: Callable[[str], bool]
    tell: Callable[[str], None]
    install: Callable[[App], int]
    start: Callable[[App], None]
    live: bool
    kept: bool  # does the vault keep installers?
    ready: Callable[[App], bool] = lambda app: False  # does it have this one already?

    def open(self, app: App) -> None:
        if not self.there(app):
            if not self.ask(self._question(app)):
                return
            result = self.install(app)
            if result == 3:
                return self.tell(f"{app.name} could not be downloaded. Check your connection, then click it again.")
            if result in (126, 127):  # the password question was closed
                return
            if result != 0 or not self.there(app):
                return self.tell(f"{app.name} was not installed. The details are in {LOG}.")
        self.start(app)

    def _question(self, app: App) -> str:
        parts = [f"{app.name} is not installed yet.", app.about, app.note]
        if self.ready(app):
            parts.append("The vault has kept its installer. Only what is newer is downloaded, if anything.")
            return "\n\n".join(p for p in parts if p) + "\n\nInstall it now?"
        if self.kept:
            parts.append("After a restart, clicking it again installs it without downloading: the vault keeps the installer.")
        elif self.live:
            parts.append("It goes into memory, and is gone when you shut down.")
        return "\n\n".join(p for p in parts if p) + f"\n\nDownload about {app.megabytes} MB and install it now?"


# --- the real world ------------------------------------------------------------
DIALOG = "/usr/lib/bi-os/bi-dialog"


def _words(app: App, *args: str) -> list[str]:
    return [DIALOG, "--desktopfile", app.entry, "--title", app.name, *args]


def _dialog(app: App, *args: str) -> bool:
    return subprocess.run(_words(app, *args)).returncode == 0


def follow(command: list[str], words: Callable[..., list[str]], doing: str) -> int:
    """Run something as administrator, and show how far it is. "words" makes the command for one of our windows."""
    process = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)
    shown = bar = None
    for line in process.stdout:
        # Not before its first word: until then the question for the password may be open, and this
        # window would lie over it and take what is typed.
        bar = bar or subprocess.Popen(words("--progressbar", doing), stdin=subprocess.PIPE, text=True)
        percent, _, text = line.strip().partition("\t")
        if (percent, text) != shown:
            shown = percent, text
            with contextlib.suppress(OSError):  # the window is only there to look at
                bar.stdin.write(f"{percent}\t{text} …\n")
                bar.stdin.flush()
    result = process.wait()
    if bar:
        with contextlib.suppress(OSError):
            bar.stdin.close()
    return result


def _install(app: App) -> int:
    return follow(["pkexec", "/usr/lib/bi-os/bi-get-root", app.id], partial(_words, app), f"Getting {app.name} …")


def main() -> int:
    apps = load(CATALOG)
    if len(sys.argv) != 2 or sys.argv[1] not in apps:
        print("usage: bi-get NAME\n")
        for app in apps.values():
            print(f"  {app.id:10} {app.about}{'' if Path(app.installed).exists() else '  (not installed)'}")
        return 2
    app = apps[sys.argv[1]]
    Getter(there=lambda app: Path(app.installed).exists(),
           ask=lambda text: _dialog(app, "--yes-label", "Install", "--no-label", "Cancel", "--yesno", text),
           tell=lambda text: _dialog(app, "--msgbox", text) and None,
           install=_install, start=lambda app: os.execvp(app.run[0], app.run),
           live="boot=casper" in Path("/proc/cmdline").read_text().split(), kept=os.path.ismount(STORE), ready=lambda app: any((STORE / app.id).glob("*.deb"))).open(app)
    return 0
