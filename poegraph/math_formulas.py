"""Recompute final PoB 2 v0.26.0 aggregations from the collected operands.

The inputs are modifier sums, item defences, active-skill settings and the
hit-pool model. No formula takes its own reported value as an operand.
"""

from math import ceil, floor, sqrt, trunc


def rounded(value, digits=0):
    """Common.lua round uses floor(x + .5), including for negative ties."""
    scale = 10 ** digits
    return floor(value * scale + 0.5) / scale


def factor(row):
    return (1 + row["inc"] / 100) * row["more"]


def value(row):
    return row["base"] * factor(row)


def requirement(key, row, calculated):
    if row.get("ignore"):
        return 0
    best = 0
    for item in row["sources"]:
        base = item.get(key, 0)
        if base <= 0:
            continue
        kind = item["kind"]
        required = floor(base * (1 if kind == "Support Gems" else factor(row[kind])))
        threshold = best
        if row.get("highest") and kind == "Gem":
            threshold = max(calculated[attr] for attr in ("Str", "Dex", "Int"))
        if row.get("strength") and item.get("melee") and key != "Str":
            threshold = max(threshold, calculated["Str"])
        if required > threshold:
            best = required
    return best


def unreserved(maximum, row):
    # PoB allows negative free spirit when too much has been reserved.
    return maximum - (row["flat"] + ceil(maximum * row["percent"] / 100))


def regen(maximum, row):
    if row.get("disabled"):
        return 0
    inc = 0 if row.get("redirected") else row["inc"]
    base = row["flat"] + maximum * row["percent"] / 100
    return rounded(base * (1 + inc / 100) * row["more"], 1)


def resistance(row, m):
    total = row["override"] if "override" in row else row["mods"]["base"] * max(factor(row["mods"]), 0)
    block = m["block"]
    bonus = block["extraMax"] if block.get("toResist") and "override" not in block else 0
    cap = trunc(row.get("maxOverride", min(m["resistCap"], row["max"] + bonus)))
    return max(trunc(m["resistFloor"]), min(trunc(total), cap)), max(0, trunc(total) - cap)


def block_chance(row):
    if row.get("linked"):
        return None
    if row.get("disabled"):
        return 0
    if row.get("toResist"):
        cap = row.get("override", row["baseMax"])
    else:
        cap = min(row.get("override", row["baseMax"] + row["extraMax"]), row["cap"])
    if row.get("maximum"):
        return cap
    base = row.get("replace", row["shield"]) + row["mods"]["base"]
    return min(rounded(base * factor(row["mods"])), cap)


def defence(name, row):
    if row.get("disabled"):
        return 0
    if name == "EnergyShield" and "override" in row:
        return row["override"]
    modifiers = row["global"]
    global_base = row.get("override", modifiers["base"])
    slots = sum(s["base"] * (1 + s["inc"] / 100) * s["more"] for s in row["slots"])
    return max(0, rounded(slots + global_base * (1 + modifiers["inc"] / 100) * modifiers["more"] + row["total"]))


def evade(evasion, row):
    if row.get("disabled"):
        return 0
    if row.get("always"):
        return 100
    accuracy = rounded(value(row["enemy"]))
    if row.get("penalty"):
        distance = min(120, max(20, row["distance"]))
        accuracy = floor(accuracy * (1 - (distance - 20) / 100 * .9))
    if not row.get("split"):
        evasion = max(0, rounded(evasion * factor(row["melee"])))
    hit = 5 if accuracy < 0 else min(100, max(5, rounded((1 - .95 * evasion / (evasion + 4 * accuracy)) * 100)))
    chance = 100 - (hit - row["base"]) * factor(row["chance"])
    if not row.get("split"):
        chance = max(0, chance * factor(row["meleeChance"]))
    chance = min(chance, row["cap"])
    return chance * chance / 100 if row.get("unlucky") else chance


