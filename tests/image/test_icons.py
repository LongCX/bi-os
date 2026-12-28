"""Icons are the original ones: Breeze for the system, and each app its maker's own."""
import re
from pathlib import Path

import pytest

SHARE = ["usr/share/icons/breeze-dark", "usr/share/icons/breeze", "usr/share/icons/hicolor", "usr/share/pixmaps"]
OVERLAY = Path(__file__).resolve().parents[2] / "overlay"
SRC = Path(__file__).resolve().parents[2] / "src"


@pytest.fixture(scope="module")
def known(rootfs):
    """The names of all icons there are. A link that points nowhere is not one."""
    return {p.name.rsplit(".", 1)[0] for folder in SHARE for p in (rootfs / folder).rglob("*.*") if p.suffix in (".svg", ".png", ".xpm") and p.exists()}


def icon_of(entry: Path) -> str:
    found = re.search(r"^Icon=(.*)$", entry.read_text(), re.M)
    return found[1] if found else ""


def test_the_system_uses_breeze(rootfs):
    look = (rootfs / "usr/share/plasma/look-and-feel/org.kde.breeze.desktop/contents/defaults").read_text()
    assert "[kdeglobals][Icons]\nTheme=breeze\n" in look
    assert not (rootfs / "usr/share/icons/Bi").exists()


def test_nothing_draws_icons_of_its_own_any_more(rootfs):
    for gone in ("usr/lib/bi-os/bi-icons", "usr/lib/bi-os/bi_icons.py", "usr/lib/bi-os/installer.rcc", "usr/share/bi-os/icon-frames", "usr/lib/systemd/user/bi-icons.path",
                 "etc/systemd/user/plasma-workspace.target.wants/bi-icons.path", "usr/share/plasma/shells/org.kde.plasma.desktop/contents/views/PlainStatusBar.qml"):
        path = rootfs / gone
        assert not path.exists() and not path.is_symlink(), gone
    assert "PlainStatusBar" not in (rootfs / "usr/share/plasma/shells/org.kde.plasma.desktop/contents/views/Panel.qml").read_text()


def test_every_app_in_the_menu_has_an_icon(rootfs, known):
    without = {}
    for entry in (rootfs / "usr/share/applications").glob("*.desktop"):
        local = rootfs / "usr/local/share/applications" / entry.name
        entry = local if local.exists() else entry
        icon = icon_of(entry)
        if not re.search(r"^(NoDisplay|Hidden)=true", entry.read_text(), re.M | re.I) and icon not in known and not (rootfs / icon.lstrip("/")).is_file():
            without[entry.name] = icon
    assert not without


def test_every_icon_that_bi_os_names_is_there(known):
    entries = [e for e in OVERLAY.rglob("*.desktop") if icon_of(e)]
    named = {icon_of(e) for e in entries}
    for file in [*SRC.rglob("*.py"), *SRC.rglob("*.sh"), *(OVERLAY / "usr/lib/bi-os").iterdir()]:
        if file.is_file():
            text = file.read_text(errors="replace")
            named |= set(re.findall(r'fromTheme\("([^"]+)"', text)) | set(re.findall(r'--icon[=" ,]+"?([a-z][a-z-]+)', text))
    assert len(entries) > 15 and len(named) > 20
    assert sorted(named - known) == []


@pytest.mark.parametrize("app", ["chrome", "claude", "docker", "fluxdown", "kvm", "okx", "syncthing", "tailscale", "vscode"])
def test_an_app_that_is_not_installed_yet_shows_its_makers_logo(rootfs, app):
    found = [p for p in (rootfs / "usr/share/icons/hicolor").rglob(f"bi-app-{app}.*")]
    assert len(found) == 1 and not found[0].is_symlink() and found[0].stat().st_size > 400
