"""Explain unresolved skill inputs without changing evidence or running Lua."""
from collections import Counter, defaultdict
from copy import deepcopy
import json
import re
from threading import Lock

from .build import CURRENT
from .mechanic_inputs import annotate_inputs, categories, value_text
from .store import REPO


_KINDS = ("invalid", "flag", "code", "empty", "missing")
_CHECKS = ("mapped", "mechanic", "outputs", "rule_args")
_EVIDENCE = ("values", "corroborated", "conflicts", "described", "inherited", "contextFlags", "implicit",
             "displayOnly", "handled", "overrides", "reference", "unknown")
_ROOT = CURRENT.checkout / "src"
_URL = f"{REPO}/blob/{CURRENT.revision}/src/"
_DEFECT = "spell_damage_+%_per_10_int"
_PROPOSAL = 'mod("Damage", "INC", nil, ModFlag.Spell, 0, { type = "PerStat", stat = "Int", div = 10 })'
_LOCK = Lock()
_CACHE = {}


def _url(path, start, end=None):
    return f"{_URL}{path}#L{start}" + (f"-L{end}" if end else "")


def _location(source):
    match = re.fullmatch(r"(Data/(?:Skills/\w+|SkillStatMap)\.lua):([1-9]\d*)", source)
    return _url(*match.groups()) if match else None


