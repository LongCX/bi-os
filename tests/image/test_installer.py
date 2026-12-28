"""The installer's settings. Whether they work is for tests/vm/test_install.py."""
import re
import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def conf(rootfs):
    return lambda name: (rootfs / "etc/calamares" / name).read_text()


def steps(conf):
    return re.findall(r"^  - (\S+)$", conf("settings.conf"), re.M)


def test_every_step_exists(rootfs, conf):
    modules = {p.name for p in (rootfs / "usr/lib/x86_64-linux-gnu/calamares/modules").iterdir()}
    for step in steps(conf):
        name, _, instance = step.partition("@")
        assert name in modules, step
        if instance:
            assert f"id: {instance}" in conf("settings.conf")


def test_the_installer_sends_nothing_out(conf, rootfs):
    # No location lookup, no "is the internet there" request.
    for p in (rootfs / "etc/calamares").rglob("*.conf"):
        assert not re.search(r"https?://", p.read_text()), p.name


def test_the_clock_and_language_are_left_as_they_are(conf, rootfs):
    # The installer's location page knows no UTC and quietly picks New York.
    assert not {"locale", "localecfg", "localeq"} & set(steps(conf))
    assert (rootfs / "etc/localtime").readlink().name == "UTC"
    assert "LANG=en_US.UTF-8" in (rootfs / "etc/default/locale").read_text()


def test_encryption_is_offered_and_ticked(conf):
    text = conf("modules/partition.conf")
    assert "enableLuksAutomatedPartitioning: true" in text and "preCheckEncryption: true" in text
    assert "luksGeneration: luks2" in text and "noEncrypt: true" in text


def test_the_new_user_must_log_in(conf):
    assert "doAutologin: false" in conf("modules/users.conf")


def test_the_live_parts_are_removed_before_the_boot_files_are_made(conf):
    order = steps(conf)
    assert order.index("shellprocess@tidy") < order.index("initramfs") < order.index("bootloader")


def test_only_our_installer_is_in_the_menu(rootfs):
    assert not (rootfs / "usr/share/applications/calamares.desktop").exists() or \
        "NoDisplay=true" in (rootfs / "usr/local/share/applications/calamares.desktop").read_text()
    assert (rootfs / "usr/share/applications/bi-install.desktop").exists()
    assert (rootfs / "usr/bin/bi-install").stat().st_mode & 0o111


def test_logo_files_exist(rootfs, conf):
    folder = rootfs / "etc/calamares/branding/bi"
    for name in re.findall(r'"([\w-]+\.(?:png|qml))"', conf("branding/bi/branding.desc")):
        assert (folder / name).exists(), name


def test_menu_has_no_clutter(rootfs):
    for name in ("vim", "org.fcitx.fcitx5-migrator", "kbd-layout-viewer5", "calamares"):
        assert "NoDisplay=true" in (rootfs / f"usr/local/share/applications/{name}.desktop").read_text()


def test_the_computer_stays_awake_while_installing(rootfs):
    assert "systemd-inhibit --what=idle:sleep" in (rootfs / "usr/bin/bi-install").read_text()


def test_the_spare_boot_loader_stays_the_signed_one(conf):
    # By default Calamares copies GRUB over the signed shim that grub-install put in
    # EFI/BOOT, and Secure Boot then refuses to start the disk on its own.
    assert "installEFIFallback: false" in conf("modules/bootloader.conf")


LEGEND = """
import re
from PyQt6 import QtCore, QtGui, QtWidgets
app = QtWidgets.QApplication(["x"])
class Drawn(QtWidgets.QAbstractScrollArea):  # the way the installer draws its partitions: on the part that would scroll
    def paintEvent(self, event):
        painter = QtGui.QPainter(self.viewport())
        for y, colour in enumerate((QtCore.Qt.GlobalColor.black, QtCore.Qt.GlobalColor.gray, QtCore.Qt.GlobalColor.red)):
            painter.setPen(QtGui.QColor(colour)); painter.drawLine(0, y, 20, y)
class PartitionLabelsView(Drawn): pass
app.setStyleSheet(open("/etc/calamares/branding/bi/stylesheet.qss").read())
for kind in PartitionLabelsView, Drawn:
    shown = kind(frameShape=QtWidgets.QFrame.Shape.NoFrame); shown.viewport().setAutoFillBackground(False); shown.resize(20, 9)
    picture = QtGui.QImage(20, 9, QtGui.QImage.Format.Format_RGB32); picture.fill(QtGui.QColor("#182125"))
    shown.render(picture, flags=QtWidgets.QWidget.RenderFlag.DrawChildren)
    print(*(picture.pixelColor(10, y).name() for y in (0, 1, 2, 6)))
class BootInfoWidget(QtWidgets.QWidget): pass
class DeviceInfoWidget(QtWidgets.QWidget): pass
for kind in BootInfoWidget, DeviceInfoWidget:
    box = kind(); label = QtWidgets.QLabel("EFI", box); palette = QtGui.QPalette()
    palette.setBrush(QtGui.QPalette.ColorRole.WindowText, QtGui.QColor("#4D4D4D")); label.setPalette(palette)
    label.ensurePolished(); print(label.palette().color(QtGui.QPalette.ColorRole.WindowText).name())
"""


def contrast(one, other):
    def light(colour):
        parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        return sum(share * (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4) for share, p in zip((0.2126, 0.7152, 0.0722), parts))
    high, low = sorted((light(one), light(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_the_partitions_can_be_read_before_a_disk_is_erased(rootfs):
    """The installer writes their names in black and their sizes in grey, whatever is behind them."""
    started = (rootfs / "usr/bin/bi-install").read_text().splitlines()[-1]
    preload = re.search(r"LD_PRELOAD=(\S+) calamares$", started)[1]
    done = subprocess.run(["chroot", rootfs, "env", "-i", "HOME=/tmp", "PATH=/usr/bin", "QT_QPA_PLATFORM=offscreen", f"LD_PRELOAD={preload}", "python3", "-I", "-c", LEGEND],
                          capture_output=True, text=True, timeout=60)
    legend, other, *facts = (line.split() for line in done.stdout.splitlines())
    assert len(facts) == 2 and all(contrast(colour, "#161f23") > 4.5 for colour, in facts), facts
    name, size, red, ground = legend
    assert contrast(name, ground) > 7 and contrast(size, ground) > 4.5, legend
    assert contrast(ground, "#ffffff") > 10, "a bright patch in a dark window"
    assert (red, other[:3]) == ("#ff0000", ["#000000", "#a0a0a4", "#ff0000"]), "only this, and only there"
    assert not done.stderr.count("cannot be preloaded"), done.stderr
