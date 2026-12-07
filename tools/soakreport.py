#!/usr/bin/env python3
"""The soak's figures, from the log itself: text, CSV and a PNG.

    tools/soakreport.py /var/lib/carwatch/log -o soak/report [--src live]

It reads storaged's committed records (tools/cwlog.py) and writes to the output directory:

    report.txt     sessions, labels, supervisor and obdd events, per-process CPU and RSS,
                   capture-to-durable lag and request rate against DESIGN 8's targets,
                   and analyzed's verdicts (also printed)
    sessions.csv   one row per boot: how the last one ended, span, samples, losses
    stats.csv      one row per CPU and RSS reading the supervisor logged (EV_SUP_STATS)
    verdicts.csv   one row per alert and clear analyzed logged
    timing.csv     one row per 5-minute stats interval of storaged (lag) and obdd (requests)
    rss.png        RSS against running hours, one panel per process (EVALUATION 3)

Running hours join the sessions end to end: the box is off between key cycles, and a
leak only grows while it runs. Every row carries src. With --src, records of any other
label are set aside and counted, never mixed in; without it, a log holding more than one
label is reported as mixed in the first line.
"""
import argparse
import csv
import datetime as dt
import os
import statistics
import sys
from collections import Counter, defaultdict

import cwlog
from cwlog import (EV_ANA_ALERT as EV_ALERT, EV_ANA_CLEAR as EV_CLEAR,
                   EV_SUP_BOX_STATE as EV_BOX, EV_SUP_CHILD_EXIT as EV_CHILD_EXIT,
                   EV_SUP_CHILD_FAILED as EV_CHILD_FAILED,
                   EV_SUP_CHILD_START as EV_CHILD_START, EV_SUP_STATS as EV_STATS,
                   EV_STORE_STATS as EV_STORE, EV_OBD_STATS)

# obdd's link and sensor events, counted by name.
OBD_EVENTS = {cwlog.EV[n]: cwlog.event_name(cwlog.EV[n]) for n in (
    "EV_OBD_LINK_LOST", "EV_OBD_RECONNECTED", "EV_OBD_REPLY_BAD", "EV_OBD_ADAPTER_RESET",
    "EV_OBD_ECU_SILENT", "EV_OBD_ECU_AWAKE", "EV_OBD_PID_ABSENT", "EV_OBD_PID_PRESENT",
    "EV_OBD_MIL_ON")}
PROCESSES = ("supervisor", "storaged", "obdd", "analyzed", "statusd")

# DESIGN 8's targets.
RSS_SLOPE_MAX_KB_H = 100.0
CPU_EACH_MAX_PCT = 10.0
CPU_ALL_MAX_PCT = 25.0
LAG_P50_MAX_MS = 1200
LAG_P99_MAX_MS = 2500
RATE_MIN_PER_S = 15.0


