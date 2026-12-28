# shellcheck shell=bash
# Shared helpers for the build stages.

log() { printf '\033[1;36m==>\033[0m %s\n' "$*" >&2; }
# Something the user should know when the build is over; build.sh shows it again at the end.
warn() { printf '\033[1;33mwarning:\033[0m %s\n' "$*" >&2; mkdir -p "$OUT"; printf '%s\n' "$*" >>"$OUT/warnings"; }
die() { printf '\033[1;31merror:\033[0m %s\n' "$*" >&2; exit "${2:-1}"; }

# verify_key FILE FINGERPRINT[,FINGERPRINT...]: succeed only when the primary keys
# in FILE are exactly the pinned ones, no fewer and no more.
verify_key() {
    local found wanted
    found=$(gpg --batch --show-keys --with-colons "$1" 2>/dev/null |
        awk -F: '$1 == "pub" { want = 1 } $1 == "fpr" && want { print $10; want = 0 }' | sort) || return 1
    wanted=$(tr ',' '\n' <<<"$2" | sort)
    [ -n "$found" ] && [ "$found" = "$wanted" ] || return 1
}

in_rootfs() { chroot "$ROOTFS" /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root LC_ALL=C.UTF-8 DEBIAN_FRONTEND=noninteractive "$@"; }

# Print the package names in the given list files, comma separated.
read_packages() { sed 's/#.*//' "$@" | tr -s ' \t\n' '\n' | sed '/^$/d' | sort -u | paste -sd,; }

# Ubuntu drops a version from its archive when a newer one is out. The versions that bi-os
# patches (build/repos/patched) are still to be had from the archive as it was on this day.
DATED=https://snapshot.ubuntu.com/ubuntu/20261222T000000Z
# dated_archive deb|deb-src [OPTIONS]: print the line for apt, or nothing when it is out of reach.
dated_archive() {
    curl -fsSL --retry 3 -o /dev/null "$DATED/dists/resolute-updates/InRelease" ||
        { warn "snapshot.ubuntu.com did not answer: KWin is the version that Ubuntu has today, whether or not our correction fits it."; return 0; }
    echo "$1 ${2:+$2 }$DATED resolute-updates main universe"
}

# Print the first path that exists.
first_file() {
    local f
    for f in "$@"; do [ -e "$f" ] && { echo "$f"; return; }; done
    die "none of these exist: $*"
}

# What a base was made of. One that is made of something else is not used again.
base_state() {
    echo "$BI_KERNEL $(cat "$TOP"/build/packages/*.list "$TOP"/build/repos/{sources.list.in,preferences,patched} | sha256sum | cut -c1-16)"
}
