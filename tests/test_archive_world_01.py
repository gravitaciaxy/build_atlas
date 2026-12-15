from collections import Counter
import gzip
import json
from pathlib import Path
import tempfile
import unittest

from poegraph.archive_world import import_archive_world
from poegraph.archive_world_01 import (
    ARCHIVE, AREAS, EXCLUDED, VARIETIES, WORLD, import_archive_world_01, records,
)
from poegraph.audit import audit
from poegraph.luautil import runtime
from poegraph.store import ROOT, Graph, connect


class FirstWorldTests(unittest.TestCase):
    def test_pinned_input_and_every_shared_area_field(self):
        source = records()
        self.assertEqual(len(source["world"]), 385)
        self.assertEqual(len(EXCLUDED), 31)
        self.assertEqual(source["areas"].keys() - source["world"].keys(), {"Hideout61_3"})
        for code, row in source["world"].items():
            self.assertEqual(row["id"], code)
            self.assertEqual(source["areas"][code], dict(name=row["name"], level=row["area_level"],
                             act=row["act"], hasWaypoint=row["has_waypoint"], isTown=row["is_town"]))
            if code not in EXCLUDED:
                self.assertGreater(row["area_level"], 0)
                self.assertNotIn("[DNT", row["name"])
        with self.assertRaisesRegex(ValueError, "normalized"):
            records(gzip.decompress(ARCHIVE.read_bytes()) + b" ")

    def test_archived_world_and_local_sqlite_audit(self):
        data = ROOT / ".cache/pob-0.05/src/Data"
        if not data.is_dir():
            self.skipTest("requires the pinned historical checkout")
        graph = Graph()
        import_archive_world(graph, data, runtime())
        import_archive_world_01(graph)
        kinds = Counter(node.kind for node in graph.nodes.values())
        for kind, count in dict(world_record=354, world_area=354, monster_pack=500,
                                monster_variety=575, monster_name=268, boss_name=74,
                                monster_level=100, spectre=0, minion=16).items():
            self.assertEqual(kinds[kind], count, kind)
        self.assertFalse(any("world_area:" + k in graph.nodes for k in EXCLUDED | {"Hideout61_3"}))
        area = graph.nodes["world_area:G1_1"]
        self.assertEqual(area.source, AREAS)
        self.assertEqual(area.name, "The Riverbank")
        self.assertEqual(json.loads(area.props)["bossVarieties"], ["The Bloated Miller"])
        self.assertEqual(json.loads(area.props)["monsterVarieties"], ["Drowned", "Porcupine Crab"])
        self.assertEqual(graph.nodes["world_record:G1_1"].source, WORLD)
        inferno = json.loads(graph.nodes["world_area:MapInferno"].props)
        self.assertEqual(inferno["bossVarieties"], [])
        self.assertFalse(inferno["packListAvailable"])
        self.assertNotIn("monsterVarieties", inferno)
        dog = "monster_variety:Metadata/Monsters/NPC/DogTrader_"
        self.assertEqual(graph.nodes[dog].source, VARIETIES)
        self.assertNotIn("boss_name:[DNT] Dog Trader", graph.nodes)
        links = Counter()
        for src, rel, dst, props in graph.edges:
            links[rel] += 1
            self.assertIn(src, graph.nodes)
            self.assertIn(dst, graph.nodes)
            if rel == "AREA_LEVEL":
                source = json.loads(graph.nodes[src].props)
                self.assertEqual(dst, "monster_level:" + str(source.get("area_level", source.get("level"))))
            if rel == "AREA_BOSS_ID" and dst == dog:
                self.assertEqual(json.loads(props)["status"], "npc_reference")
            if rel == "AREA_IDENTITY":
                self.assertTrue(all(json.loads(props).values()))
        self.assertEqual((links["AREA_LEVEL"], links["AREA_IDENTITY"], links["LISTS_BOSS"],
                          links["LISTS_MONSTER"], links["CONNECTS_AREA"]), (708, 354, 124, 1080, 236))
        with tempfile.TemporaryDirectory() as work:
            db = connect(Path(work) / "archive.sqlite")
            try:
                sid = graph.save(db, "0.1", "v0.5.0", "test")
                report = audit(db, sid)
                item = next(x for x in report["checks"] if x["code"] == "ext_world")
                self.assertEqual((item["total"], item["linked"], item["gaps"]), (354, 354, 0))
            finally:
                db.close()
        with self.assertRaisesRegex(ValueError, "existing area table"):
            import_archive_world_01(graph)
