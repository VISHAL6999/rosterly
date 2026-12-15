"""Rosterly 6.0: staffing entered per location, employee-only daily upload,
equal break-cover duty, company-named sign-up and live people status."""

import tempfile
import unittest
from collections import Counter
from datetime import timedelta
from pathlib import Path

from rosterly import staffing
from rosterly.application import create_app
from rosterly.service import change
from test_shift_approval import DAY, MORNING
import test_staff_app
from test_staff_app import PASSWORD


def blank():
    return dict(company="Depot Co", sample=False, locations=[], employees=[], shifts=[], plans={},
                activity=[], version=1, timezone="America/Los_Angeles")


def person(i, start="06:00", end="15:00", skill="L1"):
    return dict(name=f"Person {i}", title=skill, skills=[skill], days=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
                start=start, end=end, prefs=[], blocked=[], active=True)


class StaffingTests(unittest.TestCase):
    def location(self, state, **staff):
        change(state, "location", dict(name="Harbor", zone_count=staff.pop("zones", 4), address="1 Pier Rd",
                                       staffing=dict(types=staff.pop("types", ["RO"]), shifts=staff)))
        return state["locations"][-1]

    def test_saved_staffing_creates_positions_per_shift_and_persists(self):
        state = blank()
        loc = self.location(state, Morning=dict(l1=2, l2=2, vc=1), Night=dict(l1=3, l2=1, l3=1))
        rows = [s for s in state["shifts"] if s["location"] == loc["id"]]
        morning = [s for s in rows if s["start"] == "06:00"]
        night = [s for s in rows if s["start"] == "22:00"]
        self.assertEqual(sorted(s["zone"] for s in morning if s["zone"]), ["Zone 1", "Zone 2", "Zone 3", "Zone 4"])
        self.assertEqual(Counter(s["role"] for s in morning for _ in range(s["need"])),
                         Counter({"L1": 2, "L2 FDS": 2, "Vehicle Cleaner": 1}))
        self.assertEqual(sum(s["need"] for s in night), 5)
        self.assertEqual(loc["address"], "1 Pier Rd")
        self.assertEqual(loc["staffing"]["shifts"]["Night"]["l3"], 1)
        # Editing something else keeps staffing; changing staffing rebuilds positions.
        change(state, "location", dict(id=loc["id"], name="Harbor Depot", zone_count=4))
        self.assertEqual(len([s for s in state["shifts"] if s["location"] == loc["id"]]), len(rows))
        change(state, "location", dict(id=loc["id"], name="Harbor Depot", zone_count=2,
                                       staffing=dict(types=["RO"], shifts=dict(Afternoon=dict(l1=1, l2=1)))))
        self.assertEqual({(s["start"], s["zone"]) for s in state["shifts"]}, {("14:00", "Zone 1"), ("14:00", "Zone 2")})
        self.assertEqual(state["locations"][0]["zones"], ["Zone 1", "Zone 2"])

    def test_company_rules_are_checked(self):
        for staff, message in [
            (dict(Morning=dict(l1=1, l2=1)), "must equal L1 \\+ L2"),
            (dict(Morning=dict(l1=2, l2=2, tr=1)), "Tech Runners are only for Tech"),
            (dict(Morning=dict(l1=2, l2=2, vo=1)), "Vehicle Operators are only for Validation"),
            (dict(Evening=dict(l1=2, l2=2)), "Morning, Afternoon or Night"),
            (dict(types=[], Morning=dict(l1=2, l2=2)), "depot type"),
        ]:
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                self.location(blank(), **staff)
        tech = blank()
        self.location(tech, types=["RO", "Tech"], Morning=dict(l1=2, l2=2, tr=1))
        self.assertEqual(tech["locations"][0]["depot_type"], "RO + Tech")

    def test_break_cover_duty_is_shared_equally(self):
        state = blank()
        self.location(state, zones=8, Morning=dict(l1=5, l2=3))
        for i in range(8):
            change(state, "employee", person(i, skill="L1" if i < 5 else "L2 FDS"))
        change(state, "generate", dict(date=DAY, shift=MORNING))
        coverage = state["plans"][DAY]["coverage"]
        self.assertFalse(coverage["gaps"])
        covers, previous = Counter(), {}
        for block in sorted((b for b in coverage["blocks"] if b["kind"] == "relief"), key=lambda b: b["start_minute"]):
            if previous.get(block["slot"]) != (block["employee"], block["start_minute"]):
                covers[block["employee"]] += 1
            previous[block["slot"]] = (block["employee"], block["end_minute"])
        counts = [covers[e["id"]] for e in state["employees"]]
        self.assertLessEqual(max(counts) - min(counts), 2, counts)
        starts = Counter(b["start_minute"] for b in coverage["breaks"])
        self.assertEqual(max(starts.values()), 1, "no two breaks at a depot start together")


class SignupAndStatusTests(unittest.TestCase):
    """Reuses the 5.0 fixture (a depot with M0.. and A0.. employees)."""

    setUp, tearDown = test_staff_app.StaffAppTests.setUp, test_staff_app.StaffAppTests.tearDown
    post, get, login, signup = test_staff_app.StaffAppTests.post, test_staff_app.StaffAppTests.get, test_staff_app.StaffAppTests.login, test_staff_app.StaffAppTests.signup

    def test_company_named_id_lookup_and_join_link(self):
        client = self.app.test_client()
        found = self.post(client, "/api/auth/staff-company", dict(email="nina@example.com", ref="M0")).json
        self.assertEqual(found, dict(company="Depot Co", found=True))
        self.assertEqual(self.post(client, "/api/auth/staff-company", dict(email="nina@example.com")).json["company"], "Depot Co")
        self.assertEqual(self.post(client, "/api/auth/staff-company", dict(join=self.company, ref="NOPE")).json["found"], False)
        self.assertEqual(self.post(client, "/api/auth/staff-company", dict(join="not-a-company")).status_code, 400)
        version = self.store.read()["version"]
        self.store.update(version, lambda s: next(e for e in s["employees"] if e["external_id"] == "M0").update(email="Nina@Example.com"))
        response = self.post(client, "/api/auth/staff-signup", dict(
            first_name="Nina", last_name="Ng", email="nina@example.com", company_ref="M0", password=PASSWORD, join=self.company))
        self.assertEqual(response.status_code, 201, response.json)
        self.login(client, "nina@example.com")
        user = self.get(client, "/api/auth/status").json["user"]
        self.assertEqual((user["name"], user["employee_ref"]), ("Nina Ng", "M0"))
        missing = self.post(self.app.test_client(), "/api/auth/staff-signup", dict(
            first_name="", last_name="", email="x@example.com", company_ref="A0", password=PASSWORD))
        self.assertEqual(missing.status_code, 400)

    def test_status_reports_whether_a_company_workspace_exists(self):
        self.assertTrue(self.get(self.app.test_client(), "/api/auth/status").json["has_companies"])
        with tempfile.TemporaryDirectory() as folder:
            empty = create_app(dict(MODE="trial", ORIGIN=test_staff_app.ORIGIN, SIGNUP=True,
                                    DATABASE=folder + "/trial-data/registry.sqlite3"))
            self.assertFalse(self.get(empty.test_client(), "/api/auth/status").json["has_companies"])

    def test_company_profile_from_sign_up_is_saved(self):
        state = self.get(self.manager, "/api/workspace").json
        saved = self.post(self.manager, "/api/action", dict(version=state["version"], action="company", data=dict(
            company="Depot Co", timezone="America/Phoenix", industry="Transit & mobility", size="250–999 employees")), self.manager_csrf)
        self.assertEqual(saved.status_code, 200, saved.json)
        state = self.get(self.manager, "/api/workspace").json
        self.assertEqual((state["timezone"], state["profile"]["industry"]), ("America/Phoenix", "Transit & mobility"))
        bad = self.post(self.manager, "/api/action", dict(version=state["version"], action="company", data=dict(
            company="Depot Co", size="x" * 41)), self.manager_csrf)
        self.assertEqual(bad.status_code, 400)

    def test_people_status_is_visible_to_leads_without_flags(self):
        response = self.get(self.manager, "/api/people/status?date=" + DAY)
        self.assertEqual(response.status_code, 200, response.json)
        people = response.json["people"]
        self.assertTrue(people)
        self.assertTrue(all(set(p) == {"status", "away", "worked_minutes", "planned", "location", "zone"} for p in people.values()))
        self.assertTrue({p["status"] for p in people.values()} <= {"working", "on_break", "done", "upcoming", "not_in", "no_show", "not_scheduled", "off", "vacation"})
        phone = self.app.test_client()
        self.signup(phone, "M0", "nina@example.com")
        self.login(phone, "nina@example.com")
        self.assertEqual(self.get(phone, "/api/people/status").status_code, 403)

    def test_people_status_shows_vacation_with_dates(self):
        state = self.get(self.manager, "/api/workspace").json
        who = state["employees"][0]["id"]
        saved = self.post(self.manager, "/api/action", dict(version=state["version"], action="time_off",
                                                           data=dict(employee=who, start=DAY, end="2030-01-20", kind="Vacation")), self.manager_csrf)
        self.assertEqual(saved.status_code, 200, saved.json)
        people = self.get(self.manager, "/api/people/status?date=" + DAY).json["people"]
        self.assertEqual(people[who]["status"], "vacation")
        self.assertEqual(people[who]["away"]["end"], "2030-01-20")


