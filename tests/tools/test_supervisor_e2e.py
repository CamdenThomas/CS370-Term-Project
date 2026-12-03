"""Mechanism E end to end: the supervisor over storaged, obdd and statusd, against obdsim.

kill -9 each child: it must come back as a new process, the supervisor must hold no more
descriptors than before, no child may hold any of the supervisor's, and the log must say
which child died and of what. A child that keeps dying must be put in FAILED after five
exits, not restarted in a loop. SIGTERM stops everything with exit 0 and no orphan.
`status` on the control socket reports every process, the ring and the box, each record
labeled.

Runs where make has built the daemons (make test builds them first); skips elsewhere. It
uses the real ring name, so it must not run on a box whose supervisor is live.
"""
import os
import re
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest

import obdsim
from test_obdd_e2e import BIN, RING, REC_EVENT, REC_SAMPLE, records

EV_CHILD_START, EV_CHILD_EXIT, EV_CHILD_FAILED, EV_STATS = 0x0102, 0x0103, 0x0104, 0x0105
START = re.compile(r"event code=0x0102 src=\w+ name=(\w+) pid=(\d+) start=(\d+)")


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # A zombie still answers kill(0); its state letter says it is gone.
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        return False


def execed(pid, name):
    """pid has become the named program: /proc/<pid>/exe is the supervisor's own binary
    between fork and exec, while the child still holds what close_range is about to close."""
    try:
        return os.readlink(f"/proc/{pid}/exe").endswith("/" + name)
    except (FileNotFoundError, PermissionError):
        return False


def fds(pid):
    """Every descriptor of pid, as what it points at (pipe:[n], socket:[n], a path)."""
    out = {}
    for fd in os.listdir(f"/proc/{pid}/fd"):
        try:
            out[int(fd)] = os.readlink(f"/proc/{pid}/fd/{fd}")
        except FileNotFoundError:
            pass
    return out


@unittest.skipUnless(sys.platform.startswith("linux"), "the ring is POSIX shm on Linux")
@unittest.skipUnless(all(os.path.exists(os.path.join(BIN, n))
                         for n in ("supervisor", "storaged", "obdd", "statusd")),
                     f"{BIN}: daemons not built: run make first")
