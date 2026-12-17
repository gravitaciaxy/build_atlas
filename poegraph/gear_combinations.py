"""Choose affordable sets for full PoB simulations.

Only the preview stage adds deltas. A preview is never a recommendation.
The exact ranking reads all stats from one full rebuild of the entire set.
"""
from collections import defaultdict
from decimal import Decimal
from itertools import chain
import math
from operator import add
from typing import NamedTuple

from .calculator import BUY_SLOTS
from .combat import mana_shortfall
from .gear_slots import CHARMS
from .upgrade_targets import ATTRIBUTES, ELEMENTS


RESISTS = tuple(e+"Resist" for e in (*ELEMENTS, "Chaos"))
RINGS = ("Ring 1", "Ring 2", "Ring 3")
GOALS = ("auto", "resists", "damage", "defence", "attributes", "utility")
MAX_TRIALS = 28
_WIDTH = 420
_EXHAUSTIVE = 45000
_ZERO = Decimal(0)
# Resolve competing ring assignments and most attribute complements before
# narrowing a large space. Full trials always equip the main hand first.
_ORDER = tuple(dict.fromkeys((*RINGS, "Amulet", "Belt", "Weapon 1", *BUY_SLOTS)))
_ATTRS = tuple(ATTRIBUTES)
_ELEMENTAL = RESISTS[:3]
_MAX_HITS = tuple(k+"MaximumHitTaken" for k in ("Physical", *ELEMENTS, "Chaos"))
# These are character outputs, not the affixes of any particular piece. A
# second purchase may restore losses from the first. Compare the whole set.
_PROTECTED = (
    "TotalDPS", "CombinedDPS", "FullDPS", "TotalDot", "AverageDamage", "AverageHit",
    "HitChance", "Speed", "CritChance", "CritMultiplier", "TotalEHP", *_MAX_HITS,
    "Life", "LifeUnreserved", "EnergyShield", "Armour", "Evasion", "EvadeChance", "BlockChance",
    "EffectiveMovementSpeedMod", *_ATTRS, "Spirit", "SpiritUnreserved", "Mana", "ManaUnreserved",
    "ManaRegen", "LifeRegen", "ManaLeechGainRate", "LifeLeechGainRate", "ManaOnHitRate", "LifeOnHitRate",
)


def gaps(stats):
    """Missing* uses the current PoB cap, including bonuses to the maximum."""
    return tuple(max(0, stats["Missing"+key]) for key in _ELEMENTAL)


def _gain(stats, base, key):
    old = base.get(key, 0)
    return 100 * (stats.get(key, old) / old - 1) if old > 0 else 0


def _uncapped(stats, key):
    return stats.get(key, 0) + stats.get(key+"OverCap", 0)


def protected_values(stats):
    """Higher is better for each independent quantity in the comparison."""
    values = {k: stats[k] for k in _PROTECTED if k in stats}
    for k in RESISTS:
        if k not in stats:
            continue
        values[k] = stats[k]
        if k+"OverCap" in stats:
            values[k+"Total"] = _uncapped(stats, k)
        if "Missing"+k in stats:
            values[k+"Cap"] = stats[k]+stats["Missing"+k]
    # A faster attack is welcome only when the extra cost is covered.
    # PoB includes on-hit mana in its leech gain rate where available.
    if "ManaCostPerSecond" in stats:
        gain = stats.get("ManaLeechGainRate", stats.get("ManaOnHitRate", 0))
        values["ManaBalance"] = stats.get("ManaRegen", 0)+gain-stats["ManaCostPerSecond"]
    if "ManaUnreserved" in stats:
        values["ManaAfterUse"] = stats["ManaUnreserved"]-stats.get("ManaCost", 0)
    return values


def losses(before, after):
    """Missing measurements cannot certify a purchase. Ignore only float noise."""
    new = protected_values(after)
    return [k for k, floor in protected_values(before).items()
            if k not in new or not math.isfinite(new[k]) or not math.isfinite(floor)
            or (new[k] < floor and not math.isclose(new[k], floor, rel_tol=1e-10, abs_tol=1e-8))]


