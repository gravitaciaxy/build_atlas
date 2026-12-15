"""Index declared PoB modifiers, keeping each source, stat set and filter separate."""
from collections import Counter, defaultdict
import hashlib
import json
import re

from .store import encode
from .mechanics_query import inspect_mechanics


_DAMAGE = re.compile(r"(Skill)?(Physical|Lightning|Fire|Cold|Chaos|Elemental|NonChaos)?"
                     r"Damage(ConvertTo|GainAs)(Physical|Lightning|Fire|Cold|Chaos|Random)")
_TRIGGER = re.compile(r"^(?:trigger(?:ed|On|When|Chance|Mark|sAt|$)|chanceToTrigger)", re.I)
_SCALE = {"PerStat", "PercentStat", "Multiplier", "Limit", "DistanceRamp"}
_PARAMS = ("value", "base", "mult", "div", "scalar")


def _column(table, i):
    if isinstance(table, list):
        return table[i - 1] if i <= len(table) else None
    return table.get(str(i))


def _array(table):
    """PoB consumes ordinary declaration arrays with ipairs, including groups."""
    i = 1
    while (value := _column(table, i)) is not None:
        yield value
        i += 1


def _modifier(call, params=None, nested=False):
    """Keep tag order, nil holes, and local value transforms of grouped mods."""
    if "call" in call:
        args = call["args"]
        ctor = call["call"]
        if ctor not in ("skill", "mod", "flag"):
            raise ValueError(f"Unknown PoB constructor {ctor}")
        name = _column(args, 1)
        op = _column(args, 2) if ctor == "mod" else ("FLAG" if ctor == "flag" else "SkillData")
        value = True if ctor == "flag" else _column(args, 3 if ctor == "mod" else 2)
        first = {"mod": 6, "skill": 3, "flag": 2}[ctor]
        tags = [_column(args, i) for i in range(first, call["argc"] + 1)]
        flags = _column(args, 4) if ctor == "mod" else 0
        keywords = _column(args, 5) if ctor == "mod" else 0
    else:
        name, op, value = call["name"], call["type"], call.get("value")
        ctor, tags = "cache", list(_array(call))
        flags, keywords = call.get("flags"), call.get("keywordFlags")
        if name == "SkillData" and isinstance(value, dict) and value.get("key"):
            name, value, ctor = value["key"], value.get("value"), "skill"
    if not name:
        raise ValueError(f"Invalid PoB modifier {call!r}")
    item = dict(field=name, constructor=ctor, operation=op, flags=flags or 0,
                keywordFlags=keywords or 0, tags=tags)
    if any(not isinstance(t, dict) or not t.get("type") for t in tags):
        # E.g. spell_damage_+%_per_10_int passes flags in skill() tag slots.
        # Preserve its syntax, but don't treat it as an executable mapping.
        item["invalid"] = "Нестандартные аргументы вместо условий PoB"
    if params:
        item["mapping"] = params
    if nested:
        item["nested"] = True
    if isinstance(value, dict) and isinstance(value.get("mod"), dict):
        yield item
        yield from _modifier(value["mod"], params, True)
    else:
        if value is not None:
            item["value"] = value
        yield item


def _modifiers(declaration):
    for entry in _array(declaration):
        group = "call" not in entry
        options = entry if group else declaration
        params = {k: options[k] for k in _PARAMS if isinstance(options, dict) and k in options}
        for call in (_array(entry) if group else [entry]):
            yield from _modifier(call, params)


def _condition(tag):
    kind = tag["type"]
    if kind in ("Condition", "ActorCondition", "Multiplier", "MultiplierThreshold"):
        what = " | " if kind.endswith("Condition") else " + "
        value = tag.get("var") or what.join(tag.get("varList", []))
    elif kind in ("PerStat", "PercentStat", "StatThreshold"):
        value = tag.get("stat") or " + ".join(tag.get("statList", []))
    elif kind == "GlobalEffect":
        value = " · ".join(filter(None, (tag.get("effectType"), tag.get("effectName"),
                                         tag.get("effectCond"))))
    elif kind in ("SkillType", "SkillName", "SkillId", "GemTag"):
        key = kind[0].lower() + kind[1:]
        values = tag.get(key + "List") or [tag.get(key, "")]
        value = " | ".join(str(v).removeprefix("SkillType.") for v in values)
    else:
        value = encode({k: v for k, v in tag.items() if k != "type"})
    if kind.endswith("Threshold"):
        op = "=" if tag.get("equals") else "≤" if tag.get("upper") else "≥"
        threshold = next((tag[k] for k in ("threshold", "thresholdVar", "thresholdStat")
                          if k in tag), "?")
        value += f" {op} {threshold}"
    if tag.get("actor"):
        value = f"{tag['actor']} · {value}".strip(" ·")
    return f"{kind} · {value}".strip(" ·")


