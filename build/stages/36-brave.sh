#!/usr/bin/env bash
# Give every new user a Brave profile with uBlock Origin and our privacy choices.
set -euo pipefail
. "$TOP/build/lib.sh"

if [ "${BI_BRAVE_PROFILE:-1}" != 1 ]; then
    log "skipped: Brave starts with its own blocker instead of uBlock Origin"
    exit
fi
# Work where mounts and programs vanish by themselves when this ends.
if [ -z "${BI_INSIDE:-}" ]; then
    BI_INSIDE=1 exec unshare --mount --pid --fork --kill-child "$0"
fi

home=/tmp/profile data=.config/BraveSoftware/Brave-Browser
mount --make-rprivate /
mount -t proc proc "$ROOTFS/proc"
mount --rbind /dev "$ROOTFS/dev"
for dir in dev/shm tmp run; do mount -t tmpfs -o mode=1777 tmpfs "$ROOTFS/$dir"; done
[ ! -e /etc/resolv.conf ] || install -D -m644 /etc/resolv.conf "$ROOTFS/run/systemd/resolve/stub-resolv.conf"
install -d -m700 -o 1000 -g 1000 "$ROOTFS$home"

mkdir -p /tmp/.X11-unix "$ROOTFS/tmp/.X11-unix"
mount -t tmpfs -o mode=1777 tmpfs /tmp/.X11-unix
mount --bind /tmp/.X11-unix "$ROOTFS/tmp/.X11-unix"
rm -f /tmp/.X99-lock
export DISPLAY=:99
Xvfb $DISPLAY -screen 0 1400x900x24 -nolisten tcp >/dev/null 2>&1 &
for _ in {1..50}; do [ -S /tmp/.X11-unix/X99 ] && break; sleep 0.1; done

options=()
if [ -n "${https_proxy:-}" ]; then options+=("--proxy-server=$https_proxy"); fi
if [ -n "${BI_EXTRA_CA:-}" ]; then # for a build behind a proxy with its own certificate
    install -d -m700 "$ROOTFS$home/.pki/nssdb"
    certutil -N -d "sql:$ROOTFS$home/.pki/nssdb" --empty-password
    certutil -A -d "sql:$ROOTFS$home/.pki/nssdb" -n proxy -t C,, -i "$BI_EXTRA_CA"
    chown -R 1000:1000 "$ROOTFS$home/.pki"
fi
# No sandbox: this is not the user's session, and it opens only Brave's own pages.
BI_PREFERENCES="$ROOTFS$home/$data/Default/Preferences" \
    python3 "$TOP/build/brave_profile.py" chroot --userspec=1000:1000 "$ROOTFS" /usr/bin/env -i \
    PATH=/usr/bin HOME=$home DISPLAY=$DISPLAY LANG=en_US.UTF-8 XDG_RUNTIME_DIR=$home \
    /opt/brave.com/brave/brave --no-first-run --no-sandbox --disable-gpu --password-store=basic \
    --user-data-dir="$home/$data" --remote-debugging-port=9477 "--remote-allow-origins=*" "${options[@]}"

from=$ROOTFS$home/$data to=$ROOTFS/etc/skel/$data
rm -rf "$to"
mkdir -p "$to/Default"
cp -a "$from/Default/"{Preferences,"Secure Preferences",Extensions} "$to/Default/"
for dir in "Local Extension Settings" "IndexedDB" "Extension State"; do
    [ ! -d "$from/Default/$dir" ] || cp -a "$from/Default/$dir" "$to/Default/"
done
touch "$to/First Run"
chown -R 0:0 "$ROOTFS/etc/skel/.config"
log "Brave profile: $(du -sh "$to" | cut -f1)"
