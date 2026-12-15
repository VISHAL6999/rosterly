"""Each shift is approved on its own, approves itself at its end, and logs changes."""

import copy
import unittest
from datetime import datetime, timedelta, timezone

from rosterly.service import change, invalidate_drafts, auto_approve
from rosterly.scheduler import slots_for
from rosterly import shift_approval as sa
from test_batch_import import blank
from test_daily_upload import ONE_DEPOT, shift_people, shift_upload

DAY = "2030-01-07"  # a future Monday, so shifts have not ended yet
MORNING, AFTERNOON = "06:00-15:00", "14:00-23:00"


def two_shift_day(afternoon=(1, 1)):
    state, _ = shift_upload(blank(), ONE_DEPOT.format(z=2, l1=1, l2=1),
                            shift_people("06:00", "15:00", "M", 2, 1), replace=False)
    state, _ = shift_upload(state, ONE_DEPOT.format(z=sum(afternoon), l1=afternoon[0], l2=afternoon[1]),
                            shift_people("14:00", "23:00", "A", 2, 1))
    state["timezone"] = "America/Los_Angeles"
    change(state, "generate", dict(date=DAY))
    return state


def slots_of(plan, key):
    return [s["key"] for s in slots_for(plan["shifts"]) if sa.shift_key(s) == key]


