"""board_sync: docs/milestones.md parsed, checked and reconciled with GitHub (a fake `gh`).

Board CI runs this file alone, with the standard library: python -m unittest."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

import board_sync as B

DOC = """\
<!-- board-sync:milestones -->
| M | Deliverable | Week | Due | Team hrs | Progress |
| --- | --- | --- | --- | --- | --- |
| M1 | Memo | 5 | 2026-09-27 | 3 | — |
<!-- /board-sync:milestones -->

## M1 — Memo

- [ ] First new line
- [ ] Second new line
"""

MILESTONE = {"title": "M1", "number": 1, "due_on": "2026-09-27T23:59:59Z",
             "description": "Memo"}


class FakeGh:
    """Answers `gh` calls from a table; anything unlisted fails like a gh error."""

    def __init__(self, issues=(), fail=()):
        self.issues = list(issues)
        self.fail = set(fail)      # call kinds that exit non-zero
        self.created = 0
        self.calls = []

    def __call__(self, args):
        self.calls.append(args)
        kind = " ".join(args[:2])
        if kind in self.fail:
            return 1, "", f"{kind}: HTTP 502"
        if kind == "repo view":
            return 0, "me/carwatch", ""
        if kind.startswith("api repos/me/carwatch/milestones?"):
            return 0, json.dumps([MILESTONE]), ""
        if kind == "issue list":
            return 0, json.dumps(self.issues), ""
        if kind == "issue create":
            self.created += 1
            if self.created > 1:
                return 1, "", "issue create: HTTP 502"
            return 0, "https://github.com/me/carwatch/issues/41", ""
        if kind in ("issue edit", "issue close"):
            return 0, "", ""
        return 1, "", f"unexpected gh call: {args}"


class Sync(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.doc = os.path.join(self.dir.name, "milestones.md")
        with open(self.doc, "w", encoding="utf-8") as f:
            f.write(DOC)

    def tearDown(self):
        self.dir.cleanup()

    def run_sync(self, fake, *flags):
        out = io.StringIO()
        with mock.patch.object(B, "LIST_DOC", B.Path(self.doc)), \
                mock.patch.object(B.Gh, "run", fake), \
                mock.patch.object(sys, "argv", ["board_sync.py", "--no-board", *flags]), \
                contextlib.redirect_stdout(out):
            try:
                code = B.main()
            except B.Fail as e:
                code = f"Fail: {e}"
        return code, out.getvalue()

    def read_doc(self):
        with open(self.doc, encoding="utf-8") as f:
            return f.read()

    def test_a_created_issue_keeps_its_tag_when_a_later_create_fails(self):
        code, _ = self.run_sync(FakeGh())
        self.assertIn("Fail", str(code))
        self.assertIn("- [ ] First new line <!-- #41 -->", self.read_doc(),
                      "the next run would create #41 a second time")
        self.assertEqual(os.listdir(self.dir.name), ["milestones.md"], "no temp file left")

    def test_a_failed_issue_read_stops_the_run_before_any_create(self):
        fake = FakeGh(fail={"issue list"})
        code, _ = self.run_sync(fake)
        self.assertIn("Fail", str(code))
        self.assertFalse([c for c in fake.calls if c[:2] == ["issue", "create"]],
                         "an unreadable issue list looked empty, so every line was new")

    def test_a_failed_milestone_read_stops_the_run_before_any_create(self):
        fake = FakeGh(fail={"api repos/me/carwatch/milestones?state=all&per_page=100"})
        code, _ = self.run_sync(fake)
        self.assertIn("Fail", str(code))
        self.assertFalse([c for c in fake.calls if c[:2] == ["api", "repos/me/carwatch/"
                                                             "milestones"]],
                         "an unreadable milestone list looked empty, so M1 was created")

    def test_check_shows_a_retitle_old_and_new(self):
        with open(self.doc, "w", encoding="utf-8") as f:
            f.write(DOC.replace("- [ ] First new line", "- [ ] First new line <!-- #7 -->")
                    .replace("- [ ] Second new line\n", ""))
        fake = FakeGh(issues=[{"number": 7, "title": "M1: Someone else's task",
                               "state": "OPEN", "milestone": {"title": "M1"},
                               "assignees": []}])
        code, out = self.run_sync(fake, "--check")
        self.assertEqual(code, 1)
        self.assertIn("edit #7: title \"M1: Someone else's task\" -> 'M1: First new line'",
                      out)

    def test_check_writes_nothing(self):
        code, _ = self.run_sync(FakeGh(), "--check")
        self.assertEqual(code, 1)
        self.assertEqual(self.read_doc(), DOC)


PARSE = """\
<!-- board-sync:milestones -->
| M | Deliverable | Week | Due | Team hrs | Progress |
| --- | --- | --- | --- | --- | --- |
| M1 | Memo | 5 | 2026-09-27 | 3 | — |
| M2 | Design | 6 | 2026-10-11 | 8 | — |
<!-- /board-sync:milestones -->

