"""cwlog: committed records in, torn and uncommitted tails set aside and counted."""
import os
import struct
import tempfile
import unittest

import cwlog
from cwlog import BOOT, EVENT, SAMPLE, Writer, ev, sample


class Events(unittest.TestCase):
    def test_codes_come_from_events_h(self):
        self.assertEqual(cwlog.EV_SUP_STATS, 0x0105)
        self.assertEqual(cwlog.EV_ANA_ALERT, 0x0401)
        self.assertEqual(cwlog.event_name(cwlog.EV_OBD_LINK_LOST), "link_lost")
        self.assertEqual(cwlog.event_name(0x7FFF), "0x7fff")

    def test_one_record_can_carry_its_own_label(self):
        with tempfile.TemporaryDirectory() as d:
            Writer(os.path.join(d, "log-0000000000000000.cwr")).batch(
                [sample(0x0C, 1.0), sample(0x0C, 2.0) + ({"src": "replay", "mono": 7},)],
                src="synth")
            recs, _ = cwlog.read_dir(d)
        self.assertEqual([(r.src, r.mono_ns) for r in recs], [("synth", 0), ("replay", 7)])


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


class Follow(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.seg = os.path.join(self.dir.name, "log-0000000000000000.cwr")
        self.w = Writer(self.seg)
        self.f = cwlog.Follower(self.dir.name)

    def values(self):
        return [r.sample()[2] for r in self.f.poll() if r.kind == SAMPLE]

    def test_each_poll_returns_only_what_was_committed_since(self):
        self.assertEqual(self.values(), [])
        self.w.batch([sample(0x0C, 1.0), sample(0x0C, 2.0)])
        self.assertEqual(self.values(), [1.0, 2.0])
        self.assertEqual(self.values(), [])
        self.w.batch([sample(0x0C, 3.0)])
        self.assertEqual(self.values(), [3.0])

    def test_a_half_written_batch_is_read_whole_later(self):
        self.w.batch([sample(0x0C, 1.0)])
        self.w.batch([sample(0x0C, 2.0)], commit=False)
        self.assertEqual(self.values(), [1.0])
        with open(self.seg, "ab") as f:      # its COMMIT lands
            f.write(self.w.rec(cwlog.COMMIT, struct.pack("<QII", 1, 1, 0)))
        self.assertEqual(self.values(), [2.0])

    def test_after_recovery_cuts_a_torn_tail_it_reads_on(self):
        self.w.batch([sample(0x0C, 1.0)])
        good = os.path.getsize(self.seg)
        with open(self.seg, "ab") as f:
            f.write(b"CWR1 torn")
        self.assertEqual(self.values(), [1.0])
        os.truncate(self.seg, good)          # what storaged's recovery does
        self.w.batch([sample(0x0C, 5.0)])
        self.assertEqual(self.values(), [5.0])

    def test_a_new_segment_is_followed(self):
        self.w.batch([sample(0x0C, 1.0)])
        Writer(os.path.join(self.dir.name, "log-0000000000000009.cwr")).batch(
            [sample(0x0C, 2.0)])
        self.assertEqual(self.values(), [1.0, 2.0])


if __name__ == "__main__":
    unittest.main()
