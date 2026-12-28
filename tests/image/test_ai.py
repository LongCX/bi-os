"""The AI machine: a menu entry until somebody clicks it, and a wall around it that is always there."""
import re
import subprocess

# The machine, a device at home, one in the Tailscale network, and a site on the internet, each in
# a network of its own around bi-os and its firewall.
AROUND = r"""
set -e
ip link set lo up
for n in ai home tail net; do ip netns add $n; ip -n $n link set lo up; done
join() { ip link add $1 type veth peer name e0 netns $2; ip link set $1 up; ip -n $2 link set e0 up; }
ip link add virbr-ai type bridge; ip addr add 10.213.77.1/24 dev virbr-ai; ip link set virbr-ai up
join vnet0 ai; ip link set vnet0 master virbr-ai
ip -n ai addr add 10.213.77.2/24 dev e0; ip -n ai route add default via 10.213.77.1
join wlan0 home; ip addr add 192.168.1.10/24 dev wlan0
for a in 192.168.1.50/24 172.17.0.2/32 10.0.0.7/32; do ip -n home addr add $a dev e0; done
ip -n home route add default via 192.168.1.10; for a in 172.17.0.2 10.0.0.7; do ip route add $a via 192.168.1.50; done
join tailscale0 tail; ip addr add 100.100.1.1/32 dev tailscale0; ip route add 100.64.0.0/10 dev tailscale0; ip route add 192.168.77.0/24 dev tailscale0
for a in 100.100.1.5/32 192.168.77.5/32; do ip -n tail addr add $a dev e0; done; ip -n tail route add default dev e0
for i in tailscale0; do sysctl -qw net.ipv4.conf.$i.proxy_arp=1; done; ip netns exec tail sysctl -qw net.ipv4.conf.e0.proxy_arp=1
join eth0 net; ip addr add 203.0.113.2/24 dev eth0
ip -n net addr add 203.0.113.9/24 dev e0; ip -n net route add default via 203.0.113.2
sysctl -qw net.ipv4.ip_forward=1
serve() { "$@" python3 -c '
import socket, time
kept = [socket.create_server(("0.0.0.0", port)) for port in (22, 53, 80, 3389)]
time.sleep(60)' & }
serve; for n in ai home tail net; do serve ip netns exec $n; done
sleep 1.5
/usr/lib/ufw/ufw-init start >/dev/null 2>&1
nft -f /usr/share/bi-os/ai-wall.nft
# What Tailscale's service puts in front of everything else once it is up (util/linuxfw in its source).
iptables -N ts-forward; iptables -I FORWARD 1 -j ts-forward
iptables -A ts-forward -i tailscale0 -j MARK --set-xmark 0x40000/0xff0000
iptables -A ts-forward -m mark --mark 0x40000/0xff0000 -j ACCEPT
iptables -A ts-forward -s 100.64.0.0/10 -o tailscale0 -j DROP
iptables -A ts-forward -o tailscale0 -j ACCEPT
iptables -N ts-input; iptables -I INPUT 1 -j ts-input; iptables -A ts-input -i tailscale0 -j ACCEPT
try() {
    if ip netns exec $1 python3 -c 'import socket, sys; socket.create_connection((sys.argv[1], int(sys.argv[2])), 2)' $2 $3 2>/dev/null; then echo "$1 $2 $3 yes"; else echo "$1 $2 $3 no"; fi &
}
ip netns add here 2>/dev/null; mount --bind /proc/self/ns/net /run/netns/here
for to in "203.0.113.9 80" "10.213.77.1 53" "192.168.1.50 80" "100.100.1.5 80" "192.168.77.5 80" "172.17.0.2 80" "10.0.0.7 80" \
          "10.213.77.1 3389" "10.213.77.1 80" "192.168.1.10 3389" "100.100.1.1 80" "203.0.113.2 80"; do try ai $to; done
for from in here home tail net; do try $from 10.213.77.2 22; done
try home 192.168.1.10 3389; try here 100.100.1.5 80
sleep 4
"""
INSIDE = """
mount --make-rprivate /; mount -t proc proc "$1/proc"; mount -t sysfs sysfs "$1/sys"; mount --rbind /dev "$1/dev"
mount -t tmpfs tmpfs "$1/run"; mount -t tmpfs tmpfs "$1/tmp"
exec chroot "$1" /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8 bash -c "$2"
"""