def _tag_link(g, rule, tag, position, source, type_codes):
    # 'neg' on a numeric limit selects a lower bound, not a negated predicate.
    kind = tag["type"]
    rel = ("SCALES_BY" if kind in _SCALE else "GLOBAL_EFFECT" if kind == "GlobalEffect"
           else "EXCLUDES_CONDITION" if tag.get("neg") else "REQUIRES_CONDITION")
    value = dict(tag)
    if rel == "EXCLUDES_CONDITION":
        value.pop("neg")
    label = _condition(value)
    key = "mechanic_condition:" + hashlib.sha256(encode(value).encode()).hexdigest()[:24]
    g.node(key, "mechanic_condition", label, value, "PoB:filter")
    g.edge(rule, rel, key, position, source)
    if kind == "SkillType":
        for raw in tag.get("skillTypeList") or [tag.get("skillType")]:
            # Numeric codes in ModCache can have several equivalent names.
            names = type_codes.get(raw, ()) if isinstance(raw, int) else [str(raw).removeprefix("SkillType.")]
            for name in names:
                if "skill_type:" + name in g.nodes:
                    g.edge(rule, "FILTERS_TYPE", "skill_type:" + name, {**position, "tag": tag}, source)
    elif kind == "SkillId" and (target := "skill:" + str(tag.get("skillId"))) in g.nodes:
        g.edge(rule, "FILTERS_SKILL", target, {**position, "tag": tag}, source)
    return ("НЕ " if rel == "EXCLUDES_CONDITION" else "") + label


def _rule(g, key, name, origin, mods, source, *, stat=None, type_codes=None, **extra):
    conditions, conversions, triggers = [], [], []
    for i, mod in enumerate(mods, 1):
        if mod.get("invalid"):
            continue
        field = mod["field"]
        kind = "skill_field" if mod["constructor"] == "skill" else "pob_stat"
        target = kind + ":" + field
        g.node(target, kind, field, source="PoB:engine-stat")
        g.edge(key, "REFERENCES_FIELD", target, {"modifier": i}, source)
        for j, tag in enumerate(mod["tags"], 1):
            conditions.append(_tag_link(g, key, tag, {"modifier": i, "tagIndex": j},
                                        source, type_codes or {}))
        if field.startswith("Condition:") and mod["operation"] == "FLAG":
            flag = {"type": "Condition", "var": field.split(":", 1)[1]}
            target = "mechanic_condition:" + hashlib.sha256(encode(flag).encode()).hexdigest()[:24]
            g.node(target, "mechanic_condition", _condition(flag), flag, "PoB:filter")
            g.edge(key, "SETS_CONDITION", target, {"modifier": i}, source)
        if match := _DAMAGE.fullmatch(field):
            skill, left, action, right = match.groups()
            left = left or "All"
            convert = action == "ConvertTo"
            for rel, damage in (("CONVERTS_FROM" if convert else "GAINS_FROM", left),
                                ("CONVERTS_TO" if convert else "GAINS_AS", right)):
                g.node("damage_type:" + damage, "damage_type", damage, source="PoB:damage-type")
                g.edge(key, rel, "damage_type:" + damage,
                       {"modifier": i, "skill": bool(skill)}, source)
            conversions.append(f"{left} {'→' if convert else '＋'} {right}")
        if _TRIGGER.match(field):
            node = f"trigger:{kind}:{field}"
            g.node(node, "trigger", field, {"field": kind}, "PoB:trigger-field")
            g.edge(key, "TRIGGER_FIELD", node, {"modifier": i}, source)
            triggers.append(field)
    if stat:
        g.edge(key, "READS_STAT", "stat:" + stat, source=source)
    props = dict(origin=origin, stat=stat, modifiers=mods,
                 conditions=list(dict.fromkeys(conditions)), conversions=conversions,
                 triggers=list(dict.fromkeys(triggers)), **extra)
    g.node(key, "mechanic_rule", name, props, source)


def add_base_rule(g, effect, source, context, index, call):
    key = f"mechanic_rule:base:{effect}:{context['statSet']}:{index}"
    mods = list(_modifier(call))
    _rule(g, key, mods[0]["field"], "base", mods, source, declaration=call)
    g.edge(effect, "HAS_MECHANIC", key, {**context, "position": index}, source)


def _inputs(effect):
    """Enumerate exactly the inputs considered by CalcTools.buildSkillInstanceStats."""
    for i, group in enumerate(effect.get("statSets", []), 1):
        inputs = defaultdict(list)
        for stat in group.get("stats") or []:
            inputs[stat].append("indexed")
        for field in ("constantStats", "qualityStats", "altQualityStats"):
            for row in (group if field == "constantStats" else effect).get(field) or []:
                inputs[row[0]].append(field)
        for stat, roles in inputs.items():
            yield i, stat, {"statSet": i, "label": group["label"], "inputs": roles}


