"""Verify the bounded drill-down against the pinned graph and PoB sources."""
import json
import sqlite3
import unittest
from unittest.mock import patch

from poegraph.build import CURRENT
from poegraph.luautil import plain, runtime
from poegraph.mechanic_review import _PROPOSAL, mechanic_review
from poegraph.mechanics import _modifiers, audit_mechanics
from poegraph.skillstats import _DECLARATIONS
from poegraph.store import DB, REPO, connect, latest


SRC = CURRENT.checkout / "src"


class ReviewGuards(unittest.TestCase):
    def test_skip_missing_and_earlier_releases_before_reading_any_graph(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE snapshots(sid,patch,pob,revision,digest)")
        db.executemany("INSERT INTO snapshots VALUES (?,?,?,?,?)", [
            (1, "earlier", CURRENT.pob, CURRENT.revision, "old"),
            (2, CURRENT.game, "earlier", CURRENT.revision, "old"),
            (3, CURRENT.game, CURRENT.pob, "different", "old"),
        ])
        for sid in range(4):
            self.assertEqual(mechanic_review(db, sid), {"available": False})
        db.execute("CREATE TABLE activations(sid,event)")
        db.executemany("INSERT INTO snapshots VALUES (?,?,?,?,?)", [
            (sid, CURRENT.game, CURRENT.pob, CURRENT.revision, str(sid)) for sid in (4, 5)])
        db.executemany("INSERT INTO activations VALUES (?,?)", [(4, 1), (5, 2)])
        self.assertEqual(mechanic_review(db, 4), {"available": False})

    def test_validation_precedes_db_lookup(self):
        for options in (dict(offset=-1), dict(offset=True), dict(limit=101), dict(limit=0),
                        dict(key=42), dict(key="a" * 513)):
            with self.subTest(**options), self.assertRaises(ValueError):
                mechanic_review(None, 1, **options)


@unittest.skipUnless(DB.is_file() and (SRC / "Data/SkillStatMap.lua").is_file(),
                     "Requires the current graph and pinned PoB source")
class MechanicReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = connect(readonly=True)
        cls.addClassCleanup(cls.db.close)
        cls.sid = latest(cls.db, CURRENT.game)["sid"]

    def review(self, key="", **options):
        return mechanic_review(self.db, self.sid, key=key, **options)

    def test_checks_reconcile_with_audit_and_count_distinct_units(self):
        gaps = {}

        def check(code, group, title, expected, actual):
            gaps[code] = expected - actual

        audit_mechanics(self.db, self.sid, check)
        result = self.review()
        self.assertTrue(result["available"])
        self.assertEqual(result["checks"], {k: len(gaps[k]) for k in
                                           ("mapped", "mechanic", "outputs", "rule_args")})
        self.assertEqual(result["counts"], dict(invalid=1, flag=124, code=81, empty=208, missing=9764))
        self.assertEqual(result["total"], sum(result["counts"].values()))
        self.assertEqual(result["total"], result["matched"])
        units = {k: set() for k in result["checks"]}
        for offset in range(0, result["total"], 100):
            for row in self.review(offset=offset, limit=100)["rows"]:
                self.assertTrue(row["source"].startswith(f"{REPO}/blob/{CURRENT.revision}/src/"))
                for code in row["checks"]:
                    units[code].add(row["effect"] if code in ("mapped", "mechanic") else row["rule"])
        for code, found in units.items():
            self.assertEqual(found, gaps[code])

    def test_missing_is_unverified_and_does_not_borrow_other_effects(self):
        result = self.review("stat:is_area_damage")
        self.assertEqual(result["matched"], 725)
        self.assertEqual(result, self.review("is_area_damage"))
        for row in result["rows"]:
            self.assertEqual(row["kind"], "missing")
            self.assertIsNone(row["proof"])
            self.assertIsNone(row["rule"])
        self.assertEqual(self.review("skill:SparkPlayer")["matched"], 21)
        self.assertEqual(self.review("stat:not_a_real_stat")["rows"], [])

    def test_empty_local_entry_even_with_nonempty_shared_map(self):
        name = "base_skill_show_average_damage_instead_of_dps"
        rows = [r for r in self.review(name)["rows"] if r["effect"] == "skill:CometPlayer"]
        self.assertEqual([r["statSet"] for r in rows], [1, 2])
        self.assertTrue(all(r["kind"] == "empty" and r["checks"] == ["outputs"] for r in rows))
        self.assertTrue(rows[0]["proof"].endswith("Data/Skills/act_int.lua#L3801-L3802"))
        props, = self.db.execute("SELECT props FROM nodes WHERE sid=? AND id=?",
                                 (self.sid, "mechanic_rule:shared:" + name)).fetchone()
        self.assertEqual(json.loads(props)["modifiers"][0]["field"], "showAverage")

    def test_flags_are_confirmed_separately_from_field_outputs(self):
        for name, flag, line, count in (("display_statset_no_hit_damage", "fakeHit", 1439, 56),
                                        ("skill_can_fire_arrows", "arrow", 1962, 68)):
            result = self.review(name, limit=100)
            self.assertEqual(result["matched"], count)
            for row in result["rows"]:
                self.assertEqual(row["kind"], "flag")
                self.assertEqual(row["skillFlag"], flag)
                self.assertIn("outputs", row["checks"])
                self.assertTrue(row["declaration"].endswith(f"Data/SkillStatMap.lua#L{line}"))
                self.assertTrue(row["proof"].endswith("Modules/CalcActiveSkill.lua#L595-L601"))

    def test_other_set_and_other_effect_have_their_own_sources(self):
        row, = self.review("detonating_arrow_all_damage_%_to_gain_as_fire_per_stage")["rows"]
        self.assertEqual((row["effect"], row["statSet"], row["label"]),
                         ("skill:DetonatingArrowPlayer", 2, "Explosion"))
        self.assertEqual((row["otherEffect"], row["otherStatSet"]), (row["effect"], 1))
        self.assertTrue(row["proof"].endswith("Data/Skills/act_dex.lua#L1194-L1195"))
        rows = self.review("twister_gain_%_elemental_damage_of_corresponding_type")["rows"]
        self.assertEqual(next(r for r in rows if r["effect"] == "skill:ArcticCyclonePlayer")["otherEffect"],
                         "skill:TwisterPlayer")
        files = {}
        for row in self.review("code", limit=100)["rows"]:
            self.assertIsNone(row["rule"])
            self.assertIn("mapped", row["checks"])
            self.assertNotEqual((row["effect"], row["statSet"]), (row["otherEffect"], row["otherStatSet"]))
            path, anchor = row["proof"].split("/src/")[1].split("#L")
            line = int(anchor.split("-")[0])
            if path not in files:
                files[path] = (SRC / path).read_text("utf-8-sig").splitlines()
            self.assertIn('["' + row["name"] + '"]', files[path][line - 1])

    def test_cache_pages_and_language_are_isolated(self):
        initial = self.review("mapped", limit=2)
        self.assertTrue(initial["more"])
        with patch("poegraph.mechanic_review._load", side_effect=AssertionError("cache miss")):
            page = self.review("mapped", offset=1, limit=1)
            self.assertEqual(page["rows"], initial["rows"][1:])
            page["rows"][0]["checks"].clear()
            page["counts"].clear()
            self.assertEqual(initial, self.review("mapped", limit=2))
            for kind in initial["counts"]:
                ru = self.review(kind, limit=1)["rows"][0]
                en = self.review(kind, limit=1, in_english=True)["rows"][0]
                self.assertTrue(en["detail"].isascii())
                self.assertNotEqual(ru.pop("detail"), en.pop("detail"))
                for localized in (ru, en):
                    localized.pop("valueText")
                self.assertEqual(ru, en)
            self.assertFalse(self.review("mapped", offset=initial["matched"])["more"])

    def test_missing_lua_bundle_preserves_gaps_without_claiming_code(self):
        with patch("poegraph.mechanic_review._CACHE", {}), patch("poegraph.mechanic_review._read", return_value=[]):
            page = self.review("code")
            self.assertEqual(page["matched"], 0)
            self.assertEqual(page["counts"]["missing"], 9845)
            self.assertIsNone(self.review("flag")["rows"][0]["proof"])
            self.assertNotIn("proposal", self.review("invalid")["rows"][0])

    def test_invalid_is_unused_and_candidate_has_one_valid_condition(self):
        row, = self.review("rule_args")["rows"]
        self.assertEqual(row["name"], "spell_damage_+%_per_10_int")
        self.assertEqual(row["kind"], "invalid")
        self.assertIsNone(row["effect"])
        self.assertEqual(self.review(row["rule"])["rows"], [row])
        self.assertTrue(row["proof"].endswith("Modules/Data.lua#L58-L74"))
        self.assertTrue(row["description"].endswith("stat_descriptions.lua#L58714-L58741"))
        self.assertEqual(row["proposal"], _PROPOSAL)
        lua = runtime()
        load = lua.eval(_DECLARATIONS)
        current = load((SRC / "Data/SkillStatMap.lua").read_text("utf-8-sig"), "current", None)
        bad, = _modifiers(plain(current[row["name"]]))
        self.assertIn("invalid", bad)
        self.assertEqual(bad["tags"][:2], ["ModFlag.Spell", 0])
        candidate = load("local mod = ...\nreturn {" + _PROPOSAL + "}", "proposal", None)
        good, = _modifiers(plain(candidate))
        self.assertEqual(good, dict(field="Damage", constructor="mod", operation="INC",
                                    flags="ModFlag.Spell", keywordFlags=0,
                                    tags=[dict(type="PerStat", stat="Int", div=10)]))
        # Exercise only PoB's PerStat branch, with a known stat and input.
        lines = (SRC / "Classes/ModStore.lua").read_text("utf-8-sig").splitlines()
        self.assertIn('elseif tag.type == "PerStat"', lines[604])
        self.assertIn('elseif tag.type == "PercentStat"', lines[653])
        scale = lua.eval("""function(tag, input, value)
            local m_floor = math.floor
            local function getActor() end
            local function GetStat(_, k) assert(k == "Int") return input end
        """ + "\n".join(lines[605:653]) + "\nreturn value end")
        tag = lua.table_from(good["tags"][0])
        self.assertEqual([scale(tag, n, 3) for n in (9, 10, 19, 20)], [0, 3, 3, 6])
