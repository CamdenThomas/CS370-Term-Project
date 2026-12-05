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
    "connection up carwatch-ap")
        n=$(cat "$FAKE_DIR/polls"); echo "$n" >> "$FAKE_DIR/ups"
        exit "$FAKE_UP" ;;
esac
"""

UP, DOWN = "100 (connected)", "30 (disconnected)"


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

    def run_script(self, states, polls=40, up_fails=False):
        with open(os.path.join(self.dir, "states"), "w") as f:
            f.write("\n".join(states) + "\n")
        env = dict(os.environ, PATH=self.bin + os.pathsep + os.environ["PATH"],
                   FAKE_DIR=self.dir, FAKE_UP="1" if up_fails else "0", POLLS=str(polls))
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
        self.assertEqual(starts, [12], "once, at the twelfth 5 s poll: 60 s after boot")
        self.assertIn("access point up", r.stdout)

    def test_driving_away_from_home_starts_it_after_half_a_minute(self):
        r, starts = self.run_script([UP] * 10 + [DOWN])
        self.assertEqual(starts, [16], "six polls without Wi-Fi after losing it: 30 s")

    def test_a_failed_start_is_logged_and_retried(self):
        r, starts = self.run_script([DOWN], polls=30, up_fails=True)
        self.assertEqual(starts, [12, 18, 24, 30], "every 30 s after the first minute")
        self.assertIn("could not start carwatch-ap", r.stderr)


if __name__ == "__main__":
    unittest.main()
