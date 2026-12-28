"""build.sh refuses what it does not understand before doing any work.

PATH holds only harmless tools here: should the check be missing, the script
stops for want of mmdebstrap instead of starting a real build.
"""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

TOP = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("args, env, said", [
    ([], {"BI_KERNEL": "newest"}, "hwe73, lts or mainline"),
    (["everything"], {}, "usage"),
])
def test_unknown_choices_stop_with_status_2(tmp_path, args, env, said):
    tools = tmp_path / "bin"
    tools.mkdir()
    for name in ("bash", "env", "dirname", "id", "mkdir", "cat"):
        (tools / name).symlink_to(shutil.which(name))
    done = subprocess.run([str(TOP / "build.sh"), *args], capture_output=True, text=True,
                          env={"PATH": str(tools), "BI_OUT": str(tmp_path / "out"), **env})
    assert done.returncode == 2 and said in done.stderr
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("reachable", [True, False])
def test_the_archive_of_the_patched_versions(tmp_path, reachable):
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools / "curl").write_text(f"#!/bin/sh\nexit {0 if reachable else 22}\n")
    (tools / "curl").chmod(0o755)
    done = subprocess.run(["bash", "-euc", f". {TOP}/build/lib.sh; dated_archive deb '[a=b]'"], capture_output=True, text=True,
                          env={"PATH": f"{tools}:/usr/bin:/bin", "OUT": str(tmp_path / "out")})
    assert done.returncode == 0
    if reachable:
        assert re.fullmatch(r"deb \[a=b\] https://snapshot\.ubuntu\.com/ubuntu/\d{8}T\d{6}Z resolute-updates main universe\n", done.stdout)
        assert not (tmp_path / "out/warnings").exists()
    else:
        # The build goes on with what Ubuntu has today, and says so.
        assert done.stdout == "" and "snapshot.ubuntu.com" in (tmp_path / "out/warnings").read_text()


def test_docker_and_the_guide_name_the_same_packages():
    # A build that has never been tried in a clean place forgets tools: git was missing once.
    words = lambda text: {w for w in re.split(r"[\s\\\\]+", text) if w}
    docker = words(re.search(r"--no-install-recommends(.*?)&&", (TOP / "build/Dockerfile").read_text(), re.S)[1])
    guide = words(re.search(r"^sudo apt install (.*?)^sudo ./build.sh", (TOP / "README.md").read_text(), re.S | re.M)[1])
    assert "git" in docker and guide <= docker
    # What the guide may leave out, because every Ubuntu has it.
    assert docker - guide <= {"ca-certificates", "gpgv", "libc6-dev", "libnss3-tools"}


def test_a_missing_tool_is_noticed_before_the_work_starts():
    asked = re.search(r"for tool in (.*?); do", (TOP / "build.sh").read_text())[1].split()
    assert {"git", "mmdebstrap", "mksquashfs", "xorriso", "go", "Xvfb"} <= set(asked)


def test_an_old_base_is_not_used_for_a_new_list_of_packages(tmp_path):
    """Or the image would silently be without whatever was added since."""
    shutil.copytree(TOP / "build", tmp_path / "build")

    def state(kernel="hwe73"):
        return subprocess.run(["bash", "-euc", '. "$TOP/build/lib.sh"; base_state'], env={**os.environ, "TOP": str(tmp_path), "BI_KERNEL": kernel},
                              capture_output=True, text=True, check=True).stdout
    before = state()
    assert before == state() != state("lts")
    for changed in ("packages/desktop.list", "repos/sources.list.in", "repos/preferences", "repos/patched"):
        path = tmp_path / "build" / changed
        path.write_text(path.read_text() + "\n# more\n")
        assert state() != before, changed
        before = state()
    assert "base_state" in (TOP / "build/stages/10-rootfs.sh").read_text()


def test_what_a_program_reads_beside_itself_goes_into_the_image(tmp_path):
    """The very line of the build that copies our programs, with everything in git beside a Python file in it."""
    line = next(line for line in (TOP / "build/stages/20-overlay.sh").read_text().splitlines() if line.startswith("rsync") and '"$TOP/src/"' in line)
    (tmp_path / "usr/lib/bi-os").mkdir(parents=True)
    subprocess.run(["bash", "-c", line.replace("--chown=root:root", "")], check=True, env={"PATH": "/usr/bin:/bin", "TOP": str(TOP), "ROOTFS": str(tmp_path)})
    there = {str(p.relative_to(tmp_path / "usr/lib/bi-os")) for p in (tmp_path / "usr/lib/bi-os").rglob("*") if p.is_file()}
    assert "bi_ai/setup.sh" in there
    assert "after_install.sh" not in there and "bi_portal.sh" not in there  # these have places of their own


def test_nobody_but_root_may_write_to_what_goes_into_the_image(tmp_path):
    """git gives files to the group too where umask is 002, as on many computers. ssh refuses settings like that."""
    top, rootfs = tmp_path / "top", tmp_path / "rootfs"
    for name in ("overlay/etc/ssh/ssh_config.d/a.conf", "overlay/usr/bin/tool", "src/bi_x/a.py"):
        (top / name).parent.mkdir(parents=True, exist_ok=True)
        (top / name).touch()
    (rootfs / "usr/lib/bi-os").mkdir(parents=True)
    for path in top.rglob("*"):
        path.chmod(0o775 if path.is_dir() or path.name == "tool" else 0o664)
    lines = [line for line in (TOP / "build/stages/20-overlay.sh").read_text().splitlines() if line.startswith("rsync")]
    subprocess.run(["bash", "-ec", "\n".join(lines).replace("--chown=root:root", "")], check=True,
                   env={"PATH": "/usr/bin:/bin", "TOP": str(top), "ROOTFS": str(rootfs)})
    copied = [p for p in rootfs.rglob("*") if p.is_file()]
    assert len(copied) == 3 and not [str(p) for p in (rootfs, *rootfs.rglob("*")) if p.stat().st_mode & 0o022]
    assert (rootfs / "usr/bin/tool").stat().st_mode & 0o111 == 0o111
