"""Local, one-slot PoB trials for the build shown on the character page."""
from collections import defaultdict
import math

from . import optimizer
from .adaptive import adaptive_plan
from .calculator import SLOTS, _prepare
from .engine import upgrade_session
from .gear_combinations import RESISTS, losses
from .market import DEFAULT_LEAGUE
from .store import latest
from .trade_search import _generate, _validate_trade
from .upgrade_targets import ATTRIBUTES, search_url, targets


# Advice thresholds, not game rules. A large gain is measured on the character,
# never a weapon's local DPS, a stat weight or the price of an imagined listing.
THRESHOLDS = {"TotalDPS": 20, "TotalEHP": 15, "pool": 15, "resists": 25, "speed": 15, "attributes": 5}
_INVALID = "Проверь поля запроса оптимизации."
_CHANGED = "Не удалось воспроизвести условия боя в PoB."


def _gain(before, after, key):
    old = before.get(key, 0)
    return 100 * (after[key] / old - 1) if old > 0 and key in after else 0


def _impact(before, after, next_rank, target=None):
    if not after or losses(before, after):
        return None
    dps, ehp = (_gain(before, after, key) for key in ("TotalDPS", "TotalEHP"))
    if after.get("SpiritUnreserved", 0) < 0 or after.get("ManaCost", 0) > after.get("ManaUnreserved", math.inf):
        return None
    if any(after.get(a, 0) < after.get("Req"+a, 0) for a in ATTRIBUTES):
        return None
    if after.get("LifeUnreserved", 0) < 0 or after.get("ManaUnreserved", 0) < 0:
        return None
    # Retain readiness for the next gem rank, including on an amulet swap.
    gained = {}
    progress = 0
    for a in ATTRIBUTES:
        need = (next_rank or {}).get(a.lower(), 0)
        gap = max(need - before.get(a, 0), 0)
        left = max(need - after.get(a, 0), 0)
        if left > gap:
            return None
        # A player catching up on several ranks can also plan towards the
        # highest unlocked rank. Credit only the net reduction of the deficit.
        goal = max(need, (target or {}).get(a.lower(), 0))
        benefit = min(goal, after.get(a, 0)) - min(goal, before.get(a, 0))
        progress += benefit
        if benefit > 0:
            gained[a] = benefit
    resists = sum(after[k]-before[k] for k in RESISTS if k in before)
    speed = 100 * (after.get("EffectiveMovementSpeedMod", 0) - before.get("EffectiveMovementSpeedMod", 0))
    pool = "EnergyShield" if before.get("EnergyShield", 0) > before.get("Life", 0) else "Life"
    survival = _gain(before, after, pool)
    values = {"TotalDPS": dps, "TotalEHP": ehp, "pool": survival, "resists": resists,
              "speed": speed, "attributes": max(0, progress)}
    ratios = {k: v / THRESHOLDS[k] for k, v in values.items()}
    strongest = max(ratios, key=ratios.get)
    # A balanced upgrade wins ties. The score is internal and has no units.
    priority = ratios[strongest] + .18 * sum(ratios.values())
    if priority <= 0 or values[strongest] <= 0:
        return None
    return dict(values=values, pool=pool, gained=gained, strongest=strongest,
                priority=priority, major=ratios[strongest] >= 1 - 1e-8)


def _next_rank(adaptive, level):
    # A level-65 character can still be using a rank-5 gem. Do not assign
    # enormous attribute deficits to the rank after level 65 in that case.
    ranks, current = adaptive.get("ranks", []), adaptive.get("level")
    if current:
        return next((r for r in ranks if r["rank"] > current), None)
    return next((r for r in ranks if r["level"] > level), None)


def _rank_goal(adaptive, level, required):
    if not required:
        return None
    unlocked = [r for r in adaptive["ranks"] if r["rank"] >= required["rank"] and r["level"] <= level]
    return unlocked[-1] if unlocked else required


def _shortlist(xml, items, stats, required, goal, batch):
    preview = [{"item": item["item"], "slot": item["slot"]} for item in items]
    # PoB's misc calculator skips FullDPS unless explicitly requested.
    # Compare like for like when the original has groups contributing to it.
    request = dict(preview=preview, strict=True, profile=True)
    if "FullDPS" in stats:
        request["objective"] = "FullDPS"
    result = _generate(xml, request, batch=batch)
    slots = defaultdict(list)
    for item, after in zip(items, result["preview"], strict=True):
        change = _impact(stats, after, required, goal)
        if change:
            slots[item["slot"]].append((not change["major"], -change["priority"], item))
    # Every slot gets a full trial before extra simulations of the same slot.
    ordered = [(index, minor, score, item) for rows in slots.values()
               for index, (minor, score, item) in enumerate(sorted(rows, key=lambda r: r[:2]))]
    return [item for _, _, _, item in sorted(ordered, key=lambda r: r[:3])[:12]]


