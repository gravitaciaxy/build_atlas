import base64
import json
import os
from pathlib import Path
import unittest
import zlib

from poegraph.calculator import MAX_ITEM, MAX_XML, calculate


ROOT = Path(__file__).resolve().parents[1]
DEMO = (ROOT / "data" / "example.xml").read_text(encoding="utf-8")
SWORD = """Item Class: Two Hand Swords
Rarity: Normal
Rippled Longsword
--------
Two Hand Sword
Physical Damage: 18-38
Critical Hit Chance: 8.00%
Attacks per Second: 1.25
--------
Requirements:
Level: 16
Str: 21
Dex: 16
--------
Item Level: 17
--------
Hits have 10% chance to refresh Bleeding Duration (implicit)"""


def export_code(xml):
    return base64.urlsafe_b64encode(zlib.compress(xml.encode("utf-8"))).decode("ascii")


class CalculatorInputTests(unittest.TestCase):
    def test_require_valid_1_0_export(self):
        for value in ("", "https://example.org/demo", "invalid", "<PathOfBuilding2/>",
                      "<PathOfBuilding/>", DEMO.replace('treeVersion="1_0"', 'treeVersion="0_5"'),
                      DEMO.replace('level="17"', 'level="101"'), export_code(DEMO)[:-7],
                      "<!DOCTYPE PathOfBuilding2><PathOfBuilding2/>", "<broken"):
            with self.subTest(prefix=value[:20]), self.assertRaises(ValueError):
                calculate(value)

    def test_size_limits(self):
        with self.assertRaises(ValueError):
            calculate(export_code(DEMO + " " * MAX_XML))
        with self.assertRaises(ValueError):
            calculate(DEMO, "A" * (MAX_ITEM + 1))

    def test_bad_item_and_slot(self):
        for item, slot in (("bad item", "Gloves"), (SWORD, "invalid"), (SWORD + "\0", "Weapon 1"),
                           (SWORD + "\n" + SWORD, "Weapon 1")):
            with self.subTest(slot=slot), self.assertRaises(ValueError):
                calculate(DEMO, item, slot)


@unittest.skipUnless(
    os.name == "nt" and (ROOT / ".cache/pob/runtime/lua51.dll").is_file(),
    "requires the pinned PoB2 Windows runtime",
)
class CalculatorTests(unittest.TestCase):
    def test_import_preserves_explicit_level_even_with_editor_auto_mode(self):
        edited = DEMO.replace('characterLevelAutoMode="false"', 'characterLevelAutoMode="true"')
        result = calculate(edited, SWORD)
        for stage in ("before", "after"):
            self.assertEqual(result[stage]["level"], 17)
            self.assertEqual(result[stage]["stats"]["Life"], 334)

    def test_export_and_weapon_replacement(self):
        result = calculate(export_code(DEMO).rstrip("="), SWORD.replace("\n", "\r\n"))
        json.dumps(result, allow_nan=False)
        before, after = result["before"], result["after"]
        self.assertEqual((before["className"], before["level"]), ("Duelist", 17))
        self.assertEqual(before["skill"], "Charged Slash")
        self.assertEqual(before["enemyLevel"], 17)
        self.assertEqual(before["items"]["Weapon 1"], "Bastard Sword")
        self.assertEqual(after["items"]["Weapon 1"], "Rippled Longsword")
        self.assertEqual(before["items"]["Ring 1"], after["items"]["Ring 1"])
        self.assertEqual(before["stats"]["Life"], 334)
        self.assertAlmostEqual(before["stats"]["TotalDPS"], 28.86919, places=4)
        self.assertAlmostEqual(after["stats"]["TotalDPS"], 47.77630, places=4)
        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn("Hits have 10% chance to refresh Bleeding Duration", result["warnings"][0])
        self.assertNotIn("unsupported", after)

    def test_partial_and_unknown_lines_and_missing_attributes(self):
        # Deliberately put unknown lines on the original armour and a new sword.
        original = DEMO.replace("+18 to maximum Life", "+18 to maximum Life\nUnknown armour modifier")
        weapon = """Item Class: Two Hand Swords
Rarity: Magic
Claymore
--------
Two Hand Sword
Physical Damage: 67-91
Critical Hit Chance: 5.00%
Attacks per Second: 1.20
--------
Requirements:
Level: 51
Str: 59
Dex: 42
--------
Item Level: 52
--------
+3 to Strength
+17 to maximum Life when Unrecognised
Moonlight doubles your fortune"""
        result = calculate(original, weapon)
        warnings = "\n".join(result["warnings"])
        self.assertEqual(warnings.count("Unknown armour modifier"), 1)
        self.assertIn("Moonlight doubles your fortune", warnings)
        self.assertIn("часть свойства «+17 to maximum Life when Unrecognised»", warnings)
        self.assertEqual(result["after"]["stats"]["Life"], 340)  # Only +3 Strength applied.
        self.assertIn("После замены — Сила 41 из 59. Не хватает 18.", warnings)
        self.assertIn("После замены — Ловкость 21 из 42. Не хватает 21.", warnings)
        self.assertNotIn("Str: 59", warnings)
        self.assertNotIn("You do not meet", warnings)

    def test_intelligence_requirement(self):
        result = calculate(DEMO, "Rarity: Normal\nWicker Tiara\n--------\nItem Level: 12", "Helmet")
        self.assertIn("После замены — Интеллект 7 из 17. Не хватает 10.", result["warnings"])

    def test_raw_xml_recomputed_without_swap(self):
        changed = DEMO.replace("+18 to maximum Life", "+10 to maximum Life")
        # A stale cached stat exported by PoB must not override a fresh calculation.
        changed = changed.replace('characterLevelAutoMode="false"/>',
                                  'characterLevelAutoMode="false"><PlayerStat stat="Life" value="334"/></Build>')
        result = calculate(changed)
        self.assertIsNone(result["after"])
        self.assertEqual(result["before"]["stats"]["Life"], 326)
        self.assertEqual(result["before"]["items"]["Weapon 1"], "Bastard Sword")
        self.assertEqual(result["warnings"], [])

    def test_slot_compatibility(self):
        with self.assertRaisesRegex(ValueError, "несовместим"):
            calculate(DEMO, SWORD, "Helmet")
