#!/usr/bin/env bash
# Start the box's own access point when home Wi-Fi is not there (board wifiap #147; Camden,
# 2026-12-04: home Wi-Fi when in range, else the box's own WPA2 network).
#
# Run as root by systemd/carwatch-wifi.service at every boot; scripts/wifiap.sh sets both
# up. NetworkManager joins home Wi-Fi by itself when it is in range. This waits for that:
# BOOT_GRACE_S after boot, or LOST_S after home Wi-Fi drops (the car drove away), and if
# wlan0 is still not connected it brings up the carwatch-ap connection (SSID carwatch,
# 192.168.4.1) and exits. The access point then stays up until the next key-off, so a
# phone in the car never loses the page because the box went looking for home Wi-Fi.
#
# Exit codes: 0 once the access point is up; it never gives up otherwise, retrying every
# LOST_S. POLLS bounds the loop for tests/tools/test_wifi_fallback.py; 0 is forever.
# cspell:words nmcli
set -uo pipefail

DEV=${WIFI_DEV:-wlan0}
AP=${AP_CON:-carwatch-ap}
BOOT_GRACE_S=${BOOT_GRACE_S:-60}
LOST_S=${LOST_S:-30}
POLL_S=${POLL_S:-5}
POLLS=${POLLS:-0}

connected() { nmcli -t -g GENERAL.STATE device show "$DEV" 2>/dev/null | grep -q '^100'; }

limit=$BOOT_GRACE_S
down=0
n=0
echo "wifi: watching $DEV: the access point $AP starts after ${BOOT_GRACE_S} s without Wi-Fi"
while [ "$POLLS" -eq 0 ] || [ "$n" -lt "$POLLS" ]; do
    n=$((n + 1))
    if connected; then
        [ "$down" -eq 0 ] || echo "wifi: $DEV connected"
        down=0
        limit=$LOST_S
    else
        down=$((down + POLL_S))
        if [ "$down" -ge "$limit" ]; then
            echo "wifi: $DEV has had no Wi-Fi for ${down} s: starting the access point $AP"
            if out=$(nmcli connection up "$AP" 2>&1); then
                echo "wifi: access point up: SSID carwatch, page at http://192.168.4.1:8080"
                exit 0
            fi
            echo "wifi: could not start $AP, retrying in ${LOST_S} s: $out" >&2
            down=0
            limit=$LOST_S
        fi
    fi
    sleep "$POLL_S"
done
exit 0
