"""Shortlist local PoB templates for individual simulations against a character."""
from collections import defaultdict
from decimal import Decimal
import json
import re

from .build import CURRENT
from .calculator import SLOTS, _validate_item
from .items import _PREFIX
from .market import _currency_rates, _quote
from .store import latest


# These are hints for allocating a limited number of simulations. Only the
# subsequent PoB calculation can establish an improvement or equipability.
_LIFE = r"(?:to|increased|more) (?:maximum life|strength|all attributes)\b"
_SHIELD = r"maximum energy shield|increased .*energy shield"
_HIT = rf"{_LIFE}|{_SHIELD}|armour|physical damage reduction"
_DAMAGE = r"adds .* damage|increased .*damage|as extra .*damage|critical|level of .*skills"
_HINTS = {
    "Life": _LIFE,
    "EnergyShield": _SHIELD,
    "TotalEHP": rf"{_HIT}|resistance|evasion|block chance",
    "PhysicalMaximumHitTaken": _HIT,
    "EffectiveMovementSpeedMod": r"movement speed",
    "TotalDot": r"damage over time|bleed|ignite|poison|ailment",
    "AverageDamage": _DAMAGE,
    "TotalDPS": rf"{_DAMAGE}|(?:attack|skill|cast) speed|accuracy",
    "FullDPS": rf"{_DAMAGE}|(?:attack|skill|cast) speed|accuracy|minion",
}


def _templates(db):
    # Start with a few hundred uniques, not every edge of the release.
    # HAS_BASE excludes PoB's ambiguous and conditional base assignments.
    sid = latest(db, CURRENT.game)["sid"]
    return db.execute("""
        SELECT u.id, u.name, u.props, b.name, b.props,
               (SELECT json_group_array(json_extract(line.props,'$.line'))
                  FROM edges line JOIN nodes m ON m.sid=line.sid AND m.id=line.dst
                 WHERE line.sid=u.sid AND line.src=u.id AND line.rel='HAS_STAT_LINE'
                   AND json_extract(m.props,'$.cache') IN ('partial','unparsed'))
          FROM nodes u INDEXED BY by_kind
          CROSS JOIN edges e ON e.sid=u.sid AND e.src=u.id AND e.rel='HAS_BASE'
          CROSS JOIN nodes b ON b.sid=u.sid AND b.id=e.dst
         WHERE u.sid=? AND u.kind='unique'
    """, (sid,))


def _current_mods(props):
    """Mirror the pinned PoB default (last variant) for presentation only."""
    variant = str(len(props["variants"]))
    for i, raw in enumerate(props["lines"][1:], 2):
        tagged = re.search(r"\{variant:([\d,]+)\}", raw)
        if tagged and variant not in tagged[1].split(","):
            continue
        line = _PREFIX.sub("", raw).strip()
        if line and not line.startswith(("Variant:", "Source:", "League:", "Implicits:", "Sockets:",
                                         "Requires Level ", "Quality:", "Class:", "Unreleased:")):
            yield i, line


def _hints(mods, base, objective, incomplete):
    """Prefer usable, straightforward mods from the current variant."""
    hints = re.compile(_HINTS[objective])
    hits = complex_lines = 0
    for i, text in mods:
        line = text.lower()
        # A ranged template can be absent or fail in the static cache while
        # its rolled line works. Treat cache records only as a sorting hint.
        if i in incomplete and "(" not in line:
            complex_lines += 1
        if (not line.startswith(("-", "enemies ", "lose ")) and " reduced " not in line
                and (objective == "FullDPS" or not line.startswith("minions "))
                and not (objective in ("AverageDamage", "TotalDPS", "FullDPS") and "thorns" in line)
                and hints.search(line)):
            hits += 1
    if ("EnergyShield" in base.get("armour", {})
            and objective in ("EnergyShield", "TotalEHP", "PhysicalMaximumHitTaken")):
        hits += 1
    return hits, complex_lines


def candidates(db, *, snapshot, budget, currency, level, objective, slots, limit=20,
               weapon_types=None, stats=None, include_indirect=False):
    """Return one-slot proposals at snapshot prices, never individual listings."""
    if not snapshot or limit <= 0:
        return []
    exchange = _currency_rates(snapshot["groups"]["Currency"])
    rate = 1 if currency == "divine" else exchange["rates"].get(currency)
    if exchange["unit"] != "divine" or not rate:
        return []
    rate, budget = Decimal(str(rate)), Decimal(str(budget))
    targets = defaultdict(list)
    for slot in SLOTS:
        if slot in slots:
            kind = (weapon_types or {}).get(slot) if slot.startswith("Weapon ") else slot
            if kind:
                targets["Ring" if slot.startswith("Ring ") else kind].append(slot)

    pools = defaultdict(list)
    for node, name, raw, base_name, base_raw, incomplete in _templates(db):
        base = json.loads(base_raw)
        if base["type"] not in targets:
            continue
        props = json.loads(raw)
        req = base["req"]
        if max(props.get("level", 0), req.get("level", 0)) > level:
            continue
        # Only fixed templates and the default current version. Never price
        # a legacy, corrupted or multi-choice item as a plain unique.
        if (props["baseNames"] != [base_name] or props["lines"][0] != base_name
                or (props["variants"] and props["variants"][-1] != "Current")
                or any(line.startswith(("Has Alt Variant:", "Selected Variant:", "Version:", "Corrupted",
                                        "Unreleased: true", "Source: No longer obtainable"))
                       for line in props["lines"])):
            continue
        quote = _quote(snapshot, name, base_name, False)
        if not quote:
            continue
        cost = Decimal(str(quote["value"])) * rate
        if cost > budget or round(cost, 10) <= 0:
            continue
        mods = list(_current_mods(props))
        hits, complex_lines = _hints(mods, base, objective, json.loads(incomplete))
        if not hits and not include_indirect:
            continue
        shortage = any(req.get(k.lower(), 0) > stats[k]
                       for k in ("Str", "Dex", "Int") if stats and k in stats)
        priority = (not hits, shortage, complex_lines, -hits, cost, -quote["listings"], node)
        # Preserve PoB's own range and variant syntax. The isolated worker
        # sets its default affix quality to 0.5 and ignores local settings.
        text = "\n".join(["Rarity: UNIQUE", name, *props["lines"]])
        for slot in targets[base["type"]]:
            item = dict(slot=slot, item=_validate_item(text, slot), name=name, base=base_name, mods=[m for _, m in mods],
                        cost=float(round(cost, 10)), quote=quote, node=node)
            pools[slot].append((priority, item))

    # Give each eligible slot a turn before testing a second item there.
    ordered = [(priority[0], index, priority, slot, item) for slot, pool in pools.items()
               for index, (priority, item) in enumerate(sorted(pool, key=lambda pair: pair[0]))]
    return [row[-1] for row in sorted(ordered)[:limit]]
