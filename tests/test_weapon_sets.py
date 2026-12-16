import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from poegraph.calculator import _prepare
from poegraph.optimizer import _set_result, optimize


ROOT = Path(__file__).resolve().parents[1]
DEMO = (ROOT / "data/example.xml").read_text("utf8")
ITEMS = json.loads((ROOT / "data/example-sets.json").read_text("utf8"))
PAYLOAD = {"mode": "sets", "build": DEMO, **ITEMS}


def _snapshot(**kwargs):
    base = dict(level=17, className="Duelist", enemyLevel=17, weaponSet=1, mainGroup=1,
                skill="Charged Slash", disabled=False, requiredLevel=16, stats={"TotalDPS": 10},
                warnings=[], crosscheck={"skipped": [], "failed": []},
                items={"Weapon 1": "A", "Weapon 2": "B", "Belt": "C"},
                weaponTypes={"Weapon 1": "One Hand Sword", "Weapon 2": "One Hand Sword"},
                passives={"connected": True, "asc": 0, "secondary": 0, "spent": 1, "extra": 0,
                          "paid": [1], "weapon": [0, 0, 0]})
    return {**base, **kwargs}


class SetValidationTests(unittest.TestCase):
    def test_bad_text_and_mode_options_are_rejected_before_launch(self):
        with patch("poegraph.optimizer._calculate") as worker:
            for changes in ({"dualMain": ""}, {"dualOff": 8}, {"strict": 0}, {"enemy": "boss1"},
                            {"twoHand": "bad item"}, {"dualOff": ITEMS["dualOff"] + "\0"},
                            {"dualMain": ITEMS["dualMain"] + "\n" + ITEMS["dualOff"]},
                            {"objective": "Life"}, {"items": []}, {"tree": {}}, {"build": ""}):
                with self.subTest(changes=changes), self.assertRaises(ValueError):
                    optimize({**PAYLOAD, **changes})
            worker.assert_not_called()

    def test_only_intended_vacancy_is_allowed_and_reimport_is_mandatory(self):
        base = _snapshot()
        def candidate(**changes):
            props = {"items": {"Weapon 1": "Two", "Belt": "C"},
                     "weaponTypes": {"Weapon 1": "Two Hand Sword"}, **changes}
            return _set_result("twoHand", [base], [_snapshot(**props)], True, "")
        with patch("poegraph.optimizer._reimport", return_value={"verified": True, "code": "ok"}) as confirm:
            self.assertTrue(candidate()["eligible"])
            for bad in ({"items": {"Weapon 1": "Two"}}, {"weaponTypes": base["weaponTypes"]},
                        {"mainGroup": 2}, {"skill": "Different"}, {"requiredLevel": 18},
                        {"warnings": ["unsupported"]}, {"enemyLevel": 60},
                        {"stats": {"TotalDPS": 1, "Dex": 12, "ReqDex": 16}}):
                self.assertFalse(candidate(**bad)["eligible"])
            self.assertEqual(confirm.call_count, 1)
        with patch("poegraph.optimizer._reimport", side_effect=RuntimeError("unstable")):
            unstable = candidate()
        self.assertFalse(unstable["verified"])
        self.assertIsNone(unstable["score"])
        self.assertTrue(unstable["reasons"])


@unittest.skipUnless(os.name == "nt" and (ROOT / ".cache/pob/runtime/lua51.dll").is_file(),
                     "requires the pinned PoB2 Windows runtime")
