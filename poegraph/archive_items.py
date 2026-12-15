"""PoB 2 0.1–0.4 equipment sources, before constructor-based base files and game IDs."""
from collections import Counter, defaultdict
from pathlib import Path
import re

from .items import _load, _PREFIX, _stat_lines, _tag
from .luautil import plain
from .skills import read_lua_skills


def _bases(g, data, lua, tags):
    # These chunks write directly into their first argument. Capture every
    # assignment, including variants that Lua would overwrite under one name.
    capture = lua.eval("""
        function(text, source)
            local rows = {}
            local sink = setmetatable({}, {__newindex = function(_, k, v)
                table.insert(rows, {k, v})
            end})
            setfenv(assert(loadstring(text, '@' .. source)), {})(sink)
            return rows
        end
    """)
    rows = []
    for path in sorted((data / "Bases").glob("*.lua")):
        source = "Data/Bases/" + path.name
        for name, props in plain(capture(path.read_text("utf-8-sig"), source)):
            rows.append((name, props, source))
    counts = Counter(name for name, _, _ in rows)
    bases = defaultdict(list)
    types = set()
    for name, props, source in rows:
        key = "base:" + name
        if counts[name] > 1:
            key += ":" + str(len(bases[name]) + 1)
        bases[name].append(key)
        props["name"] = name
        g.node(key, "base", name, props, source)
        item_type = props["type"]
        if item_type not in types:
            g.node("item_type:" + item_type, "item_type", item_type, source=source)
            types.add(item_type)
        g.edge(key, "HAS_TYPE", "item_type:" + item_type, source=source)
        for tag, enabled in sorted(props["tags"].items()):
            if enabled:
                _tag(g, tags, tag, source)
                g.edge(key, "HAS_TAG", "item_tag:" + tag, source=source)
    return bases


def _mods(g, data, lua, tags, module, generated):
    line_ids = defaultdict(list)
    pools = {}
    for pool in ("Item", "ItemExclusive", "Charm", "Flask", "Jewel", "IncursionLimb", "Corrupted", "Veiled"):
        if f'"Data/Mod{pool}"' not in module and f'"Data/Mod{pool}"' not in generated:
            continue
        source = f"Data/Mod{pool}.lua"
        table = _load(lua, data.parent / source)
        if pool in ("ItemExclusive", "Veiled"):
            pools[pool] = table
        for code, props in sorted(plain(table).items()):
            key = "mod:" + ("" if pool in ("Item", "ItemExclusive") else pool + ":") + code
            lines = _stat_lines(props)
            props.update(pool=pool, modId=code)
            for field in ("weightKey", "weightVal", "modTags"):
                if props[field] == {}:
                    props[field] = []
            g.node(key, "mod", " / ".join(lines) or code, props, source)
            rules = zip(props["weightKey"], props["weightVal"], strict=True)
            for index, (tag, weight) in enumerate(rules, 1):
                _tag(g, tags, tag, source)
                g.edge(key, "WEIGHT_FOR_TAG", "item_tag:" + tag, {"position": index, "weight": weight}, source)
            if group := props.get("group"):
                g.node("mod_group:" + group, "mod_group", group, source="PoB:mod-group")
                g.edge(key, "IN_MOD_GROUP", "mod_group:" + group, source=source)
            for tag in props["modTags"]:
                g.node("mod_tag:" + tag, "mod_tag", tag, source="PoB:mod-tag")
                g.edge(key, "HAS_MOD_TAG", "mod_tag:" + tag, source=source)
            # A single numeric hash was available before the labelled trade
            # filters. Do not copy filter names or query options from newer PoB.
            if props.get("tradeHash") is not None:
                trade = str(props["tradeHash"])
                g.node("hash:" + trade, "trade_hash", trade, source="PoB:trade-hash")
                g.edge(key, "HAS_TRADE_HASH", "hash:" + trade, source=source)
            if len(lines) == 1 and pool in ("Item", "ItemExclusive", "Veiled"):
                line_ids[lines[0]].append(key)

    for name, effects in sorted(plain(_load(lua, data / "ModRunes.lua")).items()):
        for effect in effects.values():
            _stat_lines(effect)
            if effect.get("bonded"):
                _stat_lines(effect["bonded"])
        g.node("rune:" + name, "rune", name, {"effects": effects}, "Data/ModRunes.lua")
    return line_ids, pools


