"""Read the selected snapshot only. No Lua evaluation during an HTTP request."""
from collections import defaultdict
import json
import math


def match_types(tokens, types):
    """CalcTools.doesTypeExpressionMatch. The outer stack is an implicit OR."""
    stack = []
    for token in tokens:
        if token in ("AND", "OR"):
            if len(stack) < 2:
                raise ValueError("Invalid binary skill expression")
            other = stack.pop()
            stack[-1] = (stack[-1] and other) if token == "AND" else (stack[-1] or other)
        elif token == "NOT":
            if not stack:
                raise ValueError("Invalid unary skill expression")
            stack[-1] = not stack[-1]
        else:
            stack.append(token in types)
    return any(stack)


def _expand(tokens, aliases):
    return {alias for token in tokens for alias in aliases.get(token, [token])}


def _restriction(support, active, types, minion_types, player, gem):
    if active.get("cannotBeSupported"):
        return "Эффект запрещает поддержку"
    if support.get("supportGemsOnly") and not gem:
        return "Требуется умение от камня"
    if support.get("fromItem") and active.get("fromItem"):
        return "Оба эффекта получены от предметов"
    if match_types(support["excludeSkillTypes"], types):
        return "Сработало исключение по типам"
    if support.get("isTrigger") and not player:
        return "Триггер доступен только для игрока"
    required = support["requireSkillTypes"]
    allowed = types if support.get("ignoreMinionTypes") else types | minion_types
    if required and not match_types(required, allowed):
        return "Не выполнено условие по типам"
    return ""


def support_checks(active, supports, aliases=None, *, player=True, gem=True):
    """Reproduce CalcActiveSkill.createActiveSkill on an ordered list of effects.

    Each entry in supports is (effect ID, raw granted effect). The result is a
    type check for these effects, not a legality check for the socket group.
    """
    if active.get("support") or any(not p.get("support") for _, p in supports):
        raise ValueError("Expected active and support effects")
    aliases = aliases or {}
    types = _expand(active["skillTypes"], aliases)
    minion_types = _expand(active.get("minionSkillTypes", {}), aliases)

    def rejected(p):
        return _restriction(p, active, types, minion_types, player, gem)

    def add(p):
        types.update(_expand(p["addSkillTypes"], aliases))

    pending = []
    for _, p in supports:
        if rejected(p):
            pending.append(p)
        else:
            add(p)
    # The pinned versions use ipairs and clear accepted slots with nil.
    # A *subsequent* pass ends at the first hole, as Lua ipairs does.
    while True:
        changed = False
        for index, p in enumerate(pending):
            if p is None:
                break
            if not rejected(p):
                add(p)
                pending[index] = None
                changed = True
        if not changed:
            break

    checks = []
    for key, p in supports:
        reason = rejected(p)
        checks.append(dict(id=key, name=p["name"], compatible=not reason,
                           reason=reason or "Проходит проверку типов PoB",
                           required=p["requireSkillTypes"], excluded=p["excludeSkillTypes"],
                           added=p["addSkillTypes"], trigger=bool(p.get("isTrigger")),
                           ignoreMinion=bool(p.get("ignoreMinionTypes"))))
    return sorted(types), checks


def _index(table, n, default=None):
    if isinstance(table, list):
        return table[n - 1] if 1 <= n <= len(table) else default
    return table.get(str(n), default)


def input_stats(effect, group, level, quality=0, alt=False, actor_level=None):
    """PoB buildSkillInstanceStats before config, extraStats or modifiers.

    Missing interpolation context is unknown rather than a static default.
    """
    values = defaultdict(int)
    if quality > 0:
        for field in (["qualityStats", "altQualityStats"] if alt else ["qualityStats"]):
            for row in effect.get(field, []):
                values[row[0]] += math.trunc(row[1] * quality)
    levels = group["levels"]
    selected = _index(levels, level, _index(levels, 1, {}))
    for pos, stat in enumerate(group.get("stats") or [], 1):
        code = _index(selected.get("statInterpolation", {}), pos)
        value = _index(selected, pos, 1)
        if code == 3:
            actor = (actor_level if len(levels) < 5 else None) or selected.get("actorLevel")
            factor = group.get("skillDamageBaseEffectiveness")
            if actor is None or factor is None or _index(selected, pos) is None:
                value = None
            else:
                scale = (factor * group.get("baseEffectiveness", 1)
                         * (1 + group.get("incrementalEffectiveness", 0) * (actor - 1))
                         * (1 + group.get("damageIncrementalEffectiveness", 0)) ** (actor - 1))
                value = math.floor(scale * value + 0.5)
        elif code not in (None, 0, 1):
            # The pinned datasets do not need speculative interpolation 2.
            value = None
        values[stat] = None if value is None or values[stat] is None else values[stat] + value
    for stat, value in group.get("constantStats") or []:
        if values[stat] is not None:
            values[stat] += value
    return dict(values)


