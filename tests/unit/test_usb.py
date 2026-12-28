"""bi-usb, run against sparse 16 GB image files instead of a real stick."""
import hashlib
import json
import subprocess

import pytest

import bi_usb
from bi_usb import GIB, VAULT_START, DiskInfo, UsbError

MIB = 1024**2


def sh(*args, **kw):
    return subprocess.run([str(a) for a in args], check=True, capture_output=True, **kw)


def make_iso(tmp, name, payload_mib, info="bi-os 26.04 LTS"):
    """A small ISO laid out exactly like the real one."""
    tree = tmp / f"{name}-tree"
    (tree / ".disk").mkdir(parents=True)
    (tree / ".disk/info").write_text(info)
    (tree / "payload").write_bytes(hashlib.sha256(name.encode()).digest() * 32768 * payload_mib)
    efi = tmp / f"{name}.efi"
    with open(efi, "wb") as f:
        f.truncate(4 * MIB)
    sh("mkfs.vfat", efi)
    iso = tmp / f"{name}.iso"
    sh("xorriso", "-as", "mkisofs", "-quiet", "-iso-level", "3", "-r", "-J", "-V", "BI_OS",
       "-partition_offset", "16", "-append_partition", "2",
       "C12A7328-F81F-11D2-BA4B-00A0C93EC93B", efi, "-appended_part_as_gpt",
       "-e", "--interval:appended_partition_2:all::", "-no-emul-boot", "-o", iso, tree)
    return iso


