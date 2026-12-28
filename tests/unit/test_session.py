import bi_session
from bi_session import message, mode

TORAM = "BOOT_IMAGE=/casper/vmlinuz boot=casper toram nopersistent quiet"
FROM_USB = "BOOT_IMAGE=/casper/vmlinuz boot=casper nopersistent quiet"


def vault(state, **more):
    return {"state": state, "device": "/dev/sdb3", "items": [], "error": None, **more}


def test_ram_session_without_a_vault():
    title, body = message("ram", TORAM, None)
    assert title == "Clean session"
    assert "You can remove the USB drive" in body
    assert "forgotten when you shut down" in body


def test_not_enough_memory_is_never_silent():
    title, body = message("usb", TORAM, None)
    assert title == "Not enough memory: running from USB"
    assert "Do not remove the USB drive" in body


def test_running_from_usb_on_purpose():
    title, body = message("usb", FROM_USB, None)
    assert title == "Clean session"
    assert "Do not remove the USB drive" in body


def test_open_vault_must_stay_plugged_in():
    title, body = message("ram", TORAM, vault("open", items=["Firewall rules", "The Saved folder"]))
    assert title == "Vault open"
    assert "Keep the USB drive plugged in" in body
    assert "Firewall rules" in body and "The Saved folder" in body


def test_vault_left_closed():
    title, body = message("ram", TORAM, vault("clean"))
    assert title == "Clean session"
    assert "You can remove the USB drive" in body


def test_vault_error_says_nothing_is_saved():
    title, body = message("ram", TORAM, vault("error", error="Two vaults found."))
    assert title == "The vault did not open"
    assert "Two vaults found." in body and "Nothing in this session will be saved" in body


def test_lost_vault():
    title, body = message("ram", TORAM, vault("lost"))
    assert title == "Vault disconnected"
    assert body == "Changes are no longer being saved. Save your work somewhere else, then restart."


def test_what_matters_comes_before_the_list_of_what_is_kept():
    # The list is long, and a notification shows only its beginning.
    for mode, short in (("usb", True), ("ram", False)):
        _, body = message(mode, TORAM, vault("open", items=["Firewall rules"] * 12))
        lines = body.splitlines()
        assert ("Not enough memory" in lines[0]) == short
        assert "Keep the USB drive plugged in" in lines[0 if not short else 1] and "Firewall rules" in lines[-1]


def test_installed_system_says_nothing():
    assert message("installed", "BOOT_IMAGE=/vmlinuz root=UUID=x", None) is None


MOUNTS = "{} /cdrom {} ro,noatime 0 0\n"


def test_mode_is_read_from_the_running_system(tmp_path, monkeypatch):
    def running(cmdline, mounts):
        (tmp_path / "cmdline").write_text(cmdline)
        (tmp_path / "mounts").write_text("proc /proc proc rw 0 0\n" + mounts)
        monkeypatch.setattr(bi_session, "PROC", tmp_path)
        return mode()
    assert running(TORAM, MOUNTS.format("/dev/shm", "tmpfs")) == "ram"
    assert running(TORAM, MOUNTS.format("/dev/sda1", "iso9660")) == "usb"
    assert running("root=UUID=1 quiet", "") == "installed"