## M1 — Memo

- [x] **Exit criterion one** `crit` @camden <!-- #7 -->
- [ ] M1 hw: a task whose words run long enough to wrap onto a
      second line `long-one` @lance
      <!-- #8 -->
- [ ] A brand-new line with no tag yet

## M2 — Design

- [ ] Decide: something `dec`
"""


class Parse(unittest.TestCase):
    def setUp(self):
        self.b = B.parse(PARSE)
        self.one, self.two, self.new, self.dec = self.b.items

    def test_fields_of_a_line(self):
        self.assertEqual(list(self.b.rows), ["M1", "M2"])
        one = self.one
        self.assertEqual((one.checked, one.number, one.owner, one.slug),
                         (True, 7, "camden", "crit"))
        self.assertEqual(one.title, "M1: Exit criterion one", "bold stripped, prefix added")
        self.assertIsNone(self.new.number)
        self.assertFalse(self.new.checked)
        self.assertEqual((self.dec.milestone, self.dec.title), ("M2", "M2: Decide: something"))

    def test_continuation_lines_are_joined_and_a_prefix_is_kept(self):
        two = self.two
        self.assertEqual((two.number, two.owner, two.slug), (8, "lance", "long-one"))
        self.assertTrue(two.title.startswith("M1 hw: a task"))
        self.assertTrue(two.title.endswith("second line"))

    def test_a_tag_and_a_tick_are_written_back(self):
        B.set_tag(self.b, self.new, 42)
        B.set_checked(self.b, self.new)
        again = B.parse(B.render(self.b))
        self.assertEqual([i.number for i in again.items], [7, 8, 42, None])
        self.assertTrue(again.items[2].checked)
        self.assertIn("| M1 | Memo | 5 | 2026-09-27 | 3 | 🟡 2/3 |", B.render(self.b))

    def test_malformed_boards_are_refused(self):
        for bad, why in [("- [ ] orphan line", "checkbox outside a section"),
                         ("## M1\n- [ ] a <!-- #1 -->\n- [ ] b <!-- #1 -->", "duplicate tag"),
                         ("## M1\n- [ ] a @nobody", "unknown owner")]:
            with self.subTest(why), self.assertRaises(B.Fail):
                B.parse(bad)


class TheBoard(unittest.TestCase):
    """The real docs/milestones.md: it parses, and every milestone is well-formed."""

    def setUp(self):
        self.b = B.parse(B.LIST_DOC.read_text(encoding="utf-8"))

    def test_milestones_m0_to_m6_each_with_a_date_and_a_box(self):
        self.assertEqual(list(self.b.rows), [f"M{n}" for n in range(7)])
        for ms, cells in self.b.rows.items():
            self.assertRegex(cells[3], r"^\d{4}-\d{2}-\d{2}$", f"{ms}'s Due")
            self.assertTrue(any(it.milestone == ms for it in self.b.items), f"{ms} has no box")

    def test_slugs_are_unique(self):
        slugs = [it.slug for it in self.b.items if it.slug]
        self.assertEqual(sorted({s for s in slugs if slugs.count(s) > 1}), [])


class Render(unittest.TestCase):
    def test_only_the_marked_table_is_rewritten(self):
        other = "| M1 | another table that mentions M1 | x | y | z | keep me |"
        doc = DOC.replace("## M1 — Memo\n", f"## M1 — Memo\n\n{other}\n")
        b = B.parse(doc)
        text = B.render(b)
        self.assertIn(other, text)
        self.assertIn("| M1 | Memo | 5 | 2026-09-27 | 3 | ⬜ 0/2 |", text)


if __name__ == "__main__":
    unittest.main()
