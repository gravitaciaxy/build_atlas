"""Generate a PoB weighted search locally. Only the trade site sees listings."""
import base64
import gzip
import json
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


def _generate(xml, trade):
    job = json.dumps({"trade": trade}, allow_nan=False).encode()
    try:
        result = _calculate(-2, b"\0".join((xml, b"", job)))
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
        raise RuntimeError(_FAILED) from None
    if "error" in result:
        raise ValueError(_ERRORS.get(result["error"], _FAILED))
    _verify_import(xml, result["before"])
    return result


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
