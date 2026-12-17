import json
import sqlite3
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
        self.assertEqual([x["name"] for x in goals["chests"]], ["Vaults of Kamasa"])
        self.assertEqual([x["name"] for x in goals["gold"]], ["Castaway"])
        self.assertEqual([x["name"] for x in goals["rares"]], ["The Fractured Lake"])
        self.assertEqual([x["name"] for x in goals["omens"]], ["The Viridian Wildwood"])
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
        self.assertIn("Fine Belt", targets["Darkness Enthroned"]["bases"])
        self.assertIsNone(farming(self.db, -1))


class FarmingEvidenceTests(unittest.TestCase):
    def test_map_names_and_partial_stats_do_not_claim_rewards(self):
        with sqlite3.connect(":memory:") as db:
            self.addCleanup(db.close)
            db.row_factory = sqlite3.Row
            db.executescript("""
                CREATE TABLE nodes(sid, id, kind, name, props);
                CREATE TABLE edges(sid, src, dst, rel);
                INSERT INTO nodes VALUES(7,'waystone:1','waystone','T1','{"tier":1,"level":65}');
            """)
            for name, stat in [
                ("Castaway", "Contains buried treasure"),
                ("The Silent Cave", "Rare Monsters trapped in Essences"),
                ("Untainted Paradise", "200% increased Experience gain"),
                ("Vaults of Kamasa", "All Chests are Magic or Rare"),
                ("The Fractured Lake", "Rare Monsters Are Mirrored"),
                ("The Viridian Wildwood", "Shrouded in Darkness"),
            ]:
                db.execute("INSERT INTO nodes VALUES(7,?,'atlas_map',?,?)",
                           (name, name, json.dumps({"stats": [stat], "bosses": []})))
            self.assertFalse(any(farming(db, 7)["goals"].values()))
