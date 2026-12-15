import json
import unittest
from pathlib import Path

from poegraph.luautil import runtime
from poegraph.skills import import_skills


CACHE = Path(__file__).resolve().parents[1] / ".cache"
DATA = CACHE / "pob/src/Data"
OLD_DATA = CACHE / "pob-0.24/src/Data"
GEM = "gem:Metadata/Items/Gems/SkillGem"


class SkillGraph:
    def __init__(self):
        self.nodes = {}
        self.sources = {}
        self.edges = {}

    def node(self, id, kind, name, props=None, source=""):
        if not name or not source or id in self.nodes or not id.startswith(kind + ":"):
            raise AssertionError((id, kind, name, source))
        json.dumps(props, allow_nan=False)
        self.nodes[id] = props
        self.sources[id] = source

    def edge(self, src, rel, dst, props=None, source=""):
        if src not in self.nodes or dst not in self.nodes or not source:
            raise AssertionError((src, rel, dst, source))
        self.edges[src, rel, dst] = props


@unittest.skipUnless((DATA / "Gems.lua").exists(), "PoB 0.26 checkout unavailable")
class SkillImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph = SkillGraph()
        cls.lua = runtime()
        import_skills(cls.graph, DATA, cls.lua)

    def test_definitions_and_requirements(self):
        graph = self.graph
        gem = GEM + "ChargedSlash"
        skill = "skill:ChargedSlashPlayer"
        self.assertIn((gem, "HAS_TAG", "skill_tag:sword"), graph.edges)
        self.assertIn((skill, "HAS_SKILL_TYPE", "skill_type:Strike"), graph.edges)
        self.assertEqual(graph.edges[gem, "GRANTS_SKILL", skill], {"index": 0})
        self.assertRegex(graph.sources[skill], r"^Data/Skills/act_str\.lua:\d+$")
        self.assertRegex(graph.sources[gem], r"^Data/Gems\.lua:\d+$")
        stats = graph.nodes[skill]
        self.assertEqual(stats["levels"][0]["cost"], {"Mana": 4})
        self.assertEqual(stats["levels"][0]["baseMultiplier"], 0.65)
        self.assertEqual(set(stats["weaponTypes"]), {"One Hand Sword", "Two Hand Sword"})
        self.assertEqual([s["label"] for s in stats["statSets"]],
                         ["Base", "Readied Spin", "Projectiles"])
        self.assertNotIn("skill:ChargedSlashReadyStancePlayer", graph.nodes)
        self.assertEqual(graph.nodes[gem]["reqStr"], 50)
        self.assertEqual(graph.nodes[gem]["requirementsByLevel"]["20"],
                         {"reqLevel": 90, "reqStr": 86, "reqDex": 86, "reqInt": 0})
        self.assertEqual(set(graph.nodes[GEM + "CastOnMeleeKill"]["requirementsByLevel"]),
                         {"8"})

    def test_secondary_skills_and_unavailable_references(self):
        g = self.graph
        self.assertIn((GEM + "WarBanner", "GRANTS_SKILL", "skill:WarBannerReservationPlayer"),
                      g.edges)
        self.assertEqual(g.edges[GEM + "WarBanner", "GRANTS_SKILL", "skill:WarBannerPlayer"],
                         {"index": 1})
        self.assertIn((GEM + "BarbsSupportTwo", "GRANTS_SKILL", "skill:TriggeredBarbsPlayerTwo"),
                      g.edges)
        self.assertEqual(g.nodes[GEM + "SkeletalSniper"]["unresolvedGrantedEffects"],
                         ["CommandSkeletalSniperPlayer"])
        self.assertNotIn("skill:CommandSkeletalSniperPlayer", g.nodes)

    def test_support_conditions_are_not_flattened(self):
        g = self.graph
        key = "skill:SupportAncestralAidPlayer"
        props = g.nodes[key]
        self.assertTrue(props["support"])
        self.assertEqual(props["excludeSkillTypes"][2:4], ["NOT", "AND"])
        self.assertIn((key, "REQUIRES_TYPE_EXPR", "skill_type:Strike"), g.edges)
        self.assertIn((key, "ADDS_SKILL_TYPE", "skill_type:HasUsageCondition"), g.edges)
        self.assertNotIn("skill_type:AND", g.nodes)
        self.assertNotIn("skill_type:NOT", g.nodes)
        self.assertNotIn("skill_type:OR", g.nodes)
        self.assertIsNone(self.lua.globals()["SkillType"])

    @unittest.skipUnless((OLD_DATA / "Gems.lua").exists(), "PoB 0.24 checkout unavailable")
    def test_previous_patch(self):
        previous = SkillGraph()
        import_skills(previous, OLD_DATA, self.lua)
        for key in ["skill:WarBannerReservationPlayer", GEM + "WarBanner"]:
            self.assertIn(key, previous.nodes)
            self.assertIn(key, self.graph.nodes)
        for key in ["skill:CyclonePlayer", "skill:CulturalBannerVaalPlayer",
                    "skill:ChannelledBloodiedBladePlayer"]:
            self.assertNotIn(key, previous.nodes)
            self.assertIn(key, self.graph.nodes)