def utc(wall_ns):
    return dt.datetime.fromtimestamp(wall_ns / 1e9, dt.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def slope(xs, ys):
    """Least-squares slope of ys on xs, or None with fewer than two distinct xs."""
    n = len(xs)
    if n < 2:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx


def analyze(records, src=None):
    """Everything the report says, as plain data."""
    labels = Counter(r.src for r in records)
    kept = [r for r in records if src is None or r.src == src]
    set_aside = len(records) - len(kept)

    sessions = {}                      # boot -> dict, in order of first appearance
    for r in kept:
        s = sessions.setdefault(r.boot, {
            "boot": r.boot, "prev_end": "", "first_mono": r.mono_ns, "last_mono": r.mono_ns,
            "first_wall": r.wall_ns, "last_wall": r.wall_ns, "samples": 0,
            "bytes_truncated": 0, "records_lost": 0, "untrusted_wall": 0, "src": set()})
        s["first_mono"] = min(s["first_mono"], r.mono_ns)
        s["last_mono"] = max(s["last_mono"], r.mono_ns)
        s["first_wall"] = min(s["first_wall"], r.wall_ns)
        s["last_wall"] = max(s["last_wall"], r.wall_ns)
        s["src"].add(r.src)
        if r.flags & cwlog.FLAG_WALL_UNTRUSTED:
            s["untrusted_wall"] += 1
        if r.kind == cwlog.SAMPLE:
            s["samples"] += 1
        elif r.kind == cwlog.BOOT:
            s["prev_end"], s["bytes_truncated"], s["records_lost"] = r.boot_info()
    offset, run0 = 0, {}
    for b, s in sessions.items():
        run0[b] = offset
        s["running_s"] = (s["last_mono"] - s["first_mono"]) / 1e9
        offset += s["running_s"]

    def running_h(r):
        return (run0[r.boot] + (r.mono_ns - sessions[r.boot]["first_mono"]) / 1e9) / 3600

    stats, verdicts, box, timing = [], [], [], []
    exits, starts, storms, obd = Counter(), Counter(), Counter(), Counter()
    exit_how = defaultdict(Counter)
    for r in kept:
        if r.kind != cwlog.EVENT:
            continue
        code, text = r.event()
        f = cwlog.fields(text)
        if code == EV_STATS and "rss_kib" in f:
            stats.append({"wall_utc": utc(r.wall_ns), "running_h": running_h(r),
                          "boot": r.boot, "mono_ns": r.mono_ns, "name": f.get("name"),
                          "pid": int(f.get("pid", 0)),
                          "cpu_ms": int(f.get("utime_ms", 0)) + int(f.get("stime_ms", 0)),
                          "rss_kib": int(f["rss_kib"]), "src": r.src})
        elif code == EV_CHILD_START:
            starts[f.get("name")] += 1
        elif code == EV_CHILD_EXIT:
            exits[f.get("name")] += 1
            how = (f"signal={f['signal']}" if "signal" in f
                   else f"status={f.get('status', '?')}")
            exit_how[f.get("name")][how] += 1
        elif code == EV_CHILD_FAILED:
            storms[f.get("name")] += 1
        elif code == EV_BOX:
            box.append((r.boot, r.mono_ns, f.get("to")))
        elif code in OBD_EVENTS:
            obd[OBD_EVENTS[code]] += 1
        elif code == EV_STORE and int(f.get("samples", 0)) > 0:
            timing.append({"wall_utc": utc(r.wall_ns), "boot": r.boot, "kind": "lag",
                           "n": int(f["samples"]), "p50_ms": int(f["lag_ms_p50"]),
                           "p99_ms": int(f["lag_ms_p99"]), "max_ms": int(f["lag_ms_max"]),
                           "rate_per_s": "", "interval_s": "", "src": r.src})
        elif code == EV_OBD_STATS and int(f.get("requests", 0)) > 0:
            timing.append({"wall_utc": utc(r.wall_ns), "boot": r.boot, "kind": "requests",
                           "n": int(f["requests"]), "p50_ms": int(f["reply_ms_p50"]),
                           "p99_ms": int(f["reply_ms_p99"]), "max_ms": int(f["reply_ms_max"]),
                           "rate_per_s": float(f["rate_per_s"]),
                           "interval_s": float(f["interval_s"]), "src": r.src})
        elif code in (EV_ALERT, EV_CLEAR):
            verdicts.append({"wall_utc": utc(r.wall_ns), "wall_s": r.wall_ns // 10**9,
                             "kind": "alert" if code == EV_ALERT else "clear",
                             "area": f.get("area"), "pid": f.get("pid"),
                             "score": f.get("score"), "secs": f.get("secs"), "src": r.src})

    box_h = Counter()                  # hours in each box state, each to the next or the end
    for i, (b, mono, state) in enumerate(box):
        nxt = box[i + 1] if i + 1 < len(box) and box[i + 1][0] == b else None
        end = nxt[1] if nxt else sessions[b]["last_mono"]
        box_h[state] += max(0, end - mono) / 3.6e12

    processes, seen = {}, {s["name"] for s in stats}
    for name in [n for n in PROCESSES if n in seen] + sorted(seen - set(PROCESSES)):
        rows = [s for s in stats if s["name"] == name]
        cpu = []
        for a, b in zip(rows, rows[1:]):
            if (a["boot"], a["pid"]) == (b["boot"], b["pid"]) and b["mono_ns"] > a["mono_ns"]:
                cpu.append(100 * (b["cpu_ms"] - a["cpu_ms"]) / ((b["mono_ns"] - a["mono_ns"])
                                                              / 1e6))
        processes[name] = {"readings": len(rows), "rss_first": rows[0]["rss_kib"],
                       "rss_last": rows[-1]["rss_kib"],
                       "rss_max": max(s["rss_kib"] for s in rows),
                       "slope": slope([s["running_h"] for s in rows],
                                      [s["rss_kib"] for s in rows]),
                       "cpu_mean": sum(cpu) / len(cpu) if cpu else None,
                       "cpu_max": max(cpu) if cpu else None}

    return {"labels": labels, "src": src, "set_aside": set_aside,
            "sessions": list(sessions.values()), "running_h": offset / 3600,
            "stats": stats, "processes": processes, "verdicts": verdicts, "starts": starts,
            "exits": exits, "exit_how": exit_how, "storms": storms, "obd": obd,
            "box_h": box_h, "timing": timing}


def _met(ok):
    return "met" if ok else "MISSED"


def render(a, aside):
    out = []
    labels = ", ".join(f"{k}={v}" for k, v in sorted(a["labels"].items())) or "none"
    if a["src"]:
        out.append(f"soak report: src={a['src']} (records of other labels set aside: "
                   f"{a['set_aside']})")
    elif len(a["labels"]) > 1:
        out.append(f"soak report: MIXED LABELS {labels}: rerun with --src")
    else:
        out.append(f"soak report: src={next(iter(a['labels']), 'none')}")
    out.append(f"records by label: {labels}; set aside by the reader: torn "
               f"{aside['torn_bytes']} bytes, uncommitted {aside['uncommitted']} records")
    s = a["sessions"]
    if s:
        out.append(f"span: {utc(s[0]['first_wall'])} to {utc(s[-1]['last_wall'])}; "
                   f"{len(s)} sessions, {a['running_h']:.2f} running hours")
    ends = Counter(x["prev_end"] for x in s)
    out.append("how each session's predecessor ended: " +
               (", ".join(f"{k}={v}" for k, v in sorted(ends.items())) or "no boot records"))
    out.append(f"lost at recovery: {sum(x['records_lost'] for x in s)} records, "
               f"{sum(x['bytes_truncated'] for x in s)} bytes; records with an untrusted "
               f"clock: {sum(x['untrusted_wall'] for x in s)}")
    out.append(f"samples: {sum(x['samples'] for x in s)}")

    out.append("")
    out.append("supervisor (mechanism E):")
    for name in sorted(set(a["starts"]) | set(a["exits"])):
        how = ", ".join(f"{k} x{v}" for k, v in sorted(a["exit_how"][name].items()))
        out.append(f"  {name:10} starts {a['starts'][name]:4}  exits {a['exits'][name]:4}"
                   f"  storms {a['storms'][name]}" + (f"  ({how})" if how else ""))
    out.append("  box hours: " + (", ".join(f"{k} {v:.2f}" for k, v in
                                            sorted(a["box_h"].items())) or "none logged"))
    out.append("obdd events: " + (", ".join(f"{k}={v}" for k, v in
                                           sorted(a["obd"].items())) or "none"))

    out.append("")
    out.append(f"per process (DESIGN 8: RSS slope < {RSS_SLOPE_MAX_KB_H:.0f} KB per running "
               f"hour; CPU each <= {CPU_EACH_MAX_PCT:.0f} %, all <= {CPU_ALL_MAX_PCT:.0f} %):")
    total = 0.0
    for name, p in a["processes"].items():
        sl = p["slope"]
        sl_s = "n/a" if sl is None else f"{sl:+.1f} KB/h {_met(sl < RSS_SLOPE_MAX_KB_H)}"
        if p["cpu_mean"] is None:
            cpu_s = "cpu n/a"
        else:
            total += p["cpu_mean"]
            cpu_s = (f"cpu mean {p['cpu_mean']:.2f} % max {p['cpu_max']:.2f} % "
                     f"{_met(p['cpu_mean'] <= CPU_EACH_MAX_PCT)}")
        out.append(f"  {name:10} {p['readings']:4} readings  rss {p['rss_first']} -> "
                   f"{p['rss_last']} KiB (max {p['rss_max']})  slope {sl_s}  {cpu_s}")
    if a["processes"]:
        out.append(f"  all        cpu mean {total:.2f} % {_met(total <= CPU_ALL_MAX_PCT)}")

    out.extend(render_timing(a["timing"]))

    out.append("")
    alerts = [v for v in a["verdicts"] if v["kind"] == "alert"]
    out.append(f"verdicts: {len(alerts)} alerts, {len(a['verdicts']) - len(alerts)} clears")
    for v in a["verdicts"]:
        out.append(f"  {v['wall_utc']} {v['kind']:5} area={v['area']} pid={v['pid']} "
                   f"score={v['score']} src={v['src']}")
    return "\n".join(out) + "\n"


def render_timing(timing):
    """DESIGN 8's lag and rate lines. storaged and obdd log percentiles per 5-minute
    interval, and a whole-soak percentile cannot be rebuilt from them, so the lag is
    judged on every interval's p99; the rate, as DESIGN 8 states it, per drive."""
    out = ["", f"timing (DESIGN 8: capture to durable p50 <= {LAG_P50_MAX_MS} ms, p99 <= "
               f"{LAG_P99_MAX_MS} ms; >= {RATE_MIN_PER_S:.0f} requests/s per drive), "
               "from the 5-minute stats:"]
    lag = [t for t in timing if t["kind"] == "lag"]
    if lag:
        p50 = statistics.median(t["p50_ms"] for t in lag)
        p99 = [t["p99_ms"] for t in lag]
        over = sum(x > LAG_P99_MAX_MS for x in p99)
        out.append(f"  lag        {len(lag)} intervals  p50 median {p50:.0f} ms "
                   f"{_met(p50 <= LAG_P50_MAX_MS)}  p99 median {statistics.median(p99):.0f} "
                   f"ms, worst {max(p99)} ms, {over} over {LAG_P99_MAX_MS} ms "
                   f"{_met(over == 0)}  max {max(t['max_ms'] for t in lag)} ms")
    else:
        out.append("  lag        no storaged stats logged")
    req = [t for t in timing if t["kind"] == "requests"]
    drives = defaultdict(lambda: [0, 0.0])          # boot -> [requests, seconds]
    for t in req:
        drives[t["boot"]][0] += t["n"]
        drives[t["boot"]][1] += t["interval_s"]
    rates = [n / s for n, s in drives.values() if s > 0]
    if rates:
        out.append(f"  requests   {len(rates)} drives  rate min {min(rates):.1f}/s median "
                   f"{statistics.median(rates):.1f}/s {_met(min(rates) >= RATE_MIN_PER_S)}  "
                   f"reply p99 worst {max(t['p99_ms'] for t in req)} ms")
    else:
        out.append("  requests   no obdd stats logged")
    return out


def write_csvs(a, outdir):
    def write(name, fields, rows):
        with open(os.path.join(outdir, name), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore",
                               lineterminator="\n")
            w.writeheader()
            w.writerows(rows)

    sessions = [dict(x, start_utc=utc(x["first_wall"]), end_utc=utc(x["last_wall"]),
                     running_min=f"{x['running_s'] / 60:.1f}",
                     src="+".join(sorted(x["src"]))) for x in a["sessions"]]
    write("sessions.csv", ("boot", "prev_end", "start_utc", "end_utc", "running_min",
                           "samples", "bytes_truncated", "records_lost", "untrusted_wall",
                           "src"), sessions)
    stats = [dict(s, running_h=f"{s['running_h']:.4f}") for s in a["stats"]]
    write("stats.csv", ("wall_utc", "running_h", "boot", "name", "pid", "cpu_ms", "rss_kib",
                        "src"), stats)
    write("verdicts.csv", ("wall_utc", "wall_s", "kind", "area", "pid", "score", "secs",
                           "src"), a["verdicts"])
    write("timing.csv", ("wall_utc", "boot", "kind", "n", "p50_ms", "p99_ms", "max_ms",
                         "rate_per_s", "interval_s", "src"), a["timing"])


def plot_rss(a, path):
    """RSS against running hours, one panel per process. False if matplotlib is absent."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False
    ink, ink2, grid, axis, series = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#257de0"
    names = list(a["processes"])
    fig, axes = plt.subplots(max(1, len(names)), 1, sharex=True, squeeze=False,
                             figsize=(8, 1.6 * max(1, len(names)) + 0.8))
    bounds, acc = [], 0.0               # where each session after the first begins
    for s in a["sessions"][:-1]:
        acc += s["running_s"]
        bounds.append(acc / 3600)
    for ax, name in zip(axes[:, 0], names):
        rows = [s for s in a["stats"] if s["name"] == name]
        ax.plot([s["running_h"] for s in rows], [s["rss_kib"] for s in rows], color=series,
                linewidth=1.5, marker="o", markersize=3)
        for x in bounds:
            ax.axvline(x, color=axis, linewidth=0.8, linestyle=":")
        sl = a["processes"][name]["slope"]
        ax.set_title(f"{name}" + ("" if sl is None else f"  ({sl:+.0f} KB per running hour)"),
                     loc="left", fontsize=9, color=ink)
        ax.grid(axis="y", color=grid, linewidth=0.6)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(axis)
        ax.tick_params(colors=ink2, labelsize=8)
        ax.set_ylabel("RSS, KiB", fontsize=8, color=ink2)
    axes[-1, 0].set_xlabel("running hours (sessions joined end to end; dotted: a key cycle)",
                           fontsize=8, color=ink2)
    label = a["src"] or "+".join(sorted(a["labels"])) or "none"
    fig.suptitle(f"RSS per process over the soak, src={label}", x=0.01, ha="left",
                 fontsize=10, color=ink)
    fig.tight_layout()
    fig.savefig(path, dpi=150, facecolor="#ffffff")
    plt.close(fig)
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("logdir", help="storaged's log directory")
    ap.add_argument("-o", "--out", required=True, help="the directory to write into")
    ap.add_argument("--src", choices=tuple(cwlog.SRC.values()),
                    help="report only records of this label")
    args = ap.parse_args(argv)
    records, aside = cwlog.read_dir(args.logdir)
    if not records:
        print(f"soakreport: no committed records in {args.logdir}", file=sys.stderr)
        return 1
    os.makedirs(args.out, exist_ok=True)
    a = analyze(records, args.src)
    text = render(a, aside)
    if not plot_rss(a, os.path.join(args.out, "rss.png")):
        text += "no rss.png: matplotlib is not installed (requirements-analysis.txt)\n"
    with open(os.path.join(args.out, "report.txt"), "w") as f:
        f.write(text)
    write_csvs(a, args.out)
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