class PeopleRecordTests(unittest.TestCase):
    """People is the permanent company record; a shift upload is that day's list."""

    HEAD = "employee_id,Name,Role,Days,Start,End\n"

    def csv(self, *ids, start="06:00", end="15:00"):
        return self.HEAD + "".join(f"{i},Person {i},L1,Mon;Tue;Wed;Thu;Fri;Sat;Sun,{start},{end}\n" for i in ids)

    def daily(self, state, content, day=DAY, key=MORNING, keep=True):
        from rosterly.imports import fingerprint
        files = [dict(name="morning.csv", kind="employees", content=content, replace=True, keep=keep)]
        change(state, "import_batch", dict(files=files, preview_version=state["version"],
                                           fingerprint=fingerprint(files, state["version"]),
                                           roster=dict(date=day, shift=key)))

    def setUp(self):
        self.state = blank()
        change(self.state, "location", dict(name="Harbor", zone_count=2, staffing=dict(types=["RO"], shifts=dict(Morning=dict(l1=2, l2=0)))))

    def test_upload_never_removes_people_and_schedules_only_the_days_list(self):
        self.daily(self.state, self.csv("E1", "E2", "E3"))
        self.daily(self.state, self.csv("E1", "E2", "E4"))  # E3 is off today, E4 is new
        refs = {e["external_id"]: e["id"] for e in self.state["employees"]}
        self.assertEqual(set(refs), {"E1", "E2", "E3", "E4"})
        self.assertEqual(sorted(self.state["rosters"][DAY][MORNING]), sorted([refs["E1"], refs["E2"], refs["E4"]]))
        change(self.state, "generate", dict(date=DAY, shift=MORNING))
        used = set(self.state["plans"][DAY]["assignments"].values())
        self.assertNotIn(refs["E3"], used)
        self.assertTrue(used)

    def test_approved_vacation_is_never_scheduled_and_overlaps_are_refused(self):
        self.daily(self.state, self.csv("E1", "E2", "E3"))
        refs = {e["external_id"]: e["id"] for e in self.state["employees"]}
        change(self.state, "time_off", dict(employee=refs["E1"], start=DAY, end=DAY, kind="Vacation", note="Trip"))
        with self.assertRaisesRegex(ValueError, "already has time off"):
            change(self.state, "time_off", dict(employee=refs["E1"], start=DAY, end="2030-12-31"))
        with self.assertRaisesRegex(ValueError, "on or after"):
            change(self.state, "time_off", dict(employee=refs["E2"], start=DAY, end="2029-01-01"))
        change(self.state, "generate", dict(date=DAY, shift=MORNING))
        self.assertNotIn(refs["E1"], set(self.state["plans"][DAY]["assignments"].values()))
        record = self.state["time_off"][0]
        change(self.state, "time_off_remove", dict(id=record["id"]))
        self.assertEqual(self.state["time_off"], [])


    def test_reports_filter_by_depot_and_shift_and_compare_shifts(self):
        from rosterly import reports
        change(self.state, "location", dict(id=self.state["locations"][0]["id"], name="Harbor", zone_count=2, staffing=dict(
            types=["RO"], shifts=dict(Morning=dict(l1=2, l2=0), Afternoon=dict(l1=2, l2=0)))))
        change(self.state, "location", dict(name="Pier", zone_count=2, staffing=dict(types=["RO"], shifts=dict(Morning=dict(l1=2, l2=0)))))
        self.daily(self.state, self.csv("E1", "E2", "E3", "E4"))
        change(self.state, "generate", dict(date=DAY))
        harbor, pier = (l["id"] for l in self.state["locations"])
        everything = reports.build(self.state, DAY, DAY)
        self.assertEqual(everything["summary"]["positions"], 6)
        self.assertEqual([d["shift"] for d in everything["depots"]], ["All shifts", "All shifts"])
        only = reports.build(self.state, DAY, DAY, depots=[harbor], shifts=[MORNING])
        self.assertEqual((only["summary"]["positions"], [r["shift"] for r in only["days"]]), (2, ["Morning"]))
        self.assertEqual(only["summary"]["depots_shown"], ["Harbor"])
        compare = reports.build(self.state, DAY, DAY, depots=[harbor], split=True)
        self.assertEqual([(d["depot"], d["shift"], d["positions"]) for d in compare["depots"]],
                         [("Harbor", "Morning", 2), ("Harbor", "Afternoon", 2)])
        reports.workbook(compare, "Depot Co")  # the Excel file builds with the filters listed


