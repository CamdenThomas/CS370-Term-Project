#!/usr/bin/env python3
"""The demo window: what the bench is doing, read back from the log on the SD card.

    tools/demoview.py --dir /var/lib/carwatch/demo --capture CAP --after-boots N
    tools/demoview.py --dir /var/lib/carwatch/demo --count-boots
    tools/demoview.py --dir /var/lib/carwatch/demo --recap

scripts/demo.sh runs it; nothing here is product code (CLAUDE.md 2.5). It reads, and only
reads, what the product wrote: storaged's log through cwlog.Follower (committed,
CRC-checked records only), the supervisor's `status` on ctl.sock, and the position
obdsim saves. First it waits for the boot record storaged writes when it opens the log,
the one after the N it was told were there before, and prints what that record says
about the run before: after a power cut, a banner with what recovery kept, cut and lost.
Then every 2 s one line: the samples committed since the last line, the engine's latest
values, the box's state, light and restarts from `status`, the drive's position and the
records' label. The product's own events (a crash, a restart, a lost adapter, a missing
sensor, an alert) are printed as they are committed, in plain words.

Keys: k kills obdd with SIGKILL, s toggles a silent adapter and m toggles the MAF answering
NO DATA (SIGUSR1 and SIGUSR2 to obdsim, docs/DEMO.md), q stops. It returns 0 at the end of
the drive or on q; demo.sh then stops the bench and runs --recap, which reads the whole
log: every session, how it ended, and what each recovery kept, cut and lost.
"""
# cspell:words demoview mmss obdpos SIGUSR TCSADRAIN tcgetattr tcsetattr
import argparse
import datetime as dt
import os
import re
import select
import signal
import socket
import subprocess
import sys
import termios
import time
import tty

import cwlog
import obdlib
import obdsim

EVERY_S = 2.0
BOOT_WAIT_S = 30.0
COLOR = {"dim": "2", "red": "1;31", "yellow": "33", "green": "1;32", "bold": "1"}
USE_COLOR = True


def paint(text, color):
    if not USE_COLOR or not color:
        return text
    return f"\033[{COLOR[color]}m{text}\033[0m"


def clock(wall_ns):
    """hh:mm:ss.s local time of a record's wall stamp."""
    t = dt.datetime.fromtimestamp(wall_ns / 1e9)
    return t.strftime("%H:%M:%S.") + f"{t.microsecond // 100000}"


def mmss(seconds):
    seconds = max(0, int(seconds))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def span(seconds):
    seconds = max(0, int(round(seconds)))
    return f"{seconds // 60}m {seconds % 60:02d}s" if seconds >= 60 else f"{seconds}s"


def boots(records):
    """The BOOT records, oldest first."""
    return [r for r in records if r.kind == cwlog.BOOT]


# --- the banner ------------------------------------------------------------------------

def recovery(records, boot):
    """What `boot` (a BOOT record) says about the run before it, from every committed
    record of the log: a dict for recovery_lines."""
    prev_end, truncated, lost = boot.boot_info()
    before = [r for r in records if r.boot < boot.boot]
    prev = [r for r in before if r.boot == boot.boot - 1]
    prev_samples = sum(1 for r in prev if r.kind == cwlog.SAMPLE)
    last = max((r.wall_ns for r in prev), default=None)
    pct = 100.0 * prev_samples / (prev_samples + lost) if prev_samples + lost else 100.0
    return {"prev_end": prev_end, "boot": boot.boot, "kept": len(before),
            "prev_samples": prev_samples, "truncated": truncated, "lost": lost,
            "pct": pct, "last_ns": last, "off_s": (boot.wall_ns - last) / 1e9
            if last else None, "untrusted": bool(boot.flags & cwlog.FLAG_WALL_UNTRUSTED)}


def recovery_lines(rec, resume_s=None):
    """The banner for a run whose log was recovered, or one line otherwise."""
    if rec["prev_end"] == "first":
        return [paint("A fresh log: this is the first run.", "bold")]
    if rec["prev_end"] == "clean":
        return [paint(f"The last run stopped cleanly; {rec['kept']:,} records on disk, "
                      "nothing to recover.", "bold")]
    rows = [
        f"RECOVERED after the power cut (storaged's boot record, boot {rec['boot']})",
        "",
        f"kept   {rec['kept']:,} committed records, every one CRC-checked",
        f"cut    {rec['truncated']:,} bytes of half-written tail",
        f"lost   {rec['lost']:,} samples, in the one batch that was being written (< 1 s)",
        f"       {rec['pct']:.2f}% of the last run's {rec['prev_samples'] + rec['lost']:,} "
        "samples are on disk",
    ]
    if rec["last_ns"] is not None:
        rows.append(f"last   record before the cut at {clock(rec['last_ns'])}"
                    + (" (clock untrusted)" if rec["untrusted"] else ""))
        rows.append(f"off    {span(rec['off_s'])} (power off, boot, and this rerun)")
    if resume_s:
        rows.append(f"drive  resumes at {mmss(resume_s)}")
    width = max(len(r) for r in rows) + 4
    out = [paint("+" + "-" * width + "+", "green")]
    for r in rows:
        out.append(paint("|  " + r.ljust(width - 2) + "|", "green"))
    out.append(paint("+" + "-" * width + "+", "green"))
    return out


