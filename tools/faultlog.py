#!/usr/bin/env python3
"""Turn the soak's phone notes into the ground-truth file of induced faults.

    tools/faultlog.py notes.txt --date 2026-12-04 -o soak/faults.csv

During the soak each induced fault gets two short lines in the phone's notes, typed as it
starts and as it ends, in local time:

    Fri 12-05            a date line: the lines after it are on that day
    14:02 vac on         a time, the fault, then on or off; anything after is a note
    14:12 vac off  hose back on, idle smooth
    2:30pm maf unplug    12- or 24-hour; unplug, pulled and out also start a fault,
    2:41pm maf back      back, plugged, fixed and restored also end one

The faults (DESIGN 7, decided 2026-12-02) and the area analyzed should name:

    vac, vacuum               vacuum      airfuel
    maf, sensor               sensor      sensor   (the MAF/intake-air connector)
    cool, cardboard           cooling     cool
    dongle, adapter, obd      dongle      box      (a box fault: EVALUATION 5, not 4)

Anything the tool cannot read for certain is refused with its line number, never guessed:
ground truth that is quietly wrong would make every rate computed from it wrong. Blank
lines and lines starting with # are skipped. Each row carries src (live by default: the
faults are induced on the real car), like every record in the project.
"""
import argparse
import csv
import datetime as dt
import re
import sys
from dataclasses import dataclass
from zoneinfo import ZoneInfo

KINDS = {
    "vac": "vacuum", "vacuum": "vacuum",
    "maf": "sensor", "sensor": "sensor",
    "cool": "cooling", "cardboard": "cooling",
    "dongle": "dongle", "adapter": "dongle", "obd": "dongle",
}
AREA = {"vacuum": "airfuel", "sensor": "sensor", "cooling": "cool", "dongle": "box"}
STARTS = {"on", "start", "begin", "unplug", "unplugged", "pulled", "out"}
ENDS = {"off", "end", "stop", "back", "plugged", "fixed", "restored", "done"}
SOURCES = ("live", "replay", "synth")
FIELDS = ("fault", "area", "start_utc", "end_utc", "start_wall_s", "end_wall_s", "minutes",
          "note", "src")

DATE_LINE = re.compile(r"^(?:[A-Za-z]{3,9},?\s+)?(?:(\d{4})-)?(\d{1,2})[-/](\d{1,2})$")
EVENT_LINE = re.compile(r"^(\d{1,2}):(\d{2})\s*(am|pm|a|p)?\s+(\S+)\s+(\S+)\s*(.*)$", re.I)


class NotesError(ValueError):
    """A line of the notes that cannot be read for certain."""


@dataclass
class Fault:
    fault: str
    start: dt.datetime     # aware, UTC
    end: dt.datetime
    note: str = ""
    src: str = "live"

    @property
    def area(self):
        return AREA[self.fault]

    def row(self):
        def utc(t):
            return t.strftime("%Y-%m-%dT%H:%M:%SZ")
        return {"fault": self.fault, "area": self.area, "start_utc": utc(self.start),
                "end_utc": utc(self.end), "start_wall_s": int(self.start.timestamp()),
                "end_wall_s": int(self.end.timestamp()),
                "minutes": f"{(self.end - self.start).total_seconds() / 60:.1f}",
                "note": self.note, "src": self.src}


def _clock(n, hh, mm, meridiem):
    h, m = int(hh), int(mm)
    if meridiem:
        if not 1 <= h <= 12:
            raise NotesError(f"line {n}: {hh}:{mm}{meridiem} is not a 12-hour time")
        h = h % 12 + (12 if meridiem.lower().startswith("p") else 0)
    if h > 23 or m > 59:
        raise NotesError(f"line {n}: {hh}:{mm} is not a time")
    return dt.time(h, m)


