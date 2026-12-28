"""The KWin step of the build, with its tools faked: it must not stop a monthly rebuild."""
import os
import subprocess
from pathlib import Path

TOP = Path(__file__).resolve().parents[2]
LIBRARY = "usr/lib/x86_64-linux-gnu/libkwin.so.6.6.9"
PLUGIN = "usr/lib/x86_64-linux-gnu/qt6/plugins/kwin/plugins/screencast.so"
NAME = "org.kde.kwin.PluginFactoryInterface"  # with the version behind it; KWin loads no other
MAKES = f"mkdir built; echo ours > built/libkwin.so; echo {NAME}%s ours > built/screencast.so"


def build(tmp, inside):
    """Run the step; INSIDE is what the shell in the build folder does."""
    rootfs, tools = tmp / "rootfs", tmp / "tools"
    (rootfs / LIBRARY).parent.mkdir(parents=True)
    (rootfs / LIBRARY).write_text("Ubuntu's own")
    (rootfs / LIBRARY).with_name("libkwin.so.6").symlink_to("libkwin.so.6.6.9")
    (rootfs / PLUGIN).parent.mkdir(parents=True)
    (rootfs / PLUGIN).write_text(f"{NAME}6.6.9 Ubuntu's own")
    tools.mkdir()
    for name, script in {
        "dpkg-query": "echo 4:6.6.9-0ubuntu0.1",
        "mmdebstrap": 'for a; do case $a in */kwin.*) mkdir -p "$a/root" "$a/etc/apt/apt.conf.d";; esac; done',
        "chroot": f'case $1 in *rootfs) echo "$*" >> {tmp}/in-rootfs;; *) cd "$1/root"; {inside};; esac',
        "curl": "exit 0",
        "nm": "echo 0 T same",
    }.items():
        (tools / name).write_text(f"#!/bin/bash\n{script}\n")
        (tools / name).chmod(0o755)
    done = subprocess.run(["bash", str(TOP / "build/stages/39-kwin.sh")], capture_output=True, text=True,
                          env={"PATH": f"{tools}:{os.environ['PATH']}", "TOP": str(TOP), "OUT": str(tmp / "out"), "ROOTFS": str(rootfs)})
    held = "apt-mark hold" in (tmp / "in-rootfs").read_text() if (tmp / "in-rootfs").exists() else False
    return done, (rootfs / LIBRARY).read_text(), held


def test_the_corrected_library_and_plugin_go_in(tmp_path):
    done, library, held = build(tmp_path, MAKES % "6.6.9")
    assert done.returncode == 0, done.stderr
    assert library == "ours\n" and held
    assert (tmp_path / "rootfs" / PLUGIN).read_text() == f"{NAME}6.6.9 ours\n"
    assert not (tmp_path / "out/warnings").exists()


def test_a_plugin_that_this_kwin_would_not_load_stops_the_build(tmp_path):
    done, library, _ = build(tmp_path, MAKES % "6.7.0")
    assert done.returncode != 0 and "no plugin for this KWin" in done.stderr
    assert library == "Ubuntu's own"


def test_a_newer_kwin_that_the_patch_does_not_fit_is_kept_with_a_warning(tmp_path):
    done, library, held = build(tmp_path, "exit 3")
    assert done.returncode == 0, done.stderr
    # Still held back: the guard of the clipboard was built for exactly this one.
    assert library == "Ubuntu's own" and held
    assert "6.6.9" in (tmp_path / "out/warnings").read_text()


def test_any_other_failure_stops_the_build(tmp_path):
    done, library, held = build(tmp_path, "exit 1")
    assert done.returncode != 0 and not held
