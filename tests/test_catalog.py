import json
from pathlib import Path
import tempfile
import unittest

from poegraph.atlas import _atlas, _normal
from poegraph.audit import audit
from poegraph.catalog import scale_template
from poegraph.craft import craft_pool, spawn_weight
from poegraph.server import query
from poegraph.store import DB, ROOT, Graph, connect, latest
from tools.fetch_bases import card_facts
from tools.import_atlas import clean_stat, tree


class SourceParsingTests(unittest.TestCase):
    def test_isolate_tabs_by_technical_id_and_name(self):
        tab = """<div id="ring" class="tab-pane active">
          <div class="itemName typeLine"><span class="lc">Ring</span></div>
          Grants Skill: <a class="gem" href="/us/Arc">Arc</a>
          <div class="value">Metadata/Ring/A</div></div>"""
        page = tab + tab.replace("Ring/A","Ring/B").replace("Arc","Spark")
        self.assertEqual(card_facts(page,"Metadata/Ring/B","Ring","Grants Skill: Spark"),
                         {"mods":[],"skills":["Spark"]})
        self.assertIsNone(card_facts(page,"Metadata/Ring/B","Wrong",""))
        self.assertIsNone(card_facts(page+tab,"Metadata/Ring/A","Ring",""))

    def test_markup_preserves_numeric_differences(self):
        self.assertEqual(clean_stat("[Fire|Fire Damage] +<b>20</b>%"),"Fire Damage +20%")
        self.assertEqual(_normal(["Grants Skill: {Arc}","• +10 Life"]),["Grants Skill: Arc","+10 Life"])
        self.assertNotEqual(_normal(["10% more"]),_normal(["10% more, up to 50%"]))

    def test_duplicate_atlas_ids_are_not_merged(self):
        row = dict(skill=1,id="X",name="A",connections=[],stats=[])
        invalid = dict(tree="Atlas",nodes={"1":row,"2":{**row,"skill":2}})
        with self.assertRaises(ValueError):
            tree(json.dumps(invalid),True)
        with self.assertRaises(ValueError):
            _atlas(Graph(),{"source":"test","nodes":invalid["nodes"]})

    def test_literal_before_variable_on_scale_rules(self):
        lookup = {"# to maximum Life", "#% for 4 seconds", "#% for # seconds"}
        self.assertEqual(scale_template("+(10-19) to maximum Life",lookup),"# to maximum Life")
        self.assertEqual(scale_template("20% for 4 seconds",lookup),"#% for 4 seconds")
        self.assertEqual(scale_template("20% for 2 seconds",lookup),"#% for # seconds")
        self.assertIsNone(scale_template("20% for 4 minutes",lookup))

    def test_first_matching_weight_and_multiplier(self):
        mod = dict(weightKey=["never","ring","default"],weightVal=[0,5,10],
                   weightMultiplierKey=["magic","default"],weightMultiplierVal=[200,10])
        self.assertEqual(spawn_weight(mod,dict(never=True,ring=True,default=True)),("never",0))
        self.assertEqual(spawn_weight(mod,dict(ring=True,magic=True,default=True)),("ring",10))
        self.assertEqual(spawn_weight(mod,dict(ring=True,default=True)),("ring",0.5))
        self.assertEqual(spawn_weight(mod,{}),(None,0))

    def test_audit_catches_wrong_edge_target_and_duplicate_ids(self):
        with tempfile.TemporaryDirectory() as temp:
            db = connect(Path(temp)/"graph.db")
            try:
                g = Graph()
                g.node("gem:a","gem","A",{"grantedEffectId":"X"},"test")
                g.node("skill:X","skill","X",source="test")
                g.node("skill:Y","skill","Y",source="test")
                g.edge("gem:a","GRANTS_SKILL","skill:Y",source="test")
                for i in range(6):
                    g.node(str(i),"base","A",{"baseTypeId":"duplicate"},"test")
                sid=g.save(db,"1.0","v1","rev")
                a={r["code"]:r for r in audit(db,sid,all_gaps=True)["checks"]}
                self.assertEqual(a["gem"]["linked"],0)
                self.assertEqual(len(a["baseIds"]["examples"]),6)
            finally:
                db.close()


@unittest.skipUnless(DB.is_file(),"Build first")
class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.db = connect(readonly=True)
        self.addCleanup(self.db.close)
        self.sid = latest(self.db,"1.0")["sid"]

    def test_catalogue_and_coverage(self):
        current = self.sid
        for patch, count in (("0.5",575), ("1.0",281)):
            sid = latest(self.db,patch)["sid"]
            rows = dict(self.db.execute("SELECT kind, count(*) FROM nodes WHERE sid=? GROUP BY kind", (sid,)))
            self.assertEqual(rows["atlas_passive"],count)
            self.assertEqual(rows["monster_level"],100)
            self.assertEqual(rows["minion"],32)
        atlas = json.loads((ROOT/"data/atlas-1.0.json").read_text("utf8"))
        maps = self.db.execute("SELECT SUM(json_extract(props,'$.listings')) FROM nodes WHERE sid=? "
                               "AND kind='atlas_map'",(current,)).fetchone()[0]
        self.assertEqual(maps,len(atlas["waystones"]["maps"]))
        self.assertEqual(maps,238)
        report = query(self.db, "/api/coverage", {"sid":current})
        checks = {r["code"]:r for r in report["checks"]}
        self.assertEqual(checks["poe2db"]["linked"],667)
        self.assertEqual(checks["treeId"]["linked"],5422)
        self.assertEqual(checks["query"]["linked"],2500)
        self.assertEqual(checks["rule_args"]["gaps"],1)
        self.assertEqual(checks["unique"]["linked"],442)
        self.assertIn("Shredding Force",{x["name"] for x in report["discrepancies"]})

    def test_crafting_filters(self):
        args=(self.db,self.sid,"base:Ruby Ring")
        mods=craft_pool(*args,17)["mods"]
        self.assertIn("mod:IncreasedLife1",{x["id"] for x in mods})
        self.assertTrue(all(x["level"]<=17 and x["weight"]>0 for x in mods))
        without=craft_pool(*args,17,["IncreasedLife"])["mods"]
        self.assertFalse(any(x["group"]=="IncreasedLife" for x in without))
        self.assertGreater(len(craft_pool(*args,100)["mods"]),len(mods))
        for value in (0,-5,101,True,1.3):
            with self.assertRaises(ValueError):
                craft_pool(*args,value)
        with self.assertRaises(LookupError):
            craft_pool(self.db,self.sid,"class:Witch",17)
