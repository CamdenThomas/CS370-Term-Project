"""soakreport: a log in, the soak's figures out, labels kept apart.

The synthetic log is two sessions (a key cycle between them) with the supervisor's hourly
readings, a kill -9'd child, box states and one verdict. The last test runs the real
supervisor, storaged and obdd against obdsim and reports on the log they wrote, so the
reader is checked against storaged itself (Linux, where make has built them).
"""
import contextlib
import io
import os
import signal
import struct
import subprocess
import sys
import tempfile
import time
import unittest

import cwlog
import soakreport
from cwlog import Writer, ev, sample

H = 3600 * 10**9
WALL0 = 1_764_850_000 * 10**9          # 2025-12-04, a time with no meaning but its order


def stats(name, pid, cpu_ms, rss):
    return ev(0x0105, f"name={name} pid={pid} utime_ms={cpu_ms} stime_ms=0 rss_kib={rss}")


def store_stats(samples, p50, p99, mx):
    return ev(0x0503, f"commits=9 bytes=900 samples={samples} fsync_us_p50=1 "
                      f"fsync_us_p99=2 fsync_us_max=3 lag_ms_p50={p50} lag_ms_p99={p99} "
                      f"lag_ms_max={mx} commits_per_s=0.0")


def obd_stats(requests, interval_s, reply_p99):
    return ev(0x020f, f"requests={requests} ok={requests} nodata=0 bad=0 other=0 "
                      f"resynced=0 rate_per_s={requests / interval_s:.1f} "
                      f"interval_s={interval_s} busy_s={interval_s} reply_ms_p50=40 "
                      f"reply_ms_p99={reply_p99} reply_ms_max={reply_p99 + 5}")


