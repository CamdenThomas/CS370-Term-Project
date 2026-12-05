"""scripts/soak_start.sh: start the 48-hour soak from the laptop, over SSH (board soak1).

ssh is replaced by a fake on PATH that records every remote command and answers as a
healthy Pi at the end of a shakedown drive would, unless a test says otherwise. The one
step that cannot be undone is moving the shakedown's log aside: these tests hold that it
happens exactly once, only after every check passed and START was typed, and never when
a check fails or the soak was already started.
"""
# cspell:words raspberrypi vfat rootfs
import glob
import os
import stat
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "scripts", "soak_start.sh")

FAKE_SSH = r"""#!/bin/sh
# ssh -o OPT [-o OPT ...] HOST COMMAND: record the command, answer as the Pi would.
while [ "$1" = -o ]; do shift 2; done
shift
n=$(ls "$FAKE_CALLS" | grep -c '\.cmd$')
printf '%s' "$*" > "$FAKE_CALLS/$n.cmd"
case "$*" in
    true) exit "$FAKE_KEY_LOGIN" ;;
    "test -e /var/lib/carwatch/log-shakedown") exit "$FAKE_ASIDE" ;;
    "sudo -n true") exit 0 ;;
    "cat /run/carwatch-clock.state") echo "$FAKE_CLOCK" ;;
    "date -u +%s") echo $(( $(date -u +%s) + FAKE_OFFSET )) ;;
    "git -C carwatch rev-parse HEAD") echo "$FAKE_HEAD" ;;
    "git -C carwatch status"*) : ;;
    "uname -a") echo "Linux raspberrypi 6.12.47+rpt-rpi-v8 aarch64 GNU/Linux" ;;
    "id -un") echo camden ;;
    "systemctl is-active carwatch") echo active ;;
    "findmnt -n -o FSTYPE,LABEL -T /var/lib/carwatch/log") echo "$FAKE_LOGFS" ;;
    "python3 -") cat > /dev/null; cat "$FAKE_STATUS" ;;
    *journalctl*) cat "$FAKE_JOURNAL" ;;
    "du -sh /var/lib/carwatch/log") echo "1.2M	/var/lib/carwatch/log" ;;
esac
exit 0
"""

HEALTHY = """\
proc name="supervisor" state="up" pid=401 uptime_s=1210 restarts=0 rss_kb=1900 cpu_pct=0.4 src="live"
proc name="storaged" state="up" pid=402 uptime_s=1210 restarts=0 rss_kb=2100 cpu_pct=0.9 src="live"
proc name="obdd" state="up" pid=403 uptime_s=1210 restarts=0 rss_kb=2140 cpu_pct=1.8 src="live"
proc name="analyzed" state="up" pid=404 uptime_s=1210 restarts=0 rss_kb=4300 cpu_pct=2.1 src="live"
proc name="statusd" state="up" pid=405 uptime_s=1210 restarts=0 rss_kb=1500 cpu_pct=0.1 src="live"
ring name="obd" depth=3 capacity=4096 src="live"
box state="running" light="none" dongle="up" time_trusted=1 src="live"
srcmix live=24961 replay=0 synth=0 src="live"
ok
"""

QUIET_JOURNAL = """\
2026-12-04T20:01:02.003Z INFO  supervisor src=live   pid=401 start
2026-12-04T21:01:02.003Z INFO  supervisor src=live   pid=401 heartbeat rss_kib=1900
"""

FREEZE = "467512c0ffee0000000000000000000000000000"
MOVE = "mv /var/lib/carwatch/log /var/lib/carwatch/log-shakedown"


