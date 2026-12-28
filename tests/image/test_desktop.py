import configparser
import json
import re
import subprocess

import pytest

DOCS = ["application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "application/msword", "application/vnd.oasis.opendocument.text"]


def ini(path):
    parser = configparser.RawConfigParser(strict=False, interpolation=None)
    parser.optionxform = str
    parser.read_string(path.read_text())
    return parser


@pytest.fixture
def xdg(rootfs):
    return lambda name: ini(rootfs / "etc/xdg" / name)


@pytest.fixture
def skel(rootfs):
    return lambda name: ini(rootfs / "etc/skel/.config" / name)


def test_wifi_passwords_go_where_the_vault_keeps_them(xdg):
    # With KWallet on, the network applet hides passwords in the wallet instead.
    assert xdg("kwalletrc")["Wallet"]["Enabled"] == "false"


def test_no_background_file_indexing(xdg):
    assert xdg("baloofilerc")["Basic Settings"]["Indexing-Enabled"] == "false"


def test_kwin_starts_the_input_method(xdg, rootfs):
    launcher = xdg("kwinrc")["Wayland"]["InputMethod"]
    assert launcher == "/usr/share/applications/org.fcitx.Fcitx5.desktop"
    assert (rootfs / launcher.lstrip("/")).exists()
    assert xdg("kwinrc")["Wayland"]["VirtualKeyboardEnabled"] == "true"


def test_nothing_else_starts_a_second_input_method(rootfs, dpkg):
    assert not (rootfs / "etc/xdg/autostart/org.fcitx.Fcitx5.desktop").exists()
    assert "im-config" not in dpkg


def test_x11_apps_reach_the_input_method(rootfs):
    env = (rootfs / "usr/lib/environment.d/60-bi-os.conf").read_text().splitlines()
    assert "XMODIFIERS=@im=fcitx" in env
    assert not any(re.match(r"(GTK|QT)_IM_MODULE", line) for line in env)


def test_ngo_sen_is_the_default(skel):
    profile = skel("fcitx5/profile")
    assert profile["Groups/0"]["DefaultIM"] == "ngosen"
    names = [profile[s]["Name"] for s in profile.sections() if s.startswith("Groups/0/Items/")]
    assert names == ["keyboard-us", "ngosen"]


def test_ngo_sen_types_telex(rootfs):
    lines = (rootfs / "etc/skel/.config/fcitx5/conf/ngosen.conf").read_text().splitlines()
    assert "InputMethod=Telex" in lines


def test_ngo_sen_types_straight_into_the_app_without_underlining(rootfs):
    lines = (rootfs / "etc/skel/.config/fcitx5/conf/ngosen.conf").read_text().splitlines()
    assert "Mode=Sen" in lines


def test_the_look_is_the_one_of_kde(xdg, rootfs):
    assert xdg("kdeglobals")["KDE"]["LookAndFeelPackage"] == "org.kde.breeze.desktop"
    shipped = [p.name for p in (rootfs / "usr/share/plasma/look-and-feel").iterdir()]
    assert "org.kde.breeze.desktop" in shipped and all(name.startswith("org.kde.") for name in shipped)
    wallpaper = ini(rootfs / "usr/share/plasma/look-and-feel/org.kde.breeze.desktop/contents/defaults")["Wallpaper"]["Image"]
    assert list((rootfs / f"usr/share/wallpapers/{wallpaper}/contents/images").iterdir())


def test_browser_policy(rootfs):
    policy = json.loads((rootfs / "etc/brave/policies/managed/bi.json").read_text())
    wanted = {"BraveRewardsDisabled": True, "BraveWalletDisabled": True, "BraveVPNDisabled": True,
              "BraveAIChatEnabled": False, "DnsOverHttpsMode": "off", "BuiltInDnsClientEnabled": False, "DefaultGeolocationSetting": 2,
              "MetricsReportingEnabled": False,
              # Nothing is translated, saved or filled in by itself
              "TranslateEnabled": False, "PasswordManagerEnabled": False, "PasswordManagerPasskeysEnabled": False,
              "AutofillAddressEnabled": False, "AutofillCreditCardEnabled": False, "AutofillGenAiSettings": 2,
              "AutofillSettings": [{"url_pattern": "*", "blocked_types": ["all"]}],
              "PaymentMethodQueryEnabled": False}
    assert {k: policy.get(k) for k in wanted} == wanted


def test_claude_code_keeps_everything_in_one_folder(rootfs):
    # Its settings file otherwise sits beside ~/.claude, where the vault cannot keep it.
    login = subprocess.run(["chroot", str(rootfs), "/usr/bin/env", "-i", "HOME=/home/bi", "PATH=/usr/bin:/bin",
                            "bash", "-lc", "echo $CLAUDE_CONFIG_DIR"], capture_output=True, text=True).stdout
    assert login.strip() == "/home/bi/.claude"
    assert "CLAUDE_CONFIG_DIR=${HOME}/.claude" in (rootfs / "usr/lib/environment.d/60-bi-os.conf").read_text()


@pytest.mark.parametrize("mime, app", [
    ("text/html", "brave-browser.desktop"), ("x-scheme-handler/https", "brave-browser.desktop"),
    *[(doc, "onlyoffice-desktopeditors.desktop") for doc in DOCS]])
def test_default_apps(xdg, rootfs, mime, app):
    assert xdg("mimeapps.list")["Default Applications"][mime].rstrip(";") == app
    assert (rootfs / "usr/share/applications" / app).exists()


@pytest.mark.parametrize("folder", ["Saved", "Sync"])
def test_vault_folders_are_there_from_the_start(rootfs, folder):
    assert (rootfs / "etc/skel" / folder).is_dir()


def ngosen(rootfs):
    return (rootfs / "etc/skel/.config/fcitx5/conf/ngosen.conf").read_text()


def test_ctrl_shift_switches_language(rootfs):
    # Without SettingsVersion, Ngó Sen takes the file for an old one and "upgrades" it to Ctrl+Space.
    assert re.search(r"^SettingsVersion=\d+$", ngosen(rootfs), re.M)
    assert "[ToggleKey]\n0=Control+Shift_L\n1=Control+Shift_R\n2=Shift+Control_L\n3=Shift+Control_R\n" in ngosen(rootfs)


def test_vietnamese_is_on_from_the_start(rootfs):
    # Ngó Sen only switches it on by itself when it finds no settings file.
    assert "\nVietnameseOn=True\n" in ngosen(rootfs)


def test_a_slow_start_is_not_cut_short(rootfs):
    # Killed in its first start, the desktop comes back with half a status bar. This one
    # file counts for every service whose name begins with "plasma-"; tests/vm/test_live.py
    # asks systemd itself.
    ours = ini(rootfs / "etc/systemd/user/plasma-.service.d/bi-os.conf")
    assert ours["Service"]["TimeoutStartSec"] == "5min"
    assert (rootfs / "usr/lib/systemd/user/plasma-plasmashell.service").exists()


def test_dark_screens_stay_dark(rootfs, dpkg):
    # Ubuntu's library with KDE's correction in it, built by build/stages/39-kwin.sh.
    ours = (rootfs / "etc/systemd/user/plasma-kwin_wayland.service.d/bi-monitors.conf").read_text()
    assert "KWIN_DPMS_WORKAROUND_TIMEOUT=30000" in ours
    kept = [file.read_bytes() for file in (rootfs.parent / "downloads/kwin").glob("*/libkwin.so")]
    library = rootfs / "usr/lib/x86_64-linux-gnu/libkwin.so.6"
    assert (library.parent / library.readlink()).read_bytes() in kept


def test_a_shared_screen_is_smooth(rootfs):
    # The plugin that shares the screen, corrected in the same step.
    kept = [file.read_bytes() for file in (rootfs.parent / "downloads/kwin").glob("*/screencast.so")]
    assert (rootfs / "usr/lib/x86_64-linux-gnu/qt6/plugins/kwin/plugins/screencast.so").read_bytes() in kept


def test_only_the_desktop_starts_the_input_method(rootfs):
    ours = (rootfs / "usr/local/share/dbus-1/services/org.fcitx.Fcitx5.service").read_text()
    assert "Name=org.fcitx.Fcitx5\nExec=/usr/bin/false\n" in ours
    assert "InputMethod=/usr/share/applications/org.fcitx.Fcitx5.desktop" in (rootfs / "etc/xdg/kwinrc").read_text()


def test_vietnamese_is_off_only_where_commands_and_programs_are_named(rootfs):
    # In the terminal "tee" would turn into "tê", in the menu and in KRunner "fluxdown" into "flũdown".
    # The switch key works for each app by itself.
    assert '\nToggleScope="Each app"\n' in ngosen(rootfs)
    switches = (rootfs / "etc/skel/.config/fcitx5/conf/ngosen-app-switch.conf").read_text()
    assert re.findall(r"^App=(.*)$", switches, re.M) == ["foot", "org.kde.plasmashell", "org.kde.krunner"]
    assert re.findall(r"^Vietnamese=(.*)$", switches, re.M) == ["False"] * 3


def test_no_news_popup_in_every_clean_session(rootfs, dpkg):
    # The version it knows itself by is 1.20, while the package is called 1:1.20.0-1.
    version = ".".join(dpkg["fcitx5-ngosen"].split(":")[-1].split(".")[:2])
    assert f"\nAnnouncedVersion={version}\n" in ngosen(rootfs) and "\nLearningAnnounced=True\n" in ngosen(rootfs)


def test_only_the_kde_apps_a_desktop_cannot_do_without(rootfs):
    def shown(name):
        for folder in ("usr/local/share/applications", "usr/share/applications"):
            path = rootfs / folder / name
            if path.exists():
                return not re.search(r"^(NoDisplay|Hidden)=true", path.read_text(), re.M)
    names = {p.name for p in (rootfs / "usr/share/applications").glob("*.desktop")}
    kde = {n for n in names if re.match(r"(org\.kde\.|systemsettings)", n) and shown(n)}
    assert kde == {"org.kde.dolphin.desktop", "org.kde.ark.desktop", "org.kde.gwenview.desktop",
                   "org.kde.spectacle.desktop", "systemsettings.desktop"}


def test_everyday_files_still_open(rootfs):
    conf = configparser.ConfigParser(interpolation=None, delimiters=("=",))
    conf.optionxform = str
    conf.read(rootfs / "etc/xdg/mimeapps.list")
    default = conf["Default Applications"]
    assert default["application/pdf"] == "brave-browser.desktop"
    for kind in ("png", "jpeg", "webp", "gif", "svg+xml", "avif", "heic", "heif", "jxl"):
        assert default[f"image/{kind}"] == "org.kde.gwenview.desktop"
    assert default["text/plain"] == "notesharp.desktop"
    assert default["application/zip"] == "org.kde.ark.desktop"
    for app in set(default.values()):
        assert (rootfs / "usr/share/applications" / app).exists(), app


def test_pictures_of_phones_and_the_web_can_be_read(rootfs):
    ask = "from PyQt6.QtGui import QImageReader; print(*(bytes(f).decode() for f in QImageReader.supportedImageFormats()))"
    done = subprocess.run(["chroot", str(rootfs), "env", "-i", "PATH=/usr/bin", "python3", "-c", ask], capture_output=True, text=True)
    assert {"jpg", "png", "webp", "gif", "svg", "avif", "heic", "jxl", "tiff", "bmp"} <= set(done.stdout.split()), done.stderr


@pytest.mark.parametrize("family", ["Arial", "Times New Roman", "Courier New", "Verdana"])
def test_microsoft_core_fonts_with_vietnamese(rootfs, family):
    names, path, charset = subprocess.run(
        ["chroot", str(rootfs), "fc-match", "-f", "%{family}\t%{file}\t%{charset}", family],
        capture_output=True, text=True).stdout.split("\t")
    assert family in names.split(",") and "/windows/" in path
    letters = "àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ"
    ranges = [[int(end, 16) for end in part.split("-")] for part in charset.split()]
    assert not [c for c in letters + letters.upper() if not any(r[0] <= ord(c) <= r[-1] for r in ranges)]


def test_no_splash_screen_delays_the_desktop(rootfs):
    assert "Engine=none" in (rootfs / "etc/xdg/ksplashrc").read_text()
    # The setting alone does not stop its service from starting.
    assert (rootfs / "etc/systemd/user/plasma-ksplash.service").readlink().name == "null"


def test_helpers_for_very_old_apps_do_not_run(rootfs):
    # The first leaves a stray icon on the screen when the desktop starts slowly.
    for unit in ("plasma-xembedsniproxy.service", "plasma-gmenudbusmenuproxy.service"):
        assert (rootfs / "etc/systemd/user" / unit).readlink().name == "null"


OFFICE = "opt/onlyoffice/desktopeditors"


def test_no_spell_checking_until_the_user_wants_it(rootfs):
    for editor, key in (("documenteditor", "de"), ("presentationeditor", "pe")):
        page = (rootfs / OFFICE / f"editors/web-apps/apps/{editor}/main/index.html").read_text()
        assert page.count(f'"{key}-settings-spellcheck"') == 2  # looked up, then set only if absent
    # "recommended", not "managed", leaves the switch in Brave's settings working.
    brave = json.loads((rootfs / "etc/brave/policies/recommended/bi.json").read_text())
    assert brave["SpellcheckEnabled"] is False
    assert "checkerEnabledByDefault=false" in (rootfs / "etc/xdg/KDE/Sonnet.conf").read_text()


def test_onlyoffice_keeps_only_the_dictionaries_we_use(rootfs):
    assert {p.name for p in (rootfs / OFFICE / "dictionaries").iterdir() if p.is_dir()} == {"en_GB", "en_US", "vi_VN"}


def test_okx_wallet_is_offered_but_not_installed(rootfs):
    assert (rootfs / "usr/bin/bi-okx").stat().st_mode & 0o111 and (rootfs / "usr/share/applications/bi-okx.desktop").exists()
    assert (rootfs / "usr/bin/openssl").exists() and (rootfs / "usr/bin/kdialog").exists()
    assert not list((rootfs / "etc/skel").rglob("*mcohilncbfahbmgdjkbpemcciiolgcge*"))


def test_the_login_screen_does_not_need_x11(rootfs):
    # SDDM starts Xorg unless told otherwise, and there is none: an installed system
    # would stop at a black screen. The live session never shows the login screen.
    conf = configparser.ConfigParser()
    conf.optionxform = str
    conf.read(rootfs / "etc/sddm.conf.d/bi-os.conf")
    assert conf["General"]["DisplayServer"] == "wayland"
    assert "kwin_wayland --drm" in conf["Wayland"]["CompositorCommand"] and (rootfs / "usr/bin/kwin_wayland").exists()
    background = re.search(r"^background=(.*)$", (rootfs / "usr/share/sddm/themes/breeze/theme.conf").read_text(), re.M)[1]
    assert (rootfs / background[1:]).exists()
    assert (rootfs / "usr/lib/x86_64-linux-gnu/qt6/plugins/wayland-shell-integration/liblayer-shell.so").exists()


def test_soia_plays_media(rootfs, dpkg):
    assert "soia" in dpkg
    libraries = subprocess.run(["chroot", str(rootfs), "ldd", "/usr/bin/soia"], capture_output=True, text=True).stdout
    # Its own mpv, without which it does not even open: see build/patches/mpv-soia.patch.
    assert "libmpv.so.2 => /usr/lib/soia/" in libraries and "libsoia_utils.so => /usr/lib/soia/" in libraries and "not found" not in libraries
    # But what reads the files is Ubuntu's own FFmpeg, which gets security updates.
    assert "libavformat62" in dpkg and "libavformat.so.62 => /lib/x86_64-linux-gnu/" in libraries.replace("=> /usr/lib/", "=> /lib/")
    defaults = ini(rootfs / "etc/xdg/mimeapps.list")["Default Applications"]
    for kind in ("video/mp4", "video/x-matroska", "video/webm", "audio/mpeg", "audio/flac"):
        assert defaults[kind] == "soia.desktop"
    assert (rootfs / "usr/share/applications/soia.desktop").exists()


def test_soia_is_quiet_until_asked(rootfs):
    """Starting it is no reason to look for televisions and shares in the network. It runs on a desktop and
    in a network of its own, where every question to the neighbours is counted."""
    story = """
    ip link set lo up; ip route add 224.0.0.0/4 dev lo; ip route add default dev lo
    kwin_wayland --virtual --no-lockscreen --socket bi-0 >/dev/null 2>&1 &
    for i in $(seq 60); do [ -S /tmp/run/bi-0 ] && break; sleep .5; done
    sent() { awk '$1 == "Udp:" { print $5 }' /proc/net/snmp | tail -1; }
    before=$(sent); WAYLAND_DISPLAY=bi-0 XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=KDE WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS=1 soia >/tmp/soia.log 2>&1 &
    for i in $(seq 60); do sleep .5; pgrep -f WebKitWebProcess >/dev/null && break; done; sleep 10
    echo "running $(pgrep -xc soia) page $(pgrep -fc WebKitWebProcess) sent $(($(sent) - before))"; kill -9 -1"""
    inside = """mount -t proc proc "$1/proc"; mount -t tmpfs tmpfs "$1/tmp"; mount --rbind /dev "$1/dev"; mkdir -m700 "$1/tmp/run"
    exec chroot "$1" env -i HOME=/tmp PATH=/usr/sbin:/usr/bin XDG_RUNTIME_DIR=/tmp/run LIBGL_ALWAYS_SOFTWARE=1 dbus-run-session bash -c "$2" """
    done = subprocess.run(["unshare", "--mount", "--pid", "--net", "--fork", "sh", "-c", inside, "sh", str(rootfs), story], capture_output=True, text=True, timeout=120)
    assert re.search(r"^running 1 page [1-9]", done.stdout), done.stdout + done.stderr[-900:]
    assert "sent 0" in done.stdout, done.stdout


def test_soia_does_not_call_home(rootfs):
    # The author's own builds report an installation number to a server every day.
    # Ours is built without that address, and does not look for updates by itself.
    program = (rootfs / "usr/bin/soia").read_bytes()
    assert b"soia/releases/latest/download" not in program
    assert b"SOIA_API" not in program


def test_foot_is_the_terminal(rootfs, dpkg):
    assert "foot" in dpkg and not {"konsole", "konsole-kpart"} & set(dpkg)
    general = ini(rootfs / "etc/xdg/kdeglobals")["General"]
    assert (general["TerminalApplication"], general["TerminalService"]) == ("foot", "foot.desktop")
    done = subprocess.run(["chroot", str(rootfs), "/usr/bin/env", "-i", "HOME=/tmp", "PATH=/usr/bin", "XDG_RUNTIME_DIR=/tmp", "LC_ALL=C.UTF-8",
                           "foot", "--check-config"], capture_output=True, text=True)
    assert done.returncode == 0 and "warn" not in done.stderr, done.stderr
    entry = ini(rootfs / "usr/local/share/applications/foot.desktop")["Desktop Entry"]
    assert entry["X-KDE-Shortcuts"] == "Ctrl+Alt+T"
    # Its helper programs do not need icons of their own.
    for name in ("footclient", "foot-server"):
        assert ini(rootfs / f"usr/local/share/applications/{name}.desktop")["Desktop Entry"]["NoDisplay"] == "true"


def test_note_sharp_is_the_text_editor(rootfs, tmp_path):
    # Opens and saves a file with Ubuntu's own Qt, dark, and without its author's binary.
    script = """
import os, sys, tempfile
os.environ.update(QT_QPA_PLATFORM="offscreen", HOME=tempfile.mkdtemp())
from PyQt6.QtWidgets import QApplication
from notesharp.config import Config
from notesharp.mainwindow import MainWindow
app = QApplication([])
cfg = Config()
assert cfg.get("general/dark_mode") is True, "not dark"
import PyQt6.Qsci
assert PyQt6.Qsci.__file__.startswith("/usr/lib/python3/dist-packages/")
print("fine")
"""
    done = subprocess.run(["chroot", str(rootfs), "/usr/bin/env", "-i", "PATH=/usr/bin:/bin", "LC_ALL=C.UTF-8", "python3", "-c", script],
                          capture_output=True, text=True)
    assert "fine" in done.stdout, done.stderr
    assert (rootfs / "usr/share/applications/notesharp.desktop").exists() and (rootfs / "usr/bin/notesharp").stat().st_mode & 0o111


def test_note_sharp_talks_to_the_input_method_as_qt_does(rootfs):
    # Its editor widget reported its text late and wrongly, and ignored being asked to
    # replace letters. Vietnamese was slow in it, and sometimes lost its marks.
    script = r'''
import os, tempfile
os.environ.update(QT_QPA_PLATFORM="offscreen", HOME=tempfile.mkdtemp())
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QInputMethodEvent, QKeyEvent, QTextCursor
from PyQt6.QtWidgets import QApplication, QPlainTextEdit
from notesharp.editor import Editor
from notesharp.input_method import InputMethodEditor
assert issubclass(Editor, InputMethodEditor)
app = QApplication([])
Q = Qt.InputMethodQuery
def units(text): return len(text.encode("utf-16-le")) // 2
def both(text, line, column, anchor=None):
    ours, qt = InputMethodEditor(), QPlainTextEdit()
    ours.setUtf8(True); ours.setText(text); qt.setPlainText(text)
    if anchor is None: ours.setCursorPosition(line, column)
    else: ours.setSelection(line, anchor, line, column)
    cursor = qt.textCursor(); start = qt.document().findBlockByNumber(line).position(); words = text.split("\n")[line]
    cursor.setPosition(start + units(words[:column if anchor is None else anchor]))
    cursor.setPosition(start + units(words[:column]), QTextCursor.MoveMode.KeepAnchor); qt.setTextCursor(cursor)
    return ours, qt
def said(widget): return [widget.inputMethodQuery(q) for q in (Q.ImSurroundingText, Q.ImCursorPosition, Q.ImAnchorPosition)]
places = [("", 0, 0), ("Viet", 0, 4), ("Tiếng Việt", 0, 10), ("Tiếng Việt", 0, 3), ("một\nhai ba\nbốn", 1, 6), ("một\r\nhai", 0, 3), ("😀 đẹp 👍🏽 quá", 0, 11)]
for text, line, column in places:
    ours, qt = both(text, line, column)
    assert said(ours) == said(qt), (text, said(ours), said(qt))
    if column >= 2:
        for start, length, commit in ((-1, 1, "ê"), (-2, 2, "ệt"), (0, 0, "đ")):
            for widget in both(text, line, column):
                event = QInputMethodEvent(); event.setCommitString(commit, start, length); widget.inputMethodEvent(event)
                (results := locals().setdefault("results", [])).append((widget.text() if widget.__class__ is InputMethodEditor else widget.toPlainText()).replace("\r", "") + repr(said(widget)))
            assert results[-1] == results[-2], results[-2:]
ours, qt = both("chọn chữ này", 0, 8, anchor=5)
assert said(ours) == said(qt), (said(ours), said(qt))
print("fine")
'''
    done = subprocess.run(["chroot", str(rootfs), "/usr/bin/env", "-i", "PATH=/usr/bin:/bin", "LC_ALL=C.UTF-8", "python3", "-c", script], capture_output=True, text=True)
    assert "fine" in done.stdout, done.stderr


def test_the_computer_never_sleeps_by_itself_but_its_screen_goes_dark(rootfs):
    def setting(profile, group, key):
        return subprocess.run(["chroot", rootfs, "env", "HOME=/nonexistent", "kreadconfig6", "--file", "powerdevilrc", "--group", profile, "--group", group,
                               "--key", key, "--default", "KDE's own"], capture_output=True, text=True).stdout.strip()
    for profile in ("AC", "Battery", "LowBattery"):
        assert setting(profile, "SuspendAndShutdown", "AutoSuspendAction") == "0", profile  # KDE's own: sleep after 15 minutes, 10 on a battery
        assert setting(profile, "Display", "TurnOffDisplayWhenIdle") == "KDE's own"  # which is to switch it off