class ShiftApprovalTests(unittest.TestCase):
    def test_approving_one_shift_keeps_the_others_editable(self):
        state = two_shift_day()
        change(state, "approve", dict(date=DAY, shift=MORNING, accept_gaps=True, _by="Dana"))
        plan = state["plans"][DAY]
        self.assertEqual(plan["status"], "draft")
        self.assertTrue(sa.is_approved(plan, MORNING))
        self.assertEqual(plan["shift_status"][MORNING]["by"], "Dana")
        self.assertFalse(sa.is_approved(plan, AFTERNOON))
        morning_slot = slots_of(plan, MORNING)[0]
        with self.assertRaisesRegex(ValueError, "approved and locked"):
            change(state, "assign", dict(date=DAY, slot=morning_slot, employee=None))
        # Regenerating the day changes only the afternoon; morning stays as approved.
        morning = {s: plan["assignments"][s] for s in slots_of(plan, MORNING) if s in plan["assignments"]}
        morning_breaks = copy.deepcopy(plan["shift_coverage"][MORNING])
        change(state, "generate", dict(date=DAY))
        plan = state["plans"][DAY]
        self.assertEqual({s: plan["assignments"][s] for s in morning}, morning)
        self.assertEqual(plan["shift_coverage"][MORNING], morning_breaks)
        change(state, "approve", dict(date=DAY, shift=AFTERNOON, accept_gaps=True))
        self.assertEqual(state["plans"][DAY]["status"], "approved")
        self.assertEqual(state.pop("_revisions"), [DAY, DAY])

    def test_editing_one_shift_does_not_move_other_shifts_breaks(self):
        state = two_shift_day()
        plan = state["plans"][DAY]
        morning_breaks = copy.deepcopy(plan["shift_coverage"][MORNING])
        afternoon = slots_of(plan, AFTERNOON)[0]
        change(state, "assign", dict(date=DAY, slot=afternoon, employee=None, _by="Dana"))
        plan = state["plans"][DAY]
        self.assertEqual(plan["shift_coverage"][MORNING], morning_breaks)
        self.assertNotIn(afternoon, plan["assignments"])

    def test_moves_during_a_shift_are_logged(self):
        state = two_shift_day(afternoon=(2, 0))
        plan = state["plans"][DAY]
        rows = {s["key"]: s for s in slots_for(plan["shifts"])}
        first = next(k for k in slots_of(plan, AFTERNOON) if rows[k]["role"] == "L1")
        second = next(k for k in slots_of(plan, AFTERNOON)
                      if rows[k]["role"] == "L1" and k != first)
        person = plan["assignments"][first]
        other = plan["assignments"].get(second)
        change(state, "assign", dict(date=DAY, slot=second, employee=person, _by="Dana"))
        plan = state["plans"][DAY]
        moves = [c for c in plan["changes"] if c["kind"] in ("moved", "removed", "assigned")]
        moved = next(c for c in moves if c["employee"] == person)
        self.assertEqual(moved["kind"], "moved")
        self.assertEqual(moved["by"], "Dana")
        self.assertEqual(moved["shift"], AFTERNOON)
        self.assertEqual(moved["source"]["slot"], first)
        self.assertEqual(moved["target"]["slot"], second)
        self.assertEqual(moved["target"]["location"], "Harbor Depot")
        if other:
            self.assertTrue(any(c["employee"] == other and c["kind"] == "removed" for c in moves))
        self.assertTrue(moved["at"])

    def test_shift_approves_itself_at_its_end(self):
        state = two_shift_day()
        end = sa.shift_end(state, DAY, MORNING)
        self.assertEqual(end, datetime(2030, 1, 7, 15, 0, tzinfo=timezone.utc) + timedelta(hours=8))
        self.assertFalse(auto_approve(state, end - timedelta(minutes=1)))
        self.assertTrue(auto_approve(state, end))
        plan = state["plans"][DAY]
        record = plan["shift_status"][MORNING]
        self.assertTrue(record["automatic"])
        self.assertEqual(record["by"], sa.AUTO_BY)
        self.assertEqual(record["approved_at"], end.isoformat(timespec="seconds"))
        self.assertFalse(sa.is_approved(plan, AFTERNOON))
        self.assertFalse(auto_approve(state, end + timedelta(minutes=5)))

    def test_overnight_shift_ends_the_next_morning(self):
        state = {"timezone": "America/Los_Angeles"}
        self.assertEqual(sa.shift_end(state, DAY, "22:00-07:00"),
                         datetime(2030, 1, 8, 15, 0, tzinfo=timezone.utc))

    def test_shift_generated_after_it_ended_waits_for_a_manager(self):
        state = two_shift_day()
        plan = state["plans"][DAY]
        for key in plan["generated_at"]:
            plan["generated_at"][key] = "2030-01-09T00:00:00+00:00"
        self.assertFalse(auto_approve(state, datetime(2030, 1, 10, tzinfo=timezone.utc)))

    def test_next_shift_upload_keeps_the_running_shift(self):
        state = two_shift_day()
        plan = state["plans"][DAY]
        morning = {s: plan["assignments"][s] for s in slots_of(plan, MORNING) if s in plan["assignments"]}
        change(state, "approve", dict(date=DAY, shift=MORNING, accept_gaps=True))
        afternoon_before = {s: p for s, p in plan["assignments"].items() if s not in morning}
        self.assertTrue(afternoon_before)
        # The afternoon file is uploaded again with a change: only it needs regenerating.
        state, _ = shift_upload(state, ONE_DEPOT.format(z=2, l1=1, l2=1),
                                shift_people("14:00", "23:00", "A", 1, 1))
        invalidate_drafts(state)
        plan = state["plans"][DAY]
        self.assertTrue(sa.is_approved(plan, MORNING))
        self.assertEqual({s: plan["assignments"][s] for s in morning}, morning)
        self.assertNotIn(AFTERNOON, plan["generated_shifts"])
        change(state, "generate", dict(date=DAY, shift=AFTERNOON))
        plan = state["plans"][DAY]
        self.assertIn(AFTERNOON, plan["generated_shifts"])
        self.assertEqual({s: plan["assignments"][s] for s in morning}, morning)

    def test_unchanged_upload_keeps_a_draft_shift_and_its_edits(self):
        state = two_shift_day()
        plan = state["plans"][DAY]
        slot = slots_of(plan, MORNING)[0]
        change(state, "assign", dict(date=DAY, slot=slot, employee=None))
        # Same afternoon file again: the morning draft (with its edit) stays.
        state, _ = shift_upload(state, ONE_DEPOT.format(z=2, l1=1, l2=1),
                                shift_people("14:00", "23:00", "A", 2, 1))
        invalidate_drafts(state)
        plan = state["plans"][DAY]
        self.assertIn(MORNING, plan["generated_shifts"])
        self.assertNotIn(slot, plan["assignments"])
        self.assertTrue(any(c["kind"] == "removed" for c in plan["changes"]))

    def test_reopen_one_shift(self):
        state = two_shift_day()
        change(state, "approve", dict(date=DAY, accept_gaps=True))
        plan = state["plans"][DAY]
        self.assertEqual(plan["status"], "approved")
        change(state, "reopen", dict(date=DAY, shift=AFTERNOON))
        plan = state["plans"][DAY]
        self.assertEqual(plan["status"], "draft")
        self.assertTrue(sa.is_approved(plan, MORNING))
        self.assertFalse(slots_of(plan, AFTERNOON)[0] in plan["assignments"])
        change(state, "generate", dict(date=DAY, shift=AFTERNOON))
        self.assertTrue(state["plans"][DAY]["assignments"])


if __name__ == "__main__":
    unittest.main()


