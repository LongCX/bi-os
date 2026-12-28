"""Outgoing connections: who is asking, who is at the other end, and the three modes."""
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from bi_firewall import data, mode, rules, update, wording
from bi_firewall.sites import Sites

SUFFIXES = """// ===BEGIN ICANN DOMAINS===
com
net
org
vn
com.vn
uk
co.uk
*.ck
!www.ck
// ===END ICANN DOMAINS===
// ===BEGIN PRIVATE DOMAINS===
github.io
s3.amazonaws.com
*.compute.amazonaws.com
// ===END PRIVATE DOMAINS===
"""


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    folder = tmp_path_factory.mktemp("firewall")
    data.build(
        folder,
        suffixes=SUFFIXES,
        owners={"Google LLC": {"displayName": "Google", "properties": ["google.com", "youtube.com", "gvt1.com", "doubleclick.net"]},
                "VNG Corporation": {"displayName": "VNG", "properties": ["zalo.me"]}},
        trackers={"doubleclick.net"},
        categories={"news": ["vnexpress.net"], "harmful": ["bank-login.example.net", "evil.com", "a.freehost.com", "b.freehost.com", "x.c.freehost.com",
                                                           "old.arstechnica.com", "sites.google.com"], "adult": ["naughty.com"],
                    "files": ["mediafire.com"]},
        ranking=["google.com", "youtube.com", "vnexpress.net", "doubleclick.net", "github.io", "amazonaws.com", "zalo.me", "evil.com", "naughty.com",
                 "mediafire.com", "popular.org", "freehost.com", "arstechnica.com", "pastebin.com"],
        networks=[("1.52.0.0", "1.55.255.255", "FPT-AS-AP The Corporation for Financing & Promoting Technology", "VN"),
                  ("2a00:1450::", "2a00:1450:ffff:ffff:ffff:ffff:ffff:ffff", "EXAMPLE-AS Example Net", "US")],
        extra={"youtube.com": "video", "ubuntu.com": "updates"},
        trust=["ubuntu.com", "google.com"], distrust=["pastebin.com"])
    return folder


@pytest.fixture(scope="module")
def sites(built):
    return Sites(built / "sites.db")


# --- who is at the other end ----------------------------------------------------
def test_a_well_known_site(sites):
    site = sites.host("rr3---sn.youtube.com")
    assert (site.name, site.owner, site.category) == ("youtube.com", "Google", "video")
    assert site.known and not site.danger


def test_a_site_nobody_knows(sites):
    site = sites.host("a.b.strange-name.com.vn")
    assert site.name == "strange-name.com.vn" and site.owner is None and not site.known


def test_places_where_anyone_can_publish_are_not_vouched_for(sites):
    site = sites.host("someone.github.io")
    assert site.name == "someone.github.io" and site.shared_by == "github.io" and not site.known
    assert sites.host("ec2-1.eu.compute.amazonaws.com").shared_by == "compute.amazonaws.com"


@pytest.mark.parametrize("host, danger", [("www.evil.com", "harmful"), ("bank-login.example.net", "harmful"), ("stats.doubleclick.net", "tracker")])
def test_bad_company_is_recognised(sites, host, danger):
    assert sites.host(host).danger == danger


def test_a_bare_address_has_at_least_a_network(sites):
    assert sites.address("1.52.3.4").owner == "The Corporation for Financing & Promoting Technology"
    assert sites.address("1.52.3.4").country == "VN"
    assert sites.address("2a00:1450::1").owner == "Example Net"
    assert sites.address("9.9.9.9").owner is None
    assert sites.address("192.168.1.20").local and sites.address("fe80::1").local


def test_everything_of_one_owner(sites):
    assert sites.owned_by("Google") == ["doubleclick.net", "google.com", "gvt1.com", "youtube.com"]


# --- the trusted list -------------------------------------------------------------
def test_who_is_trusted(built):
    listed = {line.split()[1] for line in (built / "trusted/domains.txt").read_text().splitlines() if line.startswith("0.0.0.0")}
    assert {"google.com", "youtube.com", "vnexpress.net", "zalo.me", "popular.org", "ubuntu.com"} <= listed
    # Not: harmful, trackers, adult, places where anyone can put a file or a page.
    assert not listed & {"evil.com", "doubleclick.net", "naughty.com", "mediafire.com", "github.io", "amazonaws.com"}


