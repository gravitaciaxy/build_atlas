import json
import unittest
from pathlib import Path

from poegraph.luautil import runtime
from poegraph.skills import import_skills
from poegraph.skillstats import import_skillstats
from poegraph.store import Graph


CACHE = Path(__file__).resolve().parents[1] / ".cache"
CURRENT = CACHE / "pob/src/Data"
PREVIOUS = CACHE / "pob-0.24/src/Data"
ARC = "skill:ArcPlayer"
LIGHTNING = "spell_maximum_base_lightning_damage"


class SkillStatsTests(unittest.TestCase):
    def check_patch(self, data, first_level):
        graph, lua = Graph(), runtime()
        import_skills(graph, data, lua)
        # Another importer can register the same ID before us.
        graph.node("stat:" + LIGHTNING, "stat", LIGHTNING, {}, "PoB:stat-id")
        import_skillstats(graph, data, lua)
        self.assertIsNone(lua.globals()["OR64"])
        self.assertIsNone(lua.globals()["ModFlag"])
        links = {}
        for (src, rel, dst, props), source in graph.edges.items():
            self.assertIn(src, graph.nodes)
            self.assertIn(dst, graph.nodes)
            if src == ARC or src == "skill:SupportAftershockChancePlayer" or src == "stat:" + LIGHTNING:
                links[rel, dst] = json.loads(props)
                if dst.startswith("stat:"):
                    self.assertRegex(source, r"^Data/Skills/\w+\.lua:\d+$")
        self.assertTrue(any(src == "gem:Metadata/Items/Gems/SkillGemArc" and
                            rel == "GRANTS_SKILL" and dst == ARC
                            for src, rel, dst, _ in graph.edges))

        column = links["HAS_INDEXED_STAT", "stat:" + LIGHTNING]
        self.assertEqual((column["statSet"], column["index"]), (1, 2))
        self.assertEqual(column["rawByLevel"]["1"], first_level)
        self.assertEqual(column["statInterpolation"]["1"], 1)
        self.assertEqual(links["HAS_INDEXED_STAT", "stat:base_is_projectile"]["rawByLevel"], {})
        self.assertIn(("NOT_MINION_STAT", "stat:" + LIGHTNING), links)
        self.assertEqual(links["HAS_QUALITY_STAT", "stat:number_of_chains"]["value"], 0.1)
        self.assertTrue(any(rel == "HAS_ALT_QUALITY_STAT" for rel, _ in links))
        support = links["HAS_CONSTANT_STAT", "stat:slam_aftershock_chance_%"]
        self.assertEqual((support["statSet"], support["value"]), (1, 25))

        # An empty local declaration must not be interpreted as a stat grant.
        display = "stat:quality_display_arc_is_gem"
        self.assertEqual(links["DECLARES_STAT_MAP", display]["declaration"], {})
        self.assertNotIn(("HAS_CONSTANT_STAT", display), links)
        local = links["DECLARES_STAT_MAP", "stat:arc_damage_+%_final_from_infusion_consumption"]
        call = local["declaration"][0]
        self.assertEqual(call["call"], "mod")
        self.assertEqual(call["args"]["6"]["var"], "ArcLightningInfused")
        target = "skill_stat_map:" + LIGHTNING
        self.assertIn(("HAS_SKILL_STAT_MAP", target), links)
        node = graph.nodes[target]
        self.assertRegex(node.source, r"^Data/SkillStatMap\.lua:\d+$")
        self.assertEqual(json.loads(node.props)["declaration"][0]["args"], ["LightningMax"])

    @unittest.skipUnless((CURRENT / "Gems.lua").exists(), "PoB 0.26 checkout unavailable")
    def test_current_patch(self):
        self.check_patch(CURRENT, 20)

    @unittest.skipUnless((PREVIOUS / "Gems.lua").exists(), "PoB 0.24 checkout unavailable")
    def test_previous_patch(self):
        self.check_patch(PREVIOUS, 13)
