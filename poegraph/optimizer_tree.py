"""One-point respecs and connected sets of regular PoB passives."""

from functools import lru_cache
import json
from pathlib import Path


@lru_cache(maxsize=1)
def _rewards():
    campaign = Path(__file__).resolve().parents[1] / "data" / "campaign.json"
    return sum(e["passive_points"] for e in json.loads(campaign.read_text("utf8")))


def _maximum(snapshot):
    # An upper bound. Only the player knows which rewards were consumed.
    return snapshot["level"] - 1 + _rewards() + snapshot["passives"]["extra"]


def over_budget(snapshot):
    """Even a gear-only comparison must describe a possible current allocation."""
    p = snapshot["passives"]
    return p["spent"] > _maximum(snapshot) or p["asc"] > 8 or p["secondary"] > 8


def describe(snapshot):
    p = snapshot["passives"]
    if not p["connected"]:
        raise ValueError("PoB не подтвердил связь всех платных пассивок со стартом. "
                         "Подбор дерева для этого билда недоступен.")
    if over_budget(snapshot):
        raise ValueError("В исходном дереве больше очков, чем дают уровень, награды и бонусы PoB.")
    return {"spent": p["spent"], "maximum": _maximum(snapshot), "level": snapshot["level"],
            "targets": p["targets"], "refunds": p["refunds"]}


def _select(nodes, requested):
    if requested is None:
        return nodes
    available = [node for node in nodes if node["id"] == requested]
    if type(requested) is not int or len(available) != 1:
        raise ValueError("Узел недоступен в текущем дереве. Обнови список.")
    return available


def encode_move(move):
    if not move:
        return False
    if "path" in move:
        return {"path": [node["id"] for node in move["path"]]}
    return {key: entry["id"] for key, entry in move.items()}


def search_moves(options, snapshot):
    """Each paid set once, with a reproducible order of additions.

    After the optional first target, any branch can extend the set. All
    prefixes are candidates too. No heuristic shortlist or price pruning.
    """
    info = describe(snapshot)
    depth = options.get("depth", 1)
    rows, _ = expand(options, info, [{}], 65536)
    if depth == 1:
        return [row.get("tree") for row in rows]
    if (type(depth) is not int or not 2 <= depth <= 6 or options["mode"] != "add"
            or options["limit"] < info["spent"] + depth):
        raise ValueError("Проверь общий бюджет очков и глубину перебора.")
    neighbours = snapshot["passives"].get("neighbours") or {}
    initial = {node["id"]: node for node in info["targets"]}
    moves = [None]
    seen = set()

    def extend(path, available):
        key = frozenset(node["id"] for node in path)
        if key in seen:
            return
        if len(moves) >= 65536:
            raise ValueError("Больше 65 536 вариантов дерева. Сократи глубину или выбери первый узел.")
        seen.add(key)
        last = path[-1]
        moves.append({"target": last, "path": path})
        if len(path) < depth:
            children = {node["id"]: node for node in neighbours.get(str(last["id"]), [])}
            candidates = available | children
            for ident in sorted(candidates.keys() - key):
                extend([*path, candidates[ident]], candidates)

    for row in rows[1:]:
        extend([row["tree"]["target"]], initial)
    return moves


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
        expected.update(n["id"] for n in move.get("path", [move["target"]]))
        if "refund" in move:
            expected.remove(move["refund"]["id"])
    if not after["connected"] or expected != set(after["paid"]):
        return ["Состав или связность дерева изменились сверх заданного шага."]
    if any(before[k] != after[k] for k in ("weapon", "asc", "secondary")):
        return ["Изменились очки наборов или восхождения."]
    delta = (len(move.get("path", [move["target"]])) - int("refund" in move)) if move else 0
    if after["spent"] != before["spent"] + delta:
        return ["PoB списал другое число очков."]
    # A replacement may remove a source of extra points counted in the input.
    available = limit + min(0, after["extra"] - before["extra"])
    if after["spent"] > available:
        return ["Лимит очков пассивок превышен."]
    return []
