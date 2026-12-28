"""The screen fits the phone or computer that connects, and gets its own size back afterwards.

lamco-rdp-server always sends the monitor as it is. A phone pulls that picture to its own shape, and
a computer shows it blurred or in part. Every client says at the start how large its screen is, and
again when a phone is turned or a window is pulled larger. The server writes that down when asked to
(RUST_LOG, see the drop-in of its service). The lines have no password.

While somebody is here from afar the monitor of this computer gets no signal: whoever sits next to it
does not see what is done, and it need not be able to show the size of a phone (darken()).

Three things about the server decide how this is done, all of them found out with the pointer:
- It asks for the size of the desktop, starts to receive the picture, and then sets up the pointer
  with the size it had asked for. A change in between leaves the pointer in the old size. So the
  screen changes only after "Desktop attached".
- Its maker's version takes the points of the picture for those of the desktop on KDE. That is only
  true at a scale of 100%. The one of bi-os (build/patches/lamco.patch) knows better, and says so in
  its log. Only then a phone gets every point it has, with everything drawn larger to match.
- Until it has found out which way up KDE sends the picture, it has KDE paint a pointer into it, next
  to the one that phones draw, and pulls the pointer around to measure. prepare() tells it the answer.
"""
import json
import os
import re
import select
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

from .core import PORT, SERVICE

KEPT = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "bi-rdp/screen.json"
# While this file is there, the KWin of bi-os (build/patches/kwin.patch) gives the monitors no signal, but goes on drawing.
DARK = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "bi-screen/dark"
KEEP_LIT = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bi-rdp-keep-lit"  # for whoever wants to see it here too
SHORT = 720  # what the shorter side needs, or the desktop does not fit; more, and a phone shows it too small to read
LARGEST = 9_000_000  # points; the server sends at most 3840x2400
# Milliseconds to the client and back. The same Wi-Fi takes a few, a phone company's network 20 and more, and there
# a picture with three times the points comes late.
NEAR = 15
# The size is the first thing in that line that a client decides, so nothing it writes can come before it.
ASKED = re.compile(r"^\S+ +DEBUG ironrdp_acceptor::connection: Received,? ConnectInitial \{ conference_create_request: ConferenceCreateRequest \{ "
                   r"gcc_blocks: ClientGccBlocks \{ core: ClientCoreData \{ version: \w+\(\d+\), desktop_width: (\d+), desktop_height: (\d+),")
MORE = re.compile(r"desktop_physical_width: Some\((\d+)\), desktop_physical_height: Some\((\d+)\)")
SCALE = re.compile(r"desktop_scale_factor: Some\((\d+)\)")
CAME = re.compile(r"^\S+ +INFO lamco_rdp_server::(login: Login accepted|server: A client has signed in)")
ATTACHED = re.compile(r"^\S+ +INFO lamco_rdp_server::server::\w+: Desktop attached: ")
RELEASED = re.compile(r"^\S+ +INFO lamco_rdp_server::server::\w+: Desktop capture released")
SCALES = re.compile(r"^\S+ +INFO lamco_rdp_server::session::strategies::\w+: \[libei\] The pointer follows the scale of the monitor")
TURNED = re.compile(r"^\S+ +INFO lamco_rdp_server::server::\w+: The client's screen is now (\d+)x(\d+)$")
COLOURS = re.compile(r"\x1b\[[0-9;]*m")


class Device(NamedTuple):
    width: int
    height: int
    millimetres: tuple[int, int] | None  # not every client says
    scale: int  # what Windows calls "make text and apps larger", in percent


class Plan(NamedTuple):
    width: int
    height: int
    scale: float = 1


def _step(scale: float) -> float:
    return round(scale * 120) / 120  # what KWin can keep


def _is_phone(device: Device) -> bool:
    if device.millimetres:
        short, long = sorted(device.millimetres)
        if short >= 10 and long >= short * 1.2:  # some clients say 0, or a square of a metre
            return long <= 200
    shape = max(device[:2]) / min(device[:2])
    return 1.85 <= shape < 2.36 or 2.41 < shape <= 2.5  # in between are the wide monitors


