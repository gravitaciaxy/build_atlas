"""Supply offers and per-slot searches for a joint equipment plan."""
from copy import deepcopy
from decimal import Decimal
import re

from . import pob_trader, trade_listings
from .calculator import _item_text
from .gear_combinations import RESISTS, RINGS
from .gear_slots import CHARMS, COINS, FLASKS, SPECIAL, SUPPLIES, known, slots_for
from .optimizer import _cost
from .trade_search import _trade_url, protect_stats, requirements
from .upgrade_targets import ATTRIBUTES, _bases, _pool, _select_bases, search_url


_MAX_INPUTS = 40
_INVALID = "Проверь поля запроса оптимизации."
_CATEGORIES = {
    **dict.fromkeys(RINGS, "accessory.ring"), "Amulet": "accessory.amulet",
    "Belt": "accessory.belt", "Boots": "armour.boots", "Helmet": "armour.helmet",
    "Body Armour": "armour.chest", "Gloves": "armour.gloves",
}


def manual(inputs, currency):
    """Validate the clipboard before opening PoB. Each row represents one copy."""
    if not isinstance(inputs, list) or not 1 <= len(inputs) <= _MAX_INPUTS:
        raise ValueError(f"Добавь от 1 до {_MAX_INPUTS} предметов.")
    result = []
    for index, row in enumerate(inputs, 1):
        if not isinstance(row, dict) or set(row) != {"item", "cost", "slot"}:
            raise ValueError(f"Проверь предмет №{index}.")
        try:
            slot = row["slot"]
            if slot not in ("auto", "Ring") and not known(slot):
                raise ValueError("Неизвестный слот экипировки.")
            text = _item_text(row["item"])
            _cost(row["cost"])
            if not text:
                raise ValueError("Вставь текст предмета.")
        except ValueError as exc:
            raise ValueError(f"№{index} · {exc}") from None
        lines = text.splitlines()
        start = 2 if lines[0].lower().startswith("item class:") else 1
        if not lines[start:]:
            raise ValueError(f"Проверь предмет №{index}.")
        # No listing ID is available. Pasting the same offer a second time
        # (even for another position) does not make another copy available.
        key = "\n".join(line.strip() for line in lines[start:] if line.strip()
                        and not line.startswith(("Note:", "Price:"))).casefold()
        named = lines[start-1].lower().endswith(("rare", "unique", "relic"))
        base = lines[start+1] if named and len(lines) > start+1 else lines[start]
        result.append(dict(item=text, slot=slot, name=lines[start], base=base, key=key,
                           index=index, currency=currency, cost=row["cost"]))
    return result


def placements(rows, available):
    """PoB validates the real base, including magic names and both hands.

    A duplicate placement is never another purchasable copy. For a known
    category we only test the relevant slots, otherwise ask the engine.
    """
    for row in rows:
        slot = row["slot"]
        if slot == "auto":
            choices = available
        elif slot == "Ring":
            choices = RINGS
        else:
            choices = (slot,)
        for choice in choices:
            if choice in available:
                yield dict(row, slot=choice)


def _filters(db, sid):
    names = {k: "#% to "+k.removesuffix("Resist")+" Resistance" for k in RESISTS}
    names.update({k: "# to "+a for k, a in ATTRIBUTES.items()})
    names["all"] = "#% to all Elemental Resistances"
    names["Life"] = "# to maximum Life"
    names["EnergyShield"] = "# to maximum Energy Shield"
    names["Movement"] = "#% increased Movement Speed"
    names["ManaLeech"] = "Leech #% of Physical Attack Damage as Mana"
    names["LifeLeech"] = "Leech #% of Physical Attack Damage as Life"
    names["Accuracy"] = "# to Accuracy Rating"
    names["ManaRegen"] = "#% increased Mana Regeneration Rate"
    reverse = {value: key for key, value in names.items()}
    rows = db.execute("""SELECT id,name FROM nodes INDEXED BY by_kind WHERE sid=? AND kind='trade_filter'
                         AND name IN (""" + ",".join("?" for _ in names) + ") ORDER BY id", (sid, *names.values()))
    return [(reverse[name], entry.removeprefix("filter:")) for entry, name in rows
            if re.fullmatch(r"filter:(?:explicit|implicit)\.stat_\d+", entry)]