def _read(path):
    try:
        return (_ROOT / path).read_text("utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        return []


def _source_lines(rules, gaps):
    """Resolve local declarations within their owner AND stat set.

    The SQLite source for local rules points to the whole effect. Only accept
    a narrower link if the bundled file has the same owner, set and input ID.
    No part of the HTTP search key is ever used to open a file.
    """
    anchors, inputs, notes = {}, {}, {}
    paths = {source.partition(":")[0] for rule, source in rules.values()
             if rule["origin"] == "local" and _location(source)}
    paths.update(source.partition(":")[0] for owner, _, _, _, source in gaps if owner and _location(source))
    for path in sorted(paths):
        effect, group, in_sets, in_map, role = None, None, False, False, None
        indent, lines = "", _read(path)
        for i, line in enumerate(lines, 1):
            line = line.rstrip()
            if line.lstrip("\t").startswith(('skills[', '}skills[')):
                indent = line[:len(line) - len(line.lstrip("\t"))]
            line = line.removeprefix(indent)
            if line.startswith(('skills[', '}skills[')):
                found = re.match(r'^\}?skills\["([^"]+)"\]\s*=\s*\{', line)
                effect = found[1] if found else None
                group, in_sets, in_map, role = None, False, False, None
            elif line in ("\tqualityStats = {", "\taltQualityStats = {"):
                role = line.split()[0]
            elif line == "\tstatSets = {":
                in_sets = True
            elif line == "\t},":
                in_sets, role = False, None
            elif role and effect and (found := re.match(r'^\t+(?:\{ )?"([^"]+)"', line)):
                pos = int(group) if in_sets and group else None
                inputs["skill:" + effect, pos, found[1], role] = _url(path, i)
            elif in_sets and effect:
                if found := re.fullmatch(r"\t\t\[(\d+)\]\s*=\s*\{", line):
                    group, in_map, role = found[1], False, None
                elif line == "\t\t\tstatMap = {":
                    in_map = True
                elif line in ("\t\t\tstats = {", "\t\t\tconstantStats = {"):
                    role = "indexed" if "stats =" in line else "constantStats"
                elif line == "\t\t\t},":
                    in_map, role = False, None
                elif group and in_map and (found := re.match(r'^\t{4}\["([^"]+)"\]\s*=\s*\{', line)):
                    key = f"mechanic_rule:local:skill:{effect}:{group}:{found[1]}"
                    if key in rules and rules[key][1].partition(":")[0] == path:
                        mods = rules[key][0]["modifiers"]
                        if mods:
                            prefix = f'{mods[0]["constructor"]}("{mods[0]["field"]}"'
                            if i >= len(lines) or not lines[i].strip().startswith(prefix):
                                continue
                        anchors[key] = (_url(path, i, i + 1), "skill:" + effect, int(group))
                        if not mods and i < len(lines) and lines[i].strip().startswith("--"):
                            notes[key] = lines[i].strip()
    lines = _read("Data/SkillStatMap.lua")
    for key, (rule, source) in rules.items():
        if rule["origin"] != "shared" or rule["modifiers"] or not _location(source):
            continue
        n = int(source.split(":")[1])
        if n < len(lines) and f'["{rule["stat"]}"]' in lines[n - 1] and lines[n].strip().startswith("--"):
            notes[key] = lines[n].strip()
    return anchors, inputs, notes


def _verified(path, first, last, fragments):
    lines = _read(path)[first - 1:last]
    return _url(path, first, last) if all(part in "\n".join(lines) for part in fragments) else None


def _load(db, sid):
    names = dict(db.execute("SELECT id,name FROM nodes INDEXED BY by_kind WHERE sid=? AND kind='skill'", (sid,)))
    rules = {key: (json.loads(raw), source) for key, raw, source in db.execute(
        "SELECT id,props,source FROM nodes INDEXED BY by_kind WHERE sid=? AND kind='mechanic_rule'", (sid,))}
    invalid = {k for k, (p, _) in rules.items() if any(m.get("invalid") for m in p["modifiers"])}
    linked = {r[0] for r in db.execute("SELECT DISTINCT src FROM edges WHERE sid=? "
              "AND src GLOB 'mechanic_rule:*' AND rel='REFERENCES_FIELD'", (sid,))}
    missing, effects, usable, defined = set(), set(), set(), set()
    gaps = []
    for src, rel, dst, raw, source in db.execute("""
        SELECT src,rel,dst,props,source FROM edges
        WHERE sid=? AND src GLOB 'skill:*' AND rel IN ('HAS_MECHANIC','MISSING_MECHANIC')
    """, (sid,)):
        if rel == "MISSING_MECHANIC":
            effects.add(src)
            missing.add(src)
            gaps.append((src, dst, None, json.loads(raw), source))
        elif dst in rules:
            p = rules[dst][0]
            if p["modifiers"] and dst not in invalid:
                usable.add(src)
            if p["origin"] != "base":
                effects.add(src)
                defined.add(dst)
            if dst in invalid or (p["origin"] != "base" and dst not in linked):
                gaps.append((src, "stat:" + p["stat"] if p.get("stat") else dst, dst, json.loads(raw), source))
    # A bad declaration can be inactive. Fabricating an effect here would
    # incorrectly increase the number of affected skills.
    for key in sorted(invalid - {gap[2] for gap in gaps}):
        p, source = rules[key]
        gaps.append((None, "stat:" + p["stat"] if p.get("stat") else key, key, {}, source))
    checks = dict(mapped=len(missing), mechanic=len(effects - usable),
                  outputs=len(defined - linked), rule_args=len(invalid))
    anchors, inputs, notes = _source_lines(rules, gaps)
    alternatives = defaultdict(list)
    for key, (url, owner, group) in sorted(anchors.items()):
        p = rules[key][0]
        if key in linked and key not in invalid and p["modifiers"]:
            alternatives[p["stat"]].append((owner, group, key, url))
    flag_code = _verified("Modules/CalcActiveSkill.lua", 595, 601,
                          ("statValue ~= 0 and map and map.skillFlag", "skillFlags[map.skillFlag] = true"))
    constructor = _verified("Modules/Data.lua", 58, 74,
                            ("makeSkillMod(modName, modType, modVal, flags, keywordFlags, ...)",
                             "makeSkillDataMod(dataKey, dataValue, ...)"))
    defect = _verified("Data/SkillStatMap.lua", 2453, 2455, (_DEFECT,
                       'skill("Damage", nil, ModFlag.Spell, 0, { type = "PerStat", stat = "Int", div = 10 })'))
    description = _verified("Data/StatDescriptions/stat_descriptions.lua", 58714, 58741,
                            (_DEFECT, "{0}% increased Spell Damage per 10 Intelligence"))
    rows = []
    for effect, target, key, context, source in gaps:
        stat = target.removeprefix("stat:")
        group = context.get("statSet")
        flags = []
        if not key:
            flags.append("mapped")
        if effect in effects and effect not in usable:
            flags.append("mechanic")
        if key in defined and key not in linked:
            flags.append("outputs")
        if key in invalid:
            flags.append("rule_args")
        row = dict(id=target, name=stat, effect=effect, effectName=names.get(effect),
                   statSet=group, label=context.get("label"), roles=context.get("inputs", []),
                   checks=flags, rule=key, source=_location(source), proof=None,
                   kind="missing")
        for role in row["roles"]:
            pos = None if role in ("qualityStats", "altQualityStats") else group
            if anchor := inputs.get((effect, pos, stat, role)):
                row.setdefault("inputSources", {})[role] = anchor
                row.setdefault("inputSource", anchor)
        if key:
            p, where = rules[key]
            declaration = p.get("declaration")
            row["proof"] = anchors[key][0] if key in anchors else _location(where)
            if key in invalid:
                row["kind"] = "invalid"
                if (key == "mechanic_rule:shared:" + _DEFECT and where == "Data/SkillStatMap.lua:2453"
                        and constructor and defect and description):
                    row.update(source=defect, proof=constructor, description=description, proposal=_PROPOSAL)
            elif declaration in ({}, []):
                row["kind"] = "empty"
                if key in notes and p["origin"] == "shared":
                    path, n = where.split(":")
                    row["proof"] = _url(path, int(n), int(n) + 1)
            elif isinstance(declaration, dict) and declaration.get("skillFlag"):
                row.update(kind="flag", declaration=row["proof"], proof=flag_code, skillFlag=declaration["skillFlag"])
        elif other_sets := [x for x in alternatives.get(stat, ()) if x[:2] != (effect, group)]:
            # The same input ID can appear in dozens of sets. Prioritize a
            # neighbouring set of this effect and show one verifiable example.
            owner, number, other, url = min(other_sets, key=lambda x: (x[0] != effect, x))
            row.update(kind="code", proof=url, otherRule=other, otherEffect=owner, otherStatSet=number)
        rows.append(row)
    annotate_inputs(db, sid, rows, rules, defined, notes, _read, _url, _verified)
    evidence, unresolved = Counter(), Counter()
    for row in rows:
        row["evidence"] = categories(row)
        evidence.update(row["evidence"])
        if row["kind"] == "missing":
            unresolved.update(row["evidence"])
    rows.sort(key=lambda r: (_KINDS.index(r["kind"]), r["name"], r["effect"] or "", r["statSet"] or 0))
    counts = Counter(r["kind"] for r in rows)
    return dict(total=len(rows), counts={k: counts[k] for k in _KINDS}, checks=checks,
                evidence={k: evidence[k] for k in _EVIDENCE},
                missingEvidence={k: unresolved[k] for k in _EVIDENCE}), rows


def _detail(row, english):
    if row["kind"] == "invalid":
        if "proposal" in row:
            return ("skill() receives ModFlag.Spell and 0 in tag slots. The proposed mod() for increased "
                    "spell damage per 10 Intelligence needs testing." if english else
                    "skill() получает ModFlag.Spell и 0 вместо тегов. Предложенное правило mod() для "
                    "увеличения урона заклинаний за 10 интеллекта требует проверки.")
        return ("The arguments do not match the PoB constructor." if english else
                "Аргументы объявления не соответствуют конструктору PoB.")
    if row["kind"] == "empty":
        if row.get("handler") == "override":
            return ("This local empty table masks the shared showAverage mapping. "
                    "The final display mode is unverified." if english else
                    "Пустая локальная таблица перекрывает общее правило showAverage. "
                    "Итоговый режим отображения не проверен.")
        if row.get("handler") == "displayOnly":
            return ("PoB explicitly marks this empty rule as display only." if english else
                    "В PoB прямо указано, что пустое правило предназначено только для отображения.")
        if row.get("handler") == "cooldown":
            number = row["handlerValue"]
            return (f"PoB reads level.cooldown ({number:g} s) for the support and adds BASE CooldownRecovery. "
                    "The display input is in milliseconds." if english else
                    f"PoB берёт level.cooldown ({number:g} с) поддержки и добавляет BASE CooldownRecovery. "
                    "Значение для показа задано в миллисекундах.")
        if row.get("handler") == "barbs":
            target = row["handlerEffect"]
            return (f"PoB adds {target} as a separate triggered Thorns effect. The hit limit is unverified."
                    if english else f"PoB добавляет {target} как отдельный срабатывающий эффект шипов. "
                    "Расчёт ограничения числа ударов не подтверждён.")
        return ("statMap explicitly declares an empty table {}." if english else
                "В statMap явно указана пустая таблица {}.")
    if row["kind"] == "flag":
        name = row["skillFlag"]
        if english:
            return f"statMap declares skillFlag = {name}. " + (
                "PoB sets the flag for nonzero input." if row["proof"] else "Flag handling is unverified.")
        return f"В statMap задан skillFlag = {name}. " + (
            "PoB включает флаг при ненулевом входе." if row["proof"] else "Код применения не проверен.")
    if row["kind"] == "code":
        owner, number = row["otherEffect"], row["otherStatSet"]
        if extra := row.get("inherited"):
            field, op, value = extra["field"], extra["operation"], extra["value"]
            return (f"PoB merges GlobalEffect from set {number}. At the sampled level and quality "
                    f"the input to {op} {field} is {value:g}." if english else
                    f"PoB учитывает GlobalEffect из набора {number}. При указанных уровне и качестве "
                    f"вход для {op} {field} равен {value:g}.")
        return (f"{owner}, stat set {number}, defines a rule for this ID. Its applicability to the "
                "selected stat set is unverified." if english else
                f"Правило для этого ID есть в {owner}, набор {number}. "
                "Применимость к выбранному набору не подтверждена.")
    if flag := row.get("contextFlag"):
        return (f"This set also declares baseFlags.{flag}. Its link to the input ID is unverified." if english else
                f"В этом наборе также указан baseFlags.{flag}. Связь флага с входным ID не подтверждена.")
    if row.get("meaning"):
        return ("The text describes the input. Its calculation rule is unverified." if english else
                "Найдено описание входа. Правило его применения в расчёте не подтверждено.")
    return ("No verified rule for this input and stat set." if english else
            "Для этого входа и набора нет подтверждённого правила.")


def mechanic_review(db, sid, *, key="", offset=0, limit=40, in_english=False):
    """One bounded page for the current release. Never load a historic graph."""
    if (type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100
            or not isinstance(key, str) or len(key) > 512):
        raise ValueError("Проверь параметры списка механик.")
    stamp = db.execute("SELECT patch,pob,revision,digest FROM snapshots WHERE sid=?", (sid,)).fetchone()
    if not stamp or tuple(stamp[:3]) != (CURRENT.game, CURRENT.pob, CURRENT.revision):
        return {"available": False}
    # The same PoB revision can have older, incomplete graph imports.
    active = db.execute("SELECT sid FROM activations JOIN snapshots USING(sid) "
                        "WHERE patch=? ORDER BY event DESC LIMIT 1", (CURRENT.game,)).fetchone()
    if not active or active[0] != sid:
        return {"available": False}
    digest = stamp[3]
    with _LOCK:
        if digest not in _CACHE:
            entry = _load(db, sid)
            _CACHE.clear()
            _CACHE[digest] = entry
        summary, rows = _CACHE[digest]
    key = key.strip()
    if key in _KINDS:
        rows = [r for r in rows if r["kind"] == key]
    elif key in _CHECKS:
        rows = [r for r in rows if key in r["checks"]]
    elif key in _EVIDENCE:
        rows = [r for r in rows if key in r["evidence"]]
    elif key:
        rows = [r for r in rows if key in (r["id"], r["name"], r["effect"], r["rule"])]
    page = deepcopy(rows[offset:offset + limit])
    for row in page:
        row["detail"] = _detail(row, in_english)
        row["valueText"] = value_text(row, in_english)
    return dict(available=True, **deepcopy(summary), matched=len(rows), offset=offset,
                more=offset + limit < len(rows), rows=page)
