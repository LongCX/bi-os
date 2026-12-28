"""Asks the user before an app uses the clipboard, the camera or the microphone.

Three gatekeepers come here with their questions:
- KWin, over the session bus, when an app wants to read the clipboard (src/bi_clipboard)
- bi-privacyd, over a socket, when an app was refused a camera or a microphone (native/)
- WirePlumber, over PipeWire, when an app wants to record sound (wireplumber/bi-privacy.lua)
"""
import configparser
import itertools
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

from PyQt6.QtCore import QObject, QProcess, QSocketNotifier, QTimer, pyqtClassInfo, pyqtSlot
from PyQt6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage
from PyQt6.QtGui import QAction, QIcon
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from bi_question import Turn

from . import wording
from .permissions import Permissions, Program, running
from .window import Answers, Ask

SERVICE, OBJECT = "org.bi.Privacy", "/org/bi/Privacy"
GUARD = "/run/bi-privacy.sock"
BITS = {"camera": 1, "microphone": 2}
CONFIG = Path.home() / ".config/bi-privacy/settings"
SWITCHES = (("Clipboard", "Ask before an app reads what I copied"), ("Camera", "Ask before an app uses the camera"),
            ("Microphone", "Ask before an app listens or records sound"))


def setting(group: str, key: str, default):
    parser = configparser.ConfigParser()
    parser.optionxform = str
    try:
        parser.read(CONFIG)
        return type(default)(parser[group].getboolean(key, default) if isinstance(default, bool) else parser[group].getint(key, default))
    except (KeyError, ValueError, configparser.Error):
        return default


def change(group: str, key: str, value) -> None:
    # --notify is how KWin hears about it at once.
    subprocess.run(["kwriteconfig6", "--notify", "--file", str(CONFIG.relative_to(Path.home() / ".config")), "--group", group, "--key", key, str(value).lower()], check=False)


def menu_names() -> dict[str, tuple[str, str]]:
    """Which program belongs to which entry of the start menu."""
    found = {}
    for folder in ("/usr/share/applications", "/usr/local/share/applications", Path.home() / ".local/share/applications"):
        for entry in Path(folder).glob("*.desktop"):
            parser = configparser.ConfigParser(interpolation=None, strict=False)
            parser.optionxform = str
            try:
                parser.read(entry, encoding="utf-8")
                app = parser["Desktop Entry"]
                words = [word for word in app.get("Exec", "").split() if "=" not in word and word != "env"]
                path = shutil.which(words[0].strip('"')) if words else None
                if path and app.get("Name"):
                    found.setdefault(os.path.realpath(path), (app["Name"], app.get("Icon", "")))
            except (configparser.Error, UnicodeDecodeError, KeyError, OSError):
                continue
    return found


def tell(title: str, text: str) -> None:
    subprocess.Popen(["notify-send", "--app-name=Privacy", "--icon=preferences-security", title, text])


