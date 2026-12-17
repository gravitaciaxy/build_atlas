"""Plan a rolling set of passive choices, then check every step in local PoB."""
from dataclasses import dataclass, replace
import json
import math
import re
from xml.etree import ElementTree as ET

from .adaptive import _focus, _main_group
from .calculator import _prepare
from .combat import mana_shortfall
from .leveling import (_EXCLUDED, _FOCUS, _allocation, _attribute_choices, _connected,
                       _graph, _route_map, _tree_data)
from .passive_meta import observations, passive_meta
from .route_eval import evaluate_ascendancies, evaluate_forecast, evaluate_routes
from .role_check import DEFENCES, growth, role_summary
from .skill_roles import scenarios
from .store import latest


_ATTR = {"Strength": "Str", "Dexterity": "Dex", "Intelligence": "Int"}
_GUIDES = {"knight": "Knight", "green": "Knight", "master": "Master at Arms"}
_BAD = "Проверь данные запроса."


@dataclass
class Tree:
    nodes: dict
    links: dict
    positions: dict
    options: dict
    owned: set
    eligible: set
    weights: dict
    choices: dict
    target: bool
    focus: str
    affinity: dict
    purposes: dict | None = None
    interval: int = 0


@dataclass
class Proposal:
    moves: list
    destination: int
    remaining: int
    tree: Tree
    ascendancy: str = ""
    reference: str = ""


def _asc_classes(db, sid, hero):
    rows = db.execute("""
        SELECT n.name, json_extract(n.props, '$.internalId') FROM edges e
        JOIN nodes n ON e.sid=n.sid AND e.dst=n.id
        WHERE e.sid=? AND e.src=? AND e.rel='ASCENDS_TO'
    """, (sid, "class:" + hero))
    return {code: name for name, code in rows if code}


def _asc_name(spec, classes):
    if spec is None:
        return ""
    key = spec.get("ascendancyInternalId")
    if key:
        if key not in classes:
            raise ValueError("Не удалось определить восхождение активного дерева.")
        return classes[key]
    index = spec.get("ascendClassId", "0")
    if index in ("", "0", "nil"):
        return ""
    matches = [name for key, name in classes.items() if key.endswith(index)]
    if len(matches) != 1:
        raise ValueError("Не удалось определить восхождение активного дерева.")
    return matches[0]


def _skill(xml, weapon=1):
    group = _main_group(xml, {"weaponSet": weapon})
    return group[0].get("nameSpec", "").strip()[:120] if group else ""


def _gem_goal(db, sid, skill, level):
    """Aim for the next unlock, independent of the endgame gem level in a guide."""
    rows = db.execute("""SELECT props FROM nodes INDEXED BY by_kind
        WHERE sid=? AND kind='gem' AND name=? AND json_extract(props,'$.Tier')>0
        AND json_extract(props,'$.gemType')!='Support' LIMIT 2""", (sid, skill)).fetchall()
    if len(rows) != 1:
        return None, {}
    gem = json.loads(rows[0][0])
    ranks = sorted((int(k), v) for k, v in gem.get("requirementsByLevel", {}).items()
                   if int(k) >= (gem.get("Tier") or 1) and "reqLevel" in v
                   and int(k) <= (gem.get("naturalMaxLevel") or 20))
    if not ranks:
        return None, gem.get("tags", {})
    rank, req = next((pair for pair in ranks if pair[1]["reqLevel"] > level), ranks[-1])
    return dict(skill=skill, rank=rank, level=req["reqLevel"], str=req["reqStr"],
                dex=req["reqDex"], int=req["reqInt"]), gem.get("tags", {})


def _league():
    rows = observations()
    row = max((x for x in rows if x["patch"] == "1.0" and x.get("shares")),
              key=lambda x: x["observed"], default=None)
    if not row:
        return None, {}
    return dict(source=row["publisher"], url=row["source"], date=row["observed"][:10],
                league=row["league"], sample=row["sample"]), row["shares"]


def _affinity(nodes, focus, tags):
    """Cheap shortlist only. A matching line of text is never a measured gain."""
    pattern = re.compile(_FOCUS[focus][1], re.I)
    types = ("physical", "lightning", "cold", "fire", "chaos", "area", "sword",
             "bow", "channelling", "projectile", "minion", "spell", "melee")
    relevant = [tag for tag in types if tags.get(tag)]
    scores = {}
    for i, node in nodes.items():
        desc = " ".join(node["stats"]).lower()
        if focus != "minion" and re.search(r"\b(?:minions?|companions?|allies)\b", desc):
            scores[i] = 0
            continue
        match = bool(pattern.search(desc))
        bonus = any(tag in desc for tag in relevant) and re.search(
            r"damage|speed|area of effect|critical|resistance|penetrat", desc)
        scores[i] = int(match) + int(bool(bonus) and focus != "defense")
    return scores


def _paths(t, owned):
    """Multi-source BFS. Prefer common endgame paths among equally short ones."""
    frontier = {i: (0, (i,)) for i in owned}
    available = t.eligible - owned
    if t.target:
        available &= t.weights.keys()
    while frontier:
        layer = {}
        for i, (priority, path) in frontier.items():
            for j in t.links[i] & available:
                pair = priority - (4*t.weights.get(j, 0) + t.affinity[j]), path + (j,)
                if j not in layer or pair < layer[j]:
                    layer[j] = pair
        for _, path in layer.values():
            yield path
        available.difference_update(layer)
        frontier = layer


