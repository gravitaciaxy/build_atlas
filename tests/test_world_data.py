"""Evidence checks for the pinned 1.0 world table, without writing the local graph."""
from collections import Counter
import json
import unittest

from poegraph.store import DB, Graph, Node, connect, latest
from poegraph.world_data import SOURCE, import_world_data, records


class WorldDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.g = Graph()
        import_world_data(cls.g)
        cls.links = {(s, r, d): json.loads(p) for s, r, d, p in cls.g.edges}

    def test_hash_and_exclusions(self):
        with self.assertRaises(ValueError):
            records(b"{}")
        rows = records()
        self.assertEqual(len(rows), 544)
        for excluded in ("NULL", "G4_6", "Design_Lite", "G6_7"):
            self.assertNotIn(excluded, rows)
        self.assertEqual(self.g.nodes["world_record:Conquerors_Village_Defence2"].name,
                         "Conquerors_Village_Defence2")
        self.assertTrue(all(source == SOURCE for source in self.g.edges.values()))
        self.assertTrue(all(n.source == SOURCE for n in self.g.nodes.values()))

    def test_directed_connections_keep_duplicates_and_unavailable_references(self):
        node = self.g.nodes["world_record:G4_town"]
        self.assertEqual(json.loads(node.props)["unresolvedConnections"], ["G4_6"])
        self.assertEqual(self.links["world_record:G2_10_1", "CONNECTS_AREA", "world_record:G2_town"],
                         {"references": 2})
        self.assertIn(("world_record:G1_10", "CONNECTS_AREA", "world_record:G1_4"), self.links)
        self.assertNotIn(("world_record:G1_4", "CONNECTS_AREA", "world_record:G1_10"), self.links)
        self.assertEqual(sum(r == "CONNECTS_AREA" for s, r, d, p in self.g.edges), 220)

    def test_pack_roles_and_varieties_are_distinct(self):
        kinds = Counter(n.kind for n in self.g.nodes.values())
        self.assertEqual(kinds, {"world_record": 544, "monster_pack": 948, "monster_variety": 1107})
        rels = Counter(r for s, r, d, p in self.g.edges)
        self.assertEqual(rels["HAS_MONSTER_PACK"], 1111)
        self.assertEqual(rels["PACK_MEMBER"], 1739)
        self.assertEqual(rels["PACK_EXTRA"], 1211)
        self.assertEqual(rels["PACK_LEADER"], 628)
        pack = "monster_pack:G4-tropicalquillcrab"
        crab = "monster_variety:Metadata/Monsters/QuillCrab/QuillCrabBigTropical"
        self.assertEqual(self.links[pack, "PACK_MEMBER", crab], {"slot": "624", "weight": 30, "flag": True})
        self.assertEqual(self.links[pack, "PACK_EXTRA", crab], {"count": 1})
        self.assertIn((pack, "PACK_LEADER", crab), self.links)
        self.assertNotIn((pack, "AREA_BOSS_ID", crab), self.links)
        self.assertTrue(all(s in self.g.nodes and d in self.g.nodes for s, r, d, p in self.g.edges))

    def test_no_invented_names_for_boss_phases_or_npcs(self):
        bosses = [(s, d, p) for (s, r, d), p in self.links.items() if r == "AREA_BOSS_ID"]
        self.assertEqual(len(bosses), 301)
        self.assertEqual(len({d for s, d, p in bosses}), 229)
        self.assertEqual(sum(p["status"] == "npc_reference" for s, d, p in bosses), 3)
        self.assertEqual(sum(s == "world_record:G6_6_2" for s, d, p in bosses), 2)
        self.assertEqual([p["references"] for s, d, p in bosses if s == "world_record:G1_5"], [3])

    def test_exact_spectre_and_candidate_boss_mapping(self):
        g = Graph()
        spectre = "Metadata/Monsters/Breach/Monsters/FingerDemon/FingerDemon"
        g.node("spectre:" + spectre, "spectre", "Finger Demon", source="fixture")
        g.node("spectre:unrelated", "spectre", "Finger Demon", source="fixture")
        for code, name in (("G1_2", "Beira of the Rotten Pack"), ("G6_6_2", "The Beast")):
            row = records()[code]
            g.node("boss_name:" + name, "boss_name", name, source="fixture")
            g.node("world_area:" + code, "world_area", row["name"],
                   {"act": row["act"], "level": row["area_level"], "baseName": row["name"],
                    "bossVarieties": [name]}, source="fixture")
        g.node("route:6-The Ziggurat Refuge", "route", "The Ziggurat Refuge", source="fixture")
        import_world_data(g)
        pairs = [(s, d) for s, r, d, p in g.edges if r == "VARIETY_IDENTITY"]
        self.assertEqual(pairs, [("spectre:" + spectre, "monster_variety:" + spectre)])
        names = [(s, d) for s, r, d, p in g.edges if r == "BOSS_ID_CANDIDATE"]
        self.assertEqual(names, [("boss_name:Beira of the Rotten Pack",
                                  "monster_variety:Metadata/Monsters/Hags/UrchinHagBoss")])
        self.assertIn(("route:6-The Ziggurat Refuge", "ROUTE_AREA_CANDIDATE", "world_record:G_Endgame_Town"),
                      [(s, r, d) for s, r, d, p in g.edges])
        original = dict(g.edges)
        import_world_data(g)
        self.assertEqual(g.edges, original)

    @unittest.skipUnless(DB.exists(), "Build the current graph first")
    def test_join_to_local_pob_in_memory(self):
        g = Graph()
        db = connect(readonly=True)
        self.addCleanup(db.close)
        sid = latest(db, "1.0")["sid"]
        for key, kind, name, props, source in db.execute(
            "SELECT id,kind,name,props,source FROM nodes WHERE sid=? AND kind IN "
            "('world_area','boss_name','spectre','route','monster_level')", (sid,)
        ):
            g.nodes[key] = Node(kind, name, props, source)
        import_world_data(g)
        rels = Counter(r for s, r, d, p in g.edges)
        self.assertEqual(rels["AREA_IDENTITY"], 543)
        self.assertEqual(rels["AREA_LEVEL"], 544)
        self.assertEqual(rels["VARIETY_IDENTITY"], 366)
        self.assertEqual(rels["BOSS_ID_CANDIDATE"], 179)
        self.assertEqual(rels["ROUTE_AREA_CANDIDATE"], 1)
        for src, rel, dst, props in g.edges:
            self.assertIn(src, g.nodes)
            self.assertIn(dst, g.nodes)
            if rel == "AREA_IDENTITY":
                self.assertTrue(all(json.loads(props).values()))
            if rel == "VARIETY_IDENTITY":
                self.assertEqual(src.split(":", 1)[1], dst.split(":", 1)[1])
