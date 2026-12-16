import json
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from poegraph import planner
from poegraph.route_eval import evaluate_routes
from poegraph.skill_roles import scenarios
from poegraph.store import DB, connect
from tests.test_route_eval import ADD, DEMO, snapshot


def two_skills():
    root = ET.fromstring(DEMO)
    group = ET.SubElement(root.find("Skills/SkillSet"), "Skill", enabled="true", set1="true", set2="true")
    ET.SubElement(group, "Gem", nameSpec="Cyclone", skillId="CyclonePlayer", enabled="true")
    return ET.tostring(root, encoding="unicode")


ROLES = dict(clear=1, boss=2)
COUNT = ("You have too many gem groups allocated. Max allowed is 9. "
         "You have 10 non-item/non-granted gem groups allocated.")


def simulation(build, plans, focus, *, role):
    clear = role["role"] == "clear"
    base = dict(TotalDPS=1000 if clear else 100, TotalEHP=200 if clear else 120, Life=100, FireResist=42)
    rows = []
    for i, plan in enumerate(plans):
        steps = plan["path"] if isinstance(plan, dict) else plan
        # A large flat change in clearing DPS can be a smaller relative gain.
        gain = (100 if clear else 0) if not i else (0 if clear else 20)
        end = dict(base, TotalDPS=base["TotalDPS"] + gain)
        rows.append(dict(ok=True, stats=end, steps=[end]*len(steps), spent=10, asc=0, extra=0,
                         delta=planner._delta(end, base)))
    return dict(base=base, candidates=rows, skill=role["skill"], warnings=[], level=17, spent=8, asc=0, extra=0)


class EncounterChecks(unittest.TestCase):
    def test_only_unchanged_known_import_notices_are_provisional(self):
        role = scenarios(two_skills().encode(), ROLES)[0]
        base = dict(snapshot(), warnings=[COUNT], enemy="None")
        step = dict(snapshot(43201), warnings=[COUNT], enemy="None")
        for row in (base, step):
            row["stats"].update(Life=100, EnergyShield=0, FireResist=42, ColdResist=0,
                                LightningResist=0, ChaosResist=0)
        cases = [step, dict(step, warnings=[]), dict(step, unsupported=[]), dict(step, enemy="Boss"),
                 dict(step, stats=dict(step["stats"], TotalDPS=0)),
                 dict(step, stats=dict(step["stats"], Life=None)),
                 dict(step, warnings=[COUNT, "New warning"]),
                 dict(step, crosscheck=dict(failed=[], skipped=["TotalDPS"])),
                 dict(step, stats=dict(step["stats"], ReqDex=50))]
        with patch("poegraph.route_eval._batch", return_value=(base, [[s] for s in cases])), \
                patch("poegraph.route_eval.check_snapshot", return_value=[]):
            output = evaluate_routes(DEMO, [[ADD]] * len(cases), "defense", role=role)
        self.assertIn(COUNT, output["warnings"])
        self.assertEqual([r["ok"] for r in output["candidates"]], [True] + [False]*(len(cases)-1))

    def test_an_unknown_warning_even_when_stable_is_fatal(self):
        role = scenarios(two_skills().encode(), ROLES)[0]
        base = dict(snapshot(), warnings=["Unknown"], enemy="None")
        step = dict(snapshot(43201), warnings=["Unknown"], enemy="None")
        with patch("poegraph.route_eval._batch", return_value=(base, [[step]])), \
                patch("poegraph.route_eval.check_snapshot", return_value=[]):
            output = evaluate_routes(DEMO, [[ADD]], "attack", role=role)
        self.assertEqual(output["candidates"][0]["failedStep"], 0)

    def test_weight_changes_winner_with_different_base_dps(self):
        plans = [[ADD], [dict(ADD, id=43383)]]
        tree = planner.Tree({}, {}, {}, {}, set(), set(), {}, {}, False, "attack", {43201: 0, 43383: 0})
        proposals = [planner.Proposal(p, p[0]["id"], 0, tree) for p in plans]
        for weight, winner in [(25, 0), (50, 1), (75, 1)]:
            roles = scenarios(two_skills().encode(), dict(ROLES, bossWeight=weight))
            with patch("poegraph.planner.evaluate_routes", side_effect=simulation) as evaluate:
                data = planner._paired_evaluation(roles, plans, "attack", False)
            self.assertEqual(evaluate.call_args_list[0].args[1], evaluate.call_args_list[1].args[1])
            scores = [planner._score(p, row, data["base"], {}, "", 0, 0)
                      for p, row in zip(proposals, data["candidates"], strict=True)]
            self.assertAlmostEqual(scores[0], 10*(1-weight/100))
            self.assertAlmostEqual(scores[1], 20*weight/100)
            self.assertEqual(scores.index(max(scores)), winner)

    def test_boss_only_intermediate_defense_loss_and_rejected_step(self):
        roles = scenarios(two_skills().encode(), ROLES)
        plans = [[ADD]*2]*2
        results = [simulation(None, plans, "attack", role=r) for r in roles]
        boss = results[1]["candidates"]
        boss[0]["steps"][0] = dict(boss[0]["stats"], FireResist=41)
        boss[1] = dict(ok=False, reasons=["Unavailable"])
        with patch("poegraph.planner.evaluate_routes", side_effect=results):
            data = planner._paired_evaluation(roles, plans, "attack", False)
        for row in data["candidates"]:
            self.assertFalse(row["ok"])
            self.assertTrue(row["reasons"][0].startswith("Босс"))


