import json
import os
from pathlib import Path
import unittest

from poegraph.engine import baselines
from poegraph.mathcheck import ELEMENTS, crosscheck, naked_life, pool


ROOT = Path(__file__).resolve().parents[1]


class FormulaTests(unittest.TestCase):
    def test_baseline_archive(self):
        archive = json.loads((ROOT / "data/baselines-1.0.json").read_text("utf8"))
        self.assertEqual(len(archive["levels"]), 10)
        for rows in archive["levels"].values():
            self.assertEqual(len(rows), 100)
            for level, row in enumerate(rows, 1):
                self.assertEqual(naked_life(level, row["Str"]), row["Life"])

    @unittest.skipUnless(os.name == "nt" and (ROOT / ".cache/pob/runtime/lua51.dll").is_file(),
                         "requires the pinned PoB2 Windows runtime")
    def test_fresh_runtime_matches_all_1000_rows(self):
        archive = json.loads((ROOT / "data/baselines-1.0.json").read_text("utf8"))
        self.assertEqual(baselines(), archive["levels"])

    def test_pools_rounding_conversion_and_override(self):
        self.assertEqual(pool(10, 0, 0, 5, 1, 0), 11)
        self.assertEqual(pool(100, 25, 10, 50, 2, 25), 310)
        self.assertEqual(pool(100, 0, 0, 20, 2, 125), 1)
        self.assertEqual(pool(100, 0, 1, 20, 2, 25, 0), 0)

    def test_hit_components_and_misses(self):
        components = {name: {"ordinary": 2, "critical": 6} for name in ELEMENTS}
        hand = {"components": components, "averageHit": 15, "crit": 25, "hit": 50, "mult": 2}
        other = dict(hand, hit=100, mult=1)
        inputs = {"hands": [hand, other], "speed": 3, "quantity": 2}
        stats = {"TotalDPS": 90, "AverageDamage": 11.25}
        report = crosscheck(stats, inputs)
        self.assertEqual(report["failed"], [])
        self.assertEqual(report["skipped"], ["Life", "Mana", "Spirit"])
        self.assertEqual(len(report["checks"]), 4)
        self.assertEqual(crosscheck(dict(stats, TotalDPS=91), inputs)["failed"], ["TotalDPS"])
        self.assertEqual(crosscheck({"TotalDPS": 180, "AverageDamage": 22.5},
                                   dict(inputs, combined=True))["failed"], [])
        del components["Cold"]
        report = crosscheck(stats, inputs)
        self.assertIn("TotalDPS", report["skipped"])
        self.assertFalse(report["checks"])
