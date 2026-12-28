"""Docker and virtual machines, installed by a click from what the vault kept, and at work behind the firewall."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from fakenet import FakeNet
from harness import VM
from test_network import trust

ROOTFS = Path(os.environ.get("BI_ROOTFS", Path(__file__).resolve().parents[2] / "out/rootfs"))
# Fetch an app's packages the way a session with a vault does: installed once, installers kept.
FETCH = """
set -e
root=$1 work=$2 store=$3
mkdir -p $work/up $work/tmp $work/new
mount -t overlay overlay -o lowerdir=$root,upperdir=$work/up,workdir=$work/tmp $work/new
cd $work/new
mount -t proc proc proc; mount --rbind /dev dev; mount -t tmpfs tmpfs run
rm -f etc/resolv.conf; cat /etc/resolv.conf > etc/resolv.conf
[ -z "$BI_EXTRA_CA" ] || { cp "$BI_EXTRA_CA" usr/local/share/ca-certificates/extra.crt; chroot . update-ca-certificates >/dev/null 2>&1; }
mkdir -p var/lib/bi-apps; mount --bind $store var/lib/bi-apps
for app in docker kvm; do chroot . /usr/lib/bi-os/bi-get-root $app; done
"""
WEB = """package main
import ("fmt"; "net/http")
func main() { http.ListenAndServe(":80", http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { fmt.Fprint(w, "from a container") })) }
"""


@pytest.fixture(scope="module")
def installers(scratch):
    """A disk that holds what the vault would have kept, and a tiny program to put in a container."""
    store = scratch / "store"
    store.mkdir()
    subprocess.run(["unshare", "--mount", "--pid", "--fork", "--kill-child", "bash", "-c", FETCH, "-", ROOTFS, scratch / "fetch", store],
                   check=True, stdout=subprocess.DEVNULL, env={**os.environ, "BI_EXTRA_CA": os.environ.get("BI_EXTRA_CA", "")})
    shutil.rmtree(scratch / "fetch", ignore_errors=True)
    (store / "web").mkdir()
    (scratch / "web.go").write_text(WEB)
    subprocess.run(["go", "build", "-ldflags=-s -w", "-o", store / "web/web", scratch / "web.go"], check=True, env={**os.environ, "CGO_ENABLED": "0"})
    (store / "web/Dockerfile").write_text('FROM scratch\nCOPY web /web\nCMD ["/web"]\n')
    (store / "web/compose.yaml").write_text("services:\n  web:\n    image: web\n    ports: ['8081:80']\n")
    subprocess.run(["chmod", "-R", "a+rX", store], check=True)
    disk = scratch / "installers.img"
    subprocess.run(["mkfs.ext4", "-q", "-L", "installers", "-d", store, disk, "900M"], check=True)
    shutil.rmtree(store)
    return disk


@pytest.fixture(scope="module")
def net(tmp_path_factory):
    return FakeNet(tmp_path_factory.mktemp("net"))


@pytest.fixture(scope="module")
def vm(stick, installers, net):
    with VM(usb=stick, disks=[installers], ram_mb=9216, net=net.qemu_args()) as vm:
        vm.wait_up()
        vm.wait_desktop()
        vm.steady()
        trust(vm, net)
        vm.run("mkdir -p /var/lib/bi-apps; mount LABEL=installers /var/lib/bi-apps")
        yield vm


def test_docker_installs_from_the_kept_files(vm):
    vm.user("pkexec /usr/lib/bi-os/bi-get-root docker", timeout=300)
    # Not running until needed, and usable without logging in again.
    assert vm.run("systemctl is-enabled docker.service", check=False) == "disabled"
    assert vm.user("docker version --format '{{.Server.Version}}'", timeout=120)


def test_docker_builds_and_runs_on_the_live_system(vm):
    vm.user("cd /var/lib/bi-apps/web && docker build -q -t web . && docker run -d --name one -p 8080:80 web", timeout=240)
    vm.until("curl -s http://127.0.0.1:8080/ | grep -q 'from a container'", 60, "the container's answer")
    vm.user("cd /var/lib/bi-apps/web && docker compose -p two up -d", timeout=120)
    vm.until("curl -s http://127.0.0.1:8081/ | grep -q 'from a container'", 60, "the answer of the composed container")


def test_containers_are_not_open_to_the_network(vm):
    # Docker goes around ufw, so what it opens has to stay on this computer.
    listening = vm.run("ss -Htln '( sport = 8080 or sport = 8081 )' | awk '{print $4}'").split()
    assert sorted(listening) == ["127.0.0.1:8080", "127.0.0.1:8081"]
    here = vm.run("ip -4 -o addr show scope global | grep -v 'docker\\|br-\\|virbr' | awk '{print $4}' | cut -d/ -f1 | head -1")
    assert not vm.ok(f"curl -s --max-time 5 http://{here}:8080/")


def test_virtual_machines_install_and_run(vm):
    vm.user("pkexec /usr/lib/bi-os/bi-get-root kvm", timeout=600)
    vm.until("virsh -c qemu:///system net-info default | grep -q 'Active: *yes'", 60, "the network of the virtual machines")
    vm.user("virt-install --connect qemu:///system --name tiny --memory 64 --disk none --import --osinfo generic "
            "--virt-type qemu --graphics spice --network default --noautoconsole", timeout=120)
    assert "running" in vm.user("virsh -c qemu:///system domstate tiny")


def test_virtual_machines_reach_the_internet(vm, net):
    # A pretend machine on the same bridge: it needs an address, names and a way out.
    vm.run("ip netns add guest; ip link add vm0 type veth peer name eth0 netns guest; ip link set vm0 master virbr0 up; "
           "ip netns exec guest ip link set eth0 up; ip netns exec guest ip link set lo up")
    vm.run("ip netns exec guest dhcpcd -4 -1 -t 40 --noconfigure eth0 2>&1 | grep -oE 'offered [0-9.]+' > /tmp/offer", timeout=90)
    assert vm.run("cat /tmp/offer").startswith("offered 192.168.122.")
    vm.run("ip netns exec guest ip addr add 192.168.122.200/24 dev eth0; ip netns exec guest ip route add default via 192.168.122.1")
    assert vm.ok("ip netns exec guest curl -s --max-time 20 --dns-servers 192.168.122.1 http://9.9.9.80/ "
                 "|| ip netns exec guest curl -s --max-time 20 http://9.9.9.80/")
    assert vm.ok("ip netns exec guest python3 -c 'import socket,struct;s=socket.socket(2,2);s.settimeout(20);"
                 "s.sendto(struct.pack(\"!6H\",7,256,1,0,0,0)+b\"\\x07example\\x03com\\0\\0\\x01\\0\\x01\",(\"192.168.122.1\",53));"
                 "assert b\"\\x09\\x09\\x09\\x50\" in s.recv(512)'", timeout=60)


def test_the_firewall_is_still_up(vm):
    assert "Status: active" in vm.run("ufw status")
    assert "deny (incoming)" in vm.run("ufw status verbose")
