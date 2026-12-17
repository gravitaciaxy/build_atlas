"""A listing pays for one item. Only a fresh calculation may recommend a set."""
from decimal import Decimal
import gzip
from base64 import urlsafe_b64decode
import json
import os
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from poegraph import engine, gear_offers as offers, gear_plan as shopping, gear_slots, pob_trader
from poegraph.calculator import SLOTS, _prepare, _verify_import
from poegraph.combat import mana_shortfall
from poegraph.gear_combinations import GOALS, MAX_TRIALS, Priority, gaps, losses, protected_values, shortlist
from poegraph.i18n import CYRILLIC, english
from poegraph.role_check import stable_warnings
from poegraph.store import DB, ROOT, connect
from tools.check_package_classes import gear_example, verify_gear_plan


D = Decimal
BASE = dict(FireResist=70, ColdResist=70, LightningResist=75, LightningResistOverCap=10,
            MissingFireResist=5, MissingColdResist=5, MissingLightningResist=0, MissingChaosResist=75,
            ChaosResist=0, Str=60, Dex=50, Int=20, ReqStr=50, ReqDex=50, ReqInt=10, Life=800,
            TotalDPS=100, TotalEHP=2000, ManaCost=10, ManaUnreserved=25, SpiritUnreserved=4,
            HitChance=99, EffectiveMovementSpeedMod=1.2)
CAPPED = dict(BASE, FireResist=75, ColdResist=75, MissingFireResist=0, MissingColdResist=0)
EXAMPLE = (ROOT / "data/example.xml").read_text("utf8")
RING = "Rarity: RARE\nSun Moon\nIron Ring\nItem Level: 14\nImplicits: 0\n+15% to Fire Resistance"


def item(slot, cost, key, stats=None):
    return dict(slot=slot, item=RING, cost=cost, key=key, price=D(str(cost)), preview=stats or BASE)


def snapshot(stats, **fields):
    row = dict(skill="Cyclone", skillId="CyclonePlayer", mainGroup=1, level=57, weaponSet=1, gear={},
               className="Duelist", requiredLevel=54, disabled=False, stableWarnings=True, warnings=[],
               items=dict.fromkeys(SLOTS, "Old"), weaponTypes={"Weapon 1": "One Hand Sword"},
               crosscheck=dict(failed=[], skipped=[]), stats=stats)
    return {**row, **fields}


def warned_build(count=11):
    """The exported weapon attack and a disabled copy don't consume skill slots."""
    request = gear_example()
    root = ET.fromstring(request["build"])
    skills = root.find("./Skills/SkillSet")
    active = skills.find("Skill")
    # The alternate set needs a sword or PoB moves Charged Slash back
    # to the first set while reconciling its weapon requirements.
    ET.SubElement(root.find("Items"), "Item", id="8").text = (
        "Rarity: NORMAL\nBastard Sword\nItem Level: 14\nImplicits: 0")
    ET.SubElement(root.find("Items/ItemSet"), "Slot", name="Weapon 1 Swap", itemId="8")
    for n in range(1, count+1):
        group = ET.SubElement(skills, "Skill", enabled="true" if n < count else "false",
                              includeInFullDPS="false", set1="false", set2="true", mainActiveSkill="1")
        ET.SubElement(group, "Gem", active.find("Gem").attrib)
    group = ET.SubElement(skills, "Skill", enabled="true", set1="true", set2="false",
                          mainActiveSkill="1", slot="Weapon 1", source="Default Attack")
    ET.SubElement(group, "Gem", enabled="true", nameSpec="Sword Slash", level="15", quality="0",
                  skillId="Melee2HSwordPlayer", gemId="Metadata/Items/Gem/SkillGemPlayerDefault2HSword",
                  variantId="PlayerDefault2HSword")
    root.find("./Items/Item[@id='1']").text = (
        "Rarity: RARE\nSun Edge\nRegalia Longsword\nItem Level: 65\nImplicits: 1\n"
        "Purifies on Killing Blow\nAdds 19 to 37 Physical Damage\n78% increased Physical Damage")
    root.find("./Items/Item[@id='3']").text = (
        "Rarity: RARE\nSun Amulet\nAmber Amulet\nItem Level: 65\nImplicits: 1\n"
        "+12 to Strength\n+50 to Strength\n+42 to Dexterity")
    request["build"] = ET.tostring(root, encoding="unicode")
    return request


