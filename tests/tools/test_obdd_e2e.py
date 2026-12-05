"""obdd end to end at a desk: tools/obdsim.py -> obdd -> ring -> storaged -> the log.

The C daemons as processes, against the fake OBD2 port, with no car. Every sample obdd
pushes must be in the log, labeled synth; the session, supported and static_pids events
must be there too, and a second ECU must be reported once (Camden, 2026-11-08).

Runs where make has built build/bin/obdd and build/bin/storaged (make test builds them
first); skips elsewhere, saying why. It uses the real ring name, so it must not run on a
box whose obdd is live.
"""
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest

import cwlog
import obdsim

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# make sets CARWATCH_BIN (build/asan/bin under make asan); run by hand, build/bin.
BIN = os.environ.get("CARWATCH_BIN") or os.path.join(ROOT, "build", "bin")
BIN = BIN if os.path.isabs(BIN) else os.path.join(ROOT, BIN)
RING = "/dev/shm/carwatch-obd"           # RING_NAME_OBD (include/ipc/ring.h)


EV_SESSION, EV_STATIC = cwlog.EV_OBD_SESSION, cwlog.EV_OBD_STATIC_PIDS
EV_MULTI, EV_SUPPORTED = cwlog.EV_OBD_MULTI_ECU, cwlog.EV_OBD_SUPPORTED
RUN_SECONDS = 8


def read_log(logdir):
    """Every record of a log storaged has closed (tools/cwlog.py). There, a torn or an
    uncommitted tail is a bug, so either fails the test."""
    recs, aside = cwlog.read_dir(logdir)
    if aside != {"torn_bytes": 0, "uncommitted": 0}:
        raise AssertionError(f"{logdir} after a clean stop: {aside}")
    return recs


@unittest.skipUnless(sys.platform.startswith("linux"), "the ring is POSIX shm on Linux")
@unittest.skipUnless(os.path.exists(os.path.join(BIN, "obdd")) and
                     os.path.exists(os.path.join(BIN, "storaged")),
                     f"{BIN}/obdd and storaged not built: run make first")
