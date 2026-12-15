import collections
from datetime import datetime
from pathlib import Path
import unittest

from poegraph.drop_sources import drop_sources
from poegraph.store import DB, Graph, connect, latest


class ItemSourceTests(unittest.TestCase):
    def setUp(self):
        self.db = connect(Path(":memory:"))
        self.addCleanup(self.db.close)
        self.graph = Graph()
        self.path = "Data/Uniques/ring.lua"
        self.graph.node("base:Ring", "base", "Ring", {"req": {"level": 11}, "baseTypeId": "A"},
                        "Data/Bases/ring.lua")
        self.graph.node("game_base:B", "game_base", "Ring",
                        {"baseTypeId": "B", "drop_level": 70, "release_state": "unique_only"},
                        "https://raw.githubusercontent.com/repoe-fork/poe2/commit/data/base_items.json")
        self.graph.node("unique:Example", "unique", "Example", {"lines": [
            "Ring", "League: Example League", "Drop Ignited Ground while moving", "Limited to: 1",
        ]}, self.path)

    def test_candidate_base_name_and_equipment_limits_are_not_drop_evidence(self):
        self.graph.edge("unique:Example", "POSSIBLE_BASE", "base:Ring", source=self.path)
        sid = self.graph.save(self.db, "0.1", "v1", "a" * 40)
        card = drop_sources(self.db, sid, "unique:Example")
        self.assertEqual(card["bases"], [])
        self.assertEqual(card["status"], "unknown")
        self.assertEqual(card["leagues"], ["Example League"])
        self.assertIsNone(card["requiredLevel"])
        self.assertIsNone(card["dropLevel"])
        self.assertIsNone(drop_sources(self.db, sid, "unknown"))

    def test_exact_identity_only_and_no_cross_snapshot_lookups(self):
        self.graph.edge("base:Ring", "BASE_IDENTITY", "game_base:B", source=self.path)
        first = self.graph.save(self.db, "0.1", "v1", "a" * 40)
        self.graph.node("game_base:A", "game_base", "Ring", {"baseTypeId": "A", "drop_level": 15},
                        "https://raw.githubusercontent.com/repoe-fork/poe2/commit/data/base_items.json")
        self.graph.edge("base:Ring", "BASE_IDENTITY", "game_base:A", source=self.path)
        self.graph.edge("unique:Example", "HAS_BASE", "base:Ring", source=self.path)
        next_sid = self.graph.save(self.db, "1.0", "v2", "b" * 40)
        self.assertIsNone(drop_sources(self.db, first, "base:Ring")["dropLevel"])
        current = drop_sources(self.db, next_sid, "unique:Example")
        self.assertIsNone(current["dropLevel"])
        self.assertEqual(current["bases"][0]["dropLevel"], 15)
        self.assertEqual(current["requiredLevel"], 11)
        self.assertEqual(drop_sources(self.db, first, "game_base:B")["bases"][0]["releaseState"], "unique_only")

    def test_explicit_unique_drop_threshold_is_distinct_from_equipment_level(self):
        self.graph.node("unique:Test", "unique", "Test", dict(level=23, lines=[
            "Ring", "Drop Level: 78", "Source: Drops from unique{Vault} in normal{Temple}",
        ]), self.path)
        sid = self.graph.save(self.db, "0.1", "v1", "a" * 40)
        row = drop_sources(self.db, sid, "unique:Test")
        self.assertEqual((row["requiredLevel"], row["dropLevel"]), (23, 78))
        self.assertEqual((row["sources"][0]["name"], row["sources"][0]["area"]), ("Vault", "Temple"))
        self.assertIn("a" * 40, row["sources"][0]["url"])

    def test_wiki_requires_the_same_revision_patch_and_exact_base(self):
        revision = "3d6df1a6600976d50131baa5698e606f31e51db5"
        key = "unique:Death Articulated"
        self.graph.node(key, "unique", "Death Articulated", {"lines": []}, self.path)
        self.graph.node("base:Gauntlets", "base", "Ornate Gauntlets", {}, "Data/Bases/gloves.lua")
        self.graph.edge(key, "HAS_BASE", "base:Ring", source=self.path)
        sid = self.graph.save(self.db, "1.0", "v0.26.0", revision)
        self.assertIsNone(drop_sources(self.db, sid, key)["wiki"])
        self.graph.edges.clear()
        self.graph.edge(key, "HAS_BASE", "base:Gauntlets", source=self.path)
        for patch, rev in (("0.5", revision), ("1.0", "b" * 40)):
            sid = self.graph.save(self.db, patch, "v0.26.0", rev)
            self.assertIsNone(drop_sources(self.db, sid, key)["wiki"])
        sid = self.graph.save(self.db, "1.0", "v0.26.0", revision)
        self.assertEqual(drop_sources(self.db, sid, key)["wiki"]["source"], "The Skittermind")


