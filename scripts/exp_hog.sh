#!/usr/bin/env bash
# The CPU-hog runs (EVALUATION 2 and 3): the demo bench twice, MIN minutes idle and then
# MIN minutes with every core busy, and tools/soakreport.py's report of each.
#
#   scripts/exp_hog.sh
#   MIN=15 HOGS=4 scripts/exp_hog.sh
#
# Run it on the Pi, as the box's user, from the repository root, after make. Each run is
# scripts/demo_bench.sh (obdsim replaying a Forester drive, so every record is replay) in
# /var/lib/carwatch/exp/hog-<UTC stamp>/{idle,hog}, with the supervisor reading every
# process's CPU and RSS each minute (HEARTBEAT_S=60) instead of hourly. The hog is HOGS
# copies of `yes > /dev/null`, one per core by default, running for the whole second run.
# storaged logs its capture-to-durable lag every 5 minutes and at its clean stop, so a
# 15-minute run gives about 4 lag intervals. With the defaults it takes about 31 minutes.
# cspell:words setsid
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
MIN=${MIN:-15}
HOGS=${HOGS:-$(nproc)}
BASE=/var/lib/carwatch/exp/hog-$(date -u +%Y%m%dT%H%M%SZ)

die() { echo "exp_hog: $*" >&2; exit 1; }

[ "$(uname -s)" = Linux ] || die "run this on the Pi, not on $(uname -s)"
[ "$(id -u)" -ne 0 ] || die "run as the box's user, not root; it calls sudo itself"
[ -x "$REPO/build/bin/supervisor" ] || die "build first: make"

sudo -v                     # ask for the password now, not inside the background bench

HOG_PIDS=()
BENCH=""
SUP=""
cleanup() {
    if [ -n "$SUP" ]; then kill -TERM "$SUP" 2>/dev/null || true
    elif [ -n "$BENCH" ]; then kill -TERM -- "-$BENCH" 2>/dev/null || true; fi
    [ -z "$BENCH" ] || wait "$BENCH" 2>/dev/null || true
    [ ${#HOG_PIDS[@]} -eq 0 ] || kill "${HOG_PIDS[@]}" 2>/dev/null || true
    BENCH=""
    SUP=""
    HOG_PIDS=()
}
# sudo forgets the password 15 minutes after its last use, and the hog run's sudo comes
# MIN minutes after the idle run's: renew it meanwhile, without asking (found on the Pi,
# 2026-12-08, when the hog run stopped at a password prompt after a 15-minute idle run).
( while sleep 240; do sudo -n -v || exit 0; done ) &
KEEP=$!
trap 'cleanup; kill "$KEEP" 2>/dev/null || true' EXIT

run() {
    local mode=$1 dir=$BASE/$1
    sudo install -d -m 0755 -o "$(id -un)" -g "$(id -un)" "$dir"
    if [ "$mode" = hog ]; then
        for _ in $(seq "$HOGS"); do
            yes > /dev/null &
            HOG_PIDS+=($!)
        done
    fi
    BENCH_DIR=$dir HEARTBEAT_S=60 setsid "$REPO/scripts/demo_bench.sh" \
        > "$dir/supervisor.out" 2>&1 &
    BENCH=$!
    for _ in $(seq 300); do
        SUP=$(pgrep -P "$BENCH" -x supervisor || true)
        [ -n "$SUP" ] && break
        sleep 0.1
    done
    [ -n "$SUP" ] || die "no supervisor after 30 s: see $dir/supervisor.out"
    echo "exp_hog: $mode run, $MIN min, ${#HOG_PIDS[@]} hogs; in $dir"
    sleep $((MIN * 60))
    cleanup
    python3 "$REPO/tools/soakreport.py" "$dir/log" -o "$dir/report" --src replay > /dev/null
}

run idle
run hog
for mode in idle hog; do
    echo
    echo "===== $mode ($BASE/$mode/report/report.txt)"
    cat "$BASE/$mode/report/report.txt"
done
echo
echo "exp_hog: done. The bench stopped carwatch.service: sudo systemctl start carwatch"
