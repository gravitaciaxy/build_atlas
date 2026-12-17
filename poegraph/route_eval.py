"""Verify ordered passive routes in one isolated PoB process at a fixed level."""

import json
import subprocess
from xml.etree import ElementTree as ET

from .calculator import _MESSAGES, _attribute_warnings, _mod_warnings, _prepare, _verify_import
from .engine import _calculate
from .mathcheck import check_snapshot
from .optimizer import _problems, _utility_mods
from .optimizer_tree import describe
from .role_check import MISSING_DPS, defences, stable_warnings, valid_dps


_ATTRIBUTES = ("Strength", "Dexterity", "Intelligence")
_INVALID = "Проверь поля запроса оптимизации."
_INCOMPLETE = "PoB вернул неполные данные. Результат отклонён."
_UNAVAILABLE = "Узел недоступен в текущем дереве. Обнови список."
_CHANGED = "Состав или связность дерева изменились сверх заданного шага."


def _validate(plans, ascendancy, *, forecast=False):
    if not isinstance(plans, list) or not 1 <= len(plans) <= (114 if forecast else 12):
        raise ValueError(_INVALID)
    routes, names = [], []
    for plan in plans:
        if ascendancy:
            if (not isinstance(plan, dict) or set(plan) != {"ascendancy", "path"}
                    or not isinstance(plan["ascendancy"], str) or not 1 <= len(plan["ascendancy"]) <= 64
                    or not isinstance(plan["path"], list) or not 1 <= len(plan["path"]) <= 8):
                raise ValueError(_INVALID)
            names.append(plan["ascendancy"])
            plan = [{"op": "add", "id": node} for node in plan["path"]]
        if not isinstance(plan, list) or not 1 <= len(plan) <= (21 if forecast else 9):
            raise ValueError(_INVALID)
        for move in plan:
            if (not isinstance(move, dict) or move.keys() - {"op", "id", "attr"}
                    or move.get("op") not in ("add", "refund", "attribute")
                    or type(move.get("id")) is not int or not 0 <= move["id"] <= 2**32 - 1
                    or ("attr" in move and (move["attr"] not in _ATTRIBUTES or move["op"] == "refund"))
                    or (move["op"] == "attribute" and "attr" not in move)):
                raise ValueError(_INVALID)
        ops = [move["op"] for move in plan]
        if not ascendancy and (ops.count("refund") > 1 or ops.count("attribute") > 1
                               or ops.count("add") - ops.count("refund") > (18 if forecast else 6)):
            raise ValueError(_INVALID)
        routes.append(plan)
    if forecast:
        # Milestones share the same ordered prefixes. Bound the work AFTER
        # packing, before launching the isolated worker.
        if len({_route_key(route) for route in routes}) != len(routes):
            raise ValueError(_INVALID)
        unique = _pack(routes, names)[0]["routes"]
        if len(unique) > 6 or sum(map(len, unique)) > 114:
            raise ValueError(_INVALID)
    return routes, names


def _route_key(route):
    return tuple((move["op"], move["id"], move.get("attr")) for move in route)


def _pack(routes, names):
    # A basic path is often also the prefix of a refund or attribute proposal.
    # The worker returns all intermediate snapshots, so compute it only once.
    job = {"routes": []}
    if names:
        job["ascendancies"] = []
    sources, prefixes = [None] * len(routes), {}
    for i in sorted(range(len(routes)), key=lambda index: -len(routes[index])):
        name = names[i] if names else ""
        key = _route_key(routes[i])
        if (name, key) not in prefixes:
            for n in range(1, len(key) + 1):
                prefixes[name, key[:n]] = len(job["routes"])
            job["routes"].append(routes[i])
            if names:
                job["ascendancies"].append(name)
        sources[i] = prefixes[name, key]
    return job, sources


