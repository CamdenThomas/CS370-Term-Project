"""faultscore: verdicts against ground truth, by the rules in its docstring."""
import contextlib
import datetime as dt
import io
import os
import tempfile
import unittest

import faultlog
import faultscore
from test_cwlog import Writer, ev, sample

T0 = 1_764_850_000                 # the session's first second, wall time
H = 3600 * 10**9


def at(minutes):
    return dt.datetime.fromtimestamp(T0 + int(minutes * 60), dt.timezone.utc)


def alert(minutes, area, code=0x0401):
    wall_s = T0 + int(minutes * 60)
    return ev(code, f"area={area} pid=07 score=30.0 bin=r1l1c2 secs=0.0 why=x boot=1 "
                    f"wall_s={wall_s}")


class Score(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        d = self.dir.name
        self.log, self.faults, self.out = (os.path.join(d, "log"),
                                           os.path.join(d, "faults.csv"),
                                           os.path.join(d, "out"))
        os.mkdir(self.log)
        faults = [
            faultlog.Fault("vacuum", at(60), at(70)),     # caught, named right
            faultlog.Fault("vacuum", at(120), at(130)),   # caught, named wrong (cool)
            faultlog.Fault("sensor", at(180), at(190)),   # caught by a cold-soak event
            faultlog.Fault("cooling", at(240), at(270)),  # missed
            faultlog.Fault("dongle", at(300), at(310)),   # a box fault, not scored
            faultlog.Fault("vacuum", at(400), at(410), src="synth"),   # another label
        ]
        with open(self.faults, "w") as f:
            faultlog.write_csv(faults, f)
        w = Writer(os.path.join(self.log, "log-0000000000000000.cwr"))

        def put(minutes, item, src="live"):
            ns = int(minutes * 60 * 10**9)
            w.batch([item], src=src, mono=ns, wall=T0 * 10**9 + ns)

        put(0, sample(0x0C, 800.0))
        put(61, alert(61, "airfuel"))
        put(133, alert(133, "cool"))          # inside the 5 min grace after 130
        put(182, alert(182, "sensor", code=0x0403))
        put(305, alert(305, "airfuel"))       # during the dongle fault: a false alarm
        put(500, alert(500, "airfuel"))       # nowhere near a fault
        put(401, alert(401, "airfuel"), src="synth")   # another label: never counted
        put(600, sample(0x0C, 800.0))         # 10 running hours

    def run_score(self, *extra):
        with contextlib.redirect_stdout(io.StringIO()):
            rc = faultscore.main([self.faults, self.log, "-o", self.out, *extra])
        self.assertEqual(rc, 0)
        with open(os.path.join(self.out, "score.txt")) as f:
            return f.read()

    def test_catch_naming_and_latency_per_area(self):
        text = self.run_score()
        table = text.split("confusion")[0].splitlines()
        lines = {ln.split()[0]: ln.split() for ln in table if ln[:1].isalpha()}
        self.assertEqual(lines["airfuel"][1:5], ["2/2", "1/2", "420", "met"],
                         "both leaks caught, one named right; median of 60 s and 780 s")
        self.assertEqual(lines["sensor"][1:5], ["1/1", "1/1", "120", "met"])
        self.assertEqual(lines["cool"][1:5], ["0/1", "0/1", "-", "MISSED"])

    def test_confusion_counts_each_induced_fault_once(self):
        text = self.run_score()
        rows = text.split("confusion")[1].splitlines()
        head = rows[1].split()
        self.assertEqual([r.split()[0] for r in rows[2:5]], ["sensor", "airfuel", "cool"])
        air = dict(zip(head, map(int, rows[3].split()[1:])))
        self.assertEqual(air, {"sensor": 0, "airfuel": 1, "cool": 1, "none": 0})
        cool = dict(zip(head, map(int, rows[4].split()[1:])))
        self.assertEqual(cool["none"], 1)

    def test_false_alarms_per_ten_running_hours(self):
        text = self.run_score()
        self.assertIn("false alarms: 2 in 10.00 running hours = 2.00 per 10 h, target <= 1: "
                      "MISSED", text)
        self.assertIn("(during a dongle fault)", text)
        self.assertIn("box faults (EVALUATION 5, not scored here): 1", text)

    def test_labels_never_mix(self):
        text = self.run_score("--src", "synth")
        self.assertIn("src=synth", text)
        self.assertRegex(text, r"airfuel\s+1/1\s+1/1")
        with open(os.path.join(self.out, "faults_scored.csv")) as f:
            rows = f.read().splitlines()
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[1].endswith(",synth"))

    def test_a_wider_grace_turns_a_false_alarm_into_a_catch(self):
        text = self.run_score("--grace-min", "240")
        self.assertRegex(text, r"cool\s+1/1\s+0/1", "the 305 min alert now falls in it")


if __name__ == "__main__":
    unittest.main()
