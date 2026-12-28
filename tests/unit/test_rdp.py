"""Who may reach this computer's desktop from outside, and when."""
import io
import json
import subprocess
from pathlib import Path

import pytest

from bi_rdp import core

READY = Path(__file__).resolve().parents[2] / "overlay/usr/lib/bi-os/bi-rdp-ready"
LAN = ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fe80::/10", "fc00::/7"]


class Ufw:
    def __init__(self):
        self.rules = set()

    def run(self, *words):
        words = list(words)
        assert words.pop(0) == "ufw"
        if words[0] == "delete":
            self.rules.discard(" ".join(words[1:]))
        else:
            assert words[-2:] == ["comment", "bi-rdp"]
            self.rules.add(" ".join(words[:-2]))


def test_the_three_choices(tmp_path):
    ufw, file = Ufw(), tmp_path / "bi-rdp"
    tailnet = "allow in on tailscale0 to any port 3389 proto tcp"
    core.switch("lan", ufw.run, file)
    assert ufw.rules == {tailnet, *(f"allow from {net} to any port 3389 proto tcp" for net in LAN)}
    assert core.current(file) == "lan" and file.stat().st_mode & 0o777 == 0o644
    core.switch("tailscale", ufw.run, file)
    assert ufw.rules == {tailnet} and core.current(file) == "tailscale"
    core.switch("off", ufw.run, file)
    assert not ufw.rules and core.current(file) == "off"


def test_the_internet_is_never_let_in():
    for mode in core.MODES:
        for words in core.rules(mode):
            assert "from" in words or "on" in words, words  # never just "allow 3389"
    assert not {"0.0.0.0/0", "::/0", "any"} & {w for words in core.rules("lan") for w in words[:words.index("to")]}


@pytest.mark.parametrize("text", [None, "", "everyone", "lan; rm"])
def test_an_unreadable_choice_means_nobody(tmp_path, text):
    if text is not None:
        (tmp_path / "bi-rdp").write_text(text)
    assert core.current(tmp_path / "bi-rdp") == "off"
    with pytest.raises(ValueError):
        core.switch(text or "x", Ufw().run, tmp_path / "bi-rdp")


# --- the server only starts when there is something to sign in with ----------------------
def ready(tmp_path, mode="lan", blank=False, helper=True, firewall="yes"):
    (tmp_path / "mode").write_text(mode)
    (tmp_path / "ufw.conf").write_text(f"# comment\nENABLED={firewall}\nLOGLEVEL=low\n")
    (tmp_path / "chkpwd").write_text(f"#!/bin/sh\ncat > /dev/null; [ \"$2\" = nullok ] || exit 9\nexit {0 if blank else 7}\n")
    (tmp_path / "chkpwd").chmod(0o755 if helper else 0o644)
    script = READY.read_text().replace("/etc/ufw/bi-rdp", str(tmp_path / "mode")).replace("/usr/sbin/unix_chkpwd", str(tmp_path / "chkpwd")).replace("/etc/ufw/ufw.conf", str(tmp_path / "ufw.conf"))
    return subprocess.run(["sh", "-c", script], capture_output=True).returncode == 0


def test_with_a_password_it_starts(tmp_path):
    assert ready(tmp_path) and ready(tmp_path, "tailscale")


def test_an_account_without_a_password_stays_closed(tmp_path):
    # A session in memory has none: anybody in the same Wi-Fi could walk in.
    assert not ready(tmp_path, blank=True)


def test_without_the_firewall_it_stays_closed(tmp_path):
    # Nothing else keeps the internet out.
    assert not ready(tmp_path, firewall="no")


def test_switched_off_or_in_doubt_it_stays_closed(tmp_path):
    assert not ready(tmp_path, "off") and not ready(tmp_path, "") and not ready(tmp_path, helper=False)


