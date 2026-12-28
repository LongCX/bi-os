"""Install one app of the list. Runs as root, through pkexec.

Exit status: 0 installed, 1 failed (details in the log), 2 wrong use, 3 no connection.
"""
import hashlib
import json
import os
import pwd
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from .catalog import App, load

CATALOG = Path("/usr/share/bi-os/apps.toml")
LOG = Path("/var/log/bi-get.log")
STORE = Path("/var/lib/bi-apps")
LARGEST = 500 * 1024**2


class NoConnection(Exception):
    pass


class Failed(Exception):
    pass


@dataclass
class System:
    etc: Path
    store: Path                          # where downloads go; the vault can keep it
    run: Callable[..., int]              # run(*command, status=None) -> exit status
    get: Callable[[str, int], bytes]     # get(url, limit); raises NoConnection
    say: Callable[[int, str], None]
    live: bool
    is_mount: Callable[[Path], bool]


def progress(line: str) -> tuple[int, str] | None:
    """Turn apt's status lines into one bar: 70% for downloading, 30% for installing."""
    parts = line.split(":")
    try:
        if parts[0] == "dlstatus":
            return round(float(parts[2]) * 0.7), "Downloading"
        if parts[0] == "pmstatus":
            return round(70 + float(parts[2]) * 0.3), "Installing"
    except (IndexError, ValueError):
        pass
    return None


def install(app: App, user: str, system: System) -> None:
    furthest, say = 0, system.say

    def forward(percent: int, text: str) -> None:
        # apt counts from the start again for every step, and "downloads" our own file once more.
        nonlocal furthest
        furthest = max(furthest, percent)
        say(furthest, text)
    system = replace(system, say=forward)
    folder = system.store / app.id
    (folder / "partial").mkdir(parents=True, exist_ok=True)
    kept = sorted(folder.glob("*.deb"))
    system.say(0, "Looking for the newest version")
    try:
        wanted = _fetch(app, system, folder)
        options = []
    except NoConnection:
        if not kept:
            raise
        wanted, options = kept, ["--no-download"]  # yesterday's version is better than none

    if system.live:
        for path in map(Path, app.ram_folders):
            if not system.is_mount(path):
                path.mkdir(parents=True, exist_ok=True)
                system.run("mount", "-t", "tmpfs", "-o", "mode=711", "tmpfs", path)
    if _apt_install(system, folder, *options, *wanted) != 0:
        raise Failed(f"apt could not install {app.name}")

    if app.extension:
        _add_extension(app, system)
    for command in app.after:
        system.run(*command)
    for group in app.groups:
        system.run("usermod", "-aG", group, user)
    for socket in app.sockets:
        if os.path.exists(socket):
            system.run("chown", user, socket)
    _tidy(system, folder)
    system.say(100, "Done")


def _fetch(app: App, system: System, folder: Path) -> list:
    """Download what is needed. Returns what to tell apt to install."""
    source = system.etc / f"apt/sources.list.d/bi-{app.id}.list"
    if app.source:
        source.write_text(app.source + "\n")
    only = [] if app.ubuntu else ["-o", f"Dir::Etc::sourcelist={source}", "-o", "Dir::Etc::sourceparts=-",
                                  "-o", "APT::Get::List-Cleanup=0"]
    try:
        wanted = [_from_github(app, system, folder)] if app.github else list(app.packages)
        # By default apt calls it a success when it could not reach anything.
        if (app.source or app.ubuntu) and system.run("apt-get", "update", "-o", "APT::Update::Error-Mode=any", *only) != 0:
            raise NoConnection("apt-get update")
        if _apt_install(system, folder, "--download-only", *wanted) != 0:
            raise NoConnection("apt-get install --download-only")
    except NoConnection:
        source.unlink(missing_ok=True)
        raise
    return wanted


def _apt_install(system: System, folder: Path, *what) -> int:
    return system.run("apt-get", "install", "--yes", "--no-install-recommends", "-o", f"Dir::Cache::archives={folder}",
                      "-o", "DPkg::Lock::Timeout=60",
                      # The vault may already hold settings of a package that this session does not know yet.
                      "-o", "Dpkg::Options::=--force-confdef", "-o", "Dpkg::Options::=--force-confold", *what, status=system.say)


