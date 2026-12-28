"""What is to be seen: a video in Soia, from the file manager's default on."""
import subprocess
import time

import pytest

from harness import VM


@pytest.fixture(scope="module")
def vm(stick):
    with VM(usb=stick, ram_mb=7424) as vm:
        vm.wait_up()
        vm.wait_desktop()
        vm.steady()
        yield vm


def colours(vm, name):
    """The colour in the middle of the screen."""
    picture = vm.dir.parent / f"{name}.png"
    vm.screenshot(picture)
    return subprocess.run(["convert", picture, "-gravity", "center", "-crop", "200x120+0+0", "+repage", "-resize", "1x1!", "-format",
                           "%[fx:int(255*r)] %[fx:int(255*g)] %[fx:int(255*b)]", "info:"], check=True, capture_output=True, text=True).stdout.split()


def test_soia_plays_a_video(vm):
    # Two seconds of plain red, then green, in the simplest format there is.
    vm.run("""python3 - <<'END'
def frame(y, u, v): return b'FRAME\\n' + bytes([y]) * (320 * 180) + bytes([u]) * (160 * 90) + bytes([v]) * (160 * 90)
with open('/tmp/clip.y4m', 'wb') as f:
    f.write(b'YUV4MPEG2 W320 H180 F1:1 Ip A1:1 C420jpeg\\n' + frame(76, 85, 255) * 240 + frame(150, 44, 21) * 2)
END
chmod 644 /tmp/clip.y4m""")
    assert vm.user("xdg-mime query default video/mp4") == "soia.desktop"
    vm.user("systemd-run --user --quiet --collect --unit=t-soia soia /tmp/clip.y4m")
    vm.until("pgrep -u bi -x soia", 60)
    for _ in range(12):
        vm.run("sleep 10")
        red, green, blue = map(int, colours(vm, "bi-soia"))
        if red > 180 and green < 90 and blue < 90:
            break
    else:
        pytest.fail(f"no red picture, but {red},{green},{blue}: " + vm.user("journalctl --user -u t-soia --no-pager -o cat | tail -20", check=False))
    # Its remote control is off, so nothing may wait for the network either.
    assert "0.0.0.0:17668" not in vm.run("ss -ltn")
    vm.user("systemctl --user stop t-soia")
