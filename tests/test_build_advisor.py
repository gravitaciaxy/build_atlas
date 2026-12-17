"""The character overview must compare like-for-like snapshots and real graph paths."""
import base64
import gzip
import json
import os
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from poegraph import build_upgrades as upgrades, engine, planner, route_eval
from poegraph.farming import WAYSTONE_LINES, atlas_paths
from poegraph.store import DB, ROOT, connect, latest
from poegraph.upgrade_targets import _bases, _pool, _roll, search_url, targets


SAMPLE = (ROOT / "data/example.xml").read_text("utf8")
STATS = dict(TotalDPS=100, TotalEHP=300, Life=200, EnergyShield=0, FireResist=75,
             ColdResist=65, LightningResist=38, ChaosResist=0, HitChance=99,
             Str=40, Dex=30, Int=20, ReqStr=36, ReqDex=21, SpiritUnreserved=4,
             ManaUnreserved=15, ManaCost=9, EffectiveMovementSpeedMod=1)
RANK = dict(rank=6, level=18, str=38, dex=35, int=12)


class UpgradePolicy(unittest.TestCase):
    def test_only_large_changes_get_a_buy_recommendation(self):
        for change, metric in [({"TotalDPS": 120}, "TotalDPS"), ({"Life": 230}, "pool"),
                               ({"TotalEHP": 345}, "TotalEHP"), ({"LightningResist": 63}, "resists"),
                               ({"EffectiveMovementSpeedMod": 1.15}, "speed"), ({"Dex": 35}, "attributes")]:
            with self.subTest(metric=metric):
                result = upgrades._impact(STATS, dict(STATS, **change), RANK)
                self.assertEqual(result["strongest"], metric)
                self.assertTrue(result["major"])
        self.assertFalse(upgrades._impact(STATS, dict(STATS, TotalDPS=119.99), RANK)["major"])
        self.assertIsNone(upgrades._impact(STATS, dict(STATS, Int=100), RANK))
        self.assertIsNone(upgrades._impact(STATS, STATS, RANK))
        es = dict(STATS, Life=1, EnergyShield=500)
        self.assertTrue(upgrades._impact(es, dict(es, EnergyShield=600), RANK)["major"])

    def test_survival_resource_and_gem_losses_veto_large_damage_gains(self):
        for change in (dict(TotalEHP=299.99), dict(Life=199), dict(FireResist=74), dict(HitChance=98),
                       dict(SpiritUnreserved=-1), dict(ManaCost=16), dict(ManaUnreserved=7),
                       dict(EffectiveMovementSpeedMod=.999), dict(Dex=29), dict(Str=39), dict(ReqStr=41)):
            with self.subTest(change=change):
                self.assertIsNone(upgrades._impact(STATS, dict(STATS, TotalDPS=350, **change), RANK))
        self.assertIsNone(upgrades._impact(STATS, dict(STATS, TotalDPS=99.99, Life=400), RANK))
        self.assertIsNone(upgrades._impact(STATS, False, RANK))
        self.assertIsNone(upgrades._impact(STATS, {"TotalDPS": 400}, RANK))

    def test_one_significant_gain_survives_shortlisting_and_every_slot_gets_a_trial(self):
        balanced = dict(STATS, TotalDPS=119, TotalEHP=344, Life=229, LightningResist=62)
        major = dict(STATS, TotalDPS=120)
        items = [dict(item=str(i), slot="Amulet") for i in range(13)] + [dict(item="14", slot="Ring 2")]
        preview = [balanced] * 12 + [major, balanced]
        with patch.object(upgrades, "_generate", return_value={"preview": preview}):
            picks = upgrades._shortlist(b"", items, STATS, RANK, None, None)
        self.assertEqual(len(picks), 12)
        self.assertEqual(picks[:2], items[-2:])

    def test_preview_requests_full_dps_and_missing_measurements_are_still_rejected(self):
        stats = dict(STATS, FullDPS=150)
        items = [dict(slot="Weapon 1", item=str(i)) for i in range(3)]
        preview = [dict(STATS, TotalDPS=300), dict(stats, TotalDPS=290, FullDPS=149),
                   dict(stats, TotalDPS=140, FullDPS=190)]
        with patch.object(upgrades, "_generate", return_value={"preview": preview}) as engine:
            picks = upgrades._shortlist(b"", items, stats, RANK, None, None)
            self.assertEqual(engine.call_args.args[1]["objective"], "FullDPS")
            self.assertEqual(picks, [items[2]])

    def test_catch_up_does_not_skip_the_next_gem_or_overcount_attributes(self):
        goal = dict(RANK, rank=7, level=22, str=42, dex=55)
        adaptive = dict(level=5, ranks=[RANK, goal])
        self.assertEqual(upgrades._next_rank(adaptive, 65), RANK)
        self.assertEqual(upgrades._rank_goal(adaptive, 17, RANK), RANK)
        self.assertEqual(upgrades._rank_goal(adaptive, 65, RANK), goal)
        self.assertIsNone(upgrades._next_rank(dict(adaptive, level=7), 65))
        row = upgrades._impact(STATS, dict(STATS, Dex=70), RANK, goal)
        self.assertEqual(row["gained"], {"Dex": 25})
        self.assertEqual(row["values"]["attributes"], 25)
        self.assertIsNone(upgrades._impact(STATS, dict(STATS, Dex=70, Str=37), RANK, goal))

    def test_requests_are_validated_before_starting_a_worker(self):
        with patch.object(upgrades, "upgrade_session") as start:
            for body in (None, {}, {"build": SAMPLE, "live": True}, {"build": SAMPLE, "league": "test\n/"},
                         {"build": SAMPLE, "budget": 0}, {"build": SAMPLE, "currency": "fake"},
                         {"build": "not a PoB export"}):
                with self.subTest(body=body), self.assertRaises((ValueError, TypeError)):
                    upgrades.build_upgrades(None, body)
            start.assert_not_called()

    def test_forecast_validation_after_sharing_prefixes(self):
        full = [dict(op="add", id=i) for i in range(18)]
        plans = [full[:1], full[:6], full[:12], full]
        rows, names = route_eval._validate(plans, False, forecast=True)
        self.assertEqual(route_eval._pack(rows, names)[0]["routes"], [full])
        for bad in ([full + [dict(op="add", id=21)]],
                    [[dict(op="add", id=i)] for i in range(7)], [full]*25):
            with self.assertRaises(ValueError):
                route_eval._validate(bad, False, forecast=True)
        for payload in ({"forecast": 1}, {"weapons": [3]}, {"weapons": ["Sword"]*3}):
            with self.assertRaises(ValueError):
                planner.plan_build(None, dict(payload, build=SAMPLE))
        with self.assertRaises(ValueError):
            planner.plan_build(None, dict(build=SAMPLE, forecast=True), ascendancy=True)

    def test_weapon_and_utility_classification(self):
        nodes = {i: {"stats": [line]} for i, line in enumerate((
            "30% increased Damage with Bows", "30% increased Damage with Crossbows",
            "15% increased Mana Regeneration Rate", "8% increased maximum Life",
            "8% increased Attack Speed", "Hits Break 30% increased Armour on targets with Ailments",
            "12% increased Evasion Rating and maximum Energy Shield", "15% increased Elemental Damage"))}
        t = planner.Tree(nodes, {}, {}, {}, set(), set(nodes), {}, {}, False, "attack", {})
        roles = planner._purposes(t, ["Crossbow"], "attack", {"attack": True, "cold": True})
        self.assertEqual(roles[0], set())
        self.assertIn("damage", roles[1])
        self.assertIn("utility", roles[2])
        self.assertIn("defence", roles[3])
        self.assertIn("damage", roles[4])
        self.assertNotIn("defence", roles[5])
        self.assertIn("defence", roles[6])
        self.assertIn("damage", roles[7])