def weighted(row, priority, ids, level, maximum, currency, *, offset=0):
    """Keep PoB's weights and favour stats missing when this piece is taken off."""
    slot = row["slot"]
    query = deepcopy(row.get("query"))
    if not query:
        if slot not in _CATEGORIES:
            return None
        query = {"status": {"option": "securable"}, "stats": [{"type": "weight", "filters": []}],
                 "filters": {"type_filters": {"filters": {"category": {"option": _CATEGORIES[slot]}}}}}
    filters = query["filters"]
    category = filters.get("type_filters", {}).get("filters", {})
    if not category.get("category") or query["stats"][0]["type"] != "weight":
        return None
    category["rarity"] = {"option": "rare"}
    stats = row.get("without") or priority.base
    filters["req_filters"] = requirements(level, stats, slot=slot, category=row.get("category"))
    filters["trade_filters"] = {"filters": {"price": {"max": maximum, "option": currency}}}
    group = query["stats"][0]
    group["value"] = {"min": 0}
    original = group["filters"]
    # Stat group 0 is sorted by Sum in the opt-in Trader. Two ring searches
    # should find complementary offers even when both existing rings are empty.
    need = {k: stats.get("Missing"+k, 0) for k in RESISTS[:3]}
    positive = sorted((k for k in need if need[k] > 0), key=lambda k: -need[k])
    boost = {k: (.8 if priority.resists else .35) for k in positive}
    if positive:
        boost[positive[offset % len(positive)]] *= 2
        boost["all"] = sum(boost.values())
    # Keep useful stats in the candidate pool even when the character
    # already meets the requirements. These are weights, never hard slot
    # minima: a complementary item can restore them in the full simulation.
    for k in (*RESISTS, "Life", "EnergyShield", *ATTRIBUTES):
        if stats.get(k, 0)+stats.get(k+"OverCap", 0) < (
                priority.base.get(k, 0)+priority.base.get(k+"OverCap", 0)):
            boost[k] = max(boost.get(k, 0), .5 if k in ATTRIBUTES or k in RESISTS else .15)
    for k in ATTRIBUTES:
        if stats.get(k, 0) < priority.needs[k]:
            boost[k] = 1.4 if priority.goal == "attributes" or priority.repair else .5
    # A ring with leech can be the only source of sustain. Sum often
    # misses that requirement even if the build has uncapped resistances.
    # Keep these soft so two complementary offers can still be found.
    if slot in RINGS or slot in ("Amulet", "Gloves"):
        for kind in ("Mana", "Life"):
            k = kind+"LeechGainRate"
            if stats.get(k, 0) < priority.base.get(k, 0):
                boost[kind+"Leech"] = 4
        if stats.get("HitChance", 100) < priority.base.get("HitChance", 0):
            boost["Accuracy"] = .06
        if stats.get("ManaRegen", 0) < priority.base.get("ManaRegen", 0):
            boost["ManaRegen"] = .45
    scale = max((abs(f["value"]["weight"]) for f in original), default=1) or 1
    extra = {}
    if not original and not boost:
        boost[priority.pool] = 1
    if slot == "Boots":
        boost["Movement"] = .5
    if (not slot.startswith(("Weapon", "Jewel ")) or row.get("category") in ("Shield", "Focus")):
        for key, fid in ids:
            if key in boost:
                extra[fid] = {"id": fid, "value": {"weight": round(max(.001, scale*boost[key]), 4)}}
    # Stay below PoB's filter budget and never give one stat two weights.
    for f in original:
        extra.setdefault(f["id"], f)
    group["filters"] = list(extra.values())[:28]
    return query if group["filters"] else None


