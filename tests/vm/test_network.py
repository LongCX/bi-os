"""Firewall, encrypted DNS and WireGuard, on a small fake internet."""
import json
import time

import pytest

from fakenet import NETWORK_DNS, UNKNOWN, FakeNet
from harness import SPEED, VM

RULES = "/etc/opensnitchd/rules"


@pytest.fixture(scope="module")
def net(tmp_path_factory):
    return FakeNet(tmp_path_factory.mktemp("net"))


@pytest.fixture(scope="module")
def vm(stick, net):
    with VM(usb=stick, ram_mb=7424, net=net.qemu_args()) as vm:
        vm.wait_up()
        vm.wait_desktop()
        vm.steady()
        trust(vm, net)
        vm.until("nmcli -t -f STATE general | grep -q ^connected", 30, "the network")
        vm.until("pgrep -u bi -f local/bin/opensnitch-ui", 60, "the firewall's window")
        yield vm


def trust(vm, net, yes=True):
    """Accept, or stop accepting, the fake Quad9, whose certificate comes from our own authority."""
    path = f"/etc/ssl/certs/{net.ca_name}"
    vm.run(f"cat > {path}" if yes else f"rm {path}", stdin=net.ca)
    vm.run("systemctl restart systemd-resolved")


def rule(vm, name, action, operand, data):
    text = json.dumps({"created": "2026-01-01T00:00:00Z", "updated": "2026-01-01T00:00:00Z", "name": name, "description": "",
                       "action": action, "duration": "always", "enabled": True, "precedence": False, "nolog": False,
                       "operator": {"operand": operand, "data": data, "type": "simple", "list": [], "sensitive": False}})
    vm.run(f"cat > {RULES}/{name}.json", stdin=text)
    vm.run("sleep 3")


def test_names_are_looked_up_over_tls_only(vm, net):
    assert "9.9.9.80" in vm.run("resolvectl query example.com")
    assert net.asked and net.packets_to(853) > 0
    assert net.packets_to(53) == 0


def test_a_dns_server_with_the_wrong_certificate_is_refused(vm, net):
    trust(vm, net, yes=False)
    try:
        assert not vm.ok("timeout 20 resolvectl query example.com")
    finally:
        trust(vm, net)


WEAR = r"""
import socket, sys, threading
def ask():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("127.0.0.1", 9))
for _ in range(700):  # every thread leaves a mark in the kernel's part of the firewall, which holds 300
    t = threading.Thread(target=ask); t.start(); t.join()
said = []
for _ in range(3):
    try: socket.create_connection(("127.0.0.1", 9), 5); said.append("open")
    except OSError as error: said.append(type(error).__name__)
print(*said)
"""


def test_the_firewall_does_not_wear_out(vm):
    # Programs that look up a name connect a UDP socket. After 300 of them the firewall no longer
    # knew whose a connection was, and refused what this computer said to itself, until a restart.
    assert vm.run("python3 -", stdin=WEAR, timeout=60).split() == ["ConnectionRefusedError"] * 3
    vm.run("sleep 6")
    assert vm.run("python3 -", stdin=WEAR.replace("700", "1"), timeout=60).split() == ["ConnectionRefusedError"] * 3


def test_a_nextdns_profile_looks_names_up_instead(vm, net):
    # The fake server stands in for NextDNS as well; the guest turns its address into that one.
    vm.run("iptables -t nat -A OUTPUT -d 45.90.28.0 -p tcp --dport 853 -j DNAT --to-destination 9.9.9.9")
    # There is no page here to confirm the profile, so it offers to go back. First "no", then "yes".
    told = vm.user("echo n | bi-dns nextdns my.nextdns.io/ABC123/setup 'Lan PC'", check=False, timeout=60)
    assert "did not answer" in told and vm.run("bi-dns status") == "quad9"
    vm.user("echo y | bi-dns nextdns my.nextdns.io/ABC123/setup 'Lan PC'", timeout=60)
    assert vm.run("bi-dns status") == "nextdns: profile abc123, as Lan--PC"
    net.called.clear()
    vm.run("systemctl restart systemd-resolved")
    assert "9.9.9.81" in vm.run("resolvectl query example.org")
    assert set(net.called) == {"Lan--PC-abc123.dns.nextdns.io"}
    # Out of reach means no answer, not an answer from somebody else.
    vm.run("iptables -t nat -F OUTPUT; systemctl restart systemd-resolved")
    before = len(net.asked), net.packets_to(53)
    assert not vm.ok("timeout 20 resolvectl query example.com")
    assert (len(net.asked), net.packets_to(53)) == before
    vm.user("bi-dns quad9")
    assert "9.9.9.80" in vm.run("resolvectl query example.com")


