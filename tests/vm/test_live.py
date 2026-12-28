"""A session without a vault must not write one byte to any drive."""
import os
import subprocess

import pytest

from harness import VM, GuestError, make_stick


def computer_disk(path):
    """The computer's own disk: a file system and, as on many Linux PCs, a swap partition."""
    with open(path, "wb") as f:
        f.truncate(2 * 1000**3)
    subprocess.run(["sgdisk", "-n1:2048:+500M", "-t1:0657FD6D-A4AB-43C4-84E5-0933C84B4F4F",
                    "-n2:0:+1G", "-t2:8300", str(path)], check=True, capture_output=True)
    # Write the swap signature by hand: mkswap needs a device or a separate file.
    swap = path.with_suffix(".swap")
    with open(swap, "wb") as f:
        f.truncate(500 * 1024**2)
    subprocess.run(["mkswap", str(swap)], check=True, capture_output=True)
    subprocess.run(["dd", f"if={swap}", f"of={path}", "bs=1M", "seek=1", "count=1", "conv=notrunc"],
                   check=True, capture_output=True)
    os.unlink(swap)
    return path


@pytest.fixture(scope="module", params=["ram", "usb"])
def session(request, scratch):
    entry = request.param
    stick = make_stick(scratch / f"live-{entry}.img")
    disk = computer_disk(scratch / f"disk-{entry}.img")
    with VM(usb=stick, disks=[disk], entry=entry) as vm:
        vm.wait_up()
        vm.wait_desktop()
        vm.entry = entry
        yield vm
    stick.unlink(), disk.unlink()


def test_secure_boot_is_on(session):
    assert "SecureBoot enabled" in session.run("mokutil --sb-state")


def test_kernel(session):
    assert session.run("uname -r").startswith("7.3.")


def test_runs_from_where_the_menu_said(session):
    fstype = session.run("findmnt -no FSTYPE /cdrom")
    assert fstype == {"ram": "tmpfs", "usb": "iso9660"}[session.entry]


def test_no_swap(session):
    assert session.run("blkid -t TYPE=swap -o device"), "the test disk should contain swap to be tempted by"
    assert session.run("swapon --show --noheadings") == ""


def test_the_computers_disk_is_not_mounted(session):
    assert "/dev/sd" not in session.run("findmnt -rno SOURCE,TARGET | grep -v /cdrom", check=False)


def test_ram_session_lets_go_of_the_stick(session):
    if session.entry == "ram":
        assert not session.ok("findmnt -rno SOURCE | grep -q ^/dev/sd")


def test_no_partition_was_added_to_the_stick(session):
    assert "writable" not in session.run("lsblk -rno LABEL,PARTLABEL")


def test_user_and_clock(session):
    assert session.run("id -un 1000") == "bi"
    assert session.run("hostname") == "bi-os"
    assert session.run("date +%Z") == "UTC"
    assert session.run("timedatectl show -p Timezone --value") == "Etc/UTC"


def test_status_message(session):
    message = session.user("python3 -c \"import sys; sys.path.insert(0, '/usr/lib/bi-os'); import bi_session as b; "
                           "print(b.message(b.mode(), open('/proc/cmdline').read(), b.vault_status()))\"")
    assert "Clean session" in message
    assert ("You can remove" if session.entry == "ram" else "Do not remove") in message


def test_no_service_failed(session):
    assert session.run("systemctl --failed --no-legend --plain") == ""
    assert session.user("systemctl --user --failed --no-legend --plain") == ""


def test_the_desktop_came_up_whole(session):
    # It was not killed for being slow: that leaves half a status bar behind.
    asked = session.user("systemctl --user show -p TimeoutStartUSec -p NRestarts plasma-plasmashell")
    assert set(asked.split()) == {"TimeoutStartUSec=5min", "NRestarts=0"}
    session.until("runuser -u bi -- env XDG_RUNTIME_DIR=/run/user/1000 busctl --user --no-legend list | grep -q org.kde.klipper", 60)


def test_a_first_start_cut_short_leaves_the_desktop_whole(session):
    session.steady()  # behind a locked screen the desktop is only drawn once it is opened again
    names = "plasma-org.kde.plasma.desktop-appletsrc plasmashellrc"
    for seconds in (3, 9, 20, 40):
        session.user(f"systemctl --user stop plasma-plasmashell; systemctl --user reset-failed; cd /etc/skel/.config && cp {names} ~/.config/ && "
                     f"systemctl --user start --no-block plasma-plasmashell; sleep {seconds}; systemctl --user kill -s KILL plasma-plasmashell")
        try:
            session.until("runuser -u bi -- env XDG_RUNTIME_DIR=/run/user/1000 busctl --user --no-legend list | grep -q org.kde.klipper", 60)
        except GuestError:
            pytest.fail(f"cut after {seconds} s it did not come back: " + session.user(
                "busctl --user call org.freedesktop.ScreenSaver /ScreenSaver org.freedesktop.ScreenSaver GetActive; cat /sys/class/drm/*/dpms; "
                "systemctl --user status plasma-plasmashell --no-pager -n 25", check=False))
        saved = session.run("cat /home/bi/.config/plasma-org.kde.plasma.desktop-appletsrc")
        assert saved.count("\nplugin=") >= 17 and "customDateFormat=dddd dd-MM-yyyy" in saved


def test_nothing_was_written_to_any_drive(session):
    # Work a little first: files, a flush, and memory pressure that would push pages to swap.
    session.user("dd if=/dev/urandom of=big bs=1M count=200 status=none; sync")
    session.run("python3 -c 'x = bytearray(1500 * 2**20)'", timeout=60)
    session.run("sync")
    assert session.writes() == {"usb": 0, "disk0": 0}


def test_too_little_memory_is_reported(scratch):
    # Enough for the copy itself, but not for working next to it.
    stick = make_stick(scratch / "live-low.img")
    with VM(usb=stick, ram_mb=4096) as vm:
        vm.wait_up()
        assert vm.run("findmnt -no FSTYPE /cdrom") == "iso9660"
        vm.wait_desktop(300)
        assert "Not enough memory: running from USB" in vm.run(
            "python3 -c \"import sys; sys.path.insert(0, '/usr/lib/bi-os'); import bi_session as b; "
            "print(b.message(b.mode(), open('/proc/cmdline').read(), b.vault_status()))\"")
    stick.unlink()
