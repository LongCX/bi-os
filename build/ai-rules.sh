#!/usr/bin/env bash
# What the AI machine (bi-ai) may do as far as ufw is concerned; ufw refuses the rest of what
# passes through bi-os. What it must never do is in overlay/usr/share/bi-os/ai-wall.nft.
# ROOTFS says where; doing it twice changes nothing.
set -euo pipefail
rules=$ROOTFS/etc/ufw/before.rules hosts=$ROOTFS/etc/hosts

# An address and names from bi-os, by way of libvirt's own server for these, and the internet.
new='-A ufw-before-input -i virbr-ai -p udp --dport 67 -j ACCEPT
-A ufw-before-input -i virbr-ai -d 10.213.77.1 -p udp --dport 53 -j ACCEPT
-A ufw-before-input -i virbr-ai -d 10.213.77.1 -p tcp --dport 53 -j ACCEPT
-A ufw-before-forward -i virbr-ai -j ACCEPT'
if ! grep -q virbr-ai "$rules"; then
    NEW=$new perl -0pi -e 's/^(-A ufw-before-forward -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT\n)/$1$ENV{NEW}\n/m or die "no place for the rules\n"' "$rules"
fi

# A name for what an AI shows there: http://ai-machine:3000
grep -q ai-machine "$hosts" || echo '10.213.77.2 ai-machine' >>"$hosts"
