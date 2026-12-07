"""tools/expkill.py turns scripts/exp_kill.sh's kills and the bench's stdout into EVALUATION
§6.2's table: per child, time from the kill to the supervisor's child_exit (detect), to
its child_start (back up), for obdd to its first session (reading again), the box states
in between, and the descriptor counts that would show a leak across restarts.

The journal lines here are shaped as src/common/log.c prints them and src/ipc/uds.c's
ev_send logs every event: the sender's own wall time, to the millisecond.
"""
# cspell:words expkill
import os
import tempfile
import unittest

import expkill

KILLS = """name,trial,kill_ms,old_pid,new_pid,sup_fds_before,sup_fds_after,child_fds
obdd,1,1765130400000,201,211,14,14,9
obdd,2,1765130435000,211,221,14,14,9
statusd,1,1765130470000,301,311,14,15,7
"""


def line(t, comp, pid, code, text):
    return (f"{t} INFO  {comp:<10} src=replay pid={pid} event code=0x{code:04x} "
            f"src=replay {text}")


JOURNAL = "\n".join([
    "2025-12-07T18:00:00.000Z INFO  supervisor src=replay pid=100 start bin=build/bin",
    # obdd, trial 1: exit seen 12 ms after the kill, restarted at 1012 ms, reading at 3500 ms
    line("2025-12-07T18:00:00.012Z", "supervisor", 100, 0x0103,
         "name=obdd pid=201 signal=9 up_ms=60000 restart_ms=1000"),
    line("2025-12-07T18:00:00.013Z", "supervisor", 100, 0x0106, "from=running to=degraded"),
    line("2025-12-07T18:00:01.012Z", "supervisor", 100, 0x0102, "name=obdd pid=211 start=2"),
    line("2025-12-07T18:00:03.500Z", "obdd", 211, 0x0201,
         "adapter=ELM327 protocol=6 voltage=12.1V vin_hash=ab"),
    line("2025-12-07T18:00:03.600Z", "supervisor", 100, 0x0106, "from=degraded to=running"),
    # obdd, trial 2: 20 ms, 1020 ms, 2500 ms
    line("2025-12-07T18:00:35.020Z", "supervisor", 100, 0x0103,
         "name=obdd pid=211 signal=9 up_ms=34000 restart_ms=1000"),
    line("2025-12-07T18:00:36.020Z", "supervisor", 100, 0x0102, "name=obdd pid=221 start=3"),
    line("2025-12-07T18:00:37.500Z", "obdd", 221, 0x0201,
         "adapter=ELM327 protocol=6 voltage=12.1V vin_hash=ab"),
    # statusd, trial 1: 5 ms, 1005 ms; no session event for a child that is not obdd
    line("2025-12-07T18:01:10.005Z", "supervisor", 100, 0x0103,
         "name=statusd pid=301 signal=9 up_ms=60000 restart_ms=1000"),
    line("2025-12-07T18:01:11.005Z", "supervisor", 100, 0x0102, "name=statusd pid=311 start=2"),
    "not a log line at all",
])


class ExpKillTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        with open(os.path.join(d, "kills.csv"), "w") as f:
            f.write(KILLS)
        with open(os.path.join(d, "supervisor.out"), "w") as f:
            f.write(JOURNAL + "\n")
        self.rows = expkill.summarize(d)

    def tearDown(self):
        self.tmp.cleanup()

    def test_parse_reads_the_senders_time_and_fields(self):
        ev = expkill.parse_line(line("2025-12-07T18:00:00.012Z", "supervisor", 100, 0x0103,
                                     "name=obdd pid=201 signal=9 up_ms=1 restart_ms=1000"))
        self.assertEqual(ev.t_ms, 1765130400012)
        self.assertEqual(ev.logger_pid, 100)
        self.assertEqual(ev.code, 0x0103)
        self.assertEqual(ev.fields["pid"], "201")
        self.assertIsNone(expkill.parse_line("not a log line at all"))

    def test_obdd_times(self):
        r = self.rows["obdd"]
        self.assertEqual(r.trials, 2)
        self.assertEqual(r.missed, 0)
        self.assertEqual(r.detect_ms, [12, 20])
        self.assertEqual(r.up_ms, [1012, 1020])
        self.assertEqual(r.ready_ms, [3500, 2500])
        self.assertEqual(r.states, ["degraded", "running"])

    def test_descriptors(self):
        self.assertEqual(self.rows["obdd"].sup_fd_growth, 0)
        self.assertEqual(self.rows["statusd"].sup_fd_growth, 1)
        self.assertEqual(self.rows["obdd"].child_fds, {9})

    def test_a_child_with_no_session_has_no_ready_time(self):
        r = self.rows["statusd"]
        self.assertEqual(r.detect_ms, [5])
        self.assertEqual(r.up_ms, [1005])
        self.assertEqual(r.ready_ms, [])

    def test_a_kill_the_journal_never_saw_is_counted_missed(self):
        with open(os.path.join(self.tmp.name, "kills.csv"), "a") as f:
            f.write("analyzed,1,1765130500000,401,0,14,14,0\n")
        r = expkill.summarize(self.tmp.name)["analyzed"]
        self.assertEqual((r.trials, r.missed, r.detect_ms), (1, 1, []))

    def test_table_has_a_row_per_child(self):
        out = expkill.table(self.rows)
        self.assertIn("| obdd | 2 | 16 / 20 | 1016 / 1020 | 3000 / 3500 | degraded → running "
                      "| +0 | 9 |", out)
        self.assertIn("| statusd | 1 | 5 / 5 | 1005 / 1005 | — | — | +1 | 7 |", out)


if __name__ == "__main__":
    unittest.main()
