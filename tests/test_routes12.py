import json
import unittest
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
WORLD = ROOT / ".cache/pob/src/Data/WorldAreas.lua"


class FirstActsRoutesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = json.loads((ROOT / "data/routes12.json").read_text("utf-8"))
        cls.by_id = {row["zone_id"]: row for row in cls.rows}
        cls.by_name = {row["name"]: row for row in cls.rows}
        rewards = json.loads((ROOT / "data/campaign.json").read_text("utf-8"))
        cls.objectives = {r["id"]: r["area"] for r in rewards if r["act"] in (1, 2)}

    def test_routes_and_destinations(self):
        self.assertEqual(len(self.rows), len(self.by_name))
        self.assertEqual(len(self.rows), len(self.by_id))
        destinations = set(self.by_name) | {"Sandswept Marsh"}
        aliases = {}
        for row in self.rows:
            with self.subTest(zone=row["name"]):
                self.assertIn(row["act"], (1, 2))
                self.assertIsInstance(row["aliases"], list)
                for alias in [row["name"], *row["aliases"]]:
                    normalized = alias.strip().casefold().removeprefix("the ")
                    self.assertTrue(normalized)
                    self.assertEqual(aliases.setdefault(normalized, row["name"]), row["name"])
                self.assertEqual(urlsplit(row["source"]).scheme, "https")
                self.assertTrue(row["steps"])
                for step in row["steps"]:
                    self.assertRegex(step["text"], "[а-яА-ЯёЁ]")
                    self.assertRegex(step["text"], "[A-Za-z]")
                    self.assertIs(type(step["optional"]), bool)
                    self.assertIsInstance(step["reward"], str)
                    if step["to"] is not None:
                        self.assertIn(step["to"], destinations)
                        self.assertNotEqual(step["to"], row["name"])
                        self.assertIsNone(step["objective"])
                        self.assertEqual(step["reward"], "")

    def test_objectives_are_manual_and_counted_once(self):
        found = {}
        for row in self.rows:
            for step in row["steps"]:
                key = step["objective"]
                if key is not None:
                    self.assertNotIn(key, found)
                    self.assertTrue(step["reward"])
                    self.assertIsNone(step["to"])
                    found[key] = row["name"]
        self.assertEqual(found, self.objectives)
        for key in ("lost-lute", "traditions-toll", "kabala", "crowbell"):
            zone = self.by_name[found[key]]
            task = next(s for s in zone["steps"] if s["objective"] == key)
            self.assertIn("прочитай", task["text"])

    def test_quarry_to_mine_and_caravan(self):
        quarry, mine = self.by_id["G2_10_1"], self.by_id["G2_10_2"]
        self.assertEqual((quarry["name"], quarry["area_level"]), ("Mawdun Quarry", 17))
        self.assertEqual((mine["name"], mine["area_level"]), ("Mawdun Mine", 18))
        self.assertEqual(quarry["steps"][-1]["to"], mine["name"])
        self.assertFalse(quarry["steps"][-1]["optional"])
        actions = [s for s in mine["steps"] if not s["optional"]]
        rudja = next(i for i, s in enumerate(actions) if "Rudja" in s["text"])
        risu = next(i for i, s in enumerate(actions) if "Risu" in s["text"])
        self.assertLess(rudja, risu)
        self.assertIsNone(actions[rudja]["to"])
        self.assertIsNone(actions[risu]["to"])
        self.assertEqual(actions[-1]["to"], self.by_id["G2_town"]["name"])

    @unittest.skipUnless(WORLD.is_file(), "PoB 0.26 checkout unavailable")
    def test_areas_match_pinned_world_data(self):
        from poegraph.luautil import runtime

        lua = runtime()
        areas = lua.table()
        lua.execute(WORLD.read_text("utf-8-sig"))(areas)
        for key, row in self.by_id.items():
            with self.subTest(zone=key):
                area = areas[key]
                self.assertEqual(row["name"], area.baseName)
                self.assertEqual(row["act"], area.act)
                level = None if key.endswith("_town") else area.level
                self.assertEqual(row["area_level"], level)
        # A few campaign locations have multiple internal IDs but log the
        # same name. The tracker handles those via the zone name lookup.
        for key, area in areas.items():
            if key.startswith(("G1_", "G2_")) and not key.endswith("_WorldMap"):
                self.assertIn(area.baseName, self.by_name)
