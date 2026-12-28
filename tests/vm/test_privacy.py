"""Apps ask before they read the clipboard, film or listen; and what was copied is forgotten."""
import re
import time

import pytest

from harness import SPEED, VM

BLOCK, ALLOW = 0, 1


@pytest.fixture(scope="module")
def vm(stick):
    with VM(usb=stick, ram_mb=7424) as machine:
        machine.wait_up()
        machine.wait_desktop()
        machine.steady()
        machine.run("sleep 60")  # the first minute is busy without KVM
        yield machine


def start(vm, name, command):
    """Run something as an app of the user, with its output in /tmp/NAME."""
    vm.user(f"systemctl --user reset-failed {name} 2>/dev/null; systemd-run --user --quiet --collect --unit={name} "
            f"--property=StandardOutput=truncate:/tmp/{name} --property=StandardError=truncate:/tmp/{name}.err {command}")


def output(vm, name):
    return vm.run(f"cat /tmp/{name} 2>/dev/null", check=False)


def answer(vm, button, seconds=15):
    """Press a button of the question; its two buttons are at the bottom right."""
    found = vm.window("Privacy", seconds)
    assert found, "there is no question"
    x, y, width, height = found
    time.sleep(SPEED + 1)  # it takes no clicks in the first second
    vm.click(x + width - 89 - (0 if button == ALLOW else 127), y + height - 41)
    end = time.time() + 5 * SPEED
    while time.time() < end and asked(vm):
        time.sleep(1)
    assert not asked(vm)


def asked(vm, seconds=1):
    return bool(vm.window("Privacy", seconds))


def copy(vm, text):
    # As an app that stays open: wl-copy hands out the text itself, for as long as it runs.
    vm.user("systemctl --user stop copier 2>/dev/null; true")
    start(vm, "copier", f"wl-copy --foreground -- '{text}'")
    time.sleep(SPEED)
    assert "text/plain" in vm.user("wl-paste --list-types", check=False)


# --- the clipboard -------------------------------------------------------------------
def test_an_app_in_the_background_reads_nothing_until_allowed(vm):
    copy(vm, "a secret")
    start(vm, "reader", "wl-paste --no-newline")
    assert asked(vm, 10)
    assert output(vm, "reader") == ""
    answer(vm, ALLOW)
    time.sleep(SPEED)
    assert output(vm, "reader") == "a secret"


def test_no_means_an_empty_clipboard(vm):
    copy(vm, "a secret")
    time.sleep(21)  # the yes from before has run out
    start(vm, "reader", "wl-paste --no-newline")
    answer(vm, BLOCK)
    time.sleep(SPEED)
    assert "secret" not in output(vm, "reader")


def test_pasting_with_the_keyboard_needs_no_answer(vm):
    copy(vm, "typed by hand")
    vm.run("rm -f /home/bi/pasted")
    vm.user("systemd-run --user --quiet --collect --unit=term foot")
    assert vm.window("bi@bi-os: ~", 10)
    time.sleep(2 * SPEED)
    vm.type("tee pasted")
    vm.keys("ret", delay=2)
    vm.keys("ctrl-shift-v", delay=SPEED)
    assert not asked(vm)
    vm.keys("ret", "ctrl-d", delay=2)
    assert vm.run("cat /home/bi/pasted").strip() == "typed by hand"
    vm.user("systemctl --user stop term", check=False)


@pytest.mark.parametrize("name, command, title", [("files", "dolphin", "Home — Dolphin"), ("editor", "notesharp", None), ("office", "onlyoffice-desktopeditors --new-document=word", None),
                                                  ("browser", "brave-browser-stable --no-first-run about:blank", None)])
def test_opening_the_apps_that_come_with_bi_os_brings_no_question(vm, name, command, title):
    # A question that comes for no reason teaches people to press Allow without reading.
    copy(vm, "some words")
    vm.user(f"systemd-run --user --quiet --collect --unit=open-{name} {command}")
    if title:
        assert vm.window(title, 20)
    time.sleep(12 * SPEED)
    vm.click(800, 450)
    time.sleep(2 * SPEED)
    unasked = asked(vm)
    vm.screenshot(vm.dir.parent / f"bi-open-{name}.png")
    vm.user(f"systemctl --user stop open-{name}", check=False)
    if unasked:
        answer(vm, BLOCK)
    assert not unasked


