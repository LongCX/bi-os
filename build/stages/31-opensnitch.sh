#!/usr/bin/env bash
# Replace the firewall daemon with the same version, built from Ubuntu's source,
# plus a few changes. See build/patches/opensnitch.patch.
set -euo pipefail
. "$TOP/build/lib.sh"

version=1.6.9-3ubuntu1
# From the signed package lists of Ubuntu 26.04.
checksums='045c1d290e82dab5019a865a614550a72f2b9d7f4f80cdb7920d8582f758e3c8  opensnitch_1.6.9-3ubuntu1.debian.tar.xz
9fc2fde2cb0db767d8034a2562b88851e7a6f8fb4dada8c5ea9f0514ef0edae2  opensnitch_1.6.9.orig.tar.gz'

installed=$(dpkg-query --admindir="$ROOTFS/var/lib/dpkg" -W -f='${Version}' opensnitch)
[ "$installed" = "$version" ] ||
    die "Ubuntu now ships OpenSnitch $installed. Check whether it still needs build/patches/opensnitch.patch, then update $0"

cache=$OUT/downloads/opensnitch
daemon=$cache/opensnitchd-$(cat "$0" "$TOP/build/patches/opensnitch.patch" | sha256sum | cut -c1-12)
if [ ! -x "$daemon" ]; then
    mkdir -p "$cache"
    while read -r _ file; do
        [ -e "$cache/$file" ] || curl -fsSL --retry 4 -o "$cache/$file" "http://archive.ubuntu.com/ubuntu/pool/universe/o/opensnitch/$file" ||
            die "cannot download $file"
    done <<<"$checksums"
    (cd "$cache" && sha256sum --check --quiet <<<"$checksums") || die "the OpenSnitch source does not match its checksum; delete $cache"

    work=$(mktemp -d)
    trap 'chmod -R u+w "$work"; rm -rf "$work"' EXIT
    tar -xf "$cache/${checksums##*  }" -C "$work"
    tar -xf "$cache/opensnitch_$version.debian.tar.xz" -C "$work"
    source=$(echo "$work"/opensnitch-*)
    while read -r patch; do
        case $patch in ''|'#'*) continue ;; esac
        patch -d "$source" -p1 --quiet <"$work/debian/patches/$patch"
    done <"$work/debian/patches/series"
    patch -d "$source" -p1 --quiet <"$TOP/build/patches/opensnitch.patch"
    # The code dates from 2021. What newer generators write needs a newer Go and gRPC
    # than it asks for, so use generators of its own age.
    export GOPATH=$work/go GOBIN=$work/bin GOFLAGS=-trimpath
    go install google.golang.org/protobuf/cmd/protoc-gen-go@v1.26.0
    go install google.golang.org/grpc/cmd/protoc-gen-go-grpc@v1.1.0
    (cd "$source/proto" && PATH=$GOBIN:$PATH protoc -I. ui.proto --go_out=../daemon/ui/protocol/ --go-grpc_out=../daemon/ui/protocol/ \
        --go_opt=paths=source_relative --go-grpc_opt=paths=source_relative)
    (cd "$source/daemon" && go build -ldflags='-s -w' -o "$daemon" .)
fi

# An update of the package then leaves ours in place.
in_rootfs dpkg-divert --local --rename --divert /usr/bin/opensnitchd.ubuntu --add /usr/bin/opensnitchd >/dev/null
install -m755 "$daemon" "$ROOTFS/usr/bin/opensnitchd"
# Its other parts must go on speaking the same language as this one.
in_rootfs apt-mark hold opensnitch opensnitch-ebpf-modules python3-opensnitch-ui >/dev/null
log "OpenSnitch $version with our changes"
