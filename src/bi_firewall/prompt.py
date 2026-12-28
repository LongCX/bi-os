"""The question window. Takes the place of opensnitch.dialogs.prompt.PromptDialog."""
import json
import subprocess
import threading
import time
from datetime import datetime

from opensnitch import proto
from opensnitch.config import Config
from opensnitch.desktop_parser import LinuxDesktopParser
from opensnitch.rules import Rules
from PyQt5 import QtCore, QtGui, QtWidgets

from bi_question import READ, Turn, added_icon

from . import mode, rules, wording
from .sites import DATABASE, Sites

ui_pb2, _ = proto.import_()
DURATIONS = [("until I restart", Config.DURATION_UNTIL_RESTART), ("always", Config.DURATION_ALWAYS), ("for 15 minutes", Config.DURATION_15m)]
COLOURS = {"fine": (127, 191, 158), "careful": (221, 181, 108), "danger": (229, 127, 117)}
SECONDS = 45
JUST = 10  # seconds in which an answer is given again to what was on its way already


class PromptDialog(QtWidgets.QDialog):
    _ask = QtCore.pyqtSignal()

    def __init__(self, parent=None, appicon=None):
        super().__init__(parent, QtCore.Qt.WindowStaysOnTopHint)
        self._apps, self._lock, self._answered = LinuxDesktopParser(), threading.Lock(), threading.Event()
        self._rules, self._database, self._sites = Rules.instance(), None, None
        self._con = self._peer = self._rule = None
        self._timed_out = False
        self._recent = []  # until when, what the answer was about, the rule
        self._clock = QtCore.QTimer(self, interval=1000)
        self._clock.timeout.connect(self._tick)
        self._turn = Turn()
        self._read = QtCore.QTimer(self, interval=READ, singleShot=True)
        self._read.timeout.connect(lambda: self._take_clicks(True))
        self._ask.connect(self._show_question)
        self.setWindowTitle("Outgoing connection")
        if appicon:
            self.setWindowIcon(appicon)
        self._build()

    # --- called by OpenSnitch, from another thread -------------------------------
    def promptUser(self, connection, is_local, peer):
        with self._lock:
            # The daemon looks for a rule, and then asks. In between, the user may have answered the
            # same question about another connection.
            self._recent = [each for each in self._recent if each[0] > time.monotonic()]
            for _, operator, rule in self._recent:
                if rules.covers(operator, connection):
                    return rule, False
            while not self._turn.mine():  # the privacy guard is asking something
                time.sleep(0.1)
            self._con, self._peer, self._rule, self._timed_out = connection, peer, None, False
            self._answered.clear()
            self._ask.emit()
            self._answered.wait()
            self._turn.over()
            return self._rule, False  # we tell the user ourselves when the time ran out, in better words

    # --- the window ----------------------------------------------------------------
    def _build(self):
        def label(size=0, bold=False, dim=False):
            made = QtWidgets.QLabel(wordWrap=True, textFormat=QtCore.Qt.PlainText)  # nothing a program says is ever mark-up
            font = made.font()
            font.setPointSizeF(font.pointSizeF() + size)
            font.setBold(bold)
            made.setFont(font)
            if dim:
                made.setStyleSheet("color: palette(placeholder-text);")
            return made

        self.icon, self.title, self.about = QtWidgets.QLabel(), label(4, True), label()
        self.hint, self.source, self.details = label(), label(-1, dim=True), label(-1)
        self.details.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.icon.setFixedSize(56, 56)
        words = QtWidgets.QVBoxLayout()
        words.setSpacing(4)
        words.addWidget(self.title)
        words.addWidget(self.about)
        head = QtWidgets.QHBoxLayout()
        head.setSpacing(16)
        head.addWidget(self.icon, 0, QtCore.Qt.AlignTop)
        head.addLayout(words, 1)

        self.what, self.how_long = QtWidgets.QComboBox(), QtWidgets.QComboBox()
        for text, value in DURATIONS:
            self.how_long.addItem(text, value)
        self.what.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        choice = QtWidgets.QHBoxLayout()
        choice.addWidget(QtWidgets.QLabel("My answer is for"))
        choice.addWidget(self.what, 1)
        choice.addWidget(self.how_long)

        self.more = QtWidgets.QPushButton("Details", flat=True, checkable=True)
        self.more.toggled.connect(self._toggle_details)
        self.block, self.allow = QtWidgets.QPushButton("Block"), QtWidgets.QPushButton("Allow")
        self.block.clicked.connect(lambda: self._answer("deny"))
        self.allow.clicked.connect(lambda: self._answer("allow"))
        for button in (self.more, self.block, self.allow):
            # The window appears while the user is typing somewhere else: a stray Enter or
            # space must not answer it.
            button.setAutoDefault(False)
            button.setFocusPolicy(QtCore.Qt.NoFocus)
        for button in (self.block, self.allow):
            button.setMinimumSize(120, 36)
        self.left = label(-1, dim=True)
        self.left.setWordWrap(False)
        buttons = QtWidgets.QHBoxLayout()
        buttons.addWidget(self.more)
        buttons.addSpacing(8)
        buttons.addWidget(self.left, 1)
        buttons.addWidget(self.block)
        buttons.addWidget(self.allow)

        page = QtWidgets.QVBoxLayout(self)
        page.setContentsMargins(24, 22, 24, 18)
        page.setSpacing(14)
        page.addLayout(head)
        for widget in (self.hint, self.source, self.details):
            page.addWidget(widget)
        page.addLayout(choice)
        page.addLayout(buttons)
        self.setFixedWidth(600)

    def _lookup(self) -> Sites:
        newest = DATABASE.resolve()  # the lists may have been updated since the last question
        if self._sites is None or newest != self._database:
            self._sites, self._database = Sites(newest), newest
        return self._sites

    def _show_question(self):
        try:
            con, sites = self._con, self._lookup()
            self._trace(con)
            app, icon = wording.asker(con) or self._apps.get_info_by_path(con.process_path, "utilities-terminal")[:2]
            question = wording.question(con, app, sites)
            self.icon.setPixmap(self._picture(icon))
            self.title.setText(question.title)
            self.about.setText(question.about)
            self.about.setVisible(bool(question.about))
            self.hint.setText(question.hint)
            self.hint.setVisible(bool(question.hint))
            tint = "{}, {}, {}".format(*COLOURS[question.level])
            self.hint.setStyleSheet(f"background-color: rgba({tint}, 36); border: 1px solid rgba({tint}, 90); border-radius: 8px; padding: 10px 12px;")
            # Point out the safe answer when there is a reason to; never the other one.
            self.block.setStyleSheet("" if question.level == "fine" else
                                     f"background-color: rgba({tint}, 70); border: 1px solid rgb({tint}); border-radius: 5px; font-weight: 600;")
            self.source.setText(question.source)
            self.source.setVisible(bool(question.source))
            self.details.setText(question.details)
            self.more.setChecked(False)
            self.details.setVisible(False)
            self.what.clear()
            for scope, text in wording.scopes(con, app, sites):
                self.what.addItem(text, scope)
            self.how_long.setCurrentIndex(0)
            self._take_clicks(False)
            self._read.start()
            self._seconds = SECONDS
            self._tick()
            self._clock.start()
            self.adjustSize()
            self.show()
        except Exception as error:  # a question that cannot be shown must not hang the firewall
            print("[bi-firewall] cannot ask:", repr(error))
            self._finish(None)

    @staticmethod
    def _trace(con):
        """Programs of the system have rules, so a question about one means that something went wrong
        (systemd-timesyncd, once at the start, for a reason not found yet). Say in the journal what the
        daemon saw. What the user's own programs do is not noted."""
        if con.user_id < 1000:
            ours = sum(1 for _ in mode.RULES.glob("000-bi-*.json"))
            print(f"[bi-firewall] asked about the system: {con.process_path!r} (process {con.process_id}, user {con.user_id}), "
                  f"{con.protocol} port {con.dst_port}; {ours} rules of bi-os on disk", flush=True)

    def _take_clicks(self, yes: bool):
        """Not at once: the window may have come up under a click that was meant for something else."""
        for button in (self.block, self.allow):
            button.setEnabled(yes)

    def _picture(self, name: str) -> QtGui.QPixmap:
        found = QtGui.QIcon.fromTheme(name)
        if found.isNull() and (file := name if name.startswith("/") else added_icon(name)):
            found = QtGui.QIcon(file)
        if found.isNull() and (path := self._apps.discover_app_icon(name)):
            found = QtGui.QIcon(path)
        if found.isNull():
            found = QtGui.QIcon.fromTheme("application-x-executable")
        return found.pixmap(56, 56)

    def _toggle_details(self, shown: bool):
        self._pause()
        self.details.setVisible(shown)
        self.adjustSize()

    def _tick(self):
        self.left.setText(f"Blocks by itself in {self._seconds} s")
        if self._seconds == 0:
            self._timed_out = True
            return self._answer("deny")
        self._seconds -= 1

    def _pause(self):
        """Someone is reading: no hurry."""
        self._clock.stop()
        self.left.setText("")

    def mousePressEvent(self, event):
        if self.allow.isEnabled():  # a stray click is nobody reading
            self._pause()
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        event.accept()  # no answers by keyboard, see above

    def closeEvent(self, event):
        event.ignore()
        self._answer("deny")

    def _answer(self, action: str):
        if self._answered.is_set():
            return
        rule = None
        try:
            # Nobody there: leave it blocked for a minute, instead of asking again at once.
            scope, duration = ("site", "1m") if self._timed_out else (self.what.currentData(), self.how_long.currentData())
            made = rules.answer(self._con, self._lookup(), scope, action, duration)
            rule = self._message(made)
            self._recent.append((time.monotonic() + JUST, made["operator"], rule))
            if self._timed_out:
                subprocess.Popen(["notify-send", "--app-name=Firewall", "--icon=security-medium", "Blocked for now",
                                  self.title.text().replace(" wants to connect", " wanted to connect") + ", and nobody answered. It can ask again in a minute."])
        except Exception as error:
            print("[bi-firewall] cannot make a rule:", repr(error))
        self._finish(rule)

    def _finish(self, rule):
        self._clock.stop()
        self.hide()
        self._rule = rule
        self._answered.set()

    def _message(self, made: dict):
        """Our rule, in the form in which OpenSnitch sends it to its daemon."""
        site = next((o["data"] for o in made["operator"]["list"] if o["operand"].startswith("dest.")), "everything")
        name = f"{made['action']}-{self._con.process_path.rsplit('/', 1)[-1]}-{site if len(site) < 60 else self.what.currentText()}"
        rule = ui_pb2.Rule(created=int(datetime.now().timestamp()), enabled=True, action=made["action"], duration=made["duration"],
                           description=self.title.text())
        operator = made["operator"]
        rule.operator.type, rule.operator.operand, rule.operator.data = operator["type"], operator["operand"], operator["data"]
        if operator["list"]:
            rule.operator.data = json.dumps(operator["list"])
            rule.operator.list.extend(ui_pb2.Operator(**each) for each in operator["list"])
        rule.name = "".join(c if c.isalnum() or c in ".-" else "-" for c in name).strip("-")[:120]
        if not self._rules.exists(rule, self._peer):
            rule.name = self._rules.new_unique_name(rule.name, self._peer, "")
        return rule