def test_what_was_copied_is_forgotten_after_two_minutes(vm):
    copy(vm, "forget me")
    assert "text/plain" in vm.user("wl-paste --list-types")
    time.sleep(90)
    assert "text/plain" in vm.user("wl-paste --list-types")
    time.sleep(45)
    assert "text/plain" not in vm.user("wl-paste --list-types", check=False)


def test_kdes_history_does_not_tell_what_was_copied(vm):
    copy(vm, "a secret")
    for question in ("getClipboardContents", "getClipboardHistoryMenu", "getClipboardHistoryItem 0"):
        told = vm.user(f"qdbus6 org.kde.klipper /klipper org.kde.klipper.klipper.{question} 2>&1", check=False)
        assert "AccessDenied" in told and "secret" not in told


def test_marking_text_does_not_shorten_the_life_of_a_copy(vm):
    vm.user("systemctl --user stop marker 2>/dev/null; true")
    start(vm, "marker", "wl-copy --primary --foreground marked")
    time.sleep(100)
    copy(vm, "a password")
    time.sleep(40)  # now the marked text is due
    assert "text/plain" in vm.user("wl-paste --list-types")
    assert "text/plain" not in vm.user("wl-paste --primary --list-types", check=False)


def test_forgetting_can_be_switched_off(vm):
    vm.user("kwriteconfig6 --notify --file bi-privacy/settings --group Clipboard --key ForgetAfter 0")
    copy(vm, "keep me")
    time.sleep(130)
    assert "text/plain" in vm.user("wl-paste --list-types")
    vm.user("kwriteconfig6 --notify --file bi-privacy/settings --group Clipboard --key ForgetAfter 120")


# --- the camera ------------------------------------------------------------------------
FILM = r"""
import fcntl, sys, time
VIDIOC_REQBUFS, VIDIOC_STREAMON = 0xC0145608, 0x40045612
camera = open("/dev/video0", "rb+", buffering=0)
request = bytearray(b"\x02\0\0\0\x01\0\0\0\x01\0\0\0" + bytes(8))  # two buffers, for pictures, in shared memory
fcntl.ioctl(camera, VIDIOC_REQBUFS, request)
for _ in range(int(sys.argv[1])):
    try:
        fcntl.ioctl(camera, VIDIOC_STREAMON, b"\x01\0\0\0"); print("films", flush=True); break
    except OSError as error:
        print("refused:", error.strerror, flush=True); time.sleep(3)
time.sleep(5)
"""


@pytest.fixture(scope="module")
def camera(vm):
    vm.run("modprobe vivid n_devs=1 node_types=0x1; udevadm settle; test -c /dev/video0")
    vm.run("cat > /tmp/film.py", stdin=FILM)
    yield
    vm.run("modprobe -r vivid", check=False)


def test_a_camera_films_only_after_a_yes(vm, camera):
    start(vm, "film", "python3 /tmp/film.py 60")
    assert asked(vm, 15)
    assert "refused: Permission denied" in output(vm, "film") and "films" not in output(vm, "film")
    answer(vm, ALLOW)
    time.sleep(3 * SPEED)
    assert "films" in output(vm, "film")


def test_another_run_has_to_ask_again(vm, camera):
    vm.user("systemctl --user stop film", check=False)
    start(vm, "film", "python3 /tmp/film.py 3")
    answer(vm, BLOCK)
    time.sleep(3 * SPEED)
    assert "films" not in output(vm, "film")
    assert not asked(vm)


# --- the microphone ----------------------------------------------------------------------
@pytest.fixture(scope="module")
def microphone(vm):
    # A sound card whose microphone hears what is played into its other end.
    vm.run("modprobe snd-aloop; udevadm settle")
    end = time.time() + 20 * SPEED
    while time.time() < end and "Loopback" not in vm.user("wpctl status", check=False):
        time.sleep(2)
    source = re.search(r"Sources:.*?(\d+)\. [^\n]*Loopback", vm.user("wpctl status"), re.S)
    assert source, vm.user("wpctl status")
    vm.user(f"wpctl set-default {source[1]}")
    yield
    vm.run("modprobe -r snd-aloop", check=False)


def heard(vm):
    return int(vm.run("stat -c %s /tmp/heard.raw 2>/dev/null || echo 0", check=False))


