import json
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from poegraph import planner
from poegraph.i18n import english_source, messages
from poegraph.leveling_examples import examples
from poegraph.store import ROOT, DB, connect


BASE = dict(TotalDPS=100, TotalEHP=200, Life=120, Str=20, Dex=40, Int=15,
            ReqStr=20, ReqDex=35, ReqInt=10, FireResist=42)


def simulated(steps):
    return dict(ok=True, stats=steps[-1], steps=steps, extra=0, delta=planner._delta(steps[-1], BASE))


def evaluate(build, plans, focus):
    candidates = []
    for plan in plans:
        moves = plan["path"] if isinstance(plan, dict) else plan
        candidates.append(simulated([dict(BASE, TotalDPS=100+i) for i in range(1, len(moves)+1)]))
    return dict(base=BASE, spent=0, asc=0, extra=0, candidates=candidates, skill="Mock", warnings=[])


class RollingPlanner(unittest.TestCase):
    def setUp(self):
        # A long corridor, a short damage detour, an old leaf and a travel node.
        nodes = {i: dict(name=str(i), graphId="passive:"+str(i), stats=[]) for i in range(1, 10)}
        nodes[1]["classesStart"] = ["Duelist"]
        nodes[6]["isNotable"] = True
        nodes[7]["stats"] = ["3% increased Attack Speed"]
        nodes[9].update(name="Dexterity", isAttribute=True)
        links = {i: set() for i in nodes}
        for i, j in [(1, 2), (2, 3), (3, 4), (4, 5), (5, 6), (1, 7), (1, 8), (1, 9)]:
            links[i].add(j)
            links[j].add(i)
        options = {9: {key: dict(name=key, stats=["+5 to "+key]) for key in planner._ATTR}}
        self.t = planner.Tree(nodes, links, {i:(i, 0) for i in nodes}, options, {1, 8, 9}, set(nodes),
                              dict.fromkeys(range(2, 7), 1.), {9:"Strength"}, False,
                              "attack", planner._affinity(nodes, "attack", {}))

    def test_long_route_respec_and_reassignment_are_ordered_and_optional(self):
        t = self.t
        plain = planner._ordinary(t, 3, BASE, None, False, False)
        self.assertEqual([[m["id"] for m in r.moves] for r in plain], [[2, 3, 4], [7, 2, 3]])
        self.assertEqual((plain[0].destination, plain[0].remaining), (6, 2))
        variants = planner._ordinary(t, 3, BASE, None, True, True)
        both = next(r for r in variants if {m["op"] for m in r.moves} == {"add", "refund", "attribute"})
        self.assertEqual([m["id"] for m in both.moves], [2, 3, 4, 8, 5, 9])
        self.assertEqual(both.moves[-1]["attr"], "Strength")
        self.assertEqual(both.moves[-3]["op"], "refund")
        self.assertEqual(t.owned, {1, 8, 9})
        self.assertIsNone(planner._switch(t, dict(BASE, ReqDex=39), None))

    def test_explicit_goal_is_a_hard_filter_and_stat_choices_are_applied(self):
        self.t.target = True
        self.t.nodes[2].update(name="Attribute", isAttribute=True)
        self.t.options[2] = self.t.options[9]
        self.t.choices[2] = "Intelligence"
        plans = planner._ordinary(self.t, 2, BASE, None, False, False)
        self.assertEqual(len(plans), 1)
        self.assertEqual(plans[0].moves[0], dict(op="add", id=2, attr="Intelligence"))
        del self.t.weights[2]
        self.assertFalse(planner._ordinary(self.t, 2, BASE, None, False, False))

    def test_shared_first_step_does_not_hide_a_better_fork(self):
        t = self.t
        t.target = True
        t.nodes[7]["isNotable"] = True
        t.weights[7] = .5
        t.links[7] = {2}
        t.links[1].remove(7)
        t.links[2].add(7)
        plans = planner._ordinary(t, 2, BASE, None, False, False)
        paths = [tuple(m["id"] for m in plan.moves) for plan in plans]
        self.assertCountEqual(paths, [(2, 3), (2, 7)])
        rows = [simulated([BASE, dict(BASE, TotalDPS=150 if p[-1] == 7 else 102)]) for p in paths]
        routes, _, _ = planner._rank(plans, dict(base=BASE, spent=2, extra=0, candidates=rows), {}, "", {})
        self.assertEqual(routes[0]["path"][-1]["id"], 7)
        # A fork beyond the current horizon should still be simulated just once.
        t.links[2].remove(7)
        t.links[3].add(7)
        t.links[7] = {3}
        self.assertEqual(len(planner._ordinary(t, 2, BASE, None, False, False)), 1)

    def test_ascendancy_never_substitutes_an_unrelated_path_for_an_exhausted_guide(self):
        t = self.t
        t.nodes[2].update(ascendancyName="Knight", isAscendancyStart=True)
        t.nodes[3].update(ascendancyName="Knight", isNotable=True)
        t.nodes[4].update(ascendancyName="Knight", isNotable=True)
        data = dict(ascendancy="Knight", trees=[[2, 3]], sources=[{"author": "A"}])
        self.assertFalse(planner._asc_candidates(t, ["Knight"], {2, 3}, None, data))
        # Repeated early trials in different guides should not crowd out later distinct paths.
        data["trees"] = [[2, 3]] * 12 + [[2, 3, 4]]
        data["sources"] = [{"author": str(i)} for i in range(13)]
        plans = planner._asc_candidates(t, ["Knight"], set(), None, data)
        self.assertEqual([p.reference for p in plans], ["0", "12"])

    def test_protection_on_intermediate_steps_and_weighted_progress(self):
        plans = planner._ordinary(self.t, 2, BASE, None, False, False)
        path, greedy = simulated([BASE, dict(BASE, TotalDPS=105)]), simulated([dict(BASE, TotalDPS=104)]*2)
        inputs = dict(base=BASE, candidates=[path, greedy], spent=2, extra=0)
        routes, rejected, _ = planner._rank(plans, inputs, None, "", {})
        self.assertEqual((routes[0]["path"][0]["id"], rejected), (2, 0))
        self.assertEqual(routes[1]["edges"], [[1, 7], [1, 2]])
        self.assertEqual(routes[0]["actions"][-1]["delta"]["TotalDPS"], 5)
        path["steps"][0] = dict(BASE, FireResist=41)
        routes, rejected, reasons = planner._rank(plans, inputs, None, "", {})
        self.assertEqual((routes[0]["path"][0]["id"], rejected), (7, 1))
        self.assertTrue(reasons)

    def test_malformed_options_are_rejected_before_pob(self):
        for bad in ({}, dict(points=True), dict(points=1), dict(points=7), dict(focus=[]), dict(guide="own"),
                    dict(refund="yes"), dict(attribute=1), dict(weaponSet=4), dict(stats=[])):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                planner.plan_build(None, bad)

    def test_english(self):
        for file in ("planner.js", "leveling.js"):
            self.assertFalse(messages(english_source(file, (ROOT/"web"/file).read_text("utf8"))))