def test_the_machine_gets_to_the_internet_and_nowhere_else(rootfs):
    done = subprocess.run(["unshare", "--net", "--mount", "--pid", "--fork", "--kill-child", "bash", "-c", INSIDE, "-", rootfs, AROUND],
                          capture_output=True, text=True, timeout=60)
    found = {tuple(line.split()[:3]): line.endswith("yes") for line in done.stdout.splitlines() if re.search(" (yes|no)$", line)}
    assert found == {
        ("ai", "203.0.113.9", "80"): True, ("ai", "10.213.77.1", "53"): True,             # the internet, and names
        ("ai", "192.168.1.50", "80"): False, ("ai", "10.0.0.7", "80"): False,             # home
        ("ai", "100.100.1.5", "80"): False, ("ai", "192.168.77.5", "80"): False,          # Tailscale, and networks behind it
        ("ai", "172.17.0.2", "80"): False,                                                # containers
        ("ai", "10.213.77.1", "3389"): False, ("ai", "10.213.77.1", "80"): False,         # bi-os itself,
        ("ai", "192.168.1.10", "3389"): False, ("ai", "203.0.113.2", "80"): False,        # by whichever address
        ("ai", "100.100.1.1", "80"): False,
        ("here", "10.213.77.2", "22"): True, ("home", "10.213.77.2", "22"): False,        # bi-os gets in, others do not
        ("tail", "10.213.77.2", "22"): False, ("net", "10.213.77.2", "22"): False,
        ("home", "192.168.1.10", "3389"): True, ("here", "100.100.1.5", "80"): True,      # and all else is as it was
    }, done.stderr[-1500:]


def test_no_machine_runs_without_the_wall(rootfs):
    """It is up before the network, and libvirt's service does not start when it is missing."""
    system = rootfs / "etc/systemd/system"
    for folder in ("multi-user.target.wants", "libvirtd.service.requires"):
        assert (system / folder / "bi-ai-wall.service").is_symlink(), folder
    unit = (rootfs / "usr/lib/systemd/system/bi-ai-wall.service").read_text()
    assert re.search(r"^Before=.*network-pre\.target.*libvirtd\.service", unit, re.M) and "/usr/share/bi-os/ai-wall.nft" in unit


def test_only_the_entry_is_in_the_image(rootfs, dpkg):
    entry = (rootfs / "usr/share/applications/bi-ai.desktop").read_text()
    assert "\nExec=bi-ai\n" in entry
    actions = re.search(r"^Actions=(.+);$", entry, re.M)[1].split(";")
    assert all(f"[Desktop Action {name}]" in entry and f"Exec=bi-ai {name}" in entry for name in actions)
    # Everything else is fetched at the first click.
    assert not {"virt-manager", "qemu-system-x86", "libvirt-daemon-system"} & set(dpkg)
    assert not (rootfs / "var/lib/libvirt/bi-ai").exists()
    # What the first click needs is there: to check Ubuntu's signature, for the keys, and for the first start.
    for program in ("gpgv", "ssh", "ssh-keygen", "xorriso", "foot", "notify-send"):
        assert (rootfs / "usr/bin" / program).exists(), program
    assert (rootfs / "usr/lib/bi-os/bi_ai/setup.sh").exists()
    for key in ("ubuntu-cloudimage-keyring", "bi-claude"):
        assert (rootfs / f"usr/share/keyrings/{key}.gpg").exists(), key


def test_ssh_knows_the_way_without_asking(rootfs):
    done = subprocess.run(["chroot", rootfs, "/usr/bin/env", "-i", "PATH=/usr/bin", "HOME=/nonexistent", "ssh", "-G", "ai-machine"], capture_output=True, text=True)
    said = dict(line.split(" ", 1) for line in done.stdout.splitlines())
    assert (said["hostname"], said["user"], said["stricthostkeychecking"]) == ("10.213.77.2", "ai", "true"), done.stderr
    assert said["forwardagent"] == "no" and said["identityfile"] == "/var/lib/libvirt/bi-ai/access/key"
    assert "10.213.77.2 ai-machine" in (rootfs / "etc/hosts").read_text()
