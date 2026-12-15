"""Exhaustive local equipment search with an optional second PoB scenario."""

import base64
from decimal import Decimal
from itertools import product
import json
import math
import re
import subprocess
from xml.etree import ElementTree as ET
import zlib

from .calculator import (MAX_CODE, SLOTS, _MESSAGES, _active, _attribute_warnings, _mod_warnings,
                         _prepare, _validate_item, _verify_import)
from .engine import _calculate
from .mathcheck import check_snapshot
from . import optimizer_tree


MAX_ITEMS = 20
MAX_EVALUATIONS = 64
OBJECTIVES = ("TotalDPS", "AverageDamage", "FullDPS", "TotalDot", "Life", "EnergyShield",
              "TotalEHP", "PhysicalMaximumHitTaken", "EffectiveMovementSpeedMod")
LIMITS = OBJECTIVES + ("FireResist", "ColdResist", "LightningResist", "ChaosResist",
                       "Armour", "Evasion", "ManaUnreserved", "SpiritUnreserved",
                       "LifeUnreserved", "HitChance", "BlockChance",
                       "FireMaximumHitTaken", "ColdMaximumHitTaken", "LightningMaximumHitTaken",
                       "ChaosMaximumHitTaken")


def _number(value, low=0):
    if type(value) not in (int, float) or not low <= value <= 10**12:
        raise ValueError(f"Требуется число от {low} до 10¹².")
    return value


def _cost(value):
    cost = Decimal(str(_number(value)))
    if cost.as_tuple().exponent < -10:
        raise ValueError("Укажи цену с точностью до 10 знаков после запятой.")
    return cost


def _gear_options(items: list, allow_empty=False):
    """Validate each row once. A zero in every group keeps the original slot."""
    if not isinstance(items, list) or len(items) > MAX_ITEMS or (not items and not allow_empty):
        raise ValueError(f"Добавь от 1 до {MAX_ITEMS} предметов.")
    by_slot, choices, prices = {}, [], {}
    for i, row in enumerate(items, 1):
        if not isinstance(row, dict):
            raise ValueError(f"Проверь предмет №{i}.")
        try:
            slot = row.get("slot")
            item = _validate_item(row.get("item"), slot)
            if not item:
                raise ValueError("Вставь текст предмета.")
            prices[i] = _cost(row.get("cost"))
        except ValueError as exc:
            raise ValueError(f"№{i} · {exc}") from None
        by_slot.setdefault(slot, [0]).append(i)
        choices.append({"slot": slot, "item": item})
    groups = [by_slot[slot] for slot in SLOTS if slot in by_slot]
    return choices, groups, prices


def _plans(items: list, budget: Decimal, scenarios: int, allow_empty=False) -> tuple[list, list, int]:
    choices, groups, prices = _gear_options(items, allow_empty)
    total = math.prod(map(len, groups))
    plans = []
    for group in product(*groups):
        # 0 keeps the original slot, including an empty one.
        ids = [i for i in group if i]
        price = sum((prices[i] for i in ids), Decimal(0))
        if price <= budget:
            plans.append({"ids": ids, "cost": float(price)})
            if len(plans) * scenarios > MAX_EVALUATIONS:
                raise ValueError(f"Слишком много сочетаний. В бюджете допускается до "
                                 f"{MAX_EVALUATIONS // scenarios} комплектов вместе с исходным. "
                                 "Сократи список или бюджет.")
    return choices, plans, total


def _alternative(xml: bytes, enemy: str) -> bytes:
    if enemy == "":
        return b""
    if enemy not in ("None", "Boss", "Pinnacle", "Uber"):
        raise ValueError("Неизвестный тип противника.")
    root = ET.fromstring(xml)
    config = root.find("Config")
    if config is None:
        config = ET.SubElement(root, "Config", activeConfigSet="1")
        ET.SubElement(config, "ConfigSet", id="1")
    target = _active(config, "ConfigSet")
    for entry in target.findall("Input"):
        if entry.get("name") == "enemyIsBoss":
            target.remove(entry)
    ET.SubElement(target, "Input", name="enemyIsBoss", string=enemy)
    return ET.tostring(root, encoding="utf-8")


