"""Generate a PoB weighted search locally. Only the trade site sees listings."""
import base64
import gzip
import json
import math
import re
import subprocess
from urllib.parse import quote

from .calculator import SLOTS, _MESSAGES, _prepare, _verify_import
from .engine import _calculate
from .optimizer import OBJECTIVES, _cost


_CURRENCIES = ("exalted", "chaos", "divine", "vaal", "aug", "transmute", "regal", "annul", "alch", "mirror")
_ERRORS = {
    "load": _MESSAGES["load"],
    "empty": "В этом слоте нет предмета. Выбери занятый слот, чтобы PoB определил тип вещи.",
    "unsupported": "PoB не поддерживает поиск для этого типа предмета.",
    "weights": "PoB не нашёл полезных свойств для этой цели. Выбери другую цель или слот.",
}
_FAILED = "PoB не смог подготовить поиск на трейде. Проверь билд и локальный движок."


def _validate_trade(league, budget, currency):
    if not isinstance(league, str) or not re.fullmatch(r"[\w][\w '\u2019().-]{0,99}", league.strip()):
        raise ValueError("Укажи название лиги как на сайте торговли.")
    if currency not in _CURRENCIES:
        raise ValueError("Для поиска на трейде выбери валюту PoB, например ex, chaos, div или vaal.")
    if _cost(budget) <= 0:
        raise ValueError("Для поиска на трейде укажи бюджет больше нуля.")
    return league.strip()


def _generate(xml, trade, *, batch=None):
    job = json.dumps({"trade": trade}, allow_nan=False).encode()
    try:
        payload = b"\0".join((xml, b"", job))
        result = batch(payload) if batch else _calculate(-2, payload)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
        raise RuntimeError(_FAILED) from None
    if "error" in result:
        raise ValueError(_ERRORS.get(result["error"], _FAILED))
    _verify_import(xml, result["before"])
    if "slots" in trade or "slot" in trade:
        before = result["before"]
        for row in result["slots"] if "slots" in trade else [result]:
            if row.get("query"):
                stats = row.get("without") or before["stats"]
                row["query"]["filters"]["req_filters"] = requirements(
                    before["level"], stats, slot=row.get("slot", trade.get("slot")), category=row.get("category"))
                if not trade.get("combined"):
                    protect_stats(row["query"], before["stats"], stats)
    return result


def requirements(level, stats=None, *, slot=None, category=None):
    """Limit what a base can require, excluding its own bonuses.

    On Trade an absent requirement is not indexed as zero. Adding max Str,
    Dex and Int to a ring query can exclude every ring. These bases only
    require a level. This does not change the required *bonuses* generated
    by protect_stats or the full PoB validation of the equipped set.
    """
    limits = {"lvl": {"max": level}}
    if (slot in ("Belt", "Amulet", "Ring") or
            (slot or "").startswith(("Ring ", "Jewel ", "Flask ", "Charm ", "Prospero's Coin ")) or
            category in ("Quiver", "Ring", "Amulet", "Belt", "Jewel", "Flask", "Charm", "Prospero's Coin")):
        return {"filters": limits}
    for key in ("Str", "Dex", "Int"):
        value = (stats or {}).get(key)
        if isinstance(value, (int, float)) and math.isfinite(value):
            limits[key.lower()] = {"max": max(0, math.floor(value))}
    return {"filters": limits}


def protect_stats(query, target, without):
    """Require only what this slot needs to restore. Keep Sum as group 0.

    Total pseudo stats include implicits and hybrid rolls. A cap or a
    requirement already covered by other slots costs no affix here.
    """
    filters = []
    for key, name in (("Str", "strength"), ("Dex", "dexterity"), ("Int", "intelligence"),
                      ("FireResist", "fire_resistance"), ("ColdResist", "cold_resistance"),
                      ("LightningResist", "lightning_resistance"), ("ChaosResist", "chaos_resistance")):
        if key not in target or key not in without:
            continue
        minimum = target[key]
        if key in ("Str", "Dex", "Int"):
            minimum = min(minimum, without.get("Req" + key, 0))
        loss = math.ceil(minimum - without[key])
        if loss > 0:
            filters.append({"id": "pseudo.pseudo_total_" + name, "value": {"min": loss}})
    groups = query["stats"]
    if filters:
        group = next((g for g in groups if g["type"] == "and" and not g.get("disabled")), None)
        if group is None:
            groups.append({"type": "and", "filters": filters})
        else:
            group["filters"].extend(filters)
    if groups[0]["type"] == "weight":
        # Leave space for the three new requirement limits and the mandatory
        # mods within TradeQueryGenerator's query complexity budget.
        mandatory = sum(len(g["filters"]) for g in groups[1:])
        del groups[0]["filters"][max(1, 28 - mandatory):]


def _trade_url(league, query):
    # PoB's browser link encodes the query itself, not the POST {query,sort}
    # envelope. Never include the snapshot, character name or exported build.
    raw = json.dumps(query, separators=(",", ":"), allow_nan=False).encode()
    encoded = base64.urlsafe_b64encode(gzip.compress(raw, mtime=0)).decode("ascii")
    return f"https://www.pathofexile.com/trade2/search/poe2/{quote(league, safe='')}/{encoded}"


def trade_search(payload: dict) -> dict:
    if (not isinstance(payload, dict)
            or set(payload) != {"build", "slot", "objective", "league", "budget", "currency"}
            or payload["slot"] not in SLOTS or payload["objective"] not in OBJECTIVES):
        raise ValueError("Проверь слот и цель поиска на трейде.")
    league = _validate_trade(payload["league"], payload["budget"], payload["currency"])
    xml = _prepare(payload["build"])
    result = _generate(xml, {k: payload[k] for k in ("slot", "objective", "budget", "currency")})
    before = result["before"]
    query = result["query"]
    weights = query["stats"][0]["filters"]
    if not weights:
        raise ValueError(_ERRORS["weights"])
    return {"url": _trade_url(league, query), "skill": before["skill"], "level": before["level"],
            "category": result["category"], "filters": len(weights)}
