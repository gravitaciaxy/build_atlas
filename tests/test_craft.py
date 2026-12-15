import json
import unittest
from collections import Counter
from pathlib import Path

from poegraph.craft import import_craft
from poegraph.items import import_items
from poegraph.luautil import runtime
from poegraph.store import Graph, encode
from poegraph.tree import import_tree


CACHE = Path(__file__).resolve().parents[1] / ".cache"
OLD, NEW = CACHE / "pob-0.24/src", CACHE / "pob/src"
PREFIX = "Metadata/Items/Currency/"


class CraftTests(unittest.TestCase):
    def check_version(self, src, tree, currency_count, recipe_count, outcome_count, mod_count):
        g, lua = Graph(), runtime()
        import_tree(g, src, tree, lua)
        import_items(g, src / "Data", lua)
        before = set(g.nodes)
        import_craft(g, src / "Data", lua)
        added = set(g.nodes) - before
        self.assertEqual(Counter(g.nodes[key].kind for key in added), {
            "currency": currency_count, "essence": 82, "liquid_emotion": 26,
            "emotion": 13, "verisium_recipe": recipe_count,
        })
        self.assertFalse({x for a, _, b, _ in g.edges for x in (a, b) if x not in g.nodes})
        counts = Counter(rel for _, rel, _, _ in g.edges)
        self.assertEqual(counts["CRAFT_DATA"], 108)
        self.assertEqual(counts["ESSENCE_MOD"], mod_count)
        self.assertEqual(counts["EMOTION_MOD"], 96)
        self.assertEqual(counts["EMOTION_FOR_JEWEL"], 96)

        life = PREFIX + "CurrencyLesserEssenceLife"
        self.assertIn(("currency:" + life, "CRAFT_DATA", "essence:" + life, "{}"), g.edges)
        for item, mod in (("Helmet", "IncreasedLife3"), ("Ring", "IncreasedLife2")):
            self.assertIn(("essence:" + life, "ESSENCE_MOD", "mod:" + mod,
                           encode({"itemType": item})), g.edges)
        delirium = g.nodes["essence:" + PREFIX + "CurrencyCorruptedEssenceDelirium"]
        self.assertEqual(json.loads(delirium.props)["mods"]["Body Armour"], "EssenceGrantedPassive")
        self.assertNotIn("mod:EssenceGrantedPassive", g.nodes)

        for radius, token, base, mod in (
            (False, "DistilledEmotion1", "Ruby", "JewelArmour"),
            (True, "DistilledEmotionTimeLost1", "Time-Lost Ruby", "JewelRadiusArmour"),
        ):
            key = "liquid_emotion:" + PREFIX + token
            self.assertIn((key, "EMOTION_FOR_JEWEL", "base:" + base,
                           encode({"slot": "Prefix", "modId": mod})), g.edges)
            self.assertIn((key, "EMOTION_MOD", "mod:Jewel:" + mod,
                           encode({"colour": "Ruby", "radiusJewel": radius, "slot": "Prefix"})), g.edges)
            self.assertIn((key, "EMOTION_FAMILY", "emotion:Ire", "{}"), g.edges)

        recipes = [json.loads(g.nodes[key].props) for key in added if key.startswith("verisium_recipe:")]
        self.assertEqual(sum(len(r["outcomes"]) for r in recipes), outcome_count)
        triskelion = "verisium_recipe:Shattered Triskelion"
        self.assertEqual(len(json.loads(g.nodes[triskelion].props)["outcomes"]), 2)
        self.assertFalse(any(a == triskelion and r == "VERISIUM_OUTCOME" for a, r, _, _ in g.edges))
        bow = "verisium_recipe:Zealot Bow"
        self.assertIn(("base:Zealot Bow", "HAS_VERISIUM_RECIPE", bow, "{}"), g.edges)
        dest = "Metadata/Items/Weapons/TwoHandWeapons/Bows/FourBowVerisium8"
        self.assertIn((bow, "VERISIUM_OUTCOME", "base:Runeforged Zealot Bow",
                       encode({"baseTypeId": dest})), g.edges)
        return g

    @unittest.skipUnless((NEW / "Data/Essence.lua").is_file(), "PoB 0.26 checkout unavailable")
    def test_current_craft_without_passive_recipes(self):
        g = self.check_version(NEW, "1_0", 468, 554, 810, 761)
        self.assertFalse(any(r == "ANOINT_REQUIRES" for _, r, _, _ in g.edges))
        self.assertIn(("essence:" + PREFIX + "CurrencyLesserEssenceCaster", "ESSENCE_MOD",
                       "mod:MoreSpellDamageOnFocus2", encode({"itemType": "Focus"})), g.edges)

    @unittest.skipUnless((OLD / "Data/Essence.lua").is_file(), "PoB 0.24 checkout unavailable")
    def test_old_craft_including_repeated_emotions(self):
        g = self.check_version(OLD, "0_5", 448, 496, 718, 697)
        recipes = {}
        for a, r, b, props in g.edges:
            if r == "ANOINT_REQUIRES":
                recipes.setdefault(a, {})[b.removeprefix("emotion:")] = json.loads(props)["count"]
        self.assertEqual(len(recipes), 875)
        for key, counts in recipes.items():
            self.assertEqual(counts, Counter(json.loads(g.nodes[key].props)["recipe"]))
        self.assertIn(("essence:" + PREFIX + "CurrencyLesserEssenceCaster", "ESSENCE_MOD",
                       "mod:SpellDamageOnWeapon2", encode({"itemType": "Focus"})), g.edges)
