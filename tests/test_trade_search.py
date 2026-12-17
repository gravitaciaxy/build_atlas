import base64
import gzip
import json
import math
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from poegraph.i18n import CYRILLIC, english
from poegraph.trade_search import protect_stats, requirements, trade_search


ROOT = Path(__file__).resolve().parents[1]
DEMO = (ROOT / "data/example.xml").read_text("utf8")
REQUEST = dict(build=DEMO, slot="Weapon 1", objective="TotalDPS", league="Conquerors of Wraeclast",
               currency="exalted", budget=1)


class TradeSearchTests(unittest.TestCase):
    def test_search_does_not_count_the_removed_items_attributes(self):
        remaining = dict(Str=26.8, Dex=21, Int=7, ReqStr=68, ReqDex=51,
                         FireResist=64, ColdResist=75, LightningResist=55)
        current = dict(Str=78, Dex=53, Int=7, FireResist=70, ColdResist=75, LightningResist=75)
        self.assertEqual(requirements(65, remaining)["filters"],
                         {"lvl": {"max": 65}, "str": {"max": 26}, "dex": {"max": 21}, "int": {"max": 7}})
        group = {"type": "weight", "filters": [{"id": str(i)} for i in range(32)]}
        query = {"stats": [group, {"type": "and", "filters": []}]}
        protect_stats(query, current, remaining)
        self.assertEqual(query["stats"][0]["type"], "weight")
        self.assertEqual(len(query["stats"]), 2)
        self.assertEqual({f["id"]: f["value"]["min"] for f in query["stats"][1]["filters"]},
                         {"pseudo.pseudo_total_strength": 42, "pseudo.pseudo_total_dexterity": 30,
                          "pseudo.pseudo_total_fire_resistance": 6, "pseudo.pseudo_total_lightning_resistance": 20})
        self.assertLessEqual(sum(len(g["filters"]) for g in query["stats"]), 28)

    def test_no_invented_affix_for_spare_attributes_or_overcap(self):
        query = {"stats": [{"type": "and", "filters": []}]}
        protect_stats(query, dict(Str=80, Dex=30, FireResist=75, FireResistOverCap=23),
                      dict(Str=71, ReqStr=70, Dex=30, ReqDex=50, FireResist=75))
        self.assertEqual(query["stats"], [{"type": "and", "filters": []}])
        self.assertEqual(requirements(17, dict(Str=0, Int=math.nan))["filters"],
                         {"lvl": {"max": 17}, "str": {"max": 0}})

    def test_missing_attribute_requirements_are_not_zero_on_trade(self):
        stats = dict(Str=121, Dex=98, Int=12)
        for slot in ("Ring 1", "Ring 2", "Ring 3", "Amulet", "Belt", "Jewel 234", "Flask 1",
                     "Charm 2", "Prospero's Coin 1"):
            with self.subTest(slot=slot):
                self.assertEqual(requirements(71, stats, slot=slot), {"filters": {"lvl": {"max": 71}}})
        self.assertEqual(requirements(71, stats, slot="Weapon 2", category="Quiver"),
                         {"filters": {"lvl": {"max": 71}}})
        for slot in ("Weapon 1", "Weapon 2", "Helmet", "Body Armour", "Gloves", "Boots"):
            self.assertEqual(requirements(71, stats, slot=slot)["filters"],
                             {"lvl": {"max": 71}, "str": {"max": 121}, "dex": {"max": 98}, "int": {"max": 12}})

    def test_validate_before_starting_worker(self):
        with patch("poegraph.trade_search._calculate") as worker:
            for change in ({"slot": "Weapon 1 Swap"}, {"objective": "Custom"}, {"league": " "},
                           {"league": "../Standard"}, {"league": "Trade?account=someone"},
                           {"currency": "unknown"}, {"budget": 0}, {"budget": True}, {"budget": -1},
                           {"budget": float("inf")}, {"budget": float("nan")}, {"budget": "1"},
                           {"url": "https://example.org"}, {"build": "<bad/>"}):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    trade_search({**REQUEST, **change})
            worker.assert_not_called()

    def test_no_fallback_to_unfiltered_search_or_private_errors(self):
        for error in ("empty", "unsupported", "weights", "load"):
            with self.subTest(error=error), patch("poegraph.trade_search._calculate", return_value={"error": error}):
                with self.assertRaises(ValueError) as caught:
                    trade_search(REQUEST)
                self.assertNotRegex(english(str(caught.exception)), CYRILLIC)
        with patch("poegraph.trade_search._calculate", side_effect=RuntimeError("private")):
            with self.assertRaises(RuntimeError) as caught:
                trade_search(REQUEST)
            self.assertNotIn("private", str(caught.exception))

    @unittest.skipUnless(os.name == "nt" and (ROOT / ".cache/pob/runtime/lua51.dll").is_file(),
                         "Requires the pinned Windows PoB runtime")
    def test_trade_link_uses_character_level_and_active_weapon_set(self):
        build = (DEMO.replace('level="17" className', 'level="32" className')
                 .replace('weaponSet="1"', 'weaponSet="2"')
                 .replace('name="Weapon 1" itemId="1"', 'name="Weapon 1 Swap" itemId="1"')
                 .replace("</PathOfBuilding2>", "<Notes>private</Notes></PathOfBuilding2>"))
        result = trade_search(dict(REQUEST, build=build))
        url = urlsplit(result["url"])
        self.assertEqual((url.scheme, url.netloc, url.query, url.fragment), ("https", "www.pathofexile.com", "", ""))
        path, token = url.path.rsplit("/", 1)
        self.assertEqual(path, "/trade2/search/poe2/Conquerors%20of%20Wraeclast")
        query = json.loads(gzip.decompress(base64.urlsafe_b64decode(token)))
        self.assertEqual(set(query), {"status", "stats", "filters"})
        self.assertEqual(query["status"]["option"], "securable")
        self.assertNotIn("private", str(query))
        self.assertNotIn("Bastard Sword", str(query))
        filters = query["filters"]
        self.assertEqual(filters["type_filters"]["filters"]["category"]["option"], "weapon.twosword")
        self.assertEqual(filters["trade_filters"]["filters"]["price"], {"option": "exalted", "max": 1})
        self.assertEqual(filters["req_filters"]["filters"]["lvl"]["max"], 32)
        self.assertEqual(set(filters["req_filters"]["filters"]), {"lvl", "str", "dex", "int"})
        self.assertEqual(query["stats"][0]["type"], "weight")
        weights = query["stats"][0]["filters"]
        self.assertGreater(len(weights), 0)
        self.assertTrue(all(math.isfinite(f["value"]["weight"]) for f in weights))
        self.assertIn("explicit.stat_3336890334", {f["id"] for f in weights})
        self.assertEqual(result["filters"], len(weights))
        self.assertEqual((result["skill"], result["level"], result["category"]),
                         ("Charged Slash", 32, "Two Hand Sword"))
