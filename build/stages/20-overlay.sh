#!/usr/bin/env bash
# Turn the plain package set in out/rootfs into bi-os.
set -euo pipefail
. "$TOP/build/lib.sh"

rsync -a --chown=root:root --chmod=go-w "$TOP/overlay/" "$ROOTFS/"
mkdir -p "$ROOTFS/usr/lib/bi-os"
rsync -a --chown=root:root --chmod=go-w --exclude=__pycache__ --exclude='/*.sh' --exclude=/bi_clipboard --exclude=/bi_installer --exclude=/bi_letters --exclude=/bi_privacy/native --exclude=/notesharp "$TOP/src/" "$ROOTFS/usr/lib/bi-os/"
install -m755 "$TOP/src/bi_portal.sh" "$ROOTFS/usr/bin/bi-portal"
install -m755 "$TOP/src/after_install.sh" "$ROOTFS/usr/lib/bi-os/after-install"
bash "$TOP/build/account.sh"

# Locale and time: English, UTC.
echo 'en_US.UTF-8 UTF-8' >"$ROOTFS/etc/locale.gen"
in_rootfs locale-gen >/dev/null
printf 'LANG=en_US.UTF-8\n' >"$ROOTFS/etc/default/locale"
ln -sfn /usr/share/zoneinfo/Etc/UTC "$ROOTFS/etc/localtime"
echo Etc/UTC >"$ROOTFS/etc/timezone"
echo bi-os >"$ROOTFS/etc/hostname"
printf '127.0.0.1 localhost\n127.0.1.1 bi-os\n::1 localhost ip6-localhost ip6-loopback\n' >"$ROOTFS/etc/hosts"

