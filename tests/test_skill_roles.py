"""Role-specific PoB encounters must share the same equipment and passive tree."""

from copy import deepcopy
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from poegraph.adaptive import adaptive_plan
from poegraph.calculator import _prepare
from poegraph.optimizer import _run, _same
from poegraph.skill_roles import scenarios
from poegraph.store import DB, connect, latest


ROOT = Path(__file__).resolve().parents[1]


def _attacks():
    root = ET.parse(ROOT / "data/example.xml").getroot()
    group = root.find("Skills/SkillSet")
    slash = group.find("Skill")
    for name in ("Lightning Attunement", "Elemental Armament I"):
        ET.SubElement(slash, "Gem", nameSpec=name, level="1", quality="0")
    cyclone = ET.SubElement(group, "Skill", enabled="true", set1="true", set2="false")
    ET.SubElement(cyclone, "Gem", nameSpec="Cyclone", skillId="CyclonePlayer", variantId="Cyclone",
                  gemId="Metadata/Items/Gem/SkillGemCyclone", level="7", quality="0")
    for name in ("Burgeon I", "Momentum", "Close Combat I"):
        ET.SubElement(cyclone, "Gem", nameSpec=name, level="1", quality="0")
    return root


class ScenarioTests(unittest.TestCase):
    def test_active_sets_and_pob_indices(self):
        root = _attacks()
        root.find("Build").set("mainSkillIndex", "1")
        for section in ("Skills", "Items", "Config"):
            container = root.find(section)
            current = container[0] if section != "Items" else container.find("ItemSet")
            copy = deepcopy(current)
            copy.set("id", "3")
            container.append(copy)
            container.set("active" + current.tag, "3")
        group = root.find("Skills/SkillSet[@id='3']")
        group.insert(0, ET.Element("Skill", removed="true"))
        group.insert(1, ET.Element("Skill", enabled="false"))
        group[2].attrib.pop("enabled")
        group[2].set("active", "true")
        group[3].set("set2", "true")
        root.find("Items/ItemSet[@id='3']").set("weaponSet", "2")
        cfg = root.find("Config/ConfigSet[@id='3']")
        ET.SubElement(cfg, "Placeholder", name="enemyIsBoss", string="Pinnacle")
        ET.SubElement(cfg, "Input", name="multiplierRage", number="7")
        rows = scenarios(ET.tostring(root), {"clear": 2, "boss": 3, "bossWeight": 75})
        self.assertEqual([(r["role"], r["group"], r["skill"], r["enemy"], r["weight"]) for r in rows],
                         [("clear", 2, "Charged Slash", "None", .25), ("boss", 3, "Cyclone", "Boss", .75)])
        for row in rows:
            data = ET.fromstring(row["xml"])
            self.assertNotIn("mainSkillIndex", data.find("Build").attrib)
            self.assertEqual(data.find("Build").get("mainSocketGroup"), str(row["group"]))
            self.assertEqual(ET.tostring(data.find("Tree")), ET.tostring(root.find("Tree")))
            self.assertEqual(ET.tostring(data.find("Items")), ET.tostring(root.find("Items")))
            self.assertEqual(ET.tostring(data.find("Config/ConfigSet")), ET.tostring(root.find("Config/ConfigSet")))
            cfg = data.find("Config/ConfigSet[@id='3']")
            self.assertEqual(cfg.find("Input[@name='multiplierRage']").get("number"), "7")
            self.assertEqual(cfg.find("Input[@name='enemyLevel']").get("number"), "17")
            self.assertEqual([x.get("string") for x in cfg if x.get("name") == "enemyIsBoss"], [row["enemy"]])

    def test_invalid_requests_and_unavailable_groups(self):
        xml = ET.tostring(_attacks())
        roles = {"clear": 1, "boss": 2}
        self.assertEqual([r["weight"] for r in scenarios(xml, roles)], [.5, .5])
        for bad in (None, [], {}, {"clear": 1}, dict(roles, boss=1), dict(roles, clear=True),
                    dict(roles, boss=2.0), dict(roles, boss=3), dict(roles, clear=0), dict(roles, extra=5),
                    dict(roles, bossWeight=100), dict(roles, bossWeight="25"), dict(roles, bossWeight=50.0)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                scenarios(xml, bad)
        for node, key, value in (("Skill", "enabled", "false"), ("Skill", "set1", "false"),
                                 ("Skill", "source", "Item:1"), ("Skill/Gem", "enabled", "false"),
                                 ("Skill/Gem", "nameSpec", ""), ("Skill/Gem", "skillId", "SupportRagePlayer")):
            root = _attacks()
            root.find("Skills/SkillSet/" + node).set(key, value)
            with self.subTest(node=node, key=key), self.assertRaises(ValueError):
                scenarios(ET.tostring(root), roles)

    @unittest.skipUnless(os.name == "nt" and (ROOT / ".cache/pob/runtime/lua51.dll").is_file(),
                         "requires the pinned PoB2 Windows runtime")
    def test_auto_applies_to_both_baselines_and_survives_reimport(self):
        root = _attacks()
        root.set("atlasCombat", "auto")
        profiles = scenarios(ET.tostring(root), {"clear": 1, "boss": 2})
        base, swap = _run(*(r["xml"] for r in profiles),
                          [{"slot": "Ring 2", "item": "Rarity: NORMAL\nIron Ring\nItem Level: 7\nImplicits: 0"}],
                          [{"ids": []}, {"ids": [1]}], export=True)
        for pair in (base, swap):
            for entry, role in zip(pair, profiles, strict=True):
                self.assertEqual(entry["skill"], role["skill"])
                self.assertEqual(entry["enemy"], role["enemy"])
                self.assertFalse(entry["crosscheck"]["failed"])
                for flag in ("moving", "momentum"):
                    self.assertEqual(entry["combat"][flag], role["role"] == "boss")
        reopened = _run(*(_prepare(r["xml"]) for r in swap), [], [{"ids": []}])[0]
        self.assertTrue(all(_same(a, b) for a, b in zip(swap, reopened, strict=True)))


@unittest.skipUnless(DB.is_file(), "requires the local PoE 2 1.0 graph")
class AutoRoleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = connect(readonly=True)
        cls.addClassCleanup(cls.db.close)
        cls.sid = latest(cls.db, "1.0")["sid"]

    def plan(self, root, index, **options):
        base = dict(className="Duelist", ascendancy="Knight", mainGroup=index, weaponSet=1,
                    weaponTypes={"Weapon 1": "Two Hand Sword"})
        return adaptive_plan(self.db, self.sid, ET.tostring(root), dict(base, **options))

    def test_selected_attack_and_group_order_do_not_change_goal(self):
        root = _attacks()
        group = root.find("Skills/SkillSet")
        for names in (("Bloodied Blade", "Rapid Attacks I", "Rage I"),
                      ("Herald of Ash", "Elemental Armament I", "Lightning Attunement")):
            skill = ET.Element("Skill", enabled="true")
            for name in names:
                ET.SubElement(skill, "Gem", nameSpec=name)
            group.insert(0, skill)
        group.insert(0, ET.Element("Skill", removed="true"))
        for primary, name in ((3, "Charged Slash"), (4, "Cyclone")):
            result = self.plan(root, primary)
            self.assertEqual(result["primary"], name)
            self.assertEqual(result["roles"], dict(clear=3, boss=4, bossWeight=50, goal="Cyclone"))
        self.assertNotIn("roles", self.plan(root, 2))
        group[3], group[4] = group[4], group[3]
        self.assertEqual(self.plan(root, 3)["roles"], dict(clear=4, boss=3, bossWeight=50, goal="Cyclone"))

    def test_missing_guide_disabled_links_or_ambiguous_pair_keep_single_skill(self):
        root = _attacks()
        with patch("poegraph.adaptive.passive_meta", return_value=None):
            result = self.plan(root, 1)
            self.assertNotIn("roles", result)
            self.assertEqual(result["primary"], "Charged Slash")
        self.assertNotIn("roles", self.plan(root, 1, weaponSet=2))
        self.assertNotIn("roles", self.plan(root, 1, disabled="disabled"))
        self.assertNotIn("roles", self.plan(root, 1, weaponTypes={"Weapon 1": "Bow"}))
        group = root.find("Skills/SkillSet")
        group.append(deepcopy(group[1]))
        self.assertNotIn("roles", self.plan(root, 1))
        group[2].set("enabled", "false")
        group[1][1].set("enabled", "false")
        group[1][2].set("enabled", "false")
        self.assertNotIn("roles", self.plan(root, 1))

    def test_projectile_pair_uses_coverage_and_class_guides(self):
        root = _attacks()
        for group, attack in zip(root.findall("Skills/SkillSet/Skill"), ("Lightning Arrow", "Ice Shot")):
            group[:] = [ET.Element("Gem", nameSpec=name) for name in
                        (attack, "Rapid Attacks I", "Elemental Armament I")]
        plan = self.plan(root, 1, className="Ranger", ascendancy="Deadeye", weaponTypes={"Weapon 1": "Bow"})
        self.assertEqual(plan["roles"], dict(clear=1, boss=2, bossWeight=50, goal="Ice Shot"))
