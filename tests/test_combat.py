"""Verify combat assumptions against the bundled PoB2 engine, including a gear swap."""
from copy import deepcopy
import os
from pathlib import Path
import unittest
from xml.etree import ElementTree as ET

from poegraph.calculator import _prepare, calculate
from poegraph.optimizer import _run


ROOT = Path(__file__).resolve().parents[1]
DEMO = (ROOT / "data/example.xml").read_text(encoding="utf-8")
RING = "Rarity: Magic\nIron Ring\nItem Level: 7\nImplicits: 0\n"
# A smaller increase can round to the same hit damage on this level 17 fixture.
RAGE_RING = RING + "+10 to Maximum Rage"


def _fighter():
    root = ET.fromstring(DEMO)
    armour = root.find("Items/Item[@id='4']")
    armour.text += "\nGain 1 Rage on Melee Hit\n"
    skills = root.find("Skills/SkillSet")
    for name, key in (("Sniper's Mark", "SnipersMark"), ("Echoing Strikes", "EchoingStrikes")):
        group = ET.SubElement(skills, "Skill", enabled="true", set1="true", mainActiveSkill="1")
        ET.SubElement(group, "Gem", nameSpec=name, gemId="Metadata/Items/Gems/SkillGem" + key,
                      skillId=key + "Player", variantId=key, level="1", quality="0", enabled="true")

    # Keep a different, inactive profile ahead of the selected one.
    config = root.find("Config")
    config.set("activeConfigSet", "2")
    active = config.find("ConfigSet")
    active.set("id", "2")
    old = ET.Element("ConfigSet", id="1")
    ET.SubElement(old, "Input", name="multiplierRage", number="4")
    config.insert(0, old)
    ET.SubElement(active, "Input", name="multiplierRage", number="7")
    ET.SubElement(active, "Input", name="useFrenzyCharges", boolean="true")
    ET.SubElement(active, "Input", name="overrideFrenzyCharges", number="2")
    return root


@unittest.skipUnless(os.name == "nt" and (ROOT / ".cache/pob/runtime/lua51.dll").is_file(),
                     "requires the pinned PoB2 Windows runtime")
