"""Deterministic route candidate and capacity checks for the demo graph."""
import unittest

from app.services.allocation import _candidates
from app.services.digital_twin import BuildingDigitalTwin, DEMO_BUILDING_GRAPH


class RouteCandidateTests(unittest.TestCase):
    def setUp(self):
        self.twin = BuildingDigitalTwin("bldg_001", "Demo Building")
        self.twin.load_from_dict(DEMO_BUILDING_GRAPH)

    def test_three_safe_routes_are_available_from_room_201(self):
        candidates = _candidates(self.twin, "n_201")
        exits = {candidate["exit_node"] for candidate in candidates}
        self.assertTrue({"n_exitA", "n_exitB", "n_exitC"}.issubset(exits))
        self.assertTrue(all(candidate["capacity"] > 0 for candidate in candidates))

    def test_blocked_junction_is_not_used_by_any_candidate(self):
        self.twin.nodes["n_junc_f2"].state.blocked = True
        candidates = _candidates(self.twin, "n_201")
        self.assertTrue(candidates)
        self.assertTrue(all("n_junc_f2" not in candidate["path_nodes"] for candidate in candidates))
        self.assertTrue(any(candidate["exit_node"] == "n_exitB" for candidate in candidates))

    def test_zero_capacity_connector_removes_its_route(self):
        self.twin.edges["e_201_corrA"].capacity = 0
        candidates = _candidates(self.twin, "n_201")
        self.assertEqual(candidates, [])


if __name__ == "__main__":
    unittest.main()
