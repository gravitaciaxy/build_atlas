"""Verify the playable examples against the same graph and PoB as a real import."""
import json
import os
import unittest
from xml.etree import ElementTree as ET

from poegraph.adaptive import adaptive_plan
from poegraph.calculator import _prepare, calculate
from poegraph.leveling import passive_route
from poegraph.leveling_examples import examples
from poegraph.leveling_guides import active_links
from poegraph.store import DB, ROOT, connect, latest


class ClassImportTests(unittest.TestCase):
    def test_examples_are_distinct_active_skill_groups(self):
        builds = examples()
        skills = set()
        for hero, xml in builds.items():
            with self.subTest(hero=hero):
                prepared = _prepare(xml)
                root = ET.fromstring(prepared)
                self.assertEqual(root.find("Build").get("className"), hero)
                skill = root.find("Skills/SkillSet/Skill/Gem").get("nameSpec")
                self.assertEqual(active_links(prepared, 1), [[skill]])
                self.assertNotIn(skill, skills)
                skills.add(skill)
        self.assertEqual(len(builds), 10)

    @unittest.skipUnless(DB.is_file() and (ROOT / ".cache/pob/src/TreeData/1_0/tree.lua").is_file(),
                         "requires the local PoE 2 1.0 graph and bundled tree")
    def test_every_class_has_an_import_and_a_connected_route(self):
        db = connect(readonly=True)
        self.addCleanup(db.close)
        sid = latest(db, "1.0")["sid"]
        classes = {name: str(json.loads(raw)["integerId"]) for name, raw in db.execute(
            "SELECT name,props FROM nodes WHERE sid=? AND kind='class'", (sid,))}
        builds = examples()
        self.assertEqual(set(builds), set(classes))
        for hero, xml in builds.items():
            with self.subTest(hero=hero):
                root = ET.fromstring(xml)
                self.assertEqual(root.find("Tree/Spec").get("classInternalId"), classes[hero])
                gem = root.find("Skills/SkillSet/Skill/Gem")
                row = db.execute("SELECT name,props FROM nodes WHERE sid=? AND kind='gem' "
                                 "AND name COLLATE NOCASE=? AND json_extract(props,'$.gameId')=?",
                                 (sid, gem.get("nameSpec"), gem.get("gemId"))).fetchone()
                self.assertIsNotNone(row)
                self.assertEqual(row[0], gem.get("nameSpec"))
                props = json.loads(row[1])
                self.assertEqual(props["variantId"], gem.get("variantId"))
                self.assertEqual(props["grantedEffectId"], gem.get("skillId"))
                focus = adaptive_plan(db, sid, _prepare(xml), {})["focus"]
                route = passive_route(db, {"build": xml, "focus": focus})
                self.assertTrue(route["path"], route["reason"])
                self.assertEqual(route["fromName"], hero)
                self.assertEqual(route["goal"], route["path"][-1]["name"])
                edges = {tuple(edge) for edge in route["map"]["edges"]}
                last = route["fromId"]
                for step in route["path"]:
                    self.assertIn(tuple(sorted((last, step["id"]))), edges)
                    last = step["id"]

    @unittest.skipUnless(os.name == "nt" and (ROOT / ".cache/pob/runtime/lua51.dll").is_file(),
                         "requires the pinned PoB2 Windows runtime")
    def test_pob_keeps_each_class_weapon_and_main_skill(self):
        for hero, xml in examples().items():
            with self.subTest(hero=hero):
                root = ET.fromstring(xml)
                gem = root.find("Skills/SkillSet/Skill/Gem")
                result = calculate(xml)
                base = result["before"]
                audit = base["crosscheck"]
                self.assertEqual(audit["failed"], [])
                self.assertEqual(audit["skipped"], [])
                verified = {c["stat"] for c in audit["checks"] if c["ok"]}
                self.assertTrue({"Str", "Dex", "Int", "Life", "Mana", "Spirit", "LifeUnreserved",
                                 "ManaUnreserved", "SpiritUnreserved", "LifeRegen", "ManaRegen",
                                 "Armour", "Evasion", "EnergyShield", "BlockChance", "EvadeChance",
                                 "EffectiveMovementSpeedMod", "PhysicalMaximumHitTaken", "TotalEHP",
                                 "HitChance", "CritChance", "CritMultiplier", "Speed", "AverageHit.1",
                                 "AverageDamage", "TotalDPS", "CombinedDPS", "ManaCost", "ManaCostPerSecond"}
                                <= verified)
                for element in ("Fire", "Cold", "Lightning", "Chaos"):
                    for field in ("Resist", "ResistOverCap", "MaximumHitTaken"):
                        self.assertIn(element + field, verified)
                self.assertTrue({"ReqStr", "ReqDex", "ReqInt"} & verified)
                self.assertTrue({"FullDPS", "FullDotDPS", "TotalDotDPS", "TotalDot",
                                 "NumberOfMitigatedDamagingHits", "totalEnemyDamageIn"} <= verified)
                if hero == "Ranger":
                    self.assertTrue({"PhysicalSummedMinBase.1", "LightningSummedMaxBase.1"} <= verified)
                ailment = {"Huntress": "BleedDPS", "Shadow": "PoisonDPS", "Sorceress": "IgniteDPS"}.get(hero)
                if ailment:
                    self.assertIn(ailment, verified)
                self.assertFalse(verified.intersection(audit["unverified"]))
                self.assertNotIn("operands", base)
                self.assertEqual((base["className"], base["level"]), (hero, 17))
                self.assertEqual(base["enemyLevel"], 17)
                self.assertEqual(base["skill"], gem.get("nameSpec"))
                # The crossbow gem loads ammunition. PoB reports the related firing skill.
                effect = "HighVelocityRoundsPlayer" if hero == "Mercenary" else gem.get("skillId")
                self.assertEqual(base["skillId"], effect)
                self.assertEqual(base["items"]["Weapon 1"], root.find("Items/Item").text.strip().splitlines()[1])
                self.assertFalse(base["disabled"])
                self.assertEqual(result["warnings"], [])
                self.assertGreater(base["stats"]["TotalDPS"], 0)