class SupervisorE2E(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        d = self.dir.name
        self.link = os.path.join(d, "obd")
        self.sock = os.path.join(d, "ev.sock")
        self.ctl = os.path.join(d, "ctl.sock")
        self.logdir = os.path.join(d, "log")
        self.out_path = os.path.join(d, "supervisor.out")
        self.sim = obdsim.PtyServer(link=self.link, latency=0.04).__enter__()
        self.sup = None

    def tearDown(self):
        if self.sup is not None and self.sup.poll() is None:
            self.sup.kill()
            self.sup.wait()
        self.sim.__exit__(None, None, None)
        if os.path.exists(RING):
            os.unlink(RING)
        self.dir.cleanup()

    def start(self, bin_dir, *extra):
        self.out = open(self.out_path, "w")  # noqa: SIM115
        self.addCleanup(self.out.close)
        self.sup = subprocess.Popen(
            [os.path.join(BIN, "supervisor"), "--bin", bin_dir, "--log-dir", self.logdir,
             "--events", self.sock, "--port", self.link, "--src", "synth",
             "--http-port", "0", "--ctl", self.ctl, *extra],
            stdout=self.out, stderr=subprocess.STDOUT)

    def output(self):
        with open(self.out_path) as f:
            return f.read()

    def starts(self, name):
        return [int(m.group(2)) for m in START.finditer(self.output()) if m.group(1) == name]

    def wait_for(self, pred, what, timeout=10.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if pred():
                return
            time.sleep(0.05)
        self.fail(f"timed out waiting for {what}\n--- supervisor output ---\n{self.output()}")

    def ask(self, line):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
            c.settimeout(5)
            c.connect(self.ctl)
            c.sendall(line.encode() + b"\n")
            reply = b""
            while chunk := c.recv(4096):
                reply += chunk
        return reply.decode("ascii")

    def stop(self):
        self.sup.send_signal(signal.SIGTERM)
        return self.sup.wait(timeout=30)

    def log(self):
        recs = []
        for name in sorted(os.listdir(self.logdir)):
            if name.endswith(".cwr"):
                recs += list(records(os.path.join(self.logdir, name)))
        events = []
        for kind, src, body in recs:
            if kind == REC_EVENT:
                code, n = struct.unpack_from("<HH", body)
                events.append((code, src, body[4:4 + n].decode("ascii")))
        return sum(1 for kind, _, _ in recs if kind == REC_SAMPLE), events

    def test_kill_9_of_each_child_is_survived_without_leaking_a_descriptor(self):
        names = ("obdd", "storaged", "statusd")
        self.start(BIN, "--without", "analyzed", "--backoff-ms", "200", "--heartbeat-s", "1")
        self.wait_for(lambda: all(self.starts(n) for n in names), "every child started")
        time.sleep(2.0)                              # samples flowing, sockets connected
        baseline = fds(self.sup.pid)
        own = {v for v in baseline.values() if v.startswith(("pipe:", "socket:"))}

        for name in names:
            old = self.starts(name)[-1]
            os.kill(old, signal.SIGKILL)
            self.wait_for(lambda n=name, o=old: self.starts(n)[-1] != o,
                          f"{name} restarted after kill -9")
            new = self.starts(name)[-1]
            self.assertTrue(alive(new), f"{name} is running again")
            # The start line is written at fork; the descriptors are judged after exec.
            self.wait_for(lambda n=name, p=new: execed(p, n), f"{name} reached exec")
            leaked = own & set(fds(new).values())
            self.assertFalse(leaked, f"{name} holds the supervisor's descriptors {leaked}")
            time.sleep(1.0)
            self.assertLessEqual(len(fds(self.sup.pid)), len(baseline),
                                 f"the supervisor leaked a descriptor restarting {name}")

        time.sleep(2.0)
        children = [self.starts(n)[-1] for n in names]
        self.assertEqual(self.stop(), 0, "SIGTERM stops the supervisor cleanly")
        for pid in children:
            self.assertFalse(alive(pid), "no child outlives the supervisor")
        self.assertFalse(os.path.exists(RING), "the supervisor removes the ring it made")

        samples, events = self.log()
        self.assertGreater(samples, 50, "samples reached the log across the kills")
        exits = [text for code, _, text in events if code == EV_CHILD_EXIT]
        for name in names:
            self.assertTrue(any(f"name={name} " in t and "signal=9" in t for t in exits),
                            f"the log says {name} died of SIGKILL: {exits}")
        stats = [text for code, _, text in events if code == EV_STATS]
        for name in (*names, "supervisor"):
            rss = [int(m.group(1)) for t in stats if f"name={name} " in t
                   for m in [re.search(r"rss_kib=(\d+)", t)] if m]
            self.assertTrue(rss and all(r > 0 for r in rss),
                            f"CPU and RSS of {name} are in the log: {stats}")
        states = [text for code, _, text in events if code == 0x0106]
        self.assertIn("from=booting to=running", states, "samples made the box running")
        self.assertTrue(any(t.endswith("to=degraded") for t in states),
                        f"a killed child made the box degraded: {states}")
        self.assertTrue(any(t == "from=degraded to=running" for t in states),
                        "and its restart made it running again")
        self.assertIn("light_off reason=no_pins", self.output(), "no pins, no light, no fuss")
        sup_events = [src for code, src, _ in events if code >> 8 == 0x01]
        self.assertTrue(sup_events, "the supervisor's own events reached the log")
        self.assertTrue(all(src == 3 for src in sup_events),
                        "the supervisor's events carry its label, synth here")

    def test_a_child_that_keeps_dying_is_failed_not_looped(self):
        fake = os.path.join(self.dir.name, "bin")
        os.mkdir(fake)
        for name in ("storaged", "obdd", "statusd"):
            os.symlink(os.path.join(BIN, name), os.path.join(fake, name))
        with open(os.path.join(fake, "analyzed"), "w") as f:
            f.write("#!/bin/sh\nexit 3\n")
        os.chmod(os.path.join(fake, "analyzed"), 0o755)

        self.start(fake, "--backoff-ms", "50")
        self.wait_for(lambda: "code=0x0104" in self.output(), "analyzed declared failed")
        time.sleep(1.5)
        self.assertEqual(len(self.starts("analyzed")), 5,
                         "five starts, then no more until the five-minute retry")
        self.assertIn("name=analyzed exits=5", self.output())
        self.assertEqual(len(self.starts("obdd")), 1, "the others were never disturbed")
        self.assertEqual(self.stop(), 0)

    def test_status_on_the_control_socket_reports_every_process_and_the_box(self):
        self.start(BIN, "--without", "analyzed")
        self.wait_for(lambda: os.path.exists(self.ctl), "the control socket")
        self.wait_for(lambda: 'dongle="up"' in self.ask("status"), "samples flowing")
        reply = self.ask("status")
        lines = reply.splitlines()
        self.assertEqual(lines[-1], "ok", reply)
        states = dict(re.findall(r'^proc name="(\w+)" state="(\w+)"', reply, re.M))
        self.assertEqual(states, {"supervisor": "up", "storaged": "up", "obdd": "up",
                                 "analyzed": "off", "statusd": "up"}, reply)
        self.assertRegex(reply, r'proc name="analyzed" state="off" pid=null uptime_s=null')
        self.assertRegex(reply, r'ring name="obd" depth=\d+ capacity=\d+')
        self.assertRegex(reply, r'box state="running" light="none" dongle="up" '
                                r'time_trusted=0')
        self.assertRegex(reply, r"srcmix live=0 replay=0 synth=[1-9]\d*")
        self.assertTrue(all(ln.endswith('src="synth"') for ln in lines[:-1]),
                        "every record carries the label")
        self.assertTrue(self.ask("verdicts").startswith("err unavailable verdicts"))
        self.assertTrue(self.ask("bogus").startswith("err unknown_verb"))
        self.assertEqual(self.stop(), 0)
        self.assertFalse(os.path.exists(self.ctl), "the socket file goes with the supervisor")


if __name__ == "__main__":
    unittest.main()