def action_speed(row):
    chains = max(-row["chainsCap"], row["chains"])
    speed = max(row["minAction"] / 100, 1 + (row["action"] + chains) / 100)
    if "maxReduction" in row:
        speed = min(speed, (100 - row["maxReduction"]) / 100)
    return speed


def movement(row):
    if row.get("linked"):
        return None
    base = row.get("override", rounded((1 + row["mods"]["base"]) * factor(row["mods"]), 3))
    if row.get("minimum"):
        base = max(base, 1)
    return rounded(base * action_speed(row), 3)


def maximum_hit(row):
    """CalcDefence inverse hit, no redistribution to other damage types."""
    pool, armour, flat = row["pool"], row["armour"], row["flat"]
    taken = row["taken"] * (1 - row["mitigation"])
    if not armour:
        reduction = row["resist"] * (1 - row["reduction"] / 100)
        limit = max(pool / reduction - flat, 0) / taken
    else:
        # Solve the quadratic for raw damage, then impose the minimum and
        # maximum damage-reduction bounds, before the enemy multiplier.
        ratio = row["ratio"]
        remaining = 1 - row["base"] / 100 + row["overwhelm"] / 100
        threshold = (pool / taken - flat) / row["resist"]
        a = ratio * remaining
        b = armour * remaining - armour - threshold * ratio
        c = -threshold * armour
        raw = (sqrt(max(b * b - 4 * a * c, 0)) - b) / (2 * a) if a else float("inf")
        low = pool / row["resist"] / taken * (1 - flat * taken / pool)
        high = low / (1 - (row["maximum"] - row["overwhelm"]) / 100)
        limit = floor(max(min(raw, high), low))
    return rounded(limit / row["enemy"])


def ehp(row):
    """Final EHP aggregation after PoB's iterative pool depletion simulation."""
    def avoid(category):
        chance = 1 - row["avoid"] / 100
        if category != "Untyped":
            chance *= 1 - row[category] / 100
            chance *= 1 - row["spell" if category.startswith("Spell") else "attack"] / 100
            if category.endswith("Projectile"):
                chance *= 1 - row["projectiles"] / 100
        return 1 - chance

    category = row["category"]
    if category == "Average":
        chance = sum(avoid(c) for c in ("Melee", "Projectile", "Spell", "SpellProjectile")) / 4
    else:
        chance = avoid(category)
    if row["worst"] > 1:
        chance **= 4 if row["worst"] == 4 else 2
    return row["hits"] / (1 - chance) * row["incoming"]


def mana_cost(row):
    if row.get("special"):
        return None
    base = rounded(row["base"] / row["divisor"], 2) + row["extra"]
    cost = floor(base * (floor(row["support"] * 10000) / 10000) + row["flat"])
    for scale in (1 + row["mods"]["inc"] / 100, row["manaMore"], row["costMore"]):
        cost = max(0, ceil(cost * scale) if scale < 1 else floor(cost * scale))
    cost = max(0, rounded(max(0, cost / factor(row["efficiency"]))) + row["mods"]["base"])
    if row["hybrid"] > 0:
        cost = max(0, floor((1 - min(100, row["hybrid"]) / 100) * cost))
    return cost


def direct_dot(rows, cap):
    damage = 0
    for row in rows:
        damage += row["base"] * factor(row["mods"]) * (1 + row["multiplier"] / 100) * row["effective"]
        damage = min(damage, cap)
    return damage


def combined_damage(row, calculated, stats):
    total = calculated["AverageDamage" if row.get("average") else "TotalDPS"] + row["impale"]
    if not row.get("average"):
        dot = calculated.get("TotalDot", stats.get("TotalDot", 0))
        total += min(row["cap"], dot + sum(row["components"]))
    return total * max(1, row["cull"]) * row["reservation"]


