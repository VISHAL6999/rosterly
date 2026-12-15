"""Depot totals, role-specific zones, default tasks and real timed relief."""

import copy
import csv
import io
from pathlib import Path
import unittest
from rosterly.imports import prepare_import, ImportValidationError
from rosterly.service import change
from rosterly.scheduler import eligible
from rosterly.coverage import coverage_plan, validate_coverage
from rosterly.depot_rules import canonical_role, break_windows
import test_application as helpers
from test_batch_import import blank

ROOT = Path(__file__).resolve().parents[1]
DAY = "2026-12-07"


def sample_files():
    root = ROOT / "templates/depot-example"
    return [
        dict(
            name=kind + ".csv", kind=kind, content=(root / (kind + ".csv")).read_text()
        )
        for kind in ["employees", "locations"]
    ]


def sample():
    return prepare_import(blank(), sample_files())[0]


def locations(content):
    return [
        dict(
            name="depots.csv",
            kind="locations",
            content=content,
            staffing_start="09:00",
            staffing_end="17:00",
        )
    ]


class DepotTests(unittest.TestCase):
    def test_example_combines_totals_and_zones_without_double_counting(self):
        state = sample()
        self.assertEqual([len(l["zones"]) for l in state["locations"]], [4, 4, 3])
        self.assertEqual(sum(s["need"] for s in state["shifts"]), 15)
        first = state["locations"][0]
        shifts = [s for s in state["shifts"] if s["location"] == first["id"]]
        self.assertEqual(sum(s["need"] for s in shifts if s["role"] == "L1"), 2)
        self.assertEqual(sum(s["need"] for s in shifts if s["role"] == "L2 FDS"), 2)
        self.assertEqual(
            sum(
                s["need"]
                for s in shifts
                if s["role"] == "Vehicle Cleaner" and not s["zone"]
            ),
            1,
        )

    def test_depot_only_and_zone_only_counts(self):
        for content, expected in [
            (
                "Location,Number of Zones,Required L1,Required L2 FDS,Required L2 VO\nA,3,4,2,1",
                7,
            ),
            (
                "Location,Number of Zones,Zone,Required L1,Required L2 FDS\nA,3,Zone 1,1,1\nA,3,Zone 2,2,0",
                4,
            ),
        ]:
            state, _ = prepare_import(blank(), locations(content))
            self.assertEqual(sum(s["need"] for s in state["shifts"]), expected)

    def test_totals_only_propose_zones_with_company_opt_out(self):
        files = locations(
            "Location,Number of Zones,Required L1,Required L2 FDS,Required L2 VO,Required Vehicle Cleaners\nA,4,2,2,1,1"
        )
        state, _ = prepare_import(blank(), files)
        self.assertEqual(
            [(s["role"], s["zone"]) for s in state["shifts"] if s["zone"]],
            [
                ("L1", "Zone 1"),
                ("L1", "Zone 2"),
                ("L2 FDS", "Zone 3"),
                ("L2 FDS", "Zone 4"),
            ],
        )
        self.assertTrue(
            all(
                not s["zone"]
                for s in state["shifts"]
                if s["role"] in ("L2 VO", "Vehicle Cleaner")
            )
        )
        base = blank()
        base["zone_roles"] = []
        state, _ = prepare_import(base, files)
        self.assertTrue(all(not s["zone"] for s in state["shifts"]))

    def test_remainder_is_depot_wide_and_zones_can_hold_multiple_roles(self):
        content = "Location,Number of Zones,Scope,Zone,Required L1,Required L2 FDS\nA,3,total,,4,1\nA,3,zone,Zone 1,1,1\nA,3,zone,Zone 2,2,0"
        state, _ = prepare_import(blank(), locations(content))
        remainder = [s for s in state["shifts"] if not s["zone"]]
        self.assertEqual([(s["role"], s["need"]) for s in remainder], [("L1", 1)])
        self.assertEqual(len([s for s in state["shifts"] if s["zone"] == "Zone 1"]), 2)

    def test_unknown_zones_conflicts_and_invalid_counts_are_atomic(self):
        headers = "Location,Number of Zones,Scope,Zone,Required L1\n"
        for rows in [
            "A,2,total,,1\nA,2,zone,Zone 1,2",
            "A,2,zone,Zone 3,1",
            "A,-1,total,,2",
            "A,2,total,,1\nA,3,zone,Zone 1,1",
            "A,2,zone,Zone 1,1\nA,2,zone,Zone 1,1",
            "A,2,total,,1\nA,2,total,,1",
            "A,2,total,,",
            "A,2,total,Zone 1,1",
        ]:
            before = blank()
            with self.subTest(rows=rows), self.assertRaises(ImportValidationError):
                prepare_import(before, locations(headers + rows))
            self.assertEqual(before, blank())

    def test_named_zones_and_metadata_agree_across_files(self):
        content = "Location,Number of Zones,Zone Names,Zone,Required L2 VO\nValidation,2,Charging;Validation road,Validation road,2"
        state, _ = prepare_import(blank(), locations(content))
        self.assertEqual(state["shifts"][0]["zone"], "Validation road")
        self.assertEqual(state["shifts"][0]["role"], "L2 VO")
        with self.assertRaises(ImportValidationError):
            prepare_import(
                state, locations(content.replace(",2,Charging;", ",3,Charging;"))
            )

    def test_totals_and_zones_can_arrive_in_different_files(self):
        first = dict(
            name="totals.csv",
            kind="locations",
            content="Location,Number of Zones,Required L1\nA,2,3",
            staffing_start="09:00",
            staffing_end="17:00",
        )
        second = dict(
            name="zones.csv",
            kind="locations",
            content="Location,Zone,Required L1\nA,Zone 1,1\nA,Zone 2,1",
            staffing_start="09:00",
            staffing_end="17:00",
        )
        state, _ = prepare_import(blank(), [second, first])
        self.assertEqual(sum(s["need"] for s in state["shifts"]), 3)
        self.assertEqual(len(state["shifts"]), 3)

    def test_qualifications_are_normalized_without_fds_vo_substitution(self):
        self.assertEqual(canonical_role("L2-Fleet Deployment Specialist"), "L2 FDS")
        self.assertEqual(canonical_role("L2- vehicle operators"), "L2 VO")
        self.assertEqual(canonical_role("L1 - Site Co-ordinators"), "L1")
        state = sample()
        fds = next(e for e in state["employees"] if e["skills"] == ["L2 FDS"])
        vo = dict(
            next(s for s in state["shifts"] if s["role"] == "L2 VO"),
            location=fds["prefs"][0],
        )
        self.assertFalse(eligible(fds, vo, DAY))
        self.assertFalse(eligible(dict(fds, skills=["L2"]), vo, DAY))

    def test_actual_relief_moves_to_zone_during_break_and_back(self):
        state = sample()
        change(state, "generate", dict(date=DAY))
        plan = state["plans"][DAY]
        coverage = plan["coverage"]
        self.assertEqual(len(plan["assignments"]), 15)
        self.assertEqual(coverage["gaps"], [])
        self.assertEqual(len(coverage["breaks"]), 2)
        relief = [b for b in coverage["blocks"] if b["kind"] == "relief"]
        self.assertEqual(len(relief), 2)
        self.assertEqual(
            {(b["zone"], b["start"], b["end"]) for b in relief},
            {("Zone 1", "12:00", "12:30"), ("Zone 3", "12:00", "12:30")},
        )
        validate_coverage(coverage, state["employees"], plan["shifts"], DAY)
        change(state, "approve", dict(date=DAY))

    def test_no_relief_means_visible_gaps_that_block_silent_approval(self):
        state = sample()
        state["employees"] = [
            e for e in state["employees"] if "Relief" not in e["name"]
        ]
        change(state, "generate", dict(date=DAY))
        self.assertEqual(len(state["plans"][DAY]["coverage"]["gaps"]), 2)
        with self.assertRaisesRegex(ValueError, "timed coverage gaps"):
            change(state, "approve", dict(date=DAY))
        change(state, "approve", dict(date=DAY, accept_gaps=True))

    def test_reliever_can_cover_multiple_zones_sequentially_not_simultaneously(self):
        state = sample()
        state["employees"] = [
            e for e in state["employees"] if "Relief" not in e["name"]
        ]
        l1 = [
            e
            for e in state["employees"]
            if e["skills"] == ["L1"] and e["prefs"][0] == state["locations"][0]["id"]
        ]
        l1[0]["breaks"] = ["12:00-12:30"]
        l1[1]["breaks"] = ["12:30-13:00"]
        reliever = copy.deepcopy(l1[0])
        reliever.update(
            id="reliever", name="Reliever", breaks=[], start="11:30", end="13:00"
        )
        state["employees"].append(reliever)
        change(state, "generate", dict(date=DAY))
        blocks = [
            b
            for b in state["plans"][DAY]["coverage"]["blocks"]
            if b["employee"] == "reliever"
        ]
        self.assertEqual(len(blocks), 2)
        self.assertEqual(len({b["zone"] for b in blocks}), 2)
        self.assertLessEqual(blocks[0]["end"], blocks[1]["start"])

    def test_cleaner_cannot_fix_fds_gap_without_explicit_qualification(self):
        state = sample()
        state["employees"] = [
            e for e in state["employees"] if "Relief" not in e["name"]
        ]
        cleaner = next(
            e for e in state["employees"] if e["skills"] == ["Vehicle Cleaner"]
        )
        change(state, "generate", dict(date=DAY))
        self.assertFalse(
            any(
                b["role"] == "L2 FDS" and b["employee"] == cleaner["id"]
                for b in state["plans"][DAY]["coverage"]["blocks"]
            )
        )

    def test_relief_never_moves_an_employee_between_depots(self):
        state = sample()
        state["employees"] = [
            e for e in state["employees"] if "Relief" not in e["name"]
        ]
        for e in state["employees"]:
            e["breaks"] = []
        first = next(
            e
            for e in state["employees"]
            if e["skills"] == ["L1"] and e["prefs"][0] == state["locations"][0]["id"]
        )
        second = next(
            e
            for e in state["employees"]
            if e["skills"] == ["L1"] and e["prefs"][0] == state["locations"][1]["id"]
        )
        first["breaks"] = ["12:00-12:30"]
        second["breaks"] = ["12:30-13:00"]
        helper = copy.deepcopy(first)
        helper.update(
            id="mobile",
            name="One depot only",
            start="11:30",
            end="13:30",
            breaks=[],
            blocked=[],
            prefs=[state["locations"][0]["id"], state["locations"][1]["id"]],
        )
        state["employees"].append(helper)
        change(state, "generate", dict(date=DAY))
        coverage = state["plans"][DAY]["coverage"]
        blocks = [b for b in coverage["blocks"] if b["employee"] == "mobile"]
        self.assertEqual(len({b["location"] for b in blocks}), 1)
        self.assertEqual(len(coverage["gaps"]), 1)
        validate_coverage(
            coverage, state["employees"], state["plans"][DAY]["shifts"], DAY
        )

    def test_zero_counts_bad_hours_and_mixed_formats_are_rejected(self):
        with self.assertRaises(ImportValidationError):
            prepare_import(
                blank(),
                locations(
                    "Location,Number of Zones,Required L1,Start,End\nA,2,0,25:00,26:00"
                ),
            )
        count_file = locations("Location,Number of Zones,Required L1\nA,2,2")[0]
        detailed = dict(
            name="extra.csv",
            kind="locations",
            content="Location,Shift,Start,End,Role,Need\nA,Day shift,09:00,17:00,L1,1",
        )
        with self.assertRaises(ImportValidationError):
            prepare_import(blank(), [count_file, detailed])

    def test_default_tasks_freeze_in_approved_snapshots(self):
        state = sample()
        change(
            state,
            "task_defaults",
            dict(tasks={"L2 VO": "Validate brake and steering response"}),
        )
        change(state, "generate", dict(date=DAY))
        change(state, "approve", dict(date=DAY))
        self.assertTrue(
            all(
                s["task"] == "Validate brake and steering response"
                for s in state["plans"][DAY]["shifts"]
                if s["role"] == "L2 VO"
            )
        )
        old = copy.deepcopy(state["plans"][DAY])
        change(
            state, "task_defaults", dict(tasks={"L2 VO": "New validation checklist"})
        )
        self.assertEqual(state["plans"][DAY], old)
        change(state, "generate", dict(date="2026-12-08"))
        self.assertTrue(
            all(
                s["task"] == "New validation checklist"
                for s in state["plans"]["2026-12-08"]["shifts"]
                if s["role"] == "L2 VO"
            )
        )

    def test_break_validation_and_coverage_tampering(self):
        state = sample()
        person = copy.deepcopy(state["employees"][0])
        person["breaks"] = ["15:00-15:30"]
        morning = dict(state["shifts"][0], start="09:00", end="12:00")
        later = dict(morning, id="later", start="13:00", end="17:00", need=0)
        morning_coverage = coverage_plan(
            [person], [morning, later], DAY, {morning["id"] + ":0": person["id"]}
        )
        self.assertEqual(morning_coverage["breaks"], [])

        for pauses in [
            ["12:00-11:00"],
            ["08:00-08:30"],
            ["12:00-13:00", "12:30-13:30"],
            ["noon"],
        ]:
            with self.assertRaises(ValueError):
                break_windows(pauses, "09:00", "17:00")
        state = sample()
        change(state, "generate", dict(date=DAY))
        plan = state["plans"][DAY]
        bad = copy.deepcopy(plan["coverage"])
        bad["blocks"].append(copy.deepcopy(bad["blocks"][0]))
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            validate_coverage(bad, state["employees"], plan["shifts"], DAY)


