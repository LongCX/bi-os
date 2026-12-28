#!/usr/bin/env bash
# Wine GUI, for Windows programs: the package of its release, and what it needs from Ubuntu.
# A package in packages/ is used instead of the release, for a build of your own.
# Wine itself (1.5 GB) is not in the image. Wine GUI installs it at a click.
set -euo pipefail
. "$TOP/build/lib.sh"

release=1.0.0
# The SHA-256 of wine-gui_1.0.0_amd64.deb in that release.
sha256=de40184b4b6f1b1109936373a8403510fdea61b290f7db64e3e806e460a48d38
url=https://github.com/LongCX/wine-gui/releases/download/v$release/wine-gui_${release}_amd64.deb

mapfile -t found < <(find "$TOP/packages" -name 'wine-gui_*_amd64.deb')
[ "${#found[@]}" -le 1 ] || die "packages/ holds ${#found[@]} packages of Wine GUI instead of one"
if [ "${#found[@]}" = 0 ]; then
    [[ $sha256 =~ ^[0-9a-f]{64}$ ]] || die "no checksum for Wine GUI yet: put its .deb into packages/ (see packages/README.md)"
    deb=$OUT/downloads/wine-gui_${release}_amd64.deb
    mkdir -p "$OUT/downloads"
    if ! echo "$sha256  $deb" | sha256sum --check --status 2>/dev/null; then
        log "Wine GUI $release: downloading"
        curl -fsSL --retry 3 -o "$deb" "$url" || die "cannot download $url"
        echo "$sha256  $deb" | sha256sum --check --status || die "$url is not the file that was expected"
    fi
    found=("$deb")
else
    log "Wine GUI: using ${found[0]#"$TOP"/}, its checksum is not verified"
fi
version=$(dpkg-deb -f "${found[0]}" Version)

# Only Ubuntu's own packages are looked at, and nothing of this stays in the image.
work=$ROOTFS/root/winegui
trap 'rm -rf "$work" "$ROOTFS"/var/lib/apt/lists/* "$ROOTFS"/var/cache/apt/*.bin' EXIT
mkdir -p "$work/parts"
cp "${found[0]}" "$work/wine-gui.deb"
grep -E '^deb .*(archive|security)\.ubuntu\.com/ubuntu/? resolute' "$ROOTFS/etc/apt/sources.list" >"$work/sources.list"
mkdir -p "$ROOTFS/run/systemd/resolve"
[ ! -e /etc/resolv.conf ] || cp -L /etc/resolv.conf "$ROOTFS/run/systemd/resolve/stub-resolv.conf"
apt() {
    in_rootfs ${http_proxy:+http_proxy="$http_proxy"} ${https_proxy:+https_proxy="$https_proxy"} apt-get -q -o Dir::Etc::SourceList=/root/winegui/sources.list \
        -o Dir::Etc::SourceParts=/root/winegui/parts -o APT::Sandbox::User=root -o Acquire::Languages=none -o Acquire::Retries=3 "$@"
}
log "Wine GUI: looking up what it needs"
apt update >"$OUT/winegui.log" 2>&1 || { tail -5 "$OUT/winegui.log" >&2; die "cannot reach Ubuntu's packages"; }
apt install -y --no-install-recommends /root/winegui/wine-gui.deb >>"$OUT/winegui.log" 2>&1 ||
    { tail -15 "$OUT/winegui.log" >&2; die "Wine GUI could not be installed: see $OUT/winegui.log"; }
in_rootfs apt-get clean
# shellcheck disable=SC2016  # for dpkg-query
[ "$(in_rootfs dpkg-query -W -f='${db:Status-Status} ${Version}' wine-gui)" = "installed $version" ] || die "Wine GUI is not installed"
log "Wine GUI $version"
