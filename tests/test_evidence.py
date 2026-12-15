import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from poegraph.audit import audit
from poegraph.build import CURRENT, assemble
from poegraph.evidence import _pattern, _signature
from poegraph.reconcile import import_cards
from poegraph.store import Graph, connect, ROOT


def targets(g, key, rel):
    return {d for s,r,d,_ in g.edges if s==key and r==rel}


class EvidenceTests(unittest.TestCase):
    def test_anonymous_formats_and_explicit_signs(self):
        for text,fmt in [("+20% to Maximum Quality", "{:+d}% to Maximum Quality"),
                         ("Mark Skills have +1 to Limit", "Mark Skills have +{0} to Limit")]:
            self.assertEqual(_signature(text), _signature(fmt))
            self.assertIsNotNone(_pattern(fmt).fullmatch(text))
        self.assertIsNone(_pattern("+{0} to Limit").fullmatch("-1 to Limit"))

    def test_fixed_numbers_are_not_placeholders(self):
        pattern=_pattern("{0}% more Damage for 4 seconds")
        self.assertRegex("(10-20)% more Damage for 4 seconds",pattern)
        self.assertIsNone(pattern.fullmatch("20% more Damage for 6 seconds"))

    def test_card_cannot_promote_a_text_match_across_bases(self):
        g=Graph()
        for key in ["one","other"]:
            g.node(key,"base","Example",{"baseTypeId":key},"unit")
            g.edge(key,"HAS_STAT_LINE","ln",source="unit")
        g.node("ln","stat_line","(5-8)% chance",source="unit")
        for stat in ("local_chance","chance"):
            g.node(stat,"stat_description","{0}% chance",source="unit")
            g.node("stat:"+stat,"stat",stat,source="unit")
            g.edge("ln","MATCHES_TEMPLATE",stat,source="unit")
            g.edge(stat,"DESCRIBES_STAT","stat:"+stat,source="unit")
        def card(code, scope):
            return {"baseTypeId":code,"name":"Example","source":"https://poe2db.tw/us/Example",
                    "observed_utc":"2026-01-01","mods":[{"family":"Test","text":"(5—8)% chance",
                    "stats":[{"name":"local chance","scope":scope,"value":"5 - 8"}]}]}
        import_cards(g,[card("one","Local"),card("other","Global"),card("missing","Local")])
        self.assertEqual(targets(g,"one","VERIFIED_IMPLICIT_STAT"),{"stat:local_chance"})
        self.assertFalse(targets(g,"other","VERIFIED_IMPLICIT_STAT"))
        self.assertFalse(targets(g,"ln","VERIFIED_IMPLICIT_STAT"))
        self.assertIsNone(json.loads(g.nodes["poe2db:missing"].props)["matchedBase"])

    def test_audit_denominators_are_per_snapshot(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db=connect(Path(tmp.name)/"test.sqlite")
        self.addCleanup(db.close)
        g=Graph()
        g.node("a","stat_line","test",{"cache":"absent","templateCandidates":2},"unit")
        first=g.save(db,"0.5","x","abc")
        g.node("b","stat_line","test2",{"cache":"parsed","templateCandidates":0},"unit")
        second=g.save(db,"1.0","y","cde")
        self.assertEqual([x["count"] for x in audit(db,first)["templates"]],[0,0,1])
        self.assertEqual([x["count"] for x in audit(db,second)["templates"]],[1,0,1])


@unittest.skipUnless((CURRENT.checkout/"src/Data").is_dir(),"Needs pinned PoB data")
class SourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch("poegraph.engine.baselines",side_effect=AssertionError("calculator called")):
            cls.g=assemble(CURRENT)

    def test_links_and_sources(self):
        self.assertTrue(all(s in self.g.nodes and d in self.g.nodes for s,_,d,_ in self.g.edges))
        files=list((CURRENT.checkout/"src/Data/StatDescriptions").rglob("*.lua"))
        self.assertEqual(sum(n.kind=="stat_scope" for n in self.g.nodes.values()),len(files))
        self.assertFalse(any(n.kind=="boss_preset" for n in self.g.nodes.values()))

    def test_life_order_is_not_stat_id(self):
        g=self.g
        mod="mod:IncreasedLife1"
        self.assertEqual(json.loads(g.nodes[mod].props)["statOrder"],[1048])
        line,=targets(g,mod,"HAS_STAT_LINE")
        desc,=targets(g,line,"MATCHES_TEMPLATE")
        self.assertEqual(targets(g,desc,"DESCRIBES_STAT"),{"stat:base_maximum_life"})
        self.assertEqual(targets(g,mod,"HAS_TRADE_HASH"),{"hash:3299347043"})
        for kind in ("explicit","implicit"):
            self.assertIn("hash:3299347043",targets(g,"filter:"+kind+".stat_3299347043","HAS_TRADE_HASH"))

    def test_rippled_exact_card_disambiguates_two_templates(self):
        key="base:Rippled Longsword"
        g=self.g
        line,=targets(g,key,"HAS_STAT_LINE")
        self.assertEqual(len(targets(g,line,"MATCHES_TEMPLATE")),2)
        self.assertEqual(targets(g,key,"VERIFIED_IMPLICIT_STAT"),
                         {"stat:local_refresh_bleeding_duration_on_hit_%_chance"})
        cards=json.loads((ROOT/"data/poe2db-bases.json").read_text("utf8"))
        self.assertEqual(len(cards),sum(n.kind=="db_card" for n in g.nodes.values()))

    def test_parry_variants_are_not_collapsed(self):
        links=[(s,d,p) for s,r,d,p in self.g.edges if r=="DISPLAY_GEM" and self.g.nodes[d].name=="Parry"]
        self.assertEqual(len({d for _,d,_ in links}),4)
        for src,dst,props in links:
            family=json.loads(self.g.nodes[src].props)["type"]
            if family=="Dagger":
                self.assertTrue(dst.endswith("SkillGemParryDagger"))
                self.assertTrue(json.loads(props)["offHandOnly"])

    def test_raw_skill_fields_are_separate_from_mod_names(self):
        self.assertIn("skill_field:LightningMax",
                      targets(self.g,"skill_stat_map:spell_maximum_base_lightning_damage","REFERENCES_FIELD"))