def test_programs_are_recognised_with_ebpf(vm):
    # The daemon says nothing when this works, so look at what it holds open.
    assert int(vm.run("ls -l /proc/$(pgrep -x opensnitchd)/fd | grep -c bpf-prog")) > 5
    log = vm.run("cat /var/log/opensnitchd.log; journalctl -u opensnitch -o cat --no-pager")
    assert "falling back" not in log.lower() and "unable to load" not in log.lower(), log[-3000:]


def test_inbound_is_blocked_until_allowed_by_address(vm, net):
    vm.run("systemd-run --quiet --unit=web python3 -m http.server 8000")
    vm.until("ss -ltn | grep -q :8000", 20)
    assert not net.guest_port_answers()
    vm.run("ufw allow from 203.0.113.9 to any port 8000")
    assert not net.guest_port_answers()
    vm.run("ufw allow from 9.9.9.2 to any port 8000")
    assert net.guest_port_answers(60)


def fetch(vm, name, address, seconds=100):
    """Let a program that the firewall has never seen fetch a page. Returns the file it writes."""
    vm.run(f"cp -n /usr/bin/curl /tmp/{name}; rm -f /tmp/{name}.out")
    vm.run(f"systemd-run --quiet --collect --unit={name} --uid=1000 /tmp/{name} -s --max-time {seconds} http://{address}/ -o /tmp/{name}.out")
    return f"/tmp/{name}.out"


def answer(vm, allow):
    """Click in the question. The buttons sit at the bottom right, and take no keys."""
    x, y, width, height = vm.window("Outgoing connection") or pytest.fail("no question came")
    vm.run("sleep 3")
    vm.click(x + width - (84 if allow else 215), y + height - 36)


def mode(vm, name):
    vm.run(f"/usr/lib/bi-os/bi-outbound-root {name}")
    vm.run("sleep 12")  # the daemon reads the list of sites
    assert vm.run("bi-outbound status").startswith(name)


def test_the_firewall_starts_out_strict_and_with_its_lists(vm):
    assert vm.run("bi-outbound status").startswith("strict")
    assert "youtube.com" in vm.run("grep -m1 ' youtube.com$' /run/bi-firewall/trusted/domains.txt")
    # A session that forgets everything does not fetch 50 MB of lists each time.
    assert vm.run("/usr/lib/bi-os/bi-firewall-update") == "not kept"


def test_a_yes_covers_the_site_and_nothing_else(vm):
    page = fetch(vm, "asker", "example.com")
    answer(vm, allow=True)
    vm.until(f"grep -q 'hello from example.com' {page}", 40, "the page after saying yes")
    page = fetch(vm, "asker", "www.example.com")  # below the same name: no second question
    vm.until(f"grep -q 'hello from www.example.com' {page}", 20)
    page = fetch(vm, "asker", UNKNOWN)
    assert vm.window("Outgoing connection"), "another site needs another answer"
    # Nobody would see it behind a window that opens now, and it says no by itself after 45 seconds.
    vm.user("systemd-run --user --quiet --collect --unit=t-film foot --fullscreen --title film sleep 300")
    assert vm.window("film", 20)
    first = 'const all = workspace.stackingOrder.filter(w => w.normalWindow || w.dialog); if (all[all.length - 1].caption == "Outgoing connection") print("bi-window", 0, 0, 0, 0)'
    assert vm._ask_kwin(first, 2), "a film covers the question"
    vm.user("systemctl --user stop t-film")
    vm.screenshot(vm.dir.parent / "bi-firewall-unknown.png")
    answer(vm, allow=False)
    vm.until("! systemctl is-active asker", 60)
    assert not vm.ok(f"test -s {page}")


def test_normal_mode_lets_well_known_sites_through(vm, net):
    mode(vm, "normal")
    # Only for programs that the system has installed.
    vm.run("cp /usr/bin/curl /usr/bin/normal0")
    vm.run("systemd-run --quiet --collect --unit=normal0 --uid=1000 /usr/bin/normal0 -s --max-time 60 http://www.example.com/ -o /tmp/normal0.out")
    vm.until("grep -q 'hello from' /tmp/normal0.out", 30, "a well-known site, without a question")
    page = fetch(vm, "normal1", "www.example.com")
    assert vm.window("Outgoing connection"), "a program from somewhere else has to be asked about"
    answer(vm, allow=False)
    vm.until("! systemctl is-active normal1", 60)
    assert not vm.ok(f"test -s {page}")
    fetch(vm, "normal2", UNKNOWN, 60)
    assert vm.window("Outgoing connection"), "an unknown site has to be asked about"
    answer(vm, allow=False)
    vm.user("systemd-run --user --quiet --collect --unit=t-brave brave-browser --headless --user-data-dir=/tmp/brave-test http://example.com/")
    for _ in range(40 * SPEED):
        if any(site == "example.com" and "Chrome" in browser for site, browser in net.visits):
            break
        time.sleep(1)
    else:
        pytest.fail("Brave did not reach the site")
    vm.user("systemctl --user stop t-brave")


