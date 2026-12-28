#!/usr/bin/env bash
# Microsoft's free "core fonts", and any fonts the owner put in fonts/.
set -euo pipefail
. "$TOP/build/lib.sh"

dest=$ROOTFS/usr/share/fonts/truetype/windows

# Checksums are those in Ubuntu's own ttf-mscorefonts-installer package. The
# fonts' licence allows using them and forbids handing out repackaged copies,
# so they are fetched at build time and never stored in this repository.
if [ "${BI_MSFONTS:-1}" = 1 ]; then
    cache=$OUT/downloads/corefonts
    mkdir -p "$cache"
    while read -r _ name; do
        [ -e "$cache/$name" ] || [ -n "${BI_OFFLINE:-}" ] ||
            curl -fsSL --retry 4 --connect-timeout 20 -o "$cache/$name" "https://downloads.sourceforge.net/corefonts/$name" ||
            die "could not download $name; try again, or build without these fonts: BI_MSFONTS=0 ./build.sh"
    done <"$TOP/build/fonts.sha256"
    (cd "$cache" && sha256sum --check --quiet "$TOP/build/fonts.sha256") || die "a font download does not match its checksum; delete $cache"
    mkdir -p "$dest"
    for archive in "$cache"/*.exe; do
        cabextract --quiet --lowercase --filter '*.ttf' --directory "$dest" "$archive"
    done
fi

# ONLYOFFICE draws only outlines, not colour emoji, so it gets Google's outline
# emoji font in its own folder. Every other program keeps the colour one.
office=$ROOTFS/opt/onlyoffice/desktopeditors/fonts
if [ -d "$office" ]; then
    emoji=$OUT/downloads/NotoEmoji-Regular.ttf
    [ -e "$emoji" ] || curl -fsSL --retry 4 --create-dirs -o "$emoji" \
        https://fonts.gstatic.com/s/notoemoji/v65/bMrnmSyK7YY-MEu6aWjPDs-ar6uWaGWuob-r0jwv.ttf ||
        die "could not download the emoji font"
    sha256sum --check --quiet <<<"988621dc5c9a75eb6144f28faae30317a8e3421b68b28740747b3d739e2326b8  $emoji" ||
        die "the emoji font does not match its checksum; delete $emoji"
    install -m644 "$emoji" "$office/"
fi

# Copied from the owner's Windows. The same file name replaces the older free one.
fonts=${BI_FONTS_DIR:-$TOP/fonts}
if [ -d "$fonts" ]; then
    find "$fonts" -type f \( -iname '*.ttf' -o -iname '*.ttc' -o -iname '*.otf' \) -print0 |
        while IFS= read -r -d '' font; do
            name=$(basename "$font")
            install -D -m644 "$font" "$dest/${name,,}"
        done
fi
if [ -d "$dest" ]; then
    chmod 644 "$dest"/*
    log "$(find "$dest" -type f | wc -l) Windows fonts"
fi

# Without this, every clean session would rebuild the font cache.
if [ -x "$ROOTFS/usr/bin/fc-cache" ]; then in_rootfs fc-cache --system-only --force; fi
