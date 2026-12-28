#!/usr/bin/env bash
# Build the Soia media player from its source, with a copy of mpv of its own and Ubuntu's FFmpeg.
#
# The files that its author publishes are not signed, report an installation number
# to the author's server every day, and carry their own FFmpeg, which would miss
# Ubuntu's security updates. One part, libsoia_utils, exists as a binary only. It draws
# through functions that mpv does not offer to others, so Soia needs mpv with a small patch:
# build/patches/mpv-soia.patch. The version is the one that Ubuntu has.
set -euo pipefail
. "$TOP/build/lib.sh"

version=0.2.15
soia=b15ca4eecd32164f2ae1edc31362cc93cf9c8f3f   # github.com/FengZeng/soia, tag v0.2.15
utils=dfd4507e24a6c528fe4f58b7ba021084857b0c1e  # github.com/FengZeng/mpv, tag v0.41.0-r24
utils_sha256=850b03c9352418ada3437d3c87333b7a31597cf0d897a7dccd49712e9359df77
mpv=0.41.0
mpv_sha256=4f900c91f9fdb36bc6442968775910aa8c0f67dade72a3d51a4b0c2b39af02da  # from the signed package lists of Ubuntu 26.04
pnpm=10.30.3
pnpm_sha512=yWHR4KLY41TsqlFmuCJRZmi39Ey1vZUSLVkN2Bki9gb1RzttI+xKW+Bef80Y6EiNR9l4u+mBhy8RRdBumnQAFw==

cache=$OUT/downloads/soia
package=$cache/soia-$(cat "$0" "$TOP"/build/patches/{mpv-soia,soia}.patch | sha256sum | cut -c1-12).deb
if [ ! -e "$package" ]; then
    mkdir -p "$cache"
    # A small Ubuntu 26.04 of its own, so that the result fits the image exactly
    # and nothing else is needed on the computer that builds.
    work=$(mktemp -d "$OUT/soia.XXXX")
    trap 'rm -rf --one-file-system "$work"' EXIT
    chmod 755 "$work"
    log "Soia $version: preparing a place to build it"
    mmdebstrap --mode=root --variant=apt --arch=amd64 --quiet --aptopt='APT::Install-Recommends "false"' \
        --include=build-essential,ca-certificates,cargo,file,git,libarchive-dev,libass-dev,libavcodec-dev,libavdevice-dev,libavfilter-dev,libavformat-dev,libavutil-dev,libdisplay-info-dev,libdrm-dev,libegl-dev,libgbm-dev,libgl-dev,libjpeg-dev,liblcms2-dev,liblua5.2-dev,libpipewire-0.3-dev,libplacebo-dev,libpulse-dev,librsvg2-dev,libswresample-dev,libswscale-dev,libuchardet-dev,libva-dev,libvulkan-dev,libwayland-dev,libwebkit2gtk-4.1-dev,libxkbcommon-dev,meson,ninja-build,nodejs,patch,patchelf,pkg-config,wayland-protocols,xdg-utils \
        --components=main,universe resolute "$work" \
        'deb http://archive.ubuntu.com/ubuntu resolute main universe' \
        'deb http://archive.ubuntu.com/ubuntu resolute-updates main universe' \
        'deb http://security.ubuntu.com/ubuntu resolute-security main universe'
    if [ -n "${BI_EXTRA_CA:-}" ]; then
        cp "$BI_EXTRA_CA" "$work/usr/local/share/ca-certificates/extra.crt"
        chroot "$work" update-ca-certificates >/dev/null 2>&1
    fi
    cp -L /etc/resolv.conf "$work/etc/resolv.conf"
    curl -fsSL --retry 4 -o "$work/root/pnpm.tgz" "https://registry.npmjs.org/pnpm/-/pnpm-$pnpm.tgz"
    [ "$(openssl dgst -sha512 -binary "$work/root/pnpm.tgz" | base64 -w0)" = "$pnpm_sha512" ] || die "pnpm does not match its checksum"

    curl -fsSL --retry 4 -o "$work/root/mpv.tar.gz" "http://archive.ubuntu.com/ubuntu/pool/universe/m/mpv/mpv_$mpv.orig.tar.gz"
    sha256sum --check --quiet <<<"$mpv_sha256  $work/root/mpv.tar.gz" || die "mpv does not match its checksum"
    cp "$TOP"/build/patches/{mpv-soia,soia}.patch "$work/root/"

    log "Soia $version: building"
    cat >"$work/root/build.sh" <<EOF