# --- the status line -------------------------------------------------------------------

_KV = re.compile(r'(\w+)=("([^"]*)"|\S+)')


def parse_status(text):
    """The supervisor's `status` reply (docs/API.md 4.1) as {"proc": [...], "box": {...},
    ...}; each line's key=value words as a dict, quotes removed."""
    out = {"proc": []}
    for line in text.splitlines():
        kind, _, rest = line.partition(" ")
        words = {m[1]: (m[3] if m[3] is not None and m[2].startswith('"') else m[2])
                 for m in _KV.finditer(rest)}
        if kind == "proc":
            out["proc"].append(words)
        elif kind in ("ring", "box", "srcmix"):
            out[kind] = words
        elif kind == "ok":
            out["ok"] = True
    return out


def ask_status(sock_path, timeout=1.0):
    """The parsed `status` reply, or None when ctl.sock does not answer."""
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(timeout)
            s.connect(sock_path)
            s.sendall(b"status\n")
            chunks = []
            while True:
                b = s.recv(4096)
                if not b:
                    break
                chunks.append(b)
        return parse_status(b"".join(chunks).decode("ascii", "replace"))
    except OSError:
        return None


ENGINE = (("0C", "rpm", "{:.0f}", ""), ("0D", "", "{:.0f}", " km/h"),
          ("05", "coolant", "{:.0f}", "C"), ("10", "MAF", "{:.1f}", " g/s"),
          ("04", "load", "{:.0f}", "%"))


def status_line(now, stored, latest, status, pos_s, duration_s, labels):
    """One line: the time, the drive's position, samples committed since the last line,
    the engine's latest values, and the box from `status`."""
    parts = [now.strftime("%H:%M:%S"), f"drive {mmss(pos_s)}/{mmss(duration_s)}",
             f"+{stored:<3d} stored"]
    for pid, name, fmt, unit in ENGINE:
        v = latest.get(int(pid, 16))
        text = fmt.format(v) + unit if v is not None else "-"
        parts.append(f"{name} {text}" if name else text)
    if status is None:
        parts.append("| status: no answer on ctl.sock")
    else:
        box = status.get("box", {})
        restarts = sum(int(p.get("restarts", "0")) for p in status["proc"])
        parts.append(f"| {box.get('state', '?')}  light={box.get('light', '?')}  "
                     f"dongle={box.get('dongle', '?')}  restarts={restarts}")
    parts.append("src=" + ("/".join(sorted(labels)) if labels else "-"))
    color = "dim" if stored else "yellow"
    return paint("  ".join(parts), color)


# --- events in plain words -------------------------------------------------------------

def _pid(fields):
    try:
        p = int(fields.get("pid", ""), 16)
    except ValueError:
        return fields.get("pid", "?")
    return f"{p:02X} ({obdlib.pid_name(p)})"


