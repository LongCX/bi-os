"""The firewall and the privacy guard are two programs. Their questions must not get in each other's way."""
import pytest

from bi_question import GAP, PATIENCE, Turn


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


@pytest.fixture
def two(tmp_path):
    clock = Clock()
    return Turn(tmp_path / "lock", clock), Turn(tmp_path / "lock", clock), clock


def test_only_one_asks_at_a_time(two):
    firewall, privacy, clock = two
    assert firewall.mine() and firewall.mine()
    assert not privacy.mine()
    clock.now += 45
    assert not privacy.mine()
    firewall.over()
    assert privacy.mine() and not firewall.mine()


def test_a_long_row_of_questions_leaves_room_for_the_other(two):
    firewall, privacy, clock = two
    assert firewall.mine()
    firewall.over()
    assert not firewall.mine()  # the next one is there already, but the other has been waiting
    clock.now += GAP + .01
    assert privacy.mine() and not firewall.mine()
    privacy.over()
    assert firewall.mine()


def test_nobody_waits_forever(two):
    """The daemon drops a connection after 120 seconds, and a question stays for 45."""
    firewall, privacy, clock = two
    assert privacy.mine()  # and the user is reading it, which stops its clock
    assert not firewall.mine()
    clock.now += PATIENCE + 1
    assert firewall.mine() and PATIENCE + 45 < 120
    firewall.over()
    clock.now += GAP + .01
    assert not firewall.mine()  # the patience starts anew for the next question


def test_a_program_that_ends_gives_its_turn_back(two):
    firewall, privacy, _ = two
    assert firewall.mine()
    firewall.__dict__.clear()  # what the kernel does when it crashes: its files are closed
    assert privacy.mine()


def test_without_a_place_for_the_lock_questions_are_still_asked(tmp_path):
    assert Turn(tmp_path / "missing/lock").mine()
