"""Short routes on the shared passive graph. No points are spent or simulated."""
from collections import defaultdict, deque
from functools import lru_cache
import json
from math import cos, sin
import re
from xml.etree import ElementTree as ET

from .calculator import _prepare
from .luautil import plain, runtime
from .store import ROOT, latest


_EXCLUDED = {
    "classesStart", "ascendancyName", "isAscendancyStart", "isOnlyImage", "isFreeAllocate",
    "unlockConstraint", "variantRequirement", "isMultipleChoice", "isMultipleChoiceOption",
    "isMultipleChoiceVariant", "containJewelSocket", "aliasPassiveSocket",
}
_FOCUS = {
    "melee": ("ближнего боя", r"increased (?:Melee|Attack) (?:Damage|Speed)|Melee Strike Range"),
    "attack": ("атак", r"increased (?:Attack (?:Area )?(?:Damage|Speed)|Projectile Damage|"
                         r"Melee Damage)|Attack Skills deal .*increased Damage"),
    "spell": ("заклинаний", r"increased (?:Spell Damage|Cast Speed|Spell Critical Hit Chance)|"
                             r"increased Damage with Spells"),
    "projectile": ("снарядов", r"increased Projectile (?:Damage|Speed|Critical Hit Chance)|"
                                  r"Projectile (?:Attacks|Skills) deal .*increased Damage"),
    "minion": ("приспешников", r"\bMinions? (?:have|deal|gain) .*increased (?:Damage|Attack|Cast|"
                                r"maximum Life|Critical Hit Chance)|increased Minion Damage"),
    "defense": ("защиты", r"increased (?:Armour(?! Break)|Evasion|maximum (?:Life|Energy Shield)|Block chance|"
                          r"Life Regeneration)|Regenerate .*Life per second|\+.* (?:Armour|Evasion Rating|"
                          r"maximum Life|Resistance[s]?)\b"),
}


@lru_cache(maxsize=1)
def _tree_data():
    # The graph stores the option hashes but not the keys assigning each option
    # to a class. Read those keys once from the same bundled 1.0 data as PoB.
    src = ROOT / ".cache/pob/src/TreeData/1_0/tree.lua"
    tree = runtime().execute(src.read_text(encoding="utf-8-sig"))
    legacy = {str(i): str(cls.integerId) for i, cls in tree.classes.items()}
    groups, radii, angles = tree.groups, tree.constants.orbitRadii, tree.constants.orbitAnglesByOrbit
    options, positions = {}, {}
    for i, p in tree.nodes.items():
        # PassiveTree.lua ProcessNode uses an angle measured clockwise from north.
        group = groups[p.group]
        orbit = p.orbit + 1
        angle, radius = angles[orbit][p.orbitIndex + 1], radii[orbit]
        positions[i] = (round(group.x + sin(angle) * radius, 3), round(group.y - cos(angle) * radius, 3))
        if p.isSwitchable and not p.ascendancyName:
            options[i] = plain(p.options)
        elif p.isAttribute:
            options[i] = {opt.name: plain(opt) for opt in p.options.values()}
    return legacy, options, positions


def _hashes(value):
    if value == "":
        return set()
    parts = value.split(",") if value is not None else []
    if not 0 < len(parts) <= 2048 or any(not re.fullmatch(r"[0-9]{1,10}", p.strip()) for p in parts):
        raise ValueError("Проверь список узлов активного дерева в PoB.")
    return set(map(int, parts))


def _allocation(spec, classes, legacy):
    key = spec.get("classInternalId") or legacy.get(spec.get("classId"))
    if key not in classes:
        raise ValueError("Не удалось определить класс активного дерева PoE 2 1.0.")
    allocated = _hashes(spec.get("nodes"))
    weapons = set()
    for child in spec:
        if child.tag.startswith("WeaponSet"):
            ids = _hashes(child.get("nodes"))
            if child.tag not in ("WeaponSet1", "WeaponSet2", "WeaponSet3") or ids - allocated or ids & weapons:
                raise ValueError("Проверь очки наборов оружия в PoB.")
            weapons.update(ids)
    return classes[key], allocated, weapons