def _milestones(t):
    ranked, spare = [], []
    for path in _paths(t, t.owned):
        steps, end = path[1:], path[-1]
        important = t.nodes[end].get("isNotable")
        # A partial target may have no remaining notable at all.
        if not (important or t.weights.get(end)):
            continue
        if not (t.weights.get(end) or t.affinity[end]):
            continue
        support = sum(t.weights.get(i, 0) for i in steps) / len(steps)
        match = sum(t.affinity[i] for i in steps) / len(steps)
        value = (6*t.weights.get(end, 0) + 4*support + 2*bool(important)
                 + t.affinity[end] + match) / (len(steps) + 3)**0.55
        # A transit node is a destination only if no planned path goes beyond it.
        if important or not ((t.links[end] & t.weights.keys()) - set(path) - t.owned):
            ranked.append((-value, path))
        else:
            spare.append((-value, path))
    return [path for _, path in sorted(ranked or spare)]


def _fill(paths, first, budget):
    """Finish cheap clusters and continue towards the next, at an equal net cost."""
    path = first[1:]
    seen = set(path)
    for branch in paths:
        if len(path) >= budget:
            break
        extra = tuple(i for i in branch[1:] if i not in seen)
        if extra:
            seen.update(extra)
            path += extra
    return path[:budget], path[-1], max(0, len(path)-budget)


def _stat_gap(stats, attr, req):
    key = _ATTR[attr]
    return max(stats.get("Req"+key, 0), (req or {}).get(key.lower(), 0)) - stats.get(key, 0)


def _additions(t, path, stats, req):
    # Estimates are only used to generate proposals. The engine rechecks all gear.
    approx = stats.copy()
    moves = []
    for i in path:
        move = dict(op="add", id=i)
        if t.nodes[i].get("isAttribute"):
            choices = [a for a in _ATTR if a in t.options[i]]
            preferred = t.choices.get(i)
            if preferred in choices and (t.target or all(_stat_gap(approx, a, req) <= 0 for a in choices)):
                attr = preferred
            else:
                attr = max(choices, key=lambda a: (_stat_gap(approx, a, req) > 0,
                           _stat_gap(approx, a, req) if _stat_gap(approx, a, req) > 0 else 0,
                           a == "Strength", a == preferred))
            approx[_ATTR[attr]] = approx.get(_ATTR[attr], 0) + 5
            move["attr"] = attr
        moves.append(move)
    return moves


def _switch(t, stats, req):
    options = []
    for i in sorted(t.owned):
        old = t.nodes[i]["name"]
        if not t.nodes[i].get("isAttribute") or old not in _ATTR:
            continue
        for attr in _ATTR:
            if attr == old or attr not in t.options[i]:
                continue
            explicit = t.choices.get(i)
            if t.target and explicit and attr != explicit:
                continue
            benefit = min(5, max(0, _stat_gap(stats, attr, req)))
            if explicit == attr:
                benefit += 6 if t.target else 1
            if benefit and (not stats or _stat_gap(stats, old, req) <= -5):
                options.append((-benefit, i, attr))
    if options:
        _, i, attr = min(options)
        return dict(op="attribute", id=i, attr=attr)


def _refunds(t):
    # Only ordinary leaves outside the intended build. PoB also checks every
    # dependency, including occupied weapon paths that are absent from this graph.
    choices = [i for i in t.owned & t.eligible if not t.weights.get(i)
               and not t.nodes[i].get("classesStart") and not t.nodes[i].get("isAttribute")
               and len(t.links[i] & t.owned) == 1]
    return sorted(choices, key=lambda i: (t.affinity[i], bool(t.nodes[i].get("isNotable")), i))


def _ordinary(t, points, stats, req, refund, attribute):
    paths = _milestones(t)
    if not paths:
        return []
    switch = _switch(t, stats, req) if attribute else None
    leaves = _refunds(t) if refund else []
    # Keep several distinct directions, then spend the remaining worker budget
    # on respecs of those paths. No route is allowed to spend a refund early.
    basic, forks, refunds, changes = [], [], [], []
    starts, seen = set(), set()
    # Reserve one direction for the requested focus even when all of the
    # nearest popular branches concern the opposite side of the build.
    focused = [p for p in paths if t.affinity[p[-1]] and len(p) <= points+1]
    sequence = paths[:2] + focused[:2] + paths[2:]
    if not t.target:
        # Compare a short-term detour with following a milestone from step one.
        local = [(i, j) for i in t.owned for j in (t.links[i] & t.eligible) - t.owned
                 if t.affinity[j] and not t.weights.get(j)]
        if local:
            sequence.insert(2, min(local, key=lambda p: (
                not any("speed" in line.lower() for line in t.nodes[p[1]]["stats"]),
                -t.affinity[p[1]], p)))
    for first in sequence:
        if first[1] in starts and len(forks) >= 12:
            continue
        fill = focused + paths if first in focused[:2] else paths
        path, goal, remaining = _fill(fill, first, points)
        if path in seen:
            continue
        seen.add(path)
        moves = _additions(t, path, stats, req)
        if first[1] in starts:
            # Two milestones can share the same first point, then fork before
            # the horizon. Use spare simulations for these distinct decisions.
            forks.append(Proposal(moves, goal, remaining, t))
            continue
        starts.add(first[1])
        basic.append(Proposal(moves, goal, remaining, t))
        if switch:
            changes.append(Proposal(moves + [switch], goal, remaining, t))
        if leaves:
            more, dest, left = _fill(fill, first, points+1)
            if len(more) > len(path):
                leaf = next((i for i in leaves if not t.links[i].intersection(more)), None)
                if leaf is not None:
                    expanded = _additions(t, more, stats, req)
                    expanded.insert(-1, dict(op="refund", id=leaf))
                    refunds.append(Proposal(expanded, dest, left, t))
        if len(basic) == 12:
            break
    variants = refunds[:2] + changes[:1]
    if refunds and switch:
        variants.append(replace(refunds[0], moves=refunds[0].moves + [switch]))
    return (basic[:12-len(variants)] + variants + forks)[:12]