def _utility_mods(mods):
    """Only unmodelled charge recovery and charm triggers, never their actual buffs."""
    known = []
    for mod in mods:
        slot, line = mod["slot"], mod["line"]
        charm = slot in ("Charm 1", "Charm 2", "Charm 3")
        trigger = charm and re.fullmatch(r"Used when you take (?:Cold|Fire|Lightning|Chaos) damage from a Hit", line)
        charge = (charm or slot in ("Flask 1", "Flask 2")) and re.fullmatch(
            r"[1-9][0-9]?% Chance to gain a charge when you kill an enemy", line)
        if mod["partial"] or not (trigger or charge):
            return None
        known.append((slot, line))
    return sorted(known)


class _BatchTimeout(RuntimeError):
    """A long search can split this batch and retry without skipping candidates."""


def _run(xml: bytes, other: bytes, choices: list, plans: list, export=False, scan=False, passive_advice=False,
         *, cancel=None):
    changes = [{key: entry["id"] for key, entry in plan["tree"].items()} if plan.get("tree")
               else False for plan in plans]
    job = {"combinations": [p["ids"] for p in plans], "items": choices, "export": export,
           "moves": changes, "scan": scan, "layouts": [p.get("layout", False) for p in plans]}
    payload = b"\0".join((xml, other, json.dumps(job, ensure_ascii=False).encode()))
    try:
        rows = (_calculate(-2, payload) if cancel is None else _calculate(-2, payload, cancel=cancel))["results"]
    except subprocess.TimeoutExpired:
        raise _BatchTimeout("PoB не успел проверить все сочетания за минуту. Сократи список.") from None
    except (RuntimeError, ValueError, OSError):
        raise RuntimeError("PoB не завершил проверку комплектов. Проверь экспорт и локальный движок.") from None
    if len(rows) != len(plans) or any(len(row) != 1 + bool(other) for row in rows):
        raise RuntimeError("PoB вернул неполные данные. Результат отклонён.")
    # Compare complete modifier records before warning text is truncated or translated.
    base = rows[0][0]
    utility = _utility_mods(base.get("unsupported", [])) if passive_advice else None
    for plan, scenarios in zip(plans, rows, strict=True):
        for i, result in enumerate(scenarios):
            if "error" in result:
                if result["error"] == "load":
                    raise ValueError(_MESSAGES["load"])
                continue
            if not plan["ids"] and not plan.get("tree"):
                _verify_import(other if i else xml, result)
            warnings = result["warnings"]
            warnings.extend(check_snapshot(result))
            _attribute_warnings(result["stats"], "Комплект", warnings)
            if utility:
                result["unchangedUtility"] = (not warnings and result["items"] == base["items"]
                                              and _utility_mods(result["unsupported"]) == utility)
            warnings.extend(_mod_warnings(result, "Комплект"))
            result["warnings"] = sorted(set(warnings))
    return rows


