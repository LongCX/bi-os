#!/usr/bin/env bash
# Build what asks before an app uses the clipboard, the camera or the microphone:
# a plugin for KWin, a guard for the kernel, its service, and the starter of the window.
# Also two small libraries that need the same tools: one makes the installer readable, the
# other lets a phone type "ế" over remote desktop.
set -euo pipefail
. "$TOP/build/lib.sh"

kwin=$(dpkg-query --admindir="$ROOTFS/var/lib/dpkg" -W -f='${Version}' kwin-wayland)
fcitx=$(dpkg-query --admindir="$ROOTFS/var/lib/dpkg" -W -f='${Version}' libfcitx5core7)
libbpf=$(dpkg-query --admindir="$ROOTFS/var/lib/dpkg" -W -f='${Version}' libbpf1)
cache=$OUT/downloads/privacy
built=$cache/$( (echo "$kwin $libbpf $fcitx"; cat "$0" "$TOP"/src/bi_clipboard/* "$TOP"/src/bi_letters/* "$TOP"/src/bi_privacy/native/*; find "$TOP/src/bi_installer" -type f -print0 | sort -z | xargs -0 cat) | sha256sum | cut -c1-12)
if [ ! -d "$built" ]; then
    mkdir -p "$cache"
    work=$(mktemp -d "$OUT/privacy.XXXX")
    trap 'rm -rf --one-file-system "$work"' EXIT
    chmod 755 "$work"
    log "privacy: preparing a place to build it"
    mapfile -t dated < <(dated_archive deb)
    mmdebstrap --mode=root --variant=apt --arch=amd64 --quiet --aptopt='APT::Install-Recommends "false"' \
        --include="clang,cmake,extra-cmake-modules,g++,kwin-dev=$kwin,libbpf-dev=$libbpf,libdrm-dev,libepoxy-dev,libfcitx5core-dev=$fcitx,libkf6config-dev,libkf6coreaddons-dev,libkf6windowsystem-dev,libsystemd-dev,libwayland-dev,libxcb-res0-dev,libxcb1-dev,llvm,make,pkgconf,qt6-base-dev,qt6-base-dev-tools,qt6-declarative-dev" \
        --components=main,universe resolute "$work" \
        'deb http://archive.ubuntu.com/ubuntu resolute main universe' \
        'deb http://archive.ubuntu.com/ubuntu resolute-updates main universe' \
        'deb http://security.ubuntu.com/ubuntu resolute-security main universe' "${dated[@]}"
    cp -r "$TOP/src/bi_clipboard" "$TOP/src/bi_letters" "$TOP/src/bi_privacy/native" "$TOP/src/bi_installer" "$work/root/"
    log "privacy: building"
    # shellcheck disable=SC2016  # for the shell inside
    chroot "$work" /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root LC_ALL=C.UTF-8 bash --norc -euc '
        mkdir /root/out
        make -s -C /root/native OUT=/root/out
        cmake -S /root/bi_clipboard -B /root/plugin -DCMAKE_BUILD_TYPE=Release >/dev/null
        cmake --build /root/plugin
        cp "$(find /root/plugin -name bi-clipboard.so)" /root/out/
        # shellcheck disable=SC2046  # several words
        g++ -O2 -Wall -Werror -shared -fPIC $(pkgconf --cflags Qt6Widgets) /root/bi_installer/legend.cpp -o /root/out/installer-legend.so $(pkgconf --libs Qt6Widgets) -ldl
        # shellcheck disable=SC2046
        g++ -std=c++20 -O2 -Wall -Werror -shared -fPIC $(pkgconf --cflags Fcitx5Core) /root/bi_letters/letters.cpp -o /root/out/libbiletters.so $(pkgconf --libs Fcitx5Core)
        strip /root/out/libbiletters.so /root/out/installer-legend.so /root/out/bi-clipboard.so /root/out/bi-privacyd /root/out/bi-privacy'
    mv "$work/root/out" "$built"
fi

in_rootfs getent group bi-privacy >/dev/null || in_rootfs groupadd --system bi-privacy
install -D -m644 "$built/bi-clipboard.so" "$ROOTFS/usr/lib/x86_64-linux-gnu/qt6/plugins/kwin/plugins/bi-clipboard.so"
install -m644 "$built/libbiletters.so" "$ROOTFS/usr/lib/x86_64-linux-gnu/fcitx5/libbiletters.so"
install -D -m644 "$built/guard.bpf.o" "$ROOTFS/usr/lib/bi-os/guard.bpf.o"
install -D -m644 -t "$ROOTFS/usr/lib/bi-os" "$built/installer-legend.so"
install -m755 "$built/bi-privacyd" "$ROOTFS/usr/lib/bi-os/bi-privacyd"
install -m755 "$built/bi-privacy" "$ROOTFS/usr/bin/bi-privacy"
in_rootfs chgrp bi-privacy /usr/bin/bi-privacy
chmod 2755 "$ROOTFS/usr/bin/bi-privacy"
in_rootfs systemctl enable --quiet bi-privacyd.service
log "privacy guard for KWin $kwin"
