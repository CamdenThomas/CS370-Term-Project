#!/usr/bin/env bash
# Set the box's clock module once, from the laptop's clock, over SSH (board rtc #215).
# The box never goes online for time (CLAUDE.md 2.1); the laptop's clock, which is synced
# to the internet, is the reference, and this runs once after the PiRTC is fitted.
#
#   scripts/rtc_set.sh                         # camden@raspberrypi.local
#   scripts/rtc_set.sh user@host
#
# It sends the laptop's UTC time, writes it to the module, and reads both back so the
# difference is visible. Run it after `RTC=1 scripts/install.sh` and a reboot.
set -euo pipefail

PI=${1:-camden@raspberrypi.local}

echo "== setting $PI's clock from this laptop ($(date -u +%Y-%m-%dT%H:%M:%SZ)) =="
# The epoch second is taken as late as possible, just before ssh connects; it expands
# here on the laptop on purpose, since the laptop's clock is the reference.
# shellcheck disable=SC2029
ssh "$PI" "sudo date -u -s @$(date -u +%s) >/dev/null && sudo hwclock --systohc --utc"

echo "== read back =="
echo "laptop: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
ssh "$PI" 'echo "pi:     $(date -u +%Y-%m-%dT%H:%M:%SZ)"; echo "module: $(sudo hwclock --show --utc)"'
echo
echo "Now pull the Pi's power for a minute, boot it, and check that"
echo "  ssh $PI cat /run/carwatch-clock.state"
echo "says trusted=1 with the right time."
