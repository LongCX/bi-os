"""A repo key is trusted only when its fingerprint is the one we pinned."""
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def gpg(home, *args):
    return subprocess.run(
        ["gpg", "--homedir", str(home), "--batch", "--quiet", *args],
        check=True, capture_output=True,
    ).stdout


def make_key(home, uid):
    gpg(home, "--passphrase", "", "--quick-gen-key", uid, "ed25519", "sign", "never")
    listing = gpg(home, "--with-colons", "--list-keys", uid).decode()
    return next(l.split(":")[9] for l in listing.splitlines() if l.startswith("fpr"))


@pytest.fixture(scope="module")
def keys(tmp_path_factory):
    home = tmp_path_factory.mktemp("gnupg")
    home.chmod(0o700)
    good, other = make_key(home, "good"), make_key(home, "other")
    out = tmp_path_factory.mktemp("keys")
    (out / "good.gpg").write_bytes(gpg(home, "--export", good))
    (out / "good.asc").write_bytes(gpg(home, "--armor", "--export", good))
    (out / "both.gpg").write_bytes(gpg(home, "--export", good, other))
    return out, good, other


def verify(path, fpr):
    return subprocess.run(
        ["bash", "-c", '. "$1/build/lib.sh"; verify_key "$2" "$3"', "_", str(ROOT), str(path), fpr],
        capture_output=True,
    ).returncode


@pytest.mark.parametrize("name", ["good.gpg", "good.asc"])
def test_accepts_the_pinned_key(keys, name):
    out, good, _ = keys
    assert verify(out / name, good) == 0


def test_rejects_a_different_key(keys):
    out, _, other = keys
    assert verify(out / "good.gpg", other) == 1


def test_rejects_a_file_that_smuggles_in_a_second_key(keys):
    out, good, _ = keys
    assert verify(out / "both.gpg", good) == 1


def test_rejects_a_missing_or_garbage_file(keys, tmp_path):
    _, good, _ = keys
    (tmp_path / "junk").write_text("<html>404</html>")
    assert verify(tmp_path / "junk", good) == 1
    assert verify(tmp_path / "absent", good) == 1


def test_accepts_exactly_the_pinned_set_when_a_vendor_ships_several_keys(keys):
    out, good, other = keys
    assert verify(out / "both.gpg", f"{good},{other}") == 0
    assert verify(out / "both.gpg", f"{other},{good}") == 0
    assert verify(out / "good.gpg", f"{good},{other}") == 1
