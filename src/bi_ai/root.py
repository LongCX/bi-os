"""Make the AI machine, or remove it. Runs as root, through pkexec.

Exit status: 0 done, 1 failed (details in the log), 2 wrong use, 3 no connection, 4 it is being made already.
"""
import base64
import fcntl
import hashlib
import http.client
import os
import pwd
import shutil
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from bi_get import root as get
from bi_get.catalog import load
from bi_get.root import Failed, NoConnection, progress

from . import machine

IMAGES = "https://cloud-images.ubuntu.com/minimal/releases/resolute/release/"
IMAGE = "ubuntu-26.04-minimal-cloudimg-amd64.img"
SIGNED_BY = "/usr/share/keyrings/ubuntu-cloudimage-keyring.gpg"
CLAUDE = "/usr/share/keyrings/bi-claude.gpg"
LOG, LOCK = Path("/var/log/bi-ai.log"), Path("/run/bi-ai.lock")
LARGEST = 2 * 1024**3
VIRSH = ("virsh", "-c", "qemu:///system")
INSIDE = ("ssh", "-o", "ConnectTimeout=5", "-o", "BatchMode=yes", machine.NAME)


@dataclass
class System:
    folder: Path
    run: Callable[..., int]                                  # run(*command, input=None, lines=None) -> exit status
    read: Callable[..., str]                                 # read(*command) -> what it printed
    fetch: Callable[[str, Path, Callable[[float], None]], None]
    say: Callable[[int, str], None]
    app: Callable[[Callable[[int, str], None]], None]        # puts KVM in, unless it is there
    own: Callable[[Path], None]                              # hands a folder to the user
    pause: Callable[[float], None]
    memory: int
    threads: int
    setup: str                                               # what the machine does to become one for an AI


def make(system: System) -> None:
    furthest, say = 0, system.say

    def forward(percent: int, text: str) -> None:
        nonlocal furthest  # apt counts from the start again when it has to try again
        furthest = max(furthest, percent)
        say(furthest, text)
    system = replace(system, say=forward)

    def part(start: int, end: int):
        return lambda percent, text: system.say(start + round((end - start) * percent / 100), text)
    system.app(part(0, 15))
    if (system.folder / machine.READY).exists() and system.run(*VIRSH, "domstate", machine.NAME) == 0:
        return system.say(100, "Done")  # the vault has kept it, and only KVM was missing
    system.folder.mkdir(mode=0o711, parents=True, exist_ok=True)
    image = _image(system, part(15, 45))
    _clear(system)
    try:
        _build(system, image, part)
    except (Failed, NoConnection):
        _clear(system)
        raise
    image.unlink()
    (system.folder / machine.READY).touch()
    system.say(100, "Done")


def _build(system: System, image: Path, part) -> None:
    disk, seed, identity = system.folder / "disk.qcow2", system.folder / "seed.iso", str(uuid.uuid4())
    memory, threads = machine.size(system.memory, system.threads)

    def do(why: str, *command, **more) -> None:
        if system.run(*command, **more) != 0:
            raise Failed(why)

    def describe(name: str, text: str, command: str) -> None:
        file = system.folder / name
        file.write_text(text)
        do(f"libvirt refused its {command}", *VIRSH, command, file)
        file.unlink()

    system.say(46, "Building the machine")
    disk.touch(mode=0o600)
    shutil.copyfile(image, disk)
    do("no disk for it", "qemu-img", "resize", "-q", disk, f"{machine.DISK}G")
    _keys(system, seed, do)
    describe("network.xml", machine.network(), "net-define")
    do("no network for it", *VIRSH, "net-autostart", machine.NETWORK)
    do("no network for it", *VIRSH, "net-start", machine.NETWORK)
    describe("machine.xml", machine.domain(disk, identity, memory, threads, seed), "define")
    do("it did not start", *VIRSH, "start", machine.NAME)

    system.say(48, "Starting it for the first time")
    for _ in range(120):
        if system.run(*INSIDE, "true") == 0:
            break
        system.pause(5)
    else:
        raise Failed("it does not answer")

    inside, first, last = part(52, 95), 0, 100

    def follow(line: str) -> None:
        nonlocal first, last
        if line.startswith("part:"):  # setup.sh: which stretch of the way its next step is
            first, last = map(int, line.split(":")[1:])
        elif step := progress(line):
            inside(first + (last - first) * step[0] / 100, f"{step[1]} Claude Code and tools")
    do("it could not be set up", *INSIDE, "sudo", "bash", "-s", input=system.setup, lines=follow)

    system.say(96, "Saving the clean state")
    do("it cannot be shut down", *VIRSH, "shutdown", machine.NAME)
    for _ in range(60):
        if system.read(*VIRSH, "domstate", machine.NAME).strip() == "shut off":
            break
        system.pause(2)
    else:
        raise Failed("it does not shut down")
    describe("machine.xml", machine.domain(disk, identity, memory, threads), "define")
    seed.unlink()
    do("no clean state", *VIRSH, "snapshot-create-as", machine.NAME, machine.CLEAN, "As bi-os made it")


