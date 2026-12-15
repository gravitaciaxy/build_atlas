import json
import unittest
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
WORLD = ROOT / ".cache/pob/src/Data/WorldAreas.lua"


class LaterActsRoutesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = json.loads((ROOT / "data/routes36.json").read_text("utf-8"))
        cls.zones = {row["name"]: row for row in cls.rows}

    def test_log_names_and_steps(self):
        aliases = {}
        self.assertEqual(len(self.rows), len(self.zones))
        self.assertEqual(len(self.rows), len({row["zone_id"] for row in self.rows}))
        for name, row in self.zones.items():
            with self.subTest(zone=name):
                self.assertIn(row["act"], (3, 4, 5, 6))
                self.assertEqual(urlsplit(row["source"]).scheme, "https")
                for alias in [name, *row["aliases"]]:
                    key = alias.strip().casefold().removeprefix("the ")
                    self.assertTrue(key)
                    self.assertEqual(aliases.setdefault(key, name), name)
                self.assertTrue(row["steps"])
                for step in row["steps"]:
                    self.assertIsInstance(step["optional"], bool)
                    self.assertIsInstance(step["reward"], str)
                    self.assertRegex(step["text"], "[А-Яа-яЁё]")
                    self.assertRegex(step["text"], "[a-zA-Z]")
                    self.assertLessEqual(len(step["text"]), 80)
                    if step["to"] is not None:
                        self.assertIn(step["to"], self.zones)
                        self.assertIn(step["to"], step["text"])
                        self.assertNotEqual(step["to"], name)
                        self.assertIsNone(step["objective"])

    def test_all_objectives_require_manual_confirmation_once(self):
        campaign = json.loads((ROOT / "data/campaign.json").read_text("utf-8"))
        expected = {r["id"]: (r["act"], r["area"]) for r in campaign if 3 <= r["act"] <= 6}
        found = {}
        for name, row in self.zones.items():
            for step in row["steps"]:
                if key := step["objective"]:
                    self.assertNotIn(key, found)
                    self.assertTrue(step["reward"])
                    self.assertIsNone(step["to"])
                    found[key] = (row["act"], name)
        self.assertEqual(found, expected)

    def destinations(self, name, optional=True):
        return {s["to"] for s in self.zones[name]["steps"]
                if s["to"] and (optional or not s["optional"])}

    def test_reachable_with_and_without_detours(self):
        def reachable(optional):
            pending, seen = {"Sandswept Marsh"}, set()
            while pending:
                zone = pending.pop()
                seen.add(zone)
                pending.update(self.destinations(zone, optional) - seen)
            return seen

        self.assertEqual(reachable(True), set(self.zones))
        main = reachable(False)
        self.assertIn("The Ziggurat Refuge", main)
        self.assertTrue({"The Azak Bog", "Journey's End", "Blighted Crypt"}.isdisjoint(main))

    def test_campaign_junctions(self):
        self.assertIn("The Matlan Waterways", self.destinations("Jungle Ruins", False))
        self.assertIn("The Azak Bog", self.destinations("The Matlan Waterways"))
        self.assertEqual(self.destinations("Infested Barrens"), {"Chimeral Wetlands"})
        self.assertEqual(self.destinations("Kingsmarch", False), {
            "Whakapanu Island", "Abandoned Prison", "Shrike Island",
            "Arastas", "Ngakanu", "Oriath Harbour",
        })
        dreams = [s["to"] for s in self.zones["Corrupted Expanse"]["steps"] if s["to"]]
        self.assertEqual(set(dreams[:-1]), {"Asala's Dream", "Doryani's Dream", "Tavakai's Dream"})
        self.assertEqual(dreams[-1], "Oriana's Dream")
        for dream in dreams[:-1]:
            self.assertEqual(self.destinations(dream, False), {"Corrupted Expanse"})

    @unittest.skipUnless(WORLD.is_file(), "PoB 0.26 checkout unavailable")
    def test_names_and_levels_match_pob(self):
        from poegraph.luautil import runtime

        lua = runtime()
        areas = lua.table()
        lua.execute(WORLD.read_text("utf-8-sig"))(areas)
        for name, row in self.zones.items():
            with self.subTest(zone=name):
                key = row["zone_id"]
                if name == "The Ziggurat Refuge":
                    # The endgame hub is absent from the pinned campaign data.
                    self.assertIsNone(key)
                    self.assertIsNone(row["area_level"])
                    continue
                area = areas[key]
                self.assertEqual((area.baseName, area.act), (name, row["act"]))
                self.assertEqual(row["area_level"], None if key.endswith("_town") else area.level)
