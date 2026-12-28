"""The AI machine: what it is made of, how it is made, and what a click does."""
import hashlib
import http.client
import http.server
import io
import json
import re
import stat
import threading
import xml.etree.ElementTree as xml
from pathlib import Path
from urllib.parse import urlparse

import pytest

from bi_ai import app, machine, root
from bi_get.root import Failed, NoConnection

TOP = Path(__file__).resolve().parents[2]


# --- what it is made of ---------------------------------------------------------------
@pytest.mark.parametrize("memory, threads, wanted", [
    (15_900, 12, (7936, 6)),    # half of an ordinary computer
    (64_000, 32, (8192, 8)),    # never more than an AI has use for
    (7_700, 2, (3840, 2)),
])
def test_it_takes_half_the_computer_at_most(memory, threads, wanted):
    assert machine.size(memory, threads) == wanted


def described(**more):
    return xml.fromstring(machine.domain(Path("/x/disk.qcow2"), "0b2f7d0c-7d0a-4a86-9d5e-9f0f6d8d1c11", 7936, 6, **more))


def test_the_machine_is_shut_in():
    it = described()
    assert it.get("type") == "kvm" and it.find("name").text == machine.NAME
    assert (it.find("memory").text, it.find("vcpu").text) == ("7936", "6")
    assert [net.find("source").get("network") for net in it.iter("interface")] == [machine.NETWORK]
    # No machines within the machine: that part of KVM has let guests out before.
    assert {f.get("name"): f.get("policy") for f in it.iter("feature")} == {"vmx": "disable", "svm": "disable"}
    # Its screen is only for Virtual Machine Manager: no port that other programs could open.
    assert [g.find("listen").get("type") for g in it.iter("graphics")] == ["none"]
    # Nothing of this computer is handed in: no folder, no USB, no sound, no clipboard.
    assert not [part.tag for part in it.find("devices") if part.tag in ("filesystem", "hostdev", "redirdev", "sound", "channel", "shmem")]


def test_the_first_start_reads_its_instructions_and_later_ones_do_not():
    assert [d.find("source").get("file") for d in described().iter("disk")] == ["/x/disk.qcow2"]
    own, seed = described(seed=Path("/x/seed.iso")).iter("disk")
    assert own.find("source").get("file") == "/x/disk.qcow2" and seed.find("source").get("file") == "/x/seed.iso"
    # Ubuntu's small image has no driver for a CD drive, and would never see its instructions.
    assert seed.find("target").get("bus") == "virtio" and seed.find("readonly") is not None


def test_the_instructions_hold_keys_and_no_password():
    text = machine.instructions("ssh-ed25519 AAAAuser", "-----HOST-----\nsecret\n", "ssh-ed25519 AAAAhost")
    head, _, body = text.partition("\n")
    told = json.loads(body)
    assert head == "#cloud-config"
    [user] = told["users"]
    assert user["name"] == machine.USER != "root" and user["lock_passwd"] and user["ssh_authorized_keys"] == ["ssh-ed25519 AAAAuser"]
    assert told["ssh_keys"] == {"ed25519_private": "-----HOST-----\nsecret\n", "ed25519_public": "ssh-ed25519 AAAAhost"}
    assert told["ssh_pwauth"] is False and "password" not in text.replace("lock_passwd", "")


def test_every_place_agrees_on_the_address():
    network = xml.fromstring(machine.network())
    assert network.find("bridge").get("name") == machine.BRIDGE and network.find("ip").get("address") == machine.HOST
    [lease] = network.iter("host")
    [card] = described().iter("interface")
    assert lease.get("ip") == machine.GUEST and lease.get("mac") == card.find("mac").get("address")
    config = (TOP / "overlay/etc/ssh/ssh_config.d/bi-ai.conf").read_text()
    assert f"Host {machine.NAME}\n" in config and f"HostName {machine.GUEST}\n" in config and f"User {machine.USER}\n" in config
    assert f"IdentityFile {machine.FOLDER}/access/key\n" in config and f"UserKnownHostsFile {machine.FOLDER}/access/known_hosts\n" in config
    rule = json.loads((TOP / "overlay/etc/opensnitchd/rules/000-bi-ai.json").read_text())["operator"]
    assert {part["operand"]: part["data"] for part in rule["list"]} == {"dest.ip": machine.GUEST, "dest.port": "22"}
    build = (TOP / "build/ai-rules.sh").read_text()
    assert f"-i {machine.BRIDGE} -d {machine.HOST} -p udp --dport 53" in build and f"{machine.GUEST} {machine.NAME}" in build
    assert f"{machine.GUEST} {machine.NAME}" in (TOP / "src/after_install.sh").read_text()
    wall = (TOP / "overlay/usr/share/bi-os/ai-wall.nft").read_text()
    assert set(re.findall(r'name "([^"]+)"', wall)) == {machine.BRIDGE} and f"ip daddr {machine.HOST} meta" in wall