def import_mechanics(g):
    """Resolve local overrides first. An empty local table masks the shared map."""
    shared, local, type_codes = {}, {}, {}
    for key, node in list(g.nodes.items()):
        if node.kind == "skill_type":
            info = json.loads(node.props)
            if info.get("code") is not None:
                type_codes[info["code"]] = info["aliases"]
        elif node.kind == "skill_stat_map":
            rule = "mechanic_rule:shared:" + node.name
            declaration = json.loads(node.props)["declaration"]
            mods = list(_modifiers(declaration))
            _rule(g, rule, node.name, "shared", mods, node.source, stat=node.name,
                  declaration=declaration)
            g.edge(key, "DECLARES_MECHANIC", rule, source=node.source)
            shared[node.name] = rule
    for (owner, rel, dst, raw), source in list(g.edges.items()):
        if rel == "DECLARES_STAT_MAP":
            details = json.loads(raw)
            declaration = details.pop("declaration")
            number, stat = details["statSet"], dst.removeprefix("stat:")
            rule = f"mechanic_rule:local:{owner}:{number}:{stat}"
            _rule(g, rule, stat, "local", list(_modifiers(declaration)), source,
                  stat=stat, declaration=declaration)
            g.edge(owner, "DECLARES_MECHANIC", rule, details, source)
            local[owner, number, stat] = rule
        elif rel == "CACHE_PARSES_AS":
            details = json.loads(raw)
            pos = details["position"]
            rule = f"mechanic_rule:cache:{owner}:{pos}"
            _rule(g, rule, g.nodes[owner].name, "cache", list(_modifier(details["expression"])),
                  source, type_codes=type_codes, partial=details["partial"])
            g.edge(owner, "HAS_MECHANIC", rule, {"position": pos}, source)
    for key, node in list(g.nodes.items()):
        if node.kind != "skill":
            continue
        props = json.loads(node.props)
        if props.get("isTrigger"):
            g.node("trigger:isTrigger", "trigger", "isTrigger", source="PoB:trigger-field")
            g.edge(key, "TRIGGER_FIELD", "trigger:isTrigger", source=node.source)
        excluded = set()
        if props.get("support") or "Buff" in props.get("skillTypes", {}):
            # Data.processMod checks notMinionStat across *all* sets of this effect.
            excluded = {stat for group in props.get("statSets", [])
                        for stat in group.get("notMinionStat") or []}
        for number, stat, context in _inputs(props):
            rule = local.get((key, number, stat), shared.get(stat))
            if rule is None:
                g.edge(key, "MISSING_MECHANIC", "stat:" + stat, context, node.source)
                continue
            if stat in excluded:
                context["excludeParent"] = True
                context["excludeSource"] = "Modules/Data.lua"
            g.edge(key, "HAS_MECHANIC", rule, context, node.source)


def audit_mechanics(db, sid, check):
    """Audit the active inputs separately from unused or display-only maps."""
    if not db.execute("SELECT 1 FROM nodes WHERE sid=? AND kind='mechanic_rule' LIMIT 1",
                      (sid,)).fetchone():
        return
    effects, with_rule, missing, defined = set(), set(), set(), set()
    base, base_linked = {}, Counter()
    all_rules, invalid = set(), set()
    for key, raw in db.execute("SELECT id, props FROM nodes WHERE sid=? AND kind='mechanic_rule'", (sid,)):
        all_rules.add(key)
        if any(m.get("invalid") for m in json.loads(raw)["modifiers"]):
            invalid.add(key)
    for src, rel, dst, props in db.execute("""
        SELECT e.src,e.rel,e.dst,n.props FROM edges e
        LEFT JOIN nodes n ON n.sid=e.sid AND n.id=e.dst AND n.kind='mechanic_rule'
        WHERE e.sid=? AND e.src >= 'skill:' AND e.src < 'skill;'
          AND e.rel IN ('HAS_MECHANIC','MISSING_MECHANIC')""", (sid,)):
        if rel == "MISSING_MECHANIC":
            effects.add(src)
            missing.add(src)
        elif props:
            p = json.loads(props)
            if p["origin"] == "base":
                base_linked[src] += 1
            else:
                effects.add(src)
                defined.add(dst)
            if p["modifiers"] and dst not in invalid:
                with_rule.add(src)
    for key, raw in db.execute("SELECT id, props FROM nodes WHERE sid=? AND kind='skill'", (sid,)):
        count = sum(group.get("baseModCount", 0) for group in json.loads(raw).get("statSets", []))
        if count:
            base[key] = count
    linked = {row[0] for row in db.execute(
        "SELECT DISTINCT src FROM edges WHERE sid=? AND rel='REFERENCES_FIELD' "
        "AND src >= 'mechanic_rule:' AND src < 'mechanic_rule;'", (sid,))}
    check("mechanic", "Механики", "Эффекты с входными ID и хотя бы одним модификатором PoB",
          effects, with_rule)
    check("mapped", "Механики", "Эффекты с объявлениями для всех входных ID, включая пустые",
          effects, effects - missing)
    check("outputs", "Механики", "Используемые правила с полями PoB, без пустых объявлений",
          defined, linked)
    check("base_mods", "Механики", "Эффекты со всеми непустыми модификаторами baseMods",
          set(base), {k for k, count in base.items() if base_linked[k] == count})
    check("rule_args", "Механики", "Правила без ошибок формата аргументов", all_rules,
          all_rules - invalid)
