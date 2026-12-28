"""Windows programs and the firewall, with real connections through Wine.

Wine makes TCP connections in a server of its own, so nothing less shows whose they are.
"""
import hashlib
import json
import os
import subprocess
import urllib.request
from pathlib import Path

import pytest

from fakenet import FakeNet
from harness import VM
from test_network import answer, trust

WINE = "wine-stable_11.0.0.0~resolute-1_amd64.deb"
POOL = "https://dl.winehq.org/wine-builds/ubuntu/pool/main/w/wine/"
SHA256 = "3ea2463584eb0891f3e1230c3d1d71d09c9f3a03f696d46d98d79bce17808194"
KEPT = Path(__file__).resolve().parents[2] / "out/downloads/wine"
APPS = "/home/bi/.local/share/wine-gui/apps"
SITE = "9.9.9.80"


@pytest.fixture(scope="module")
def wine(scratch):
    """A disk with what Wine GUI would install, without the parts for 32-bit programs, and a program that connects."""
    KEPT.mkdir(parents=True, exist_ok=True)
    package = KEPT / WINE
    if not package.exists():
        urllib.request.urlretrieve(POOL + WINE, package)
    with package.open("rb") as file:
        assert hashlib.file_digest(file, "sha256").hexdigest() == SHA256
    disk, program = scratch / "wine.img", scratch / "connect.exe"
    subprocess.run(["bash", "-euo", "pipefail", "-c", "dpkg-deb --fsys-tarfile \"$1\" | tar --wildcards --delete '*i386-windows*' "
                    "| mksquashfs - \"$2\" -tar -quiet -no-progress -comp zstd -Xcompression-level 3", "-", package, disk], check=True)
    subprocess.run(["go", "build", "-ldflags=-s -w", "-o", program, Path(__file__).parent / "windows/connect.go"], check=True,
                   env={**os.environ, "GOOS": "windows", "GOARCH": "amd64", "CGO_ENABLED": "0"})
    subprocess.run(["mksquashfs", program, disk, "-quiet", "-no-progress"], check=True)
    yield disk
    disk.unlink()


@pytest.fixture(scope="module")
def net(tmp_path_factory):
    return FakeNet(tmp_path_factory.mktemp("net"))


@pytest.fixture(scope="module")
def vm(stick, wine, net):
    with VM(usb=stick, disks=[wine], ram_mb=7424, net=net.qemu_args()) as vm:
        vm.wait_up()
        vm.wait_desktop()
        vm.steady()
        trust(vm, net)
        vm.until("pgrep -u bi -f local/bin/opensnitch-ui", 60, "the firewall's window")
        prepare(vm)
        yield vm


def prepare(vm):
    vm.run("mkdir -p /mnt/wine /opt/wine-stable; mount -o ro $(lsblk -rno PATH,FSTYPE,TYPE | awk '$2 == \"squashfs\" && $3 == \"disk\" {print $1}') /mnt/wine; "
           "mount --bind /mnt/wine/opt/wine-stable /opt/wine-stable; ln -sf /opt/wine-stable/bin/wine /usr/local/bin/wine; cp /mnt/wine/connect.exe /home/bi/")
    # Started the way Wine GUI does it: from its own view of Wine, each app in an environment of its own.
    vm.user("cd /usr/share/wine-gui; python3 -B -c 'from winegui import runtime; print(runtime.loader())' > ~/loader")
    vm.user(f"mkdir -p {APPS}/one/prefix {APPS}/two; WINEPREFIX={APPS}/one/prefix WINEDEBUG=-all WINEDLLOVERRIDES='mscoree,mshtml=;winemenubuilder.exe=d' "
            f"timeout 1500 $(cat ~/loader) wineboot -i >/dev/null 2>&1; WINEPREFIX={APPS}/one/prefix /opt/wine-stable/bin/wineserver -w; "
            f"cp -a {APPS}/one/prefix {APPS}/two/", timeout=300)
    assert int(vm.run(f"ls {APPS}/two/prefix/drive_c/windows/system32 | wc -l")) > 100, "Wine did not start"
    for app, name in (("one", "PuTTY"), ("two", "PSFTP")):
        vm.run(f"cat > {APPS}/{app}/app.json; chown -R bi: {APPS}/{app}/app.json", stdin=json.dumps({"id": app, "name": name}))


def connect(vm, app, kind, port):
    """Let a Windows app connect. Its name says where its answer goes."""
    unit = f"win-{app}-{kind}"
    vm.run(f"rm -f /tmp/{unit}.out; systemd-run --quiet --collect --unit={unit} --uid=1000 --setenv=HOME=/home/bi --setenv=WINEPREFIX={APPS}/{app}/prefix "
           f"--setenv=WINEDEBUG=-all -p StandardOutput=file:/tmp/{unit}.out $(cat /home/bi/loader) /home/bi/connect.exe {kind} {SITE}:{port}")
    return unit


def test_each_windows_app_is_asked_about_by_itself(vm, net):
    one = connect(vm, "one", "tcp", 80)
    assert vm.window("Outgoing connection", 60), "no question about the first app"
    vm.run("sleep 2")
    vm.screenshot(vm.dir.parent / "bi-firewall-windows.png")
    answer(vm, allow=True)
    vm.until(f"grep -q 'result: <nil>' /tmp/{one}.out", 60, "the first app's connection")

    two = connect(vm, "two", "tcp", 80)
    assert vm.window("Outgoing connection", 60), "a yes to one Windows app let another one through"
    answer(vm, allow=False)
    vm.until(f"grep -q result: /tmp/{two}.out", 90)
    assert "<nil>" not in vm.run(f"cat /tmp/{two}.out")


def test_one_answer_is_enough_for_an_app(vm, net):
    # UDP is sent by the program itself, not by the server.
    before = net.packets_to(9999)
    connect(vm, "one", "udp", 9999)
    assert not vm.window("Outgoing connection", 25), "asked twice about the same app and address"
    assert net.packets_to(9999) > before
    connect(vm, "two", "udp", 9999)
    vm.run("sleep 8")
    assert net.packets_to(9999) == before + 1
