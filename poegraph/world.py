"""PoB2 world areas and spectres, preserving the distinction between names and IDs.

Bosses.lua and BossSkills.lua contain legacy calculator presets, not the PoE2
encounters. Only the boss names explicitly listed in WorldAreas.lua are used.
"""
from collections import defaultdict
from pathlib import Path
import re

from .luautil import plain


_WORLD = "Data/WorldAreas.lua"
_SPECTRES = "Data/Spectres.lua"
_LOAD = """
function(text, source, world)
    local chunk = assert(loadstring(text, '@' .. source))
    local populate = setfenv(chunk, {})()
    if world then
        local areas = {}
        populate(areas)
        return areas
    end
    local function mod(name, kind, value, flags, keywordFlags, ...)
        return {name=name, type=kind, value=value, flags=flags or 0,
                keywordFlags=keywordFlags or 0, ...}
    end
    local function flag(name, ...) return mod(name, "FLAG", true, 0, 0, ...) end
    return populate(mod, flag)
end
"""


def _read(data, lua, source):
    text = (data / Path(source).name).read_text(encoding="utf-8-sig")
    rows = plain(lua.eval(_LOAD)(text, source, source == _WORLD))
    definitions = defaultdict(list)
    for line, raw in enumerate(text.splitlines(), 1):
        if match := re.match(r'^\s*(?:worldAreas|minions)\["([^"]+)"\]\s*=', raw):
            definitions[match[1]].append(line)
    for key, lines in definitions.items():
        if len(lines) > 1:
            # Lua uses the final assignment. Retain the locations of shadowed rows.
            rows[key]["overwrittenDefinitionLines"] = lines[:-1]
    return rows


def _campaign_links(g, areas):
    objectives = defaultdict(list)
    for src, rel, dst, _ in g.edges:
        if rel == "HAS_OBJECTIVE" and g.nodes[dst].kind == "boss":
            objectives[src].append(dst)
    by_name = defaultdict(list)
    for key, area in areas.items():
        if not area["isMap"] and not area["isHideout"]:
            by_name[f"act:{area['act']}:{area['baseName']}"].append(key)
    for campaign_id, ids in by_name.items():
        if len(ids) != 1:
            for key in ids:
                areas[key]["sameActAndBaseName"] = sorted(set(ids) - {key})
            continue
        if campaign_id not in g.nodes or g.nodes[campaign_id].kind != "area":
            continue
        key, = ids
        g.edge(campaign_id, "MATCHES_WORLD_AREA", "world_area:" + key, source=_WORLD)
        for objective in objectives[campaign_id]:
            names = [name for name in areas[key].get("bossVarieties", ())
                     if name.casefold() == g.nodes[objective].name.casefold()]
            if len(names) == 1:
                g.edge(objective, "MATCHES_BOSS_NAME", "boss_name:" + names[0],
                       {"area": key}, _WORLD)


def import_world(g, data: Path, lua):
    """Join after skills and any campaign objectives for the same revision."""
    areas = _read(data, lua, _WORLD)
    _campaign_links(g, areas)
    spawn_index = defaultdict(list)
    for key, area in sorted(areas.items()):
        node = "world_area:" + key
        for field, kind, rel in (
            ("tags", "area_tag", "HAS_AREA_TAG"),
            ("monsterVarieties", "monster_name", "LISTS_MONSTER"),
            ("bossVarieties", "boss_name", "LISTS_BOSS"),
        ):
            if area.get(field) == {}:
                area[field] = []
            for name in area.get(field, ()):
                target = f"{kind}:{name}"
                g.node(target, kind, name, source=_WORLD)
                g.edge(node, rel, target, source=_WORLD)
        g.node(node, "world_area", area["name"], area, _WORLD)
        for monster in area["monsterVarieties"]:
            spawn_index[area["name"], monster].append(key)

    for key, spectre in sorted(_read(data, lua, _SPECTRES).items()):
        node = "spectre:" + key
        for field in ("skillList", "spawnLocation", "monsterTags", "modList"):
            if spectre[field] == {}:
                spectre[field] = []
        # Multiple internal IDs can share the same name. PoB only exports
        # display names in the area list, so this is not a monster identity.
        name_node = "monster_name:" + spectre["name"]
        if name_node in g.nodes:
            g.edge(node, "HAS_MONSTER_NAME", name_node, source=_SPECTRES)
        for location in sorted(set(spectre["spawnLocation"])):
            ids = spawn_index[location, spectre["name"]]
            if len(ids) == 1:
                g.edge(node, "SPAWNS_IN", "world_area:" + ids[0], source=_SPECTRES)
            elif ids:
                spectre.setdefault("ambiguousSpawnLocations", {})[location] = ids
            else:
                # Includes broad hints such as 'Found in Maps'.
                spectre.setdefault("unresolvedSpawnLocations", []).append(location)
        for effect in sorted(set(spectre["skillList"])):
            target = "skill:" + effect
            if target in g.nodes and g.nodes[target].kind == "skill":
                g.edge(node, "USES_SKILL", target, source=_SPECTRES)
            else:
                spectre.setdefault("unresolvedSkills", []).append(effect)
        for tag in spectre["monsterTags"]:
            target = "monster_tag:" + tag
            g.node(target, "monster_tag", tag, source=_SPECTRES)
            g.edge(node, "HAS_MONSTER_TAG", target, source=_SPECTRES)
        g.node(node, "spectre", spectre["name"], spectre, _SPECTRES)