# --- making it ------------------------------------------------------------------------
IMAGE = b"an image of ubuntu" * 1000
SUMS = f"{hashlib.sha256(IMAGE).hexdigest()} *{root.IMAGE}\n{'0' * 64} *something-else.img\n"


class World:
    """A computer with libvirt, and the internet around it."""

    def __init__(self, tmp_path, served=IMAGE, fail=()):
        self.folder, self.served, self.fail = tmp_path / "bi-ai", served, dict(fail)
        self.commands, self.said, self.handed, self.fetched, self.states = [], [], [], [], []
        self.offline = False
        self.system = root.System(folder=self.folder, run=self._run, read=self._read, fetch=self._fetch, say=lambda *step: self.said.append(step),
                                  app=lambda say: self.commands.append("KVM") or say(100, "Installing"), own=self.handed.append,
                                  pause=lambda seconds: None, memory=15_900, threads=12, setup="echo the setup")

    def _run(self, *command, input=None, lines=None):
        line = " ".join(str(part) for part in command)
        self.commands.append(line)
        if command[0] == "ssh-keygen":
            file = Path(command[-1])
            file.write_text("PRIVATE\n")
            file.with_name(file.name + ".pub").write_text("ssh-ed25519 AAAA bi-os\n")
        if command[0] == "xorriso":
            Path(command[command.index("-o") + 1]).write_text("a disc with the host's key")
        if input is not None:
            self.input = input
        for step in ("part:0:10", "dlstatus:1:50.0:Fetching", "pmstatus:libc6:100.0:Installed", "part:10:100", "dlstatus:1:50.0:Fetching", "dlstatus:1:20.0:Again",
                     "pmstatus:claude-code:100.0:Installed", "anything else"):
            if lines:
                lines(step)
        for text, status in self.fail.items():
            if text in line:
                return status
        return 0

    def _read(self, *command):
        self.commands.append(" ".join(command))
        return (self.states.pop(0) if self.states else "shut off") + "\n"

    def _fetch(self, url, target, said):
        if self.offline:
            raise NoConnection("no network")
        self.fetched.append(url)
        said(0.5)
        target.write_bytes(self.served if url.endswith(".img") else SUMS.encode())

    def ran(self, text):
        return [n for n, line in enumerate(self.commands) if text in line]


def test_it_is_made_in_a_safe_order(tmp_path):
    world = World(tmp_path)
    world.states = ["running", "shut off"]
    root.make(world.system)
    order = ["KVM", "gpgv", "qemu-img resize", "net-define", " define ", "virsh -c qemu:///system start", "sudo bash -s", "shutdown", "domstate", "snapshot-create-as"]
    found = [world.ran(text)[0] for text in order]
    assert found == sorted(found), list(zip(order, found))
    assert "clean" in world.commands[world.ran("snapshot-create-as")[0]]
    assert world.input == "echo the setup"
    # A clean state is one of a machine that was shut down properly.
    assert world.ran("domstate")[-1] < world.ran("snapshot-create-as")[0] and not world.ran("destroy ai-machine")[1:]
    steps = [percent for percent, _ in world.said]
    assert steps == sorted(steps) and steps[-1] == 100
    # Two rounds of downloading and installing inside: the first is the small one, and the second
    # had to begin again after the line was cut. The bar does not go back for that.
    assert [percent for percent, text in world.said if "tools" in text] == [54, 56, 70, 70, 95]


