"""What the user has answered: which program may use what, and for how long."""
import json
import math
import os
import time
from dataclasses import dataclass
from pathlib import Path

from bi_firewall.rules import INTERPRETERS

KINDS = ("clipboard", "camera", "microphone", "sound", "screen")
# Parts of the desktop. The volume control shows how loud the microphone is, and the
# desktop keeps the clipboard history. Remote desktop sends the sound along with the picture; what
# was copied it has to ask for, and whoever is connected can answer. "screen" is a picture of the
# screen that is being shared: the portal hands it to the app that the user has chosen, and the
# desktop's own programs show it small.
REMOTE = "/usr/bin/lamco-rdp-server"
DESKTOP = {"/usr/bin/plasmashell": {"clipboard", "microphone", "sound", "screen"}, "/usr/bin/pipewire": {"microphone", "sound"}, "/usr/bin/wireplumber": {"microphone", "sound"},
           REMOTE: {"sound"}, "/usr/libexec/xdg-desktop-portal": {"screen"}, "/usr/lib/x86_64-linux-gnu/libexec/xdg-desktop-portal-kde": {"screen"},
           "/usr/bin/kwin_wayland": {"screen"}, "/usr/bin/spectacle": {"screen"}}


YES, NO = 20, 60  # seconds that an answer for once holds


@dataclass(frozen=True)
class Program:
    pid: int
    start: int       # when it started, as numbers are given out again
    path: str        # the file that runs
    command: tuple[str, ...]

    @property
    def is_script(self) -> bool:
        return is_interpreter(self.path)

    @property
    def is_known(self) -> bool:
        return bool(self.path)


def is_interpreter(path: str) -> bool:
    """Runs other programs' code, so its file says nothing about whose. Nor does its
    command line for certain: a program can overwrite that."""
    return bool(INTERPRETERS.search(path))


def running(pid: int, path: str) -> Program | None:
    """The program with this number, or None if it is gone.

    path: from somebody who may look. bi-privacy itself is kept apart from the user's
    other programs, see native/bi-privacy.c, and does not get to see what they run. Empty
    when nobody could tell."""
    if not pid:
        return Program(0, 0, "", ())
    path = path.removesuffix(" (deleted)")
    try:
        start = int(Path(f"/proc/{pid}/stat").read_bytes().rsplit(b")", 1)[1].split()[19])
        command = Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace").rstrip("\0").split("\0")
        return Program(pid, start, path, tuple(command))
    except (OSError, IndexError, ValueError):
        return None


class Permissions:
    def __init__(self, store: Path, clock=time.monotonic):
        self._store, self._clock = store, clock
        self._always = self._read()
        self._session: dict[tuple[str, str], bool] = {}
        self._run: dict[tuple[int, int, str], bool] = {}
        self._once: dict[tuple[int, int, str], tuple[bool, float]] = {}  # and until when
        self._reminded: dict[tuple[int, int, str], float] = {}

    def _read(self) -> dict[str, dict[str, bool]]:
        try:
            found = json.loads(self._store.read_text())
        except (OSError, ValueError):
            return {}
        if not isinstance(found, dict):
            return {}
        clean = {path: {kind: answer for kind, answer in kinds.items() if kind in KINDS and isinstance(answer, bool)}
                 for path, kinds in found.items() if isinstance(kinds, dict) and not is_interpreter(path)}
        return {path: kinds for path, kinds in clean.items() if kinds}

    def _write(self) -> None:
        self._store.parent.mkdir(parents=True, exist_ok=True)
        new = self._store.with_suffix(".new")
        with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
            json.dump(self._always, file, indent=2, sort_keys=True)
        new.replace(self._store)

    def look_up(self, program: Program, kind: str) -> bool | None:
        """True or False if that is settled, None if the user has to be asked."""
        if kind in DESKTOP.get(program.path, ()):
            return True
        if not program.is_known:
            return None
        for answers, key in ((self._run, (program.pid, program.start, kind)), (self._session, (program.path, kind))):
            if key in answers:
                return answers[key]
        allowed, until = self._once.get((program.pid, program.start, kind), (None, 0))
        if self._clock() < until:
            return allowed
        return self._always.get(program.path, {}).get(kind)

    def reminder(self, program: Program, kind: str) -> int | None:
        """In how many seconds an app may ask again that is turned away without a question, because
        of a no for once. Only the first time: apps keep trying."""
        key = program.pid, program.start, kind
        allowed, until = self._once.get(key, (None, 0))
        left = until - self._clock()
        if allowed is not False or key in self._run or (program.path, kind) in self._session or self._reminded.get(key) == until:
            return None
        if not 0 < left < NO - 5:  # at the beginning it is the app itself that tries again
            return None
        self._reminded[key] = until
        return math.ceil(left)

    def answer(self, program: Program, kind: str, allowed: bool, scope: str) -> None:
        if not program.is_known:
            return  # there is nobody to remember it about
        if scope != "once" and program.is_script:
            scope = "run"  # all scripts share the file of their interpreter
        if scope == "once":
            # An app may have given up waiting: time to paste again, or peace after a no.
            self._once[program.pid, program.start, kind] = allowed, self._clock() + (YES if allowed else NO)
        elif scope == "run":
            self._run[program.pid, program.start, kind] = allowed
        elif scope == "session":
            self._session[program.path, kind] = allowed
        elif scope == "always":
            self._session.pop((program.path, kind), None)
            self._always.setdefault(program.path, {})[kind] = allowed
            self._write()

    def everything(self) -> list[tuple[str, str, bool, str]]:
        return sorted([(path, kind, allowed, "always") for path, kinds in self._always.items() for kind, allowed in kinds.items()]
                      + [(path, kind, allowed, "session") for (path, kind), allowed in self._session.items()])

    def forget(self, path: str, kind: str) -> None:
        self._session.pop((path, kind), None)
        if self._always.get(path, {}).pop(kind, None) is not None:
            if not self._always[path]:
                del self._always[path]
            self._write()