def test_who_gives_room_to_bad_sites_is_not_trusted(built, sites):
    """The daemon takes a name in the list for everything below it, so one free web host would let thousands of traps through."""
    listed = {line.split()[1] for line in (built / "trusted/domains.txt").read_text().splitlines() if line.startswith("0.0.0.0")}
    assert not listed & {"freehost.com", "arstechnica.com", "pastebin.com"}
    assert "google.com" in listed  # said by hand: everything would ask otherwise
    # With several of them it is a place where anyone can publish, and the question says so.
    assert sites.host("shop.freehost.com").shared_by == "freehost.com" and not sites.host("shop.freehost.com").known
    assert sites.host("a.freehost.com").danger == "harmful"
    assert sites.host("arstechnica.com").shared_by is None and sites.host("arstechnica.com").known


def test_lists_made_before_that_are_corrected(tmp_path):
    """The build uses its last download again, which was sorted by the rules of its time."""
    data.build(tmp_path, suffixes=SUFFIXES, owners={}, trackers=set(), categories={"harmful": ["a.freehost.com"]}, ranking=["freehost.com", "mega.nz", "popular.org"],
               networks=[], extra={}, trust=[])
    (tmp_path / "trusted/domains.txt").write_text("# old\n0.0.0.0 freehost.com\n0.0.0.0 mega.nz\n0.0.0.0 popular.org\n")
    (tmp_path / "rules").write_text("1")
    for _ in range(2):  # twice is no different from once
        assert data.tighten(tmp_path, extra={"mega.nz": "files"}, trust=["ubuntu.com"], distrust=[]) == 2
        lines = (tmp_path / "trusted/domains.txt").read_text().splitlines()
        assert [line.split()[1] for line in lines if line.startswith("0")] == ["popular.org", "ubuntu.com"]
    assert (tmp_path / "rules").read_text() == str(data.RULES)
    assert Sites(tmp_path / "sites.db").host("mega.nz").category == "files"


def test_a_broken_download_does_not_become_an_empty_list(tmp_path):
    with pytest.raises(data.BadData):
        data.check_sizes({"ranking": 12, "networks": 400000, "owners": 19000, "suffixes": 9000, "harmful": 200000})


# --- the question -----------------------------------------------------------------
def connection(host="www.youtube.com", ip="142.250.1.1", port=443, path="/opt/brave.com/brave/brave", args=("brave",), protocol="tcp", cwd="/home/bi"):
    return SimpleNamespace(dst_host=host, dst_ip=ip, dst_port=port, process_path=path, process_args=list(args), protocol=protocol, process_cwd=cwd,
                           process_id=100, user_id=1000)


def ask(sites, con, name="Brave"):
    return wording.question(con, name, sites)


def test_the_question_names_the_app_the_site_and_its_owner(sites):
    q = ask(sites, connection())
    assert q.title == "Brave wants to connect to youtube.com"
    assert q.about == "Google · Video"
    assert "443" not in q.title + q.about and "142.250" not in q.title + q.about
    assert q.level == "fine"
    assert "142.250.1.1" in q.details and "443" in q.details  # there for those who look


def test_an_unknown_site_says_so_and_what_to_do(sites):
    q = ask(sites, connection("cdn.strange-name.com.vn"))
    assert q.level == "careful" and "not know" in q.hint and "block" in q.hint.lower()


def test_danger_is_plain(sites):
    q = ask(sites, connection("evil.com"))
    assert q.level == "danger" and "steal passwords" in q.hint


def test_an_address_without_a_name(sites):
    q = ask(sites, connection("", "1.52.3.4", 6881), "FluxDown")
    assert q.title == "FluxDown wants to connect to a computer in Vietnam"
    assert "The Corporation for Financing" in q.about
    q = ask(sites, connection("", "192.168.1.20", 22000), "Syncthing")
    assert q.title == "Syncthing wants to connect to a device on your own network"


def test_unencrypted_traffic_is_pointed_out(sites):
    assert "not encrypted" in ask(sites, connection(port=80)).hint
    assert "not encrypted" not in ask(sites, connection()).hint


def test_a_command_shows_what_was_typed(sites):
    q = ask(sites, connection(path="/usr/bin/curl", args=("curl", "https://www.youtube.com/x")), "curl")
    assert "curl https://www.youtube.com/x" in q.source
    q = ask(sites, connection(path="/usr/bin/python3.14", args=("/usr/bin/python3", "/tmp/x.py")), "python3.14")
    assert q.title.startswith("The script x.py wants")