_UTILITY = re.compile(r"movement speed|mana (?:regeneration|cost|efficiency|on|leech|recovery)|"
                      r"cost of skills|(?:regenerate|recover|leech|gain) .*mana|cooldown recovery|"
                      r"area of effect(?! damage)|skill effect duration|accuracy rating|"
                      r"stun threshold|ailment threshold|flask charges|charm charges|"
                      r"chance to avoid|skill speed|reload speed|projectile speed|chance to inflict ailments|"
                      r"stun buildup|freeze buildup|melee strike range|flask recovery", re.I)
_GUARD = re.compile(_FOCUS["defense"][1] + r"|damage taken|damage reduction|energy shield recharge|"
                    r"block chance|chance to block|life recoup|life regeneration", re.I)
_WEAPONS = re.compile(r"\b(sword|axe|mace|bow|crossbow|spear|quarterstaff|talisman|dagger|claw|wand|shield)s?\b", re.I)


def _purposes(t, weapons, focus, tags):
    """Classify useful directions for generating candidates. Only PoB measures the effect."""
    damage = _affinity(t.nodes, focus if focus != "defense" else _focus({"tags": tags}), tags)
    equipment = " ".join(weapons).lower().replace("warstaff", "quarterstaff")
    held = set(_WEAPONS.findall(equipment))
    if "staff" in equipment and tags.get("melee"):
        held.add("quarterstaff")
    result = {}
    for i, node in t.nodes.items():
        roles = set()
        if node.get("isAttribute"):
            result[i] = {"attribute"}
            continue
        text = " ".join(node["stats"])
        # "Energy Shield" is a life pool, not a shield requirement.
        specific = _WEAPONS.findall(text.lower().replace("energy shield", "es"))
        if not t.target and specific and weapons and not held.intersection(specific):
            result[i] = roles
            continue
        if focus != "minion" and re.search(r"\b(?:minions?|companions?|allies)\b", text, re.I) and not re.search(
                r"spell and minion damage|you and|attack and minion damage", text, re.I):
            result[i] = roles
            continue
        if _UTILITY.search(text) and not re.search(r"reduced movement speed|increased mana cost", text, re.I):
            roles.add("utility")
        if _GUARD.search(text) and not re.search(
                r"increased .*damage taken|reduced maximum|armour on targets|break .*armour|enemy .*resistance|"
                r"reduced life regeneration rate of targets|damage taken by enemies", text, re.I):
            roles.add("defence")
        elemental = any(tags.get(k) for k in ("fire", "cold", "lightning", "elemental"))
        if (damage[i] or (specific and held and re.search(r"damage|critical|attack speed", text, re.I))
                or ("two hand" in equipment and "Two Handed" in text)
                or ("one hand" in equipment and "One Handed" in text)
                or tags.get("spell") and re.search(r"spell and minion damage", text, re.I)
                or elemental and re.search(r"elemental damage|penetrate .*elemental resistance", text, re.I)
                or re.search(r"\d+% increased Damage$|\d+% increased Critical Hit Chance$", text, re.I)):
            if re.search(r"damage|attack speed|cast speed|critical|penetrat", text, re.I):
                roles.add("damage")
        result[i] = roles
    return result


def _direction(t, owned, role, stats, remaining, *, immediate=False):
    """Reach a cluster through real edges. Only an explicit imported tree restricts transit."""
    choices = []
    for path in _paths(t, owned):
        steps = path[1:]
        if len(steps) > max(10, remaining) and choices:
            break
        i = steps[-1]
        if role not in t.purposes[i] or not (t.nodes[i].get("isNotable") or len(steps) <= 3):
            continue
        relevant = sum(role in t.purposes[j] for j in steps)
        affinity = sum(t.weights.get(j, 0) for j in steps)/len(steps)
        value = 2.5 * bool(t.nodes[i].get("isNotable")) + 2 * relevant/len(steps) + 2 * affinity
        text = " ".join(t.nodes[i]["stats"]).lower()
        if role == "utility":
            # Mana per second is a pressure signal, not a prediction of downtime.
            if "mana" in text and stats.get("ManaCostPerSecond", 0) > stats.get("ManaRegen", 0):
                value += 2
            if "movement speed" in text:
                value += 2
            if "accuracy" in text and stats.get("HitChance", 100) >= 100:
                value -= 3
        if role == "defence":
            if not stats.get("BlockChance") and ("block chance" in text or "chance to block" in text):
                value -= 4
            for element in ("Fire", "Cold", "Lightning"):
                if stats.get("Missing"+element+"Resist", 0) >= 10 and (
                        element.lower()+" resistance" in text or "elemental resistances" in text):
                    value += 1
            if "energy shield" in text and not stats.get("EnergyShield"):
                value -= 2
        if role == "damage":
            value += .6 * min(2, t.affinity[i])
            if immediate:
                # Vary the shortlist. At least one route explores plain bonuses
                # to the current attack/spell even when a later guide points
                # toward conditional or weapon-specific endgame notables.
                for j in steps:
                    lines = " ".join(t.nodes[j]["stats"]).lower()
                    direct = ("attack damage", "attack speed") if t.focus in (
                        "attack", "melee", "projectile") else ("spell damage", "cast speed")
                    if t.focus == "minion":
                        direct = ("minion",)
                    if any(word in lines for word in direct):
                        value += 3 / len(steps)
                    if re.search(r"\b(if|recently|while|against|after)\b", lines):
                        value -= 1 / len(steps)
        choices.append((-(value + 1)/(len(steps) + 1.5)**.77, path))
    return min(choices)[1][1:] if choices else ()