def event_line(code, text):
    """(words, color) for one of the product's events, or None for one not worth a line
    on stage (stats, ring sequence numbers, a first start at boot)."""
    f = cwlog.fields(text)
    name = f.get("name", "?")
    if code == cwlog.EV_SUP_CHILD_EXIT:
        how = f"signal {f['signal']}" if "signal" in f else f"exit status {f.get('status')}"
        return (f"!! {name} died ({how}); the supervisor restarts it "
                f"in {int(f.get('restart_ms', '0')) / 1000:.1f} s", "red")
    if code == cwlog.EV_SUP_CHILD_START:
        if f.get("start", "1") == "1":
            return None
        return (f"OK {name} is running again (start {f.get('start')}, pid {f.get('pid')})",
                "green")
    if code == cwlog.EV_SUP_CHILD_FAILED:
        return (f"!! {name} keeps crashing ({f.get('exits')} exits in "
                f"{f.get('window_s')} s): retrying in {f.get('retry_s')} s", "red")
    if code == cwlog.EV_SUP_BOX_STATE:
        to = f.get("to", "?")
        return (f"-- box {f.get('from', '?')} -> {to}",
                "green" if to == "running" else "yellow")
    if code == cwlog.EV_SUP_RING_BACKLOG:
        return (f"!! storaged fell behind (ring depth {f.get('depth')}): restarting it",
                "red")
    if code == cwlog.EV_OBD_LINK_LOST:
        why = f.get("reason") or f.get("during") or f"no reply to PID {f.get('pid', '?')}"
        return (f"!! the adapter stopped answering ({why}); obdd reconnects", "red")
    if code == cwlog.EV_OBD_REPLY_BAD:
        return (f"-- a bad reply from the adapter ({f.get('kind', '?')})", "yellow")
    if code == cwlog.EV_OBD_ADAPTER_RESET:
        return (f"-- obdd reset the adapter ({f.get('result', '?')})", "yellow")
    if code == cwlog.EV_OBD_RECONNECTED:
        return (f"OK the adapter answers again (after {f.get('attempts', '?')} tries)",
                "green")
    if code == cwlog.EV_OBD_PID_ABSENT:
        return (f"!! sensor {_pid(f)} stopped answering (NO DATA); the box keeps "
                "running on the rest", "yellow")
    if code == cwlog.EV_OBD_PID_PRESENT:
        return (f"OK sensor {_pid(f)} answers again", "green")
    if code == cwlog.EV_OBD_MIL_ON:
        return (f"!! the car's check-engine light is on ({f.get('dtc_count', '?')} codes)",
                "red")
    if code == cwlog.EV_ANA_ALERT:
        what = _pid(f) if f.get("pid", "-") != "-" else f.get("area", "?")
        return (f"!! ALERT: {f.get('area', '?')} is outside this car's normal ({what}, "
                f"score {f.get('score', '?')}, bin {f.get('bin', '?')})", "red")
    if code == cwlog.EV_ANA_CLEAR:
        return (f"OK alert cleared: {f.get('area', '?')}, after {f.get('secs', '?')} s",
                "green")
    if code == cwlog.EV_ANA_COLDSOAK:
        return (f"-- cold-soak check: {_pid(f)} disagrees with the other temperatures",
                "yellow")
    return None


def record_lines(records):
    """The event lines for newly committed records, in order."""
    out = []
    for r in records:
        if r.kind == cwlog.EVENT:
            line = event_line(*r.event())
        elif r.kind == cwlog.BOOT:
            prev_end, truncated, lost = r.boot_info()
            line = (f"-- storaged opened the log again (boot {r.boot}, run before: "
                    f"{prev_end}, cut {truncated} bytes, lost {lost} samples)", "yellow")
        else:
            continue
        if line:
            out.append(paint(f"{dt.datetime.now():%H:%M:%S}  {line[0]}", line[1]))
    return out


# --- the recap -------------------------------------------------------------------------

def recap_lines(records):
    """Every session of the log, how it ended, and the totals."""
    out = [paint("carwatch demo: the whole log, read back from the SD card", "bold")]
    samples = sum(1 for r in records if r.kind == cwlog.SAMPLE)
    alerts = sum(1 for r in records if r.kind == cwlog.EVENT
                 and r.event()[0] == cwlog.EV_ANA_ALERT)
    for b in boots(records):
        mine = [r for r in records if r.boot == b.boot]
        n = sum(1 for r in mine if r.kind == cwlog.SAMPLE)
        prev_end, truncated, lost = b.boot_info()
        start = min(r.wall_ns for r in mine)
        end = max(r.wall_ns for r in mine)
        how = {"first": "first run", "clean": "after a clean stop",
               "recovered": f"after a cut: cut {truncated} bytes, lost {lost} samples"}
        out.append(f"  boot {b.boot:>3}  {clock(start)} - {clock(end)}  "
                   f"{span((end - start) / 1e9):>8}  {n:>7,} samples  "
                   f"{how.get(prev_end, prev_end)}")
    labels = sorted({r.src for r in records})
    out.append(f"  {samples:,} samples stored, {len(records):,} records in all, "
               f"{alerts} alerts, labeled {'/'.join(labels) or '-'}")
    return out


# --- the live loop ---------------------------------------------------------------------

class Keys:
    """Single keys from the terminal, without Enter, while the window runs."""

    def __init__(self):
        self.fd = sys.stdin.fileno() if sys.stdin.isatty() else None
        self.saved = None

    def __enter__(self):
        if self.fd is not None:
            self.saved = termios.tcgetattr(self.fd)
            tty.setcbreak(self.fd)
        return self

    def __exit__(self, *exc):
        if self.saved is not None:
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.saved)

    def wait(self, seconds):
        """A key pressed within seconds, or None."""
        if self.fd is None:
            time.sleep(seconds)
            return None
        ready, _, _ = select.select([self.fd], [], [], max(0.0, seconds))
        return os.read(self.fd, 1).decode("ascii", "replace") if ready else None


def obdsim_pid(d):
    try:
        with open(os.path.join(d, "obdsim.pid")) as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


