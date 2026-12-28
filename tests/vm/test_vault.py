"""The vault, from making one to pulling the stick out while it is open.

The tests share one stick and run in order, like a week of use: each start of the
machine sees what the one before it left behind.
"""
import json
import subprocess
import time

import pytest

from harness import VM, make_stick

PASSWORD = "lotus root 9"
RDP = "ss -Hltn 'sport = :3389' | grep -q ."
VAULT_START = 8 * 1024**3
# One file per place the vault can keep.
MARKS = {
    "network": ["/etc/wireguard/mark.conf"],
    "firewall": ["/etc/opensnitchd/rules/mark.json", "/home/bi/.config/opensnitch/mark"],
    "syncthing": ["/home/bi/.local/state/syncthing/mark", "/home/bi/Sync/mark"],
    "remote": ["/home/bi/.config/lamco-rdp-server/mark"],
    "tailscale": ["/var/lib/tailscale/mark"],
    "saved": ["/home/bi/Saved/mark"],
    "claude": ["/home/bi/.claude/mark"],
    "apps": ["/var/lib/bi-apps/mark"],
    "vscode": ["/home/bi/.config/Code/mark", "/home/bi/.vscode/mark"],
    "fluxdown": ["/home/bi/.local/share/fluxdown/mark"],
    "browser": ["/home/bi/.config/BraveSoftware/mark"],
    "ngosen": ["/home/bi/.local/share/ngosen/mark"],
}
KEPT = ["network", "firewall", "remote", "tailscale", "syncthing", "saved", "claude", "apps", "vscode", "fluxdown"]


@pytest.fixture(scope="module")
def stick(scratch):
    path = make_stick(scratch / "vault.img")
    yield path
    path.unlink()


def start(stick, password=None, desktop=True, slip=None):
    """Start the machine, answering the vault question when a password (or "") is given."""
    vm = VM(usb=stick, ram_mb=7424)
    vm.__enter__()
    try:
        vm.wait_up()
        if password is not None:
            vm.until("pgrep -f '^plymouth ask-for-password'", 60, "the vault question")
            time.sleep(10)  # until the question is drawn
            if slip:
                vm.type(slip + "\n")
                vm.until("pgrep -f '^plymouth ask-for-password --prompt=Wrong password'", 30, "being asked again")
                time.sleep(10)
            vm.type(password)
            vm.screenshot(vm.dir.parent / "bi-vault-question.png")
            vm.type("\n")
        if desktop:
            vm.wait_desktop()
        return vm
    except BaseException:
        vm.__exit__(*[RuntimeError, None, None])
        raise


def status(vm):
    return json.loads(vm.run("bi-vault status --json"))


def present(vm):
    return {item for item, files in MARKS.items() if all(vm.ok(f"test -e {f}") for f in files)}


def vault_bytes(stick):
    """A digest of the vault partition."""
    return subprocess.run(f"dd if={stick} bs=1M skip={VAULT_START // 2**20} status=none | sha256sum",
                          shell=True, capture_output=True, text=True, check=True).stdout


def test_a_week_of_use(stick):
    # Day 1: no vault, no question. Make one.
    vm = start(stick)
    with_vm(vm, day_one)
    # Day 2: open it. The default items are back, the others are gone.
    vm = start(stick, PASSWORD)
    with_vm(vm, day_two)
    # Day 3: leave the password blank.
    before = vault_bytes(stick)
    vm = start(stick, "")
    with_vm(vm, day_three)
    assert vault_bytes(stick) == before, "a clean session changed the vault"
    # Day 4: a slip of the finger first. The browser is kept now. Pull the stick out.
    vm = start(stick, PASSWORD, slip="lotus root 8")
    with_vm(vm, day_four)


def with_vm(vm, steps):
    try:
        steps(vm)
    except BaseException as error:
        vm.__exit__(type(error), error, None)
        raise
    vm.__exit__(None, None, None)