class LiveChangeTests(unittest.TestCase):
    def setUp(self):
        self.state = two_shift_day(afternoon=(2, 0))
        plan = self.state["plans"][DAY]
        rows = {s["key"]: s for s in slots_for(plan["shifts"])}
        self.slot = next(k for k in slots_of(plan, AFTERNOON) if rows[k]["zone"])
        self.person = plan["assignments"][self.slot]

    def test_running_late_keeps_the_position_and_plans_cover(self):
        change(self.state, "absence", dict(date=DAY, slot=self.slot, employee=self.person,
                                           kind="late", time="14:45", _by="Dana"))
        plan = self.state["plans"][DAY]
        self.assertEqual(plan["assignments"][self.slot], self.person)
        late = plan["unavailable"][0]
        self.assertEqual((late["kind"], late["start_minute"], late["end_minute"]), ("late", 840, 885))
        covered = [b for b in plan["coverage"]["blocks"] if b["slot"] == self.slot and b["kind"] == "relief"]
        gaps = [g for g in plan["coverage"]["gaps"] if g["slot"] == self.slot]
        self.assertTrue(covered or gaps)
        self.assertTrue(all(b["start_minute"] >= 840 for b in covered))
        self.assertFalse([b for b in plan["coverage"]["blocks"]
                          if b["employee"] == self.person and b["kind"] == "primary" and b["start_minute"] < 885])
        entry = plan["changes"][-1]
        self.assertEqual((entry["kind"], entry["by"]), ("late", "Dana"))
        self.assertIn("2:45pm", entry["note"])

    def test_left_early_with_a_replacement(self):
        plan = self.state["plans"][DAY]
        used = set(plan["assignments"].values())
        spare = next((e["id"] for e in self.state["employees"]
                      if e["start"] == "14:00" and e["id"] not in used), None)
        self.assertIsNotNone(spare)
        change(self.state, "absence", dict(date=DAY, slot=self.slot, employee=self.person,
                                           kind="left", time="19:00", replacement=spare))
        plan = self.state["plans"][DAY]
        self.assertEqual(plan["assignments"][self.slot], spare)
        self.assertEqual(plan["partial"][0]["end"], "19:00")
        kinds = [c["kind"] for c in plan["changes"]]
        self.assertIn("left", kinds)
        self.assertIn("assigned", kinds)

    def test_left_early_without_cover_leaves_the_rest_to_relief(self):
        change(self.state, "absence", dict(date=DAY, slot=self.slot, employee=self.person,
                                           kind="left", time="20:00"))
        plan = self.state["plans"][DAY]
        self.assertEqual(plan["assignments"][self.slot], self.person)
        self.assertEqual(plan["unavailable"][0]["start_minute"], 1200)

    def test_time_must_be_inside_the_shift(self):
        with self.assertRaisesRegex(ValueError, "during the shift"):
            change(self.state, "absence", dict(date=DAY, slot=self.slot, employee=self.person,
                                               kind="late", time="23:30"))

    def test_replacements_with_the_skill_come_first(self):
        from rosterly.scheduler import schedule_review
        review = schedule_review(self.state, DAY)
        for shift in review["shifts"]:
            flags = [c["stands_in"] for c in shift["candidates"]]
            self.assertEqual(flags, sorted(flags))


class DepotScopedEditTests(unittest.TestCase):
    def test_editing_one_depot_replans_only_that_depot(self):
        from pathlib import Path
        from rosterly.imports import prepare_import
        from rosterly.service import recompute
        example = Path(__file__).resolve().parents[1] / "templates/simple-depot-example"
        files = [dict(name="locations.csv", kind="locations", content=(example / "locations.csv").read_text(),
                      staffing_shifts="three"),
                 dict(name="employees.csv", kind="employees", content=(example / "employees.csv").read_text())]
        state, _ = prepare_import(blank(), files)
        change(state, "generate", dict(date=DAY))
        plan = state["plans"][DAY]
        rows = {s["key"]: s for s in slots_for(plan["shifts"])}
        slot = next(k for k, r in rows.items() if r.get("zone") and k in plan["assignments"])
        depot, shift = rows[slot]["location"], sa.shift_key(rows[slot])
        key = lambda r: tuple(sorted((k, str(v)) for k, v in r.items()))
        others = lambda cov: sorted(key(r) for r in cov["blocks"] + cov["gaps"] if r["location"] != depot)
        before = others(plan["coverage"])
        change(state, "assign", dict(date=DAY, slot=slot, employee=None))
        scoped = copy.deepcopy(state["plans"][DAY])
        self.assertEqual(others(scoped["coverage"]), before)
        # The edited depot matches a full re-plan of that shift.
        full = copy.deepcopy(scoped)
        full["shift_coverage"] = {k: v for k, v in full["shift_coverage"].items() if k != shift}
        recompute(state, full, DAY, {shift})
        mine = lambda cov: sorted(key(r) for r in cov["blocks"] + cov["gaps"] if r["location"] == depot)
        self.assertEqual(mine(scoped["coverage"]), mine(full["coverage"]))