def _problems(result: dict, original: dict, objective: str, minima: dict, strict: bool,
              *, clear_offhand=False):
    if result.get("error") == "passive":
        return ["После возврата узел недоступен за одно очко."]
    if "error" in result:
        return [_MESSAGES[result["error"]]]
    stats = result["stats"]
    reasons = []
    if (result["disabled"] or result["skill"] != original["skill"]
            or result.get("skillId") != original.get("skillId")):
        reasons.append("Основное умение сменилось или недоступно.")
    if any(result.get(key) != original.get(key) for key in ("level", "enemyLevel", "enemy", "weaponSet")):
        reasons.append("Изменились условия расчёта.")
    missing = original["items"].keys() - result["items"].keys()
    if clear_offhand:
        missing.discard("Weapon 2")
    if missing:
        reasons.append("Снято без замены " + ", ".join(sorted(missing)) + ".")
    if result["requiredLevel"] > result["level"]:
        reasons.append(f'Нужен уровень {result["requiredLevel"]}.')
    for key in ("Str", "Dex", "Int"):
        if stats.get(key, 0) < stats.get("Req" + key, 0):
            reasons.append(f'Не хватает {key} ({stats.get(key, 0):g} из {stats["Req" + key]:g}).')
    if result["crosscheck"]["failed"]:
        reasons.append("Расхождение при сверке с PoB.")
    if objective in result["crosscheck"]["skipped"]:
        reasons.append(f"Для {objective} не хватает данных сверки.")
    stable_utility = original.get("unchangedUtility") and result.get("unchangedUtility")
    if strict and not stable_utility and (result["warnings"] or original.get("unchangedUtility")):
        reasons.append("Есть предупреждения PoB.")
    if objective not in stats:
        reasons.append(f"PoB не вернул {objective}.")
    for key, threshold in minima.items():
        if key not in stats:
            reasons.append(f"PoB не вернул {key}.")
        elif stats[key] < threshold:
            reasons.append(f"{key} ниже порога ({stats[key]:g} < {threshold:g}).")
    return reasons


def _rank(plans, rows, objective, minima, strict, point_limit=None):
    originals = rows[0]
    feasible, rejected = [], []
    for plan, scenarios in zip(plans, rows, strict=True):
        reasons, warnings = [], []
        for i, result in enumerate(scenarios):
            issues = _problems(result, originals[i], objective, minima, strict)
            if point_limit is not None and not result.get("error"):
                issues.extend(optimizer_tree.verify(plan, originals[i], result, point_limit))
            label = "" if len(scenarios) == 1 else ("Экспорт" if i == 0 else "Второй бой") + " · "
            reasons.extend(label + issue for issue in issues)
            warnings.extend(label + warning for warning in result.get("warnings", []))
        entry = {**plan, "warnings": warnings}
        if reasons:
            rejected.append({**entry, "reasons": list(dict.fromkeys(reasons))})
            continue
        values = [s["stats"][objective] for s in scenarios]
        feasible.append({**entry, "values": values, "score": min(values), "scenarios": scenarios})
    # Equal results favour lower cost, then fewer changes and stable input order.
    feasible.sort(key=lambda r: (-r["score"], r["cost"], "refund" in r.get("tree", {}),
                                 "tree" in r, len(r["ids"]), r["ids"]))
    # Only strictly cheaper alternatives can be useful on the score/cost frontier.
    cheapest = math.inf
    for entry in feasible:
        entry["frontier"] = entry["cost"] < cheapest
        cheapest = min(cheapest, entry["cost"])
    return feasible, rejected


def _same(a, b):
    if b.get("error"):
        return False
    keys = ("level", "skill", "skillId", "className", "ascendancy", "enemy", "enemyLevel", "weaponSet",
            "items", "disabled", "requiredLevel", "warnings", "showAverage", "passives",
            "mainGroup", "groupSkill", "weaponTypes")
    return (all(a.get(k) == b.get(k) for k in keys)
            and a["stats"].keys() == b["stats"].keys()
            and all(math.isclose(v, b["stats"][k], rel_tol=1e-8, abs_tol=1e-6)
                    for k, v in a["stats"].items()))


def _confirm(xml, other, choices, winner, enemy, *, run=None):
    """Rebuild the exact winner in a new worker, then re-import its saved XML."""
    repeat = (run or _run)(xml, other, choices, [winner], export=True)[0]
    if not all(_same(a, b) for a, b in zip(winner["scenarios"], repeat, strict=True)):
        raise RuntimeError("Повторный расчёт изменил результаты. Рекомендация отклонена.")
    return _reimport(repeat, repeat[0].get("xml"), enemy, run=run)


