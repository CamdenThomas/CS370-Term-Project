"""logcapture: a stretch of storaged's log becomes a capture obdsim serves byte for byte."""
import json
import os
import tempfile
import unittest

import cwlog
import logcapture
import obdsim
from cwlog import SAMPLE, SAMPLE_BODY, Writer, ev

S = 1_000_000_000   # one second in the log's nanoseconds


def raw_sample(pid, data, value=0.0):
    return SAMPLE, SAMPLE_BODY.pack(1, pid, len(data), data, value)


def write_drive(d, alert_at=None, mixed=False):
    """Boot 2: obdd's session events, then rpm (0C) and coolant (05) once a second for
    60 s, rpm counting up so each second's bytes differ."""
    w = Writer(os.path.join(d, "log-0000000000000000.cwr"))
    w.batch([ev(cwlog.EV_OBD_SESSION, 'adapter="ELM327 v1.4b" protocol="AUTO, ISO '
                '15765-4 (CAN 11/500)" voltage=13.8V vin_hash=16d15766b381'),
             ev(cwlog.EV_OBD_SUPPORTED, "n=3 pids=05,0C,13"),
             ev(cwlog.EV_OBD_STATIC_PIDS, "13=03")], boot=2, mono=10 * S, wall=100 * S)
    for i in range(60):
        rpm = (800 + 10 * i) * 4
        items = [raw_sample(0x0C, bytes([rpm >> 8, rpm & 0xFF])),
                 raw_sample(0x05, bytes([130]))]
        if alert_at is not None and i == alert_at:
            items.append(ev(cwlog.EV_ANA_ALERT, "area=cooling pid=- score=9 secs=5.0"))
        src = "synth" if mixed and i == 30 else "live"
        w.batch(items, boot=2, mono=(20 + i) * S, wall=(110 + i) * S, src=src)
    w.batch([raw_sample(0x0C, b"\x00\x00")], boot=3, mono=5 * S)   # another boot


class Cut(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.d = self.dir.name

    def lines(self, from_s, seconds):
        return logcapture.cut(cwlog.read_dir(self.d)[0], 2, from_s, seconds)

    def test_header_carries_the_session_and_the_logs_own_label(self):
        write_drive(self.d)
        head = self.lines(0, 60)[0]
        self.assertEqual(head["src"], "live")
        self.assertEqual(head["adapter"], "ELM327 v1.4b")
        self.assertEqual(head["protocol"], "AUTO, ISO 15765-4 (CAN 11/500)")
        self.assertEqual(head["voltage"], "13.8V")
        self.assertEqual(head["supported"], ["05", "0C", "13"])
        self.assertEqual(head["static"], {"13": {"raw_all": ["03"]}})
        self.assertEqual(head["pids"], ["05", "0C"])

    def test_the_stretch_counts_from_the_first_sample(self):
        write_drive(self.d)
        lines = self.lines(10, 20)
        samples = [x for x in lines if x["type"] == "sample"]
        self.assertEqual(len(samples), 40)          # seconds 10..29, two PIDs each
        self.assertEqual(samples[0]["t_mono"], 30.0)
        self.assertEqual(samples[0]["raw"], "0E 10")   # (800 + 10 * 10) * 4 = 0x0E10
        self.assertEqual(samples[0]["val"], 900.0)
        self.assertEqual(samples[0]["unit"], "rpm")
        self.assertEqual(lines[-1]["samples"], 40)
        self.assertEqual(samples[-1]["t_mono"], 49.0)  # boot 3 left out

    def test_obdsim_serves_the_cut_bytes(self):
        write_drive(self.d)
        out = os.path.join(self.d, "drive.jsonl")
        self.assertEqual(logcapture.main([self.d, "--boot", "2", "--from-min", "0",
                                          "--minutes", "1", "-o", out]), 0)
        cap = obdsim.Capture(out)
        self.assertEqual(cap.src, "live")
        self.assertEqual(cap.raw(0x0C, 0.0), bytes.fromhex("0C80"))    # 800 rpm
        self.assertEqual(cap.raw(0x0C, 5.5), bytes.fromhex("0D48"))    # 850 rpm
        self.assertEqual(cap.raw(0x13, 0.0), b"\x03")
        sim = obdsim.Simulator(capture=cap)
        self.assertIn("REPLAY", sim.banner)
        with open(out) as f:
            self.assertEqual(json.loads(f.readline())["tool"], "logcapture 1")

    def test_a_stretch_overlapping_an_alert_is_refused(self):
        write_drive(self.d, alert_at=40)        # at 60 s, its residual began at 55 s
        with self.assertRaisesRegex(ValueError, "alert"):
            self.lines(30, 30)
        self.assertEqual(len(self.lines(0, 34)), 70)   # ends at 54 s: before it began

    def test_a_boot_with_two_labels_is_refused(self):
        write_drive(self.d, mixed=True)
        with self.assertRaisesRegex(ValueError, "mixes labels"):
            self.lines(0, 60)

    def test_an_empty_stretch_is_refused(self):
        write_drive(self.d)
        with self.assertRaisesRegex(ValueError, "no samples"):
            self.lines(120, 10)


class QuotedFields(unittest.TestCase):
    def test_quoted_values_keep_their_spaces(self):
        self.assertEqual(logcapture._quoted_fields('a="x y" b=2 c="z"'),
                         {"a": "x y", "b": "2", "c": "z"})


if __name__ == "__main__":
    unittest.main()
