"""The company's simple depot CSV: Location | Depot Type | Number of Zones |
Number of L1 | Number L2 | VC | Tech Runner | Vehicle Operators."""

import unittest
from pathlib import Path
from rosterly.imports import prepare_import, ImportValidationError
from rosterly.depot_import import depot_kinds
from rosterly.service import change
from test_batch_import import blank

HEADER = "Location,Depot Type,Number of Zones,Number of L1,Number L2,VC,Tech Runner,Vehicle Operators\n"
EXAMPLE = Path(__file__).resolve().parents[1] / "templates/simple-depot-example"


def locations(body, shifts="three"):
    return [
        dict(name="depots.csv", kind="locations", content=HEADER + body,
             staffing_shifts=shifts, staffing_start="09:00", staffing_end="17:00")
    ]


def errors(body):
    with self_raises() as caught:
        prepare_import(blank(), locations(body))
    return " ".join(e["message"] for e in caught.exception.errors)


class self_raises:
    def __enter__(self):
        self.exception = None
        return self

    def __exit__(self, kind, value, trace):
        if not isinstance(value, ImportValidationError):
            raise AssertionError("Expected an import validation error") from value
        self.exception = value
        return True


class SimpleDepotTests(unittest.TestCase):
    def test_depot_types(self):
        self.assertEqual(depot_kinds("RO"), {"RO"})
        self.assertEqual(depot_kinds("RO + Tech"), {"RO", "Tech"})
        self.assertEqual(depot_kinds("Validation/Tech/RO"), {"RO", "Tech", "Validation"})
        self.assertEqual(depot_kinds("validation and tech"), {"Tech", "Validation"})
        with self.assertRaises(ValueError):
            depot_kinds("Warehouse")

    def test_three_shifts_one_l1_or_l2_per_zone(self):
        state, summary = prepare_import(blank(), locations("Depot A,RO,4,2,2,1,0,0\n"))
        self.assertEqual(state["locations"][0]["depot_type"], "RO")
        self.assertEqual(len(state["locations"][0]["zones"]), 4)
        times = {(s["start"], s["end"]) for s in state["shifts"]}
        self.assertEqual(times, {("06:00", "15:00"), ("14:00", "23:00"), ("22:00", "07:00")})
        for start, _ in times:
            shift = [s for s in state["shifts"] if s["start"] == start]
            zoned = sorted((s["zone"], s["role"]) for s in shift if s["zone"])
            self.assertEqual(zoned, [("Zone 1", "L1"), ("Zone 2", "L1"),
                                     ("Zone 3", "L2 FDS"), ("Zone 4", "L2 FDS")])
            self.assertEqual([(s["role"], s["need"]) for s in shift if not s["zone"]],
                             [("Vehicle Cleaner", 1)])
        # Every zone can relieve the others, nearest first.
        self.assertEqual(state["locations"][0]["zone_neighbors"]["Zone 2"],
                         ["Zone 1", "Zone 3", "Zone 4"])

    def test_one_shift_with_dialog_hours(self):
        state, _ = prepare_import(blank(), locations("Depot A,RO,2,1,1,0,0,0\n", "custom"))
        self.assertEqual({(s["start"], s["end"]) for s in state["shifts"]}, {("09:00", "17:00")})

    def test_rules(self):
        self.assertIn("must equal Number of L1 + Number L2", errors("Depot A,RO,5,2,2,1,0,0\n"))
        self.assertIn("Tech Runners are only allowed at a Tech depot", errors("Depot A,RO,4,2,2,1,1,0\n"))
        self.assertIn("Vehicle Operators are only allowed at a Validation depot", errors("Depot A,RO + Tech,4,2,2,1,1,2\n"))
        self.assertIn("Depot Type must be RO, Validation, Tech", errors("Depot A,Warehouse,4,2,2,1,0,0\n"))
        prepare_import(blank(), locations("Depot T,Tech + Validation,2,1,1,0,1,2\n"))

    def test_example_files_import_and_generate(self):
        files = [
            dict(name="locations.csv", kind="locations", staffing_shifts="three",
                 content=(EXAMPLE / "locations.csv").read_text()),
            dict(name="employees.csv", kind="employees",
                 content=(EXAMPLE / "employees.csv").read_text()),
        ]
        state, summary = prepare_import(blank(), files)
        self.assertEqual(len(state["employees"]), 45)
        self.assertEqual(sum(s["need"] for s in state["shifts"]), 45)
        change(state, "generate", dict(date="2026-12-11"))
        self.assertEqual(len(state["plans"]["2026-12-11"]["assignments"]), 45)


    def employees(self, rows):
        body = "employee_id,Name,Role,Days,Start,End,Preferred Location 1\n" + "".join(
            f"E{i},Person {i} {role},{role},Mon;Tue;Wed;Thu;Fri;Sat;Sun,06:00,15:00,Depot A\n"
            for i, role in enumerate(rows)
        )
        return dict(name="people.csv", kind="employees", content=body)

    def test_l1_and_l2_cover_each_other_and_depot_wide_breaks_need_no_cover(self):
        files = locations("Depot A,RO + Validation + Tech,2,1,1,1,1,1\n", "custom")
        files[0].update(staffing_start="06:00", staffing_end="15:00")
        files.append(self.employees(["L1", "L2 FDS", "Vehicle Cleaner", "L1", "L2 VO"]))
        state, _ = prepare_import(blank(), files)
        change(state, "generate", dict(date="2026-12-11"))
        coverage = state["plans"]["2026-12-11"]["coverage"]
        self.assertEqual(coverage["gaps"], [])
        names = {e["id"]: e["name"] for e in state["employees"]}
        plan = state["plans"]["2026-12-11"]
        roles = {plan["assignments"][s["key"]]: s for s in __import__("rosterly.scheduler", fromlist=["x"]).slots_for(plan["shifts"])}
        # No employee is listed as a Tech Runner: the scheduler picks one of the two L1s.
        runner = [i for i, s in roles.items() if s["role"] == "Tech Runner"]
        self.assertEqual(len(runner), 1)
        self.assertIn(names[runner[0]], {"Person 0 L1", "Person 3 L1"})
        zoned = {i for i, s in roles.items() if s.get("zone")}
        relief = {(b["employee"], b["relief_for"]) for b in coverage["blocks"] if b["kind"] == "relief"}
        self.assertEqual({x for pair in relief for x in pair}, zoned)  # L1 and L2 cover each other
        for pause in coverage["breaks"]:
            self.assertEqual(bool(pause["relief"]), pause["employee"] in zoned, names[pause["employee"]])


