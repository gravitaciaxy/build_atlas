"""One shared passive point for clearing and boss damage."""
from copy import deepcopy
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from poegraph import optimizer as opt
from poegraph.skill_roles import scenarios


ROOT = Path(__file__).resolve().parents[1]
DEMO = (ROOT / "data/example.xml").read_text("utf8")


def _request():
    root = ET.fromstring(DEMO)
    skills = root.find("Skills/SkillSet")
    group = ET.SubElement(skills, "Skill", enabled="true", set1="true", mainActiveSkill="1")
    ET.SubElement(group, "Gem", nameSpec="Cyclone", skillId="CyclonePlayer", variantId="Cyclone",
                  gemId="Metadata/Items/Gems/SkillGemCyclone", level="5", quality="0", enabled="true")
    return dict(build=ET.tostring(root, encoding="unicode"), items=[], budget=0, passiveAdvice=True,
                roles=dict(clear=1, boss=2, bossWeight=75), tree=dict(mode="add", limit=17), minima={})


def _pair(clear=100, boss=1000):
    pair = []
    for i, (name, enemy, damage) in enumerate((("Charged Slash", "None", clear), ("Cyclone", "Boss", boss))):
        stats = dict(TotalDPS=damage, Life=300, EnergyShield=0, TotalEHP=500 - i * 50,
                     FireResist=20, ColdResist=0, LightningResist=10, ChaosResist=-10)
        pair.append(dict(skill=name, skillId=name, mainGroup=i + 1, groupSkill=1, enemy=enemy,
                         disabled=False, requiredLevel=10, level=17, items={}, stats=stats, warnings=[],
                         crosscheck={"skipped": [], "failed": []}, stableWarnings=True))
    return pair