@pytest.mark.parametrize("path, name", [("/opt/brave.com/brave/brave", "Brave"), ("/opt/fluxdown/fluxdownd", "FluxDown"),
                                        ("/opt/google/chrome/chrome", "Google Chrome"), ("/usr/bin/claude", "Claude Code")])
def test_programs_go_by_their_real_name(path, name):
    # OpenSnitch only knows them by the name of the file.
    assert wording.program(path)[0] == name
    assert wording.program("/usr/bin/curl") is None


def test_text_from_programs_cannot_dress_up_the_question(sites):
    q = ask(sites, connection(path="/tmp/x", args=("x", "<b>Safe</b>\n\n\u202eelgoog")), "x")
    command, started_in = q.source.split("\n")  # no third line from the program itself
    assert "<b>" not in command and "\u202e" not in command and started_in == "started in /home/bi"


# --- the answer becomes a rule ------------------------------------------------------
def parts(rule):
    return {(o["operand"], o["type"]): o["data"] for o in rule["operator"]["list"]} or {
        (rule["operator"]["operand"], rule["operator"]["type"]): rule["operator"]["data"]}


def test_allowing_one_site_covers_its_subdomains_for_this_app_only(sites):
    rule = rules.answer(connection(), sites, scope="site", action="allow", duration="always")
    got = parts(rule)
    assert got[("process.path", "simple")] == "/opt/brave.com/brave/brave"
    pattern = got[("dest.host", "regexp")]
    assert re.match(pattern, "rr3---sn.youtube.com") and re.match(pattern, "youtube.com")
    assert not re.match(pattern, "notyoutube.com") and not re.match(pattern, "youtube.com.evil.com")
    assert rule["action"] == "allow" and rule["duration"] == "always"


def test_allowing_an_owner(sites):
    pattern = parts(rules.answer(connection(), sites, "owner", "allow", "until restart"))[("dest.host", "regexp")]
    assert re.match(pattern, "www.google.com") and re.match(pattern, "gvt1.com")
    # Saying yes to Google is not saying yes to being followed around.
    assert not re.match(pattern, "doubleclick.net")


def test_allowing_everything_from_an_app(sites):
    assert parts(rules.answer(connection(), sites, "app", "allow", "always")) == {("process.path", "simple"): "/opt/brave.com/brave/brave"}


def test_without_a_name_the_address_is_used(sites):
    got = parts(rules.answer(connection("", "1.52.3.4"), sites, "site", "deny", "until restart"))
    assert got[("dest.ip", "simple")] == "1.52.3.4"


def test_scripts_are_told_apart_by_their_command(sites):
    con = connection(path="/usr/bin/python3.14", args=("/usr/bin/python3", "/tmp/x.py"))
    got = parts(rules.answer(con, sites, "app", "allow", "always"))
    assert got[("process.command", "simple")] == "/usr/bin/python3 /tmp/x.py"  # not every script there is


APPS = "/home/bi/.local/share/wine-gui/apps"
VIEW = "/home/bi/.local/share/wine-gui/wine/2e84d94a3778"


def windows(prefix=f"{APPS}/putty/prefix", args=("C:\\putty.exe", ""), path=f"{VIEW}/lib/wine/x86_64-unix/wine-preloader", host="youtube.com", **env):
    """A Windows program by itself, as the firewall sees it. That is how it sends UDP."""
    con = connection(host, path=path, args=args, cwd="/")
    con.process_env = {"HOME": "/home/bi", **({"WINEPREFIX": prefix} if prefix else {}), **env}
    return con


def server(*args, **more):
    """TCP connections are made by Wine's server, one for each environment. Its command names no program."""
    return windows(*args, path="/opt/wine-stable/bin/wineserver", args=(f"{VIEW}/lib/wine/../../bin/wineserver",), **more)


def matches(rule, con) -> bool:
    """As the daemon does it, see daemon/rule/operator.go."""
    def one(test):
        what = {"process.path": con.process_path, "process.command": " ".join(con.process_args), "process.id": str(con.process_id),
                "dest.host": con.dst_host, "dest.ip": con.dst_ip}.get(test["operand"])
        if test["operand"].startswith("process.env."):
            what = con.process_env.get(test["operand"].removeprefix("process.env."), "")
        data = test["data"]
        if not test["sensitive"]:
            what, data = what.lower(), data.lower()
        return bool(re.search(data, what)) if test["type"] == "regexp" else what == data
    return all(one(test) for test in rule["operator"]["list"] or [rule["operator"]])


