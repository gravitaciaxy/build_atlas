from collections import Counter
import json
import sqlite3
import unittest

from poegraph.archive_items import import_archive_items
from poegraph.history import history
from poegraph.luautil import runtime
from poegraph.store import Graph, ROOT, _SCHEMA


_RELEASES = (
    ("0.1", "v0.5.0", "pob-0.05", (915, 5723, 263, 25)),
    ("0.2", "v0.9.0", "pob-0.09", (1094, 6486, 370, 115)),
    ("0.3", "v0.12.2", "pob-0.12", (1140, 7023, 387, 115)),
    ("0.4", "v0.15.0", "pob-0.15-archive", (1186, 7561, 388, 123)),
)


class ArchiveItemTests(unittest.TestCase):
    @unittest.skipUnless(all((ROOT / ".cache" / folder / "src/Data/ModItem.lua").is_file()
                             for _, _, folder, _ in _RELEASES), "requires archived PoB 2 data")
    def test_pinned_equipment_history(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript(_SCHEMA)
        for patch, version, folder, expected in _RELEASES:
            data = ROOT / ".cache" / folder / "src/Data"
            graph = Graph()
            import_archive_items(graph, data, runtime())
            counts = Counter(n.kind for n in graph.nodes.values())
            self.assertEqual(tuple(counts[k] for k in ("base", "mod", "unique", "rune")), expected, patch)
            self.assertFalse({key for s, _, t, _ in graph.edges for key in (s, t)} - graph.nodes.keys())
            self.assertFalse(any("baseTypeId" in n.props for n in graph.nodes.values() if n.kind == "base"))
            self.assertEqual(len([k for k in graph.nodes if k.startswith("base:Tournament Mail:")]), 3)
            self.assertEqual(graph.nodes["unique:Prism of Belief"].source, "Data/Uniques/Special/Generated.lua")
            self.assertEqual("unique:Megalomaniac" in graph.nodes, patch != "0.1")
            self.assertEqual("unique:Heart of the Well" in graph.nodes, patch in ("0.3", "0.4"))
            strength = json.loads(graph.nodes["mod:Strength1"].props)
            self.assertEqual(strength["rolls"], [{"line": 1, "min": 5, "max": 8, "percent": False}])
            self.assertEqual(strength["tradeHash"], 4080418644)
            self.assertIn(("mod:Strength1", "HAS_TRADE_HASH", "hash:4080418644", "{}"), graph.edges)
            weights = sorted((json.loads(raw)["position"], tag, json.loads(raw)["weight"])
                             for src, rel, tag, raw in graph.edges if src == "mod:Strength1" and rel == "WEIGHT_FOR_TAG")
            self.assertEqual(weights[0], (1, "item_tag:ring", 1))
            self.assertEqual(weights[-1], (len(strength["weightKey"]), "item_tag:default", 0))
            self.assertEqual("talisman" in strength["weightKey"], patch == "0.4")
            # Exercise the history reader on a small subgraph from all four
            # imports without writing test snapshots to the user's database.
            sample = Graph()
            sample.nodes = {key: graph.nodes[key] for key in
                            ("unique:The Anvil", "mod:Strength1", "item_tag:default", "base:Rusted Cuirass")}
            sample.edges = {edge: source for edge, source in graph.edges.items()
                            if edge[0] in sample.nodes and edge[2] in sample.nodes}
            sid = sample.save(db, patch, version, version)

        anvil = history(db, sid, "unique:The Anvil")["observations"]
        self.assertEqual([o["patch"] for o in anvil], [v[0] for v in _RELEASES])
        self.assertIn({"path": "/props/variants/0", "change": "added", "after": "Pre 0.2.0"}, anvil[1]["fields"])
        self.assertTrue(any(f.get("after") == "Pre 0.4.0" for f in anvil[-1]["fields"]))
        strength = history(db, sid, "mod:Strength1")["observations"]
        self.assertTrue(any(e["rel"] == "WEIGHT_FOR_TAG" and e["other"] == "item_tag:default"
                            for e in strength[-1]["edges"]))
