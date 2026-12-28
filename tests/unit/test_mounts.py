from pathlib import Path

from bi_vault.items import Item
from bi_vault.mounts import Mount, plan_mounts

VAULT, HOME = Path("/run/bi-vault/mnt"), Path("/home/bi")
ITEMS = [
    Item("net", "Net", True, ("/etc/nm", "/etc/wg")),
    Item("saved", "Saved", True, ("~/Saved",)),
    Item("web", "Web", False, ("~/.config/web",)),
]


def test_enabled_items_map_to_their_folders():
    assert plan_mounts(ITEMS, {"net": True, "saved": True, "web": False}, VAULT, HOME) == [
        Mount("net", VAULT / "items/net/0", Path("/etc/nm"), user_owned=False),
        Mount("net", VAULT / "items/net/1", Path("/etc/wg"), user_owned=False),
        Mount("saved", VAULT / "items/saved/0", HOME / "Saved", user_owned=True),
    ]


def test_nothing_enabled_means_no_mounts():
    assert plan_mounts(ITEMS, {"net": False, "saved": False, "web": False}, VAULT, HOME) == []
