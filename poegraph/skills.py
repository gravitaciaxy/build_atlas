"""Import PoB2 gem definitions and their granted effects, including supports.

The Lua files contain static data mixed with calculator callbacks. We keep the
stat sets as input data, not as evaluated damage, buffs or support eligibility.
"""
import math
import re
from collections import defaultdict
from pathlib import Path

from .luautil import plain


# Only the generated data files of the pinned checkout should be loaded. Each
# chunk gets its own environment, with no Python, I/O or module-loading globals.
_LOAD = """
function(text, source, skills)
    local function noop() return nil end
    local env = {
        SkillType = setmetatable({}, {__index = function(_, k) return k end}),
        ModFlag = {}, KeywordFlag = {}, bit = {bor = noop}, OR64 = noop
    }
    local chunk = assert(loadstring(text, '@' .. source))
    local init = setfenv(chunk, env)
    if skills then
        -- Early data chunks take the table directly. Later chunks return
        -- a constructor. Call only the function actually returned by Lua.
        local function marker() return true end
        local data = init(skills, marker, marker, marker)
        if type(data) == "function" then data(skills, marker, marker, marker) end
    else
        return init()
    end
end
"""

_DEFINITION = re.compile(r'^[ \t]*(?:skills)?\["([^"]+)"\]\s*=\s*\{')


def _read(path, sources):
    source = ("Data/Skills/" if path.parent.name == "Skills" else "Data/") + path.name
    text = path.read_text(encoding="utf-8-sig")
    if sources is not None:
        # If PoB defines the same ID twice, Lua keeps the last assignment.
        for line, row in enumerate(text.splitlines(), 1):
            if match := _DEFINITION.match(row.removeprefix("}")):
                sources[match[1]] = f"{source}:{line}"
    return text, source


def read_lua_skills(data: Path, lua, sources=None):
    """Load raw skill tables by internal effect ID, without running callbacks."""
    skills = lua.table()
    load = lua.eval(_LOAD)
    for path in sorted((data / "Skills").glob("*.lua")):
        if path.name != "SkillAssets.lua":
            load(*_read(path, sources), skills)
    if not any(skills.keys()):
        raise ValueError(f"No PoB skill definitions in {data / 'Skills'}")
    return skills


def _attribute(level, weight, support):
    # PoB2 v0.24.0 and v0.26.0, Modules/CalcTools.lua:152 getGemStatRequirement.
    # reqStr/Dex/Int on gems are weights, not absolute attribute requirements.
    if support or not weight:
        return 0
    value = (5 + (level - 3) * 1.7) * (weight / 100) ** 0.9
    requirement = math.floor(value + 0.5) + 4
    return requirement if requirement >= 8 else 0


def _requirements(gem, effect, attribute=_attribute):
    levels = effect["levels"]
    # Some granted effects have a single level, e.g. 8 or 20, not index 1.
    rows = enumerate(levels, 1) if isinstance(levels, list) else levels.items()
    result = {}
    for index, row in rows:
        level = row["levelRequirement"]
        result[str(index)] = {
            "reqLevel": level,
            **{key: attribute(level, gem[key], effect.get("support"))
               for key in ("reqStr", "reqDex", "reqInt")},
        }
    return result


_TYPES = {
    "skillTypes": "HAS_SKILL_TYPE",
    "minionSkillTypes": "HAS_MINION_SKILL_TYPE",
    "requireSkillTypes": "REQUIRES_TYPE_EXPR",
    "excludeSkillTypes": "EXCLUDES_TYPE_EXPR",
    "addSkillTypes": "ADDS_SKILL_TYPE",
}


def skill_types(data):
    """Keep Global.lua aliases. PoB compares numeric codes, not symbol names."""
    definitions, names = {}, defaultdict(list)
    inside = False
    for line, text in enumerate((data / "Global.lua").read_text("utf-8-sig").splitlines(), 1):
        if not inside:
            inside = text.strip() == "SkillType = {"
        elif text.startswith("}"):
            break
        elif match := re.match(r"\s*(\w+)\s*=\s*(\d+)\s*,?", text):
            token, number = match[1], int(match[2])
            definitions[token] = (number, f"Data/Global.lua:{line}")
            names[number].append(token)
    return {token: ({"code": code, "aliases": names[code]}, source)
            for token, (code, source) in definitions.items()}


def _archive_requirements(data, lua):
    """Use only the pinned stat function. 0.1 also applies it to supports."""
    text = (data.parent / "Modules/CalcTools.lua").read_text("utf-8-sig")
    match = re.search(r"^function calcLib\.getGemStatRequirement(\(.*?^end)\s*$", text, re.M | re.S)
    if not match:
        raise ValueError("Archived gem requirement rule not found")
    rule = lua.eval("""function(code)
        local env = {round = function(value) return math.floor(value + 0.5) end}
        return setfenv(assert(loadstring("return function" .. code)), env)()
    end""")(match[1])
    return rule, "Modules/CalcTools.lua:" + str(text.count("\n", 0, match.start()) + 1)


