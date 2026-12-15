"""Compare the read-only review with the pinned Lua input, display and merge paths."""
from collections import defaultdict
from functools import lru_cache
import json
from pathlib import Path
import unittest

from poegraph import mechanic_review as review
from poegraph.build import CURRENT
from poegraph.luautil import plain, runtime
from poegraph.mechanic_descriptions import render
from poegraph.mechanic_inputs import _comparison, _external_set
from poegraph.store import DB, connect, latest
from tests.test_mechanics import oracle


SRC = CURRENT.checkout / "src"


def _read(name):
    return (SRC / name).read_text("utf-8-sig")


def _describer(lua):
    @lru_cache(maxsize=32)
    def source(name):
        if name.startswith("Data/StatDescriptions/") and ".." not in Path(name).parts and (SRC / name).is_file():
            return _read(name)

    setup = lua.eval("""
    function(module, source, common)
        local env = {
            table=table, string=string, math=math, type=type, tonumber=tonumber, pairs=pairs, ipairs=ipairs,
            io={open=function(path) if source(path) then return {close=function() end} end end},
            copyTable=function(t) local result={} for k,v in pairs(t) do result[k]=v end return result end,
            LoadModule=function(path) return setfenv(assert(loadstring(source(path..".lua"))),{})() end,
            ConPrintf=function() end,
        }
        setfenv(assert(loadstring("local m_floor=math.floor\\n"..common)),env)()
        return setfenv(assert(loadstring(module)), env)()
    end
    """)
    common = _read("Modules/Common.lua").splitlines()
    return setup(_read("Modules/StatDescriber.lua"), source, "\n".join(common[731:751]))


def _merger():
    """Run the actual Lua merger on local maps, observing only the requested global field."""
    lua = runtime()
    setup = lua.eval("""
    function(constructors, constants, calc, merge)
        local function noop() return 0 end
        local token = setmetatable({}, {__index = function(t,k) return k end})
        local skills, env = {}, {
            data = setfenv(assert(loadstring(constants)), {})(),
            ModFlag=token, KeywordFlag=token, SkillType=token, bit={bor=noop}, calcs={},
            OR64=noop, pairs=pairs, ipairs=ipairs, math=math, table=table, type=type, string=string,
            round=function(v) return math.floor(v+0.5) end,
            copyTable=function(t) local out={} for k,v in pairs(t) do out[k]=v end return out end,
            isValueInArray=function(t,x) for _,v in ipairs(t) do if v==x then return true end end end,
        }
        local function run(code) return setfenv(assert(loadstring(code)),env)() end
        run(calc)
        run(merge)
        local mod,flag,skill=run(constructors.."\\nreturn makeSkillMod,makeFlagMod,makeSkillDataMod")
        local function loadSkill(text) run(text)(skills,mod,flag,skill) end
        local function sample(key,number,level,quality,alt,field)
            local effect=skills[key]
            effect.id=key
            for _,group in ipairs(effect.statSets) do group.statMap=group.statMap or {} end
            local mods={AddList=function()end, Sum=noop, AddMod=function(self,m)
                if m.name==field then self.result=m.value end
            end}
            env.calcs.mergeSkillInstanceMods({useAltGemQualityStats=alt},mods,
                {level=level, quality=quality,grantedEffect=effect},effect.statSets[number])
            return mods.result
        end
        return loadSkill,sample
    end
    """)
    active = _read("Modules/CalcActiveSkill.lua")
    load, sample = setup("\n".join(_read("Modules/Data.lua").splitlines()[57:73]),
                         _read("Data/Misc.lua"), _read("Modules/CalcTools.lua"),
                         active[active.index("local mergeLevelCache"):active.index("-- A saved stat set")])
    for attr in ("str", "dex", "int"):
        load(_read(f"Data/Skills/act_{attr}.lua"))
    return sample


