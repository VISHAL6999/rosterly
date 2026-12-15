"""Three-shift break policy, proximity relief, midnight, and approval safety."""

import copy
import unittest
from rosterly.service import change, employee_record, shift_record, adjacent_busy
from rosterly.coverage import coverage_plan, validate_coverage
from rosterly.scheduler import generate, eligible
from rosterly.time_windows import window, overlaps
from test_batch_import import blank

DAY = "2026-12-11"


def depot(start="14:00", end="23:00", role="L1", count=3):
    state = blank()
    state["locations"] = [
        dict(
            id="depot",
            name="Depot",
            color="#6475d7",
            area="",
            zones=[f"Zone {i}" for i in range(count)],
            zone_neighbors={
                f"Zone {i}": [f"Zone {j}" for j in range(count) if j != i]
                for i in range(count)
            },
        )
    ]
    for i in range(count):
        state["shifts"].append(
            shift_record(
                dict(
                    location="depot",
                    name="Depot shift",
                    role=role,
                    start=start,
                    end=end,
                    need=1,
                    zone=f"Zone {i}",
                ),
                state,
                f"s{i}",
            )
        )
        state["employees"].append(
            employee_record(
                dict(
                    name=f"Employee {i}",
                    title=role,
                    skills=[role],
                    days=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
                    start=start,
                    end=end,
                    prefs=["depot"],
                ),
                state,
                f"e{i}",
            )
        )
    return state


def schedule(state):
    change(state, "generate", dict(date=DAY))
    return state["plans"][DAY]["coverage"]


