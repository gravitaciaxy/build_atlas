"""Independent checks against the Lua implementations in each pinned release."""
from collections import Counter
import json
from pathlib import Path
import tempfile
import unittest

from poegraph.luautil import plain, runtime
from poegraph.mechanics import audit_mechanics, import_mechanics, inspect_mechanics
from poegraph.mechanics_query import input_stats, match_types, support_checks
from poegraph.skills import import_skills
from poegraph.skillstats import import_skillstats
from poegraph.store import Graph, ROOT, connect


class MechanicsTests(unittest.TestCase):
    def test_expression_stack_and_guards(self):
        expr = ["Condition", "Self", "NOT", "AND", "Proxy"]
        self.assertTrue(match_types(expr, {"Condition"}))
        self.assertFalse(match_types(expr, {"Condition", "Self"}))
        self.assertTrue(match_types(expr, {"Condition", "Self", "Proxy"}))
        self.assertTrue(match_types(["A", "B", "OR"], {"B"}))
        self.assertFalse(match_types([], {"A"}))
        for bad in (["AND"], ["A", "OR"], ["NOT"]):
            with self.assertRaises(ValueError):
                match_types(bad, set())

    def test_player_minion_and_support_chain(self):
        active = dict(skillTypes={"Spell": True}, minionSkillTypes={"Strike": True})
        def support(**changes):
            return {**dict(support=True, name="Test", requireSkillTypes=["Strike"],
                           excludeSkillTypes=["Strike"], addSkillTypes=[]), **changes}
        def check(p, **context):
            return support_checks(active, [("s", p)], **context)[1][0]["compatible"]
        # Exclusions use the active types only. Requirements can use both.
        self.assertTrue(check(support()))
        self.assertFalse(check(support(ignoreMinionTypes=True)))
        self.assertFalse(check(support(isTrigger=True), player=False))
        self.assertFalse(check(support(supportGemsOnly=True), gem=False))
        _, results = support_checks(active, [
            ("first", support(requireSkillTypes=["Triggered"])),
            ("second", support(addSkillTypes=["Triggered"])),
            ("third", support(excludeSkillTypes=["Triggered"]))])
        self.assertEqual([x["compatible"] for x in results], [True, True, False])
        active["cannotBeSupported"] = True
        self.assertFalse(check(support()))

    def test_unknown_interpolation_and_negative_quality(self):
        group = dict(stats=["x", "y"], levels=[{"1": 123, "statInterpolation": [2]}])
        result = input_stats(dict(qualityStats=[["z", -0.55]]), group, 1, 3)
        self.assertEqual(result, {"x": None, "y": 1, "z": -1})

    def test_empty_local_entry_masks_shared_and_partial_cache_keeps_actor(self):
        g = Graph()
        g.node("stat:X", "stat", "X", source="fixture")
        g.node("skill:A", "skill", "A", {"statSets": [
            {"label": "One", "stats": ["X"]}, {"label": "Two", "stats": ["X"]}]}, "fixture")
        g.node("skill_stat_map:X", "skill_stat_map", "X",
               {"declaration": [{"call": "flag", "argc": 1, "args": ["CanCrit"]}]}, "fixture")
        g.edge("skill:A", "DECLARES_STAT_MAP", "stat:X",
               {"declaration": {}, "statSet": 1}, "fixture")
        g.node("line:T", "stat_line", "line", source="fixture")
        g.node("pob_stat:DamageGainAsCold", "pob_stat", "DamageGainAsCold", source="PoB:engine-stat")
        g.edge("line:T", "CACHE_PARSES_AS", "pob_stat:DamageGainAsCold", {
            "position": 1, "partial": True, "expression": {"name": "DamageGainAsCold", "type": "BASE",
            "1": {"type": "ActorCondition", "actor": "enemy", "var": "Frozen", "neg": True}}}, "fixture")
        import_mechanics(g)
        rows = {json.loads(p)["statSet"]: json.loads(g.nodes[d].props)
                for s, r, d, p in g.edges if s == "skill:A" and r == "HAS_MECHANIC"}
        self.assertEqual(rows[1]["modifiers"], [])
        self.assertEqual(rows[2]["modifiers"][0]["field"], "CanCrit")
        key = "mechanic_rule:cache:line:T:1"
        self.assertTrue(json.loads(g.nodes[key].props)["partial"])
        self.assertIn("GAINS_AS", {r for s, r, _, _ in g.edges if s == key})
        self.assertNotIn("CONVERTS_TO", {r for s, r, _, _ in g.edges if s == key})
        target, = [d for s, r, d, _ in g.edges if s == key and r == "EXCLUDES_CONDITION"]
        self.assertEqual(json.loads(g.nodes[target].props)["actor"], "enemy")