class BranchTests(unittest.TestCase):
    """Each branch has its own workspace; headquarters and admins see every branch."""

    setUp, tearDown = test_staff_app.StaffAppTests.setUp, test_staff_app.StaffAppTests.tearDown
    post, get, login, signup = test_staff_app.StaffAppTests.post, test_staff_app.StaffAppTests.get, test_staff_app.StaffAppTests.login, test_staff_app.StaffAppTests.signup

    def branch(self, name, **extra):
        answer = self.post(self.manager, "/api/branches", dict(action="save", name=name, **extra), self.manager_csrf)
        self.assertEqual(answer.status_code, 200, answer.json)
        return next(b for b in answer.json["branches"] if b["name"] == name)

    def as_branch(self, client, branch_id, path):
        return client.get(path, base_url=test_staff_app.ORIGIN, headers={"X-Rosterly-Branch": branch_id})

    def test_branches_keep_their_data_apart(self):
        la = self.branch("Los Angeles", area="Los Angeles, CA")
        sf = self.branch("San Francisco")
        self.assertTrue(la["hq"]) and self.assertFalse(sf["hq"])
        # Headquarters keeps the existing workspace; San Francisco starts empty.
        hq_people = len(self.as_branch(self.manager, la["id"], "/api/workspace").json["employees"])
        self.assertTrue(hq_people)
        sf_state = self.as_branch(self.manager, sf["id"], "/api/workspace").json
        self.assertEqual(sf_state["employees"], [])
        headers = {"X-Rosterly-Branch": sf["id"], "X-Rosterly-Request": "1", "Origin": test_staff_app.ORIGIN, "X-CSRF-Token": self.manager_csrf}
        made = self.manager.post("/api/action", json=dict(version=sf_state["version"], action="employee", data=person(1)),
                                 headers=headers, base_url=test_staff_app.ORIGIN)
        self.assertEqual(made.status_code, 200, made.json)
        self.assertEqual(len(self.as_branch(self.manager, la["id"], "/api/workspace").json["employees"]), hq_people)
        # A San Francisco manager sees only San Francisco, whatever branch they ask for.
        auth = self.app.extensions["auth"]
        uid = auth.create_user("Sam Lead", "sam@example.com", PASSWORD, "scheduler", company_id=self.company, level="L5")
        with self.app.extensions["registry"].connect() as db:
            db.execute("UPDATE users SET email_verified_at=1, must_change=0 WHERE id=?", (uid,))
            db.execute("UPDATE users SET employee_ref='ADM-1' WHERE role='admin'")
        moved = self.post(self.manager, "/api/users/branch", dict(id=uid, branch=sf["id"], confirm_id="ADM-1", confirm_password=PASSWORD), self.manager_csrf)
        self.assertEqual(moved.status_code, 200, moved.json)
        sam = self.app.test_client()
        self.login(sam, "sam@example.com")
        mine = self.get(sam, "/api/branches").json
        self.assertEqual(([b["name"] for b in mine["branches"]], mine["all_branches"]), (["San Francisco"], False))
        self.assertEqual(len(self.as_branch(sam, la["id"], "/api/workspace").json["employees"]), 1)
        self.assertEqual(self.as_branch(sam, la["id"], "/api/reports?start=%s&end=%s&branch=all" % (DAY, DAY)).json["summary"].get("branches_shown"), None)
        # Headquarters can see every branch together.
        both = self.as_branch(self.manager, la["id"], "/api/reports?start=%s&end=%s&branch=all" % (DAY, DAY)).json
        self.assertEqual(both["summary"]["branches_shown"], ["Los Angeles", "San Francisco"])
        self.assertTrue(all(r["branch"] == "Los Angeles" for r in both["days"]))
        # Headquarters can't be removed; another branch can.
        self.assertEqual(self.post(self.manager, "/api/branches", dict(action="remove", id=la["id"]), self.manager_csrf).status_code, 400)
        self.assertEqual(self.post(self.manager, "/api/branches", dict(action="remove", id=sf["id"]), self.manager_csrf).status_code, 200)
        self.assertEqual(self.get(sam, "/api/branches").json["branches"][0]["name"], "Los Angeles")

    def test_staff_sign_up_finds_their_branch(self):
        self.branch("Los Angeles")
        sf = self.branch("San Francisco")
        store = self.app.extensions["tenant_store"](self.company, sf["id"])
        state = store.read()
        store.update(state["version"], lambda s: s["employees"].append(dict(person(9), id="sf9", external_id="SF-9", email="ana@example.com")))
        phone = self.app.test_client()
        made = self.post(phone, "/api/auth/staff-signup", dict(first_name="Ana", last_name="Lee", email="ana@example.com",
                                                             company_ref="SF-9", password=PASSWORD))
        self.assertEqual(made.status_code, 201, made.json)
        with self.app.extensions["registry"].connect() as db:
            self.assertEqual(db.execute("SELECT branch FROM users WHERE email='ana@example.com'").fetchone()[0], sf["id"])


if __name__ == "__main__":
    unittest.main()


class EmployeeAppTests(unittest.TestCase):
    """Phone app for staff: time-off requests, team and leaders on duty."""

    setUp, tearDown = test_staff_app.StaffAppTests.setUp, test_staff_app.StaffAppTests.tearDown
    post, get, login, signup = test_staff_app.StaffAppTests.post, test_staff_app.StaffAppTests.get, test_staff_app.StaffAppTests.login, test_staff_app.StaffAppTests.signup

    def staff(self):
        phone = self.app.test_client()
        self.assertEqual(self.signup(phone, "M0", "nina@example.com").status_code, 201)
        return phone, self.login(phone, "nina@example.com")

    def test_time_off_request_is_approved_by_a_supervisor(self):
        phone, csrf = self.staff()
        sent = self.post(phone, "/api/me/time-off", dict(start="2030-02-01", end="2030-02-03", kind="Vacation", note="Family"), csrf)
        self.assertEqual(sent.status_code, 201, sent.json)
        again = self.post(phone, "/api/me/time-off", dict(start="2030-02-02", end="2030-02-02", kind="Personal"), csrf)
        self.assertEqual(again.status_code, 400)
        mine = self.get(phone, "/api/me").json
        self.assertEqual([r["status"] for r in mine["time_off"]["requests"]], ["pending"])
        self.assertIn("team", mine)
        self.assertIn("leaders", mine)
        self.assertEqual(mine["account"]["work_id"], "M0")
        # Staff cannot decide their own request.
        state = self.get(self.manager, "/api/workspace").json
        request_id = state["time_off_requests"][0]["id"]
        self.assertEqual(self.post(phone, "/api/action", dict(version=state["version"], action="time_off_decide",
                                                              data=dict(id=request_id, decision="approve")), csrf).status_code, 403)
        approved = self.post(self.manager, "/api/action", dict(version=state["version"], action="time_off_decide",
                                                               data=dict(id=request_id, decision="approve")), self.manager_csrf)
        self.assertEqual(approved.status_code, 200, approved.json)
        state = self.get(self.manager, "/api/workspace").json
        self.assertEqual(state["time_off_requests"][0]["status"], "approved")
        self.assertEqual((state["time_off"][0]["start"], state["time_off"][0]["end"]), ("2030-02-01", "2030-02-03"))
        mine = self.get(phone, "/api/me").json
        self.assertEqual(mine["time_off"]["approved"][0]["start"], "2030-02-01")

    def test_only_l5_l6_decide_and_staff_can_cancel(self):
        phone, csrf = self.staff()
        self.post(phone, "/api/me/time-off", dict(start="2030-03-01", kind="Sick"), csrf)
        with self.app.extensions["registry"].connect() as db:
            db.execute("UPDATE users SET role='scheduler', level='L4' WHERE email='mia@example.com'")
        state = self.get(self.manager, "/api/workspace").json
        request_id = state["time_off_requests"][0]["id"]
        lead = self.post(self.manager, "/api/action", dict(version=state["version"], action="time_off_decide",
                                                           data=dict(id=request_id, decision="decline")), self.manager_csrf)
        self.assertEqual(lead.status_code, 403)
        self.assertEqual(self.post(phone, "/api/me/time-off/cancel", dict(id=request_id), csrf).status_code, 200)
        state = self.get(self.manager, "/api/workspace").json
        self.assertEqual(state["time_off_requests"][0]["status"], "cancelled")
        self.assertEqual(self.post(phone, "/api/me/time-off/cancel", dict(id=request_id), csrf).status_code, 400)

    def test_people_accounts_lists_who_joined(self):
        self.staff()
        joined = self.get(self.manager, "/api/people/accounts").json["joined"]
        self.assertEqual(joined, ["m0"])

    def test_work_phone_and_email_are_checked_and_kept(self):
        state = self.get(self.manager, "/api/workspace").json
        person = dict(state["employees"][0])
        bad = self.post(self.manager, "/api/action", dict(version=state["version"], action="employee",
                                                          data=dict(person, work_phone="call me")), self.manager_csrf)
        self.assertEqual(bad.status_code, 400)
        ok = self.post(self.manager, "/api/action", dict(version=state["version"], action="employee",
                                                         data=dict(person, work_phone="(555) 010-2030", email="Sup@Example.com")), self.manager_csrf)
        self.assertEqual(ok.status_code, 200, ok.json)
        state = self.get(self.manager, "/api/workspace").json
        saved = next(e for e in state["employees"] if e["id"] == person["id"])
        self.assertEqual((saved["work_phone"], saved["email"]), ("(555) 010-2030", "sup@example.com"))