# --- where to connect to --------------------------------------------------------------------
def test_the_addresses_to_type_on_the_other_computer():
    def link(name, *addresses, up=True):
        return {"ifname": name, "flags": ["UP", "LOWER_UP"] if up else [], "addr_info": [{"family": "inet6" if ":" in a else "inet", "local": a} for a in addresses]}
    told = core.addresses(json.dumps([link("lo", "127.0.0.1", "::1"), link("wlan0", "192.168.1.20", "fe80::1"), link("eth0", "10.0.0.9", up=False),
                                      link("docker0", "172.17.0.1"), link("virbr0", "192.168.122.1"), link("tailscale0", "100.101.102.103"), link("wwan0", "203.0.113.5")]))
    assert told == {"lan": ["192.168.1.20"], "tailscale": ["100.101.102.103"]}
    assert core.addresses("") == {"lan": [], "tailscale": []}


def test_a_kernel_without_ipv6_gets_the_rest(tmp_path):
    ufw = Ufw()
    core.switch("lan", ufw.run, tmp_path / "bi-rdp", ipv6=False)
    assert len(ufw.rules) == 4 and not any("::" in rule for rule in ufw.rules)


def test_when_the_firewall_refuses_the_choice_is_not_written_down(tmp_path):
    (tmp_path / "bi-rdp").write_text("off\n")

    def refuse(*words):
        raise subprocess.CalledProcessError(1, words)
    with pytest.raises(subprocess.CalledProcessError):
        core.switch("lan", refuse, tmp_path / "bi-rdp")
    assert core.current(tmp_path / "bi-rdp") == "off"


# --- the password of this account ----------------------------------------------------------
@pytest.mark.parametrize("has_one, typed, sets_it", [(False, "lotus root 9", True), (False, "short", False), (True, "lotus root 9", False)])
def test_a_password_is_only_set_where_there_is_none(monkeypatch, has_one, typed, sets_it):
    """Else a program could have its own put in place of the user's, behind a question that does not say so."""
    ran = []

    def run(command, **more):
        ran.append((command, more.get("input")))
        return subprocess.CompletedProcess(command, 0)
    monkeypatch.setattr(core.subprocess, "run", run)
    monkeypatch.setattr(core, "blank", lambda user: not has_one)
    monkeypatch.setattr(core.os, "geteuid", lambda: 0)
    monkeypatch.setattr(core.pwd, "getpwuid", lambda uid: type("P", (), {"pw_name": "bi"}))
    monkeypatch.setenv("PKEXEC_UID", "1000")
    monkeypatch.setattr(core.sys, "argv", ["bi-rdp-root", "password"])
    monkeypatch.setattr(core.sys, "stdin", io.StringIO(typed + "\n"))
    assert (core.main_root() == 0) == sets_it
    assert ran == ([(["chpasswd"], f"bi:{typed}\n")] if sets_it else [])


@pytest.mark.parametrize("line, is_blank", [("bi::20000:0:99999:7:::", True), ("bi:U6aMy0wojraho:20000:0:99999:7:::", True), ("bi:$y$j9T$abc$def:20000:0:99999:7:::", False),
                                           ("bi:!:20000:0:99999:7:::", True), ("bi:*:20000:0:99999:7:::", True), ("other::1::::::", False)])
def test_which_accounts_have_no_password(tmp_path, line, is_blank):
    (tmp_path / "shadow").write_text("root:*:1::::::\n" + line + "\n")
    assert core.blank("bi", tmp_path / "shadow") == is_blank


# --- what the window says --------------------------------------------------------------------
@pytest.mark.parametrize("status, expected", [("listening", "open"), ("running", "open"), ("waiting", "open"), ("login-disabled", "too many"), ("", "not running")])
def test_what_the_server_says_about_itself(status, expected):
    assert expected in core.STATES[core.state(status)]


