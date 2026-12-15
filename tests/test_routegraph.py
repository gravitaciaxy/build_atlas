import json
import unittest
from collections import Counter

from poegraph.campaign import import_campaign
from poegraph.luautil import runtime
from poegraph.routegraph import import_routes
from poegraph.store import Graph, ROOT
from poegraph.world import import_world


DATA = ROOT / ".cache/pob/src/Data"


@unittest.skipUnless((DATA / "WorldAreas.lua").is_file(), "PoB 0.26 checkout unavailable")
class RouteGraphTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        g = Graph()
        import_campaign(g)
        import_world(g, DATA, runtime())
        old_edges = set(g.edges)
        old_nodes = set(g.nodes)
        import_routes(g)
        cls.graph = g
        cls.kinds = Counter(g.nodes[key].kind for key in g.nodes.keys() - old_nodes)
        cls.edges = [(s, r, d, json.loads(p)) for s, r, d, p in g.edges.keys() - old_edges]

    def test_complete_references(self):
        self.assertEqual(self.kinds, {"route": 116, "route_step": 410, "npc": 9, "npc_signal": 18})
        self.assertEqual(Counter(r for _, r, _, _ in self.edges), {
            "FOR_WORLD_AREA": 115, "HAS_ROUTE_STEP": 410, "SUGGESTS_OBJECTIVE": 32,
            "SUGGESTS_NEXT_ROUTE": 161, "HAS_SIGNAL": 18, "HINTS_AT_STEP": 21,
        })
        self.assertFalse({x for s, _, d, _ in self.edges for x in (s, d) if x not in self.graph.nodes})
        for src, rel, dst, props in self.edges:
            if rel == "FOR_WORLD_AREA":
                zone = json.loads(self.graph.nodes[src].props)["zone_id"]
                self.assertEqual(dst, "world_area:" + zone)
            elif rel == "SUGGESTS_OBJECTIVE":
                self.assertTrue(props["manual"])
                self.assertEqual(dst, "objective:" + json.loads(self.graph.nodes[src].props)["objective"])
        fallback = self.graph.nodes["route:6-The Ziggurat Refuge"]
        self.assertEqual(json.loads(fallback.props)["unresolvedWorldArea"], "missing_zone_id")
        self.assertIn(("route:G2_8", "FOR_WORLD_AREA", "world_area:G2_8", {}), self.edges)
        self.assertNotIn(("route:G2_8", "FOR_WORLD_AREA", "world_area:G2_8a", {}), self.edges)

    def test_guide_transitions_preserve_step_and_optionality(self):
        moves = []
        for src, rel, dst, p in self.edges:
            if rel != "SUGGESTS_NEXT_ROUTE":
                continue
            self.assertEqual((self.graph.nodes[src].kind, self.graph.nodes[dst].kind), ("route", "route"))
            step = self.graph.nodes[f"route_step:{src.removeprefix('route:')}:{p['index']}"]
            data = json.loads(step.props)
            self.assertEqual((p["status"], p["optional"]), ("author_advice", data["optional"]))
            self.assertEqual(self.graph.nodes[dst].name, data["to"])
            moves.append((src, dst, p["index"], p["optional"]))
        self.assertIn(("route:G2_3", "route:G2_town", 0, True), moves)
        self.assertIn(("route:G2_3", "route:G2_town", 3, False), moves)
        self.assertIn(("route:G2_town", "route:G3_1", 15, False), moves)

    def test_npc_hints_are_scoped_to_non_reward_steps(self):
        for src, rel, dst, _ in self.edges:
            if rel == "HINTS_AT_STEP":
                cue = json.loads(self.graph.nodes[src].props)
                step = json.loads(self.graph.nodes[dst].props)
                self.assertIsNone(step["objective"])
                self.assertEqual(dst, f"route_step:{cue['zone']}:{step['index']}")
                self.assertIn(step["index"], cue["steps"])
        signal = "npc_signal:RisuA2WildUnlockCage"
        self.assertIn(("npc:Risu, Faridun Defector", "HAS_SIGNAL", signal, {}), self.edges)
        self.assertEqual({d for s, r, d, _ in self.edges if s == signal and r == "HINTS_AT_STEP"},
                         {f"route_step:G2_10_2:{i}" for i in (0, 2, 3)})
