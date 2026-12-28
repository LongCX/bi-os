"""Install to an empty disk the way a person does, then start from that disk alone."""
import subprocess
import time

import pytest

from harness import SPEED, VM

DISK_PASSWORD = "disk lotus 9"
USER_PASSWORD = "user lotus 9"
LOG = "/home/bi/.cache/calamares/session.log"
# Points in the installer's window on the 1600x900 test screen.
ERASE, PASSPHRASE, AGAIN = (494, 215), (718, 579), (943, 579)
NAME, PASSWORD, REPEAT = (583, 192), (583, 384), (790, 384)
ENCRYPT, NEXT = (494, 581), (1161, 764)
# Where the list on the left has its pink bar on each page.
PAGES = {"welcome": 245, "keyboard": 284, "partitions": 323, "users": 362, "summary": 401, "install": 440, "finish": 479}


def page(vm) -> str | None:
    screen = vm.screenshot_ppm()
    for name, y in PAGES.items():
        red, green, blue = screen[(y * 1600 + 300) * 3:][:3]
        if red > 200 and green < 180 and blue < 200:
            return name


def go_to(vm, wanted, seconds=90):
    """Press Next until this page is there. By mouse: a key pressed too early picks another language."""
    end = time.time() + seconds * SPEED
    while (now := page(vm)) != wanted:
        assert time.time() < end and now in (None, *list(PAGES)[:list(PAGES).index(wanted)]), f"on page {now} instead of {wanted}"
        if now:
            vm.click(*NEXT)
        time.sleep(3 * SPEED)
    time.sleep(2 * SPEED)


@pytest.fixture(scope="module", params=[True, False], ids=["encrypted", "plain"])
def installed(request, scratch, stick):
    disk = scratch / "hd.img"
    with open(disk, "wb") as f:
        f.truncate(40 * 1024**3)
    with VM(usb=stick, disks=[disk], entry="install", ram_mb=7424) as vm:
        install(vm, encrypted=request.param)
    with VM(usb=None, disks=[disk], ram_mb=5120) as vm:
        if request.param:
            time.sleep(25 * SPEED)  # nothing answers before the disk is open
            vm.type(DISK_PASSWORD + "\n")
        vm.wait_up(180)
        vm.until("systemctl is-active graphical.target", 180)
        vm.encrypted = request.param
        yield vm
    disk.unlink()


def install(vm, encrypted):
    vm.wait_up()
    vm.wait_desktop()
    vm.steady()
    vm.until("pgrep -x calamares", 60, "the installer")
    go_to(vm, "partitions")  # it looks at the computer first, and Next does nothing until then
    vm.click(*ERASE)
    time.sleep(4 * SPEED)
    if encrypted:
        for point in (PASSPHRASE, AGAIN):
            fill(vm, point, DISK_PASSWORD)
        time.sleep(3 * SPEED)
    else:
        vm.click(*ENCRYPT)
        time.sleep(2 * SPEED)
    go_to(vm, "users")
    fill(vm, NAME, "Lan")
    fill(vm, PASSWORD, USER_PASSWORD)
    fill(vm, REPEAT, USER_PASSWORD)
    go_to(vm, "summary")
    vm.keys("alt-i", delay=3 * SPEED)  # install, and yes, really
    vm.keys("alt-i")
    vm.until(f"grep -q 'Starting job' {LOG}", 30, "the start of the installation")
    # The last page writes how it went, whatever the outcome.
    vm.until(f"! pgrep -x calamares || grep -q 'completion: ' {LOG}", 1200, "the end of the installation")
    assert vm.ok(f"grep -q 'completion: succeeded' {LOG}"), vm.run(f"tail -60 {LOG}")
    vm.poweroff()


def fill(vm, point, text):
    vm.click(*point)
    time.sleep(0.3 * SPEED)
    vm.type(text)
    time.sleep(0.8 * SPEED)


def test_starts_from_the_disk_with_secure_boot(installed):
    assert "SecureBoot enabled" in installed.run("mokutil --sb-state")
    assert installed.run("findmnt -no SOURCE /").startswith("/dev/mapper/" if installed.encrypted else "/dev/sd")


def test_the_disk_is_encrypted_when_asked(installed):
    kinds = installed.run("lsblk -rno FSTYPE").split()
    assert ("crypto_LUKS" in kinds) == installed.encrypted
    if installed.encrypted:
        # The key must not lie on the readable part of the disk.
        assert not installed.ok("ls /crypto_keyfile.bin")
        assert "keyfile" not in installed.run("lsinitramfs /boot/initrd.img-$(uname -r)")


def test_nothing_of_the_live_system_is_left(installed):
    assert installed.run("dpkg-query -W -f='${Package}\\n' casper calamares 2>/dev/null", check=False) == ""
    assert not installed.ok("ls /usr/bin/bi-install /usr/bin/bi-vault /etc/sudoers.d/casper")
    assert installed.run("systemctl --failed --no-legend --plain") == ""


def test_the_user_has_to_log_in(installed):
    assert installed.run("getent passwd 1000 | cut -d: -f1") == "lan"
    assert not installed.ok("pgrep -u lan -x plasmashell")
    assert not installed.ok("grep -rqs '^User=' /etc/sddm.conf /etc/sddm.conf.d")
    assert not installed.ok("runuser -u lan -- sudo -n true")


def test_clock_firewall_and_dns_as_in_the_live_system(installed):
    assert installed.run("date +%Z") == "UTC"
    assert "deny (incoming)" in installed.run("ufw status verbose")
    assert installed.run("systemctl is-active opensnitch apparmor systemd-resolved").split() == ["active"] * 3
    assert "+DNSOverTLS" in installed.run("resolvectl status | head -4")


def test_the_user_gets_our_settings(installed):
    assert installed.ok("test -e /home/lan/.config/fcitx5/conf/ngosen.conf")
    assert installed.ok("ls -d /home/lan/.config/BraveSoftware/Brave-Browser/Default/Extensions/*")


def test_kernel_updates_keep_coming(installed):
    policy = installed.run("apt-cache policy linux-image-generic-hwe-26.04")
    assert "Installed: 7." in policy
    assert installed.ok("grep -q stonking /etc/apt/sources.list")
