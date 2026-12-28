"""An editor widget that input methods can work with. Added to Note## by bi-os.

QScintilla tells the input method where the cursor is in bytes instead of letters, says
nothing when the text changes, and ignores being asked to replace letters. Ngó Sen then has
to press Backspace for the user and wait: a fifth of a second for every marked letter, and
when the computer is busy the Backspace comes too late and takes the new letter away.
This does what Qt's own text boxes do.
"""
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QGuiApplication, QInputMethodEvent
from PyQt6.Qsci import QsciScintilla

Query = Qt.InputMethodQuery


def _units(text: str) -> int:
    """How long Qt finds this text: letters outside the first 65536, like emoji, count twice."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


class InputMethodEditor(QsciScintilla):
    def __init__(self, *args):
        super().__init__(*args)
        self._in_key = False
        self._news = QTimer(self, singleShot=True, interval=0)
        self._news.timeout.connect(self._tell)
        self.textChanged.connect(self._changed)
        self.cursorPositionChanged.connect(self._changed)

    def _changed(self, *_):
        # The text changes before the cursor moves. Never report the state in between.
        if not self._in_key:
            self._news.start()

    def _tell(self):
        if self.hasFocus():
            QGuiApplication.inputMethod().update(Query.ImQueryInput)

    def _one_cursor(self) -> bool:
        return self.SendScintilla(self.SCI_GETSELECTIONS) == 1

    def keyPressEvent(self, event):
        self._in_key = True
        try:
            super().keyPressEvent(event)
        finally:
            self._in_key = False
        self._tell()

    def inputMethodQuery(self, query):
        if query not in (Query.ImSurroundingText, Query.ImCursorPosition, Query.ImAnchorPosition) or not self._one_cursor():
            return super().inputMethodQuery(query)
        line, column = self.getCursorPosition()
        text = self.text(line).rstrip("\r\n\0")
        if query == Query.ImSurroundingText:
            return text
        if query == Query.ImAnchorPosition and self.hasSelectedText():
            first_line, first, last_line, last = self.getSelection()
            other_line, other = (first_line, first) if (line, column) == (last_line, last) else (last_line, last)
            column = other if other_line == line else 0 if other_line < line else len(text)
        return _units(text[:column])

    def inputMethodEvent(self, event):
        if not event.replacementLength() or self.isReadOnly() or not self._one_cursor():
            super().inputMethodEvent(event)
            return self._tell()
        self._in_key = True
        self.beginUndoAction()
        try:
            if self.hasSelectedText():
                self.removeSelectedText()
            line, column = self.getCursorPosition()
            row = self.text(line).rstrip("\r\n\0").encode("utf-16-le", "surrogatepass")
            start = max(0, _units(self.text(line)[:column]) + event.replacementStart())
            ends = [len(row[:2 * place].decode("utf-16-le", "ignore")) for place in (start, start + event.replacementLength())]
            self.setSelection(line, ends[0], line, ends[1])
            self.removeSelectedText()
            rest = QInputMethodEvent(event.preeditString(), event.attributes())
            rest.setCommitString(event.commitString())
            super().inputMethodEvent(rest)
        finally:
            self.endUndoAction()
            self._in_key = False
        event.accept()
        self._tell()
