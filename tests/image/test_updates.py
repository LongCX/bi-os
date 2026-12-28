"""An update must not undo what bi-os corrects."""
import re
import subprocess
from pathlib import Path

import pytest

PATCHED = Path(__file__).resolve().parents[2] / "build/repos/patched"
KEPT = Path(__file__).resolve().parents[2] / "build/repos/held"
HELD = {"kwin-common", "kwin-data", "kwin-wayland", "lamco-rdp-server", "libkwin6", "opensnitch", "opensnitch-ebpf-modules", "python3-opensnitch-ui"}


def inside(rootfs, script):
    done = subprocess.run(["chroot", str(rootfs), "/usr/bin/env", "-i", "PATH=/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL=C.UTF-8", "sh", "-ec", script],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout


@pytest.fixture(scope="module")
def sources(rootfs):
    """package -> (the source it was made from, its version)"""
    listed = inside(rootfs, "dpkg-query -W -f='${Package} ${source:Package} ${Version}\\n'")
    return {package: (source, version) for package, source, version in map(str.split, listed.splitlines())}


def test_what_bi_os_patched_and_all_of_plasma_is_held(rootfs, dpkg, sources):
    kept = {line for line in KEPT.read_text().splitlines() if line and not line.startswith("#")}
    assert kept <= {source for source, _ in sources.values()}, "a name in build/repos/held that nothing is made from"
    held = set(inside(rootfs, "apt-mark showhold").split())
    assert HELD <= set(dpkg)
    assert held == HELD | {package for package, (source, _) in sources.items() if source in kept}


def test_no_part_of_plasma_is_forgotten(rootfs, sources):
    # Plasma's parts are released together, under one number, and nothing else has that number.
    release = re.match(r"(?:4:)?(\d+\.\d+)\.", sources["plasma-workspace"][1])[1]
    held = set(inside(rootfs, "apt-mark showhold").split())
    parts = {package for package, (_, version) in sources.items() if re.match(rf"(4:)?{re.escape(release)}\.\d+-", version)}
    assert len(parts) > 60 and not parts - held


def test_the_kernel_and_the_foundations_are_not_held(rootfs, sources):
    # A hold also keeps corrections of security holes away. These read what comes from outside.
    held = set(inside(rootfs, "apt-mark showhold").split())
    assert not {p for p in held if re.match(r"linux-|libc6|libssl|openssl|systemd|sudo|openssh|libkf6(archive|kio)|kf6-(karchive|kio)|libqt6|brave|onlyoffice|network-manager$|pipewire|wireplumber", p)}


def test_a_file_that_bi_os_changed_is_kept_when_its_package_is_updated(rootfs):
    # Else apt asks, in the middle of an update, whether to put the maker's file back.
    assert "--force-confold" in inside(rootfs, "apt-config dump DPkg::Options")


def test_a_rebuild_takes_the_versions_the_patches_were_made_for(rootfs, dpkg):
    """Also when Ubuntu has moved on: otherwise the monthly image would lose the corrections."""
    pinned = dict(re.findall(r"^Package: src:(\S+)\nPin: version (\S+)\nPin-Priority: 1001$", PATCHED.read_text(), re.M))
    assert set(pinned) == {"kwin", "opensnitch"}
    source = {name: "opensnitch" if "opensnitch" in name else "kwin" for name in HELD}
    offered = "".join(f"Package: {name}\nSource: {source[name]}\nVersion: {version}\nArchitecture: amd64\nMaintainer: x\nFilename: x.deb\nSize: 1\nSHA256: {'0' * 64}\nDescription: x\n\n"
                      for name in sorted(HELD) for version in ("99:99", pinned[source[name]]))
    told = inside(rootfs, f"""d=$(mktemp -d); trap 'rm -r "$d"' EXIT; chmod 755 "$d"; mkdir -p "$d/lists/partial" "$d/cache/archives/partial"
cat > "$d/Packages" <<'END'
{offered}
END
cat > "$d/preferences" <<'END'
{PATCHED.read_text()}
END
echo "deb [trusted=yes] file:$d ./" > "$d/list"; : > "$d/status"
set -- -o Dir::State::Lists="$d/lists" -o Dir::Cache="$d/cache" -o Dir::Etc::SourceList="$d/list" -o Dir::Etc::SourceParts=/dev/null -o Dir::Etc::Preferences="$d/preferences" -o Dir::Etc::PreferencesParts=/dev/null -o Dir::State::Status="$d/status" -o APT::Sandbox::User=root
apt-get "$@" -q update >/dev/null
apt-cache "$@" policy {' '.join(sorted(HELD))}""")
    chosen = dict(re.findall(r"^(\S+):\n  Installed: \S+\n  Candidate: (\S+)", told, re.M))
    assert chosen == {name: pinned[source[name]] for name in HELD}, told
    assert all(dpkg[name] == pinned[source[name]] for name in HELD)


def test_the_hold_is_all_that_binds_an_installed_system(rootfs):
    # "apt-mark unhold", as the guide says, has to be enough.
    apt = rootfs / "etc/apt"
    everything = "".join(p.read_text() for p in [apt / "sources.list", *apt.glob("preferences.d/*"), *apt.glob("sources.list.d/*")])
    assert "snapshot" not in everything and "src:" not in everything


def test_an_upgrade_passes_them_by_and_takes_the_rest(rootfs):
    # A made-up archive, with a newer version of a held package, of the browser and of the terminal.
    packages = "".join(f"Package: {name}\nVersion: 99:99\nArchitecture: amd64\nMaintainer: x\nFilename: x.deb\nSize: 1\nSHA256: {'0' * 64}\nDescription: x\n\n"
                       for name in ("libkwin6", "kwin-wayland", "opensnitch", "plasma-workspace", "plasma-desktop", "sddm", "kscreen",
                                    "brave-browser", "foot", "linux-image-generic-hwe-26.04", "libssl3t64", "dolphin"))
    told = inside(rootfs, f"""d=$(mktemp -d); trap 'rm -r "$d"' EXIT; chmod 755 "$d"; mkdir -p "$d/lists/partial" "$d/cache/archives/partial"
cat > "$d/Packages" <<'END'
{packages}
END
echo "deb [trusted=yes] file:$d ./" > "$d/list"
set -- -o Dir::State::Lists="$d/lists" -o Dir::Cache="$d/cache" -o Dir::Etc::SourceList="$d/list" -o Dir::Etc::SourceParts=/dev/null -o APT::Sandbox::User=root
apt-get "$@" -q update >/dev/null
apt-get "$@" -s dist-upgrade""")
    taken = {line.split()[1] for line in told.splitlines() if line.startswith("Inst ")}
    assert taken == {"brave-browser", "foot", "linux-image-generic-hwe-26.04", "libssl3t64", "dolphin"}, told


def test_spelling_stays_off_after_an_update_of_the_office(rootfs):
    page = rootfs / "opt/onlyoffice/desktopeditors/editors/web-apps/apps/documenteditor/main/index.html"
    dictionary = rootfs / "opt/onlyoffice/desktopeditors/dictionaries/de_DE"
    ours = page.read_text()
    assert ours.count("<script>if (localStorage.getItem(") == 1
    hook = (rootfs / "etc/apt/apt.conf.d/90bi-os").read_text()
    assert "/usr/lib/bi-os/after-update" in hook and "DPkg::Post-Invoke" in hook
    try:
        # As a new version of the package would bring it.
        page.write_text(ours[:ours.index("<script>if (localStorage")] + ours[ours.index("</script>") + len("</script>"):])
        dictionary.mkdir()
        for _ in range(2):
            inside(rootfs, "/usr/lib/bi-os/after-update")
            assert page.read_text() == ours and not dictionary.exists()
    finally:
        page.write_text(ours)