def oracle(data):
    """Use numeric SkillType directly from Global.lua and the original Lua functions."""
    lua = runtime()
    modules = data.parent / "Modules"
    text = (data / "Global.lua").read_text("utf-8-sig")
    literal = text.split("SkillType = {", 1)[1].split("\n}", 1)[0]
    active = (modules / "CalcActiveSkill.lua").read_text("utf-8-sig")
    start = active.index("function calcs.createActiveSkill(")
    end = active.index("\nlocal function getSourceGemPropertyInfo", start)
    # Only the pinned data tables and isolated pure calculation helpers.
    setup = lua.eval("""
    function(types, constants, calc, creation)
        local function noop() return nil end
        local env = {
            SkillType = setfenv(assert(loadstring(types)), {})(),
            data = setfenv(assert(loadstring(constants)), {})(),
            ModFlag = {}, KeywordFlag = {}, bit = {bor=noop}, calcs = {},
            pairs=pairs, ipairs=ipairs, math=math, table=table,
            round=function(v) return math.floor(v+0.5) end,
            copyTable=function(t)
                local out = {}
                for k,v in pairs(t) do out[k]=v end
                return out
            end
        }
        local function run(code) return setfenv(assert(loadstring(code)),env)() end
        run(calc)
        run("local t_insert=table.insert\\n" .. creation)
        local skills = {}
        local function loadSkill(text) run(text)(skills,noop,noop,noop) end
        local function compare(id, keys)
            local effect = skills[id]
            effect.statSets=effect.statSets or {}
            effect.modSource="Skill:" .. id
            local actor={enemy={}}
            actor.enemy.player=actor
            local active={grantedEffect=effect,gemData={},statSet={index=1}}
            local out={}
            for i,key in ipairs(keys) do
                local support={grantedEffect=skills[key]}
                local skill=env.calcs.createActiveSkill(active,{support},{},actor)
                out[i]=#skill.effectList==2
            end
            return out
        end
        local function stats(id,pos,level,q,alt)
            local effect=skills[id]
            return env.calcLib.buildSkillInstanceStats({level=level,quality=q},
                effect,effect.statSets[pos],alt)
        end
        return loadSkill,compare,stats
    end
    """)
    load, compare, stats = setup("return {" + literal + "\n}",
                                 (data / "Misc.lua").read_text("utf-8-sig"),
                                 (modules / "CalcTools.lua").read_text("utf-8-sig"),
                                 active[start:end])
    for path in sorted((data / "Skills").glob("*.lua")):
        if path.name != "SkillAssets.lua":
            load(path.read_text("utf-8-sig"))
    return lua, compare, stats


