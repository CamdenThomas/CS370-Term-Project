"""No shell script under `set -o pipefail` pipes into `grep -q`.

`grep -q` exits at its first match. The command writing into the pipe then gets SIGPIPE on
its next write and exits 141, and pipefail makes the whole pipeline fail: a line that was
found reads as missing. Whether it happens depends on how much the writer still had to
write, so a short reply passes and a long one fails. On the Pi on 2026-12-04, install.sh
reported "no heartbeat within 60 s" after a long journal, and `rofs.sh on` would have read
the overlayroot hook as missing from initramfs's long file list. `grep PATTERN >/dev/null`
reads to the end, so its writer is never cut off.
"""
# cspell:words pipefail initramfs overlayroot SIGPIPE
import os
import re
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# A single `|` (not `||`), then anything but another pipe, then grep with q in its flags.
PIPED_GREP_Q = re.compile(r"(?<!\|)\|(?!\|)[^|]*\bgrep\s+-[A-Za-z]*q")


def scripts():
    """Every .sh under the tree that sets pipefail. A walk, not git ls-files: the tests
    also run from a tarball with no .git (the container gate, the submission)."""
    found = []
    for d, dirs, files in os.walk(ROOT):
        dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("build", "node_modules")]
        for f in files:
            if f.endswith(".sh"):
                path = os.path.join(d, f)
                with open(path) as fh:
                    if "pipefail" in fh.read():
                        found.append(os.path.relpath(path, ROOT))
    return sorted(found)


def piped_grep_q(text):
    """Line numbers of a pipe into grep -q, with a line ending in `|` joined to the next."""
    hits, lines = [], text.splitlines()
    i = 0
    while i < len(lines):
        start, cmd = i + 1, lines[i]
        while cmd.rstrip().endswith("|") and i + 1 < len(lines):
            i += 1
            cmd = cmd.rstrip() + " " + lines[i].strip()
        if not cmd.lstrip().startswith("#") and PIPED_GREP_Q.search(cmd):
            hits.append(start)
        i += 1
    return hits


class PipefailTest(unittest.TestCase):
    def test_the_check_sees_a_pipe_into_grep_q(self):
        self.assertEqual(piped_grep_q("a | grep -q x\n"), [1])
        self.assertEqual(piped_grep_q("if a |\n   grep -qF x; then\n"), [1])
        self.assertEqual(piped_grep_q("a | tr ' ' '\\n' | grep -qx y\n"), [1])

    def test_the_check_passes_what_is_safe(self):
        self.assertEqual(piped_grep_q('grep -q x <<<"$s"\n'), [])
        self.assertEqual(piped_grep_q("a || grep -q x f\n"), [])
        self.assertEqual(piped_grep_q("a | grep x >/dev/null\n"), [])
        self.assertEqual(piped_grep_q("# a | grep -q x\n"), [])

    def test_the_mechanism(self):
        r = subprocess.run(["bash", "-c", "set -o pipefail; seq 1 200000 | grep -q '^1$'"])
        self.assertEqual(r.returncode, 141, "grep -q found the line and the pipeline failed")
        r = subprocess.run(["bash", "-c", "set -o pipefail; seq 1 200000 | grep '^1$' >/dev/null"])
        self.assertEqual(r.returncode, 0)

    def test_no_script_pipes_into_grep_q(self):
        found = {}
        for p in scripts():
            with open(os.path.join(ROOT, p)) as f:
                found[p] = piped_grep_q(f.read())
        self.assertIn("scripts/install.sh", found)
        self.assertEqual({p: n for p, n in found.items() if n}, {})


if __name__ == "__main__":
    unittest.main()
