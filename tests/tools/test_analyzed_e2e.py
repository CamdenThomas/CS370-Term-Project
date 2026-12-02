"""analyzed end to end: a log in storaged's format in, verdicts out.

The log is written here, record by record with its CRC, as storaged writes it: a synthetic
car (every record labeled synth) idles warm for 25 minutes, then has a vacuum leak. The
checks: --once names the area; records of another label never enter the baseline; the
daemon, started on a log that already holds a verdict, does not send it again, and sends
the next one to the event socket, labeled synth.

Runs where make has built build/bin/analyzed; skips elsewhere.
"""
import os
import random
import re
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zlib

from test_obdd_e2e import BIN

HDR = struct.Struct("<IHHQQQBBHI")  # include/store/record.h  # cspell:disable-line
REC_MAGIC, REC_SAMPLE, REC_BEGIN, REC_COMMIT, REC_EVENT = 0x31525743, 1, 2, 3, 6
SYNTH, REPLAY = 3, 2
EV_SUPPORTED, EV_ALERT = 0x020E, 0x0401
WALL0 = 1_764_700_000 * 10**9


class LogWriter:
    """Appends committed batches to one segment, as storaged does."""

    def __init__(self, path):
        self.path, self.seq, self.txn = path, 0, 0

    def _rec(self, kind, body, src, boot, mono):
        h = HDR.pack(REC_MAGIC, kind, len(body), self.seq, mono, WALL0 + mono, src, 0, 0, boot)
        self.seq += 1
        return h + body + struct.pack("<I", zlib.crc32(h + body))

    def batch(self, items, boot=1):
        """items: (kind, body, src, mono_ns). One BEGIN, the items, one COMMIT."""
        mono = items[0][3]
        out = [self._rec(REC_BEGIN, struct.pack("<Q", self.txn), SYNTH, boot, mono)]
        out += [self._rec(k, b, s, boot, m) for k, b, s, m in items]
        out.append(self._rec(REC_COMMIT, struct.pack("<QII", self.txn, len(items), 0),
                             SYNTH, boot, items[-1][3]))
        self.txn += 1
        with open(self.path, "ab") as f:
            f.write(b"".join(out))


def sample(pid, value, src, mono):
    return (REC_SAMPLE, struct.pack("<BBB5sf", 1, pid, 0, b"", value), src, mono)


def event(code, text, mono):
    t = text.encode()
    return (REC_EVENT, struct.pack("<HH", code, len(t)) + t, SYNTH, mono)


class Car:
    """A warm idle, every PID twice a second, the same model as tests/test_detect.c."""

    def __init__(self):
        self.rng, self.t = random.Random(2026), 0.0

    def drive(self, w, seconds, vacuum=False, replay_noise=False):
        g, items = self.rng.gauss, []
        for _ in range(int(seconds * 2)):
            m = int(self.t * 1e9)
            vals = {0x0C: 750 + g(0, 20), 0x04: 20 + g(0, 1.5), 0x05: 90 + g(0, 0.4),
                    0x0F: 35 + g(0, 0.6), 0x46: 15.0, 0x0D: 0.0, 0x06: g(0, 1.5),
                    0x07: -3 + g(0, 0.4), 0x0B: 30 + g(0, 1), 0x10: 2.5 + g(0, 0.2),
                    0x15: 0.5 + g(0, 0.15), 0x24: 1 + g(0, 0.01)}
            if vacuum:
                vals[0x06] += 6
                vals[0x07] += 10
                vals[0x0B] += 5
            items += [sample(p, v, SYNTH, m + i) for i, (p, v) in enumerate(vals.items())]
            if replay_noise:   # another label's wild trims: must never be learned or judged
                items.append(sample(0x07, 30.0, REPLAY, m + 50))
            if len(items) >= 60:
                w.batch(items)
                items = []
            self.t += 0.5
        if items:
            w.batch(items)


@unittest.skipUnless(sys.platform.startswith("linux"), "built and run on Linux")
@unittest.skipUnless(os.path.exists(os.path.join(BIN, "analyzed")),
                     f"{BIN}/analyzed not built: run make first")
