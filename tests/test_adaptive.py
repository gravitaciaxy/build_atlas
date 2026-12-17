import json
import unittest
from xml.etree import ElementTree as ET

from poegraph.adaptive import adaptive_plan, skill_goals
from poegraph.calculator import _prepare
from poegraph.leveling_examples import examples
from poegraph.leveling_guides import active_links
from poegraph.store import DB, ROOT, connect, latest


def group(gems, **flags):
    skill = ET.Element("Skill", enabled="true", **flags)
    for gem in gems:
        ET.SubElement(skill, "Gem", **gem)
    return ET.tostring(skill, encoding="unicode")


SPARK = dict(nameSpec="Spark", skillId="SparkPlayer", level="7")


@unittest.skipUnless(DB.is_file(), "requires the local PoE 2 1.0 graph")
class AdaptivePlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = connect(readonly=True)
        cls.addClassCleanup(cls.db.close)
        cls.sid = latest(cls.db, "1.0")["sid"]

    def plan(self, groups, **base):
        xml = f"<PathOfBuilding2><Skills>{groups}</Skills></PathOfBuilding2>".encode()
        return adaptive_plan(self.db, self.sid, xml, base)

    def test_skill_goals_are_active_gems_with_first_cut_requirements(self):
        goals = skill_goals(self.db, self.sid)
        self.assertIn("Spark", goals)  # Its separate item effect has no cut tier.
        self.assertNotIn("Rapid Attacks I", goals)
        self.assertTrue(all(g["tier"] > 0 and not g["support"] and g["level"] is not None
                            for g in goals.values()))
        flicker = goals["Flicker Strike"]
        self.assertIn("Фликер", flicker["aliases"])
        self.assertEqual((flicker["tier"], flicker["level"], flicker["dex"], flicker["int"],
                          flicker["setup"], flicker["focus"]), (13, 52, 51, 51, "Quarterstaff", "melee"))
        self.assertEqual(skill_goals(self.db, -1), {})

    def test_examples_cover_every_class_with_levels_and_recommendations(self):
        classes = {r[0] for r in self.db.execute(
            "SELECT name FROM nodes WHERE sid=? AND kind='class'", (self.sid,))}
        builds = examples()
        self.assertEqual(set(builds), classes)
        for cls, build in builds.items():
            with self.subTest(hero=cls):
                xml = _prepare(build)
                gem = ET.fromstring(xml).find("Skills/SkillSet/Skill/Gem")
                # The engine picks the shot, not the skill that loads the ammo.
                effect = "HighVelocityRoundsPlayer" if cls == "Mercenary" else gem.get("skillId")
                plan = adaptive_plan(self.db, self.sid, xml,
                                     {"mainGroup": 1, "weaponSet": 1, "skillId": effect})
                self.assertEqual(plan["primary"], active_links(xml, 1)[0][0])
                self.assertEqual(plan["linked"], [])
                self.assertEqual(plan["level"], int(gem.get("level")))
                self.assertEqual(plan["ranks"][0]["rank"], plan["gems"][plan["primary"]]["tier"])
                self.assertEqual(plan["ranks"][-1]["rank"], 20)
                self.assertTrue(any(rank["level"] > 17 for rank in plan["ranks"]))
                self.assertTrue(plan["recommended"])
                self.assertTrue(1 <= len(plan["supports"]) <= 3)
                self.assertEqual(len(plan["supports"]), len(set(plan["supports"])))
                tiers = [plan["gems"][n]["tier"] for n in plan["supports"]]
                self.assertEqual(tiers, sorted(tiers))
                self.assertGreater(min(tiers), 0)
                self.assertIn(plan["focus"], {"melee", "attack", "projectile", "spell", "minion", "defense"})

    def test_example_mapped_by_game_id_with_distinct_support_node(self):
        xml = _prepare((ROOT / "data/example.xml").read_text("utf8"))
        plan = adaptive_plan(self.db, self.sid, xml, dict(skillId="ChargedSlashPlayer"))
        self.assertEqual(plan["primary"], "Charged Slash")
        self.assertEqual(plan["focus"], "melee")
        self.assertEqual(plan["linked"], ["Rapid Attacks I"])
        self.assertEqual(plan["gems"]["Rapid Attacks I"]["id"], "gem:Metadata/Items/Gems/SkillGemRapidAttacksSupport")
        self.assertEqual(plan["supports"], ["Lightning Attunement", "Innervate", "Chain I"])

    def test_all_cuttable_active_gems_have_ranks_and_traceable_supports(self):
        gems = {key: json.loads(raw) for key, raw in self.db.execute(
            "SELECT id, props FROM nodes INDEXED BY by_kind WHERE sid=? AND kind='gem'", (self.sid,))}
        checked = 0
        for key, gem in gems.items():
            if not gem.get("Tier") or gem["gemType"] == "Support":
                continue
            checked += 1
            with self.subTest(gem=gem["name"]):
                xml = group([dict(nameSpec=gem["name"], gemId=gem["gameId"],
                                  skillId=gem["grantedEffectId"], level=str(gem["Tier"]))])
                plan = self.plan(xml, skillId=gem["grantedEffectId"])
                self.assertEqual(plan["gems"][gem["name"]]["id"], key)
                self.assertEqual(plan["ranks"][0]["rank"], gem["Tier"])
                self.assertEqual(plan["ranks"][-1]["rank"], gem["naturalMaxLevel"])
                source = "external_gem:" + gem["gameId"]
                suggested = {row[0] for row in self.db.execute(
                    "SELECT dst FROM edges WHERE sid=? AND src=? AND rel='EXTERNAL_RECOMMENDS'",
                    (self.sid, source))}
                self.assertEqual(plan["recommended"], bool(plan["supports"]))
                self.assertLessEqual(len(plan["supports"]), 3)
                families = set()
                for support in plan["supports"]:
                    candidate = gems[plan["gems"][support]["id"]]
                    self.assertIn("external_gem:" + candidate["gameId"], suggested)
                    self.assertEqual(candidate["gemType"], "Support")
                    self.assertGreater(candidate["Tier"], 0)
                    self.assertNotIn(candidate["gemFamily"], families)
                    families.add(candidate["gemFamily"])
        self.assertGreater(checked, 0)

    def test_stale_name_cannot_label_a_different_effect(self):
        plan = self.plan(group([dict(SPARK, nameSpec="Fireball")]), skillId="SparkPlayer")
        self.assertEqual((plan["primary"], plan["originalPrimary"]), ("Spark", "Fireball"))
        self.assertIn("Spark", plan["gems"])
        self.assertNotIn("Fireball", plan["gems"])

    def test_selected_set_group_and_weapon_index(self):
        decoy = group([SPARK, dict(nameSpec="Arcane Surge")])
        removed = group([SPARK], removed="true")
        current = group([SPARK, dict(nameSpec="Efficiency II"),
                         dict(nameSpec="Arcane Surge", enabled="false")], set1="false", set2="true")
        xml = (f'<PathOfBuilding2><Skills activeSkillSet="7"><SkillSet id="1">{decoy}</SkillSet>'
               f'<SkillSet id="7">{removed}{decoy}{current}</SkillSet></Skills></PathOfBuilding2>').encode()
        base = dict(mainGroup=2, weaponSet=2, skillId="SparkPlayer")
        plan = adaptive_plan(self.db, self.sid, xml, base)
        self.assertEqual(plan["linked"], ["Efficiency II"])
        self.assertEqual(plan["focus"], "spell")
        self.assertIn("Arcane Surge", plan["supports"])
        self.assertNotIn("Efficiency I", plan["supports"])
        self.assertNotIn("Efficiency II", plan["supports"])
        self.assertEqual(plan["ranks"][9], dict(rank=10, level=36, str=0, dex=0, int=65))
        self.assertEqual(adaptive_plan(self.db, self.sid, xml, dict(base, weaponSet=1)), {})

    def test_incompatible_or_unknown_support_prevents_guessing(self):
        for support in ("Rapid Attacks I", "Unknown support"):
            with self.subTest(support=support):
                plan = self.plan(group([SPARK, dict(nameSpec=support)]))
                self.assertEqual(plan["primary"], "Spark")
                self.assertEqual(plan["supports"], [])
                self.assertFalse(plan["recommended"])
        disabled = self.plan(group([SPARK, dict(nameSpec="Efficiency I")]), disabled="Cannot use skill")
        self.assertIn("Efficiency I", disabled["gems"])
        self.assertEqual(disabled["supports"], [])

    def test_minion_and_gem_without_explicit_recommendations(self):
        minion = self.plan(group([dict(nameSpec="Skeletal Sniper", skillId="SummonSkeletalSnipersPlayer")]))
        self.assertEqual(minion["focus"], "minion")
        self.assertIsNone(minion["level"])
        self.assertTrue(minion["supports"])
        beast = self.plan(group([dict(nameSpec="Tame Beast", skillId="TameBeastPlayer")]))
        self.assertEqual(beast["ranks"][0]["rank"], 7)
        self.assertEqual(beast["supports"], [])
        self.assertFalse(beast["recommended"])

    def test_absent_ambiguous_disabled_and_item_groups_do_not_borrow_a_skill(self):
        self.assertEqual(self.plan(""), {})
        self.assertEqual(self.plan(group([dict(nameSpec="Spark")])), {})
        legacy = self.plan(group([dict(nameSpec="Spark")]), skillId="SparkPlayer")
        self.assertEqual(legacy["gems"]["Spark"]["id"], "gem:Metadata/Items/Gems/SkillGemSpark")
        self.assertEqual(self.plan(group([SPARK]), skillId="FireballPlayer"), {})
        self.assertEqual(self.plan(group([SPARK], source="Item:1")), {})
        self.assertEqual(self.plan(group([dict(SPARK, skillId="UniqueEarthboundTriggeredSparkPlayer")])), {})
        self.assertEqual(self.plan(group([dict(SPARK, enabled="false"), dict(nameSpec="Arcane Surge")])), {})
        self.assertEqual(self.plan(group([SPARK]), mainGroup=8), {})
        self.assertEqual(adaptive_plan(self.db, self.sid, b"<wrong", {}), {})
