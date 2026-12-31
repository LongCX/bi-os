"""Remote desktop is on, but only for the local network and Tailscale, and only with a password."""
import re
import subprocess

LAN = {"10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fe80::/10", "fc00::/7"}


def test_the_port_is_open_for_the_local_network_and_tailscale_only(rootfs):
    let_in = [line for name in ("user.rules", "user6.rules") for line in (rootfs / "etc/ufw" / name).read_text().splitlines()
              if line.startswith("-A") and "--dport" in line and line.endswith("ACCEPT")]
    assert let_in and all("--dport 3389 " in line for line in let_in)
    assert {m[1] for line in let_in if (m := re.search(r"-s (\S+)", line))} == LAN
    assert all("-s " in line or "-i tailscale0 " in line for line in let_in)
    assert (rootfs / "etc/ufw/bi-rdp").read_text() == "lan\n"
    assert "ENABLED=yes" in (rootfs / "etc/ufw/ufw.conf").read_text()


def test_nobody_comes_over_a_vpn_or_from_a_virtual_machine(rootfs):
    # They use the addresses of local networks too. These lines come before the ones that let in.
    for name in ("before.rules", "before6.rules"):
        lines = (rootfs / "etc/ufw" / name).read_text().splitlines()
        shut = [line for line in lines if "--dport 3389 -j DROP" in line]
        assert {"wg+", "tun+", "ppp+", "wwan+", "docker+", "virbr+"} <= {re.search(r"-i (\S+)", line)[1] for line in shut}
        assert max(map(lines.index, shut)) < lines.index("COMMIT") and not [line for line in shut if "tailscale" in line]
        done = subprocess.run(["unshare", "--net", "chroot", str(rootfs), "/usr/sbin/iptables-restore" if name == "before.rules" else "/usr/sbin/ip6tables-restore", "--test"],
                              input="\n".join(line for line in lines if not line.startswith("#")) + "\n", capture_output=True, text=True)
        assert done.returncode == 0 or "ermission" in done.stderr or "odule" in done.stderr, done.stderr


def test_whoever_steers_tailscale_is_the_administrator(rootfs):
    # Else any program could sign this computer in to a network of its own.
    assert "--operator" not in (rootfs / "usr/lib/bi-os/tailscale-shell").read_text().replace("# ", "")


def test_the_server_starts_by_itself_but_not_for_an_account_without_a_password(rootfs):
    service = "app-io.lamco.rdp-server.service"
    assert (rootfs / f"etc/systemd/user/graphical-session.target.wants/{service}").is_symlink()
    assert "ExecCondition=/usr/lib/bi-os/bi-rdp-ready" in (rootfs / f"etc/systemd/user/{service}.d/bi-os.conf").read_text()
    sign_in = [line for line in (rootfs / "etc/pam.d/lamco-rdp-server").read_text().splitlines() if line and not line.startswith("#")]
    assert not [line for line in sign_in if "nullok" in line or "common-auth" in line], "it would let in without a password"


ACCOUNTS = """
set -e
mkdir -p $2/up $2/tmp $2/new; mount -t overlay overlay -o lowerdir=$1,upperdir=$2/up,workdir=$2/tmp $2/new; cd $2/new
mount -t proc proc proc; mount --rbind /dev dev; mount -t tmpfs tmpfs run
chroot . useradd -m lan
ask() { chroot . runuser -u lan -- /usr/lib/bi-os/bi-rdp-ready $1 && echo "$2: open" || echo "$2: closed"; }
ask "" locked
chroot . usermod -p U6aMy0wojraho lan; ask "" blank          # as the live system does it
chroot . passwd -d lan >/dev/null; ask "" none
echo lan:lotus-root-9 | chroot . chpasswd; ask "" password; ask password password-only
echo off > etc/ufw/bi-rdp; ask "" off; ask password off-password-only
"""


def test_the_condition_with_real_accounts(rootfs, tmp_path):
    done = subprocess.run(["unshare", "--mount", "--pid", "--fork", "--kill-child", "bash", "-c", ACCOUNTS, "-", rootfs, tmp_path], capture_output=True, text=True)
    said = dict(line.split(": ") for line in done.stdout.splitlines())
    assert said == {"locked": "open", "blank": "closed", "none": "closed", "password": "open", "password-only": "open",
                    "off": "closed", "off-password-only": "open"}, done.stderr
    # A locked account cannot sign in at all, so a server that runs for it lets nobody in.


