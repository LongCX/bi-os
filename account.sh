#!/usr/bin/env bash
# Give the session in memory a user name and a password of your own, for the next build.
# Usage: ./account.sh            asks for them and writes account.conf, which git ignores
#        ./account.sh --remove   back to the user "bi" without a password
set -euo pipefail

die() { echo "error: $*" >&2; exit 1; }
file=${BI_ACCOUNT_FILE:-$(dirname "$(readlink -f "$0")")/account.conf}
case "${1:-}" in
    "") ;;
    --remove) rm -f "$file"; echo "Removed. The next image has the user \"bi\" without a password again."; exit ;;
    *) die "usage: $0 [--remove]" ;;
esac
# shellcheck source=build/account-rules.sh
. "$(dirname "$(readlink -f "$0")")/build/account-rules.sh"

cat <<'TEXT'
This account is for running bi-os in memory or from the USB drive. The installer asks for its own.

The image will hold a scrambled form of the password, on a drive that is not encrypted. Whoever
finds the drive can try passwords against it. So take a long one that you use nowhere else, above
all not the password of your vault.

TEXT
read -rp "User name (small letters and digits): " name || die "no name"
good_name "$name" || die "a user name begins with a small letter, followed by small letters, digits, - or _; and \"root\" is taken"
read -rp "Full name (may stay empty): " full || die "no full name"
full=${full:-$name}
good_full_name "$full" || die "the full name may not contain any of these: \" ' \` \$ \\ : ,"
IFS= read -rsp "Password, at least 8 characters: " password || die "no password"
echo
[ "${#password}" -ge 8 ] || die "that is too short"
IFS= read -rsp "Once more: " again || die "no password"
echo
[ "$password" = "$again" ] || die "these were two different passwords"

# yescrypt, which Ubuntu uses for logins, at eight times the usual cost: each try takes 128 MB of memory.
# shellcheck disable=SC2016  # the $ in there is for Python
hash=$(printf %s "$password" | python3 -I -c '
import ctypes, sys
lib = ctypes.CDLL("libcrypt.so.1")
lib.crypt.restype = lib.crypt_gensalt.restype = ctypes.c_char_p
made = lib.crypt(sys.stdin.buffer.read(), lib.crypt_gensalt(b"$y$", ctypes.c_ulong(8), None, 0))
print(made.decode())') || die "could not scramble the password"
good_hash "$hash" || die "could not scramble the password: this system does not know yescrypt"
umask 077
printf 'name=%s\nfull_name=%s\npassword=%s\n' "$name" "$full" "$hash" >"$file"
echo "Saved in $file. Now run: sudo ./build.sh"
