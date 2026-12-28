#!/usr/bin/env bash
# Note## (notesharp), the text editor. It is plain Python, taken at a commit whose
# source was read before: no network access, and no program is started by itself.
# Its libraries are Ubuntu's; the binary that its author ships next to it is not used.
set -euo pipefail
. "$TOP/build/lib.sh"
commit=b497b13a0e38e2181e79dcd214be19bed12724df  # github.com/mamsoft73/notesharp, tag v1.1.0

source=$OUT/downloads/notesharp-$commit
if [ ! -d "$source" ]; then
    work=$(mktemp -d "$OUT/notesharp.XXXX")
    trap 'rm -rf "$work"' EXIT
    git init -q "$work"
    git -C "$work" fetch -q --depth 1 https://github.com/mamsoft73/notesharp "$commit" || die "cannot download Note##"
    git -C "$work" checkout -q FETCH_HEAD
    mkdir -p "$OUT/downloads"
    rm -rf "$work/.git"
    chmod 755 "$work"
    mv "$work" "$source"
fi

target=$ROOTFS/usr/lib/python3/dist-packages/notesharp
rm -rf "$target"
cp -r --no-preserve=ownership "$source/notesharp" "$target"
find "$target" -name __pycache__ -prune -exec rm -r {} +
install -D -m644 "$source/notesharp/resources/notesharp.svg" "$ROOTFS/usr/share/icons/hicolor/scalable/apps/notesharp.svg"
install -D -m644 "$source/LICENSE" "$ROOTFS/usr/share/doc/notesharp/copyright"
printf '#!/bin/sh\nexec /usr/bin/python3 -m notesharp "$@"\n' >"$ROOTFS/usr/bin/notesharp"
chmod 755 "$ROOTFS/usr/bin/notesharp"

# Dark from the start, like the rest of the desktop.
sed -i 's|"general/dark_mode": False|"general/dark_mode": True|; s|"style/theme": "Default"|"style/theme": "Obsidian"|; s|"editing/font_family": ""|"editing/font_family": "JetBrains Mono"|' "$target/config.py"
[ "$(grep -cE '"(general/dark_mode": True|style/theme": "Obsidian|editing/font_family": "JetBrains Mono)' "$target/config.py")" = 3 ] ||
    die "Note## changed its settings"
# Vietnamese goes in quickly and safely: see the head of that file.
install -m644 "$TOP/src/notesharp/input_method.py" "$target/input_method.py"
sed -i 's|^class Editor(QsciScintilla):$|class Editor(InputMethodEditor):|; s|^from notesharp.sci import S, PosMapper$|from notesharp.input_method import InputMethodEditor\n&|' "$target/editor.py"
[ "$(grep -c '^class Editor(InputMethodEditor):$\|^from notesharp.input_method import InputMethodEditor$' "$target/editor.py")" = 2 ] ||
    die "Note## changed its editor"
in_rootfs python3 -m compileall -q /usr/lib/python3/dist-packages/notesharp
log "Note## 1.1.0"
