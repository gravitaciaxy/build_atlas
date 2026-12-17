"""The two endgame tabs must use the same maps and passives as the active snapshot."""
from collections import Counter
import json
import unittest
from unittest.mock import patch

from poegraph.endgame import atlas_diagram
from poegraph.farming import atlas_paths, farming
from poegraph.server import query
from poegraph.store import DB, ROOT, connect, latest
from tools.project_atlas_layout import project


@unittest.skipUnless(DB.is_file(), "needs the Atlas graph")
class EndgameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = cls.db = connect(readonly=True)
        cls.addClassCleanup(db.close)
        cls.sid = latest(db, "1.0")["sid"]
        cls.catalogue = query(db, "/api/endgame", {})
        cls.diagram = cls.catalogue["diagram"]

    def test_map_rewards_bosses_and_distinct_encounters(self):
        plan = farming(self.db, self.sid)
        self.assertEqual(self.catalogue["sid"], self.sid)
        rows = self.catalogue["maps"]
        ids = {m["id"]: m for m in rows}
        self.assertEqual(len(rows), len(ids))
        self.assertEqual(len(ids), 218)
        self.assertFalse(any("DNT-UNUSED" in row["name"] for row in rows))
        self.assertEqual(Counter(row["name"] for row in rows)["Precursor Tower"], 2)
        for field, count, example in (("ambush", 3, "Karui Castle"), ("powerful", 5, "Obscure Island"),
                                      ("noSplinters", 2, "Hive Colony"), ("noBossRitual", 4, "Molten Vault")):
            matches = [row["name"] for row in rows if row[field]]
            self.assertEqual(len(matches), count)
            self.assertIn(example, matches)
        for group in plan["goals"].values():
            for m in group:
                self.assertEqual(ids[m["id"]]["name"], m["name"])
        for t in plan["targets"]:
            m = ids[t["map"]["id"]]
            self.assertIn(t["boss"], m["bosses"])
            self.assertEqual(m["noXP"], t["map"]["noXP"])

    def test_atlas_uses_each_observed_connection_once_in_each_direction(self):
        nodes = self.diagram["nodes"]
        self.assertEqual(len(nodes), 281)
        self.assertEqual(len({tuple(n["point"]) for n in nodes.values()}), len(nodes))
        self.assertEqual(sum(len(n["options"]) for n in nodes.values()), 151)
        edges = [(a, b) for a, b in self.db.execute(
            "SELECT src,dst FROM edges WHERE sid=? AND rel='ATLAS_CONNECTION'", (self.sid,))]
        self.assertEqual(len(edges), 300)
        self.assertCountEqual([(key, other) for key, n in nodes.items() for other in n["links"]],
                              edges + [(b, a) for a, b in edges])
        for key, r in nodes.items():
            self.assertNotIn(key, r["links"])
            self.assertEqual(len(r["point"]), 2)
            self.assertTrue(all(isinstance(x, int) for x in r["point"]))

    def test_each_tree_has_its_own_start_and_advice_never_crosses_trees(self):
        nodes, starts = self.diagram["nodes"], self.diagram["starts"]
        self.assertEqual(len(starts), 7)
        regions = {}
        for tree, start in starts.items():
            self.assertEqual(nodes[start]["kind"], "start")
            pending = [start]
            while pending:
                node = pending.pop()
                if node in regions:
                    self.assertEqual(regions[node], tree)
                    continue
                regions[node] = tree
                pending.extend(nodes[node]["links"])
        self.assertEqual(set(regions), set(nodes))
        for key, path in atlas_paths(self.db, self.sid).items():
            tree = key if key in starts else "generic"
            previous = starts[tree]
            for step in path:
                ident = step["id"]
                self.assertEqual(regions[ident], tree)
                self.assertIn(ident, nodes[previous]["links"])
                self.assertEqual(nodes[ident]["name"], step["name"])
                self.assertEqual(nodes[ident]["stats"], step["stats"])
                previous = ident

    def test_mismatched_layout_is_never_shown_on_a_different_tree(self):
        self.assertIsNone(atlas_diagram(self.db, -1))
        self.assertIsNone(atlas_diagram(self.db, latest(self.db, "0.5")["sid"]))
        layout = json.loads((ROOT / "data/atlas-layout-1.0.json").read_bytes())
        self.assertEqual(layout["sha256"], self.diagram["digest"])
        self.assertEqual(layout["source"], self.diagram["source"])
        layout["positions"].pop(next(iter(layout["positions"])))
        with patch("pathlib.Path.read_bytes", return_value=json.dumps(layout).encode()):
            self.assertIsNone(atlas_diagram(self.db, self.sid))
        with self.assertRaises(ValueError):
            project(b"{}", {"sha256": self.diagram["digest"]})
        snapshot = json.loads((ROOT / "data/atlas-1.0.json").read_bytes())["atlas"]
        self.assertEqual(snapshot["sha256"], self.diagram["digest"])
        self.assertEqual({"atlas:" + row["id"] for row in snapshot["nodes"].values()},
                         set(self.diagram["nodes"]))
