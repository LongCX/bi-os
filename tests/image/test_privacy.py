"""Apps ask before they read the clipboard, film or listen."""
import re
import subprocess

import pytest


def test_the_window_starts_as_its_own_group(rootfs):
    file = rootfs / "usr/bin/bi-privacy"
    group = re.search(r"^bi-privacy:[^:]*:(\d+):", (rootfs / "etc/group").read_text(), re.M)
    assert file.stat().st_mode & 0o7777 == 0o2755
    assert file.stat().st_gid == int(group[1]) < 1000


def test_the_guard_is_there_and_on(rootfs):
    assert (rootfs / "usr/lib/bi-os/guard.bpf.o").read_bytes()[18:20] == b"\xf7\x00"  # code for the kernel
    assert (rootfs / "etc/systemd/system/multi-user.target.wants/bi-privacyd.service").is_symlink()
    config = next((rootfs / "boot").glob("config-*")).read_text()
    assert "CONFIG_BPF_LSM=y" in config and re.search(r'^CONFIG_LSM="[^"]*\bbpf\b', config, re.M)


def test_the_plugin_fits_this_kwin(rootfs):
    # KWin loads plugins only if they were built for exactly its version.
    plugin = (rootfs / "usr/lib/x86_64-linux-gnu/qt6/plugins/kwin/plugins/bi-clipboard.so").read_bytes()
    version = subprocess.run(["dpkg-query", f"--admindir={rootfs}/var/lib/dpkg", "-W", "-f=${Version}", "kwin-wayland"], check=True, capture_output=True, text=True).stdout
    wanted = re.search(r"(\d+\.\d+\.\d+)", version)[1]
    assert f"org.kde.kwin.PluginFactoryInterface{wanted}".encode() in plugin


def test_the_clipboard_has_no_other_memory(rootfs):
    klipper = (rootfs / "etc/xdg/klipperrc").read_text()
    assert "NoEmptyClipboard=false" in klipper and "KeepClipboardContents=false" in klipper
    assert "0=clipboard" in (rootfs / "etc/skel/.config/fcitx5/config").read_text()


def test_recording_waits_for_an_answer(rootfs):
    config = (rootfs / "etc/wireplumber/wireplumber.conf.d/50-bi-privacy.conf").read_text()
    assert "bi.privacy = required" in config
    assert (rootfs / "usr/share/wireplumber/scripts/bi-privacy.lua").exists()


def test_sources_are_not_in_the_image(rootfs):
    assert not (rootfs / "usr/lib/bi-os/bi_clipboard").exists()
    assert not (rootfs / "usr/lib/bi-os/bi_privacy/native").exists()


CLICK = """
import sys; sys.path.insert(0, "/usr/lib/bi-os")
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication
from pathlib import Path
from bi_privacy import agent as module
from bi_privacy.permissions import Program, running
app = QApplication([]); module.tell = lambda *a: None
agent = module.agent = module.Agent(); agent.permissions = module.Permissions(Path("/tmp/never/written.json"))
heard = []
import os
for kind, button in (("clipboard", "allow"), ("camera", "block"), ("microphone", "allow")):
    agent.decide(os.getpid(), "/usr/bin/true", kind, lambda allowed, kind=kind: heard.append((kind, allowed)))
def press(names=iter(("allow", "block", "allow"))):
    name = next(names, None)
    if name is None or agent._window is None:
        return app.quit()
    getattr(agent._window, name).click(); QTimer.singleShot(1800, press)
QTimer.singleShot(1800, press); app.exec(); print(heard)
"""


def test_every_question_gets_its_own_answer_and_the_window_survives_the_click(rootfs):
    # In a corner of its own, with a /proc: that is where it looks up who asks.
    inside = 'mount -t proc proc "$1/proc" && exec chroot "$1" env -i HOME=/tmp PATH=/usr/bin QT_QPA_PLATFORM=offscreen python3 -c "$2"'
    done = subprocess.run(["unshare", "--mount", "--pid", "--fork", "sh", "-c", inside, "sh", rootfs, CLICK], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-500:]
    assert done.stdout.strip() == "[('clipboard', True), ('camera', False), ('microphone', True)]"


