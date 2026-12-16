import copy
import json
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from poegraph.route_eval import evaluate_ascendancies, evaluate_routes


ROOT = Path(__file__).resolve().parents[1]
DEMO = (ROOT / "data/example.xml").read_text("utf8")
PAID = [int(i) for i in ET.fromstring(DEMO).find("Tree/Spec").get("nodes").split(",")]
ADD = {"op": "add", "id": 43201}
TRIGGER = {"slot": "Charm 1", "line": "Used when you take Cold damage from a Hit", "partial": False}


def snapshot(*extra):
    paid = PAID + list(extra)
    return dict(level=17, className="Duelist", ascendancy="", items={"Weapon 1": "Bastard Sword"},
                selected={"Weapon 1": 1, "Ring 1": 2, "Amulet": 3, "Body Armour": 4}, allocated=paid,
                skill="Charged Slash", skillId="ChargedSlashPlayer", mainGroup=1, groupSkill=1,
                weaponSet=1, disabled=False, requiredLevel=10,
                stats=dict(TotalDPS=100 + len(extra), TotalEHP=200, Dex=20, ReqDex=17),
                warnings=[], unsupported=[dict(TRIGGER)], crosscheck=dict(failed=[], skipped=[]),
                passives=dict(paid=paid, connected=True, spent=len(paid), extra=0, asc=0, secondary=0,
                              weapon=[0, 0, 0], choices={"42350": "Strength", "61438": "Strength",
                                                         "28510": "Dexterity"}))


class RouteEvaluationTests(unittest.TestCase):
    def run_batch(self, results, original=None, plans=None):
        response = (original or snapshot(), results)
        with patch("poegraph.route_eval._batch", return_value=copy.deepcopy(response)), \
                patch("poegraph.route_eval.check_snapshot", return_value=[]):
            return evaluate_routes(DEMO, plans or [[ADD]] * len(results), "melee")

    def test_batch_reuses_exact_prefixes_and_keeps_order_and_level(self):
        response = dict(base=snapshot(), results=[[snapshot(43201), snapshot(43201, 43383)]])
        plans = [[ADD], [ADD, dict(op="add", id=43383)], [ADD]]
        with patch("poegraph.route_eval._calculate", return_value=response) as worker, \
                patch("poegraph.route_eval.check_snapshot", return_value=[]):
            output = evaluate_routes(DEMO.replace('AutoMode="false"', 'AutoMode="true"'), plans, "melee")
        worker.assert_called_once()
        mode, payload = worker.call_args.args
        xml, other, raw = payload.split(b"\0")
        self.assertEqual((mode, other), (-2, b""))
        self.assertEqual(ET.fromstring(xml).find("Build").get("characterLevelAutoMode"), "false")
        self.assertEqual(json.loads(raw)["routes"], [plans[1]])
        self.assertEqual([r["delta"]["TotalDPS"] for r in output["candidates"]], [1, 2, 1])

    def test_strict_warnings_and_loadout_at_every_step(self):
        good = snapshot(43201)
        candidates = [good]
        for field, value in (
            ("warnings", ["Unknown warning"]), ("unsupported", []),
            ("unsupported", [dict(TRIGGER, line="Used when you take Fire damage from a Hit")]),
            ("disabled", "Cannot use"), ("skillId", "AnotherSkill"), ("mainGroup", 2),
            ("level", 18), ("requiredLevel", 19), ("weaponSet", 2), ("enemyLevel", 75),
            ("selected", {**good["selected"], "Ring 1": 9}),
            ("stats", dict(good["stats"], ReqDex=21)), ("crosscheck", dict(failed=[], skipped=["TotalDPS"])),
        ):
            candidates.append({**good, field: value})
        for start in range(0, len(candidates), 10):
            result = self.run_batch([[x] for x in candidates[start:start+10]])
            for i, row in enumerate(result["candidates"], start):
                self.assertEqual(row["ok"], i == 0)
                if row["ok"]:
                    self.assertEqual(row["delta"]["TotalDPS"], 1)
                    self.assertEqual(row["steps"], [good["stats"]])
                    self.assertTrue(result["warnings"])
                else:
                    self.assertEqual(row["failedStep"], 1)
                    self.assertFalse(row["steps"])
                    self.assertTrue(row["reasons"])

    def test_no_cascading_refunds_or_unrequested_changes(self):
        good = snapshot(43201)
        changes = [dict(paid=PAID[1:] + [43201]), dict(connected=False), dict(asc=1), dict(extra=-1),
                   dict(choices={}), dict(weapon=[1, 0, 0]), dict(secondary=1), dict(spent=18)]
        results = [[dict(good, passives={**good["passives"], **change})] for change in changes]
        self.assertFalse(any(row["ok"] for row in self.run_batch(results)["candidates"]))

    def test_invalid_baseline_and_incomplete_steps_are_not_rankable(self):
        result = self.run_batch([[snapshot(43201)]], dict(snapshot(), warnings=["Unknown PoB warning"]))
        self.assertEqual(result["candidates"][0]["failedStep"], 0)
        with self.assertRaises(RuntimeError):
            self.run_batch([[snapshot(43201)]], plans=[[ADD, dict(op="add", id=43383)]])
        with patch("poegraph.route_eval._calculate", side_effect=subprocess.TimeoutExpired("pob", 60)):
            with self.assertRaisesRegex(RuntimeError, "минуту"):
                evaluate_routes(DEMO, [[ADD]], "melee")

    def test_malformed_worker_results_cannot_hide_behind_a_shorter_prefix(self):
        plans = [[ADD], [ADD, dict(op="add", id=43383)]]
        for row in ([snapshot(43201)] * 3, [snapshot(43201)], [{"error": "passive"}, snapshot(43383)]):
            with patch("poegraph.route_eval._calculate", return_value={"base": snapshot(), "results": [row]}):
                with self.assertRaisesRegex(RuntimeError, "неполные данные"):
                    evaluate_routes(DEMO, plans, "melee")

    def test_bounds_checked_before_starting_a_worker(self):
        with patch("poegraph.route_eval._calculate") as worker:
            for plans in ([], [[]], [[ADD]] * 13, [[ADD] * 7], [[dict(ADD, id=True)]],
                          [[dict(ADD, op="attribute")]], [[dict(ADD, attr="Unknown")]],
                          [[dict(ADD, op="refund")] * 2]):
                with self.assertRaises(ValueError):
                    evaluate_routes(DEMO, plans, "melee")
            for path in ([], [1] * 9, [True], ["1"]):
                with self.assertRaises(ValueError):
                    evaluate_ascendancies(DEMO, [dict(ascendancy="Knight", path=path)], "defense")
            worker.assert_not_called()


