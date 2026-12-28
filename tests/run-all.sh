#!/usr/bin/env bash
# Build the image and run the tests. For a computer with KVM. The installation to a disk is
# not among them, it takes the longest: sudo tests/run-all.sh install
# Nor are Windows programs at the firewall, for which Wine is fetched: sudo tests/run-all.sh windows
# Everything stays in out/: the tests only use files as disks, never a real one.
#
#   sudo tests/run-all.sh              build, then all tests
#   sudo tests/run-all.sh typing lock  only these groups, on the image that is there
set -uo pipefail
cd "$(dirname "$0")/.." || exit
groups=(network remote vault privacy typing live update apps media lock screen)
results=$PWD/out/test-results
packages=(7zip cabextract cryptsetup-bin curl dosfstools fdisk gcc gdisk git golang-go gpg libmnl-dev libnetfilter-queue-dev
    mmdebstrap mtools openssl ovmf patch pkg-config protobuf-compiler python3-pytest python3-websockets qemu-system-x86 rsync
    squashfs-tools ubuntu-keyring wimtools xdotool xorriso xauth xvfb xz-utils)

# Everything the build downloads from. A name server or an ad blocker that refuses one of them stops it.
sites=(archive.ubuntu.com security.ubuntu.com snapshot.ubuntu.com ngosen.github.io brave-browser-apt-release.s3.brave.com
    download.onlyoffice.com syncthing.net downloads.claude.ai dl.google.com packages.microsoft.com download.docker.com github.com
    raw.githubusercontent.com proxy.golang.org sum.golang.org static.rust-lang.org index.crates.io static.crates.io registry.npmjs.org
    downloads.sourceforge.net fonts.gstatic.com publicsuffix.org tranco-list.eu iptoasn.com dsi.ut-capitole.fr staticcdn.duckduckgo.com
    clients2.google.com tldr.sh apt.lamco.ai pkgs.tailscale.com dl.winehq.org)

stop() { echo "$*" >&2; exit 1; }
[ "$(id -u)" = 0 ] || stop "Run it as root: sudo $0"
[ -w /dev/kvm ] || stop "There is no /dev/kvm: without it the tests take seven hours."
case $PWD in /mnt/*) stop "Clone the repository into your Linux home folder, not under /mnt." ;; esac
mkdir -p "$results"
started=$(date +%s)
minutes() { echo $((($(date +%s) - $1) / 60)); }
note() { echo "$*" | tee -a "$results/summary.txt"; }

if [ $# -gt 0 ]; then
    groups=("$@")
else
    room=30
    [ "${BI_REUSE_BASE:-}" != 1 ] || room=18  # what an earlier try has left is used again
    [ "$(df --output=avail -BG . | tail -1 | tr -dc 0-9)" -ge "$room" ] || stop "$room GB of free space are needed here."
    : >"$results/summary.txt"
    : >"$results/reasons.txt"
    note "commit $(git -c safe.directory='*' rev-parse --short HEAD), $(nproc) processors, $(free -g | awk '/^Mem/ { print $2 }') GB of memory"
    apt-get update -q >"$results/packages.log" 2>&1
    apt-get install -y -q "${packages[@]}" >>"$results/packages.log" 2>&1 || stop "Packages are missing: see $results/packages.log"
    apt-get install -y -q freerdp3-x11 >>"$results/packages.log" 2>&1 || note "no freerdp3-x11 here: nobody signs in to remote desktop"
    refused=0
    for site in "${sites[@]}"; do
        # Any answer will do, also "not found".
        curl -sI --retry 2 --retry-connrefused -m 20 -o /dev/null "https://$site/" || curl -sI -m 20 -o /dev/null "http://$site/" || {
            note "cannot reach $site: your name server says $(getent ahostsv4 "$site" | awk 'NR == 1 { print $1 }')"
            refused=1
        }
    done
    [ "$refused" = 0 ] || stop "The build needs these sites. An address like 0.0.0.0 or 127.0.0.1, or none, means that a DNS filter blocks it."
    echo "Building the image. The first time takes an hour or so; to watch: tail -f $results/build.log"
    # The tests know the usual account, not the one of account.sh.
    BI_ACCOUNT=0 ./build.sh >"$results/build.log" 2>&1 || { tail -15 "$results/build.log"; stop "The build failed: see $results/build.log"; }
    note "build ok, $(minutes "$started") min"
fi

# Not in /tmp, which is often kept in memory: the disks of the machines are large.
export BI_VM_TMP=$PWD/out/test-tmp/machines
run() { # run NAME PATH
    local since
    since=$(date +%s)
    rm -rf out/test-tmp
    mkdir -p "$BI_VM_TMP"
    python3 -m pytest -v -p no:cacheprovider --basetemp=out/test-tmp/files "$2" >"$results/$1.log" 2>&1
    note "$1: $(tail -1 "$results/$1.log" | tr -d =), $(minutes "$since") min"
    # Which tests, and the first lines of why: enough to look into it without the whole log.
    grep -E '^(FAILED|ERROR)' "$results/$1.log" | cut -c1-200 | tee -a "$results/summary.txt"
    grep -E '^(E  |_{3,} )' "$results/$1.log" | grep -A3 '^_' | cut -c1-300 >>"$results/reasons.txt"
    cp "$BI_VM_TMP"/bi-last-words-* "$BI_VM_TMP"/bi-half-* "$BI_VM_TMP"/bi-not-* "$results/" 2>/dev/null
}
[ $# -gt 0 ] || run image tests/image
for group in "${groups[@]}"; do run "$group" "tests/vm/test_$group.py"; done
rm -rf out/test-tmp
[ -z "${SUDO_UID:-}" ] || chown -R "$SUDO_UID" "$results"
note "done, $(minutes "$started") min. All of it is in $results"
