"""Update the stick from inside bi-os, then open the vault that was on it."""
import json
import subprocess
import time

import pytest

from harness import ISO, VM, make_stick

PASSWORD = "lotus root 9"


@pytest.fixture(scope="module")
def downloads(scratch):
    """The computer's disk, holding a freshly built ISO."""
    disk = scratch / "downloads.img"
    with open(disk, "wb") as f:
        f.truncate(5 * 1000**3)
    real = scratch / "real"
    real.mkdir()
    subprocess.run(["cp", "--reflink=auto", str(ISO), str(real / "bi-os.iso")], check=True)
    subprocess.run(["mkfs.ext4", "-q", "-L", "downloads", "-d", str(real), str(disk)], check=True)
    (real / "bi-os.iso").unlink()
    yield disk
    disk.unlink()


def test_updating_the_stick_keeps_the_vault(scratch, downloads):
    stick = make_stick(scratch / "update.img")
    # A stick with a vault that holds one file. The session runs in RAM, so the stick is free.
    with VM(usb=stick, disks=[downloads], ram_mb=7424) as vm:
        vm.wait_up()
        vm.wait_desktop()
        vm.run("bi-vault create", stdin=f"{PASSWORD}\n{PASSWORD}\n", timeout=120)
        vm.user("echo precious > Saved/file")
        # An open vault means the stick is busy.
        assert not vm.ok("mkdir -p /mnt/d && mount -o ro /dev/disk/by-label/downloads /mnt/d && bi-usb update --yes /mnt/d/bi-os.iso /dev/disk/by-id/usb-*")
        vm.poweroff()

    # Mark the old system, to see that it is really replaced.
    with open(stick, "r+b") as f:
        f.seek(100 * 2**20)
        f.write(b"OLD SYSTEM" * 1000)

    with VM(usb=stick, disks=[downloads], ram_mb=7424) as vm:
        vm.wait_up()
        vm.until("pgrep -f '^plymouth ask-for-password'", 60, "the vault question")
        time.sleep(10)  # until the question is drawn
        vm.type("\n")
        vm.wait_desktop()
        vm.run("mkdir -p /mnt/d && mount -o ro /dev/disk/by-label/downloads /mnt/d")
        dev = vm.run("lsblk -dnpo NAME,TRAN | awk '$2 == \"usb\" {print $1}'")
        out = vm.run(f"bi-usb update --yes /mnt/d/bi-os.iso {dev}", timeout=200)
        assert "Updated" in out
        vm.poweroff()

    with open(stick, "rb") as new, open(ISO, "rb") as old:
        new.seek(100 * 2**20), old.seek(100 * 2**20)
        assert new.read(10000) == old.read(10000)

    with VM(usb=stick, ram_mb=7424) as vm:
        vm.wait_up()
        vm.until("pgrep -f '^plymouth ask-for-password'", 60, "the vault question")
        time.sleep(10)  # until the question is drawn
        vm.type(PASSWORD + "\n")
        vm.until("grep -q '\"open\"' /run/bi-vault/status.json", 60, "the vault to open")
        assert json.loads(vm.run("bi-vault status --json"))["state"] == "open"
        assert vm.run("cat /home/bi/Saved/file") == "precious"
    stick.unlink()
