import json
import os

import pytest
from fakes import FakeRunner

from bi_vault import boot
from bi_vault.boot import System


@pytest.fixture
def system(tmp_path):
    home = tmp_path / "home"
    (home / "Saved").mkdir(parents=True)
    (home / "Saved/README.txt").write_text("shipped")
    rules = tmp_path / "etc/rules"
    rules.mkdir(parents=True)
    (rules / "000-bi-dns.json").write_text("v1")
    items = tmp_path / "items.toml"
    items.write_text(f"""
[[item]]
id = "firewall"
label = "Firewall rules"
default = true
paths = ["{rules}"]
presets = ["000-bi-*.json"]
[[item]]
id = "saved"
label = "The Saved folder"
default = true
paths = ["~/Saved"]
[[item]]
id = "browser"
label = "Browser profile"
default = false
paths = ["~/.config/Brave"]
""")
    (tmp_path / "cmdline").write_text("boot=casper toram quiet")
    casper = tmp_path / "sudoers-casper"
    casper.write_text("NOPASSWD")
    return System(state=tmp_path / "run", items=items, image=tmp_path / "no-image", home=home,
                  owner=(os.getuid(), os.getgid()), user="bi", passwordless=(casper,),
                  live_rule=tmp_path / "polkit/rules.d/40-bi-live.rules", cmdline=tmp_path / "cmdline", password=tmp_path / "account")


def answers(*given):
    left, prompts = list(given), []

    def ask(prompt):
        prompts.append(prompt)
        return left.pop(0)
    ask.prompts = prompts
    return ask


def status(system):
    return json.loads((system.state / "status.json").read_text())


def never(prompt):
    raise AssertionError("asked for a password")


def test_no_vault_no_question(system):
    boot.start(system, FakeRunner([]), never)
    assert status(system) == {"state": "none", "device": None, "items": [], "error": None}


def test_blank_gives_a_clean_session_and_touches_nothing(system):
    runner = FakeRunner()
    ask = answers("")
    boot.start(system, runner, ask)
    assert ask.prompts == ["Open vault? Password (leave blank for a clean session):"]
    assert status(system)["state"] == "clean"
    assert {tuple(argv[:2]) for argv, _ in runner.calls} <= {("lsblk", "--json"), ("udevadm", "settle"), ("cryptsetup", "isLuks")}
    assert system.passwordless[0].exists()


def test_the_right_password_opens_the_vault(system):
    runner = FakeRunner()
    boot.start(system, runner, answers("right"))
    assert status(system) == {"state": "open", "device": "/dev/sdb3",
                              "items": ["Firewall rules", "The Saved folder"], "error": None}
    data = system.state / "data"
    assert (data / "items/saved/0/README.txt").read_text() == "shipped"
    assert (data / "items/firewall/0/000-bi-dns.json").read_text() == "v1"
    assert runner.mounted == [str(data), str(system.home.parent / "etc/rules"), str(system.home / "Saved")]


def test_the_vault_password_becomes_the_login_password(system):
    runner = FakeRunner()
    boot.start(system, runner, answers("right"))
    assert (["chpasswd"], "bi:right\n") in runner.calls
    assert not system.passwordless[0].exists()


def test_the_password_is_never_in_a_command_line(system):
    runner = FakeRunner()
    boot.start(system, runner, answers("wrong", "right"))
    words = [w for argv, _ in runner.calls for w in argv]
    assert not any("right" in w or "wrong" in w for w in words)


def test_a_wrong_password_asks_again(system):
    ask = answers("oops", "right")
    boot.start(system, FakeRunner(), ask)
    assert len(ask.prompts) == 2 and ask.prompts[1].startswith("Wrong password.")
    assert status(system)["state"] == "open"


def test_blank_after_a_wrong_password_still_works(system):
    boot.start(system, FakeRunner(), answers("oops", ""))
    assert status(system)["state"] == "clean"


def test_two_vaults(system):
    boot.start(system, FakeRunner(["/dev/sdb3", "/dev/sdc3"]), never)
    assert status(system)["state"] == "error"
    assert status(system)["error"] == "Two vaults found. Unplug one and restart."


def test_one_failed_mount_undoes_everything(system):
    runner = FakeRunner()
    runner.fail_on[str(system.home / "Saved")] = 32
    boot.start(system, runner, answers("right"))
    assert status(system)["state"] == "error" and "it broke" in status(system)["error"]
    assert runner.mounted == []
    assert runner.named("cryptsetup")[-1][1] == "close"
    assert system.passwordless[0].exists() and not runner.named("chpasswd")


def test_an_unexpected_crash_is_reported_not_silent(system):
    system.items.write_text("not toml [")
    boot.start(system, FakeRunner(), answers("right"))
    assert status(system)["state"] == "error"


def test_a_missing_folder_is_created_for_the_user(system):
    (system.state / "data").mkdir(parents=True)
    (system.state / "data/enabled.json").write_text('{"browser": true}')
    boot.start(system, FakeRunner(), answers("right"))
    folder = system.home / ".config/Brave"
    assert folder.is_dir() and folder.stat().st_mode & 0o777 == 0o700
    assert "Browser profile" in status(system)["items"]


def test_shipped_rules_come_from_the_image_not_from_the_edited_session(system):
    # /rofs is the untouched image; the running copy was edited before the vault was made.
    rules = system.home.parent / "etc/rules"
    pristine = system.image / str(rules)[1:]
    pristine.mkdir(parents=True)
    (pristine / "000-bi-dns.json").write_text("v1")
    (rules / "000-bi-dns.json").write_text("mine")
    boot.start(system, FakeRunner(), answers("right"))
    stored = system.state / "data/items/firewall/0/000-bi-dns.json"
    assert stored.read_text() == "mine"
    (pristine / "000-bi-dns.json").write_text("v2")
    boot.start(system, FakeRunner(), answers("right"))
    assert stored.read_text() == "mine"