def accuracy_roll(o, hand):
    if not o.get("attack") or o.get("fake") or hand.get("unavoidable"):
        return 100
    source = o["hands"][0] if hand.get("useMain") else hand
    mods = source["accuracy"]
    accuracy = max(0, floor(mods["base"] * (1 + mods["inc"] / 100) * mods["more"]))
    if not source.get("ignoreDistance"):
        distance = max(o["start"], min(o["distance"], o["stop"]))
        penalty = floor(o["penalty"] * factor(source["penalty"]))
        accuracy = floor(accuracy * (1 - (distance - o["start"]) / (o["stop"] - o["start"]) * penalty / 100))
    evasion = max(0, rounded(value(o["enemyEvasion"])))
    chance = 5 if accuracy < 0 else max(5, min(100, rounded(accuracy * 1.25 / (accuracy + evasion * .3) * 100)))
    return chance * factor(hand["hitMod"])


def hit(o, hand):
    if o.get("explosion"):
        return None
    block = max(0, min(hand["enemyBlock"], 100) - hand["reduceBlock"])
    if o.get("fake") or (o.get("noBlock") and o.get("attack")):
        block = 0
    return accuracy_roll(o, hand) * (1 - block / 100)


def crit(o, hand):
    if hand.get("never"):
        return 0
    if hand.get("special"):
        return None
    if hand.get("critOverride") == 100:
        return 100
    base = hand.get("critOverride", hand["baseCrit"])
    if hand.get("mainBase"):
        base = o["mainCrit"]
    base = hand.get("baseOverride", base)
    if "critOverride" in hand:
        chance = base
    else:
        modifiers = hand["critical"]
        base += modifiers["base"]
        inc = modifiers["inc"] + (o["enemyCrit"]["inc"] if o.get("effective") else 0)
        chance = base * (1 + inc / 100) * modifiers["more"]
        if o.get("effective"):
            chance += o["enemyCrit"]["base"]
    chance = min(rounded(chance, 2), hand["cap"])
    if base > 0:
        chance = max(0, chance)
    if o.get("effective"):
        chance = chance * accuracy_roll(o, hand) / 100
        if hand.get("lucky"):
            chance = (1 - (1 - chance / 100) ** 2) * 100
    return chance


def crit_multiplier(o, hand):
    if hand.get("never"):
        return 0
    if hand.get("special"):
        return None
    if hand.get("noBonus"):
        return 1
    bonus = hand["multiplier"]
    extra = bonus["base"] / 100 * (1 + bonus["inc"] / 100) * bonus["more"]
    if "bonusOverride" in hand:
        extra = hand["bonusOverride"] / 100
    if o.get("effective"):
        extra = rounded((extra + o["enemyBonus"]["base"] / 100) * (1 + o["enemyBonus"]["inc"] / 100), 2)
    return 1 + max(0, extra)


def aggregate(o, formula):
    hands = [formula(o, hand) for hand in o["hands"]]
    if not hands or None in hands:
        return None
    if len(hands) == 2 and o.get("combined") and formula is crit:
        return sum(hands) - hands[0] * hands[1] / 100
    return sum(hands) / len(hands)


def firing_rate(o, hand, action):
    if o.get("cast") == 0 and "override" not in o:
        return 0
    speed = hand["speed"]
    if o.get("attack"):
        if o.get("attackOverride"):
            duration = o["cast"] / (1 + hand["weaponInc"] / 100)
        else:
            multiplier = 1 + o["attackInc"] / 100
            rate = hand["rate"] * multiplier if "rate" in hand else 1
            duration = 1 / rate + o["extraBase"] / multiplier + speed["base"]
            if factor(o["time"]) > 0:
                duration *= factor(o["time"])
    else:
        duration = o.get("override", o.get("cast", 1)) + speed["base"]
    rate = 1 / (duration / rounded(factor(speed), 2) + hand["addedTime"])
    if o.get("selfCast"):
        rate *= action
    if o.get("cooldown") and not o.get("ignoreCooldown"):
        rate = min(rate, o["repeats"] / o["cooldown"])
    if not o.get("channel"):
        rate = min(rate, o["ticks"] * o["repeats"])
    return rate