class SoakStart(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bin = os.path.join(self.tmp.name, "bin")
        self.calls = os.path.join(self.tmp.name, "calls")
        self.out = os.path.join(self.tmp.name, "logs")
        for d in (self.bin, self.calls):
            os.mkdir(d)
        ssh = os.path.join(self.bin, "ssh")
        with open(ssh, "w") as f:
            f.write(FAKE_SSH)
        os.chmod(ssh, os.stat(ssh).st_mode | stat.S_IXUSR)
        self.status = self.write("status", HEALTHY)
        self.journal = self.write("journal", QUIET_JOURNAL)

    def write(self, name, text):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w") as f:
            f.write(text)
        return path

    def run_script(self, typed, *args, key_login=0, aside=1,
                   clock="trusted=1 source=rtc time=2026-12-04T20:00:00Z", offset=0,
                   head=FREEZE, logfs="ext4 carwatch-log"):
        env = dict(os.environ, PATH=self.bin + os.pathsep + os.environ["PATH"],
                   FAKE_CALLS=self.calls, FAKE_KEY_LOGIN=str(key_login),
                   FAKE_ASIDE=str(aside), FAKE_CLOCK=clock, FAKE_OFFSET=str(offset),
                   FAKE_HEAD=head, FAKE_LOGFS=logfs, FAKE_STATUS=self.status,
                   FAKE_JOURNAL=self.journal, SOAK_OUT=self.out, WAIT_S="0", SETTLE_S="0",
                   SOAK_FREEZE=FREEZE)
        return subprocess.run(["bash", SCRIPT, *args, "camden@pi.test"], input=typed,
                              env=env, capture_output=True, text=True, timeout=30)

    def commands(self):
        n = len([c for c in os.listdir(self.calls) if c.endswith(".cmd")])
        out = []
        for i in range(n):
            with open(os.path.join(self.calls, f"{i}.cmd")) as f:
                out.append(f.read())
        return out

    def moves(self):
        return [c for c in self.commands() if MOVE in c]

    def assert_stopped_untouched(self, r):
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertEqual(self.moves(), [], "nothing on the Pi is moved")
        self.assertIn("Nothing on the Pi was changed", r.stderr)

    # The way through.

    def test_a_healthy_box_starts_once_and_leaves_a_start_record(self):
        r = self.run_script("123456\n123456\ny\nSTART\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        moves = self.moves()
        self.assertEqual(len(moves), 1, "the log is moved aside exactly once")
        move = moves[0]
        self.assertIn("test ! -e /var/lib/carwatch/log-shakedown", move,
                      "the Pi itself refuses a second move")
        self.assertLess(move.index("systemctl stop carwatch"), move.index(MOVE))
        self.assertLess(move.index(MOVE), move.index("systemctl start carwatch"))
        self.assertIn("install -d -m 0755 -o camden -g camden /var/lib/carwatch/log", move)
        records = glob.glob(os.path.join(self.out, "soak-*", "start.txt"))
        self.assertEqual(len(records), 1, os.listdir(self.out))
        with open(records[0]) as f:
            record = f.read()
        self.assertIn("odometer     123456 mi", record)
        self.assertIn(FREEZE, record)
        self.assertIn("trusted=1 source=rtc", record)
        self.assertIn('srcmix live=24961', record, "the status is kept, raw")
        self.assertIn("SOAK STARTED", r.stdout)

    def test_two_different_odometer_readings_are_asked_again(self):
        r = self.run_script("100\n200\n123456\n123456\ny\nSTART\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        record = glob.glob(os.path.join(self.out, "soak-*", "start.txt"))[0]
        with open(record) as f:
            self.assertIn("odometer     123456 mi", f.read())

    # Every refusal leaves the Pi as it was.

    def test_an_untrusted_clock_stops_before_anything(self):
        r = self.run_script("123456\n123456\ny\nSTART\n",
                            clock="trusted=0 reason=rtc_unreadable")
        self.assert_stopped_untouched(r)
        self.assertIn("rtc_set.sh", r.stderr, "it says how to fix the clock")

    def test_a_clock_far_from_the_laptops_stops(self):
        r = self.run_script("123456\n123456\ny\nSTART\n", offset=3600)
        self.assert_stopped_untouched(r)

    def test_a_soak_already_started_is_never_moved_again(self):
        r = self.run_script("123456\n123456\ny\nSTART\n", aside=0)
        self.assert_stopped_untouched(r)
        self.assertIn("already started", r.stderr)

    def test_no_pi_stops(self):
        r = self.run_script("123456\n123456\ny\nSTART\n", key_login=255)
        self.assert_stopped_untouched(r)

    def test_replayed_samples_are_not_a_soak(self):
        self.write("status", HEALTHY.replace('src="live"', 'src="replay"')
                   .replace("live=24961 replay=0", "live=0 replay=24961"))
        r = self.run_script("123456\n123456\ny\nSTART\n")
        self.assert_stopped_untouched(r)
        self.assertIn("not live", r.stderr)

    def test_a_process_down_stops(self):
        self.write("status", HEALTHY.replace('name="analyzed" state="up"',
                                             'name="analyzed" state="restarting"'))
        r = self.run_script("123456\n123456\ny\nSTART\n")
        self.assert_stopped_untouched(r)
        self.assertIn("analyzed is not up", r.stderr)

    def test_an_error_line_stops_unless_overridden(self):
        self.write("journal", QUIET_JOURNAL +
                   "2026-12-04T20:30:00.000Z ERROR storaged   src=live   pid=402 fsync_failed\n")
        r = self.run_script("123456\n123456\ny\nn\n")
        self.assert_stopped_untouched(r)
        self.assertIn("fsync_failed", r.stdout + r.stderr, "the error line is shown")

    def test_anything_but_START_changes_nothing(self):
        r = self.run_script("123456\n123456\ny\nstart\n")
        self.assert_stopped_untouched(r)

    def test_a_log_in_ram_stops_before_anything(self):
        for fs in ("overlay", "tmpfs", ""):
            r = self.run_script("", logfs=fs)
            self.assert_stopped_untouched(r)
            self.assertIn("would not survive", r.stderr)

    def test_a_log_on_the_sd_card_passes_without_asking(self):
        r = self.run_script("123456\n123456\ny\nSTART\n", logfs="ext4 rootfs")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("Soak with the log on", r.stdout)

    def test_a_log_not_on_ext4_must_be_accepted(self):
        r = self.run_script("n\n", logfs="vfat STICK")
        self.assert_stopped_untouched(r)
        self.assertIn("not ext4", r.stdout)

    def test_a_commit_other_than_the_freeze_must_be_accepted(self):
        r = self.run_script("n\n", head="abcdef1234")
        self.assert_stopped_untouched(r)
        self.assertIn("467512c", r.stdout + r.stderr)

    # The check during the soak.

    def test_check_reads_and_never_changes(self):
        r = self.run_script("", "--check")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.moves(), [])
        self.assertFalse(any("systemctl stop" in c or "sudo" in c for c in self.commands()),
                         self.commands())
        self.assertIn("all checks pass", r.stdout)

    def test_check_reports_a_problem(self):
        self.write("status", HEALTHY.replace('dongle="up"', 'dongle="quiet"'))
        r = self.run_script("", "--check")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("dongle", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