def press(key, d, state):
    """Act on a key; the line saying what was done, or None for a key with no meaning."""
    if key == "k":
        rc = subprocess.run(["pkill", "-9", "-x", "obdd"], check=False).returncode
        return paint("you pressed k: obdd killed with SIGKILL" if rc == 0
                     else "you pressed k: no obdd running to kill", "bold")
    if key in ("s", "m"):
        pid = obdsim_pid(d)
        if pid is None:
            return paint("no obdsim.pid: is the bench running?", "red")
        sig, flag = (signal.SIGUSR1, "silent") if key == "s" else (signal.SIGUSR2, "maf")
        try:
            os.kill(pid, sig)
        except OSError as e:
            return paint(f"cannot signal obdsim: {e}", "red")
        state[flag] = not state[flag]
        if key == "s":
            what = ("the adapter goes silent, as if it were pulled out" if state[flag]
                    else "the adapter answers again")
        else:
            what = ("the MAF sensor is unplugged: it answers NO DATA" if state[flag]
                    else "the MAF sensor is plugged back in")
        return paint(f"you pressed {key}: {what}", "bold")
    return None


HEADER = """\
carwatch demo: a real drive, replayed into the real box
  {minutes} minutes of a 2008 Subaru Forester drive (the soak, 2026-12-05) are played
  back byte for byte by a fake OBD2 adapter; everything after the adapter is the product.
  Every line below is read back from the log on the SD card, and all of it is labeled
  src=replay. Pull the power cable whenever you like; after the boot, run this again.
  keys:  k kill obdd   s silence the adapter   m unplug the MAF sensor   q stop"""


def live(args):
    follower = cwlog.Follower(os.path.join(args.dir, "log"))
    duration = obdsim.Capture(args.capture).duration
    pos_file = os.path.join(args.dir, "obdpos")
    print(paint(HEADER.format(minutes=round(duration / 60)), "bold"))
    print()

    seen = follower.poll()
    deadline = time.monotonic() + BOOT_WAIT_S
    while len(boots(seen)) <= args.after_boots and time.monotonic() < deadline:
        time.sleep(0.5)
        seen += follower.poll()
    mine = boots(seen)[args.after_boots:]
    if not mine:
        print(paint(f"storaged wrote no boot record in {BOOT_WAIT_S:.0f} s: see "
                    f"{args.dir}/supervisor.out", "red"))
        return 1
    for line in recovery_lines(recovery(seen, mine[0]), obdsim.load_position(pos_file)):
        print(line)
    print()

    state = {"silent": False, "maf": False}
    latest = {}
    sock = os.path.join(args.dir, "ctl.sock")
    with Keys() as keys:
        next_tick = time.monotonic() + EVERY_S
        stored, labels = 0, set()
        while True:
            key = keys.wait(next_tick - time.monotonic())
            if key == "q":
                print(paint("stopping: you pressed q", "bold"))
                return 0
            if key:
                msg = press(key, args.dir, state)
                if msg:
                    print(msg)
                continue
            new = follower.poll()
            for r in new:
                if r.kind == cwlog.SAMPLE:
                    _mode, pid, value = r.sample()
                    latest[pid] = value
                    stored += 1
                    labels.add(r.src)
            for line in record_lines(new):
                print(line)
            if time.monotonic() < next_tick:
                continue
            pos = obdsim.load_position(pos_file)
            print(status_line(dt.datetime.now(), stored, latest, ask_status(sock), pos,
                              duration, labels), flush=True)
            stored, labels = 0, set()
            next_tick += EVERY_S
            if pos >= duration - 1.0:
                print(paint("the end of the recorded drive", "bold"))
                return 0


def main(argv=None):
    global USE_COLOR
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default="/var/lib/carwatch/demo", help="the bench's directory")
    ap.add_argument("--capture", help="the drive obdsim serves (for its length)")
    ap.add_argument("--after-boots", type=int, default=0,
                    help="boot records in the log before this run started")
    ap.add_argument("--count-boots", action="store_true",
                    help="print how many boot records the log holds, and stop")
    ap.add_argument("--recap", action="store_true", help="the whole log's sessions")
    ap.add_argument("--no-color", action="store_true")
    args = ap.parse_args(argv)
    USE_COLOR = sys.stdout.isatty() and not args.no_color
    log = os.path.join(args.dir, "log")
    if args.count_boots:
        print(len(boots(cwlog.read_dir(log)[0])) if os.path.isdir(log) else 0)
        return 0
    if args.recap:
        for line in recap_lines(cwlog.read_dir(log)[0]):
            print(line)
        return 0
    if not args.capture:
        ap.error("--capture is needed for the live window")
    try:
        return live(args)
    except KeyboardInterrupt:
        print(paint("\nstopping: Ctrl-C", "bold"))
        return 0


if __name__ == "__main__":
    sys.exit(main())
