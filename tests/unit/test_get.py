"""Apps that are only an icon until the user clicks it."""
import hashlib
import json
import time
from pathlib import Path

import pytest

from bi_get import app as desktop
from bi_get import root
from bi_get.catalog import CatalogError, load

ROOT = Path(__file__).resolve().parents[2]
SHIPPED = ROOT / "overlay/usr/share/bi-os/apps.toml"
ONE = """
[[app]]
id = "tool"
name = "Tool"
entry = "bi-tool"
about = "Does things."
megabytes = 12
installed = "/usr/bin/tool"
run = ["tool", "--start"]
packages = ["tool", "tool-extra"]
source = "deb [signed-by=/usr/share/keyrings/bi-tool.gpg] https://apt.example/ stable main"
"""


def catalog(tmp_path, text=ONE):
    (tmp_path / "apps.toml").write_text(text)
    return load(tmp_path / "apps.toml")


# --- the list ------------------------------------------------------------------
def test_the_shipped_list():
    apps = load(SHIPPED)
    assert list(apps) == ["syncthing", "claude", "chrome", "vscode", "docker", "kvm", "tailscale", "fluxdown"]
    assert set(apps["docker"].packages) == {"docker-ce", "docker-ce-cli", "containerd.io", "docker-buildx-plugin", "docker-compose-plugin"}
    assert {"virt-manager", "libvirt-daemon-system", "qemu-system-x86"} <= set(apps["kvm"].packages)


def test_every_app_has_its_menu_entry():
    for app in load(SHIPPED).values():
        entry = (ROOT / f"overlay/usr/share/applications/{app.entry}.desktop").read_text()
        assert f"Exec=bi-get {app.id}\n" in entry


def test_every_outside_source_is_signed_by_a_pinned_key():
    pinned = {line.split("\t")[0] for line in (ROOT / "build/repos/keys.tsv").read_text().splitlines()}
    for app in load(SHIPPED).values():
        if app.source:
            key = app.source.split("signed-by=/usr/share/keyrings/bi-")[1].split(".gpg]")[0]
            assert key in pinned and " https://" in app.source


@pytest.mark.parametrize("change", [
    ('id = "tool"', 'id = "../tool"'),
    ('packages = ["tool", "tool-extra"]', 'packages = ["-oDebug=1"]'),
    ("signed-by=", "trusted=yes signed-by="),
    ("https://apt", "http://apt"),
])
def test_a_careless_entry_is_refused(tmp_path, change):
    with pytest.raises(CatalogError):
        catalog(tmp_path, ONE.replace(*change))


# --- installing, as root -------------------------------------------------------
class Machine:
    """Stands in for apt, dpkg and the rest."""

    def __init__(self, tmp_path, text=ONE, online=True, fails=(), live=True, kept=False):
        self.dir, self.online, self.fails = tmp_path, online, fails
        self.done, self.said = [], []
        self.store = tmp_path / "store"
        self.system = root.System(etc=tmp_path / "etc", store=self.store, run=self.run, get=self.get,
                                  say=lambda percent, text: self.said.append((percent, text)),
                                  live=live, is_mount=lambda path: kept and path == self.store)
        (tmp_path / "etc/apt/sources.list.d").mkdir(parents=True)
        self.apps, self.web = catalog(tmp_path, text), {}
        self.now = {}

    def run(self, *command, status=None):
        command = [str(c) for c in command]
        self.done.append(command)
        if any(word in " ".join(command) for word in self.fails):
            return 1
        if status:
            for step in root.progress("dlstatus:1:0:x"), root.progress("dlstatus:1:100:x"), *([] if "--download-only" in command else [root.progress("pmstatus:x:50:x")]):
                status(*step)
        if command[:2] == ["apt-get", "update"]:
            return 0 if self.online else 100
        if command[0] == "apt-get" and "install" in command:
            folder = Path(next(c for c in command if c.startswith("Dir::Cache::archives=")).split("=")[1])
            if not self.online and "--no-download" not in command:
                return 100
            if self.online and "--no-download" not in command:
                (folder / "tool_2_amd64.deb").write_text("new")
        return 0

    def get(self, url, limit):
        if not self.online or url not in self.web:
            raise root.NoConnection(url)
        return self.web[url]

    def install(self, name="tool", user="bi"):
        return root.install(self.apps[name], user, self.system)

    def ran(self, *words):
        return [c for c in self.done if all(any(w in part for part in c) for w in words)]


def test_only_the_maker_is_asked_when_ubuntu_is_not_needed(tmp_path):
    m = Machine(tmp_path)
    m.install()
    assert (tmp_path / "etc/apt/sources.list.d/bi-tool.list").read_text().strip() == m.apps["tool"].source
    update, = m.ran("update")
    assert f"Dir::Etc::sourcelist={tmp_path}/etc/apt/sources.list.d/bi-tool.list" in update and "Dir::Etc::sourceparts=-" in update
    download, install = m.ran("install")
    assert "--download-only" in download and "--download-only" not in install
    assert install[-2:] == ["tool", "tool-extra"] and "--no-install-recommends" in install