def _special(data, lua, module, generated, pools):
    """Run this release's own generators with dependencies from this checkout only."""
    match = re.search(r"^data\.keystones\s*=\s*(\{.*?^\})", module, re.M | re.S)
    if not match:
        raise ValueError("Archived keystone list missing")
    versions = (data.parent / "GameVersions.lua").read_text("utf-8-sig")
    version = lua.eval("""function(code)
        local env = {}
        setfenv(assert(loadstring(code)), env)()
        return env.latestTreeVersion
    end""")(versions)
    tree = _load(lua, data.parent / "TreeData" / version / "tree.lua")
    skills = read_lua_skills(data, lua) if "gemData.grantedEffect" in generated else None
    bootstrap = """
        local exclusive, veiled, tree, latestTreeVersion, keystones, gems, skills = ...
        local data = {uniques = {}, itemMods = {Exclusive = exclusive}, keystones = keystones, gems = gems}
        if skills then
            for _, gem in pairs(gems) do gem.grantedEffect = skills[gem.grantedEffectId] end
        end
        local function LoadModule(path)
            if path == "Data/ModItemExclusive" then return exclusive end
            if path == "Data/ModVeiled" then return veiled end
            if path == "TreeData/" .. latestTreeVersion .. "/tree.lua" then return tree end
            error("Unexpected archive module " .. path)
        end
        local function isValueInArray(items, target)
            for _, item in ipairs(items) do if item == target then return true end end
            return false
        end
    """
    new = (data / "Uniques/Special/New.lua").read_text("utf-8-sig")
    rows, extra = lua.execute(bootstrap + generated + "\n" + new + "\nreturn data.uniques.generated, data.uniques.new",
                              pools["ItemExclusive"], pools.get("Veiled"), tree, version,
                              lua.execute("return " + match[1]), _load(lua, data / "Gems.lua"), skills)
    for file, entries in (("Generated", rows), ("New", extra)):
        for raw in plain(entries):
            yield raw, f"Data/Uniques/Special/{file}.lua"


def _uniques(g, data, lua, bases, line_ids, generated):
    folder = data / "Uniques"
    items = list(generated)
    for path in [*sorted(folder.glob("*.lua")), folder / "Special/race.lua"]:
        for raw in plain(_load(lua, path)):
            items.append((raw, path.relative_to(data.parent).as_posix()))
    counts = Counter(raw.strip().splitlines()[0] for raw, _ in items)
    for raw, source in items:
        name, *lines = raw.strip().splitlines()
        key = "unique:" + name + (":" + lines[0] if counts[name] > 1 else "")
        props = {"lines": lines, "variants": [line[9:] for line in lines if line.startswith("Variant: ")]}
        base_lines, matches = {}, defaultdict(list)
        for i, line in enumerate(lines, 1):
            text = _PREFIX.sub("", line)
            if text in bases:
                base_lines[text] = line[:-len(text)]
            elif line.startswith("Requires Level "):
                props["level"] = int(line.split()[2])
            else:
                for mod in line_ids.get(text, ()):
                    matches[mod].append(i)
        props["baseNames"] = list(base_lines)
        g.node(key, "unique", name, props, source)
        for base_name, condition in base_lines.items():
            candidates = bases[base_name]
            relation = "HAS_VARIANT_BASE" if condition else "HAS_BASE"
            for candidate in candidates:
                g.edge(key, "POSSIBLE_BASE" if len(candidates) > 1 else relation, candidate,
                       {"condition": condition} if condition else {}, source)
        for mod, indexes in matches.items():
            g.edge(key, "POSSIBLE_MOD", mod, {"lines": indexes}, source)


def import_archive_items(g, data: Path, lua):
    """Import early equipment with the same keys as the later item history."""
    module = (data.parent / "Modules/Data.lua").read_text("utf-8-sig")
    generated = (data / "Uniques/Special/Generated.lua").read_text("utf-8-sig")
    types = re.search(r"^local itemTypes\s*=\s*(\{.*?^\})", module, re.M | re.S)
    if not types:
        raise ValueError("Missing PoB itemTypes in Modules/Data.lua")
    for stem in plain(lua.execute("return " + types[1])):
        for folder in ("Bases", "Uniques"):
            path = data / folder / f"{stem}.lua"
            if not path.is_file():
                raise FileNotFoundError(path)
    tags = set()
    bases = _bases(g, data, lua, tags)
    line_ids, pools = _mods(g, data, lua, tags, module, generated)
    _uniques(g, data, lua, bases, line_ids, _special(data, lua, module, generated, pools))
