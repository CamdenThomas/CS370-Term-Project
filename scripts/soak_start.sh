#!/usr/bin/env bash
# Start the 48-hour soak (D-023, board soak1 #68) from the laptop, over SSH, with every
# check soak/README.md's runbook asks for done by the script instead of by eye.
#
#   scripts/soak_start.sh                        # camden@raspberrypi.local
#   scripts/soak_start.sh user@host
#   scripts/soak_start.sh --check [user@host]    # during the soak: read-only health check
#
# Run it with the box in the car, the engine running, and the laptop on the same Wi-Fi as
# the Pi. In order it: reaches the Pi; refuses if the soak was already started; asks the
# sudo password once; requires the clock module trusted and within 5 s of the laptop;
# records the commit, the tree and the kernel; asks the odometer twice; has you do the
# shakedown drive if it is not done; requires every process up, the box running, the
# dongle up and live samples flowing; shows the boot's ERROR lines; and only when you type
# START, moves the shakedown's log aside (the one step that cannot be undone, done once)
# and restarts carwatch on an empty log. Then it checks the box is recording again and
# writes soak/logs/soak-<T0>/start.txt, the record the soak's commit carries.
#
# Before START nothing on the Pi is changed: every refusal says so. Nothing here is
# graded product code (CLAUDE.md 2.5): it drives the Pi the way the runbook's person would.
# cspell:words astimezone fromtimestamp sendall settimeout
set -euo pipefail

CHECK=""
if [ "${1:-}" = --check ]; then CHECK=1; shift; fi
PI=${1:-camden@raspberrypi.local}

REPO=$(cd "$(dirname "$0")/.." && pwd)
OUT_ROOT=${SOAK_OUT:-$REPO/soak/logs}
WAIT_S=${WAIT_S:-180}       # how long to wait for the Pi to come up on Wi-Fi
SETTLE_S=${SETTLE_S:-20}    # after the restart, before the first look
# The soak build is the merged main, fetched by the laptop at step 5 (Camden, 2026-12-04:
# everything lands before the soak, so the demo runs the soaked build). SOAK_FREEZE names
# another commit; the tests use it.
FREEZE=${SOAK_FREEZE:-}
BUILD_PATHS=(src include Makefile systemd scripts/install.sh)   # what the Pi runs
INSTALL_LINE="RTC=1 LED_PINS=17,27 HTTP_BIND=192.168.4.1 scripts/install.sh"
LOG=/var/lib/carwatch/log
ASIDE=/var/lib/carwatch/log-shakedown
CLOCK_STATE=/run/carwatch-clock.state
SSH=(ssh -o BatchMode=yes -o ConnectTimeout=8 "$PI")
PROCESSES="supervisor storaged obdd analyzed statusd"

MOVED=""
PW=""

step() { printf '\n== %s ==\n' "$*"; }
die() {
    {
        echo
        echo "soak_start: STOP: $*"
        if [ -z "$MOVED" ]; then
            echo "Nothing on the Pi was changed. Fix the above and run this again."
        fi
    } >&2
    exit 1
}
ask() {  # ask PROMPT: one line from the keyboard on stdout, empty at end of input
    local reply=""
    read -r -p "$1" reply || reply=""
    printf '%s' "$reply"
}
yes_or_no() {  # yes_or_no PROMPT: true only for y or yes
    case "$(ask "$1 [y/N] ")" in y | Y | yes | YES | Yes) return 0 ;; *) return 1 ;; esac
}

pi() { "${SSH[@]}" "$1" </dev/null; }
pi_sudo() { printf '%s\n' "$PW" | "${SSH[@]}" "sudo -S -p '' $1"; }
pi_status() {
    "${SSH[@]}" python3 - <<'PY'
import socket
s = socket.socket(socket.AF_UNIX)
s.settimeout(5)
s.connect("/run/carwatch/ctl.sock")
s.sendall(b"status\n")
print(s.makefile().read(), end="")
PY
}

wait_for_pi() {
    local waited=0
    until pi true 2>/dev/null; do
        if [ "$waited" -ge "$WAIT_S" ]; then
            local why
            why=$("${SSH[@]}" true </dev/null 2>&1 || true)
            case "$why" in
                *"Permission denied"*)
                    die "the Pi refused the key login. Run once: ssh-copy-id $PI" ;;
                *)
                    die "cannot reach $PI ($why). Is the engine running (the Pi is on" \
                        "only with the key on), and is the laptop on the Pi's Wi-Fi?" ;;
            esac
        fi
        if [ "$waited" -eq 0 ]; then
            echo "waiting up to ${WAIT_S}s for $PI (it takes about 40 s to boot) ..."
        fi
        sleep 5
        waited=$((waited + 5))
    done
}

