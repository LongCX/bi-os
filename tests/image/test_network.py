import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def settings(path):
    return dict(re.findall(r'^([A-Za-z0-9_]+)=[ \t]*"?([^"\n]*)"?$', path.read_text(), re.M))


def test_inbound_is_blocked_by_default(rootfs):
    assert settings(rootfs / "etc/ufw/ufw.conf")["ENABLED"] == "yes"
    default = settings(rootfs / "etc/default/ufw")
    assert (default["DEFAULT_INPUT_POLICY"], default["IPV6"]) == ("DROP", "yes")
    assert (rootfs / "etc/systemd/system/multi-user.target.wants/ufw.service").is_symlink()


@pytest.mark.parametrize("name", ["before.rules", "before6.rules"])
def test_the_stock_exceptions_for_ping_and_discovery_are_gone(rootfs, name):
    rules = [l for l in (rootfs / "etc/ufw" / name).read_text().splitlines() if l.startswith("-A") and "input" in l]
    assert rules
    for rule in rules:
        assert not re.search(r"--dport (5353|1900)|echo-request", rule), rule


def test_dns_is_encrypted(rootfs):
    dns = settings(rootfs / "etc/systemd/resolved.conf.d/10-bi-os.conf")
    assert dns["DNS"] == ("9.9.9.9#dns.quad9.net 149.112.112.112#dns.quad9.net "
                          "2620:fe::fe#dns.quad9.net 2620:fe::9#dns.quad9.net")
    assert (dns["DNSOverTLS"], dns["Domains"], dns["FallbackDNS"]) == ("yes", "~.", "")


def test_the_choice_of_dns(rootfs):
    said = subprocess.run(["chroot", str(rootfs), "bi-dns", "status"], capture_output=True, text=True)
    assert said.stdout == "quad9\n", said.stderr
    # Only the small part that writes the setting runs as root, and it asks by its own name.
    policy = (rootfs / "usr/share/polkit-1/actions/org.bi.dns.policy").read_text()
    helper = re.search(r'exec.path">([^<]+)<', policy)[1]
    assert (rootfs / helper[1:]).stat().st_mode & 0o111 and "auth_admin_keep" in policy
    for wrong in (["nextdns", "abc123"], ["nextdns", "a b", ""], ["other"]):
        assert subprocess.run(["chroot", str(rootfs), helper, *wrong], capture_output=True).returncode == 2


def test_dns_inside_a_wireguard_tunnel_is_left_alone(rootfs):
    text = (rootfs / "etc/NetworkManager/conf.d/bi-os.conf").read_text()
    section = text.split("[connection-wireguard]")[1]
    assert "match-device=type:wireguard" in section and "connection.dns-over-tls=0" in section


def rules(rootfs):
    return {p.name: json.loads(p.read_text()) for p in (rootfs / "etc/opensnitchd/rules").glob("*.json")}


def test_unknown_apps_are_refused_when_nobody_answers(rootfs):
    assert json.loads((rootfs / "etc/opensnitchd/default-config.json").read_text())["DefaultAction"] == "deny"
    ui = settings(rootfs / "etc/skel/.config/opensnitch/settings.conf")
    assert ui["default_action"] == "0"  # 0 is "deny" in the list the program shows
    assert (rootfs / "etc/systemd/system/multi-user.target.wants/opensnitch.service").is_symlink()


def test_shipped_rules_are_named_so_the_vault_can_update_them(rootfs):
    assert rules(rootfs) and all(re.fullmatch(r"000-bi-[a-z0-9-]+\.json", n) for n in rules(rootfs))
    assert all(r["name"] + ".json" == n and r["duration"] == "always" and r["enabled"] for n, r in rules(rootfs).items())


def test_every_allowed_program_exists(rootfs):
    tests = [t for r in rules(rootfs).values() for t in (r["operator"], *r["operator"]["list"])]
    paths = {t["data"] for t in tests if t["operand"] == "process.path" and t["type"] == "simple"}
    # These come with an app that is only fetched on request; test_apps.py looks at them.
    later = {"/usr/bin/docker-proxy", "/usr/sbin/dnsmasq", "/usr/sbin/tailscaled"}
    assert later <= paths
    for path in paths - later:
        target = subprocess.run(["chroot", str(rootfs), "readlink", "-e", path], capture_output=True, text=True).stdout.strip()
        assert target == path, f"{path} is {target or 'missing'}; the firewall sees the real path"


def test_no_tool_that_runs_others_is_allowed(rootfs):
    allowed = {p.rsplit("/", 1)[-1] for r in rules(rootfs).values()
               if (p := r["operator"]["data"]) and r["operator"]["operand"] == "process.path"}
    assert {"systemd-resolved", "systemd-timesyncd", "NetworkManager", "http"} <= allowed
    assert not allowed & {"curl", "wget", "git", "bash", "python3", "python3.14", "node", "ssh", "brave", "docker", "claude"}


def test_the_firewall_knows_the_neighbourhood(rootfs):
    lists = rootfs / "usr/share/bi-os/firewall"
    trusted = {line[8:] for line in (lists / "trusted/domains.txt").read_text().splitlines()}
    assert {"google.com", "ubuntu.com", "vnexpress.net", "zalo.me", "shopee.vn", "anthropic.com"} <= trusted and len(trusted) > 80_000
    assert not trusted & {"doubleclick.net", "github.io", "amazonaws.com", "mediafire.com", "mega.nz", "pastebin.com", "weebly.com", "glitch.me", "000webhostapp.com"}
    sys.path.insert(0, str(ROOT / "src"))
    from bi_firewall.sites import Sites
    sites = Sites(lists / "sites.db")
    assert sites.host("www.youtube.com").owner == "Google" and sites.host("chat.zalo.me").owner == "VNG"
    assert sites.address("1.52.3.4").country == "VN"


