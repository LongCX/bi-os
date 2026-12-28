import pytest

from bi_vault.items import Item
from bi_vault.state import StateError, load_enabled, save_enabled

ITEMS = [Item("on", "On", True, ("/a",)), Item("off", "Off", False, ("/b",))]


def test_new_vault_uses_the_defaults(tmp_path):
    assert load_enabled(tmp_path, ITEMS) == {"on": True, "off": False}


def test_choices_are_remembered(tmp_path):
    save_enabled(tmp_path, {"on": False, "off": True})
    assert load_enabled(tmp_path, ITEMS) == {"on": False, "off": True}


def test_an_item_added_by_a_newer_image_starts_at_its_default(tmp_path):
    save_enabled(tmp_path, {"on": False})
    assert load_enabled(tmp_path, ITEMS) == {"on": False, "off": False}


def test_an_item_this_image_does_not_know_is_kept_for_later(tmp_path):
    save_enabled(tmp_path, {"on": True, "future": True})
    assert "future" not in load_enabled(tmp_path, ITEMS)
    save_enabled(tmp_path, load_enabled(tmp_path, ITEMS))
    assert load_enabled(tmp_path, ITEMS + [Item("future", "F", False, ("/c",))])["future"] is True


@pytest.mark.parametrize("junk", ["", "{", "[]", '{"on": "yes"}'])
def test_a_damaged_file_is_reported_not_guessed_around(tmp_path, junk):
    (tmp_path / "enabled.json").write_text(junk)
    with pytest.raises(StateError):
        load_enabled(tmp_path, ITEMS)


def test_saving_leaves_no_partial_file_behind(tmp_path):
    save_enabled(tmp_path, {"on": True})
    assert [p.name for p in tmp_path.iterdir()] == ["enabled.json"]