def test_ubuntus_lists_are_fetched_for_apps_that_need_more_libraries(tmp_path):
    m = Machine(tmp_path, ONE + "ubuntu = true\n")
    m.install()
    update, = m.ran("update")
    assert not [c for c in update if "Dir::Etc" in c]


def test_nothing_is_changed_when_there_is_no_connection(tmp_path):
    m = Machine(tmp_path, online=False)
    with pytest.raises(root.NoConnection):
        m.install()
    assert not (tmp_path / "etc/apt/sources.list.d/bi-tool.list").exists()


@pytest.mark.parametrize("name", ["tool", "flux"])
def test_the_bar_never_goes_back(tmp_path, name):
    # apt "downloads" a file from GitHub a second time, out of the folder it is already in.
    m = Machine(tmp_path, ONE + GITHUB)
    github(m)
    m.install(name)
    steps = [percent for percent, _ in m.said]
    assert steps == sorted(steps) and steps[-1] == 100 and 70 in steps


def test_installers_are_not_left_filling_the_memory(tmp_path):
    m = Machine(tmp_path)
    m.install()
    assert not list(m.store.rglob("*.deb"))


def test_the_vault_keeps_the_installer_for_next_time(tmp_path):
    m = Machine(tmp_path, kept=True)
    m.install()
    assert [p.name for p in m.store.rglob("*.deb")] == ["tool_2_amd64.deb"]
    # A new session: nothing installed, and this time no connection.
    m.online, m.done = False, []
    m.install()
    install, = m.ran("--no-download")
    assert install[-1].endswith("tool_2_amd64.deb")


def test_older_installers_are_dropped(tmp_path):
    m = Machine(tmp_path, kept=True)
    (m.store / "tool").mkdir(parents=True)
    (m.store / "tool/tool_1_amd64.deb").write_text("old")
    m.install()
    assert [p.name for p in m.store.rglob("*.deb")] == ["tool_2_amd64.deb"]


def test_an_installer_that_breaks_is_reported(tmp_path):
    m = Machine(tmp_path, fails=["--force-confold tool"])
    with pytest.raises(root.Failed):
        m.install()


def test_groups_and_sockets_belong_to_the_user_who_asked(tmp_path):
    socket = tmp_path / "tool.sock"
    socket.touch()
    m = Machine(tmp_path, ONE + f'groups = ["tool"]\nsockets = ["{socket}"]\nafter = [["systemctl", "disable", "tool.service"]]\n')
    m.install(user="lan")
    assert ["usermod", "-aG", "tool", "lan"] in m.done
    assert ["chown", "lan", str(socket)] in m.done
    order = [c[0] for c in m.done]
    assert order.index("apt-get") < order.index("systemctl")


def test_folders_that_cannot_live_on_the_live_system(tmp_path):
    # Docker cannot stack its layers on top of the live system's own layers.
    folder = tmp_path / "var/lib/tool"
    text = ONE + f'ram_folders = ["{folder}"]\n'
    m = Machine(tmp_path, text)
    m.install()
    order = [c[0] for c in m.done]
    assert folder.is_dir() and m.done.index(m.ran("tmpfs")[0]) < m.done.index(m.ran("install")[-1])
    m = Machine(tmp_path / "disk", text, live=False) if (tmp_path / "disk").mkdir() is None else None
    m.install()
    assert "mount" not in [c[0] for c in m.done]


GITHUB = """
[[app]]
id = "flux"
name = "Flux"
entry = "flux"
about = "Downloads."
megabytes = 40
installed = "/usr/bin/flux"
run = ["flux"]
packages = ["flux"]
github = "maker/flux"
asset = "linux-x64.deb"
extension = "meleenglfggcmcajknpeeeiobnpfmahc"
"""


def github(m, data=b"deb", digest=None, url="https://github.com/maker/flux/releases/download/v1/Flux-1-linux-x64.deb"):
    digest = digest or "sha256:" + hashlib.sha256(data).hexdigest()
    m.web["https://api.github.com/repos/maker/flux/releases/latest"] = json.dumps({"tag_name": "v1", "assets": [
        {"name": "Flux-1-uos-x64.deb", "browser_download_url": "https://github.com/x", "digest": digest, "size": 3},
        {"name": "Flux-1-linux-x64.deb", "browser_download_url": url, "digest": digest, "size": len(data)}]}).encode()
    m.web[url] = data


def test_a_file_from_github_must_match_its_checksum(tmp_path):
    m = Machine(tmp_path, GITHUB)
    github(m)
    m.install("flux")
    download, install = m.ran("install", "flux_v1_amd64.deb")
    assert "--download-only" in download and "--download-only" not in install
    m = Machine(tmp_path / "b", GITHUB) if (tmp_path / "b").mkdir() is None else None
    github(m, digest="sha256:" + "0" * 64)
    with pytest.raises(root.Failed, match="checksum"):
        m.install("flux")
    assert not m.ran("install", ".deb")