def _auxiliary_query(db, sid, base, level, maximum, currency):
    """Weight local recovery or duration. These items have no permanent DPS."""
    kind = base["type"]
    stats = {"Flask": (("FlaskIncreasedRecoveryAmount", 1), ("FlaskChargesUsed", -.65),
                       ("FlaskIncreasedMaxCharges", .25)),
             "Charm": (("CharmIncreasedDuration", 1), ("FlaskChargesUsed", -.9),
                       ("FlaskIncreasedMaxCharges", .35)),
             "Prospero's Coin": (("BlockPercent", 1), ("PhysicalDamageTakenAsFirePercent", .7),
                                 ("GlobalCooldownRecovery", .5))}
    pool, weights = _pool(db, sid, base, level), {}
    for group, weight in stats[kind]:
        for key in pool.get(group, {}).get("tradeHashes", {}):
            fid = "explicit.stat_" + key
            found = db.execute("SELECT name FROM nodes WHERE sid=? AND id=? AND kind='trade_filter'",
                               (sid, "filter:" + fid)).fetchone()
            if found:
                # The game's reduced Charges per use roll has a negative
                # value in the trade site's increased Charges per use filter.
                weights[fid] = -weight if weight < 0 and " reduced " in found[0] else weight
    if not weights:
        return None
    group = {"type": "weight", "value": {"min": 0},
             "filters": [{"id": key, "value": {"weight": value}} for key, value in weights.items()]}
    rarity = "magic" if kind in ("Flask", "Charm") else "rare"
    return {"type": base["name"], "status": {"option": "securable"}, "stats": [group],
            "filters": {"type_filters": {"filters": {"rarity": {"option": rarity}}},
                        "req_filters": requirements(level),
                        "trade_filters": {"filters": {"price": {"max": maximum, "option": currency}}}}}


def _auxiliary_searches(db, sid, before, supplies, level, maximum, currency, locked):
    if not before or not (supplies or before.get("coins")):
        return {}
    active = [s for s in slots_for(before) if s not in locked and (s in COINS or supplies and s in SUPPLIES)]
    if not active:
        return {}
    bases, searches = _bases(db, sid, level), {}
    used = {before["gear"][k]["base"] for k in CHARMS if k in before["gear"]}
    for slot in active:
        old = before["gear"].get(slot, {})
        if slot in CHARMS and "Belt" in locked and CHARMS.index(slot) >= before["charmLimit"]:
            continue
        if slot in FLASKS and ((slot == "Flask 1" and before["stats"].get("Life", 0) <= 1)
                              or (slot == "Flask 2" and not before["stats"].get("ManaUnreserved", 0))):
            continue
        for base in _select_bases(bases, slot, old, before["stats"], None, (), ()):
            if slot in CHARMS and not old and base["name"] in used:
                continue
            query = _auxiliary_query(db, sid, base, level, maximum, currency)
            if query:
                searches[slot] = query
                used.add(base["name"])
                break
    return searches