class CrewTests(unittest.TestCase):
    def test_team_and_leaders_on_duty(self):
        from datetime import datetime, timezone as tz
        from rosterly import timeclock

        def emp(i, level="", phone=""):
            return dict(id=i, name=i.title(), title="L1", skills=["L1"], level=level, work_phone=phone, active=True)
        state = dict(timezone="UTC", locations=[dict(id="d1", name="Harbor"), dict(id="d2", name="Bay")],
                     employees=[emp("me"), emp("b"), emp("sup", "L5", "555-010-2030"), emp("far"), emp("mgr", "L6"), emp("late")],
                     plans={"2030-01-07": dict(
                         shifts=[dict(id="s1", location="d1", role="L1", start="06:00", end="15:00", need=2, zone="Zone 1"),
                                 dict(id="s2", location="d1", role="L5", start="06:00", end="15:00", need=1),
                                 dict(id="s3", location="d2", role="L1", start="06:00", end="15:00", need=1),
                                 dict(id="s4", location="d2", role="L6", start="08:00", end="17:00", need=1),
                                 dict(id="s5", location="d1", role="L1", start="22:00", end="07:00", need=1)],
                         assignments={"s1:0": "me", "s1:1": "b", "s2:0": "sup", "s3:0": "far", "s4:0": "mgr", "s5:0": "late"})})
        work = dict(work_date="2030-01-07", location="d1", start_minute=360, end_minute=900)
        team, leaders = timeclock.crew(state, work, "me", datetime(2030, 1, 7, 10, tzinfo=tz.utc))
        self.assertEqual([t["name"] for t in team], ["B"])
        self.assertEqual([(l["name"], l["level"], l["on_now"], l["phone"]) for l in leaders],
                         [("Sup", "L5", True, "555-010-2030"), ("Mgr", "L6", True, "")])
        self.assertEqual(timeclock.crew(state, None, "me"), ([], []))


class SupervisorHandOffTests(unittest.TestCase):
    def test_leaders_follow_their_own_hours(self):
        from datetime import datetime, timezone as tz
        from rosterly import timeclock
        every = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

        def emp(i, level="", start="14:00", end="23:00", prefs=("d1",), **extra):
            return dict(id=i, name=i.title(), title="L1", skills=["L1"], level=level, days=every, start=start, end=end,
                        prefs=list(prefs), off=[], active=True, **extra)
        state = dict(timezone="UTC", locations=[dict(id="d1", name="Harbor")],
                     employees=[emp("me"), emp("day", "L5", "10:00", "18:00", work_phone="555-010-1111"),
                                emp("eve", "L5", "18:00", "02:00", prefs=["d2"]), emp("lead", "L4", "06:00", "14:00"), emp("away", "L4", "14:00", "23:00", prefs=["d2"])],
                     plans={"2030-01-07": dict(shifts=[dict(id="s1", location="d1", role="L1", start="14:00", end="23:00", need=1)],
                                               assignments={"s1:0": "me"})})
        work = dict(work_date="2030-01-07", location="d1", start_minute=840, end_minute=1380)
        at = lambda h: datetime(2030, 1, 7, h, tzinfo=tz.utc)
        _, leaders = timeclock.crew(state, work, "me", at(17))
        self.assertEqual([(l["name"], l["on_now"], l["upcoming"]) for l in leaders], [("Day", True, False), ("Eve", False, True)])
        _, leaders = timeclock.crew(state, work, "me", at(19))
        self.assertEqual([(l["name"], l["on_now"]) for l in leaders], [("Eve", True)])
        state["time_off"] = [dict(employee="eve", start="2030-01-07", end="2030-01-07")]
        _, leaders = timeclock.crew(state, work, "me", at(19))
        self.assertEqual(leaders, [])


class AuditLogTests(unittest.TestCase):
    """Admin audit log: plain-English lines, filters, paging and Excel export."""

    setUp, tearDown = test_staff_app.StaffAppTests.setUp, test_staff_app.StaffAppTests.tearDown
    post, get, login, signup = test_staff_app.StaffAppTests.post, test_staff_app.StaffAppTests.get, test_staff_app.StaffAppTests.login, test_staff_app.StaffAppTests.signup
    work_and_now, punch, employee = test_staff_app.StaffAppTests.work_and_now, test_staff_app.StaffAppTests.punch, test_staff_app.StaffAppTests.employee

    def act(self, action, data):
        state = self.get(self.manager, "/api/workspace").json
        response = self.post(self.manager, "/api/action", dict(version=state["version"], action=action, data=data),
                             self.manager_csrf)
        self.assertEqual(response.status_code, 200, response.json)
        return response

    def test_events_read_as_plain_english_with_who_and_type(self):
        state = self.get(self.manager, "/api/workspace").json
        person = dict(state["employees"][0])
        self.act("employee", dict(person, level="L3", work_phone="555 010 2030"))
        log = self.get(self.manager, "/api/audit").json
        self.assertIn("types", log)
        first = log["events"][0]
        self.assertEqual(first["who"], "Mia Manager")
        self.assertEqual(first["category"], "people")
        self.assertIn(person["name"], first["text"])
        self.assertIn("level", first["text"])
        signin = next(e for e in log["events"] if e["action"] == "signed_in")
        self.assertEqual(signin["category_label"], "Sign-ins & security")
        self.assertEqual(signin["text"], "Signed in")

    def test_time_off_decisions_and_time_card_edits_are_recorded(self):
        phone = self.app.test_client()
        self.assertEqual(self.signup(phone, "M0", "nina@example.com").status_code, 201)
        csrf = self.login(phone, "nina@example.com")
        self.post(phone, "/api/me/time-off", dict(start="2030-02-01", end="2030-02-03", kind="Vacation"), csrf)
        request_id = self.get(self.manager, "/api/workspace").json["time_off_requests"][0]["id"]
        self.act("time_off_decide", dict(id=request_id, decision="approve"))
        person, work, start = self.work_and_now()
        self.punch(person, "in", start + timedelta(minutes=20))
        report = self.get(self.manager, "/api/timecards?date=" + DAY).json
        punch_id = next(r for r in report["people"] if r["employee"] == person["id"])["punches"][0]["id"]
        self.post(self.manager, "/api/timecards/edit",
                  dict(date=DAY, change="move", id=punch_id, time="06:00", reason="Badge reader was down"), self.manager_csrf)
        timeoff = self.get(self.manager, "/api/audit?type=timeoff").json["events"]
        self.assertTrue(all(e["category"] == "timeoff" for e in timeoff))
        self.assertTrue(any(e["action"] == "time_off_request" and person["name"] in e["text"] for e in timeoff), timeoff)
        decided = next(e for e in timeoff if e["action"] == "time_off_decide")
        self.assertIn(person["name"], decided["text"])
        self.assertEqual(decided["who"], "Mia Manager")
        cards = self.get(self.manager, "/api/audit?type=timecards").json["events"]
        self.assertEqual(len(cards), 1)
        self.assertIn("Badge reader was down", cards[0]["text"])

    def test_filters_search_paging_and_export(self):
        state = self.get(self.manager, "/api/workspace").json
        for i in range(5):
            self.act("employee", dict(person(i), name=f"Audit Person {i}"))
        found = self.get(self.manager, "/api/audit?q=audit+person+3").json["events"]
        self.assertEqual(len(found), 1)
        self.assertIn("Audit Person 3", found[0]["text"])
        mine = self.get(self.manager, "/api/audit?who=system").json["events"]
        self.assertTrue(all(e["actor"] == "system" for e in mine))
        self.assertEqual(self.get(self.manager, "/api/audit?type=nope").status_code, 400)
        self.assertEqual(self.get(self.manager, "/api/audit?who=stranger").status_code, 400)
        future = self.get(self.manager, "/api/audit?from=2099-01-01").json["events"]
        self.assertEqual(future, [])
        first = self.get(self.manager, "/api/audit?limit=2").json
        self.assertEqual(len(first["events"]), 2)
        self.assertTrue(first["next"])
        second = self.get(self.manager, "/api/audit?limit=2&before=" + first["next"]).json
        self.assertFalse({(e["at"], e["text"]) for e in first["events"]} & {(e["at"], e["text"]) for e in second["events"]})
        self.assertLessEqual(second["events"][0]["at"], first["events"][-1]["at"])
        export = self.get(self.manager, "/api/audit/export?type=people")
        self.assertEqual(export.status_code, 200)
        from io import BytesIO
        from openpyxl import load_workbook
        sheet = load_workbook(BytesIO(export.data)).active
        text = " ".join(str(c.value) for row in sheet.iter_rows() for c in row if c.value)
        self.assertIn("Audit Person 4", text)
        self.assertNotIn("Signed in", text)
        log = self.get(self.manager, "/api/audit?type=access").json["events"]
        self.assertTrue(any(e["action"] == "audit_exported" for e in log))

    def test_only_admin_sees_the_audit_log(self):
        with self.app.extensions["registry"].connect() as db:
            db.execute("UPDATE users SET role='scheduler', level='L6' WHERE email='mia@example.com'")
        self.assertEqual(self.get(self.manager, "/api/audit").status_code, 403)
        self.assertEqual(self.get(self.manager, "/api/audit/export").status_code, 403)


