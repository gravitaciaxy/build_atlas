"""Intermediate operands and real PoB results must both detect a corrupted total."""

import os
from pathlib import Path
import unittest
from xml.etree import ElementTree as ET

from poegraph.calculator import _prepare
from poegraph.engine import _calculate
from poegraph.leveling_examples import examples
from poegraph.math_formulas import (
    ELEMENTS, conversion_matrix, converted_base, direct_dot, full_damage, mitigated_hits,
)
from poegraph.mathcheck import crosscheck


ROOT = Path(__file__).resolve().parents[1]


def actor(**overrides):
    row = dict(TotalDPS=0, BleedDPS=0, CorruptingBloodDPS=0, IgniteDPS=0, BurningGroundDPS=0,
               PoisonDPS=0, CausticGroundDPS=0, ImpaleDPS=0, DecayDPS=0, TotalDot=0, CullMultiplier=1)
    row.update(overrides)
    return row


class DamageMathTests(unittest.TestCase):
    def test_strongest_per_ailment_separate_from_impale_count_and_cull(self):
        first = actor(TotalDPS=10, ImpaleDPS=2, TotalDot=4, DecayDPS=3, BleedDPS=9, CullMultiplier=1.2)
        second = actor(TotalDPS=5, ImpaleDPS=1, TotalDot=2, DecayDPS=1, BleedDPS=7, IgniteDPS=6, CullMultiplier=1.5)
        full = dict(groups=[dict(count=3, player=first, stack=True), dict(count=2, player=second)], cap=1000)
        # 48 direct and impale, 14 direct DoT, 4 decay, best bleed 9, best ignite 6.
        self.assertEqual(full_damage(full), (33, 121.5))
        self.assertEqual(full_damage(dict(full, cap=10)), (10, 87))
        self.assertEqual(full_damage(dict(full, groups=[])), (0, 0))
        audit = crosscheck(dict(FullDPS=0), dict(extended=dict(full=full, references=dict(FullDotDPS=33))))
        self.assertEqual(audit["failed"], ["FullDPS"])
        del second["TotalDot"]
        audit = crosscheck(dict(FullDPS=121.5), dict(extended=dict(full=full)))
        self.assertIn("FullDPS", audit["skipped"])

    def test_absolution_counts_player_once_and_minions_individually(self):
        player = actor(TotalDPS=4, TotalDot=8, PoisonDPS=20)
        minion = actor(TotalDPS=10, TotalDot=2, PoisonDPS=22)
        group = dict(count=3, player=player, minion=minion, once=True, stack=True)
        self.assertEqual(full_damage(dict(groups=[group], cap=100)), (32, 66))

    def test_dot_stack_limit_and_decay_uptime(self):
        row = dict(base=8, decay=4, uptime=50, mods=dict(inc=50, more=2), multiplier=0, effective=.5)
        stack = dict(speed=2, duration=3, mult=.5, quantity=2)
        self.assertEqual(direct_dot([row], 100, stack), 90)
        self.assertEqual(direct_dot([row], 60, stack), 60)

    def test_skill_global_and_gained_damage_do_not_reconvert(self):
        raw = {key: {k: dict.fromkeys(ELEMENTS, 0) for k in ELEMENTS}
               for key in ("skill", "global", "gain", "skillGain")}
        raw["skill"]["Physical"]["Lightning"] = 80
        raw["global"]["Lightning"]["Cold"] = 50
        raw["global"]["Physical"]["Fire"] = 50
        raw["gain"]["Lightning"]["Fire"] = 25
        raw["skillGain"]["Fire"]["Chaos"] = 50
        base = dict.fromkeys(ELEMENTS, 0)
        base["Physical"] = 100
        matrix = conversion_matrix(raw)
        actual = converted_base(raw, matrix, base)
        expected = dict(Physical=10, Lightning=40, Cold=40, Fire=20, Chaos=5)
        for key in ELEMENTS:
            self.assertAlmostEqual(actual[key], expected[key])
        cold = converted_base(dict(raw, cold=True), matrix, base)
        self.assertEqual((cold["Cold"], cold["Chaos"]), (55, 0))
        raw["skill"]["Physical"].update(Lightning=150, Cold=50)
        # 75/25 after normalizing. Both final .5 percentages round up.
        matrix = conversion_matrix(raw)
        self.assertEqual((matrix["Physical"]["Lightning"], matrix["Physical"]["Cold"]), (.38, .63))

    def test_per_hit_depletion_overkill_chaos_shield_mana_and_block(self):
        sim = dict(life=100, mana=10, sharedMana=50, shield=20, doubleChaos=True, ward=10, recoup=0,
                   speed=8, maxIterations=50, block=0, blockEffect=100, suppress=0, suppressEffect=50,
                   deflect=0, deflectEffect=40, types={k: dict(taken=0, mana=0, bypass=0) for k in ELEMENTS})
        sim["types"]["Chaos"]["taken"] = 20
        row = dict(category="Melee", sim=sim)
        self.assertEqual(mitigated_hits(row), 6.5)
        sim.update(ward=0, sharedMana=0, shield=0, block=50)
        self.assertEqual(mitigated_hits(row), 10)
        sim.update(life=503)
        self.assertAlmostEqual(mitigated_hits(row), 50.3)


