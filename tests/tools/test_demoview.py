"""demoview: the demo window's banner, lines and recap, from a log written as storaged does."""
# cspell:words demoview getpid SIGUSR
import datetime as dt
import os
import struct
import tempfile
import unittest

import cwlog
import demoview
from cwlog import BOOT, Writer, ev, sample

S = 1_000_000_000
T0 = 1_796_000_000 * S     # a wall time in December 2026


def boot_body(prev_end, truncated=0, lost=0):
    code = {"clean": 0, "recovered": 1, "first": 2}[prev_end]
    return BOOT, struct.pack("<B3sII", code, b"", truncated, lost)


def write_log(d):
    """Boot 1: a first run of 100 samples over 10 s; boot 2: storaged recovered it after
    a cut, 312 bytes torn and 7 samples lost, 60 s after its last record."""
    w = Writer(os.path.join(d, "log-0000000000000000.cwr"))
    w.batch([boot_body("first")], boot=1, src="replay", wall=T0)
    for i in range(10):
        w.batch([sample(0x0C, 800.0 + i)] * 10, boot=1, src="replay",
                wall=T0 + (i + 1) * S)
    w.batch([boot_body("recovered", 312, 7)], boot=2, src="replay", wall=T0 + 70 * S)
    w.batch([sample(0x0C, 900.0)], boot=2, src="replay", wall=T0 + 71 * S)


