"""scripts/wifiap.sh runs to the end on a Pi that has no carwatch-ap connection yet.

nmcli, ip, systemctl, dpkg, sudo, uname and id are fakes on PATH. The fake nmcli answers
`connection show carwatch-ap` as the real one does when the profile is missing (an error,
exit 10) unless FAKE_AP_EXISTS is set. The fake sudo records its command line and runs
nothing, so nothing on this machine changes.
"""
# cspell:words nmcli wifiap wlan dpkg
import os
import stat
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "scripts", "wifiap.sh")

FAKES = {
    "nmcli": r"""#!/bin/sh
case "$*" in
    "-t -g GENERAL.DEVICE device show wlan0") echo wlan0 ;;
    "-g GENERAL.CONNECTION device show wlan0") echo Home ;;
    "-t -g connection.uuid connection show carwatch-ap")
        if [ -n "$FAKE_AP_EXISTS" ]; then echo 0b5a4c1e-0000-4000-8000-000000000001
        else echo "Error: carwatch-ap - no such connection profile." >&2; exit 10; fi ;;
    "-g ipv4.addresses connection show Home") echo 10.0.0.5/24 ;;
esac
exit 0
""",
    "ip": "#!/bin/sh\necho '3: wlan0    inet 10.0.0.5/24 brd 10.0.0.255 scope global wlan0'\n",
    "systemctl": "#!/bin/sh\nexit 0\n",
    "dpkg": "#!/bin/sh\nexit 0\n",
    "uname": "#!/bin/sh\necho Linux\n",
    "id": '#!/bin/sh\n[ "$1" = -u ] && { echo 1000; exit 0; }\nexec /usr/bin/id "$@"\n',
    "sudo": '#!/bin/sh\necho "$*" >> "$FAKE_DIR/sudo"\n[ -t 0 ] || cat >/dev/null\nexit 0\n',
}


@unittest.skipUnless(os.path.exists("/proc/sys/kernel/random/uuid"),
                     "wifiap.sh makes the access point's UUID from Linux's /proc")
class WifiapTest(unittest.TestCase):
    def run_script(self, ap_exists):
        with tempfile.TemporaryDirectory() as d:
            bin_dir = os.path.join(d, "bin")
            os.mkdir(bin_dir)
            for name, body in FAKES.items():
                path = os.path.join(bin_dir, name)
                with open(path, "w") as f:
                    f.write(body)
                os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
            env = dict(os.environ, PATH=bin_dir + os.pathsep + os.environ["PATH"],
                       FAKE_DIR=d, FAKE_AP_EXISTS="1" if ap_exists else "")
            r = subprocess.run(["bash", SCRIPT], input="secret-pass\nsecret-pass\n", env=env,
                               capture_output=True, text=True, timeout=30)
            log = os.path.join(d, "sudo")
            sudo = ""
            if os.path.exists(log):
                with open(log) as f:
                    sudo = f.read()
            return r, sudo

    def test_first_run_without_the_access_point_connection(self):
        r, sudo = self.run_script(ap_exists=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Done.", r.stdout)
        self.assertIn("nmcli connection reload", sudo)
        self.assertIn("systemctl enable carwatch-wifi.service", sudo)

    def test_second_run_with_the_access_point_connection(self):
        r, _ = self.run_script(ap_exists=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Done.", r.stdout)


if __name__ == "__main__":
    unittest.main()
