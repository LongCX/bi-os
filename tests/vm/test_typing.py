"""Type Vietnamese on a real keyboard path and read back what each app received."""
import re
import time

import pytest

from harness import SPEED, VM

KEYS = "Tieengs Vieetj raats ddepj, nguwowif Vieetj Nam."
TEXT = "Tiếng Việt rất đẹp, người Việt Nam."


@pytest.fixture(scope="module")
def vm(stick):
    with VM(usb=stick, ram_mb=7424) as vm:
        vm.wait_up()
        vm.wait_desktop()
        vm.until("pgrep -u bi -x fcitx5", 60)
        vm.steady()
        vm.run("sleep 60")  # the first minute is busy without KVM
        yield vm


def test_ngo_sen_kept_its_settings(vm):
    conf = vm.run("cat /home/bi/.config/fcitx5/conf/ngosen.conf")
    assert "0=Control+Shift_L" in conf and "Mode=Sen" in conf and "FixTypos=False" in conf and "VietnameseOn=True" in conf


def test_text_editor(vm):
    vm.user("touch /home/bi/typed.txt")  # or it asks whether to make the file, and the first keys answer that
    vm.user("systemd-run --user --quiet --collect --unit=t-editor notesharp /home/bi/typed.txt")
    vm.wait_active("notesharp")
    vm.type(KEYS)
    vm.keys("ctrl-shift", delay=1)  # to English
    vm.type(" vieetj")
    vm.keys("ctrl-s", delay=2)
    vm.until("test -s /home/bi/typed.txt", 20)
    assert vm.run("cat /home/bi/typed.txt") == f"{TEXT} vieetj"
    # And back. Without the saving in between, Ngó Sen would take it that Vietnamese was
    # meant all along, and mend the word.
    vm.keys("ctrl-shift", delay=1)
    vm.type(" ddos")
    vm.screenshot(vm.dir.parent / "bi-editor.png")
    vm.keys("ctrl-s", delay=2)
    vm.until("grep -q đó /home/bi/typed.txt", 20)
    assert vm.run("cat /home/bi/typed.txt") == f"{TEXT} vieetj đó"
    vm.user("systemctl --user stop t-editor")


def test_terminal(vm):
    vm.keys("ctrl-alt-t", delay=1)  # the shortcut works as well
    vm.until("pgrep -u bi -x foot", 60)
    vm.run("sleep 20")
    # Commands are typed as they are: this is not "tê".
    vm.type("tee /home/bi/terminal.txt > /dev/null\n")
    vm.keys("ctrl-shift", delay=1)  # to Vietnamese, for the terminal only
    vm.type(KEYS + "\n")
    vm.run("sleep 5")
    vm.screenshot(vm.dir.parent / "bi-terminal.png")
    vm.keys("ctrl-d", delay=2)
    vm.until("test -s /home/bi/terminal.txt", 20)
    assert vm.run("cat /home/bi/terminal.txt") == TEXT
    vm.run("pkill -x foot")


def test_brave(vm):
    page = ("<textarea id=t autofocus style='width:90%;height:50%;font-size:30px'></textarea>"
            "<script>t.oninput=()=>document.title='['+t.value+']'</script>")
    vm.run("cat > /tmp/page.html; chmod 644 /tmp/page.html", stdin="<meta charset=utf-8>" + page)
    vm.user("systemd-run --user --quiet --collect --unit=t-brave brave-browser --no-first-run --user-data-dir=/tmp/b "
            "--remote-debugging-port=9333 --app=file:///tmp/page.html")
    vm.until("curl -s http://127.0.0.1:9333/json | grep -q page.html", 90, "Brave")
    vm.run("sleep 60")
    vm.type(KEYS)
    vm.run("sleep 10")
    vm.screenshot(vm.dir.parent / "bi-brave.png")
    title = re.search(r'"title": "\[(.*?)\]"', vm.run("curl -s http://127.0.0.1:9333/json"))
    assert title and title[1] == TEXT
    vm.user("systemctl --user stop t-brave")


@pytest.mark.skipif(SPEED > 1, reason="too slow without KVM; tests/image/test_office.py covers the typing")
def test_onlyoffice(vm):
    vm.user("systemd-run --user --quiet --collect --unit=t-office onlyoffice-desktopeditors --new:word")
    vm.until("pgrep -u bi -f editors_helper", 90, "OnlyOffice")
    vm.run("sleep 60")
    vm.run("sleep 60")
    vm.type(KEYS)
    vm.run("sleep 15")
    vm.screenshot(vm.dir.parent / "bi-office.png")
    # Copy what was typed, which gives the text itself rather than a picture of it.
    vm.keys("ctrl-a", "ctrl-c", delay=2)
    vm.run("sleep 5")
    vm.user("kwriteconfig6 --notify --file bi-privacy/settings --group Clipboard --key Ask false")  # for this reader
    vm.run("sleep 3")
    clipboard = vm.user("wl-paste --no-newline")
    vm.user("kwriteconfig6 --notify --file bi-privacy/settings --group Clipboard --key Ask true")
    assert clipboard.strip() == TEXT


def test_passwords_are_typed_as_they_are(vm):
    vm.user("systemd-run --user --quiet --collect --unit=t-password bash -c 'kdialog --password test > /tmp/typed-password'")
    vm.until("pgrep -u bi -x kdialog", 30)
    vm.run("sleep 20")
    vm.type("tieengs vieetj ddos\n")
    vm.until("test -s /tmp/typed-password", 10)
    assert vm.run("cat /tmp/typed-password") == "tieengs vieetj ddos"


@pytest.mark.parametrize("search", ["alt-f1", "alt-spc"])
def test_the_search_for_programs_takes_letters_as_they_are(vm, search):
    """In Telex "fluxdown" becomes "flũdown", which no program is called. The menu, and KRunner."""
    vm.keys(search)
    time.sleep(5 * SPEED)
    vm.type("fluxdown")
    time.sleep(2 * SPEED)
    vm.keys("ret")
    assert vm.window("FluxDown", 20), "the search did not find it"
    vm.keys("esc")