def test_what_lies_there_afterwards(tmp_path):
    world = World(tmp_path)
    root.make(world.system)
    # Neither the download nor the disc with the machine's own key is of use any more.
    assert sorted(p.name for p in world.folder.iterdir()) == ["access", "disk.qcow2", "ready"]
    assert sorted(p.name for p in (world.folder / "access").iterdir()) == ["key", "key.pub", "known_hosts"]
    assert stat.S_IMODE((world.folder / "access").stat().st_mode) == 0o700 and world.folder / "access" in world.handed
    # The first connection is to the right machine already, not to whoever answers first.
    assert (world.folder / "access/known_hosts").read_text().split() == [f"{machine.NAME},{machine.GUEST}", "ssh-ed25519", "AAAA"]


def test_a_machine_from_the_vault_only_needs_kvm(tmp_path):
    world = World(tmp_path)
    root.make(world.system)
    world.commands.clear()
    root.make(world.system)
    assert world.commands == ["KVM", "virsh -c qemu:///system domstate ai-machine"] and world.said[-1][0] == 100


def test_what_was_removed_by_other_means_is_made_again(tmp_path):
    world = World(tmp_path)
    root.make(world.system)
    world.fail = {"domstate": 1}
    root.make(world.system)
    assert len(world.ran("net-define")) == 2


def test_a_list_that_ubuntu_did_not_sign_stops_it(tmp_path):
    world = World(tmp_path, fail={"gpgv": 1})
    with pytest.raises(Failed, match="signed"):
        root.make(world.system)
    assert not [url for url in world.fetched if url.endswith(".img")] and not world.ran(" define ")


def test_an_image_that_was_changed_stops_it(tmp_path):
    world = World(tmp_path, served=IMAGE + b"!")
    with pytest.raises(Failed, match="checksum"):
        root.make(world.system)
    assert not world.ran("net-define") and not list(world.folder.glob("*.img*"))


@pytest.mark.parametrize("trouble", ["sudo bash -s", "start ai-machine", "snapshot-create-as"])
def test_half_a_machine_is_cleared_away_but_the_download_is_not_repeated(tmp_path, trouble):
    world = World(tmp_path, fail={trouble: 1})
    with pytest.raises(Failed):
        root.make(world.system)
    assert world.ran("undefine ai-machine")[-1] > world.ran(trouble)[0] and world.ran("net-undefine")
    assert [p.name for p in world.folder.iterdir()] == [root.IMAGE]
    world.fail, world.fetched = {}, []
    root.make(world.system)
    assert not [url for url in world.fetched if url.endswith(".img")]


def test_without_a_connection_nothing_is_begun(tmp_path):
    world = World(tmp_path)
    world.offline = True
    with pytest.raises(NoConnection):
        root.make(world.system)
    assert not world.ran("net-define")


def test_the_outbound_firewall_lets_the_image_come():
    rule = json.loads((TOP / "overlay/etc/opensnitchd/rules/000-bi-get.json").read_text())["operator"]["list"]
    allowed = {part["operand"]: part["data"] for part in rule}
    assert allowed["user.id"] == "0" and re.search(allowed["dest.host"], urlparse(root.IMAGES).hostname)
    assert not re.search(allowed["dest.host"], "cloud-images.ubuntu.com.evil.example")


def test_a_machine_that_never_answers_is_given_up(tmp_path):
    world = World(tmp_path, fail={"BatchMode=yes ai-machine true": 255})
    with pytest.raises(Failed, match="answer"):
        root.make(world.system)


def test_removing_leaves_nothing(tmp_path):
    world = World(tmp_path)
    root.make(world.system)
    root.remove(world.system)
    assert not world.folder.exists()
    assert world.ran("undefine ai-machine --snapshots-metadata") and world.ran("net-undefine bi-ai")


