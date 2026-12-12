#!/usr/bin/env python3
"""Cut a stretch of one boot out of storaged's log into a capture obdsim can serve.

    tools/logcapture.py LOGDIR --boot 2 --from-min 0 --minutes 15 -o OUT/drive.jsonl

storaged keeps each sample's reply bytes (include/store/record.h), so a stretch of a
drive the box recorded can be served again byte for byte by `tools/obdsim.py --capture`,
as the demo bench does (docs/DEMO.md). The output is tools/obdlog.py's schema: a header
(the adapter, protocol, voltage and VIN hash from obdd's `session` event, the supported
list from `supported`, the once-read PIDs from `static_pids`), one `sample` line per
committed sample with its `raw` bytes, and a footer. The minutes count from the boot's
first sample.

The label is the log's, unchanged (CLAUDE.md 2.7): a stretch of the soak stays `live`,
because it was; obdsim then says REPLAY and everything downstream is labeled `replay`.
It refuses a boot whose records carry more than one label, and a stretch that overlaps
an alert from analyzed, so the demo never replays an anomaly as if it were normal.
Only committed, CRC-checked records are read (tools/cwlog.py).
"""
import argparse
import datetime as dt
import json
import os
import sys

import cwlog
import obdlib


def _iso(wall_ns):
    t = dt.datetime.fromtimestamp(wall_ns / 1e9, dt.timezone.utc)
    return t.isoformat(timespec="milliseconds")


def _hex(b):
    return " ".join(f"{x:02X}" for x in b)


def cut(records, boot, from_s, seconds, source="storaged log"):
    """The capture's lines (header, samples, footer) for one boot's stretch, as dicts.
    Raises ValueError for a stretch it will not cut."""
    mine = [r for r in records if r.boot == boot]
    samples = [r for r in mine if r.kind == cwlog.SAMPLE]
    if not samples:
        raise ValueError(f"boot {boot} has no samples")
    labels = {r.src for r in mine}
    if len(labels) != 1:
        raise ValueError(f"boot {boot} mixes labels {sorted(labels)}: refused")
    src = labels.pop()
    t0 = samples[0].mono_ns
    lo, hi = t0 + int(from_s * 1e9), t0 + int((from_s + seconds) * 1e9)

    session, supported, static = {}, [], {}
    for r in mine:
        if r.kind != cwlog.EVENT:
            continue
        code, text = r.event()
        if code == cwlog.EV_OBD_SESSION:
            session = _quoted_fields(text)
        elif code == cwlog.EV_OBD_SUPPORTED:
            supported = cwlog.fields(text).get("pids", "").split(",")
        elif code == cwlog.EV_OBD_STATIC_PIDS:
            static = {p: {"raw_all": [_hex(bytes.fromhex(v))]}
                      for p, v in cwlog.fields(text).items()}
        elif code == cwlog.EV_ANA_ALERT:
            secs = float(cwlog.fields(text).get("secs", "0"))
            start = r.mono_ns - int(secs * 1e9)
            if start < hi and r.mono_ns > lo:
                raise ValueError(
                    f"an alert from analyzed falls in the stretch ({text}): refused")

    rows = [r for r in samples if lo <= r.mono_ns < hi]
    if not rows:
        raise ValueError(f"boot {boot} has no samples from {from_s} s for {seconds} s")
    out = []
    for i, r in enumerate(rows, start=1):
        _mode, pid, n, raw, _value = cwlog.SAMPLE_BODY.unpack_from(r.body)
        data = raw[:n]
        val, unit = obdlib.decode(pid, data)
        out.append({"type": "sample", "src": src, "seq": i, "t_mono": r.mono_ns / 1e9,
                    "t_wall": _iso(r.wall_ns), "pid": f"{pid:02X}", "raw": _hex(data),
                    "val": val, "unit": unit, "n_ecu": 1})
    pids = sorted({row["pid"] for row in out})
    header = {"type": "header", "src": src, "seq": 0, "t_mono": rows[0].mono_ns / 1e9,
              "t_wall": _iso(rows[0].wall_ns), "tool": "logcapture 1", "schema": 1,
              "port": f"{source} boot {boot}",
              "adapter": session.get("adapter", ""), "protocol": session.get("protocol", ""),
              "voltage": session.get("voltage", ""), "vin_hash": session.get("vin_hash", ""),
              "supported": [p for p in supported if p], "static": static, "pids": pids,
              "cut": {"boot": boot, "from_s": from_s, "seconds": seconds}}
    span = (rows[-1].mono_ns - rows[0].mono_ns) / 1e9
    footer = {"type": "footer", "src": src, "seq": len(out) + 1,
              "t_mono": rows[-1].mono_ns / 1e9, "t_wall": _iso(rows[-1].wall_ns),
              "reason": "cut", "seconds": round(span, 3), "samples": len(out),
              "events": 0, "gps": 0}
    return [header] + out + [footer]


def _quoted_fields(text):
    """key=value words of an event's text, where a value may be "quoted with spaces"."""
    out, i = {}, 0
    while i < len(text):
        eq = text.find("=", i)
        if eq < 0:
            break
        key = text[i:eq].strip()
        if text[eq + 1:eq + 2] == '"':
            end = text.find('"', eq + 2)
            end = len(text) if end < 0 else end
            out[key] = text[eq + 2:end]
            i = end + 1
        else:
            end = text.find(" ", eq + 1)
            end = len(text) if end < 0 else end
            out[key] = text[eq + 1:end]
            i = end
        i += 1 if i < len(text) and text[i] == " " else 0
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("logdir", help="a directory of storaged's log-*.cwr segments")
    ap.add_argument("--boot", type=int, required=True, help="the boot to cut from")
    ap.add_argument("--from-min", type=float, default=0.0,
                    help="minutes after the boot's first sample (default 0)")
    ap.add_argument("--minutes", type=float, required=True, help="how long a stretch")
    ap.add_argument("-o", "--out", required=True, help="the capture to write (.jsonl)")
    args = ap.parse_args(argv)
    records, aside = cwlog.read_dir(args.logdir)
    try:
        lines = cut(records, args.boot, args.from_min * 60, args.minutes * 60,
                    source=f"storaged log {os.path.basename(os.path.normpath(args.logdir))}")
    except ValueError as e:
        print(f"logcapture: {e}", file=sys.stderr)
        return 1
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w") as f:
        for line in lines:
            f.write(json.dumps(line, separators=(",", ":")) + "\n")
    foot = lines[-1]
    print(f"logcapture: {foot['samples']} samples, {foot['seconds']:.1f} s, "
          f"src={foot['src']}, from boot {args.boot} -> {args.out}"
          + (f" (set aside in the log: {aside})" if any(aside.values()) else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
