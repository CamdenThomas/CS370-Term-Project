#!/usr/bin/env bash
# Set up the box's Wi-Fi once (board wifiap #147; Camden, 2026-12-04): home Wi-Fi when it
# is in range at key-on, else the box's own WPA2 network, SSID carwatch, with the phone
# page at http://192.168.4.1:8080.
#
#   scripts/wifiap.sh        # on the Pi, as the box's user, on home Wi-Fi; asks the password
#
# It asks the access point's password twice and writes it only into NetworkManager's
# root-only keyfile, through stdin: never on a command line, never in this repository.
# Then it:
#   - makes the access point connection carwatch-ap (WPA2-PSK, CCMP, 192.168.4.1/24, DHCP
#     for the phone), which nothing starts by itself;
#   - gives the home connection 192.168.4.1 as a second address and priority 10, so
#     statusd's one address (HTTP_BIND=192.168.4.1) exists on either network;
#   - sets net.ipv4.ip_nonlocal_bind=1, so statusd can bind that address before
#     NetworkManager has put it on wlan0 at boot;
#   - installs carwatch-wifi.service (scripts/wifi_fallback.sh), which starts the access
#     point when home Wi-Fi is not connected 60 s after boot or 30 s after it drops.
#
# pmf=1 turns protected management frames off for the access point, as nmcli's own hotspot
# does: the Pi's brcmfmac driver is reported to fail to start an access point with them on.
# Run this before scripts/rofs.sh on: with the read-only root, what it writes is gone at
# the next boot. To try the access point without losing SSH, on the Pi:
#   sudo systemd-run --on-active=1 sh -c 'nmcli con up carwatch-ap; sleep 180; nmcli con up "<home>"'
# then join carwatch from the phone and open the page; after 3 minutes it goes back home.
#
# Running it again replaces the access point's password and changes nothing else twice.
# Nothing takes effect on the network until the next boot, so an SSH session over home
# Wi-Fi survives it. On home Wi-Fi the page is reached through SSH:
#   ssh -L 8080:192.168.4.1:8080 camden@raspberrypi.local   # then http://localhost:8080
# cspell:words nmcli dnsmasq nmconnection nonlocal ccmp keyfile brcmfmac eero
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
DEV=wlan0
AP=carwatch-ap
SSID=carwatch
ADDR=192.168.4.1/24
NM_DIR=/etc/NetworkManager/system-connections
SYSCTL=/etc/sysctl.d/90-carwatch.conf
UNIT=/etc/systemd/system/carwatch-wifi.service

die() { echo "wifiap: $*" >&2; exit 1; }

[ "$(uname -s)" = Linux ] || die "run this on the Pi, not on $(uname -s)"
[ "$(id -u)" -ne 0 ] || die "run as the box's user, not root; it calls sudo itself"
command -v nmcli >/dev/null || die "no nmcli: this Pi does not run NetworkManager"
systemctl is-active --quiet NetworkManager || die "NetworkManager is not running"
nmcli -t -g GENERAL.DEVICE device show "$DEV" >/dev/null 2>&1 || die "no Wi-Fi device $DEV"

HOME_CON=$(nmcli -g GENERAL.CONNECTION device show "$DEV" 2>/dev/null || true)
[ -n "$HOME_CON" ] && [ "$HOME_CON" != "$AP" ] ||
    die "$DEV is not on home Wi-Fi now: connect it first (the home network is kept as is)"
echo "home Wi-Fi: $HOME_CON"
# The box keeps 192.168.4.1 on home Wi-Fi too: a home network in 192.168.4.0/24 (eero's
# default, for one) would have two hosts claim it.
if ip -4 -o addr show dev "$DEV" | grep -v "inet ${ADDR%/*}/" | grep " inet 192\.168\.4\." >/dev/null; then
    die "home Wi-Fi is 192.168.4.0/24, the box's own network: they would collide; nothing was changed"
fi

echo "The box's own network is '$SSID'. Its password: 8 to 63 letters, digits or . _ - + = @ #"
read -r -s -p "Password: " P1 && echo
read -r -s -p "Again:    " P2 && echo
[ "$P1" = "$P2" ] || die "the two passwords differ; nothing was changed"
[[ $P1 =~ ^[A-Za-z0-9._+=@#-]{8,63}$ ]] ||
    die "the password must be 8 to 63 of: letters, digits, . _ - + = @ #; nothing was changed"

echo "== DHCP for the phone (dnsmasq) =="
dpkg -s dnsmasq-base >/dev/null 2>&1 || sudo apt-get install -y dnsmasq-base

echo "== the access point connection, $AP =="
UUID=$(nmcli -t -g connection.uuid connection show "$AP" 2>/dev/null | head -n 1 || true)
[ -n "$UUID" ] || UUID=$(cat /proc/sys/kernel/random/uuid)
sudo sh -c "umask 077 && cat > '$NM_DIR/$AP.nmconnection'" <<KEYFILE
[connection]
id=$AP
uuid=$UUID
type=wifi
interface-name=$DEV
autoconnect=false

[wifi]
mode=ap
band=bg
channel=6
ssid=$SSID

[wifi-security]
key-mgmt=wpa-psk
proto=rsn
pairwise=ccmp
group=ccmp
pmf=1
psk=$P1

[ipv4]
method=shared
address1=$ADDR

[ipv6]
method=disabled
KEYFILE
unset P1 P2
sudo nmcli connection reload

echo "== home Wi-Fi keeps 192.168.4.1 too =="
if ! nmcli -g ipv4.addresses connection show "$HOME_CON" | grep -F "${ADDR%/*}/" >/dev/null; then
    sudo nmcli connection modify "$HOME_CON" +ipv4.addresses "$ADDR"
fi
sudo nmcli connection modify "$HOME_CON" connection.autoconnect-priority 10

echo "== statusd may bind 192.168.4.1 before wlan0 has it =="
echo "net.ipv4.ip_nonlocal_bind = 1" | sudo tee "$SYSCTL" >/dev/null
sudo sysctl -q -p "$SYSCTL"

echo "== carwatch-wifi.service =="
sed -e "s|@REPO@|$REPO|g" "$REPO/systemd/carwatch-wifi.service" | sudo tee "$UNIT" >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable carwatch-wifi.service

cat <<DONE

Done. Nothing changes on the network until the next boot: sudo reboot
  At home:  the Pi joins '$HOME_CON' as before (ssh camden@raspberrypi.local); the page is
            at http://localhost:8080 after: ssh -L 8080:192.168.4.1:8080 camden@raspberrypi.local
  Away:     60 s after key-on, the network '$SSID' appears; join it with the password,
            then open http://192.168.4.1:8080 (ssh camden@192.168.4.1 from the laptop).
  Log:      journalctl -u carwatch-wifi -b
DONE