@unittest.skipUnless(os.name == "nt" and (ROOT / ".cache/pob/runtime/lua51.dll").is_file(),
                     "requires the pinned PoB2 Windows runtime")
class PoBRouteTests(unittest.TestCase):
    def test_order_matters_for_requirements_and_connectivity(self):
        dex = dict(op="add", id=10247, attr="Dexterity")
        switch = dict(op="attribute", id=28510, attr="Strength")
        refund = dict(op="refund", id=29328)
        result = evaluate_routes(DEMO, [
            [switch, dex], [dex, switch], [refund, ADD], [refund, dex],
            [dict(op="add", id=10247)], [dict(ADD, attr="Strength")], [ADD, dict(op="add", id=43383)],
        ], "melee")
        rows = result["candidates"]
        self.assertEqual([r["ok"] for r in rows], [False, True, False, True, False, False, True])
        self.assertEqual(rows[0]["failedStep"], 1)
        self.assertIn("Dex", " ".join(rows[0]["reasons"]))
        self.assertEqual(rows[1]["steps"][0]["Dex"], result["base"]["Dex"] + 5)
        self.assertEqual(rows[1]["delta"]["Dex"], 0)
        self.assertEqual(rows[1]["delta"]["Life"], 10)
        self.assertEqual(rows[2]["failedStep"], 2)
        self.assertEqual(rows[3]["spent"], result["spent"])
        self.assertEqual(rows[-1]["spent"], result["spent"] + 2)

    def test_ascendancy_has_separate_points_and_only_valid_class_branches(self):
        plans = [
            dict(ascendancy="Knight", path=[55891, 39210, 60122, 14460, 19198, 60095, 60949, 7040]),
            dict(ascendancy="Master at Arms", path=[34463, 50042]),
            dict(ascendancy="Amazon", path=[55891]),
            dict(ascendancy="Knight", path=[34463]),
            dict(ascendancy="Master at Arms", path=[42459, 635]),  # Requires a variant.
        ]
        result = evaluate_ascendancies(DEMO, plans, "defense")
        rows = result["candidates"]
        self.assertEqual([r["ok"] for r in rows], [True, True, False, False, False])
        self.assertEqual((rows[0]["spent"], rows[0]["asc"]), (result["spent"], 8))
        self.assertEqual(len(rows[0]["steps"]), 8)
        self.assertGreater(rows[0]["delta"]["TotalEHP"], 0)
        self.assertEqual((rows[1]["asc"], rows[1]["extra"]), (2, 1))
        self.assertEqual(rows[-1]["failedStep"], 2)