def _batch(xml, routes, names):
    job, sources = _pack(routes, names)
    try:
        data = _calculate(-2, b"\0".join((xml, b"", json.dumps(job).encode())))
    except subprocess.TimeoutExpired:
        raise RuntimeError("PoB не успел завершить расчёт за минуту.") from None
    except (RuntimeError, ValueError, OSError):
        raise RuntimeError("Ошибка расчёта PoB2. Проверь экспорт и наличие локального движка.") from None
    if data.get("error") == "load":
        raise ValueError(_MESSAGES["load"])
    if not data.get("base") or len(data.get("results", [])) != len(job["routes"]):
        raise RuntimeError(_INCOMPLETE)
    # Validate each complete worker response before extracting shared prefixes.
    # Otherwise slicing can hide an extra step or a truncated longer route.
    for route, row in zip(job["routes"], data["results"], strict=True):
        if (not isinstance(row, list) or not row or len(row) > len(route)
                or any(not isinstance(step, dict) for step in row)
                or any("error" in step for step in row[:-1])
                or len(row) < len(route) and "error" not in row[-1]):
            raise RuntimeError(_INCOMPLETE)
    # Keep identical steps shared. _evaluate checks each PoB snapshot once,
    # then checks each transition against the corresponding requested move.
    rows = [data["results"][source][:len(route)] for source, route in zip(sources, routes, strict=True)]
    return data["base"], rows


def _check(row, base, objective, utility, raw_base=None):
    # check_snapshot consumes selected/allocated. Preserve equipment identity first.
    row["slots"] = row["selected"]
    warnings = row["warnings"]
    if raw_base is not None:
        row["stableWarnings"] = stable_warnings(row, raw_base)
    checks = check_snapshot(row)
    _attribute_warnings(row["stats"], "В билде", checks)
    if raw_base is not None and checks:
        row["stableWarnings"] = False
    warnings.extend(checks)
    if utility:
        row["unchangedUtility"] = (not warnings and row["items"] == base["items"]
                                   and _utility_mods(row["unsupported"]) == utility)
    warnings.extend(_mod_warnings(row, "В билде"))
    row["warnings"] = sorted(set(warnings))
    issues = _problems(row, base, objective, {}, True)
    if raw_base is not None:
        if objective != "TotalDPS" and "TotalDPS" in row["crosscheck"]["skipped"]:
            issues.append("Для TotalDPS не хватает данных сверки.")
        if not valid_dps(row["stats"].get("TotalDPS")):
            issues.append(MISSING_DPS)
        try:
            defences(row["stats"])
        except ValueError as exc:
            issues.append(str(exc))
    if row["slots"] != base["slots"] or row["items"] != base["items"]:
        issues.append("PoB применил другой набор предметов.")
    if any(row[key] != base[key] for key in ("className", "mainGroup", "groupSkill")):
        issues.append("Изменилась группа умения или класс.")
    return issues


def _tree_issues(before, after, move, asc, maximum):
    paid, choices = set(before["paid"]), dict(before["choices"])
    node, op = move["id"], move["op"]
    if (node in paid) == (op == "add"):
        return [_UNAVAILABLE]
    if op == "refund":
        paid.remove(node)
        choices.pop(str(node), None)
    elif op == "add":
        paid.add(node)
    elif str(node) not in choices or move["attr"] == choices[str(node)]:
        return [_UNAVAILABLE]
    if "attr" in move:
        choices[str(node)] = move["attr"]
    if not after["connected"] or paid != set(after["paid"]) or choices != after["choices"]:
        return [_CHANGED]
    if (any(before[k] != after[k] for k in ("weapon", "secondary"))
            or after["asc"] != before["asc"] + int(asc) or after["asc"] > 8):
        return ["Изменились очки наборов или восхождения."]
    cost = int(op == "add" and not asc) - int(op == "refund")
    if after["spent"] != before["spent"] + cost:
        return ["PoB списал другое число очков."]
    if after["spent"] > maximum + after["extra"] or after["extra"] < before["extra"]:
        return ["Лимит очков пассивок превышен."]
    return []


def _rejected(reasons, step, warnings):
    return dict(ok=False, reasons=reasons, failedStep=step, warnings=warnings, stats={}, delta={}, steps=[])