def _effect(db, sid, key, *, support=False):
    if key.startswith("gem:"):
        rows = db.execute("""
            SELECT n.id,n.name,n.props FROM edges e JOIN nodes n ON n.sid=e.sid AND n.id=e.dst
            WHERE e.sid=? AND e.src=? AND e.rel='GRANTS_SKILL'
              AND (CASE WHEN ? THEN json_extract(n.props,'$.support')=1
                        ELSE json_extract(e.props,'$.index')=0 END)
            """, (sid, key, support)).fetchall()
        if len(rows) != 1:
            raise LookupError("Missing or ambiguous granted effect")
        key, name, raw = rows[0]
    else:
        row = db.execute("SELECT id,name,props FROM nodes WHERE sid=? AND id=? AND kind='skill'",
                         (sid, key)).fetchone()
        if not row:
            raise LookupError("Unknown skill")
        key, name, raw = row
    p = json.loads(raw)
    if support and not p.get("support"):
        raise ValueError("Not a support")
    return key, name, p


def _options(db, sid, skill, types, aliases):
    minions = _expand(skill.get("minionSkillTypes", {}), aliases)
    options = []
    for key, name, raw, granted in db.execute("""
        SELECT s.id,s.name,s.props,
            (SELECT min(n.name) FROM edges e JOIN nodes n ON n.id=e.src AND n.sid=e.sid
             WHERE e.sid=s.sid AND e.dst=s.id AND e.rel='GRANTS_SKILL')
        FROM nodes s WHERE s.sid=? AND s.kind='skill' AND json_extract(s.props,'$.support')=1
        ORDER BY s.name COLLATE NOCASE,s.id
        """, (sid,)):
        p = json.loads(raw)
        if name.startswith("Support") and granted:
            name = granted
        options.append(dict(id=key, name=name, trigger=bool(p.get("isTrigger")),
                            matches=not _restriction(p, skill, types, minions, True, True)))
    return sorted(options, key=lambda x: (not x["matches"], x["name"].casefold(), x["id"]))


def _rules(db, sid, key, values):
    rules, missing = [], []
    for rel, target, info, name, raw in db.execute("""
        SELECT e.rel,e.dst,e.props,n.name,n.props FROM edges e
        JOIN nodes n ON n.id=e.dst AND n.sid=e.sid WHERE e.sid=? AND e.src=?
        AND e.rel IN ('HAS_MECHANIC','MISSING_MECHANIC')
        ORDER BY json_extract(e.props,'$.statSet'),n.name,n.id
        """, (sid, key)):
        context = json.loads(info)
        group = context["statSet"]
        if rel == "MISSING_MECHANIC":
            missing.append(f"{group} · {name}")
            continue
        p = json.loads(raw)
        if context.get("excludeParent"):
            p["conditions"].append("НЕ ActorCondition · parent")
        rules.append(dict(id=target, name=name, statSet=group, label=context["label"],
                          origin=p["origin"], conditions=p["conditions"], triggers=p["triggers"],
                          conversions=p["conversions"], modifiers=p["modifiers"],
                          activeInput=p["origin"] == "base" or p["stat"] in values[group],
                          input=values[group].get(p["stat"])))
    return rules, missing


def inspect_mechanics(db, sid, key, supports="", level=None, quality="0", alt="0"):
    """Inspect one skill or a gem's primary effect and test an ordered support set."""
    key, name, p = _effect(db, sid, key)
    levels = p["levels"]
    levels = (list(range(1, len(levels) + 1)) if isinstance(levels, list)
              else sorted(map(int, levels)))
    level = int(level) if level is not None else levels[0]
    quality, alt = int(quality), int(alt)
    if level not in levels or not 0 <= quality <= 100 or alt not in (0, 1):
        raise ValueError("Invalid skill level or quality")
    raw_ids = supports.split(",") if supports else []
    if len(raw_ids) > 10 or (raw_ids and p.get("support")):
        raise ValueError("Invalid support selection")
    chosen = {}
    for entry in raw_ids:
        effect_id, _, effect = _effect(db, sid, entry, support=True)
        if effect_id in chosen:
            raise ValueError("Duplicate support")
        chosen[effect_id] = effect
    values = {number: input_stats(p, group, level, quality, alt)
              for number, group in enumerate(p.get("statSets", []), 1)}
    rules, missing = _rules(db, sid, key, values)
    types, checks, options = [], [], []
    if not p.get("support"):
        aliases = {token: json.loads(raw).get("aliases", [token]) for token, raw in db.execute(
            "SELECT name,props FROM nodes WHERE sid=? AND kind='skill_type'", (sid,))}
        types, checks = support_checks(p, list(chosen.items()), aliases)
        options = _options(db, sid, p, set(types), aliases)
        labels = {item["id"]: item["name"] for item in options}
        for item in checks:
            item["name"] = labels.get(item["id"], item["name"])
    return dict(id=key, name=name, level=level, levels=levels, quality=quality, alt=bool(alt),
                types=types, support=bool(p.get("support")), trigger=bool(p.get("isTrigger")),
                required=p.get("requireSkillTypes", []), excluded=p.get("excludeSkillTypes", []),
                added=p.get("addSkillTypes", []), checks=checks, options=options,
                rules=rules, unmapped=missing, values=values,
                callback=bool(p.get("hasPreDamageFunc")))