@pytest.mark.parametrize("scope", ["site", "owner", "app"])
def test_our_own_reading_of_a_rule_is_that_of_the_daemon(sites, scope):
    script = connection(path="/usr/bin/python3.14", args=("python3", "/tmp/x.py"))
    cases = [connection(), connection("google.com"), connection("evil.com"), connection("", "1.2.3.4"), connection("", "142.250.1.1"), script,
             connection(path="/usr/bin/python3.14", args=("python3", "/tmp/y.py")), server(), windows(), server(None), windows("/srv/x")]
    for case in cases:
        if not hasattr(case, "process_env"):
            case.process_env = {}
    for asked in cases:
        rule = rules.answer(asked, sites, scope, "deny", "always")
        assert rules.covers(rule["operator"], asked)
        assert [rules.covers(rule["operator"], case) for case in cases] == [matches(rule, case) for case in cases]


def test_an_answer_for_one_windows_app_is_not_one_for_another(sites):
    for asked in (server(), windows()):
        for scope in ("app", "site"):
            rule = rules.answer(asked, sites, scope, "allow", "always")
            assert matches(rule, server()) and matches(rule, windows())  # one answer for both ways it connects
            for other in (f"{APPS}/putty-2/prefix", f"{APPS}/Putty/prefix", None):
                assert not matches(rule, server(other)) and not matches(rule, windows(other))
            copy = windows(path="/tmp/wineserver")  # it takes more than the name
            assert not matches(rule, copy)


def test_wine_without_an_environment_of_its_own(sites):
    rule = rules.answer(server(None), sites, "app", "allow", "always")
    assert matches(rule, windows(None))
    assert not matches(rule, server()) and not matches(rule, server(None, HOME="/home/other"))
    unread = server(None)
    unread.process_env = {}
    assert not matches(rule, unread)
    # Nothing known but the process: then only that one.
    unread.process_id = 77
    rule = rules.answer(unread, sites, "app", "allow", "always")
    assert matches(rule, unread) and not matches(rule, server())
    unread.process_id = 78
    assert not matches(rule, unread)


def test_a_windows_app_goes_by_its_name_in_wine_gui(sites, tmp_path, monkeypatch):
    monkeypatch.setattr(wording, "DATA", tmp_path)
    prefix = f"{tmp_path}/wine-gui/apps/putty/prefix"
    (tmp_path / "applications").mkdir()
    (tmp_path / "wine-gui/apps/putty").mkdir(parents=True)
    (tmp_path / "wine-gui/apps/putty/app.json").write_text('{"name": "PuTTY suite", "menu": false}')
    assert wording.asker(server(prefix)) == ("PuTTY suite", "wine")
    (tmp_path / "applications/wine-gui-putty.desktop").write_text("[Desktop Entry]\nName=PuTTY\nIcon=wine-gui-putty\n")
    for con in (server(prefix), windows(prefix)):
        assert wording.asker(con) == ("PuTTY", "wine-gui-putty")
        asked = ask(sites, con, "wineserver")
        assert asked.title == "PuTTY wants to connect to youtube.com"
        assert "for every program in" in asked.details and prefix in asked.details
        assert wording.scopes(con, "wineserver", sites)[-1][1] == "Everything PuTTY asks for"
    assert ask(sites, server(prefix), "wineserver").source == ""  # its command says nothing


@pytest.mark.parametrize("prefix, folder", [(None, "~/.wine"), ("/home/bi/games/old one", "~/games/old one"), ("/srv/wine", "/srv/wine"),
                                            ("/home/bi/.local/share/wine-gui/apps/../../../x/prefix", "~/.local/share/wine-gui/apps/../../../x/prefix")])
def test_any_other_windows_program_goes_by_its_folder(sites, tmp_path, monkeypatch, prefix, folder):
    monkeypatch.setattr(wording, "DATA", tmp_path)
    con = server(prefix)
    assert ask(sites, con, "wineserver").title == f"A Windows program in {folder} wants to connect to youtube.com"
    assert wording.scopes(con, "wineserver", sites)[-1][1] == f"Every Windows program in {folder}"


