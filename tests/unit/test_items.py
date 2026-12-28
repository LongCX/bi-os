from pathlib import Path

import pytest

from bi_vault.items import ItemsError, load_items

SHIPPED = Path(__file__).resolve().parents[2] / "overlay/usr/share/bi-os/vault-items.toml"


def test_shipped_items_match_what_was_agreed():
    items = {i.id: (i.default, i.paths) for i in load_items(SHIPPED)}
    assert items == {
        "network": (True, ("/etc/NetworkManager/system-connections", "/etc/netplan", "/etc/wireguard", "/etc/systemd/resolved.conf.d")),
        "firewall": (True, ("/etc/ufw", "/etc/opensnitchd/rules", "~/.config/opensnitch", "/var/lib/bi-firewall")),
        "privacy": (True, ("~/.config/bi-privacy",)),
        "remote": (True, ("~/.config/lamco-rdp-server",)),
        "syncthing": (True, ("~/.local/state/syncthing", "~/Sync")),
        "saved": (True, ("~/Saved",)),
        "claude": (True, ("~/.claude",)),
        "apps": (True, ("/var/lib/bi-apps",)),
        "vscode": (True, ("~/.config/Code", "~/.vscode")),
        "fluxdown": (True, ("~/.local/share/fluxdown",)),
        "tailscale": (True, ("/var/lib/tailscale",)),
        "docker": (False, ("/var/lib/docker", "/var/lib/containerd")),
        "machines": (False, ("/var/lib/libvirt", "/etc/libvirt")),
        "browser": (False, ("~/.config/BraveSoftware", "~/.config/google-chrome")),
        "ngosen": (False, ("~/.local/share/ngosen",)),
        "okx": (False, ("~/.local/share/okx-wallet",)),
    }


def test_every_shipped_item_has_a_readable_label():
    assert all(i.label and i.label != i.id for i in load_items(SHIPPED))


def write(tmp_path, body):
    path = tmp_path / "items.toml"
    path.write_text(body)
    return path


ITEM = '[[item]]\nid = "x"\nlabel = "X"\ndefault = true\npaths = [{paths}]\n'


@pytest.mark.parametrize("bad", ['"relative/path"', '"/etc/../root"', '"~/../other"', '"/"', '"~"', '"~root/x"'])
def test_rejects_paths_that_could_escape(tmp_path, bad):
    with pytest.raises(ItemsError):
        load_items(write(tmp_path, ITEM.format(paths=bad)))


def test_rejects_duplicate_ids(tmp_path):
    body = ITEM.format(paths='"/a"') + ITEM.format(paths='"/b"')
    with pytest.raises(ItemsError, match="x"):
        load_items(write(tmp_path, body))


def test_rejects_ids_that_are_not_plain_names(tmp_path):
    body = ITEM.format(paths='"/a"').replace('"x"', '"../x"')
    with pytest.raises(ItemsError):
        load_items(write(tmp_path, body))


def test_rejects_two_items_that_claim_the_same_path(tmp_path):
    body = ITEM.format(paths='"/a"') + ITEM.format(paths='"/a/b"').replace('"x"', '"y"')
    with pytest.raises(ItemsError, match="/a"):
        load_items(write(tmp_path, body))
