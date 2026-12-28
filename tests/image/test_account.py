"""An account of one's own, on the real system: made by casper's own tool, with the password from the image."""
import os
import subprocess
from pathlib import Path

TOP = Path(__file__).resolve().parents[2]
# In a copy that is thrown away: what casper does at the start (casper-bottom/25adduser), and then the vault's program.
START = r"""
set -e
mount -t tmpfs none "$2"; mkdir "$2/up" "$2/work" "$2/new"
mount -t overlay overlay -o "lowerdir=$1,upperdir=$2/up,workdir=$2/work" "$2/new"
cd "$2/new"; mount -t proc proc proc; mount --bind /dev dev; mount -t tmpfs tmpfs run
ROOTFS=$PWD bash "$TOP/build/account.sh"
cat > tmp/start <<'END'
set -e
. /etc/casper.conf
for each in "username string $USERNAME" "user-fullname string $USERFULLNAME" "user-uid string 1000" "user-password-crypted password U6aMy0wojraho" "root-password-crypted password *"; do
    echo "user-setup-udeb passwd/$each"; echo "passwd passwd/$each"
done | debconf-set-selections
export DEBIAN_FRONTEND=noninteractive
/usr/share/debconf/frontend /usr/lib/user-setup/user-setup-apply >/dev/null 2>&1 || true
echo "$USERNAME  ALL=(ALL) NOPASSWD: ALL" > /etc/sudoers.d/casper
python3 -I -c '
import sys; sys.path.insert(0, "/usr/lib/bi-os")
from bi_vault import boot, device
system = boot.System(); boot.use_own_password(system, device.Runner()); print(system.user, system.home, system.home.is_dir())'
id -un 1000; getent passwd 1000 | cut -d: -f5; ls /etc/sudoers.d
try() { printf '%s\0' "$1" | runuser -u "$USERNAME" -- /usr/sbin/unix_chkpwd "$USERNAME" nullok && echo yes || echo no; }
try "lotus root 9"; try "lotus root 8"; try ""
runuser -u "$USERNAME" -- /usr/lib/bi-os/bi-rdp-ready password && echo "remote desktop: yes"
runuser -u "$USERNAME" -- cat /etc/bi-os/account 2>/dev/null || echo "the user cannot read it"
END
chroot . /bin/bash /tmp/start
"""


def test_it_exists_from_the_start_and_only_its_password_opens_it(rootfs, tmp_path):
    env = {**os.environ, "BI_ACCOUNT_FILE": str(tmp_path / "account.conf"), "TOP": str(TOP), "LC_ALL": "C.UTF-8"}
    subprocess.run(["bash", TOP / "account.sh"], input="lan\nThị Lan\nlotus root 9\nlotus root 9\n", text=True, check=True, capture_output=True, env=env)
    (tmp_path / "copy").mkdir()
    done = subprocess.run(["unshare", "--mount", "--pid", "--fork", "bash", "-c", START, "-", rootfs, tmp_path / "copy"], capture_output=True, text=True, env=env, timeout=100)
    assert done.returncode == 0, done.stderr[-1500:]
    assert done.stdout.splitlines() == ["lan /home/lan True", "lan", "Thị Lan,,,", "README", "yes", "no", "no", "remote desktop: yes", "the user cannot read it"]
