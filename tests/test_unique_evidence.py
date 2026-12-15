from copy import deepcopy
import json
import unittest

from poegraph.items import import_items
from poegraph.luautil import runtime
from poegraph.store import Graph, ROOT
from poegraph.unique_evidence import import_unique_evidence
from tools.fetch_uniques import _card, base_page

DATA = ROOT / ".cache/pob/src/Data"


class ObservationTests(unittest.TestCase):
    def test_primary_card_is_scoped(self):
        item = """
        <div class="itemName"><span class="lc">Example</span></div>
        <div class="itemName typeLine"><span class="lc">Boots</span></div>
        <div class="requirements">Requires: Level 28, 39 Dex</div>
        <div class="implicitMod">+(12<span>—</span>16)% cold</div>
        <div class="itemboximage"></div>
        <div class="implicitMod">Other item</div>"""
        self.assertEqual(_card(item, True), {
            "name": "Example", "base": "Boots", "req": {"level": 28, "dex": 39},
            "implicit": "+(12-16)% cold"})
        with self.assertRaises(ValueError):
            base_page('<div id="One" class="tab-pane active">'
                      '<div class="value">Metadata/Items/Other</div>' + item)


@unittest.skipUnless((DATA / "ModItem.lua").is_file(), "Needs PoB v0.26.0")
class UniqueEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = Graph()
        import_items(source, DATA, runtime())
        cls.ambiguous = Graph()
        for edge, origin in source.edges.items():
            src, rel, dst, _ = edge
            if rel == "POSSIBLE_BASE":
                for key in (src, dst):
                    cls.ambiguous.nodes[key] = source.nodes[key]
                cls.ambiguous.edges[edge] = origin

    def setUp(self):
        self.graph = deepcopy(self.ambiguous)
        self.cards = json.loads((ROOT / "data/unique-evidence.json").read_text("utf-8"))

    def verified(self):
        import_unique_evidence(self.graph, self.cards)
        return {s: d for s, r, d, _ in self.graph.edges if r == "VERIFIED_UNIQUE_BASE"}

    def test_observed_variants_and_legacy_gap(self):
        links = self.verified()
        self.assertEqual(len(links), 10)
        self.assertEqual(links["unique:Berek's Grip"], "base:Two-Stone Ring:FourRing13c")
        self.assertTrue(links["unique:Palm of the Dreamer"].endswith("FourSceptreUnique1"))
        self.assertTrue(links["unique:Calgyra's Arc"].endswith("FourShieldDex11"))
        self.assertTrue(links["unique:Thunderstep"].endswith("FourBootsDex4"))
        self.assertNotIn("unique:Guiding Palm", links)
        self.assertEqual(sum(r == "POSSIBLE_BASE" for _, r, _, _ in self.graph.edges), 37)
        variants = [json.loads(p)["indices"] for s, r, _, p in self.graph.edges
                    if s == "unique:Guiding Palm" and r == "VARIANT_BASE_MATCH"]
        self.assertEqual(sorted(variants), [[1, 4], [2, 5], [3, 6]])

    def test_missing_rival_and_wrong_implicit_are_not_evidence(self):
        ring, sceptre = self.cards[:2]
        ring["bases"].pop()
        next(c for c in sceptre["uniques"] if c["name"] == "Sacred Flame")["implicit"] = "Impurity"
        links = self.verified()
        self.assertFalse(any("Berek" in key for key in links))
        self.assertNotIn("unique:Sacred Flame", links)

    def test_wrong_rolled_range_requirement_and_origin(self):
        self.cards[2]["uniques"][0]["evasion"][1] += 1
        self.cards[3]["uniques"][0]["req"]["dex"] += 1
        links = self.verified()
        self.assertNotIn("unique:Calgyra's Arc", links)
        self.assertNotIn("unique:Thunderstep", links)
        self.cards[0]["source"] = "https://example.com/Two-Stone_Ring"
        with self.assertRaises(ValueError):
            self.verified()
