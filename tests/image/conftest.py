"""Fixtures that read the built image. Run after ./build.sh all."""
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def rootfs():
    path = Path(os.environ.get("BI_ROOTFS", ROOT / "out/rootfs"))
    assert (path / "etc/os-release").exists(), f"no rootfs at {path}; run ./build.sh rootfs"
    return path


@pytest.fixture(scope="session")
def iso():
    path = Path(os.environ.get("BI_ISO", ROOT / "out/bi-os.iso"))
    assert path.exists(), f"no ISO at {path}; run ./build.sh iso"
    return path


@pytest.fixture(scope="session")
def dpkg(rootfs):
    out = subprocess.run(
        ["dpkg-query", f"--admindir={rootfs}/var/lib/dpkg", "-W",
         "-f", "${db:Status-Status} ${Package} ${Version}\n"],
        check=True, capture_output=True, text=True).stdout
    rows = (line.split() for line in out.splitlines())
    return {r[1]: r[2] for r in rows if r[0] == "installed"}


@pytest.fixture(scope="session")
def iso_file(iso, tmp_path_factory):
    """Read one file out of the ISO."""
    tmp = tmp_path_factory.mktemp("iso")

    def read(path):
        target = tmp / path.strip("/").replace("/", "_")
        if not target.exists():
            subprocess.run(["xorriso", "-osirrox", "on", "-indev", f"stdio:{iso}",
                            "-extract", path, str(target)], check=True, capture_output=True)
        return target
    return read


@pytest.fixture(scope="session")
def initrd(iso_file, rootfs, tmp_path_factory):
    """The live initrd, unpacked."""
    src = iso_file("/casper/initrd")
    work = rootfs / "tmp/bi-initrd"
    subprocess.run(["rm", "-rf", str(work)], check=True)
    work.mkdir()
    subprocess.run(["cp", str(src), str(work / "initrd")], check=True)
    subprocess.run(["chroot", str(rootfs), "unmkinitramfs", "/tmp/bi-initrd/initrd", "/tmp/bi-initrd/x"],
                   check=True, capture_output=True)
    yield work / "x"
    subprocess.run(["rm", "-rf", str(work)], check=True)
