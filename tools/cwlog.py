"""Read storaged's log (include/store/record.h) from Python, for the soak's reports.

A log directory holds segments log-<first seq>.cwr. Each record is a 40-byte header, a
body and a CRC-32 over both; records come in batches, BEGIN ... COMMIT, and a batch counts
only once its COMMIT is on disk (D-041). read_dir gives the committed records of every
segment in order, and what it set aside: a torn tail (a record cut short or failing its
CRC, where reading that segment stops) and an uncommitted tail (whole records after the
last COMMIT). storaged's own recovery truncates both at its next start, so on a log it has
reopened both are zero.

The event codes are read from include/common/events.h, the one table of them, and named
as it names them: cwlog.EV_SUP_STATS, cwlog.EV_ANA_ALERT and the rest. Writer, ev and
sample write a log as storaged does, for tests and fixtures.

This is for tools and tests only: the product's reader is C (src/analysis/logread.c).
"""
import glob
import os
import re
import struct
import zlib
from dataclasses import dataclass

# The header: magic kind body_len seq mono_ns wall_ns src flags reserved boot_id.
HDR = struct.Struct("<IHHQQQBBHI")  # cspell:disable-line
CRC = struct.Struct("<I")
MAGIC = 0x31525743
SAMPLE, BEGIN, COMMIT, BOOT, SHUTDOWN, EVENT = 1, 2, 3, 4, 5, 6
SRC = {1: "live", 2: "replay", 3: "synth"}
FLAG_WALL_UNTRUSTED = 0x01
PREV_END = {0: "clean", 1: "recovered", 2: "first"}
SAMPLE_BODY = struct.Struct("<BBB5sf")
BOOT_BODY = struct.Struct("<B3sII")

EVENTS_H = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "include", "common",
                        "events.h")


def _event_codes(path=EVENTS_H):
    with open(path) as f:
        return {m[1]: int(m[2], 16)
                for m in re.finditer(r"^#define (EV_\w+)\s+0x([0-9A-Fa-f]+)u", f.read(), re.M)}


EV = _event_codes()
globals().update(EV)


def event_name(code):
    """An event's name in the log's words: EV_OBD_LINK_LOST is link_lost."""
    for name, c in EV.items():
        if c == code and not name.startswith("EV_SENDER_"):
            return name.split("_", 2)[2].lower()
    return f"0x{code:04x}"


@dataclass
class Record:
    kind: int
    seq: int
    mono_ns: int
    wall_ns: int
    src: str
    flags: int
    boot: int
    body: bytes

    def event(self):
        """(code, text) of an EVENT record."""
        code, n = struct.unpack_from("<HH", self.body)
        return code, self.body[4:4 + n].decode("ascii", "replace")

    def sample(self):
        """(mode, pid, value) of a SAMPLE record."""
        mode, pid, _n, _raw, value = SAMPLE_BODY.unpack_from(self.body)
        return mode, pid, value

    def boot_info(self):
        """(prev_end name, bytes_truncated, records_lost) of a BOOT record."""
        prev, _, truncated, lost = BOOT_BODY.unpack_from(self.body)
        return PREV_END.get(prev, f"unknown_{prev}"), truncated, lost


def fields(text):
    """The key=value words of an event's text, as a dict of strings."""
    return dict(w.split("=", 1) for w in text.split() if "=" in w)


def encode(kind, body, seq, mono_ns, wall_ns, src, boot, flags=0):
    """One record's bytes, as storaged writes it: for tests and fixtures."""
    code = {v: k for k, v in SRC.items()}[src]
    h = HDR.pack(MAGIC, kind, len(body), seq, mono_ns, wall_ns, code, flags, 0, boot)
    return h + body + CRC.pack(zlib.crc32(h + body))


