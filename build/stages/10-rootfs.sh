#!/usr/bin/env bash
# Install every package into out/base, then copy it to out/rootfs.
set -euo pipefail
. "$TOP/build/lib.sh"

# Kernel PPA <kernel-ppa@canonical.com>
MAINLINE_KEY=60AA7B6F30434AE68E569963E50C6A0917C622B0

keys=$(mktemp -d) && trap 'rm -rf "$keys"' EXIT
chmod 755 "$keys"
while read -r name fingerprint url; do
    case $name in ''|'#'*) continue ;; esac
    curl -fsSL --retry 3 -o "$keys/$name.raw" "$url" || die "cannot download the $name signing key"
    verify_key "$keys/$name.raw" "$fingerprint" ||
        die "the $name signing key does not match the pinned fingerprint; refusing to build"
    if grep -q 'BEGIN PGP' "$keys/$name.raw"; then
        gpg --batch --dearmor <"$keys/$name.raw" >"$keys/bi-$name.gpg"
    else
        cp "$keys/$name.raw" "$keys/bi-$name.gpg"
    fi
    rm "$keys/$name.raw"
done <"$TOP/build/repos/keys.tsv"
chmod 644 "$keys"/*.gpg

# Kernels as released on kernel.org, built by Ubuntu's kernel team.
install_mainline() {
    local site=https://kernel.ubuntu.com/mainline home version files file
    home=$(mktemp -d)
    curl -fsSL --retry 3 "https://keyserver.ubuntu.com/pks/lookup?op=get&search=0x$MAINLINE_KEY" >"$home/key" ||
        die "cannot download the mainline kernel signing key"
    verify_key "$home/key" "$MAINLINE_KEY" || die "the mainline kernel signing key is not the pinned one"
    gpg --batch --dearmor <"$home/key" >"$home/key.gpg"
    # Release candidates (v7.5-rc1) do not match; the newest may still be building.
    for version in $(curl -fsSL --retry 3 "$site/" | grep -oE 'v[0-9]+(\.[0-9]+)+/' | sort -Vur | head -5); do
        for file in CHECKSUMS CHECKSUMS.gpg; do
            curl -fsSL "$site/${version}amd64/$file" -o "$home/$file" 2>/dev/null || continue 2
        done
        gpgv --quiet --keyring "$home/key.gpg" "$home/CHECKSUMS.gpg" "$home/CHECKSUMS" ||
            die "the mainline kernel list ${version%/} has a bad signature"
        files=$(grep -oE '^[0-9a-f]{64}  linux-(image-unsigned|modules)-[^ ]*-generic_[^ ]*_amd64\.deb$' "$home/CHECKSUMS") || continue
        log "mainline kernel ${version%/}"
        mkdir -p "$1/root/kernel"
        while read -r _ file; do
            curl -fsSL --retry 3 "$site/${version}amd64/$file" -o "$1/root/kernel/$file" || die "cannot download $file"
        done <<<"$files"
        (cd "$1/root/kernel" && sha256sum --check --quiet <<<"$files") || die "a kernel download does not match its checksum"
        ROOTFS=$1 in_rootfs sh -c 'dpkg -i /root/kernel/*.deb' >/dev/null
        rm -rf "$1/root/kernel" "$home"
        return
    done
    die "no finished mainline kernel was found"
}

# 26.10 is only there for its kernel, so the other choice of signed kernel drops it.
sources() {
    if [ "$BI_KERNEL" = lts ]; then grep -v stonking; else cat; fi <"$TOP/build/repos/sources.list.in" | sed "s|@KEYS@|$1|"
}
case $BI_KERNEL in
    hwe73) kernel=,linux-image-generic-hwe-26.04 ;;
    lts) kernel=,linux-image-generic ;;
    mainline) kernel= ;;
esac

if [ "${BI_REUSE_BASE:-}" != 1 ] || [ "$(cat "$BASE/.complete" 2>/dev/null)" != "$(base_state)" ]; then
    rm -rf "$BASE"
    packages=$(read_packages "$TOP"/build/packages/*.list)$kernel
    # shellcheck disable=SC2016  # $1 is expanded by mmdebstrap, not here
    { sources "$keys"; dated_archive deb "[signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg]"; } |
        PREFS="$TOP/build/repos/preferences" PATCHED="$TOP/build/repos/patched" mmdebstrap --mode=root --variant=apt --arch=amd64 \
            --aptopt='APT::Install-Recommends "false"' \
            --setup-hook='install -D -m644 "$PREFS" "$1/etc/apt/preferences.d/bi-os"' \
            --setup-hook='install -D -m644 "$PATCHED" "$1/etc/apt/preferences.d/bi-patched"' \
            --customize-hook='chroot "$1" apt-cache madison kwin-wayland opensnitch | grep " resolute" >"$1/.offered"' \
            --include="$packages" resolute "$BASE" -
    if [ "$BI_KERNEL" = mainline ]; then install_mainline "$BASE"; fi
    base_state >"$BASE/.complete"
fi

rm -rf "$ROOTFS"
cp -a "$BASE" "$ROOTFS"
# In the finished system it is "apt-mark hold" that keeps the patched packages.
rm -f "$ROOTFS/.complete" "$ROOTFS/.offered" "$ROOTFS/etc/apt/preferences.d/bi-patched"
for name in kwin-wayland opensnitch; do
    newest=$(awk -v name="$name" '$1 == name { print $3; exit }' "$BASE/.offered" 2>/dev/null) || continue
    kept=$(dpkg-query --admindir="$BASE/var/lib/dpkg" -W -f='${Version}' "$name")
    [ "$newest" = "$kept" ] ||
        warn "Ubuntu has $name $newest by now. The image keeps $kept, which bi-os corrects; see build/repos/patched."
done
install -m644 "$keys"/bi-*.gpg "$ROOTFS/usr/share/keyrings/"
sources /usr/share/keyrings >"$ROOTFS/etc/apt/sources.list"
# Vendor packages add their own copy of the same repository; keep only ours.
rm -f "$ROOTFS"/etc/apt/sources.list.d/*
