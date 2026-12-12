#!/usr/bin/env bash
# The demo (CSB120, Monday 2026-12-14, #323): the bench replays 15 minutes of a real
# Forester drive through the whole product, and the window shows it landing on the SD
# card, a line every 2 s, with the product's events and fault keys (tools/demoview.py).
#
#   scripts/demo.sh --fresh     # once, at the start: an empty demo log, the drive at 00:00
#   scripts/demo.sh             # after a power cut: the log recovered, the drive resumed
#
# Run it on the Pi, as the box's user, from the repository root, after make. Pull the
# USB-C cable whenever you like: after the boot, run it again without --fresh, and it
# prints what storaged's recovery kept, cut and lost before it goes on. q or Ctrl-C stops
# the bench cleanly and prints every session of the log.
#
# It calls no sudo, so nothing asks a password on stage. Once before the demo:
#   sudo systemctl disable --now carwatch.service      (both would drive the light)
#   sudo install -d -o "$USER" -g "$USER" /var/lib/carwatch/demo
# and after it: sudo systemctl enable --now carwatch.service
#
# The drive is cut, the first time, from the soak's log in the repository (boot 2, its
# first 15 minutes, before the one alert of that drive) by tools/logcapture.py into
# $DIR/drive.jsonl, so it is the same bytes on every run (#322). obdsim's banner says
# REPLAY, so every record is labeled replay (CLAUDE.md 2.7). The supervisor's own output
# goes to $DIR/supervisor.out. LED_PINS (default 17,27) and HTTP_BIND (default the access
# point's 192.168.4.1 when wlan0 has it, else 0.0.0.0) pass through to demo_bench.sh.
# cspell:words setsid demoview logcapture obdpos
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
DIR=/var/lib/carwatch/demo
SOAK_LOG=$REPO/soak/logs/soak-20261205T165558Z/log
CAP=$DIR/drive.jsonl

die() { echo "demo: $*" >&2; exit 1; }

FRESH=""
case "${1:-}" in
    --fresh) FRESH=1 ;;
    "") ;;
    *) die "usage: scripts/demo.sh [--fresh]" ;;
esac

[ "$(uname -s)" = Linux ] || die "run this on the Pi, not on $(uname -s)"
[ "$(id -u)" -ne 0 ] || die "run as the box's user, not root"
[ -x "$REPO/build/bin/supervisor" ] || die "build first: make"
if systemctl is-active --quiet carwatch.service 2>/dev/null; then
    die "carwatch.service is running; once before the demo:" \
        "sudo systemctl disable --now carwatch.service"
fi
[ -d "$DIR" ] && [ -O "$DIR" ] ||
    die "make the demo directory once: sudo install -d -o $(id -un) -g $(id -un) $DIR"

if [ -n "$FRESH" ]; then
    echo "demo: --fresh: removing $DIR/log and the saved drive position"
    rm -rf "$DIR/log"
    rm -f "$DIR/obdpos" "$DIR/obdpos.tmp" "$DIR/supervisor.out"
fi
mkdir -p "$DIR/log"

if [ ! -f "$CAP" ]; then
    echo "demo: cutting the drive from the soak's log (once)"
    python3 "$REPO/tools/logcapture.py" "$SOAK_LOG" --boot 2 --from-min 0 --minutes 15 \
        -o "$CAP.tmp"
    mv "$CAP.tmp" "$CAP"
fi

BIND=${HTTP_BIND:-}
if [ -z "$BIND" ]; then
    if ip -4 addr show wlan0 2>/dev/null | grep 'inet 192\.168\.4\.1/' >/dev/null; then
        BIND=192.168.4.1
    else
        BIND=0.0.0.0
    fi
fi

BOOTS=$(python3 "$REPO/tools/demoview.py" --dir "$DIR" --count-boots)
POS_FILE=$DIR/obdpos BENCH_DIR=$DIR LED_PINS=${LED_PINS:-17,27} HTTP_BIND=$BIND \
    setsid "$REPO/scripts/demo_bench.sh" "$CAP" >> "$DIR/supervisor.out" 2>&1 &
BENCH=$!

stop_bench() {
    local sup
    sup=$(pgrep -P "$BENCH" -x supervisor || true)
    if [ -n "$sup" ]; then kill -TERM "$sup" 2>/dev/null || true
    else kill -TERM -- "-$BENCH" 2>/dev/null || true; fi
    wait "$BENCH" 2>/dev/null || true
}
trap stop_bench EXIT
trap true INT          # Ctrl-C reaches demoview, which stops; then this script goes on

RC=0
python3 "$REPO/tools/demoview.py" --dir "$DIR" --capture "$CAP" --after-boots "$BOOTS" ||
    RC=$?
echo
echo "demo: stopping the bench"
stop_bench
trap - EXIT
python3 "$REPO/tools/demoview.py" --dir "$DIR" --recap
echo "demo: the supervisor's own output is in $DIR/supervisor.out"
exit "$RC"
