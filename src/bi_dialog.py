"""Our own questions: like kdialog, with the same words and answers, but each window has the name
and the icon of the program it is about. kdialog calls every window "kdialog", and Plasma shows
that program's icon whatever it is told.

    bi-dialog --desktopfile ENTRY --title TITLE [--yes-label X] [--no-label X] [--continue-label X] --KIND TEXT [MORE ...]
"""
import argparse
import configparser
import sys
from pathlib import Path

from PyQt6.QtCore import QSocketNotifier, Qt
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton, QRadioButton,
                             QVBoxLayout, QWidget)

from bi_look import Look

WIDTH = 460
ENTRIES = [Path(folder, "applications") for folder in ("/usr/local/share", "/usr/share")]
TELL = ("msgbox", "sorry", "error")
ASK = ("yesno", "warningyesno", "warningcontinuecancel")
ENTER = ("inputbox", "password", "newpassword")
CHOOSE = ("menu", "radiolist", "checklist")


def icon_of(entry: str) -> str:
    for folder in ENTRIES:
        file = configparser.RawConfigParser(strict=False)
        file.optionxform = str
        if file.read(folder / f"{entry}.desktop", "utf-8"):
            return file.get("Desktop Entry", "Icon", fallback=entry)
    return entry


class Window(QDialog):
    """A picture, a text, and what is asked for below it."""

    def __init__(self, title: str, icon: str, text: str):
        super().__init__()
        self.setWindowTitle(title)
        self.setWindowIcon(QIcon.fromTheme(icon))
        picture = QLabel()
        picture.setPixmap(QIcon.fromTheme(icon).pixmap(48, 48))
        self.about = QLabel(text, wordWrap=True, textFormat=Qt.TextFormat.PlainText)
        self.about.setMinimumWidth(WIDTH - 48 - 16 - 2 * 24)
        self.body = QVBoxLayout()
        self.body.setSpacing(12)
        self.body.addWidget(self.about)
        across = QHBoxLayout()
        across.setSpacing(16)
        across.addWidget(picture, 0, Qt.AlignmentFlag.AlignTop)
        across.addLayout(self.body, 1)
        self.page = QVBoxLayout(self)
        self.page.setContentsMargins(24, 22, 24, 18)
        self.page.setSpacing(18)
        self.page.addLayout(across)
        self.setMinimumWidth(WIDTH)


class Question(Window):
    def __init__(self, title: str, icon: str, kind: str, text: str, more: list[str], labels: dict[str, str]):
        super().__init__(title, icon, text)
        self.kind, self.fields, self.choices = kind, [], []
        if kind in ENTER:
            self._fields(more)
        elif kind in CHOOSE:
            self._choices(more)
        row = QHBoxLayout()
        row.addStretch(1)
        self.yes = self._button(row, labels["yes"], self.accept)
        no = None if kind in TELL else self._button(row, labels["no"], self.reject)
        # A warning is not waved through by a stray Enter.
        first = no if kind.startswith("warning") else self.yes
        first.setDefault(True)
        self.page.addLayout(row)
        self._look()
        (self.fields or [c for c in self.choices if c.isChecked()] or self.choices or [first])[0].setFocus()

    def _button(self, row: QHBoxLayout, label: str, then) -> QPushButton:
        button = QPushButton(label, autoDefault=False)
        button.setMinimumSize(96, 34)
        button.clicked.connect(then)
        row.addWidget(button)
        return button

    def _fields(self, more: list[str]) -> None:
        for hint in ("", "The same again")[:2 if self.kind == "newpassword" else 1]:
            field = QLineEdit(placeholderText=hint)
            if self.kind != "inputbox":
                field.setEchoMode(QLineEdit.EchoMode.Password)
            field.textChanged.connect(self._look)
            self.body.addWidget(field)
            self.fields.append(field)
        if more:
            self.fields[0].setText(more[0])

    def _choices(self, more: list[str]) -> None:
        width = 2 if self.kind == "menu" else 3
        rows = [more[i:i + width] for i in range(0, len(more), width)]
        only_one, box = QButtonGroup(self), QWidget()
        inside = QVBoxLayout(box)
        inside.setContentsMargins(0, 0, 0, 0)
        for number, (tag, label, *state) in enumerate(rows):
            choice = (QCheckBox if self.kind == "checklist" else QRadioButton)(label.replace("&", "&&"), objectName="choice")
            choice.tag = tag
            if self.kind != "checklist":
                only_one.addButton(choice)
            choice.setChecked(state == ["on"] or self.kind == "menu" and number == 0)
            inside.addWidget(choice)
            self.choices.append(choice)
        self.body.addWidget(box)

    def _look(self) -> None:
        if self.kind == "newpassword":
            first, second = (field.text() for field in self.fields)
            self.yes.setEnabled(bool(first) and first == second)

    def answer(self) -> str | None:
        if self.fields:
            return self.fields[0].text()
        if self.choices:
            return " ".join(choice.tag for choice in self.choices if choice.isChecked())
        return None


class Progress(Window):
    """Reads "PERCENT<tab>TEXT" lines until there are no more. Closing the window only hides it: the work goes on."""

    def __init__(self, title: str, icon: str, text: str):
        super().__init__(title, icon, text)
        self.bar = QProgressBar(maximum=0)  # which only moves, until there is a number to show
        self.body.addWidget(self.bar)
        self._heard = QSocketNotifier(sys.stdin.fileno(), QSocketNotifier.Type.Read, self)
        self._heard.activated.connect(self._read)

    def _read(self) -> None:
        line = sys.stdin.readline()
        if not line:
            self._heard.setEnabled(False)
            return QApplication.exit(0)
        self.step(line)

    def step(self, line: str) -> None:
        percent, _, text = line.rstrip("\n").partition("\t")
        self.bar.setMaximum(100)
        self.bar.setValue(int(percent))
        self.about.setText(text)

    def reject(self) -> None:
        self.hide()


def main(words: list[str] | None = None) -> int:
    read = argparse.ArgumentParser(prog="bi-dialog", allow_abbrev=False)
    for name in ("desktopfile", "title"):
        read.add_argument(f"--{name}", required=True)
    for name in ("yes-label", "no-label", "continue-label"):
        read.add_argument(f"--{name}")
    kinds = read.add_mutually_exclusive_group(required=True)
    for kind in (*TELL, *ASK, *ENTER, *CHOOSE, "progressbar"):
        kinds.add_argument(f"--{kind}", dest="kind", action="store_const", const=kind)
    read.add_argument("text")
    read.add_argument("more", nargs="*")
    said = read.parse_args(words)

    app = QApplication.instance() or QApplication(["bi-dialog"])
    app.setDesktopFileName(said.desktopfile)
    QIcon.setThemeName(Look().icons())
    icon = icon_of(said.desktopfile)
    if said.kind == "progressbar":
        app.setQuitOnLastWindowClosed(False)
        window = Progress(said.title, icon, said.text)
        window.show()
        return app.exec()
    asks = said.kind.endswith("yesno")
    labels = {"yes": said.yes_label or said.continue_label or ("Yes" if asks else "Continue" if said.kind.endswith("cancel") else "OK"),
              "no": said.no_label or ("No" if asks else "Cancel")}
    window = Question(said.title, icon, said.kind, said.text, said.more, labels)
    if window.exec() != QDialog.DialogCode.Accepted:
        return 1
    answer = window.answer()
    if answer is not None:
        print(answer, flush=True)
    return 0
