"""The window in which the user picks one of the three modes."""
import subprocess
import sys

from PyQt5 import QtCore, QtGui, QtWidgets

from . import mode
from .sites import DATABASE
from .ui import dress

TEXTS = {
    "strict": ("Strict", "Ask me every time a program wants to reach something new. Safest; expect many questions in the first days."),
    "normal": ("Normal", "Let installed programs reach well-known sites, and ask about the rest: unknown sites, trackers, bare addresses, scripts and Windows programs."),
    "open": ("Open", "Let everything out without asking. You are not protected, and the firewall icon has an exclamation mark to remind you."),
}
WIDTH = 580
COLOURS = {"strict": "#27ae60", "normal": "#2980b9", "open": "#da4453"}  # KDE's green, blue and red; they show on light and on dark


class Card(QtWidgets.QFrame):
    picked = QtCore.pyqtSignal(str)

    def __init__(self, name: str, texts: tuple[str, str], colour: str):
        super().__init__()
        self.name, self.colour, self.chosen = name, colour, False
        title, about = (QtWidgets.QLabel(text, wordWrap=True) for text in texts)
        font = title.font()
        font.setPointSizeF(font.pointSizeF() + 2)
        font.setBold(True)
        title.setFont(font)
        self.title = title
        about.setStyleSheet("color: palette(placeholder-text); border: 0; background: transparent;")
        about.setMinimumHeight(about.heightForWidth(WIDTH - 2 * 24 - 2 * 18 - 4))  # or Qt cuts off the second line
        words = QtWidgets.QVBoxLayout(self)
        words.setContentsMargins(18, 14, 18, 14)
        words.setSpacing(4)
        words.addWidget(title)
        words.addWidget(about)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self.setAccessibleName(". ".join(texts))

    def mark(self, chosen: bool):
        colour, self.chosen = self.colour, chosen
        self.setStyleSheet(f"Card {{ border: {2 if chosen else 1}px solid {colour if chosen else 'rgba(127, 127, 127, 90)'}; border-radius: 10px; "
                           f"background-color: palette({'alternate-base' if chosen else 'base'}); }}")
        self.title.setStyleSheet(f"border: 0; background: transparent; color: palette(text);")

    def mousePressEvent(self, _event):
        self.picked.emit(self.name)

    def keyPressEvent(self, event):
        # Enter picks, and a second time it is for the button of the window.
        if event.key() == QtCore.Qt.Key_Space or event.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter) and not self.chosen:
            return self.picked.emit(self.name)
        super().keyPressEvent(event)


class Chooser(QtWidgets.QDialog):
    def __init__(self, now: str):
        super().__init__()
        self.setWindowTitle("Outgoing connections")
        self.chosen = self.now = now
        page = QtWidgets.QVBoxLayout(self)
        page.setContentsMargins(24, 22, 24, 18)
        page.setSpacing(10)
        head = QtWidgets.QLabel("What may programs on this computer connect to?")
        font = head.font()
        font.setPointSizeF(font.pointSizeF() + 3)
        font.setBold(True)
        head.setFont(font)
        page.addWidget(head)
        page.addSpacing(4)
        self.cards = [Card(name, TEXTS[name], COLOURS[name]) for name in mode.MODES]
        for card in self.cards:
            card.picked.connect(self._pick)
            page.addWidget(card)
        self.lists = QtWidgets.QLabel()
        self.lists.setStyleSheet("color: palette(placeholder-text);")
        self.update_lists = QtWidgets.QPushButton("Update now", flat=True)
        self.update_lists.clicked.connect(self._update)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.lists)
        row.addWidget(self.update_lists)
        row.addStretch(1)
        page.addLayout(row)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Cancel)
        self.use = buttons.addButton("Use this mode", QtWidgets.QDialogButtonBox.AcceptRole)
        buttons.button(QtWidgets.QDialogButtonBox.Cancel).setIcon(QtGui.QIcon())
        for button in buttons.buttons():
            button.setMinimumSize(110, 34)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        page.addWidget(buttons)
        self.setFixedWidth(WIDTH)
        self._pick(now)
        self._show_date()

    def _pick(self, name: str):
        self.chosen = name
        for card in self.cards:
            card.mark(card.name == name)
        self.use.setEnabled(name != self.now)

    def _show_date(self):
        try:
            day = QtCore.QDate.fromString((DATABASE.parent / "built").read_text().strip(), QtCore.Qt.ISODate).toString("dd-MM-yyyy")
        except OSError:
            day = "unknown date"
        self.lists.setText(f"Lists of known and harmful sites: {day}")

    def _update(self):
        self.update_lists.setEnabled(False)
        self.update_lists.setText("Updating …")
        self.job = QtCore.QProcess(self)
        self.job.finished.connect(self._updated)
        self.job.start("pkexec", ["/usr/lib/bi-os/bi-firewall-update", "now"])

    def _updated(self, status: int, _how):
        self.update_lists.setText("Updated" if status == 0 else "Could not update. Try again")
        self.update_lists.setEnabled(status != 0)
        self._show_date()


def choose(now: str) -> str | None:
    app = QtWidgets.QApplication(sys.argv[:1])
    dress(app)
    app.setDesktopFileName("bi-outbound")
    app.setWindowIcon(QtGui.QIcon.fromTheme("security-high"))
    window = Chooser(now)
    return window.chosen if window.exec_() and window.chosen != now else None