class Synthetic(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.log = os.path.join(self.dir.name, "log")
        os.mkdir(self.log)
        w = Writer(os.path.join(self.log, "log-0000000000000000.cwr"))

        def at(boot, h, items, src="live"):
            night = 15 * (boot - 1)       # the second session starts 15 h after the first
            w.batch(items, src=src, boot=boot, mono=int(h * H),
                    wall=WALL0 + int((h + night) * H))

        at(1, 0, [(cwlog.BOOT, struct.pack("<B3sII", 2, b"", 0, 0)),
                  ev(0x0106, "from=booting to=running")])
        for h in range(3):                 # obdd grows 60 KB an hour, storaged is flat
            at(1, h, [sample(0x0C, 800.0), stats("obdd", 10, 36_000 * h, 2000 + 60 * h),
                      stats("storaged", 11, 18_000 * h, 1500)])
        at(1, 2.5, [ev(0x0103, "name=obdd pid=10 signal=9 up_ms=9000000 restart_ms=1000"),
                    ev(0x0102, "name=obdd pid=12 start=2")])
        at(1, 3, [ev(0x0401, "area=airfuel pid=07 score=31.2 bin=r1l2c2 secs=0.0 why=x "
                              "boot=1 wall_s=0")])
        # storaged's and obdd's 5-minute stats: one late interval, one with nothing in it.
        at(1, 1, [store_stats(100, 600, 1000, 1500), obd_stats(7000, 300, 40)])
        at(1, 2, [store_stats(100, 800, 3000, 4000), obd_stats(3300, 300, 81)])
        at(1, 2.5, [store_stats(0, 0, 0, 0), obd_stats(0, 300, 0)])
        # Key off for a night; the next session's clock starts over at zero.
        at(2, 0, [(cwlog.BOOT, struct.pack("<B3sII", 1, b"", 64, 2)),
                  ev(0x0106, "from=booting to=waiting")])
        for h in range(3):
            at(2, h, [stats("obdd", 20, 36_000 * h, 2180 + 60 * h),
                      stats("storaged", 21, 18_000 * h, 1500)])
        at(2, 1, [obd_stats(1500, 300, 50)])
        at(2, 2, [sample(0x0C, 1.0)], src="synth")   # a stray label: never mixed in

    def run_report(self, *extra):
        out = os.path.join(self.dir.name, "out")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(soakreport.main([self.log, "-o", out, *extra]), 0)
        with open(os.path.join(out, "report.txt")) as f:
            return out, f.read()

    def test_mixed_labels_are_called_out_until_one_is_chosen(self):
        _, text = self.run_report()
        self.assertIn("MIXED LABELS live=", text.splitlines()[0])
        _, text = self.run_report("--src", "live")
        self.assertIn("src=live (records of other labels set aside: 1)", text)

    def test_sessions_join_end_to_end_and_recovery_is_reported(self):
        out, text = self.run_report("--src", "live")
        self.assertIn("span: 2025-12-04T12:06:40Z to 2025-12-05T05:06:40Z; 2 sessions, "
                      "5.00 running hours", text)
        self.assertIn("first=1, recovered=1", text)
        self.assertIn("lost at recovery: 2 records, 64 bytes", text)
        with open(os.path.join(out, "sessions.csv")) as f:
            rows = f.read().splitlines()
        self.assertEqual(rows[0].split(",")[:2], ["boot", "prev_end"])
        self.assertEqual(len(rows), 3)

    def test_rss_slope_and_cpu_against_the_targets(self):
        _, text = self.run_report("--src", "live")
        rows = [ln.split() for ln in text.splitlines() if "readings" in ln]
        obdd = " ".join(next(r for r in rows if r[0] == "obdd"))
        # 2000, 2060, 2120 then 2180, 2240, 2300 over running hours 0..5: 60 KB/h.
        self.assertIn("slope +60.0 KB/h met", obdd)
        self.assertIn("cpu mean 1.00 %", obdd, "36 s of CPU an hour")
        stor = " ".join(next(r for r in rows if r[0] == "storaged"))
        self.assertIn("slope +0.0 KB/h met", stor)
        self.assertIn("all        cpu mean 1.50 % met", text)

    def test_supervisor_events_box_hours_and_verdicts(self):
        out, text = self.run_report("--src", "live")
        self.assertRegex(text, r"obdd\s+starts\s+1\s+exits\s+1\s+storms 0\s+\(signal=9 x1\)")
        self.assertIn("box hours: running 3.00, waiting 2.00", text)
        self.assertIn("verdicts: 1 alerts, 0 clears", text)
        self.assertIn("area=airfuel pid=07 score=31.2 src=live", text)
        with open(os.path.join(out, "stats.csv")) as f:
            rows = f.read().splitlines()
        self.assertEqual(len(rows), 1 + 12)
        self.assertTrue(all(r.endswith(",live") for r in rows[1:]), "every row labeled")

    def test_lag_and_request_rate_against_the_targets(self):
        out, text = self.run_report("--src", "live")
        # Two lag intervals (the empty one is skipped): p50s 600 and 800, p99s 1000 and 3000.
        self.assertIn("lag        2 intervals  p50 median 700 ms met  p99 median 2000 ms, "
                      "worst 3000 ms, 1 over 2500 ms MISSED  max 4000 ms", text)
        # Per drive: boot 1 is 10300 requests in 600 s, boot 2 is 1500 in 300 s.
        self.assertIn("requests   2 drives  rate min 5.0/s median 11.1/s MISSED  "
                      "reply p99 worst 81 ms", text)
        with open(os.path.join(out, "timing.csv")) as f:
            rows = f.read().splitlines()
        self.assertEqual(rows[0], "wall_utc,boot,kind,n,p50_ms,p99_ms,max_ms,rate_per_s,"
                                  "interval_s,src")
        self.assertEqual([r.split(",")[2] for r in rows[1:]],
                         ["lag", "requests", "lag", "requests", "requests"])
        self.assertTrue(all(r.endswith(",live") for r in rows[1:]), "every row labeled")

    def test_the_figure_is_drawn_when_matplotlib_is_here(self):
        out, text = self.run_report("--src", "live")
        try:
            import matplotlib  # noqa: F401
        except ImportError:
            self.assertIn("no rss.png", text)
            return
        with open(os.path.join(out, "rss.png"), "rb") as f:
            self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")

    def test_an_empty_log_is_an_error(self):
        empty = os.path.join(self.dir.name, "empty")
        os.mkdir(empty)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(soakreport.main([empty, "-o", os.path.join(self.dir.name, "x")]),
                             1)


@unittest.skipUnless(sys.platform.startswith("linux"), "the ring is POSIX shm on Linux")
class AgainstStoraged(unittest.TestCase):
    def test_a_real_log_reads_whole(self):
        import obdsim
        from test_obdd_e2e import BIN, RING
        if not all(os.path.exists(os.path.join(BIN, n))
                   for n in ("supervisor", "storaged", "obdd", "statusd")):
            self.skipTest(f"{BIN}: daemons not built")
        with tempfile.TemporaryDirectory() as d:
            link, log = os.path.join(d, "obd"), os.path.join(d, "log")
            with obdsim.PtyServer(link=link, latency=0.04), \
                    open(os.path.join(d, "sup.out"), "w") as out:
                p = subprocess.Popen(
                    [os.path.join(BIN, "supervisor"), "--bin", BIN, "--log-dir", log,
                     "--events", os.path.join(d, "ev.sock"), "--port", link,
                     "--src", "synth", "--http-port", "0", "--without", "analyzed",
                     "--heartbeat-s", "1"], stdout=out, stderr=subprocess.STDOUT)
                try:
                    time.sleep(4)
                finally:
                    p.send_signal(signal.SIGTERM)
                    self.assertEqual(p.wait(timeout=30), 0)
                    if os.path.exists(RING):
                        os.unlink(RING)
            records, aside = cwlog.read_dir(log)
            self.assertEqual(aside, {"torn_bytes": 0, "uncommitted": 0},
                             "a cleanly stopped storaged leaves nothing outside a batch")
            self.assertTrue(records and all(r.src == "synth" for r in records))
            a = soakreport.analyze(records, "synth")
            self.assertEqual([s["prev_end"] for s in a["sessions"]], ["first"])
            self.assertGreater(a["sessions"][0]["samples"], 20)
            self.assertTrue({"supervisor", "storaged", "obdd"} <= set(a["processes"]))
            self.assertTrue(all(p["rss_first"] > 0 for p in a["processes"].values()))


if __name__ == "__main__":
    unittest.main()
