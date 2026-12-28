#!/usr/bin/env bash
# Pack out/rootfs and pull out the kernel and initrd the boot menu needs.
set -euo pipefail
. "$TOP/build/lib.sh"

# Tell systemd that nothing changed since the last start. Otherwise every clean
# session rebuilds the library cache first.
in_rootfs /usr/lib/systemd/systemd-update-done

tree=$OUT/iso
rm -rf "$tree"
mkdir -p "$tree/casper" "$tree/.disk"

kernel=$(find "$ROOTFS/boot" -maxdepth 1 -name 'vmlinuz-*' | sort -V | tail -1)
[ -n "$kernel" ] || die "no kernel in $ROOTFS/boot"
version=${kernel##*/vmlinuz-}
install -m644 "$kernel" "$tree/casper/vmlinuz"
install -m644 "$ROOTFS/boot/initrd.img-$version" "$tree/casper/initrd"

mksquashfs "$ROOTFS" "$tree/casper/filesystem.squashfs" -noappend -no-progress -quiet \
    -comp zstd -Xcompression-level "${BI_ZSTD_LEVEL:-19}" -b 1M \
    -wildcards -e 'boot/initrd.img*' 'tmp/*' 'run/*'
du -sx --block-size=1 "$ROOTFS" | cut -f1 >"$tree/casper/filesystem.size"