class Priority:
    def __init__(self, base, goal, rank=None, budget=None, *, equipment=None):
        self.base = base
        self.goal = goal
        self.budget = budget
        self.equipment = equipment
        self.filters_only = False
        self.pool = "EnergyShield" if base.get("EnergyShield", 0) > base.get("Life", 0) else "Life"
        self.gaps = gaps(base)
        self.over = tuple(base.get(key+"OverCap", 0) for key in RESISTS)
        self.net = tuple(g-o for g, o in zip(self.gaps, self.over[:3], strict=True))
        self.margin = tuple(base.get(k, 0)-base.get("Req"+k, 0) for k in _ATTRS)
        self.repair = min(self.margin) < 0
        self.needs = {k: max(base.get("Req"+k, 0), (rank or {}).get(k.lower(), 0)) for k in _ATTRS}
        self.attr = tuple(max(0, self.needs[k]-base.get(k, 0)) for k in _ATTRS)
        self.mana = mana_shortfall(base)
        self.resists = goal == "resists" or (goal == "auto" and any(self.gaps))
        # For previews, only add uncapped resistance deltas (v[0:4]).
        # A capped 75% can hide a surplus another purchase will need.
        self.floors = {k: v for k, v in protected_values(base).items()
                       if k not in RESISTS and not k.endswith("ResistTotal")}
        self.zero = self.vector(base)

    def vector(self, stats):
        before = self.base
        actual = protected_values(stats)
        return (
            *(_uncapped(stats, k)-_uncapped(before, k) for k in RESISTS),
            *(stats.get(k, 0)-before.get(k, 0) for k in _ATTRS),
            *(stats.get(k, 0)-stats.get("Req"+k, 0)-m for k, m in zip(_ATTRS, self.margin, strict=True)),
            _gain(stats, before, "TotalDPS"), _gain(stats, before, "TotalEHP"),
            _gain(stats, before, self.pool),
            100*(stats.get("EffectiveMovementSpeedMod", 0)-before.get("EffectiveMovementSpeedMod", 0)),
            stats.get("HitChance", 100)-before.get("HitChance", 100),
            stats.get("SpiritUnreserved", 0)-before.get("SpiritUnreserved", 0),
            stats.get("supplyPoints", 0),
            (self.mana-mana_shortfall(stats))/max(1, before.get("ManaCostPerSecond", 0),
                                                  stats.get("ManaCostPerSecond", 0)),
            sum(_gain(stats, before, k) for k in _MAX_HITS)/len(_MAX_HITS),
            # Keep deltas signed until *after* joining the slots. Small
            # absolute stats such as attack speed must also influence pruning.
            *(100*(actual.get(k, v)-v)/max(1, abs(v)) for k, v in self.floors.items()),
        )

    def estimate(self, vector, cost, count):
        # Preserve spare resistances when combining removals. Two pieces can
        # each consume the same overcap on their own, but only one has it.
        left = tuple(max(0, self.net[i]-vector[i]) for i in range(3))
        debt = sum(max(0, -vector[i]) for i in range(4))
        debt += sum(max(0, -self.margin[i]-vector[i+7]) for i in range(3))
        debt += sum(-x for x in vector[19:] if x < -1e-8)
        key = self._key(vector, left, cost, count)
        return (-debt, *key)

    def _key(self, v, left, cost, count):
        attr = sum(min(v[i+4], self.attr[i]) if self.attr[i] else 0 for i in range(3))
        dps, ehp, pool, speed = v[10:14]
        chaos = max(0, min(v[3], self.base.get("MissingChaosResist", 0)))
        value = dps + 1.1*ehp + .3*pool + .55*speed + .45*chaos + 1.2*attr + 12*v[17]
        coverage = -sum(left)-.35*max(left)
        if self.goal == "resists":
            # Caps first. At equal coverage, leave currency for other upgrades.
            return (coverage, -cost, -count, value)
        if self.goal == "attributes":
            return (attr, -cost, -count, value)
        if self.goal == "utility":
            return (v[16] + speed, -cost, -count, value)
        if self.goal in ("damage", "defence"):
            return (dps if self.goal == "damage" else ehp, -cost, -count, value)
        # A few points of resistance must not outrank every possible
        # weapon or defence upgrade. Reward broad gains and diminishing
        # returns, then prefer fewer purchases at a lower price.
        attack = 100*math.log1p(max(-.95, dps/100))
        defence = 100*math.log1p(max(-.95, ehp/100))
        benefit = attack + defence + .3*min(attack, defence)
        benefit += .3*pool + .55*speed + .45*chaos + 1.2*attr + v[16] + 12*v[17]
        benefit += 15*math.log1p(max(-.95, v[18]/100)) + .5*v[14]
        covered = sum(self.gaps)-sum(left)
        benefit += covered + .35*(max(self.gaps)-max(left))
        if any(self.gaps) and not any(left):
            benefit += 12
        expense = float(cost / self.budget) if self.budget else 0
        # With unpriced targets every extra slot tightens *all* the search
        # ceilings. Favour a shorter shopping list in this mode. This is a
        # selection preference only, never a guess at a listing price.
        burden = 5 * max(0, count-1)**2 if self.filters_only else 0
        return (benefit-3*count-1.5*expense-burden, -cost, -count, value)

    def exact(self, stats, cost, count):
        """For an already safe plan, use actual PoB outputs, not the estimate."""
        return self._key(self.vector(stats), gaps(stats), cost, count)

    def worth_buying(self, stats, cost, count):
        if losses(self.base, stats):
            return False
        if self.repair:
            return True  # Safety validation has already enforced all requirements.
        if self.exact(stats, cost, count) <= self.exact(self.base, _ZERO, 0):
            return False
        if self.goal == "resists":
            return sum(gaps(stats)) < sum(self.gaps)
        if self.resists and sum(gaps(stats)) < sum(self.gaps):
            return True
        if self.goal in ("attributes", "utility"):
            return self.exact(stats, cost, count)[0] > 0
        if self.goal in ("damage", "defence"):
            return self.exact(stats, cost, count)[0] >= 5
        v = self.vector(stats)
        return (max(*v[10:14], v[18]) >= 5 or v[16] > 0 or v[17] >= .2 or sum(min(v[i+4], self.attr[i]) for i in range(3)) >= 5
                or min(v[3], self.base.get("MissingChaosResist", 0)) >= 10)