@unittest.skipUnless(DB.is_file(), "needs the local game graph")
class PinnedSourceTests(unittest.TestCase):
    def setUp(self):
        self.db = connect(readonly=True)
        self.addCleanup(self.db.close)
        self.sid = latest(self.db, "1.0")["sid"]

    def card(self, key):
        return drop_sources(self.db, self.sid, key)

    def test_unique_and_base_have_distinct_levels(self):
        ing = self.card("unique:Ingenuity")
        self.assertEqual(ing["status"], "documented")
        self.assertIsNone(ing["dropLevel"])
        self.assertEqual(ing["requiredLevel"], 55)
        self.assertEqual(ing["sources"][0]["name"], "The King in the Mists")
        self.assertEqual(ing["sources"][0]["area"], "Crux of Nothingness")
        self.assertEqual(ing["bases"][0]["dropLevel"], 54)
        self.assertIn("/data/base_items.json", ing["bases"][0]["url"])
        self.assertIn("/src/Data/Uniques/belt.lua", ing["url"])
        self.assertEqual(self.card("unique:Blessed Bonds")["status"], "unobtainable")
        self.assertEqual(self.card("unique:Headhunter")["status"], "unknown")
        self.assertEqual(self.card("unique:Prism of Belief")["sources"][0]["name"], "Arbiter of Ash")

    def test_legacy_and_active_bases_and_exact_disambiguation(self):
        bases = self.card("unique:Hand of Wisdom and Action")["bases"]
        self.assertEqual([(b["name"], b["condition"]) for b in bases],
                         [("Spiral Wraps", "Current"), ("Furtive Wraps", "Pre 0.2.0")])
        berek = self.card("unique:Berek's Grip")
        self.assertEqual([b["id"] for b in berek["bases"]], ["base:Two-Stone Ring:FourRing13c"])
        self.assertEqual((berek["requiredLevel"], berek["bases"][0]["dropLevel"]), (42, 35))
        self.assertEqual(len(self.card("unique:Guiding Palm")["bases"]), 3)

    def test_possible_transformations_are_not_world_drops(self):
        transformed = self.card("base:Runemastered Adorned Coat")
        self.assertEqual(transformed["sources"][0]["kind"], "transformation")
        self.assertEqual(transformed["sources"][0]["id"], "base:Adorned Coat")
        self.assertEqual(self.card("base:Adorned Coat")["sources"], [])

    def test_dated_wiki_observations_do_not_override_pob(self):
        drop = self.card("unique:Death Articulated")
        self.assertEqual((drop["status"], drop["sources"]), ("unknown", []))
        evidence = drop["wiki"]
        self.assertEqual(evidence["area"], "Corrupted Nexus")
        self.assertTrue(evidence["restricted"])
        self.assertEqual(evidence["url"], "https://www.poe2wiki.net/w/index.php?oldid=138856")
        self.assertEqual(evidence["revisedUtc"], "2026-12-12T05:26:17Z")
        sacrifice = self.card("unique:The Taming")["wiki"]
        self.assertEqual(sacrifice["method"], "sacrifice")
        self.assertEqual(len(sacrifice["inputs"]), 3)
        level = self.card("unique:Lifesprig")
        self.assertEqual(level["wiki"]["dropLevel"], 2)
        for key in ("method", "source", "restricted"):
            self.assertIsNone(level["wiki"][key])
        self.assertIsNone(level["dropLevel"])
        self.assertIsNone(self.card("unique:Headhunter")["wiki"])
        self.assertIsNone(self.card("unique:Guiding Palm")["wiki"])

    def test_local_coverage(self):
        def all_cards(kind):
            ids = self.db.execute("SELECT id FROM nodes WHERE sid=? AND kind=?", (self.sid, kind))
            return [self.card(row["id"]) for row in ids]

        uniques = all_cards("unique")
        self.assertEqual(collections.Counter(c["status"] for c in uniques),
                         {"documented": 46, "unobtainable": 10, "unknown": 387})
        self.assertTrue(all(c["dropLevel"] is None for c in uniques))
        wiki = [c["wiki"] for c in uniques if c["wiki"]]
        self.assertEqual(len(wiki), 58)
        self.assertEqual(sum(bool(w["method"]) for w in wiki), 40)
        self.assertEqual(sum(bool(w["dropLevel"]) for w in wiki), 19)
        for entry in wiki:
            self.assertLessEqual(datetime.fromisoformat(entry["revisedUtc"]),
                                 datetime.fromisoformat(entry["observedUtc"]))
            self.assertRegex(entry["url"], r"^https://www\.poe2wiki\.net/w/index\.php\?oldid=\d+$")
            self.assertNotIn("<", str(entry))
            self.assertNotIn("[[", str(entry))
        bases = all_cards("base")
        self.assertEqual(sum(bool(c["dropLevel"]) for c in bases), 1910)
        self.assertEqual(sum(len(c["sources"]) for c in bases), 767)
