"""Reproduce the numeric inputs before merging modifiers. Keep external observations separate."""
from collections import defaultdict
import json
import math
import re

from . import external_effects
from .mechanic_descriptions import Descriptions
from .mechanics_query import _index, input_stats


_QUALITY = (("qualityStats", "quality_stats"), ("altQualityStats", "alt_quality_stats"))
_FLAGS = {"is_area_damage": "area", "base_is_projectile": "projectile"}
_ITEM = re.compile(r'\[([^]|]+)(?:\|([^]]+))?\]')


def _levels(table):
    return range(1, len(table) + 1) if isinstance(table, list) else sorted(int(k) for k in table if k.isdigit())


def _ranges(values):
    """Run-length encoding. Never bridge sparse or missing levels."""
    ranges = []
    for level, value in values.items():
        if ranges and ranges[-1][1] == level - 1 and ranges[-1][2] == value:
            ranges[-1][1] = level
        else:
            ranges.append([level, level, value])
    return ranges


def _values(row, effect, group, baseline):
    name = row["name"]
    levels = {level: numbers[name] for level, numbers in baseline.items() if name in numbers}
    coefficients = {role: [v[1] for v in effect.get(role, []) if v[0] == name] for role, _ in _QUALITY}
    quality_only = not levels and any(coefficients.values())
    quality = 20 if quality_only else 0
    alternate = bool(quality_only and coefficients["altQualityStats"])
    sample_level = next((level for level, value in levels.items() if value), next(iter(baseline), None))
    sample = input_stats(effect, group, sample_level, quality, alternate) if quality_only else baseline.get(sample_level, {})
    point = None
    if sample_level is not None and sample.get(name) is not None:
        point = dict(level=sample_level, quality=quality, alt=alternate, value=sample[name])
    positions = [pos for pos, stat in enumerate(group.get("stats") or [], 1) if stat == name]
    constants = [v for stat, v in group.get("constantStats") or [] if stat == name]
    table = group["levels"]
    fallback = _index(table, 1, {})
    default_one = bool(positions) and all(
        _index(_index(table, rank, fallback), pos) is None for rank in levels for pos in positions)
    row["input"] = dict(levels=_ranges(levels), sample=point, columns=positions,
                        constants=constants, defaultOne=default_one, **coefficients)
    return levels, sample


def _external_set(row, groups):
    """Prefer the same ordinal. RePoE includes hidden parts that can shift later labels."""
    number, label = row["statSet"], row["label"]
    if number <= len(groups):
        part = groups[number - 1]
        if not part.get("label") or part["label"][1] == label:
            return number, part
    matches = [(n, part) for n, part in enumerate(groups, 1)
               if label and part.get("label") and part["label"][1] == label]
    return matches[0] if len(matches) == 1 else (None, None)


def _comparison(row, part, number, levels):
    """Compare raw numbers by exact ID and level, never by position across the two products."""
    name, data = row["name"], part["static"]
    evidence = dict(set=number, id=part.get("id"), status="unavailable")
    observed, disagreements, absent = {}, [], []
    if levels:
        columns = [(i, s) for i, s in enumerate(data.get("stats") or []) if s and s.get("id") == name]
        if len(columns) != 1:
            absent.append("levels")
        else:
            i, column = columns[0]
            evidence["type"] = column.get("type")
            if column.get("value") is not None:
                evidence["static"] = column["value"]
            for level, value in levels.items():
                stats = (part.get("per_level") or {}).get(str(level), {}).get("stats") or []
                entry = stats[i] if i < len(stats) else None
                if entry and entry.get("value") is not None:
                    observed[level] = entry["value"]
                other = observed.get(level, evidence.get("static"))
                if other is None or value is None:
                    absent.append(level)
                    continue
                if other != value:
                    disagreements.append(level)
    if observed:
        evidence["levels"] = _ranges(observed)
    for role, field in _QUALITY:
        rates = row["input"][role]
        if not rates:
            continue
        raw = [v["stats"][name] for v in data.get(field) or [] if name in v["stats"]]
        if len(raw) != len(rates):
            absent.append(role)
            continue
        evidence[role] = raw
        # Show this as an observed 1000:1 ratio, not a rule for applying quality.
        if rates != [v / 1000 for v in raw]:
            disagreements.append(role)
    if disagreements:
        evidence.update(status="conflict", conflicts=disagreements)
    elif absent:
        evidence["missing"] = absent
    elif observed or "static" in evidence or any(evidence.get(role) for role, _ in _QUALITY):
        evidence["status"] = "matched"
    return evidence


