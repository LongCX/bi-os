#!/usr/bin/env bash
# The remote desktop server as its maker publishes it loses every letter that no key has ("ế" from
# the keyboard of a phone), puts the pointer in the wrong place unless the screen is at 100%, can
# leave a phone with an old picture, and tears that of a computer into slanted lines when its width
# is no multiple of 64. Build its released source again with these corrected
# (build/patches/lamco.patch), and put that program in place of the original one. The package
# stays, with its settings window and services, and is held back: an update would undo this.
#
# Licence: BUSL 1.1. It allows changes, and use on one computer at a time for free.
set -euo pipefail
. "$TOP/build/lib.sh"

release=1.4.6
commit=372b715d1beed086ceb2fb57b6fa0d00b1c10603  # github.com/lamco-admin/lamco-rdp-server, tag v1.4.6
# It asks for a newer compiler than Ubuntu 26.04 has. From static.rust-lang.org/dist.
rust=1.95.0
declare -A parts=(
    [rustc]=8426a3d170a5879f5682f5fbdd024a1779b3951e7baba685af2d6dc32a6dfc15
    [cargo]=e74edd2cf7d0f1f1383b4f00eb90c843750bc489e2ccf7214e6476678a907425
    [rust-std]=047ea7098803d3500fa1072e9cee5392697e21525559e4458128a2bf874aa382
)

there=$(dpkg-query --admindir="$ROOTFS/var/lib/dpkg" -W -f='${Version}' lamco-rdp-server)
cache=$OUT/downloads/lamco
built=$cache/lamco-rdp-server-$(cat "$0" "$TOP/build/patches/lamco.patch" "$TOP/build/patches/ironrdp.patch" | sha256sum | cut -c1-12)
if [ "${there%-*}" != "$release" ]; then
    warn "lamco-rdp-server $there goes in as its maker made it: build/patches/lamco.patch is for $release. Letters from a phone's keyboard get lost, unless this version has learned it."
    exit 0
fi
if [ ! -f "$built" ]; then
    mkdir -p "$cache"
    work=$(mktemp -d "$OUT/lamco.XXXX")
    trap 'rm -rf --one-file-system "$work"' EXIT
    chmod 755 "$work"
    log "Remote desktop server $release: preparing a place to build it"
    mmdebstrap --mode=root --variant=apt --arch=amd64 --quiet --aptopt='APT::Install-Recommends "false"' \
        --include=build-essential,ca-certificates,clang,cmake,git,libdbus-1-dev,libfuse3-dev,libgbm-dev,libpam0g-dev,libpipewire-0.3-dev,libspa-0.2-dev,libssl-dev,libva-dev,libwayland-dev,libxkbcommon-dev,nasm,patch,pkgconf \
        --components=main,universe resolute "$work" \
        'deb http://archive.ubuntu.com/ubuntu resolute main universe' \
        'deb http://archive.ubuntu.com/ubuntu resolute-updates main universe' \
        'deb http://security.ubuntu.com/ubuntu resolute-security main universe'
    if [ -n "${BI_EXTRA_CA:-}" ]; then
        cp "$BI_EXTRA_CA" "$work/usr/local/share/ca-certificates/extra.crt"
        chroot "$work" update-ca-certificates >/dev/null 2>&1
    fi
    cp -L /etc/resolv.conf "$work/etc/resolv.conf"
    for part in "${!parts[@]}"; do
        file=$part-$rust-x86_64-unknown-linux-gnu.tar.xz
        curl -fsSL --retry 4 -o "$work/root/$file" "https://static.rust-lang.org/dist/$file"
        sha256sum --check --quiet <<<"${parts[$part]}  $work/root/$file" || die "$file does not match its checksum"
    done
    cp "$TOP/build/patches/"{lamco,ironrdp}.patch "$work/root/"
    log "Remote desktop server $release: building, this takes some minutes"
    cat >"$work/root/build.sh" <<END
set -euo pipefail
cd /root
for file in *.tar.xz; do tar -xJf "\$file"; "./\${file%.tar.xz}/install.sh" --prefix=/opt/rust --disable-ldconfig >/dev/null; rm -r "\$file" "\${file%.tar.xz}"; done
git init -q server
git -C server fetch -q --depth 1 https://github.com/lamco-admin/lamco-rdp-server $commit
git -C server checkout -q FETCH_HEAD
cd server
patch -p1 --fuzz=0 --quiet <../lamco.patch
# The library is fetched by its commit. Cargo does not look at the files again, so they can be corrected there.
cargo fetch --locked --quiet
patch -d "\$(ls -d ~/.cargo/git/checkouts/ironrdp-*/*/ | head -1)" -p1 --fuzz=0 --quiet <../ironrdp.patch
# Without its settings window, which stays the original one.
cargo build --release --locked --quiet --bin lamco-rdp-server --no-default-features \\
    --features pam-auth,h264,wayland,wl-clipboard,portal-generic,libei,opus-libopus,metrics-server,vaapi
END
    # Rust finds its own parts by way of /proc. This one is gone together with the last program in it.
    # shellcheck disable=SC2154  # the proxy may well be unset
    unshare --mount --pid --fork --kill-child --mount-proc="$work/proc" chroot "$work" /usr/bin/env -i PATH=/opt/rust/bin:/usr/sbin:/usr/bin:/sbin:/bin HOME=/root LC_ALL=C.UTF-8 \
        ${https_proxy:+https_proxy="$https_proxy"} CARGO_HTTP_CAINFO=/etc/ssl/certs/ca-certificates.crt CARGO_NET_GIT_FETCH_WITH_CLI=true \
        CARGO_PROFILE_RELEASE_LTO=thin CARGO_PROFILE_RELEASE_CODEGEN_UNITS=4 bash /root/build.sh
    mv "$work/root/server/target/release/lamco-rdp-server" "$built"
fi

install -m755 "$built" "$ROOTFS/usr/bin/lamco-rdp-server"
in_rootfs /usr/bin/lamco-rdp-server --version >/dev/null || die "the remote desktop server needs libraries that the image does not have"
in_rootfs apt-mark hold lamco-rdp-server >/dev/null
log "Remote desktop server $release with the corrections of bi-os"
