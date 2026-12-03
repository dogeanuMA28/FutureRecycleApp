import unittest

from fleet_simulation import breakdown_demo, capacity_demo, event_day_demo, road_key, traffic_demo


class FleetSimulationTests(unittest.TestCase):
    def test_capacity_requires_depot_before_final_pickup(self):
        steps = list(capacity_demo())
        self.assertEqual([step["trucks"]["A"] for step in steps],
                         ["Depot", "Library", "Park", "Depot", "Market"])
        self.assertIn("Load 90 → 0 / 100 kg", steps[-2]["details"])
        self.assertTrue(all(job["status"] == "Completed" for job in steps[-1]["jobs"]))

    def test_reroute_avoids_closed_street_and_preserves_pickups(self):
        original, *rerouted = traffic_demo()
        closed = tuple(rerouted[0]["closed"])
        self.assertIn(closed, {road_key(a, b) for a, b in zip(original["path"], original["path"][1:])})
        for step in rerouted:
            self.assertNotIn(closed, {road_key(a, b) for a, b in zip(step["path"], step["path"][1:])})
        self.assertIn("Market ETA 6 → 10 min", rerouted[0]["details"])
        self.assertTrue(all(job["status"] == "Completed" for job in rerouted[-1]["jobs"]))

    def test_event_changes_pickup_priorities(self):
        steps = list(event_day_demo())
        self.assertEqual(steps[0]["jobs"][0]["station"], "Library")
        self.assertEqual([job["station"] for job in steps[-1]["jobs"]],
                         ["Park", "Market", "Library"])
        self.assertEqual([job["status"] for job in steps[-1]["jobs"]],
                         ["1. Scheduled", "2. Scheduled", "3. Scheduled"])

    def test_breakdown_leaves_completed_pickup_and_moves_remaining_jobs(self):
        steps = list(breakdown_demo())
        self.assertTrue(any("FLEET-001" in detail and "Open" in detail for detail in steps[2]["details"]))
        self.assertEqual({job["station"]: job["status"] for job in steps[3]["jobs"]},
                         {"Library": "Completed", "Market": "Truck B · Pending", "Park": "Truck B · Pending"})
        self.assertEqual({job["station"]: job["status"] for job in steps[-1]["jobs"]},
                         {"Library": "Completed", "Market": "Truck B · Completed", "Park": "Truck B · Completed"})
