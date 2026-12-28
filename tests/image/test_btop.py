"""The system monitor."""
import re
import subprocess

RUN = r"""
import fcntl, os, pty, select, struct, termios, time
pid, terminal = pty.fork()
if pid == 0:
    os.environ.update(HOME="/tmp/h", TERM="xterm-256color", LANG="en_US.UTF-8")
    time.sleep(.3)
    os.execv("/usr/bin/btop", ["btop"])
fcntl.ioctl(terminal, termios.TIOCSWINSZ, struct.pack("HHHH", 32, 110, 0, 0))
said, end = b"", time.monotonic() + 5
while time.monotonic() < end:
    if select.select([terminal], [], [], .2)[0]:
        try: said += os.read(terminal, 65536)
        except OSError: break
os.write(terminal, b"q"); time.sleep(.5)
print(said.decode(errors="replace").encode("unicode_escape").decode())
"""


def test_it_starts(rootfs):
    inside = ('mount -t proc proc "$1/proc" && mount --rbind /dev "$1/dev" && mount --rbind /sys "$1/sys" && mount -t tmpfs none "$1/tmp" && mkdir "$1/tmp/h" && '
              'cp -r "$1/etc/skel/.config" "$1/tmp/h/" && exec chroot "$1" python3 -I -c "$2"')
    done = subprocess.run(["unshare", "--mount", "--pid", "--fork", "sh", "-c", inside, "sh", rootfs, RUN], capture_output=True, text=True, timeout=60)
    assert re.search(r"\bcpu\b|c.{0,40}pu", done.stdout) and "error" not in done.stdout.lower()


def test_it_is_in_the_menu_with_a_window_of_its_own(rootfs):
    entry = (rootfs / "usr/local/share/applications/btop.desktop").read_text()
    assert "--app-id=btop" in entry and "NoDisplay" not in entry
    assert (rootfs / "usr/share/icons/hicolor/scalable/apps/btop.svg").exists()