def day_one(vm):
    assert status(vm)["state"] == "none"
    assert vm.user("sudo -n id -u") == "0"
    assert vm.user("pkexec id -u") == "0"
    out = vm.run("bi-vault create", stdin=f"{PASSWORD}\n{PASSWORD}\n", timeout=120)
    assert "ready and open" in out
    assert status(vm)["state"] == "open"
    # It is not offered as a drive that was just plugged in: Plasma opened its list of devices for it.
    for device in ("/dev/disk/by-partlabel/bi-vault", "/dev/mapper/bi-vault", "/dev/disk/by-partlabel/ISO9660"):
        vm.until(f"udevadm info -q property {device} | grep -qx UDISKS_IGNORE=1", 20, device)
    vm.until(RDP, 60, "remote desktop: it was only waiting for a password")
    assert len(status(vm)["items"]) == len(KEPT) + 1  # and which apps may use the camera, see below
    for files in MARKS.values():
        for f in files:
            if f.startswith("/home"):
                vm.user(f"mkdir -p $(dirname {f}) && echo mark > {f}")
            else:
                vm.run(f"echo mark > {f}")
    vm.user("""echo '{"/usr/bin/true": {"camera": false}}' > .config/bi-privacy/apps.json""")
    vm.user("kwriteconfig6 --notify --file bi-privacy/settings --group Clipboard --key ForgetAfter 0")
    vm.run("/usr/lib/bi-os/bi-dns-root nextdns abc123 'Lan PC'")
    vm.run("nmcli connection add type wifi con-name cafe ssid cafe wifi-sec.key-mgmt wpa-psk wifi-sec.psk 'wifi password'")
    vm.run("""umask 077; printf '[Interface]\\nPrivateKey = %s\\nAddress = 10.9.0.2/24\\n\\n[Peer]\\nPublicKey = %s\\nAllowedIPs = 10.9.0.0/24\\nEndpoint = 192.0.2.1:51820\\n' \\
        "$(wg genkey)" "$(wg genkey | wg pubkey)" > /etc/wireguard/office.conf; nmcli connection import type wireguard file /etc/wireguard/office.conf""")
    vm.run("rm /etc/opensnitchd/rules/mark.json; echo '{}' > /etc/opensnitchd/rules/mark.json; ufw allow from 203.0.113.7 to any port 8000")
    assert vm.run("stat -c %U:%a /home/bi/.claude /home/bi/.local/state/syncthing").split() == ["bi:700", "bi:700"]
    vm.poweroff()


def day_two(vm):
    assert status(vm)["state"] == "open"
    vm.until(RDP, 60, "remote desktop, which nobody had to switch on")
    # Real connections, saved wherever NetworkManager likes to put them.
    kept = vm.run("grep -rh -A12 'cafe' /etc/netplan /etc/NetworkManager/system-connections", check=False)
    assert "wifi password" in kept, kept
    # Asked while it is still starting, NetworkManager shows the connection without its password.
    ask = "nmcli -s -g 802-11-wireless-security.psk connection show cafe"
    told = vm.run(f"{ask} 2>&1; systemctl show -p ActiveState,SubState NetworkManager", check=False)
    vm.until(f"{ask} | grep -qx 'wifi password'", 30, f"the password of the Wi-Fi network; at first: {told}")
    assert vm.run("nmcli -g connection.type connection show office") == "wireguard"
    assert present(vm) == set(KEPT)
    # Name lookup had started long before the vault was open.
    assert vm.run("bi-dns status") == "nextdns: profile abc123, as Lan--PC"
    assert "Lan--PC-abc123.dns.nextdns.io" in vm.run("resolvectl status")
    assert "/usr/bin/true" in vm.run("cat /home/bi/.config/bi-privacy/apps.json")
    assert vm.user("kreadconfig6 --file bi-privacy/settings --group Clipboard --key ForgetAfter") == "0"
    # The file system was closed properly last time.
    assert not vm.ok("journalctl -k | grep -q 'EXT4-fs.*recover'")
    # The firewall had the saved rule before the network came up.
    order = {u: int(vm.run(f"systemctl show {u} -p ActiveEnterTimestampMonotonic --value"))
             for u in ("bi-vault", "ufw", "NetworkManager")}
    assert order["bi-vault"] < order["ufw"] < order["NetworkManager"], order
    assert "203.0.113.7" in vm.run("iptables -S ufw-user-input")
    # The vault password now guards sudo.
    assert not vm.ok("runuser -u bi -- sudo -n true")
    assert vm.run(f"runuser -u bi -- sudo -kS id -u", stdin=PASSWORD + "\n") == "0"
    # Start keeping the browser too.
    vm.user("mkdir -p .config/BraveSoftware && echo mark > .config/BraveSoftware/mark")
    vm.run("bi-vault enable browser")
    vm.poweroff()


def day_three(vm):
    assert status(vm)["state"] == "clean"
    assert not vm.ok(RDP), "remote desktop is open without a password"
    assert not vm.ok("nmcli connection show cafe") and vm.run("bi-dns status") == "quad9"
    assert present(vm) == set()
    assert "203.0.113.7" not in vm.run("iptables -S ufw-user-input")
    assert vm.user("sudo -n id -u") == "0"
    vm.poweroff()


def day_four(vm):
    assert present(vm) == {*KEPT, "browser"}
    vm.steady()  # the warning needs a desktop to be shown on; at the next login it is shown again
    vm.user("systemd-run --user --quiet --collect --unit=listen bash -c \"dbus-monitor interface=org.freedesktop.Notifications > /tmp/notes\"")
    vm.run("sleep 5")
    vm.qmp("device_del", id="stick")
    vm.until("grep -q '\"lost\"' /run/bi-vault/status.json", 2, "the warning state")
    shown = vm.run("journalctl -u bi-vault-watch --no-pager -o cat", check=False)
    assert "Traceback" not in shown
    vm.until("grep -q 'Vault disconnected' /tmp/notes", 15, "the warning on the screen")
    vm.run("sleep 10")
    vm.screenshot(vm.dir.parent / "bi-vault-lost.png")