def _external(row, parts, levels, sample):
    number, part = _external_set(row, parts)
    if not part:
        return
    evidence = _comparison(row, part, number, levels)
    if "static" not in evidence and not evidence.get("levels") and not any(evidence.get(role) for role, _ in _QUALITY):
        return
    row.update(external=evidence, externalSource=external_effects.source("skills"))
    if evidence["status"] != "matched" or row.get("meaning") or not levels:
        return
    point = row["input"]["sample"]
    if not point or not point["value"]:
        return
    selected = (part.get("per_level") or {}).get(str(point["level"]), {})
    for block in (selected, part["static"]):
        candidates = []
        for key, text in (block.get("stat_text") or {}).items():
            ids = key.split("\n")
            if row["name"] not in ids or not text or not text.strip() or "{" in text or "}" in text:
                continue
            # A combined static line is safe only if all IDs have exactly one
            # value in this source and each agrees with the PoB sample.
            if len(ids) > 1:
                if block is not part["static"]:
                    continue
                entries = part["static"].get("stats") or []
                if any(sample.get(s) is None or [e.get("value") for e in entries if e and e.get("id") == s]
                       != [sample[s]] for s in ids):
                    continue
            candidates.append((ids, text))
        if len(candidates) == 1:
            ids, text = candidates[0]
            row.update(meaning=_ITEM.sub(lambda m: m[2] or m[1], text.strip()), meaningStats=ids,
                       meaningFrom="RePoE", meaningSource=row["externalSource"])
            return


def _inherit(row, effect, rule, proof):
    """The selected set has no mapping. Only a sibling's tagged global may cross the boundary."""
    point = row["input"]["sample"]
    mods = rule["modifiers"]
    if not point or len(mods) != 1 or mods[0].get("nested") or mods[0].get("mapping"):
        return
    mod = mods[0]
    if mod["constructor"] not in ("flag", "mod") or not any(t["type"] == "GlobalEffect" for t in mod["tags"]):
        return
    if any(t.get("scalar") for t in mod["tags"]):
        return
    sibling = effect["statSets"][row["otherStatSet"] - 1]
    values = input_stats(effect, sibling, point["level"], point["quality"], point["alt"])
    value = values.get(row["name"])
    if value is not None:
        row.update(mergeSource=proof, inherited=dict(field=mod["field"], operation=mod["operation"],
                   tags=mod["tags"], value=value, statSet=row["otherStatSet"], rule=row["otherRule"]))


def _record_flags(row, group, flag_code):
    flag = _FLAGS.get(row["name"])
    if flag and flag_code and (group.get("baseFlags") or {}).get(flag):
        # The flag is copied from baseFlags. Its coexistence does not prove a statMap link.
        row.update(contextFlag=flag, flagSource=flag_code)


def _empty_handler(row, effect, note, handlers):
    if note.lower() == "-- display only":
        row.update(handler="displayOnly", handlerSource=row["proof"])
    elif row["name"] == "support_hourglass_display_cooldown_time_ms" and "level.cooldown" in note:
        point = row["input"]["sample"]
        if handlers["cooldown"] and effect.get("support") and point:
            seconds = _index(effect["levels"], point["level"], {}).get("cooldown")
            if seconds is not None and seconds * 1000 == point["value"]:
                row.update(handler="cooldown", handlerField="CooldownRecovery",
                           handlerValue=seconds, handlerSource=handlers["cooldown"])
    elif row["effect"] in handlers["barbs"]:
        target = handlers["barbs"][row["effect"]]
        if "handled by " + target[6:] + " as an additionalGrantedEffect" in note:
            row.update(handler="barbs", handlerEffect=target, handlerSource=handlers["barbsSource"])
    elif (handlers["override"] and handlers["fallback"] and row["rule"].startswith("mechanic_rule:local:")
          and row["name"] == "base_skill_show_average_damage_instead_of_dps"):
        row.update(handler="override", handlerSource=handlers["override"], fallbackSource=handlers["fallback"])


