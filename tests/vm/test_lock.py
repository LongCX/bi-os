"""The lock screen opens for its owner, by keyboard alone, and for nobody else."""
import time

import pytest

from harness import SPEED, VM

HIDDEN = 14      # the password field goes away after ten seconds


@pytest.fixture(scope="module")
def vm(stick):
    with VM(usb=stick, ram_mb=7424) as machine:
        machine.wait_up()
        machine.wait_desktop()
        machine.steady()
        machine.run("sleep 60")  # the first minute is busy without KVM
        yield machine


def locked(vm):
    session = vm.run("loginctl show-user bi -p Display --value").strip()
    return vm.run(f"loginctl show-session {session} -p LockedHint --value").strip() == "yes"


def until(vm, wanted, seconds=10):
    end = time.time() + seconds * SPEED
    while locked(vm) != wanted and time.time() < end:
        time.sleep(1)
    return locked(vm) == wanted


def lock(vm):
    vm.run("loginctl lock-sessions")
    assert until(vm, True)
    # The session counts as locked before there is anything to see, or to type into.
    end = time.time() + 20 * SPEED
    while time.time() < end:
        time.sleep(3)
        if vm.colours() > 50000 and vm.run("ps -o etimes= -C kscreenlocker_greet", check=False).strip() > "":
            break
    time.sleep(SPEED)


def test_without_a_password_enter_opens_it_even_after_a_while(vm):
    vm.run("usermod -p U6aMy0wojraho bi")   # the empty password of a live session
    lock(vm)
    vm.keys("shift")
    time.sleep(HIDDEN)
    vm.keys("shift", delay=2)
    vm.keys("ret")
    assert until(vm, False)


def test_a_password_typed_into_the_resting_screen_is_taken_whole(vm):
    vm.run("chpasswd", stdin="bi:sen hong\n")
    lock(vm)
    vm.keys("shift")
    time.sleep(HIDDEN)
    vm.type("sen hong")
    vm.keys("ret")
    assert until(vm, False)


def test_a_wrong_password_keeps_it_shut(vm):
    vm.run("chpasswd", stdin="bi:sen hong\n")
    lock(vm)
    vm.type("sen trang")
    vm.keys("ret")
    assert not until(vm, False, 6)
    time.sleep(3 * SPEED)
    vm.type("sen hong")
    vm.keys("ret")
    assert until(vm, False)
