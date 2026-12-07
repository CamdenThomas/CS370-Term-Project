#!/usr/bin/env bash
# Supervision experiment (mechanism E, expkill #92): kill -9 each child of the supervisor N
# times on the demo bench and measure detection, restart and descriptor counts.
#
#   scripts/exp_kill.sh
#   N=20 GAP_S=35 CHILDREN="obdd storaged analyzed statusd" scripts/exp_kill.sh
#
# Run it on the Pi, as the box's user, from the repository root, after make. It starts
# scripts/demo_bench.sh (obdsim replaying a Forester drive, so every record is replay) in
# /var/lib/carwatch/exp/kill-<UTC stamp>, waits WARM_S for the stack to settle, then kills
# each child N times, GAP_S apart. GAP_S must stay over the supervisor's 30 s stable time
# (SUP_STABLE_MS) so every restart starts from the 1 s backoff, and that also keeps the
# kills under the restart-storm guard (5 exits in 60 s). With the defaults it takes about
# 4 x 20 x 35 s, 47 minutes.
#
# Each kill appends a row to kills.csv: the kill's wall time in ms, the pid killed, the pid
# that replaced it, the supervisor's open descriptors before and after, and the new
# child's open descriptors 2 s after it started. The bench's stdout goes to supervisor.out.
# At the end tools/expkill.py prints EVALUATION 6.2's table, also saved as table.md.
# cspell:words setsid
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
N=${N:-20}
GAP_S=${GAP_S:-35}
WARM_S=${WARM_S:-60}
CHILDREN=${CHILDREN:-obdd storaged analyzed statusd}
DIR=/var/lib/carwatch/exp/kill-$(date -u +%Y%m%dT%H%M%SZ)

die() { echo "exp_kill: $*" >&2; exit 1; }

[ "$(uname -s)" = Linux ] || die "run this on the Pi, not on $(uname -s)"
[ "$(id -u)" -ne 0 ] || die "run as the box's user, not root; it calls sudo itself"
[ -x "$REPO/build/bin/supervisor" ] || die "build first: make"
[ "$GAP_S" -gt 30 ] || die "GAP_S=$GAP_S: must be over the supervisor's 30 s stable time"
for name in $CHILDREN; do
    [[ $name =~ ^(obdd|storaged|analyzed|statusd)$ ]] || die "CHILDREN: no child '$name'"
done

sudo -v                     # ask for the password now, not inside the background bench
sudo install -d -m 0755 -o "$(id -un)" -g "$(id -un)" "$DIR"

fds() { local f=(/proc/"$1"/fd/*); echo "${#f[@]}"; }
child() { pgrep -P "$SUP" -x "$1" || true; }

# Its own process group, so a bench whose supervisor never came up can still be stopped.
BENCH_DIR=$DIR setsid "$REPO/scripts/demo_bench.sh" > "$DIR/supervisor.out" 2>&1 &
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
echo "exp_kill: supervisor $SUP, warming up ${WARM_S} s; run in $DIR"
sleep "$WARM_S"
for name in $CHILDREN; do
    [ -n "$(child "$name")" ] ||
        die "$name is not running after ${WARM_S} s: see $DIR/supervisor.out"
done

echo "name,trial,kill_ms,old_pid,new_pid,sup_fds_before,sup_fds_after,child_fds" \
    > "$DIR/kills.csv"
for name in $CHILDREN; do
    for i in $(seq "$N"); do
        old=$(child "$name")
        for _ in $(seq 100); do         # a child still in its backoff: wait up to 10 s
            [ -n "$old" ] && break
            sleep 0.1
            old=$(child "$name")
        done
        [ -n "$old" ] || die "$name is not running before kill $i"
        before=$(fds "$SUP")
        kill_ms=$(date +%s%3N)
        kill -9 "$old"
        new=""
        for _ in $(seq 600); do         # its replacement, within 30 s
            new=$(child "$name")
            [ -n "$new" ] && [ "$new" != "$old" ] && break
            new=""
            sleep 0.05
        done
        child_fds=0
        if [ -n "$new" ]; then
            sleep 2
            child_fds=$(fds "$new" 2>/dev/null || echo 0)
        fi
        rest=$(( GAP_S * 1000 - ($(date +%s%3N) - kill_ms) ))
        [ "$rest" -le 0 ] || sleep "$(printf '%d.%03d' $((rest / 1000)) $((rest % 1000)))"
        after=$(fds "$SUP")
        echo "$name,$i,$kill_ms,$old,${new:-0},$before,$after,$child_fds" >> "$DIR/kills.csv"
        echo "exp_kill: $name $i/$N killed $old, replaced by ${new:-nothing}"
    done
done

stop_bench
trap - EXIT
python3 "$REPO/tools/expkill.py" "$DIR" | tee "$DIR/table.md"
echo "exp_kill: done. The bench stopped carwatch.service: sudo systemctl start carwatch"
