#!/usr/bin/env bash
# The CSB120 demo bench (#220): tools/obdsim.py serves a recorded Forester drive on a pty,
# and the whole stack runs against it as it does in the car. obdsim's banner says REPLAY,
# so obdd labels every sample replay, and the supervisor and storaged are told the same
# (CLAUDE.md 2.7). The bench's log lives under /var/lib/carwatch/demo, so it survives a
# USB-C pull and the next run shows the recovery.
#
#   scripts/demo_bench.sh [CAPTURE]
#   LED_PINS=17,27,22 LED_ACTIVE_LOW=1 HTTP_BIND=192.168.4.1 SPEED=1 scripts/demo_bench.sh
#   BENCH_DIR=/var/lib/carwatch/exp/kill HEARTBEAT_S=60 scripts/demo_bench.sh
#
# Run it on the Pi, as the box's user, from the repository root, after make. It stops
# carwatch.service if that is running (both would drive the light), and the supervisor
# runs in the foreground: Ctrl-C stops it, and obdsim with it. The faults to inject are
# printed at start; docs/DEMO.md is the runbook. BENCH_DIR moves the bench's directory and
# HEARTBEAT_S the supervisor's CPU and RSS reading from hourly, for scripts/exp_*.sh.
# POS_FILE has obdsim save the drive's position there and resume from it, for
# scripts/demo.sh. When the directory is already there and ours, and carwatch.service is
# not running, it calls no sudo at all, so a rerun after a power cut asks no password.
# cspell:words sendall
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
CAP=${1:-$REPO/captures/forester/20261028T220659.957/drive.jsonl}
DIR=${BENCH_DIR:-/var/lib/carwatch/demo}
LINK=$DIR/obd

die() { echo "demo_bench: $*" >&2; exit 1; }

[ "$(uname -s)" = Linux ] || die "run this on the Pi, not on $(uname -s)"
[ "$(id -u)" -ne 0 ] || die "run as the box's user, not root; it calls sudo itself"
[ -x "$REPO/build/bin/supervisor" ] || die "build first: make"
[ -f "$CAP" ] || die "no capture at $CAP"

if systemctl is-active --quiet carwatch.service 2>/dev/null; then
    echo "demo_bench: stopping carwatch.service for the bench"
    sudo systemctl stop carwatch.service
fi
if [ ! -O "$DIR" ] || [ ! -O "$DIR/log" ]; then
    sudo install -d -m 0755 -o "$(id -un)" -g "$(id -un)" "$DIR" "$DIR/log"
fi

SIM_ARGS=(--capture "$CAP" --link "$LINK" --speed "${SPEED:-1}")
[ -z "${POS_FILE:-}" ] || SIM_ARGS+=(--pos-file "$POS_FILE")
python3 "$REPO/tools/obdsim.py" "${SIM_ARGS[@]}" &
SIM=$!
echo "$SIM" > "$DIR/obdsim.pid"
trap 'kill "$SIM" 2>/dev/null || true; rm -f "$DIR/obdsim.pid"' EXIT
for _ in $(seq 50); do
    [ -e "$LINK" ] && break
    sleep 0.1
done
[ -e "$LINK" ] || die "obdsim made no $LINK"

ARGS=(--port "$LINK" --src replay --log-dir "$DIR/log" --events "$DIR/events.sock"
      --ctl "$DIR/ctl.sock" --http-bind "${HTTP_BIND:-127.0.0.1}")
[ -z "${HEARTBEAT_S:-}" ] || ARGS+=(--heartbeat-s "$HEARTBEAT_S")
if [ -n "${LED_PINS:-}" ]; then
    ARGS+=(--led-pins "$LED_PINS")
    [ -z "${LED_ACTIVE_LOW:-}" ] || ARGS+=(--led-active-low)
fi

cat <<EOF
demo_bench: $(basename "$(dirname "$CAP")") replayed on $LINK, labeled replay; log in $DIR/log
  status:         python3 -c 'import socket; s = socket.socket(socket.AF_UNIX); s.connect("$DIR/ctl.sock"); s.sendall(b"status\\n"); print(s.makefile().read())'
  dongle silent:  kill -USR1 \$(cat $DIR/obdsim.pid)     (again to bring it back)
  a PID dropped:  kill -USR2 \$(cat $DIR/obdsim.pid)     (again to bring it back)
  a crash:        pkill -9 -x obdd                     (or storaged, analyzed, statusd)
  power cut:      pull the USB-C cable; after the boot, run this script again
EOF
"$REPO/build/bin/supervisor" "${ARGS[@]}"