class ConfirmIdentityTests(unittest.TestCase):
    """Every access change needs the admin's own Company ID and password."""

    setUp, tearDown = test_staff_app.StaffAppTests.setUp, test_staff_app.StaffAppTests.tearDown
    post, get, login, signup = test_staff_app.StaffAppTests.post, test_staff_app.StaffAppTests.get, test_staff_app.StaffAppTests.login, test_staff_app.StaffAppTests.signup

    def target(self):
        phone = self.app.test_client()
        self.assertEqual(self.signup(phone, "M0", "nina@example.com").status_code, 201)
        return next(u for u in self.get(self.manager, "/api/users").json["users"] if u["email"] == "nina@example.com")

    def change(self, **extra):
        return self.post(self.manager, "/api/users/access",
                         dict(id=self.nina["id"], role="staff", active=True, level="L2", **extra), self.manager_csrf)

    def test_admin_links_company_id_then_every_change_needs_id_and_password(self):
        self.nina = self.target()
        refs = [e["external_id"] for e in self.store.read()["employees"]]
        # No Company ID linked yet.
        self.assertIn("Link your own Company ID", self.change(confirm_id="M1", confirm_password=PASSWORD).json["error"])
        bad = self.post(self.manager, "/api/account/company-id", dict(work_id="NOPE-404", password=PASSWORD), self.manager_csrf)
        self.assertIn("not on your employee list", bad.json["error"])
        taken = self.post(self.manager, "/api/account/company-id", dict(work_id="m0", password=PASSWORD), self.manager_csrf)
        self.assertEqual(taken.status_code, 400)  # M0 belongs to Nina (her email is on that People row)
        wrong = self.post(self.manager, "/api/account/company-id", dict(work_id=refs[1], password="wrong password!"), self.manager_csrf)
        self.assertEqual(wrong.status_code, 400)
        linked = self.post(self.manager, "/api/account/company-id", dict(work_id=refs[1].lower(), password=PASSWORD), self.manager_csrf)
        self.assertEqual(linked.status_code, 200, linked.json)
        self.assertEqual(linked.json["employee_ref"], refs[1])
        # Missing or wrong details are refused; right ones work, and are needed again next time.
        self.assertEqual(self.change().status_code, 400)
        self.assertEqual(self.change(confirm_id=refs[1], confirm_password="not my password").status_code, 400)
        self.assertEqual(self.change(confirm_id=refs[0], confirm_password=PASSWORD).status_code, 400)
        self.assertEqual(self.change(confirm_id=refs[1], confirm_password=PASSWORD).status_code, 200)
        self.assertEqual(self.change().status_code, 400)
        reset = self.post(self.manager, "/api/users/reset", dict(id=self.nina["id"], password="a new temporary passphrase"), self.manager_csrf)
        self.assertEqual(reset.status_code, 400)
        log = self.get(self.manager, "/api/audit?type=signin").json["events"]
        self.assertTrue(any(e["action"] == "identity_check_failed" and "change access" in e["text"] for e in log))
        self.assertTrue(any(e["action"] == "identity_confirmed" for e in log))
        self.assertTrue(any(e["action"] == "company_id_linked" for e in log))

    def test_five_wrong_tries_lock_access_changes(self):
        self.nina = self.target()
        ref = self.store.read()["employees"][1]["external_id"]
        self.post(self.manager, "/api/account/company-id", dict(work_id=ref, password=PASSWORD), self.manager_csrf)
        for _ in range(5):
            self.assertEqual(self.change(confirm_id=ref, confirm_password="wrong guess 123").status_code, 400)
        locked = self.change(confirm_id=ref, confirm_password=PASSWORD)
        self.assertEqual(locked.status_code, 429)
        self.assertIn("15 minutes", locked.json["error"])