# --- somebody leaves: the screen is locked ----------------------------------------------------
LOCK = Path(__file__).resolve().parents[2] / "overlay/usr/lib/bi-os/bi-rdp-lock"
LEFT = '{"type":"signal","member":"ClientDisconnected","payload":{"type":"sst","data":["rdp-1","Connection ended",24]}}\n'
KNOCKED = LEFT.replace("Connection ended", "Never signed in")
CAME = LEFT.replace("Disconnected", "Connected")
STATE = '{{"type":"signal","member":"ServerStateChanged","payload":{{"type":"sss","data":["{}","{}","{}"]}}}}\n'
# As recorded: when it starts, the server says "running" for a moment although nobody is there.
STARTED = STATE.format("starting", "running", "Listening on [::]:3389") + STATE.format("starting", "listening", "No desktop session until a client signs in")
SIGNED_IN = STATE.format("starting", "running", "Serving the desktop")
LET_GO = STATE.format("running", "listening", "No client connected: the desktop session is let go until one signs in")


def lock(tmp_path, signals, status, connected, words=()):
    """Runs the watcher with a bus that says this, and returns what it did."""
    (tmp_path / "said").write_text(signals)
    (tmp_path / "busctl").write_text(f"""#!/bin/sh
case "$*" in
    *monitor*) cat {tmp_path}/said ;;
    *Status*) echo 's "{status}"' ;;
    *ActiveConnections*) echo 'u {connected}' ;;
    *ScreenSaver*Lock*) echo locked >> {tmp_path}/done ;;
    *) echo "unexpected: $*" >&2; exit 1 ;;
esac
""")
    (tmp_path / "systemctl").write_text(f"""#!/bin/sh
echo "$*" >> {tmp_path}/done
""")
    for tool in "busctl", "systemctl":
        (tmp_path / tool).chmod(0o755)
    (tmp_path / "done").write_text("")
    done = subprocess.run(["sh", str(LOCK), *words], env={"PATH": f"{tmp_path}:/usr/bin:/bin", "RUNTIME_DIRECTORY": str(tmp_path)}, capture_output=True, text=True, timeout=20)
    assert not done.stderr, done.stderr
    return (tmp_path / "done").read_text().splitlines()


FRESH = ["--user reset-failed app-io.lamco.rdp-server.service", "--user --no-block restart app-io.lamco.rdp-server.service"]


def test_when_the_guest_leaves_the_screen_is_locked(tmp_path):
    # Nothing else yet: a phone that went to another app or another network is back within seconds.
    assert lock(tmp_path, STARTED + CAME + SIGNED_IN + LEFT, "running", 0) == ["locked"]


def test_also_when_the_phone_knocks_again_at_once(tmp_path):
    assert lock(tmp_path, STARTED + CAME + SIGNED_IN + LEFT + CAME, "running", 1) == ["locked"]


def test_every_time_when_the_guest_comes_back(tmp_path):
    # The server only says "running" when it takes the desktop, not when the next one signs in.
    assert lock(tmp_path, STARTED + CAME + SIGNED_IN + LEFT + CAME + LEFT, "running", 0) == ["locked", "locked"]


def test_a_minute_later_the_server_begins_anew(tmp_path):
    # It has let go of the desktop. When it stops, the screen gets its own size back.
    assert lock(tmp_path, STARTED + CAME + SIGNED_IN + LEFT + LET_GO, "running", 0) == ["locked", *FRESH]


def test_a_stranger_who_did_not_sign_in_locks_nothing(tmp_path):
    assert lock(tmp_path, STARTED + CAME + KNOCKED, "listening", 0) == []
    # Nor in the minute after a guest, when somebody works at this computer again
    assert lock(tmp_path, STARTED + CAME + SIGNED_IN + LEFT + CAME + KNOCKED, "running", 0) == ["locked"]


def test_nor_with_a_server_that_does_not_tell_strangers_apart(tmp_path):
    assert lock(tmp_path, STARTED + CAME + LEFT, "listening", 0) == []


@pytest.mark.parametrize("signals, left, locks", [
    (STARTED + CAME + SIGNED_IN, 1, ["locked"]),         # switched off, or crashed, with somebody signed in
    (STARTED + CAME + SIGNED_IN + LEFT, 0, ["locked"]),  # they may have come back
    (STARTED + CAME + SIGNED_IN + LEFT + LET_GO, 0, []),
    (STARTED + CAME, 1, []),
    (STARTED, 0, []),                                    # started again by the user, who goes on working
])
def test_when_the_server_goes_away_under_the_guest(tmp_path, signals, left, locks):
    lock(tmp_path, signals, "running" if SIGNED_IN in signals else "listening", left)
    assert lock(tmp_path, "", "", 0, ["stopped"]) == locks