FETCH = "import shutil, sys, urllib.request\nshutil.copyfileobj(urllib.request.urlopen(sys.argv[1], timeout=30), sys.stdout.buffer)"


def test_a_yes_to_a_command_holds_for_its_next_address(sites):
    """Wine GUI fetches two files from the same site, each with a command of its own."""
    first, second = (connection("dl.winehq.org", path="/usr/bin/python3.14", args=("python3", "-c", FETCH, "https://dl.winehq.org/" + file)) for file in ("Release", "winehq.key"))
    value = parts(rules.answer(first, sites, "site", "allow", "always"))[("process.command", "regexp")]
    assert re.match(value, " ".join(first.process_args)) and re.match(value, " ".join(second.process_args))
    assert not re.match(value, "python3 -c import os") and not re.match(value, "python3 /tmp/x.py")


def tree(folder, *processes):
    for number, parent, user, command in processes:
        (folder / str(number)).mkdir()
        (folder / str(number) / "status").write_text(f"Name:\tx\nPPid:\t{parent}\nUid:\t{user}\t{user}\t{user}\t{user}\n")
        (folder / str(number) / "cmdline").write_bytes("\0".join(command).encode() + b"\0")


@pytest.mark.parametrize("user, name", [(0, "Wine GUI"), (1000, "A command of Python")])
def test_a_command_goes_by_the_program_that_runs_it(sites, tmp_path, monkeypatch, user, name):
    """But only one that the administrator started: any other could say it is whoever it likes."""
    tree(tmp_path, (100, 95, user, ["python3", "-c", FETCH, "x"]), (95, 92, user, ["timeout", "60", "python3", "-c", FETCH, "x"]),
         (92, 90, user, ["/bin/bash", "/usr/lib/wine-gui/wine-gui-setup", "wine"]), (90, 80, user, ["/bin/bash", "/usr/lib/wine-gui/wine-gui-setup", "wine"]), (80, 1, user, ["pkexec"]))
    monkeypatch.setattr(wording, "PROC", tmp_path)
    con = connection("dl.winehq.org", path="/usr/bin/python3.14", args=("python3", "-c", FETCH, "x"))
    con.user_id = user
    assert ask(sites, con, "python3.14").title.startswith(name + " wants")


def test_a_helper_does_not_pass_for_the_program_it_belongs_to(sites):
    # Two questions that looked the same, about two programs.
    assert wording.asker(connection(path="/opt/brave.com/brave/chrome_crashpad_handler"))[0] == "Brave's crash reporter"
    assert wording.asker(connection())[0] == "Brave"


def test_wine_gui_itself(sites):
    assert ask(sites, connection(path="/usr/bin/python3.14", args=("/usr/bin/python3", "/usr/bin/wine-gui")), "python3.14").title.startswith("Wine GUI wants")


def test_choices_on_offer(sites):
    assert [c[0] for c in wording.scopes(connection(), "Brave", sites)] == ["site", "owner", "app"]
    assert [c[0] for c in wording.scopes(connection("vnexpress.net"), "Brave", sites)] == ["site", "app"]
    assert wording.scopes(connection(), "Brave", sites)[1][1] == "Everything of Google"


# --- the three modes ----------------------------------------------------------------
def test_switching_modes(tmp_path):
    assert mode.current(tmp_path) == "strict"
    mode.switch("normal", tmp_path)
    assert mode.current(tmp_path) == "normal"
    rule = json.loads((tmp_path / "010-bi-mode-normal.json").read_text())
    assert rule["operator"]["list"][0] == {"type": "lists", "operand": "lists.domains", "data": "/run/bi-firewall/trusted", "sensitive": False, "list": []}
    assert rule["action"] == "allow" and not rule["precedence"]  # the user's blocks still win
    mode.switch("open", tmp_path)
    assert mode.current(tmp_path) == "open" and [p.name for p in tmp_path.glob("010-*")] == ["010-bi-mode-open.json"]
    assert json.loads((tmp_path / "010-bi-mode-open.json").read_text())["operator"]["operand"] == "true"
    mode.switch("strict", tmp_path)
    assert mode.current(tmp_path) == "strict" and not list(tmp_path.glob("*.json"))


