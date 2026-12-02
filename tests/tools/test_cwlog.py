"""cwlog: committed records in, torn and uncommitted tails set aside and counted."""
import os
import struct
import tempfile
import unittest

import cwlog
from cwlog import BEGIN, BOOT, COMMIT, EVENT, SAMPLE, encode


class Writer:
    """Batches into one segment, as storaged writes them."""

    def __init__(self, path):
        self.path, self.seq = path, 0

    def rec(self, kind, body, src="live", boot=1, mono=0, wall=0, flags=0):
        b = encode(kind, body, self.seq, mono, wall, src, boot, flags)
        self.seq += 1
        return b

    def batch(self, items, commit=True, **kw):
        out = [self.rec(BEGIN, struct.pack("<Q", self.seq), **kw)]
        out += [self.rec(k, b, **kw) for k, b in items]
        if commit:
            out.append(self.rec(COMMIT, struct.pack("<QII", 0, len(items), 0), **kw))
        with open(self.path, "ab") as f:
            f.write(b"".join(out))


def ev(code, text):
    return EVENT, struct.pack("<HH", code, len(text)) + text.encode()


def sample(pid, value):
    return SAMPLE, struct.pack("<BBB5sf", 1, pid, 0, b"", value)


class Events(unittest.TestCase):
    def test_codes_come_from_events_h(self):
        self.assertEqual(cwlog.EV_SUP_STATS, 0x0105)
        self.assertEqual(cwlog.EV_ANA_ALERT, 0x0401)
        self.assertEqual(cwlog.event_name(cwlog.EV_OBD_LINK_LOST), "link_lost")
        self.assertEqual(cwlog.event_name(0x7FFF), "0x7fff")


class Read(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.seg = os.path.join(self.dir.name, "log-0000000000000000.cwr")
        self.w = Writer(self.seg)

    def test_decodes_each_kind_and_keeps_labels(self):
        self.w.batch([(BOOT, struct.pack("<B3sII", 1, b"", 120, 3))])
        self.w.batch([sample(0x0C, 812.5), ev(0x0105, "name=obdd pid=7 rss_kib=2140")],
                     src="synth", boot=2, mono=5, wall=1_764_000_000 * 10**9,
                     flags=cwlog.FLAG_WALL_UNTRUSTED)
        recs, aside = cwlog.read_dir(self.dir.name)
        self.assertEqual(aside, {"torn_bytes": 0, "uncommitted": 0})
        self.assertEqual([r.kind for r in recs], [BOOT, SAMPLE, EVENT])
        self.assertEqual(recs[0].boot_info(), ("recovered", 120, 3))
        self.assertEqual(recs[1].sample(), (1, 0x0C, 812.5))
        self.assertEqual((recs[1].src, recs[1].boot, recs[1].flags), ("synth", 2, 1))
        code, text = recs[2].event()
        self.assertEqual((code, cwlog.fields(text)["rss_kib"]), (0x0105, "2140"))

    def test_a_batch_without_its_commit_is_not_read(self):
        self.w.batch([sample(0x0C, 1.0)])
        self.w.batch([sample(0x0C, 2.0), sample(0x0D, 3.0)], commit=False)
        recs, aside = cwlog.read_dir(self.dir.name)
        self.assertEqual([r.sample()[2] for r in recs], [1.0])
        self.assertEqual(aside["uncommitted"], 2)

    def test_a_torn_tail_stops_the_segment_and_is_counted(self):
        self.w.batch([sample(0x0C, 1.0)])
        with open(self.seg, "ab") as f:
            f.write(b"CWR1 torn")
        whole = os.path.getsize(self.seg)
        self.w.batch([sample(0x0C, 9.0)])       # after the tear: never reached
        recs, aside = cwlog.read_dir(self.dir.name)
        self.assertEqual(len(recs), 1)
        self.assertEqual(aside["torn_bytes"], os.path.getsize(self.seg) - whole + 9)

    def test_a_bad_crc_is_a_tear(self):
        self.w.batch([sample(0x0C, 1.0)])
        with open(self.seg, "r+b") as f:
            f.seek(cwlog.HDR.size * 2 + 8 + 4 + 5)   # inside the sample's body
            f.write(b"\xff")
        recs, aside = cwlog.read_dir(self.dir.name)
        self.assertEqual(recs, [])
        self.assertGreater(aside["torn_bytes"], 0)

    def test_segments_are_read_in_order(self):
        self.w.batch([sample(0x0C, 1.0)])
        Writer(os.path.join(self.dir.name, "log-0000000000000003.cwr")).batch(
            [sample(0x0C, 2.0)])
        recs, _ = cwlog.read_dir(self.dir.name)
        self.assertEqual([r.sample()[2] for r in recs], [1.0, 2.0])


if __name__ == "__main__":
    unittest.main()