def _evaluate(build, plans, focus, ascendancy, *, role=None, forecast=False):
    routes, names = _validate(plans, ascendancy, forecast=forecast)
    root = ET.fromstring(_prepare(build))
    character = root.find("Build")
    character.set("characterLevelAutoMode", "false")
    xml = ET.tostring(root, encoding="utf-8")
    base, rows = _batch(xml, routes, names)
    _verify_import(xml, base)
    if base["level"] != int(character.get("level")):
        raise ValueError("Изменились условия расчёта.")
    if role and (role["group"] != base["mainGroup"] or role["skill"] != base["skill"]
                 or role["enemy"] != base.get("enemy")):
        raise ValueError("Не удалось воспроизвести условия боя в PoB.")
    p = base["passives"]
    # describe checks current-level feasibility. Forecasts can spend future
    # points up to the level-100 cap without adding level-derived stats.
    limits = describe({**base, "passives": dict(p, targets=[], refunds=[])})
    maximum = limits["maximum"] + 100 - base["level"] - p["extra"]
    objective = "TotalEHP" if focus in ("defense", "TotalEHP") else "TotalDPS"
    utility = _utility_mods(base["unsupported"])
    raw_base = {k: list(base[k]) if k != "items" else base[k]
                for k in ("warnings", "unsupported", "items")} if role else None
    initial = _check(base, base, objective, utility, raw_base)
    candidates = []
    checked = {}
    for i, (route, row) in enumerate(zip(routes, rows, strict=True)):
        if initial:
            candidates.append(_rejected(initial, 0, base["warnings"]))
            continue
        if not row or len(row) > len(route) or (len(row) < len(route) and "error" not in row[-1]):
            raise RuntimeError(_INCOMPLETE)
        previous, steps = p, []
        expected_asc = names[i] if names else base["ascendancy"]
        for j, current in enumerate(row):
            if "error" in current:
                candidates.append(_rejected([_UNAVAILABLE], j + 1, []))
                break
            # _check consumes the private PoB operands. rows keeps all
            # snapshots alive here, including the shared route prefixes.
            if id(current) not in checked:
                checked[id(current)] = _check(current, base, objective, utility, raw_base)
            issues = checked[id(current)].copy()
            if current["ascendancy"] != expected_asc or (base["ascendancy"] and base["ascendancy"] != expected_asc):
                issues.append("Изменилась группа умения или класс.")
            issues.extend(_tree_issues(previous, current["passives"], route[j], ascendancy, maximum))
            if issues:
                candidates.append(_rejected(issues, j + 1, current["warnings"]))
                break
            steps.append(current["stats"])
            previous = current["passives"]
        else:
            stats = steps[-1]
            delta = {k: v - base["stats"][k] for k, v in stats.items() if k in base["stats"]}
            candidates.append(dict(ok=True, reasons=[], stats=stats, delta=delta, steps=steps,
                                   warnings=base["warnings"], spent=previous["spent"],
                                   asc=previous["asc"], extra=previous["extra"]))
    return dict(base=base["stats"], candidates=candidates, warnings=base["warnings"],
                level=base["level"], skill=base["skill"], skillId=base["skillId"],
                spent=p["spent"], asc=p["asc"], extra=p["extra"])


def evaluate_routes(build: str, plans: list, focus: str, *, role=None) -> dict:
    """Evaluate up to twelve sequences of adds, one refund and one attribute change."""
    return _evaluate(build, plans, focus, False, role=role)


def evaluate_forecast(build: str, plans: list, focus: str, *, role=None) -> dict:
    """Verify up to six longer routes, retaining independently valid prefixes."""
    return _evaluate(build, plans, focus, False, role=role, forecast=True)


def evaluate_ascendancies(build: str, plans: list, focus: str, *, role=None) -> dict:
    """Evaluate {ascendancy, path} proposals without changing an existing choice."""
    return _evaluate(build, plans, focus, True, role=role)