class Agent(QObject):
    def __init__(self):
        super().__init__()
        self.permissions = Permissions(Path.home() / ".config/bi-privacy/apps.json")
        self._menu: dict[str, tuple[str, str]] = {}
        self._waiting: dict[tuple[int, int, str], list] = {}   # who and what -> who wants to know
        self._queue: list[tuple[Program, str]] = []
        self._window: Ask | None = None
        self._answers: Answers | None = None
        self._strangers = itertools.count(1)
        self._turn = Turn()
        self._later = QTimer(self, interval=100, singleShot=True)
        self._later.timeout.connect(self._next)

    # --- deciding ----------------------------------------------------------------------
    def decide(self, pid: int, path: str, kind: str, then) -> None:
        """Calls then(allowed), now or once the user has answered."""
        program = running(pid, path)
        if program is None or kind not in wording.WANTS:
            return then(False)
        if not setting({"sound": "Microphone", "screen": "Camera"}.get(kind, kind.capitalize()), "Ask", True):
            return then(True)
        settled = self.permissions.look_up(program, kind)
        if settled is not None:
            if not settled:
                self._remind(program, kind)
            return then(settled)
        if not program.is_known:
            program = replace(program, start=-next(self._strangers))  # a yes to one is no yes to the next
        key = (program.pid, program.start, kind)
        self._waiting.setdefault(key, []).append(then)
        if len(self._waiting[key]) == 1:
            self._queue.append((program, kind))
            self._next()

    def _remind(self, program: Program, kind: str) -> None:
        # Not for the clipboard, which programs look at without the user doing anything.
        if kind in ("camera", "microphone") and (left := self.permissions.reminder(program, kind)):
            tell(f"The {kind} is still blocked", f"{self.name_of(program)[0]} was not allowed to use it a moment ago. Try once more in {left} seconds, and you are asked again.")

    def _next(self) -> None:
        if self._window or not self._queue:
            return
        program, kind = self._queue[0]
        settled = self.permissions.look_up(program, kind)  # by the answer to the question before
        if settled is None and not self._turn.mine():  # the firewall is asking something
            return self._later.start()
        self._queue.pop(0)
        if settled is not None:
            self._settle(program, kind, settled)
            return self._next()
        name, icon = self.name_of(program)
        self._window = Ask(program, name, icon, kind, lambda *answer: self._answered(program, kind, name, *answer))
        self._window.show()

    def _answered(self, program: Program, kind: str, name: str, allowed: bool, scope: str, present: bool) -> None:
        # Not gone at once: this is still inside the click on its button.
        old, self._window = self._window, None
        self._turn.over()
        QTimer.singleShot(0, old.deleteLater)
        self.permissions.answer(program, kind, allowed, scope if present else "once")
        if not present:
            tell("Blocked for now", f"{name} wanted to {wording.WANTED[kind]}, and nobody answered. It can ask again in a minute.")
        elif old.closed:  # which looks like "later"
            tell("Blocked", f"{name} may not {wording.WANTED[kind].replace('had copied', 'have copied')} {wording.UNTIL[scope]}. {wording.CLOSED[scope]}")
        self._settle(program, kind, allowed)
        if self._answers:
            self._answers.refresh()
        QTimer.singleShot(0, self._next)

    def _settle(self, program: Program, kind: str, allowed: bool) -> None:
        for then in self._waiting.pop((program.pid, program.start, kind), []):
            then(allowed)

    def name_of(self, program: Program | str) -> tuple[str, str]:
        if isinstance(program, str):
            program = Program(0, 0, program, ())
        if program.path not in self._menu:
            self._menu = menu_names()
        return wording.name_of(program, self._menu), wording.icon_of(program, self._menu)

    def check(self) -> None:
        """Say so when a gatekeeper is missing: silence would look like safety."""
        look = QDBusMessage.createMethodCall("org.kde.KWin", "/org/bi/Clipboard", "org.freedesktop.DBus.Introspectable", "Introspect")
        found = QDBusConnection.sessionBus().call(look, timeout=10000)
        if not (found.type() == QDBusMessage.MessageType.ReplyMessage and "org.bi.Clipboard" in str(found.arguments())):
            tell("The clipboard is not guarded", "Apps can read what you copy without asking, and it is not cleared. This happens when Ubuntu updates KWin; "
                 "the next bi-os that you build fits it again.")
        if not guard.connected:
            tell("The camera and the microphone are not guarded", "Apps can use them without asking. Restart the computer; if you see this again, look at: "
                 "systemctl status bi-privacyd")

    # --- the list ------------------------------------------------------------------------
    def show_answers(self) -> None:
        if self._answers is None:
            self._answers = Answers(self.permissions, self.name_of, self.take_back)
        self._answers.refresh()
        self._answers.show()
        self._answers.raise_()

    def take_back(self, path: str, kind: str) -> None:
        self.permissions.forget(path, kind)
        guard.renew(path)


@pyqtClassInfo("D-Bus Interface", SERVICE)
class Bus(QObject):
    """What KWin calls. Anybody else gets a no."""

    @pyqtSlot(str, int, str, QDBusMessage, result=bool)
    def Ask(self, kind: str, pid: int, path: str, message: QDBusMessage) -> bool:
        bus = QDBusConnection.sessionBus()
        if message.service() != bus.interface().serviceOwner("org.kde.KWin").value():
            return False
        message.setDelayedReply(True)
        kept = QDBusMessage(message)  # Qt throws its own away when this function returns
        agent.decide(pid, path, kind, lambda allowed: bus.send(kept.createReply([allowed])))
        return False  # not sent: the reply comes later

    @pyqtSlot()
    def Show(self) -> None:
        agent.show_answers()


