"""Who may use the clipboard, the camera and the microphone, and how the user is asked."""
import json
import re
from pathlib import Path

import pytest

from bi_privacy import wording
from bi_privacy.permissions import KINDS, Permissions, Program, running


@pytest.fixture
def store(tmp_path):
    return tmp_path / "permissions.json"


BRAVE = Program(10, 111, "/opt/brave.com/brave/brave", ("/opt/brave.com/brave/brave", "--type=utility"))
SCRIPT = Program(20, 222, "/usr/bin/python3.14", ("python3", "/home/bi/spy.py"))


def test_an_unknown_program_has_to_ask(store):
    assert Permissions(store).look_up(BRAVE, "camera") is None


def test_the_desktop_itself_does_not(store):
    shell = Program(5, 1, "/usr/bin/plasmashell", ("/usr/bin/plasmashell",))
    assert Permissions(store).look_up(shell, "microphone") is True
    assert Permissions(store).look_up(shell, "camera") is None


def test_an_answer_for_always_survives_a_restart_and_covers_one_kind(store):
    Permissions(store).answer(BRAVE, "camera", True, "always")
    later = Permissions(store)
    other = Program(99, 999, BRAVE.path, BRAVE.command)
    assert later.look_up(other, "camera") is True
    assert later.look_up(other, "microphone") is None
    assert store.stat().st_mode & 0o777 == 0o600


def test_an_answer_until_restart_covers_the_program_but_is_not_written_down(store):
    asked = Permissions(store)
    asked.answer(BRAVE, "microphone", False, "session")
    assert asked.look_up(Program(99, 999, BRAVE.path, BRAVE.command), "microphone") is False
    assert Permissions(store).look_up(BRAVE, "microphone") is None


def test_an_answer_for_now_covers_this_run_only(store):
    asked = Permissions(store)
    asked.answer(BRAVE, "camera", True, "run")
    assert asked.look_up(BRAVE, "camera") is True
    assert asked.look_up(Program(10, 555, BRAVE.path, BRAVE.command), "camera") is None  # the number was given out again


@pytest.mark.parametrize("allowed, seconds", [(True, 20), (False, 60)])
def test_an_answer_for_once_holds_just_long_enough(store, allowed, seconds):
    # Many apps give up after a second, so the user has to be able to paste again. And an
    # app that keeps trying must not bring the question back right after a no.
    now = [1000.0]
    asked = Permissions(store, clock=lambda: now[0])
    asked.answer(BRAVE, "clipboard", allowed, "once")
    now[0] += seconds - 1
    assert asked.look_up(BRAVE, "clipboard") is allowed
    assert asked.look_up(Program(11, 1, BRAVE.path, ()), "clipboard") is None
    now[0] += 2
    assert asked.look_up(BRAVE, "clipboard") is None


def test_a_no_that_still_holds_is_mentioned_once(store):
    # The question was missed, the user switches the camera on again, and nothing at all happens.
    now = [1000.0]
    asked = Permissions(store, clock=lambda: now[0])
    asked.answer(BRAVE, "camera", False, "once")
    now[0] += 3
    assert asked.reminder(BRAVE, "camera") is None  # the app itself tries again at once
    now[0] += 17
    assert asked.reminder(BRAVE, "microphone") is None
    assert asked.reminder(BRAVE, "camera") == 40
    assert asked.reminder(BRAVE, "camera") is None  # said once is enough
    now[0] += 41
    asked.answer(BRAVE, "camera", False, "once")
    now[0] += 30
    assert asked.reminder(BRAVE, "camera") == 30
    asked.answer(BRAVE, "camera", False, "session")  # what the user has decided needs no reminder
    asked.answer(BRAVE, "microphone", True, "once")
    now[0] += 10
    assert asked.reminder(BRAVE, "camera") is None and asked.reminder(BRAVE, "microphone") is None


def test_a_script_is_not_its_interpreter(store):
    # Saying yes to one Python script must not say yes to all of them.
    asked = Permissions(store)
    assert {scope for scope, _ in wording.scopes(SCRIPT, "microphone")} == {"run"}
    asked.answer(SCRIPT, "microphone", True, "always")
    assert asked.look_up(SCRIPT, "microphone") is True
    assert asked.look_up(Program(21, 223, SCRIPT.path, ("python3", "/home/bi/other.py")), "microphone") is None
    assert not store.exists()


def test_a_script_that_renames_itself_is_still_a_script(store):
    # A program can overwrite its command line, down to a single word.
    disguised = Program(22, 224, "/usr/bin/python3.14", ("Calendar",))
    assert {scope for scope, _ in wording.scopes(disguised, "microphone")} == {"run"}
    asked = Permissions(store)
    asked.answer(disguised, "camera", True, "always")
    assert asked.look_up(SCRIPT, "camera") is None and not store.exists()


def test_an_old_answer_for_an_interpreter_counts_for_nothing(store):
    store.write_text('{"/usr/bin/python3.14": {"camera": true}}')
    assert Permissions(store).look_up(SCRIPT, "camera") is None
    assert Permissions(store).everything() == []


def test_a_program_that_nobody_can_name_is_asked_about_each_time(store):
    nobody = Program(0, 0, "", ())
    asked = Permissions(store)
    for kind in KINDS:
        assert asked.look_up(nobody, kind) is None
        assert len(wording.scopes(nobody, kind)) == 1
        asked.answer(nobody, kind, True, "always")
        assert asked.look_up(nobody, kind) is None
    assert wording.name_of(nobody, {}) == "An unknown app"
    assert not store.exists()