# Ngó Sen: do not announce its own release at the start of every clean session.
ngosen=$(dpkg-query --admindir="$ROOTFS/var/lib/dpkg" -W -f='${Version}' fcitx5-ngosen)
sed -i "s/@NGOSEN_VERSION@/$(cut -d. -f1,2 <<<"${ngosen#*:}")/" "$ROOTFS/etc/skel/.config/fcitx5/conf/ngosen.conf"

# ONLYOFFICE: no spell checking until the user switches it on. This also runs after updates.
in_rootfs /usr/lib/bi-os/after-update 2>&1 | { ! grep . >&2; } || die "ONLYOFFICE changed its pages; the spell checking default needs a new home"

# AppArmor 5.0 can tell addresses apart, and refuses a harmless step of the C library while
# it does: any program under a new profile stopped as soon as it looked up an address, "wg"
# with a ListenPort for one. Without this single feature the profiles work as they did in 4.0:
# they still say who may use the network at all. Diverted, so that updates leave it in place.
abi=/etc/apparmor.d/abi/5.0
if grep -q '^network_v8 {af_inet {yes$' "$ROOTFS$abi"; then
    in_rootfs dpkg-divert --local --rename --divert "$abi.ubuntu" --add "$abi" >/dev/null
    sed '/^network_v8 {af_inet {yes$/ { N; s/.*/network_v8 {/; N; s/\n// }' "$ROOTFS$abi.ubuntu" >"$ROOTFS$abi"
else
    warn "AppArmor changed its list of features: see whether 20-overlay.sh still has to correct it."
fi

# Remote desktop, for the local network and Tailscale. While ufw is off it only writes this
# down; should it touch a network all the same, it is one of its own. The computer that builds
# may be without IPv6, and ufw would leave those rules out: it only looks for this folder.
sed -i 's/^ENABLED=.*/ENABLED=no/' "$ROOTFS/etc/ufw/ufw.conf"
# shellcheck disable=SC2016  # the inner shell fills it in
unshare --net --mount sh -euc '
    mountpoint -q "$1/proc" || mount -t proc proc "$1/proc"
    [ -d "$1/proc/sys/net/ipv6" ] || { mount -t tmpfs tmpfs "$1/proc/sys/net"; mkdir "$1/proc/sys/net/ipv6"; }
    exec chroot "$1" /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8 /usr/lib/bi-os/bi-rdp-root lan' - "$ROOTFS"

# Inbound firewall: on, and without the stock exceptions for ping, mDNS and UPnP.
sed -i 's/^ENABLED=.*/ENABLED=yes/' "$ROOTFS/etc/ufw/ufw.conf"
# "Local network" is told by its addresses, and a VPN, a phone company, containers and virtual
# machines use the same ones. So nobody gets to remote desktop through these.
drops=$(for name in wg tun tap ppp wwan proton nordlynx mullvad docker br- virbr veth lxc lxdbr podman vmnet vboxnet; do
    echo "-A ufw-before-input -i $name+ -p tcp --dport 3389 -j DROP"
done)
for rules in before.rules before6.rules; do
    chain=ufw-before-input; [ $rules = before.rules ] || chain=ufw6-before-input
    DROPS=${drops//ufw-before-input/$chain} CHAIN=$chain perl -0pi -e 's/^(-A $ENV{CHAIN} -i lo -j ACCEPT\n)/$1$ENV{DROPS}\n/m or die "no place for the rules\n"' "$ROOTFS/etc/ufw/$rules"
done
sed -i -E '/^-A ufw6?-before-input .*(--dport (5353|1900)|type echo-request)/d' \
    "$ROOTFS/etc/ufw/before.rules" "$ROOTFS/etc/ufw/before6.rules"
bash "$TOP/build/ai-rules.sh"
in_rootfs systemctl enable bi-vault.service bi-vault-watch.service bi-firewall-lists.service bi-firewall-update.timer bi-gate.service bi-ai-wall.service ufw.service opensnitch.service systemd-resolved.service systemd-timesyncd.service >/dev/null 2>&1

# Copy the system to RAM only if 3 GB stay free for working. Casper asks for no
# more than room for the copy, which would leave a 4 GB computer with nothing.
casper=$ROOTFS/usr/share/initramfs-tools/scripts/casper
sed -i '/^copy_live_to()/,/^}/ s/END{print f+c}/END{print f+c-3*1024*1024}/' "$casper"
grep -q 'f+c-3\*1024\*1024' "$casper" || die "casper changed how it measures memory; look at copy_live_to again"

# The live boot scripts switch on any swap partition they find on the computer,
# which would write RAM contents to its disk. Move that script out of the way in
# a manner that survives package updates. The other one makes a list of the packages on
# Ubuntu's own stick. Here it only tries to reach nine archives before there is a network.
mkdir -p "$ROOTFS/usr/share/bi-os/disabled"
for script in 13swap 41apt_build_cache_cdrom; do
    [ -e "$ROOTFS/usr/share/initramfs-tools/scripts/casper-bottom/$script" ] || die "casper has no $script any more"
    in_rootfs dpkg-divert --local --rename \
        --divert "/usr/share/bi-os/disabled/casper-$script" \
        --add "/usr/share/initramfs-tools/scripts/casper-bottom/$script" >/dev/null
done

in_rootfs systemctl mask casper-md5check.service >/dev/null 2>&1

# CASPER_GENERATE_UUID ties this initrd to this image, so the live system never
# starts from some other Ubuntu stick that happens to be plugged in.
rm -f "$ROOTFS"/boot/initrd.img*
in_rootfs CASPER_GENERATE_UUID=1 update-initramfs -c -k all

in_rootfs systemctl --global enable --quiet bi-rdp-fit-undo.service
# One terminal window at a time is enough; no server that waits for more.
in_rootfs systemctl --global disable foot-server.service foot-server.socket >/dev/null 2>&1 || true
mkdir -p "$ROOTFS/var/lib/bi-firewall"

# Nothing that identifies one machine may be baked into the image.
: >"$ROOTFS/etc/machine-id"
rm -f "$ROOTFS"/var/lib/dbus/machine-id "$ROOTFS"/etc/ssh/ssh_host_*
rm -rf "$ROOTFS"/var/lib/apt/lists/* "$ROOTFS"/var/cache/apt/*.bin "$ROOTFS"/var/log/*.log "$ROOTFS"/tmp/*
rm -f "$ROOTFS/etc/apt/apt.conf.d/99mmdebstrap"
rm -f "$ROOTFS/etc/resolv.conf"
ln -s ../run/systemd/resolve/stub-resolv.conf "$ROOTFS/etc/resolv.conf"
