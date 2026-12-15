import json
from pathlib import Path
import tempfile
import unittest

from poegraph.game_items import checked, load
from poegraph.server import query
from poegraph.store import DB, Graph, connect, latest
from poegraph.verify import digest
from poegraph.tracking import Tracker


class DataTests(unittest.TestCase):
    def test_pinned_ids_and_stat_bounds(self):
        with self.assertRaises(ValueError):
            checked("mods",b"{}")
        rows=load("mods")
        self.assertEqual(len(rows),18697)
        self.assertEqual(rows["IncreasedLife1"]["stats"],[{"id":"base_maximum_life","min":10,"max":19}])
        self.assertEqual(rows["EssenceGrantedPassive"]["stats"][0]["id"],"mod_granted_passive_hash_essence")

    def test_digest_detects_payload_changes(self):
        with tempfile.TemporaryDirectory() as f:
            db=connect(Path(f)/"db.sqlite")
            try:
                g=Graph()
                for key in ("test:а","test:a","test:A"):
                    g.node(key,"test","Один",{"v":123},"source")
                g.edge("test:а","LINK","test:A",source="src")
                g.save(db,"1.0","v1","rev")
                stamp=latest(db)
                self.assertEqual(digest(db,stamp),stamp["digest"])
                db.execute("UPDATE edges SET source='another'")
                self.assertNotEqual(digest(db,stamp),stamp["digest"])
            finally:
                db.close()

    def test_town_resolves_without_changing_user_route_id(self):
        with tempfile.TemporaryDirectory() as f:
            tracker=Tracker(Path(f)/"Client.txt",Path(f)/"state.json",overlay=False)
            self.assertEqual(tracker.resolve("G_Endgame_Town"),"6-The Ziggurat Refuge")


@unittest.skipUnless(DB.is_file(),"Build first")
class GraphTests(unittest.TestCase):
    def setUp(self):
        self.db=connect(readonly=True)
        self.addCleanup(self.db.close)
        self.sid=latest(self.db,"1.0")["sid"]

    def links(self,src,rel):
        return {key:json.loads(raw) for key,raw in self.db.execute(
            "SELECT dst,props FROM edges WHERE sid=? AND src=? AND rel=?",(self.sid,src,rel))}

    def test_profiles_are_not_substituted(self):
        self.assertEqual(set(self.links("mod:IncreasedLife1","MOD_IDENTITY")),{"game_mod:IncreasedLife1"})
        self.assertEqual(self.links("game_mod:IncreasedLife1","ROLLS_STAT")["stat:base_maximum_life"],
                         {"position":1,"min":10,"max":19})
        self.assertFalse(self.links("base:Hook Trap","VERIFIED_IMPLICIT_STAT"))
        self.assertIn("game_mod:TrapImplicitSnare1",self.links(
            "game_base:Metadata/Items/Weapons/TwoHandWeapons/Traps/FourTrap9Endgame","IMPLICIT_MOD"))
        self.assertIn("stat:local_apply_snare_on_hit",self.links("game_mod:TrapImplicitSnare1","ROLLS_STAT"))
        essence="essence:Metadata/Items/Currency/CurrencyCorruptedEssenceDelirium"
        self.assertIn("game_mod:EssenceGrantedPassive",self.links(essence,"ESSENCE_GAME_MOD"))
        self.assertFalse(self.links(essence,"ESSENCE_MOD"))

    def test_pools_are_linked_by_exact_ids(self):
        data=query(self.db,"/api/craft",dict(sid=self.sid,id="base:Ruby Ring",level="17"))
        self.assertTrue(data["gamePool"].startswith("game_pool:"))
        mod=next(m for m in data["mods"] if m["id"]=="mod:IncreasedLife1")
        self.assertEqual(mod["external"]["level"],1)
        self.assertFalse(mod["external"]["conditional"])
        self.assertIn("game_mod:IncreasedLife1",self.links(data["gamePool"],"POOL_MEMBER"))
        self.assertEqual(list(self.links("rune:Legacy of Mjolner","AUGMENT_LABEL").values()),[{"exact":False}])
        self.assertEqual(self.links("monster_level:65","LEVEL_CHECK")["game_level:65"]["differences"],[])

    def test_cross_source_coverage(self):
        report=query(self.db,"/api/coverage",{"sid":self.sid})
        checks={c["code"]:c for c in report["checks"]}
        for code in ("spectre","minion","gem","pair","mod","base","rune","craft","verisium","levels","world"):
            self.assertEqual(checks["ext_"+code]["gaps"],0,code)
        self.assertEqual(checks["ext_mod_level"]["gaps"],299)
        self.assertEqual(checks["ext_effect"]["gaps"],7)
        self.assertEqual(checks["ext_base_name"]["gaps"],2)
        mods=[r for r in report["repoeDifferences"] if r["field"]=="level"]
        self.assertEqual(sum(r["count"] for r in mods),299)
        self.assertEqual({r["pool"] for r in mods},{"AssassinCoin"})
        self.assertTrue(all(0<len(r["examples"])<=4 for r in mods))
        for r in mods:
            for row in r["examples"]:
                link=self.links(row["id"],"MOD_IDENTITY")[row["other"]]
                self.assertEqual((r["pob"],r["external"]),(link["pobLevel"],link["externalLevel"]))
