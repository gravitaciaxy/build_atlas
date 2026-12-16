from decimal import Decimal
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from poegraph.calculator import SLOTS, _prepare, _verify_import, calculate
from poegraph.optimizer import _alternative, _plans, _rank, _run, _same, optimize


ROOT = Path(__file__).resolve().parents[1]
DEMO = (ROOT / "data/example.xml").read_text("utf8")
RING = {"slot": "Ring 2", "cost": 0.1, "item": """Rarity: Magic
Iron Ring
Item Level: 7
Implicits: 1
Adds 1 to 4 Physical Damage to Attacks
+20 to maximum Life"""}
ARMOUR = {"slot": "Body Armour", "cost": 0.2, "item": """Rarity: Magic
Rusted Cuirass
Item Level: 12
Implicits: 0
+35 to maximum Life
+12% to Fire Resistance"""}


def snapshot(dps=10, **changes):
    row = dict(skill="Example", enemy="Boss", enemyLevel=17, disabled=False, requiredLevel=10,
               level=17, crosscheck={"skipped": [], "failed": []}, warnings=[], items={"Belt": "A"},
               stats={"TotalDPS": dps, "Life": 100, "ReqStr": 3, "Str": 4})
    return {**row, **changes}


class SearchTests(unittest.TestCase):
    def test_inconsistent_xml_rejected_and_cached_values_removed(self):
        for modified in (DEMO.replace('activeItemSet="1"', 'activeItemSet="9"'),
                         DEMO.replace("59779,97", "59779or97"),
                         DEMO.replace('activeSkillSet="1"', 'activeSkillSet="9"'),
                         DEMO.replace('activeConfigSet="1"', 'activeConfigSet="9"'),
                         DEMO.replace('itemId="4"', 'itemId="99"'),
                         DEMO.replace('<Item id="4">', '<Item id="3">'),
                         DEMO.replace('name="Ring 1"', 'name="Weapon 1"')):
            with self.assertRaises(ValueError):
                _prepare(modified)
        poisoned = DEMO.replace('characterLevelAutoMode="false"/>',
                                'characterLevelAutoMode="false"><PlayerStat stat="Life" value="99999"/>'
                                '<MinionStat stat="TotalDPS" value="99999"/></Build>')
        self.assertEqual(_prepare(DEMO), _prepare(poisoned))
        xml = _prepare(DEMO)
        node_ids = list(map(int, ET.fromstring(xml).find("Tree/Spec").get("nodes").split(",")))
        with self.assertRaisesRegex(ValueError, "дерева"):
            _verify_import(xml, {"allocated": node_ids[1:]})
        with self.assertRaisesRegex(ValueError, "слот"):
            _verify_import(xml, {"allocated": node_ids, "selected": {}, "weaponSet": 1})

    def test_strict_validation_before_lua(self):
        basic = dict(build=DEMO, items=[RING], budget=1)
        with patch("poegraph.optimizer._calculate") as worker:
            for bad in [{"budget": float("nan")}, {"budget": True}, {"budget": -1},
                        {"strict": 0}, {"items": []}, {"items": [dict(RING, item="")]},
                        {"items": [dict(RING, slot="Invalid")]}, {"items": [dict(RING, cost=-2)]},
                        {"items": [dict(RING, slot=s) for s in SLOTS]},
                        {"enemy": "elite"}, {"minima": {"Life": float("inf")}},
                        {"minima": {"Invalid": 1}}, {"objective": "NotDPS"}, {"minimum": {}}]:
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    optimize({**basic, **bad})
            worker.assert_not_called()

    def test_slots_alternatives_and_budget_are_exact(self):
        _, plans, total = _plans([RING, ARMOUR, dict(RING, cost=0.3)], Decimal("0.3"), 1)
        self.assertEqual(total, 6)
        self.assertEqual([p["ids"] for p in plans], [[], [1], [3], [2], [2, 1]])
        self.assertEqual(plans[-1]["cost"], 0.3)
        _, plans, total = _plans([dict(RING, slot=s) for s in SLOTS], Decimal(0), 2)
        self.assertEqual(total, 1024)
        self.assertEqual(plans, [{"ids": [], "cost": 0}])

    def test_optional_enemy_is_applied_only_to_selected_config(self):
        raw = b'<PathOfBuilding2><Config activeConfigSet="2"><ConfigSet id="1"/><ConfigSet id="2">' \
              b'<Placeholder name="enemyIsBoss" string="Uber"/>' \
              b'<Input name="enemyIsBoss" string="None"/><Input name="enemyLevel" number="63"/>' \
              b'</ConfigSet></Config></PathOfBuilding2>'
        first, second = ET.fromstring(_alternative(raw, "Boss")).findall("Config/ConfigSet")
        self.assertEqual(len(first), 0)
        self.assertEqual(len(second), 2)
        self.assertEqual(second.find("Input[@name='enemyIsBoss']").get("string"), "Boss")
        self.assertEqual(second.find("Input[@name='enemyLevel']").get("number"), "63")

    def test_quick_search_preserves_decimal_tiebreak_and_serializes_prices(self):
        items = [dict(RING, cost=1e-10), dict(ARMOUR, cost=999999999999), dict(RING, cost=0)]
        rows = [[snapshot(n)] for n in (5, 6, 6, 8, 20, 20)]
        with patch("poegraph.optimizer._run", return_value=rows), \
                patch("poegraph.optimizer._confirm", return_value={"verified": True}):
            report = optimize(dict(build=DEMO, items=items, budget=10**12))
        json.dumps(report, allow_nan=False)
        first, second = report["ranked"][:2]
        self.assertEqual(first["cost"], second["cost"])  # Same float, different exact sum.
        self.assertEqual((first["ids"], second["ids"]), ([2, 3], [2, 1]))
        self.assertTrue(first["frontier"] and not second["frontier"])

    def test_quick_gear_and_trade_comparisons_reject_unplanned_changes(self):
        tree = dict(paid=[100], connected=True, spent=1, extra=0, weapon=[0, 0, 0], asc=0, secondary=0)
        base = snapshot(passives=tree, mainGroup=1, groupSkill=1, className="Duelist", ascendancy="")
        rows = [[base], [dict(base, stats={"TotalDPS": 13})]]
        for change in (dict(mainGroup=2), dict(groupSkill=2), dict(className="Witch"), dict(ascendancy="Knight"),
                       dict(passives=dict(tree, paid=[101])), dict(passives=dict(tree, connected=False)),
                       dict(passives=dict(tree, weapon=[0, 1, 0]))):
            rows.append([{**base, "stats": {"TotalDPS": 99}, **change}])
        plans = [dict(ids=[i] if i else [], cost=0) for i in range(len(rows))]
        for strict in (True, False):
            valid, rejected = _rank(plans, rows, "TotalDPS", {}, strict)
            self.assertEqual([entry["ids"] for entry in valid], [[1], []])
            self.assertEqual(len(rejected), len(rows) - 2)

    def test_reimport_cannot_silently_lose_crosschecks(self):
        for key in ("failed", "skipped", "unverified"):
            altered = snapshot()
            altered["crosscheck"][key] = ["TotalDPS"]
            self.assertFalse(_same(snapshot(), altered))
        checked = snapshot()
        checked["crosscheck"]["checks"] = [{"stat": "Life"}]
        self.assertFalse(_same(checked, snapshot()))
        self.assertTrue(_same(snapshot(crosscheck={"skipped": ["A", "B"]}),
                              snapshot(crosscheck={"skipped": ["B", "A"]})))

    def test_robust_search_uses_worst_fight_and_cost_tiebreak(self):
        plans = [{"ids": [i], "cost": cost} for i, cost in enumerate((0, 3, 5, 2, 1))]
        plans[0]["ids"] = []
        rows = [[snapshot(a), snapshot(b)] for a, b in [(10, 10), (200, 8), (20, 20), (20, 21), (15, 15)]]
        valid, rejected = _rank(plans, rows, "TotalDPS", {}, True)
        self.assertFalse(rejected)
        self.assertEqual([r["ids"] for r in valid], [[3], [2], [4], [], [1]])
        self.assertEqual([r["ids"] for r in valid if r["frontier"]], [[3], [4], []])

    def test_bad_candidates_are_always_rejected(self):
        bad = [snapshot(skill="Other"), snapshot(requiredLevel=18), snapshot(items={}),
               snapshot(stats={"TotalDPS": 10, "Str": 2, "ReqStr": 8, "Life": 100}),
               snapshot(disabled=True), snapshot(enemyLevel=1), snapshot(stats={"Life": 100}),
               snapshot(stats={"TotalDPS": 100}), snapshot(crosscheck={"skipped": [], "failed": ["Life"]}),
               snapshot(crosscheck={"skipped": ["Life"], "failed": []}),
               snapshot(crosscheck={"skipped": ["TotalDPS"], "failed": []})]
        rows = [[snapshot()], [snapshot(warnings=["unknown"])], *[[v] for v in bad]]
        plans = [{"ids": [i], "cost": 1} for i in range(len(rows))]
        for strict, expected in ((True, 1), (False, 2)):
            valid, rejected = _rank(plans, rows, "TotalDPS", {"Life": 80}, strict)
            self.assertEqual(len(valid), expected)
            self.assertEqual(len(rejected), len(rows) - expected)
        self.assertFalse(_same(snapshot(), snapshot(11)))
        self.assertFalse(_same(snapshot(), snapshot(warnings=["new"])))

    def test_unstable_winner_is_not_recommended(self):
        with patch("poegraph.optimizer._run", side_effect=[[[snapshot()], [snapshot(15)]], [[snapshot(14)]]]):
            with self.assertRaisesRegex(RuntimeError, "Повторный расчёт"):
                optimize(dict(build=DEMO, items=[RING], budget=1))
        changed = snapshot(999)
        first = [snapshot(15)]
        with patch("poegraph.optimizer._run", side_effect=[[[snapshot()], first],
                                                          [[dict(first[0], xml=DEMO)]], [[changed]]]):
            with self.assertRaisesRegex(RuntimeError, "Повторный импорт"):
                optimize(dict(build=DEMO, items=[RING], budget=1))

    @unittest.skipUnless(os.name == "nt" and (ROOT / ".cache/pob/runtime/lua51.dll").is_file(),
                         "requires the pinned PoB2 Windows runtime")
    def test_real_worker_reloads_original_after_bad_and_good_swaps(self):
        build = DEMO.replace("+18 to maximum Life", "+10 to maximum Life")
        broken = dict(RING, item=RING["item"] + "\nUnknown modifier")
        invalid = dict(RING, slot="Helmet")
        plans = [{"ids": ids} for ids in ([], [1], [2], [3], [], [4, 1], [1], [])]
        rows = [s[0] for s in _run(_prepare(build), b"", [RING, broken, invalid, ARMOUR], plans)]
        self.assertEqual(rows[0]["stats"]["Life"], 326)
        self.assertEqual(rows[1]["stats"]["Life"], 346)
        self.assertTrue(rows[2]["warnings"])
        self.assertEqual(rows[3]["error"], "slot")
        self.assertEqual(rows[5]["stats"]["Life"], 371)
        self.assertTrue(_same(rows[0], rows[4]))
        self.assertTrue(_same(rows[0], rows[7]))
        self.assertTrue(_same(rows[1], rows[6]))

    @unittest.skipUnless(os.name == "nt" and (ROOT / ".cache/pob/runtime/lua51.dll").is_file(),
                         "requires the pinned PoB2 Windows runtime")
    def test_real_two_slot_solution_under_two_enemy_profiles_and_export(self):
        invalid = dict(RING, slot="Body Armour", cost=0.3)
        request = dict(build=DEMO, items=[RING, ARMOUR, invalid], budget=0.3,
                       minima={"Life": 360}, enemy="Boss")
        result = optimize(request)
        json.dumps(result, allow_nan=False)
        self.assertEqual(result["overBudget"], 1)
        self.assertEqual(len(result["rejected"]), 4)
        self.assertEqual(len(result["ranked"]), 1)
        winner = result["ranked"][0]
        self.assertEqual(winner["ids"], [2, 1])
        self.assertEqual(winner["scenarios"][0]["stats"]["Life"], 371)
        self.assertAlmostEqual(winner["values"][0], 33.25521436, places=5)
        self.assertAlmostEqual(winner["score"], 24.52774561, places=5)
        self.assertTrue(result["verified"])
        restored = calculate(result["code"])["before"]
        self.assertEqual(restored["stats"]["Life"], 371)
        self.assertTrue({"Life", "Mana", "Spirit", "AverageHit.1", "AverageDamage", "TotalDPS",
                         "CritChance", "HitChance", "Armour", "EvadeChance", "FireResist"}
                        <= {entry["stat"] for entry in restored["crosscheck"]["checks"]})
        self.assertFalse(restored["crosscheck"]["failed"])