def test_next_to_no_dangerous_site_gets_through_in_the_normal_mode(rootfs):
    # 8,200 of them did, below free web hosts that many people visit.
    lists = rootfs / "usr/share/bi-os/firewall"
    trusted = {line[8:] for line in (lists / "trusted/domains.txt").read_text().splitlines()}
    db = sqlite3.connect(f"file:{lists}/sites.db?mode=ro&immutable=1", uri=True)
    dangerous = [name for name, in db.execute("SELECT name FROM site WHERE danger IN ('harmful', 'mining', 'stalkerware')")]
    through = [name for name in dangerous if any(name.split(".", n)[-1] in trusted for n in range(name.count(".")))]
    assert len(dangerous) > 100_000 and len(through) < 40, through[:20]  # below Google and Zalo, which are trusted all the same


def test_the_lists_update_themselves(rootfs, tmp_path):
    script = """
    set -e; root=$1 work=$2; mkdir -p $work/up $work/tmp $work/new
    mount -t overlay overlay -o lowerdir=$root,upperdir=$work/up,workdir=$work/tmp $work/new; cd $work/new
    mount -t proc proc proc; mount --rbind /dev dev; mount -t tmpfs tmpfs run; rm -f etc/resolv.conf; cat /etc/resolv.conf > etc/resolv.conf
    [ -z "$BI_EXTRA_CA" ] || { cp "$BI_EXTRA_CA" usr/local/share/ca-certificates/extra.crt; chroot . update-ca-certificates >/dev/null 2>&1; }
    chroot . /usr/lib/bi-os/bi-firewall-update now
    chroot . readlink /run/bi-firewall
    """
    done = subprocess.run(["unshare", "--mount", "--pid", "--fork", "--kill-child", "bash", "-c", script, "-", rootfs, tmp_path],
                          capture_output=True, text=True)
    assert done.stdout.split()[0] == "updated" and done.stdout.split()[1].startswith("/var/lib/bi-firewall/20"), done.stdout + done.stderr[-1500:]


def test_portal_helper(rootfs):
    assert (rootfs / "usr/bin/bi-portal").stat().st_mode & 0o111
    assert (rootfs / "usr/share/applications/bi-portal.desktop").exists()


def test_networkmanager_looks_after_wired_networks_too(rootfs):
    shipped = [p.name for p in (rootfs / "usr/lib/NetworkManager/conf.d").glob("*.conf") if "unmanaged-devices=" in p.read_text()]
    for name in shipped:
        ours = rootfs / "etc/NetworkManager/conf.d" / name
        assert ours.exists() and "unmanaged-devices" not in ours.read_text()


def test_programs_ask_for_names_where_the_firewall_can_listen(rootfs):
    # The firewall holds back DNS replies to port 53 until it has read them. With
    # nss-resolve, programs get names another way, and the first connection to a
    # forbidden name slips through before the firewall knows which name it is.
    hosts = re.search(r"^hosts:\s*(.*)$", (rootfs / "etc/nsswitch.conf").read_text(), re.M)[1].split()
    assert "resolve" not in hosts and hosts[-1] == "dns"


def test_the_daily_library_cache_job_is_not_repeated_at_every_start(rootfs):
    # /etc/.updated older than /usr means "just updated" to systemd.
    assert (rootfs / "etc/.updated").stat().st_mtime >= (rootfs / "usr").stat().st_mtime


def test_the_firewall_daemon_is_the_corrected_one(rootfs):
    assert (rootfs / "usr/bin/opensnitchd.ubuntu").exists() and (rootfs / "usr/bin/opensnitchd").exists()
    diverted = subprocess.run(["chroot", str(rootfs), "dpkg-divert", "--list", "/usr/bin/opensnitchd"], capture_output=True, text=True).stdout
    assert "opensnitchd.ubuntu" in diverted, "an update of the package would bring the old one back"


def test_the_sign_in_helper_overrides_our_dns_settings(rootfs):
    ours = [p.name for p in (rootfs / "etc/systemd/resolved.conf.d").glob("*.conf")]
    helper = re.search(r"resolved\.conf\.d/(\S+\.conf)", (rootfs / "usr/bin/bi-portal").read_text())[1]
    assert all(name < helper for name in ours)  # systemd reads them in order of name; the last one wins


def test_nothing_gets_out_without_the_outbound_firewall(rootfs):
    # It takes its own rules away when it stops, and has none before it starts.
    unit = (rootfs / "etc/systemd/system/bi-gate.service").read_text()
    assert "Before=network-pre.target opensnitch.service" in unit and "bi-gate close" in unit
    assert (rootfs / "etc/systemd/system/multi-user.target.wants/bi-gate.service").is_symlink()
    daemon = "".join(f.read_text() for f in (rootfs / "etc/systemd/system/opensnitch.service.d").glob("*.conf"))
    for line in ("ExecStartPost=/usr/lib/bi-os/bi-gate open", "ExecStop=/usr/lib/bi-os/bi-gate close", "ExecStopPost=/usr/lib/bi-os/bi-gate close"):
        assert f"{line}\n" in daemon


def test_the_search_for_neighbours_stays_off(rootfs):
    """Wine brings avahi-daemon along, which would start at once and call out into the local network."""
    for unit in ("avahi-daemon.service", "avahi-daemon.socket"):
        assert os.readlink(rootfs / "etc/systemd/system" / unit) == "/dev/null"
