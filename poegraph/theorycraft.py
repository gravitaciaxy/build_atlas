"""Compare one extra support at a time in disposable, independently loaded PoB builds."""
from collections import Counter
import json
import math
import subprocess
from xml.etree import ElementTree as ET

from .adaptive import _cuttable_support, _gem
from .calculator import (_active, _attribute_warnings, _MESSAGES, _mod_warnings, _prepare,
                         _verify_import)
from .engine import _calculate
from .mathcheck import check_snapshot
from .optimizer import _alternative
from .skill_roles import enabled_gems, socket_groups


_INVALID = "Выбери от одной до трёх разных поддержек для активного умения."
_GROUP = "Для сравнения нужна активная группа с основным камнем и местом под поддержку."
_FAILED = "PoB не завершил сравнение поддержек. Проверь сборку и повтори расчёт."
_CHANGED = "Не удалось воспроизвести условия боя в PoB."
_STATS = ("TotalDPS", "CombinedDPS", "ManaCostPerSecond", "ManaCost", "ManaRegen", "TotalEHP")


def probes(builds):
    """Run a bounded series in a single worker. Revalidate each generated XML."""
    if not 1 <= len(builds) <= 16:
        raise ValueError(_INVALID)
    sources = [_prepare(build) for build in builds]
    job = json.dumps({"probes": [s.decode("utf8") for s in sources]}, ensure_ascii=False)
    try:
        rows = _calculate(-2, b"\0\0" + job.encode("utf8"))["results"]
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
        raise RuntimeError(_FAILED) from None
    if len(rows) != len(sources):
        raise RuntimeError(_FAILED)
    for xml, row in zip(sources, rows, strict=True):
        if row.get("error"):
            raise ValueError(_MESSAGES["load"])
        _verify_import(xml, row)
        row["identity"] = (row["selected"], sorted(row["allocated"]))
        warnings = row["warnings"]
        warnings.extend(check_snapshot(row))
        warnings.extend(_mod_warnings(row, "В билде"))
        _attribute_warnings(row["stats"], "В билде", warnings)
        if row["requiredLevel"] > row["level"]:
            warnings.append(f'Для экипировки нужен уровень {row["requiredLevel"]}.')
        row["warnings"] = sorted(set(warnings))
    return rows


def gem_node(gem, level=1):
    return ET.Element("Gem", nameSpec=gem["name"], gemId=gem["gameId"],
                      variantId=gem["variantId"], skillId=gem["grantedEffectId"],
                      level=str(level), quality="0", enabled="true")


def _variants(db, sid, root, index, names):
    groups = socket_groups(root)
    if type(index) is not int or not 1 <= index <= len(groups):
        raise ValueError(_GROUP)
    group = groups[index - 1]
    items = root.find("Items")
    current = _active(items, "ItemSet").get("weaponSet", "1") if items is not None else "1"
    gems = enabled_gems(group, int(current)) if current in ("1", "2", "3") else []
    # Don't count disabled gems as free sockets or displace existing links.
    if not gems or len(group.findall("Gem")) >= 6:
        raise ValueError(_GROUP)
    active = _gem(db, sid, gems[0])
    if not active or active[1].get("gemType") == "Support":
        raise ValueError(_GROUP)
    families = set()
    for node in gems[1:]:
        existing = _gem(db, sid, node)
        if not existing or not existing[1].get("gemFamily"):
            raise ValueError(_GROUP)
        families.add(existing[1]["gemFamily"])
    yield None, ET.tostring(root, encoding="utf-8")
    for name in names:
        resolved = _gem(db, sid, {"nameSpec": name})
        if not resolved or not _cuttable_support(resolved[1]) or resolved[1]["gemFamily"] in families:
            raise ValueError(_INVALID)
        gem = resolved[1]
        node = gem_node(gem)
        group.append(node)
        yield gem["grantedEffectId"], ET.tostring(root, encoding="utf-8")
        group.remove(node)


def _measurement(base, trial, effect):
    if any(base.get(k) != trial.get(k) for k in (
            "identity", "skillId", "skill", "className", "ascendancy", "level", "weaponSet",
            "mainGroup", "groupSkill", "enemy", "enemyLevel")):
        raise ValueError(_CHANGED)
    warnings = sorted(set(base["warnings"] + trial["warnings"]))
    if effect:
        expected = Counter(base["applied"]) + Counter([effect])
        if trial["disabled"] or not expected <= Counter(trial["applied"]):
            return {"applied": False, "warnings": warnings}
    stats = {k: trial["stats"][k] for k in _STATS if k in trial["stats"]}
    checked = {r["stat"] for r in trial["crosscheck"]["checks"] if r["ok"]}
    result = dict(applied=True, stats=stats, warnings=warnings, checks=len(checked),
                  failed=trial["crosscheck"]["failed"],
                  unchecked=sorted(stats.keys() - checked))
    # The unrounded PoB values may still be useful when the gear is incomplete.
    # Withhold deltas if a warning affects either side, or a check failed.
    baseline_checked = any(c["ok"] and c["stat"] == "CombinedDPS" for c in base["crosscheck"]["checks"])
    if (not warnings and not base["crosscheck"]["failed"] and not trial["crosscheck"]["failed"]
            and baseline_checked and "CombinedDPS" in checked):
        before = base["stats"].get("CombinedDPS")
        after = stats.get("CombinedDPS")
        if before and before > 0 and after is not None:
            delta = 100 * (after / before - 1)
            if math.isfinite(delta):
                result["change"] = delta
    return result


def compare_supports(db, sid, payload):
    if not isinstance(payload, dict) or set(payload) != {"build", "group", "supports"}:
        raise ValueError(_INVALID)
    names = payload["supports"]
    if (not isinstance(names, list) or not 1 <= len(names) <= 3
            or not all(isinstance(s, str) and 0 < len(s) <= 120 for s in names)
            or len(set(names)) != len(names)):
        raise ValueError(_INVALID)
    root = ET.fromstring(_prepare(payload["build"]))
    index = payload["group"]
    cases = list(_variants(db, sid, root, index, names))
    enemies = ("None", "Boss")
    rows = probes([_alternative(xml, enemy).decode("utf8") for _, xml in cases for enemy in enemies])
    base = rows[:2]
    if any(r["mainGroup"] != index or r["disabled"] or r.get("enemy") != enemy
           for r, enemy in zip(base, enemies, strict=True)):
        raise ValueError(_CHANGED)
    result = []
    for i, (effect, _) in enumerate(cases):
        scenarios = [_measurement(b, rows[i * 2 + j], effect) for j, b in enumerate(base)]
        result.append(dict(support=names[i - 1] if i else None, scenarios=scenarios))
    return {"skill": base[0]["skill"], "enemyLevels": [r["enemyLevel"] for r in base], "rows": result}
