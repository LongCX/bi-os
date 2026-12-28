"""The font step of the build, with its downloads switched off or faked."""
import hashlib
import os
import subprocess
from pathlib import Path

TOP = Path(__file__).resolve().parents[2]


def build(tmp, **env):
    rootfs = tmp / "rootfs"
    rootfs.mkdir(exist_ok=True)
    done = subprocess.run(["bash", str(TOP / "build/stages/35-fonts.sh")], capture_output=True, text=True,
                          env={"PATH": os.environ["PATH"], "TOP": str(TOP), "OUT": str(tmp / "out"), "ROOTFS": str(rootfs),
                               "BI_FONTS_DIR": str(tmp / "fonts"), "BI_MSFONTS": "0", **env})
    folder = rootfs / "usr/share/fonts/truetype/windows"
    return done, sorted(p.name for p in folder.glob("*")) if folder.exists() else []


def test_fonts_copied_from_windows_are_taken_in(tmp_path):
    fonts = tmp_path / "fonts"
    (fonts / "sub").mkdir(parents=True)
    for name in ("CALIBRI.TTF", "cambria.ttc", "sub/Aptos.otf", "vgaoem.fon", "README.md", "desktop.ini"):
        (fonts / name).write_text(name)
    done, names = build(tmp_path)
    assert done.returncode == 0, done.stderr
    assert names == ["aptos.otf", "calibri.ttf", "cambria.ttc"]


def test_no_fonts_folder_is_fine(tmp_path):
    done, names = build(tmp_path)
    assert done.returncode == 0 and names == []


def test_a_tampered_download_stops_the_build(tmp_path):
    bad = tmp_path / "out/downloads/corefonts"
    bad.mkdir(parents=True)
    listed = [line.split() for line in (TOP / "build/fonts.sha256").read_text().splitlines()]
    assert len(listed) == 11 and all(len(d) == 64 for d, _ in listed)
    for _, name in listed:
        (bad / name).write_bytes(b"not a font")
    assert hashlib.sha256(b"not a font").hexdigest() not in dict(listed)
    done, names = build(tmp_path, BI_MSFONTS="1", BI_OFFLINE="1")
    assert done.returncode != 0 and "arial32.exe" in done.stderr + done.stdout and names == []


def windows_iso(tmp, edition="install.wim"):
    """The few parts of a Windows installation ISO that matter here."""
    system = tmp / "system"
    (system / "Windows/Fonts").mkdir(parents=True)
    for name in ("calibri.ttf", "segoeui.ttf", "cambria.ttc", "app855.fon"):
        (system / "Windows/Fonts" / name).write_text(name)
    (system / "Windows/notepad.exe").write_text("no")
    tree = tmp / "iso-tree/sources"
    tree.mkdir(parents=True)
    kind = ["--solid"] if edition.endswith(".esd") else []
    subprocess.run(["wimlib-imagex", "capture", str(system), str(tree / edition), "Windows 11", *kind], check=True, capture_output=True)
    iso = tmp / "Win11.iso"
    subprocess.run(["xorriso", "-as", "mkisofs", "-quiet", "-J", "-r", "-iso-level", "3", "-o", str(iso), str(tmp / "iso-tree")],
                   check=True, capture_output=True)
    return iso


def take(tmp, iso):
    return subprocess.run(["bash", str(TOP / "windows-fonts.sh"), str(iso)], capture_output=True, text=True,
                          env={"PATH": os.environ["PATH"], "BI_FONTS_DIR": str(tmp / "fonts")})


def test_fonts_are_taken_from_a_windows_iso(tmp_path):
    for edition in ("install.wim", "install.esd"):
        folder = tmp_path / edition
        folder.mkdir()
        done = take(folder, windows_iso(folder, edition))
        assert done.returncode == 0, done.stderr
        assert sorted(p.name for p in (folder / "fonts").iterdir()) == ["calibri.ttf", "cambria.ttc", "segoeui.ttf"]
        assert "3 fonts" in done.stdout


def test_some_other_iso_is_refused(tmp_path):
    (tmp_path / "t").mkdir()
    (tmp_path / "t/hello").write_text("hello")
    subprocess.run(["xorriso", "-as", "mkisofs", "-quiet", "-o", str(tmp_path / "x.iso"), str(tmp_path / "t")], check=True, capture_output=True)
    done = take(tmp_path, tmp_path / "x.iso")
    assert done.returncode != 0 and "not a Windows installation ISO" in done.stderr