@pytest.mark.parametrize("path, trusted", [
    ("/opt/brave.com/brave/brave", True), ("/opt/onlyoffice/desktopeditors/DesktopEditors", True), ("/usr/share/code/code", True), ("/usr/bin/claude", True),
    ("/usr/bin/soia", True), ("/usr/bin/syncthing", True), ("/usr/lib/git-core/git-remote-http", True), ("/usr/bin/shotwell", True), ("/usr/bin/nodeinfo", True),
    # Whatever the user, or something in the user's name, has put there.
    ("/home/bi/Downloads/tool", False), ("/tmp/x", False), ("/home/bi/.local/bin/usr/bin/brave", False), ("/dev/shm/opt/x", False),
    # These do what somebody else tells them.
    ("/usr/bin/python3.14", False), ("/usr/bin/bash", False), ("/usr/bin/node", False), ("/usr/bin/perl", False), ("/usr/bin/curl", False), ("/usr/bin/wget", False),
    ("/usr/bin/nc.openbsd", False), ("/usr/bin/openssl", False), ("/opt/wine-stable/bin/wineserver", False),
    ("/opt/wine-stable/lib/wine/x86_64-unix/wine-preloader", False)])
def test_the_normal_mode_is_for_programs_that_speak_for_themselves(tmp_path, path, trusted):
    mode.switch("normal", tmp_path)
    tests = json.loads((tmp_path / "010-bi-mode-normal.json").read_text())["operator"]["list"]

    def one(test):  # as the daemon does it, with our "!" for "not"
        data = test["data"].lower()
        return bool(re.search(data.removeprefix("!"), path.lower())) != data.startswith("!")
    assert all(one(test) for test in tests if test["operand"] == "process.path") == trusted


def test_a_mode_from_an_older_image_is_brought_up_to_date(tmp_path):
    # The vault keeps the file.
    old = tmp_path / "010-bi-mode-normal.json"
    old.write_text(json.dumps({"operator": {"type": "lists", "operand": "lists.domains", "data": "/run/bi-firewall/trusted"}}))
    mode.renew(tmp_path)
    assert json.loads(old.read_text())["operator"]["type"] == "list"
    before = old.stat().st_mtime_ns
    mode.renew(tmp_path)
    assert old.stat().st_mtime_ns == before
    mode.switch("strict", tmp_path)
    mode.renew(tmp_path)
    assert not list(tmp_path.iterdir())


def test_the_daemon_notices_the_switch(tmp_path, monkeypatch):
    # It reloads when a rule is written or removed, but not when one is moved into place.
    monkeypatch.setattr(Path, "rename", lambda *_: pytest.fail("the daemon does not see this"))
    monkeypatch.setattr("os.replace", lambda *_: pytest.fail("the daemon does not see this"))
    mode.switch("open", tmp_path)
    assert mode.current(tmp_path) == "open"


def test_unknown_modes_are_refused(tmp_path):
    with pytest.raises(ValueError):
        mode.switch("off", tmp_path)


def test_in_strict_mode_only_the_system_itself_goes_unasked():
    shipped = Path(__file__).resolve().parents[2] / "overlay/etc/opensnitchd/rules"
    assert sorted(p.stem.removeprefix("000-bi-") for p in shipped.glob("*.json")) == [
        "ai", "clock", "dns", "dns-check", "docker", "get", "lists", "loopback-v4", "loopback-v6", "network", "okx-check", "tailscale", "updates", "virtual-machines"]


# --- keeping the lists fresh ----------------------------------------------------------
def folder(path, built, trusted=5):
    (path / "trusted").mkdir(parents=True)
    (path / "trusted/domains.txt").write_text("".join(f"0.0.0.0 site{i}.com\n" for i in range(trusted)))
    (path / "sites.db").write_text(built)
    (path / "built").write_text(built)
    (path / "rules").write_text(str(data.RULES))
    return path


def test_newer_lists_that_were_sorted_by_older_rules_are_not_used(tmp_path):
    image, kept, link = folder(tmp_path / "image", "2026-12-01"), folder(tmp_path / "kept", "2026-12-20"), tmp_path / "run/firewall"
    (kept / "rules").unlink()
    update.select(image, kept, link)
    assert link.resolve() == image


def test_the_newest_lists_are_used(tmp_path):
    image, kept, link = folder(tmp_path / "image", "2026-12-01"), folder(tmp_path / "kept", "2026-12-20"), tmp_path / "run/firewall"
    update.select(image, kept, link)
    assert link.resolve() == kept
    # A newer image, with a vault that was not opened for a while.
    (image / "built").write_text("2027-01-15")
    update.select(image, kept, link)
    assert link.resolve() == image