def _reimport(repeat, saved_xml, enemy, *, run=None):
    """Re-open the engine export in a separate clean process and check every profile."""
    if not saved_xml:
        raise RuntimeError("Не удалось сохранить проверяемый билд.")
    saved = _prepare(saved_xml)
    loaded = (run or _run)(saved, _alternative(saved, enemy), [], [{"ids": []}])[0]
    if not all(_same(a, b) for a, b in zip(repeat, loaded, strict=True)):
        raise RuntimeError("Повторный импорт изменил результаты. Рекомендация отклонена.")
    code = base64.urlsafe_b64encode(zlib.compress(saved)).decode("ascii")
    return {"verified": True, "code": code if len(code) <= MAX_CODE else None}


_SET_SLOTS = (
    ("dualMain", "Weapon 1", "One Hand Sword", "Первый одноручный меч"),
    ("dualOff", "Weapon 2", "One Hand Sword", "Второй одноручный меч"),
    ("twoHand", "Weapon 1", "Two Hand Sword", "Двуручный меч"),
)
_SET_ERRORS = {
    **_MESSAGES,
    **{key: f"«{label}» — нужна база {kind}." for key, _, kind, label in _SET_SLOTS},
    "occupied": "PoB оставил предмет во второй руке двуручного комплекта.",
    "lost": "PoB изменил другой занятый слот. Сравнение исключено.",
}


def _set_result(layout, original, scenarios, strict, enemy):
    saved = scenarios[0].get("xml")
    values, warnings, reasons = [], [], []
    two = layout == "twoHand"
    expected = ({"Weapon 1": "Two Hand Sword"} if two else
                {"Weapon 1": "One Hand Sword", "Weapon 2": "One Hand Sword"})
    for i, (base, row) in enumerate(zip(original, scenarios, strict=True)):
        row.pop("xml", None)
        prefix = ("Второй бой · " if i else "Экспорт · ") if enemy else ""
        values.append(row.get("stats", {}).get("TotalDPS"))
        if row.get("error"):
            reasons.append(prefix + _SET_ERRORS.get(row["error"], _MESSAGES["load"]))
            continue
        issues = _problems(row, base, "TotalDPS", {}, strict, clear_offhand=two)
        if row["weaponTypes"] != expected:
            issues.append("PoB применил другой набор предметов.")
        if any(row.get(k) != base.get(k) for k in ("mainGroup", "groupSkill", "className", "ascendancy")):
            issues.append("Изменилась группа умения или класс.")
        if not row["passives"]["connected"] or any(
            row["passives"][k] != base["passives"][k] for k in ("paid", "weapon", "asc", "secondary")
        ):
            issues.append("Не удалось сохранить исходное распределение пассивок.")
        for key, name in base["items"].items():
            if key not in ("Weapon 1", "Weapon 2") and row["items"].get(key) != name:
                issues.append(f"Изменилась экипировка в слоте {key}.")
        warnings.extend(prefix + w for w in row["warnings"])
        reasons.extend(prefix + issue for issue in issues)
    entry = {"id": layout, "scenarios": [] if any(s.get("error") for s in scenarios) else scenarios,
             "values": values, "warnings": list(dict.fromkeys(warnings)),
             "reasons": list(dict.fromkeys(reasons)), "score": None, "code": None,
             "eligible": False, "verified": False}
    if not reasons:
        try:
            entry.update(_reimport(scenarios, saved, enemy))
        except (ValueError, RuntimeError) as exc:
            entry["reasons"].append(f"Не пройдена проверка повторным импортом. {exc}")
        else:
            entry.update(eligible=True, score=min(values))
    return entry


