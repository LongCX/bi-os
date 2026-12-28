import pytest
from fakes import FakeRunner

from bi_vault import device
from bi_vault.device import CommandError, DeviceError, Runner, WrongPassword


def test_vaults_are_found_by_partition_name():
    assert [str(p) for p in device.find_vaults(FakeRunner(["/dev/sdb3", "/dev/sdc3"]))] == ["/dev/sdb3", "/dev/sdc3"]
    assert device.find_vaults(FakeRunner([])) == []


def test_unlock_checks_the_file_system_and_mounts_it(tmp_path):
    runner = FakeRunner()
    device.unlock(runner, "/dev/sdb3", "right", tmp_path / "data")
    programs = [argv[0] for argv, _ in runner.calls]
    assert programs == ["cryptsetup", "e2fsck", "mount", "sysctl"]
    assert "nosuid,nodev,noatime" in runner.named("mount")[0]
    # Linux keeps new data for half a minute before it writes, and somebody may pull the stick out.
    assert ["sysctl", "-q", "-w", "vm.dirty_expire_centisecs=200", "vm.dirty_writeback_centisecs=100"] in runner.named("sysctl")
    assert (tmp_path / "data").stat().st_mode & 0o777 == 0o700


def test_wrong_password(tmp_path):
    with pytest.raises(WrongPassword):
        device.unlock(FakeRunner(), "/dev/sdb3", "wrong", tmp_path / "data")


def test_damaged_file_system_is_not_mounted_and_is_locked_again(tmp_path):
    runner = FakeRunner()
    runner.fail_on["e2fsck"] = 4
    with pytest.raises(DeviceError, match="damaged"):
        device.unlock(runner, "/dev/sdb3", "right", tmp_path / "data")
    assert not runner.mounted
    assert runner.calls[-1][0][:2] == ["cryptsetup", "close"]


def test_create_never_puts_the_password_in_a_command_line():
    runner = FakeRunner(password="s3cret")
    device.create(runner, "/dev/sdb3", "s3cret")
    assert not any("s3cret" in word for argv, _ in runner.calls for word in argv)
    first, given = runner.calls[0]
    assert first[:2] == ["cryptsetup", "luksFormat"] and given == "s3cret"
    assert first[first.index("--type") + 1] == "luks2"
    # Room that only root may use: the system must be able to write even when the user filled the vault.
    mkfs = runner.named("mkfs.ext4")[0]
    assert int(mkfs[mkfs.index("-m") + 1]) >= 1
    # A vault made on a large computer must open on a small one.
    assert int(first[first.index("--pbkdf-memory") + 1]) <= 512 * 1024


def test_changing_the_password_keeps_both_out_of_the_command_line():
    runner = FakeRunner()
    device.change_password(runner, "/dev/sdb3", "right", "newer")
    argv, given = runner.calls[0]
    assert given == "right" and runner.files == {"{new}": "newer"}
    assert "right" not in argv and "newer" not in argv


def test_changing_with_the_wrong_password():
    runner = FakeRunner()
    runner.fail_on["luksChangeKey"] = 2
    with pytest.raises(WrongPassword):
        device.change_password(runner, "/dev/sdb3", "nope", "newer")


def test_the_real_runner_passes_input_and_secret_files():
    assert Runner().run(["cat"], input="hello") == "hello"
    assert Runner().run(["cat", "-", "{new}"], input="a", files={"{new}": "b"}) == "ab"
    with pytest.raises(CommandError) as error:
        Runner().run(["sh", "-c", "echo oops >&2; exit 3"])
    assert error.value.status == 3 and "oops" in str(error.value)
    Runner().run(["sh", "-c", "exit 1"], ok=(0, 1))
