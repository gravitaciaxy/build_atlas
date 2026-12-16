from itertools import combinations
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from poegraph.calculator import _prepare
from poegraph.optimizer import _rank, _run, optimize
from poegraph.optimizer_tree import describe, expand, search_moves, verify


ROOT = Path(__file__).resolve().parents[1]
DEMO = (ROOT / "data/example.xml").read_text("utf8")
RING = {"slot": "Ring 2", "cost": 0.1, "item": """Rarity: Magic
Iron Ring
Item Level: 7
Implicits: 1
Adds 1 to 4 Physical Damage to Attacks
+20 to maximum Life"""}


class PassiveSearchTests(unittest.TestCase):
    def setUp(self):
        self.tree = dict(spent=16, maximum=40, targets=[dict(id=41), dict(id=65)], refunds=[dict(id=2)])
        self.plan = dict(ids=[], cost=0)

    def test_limit_connectivity_and_explicit_nodes(self):
        for bad in (dict(mode="add", limit=16), dict(mode="add", limit=17, refund=2),
                    dict(mode="swap", limit=41), dict(mode="swap", limit=16, refund=987),
                    dict(mode="add", limit=17, target=True), dict(mode="add", limit=17, target=2)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                expand(bad, self.tree, [self.plan], 64)
        with self.assertRaises(ValueError):
            expand(dict(mode="swap", limit=16), self.tree, [self.plan], 2)
        with self.assertRaisesRegex(ValueError, "связь"):
            describe({"passives": {"connected": False}})
        plans, count = expand(dict(mode="add", limit=17), self.tree, [self.plan], 3)
        self.assertEqual((len(plans), count), (3, 3))
        self.assertEqual(plans[0], self.plan)

    def test_unexpected_changes_cannot_rank(self):
        plans, _ = expand(dict(mode="swap", limit=16, target=41), self.tree, [self.plan], 4)
        first = dict(paid=[2, 4], connected=True, weapon=[0, 0, 0], asc=0, secondary=0, spent=2, extra=1)
        last = dict(first, paid=[4, 41])
        def issues(**overrides):
            return verify(plans[-1], {"passives": first}, {"passives": {**last, **overrides}}, 2)
        self.assertEqual(issues(), [])
        self.assertTrue(issues(connected=False))
        self.assertTrue(issues(paid=[41]))
        self.assertTrue(issues(extra=0))
        self.assertTrue(issues(weapon=[1, 0, 0]))
        self.assertTrue(issues(spent=3))

    def test_every_connected_subset_once_on_all_small_graphs(self):
        # Node 0 is already owned. Enumerate all graphs on five vertices, then
        # check every possible requested subset by a separate reachability test.
        ids = range(5)
        pairs = list(combinations(ids, 2))
        for mask in range(1 << len(pairs)):
            links = {i: set() for i in ids}
            for bit, (i, j) in enumerate(pairs):
                if mask & (1 << bit):
                    links[i].add(j)
                    links[j].add(i)
            if not links[0]:
                continue  # No move available at the start.
            nodes = {str(i): [{"id": j} for j in sorted(links[i] - {0})] for i in ids}
            p = dict(connected=True, spent=1, extra=0, asc=0, secondary=0, targets=nodes["0"],
                     refunds=[], neighbours=nodes)
            expected = set()
            for size in range(5):
                for subset in combinations(range(1, 5), size):
                    reachable = {0}
                    for _ in subset:
                        neighbours = set.union(*(links[i] for i in reachable))
                        reachable.update(set(subset) & neighbours)
                    if len(reachable) == size + 1:
                        expected.add(frozenset(subset))
            for first in (None, min(links[0])):
                options = dict(mode="add", depth=4, limit=5, target=first)
                moves = search_moves(options, dict(level=17, passives=p))
                got = []
                for move in moves:
                    taken = {0}
                    for step in (move["path"] if move else []):
                        node = step["id"]
                        self.assertTrue(links[node] & taken)
                        self.assertNotIn(node, taken)
                        taken.add(node)
                    got.append(frozenset(taken - {0}))
                self.assertEqual(len(got), len(set(got)), (mask, first))
                wanted = {s for s in expected if first is None or not s or first in s}
                self.assertEqual(set(got), wanted, (mask, first))

    def test_gear_alone_cannot_validate_an_impossible_passive_budget(self):
        baseline = dict(paid=[10], spent=1, asc=0, secondary=0, extra=0, weapon=[0, 0, 0],
                        connected=True, targets=[], refunds=[])
        for change in (dict(spent=41), dict(asc=9), dict(secondary=9)):
            row = dict(skill="Attack", disabled=False, requiredLevel=1, level=17, items={},
                       passives={**baseline, **change}, stats={"Life": 120},
                       crosscheck={"skipped": [], "failed": []}, warnings=[])
            with self.subTest(change=change):
                with self.assertRaisesRegex(ValueError, "больше очков"):
                    describe(row)
                ranked, rejected = _rank([self.plan], [[row]], "Life", {}, False)
                self.assertFalse(ranked)
                self.assertIn("Лимит очков пассивок превышен.", rejected[0]["reasons"])

    def test_passive_advice_requires_strict_single_scenario_add_without_items(self):
        request = dict(build=DEMO, items=[], budget=0, tree=dict(mode="add", limit=17), passiveAdvice=True)
        with patch("poegraph.optimizer._run") as worker:
            for bad in (dict(strict=False), dict(items=[RING]), dict(enemy="Boss"), dict(tree=None),
                        dict(tree={"mode": "swap"}), dict(objective="Life"), dict(passiveAdvice=1)):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    optimize({**request, **bad})
            worker.assert_not_called()

    def test_only_unchanged_flask_and_charm_utility_can_be_nonblocking(self):
        trigger = dict(slot="Charm 1", line="Used when you take Cold damage from a Hit", partial=False)
        charge = dict(slot="Flask 1", line="23% Chance to gain a charge when you kill an enemy", partial=False)

        def candidate(*mods, **changes):
            row = dict(skill="Attack", disabled=False, requiredLevel=5, level=17,
                       items={"Charm 1": "A", "Flask 1": "B"},
                       stats={"Life": 100, "TotalDPS": 10}, warnings=[], unsupported=list(mods),
                       crosscheck={"skipped": [], "failed": []})
            return [{**row, **changes}]

        def rank(rows, advice):
            plans = [self.plan] + [dict(self.plan, tree={"target": {"id": i}}) for i in range(1, len(rows))]
            with patch("poegraph.optimizer._calculate", return_value={"results": rows}), \
                    patch("poegraph.optimizer._verify_import"), patch("poegraph.optimizer.check_snapshot", return_value=[]):
                result = _run(b"", b"", [], plans, passive_advice=advice)
            return _rank(plans, result, "TotalDPS", {"Life": 100}, True)

        for advice in (False, True):
            rows = [
                candidate(trigger, charge), candidate(charge, trigger),
                candidate(trigger, dict(charge, line=charge["line"].replace("23", "25"))),
                candidate(trigger, charge, warnings=["Unknown PoB warning"]),
                candidate(trigger, charge, items={"Charm 1": "A", "Flask 1": "C"}),
                candidate(trigger, charge, requiredLevel=25),
                candidate(trigger, charge, stats={"TotalDPS": 22, "Life": 99}),
                candidate(trigger, charge, crosscheck={"skipped": ["TotalDPS"], "failed": []}),
                candidate(), candidate(trigger),
            ]
            valid, rejected = rank(rows, advice)
            # Ordinary strict mode accepts only the candidate with no warnings.
            self.assertEqual(len(valid), 2 if advice else 1)
            self.assertEqual(len(rejected), len(rows) - len(valid))
            if advice:
                self.assertEqual(valid[1]["tree"]["target"]["id"], 1)
                self.assertEqual(len(valid[0]["warnings"]), 2)
                self.assertEqual(valid[0]["warnings"], valid[1]["warnings"])
            else:
                self.assertEqual(valid[0]["warnings"], [])

        for mod in (dict(trigger, slot="Helmet"), dict(trigger, partial=True),
                    dict(charge, line=charge["line"] + " and gain damage")):
            with self.subTest(mod=mod):
                self.assertFalse(rank([candidate(mod)], True)[0])

    @unittest.skipUnless(os.name == "nt" and (ROOT / ".cache/pob/runtime/lua51.dll").is_file(),
                         "requires the pinned PoB2 Windows runtime")
    def test_auto_level_cannot_change_the_comparison_or_the_export(self):
        auto = DEMO.replace('characterLevelAutoMode="false"', 'characterLevelAutoMode="true"')
        report = optimize(dict(build=auto, items=[], budget=0, tree=dict(mode="add", limit=17, target=13081)))
        self.assertTrue(report["verified"])
        self.assertEqual(len(report["ranked"]), 2)
        self.assertEqual([row["scenarios"][0]["level"] for row in report["ranked"]], [17, 17])
        self.assertEqual(report["ranked"][0]["tree"]["target"]["id"], 13081)
        self.assertEqual(ET.fromstring(_prepare(report["code"])).find("Build").get("level"), "17")

    @unittest.skipUnless(os.name == "nt" and (ROOT / ".cache/pob/runtime/lua51.dll").is_file(),
                         "requires the pinned PoB2 Windows runtime")
    def test_real_adjacent_allocation_and_refund_with_equipment(self):
        request = dict(build=DEMO, items=[RING], budget=0.1,
                       tree=dict(mode="swap", limit=16, refund=29328))
        result = optimize(request)
        self.assertTrue(result["verified"])
        self.assertEqual(result["evaluated"], 12)
        # 43201 requires the node we removed. It must not be allocated for free.
        self.assertEqual([r["tree"]["target"]["id"] for r in result["rejected"]], [43201, 43201])
        best = result["ranked"][0]
        self.assertEqual(best["ids"], [1])
        self.assertEqual(best["scenarios"][0]["passives"]["spent"], 16)
        self.assertAlmostEqual(best["score"], 37.40869297, places=5)
        root = ET.fromstring(_prepare(result["code"]))
        paid = root.find("Tree/Spec").get("nodes").split(",")
        self.assertIn(str(best["tree"]["target"]["id"]), paid)
        self.assertNotIn("29328", paid)
        self.assertIn("29328", DEMO)