status_problems() {  # status_problems TEXT: one line per thing wrong, none if healthy
    local s=$1 p
    for p in $PROCESSES; do
        grep -q "^proc name=\"$p\" state=\"up\"" <<<"$s" || echo "$p is not up"
    done
    grep -q '^box state="running"' <<<"$s" ||
        echo "the box is not running (still booting, waiting for the dongle, or degraded)"
    grep -q 'dongle="up"' <<<"$s" ||
        echo "the dongle is quiet: no samples for 10 s (engine off? adapter unplugged?)"
    grep -q 'time_trusted=1' <<<"$s" || echo "the box does not trust its clock (time_trusted=0)"
    grep -Eq '^srcmix live=[1-9][0-9]* replay=0 synth=0 src="live"' <<<"$s" ||
        echo "the samples are not live, or none have arrived yet (the srcmix line)"
    grep -qx 'ok' <<<"$s" || echo "the status reply did not end in ok"
    return 0
}

clock_check() {  # sets CLOCK and OFFSET, or stops
    CLOCK=$(pi "cat $CLOCK_STATE" 2>/dev/null || true)
    echo "clock module: ${CLOCK:-<no $CLOCK_STATE>}"
    case "$CLOCK" in
        trusted=1*) ;;
        *) die "the box does not trust its clock. With the CR1220 fitted: run" \
               "scripts/rtc_set.sh, pull the Pi's power for a minute, boot it, and run" \
               "this again; $CLOCK_STATE must say trusted=1." ;;
    esac
    local pi_now laptop_now
    pi_now=$(pi "date -u +%s")
    laptop_now=$(date -u +%s)
    OFFSET=$((pi_now - laptop_now))
    echo "Pi minus laptop: ${OFFSET} s"
    [ "${OFFSET#-}" -le 5 ] ||
        die "the Pi's clock is ${OFFSET} s off the laptop's. Run scripts/rtc_set.sh" \
            "(and check the laptop's own time is set automatically), then this again."
}

when() {  # when EPOCH: the stamp, UTC, local, end and soak2 lines, from the laptop's zone
    python3 - "$1" <<'PY'
import datetime as dt, sys
t0 = int(sys.argv[1])
u = dt.datetime.fromtimestamp(t0, dt.timezone.utc)
loc = dt.datetime.fromtimestamp(t0).astimezone()
end = dt.datetime.fromtimestamp(t0 + 48 * 3600).astimezone()
fmt = "%a %Y-%m-%d %H:%M %Z"
print(u.strftime("%Y%m%dT%H%M%SZ"))
print(u.strftime("%Y-%m-%dT%H:%M:%SZ"))
print(loc.strftime(fmt))
print(end.strftime(fmt))
PY
}

# ---------------------------------------------------------------------------------------
if [ -n "$CHECK" ]; then
    step "reaching $PI"
    wait_for_pi
    step "clock"
    clock_check
    step "status"
    STATUS=$(pi_status) || die "no answer on /run/carwatch/ctl.sock: is carwatch running?"
    echo "$STATUS"
    step "log size"
    pi "du -sh $LOG" || true
    latest=$(ls -d "$OUT_ROOT"/soak-*/start.txt 2>/dev/null | tail -n 1 || true)
    if [ -n "$latest" ]; then
        t0=$(sed -n 's/^t0_epoch *//p' "$latest")
        if [ -n "$t0" ]; then
            el=$(( $(date -u +%s) - t0 ))
            printf 'soak running for %dh%02dm of 48h (%s)\n' $((el / 3600)) $((el % 3600 / 60)) \
                "$latest"
        fi
    fi
    PROBLEMS=$(status_problems "$STATUS")
    if [ -n "$PROBLEMS" ]; then
        echo
        echo "PROBLEMS (write the time in your notes, keep driving, send this output):"
        echo "$PROBLEMS" | sed 's/^/  - /'
        exit 1
    fi
    echo
    echo "all checks pass"
    exit 0
fi

# ---------------------------------------------------------------------------------------
cat <<EOF
carwatch: start the 48-hour soak on $PI

Have ready: the engine running, the laptop on the Pi's Wi-Fi, the Pi's sudo password,
and the odometer reading. Nothing on the Pi changes until you type START.
EOF

step "1/9 reaching the Pi"
wait_for_pi
echo "reached $PI"

step "2/9 has the soak already started?"
if pi "test -e $ASIDE"; then
    die "the soak was already started: $ASIDE exists on the Pi, so the log was moved" \
        "aside once already. This script never moves it twice. During the soak use:" \
        "scripts/soak_start.sh --check"
fi
echo "no: $ASIDE does not exist yet"

step "3/9 sudo on the Pi"
if ! pi "sudo -n true" 2>/dev/null; then
    read -r -s -p "sudo password on $PI: " PW || die "no sudo password given"
    echo
