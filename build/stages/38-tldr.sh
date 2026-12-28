#!/usr/bin/env bash
# The short manual pages that "man" shows: https://tldr.sh, CC BY 4.0.
set -euo pipefail
. "$TOP/build/lib.sh"

commit=8f429a0d92bde95296de63c566b5fdcd326f6f59   # github.com/tldr-pages/tldr
pages=$OUT/downloads/tldr/$commit
if [ ! -d "$pages" ]; then
    work=$(mktemp -d)
    trap 'rm -rf "$work"' EXIT
    git clone -q --depth 1 --filter=blob:none --no-checkout https://github.com/tldr-pages/tldr "$work" ||
        die "cannot reach the tldr pages"
    git -C "$work" fetch -q --depth 1 --filter=blob:none origin "$commit" || die "the tldr pages have no version $commit"
    git -C "$work" sparse-checkout set pages/common pages/linux
    git -C "$work" checkout -q "$commit"
    mkdir -p "$OUT/downloads/tldr"
    mkdir "$work/ready"
    mv "$work/pages" "$work/ready/pages.en"
    mv "$work/LICENSE.md" "$work/ready/"
    mv "$work/ready" "$pages"
fi
rm -rf "$ROOTFS/usr/share/bi-os/tldr"
mkdir -p "$ROOTFS/usr/share/bi-os/tldr"
cp -r --no-preserve=ownership "$pages" "$ROOTFS/usr/share/bi-os/tldr/tldr-pages"
ln -sf /usr/bin/batcat "$ROOTFS/usr/local/bin/bat"
ln -sf /usr/bin/fdfind "$ROOTFS/usr/local/bin/fd"
log "tldr: $(find "$pages" -name '*.md' | wc -l) pages"
