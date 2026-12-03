#!/usr/bin/env python3
"""Score analyzed's verdicts against the soak's ground truth: catch and false-alarm rates.

    tools/faultscore.py soak/faults.csv /var/lib/carwatch/log -o soak/score [--src live]

faults.csv is tools/faultlog.py's file; the verdicts are analyzed's alerts (and cold-soak
sensor events) in storaged's log, read with tools/cwlog.py. The rules, applied to records
of one label only:

- A fault is caught if an alert begins between its start and its end plus --grace-min
  (default 5: a cooling fault's temperature takes minutes to come back). The first such
  alert's area is the area named; it is right if it is the area faultlog expects.
- Every other alert is a false alarm, including one during a dongle fault: the box's own
  faults (area box) are not detections, and analyzed should stay quiet when data stops.
- The false-alarm rate is per 10 running hours (sessions joined end to end).

DESIGN 8's targets: at least 4 of 5 caught per area, at most 1 false alarm per 10 h.
Writes score.txt (also printed) and faults_scored.csv, one row per fault.
"""
import argparse
import csv
import os
import statistics
import sys
from collections import Counter

import cwlog
import faultlog
import soakreport

EV_ALERT, EV_COLDSOAK = cwlog.EV_ANA_ALERT, cwlog.EV_ANA_COLDSOAK
AREAS = ("sensor", "airfuel", "cool")
CATCH_MIN = 0.8                 # 4 of 5
FALSE_MAX_PER_10H = 1.0


def alerts(records, src):
    """(wall_s, area, kind) of each alert and cold-soak event of label src, in time order.
    The time is the data's (wall_s= in the text) when analyzed gave one, else the record's."""
    out = []
    for r in records:
        if r.kind != cwlog.EVENT or r.src != src:
            continue
        code, text = r.event()
        if code not in (EV_ALERT, EV_COLDSOAK):
            continue
        f = cwlog.fields(text)
        t = int(f.get("wall_s", 0)) or r.wall_ns // 10**9
        out.append((t, f.get("area", "unknown"), "alert" if code == EV_ALERT else "coldsoak"))
    return sorted(out)


def score(faults, found, grace_s=300):
    """Per-fault rows, the confusion counts, and the false alarms."""
    rows = []
    for f in faults:
        start, end = int(f.start.timestamp()), int(f.end.timestamp())
        hits = [i for i, (t, _, _) in enumerate(found) if start <= t <= end + grace_s]
        row = {"fault": f.fault, "expected": f.area, "start_wall_s": start,
               "end_wall_s": end, "caught": "", "named": "", "right": "", "latency_s": "",
               "src": f.src}
        if f.area in AREAS:
            if hits:
                t, area, _ = found[hits[0]]
                row.update(caught=1, named=area, right=int(area == f.area),
                           latency_s=t - start)
            else:
                row.update(caught=0, named="none", right=0)
        rows.append(row)
    box = [(int(f.start.timestamp()), int(f.end.timestamp())) for f in faults
           if f.area == "box"]
    false = []
    for t, area, kind in found:
        in_box = any(a <= t <= b + grace_s for a, b in box)
        in_scored = any(r["expected"] in AREAS and r["start_wall_s"] <= t <=
                        r["end_wall_s"] + grace_s for r in rows)
        if not in_scored:
            false.append({"wall_s": t, "area": area, "kind": kind, "during_box_fault": in_box})
    confusion = Counter((r["expected"], r["named"]) for r in rows if r["expected"] in AREAS)
    return rows, confusion, false


def render(rows, confusion, false, running_h, src, grace_s):
    out = [f"fault score: src={src}, grace {grace_s // 60} min after each fault's end"]
    scored = [r for r in rows if r["expected"] in AREAS]
    out.append("")
    out.append(f"{'area':8} {'caught':>7} {'named right':>12} {'latency s (median)':>19}  "
               f"target >= {CATCH_MIN:.0%}")
    for area in AREAS:
        rs = [r for r in scored if r["expected"] == area]
        if not rs:
            out.append(f"{area:8} {'-':>7} {'-':>12} {'-':>19}  none induced")
            continue
        caught = sum(r["caught"] for r in rs)
        right = sum(r["right"] for r in rs)
        lat = [r["latency_s"] for r in rs if r["caught"]]
        med = f"{statistics.median(lat):.0f}" if lat else "-"
        ok = "met" if caught / len(rs) >= CATCH_MIN else "MISSED"
        out.append(f"{area:8} {f'{caught}/{len(rs)}':>7} {f'{right}/{len(rs)}':>12} "
                   f"{med:>19}  {ok}")
    out.append("")
    named = sorted({n for _, n in confusion} | set(AREAS) | {"none"},
                   key=lambda n: (n not in AREAS, n == "none", n))
    out.append("confusion (rows: induced, columns: named by the first alert)")
    out.append(f"{'':10}" + "".join(f"{n:>9}" for n in named))
    for area in AREAS:
        out.append(f"{area:10}" + "".join(f"{confusion[(area, n)]:>9}" for n in named))
    out.append("")
    rate = len(false) / running_h * 10 if running_h > 0 else float("nan")
    ok = "met" if rate <= FALSE_MAX_PER_10H else "MISSED"
    out.append(f"false alarms: {len(false)} in {running_h:.2f} running hours = {rate:.2f} per "
               f"10 h, target <= {FALSE_MAX_PER_10H:.0f}: {ok}")
    for x in false:
        where = " (during a dongle fault)" if x["during_box_fault"] else ""
        out.append(f"  {soakreport.utc(x['wall_s'] * 10**9)} {x['kind']} area={x['area']}"
                   f"{where}")
    boxes = [r for r in rows if r["expected"] == "box"]
    if boxes:
        out.append(f"box faults (EVALUATION 5, not scored here): {len(boxes)}")
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("faults", help="tools/faultlog.py's CSV")
    ap.add_argument("logdir", help="storaged's log directory")
    ap.add_argument("-o", "--out", required=True, help="the directory to write into")
    ap.add_argument("--src", default="live", choices=tuple(cwlog.SRC.values()))
    ap.add_argument("--grace-min", type=float, default=5.0)
    args = ap.parse_args(argv)
    faults = [f for f in faultlog.read_csv(args.faults) if f.src == args.src]
    records, _ = cwlog.read_dir(args.logdir)
    if not faults or not records:
        print(f"faultscore: no faults or no records labeled {args.src}", file=sys.stderr)
        return 1
    running_h = soakreport.analyze(records, args.src)["running_h"]
    grace_s = int(args.grace_min * 60)
    rows, confusion, false = score(faults, alerts(records, args.src), grace_s)
    text = render(rows, confusion, false, running_h, args.src, grace_s)
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "score.txt"), "w") as f:
        f.write(text)
    with open(os.path.join(args.out, "faults_scored.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