def import_skills(g, data: Path, lua, *, archive=False):
    """Build the skill and gem graph. One skill may be granted by several gems."""
    sources = {}
    skills = read_lua_skills(data, lua, sources)
    # Do not serialize stubs or closures. Record where there is calculator
    # logic so downstream tools know the raw stat tables may be insufficient.
    lua.execute("""
        for _, skill in pairs(...) do
            if skill.preDamageFunc then
                skill.hasPreDamageFunc = true
                skill.preDamageFunc = nil
            end
            for _, set in pairs(skill.statSets or {}) do
                if set.statMap then set.hasStatMap = true end
                if set.baseMods then
                    set.hasBaseMods = true
                    set.baseModCount = #set.baseMods
                end
                set.statMap, set.baseMods = nil, nil
            end
        end
    """, skills)
    effects = plain(skills)
    attribute, req_source = (_archive_requirements(data, lua) if archive
                             else (_attribute, "Modules/CalcTools.lua:152"))
    seen = set()
    types = skill_types(data)
    constants = (data / "Misc.lua").read_text("utf-8-sig")
    effectiveness = re.search(r'\["SkillDamageBaseEffectiveness"\]\s*=\s*([0-9.]+)', constants)
    if not effectiveness:
        raise ValueError("Missing PoB SkillDamageBaseEffectiveness")
    constant_source = "Data/Misc.lua:" + str(constants.count("\n", 0, effectiveness.start()) + 1)

    def link(node, rel, kind, value, source):
        target = f"{kind}:{value}"
        if target not in seen:
            if kind == "skill_type":
                if archive and value not in types:
                    info, origin = {"unresolved": True}, source
                else:
                    info, origin = types[value]
                g.node(target, kind, value, info, origin)
            else:
                g.node(target, kind, value, source=source)
            seen.add(target)
        g.edge(node, rel, target, source=source)

    for key, props in sorted(effects.items()):
        node = f"skill:{key}"
        source = sources[key]
        # Lua does not distinguish an empty array from an empty dictionary.
        for field in ("requireSkillTypes", "excludeSkillTypes", "addSkillTypes",
                      "qualityStats", "altQualityStats", "minionList"):
            if props.get(field) == {}:
                props[field] = []
        for group in props.get("statSets", []):
            levels = group["levels"]
            rows = levels if isinstance(levels, list) else levels.values()
            if any(3 in (row["statInterpolation"] if isinstance(row.get("statInterpolation"), list)
                         else row.get("statInterpolation", {}).values()) for row in rows):
                group["skillDamageBaseEffectiveness"] = float(effectiveness[1])
                group["effectivenessSource"] = constant_source
        g.node(node, "skill", props["name"] or key, props, source)
        for field, relation in _TYPES.items():
            # Support constraints are postfix expressions. Keep the complete
            # ordered token arrays in props. Edges only index referenced types.
            for token in sorted(set(props.get(field, ())) - {"AND", "OR", "NOT"}):
                link(node, relation, "skill_type", token, source)

    gems = plain(lua.eval(_LOAD)(*_read(data / "Gems.lua", sources)))
    for key, gem in sorted(gems.items()):
        node = f"gem:{key}"
        source = sources[key]
        primary = gem["grantedEffectId"]
        gem["requirementsByLevel"] = _requirements(gem, effects[primary], attribute)
        gem["requirementsSource"] = req_source
        # additionalStatSet* refers to a variant within an effect, not another
        # skill. Only additionalGrantedEffectId* contributes new skill edges.
        grants = [(0, primary)]
        for field, effect_id in sorted(gem.items()):
            if match := re.fullmatch(r"additionalGrantedEffectId(\d+)", field):
                if effect_id in effects:
                    grants.append((int(match[1]), effect_id))
                else:
                    gem.setdefault("unresolvedGrantedEffects", []).append(effect_id)
        g.node(node, "gem", gem["name"], gem, source)
        for index, effect_id in grants:
            g.edge(node, "GRANTS_SKILL", f"skill:{effect_id}", {"index": index}, source)
        # PoB's setupGem adds these triggered effects outside Gems.lua.
        if not archive and primary in {"SupportBarbsPlayer", "SupportBarbsPlayerTwo", "SupportBarbsPlayerThree"}:
            triggered = primary.replace("Support", "Triggered")
            if triggered in effects and all(id_ != triggered for _, id_ in grants):
                g.edge(node, "GRANTS_SKILL", "skill:" + triggered, {"index": len(grants)},
                       "Modules/Data.lua")
        for tag in sorted(gem["tags"]):
            link(node, "HAS_TAG", "skill_tag", tag, source)