def _parse(data):
    """(committed records, offset just past the last COMMIT, offset where reading stopped,
    uncommitted record count) of a segment's bytes from a batch boundary on."""
    out, pending, off, done = [], None, 0, 0
    while off + HDR.size <= len(data):
        magic, kind, n, seq, mono, wall, src, flags, _res, boot = HDR.unpack_from(data, off)
        end = off + HDR.size + n
        if magic != MAGIC or src not in SRC or end + CRC.size > len(data):
            break
        if zlib.crc32(data[off:end]) != CRC.unpack_from(data, end)[0]:
            break
        rec = Record(kind, seq, mono, wall, SRC[src], flags, boot, data[off + HDR.size:end])
        off = end + CRC.size
        if kind == BEGIN:
            pending = []
        elif kind == COMMIT:
            out += pending or []
            pending = None
            done = off
        elif pending is not None:
            pending.append(rec)
        else:
            pending = [rec]   # outside a batch: not committed until a COMMIT says so
    return out, done, off, len(pending or [])


def read_segment(path):
    """(committed records, torn bytes, uncommitted records) of one segment."""
    with open(path, "rb") as f:
        data = f.read()
    out, _done, off, uncommitted = _parse(data)
    return out, len(data) - off, uncommitted


class Follower:
    """Reads a log directory as storaged writes it: each poll() returns the records
    committed since the last poll, oldest first, CRC-checked as read_dir checks them.

    It remembers, per segment, the offset just past the last COMMIT it read, and reads
    on from there, so a batch half-written when it looks is read whole on a later poll,
    never in part. storaged's recovery truncates only after the last COMMIT, so that
    offset stays valid across a power cut and restart.
    """

    def __init__(self, path):
        self.path, self.offsets = path, {}

    def poll(self):
        out = []
        for seg in sorted(glob.glob(os.path.join(self.path, "log-*.cwr"))):
            off = self.offsets.get(seg, 0)
            try:
                with open(seg, "rb") as f:
                    f.seek(off)
                    data = f.read()
            except OSError:
                continue
            recs, done, _stop, _uncommitted = _parse(data)
            self.offsets[seg] = off + done
            out += recs
        return out


def read_dir(path):
    """Every committed record of every segment in path, oldest first, and a dict of what
    was set aside: torn_bytes and uncommitted records, summed over the segments."""
    records, torn, uncommitted = [], 0, 0
    for seg in sorted(glob.glob(os.path.join(path, "log-*.cwr"))):
        recs, t, u = read_segment(seg)
        records += recs
        torn += t
        uncommitted += u
    return records, {"torn_bytes": torn, "uncommitted": uncommitted}


def ev(code, text):
    """(EVENT, body) of one event, for Writer.batch."""
    t = text.encode()
    return EVENT, struct.pack("<HH", code, len(t)) + t


def sample(pid, value, mode=1):
    """(SAMPLE, body) of one Mode 01 reading, for Writer.batch."""
    return SAMPLE, SAMPLE_BODY.pack(mode, pid, 0, b"", value)


class Writer:
    """Appends batches to one segment as storaged writes them: for tests and fixtures."""

    def __init__(self, path):
        self.path, self.seq, self.txn = path, 0, 0

    def rec(self, kind, body, src="live", boot=1, mono=0, wall=0, flags=0):
        b = encode(kind, body, self.seq, mono, wall, src, boot, flags)
        self.seq += 1
        return b

    def batch(self, items, commit=True, **kw):
        """items are (kind, body), or (kind, body, {field: value}) to give one record its
        own src, mono, wall or flags; kw sets them for the batch. BEGIN, the items, and a
        COMMIT unless commit is False."""
        out = [self.rec(BEGIN, struct.pack("<Q", self.txn), **kw)]
        for kind, body, *own in items:
            out.append(self.rec(kind, body, **{**kw, **(own[0] if own else {})}))
        if commit:
            out.append(self.rec(COMMIT, struct.pack("<QII", self.txn, len(items), 0), **kw))
        self.txn += 1
        with open(self.path, "ab") as f:
            f.write(b"".join(out))
