#!/usr/bin/env bash
# Set the system clock from the box's clock module at boot, and record whether wall time
# can be trusted this boot (board rtcboot, DESIGN.md §6).
#
# Run as root by systemd/carwatch-clock.service, before the supervisor starts. It does not
# rely on the distribution reading the module by itself: it reads /dev/rtc0 with hwclock,
# which fails when the module's oscillator stopped (its backup cell died), and it refuses a
# year before 2026 as a clock that was never set. It writes one line to STATE:
#
#   trusted=1 source=rtc time=2026-12-04T08:12:03Z
#   trusted=0 reason=no_rtc | rtc_unreadable | rtc_not_set
#
# and the same line to the journal. It always exits 0: a box without a good clock still
# runs, on time it marks untrusted, and the supervisor starts either way.
set -uo pipefail

STATE=${1:-/run/carwatch-clock.state}
RTC_DEV=${RTC_DEV:-/dev/rtc0}   # overridden only by tests/tools/test_clock_boot.py
MIN_YEAR=2026

say() { echo "$1" | tee "$STATE"; }

if [ ! -e "$RTC_DEV" ]; then
    say "trusted=0 reason=no_rtc"
    exit 0
fi
if ! out=$(hwclock --hctosys --utc 2>&1); then
    say "trusted=0 reason=rtc_unreadable"
    echo "clock_boot: hwclock: $out" >&2
    exit 0
fi
year=$(date -u +%Y)
if [ "$year" -lt "$MIN_YEAR" ]; then
    say "trusted=0 reason=rtc_not_set"
    exit 0
fi
say "trusted=1 source=rtc time=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
