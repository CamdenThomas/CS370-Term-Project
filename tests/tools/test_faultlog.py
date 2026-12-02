"""faultlog: phone notes in, one ground-truth row per induced fault out, or a refusal."""
import datetime as dt
import io
import os
import tempfile
import unittest

import faultlog
from faultlog import NotesError, parse_notes

DAY = dt.date(2026, 12, 4)

NOTES = """\
# soak, Forester
Fri 12-04
14:02 vac on   small hose off the intake
14:12 vac off  hose back on
2:30pm maf unplug
2:41 pm maf back
Sat 12-05
9:05 dongle out
9:15 dongle plugged
09:40 cool on cardboard over the grille
10:10 cool off
"""


class Parse(unittest.TestCase):
    def test_each_fault_paired_and_in_utc(self):
        faults = parse_notes(NOTES, DAY)
        self.assertEqual([f.fault for f in faults], ["vacuum", "sensor", "dongle", "cooling"])
        self.assertEqual([f.area for f in faults], ["airfuel", "sensor", "box", "cool"])
        vac = faults[0].row()
        # December in Fort Collins is MST, UTC-7.
        self.assertEqual((vac["start_utc"], vac["end_utc"]),
                         ("2026-12-04T21:02:00Z", "2026-12-04T21:12:00Z"))
        self.assertEqual(vac["minutes"], "10.0")
        self.assertEqual(vac["note"], "small hose off the intake; hose back on")
        self.assertEqual(faults[1].row()["start_utc"], "2026-12-04T21:30:00Z", "2:30pm")
        self.assertEqual(faults[2].row()["start_utc"], "2026-12-05T16:05:00Z", "date line")
        self.assertEqual(vac["end_wall_s"] - vac["start_wall_s"], 600)

    def test_every_row_carries_its_label(self):
        self.assertTrue(all(f.row()["src"] == "live" for f in parse_notes(NOTES, DAY)))
        self.assertTrue(all(f.src == "synth" for f in parse_notes(NOTES, DAY, src="synth")))
        with self.assertRaises(NotesError):
            parse_notes(NOTES, DAY, src="made_up")

    def test_a_full_date_line_and_the_hours_of_twelve(self):
        faults = parse_notes("2026-12-06\n12:05am vac on\n12:30pm vac off\n", DAY)
        self.assertEqual(faults[0].row()["start_utc"], "2026-12-06T07:05:00Z")
        self.assertEqual(faults[0].row()["end_utc"], "2026-12-06T19:30:00Z")

    def assertRefused(self, text, *words):
        with self.assertRaises(NotesError) as cm:
            parse_notes(text, DAY)
        for w in words:
            self.assertIn(w, str(cm.exception))

    def test_what_cannot_be_read_for_certain_is_refused_with_its_line(self):
        self.assertRefused("14:02 vac on\nvac off at 14:10\n", "line 2")
        self.assertRefused("14:02 egr on\n14:10 egr off\n", "line 1", "unknown fault 'egr'")
        self.assertRefused("14:02 vac maybe\n", "line 1", "neither a start")
        self.assertRefused("14:02 vac on\n", "line 1", "never ended")
        self.assertRefused("14:02 vac off\n", "line 1", "never started")
        self.assertRefused("14:02 vac on\n14:05 vac on\n14:09 vac off\n", "line 2",
                           "starts again")
        self.assertRefused("23:50 vac on\n00:10 vac off\n", "line 2", "add a date line")
        self.assertRefused("25:10 vac on\n", "not a time")
        self.assertRefused("13:10pm vac on\n", "12-hour")
        self.assertRefused("14:02 vac on\n14:02 vac off\n", "the minute it starts")
        self.assertRefused("12-40\n", "not a date")

    def test_faults_may_overlap_but_one_fault_may_not_overlap_itself(self):
        faults = parse_notes("10:00 vac on\n10:05 maf unplug\n10:10 vac off\n"
                             "10:20 maf back\n", DAY)
        self.assertEqual([f.fault for f in faults], ["vacuum", "sensor"], "ordered by start")


class Files(unittest.TestCase):
    def test_csv_round_trip_and_the_command(self):
        with tempfile.TemporaryDirectory() as d:
            notes, out = os.path.join(d, "notes.txt"), os.path.join(d, "faults.csv")
            with open(notes, "w") as f:
                f.write(NOTES)
            self.assertEqual(faultlog.main([notes, "--date", "2026-12-04", "-o", out]), 0)
            back = faultlog.read_csv(out)
            self.assertEqual([(f.fault, f.start, f.end, f.src) for f in back],
                             [(f.fault, f.start, f.end, f.src)
                              for f in parse_notes(NOTES, DAY)])
            with open(notes, "a") as f:
                f.write("11:00 vac on\n")
            self.assertEqual(faultlog.main([notes, "--date", "2026-12-04", "-o", out]), 1)

    def test_header(self):
        buf = io.StringIO()
        faultlog.write_csv([], buf)
        self.assertEqual(buf.getvalue(), ",".join(faultlog.FIELDS) + "\n")


if __name__ == "__main__":
    unittest.main()
