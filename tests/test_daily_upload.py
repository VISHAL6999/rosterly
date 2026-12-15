"""Daily re-upload: the same files become the current roster without errors."""

import unittest
from rosterly.imports import prepare_import
from rosterly.service import change
from rosterly.scheduler import slots_for
from test_batch_import import blank

DAY = "2026-12-11"
LOCATIONS = (
    "Location,Depot Type,Number of Zones,Number of L1,Number L2,VC,Tech Runner,Vehicle Operators\n"
    "Harbor Depot,RO,2,1,1,1,0,0\n"
    "Central Tech Depot,RO + Tech,2,1,1,0,1,0\n"
)
HEAD = "employee_id,Name,Role,Days,Start,End,Preferred Location 1\n"


def person(i, role, depot):
    return f"E{i},Person {i},{role},Mon;Tue;Wed;Thu;Fri;Sat;Sun,14:00,23:00,{depot}\n"


EMPLOYEES = HEAD + "".join([
    person(1, "L1", "Harbor Depot"), person(2, "L2 FDS", "Harbor Depot"),
    person(3, "Vehicle Cleaner", "Harbor Depot"), person(4, "L1", "Central Tech Depot"),
    person(5, "L2 FDS", "Central Tech Depot"), person(6, "L1", "Central Tech Depot"),
])


def upload(state, locations=LOCATIONS, employees=EMPLOYEES, replace=True, shifts="custom"):
    files = []
    if locations is not None:
        files.append(dict(name="locations.csv", kind="locations", content=locations,
                          replace=replace, staffing_shifts=shifts,
                          staffing_start="14:00", staffing_end="23:00"))
    if employees is not None:
        files.append(dict(name="employees.csv", kind="employees", content=employees, replace=replace))
    return prepare_import(state, files)


class DailyUploadTests(unittest.TestCase):
    def test_same_files_every_day_update_in_place(self):
        first, _ = upload(blank(), replace=False)
        with self.assertRaises(Exception):  # the old add-only behaviour still refuses duplicates
            upload(first, replace=False)
        second, summary = upload(first)
        self.assertEqual(summary["employees_updated"], 6)
        self.assertEqual(summary["employees_removed"], 0)
        self.assertEqual(summary["locations_updated"], 2)
        self.assertEqual({l["id"] for l in second["locations"]}, {l["id"] for l in first["locations"]})
        self.assertEqual({e["id"] for e in second["employees"]}, {e["id"] for e in first["employees"]})
        self.assertEqual(len(second["shifts"]), len(first["shifts"]))
        valid = {l["id"] for l in second["locations"]}
        self.assertTrue(all(s["location"] in valid for s in second["shifts"]))
        self.assertTrue(all(set(e["prefs"]) <= valid for e in second["employees"]))

    def test_minor_changes_and_missing_rows(self):
        first, _ = upload(blank(), replace=False)
        change(first, "generate", dict(date=DAY))
        change(first, "approve", dict(date=DAY, accept_gaps=True))
        ids = {e["external_id"]: e["id"] for e in first["employees"]}
        changed = LOCATIONS.replace("Harbor Depot,RO,2,1,1,1,0,0", "Harbor Depot,RO,3,2,1,1,0,0")
        changed = changed.replace("Central Tech Depot,RO + Tech,2,1,1,0,1,0\n", "")
        people = (EMPLOYEES.replace(person(6, "L1", "Central Tech Depot"), "")
                  .replace(person(4, "L1", "Central Tech Depot"), person(4, "L1", "Harbor Depot"))
                  .replace(person(5, "L2 FDS", "Central Tech Depot"), person(5, "L2 FDS", "Harbor Depot"))
                  + person(7, "L1", "Harbor Depot"))
        updated, summary = upload(first, changed, people)
        self.assertEqual(summary["locations_removed"], 1)
        self.assertEqual(summary["employees_removed"], 1)
        self.assertEqual(summary["employees_updated"], 5)
        self.assertEqual([l["name"] for l in updated["locations"]], ["Harbor Depot"])
        self.assertEqual(sum(s["need"] for s in updated["shifts"]), 4)
        by_external = {e["external_id"]: e for e in updated["employees"]}
        self.assertEqual(by_external["E1"]["id"], ids["E1"])
        self.assertNotIn("E6", by_external)
        self.assertIn("E7", by_external)
        # Approved history is untouched.
        self.assertEqual(updated["plans"][DAY]["status"], "approved")
        change(updated, "generate", dict(date="2026-12-12"))
        self.assertEqual(len(updated["plans"]["2026-12-12"]["assignments"]), 4)

    def test_only_employees_uploaded_keeps_locations(self):
        first, _ = upload(blank(), replace=False)
        updated, summary = upload(first, locations=None, employees=HEAD + person(1, "L1", "Harbor Depot"))
        self.assertEqual(len(updated["locations"]), 2)
        self.assertEqual(len(updated["shifts"]), len(first["shifts"]))
        self.assertEqual(len(updated["employees"]), 1)
        self.assertEqual(summary["employees_removed"], 5)