class ObddAgainstSim(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        d = self.dir.name
        self.link = os.path.join(d, "obd")
        self.sock = os.path.join(d, "ev.sock")
        self.logdir = os.path.join(d, "log")
        self.sim = obdsim.PtyServer(link=self.link, latency=0.04,
                                    two_ecu={0x05}).__enter__()
        self.children, self.files = [], []

    def tearDown(self):
        for p in self.children:
            if p.poll() is None:
                p.kill()
                p.wait()
        for f in self.files:
            f.close()
        self.sim.__exit__(None, None, None)
        if os.path.exists(RING):
            os.unlink(RING)
        self.dir.cleanup()

    def start(self, name, *args):
        out = open(os.path.join(self.dir.name, name + ".out"), "w")  # noqa: SIM115
        self.files.append(out)
        p = subprocess.Popen([os.path.join(BIN, name), *args], stdout=out,
                             stderr=subprocess.STDOUT)
        self.children.append(p)
        return p

    def stop(self, p):
        p.send_signal(signal.SIGTERM)
        return p.wait(timeout=20)

    def output(self, name):
        with open(os.path.join(self.dir.name, name + ".out")) as f:
            return f.read()

    def test_every_pushed_sample_and_the_startup_events_reach_the_log(self):
        obdd = self.start("obdd", "--port", self.link, "--create-ring",
                          "--events", self.sock)
        for _ in range(100):                      # obdd makes the ring (bench mode)
            if os.path.exists(RING):
                break
            time.sleep(0.05)
        self.assertTrue(os.path.exists(RING), "obdd created the ring")
        # storaged starts after obdd, so obdd's first events wait in its queue.
        storaged = self.start("storaged", "--dir", self.logdir, "--src", "synth",
                              "--events", self.sock)
        time.sleep(RUN_SECONDS)

        self.assertEqual(self.stop(obdd), 0, "obdd stops cleanly on SIGTERM")
        time.sleep(1.5)                           # one batch: storaged drains the rest
        self.assertEqual(self.stop(storaged), 0, "storaged stops cleanly")

        m = re.search(r"stop samples=(\d+) ring_full=(\d+) events_sent=(\d+) "
                      r"events_dropped=(\d+)", self.output("obdd"))
        self.assertIsNotNone(m, "obdd logged its stop line")
        pushed, ring_full, _sent, dropped = map(int, m.groups())
        self.assertEqual((ring_full, dropped), (0, 0), "nothing refused, nothing dropped")

        # The timing line for EVALUATION 2: every request counted, the adapter's reply
        # time as p50 <= p99 <= max, at the stop as at each heartbeat; time inside requests
        # within the interval.
        stats = re.findall(r"obd_stats (requests=(\d+) ok=(\d+) nodata=(\d+) bad=(\d+) "
                           r"other=(\d+) resynced=(\d+) rate_per_s=[\d.]+ interval_s=(\d+) "
                           r"busy_s=(\d+) reply_ms_p50=(\d+) reply_ms_p99=(\d+) "
                           r"reply_ms_max=(\d+))", self.output("obdd"))
        self.assertTrue(stats, "obdd logged an obd_stats line")
        total = [sum(int(s[i]) for s in stats) for i in range(1, 6)]
        self.assertGreaterEqual(total[1], pushed, "every pushed sample was a counted answer")
        self.assertEqual(total[0], sum(total[1:5]),
                         "every request is an answer, a NO DATA, a bad reply or other")
        last = stats[-1]
        self.assertLessEqual(int(last[8]), int(last[7]), "busy within the interval")
        p50, p99, mx = int(last[9]), int(last[10]), int(last[11])
        self.assertTrue(0 <= p50 <= p99 <= mx < 1000, f"reply times in order: {last}")

        recs = read_log(self.logdir)
        samples = [r for r in recs if r.kind == cwlog.SAMPLE]
        events = {}
        for r in recs:
            if r.kind == cwlog.EVENT:
                code, text = r.event()
                events.setdefault(code, []).append((r.src, text))

        self.assertIn(("synth", last[0]), events.get(cwlog.EV_OBD_STATS, []),
                      "the stop's obd_stats is in the log too, not only in the journal")

        rate = pushed / RUN_SECONDS
        print(f"\n  obdd pushed {pushed} samples in {RUN_SECONDS} s ({rate:.1f}/s), "
              f"log holds {len(samples)}", file=sys.stderr)
        self.assertEqual(len(samples), pushed, "every pushed sample is in the log once")
        self.assertGreater(rate, 10.0, "obdsim answers about 20 a second")
        self.assertTrue(all(r.src == "synth" for r in samples),
                        "obdsim's banner says SIM: every sample is synth")

        coolant = [value for _, pid, value in (r.sample() for r in samples) if pid == 0x05]
        self.assertTrue(coolant, "coolant was polled")
        self.assertTrue(all(-40.0 <= c <= 215.0 for c in coolant), "coolant decoded")

        for code, what in ((EV_SESSION, "session"), (EV_SUPPORTED, "supported"),
                           (EV_STATIC, "static_pids"), (EV_MULTI, "multi_ecu")):
            self.assertIn(code, events, f"a {what} event is in the log")
        self.assertTrue(all(src == "synth" for evs in events.values() for src, _ in evs),
                        "events keep obdd's label")
        session = events[EV_SESSION][0][1]
        self.assertIn("vin_hash=bb984ebda934", session, "the same hash as obdlib.py")
        self.assertIn("carwatch SIM", session)
        self.assertEqual(events[EV_STATIC][0][1], "none", "obdsim has no static PIDs")
        self.assertIn("n=17", events[EV_SUPPORTED][0][1])
        multi = events[EV_MULTI]
        self.assertEqual(len(multi), 1, "a second ECU is reported once per connection")
        self.assertIn("pid=05 n_ecu=2", multi[0][1])


FORESTER = os.path.join(ROOT, "captures", "forester", "20261028T220659.957", "drive.jsonl")


@unittest.skipUnless(sys.platform.startswith("linux"), "the ring is POSIX shm on Linux")
@unittest.skipUnless(os.path.exists(os.path.join(BIN, "obdd")) and
                     os.path.exists(os.path.join(BIN, "storaged")),
                     f"{BIN}/obdd and storaged not built: run make first")
class ObddAgainstReplayingSim(ObddAgainstSim):
    """The demo bench: obdsim serving the Forester's recorded drive. Every sample is
    labeled replay, from the banner, and the car's own PID list comes through."""

    def setUp(self):
        super().setUp()
        self.sim.__exit__(None, None, None)
        self.sim = obdsim.PtyServer(link=self.link, latency=0.04,
                                    capture=obdsim.Capture(FORESTER)).__enter__()

    def test_every_pushed_sample_and_the_startup_events_reach_the_log(self):
        self.skipTest("the synth run is the parent class's; this class runs only the next")

    def test_a_recorded_drive_is_labeled_replay(self):
        obdd = self.start("obdd", "--port", self.link, "--create-ring",
                          "--events", self.sock)
        for _ in range(100):
            if os.path.exists(RING):
                break
            time.sleep(0.05)
        storaged = self.start("storaged", "--dir", self.logdir, "--src", "replay",
                              "--events", self.sock)
        time.sleep(5)
        self.assertEqual(self.stop(obdd), 0)
        time.sleep(1.5)
        self.assertEqual(self.stop(storaged), 0)
        recs = read_log(self.logdir)
        samples = [r.src for r in recs if r.kind == cwlog.SAMPLE]
        self.assertGreater(len(samples), 20, self.output("obdd")[-2000:])
        self.assertEqual(set(samples), {"replay"}, "every sample of a recorded drive is replay")
        supported = [text for code, text in (r.event() for r in recs if r.kind == cwlog.EVENT)
                     if code == EV_SUPPORTED]
        self.assertTrue(supported and "n=43" in supported[0], supported)


if __name__ == "__main__":
    unittest.main()