@unittest.skipUnless(os.name == "nt" and (ROOT / ".cache/pob/runtime/lua51.dll").is_file(),
                     "requires the pinned PoB2 Windows runtime")
class PoBDamageTests(unittest.TestCase):
    def run_build(self, root):
        xml = _prepare(ET.tostring(root, encoding="unicode"))
        row = _calculate(-1, b"\0".join((xml, b"", b"Weapon 1")))["before"]
        self.assertFalse(row["disabled"])
        stats, inputs = row["stats"], row["operands"]
        audit = crosscheck(stats, inputs)
        self.assertFalse(audit["failed"])
        self.assertFalse(audit["skipped"])
        return stats, inputs, {c["stat"]: c["python"] for c in audit["checks"]}

    def test_two_groups_with_direct_dot_and_ignite(self):
        builds = examples()
        root = ET.fromstring(builds["Witch"])
        group = root.find("Skills/SkillSet")
        ET.SubElement(group.find("Skill/Gem"), "StatSetIndex", grantedEffect="EssenceDrainPlayer", index="2")
        group.append(ET.fromstring(builds["Sorceress"]).find("Skills/SkillSet/Skill"))
        stats, inputs, calculated = self.run_build(root)
        self.assertAlmostEqual(calculated["TotalDot"], 992 / 60)
        self.assertGreater(calculated["FullDotDPS"], calculated["TotalDot"])
        self.assertGreater(calculated["FullDPS"], calculated["FullDotDPS"])
        for key in ("FullDPS", "TotalDot", "TotalEHP"):
            altered = dict(stats)
            altered[key] += 1
            self.assertIn(key, crosscheck(altered, inputs)["failed"])
        inputs["extended"]["dots"][0]["base"] += 1
        self.assertIn("TotalDot", crosscheck(stats, inputs)["failed"])

    def test_conversion_and_pool_simulation_against_live_pob(self):
        root = ET.fromstring(examples()["Ranger"])
        mods = ["+360 to maximum Energy Shield", "30% of Damage is taken from Mana before Life",
                "50% of Lightning Damage Converted to Cold Damage", "Gain 25% of Damage as Extra Chaos Damage"]
        ET.SubElement(root.find("Config/ConfigSet"), "CustomModifierBlock", enabled="true").text = "\n".join(mods)
        stats, inputs, calculated = self.run_build(root)
        m = inputs["extended"]
        self.assertEqual(m["ehp"]["sim"]["shield"], 360)
        self.assertEqual(m["ehp"]["sim"]["sharedMana"], 30)
        self.assertAlmostEqual(calculated["ColdSummedMinBase.1"], 2.716)
        self.assertAlmostEqual(calculated["ChaosSummedMinBase.1"], 1.6975)
        m["damage"]["global"]["Lightning"]["Cold"] = 0
        m["ehp"]["sim"]["shield"] = 0
        failed = crosscheck(stats, inputs)["failed"]
        self.assertIn("ColdSummedMinBase.1", failed)
        self.assertIn("NumberOfMitigatedDamagingHits", failed)
        self.assertIn("TotalEHP", failed)