def test_running_programs_are_read_whatever_they_are_called(tmp_path):
    import subprocess
    import sys
    # The kernel cuts names after 15 bytes, here in the middle of a letter.
    odd = tmp_path / "gọi-video-đẹp"
    odd.symlink_to("/usr/bin/sleep")
    with subprocess.Popen([odd, "5"]) as process:
        # The kernel fills in the command a moment after the program counts as started.
        while not Path(f"/proc/{process.pid}/cmdline").read_bytes():
            pass
        found = running(process.pid, "/usr/bin/sleep")
        assert found and found.start > 0 and found.command[1] == "5"
        process.kill()
    assert running(2 ** 22 + 1, "/usr/bin/sleep") is None
    assert running(0, "") == Program(0, 0, "", ())
    assert sys.version_info


def test_permissions_can_be_listed_and_taken_back(store):
    asked = Permissions(store)
    asked.answer(BRAVE, "camera", True, "always")
    asked.answer(BRAVE, "clipboard", False, "session")
    assert sorted(asked.everything()) == [(BRAVE.path, "camera", True, "always"), (BRAVE.path, "clipboard", False, "session")]
    asked.forget(BRAVE.path, "camera")
    assert asked.look_up(BRAVE, "camera") is None
    assert json.loads(store.read_text()) == {}


def test_a_damaged_file_means_asking_again(store):
    store.write_text('{"/usr/bin/x": {"camera": "perhaps"}, "y": 3')
    assert Permissions(store).look_up(BRAVE, "camera") is None
    store.write_text('{"/opt/brave.com/brave/brave": {"camera": "perhaps", "teleport": true}, "y": 3}')
    assert Permissions(store).everything() == []


@pytest.mark.parametrize("kind", KINDS)
def test_the_question_names_the_app_and_what_it_wants(kind):
    question = wording.question(BRAVE, "Brave", kind)
    assert question.title.startswith("Brave wants to ")
    assert question.hint and question.level in ("careful", "fine")


def test_what_a_program_calls_itself_is_never_markup():
    odd = Program(1, 1, "/tmp/<b>x</b>\n", ("a\u202eb", "<script>"))
    question = wording.question(odd, wording.name_of(odd, {}), "camera")
    assert not set("<>\n\u202e") & set(question.title + question.source)


def test_a_script_is_shown_by_its_own_name():
    assert wording.name_of(SCRIPT, {}) == "spy.py"
    assert wording.name_of(BRAVE, {}) == "Brave"
    assert wording.name_of(Program(1, 1, "/usr/bin/zoom", ()), {"/usr/bin/zoom": ("Zoom Workplace", "zoom")}) == "Zoom Workplace"


# --- remote desktop -----------------------------------------------------------------------
RDP = Program(9, 9, "/usr/bin/lamco-rdp-server", ("/usr/bin/lamco-rdp-server", "--dbus-service"))


def test_remote_desktop_sends_the_sound_without_a_question_and_nothing_else(tmp_path):
    # Whoever connects, before any password, would bring the question up on this screen.
    answers = Permissions(tmp_path / "answers.json")
    assert answers.look_up(RDP, "sound") is True
    assert [answers.look_up(RDP, kind) for kind in ("clipboard", "microphone", "camera")] == [None] * 3


def test_remote_desktop_is_called_by_its_name():
    from bi_privacy import wording
    assert wording.name_of(RDP, {}) == "Remote desktop" and wording.icon_of(RDP, {}) == "krfb"
    asked = wording.question(RDP, "Remote desktop", "clipboard")
    assert asked.title == "Remote desktop wants to read what you copied" and "connected" in asked.hint


# --- a shared screen ------------------------------------------------------------------------
def test_a_shared_screen_goes_to_whom_the_user_chose_and_to_nobody_else(tmp_path):
    """The portal connects the app that was chosen, so its picture is asked for by the portal's own process."""
    answers = Permissions(tmp_path / "answers.json")
    for path in ("/usr/libexec/xdg-desktop-portal", "/usr/bin/plasmashell", "/usr/bin/spectacle"):
        assert answers.look_up(Program(5, 5, path, (path,)), "screen") is True
    assert answers.look_up(SCRIPT, "screen") is None and answers.look_up(BRAVE, "screen") is None and answers.look_up(RDP, "screen") is None
    asked = wording.question(BRAVE, "Brave", "screen")
    assert asked.title == "Brave wants to see the screen you are sharing" and "Block" in asked.hint


def test_the_guard_names_a_kind_for_everything_that_is_recorded():
    script = (Path(__file__).resolve().parents[2] / "overlay/usr/share/wireplumber/scripts/bi-privacy.lua").read_text()
    body = script[script.index("local function kind_of"):script.index("SimpleEventHook")]
    named = re.findall(r'return "(\w+)"', body)
    assert set(named) == {"camera", "screen", "microphone", "sound"} <= set(KINDS) and "return nil" not in body
    heard = re.search(r"ask\\\.\(([\w|]+)\)", (Path(__file__).resolve().parents[2] / "src/bi_privacy/agent.py").read_text())[1]
    assert set(heard.split("|")) == set(named)
