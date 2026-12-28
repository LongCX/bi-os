"""The way in when the desktop does not start: a text console, Ctrl+Alt+F3."""
import subprocess

import pytest

# As agetty does it once somebody has typed a name.
SIGN_IN = r"""
import os, pty, select, sys, time
user, password = sys.argv[1:]
pid, terminal = pty.fork()
if pid == 0:
    os.execv("/usr/bin/login", ["login", "-p", "--", user])
said, end, state = b"", time.monotonic() + 20, "asked nothing"
typed = False
while time.monotonic() < end and state not in ("in", "refused"):
    if select.select([terminal], [], [], .2)[0]:
        try:
            said += os.read(terminal, 4096)
        except OSError:  # login hangs up the terminal and opens it again
            time.sleep(.1)
            continue
    if b"assword:" in said and state == "asked nothing":
        os.write(terminal, password.encode() + b"\n"); said, state = b"", "asked"
    elif b"incorrect" in said:
        state = "refused"
    elif b"uid=" in said:
        state = "in"
    elif b"$ " in said and not typed:
        os.write(terminal, b"id\n"); typed = True
print(state)
os.kill(pid, 9)
"""
INSIDE = r"""
mount -t tmpfs none "$2"; mkdir "$2/up" "$2/work" "$2/new"
mount -t overlay overlay -o "lowerdir=$1,upperdir=$2/up,workdir=$2/work" "$2/new"; cd "$2/new"
mount -t proc proc proc; mount --rbind /dev dev; mount -t tmpfs tmpfs run
for name in bi lan; do chroot . useradd -m -s /bin/bash $name; done
echo "bi:U6aMy0wojraho" | chroot . chpasswd -e; echo "lan:lotus root 9" | chroot . chpasswd
cat > root/sign-in.py; exec chroot . env -i PATH=/usr/bin TERM=linux python3 -I /root/sign-in.py "$3" "$4"
"""


@pytest.mark.parametrize("user, password, result", [("lan", "lotus root 9", "in"), ("lan", "something", "refused"), ("root", "", "refused"),
                                                    ("bi", "", "in")])  # the session in memory without a password
def test_signing_in_on_a_text_console(rootfs, tmp_path, user, password, result):
    done = subprocess.run(["unshare", "--mount", "--pid", "--fork", "bash", "-ec", INSIDE, "-", rootfs, tmp_path, user, password], input=SIGN_IN,
                          capture_output=True, text=True, timeout=60)
    assert done.stdout.split("\n")[-2:] == [result, ""], done.stdout + done.stderr[-500:]


def test_nothing_that_every_ubuntu_has_is_left_out(dpkg):
    assert {"login", "bsdutils", "logrotate", "passwd", "util-linux", "mount"} <= dpkg.keys()
