import pytest

from bi_vault import gui
from bi_vault.items import Item

ITEMS = [Item("saved", "The Saved folder", True, ("~/Saved",)), Item("browser", "Browser profile", False, ("~/.b",))]


class Desk:
    """Plays both the dialogs and the bi-vault command."""

    def __init__(self, state, answers, items=(), refuse=None):
        self.status = {"state": state, "device": "/dev/sdb3", "items": list(items), "error": "It broke."}
        self.answers, self.shown, self.ran, self.refuse = list(answers), [], [], refuse

    def dialog(self, kind, text, *more):
        self.shown.append((kind, text))
        return self.answers.pop(0) if kind not in ("msgbox", "error", "sorry") else ""

    def vault(self, *argv, input=None, waiting=None):
        self.ran.append((argv, input))
        self.shown.append(("waiting", waiting))
        if self.refuse:
            raise gui.Refused(self.refuse)
        return ""

    def run(self):
        gui.run(self.status, ITEMS, self.dialog, self.vault)
        return self.ran


def test_make_a_vault():
    desk = Desk("none", ["yes", "long enough"])
    assert desk.run() == [(("create",), "long enough\nlong enough\n")]
    # It takes a minute, in which nothing else would be on the screen.
    assert [kind for kind, _ in desk.shown[-2:]] == ["waiting", "msgbox"] and "Making the vault" in desk.shown[-2][1]


def test_starting_over_with_an_empty_vault():
    desk = Desk("clean", ["erase", "ERASE", "long enough"])
    assert desk.run() == [(("create", "--erase"), "ERASE\nlong enough\nlong enough\n")]
    assert "Making the vault" in desk.shown[-2][1]


@pytest.mark.parametrize("status", [0, 1])
def test_the_waiting_window_stays_for_as_long_as_the_work(tmp_path, monkeypatch, status):
    log = tmp_path / "log"
    # First comes the question for the password, which this window must not cover.
    for name, script in (("bi-dialog", f'echo "window $5 $6" >> {log}; cat > /dev/null; echo "window gone" >> {log}'),
                         ("pkexec", f'cat > /dev/null; sleep .5; echo "$*" >> {log}; echo Encrypting; sleep .5; echo "work done" >> {log}; exit {status}')):
        (tmp_path / name).write_text(f"#!/bin/sh\n{script}\n")
        (tmp_path / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    monkeypatch.setattr(gui, "DIALOG", str(tmp_path / "bi-dialog"))
    if status:
        with pytest.raises(gui.Refused):
            gui._bi_vault("create", waiting="Just a minute")
    else:
        gui._bi_vault("create", waiting="Just a minute")
    assert log.read_text().splitlines() == ["/usr/bin/bi-vault create", "window --progressbar Just a minute", "work done", "window gone"]


def test_what_went_wrong_is_told_and_no_window_opens_for_it(tmp_path, monkeypatch):
    (tmp_path / "pkexec").write_text("#!/bin/sh\ncat > /dev/null; echo 'The drive is too small.' >&2; exit 1\n")
    (tmp_path / "pkexec").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    monkeypatch.setattr(gui, "DIALOG", "/no/such/window")
    with pytest.raises(gui.Refused, match="The drive is too small."):
        gui._bi_vault("create", waiting="Just a minute")


def test_changing_your_mind_makes_nothing():
    assert Desk("none", [None]).run() == []
    assert Desk("none", ["yes", None]).run() == []


def test_choose_what_to_keep_changes_only_the_differences():
    desk = Desk("open", ["items", "browser", "keep"], items=["The Saved folder"])
    assert desk.run() == [(("enable", "browser"), None), (("disable", "saved"), None)]


def test_deleting_the_saved_copy_is_asked_for():
    desk = Desk("open", ["items", "", "purge"], items=["The Saved folder"])
    assert desk.run() == [(("disable", "saved", "--purge"), None)]


def test_cancelling_the_question_changes_nothing():
    assert Desk("open", ["items", "", None], items=["The Saved folder"]).run() == []


def test_change_the_password():
    desk = Desk("open", ["passwd", "old password", "new password"])
    assert desk.run() == [(("passwd",), "old password\nnew password\nnew password\n")]


def test_a_refusal_is_shown_in_its_own_words():
    desk = Desk("open", ["items", "saved browser"], items=["The Saved folder"], refuse="Close brave first, then try again.")
    desk.run()
    assert desk.shown[-1] == ("error", "Close brave first, then try again.")


def test_a_closed_vault_says_how_to_open_it():
    desk = Desk("clean", ["ok"])
    assert desk.run() == [] and "Restart" in desk.shown[0][1]


@pytest.mark.parametrize("state, said", [("lost", "no longer being saved"), ("error", "It broke.")])
def test_states_with_nothing_to_do_explain_themselves(state, said):
    desk = Desk(state, [])
    assert desk.run() == [] and said in desk.shown[0][1]


def test_a_forgotten_password_can_be_given_up_on():
    desk = Desk("clean", ["erase", "ERASE", "long enough"])
    assert desk.run() == [(("create", "--erase"), "ERASE\nlong enough\nlong enough\n")]


def test_erasing_needs_the_word():
    assert Desk("clean", ["erase", "erase"]).run() == []
    assert Desk("clean", ["erase", None]).run() == []
