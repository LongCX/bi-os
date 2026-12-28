"""When the wallet may be installed, updated and opened."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from bi_okx import app
from bi_okx.app import Release, Wallet
from bi_okx.package import BadPackage, Opened

NOW = datetime(2026, 12, 22, tzinfo=timezone.utc)
KNOWN = ["storage", "activeTab"]


def release(version="4.29.0", days_old=30):
    return Release(version, "https://clients2.googleusercontent.com/x.crx", "00" * 32, 1000, NOW - timedelta(days=days_old))


class World:
    """The store, the package and the person at the keyboard."""

    def __init__(self, tmp_path, latest, answers=(), permissions=KNOWN, bad=None):
        self.latest, self.answers, self.permissions, self.bad = latest, list(answers), permissions, bad
        self.asked, self.told, self.opened, self.downloads = [], [], [], 0
        self.wallet = Wallet(tmp_path / "okx", KNOWN, find=lambda: self.latest, download=self._download,
                             verify=self._verify, ask=self._ask, tell=self.told.append, start=self.opened.append, now=lambda: NOW,
                             kept=lambda: True)

    def _download(self, latest):
        self.downloads += 1
        return b"bytes"

    def _verify(self, data):
        if self.bad:
            raise BadPackage(self.bad)
        return Opened({"name": "OKX Wallet", "version": self.latest.version, "permissions": self.permissions}, b"key",
                      {"manifest.json": json.dumps({"version": self.latest.version}).encode(), "a.js": b"1"})

    def _ask(self, question, yes, no):
        self.asked.append(question)
        return self.answers.pop(0)

    @property
    def installed(self):
        return self.wallet.installed and self.wallet.installed["version"]


def test_nothing_is_fetched_until_the_user_agrees(tmp_path):
    world = World(tmp_path, release(), [False])
    world.wallet.open()
    assert world.downloads == 0 and not world.installed and not world.opened


def test_install_and_open(tmp_path):
    world = World(tmp_path, release(), [True])
    world.wallet.open()
    assert world.installed == "4.29.0" and world.opened == [tmp_path / "okx/versions/4.29.0"]


def test_a_brand_new_version_is_advised_against(tmp_path):
    world = World(tmp_path, release(days_old=5), [True, False])
    world.wallet.open()
    assert "5 days" in world.asked[1] and "24 December" in world.asked[1]
    assert not world.installed and world.downloads == 0


def test_the_advice_can_be_overruled(tmp_path):
    world = World(tmp_path, release(days_old=5), [True, True])
    world.wallet.open()
    assert world.installed == "4.29.0"


def test_a_failed_check_cannot_be_overruled(tmp_path):
    world = World(tmp_path, release(), [True], bad="It was made by another developer.")
    world.wallet.open()
    assert not world.installed and not world.opened and "another developer" in world.told[0]


def test_new_permissions_are_named(tmp_path):
    world = World(tmp_path, release(), [True, False], permissions=[*KNOWN, "debugger"])
    world.wallet.open()
    assert "debugger" in world.asked[1] and "storage" not in world.asked[1] and not world.installed


def test_removed_from_the_store(tmp_path):
    world = World(tmp_path, None, [True])
    world.wallet.open()
    assert "no longer in the Chrome Web Store" in world.told[0] and not world.installed


@pytest.fixture
def old(tmp_path):
    World(tmp_path, release("4.28.0"), [True]).wallet.open()
    return tmp_path


def test_a_young_update_is_not_even_offered(old):
    world = World(old, release("4.29.0", days_old=3))
    world.wallet.open()
    assert world.asked == [] and world.installed == "4.28.0" and world.opened == [old / "okx/versions/4.28.0"]


def test_an_update_waits_for_a_yes(old):
    world = World(old, release("4.29.0"), [False])
    world.wallet.open()
    assert "4.29.0" in world.asked[0] and world.installed == "4.28.0"
    world = World(old, release("4.29.0"), [True])
    world.wallet.open()
    assert world.installed == "4.29.0" and not (old / "okx/versions/4.28.0").exists()


def test_a_bad_update_leaves_the_working_version(old):
    world = World(old, release("4.29.0"), [True], bad="The signature is wrong.")
    world.wallet.open()
    assert world.installed == "4.28.0" and world.opened == [old / "okx/versions/4.28.0"]


def test_never_goes_back_to_an_older_version(old):
    world = World(old, release("4.9.0"))
    world.wallet.open()
    assert world.asked == [] and world.installed == "4.28.0"


def test_taken_out_of_the_store_later_is_a_reason_to_stop_and_think(old):
    world = World(old, None, [False])
    world.wallet.open()
    assert "no longer in the Chrome Web Store" in world.asked[0] and world.opened == []


def test_works_without_a_connection(old):
    world = World(old, None)
    world.wallet.find = lambda: (_ for _ in ()).throw(app.NoConnection("offline"))
    world.wallet.open()
    assert world.opened == [old / "okx/versions/4.28.0"]


def test_tampered_files_do_not_run(old):
    (old / "okx/versions/4.28.0/a.js").write_text("steal()")
    world = World(old, release("4.28.0"))
    world.wallet.open()
    assert world.opened == [] and "changed" in world.told[0]


def test_warns_when_the_wallet_will_be_forgotten(tmp_path):
    world = World(tmp_path, release(), [True])
    world.wallet.kept = lambda: False
    world.wallet.open()
    assert any("forgotten when you shut down" in t for t in world.told) and world.opened


def test_remove_asks_first(old):
    world = World(old, release(), [False])
    world.wallet.remove()
    assert "recovery phrase" in world.asked[0] and world.installed
    world = World(old, release(), [True])
    world.wallet.remove()
    assert not (old / "okx").exists()


STORE_ANSWER = """<?xml version="1.0"?><gupdate xmlns="http://www.google.com/update2/response" protocol="2.0"><daystart elapsed_days="1"/>
<app appid="mcohilncbfahbmgdjkbpemcciiolgcge" status="{}">{}</app></gupdate>"""


def test_reading_the_store():
    check = '<updatecheck codebase="https://clients2.googleusercontent.com/crx/a.crx" hash_sha256="AB" size="12" status="ok" version="4.29.0"/>'
    found = app.parse_store(STORE_ANSWER.format("ok", check))
    assert found == ("4.29.0", "https://clients2.googleusercontent.com/crx/a.crx", "ab", 12)
    assert app.parse_store(STORE_ANSWER.format("error-unknownApplication", "")) is None
    with pytest.raises(BadPackage):
        app.parse_store(STORE_ANSWER.format("ok", check.replace("clients2.googleusercontent.com", "evil.example")))


def test_remove_when_the_folder_itself_belongs_to_the_vault(old, monkeypatch):
    # The folder is then a mount point, which cannot be deleted.
    monkeypatch.setattr(app.Path, "rmdir", lambda self: (_ for _ in ()).throw(OSError(16, "Device or resource busy")))
    world = World(old, release(), [True])
    world.wallet.remove()
    assert list((old / "okx").iterdir()) == [] and not world.installed
