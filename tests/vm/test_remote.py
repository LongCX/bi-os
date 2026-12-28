"""Remote desktop, from the outside: who gets in, and who does not."""
import contextlib
import os
import socket
import struct
import subprocess
import time
from pathlib import Path

import pytest

from harness import SPEED, VM

PASSWORD = "lotus root 9"
PORT = "ss -Hltn 'sport = :3389' | grep -q ."


@pytest.fixture(scope="module")
def outside():
    with socket.create_server(("127.0.0.1", 0)) as s:
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def vm(stick, outside):
    # This network's other computer, 192.168.77.2, is where the connections come from.
    net = ["-netdev", f"user,id=net0,net=192.168.77.0/24,host=192.168.77.2,restrict=on,hostfwd=tcp:127.0.0.1:{outside}-:3389",
           "-device", "virtio-net-pci,netdev=net0"]
    with VM(usb=stick, ram_mb=7424, net=net) as machine:
        machine.wait_up()
        machine.wait_desktop()
        machine.steady()
        machine.until("nmcli -t -f STATE general | grep -q ^connected", 30, "the network")
        yield machine


def greeting(port, timeout=8) -> bytes:
    """What an RDP server answers to the first words of a client; nothing when the port is closed."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout * SPEED) as s:
            s.settimeout(timeout * SPEED)
            s.sendall(bytes.fromhex("030000130ee000000000000100080003000000"))
            return s.recv(64)
    except OSError:
        return b""


def test_without_a_password_nothing_listens(vm, outside):
    assert "closed: this account has no password" in vm.user("bi-rdp status")
    assert not vm.ok(PORT) and not greeting(outside)
    assert vm.run("systemctl --failed --no-legend") == "" and vm.user("systemctl --user --failed --no-legend") == ""


def test_with_a_password_the_local_network_is_answered(vm, outside):
    vm.run("PKEXEC_UID=1000 /usr/lib/bi-os/bi-rdp-root password", stdin=PASSWORD + "\n")
    vm.user("systemctl --user restart app-io.lamco.rdp-server.service")
    vm.until(PORT, 40, "the server")
    assert greeting(outside)[:2] == b"\x03\x00"
    assert "open: 192.168.77." in vm.user("bi-rdp status")


SIGNED_IN = "A client has signed in"


def colours(framebuffer) -> int:
    """How many different colours an X screen shows, from the file Xvfb keeps of it."""
    data = framebuffer.read_bytes()
    size, *_, line = struct.unpack(">13I", data[:52])
    width, height, entries = *struct.unpack(">2I", data[16:24]), struct.unpack(">I", data[76:80])[0]
    start = size + 12 * entries
    return len({data[i:i + 3] for y in range(0, height, 3) for i in range(start + y * line, start + y * line + 4 * width, 4)})


SAID = "journalctl _UID=1000 --no-pager -o cat --since @{} | grep lamco_rdp_server"


@contextlib.contextmanager
def guest(vm, port, folder, password):
    """Another computer that connects with this password; gives the time and where its screen is."""
    if subprocess.run(["which", "xfreerdp3"], capture_output=True).returncode:
        pytest.skip("needs freerdp3-x11 and xvfb")
    since = vm.run("date +%s").strip()
    screen = subprocess.Popen(["Xvfb", "-displayfd", "1", "-screen", "0", "1280x800x24", "-fbdir", folder], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    display = ":" + screen.stdout.readline().strip()
    with open(folder / "client.log", "w") as log:
        client = subprocess.Popen(["xfreerdp3", f"/v:127.0.0.1:{port}", "/u:bi", f"/p:{password}", "/sec:tls", "/cert:ignore", "/size:1200x740",
                                   f"/timeout:{60000 * SPEED}"], stdout=log, stderr=log, env={**os.environ, "DISPLAY": display})
        try:
            yield SAID.format(since), folder / "Xvfb_screen0"
        finally:
            client.kill()
            screen.kill()
            client.wait()
            screen.wait()


def back_at_the_desktop(vm):
    vm.until("pgrep kscreenlocker", 40, "the locked screen")
    vm.run("loginctl unlock-sessions")
    vm.until("! pgrep kscreenlocker", 20, "the desktop")


def test_a_wrong_password_gets_nowhere(vm, outside, tmp_path):
    with guest(vm, outside, tmp_path, "wrong root 9") as (said, screen):
        time.sleep(20 * SPEED)
        assert SIGNED_IN not in vm.run(said, check=False), (tmp_path / "client.log").read_text()[-2000:]
        assert colours(screen) < 10000
    time.sleep(4 * SPEED)
    assert not vm.ok("pgrep kscreenlocker"), "a stranger can lock the screen"


def test_the_right_one_shows_the_desktop(vm, outside, tmp_path):
    with guest(vm, outside, tmp_path, PASSWORD) as (said, screen):
        vm.until(f"{said} | grep -q '{SIGNED_IN}'", 40, "the sign-in")
        # The wallpaper has a hundred thousand colours, the page that asks for a password few.
        for _ in range(40):
            if colours(screen) > 10000:
                break
            time.sleep(SPEED)
        else:
            pytest.fail("no picture:\n" + vm.run(f"{said} | tail -40"))
        # With keyboard and mouse, and nobody had to allow anything at the screen.
        told = vm.run(said)
        assert "view-only" not in told, told[-3000:]
        assert not vm.window("Privacy", 2)
        looks_on(vm)
    # Signing in has unlocked the screen of this computer. Nobody in the room gets to use that.
    back_at_the_desktop(vm)
    # From now on it is the user's own again: whoever only knocks does not lock it.
    vm.until(PORT, 40, "the server, for the next guest")
    assert greeting(outside)[:2] == b"\x03\x00"
    time.sleep(4 * SPEED)
    assert not vm.ok("pgrep kscreenlocker"), "a stranger can lock the screen once a guest was there"


def test_who_comes_back_within_a_minute_finds_the_same_server(vm, outside, tmp_path):
    """A phone does that whenever its user looks at another app. After the minute it begins anew."""
    server = "systemctl --user show -P MainPID app-io.lamco.rdp-server.service"
    before = vm.user(server).strip()
    for _ in range(2):
        with guest(vm, outside, tmp_path, PASSWORD) as (said, _):
            vm.until(f"{said} | grep -q '{SIGNED_IN}'", 40, "the sign-in")
            time.sleep(2 * SPEED)
        vm.until("pgrep kscreenlocker", 10, "the locked screen")
        assert vm.user(server).strip() == before
    for _ in range(100):
        time.sleep(1)
        if vm.user(server).strip() not in ("0", before):
            break
    else:
        pytest.fail("the same server after a minute")
    back_at_the_desktop(vm)
    vm.until(PORT, 40, "the server, for the next guest")


def test_a_guest_whose_server_dies_leaves_no_open_screen(vm, outside, tmp_path):
    with guest(vm, outside, tmp_path, PASSWORD) as (said, _):
        vm.until(f"{said} | grep -q '{SIGNED_IN}'", 40, "the sign-in")
        time.sleep(2 * SPEED)
        vm.user("systemctl --user kill -s KILL app-io.lamco.rdp-server.service")
        back_at_the_desktop(vm)
    vm.user("systemctl --user restart app-io.lamco.rdp-server.service")
    vm.until(PORT, 40, "the server")


def looks_on(vm):
    """Another program may not see the picture that the guest gets, unless the user says so."""
    vm.run("cat > /tmp/onlooker.py", stdin=(Path(__file__).parent / "onlooker.py").read_text())
    vm.user("systemd-run --user --collect --unit=onlooker sh -c 'python3 -u /tmp/onlooker.py > /tmp/onlooker.txt 2>&1'")
    try:
        assert vm.window("Privacy", 30), "no question: " + vm.run("cat /tmp/onlooker.txt")
        assert "streaming" not in vm.run("cat /tmp/onlooker.txt")
    finally:
        vm.user("systemctl --user stop onlooker", check=False)


FAR = """set -e
ip netns add far; ip link add {name} type veth peer name inner netns far; nmcli device set {name} managed no
ip addr add {near} dev {name}; ip link set {name} up; ip -n far addr add {far} dev inner; ip -n far link set inner up
"""
TRY = "ip netns exec far python3 -c 'import socket; socket.create_connection((\"{}\", 3389), 5)'"


@pytest.mark.parametrize("name, near, far, mode, let_in", [
    ("office", "192.168.50.1/24", "192.168.50.2/24", "lan", True),
    ("street", "198.51.100.1/24", "198.51.100.2/24", "lan", False),  # an address of the internet
    ("office", "192.168.50.1/24", "192.168.50.2/24", "tailscale", False),
    ("tailscale0", "100.100.1.1/24", "100.100.1.2/24", "tailscale", True),
    ("provider", "100.100.1.1/24", "100.100.1.2/24", "lan", False),  # the same addresses, but a provider's
    ("wg0", "192.168.60.1/24", "192.168.60.2/24", "lan", False),  # the addresses of a local network, but in a VPN
    ("virbr7", "192.168.122.1/24", "192.168.122.9/24", "lan", False),  # or of a virtual machine
])
def test_who_gets_through(vm, name, near, far, mode, let_in):
    vm.run(f"/usr/lib/bi-os/bi-rdp-root {mode}")
    try:
        vm.run(FAR.format(name=name, near=near, far=far))
        assert vm.ok(TRY.format(near.split("/")[0])) == let_in
    finally:
        vm.run(f"ip netns del far; ip link del {name} 2>/dev/null; /usr/lib/bi-os/bi-rdp-root lan", check=False)


def test_started_again_after_it_has_stopped(vm):
    """The window offers that, and does not say "open" of something that is not."""
    vm.user("systemctl --user kill -s KILL app-io.lamco.rdp-server.service; systemctl --user stop app-io.lamco.rdp-server.service")
    assert "not running" in vm.user("bi-rdp status")
    vm.user("systemd-run --user --collect --unit=window bi-rdp")
    vm.wait_active("bi-rdp")
    assert not vm.ok("pgrep kscreenlocker"), "locked, although no guest was there"
    vm.keys("ret")  # "Start again" is the default button
    vm.until(PORT, 40, "the server")
    assert "open: " in vm.user("bi-rdp status")


def test_the_password_is_not_replaced(vm):
    before = vm.run("getent shadow bi")
    assert not vm.ok("echo 'another root 9' | PKEXEC_UID=1000 /usr/lib/bi-os/bi-rdp-root password")
    assert vm.run("getent shadow bi") == before


def test_switched_off_it_is_gone(vm, outside):
    vm.user("bi-rdp off")
    vm.until(f"! {{ {PORT}; }}", 20, "the closed port")
    assert not greeting(outside) and vm.user("bi-rdp status") == "off: Nobody"
    assert "3389" not in vm.run("ufw status")
