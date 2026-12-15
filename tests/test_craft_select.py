"""Contract for the interactive PoB crafting pool and its next-level hints."""
import unittest

from poegraph.craft import craft_pool
from poegraph.store import DB, connect, latest


@unittest.skipUnless(DB.is_file(), "Requires a local graph")
class CraftSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = connect(readonly=True)
        cls.addClassCleanup(cls.db.close)
        cls.sid = latest(cls.db, "1.0")["sid"]

    def test_ruby_ring_current_and_future_are_distinct(self):
        args = self.db, self.sid, "base:Ruby Ring"
        result = craft_pool(*args, 17)
        self.assertEqual(len(result["mods"]), 66)
        self.assertEqual(result["source"], "Data/ModItem.lua")
        life = [m for m in result["mods"] if "maximum Life" in m["name"]]
        self.assertEqual([(m["affix"], m["level"]) for m in life],
                         [("Hale", 1), ("Healthy", 6), ("Sanguine", 16)])
        self.assertTrue(all(m["group"] == "IncreasedLife" and m["tag"] == "ring" for m in life))
        future = result["future"]
        # A text match on minion life unlocks before the next rank in the player's group.
        self.assertEqual(next(m["level"] for m in future if "maximum Life" in m["name"]), 18)
        self.assertEqual(next(m["level"] for m in future if m["group"] == "IncreasedLife"), 24)
        self.assertTrue(all(17 < m["level"] <= 100 and m["weight"] > 0 for m in future))
        self.assertFalse({m["id"] for m in result["mods"]}.intersection(m["id"] for m in future))
        full = craft_pool(*args, 100)
        self.assertEqual(full["future"], [])
        self.assertCountEqual([m["id"] for m in full["mods"]], [m["id"] for m in result["mods"] + future])

    def test_occupied_group_excludes_its_future_ranks_and_archives_keep_own_levels(self):
        pool = craft_pool(self.db, self.sid, "base:Ruby Ring", 15, ["IncreasedLife"])
        self.assertFalse(any(m["group"] == "IncreasedLife" for m in pool["mods"] + pool["future"]))
        old = craft_pool(self.db, latest(self.db, "0.2")["sid"], "base:Ruby Ring", 15)
        self.assertIsNone(old["gamePool"])
        self.assertEqual(next(m["level"] for m in old["mods"] if m["id"] == "mod:IncreasedLife3"), 11)