def test_lists_fetched_on_the_day_of_the_image_count(tmp_path):
    image, kept, link = folder(tmp_path / "image", "2026-12-22"), folder(tmp_path / "kept/2026-12-22", "2026-12-22").parent, tmp_path / "run/firewall"
    update.select(image, kept, link)
    assert link.resolve() == kept / "2026-12-22"


def test_without_kept_lists_the_image_has_some(tmp_path):
    image, link = folder(tmp_path / "image", "2026-12-01"), tmp_path / "run/firewall"
    update.select(image, tmp_path / "missing", link)
    assert link.resolve() == image


class Lists:
    """Stands in for the internet and the packing."""

    def __init__(self, tmp_path, built="2026-12-28", trusted=5, fails=None):
        self.image, self.kept, self.link = folder(tmp_path / "image", "2026-12-01"), tmp_path / "kept", tmp_path / "run/firewall"
        self.kept.mkdir()
        self.built, self.trusted, self.fails, self.made = built, trusted, fails, 0

    def make(self, into):
        self.made += 1
        if self.fails:
            raise self.fails
        folder(into, self.built, self.trusted)

    def refresh(self, today="2026-12-28", keeps=True, force=False):
        return update.refresh(self.image, self.kept, self.link, make=self.make, today=today, keeps=keeps, force=force)


def test_lists_are_replaced_after_a_week(tmp_path):
    lists = Lists(tmp_path)
    assert lists.refresh(today="2026-12-05") == "fresh" and lists.made == 0
    assert lists.refresh() == "updated"
    assert (lists.link / "built").read_text() == "2026-12-28" and lists.link.resolve() == lists.kept / "2026-12-28"
    lists.built = "2027-01-10"
    assert lists.refresh(today="2027-01-10") == "updated"
    assert [p.name for p in lists.kept.iterdir()] == ["2027-01-10"]  # the old ones are gone


def test_a_session_that_forgets_does_not_download_every_time(tmp_path):
    lists = Lists(tmp_path)
    assert lists.refresh(keeps=False) == "not kept" and lists.made == 0
    assert lists.refresh(keeps=False, force=True) == "updated"  # unless the user asks


@pytest.mark.parametrize("trouble", [{"fails": data.BadData("short")}, {"fails": OSError("no connection")}, {"trusted": 1}, {"trusted": 50}])
def test_bad_lists_never_replace_good_ones(tmp_path, trouble):
    lists = Lists(tmp_path, **trouble)
    assert lists.refresh() == "failed"
    assert lists.link.resolve() == lists.image and not list(lists.kept.iterdir())


# --- fetching them over a bad line --------------------------------------------------------
def slow_server(whole, cuts, ranges=True):
    """Sends WHOLE, but hangs up after so many bytes, once for each of CUTS."""
    import http.server
    import threading

    class Handler(http.server.BaseHTTPRequestHandler):
        cuts_left, asked = list(cuts), []

        def do_GET(self):
            wanted = self.headers.get("Range")
            self.asked.append(wanted)
            start = int(wanted.split("=")[1].rstrip("-")) if wanted and ranges else 0
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(whole) - start))
            if start:
                self.send_header("Content-Range", f"bytes {start}-{len(whole) - 1}/{len(whole)}")
            self.end_headers()
            self.wfile.write(whole[start:start + self.cuts_left.pop(0)] if self.cuts_left else whole[start:])

        def log_message(self, *args):
            pass
    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}/list", Handler


def test_a_broken_download_goes_on_where_it_stopped():
    whole = bytes(range(256)) * 400
    url, server = slow_server(whole, [30_000, 50_000])
    assert update.fetch(url, pause=0) == whole
    assert server.asked == [None, "bytes=30000-", "bytes=80000-"]


def test_a_server_that_cannot_go_on_is_asked_for_all_of_it():
    whole = bytes(range(256)) * 400
    assert update.fetch(slow_server(whole, [30_000], ranges=False)[0], pause=0) == whole


def test_a_line_that_brings_nothing_is_given_up():
    url, server = slow_server(b"x" * 1000, [0] * 50)
    with pytest.raises(OSError):
        update.fetch(url, pause=0)
    assert len(server.asked) < 10
