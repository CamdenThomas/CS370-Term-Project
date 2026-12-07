"""scripts/install.sh enables linger for the box's user, so a logout cannot delete the ring.

systemd-logind's RemoveIPC (on by default) deletes a user's shared memory when that user's
last session ends. carwatch runs as the box's own user, so in the soak an SSH logout
deleted obdd's ring and the restarted obdd could not open it (board `linger`, #291).
Lingering keeps the user's manager alive with no session open, and with it the ring.

make, getent, systemctl, journalctl, loginctl, sudo, uname and id are fakes on PATH. The
fake sudo records its command line and runs nothing, so nothing on this machine changes.
The fake journalctl reports a supervisor heartbeat at once, so the script ends.
"""
# cspell:words logind getent journalctl loginctl boxuser
import os
import stat
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "scripts", "install.sh")

FAKES = {
    "make": "#!/bin/sh\nexit 0\n",
    "getent": "#!/bin/sh\nexit 2\n",
    "systemctl": "#!/bin/sh\nexit 1\n",
    "loginctl": "#!/bin/sh\nexit 0\n",
    "journalctl": "#!/bin/sh\necho 'Dec 07 12:00:00 pi carwatch: supervisor ts=1 heartbeat'\n",
    "uname": "#!/bin/sh\necho Linux\n",
    "id": '#!/bin/sh\n[ "$1" = -u ] && { echo 1000; exit 0; }\n'
          '[ "$1" = -un ] && { echo boxuser; exit 0; }\nexec /usr/bin/id "$@"\n',
    "sudo": '#!/bin/sh\necho "$*" >> "$FAKE_DIR/sudo"\n[ -t 0 ] || cat >/dev/null\nexit 0\n',
}


class InstallTest(unittest.TestCase):
    def test_install_enables_linger_for_the_box_user(self):
        with tempfile.TemporaryDirectory() as d:
            bin_dir = os.path.join(d, "bin")
            os.mkdir(bin_dir)
            for name, body in FAKES.items():
                path = os.path.join(bin_dir, name)
                with open(path, "w") as f:
                    f.write(body)
                os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
            env = dict(os.environ, PATH=bin_dir + os.pathsep + os.environ["PATH"], FAKE_DIR=d)
            r = subprocess.run(["bash", SCRIPT], env=env, stdin=subprocess.DEVNULL,
                               capture_output=True, text=True, timeout=30)
            with open(os.path.join(d, "sudo")) as f:
                sudo = f.read().splitlines()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("loginctl enable-linger boxuser", sudo)
        # Before the service starts, so the first run's ring already survives a logout.
        self.assertLess(sudo.index("loginctl enable-linger boxuser"),
                        sudo.index("systemctl restart carwatch.service"))


if __name__ == "__main__":
    unittest.main()
