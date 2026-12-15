"""Company-scale generation: optimal matching and depot-by-depot break plans."""

import itertools
import random
import time
import unittest
from rosterly.service import change, employee_record, shift_record
from rosterly.coverage import validate_coverage
from rosterly.scheduler import generate, eligible, slots_for, validate_assignments, substitute_cost
from test_batch_import import blank

DAY = "2026-12-11"
WEEK = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def company(depots, zones=4):
    """Each depot: `zones` zones x three standard shifts, one L1 per zone."""
    state = blank()
    for d in range(depots):
        depot = f"d{d}"
        names = [f"Zone {z}" for z in range(zones)]
        state["locations"].append(
            dict(
                id=depot,
                name=f"Depot {d}",
                color="#6475d7",
                area="",
                zones=names,
                # Pairs relieve each other: Zone 0 <> 1, Zone 2 <> 3, ...
                zone_neighbors={n: [names[i ^ 1]] for i, n in enumerate(names)},
            )
        )
        for start, end in [("06:00", "15:00"), ("14:00", "23:00"), ("22:00", "07:00")]:
            for z, zone in enumerate(names):
                key = f"{depot}-{start[:2]}-{z}"
                state["shifts"].append(
                    shift_record(
                        dict(location=depot, name=start, role="L1", start=start,
                             end=end, need=1, zone=zone),
                        state,
                        "s" + key,
                    )
                )
                state["employees"].append(
                    employee_record(
                        dict(name="Employee " + key, title="L1", skills=["L1"],
                             days=WEEK, start=start, end=end, prefs=[depot]),
                        state,
                        "e" + key,
                    )
                )
    return state


def brute_force(employees, shifts, work_date):
    """Best (filled, preference cost) by exhaustive search, for tiny cases."""
    slots = slots_for(shifts)
    best = (0, 0)
    people = [e for e in employees]
    for chosen in itertools.product([None] + people, repeat=len(slots)):
        ids = [e["id"] for e in chosen if e]
        if len(ids) != len(set(ids)):
            continue
        if any(e and not eligible(e, s, work_date) for e, s in zip(chosen, slots)):
            continue
        cost = swap = 0
        for e, s in zip(chosen, slots):
            if e:
                prefs = e.get("prefs", [])
                cost += prefs.index(s["location"]) if s["location"] in prefs else len(prefs) + 1
                swap += substitute_cost(e, s["role"])
        score = (len(ids), -swap, -cost)
        if score > best:
            best = score
    return best


class ScaleTests(unittest.TestCase):
    def test_matching_is_optimal_on_random_small_cases(self):
        rng = random.Random(7)
        roles, places = ["L1", "L2 FDS"], ["A", "B", "C"]
        for trial in range(60):
            shifts = [
                dict(id=f"s{i}", location=rng.choice(places), role=rng.choice(roles),
                     start="06:00", end="15:00", need=rng.randint(1, 2), name="x")
                for i in range(rng.randint(1, 3))
            ]
            people = [
                dict(id=f"e{j}", name="n", active=True, days=WEEK, start="06:00",
                     end="15:00", off=[], blocked=rng.sample(places, rng.randint(0, 1)),
                     skills=rng.sample(roles, rng.randint(1, 2)),
                     prefs=rng.sample(places, rng.randint(0, 3)))
                for j in range(rng.randint(1, 4))
            ]
            if len(slots_for(shifts)) > 4:
                continue
            with self.subTest(trial=trial):
                result = generate(people, shifts, DAY)
                validate_assignments(people, shifts, DAY, result)
                slots = {s["key"]: s for s in slots_for(shifts)}
                by_id = {e["id"]: e for e in people}
                cost = swap = 0
                for key, identity in result.items():
                    prefs = by_id[identity]["prefs"]
                    place = slots[key]["location"]
                    cost += prefs.index(place) if place in prefs else len(prefs) + 1
                    swap += substitute_cost(by_id[identity], slots[key]["role"])
                # Filled first, then fewest substitutions, then preferences.
                self.assertEqual((len(result), -swap, -cost), brute_force(people, shifts, DAY))

    def test_depot_plans_match_single_depot_plans(self):
        whole = company(3)
        change(whole, "generate", dict(date=DAY))
        plan = whole["plans"][DAY]
        for d in range(3):
            alone = company(3)
            depot = f"d{d}"
            alone["shifts"] = [s for s in alone["shifts"] if s["location"] == depot]
            alone["employees"] = [e for e in alone["employees"] if e["prefs"] == [depot]]
            change(alone, "generate", dict(date=DAY))
            strip = lambda rows: sorted(
                (r["employee"], r.get("label", r.get("kind")), r["start_minute"], r["end_minute"])
                for r in rows
            )
            own = lambda rows: [r for r in rows if r["location"] == depot]
            self.assertEqual(strip(own(plan["coverage"]["breaks"])),
                             strip(alone["plans"][DAY]["coverage"]["breaks"]))
            self.assertEqual(strip(own(plan["coverage"]["blocks"])),
                             strip(alone["plans"][DAY]["coverage"]["blocks"]))

    def test_six_hundred_employees_generate_quickly_with_full_coverage(self):
        state = company(50)  # 50 depots x 12 positions = 600 employees
        self.assertEqual(len(state["employees"]), 600)
        started = time.monotonic()
        change(state, "generate", dict(date=DAY))
        elapsed = time.monotonic() - started
        plan = state["plans"][DAY]
        self.assertEqual(len(plan["assignments"]), 600)
        coverage = plan["coverage"]
        self.assertFalse(coverage["gaps"])
        self.assertEqual(len(coverage["breaks"]), 600 * 4)
        for pause in coverage["breaks"]:
            self.assertTrue(pause["relief"], pause)
            for relief in pause["relief"]:
                # Relief never crosses depots.
                self.assertTrue(relief["employee"].startswith("e" + pause["location"] + "-"))
        validate_coverage(coverage, plan["employees"], plan["shifts"], DAY,
                          plan["locations"], plan["assignments"])
        # Generous bound so slow CI machines pass; locally this is a few seconds.
        self.assertLess(elapsed, 60, f"generation took {elapsed:.1f}s")


if __name__ == "__main__":
    unittest.main()
