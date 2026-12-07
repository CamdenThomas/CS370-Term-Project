#!/usr/bin/env bash
# Install the supervisor as a systemd unit so the device comes back at every key-on.
# Power disappears at every key-off (D-024); booting unattended at the next start is the
# product.
#
#   scripts/install.sh
#   LED_PINS=17,27,22 LED_ACTIVE_LOW=1 HTTP_BIND=192.168.4.1 scripts/install.sh
#   WITHOUT=analyzed scripts/install.sh      # leave a daemon out
#   RTC=1 scripts/install.sh                 # the PiRTC is fitted: set the clock from it
#
# Run it on the Pi, as the box's user, from the repository root, after
# scripts/provision_pi.sh <MAC> has bound the dongle to /dev/obd. It builds the daemons,
# makes the log directory, enables linger for its user (so a logout cannot delete the ring),
# installs systemd/carwatch.service (retiring the old Python key-on logger on a Pi that
# still runs it: both would open /dev/obd), starts it, and waits up to 60 s for its first
# heartbeat (CLAUDE.md 2.6). The daemons run from build/bin in this tree. Running it again rebuilds
# and restarts.
#
# LED_PINS are the light's red, green and blue line offsets on /dev/gpiochip0 (board
# #217); without them there is no light. HTTP_BIND is the address the phone page serves
# on, the access point's once wifiap exists; loopback until then. WITHOUT names daemons to
# leave out, space-separated: the soak's fallback is WITHOUT=analyzed, scoring the log
# afterwards with `analyzed --once`.
#
# RTC=1 turns on the PiRTC (DESIGN.md §6, board rtc #215): the I2C clock overlay in the
# boot config, hwclock, no fake-hwclock (which would restore a stale saved time), and
# carwatch-clock.service, which sets the clock from the module at every boot and writes
# /run/carwatch-clock.state. The overlay takes effect at the next reboot; after that,
# scripts/rtc_set.sh on the laptop sets the module once.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
USER_NAME=$(id -un)
LOG=/var/lib/carwatch/log
UNITS=/etc/systemd/system
BIND=${HTTP_BIND:-127.0.0.1}

die() { echo "install: $*" >&2; exit 1; }

[ "$(uname -s)" = Linux ] || die "run this on the Pi, not on $(uname -s)"
[ "$(id -u)" -ne 0 ] || die "run as the box's user, not root; it calls sudo itself"
[ -f "$REPO/systemd/carwatch.service" ] || die "no systemd/carwatch.service under $REPO"

ARGS=""
for name in ${WITHOUT:-}; do
    [[ $name =~ ^(storaged|obdd|analyzed|statusd)$ ]] || die "WITHOUT: no daemon '$name'"
    ARGS="$ARGS --without $name"
done
if [ -n "${LED_PINS:-}" ]; then
    [[ $LED_PINS =~ ^[0-9]+,[0-9]+(,[0-9]+)?$ ]] || die "LED_PINS '$LED_PINS' is not R,G[,B]"
    ARGS="$ARGS --led-pins $LED_PINS"
    [ -z "${LED_ACTIVE_LOW:-}" ] || ARGS="$ARGS --led-active-low"
fi
GROUPS_WANTED=dialout
getent group gpio >/dev/null && GROUPS_WANTED="$GROUPS_WANTED gpio"

echo "== build =="
make -C "$REPO"

echo "== log directory =="
sudo install -d -m 0755 -o "$USER_NAME" -g "$USER_NAME" "$LOG"

# The login manager's RemoveIPC deletes a user's shared memory when that user's last
# session ends, and the daemons run as this user: without linger, an SSH logout deletes
# obdd's ring (found in the soak on 2026-12-06, board linger #291).
echo "== linger =="
sudo loginctl enable-linger "$USER_NAME"

RTC_REBOOT=""
if [ -n "${RTC:-}" ]; then
    echo "== clock module (PiRTC) =="
    BOOTCFG=/boot/firmware/config.txt
    [ -f "$BOOTCFG" ] || BOOTCFG=/boot/config.txt
    [ -f "$BOOTCFG" ] || die "no boot config at /boot/firmware/config.txt or /boot/config.txt"
    for line in "dtparam=i2c_arm=on" "dtoverlay=i2c-rtc,ds3231"; do
        if ! grep -qxF "$line" "$BOOTCFG"; then
            echo "$line" | sudo tee -a "$BOOTCFG" >/dev/null
            RTC_REBOOT=1
        fi
    done
    command -v hwclock >/dev/null || sudo apt-get install -y util-linux-extra
    if dpkg -s fake-hwclock >/dev/null 2>&1; then
        sudo apt-get purge -y fake-hwclock
    fi
    sed -e "s|@REPO@|$REPO|g" "$REPO/systemd/carwatch-clock.service" |
        sudo tee "$UNITS/carwatch-clock.service" >/dev/null
    sudo systemctl daemon-reload
    sudo systemctl enable carwatch-clock.service
fi

echo "== unit =="
sed -e "s|@USER@|$USER_NAME|g" -e "s|@GROUPS@|$GROUPS_WANTED|g" \
    -e "s|@BIN@|$REPO/build/bin|g" -e "s|@LOG@|$LOG|g" -e "s|@BIND@|$BIND|g" \
    -e "s|@ARGS@|$ARGS|g" \
    "$REPO/systemd/carwatch.service" | sudo tee "$UNITS/carwatch.service" >/dev/null

# A Pi provisioned before 2026-12-02 runs tools/obdlog.py at boot (carwatch-obdlog). It and
# obdd cannot share the dongle, so the product takes over.
if systemctl list-unit-files carwatch-obdlog.service >/dev/null 2>&1 &&
   systemctl is-enabled --quiet carwatch-obdlog.service 2>/dev/null; then
    echo "== retiring the old key-on logger (carwatch-obdlog) =="
    sudo systemctl disable --now carwatch-obdlog.service
fi

if [ -n "$RTC_REBOOT" ]; then
    echo
    echo "The clock overlay was added to the boot config. After this finishes:"
    echo "  1. sudo reboot"
    echo "  2. on the laptop: scripts/rtc_set.sh $USER_NAME@$(hostname).local"
    echo "  3. pull the power, boot, and check: cat /run/carwatch-clock.state"
    echo
fi

since=$(date '+%Y-%m-%d %H:%M:%S')
sudo systemctl daemon-reload
sudo systemctl enable carwatch.service
sudo systemctl restart carwatch.service

echo "== waiting for the supervisor's heartbeat (60 s at most) =="
for _ in $(seq 60); do
    if journalctl -u carwatch.service --since "$since" --no-pager 2>/dev/null |
       grep "supervisor .* heartbeat" >/dev/null; then
        journalctl -u carwatch.service --since "$since" --no-pager | tail -n 12
        cat <<EOF

carwatch is running and starts at every boot. Its log: $LOG
  status:   systemctl status carwatch
  journal:  journalctl -u carwatch -f
EOF
        exit 0
    fi
    sleep 1
done
journalctl -u carwatch.service --since "$since" --no-pager | tail -n 30 >&2
die "no heartbeat within 60 s: the journal above says why"