def searches(db, sid, rows, priority, league, maximum, currency, locked):
    """Independent, local trade filters. Never imply a set or a quoted price."""
    before = priority.equipment
    level = before["level"]
    # A speculative belt upgrade cannot unlock a charm in a one-slot search.
    locked = set(locked).union(CHARMS[before.get("charmLimit", 0):])
    extra = _auxiliary_searches(db, sid, before, True, level, maximum, currency, locked)
    by_slot = {r["slot"]: r for r in rows if r.get("error") != "locked"}
    ids, links = _filters(db, sid), []
    for slot in slots_for(before):
        if slot in locked:
            continue
        query = extra.get(slot)
        row = by_slot.get(slot)
        without = (row or {}).get("without") or priority.base
        if row:
            query = weighted(row, priority, ids, level, maximum, currency,
                             offset=RINGS.index(slot) if slot in RINGS else 0)
        # Older PoB versions can lack weights for a base. Search that exact
        # base instead of inventing a weapon class or an incompatible offhand.
        gear = before["gear"].get(slot, {})
        if not query and gear.get("base") and slot not in SPECIAL:
            query = {"type": gear["base"], "status": {"option": "securable"},
                     "stats": [{"type": "and", "filters": []}],
                     "filters": {"type_filters": {"filters": {"rarity": {"option": "rare"}}},
                                 "req_filters": requirements(level, without, slot=slot,
                                                              category=(row or {}).get("category")),
                                 "trade_filters": {"filters": {"price": {"max": maximum, "option": currency}}}}}
        if query:
            protect_stats(query, priority.base, without)
            links.append({"slot": slot, "url": _trade_url(league, query),
                          "requirements": query["filters"]["req_filters"]["filters"],
                          "weighted": query["stats"][0]["type"] == "weight"})
    return links


def fetch(db, sid, trader, rows, priority, report, league, level, budget, currency, protected, progress):
    """Cover every eligible slot through PoB's own four-query queue."""
    by_slot = {r["slot"]: r for r in rows if r["slot"] not in protected and r.get("error") != "locked"}
    extra = _auxiliary_searches(db, sid, priority.equipment, report.get("supportsSupplies"),
                                level, budget, currency, protected)
    if priority.equipment:
        report["manualOnly"] = [s for s in slots_for(priority.equipment)
                                if s in SPECIAL and s not in protected and s not in extra]
    for slot in extra:
        by_slot[slot] = {"slot": slot}
    if priority.goal == "utility":
        prefer = ["Boots", "Belt", *FLASKS, *CHARMS]
    elif priority.resists:
        prefer = [*RINGS, "Amulet", "Belt", "Boots"]
    elif priority.repair or priority.goal == "attributes":
        prefer = ["Amulet", *RINGS, "Belt"]
    elif priority.goal == "defence":
        prefer = ["Body Armour", "Helmet", "Belt", "Ring 1"]
    else:
        prefer = ["Weapon 1", "Gloves", "Ring 1", "Amulet"]
    filters = _filters(db, sid)
    searches, ring_count = {}, 0
    hands = ("Weapon 1", "Weapon 2")
    dual = (all(s in by_slot for s in hands) and by_slot[hands[0]].get("category")
            and by_slot[hands[0]]["category"] == by_slot[hands[1]].get("category"))
    for slot in dict.fromkeys((*prefer, *by_slot)):
        row = by_slot.get(slot)
        if not row:
            continue
        second = slot in RINGS and ring_count > 0 or dual and slot == hands[1] and hands[0] in searches
        # In a pair one item always costs at most half the budget. Keep
        # the first search unrestricted so that 8 + 2 can still win.
        maximum = float(_cost(budget)/2) if second and budget >= 2 else budget
        query = extra.get(slot) or weighted(row, priority, filters, level, maximum, currency,
                                            offset=ring_count if second else 0)
        if query and query not in searches.values():
            searches[slot] = query
            ring_count += int(slot in RINGS)
    if not searches:
        raise pob_trader.TraderUnavailable("noSlots")
    report.update(searched=[], partial=False, listings=0)
    items, exact = [], {}
    ordered = list(searches.items())
    for start in range(0, len(ordered), 4):
        progress("listings", len(ordered)-start)
        params = {"slots": [{"slot": s, "rarity": r.get("rarity"), "skillRisk": False}
                            for s, r in by_slot.items()]}
        try:
            chunk, queries = trade_listings.listings(trader, league, rows, params, budget, currency,
                                                      searches=dict(ordered[start:start+4]))
        except (pob_trader.TraderUnavailable, OSError) as exc:
            if not items:
                raise
            report["partial"] = True
            report["partialState"] = str(exc) if isinstance(exc, pob_trader.TraderUnavailable) else "failed"
            break
        # A query in the next batch can match the same physical listing.
        items.extend(dict(item, key=item["listing"]) for item in chunk if item["listing"] not in exact)
        exact.update({key: value for key, value in queries.items() if key not in exact})
        report["searched"].extend(params["searched"])
        report.update(observed=params["observed"], listings=len(exact))
        if params["partial"]:
            report["partial"] = True
            break
    # Two equal weapon types often yield the same list of IDs. Deduplicate
    # purchases across searches, but allow a valid offer in either hand. A
    # shield/weapon mismatch is rejected by PoB during the slot preview.
    if all(s in by_slot for s in hands) and (dual or by_slot[hands[1]].get("empty")):
        items.extend(dict(r, slot=hands[1-hands.index(r["slot"])]) for r in tuple(items) if r["slot"] in hands)
    return items, exact


