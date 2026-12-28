"""Every app behind an icon, installed for real into a throwaway copy of the image. Needs the internet."""
import json
import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
APPS = {a["id"]: a for a in tomllib.loads((ROOT / "overlay/usr/share/bi-os/apps.toml").read_text())["app"]}
ENTRY = {"syncthing": "bi-syncthing", "claude": "bi-claude", "docker": "bi-docker", "chrome": "google-chrome",
         "vscode": "com.microsoft.VSCode", "kvm": "virt-manager", "fluxdown": "com.fluxdown.app", "tailscale": "bi-tailscale"}
# What must come true, besides the program being there.
CHECKS = {
    "syncthing": "syncthing --version",
    "claude": "HOME=/tmp claude --version | grep 'Claude Code'",
    "chrome": "google-chrome --version | grep 'Google Chrome'",
    "vscode": "grep -q vscode /usr/share/applications/com.microsoft.VSCode.desktop && test -x /usr/share/code/code",
    "docker": "docker --version && docker compose version && docker buildx version && dockerd --validate && id bi | grep docker "
              "&& ! ls /etc/systemd/system/multi-user.target.wants/docker.service",
    "kvm": "virt-manager --version && virsh --version && qemu-system-x86_64 --version && id bi | grep libvirt "
           "&& ls /usr/share/OVMF/*CODE* && grep -q virbr0 /etc/ufw/user.rules && test -f /usr/sbin/dnsmasq",
    "tailscale": "tailscale version && ls /usr/lib/systemd/system/tailscaled.service && test -L /etc/systemd/system/multi-user.target.wants/tailscaled.service",
    "fluxdown": "ls /opt/fluxdown/fluxdown-agent /etc/brave/policies/managed/bi-fluxdown.json",
}
SCRIPT = """
set -e
root=$1 work=$2 app=$3
mkdir -p $work/up $work/tmp $work/new
mount -t overlay overlay -o lowerdir=$root,upperdir=$work/up,workdir=$work/tmp $work/new
cd $work/new
mount -t proc proc proc; mount --rbind /dev dev; mount -t tmpfs tmpfs run
rm -f etc/resolv.conf; cat /etc/resolv.conf > etc/resolv.conf
[ -z "$BI_EXTRA_CA" ] || { cp "$BI_EXTRA_CA" usr/local/share/ca-certificates/extra.crt; chroot . update-ca-certificates >/dev/null 2>&1; }
chroot . useradd -m bi
export PKEXEC_UID=$(chroot . id -u bi)
status=0
chroot . /usr/lib/bi-os/bi-get-root $app || status=$?
if [ $status != 0 ]; then tail -25 var/log/bi-get.log || true; exit $status; fi
echo ---
chroot . sh -c "$4" || { tail -25 var/log/bi-get.log; exit 1; }
chroot . apt-get check -qq
ls etc/apt/sources.list.d; ls var/lib/bi-apps
du -sxm --exclude=./proc --exclude=./dev . | cut -f1 >&2
"""


@pytest.mark.parametrize("app", APPS)
def test_the_icon_is_there(rootfs, dpkg, app):
    entry = (rootfs / f"usr/share/applications/{ENTRY[app]}.desktop").read_text()
    assert f"Exec=bi-get {app}\n" in entry
    assert not set(APPS[app]["packages"]) & set(dpkg) and not (rootfs / APPS[app]["installed"][1:]).exists()


@pytest.mark.parametrize("app", APPS)
def test_a_click_installs_it(rootfs, tmp_path, app):
    done = subprocess.run(["unshare", "--mount", "--pid", "--fork", "--kill-child", "bash", "-c", SCRIPT, "-", rootfs, tmp_path, app, CHECKS[app]],
                          capture_output=True, text=True, env={**os.environ, "BI_EXTRA_CA": os.environ.get("BI_EXTRA_CA", "")})
    installed = tmp_path / "up"
    try:
        if APPS[app].get("github") and done.returncode == 3:
            pytest.skip("GitHub's release files cannot be reached from here")
        assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-1500:]
        listed = done.stdout.split("---")[1]
        # One entry per maker: a second one, with another key, would stop every later update.
        assert "vscode.sources" not in listed and "google-chrome.sources" not in listed
        assert not list((installed / "var/lib/bi-apps").rglob("*.deb"))
        steps = [int(line.split("\t")[0]) for line in done.stdout.split("---")[0].splitlines() if "\t" in line]
        assert steps == sorted(steps) and steps[-1] == 100
        for rule in (rootfs / "etc/opensnitchd/rules").glob("000-bi-*.json"):
            tests = json.loads(rule.read_text())["operator"]
            if tests["operand"] == "process.path" and rule.stem.removeprefix("000-bi-").removesuffix("-code") == app:
                paths = [tests["data"]] if tests["type"] == "simple" else [APPS[app]["installed"]]
                assert all(re.fullmatch(tests["data"], p) for p in paths)
                assert all((installed / p[1:]).exists() and not (installed / p[1:]).is_symlink() for p in paths)
    finally:
        shutil.rmtree(tmp_path / "up", ignore_errors=True)


def test_wine_gui_is_there_and_windows_files_open_in_it(rootfs, dpkg):
    assert dpkg["wine-gui"].startswith("1.")
    # Wine itself comes at a click: it would make the image a third larger.
    assert not [name for name in dpkg if name.startswith(("wine-stable", "winehq", "libwine"))]
    done = subprocess.run(["chroot", rootfs, "env", "-i", "HOME=/root", "PATH=/usr/bin", "LC_ALL=C.UTF-8", "wine-gui", "list"], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-900:]
    cache = (rootfs / "usr/share/applications/mimeinfo.cache").read_text()
    for kind in ("application/vnd.microsoft.portable-executable", "application/x-msi"):
        assert re.search(rf"^{re.escape(kind)}=io.github.LongCX.WineGui.desktop;", cache, re.M), kind
    # Nothing that was only needed to put it in.
    assert not (rootfs / "root/winegui").exists() and not list((rootfs / "var/lib/apt/lists").glob("*Packages*"))
