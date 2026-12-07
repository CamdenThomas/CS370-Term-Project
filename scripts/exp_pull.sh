#!/usr/bin/env bash
# The crash-consistency experiment (mechanism D, expcrash #60): pull the Pi's USB-C cable
# while storaged is writing, N times, and read what recovery found after each.
#
#   scripts/exp_pull.sh            # after every boot, until it says it is done
#   N=20 scripts/exp_pull.sh
#
# Run it on the Pi, as the box's user, from the repository root, after make, over SSH or
# at the Pi itself. Each run starts scripts/demo_bench.sh (obdsim replaying a Forester
# drive, so every record is replay) in /var/lib/carwatch/exp/pull, the same directory
# every time, so the log spans all the pulls. 15 s after the start it prints how the
# session before this one ended, from the boot record storaged wrote when it recovered
# the log (tools/soakreport.py's sessions.csv: prev_end, bytes truncated, records lost).
# Then, after a random 30 to 90 s, it says to pull the cable: pull it then, wait for the
# Pi to boot, and run this again. The pull's number is written and synced before it asks,
# so the count survives the cut. A pull lands at a random point of storaged's 1 s batch;
# nothing aims it at an fsync. After the Nth pull, the next run prints every session and
# stops the bench cleanly. About 2 minutes a pull, plus the boot.
# cspell:words setsid
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
N=${N:-20}
DIR=/var/lib/carwatch/exp/pull

die() { echo "exp_pull: $*" >&2; exit 1; }

[ "$(uname -s)" = Linux ] || die "run this on the Pi, not on $(uname -s)"
[ "$(id -u)" -ne 0 ] || die "run as the box's user, not root; it calls sudo itself"
[ -x "$REPO/build/bin/supervisor" ] || die "build first: make"

sudo -v
sudo install -d -m 0755 -o "$(id -un)" -g "$(id -un)" "$DIR"
touch "$DIR/pulls.txt"
done_pulls=$(wc -l < "$DIR/pulls.txt")

BENCH_DIR=$DIR setsid "$REPO/scripts/demo_bench.sh" >> "$DIR/supervisor.out" 2>&1 &
BENCH=$!
SUP=""
stop_bench() {
    if [ -n "$SUP" ]; then kill -TERM "$SUP" 2>/dev/null || true
    else kill -TERM -- "-$BENCH" 2>/dev/null || true; fi
    wait "$BENCH" 2>/dev/null || true
}
trap stop_bench EXIT
for _ in $(seq 300); do
    SUP=$(pgrep -P "$BENCH" -x supervisor || true)
    [ -n "$SUP" ] && break
    sleep 0.1
done
[ -n "$SUP" ] || die "no supervisor after 30 s: see $DIR/supervisor.out"

sleep 15                                # storaged has recovered the log and is writing
report() {
    python3 "$REPO/tools/soakreport.py" "$DIR/log" -o "$DIR/report" --src replay > /dev/null
}
report
echo "exp_pull: sessions so far (the newest row says how the session before it ended):"
sed "s/,/  /g" "$DIR/report/sessions.csv" | tail -n 3

if [ "$done_pulls" -ge "$N" ]; then
    stop_bench
    trap - EXIT
    report
    echo
    echo "exp_pull: all $N pulls done. Every session, oldest first:"
    sed "s/,/  /g" "$DIR/report/sessions.csv"
    grep -E "^(how each session|lost at recovery)" "$DIR/report/report.txt"
    echo "exp_pull: the bench stopped carwatch.service: sudo systemctl start carwatch"
    exit 0
fi

wait_s=$((30 + RANDOM % 61))
echo "exp_pull: pull $((done_pulls + 1)) of $N in $wait_s s; storaged is writing"
sleep "$wait_s"
echo "pull $((done_pulls + 1)) $(date -u +%Y-%m-%dT%H:%M:%S.%3NZ)" >> "$DIR/pulls.txt"
sync "$DIR/pulls.txt"
cat <<EOF

    ==========================================================
    PULL THE USB-C CABLE NOW  (pull $((done_pulls + 1)) of $N)
    then plug it back, wait for the boot, and run this again
    ==========================================================

EOF
wait "$BENCH" || true
