"""Screen single-slot upgrades against the active PoB export, entirely locally."""
import math
import re

from . import optimizer as opt
from .calculator import SLOTS, _attribute_warnings, _mod_warnings
from .market import _batch, _catalogue
from .mathcheck import check_snapshot
from .trade_candidates import candidates
from .trade_search import _generate, _trade_url, _validate_trade


_UNKNOWN = "Укажи одну цель, например «выживаемость», «урон», «здоровье», «энергощит» или «скорость бега»."
# Match the longer phrases first so that "damage over time" is not read as DPS.
_GOALS = {
    "PhysicalMaximumHitTaken": r"физ\w* (?:ваншот\w*|удар\w*|макс\w* хит\w*)|(?:max\w* )?phys\w* (?:max\w* )?hit\w*",
    "TotalDot": r"(?:урон\w* со временем|постепенн\w* урон\w*|дот\w*|damage over time|dot)(?: dps)?",
    "AverageDamage": r"средн\w* урон\w*|урон\w* за (?:удар|действие)|average (?:hit|damage)(?: per action)?",
    "FullDPS": r"(?:full|фулл?|полный|суммарный|общий) (?:урон|дпс|dps)",
    "TotalEHP": r"эффективн\w* здоров\w*|effective (?:hit pool|hp|health)|выжив\w*|живуч\w*|жир\w*|"
                r"защит\w*|не умирать|меньше умирать|ваншот\w*|ехп|ehp|surviv\w*|defen[cs]\w*|tank\w*",
    "EnergyShield": r"энерг\w* ?щит\w*|эс|es|energy shield",
    "Life": r"здоров\w*|жизн\w*|хп|hp|life|health",
    "EffectiveMovementSpeedMod": r"скорост\w* (?:бег\w*|передвиж\w*|движ\w*)|бег\w*|побыстрее|"
                                 r"быстрее бегать|мувспид\w*|(?:move\w*|run\w*) speed|movespeed|ms",
    "TotalDPS": r"урон\w*|дамаг\w*|дпс|dps|damage",
}


def _objective(need, fallback):
    if not isinstance(need, str) or len(need) > 160:
        raise ValueError(_UNKNOWN)
    if not need.strip():
        if fallback in opt.OBJECTIVES:
            return fallback
        raise ValueError(_UNKNOWN)
    text = " ".join(re.findall(r"\w+", need.casefold().replace("ё", "е")))
    matches = []
    for key, pattern in _GOALS.items():
        text, count = re.subn(rf"\b(?:{key.lower()}|{pattern})\b", " ", text)
        if count:
            matches.append(key)
    if len(matches) != 1:
        raise ValueError(_UNKNOWN)
    return matches[0]


def _slots(rows, before, objective, league):
    """Measure opportunity cost, never interpret a removed item as an upgrade."""
    stats = before["stats"]
    slots = []
    for row in rows:
        key = row["slot"]
        without = row.get("without", {})
        current = before["items"].get(key)
        loss = stats[objective] - without[objective] if objective in without else None
        needs = {}
        if current and without:
            for attr in ("Str", "Dex", "Int"):
                shortage = without.get("Req" + attr, 0) - without.get(attr, 0)
                if shortage > 0:
                    needs[attr] = shortage
            for stat in ("FireResist", "ColdResist", "LightningResist", "ChaosResist"):
                if stat in without and without[stat] < stats.get(stat, 0):
                    needs[stat] = stats[stat] - without[stat]
        skill_risk = bool(current and without and stats.get("TotalDPS", 0) > 0 and not without.get("TotalDPS"))
        result = dict(slot=key, current=current, rarity=row.get("rarity"), contribution=loss,
                      needs=needs, skillRisk=skill_risk, mods=row.get("mods", []))
        query = row.get("query")
        if query and query["stats"][0]["filters"]:
            result["url"] = _trade_url(league, query)
        else:
            result["unavailable"] = row.get("error", "weights")
        slots.append(result)
    # Show usable empty slots first, then the least costly replacements.
    # Build-defining uniques and slots that break requirements deserve care.
    return sorted(slots, key=lambda s: ("url" not in s, bool(s["current"]), s["skillRisk"], s["rarity"] == "UNIQUE",
                                        bool(s["needs"]), s["contribution"] is None, s["contribution"] or 0))


def _unique_url(item, league, level, budget, currency):
    return _trade_url(league, {
        "status": {"option": "securable"}, "name": item["name"], "type": item["base"],
        "stats": [{"type": "and", "filters": []}],
        "filters": {
            "trade_filters": {"filters": {"price": {"option": currency, "max": budget}}},
            "req_filters": {"filters": {"lvl": {"max": level}}},
            "misc_filters": {"filters": {"corrupted": {"option": "false"}}},
        },
    })


