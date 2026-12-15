import unittest
from rosterly.depot_rules import zone_layout
from rosterly.imports import prepare_import
from test_batch_import import blank


class ZoneLayoutTests(unittest.TestCase):
    def test_order_and_stable_ids(self):
        zones = ["Zone 1", "Zone 2", "Garage"]
        first = zone_layout(zones, "Zone 1 > Garage, Zone 2 | Garage > Zone 1")
        second = zone_layout(zones, "Zone 1 > Zone 2", first)
        self.assertEqual(first["zone_ids"], second["zone_ids"])
        self.assertEqual(first["zone_neighbors"]["Zone 1"], ["Garage", "Zone 2"])
        self.assertNotIn("Zone 2", first["zone_neighbors"])

    def test_invalid_relationships(self):
        for value in ["A > A", "A > C", "A > B, B", "A > B | A > B", "bad"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                zone_layout(["A", "B"], value)

    def test_csv_layout(self):
        state, summary = prepare_import(
            blank(),
            [
                dict(
                    name="locations.csv",
                    kind="locations",
                    content="Location,Zone Names,Number of Zones,Neighboring Zones\nDepot,A; B,2,A > B\n",
                )
            ],
        )
        location = state["locations"][0]
        self.assertEqual(location["zone_neighbors"], {"A": ["B"]})
        self.assertEqual(set(location["zone_ids"]), {"A", "B"})
