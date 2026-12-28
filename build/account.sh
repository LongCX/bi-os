#!/usr/bin/env bash
# Put the account from account.conf into the image, see account.sh. Without that file, or with
# BI_ACCOUNT=0, it stays "bi" without a password. Comes before the initrd is made, which holds a
# copy of casper.conf.
set -euo pipefail
. "$TOP/build/lib.sh"
. "$TOP/build/account-rules.sh"
file=${BI_ACCOUNT_FILE:-$TOP/account.conf}
rm -rf "$ROOTFS/etc/bi-os/account"
[ -e "$file" ] && [ "${BI_ACCOUNT:-1}" != 0 ] || exit 0

value() { sed -n "s/^$1=//p" "$file" | head -1; }
name=$(value name) full=$(value full_name) hash=$(value password)
if ! { good_name "$name" && good_full_name "$full" && good_hash "$hash"; }; then
    die "$file is damaged; make it again with ./account.sh"
fi
for list in passwd group; do
    ! grep -q "^$name:" "$ROOTFS/etc/$list" || die "the system itself uses the name \"$name\"; choose another one with ./account.sh"
done
sed -i "/^export USER\(NAME\|FULLNAME\)=/d" "$ROOTFS/etc/casper.conf"
printf 'export USERNAME="%s"\nexport USERFULLNAME="%s"\n' "$name" "$full" >>"$ROOTFS/etc/casper.conf"
install -d -m755 "$ROOTFS/etc/bi-os"
(umask 077 && echo "$hash" >"$ROOTFS/etc/bi-os/account")
log "This image has the account \"$name\" with its password in it. Do not give it to anybody."
