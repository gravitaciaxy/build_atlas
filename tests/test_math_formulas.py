import unittest

from poegraph.math_formulas import (
    aggregate, block_chance, combined_damage, crit, crit_multiplier, defence, direct_dot, ehp,
    evade, hit, mana_cost, maximum_hit, movement, regen, requirement, resistance, rounded,
    skill_speed, unreserved,
)
from poegraph.mathcheck import crosscheck


def mods(base=0, inc=0, more=1):
    return dict(base=base, inc=inc, more=more)


class FinalFormulaTests(unittest.TestCase):
    def test_rounding_and_negative_free_reserve(self):
        self.assertEqual(rounded(-2.5), -2)
        self.assertEqual(rounded(2.5), 3)
        self.assertEqual(unreserved(101, dict(flat=55, percent=50)), -5)
        self.assertEqual(regen(150, dict(flat=1, percent=2, inc=25, more=1.5)), 7.5)
        self.assertEqual(regen(150, dict(flat=1, percent=2, inc=25, more=1.5, redirected=True)), 6)
        self.assertEqual(regen(150, dict(disabled=True)), 0)

    def test_requirements_by_source_and_exceptions(self):
        row = dict(Weapon=mods(inc=-20), Gem=mods(), Item=mods(),
                   sources=[dict(kind="Weapon", Dex=41, melee=True), dict(kind="Gem", Dex=30),
                            dict(kind="Support Gems", Dex=20)])
        stats = dict(Str=35, Dex=10, Int=20)
        self.assertEqual(requirement("Dex", row, stats), 32)
        self.assertEqual(requirement("Dex", dict(row, strength=True), stats), 30)
        self.assertEqual(requirement("Dex", dict(row, highest=True, strength=True), stats), 20)
        self.assertEqual(requirement("Dex", dict(row, ignore=True), stats), 0)

    def test_resistance_limits_block_bonus_and_truncation(self):
        m = dict(resistFloor=-200, resistCap=90, block=dict(toResist=True, extraMax=7))
        self.assertEqual(resistance(dict(mods=mods(85, inc=10), max=75), m), (82, 11))
        self.assertEqual(resistance(dict(mods=mods(-25, inc=10), max=75), m), (-27, 0))
        self.assertEqual(resistance(dict(mods=mods(-300), max=75), m), (-200, 0))
        self.assertEqual(resistance(dict(override=130, max=89), m), (90, 40))
        row = dict(shield=40, mods=mods(4, inc=25), baseMax=50, extraMax=3, cap=90)
        self.assertEqual(block_chance(row), 53)
        self.assertEqual(block_chance(dict(row, toResist=True)), 50)
        self.assertEqual(block_chance(dict(row, disabled=True)), 0)

    def test_defence_slot_modifiers_and_unlucky_evade(self):
        row = {"global": mods(4, 25), "slots": [mods(100, 25, .75), mods(10, 10)], "total": 2}
        self.assertEqual(defence("Armour", row), 112)
        self.assertEqual(defence("EnergyShield", dict(row, override=29)), 29)
        ev = dict(enemy=mods(100), chance=mods(), melee=mods(), meleeChance=mods(), base=0, cap=95)
        self.assertEqual(evade(400, ev), 47)
        self.assertAlmostEqual(evade(400, dict(ev, unlucky=True)), 22.09)
        self.assertEqual(evade(400, dict(ev, disabled=True)), 0)

    def test_maximum_hit_inverse_with_and_without_armour(self):
        row = dict(pool=334, armour=90, flat=0, enemy=1, ratio=10, taken=1,
                   mitigation=0, resist=1, reduction=45, base=0, overwhelm=0, maximum=90)
        self.assertEqual(maximum_hit(row), 342)
        self.assertEqual(maximum_hit(dict(row, armour=0, resist=.25, reduction=0)), 1336)
        self.assertEqual(maximum_hit(dict(row, armour=0, resist=1.1, reduction=0)), 304)
        self.assertEqual(maximum_hit(dict(row, armour=0, resist=1, reduction=0, flat=14, enemy=2)), 160)

    def test_ehp_average_categories_and_worst_of(self):
        row = dict(category="Average", hits=4, incoming=100, worst=1, attack=0, spell=0,
                   projectiles=0, avoid=0, Melee=50, Projectile=50, Spell=0, SpellProjectile=0)
        self.assertAlmostEqual(ehp(row), 400 / .75)
        self.assertAlmostEqual(ehp(dict(row, worst=2, category="Melee")), 400 / .75)
        self.assertEqual(ehp(dict(row, worst=4, category="Spell")), 400)
        self.assertEqual(ehp(dict(row, category="Projectile", projectiles=50)), 1600)

    def test_hit_and_crit_apply_different_block_and_accuracy_checks(self):
        hand = dict(accuracy=mods(100), hitMod=mods(), penalty=mods(), enemyBlock=25, reduceBlock=5,
                    critical=mods(1, 100), baseCrit=9, cap=100, multiplier=mods(100, inc=20))
        o = dict(attack=True, effective=True, distance=20, start=20, stop=90, penalty=90,
                 enemyEvasion=mods(500), enemyCrit=mods(), enemyBonus=mods(10, -20), hands=[hand])
        self.assertEqual(hit(o, hand), 40)
        self.assertEqual(crit(o, hand), 10)
        self.assertAlmostEqual(crit(o, dict(hand, lucky=True)), 19)
        self.assertEqual(crit_multiplier(o, hand), 2.04)
        self.assertEqual(aggregate(dict(o, hands=[hand, hand], combined=True), crit), 19)
        self.assertEqual(aggregate(dict(o, hands=[hand, hand], combined=False), crit), 10)
        self.assertIsNone(aggregate(dict(o, hands=[dict(hand, special=True)]), crit))

    def test_movement_and_reloading_differ_from_per_bolt_speed(self):
        row = dict(mods=mods(-.1), action=15, chains=-5, minAction=0, chainsCap=75)
        self.assertAlmostEqual(movement(row), .99)
        self.assertEqual(movement(dict(row, minimum=True)), 1.1)
        o = dict(hands=[dict(rate=2, speed=mods(), addedTime=0)], attack=True, selfCast=True,
                 attackInc=0, extraBase=0, time=mods(), repeats=1, ticks=30,
                 keep=0, reload=1, bolts=2, instant=0)
        self.assertEqual(skill_speed(o, 1), 1)
        self.assertEqual(skill_speed(o, 1, cost=True), .5)

    def test_mana_reductions_round_up_increases_round_down(self):
        row = dict(base=1000, divisor=100, extra=0, support=1.20009, flat=0, mods=mods(1, -30),
                   manaMore=.75, costMore=1.25, efficiency=mods(inc=25), hybrid=0)
        # 12 -> 9 -> 7 -> 8 -> 6 -> 7
        self.assertEqual(mana_cost(row), 7)
        self.assertEqual(mana_cost(dict(row, hybrid=50)), 3)
        self.assertIsNone(mana_cost(dict(row, special=True)))

    def test_direct_dot_and_combined_cap(self):
        dots = [dict(base=20, mods=mods(inc=25), multiplier=20, effective=.5)]
        self.assertEqual(direct_dot(dots, 20), 15)
        row = dict(impale=1, components=[5], cap=17, cull=1.1, reservation=1)
        calculated = dict(AverageDamage=6, TotalDPS=12, TotalDot=15)
        self.assertEqual(combined_damage(row, calculated, {}), 33)
        self.assertAlmostEqual(combined_damage(dict(row, average=True), calculated, {}), 7.7)

    def test_tampering_is_detected_and_missing_operands_never_pass(self):
        inputs = dict(extended=dict(attributes={"Str": mods(20, 10)}))
        report = crosscheck(dict(Str=20, Dex=11, FullDPS=13), inputs)
        self.assertEqual(report["failed"], ["Str"])
        self.assertEqual(report["checks"], [dict(stat="Str", python=22, pob=20, ok=False)])
        self.assertIn("Dex", report["skipped"])
        self.assertEqual(report["unverified"], ["FullDPS"])
