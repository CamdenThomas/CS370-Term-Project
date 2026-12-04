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
#
# It needs key login to the Pi (`ssh-copy-id`, once), so no SSH password prompt sits
# between reading the laptop's clock and setting the Pi's. sudo on the Pi asks the user
# made when the card is flashed for a password, and a non-interactive ssh has no terminal
# for it (board password #260): the password is asked for here, first, and handed to
# `sudo -S` on standard input, never on a command line.
set -euo pipefail

PI=${1:-camden@raspberrypi.local}
SSH=(ssh -o BatchMode=yes "$PI")

die() { echo "rtc_set: $*" >&2; exit 1; }

"${SSH[@]}" true </dev/null ||
    die "no key login to $PI: run 'ssh-copy-id $PI' once, then this again"

PW=""
if ! "${SSH[@]}" sudo -n true </dev/null 2>/dev/null; then
    IFS= read -r -s -p "sudo password on $PI: " PW || die "no sudo password given"
    echo >&2
fi

echo "== setting $PI's clock from this laptop =="
# The epoch second expands here on the laptop, the reference, as late as possible: with
# the password already in hand, just before ssh connects.
# shellcheck disable=SC2029
printf '%s\n' "$PW" |
    "${SSH[@]}" "sudo -S -p '' sh -c 'date -u -s @$(date -u +%s) >/dev/null &&" \
        "hwclock --systohc --utc'" ||
    die "the Pi refused: wrong sudo password, or no /dev/rtc0 yet (reboot after install)"

echo "== read back =="
echo "laptop: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
printf '%s\n' "$PW" |
    "${SSH[@]}" 'echo "pi:     $(date -u +%Y-%m-%dT%H:%M:%SZ)";' \
        'echo "module: $(sudo -S -p "" hwclock --show --utc)"'
echo
echo "Now, with the module's CR1220 cell fitted, pull the Pi's power for a minute,"
echo "boot it, and check that"
echo "  ssh $PI cat /run/carwatch-clock.state"
echo "says trusted=1 with the right time."
