#!/usr/bin/env bash
# Take the fonts out of a Windows installation ISO, for the next build.
# Usage: ./windows-fonts.sh Win11.iso
set -euo pipefail

die() { echo "error: $*" >&2; exit 1; }
[ $# = 1 ] || die "usage: $0 WINDOWS.iso"
iso=$1
dest=${BI_FONTS_DIR:-$(dirname "$(readlink -f "$0")")/fonts}
[ -r "$iso" ] || die "cannot read $iso"
for tool in 7z wimlib-imagex; do
    command -v "$tool" >/dev/null || die "$tool is missing; run: sudo apt install 7zip wimtools"
done

# Windows ISOs are UDF, which 7z reads without mounting.
image=$(7z l -slt "$iso" | sed -n 's/^Path = //p' | grep -iE '^sources[/\\]install\.(wim|esd)$' | head -1 || true)
[ -n "$image" ] || die "$iso is not a Windows installation ISO"

work=$(mktemp -d "${TMPDIR:-/var/tmp}/bi-fonts.XXXXXX")
trap 'rm -rf "$work"' EXIT
echo "Reading $image (several GB, this takes a few minutes)"
7z e -y -bso0 -bsp0 -o"$work" "$iso" "$image"
wimlib-imagex extract "$work"/install.* 1 /Windows/Fonts --dest-dir="$work/out" --no-acls >/dev/null

mkdir -p "$dest"
count=0
while IFS= read -r -d '' font; do
    name=$(basename "$font")
    install -m644 "$font" "$dest/${name,,}"
    count=$((count + 1))
done < <(find "$work/out" -type f \( -iname '*.ttf' -o -iname '*.ttc' -o -iname '*.otf' \) -print0)
[ "$count" -gt 0 ] || die "no fonts were found in $iso"
echo "$count fonts are in $dest. Now run: sudo ./build.sh all"
