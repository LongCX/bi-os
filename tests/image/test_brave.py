import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

READY = all(map(shutil.which, ("Xvfb", "xdotool"))) and importlib.util.find_spec("websockets")
pytestmark = pytest.mark.skipif(not READY, reason="needs Xvfb, xdotool and python3-websockets")


def open_brave(rootfs, work):
    done = subprocess.run(["unshare", "--mount", "--pid", "--fork", "--kill-child", sys.executable,
                           str(Path(__file__).with_name("brave_session.py")), str(rootfs), str(work)],
                          capture_output=True, text=True, timeout=110)
    assert done.returncode == 0, done.stderr[-3000:]
    return json.loads(done.stdout)


@pytest.fixture(scope="module")
def session(rootfs, tmp_path_factory):
    return open_brave(rootfs, tmp_path_factory.mktemp("brave") / "work")


def test_ublock_origin_is_ready_without_a_network(session):
    assert session["ublock"]["ready"]
    rules = session["ublock"]["rules"]
    assert rules["easylist"] > 10000 and rules["easyprivacy"] > 10000
    assert rules["VIE-1"] > 500, "the Vietnamese list is missing"


def test_ads_are_blocked(session):
    assert session["blocked"].count("net::ERR_BLOCKED_BY_CLIENT") == 2


def test_ublock_origin_also_works_in_private_windows(session):
    assert session["ublock_pages"] == 2


def test_duckduckgo_everywhere(session):
    normal, private = session["searches"]
    assert normal.startswith("https://duckduckgo.com/?q=words+in+a+normal+window")
    assert private.startswith("https://duckduckgo.com/?q=words+in+a+private+window")  # Brave may add "&t=brave"


def test_webrtc_shows_no_address(session):
    assert session["page"]["webrtc"] == []


def test_no_wallet_and_a_do_not_sell_signal(session):
    assert session["page"]["wallet"] == "undefined" and session["page"]["privacySignal"] is True


def test_the_fingerprint_differs_between_sessions(session, rootfs, tmp_path):
    assert open_brave(rootfs, tmp_path / "work")["page"]["canvas"] != session["page"]["canvas"]