# --- a download over a bad line ---------------------------------------------------------
@pytest.fixture
def site():
    class Site(http.server.BaseHTTPRequestHandler):
        asked = []

        def do_GET(self):
            start = int(re.sub(r"\D", "", self.headers.get("Range") or "0"))
            self.asked.append(start)
            if start >= len(IMAGE):
                return self.send_error(416)
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(IMAGE) - start))
            self.end_headers()
            self.wfile.write(IMAGE[start:start + 5000] if len(self.asked) == 1 else IMAGE[start:])

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/x.img", Site.asked
    server.shutdown()


def test_a_download_goes_on_where_it_was_cut_off(tmp_path, site):
    url, asked = site
    said = []
    with pytest.raises(NoConnection):
        root.fetch(url, tmp_path / "x.img", said.append)
    assert not (tmp_path / "x.img").exists()
    root.fetch(url, tmp_path / "x.img", said.append)
    assert (tmp_path / "x.img").read_bytes() == IMAGE and asked == [0, 5000]
    assert said == sorted(said) and said[-1] == 1 and not (tmp_path / "x.img.part").exists()


def test_a_leftover_that_does_not_fit_is_fetched_anew(tmp_path, site):
    url, asked = site
    asked.append(None)  # from here on the line is good
    (tmp_path / "x.img.part").write_bytes(b"x" * (len(IMAGE) + 7))
    root.fetch(url, tmp_path / "x.img", lambda done: None)
    assert (tmp_path / "x.img").read_bytes() == IMAGE


# --- a click ----------------------------------------------------------------------------
class Desk:
    """The person at the computer, and the machine as libvirt shows it."""

    def __init__(self, made=False, on=False, answers=(), result=0, kvm=True, free=100, memory=15_900, live=False, why=""):
        self.made, self.on, self.answers, self.result = made, on, list(answers), result
        self.asked, self.told, self.did = [], [], []
        self.ready = made
        self.desk = app.Desk(virsh=self._virsh, ask=self._ask, tell=self.told.append, root=self._root, window=lambda: self.did.append("window"),
                             files=lambda: self.did.append("files"), pause=lambda seconds: None,
                             ready=lambda: self.ready, kvm=kvm, free=free, memory=memory, threads=12, live=live, why=lambda: why)

    def _virsh(self, *words):
        self.did.append(" ".join(words))
        if words[0] == "domstate":
            return (0, "running\n" if self.on else "shut off\n") if self.made else (1, "")
        if words[0] == "net-list":
            return 0, "default\n"
        if words[0] in ("start", "snapshot-revert"):
            self.on = True
        if words[0] == "shutdown":
            self.on = False
        return 0, ""

    def _ask(self, question, yes, no):
        self.asked.append(question)
        return self.answers.pop(0)

    def _root(self, word):
        self.did.append(f"root {word}")
        self.made = self.ready = self.made or word == "make" and self.result == 0
        return self.result

    def did_not(self, *words):
        return not [d for d in self.did for w in words if d.startswith(w)]


def test_the_first_click_asks_makes_and_opens():
    world = Desk(answers=[True])
    world.desk.open()
    assert world.did[-2:] == ["root make", "window"]
    assert "home network" in world.asked[0] and "MB" in world.asked[0] and "memory, and is gone" not in world.asked[0]
    assert "about 750 MB" in world.asked[0]


def test_the_download_is_larger_while_kvm_is_missing():
    world = Desk(answers=[False])
    world.desk.virsh = lambda *words: (127, "")
    world.desk.open()
    assert "about 850 MB" in world.asked[0]


def test_nothing_happens_without_a_yes():
    world = Desk(answers=[False])
    world.desk.open()
    assert world.did_not("root", "window") and not world.told


def test_later_clicks_only_open_it():
    world = Desk(made=True)
    world.desk.open()
    assert world.did[-1] == "window" and not world.asked and world.did_not("root")


@pytest.mark.parametrize("missing, word", [({"kvm": False}, "BIOS"), ({"memory": 3_900}, "memory"), ({"free": 3}, "GB")])
def test_a_computer_that_cannot_carry_it_is_told_why(missing, word):
    world = Desk(**missing)
    world.desk.open()
    assert word in world.told[0] and not world.asked and world.did_not("root")


def test_in_memory_it_is_said_that_nothing_stays():
    world = Desk(answers=[False], live=True)
    world.desk.open()
    assert "is gone when you shut down" in world.asked[0]