def _keys(system: System, seed: Path, do) -> None:
    """Who may come in, and how the machine proves that it is the right one: both are settled before it starts."""
    access, disc = system.folder / "access", system.folder / "disc"
    for folder in (access, disc):
        folder.mkdir(mode=0o700)
    do("no key for it", "ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "bi-os", "-f", access / "key")
    do("no key for it", "ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", machine.NAME, "-f", disc / "host")
    public = (disc / "host.pub").read_text().strip()
    (access / "known_hosts").write_text(f"{machine.NAME},{machine.GUEST} {' '.join(public.split()[:2])}\n")
    (disc / "user-data").write_text(machine.instructions((access / "key.pub").read_text().strip(), (disc / "host").read_text(), public))
    (disc / "meta-data").write_text(f"instance-id: {machine.NAME}\n")
    do("no instructions for it", "xorriso", "-as", "mkisofs", "-quiet", "-V", "CIDATA", "-J", "-r", "-o", seed, disc / "user-data", disc / "meta-data")
    shutil.rmtree(disc)
    system.own(access)


def _image(system: System, say: Callable[[int, str], None]) -> Path:
    """Ubuntu's own image for virtual machines, as Ubuntu signed it."""
    sums, signature, image = (system.folder / name for name in ("SHA256SUMS", "SHA256SUMS.gpg", IMAGE))
    for file in (sums, signature):
        system.fetch(IMAGES + file.name, file, lambda done: None)
    signed = system.run("gpgv", "--keyring", SIGNED_BY, signature, sums) == 0
    wanted = next((line.split()[0] for line in sums.read_text().splitlines() if line.endswith(f"*{IMAGE}")), None)
    for file in (sums, signature):
        file.unlink()
    if not signed or not wanted:
        raise Failed("the list of Ubuntu's images is not signed by Ubuntu")
    if not image.exists() or _digest(image) != wanted:
        system.fetch(IMAGES + IMAGE, image, lambda done: say(round(done * 100), "Downloading Ubuntu"))
        if _digest(image) != wanted:
            image.unlink()
            raise Failed("the image does not match its checksum")
    return image


def _digest(file: Path) -> str:
    with open(file, "rb") as content:
        return hashlib.file_digest(content, "sha256").hexdigest()


def _clear(system: System) -> None:
    """Take away what there is of the machine; only a download is kept for the next attempt."""
    system.run(*VIRSH, "destroy", machine.NAME)
    system.run(*VIRSH, "undefine", machine.NAME, "--snapshots-metadata", "--managed-save")
    system.run(*VIRSH, "net-destroy", machine.NETWORK)
    system.run(*VIRSH, "net-undefine", machine.NETWORK)
    for child in system.folder.iterdir() if system.folder.exists() else ():
        if not child.name.startswith(IMAGE):
            shutil.rmtree(child) if child.is_dir() else child.unlink()


def remove(system: System) -> None:
    _clear(system)
    shutil.rmtree(system.folder, ignore_errors=True)


# --- the real world ------------------------------------------------------------
def fetch(url: str, target: Path, said: Callable[[float], None]) -> None:
    """Download to a file, and go on where an earlier attempt was cut off."""
    part = target.with_name(target.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    asked = urllib.request.Request(url, headers={"User-Agent": "bi-os", **({"Range": f"bytes={have}-"} if have else {})})
    try:
        with urllib.request.urlopen(asked, timeout=60) as answer:
            have = have if answer.status == 206 else 0
            whole = have + int(answer.headers.get("Content-Length") or 0)  # it need not say
            if whole > LARGEST:
                raise Failed("the download is far larger than it should be")
            with open(part, "ab" if have else "wb") as file:
                while block := answer.read(256 * 1024):
                    have += file.write(block)
                    said(min(1, have / whole) if whole else 0)
    except urllib.error.HTTPError as error:
        if error.code == 416:  # the leftover is not a part of this file
            part.unlink()
            return fetch(url, target, said)
        raise NoConnection(str(error)) from error
    except (urllib.error.URLError, http.client.HTTPException, OSError) as error:
        raise NoConnection(str(error)) from error
    if have < whole:
        raise NoConnection("the connection was cut off")
    part.rename(target)


def _setup() -> str:
    key = base64.b64encode(Path(CLAUDE).read_bytes()).decode()
    return f"CLAUDE_KEY={key}\n" + Path(__file__).with_name("setup.sh").read_text()


def _run(*command, input=None, lines=None) -> int:
    with open(LOG, "a") as log:
        print("$", *command, file=log, flush=True)
        environment = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root", "LC_ALL": "C.UTF-8"}
        try:
            process = subprocess.Popen([str(c) for c in command], stdin=subprocess.DEVNULL if input is None else subprocess.PIPE,
                                       stdout=subprocess.PIPE if lines else log, stderr=log, env=environment, text=True)
        except FileNotFoundError:  # removing a machine that the vault has kept, in a session without KVM
            return 127
        if input is not None:
            process.stdin.write(input)
            process.stdin.close()
        for line in process.stdout or ():
            lines(line.strip())
        return process.wait()


def _read(*command) -> str:
    return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"}).stdout


def _app(user: str):
    def put_in(say: Callable[[int, str], None]) -> None:
        kvm = load(get.CATALOG)["kvm"]
        if not Path(kvm.installed).exists():
            live = "boot=casper" in Path("/proc/cmdline").read_text().split()
            try:
                get.install(kvm, user, get.System(Path("/etc"), get.STORE, get._run, get._get, lambda percent, text: say(percent, f"{text} KVM"),
                                                  live, os.path.ismount))
            except Failed as error:
                raise Failed(f"{error}: see {get.LOG}") from error
    return put_in


def _own(user: str):
    def hand_over(folder: Path) -> None:
        for path in (folder, *folder.iterdir()):
            shutil.chown(path, user, user)
    return hand_over


def memory() -> int:
    """This computer's memory in MB."""
    return next(int(line.split()[1]) for line in Path("/proc/meminfo").read_text().splitlines() if line.startswith("MemTotal")) // 1024


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in ("make", "remove"):
        print("usage: bi-ai-root make|remove", file=sys.stderr)
        return 2
    with open(LOCK, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 4
        _note(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')} {sys.argv[1]}")
        try:
            user = pwd.getpwuid(int(os.environ.get("PKEXEC_UID") or os.environ.get("SUDO_UID") or 0)).pw_name
            system = System(machine.FOLDER, _run, _read, fetch, lambda percent, text: print(percent, text, sep="\t", flush=True), _app(user),
                            _own(user), time.sleep, memory(), os.cpu_count() or 2, _setup())
            {"make": make, "remove": remove}[sys.argv[1]](system)
        except (NoConnection, Failed) as error:
            _note(str(error))
            return 3 if isinstance(error, NoConnection) else 1
        except Exception:  # whatever it is, the window sends people to the log
            _note(traceback.format_exc().strip())
            return 1
    return 0


def _note(text: str) -> None:
    with open(LOG, "a") as log:
        print(text, file=log)
    print(text, file=sys.stderr)