def verify(trader, league, items, exact, *, report=None):
    """Never sell a partial kit. Missing, ambiguous or stale IDs cannot win."""
    verified, issues = {}, {}
    for start in range(0, len(items), 4):
        batch = {"upgrades": [dict(item) for item in items[start:start+4]]}
        trade_listings.verify(trader, league, batch, exact, strict=True)
        for key, n in batch.get("verificationIssues", {}).items():
            issues[key] = issues.get(key, 0) + n
        for row in batch["upgrades"]:
            if row.get("verified"):
                verified[row["listing"]] = dict(verified=row["verified"], url=row["url"])
    if report is not None and issues:
        counts = report.setdefault("verificationIssues", {})
        for key, n in issues.items():
            counts[key] = counts.get(key, 0) + n
    return verified


def quantum(budget, currency):
    return min(Decimal(".01") if currency == "divine" else Decimal(1),
               Decimal(1).scaleb(budget.normalize().as_tuple().exponent))


def limits(budget, currency, count):
    """Explicit search ceilings only. No prices are inferred for a rare."""
    step = quantum(budget, currency)
    whole, extra = divmod(int(budget/step), count)
    return [float((whole+int(i < extra))*step) for i in range(count)]


def links(db, sid, items, priority, rows, level, budget, currency, league, *, initial, final):
    ids = _filters(db, sid)
    by_slot = {r["slot"]: r for r in rows}
    bases = _bases(db, sid, level) if any(i["slot"] in SUPPLIES + COINS for i in items) else {}
    ceilings = limits(budget, currency, len(items))
    for item, cap in zip(items, ceilings, strict=True):
        slot = item["slot"]
        row = by_slot.get(slot)
        # The verified set has the OTHER upgrades equipped. Fall back to the
        # original removal pass if generating final PoB weights timed out.
        without = (row or {}).get("without") or initial.get(slot, {}).get("without") or priority.base
        step = (row or {}).get("stepWithout") or initial.get(slot, {}).get("without") or priority.base
        available = {k: min(without.get(k, step.get(k, 0)), step.get(k, without.get(k, 0))) for k in ATTRIBUTES}
        item["limit"] = cap
        limits_for_slot = requirements(level, available, slot=slot,
                                       category=item.get("category") or (row or {}).get("category"))
        item["requirements"] = limits_for_slot["filters"]
        item["url"] = search_url(db, sid, item, league, level, cap, currency, without=available)
        if slot in SUPPLIES + COINS and item["base"] in bases:
            query = _auxiliary_query(db, sid, bases[item["base"]], level, cap, currency)
            if query:
                item["sumUrl"] = _trade_url(league, query)
            continue
        if row:
            query = weighted(dict(row, without=without), priority, ids, level, cap, currency, offset=int(slot == "Ring 2"))
            if query:
                query["filters"]["req_filters"] = limits_for_slot
                protect_stats(query, final, without)
                item["sumUrl"] = _trade_url(league, query)
