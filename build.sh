#!/usr/bin/env bash
# Build the bi-os image. Usage: sudo ./build.sh [all|rootfs|iso]
#   rootfs  install the packages and apply our configuration
#   iso     pack out/rootfs into out/bi-os.iso
#
# BI_KERNEL=hwe73      signed 7.3 kernel from Ubuntu 26.10 (default)
#           lts        signed kernel that Ubuntu 26.04 shipped with
#           mainline   newest stable kernel, unsigned: Secure Boot must be off
# BI_REUSE_BASE=1  reuse the package download from the last build (for development;
#                  leave it unset for a monthly rebuild, so updates are picked up)
set -euo pipefail
TOP=$(cd "$(dirname "$0")" && pwd)
export TOP OUT=${BI_OUT:-$TOP/out}
export BASE=$OUT/base ROOTFS=$OUT/rootfs ISO=${BI_ISO:-$OUT/bi-os.iso}
. "$TOP/build/lib.sh"

case "${1:-all}" in
    all) stages=(10-rootfs 20-overlay 31-opensnitch 32-firewall 33-soia 34-notesharp 34-winegui 35-fonts 36-brave 37-privacy 38-lamco 38-tldr 39-hold 39-kwin 40-squashfs 50-iso) ;;
    rootfs) stages=(10-rootfs 20-overlay 31-opensnitch 32-firewall 33-soia 34-notesharp 34-winegui 35-fonts 36-brave 37-privacy 38-lamco 38-tldr 39-hold 39-kwin) ;;
    iso) stages=(40-squashfs 50-iso) ;;
    *) die "usage: ./build.sh [all|rootfs|iso]" 2 ;;
esac
export BI_KERNEL=${BI_KERNEL:-hwe73}
case $BI_KERNEL in
    hwe73 | lts) ;;
    mainline) log "Unsigned kernel: disable Secure Boot on the computer that will run this image" ;;
    *) die "BI_KERNEL must be hwe73, lts or mainline" 2 ;;
esac

[ "$(id -u)" = 0 ] || die "run as root: sudo ./build.sh"
for tool in mmdebstrap mksquashfs xorriso mcopy mkfs.vfat gpg curl go rsync cabextract Xvfb xdotool protoc patch xz gcc nm git pkg-config; do
    command -v "$tool" >/dev/null || die "missing '$tool'. See README.md for the packages to install."
done

mkdir -p "$OUT"
rm -f "$OUT/warnings"
for stage in "${stages[@]}"; do
    log "$stage"
    bash "$TOP/build/stages/$stage.sh"
done
if [ -s "$OUT/warnings" ]; then
    log "The build is finished, but take note:"
    sort -u "$OUT/warnings" | sed 's/^/    - /' >&2
fi
