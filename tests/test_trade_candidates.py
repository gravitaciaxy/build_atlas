from pathlib import Path
import unittest

from poegraph.build import CURRENT
from poegraph.calculator import SLOTS, _validate_item
from poegraph.market import _quote
from poegraph.market_data import MARKET, STASH, prices
from poegraph.store import DB, Graph, connect
from poegraph.trade_candidates import candidates


class CandidateTests(unittest.TestCase):
    def setUp(self):
        self.db = connect(Path(":memory:"))
        self.addCleanup(self.db.close)
        self.graph = Graph()
        groups = {key: dict(unit="divine", observed="then", source="fixture", rows=[]) for key in STASH}
        groups["Currency"] = dict(unit="divine", observed="then", rates={"exalted": 100}, rows=[])
        self.snapshot = dict(league="Test", groups=groups)
        self.quotes = groups["UniqueAccessories"]["rows"]

    def add(self, name, category="Ring", *, mod="+(40-60) to maximum Life", price=0.01,
            req=None, relation="HAS_BASE", **props):
        base = name + " base"
        unique_id, base_id = "unique:" + name, "base:" + base
        self.graph.node(base_id, "base", base, dict(type=category, req=req or {}), "test")
        self.graph.node(unique_id, "unique", name,
                        {"baseNames": [base], "lines": [base, mod], "variants": [], **props}, "test")
        self.graph.edge(unique_id, relation, base_id, source="test")
        self.quotes.append(dict(name=name, base=base, variant="", corrupted=False, listings=8, value=price))

    def shortlist(self, **args):
        self.graph.save(self.db, CURRENT.game, CURRENT.pob, CURRENT.revision)
        options = dict(snapshot=self.snapshot, level=17, objective="TotalEHP", slots=["Ring 1"],
                       currency="exalted", budget=1)
        return candidates(self.db, **{**options, **args})

    def test_exact_quote_and_budget_include_equal_prices(self):
        self.add("Under", price=0.009)
        self.add("At")
        self.add("Over", price=0.010000000001)
        rows = self.shortlist()
        self.assertEqual([(r["name"], r["cost"]) for r in rows], [("Under", 0.9), ("At", 1)])
        self.assertEqual(rows[1]["quote"], _quote(self.snapshot, "At", "At base", False))
        self.assertEqual(rows[1]["item"], "Rarity: UNIQUE\nAt\nAt base\n+(40-60) to maximum Life")
        self.assertEqual(self.shortlist(currency="divine", budget=0.009)[0]["cost"], 0.009)
        self.assertFalse(self.shortlist(snapshot=None))
        self.assertFalse(self.shortlist(currency="chaos"))
        self.assertFalse(self.shortlist(limit=0))

    def test_unavailable_ambiguous_or_mismatched_prices(self):
        self.add("Item")
        for change in (dict(corrupted=True), dict(variant="High roll"), dict(base="Other"),
                       dict(name="Other"), dict(listings=0), dict(value=None)):
            with self.subTest(change=change):
                quote = self.quotes[0]
                self.quotes[0] = {**quote, **change}
                self.assertFalse(self.shortlist())
                self.quotes[0] = quote
        self.quotes.append(self.quotes[0].copy())
        self.assertFalse(self.shortlist())

    def test_only_current_relevant_equippable_templates(self):
        self.add("Ambiguous", relation="POSSIBLE_BASE")
        self.add("Too high", req={"level": 18})
        self.add("Too high unique", level=18)
        self.add("Alt", variants=["A", "B"])
        self.add("Legacy life", variants=["Pre", "Current"], mod="{variant:1}+50 to maximum Life")
        self.add("Boots", "Boots", mod="20% increased Movement Speed")
        self.add("New", level=17, variants=["Pre", "Current"], mod="{variant:1,2}+50 to maximum Life")
        self.assertEqual([r["name"] for r in self.shortlist()], ["New"])
        self.assertFalse(self.shortlist(objective="EffectiveMovementSpeedMod"))
        self.assertEqual(self.shortlist(slots=SLOTS, objective="EffectiveMovementSpeedMod")[0]["name"], "Boots")

    def test_display_filters_legacy_mods_but_preserves_original_pob_input(self):
        lines = ["Item base", "League: Test", "Source: Fixture", "Requires Level 8",
                 "Variant: Pre", "Variant: Current", "Implicits: 1", "{tags:fire}+(5-7)% to Fire Resistance",
                 "{variant:1}+2 to maximum Life", "{variant:1,2}{tags:attribute}+8 to Strength",
                 "{variant:2}+(20-40) to maximum Life", "Grants Skill: Level (1-20) Test"]
        self.add("Item", variants=["Pre", "Current"], lines=lines)
        row, = self.shortlist()
        self.assertEqual(row["item"].splitlines()[2:], lines)
        self.assertEqual(row["mods"], ["+(5-7)% to Fire Resistance", "+8 to Strength",
                                       "+(20-40) to maximum Life", "Grants Skill: Level (1-20) Test"])

    def test_shortlist_spreads_slots_and_prefers_feasible_parsed_mods(self):
        self.add("Short", req={"dex": 40}, price=0.001)
        self.add("Unknown", price=0.002, mod="+50 to maximum Life")
        self.graph.node("line:X", "stat_line", "Test", {"cache": "partial"}, "test")
        self.graph.edge("unique:Unknown", "HAS_STAT_LINE", "line:X", {"line": 2}, "test")
        self.add("Fits")
        self.add("Bow", "Bow")
        self.add("Other", "Staff")
        self.add("Belt", "Belt")
        picks = self.shortlist(slots=SLOTS, stats={"Dex": 15}, weapon_types={"Weapon 1": "Bow"}, limit=4)
        self.assertEqual({row["slot"] for row in picks}, {"Weapon 1", "Belt", "Ring 1", "Ring 2"})
        self.assertCountEqual([row["name"] for row in picks], ["Bow", "Belt", "Fits", "Fits"])
        self.assertFalse(self.shortlist(slots=["Weapon 2"]))

    @unittest.skipUnless(DB.is_file(), "needs the local game graph")
    def test_archived_market_and_pinned_pob_templates(self):
        db = connect(readonly=True)
        self.addCleanup(db.close)
        snapshot = prices(next(MARKET.glob("2026-12-15T101432-*.json.gz")))
        rows = candidates(db, snapshot=snapshot, budget=20, currency="exalted", level=17,
                          objective="TotalEHP", slots=SLOTS, limit=12, stats={"Str": 38, "Dex": 21, "Int": 7})
        self.assertEqual(len(rows), 12)
        self.assertEqual(len({r["slot"] for r in rows}), 8)
        for row in rows:
            self.assertEqual(_validate_item(row["item"], row["slot"]), row["item"])
            self.assertEqual(row["quote"], _quote(snapshot, row["name"], row["base"], False))
            self.assertAlmostEqual(row["cost"], row["quote"]["value"] * 146.1)
            self.assertTrue(0 < row["cost"] <= 20)
