import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from poegraph.store import DB, connect
from tools import export_obsidian as ex


class Filenames(unittest.TestCase):
    def test_portable(self):
        for bad in ["CON", "nul.txt", "a[]*#%:b?", "   . ", "вкладка\n", "Х" * 300]:
            name = ex.portable(bad)
            self.assertTrue(name)
            self.assertNotEqual(name, bad)
            self.assertLessEqual(len(ex.folded(name).encode()), 120)
            self.assertNotRegex(name, r'[\x00-\x1f<>:"/\\|?*#^\[\]%]')
        self.assertEqual(ex.folded("Ёж"), ex.folded("е\u0308ж"))


@unittest.skipUnless(DB.exists(), "Build the local graph first")
class Vault(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.dest = Path(temp.name) / "export.zip"
        cls.db = connect(readonly=True)
        cls.addClassCleanup(cls.db.close)
        cls.db.execute("BEGIN")
        cls.summary = ex.export(cls.db, cls.dest)
        cls.graph = ex.select_graph(cls.db)
        cls.paths = ex.filenames(cls.graph)
        with zipfile.ZipFile(cls.dest) as archive:
            cls.files = {name: archive.read(name).decode() for name in archive.namelist()}

    def test_slice(self):
        self.assertEqual(self.summary["notes"], len(self.paths) + 1)
        self.assertIn(f"{ex.START}.md", self.files)
        self.assertIn("[[" + ex.BOARD + "]]", self.files[f"{ex.START}.md"])
        self.assertEqual(max(self.graph.distance.values()), 8)
        self.assertEqual({self.graph.notes[s].name for s, r, d in self.graph.edges if r == "SUGGESTED_SUPPORT"},
                         {"Bloodied Blade", "Charged Slash", "War Banner", "Cyclone", "Intimidate", "Pounce"})
        self.assertEqual(sum(r == "SUGGESTED_SUPPORT" for s,r,d in self.graph.edges), 12)
        self.assertIn("Восхождение Knight", self.files[self.paths[ex.BANNER[2]]])
        for route in [ex.BANNER, ex.STANCE]:
            for left, right in zip(route, route[1:]):
                self.assertTrue(any(s == left and d == right for s, r, d in self.graph.edges))

    def test_all_typed_links_go_both_ways(self):
        for (src, rel, dst), evidence in self.graph.edges.items():
            rows = self.db.execute("SELECT props,source FROM edges WHERE sid=? AND src=? AND rel=? AND dst=?",
                                   (self.summary["sid"], src, rel, dst))
            actual = [(json.loads(props), source) for props, source in rows]
            for row in evidence:
                self.assertIn(row, actual)
            for i, (start, end) in enumerate(((src,dst),(dst,src))):
                link = ex.wiki(self.paths,end)
                self.assertTrue(any(link in line and ex.RELATIONS[rel][i] in line and f"`{rel}`" in line
                                    for line in self.files[self.paths[start]].splitlines()))
        for name, text in self.files.items():
            self.assertNotRegex(text, r"(?i)(?:\b[A-Z]:[\\/]|/Users/|/home/|127\.0\.0\.1|localhost:)")
            self.assertEqual(Path(name).stem, ex.portable(Path(name).stem))

    def test_canvas_arrows_use_grounded_relations(self):
        board = json.loads(self.files[ex.BOARD])
        keys = {path:key for key,path in self.paths.items()}
        cards = {c["id"]: keys[c["file"]] for c in board["nodes"] if c["type"]=="file"}
        self.assertEqual(len(cards), 13)
        expected = {(s, ex.RELATIONS[r][0], d) for s,r,d in self.graph.edges
                    if s in cards.values() and d in cards.values()}
        self.assertEqual({(cards[e["fromNode"]], e["label"], cards[e["toNode"]]) for e in board["edges"]}, expected)

    def test_reproducibility_and_corruption(self):
        fresh = self.dest.with_name("fresh.zip")
        self.assertEqual(self.summary, ex.export(self.db, fresh))
        self.assertEqual(self.dest.read_bytes(), fresh.read_bytes())
        with zipfile.ZipFile(fresh,"w") as archive:
            for name,text in self.files.items():
                archive.writestr(name, text + ("\n[[No target]]\n" if name == self.paths[ex.CLASS] else ""))
        with self.assertRaisesRegex(ValueError, "Unresolved links"):
            ex.verify(fresh)
