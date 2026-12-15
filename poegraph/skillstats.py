"""Index PoB's raw stat identifiers on effects granted by Gems.lua.

An indexed value can be an input to interpolation. Missing entries, flags and
local overrides are preserved as declarations, never as calculated modifiers.
"""
import re
from pathlib import Path

from .luautil import plain
from .mechanics import add_base_rule


# The regular skills importer stubs out these constructors. Capture their
# arguments as data here, retaining Lua argument numbers even across nils.
# No calculator callback, file access or module loader is exposed to the chunk.
_DECLARATIONS = """
function(text, source, effects)
    local function symbol(prefix)
        return setmetatable({}, {__index = function(_, k) return prefix .. "." .. k end})
    end
    local function capture(name)
        return function(...)
            return {call = name, args = {...}, argc = select("#", ...)}
        end
    end
    local env = {
        ModFlag = symbol("ModFlag"), KeywordFlag = symbol("KeywordFlag"),
        SkillType = symbol("SkillType"), bit = {bor = capture("bit.bor")},
        OR64 = capture("OR64"),
    }
    local chunk = setfenv(assert(loadstring(text, "@" .. source)), env)
    local mod, flag, skill = capture("mod"), capture("flag"), capture("skill")
    if effects then
        local init = chunk(effects, mod, flag, skill)
        if type(init) == "function" then init(effects, mod, flag, skill) end
    else
        local init = chunk(mod, flag, skill)
        if type(init) == "function" then return init(mod, flag, skill) end
        return init
    end
end
"""

_KEY = re.compile(r'''^(?:\s*skills)?\[(["'])(.+?)\1\]\s*=\s*\{''')


def _read(load, path, effects=None):
    source = "Data/" + ("Skills/" if effects is not None else "") + path.name
    text = path.read_text("utf-8-sig")
    # The last assignment wins for duplicate keys, as in the Lua tables.
    lines = {m[2]: f"{source}:{n}" for n, line in enumerate(text.splitlines(), 1)
             if (m := _KEY.match(line.removeprefix("}")))}
    return load(text, source, effects), lines


def _items(table):
    return table.items() if table is not None else ()


def _indexed_stat(levels, column):
    values, interpolation = {}, {}
    for level, row in levels.items():
        if row[column] is not None:
            values[str(level)] = row[column]
        codes = row.statInterpolation
        if codes is not None and codes[column] is not None:
            interpolation[str(level)] = codes[column]
    return {"rawByLevel": values, "statInterpolation": interpolation}


def import_skillstats(g, data: Path, lua):
    """Follow GRANTS_SKILL to the effect, keeping each stat set independent."""
    load = lua.eval(_DECLARATIONS)
    seen = set()

    def stat(key):
        if key not in seen:
            g.node("stat:" + key, "stat", key, {}, "PoB:stat-id")
            seen.add(key)
        return "stat:" + key

    # Modules/Data.lua uses the shared map as a fallback. A local map can
    # replace it entirely, even with an empty (e.g. display-only) entry.
    shared, lines = _read(load, data / "SkillStatMap.lua")
    for key, mapping in shared.items():
        target = "skill_stat_map:" + key
        g.node(target, "skill_stat_map", key, {"declaration": plain(mapping)}, lines[key])
        g.edge(stat(key), "HAS_SKILL_STAT_MAP", target, source=lines[key])

    effects, sources = lua.table(), {}
    for path in sorted((data / "Skills").glob("*.lua")):
        if path.name != "SkillAssets.lua":
            _, lines = _read(load, path, effects)
            sources.update(lines)
    if not sources:
        raise ValueError(f"No PoB skill definitions in {data / 'Skills'}")

    for key, effect in effects.items():
        node, source = "skill:" + key, sources[key]
        for field, rel in (("qualityStats", "HAS_QUALITY_STAT"),
                           ("altQualityStats", "HAS_ALT_QUALITY_STAT")):
            for index, row in _items(effect[field]):
                g.edge(node, rel, stat(row[1]),
                       {"index": index, "value": row[2], "indices": plain(row[3]) or []}, source)

        for number, group in _items(effect.statSets):
            context = {"statSet": number, "label": group.label}
            for index, call in _items(group.baseMods):
                add_base_rule(g, node, source, context, index, plain(call))
            for index, row in _items(group.constantStats):
                g.edge(node, "HAS_CONSTANT_STAT", stat(row[1]),
                       {**context, "index": index, "value": row[2]}, source)
            # CalcTools.buildSkillInstanceStats joins stats[i] to levels[L][i].
            # Do not infer defaults when only the stat ID is present.
            for index, name in _items(group.stats):
                g.edge(node, "HAS_INDEXED_STAT", stat(name),
                       {**context, "index": index, **_indexed_stat(group.levels, index)}, source)
            for index, name in _items(group.notMinionStat):
                g.edge(node, "NOT_MINION_STAT", stat(name), {**context, "index": index}, source)
            for name, mapping in _items(group.statMap):
                g.edge(node, "DECLARES_STAT_MAP", stat(name),
                       {**context, "declaration": plain(mapping)}, source)
