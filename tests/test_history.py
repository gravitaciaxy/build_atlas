import json
from pathlib import Path
import tempfile
import unittest

from poegraph.history import history, releases, delta, changed_nodes
from poegraph.store import DB, Graph, connect, latest, changes
from poegraph.server import query


class TemporalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = connect(Path(temp.name)/"local.sqlite")
        self.addCleanup(self.db.close)

    def test_types_null_array_and_escaped_paths(self):
        changeset = list(delta({"a/b":None, "~":[True, 0]}, {"~":[1, None, "more"]}))
        self.assertEqual(changeset, [
            dict(path="/a~1b", change="removed", before=None),
            dict(path="/~0/0", change="changed", before=True, after=1),
            dict(path="/~0/1", change="changed", before=0, after=None),
            dict(path="/~0/2", change="added", after="more")])

    def test_exact_field_series_keeps_missing_null_and_zero_distinct(self):
        for i, value in enumerate((None, 0, False, "", 42)):
            graph = Graph()
            graph.node("a", "unit", "A", {"a/b": {"~": [value]}} if i < 4 else {}, "fixture")
            sid = graph.save(self.db, str(i), "v1", str(i))
        def timeline(token):
            return query(self.db, "/api/history", {"sid": sid, "id": "a", "field": token})["observations"]
        rows = timeline("/props/a~1b/~0/0")
        self.assertIsNone(rows[0]["value"])
        self.assertIs(type(rows[1]["value"]), int)
        self.assertIs(rows[2]["value"], False)
        self.assertEqual(rows[3]["value"], "")
        self.assertEqual(rows[4]["status"], "missingField")
        self.assertNotIn("value", rows[4])
        self.assertEqual(timeline("/props/a~1b/~0/00")[0]["status"], "missingField")
        for path in ("props", "/props/~2", "/src"):
            with self.assertRaises(ValueError):
                timeline(path)

    def make(self, patch, pob, weight=1, active=True):
        g = Graph()
        g.node("a","unit","A",{"level":3},"src")
        g.node("b","unit","B",source="src")
        for value in (0, weight):
            g.edge("a","TEST","b",{"weight":value},"src")
        return g.save(self.db,patch,pob,pob,activate=active)

    def test_releases_ignore_import_order_and_keep_reactivation(self):
        current = self.make("1.0", "v0.26", 3)
        interim = self.make("1.0", "v0.25", 2, False)
        old = self.make("0.5", "v0.9")
        other = self.make("0.5", "v0.9", 5)
        self.assertEqual(latest(self.db)["sid"], current)
        self.assertEqual(latest(self.db, "0.5")["sid"], other)
        self.assertEqual(self.make("0.5", "v0.9"), old)
        self.assertEqual([s["sid"] for s in releases(self.db)], [old, interim, current])
        view = history(self.db, old, "b")["observations"]
        self.assertEqual(view[1]["fields"], [])
        self.assertEqual(view[1]["edges"], [{"direction":"in","other":"a","rel":"TEST",
                                              "before":[{"weight":1}],"after":[{"weight":2}]}])
        self.assertEqual(view[2]["status"],"changed")
        reverse = history(self.db, current, "a", compare=(current,old))["observations"]
        self.assertEqual(reverse[-1]["edges"][0]["before"],[{"weight":3}])
        self.assertEqual(reverse[-1]["edges"][0]["direction"],"out")
        with self.assertRaises(ValueError):
            history(self.db, old, "a", compare=(current,interim))
        with self.assertRaises(LookupError):
            history(self.db, old, "absent")

    def test_unobserved_is_different_from_missing(self):
        other = Graph()
        other.node("z","extra","z",source="src")
        other.save(self.db,"0.1","v1","z")
        other.node("x","unit","x",source="src")
        other.save(self.db,"0.2","v1","x")
        sid = self.make("0.3","v1")
        self.assertEqual([s["status"] for s in history(self.db,sid,"a")["observations"]],
                         ["unobserved","absent","present"])

    def test_list_and_summary_agree_with_pagination(self):
        a,b = Graph(),Graph()
        for i in range(45):
            a.node(str(i),"mod",f"Life {i}",{"value":i},"a")
            b.node(str(i),"mod",f"Life {i}",{"value":i+1},"b")
        a.node("d","mod","Old",source="x")
        b.node("e","mod","New",source="x")
        a.node("same","mod","Unchanged",{"statOrder":[1]},"a")
        b.node("same","mod","Unchanged",{"statOrder":[2]},"b")
        old, new = a.save(self.db,"0.5","v1","a"),b.save(self.db,"1.0","v2","b")
        self.assertEqual(changes(self.db,old,new)["mod"],dict(added=1,removed=1,changed=45))
        args = (self.db,old,new,"mod")
        self.assertEqual(changed_nodes(*args,"removed")["rows"][0]["sid"], old)
        self.assertEqual(changed_nodes(*args,"added")["rows"][0]["id"], "e")
        self.assertTrue(changed_nodes(*args,"changed")["more"])
        self.assertEqual(len(changed_nodes(*args,"changed",40)["rows"]),5)
        self.assertEqual(len(changed_nodes(*args,"changed",search="life 44")["rows"]),1)
        with self.assertRaises(ValueError):
            changed_nodes(*args,"everything")


@unittest.skipUnless(DB.is_file(), "Build the graph first")
class ReleaseTests(unittest.TestCase):
    def test_history_and_source_boundaries(self):
        db = connect(readonly=True)
        self.addCleanup(db.close)
        snapshots = releases(db)
        self.assertEqual([s["patch"] for s in snapshots],
                         ["0.1","0.1","0.2","0.2","0.3","0.3","0.4","0.4","0.5","1.0","1.0"])
        sid = latest(db)["sid"]
        self.assertEqual(sid,snapshots[-1]["sid"])
        arc = query(db,"/api/history",{"sid":sid,"id":"skill:ArcPlayer"})["observations"]
        self.assertTrue(all(x["status"]=="unobserved" for x in arc[1:8:2]))
        self.assertEqual([x["status"] for x in arc[:8:2]], ["present","changed","changed","changed"])
        self.assertTrue(arc[-1]["fields"] and arc[-1]["edges"])
        nova = history(db, sid, "gem:Metadata/Items/Gems/SkillGemIceNova")["observations"]
        path = "/props/requirementsByLevel/15/reqInt"
        self.assertEqual([v for v in nova[4]["fields"] if v["path"] == path],
                         [dict(path=path, change="changed", before=146, after=113)])
        self.assertEqual([s["pob"] for s in nova[:8:2]], ["v0.5.0","v0.9.0","v0.12.2","v0.15.0"])
        passive = history(db,sid,"passive:attributes56")["observations"]
        self.assertTrue(all(s["id"] for s in passive))
        self.assertEqual(passive[0]["match"],"skill+name")
        coat = history(db,sid,"base:Adorned Coat")["observations"]
        self.assertEqual(coat[-3]["id"],"base:Armoured Vest")
        self.assertEqual(coat[-3]["match"],"RenamedBases_1_0")
        for s in snapshots[:-1]:
            self.assertFalse(db.execute("SELECT id FROM nodes WHERE sid=? AND kind IN "
                                        "('db_card','guide','atlas_map') LIMIT 1",(s["sid"],)).fetchone())
