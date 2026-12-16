"""Opt-in PoB runs for ten classes. Run from the project root as a unittest module."""
import json
import math
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from poegraph.calculator import _prepare
from poegraph.leveling_examples import examples
from poegraph.optimizer import optimize
from poegraph.planner import plan_build
from poegraph.role_check import DEFENCES
from poegraph.store import connect
from tests.test_optimizer import ARMOUR, RING


FOCUS = {"Witch": "spell", "Sorceress": "spell", "Ranger": "projectile", "Mercenary": "projectile"}


class SearchMatrix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.builds = examples()
        cls.db = connect(readonly=True)
        cls.addClassCleanup(cls.db.close)
        # Only the bundled public snapshot participates, never local references.
        cls.enterClassContext(patch("poegraph.passive_meta._include_local", side_effect=lambda data: data))
        cls.enterClassContext(patch("poegraph.passive_meta._published", None))

    def test_two_items_in_two_encounters(self):
        self.assertEqual(len(self.builds), 10)
        for hero, xml in self.builds.items():
            with self.subTest(hero=hero):
                result = optimize(dict(build=xml, items=[RING, ARMOUR], budget=.3, objective="Life", enemy="Boss"))
                self.assertEqual(result["evaluated"], 4)
                self.assertTrue(result["verified"] and result["code"], result["rejected"])
                best = result["ranked"][0]
                self.assertEqual(best["ids"], [2, 1])
                self.assertEqual([row["enemy"] for row in best["scenarios"]], ["None", "Boss"])
                for base, row in zip(result["original"], best["scenarios"], strict=True):
                    self.assertEqual((row["className"], row["level"]), (hero, 17))
                    self.assertEqual(row["stats"]["Life"], base["stats"]["Life"] + 55)
                    self.assertFalse(row["crosscheck"]["failed"])
                export = ET.fromstring(_prepare(result["code"]))
                self.assertEqual(export.find("Build").get("level"), "17")
                print(hero, "gear", len(result["ranked"]), best["score"], flush=True)

    def _plan(self, hero, xml, asc):
        result = plan_build(self.db, dict(build=xml, guide="adaptive", points=4,
                                         focus=FOCUS.get(hero, "melee")), ascendancy=asc)
        self.assertTrue(0 < result["tested"] <= 12)
        rows = result["ascensions"] if asc else [result["winner"], *result["alternatives"]]
        self.assertTrue(rows and rows[0], result["reasons"])
        self.assertEqual(result["level"], 17)
        for row in rows:
            self.assertTrue(math.isfinite(row["score"]))
            self.assertTrue(0 < row["points"] <= (8 if asc else 4))
            self.assertEqual(row["actions"][-1]["delta"], row["delta"])
            for step in row["actions"]:
                for key in DEFENCES:
                    self.assertGreaterEqual(step["delta"][key], -1e-6)
        best = rows[0]
        print(hero, "asc" if asc else "tree", result["tested"], result["rejected"],
              best["ascendancy"], round(best["delta"]["TotalDPS"], 5),
              round(best["delta"]["TotalEHP"], 5), json.dumps([a["id"] for a in best["actions"]]), flush=True)

    def test_four_point_routes(self):
        for hero, xml in self.builds.items():
            with self.subTest(hero=hero):
                self._plan(hero, xml, False)

    def test_ascendancies(self):
        for hero, xml in self.builds.items():
            with self.subTest(hero=hero):
                self._plan(hero, xml, True)


if __name__ == "__main__":
    unittest.main()