# --- starting it again ------------------------------------------------------------------------
HELPER = ["pkexec", core.ROOT_HELPER]


@pytest.mark.parametrize("answer, was, asked, restarts", [
    (("lan", False), False, [], True),                                                      # start again
    (("tailscale", False), False, [["tailscale"]], True),
    (("lan", True), False, [["startup", "on"]], False),                                     # whoever is connected stays
    (("lan", False), True, [["startup", "off"]], False),
    (("tailscale", True), False, [["tailscale"], ["startup", "on"]], True),
    (("off", True), False, [["off"]], False),                                               # that takes the other back too
    (("lan", None), None, [], True),                                                        # in memory there is no such choice
])
def test_only_what_was_changed_asks_for_the_password(monkeypatch, tmp_path, answer, was, asked, restarts):
    ran, shown = [], []
    monkeypatch.setattr(core.subprocess, "run", lambda command, **_: ran.append(command) or subprocess.CompletedProcess(command, 0))
    monkeypatch.setattr(core, "current", lambda: "lan")
    monkeypatch.setattr(core, "here", lambda: {"lan": [], "tailscale": []})
    monkeypatch.setattr(core, "has_password", lambda: True)
    monkeypatch.setattr(core, "now", lambda: "stopped")
    monkeypatch.setattr(core, "in_memory", lambda: was is None)
    monkeypatch.setattr(core, "disk_is_encrypted", lambda: True)
    monkeypatch.setattr(core, "LOGIN", tmp_path / "login")
    if was:
        (tmp_path / "login").touch()
    monkeypatch.setitem(core.sys.modules, "bi_rdp.window", type("W", (), {"choose": staticmethod(lambda *given: shown.append(given) or answer)}))
    monkeypatch.setattr(core.sys, "argv", ["bi-rdp"])
    assert core.main() == 0
    assert shown[0][-2:] == (was, was is not None)
    assert [command[2:] for command in ran if command[:2] == HELPER] == asked
    assert (["systemctl", "--user", "restart", core.SERVICE] in ran) == restarts


def test_closing_the_window_changes_nothing(monkeypatch):
    for name, value in {"has_password": False, "current": "lan", "here": {}, "now": "stopped"}.items():
        monkeypatch.setattr(core, name, lambda value=value: value)
    monkeypatch.setattr(core.subprocess, "run", None)
    monkeypatch.setitem(core.sys.modules, "bi_rdp.window", type("W", (), {"choose": staticmethod(lambda *given: None)}))
    monkeypatch.setattr(core.sys, "argv", ["bi-rdp"])
    assert core.main() == 0


# --- within reach right after the computer has started -------------------------------------
class Files:
    def __init__(self, folder):
        self.login, self.lock = folder / "sddm.conf.d/bi-rdp-startup.conf", folder / "xdg/kscreenlockerrc"

    def there(self):
        return self.login.exists(), self.lock.exists()


@pytest.fixture
def files(tmp_path):
    return Files(tmp_path)


def test_it_signs_in_by_itself_and_locks_at_once(files):
    core.startup(True, "bi", files.login, files.lock)
    assert files.login.read_text().splitlines()[-3:] == ["[Autologin]", "User=bi", "Session=plasma.desktop"]
    # The mark keeps the settings in the user's home from having a say in this.
    assert files.lock.read_text().splitlines()[-2:] == ["[Daemon]", "LockOnStart[$i]=true"]
    assert files.login.stat().st_mode & 0o777 == files.lock.stat().st_mode & 0o777 == 0o644
    core.startup(True, "other", files.login, files.lock)
    assert "User=other" in files.login.read_text()
    core.startup(False, "bi", files.login, files.lock)
    assert files.there() == (False, False)
    core.startup(False, "bi", files.login, files.lock)


