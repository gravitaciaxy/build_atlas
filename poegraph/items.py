"""Import PoB 2's equipment data without treating a potential roll as an actual one."""
from collections import Counter, defaultdict
from pathlib import Path
import re

from .luautil import plain


# The pools loaded by PoB in Modules/Data.lua, excluding runes (different schema).
_POOLS = ("Item", "ItemExclusive", "Charm", "Flask", "Jewel", "AssassinCoin",
          "IncursionLimb", "Corrupted", "Veiled")
_PREFIX = re.compile(r"^(?:\{[^}]*\})+")
_NUMBER = r"\d+(?:\.\d+)?"
_ROLL = re.compile(
    rf"(?<![\w.])([+-]?)(?:\((-?{_NUMBER})-(-?{_NUMBER})\)|({_NUMBER}))(%?)"
)


def _rolls(lines):
    """Extract literals and roll bounds, including -(20-5)% and decimal ranges.

    Locations are one-based. These are numbers in the templates, not an
    interpretation of which quantities are offensive, conditional, etc.
    """
    result = []
    for i, line in enumerate(lines, 1):
        for match in _ROLL.finditer(_PREFIX.sub("", line)):
            sign, first, last, fixed, pct = match.groups()
            values = [float(n) * (-1 if sign == "-" else 1)
                      for n in (first or fixed, last or fixed)]
            result.append({"line": i, "min": min(values), "max": max(values),
                           "percent": bool(pct)})
    return result


def _load(lua, path):
    load = lua.eval("function(s, name) return setfenv(assert(loadstring(s, name)), {})() end")
    return load(path.read_text(encoding="utf-8-sig"), "@" + path.as_posix())


def _bases(g, data, lua, tags):
    by_name = defaultdict(list)
    by_id = {}
    types = set()
    rows = []
    # Older releases wrote several variants under the same display name.
    # Capture assignments in source order before Lua can overwrite a variant.
    capture = lua.eval("""
        function(load)
            local rows = {}
            load(setmetatable({}, {__newindex = function(_, k, v)
                table.insert(rows, {k, v})
            end}))
            return rows
        end
    """)
    for path in sorted((data / "Bases").glob("*.lua")):
        for game_id, base in plain(capture(_load(lua, path))):
            if "name" not in base:
                base["name"], game_id = game_id, None
            rows.append((game_id, base, f"Data/Bases/{path.name}"))

    # Distinct base IDs may share an English name but have different stats.
    counts = Counter(base["name"] for _, base, _ in rows)
    for game_id, base, source in rows:
        name, item_type = base["name"], base["type"]
        key = "base:" + name
        if counts[name] > 1:
            suffix = game_id.rsplit("/", 1)[-1] if game_id else str(len(by_name[name]) + 1)
            key += ":" + suffix
        by_name[name].append(key)
        if game_id:
            by_id[game_id] = key
            base["baseTypeId"] = game_id
        g.node(key, "base", name, base, source)
        if item_type not in types:
            g.node("item_type:" + item_type, "item_type", item_type, source=source)
            types.add(item_type)
        g.edge(key, "HAS_TYPE", "item_type:" + item_type, source=source)
        for tag, enabled in sorted(base["tags"].items()):
            if enabled:
                _tag(g, tags, tag, source)
                g.edge(key, "HAS_TAG", "item_tag:" + tag, source=source)

    # These are possible crafting destinations, not guaranteed outcomes. The
    # file also contains two quest/currency IDs outside the equipment graph.
    source = "Data/VerisiumCrafts.lua"
    crafts = plain(_load(lua, data / "VerisiumCrafts.lua"))
    for name, outcomes in sorted(crafts.items()):
        candidates = by_name.get(name, [])
        rel = "CAN_TRANSFORM_TO" if by_id and len(candidates) == 1 else "POSSIBLE_TRANSFORMATION"
        if by_id:
            dests = {by_id[o["baseTypeId"]] for o in outcomes if o["baseTypeId"] in by_id}
        else:
            dests = {d for o in outcomes for d in by_name.get(o["name"], [])}
        for src in candidates:
            for dest in sorted(dests):
                g.edge(src, rel, dest, source=source)
    return by_name


def _tag(g, tags, tag, source):
    if tag not in tags:
        tags.add(tag)
        g.node("item_tag:" + tag, "item_tag", tag, source=source)


def _stat_lines(props):
    # Lua arrays with named fields are represented as dicts by plain().
    lines = []
    while str(len(lines) + 1) in props:
        lines.append(props.pop(str(len(lines) + 1)))
    props["lines"] = lines
    props["rolls"] = _rolls(lines)
    return lines


