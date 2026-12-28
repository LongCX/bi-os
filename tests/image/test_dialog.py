"""The questions of bi-os itself: each comes with the icon and the name of what it is about."""
import json
import subprocess

import pytest

INSIDE = 'mount -t proc proc "$1/proc"; mount -t tmpfs tmpfs "$1/tmp"; exec chroot "$1" env -i HOME=/tmp PATH=/usr/bin LANG=C.UTF-8 QT_QPA_PLATFORM=offscreen "${@:2}"'
# Opens the dialog, does what a user would, and tells what was seen and what the program would say.
USER = """
import contextlib, io, json, os, sys, traceback; sys.path.insert(0, "/usr/lib/bi-os")
from PyQt6 import QtCore, QtGui, QtTest, QtWidgets
import bi_dialog
words, steps = json.loads(sys.argv[1]), sys.argv[2]
seen, app = {}, QtWidgets.QApplication(["bi-dialog"])  # a timer needs it
QtGui.QIcon.setThemeSearchPaths(["/usr/share/icons"])  # which the desktop does
def user():
    window = QtWidgets.QApplication.activeModalWidget() or QtWidgets.QApplication.activeWindow()
    press = lambda name: next(b for b in window.findChildren(QtWidgets.QPushButton) if b.text().replace("&", "") == name).click()
    key = lambda name: QtTest.QTest.keyClick(window.focusWidget() or window, getattr(QtCore.Qt.Key, "Key_" + name))
    type_ = lambda n, text: window.findChildren(QtWidgets.QLineEdit)[n].setText(text)
    choose = lambda n: window.findChildren(QtWidgets.QAbstractButton, "choice")[n].click()
    enabled = lambda name: next(b for b in window.findChildren(QtWidgets.QPushButton) if b.text().replace("&", "") == name).isEnabled()
    seen.update(entry=app.desktopFileName(), icon=window.windowIcon().name(), title=window.windowTitle(),
                texts=[l.text() for l in window.findChildren(QtWidgets.QLabel) if l.text()])
    exec(steps)
def safely():
    try:
        user()
    except BaseException:
        traceback.print_exc(); os._exit(4)  # this is process 1 in here, which an abort does not end
def give_up():
    print("still open after", steps, file=sys.stderr, flush=True); os._exit(3)
QtCore.QTimer.singleShot(8000, give_up)
QtCore.QTimer.singleShot(300, safely)
said = io.StringIO()
with contextlib.redirect_stdout(said):
    code = bi_dialog.main(words)
print(json.dumps({**seen, "code": code, "said": said.getvalue()}))
"""