def _forecasts(t, stats, req, refund, attribute, current=None):
    """Compare mixed routes and a guide-led route over three rolling milestones."""
    size = t.interval
    horizon = 3 * size
    basic = _ordinary(t, size, stats, req, refund, attribute)
    routes = []
    attack = ("damage", "utility", "defence")
    protect = ("defence", "damage", "utility")
    active = current or t
    options = [
        (attack, None, t, False),
        (protect, None, t, False),
        (("utility", "damage", "defence"), None, t, False),
        (("damage", "defence", "utility"), None, active, True),
    ]
    if basic:
        respec = next((p for p in basic if any(m["op"] != "add" for m in p.moves)), None)
        options.extend([(("utility", "defence", "damage"), basic[0], t, False),
                        (("defence", "utility", "damage"), respec or basic[min(1, len(basic)-1)], t, False)])
    for order, seed, search, immediate in options:
        moves = list(seed.moves) if seed else []
        owned = set(t.owned)
        available = set(t.eligible)
        approx = stats.copy()

        def apply(move):
            i = move["id"]
            if move["op"] == "refund":
                owned.remove(i)
                available.discard(i)
            else:
                owned.add(i)
            if move.get("attr"):
                if move["op"] == "attribute":
                    old = _ATTR[t.nodes[i]["name"]]
                    approx[old] = approx.get(old, 0) - 5
                key = _ATTR[move["attr"]]
                approx[key] = approx.get(key, 0) + 5

        for move in moves:
            apply(move)
        last, left = (seed.destination, seed.remaining) if seed else (None, 0)
        for n in range(horizon):
            remaining = horizon - (len(owned) - len(t.owned))
            if remaining <= 0:
                break
            partial = replace(search, eligible=available, owned=owned)
            branch = _direction(partial, owned, order[n % len(order)], approx, remaining, immediate=immediate)
            if not branch:
                paths = _milestones(partial)
                if not paths:
                    break
                branch = paths[0][1:]
            last, left = branch[-1], max(0, len(branch)-remaining)
            for move in _additions(t, branch[:remaining], approx, req):
                moves.append(move)
                apply(move)
        if moves:
            # Every candidate is scored with the same destination and guide
            # weights. Use the actual skill tags for this route's labels.
            routes.append(Proposal(moves, last, left, replace(t, purposes=search.purposes)))

    # Prefixes are free inside one PoB worker. Keep the longest valid horizon
    # even when a later choice is unavailable or exceeds the level-100 cap.
    prefixes = {}
    for route in routes:
        cost = 0
        for k, move in enumerate(route.moves, 1):
            cost += {"add": 1, "refund": -1, "attribute": 0}[move["op"]]
            if cost <= 0 or k != len(route.moves) and move["op"] != "add":
                continue
            steps = route.moves[:k]
            key = tuple((m["op"], m["id"], m.get("attr")) for m in steps)
            destination = route.destination if k == len(route.moves) else move["id"]
            prefixes[key] = Proposal(steps, destination, route.remaining if k == len(route.moves) else 0, route.tree)
    return list(prefixes.values())


def _asc_routes(tree, name, allocation, allowed):
    """Keep distinct first trials and look ahead through later connected branches."""
    nodes = tree.nodes
    ids = {i for i, n in nodes.items() if n.get("ascendancyName") == name}
    start = next((i for i in ids if nodes[i].get("isAscendancyStart")), None)
    if start is None:
        return []
    owned = {start} | (allocation & ids)
    available = {i for i in ids - owned if not (_EXCLUDED - {"ascendancyName"}).intersection(nodes[i])
                 and not any(nodes[i].get(k) for k in ("isKeystone", "isJewelSocket", "isAttribute"))}
    if allowed is not None:
        available &= allowed
    t = replace(tree, owned=owned, eligible=available | owned, target=allowed is not None)
    limit = 8 - len(owned - {start})
    if limit <= 0 or not available:
        return []

    def priority(path):
        # Include the early payoffs when two sequences end in the same set.
        return sum((6*t.weights.get(i, 0) + t.affinity[i] + 1.5*bool(nodes[i].get("isNotable")))
                   * (1 + 1/k) for k, i in enumerate(path, 1))

    # Each expansion ends at a notable, allowing the next trial to branch from
    # any owned node. Retain one best order per first trial and allocation.
    frontier, done = [()], []
    for _ in range(limit):
        expanded = {}
        for path in frontier:
            extensions = []
            if len(path) < limit:
                options = list(_paths(t, owned.union(path)))
                extensions = [branch[1:] for branch in options if nodes[branch[-1]].get("isNotable")]
                if not extensions and t.target:
                    extensions = [branch[1:] for branch in options]
            if not extensions and path:
                done.append(path)
            for branch in extensions:
                seq = (path + branch)[:limit]
                key = seq[:2], frozenset(seq)
                if key not in expanded or priority(seq) > priority(expanded[key]):
                    expanded[key] = seq
        frontier = sorted(expanded.values(), key=lambda p: (-priority(p), p))[:80]
        if not frontier:
            break
    done.extend(frontier)
    result, starts = [], set()
    for path in sorted(done, key=lambda p: (-priority(p), p)):
        if path[:2] in starts:
            continue
        starts.add(path[:2])
        result.append(Proposal([dict(op="add", id=i) for i in path], path[-1], 0, t, name))
    return result


