import re
import subprocess

LIVE_ARGS = {"boot=casper", "nopersistent", "noprompt", "fsck.mode=skip",
             "systemd.swap=no", "systemd.gpt_auto=no"}


def grub_entries(iso_file):
    text = iso_file("/boot/grub/grub.cfg").read_text()
    entries = re.findall(r'menuentry "([^"]+)"[^{]*\{(.*?)\n\}', text, re.S)
    return [(title, re.search(r"^\s*linux\s+(.*)$", body, re.M).group(1).split())
            for title, body in entries]


def test_kernel_is_7_3(rootfs):
    assert list(rootfs.glob("boot/vmlinuz-7.3.*-generic"))


def test_only_the_kernel_comes_from_the_newer_release(dpkg):
    assert dpkg["linux-image-generic-hwe-26.04"].startswith("7.3.")
    assert dpkg["plasma-workspace"].startswith("4:6.6.")


def test_no_snapd(dpkg):
    assert "snapd" not in dpkg


def test_locale_timezone_hostname(rootfs):
    assert (rootfs / "etc/timezone").read_text().strip() == "Etc/UTC"
    assert (rootfs / "etc/localtime").readlink().name == "UTC"
    assert "LANG=en_US.UTF-8" in (rootfs / "etc/default/locale").read_text()
    assert (rootfs / "etc/hostname").read_text().strip() == "bi-os"
    have = subprocess.run(["chroot", str(rootfs), "locale", "-a"], capture_output=True, text=True).stdout
    assert "en_US.utf8" in have


def test_image_carries_no_machine_identity(rootfs):
    assert (rootfs / "etc/machine-id").read_text() == ""
    assert not list(rootfs.glob("etc/ssh/ssh_host_*"))
    assert not list(rootfs.glob("var/lib/dbus/machine-id"))


def test_live_boot_never_enables_swap_found_on_the_computer(initrd):
    for script in ("13swap", "41apt_build_cache_cdrom"):
        assert not list(initrd.rglob(f"casper-bottom/{script}"))
    order = next(initrd.rglob("casper-bottom/ORDER")).read_text()
    assert "13swap" not in order and "41apt" not in order


def test_boot_menu(iso_file):
    entries = grub_entries(iso_file)
    assert [title for title, _ in entries] == [
        "Run bi-os in RAM", "Run bi-os from USB (low memory)", "Install bi-os to disk"]
    for title, args in entries:
        assert LIVE_ARGS <= set(args), title
    ram, usb, install = (set(args) for _, args in entries)
    assert "toram" in ram and "toram" not in usb | install
    assert "bi.install" in install and "bi.install" not in ram | usb


def test_live_media_is_matched_to_its_own_initrd(iso_file, initrd):
    uuid = next(initrd.rglob("conf/uuid.conf")).read_text().strip()
    assert iso_file("/.disk/casper-uuid-generic").read_text().strip() == uuid


def test_iso_identity_and_size(iso, iso_file):
    assert iso_file("/.disk/info").read_text().startswith("bi-os 26.04 LTS")
    assert iso.stat().st_size < 4 * 1000**3


def test_apt_behaves_like_stock_ubuntu_for_packages_added_later(rootfs):
    for f in (rootfs / "etc/apt/apt.conf.d").iterdir():
        assert "Install-Recommends" not in f.read_text(), f.name


def test_apparmor_also_runs_in_the_live_session(rootfs):
    # Ubuntu skips it there. Its kernel then refuses user namespaces to every
    # program, and Brave, which builds its sandbox from them, stops at start.
    assert (rootfs / "etc/apparmor.d/brave").exists()
    text = (rootfs / "etc/systemd/system/apparmor.service.d/live.conf").read_text()
    assert "\nConditionPathExists=\n" in text and "ConditionSecurity=apparmor" in text


def test_a_small_computer_is_not_filled_up_by_the_copy_in_ram(rootfs):
    script = (rootfs / "usr/share/initramfs-tools/scripts/casper").read_text()
    copy = script[script.index("copy_live_to()"):]
    assert "f+c-3*1024*1024" in copy[:copy.index("\n}")]


def test_confined_programs_can_look_up_addresses(rootfs):
    # With this feature of AppArmor 5.0 every program under a new profile stopped with an
    # error of the C library as soon as it looked up an address: "wg" for instance.
    rules = rootfs / "etc/apparmor.d/abi/5.0"
    assert "af_inet" not in rules.read_text() and "network_v9" in rules.read_text()
    assert "af_inet {yes" in rules.with_name("5.0.ubuntu").read_text()
    listed = subprocess.run(["chroot", str(rootfs), "dpkg-divert", "--list", "/etc/apparmor.d/abi/5.0"], capture_output=True, text=True).stdout
    assert "5.0.ubuntu" in listed, "an update of AppArmor would bring it back"
    # Everything else is still understood.
    done = subprocess.run(["chroot", str(rootfs), "apparmor_parser", "--skip-kernel-load", "--skip-cache", "/etc/apparmor.d/wg", "/etc/apparmor.d/brave"],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