def _compare_sets(payload):
    if set(payload) - {"mode", "build", "enemy", "strict", "dualMain", "dualOff", "twoHand"}:
        raise ValueError("Проверь поля сравнения комплектов.")
    strict = payload.get("strict", True)
    if type(strict) is not bool:
        raise ValueError("Неизвестный режим проверки.")
    enemy = payload.get("enemy", "")
    xml = _prepare(payload.get("build"))
    other = _alternative(xml, enemy)
    choices = []
    for key, slot, kind, label in _SET_SLOTS:
        try:
            item = _validate_item(payload.get(key), slot)
            if not item:
                raise ValueError("Вставь полный текст предмета.")
        except ValueError as exc:
            raise ValueError(f"{label} · {exc}") from None
        choices.append({"item": item, "slot": slot, "expectedType": kind, "role": key})
    plans = [{"ids": []}, {"ids": [1, 2], "layout": "dual"}, {"ids": [3], "layout": "twoHand"}]
    original, dual, two_hand = _run(xml, other, choices, plans, export=True)
    if any(s.get("error") for s in original) or (other and original[1].get("enemy") != enemy):
        raise ValueError("Не удалось воспроизвести условия боя в PoB.")
    for row in original:
        row.pop("xml", None)
    variants = [_set_result("dual", original, dual, strict, enemy),
                _set_result("twoHand", original, two_hand, strict, enemy)]
    verified = all(v["verified"] for v in variants)
    winner = None
    if verified and not math.isclose(variants[0]["score"], variants[1]["score"], rel_tol=1e-8, abs_tol=1e-6):
        winner = max(variants, key=lambda v: v["score"])["id"]
    return {"mode": "sets", "objective": "TotalDPS", "original": original,
            "variants": variants, "winner": winner, "verified": verified}


def _settings(payload):
    xml = _prepare(payload.get("build"))
    objective = payload.get("objective", "TotalDPS")
    minima = payload.get("minima", {})
    strict = payload.get("strict", True)
    enemy = payload.get("enemy", "")
    if objective not in OBJECTIVES or type(strict) is not bool:
        raise ValueError("Проверь цель и режим проверки.")
    if not isinstance(minima, dict) or any(k not in LIMITS for k in minima):
        raise ValueError("Неизвестное ограничение.")
    for value in minima.values():
        _number(value, -10**6)
    return xml, objective, minima, strict, enemy


def optimize(payload: dict) -> dict:
    if isinstance(payload, dict) and payload.get("mode") == "sets":
        return _compare_sets(payload)
    if not isinstance(payload, dict) or set(payload) - {
        "build", "items", "budget", "minima", "objective", "enemy", "strict", "tree", "passiveAdvice"
    }:
        raise ValueError("Проверь поля запроса оптимизации.")
    xml, objective, minima, strict, enemy = _settings(payload)
    tree = payload.get("tree")
    if tree is not None and (not isinstance(tree, dict) or set(tree) - {"mode", "limit", "refund", "target"}
                             or tree.get("mode") not in ("inspect", "add", "swap")):
        raise ValueError("Неизвестный режим подбора пассивок.")
    advice = payload.get("passiveAdvice", False)
    if type(advice) is not bool or advice and (not strict or objective != "TotalDPS" or enemy != ""
                                              or payload.get("items") != [] or not tree or tree["mode"] != "add"):
        raise ValueError("Проверь цель и режим проверки.")
    if tree:
        inspected = _run(xml, b"", [], [{"ids": []}], scan=True)[0][0]
        info = optimizer_tree.describe(inspected)
        if tree["mode"] == "inspect":
            return {"tree": info}
    other = _alternative(xml, enemy)
    scenarios = 1 + bool(other)
    choices, plans, total = _plans(payload.get("items"), _cost(payload.get("budget")), scenarios,
                                   allow_empty=bool(tree))
    if tree:
        plans, count = optimizer_tree.expand(tree, info, plans, MAX_EVALUATIONS // scenarios)
        total *= count
    rows = _run(xml, other, choices, plans, passive_advice=advice)
    if any(s.get("error") for s in rows[0]) or other and rows[0][1].get("enemy") != enemy:
        raise ValueError("Не удалось воспроизвести условия боя в PoB.")
    valid, rejected = _rank(plans, rows, objective, minima, strict, tree["limit"] if tree else None)
    report = {"objective": objective, "total": total, "evaluated": len(plans),
              "overBudget": total - len(plans), "original": rows[0], "rejected": rejected,
              "ranked": valid, "verified": False}
    if valid:
        report.update(_confirm(xml, other, choices, valid[0], enemy))
    return report
