"""PoB 0.1–0.4 world data. These Lua chunks populate their first argument.

The early archive has no world-area table and its spectre list is comments.
Bosses.lua contains legacy calculator presets, not area encounters.
"""
from collections import defaultdict
import json
import re

from .catalog import _level_tables
from .luautil import plain


_LOAD = """
function(text, source)
    local rows = {}
    local function mod(name, kind, value, flags, keywordFlags, ...)
        return {name=name, type=kind, value=value, flags=flags or 0,
                keywordFlags=keywordFlags or 0, ...}
    end
    local function flag(name, ...) return mod(name, "FLAG", true, 0, 0, ...) end
    local chunk = assert(loadstring(text, '@' .. source))
    setfenv(chunk, {})(rows, mod, flag)
    return rows
end
"""


def _read(data, lua, name):
    text = (data / name).read_text(encoding="utf-8-sig")
    rows = plain(lua.eval(_LOAD)(text, "Data/" + name))
    definitions = defaultdict(list)
    for line, raw in enumerate(text.splitlines(), 1):
        if match := re.match(r'^\s*(?:worldAreas|minions)\["([^"]+)"\]\s*=', raw):
            definitions[match[1]].append(line)
    for key, lines in definitions.items():
        if len(lines) > 1:
            rows[key]["overwrittenDefinitionLines"] = lines[:-1]
    return rows


def _areas(g, areas):
    source = "Data/WorldAreas.lua"
    spawns = defaultdict(list)
    for code, area in sorted(areas.items()):
        key = "world_area:" + code
        for field, kind, rel in (("tags", "area_tag", "HAS_AREA_TAG"),
                                 ("monsterVarieties", "monster_name", "LISTS_MONSTER"),
                                 ("bossVarieties", "boss_name", "LISTS_BOSS")):
            # A missing boss list is different from an explicitly empty one.
            if area.get(field) == {}:
                area[field] = []
            for name in area.get(field, ()):
                dst = kind + ":" + name
                g.node(dst, kind, name, source=source)
                g.edge(key, rel, dst, source=source)
        g.node(key, "world_area", area["name"], area, source)
        for name in area.get("monsterVarieties", ()):
            spawns[area["name"], name].append(key)
    return spawns


def _creatures(g, rows, kind, source, spawns):
    for code, row in sorted(rows.items()):
        key = kind + ":" + code
        for field in ("skillList", "spawnLocation", "monsterTags", "modList"):
            if row.get(field) == {}:
                row[field] = []
        if kind == "spectre":
            name = "monster_name:" + row["name"]
            if name in g.nodes:
                g.edge(key, "HAS_MONSTER_NAME", name, source=source)
            for label in sorted(set(row.get("spawnLocation", ()))):
                ids = spawns[label, row["name"]]
                if len(ids) == 1:
                    g.edge(key, "SPAWNS_IN", ids[0], source=source)
                elif ids:
                    row.setdefault("ambiguousSpawnLocations", {})[label] = [
                        i.removeprefix("world_area:") for i in ids]
                else:
                    row.setdefault("unresolvedSpawnLocations", []).append(label)
        for effect in sorted(set(row.get("skillList", ()))):
            dst = "skill:" + effect
            if dst in g.nodes and g.nodes[dst].kind == "skill":
                g.edge(key, "USES_SKILL", dst, source=source)
            else:
                row.setdefault("unresolvedSkills", []).append(effect)
        for tag in row.get("monsterTags", ()):
            dst = "monster_tag:" + tag
            if dst not in g.nodes:
                g.node(dst, "monster_tag", tag, source=source)
            g.edge(key, "HAS_MONSTER_TAG", dst, source=source)
        g.node(key, kind, row["name"], row, source)


def import_archive_world(g, data, lua):
    """Run after the same revision's skills, with no present-day enrichment."""
    areas = _read(data, lua, "WorldAreas.lua") if (data / "WorldAreas.lua").is_file() else {}
    spawns = _areas(g, areas)
    _creatures(g, _read(data, lua, "Spectres.lua"), "spectre", "Data/Spectres.lua", spawns)
    _creatures(g, _read(data, lua, "Minions.lua"), "minion", "Data/Minions.lua", spawns)
    _level_tables(g, _read(data, lua, "Misc.lua"))
    for key, node in g.nodes.items():
        if node.kind == "skill":
            for member in json.loads(node.props).get("minionList", []):
                dst = "minion:" + member
                if dst in g.nodes:
                    g.edge(key, "SUMMONS", dst, source=node.source)
