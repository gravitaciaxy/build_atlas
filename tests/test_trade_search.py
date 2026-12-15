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
from poegraph.trade_search import trade_search


ROOT = Path(__file__).resolve().parents[1]
DEMO = (ROOT / "data/example.xml").read_text("utf8")
REQUEST = dict(build=DEMO, slot="Weapon 1", objective="TotalDPS", league="Conquerors of Wraeclast",
               currency="exalted", budget=1)


class TradeSearchTests(unittest.TestCase):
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
        self.assertEqual(query["stats"][0]["type"], "weight")
        weights = query["stats"][0]["filters"]
        self.assertGreater(len(weights), 0)
        self.assertTrue(all(math.isfinite(f["value"]["weight"]) for f in weights))
        self.assertIn("explicit.stat_3336890334", {f["id"] for f in weights})
        self.assertEqual(result["filters"], len(weights))
        self.assertEqual((result["skill"], result["level"], result["category"]),
                         ("Charged Slash", 32, "Two Hand Sword"))
