"""scripts/rtc_set.sh: set the PiRTC once from the laptop's clock, over SSH (board #260).

ssh is replaced by a fake on PATH that records each call's arguments and standard input
and answers as a Pi would, so this runs anywhere with no Pi. On the Pi, sudo asks the
user made when the card is flashed for a password, and a non-interactive ssh has no
terminal for it: the script must ask on the laptop, then hand the password to sudo on
standard input, never on a command line, which other users can read.
"""
import os
import stat
import subprocess
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "scripts", "rtc_set.sh")

FAKE_SSH = r"""#!/bin/sh
# ssh -o BatchMode=yes HOST COMMAND...: record the command and its standard input.
[ "$1" = -o ] && [ "$2" = BatchMode=yes ] || { echo "no BatchMode" >&2; exit 9; }
shift 3
n=$(ls "$CALLS" | grep -c '\.cmd$')
printf '%s' "$*" > "$CALLS/$n.cmd"
cat > "$CALLS/$n.in"
case "$*" in
    true) exit "$KEY_LOGIN" ;;
    "sudo -n true") exit "$SUDO_FREE" ;;
    *"hwclock --show"*) echo "pi:     2026-12-04T01:49:37Z"
                        echo "module: 2026-12-03 18:49:36-07:00" ;;
esac
exit 0
"""


class RtcSet(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bin = os.path.join(self.tmp.name, "bin")
        self.calls = os.path.join(self.tmp.name, "calls")
        os.mkdir(self.bin)
        os.mkdir(self.calls)
        ssh = os.path.join(self.bin, "ssh")
        with open(ssh, "w") as f:
            f.write(FAKE_SSH)
        os.chmod(ssh, os.stat(ssh).st_mode | stat.S_IXUSR)

    def run_script(self, typed, key_login=0, sudo_free=1):
        env = dict(os.environ, PATH=self.bin + os.pathsep + os.environ["PATH"],
                   CALLS=self.calls, KEY_LOGIN=str(key_login), SUDO_FREE=str(sudo_free))
        return subprocess.run(["bash", SCRIPT, "camden@pi.test"], input=typed, env=env,
                              capture_output=True, text=True, timeout=10)

    def calls_made(self):
        out = []
        for n in range(len([c for c in os.listdir(self.calls) if c.endswith(".cmd")])):
            with open(os.path.join(self.calls, f"{n}.cmd")) as c, \
                 open(os.path.join(self.calls, f"{n}.in")) as i:
                out.append((c.read(), i.read()))
        return out

    def setter(self):
        sets = [(cmd, stdin) for cmd, stdin in self.calls_made() if "--systohc" in cmd]
        self.assertEqual(len(sets), 1, f"one call sets the clock: {self.calls_made()}")
        return sets[0]

    def test_without_key_login_nothing_is_set(self):
        r = self.run_script("swordfish\n", key_login=255)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("ssh-copy-id", r.stderr, "it says how to get key login")
        self.assertFalse(any("hwclock" in cmd for cmd, _ in self.calls_made()),
                         "nothing touches the clock without key login")

    def test_the_sudo_password_goes_on_stdin_never_on_a_command_line(self):
        before = int(time.time())
        r = self.run_script("swordfish\n")
        after = int(time.time())
        self.assertEqual(r.returncode, 0, r.stderr)
        cmd, stdin = self.setter()
        self.assertIn("sudo -S", cmd, "sudo reads the password from standard input")
        self.assertEqual(stdin, "swordfish\n", "and gets it there")
        self.assertFalse(any("swordfish" in c for c, _ in self.calls_made()),
                         "the password is on no command line")
        epoch = int(cmd.split("@", 1)[1].split()[0])
        self.assertTrue(before <= epoch <= after, f"the laptop's time is sent: {cmd}")

    def test_no_password_is_asked_when_sudo_needs_none(self):
        r = self.run_script("", sudo_free=0)
        self.assertEqual(r.returncode, 0, r.stderr)
        _, stdin = self.setter()
        self.assertEqual(stdin, "\n", "an empty line, ignored by sudo with no password")

    def test_both_clocks_are_read_back(self):
        r = self.run_script("swordfish\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("laptop: ", r.stdout)
        self.assertIn("module: 2026-12-03 18:49:36-07:00", r.stdout)


if __name__ == "__main__":
    unittest.main()
