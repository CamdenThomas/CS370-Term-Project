#!/usr/bin/env python3
"""EVALUATION §6.2's supervision table, from one run of scripts/exp_kill.sh (expkill, #92).

    tools/expkill.py /var/lib/carwatch/exp/kill-<stamp>

The run directory holds kills.csv, one row per `kill -9` the script sent (its wall time in
ms, the pid it killed, the pid that replaced it, and descriptor counts), and
supervisor.out, the bench's stdout. Every event is in that stdout with the sender's own
wall time to the millisecond (src/ipc/uds.c's ev_send logs before it queues), so the
times here are not delayed by storaged's batching, and a killed storaged costs nothing.

Per trial, measured from the kill: detect is the supervisor's child_exit for the killed
pid; back up is the child_start that follows; for obdd, reading again is the first
session event the new obdd logs. The box states are every box_state `to=` logged from the
kill until the next kill. A trial with no child_exit for its pid is counted missed. A
supervisor whose descriptor count grows across kills, or a child whose count differs from
one start to the next, is a leak across restart (CLAUDE.md 2.6).
"""
# cspell:words expkill
import argparse
import csv
import datetime as dt
import os
import re
import statistics
import sys
from dataclasses import dataclass, field

import cwlog

EV_EXIT = cwlog.EV_SUP_CHILD_EXIT
EV_START = cwlog.EV_SUP_CHILD_START
EV_BOX = cwlog.EV_SUP_BOX_STATE
EV_SESSION = cwlog.EV_OBD_SESSION
WINDOW_MS = 60000   # the last kill's states are read this long after it

LINE = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3})Z "   # the sender's time
                  r"\S+\s+\S+\s+src=\S+\s+pid=(\d+) "                    # level, who, pid
                  r"event code=0x([0-9a-fA-F]{4}) src=\S+ ?(.*)$")
CHILDREN = ("obdd", "storaged", "analyzed", "statusd")


@dataclass
class Event:
    t_ms: int
    logger_pid: int
    code: int
    fields: dict


@dataclass
class Child:
    trials: int = 0
    missed: int = 0
    detect_ms: list = field(default_factory=list)
    up_ms: list = field(default_factory=list)
    ready_ms: list = field(default_factory=list)
    states: list = field(default_factory=list)
    sup_fds: list = field(default_factory=list)
    child_fds: set = field(default_factory=set)

    @property
    def sup_fd_growth(self):
        return max(self.sup_fds) - self.sup_fds[0] if self.sup_fds else 0


def parse_line(text):
    """One event line of the journal, or None for anything else."""
    m = LINE.match(text.rstrip("\n"))
    if not m:
        return None
    t = dt.datetime.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S.%f")
    t_ms = round(t.replace(tzinfo=dt.timezone.utc).timestamp() * 1000)
    fields = dict(kv.split("=", 1) for kv in m.group(4).split() if "=" in kv)
    return Event(t_ms, int(m.group(2)), int(m.group(3), 16), fields)


def first(events, after_ms, pred):
    return next((e for e in events if e.t_ms >= after_ms and pred(e)), None)


def summarize(run_dir):
    with open(os.path.join(run_dir, "supervisor.out"), errors="replace") as f:
        events = sorted((e for e in map(parse_line, f) if e), key=lambda e: e.t_ms)
    with open(os.path.join(run_dir, "kills.csv")) as f:
        kills = sorted(csv.DictReader(f), key=lambda k: int(k["kill_ms"]))

    rows = {}
    for i, k in enumerate(kills):
        name, kill = k["name"], int(k["kill_ms"])
        end = int(kills[i + 1]["kill_ms"]) if i + 1 < len(kills) else kill + WINDOW_MS
        c = rows.setdefault(name, Child())
        c.trials += 1
        c.sup_fds += [int(k["sup_fds_before"]), int(k["sup_fds_after"])]
        if int(k["child_fds"]) > 0:
            c.child_fds.add(int(k["child_fds"]))
        ex = first(events, kill,
                   lambda e: e.code == EV_EXIT and e.fields.get("pid") == k["old_pid"])
        if ex is None:
            c.missed += 1
            continue
        c.detect_ms.append(ex.t_ms - kill)
        st = first(events, ex.t_ms,
                   lambda e: e.code == EV_START and e.fields.get("name") == name)
        if st is not None:
            c.up_ms.append(st.t_ms - kill)
            new = int(st.fields.get("pid", "0"))
            se = first(events, st.t_ms,
                       lambda e: e.code == EV_SESSION and e.logger_pid == new)
            if se is not None and se.t_ms < end:
                c.ready_ms.append(se.t_ms - kill)
        for e in events:
            if kill <= e.t_ms < end and e.code == EV_BOX:
                to = e.fields.get("to")
                if to and to not in c.states:
                    c.states.append(to)
    return rows


def p50_max(xs):
    if not xs:
        return "—"
    return f"{statistics.median(xs):g} / {max(xs)}"


def table(rows):
    out = ["| Child | Trials | Detect p50 / max (ms) | Back up p50 / max (ms) | "
           "Reading again p50 / max (ms) | Box during | Supervisor fds | Child fds |",
           "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for name in [n for n in CHILDREN if n in rows] + sorted(set(rows) - set(CHILDREN)):
        c = rows[name]
        trials = f"{c.trials}" + (f" ({c.missed} missed)" if c.missed else "")
        states = " → ".join(c.states) if c.states else "—"
        fds = ", ".join(str(n) for n in sorted(c.child_fds)) or "—"
        out.append(f"| {name} | {trials} | {p50_max(c.detect_ms)} | {p50_max(c.up_ms)} | "
                   f"{p50_max(c.ready_ms)} | {states} | +{c.sup_fd_growth} | {fds} |")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir", help="the directory scripts/exp_kill.sh wrote")
    args = ap.parse_args(argv)
    print(table(summarize(args.run_dir)))
    print("\nsrc: replay (the bench's obdsim); times from each sender's own journal line.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
