#!/bin/sh
# Let a Wi-Fi network show its sign-in page: use the network's own, unencrypted
# DNS for five minutes, then go back. Usage: bi-portal [start|stop]
set -eu
conf=/run/systemd/resolved.conf.d/90-bi-portal.conf
minutes=5

if [ "$(id -u)" != 0 ]; then
    [ "${1:-start}" = start ] || exec pkexec /usr/bin/bi-portal "$@"
    pkexec /usr/bin/bi-portal start
    notify-send --app-name=bi-os --icon=network-wireless "Encrypted DNS is off for $minutes minutes" \
        "Sign in to the network on the page that opens. Encryption comes back by itself."
    exec xdg-open http://neverssl.com/
fi

case "${1:-start}" in
    start)
        mkdir -p "${conf%/*}"
        # Empty values clear the servers set in /etc, which leaves the network's own.
        printf '[Resolve]\nDNS=\nDomains=\nDNSOverTLS=no\n' >"$conf"
        chmod 644 "$conf"
        systemctl restart systemd-resolved.service
        systemctl stop bi-portal-end.timer 2>/dev/null || true
        systemd-run --quiet --collect --unit=bi-portal-end --on-active="${BI_PORTAL_SECONDS:-$((minutes * 60))}" \
            --timer-property=AccuracySec=1s /usr/bin/bi-portal stop ;;
    stop)
        rm -f "$conf"
        systemctl restart systemd-resolved.service ;;
    *) echo "usage: bi-portal [start|stop]" >&2; exit 2 ;;
esac
