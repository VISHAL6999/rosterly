"""Reports over a date range, and their Excel export."""

import io
import unittest
from datetime import date, timedelta

from rosterly.reports import build, workbook, rows_for
from rosterly.service import change
from rosterly.scheduler import slots_for
from test_shift_approval import two_shift_day, DAY, AFTERNOON, MORNING, slots_of


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.state = two_shift_day(afternoon=(2, 0))
        nxt = (date.fromisoformat(DAY) + timedelta(days=1)).isoformat()
        change(self.state, "generate", dict(date=nxt))
        plan = self.state["plans"][DAY]
        rows = {s["key"]: s for s in slots_for(plan["shifts"])}
        a, b = [k for k in slots_of(plan, AFTERNOON) if rows[k]["role"] == "L1"][:2]
        change(self.state, "assign", dict(date=DAY, slot=b, employee=plan["assignments"][a], _by="Dana"))
        change(self.state, "approve", dict(date=DAY, shift=MORNING, accept_gaps=True, _by="Dana"))
        self.report = build(self.state, DAY, (date.fromisoformat(DAY) + timedelta(days=6)).isoformat())

    def test_summary_and_sections(self):
        r = self.report
        self.assertEqual(r["summary"]["scheduled_days"], 2)
        self.assertEqual(r["summary"]["shifts"], 4)
        self.assertEqual(r["summary"]["positions"], sum(d["positions"] for d in r["days"]))
        self.assertEqual(r["summary"]["moves"], 1)
        first = [d for d in r["days"] if d["date"] == DAY]
        self.assertEqual({d["shift"] for d in first}, {"Morning", "Afternoon"})
        self.assertTrue(any(d["status"] == "Approved by Dana" for d in first))
        self.assertEqual([d["depot"] for d in r["depots"]], ["Harbor Depot"])
        self.assertTrue(all(p["hours"] > 0 for p in r["people"] if p["shifts"]))
        self.assertTrue(any(c["kind"] == "moved" and c["by"] == "Dana" for c in r["changes"]))

    def test_excel_export_has_a_sheet_per_section(self):
        from openpyxl import load_workbook

        book = load_workbook(io.BytesIO(workbook(self.report, "Acme").read()))
        self.assertEqual(book.sheetnames, ["Summary", "Shifts", "Depots", "People", "Change log"])
        self.assertEqual(book["Shifts"].max_row, len(self.report["days"]) + 1)
        self.assertEqual(rows_for(self.report, "depots")[0][0], "Depot")

    def test_range_limits(self):
        with self.assertRaises(ValueError):
            build(self.state, "2030-01-10", "2030-01-01")
        with self.assertRaises(ValueError):
            build(self.state, "2030-01-01", "2030-12-31")


if __name__ == "__main__":
    unittest.main()
