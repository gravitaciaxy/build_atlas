from collections import Counter
import json
import unittest

from poegraph.archive_craft import import_archive_craft
from poegraph.archive_items import import_archive_items
from poegraph.luautil import runtime
from poegraph.skills import import_skills
from poegraph.store import Graph, ROOT
from tests.test_archive_items import _RELEASES


class ArchiveCraftTests(unittest.TestCase):
    @unittest.skipUnless(all((ROOT / ".cache" / folder / "src/Data/Costs.lua").is_file()
                             for _, _, folder, _ in _RELEASES), "requires archived PoB 2 data")
    def test_release_local_costs_map_mods_and_essences(self):
        for index, (patch, _, folder, _) in enumerate(_RELEASES):
            with self.subTest(patch=patch):
                data = ROOT / ".cache" / folder / "src/Data"
                graph = Graph()
                import_archive_items(graph, data, runtime())
                import_skills(graph, data, runtime(), archive=True)
                import_archive_craft(graph, data, runtime())
                kinds = Counter(n.kind for n in graph.nodes.values())
                relations = Counter(r for _, r, _, _ in graph.edges)
                self.assertEqual(kinds["cost"], (14, 15, 15, 16)[index])
                self.assertEqual(relations["RESOURCE_COST"], (143, 185, 200, 230)[index])
                self.assertEqual(relations["COST_STAT"], kinds["cost"] - 1)
                self.assertEqual(json.loads(graph.nodes["cost:ManaPerMinute"].props)["Divisor"], 60)
                self.assertEqual("cost:RagePerMinute" in graph.nodes, patch == "0.4")
                arc = [json.loads(p)["rawByLevel"]["1"] for s, r, d, p in graph.edges
                       if (s, r, d) == ("skill:ArcPlayer", "RESOURCE_COST", "cost:Mana")]
                self.assertEqual(arc, [8])
                maps = {n.name: json.loads(n.props) for n in graph.nodes.values() if n.kind == "map_mod"}
                self.assertEqual(len(maps), 74)
                self.assertEqual(sum(bool(m.get("hasApply")) for m in maps.values()), 41)
                self.assertEqual(sum("sourceComment" in m for m in maps.values()), 33)
                self.assertEqual(maps["Armoured"]["values"], [20, 30, 40])
                self.assertEqual(maps["Armoured"]["choices"][0]["section"], "Prefix")
                self.assertNotIn("hasApply", maps["Abhorrent"])
                self.assertNotIn("waystone_mod", kinds)
                self.assertEqual(kinds["essence"], (0, 0, 81, 81)[index])
                self.assertEqual(relations["ESSENCE_MOD"], (0, 0, 696, 695)[index])
                missing = {(n.name, mod) for n in graph.nodes.values() if n.kind == "essence"
                           for mod in json.loads(n.props)["mods"].values() if "mod:" + mod not in graph.nodes}
                self.assertEqual(missing, {("Essence of Delirium", "EssenceGrantedPassive")} if index >= 2 else set())
                self.assertFalse({key for s, _, t, _ in graph.edges for key in (s, t)} - graph.nodes.keys())