@unittest.skipUnless(DB.is_file(), "needs local graph")
class AdvisorGraph(unittest.TestCase):
    def setUp(self):
        self.db = connect(readonly=True)
        self.addCleanup(self.db.close)
        self.sid = latest(self.db, "1.0")["sid"]

    def test_two_ring_positions_kept_separate_and_uniques_not_replaced(self):
        before = dict(level=17, stats=STATS, profile={})
        gear = {"Helmet": {"rarity": "UNIQUE"}, "Body Armour": {"rarity": "RELIC"},
                "Weapon 1": dict(base="Bastard Sword", kind="Two Hand Sword", rarity="NORMAL")}
        rows = list(targets(self.db, self.sid, before, gear, "melee", RANK))
        slots = {u["slot"] for u in rows}
        self.assertTrue({"Weapon 1", "Ring 1", "Ring 2", "Amulet", "Boots"} <= slots)
        self.assertFalse({"Helmet", "Body Armour", "Weapon 2"} & slots)
        bases = _bases(self.db, self.sid, 17)
        pools = {}
        for u in rows:
            name = u["base"]
            if name not in pools:
                pools[name] = _pool(self.db, self.sid, bases[name], 17)
            self.assertLessEqual(u["baseLevel"], 17)
            self.assertLessEqual(len(u["affixes"]), 4)
            self.assertEqual(len({m["group"] for m in u["affixes"]}), len(u["affixes"]))
            self.assertNotIn("(", "\n".join(u["mods"]))
            for m in u["affixes"]:
                self.assertEqual(m, pools[name][m["group"]])
                self.assertLessEqual(m["level"], 17)
            if u["slot"] == "Weapon 1":
                self.assertEqual(bases[name]["type"], "Two Hand Sword")
        self.assertEqual(_roll("Adds (1-5) to (7-10)"), "Adds 3 to 8")
        self.assertEqual(_roll("Leech (6-6.9)% of Physical Attack Damage as Mana"),
                         "Leech 6.4% of Physical Attack Damage as Mana")

    def test_trade_link_is_a_public_filter_and_contains_no_character(self):
        before = dict(level=17, stats=STATS, className="Duelist", items={"Helmet": "My private helmet"})
        item = next(targets(self.db, self.sid, before, {}, "attack", None))
        link = search_url(self.db, self.sid, item, "League Name", 17, 15, "exalted")
        self.assertTrue(link.startswith("https://www.pathofexile.com/trade2/search/poe2/League%20Name/"))
        data = gzip.decompress(base64.urlsafe_b64decode(link.rsplit("/", 1)[-1])).decode()
        query = json.loads(data)
        self.assertEqual(query["type"], item["base"])
        self.assertTrue(query["stats"][0]["filters"])
        self.assertEqual(query["filters"]["req_filters"]["filters"]["lvl"]["max"], 17)
        self.assertEqual(query["filters"]["trade_filters"]["filters"]["price"]["max"], 15)
        self.assertNotIn("My private helmet", data)
        self.assertNotIn("Duelist", data)

    def test_future_attribute_gap_does_not_consume_both_weapon_suffixes(self):
        before = dict(level=17, stats=STATS, profile={})
        gear = {"Weapon 1": dict(base="Bastard Sword", kind="Two Hand Sword", rarity="NORMAL")}
        future = dict(RANK, str=47, dex=44)
        picks = list(targets(self.db, self.sid, before, gear, "melee", future))
        groups = [set(m["group"] for m in r["affixes"]) for r in picks if r["slot"] == "Weapon 1"]
        self.assertTrue(any("LocalIncreasedAttackSpeed" in mods for mods in groups))
        self.assertTrue(any({"Strength", "Dexterity"} <= mods for mods in groups))

    def test_atlas_directions_are_reachable_in_the_active_observation(self):
        paths = atlas_paths(self.db, self.sid)
        self.assertTrue({"essence", "moreEssence", "shrines", "stones", "rares", "breach",
                         "delirium", "abyss", "ritual", "expedition", "bosses"} <= paths.keys())
        roots = {r[0] for r in self.db.execute(
            "SELECT dst FROM edges WHERE sid=? AND src='catalog:atlas' AND rel='STARTS_AT'", (self.sid,))}
        for key, path in paths.items():
            previous = roots
            for n in path:
                with self.subTest(key=key, id=n["id"]):
                    self.assertTrue(any(self.db.execute("SELECT 1 FROM edges WHERE sid=? AND src=? AND dst=? "
                        "AND rel='ATLAS_CONNECTION'", (self.sid, parent, n["id"])).fetchone() for parent in previous))
                previous = {n["id"]}
        self.assertFalse(atlas_paths(self.db, -1))
        self.assertTrue(all(len(parts) >= 2 for parts in WAYSTONE_LINES.values()))

    def test_future_routes_are_connected_and_constrained_by_an_explicit_tree(self):
        def simulate(build, plans, focus):
            route_eval._validate(plans, False, forecast=True)
            rows = []
            for moves in plans:
                steps = [dict(STATS, TotalDPS=100+k) for k in range(1, len(moves)+1)]
                rows.append(dict(ok=True, stats=steps[-1], steps=steps, extra=0, spent=16+len(moves),
                                 delta=planner._delta(steps[-1], STATS)))
            return dict(base=STATS, spent=16, asc=0, extra=0, candidates=rows, skill="Charged Slash", warnings=[])
        options = dict(build=SAMPLE, weapons=["Two Hand Sword"], forecast=True, focus="melee", stats=STATS,
                       refund=False, attribute=False)
        with patch.object(planner, "evaluate_forecast", side_effect=simulate):
            report = planner.plan_build(self.db, options)
            self.assertEqual((report["horizon"], report["interval"]), (15, 5))
            route = report["winner"]
            self.assertEqual(route["points"], 15)
            for action in route["actions"]:
                name, props = self.db.execute("SELECT name,props FROM nodes WHERE sid=? AND id=?",
                                              (self.sid, action["graphId"])).fetchone()
                self.assertEqual(name, action.get("attr", action["name"]))
                self.assertEqual(json.loads(props).get("stats") or [], action["stats"])
            target = ET.fromstring(SAMPLE)
            spec = target.find("Tree/Spec")
            active = set(map(int, spec.get("nodes").split(",")))
            for action in route["actions"]:
                self.assertIn(action["fromId"], active)
                self.assertNotIn(action["id"], active)
                active.add(action["id"])
            ids = [step["id"] for step in route["actions"][:2]]
            spec.set("nodes", spec.get("nodes")+","+ ",".join(map(str, ids)))
            custom = planner.plan_build(self.db, dict(options, target=ET.tostring(target, encoding="unicode"), guide="own"))
            self.assertEqual(custom["source"], "target")
            self.assertEqual({a["id"] for a in custom["winner"]["actions"]}, set(ids))

        def capped(build, plans, focus):
            report = simulate(build, plans, focus)
            for row in report["candidates"]:
                if len(row["steps"]) > 3:
                    row.update(ok=False, reasons=["limit"])
            return report

        with patch.object(planner, "evaluate_forecast", side_effect=capped):
            partial = planner.plan_build(self.db, options)
            self.assertEqual(partial["winner"]["points"], 3)
            self.assertEqual(len(partial["winner"]["actions"]), 3)

    def test_shared_forecast_verifies_each_pob_snapshot_once(self):
        from tests.test_route_eval import snapshot
        ids = [43201, 43383, 44605]
        plan = [dict(op="add", id=i) for i in ids]
        response = dict(base=snapshot(), results=[[snapshot(*ids[:n]) for n in range(1, 4)]])
        with patch.object(route_eval, "_calculate", return_value=response) as worker, \
                patch.object(route_eval, "check_snapshot", return_value=[]) as verify:
            result = route_eval.evaluate_forecast(SAMPLE, [plan[:n] for n in range(1, 4)], "melee")
        worker.assert_called_once()
        self.assertEqual(verify.call_count, 4)
        self.assertEqual([row["delta"]["TotalDPS"] for row in result["candidates"]], [1, 2, 3])

    @unittest.skipUnless(os.name == "nt" and engine._DLL.exists(), "needs pinned Windows PoB")
    def test_full_worker_agrees_with_a_separate_pob_comparison(self):
        from poegraph.calculator import calculate
        report = upgrades.build_upgrades(self.db, {"build": SAMPLE})
        self.assertGreaterEqual(report["screened"], report["evaluated"])
        self.assertTrue(0 < report["evaluated"] <= 12)
        top = report["upgrades"][0]
        self.assertEqual(top["slot"], "Weapon 1")
        self.assertTrue(top["major"])
        for row in report["upgrades"]:
            self.assertFalse(upgrades.losses(report["before"]["stats"], row["after"]), row["slot"])
        comparison = calculate(SAMPLE, top["item"], top["slot"])
        self.assertFalse(comparison["warnings"])
        for field in ("TotalDPS", "TotalEHP", "Life", "LightningResist"):
            self.assertAlmostEqual(comparison["after"]["stats"][field], top["after"][field])
            self.assertAlmostEqual(comparison["before"]["stats"][field], report["before"]["stats"][field])
        self.assertGreater(report["before"]["profile"]["hits"]["Lightning"], 0)
        self.assertEqual(comparison["before"]["gear"]["Weapon 1"]["level"], 8)