def compare_lua(data, graph, *, exhaustive=False):
    """Verify all definitions. Full matrix also covers every active/support pair."""
    lua, compare, stats = oracle(data)
    kinds = {key: json.loads(n.props) for key, n in graph.nodes.items() if n.kind == "skill"}
    aliases = {n.name: json.loads(n.props)["aliases"]
               for n in graph.nodes.values() if n.kind == "skill_type"}
    supports = [(key, p) for key, p in kinds.items() if p.get("support")]
    keys = lua.table_from([key[6:] for key, _ in supports])
    totals = Counter()
    for key, p in kinds.items():
        name = key[6:]
        if not p.get("support") and (exhaustive or name in (
                "ArcPlayer", "SkeletalSniperPlayer", "LightningArrowPlayer", "CyclonePlayer")):
            expected = compare(name, keys)
            for i, support in enumerate(supports, 1):
                actual = support_checks(p, [support], aliases)[1][0]["compatible"]
                if actual != expected[i]:
                    raise AssertionError((name, support[0], actual, expected[i]))
                totals["pairs"] += 1
        levels = p["levels"]
        levels = range(1, len(levels) + 1) if isinstance(levels, list) else sorted(map(int, levels))
        for index, group in enumerate(p.get("statSets", []), 1):
            for level in (levels if exhaustive else [levels[0]]):
                for quality, alt in ((0, False), (17, True)):
                    expected = plain(stats(name, index, level, quality, alt))
                    actual = input_stats(p, group, level, quality, alt)
                    if actual != expected:
                        raise AssertionError((name, index, level, quality, alt, actual, expected))
                    totals["sets"] += 1
                    totals["values"] += len(actual)
    return dict(totals)


class SourceTests(unittest.TestCase):
    def check_release(self, folder, count):
        data = ROOT / ".cache" / folder / "src/Data"
        if not (data / "Gems.lua").is_file():
            self.skipTest("Needs pinned PoB checkout")
        graph = Graph()
        import_skills(graph, data, runtime())
        import_skillstats(graph, data, runtime())
        import_mechanics(graph)
        verified = compare_lua(data, graph)
        self.assertGreater(verified["pairs"], 1000)
        self.assertGreater(verified["sets"], 2500)
        self.assertEqual(sum(key.startswith("mechanic_rule:base:") for key in graph.nodes), count)
        with tempfile.TemporaryDirectory() as tmp:
            db = connect(Path(tmp) / "calc.sqlite")
            try:
                sid = graph.save(db, folder, folder, folder)
                seen = {}
                def check(code, group, title, keys, confirmed):
                    seen[code] = set(keys) - confirmed
                audit_mechanics(db, sid, check)
                self.assertEqual(seen["base_mods"], set())
                self.assertEqual(seen["rule_args"], {"mechanic_rule:shared:spell_damage_+%_per_10_int"})
                arc = inspect_mechanics(db, sid, "gem:Metadata/Items/Gems/SkillGemArc",
                                        "skill:SupportMetaCastOnCritPlayer,skill:SupportAncestralAidPlayer",
                                        level=20, quality=20)
                self.assertEqual([r["compatible"] for r in arc["checks"]], [True, False])
                self.assertIn("Triggered", arc["types"])
                self.assertTrue(any("Condition · ArcLightningInfused" in r["conditions"]
                                    for r in arc["rules"] if r["origin"] == "local"))
                bow = inspect_mechanics(db, sid, "skill:LightningArrowPlayer")
                self.assertTrue(any("Physical → Lightning" in r["conversions"] and r["input"] == 80
                                    for r in bow["rules"]))
                for args in ({"level": 99}, {"quality": -10}, {"supports": "skill:ArcPlayer"}):
                    with self.assertRaises(ValueError):
                        inspect_mechanics(db, sid, "skill:ArcPlayer", **args)
            finally:
                db.close()

    def test_current(self):
        self.check_release("pob", 120)

    def test_previous(self):
        self.check_release("pob-0.24", 111)

    def test_interim(self):
        self.check_release("pob-0.25", 117)


def exhaustive_checks():
    from poegraph.build import PREVIOUS, INTERIM, CURRENT
    results = {}
    for release in (PREVIOUS, INTERIM, CURRENT):
        data = release.checkout / "src/Data"
        graph = Graph()
        import_skills(graph, data, runtime())
        totals = compare_lua(data, graph, exhaustive=True)
        if not all(totals.get(k, 0) for k in ("pairs", "values", "sets")):
            raise AssertionError(f"{release.pob} No data to compare")
        results[release.pob] = totals
        print(release.pob, totals, flush=True)
    return results


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--full"]:
        exhaustive_checks()
    else:
        unittest.main()