SILENT = """
import sys; sys.path.insert(0, "/usr/lib/bi-os")
from PyQt6.QtWidgets import QApplication
from bi_privacy import agent as module
app = QApplication([]); said = []; module.tell = lambda title, text: said.append(title)
class Guard: connected = %s
module.guard = Guard(); module.Agent().check(); print(said)
"""


def test_it_says_so_when_a_gatekeeper_is_missing(rootfs):
    inside = 'mount -t proc proc "$1/proc" && exec chroot "$1" env -i HOME=/tmp PATH=/usr/bin QT_QPA_PLATFORM=offscreen dbus-run-session -- python3 -c "$2"'

    def said(connected):
        done = subprocess.run(["unshare", "--mount", "--pid", "--fork", "sh", "-c", inside, "sh", rootfs, SILENT % connected], capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stderr[-500:]
        return done.stdout.strip()
    # There is no KWin here at all, which is what a KWin without our plugin looks like.
    assert said(False) == "['The clipboard is not guarded', 'The camera and the microphone are not guarded']"
    assert said(True) == "['The clipboard is not guarded']"


LATE = """
import sys; sys.path.insert(0, "/usr/lib/bi-os")
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon
from bi_privacy import agent as module
app = QApplication([]); there = [False]; shown = []
QSystemTrayIcon.isSystemTrayAvailable = staticmethod(lambda: there[0])
QSystemTrayIcon.show = lambda self: shown.append(there[0])
module.agent = module.Agent(); tray = module.Tray(patience=50)
QTimer.singleShot(200, lambda: there.__setitem__(0, True)); QTimer.singleShot(600, app.quit); app.exec(); print(shown)
"""


def test_the_icon_waits_for_the_status_bar(rootfs):
    inside = 'mount -t proc proc "$1/proc" && exec chroot "$1" env -i HOME=/tmp PATH=/usr/bin QT_QPA_PLATFORM=offscreen python3 -c "$2"'
    done = subprocess.run(["unshare", "--mount", "--pid", "--fork", "sh", "-c", inside, "sh", rootfs, LATE], capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "[True]", done.stderr[-500:]


def test_the_vault_keeps_what_the_user_chose(rootfs):
    # The vault keeps folders. A file that is named there would turn into an empty folder,
    # and nothing could be saved in it any more.
    import tomllib
    paths = [path for item in tomllib.loads((rootfs / "usr/share/bi-os/vault-items.toml").read_text())["item"] for path in item["paths"]]
    for path in paths:
        here = rootfs / path.replace("~", "etc/skel").lstrip("/")
        assert here.is_dir() or not here.exists(), path
        assert not path.endswith((".json", "rc", ".conf")), path
    assert "~/.config/bi-privacy" in paths
    guard = (rootfs / "usr/lib/x86_64-linux-gnu/qt6/plugins/kwin/plugins/bi-clipboard.so").read_bytes()
    assert "bi-privacy/settings".encode("utf-16-le") in guard
    agent = (rootfs / "usr/lib/bi-os/bi_privacy/agent.py").read_text()
    assert '".config/bi-privacy/settings"' in agent and '".config/bi-privacy/apps.json"' in agent


TWO = """
import sys; sys.path.insert(0, "/usr/lib/bi-os")
import os, time
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication
from pathlib import Path
from bi_privacy import agent as module
from bi_question import Turn
app = QApplication([]); module.tell = lambda *a: None
agent = module.agent = module.Agent(); agent.permissions = module.Permissions(Path("/tmp/never/written.json"))
heard, firewall = [], Turn()
assert firewall.mine()
agent.decide(os.getpid(), "/usr/bin/true", "camera", heard.append)
def wait(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end: app.processEvents(); time.sleep(.02)
wait(.6); print("covered", agent._window is None)
firewall.over(); wait(.4); print("shown", agent._window.isVisible(), firewall.mine())
agent._window.allow.click(); wait(.2); print("stray click", heard)
wait(1.2); agent._window.allow.click(); wait(.4); print("click", heard, firewall.mine())
"""


def test_a_question_waits_for_the_firewall_and_takes_no_click_that_was_meant_for_something_else(rootfs):
    inside = 'mount -t proc proc "$1/proc" && exec chroot "$1" env -i HOME=/tmp XDG_RUNTIME_DIR=/tmp PATH=/usr/bin QT_QPA_PLATFORM=offscreen python3 -c "$2"'
    done = subprocess.run(["unshare", "--mount", "--pid", "--fork", "sh", "-c", inside, "sh", rootfs, TWO], capture_output=True, text=True, timeout=60)
    assert done.stdout.splitlines() == ["covered True", "shown True False", "stray click []", "click [True] True"], done.stderr[-800:]


REMINDER = """
import sys; sys.path.insert(0, "/usr/lib/bi-os")
import os
from PyQt6.QtWidgets import QApplication
from pathlib import Path
from bi_privacy import agent as module
app = QApplication([]); said, heard, now = [], [], [100.0]; module.tell = lambda title, text: said.append((title, text))
agent = module.agent = module.Agent(); agent.permissions = module.Permissions(Path("/tmp/never/written.json"), clock=lambda: now[0])
program = module.running(os.getpid(), "/usr/bin/true")
for kind in ("camera", "clipboard"):
    agent.permissions.answer(program, kind, False, "once")
now[0] += 20
for kind in ("camera", "camera", "clipboard"):
    agent.decide(os.getpid(), "/usr/bin/true", kind, heard.append)
print(heard, said)
"""


def test_a_camera_that_stays_dark_after_a_missed_question_is_explained(rootfs):
    inside = 'mount -t proc proc "$1/proc" && exec chroot "$1" env -i HOME=/tmp PATH=/usr/bin QT_QPA_PLATFORM=offscreen python3 -c "$2"'
    done = subprocess.run(["unshare", "--mount", "--pid", "--fork", "sh", "-c", inside, "sh", rootfs, REMINDER], capture_output=True, text=True, timeout=60)
    assert "[False, False, False]" in done.stdout, done.stderr[-800:]
    assert done.stdout.count("is still blocked") == 1 and "in 40 seconds" in done.stdout and "camera" in done.stdout and "copied" not in done.stdout


CLOSED = """
import sys; sys.path.insert(0, "/usr/lib/bi-os")
import os
from PyQt6.QtWidgets import QApplication
from pathlib import Path
from bi_privacy import agent as module
app = QApplication([]); said, heard = [], []; module.tell = lambda title, text: said.append((title, text))
agent = module.agent = module.Agent(); agent.permissions = module.Permissions(Path("/tmp/never/written.json"))
agent.decide(os.getpid(), "/usr/bin/true", sys.argv[2], heard.append)
agent._window.how_long.setCurrentIndex(agent._window.how_long.findData(sys.argv[1])); agent._window.close()
print(heard, said)
"""


@pytest.mark.parametrize("scope, kind, words", [("run", "camera", "use the camera until it closes"), ("session", "microphone", "listen to the microphone until you restart"),
                                                ("once", "clipboard", "can ask again in a minute")])
def test_closing_a_question_says_what_that_means(rootfs, scope, kind, words):
    # It looks like "later", but it is a no for as long as the question says.
    inside = 'mount -t proc proc "$1/proc" && exec chroot "$1" env -i HOME=/tmp PATH=/usr/bin QT_QPA_PLATFORM=offscreen python3 -c "$2" "$3" "$4"'
    done = subprocess.run(["unshare", "--mount", "--pid", "--fork", "sh", "-c", inside, "sh", rootfs, CLOSED, scope, kind], capture_output=True, text=True, timeout=60)
    assert "[False]" in done.stdout and words in done.stdout, done.stdout + done.stderr[-600:]
