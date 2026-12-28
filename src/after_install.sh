#!/bin/sh
# Runs inside a freshly installed system: remove what only the live session needs.
set -eux
export DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8

for script in 13swap 41apt_build_cache_cdrom; do
    dpkg-divert --local --rename --remove "/usr/share/initramfs-tools/scripts/casper-bottom/$script" || true
done
apt-get -y purge casper calamares --autoremove
rm -rf /etc/casper.conf /etc/bi-os/account /etc/calamares /etc/systemd/system/casper-md5check.service

# The installer has written its own list of names.
grep -q ai-machine /etc/hosts || echo '10.213.77.2 ai-machine' >>/etc/hosts

# The vault is for the USB stick; an installed system simply keeps everything.
systemctl disable bi-vault.service bi-vault-watch.service
rm -f /usr/lib/systemd/system/bi-vault.service /usr/lib/systemd/system/bi-vault-watch.service \
    /usr/bin/bi-vault /usr/bin/bi-vault-gui /usr/bin/bi-install /etc/xdg/autostart/bi-install.desktop \
    /usr/share/applications/bi-vault.desktop /usr/share/applications/bi-install.desktop \
    /usr/share/polkit-1/actions/org.bi.vault.policy /usr/local/share/applications/calamares.desktop \
    /usr/lib/bi-os/after-install /usr/lib/bi-os/installer-legend.so \
    /usr/lib/udev/rules.d/62-bi-stick.rules