def _graph(db, sid, hero, options):
    nodes, ids = {}, {}
    # One physical passive can have different effects for the classes that
    # share the starting area. Its parent record shows only the default.
    # Link the same variant we are actually displaying and evaluating.
    variants = {(src, dst) for src, dst in db.execute(
        "SELECT src,dst FROM edges WHERE sid=? AND src GLOB 'passive:*' AND rel='HAS_OPTION'", (sid,))}
    for key, name, raw in db.execute(
        "SELECT id,name,props FROM nodes WHERE sid=? AND id GLOB 'passive:*' AND kind='passive'", (sid,)
    ):
        p = json.loads(raw)
        i = p["skill"]
        if i in nodes:
            raise ValueError("В графе есть повторяющиеся ID пассивок. Проверь версию данных.")
        choices = options.get(i, {})
        opt = choices.get(hero, {})
        links_by_choice = {}
        for label, choice in choices.items():
            option_id = choice.get("effectId") or choice.get("id") or label
            variant = f"option:{key.removeprefix('passive:')}:{option_id}"
            if (key, variant) in variants:
                links_by_choice[label] = variant
        ids[key] = i
        nodes[i] = {**p, "graphId": links_by_choice.get(hero, key), "name": opt.get("name", name),
                    "stats": opt.get("stats", p.get("stats")) or []}
        if p.get("isAttribute") and links_by_choice:
            nodes[i]["attributeIds"] = links_by_choice
    links = defaultdict(set)
    # PoB records each connection in just one of the endpoints.
    for left, right in db.execute(
        "SELECT src,dst FROM edges WHERE sid=? AND src GLOB 'passive:*' AND rel='CONNECTED_TO'", (sid,)
    ):
        if left in ids and right in ids:
            a, b = ids[left], ids[right]
            links[a].add(b)
            links[b].add(a)
    return nodes, links


def _connected(start, shared, links):
    seen = {start}
    queue = deque([start])
    while queue:
        extra = (links[queue.popleft()] & shared) - seen
        seen.update(extra)
        queue.extend(extra)
    if shared - seen:
        raise ValueError("Не удалось связать общие пассивки со стартом класса. Проверь дерево в PoB.")
    return seen


def _attribute_choices(spec, nodes, options, allowed):
    # A target can specify different choices for otherwise identical travel nodes.
    for overrides in spec.findall("Overrides/AttributeOverride"):
        for field, attr in (("strNodes", "Strength"), ("dexNodes", "Dexterity"), ("intNodes", "Intelligence")):
            for i in _hashes(overrides.get(field, "")) & allowed:
                choice = options.get(i, {}).get(attr)
                if choice and nodes[i].get("isAttribute"):
                    nodes[i].update(name=choice["name"], stats=choice["stats"])


def _search(nodes, links, owned, available, focus, guided):
    # Every layer costs one more point. Break ties in favour of paths with
    # more relevant bonuses, then by hash for repeatable results.
    pattern = re.compile(_FOCUS[focus][1], re.I)
    frontier = {i: (0, (i,)) for i in owned}
    while frontier:
        following, goals = {}, set()
        for i, (priority, path) in frontier.items():
            for j in links[i] & available:
                node = nodes[j]
                matches = any(pattern.search(line) and (focus == "minion" or
                              not re.search(r"\b(?:minions?|allies|break)\b", line, re.I))
                              for line in node["stats"])
                candidate = priority - int(matches), path + (j,)
                if j not in following or candidate < following[j]:
                    following[j] = candidate
                if node.get("isNotable") and (guided or matches):
                    goals.add(j)
        if goals:
            return min(following[i] for i in goals)[1]
        available.difference_update(following)
        frontier = following
    if guided:
        raise ValueError("В цели нет новых значимых узлов, доступных по общему дереву без возврата очков.")
    raise ValueError("Подходящий значимый узел не найден. Смени приоритет или укажи целевой билд.")


def _route_map(route, nodes, links, owned, eligible, positions):
    """Keep the entire route, then up to two rings of adjacent shared nodes."""
    selected = set(route)
    frontier = selected.copy()
    for _ in range(2):
        if len(selected) >= 60:
            break
        nearby = {j for i in frontier for j in links[i] if j in eligible and j not in selected}
        # Keep paid nodes and the closest neighbours first on unusually long routes.
        def rank(i):
            x, y = positions[i]
            distance = min((x - positions[j][0])**2 + (y - positions[j][1])**2 for j in route)
            return i not in owned, distance, i

        frontier = set(sorted(nearby, key=rank)[:60 - len(selected)])
        selected.update(frontier)
    points = [{"id": i, "name": nodes[i]["name"], "x": positions[i][0], "y": positions[i][1],
               "owned": i in owned, "notable": bool(nodes[i].get("isNotable")), "stats": nodes[i]["stats"]}
              for i in sorted(selected)]
    edges = [[i, j] for i in sorted(selected) for j in sorted(links[i] & selected) if i < j]
    return {"nodes": points, "edges": edges}


