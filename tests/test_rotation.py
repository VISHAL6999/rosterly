"""Stand-in duties rotate between qualified people across days."""

import unittest
from datetime import date, timedelta

from rosterly.imports import prepare_import
from rosterly.service import change
from rosterly.scheduler import slots_for, recent_duties
from test_batch_import import blank
import test_simple_depots as sd

DAY = "2030-01-07"


class RotationTests(unittest.TestCase):
    def tech_runners(self, days):
        files = sd.locations("Depot A,RO + Tech,1,1,0,0,1,0\n", "custom")
        files[0].update(staffing_start="06:00", staffing_end="15:00")
        files.append(sd.SimpleDepotTests.employees(None, ["L1", "L1"]))
        state, _ = prepare_import(blank(), files)
        runners = []
        for i in range(days):
            day = (date.fromisoformat(DAY) + timedelta(days=i)).isoformat()
            change(state, "generate", dict(date=day))
            plan = state["plans"][day]
            rows = {s["key"]: s for s in slots_for(plan["shifts"])}
            runners.append(next(p for k, p in plan["assignments"].items() if rows[k]["role"] == "Tech Runner"))
        return state, runners

    def test_tech_runner_duty_alternates(self):
        _, runners = self.tech_runners(4)
        self.assertEqual(len(set(runners)), 2)
        self.assertNotEqual(runners[0], runners[1])
        self.assertNotEqual(runners[1], runners[2])

    def test_recent_duties_counts_only_stand_in_work(self):
        state, runners = self.tech_runners(2)
        counts = recent_duties(state["plans"], "2030-01-09")
        self.assertEqual(sum(counts.values()), 2)
        self.assertTrue(all(role == "Tech Runner" for _, role in counts))


if __name__ == "__main__":
    unittest.main()