def plans(device: Device, monitor: tuple[int, int], near: bool = False, scales: bool = False) -> list[Plan]:
    """What suits this device, best first. A monitor may refuse what is larger than itself.
    near: the line is quick. scales: the server puts the pointer right at any scale."""
    width, height = device[:2]
    if not all(200 <= side <= 16384 for side in device[:2]):
        return []
    short, long = sorted(device[:2])
    if _is_phone(device):
        light = Plan(round(width * SHORT / short / 8) * 8, round(height * SHORT / short / 2) * 2)
        if scales and near and short > SHORT * 1.2:
            return [Plan(width // 8 * 8, height // 2 * 2, _step(short / SHORT)), light]  # as large as the light one, but sharp
        return [light]

    def sized(factor: float) -> Plan:
        wide, high = int(width * factor / 8 + 1e-6) * 8, int(height * factor / 2 + 1e-6) * 2  # what a mode can be, and no larger
        drawn = max(1, min(max(100, min(device.scale, 500)) / 100 * factor, min(wide, high) / SHORT)) if scales else 1
        return Plan(wide, high, _step(drawn))

    inside = sized(min(1, monitor[0] / width, monitor[1] / height))
    if long / short < 1.48 and short > 1200 and device.scale <= 100:
        return [inside]  # a tablet: with every point of it the text would be tiny
    exact = sized(min(1, (LARGEST / (width * height)) ** .5))
    return [exact] if exact == inside else [exact, inside]


def delay(said: str) -> float | None:
    """How long it takes to the client and back at best, from what "ss -HtinO" says about our port. The client is
    whoever has got the most: others may be knocking."""
    lines = [(int(sent[1]), float(low[1])) for line in said.splitlines()
             if (sent := re.search(r"\bbytes_acked:(\d+)", line)) and (low := re.search(r"\bminrtt:([\d.]+)", line))]
    return max(lines)[1] if lines else None


class Guests:
    """Reads the server's log. Whoever only knocks does not change anything."""

    def __init__(self):
        self._asked: Device | None = None     # the last one that has knocked
        self._waiting: Device | None = None   # the last one that has signed in, until it sees the desktop
        self._here: Device | None = None      # the one that sees the desktop
        self._attached = False
        self.scales = False  # is it the server that knows about scales?
        self.turned = False  # was the last wish one of somebody who sees the desktop already?

    def read(self, line: str) -> Device | None:
        line = COLOURS.sub("", line).lstrip()  # as a service it writes with colours, and moves everything in
        if found := ASKED.match(line):
            size, scale = MORE.search(line, found.end()), SCALE.search(line, found.end())
            self._asked = Device(int(found[1]), int(found[2]), (int(size[1]), int(size[2])) if size else None, int(scale[1]) if scale else 100)
        elif CAME.match(line):
            self._waiting, self._asked = self._asked or self._waiting, None  # it says so twice
        elif ATTACHED.match(line):
            self._attached = True
        elif RELEASED.match(line):
            self._attached, self._here = False, None
        elif SCALES.match(line):
            self.scales = True
        elif (found := TURNED.match(line.rstrip())) and (device := self._here if self._attached else self._waiting):
            width, height = int(found[1]), int(found[2])
            sides = sorted(device.millimetres or (), reverse=width > height)
            device = device._replace(width=width, height=height, millimetres=tuple(sides) or None)
            if self._attached:
                self._here, self.turned = device, True
                return device
            self._waiting = device
        if not self._attached:
            return None
        waiting, self._waiting = self._waiting, None
        if waiting:
            self._here, self.turned = waiting, False
        return waiting


def _monitor(run: Callable, name: str | None = None) -> dict | None:
    """The monitor of this name, or the one a client gets to see: the first."""
    there = [o for o in json.loads(run("-j") or "{}").get("outputs", []) if o["enabled"] and o["connected"]]
    there = sorted((o for o in there if name in (None, o["name"])), key=lambda o: o["priority"])
    return there[0] if there and there[0]["rotation"] == 1 else None


def _modes(monitor: dict) -> dict[str, tuple[int, int, float]]:
    return {m["id"]: (m["size"]["width"], m["size"]["height"], m["refreshRate"]) for m in monitor["modes"]}


def _now(monitor: dict) -> tuple[int, int, float] | None:
    return _modes(monitor).get(monitor["currentModeId"])


def _use(run: Callable, name: str, mode, scale: float = 1) -> bool:
    """The numbers of the modes change with every change, so look them up each time."""
    monitor = _monitor(run, name)
    same = {i: m for i, m in _modes(monitor).items() if m[:2] == tuple(mode[:2])} if monitor else {}
    if not same:
        return False
    run(f"output.{name}.mode.{min(same, key=lambda i: abs(same[i][2] - mode[2]))}", f"output.{name}.scale.{scale:.6g}")
    return _has(run, name, mode[:2])


def _has(run: Callable, name: str, size) -> bool:
    """kscreen-doctor says nothing when a monitor refuses."""
    now = _monitor(run, name)
    return bool(now) and _now(now)[:2] == tuple(size)


def _added(run: Callable, name: str) -> list[tuple[int, list[int]]]:
    """The modes that were added to this monitor by hand, with their numbers. Only the text has them."""
    found, here = [], False
    for line in COLOURS.sub("", run("-o")).splitlines():
        if line.startswith("Output:"):
            here = line.split()[2] == name
        elif here and (mode := re.match(r"\s+(\d+): (\d+)x(\d+)@", line)):
            found.append((int(mode[1]), [int(mode[2]), int(mode[3])]))
    return found


def _remember(kept: Path, state: dict) -> None:
    kept.parent.mkdir(parents=True, exist_ok=True)
    new = kept.with_suffix(".new")
    new.write_text(json.dumps(state))
    new.replace(kept)


def _recall(kept: Path) -> dict | None:
    try:
        state = json.loads(kept.read_text())
        return state if {"name", "mode", "scale", "custom"} <= set(state) else None
    except (OSError, ValueError, TypeError):
        return None


def _own_scale(monitor: dict) -> float:
    """The scale that belongs to this monitor. People choose steps of 5 %; one like 163.33 % was left behind by an earlier
    version, for a phone, and means that nobody knows any more. Then it is the one that everybody starts with."""
    scale = monitor["scale"]
    return scale if abs(scale * 20 - round(scale * 20)) < .1 else 1


def _tidy(run: Callable, name: str, stay: list) -> None:
    """Take away the sizes that were added to this monitor, but for these."""
    stay, extra = [list(mode[:2]) for mode in stay], []
    for number, mode in _added(run, name):
        if mode in stay:
            stay.remove(mode)
        else:
            extra.append(number)
    for number in reversed(extra):
        run(f"output.{name}.removeCustomMode.{number}")


def adapt(device: Device, run: Callable, kept: Path = KEPT, near: bool = False, scales: bool = False, turned: bool = False) -> Plan | None:
    if not turned:
        run("--dpms", "on")  # KWin lights a dark screen for a mouse, but not for a finger on a phone
    before = _recall(kept)
    monitor = _monitor(run, before and before["name"])
    if not monitor or not (now := _now(monitor)):
        return None
    name = monitor["name"]
    if not before:
        before = {"name": name, "mode": now, "scale": _own_scale(monitor), "custom": [mode for _, mode in _added(run, name)]}
        # Before anything else: KWin keeps the size over a power cut, then this brings the old one back.
        _remember(kept, before)
    # What a guest is given at first is the screen as the last one left it. Some clients say that this is the size of
    # their own screen, until they say something else.
    if turned and (device.width // 8 * 8, device.height // 2 * 2) == tuple(before.get("given") or ()):
        return None
    if before.get("given") != (given := None if turned else now[:2]):
        before["given"] = given
        _remember(kept, before)
    choices = plans(device, tuple(before["mode"][:2]), near, scales)
    if not choices or now[:2] == choices[0][:2] and abs(monitor["scale"] - choices[0].scale) < .004:
        return None
    # Each start of kscreen-doctor takes a tenth of a second and more, so nothing is asked twice
    sizes = {mode[:2] for mode in _modes(monitor).values()}
    for plan in choices:
        if plan[:2] in sizes:
            done = _use(run, name, (*plan[:2], 60), plan.scale)
        else:
            run(f"output.{name}.addCustomMode.{plan.width}.{plan.height}.60000.full")
            run(f"output.{name}.mode.{plan.width}x{plan.height}@60", f"output.{name}.scale.{plan.scale:.6g}")
            done = _has(run, name, plan[:2])
        if done:
            _tidy(run, name, [*before["custom"], plan])
            return plan
    _use(run, name, before["mode"], before["scale"])
    return None


def calm(device: Device, animations: Callable, kept: Path = KEPT) -> None:
    """A menu that fades in is a dozen pictures for a phone, and the one that counts comes last."""
    before = _recall(kept)
    if before and _is_phone(device) and "animations" not in before:
        before["animations"] = animations()
        _remember(kept, before)
        animations("0")


def darken(dark: Path = DARK, keep_lit: Path = KEEP_LIT) -> None:
    if not keep_lit.exists():
        dark.parent.mkdir(parents=True, exist_ok=True)
        dark.touch()
        # KWin looks when something changes there. It may have been started anew since the file was made.
        nudge = dark.with_name("look")
        nudge.touch()
        nudge.unlink()


def undo(run: Callable, kept: Path = KEPT, animations: Callable | None = None, pause: float = 1, dark: Path | None = None) -> None:
    try:
        _undo(run, kept, animations, pause)
    finally:
        if dark:  # last, so that the monitor is never asked to show the size of a phone
            dark.unlink(missing_ok=True)


def _undo(run: Callable, kept: Path, animations: Callable | None, pause: float) -> None:
    before = _recall(kept)
    if before and animations and "animations" in before:
        animations(before.pop("animations"))
        _remember(kept, before)
    if not (monitor := _monitor(run, before and before["name"])):
        return  # it may be plugged in again
    name = monitor["name"]
    if not before:
        kept.unlink(missing_ok=True)
        if (scale := _own_scale(monitor)) != monitor["scale"]:
            run(f"output.{name}.scale.{scale:.6g}")
        return
    # A monitor that is just waking up does not listen, and KWin may have given it its own size by itself, but not the
    # scale. So look whether it is as it was, and do not forget what that is before.
    for tries in range(4):
        if tries:
            time.sleep(pause)
            monitor = _monitor(run, name)
        if not monitor:
            return
        possible = tuple(before["mode"][:2]) in {mode[:2] for mode in _modes(monitor).values()}  # or it is another monitor
        same_size = not possible or _now(monitor) == tuple(before["mode"])
        if same_size and abs(monitor["scale"] - before["scale"]) < .004:
            _tidy(run, name, before["custom"])
            kept.unlink(missing_ok=True)
            return
        if same_size:
            run(f"output.{name}.scale.{before['scale']:.6g}")
        else:
            _use(run, name, before["mode"], before["scale"])


def prepare(folder: Path, version: str) -> None:
    """What the server would write down itself once it has found out that KDE sends the picture the right way up."""
    if not (found := re.fullmatch(r"plasmashell (\d+(?:\.\d+)+)", version.strip())):
        return
    name = f"KDE Plasma {found[1]}"  # how the server calls it, and the file
    file = folder / f"{name}.json"
    if not file.exists():
        folder.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps({"output_label": name, "compositor": name, "detected_transform": "none", "detected_at": "2026-12-24T00:00:00+00:00"}))


def watch(source: int, read: Callable[[str], Device | None], act: Callable[[Device], None], wait: Callable[[], float]) -> None:
    """Read lines until there are no more. Act on what they ask for, once they have stopped asking for as long as wait() says."""
    rest, asked, due = b"", None, 0.0
    while True:
        if select.select([source], [], [], max(0, due - time.monotonic()) if asked else None)[0]:
            if not (more := os.read(source, 1 << 16)):
                return
            *lines, rest = (rest + more).split(b"\n")
            for line in lines:
                if new := read(line.decode(errors="replace")):
                    asked, due = new, time.monotonic() + wait()
        if asked and time.monotonic() >= due:
            act(asked)
            asked = None


def patiently(change: Callable, say: Callable[[str], None], pause: float = 1):
    """The desktop may be busy just when somebody comes: it wakes the monitor, and unlocks the screen."""
    for tries in range(3):
        try:
            return change()
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as error:
            if tries == 2:
                say(f"The screen could not be changed: {error!r}")
        time.sleep(pause)
    return None


# --- the real world ------------------------------------------------------------
def doctor(*words: str) -> str:
    return subprocess.run(["kscreen-doctor", *words], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=15,
                          env={**os.environ, "QT_QPA_PLATFORM": "wayland"}).stdout


def movements(*new: str | None) -> str | None:
    """How long KDE's own movements take, as a factor; None when nobody has set it. With a value it is
    set, and KWin, Plasma and the apps go by it at once."""
    key = ["--file", "kdeglobals", "--group", "KDE", "--key", "AnimationDurationFactor"]
    if new:
        subprocess.run(["kwriteconfig6", "--notify", *key, new[0] or "--delete"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
        return new[0]
    return subprocess.run(["kreadconfig6", *key], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=15).stdout.strip() or None


def main() -> int:
    if sys.argv[1:] == ["undo"]:
        undo(doctor, animations=movements, dark=DARK)
        return 0
    if sys.argv[1:] == ["prepare"]:
        data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
        prepare(data / "lamco-rdp-server/calibration", subprocess.run(["plasmashell", "--version"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=20).stdout)
        return 0
    guests = Guests()

    def say(words: str) -> None:
        print(words, flush=True)

    def act(asked: Device) -> None:
        def change() -> str:
            if not guests.turned:
                darken()
            took = delay(subprocess.run(["ss", "-HtinO", "state", "established", f"sport = :{PORT}"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=5).stdout)
            plan = adapt(asked, doctor, near=took is not None and took <= NEAR, scales=guests.scales, turned=guests.turned)
            return (f"The device: {asked.width}x{asked.height}, {asked.millimetres or 'unknown'} mm, {asked.scale}%, {took if took is not None else 'unknown'} ms away. "
                    + (f"The screen: {plan.width}x{plan.height} at {plan.scale:.0%}" if plan else "The screen stays as it is"))
        if done := patiently(change, say):
            say(done)
            patiently(lambda: calm(asked, movements), say)
    with subprocess.Popen(["journalctl", f"--user-unit={SERVICE}", "--follow", "--lines=0", "--output=cat"], stdout=subprocess.PIPE) as log:
        # Turning a phone and pulling a window say many sizes one after the other; whoever has just come has one
        watch(log.stdout.fileno(), guests.read, act, lambda: .25 if guests.turned else 0)
    return 1
