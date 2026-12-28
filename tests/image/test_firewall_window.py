"""The question of the firewall, as a real window without a screen."""
import subprocess

START = """
import sys; sys.path.insert(0, "/usr/lib/bi-os")
import threading, time
from pathlib import Path
from types import SimpleNamespace
from PyQt5 import QtCore, QtGui, QtWidgets
from bi_firewall import prompt
app = QtWidgets.QApplication([]); QtGui.QIcon.setThemeName("breeze-dark"); QtGui.QIcon.setThemeSearchPaths(["/tmp/home/.local/share/icons", "/usr/share/icons"])
prompt.DATABASE = Path("/usr/share/bi-os/firewall/sites.db")
def wait(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end: app.processEvents(); time.sleep(.02)
con = SimpleNamespace(dst_host="example.com", dst_ip="9.9.9.80", dst_port=443, process_path="/usr/bin/true", process_args=["true"], protocol="tcp",
                      process_cwd="/", process_id=1, user_id=1000, process_env={})
window = prompt.PromptDialog()
"""
TURNS = START + """
from bi_question import Turn
privacy, given = Turn(), []
assert privacy.mine()
window._message = lambda made: made["action"]
def ask():
    given.append(window.promptUser(con, True, "")[0])
threading.Thread(target=ask, daemon=True).start()
wait(.6); print("covered", not window.isVisible())
privacy.over(); wait(.5); print("shown", window.isVisible(), privacy.mine())
window.allow.click(); wait(.2); print("stray click", given)
wait(1.2); window.allow.click(); wait(.5); print("click", given, privacy.mine())
privacy.over(); wait(.4)
con = SimpleNamespace(**{**vars(con), "dst_host": "example.org"})
threading.Thread(target=ask, daemon=True).start()
wait(.6); window.allow.click(); wait(.2); print("again", len(given))
"""
ICON = START + """
window._picture("bi-auto-new-app")
print("before", window._picture("bi-auto-new-app").toImage() == window._picture("application-x-executable").toImage())
folder = Path("/tmp/home/.local/share/icons/hicolor/scalable/apps"); folder.mkdir(parents=True)
(folder / "bi-auto-new-app.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8"><rect width="8" height="8" fill="#ff0000"/></svg>')
print("after", window._picture("bi-auto-new-app").toImage().pixelColor(28, 28).name())
"""
INSIDE = ('mount -t proc proc "$1/proc" && mount -t tmpfs none "$1/tmp" && mkdir "$1/tmp/home" && exec chroot "$1" env -i HOME=/tmp/home XDG_RUNTIME_DIR=/tmp '
          'PATH=/usr/bin QT_QPA_PLATFORM=offscreen python3 -c "$2"')


def run(rootfs, program):
    done = subprocess.run(["unshare", "--mount", "--pid", "--fork", "sh", "-c", INSIDE, "sh", rootfs, program], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-1500:]
    return [line for line in done.stdout.splitlines() if not line.startswith("Themes not available")]


def test_a_question_waits_for_the_privacy_guard_and_takes_no_click_that_was_meant_for_something_else(rootfs):
    assert run(rootfs, TURNS) == ["covered True", "shown True False", "stray click []", "click ['allow'] True", "again 1"]


def test_an_app_that_was_just_added_has_its_icon(rootfs):
    # Windows programs, above all: Wine GUI adds them while the firewall's window is running.
    assert run(rootfs, ICON) == ["before True", "after #ff0000"]


STRAY = START + """
from PyQt5.QtTest import QTest
window._message = lambda made: made["action"]
threading.Thread(target=lambda: window.promptUser(con, True, ""), daemon=True).start()
wait(.4); QTest.mouseClick(window.allow, QtCore.Qt.LeftButton); print("still counting", window._clock.isActive())
wait(1); QTest.mouseClick(window, QtCore.Qt.LeftButton, pos=QtCore.QPoint(5, 5)); print("reading", window._clock.isActive())
"""


def test_only_somebody_who_reads_stops_the_clock(rootfs):
    assert run(rootfs, STRAY) == ["still counting True", "reading False"]


SERVICE = START + """
for user, path in ((991, "/usr/lib/systemd/systemd-timesyncd"), (1000, "/usr/bin/true")):
    con.user_id, con.process_path = user, path
    window._con = con; window._show_question()
"""


def test_a_question_about_the_system_leaves_a_trace(rootfs):
    """These should not come: the rules of bi-os are there for them. Nothing is noted about what the user does."""
    told = [line for line in run(rootfs, SERVICE) if "bi-firewall" in line]
    rules = len(list((rootfs / "etc/opensnitchd/rules").glob("000-bi-*.json")))
    assert told == [f"[bi-firewall] asked about the system: '/usr/lib/systemd/systemd-timesyncd' (process 1, user 991), tcp port 443; {rules} rules of bi-os on disk"]


AGAIN = START + """
window._message = lambda made: made["action"]
from bi_question import Turn
def ask(**change):
    given = []
    wanted = SimpleNamespace(**{**vars(con), **change})
    threading.Thread(target=lambda: given.append(window.promptUser(wanted, True, "")[0]), daemon=True).start()
    wait(.7)
    return given
ask(); wait(1); window.block.click(); wait(.1)
print("same", ask(process_id=2, dst_ip="9.9.9.81"), window.isVisible())
other = ask(dst_host="example.org"); print("other site", other, window.isVisible())
wait(.8); window.allow.click(); wait(.1)
other = ask(process_path="/usr/bin/false"); print("other program", other, window.isVisible())
wait(.8); window.block.click(); wait(.1)
window._recent = [(0, *rest) for _, *rest in window._recent]
print("later", ask(), window.isVisible())
"""


def test_what_was_just_answered_is_not_asked_again(rootfs):
    # Another connection of the same program can be on its way while the user is answering.
    assert run(rootfs, AGAIN) == ["same ['deny'] False", "other site [] True", "other program [] True", "later [] True"]