def _handlers(db, sid, verified):
    override = verified("Data/SkillStatMap.lua", 145, 147, ('["base_skill_show_average_damage_instead_of_dps"]',
                                                          'skill("showAverage", true)'))
    fallback = verified("Modules/Data.lua", 961, 973, ("__index = function(t, key)", "data.skillStatMap[key]"))
    cooldown = verified("Modules/CalcActiveSkill.lua", 766, 790, (
        "if skillEffect.grantedEffect.support then", "local level = skillEffect.grantedEffect.levels[skillEffect.level]",
        'skillModList:NewMod("CooldownRecovery", "BASE", level.cooldown'))
    barbs = verified("Modules/Data.lua", 1074, 1087, (
        'if gem.name:sub(1, 7) == "Barbs I"', 'local additionalGrantedEffectId = "TriggeredBarbsPlayer"',
        'if gem.name == "Barbs II"', 'additionalGrantedEffectId .. "Two"', 'if gem.name == "Barbs III"',
        'additionalGrantedEffectId .. "Three"', "table.insert(gem.additionalGrantedEffects, data.skills"))
    targets = {}
    if barbs:
        for key, name in db.execute("""
            SELECT e.dst,g.name FROM edges e JOIN nodes g ON g.sid=e.sid AND g.id=e.src
            WHERE e.sid=? AND e.dst GLOB 'skill:SupportBarbsPlayer*' AND e.rel='GRANTS_SKILL' AND g.kind='gem'
        """, (sid,)):
            suffix = {"Barbs I": "", "Barbs II": "Two", "Barbs III": "Three"}.get(name)
            if suffix is None:
                continue
            target = "skill:TriggeredBarbsPlayer" + suffix
            node = db.execute("SELECT props FROM nodes WHERE sid=? AND id=? AND kind='skill'", (sid, target)).fetchone()
            if node:
                flags = json.loads(node[0])["statSets"][0]["baseFlags"]
                if flags.get("thorns") and flags.get("triggeredOnHitBySupportedSkill"):
                    targets[key] = target
    return dict(cooldown=cooldown, barbsSource=barbs, barbs=targets, override=override, fallback=fallback)


def annotate_inputs(db, sid, rows, rules, active, notes, read, url, verified):
    by_effect = defaultdict(lambda: defaultdict(list))
    for row in rows:
        if row["effect"] and row["statSet"]:
            by_effect[row["effect"]][row["statSet"]].append(row)
    descriptions = Descriptions(db, sid, {row["name"] for row in rows}, read, url)
    handlers = _handlers(db, sid, verified)
    merge = verified("Modules/CalcActiveSkill.lua", 69, 141,
                     ('tag.type == "GlobalEffect"', "onlyGlobals and selectedGlobalStats[stat]",
                      "mergeStatSet(set, true, skillEffect, grantedEffect"))
    flags = verified("Modules/CalcActiveSkill.lua", 617, 625,
                     ("elseif skillFlags.projectile then", "ModFlag.Projectile", "if skillFlags.area then", "ModFlag.Area"))
    formula = verified("Modules/CalcTools.lua", 161, 231,
                       ("function calcLib.buildSkillInstanceStats", "local statValue = statSetLevel[index] or 1",
                        "math.modf(stat[2] * skillInstance.quality)", "statSet.constantStats"))
    # Stream one pair at a time. Never retain all 40 levels of all external skills.
    for key, raw, other in db.execute("""
        SELECT n.id,n.props,x.props FROM nodes n INDEXED BY by_kind
        LEFT JOIN edges e ON e.sid=n.sid AND e.src=n.id AND e.rel='EFFECT_ID_MATCH'
        LEFT JOIN nodes x ON x.sid=e.sid AND x.id=e.dst AND x.kind='external_effect'
        WHERE n.sid=? AND n.kind='skill'""", (sid,)):
        if key not in by_effect:
            continue
        effect, external = json.loads(raw), json.loads(other) if other else {}
        parts = []
        if (external.get("effectId") == key.removeprefix("skill:")
                and external.get("externalVersion") == external_effects.VERSION
                and external.get("externalRevision") == external_effects.REVISION):
            parts = external["data"]["stat_sets"]
        for number, contexts in by_effect[key].items():
            group = effect["statSets"][number - 1]
            baseline = {level: input_stats(effect, group, level) for level in _levels(effect["levels"])}
            for row in contexts:
                levels, sample = _values(row, effect, group, baseline)
                if formula:
                    row["formulaSource"] = formula
                descriptions.apply(row, sample)
                _external(row, parts, levels, sample)
                _record_flags(row, group, flags)
                if row["kind"] == "empty":
                    _empty_handler(row, effect, notes.get(row["rule"], ""), handlers)
                if (merge and row.get("otherEffect") == key and row["otherStatSet"] != number
                        and row["otherRule"] in active):
                    _inherit(row, effect, rules[row["otherRule"]][0], merge)
                if row["kind"] in ("missing", "code") and not row.get("inherited"):
                    descriptions.reference(row)