class AutomaticBreakTests(unittest.TestCase):
    def test_three_shifts_and_role_durations(self):
        for start, end in [("06:00", "15:00"), ("14:00", "23:00"), ("22:00", "07:00")]:
            for role in ["L1", "L2 FDS", "Tech Runner", "Vehicle Cleaner", "L2 VO"]:
                with self.subTest(start=start, role=role):
                    state = depot(start, end, role, count=2)
                    coverage = schedule(state)
                    self.assertFalse(coverage["gaps"])
                    expected = [15, 60, 15] if role == "L2 VO" else [15, 30, 15, 30]
                    for identity in ["e0", "e1"]:
                        pauses = [
                            p for p in coverage["breaks"] if p["employee"] == identity
                        ]
                        self.assertEqual(
                            [p["end_minute"] - p["start_minute"] for p in pauses],
                            expected,
                        )
                        self.assertLessEqual(
                            pauses[1]["start_minute"] - window(state["shifts"][0])[0],
                            300,
                        )
                        self.assertTrue(all(p["relief"] for p in pauses))
                    self.assertTrue(
                        any(b.get("concurrent") for b in coverage["blocks"])
                    )
                    if start == "22:00":
                        self.assertTrue(
                            any(p["start_day"] == 1 for p in coverage["breaks"])
                        )
                    change(state, "approve", dict(date=DAY))
                    self.assertEqual(state["plans"][DAY]["status"], "approved")

    def test_earliest_targets_and_stagger(self):
        coverage = schedule(depot(count=2))
        pauses = [p for p in coverage["breaks"] if p["employee"] == "e0"]
        self.assertEqual(
            [p["start"] for p in pauses], ["15:30", "17:30", "19:15", "20:30"]
        )
        for a in coverage["breaks"]:
            for b in coverage["breaks"]:
                if a["employee"] != b["employee"]:
                    self.assertFalse(
                        overlaps(
                            a["start_minute"],
                            a["end_minute"],
                            b["start_minute"],
                            b["end_minute"],
                        )
                    )

    def test_nearest_qualified_neighbor(self):
        state = depot(count=3)
        state["locations"][0]["zone_neighbors"]["Zone 0"] = ["Zone 2", "Zone 1"]
        coverage = schedule(state)
        first = next(
            p
            for p in coverage["breaks"]
            if p["employee"] == "e0" and p["label"] == "Rest 1"
        )
        self.assertEqual(first["relief"][0]["employee"], "e2")

    def test_unknown_adjacency_and_qualification_leave_gaps(self):
        for mismatch in [False, True]:
            state = depot(count=2)
            if mismatch:
                state["employees"][1]["skills"] = ["L2 VO"]
                state["shifts"][1]["role"] = "L2 VO"
            else:
                state["locations"][0]["zone_neighbors"] = {}
            coverage = schedule(state)
            self.assertTrue(coverage["gaps"])
            with self.assertRaisesRegex(ValueError, "coverage gaps"):
                change(state, "approve", dict(date=DAY))

    def test_capacity_is_one_primary_and_one_extra(self):
        state = depot(count=3)
        for e in state["employees"][:2]:
            e["breaks"] = ["15:30-15:45"]
        coverage = schedule(state)
        gaps = [g for g in coverage["gaps"] if g["start"] <= "15:30" < g["end"]]
        self.assertEqual(len(gaps), 1)
        extra = [
            b
            for b in coverage["blocks"]
            if b.get("kind") == "relief" and b["start"] == "15:30"
        ]
        self.assertEqual(len(extra), 1)

    def test_explicit_breaks_and_no_work_during_own_break(self):
        state = depot(count=3)
        state["employees"][0]["breaks"] = ["16:00-16:15"]
        coverage = schedule(state)
        self.assertEqual(
            [p["source"] for p in coverage["breaks"] if p["employee"] == "e0"],
            ["manual"],
        )
        for block in coverage["blocks"]:
            for pause in coverage["breaks"]:
                if block["employee"] == pause["employee"]:
                    self.assertFalse(
                        overlaps(
                            block["start_minute"],
                            block["end_minute"],
                            pause["start_minute"],
                            pause["end_minute"],
                        )
                    )

    def test_no_depot_transfer(self):
        state = depot(count=1)
        state["locations"].append(dict(state["locations"][0], id="other", name="Other"))
        state["employees"].append(
            dict(state["employees"][0], id="other-person", prefs=["other"])
        )
        state["shifts"].append(
            dict(state["shifts"][0], id="other-shift", location="other")
        )
        self.assertTrue(schedule(state)["gaps"])

    def test_overnight_off_date_and_manual_break(self):
        state = depot("22:00", "07:00", count=2)
        state["employees"][0]["off"] = ["2026-12-12"]
        self.assertFalse(eligible(state["employees"][0], state["shifts"][0], DAY))
        data = dict(state["employees"][1], breaks=["23:30-23:45", "01:30-02:00"])
        person = employee_record(data, state, "e1")
        self.assertEqual(person["breaks"], data["breaks"])

    def test_tampered_automatic_coverage_rejected(self):
        state = depot(count=2)
        coverage = schedule(state)
        coverage["breaks"][0]["end"] = "15:31"
        plan = state["plans"][DAY]
        with self.assertRaisesRegex(ValueError, "validated schedule"):
            validate_coverage(
                coverage,
                state["employees"],
                plan["shifts"],
                DAY,
                state["locations"],
                plan["assignments"],
            )

    def test_neighboring_date_primary_conflict(self):
        state = depot("22:00", "07:00", count=1)
        schedule(state)
        # Availability midnight–08 can work the next morning shift, but the
        # previous roster's overnight tail already reserves midnight–06.
        state["employees"][0]["start"] = "00:00"
        state["employees"][0]["end"] = "08:00"
        state["shifts"] = [dict(state["shifts"][0], start="00:00", end="08:00")]
        change(state, "generate", dict(date="2026-12-12"))
        self.assertEqual(state["plans"]["2026-12-12"]["assignments"], {})
        with self.assertRaisesRegex(ValueError, "neighboring roster"):
            change(state, "assign", dict(date="2026-12-12", slot="s0:0", employee="e0"))

    def test_approved_snapshot_keeps_breaks_and_proximity(self):
        state = depot(count=2)
        coverage = copy.deepcopy(schedule(state))
        change(state, "approve", dict(date=DAY))
        state["locations"][0] = dict(state["locations"][0], zone_neighbors={})
        self.assertEqual(state["plans"][DAY]["coverage"], coverage)
        self.assertTrue(state["plans"][DAY]["locations"][0]["zone_neighbors"])

    def test_independent_responsibility_invariants(self):
        state = depot(count=5)
        coverage = schedule(state)
        points = sorted(
            {
                r[k]
                for r in coverage["blocks"] + coverage["breaks"]
                for k in ["start_minute", "end_minute"]
            }
        )
        for a, b in zip(points, points[1:]):
            active = [
                r
                for r in coverage["blocks"]
                if r["start_minute"] <= a < b <= r["end_minute"]
            ]
            self.assertEqual(len({r["slot"] for r in active}), len(active))
            for employee in state["employees"]:
                rows = [r for r in active if r["employee"] == employee["id"]]
                self.assertLessEqual(len(rows), 2)
                if len(rows) == 2:
                    self.assertEqual({r["kind"] for r in rows}, {"primary", "relief"})
                    own = next(r for r in rows if r["kind"] == "primary")
                    relief = next(r for r in rows if r["kind"] == "relief")
                    self.assertEqual(own["location"], relief["location"])
                    self.assertIn(
                        own["zone"],
                        state["locations"][0]["zone_neighbors"][relief["zone"]],
                    )
                if any(
                    p["employee"] == employee["id"]
                    and overlaps(a, b, p["start_minute"], p["end_minute"])
                    for p in coverage["breaks"]
                ):
                    self.assertFalse(rows)

    def test_full_shift_standby_receives_breaks(self):
        state = depot(count=1)
        state["employees"].append(
            dict(state["employees"][0], id="relief", name="Standby")
        )
        coverage = schedule(state)
        used = {r["employee"] for r in coverage["blocks"]}
        self.assertEqual(used, {"e0", "relief"})
        self.assertEqual(
            len([p for p in coverage["breaks"] if p["employee"] == "relief"]), 4
        )
        self.assertFalse(coverage["gaps"])

    def test_all_three_shifts_in_one_plan(self):
        state = depot(count=3)
        state["employees"] = []
        state["shifts"] = []
        for index, (a, b) in enumerate(
            [("06:00", "15:00"), ("14:00", "23:00"), ("22:00", "07:00")]
        ):
            part = depot(a, b, count=3)
            state["employees"].extend(
                dict(e, id=f'{index}-{e["id"]}') for e in part["employees"]
            )
            state["shifts"].extend(
                dict(s, id=f'{index}-{s["id"]}') for s in part["shifts"]
            )
        coverage = schedule(state)
        self.assertFalse(coverage["gaps"])
        self.assertEqual(len(coverage["breaks"]), 36)
        self.assertEqual(len(state["plans"][DAY]["assignments"]), 9)
        change(state, "approve", dict(date=DAY))


