"""The encrypted partition: find it, make it, unlock it."""
import json
import os
import subprocess
import threading
from pathlib import Path

PARTLABEL = "bi-vault"
MAPPER = "bi-vault"
UNLOCKED = Path("/dev/mapper") / MAPPER


class DeviceError(Exception):
    """Something the user can act on."""


class WrongPassword(DeviceError):
    def __init__(self):
        super().__init__("Wrong password.")


class CommandError(DeviceError):
    def __init__(self, program: str, status: int, message: str):
        super().__init__(f"{program} failed: {message or f'exit status {status}'}")
        self.status = status


class Runner:
    """Runs programs. Secrets go through stdin or a pipe, never the command line."""

    def run(self, argv, input: str | None = None, files: dict[str, str] | None = None, ok=(0,)) -> str:
        """files maps a placeholder in argv to text, handed over as a readable pipe."""
        argv = [str(a) for a in argv]
        fds, writers = [], []
        for placeholder, text in (files or {}).items():
            read, write = os.pipe()
            fds.append(read)
            argv = [f"/dev/fd/{read}" if a == placeholder else a for a in argv]
            writers.append(threading.Thread(target=self._feed, args=(write, text.encode()), daemon=True))
        try:
            for writer in writers:
                writer.start()
            done = subprocess.run(argv, input=input if input is not None else "", capture_output=True, text=True,
                                  pass_fds=fds, env={**os.environ, "LC_ALL": "C.UTF-8"})
        finally:
            for fd in fds:
                os.close(fd)
        if done.returncode not in ok:
            raise CommandError(os.path.basename(argv[0]), done.returncode, (done.stderr or done.stdout).strip())
        return done.stdout

    @staticmethod
    def _feed(fd: int, data: bytes) -> None:
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
        except BrokenPipeError:
            pass


def find_vaults(runner) -> list[Path]:
    listing = json.loads(runner.run(["lsblk", "--json", "--list", "-o", "PATH,PARTLABEL"]))
    return [Path(d["path"]) for d in listing["blockdevices"] if d["partlabel"] == PARTLABEL]


def is_vault(runner, partition) -> bool:
    """Whether the partition holds a vault, rather than being unfinished or damaged."""
    try:
        runner.run(["cryptsetup", "isLuks", "--type", "luks2", partition])
        return True
    except CommandError:
        return False


def _open(runner, partition, password: str) -> None:
    try:
        runner.run(["cryptsetup", "open", "--type", "luks2", "--key-file", "-", partition, MAPPER], input=password)
    except CommandError as error:
        if error.status == 2:
            raise WrongPassword from None
        raise


def create(runner, partition, password: str) -> None:
    """Encrypt the partition and put an empty file system on it. Leaves it locked."""
    runner.run(["cryptsetup", "luksFormat", "--batch-mode", "--type", "luks2", "--pbkdf-memory", 512 * 1024,
                "--key-file", "-", partition], input=password)
    _open(runner, partition, password)
    try:
        runner.run(["mkfs.ext4", "-q", "-m", 1, "-L", PARTLABEL, UNLOCKED])
    finally:
        runner.run(["cryptsetup", "close", MAPPER])


def unlock(runner, partition, password: str, mountpoint: Path) -> None:
    _open(runner, partition, password)
    try:
        try:
            runner.run(["e2fsck", "-p", UNLOCKED], ok=(0, 1))
        except CommandError as error:
            raise DeviceError(f"The vault's file system is damaged. Nothing was changed. ({error})") from error
        mountpoint.mkdir(parents=True, exist_ok=True)
        mountpoint.chmod(0o700)
        runner.run(["mount", "-t", "ext4", "-o", "nosuid,nodev,noatime", UNLOCKED, mountpoint])
        # Linux keeps new data for half a minute before it writes, and a stick is pulled out easily.
        runner.run(["sysctl", "-q", "-w", "vm.dirty_expire_centisecs=200", "vm.dirty_writeback_centisecs=100"], ok=range(256))
    except BaseException:
        runner.run(["cryptsetup", "close", MAPPER])
        raise


def lock(runner, mountpoint: Path) -> None:
    runner.run(["umount", mountpoint])
    runner.run(["cryptsetup", "close", MAPPER])


def change_password(runner, partition, old: str, new: str) -> None:
    try:
        runner.run(["cryptsetup", "luksChangeKey", "--batch-mode", "--pbkdf-memory", 512 * 1024,
                    "--key-file", "-", partition, "{new}"], input=old, files={"{new}": new})
    except CommandError as error:
        if error.status == 2:
            raise WrongPassword from None
        raise
