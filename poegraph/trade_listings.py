"""Use desktop Trader searches and check the winning listing IDs again."""
from copy import deepcopy
from decimal import Decimal
import math
import re
from urllib.parse import quote

from . import pob_trader
from .calculator import _item_text
from .gear_slots import SUPPLIES, known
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
        if not known(slot):
            return
        text = _item_text(entry.get("text"))
    except ValueError:
        return
    lines = text.splitlines()
    if len(lines) < 4 or not all(lines[1:3]):
        return
    if slot in SUPPLIES:
        # Magic items have no rare name. Trader puts the whole type line,
        # including affix names, on the second line of the clipboard text.
        base = query.get("type")
        if (lines[0].lower() != "rarity: magic" or not isinstance(base, str) or not base
                or base not in lines[1] or not base.endswith((" Flask", " Charm"))
                or query["filters"]["type_filters"]["filters"]["rarity"]["option"] != "magic"):
            return
        mods = lines[2:]
    else:
        if lines[0].lower() != "rarity: rare":
            return
        base, mods = lines[2], lines[3:]
    # Match the seller and weighted sum as in PoB's instant-buyout link,
    # further restricted to this base type, price and denomination.
    exact = deepcopy(query)
    exact["type"] = base
    trade = exact["filters"]["trade_filters"]["filters"]
    trade["account"] = {"input": seller}
    trade["price"] = dict(option=denomination, min=entry["amount"], max=entry["amount"])
    weight = entry.get("weight")
    if type(weight) in (int, float) and 0 < weight < 10**12:
        exact["stats"][0]["value"] = {"min": math.floor(weight) - 1, "max": math.ceil(weight) + 1}
    item = dict(name=lines[1], base=base, item=text, mods=mods, slot=slot,
                cost=entry["amount"], currency=denomination, seller=seller, listing=key, fetched=stamp)
    if type(weight) in (int, float) and 0 < weight < 10**12:
        # This is the site's Sum for one specific search, never a build score.
        item["tradeSum"] = weight
    if rates is not None:
        item["equivalent"] = float(equivalent) if equivalent is not None else None
    return item, exact


def listings(exe, league, rows, report, budget, currency, *, rates=None, max_exalted=None, searches=None):
    if searches is None:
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
            # Share a physical offer across interchangeable positions. PoB
            # still validates the slot, the original trigger and the belt.
            if slot.startswith(("Ring ", "Jewel ", "Charm ", "Prospero's Coin ")):
                for other in report["slots"]:
                    if (other["slot"].startswith(slot.rpartition(" ")[0]+" ") and other["slot"] != slot
                            and other["rarity"] != "UNIQUE" and not other["skillRisk"]):
                        items.append({**item, "slot": other["slot"]})
    report["listings"] = len(exact)
    return items, exact


def _confirmation(result, key):
    """Only a complete, singleton page can be an individual purchase link."""
    ids = result.get("ids")
    total = result.get("total", len(ids) if isinstance(ids, list) else None)
    if (not isinstance(ids, list) or type(total) is not int or total != len(ids)
            or not all(isinstance(v, str) and v for v in ids)):
        return "incomplete"
    if not ids:
        return "absent"
    if key not in ids:
        return "different"
    if len(ids) > 1:
        return "ambiguous"
    if type(result.get("time")) is not int:
        return "invalid"
    return None


def _confirmed_url(league, item, query, result):
    """Only called for a singleton page containing the exact listing ID."""
    search = result.get("search")
    # Trade 2 returns both short search keys and URL-safe encoded queries.
    # A weighted query can be hundreds of characters long. It is not the
    # item ID validated in _candidate. Never interpolate a path or a URL.
    if isinstance(search, str) and re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", search):
        return f"https://www.pathofexile.com/trade2/search/poe2/{quote(league, safe='')}/{search}"
    if search not in (None, ""):
        return None
    # If the server omitted the key, encode the very same verified query
    # locally. Do not construct a wider seller search or use live data from
    # any other item. Price, currency and seller must still be pinned.
    trade = query.get("filters", {}).get("trade_filters", {}).get("filters", {})
    price = trade.get("price", {})
    if (item.get("seller") and item.get("currency") and item.get("cost")
            and trade.get("account", {}).get("input") == item["seller"]
            and price.get("option") == item["currency"]
            and price.get("min") == price.get("max") == item["cost"]):
        return _trade_url(league, query)
    return None


def _retry_query(query):
    """Drop display-derived Sum bounds and rare type text, never seller or price.

    The result must still contain exactly the original ID. Keep the category,
    required bonuses, level and attribute thresholds. Magic bases must stay
    named for the native Trader's supply check.
    """
    filters = query.get("filters", {})
    trade = filters.get("trade_filters", {}).get("filters", {})
    price = trade.get("price", {})
    if (not trade.get("account", {}).get("input") or not price.get("option")
            or not price.get("min") or price["min"] != price.get("max") or not query.get("stats")
            or query["stats"][0].get("type") != "weight"):
        return None
    kind = filters.get("type_filters", {}).get("filters", {})
    retry = deepcopy(query)
    if kind.get("rarity", {}).get("option") == "rare" and kind.get("category", {}).get("option"):
        retry.pop("type", None)
    retry["stats"][0]["value"] = {"min": 0}
    return retry if retry != query else None


def verify(exe, league, report, exact, *, strict=False):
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
        if strict:
            raise
        results = []
    if strict:
        if len(results) != len(queries):
            raise pob_trader.TraderUnavailable("partial")
        # A transient pause or error is not evidence that a set has sold.
        # Only retry genuinely empty exact searches once, in the same queue.
        retry = {}
        for i, item in enumerate(choices):
            if _confirmation(results[i], item["listing"]) == "absent":
                query = _retry_query(queries[i])
                if query:
                    retry[i] = query
        if retry:
            repeated = pob_trader.request(exe, league, list(retry.values()), verify=True)
            if len(repeated) != len(retry):
                raise pob_trader.TraderUnavailable("partial")
            results = list(results)
            for idx, result in zip(retry, repeated, strict=True):
                results[idx] = result
                queries[idx] = retry[idx]
    report["expired"] = 0
    for i, item in enumerate(choices):
        result = results[i] if i < len(results) else {}
        issue = _confirmation(result, item["listing"])
        if not issue:
            url = _confirmed_url(league, item, queries[i], result)
            if not url:
                issue = "invalid"
        if issue and strict:
            counts = report.setdefault("verificationIssues", {})
            counts[issue] = counts.get(issue, 0) + 1
        if issue in ("absent", "different"):
            report["expired"] += 1
            continue
        if not issue:
            item["verified"] = result["time"]
            item["url"] = url
        elif strict:
            continue
        else:
            item["url"] = _trade_url(league, queries[i])
        report["upgrades"].append(item)
    report["upgrades"].sort(key=lambda row: "verified" not in row)