class AnalyzedE2E(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.logdir = os.path.join(self.dir.name, "log")
        os.mkdir(self.logdir)
        self.w = LogWriter(os.path.join(self.logdir, "log-0000000000000000.cwr"))
        self.car = Car()
        self.w.batch([event(EV_SUPPORTED, "n=12 pids=04,05,06,07,0B,0C,0D,0F,10,15,24,46", 0)])

    def tearDown(self):
        self.dir.cleanup()

    def once(self, src):
        r = subprocess.run([os.path.join(BIN, "analyzed"), "--dir", self.logdir, "--src", src,
                            "--once"], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def test_once_names_the_vacuum_leak_and_keeps_labels_apart(self):
        self.car.drive(self.w, 25 * 60, replay_noise=True)
        self.car.drive(self.w, 60, vacuum=True, replay_noise=True)
        self.car.drive(self.w, 120, replay_noise=True)
        out = self.once("synth")
        alerts = re.findall(r"verdict kind=alert area=(\w+)", out)
        self.assertEqual(alerts, ["airfuel"], f"one alert, air/fuel:\n{out[-3000:]}")
        self.assertIn("verdict kind=clear area=airfuel", out, "cleared after the leak")
        self.assertIn("cool=05,0F,46,04,0D airfuel=06,07,0B,10,0C,15,24", out)
        done = re.search(r"done records=(\d+) .* ignored_other_src=(\d+) snapshots=(\d+)", out)
        self.assertIsNotNone(done, out[-2000:])
        self.assertEqual(int(done.group(2)), (25 * 60 + 60 + 120) * 2,
                         "every replay-labeled sample was set aside, none learned")

        out = self.once("replay")
        self.assertIn("snapshots=0", out, "the replay stream alone is no drive: no snapshot")
        self.assertNotIn("kind=alert", out)

    def test_the_daemon_sends_new_verdicts_once_and_old_ones_never(self):
        self.car.drive(self.w, 25 * 60)
        self.car.drive(self.w, 60, vacuum=True)
        self.car.drive(self.w, 120)          # a verdict already in the log's past

        path = os.path.join(self.dir.name, "ev.sock")
        rx = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        rx.bind(path)
        rx.listen(4)
        rx.settimeout(10)
        out_path = os.path.join(self.dir.name, "analyzed.out")
        with open(out_path, "w") as out:
            p = subprocess.Popen([os.path.join(BIN, "analyzed"), "--dir", self.logdir,
                                  "--src", "synth", "--events", path],
                                 stdout=out, stderr=subprocess.STDOUT)
        try:
            for _ in range(200):
                with open(out_path) as f:
                    if "caught_up" in f.read():
                        break
                time.sleep(0.05)
            self.car.drive(self.w, 60, vacuum=True)     # a new leak, after start
            self.car.drive(self.w, 60)
            conn, _ = rx.accept()    # the sender connects when it first has an event
            self.addCleanup(conn.close)
            conn.settimeout(0.5)
            packets, end = [], time.monotonic() + 15
            while time.monotonic() < end:
                try:
                    packets.append(conn.recv(256))
                except socket.timeout:
                    if any(struct.unpack_from("<H", pk)[0] == EV_ALERT for pk in packets):
                        break
            alerts = [pk for pk in packets if struct.unpack_from("<H", pk)[0] == EV_ALERT]
            self.assertEqual(len(alerts), 1, f"only the new leak is sent: {packets}")
            self.assertEqual(alerts[0][2], SYNTH, "the verdict carries the data's label")
            self.assertIn(b"area=airfuel", alerts[0][3:])
        finally:
            p.terminate()
            rc = p.wait(timeout=10)
            rx.close()
        self.assertEqual(rc, 0, "SIGTERM stops analyzed cleanly")
        with open(out_path) as f:
            log = f.read()
        self.assertIn("verdict kind=alert area=airfuel", log,
                      "the old verdict was logged while catching up, not sent")


if __name__ == "__main__":
    unittest.main()
