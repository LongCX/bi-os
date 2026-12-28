#!/usr/bin/env bash
# Put KDE Plasma on hold: see build/repos/held. The packages that bi-os corrects itself are held
# by the steps that correct them.
set -euo pipefail
. "$TOP/build/lib.sh"

mapfile -t packages < <(dpkg-query --admindir="$ROOTFS/var/lib/dpkg" -W -f='${source:Package} ${Package}\n' |
    awk 'NR == FNR { if ($1 !~ /^#/ && NF) keep[$1]; next } $1 in keep { print $2 }' "$TOP/build/repos/held" -)
[ "${#packages[@]}" -gt 60 ] || die "only ${#packages[@]} packages to hold: does build/repos/held still name Plasma's sources?"
in_rootfs apt-mark hold "${packages[@]}" >/dev/null
log "${#packages[@]} packages of KDE Plasma stay as they are on an installed system"
