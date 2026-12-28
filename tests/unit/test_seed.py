import shutil
import os

import pytest

from bi_vault.seed import seed, sync_presets

PATTERNS = ("000-bi-*.json",)


def test_seed_copies_the_current_contents(tmp_path):
    src, dst = tmp_path / "src", tmp_path / "vault/item/0"
    (src / "sub").mkdir(parents=True)
    (src / "sub/file").write_text("data")
    (src / "sub/file").chmod(0o600)
    (src / "link").symlink_to("sub/file")
    src.chmod(0o700)
    seed(src, dst)
    assert (dst / "sub/file").read_text() == "data"
    assert (dst / "sub/file").stat().st_mode & 0o777 == 0o600
    assert os.readlink(dst / "link") == "sub/file"
    assert dst.stat().st_mode & 0o777 == 0o700


@pytest.mark.skipif(os.geteuid() != 0, reason="changing owners needs root")
def test_seed_keeps_owners(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "f").write_text("x")
    os.chown(src / "f", 1000, 1000)
    os.chown(src, 1000, 1000)
    seed(src, tmp_path / "dst")
    assert (tmp_path / "dst/f").stat().st_uid == 1000
    assert (tmp_path / "dst").stat().st_uid == 1000


def test_seed_never_overwrites_what_is_already_saved(tmp_path):
    src, dst = tmp_path / "src", tmp_path / "dst"
    src.mkdir(), dst.mkdir()
    (src / "f").write_text("from the image")
    seed(src, dst)
    assert list(dst.iterdir()) == []


def test_seed_from_nothing_makes_an_empty_folder(tmp_path):
    seed(tmp_path / "absent", tmp_path / "a/b")
    assert (tmp_path / "a/b").is_dir()


def test_an_interrupted_seed_is_redone(tmp_path, monkeypatch):
    src, dst = tmp_path / "src", tmp_path / "dst"
    src.mkdir()
    (src / "f").write_text("x")
    import bi_vault.seed as mod
    monkeypatch.setattr(mod.os, "rename", lambda *a: (_ for _ in ()).throw(OSError("power cut")))
    with pytest.raises(OSError):
        seed(src, dst)
    assert not dst.exists()
    monkeypatch.undo()
    seed(src, dst)
    assert (dst / "f").read_text() == "x"


@pytest.fixture
def firewall(tmp_path):
    """A vault that was filled from version 1 of the image's rules."""
    image, stored, record = tmp_path / "image", tmp_path / "stored", tmp_path / "presets.json"
    image.mkdir()
    (image / "000-bi-web.json").write_text("v1")
    seed(image, stored)

    def boot():
        sync_presets(image, stored, PATTERNS, record)
    boot()
    assert (stored / "000-bi-web.json").read_text() == "v1"
    return image, stored, boot


def test_untouched_preset_is_updated(firewall):
    image, stored, boot = firewall
    (image / "000-bi-web.json").write_text("v2")
    boot()
    assert (stored / "000-bi-web.json").read_text() == "v2"


def test_edited_preset_is_kept(firewall):
    image, stored, boot = firewall
    (stored / "000-bi-web.json").write_text("mine")
    for version in ("v2", "v3"):
        (image / "000-bi-web.json").write_text(version)
        boot()
        assert (stored / "000-bi-web.json").read_text() == "mine"


def test_deleted_preset_stays_deleted(firewall):
    image, stored, boot = firewall
    (stored / "000-bi-web.json").unlink()
    (image / "000-bi-web.json").write_text("v2")
    boot(), boot()
    assert not (stored / "000-bi-web.json").exists()


def test_new_preset_is_added(firewall):
    image, stored, boot = firewall
    (image / "000-bi-new.json").write_text("n")
    boot()
    assert (stored / "000-bi-new.json").read_text() == "n"


def test_preset_dropped_from_the_image_is_removed_unless_edited(firewall):
    image, stored, boot = firewall
    (image / "000-bi-two.json").write_text("v1")
    boot()
    (stored / "000-bi-two.json").write_text("mine")
    (image / "000-bi-web.json").unlink(), (image / "000-bi-two.json").unlink()
    boot()
    assert [p.name for p in stored.iterdir()] == ["000-bi-two.json"]


def test_user_rule_is_never_touched(firewall):
    image, stored, boot = firewall
    (stored / "my-rule.json").write_text("mine")
    (image / "my-rule.json").write_text("image")
    boot()
    assert (stored / "my-rule.json").read_text() == "mine"


def test_lost_record_keeps_every_existing_file(firewall, tmp_path):
    image, stored, boot = firewall
    (tmp_path / "presets.json").write_text("{broken")
    (stored / "000-bi-web.json").write_text("mine")
    (image / "000-bi-web.json").write_text("v2")
    boot()
    assert (stored / "000-bi-web.json").read_text() == "mine"


def carry(image, stored, record):
    sync_presets(image, stored, PATTERNS, record)


@pytest.fixture
def new_vault(tmp_path):
    image, stored = tmp_path / "image", tmp_path / "vault/0"
    image.mkdir()
    for name in ("000-bi-dns.json", "000-bi-syncthing.json"):
        (image / name).write_text("v1")
    return image, stored, tmp_path / "vault/presets-0.json"


def test_a_rule_deleted_before_the_vault_was_made_stays_deleted(new_vault):
    image, stored, record = new_vault
    stored.mkdir(parents=True)  # filled from a session in which the user had deleted Syncthing's rule
    (stored / "000-bi-dns.json").write_text("v1")
    carry(image, stored, record)
    carry(image, stored, record)
    assert [p.name for p in stored.iterdir()] == ["000-bi-dns.json"]


def test_a_damaged_record_brings_nothing_back(new_vault):
    image, stored, record = new_vault
    stored.mkdir(parents=True)
    record.write_text("{ not json")
    carry(image, stored, record)
    assert list(stored.iterdir()) == []


def test_a_rule_that_is_new_in_the_image_still_arrives(new_vault):
    image, stored, record = new_vault
    stored.mkdir(parents=True)
    carry(image, stored, record)
    (image / "000-bi-new.json").write_text("v1")
    carry(image, stored, record)
    assert [p.name for p in stored.iterdir()] == ["000-bi-new.json"]


def test_nothing_is_written_when_nothing_changed(new_vault):
    # A vault without free space must still open.
    image, stored, record = new_vault
    shutil.copytree(image, stored)
    carry(image, stored, record)
    before = {p: (p.stat().st_ino, p.stat().st_mtime_ns) for p in [record, *stored.iterdir()]}
    carry(image, stored, record)
    assert {p: (p.stat().st_ino, p.stat().st_mtime_ns) for p in [record, *stored.iterdir()]} == before
