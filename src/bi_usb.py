"""Manage a bi-os USB stick: add a vault, update the system, repair the layout.

The stick starts with a plain copy of the ISO. The vault always begins at the
same place, 8 GiB in, and takes the rest of the stick. Because that place never
moves, writing a new ISO over the start of the stick cannot reach the vault, and
a partition table that lost the vault's entry can always be mended.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

GIB = 1024**3
MIB = 1024**2
SECTOR = 512
VAULT_START = 8 * GIB
VAULT_NAME = "bi-vault"
ISO_LABEL = "BI_OS"
SMALLEST_STICK = 14 * GIB  # what is sold as 16 GB
HEAD = 1 * MIB  # holds the partition table; written last
TABLE = 34 * SECTOR  # the partition table itself, which adding the vault changes
LUKS_MAGIC = b"LUKS\xba\xbe"


class UsbError(Exception):
    """Something the user can act on."""


class DiskInfo(NamedTuple):
    size: int
    whole_disk: bool
    removable: bool
    mounted: list[str]
    unlocked: bool  # a vault on it is open


def _run(*args) -> str:
    done = subprocess.run([str(a) for a in args], capture_output=True, text=True)
    if done.returncode:
        raise UsbError(f"{args[0]} failed: {(done.stderr or done.stdout).strip()}")
    return done.stdout


def describe(dev: Path) -> DiskInfo:
    tree = json.loads(_run("lsblk", "--json", "--bytes", "-o", "PATH,TYPE,SIZE,RM,HOTPLUG,TRAN,LOG-SEC,MOUNTPOINTS", dev))
    disk = tree["blockdevices"][0]
    if disk["log-sec"] != SECTOR:
        raise UsbError(f"{dev} uses {disk['log-sec']}-byte sectors, which bi-usb does not support.")
    nodes, todo = [], [disk]
    while todo:
        node = todo.pop()
        nodes.append(node)
        todo += node.get("children", [])
    return DiskInfo(
        size=disk["size"],
        whole_disk=disk["type"] == "disk",
        removable=bool(disk["rm"] or disk["hotplug"] or disk["tran"] == "usb"),
        mounted=[m for n in nodes for m in n["mountpoints"] if m],
        unlocked=any(n["type"] == "crypt" for n in nodes),
    )


def find_stick() -> Path:
    """The bi-os USB drive, when there is exactly one."""
    tree = json.loads(_run("lsblk", "--json", "--nodeps", "-o", "PATH,TYPE,LABEL,RM,HOTPLUG,TRAN"))
    sticks = [d["path"] for d in tree["blockdevices"]
              if d["type"] == "disk" and d["label"] == ISO_LABEL and (d["rm"] or d["hotplug"] or d["tran"] == "usb")]
    if not sticks:
        raise UsbError("Plug in the bi-os USB drive, then try again.")
    if len(sticks) > 1:
        raise UsbError(f"There are several bi-os USB drives: {', '.join(sticks)}. Unplug all but one.")
    return Path(sticks[0])


def _check(dev: Path, must_be_idle: bool) -> None:
    info = describe(dev)
    if not info.whole_disk:
        raise UsbError(f"{dev} is one partition. Give the whole drive, for example /dev/sdb.")
    if not info.removable:
        raise UsbError(f"{dev} is not a removable drive. Refusing to touch it.")
    if info.size < SMALLEST_STICK:
        raise UsbError("This drive is too small. bi-os with a vault needs a 16 GB drive or larger.")
    if must_be_idle and (info.mounted or info.unlocked):
        raise UsbError("This drive is in use. Restart with 'Run bi-os in RAM', "
                       "leave the password blank, then try again.")


def _table(dev: Path) -> list[dict]:
    done = subprocess.run(["sfdisk", "--json", str(dev)], capture_output=True, text=True)
    if done.returncode:
        return []
    return json.loads(done.stdout)["partitiontable"]["partitions"]


def _vault_entry(dev: Path) -> dict | None:
    return next((p for p in _table(dev) if p.get("name") == VAULT_NAME), None)


def _has_vault_data(dev: Path) -> bool:
    with open(dev, "rb") as f:
        f.seek(VAULT_START)
        return f.read(len(LUKS_MAGIC)) == LUKS_MAGIC


def _reread(dev: Path) -> None:
    if Path(dev).is_block_device():
        # partx copes with a stick we are running from; a full re-read would not.
        subprocess.run(["partx", "--update", str(dev)], capture_output=True)
        subprocess.run(["udevadm", "settle"], capture_output=True)


def _write_vault_entry(dev: Path) -> Path:
    # Move the backup table to the end of the drive first: the ISO put it at its own end.
    _run("sgdisk", "--move-second-header", dev)
    _run("sgdisk", f"--new=0:{VAULT_START // SECTOR}:0", "--typecode=0:8309",
         f"--change-name=0:{VAULT_NAME}", dev)
    _reread(dev)
    entry = _vault_entry(dev)
    if entry is None or entry["start"] * SECTOR != VAULT_START:
        raise UsbError("The partition table did not accept the vault. Nothing was deleted; run: bi-usb repair")
    return Path(entry["node"])


def _need_tools(*names: str) -> None:
    missing = [name for name in names if shutil.which(name) is None]
    if missing:
        raise UsbError(f"These programs are missing: {', '.join(missing)}. On Debian or Ubuntu, run: "
                       "sudo apt install gdisk fdisk xorriso")


def _is_bi_os(dev: Path) -> bool:
    with open(dev, "rb") as f:
        f.seek(32768 + 40)  # the volume name in the ISO file system
        return f.read(32).decode("ascii", "replace").strip() == ISO_LABEL


def add_vault_partition(dev: Path, erase: bool = False) -> Path:
    """Make room for a vault. Returns the partition, whose contents may be overwritten."""
    _need_tools("sgdisk", "sfdisk")
    _check(dev, must_be_idle=False)
    if erase and (_vault_entry(dev) or _has_vault_data(dev)):
        entry = _vault_entry(dev)
        return Path(entry["node"]) if entry else _write_vault_entry(dev)
    if entry := _vault_entry(dev):
        if _has_vault_data(dev):
            raise UsbError("This drive already has a vault.")
        return Path(entry["node"])  # left over from an attempt that was interrupted
    if _has_vault_data(dev):
        raise UsbError("This drive holds a vault that is missing from its partition table. "
                       f"Get it back with: bi-usb repair {dev}")
    if any((p["start"] + p["size"]) * SECTOR > VAULT_START for p in _table(dev)):
        raise UsbError("Another partition is in the way of the vault.")
    return _write_vault_entry(dev)


def repair(dev: Path) -> None:
    """Put a lost vault entry back into the partition table."""
    _check(dev, must_be_idle=False)
    if _vault_entry(dev):
        return
    if not _has_vault_data(dev):
        raise UsbError("No vault was found on this drive.")
    _write_vault_entry(dev)


def _check_iso(iso: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        info = Path(tmp) / "info"
        subprocess.run(["xorriso", "-osirrox", "on", "-indev", f"stdio:{iso}", "-extract", "/.disk/info", str(info)],
                       capture_output=True)
        if not info.exists() or not info.read_text(errors="replace").startswith("bi-os "):
            raise UsbError(f"{iso} is not a bi-os image.")
    size = iso.stat().st_size
    if size > VAULT_START:
        raise UsbError("This image is too large: it would run into the vault.")
    with open(iso, "rb") as f:
        # The ISO's own partition table says where its last sector should be.
        f.seek(SECTOR + 32)
        backup_table = int.from_bytes(f.read(8), "little")
    if (backup_table + 1) * SECTOR > size:
        raise UsbError(f"{iso} is incomplete. Copy or build it again.")


def _copy(src, dst, start: int, end: int, progress) -> None:
    src.seek(start)
    dst.seek(start)
    done = start
    while done < end:
        chunk = src.read(min(4 * MIB, end - done))
        if not chunk:
            raise UsbError("The image ended early.")
        dst.write(chunk)
        done += len(chunk)
        progress(done, end)
    dst.flush()
    os.fsync(dst.fileno())


def _write_body(src, dst, size, progress) -> None:
    _copy(src, dst, HEAD, size, progress)


def _write_head(src, dst) -> None:
    _copy(src, dst, 0, HEAD, lambda *_: None)


def _verify(iso: Path, dev: Path, size: int) -> None:
    with open(iso, "rb") as a, open(dev, "rb") as b:
        os.posix_fadvise(b.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        a.seek(TABLE), b.seek(TABLE)
        done = TABLE
        while done < size:
            left, right = a.read(min(4 * MIB, size - done)), b.read(min(4 * MIB, size - done))
            if left != right:
                raise UsbError("The drive did not store the image correctly. It may be failing; "
                               "copy your vault somewhere else before relying on it.")
            done += len(left)


def update_system(iso: Path, dev: Path, progress=lambda done, total: None) -> None:
    """Replace bi-os on the stick with the one in iso. The vault is not touched."""
    _need_tools("sgdisk", "sfdisk", "xorriso")
    _check(dev, must_be_idle=True)
    if not (_is_bi_os(dev) or _vault_entry(dev) or _has_vault_data(dev)):
        raise UsbError(f"{dev} does not hold bi-os, so it was left alone. To turn a new drive into a bi-os drive, "
                       "write the ISO to it with balenaEtcher or dd first.")
    _check_iso(iso)
    size = iso.stat().st_size
    keep_vault = _vault_entry(dev) is not None or _has_vault_data(dev)
    # The first MiB holds the partition table. Writing it last keeps the vault
    # listed for as long as possible if the update is cut short.
    with open(iso, "rb") as src, open(dev, "r+b") as dst:
        _write_body(src, dst, size, progress)
        _write_head(src, dst)
    # Before anything else can go wrong, the vault goes back on the list.
    if keep_vault:
        _write_vault_entry(dev)
    else:
        _run("sgdisk", "--move-second-header", dev)
        _reread(dev)
    _verify(iso, dev, size)


def _show_progress(done: int, total: int) -> None:
    print(f"\r  {done * 100 // total:3d}%", end="", file=sys.stderr, flush=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="bi-usb", description="Manage a bi-os USB stick.")
    sub = parser.add_subparsers(dest="command", required=True)
    update = sub.add_parser("update", help="replace bi-os on a stick and keep its vault")
    update.add_argument("iso", type=Path)
    update.add_argument("dev", type=Path)
    update.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    fix = sub.add_parser("repair", help="recover a vault after a stick was rewritten with another tool")
    fix.add_argument("dev", type=Path)
    args = parser.parse_args(argv)

    if os.geteuid() != 0:
        print("bi-usb: run this with sudo", file=sys.stderr)
        return 1
    try:
        if args.command == "repair":
            repair(args.dev)
            print("The vault is back. Restart to open it.")
            return 0
        if not args.yes:
            model = _run("lsblk", "--nodeps", "--noheadings", "-o", "VENDOR,MODEL,SIZE", args.dev).split()
            print(f"This replaces bi-os on {args.dev} ({' '.join(model)}). Your vault is kept.")
            if input("Continue? [y/N] ").strip().lower() != "y":
                print("Nothing was changed.")
                return 1
        update_system(args.iso, args.dev, _show_progress)
        print("\nUpdated. Restart to use the new version.")
        return 0
    except UsbError as error:
        print(f"bi-usb: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
