import json
import sqlite3
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from poegraph.adaptive import adaptive_plan


def guide(*gems, asc="Stormweaver", hero="Sorceress", skill="Spark"):
    return dict(className=hero, ascendancy=asc, skill=skill, gems=gems, nodes=[1], level=90,
                attributes={}, items=[], author="Example", url="https://example.com", date="2026-01-01")


class MetaSupportTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
            CREATE TABLE nodes(sid, id, kind, name, props);
            CREATE TABLE edges(sid, src, dst, rel, props);
            CREATE INDEX by_target ON edges(sid, dst, rel);
            CREATE INDEX by_kind ON nodes(sid, kind, name COLLATE NOCASE);
        """)
        self.gem("Spark", active=True)
        self.gem("Current", exclude=["Trigger"])
        self.gem("Current II", family="Current")
        self.gem("Conflict", added=["Trigger"])
        self.gem("Attack Only", required=["Attack"])
        self.gem("Lineage", tier=0)
        self.gem("Ambiguous", key="Variant 1")
        self.gem("Ambiguous", key="Variant 2")
        self.gem("Frequent", tier=5)
        self.gem("First")
        self.gem("Second")
        for i, name in enumerate(("Basic", "Another"), 1):
            self.gem(name, tier=1)
            self.db.execute("INSERT INTO edges VALUES(1, 'external_gem:Spark', ?, 'EXTERNAL_RECOMMENDS', ?)",
                            ("external_gem:" + name, json.dumps({"index": i})))
            self.db.execute("INSERT INTO edges VALUES(1, ?, ?, 'GEM_ID_MATCH', '{}')",
                            ("gem:" + name, "external_gem:" + name))

    def gem(self, name, *, key=None, active=False, tier=3, family=None, required=None, exclude=(), added=()):
        key = key or name
        gem = dict(name=name, gameId=key, grantedEffectId=key, gemType="Active" if active else "Support",
                   gemFamily=family or name, Tier=tier, naturalMaxLevel=tier, requirementsByLevel={})
        effect = dict(name=name, support=not active, skillTypes=["Spell"], excludeSkillTypes=exclude,
                      requireSkillTypes=required or ["Spell"], addSkillTypes=added)
        for kind, props in (("gem", gem), ("skill", effect)):
            self.db.execute("INSERT INTO nodes VALUES(1, ?, ?, ?, ?)",
                            (kind + ":" + key, kind, name, json.dumps(props)))

    def plan(self, *guides, linked=("Current",), **base):
        root = ET.fromstring('<PathOfBuilding2><Skills><Skill enabled="true"/></Skills></PathOfBuilding2>')
        for name in ("Spark", *linked):
            ET.SubElement(root.find("Skills/Skill"), "Gem", nameSpec=name)
        data = dict(treeVersion="1_0", date="2026-01-01", league="Example", guides=guides)
        with patch("poegraph.passive_meta.SNAPSHOT") as source:
            if guides:
                source.read_text.return_value = json.dumps(data)
            else:
                source.read_text.side_effect = FileNotFoundError
            return adaptive_plan(self.db, 1, ET.tostring(root), {"className": "Sorceress", **base})

    def test_vote_order_beats_cut_tier_with_one_vote_per_guide(self):
        result = self.plan(guide("First", "First", "Frequent"), guide("Frequent", "Second"))
        self.assertEqual(result["supports"], ["Frequent", "First", "Second"])
        self.assertEqual(result["metaSupports"], result["supports"])
        self.assertTrue(result["recommended"])
        self.assertEqual(result["linked"], ["Current"])
        self.assertEqual(result["gems"]["Frequent"]["tier"], 5)

    def test_combined_compatibility_and_family_deduplication(self):
        result = self.plan(guide("Attack Only", "Conflict", "Current II", "First", "Basic"))
        self.assertEqual(result["linked"], ["Current"])
        self.assertEqual(result["supports"], ["First", "Basic", "Another"])
        self.assertEqual(result["metaSupports"], ["First", "Basic"])
        self.assertEqual(set(result["gems"]), {"Spark", "Current", "First", "Basic", "Another"})

    def test_unavailable_or_ambiguous_gems_and_missing_data_fall_back(self):
        for proposals in ((), (guide("Missing", "Lineage", "Ambiguous", "Spark", "Current"),),
                          (guide("First", hero="Witch"),), (guide("First", skill="Arc"),)):
            with self.subTest(guides=proposals):
                result = self.plan(*proposals)
                self.assertEqual(result["supports"], ["Basic", "Another"])
                self.assertEqual(result["metaSupports"], [])
                self.assertTrue(result["recommended"])

    def test_ambiguous_ascendancy_needs_an_explicit_match(self):
        guides = [guide("First"), guide("Second", asc="Chronomancer")]
        for asc, expected in (("", []), ("None", []), ("Chronomancer", ["Second"]),
                              ("Stormweaver", ["First"]), ("Other", [])):
            self.assertEqual(self.plan(*guides, ascendancy=asc)["metaSupports"], expected)

    def test_never_replace_linked_gems_or_extend_disabled_groups(self):
        proposal = guide("Frequent", "Second")
        linked = ("Current", "First", "Basic", "Another")
        self.assertEqual(self.plan(proposal, linked=linked)["supports"], ["Frequent"])
        for options in (dict(linked=linked + ("Frequent",)), dict(disabled="Cannot use skill"),
                        dict(linked=("Missing",)), dict(linked=("Current", "Current II"))):
            result = self.plan(proposal, **options)
            self.assertFalse(result["recommended"])
            self.assertEqual(result["metaSupports"], [])
            self.assertEqual(result["supports"], [])