def _from_github(app: App, system: System, folder: Path) -> Path:
    answer = system.get(f"https://api.github.com/repos/{app.github}/releases/latest", 10 * 1024**2)
    try:
        release = json.loads(answer)
        asset = next(a for a in release["assets"] if a["name"].endswith(app.asset))
        version, url, digest, size = release["tag_name"], asset["browser_download_url"], asset["digest"], int(asset["size"])
    except (ValueError, KeyError, TypeError, StopIteration) as error:
        raise Failed(f"{app.name} has no file for this computer on GitHub") from error
    if not re.fullmatch(r"v?\d[\w.~-]*", version) or not url.startswith(f"https://github.com/{app.github}/releases/download/"):
        raise Failed("GitHub pointed to an unexpected place")
    target = folder / f"{app.packages[0]}_{version}_amd64.deb"
    if size > LARGEST:
        raise Failed("the download is far larger than it should be")
    data = target.read_bytes() if target.exists() else system.get(url, size + 1)
    if f"sha256:{hashlib.sha256(data).hexdigest()}" != digest:
        target.unlink(missing_ok=True)
        raise Failed("the download does not match its checksum")
    target.write_bytes(data)
    return target


def _add_extension(app: App, system: System) -> None:
    policy = {"ExtensionSettings": {app.extension: {
        "installation_mode": "normal_installed", "update_url": "https://clients2.google.com/service/update2/crx"}}}
    for browser in ("brave", "opt/chrome"):
        file = system.etc / browser / f"policies/managed/bi-{app.id}.json"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(policy, indent=2) + "\n")


def _tidy(system: System, folder: Path) -> None:
    """Keep the newest installers if the vault keeps this folder, and nothing otherwise."""
    if not system.is_mount(system.store):
        shutil.rmtree(folder)
        return
    newest: dict[str, Path] = {}
    for deb in sorted(folder.glob("*.deb"), key=lambda p: p.stat().st_mtime):
        if older := newest.get(name := deb.name.split("_")[0]):
            older.unlink()
        newest[name] = deb


# --- the real world ------------------------------------------------------------
def _run(*command, status=None) -> int:
    environment = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root", "LC_ALL": "C.UTF-8", "DEBIAN_FRONTEND": "noninteractive",
                   **{k: v for k, v in os.environ.items() if k == "https_proxy"}}
    with open(LOG, "a") as log:
        print("$", *command, file=log, flush=True)
        if status is None:
            return subprocess.run([str(c) for c in command], stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=environment).returncode
        ours, theirs = os.pipe()
        command = [command[0], "-o", f"APT::Status-Fd={theirs}", *command[1:]]
        process = subprocess.Popen([str(c) for c in command], stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=environment,
                                   pass_fds=[theirs])
        os.close(theirs)
        with open(ours, errors="replace") as lines:
            for line in lines:
                if step := progress(line):
                    status(*step)
        return process.wait()


def _get(url: str, limit: int) -> bytes:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "bi-os"}), timeout=30) as answer:
            return answer.read(limit)
    except (urllib.error.URLError, OSError) as error:
        raise NoConnection(str(error)) from error


def _say(percent: int, text: str) -> None:
    print(percent, text, sep="\t", flush=True)


def main() -> int:
    apps = load(CATALOG)
    if len(sys.argv) != 2 or sys.argv[1] not in apps:
        print(f"usage: bi-get-root {'|'.join(apps)}", file=sys.stderr)
        return 2
    user = pwd.getpwuid(int(os.environ.get("PKEXEC_UID") or os.environ.get("SUDO_UID") or 0)).pw_name
    live = "boot=casper" in Path("/proc/cmdline").read_text().split()
    try:
        install(apps[sys.argv[1]], user, System(Path("/etc"), STORE, _run, _get, _say, live, os.path.ismount))
    except NoConnection as error:
        print(error, file=sys.stderr)
        return 3
    except Failed as error:
        with open(LOG, "a") as log:
            print(error, file=log)
        print(error, file=sys.stderr)
        return 1
    return 0