class CombatTests(unittest.TestCase):
    def test_only_compatible_supports_in_the_selected_set_supply_charges(self):
        root = _fighter()
        skills = root.find("Skills/SkillSet")
        # Ailith's Chimes needs a skill that expends Combo. Charged Slash
        # cannot use it, but it does accept Frenzied Riposte.
        skills.find("Skill/Gem[@skillId='SnipersMarkPlayer']/..").attrib.update(set1="false", set2="true")
        support = skills.findall("Skill/Gem")[1]
        support.attrib.update(nameSpec="Ailith's Chimes", skillId="SupportAilithLineagePlayer",
                              variantId="AilithLineageSupport", gemId="Metadata/Items/Gems/SupportGemAilithLineage")
        compatible = deepcopy(support)
        compatible.attrib.update(nameSpec="Frenzied Riposte", skillId="SupportFrenziedRipostePlayer",
                                 variantId="FrenziedRiposteSupport", gemId="Metadata/Items/Gem/SupportGemRetort")
        skills.find("Skill").append(compatible)
        state = calculate(ET.tostring(root, encoding="unicode"), combat={"mode": "auto"})["before"]["combat"]
        self.assertEqual((state["power"], state["frenzy"]), (0, 1))
        self.assertEqual(state["sources"]["power"], [])
        self.assertEqual(state["sources"]["frenzy"], ["Charged Slash + Frenzied Riposte"])

    def test_zero_and_unknown_sources_do_not_supply_buffs(self):
        xml = DEMO.replace("+18 to maximum Life", "\n".join((
            "Gain 0 Rage on Melee Hit", "0% chance to gain an Endurance Charge when you Block",
            "Gain a Frenzy Charge when Frogs Sing", "25% chance to gain a Power Charge on Critical Hit",
        )))
        state = calculate(xml, combat={"mode": "auto"})["before"]["combat"]
        self.assertEqual((state["rage"], state["endurance"], state["frenzy"], state["power"]), (0, 0, 0, 1))

    def test_rage_checks_equipped_weapon_and_loss_at_maximum(self):
        xml = DEMO.replace("+18 to maximum Life", "Gain 1 Rage on Hit with Axes")
        ring = RING + "Gain 1 Rage on Hit with Axes or Swords"
        result = calculate(xml, ring, "Ring 2", combat={"mode": "auto"})
        self.assertEqual(result["before"]["combat"]["rage"], 0)
        self.assertEqual(result["after"]["combat"]["rage"], 30)
        self.assertEqual(result["after"]["combat"]["sources"]["rage"], ["Ring 2"])
        xml = DEMO.replace("+18 to maximum Life", "Grants 1 Rage on Hit")
        reset = RING + "Lose all Rage on reaching Maximum Rage"
        result = calculate(xml, reset, "Ring 2", combat={"mode": "auto"})
        self.assertEqual(result["before"]["combat"]["rage"], 30)
        self.assertEqual(result["after"]["combat"]["rage"], 0)

    def test_auto_changes_only_active_profile_and_optimizer_reuses_it(self):
        xml = ET.tostring(_fighter(), encoding="unicode")
        original = calculate(xml)["before"]
        self.assertEqual((original["combat"]["rage"], original["combat"]["frenzy"]), (7, 2))
        result = calculate(xml, combat={"mode": "auto"})
        before = result["before"]
        state = before["combat"]
        self.assertGreater(state["rageMax"], 7)
        self.assertEqual(state["rage"], state["rageMax"])
        self.assertEqual((state["frenzy"], state["power"], state["endurance"]), (1, 0, 0))
        self.assertTrue(state["sources"]["rage"])
        self.assertTrue(state["sources"]["frenzy"])
        self.assertAlmostEqual(state["originalDPS"], original["stats"]["TotalDPS"])
        self.assertGreater(before["stats"]["TotalDPS"], original["stats"]["TotalDPS"])

        effective = _prepare(result["cleanBuild"])
        config = ET.fromstring(effective).find("Config")
        self.assertEqual(config.get("activeConfigSet"), "2")
        self.assertEqual(config.find("ConfigSet[@id='1']/Input[@name='multiplierRage']").get("number"), "4")
        choices = [
            {"slot": "Ring 2", "item": RING + "10% increased Damage per Frenzy Charge"},
            {"slot": "Body Armour", "item": "Rarity: Normal\nRusted Cuirass\nItem Level: 10\nImplicits: 0"},
            {"slot": "Ring 2", "item": RAGE_RING},
        ]
        plans = [{"ids": []}, {"ids": [1]}, {"ids": [2]}, {"ids": [3]}]
        base, with_ring, without_rage, higher_cap = _run(effective, b"", choices, plans)
        dps = before["stats"]["TotalDPS"]
        self.assertAlmostEqual(base[0]["stats"]["TotalDPS"], dps)
        self.assertEqual(base[0]["combat"]["frenzy"], 1)
        self.assertGreater(with_ring[0]["stats"]["TotalDPS"], dps)
        self.assertEqual(without_rage[0]["combat"]["rage"], 0)
        self.assertLess(without_rage[0]["stats"]["TotalDPS"], dps)
        self.assertEqual(higher_cap[0]["combat"]["rage"], state["rageMax"] + 10)
        self.assertGreater(higher_cap[0]["stats"]["TotalDPS"], dps)

    def test_inactive_item_set_disabled_mark_and_spender_do_not_supply_buffs(self):
        root = _fighter()
        items = root.find("Items")
        current = deepcopy(items.find("ItemSet"))
        current.set("id", "2")
        current.remove(current.find("Slot[@name='Body Armour']"))
        items.append(current)
        items.set("activeItemSet", "2")
        root.find("Skills/SkillSet/Skill/Gem[@skillId='SnipersMarkPlayer']").set("enabled", "false")
        state = calculate(ET.tostring(root, encoding="unicode"), combat={"mode": "auto"})["before"]["combat"]
        self.assertEqual((state["rage"], state["frenzy"]), (0, 0))
        self.assertFalse(state["sources"]["rage"])
        self.assertFalse(state["sources"]["frenzy"])

    def test_manual_counts_replace_saved_values(self):
        settings = dict(mode="manual", rage=10, frenzy=1, power=0, endurance=0, moving=False, momentum=False)
        result = calculate(ET.tostring(_fighter(), encoding="unicode"), RAGE_RING, "Ring 2", combat=settings)
        state = result["before"]["combat"]
        for key in ("rage", "frenzy", "power", "endurance", "moving", "momentum"):
            self.assertEqual(state[key], settings[key], key)
        self.assertEqual(result["after"]["combat"]["rageMax"], state["rageMax"] + 10)
        self.assertEqual(result["after"]["combat"]["rage"], 10)

    def test_auto_cyclone_with_momentum_assumes_two_metres_of_movement(self):
        root = ET.fromstring(DEMO)
        attack, support = root.findall("Skills/SkillSet/Skill/Gem")
        attack.attrib.update(nameSpec="Cyclone", skillId="CyclonePlayer", variantId="Cyclone",
                             gemId="Metadata/Items/Gems/SkillGemCyclone")
        support.attrib.update(nameSpec="Momentum", skillId="SupportMomentumPlayer", variantId="MomentumSupport",
                              gemId="Metadata/Items/Gems/SupportGemMomentum")
        xml = ET.tostring(root, encoding="unicode")
        auto = calculate(xml, combat={"mode": "auto"})["before"]
        self.assertEqual(auto["skill"], "Cyclone")
        for key in ("cyclone", "hasMomentum", "moving", "momentum"):
            self.assertTrue(auto["combat"][key], key)
        self.assertGreater(auto["stats"]["TotalDPS"], auto["combat"]["originalDPS"])