def test_open_mode_lets_everything_through_but_what_the_user_blocked(vm):
    mode(vm, "open")
    rule(vm, "100-no-org", "deny", "dest.host", "example.org")
    page = fetch(vm, "open1", UNKNOWN)
    vm.until(f"grep -q 'hello from' {page}", 30, "the open mode")
    assert not vm.ok("curl -s --max-time 20 http://example.org/")
    vm.screenshot(vm.dir.parent / "bi-firewall-open.png")
    vm.run(f"rm {RULES}/100-no-org.json")
    mode(vm, "strict")


def test_an_unknown_program_is_asked_about_and_then_refused(vm):
    vm.user("cp /usr/bin/curl /tmp/stranger")
    vm.run("systemd-run --quiet --collect --unit=stranger --uid=1000 /tmp/stranger -s --max-time 100 http://example.com/ -o /tmp/stranger.out")
    vm.run("sleep 15")
    vm.screenshot(vm.dir.parent / "bi-firewall-question.png")
    vm.until("! systemctl is-active stranger", 40)
    assert not vm.ok("test -s /tmp/stranger.out")


def test_nothing_slips_through_while_the_firewall_is_busy(vm):
    # OpenSnitch as shipped lets a packet pass when it cannot look at it within a millisecond.
    vm.run("""rm -f /tmp/busy-*; for i in $(seq 25); do cp /usr/bin/curl /tmp/busy-$i
        systemd-run --quiet --collect --uid=1000 --unit=busy-$i /tmp/busy-$i -s --max-time 25 http://example.com/ -o /tmp/busy-$i.out
        done""", timeout=30)
    vm.run("sleep 40")
    assert vm.run("ls /tmp/busy-*.out 2>/dev/null | wc -l") == "0"


def test_nothing_gets_out_while_the_firewall_is_down(vm):
    vm.run("cp /usr/bin/curl /tmp/lucky; rm -f /tmp/lucky.out; systemctl kill --signal=STOP opensnitch")
    try:
        assert not vm.ok("runuser -u bi -- /tmp/lucky -s --max-time 8 http://example.com/")
        # Gone altogether, as after a crash, but not yet started again.
        vm.run("mkdir -p /run/systemd/system/opensnitch.service.d; printf '[Service]\\nRestartSec=60\\n' "
               "> /run/systemd/system/opensnitch.service.d/z.conf; systemctl daemon-reload; systemctl kill --signal=KILL opensnitch")
        assert not vm.ok("runuser -u bi -- /tmp/lucky -s --max-time 8 http://example.com/")
    finally:
        vm.run("rm -r /run/systemd/system/opensnitch.service.d; systemctl daemon-reload; systemctl restart opensnitch; sleep 8")


@pytest.mark.parametrize("kind", ["udp", "mptcp"])
def test_no_kind_of_connection_gets_by_unasked(vm, net, kind):
    # Packets that the kernel sends for itself are let through. Programs must not pass for it.
    script = {"udp": "s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.sendto(b'hello', ('9.9.9.3', 9999)); s.close()",
              "mptcp": "s = socket.socket(socket.AF_INET, socket.SOCK_STREAM, 262); s.settimeout(5); s.connect(('9.9.9.3', 9999))"}[kind]
    before = net.packets_to(9999)
    vm.run(f"cp /usr/bin/python3 /tmp/sly-{kind}; runuser -u bi -- /tmp/sly-{kind} -c \"import socket; {script}\"; sleep 3", check=False)
    assert net.packets_to(9999) == before


