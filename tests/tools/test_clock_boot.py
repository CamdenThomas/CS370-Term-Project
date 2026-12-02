"""scripts/clock_boot.sh: the four outcomes of setting the clock from the PiRTC at boot.

hwclock and date are replaced by fakes on PATH, and the clock device by a temporary file,
so this runs anywhere without root or a clock module. The state line is what the
supervisor's status reports as time_trusted (docs/API.md 4.1).
"""
import os
import stat
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "scripts", "clock_boot.sh")


class ClockBoot(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bin = os.path.join(self.tmp.name, "bin")
        os.mkdir(self.bin)
        self.state = os.path.join(self.tmp.name, "state")
        self.dev = os.path.join(self.tmp.name, "rtc0")

    def fake(self, name, body):
        path = os.path.join(self.bin, name)
        with open(path, "w") as f:
            f.write("#!/bin/sh\n" + body + "\n")
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)

    def run_script(self):
        env = dict(os.environ, PATH=self.bin + os.pathsep + os.environ["PATH"],
                   RTC_DEV=self.dev)
        r = subprocess.run(["bash", SCRIPT, self.state], env=env, capture_output=True,
                           text=True, timeout=10)
        self.assertEqual(r.returncode, 0, "it never stops the boot: " + r.stderr)
        with open(self.state) as f:
            line = f.read().strip()
        self.assertEqual(r.stdout.strip(), line, "the journal gets the same line")
        return line

    def test_no_module(self):
        self.assertEqual(self.run_script(), "trusted=0 reason=no_rtc")

    def test_module_unreadable(self):
        open(self.dev, "w").close()
        self.fake("hwclock", "echo 'hwclock: ioctl failed' >&2; exit 1")
        self.assertEqual(self.run_script(), "trusted=0 reason=rtc_unreadable")

    def test_module_never_set(self):
        open(self.dev, "w").close()
        self.fake("hwclock", "exit 0")
        self.fake("date", 'case "$*" in *%Y-*) echo 2000-01-01T00:00:00Z;; *) echo 2000;; esac')
        self.assertEqual(self.run_script(), "trusted=0 reason=rtc_not_set")

    def test_module_good(self):
        open(self.dev, "w").close()
        self.fake("hwclock", "exit 0")
        self.fake("date", 'case "$*" in *%Y-*) echo 2026-12-04T08:12:03Z;; *) echo 2026;; esac')
        self.assertEqual(self.run_script(), "trusted=1 source=rtc time=2026-12-04T08:12:03Z")


if __name__ == "__main__":
    unittest.main()
