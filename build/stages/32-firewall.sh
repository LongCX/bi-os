#!/usr/bin/env bash
# The lists with which the firewall explains who is at the other end, and which sites
# its normal mode trusts. The same program fetches them later on, once a week.
set -euo pipefail
. "$TOP/build/lib.sh"

target=$ROOTFS/usr/share/bi-os/firewall
mkdir -p "$target"
install -m644 "$TOP/build/firewall-own.json" "$target/own.json"
cache=$OUT/downloads/firewall
if [ "${BI_REUSE_BASE:-}" != 1 ] || [ ! -e "$cache/built" ]; then
    rm -rf "$cache"
    mkdir -p "$OUT/downloads"
    (cd "$TOP/src" && python3 -c 'import sys; from pathlib import Path; from bi_firewall import update
update.make(Path(sys.argv[1]), own=Path(sys.argv[2]))' "$cache" "$target/own.json") || die "cannot make the firewall's lists"
fi
cp -r --no-preserve=ownership "$cache/." "$target/"
# Lists that were downloaded for an earlier build were sorted by the rules of that time.
(cd "$TOP/src" && python3 -c 'import json, sys; from pathlib import Path; from bi_firewall import data
own = json.loads((Path(sys.argv[1]) / "own.json").read_text())
data.tighten(Path(sys.argv[1]), extra=own["categories"], trust=own["trusted"], distrust=own["not_trusted"])' "$target") || die "cannot sort the firewall's lists"
log "Firewall lists of $(cat "$target/built"): $(grep -c '^0' "$target/trusted/domains.txt") trusted sites"
