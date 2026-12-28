"""Screens that were switched off stay off, until the user comes back."""
import time

import pytest

from harness import SPEED, VM

MONITOR = "/sys/class/drm/card*-Virtual-1"


@pytest.fixture(scope="module")
def vm(stick):
    with VM(usb=stick, ram_mb=7424) as machine:
        machine.wait_up()
        machine.wait_desktop()
        machine.steady()
        time.sleep(60)
        yield machine


def stays_dark(vm, seconds):
    """Look every second, to be able to say when it lit up."""
    seen = vm.run(f"for i in $(seq {seconds}); do cat {MONITOR}/dpms; sleep 1; done", timeout=60).split()
    return seen == ["Off"] * seconds, seen


def switch_off(vm):
    vm.keys("shift")
    time.sleep(SPEED)
    vm.user("WAYLAND_DISPLAY=wayland-0 kscreen-doctor --dpms off")
    vm.until(f"grep -q Off {MONITOR}/dpms", 20)


def gone_for(vm, seconds):
    """What many monitors do when they fall asleep: the computer loses sight of them for a moment.

    They must not light up again."""
    vm.run(f"tell() {{ echo $1 > $(echo {MONITOR})/status; udevadm trigger --action=change --settle $(echo {MONITOR} | cut -d- -f1); }}; "
           f"tell off; cat {MONITOR}/status > /tmp/gone; sleep {seconds}; tell detect", timeout=60)
    assert vm.run("cat /tmp/gone") == "disconnected"
    assert vm.run(f"cat {MONITOR}/status") == "connected"
    dark, seen = stays_dark(vm, 3 * SPEED)
    assert dark, (seen, vm.run("journalctl -b --no-pager -o short-precise _UID=1000 | grep -iE 'kwin|powerdevil|output' | tail -15 | cut -c1-200", check=False))


@pytest.mark.parametrize("seconds", [1, 10])
def test_a_monitor_that_comes_back_stays_dark(vm, seconds):
    switch_off(vm)
    gone_for(vm, seconds)


def test_a_key_lights_it_again(vm):
    switch_off(vm)
    gone_for(vm, 1)
    vm.keys("shift")
    vm.until(f"grep -q On {MONITOR}/dpms", 20)


def test_a_locked_computer_switches_its_screen_off_by_itself(vm):
    # As it comes. For the other tests this was switched off, see steady().
    vm.user("kwriteconfig6 --notify --file powerdevilrc --group AC --group Display --key TurnOffDisplayWhenIdle --delete; "
            "qdbus6 org.kde.Solid.PowerManagement /org/kde/Solid/PowerManagement org.kde.Solid.PowerManagement.reparseConfiguration; "
            "qdbus6 org.kde.Solid.PowerManagement /org/kde/Solid/PowerManagement org.kde.Solid.PowerManagement.refreshStatus")
    vm.user("loginctl lock-session")
    vm.until(f"grep -q Off {MONITOR}/dpms", 180 / SPEED)
    gone_for(vm, 3)
    vm.keys("shift")
    vm.until(f"grep -q On {MONITOR}/dpms", 20)
