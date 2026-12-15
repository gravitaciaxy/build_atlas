import os
from pathlib import Path
import unittest
from xml.etree import ElementTree as ET

from poegraph.calculator import _prepare
from poegraph.optimizer import optimize
from poegraph.optimizer_tree import describe, expand, verify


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