@pytest.fixture
def answer(rootfs):
    def run(words, steps):
        done = subprocess.run(["unshare", "--mount", "--pid", "--fork", "bash", "-c", INSIDE, "bash", rootfs, "python3", "-I", "-c", USER, json.dumps(words), steps],
                              capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stderr[-1500:]
        return json.loads(done.stdout)
    return run


TAILSCALE = ["--desktopfile", "bi-tailscale", "--title", "Tailscale"]


def test_it_shows_what_it_is_about(answer):
    shown = answer([*TAILSCALE, "--yes-label", "Install", "--no-label", "Cancel", "--yesno", "Not <b>installed</b> yet."], 'press("Install")')
    assert (shown["entry"], shown["icon"], shown["title"], shown["code"]) == ("bi-tailscale", "bi-app-tailscale", "Tailscale", 0)
    assert "Not <b>installed</b> yet." in shown["texts"]  # nothing in it is ever mark-up


@pytest.mark.parametrize("kind, steps, code", [
    ("yesno", 'press("No")', 1),
    ("yesno", 'key("Escape")', 1),
    ("yesno", 'key("Return")', 0),
    ("warningyesno", 'key("Return")', 1),  # a warning is not waved through by a stray Enter
    ("warningcontinuecancel", 'press("Continue")', 0),
    ("warningcontinuecancel", 'key("Escape")', 1),
    ("msgbox", 'key("Return")', 0),
    ("sorry", 'press("OK")', 0),
    ("error", 'press("OK")', 0),
])
def test_yes_and_no(answer, kind, steps, code):
    assert answer([*TAILSCALE, f"--{kind}", "Well?"], steps)["code"] == code


MENU = ["ok", "All right", "erase", "I forgot the password"]
LIST = ["wifi", "Wi-Fi networks", "on", "code", "Code", "off", "ssh", "SSH keys", "off"]


@pytest.mark.parametrize("kind, more, steps, said", [
    ("menu", MENU, 'press("OK")', "ok"),
    ("menu", MENU, 'choose(1); press("OK")', "erase"),
    ("menu", MENU, 'press("Cancel")', None),
    ("checklist", LIST, 'choose(2); press("OK")', "wifi ssh"),
    ("checklist", LIST, 'choose(0); press("OK")', ""),
    ("radiolist", LIST, 'choose(1); press("OK")', "code"),
    ("inputbox", [], 'type_(0, "ERASE"); key("Return")', "ERASE"),
    ("password", [], 'type_(0, " two words "); key("Return")', " two words "),
    ("password", [], 'key("Escape")', None),
    ("newpassword", [], 'type_(0, "lotus root"); type_(1, "lotus root"); press("OK")', "lotus root"),
])
def test_answers(answer, kind, more, steps, said):
    given = answer([*TAILSCALE, f"--{kind}", "Which?", *more], steps)
    assert (given["code"], given["said"]) == ((1, "") if said is None else (0, said + "\n"))


def test_a_new_password_has_to_be_typed_twice_the_same(answer):
    steps = 'type_(0, "lotus root"); type_(1, "lotus roof"); seen["ready"] = enabled("OK"); key("Escape")'
    assert answer([*TAILSCALE, "--newpassword", "Choose"], steps)["ready"] is False


def test_progress_is_told_line_by_line(rootfs):
    program = "import sys; sys.path.insert(0, '/usr/lib/bi-os'); import bi_dialog\n" \
              "bi_dialog.QIcon.setThemeSearchPaths(['/usr/share/icons'])\n" \
              "shown = bi_dialog.Progress.step\n" \
              "bi_dialog.Progress.step = lambda self, line: (shown(self, line), print(self.bar.value(), self.about.text(), self.windowIcon().name()))\n" \
              "start = bi_dialog.Progress.show\n" \
              "bi_dialog.Progress.show = lambda self: (start(self), print('waiting', (self.bar.minimum(), self.bar.maximum()), file=sys.stderr))\n" \
              "sys.exit(bi_dialog.main(sys.argv[1:]))"
    done = subprocess.run(["unshare", "--mount", "--pid", "--fork", "bash", "-c", INSIDE, "bash", rootfs, "python3", "-I", "-c", program, *TAILSCALE, "--progressbar", "Getting Tailscale"],
                          input="7\tDownloading …\n70\tInstalling …\n", capture_output=True, text=True, timeout=60)
    assert "waiting (0, 0)" in done.stderr  # it moves until the first number comes: some work has none
    assert (done.returncode, done.stdout.splitlines()) == (0, ["7 Downloading … bi-app-tailscale", "70 Installing … bi-app-tailscale"]), done.stderr[-1500:]


def test_every_question_names_a_menu_entry_with_an_icon(rootfs):
    """Without one the window would carry the icon of a program that is not known."""
    look = "import sys; sys.path.insert(0, '/usr/lib/bi-os')\nfrom pathlib import Path\nfrom bi_get.catalog import load\nimport bi_dialog\n" \
           "for entry in [a.entry for a in load(Path('/usr/share/bi-os/apps.toml')).values()] + sys.argv[1:]: print(entry, bi_dialog.icon_of(entry))"
    ours = ["bi-rdp", "bi-outbound", "bi-okx", "bi-dns", "bi-vault", "bi-install", "bi-syncthing"]
    shown = subprocess.run(["chroot", rootfs, "python3", "-I", "-c", look, *ours], capture_output=True, text=True, check=True).stdout.split("\n")[:-1]
    icons = {p.stem for theme in ("breeze-dark", "hicolor") for p in (rootfs / "usr/share/icons" / theme).rglob("*.*g") if p.exists()}
    assert len(shown) > len(ours) and not [line for line in shown if len(line.split()) != 2 or line.split()[1] not in icons]
