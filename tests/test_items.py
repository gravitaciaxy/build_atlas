import json
import unittest
from collections import Counter
from pathlib import Path

from poegraph.items import _rolls, import_items
from poegraph.luautil import runtime


CACHE = Path(__file__).resolve().parents[1] / ".cache"
DATA = CACHE / "pob/src/Data"
OLD_DATA = CACHE / "pob-0.24/src/Data"


class ItemGraph:
    def __init__(self):
        self.nodes = {}
        self.edges = {}
        self.counts = Counter()

    def node(self, id, kind, name, props=None, source=""):
        if not name or not source or id in self.nodes or not id.startswith(kind + ":"):
            raise AssertionError((id, kind, name, source))
        json.dumps(props, allow_nan=False, sort_keys=True)
        self.nodes[id] = props
        self.counts[kind] += 1

    def edge(self, src, rel, dst, props=None, source=""):
        if src not in self.nodes or dst not in self.nodes or not source:
            raise AssertionError((src, rel, dst, source))
        if (src, rel, dst) in self.edges:
            raise AssertionError(("duplicate", src, rel, dst))
        self.edges[src, rel, dst] = props


class RollTests(unittest.TestCase):
    def test_signed_and_multiple_ranges(self):
        self.assertEqual(_rolls(["{variant:1,3}-(20-5)% to resistances", "Adds (1.5-2) to 4"]), [
            {"line": 1, "min": -20, "max": -5, "percent": True},
            {"line": 2, "min": 1.5, "max": 2, "percent": False},
            {"line": 2, "min": 4, "max": 4, "percent": False},
        ])


@unittest.skipUnless((DATA / "ModItem.lua").is_file(), "PoB 0.26 checkout unavailable")
class ItemImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.g = ItemGraph()
        cls.lua = runtime()
        import_items(cls.g, DATA, cls.lua)

    def test_complete_pinned_snapshot(self):
        self.assertEqual(self.g.counts, {"base": 1910, "item_type": 33, "item_tag": 112,
                                         "unique": 443, "mod": 10515, "rune": 318})
        pools = Counter(v["pool"] for k, v in self.g.nodes.items() if k.startswith("mod:"))
        self.assertEqual(pools["Item"], 2672)
        self.assertEqual(pools["ItemExclusive"], 6427)
        self.assertEqual(pools["AssassinCoin"], 319)
        self.assertIsNone(self.lua.globals()["data"])

    def test_requirements_and_base_links(self):
        g = self.g
        self.assertEqual(g.nodes["base:Broadsword"]["req"], {"level": 5, "str": 8, "dex": 9})
        self.assertIn(("base:Broadsword", "HAS_TYPE", "item_type:One Hand Sword"), g.edges)
        self.assertIn(("base:Broadsword", "HAS_TAG", "item_tag:sword"), g.edges)
        self.assertIn(("base:Champion Cuirass", "CAN_TRANSFORM_TO",
                       "base:Runeforged Champion Cuirass"), g.edges)
        rings = [v for k, v in g.nodes.items() if k.startswith("base:Two-Stone Ring:")]
        self.assertEqual(len({v["baseTypeId"] for v in rings}), 3)
        self.assertEqual(len({v["implicit"] for v in rings}), 3)

    def test_uniques_and_ambiguity(self):
        g = self.g
        self.assertTrue(all(v["baseNames"] for k, v in g.nodes.items() if k.startswith("unique:")))
        self.assertEqual(len(g.nodes["unique:Prism of Belief"]["variants"]), 446)
        self.assertIn(("unique:Call of the Brotherhood", "HAS_BASE", "base:Topaz Ring"), g.edges)
        self.assertEqual(g.nodes["unique:Call of the Brotherhood"]["level"], 32)
        self.assertEqual(g.edges["unique:Seeing Stars", "HAS_VARIANT_BASE",
                                 "base:Marching Mace"]["condition"], "{variant:3}")
        self.assertEqual(sum(1 for s, rel, _ in g.edges if s == "unique:Berek's Grip"
                             and rel == "POSSIBLE_BASE"), 3)
        self.assertEqual(sum(k.startswith("unique:Grand Spectrum:") for k in g.nodes), 3)

    def test_mod_pools_and_ordered_weights(self):
        g = self.g
        mod = g.nodes["mod:MovementVelocity3"]
        self.assertEqual((mod["level"], mod["group"]), (33, "MovementVelocity"))
        self.assertEqual(mod["rolls"], [{"line": 1, "min": 20, "max": 20, "percent": True}])
        self.assertEqual(g.edges["mod:IncreasedEvasionRating1", "WEIGHT_FOR_TAG",
                                 "item_tag:body_armour"], {"position": 1, "weight": 0})
        self.assertEqual(g.edges["mod:IncreasedEvasionRating1", "WEIGHT_FOR_TAG",
                                 "item_tag:ring"], {"position": 2, "weight": 1})
        self.assertIn("mod:Charm:FlaskChargesAddedIncreasePercent1", g.nodes)
        self.assertIn("mod:Flask:FlaskChargesAddedIncreasePercent1", g.nodes)
        exclusive = g.nodes["mod:UniqueNearbyAlliesAddedPhysicalDamage1"]
        self.assertEqual(exclusive["weightKey"], [])
        self.assertEqual([(r["min"], r["max"]) for r in exclusive["rolls"]], [(6, 10), (12, 17)])

    def test_rune_effects_are_conditional(self):
        effects = self.g.nodes["rune:Desert Rune"]["effects"]
        self.assertEqual(effects["weapon"]["lines"], ["Adds 7 to 11 Fire Damage"])
        self.assertEqual(effects["weapon"]["bonded"]["lines"], ["30% increased Ignite Magnitude"])
        self.assertNotEqual(effects["wand"]["lines"], effects["weapon"]["lines"])

    @unittest.skipUnless((OLD_DATA / "ModItem.lua").is_file(), "PoB 0.24 checkout unavailable")
    def test_older_name_keyed_bases_preserve_variants(self):
        old = ItemGraph()
        import_items(old, OLD_DATA, self.lua)
        self.assertEqual(old.counts["base"], 1834)
        self.assertEqual(old.counts["mod"], 9083)
        self.assertIn("base:Rusted Cuirass", old.nodes)
        self.assertNotIn("baseTypeId", old.nodes["base:Rusted Cuirass"])
        self.assertEqual(len({v["implicit"] for k, v in old.nodes.items()
                              if k.startswith("base:Two-Stone Ring:")}), 3)
        self.assertNotIn("item_type:Prospero's Coin", old.nodes)
