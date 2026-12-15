import json
import unittest
from pathlib import Path
from urllib.parse import urlsplit


CAMPAIGN = Path(__file__).resolve().parents[1] / "data" / "campaign.json"


class CampaignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rewards = json.loads(CAMPAIGN.read_text(encoding="utf-8"))
        cls.by_id = {row["id"]: row for row in cls.rewards}

    def test_schema_and_provenance(self):
        self.assertIsInstance(self.rewards, list)
        self.assertEqual(len(self.by_id), len(self.rewards))
        locations = set()
        for row in self.rewards:
            with self.subTest(reward=row["id"]):
                self.assertRegex(row["id"], r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
                self.assertIs(type(row["act"]), int)
                self.assertIn(row["act"], range(1, 7))
                self.assertIn(row["kind"], {"boss", "event", "quest"})
                key = (row["act"], row["area"], row["objective"])
                self.assertNotIn(key, locations)
                locations.add(key)
                for field in ("area", "objective"):
                    self.assertRegex(row[field], "[a-zA-Z]")
                self.assertRegex(row["reward"], "[а-яА-ЯёЁ]")
                for field in ("passive_points", "weapon_set_points", "ascendancy_points"):
                    self.assertIs(type(row[field]), int)
                    self.assertGreaterEqual(row[field], 0)
                self.assertLessEqual(row["weapon_set_points"], row["passive_points"])
                self.assertIsInstance(row["sources"], list)
                self.assertTrue(row["sources"])
                for source in row["sources"]:
                    url = urlsplit(source)
                    self.assertEqual(url.scheme, "https")
                    self.assertTrue(url.hostname and url.path)

    def test_1_0_passive_rewards_once_per_encounter(self):
        # A weapon-set point is already part of the passive budget.
        routes = {
            1: {"crowbell", "lost-lute"},
            2: {"kabala", "traditions-toll"},
            3: {"mighty-silverfist", "blood-sacrifice"},
            4: {"omniphobia", "yama"},
            5: {"thrax", "armando"},
            6: {"oriana", "the-beast"},
        }
        for act, ids in routes.items():
            with self.subTest(act=act):
                pairs = {
                    row["id"]: (row["passive_points"], row["weapon_set_points"])
                    for row in self.rewards if row["act"] == act and row["passive_points"]
                }
                self.assertEqual(pairs, {key: (2, 2) for key in ids})
        self.assertEqual(sum(r["passive_points"] for r in self.rewards), 24)
        self.assertIn("Дориани", self.by_id["the-beast"]["condition"])

    def test_early_bosses_and_turn_ins(self):
        for key, kind, area, objective in (
            ("crowbell", "boss", "Hunting Grounds", "The Crowbell"),
            ("lost-lute", "quest", "Ogham Farmlands", "The Lost Lute"),
            ("kabala", "boss", "Keth", "Kabala, Constrictor Queen"),
            ("traditions-toll", "quest", "Deshar", "Tradition's Toll"),
        ):
            row = self.by_id[key]
            self.assertEqual((row["kind"], row["area"], row["objective"]), (kind, area, objective))
        self.assertIn("Una's Lute", self.by_id["lost-lute"]["condition"])
        self.assertIn("Final Letter", self.by_id["traditions-toll"]["condition"])

    def test_early_permanent_bonuses(self):
        for key, act, bonus in (
            ("beira", 1, "+10% к сопротивлению холоду"),
            ("king-in-the-mists", 1, "+30 к духу"),
            ("candlemass", 1, "+20 к максимуму здоровья"),
            ("finding-the-forge", 1, "верстак"),
            ("ancient-vows", 2, "+1 ячейка оберега"),
            ("sisters-of-garukhan", 2, "+10% к сопротивлению молнии"),
        ):
            row = self.by_id[key]
            self.assertEqual(row["act"], act)
            self.assertIn(bonus, row["reward"])
            self.assertEqual(row["passive_points"], 0)
        self.assertIn("Kabala Clan Relic", self.by_id["ancient-vows"]["condition"])
        self.assertIn("Sun Clan Relic", self.by_id["ancient-vows"]["condition"])

    def test_ascendancy_separate_from_passives(self):
        trials = {r["id"]: r for r in self.rewards if r["ascendancy_points"]}
        self.assertEqual(set(trials), {"ascent-to-power", "trials-of-chaos"})
        for row in trials.values():
            self.assertEqual(row["ascendancy_points"], 2)
            self.assertEqual(row["passive_points"], 0)
            self.assertTrue(row["condition"])
