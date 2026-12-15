import json
from pathlib import Path
import tempfile
import unittest

from poegraph.campaign import budget
from poegraph.server import node, overview, query
from poegraph.store import DB, ROOT, Graph, connect, latest, changes


class TestBudget(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads((ROOT / "data/campaign.json").read_text(encoding="utf-8"))

    def test_only_confirmed_specialisation(self):
        self.assertEqual(budget(17, self.rows, [])["total"], 16)
        points = budget(17, self.rows, ["crowbell", "lost-lute", "crowbell", "ascent-to-power"])
        self.assertEqual(points["total"], 20)
        self.assertEqual(points["weapon_set_points"], 4)
        self.assertEqual(points["ascendancy_points"], 2)
        complete = budget(100, self.rows, [r["id"] for r in self.rows])
        self.assertEqual(complete["total"], 123)

    def test_invalid_budget(self):
        for level in [True, -1, 0, 101, 2.5]:
            with self.assertRaises(ValueError):
                budget(level, self.rows, [])
        with self.assertRaises(ValueError):
            budget(17, self.rows, ["imaginary"])


class TestSnapshots(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = connect(Path(folder.name) / "test.sqlite")
        self.addCleanup(self.db.close)

    def test_idempotent_versioned_data(self):
        def new(value):
            g = Graph()
            g.node("a", "demo", "A", {"level": value}, "unit")
            g.node("b", "demo", "B", source="unit")
            g.edge("a", "COSTS", "b", {"amount": value}, "unit")
            return g
        first = new(1).save(self.db, "1.0", "test", "abc")
        self.assertEqual(first, new(1).save(self.db, "1.0", "test", "abc"))
        patch = new(2).save(self.db, "1.0", "test", "abc")
        new(0).save(self.db, "0.5", "test", "xyz")
        self.assertEqual(latest(self.db)["sid"], patch)
        self.assertEqual(changes(self.db, first, patch)["demo"]["changed"], 1)
        self.assertEqual(node(self.db, first, "a")["links"][0]["props"], {"amount": 1})
        self.assertEqual(node(self.db, patch, "b")["links"][0]["outgoing"], 0)
        self.assertEqual(first, new(1).save(self.db, "1.0", "test", "abc"))
        self.assertEqual(latest(self.db)["sid"], first)
        self.assertEqual(node(self.db, patch, "a")["props"]["level"], 2)

    def test_no_dangling_edges(self):
        g = Graph()
        g.edge("absent", "FAIL", "missing", source="unit")
        with self.assertRaises(ValueError):
            g.save(self.db, "1.0", "test", "abc")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0], 0)

    def test_graph_remains_readable_while_writing(self):
        g = Graph()
        g.node("a", "demo", "A", source="unit")
        sid = g.save(self.db, "1.0", "test", "abc")
        path = Path(self.db.execute("PRAGMA database_list").fetchone()[2])
        self.db.execute("BEGIN EXCLUSIVE")
        try:
            reader = connect(path,readonly=True)
            self.addCleanup(reader.close)
            self.assertEqual(latest(reader)["sid"], sid)
        finally:
            self.db.rollback()


@unittest.skipUnless(DB.is_file(), "Build the graph first")
class TestApp(unittest.TestCase):
    def setUp(self):
        self.db = connect(readonly=True)
        self.db.execute("PRAGMA mmap_size=2147418112")
        self.db.execute("PRAGMA cache_size=-65536")
        self.addCleanup(self.db.close)
        self.s = latest(self.db, "1.0")["sid"]

    def test_guide_and_real_requirements(self):
        info = overview(self.db)
        self.assertEqual(info["snapshots"][0]["counts"]["class"], 10)
        self.assertEqual(info["snapshots"][0]["counts"]["baseline"], 10)
        skills = {s["name"]: s for s in info["skills"]}
        self.assertEqual(len(skills), 6)
        self.assertEqual(skills["Cyclone"]["reqLevel"], 22)
        self.assertEqual(skills["Cyclone"]["reqStr"], 24)
        self.assertEqual(skills["Cyclone"]["reqDex"], 24)
        self.assertEqual(skills["Pounce"]["setup"], "Talisman")
        self.assertEqual(skills["War Banner"]["spirit"], 30)
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_knight_path(self):
        path = ["class:Duelist", "ascendancy:Knight", "passive:AscendancyDuelist2Notable6",
                "option:AscendancyDuelist2Notable6:44073",
                "gem:Metadata/Items/Gems/SkillGemCulturalBannerVaal",
                "skill:CulturalBannerVaalPlayer", "mechanic:Blood Ground", "skill:CyclonePlayer"]
        for a,b in zip(path, path[1:]):
            self.assertIn(b, {l["id"] for l in node(self.db, self.s, a)["links"] if l["outgoing"]})
        result = query(self.db, "/api/search", {"sid": self.s, "q": "knight", "kind": "ascendancy"})
        self.assertEqual(result[0]["id"], "ascendancy:Knight")
        self.assertEqual(node(self.db, self.s, "baseline:Duelist")["props"]["levels"][16]["Life"], 242)