def categories(row):
    """Overlapping observations, independent of the original graph gap counts."""
    result = []
    if row.get("input", {}).get("sample"):
        result.append("values")
    status = row.get("external", {}).get("status")
    if status == "matched":
        result.append("corroborated")
    if status == "conflict":
        result.append("conflicts")
    if row.get("input", {}).get("defaultOne") and row.get("external", {}).get("type") == "implicit":
        result.append("implicit")
    if row.get("contextFlag"):
        result.append("contextFlags")
    if row.get("meaning"):
        result.append("described")
    if row.get("handler"):
        result.append({"displayOnly": "displayOnly", "override": "overrides"}.get(row["handler"], "handled"))
    if row.get("referenceText"):
        result.append("reference")
    if row.get("inherited"):
        result.append("inherited")
    elif not row.get("meaning") and row["kind"] in ("missing", "code"):
        result.append("unknown")
    return result


def value_text(row, english):
    info = row.get("input")
    if not info or not info["sample"]:
        return ""
    point = info["sample"]
    level, value = point["level"], point["value"]
    if point["quality"]:
        label = ("incl. alt quality" if english else "с альтернативным качеством") if point["alt"] else (
            "quality" if english else "качество")
        sample = f"{label} {point['quality']}%"
    else:
        sample = ("level " if english else "ур. ") + str(level)
    text = [f"PoB ({sample}) = {value:g}"]
    if info["defaultOne"]:
        text.append("empty column defaults to 1" if english else "пустая колонка даёт 1")
    if info["constants"]:
        label = "constant" if english else "константа"
        text.append(f"{label} " + " + ".join(f"{n:g}" for n in info["constants"]))
    ranges = info["levels"]
    if len(ranges) > 1 and ranges[-1][2] is not None and ranges[-1][1] != level:
        label = "level" if english else "ур."
        text.append(f"{label} {ranges[-1][1]} = {ranges[-1][2]:g}")
    if not point["quality"]:
        for role, label in (("qualityStats", "quality" if english else "качество"),
                            ("altQualityStats", "alt quality" if english else "альт. качество")):
            if info[role]:
                addition = sum(math.trunc(rate * 20) for rate in info[role])
                text.append(f"{label} 20% {addition:+g}")
    evidence = row.get("external", {})
    if evidence.get("status") == "matched":
        if "static" in evidence and not evidence.get("levels"):
            text.append("matches RePoE static value" if english else "совпадает со статическим значением RePoE")
        else:
            text.append("RePoE agrees" if english else "совпадает с RePoE")
        if info["qualityStats"] or info["altQualityStats"]:
            text.append("quality ratio 1000:1" if english else "коэффициенты качества 1000:1")
    elif evidence.get("status") == "conflict":
        first = evidence["conflicts"][0]
        if type(first) is int:
            reference = next((v for a, b, v in evidence.get("levels", []) if a <= first <= b), None)
            if reference is None:
                reference = evidence["static"]
                label = "static, no level override" if english else "статическое, нет значения для уровня"
            else:
                label = f"level {first}" if english else f"ур. {first}"
            text.append(f"RePoE ({label}) = {reference:g}")
        text.append("mismatch" if english else "расхождение")
    return " · ".join(text)