class DepotAPITests(unittest.TestCase):
    setUp = helpers.ApplicationTests.setUp
    tearDown = helpers.ApplicationTests.tearDown
    get = helpers.ApplicationTests.get
    post = helpers.ApplicationTests.post
    login = helpers.ApplicationTests.login
    action = helpers.ApplicationTests.action

    def seed(self):
        store = self.app.extensions["tenant_store"](self.company_a)
        state = sample()
        store.update(store.read()["version"], lambda s: s.update(state))

    def test_schedule_coverage_csv_approval_history_and_isolation(self):
        self.seed()
        generated = self.action(self.a, self.csrf_a, "generate", dict(date=DAY))
        self.assertEqual(generated.status_code, 200, generated.json)
        exported = self.get(self.a, "/api/coverage/export?date=" + DAY)
        self.assertEqual(exported.status_code, 200)
        text = exported.data.decode("utf-8-sig")
        self.assertIn("Zone 1", text)
        self.assertIn("relief", text)
        self.assertIn("break", text)
        self.assertEqual(
            self.get(self.b, "/api/coverage/export?date=" + DAY).status_code, 404
        )
        self.assertEqual(
            self.action(self.a, self.csrf_a, "approve", dict(date=DAY)).status_code, 200
        )
        revisions = self.get(self.a, "/api/revisions").json["revisions"]
        self.assertEqual(len(revisions), 1)
        self.assertIn(
            "coverage",
            self.get(self.a, "/api/revisions/" + str(revisions[0]["id"])).json[
                "payload"
            ],
        )

    def test_import_preview_accepts_zone_files_and_reports_their_allocations(self):
        files = sample_files()
        version = self.get(self.a, "/api/workspace").json["version"]
        response = self.post(
            self.a,
            "/api/import/preview",
            dict(version=version, files=files),
            self.csrf_a,
        )
        self.assertEqual(response.status_code, 200, response.json)
        self.assertTrue(
            any(s["zone"] == "Zone 1" for s in response.json["summary"]["shifts"])
        )
        self.assertEqual(self.get(self.a, "/api/workspace").json["shifts"], [])
        template = self.get(self.a, "/api/template?kind=depots")
        self.assertEqual(template.status_code, 200)
        self.assertIn("Required L2 FDS", template.data.decode("utf-8-sig"))

    def test_only_admins_change_default_tasks(self):
        self.auth.create_user(
            "Planner",
            "planner@example.test",
            helpers.PASSWORD,
            "scheduler",
            company_id=self.company_a,
        )
        client = self.app.test_client()
        token = self.login(client, "planner@example.test")
        self.assertEqual(
            self.action(
                client,
                token,
                "task_defaults",
                dict(tasks={"L1": "Coordinate RO zones"}),
            ).status_code,
            403,
        )
        self.assertEqual(
            self.action(
                self.a,
                self.csrf_a,
                "task_defaults",
                dict(tasks={"L1": "Coordinate RO zones"}),
            ).status_code,
            200,
        )
        self.assertNotIn("task_defaults", self.get(self.b, "/api/workspace").json)