def build_upgrades(db, payload):
    if not isinstance(payload, dict) or set(payload) - {"build", "league", "budget", "currency"}:
        raise ValueError(_INVALID)
    budget = payload.get("budget")
    currency = payload.get("currency", "exalted")
    league = _validate_trade(payload.get("league", DEFAULT_LEAGUE), 1 if budget is None else budget, currency)
    xml = _prepare(payload.get("build"))
    sid = latest(db, "1.0")["sid"]
    with upgrade_session() as batch:
        return _compare(db, sid, xml, league, budget, currency, batch)


def _compare(db, sid, xml, league, budget, currency, batch):
    scan = _generate(xml, dict(inspect=SLOTS), batch=batch)
    before = scan["before"]
    adaptive = adaptive_plan(db, sid, xml, before)
    required = _next_rank(adaptive, before["level"])
    goal = _rank_goal(adaptive, before["level"], required)
    items = list(targets(db, sid, before, scan["slots"], adaptive.get("focus"), required, goal))
    report = dict(league=league, budget=budget, currency=currency, thresholds=THRESHOLDS, nextRank=required, rankGoal=goal,
                  before={k: before[k] for k in ("level", "className", "skill", "weaponSet", "stats", "items", "profile")},
                  protected=[s for s, row in scan["slots"].items() if row["rarity"] in ("UNIQUE", "RELIC")],
                  disabled=bool(before.get("disabled")),
                  screened=len(items), evaluated=0, upgrades=[], rejected=0, warnings=scan["warnings"])
    if before.get("skillGroups"):
        report["before"]["skillGroups"] = before["skillGroups"]
    if not items or report["disabled"]:
        return report
    shortlist = _shortlist(xml, items, before["stats"], required, goal, batch)
    if not shortlist:
        return report
    choices = [{"slot": item["slot"], "item": item["item"]} for item in shortlist]
    plans = [{"ids": []}] + [{"ids": [i]} for i in range(1, len(choices)+1)]
    rows = optimizer._run(xml, b"", choices, plans, benchmarks=True, batch=batch)
    original = rows[0][0]
    if (original.get("error") or any(before.get(k) != original.get(k) for k in
            ("level", "items", "weaponSet", "className", "skillId", "mainGroup", "enemyLevel", "enemy"))
            or any(not math.isclose(value, original["stats"].get(k, math.nan), rel_tol=1e-8, abs_tol=1e-6)
                   for k, value in before["stats"].items())):
        raise ValueError(_CHANGED)
    stats = original["stats"]
    objective = "TotalDPS" if stats.get("TotalDPS", 0) > 0 else "TotalEHP"
    floors = {k: stats[k] for k in RESISTS if k in stats}
    report.update(evaluated=len(shortlist), warnings=original["warnings"])
    reasons = optimizer._problems(original, original, objective, floors, True)
    reasons.extend(optimizer._fixed_issues(plans[0], original, original, None))
    if reasons:
        report.update(reasons=reasons, rejected=len(shortlist))
        return report
    winners = {}
    for item, plan, (row,) in zip(shortlist, plans[1:], rows[1:], strict=True):
        slot = item["slot"]
        if (optimizer._problems(row, original, objective, floors, True)
                or optimizer._fixed_issues(plan, original, row, None)
                or row.get("charmLimit", 0) < original.get("charmLimit", 0)
                or slot not in row["items"]):
            report["rejected"] += 1
            continue
        change = _impact(stats, row["stats"], required, goal)
        if not change:
            report["rejected"] += 1
            continue
        if slot in winners:
            best = winners[slot]
            if (best["major"], best["priority"]) >= (change["major"], change["priority"]):
                continue
        winners[slot] = dict(change, slot=slot, current=before["items"].get(slot), base=item["base"],
                             baseLevel=item["baseLevel"], currentLevel=scan["slots"].get(slot, {}).get("level"),
                             item=item["item"], mods=item["mods"], implicit=item["implicit"],
                             after=row["stats"], url=search_url(db, sid, item, league, before["level"], budget, currency,
                                 without=scan["slots"].get(slot, {}).get("without") or stats))
    report["upgrades"] = sorted(winners.values(), key=lambda row: (not row["major"], -row["priority"], row["slot"]))
    report["provisional"] = bool(report["warnings"] and report["upgrades"])
    return report