set -euo pipefail
cd /root
fetch() { git init -q "\$1"; git -C "\$1" fetch -q --depth 1 "https://github.com/FengZeng/\$2" "\$3"; git -C "\$1" checkout -q FETCH_HEAD; }
fetch soia soia $soia
fetch utils mpv $utils
echo "$utils_sha256  utils/vendor/soia_utils/x86_64-unknown-linux-gnu/libsoia_utils.so" | sha256sum --check --quiet
tar -xzf pnpm.tgz
printf '#!/bin/sh\nexec node /root/package/bin/pnpm.cjs "\$@"\n' >/usr/local/bin/pnpm
chmod +x /usr/local/bin/pnpm

mkdir mpv
tar -xzf mpv.tar.gz -C mpv --strip-components=1
patch -d mpv -p1 --quiet <mpv-soia.patch
# What is still missing in it afterwards is in libsoia_utils.
meson setup mpv/out mpv --buildtype=release -Db_lundef=false -Dauto_features=disabled -Dlibmpv=true -Dcplayer=false \\
    -Dgl=enabled -Dplain-gl=enabled -Degl=enabled -Dvulkan=enabled -Dwayland=enabled -Ddrm=enabled -Dgbm=enabled -Dvaapi=enabled -Dvaapi-wayland=enabled \\
    -Dlua=enabled -Dpipewire=enabled -Dpulse=enabled -Dlibarchive=enabled -Djpeg=enabled -Dlcms2=enabled -Duchardet=enabled -Diconv=enabled -Dzlib=enabled >meson.log || { tail -20 meson.log; exit 1; }
meson compile -C mpv/out >meson.log || { tail -40 meson.log; exit 1; }

cd soia
git apply ../soia.patch
mkdir -p src-tauri/libs/mpv
cp ../utils/vendor/soia_utils/x86_64-unknown-linux-gnu/libsoia_utils.so src-tauri/libs/mpv/
ln -s /root/mpv/out/libmpv.so src-tauri/libs/mpv/
ln -s /usr/lib/x86_64-linux-gnu/lib{avcodec,avformat,avutil,swscale}.so src-tauri/libs/mpv/
pnpm install --frozen-lockfile --ignore-scripts
pnpm exec tauri build --bundles deb --config '{"plugins":{"updater":{"endpoints":[]}}}'
strip src-tauri/target/release/soia

# Our own package around it: with the exact libraries it needs, and nothing else.
root=/root/deb
mkdir -p \$root/DEBIAN debian
dpkg-deb -x src-tauri/target/release/bundle/deb/*.deb \$root
install -m755 src-tauri/target/release/soia \$root/usr/bin/soia
install -D -m644 src-tauri/libs/mpv/libsoia_utils.so \$root/usr/lib/soia/libsoia_utils.so
install -m644 "\$(readlink -f /root/mpv/out/libmpv.so.2)" \$root/usr/lib/soia/libmpv.so.2
strip --strip-unneeded \$root/usr/lib/soia/libmpv.so.2
for file in \$root/usr/bin/soia \$root/usr/lib/soia/*; do patchelf --force-rpath --set-rpath /usr/lib/soia \$file; done
rm \$root/usr/share/applications/*.desktop
printf 'Source: soia\n\nPackage: soia\nArchitecture: amd64\n' >debian/control
depends=\$(dpkg-shlibdeps -O --ignore-missing-info -l\$root/usr/lib/soia \$root/usr/bin/soia \$root/usr/lib/soia/* | sed -n 's/^shlibs:Depends=//p')
cat >\$root/DEBIAN/control <<END
Package: soia
Version: $version-1bi2
Architecture: amd64
Maintainer: bi-os
Section: video
Priority: optional
Homepage: https://github.com/FengZeng/soia
Depends: \$depends
Description: Media player based on mpv
 Built for bi-os from the author's source.
END
echo 'activate-noawait ldconfig' >\$root/DEBIAN/triggers
dpkg-deb --build --root-owner-group \$root /root/soia.deb
EOF
    # shellcheck disable=SC2154  # the proxy may well be unset
    chroot "$work" /usr/bin/env -i PATH=/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin HOME=/root LC_ALL=C.UTF-8 CI=true \
        ${https_proxy:+https_proxy="$https_proxy"} NODE_EXTRA_CA_CERTS=/etc/ssl/certs/ca-certificates.crt \
        CARGO_HTTP_CAINFO=/etc/ssl/certs/ca-certificates.crt bash /root/build.sh
    mv "$work/root/soia.deb" "$package"
fi

cp "$package" "$ROOTFS/root/soia.deb"
in_rootfs dpkg -i /root/soia.deb >/dev/null || die "Soia needs libraries that the image does not have; see build/packages/apps.list"
rm "$ROOTFS/root/soia.deb"
log "Soia $version"