def test_it_never_signs_in_without_the_lock(files, monkeypatch):
    done = []
    write, unlink = core.Path.write_text, core.Path.unlink
    monkeypatch.setattr(core.Path, "write_text", lambda self, text: (done.append(("write", self.name)), write(self, text))[1])
    monkeypatch.setattr(core.Path, "unlink", lambda self, **more: (done.append(("remove", self.name)), unlink(self, **more))[1])
    core.startup(True, "bi", files.login, files.lock)
    core.startup(False, "bi", files.login, files.lock)
    assert done == [("write", "kscreenlockerrc"), ("write", "bi-rdp-startup.conf"), ("remove", "bi-rdp-startup.conf"), ("remove", "kscreenlockerrc")]


def test_lock_settings_that_are_not_ours_are_left_alone(files):
    files.lock.parent.mkdir(parents=True)
    files.lock.write_text("[Daemon]\nTimeout=3\n")
    with pytest.raises(OSError):
        core.startup(True, "bi", files.login, files.lock)
    assert files.lock.read_text() == "[Daemon]\nTimeout=3\n" and not files.login.exists()
    core.startup(False, "bi", files.login, files.lock)
    assert files.lock.exists()


@pytest.fixture
def root(monkeypatch, tmp_path, files):
    """bi-rdp-root, called by the user bi."""
    monkeypatch.setattr(core, "LOGIN", files.login)
    monkeypatch.setattr(core, "LOCK", files.lock)
    monkeypatch.setattr(core, "MODE", tmp_path / "mode")
    (tmp_path / "mode").write_text("lan\n")
    monkeypatch.setattr(core, "blank", lambda user: False)
    monkeypatch.setattr(core, "in_memory", lambda: False)
    monkeypatch.setattr(core.os, "geteuid", lambda: 0)
    monkeypatch.setattr(core.pwd, "getpwuid", lambda uid: type("P", (), {"pw_name": {1000: "bi", 0: "root"}[uid]}))
    monkeypatch.setattr(core.subprocess, "run", lambda command, **more: subprocess.CompletedProcess(command, 0))
    monkeypatch.setenv("PKEXEC_UID", "1000")

    def call(*words):
        monkeypatch.setattr(core.sys, "argv", ["bi-rdp-root", *words])
        return core.main_root()
    return call


def test_the_user_switches_it_on_and_off(root, files):
    assert root("startup", "on") == 0 and "User=bi" in files.login.read_text()
    assert root("startup", "off") == 0 and files.there() == (False, False)


@pytest.mark.parametrize("why", ["no password", "in memory", "nobody may connect", "root", "nonsense"])
def test_where_it_would_be_unsafe_or_useless_it_stays_off(root, files, monkeypatch, tmp_path, why):
    word = "on"
    if why == "no password":  # the lock would open for anybody
        monkeypatch.setattr(core, "blank", lambda user: True)
    elif why == "in memory":  # it signs in by itself anyway, and has its own rules
        monkeypatch.setattr(core, "in_memory", lambda: True)
    elif why == "nobody may connect":
        (tmp_path / "mode").write_text("off\n")
    elif why == "root":
        monkeypatch.setenv("PKEXEC_UID", "0")
    else:
        word = "yes"
    assert root("startup", word) != 0 and files.there() == (False, False)


def test_without_remote_desktop_the_computer_waits_at_the_sign_in_again(root, files, monkeypatch):
    monkeypatch.setattr(core, "switch", lambda mode, *rest, **more: None)
    root("startup", "on")
    assert root("tailscale") == 0 and files.there() == (True, True)
    assert root("off") == 0 and files.there() == (False, False)


@pytest.mark.parametrize("listed, encrypted", [("part\ncrypt\nlvm\n", True), ("crypt\npart\ndisk\n", True), ("part\ndisk\n", False), ("", False)])
def test_an_encrypted_disk_is_recognised(listed, encrypted):
    assert core.encrypted(listed) == encrypted
