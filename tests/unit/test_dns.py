"""Who looks up names for this computer: Quad9, or the user's own NextDNS profile."""
import json

import pytest

from bi_dns import core


@pytest.mark.parametrize("typed", ["abc123", " ABC123 ", "abc123.dns.nextdns.io", "https://dns.nextdns.io/abc123",
                                   "https://my.nextdns.io/abc123/setup", "my.nextdns.io/abc123", "Lan--PC-abc123.dns.nextdns.io",
                                   "https://dns.nextdns.io/abc123/Lan%20PC"])
def test_a_profile_is_recognised_however_it_was_copied(typed):
    assert core.profile(typed) == "abc123"


@pytest.mark.parametrize("typed", ["", "abc 123", "https://example.com/abc123", "abc123\nDNS=1.2.3.4", "a", "../../etc", "abc123#x"])
def test_anything_else_is_refused(typed):
    with pytest.raises(core.Refused):
        core.profile(typed)


def test_the_name_of_the_computer_as_nextdns_wants_it():
    assert core.device("Lan's PC") == "Lans--PC"
    assert core.device("  Máy của Lan ") == "May--cua--Lan"
    assert core.device("") == ""
    assert len(core.host("abc123", core.device("x" * 100)).split(".")[0]) <= 63


def test_the_settings_are_those_nextdns_gives_for_linux(tmp_path):
    file = tmp_path / "resolved.conf.d/50-bi-dns.conf"
    core.write(file, "abc123", "Lan PC")
    lines = [line for line in file.read_text().splitlines() if not line.startswith("#")]
    host = "Lan--PC-abc123.dns.nextdns.io"
    assert lines == ["[Resolve]", "DNS=", f"DNS=45.90.28.0#{host} 2a07:a8c0::#{host} 45.90.30.0#{host} 2a07:a8c1::#{host}"]
    assert file.stat().st_mode & 0o777 == 0o644  # another user runs the program that reads it
    assert core.current(file) == ("abc123", "Lan--PC")
    core.write(file, "abc123")
    assert core.current(file) == ("abc123", "")
    core.clear(file)
    assert core.current(file) is None and not file.exists()
    core.clear(file)  # twice does no harm


def test_our_settings_come_after_quad9_and_before_the_sign_in_helper():
    assert "10-bi-os.conf" < core.CONF.name < "90-bi-portal.conf"


# --- does it work? NextDNS has a page that tells which profile was used -----------------
def page(status, **more):
    asked = []

    def get(url):
        asked.append(url)
        return json.dumps({"status": status, **more})
    return get, asked


def test_the_check_asks_for_this_profile_and_never_twice_the_same_name():
    get, asked = page("ok")
    assert core.check("abc123", get) == "ok" == core.check("abc123", get)
    assert all(url.startswith("https://") and url.endswith("-abc123.test.nextdns.io/") for url in asked)
    assert len(set(asked)) == 2  # or an old answer would do


@pytest.mark.parametrize("status", ["mismatch", "unconfigured", "something new"])
def test_another_profile_is_noticed(status):
    assert core.check("abc123", page(status)[0]) == "other"


@pytest.mark.parametrize("answer", [None, "", "<html>sign in</html>", "[]"])
def test_no_useful_answer(answer):
    assert core.check("abc123", lambda url: answer) == "none"


# --- what happens after a click ---------------------------------------------------------
class Desk:
    """Stands in for the root helper, the check and the message boxes."""

    def __init__(self, before=None, result="ok", granted=True, keep=True):
        self.before, self.result, self.granted, self.keep = before, result, granted, keep
        self.done, self.told, self.asked = [], [], []

    def switch(self, wanted):
        return core.switch(wanted, before=self.before, apply=self.apply, check=lambda profile: self.result,
                           tell=self.told.append, ask=lambda text: self.asked.append(text) or self.keep)

    def apply(self, wanted):
        self.done.append(wanted)
        return self.granted


def test_nextdns_that_works():
    desk = Desk()
    assert desk.switch(("abc123", ""))
    assert desk.done == [("abc123", "")] and "abc123" in desk.told[0] and not desk.asked


@pytest.mark.parametrize("result, said", [("other", "not with profile abc123"), ("none", "did not answer")])
def test_nextdns_that_does_not_work_can_be_undone(result, said):
    desk = Desk(result=result, keep=False)
    assert not desk.switch(("abc123", ""))
    assert said in desk.asked[0] and desk.done == [("abc123", ""), None]
    desk = Desk(result=result, keep=True, before=("fff999", ""))
    assert desk.switch(("abc123", "")) and desk.done == [("abc123", "")]


def test_back_to_quad9_needs_no_check():
    desk = Desk(before=("abc123", ""), result="none")
    assert desk.switch(None) and desk.done == [None] and "Quad9" in desk.told[0]


def test_a_closed_password_question_changes_nothing():
    desk = Desk(granted=False)
    assert not desk.switch(("abc123", "")) and not desk.told and not desk.asked