class Guard(QObject):
    """The connection to bi-privacyd."""

    def __init__(self):
        super().__init__()
        self._socket = self._bell = None
        self.connected = False
        self._wondering: dict[int, list] = {}
        self._given: dict[str, set[int]] = {}       # path -> processes that were allowed by number
        self._pending: set[tuple[int, str]] = set()  # turned away, with a question still open
        self._retry = QTimer(self, interval=3000)
        self._retry.timeout.connect(self._connect)
        self._connect()

    def _connect(self) -> None:
        link = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        try:
            link.connect(GUARD)
            link.setblocking(False)
        except OSError:
            link.close()
            self._retry.start()
            return
        self._retry.stop()
        self._socket, self.connected = link, True
        self._bell = QSocketNotifier(link.fileno(), QSocketNotifier.Type.Read, self)
        self._bell.activated.connect(self._hear)
        self.watch()
        for path in {path for path, *_ in agent.permissions.everything()}:
            self.renew(path)

    def _say(self, message: str) -> None:
        if self._socket:
            try:
                self._socket.send(message.encode(errors="surrogateescape"))
            except OSError:
                pass

    def watch(self) -> None:
        self._say(f"watch {sum(bit for kind, bit in BITS.items() if setting(kind.capitalize(), 'Ask', True))}")

    def renew(self, path: str) -> None:
        kinds = sum(BITS[kind] for where, kind, allowed, _ in agent.permissions.everything() if where == path and allowed and kind in BITS)
        self._say(f"program {kinds} {path}")
        for pid in self._given.get(path, ()):
            self._say(f"process {kinds} {pid}")

    def who(self, pid: int, then) -> None:
        """Calls then(path of the program)."""
        if not self.connected:
            return then("")
        self._wondering.setdefault(pid, []).append(then)
        self._say(f"who {pid}")

    def _hear(self) -> None:
        try:
            message = self._socket.recv(4300).decode(errors="surrogateescape")
        except BlockingIOError:
            return
        except OSError:
            message = ""
        if not message:
            self._bell.setEnabled(False)
            self._socket.close()
            self._socket, self.connected = None, False
            self._retry.start()
            for then in [then for all_ in self._wondering.values() for then in all_]:
                then("")
            self._wondering.clear()
            return
        if found := re.fullmatch(r"refused (\d+) (\d+) (.*)", message, re.S):
            kind = next((kind for kind, bit in BITS.items() if bit == int(found[1])), "")
            self._refused(int(found[2]), found[3], kind)
        elif found := re.fullmatch(r"program (\d+) (.*)", message, re.S):
            for then in self._wondering.pop(int(found[1]), []):
                then(found[2])

    def _refused(self, pid: int, path: str, kind: str) -> None:
        def then(allowed: bool) -> None:
            self._pending.discard((pid, kind))
            if not allowed or program is None:
                return
            if any(path == program.path and what == kind and yes for path, what, yes, _ in agent.permissions.everything()):
                self.renew(program.path)
            # For this process in any case: the service cannot open every file, such as that
            # of an AppImage.
            self._given.setdefault(program.path, set()).add(pid)
            self._say(f"process {BITS[kind] | sum(bit for each, bit in BITS.items() if agent.permissions.look_up(program, each))} {pid}")
            # The app was turned away while the question was open, and does not try again by itself.
            tell(f"{agent.name_of(program)[0]} may use the {kind} now", f"Switch the {kind} on once more in the app.")
        if (pid, kind) in self._pending:
            return  # it keeps trying while the user reads
        self._pending.add((pid, kind))
        program = running(pid, path)
        agent.decide(pid, path, kind, then)


