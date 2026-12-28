#!/usr/bin/env bash
# With the KWin of Ubuntu 26.04 screens that were switched off come on again by themselves, and a
# shared screen stutters: see build/patches/kwin.patch. Build Ubuntu's own source again with that,
# and put its library and the plugin that shares the screen in place of the originals. Updates of
# KWin are held back, as they would take this away, and the guard of the clipboard with it: it only
# fits the KWin it was built for.
set -euo pipefail
. "$TOP/build/lib.sh"

library=usr/lib/x86_64-linux-gnu/$(readlink "$ROOTFS/usr/lib/x86_64-linux-gnu/libkwin.so.6")
plugin=usr/lib/x86_64-linux-gnu/qt6/plugins/kwin/plugins/screencast.so
kwin=$(dpkg-query --admindir="$ROOTFS/var/lib/dpkg" -W -f='${Version}' libkwin6)
cache=$OUT/downloads/kwin
built=$cache/$( (echo "$kwin"; cat "$0" "$TOP/build/patches/kwin.patch") | sha256sum | cut -c1-12)
if [ ! -d "$built" ]; then
    mkdir -p "$cache"
    work=$(mktemp -d "$OUT/kwin.XXXX")
    trap 'rm -rf --one-file-system "$work"' EXIT
    chmod 755 "$work"
    log "KWin: preparing a place to build it"
    mapfile -t dated < <(dated_archive deb; dated_archive deb-src)
    mmdebstrap --mode=root --variant=apt --arch=amd64 --quiet --aptopt='APT::Install-Recommends "false"' \
        --include=build-essential,dpkg-dev,patch --components=main,universe resolute "$work" \
        'deb http://archive.ubuntu.com/ubuntu resolute main universe' \
        'deb http://archive.ubuntu.com/ubuntu resolute-updates main universe' \
        'deb http://security.ubuntu.com/ubuntu resolute-security main universe' \
        'deb-src http://archive.ubuntu.com/ubuntu resolute main universe' \
        'deb-src http://archive.ubuntu.com/ubuntu resolute-updates main universe' \
        'deb-src http://security.ubuntu.com/ubuntu resolute-security main universe' "${dated[@]}"
    cp "$TOP/build/patches/kwin.patch" "$work/root/"
    cp /etc/resolv.conf "$work/etc/resolv.conf"
    # The dated archive is only there over TLS, and nothing in this place knows whom to trust.
    cat /etc/ssl/certs/ca-certificates.crt ${BI_EXTRA_CA:+"$BI_EXTRA_CA"} >"$work/etc/apt/bi-trusted.crt"
    echo 'Acquire::https::CAInfo "/etc/apt/bi-trusted.crt";' >"$work/etc/apt/apt.conf.d/80bi-trusted"
    log "KWin $kwin: building, this takes a while"
    failed=0
    # shellcheck disable=SC2016  # for the shell inside
    chroot "$work" /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root LC_ALL=C.UTF-8 DEBIAN_FRONTEND=noninteractive \
        ${http_proxy:+http_proxy="$http_proxy"} ${https_proxy:+https_proxy="$https_proxy"} KWIN="$kwin" JOBS="${BI_JOBS:-$(nproc)}" bash --norc -euc '
        export DEB_BUILD_OPTIONS="nocheck parallel=$JOBS" DEB_BUILD_PROFILES=nocheck
        # What helps a debugger is taken out again below, and makes this several times as large
        export DEB_CFLAGS_STRIP=-g DEB_CXXFLAGS_STRIP=-g
        apt-get update -q
        apt-get build-dep -yq "kwin=$KWIN"
        cd /root
        apt-get source -q "kwin=$KWIN"
        cd kwin-*/
        patch -p1 --fuzz=0 --dry-run <../kwin.patch || exit 3
        patch -p1 --fuzz=0 <../kwin.patch
        debian/rules override_dh_auto_configure || dh_auto_configure
        cmake --build obj-* --target kwin screencast -j "$JOBS"
        mkdir /root/built
        cp -L "$(find obj-* -name libkwin.so.6)" /root/built/libkwin.so
        cp "$(find obj-* -name screencast.so)" /root/built/
        strip --strip-unneeded /root/built/*.so' || failed=$?
    [ "$failed" = 0 ] || [ "$failed" = 3 ] || die "KWin $kwin could not be built"
fi
if [ "${failed:-0}" = 3 ]; then
    warn "KWin $kwin does not fit build/patches/kwin.patch: it goes in as Ubuntu made it. Monitors that were switched off may come on again by themselves, and remote desktop stutters, unless this version already has the corrections (KDE has them from 6.8.4 on)."
elif [ ! -d "$built" ]; then
    # The programs and plugins around it are the original ones: it must offer them the same.
    offers() { nm -D --defined-only "$1" | awk '{print $NF}' | sort; }
    diff <(offers "$ROOTFS/$library") <(offers "$work/root/built/libkwin.so") >&2 || die "the new libkwin does not fit the rest of KWin"
    # KWin loads a plugin only if this name, which holds its version, is its own.
    belongs() { strings "$1" | grep -o 'org\.kde\.kwin\.PluginFactoryInterface[0-9.]*' | sort -u; }
    [ "$(belongs "$ROOTFS/$plugin")" = "$(belongs "$work/root/built/screencast.so")" ] || die "the new screencast.so is no plugin for this KWin"
    mv "$work/root/built" "$built"
fi

if [ -d "$built" ]; then
    install -m644 "$built/libkwin.so" "$ROOTFS/$library"
    install -m644 "$built/screencast.so" "$ROOTFS/$plugin"
fi
in_rootfs apt-mark hold kwin-common kwin-data kwin-wayland libkwin6 >/dev/null
[ ! -d "$built" ] || log "KWin $kwin keeps dark screens dark and shares the screen smoothly"
