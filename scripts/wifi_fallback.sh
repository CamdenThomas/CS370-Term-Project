#!/usr/bin/env bash
# Start the box's own access point when home Wi-Fi is not there (board wifiap #147; Camden,
# 2026-12-04: home Wi-Fi when in range, else the box's own WPA2 network).
#
# Run as root by systemd/carwatch-wifi.service at every boot; scripts/wifiap.sh sets both
# up. NetworkManager joins home Wi-Fi by itself when it is in range. This waits for that:
# BOOT_GRACE_S after boot, or LOST_S after home Wi-Fi drops (the car drove away), and if
# wlan0 is still not connected it brings up the carwatch-ap connection (SSID carwatch,
# 192.168.4.1). Time wlan0 spends joining home Wi-Fi (states 40-90: association, DHCP)
# does not count as down, up to CONNECTING_S. Once up, the access point stays until the
# next key-off, so a phone in the car never loses the page because the box went looking
# for home Wi-Fi, and it is started again if it drops.
#
# It runs until the box powers off. POLLS bounds the loop for
# tests/tools/test_wifi_fallback.py; 0 is forever.
# cspell:words nmcli
set -uo pipefail

DEV=${WIFI_DEV:-wlan0}
AP=${AP_CON:-carwatch-ap}
BOOT_GRACE_S=${BOOT_GRACE_S:-60}
LOST_S=${LOST_S:-30}
POLL_S=${POLL_S:-5}
CONNECTING_S=${CONNECTING_S:-90}
POLLS=${POLLS:-0}

# wlan0's NetworkManager state: 100 connected, 40-90 on its way (association, DHCP),
# anything else down.
state() { nmcli -t -g GENERAL.STATE device show "$DEV" 2>/dev/null | cut -d' ' -f1; }
ap_active() {
    [ "$(nmcli -t -g GENERAL.STATE connection show "$AP" 2>/dev/null)" = activated ]
}

limit=$BOOT_GRACE_S
down=0         # seconds since the first poll that found wlan0 down, in this spell
was_down=0
connecting=0
ap=0
n=0
echo "wifi: watching $DEV: the access point $AP starts after ${BOOT_GRACE_S} s without Wi-Fi"
while [ "$POLLS" -eq 0 ] || [ "$n" -lt "$POLLS" ]; do
    [ "$n" -eq 0 ] || sleep "$POLL_S"
    n=$((n + 1))
    s=$(state)
    if [ "$ap" -eq 1 ]; then
        # Once up, the access point stays until key-off; if it drops, it comes back.
        if ! ap_active; then
            echo "wifi: the access point $AP is down: starting it again" >&2
            nmcli connection up "$AP" >/dev/null 2>&1 ||
                echo "wifi: could not start $AP, retrying" >&2
        fi
        continue
    fi
    if [ "${s:-0}" -eq 100 ]; then
        [ "$down" -eq 0 ] || echo "wifi: $DEV connected"
        down=0
        was_down=0
        connecting=0
        limit=$LOST_S
        continue
    fi
    if [ "${s:-0}" -ge 40 ] && [ "${s:-0}" -lt 100 ] && [ "$connecting" -lt "$CONNECTING_S" ]; then
        connecting=$((connecting + POLL_S))   # joining home Wi-Fi: give it time, up to a cap
        was_down=0
        down=0
        continue
    fi
    [ "$was_down" -eq 0 ] || down=$((down + POLL_S))
    was_down=1
    if [ "$down" -ge "$limit" ]; then
        echo "wifi: $DEV has had no Wi-Fi for ${down} s: starting the access point $AP"
        if out=$(nmcli connection up "$AP" 2>&1); then
            echo "wifi: access point up: SSID carwatch, page at http://192.168.4.1:8080"
            ap=1
        else
            echo "wifi: could not start $AP, retrying in ${LOST_S} s: $out" >&2
            down=0
            limit=$LOST_S
        fi
    fi
done
exit 0