def test_no_gap_while_the_firewall_restarts(vm):
    # It takes its own rules away when it is told to stop, as an update of its package does.
    vm.run("cp /usr/bin/curl /tmp/hasty; rm -f /tmp/hasty.log; systemd-run --quiet --collect --uid=1000 --unit=hasty bash -c "
           "'end=$((SECONDS + 75)); while [ $SECONDS -lt $end ]; do /tmp/hasty -s --max-time 1 -o /dev/null http://example.com/ && echo through >> /tmp/hasty.log; sleep .1; done'")
    vm.run("cp /usr/bin/python3 /tmp/slier; sleep 3; systemctl restart opensnitch; sleep 25; systemctl stop opensnitch; sleep 6", timeout=60)
    assert "through" not in vm.run("runuser -u bi -- /tmp/slier -c \"import socket; s = socket.socket(socket.AF_INET, socket.SOCK_STREAM, 262); s.settimeout(5); "
                                   "s.connect(('9.9.9.9', 853)); print('through')\"", check=False)
    vm.run("systemctl start opensnitch", timeout=60)
    vm.until("! systemctl is-active hasty", 20)
    assert vm.run("cat /tmp/hasty.log 2>/dev/null", check=False) == ""


def test_outbound_by_name(vm):
    rule(vm, "500-curl", "allow", "process.path", "/usr/bin/curl")
    rule(vm, "100-no-org", "deny", "dest.host", "example.org")
    assert "hello from example.com" in vm.run("curl -s --max-time 60 http://example.com/")
    assert not vm.ok("curl -s --max-time 20 http://example.org/")


def test_outbound_by_address(vm):
    rule(vm, "100-no-80", "deny", "dest.ip", "9.9.9.80")
    assert not vm.ok("curl -s --max-time 20 http://example.com/")
    vm.run(f"rm {RULES}/100-no-80.json")


def test_wireguard_from_a_conf_file(vm):
    # The other end lives in its own network namespace inside the guest.
    vm.run(r"""set -e
        cd /etc/wireguard; umask 077  # AppArmor lets wg read keys nowhere else
        for n in me peer; do wg genkey > $n.key; wg pubkey < $n.key > $n.pub; done
        ip netns add far
        ip link add veth0 type veth peer name veth1 netns far
        nmcli device set veth0 managed no
        ip addr add 192.168.77.1/24 dev veth0; ip link set veth0 up
        ip -n far addr add 192.168.77.2/24 dev veth1; ip -n far link set veth1 up; ip -n far link set lo up
        ip -n far link add wg0 type wireguard
        ip netns exec far wg set wg0 private-key peer.key listen-port 51820 peer $(cat me.pub) allowed-ips 10.9.0.2/32
        ip -n far addr add 10.9.0.1/24 dev wg0; ip -n far link set wg0 up
        printf '[Interface]\nPrivateKey = %s\nAddress = 10.9.0.2/24\nDNS = 10.9.0.1\n\n[Peer]\nPublicKey = %s\nAllowedIPs = 10.9.0.0/24\nEndpoint = 192.168.77.2:51820\nPersistentKeepalive = 5\n' \
            "$(cat me.key)" "$(cat peer.pub)" > office.conf""")
    dns = '''import socket
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("10.9.0.1", 53))
while True:
    q, a = s.recvfrom(512)
    s.sendto(q[:2] + b"\\x81\\x80\\0\\1\\0\\1\\0\\0\\0\\0" + q[12:q.index(b"\\0", 12) + 5] + b"\\xc0\\x0c\\0\\1\\0\\1\\0\\0\\0\\x3c\\0\\4\\x0a\\x09\\0\\1", a)
'''
    vm.run("cat > /root/dns.py", stdin=dns)
    vm.run("systemd-run --quiet --unit=far-dns ip netns exec far python3 /root/dns.py")
    vm.run("nmcli connection import type wireguard file /etc/wireguard/office.conf")
    vm.run("nmcli connection up office", timeout=30)
    vm.until("wg show office latest-handshakes | awk '{exit $2 == 0}'", 30, "the WireGuard handshake")
    assert "10.9.0.1" in vm.run("resolvectl query --interface=office intranet.test")
    vm.run("nmcli connection delete office")


def test_sign_in_page_helper_puts_encryption_back(vm, net):
    before = net.packets_to(53)
    vm.run("BI_PORTAL_SECONDS=45 bi-portal start")
    assert "DNSOverTLS=no" in vm.run("resolvectl status | sed -n '/Global/,/Link/p' | tr ' ' '\\n' | grep -i dnsovertls | sed 's/-DNSOverTLS/DNSOverTLS=no/; s/+DNSOverTLS/DNSOverTLS=yes/'")
    vm.run("timeout 20 resolvectl query example.net", check=False)
    assert net.packets_to(53) > before, f"the network's own DNS server {NETWORK_DNS} was not asked"
    vm.until("! test -e /run/systemd/resolved.conf.d/90-bi-portal.conf", 20, "encryption coming back")
    vm.run("sleep 2")
    assert "+DNSOverTLS" in vm.run("resolvectl status | head -4")