def test_there_is_a_picture_without_a_graphics_card_that_can_compress_it(rootfs):
    # The server loads this library when it is there, and sends a coarser picture when it is not.
    assert list((rootfs / "usr/lib/x86_64-linux-gnu").glob("libopenh264.so.8"))


KEYS = """
import sys; sys.path.insert(0, "/usr/lib/bi-os")
import pwd; pwd.getpwuid = lambda uid: type("P", (), {"pw_name": "bi"})
from PyQt5 import QtCore, QtTest, QtWidgets
from bi_rdp import window
app = QtWidgets.QApplication([])
def press(state, *keys):
    chooser = window.Chooser("lan", {"lan": ["192.168.1.2"], "tailscale": []}, True, state)
    chooser.show(); chooser.activateWindow(); app.processEvents()
    for key in keys:
        QtTest.QTest.keyClick(chooser.focusWidget() or chooser, getattr(QtCore.Qt, "Key_" + key)); app.processEvents()
    return chooser.answer
def startup(was, *clicks):
    chooser = window.Chooser("lan", {"lan": [], "tailscale": []}, True, "open", was, True)
    chooser.show(); app.processEvents()
    for click in clicks:
        next(c for c in chooser.cards if c.name == click).picked.emit(click) if click != "box" else chooser.at_start.click(); app.processEvents()
    return f"{chooser.use.isEnabled()}/{chooser.at_start.isEnabled()}/{chooser.at_start.isChecked()}"
print(startup(False), startup(False, "box"), startup(True, "box"), startup(False, "box", "box"), startup(True, "off"), startup(True, "off", "lan"))
print(press("stopped", "Return"), press("open", "Return"), press("open", "Tab", "Return", "Return"), press("open", "Tab", "Space"))
"""


def test_the_window_with_the_keyboard(rootfs):
    inside = 'mount -t proc proc "$1/proc"; mount -t tmpfs tmpfs "$1/tmp"; exec chroot "$1" env -i HOME=/tmp PATH=/usr/bin QT_QPA_PLATFORM=offscreen python3 -I -c "$2"'
    done = subprocess.run(["unshare", "--mount", "--pid", "--fork", "sh", "-c", inside, "sh", rootfs, KEYS], capture_output=True, text=True, timeout=60)
    # Enter starts it again when it has stopped, does nothing when all is well, and first picks another choice, then takes it.
    first, second = done.stdout.splitlines()
    assert second.split() == ["lan", "None", "tailscale", "None"], done.stdout + done.stderr[-900:]
    # "Use this" is there for a change, also when it is only the one below the cards.
    assert first.split() == ["False/True/False", "True/True/True", "True/True/False", "False/True/False", "True/False/True", "False/True/True"]


def test_the_server_is_the_corrected_one(rootfs, dpkg):
    server = (rootfs / "usr/bin/lamco-rdp-server").read_bytes()
    for text in (b"Keys go to KWin directly", b"The pointer follows the scale of the monitor", b"The client's screen is now ", b"move_parts"):
        assert text in server, text
    assert dpkg["lamco-rdp-server"].startswith("1.4.6-")
    held = subprocess.run(["chroot", rootfs, "apt-mark", "showhold"], capture_output=True, text=True).stdout.split()
    assert "lamco-rdp-server" in held
    # KWin takes letters without a key only from a program with this line in its entry ...
    entry = (rootfs / "usr/share/applications/bi-rdp-keys.desktop").read_text()
    assert "\nExec=/usr/bin/lamco-rdp-server\n" in entry and "\nX-KDE-Wayland-Interfaces=org_kde_kwin_fake_input\n" in entry and "\nNoDisplay=true\n" in entry
    # ... and gives them to the input method, which hands them on as text.
    assert "Library=libbiletters\n" in (rootfs / "usr/share/fcitx5/addon/biletters.conf").read_text()
    needs = subprocess.run(["chroot", rootfs, "ldd", "-r", "/usr/lib/x86_64-linux-gnu/fcitx5/libbiletters.so"], capture_output=True, text=True)
    assert "libFcitx5Core.so.7" in needs.stdout and "undefined" not in needs.stdout + needs.stderr and "not found" not in needs.stdout


