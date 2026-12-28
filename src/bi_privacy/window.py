"""What the user sees: the question, and the list of answers given so far."""
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton, QSizePolicy, QTreeWidget, QTreeWidgetItem, QVBoxLayout

from bi_question import READ, added_icon

from . import wording
from .permissions import Program

SECONDS = 45
COLOURS = {"fine": "127, 191, 158", "careful": "221, 181, 108"}


def label(size=0.0, bold=False, dim=False) -> QLabel:
    made = QLabel(wordWrap=True, textFormat=Qt.TextFormat.PlainText)  # nothing a program says is ever mark-up
    font = made.font()
    font.setPointSizeF(font.pointSizeF() + size)
    font.setBold(bold)
    made.setFont(font)
    if dim:
        made.setStyleSheet("color: palette(placeholder-text);")
    return made


def picture_of(icon: str) -> QIcon:
    if QIcon.hasThemeIcon(icon):
        return QIcon.fromTheme(icon)
    file = icon if icon.startswith("/") else added_icon(icon)
    return QIcon(file) if file else QIcon.fromTheme("application-x-executable")


class Ask(QDialog):
    """One question. Calls answered(allowed, scope, somebody was there) exactly once."""

    def __init__(self, program: Program, name: str, icon: str, kind: str, answered):
        super().__init__(None, Qt.WindowType.WindowStaysOnTopHint)
        self._answered, self._seconds, self.closed = answered, SECONDS, False
        question = wording.question(program, name, kind)
        self.setWindowTitle("Privacy")
        self.setWindowIcon(QIcon.fromTheme("preferences-security"))

        picture, title, hint, source = QLabel(), label(4, True), label(), label(-1, dim=True)
        picture.setFixedSize(56, 56)
        picture.setPixmap(picture_of(icon).pixmap(56, 56))
        title.setText(question.title)
        hint.setText(question.hint)
        tint = COLOURS[question.level]
        hint.setStyleSheet(f"background-color: rgba({tint}, 36); border: 1px solid rgba({tint}, 90); border-radius: 8px; padding: 10px 12px;")
        source.setText(question.source)
        head = QHBoxLayout()
        head.setSpacing(16)
        head.addWidget(picture, 0, Qt.AlignmentFlag.AlignTop)
        head.addWidget(title, 1, Qt.AlignmentFlag.AlignVCenter)

        self.how_long = QComboBox()
        for scope, text in wording.scopes(program, kind):
            self.how_long.addItem(text, scope)
        self.how_long.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        choice = QHBoxLayout()
        choice.addWidget(QLabel("My answer is for"))
        choice.addWidget(self.how_long, 1)

        self.left = label(-1, dim=True)
        self.block, self.allow = QPushButton("Block"), QPushButton("Allow")
        self.block.setStyleSheet(f"background-color: rgba({tint}, 70); border: 1px solid rgb({tint}); border-radius: 5px; font-weight: 600;")
        buttons = QHBoxLayout()
        buttons.addWidget(self.left, 1)
        for button, allowed in ((self.block, False), (self.allow, True)):
            # The window appears while the user is typing somewhere else: a stray Enter or
            # space must not answer it.
            button.setAutoDefault(False)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setMinimumSize(120, 36)
            button.clicked.connect(lambda _, allowed=allowed: self._answer(allowed, True))
            # Nor a click that was meant for what was there before.
            button.setEnabled(False)
            buttons.addWidget(button)

        page = QVBoxLayout(self)
        page.setContentsMargins(24, 22, 24, 18)
        page.setSpacing(14)
        page.addLayout(head)
        page.addWidget(hint)
        page.addWidget(source)
        page.addLayout(choice)
        page.addLayout(buttons)
        self.setFixedWidth(560)

        self._clock = QTimer(self, interval=1000)
        self._clock.timeout.connect(self._tick)
        self._tick()
        self._clock.start()
        self._read = QTimer(self, interval=READ, singleShot=True)
        self._read.timeout.connect(lambda: [button.setEnabled(True) for button in (self.block, self.allow)])
        self._read.start()

    def _tick(self):
        self.left.setText(f"Blocks by itself in {self._seconds} s")
        if self._seconds == 0:
            return self._answer(False, False)
        self._seconds -= 1

    def _answer(self, allowed: bool, present: bool):
        self._clock.stop()
        answered, self._answered = self._answered, None
        self.hide()
        if answered:
            answered(allowed, self.how_long.currentData(), present)

    def mousePressEvent(self, event):  # someone is reading: no hurry
        if self.allow.isEnabled():  # not a stray click, see above
            self._clock.stop()
            self.left.setText("")
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        event.accept()  # no answers by keyboard, see above

    def closeEvent(self, event):
        event.ignore()
        self.closed = True
        self._answer(False, True)


class Answers(QDialog):
    """Everything the user has allowed or blocked, to look at and to take back."""

    def __init__(self, permissions, name_of, forget):
        super().__init__(None)
        self._permissions, self._name_of, self._forget = permissions, name_of, forget
        self.setWindowTitle("Privacy answers")
        self.setWindowIcon(QIcon.fromTheme("preferences-security"))
        self.resize(640, 420)
        self.empty = label()
        self.empty.setText("Nothing yet. An app that wants to read what you copied, or to use the camera or the microphone, asks first; your answers appear here.")
        self.list = QTreeWidget(rootIsDecorated=False, alternatingRowColors=True)
        self.list.setHeaderLabels(["App", "Wants to use", "Your answer", "Until"])
        self.list.header().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.again = QPushButton("Ask me again")
        self.again.clicked.connect(self._take_back)
        self.list.itemSelectionChanged.connect(lambda: self.again.setEnabled(bool(self.list.selectedItems())))
        page = QVBoxLayout(self)
        page.setContentsMargins(18, 18, 18, 14)
        page.setSpacing(12)
        page.addWidget(self.empty)
        page.addWidget(self.list, 1)
        page.addWidget(self.again, 0, Qt.AlignmentFlag.AlignRight)
        self.refresh()

    def refresh(self):
        self.list.clear()
        for path, kind, allowed, scope in self._permissions.everything():
            name, icon = self._name_of(path)
            row = QTreeWidgetItem([name, wording.NAMES[kind], "Allowed" if allowed else "Blocked", "you change it" if scope == "always" else "you restart"])
            row.setIcon(0, picture_of(icon))
            row.setToolTip(0, path)
            row.setData(0, Qt.ItemDataRole.UserRole, (path, kind))
            self.list.addTopLevelItem(row)
        found = self.list.topLevelItemCount() > 0
        self.empty.setVisible(not found)
        self.list.setVisible(found)
        self.again.setVisible(found)
        self.again.setEnabled(False)

    def _take_back(self):
        for row in self.list.selectedItems():
            self._forget(*row.data(0, Qt.ItemDataRole.UserRole))
        self.refresh()