def _asc_candidates(t, names, allocation, wanted, meta):
    """Compare coherent endgame branches. Do not mix different guides' trials."""
    groups = []
    for name in names:
        routes = []
        if meta and meta["ascendancy"] == name:
            for ids, source in zip(meta["trees"], meta["sources"], strict=True):
                matched = _asc_routes(t, name, allocation, set(ids))
                for p in matched:
                    p.reference = source["author"]
                routes.extend(matched)
        else:
            routes = _asc_routes(t, name, allocation, wanted)
        # Several guides can share the same sequence of trials. Keep the
        # first source, but don't charge duplicates against the worker limit.
        unique = {}
        for route in routes:
            unique.setdefault(tuple(a["id"] for a in route.moves), route)
        groups.append(list(unique.values()))
    # Round robin so each compatible ascendancy gets its own comparison.
    plans, seen = [], set()
    for i in range(12):
        for group in groups:
            if i < len(group):
                p = group[i]
                key = tuple(a["id"] for a in p.moves)
                if key not in seen:
                    seen.add(key)
                    plans.append(p)
    return plans[:12]


def _delta(stats, base):
    return {k: v - base[k] for k, v in stats.items() if k in base}


def _loss(base, steps):
    return any(s.get(k, -math.inf) < base[k] - 1e-6
               for s in steps for k in DEFENCES if k in base)


def _paired_evaluation(encounters, plans, focus, ascendancy, *, forecast=False):
    """Compare exactly the same ordered moves against each skill's own baseline."""
    evaluate = evaluate_ascendancies if ascendancy else evaluate_routes
    if forecast:
        evaluate = evaluate_forecast
    results = [evaluate(e["xml"].decode("utf-8"), plans, focus, role=e) for e in encounters]
    clear, boss = results
    if any(clear[k] != boss[k] for k in ("spent", "asc", "extra", "level")):
        raise ValueError("Изменились условия расчёта.")
    roles = [role_summary(e, r["base"].get("TotalDPS")) for e, r in zip(encounters, results, strict=True)]
    prefixes = ("Зачистка · ", "Босс · ")
    warnings = [prefix + message for prefix, res in zip(prefixes, results, strict=True)
                for message in res["warnings"]]
    candidates = []
    for pair in zip(clear["candidates"], boss["candidates"], strict=True):
        issues = []
        for prefix, result, row in zip(prefixes, results, pair, strict=True):
            if not row["ok"]:
                issues.extend(prefix + reason for reason in row["reasons"])
            elif _loss(result["base"], row["steps"]):
                issues.append(prefix + "Один из шагов снижает здоровье, щит, EHP или сопротивления.")
        if issues:
            candidates.append({"ok": False, "reasons": issues})
            continue
        if any(pair[0][key] != pair[1][key] for key in ("spent", "asc", "extra")):
            raise RuntimeError("PoB вернул неполные данные. Результат отклонён.")
        comparisons = []
        for step in zip(pair[0]["steps"], pair[1]["steps"], strict=True):
            gains, combined = growth(roles, step)
            # EHP can differ between a normal enemy and a boss, too.
            ehp = sum(role["weight"] * 100 * (stats["TotalEHP"] / res["base"]["TotalEHP"] - 1)
                      for role, stats, res in zip(roles, step, results, strict=True)
                      if res["base"].get("TotalEHP"))
            comparisons.append(dict(gains=gains, combined=combined, ehp=ehp))
        candidates.append(dict(pair[0], comparisons=comparisons))
    return dict(clear, candidates=candidates, roles=roles, warnings=list(dict.fromkeys(warnings)))


