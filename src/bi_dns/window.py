"""The window in which the user picks who looks up names."""
import sys

from PyQt5 import QtCore, QtGui, QtWidgets

from bi_firewall.chooser import WIDTH, Card
from bi_firewall.ui import dress

from . import core

TEXTS = {
    "quad9": ("Quad9", "A foundation in Switzerland. Keeps no record of who asked for what, and blocks known harmful sites. Needs no account."),
    "nextdns": ("NextDNS", "Your own profile at nextdns.io, with your block lists, rules and logs. Free and paid accounts work the same."),
}
COLOURS = {"quad9": "#27ae60", "nextdns": "#2980b9"}


class Chooser(QtWidgets.QDialog):
    def __init__(self, now: core.Choice | None):
        super().__init__()
        self.setWindowTitle("DNS")
        self.now, self.answer = now, None
        page = QtWidgets.QVBoxLayout(self)
        page.setContentsMargins(24, 22, 24, 18)
        page.setSpacing(10)
        page.addWidget(self._head("Who looks up the names of web sites?"))
        page.addWidget(self._small("It holds for every program. Lookups are always encrypted, and never go to anyone else."))
        page.addSpacing(4)
        self.cards = [Card(name, TEXTS[name], COLOURS[name]) for name in TEXTS]
        for card in self.cards:
            card.picked.connect(self._pick)
            page.addWidget(card)

        self.fields = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(self.fields)
        form.setContentsMargins(18, 4, 0, 4)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(8)
        self.profile = QtWidgets.QLineEdit(now[0] if now else "", placeholderText="abc123")
        self.device = QtWidgets.QLineEdit(now[1].replace("--", " ") if now else "", placeholderText="optional, shown in your NextDNS logs")
        for field in (self.profile, self.device):
            field.setMinimumHeight(32)
            field.textChanged.connect(self._look)
            field.returnPressed.connect(self._done)
        form.addRow("Profile ID", self.profile)
        form.addRow("Name of this computer", self.device)
        where = self._small(width=WIDTH - 2 * 24 - 18, text='The profile ID is on the Setup page of <a href="https://my.nextdns.io">my.nextdns.io</a>. No password or API key is needed.')
        where.setOpenExternalLinks(True)
        form.addRow(where)
        page.addWidget(self.fields)
        self.problem = QtWidgets.QLabel(wordWrap=True, visible=False)
        self.problem.setStyleSheet("color: rgb(218, 68, 83);")
        self.problem.setTextFormat(QtCore.Qt.PlainText)
        page.addWidget(self.problem)

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Cancel)
        self.use = buttons.addButton("Use this", QtWidgets.QDialogButtonBox.AcceptRole)
        buttons.button(QtWidgets.QDialogButtonBox.Cancel).setIcon(QtGui.QIcon())
        for button in buttons.buttons():
            button.setMinimumSize(110, 34)
        buttons.accepted.connect(self._done)
        buttons.rejected.connect(self.reject)
        page.addWidget(buttons)
        self.setFixedWidth(WIDTH)
        self._pick("nextdns" if now else "quad9")

    def _head(self, text):
        label = QtWidgets.QLabel(text)
        font = label.font()
        font.setPointSizeF(font.pointSizeF() + 3)
        font.setBold(True)
        label.setFont(font)
        return label

    def _small(self, text, width=WIDTH - 2 * 24):
        label = QtWidgets.QLabel(text, wordWrap=True)
        label.setStyleSheet("color: palette(placeholder-text);")
        label.setMinimumHeight(label.heightForWidth(width))  # or Qt cuts off the second line
        return label

    def _fit(self):
        self.layout().activate()
        self.setFixedHeight(self.layout().minimumSize().height())

    def _pick(self, name: str):
        self.picked = name
        for card in self.cards:
            card.mark(card.name == name)
        self.fields.setVisible(name == "nextdns")
        if name == "nextdns" and not self.profile.text():
            self.profile.setFocus()
        self._look()

    def _look(self):
        """Only offer what would change something."""
        self.problem.hide()
        self._fit()
        if self.picked == "quad9":
            return self.use.setEnabled(self.now is not None)
        typed = self.profile.text().strip().lower(), core.device(self.device.text())
        self.use.setEnabled(bool(typed[0]) and typed != self.now)

    def _done(self):
        if not self.use.isEnabled():
            return
        try:
            self.answer = (None,) if self.picked == "quad9" else ((core.profile(self.profile.text()), core.device(self.device.text())),)
        except core.Refused as error:
            self.problem.setText(str(error))
            self.problem.setMinimumHeight(self.problem.heightForWidth(WIDTH - 2 * 24))
            self.problem.show()
            self._fit()
            return
        self.accept()


def choose(now: core.Choice | None) -> tuple[core.Choice | None] | None:
    """The choice in a tuple of one, for None is Quad9; or None when the window was closed."""
    app = QtWidgets.QApplication(sys.argv[:1])
    dress(app)
    app.setDesktopFileName("bi-dns")
    app.setWindowIcon(QtGui.QIcon.fromTheme("preferences-system-network-server"))
    window = Chooser(now)
    window.exec_()
    return window.answer
