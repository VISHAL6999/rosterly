"""Explained coverage and atomic date-specific absence replacement."""

import copy
import unittest
from rosterly.scheduler import schedule_review, generate, eligibility_reasons, eligible
from rosterly.service import change
import test_application as helpers

DAY = "2026-12-07"


def fixture():
    def person(identity, skill="L1", **extra):
        return dict(
            id=identity,
            name="Employee " + identity,
            title=skill,
            skills=[skill],
            days=["Mon", "Tue"],
            start="09:00",
            end="17:00",
            prefs=["loc"],
            blocked=[],
            off=[],
            active=True,
            **extra
        )

    employees = [person("A"), person("B"), person("C", "L2")]
    for identity, field, value in [
        ("D", "blocked", ["loc"]),
        ("E", "active", False),
        ("F", "off", [DAY]),
        ("G", "start", "10:00"),
    ]:
        employee = person(identity)
        employee[field] = value
        employees.append(employee)
    shifts = [
        dict(
            id="shift",
            location="loc",
            name="Day",
            start="09:00",
            end="17:00",
            role="L1",
            need=1,
        )
    ]
    locations = [dict(id="loc", name="Central", area="", color="#6475d7")]
    return dict(
        company="Test",
        version=0,
        sample=False,
        activity=[],
        employees=employees,
        shifts=shifts,
        locations=locations,
        plans={
            DAY: dict(
                status="draft",
                generated=True,
                shifts=copy.deepcopy(shifts),
                employees=copy.deepcopy(employees),
                locations=copy.deepcopy(locations),
                assignments={"shift:0": "A"},
            )
        },
    )


class ManagerWorkflowTests(unittest.TestCase):
    def test_explanations_use_the_same_eligibility_rules_and_rank_candidates(self):
        state = fixture()
        original = copy.deepcopy(state)
        report = schedule_review(state, DAY)
        shift = report["shifts"][0]
        self.assertEqual(
            (shift["filled"], shift["eligible"], shift["available"]), (1, 2, 1)
        )
        self.assertEqual([e["id"] for e in shift["candidates"]], ["B"])
        self.assertEqual(shift["assignments"][0]["preference_rank"], 1)
        for employee in state["employees"]:
            self.assertEqual(
                eligible(employee, state["shifts"][0], DAY),
                not eligibility_reasons(employee, state["shifts"][0], DAY),
            )
        self.assertEqual(
            set(shift["exclusion_counts"]),
            {
                "Missing required skill",
                "Restricted location",
                "Inactive employee",
                "Unavailable on this date",
                "Unavailable for the full shift",
            },
        )
        self.assertEqual(state, original)

    def test_absence_and_replacement_preserve_other_assignments_and_history(self):
        state = fixture()
        historical = copy.deepcopy(state["plans"][DAY])
        historical["status"] = "approved"
        state["plans"]["2026-11-30"] = historical
        change(
            state,
            "absence",
            dict(date=DAY, slot="shift:0", employee="A", replacement="B"),
        )
        self.assertEqual(state["plans"][DAY]["assignments"], {"shift:0": "B"})
        self.assertIn(DAY, state["employees"][0]["off"])
        self.assertIn(DAY, state["plans"][DAY]["employees"][0]["off"])
        self.assertEqual(state["plans"]["2026-11-30"], historical)
        self.assertNotIn(
            "A", generate(state["employees"], state["shifts"], DAY).values()
        )
        change(state, "approve", dict(date=DAY))
        self.assertEqual(state["plans"][DAY]["status"], "approved")

    def test_absence_can_leave_an_explicit_gap(self):
        state = fixture()
        change(
            state,
            "absence",
            dict(date=DAY, slot="shift:0", employee="A", replacement=""),
        )
        self.assertEqual(state["plans"][DAY]["assignments"], {})
        report = schedule_review(state, DAY)["shifts"][0]
        self.assertEqual(report["open"], 1)
        self.assertIn("available", report["gap_explanation"])
        with self.assertRaisesRegex(ValueError, "Explicitly accept"):
            change(state, "approve", dict(date=DAY))
        change(state, "approve", dict(date=DAY, accept_gaps=True))

    def test_ineligible_and_stale_replacements_save_nothing(self):
        for replacement in ["A", "C", "D", "E", "F", "G", "missing", {}, 1]:
            state = fixture()
            before = copy.deepcopy(state)
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                change(
                    state,
                    "absence",
                    dict(
                        date=DAY, slot="shift:0", employee="A", replacement=replacement
                    ),
                )
            self.assertEqual(state, before)
        state = fixture()
        with self.assertRaises(ValueError):
            change(
                state,
                "absence",
                dict(date=DAY, slot="shift:0", employee="B", replacement=""),
            )

    def test_already_assigned_person_cannot_replace_absent_person(self):
        state = fixture()
        state["plans"][DAY]["shifts"][0]["need"] = 2
        state["plans"][DAY]["assignments"]["shift:1"] = "B"
        before = copy.deepcopy(state)
        with self.assertRaisesRegex(ValueError, "only one shift"):
            change(
                state,
                "absence",
                dict(date=DAY, slot="shift:0", employee="A", replacement="B"),
            )
        self.assertEqual(state, before)
        change(
            state,
            "absence",
            dict(date=DAY, slot="shift:0", employee="A", replacement=""),
        )
        self.assertEqual(state["plans"][DAY]["assignments"], {"shift:1": "B"})

    def test_approved_schedules_are_locked_and_review_uses_snapshot(self):
        state = fixture()
        state["plans"][DAY]["status"] = "approved"
        before = copy.deepcopy(state)
        with self.assertRaisesRegex(ValueError, "locked"):
            change(
                state,
                "absence",
                dict(date=DAY, slot="shift:0", employee="A", replacement="B"),
            )
        self.assertEqual(state, before)
        state["employees"][0]["name"] = "Changed current name"
        state["employees"][0]["active"] = False
        report = schedule_review(state, DAY)
        self.assertEqual(report["shifts"][0]["assignments"][0]["name"], "Employee A")
        self.assertEqual(report["shifts"][0]["eligible"], 2)

    def test_gaps_distinguish_excluded_from_already_assigned_employees(self):
        state = fixture()
        plan = state["plans"][DAY]
        plan["shifts"][0]["need"] = 3
        plan["assignments"]["shift:1"] = "B"
        report = schedule_review(state, DAY)["shifts"][0]
        self.assertEqual(report["open"], 1)
        self.assertIn("already assigned elsewhere", report["gap_explanation"])
        state["employees"] = []
        plan["assignments"] = {}
        self.assertIn(
            "No employee", schedule_review(state, DAY)["shifts"][0]["gap_explanation"]
        )