class JointSelection(unittest.TestCase):
    def test_only_a_known_original_sword_implicit_can_be_discounted_for_gear(self):
        mod = dict(slot="Weapon 1", line="Purifies on Killing Blow", partial=True, purifyImplicit=True)
        old = snapshot(BASE, unsupported=[mod])
        clear = dict(old, unsupported=[])
        self.assertFalse(stable_warnings(old, old))
        self.assertTrue(stable_warnings(old, old, replaced={"Boots"}))
        self.assertTrue(stable_warnings(clear, old, replaced={"Weapon 1"}))
        self.assertFalse(stable_warnings(clear, old, replaced={"Helmet"}))
        self.assertFalse(stable_warnings(old, clear, replaced={"Weapon 1"}))
        self.assertFalse(stable_warnings(old, old, replaced={"Weapon 1"}))
        for change in (dict(purifyImplicit=False), dict(slot="Ring 1"), dict(line="Purifies on Killing Blow +1")):
            row = dict(old, unsupported=[{**mod, **change}])
            self.assertFalse(stable_warnings(row, row, replaced=set()))
        self.assertFalse(stable_warnings(dict(old, warnings=["Unknown"]), old, replaced={"Boots"}))

    def test_validate_first_and_reject_spoofed_engine_or_market_data(self):
        entry = dict(item=RING, slot="auto", cost=4)
        req = dict(build=EXAMPLE, budget=10, source="manual", items=[entry])
        with patch.object(shopping, "upgrade_session") as spawn, patch.object(pob_trader, "request") as network:
            for override in (dict(source="auto"), dict(source="live"), dict(source="links"), dict(price=3), dict(stats=BASE),
                             dict(currency="bad"), dict(league="../Standard"), dict(locked="Helmet"),
                             dict(locked=[["Ring 1"]]), dict(locked=["unknown"]), dict(maxChanges=True),
                             dict(maxChanges=0), dict(maxChanges=30), dict(goal="error"), dict(budget=0),
                             dict(budget=True), dict(budget=1e-11), dict(budget=float("nan")), dict(items=[]),
                             dict(items=[entry]*41), dict(items=[dict(entry, cost=-2)]),
                             dict(items=[dict(entry, listing="free")]), dict(items=[dict(entry, item=RING*0)]),
                             dict(items=[dict(entry, slot="bad")])):
                with self.subTest(override=override), self.assertRaises(ValueError) as err:
                    shopping.gear_plan(None, {**req, **override})
                self.assertNotRegex(english(str(err.exception)), CYRILLIC)
            spawn.assert_not_called()
            network.assert_not_called()

    def test_auto_placement_respects_locks_and_one_copy_cannot_fill_two_slots(self):
        raw = dict(item=RING, slot="auto", cost=.1)
        manual = offers.manual([raw, dict(raw, slot="Ring", item=RING.replace("\n", "\r\n")+"\nNote: ~price 1 ex")],
                               "exalted")
        available = ("Gloves", "Ring 1", "Ring 2")
        rows = list(offers.placements(manual, available))
        self.assertEqual(len(rows), 5)
        self.assertEqual(len({r["key"] for r in rows}), 1)
        plans, _ = shortlist([item(r["slot"], r["cost"], r["key"]) for r in rows], D(1), Priority(BASE, "auto"), 3)
        self.assertTrue(plans)
        self.assertTrue(all(len(p["ids"]) == 1 for p in plans))
        self.assertEqual([r["slot"] for r in offers.placements(manual[1:], ("Ring 2",))], ["Ring 2"])

    def test_budget_is_decimal_and_limit_is_on_the_whole_transaction(self):
        goods = [item("Helmet", .1, "h"), item("Boots", .2, "b"), item("Boots", .1, "c")]
        def ids(money, count):
            plans, _ = shortlist(goods, D(money), Priority(BASE, "auto"), count)
            return {tuple(p["ids"]): p["cost"] for p in plans}
        self.assertEqual(ids(".3", 3)[1, 2], D(".3"))
        self.assertNotIn((1, 2), ids(".2999999999", 2))
        self.assertNotIn((2, 3), ids("10", 2))
        self.assertNotIn((1, 2), ids("10", 1))
        self.assertEqual(offers.limits(D(10), "exalted", 3), [4, 3, 3])
        self.assertEqual(offers.limits(D(".07"), "divine", 3), [.03, .02, .02])

    def test_affordability_note_never_pairs_a_copy_with_itself_or_a_second_item_in_the_same_slot(self):
        rows = [item("Ring 1", 1, "shared"), item("Ring 2", 1, "shared"), item("Ring 1", 9, "b"),
                item("Ring 2", 9, "c"), item("Boots", 11, "d")]
        self.assertIsNone(shopping._pair_floor(rows[:2], D(1)))
        self.assertIsNone(shopping._pair_floor(rows[::2][:2], D(1)))
        self.assertEqual(shopping._pair_floor(rows, D(9)), {"minimum": 10, "missing": 1})
        self.assertIsNone(shopping._pair_floor(rows, D(10)))

    def test_coverage_counts_excess_once_and_uses_actual_maximum(self):
        first = dict(BASE, FireResist=75, FireResistOverCap=15, MissingFireResist=0, ColdResist=55,
                     MissingColdResist=20)
        second = dict(BASE, ColdResist=75, ColdResistOverCap=15, MissingColdResist=0, FireResist=55,
                      MissingFireResist=20)
        priority = Priority(BASE, "resists")
        goods = [item("Ring 1", 4, "a", first), item("Ring 2", 6, "b", second),
                 item("Weapon 1", 7, "c", dict(BASE, TotalDPS=500))]
        plans, _ = shortlist(goods, D(10), priority, 3, limit=1)
        self.assertEqual(plans, [{"ids": [1, 2], "cost": D(10)}])
        self.assertEqual(gaps(dict(CAPPED, MissingFireResist=5)), (5, 0, 0))
        v = priority.vector(dict(BASE, LightningResistOverCap=3))
        self.assertEqual(priority.estimate(v, D(0), 1)[0], -7)
        self.assertEqual(priority.estimate(tuple(x*2 for x in v), D(0), 2)[0], -14)

    def test_auto_funds_meaningful_other_upgrades_while_cap_mode_saves_money(self):
        auto = Priority(BASE, "auto", budget=D(10))
        cap = Priority(BASE, "resists", budget=D(10))
        cheap, strong = (CAPPED, D(3), 1), (dict(CAPPED, TotalDPS=150), D(9), 2)
        self.assertGreater(auto.exact(*strong), auto.exact(*cheap))
        self.assertGreater(cap.exact(*cheap), cap.exact(*strong))
        self.assertGreater(auto.exact(dict(BASE, TotalDPS=180), D(6), 1), auto.exact(*cheap))
        self.assertGreater(auto.exact(dict(CAPPED, TotalDPS=125, TotalEHP=2500), D(9), 2), auto.exact(*strong))
        self.assertLess(auto.exact(dict(CAPPED, TotalDPS=101), D(10), 2), auto.exact(*cheap))
        self.assertFalse(Priority(CAPPED, "auto").worth_buying(CAPPED, D(0), 1))
        self.assertFalse(Priority(CAPPED, "damage").worth_buying(dict(CAPPED, TotalDPS=104), D(1), 1))
        self.assertTrue(Priority(BASE, "defence").worth_buying(dict(BASE, TotalEHP=2240), D(4), 1))
        self.assertTrue(Priority(BASE, "attributes", {"dex": 58}).worth_buying(dict(BASE, Dex=58), D(1), 1))

    def test_auto_saves_for_large_upgrades_but_can_finish_the_last_point_of_resistance(self):
        auto = Priority(BASE, "auto", budget=D(10))
        token = dict(BASE, FireResist=71, MissingFireResist=4)
        self.assertFalse(auto.worth_buying(token, D(10), 1))
        self.assertGreater(auto.exact(dict(BASE, TotalDPS=150), D(10), 1), auto.exact(token, D(10), 1))
        final = Priority(dict(CAPPED, FireResist=74, MissingFireResist=1), "auto", budget=D(10))
        self.assertTrue(final.worth_buying(CAPPED, D(10), 1))

    def test_on_hit_mana_is_already_included_in_pob_gain_rate(self):
        stats = dict(CAPPED, ManaCostPerSecond=40, ManaRegen=8, ManaLeechGainRate=23, ManaOnHitRate=15)
        self.assertEqual(mana_shortfall(stats), 9)
        self.assertEqual(mana_shortfall(dict(ManaCostPerSecond=30, ManaRegen=5, ManaOnHitRate=12)), 13)
        priority = Priority(stats, "auto", budget=D(10))
        sustained = priority.exact(dict(stats, TotalDPS=125, ManaRegen=17), D(3), 1)
        expensive = priority.exact(dict(stats, TotalDPS=125, ManaCostPerSecond=75), D(3), 1)
        self.assertGreater(sustained, expensive)

    def test_huge_space_stays_bounded_and_each_slot_is_considered(self):
        goods = [item(s, n+1, (s, n), dict(CAPPED, TotalDPS=101+n, Life=800+n))
                 for s in SLOTS for n in range(10)]
        plans, meta = shortlist(goods, D(12), Priority(BASE, "auto"), len(SLOTS))
        self.assertGreater(meta["space"], 10**9)
        self.assertTrue(meta["narrowed"])
        self.assertLess(meta["examined"], 50000)
        self.assertLessEqual(len(plans), MAX_TRIALS)
        self.assertEqual({goods[i-1]["slot"] for p in plans for i in p["ids"]}, set(SLOTS))
        for plan in plans:
            self.assertLessEqual(plan["cost"], D(12))
            self.assertEqual(len({goods[i-1]["slot"] for i in plan["ids"]}), len(plan["ids"]))

    def test_every_intermediate_step_must_be_safe(self):
        trial = shopping.Trials(b"", [], snapshot(BASE), Priority(BASE, "auto"), None, {}, lambda *args: None)
        trial.valid = {(1, 2, 3), (2, 3), (3,)}
        trial.rows = {k: snapshot(BASE) for k in trial.valid}
        self.assertEqual(trial.order((1, 2, 3)), (3, 2, 1))
        trial.rows[(2, 3)] = snapshot(dict(BASE, TotalDPS=150))
        self.assertIsNone(trial.order((1, 2, 3)))
        trial.rows[(1, 2, 3)] = snapshot(dict(BASE, TotalDPS=160))
        self.assertEqual(trial.order((1, 2, 3)), (3, 2, 1))
        trial.valid.remove((3,))
        self.assertIsNone(trial.order((1, 2, 3)))

    def test_never_trade_a_cap_requirement_or_other_equipment_for_damage(self):
        original = snapshot(BASE, charmLimit=2)
        original["items"].update({"Charm 1": "A", "Charm 2": "B"})
        def safe(stats=CAPPED, **changes):
            return shopping._safe({**original, "stats": stats, **changes}, original,
                                  ["Boots", "Ring 1"], {"dex": 54}, "TotalDPS")
        self.assertTrue(safe(CAPPED))
        for change in (dict(ManaCost=26), dict(Str=49), dict(Dex=49, ReqDex=49), dict(SpiritUnreserved=-1),
                       dict(FireResist=73), dict(ColdResist=69), dict(LightningResist=74), dict(ChaosResist=-1),
                       dict(TotalDPS=99.99), dict(TotalEHP=1999), dict(HitChance=98), dict(Str=59),
                       dict(EffectiveMovementSpeedMod=1.199), dict(Life=799), dict(EnergyShield=20, Life=0)):
            with self.subTest(change=change):
                self.assertFalse(safe({**CAPPED, **change}))
        for change in (dict(weaponTypes={}), dict(charmLimit=1), dict(items={"Boots": "A"}),
                       dict(requiredLevel=58), dict(disabled=True), dict(warnings=["new"]),
                       dict(stableWarnings=False), dict(mainGroup=2), dict(weaponSet=2),
                       dict(skill="Slam"), dict(skillId="unknown"), dict(crosscheck={"failed": ["Life"], "skipped": []})):
            self.assertFalse(safe(**change))
        # An actually empty off-hand may receive a legal shield.
        self.assertTrue(safe(weaponTypes={"Weapon 1": "One Hand Sword", "Weapon 2": "Shield"}))

    def test_strict_guards_cover_each_measured_stat_even_with_caps_and_more_damage(self):
        baseline = dict(BASE, EnergyShield=40, Mana=449, Armour=1051, Evasion=250, LifeRegen=4.4,
                        LifeUnreserved=800, PhysicalMaximumHitTaken=1886, ColdMaximumHitTaken=2285,
                        FireMaximumHitTaken=2561, LightningMaximumHitTaken=5186, ChaosMaximumHitTaken=2295,
                        BlockChance=25, EvadeChance=3, ManaRegen=18, ManaLeechGainRate=1.33,
                        LifeLeechGainRate=7, ManaCostPerSecond=52, Speed=4.37, CritChance=7.89,
                        CritMultiplier=2.44, CombinedDPS=120, FullDPS=150, AverageHit=25, Spirit=100)
        improved = dict(baseline, **CAPPED, TotalDot=12)
        improved.update(TotalDPS=200, TotalEHP=4000)
        self.assertEqual(losses(baseline, improved), [])
        for key in ("Str", "Dex", "Int", "LightningResistOverCap", "Spirit", "SpiritUnreserved",
                    "Armour", "Evasion", "EnergyShield", "Life", "LifeUnreserved", "BlockChance",
                    "EvadeChance", "LifeRegen", "Mana", "ManaUnreserved", "ManaRegen", "ManaLeechGainRate",
                    "LifeLeechGainRate", "EffectiveMovementSpeedMod", "HitChance", "CritChance", "Speed",
                    "CritMultiplier", "CombinedDPS", "FullDPS", "AverageHit", "PhysicalMaximumHitTaken",
                    "FireMaximumHitTaken", "ColdMaximumHitTaken", "LightningMaximumHitTaken", "ChaosMaximumHitTaken"):
            for value in (baseline[key]-.01, None):
                stats = dict(improved)
                if value is None:
                    stats.pop(key)
                else:
                    stats[key] = value
                with self.subTest(key=key, value=value):
                    self.assertTrue(losses(baseline, stats))
                    self.assertFalse(shopping._safe(snapshot(stats), snapshot(baseline), ["Boots"], {}, "TotalDPS"))
        for goal in GOALS:
            p = Priority(baseline, goal)
            self.assertFalse(p.worth_buying(dict(improved, EnergyShield=39), D(1), 1))
        self.assertFalse(shopping._safe(snapshot(improved, charmLimit=1), snapshot(baseline, charmLimit=2),
                                        ["Belt"], {}, "TotalDPS"))
        self.assertIn("ManaBalance", losses(baseline, dict(improved, ManaCostPerSecond=53)))
        self.assertIn("ManaAfterUse", losses(baseline, dict(improved, ManaCost=11)))
        self.assertFalse(losses(baseline, dict(improved, ManaCostPerSecond=53, ManaRegen=19)))
        self.assertIn("ChaosResistCap", losses(baseline, dict(improved, MissingChaosResist=74)))
        self.assertEqual(protected_values(baseline)["LightningResistTotal"], 85)

    def test_complements_survive_the_preview_but_only_full_pob_outputs_can_win(self):
        base = dict(BASE, Armour=100, EnergyShield=40)
        p = Priority(base, "auto", budget=D(10))
        goods = [item("Ring 1", 4, "a", dict(base, Armour=80, EnergyShield=60, TotalDPS=140)),
                 item("Ring 2", 6, "b", dict(base, Armour=125, EnergyShield=20, TotalEHP=2600)),
                 item("Helmet", 9, "c", dict(base, Armour=99, TotalDPS=500)),
                 item("Gloves", 9, "d", dict(base, TotalDPS=120))]
        self.assertEqual(shortlist(goods, D(10), p, 2, limit=1)[0][0]["ids"], [1, 2])
        report = {"source": "live"}
        trial = shopping.Trials(b"", goods, snapshot(base), p, {}, report, lambda *args: None)
        # A non-linear interaction that the previews could not predict.
        pair = dict(base, TotalDPS=141, TotalEHP=2600, Armour=105, EnergyShield=39)
        rows = [[snapshot(s)] for s in (base, pair, goods[2]["preview"], goods[3]["preview"])]
        with patch.object(shopping.opt, "_run", return_value=rows):
            trial.run([(1, 2), (3,), (4,)])
        self.assertEqual(trial.best(set()), (4,))
        self.assertEqual(report["rejectedLosses"], {"EnergyShield": 1, "Armour": 1})
        self.assertEqual(report["safe"], 1)