if __name__ == "__main__":
    unittest.main()


class VehicleOperatorTests(unittest.TestCase):
    def run_day(self, locations_body, roles):
        files = locations(locations_body, "custom")
        files[0].update(staffing_start="06:00", staffing_end="15:00")
        files.append(SimpleDepotTests.employees(None, roles))
        state, _ = prepare_import(blank(), files)
        change(state, "generate", dict(date="2026-12-11"))
        plan = state["plans"]["2026-12-11"]
        from rosterly.scheduler import slots_for
        roles_of = {e["id"]: e["title"] for e in state["employees"]}
        return [(s["role"], roles_of.get(plan["assignments"].get(s["key"]))) for s in slots_for(plan["shifts"])]

    def test_vo_fills_fds_when_no_vo_is_needed(self):
        filled = self.run_day("Depot A,RO,2,1,1,0,0,0\n", ["L1", "L2 VO"])
        self.assertIn(("L2 FDS", "L2 VO"), filled)

    def test_vo_positions_keep_their_vos(self):
        filled = self.run_day("Depot A,Validation,2,1,1,0,0,1\n", ["L1", "L2 VO", "L2 FDS"])
        self.assertIn(("L2 VO", "L2 VO"), filled)
        self.assertIn(("L2 FDS", "L2 FDS"), filled)

    def test_vo_fills_site_coordinator_when_no_vo_is_needed(self):
        filled = self.run_day("Depot A,RO,2,2,0,0,0,0\n", ["L1", "L2 VO"])
        self.assertIn(("L1", "L2 VO"), filled)
        self.assertIn(("L1", "L1"), filled)

    def test_site_coordinator_moves_to_tech_runner_before_vo(self):
        filled = self.run_day("Depot A,RO + Tech,1,1,0,0,1,0\n", ["L1", "L2 VO"])
        self.assertIn(("Tech Runner", "L1"), filled)
        self.assertIn(("L1", "L2 VO"), filled)

    def test_vo_works_tech_runner_when_short_of_people(self):
        filled = self.run_day("Depot A,RO + Tech,1,1,0,0,1,0\n", ["L2 VO", "L2 VO"])
        self.assertIn(("Tech Runner", "L2 VO"), filled)
        self.assertIn(("L1", "L2 VO"), filled)

    def test_l1_works_vc_and_vo_takes_the_l1_position(self):
        filled = self.run_day("Depot A,RO,1,1,0,1,0,0\n", ["L1", "L2 VO"])
        self.assertEqual(sorted(filled), [("L1", "L2 VO"), ("Vehicle Cleaner", "L1")])

    def test_fds_takes_l1_only_when_no_vo_is_free(self):
        filled = self.run_day("Depot A,RO,1,1,0,1,0,0\n", ["L1", "L2 FDS"])
        self.assertEqual(sorted(filled), [("L1", "L2 FDS"), ("Vehicle Cleaner", "L1")])
        filled = self.run_day("Depot A,RO,1,1,0,1,0,0\n", ["L1", "L2 FDS", "L2 VO"])
        self.assertEqual(sorted(filled), [("L1", "L2 VO"), ("Vehicle Cleaner", "L1")])

    def test_real_vehicle_cleaners_are_used_first(self):
        filled = self.run_day("Depot A,RO,1,1,0,1,0,0\n", ["L1", "Vehicle Cleaner", "L2 VO"])
        self.assertEqual(sorted(filled), [("L1", "L1"), ("Vehicle Cleaner", "Vehicle Cleaner")])

    def test_real_site_coordinators_are_used_before_vos(self):
        filled = self.run_day("Depot A,RO,2,2,0,0,0,0\n", ["L1", "L1", "L2 VO"])
        self.assertEqual(sorted(filled), [("L1", "L1"), ("L1", "L1")])