def test_a_machine_that_the_vault_has_kept_is_not_made_again():
    """In a new session everything is there but KVM."""
    world = Desk(answers=[True], live=True)
    world.ready = True
    world.desk.open()
    assert "has kept your AI machine" in world.asked[0] and "not been made" not in world.asked[0]
    assert world.did[-2:] == ["root make", "window"]


@pytest.mark.parametrize("result, word", [(3, "connection"), (1, "log"), (4, "already")])
def test_when_it_was_not_made_the_reason_is_told(result, word):
    world = Desk(answers=[True], result=result)
    world.desk.open()
    assert word in world.told[0] and world.did_not("window")


def test_a_click_while_it_is_being_made_does_not_open_half_a_machine():
    world = Desk(made=True, answers=[True], result=4)
    world.ready = False
    world.desk.open()
    assert "already" in world.told[0] and world.did_not("window")


def test_a_closed_password_question_is_no_error():
    world = Desk(answers=[True], result=126)
    world.desk.open()
    assert not world.told and world.did_not("window")


def test_starting_brings_its_network_up_first():
    world = Desk(made=True)
    assert world.desk.start()
    assert [d for d in world.did if "start" in d] == ["net-start bi-ai", "start ai-machine"]
    world.did.clear()
    assert world.desk.start()
    assert world.did == ["domstate ai-machine"]


def test_when_it_does_not_start_the_reason_is_told():
    world = Desk(made=True)
    answers = world.desk.virsh
    world.desk.virsh = lambda *words: (1, "error: Cannot allocate memory") if words[0] == "start" else answers(*words)
    assert not world.desk.start() and "Cannot allocate memory" in world.told[0]
    world.desk.open_files()
    assert world.did_not("files")


def test_going_back_to_the_clean_state():
    world = Desk(made=True, on=True, answers=[False, True])
    world.desk.reset()
    assert world.did_not("snapshot-revert")
    world.desk.reset()
    assert "snapshot-revert ai-machine clean --running --force" in world.did and world.did[-1] == "window"


def test_keeping_the_present_state_as_the_clean_one():
    """Only from a machine that is off: a picture of a running one would need as much room as its memory."""
    world = Desk(made=True, on=True, answers=[True])
    world.desk.keep()
    steps = [d for d in world.did if d.startswith(("shutdown", "snapshot"))]
    assert steps[0] == "shutdown ai-machine" and steps[1].startswith("snapshot-create-as ai-machine")
    # The old clean state goes only when the new one is there.
    assert [s.split()[0] for s in steps[1:]] == ["snapshot-create-as", "snapshot-delete", "snapshot-create-as", "snapshot-delete"]


def test_switching_it_off_and_removing_it():
    world = Desk(made=True, on=True, answers=[False, True])
    world.desk.stop()
    assert not world.on
    world.desk.remove()
    assert world.did_not("root")
    world.desk.remove()
    assert world.did[-1] == "root remove" and "everything in it" in world.asked[-1]


@pytest.mark.parametrize("word", ["open_files", "reset", "keep", "stop", "remove"])
def test_there_is_nothing_to_do_before_it_is_made(word):
    world = Desk()
    getattr(world.desk, word)()
    assert "not been made" in world.told[0] and not world.did and not world.asked


# --- when something goes wrong that nobody thought of ---------------------------------
@pytest.fixture
def as_root(tmp_path, monkeypatch):
    """main() with its files in a folder of the test."""
    monkeypatch.setattr(root, "LOG", tmp_path / "bi-ai.log")
    monkeypatch.setattr(root, "LOCK", tmp_path / "lock")
    monkeypatch.setattr(root, "_setup", lambda: "")
    monkeypatch.setattr(root.sys, "argv", ["bi-ai-root", "make"])
    return tmp_path / "bi-ai.log"


def test_the_log_is_there_from_the_first_moment(as_root, monkeypatch):
    seen = []
    monkeypatch.setattr(root, "make", lambda system: seen.append(as_root.read_text()))
    assert root.main() == 0
    assert "make" in seen[0]