class Sound(QObject):
    """The connection to WirePlumber, through a small table that PipeWire keeps."""
    LINE = re.compile(r"update: id:(\d+) key:'ask\.(microphone|sound|camera|screen)' value:'(\d+) (\d+) (\d+) ([\w-]+)'")

    def __init__(self):
        super().__init__()
        self._monitor = QProcess(self)
        self._monitor.readyReadStandardOutput.connect(self._hear)
        self._monitor.finished.connect(lambda: QTimer.singleShot(2000, self._listen))
        self._listen()
        # The table goes away when WirePlumber starts anew, and pw-metadata does not notice.
        bus = QDBusConnection.sessionBus()
        systemd = "org.freedesktop.systemd1"
        bus.call(QDBusMessage.createMethodCall(systemd, "/org/freedesktop/systemd1", f"{systemd}.Manager", "Subscribe"))
        bus.connect(systemd, "/org/freedesktop/systemd1/unit/wireplumber_2eservice", "org.freedesktop.DBus.Properties", "PropertiesChanged", self._changed)
        self._started = self._start_time()

    @staticmethod
    def _start_time() -> str:
        return subprocess.run(["systemctl", "--user", "show", "--property=ActiveEnterTimestampMonotonic", "--value", "wireplumber.service"],
                              capture_output=True, text=True, check=False).stdout.strip()

    @pyqtSlot(QDBusMessage)
    def _changed(self, _message: QDBusMessage) -> None:
        started = self._start_time()
        if started != self._started:
            self._started = started
            self._monitor.kill()  # which starts it again, see above

    def _listen(self) -> None:
        self._monitor.start("pw-metadata", ["-m", "-n", "bi-privacy"])

    def _hear(self) -> None:
        while self._monitor.canReadLine():
            line = bytes(self._monitor.readLine()).decode(errors="replace")
            if not (found := self.LINE.search(line)):
                continue
            self._asked(int(found[1]), found[2], found[3], int(found[4]), int(found[5]), found[6])

    @staticmethod
    def _asked(node: int, kind: str, serial: str, connection: int, claimed: int, language: str) -> None:
        def answer(allowed: bool) -> None:
            subprocess.run(["pw-metadata", "-n", "bi-privacy", str(node), f"answer.{kind}", f"{serial} {'allow' if allowed else 'block'}"],
                           check=False, stdout=subprocess.DEVNULL)
        # Apps that speak PulseAudio's language come through a helper, which knows their
        # number. If it does not, they are unknown; they are not the helper.
        pid = claimed if language == "pipewire-pulse" else connection
        if pid:
            guard.who(pid, lambda path: agent.decide(pid, path, kind, answer))
        else:
            agent.decide(0, "", kind, answer)


class Tray(QObject):
    def __init__(self, patience=1000):
        super().__init__()
        self._menu = QMenu()
        self._forget = self._switch("Clear what I copied after 2 minutes", setting("Clipboard", "ForgetAfter", 120) > 0,
                                    lambda on: change("Clipboard", "ForgetAfter", 120 if on else 0))
        self._action("Clear it now", self.clear)
        self._menu.addSeparator()
        for group, text in SWITCHES:
            self._switch(text, setting(group, "Ask", True), lambda on, group=group: self._ask(group, on))
        self._menu.addSeparator()
        self._action("Your answers…", agent.show_answers)
        # An icon that is made before the status bar is there never appears in it.
        self._icon = None
        self._wait = QTimer(self, interval=patience)
        self._wait.timeout.connect(self._appear)
        self._wait.start()

    def _appear(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self._wait.stop()
        self._icon = QSystemTrayIcon(QIcon.fromTheme("security-high-symbolic"), self)
        self._icon.setToolTip("Privacy")
        self._icon.setContextMenu(self._menu)
        self._icon.activated.connect(lambda reason: agent.show_answers() if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        self._icon.show()

    def _action(self, text: str, do) -> QAction:
        made = self._menu.addAction(text)
        made.triggered.connect(lambda _: do())
        return made

    def _switch(self, text: str, on: bool, do) -> QAction:
        made = self._menu.addAction(text)
        made.setCheckable(True)
        made.setChecked(on)
        made.toggled.connect(do)
        return made

    def _ask(self, group: str, on: bool) -> None:
        change(group, "Ask", on)
        guard.watch()

    def clear(self) -> None:
        QDBusInterface("org.kde.KWin", "/org/bi/Clipboard", "org.bi.Clipboard").asyncCall("Clear")


def main() -> int:
    global agent, guard
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = QApplication(sys.argv)
    app.setApplicationName("bi-privacy")
    app.setDesktopFileName("bi-privacy")
    app.setQuitOnLastWindowClosed(False)
    bus = QDBusConnection.sessionBus()
    agent = Agent()
    service = Bus()
    # First the object, then the name: a question may be what started this.
    bus.registerObject(OBJECT, service, QDBusConnection.RegisterOption.ExportAllSlots)
    if not bus.registerService(SERVICE):
        QDBusInterface(SERVICE, OBJECT, SERVICE).call("Show")
        return 0
    guard = Guard()
    keep = (service, Sound(), Tray())
    QTimer.singleShot(30000, agent.check)
    if "--show" in sys.argv:
        agent.show_answers()
    code = app.exec()
    del keep
    return code
