from collections import Counter
import json
import unittest

from poegraph.archive_world import import_archive_world
from poegraph.luautil import runtime
from poegraph.skills import import_skills
from poegraph.store import ROOT, Graph


_REVISIONS = {
    # Locations, monster names, boss names, spectres, minions, skill links,
    # summon links, spawn links, level-one accuracy, hidden Lua assignments.
    "pob-0.05": (0, 0, 0, 0, 16, 25, 16, 0, 51, 0),
    "pob-0.09": (306, 282, 85, 367, 18, 477, 18, 1012, 51, 2),
    "pob-0.12": (350, 374, 142, 470, 21, 631, 22, 1128, 26, 3),
    "pob-0.15-archive": (358, 372, 146, 469, 27, 648, 29, 1124, 32, 2),
}


class ArchiveWorldTests(unittest.TestCase):
    def test_revision_specific_worlds_and_skill_links(self):
        for folder, expected in _REVISIONS.items():
            with self.subTest(folder=folder):
                data = ROOT / ".cache" / folder / "src/Data"
                if not data.is_dir():
                    self.skipTest("requires the pinned historical checkouts")
                graph = Graph()
                import_skills(graph, data, runtime(), archive=True)
                import_archive_world(graph, data, runtime())
                nodes = Counter(n.kind for n in graph.nodes.values())
                links = Counter(key[1] for key in graph.edges)
                levels = json.loads(graph.nodes["monster_level:1"].props)
                shadowed = sum("overwrittenDefinitionLines" in row.props for row in graph.nodes.values()
                               if row.kind in ("spectre", "minion", "world_area"))
                self.assertEqual(nodes["monster_level"], 100)
                self.assertEqual((nodes["world_area"], nodes["monster_name"], nodes["boss_name"],
                                  nodes["spectre"], nodes["minion"], links["USES_SKILL"], links["SUMMONS"],
                                  links["SPAWNS_IN"], levels["monsterAccuracyTable"], shadowed), expected)
                self.assertEqual("monsterPoiseThresholdTable" in levels, folder == "pob-0.15-archive")
                self.assertEqual("spawnLocation" in json.loads(graph.nodes["minion:RaisedZombie"].props),
                                 folder != "pob-0.05")
                self.assertFalse(any(n.source == "Data/Bosses.lua" for n in graph.nodes.values()))
                for src, rel, dst, _ in graph.edges:
                    if rel in ("SPAWNS_IN", "LISTS_BOSS", "USES_SKILL", "SUMMONS", "AREA_LEVEL"):
                        self.assertIn(src, graph.nodes)
                        self.assertIn(dst, graph.nodes)
                    if rel == "SPAWNS_IN":
                        monster, area = graph.nodes[src], graph.nodes[dst]
                        self.assertIn(area.name, json.loads(monster.props)["spawnLocation"])
                        self.assertIn(monster.name, json.loads(area.props)["monsterVarieties"])
                    if rel == "LISTS_BOSS":
                        self.assertIn(graph.nodes[dst].name, json.loads(graph.nodes[src].props)["bossVarieties"])