@pytest.mark.parametrize("place", ["make", "_setup"])
def test_what_nobody_expected_is_in_the_log_too(as_root, monkeypatch, place):
    def trip(*_):
        raise TypeError("a surprise")
    monkeypatch.setattr(root, place, trip)
    assert root.main() == 1
    text = as_root.read_text()
    assert "Traceback" in text and text.strip().splitlines()[-1] == "TypeError: a surprise"


def test_the_reason_is_told_at_once():
    world = Desk(answers=[True], result=1, why="TypeError: a surprise")
    world.desk.open()
    assert "TypeError: a surprise" in world.told[0] and "bi-ai.log" in world.told[0]


@pytest.mark.parametrize("trouble", [http.client.IncompleteRead(b"", 5), http.client.BadStatusLine("x")])
def test_a_line_that_breaks_is_no_crash(tmp_path, monkeypatch, trouble):
    class Answer(io.BytesIO):
        status, headers = 200, {"Content-Length": "9"}

        def read(self, *_):
            raise trouble
    monkeypatch.setattr(root.urllib.request, "urlopen", lambda *_, **__: Answer())
    with pytest.raises(root.NoConnection):
        root.fetch("https://x.example/a", tmp_path / "a", lambda done: None)


def test_a_server_that_does_not_say_how_much(tmp_path, monkeypatch):
    answer = io.BytesIO(b"content")
    answer.status, answer.headers = 200, {}
    monkeypatch.setattr(root.urllib.request, "urlopen", lambda *_, **__: answer)
    root.fetch("https://x.example/a", tmp_path / "a", lambda done: None)
    assert (tmp_path / "a").read_bytes() == b"content"


# --- the window ---------------------------------------------------------------------------
class Line:
    """ssh, to a machine that lets nobody in until it has started."""

    def __init__(self, monkeypatch, refusals=(), session=0):
        self.refusals, self.session, self.ran, self.told = list(refusals), session, [], []
        monkeypatch.setattr(app.subprocess, "run", self._run)
        self.clock = 0
        monkeypatch.setattr(app.time, "sleep", self._wait)
        monkeypatch.setattr(app.time, "monotonic", lambda: self.clock)
        monkeypatch.setattr("builtins.input", lambda text="": self.told.append(text))

    def _wait(self, seconds):
        self.clock += seconds

    def _run(self, words, **_):
        self.ran.append(words[-1])
        self.clock += 5  # as long as a machine that does not answer takes
        if words[-1] == "ai-session":
            return app.subprocess.CompletedProcess(words, self.session)
        why = self.refusals.pop(0) if self.refusals else ""
        return app.subprocess.CompletedProcess(words, 255 if why else 0, "", why)


BOOTING = '"System is booting up. Unprivileged users are not permitted to log in yet."\nConnection closed by 10.213.77.2 port 22'


def test_the_window_waits_until_the_machine_lets_people_in(monkeypatch):
    line = Line(monkeypatch, refusals=[BOOTING] * 3)
    assert app._shell(Desk(made=True, on=True).desk) == 0
    assert line.ran == ["true"] * 4 + ["ai-session"] and not line.told


def test_the_window_stays_open_when_the_session_fails(monkeypatch):
    line = Line(monkeypatch, session=255)
    assert app._shell(Desk(made=True, on=True).desk) == 1
    assert "Press Enter" in line.told[0]


@pytest.mark.parametrize("why, tries", [("ai@10.213.77.2: Permission denied (publickey).", 1), ("Host key verification failed.", 1), (BOOTING, 15)])
def test_the_window_says_why_nobody_is_let_in(monkeypatch, why, tries):
    line = Line(monkeypatch, refusals=[why] * 200)
    assert app._shell(Desk(made=True, on=True).desk) == 1
    assert why.splitlines()[-1] in line.told[0] and len(line.ran) == tries


def test_the_window_is_never_black(monkeypatch, capsys):
    Line(monkeypatch, refusals=["ssh: connect to host 10.213.77.2 port 22: No route to host"] * 200)
    app._shell(Desk(made=True, on=True).desk)
    said = capsys.readouterr().out
    assert said.startswith("Waiting for the AI machine") and "No route to host" in said