class InputGuards(unittest.TestCase):
    def test_incomplete_or_ambiguous_evidence_is_not_a_match(self):
        row = dict(name="x", statSet=1, label="Explosion", input=dict(qualityStats=[], altQualityStats=[]))
        groups = [dict(label=["Hidden", "Hidden"]), dict(label=["Boom", "Explosion"])]
        self.assertEqual(_external_set(row, groups)[0], 2)
        self.assertEqual(_external_set(row, groups + [groups[1]]), (None, None))
        table = dict(static=dict(stats=[dict(id="x", type="additional")]),
                     per_level={"1": dict(stats=[dict(value=8)])})
        result = _comparison(row, table, 1, {1: 8, 2: 9})
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["missing"], [2])
        table["static"]["stats"].append(dict(id="x", value=8))
        self.assertEqual(_comparison(row, table, 1, {1: 8})["status"], "unavailable")

    def test_unknown_formatter_and_out_of_range_are_not_displayed(self):
        rule = {"text": "{0} seconds", "1": {"k": "unknown", "v": 1}, "limit": [[0, 100]]}
        self.assertIsNone(render([rule], [99]))
        rule["1"]["k"] = "milliseconds_to_seconds_2dp_if_required"
        self.assertIsNone(render([rule], [101]))
        self.assertEqual(render([rule], [99]), "0.1 seconds")


@unittest.skipUnless(DB.is_file() and (SRC / "Modules/StatDescriber.lua").is_file(),
                     "Requires the current graph and pinned PoB source")
class MechanicInputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = connect(readonly=True)
        cls.addClassCleanup(cls.db.close)
        cls.sid = latest(cls.db, CURRENT.game)["sid"]

    def page(self, key="", offset=0, **options):
        return review.mechanic_review(self.db, self.sid, key=key, offset=offset, limit=100, **options)

    def test_summary_is_separate_from_graph_coverage(self):
        result = self.page()
        self.assertEqual(result["counts"]["missing"], 9764)
        self.assertEqual(result["missingEvidence"], {
            "values": 9764, "corroborated": 9686, "conflicts": 1, "described": 2266,
            "inherited": 0, "contextFlags": 701, "implicit": 4911, "unknown": 7498,
            "reference": 419, "handled": 0, "overrides": 0, "displayOnly": 0})
        for key, count in result["evidence"].items():
            page = self.page(key)
            self.assertEqual(page["matched"], count)
            self.assertTrue(all(key in row["evidence"] for row in page["rows"]))

    def test_all_samples_levels_source_ids_and_descriptions_against_lua(self):
        lua, _, stats = oracle(SRC / "Data")
        describe = _describer(lua)
        files, parts = {}, defaultdict(list)
        for offset in range(0, self.page()["total"], 100):
            for row in self.page(offset=offset)["rows"]:
                if row["effect"]:
                    parts[row["effect"], row["statSet"]].append(row)
                    path, line = row["inputSource"].split("/src/")[1].split("#L")
                    if path not in files:
                        files[path] = _read(path).splitlines()
                    self.assertIn('"' + row["name"] + '"', files[path][int(line) - 1])
                    self.assertTrue(row["formulaSource"].endswith("CalcTools.lua#L161-L231"))
        samples, checked, rendered = 0, 0, 0
        for (effect, number), rows in parts.items():
            raw, = self.db.execute("SELECT props FROM nodes WHERE sid=? AND id=?", (self.sid, effect)).fetchone()
            scope = json.loads(raw)["statSets"][number - 1].get("statDescriptionScope")
            levels = {}
            for row in rows:
                name = row["name"]
                pt = row["input"]["sample"]
                values = stats(effect[6:], number, pt["level"], pt["quality"], pt["alt"])
                self.assertEqual(values[name], pt["value"], (effect, number, name))
                samples += 1
                for start, end, value in row["input"]["levels"]:
                    for level in range(start, end + 1):
                        if level not in levels:
                            levels[level] = stats(effect[6:], number, level, 0, False)
                        self.assertEqual(value, levels[level][name], (effect, number, name, level))
                        checked += 1
                if row.get("meaningFrom") == "PoB":
                    lines, _ = describe(values, scope, bool(pt["quality"]))
                    self.assertIn(row["meaning"], "\n".join(plain(lines)), (effect, number, name))
                    rendered += 1
        self.assertEqual((samples, checked, rendered), (10177, 312037, 2475))

    def test_sibling_global_modifiers_and_quality_gates_against_lua(self):
        collect = _merger()
        rows = self.page("inherited")["rows"]
        self.assertEqual(len(rows), 6)
        for row in rows:
            point, mod = row["input"]["sample"], row["inherited"]
            self.assertEqual(row["otherEffect"], row["effect"])
            self.assertNotEqual(row["statSet"], mod["statSet"])
            self.assertIsNone(row["rule"])
            args = row["effect"][6:], row["statSet"], point["level"]
            self.assertEqual(collect(*args, point["quality"], point["alt"], mod["field"]), mod["value"])
            if point["alt"]:
                self.assertIsNone(collect(*args, point["quality"], False, mod["field"]))
        non_global, = self.page("detonating_arrow_all_damage_%_to_gain_as_fire_per_stage")["rows"]
        self.assertNotIn("inherited", non_global)
        self.assertIsNone(collect("DetonatingArrowPlayer", 2, 1, 0, False, "DamageGainAsFire"))

    def test_cross_source_disagreement_is_preserved(self):
        row, = self.page("conflicts")["rows"]
        self.assertEqual((row["effect"], row["statSet"]), ("skill:FireRuneFireDjinn", 3))
        self.assertEqual(row["input"]["levels"], [[1, 1, 700], [2, 2, 510]])
        self.assertEqual(row["external"]["static"], 700)
        self.assertNotIn("levels", row["external"])
        self.assertEqual(row["external"]["conflicts"], [2])
        self.assertNotIn("corroborated", row["evidence"])
        self.assertIn("510", row["valueText"])
        self.assertIn("700", row["valueText"])

    def test_empty_tables_have_four_distinct_explanations(self):
        display = self.page("displayOnly")
        self.assertEqual(display["matched"], 192)
        self.assertTrue(all(r["handlerSource"] == r["proof"] for r in display["rows"]))
        overrides = self.page("overrides")["rows"]
        self.assertEqual(len(overrides), 9)
        self.assertTrue(all(r["handlerSource"].endswith("SkillStatMap.lua#L145-L147") for r in overrides))
        handled = self.page("handled")["rows"]
        values = {r["effectName"]: r["handlerValue"] for r in handled if r["handler"] == "cooldown"}
        self.assertEqual(values, {"Excise": 8, "Execrate": 8, "Expanse": 8, "Hourglass": 10})
        targets = {r["effectName"]: r["handlerEffect"] for r in handled if r["handler"] == "barbs"}
        self.assertEqual(targets, {"Barbs I": "skill:TriggeredBarbsPlayer", "Barbs II": "skill:TriggeredBarbsPlayerTwo",
                                   "Barbs III": "skill:TriggeredBarbsPlayerThree"})

    def test_multi_input_text_needs_both_values_and_cross_scope_examples_stay_unverified(self):
        waves = self.page("blood_slash_nova")["rows"]
        nova = next(r for r in waves if r["effect"] == "skill:PerforatePlayer")
        self.assertEqual(nova["meaningFrom"], "RePoE")
        self.assertEqual(nova["meaningStats"], ["blood_slash_nova", "blood_slash_number_of_waves"])
        self.assertIn("5", nova["meaning"])
        example = self.page("reference")["rows"]
        self.assertTrue(all("unknown" in r["evidence"] and "meaning" not in r for r in example))
        self.assertTrue(all(r["referenceSource"] and r["referenceScope"] for r in example))

    def test_hidden_sets_and_context_flags_do_not_imply_rules(self):
        rows = self.page("skill:PerforatePlayer")["rows"]
        drill = [r for r in rows if r["label"] == "Drill" and "corroborated" in r["evidence"]]
        self.assertTrue(drill)
        self.assertTrue(all(r["statSet"] == 2 and r["external"]["set"] == 4 for r in drill))
        spark = self.page("skill:SparkPlayer")["rows"]
        row = next(r for r in spark if r["name"] == "base_is_projectile")
        self.assertEqual(row["contextFlag"], "projectile")
        self.assertEqual(row["input"]["levels"], [[1, 40, 1]])
        self.assertIn("implicit", row["evidence"])
        self.assertIn("unknown", row["evidence"])
        self.assertIsNone(row["rule"])
        localized = self.page("skill:SparkPlayer", in_english=True)["rows"]
        self.assertNotEqual(next(r for r in localized if r["name"] == row["name"])["valueText"], row["valueText"])