fi
printf '%s\n' "$PW" | "${SSH[@]}" "sudo -S -p '' true" 2>/dev/null ||
    die "sudo on the Pi refused that password"
echo "sudo works"
PI_USER=$(pi "id -un")
[[ $PI_USER =~ ^[a-z_][a-z0-9_-]*$ ]] || die "odd user name on the Pi: '$PI_USER'"

step "4/9 clock"
clock_check

step "5/9 software on the Pi"
HEAD=$(pi "git -C carwatch rev-parse HEAD")
DIRTY=$(pi "git -C carwatch status --porcelain --untracked-files=no")
UNAME=$(pi "uname -a")
ACTIVE=$(pi "systemctl is-active carwatch" || true)
echo "commit: $HEAD"
echo "kernel: $UNAME"
echo "service: $ACTIVE"
[ "$ACTIVE" = active ] ||
    die "carwatch.service is '$ACTIVE', not active. On the Pi: journalctl -u carwatch -b"
LOGFS=$(pi "findmnt -n -o FSTYPE,LABEL -T $LOG" || true)
echo "log filesystem: ${LOGFS:-unknown}"
case "$LOGFS" in
    ""|overlay*|tmpfs*)
        die "the log directory $LOG is on '${LOGFS:-nothing}': in RAM it would not survive" \
            "a key-off. On the Pi: scripts/rofs.sh status" ;;
    *carwatch-log) ;;
    *)
        echo "The log is not on the USB log disk (carwatch-log): the stick is not mounted, or"
        echo "scripts/rofs.sh logdisk was not run. That is fine only without the read-only root."
        yes_or_no "Soak with the log on '$LOGFS'?" || die "the log is not on the log disk" ;;
esac
if [ -z "$FREEZE" ]; then
    git -C "$REPO" fetch -q origin main 2>/dev/null ||
        echo "(could not fetch: comparing with the laptop's last origin/main)"
    FREEZE=$(git -C "$REPO" rev-parse origin/main)
fi
SAME_BUILD=""
if [ "$HEAD" != "$FREEZE" ] && git -C "$REPO" cat-file -e "$HEAD^{commit}" 2>/dev/null &&
   git -C "$REPO" diff --quiet "$HEAD" "$FREEZE" -- "${BUILD_PATHS[@]}"; then
    SAME_BUILD=1
fi
if [ "$HEAD" = "$FREEZE" ]; then
    echo "this is the merged main, $FREEZE: the soak build"
elif [ -n "$SAME_BUILD" ]; then
    echo "the merged main is $FREEZE; the Pi's commit builds the same (${BUILD_PATHS[*]}"
    echo "are identical), so only files the Pi does not run differ"
else
    echo "This is not the merged main $FREEZE (the soak build), and it builds differently."
    yes_or_no "Run the soak on $HEAD anyway?" ||
        die "the Pi is not on the merged main. On the Pi: cd ~/carwatch &&" \
            "git fetch && git checkout $FREEZE && $INSTALL_LINE"
fi
TREE=clean
if [ -n "$DIRTY" ]; then
    TREE="dirty: $(echo "$DIRTY" | tr '\n' ' ')"
    echo "The Pi's checkout has local changes: $DIRTY"
    yes_or_no "Soak with these local changes?" || die "the Pi's checkout has local changes"
fi

step "6/9 odometer"
while :; do
    a=$(ask "Odometer now, in miles (digits only): " | tr -d ' ,')
    b=$(ask "Type it again: " | tr -d ' ,')
    if [ -z "$a" ] && [ -z "$b" ]; then die "no odometer reading given"; fi
    if [[ $a =~ ^[0-9]+$ ]] && [ "$a" = "$b" ]; then break; fi
    echo "Those do not match, or are not a number. Again."
done
ODO=$a

step "7/9 shakedown drive"
echo "The checks need a drive of at least 15 minutes, with the cell fitted, just finished,"
echo "and the engine still running."
if ! yes_or_no "Is that done, with the engine running now?"; then
    cat <<EOF

