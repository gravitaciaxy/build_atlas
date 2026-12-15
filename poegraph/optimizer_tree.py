"""Single-point allocation and one-point respec plans for the current PoB tree."""

import json
from pathlib import Path


def describe(snapshot):
    p = snapshot["passives"]
    if not p["connected"]:
        raise ValueError("PoB не подтвердил связь всех платных пассивок со стартом. "
                         "Подбор дерева для этого билда недоступен.")
    campaign = Path(__file__).resolve().parents[1] / "data" / "campaign.json"
    rewards = sum(e["passive_points"] for e in json.loads(campaign.read_text("utf8")))
    # This is an upper bound. Only the player knows which rewards were consumed.
    maximum = snapshot["level"] - 1 + rewards + p["extra"]
    if p["spent"] > maximum:
        raise ValueError("В исходном дереве больше очков, чем дают уровень, награды и бонусы PoB.")
    return {"spent": p["spent"], "maximum": maximum, "level": snapshot["level"],
            "targets": p["targets"], "refunds": p["refunds"]}


def _select(nodes, requested):
    if requested is None:
        return nodes
    available = [node for node in nodes if node["id"] == requested]
    if type(requested) is not int or len(available) != 1:
        raise ValueError("Узел недоступен в текущем дереве. Обнови список.")
    return available


def expand(options, tree, plans, max_sets):
    limit = options.get("limit")
    if type(limit) is not int or not tree["spent"] <= limit <= tree["maximum"]:
        raise ValueError(f'Укажи общий лимит очков от {tree["spent"]} до {tree["maximum"]}.')
    if options["mode"] == "add":
        if limit == tree["spent"]:
            raise ValueError("Для добавления узла нужно свободное очко. Можно выбрать возврат одного очка.")
        if "refund" in options:
            raise ValueError("Возврат доступен только в режиме перераспределения.")
        refunds = [None]
    else:
        refunds = _select(tree["refunds"], options.get("refund"))
    targets = _select(tree["targets"], options.get("target"))
    if not refunds or not targets:
        raise ValueError("У PoB нет доступных изменений на один шаг в этом режиме.")
    count = 1 + len(targets) * len(refunds)
    if count * len(plans) > max_sets:
        raise ValueError(f"В бюджете {count * len(plans)} сочетаний при лимите {max_sets}. "
                         "Выбери конкретный узел для возврата или добавления, либо сократи список вещей.")
    result = list(plans)  # Keep the original passive tree for every gear combination.
    for refund in refunds:
        for target in targets:
            entry = {"target": target}
            if refund:
                entry["refund"] = refund
            result.extend({**plan, "tree": entry} for plan in plans)
    return result, count


def verify(plan, original, result, limit):
    """Cross-check PoB's actual allocation, including unexpected cascading changes."""
    move = plan.get("tree", {})
    before, after = original["passives"], result["passives"]
    expected = set(before["paid"])
    if move:
        expected.add(move["target"]["id"])
        if "refund" in move:
            expected.remove(move["refund"]["id"])
    if not after["connected"] or expected != set(after["paid"]):
        return ["Состав или связность дерева изменились сверх заданного шага."]
    if any(before[k] != after[k] for k in ("weapon", "asc", "secondary")):
        return ["Изменились очки наборов или восхождения."]
    if after["spent"] != before["spent"] + int(bool(move) and "refund" not in move):
        return ["PoB списал другое число очков."]
    # A replacement may remove a source of extra points counted in the input.
    available = limit + min(0, after["extra"] - before["extra"])
    if after["spent"] > available:
        return ["Лимит очков пассивок превышен."]
    return []