@pytest.fixture(scope="module")
def isos(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("isos")
    return make_iso(tmp, "v1", 8), make_iso(tmp, "v2", 24)


def flash(iso, stick):
    """What dd or balenaEtcher does."""
    sh("dd", f"if={iso}", f"of={stick}", "bs=4M", "conv=notrunc")


@pytest.fixture
def stick(tmp_path, isos, monkeypatch):
    path = tmp_path / "stick.img"
    with open(path, "wb") as f:
        f.truncate(16 * 1000**3)
    flash(isos[0], path)
    info = DiskInfo(size=16 * 1000**3, whole_disk=True, removable=True, mounted=[], unlocked=False)
    monkeypatch.setattr(bi_usb, "describe", lambda dev: info)
    return path


def partitions(stick):
    out = json.loads(sh("sfdisk", "--json", stick).stdout)["partitiontable"]["partitions"]
    return {p.get("name"): p["start"] * 512 for p in out}


VAULT_BYTES = b"LUKS\xba\xbe" + bytes(range(256)) * 4096


def fill_vault(stick):
    with open(stick, "r+b") as f:
        f.seek(VAULT_START)
        f.write(VAULT_BYTES)


def vault_bytes(stick):
    with open(stick, "rb") as f:
        f.seek(VAULT_START)
        return f.read(len(VAULT_BYTES))


def system_bytes(stick, iso):
    with open(stick, "rb") as f:
        return hashlib.file_digest(_Head(f, iso.stat().st_size), "sha256").hexdigest()


class _Head:
    """The first n bytes of a file, skipping the partition table bi-usb rewrites."""
    def __init__(self, f, n):
        self.f, self.left = f, n - 32768
        f.seek(32768)

    def readinto(self, buf):
        got = self.f.readinto(memoryview(buf)[:self.left])
        self.left -= got
        return got

    def readable(self):
        return True


def iso_bytes(iso):
    with open(iso, "rb") as f:
        return hashlib.file_digest(_Head(f, iso.stat().st_size), "sha256").hexdigest()


@pytest.fixture
def stick_with_vault(stick):
    bi_usb.add_vault_partition(stick)
    fill_vault(stick)
    return stick


def test_vault_starts_at_8_gib_and_uses_the_rest(stick):
    bi_usb.add_vault_partition(stick)
    assert VAULT_START == 8 * GIB
    assert partitions(stick)["bi-vault"] == VAULT_START
    out = json.loads(sh("sfdisk", "--json", stick).stdout)["partitiontable"]["partitions"]
    vault = next(p for p in out if p.get("name") == "bi-vault")
    assert (vault["start"] + vault["size"]) * 512 > 16 * 1000**3 - 2 * MIB
    assert sh("sgdisk", "--verify", stick).stdout.count(b"No problems found") == 1


def test_adding_a_vault_leaves_the_system_untouched(stick, isos):
    before = iso_bytes(isos[0])
    bi_usb.add_vault_partition(stick)
    assert system_bytes(stick, isos[0]) == before


def test_refuses_a_second_vault(stick_with_vault):
    with pytest.raises(UsbError, match="already has a vault"):
        bi_usb.add_vault_partition(stick_with_vault)


def test_refuses_to_cover_a_vault_whose_partition_entry_was_lost(stick):
    fill_vault(stick)
    with pytest.raises(UsbError, match="repair"):
        bi_usb.add_vault_partition(stick)


def test_update_replaces_the_system_and_keeps_the_vault(stick_with_vault, isos):
    bi_usb.update_system(isos[1], stick_with_vault)
    assert system_bytes(stick_with_vault, isos[1]) == iso_bytes(isos[1])
    assert vault_bytes(stick_with_vault) == VAULT_BYTES
    assert partitions(stick_with_vault)["bi-vault"] == VAULT_START


def test_update_works_on_a_stick_without_a_vault(stick, isos):
    bi_usb.update_system(isos[1], stick)
    assert system_bytes(stick, isos[1]) == iso_bytes(isos[1])
    assert "bi-vault" not in partitions(stick)


@pytest.mark.parametrize("step", ["_write_body", "_write_head", "_write_vault_entry"])
def test_an_update_cut_short_at_any_step_can_be_finished(stick_with_vault, isos, monkeypatch, step):
    def power_cut(*args, **kw):
        raise KeyboardInterrupt
    with monkeypatch.context() as m:
        m.setattr(bi_usb, step, power_cut)
        with pytest.raises(KeyboardInterrupt):
            bi_usb.update_system(isos[1], stick_with_vault)
    assert vault_bytes(stick_with_vault) == VAULT_BYTES
    if "bi-vault" not in partitions(stick_with_vault):
        bi_usb.repair(stick_with_vault)
    assert partitions(stick_with_vault)["bi-vault"] == VAULT_START
    bi_usb.update_system(isos[1], stick_with_vault)
    assert vault_bytes(stick_with_vault) == VAULT_BYTES


def test_running_update_again_also_recovers_a_lost_entry(stick_with_vault, isos):
    flash(isos[1], stick_with_vault)
    assert "bi-vault" not in partitions(stick_with_vault)
    bi_usb.update_system(isos[1], stick_with_vault)
    assert partitions(stick_with_vault)["bi-vault"] == VAULT_START
    assert vault_bytes(stick_with_vault) == VAULT_BYTES


def test_reflashing_with_another_tool_is_repairable(stick_with_vault, isos):
    flash(isos[1], stick_with_vault)
    bi_usb.repair(stick_with_vault)
    assert partitions(stick_with_vault)["bi-vault"] == VAULT_START
    assert vault_bytes(stick_with_vault) == VAULT_BYTES


def test_repair_refuses_when_there_is_no_vault(stick):
    with pytest.raises(UsbError, match="No vault"):
        bi_usb.repair(stick)


def unchanged(stick, action):
    before = partitions(stick), vault_bytes(stick)
    with open(stick, "rb") as f:
        head = f.read(64 * MIB)
    with pytest.raises(UsbError) as error:
        action()
    with open(stick, "rb") as f:
        assert f.read(64 * MIB) == head
    assert (partitions(stick), vault_bytes(stick)) == before
    return str(error.value)


def test_rejects_an_iso_that_is_not_bi_os(stick_with_vault, tmp_path):
    foreign = make_iso(tmp_path, "other", 1, info="Ubuntu 26.04 LTS")
    assert "not a bi-os image" in unchanged(stick_with_vault, lambda: bi_usb.update_system(foreign, stick_with_vault))


def test_rejects_a_file_that_is_not_an_iso(stick_with_vault, tmp_path):
    junk = tmp_path / "junk.iso"
    junk.write_bytes(b"\0" * MIB)
    assert "not a bi-os image" in unchanged(stick_with_vault, lambda: bi_usb.update_system(junk, stick_with_vault))


def test_rejects_an_incomplete_download(stick_with_vault, isos, tmp_path):
    cut = tmp_path / "cut.iso"
    cut.write_bytes(isos[1].read_bytes()[:-8 * MIB])
    assert "incomplete" in unchanged(stick_with_vault, lambda: bi_usb.update_system(cut, stick_with_vault))


def test_rejects_an_iso_that_would_reach_into_the_vault(stick_with_vault, isos, tmp_path):
    big = tmp_path / "big.iso"
    big.write_bytes(isos[1].read_bytes())
    with open(big, "r+b") as f:
        f.truncate(VAULT_START + 1)
    assert "too large" in unchanged(stick_with_vault, lambda: bi_usb.update_system(big, stick_with_vault))


@pytest.mark.parametrize("change, message", [
    ({"removable": False}, "not a removable drive"),
    ({"whole_disk": False}, "whole drive"),
    ({"mounted": ["/cdrom"]}, "leave the password blank"),
    ({"unlocked": True}, "leave the password blank"),
])
def test_update_refuses_the_wrong_or_busy_drive(stick_with_vault, isos, monkeypatch, change, message):
    info = bi_usb.describe(stick_with_vault)
    monkeypatch.setattr(bi_usb, "describe", lambda dev: info._replace(**change))
    assert message in unchanged(stick_with_vault, lambda: bi_usb.update_system(isos[1], stick_with_vault))


def test_a_vault_can_be_added_while_running_from_the_stick(stick, monkeypatch):
    info = bi_usb.describe(stick)
    monkeypatch.setattr(bi_usb, "describe", lambda dev: info._replace(mounted=["/cdrom"]))
    bi_usb.add_vault_partition(stick)
    assert "bi-vault" in partitions(stick)


def test_rejects_a_stick_that_is_too_small(stick, monkeypatch):
    info = bi_usb.describe(stick)
    monkeypatch.setattr(bi_usb, "describe", lambda dev: info._replace(size=8 * 1000**3))
    assert "16 GB" in unchanged(stick, lambda: bi_usb.add_vault_partition(stick))


def listing(*disks):
    return json.dumps({"blockdevices": [
        {"path": path, "type": "disk", "label": label, "rm": usb, "hotplug": usb, "tran": "usb" if usb else "sata"}
        for path, label, usb in disks]})


def test_the_bi_os_stick_is_found(monkeypatch):
    monkeypatch.setattr(bi_usb, "_run", lambda *a: listing(("/dev/sda", "BI_OS", False), ("/dev/sdb", "BI_OS", True),
                                                          ("/dev/sdc", "PHOTOS", True)))
    assert str(bi_usb.find_stick()) == "/dev/sdb"


@pytest.mark.parametrize("disks, said", [
    ([("/dev/sdc", "PHOTOS", True)], "Plug in the bi-os USB drive"),
    ([("/dev/sdb", "BI_OS", True), ("/dev/sdc", "BI_OS", True)], "/dev/sdb, /dev/sdc"),
])
def test_no_guess_when_the_stick_is_not_clear(monkeypatch, disks, said):
    monkeypatch.setattr(bi_usb, "_run", lambda *a: listing(*disks))
    with pytest.raises(UsbError, match=said):
        bi_usb.find_stick()


def test_an_unfinished_vault_partition_is_used_again(stick):
    first = bi_usb.add_vault_partition(stick)
    assert bi_usb.add_vault_partition(stick) == first


def test_someone_elses_drive_is_never_overwritten(isos, tmp_path, monkeypatch):
    drive = tmp_path / "backups.img"
    with open(drive, "wb") as f:
        f.truncate(16 * 1000**3)
    sh("sgdisk", "--new=1:2048:+1G", "--change-name=1:My backups", drive)
    monkeypatch.setattr(bi_usb, "describe", lambda dev: DiskInfo(16 * 1000**3, True, True, [], False))
    before = open(drive, "rb").read(4 * MIB)
    with pytest.raises(UsbError, match="does not hold bi-os"):
        bi_usb.update_system(isos[0], drive)
    assert open(drive, "rb").read(4 * MIB) == before


def test_a_missing_tool_is_noticed_before_anything_is_written(stick, isos, monkeypatch):
    before = open(stick, "rb").read(4 * MIB)
    monkeypatch.setattr(bi_usb.shutil, "which", lambda name: None if name == "sgdisk" else f"/usr/bin/{name}")
    with pytest.raises(UsbError, match="sgdisk"):
        bi_usb.update_system(isos[1], stick)
    assert open(stick, "rb").read(4 * MIB) == before


def test_a_failed_verification_leaves_the_vault_listed(stick, isos, monkeypatch):
    bi_usb.add_vault_partition(stick)

    def broken(*args):
        raise UsbError("The drive did not store the image correctly.")
    monkeypatch.setattr(bi_usb, "_verify", broken)
    with pytest.raises(UsbError, match="did not store"):
        bi_usb.update_system(isos[1], stick)
    assert bi_usb._vault_entry(stick)


def test_starting_over_reuses_the_place_of_the_old_vault(stick):
    place = bi_usb.add_vault_partition(stick)
    with open(stick, "r+b") as f:
        f.seek(VAULT_START)
        f.write(bi_usb.LUKS_MAGIC)
    with pytest.raises(UsbError, match="already has a vault"):
        bi_usb.add_vault_partition(stick)
    assert bi_usb.add_vault_partition(stick, erase=True) == place