class ExtraVerificationTests(unittest.TestCase):
    """Advanced options: email, text message or authenticator app code on every access change."""

    setUp, tearDown = test_staff_app.StaffAppTests.setUp, test_staff_app.StaffAppTests.tearDown
    post, get, login, signup = test_staff_app.StaffAppTests.post, test_staff_app.StaffAppTests.get, test_staff_app.StaffAppTests.login, test_staff_app.StaffAppTests.signup

    def ready(self):
        phone = self.app.test_client()
        self.signup(phone, "M0", "nina@example.com")
        self.nina = next(u for u in self.get(self.manager, "/api/users").json["users"] if u["email"] == "nina@example.com")
        self.ref = self.store.read()["employees"][1]["external_id"]
        self.post(self.manager, "/api/account/company-id", dict(work_id=self.ref, password=PASSWORD), self.manager_csrf)
        self.me = dict(confirm_id=self.ref, confirm_password=PASSWORD)

    def change(self, **extra):
        return self.post(self.manager, "/api/users/access",
                         dict(id=self.nina["id"], role="staff", active=True, level="L2", **self.me, **extra), self.manager_csrf)

    def test_authenticator_app_qr_and_codes(self):
        from rosterly import second_factor as sf
        self.ready()
        self.assertEqual(self.get(self.manager, "/api/account/second-factor").json["label"], "Off")
        start = self.post(self.manager, "/api/account/second-factor/start", dict(method="totp", **self.me), self.manager_csrf).json
        self.assertTrue(start["uri"].startswith("otpauth://totp/"))
        self.assertIn("<svg", start["qr"])
        self.assertEqual(self.post(self.manager, "/api/account/second-factor/finish", dict(code="000000"), self.manager_csrf).status_code, 400)
        done = self.post(self.manager, "/api/account/second-factor/finish", dict(code=sf.totp(start["secret"])), self.manager_csrf)
        self.assertEqual(done.status_code, 200, done.json)
        self.assertEqual(self.get(self.manager, "/api/account/second-factor").json["method"], "totp")
        self.assertIn("authenticator app", self.change().json["error"])
        self.assertEqual(self.change(confirm_code="123 456" if sf.totp(start["secret"]) != "123456" else "654321").status_code, 400)
        self.assertEqual(self.change(confirm_code=sf.totp(start["secret"])).status_code, 200)
        # Turning it off needs the code too.
        self.assertEqual(self.post(self.manager, "/api/account/second-factor/off", self.me, self.manager_csrf).status_code, 400)
        off = self.post(self.manager, "/api/account/second-factor/off", dict(confirm_code=sf.totp(start["secret"]), **self.me), self.manager_csrf)
        self.assertEqual(off.status_code, 200)
        self.assertEqual(self.change().status_code, 200)
        log = self.get(self.manager, "/api/audit?type=signin").json["events"]
        self.assertTrue(any("authenticator app" in e["text"] for e in log if e["action"] == "second_factor_on"))

    def test_email_and_text_codes_work_once_and_expire_after_wrong_tries(self):
        self.ready()
        start = self.post(self.manager, "/api/account/second-factor/start", dict(method="sms", phone="213 555 0147", **self.me), self.manager_csrf).json
        self.assertEqual(len(start["trial_code"]), 6)  # local trial shows the code instead of texting it
        self.assertEqual(self.post(self.manager, "/api/account/second-factor/finish", dict(code=start["trial_code"]), self.manager_csrf).status_code, 200)
        status = self.get(self.manager, "/api/account/second-factor").json
        self.assertEqual((status["method"], status["destination"]), ("sms", "•••-•••-0147"))
        self.assertEqual(self.post(self.manager, "/api/account/second-factor/send", {}, self.manager_csrf).status_code, 200)
        too_soon = self.post(self.manager, "/api/account/second-factor/send", {}, self.manager_csrf)
        self.assertEqual(too_soon.status_code, 429)
        with self.app.extensions["registry"].connect() as db:
            db.execute("UPDATE factor_codes SET sent_at=sent_at-60")
        code = self.post(self.manager, "/api/account/second-factor/send", {}, self.manager_csrf).json["trial_code"]
        self.assertEqual(self.change(confirm_code=code).status_code, 200)
        self.assertEqual(self.change(confirm_code=code).status_code, 400)  # used once
        # Switch to email.
        with self.app.extensions["registry"].connect() as db:
            db.execute("UPDATE factor_codes SET sent_at=sent_at-60")
        again = self.post(self.manager, "/api/account/second-factor/send", {}, self.manager_csrf).json["trial_code"]
        email = self.post(self.manager, "/api/account/second-factor/start", dict(method="email", confirm_code=again, **self.me), self.manager_csrf)
        self.assertEqual(email.status_code, 200, email.json)
        self.assertEqual(self.post(self.manager, "/api/account/second-factor/finish", dict(code=email.json["trial_code"]), self.manager_csrf).status_code, 200)
        self.assertEqual(self.get(self.manager, "/api/account/second-factor").json["method"], "email")

    def test_bad_phone_and_method_are_refused(self):
        self.ready()
        self.assertEqual(self.post(self.manager, "/api/account/second-factor/start", dict(method="sms", phone="12", **self.me), self.manager_csrf).status_code, 400)
        self.assertEqual(self.post(self.manager, "/api/account/second-factor/start", dict(method="pigeon", **self.me), self.manager_csrf).status_code, 400)


class SecondFactorUnitTests(unittest.TestCase):
    def test_totp_matches_rfc_6238_and_qr_builds(self):
        import base64
        from rosterly import second_factor as sf
        secret = base64.b32encode(b"12345678901234567890").decode()
        self.assertEqual(sf.totp(secret, at=59), "287082")
        self.assertEqual(sf.totp(secret, at=1111111109), "081804")
        self.assertTrue(sf.check_totp(secret, "287 082", at=59))
        matrix = sf.qr_matrix(sf.otpauth_uri(sf.new_secret(), "someone@example.com"))
        self.assertEqual(len(matrix) % 4, 1)
        self.assertEqual(sf.normalize_phone("(213) 555-0147"), "+12135550147")


class PeopleContactForCodesTests(unittest.TestCase):
    """The admin's People row (company email, work phone) backs the Company ID link and text codes."""

    setUp, tearDown = test_staff_app.StaffAppTests.setUp, test_staff_app.StaffAppTests.tearDown
    post, get, login = test_staff_app.StaffAppTests.post, test_staff_app.StaffAppTests.get, test_staff_app.StaffAppTests.login

    def set_contact(self, index, **fields):
        version = self.store.read()["version"]
        self.store.update(version, lambda s: s["employees"][index].update(fields))
        return self.store.read()["employees"][index]["external_id"]

    def test_people_email_must_match_and_work_phone_is_used_for_texts(self):
        other = self.set_contact(1, email="someone.else@example.com")
        refused = self.post(self.manager, "/api/account/company-id", dict(work_id=other, password=PASSWORD), self.manager_csrf)
        self.assertIn("does not match your sign-in email", refused.json["error"])
        mine = self.set_contact(2, email="MIA@example.com", work_phone="(213) 555-0199")
        self.assertEqual(self.post(self.manager, "/api/account/company-id", dict(work_id=mine, password=PASSWORD), self.manager_csrf).status_code, 200)
        status = self.get(self.manager, "/api/account/second-factor").json
        self.assertEqual(status["people_phone"], "(213) 555-0199")
        start = self.post(self.manager, "/api/account/second-factor/start",
                          dict(method="sms", confirm_id=mine, confirm_password=PASSWORD), self.manager_csrf)
        self.assertEqual(start.status_code, 200, start.json)
        self.post(self.manager, "/api/account/second-factor/finish", dict(code=start.json["trial_code"]), self.manager_csrf)
        self.assertEqual(self.get(self.manager, "/api/account/second-factor").json["destination"], "•••-•••-0199")



class SignupEmailMatchTests(unittest.TestCase):
    """First-time sign-up: Company ID and work email must match the same People row."""

    setUp, tearDown = test_staff_app.StaffAppTests.setUp, test_staff_app.StaffAppTests.tearDown
    post, get, login = test_staff_app.StaffAppTests.post, test_staff_app.StaffAppTests.get, test_staff_app.StaffAppTests.login

    def join(self, ref, email):
        return self.post(self.app.test_client(), "/api/auth/staff-signup",
                         dict(first_name="Ana", last_name="Lee", email=email, company_ref=ref, password=PASSWORD))

    def test_email_must_be_on_people_for_that_company_id(self):
        no_email = self.join("M0", "ana@example.com")
        self.assertEqual(no_email.status_code, 404)
        self.assertIn("isn't on the employee list yet", no_email.json["error"])
        version = self.store.read()["version"]
        self.store.update(version, lambda s: next(e for e in s["employees"] if e["external_id"] == "M0").update(email="ana.lee@example.com"))
        wrong = self.join("M0", "ana@example.com")
        self.assertEqual(wrong.status_code, 404)
        self.assertIn("Email not found", wrong.json["error"])
        self.assertEqual(self.join("M0", "Ana.Lee@example.com").status_code, 201)