Do the shakedown now:
  1. Drive 15-20 minutes: some town, some steady speed. Leave this window open.
  2. Come back within Wi-Fi range and LEAVE THE ENGINE RUNNING (key-off powers off the
     Pi, and the checks need the drive's boot still up).
EOF
    ask "  3. Press Enter here when you are back and the engine is running. " >/dev/null
    wait_for_pi
fi
STATUS=$(pi_status) || die "no answer on /run/carwatch/ctl.sock: is carwatch running?"
echo "$STATUS"
PROBLEMS=$(status_problems "$STATUS")
[ -z "$PROBLEMS" ] || die "the box is not healthy:
$(echo "$PROBLEMS" | sed 's/^/  - /')
Is the engine running? If it is, wait a minute and run this again; if it persists, send
this output."
echo "every process up, the box running, live samples flowing"

step "8/9 this boot's journal"
JOURNAL=$(pi_sudo "journalctl -u carwatch -b --no-pager -o cat" 2>/dev/null) ||
    die "could not read the Pi's journal"
ERRORS=$(grep -E '^[^ ]+ +ERROR ' <<<"$JOURNAL" || true)
N_ERRORS=0
OVERRIDE=no
if [ -n "$ERRORS" ]; then
    N_ERRORS=$(grep -c . <<<"$ERRORS")
    echo "$N_ERRORS ERROR line(s) this boot:"
    echo "$ERRORS" | tail -n 20
    yes_or_no "Start the soak anyway? Only if you know what each line means." ||
        die "ERROR lines in the shakedown's journal. Send them before starting."
    OVERRIDE=yes
else
    echo "no ERROR lines this boot"
fi

step "9/9 start"
cat <<EOF
Ready. Typing START will, on the Pi:
  stop carwatch; move $LOG to $ASIDE (kept, never deleted);
  make a new empty $LOG; start carwatch.
That moment is T0: the soak runs 48 hours from it.
EOF
[ "$(ask "Type START (capitals) to begin, anything else to stop: ")" = START ] ||
    die "you did not type START"

STATUS_BEFORE=$STATUS
MOVED=1
MOVE_CMD="set -e; test ! -e $ASIDE; systemctl stop carwatch; mv $LOG $ASIDE"
MOVE_CMD="$MOVE_CMD; install -d -m 0755 -o $PI_USER -g $PI_USER $LOG; systemctl start carwatch"
if ! pi_sudo "sh -c '$MOVE_CMD'"; then
    die "the start failed part way. Do not run this again. On the Pi, check:
  ls -ld $LOG $ASIDE; systemctl status carwatch
If $ASIDE exists and $LOG does not:
  sudo install -d -m 0755 -o $PI_USER -g $PI_USER $LOG && sudo systemctl start carwatch
Then send the output."
fi
T0=$(pi "date -u +%s")
echo "moved aside and restarted"

echo "waiting for the box to record again ..."
sleep "$SETTLE_S"
waited=0
while :; do
    STATUS_AFTER=$(pi_status 2>/dev/null || true)
    PROBLEMS=$(status_problems "$STATUS_AFTER")
    if [ -z "$PROBLEMS" ] || [ "$waited" -ge "${WAIT_S}" ]; then break; fi
    sleep 5
    waited=$((waited + 5))
done

TIMES=$(when "$T0")
STAMP=$(sed -n 1p <<<"$TIMES")
DIR="$OUT_ROOT/soak-$STAMP"
mkdir -p "$DIR"
{
    echo "carwatch soak start record, written by scripts/soak_start.sh. Raw: do not edit."
    echo "soak         soak-$STAMP"
    echo "t0_epoch     $T0"
    echo "t0_utc       $(sed -n 2p <<<"$TIMES")"
    echo "t0_local     $(sed -n 3p <<<"$TIMES")"
    echo "end_local    $(sed -n 4p <<<"$TIMES")   (T0 + 48 h)"
    echo "main         $FREEZE (the merged main when the soak started)"
    echo "pi           $PI"
    echo "head         $HEAD"
    echo "tree         $TREE"
    echo "uname        $UNAME"
    echo "odometer     $ODO mi"
    echo "clock        $CLOCK"
    echo "clock_offset ${OFFSET} s (Pi minus laptop, before the start)"
    echo "errors       $N_ERRORS ERROR line(s) in the shakedown boot (started anyway: $OVERRIDE)"
    echo
    echo "== status at the end of the shakedown, before the start =="
    echo "$STATUS_BEFORE"
    echo
    echo "== status after the start =="
    echo "$STATUS_AFTER"
    echo
    echo "== journal of the shakedown boot, last 60 lines =="
    tail -n 60 <<<"$JOURNAL"
} >"$DIR/start.txt"

echo
if [ -n "$PROBLEMS" ]; then
    echo "SOAK STARTED, BUT THE BOX IS NOT RECORDING YET:"
    echo "$PROBLEMS" | sed 's/^/  - /'
    echo "Run scripts/soak_start.sh --check in a minute; if this persists, send the output."
else
    echo "SOAK STARTED: the box is recording live on an empty log."
fi
cat <<EOF

  T0         $(sed -n 3p <<<"$TIMES")
  ends       $(sed -n 4p <<<"$TIMES")
  record     $DIR/start.txt
  odometer   $ODO mi

Write T0 at the top of your phone notes. At the end, collect into $DIR
(soak/README.md, "Monday morning"). A health check any time the engine runs:
  scripts/soak_start.sh --check
EOF
