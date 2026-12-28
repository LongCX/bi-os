#!/bin/bash
# Type into ONLYOFFICE through Ngó Sen, on a virtual screen, and print what the
# document then holds. Runs the image's own programs without a virtual machine.
# Usage: unshare --mount --pid --fork --kill-child office_typing.sh ROOTFS WORKDIR KEYS
set -euo pipefail
rootfs=$1 work=$2 keys=$3
export DISPLAY=:78

mount --make-rprivate /
mkdir -p "$work"/{root,up,tmp}
root=$work/root
mount -t overlay overlay -o "lowerdir=$rootfs,upperdir=$work/up,workdir=$work/tmp" "$root"
mount -t proc proc "$root/proc"
mount --rbind /sys "$root/sys"
mount --rbind /dev "$root/dev"
mount -t tmpfs tmpfs "$root/dev/shm"
mount -t tmpfs tmpfs "$root/run"
mount -t tmpfs tmpfs "$root/tmp"
chmod 1777 "$root/tmp" "$root/dev/shm"
mkdir -p /tmp/.X11-unix "$root/tmp/.X11-unix"
mount -t tmpfs tmpfs /tmp/.X11-unix
chmod 1777 /tmp/.X11-unix
rm -f /tmp/.X78-lock  # left by a run that was cut short
mount --bind /tmp/.X11-unix "$root/tmp/.X11-unix"
chroot "$root" useradd --create-home --uid 1000 bi
install -d -m700 -o 1000 -g 1000 "$root/run/bi"

Xvfb $DISPLAY -screen 0 1400x900x24 -nolisten tcp >/dev/null 2>&1 &
for _ in {1..50}; do [ -S /tmp/.X11-unix/X78 ] && break; sleep 0.1; done
chroot "$root" runuser -u bi -- env -i PATH=/usr/bin:/bin HOME=/home/bi XDG_RUNTIME_DIR=/run/bi LANG=en_US.UTF-8 \
    DISPLAY=$DISPLAY XMODIFIERS=@im=fcitx dbus-run-session -- \
    sh -c 'cd; fcitx5 --disable=wayland,waylandim & sleep 4; exec onlyoffice-desktopeditors --new:word' >/dev/null 2>&1 &

# The page is ready once text can be copied from it.
for _ in {1..25}; do
    sleep 4
    xdotool mousemove 700 420 click 1 key --delay 100 q ctrl+a ctrl+c
    sleep 1
    [ "$(timeout 3 xclip -o -selection clipboard 2>/dev/null)" != "" ] && break
done
# ONLYOFFICE stalls the first time a document needs the letters ư and ơ, and can
# then lose one. The guide tells users; this test is about everything after it.
xdotool type --delay 100 "nguwowif owi "
sleep 3
xdotool key --delay 200 ctrl+a Delete
xdotool type --delay 40 "$keys"
sleep 1
xdotool key --delay 200 ctrl+a ctrl+c
sleep 1
timeout 5 xclip -o -selection clipboard
