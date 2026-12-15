from collections import Counter, defaultdict
import json
import unittest

from poegraph.catalog import _minions
from poegraph.evidence import _equipment
from poegraph.external_effects import VERSION, import_external_effects, join_effects, verify
from poegraph.luautil import runtime
from poegraph.skills import import_skills
from poegraph.store import Graph, ROOT
from poegraph.world import import_world

DATA = ROOT / ".cache/pob/src/Data"


class ExternalEffectTests(unittest.TestCase):
    def test_digest_required(self):
        with self.assertRaises(ValueError):
            verify("skills", b'{"a":1}')

    def test_join_by_exact_id_only_and_keep_order(self):
        graph = Graph()
        graph.node("external_effect:Found", "external_effect", "Unknown", source="fixture")
        graph.node("spectre:wolf", "spectre", "Wolf",
                   {"skillList": ["Found", "Unknown", "found", "Found"]}, "fixture")
        graph.node("gem:arc", "gem", "Unknown", {
            "gameId": "Unknown", "grantedEffectId": "Absent",
            "additionalGrantedEffectId2": "Found"}, "fixture")
        join_effects(graph)
        self.assertEqual(len(graph.edges), 3)
        self.assertEqual([json.loads(p)["index"] for s, r, d, p in graph.edges if s.startswith("spectre:")],
                         [1, 4])
        self.assertFalse(any(d.startswith("skill:") for _, _, d, _ in graph.edges))

    def test_pinned_tables_and_local_references(self):
        graph = Graph()
        pob = (DATA / "Spectres.lua").is_file()
        if pob:
            import_skills(graph, DATA, runtime())
            import_world(graph, DATA, runtime())
            _minions(graph, DATA, runtime())
            _equipment(graph, DATA, runtime())
        original = dict(graph.nodes)
        import_external_effects(graph)
        counts = Counter(n.kind for n in graph.nodes.values())
        self.assertEqual((counts["external_effect"], counts["external_gem"]), (9963, 1492))
        wolf = json.loads(graph.nodes["external_effect:TauntWolfRespond"].props)
        self.assertEqual(wolf["externalVersion"], VERSION)
        self.assertEqual(wolf["data"]["active_skill"]["id"], "empty_action_spell")
        self.assertEqual(wolf["data"]["static"]["cooldown"], 15000)
        links = defaultdict(list)
        for src, rel, dst, props in graph.edges:
            self.assertTrue(src in graph.nodes and dst in graph.nodes)
            links[src, rel].append((dst, props))
        self.assertIn("stat:global_poison_on_hit",
                      {dst for dst, _ in links["external_effect:GSTwigMonsterVinePod", "EXTERNAL_STAT"]})
        for key, node in graph.nodes.items():
            if node.kind == "external_gem":
                expected = json.loads(node.props)["data"]["grants_skills"]
                self.assertEqual([dst.removeprefix("external_effect:") for dst, _ in links[key, "EXTERNAL_GRANTS"]],
                                 expected)
        if not pob:
            return

        matches, refs = Counter(), Counter()
        for key, node in original.items():
            # No promotion of external facts into PoB skill definitions.
            self.assertEqual(graph.nodes[key], node)
            p = json.loads(node.props)
            if node.kind == "skill" and links[key, "EFFECT_ID_MATCH"]:
                dest, _ = links[key, "EFFECT_ID_MATCH"][0]
                self.assertEqual(json.loads(graph.nodes[dest].props)["data"]["is_support"], bool(p.get("support")))
                matches["skill"] += 1
            if node.kind not in ("minion", "spectre", "gem", "equipment_pair"):
                continue
            if node.kind == "gem":
                ids = [p["grantedEffectId"]] + [
                    p[k] for k in sorted((k for k in p if k.startswith("additionalGrantedEffectId")),
                                        key=lambda k: int(k.removeprefix("additionalGrantedEffectId")))]
                (dest, _), = links[key, "GEM_ID_MATCH"]
                self.assertEqual(json.loads(graph.nodes[dest].props)["data"]["grants_skills"], ids)
                matches["gem"] += 1
            elif node.kind == "equipment_pair":
                ids = p["gameIds"]
            else:
                ids = p["skillList"]
            rel, prefix = (("EXACT_GEM_ID", "external_gem:") if node.kind == "equipment_pair"
                           else ("EXACT_EFFECT_ID", "external_effect:"))
            self.assertCountEqual([dest for dest, _ in links[key, rel]], [prefix + i for i in ids])
            refs[node.kind] += len(ids)
        self.assertEqual(matches, {"skill": 1834, "gem": 1243})
        self.assertEqual(refs, {"spectre": 2647, "minion": 92, "gem": 1523, "equipment_pair": 48})
