"""Use desktop Trader searches for rare items and check the winning listing IDs again."""
from copy import deepcopy
from decimal import Decimal
import math
import re
from urllib.parse import quote

from . import pob_trader
from .calculator import _validate_item
from .market import _batch, _catalogue, _currency_rates
from .optimizer import _cost
from .trade_search import _trade_url


def pricing(league, folder, mode, budget, currency):
    """TradeQueryGenerator's Exalted Orb Equivalent has no currency option."""
    snapshot = _batch(_catalogue(folder), None, league)
    units = _currency_rates(snapshot["groups"]["Currency"]) if snapshot else {}
    rates = {k: Decimal(str(v)) for k, v in units.get("rates", {}).items()}
    if units:
        # Rates are expressed per one unit of the snapshot's primary orb.
        # The primary currency can differ between leagues and observations.
        rates[units["unit"]] = Decimal(1)
    if mode == "unlimited":
        return rates, 0, units.get("observed")
    if currency == "exalted":
        return rates, budget, units.get("observed")
    if not rates.get(currency) or not rates.get("exalted"):
        raise ValueError("Для этой лиги нет курса валюты бюджета. Выбери ex или режим «Авто · без лимита».")
    maximum = _cost(budget) * rates["exalted"] / rates[currency]
    return rates, float(maximum), units.get("observed")


def _searches(rows, slots, currency, budget):
    queries = {r["slot"]: r["query"] for r in rows if r.get("query")}
    selected = {}
    for slot in slots:
        key = slot["slot"]
        if "url" not in slot or slot["skillRisk"] or slot["rarity"] == "UNIQUE":
            continue
        if key.startswith("Ring ") and any(k.startswith("Ring ") for k in selected):
            continue
        query = deepcopy(queries[key])
        filters = query["filters"]
        if not filters.get("type_filters", {}).get("filters", {}).get("category"):
            continue
        filters["type_filters"]["filters"]["rarity"] = {"option": "rare"}
        # Installed versions of the PoB add-on require a numeric upper bound.
        # In unlimited mode use the full supported price range.
        price = {"max": budget or 10**12}
        if currency:
            price["option"] = currency
        filters["trade_filters"] = {"filters": {"price": price}}
        # Let the simulator decide whether a cheap item clears the current score.
        query["stats"][0]["value"] = {"min": 0}
        selected[key] = query
        if len(selected) == 4:
            break
    return selected


def _candidate(entry, slot, query, stamp, budget, currency, rates=None):
    if not isinstance(entry, dict):
        return
    denomination = entry.get("currency")
    if (not isinstance(denomination, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", denomination)
            or rates is None and denomination != currency):
        return
    key, seller = entry.get("id"), entry.get("seller")
    if (not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", key)
            or not isinstance(seller, str) or not seller.strip() or len(seller) > 128
            or not seller.isprintable()):
        return
    try:
        amount = _cost(entry.get("amount"))
        if amount <= 0:
            return
        equivalent = amount if denomination == currency else None
        if denomination != currency and rates and denomination in rates and currency in rates:
            equivalent = amount * rates[currency] / rates[denomination]
        if budget is not None and (equivalent is None or equivalent > _cost(budget)):
            return
        text = _validate_item(entry.get("text"), slot)
    except ValueError:
        return
    lines = text.splitlines()
    if len(lines) < 4 or lines[0].lower() != "rarity: rare" or not all(lines[1:3]):
        return
    # Match the seller and weighted sum as in PoB's instant-buyout link,
    # further restricted to this base type, price and denomination.
    exact = deepcopy(query)
    exact["type"] = lines[2]
    trade = exact["filters"]["trade_filters"]["filters"]
    trade["account"] = {"input": seller}
    trade["price"] = dict(option=denomination, min=entry["amount"], max=entry["amount"])
    weight = entry.get("weight")
    if type(weight) in (int, float) and 0 < weight < 10**12:
        exact["stats"][0]["value"] = {"min": math.floor(weight) - 1, "max": math.ceil(weight) + 1}
    item = dict(name=lines[1], base=lines[2], item=text, mods=lines[3:], slot=slot,
                cost=entry["amount"], currency=denomination, seller=seller, listing=key, fetched=stamp)
    if rates is not None:
        item["equivalent"] = float(equivalent) if equivalent is not None else None
    return item, exact


def listings(exe, league, rows, report, budget, currency, *, rates=None, max_exalted=None):
    searches = _searches(rows, report["slots"], currency if rates is None else None,
                         budget if rates is None else max_exalted)
    if not searches:
        raise pob_trader.TraderUnavailable("noSlots")
    batches = pob_trader.request(exe, league, list(searches.values()))
    report["searched"] = list(searches)[:len(batches)]
    report["partial"] = len(batches) != len(searches)
    report["observed"] = max(b["time"] for b in batches) * 1000
    exact, items = {}, []
    for slot, batch in zip(searches, batches):
        entries = batch.get("items")
        if not isinstance(entries, list):
            raise pob_trader.TraderUnavailable("failed")
        for entry in entries[:10]:
            if (rates is not None and budget is not None and isinstance(entry, dict)
                    and isinstance(entry.get("currency"), str) and entry["currency"] != currency
                    and (entry["currency"] not in rates or currency not in rates)):
                report["missingRates"] = report.get("missingRates", 0) + 1
            candidate = _candidate(entry, slot, searches[slot], batch["time"], budget, currency, rates)
            if not candidate:
                continue
            item, query = candidate
            if item["listing"] in exact:
                continue
            exact[item["listing"]] = query
            items.append(item)
            # One ring search covers both positions. Keep the best swap for each listing.
            if slot.startswith("Ring "):
                for other in report["slots"]:
                    if (other["slot"].startswith("Ring ") and other["slot"] != slot
                            and other["rarity"] != "UNIQUE" and not other["skillRisk"]):
                        items.append({**item, "slot": other["slot"]})
    report["listings"] = len(exact)
    return items, exact


def verify(exe, league, report, exact):
    choices, seen = [], set()
    for item in report["upgrades"]:
        if item["listing"] not in seen:
            choices.append(item)
            seen.add(item["listing"])
        if len(choices) == 4:
            break
    report["upgrades"] = []
    if not choices:
        return
    queries = [exact[item["listing"]] for item in choices]
    try:
        results = pob_trader.request(exe, league, queries, verify=True)
    except (pob_trader.TraderUnavailable, OSError):
        results = []
    report["expired"] = 0
    for i, item in enumerate(choices):
        result = results[i] if i < len(results) else {}
        ids, search = result.get("ids"), result.get("search")
        # The trade site can return only the first page of IDs. Absence from
        # a partial or malformed page does not mean the listing has expired.
        total = result.get("total", len(ids) if isinstance(ids, list) else None)
        complete = (isinstance(ids, list) and type(total) is int and total == len(ids)
                    and all(isinstance(key, str) and key for key in ids))
        if complete and item["listing"] not in ids:
            report["expired"] += 1
            continue
        if (complete and len(ids) == 1 and isinstance(search, str)
                and re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", search)):
            item["verified"] = result["time"]
            item["url"] = f"https://www.pathofexile.com/trade2/search/poe2/{quote(league, safe='')}/{search}"
        else:
            item["url"] = _trade_url(league, queries[i])
        report["upgrades"].append(item)
    report["upgrades"].sort(key=lambda row: "verified" not in row)