import test_application as helpers
import csv
import io


class AutomaticBreakAPITests(unittest.TestCase):
    setUp = helpers.ApplicationTests.setUp
    tearDown = helpers.ApplicationTests.tearDown
    get = helpers.ApplicationTests.get
    post = helpers.ApplicationTests.post
    login = helpers.ApplicationTests.login
    action = helpers.ApplicationTests.action

    def test_overnight_csv_dates_named_relief_and_tenant_isolation(self):
        store = self.app.extensions["tenant_store"](self.company_a)
        store.update(
            store.read()["version"],
            lambda s: s.update(depot("22:00", "07:00", count=2)),
        )
        result = self.action(self.a, self.csrf_a, "generate", dict(date=DAY))
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(
            self.action(self.a, self.csrf_a, "approve", dict(date=DAY)).status_code, 200
        )
        response = self.get(self.a, "/api/coverage/export?date=" + DAY)
        self.assertEqual(response.status_code, 200)
        rows = list(csv.DictReader(io.StringIO(response.data.decode("utf-8-sig"))))
        self.assertTrue(
            any(
                r["Break type"] == "Lunch 1" and r["Start date"] == "2026-12-12"
                for r in rows
            )
        )
        self.assertTrue(
            any(
                r["Activity"] == "relief"
                and r["Covering for"]
                and r["Concurrent zone responsibility"] == "Yes"
                for r in rows
            )
        )
        self.assertEqual(
            self.get(self.b, "/api/coverage/export?date=" + DAY).status_code, 404
        )
        revisions = self.get(self.a, "/api/revisions").json["revisions"]
        payload = self.get(self.a, "/api/revisions/" + str(revisions[0]["id"])).json[
            "payload"
        ]
        self.assertTrue(payload["coverage"]["automatic"])

    def test_downloadable_three_shift_pair_imports_and_approves(self):
        from rosterly.imports import prepare_import

        files = []
        for kind, name in [
            ("three-shifts", "locations"),
            ("three-shift-employees", "employees"),
        ]:
            response = self.get(self.a, "/api/template?kind=" + kind)
            self.assertEqual(response.status_code, 200)
            files.append(
                dict(
                    name=name + ".csv",
                    kind=name,
                    content=response.data.decode("utf-8-sig"),
                )
            )
        state, _ = prepare_import(blank(), files)
        coverage = schedule(state)
        self.assertEqual(len(state["employees"]), 18)
        self.assertEqual(len(coverage["breaks"]), 66)
        for label in ["Rest 1", "Lunch 1", "Rest 2", "Lunch 2"]:
            starts = [
                p["start_minute"] for p in coverage["breaks"] if p["label"] == label
            ]
            self.assertEqual(len(starts), len(set(starts)))
        self.assertFalse(coverage["gaps"])
        change(state, "approve", dict(date=DAY))

    def test_legacy_count_import_accepts_night_shift(self):
        from rosterly.imports import prepare_import

        state, _ = prepare_import(
            blank(),
            [
                dict(
                    name="locations.csv",
                    kind="locations",
                    content="Location,Required L1,Required L2\nDepot,2,0\n",
                    staffing_start="22:00",
                    staffing_end="06:00",
                )
            ],
        )
        self.assertTrue(state["shifts"])
        self.assertTrue(
            all(s["start"] == "22:00" and s["end"] == "06:00" for s in state["shifts"])
        )
