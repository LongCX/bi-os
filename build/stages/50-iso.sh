#!/usr/bin/env bash
# Make a UEFI ISO that starts through Ubuntu's signed shim and GRUB.
set -euo pipefail
. "$TOP/build/lib.sh"

tree=$OUT/iso
work=$(mktemp -d) && trap 'rm -rf "$work"' EXIT

echo "bi-os 26.04 LTS \"bi-os\" - Release amd64 ($(date -u +%Y%m%d))" >"$tree/.disk/info"
mkdir -p "$ROOTFS/tmp/initrd"
cp "$tree/casper/initrd" "$ROOTFS/tmp/initrd/initrd"
in_rootfs unmkinitramfs /tmp/initrd/initrd /tmp/initrd/x
find "$ROOTFS/tmp/initrd/x" -path '*/conf/uuid.conf' -exec cat {} + >"$tree/.disk/casper-uuid-generic"
rm -rf "$ROOTFS/tmp/initrd"
[ -s "$tree/.disk/casper-uuid-generic" ] || die "the initrd carries no image id"

mkdir -p "$tree/boot/grub/fonts"
install -m644 "$TOP/build/iso/grub.cfg" "$tree/boot/grub/grub.cfg"
install -m644 "$TOP/build/iso/background.png" "$tree/boot/grub/background.png"
install -m644 "$ROOTFS/usr/share/grub/unicode.pf2" "$tree/boot/grub/fonts/unicode.pf2"

signed=$ROOTFS/usr/lib
truncate -s 8M "$work/efi.img"
mkfs.vfat -n BI_EFI "$work/efi.img" >/dev/null
mmd -i "$work/efi.img" ::/EFI ::/EFI/BOOT
mcopy -i "$work/efi.img" "$(first_file "$signed"/shim/shimx64.efi.signed.latest "$signed"/shim/shimx64.efi.signed)" ::/EFI/BOOT/BOOTX64.EFI
mcopy -i "$work/efi.img" "$signed/grub/x86_64-efi-signed/gcdx64.efi.signed" ::/EFI/BOOT/grubx64.efi
mcopy -i "$work/efi.img" "$(first_file "$signed"/shim/mmx64.efi.signed "$signed"/shim/mmx64.efi)" ::/EFI/BOOT/mmx64.efi

(cd "$tree" && find . -type f ! -name md5sum.txt -print0 | sort -z | xargs -0 md5sum >"$work/md5sum.txt")
mv "$work/md5sum.txt" "$tree/md5sum.txt"

rm -f "$ISO"
xorriso -as mkisofs -quiet -iso-level 3 -r -J -joliet-long -V BI_OS \
    -partition_offset 16 \
    -append_partition 2 C12A7328-F81F-11D2-BA4B-00A0C93EC93B "$work/efi.img" -appended_part_as_gpt \
    -e --interval:appended_partition_2:all:: -no-emul-boot \
    -o "$ISO" "$tree"
(cd "$(dirname "$ISO")" && sha256sum "$(basename "$ISO")" >"$(basename "$ISO").sha256")
log "built $ISO ($(numfmt --to=si "$(stat -c %s "$ISO")"))"
