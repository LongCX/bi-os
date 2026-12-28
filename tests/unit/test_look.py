"""bi-os looks as KDE makes it, and its own windows go along with what the user chooses there."""
import re
from pathlib import Path

import pytest

from bi_look import Look

TOP = Path(__file__).resolve().parents[2]
LIGHT = "[Colors:Window]\nBackgroundNormal=239,240,241\nForegroundNormal=35,38,41\n"
DARK = "[Colors:Window]\nBackgroundNormal=32,35,38\nForegroundNormal=252,252,252\n"


@pytest.fixture
def places(tmp_path):
    schemes, config = tmp_path / "schemes", tmp_path / "config"
    schemes.mkdir()
    (config / "kdedefaults").mkdir(parents=True)
    (schemes / "BreezeLight.colors").write_text(LIGHT)
    (schemes / "BreezeDark.colors").write_text(DARK)
    return config, schemes


def test_it_starts_light(places):
    look = Look(*places)
    assert look.colour("Window", "BackgroundNormal") == (239, 240, 241) and look.icons() == "breeze"


@pytest.mark.parametrize("file", ["kdeglobals", "kdedefaults/kdeglobals"])
def test_it_follows_the_scheme_that_was_chosen(places, file):
    (places[0] / file).write_text("[General]\nColorScheme=BreezeDark\n[Icons]\nTheme=breeze-dark\n")
    look = Look(*places)
    assert look.colour("Window", "BackgroundNormal") == (32, 35, 38) and look.icons() == "breeze-dark"


def test_colours_that_were_changed_by_hand_count(places):
    (places[0] / "kdeglobals").write_text("[Colors:Window]\nBackgroundNormal=1,2,3\n")
    assert Look(*places).colour("Window", "BackgroundNormal") == (1, 2, 3)


@pytest.mark.parametrize("text", ["[General]\nColorScheme=../../etc/passwd\n", "[General]\nColorScheme=Gone\n", "\x00[", "[Colors:Window]\nBackgroundNormal=red\n"])
def test_nonsense_does_not_stop_a_window(places, text):
    (places[0] / "kdeglobals").write_text(text)
    assert Look(*places).colour("Window", "BackgroundNormal") == (239, 240, 241)


def test_no_window_brings_colours_that_only_go_with_a_dark_one():
    for file in (TOP / "src").rglob("*.py"):
        text = file.read_text()
        assert "breeze-dark" not in text, file
        assert not re.search(r"#[0-9a-fA-F]{6}\b", re.sub(r"(?m)^COLOURS = .*$", "", text)), file


def test_nothing_is_left_of_the_look_that_bi_os_had():
    names = [str(p.relative_to(TOP)) for p in (TOP / "overlay").rglob("*")]
    left = [n for n in names if re.search(r"org\.bi\.dark|BiDark|/glass|aurorae|plymouth|sddm/themes|wallpapers|desktoptheme|bi\.theme|gtk\.css", n)]
    assert left == []
    settings = (TOP / "overlay/etc/xdg/kdeglobals").read_text()
    assert "org.kde.breeze.desktop" in settings
    assert not re.search(r"^font|^kcm_|\[\$i\]", settings, re.M)  # everything can be changed in the settings
    assert "Current=breeze" in (TOP / "overlay/etc/sddm.conf.d/bi-os.conf").read_text()
