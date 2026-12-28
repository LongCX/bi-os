"""Common writing systems and emoji have a font; nothing shows as empty boxes."""
import subprocess

import pytest

SAMPLES = {
    "Chinese, simplified": "简体中文字体显示测试", "Chinese, traditional": "繁體中文字體顯示測試",
    "Japanese": "日本語ひらがなカタカナ", "Korean": "한국어글꼴", "Thai": "ภาษาไทย", "Lao": "ພາສາລາວ", "Khmer": "ភាសាខ្មែរ",
    "Burmese": "မြန်မာဘာသာ", "Hindi": "हिन्दी", "Bengali": "বাংলা", "Tamil": "தமிழ்", "Arabic": "العربية", "Hebrew": "עברית",
    "Russian": "Русский", "Greek": "Ελληνικά", "Armenian": "Հայերեն", "Georgian": "ქართული", "Amharic": "አማርኛ",
    "Symbols": "₫€¥₹←→⇒✓✗★☑∑√∞≠≤≥αβγ①②③■●▲♠♥♪℃№™",
}
EMOJI = "😀😂🥰🤔👍🙏🎉🔥❤🚀🇻👨🦰🏽🫶🫠🐸🍜⚽🏠"


@pytest.fixture(scope="module")
def fonts(rootfs):
    """Every (family, characters it has) in the image."""
    out = subprocess.run(["chroot", str(rootfs), "fc-list", "--format", "%{family[0]}\t%{color}\t%{charset}\n"],
                         capture_output=True, text=True, check=True).stdout
    found = []
    for line in out.splitlines():
        family, color, charset = line.split("\t")
        ranges = [[int(x, 16) for x in part.split("-")] for part in charset.split()]
        found.append((family, color == "True", lambda c, r=ranges: any(a[0] <= ord(c) <= a[-1] for a in r)))
    return found


@pytest.mark.parametrize("script", SAMPLES)
def test_script_has_a_font(fonts, script):
    missing = [c for c in SAMPLES[script] if not any(has(c) for _, _, has in fonts)]
    assert not missing


def test_emoji_are_in_colour(fonts):
    colour = [has for _, is_colour, has in fonts if is_colour]
    assert colour and not [c for c in EMOJI if not any(has(c) for has in colour)]


@pytest.mark.parametrize("asked, given", [
    ("Segoe UI", "Inter"), ("Aptos", "Inter"), ("Tahoma", "Verdana"), ("Consolas", "JetBrains Mono"),
    ("Calibri", "Carlito"), ("Cambria", "Caladea"), ("Segoe UI Emoji", "Noto Color Emoji"),
])
def test_windows_fonts_that_are_missing_have_a_close_stand_in(rootfs, asked, given):
    # If the owner added the real font, that one is used and the stand-in does not matter.
    got = subprocess.run(["chroot", str(rootfs), "fc-match", "-f", "%{family}", asked], capture_output=True, text=True).stdout
    assert {asked, given} & set(got.split(","))


def test_onlyoffice_has_emoji_it_can_draw(rootfs):
    # ONLYOFFICE draws outlines only, so the colour font shows as empty boxes there.
    # The file sits in its own font folder, where no other program finds it.
    charset = subprocess.run(["chroot", str(rootfs), "fc-query", "-f", "%{charset}",
                              "/opt/onlyoffice/desktopeditors/fonts/NotoEmoji-Regular.ttf"], capture_output=True, text=True).stdout
    ranges = [[int(x, 16) for x in part.split("-")] for part in charset.split()]
    assert not [c for c in EMOJI if not any(r[0] <= ord(c) <= r[-1] for r in ranges)]