@pytest.mark.parametrize("tool", ["pw-record --raw", "parecord --raw"])
def test_an_app_hears_nothing_until_allowed(vm, microphone, tool):
    if vm.run(f"command -v {tool.split()[0]}", check=False).strip() == "":
        pytest.skip("not in the image")
    vm.run("rm -f /tmp/heard.raw")
    start(vm, "listen", f"{tool} /tmp/heard.raw")
    assert asked(vm, 15)
    assert heard(vm) == 0
    answer(vm, ALLOW)
    time.sleep(4 * SPEED)
    assert heard(vm) > 10000
    vm.user("systemctl --user stop listen", check=False)


def test_a_no_is_not_for_ever(vm, microphone):
    vm.run("rm -f /tmp/heard.raw")
    start(vm, "listen", "pw-record --raw /tmp/heard.raw")
    answer(vm, BLOCK)
    time.sleep(2 * SPEED)
    assert heard(vm) == 0
    vm.user("systemctl --user stop listen", check=False)
    time.sleep(61)
    start(vm, "listen", "pw-record --raw /tmp/heard.raw")
    answer(vm, ALLOW)
    time.sleep(4 * SPEED)
    assert heard(vm) > 10000
    vm.user("systemctl --user stop listen", check=False)


def test_restarting_the_sound_service_connects_nobody_unasked(vm, microphone):
    vm.run("rm -f /tmp/heard.raw")
    start(vm, "listen", "pw-record --raw /tmp/heard.raw")
    assert asked(vm, 15)
    vm.user("systemctl --user restart wireplumber")
    # Not much longer: a question blocks by itself after 45 seconds, and part of them is over.
    time.sleep(2 * SPEED)
    assert heard(vm) == 0
    answer(vm, BLOCK)
    time.sleep(3 * SPEED)
    assert heard(vm) == 0
    vm.user("systemctl --user stop listen", check=False)


def test_the_sound_card_cannot_be_opened_around_pipewire(vm, microphone):
    script = "import os\ntry: os.open('/dev/snd/' + next(f for f in os.listdir('/dev/snd') if f.startswith('pcm') and f.endswith('c')), os.O_RDONLY | os.O_NONBLOCK); print('open')\nexcept OSError as e: print(e.strerror)\n"
    vm.run("cat > /tmp/direct.py", stdin=script)
    start(vm, "direct", "python3 /tmp/direct.py")
    answer(vm, BLOCK)
    assert output(vm, "direct").strip() == "Permission denied"


def test_sound_still_works_after_an_update_of_pipewire(vm, microphone):
    # An update puts new files in place, which the kernel does not know by their old numbers.
    vm.run("for p in pipewire wireplumber; do cp -a /usr/bin/$p /usr/bin/$p.new; mv /usr/bin/$p.new /usr/bin/$p; done; sleep 2; modprobe -r snd-aloop; true", check=False)
    vm.user("systemctl --user restart pipewire pipewire-pulse wireplumber")
    vm.run("modprobe snd-aloop")
    end = time.time() + 20 * SPEED
    while time.time() < end and not re.search(r"Sources:.*?Loopback", vm.user("wpctl status", check=False).split("Filters")[0], re.S):
        time.sleep(3)
    assert re.search(r"Sources:.*?Loopback", vm.user("wpctl status").split("Filters")[0], re.S)


def test_other_programs_cannot_answer_for_the_user(vm):
    # Only the window itself may talk to the guard.
    talk = "import socket\ns = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET); s.connect('/run/bi-privacy.sock'); s.send(b'watch 0'); print(repr(s.recv(10)))"
    vm.run("cat > /tmp/talk.py", stdin=talk)
    told = vm.user("python3 /tmp/talk.py 2>&1", check=False)
    # Hung up on, before or after it could speak. How far it gets depends on who is quicker.
    assert told.endswith("b''") or "Broken pipe" in told or "Connection reset" in told


def test_soia_leaves_the_clipboard_alone(vm):
    """The player inside it read what was copied each time a file was opened."""
    copy(vm, "a secret")
    vm.run("""python3 - <<'END'
with open('/tmp/short.y4m', 'wb') as f:
    f.write(b'YUV4MPEG2 W320 H180 F1:1 Ip A1:1 C420jpeg\\n' + (b'FRAME\\n' + bytes([76]) * 57600 + bytes([85]) * 14400 + bytes([255]) * 14400) * 120)
END
chmod 644 /tmp/short.y4m""")
    vm.user("systemd-run --user --quiet --collect --unit=t-soia soia /tmp/short.y4m")
    vm.until("pgrep -u bi -x soia", 60)
    try:
        assert not asked(vm, 25)
    finally:
        vm.user("systemctl --user stop t-soia", check=False)