def test_the_settings_are_ones_that_the_server_knows(rootfs):
    """It ignores what it does not know, so a slip would only show as a phone that works badly."""
    import tomllib
    ours = tomllib.loads((rootfs / "etc/skel/.config/lamco-rdp-server/config.toml").read_text())
    assert ours["display"]["allow_resize"] is False  # bi-rdp-fit does it; two would get in each other's way
    assert ours["egfx"]["max_frames_in_flight"] >= 16  # the corrected server knows better how many are too many
    assert "\nnet.ipv4.tcp_slow_start_after_idle = 0\n" in (rootfs / "usr/lib/sysctl.d/60-bi-os.conf").read_text()
    known = (rootfs / "usr/bin/lamco-rdp-server").read_bytes()

    def names(table):
        for key, value in table.items():
            yield key
            if isinstance(value, dict):
                yield from names(value)
    assert not [name for name in names(ours) if name.encode() not in known]


SETTINGS = """
mount -t proc proc "$1/proc"; mount -t tmpfs tmpfs "$1/tmp"
ours=/etc/skel/.config/lamco-rdp-server/config.toml
sed 's/^codec = .*/codec = "progressive"/' "$1$ours" >"$1/tmp/progressive.toml"
for file in $ours /tmp/progressive.toml; do
    chroot "$1" env -i HOME=/tmp PATH=/usr/bin lamco-rdp-server --config $file --show-capabilities 2>&1; echo "$file: $?"
done
"""


def test_the_server_starts_with_the_settings_and_with_the_one_that_the_guide_suggests(rootfs):
    # A word that it does not take stops it, and nobody gets in from outside any more.
    done = subprocess.run(["unshare", "--mount", "--pid", "--fork", "sh", "-c", SETTINGS, "sh", rootfs], capture_output=True, text=True, timeout=60)
    assert "config.toml: 0" in done.stdout and "/tmp/progressive.toml: 0" in done.stdout, done.stdout[-900:]
    assert "ERROR" not in done.stdout and "ignored:" not in done.stdout, done.stdout


def test_the_screen_fits_the_device_that_connects(rootfs):
    service = (rootfs / "etc/systemd/user/app-io.lamco.rdp-server.service.d/bi-os.conf").read_text()
    # The package sets RUST_LOG=info; ours comes later and counts. Only this one part tells more.
    assert "\nEnvironment=RUST_LOG=info,ironrdp_acceptor::connection=debug\n" in service and "bi-rdp-fit.service" in service
    assert "\nExecStopPost=-/usr/lib/bi-os/bi-rdp-fit undo\n" in service  # the server itself may change the screen last
    assert "\nExecStartPre=-/usr/lib/bi-os/bi-rdp-fit prepare\n" in service
    # What bi_rdp/fit.py waits for in the log of the server. A new version may put it differently.
    server = (rootfs / "usr/bin/lamco-rdp-server").read_bytes()
    for text in (b"Received", b"ClientCoreData", b"desktop_width", b"desktop_scale_factor", b"Login accepted", b"A client has signed in", b"Desktop attached: ", b"Desktop capture released"):
        assert text in server, text
    units = [f"/usr/lib/systemd/user/bi-rdp-fit{undo}.service" for undo in ("", "-undo")]
    for unit in units:
        program = re.search(r"^ExecStart=(\S+)", (rootfs / unit[1:]).read_text(), re.M)[1]
        assert (rootfs / program[1:]).stat().st_mode & 0o111
    assert (rootfs / "etc/systemd/user/graphical-session.target.wants/bi-rdp-fit-undo.service").is_symlink()
    checked = subprocess.run(["chroot", rootfs, "env", "XDG_RUNTIME_DIR=/tmp", "systemd-analyze", "--user", "--man=no", "verify", *units], capture_output=True, text=True, timeout=30)
    assert "bi-rdp-fit" not in checked.stderr, checked.stderr