def skill_speed(o, action, *, cost=False):
    if o.get("specialSpeed") or not o["hands"]:
        return None
    rates = [firing_rate(o, hand, action) for hand in o["hands"]]
    if o.get("reload", 0) > 0:
        if len(rates) != 1 or o["keep"] >= 100:
            return None
        bolts = o["bolts"] / (1 - max(o["keep"], 0) / 100)
        cycle = bolts / rates[0] + o["reload"] * (1 - min(o["instant"], 100) / 100)
        return (1 if cost else bolts) / cycle
    if len(rates) == 1 or o.get("offhand"):
        rate = rates[-1]
    else:
        rate = 0 if 0 in rates else 2 / (1 / rates[0] + 1 / rates[1])
    if cost:
        if not rate and o.get("cooldown"):
            rate = 1 / o["cooldown"]
        return rate / o["repeats"]
    return rate


def extend(stats, inputs, calculated):
    """Unsupported or missing operands skip just the affected comparisons."""
    m = inputs["extended"]

    def check(name, compute):
        try:
            result = compute()
            # Unsupported mechanics remain PoB-only. A missing operand for a
            # supported formula is instead reported as a skipped comparison.
            if result is not None:
                calculated[name] = result
        except (ArithmeticError, KeyError, TypeError, ValueError, IndexError):
            calculated[name] = None

    for key in ("Str", "Dex", "Int"):
        check(key, lambda: max(0, rounded(value(m["attributes"][key]))))
    for key in ("Str", "Dex", "Int"):
        if "Req" + key in stats:
            check("Req" + key, lambda: requirement(key, m["requirements"], calculated))
    for key in ("Life", "Mana", "Spirit"):
        check(key + "Unreserved", lambda: unreserved(calculated[key], m["reserved"][key]))
        if key != "Spirit":
            check(key + "Regen", lambda: regen(calculated[key], m["regen"][key]))
    if not m.get("conversions"):
        for key in ("Armour", "Evasion", "EnergyShield"):
            check(key, lambda: defence(key, m["armour"][key]))
        check("EvadeChance", lambda: evade(calculated["Evasion"], m["evade"]))
    check("BlockChance", lambda: block_chance(m["block"]))
    check("EffectiveMovementSpeedMod", lambda: movement(m["movement"]))
    for element in ("Physical", "Lightning", "Cold", "Fire", "Chaos"):
        if element != "Physical":
            key = element + "Resist"
            check(key, lambda: resistance(m["resists"][key], m)[0])
            check(key + "OverCap", lambda: resistance(m["resists"][key], m)[1])
        if element in m.get("hitLimit", {}):
            check(element + "MaximumHitTaken", lambda: maximum_hit(m["hitLimit"][element]))
    if "TotalEHP" in stats and m.get("ehp", {}).get("category") != "DamageOverTime":
        check("TotalEHP", lambda: ehp(m["ehp"]))
    for key, formula in (("HitChance", hit), ("CritChance", crit), ("CritMultiplier", crit_multiplier)):
        check(key, lambda: aggregate(m["offense"], formula))
    check("Speed", lambda: skill_speed(m["offense"], action_speed(m["movement"])))
    if "ManaCost" in stats:
        check("ManaCost", lambda: mana_cost(m["manaCost"]))
    if "ManaCostPerSecond" in stats and "ManaCost" in calculated and "Speed" in calculated:
        check("ManaCostPerSecond", lambda: None if m["offense"].get("specialCost") else
              calculated["ManaCost"] * skill_speed(m["offense"], action_speed(m["movement"]), cost=True))
    if m.get("dots"):
        check("TotalDot", lambda: direct_dot(m["dots"], m["combined"]["cap"]))
    if "CombinedDPS" in stats and "combined" in m:
        check("CombinedDPS", lambda: combined_damage(m["combined"], calculated, stats))