def _score(plan, result, base, req, preferred, popularity, extra):
    # Only the deltas are PoB numbers. This score selects a trade-off, not DPS.
    t = plan.tree
    def utility(index, stats):
        def percent(k):
            return 100 * (stats[k] / base[k] - 1) if base.get(k) and k in stats else 0
        if "comparisons" in result:
            profile = result["comparisons"][index]
            dps, ehp = profile["combined"], profile["ehp"]
        else:
            dps, ehp = percent("TotalDPS"), percent("TotalEHP")
        if t.interval:
            speed = 100 * (stats.get("EffectiveMovementSpeedMod", 0) - base.get("EffectiveMovementSpeedMod", 0))
            accuracy = stats.get("HitChance", 0) - base.get("HitChance", 0)
            mana = (mana_shortfall(base) - mana_shortfall(stats)) / max(1, base.get("ManaCostPerSecond", 0))
            extra = .8 * speed + .6 * accuracy + 12 * mana
            return extra + (.35*dps + ehp if t.focus == "defense" else .7*dps + .65*ehp)
        return ehp + .2*dps if t.focus == "defense" else dps + .35*ehp

    steps = result["steps"]
    values = [utility(index, stats) for index, stats in enumerate(steps)]
    score = .75*values[-1] + .25*sum(values)/len(values)
    if t.interval:
        score = .60*score + .28*values[min(t.interval, len(values))-1] + .12*values[0]
        # Utility such as wider area, ailment thresholds and flask charges can
        # matter even when single-target DPS and EHP stay unchanged.
        covered = set().union(*(t.purposes[a["id"]] for a in plan.moves if a["op"] == "add"))
        score += 3 * len(covered & {"damage", "defence", "utility"})
        # Text can match an inactive part of the skill or a conditional
        # bonus. Prefer an actual gain when there is a competitive route.
        actual = (result["comparisons"][-1]["combined"] if "comparisons" in result
                  else result["delta"].get("TotalDPS", 0))
        if t.focus != "defense" and base.get("TotalDPS", 0) > 0 and actual <= 0:
            score -= 7
    for attr in _ATTR:
        before = max(0, _stat_gap(base, attr, req))
        after = max(0, _stat_gap(steps[-1], attr, req))
        score += .6*(before - after)
    for k, move in enumerate(plan.moves, 1):
        i = move["id"]
        if move["op"] == "add":
            # Reward agreement with multiple trees and earlier progress.
            # A final Ascendancy tree does not encode the order of its trials.
            # Compare the actual early gains for equivalent endgame allocations.
            weight = 1 + .3/k if t.interval else 2 if plan.ascendancy else 2 + .5/k
            score += weight * t.weights.get(i, 0)
            score += .35 * min(t.affinity[i], 2)
        else:
            score -= 2.5 if move["op"] == "refund" else .75
        if move.get("attr") and move["attr"] == t.choices.get(i):
            score += 1.5 if t.target else .35
    if plan.remaining:
        score += 3*t.weights.get(plan.destination, 0)/(1+plan.remaining)
    if plan.ascendancy:
        score += 2*extra + min(1, (popularity or 0) / 20)
        if plan.ascendancy == preferred:
            score += 6
    return score


def _describe(plan, row, evaluated, score, shares):
    t, name = plan.tree, plan.ascendancy
    nodes = t.nodes.copy()
    active = set(t.owned)
    actions, edges, path = [], [], []
    spent = initial = evaluated["asc"] if name else evaluated["spent"]
    for move, stats in zip(plan.moves, row["steps"], strict=True):
        i, op = move["id"], move["op"]
        n = nodes[i]
        action = dict(move, name=n["name"], graphId=n["graphId"], stats=n["stats"],
                      delta=_delta(stats, evaluated["base"]))
        if t.purposes is not None:
            action["purposes"] = sorted(t.purposes[i])
        if "comparisons" in row:
            action.update(row["comparisons"][len(actions)])
        if op == "attribute":
            action["previous"] = n["name"]
        if move.get("attr"):
            option = t.options[i][move["attr"]]
            nodes[i] = dict(n, name=option["name"], stats=option["stats"])
            action.update(name="Attribute", stats=option["stats"],
                          graphId=n.get("attributeIds", {}).get(move["attr"], n["graphId"]))
        if op == "add":
            anchors = t.links[i] & active
            parent = next((p["id"] for p in reversed(path) if p["id"] in anchors), min(anchors))
            edges.append([parent, i])
            if t.purposes is not None:
                action["fromId"] = parent
                action["fromName"] = nodes[parent]["name"]
            active.add(i)
            spent += 1
            path.append({key: action[key] for key in ("id", "name", "stats", "graphId")})
        elif op == "refund":
            active.remove(i)
            spent -= 1
        action["spent"] = spent
        actions.append(action)
    anchor = edges[0][0]
    points = tuple(dict.fromkeys(i for edge in edges for i in edge))
    total = row["comparisons"][-1] if "comparisons" in row else {}
    return dict(fromId=anchor, fromName=nodes[anchor]["name"], path=path, edges=edges, **total,
                map=_route_map(points, nodes, t.links, t.owned, t.eligible, t.positions),
                goal=nodes[path[-1]["id"]]["name"], destination=nodes[plan.destination]["name"],
                remaining=plan.remaining, actions=actions, delta=row["delta"], points=spent-initial,
                ascendancy=name, reference=plan.reference, score=round(score, 3), popularity=shares.get(name),
                extra=row["extra"]-evaluated["extra"],
                matches=sum(bool(t.weights.get(i)) for _, i in edges))


def _rank(proposals, evaluated, req, preferred, shares):
    base = evaluated["base"]
    ranked, reasons, rejected = [], [], 0
    for plan, row in zip(proposals, evaluated["candidates"], strict=True):
        if not row["ok"]:
            rejected += 1
            reasons.extend(row["reasons"])
            continue
        if _loss(base, row["steps"]):
            rejected += 1
            reasons.append("Один из шагов снижает здоровье, щит, EHP или сопротивления.")
            continue
        score = _score(plan, row, base, req, preferred, shares.get(plan.ascendancy),
                       row["extra"] - evaluated["extra"])
        ranked.append((score, plan, row))
    if ranked and ranked[0][1].tree.interval:
        # Compare equally long forecasts. A one-point prefix is only a fallback.
        horizon = max(row["spent"] for _, _, row in ranked)
        ranked = [entry for entry in ranked if entry[2]["spent"] == horizon]
    ranked.sort(key=lambda triple: -triple[0])
    # Show distinct first decisions and include other compatible ascendancies.
    seen, best, others = set(), [], []
    for score, plan, row in ranked:
        group = plan.ascendancy or plan.moves[0]["id"]
        (others if group in seen else best).append((plan, row, score))
        seen.add(group)
    shortlist = (best + others)[:3]
    if shortlist and not shortlist[0][0].ascendancy:
        # Always expose the strongest measured alternative for the selected
        # metric if strategic scoring preferred a different allocation.
        metric = "TotalEHP" if shortlist[0][0].tree.focus == "defense" else "TotalDPS"
        def gain(entry):
            row = entry[1]
            if "comparisons" in row:
                return row["comparisons"][-1]["ehp" if metric == "TotalEHP" else "combined"]
            return row["delta"].get(metric, 0)
        peak = max(best + others, key=gain)
        if gain(peak) > max(map(gain, shortlist)):
            shortlist[-1] = peak
    results = [_describe(plan, row, evaluated, score, shares) for plan, row, score in shortlist]
    return results, rejected, list(dict.fromkeys(reasons))


