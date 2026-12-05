"""scripts/wifi_fallback.sh: home Wi-Fi when it is there, else the box's own access point
(board wifiap #147).

nmcli and sleep are replaced by fakes on PATH: the fake nmcli answers wlan0's state from a
script of states, one per poll, and records every access point start; the fake sleep
returns at once, so a minute of polling runs in a moment.
"""
# cspell:words nmcli
import os
import stat
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "scripts", "wifi_fallback.sh")

FAKE_NMCLI = r"""#!/bin/sh
case "$*" in
    *"device show wlan0")
        n=$(cat "$FAKE_DIR/polls"); echo $((n + 1)) > "$FAKE_DIR/polls"
        state=$(sed -n "$((n + 1))p" "$FAKE_DIR/states")
        [ -n "$state" ] || state=$(tail -n 1 "$FAKE_DIR/states")
        echo "$state" ;;
    "-t -g GENERAL.STATE connection show carwatch-ap")
        n=$(cat "$FAKE_DIR/polls")
        if [ -n "$FAKE_AP_DROPS_AT" ] && [ "$n" -eq "$FAKE_AP_DROPS_AT" ]; then echo; else echo activated; fi ;;
    "connection up carwatch-ap")
        n=$(cat "$FAKE_DIR/polls"); echo "$n" >> "$FAKE_DIR/ups"
        exit "$FAKE_UP" ;;
esac
"""

UP, DOWN = "100 (connected)", "30 (disconnected)"
JOINING = "70 (connecting (getting IP configuration))"


class WifiFallback(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name
        self.bin = os.path.join(self.dir, "bin")
        os.mkdir(self.bin)
        for name, body in (("nmcli", FAKE_NMCLI), ("sleep", "#!/bin/sh\nexit 0\n")):
            path = os.path.join(self.bin, name)
            with open(path, "w") as f:
                f.write(body)
            os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
        with open(os.path.join(self.dir, "polls"), "w") as f:
            f.write("0\n")

    def run_script(self, states, polls=40, up_fails=False, ap_drops_at=""):
        with open(os.path.join(self.dir, "states"), "w") as f:
            f.write("\n".join(states) + "\n")
        env = dict(os.environ, PATH=self.bin + os.pathsep + os.environ["PATH"],
                   FAKE_DIR=self.dir, FAKE_UP="1" if up_fails else "0", POLLS=str(polls),
                   FAKE_AP_DROPS_AT=str(ap_drops_at))
        r = subprocess.run(["bash", SCRIPT], env=env, capture_output=True, text=True,
                           timeout=30)
        ups = os.path.join(self.dir, "ups")
        starts = []
        if os.path.exists(ups):
            with open(ups) as f:
                starts = [int(x) for x in f.read().split()]
        return r, starts

    def test_home_wifi_in_range_keeps_the_access_point_down(self):
        r, starts = self.run_script([DOWN] * 6 + [UP])   # joins home 30 s after boot
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(starts, [], "no access point while home Wi-Fi is there")

    def test_no_home_wifi_starts_the_access_point_after_a_minute(self):
        r, starts = self.run_script([DOWN])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(starts, [13], "once, at the poll 60 s after the first: 13th")
        self.assertIn("access point up", r.stdout)

    def test_driving_away_from_home_starts_it_after_half_a_minute(self):
        r, starts = self.run_script([UP] * 10 + [DOWN])
        self.assertEqual(starts, [17], "30 s after the first poll without Wi-Fi")

    def test_a_slow_home_join_is_not_cut_off(self):
        r, starts = self.run_script([DOWN] * 6 + [JOINING] * 12 + [UP])   # DHCP for 60 s
        self.assertEqual(starts, [], "joining home Wi-Fi does not count as no Wi-Fi")

    def test_a_join_that_never_finishes_ends_in_the_access_point(self):
        r, starts = self.run_script([JOINING], polls=60)
        self.assertEqual(starts, [31], "18 polls joining (the 90 s cap), then 60 s down")

    def test_a_failed_start_is_logged_and_retried(self):
        r, starts = self.run_script([DOWN], polls=30, up_fails=True)
        self.assertEqual(starts, [13, 19, 25], "every 30 s after the first minute")
        self.assertIn("could not start carwatch-ap", r.stderr)

    def test_an_access_point_that_drops_is_started_again(self):
        r, starts = self.run_script([DOWN], polls=25, ap_drops_at=20)
        self.assertEqual(starts, [13, 20], "up at the minute, and again when it dropped")
        self.assertIn("is down: starting it again", r.stderr)

if __name__ == "__main__":
    unittest.main()