class AdditionalGear(unittest.TestCase):
    def test_only_the_active_copy_is_changed_and_socket_losses_are_visible(self):
        root = ET.fromstring(_prepare(EXAMPLE))
        items = root.find("Items")
        for key in ("Flask 1", "Charm 1"):
            ET.SubElement(items.find("ItemSet"), "Slot", name=key, itemId="1", active="true")
        other = ET.SubElement(items, "ItemSet", id="2")
        ET.SubElement(other, "Slot", name="Charm 2", itemId="3", active="true")
        sockets = ET.SubElement(root.find("Tree/Spec"), "Sockets")
        ET.SubElement(sockets, "Socket", itemId="2", nodeId="11753")
        xml, disabled = gear_slots.without_temporary_effects(ET.tostring(root))
        self.assertEqual(disabled, ["Flask 1", "Charm 1"])
        self.assertEqual([s.get("active") for s in ET.fromstring(xml).findall("Items/ItemSet/Slot")
                          if s.get("active")], ["false", "false", "true"])
        selected = {s.get("name"): int(s.get("itemId")) for s in items.find("ItemSet").findall("Slot")}
        selected["Jewel 11753"] = 2
        info = dict(selected=selected, weaponSet=1, shopping=True, sockets=["Jewel 11753"],
                    allocated=list(map(int, root.find("Tree/Spec").get("nodes").split(","))))
        _verify_import(xml, info)
        for key in ("Flask 1", "Charm 1", "Jewel 11753"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                _verify_import(xml, {**info, "selected": {**selected, key: 0}})

    def test_empty_belt_requires_a_joint_purchase_and_never_uses_duplicate_charms(self):
        before = snapshot(BASE, charmLimit=0)
        goods = [dict(item("Belt", 3, "belt"), gear={"charmSlots": 2})]
        for n in range(1, 4):
            for kind in ("Thawing Charm", "Staunching Charm"):
                goods.append(dict(item(f"Charm {n}", 1, kind), base=kind, gear={"base": kind}))
        plans, _ = shortlist(goods, D(10), Priority(BASE, "utility", equipment=before), 7)
        self.assertTrue(any(len(p["ids"]) == 3 for p in plans))
        for plan in plans:
            choices = [goods[i-1] for i in plan["ids"]]
            self.assertIn("Belt", [c["slot"] for c in choices])
            self.assertNotIn("Charm 3", [c["slot"] for c in choices])
            self.assertEqual(len(set(c["key"] for c in choices)), len(choices))
        before["items"]["Charm 1"] = "One"
        before["charmLimit"] = 1
        self.assertFalse(gear_slots.preserve_capacity(before, dict(before, charmLimit=0), ["Belt"]))
        self.assertEqual(gear_slots.supply_gain("Charm 1", {"base": "Ice", "duration": 3},
                                               {"base": "Fire", "duration": 6}, BASE), 0)

    def test_recovery_does_not_replace_an_instant_flask_or_lose_rate_or_total_capacity(self):
        old = dict(recovery=150, capacity=60, charges=10, instant=70, duration=3)
        new = dict(old, recovery=200)
        gain = gear_slots.supply_gain
        self.assertGreater(gain("Flask 1", old, new, BASE), 0)
        for patch_ in (dict(instant=0), dict(charges=20), dict(duration=6), dict(recovery=160)):
            self.assertEqual(gain("Flask 1", old, {**new, **patch_}, BASE), 0)
        self.assertEqual(gain("Flask 1", old, new, dict(BASE, Life=1)), 0)
        self.assertEqual(gain("Flask 2", old, new, dict(BASE, ManaUnreserved=0)), 0)


class MarketCoverage(unittest.TestCase):
    def setUp(self):
        self.rows = []
        for slot in SLOTS:
            kind = offers._CATEGORIES.get(slot, {"Weapon 1": "weapon.onesword", "Weapon 2": "armour.shield"}.get(slot))
            q = {"status": {"option": "securable"}, "stats": [{"type": "weight", "filters": [
                {"id": "explicit.stat_123", "value": {"weight": 4.5}}]}],
                "filters": {"type_filters": {"filters": {"category": {"option": kind}}}}}
            self.rows.append(dict(slot=slot, query=q, without=BASE, rarity="RARE"))
        self.filters = [("FireResist", "explicit.stat_1"), ("ColdResist", "explicit.stat_2")]
        self.report, self.requests = {}, []

    def merchant(self, exe, league, queries, verify=False):
        self.requests.append(queries)
        self.assertLessEqual(len(queries), 4)
        answer = []
        for q in queries:
            kind = q["filters"]["type_filters"]["filters"]["category"]["option"]
            price = q["filters"]["trade_filters"]["filters"]["price"]
            self.assertEqual(price["option"], "exalted")
            self.assertLessEqual(price["max"], 10)
            self.assertEqual(q["filters"]["req_filters"]["filters"]["lvl"]["max"], 57)
            if kind.startswith("accessory."):
                self.assertEqual(q["filters"]["req_filters"]["filters"], {"lvl": {"max": 57}})
            else:
                for name in ("Str", "Dex", "Int"):
                    self.assertEqual(q["filters"]["req_filters"]["filters"][name.lower()]["max"], BASE[name])
            self.assertNotIn("build", str(q))
            entries = []
            if kind == "accessory.ring":
                for n, (cost, unit) in enumerate([(4, "exalted"), (6, "exalted"), (12, "exalted"), (1, "divine")]):
                    entries.append(dict(id=f"ring{n}", seller="Vendor", text=RING, amount=cost,
                                        currency=unit, weight=833.125))
            answer.append(dict(time=100, items=entries))
        return answer

    def fetch(self, locked=(), mock=None):
        with patch.object(pob_trader, "request", side_effect=mock or self.merchant), \
                patch.object(offers, "_filters", return_value=self.filters):
            return offers.fetch(None, 1, None, self.rows, Priority(BASE, "auto"), self.report,
                                "Standard", 57, 10, "exalted", locked, lambda *args: None)

    def test_all_ten_slots_batched_with_no_double_spending_or_foreign_currency(self):
        items, exact = self.fetch()
        self.assertEqual([len(req) for req in self.requests], [4, 4, 2])
        self.assertEqual(set(self.report["searched"]), set(SLOTS))
        self.assertFalse(self.report["partial"])
        self.assertEqual(self.report["listings"], 2)
        self.assertEqual(len(items), 4)
        self.assertEqual(set(exact), {"ring0", "ring1"})
        self.assertTrue(all(i["tradeSum"] == 833.125 for i in items))
        first, second = self.requests[0][:2]
        self.assertEqual(second["filters"]["trade_filters"]["filters"]["price"]["max"], 5)
        self.assertNotEqual(first["stats"][0]["filters"], second["stats"][0]["filters"])
        self.assertNotIn("trade_filters", self.rows[0]["query"]["filters"])

    def test_auto_weights_spare_attributes_and_overcap_without_blocking_combinations(self):
        row = dict(self.rows[2], without=dict(BASE, Life=712, Str=55, LightningResistOverCap=1))
        keep = [("Str", "explicit.stat_123"), ("Life", "explicit.stat_124"),
                ("LightningResist", "explicit.stat_125")]
        query = offers.weighted(row, Priority(BASE, "auto"), keep, 57, 10, "exalted")
        self.assertEqual(len(query["stats"]), 1)
        ids = {f["id"] for f in query["stats"][0]["filters"] if f["value"]["weight"] > 0}
        self.assertTrue(all(fid in ids for k, fid in keep))

    def test_ring_search_looks_for_leech_and_accuracy_when_lost_on_removal(self):
        row = dict(self.rows[2], slot="Ring 2", without=dict(BASE, HitChance=94, ManaLeechGainRate=0))
        priority = Priority(dict(BASE, ManaLeechGainRate=1.3), "auto")
        ids = [("ManaLeech", "explicit.stat_707457662"), ("Accuracy", "explicit.stat_803737631")]
        query = offers.weighted(row, priority, ids, 68, 10, "exalted")
        values = {f["id"]: f["value"]["weight"] for f in query["stats"][0]["filters"]}
        self.assertTrue(all(values[fid] > 0 for key, fid in ids))
        self.assertEqual(len(query["stats"]), 1)

    def test_locked_ring_and_helm_are_excluded_even_from_shared_offers(self):
        items, _ = self.fetch({"Helmet", "Ring 1"})
        self.assertEqual(set(self.report["searched"]), set(SLOTS)-{"Helmet", "Ring 1"})
        self.assertEqual({i["slot"] for i in items}, {"Ring 2"})

    def test_identical_weapon_types_share_offers_but_never_the_same_physical_copy(self):
        weapon1, weapon2 = self.rows[:2]
        weapon1["category"] = "One Hand Sword"
        weapon2.update(category=weapon1["category"], query=weapon1["query"])
        def swords(exe, league, queries):
            self.requests.append(queries)
            return [dict(time=100, items=[
                dict(id="sword"+str(n), seller="Tester", currency="exalted", amount=price,
                     text=RING.replace("Iron Ring", "Shortsword"), weight=50)
                for n, price in enumerate((7, 3)) if price <= q["filters"]["trade_filters"]["filters"]["price"]["max"]])
                for q in queries]
        goods, exact = self.fetch(set(SLOTS[2:]), mock=swords)
        self.assertEqual(len(exact), 2)
        self.assertEqual({(r["slot"], r["key"]) for r in goods},
                         {(s, key) for s in SLOTS[:2] for key in exact})
        self.assertEqual(len(goods), 4)
        self.assertEqual([q["filters"]["trade_filters"]["filters"]["price"]["max"]
                          for q in self.requests[0]], [10, 5])
        options = [item(r["slot"], r["cost"], r["key"]) for r in goods]
        plans, _ = shortlist(options, D(10), Priority(BASE, "auto"), 2)
        pairs = [p for p in plans if len(p["ids"]) == 2]
        self.assertEqual(len(pairs), 2)
        self.assertTrue(all(p["cost"] == 10 for p in pairs))
        goods, _ = self.fetch(set(SLOTS[1:]), mock=swords)
        self.assertEqual({r["slot"] for r in goods}, {"Weapon 1"})

    def test_partial_round_records_only_searched_categories(self):
        def limit(*args):
            if self.requests:
                raise pob_trader.TraderUnavailable("timeout")
            return self.merchant(*args)
        items, _ = self.fetch(mock=limit)
        self.assertTrue(items)
        self.assertTrue(self.report["partial"])
        self.assertEqual(len(self.report["searched"]), 4)

    def test_incomplete_or_ambiguous_verification_cannot_sell_a_set(self):
        items = [dict(listing=str(n)) for n in range(6)]
        answers = [dict(time=100, search="a", ids=["0"]), dict(time=101, search="b", ids=["1"], total=2),
                   dict(time=101, search="c", ids=["2", "x"]), dict(time=101, search="d", ids=[]),
                   dict(time=102, search="e", ids=["wrong"]), dict(time=103, search="f", ids=["5"])]
        with patch.object(pob_trader, "request", side_effect=[answers[:4], answers[4:]]) as trader:
            verified = offers.verify(None, "Standard", items, {str(n): {} for n in range(6)})
        self.assertEqual(set(verified), {"0", "5"})
        self.assertEqual(trader.call_count, 2)
        self.assertTrue(all(call.kwargs["verify"] for call in trader.call_args_list))

    def test_unavailable_trader_never_expires_items_or_retries_another_set(self):
        goods = [dict(item("Boots", 2, "one"), listing="one"), dict(item("Helmet", 3, "two"), listing="two")]
        for error, state in [(pob_trader.TraderUnavailable("paused"), "paused"),
                             (pob_trader.TraderUnavailable("timeout"), "timeout"),
                             (pob_trader.TraderUnavailable("login"), "login"),
                             (pob_trader.TraderUnavailable("partial"), "partial"),
                             (OSError("private"), "failed")]:
            report = {"source": "live", "verified": False}
            trial = shopping.Trials(b"", goods, snapshot(BASE), Priority(BASE, "auto"), {}, report, lambda *a: None)
            trial.rows = {(): snapshot(BASE), (1,): snapshot(CAPPED), (2,): snapshot(CAPPED)}
            trial.valid = {(1,), (2,)}
            trial.ranked = {(1,): (2,), (2,): (1,)}
            with patch.object(pob_trader, "request", side_effect=error) as request, \
                    patch.object(shopping.opt, "_confirm", return_value={"verified": True, "code": "proof"}):
                trial.finish(None, 0, None, {"one": {}, "two": {}}, "Standard", D(10), "exalted")
            self.assertEqual(request.call_count, 1)
            self.assertEqual(report["traderState"], state)
            self.assertEqual(report["status"], "trader")
            self.assertTrue(report["verificationInterrupted"])
            self.assertFalse(report["verified"])
            self.assertIsNone(report["plan"])
            self.assertNotIn("private", str(report))
            self.assertNotIn("unconfirmed", report)

    def test_a_stale_winner_must_be_replaced_by_an_independently_verified_set(self):
        goods = [dict(item("Boots", 2, "gone"), listing="gone"),
                 dict(item("Helmet", 3, "new"), listing="new")]
        report = {"source": "live", "verified": False}
        trial = shopping.Trials(b"", goods, snapshot(BASE), Priority(BASE, "auto"), {}, report, lambda *a: None)
        trial.rows = {(): snapshot(BASE), (1,): snapshot(CAPPED), (2,): snapshot(CAPPED)}
        trial.valid = {(1,), (2,)}
        trial.ranked = {(1,): (2,), (2,): (1,)}
        responses = [{}, {"new": {"verified": 123, "url": "https://example.invalid"}}]
        with patch.object(offers, "verify", side_effect=responses), \
                patch.object(shopping.opt, "_confirm", return_value={"verified": True, "code": "proof"}) as verify:
            trial.finish(None, 0, None, {}, "Standard", D(10), "exalted")
        self.assertTrue(report["verified"])
        self.assertEqual([call.args[3]["ids"] for call in verify.call_args_list], [[1], [2]])
        self.assertEqual(report["unconfirmed"], 1)
        self.assertEqual(report["plan"]["items"][0]["slot"], "Helmet")
        self.assertEqual(report["plan"]["remaining"], 7)
        self.assertNotIn("gone", str(report["plan"]))

    def test_sold_listing_reopens_pruned_pairs_without_changing_their_ids_or_budget(self):
        half = dict(BASE, ColdResist=75, MissingColdResist=0)
        goods = [item("Ring 1", 3, "gone", CAPPED), item("Weapon 2", 7, "shield", half),
                 item("Ring 2", 3, "gone", CAPPED), item("Ring 1", 4, "fire"),
                 item("Ring 2", 6, "cold"), item("Helmet", 0, "stash"), item("Gloves", 11, "dear")]
        report = {"source": "live", "narrowed": True}
        events, calls = [], []
        trial = shopping.Trials(b"", goods, snapshot(BASE), Priority(BASE, "auto", budget=D(10)), {}, report,
                                lambda stage, n: events.append(stage), max_changes=2)

        def simulate(xml, other, choices, plans, **kwargs):
            ids = [tuple(p["ids"]) for p in plans]
            calls.append(ids[1:])
            results = {(1,): CAPPED, (2,): half, (4, 5): CAPPED}
            return [[snapshot(results.get(k, BASE))] for k in ids]

        confirmed = {s: {"verified": 123} for s in ("fire", "cold")}
        with patch.object(shopping.opt, "_run", side_effect=simulate), \
                patch.object(shopping.opt, "_confirm", return_value={"verified": True, "code": "proof"}), \
                patch.object(offers, "verify", side_effect=[{}, confirmed]) as verify:
            trial.run([(1,), (2,)])
            trial.finish(None, 0, None, {}, "Standard", D(10), "exalted")
        self.assertIn("reselect", events)
        self.assertIn((4, 5), calls[1])
        self.assertNotIn((2,), calls[1])  # Already simulated.
        self.assertTrue(all(len(k) <= 2 and not {1, 3, 7}.intersection(k) for k in calls[1]))
        self.assertEqual([[r["key"] for r in c.args[2]] for c in verify.call_args_list], [["gone"], ["fire", "cold"]])
        self.assertTrue(report["verified"])
        self.assertEqual(report["plan"]["remaining"], 0)
        self.assertEqual(gaps(report["plan"]["after"]), (0, 0, 0))

    def test_second_disappearance_stops_without_a_partial_set_or_a_third_search(self):
        goods = [item("Boots", 2, "gone"), item("Helmet", 3, "alsoGone")]
        report = {"source": "live", "verified": False, "plan": None}
        trial = shopping.Trials(b"", goods, snapshot(BASE), Priority(BASE, "auto"), {}, report, lambda *a: None)
        trial.rows = {(): snapshot(BASE), (1,): snapshot(CAPPED), (2,): snapshot(CAPPED)}
        trial.valid = {(1,), (2,)}
        trial.ranked = {(1,): (2,), (2,): (1,)}
        with patch.object(offers, "verify", return_value={}) as verify, patch.object(shopping, "shortlist") as choose, \
                patch.object(shopping.opt, "_confirm", return_value={"verified": True, "code": "proof"}):
            trial.finish(None, 0, None, {}, "Standard", D(10), "exalted")
        choose.assert_not_called()
        self.assertEqual(verify.call_count, 2)
        self.assertEqual(report["status"], "unconfirmed")
        self.assertEqual(report["unconfirmed"], 2)
        self.assertFalse(report["verified"])
        self.assertIsNone(report["plan"])


@unittest.skipUnless(DB.is_file() and os.name == "nt" and engine._DLL.exists(), "needs local PoB and graph")
class LiveEngine(unittest.TestCase):
    def setUp(self):
        self.db = connect(readonly=True)
        self.addCleanup(self.db.close)

    def test_auto_never_substitutes_examples_for_missing_trader(self):
        req = dict(build=EXAMPLE, budget=10, source="auto")
        for state in ("off", "missing", "paused", "login", "restart", "unsupported"):
            with self.subTest(state=state), patch.object(pob_trader, "trader_action", return_value={"state": state}), \
                    patch.object(shopping, "_scan") as scan, patch.object(shopping, "targets") as examples:
                report = shopping.gear_plan(self.db, req)
                self.assertEqual((report["source"], report["status"], report["traderState"]), ("live", "trader", state))
                self.assertIsNone(report["plan"])
                self.assertFalse(report["verified"])
                self.assertNotIn("searches", report)
                scan.assert_not_called()
                examples.assert_not_called()

    def test_auto_empty_or_failed_search_never_produces_a_synthetic_purchase(self):
        req = dict(build=EXAMPLE, budget=10, source="auto")
        initial = snapshot(BASE, charmLimit=0, sockets=[], unsupported=[])
        with patch.object(pob_trader, "trader_action", return_value={"state": "ready"}), \
                patch.object(shopping, "_scan", return_value=(initial, {}, [], [])), \
                patch.object(shopping, "adaptive_plan", return_value={}), \
                patch.object(shopping, "targets") as examples, \
                patch.object(offers, "fetch", side_effect=[([], {}), pob_trader.TraderUnavailable("timeout")]):
            for expected in ("empty", "trader"):
                result = shopping.gear_plan(self.db, req)
                self.assertEqual((result["source"], result["status"]), ("live", expected))
                self.assertIsNone(result["plan"])
                self.assertNotIn("searches", result)
            examples.assert_not_called()

    def test_auto_returns_only_one_rechecked_joint_set_with_a_unique_link_per_piece(self):
        example = gear_example()
        req = dict(build=example["build"], source="auto", budget=10, league="Standard",
                   locked=[s for s in (*SLOTS, *gear_slots.SUPPLIES) if not s.startswith("Ring")])
        responses = []
        def trader(exe, league, queries, *, verify=False):
            self.assertEqual(league, "Standard")
            rows = []
            responses.append(verify)
            for q in queries:
                trade = q["filters"]["trade_filters"]["filters"]
                if verify:
                    key = trade["account"]["input"].split("-")[-1]
                    self.assertEqual(trade["price"]["min"], example["items"][int(key)]["cost"])
                    rows.append(dict(time=12346, ids=["id"+key], total=1, search="search"+key))
                else:
                    hits = [dict(id="id"+str(n), seller="Demo-"+str(n), amount=entry["cost"], currency="exalted",
                                 weight=10+n, text=entry["item"]) for n,entry in enumerate(example["items"])
                            if entry["cost"] <= trade["price"]["max"]]
                    rows.append(dict(time=12345, items=hits))
            return rows
        with patch.object(pob_trader, "trader_action", return_value={"state": "ready"}), \
                patch.object(pob_trader, "request", side_effect=trader), patch.object(shopping, "targets") as examples:
            result = shopping.gear_plan(self.db, req)
            examples.assert_not_called()
        self.assertEqual(responses, [False, True])
        self.assertTrue(result["verified"], result.get("status"))
        self.assertNotIn("searches", result)
        plan = result["plan"]
        self.assertTrue(plan["together"])
        self.assertEqual((plan["cost"], plan["remaining"]), (10, 0))
        self.assertEqual(sorted(i["name"] for i in plan["items"]), ["Frost Eye", "Storm Coil"])
        self.assertEqual({i["url"].split("/")[-1] for i in plan["items"]}, {"search0", "search1"})
        self.assertTrue(all(i["verified"] == 12346 and "sumUrl" not in i for i in plan["items"]))
        self.assertFalse(losses(result["before"]["stats"], plan["after"]))
        self.assertEqual(set(plan["comparison"]), set(protected_values(result["before"]["stats"])) | {"charmLimit"})
        self.assertTrue(all(b >= a-1e-8 for a, b in plan["comparison"].values()))
        self.assertEqual([plan["after"][e+"Resist"] for e in ("Fire","Cold","Lightning")], [75,75,75])

    def test_real_recount_after_weapon_grants_and_provisional_pair_reimport(self):
        request = warned_build()
        # The original sword lacks Strength. The two rings together can fix
        # that and cap both elements without spending a fourth PoB batch.
        request["build"] = request["build"].replace("+50 to Strength\n", "")
        request["items"][0]["item"] += "\n+45 to Strength"
        result = shopping.gear_plan(self.db, request)
        self.assertTrue(result["repair"])
        self.assertLess(result["before"]["stats"]["Str"], result["before"]["stats"]["ReqStr"])
        self.assertGreaterEqual(result["plan"]["after"]["Str"], result["plan"]["after"]["ReqStr"])
        self.assertTrue(result["verified"] and result["provisional"])
        self.assertEqual(len(result["warnings"]), 3)
        self.assertIn("Purifies on Killing Blow", " ".join(result["warnings"]))
        self.assertIn("You have 11 non-item", " ".join(result["warnings"]))
        groups = result["before"]["skillGroups"]
        self.assertEqual([g["index"] for g in groups], list(range(1, 12)))
        self.assertEqual([g["index"] for g in groups if g["main"]], [1])
        self.assertEqual(groups[-1]["sets"], [2])
        self.assertEqual(result["plan"]["cost"], 10)
        self.assertTrue(result["plan"]["together"])
        self.assertTrue(all(result["plan"]["after"][k+"Resist"] == 75 for k in ("Fire", "Cold", "Lightning")))
        self.assertNotIn("searches", result)

    def test_real_sword_does_not_create_a_tenth_group_or_need_trader_for_links(self):
        request = dict(build=warned_build(9)["build"], source="links", budget=25,
                       league="Standard", locked=["Ring 2", "Helmet"])
        with patch.object(pob_trader, "request") as network, patch.object(pob_trader, "trader_action") as action:
            result = shopping.gear_plan(self.db, request)
            network.assert_not_called()
            action.assert_not_called()
        self.assertEqual(result["status"], "links")
        self.assertFalse(result["verified"])
        self.assertIsNone(result["plan"])
        self.assertNotIn("skillGroups", result["before"])
        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn("Purifies on Killing Blow", result["warnings"][0])
        found = {s["slot"] for s in result["searches"]}
        self.assertIn("Ring 1", found)
        self.assertIn("Weapon 1", found)
        self.assertIn("Gloves", found)
        self.assertIn("Flask 1", found)
        self.assertTrue(found.isdisjoint({"Ring 2", "Ring 3", "Weapon 2", "Helmet", *gear_slots.CHARMS}))
        for s in result["searches"]:
            self.assertTrue(s["url"].startswith("https://www.pathofexile.com/trade2/search/poe2/Standard/"))
            query = json.loads(gzip.decompress(urlsafe_b64decode(s["url"].split("/")[-1])))
            filters = query["filters"]
            self.assertEqual(filters["trade_filters"]["filters"]["price"], {"max": 25, "option": "exalted"})
            self.assertEqual(filters["req_filters"]["filters"]["lvl"]["max"], 65)
            self.assertEqual(filters["req_filters"]["filters"], s["requirements"])
            level_only = s["slot"].startswith(("Ring ", "Amulet", "Belt", "Flask ", "Charm ", "Jewel "))
            self.assertEqual(set(s["requirements"]), {"lvl"} if level_only else {"lvl", "str", "dex", "int"})
            if s["slot"] == "Amulet":
                self.assertIn("pseudo.pseudo_total_strength",
                              {f["id"] for g in query["stats"] if g["type"] == "and" for f in g["filters"]})
            self.assertNotIn("Sun Edge", str(query))
            self.assertEqual(s["weighted"], query["stats"][0]["type"] == "weight")

    def test_unknown_explicit_blocks_live_recommendations_and_never_opens_filter_list(self):
        build = warned_build()["build"].replace("Implicits: 1\nPurifies", "Implicits: 0\nPurifies")
        with patch.object(shopping, "_preview") as preview, patch.object(offers, "fetch") as fetch, \
                patch.object(pob_trader, "trader_action", return_value={"state": "ready"}):
            report = shopping.gear_plan(self.db, dict(build=build, budget=10, source="auto"))
            preview.assert_not_called()
            fetch.assert_not_called()
        self.assertEqual(report["status"], "import")
        self.assertFalse(report["verified"])
        self.assertIsNone(report["plan"])
        self.assertIn("Purifies on Killing Blow", " ".join(report["warnings"]))
        self.assertNotIn("searches", report)
        filters = shopping.gear_plan(self.db, dict(build=build, budget=10, source="links"))
        self.assertIn("Ring 2", {s["slot"] for s in filters["searches"]})

    def test_real_joint_resistance_caps_reimport_and_budget_block(self):
        with patch.object(pob_trader, "request") as network:
            result = verify_gear_plan(self.db)
            self.assertEqual(result["coverage"]["Ring 1"], 2)
            self.assertEqual(result["coverage"]["Ring 2"], 2)
            self.assertEqual(result["safe"], 2)
            self.assertEqual(gaps(result["before"]["stats"]), (5, 5, 0))
            self.assertTrue(all(sum(gaps(i["without"])) > 0 for i in result["plan"]["items"]))
            self.assertTrue(_prepare(result["plan"]["code"]))
            too_little = shopping.gear_plan(self.db, {**gear_example(), "budget": 9})
            self.assertFalse(too_little["verified"])
            self.assertEqual(too_little["safe"], 0)
            self.assertIsNone(too_little["plan"])
            self.assertEqual(too_little["pairFloor"], {"minimum": 10, "missing": 1})
            network.assert_not_called()

    def test_joint_jewel_flasks_new_belt_and_charms_use_actual_pob_positions(self):
        sample = gear_example()
        root = ET.fromstring(sample["build"])
        spec = root.find("Tree/Spec")
        spec.set("nodes", spec.get("nodes")+",10247,28370,7628,41646,14091,23993,42981,11753")
        def jewel(name, mods):
            return dict(slot="auto", item=f"Rarity: RARE\n{name}\nRuby\nItem Level: 35\nImplicits: 0\n{mods}", cost=3)
        def supply(name, implicit="", mod=""):
            rows = ["Rarity: MAGIC", name, "Quality: 0", "Item Level: 57",
                    f"Implicits: {len(implicit.splitlines())}", implicit, mod]
            return dict(slot="auto", item="\n".join(filter(None, rows)), cost=1)
        sample["items"] = [jewel("Faint Eye", "12% increased Melee Damage\n10% increased Global Physical Damage"),
                           jewel("Dawn Eye", "12% increased Damage with Swords\n12% increased Attack Damage"),
                           supply("Grand Life Flask", mod="40% increased Amount Recovered"),
                           supply("Grand Mana Flask", mod="40% increased Amount Recovered"),
                           supply("Thawing Charm", "Used when you become Frozen"),
                           supply("Staunching Charm", "Used when you start Bleeding"),
                           supply("Plate Belt", "+160 to Armour\nHas 3 Charm Slots")]
        sample["build"] = ET.tostring(root, encoding="unicode")
        result = shopping.gear_plan(self.db, sample)
        self.assertTrue(result["verified"])
        self.assertEqual(result["charmLimit"], 0)
        plan = result["plan"]
        slots = [i["slot"] for i in plan["items"]]
        self.assertEqual(set(slots), {"Belt", "Flask 1", "Flask 2", "Charm 1", "Charm 2", "Jewel 11753"})
        self.assertEqual(result["coverage"]["Jewel 11753"], 2)
        self.assertEqual(plan["items"][slots.index("Jewel 11753")]["name"], "Dawn Eye")
        self.assertFalse(plan["together"])
        self.assertLess(slots.index("Belt"), slots.index("Charm 1"))
        self.assertGreater(plan["after"]["TotalDPS"], result["before"]["stats"]["TotalDPS"])
        self.assertEqual(plan["cost"], 8)
        self.assertEqual(plan["remaining"], 2)
        self.assertTrue(ET.fromstring(_prepare(plan["code"])).findall("Tree/Spec/Sockets/Socket[@nodeId='11753']"))

    def test_extra_queries_require_the_new_extension_and_a_free_or_replaceable_belt(self):
        before = snapshot(BASE, charmLimit=1)
        sid = shopping.latest(self.db, "1.0")["sid"]
        def queries(active, locked):
            return offers._auxiliary_searches(self.db, sid, before, active, 57, 10, "exalted", locked)
        self.assertEqual(queries(False, set()), {})
        self.assertEqual(set(queries(True, {"Belt"})), {"Flask 1", "Flask 2", "Charm 1"})
        extra = queries(True, set())
        self.assertEqual(set(extra), set(gear_slots.SUPPLIES))
        for row in extra.values():
            self.assertEqual("magic", row["filters"]["type_filters"]["filters"]["rarity"]["option"])
            weights = {f["id"]: f["value"]["weight"] for f in row["stats"][0]["filters"]}
            self.assertLess(weights["explicit.stat_388617051"], 0)
            self.assertTrue(any(w > 0 for w in weights.values()))

    def test_offline_filters_include_every_eligible_slot_and_share_the_ceiling(self):
        example = gear_example()
        # A legal empty off-hand must be considered, with a shield and no
        # changes to the chosen skill or to any other weapon set.
        build = example["build"].replace("Bastard Sword", "Shortsword")
        with patch.object(pob_trader, "trader_action", return_value={"state": "off"}), \
                patch.object(pob_trader, "request") as network:
            result = shopping.gear_plan(self.db, {"build": build, "budget": 10, "goal": "damage",
                                                  "source": "targets", "maxChanges": 3})
            network.assert_not_called()
        self.assertEqual(result["source"], "targets")
        self.assertEqual(set(result["coverage"]), set(SLOTS+gear_slots.SUPPLIES))
        self.assertTrue(all(result["coverage"].values()), result["coverage"])
        self.assertTrue(result["verified"])
        plan = result["plan"]
        self.assertIsNone(plan["cost"])
        self.assertIsNone(plan["remaining"])
        self.assertEqual(sum(i["limit"] for i in plan["items"]), 10)
        self.assertLessEqual(len(plan["items"]), 3)
        for i in plan["items"]:
            self.assertNotIn("cost", i)
            for url in (i["url"], i["sumUrl"]):
                query = json.loads(gzip.decompress(urlsafe_b64decode(url.split("/")[-1])))
                self.assertEqual(query["filters"]["req_filters"]["filters"], i["requirements"])
                level_only = i["slot"].startswith(("Ring ", "Amulet", "Belt", "Flask ", "Charm ", "Jewel "))
                self.assertEqual(set(i["requirements"]), {"lvl"} if level_only else {"lvl", "str", "dex", "int"})
                price = query["filters"]["trade_filters"]["filters"]["price"]
                self.assertEqual(price, {"option": "exalted", "max": i["limit"]})
                self.assertNotIn("Atlas Trial", str(query))
                self.assertNotIn("PathOfBuilding2", str(query))
                self.assertTrue(query["stats"][0]["filters"])