class WelcomeInviteTests(unittest.TestCase):
    """People: Invite per row -> Invitation sent -> Signed up."""

    setUp, tearDown = test_staff_app.StaffAppTests.setUp, test_staff_app.StaffAppTests.tearDown
    post, get, login, signup = test_staff_app.StaffAppTests.post, test_staff_app.StaffAppTests.get, test_staff_app.StaffAppTests.login, test_staff_app.StaffAppTests.signup

    def test_invite_then_sign_up(self):
        state = self.get(self.manager, "/api/workspace").json
        nina = next(e for e in state["employees"] if e["external_id"] == "M0")
        no_email = self.post(self.manager, "/api/people/invite", dict(id=nina["id"]), self.manager_csrf)
        self.assertIn("company email", no_email.json["error"])
        version = self.store.read()["version"]
        self.store.update(version, lambda s: next(e for e in s["employees"] if e["external_id"] == "M0").update(email="nina@example.com"))
        sent = self.post(self.manager, "/api/people/invite", dict(id=nina["id"]), self.manager_csrf)
        self.assertEqual(sent.status_code, 200, sent.json)
        self.assertTrue(sent.json["trial"])
        self.assertTrue(sent.json["message"]["subject"].startswith("Welcome to the "))
        self.assertIn("#join=" + self.company + "&id=M0", sent.json["message"]["link"])
        self.assertIn(nina["id"], self.get(self.manager, "/api/workspace").json["invites"])
        again = self.post(self.manager, "/api/people/invite", dict(id=nina["id"]), self.manager_csrf)
        self.assertEqual(again.status_code, 429)
        log = self.get(self.manager, "/api/audit?type=people").json["events"]
        self.assertTrue(any(e["action"] == "invite_sent" and "Welcome invite sent to " + nina["name"] in e["text"] for e in log))
        phone = self.app.test_client()
        self.assertEqual(self.signup(phone, "M0", "nina@example.com").status_code, 201)
        self.assertIn("m0", self.get(self.manager, "/api/people/accounts").json["joined"])
        with self.app.extensions["registry"].connect() as db:
            db.execute("DELETE FROM login_attempts")
        state = self.store.read()
        self.store.update(state["version"], lambda s: s["invites"][nina["id"]].update(ts=0))
        done = self.post(self.manager, "/api/people/invite", dict(id=nina["id"]), self.manager_csrf)
        self.assertIn("already signed up", done.json["error"])

    def test_viewer_cannot_send_and_manual_add_takes_company_id(self):
        state = self.get(self.manager, "/api/workspace").json
        made = self.post(self.manager, "/api/action", dict(version=state["version"], action="employee",
                                                           data=dict(person(7), external_id="NEW-7", email="new7@example.com")), self.manager_csrf)
        self.assertEqual(made.status_code, 200, made.json)
        added = next(e for e in made.json["employees"] if e.get("external_id") == "NEW-7")
        dup = self.post(self.manager, "/api/action", dict(version=made.json["version"], action="employee",
                                                          data=dict(person(8), external_id="new-7")), self.manager_csrf)
        self.assertIn("already belongs", dup.json["error"])
        with self.app.extensions["registry"].connect() as db:
            db.execute("UPDATE users SET role='viewer' WHERE email='mia@example.com'")
        self.assertEqual(self.post(self.manager, "/api/people/invite", dict(id=added["id"]), self.manager_csrf).status_code, 403)


class AddToBranchTests(unittest.TestCase):
    """Add employee: choose the branch they were hired at."""

    setUp, tearDown = test_staff_app.StaffAppTests.setUp, test_staff_app.StaffAppTests.tearDown
    post, get, login = test_staff_app.StaffAppTests.post, test_staff_app.StaffAppTests.get, test_staff_app.StaffAppTests.login
    branch, as_branch = BranchTests.branch, BranchTests.as_branch

    def test_add_into_another_branch_with_unique_company_id(self):
        la = self.branch("Los Angeles")
        sf = self.branch("San Francisco")
        before = len(self.as_branch(self.manager, sf["id"], "/api/workspace").json["employees"])
        made = self.post(self.manager, "/api/people/add",
                         dict(branch=sf["id"], employee=dict(person(3), name="Ana Lee", external_id="SF-100", email="ana@example.com")),
                         self.manager_csrf)
        self.assertEqual(made.status_code, 201, made.json)
        self.assertEqual(made.json["branch"], "San Francisco")
        sf_people = self.as_branch(self.manager, sf["id"], "/api/workspace").json["employees"]
        self.assertEqual(len(sf_people), before + 1)
        self.assertNotIn("SF-100", [e.get("external_id") for e in self.as_branch(self.manager, la["id"], "/api/workspace").json["employees"]])
        # The same Company ID can't be reused in any branch.
        dup = self.post(self.manager, "/api/people/add",
                        dict(branch=la["id"], employee=dict(person(4), name="Other", external_id="sf-100")), self.manager_csrf)
        self.assertIn("already belongs to Ana Lee", dup.json["error"])
        self.assertEqual(self.post(self.manager, "/api/people/add", dict(branch="nope", employee=person(5)), self.manager_csrf).status_code, 400)
        log = self.get(self.manager, "/api/audit?q=San+Francisco").json["events"]
        self.assertTrue(any("Employee added to San Francisco branch: Ana Lee" in e["text"] for e in log))


class BranchPickerAccessTests(unittest.TestCase):
    """Only the admin and people the admin authorizes get the Branch picker."""

    setUp, tearDown = test_staff_app.StaffAppTests.setUp, test_staff_app.StaffAppTests.tearDown
    post, get, login = test_staff_app.StaffAppTests.post, test_staff_app.StaffAppTests.get, test_staff_app.StaffAppTests.login
    branch, as_branch = BranchTests.branch, BranchTests.as_branch

    def test_hq_supervisor_sees_only_own_branch_until_authorized(self):
        la = self.branch("Los Angeles")
        sf = self.branch("San Francisco")
        auth = self.app.extensions["auth"]
        uid = auth.create_user("Sue Visor", "sue@example.com", PASSWORD, "scheduler", company_id=self.company, level="L6")
        with self.app.extensions["registry"].connect() as db:
            db.execute("UPDATE users SET email_verified_at=1, must_change=0 WHERE id=?", (uid,))
            db.execute("UPDATE users SET employee_ref='ADM-1' WHERE role='admin'")
        sue = self.app.test_client()
        self.login(sue, "sue@example.com")
        mine = self.get(sue, "/api/branches").json
        self.assertEqual([b["name"] for b in mine["branches"]], ["Los Angeles"])  # HQ, but no picker
        self.assertFalse(mine["all_branches"])
        self.assertEqual(self.as_branch(sue, sf["id"], "/api/branches").json["current"], la["id"])
        me = dict(confirm_id="ADM-1", confirm_password=PASSWORD)
        grant = self.post(self.manager, "/api/users/access",
                          dict(id=uid, role="scheduler", active=True, level="L6", all_branches=True, **me), self.manager_csrf)
        self.assertEqual(grant.status_code, 200, grant.json)
        self.assertTrue(next(u for u in grant.json["users"] if u["id"] == uid)["all_branches"])
        self.login(sue, "sue@example.com")
        mine = self.get(sue, "/api/branches").json
        self.assertEqual(len(mine["branches"]), 2)
        self.assertTrue(mine["all_branches"])
        self.assertEqual(self.as_branch(sue, sf["id"], "/api/branches").json["current"], sf["id"])
        log = self.get(self.manager, "/api/audit?type=access").json["events"]
        self.assertTrue(any("sees all branches" in e["text"] for e in log))
        # Admin always sees every branch.
        self.assertEqual(len(self.get(self.manager, "/api/branches").json["branches"]), 2)