@unittest.skipUnless(DB.exists(), "requires local graph")
class GraphPlanning(unittest.TestCase):
    def setUp(self):
        self.db = connect(readonly=True)
        self.addCleanup(self.db.close)
        self.args = dict(build=examples()["Duelist"], guide="knight", focus="melee")

    @patch("poegraph.planner.evaluate_ascendancies", side_effect=evaluate)
    def test_no_blending_of_ascendancy_guides_and_locked_class(self, worker):
        result = planner.plan_build(self.db, self.args, ascendancy=True)
        sample = planner.passive_meta("Duelist", "Knight", "Cyclone")
        self.assertTrue(result["ascensions"])
        self.assertNotIn("trees", result["meta"])
        paths = worker.call_args.args[1]
        self.assertEqual({p["ascendancy"] for p in paths}, {"Knight", "Master at Arms"})
        for p in paths:
            self.assertLessEqual(len(p["path"]), 8)
            if p["ascendancy"] == "Knight":
                self.assertTrue(any(set(p["path"]) <= set(t) for t in sample["trees"]))
                self.assertNotIn(36189, p["path"])  # Bannerlord requires a variant.
        root = ET.fromstring(self.args["build"])
        spec = root.find("Tree/Spec")
        spec.set("ascendancyInternalId", "Duelist2")
        spec.set("nodes", "39383,55891,39210")
        self.args["build"] = ET.tostring(root, encoding="unicode")
        planner.plan_build(self.db, self.args, ascendancy=True)
        for p in worker.call_args.args[1]:
            self.assertEqual(p["ascendancy"], "Knight")
            self.assertLessEqual(len(p["path"]), 6)
            self.assertFalse({39383, 55891, 39210}.intersection(p["path"]))
        with self.assertRaises(ValueError):
            planner.plan_build(self.db, dict(self.args, guide="master"), ascendancy=True)

    @patch("poegraph.planner.evaluate_routes", side_effect=evaluate)
    def test_explicit_skill_goal_needs_no_guide_and_keeps_current_skill(self, worker):
        args = dict(self.args, guide="skill", goalSkill="Flicker Strike")
        with patch("poegraph.planner.passive_meta", return_value=None):
            result = planner.plan_build(self.db, args)
        self.assertEqual((result["skill"], result["currentSkill"]), ("Flicker Strike", "Mock"))
        self.assertEqual(worker.call_args.args[0], args["build"])
        self.assertEqual(result["source"], "focus")
        self.assertEqual(result["requirement"], dict(skill="Flicker Strike", rank=13, level=52,
                                                     str=0, dex=51, int=51))
        self.assertTrue(result["winner"])
        for invalid in ("Rapid Attacks I", "No such gem", "", None, []):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                planner.plan_build(self.db, dict(args, goalSkill=invalid))
        with self.assertRaises(ValueError):
            planner.plan_build(self.db, dict(args, target=args["build"]))
        worker.assert_called_once()

    @patch("poegraph.planner.evaluate_routes", side_effect=evaluate)
    def test_real_graph_target_priority_cap_and_fallback(self, worker):
        result = planner.plan_build(self.db, self.args)
        self.assertEqual(result["skill"], "Cyclone")
        self.assertEqual(result["source"], "guides")
        self.assertLessEqual(result["tested"], 12)
        self.assertTrue(result["winner"])
        json.dumps(result, allow_nan=False)
        root = ET.fromstring(self.args["build"])
        ids = [a["id"] for a in result["winner"]["path"]]
        spec = root.find("Tree/Spec")
        spec.set("nodes", ",".join(filter(None, [spec.get("nodes"), *map(str, ids)])))
        data = dict(self.args, guide="own", target=ET.tostring(root, encoding="unicode"), points=3)
        result = planner.plan_build(self.db, data)
        self.assertEqual(result["source"], "target")
        self.assertIsNone(result["meta"])
        self.assertTrue(result["winner"])
        self.assertTrue(set(i["id"] for i in result["winner"]["path"]) <= set(ids))
        with patch("poegraph.planner.passive_meta", return_value=None):
            result = planner.plan_build(self.db, dict(self.args, guide="adaptive"))
            self.assertEqual(result["source"], "focus")
            self.assertEqual(result["tested"], len(worker.call_args.args[1]))
            self.assertTrue(result["winner"])
