"""The window that shows how to connect, and in which the user picks who may."""
import os
import pwd
import sys

from PyQt5 import QtCore, QtGui, QtWidgets

from bi_firewall.chooser import WIDTH, Card
from bi_firewall.ui import dress

from . import core

TEXTS = {
    "lan": ("My network and Tailscale", "Computers in the same local network, and your own devices in Tailscale. A café's Wi-Fi is a local network too."),
    "tailscale": ("Only Tailscale", "Only your own devices in Tailscale, wherever they are. The best choice away from home."),
    "off": ("Nobody", "Remote desktop is off and its port is closed."),
}
COLOURS = {"lan": "#2980b9", "tailscale": "#27ae60", "off": "#7f8c8d"}
DIM, CAREFUL = "palette(placeholder-text)", "rgb(198, 92, 0)"
AT_START = "Also right after the computer has started"
ABOUT_START = "Without this, somebody has to sign in here first after a restart. With it, the computer signs in by itself and locks the screen at once; your programs already run behind the lock."
ENCRYPTED = " The disk is encrypted, so its password still has to be typed here at every start."


class Chooser(QtWidgets.QDialog):
    def __init__(self, now: str, where: dict[str, list[str]], password: bool, state: str, at_start: bool | None = None, encrypted: bool = False):
        super().__init__()
        self.setWindowTitle("Remote desktop")
        self.now, self.answer = now, None
        self.again = password and now != "off" and state != "open"
        page = QtWidgets.QVBoxLayout(self)
        page.setContentsMargins(24, 22, 24, 18)
        page.setSpacing(10)
        page.addWidget(self._text("Who may use this desktop from another computer?", 3, True))
        page.addWidget(self._how(now, where, password, state))
        page.addSpacing(4)
        self.cards = [Card(name, TEXTS[name], COLOURS[name]) for name in core.MODES]
        for card in self.cards:
            card.picked.connect(self._pick)
            page.addWidget(card)
        self.was, self.at_start = at_start, None
        if at_start is not None:
            self.at_start = QtWidgets.QCheckBox(AT_START, checked=at_start)
            self.at_start.setAccessibleDescription(ABOUT_START)
            self.at_start.toggled.connect(lambda _: self._pick(self.picked))
            about = self._text(ABOUT_START + ENCRYPTED * encrypted, colour=DIM)
            page.addSpacing(6)
            page.addWidget(self.at_start)
            page.addWidget(about)
        row = QtWidgets.QHBoxLayout()
        self.more = QtWidgets.QPushButton("Picture, sound and clipboard …")
        self.more.clicked.connect(lambda: QtCore.QProcess.startDetached("lamco-rdp-server-gui", []))
        row.addWidget(self.more)
        if not password:
            self.password = QtWidgets.QPushButton("Set a password")
            self.password.clicked.connect(lambda: self._done("password"))
            row.addWidget(self.password)
        row.addStretch(1)
        self.use = QtWidgets.QPushButton("Start again" if self.again else "Use this", default=True)
        self.use.clicked.connect(lambda: self._done(self.picked))
        close = QtWidgets.QPushButton("Close")
        close.clicked.connect(self.reject)
        row.addWidget(self.use)
        row.addWidget(close)
        for button in self.findChildren(QtWidgets.QPushButton):
            button.setMinimumHeight(34)
            button.setMinimumWidth(button.sizeHint().width() + 20)
        page.addSpacing(4)
        page.addLayout(row)
        self.setFixedWidth(WIDTH)
        self._pick(now)
        self.layout().activate()
        self.setFixedHeight(self.layout().minimumSize().height())

    def _text(self, text, bigger=0, bold=False, colour=None):
        label = QtWidgets.QLabel(text, wordWrap=True, textInteractionFlags=QtCore.Qt.TextSelectableByMouse)
        font = label.font()
        font.setPointSizeF(font.pointSizeF() + bigger)
        font.setBold(bold)
        label.setFont(font)
        if colour:
            label.setStyleSheet(f"color: {colour};")
        label.setMinimumHeight(label.heightForWidth(WIDTH - 2 * 24))  # or Qt cuts off the second line
        return label

    def _how(self, now, where, password, state):
        reach = (where["lan"] if now == "lan" else []) + where["tailscale"]
        if now == "off":
            return self._text("It is off now.", colour=DIM)
        if not password:
            return self._text("Closed for now: this account has no password, so anybody could walk in. Set one, or open the vault.", colour=CAREFUL)
        if not reach:
            return self._text("There is no network to be reached in right now.", colour=DIM)
        if state != "open":
            return self._text({"blocked": "Closed: somebody entered too many wrong passwords. ", "stopped": "Closed: the server is not running. "}[state] + "Start it again below.", colour=CAREFUL)
        return self._text(f"In Remote Desktop on the other computer, connect to  {'  or  '.join(reach)}  as  {pwd.getpwuid(os.getuid()).pw_name}, "
                          "with the password of this account. When you leave there, the screen here is locked.")

    def _pick(self, name: str):
        self.picked = name
        for card in self.cards:
            card.mark(card.name == name)
        changed = name != self.now or self.at_start is not None and name != "off" and self.at_start.isChecked() != self.was
        if self.at_start is not None:
            self.at_start.setEnabled(name != "off")
        self.use.setText("Start again" if self.again and not changed else "Use this")
        self.use.setEnabled(changed or self.again)

    def _done(self, answer: str):
        self.answer = answer
        self.accept()


def choose(now: str, where: dict[str, list[str]], password: bool, state: str, at_start: bool | None, encrypted: bool) -> tuple[str, bool | None] | None:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    dress(app)
    app.setDesktopFileName("bi-rdp")
    app.setWindowIcon(QtGui.QIcon.fromTheme("krfb"))
    window = Chooser(now, where, password, state, at_start, encrypted)
    window.exec_()
    return window.answer and (window.answer, window.at_start and window.at_start.isChecked())