def _mods(g, data, lua, tags, module):
    single_lines = defaultdict(list)
    pools = {}
    for pool in _POOLS:
        if pool == "AssassinCoin" and '"Data/ModAssassinCoin"' not in module:
            continue
        path = data / f"Mod{pool}.lua"
        source = "Data/" + path.name
        table = _load(lua, path)
        if pool in ("ItemExclusive", "Veiled"):
            pools[pool] = table
        for code, mod in sorted(plain(table).items()):
            # Charm and Flask share IDs. Keep pools independent across patches.
            key = "mod:" + ("" if pool in ("Item", "ItemExclusive") else pool + ":") + code
            lines = _stat_lines(mod)
            mod.update(pool=pool, modId=code)
            for field in ("weightKey", "weightVal", "modTags"):
                mod[field] = mod.get(field) or []
            g.node(key, "mod", " / ".join(lines) or code, mod, source)
            # PoB checks the tag list in order. Even a zero weight can override
            # a later positive rule. These raw weights are not probabilities.
            rules = zip(mod["weightKey"], mod["weightVal"], strict=True)
            for position, (tag, weight) in enumerate(rules, 1):
                _tag(g, tags, tag, source)
                g.edge(key, "WEIGHT_FOR_TAG", "item_tag:" + tag,
                       {"position": position, "weight": weight}, source)
            if len(lines) == 1 and pool in ("Item", "ItemExclusive", "Veiled"):
                single_lines[lines[0]].append(key)

    # A single rune/soul core may give different bonuses by slot or use a
    # bonded effect. Keep those conditions attached to the original stat lines.
    for name, effects in sorted(plain(_load(lua, data / "ModRunes.lua")).items()):
        for effect in effects.values():
            _stat_lines(effect)
            if effect.get("bonded"):
                _stat_lines(effect["bonded"])
        g.node("rune:" + name, "rune", name, {"effects": effects}, "Data/ModRunes.lua")
    return single_lines, pools


def _special_uniques(data, lua, pools, module):
    """Run PoB's own dynamic unique generator with its data dependencies."""
    from .skills import read_lua_skills

    src = data.parent
    # The curated list excludes some tree keystones. Load only this declaration.
    match = re.search(r"^data\.keystones\s*=\s*(\{.*?^\})", module, re.M | re.S)
    if not match:
        raise ValueError("Missing PoB data.keystones in Modules/Data.lua")
    keystones = lua.execute("return " + match[1])
    versions = (src / "GameVersions.lua").read_text(encoding="utf-8-sig")
    version = lua.execute(
        "local legacyTargetVersion, liveTargetVersion, treeVersionList, latestTreeVersion,"
        " defaultTreeVersion, treeVersions\n" + versions + "\nreturn latestTreeVersion"
    )
    tree = _load(lua, src / "TreeData" / version / "tree.lua")
    special = data / "Uniques/Special"
    # Keep shims local; callers reuse the runtime to load other graph domains.
    bootstrap = """
        local exclusive, veiled, tree, latestTreeVersion, keystones, gems, skills = ...
        local data = {uniques = {}, itemMods = {Exclusive = exclusive},
                      keystones = keystones, gems = gems}
        for _, gem in pairs(gems) do
            gem.grantedEffect = assert(skills[gem.grantedEffectId], gem.grantedEffectId)
        end
        local function LoadModule(path)
            if path == "Data/ModVeiled" then return veiled end
            if path == "TreeData/" .. latestTreeVersion .. "/tree.lua" then return tree end
            error("Unexpected PoB module " .. path)
        end
        local function isValueInArray(items, target)
            for _, item in ipairs(items) do if item == target then return true end end
            return false
        end
    """
    generated, upcoming = lua.execute(
        bootstrap + (special / "Generated.lua").read_text(encoding="utf-8-sig")
        + "\n" + (special / "New.lua").read_text(encoding="utf-8-sig")
        + "\nreturn data.uniques.generated, data.uniques.new",
        pools["ItemExclusive"], pools["Veiled"], tree, version, keystones,
        _load(lua, data / "Gems.lua"), read_lua_skills(data, lua)
    )
    for file, items in (("Generated", generated), ("New", upcoming)):
        for raw in plain(items):
            yield raw, f"Data/Uniques/Special/{file}.lua"


def _uniques(g, data, lua, bases, single_lines, pools, module):
    folder = data / "Uniques"
    items = list(_special_uniques(data, lua, pools, module))
    for path in [*sorted(folder.glob("*.lua")), folder / "Special/race.lua"]:
        for raw in plain(_load(lua, path)):
            items.append((raw, path.relative_to(data.parent).as_posix()))

    counts = Counter(raw.strip().splitlines()[0] for raw, _ in items)
    for raw, source in items:
        name, *lines = raw.strip().splitlines()
        key = "unique:" + name
        if counts[name] > 1:  # Grand Spectrum exists on Ruby, Emerald and Sapphire.
            key += ":" + lines[0]
        variants = [line[9:] for line in lines if line.startswith("Variant: ")]
        base_lines = {}
        possible_mods = defaultdict(list)
        props = {"lines": lines, "variants": variants}
        for i, line in enumerate(lines, 1):
            text = _PREFIX.sub("", line)
            if text in bases:
                base_lines[text] = line[:-len(text)]
            elif line.startswith("Requires Level "):
                props["level"] = int(line.split()[2])
            else:
                for mod in single_lines.get(text, ()):
                    possible_mods[mod].append(i)
        props["baseNames"] = list(base_lines)
        g.node(key, "unique", name, props, source)
        for base_name, condition in base_lines.items():
            candidates = bases[base_name]
            rel = "HAS_VARIANT_BASE" if condition else "HAS_BASE"
            if len(candidates) > 1:
                rel = "POSSIBLE_BASE"
            for base in candidates:
                g.edge(key, rel, base, {"condition": condition} if condition else {}, source)
        # A matching line alone cannot identify the original game mod ID.
        for mod, indexes in possible_mods.items():
            g.edge(key, "POSSIBLE_MOD", mod, {"lines": indexes}, source)


def import_items(g, data: Path, lua):
    """Populate the equipment graph from a trusted, pinned PoB checkout."""
    module = (data.parent / "Modules/Data.lua").read_text(encoding="utf-8-sig")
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
    single_lines, pools = _mods(g, data, lua, tags, module)
    _uniques(g, data, lua, bases, single_lines, pools, module)
