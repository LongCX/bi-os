"""An account of one's own for the session in memory: made with account.sh, built into the image."""
import ctypes
import os
import stat
import subprocess
from pathlib import Path

import pytest

TOP = Path(__file__).resolve().parents[2]
CASPER = 'export USERNAME="bi"\nexport USERFULLNAME="bi"\nexport HOST="bi-os"\n'


def make(tmp, *lines, words=()):
    done = subprocess.run(["bash", TOP / "account.sh", *words], input="".join(f"{line}\n" for line in lines), capture_output=True, text=True,
                          env={"PATH": os.environ["PATH"], "BI_ACCOUNT_FILE": str(tmp / "account.conf")})
    return done, tmp / "account.conf"


def build(tmp, **env):
    root = tmp / "rootfs"
    (root / "etc").mkdir(parents=True, exist_ok=True)
    (root / "etc/casper.conf").write_text(CASPER)
    (root / "etc/passwd").write_text("root:x:0:0:root:/root:/bin/bash\nsddm:x:110:110::/var/lib/sddm:/bin/false\n")
    (root / "etc/group").write_text("root:x:0:\ndocker:x:120:\n")
    done = subprocess.run(["bash", TOP / "build/account.sh"], capture_output=True, text=True,
                          env={"PATH": os.environ["PATH"], "TOP": str(TOP), "ROOTFS": str(root), "BI_ACCOUNT_FILE": str(tmp / "account.conf"), **env})
    said = subprocess.run(["sh", "-c", '. "$1"; printf "%s|%s|%s" "$USERNAME" "$USERFULLNAME" "$HOST"', "sh", root / "etc/casper.conf"], capture_output=True, text=True).stdout
    return done, said, root / "etc/bi-os/account"


def fits(password, secret):
    lib = ctypes.CDLL("libcrypt.so.1")
    lib.crypt.restype = ctypes.c_char_p
    return lib.crypt(password.encode(), secret.encode()) == secret.encode()


def test_from_the_questions_into_the_image(tmp_path):
    done, file = make(tmp_path, "lan", "Nguyễn Thị Lan", "lotus root 9", "lotus root 9")
    assert done.returncode == 0, done.stderr
    assert stat.S_IMODE(file.stat().st_mode) == 0o600 and "lotus" not in file.read_text() + done.stdout + done.stderr
    done, said, secret = build(tmp_path)
    assert done.returncode == 0 and said == "lan|Nguyễn Thị Lan|bi-os", done.stderr
    assert stat.S_IMODE(secret.stat().st_mode) == 0o600
    kept = secret.read_text().strip()
    assert kept.startswith("$y$") and fits("lotus root 9", kept) and not fits("lotus root 8", kept)
    assert "do not give" in done.stderr.lower()  # whoever has the image can try passwords against it


def test_a_password_is_taken_as_it_was_typed(tmp_path):
    make(tmp_path, "lan", "", " lotus\\root 9 ", " lotus\\root 9 ")
    assert fits(" lotus\\root 9 ", build(tmp_path)[2].read_text().strip())


def test_the_full_name_may_be_left_out(tmp_path):
    make(tmp_path, "lan", "", "lotus root 9", "lotus root 9")
    assert build(tmp_path)[1] == "lan|lan|bi-os"


@pytest.mark.parametrize("lines", [
    ("Lan", "", "lotus root 9", "lotus root 9"), ("9lan", "", "lotus root 9", "lotus root 9"), ("root", "", "lotus root 9", "lotus root 9"),
    ("lan", 'L"; reboot; "', "lotus root 9", "lotus root 9"), ("lan", "$(id)", "lotus root 9", "lotus root 9"), ("lan", "a:b", "lotus root 9", "lotus root 9"),
    ("lan", "", "short", "short"), ("lan", "", "lotus root 9", "lotus root 8"), ()])
def test_what_would_not_work_is_refused_at_once(tmp_path, lines):
    done, file = make(tmp_path, *lines)
    assert done.returncode != 0 and not file.exists()


@pytest.mark.parametrize("name", ["sddm", "docker"])
def test_a_name_that_the_system_uses_stops_the_build(tmp_path, name):
    # Otherwise there would be no account at all, which nobody notices before the image starts.
    make(tmp_path, name, "", "lotus root 9", "lotus root 9")
    done, _, secret = build(tmp_path)
    assert done.returncode != 0 and name in done.stderr and not secret.exists()


@pytest.mark.parametrize("text", ['name=lan\nfull_name=$(id)\npassword=$y$j9T$a$b\n', "name=lan\nfull_name=Lan\npassword=lotus root 9\n", "name=lan\n"])
def test_a_file_that_was_edited_by_hand_is_checked_too(tmp_path, text):
    (tmp_path / "account.conf").write_text(text)
    assert build(tmp_path)[0].returncode != 0


def test_without_the_file_everything_stays_as_it_was(tmp_path):
    done, said, secret = build(tmp_path)
    assert done.returncode == 0 and said == "bi|bi|bi-os" and not secret.exists()
    make(tmp_path, "lan", "", "lotus root 9", "lotus root 9")
    done, said, secret = build(tmp_path, BI_ACCOUNT="0")  # the tests of the machine expect the usual one
    assert done.returncode == 0 and said == "bi|bi|bi-os" and not secret.exists()
    build(tmp_path)
    assert make(tmp_path, words=["--remove"])[0].returncode == 0
    done, said, secret = build(tmp_path)
    assert said == "bi|bi|bi-os" and not secret.exists()  # nothing is left from the build before


def test_the_file_never_reaches_git():
    assert subprocess.run(["git", "check-ignore", "-q", "account.conf"], cwd=TOP).returncode == 0