class Choice(NamedTuple):
    ids: tuple
    cost: Decimal
    keys: frozenset
    vector: tuple
    rank: tuple


def _diverse(rows, amount, available_slots):
    """Reserve places for complementary subsets, including cheaper prefixes."""
    if len(rows) <= amount:
        return rows
    best, lengths, unique, single, buckets = {}, {}, {}, {}, {}
    for row in rows:
        n = len(row.ids)
        lengths.setdefault(n, row)
        if n == 1:
            single.setdefault(available_slots[row.ids[0]], row)
        # Retain different coverage patterns. Positive deltas beyond a cap
        # can become useful again after losing the other slot.
        profile = (n, tuple((v > 0)-(v < 0) for v in row.vector[:7]))
        unique.setdefault(profile, row)
        buckets.setdefault((n, row.cost), row)
    lead = max(1, min(amount//2, amount-len(single)-4))
    for row in chain(rows[:lead], single.values(), lengths.values(),
                     list(buckets.values())[:amount//8], unique.values(), rows):
        best[row.ids] = row
        if len(best) >= amount:
            break
    return list(best.values())


def _fits_charm(before, chosen, item, items):
    """Keep duplicates and impossible positions out of the shortlist.

    The belt is always considered first. Its preview is only a hint. The
    exact per-character cap is checked again after equipping everything.
    """
    limit = before.get("charmLimit", 0)
    old = before["gear"]
    charms = {slot: old[slot]["base"] for slot in CHARMS if slot in old}
    for index in chosen:
        prior = items[index-1]
        if prior["slot"] == "Belt":
            limit += prior["gear"].get("charmSlots", 0) - old.get("Belt", {}).get("charmSlots", 0)
        if prior["slot"] in CHARMS:
            charms[prior["slot"]] = prior["base"]
    slot = item["slot"]
    charms[slot] = item["base"]
    return (len(charms) <= limit and set(charms) == set(CHARMS[:len(charms)])
            and len(set(charms.values())) == len(charms))


def shortlist(items, budget, priority, max_changes, *, limit=MAX_TRIALS, excluded=()):
    """Generate legal assignments, then choose a bounded set for PoB.

    Prices stay decimal throughout. Keys identify actual copies of an item,
    never just a base name. A single listing can never fill both rings.
    """
    groups = defaultdict(list)
    slots = {}
    for index, item in enumerate(items, 1):
        # Remove every placement of a sold listing. Keep the original
        # indices so previous full trials and item references stay valid.
        if item["key"] in excluded:
            continue
        slots[index] = item["slot"]
        groups[item["slot"]].append((index, item["price"], item["key"], priority.vector(item["preview"])))
    space = math.prod(len(group)+1 for group in groups.values())-1
    empty = Choice((), _ZERO, frozenset(), priority.zero, ())
    states, pruned, examined = [empty], False, 0
    for slot in dict.fromkeys((*_ORDER, *groups)):
        options = groups.get(slot)
        if not options:
            continue
        proposals = []
        for candidate in states:
            if len(candidate.ids) >= max_changes:
                continue
            for index, cost, key, delta in options:
                total = candidate.cost + cost
                if total > budget or key in candidate.keys:
                    continue
                if (slot in CHARMS and priority.equipment and
                        not _fits_charm(priority.equipment, candidate.ids, items[index-1], items)):
                    continue
                ids = candidate.ids+(index,)
                vector = tuple(map(add, candidate.vector, delta))
                proposals.append(Choice(ids, total, candidate.keys | {key}, vector,
                                        priority.estimate(vector, total, len(ids))))
        examined += len(proposals)
        states.extend(proposals)
        if space > _EXHAUSTIVE and len(states) > _WIDTH+1:
            ordered = sorted(states[1:], key=lambda x: x.rank, reverse=True)
            states = [empty, *_diverse(ordered, _WIDTH, slots)]
            pruned = True
    ordered = sorted(states[1:], key=lambda x: x.rank, reverse=True)
    finalists = _diverse(ordered, limit, slots)
    plans = []
    order = {k: i for i, k in enumerate(dict.fromkeys((*BUY_SLOTS, *groups)))}
    for row in finalists:
        ids = sorted(row.ids, key=lambda i: order[slots[i]])
        plans.append(dict(ids=ids, cost=row.cost))
    return plans, dict(space=space, examined=examined, narrowed=pruned or len(finalists) < len(ordered))