def parse_notes(text, date, tz="America/Denver", src="live"):
    """The faults in text, in order of start. date is the day the notes begin on."""
    if src not in SOURCES:
        raise NotesError(f"src must be one of {', '.join(SOURCES)}")
    zone = ZoneInfo(tz)
    day, last = date, None
    open_ = {}             # fault -> (start, note, line)
    faults = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = DATE_LINE.match(line)
        if m:
            year = int(m.group(1)) if m.group(1) else day.year
            try:
                day = dt.date(year, int(m.group(2)), int(m.group(3)))
            except ValueError as e:
                raise NotesError(f"line {n}: {line!r} is not a date ({e})") from None
            last = None
            continue
        m = EVENT_LINE.match(line)
        if not m:
            raise NotesError(f"line {n}: {line!r} is neither 'HH:MM fault on|off' nor a date")
        when = _clock(n, m.group(1), m.group(2), m.group(3))
        word, state, note = m.group(4).lower(), m.group(5).lower(), m.group(6).strip()
        if word not in KINDS:
            raise NotesError(f"line {n}: unknown fault {word!r} (one of {', '.join(KINDS)})")
        fault = KINDS[word]
        t = dt.datetime.combine(day, when, zone).astimezone(dt.timezone.utc)
        if last is not None and t < last:
            raise NotesError(f"line {n}: {line!r} is earlier than the line before it; "
                             "after midnight, add a date line")
        last = t
        if state in STARTS:
            if fault in open_:
                raise NotesError(f"line {n}: {fault} starts again, but the start on line "
                                 f"{open_[fault][2]} never ended")
            open_[fault] = (t, note, n)
        elif state in ENDS:
            if fault not in open_:
                raise NotesError(f"line {n}: {fault} ends, but never started")
            start, start_note, _ = open_.pop(fault)
            if t == start:
                raise NotesError(f"line {n}: {fault} ends the minute it starts")
            faults.append(Fault(fault, start, t, "; ".join(x for x in (start_note, note) if x),
                                src))
        else:
            raise NotesError(f"line {n}: {state!r} is neither a start "
                             f"({', '.join(sorted(STARTS))}) nor an end "
                             f"({', '.join(sorted(ENDS))})")
    if open_:
        f, (_, _, n) = next(iter(open_.items()))
        raise NotesError(f"line {n}: {f} started and never ended")
    return sorted(faults, key=lambda f: f.start)


def write_csv(faults, out):
    w = csv.DictWriter(out, fieldnames=FIELDS, lineterminator="\n")
    w.writeheader()
    for f in faults:
        w.writerow(f.row())


def read_csv(path):
    """The rows of a ground-truth file, as Faults. The scorer reads it with this."""
    out = []
    with open(path, newline="") as f:
        for i, r in enumerate(csv.DictReader(f), 2):
            if r.get("fault") not in AREA or r.get("src") not in SOURCES:
                raise NotesError(f"{path} row {i}: not a ground-truth row: {r}")
            start = dt.datetime.fromtimestamp(int(r["start_wall_s"]), dt.timezone.utc)
            end = dt.datetime.fromtimestamp(int(r["end_wall_s"]), dt.timezone.utc)
            out.append(Fault(r["fault"], start, end, r["note"], r["src"]))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("notes", help="the pasted phone notes, as a text file")
    ap.add_argument("--date", required=True, type=dt.date.fromisoformat,
                    help="the day the notes begin on, YYYY-MM-DD")
    ap.add_argument("--tz", default="America/Denver", help="the notes' time zone")
    ap.add_argument("--src", default="live", choices=SOURCES)
    ap.add_argument("-o", "--out", help="the CSV to write (default: stdout)")
    args = ap.parse_args(argv)
    with open(args.notes, encoding="utf-8") as f:
        text = f.read()
    try:
        faults = parse_notes(text, args.date, args.tz, args.src)
    except NotesError as e:
        print(f"faultlog: {args.notes}: {e}", file=sys.stderr)
        return 1
    if args.out:
        with open(args.out, "w", newline="") as out:
            write_csv(faults, out)
    else:
        write_csv(faults, sys.stdout)
    for name in AREA:
        got = [f for f in faults if f.fault == name]
        if got:
            mins = sum((f.end - f.start).total_seconds() for f in got) / 60
            print(f"faultlog: {name:8} {len(got)} induced, {mins:.0f} min, area "
                  f"{AREA[name]}, src={args.src}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
