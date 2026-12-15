import os
import unittest
from pathlib import Path

from poegraph.engine import baseline, baselines


POB = Path(__file__).resolve().parents[1] / ".cache" / "pob"


class EngineTests(unittest.TestCase):
    def test_require_character_level(self):
        for value in (0, 101, 2.5, True, "22", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                baseline(value)

    @unittest.skipUnless(
        os.name == "nt" and (POB / "runtime" / "lua51.dll").is_file(),
        "requires the pinned PoB2 Windows runtime",
    )
    def test_real_empty_builds(self):
        all_levels = baselines()
        self.assertEqual(set(all_levels), {
            "Druid", "Duelist", "Huntress", "Mercenary", "Monk",
            "Ranger", "Shadow", "Sorceress", "Warrior", "Witch",
        })
        first = {name: rows[0] for name, rows in all_levels.items()}
        self.assertEqual(first["Duelist"], {"Life": 50, "Str": 11, "Dex": 11, "Int": 7})
        self.assertEqual(first["Warrior"], {"Life": 58, "Str": 15, "Dex": 7, "Int": 7})
        self.assertEqual(first["Witch"], {"Life": 42, "Str": 7, "Dex": 7, "Int": 15})
        self.assertEqual(first["Ranger"], {"Life": 42, "Str": 7, "Dex": 15, "Int": 7})
        self.assertEqual(all_levels["Duelist"][-1]["Life"], 1238)
        level_17 = baseline(17)
        self.assertEqual(level_17["Duelist"]["Life"], 242)
        self.assertEqual(level_17, {name: rows[16] for name, rows in all_levels.items()})
        for name, rows in all_levels.items():
            with self.subTest(character=name):
                self.assertEqual(len(rows), 100)
                for index, stats in enumerate(rows):
                    self.assertEqual(set(stats), {"Life", "Str", "Dex", "Int"})
                    if index:
                        self.assertGreater(stats["Life"], rows[index - 1]["Life"])
                    for attr in ("Str", "Dex", "Int"):
                        self.assertEqual(stats[attr], first[name][attr])