def passive_route(db, payload):
    """Map an exact adjacent passive or find a route to a notable on the shared tree."""
    focus = ""
    try:
        if not isinstance(payload, dict):
            raise ValueError("Укажи текущий билд из PoB.")
        spec = ET.fromstring(_prepare(payload.get("build"))).find("Tree/Spec")
        target = payload.get("target")
        if isinstance(target, str) and not target.strip():
            target = None
        goal = ET.fromstring(_prepare(target)).find("Tree/Spec") if target is not None else None
        sid = latest(db, "1.0")["sid"]
        classes = {str(json.loads(p)["integerId"]): name for name, p in db.execute(
            "SELECT name,props FROM nodes WHERE sid=? AND id GLOB 'class:*' AND kind='class'", (sid,))}
        legacy, options, positions = _tree_data()
        hero, allocated, weapons = _allocation(spec, classes, legacy)
        focus = payload.get("focus") or {
            "Witch": "spell", "Sorceress": "spell", "Ranger": "projectile",
            "Duelist": "melee", "Monk": "melee", "Warrior": "melee",
        }.get(hero, "attack")
        if not isinstance(focus, str) or focus not in _FOCUS:
            focus = ""
            raise ValueError("Выбери приоритет прокачки.")
        nodes, links = _graph(db, sid, hero, options)
        starts = {i for i, p in nodes.items() if p.get("classesStart")}
        start = next((i for i in starts if hero in nodes[i]["classesStart"]), None)
        if start is None or (allocated & starts) - {start} or allocated - nodes.keys():
            raise ValueError("Узлы билда не совпали с деревом класса версии 1.0. Обнови экспорт в PoB.")
        nodes[start]["name"] = hero
        shared = {i for i, p in nodes.items() if not _EXCLUDED.intersection(p)}
        owned = _connected(start, (allocated - weapons) & shared, links)
        _attribute_choices(spec, nodes, options, owned)
        eligible = {i for i in shared - weapons if not nodes[i].get("isKeystone")
                    and not nodes[i].get("isJewelSocket")} | {start}
        available = eligible - owned
        if goal is not None:
            other, wanted, specialized = _allocation(goal, classes, legacy)
            if other != hero or (wanted & starts) - {start}:
                raise ValueError("Выбери целевой билд того же класса.")
            if wanted - nodes.keys():
                raise ValueError("В целевом дереве есть неизвестные узлы. Обнови экспорт в PoB.")
            _connected(start, (wanted - specialized) & shared, links)
            available &= wanted - specialized
            _attribute_choices(goal, nodes, options, available)
        if "nodeId" in payload:
            # The optimizer picked this exact hash. A same-name node or the nearest
            # notable could send the player to a different branch of the tree.
            node_id = payload["nodeId"]
            if (type(node_id) is not int or node_id not in available or nodes[node_id].get("isAttribute")
                    or not (adjacent := links[node_id] & owned)):
                raise ValueError("Узел недоступен в текущем дереве. Обнови список.")
            route = (min(adjacent), node_id)
            reason = "Соседний узел общего дерева за одно очко."
        else:
            route = _search(nodes, links, owned, available, focus, goal is not None)
            kind = "из целевого дерева" if goal is not None else "для " + _FOCUS[focus][0]
            reason = f"Ближайший значимый узел {kind}. Маршрут по связям дерева, без расчёта эффекта в PoB."
        path = [{"id": i, "graphId": nodes[i]["graphId"], "name": nodes[i]["name"],
                 "stats": nodes[i]["stats"]} for i in route[1:]]
        if any(step["name"] == "Attribute" for step in path):
            reason += " В узлах Attribute выбери нужную характеристику."
        return {"path": path, "goal": path[-1]["name"], "reason": reason, "focus": focus,
                "fromId": route[0], "fromName": nodes[route[0]]["name"],
                "map": _route_map(route, nodes, links, owned, eligible, positions)}
    except (OSError, LookupError):
        reason = "Не удалось открыть данные дерева 1.0. Проверь установку Build Atlas."
    except ValueError as exc:
        reason = str(exc)
    return {"path": [], "goal": "", "reason": reason, "focus": focus}