class ManagerAPITests(unittest.TestCase):
    setUp = helpers.ApplicationTests.setUp
    tearDown = helpers.ApplicationTests.tearDown
    get = helpers.ApplicationTests.get
    post = helpers.ApplicationTests.post
    login = helpers.ApplicationTests.login
    action = helpers.ApplicationTests.action

    def seed(self):
        store = self.app.extensions["tenant_store"](self.company_a)
        state = fixture()
        store.update(store.read()["version"], lambda s: s.update(state))

    def test_absence_review_approval_and_audit_stay_in_company(self):
        self.seed()
        review = self.get(self.a, "/api/schedule/review?date=" + DAY)
        self.assertEqual(review.status_code, 200, review.json)
        self.assertEqual(
            self.get(self.b, "/api/schedule/review?date=" + DAY).status_code, 400
        )
        self.assertEqual(
            self.action(
                self.a,
                self.csrf_a,
                "absence",
                dict(date=DAY, slot="shift:0", employee="A", replacement="B"),
            ).status_code,
            200,
        )
        self.assertEqual(
            self.action(self.a, self.csrf_a, "approve", dict(date=DAY)).status_code, 200
        )
        revisions = self.get(self.a, "/api/revisions").json["revisions"]
        self.assertEqual(len(revisions), 1)
        exported = self.get(self.a, "/api/export?date=" + DAY)
        self.assertEqual(exported.status_code, 200)
        self.assertIn("Employee B", exported.data.decode("utf-8-sig"))
        self.assertNotIn("Employee A", exported.data.decode("utf-8-sig"))
        events = self.get(self.a, "/api/audit").json["events"]
        self.assertTrue(any(event["action"] == "absence" for event in events))
        self.assertEqual(self.get(self.b, "/api/workspace").json["employees"], [])

    def test_viewers_and_stale_requests_cannot_record_absences(self):
        self.seed()
        self.auth.create_user(
            "Viewer",
            "view@example.test",
            helpers.PASSWORD,
            "viewer",
            company_id=self.company_a,
        )
        client = self.app.test_client()
        csrf = self.login(client, "view@example.test")
        self.assertEqual(
            self.get(client, "/api/schedule/review?date=" + DAY).status_code, 200
        )
        self.assertEqual(
            self.action(
                client,
                csrf,
                "absence",
                dict(date=DAY, slot="shift:0", employee="A", replacement="B"),
            ).status_code,
            403,
        )
        before = self.get(self.a, "/api/workspace").json
        response = self.post(
            self.a,
            "/api/action",
            dict(
                version=before["version"] - 1,
                action="absence",
                data=dict(date=DAY, slot="shift:0", employee="A", replacement="B"),
            ),
            self.csrf_a,
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.get(self.a, "/api/workspace").json, before)
        self.assertEqual(
            self.get(
                self.app.test_client(), "/api/schedule/review?date=" + DAY
            ).status_code,
            401,
        )
