"""What the questions of the firewall and of the privacy guard have in common.

These are two programs, each with a window that comes up by itself, at the same place and with
the same buttons. Without this, one could open right under a click that was meant for the other.
"""
import fcntl
import glob
import os
import time
from pathlib import Path

READ = 1000     # milliseconds in which a new question takes no clicks: they were meant for something else
GAP = 0.3       # seconds between two questions of one program, in which the other one gets its turn
PATIENCE = 50   # seconds. A question is there for 45, but its clock stops while somebody reads it. The
#                 firewall's daemon gives up after 120.
ICONS = [Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "icons/hicolor", Path("/usr/local/share/icons/hicolor"), Path("/usr/share/icons/hicolor")]


class Turn:
    """Only one program at a time may ask."""

    def __init__(self, lock: Path | None = None, clock=time.monotonic):
        self._path = lock or Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "bi-question.lock"
        self._clock, self._mine, self._file = clock, False, None
        self._waiting_since, self._last = None, -GAP

    def mine(self) -> bool:
        """Whether a question may be shown now. If not, look again a moment later."""
        if self._mine:
            return True
        now = self._clock()
        if self._waiting_since is None:
            self._waiting_since = now
        if now - self._last < GAP:
            return False
        if not self._lock() and now - self._waiting_since < PATIENCE:
            return False
        self._mine, self._waiting_since = True, None
        return True

    def _lock(self) -> bool:
        try:
            file = open(self._path, "a")  # the lock goes with the file, also when the program crashes
        except OSError:
            return True  # better two questions at once than none
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            file.close()
            return False
        self._file = file
        return True

    def over(self) -> None:
        if self._file:
            self._file.close()
        self._mine, self._file, self._last = False, None, self._clock()


def added_icon(name: str) -> str:
    """The file of an icon that came with an app after this program had started, or "". Qt looks
    only once which icons there are."""
    if not name or "/" in name:
        return ""
    for folder in ICONS:
        if found := [file for kind in ("svg", "png") for file in folder.glob(f"*/apps/{glob.escape(name)}.{kind}")]:
            return str(max(found, key=lambda file: (file.suffix == ".svg", file.stat().st_size)))
    return ""