if __name__ == "__main__":
    unittest.main()


def shift_people(start, end, prefix, count_l1=1, count_l2=1, depot="Harbor Depot"):
    rows = [f"{prefix}{i},{prefix} L1 {i},L1,Mon;Tue;Wed;Thu;Fri;Sat;Sun,{start},{end},{depot}\n" for i in range(count_l1)]
    rows += [f"{prefix}F{i},{prefix} FDS {i},L2 FDS,Mon;Tue;Wed;Thu;Fri;Sat;Sun,{start},{end},{depot}\n" for i in range(count_l2)]
    return HEAD + "".join(rows)


def shift_upload(state, locations, employees, replace=True):
    files = [dict(name="locations.csv", kind="locations", content=locations, replace=replace,
                  staffing_shifts="auto"),
             dict(name="employees.csv", kind="employees", content=employees, replace=replace)]
    return prepare_import(state, files)


ONE_DEPOT = ("Location,Depot Type,Number of Zones,Number of L1,Number L2,VC,Tech Runner,Vehicle Operators\n"
             "Harbor Depot,RO,{z},{l1},{l2},0,0,0\n")


class ShiftUploadTests(unittest.TestCase):
    def test_each_upload_staffs_only_its_shift_and_keeps_the_others(self):
        state, summary = shift_upload(blank(), ONE_DEPOT.format(z=3, l1=2, l2=1),
                                      shift_people("06:00", "15:00", "M", 2, 1), replace=False)
        self.assertEqual(summary["shift"], "Morning")
        self.assertEqual({(s["start"], s["end"]) for s in state["shifts"]}, {("06:00", "15:00")})
        state, summary = shift_upload(state, ONE_DEPOT.format(z=2, l1=1, l2=1),
                                      shift_people("14:00", "23:00", "A", 1, 1))
        self.assertEqual(summary["shift"], "Afternoon")
        by_time = lambda t: sum(s["need"] for s in state["shifts"] if s["start"] == t)
        self.assertEqual((by_time("06:00"), by_time("14:00")), (3, 2))
        self.assertEqual(len(state["employees"]), 5)
        self.assertEqual(len(state["locations"]), 1)
        self.assertEqual(len(state["locations"][0]["zones"]), 3)  # largest shift's zones kept
        morning_ids = {e["id"] for e in state["employees"] if e["start"] == "06:00"}
        # A smaller afternoon roster the next day: only afternoon changes.
        state, summary = shift_upload(state, ONE_DEPOT.format(z=1, l1=1, l2=0),
                                      shift_people("14:00", "23:00", "A", 1, 0))
        self.assertEqual(summary["employees_updated"], 1)
        self.assertEqual(summary["employees_removed"], 1)
        self.assertEqual((by_time("06:00"), by_time("14:00")), (3, 1))
        self.assertEqual({e["id"] for e in state["employees"] if e["start"] == "06:00"}, morning_ids)
        change(state, "generate", dict(date=DAY))
        plan = state["plans"][DAY]
        self.assertEqual(len(plan["assignments"]), 4)
        self.assertFalse([s for s in slots_for(plan["shifts"]) if s["key"] not in plan["assignments"]])


class ShiftUploadOtherDepotTests(unittest.TestCase):
    def test_employees_may_prefer_a_depot_missing_from_this_shift_file(self):
        two = LOCATIONS
        state, _ = shift_upload(blank(), two, shift_people("14:00", "23:00", "A", 1, 1), replace=False)
        morning_people = shift_people("06:00", "15:00", "M", 1, 1, depot="Central Tech Depot")
        state, summary = shift_upload(state, ONE_DEPOT.format(z=2, l1=1, l2=1), morning_people)
        self.assertEqual(summary["shift"], "Morning")
        self.assertEqual(len(state["locations"]), 2)
        central = next(l for l in state["locations"] if l["name"] == "Central Tech Depot")
        self.assertTrue(all(e["prefs"] == [central["id"]] for e in state["employees"] if e["start"] == "06:00"))
        self.assertEqual({s["start"] for s in state["shifts"]}, {"06:00", "14:00"})