class PoBSetTests(unittest.TestCase):
    def test_both_loadouts_reimported_and_worst_scenario_scored(self):
        result = optimize({**PAYLOAD, "enemy": "Boss"})
        self.assertNotIn("<PathOfBuilding2", json.dumps(result, allow_nan=False))
        self.assertTrue(result["verified"])
        self.assertEqual(result["winner"], "dual")
        self.assertNotIn("Weapon 2", result["original"][0]["items"])
        dual, two = result["variants"]
        for variant, values in ((dual, [52.13963615, 38.06122755]), (two, [41.862631, 31.1644435])):
            self.assertFalse(variant["warnings"])
            self.assertFalse(variant["reasons"])
            self.assertTrue(variant["eligible"])
            self.assertTrue(variant["code"])
            self.assertEqual(variant["score"], min(variant["values"]))
            for row, expected in zip(variant["scenarios"], values, strict=True):
                self.assertAlmostEqual(row["stats"]["TotalDPS"], expected, places=5)
                self.assertEqual(row["stats"]["Life"], 334)
                self.assertEqual(row["skill"], "Charged Slash")
                self.assertFalse(row["crosscheck"]["failed"])
                self.assertIn("AverageHit.1", [c["stat"] for c in row["crosscheck"]["checks"]])
        self.assertIn("AverageHit.2", [c["stat"] for c in dual["scenarios"][0]["crosscheck"]["checks"]])
        self.assertLess(dual["scenarios"][0]["stats"]["AverageDamage"],
                        two["scenarios"][0]["stats"]["AverageDamage"])

    def test_active_second_set_can_be_cleared_without_touching_first(self):
        root = ET.fromstring(DEMO)
        slots = root.find("Items/ItemSet")
        slots.set("weaponSet", "2")
        for index, key in enumerate(("dualMain", "dualOff"), 1):
            item = ET.SubElement(root.find("Items"), "Item", id=str(index + 4))
            item.text = "\n" + ITEMS[key] + "\n"
            ET.SubElement(slots, "Slot", name=f"Weapon {index} Swap", itemId=str(index + 4))
        xml = ET.tostring(root, encoding="unicode")
        low = "Rarity: Normal\nShortsword\nImplicits: 0"
        result = optimize({**PAYLOAD, "build": xml, "dualMain": low, "dualOff": low})
        self.assertTrue(result["verified"])
        self.assertEqual(result["winner"], "twoHand")
        self.assertEqual(result["original"][0]["items"]["Weapon 2"], "Broadsword")
        after = result["variants"][1]
        self.assertNotIn("Weapon 2", after["scenarios"][0]["items"])
        saved = ET.fromstring(_prepare(after["code"]))
        active = saved.find("Items/ItemSet")
        self.assertEqual(active.get("weaponSet"), "2")
        self.assertEqual(active.find("Slot[@name='Weapon 1']").get("itemId"), "1")
        self.assertEqual(active.find("Slot[@name='Weapon 2 Swap']").get("itemId"), "0")
        self.assertEqual(slots.find("Slot[@name='Weapon 2 Swap']").get("itemId"), "6")

    def test_high_requirements_and_unknown_lines_are_visible_but_excluded(self):
        result = optimize({**PAYLOAD, "dualOff": "Rarity: Normal\nCharred Shortsword\nImplicits: 0",
                           "twoHand": ITEMS["twoHand"] + "\nCompletely unsupported text"})
        first, second = result["variants"]
        self.assertIsNone(result["winner"])
        self.assertTrue(first["scenarios"])
        self.assertTrue(any("уровень" in r for r in first["reasons"]))
        self.assertTrue(any("Dex" in r for r in first["reasons"]))
        self.assertTrue(any("Completely unsupported text" in w for w in second["warnings"]))
        self.assertFalse(second["eligible"])

    def test_wrong_item_base_is_not_a_valid_set(self):
        result = optimize({**PAYLOAD, "dualOff": ITEMS["twoHand"], "twoHand": ITEMS["dualMain"],
                           "strict": False})
        self.assertFalse(result["verified"])
        self.assertIsNone(result["winner"])
        for entry in result["variants"]:
            self.assertEqual(entry["scenarios"], [])
            self.assertEqual(entry["values"], [None])
            self.assertFalse(entry["eligible"])
            self.assertIn("Sword", entry["reasons"][0])