class Recovery(unittest.TestCase):
    def setUp(self):
        demoview.USE_COLOR = False
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        write_log(self.dir.name)
        self.records = cwlog.read_dir(self.dir.name)[0]

    def test_the_numbers_come_from_the_boot_record_and_the_run_before(self):
        rec = demoview.recovery(self.records, demoview.boots(self.records)[1])
        self.assertEqual(rec["prev_end"], "recovered")
        self.assertEqual(rec["kept"], 101)            # boot 1's BOOT and 100 samples
        self.assertEqual(rec["prev_samples"], 100)
        self.assertEqual((rec["truncated"], rec["lost"]), (312, 7))
        self.assertAlmostEqual(rec["pct"], 100 * 100 / 107)
        self.assertEqual(rec["off_s"], 60.0)

    def test_the_banner_says_kept_cut_and_lost(self):
        rec = demoview.recovery(self.records, demoview.boots(self.records)[1])
        text = "\n".join(demoview.recovery_lines(rec, resume_s=401.0))
        self.assertIn("RECOVERED", text)
        self.assertIn("kept   101 committed records, every one CRC-checked", text)
        self.assertIn("cut    312 bytes", text)
        self.assertIn("lost   7 samples", text)
        self.assertIn("93.46% of the last run's 107 samples are on disk", text)
        self.assertIn("off    1m 00s", text)
        self.assertIn("drive  resumes at 06:41", text)

    def test_a_first_run_is_one_line(self):
        rec = demoview.recovery(self.records, demoview.boots(self.records)[0])
        self.assertEqual(demoview.recovery_lines(rec),
                         ["A fresh log: this is the first run."])

    def test_the_recap_lists_every_session(self):
        text = "\n".join(demoview.recap_lines(self.records))
        self.assertIn("first run", text)
        self.assertIn("after a cut: cut 312 bytes, lost 7 samples", text)
        self.assertIn("101 samples stored", text)
        self.assertIn("labeled replay", text)

    def test_count_boots_reads_dir_slash_log(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as d:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                demoview.main(["--dir", d, "--count-boots"])     # no log yet
            os.makedirs(os.path.join(d, "log"))
            write_log(os.path.join(d, "log"))
            with contextlib.redirect_stdout(out):
                demoview.main(["--dir", d, "--count-boots"])
        self.assertEqual(out.getvalue().split(), ["0", "2"])


STATUS = """\
proc name="supervisor" state="up" pid=400 uptime_s=50 restarts=0 rss_kb=1 cpu_pct=0.1 src="replay"
proc name="obdd" state="up" pid=412 uptime_s=40 restarts=1 rss_kb=2 cpu_pct=1.8 src="replay"
ring name="obd" depth=3 capacity=4096 src="replay"
box state="running" light="green_pulse" dongle="up" time_trusted=1 src="replay"
srcmix live=0 replay=500 synth=0 src="replay"
ok
"""


class Lines(unittest.TestCase):
    def setUp(self):
        demoview.USE_COLOR = False

    def test_status_reply_parses(self):
        s = demoview.parse_status(STATUS)
        self.assertEqual(s["box"]["light"], "green_pulse")
        self.assertEqual(s["proc"][1]["restarts"], "1")
        self.assertEqual(s["srcmix"]["replay"], "500")
        self.assertTrue(s["ok"])

    def test_the_status_line(self):
        line = demoview.status_line(dt.datetime(2026, 12, 14, 12, 3, 4), 46,
                                    {0x0C: 1840.2, 0x0D: 52.0, 0x05: 91.0},
                                    demoview.parse_status(STATUS), 192.0, 900.0,
                                    {"replay"})
        self.assertEqual(line, "12:03:04  drive 03:12/15:00  +46  stored  rpm 1840  "
                               "52 km/h  coolant 91C  MAF -  load -  | running  "
                               "light=green_pulse  dongle=up  restarts=1  src=replay")

    def test_a_silent_socket_is_said(self):
        line = demoview.status_line(dt.datetime(2026, 12, 14), 0, {}, None, 0, 900,
                                    set())
        self.assertIn("status: no answer on ctl.sock", line)
        self.assertIn("+0   stored", line)
        self.assertIn("src=-", line)

    def test_events_in_plain_words(self):
        words, color = demoview.event_line(
            cwlog.EV_SUP_CHILD_EXIT, "name=obdd pid=412 signal=9 up_ms=5 restart_ms=1000")
        self.assertEqual(words, "!! obdd died (signal 9); the supervisor restarts it "
                                "in 1.0 s")
        self.assertEqual(color, "red")
        self.assertIn("10 (Mass air flow)", demoview.event_line(cwlog.EV_OBD_PID_ABSENT,
                                                 "pid=10 after=5")[0])
        self.assertIn("running again", demoview.event_line(
            cwlog.EV_SUP_CHILD_START, "name=obdd pid=419 start=2")[0])
        self.assertIsNone(demoview.event_line(cwlog.EV_SUP_CHILD_START,
                                              "name=obdd pid=9 start=1"))
        self.assertIsNone(demoview.event_line(cwlog.EV_STORE_STATS, "commits=1"))
        self.assertIn("adapter_deaf", demoview.event_line(cwlog.EV_OBD_LINK_LOST,
                                                          "reason=adapter_deaf")[0])

    def test_a_key_without_a_bench_says_so(self):
        with tempfile.TemporaryDirectory() as d:
            msg = demoview.press("s", d, {"silent": False, "maf": False})
        self.assertIn("no obdsim.pid", msg)
        self.assertIsNone(demoview.press("x", "/nonexistent", {}))

    def test_s_and_m_signal_obdsim_and_toggle(self):
        import signal
        got = []
        old1 = signal.signal(signal.SIGUSR1, lambda *a: got.append("usr1"))
        old2 = signal.signal(signal.SIGUSR2, lambda *a: got.append("usr2"))
        self.addCleanup(signal.signal, signal.SIGUSR1, old1)
        self.addCleanup(signal.signal, signal.SIGUSR2, old2)
        state = {"silent": False, "maf": False}
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "obdsim.pid"), "w") as f:
                f.write(str(os.getpid()))
            self.assertIn("goes silent", demoview.press("s", d, state))
            self.assertIn("unplugged", demoview.press("m", d, state))
            self.assertIn("answers again", demoview.press("s", d, state))
        self.assertEqual(got, ["usr1", "usr2", "usr1"])
        self.assertEqual(state, {"silent": False, "maf": True})


class NewRecords(unittest.TestCase):
    def test_a_boot_mid_run_and_an_alert_get_lines(self):
        demoview.USE_COLOR = False
        with tempfile.TemporaryDirectory() as d:
            w = Writer(os.path.join(d, "log-0000000000000000.cwr"))
            w.batch([boot_body("recovered", 0, 0),
                     ev(cwlog.EV_ANA_ALERT, "area=airfuel pid=- score=5.3 bin=r0/l0/c2"),
                     sample(0x0C, 1.0)], boot=3)
            lines = demoview.record_lines(cwlog.read_dir(d)[0])
        self.assertEqual(len(lines), 2)
        self.assertIn("storaged opened the log again (boot 3", lines[0])
        self.assertIn("ALERT: airfuel", lines[1])


if __name__ == "__main__":
    unittest.main()