@unittest.skipUnless(DB.exists(), "requires local graph")
class PairedTree(unittest.TestCase):
    def setUp(self):
        self.db = connect(readonly=True)
        self.addCleanup(self.db.close)
        hero = ET.fromstring(two_skills())
        hero.find("Tree/Spec").set("ascendancyInternalId", "Duelist2")
        self.args = dict(build=ET.tostring(hero, encoding="unicode"), roles=ROLES, focus="melee")

    @patch("poegraph.planner.evaluate_routes", side_effect=simulation)
    def test_endgame_guides_and_explicit_target(self, worker):
        result = planner.plan_build(self.db, self.args)
        self.assertEqual((worker.call_count, result["skill"], result["source"]), (2, "Cyclone", "guides"))
        self.assertEqual({r["skill"] for r in result["roleRequirements"]}, {"Charged Slash", "Cyclone"})
        self.assertEqual([r["enemy"] for r in result["roles"]], ["None", "Boss"])
        path = result["winner"]
        self.assertEqual(path["actions"][-1]["gains"], path["gains"])
        self.assertAlmostEqual(path["combined"], sum(path["gains"])/2)
        self.assertNotIn("PathOfBuilding2", json.dumps(result, allow_nan=False))
        target = ET.fromstring(self.args["build"])
        spec = target.find("Tree/Spec")
        ids = {str(a["id"]) for a in path["path"]}
        spec.set("nodes", ",".join([spec.get("nodes"), *sorted(ids)]))
        args = dict(self.args, guide="own", target=ET.tostring(target, encoding="unicode"))
        own = planner.plan_build(self.db, args)
        self.assertEqual((own["source"], own["skill"], own["roleGuides"]), ("target", "Charged Slash", []))
        self.assertTrue({str(n["id"]) for n in own["winner"]["path"]} <= ids)
        with self.assertRaises(ValueError):
            planner.plan_build(self.db, dict(self.args, roleGoal="Invalid"))

    @patch("poegraph.planner.evaluate_ascendancies", side_effect=simulation)
    def test_ascendancy_paths_are_evaluated_twice(self, worker):
        result = planner.plan_build(self.db, dict(self.args, guide="knight"), ascendancy=True)
        self.assertEqual(worker.call_count, 2)
        self.assertEqual(worker.call_args_list[0].args[1], worker.call_args_list[1].args[1])
        self.assertEqual(len(result["ascensions"][0]["gains"]), 2)