class RolePointTests(unittest.TestCase):
    def setUp(self):
        self.payload = _request()
        self.profiles = scenarios(opt._prepare(self.payload["build"]), self.payload["roles"])

    def test_only_strict_one_point_advice_can_use_roles(self):
        with patch.object(opt, "_run") as worker:
            for bad in (dict(passiveAdvice=False), dict(strict=False), dict(items=[{}]), dict(enemy="Boss"),
                        dict(minima={"Life": 5}), dict(tree={"mode": "swap"}), dict(roles=None)):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    opt.optimize({**self.payload, **bad})
            worker.assert_not_called()

    def test_relative_gains_separate_floors_and_broken_candidates(self):
        base = _pair()
        roles, floors = opt._point_roles(self.profiles, base)
        # A larger absolute boss gain loses to the higher combined percentage.
        rows = [base, _pair(130, 1020), _pair(100, 1100)]
        for i in (0, 1):
            worse = _pair(200, 2000)
            worse[i]["stats"]["TotalEHP"] -= 1
            rows.append(worse)
        for changed in (dict(mainGroup=1), dict(skill="Other"), dict(enemy="None"), dict(stableWarnings=False),
                        dict(warnings=["new warning"]), dict(disabled=True)):
            other = _pair(200, 2000)
            other[1].update(changed)
            rows.append(other)
        rows.append(_pair(200, 0))
        missing = _pair(200, 2000)
        del missing[1]["stats"]["TotalDPS"]
        rows.append(missing)
        plans = [dict(ids=[], cost=0, index=i) for i in range(len(rows))]
        valid, rejected = opt._rank(plans, rows, "TotalDPS", {}, True, per_scenario=floors, roles=roles)
        self.assertEqual([row["index"] for row in valid], [1, 2, 0])
        self.assertEqual(len(rejected), len(rows) - 3)
        self.assertAlmostEqual(valid[0]["score"], 9)
        self.assertAlmostEqual(valid[0]["gains"][0], 30)
        self.assertAlmostEqual(valid[0]["gains"][1], 2)
        self.assertEqual(valid[-1]["gains"], [0, 0])
        self.assertEqual(valid[-1]["score"], 0)

    def test_invalid_baseline_cannot_anchor_a_percentage(self):
        for damage in (0, -1, None, float("inf")):
            with self.subTest(damage=damage), self.assertRaises(ValueError):
                opt._point_roles(self.profiles, _pair(boss=damage))
        for field in ("Life", "EnergyShield", "TotalEHP", "FireResist", "ColdResist",
                      "LightningResist", "ChaosResist", "TotalDPS"):
            base = _pair()
            del base[0]["stats"][field]
            with self.subTest(field=field), self.assertRaises(ValueError):
                opt._point_roles(self.profiles, base)

    def test_only_identical_known_import_warnings_survive_before_truncation(self):
        notice = ("You have too many gem groups allocated. Max allowed is 9. "
                  "You have 10 non-item/non-granted gem groups allocated.")
        raw = _pair()
        for row in raw:
            row.update(warnings=[notice], unsupported=[dict(slot="Charm 1", partial=False,
                                                           line="Used when you become Poisoned")])
        rows = [deepcopy(raw) for _ in range(4)]
        rows[2][1]["warnings"].append("different")
        rows[3][0]["unsupported"].clear()
        with patch.object(opt, "_calculate", return_value={"results": rows}), \
                patch.object(opt, "_verify_import"), patch.object(opt, "check_snapshot", return_value=[]):
            results = opt._run(b"clear", b"boss", [], [{"ids": []}] * len(rows), role_advice=True)
        self.assertTrue(all(r["stableWarnings"] for r in results[1]))
        self.assertFalse(results[2][1]["stableWarnings"])
        self.assertFalse(results[3][0]["stableWarnings"])

    def test_retry_repeats_baseline_and_rejects_drift(self):
        plans = [{"ids": []}, {"ids": [1]}, {"ids": [2]}]
        first = [_pair(), _pair(110)]
        for second in (_pair(), _pair(boss=999)):
            with patch.object(opt, "_run", side_effect=[opt._BatchTimeout(), first, [second, _pair(120)]]) as run:
                if second == first[0]:
                    result = opt._point_pairs(b"clear", b"boss", plans, _pair())
                    self.assertEqual(result, first + [_pair(120)])
                else:
                    with self.assertRaises(RuntimeError):
                        opt._point_pairs(b"clear", b"boss", plans, _pair())
                self.assertEqual(run.call_args.args[3], [plans[0], plans[2]])

    def test_boss_export_is_reopened_independently_and_must_match(self):
        clear, boss = [profile["xml"] for profile in self.profiles]
        exports = _pair()
        exports[0]["xml"], exports[1]["xml"] = clear.decode(), boss.decode()
        reopened = _pair()
        reopened[1]["mainGroup"] = 1
        with patch.object(opt, "_run", side_effect=[[exports], [reopened]]) as run:
            with self.assertRaisesRegex(RuntimeError, "Повторный импорт"):
                opt._confirm(clear, boss, [], {"scenarios": _pair()}, "", role_pair=True)
            self.assertEqual(run.call_args.args[:2], (clear, boss))

    @unittest.skipUnless(os.name == "nt" and (ROOT / ".cache/pob/runtime/lua51.dll").is_file(),
                         "requires the pinned PoB2 Windows runtime")
    def test_real_both_groups_recalculated_and_reimported(self):
        report = opt.optimize(self.payload)
        self.assertTrue(report["verified"])
        self.assertFalse(report["provisional"])
        self.assertFalse(report.get("code"))
        self.assertEqual([p["weight"] for p in report["roles"]], [0.25, 0.75])
        self.assertEqual([p["skill"] for p in report["roles"]], ["Charged Slash", "Cyclone"])
        self.assertTrue(all("xml" not in p for p in report["roles"]))
        best = report["ranked"][0]
        self.assertGreater(best["score"], 0)
        for role, base, result, gain in zip(report["roles"], report["original"], best["scenarios"],
                                            best["gains"], strict=True):
            self.assertEqual((result["mainGroup"], result["enemy"]), (role["group"], role["enemy"]))
            self.assertEqual(role["dps"], base["stats"]["TotalDPS"])
            self.assertAlmostEqual(gain, (result["stats"]["TotalDPS"] / role["dps"] - 1) * 100)
            self.assertEqual(set(result["passives"]["paid"]) - set(base["passives"]["paid"]),
                             {best["tree"]["target"]["id"]})