def _shortlist(xml, items, objective, minima, strict, limit):
    """Use transient PoB swaps to catch indirect effects before the slower full rebuilds."""
    if len(items) <= limit:
        return items, 0
    preview = [{"slot": item["slot"], "item": item["item"]} for item in items]
    try:
        scores = _generate(xml, dict(preview=preview, objective=objective, minima=minima, strict=strict))["preview"]
    except RuntimeError:
        # A timed-out preview can fall back to the slot-diverse template order.
        return items[:limit], 0
    ranked = [(score, item) for score, item in zip(scores, items, strict=True)
              if type(score) in (float, int) and math.isfinite(score)]
    ranked.sort(key=lambda pair: (-pair[0], pair[1]["cost"]))
    picks = [item for _, item in ranked[:limit]]
    if len(picks) < limit:
        picks.extend([item for item in items if item not in picks][:limit-len(picks)])
    return picks, len(ranked)


def _scenario(s):
    return {"stats": s["stats"], "enemy": s.get("enemy"), "enemyLevel": s["enemyLevel"]}


def _compare(xml, other, items, objective, minima, strict, enemy, before):
    # Exactly one swap at a time. Never charge for, or credit, a second change.
    choices, _, costs = opt._gear_options(items)
    plans = [{"ids": [], "cost": 0}] + [{"ids": [i], "cost": float(cost)} for i, cost in costs.items()]
    rows = opt._run(xml, other, choices, plans)
    original = rows[0]
    if (any(s.get("error") or objective not in s["stats"] or s["crosscheck"]["failed"] for s in original)
            or other and original[1].get("enemy") != enemy
            or original[0]["items"] != before["items"]
            or not math.isclose(original[0]["stats"][objective], before["stats"][objective], rel_tol=1e-8, abs_tol=1e-6)):
        raise ValueError("Не удалось воспроизвести условия боя в PoB.")
    base = min(s["stats"][objective] for s in original)
    eligible, rejected = opt._rank(plans, rows, objective, minima, strict)
    upgrades = []
    for row in eligible:
        if not row["ids"] or row["score"] <= base or math.isclose(row["score"], base, abs_tol=1e-6):
            continue
        item = items[row["ids"][0] - 1]
        upgrades.append({**item, "score": row["score"], "warnings": row["warnings"],
                         "scenarios": [_scenario(s) for s in row["scenarios"]]})
    excluded = [{"name": items[r["ids"][0] - 1]["name"], "slot": items[r["ids"][0] - 1]["slot"],
                 "reasons": r["reasons"], "warnings": r["warnings"]} for r in rejected if r["ids"]]
    return dict(baseline=base, upgrades=upgrades, rejected=excluded, evaluated=len(items),
                original=[_scenario(s) for s in original])


def trade_advice(db, payload, folder=None):
    required = {"build", "need", "league", "budget", "currency"}
    if (not isinstance(payload, dict) or not required <= payload.keys()
            or payload.keys() - required - {"objective", "minima", "enemy", "strict"}):
        raise ValueError("Проверь поля запроса оптимизации.")
    budget, currency = payload["budget"], payload["currency"]
    league = _validate_trade(payload["league"], budget, currency)
    objective = _objective(payload["need"], payload.get("objective"))
    xml, _, minima, strict, enemy = opt._settings({**payload, "objective": objective})
    other = opt._alternative(xml, enemy)
    scan = _generate(xml, dict(slots=SLOTS, objective=objective, budget=budget, currency=currency))
    before, warnings = scan["before"], scan["warnings"]
    if objective not in before["stats"]:
        raise ValueError(f"PoB не вернул {objective}.")
    warnings.extend(check_snapshot(before))
    warnings.extend(_mod_warnings(before, "В билде"))
    _attribute_warnings(before["stats"], "В билде", warnings)
    slots = _slots(scan["slots"], before, objective, league)
    summary = {k: before[k] for k in ("stats", "items", "className", "level", "skill", "weaponSet")}
    report = dict(objective=objective, before=summary, warnings=warnings, slots=slots,
                  observed=None, upgrades=[], rejected=[], evaluated=0, screened=0)
    snapshot = _batch(_catalogue(folder), None, league)
    if not snapshot:
        return report
    report["observed"] = snapshot["observed"]
    items = candidates(db, snapshot=snapshot, budget=budget, currency=currency, level=before["level"],
                       objective=objective, slots=[s["slot"] for s in slots], limit=300, include_indirect=True,
                       weapon_types=before["weaponTypes"], stats=before["stats"])
    if items:
        items, report["screened"] = _shortlist(xml, items, objective, minima, strict, 8 if other else 12)
        try:
            report.update(_compare(xml, other, items, objective, minima, strict, enemy, before))
        except (ValueError, RuntimeError) as exc:
            # A failed comparison must not discard the independently generated
            # weighted searches, or present a partial list of verified upgrades.
            report["error"] = str(exc)
        for item in report["upgrades"]:
            item["url"] = _unique_url(item, league, before["level"], budget, currency)
    return report
