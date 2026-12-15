import unittest

from poegraph.farming import farming
from poegraph.store import DB, connect, latest


@unittest.skipUnless(DB.is_file(), "needs local Atlas data")
class FarmingTests(unittest.TestCase):
    def setUp(self):
        self.db = connect(readonly=True)
        self.addCleanup(self.db.close)
        self.sid = latest(self.db, "1.0")["sid"]
        self.plan = farming(self.db, self.sid)

    def test_map_goals_and_connected_start_paths(self):
        goals = self.plan["goals"]
        self.assertEqual(len(goals["stones"]), 5)
        self.assertEqual([x["name"] for x in goals["xp"]], ["Untainted Paradise"])
        self.assertEqual([x["name"] for x in goals["essences"]], ["The Silent Cave"])
        self.assertEqual(self.plan["tiers"][0], dict(tier=1, level=65))
        self.assertEqual(self.plan["tiers"][-1], dict(tier=16, level=80))
        for path in self.plan["branches"].values():
            self.assertTrue(path)
            parent = "atlas:AtlasGenericStart"
            for step in path:
                self.assertTrue(self.db.execute("SELECT 1 FROM edges WHERE sid=? AND src=? AND dst=? "
                                                "AND rel='ATLAS_CONNECTION'", (self.sid, parent, step["id"])).fetchone())
                parent = step["id"]

    def test_exact_boss_match_only(self):
        targets = {v["item"]: v for v in self.plan["targets"]}
        self.assertEqual(len(targets), 28)
        self.assertNotIn("Headhunter", targets)
        self.assertNotIn("Blessed Bonds", targets)
        self.assertEqual(targets["Heroic Tragedy"]["map"]["name"], "Obscure Island")
        self.assertTrue(targets["Heroic Tragedy"]["map"]["noXP"])
        self.assertIsNone(targets["Heroic Tragedy"]["wikiDate"])
        self.assertIn("oldid=", targets["Darkness Enthroned"]["url"])
        self.assertEqual(targets["Darkness Enthroned"]["boss"], "Vessel of Kulemak")
        self.assertIsNone(farming(self.db, -1))
