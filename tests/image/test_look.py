"""The desktop as KDE makes it, whole from the first minute."""
import subprocess


def test_the_screens_before_and_behind_the_desktop_are_kdes(rootfs):
    lock = "usr/share/plasma/shells/org.kde.plasma.desktop/contents/lockscreen/LockScreenUi.qml"
    assert subprocess.run(["chroot", str(rootfs), "dpkg", "--verify", "plasma-desktop-data", "plasma-desktop", "sddm-theme-breeze"], capture_output=True, text=True).stdout == ""
    assert (rootfs / lock).exists() and "LockScreenUi.qml" not in (rootfs / "var/lib/dpkg/diversions").read_text()
    link = str((rootfs / "etc/alternatives/default.plymouth").readlink())
    assert "/themes/bi/" not in link and (rootfs / link.lstrip("/")).exists()


def sections(path):
    """The groups of a KDE settings file; their names repeat brackets, which configparser cannot read."""
    found, group = {}, None
    for line in path.read_text().splitlines():
        if line.startswith("["):
            group = found.setdefault(line, {})
        elif "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            group[key] = value
    return found


def test_a_new_home_starts_with_the_whole_desktop(rootfs):
    # KDE would build the desktop by script at the first login. Disturbed while it does, it
    # keeps half a status bar for good: no volume, no network, no clipboard, the wrong date.
    config = rootfs / "etc/skel/.config"
    saved = sections(config / "plasma-org.kde.plasma.desktop-appletsrc")
    plugins = {g["plugin"] for g in saved.values() if "plugin" in g}
    assert {"org.kde.panel", "org.kde.plasma.kickoff", "org.kde.plasma.icontasks", "org.kde.plasma.digitalclock",
            "org.kde.plasma.systemtray", "org.kde.plasma.volume", "org.kde.plasma.networkmanagement",
            "org.kde.plasma.clipboard", "org.kde.plasma.notifications"} <= plugins
    # The desktop belongs to an activity, which has to be the one of this home.
    activity = next(g["activityId"] for g in saved.values() if g.get("activityId"))
    assert activity in sections(config / "kactivitymanagerdrc")["[activities]"]


