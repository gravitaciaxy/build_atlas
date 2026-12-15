import json
import sqlite3
import unittest

from poegraph.calculator import _prepare
from poegraph.leveling_guides import active_links, gem_catalogue, leveling_guides
from poegraph.store import DB, ROOT, Graph, _SCHEMA, connect, latest


class ActiveLinkTests(unittest.TestCase):
    def test_prepared_example(self):
        xml = _prepare((ROOT / "data/example.xml").read_text("utf8"))
        self.assertEqual(active_links(xml, 1), [["Charged Slash", "Rapid Attacks I"]])

    def test_active_skill_set_and_enabled_gems(self):
        xml = b"""<PathOfBuilding2><Skills activeSkillSet="5">
          <SkillSet id="1"><Skill enabled="true"><Gem nameSpec="Other"/></Skill></SkillSet>
          <SkillSet id="5">
            <Skill enabled="true"><Gem nameSpec=" Cyclone " skillId="CyclonePlayer"/>
              <Gem enabled="false" nameSpec="Disabled"/><Gem nameSpec="Burgeon I"/></Skill>
            <Skill enabled="true"><Gem nameSpec=" " skillId="PouncePlayer"/></Skill>
            <Skill enabled="false"><Gem nameSpec="Disabled"/></Skill>
            <Skill enabled="true" removed="true"><Gem nameSpec="Removed"/></Skill>
            <Skill enabled="true"><Gem nameSpec="Off" enabled="false"/><Gem nameSpec="Support"/></Skill>
          </SkillSet></Skills></PathOfBuilding2>"""
        self.assertEqual(active_links(xml, 1), [["Cyclone", "Burgeon I"], ["PouncePlayer"]])

    def test_legacy_and_third_set_flags(self):
        xml = b"""<PathOfBuilding2><Skills>
          <Skill active="true" set1="true" set2="false"><Gem nameSpec="A"/></Skill>
          <Skill enabled="true" set1="false" set2="true"><Gem nameSpec="B"/></Skill>
          <Skill enabled="true" set1="false" set2="false" set3="true"><Gem nameSpec="C"/></Skill>
          <Skill enabled="true" set1="false" set2="false"><Gem nameSpec="All"/></Skill>
          <Skill enabled="true" source="Default Attack" slot="Weapon 1 Swap"><Gem nameSpec="Swap"/></Skill>
          <Skill enabled="true" source="Item:1" slot="Weapon 2 Set 3"><Gem nameSpec="Granted"/></Skill>
        </Skills></PathOfBuilding2>"""
        self.assertEqual(active_links(xml, 1), [["A"], ["All"]])
        self.assertEqual(active_links(xml, 2), [["B"], ["All"], ["Swap"]])
        self.assertEqual(active_links(xml, 3), [["C"], ["All"], ["Granted"]])

    def test_absent_or_unusable_skills_do_not_fail_import(self):
        self.assertIsNone(active_links(b"<PathOfBuilding2/>", 1))
        self.assertEqual(active_links(b"<PathOfBuilding2><Skills/></PathOfBuilding2>", 1), [])
        xml = b'<PathOfBuilding2><Skills><Skill enabled="true"><Gem nameSpec="%s"/></Skill></Skills></PathOfBuilding2>'
        for value in (b"", b"x" * 121):
            self.assertIsNone(active_links(xml % value, 1))


class LevelingGuideTests(unittest.TestCase):
    def test_only_unambiguous_names_in_selected_snapshot(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript(_SCHEMA)
        graph = Graph()
        graph.node("gem:banner", "gem", "War Banner",
                   {"Tier": 4, "grantedEffectId": "banner", "reqStr": 50,
                    "requirementsByLevel": {"1": {"reqLevel": 0}, "4": {"reqLevel": 10, "reqStr": 13}}},
                   "test")
        graph.node("skill:banner", "skill", "War Banner",
                   {"levels": {"4": {"spiritReservationFlat": 30}}}, "test")
        graph.node("gem:other", "gem", "war banner", {}, "test")
        graph.node("gem:support", "gem", "Rapid Attacks I",
                   {"gemType": "Support", "Tier": 1, "requirementsByLevel": {"1": {"reqLevel": 0}}},
                   "test")
        sid = graph.save(db, "1.0", "test", "1")
        graph.node("gem:second", "gem", "War Banner", {}, "test")
        other = graph.save(db, "1.0", "test", "2")
        gems = leveling_guides(db, sid)["gems"]
        self.assertEqual(set(gems), {"War Banner", "Rapid Attacks I"})
        banner = gems["War Banner"]
        self.assertEqual((banner["level"], banner["tier"], banner["str"], banner["spirit"]), (10, 4, 13, 30))
        self.assertTrue(gems["Rapid Attacks I"]["support"])
        self.assertIsNone(gems["Rapid Attacks I"]["level"])
        self.assertNotIn("War Banner", leveling_guides(db, other)["gems"])

    @unittest.skipUnless(DB.exists(), "Build graph first")
    def test_local_phases_and_first_cut_requirements(self):
        db = connect(readonly=True)
        self.addCleanup(db.close)
        report = leveling_guides(db, latest(db, "1.0")["sid"])
        guides, gems = report["guides"], report["gems"]
        self.assertEqual([g["author"] for g in guides], ["madarapoe", "Cliptis", "Big Ducks", "Ronarray"])
        phase = guides[0]["stages"][0]
        self.assertEqual((phase["act"], phase["fromLevel"], phase["toLevel"]), (2, 16, 28))
        self.assertEqual(phase["items"], [])
        self.assertIn(["Greentusk", "Sanctuary Sword"], guides[2]["stages"][1]["items"])
        self.assertEqual(set(gems), {name for guide in guides for stage in guide["stages"]
                                      for group in stage["groups"] for name in group})
        self.assertEqual(gems["Cyclone"], {
            "id": "gem:Metadata/Items/Gems/SkillGemCyclone", "level": 22, "tier": 7,
            "str": 24, "dex": 24, "int": 0, "support": False, "spirit": 0,
            "setup": "Dual Swords, Two Hand Sword"})
        self.assertEqual(gems["War Banner"]["spirit"], 30)
        self.assertEqual(gems["Charged Slash"]["level"], 0)
        self.assertIsNone(gems["Close Combat I"]["level"])
        self.assertEqual(gems["Close Combat I"]["tier"], 3)
        self.assertLess(len(json.dumps(report, ensure_ascii=False).encode()), 16_384)

    @unittest.skipUnless(DB.exists(), "Build graph first")
    def test_custom_build_catalogue(self):
        db = connect(readonly=True)
        self.addCleanup(db.close)
        sid = latest(db, "1.0")["sid"]
        names = ["Arc", "not in PoB", "Arc", "War Banner"]
        gems = gem_catalogue(db, sid, iter(names))
        self.assertEqual(set(gems), {"Arc", "War Banner"})
        self.assertTrue(gems["Arc"]["id"].startswith("gem:"))
        self.assertEqual(gem_catalogue(db, sid, []), {})
