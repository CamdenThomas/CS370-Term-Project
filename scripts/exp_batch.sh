#!/usr/bin/env bash
# The fsync batch-size experiment (mechanism D, expbatch #165): the same replayed drive
# through obdd and storaged with one fsync per sample, per second (D-035, the default) and
# per ten seconds, MIN minutes each, on the Pi's own SD card.
#
#   scripts/exp_batch.sh
#   MIN=10 DEV=mmcblk0 scripts/exp_batch.sh
#
# Run it on the Pi, as the box's user, from the repository root, after make. It stops
# carwatch.service (it holds the ring's name), then for each setting runs tools/obdsim.py
# on a Forester drive (so every record is replay), obdd --create-ring and storaged with
# that setting's flags, without the supervisor, in
# /var/lib/carwatch/exp/batch-<UTC stamp>/<setting>. It prints storaged's store_stats
# lines (commits, its bytes, fsync p50/p99/max in microseconds, lag) and the sectors the
# card wrote meanwhile, from /sys/block/$DEV/stat; that count includes anything else the
# Pi wrote. Records lost per power cut are not measured here: the cable pulls run at the
# default setting (scripts/exp_pull.sh). With the defaults it takes about 31 minutes.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
MIN=${MIN:-10}
DEV=${DEV:-mmcblk0}
CAP=$REPO/captures/forester/20261028T220659.957/drive.jsonl
BASE=/var/lib/carwatch/exp/batch-$(date -u +%Y%m%dT%H%M%SZ)
SETTINGS=("per-sample:--batch-samples 1" "1s:" "10s:--commit-ms 10000 --batch-samples 512")

die() { echo "exp_batch: $*" >&2; exit 1; }

[ "$(uname -s)" = Linux ] || die "run this on the Pi, not on $(uname -s)"
[ "$(id -u)" -ne 0 ] || die "run as the box's user, not root; it calls sudo itself"
[ -x "$REPO/build/bin/storaged" ] || die "build first: make"
[ -r "/sys/block/$DEV/stat" ] || die "no /sys/block/$DEV/stat: set DEV to the SD card"

sectors() { awk '{print $7}' "/sys/block/$DEV/stat"; }

sudo -v
if systemctl is-active --quiet carwatch.service 2>/dev/null; then
    echo "exp_batch: stopping carwatch.service for the experiment"
    sudo systemctl stop carwatch.service
fi

PIDS=()
cleanup() {
    local p
    for p in "${PIDS[@]}"; do kill -TERM "$p" 2>/dev/null || true; done
    for p in "${PIDS[@]}"; do wait "$p" 2>/dev/null || true; done
    PIDS=()
}
trap cleanup EXIT

for setting in "${SETTINGS[@]}"; do
    label=${setting%%:*}
    read -r -a flags <<< "${setting#*:}"
    dir=$BASE/$label
    sudo install -d -m 0755 -o "$(id -un)" -g "$(id -un)" "$dir" "$dir/log"

    python3 "$REPO/tools/obdsim.py" --capture "$CAP" --link "$dir/obd" \
        > "$dir/obdsim.out" 2>&1 &
    sim=$!
    for _ in $(seq 50); do
        [ -e "$dir/obd" ] && break
        sleep 0.1
    done
    [ -e "$dir/obd" ] || die "obdsim made no $dir/obd"
    "$REPO/build/bin/obdd" --port "$dir/obd" --create-ring --events "$dir/events.sock" \
        > "$dir/obdd.out" 2>&1 &
    obdd=$!
    sleep 1                             # the ring exists before storaged attaches to it
    "$REPO/build/bin/storaged" --dir "$dir/log" --src replay --events "$dir/events.sock" \
        "${flags[@]}" > "$dir/storaged.out" 2>&1 &
    storaged=$!
    PIDS=("$storaged" "$obdd" "$sim")  # stopped in this order: storaged commits first

    before=$(sectors)
    echo "exp_batch: $label (${flags[*]:-the defaults}), $MIN min; in $dir"
    sleep $((MIN * 60))
    cleanup                             # storaged logs a last store_stats at its clean stop
    after=$(sectors)
    echo "$label sectors_written=$((after - before)) bytes=$(((after - before) * 512))" \
        "minutes=$MIN" > "$dir/disk.txt"
done

for setting in "${SETTINGS[@]}"; do
    label=${setting%%:*}
    dir=$BASE/$label
    echo
    echo "===== $label"
    cat "$dir/disk.txt"
    grep -h -o 'store_stats .*' "$dir/storaged.out" || echo "(no store_stats line)"
done
echo
echo "exp_batch: done. carwatch.service was stopped: sudo systemctl start carwatch"