@pytest.mark.parametrize("url", ["http://github.com/maker/flux/releases/download/v1/Flux-1-linux-x64.deb",
                                 "https://github.com/someone/else/releases/download/v1/Flux-1-linux-x64.deb"])
def test_a_file_from_elsewhere_is_refused(tmp_path, url):
    m = Machine(tmp_path, GITHUB)
    github(m, url=url)
    with pytest.raises(root.Failed):
        m.install("flux")


def test_the_browser_extension_comes_with_the_app(tmp_path):
    m = Machine(tmp_path, GITHUB)
    github(m)
    m.install("flux")
    for browser in ("brave", "opt/chrome"):
        policy = json.loads((tmp_path / f"etc/{browser}/policies/managed/bi-flux.json").read_text())
        # Installed for the user, who may still switch it off or remove it.
        assert policy == {"ExtensionSettings": {"meleenglfggcmcajknpeeeiobnpfmahc": {
            "installation_mode": "normal_installed", "update_url": "https://clients2.google.com/service/update2/crx"}}}


def test_apts_progress_becomes_one_bar():
    seen = [root.progress(line) for line in (
        "dlstatus:1:0.0:Retrieving file 1 of 2", "dlstatus:2:100.0:Retrieving file 2 of 2",
        "pmstatus:tool:50.0:Unpacking tool (amd64)", "pmstatus:tool:100.0:Installed tool", "media-change: x", "junk")]
    assert seen == [(0, "Downloading"), (70, "Downloading"), (85, "Installing"), (100, "Installing"), None, None]


# --- the icon, as the user -----------------------------------------------------
class Person:
    def __init__(self, tmp_path, there=False, yes=True, result=0, live=True, kept=False, ready=False):
        self.there, self.yes, self.result = there, yes, result
        self.asked, self.told, self.started, self.installs = [], [], [], 0
        self.app = catalog(tmp_path)["tool"]
        self.get = desktop.Getter(there=lambda app: self.there, ask=self._ask, tell=self.told.append,
                                  install=self._install, start=self.started.append, live=live, kept=kept, ready=lambda app: ready)

    def _ask(self, text):
        self.asked.append(text)
        return self.yes

    def _install(self, app):
        self.installs += 1
        self.there = self.result == 0
        return self.result


def test_the_first_click_asks_installs_and_opens(tmp_path):
    p = Person(tmp_path)
    p.get.open(p.app)
    assert "12 MB" in p.asked[0] and "gone when you shut down" in p.asked[0]
    assert p.installs == 1 and p.started == [p.app]


def test_nothing_happens_without_a_yes(tmp_path):
    p = Person(tmp_path, yes=False)
    p.get.open(p.app)
    assert p.installs == 0 and not p.started


def test_later_clicks_just_open_it(tmp_path):
    p = Person(tmp_path, there=True)
    p.get.open(p.app)
    assert not p.asked and p.installs == 0 and p.started == [p.app]


def test_what_happens_at_shutdown_is_said_truly(tmp_path):
    p = Person(tmp_path, kept=True)
    p.get.open(p.app)
    assert "without downloading" in p.asked[0]
    p = Person(tmp_path, live=False)
    p.get.open(p.app)
    assert "shut down" not in p.asked[0]


@pytest.mark.parametrize("result, words", [(3, "connection"), (1, "not installed")])
def test_trouble_is_explained(tmp_path, result, words):
    p = Person(tmp_path, result=result)
    p.get.open(p.app)
    assert words in p.told[0] and not p.started


def test_a_password_question_that_was_closed_needs_no_explanation(tmp_path):
    p = Person(tmp_path, result=126)
    p.get.open(p.app)
    assert not p.told and not p.started


def test_an_installer_that_the_vault_has_is_not_called_a_download(tmp_path):
    p = Person(tmp_path, kept=True, ready=True)
    p.get.open(p.app)
    assert "The vault has kept its installer" in p.asked[0] and "Download about" not in p.asked[0] and p.asked[0].endswith("Install it now?")


@pytest.mark.parametrize("status, words", [(0, ["password", "window", "installing", "window gone"]), (126, ["password"])])
def test_the_progress_does_not_cover_the_question_for_the_password(tmp_path, monkeypatch, status, words):
    log = tmp_path / "log"
    work = f"echo '0\tLooking'; sleep .5; echo installing >> {log}; echo '90\tInstalling'" if status == 0 else "true"
    for name, script in (("bi-dialog", f"echo window >> {log}; cat > /dev/null; echo 'window gone' >> {log}"), ("pkexec", f"sleep .5; echo password >> {log}; {work}; exit {status}")):
        (tmp_path / name).write_text(f"#!/bin/bash\n{script}\n")
        (tmp_path / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    monkeypatch.setattr(desktop, "DIALOG", str(tmp_path / "bi-dialog"))
    assert desktop._install(catalog(tmp_path)["tool"]) == status
    end = time.monotonic() + 3
    while log.read_text().splitlines() != words and time.monotonic() < end:
        time.sleep(.05)
    assert log.read_text().splitlines() == words