class OnboardingAccessTests(unittest.TestCase):
    """Access is decided when the admin adds the employee: role (level) and branch."""

    setUp, tearDown = test_staff_app.StaffAppTests.setUp, test_staff_app.StaffAppTests.tearDown
    post, get, login = test_staff_app.StaffAppTests.post, test_staff_app.StaffAppTests.get, test_staff_app.StaffAppTests.login
    branch, as_branch = BranchTests.branch, BranchTests.as_branch
    me = dict(confirm_id="ADM-1", confirm_password=PASSWORD)

    def add(self, branch, i, ref, email, level, **extra):
        return self.post(self.manager, "/api/people/add",
                         dict(branch=branch["id"], employee=dict(person(i), name=f"P {ref}", external_id=ref, email=email,
                                                                 level=level, **extra), **self.me), self.manager_csrf)

    def join(self, ref, email):
        phone = self.app.test_client()
        made = self.post(phone, "/api/auth/staff-signup", dict(work_id=ref, email=email, password=PASSWORD))
        self.assertEqual(made.status_code, 201, made.json)
        self.login(phone, email)
        return phone, next(u for u in self.get(self.manager, "/api/users").json["users"] if u["email"] == email)

    def test_level_and_branch_decide_access_on_sign_up(self):
        la = self.branch("Los Angeles")  # headquarters
        sf = self.branch("San Francisco")
        with self.app.extensions["registry"].connect() as db:
            db.execute("UPDATE users SET employee_ref='ADM-1' WHERE role='admin'")
        # Manager levels need the admin's ID and password when added.
        bare = self.post(self.manager, "/api/people/add",
                         dict(branch=sf["id"], employee=dict(person(1), name="X", external_id="X1", level="L5")), self.manager_csrf)
        self.assertEqual(bare.status_code, 400)
        self.assertEqual(self.add(sf, 1, "SF-5", "sf5@example.com", "L5", all_branches=True).status_code, 201)
        self.assertEqual(self.add(la, 2, "HQ-6", "hq6@example.com", "L6", all_branches=True).status_code, 201)
        self.assertEqual(self.add(la, 3, "HQ-5", "hq5@example.com", "L5").status_code, 201)
        self.assertEqual(self.add(sf, 4, "SF-1", "sf1@example.com", "L1").status_code, 201)
        # Branch supervisor: manager access straight away, own branch only (all_branches ignored outside HQ).
        phone, user = self.join("SF-5", "sf5@example.com")
        self.assertEqual((user["role"], user["level"], user["requested_level"], user["all_branches"]), ("scheduler", "L5", None, False))
        self.assertEqual([b["name"] for b in self.get(phone, "/api/branches").json["branches"]], ["San Francisco"])
        # HQ leader marked for all branches: Branch picker.
        phone, user = self.join("HQ-6", "hq6@example.com")
        self.assertEqual((user["role"], user["all_branches"]), ("scheduler", True))
        self.assertEqual(len(self.get(phone, "/api/branches").json["branches"]), 2)
        # HQ supervisor not marked: only the HQ branch.
        phone, user = self.join("HQ-5", "hq5@example.com")
        self.assertEqual((user["role"], user["all_branches"]), ("scheduler", False))
        self.assertEqual(len(self.get(phone, "/api/branches").json["branches"]), 1)
        # L1: phone app.
        _, user = self.join("SF-1", "sf1@example.com")
        self.assertEqual((user["role"], user["level"]), ("staff", "L1"))
        log = self.get(self.manager, "/api/audit?q=manager+access+from+the+employee+list").json["events"]
        self.assertTrue(any("all branches" in e["text"] for e in log))

    def leader(self, name, email, level, ref, branch=None):
        auth = self.app.extensions["auth"]
        uid = auth.create_user(name, email, PASSWORD, "scheduler", company_id=self.company, level=level)
        with self.app.extensions["registry"].connect() as db:
            db.execute("UPDATE users SET email_verified_at=1, must_change=0, employee_ref=?, branch=? WHERE id=?", (ref, branch, uid))
        client = self.app.test_client()
        return client, self.login(client, email)

    def test_only_seniors_onboard_l5_and_l6(self):
        la = self.branch("Los Angeles")  # headquarters
        sf = self.branch("San Francisco")
        def add(client, csrf, branch, ref, level, ident, **extra):
            return self.post(client, "/api/people/add", dict(
                branch=branch["id"], confirm_id=ident, confirm_password=PASSWORD,
                employee=dict(person(9), name=f"P {ref}", external_id=ref, email=f"{ref.lower()}@example.com", level=level, **extra)), csrf)
        # A supervisor (L5) is part of the hiring team: L1-L4 only, and L4 still needs approval.
        lou, lou_csrf = self.leader("Lou Five", "lou@example.com", "L5", "LOU-5")
        self.assertEqual(add(lou, lou_csrf, la, "X-5", "L5", "LOU-5").status_code, 403)
        self.assertEqual(add(lou, lou_csrf, la, "X-4", "L4", "LOU-5").status_code, 201)
        _, user = self.join("X-4", "x-4@example.com")
        self.assertEqual((user["role"], user["requested_level"]), ("staff", "L4"))
        # HQ senior (L6) without all-branch access: onboards L5 straight to manager access, own scope.
        lee, lee_csrf = self.leader("Lee Six", "lee@example.com", "L6", "LEE-6")
        self.assertEqual(add(lee, lee_csrf, la, "H-5", "L5", "LEE-6", all_branches=True).status_code, 201)
        _, user = self.join("H-5", "h-5@example.com")
        self.assertEqual((user["role"], user["level"], user["all_branches"]), ("scheduler", "L5", False))
        # Branch senior manager: own branch only.
        sam, sam_csrf = self.leader("Sam Six", "sam@example.com", "L6", "SAM-6", branch=sf["id"])
        self.assertEqual(add(sam, sam_csrf, la, "S-9", "L5", "SAM-6").status_code, 400)
        self.assertEqual(add(sam, sam_csrf, sf, "S-6", "L6", "SAM-6").status_code, 201)
        _, user = self.join("S-6", "s-6@example.com")
        self.assertEqual((user["role"], user["level"]), ("scheduler", "L6"))
        self.assertEqual([b["name"] for b in self.get(_, "/api/branches").json["branches"]], ["San Francisco"])
        # HQ senior who oversees all branches can hand out all-branch access.
        with self.app.extensions["registry"].connect() as db:
            db.execute("UPDATE users SET all_branches=1 WHERE email='lee@example.com'")
        lee, lee_csrf = self.app.test_client(), None
        lee_csrf = self.login(lee, "lee@example.com")
        self.assertEqual(add(lee, lee_csrf, la, "H-6", "L6", "LEE-6", all_branches=True).status_code, 201)
        _, user = self.join("H-6", "h-6@example.com")
        self.assertTrue(user["all_branches"])


class SalariedNoBreaksTests(unittest.TestCase):
    """L4-L6 and others on a fixed salary get no break schedule, break checks or break flags."""

    def test_default_and_override(self):
        from rosterly.time_windows import salaried
        self.assertTrue(salaried({"level": "L5"}))
        self.assertFalse(salaried({"level": "L2"}))
        self.assertTrue(salaried({"level": "L3", "salaried": True}))
        self.assertFalse(salaried({"level": "L4", "salaried": False}))

    def test_salaried_person_gets_no_breaks_or_break_checks(self):
        from test_shift_approval import two_shift_day
        from rosterly.compliance import check_day
        state = two_shift_day()
        plan = state["plans"][DAY]
        who = next(iter(plan["assignments"].values()))
        self.assertTrue(any(b["employee"] == who for b in plan["coverage"]["breaks"]))
        record = next(e for e in state["employees"] if e["id"] == who)
        change(state, "employee", dict(record, salaried=True))
        self.assertIs(next(e for e in state["employees"] if e["id"] == who)["salaried"], True)
        change(state, "generate", dict(date=DAY))
        plan = state["plans"][DAY]
        if who in plan["assignments"].values():
            self.assertFalse([b for b in plan["coverage"]["breaks"] if b["employee"] == who])
        plan["coverage"]["breaks"] = []
        self.assertFalse([i for i in check_day(state, DAY, plan) if i["employee"] == who])
        # Clearing the choice falls back to the level default.
        change(state, "employee", dict(next(e for e in state["employees"] if e["id"] == who), salaried=None))
        self.assertNotIn("salaried", next(e for e in state["employees"] if e["id"] == who))
