import json
import unittest
from collections import Counter

from poegraph.campaign import import_campaign
from poegraph.luautil import runtime
from poegraph.skills import read_lua_skills
from poegraph.store import Graph, ROOT
from poegraph.world import import_world


CURRENT = ROOT / ".cache/pob/src/Data"
PREVIOUS = ROOT / ".cache/pob-0.24/src/Data"
WOLF = "spectre:Metadata/Monsters/Wolves/RottenWolf1_"


def load_world(data):
    graph, lua = Graph(), runtime()
    # Only the actual skill IDs from this same revision are needed for joins.
    for key in read_lua_skills(data, lua).keys():
        graph.node("skill:" + key, "skill", key, source="Data/Skills")
    if data == CURRENT:
        import_campaign(graph)
    import_world(graph, data, lua)
    return graph


@unittest.skipUnless((CURRENT / "Spectres.lua").is_file(), "PoB 0.26 checkout unavailable")
class WorldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph = load_world(CURRENT)
        cls.links = {(s, r, d) for s, r, d, _ in cls.graph.edges}

    def check_counts(self, graph, nodes, edges):
        kinds = Counter(v.kind for v in graph.nodes.values())
        rels = Counter(r for _, r, _, _ in graph.edges)
        self.assertEqual(tuple(kinds[k] for k in (
            "world_area", "spectre", "monster_name", "boss_name", "area_tag", "monster_tag"
        )), nodes)
        self.assertEqual(tuple(rels[r] for r in (
            "LISTS_MONSTER", "LISTS_BOSS", "SPAWNS_IN", "USES_SKILL",
            "MATCHES_WORLD_AREA", "MATCHES_BOSS_NAME"
        )), edges)
        self.assertFalse(any(n.source in {"Data/Bosses.lua", "Data/BossSkills.lua"}
                             for n in graph.nodes.values()))
        self.assertFalse({key for s, _, d, _ in graph.edges for key in (s, d) if key not in graph.nodes})
        shadowed = [key for key, n in graph.nodes.items() if "overwrittenDefinitionLines" in n.props]
        self.assertCountEqual(shadowed, [
            "spectre:Metadata/Monsters/Cenobite/CenobiteBloater/CenobiteBloater",
            "spectre:Metadata/Monsters/GoreCharger/GoreCharger",
        ])

    def test_current_world(self):
        self.check_counts(self.graph, (543, 609, 399, 209, 60, 141), (1349, 296, 1504, 872, 27, 14))
        area = "world_area:G1_2"
        self.assertEqual(json.loads(self.graph.nodes[area].props)["level"], 2)
        self.assertIn(("act:1:Clearfell", "MATCHES_WORLD_AREA", area), self.links)
        self.assertIn((area, "LISTS_BOSS", "boss_name:Beira of the Rotten Pack"), self.links)
        self.assertIn(("objective:beira", "MATCHES_BOSS_NAME", "boss_name:Beira of the Rotten Pack"),
                      self.links)
        self.assertIn((area, "LISTS_MONSTER", "monster_name:Rotten Wolf"), self.links)
        self.assertIn((WOLF, "SPAWNS_IN", area), self.links)
        self.assertIn((WOLF, "USES_SKILL", "skill:MeleeAtAnimationSpeed"), self.links)
        wolf = json.loads(self.graph.nodes[WOLF].props)
        self.assertEqual(wolf["unresolvedSkills"], ["TauntWolfRespond"])
        self.assertEqual(wolf["unresolvedSpawnLocations"], ["Found in Maps"])

    def test_no_guessing_duplicate_locations(self):
        self.assertEqual(json.loads(self.graph.nodes["world_area:G2_8"].props)["sameActAndBaseName"],
                         ["G2_8a"])
        for area in ("act:2:Deshar", "act:2:Trial of the Sekhemas"):
            self.assertFalse(any(s == area and r == "MATCHES_WORLD_AREA" for s, r, _ in self.links))
        spectre = "spectre:Metadata/Monsters/Bugbot/BugbotRockyNoEmerge"
        ambiguous = json.loads(self.graph.nodes[spectre].props)["ambiguousSpawnLocations"]
        self.assertEqual(ambiguous["Hidden Grotto (Map)"], ["MapCloister", "MapHiddenGrotto"])
        for key in ambiguous["Hidden Grotto (Map)"]:
            self.assertNotIn((spectre, "SPAWNS_IN", "world_area:" + key), self.links)

    @unittest.skipUnless((PREVIOUS / "Spectres.lua").is_file(), "PoB 0.24 checkout unavailable")
    def test_previous_world_without_current_campaign(self):
        old = load_world(PREVIOUS)
        self.check_counts(old, (430, 617, 398, 162, 61, 140), (1292, 244, 1538, 888, 0, 0))
        self.assertNotIn("world_area:G5_15", old.nodes)
        self.assertIn("world_area:G5_15", self.graph.nodes)