def plan_build(db, payload, *, ascendancy=False):
    """Generate a bounded shortlist locally. Only PoB-verified routes can win."""
    if not isinstance(payload, dict):
        raise ValueError(_BAD)
    points = payload.get("points", 5)
    refund, attribute = payload.get("refund", True), payload.get("attribute", True)
    guide, focus = payload.get("guide", "adaptive"), payload.get("focus", "attack")
    stats, weapon = payload.get("stats", {}), payload.get("weaponSet", 1)
    forecast = payload.get("forecast", False)
    weapon_types = payload.get("weapons", [])
    if (type(points) is not int or not 2 <= points <= 6 or type(refund) is not bool
            or type(attribute) is not bool or not isinstance(guide, str)
            or (guide == "own" and not payload.get("target"))
            or guide not in (*_GUIDES, "adaptive", "free", "own", "meta", "campaign", "skill")
            or (guide == "skill" and (payload.get("target") or not isinstance(payload.get("goalSkill"), str)
                                      or not 1 <= len(payload["goalSkill"]) <= 120))
            or not isinstance(focus, str) or focus not in _FOCUS
            or not isinstance(stats, dict) or type(weapon) is not int or weapon not in (1, 2, 3)
            or type(forecast) is not bool or forecast and ascendancy
            or not isinstance(weapon_types, list) or len(weapon_types) > 2
            or any(not isinstance(w, str) or len(w) > 60 for w in weapon_types)):
        raise ValueError(_BAD)
    # Optional previous stats are hints for generating attribute variants only.
    # Never use client measurements for feasibility, scoring or display.
    hints = {k: v for k, v in stats.items() if k.removeprefix("Req") in _ATTR.values()
             and type(v) in (float, int) and 0 <= v <= 100000}
    if forecast:
        for key in ("MissingFireResist", "MissingColdResist", "MissingLightningResist", "HitChance", "BlockChance",
                    "ManaCostPerSecond", "ManaRegen", "EnergyShield"):
            if type(stats.get(key)) in (float, int) and 0 <= stats[key] <= 10**9:
                hints[key] = stats[key]
    xml = _prepare(payload.get("build"))
    encounters = scenarios(xml, payload["roles"]) if "roles" in payload else []
    root = ET.fromstring(xml)
    spec, level = root.find("Tree/Spec"), int(root.find("Build").get("level"))
    target = _prepare(payload["target"]) if payload.get("target") else None
    goal = ET.fromstring(target).find("Tree/Spec") if target else None
    sid = latest(db, "1.0")["sid"]
    classes = {str(json.loads(p)["integerId"]): name for name, p in db.execute(
        "SELECT name,props FROM nodes WHERE sid=? AND id GLOB 'class:*' AND kind='class'", (sid,))}
    legacy, options, positions = _tree_data()
    hero, allocated, weapons = _allocation(spec, classes, legacy)
    branches = _asc_classes(db, sid, hero)
    current = _asc_name(spec, branches)
    if guide in _GUIDES and hero != "Duelist":
        raise ValueError("Выбери целевой билд того же класса.")
    wanted = None
    if goal is not None:
        other, hashes, specialized = _allocation(goal, classes, legacy)
        if hero != other:
            raise ValueError("Выбери целевой билд того же класса.")
        wanted = hashes - specialized
    preferred = _asc_name(goal, branches) if target else _GUIDES.get(guide, "")
    if guide == "meta":
        preferred = payload.get("ascendancy")
        if (target or not isinstance(preferred, str) or preferred not in branches.values()
                or not isinstance(payload.get("goalSkill"), str) or not 1 <= len(payload["goalSkill"]) <= 120):
            raise ValueError(_BAD)
    if current and preferred and current != preferred:
        raise ValueError("Восхождение цели не совпадает с текущим.")
    nodes, links = _graph(db, sid, hero, options)
    starts = {i for i, n in nodes.items() if n.get("classesStart")}
    start = next((i for i in starts if hero in nodes[i]["classesStart"]), None)
    all_ids = allocated | (wanted or set())
    if start is None or all_ids - nodes.keys() or (all_ids & starts) - {start}:
        raise ValueError("Узлы билда не совпали с деревом класса версии 1.0. Обнови экспорт в PoB.")
    nodes[start]["name"] = hero
    shared = {i for i, n in nodes.items() if not _EXCLUDED.intersection(n)}
    owned = _connected(start, (allocated - weapons) & shared, links)
    _attribute_choices(spec, nodes, options, owned)
    eligible = {i for i in shared - weapons if not nodes[i].get("isKeystone")
                and not nodes[i].get("isJewelSocket")} | {start}
    active = _skill(xml, weapon)
    if not active and isinstance(payload.get("skill"), str):
        active = payload["skill"][:120]
    skill = (_skill(target) or _skill(target, 2) or _skill(target, 3)) if target else (
        "Cyclone" if guide in _GUIDES else active)
    if encounters and not target and guide in ("adaptive", "free"):
        skill = payload.get("roleGoal") or encounters[1]["skill"]
        if skill not in [e["skill"] for e in encounters]:
            raise ValueError(_BAD)
    if guide in ("meta", "skill"):
        skill = payload["goalSkill"]
    if guide == "campaign":
        from .campaign_plans import ROUTES
        if target or hero not in ROUTES:
            raise ValueError(_BAD)
        skill = next(groups[0][0] for start, *groups in reversed(ROUTES[hero][1]) if start <= level)
    req, tags = _gem_goal(db, sid, skill, level)
    if guide == "skill" and not req:
        raise ValueError(_BAD)
    # Aim for the next gem ranks together. An attribute needed by both
    # skills is paid once, using the larger of the two requirements.
    requirements, guides = [], []
    needed = dict(req or {})
    affinity = _affinity(nodes, focus, tags)
    for encounter in encounters:
        name = encounter["skill"]
        required, types = (req, tags) if name == skill else _gem_goal(db, sid, name, level)
        if required:
            requirements.append(required)
            for attr in ("str", "dex", "int"):
                needed[attr] = max(needed.get(attr, 0), required[attr])
        if types:
            related = _affinity(nodes, _focus({"tags": types}), types)
            for node, value in related.items():
                affinity[node] += encounter["weight"] * value
    meta = None if target else passive_meta(hero, current or preferred, skill)
    if guide == "meta" and not meta:
        raise ValueError("Цель больше не входит в выборку. Выбери другой билд.")
    weights, choices = {}, {}
    if wanted is not None:
        _connected(start, wanted & shared, links)
        weights = dict.fromkeys(wanted, 1)
        other_nodes = {i: dict(nodes[i], name="Attribute") for i in wanted if nodes[i].get("isAttribute")}
        _attribute_choices(goal, other_nodes, options, other_nodes.keys())
        choices = {i: n["name"] for i, n in other_nodes.items() if n["name"] in _ATTR}
    elif meta:
        weights, choices = meta["nodes"], meta["attributes"]
    if encounters and not target:
        # Keep a chosen endgame direction. A second set of guides can suggest
        # a branch, but cannot replace the destination or pick an ascendancy.
        joint = {}
        for encounter in encounters:
            name = encounter["skill"]
            sample = meta if name == skill else passive_meta(hero, current or preferred, name)
            if not sample or (meta and sample["ascendancy"] != meta["ascendancy"]):
                continue
            guides.append({"skill": name, "count": sample["count"]})
            for i, vote in sample["nodes"].items():
                joint[i] = joint.get(i, 0) + vote * encounter["weight"]
        if joint:
            weights = {i: .5 * weights.get(i, 0) + .5 * joint.get(i, 0) for i in weights.keys() | joint.keys()}
    t = Tree(nodes, links, positions, options, owned, eligible, weights, choices,
             bool(target), focus, affinity)
    shares, league = {}, None
    if ascendancy:
        league, shares = _league()
        locked = current or (preferred if target else "")
        names = [locked] if locked else sorted(set(branches.values()), key=lambda n: (n != preferred, n))
        proposals = _asc_candidates(t, names, allocated, wanted if preferred else None, meta)
    elif forecast:
        t.interval = points
        t.purposes = _purposes(t, weapon_types, focus, tags)
        immediate = None
        if not t.target:
            current_tags = _gem_goal(db, sid, active, level)[1] if active != skill else tags
            current_focus = _focus({"tags": current_tags}) if current_tags else focus
            immediate = replace(t, weights={}, affinity=_affinity(nodes, current_focus, current_tags),
                                focus=current_focus, purposes=_purposes(t, weapon_types, current_focus, current_tags))
        proposals = _forecasts(t, hints, needed, refund, attribute, immediate)
    else:
        proposals = _ordinary(t, points, hints, needed, refund, attribute)
    info = {k: v for k, v in meta.items() if k not in ("nodes", "attributes", "trees")} if meta else None
    source = "target" if target and (not ascendancy or preferred) else "guides" if meta else "focus"
    answer = dict(source=source, meta=info,
                  skill=skill, currentSkill=active, level=level, base={}, tested=len(proposals),
                  rejected=0, reasons=[], warnings=[], winner=None, alternatives=[], ascensions=[],
                  requirement=req, league=league)
    if forecast:
        answer.update(interval=points, horizon=3*points)
    if not proposals:
        answer["reasons"] = ["Нет доступных шагов восхождения для этой цели." if ascendancy
                             else "Нет доступных шагов общего дерева для этой цели."]
        return answer
    plans = ([dict(ascendancy=p.ascendancy, path=[a["id"] for a in p.moves]) for p in proposals]
             if ascendancy else [p.moves for p in proposals])
    if encounters:
        ev = _paired_evaluation(encounters, plans, focus, ascendancy, forecast=forecast)
        answer.update(roles=ev["roles"], roleRequirements=requirements, roleGuides=guides)
    else:
        evaluate = evaluate_forecast if forecast else evaluate_ascendancies if ascendancy else evaluate_routes
        ev = evaluate(payload["build"], plans, focus)
    routes, rejected, reasons = _rank(proposals, ev, needed, preferred, shares)
    if encounters or forecast:
        answer["provisional"] = bool(routes and ev["warnings"])
    answer.update(base=ev["base"], currentSkill=ev["skill"], warnings=ev["warnings"],
                  rejected=rejected, reasons=reasons)
    if ascendancy:
        answer["ascensions"] = routes
    elif routes:
        answer.update(winner=routes[0], alternatives=routes[1:])
    return answer
