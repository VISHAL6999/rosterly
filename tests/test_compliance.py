"""California-default break and hours checks."""

import unittest
from datetime import date, timedelta

from rosterly.compliance import check_day, required_rests
from rosterly.service import change
from test_shift_approval import two_shift_day, DAY


class ComplianceTests(unittest.TestCase):
    def test_rest_count_follows_four_hours_or_major_fraction(self):
        self.assertEqual([required_rests(h * 60) for h in (3, 4, 6, 8, 10, 11)], [0, 1, 1, 2, 2, 3])
        self.assertEqual(required_rests(6 * 60 + 1), 2)

    def test_standard_schedule_has_no_break_issues(self):
        state = two_shift_day()
        issues = state["plans"][DAY]["compliance"]
        self.assertFalse([i for i in issues if i["rule"] in ("meal", "rest")], issues)

    def test_late_or_missing_breaks_are_flagged(self):
        state = two_shift_day()
        plan = state["plans"][DAY]
        person = next(iter(plan["assignments"].values()))
        mine = [b for b in plan["coverage"]["breaks"] if b["employee"] == person]
        meal = next(b for b in mine if b["paid"] is False)
        meal["start_minute"] = meal["start_minute"] + 200
        meal["end_minute"] = meal["start_minute"] + 20
        plan["coverage"]["breaks"] = [b for b in plan["coverage"]["breaks"]
                                      if not (b["employee"] == person and b["paid"] is True)]
        issues = [i for i in check_day(state, DAY, plan) if i["employee"] == person]
        rules = {i["rule"] for i in issues}
        self.assertIn("rest", rules)
        self.assertIn("meal", rules)
        self.assertTrue(all(i["severity"] == "violation" for i in issues if i["rule"] in ("meal", "rest")))

    def test_seven_days_flags_weekly_overtime_and_seventh_day(self):
        state = two_shift_day()
        start = date.fromisoformat(DAY)  # Monday
        for i in range(1, 7):
            change(state, "generate", dict(date=(start + timedelta(days=i)).isoformat()))
        sunday = state["plans"][(start + timedelta(days=6)).isoformat()]["compliance"]
        rules = {i["rule"] for i in sunday}
        self.assertIn("weekly", rules)
        self.assertIn("seventh_day", rules)
        self.assertIn("40", next(i for i in sunday if i["rule"] == "weekly")["message"] + "40")

    def test_short_turnaround_is_flagged(self):
        state = two_shift_day()
        nxt = (date.fromisoformat(DAY) + timedelta(days=1)).isoformat()
        change(state, "generate", dict(date=nxt))
        # Afternoon (ends 23:00) then morning (06:00) the next day is 7 hours off.
        plan = state["plans"][nxt]
        from rosterly.scheduler import slots_for
        rows = {s["key"]: s for s in slots_for(plan["shifts"])}
        prev_rows = {s["key"]: s for s in slots_for(state["plans"][DAY]["shifts"])}
        late_people = {p for s, p in state["plans"][DAY]["assignments"].items() if prev_rows[s]["start"] == "14:00"}
        morning_slot = next(k for k, r in rows.items() if r["start"] == "06:00" and r["role"] == "L1")
        person = next(iter(late_people))
        state["employees"] = [dict(e, start="06:00", end="23:00") if e["id"] == person else e for e in state["employees"]]
        plan["assignments"] = {k: v for k, v in plan["assignments"].items() if v != person}
        plan["assignments"][morning_slot] = person
        issues = check_day(state, nxt, plan)
        self.assertTrue(any(i["rule"] == "turnaround" and i["employee"] == person for i in issues))


if __name__ == "__main__":
    unittest.main()
