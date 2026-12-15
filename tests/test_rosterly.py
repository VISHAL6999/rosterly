import copy
import itertools
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from rosterly.sample import workspace
from rosterly.scheduler import generate, eligible, validate_assignments
from rosterly.service import change
from rosterly.store import Store, ConflictError

D = "2026-12-07"


class SchedulerTests(unittest.TestCase):
    def test_sample_and_constraints(self):
        s = workspace()
        a = generate(s["employees"], s["shifts"], D)
        self.assertEqual(len(a), 14)
        self.assertEqual(len(set(a.values())), 14)
        validate_assignments(s["employees"], s["shifts"], D, a)
        for k, v in [
            ("days", ["Tue"]),
            ("off", [D]),
            ("blocked", ["loc-central"]),
            ("skills", ["Other"]),
            ("start", "10:00"),
            ("end", "16:00"),
            ("active", False),
        ]:
            self.assertFalse(
                eligible(dict(s["employees"][0], **{k: v}), s["shifts"][0], D), k
            )

    def test_augmenting_path(self):
        s = workspace()
        a, b = copy.deepcopy(s["employees"][:2])
        x, y = copy.deepcopy(s["shifts"][:2])
        x["need"] = y["need"] = 1
        a["prefs"] = [x["location"], y["location"]]
        b["blocked"] = [y["location"]]
        result = generate([a, b], [x, y], D)
        self.assertEqual(result[x["id"] + ":0"], b["id"])
        self.assertEqual(result[y["id"] + ":0"], a["id"])

    def test_shortages(self):
        s = workspace()
        self.assertEqual(generate([], s["shifts"], D), {})
        self.assertEqual(generate(s["employees"], [], D), {})
        self.assertEqual(len(generate(s["employees"][:2], s["shifts"], D)), 2)

    def test_global_preference_optimum(self):
        s = workspace()
        es = copy.deepcopy(s["employees"][:3])
        ss = copy.deepcopy(s["shifts"][:3])
        for shift in ss:
            shift["need"] = 1
        locs = [s["location"] for s in ss]
        for e, prefs in zip(
            es, [[locs[0], locs[1]], [locs[0], locs[2]], [locs[2], locs[1]]]
        ):
            e["prefs"] = prefs

        def cost(e, l):
            return e["prefs"].index(l) if l in e["prefs"] else len(e["prefs"]) + 1

        result = generate(es, ss, D)
        people = {e["id"]: e for e in es}
        actual = sum(cost(people[result[s["id"] + ":0"]], s["location"]) for s in ss)
        optimum = min(
            sum(cost(e, s["location"]) for e, s in zip(order, ss))
            for order in itertools.permutations(es)
        )
        self.assertEqual(actual, optimum)

    def test_duplicate_assignment(self):
        s = workspace()
        with self.assertRaises(ValueError):
            validate_assignments(
                s["employees"],
                s["shifts"],
                D,
                {"shift-0:0": "emp-0", "shift-1:0": "emp-0"},
            )


class BusinessTests(unittest.TestCase):
    def test_approved_snapshots(self):
        s = workspace()
        change(s, "generate", {"date": D})
        change(s, "approve", {"date": D})
        old = copy.deepcopy(s["plans"][D])
        e = dict(s["employees"][0], name="New Name")
        change(s, "employee", e)
        self.assertEqual(s["plans"][D], old)
        with self.assertRaises(ValueError):
            change(s, "generate", {"date": D})

    def test_daily_overrides(self):
        s = workspace()
        ss = copy.deepcopy(s["shifts"])
        ss[0]["need"] = 8
        change(s, "needs", {"date": D, "shifts": ss})
        self.assertEqual(s["shifts"][0]["need"], 4)
        change(s, "generate", {"date": D})
        self.assertEqual(s["plans"][D]["shifts"][0]["need"], 8)

    def test_csv(self):
        s = workspace()
        change(
            s,
            "import",
            {
                "csv": 'name,skills,days,start,end,prefs\n"Lee, Alex",Team member,Mon;Tue,09:00,17:00,Central Studio\n'
            },
        )
        self.assertEqual(s["employees"][-1]["name"], "Lee, Alex")
        self.assertEqual(s["employees"][-1]["prefs"], ["loc-central"])
        with self.assertRaises(ValueError):
            change(
                s,
                "import",
                {
                    "csv": "name,skills,days,start,end,prefs\nJane,Team member,Mon,09:00,17:00,Unknown"
                },
            )

    def test_gap_confirmation(self):
        s = workspace()
        s["employees"] = []
        change(s, "generate", {"date": D})
        with self.assertRaises(ValueError):
            change(s, "approve", {"date": D})
        change(s, "approve", {"date": D, "accept_gaps": True})
        self.assertEqual(s["plans"][D]["status"], "approved")

    def test_database_transactions(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Store(Path(temp) / "db")
            store.update(0, lambda s: change(s, "company", {"company": "Test company"}))
            self.assertEqual(Store(store.path).read()["company"], "Test company")
            with self.assertRaises(ConflictError):
                store.update(0, lambda s: None)
            before = store.read()
            with self.assertRaises(ValueError):
                store.update(
                    1,
                    lambda s: change(
                        s,
                        "import",
                        {
                            "csv": "name,skills,days,start,end\nValid,Team member,Mon,09:00,17:00\nBad,Team member,Oops,09:00,17:00"
                        },
                    ),
                )
            self.assertEqual(store.read(), before)