def test_watch_reports_a_pulled_stick_once(system, tmp_path):
    boot.write_status(system, "open", "/dev/sdb3", ["Firewall rules"])
    present = iter([True, True, False])
    warned = []
    boot.watch(system, exists=lambda: next(present), sleep=lambda s: None, warn=lambda t, b: warned.append((t, b)))
    assert status(system)["state"] == "lost"
    assert warned == [("Vault disconnected", "Changes are no longer being saved. Save your work somewhere else, then restart.")]


def test_a_failure_after_mounting_also_undoes_everything(system):
    runner = FakeRunner()
    runner.fail_on["chpasswd"] = 1
    boot.start(system, runner, answers("right"))
    assert status(system)["state"] == "error"
    assert runner.mounted == [] and system.passwordless[0].exists()


def test_a_vault_without_a_header_is_not_passed_over_in_silence(system):
    runner = FakeRunner()
    runner.formatted = False
    boot.start(system, runner, never)
    assert status(system)["state"] == "error"
    assert "unfinished or damaged" in status(system)["error"]


def test_a_clean_session_needs_no_password_for_admin_tasks(system):
    boot.start(system, FakeRunner([]), never)
    assert 'subject.user == "bi"' in system.live_rule.read_text()


def test_an_open_vault_takes_that_away(system):
    boot.start(system, FakeRunner(), answers("right"))
    assert not system.live_rule.exists()


@pytest.fixture
def owned(system):
    """An image with an account of its own, see account.sh."""
    system.password.write_text("$y$j9T$salt$hash\n")
    return system


def test_an_account_of_ones_own_has_its_password_from_the_start(owned):
    runner = FakeRunner(vaults=[])
    boot.start(owned, runner, never)
    assert (["chpasswd", "-e"], "bi:$y$j9T$salt$hash\n") in runner.calls
    assert not owned.live_rule.exists() and not any(path.exists() for path in owned.passwordless)
    assert status(owned)["state"] == "none"


def test_the_vault_password_does_not_replace_it(owned):
    runner = FakeRunner()
    boot.start(owned, runner, answers("right"))
    assert status(owned)["state"] == "open"
    assert [text for argv, text in runner.calls if argv[0] == "chpasswd"] == ["bi:$y$j9T$salt$hash\n"]


def test_a_password_that_cannot_be_set_is_not_asked_for(owned):
    # It would lock the user out.
    runner = FakeRunner(vaults=[])
    runner.fail_on = {"chpasswd": 1}
    boot.start(owned, runner, never)
    assert owned.live_rule.exists() and status(owned)["state"] == "none"


def test_the_installer_needs_no_password_from_anybody(owned):
    owned.cmdline.write_text("boot=casper bi.install quiet")
    runner = FakeRunner()
    boot.start(owned, runner, never)
    assert not runner.named("chpasswd") and owned.live_rule.exists()


def test_what_is_said_about_the_password_is_true(system):
    assert boot.also_unlocks(system, "the screen") == "Its password now also unlocks the screen."
    system.password.write_text("x")
    assert "stays as it is" in boot.also_unlocks(system, "the screen")


def test_the_user_is_the_one_that_casper_makes(tmp_path):
    conf = tmp_path / "casper.conf"
    conf.write_text('export USERNAME="lan"\nexport USERFULLNAME="Lan"\n')
    assert boot.live_user(conf) == "lan" and boot.live_user(tmp_path / "none") == "bi"


def test_a_vault_whose_shipped_rules_cannot_be_updated_still_opens(system, monkeypatch):
    def full(*args):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(boot, "sync_presets", full)
    boot.start(system, FakeRunner(), answers("right"))
    assert status(system)["state"] == "open"


def test_no_question_when_the_installer_was_picked(system):
    (system.cmdline).write_text("boot=casper bi.install quiet")
    boot.start(system, FakeRunner(), never)
    assert status(system)["state"] == "clean"
    assert system.live_rule.exists()


@pytest.fixture
def tools(tmp_path, monkeypatch):
    """Stand-ins for the programs that put a question on the screen."""
    folder = tmp_path / "bin"
    folder.mkdir()
    monkeypatch.setenv("PATH", f"{folder}:/usr/bin:/bin")

    def tool(name, script):
        (folder / name).write_text(f"#!/bin/sh\necho \"{name} $*\" >> {tmp_path}/calls\n{script}\n")
        (folder / name).chmod(0o755)
    tool.calls = lambda: (tmp_path / "calls").read_text()
    return tool


@pytest.mark.parametrize("typed", ["", "lotus root 9", " spaces count "])
def test_the_boot_screen_is_asked_itself(tools, typed):
    # systemd's way of asking there takes a blank answer for "cancelled", and then waits for ever.
    tools("plymouth", f'[ "$1" = --ping ] || printf "%s" "{typed}"')
    tools("systemd-ask-password", "exit 1")
    assert boot.ask_password("Open it?") == typed
    assert "plymouth ask-for-password --prompt=Open it?" in tools.calls() and "systemd" not in tools.calls()


@pytest.mark.parametrize("plymouth", ["exit 1", '[ "$1" = --ping ]'])
def test_without_a_boot_screen_the_console_is_asked(tools, plymouth):
    tools("plymouth", plymouth)  # not there, or gone while it asked
    tools("systemd-ask-password", 'printf "typed there"')
    assert boot.ask_password("Open it?") == "typed there"
