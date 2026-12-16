"""Recompute final PoB 2 v0.26.0 aggregations from the collected operands.

The inputs are modifier sums, item defences, active-skill settings and the
hit-pool model. No formula takes its own reported value as an operand.
"""

from math import ceil, floor, sqrt, trunc

ELEMENTS = ("Physical", "Lightning", "Cold", "Fire", "Chaos")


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


def enemy_accuracy(row):
    accuracy = rounded(value(row["enemy"]))
    if row.get("penalty"):
        distance = min(120, max(20, row["distance"]))
        accuracy = floor(accuracy * (1 - (distance - 20) / 100 * .9))
    return accuracy


def deflection_rating(row, armour, evasion):
    converted = evasion * row["evasion"] / 100 + armour * row["armour"] / 100
    return row["rating"]["base"] + converted * factor(row["rating"])


def deflect_chance(row, rating, accuracy):
    if rating < 1:
        return 0
    miss = rounded(accuracy / (accuracy + rating * .12) * 150 - 50)
    chance = max(0, min(100 - miss, row["cap"]))
    return (1 - (1 - chance / 100) ** 2) * 100 if row.get("lucky") else chance


def evade(evasion, row):
    if row.get("disabled"):
        return 0
    if row.get("always"):
        return 100
    accuracy = enemy_accuracy(row)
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


def hit_recovery(sim, spell_share):
    """Expected recovery per survived hit, before capping individual pools."""
    gains = sim.get("gains", {})
    block = sim["block"] / 100
    suppress = sim["suppress"] / 100 * spell_share
    return (
        gains.get("LifeOnBlock", 0) * block + gains.get("LifeOnSuppress", 0) * suppress,
        gains.get("ManaOnBlock", 0) * block,
        (gains.get("EnergyShieldOnBlock", 0) + gains.get("EnergyShieldOnSpellBlock", 0) * spell_share)
        * block + gains.get("EnergyShieldOnSuppress", 0) * suppress,
        gains.get("WardOnBlock", 0) * block,
    )


def mitigated_hits(row):
    """Reproduce CalcDefence.numberOfHitsToDie for life, ES, MoM and Ward."""
    sim, category = row["sim"], row["category"]
    block = 1 - sim["block"] * sim["blockEffect"] / 10000
    spell_share = .5 if category == "Average" else int(category.startswith("Spell"))
    suppression = 1 if sim["suppress"] >= 100 else 1 - spell_share * sim["suppress"] * sim["suppressEffect"] / 10000
    deflect = 1 if sim["deflect"] >= 100 else 1 - sim["deflect"] * sim["deflectEffect"] / 10000
    taken = {}
    for key, t in sim["types"].items():
        avoid = 0
        if "avoidCap" in sim:
            # With typed avoidance PoB applies projectile avoidance here,
            # otherwise it belongs to the final probability of being hit.
            share = .5 if category == "Average" else int(category.endswith("Projectile"))
            avoid = min(sim["avoidCap"], t["avoid"] + sim["projectiles"] * share) / 100
            if row["worst"] > 1:
                avoid **= 4 if row["worst"] == 4 else 2
        taken[key] = t["taken"] * (block * suppression * deflect * (1 - avoid))
    total = sum(taken.values())
    if total <= 0 or any(v < 0 for v in taken.values()):
        return None
    recovery = hit_recovery(sim, spell_share)
    gains = any(recovery)
    step = 4 if sim["recoup"] or gains else sim["speed"]
    limits = tuple(sim[k] for k in ("life", "mana", "shield", "ward"))
    max_damage = sim.get("maxDamage", float("inf"))
    iterations = 0

    def recover(pools, count, cap):
        return tuple(min(pool + gain * count, limit * cap)
                     for pool, gain, limit in zip(pools, recovery, limits))

    def deplete(scale):
        nonlocal iterations
        life, mana, shield = sim["life"], sim["mana"], sim["shield"]
        ward = sim["ward"] if scale == 1 else 0
        hits, batch, overkill = 0, 1, 0
        while life > 0 and iterations < sim["maxIterations"]:
            iterations += 1
            overkill = 0
            if gains and batch * scale > 1:
                # PoB batches intermediate recoveries before the large hit.
                count = batch * scale
                life, mana, shield, ward = recover((life, mana, shield, ward), count - 1, count)
            for name in reversed(ELEMENTS):
                damage = taken[name] * scale * batch
                if not damage:
                    continue
                t = sim["types"][name]
                bypass = t["bypass"] / 100
                share = min(100, t["mana"] + sim["sharedMana"]) / 100
                usable = min(mana, life / (1 - share) - life) if share < 1 else mana
                if shield > 0 and bypass < 1:
                    cost = 2 if name == "Chaos" and sim["doubleChaos"] else 1
                    available = min(shield, (life + usable) / bypass * cost - (life + usable)) if bypass > 0 else shield
                    absorbed = min(damage * (1 - bypass), available / cost)
                    shield -= absorbed * cost
                    damage -= absorbed
                if share > 0 and mana > 0:
                    absorbed = min(damage * share, usable)
                    mana -= absorbed
                    damage -= absorbed
                if life > 0:
                    # Runic Ward is only consumed after the last point of life is reached.
                    absorbed = min(damage, life - 1)
                    life -= absorbed
                    damage -= absorbed
                    absorbed = min(damage, ward)
                    ward -= absorbed
                    damage -= absorbed
                    absorbed = min(damage, life)
                    life -= absorbed
                    damage -= absorbed
                overkill += damage
            if life > 0 and total * scale >= max_damage:
                return float("inf")
            if gains and life > 0:
                life, mana, shield, ward = recover((life, mana, shield, ward), 1, 1)
            batch = 1
            if not hits and life > 0 and iterations < sim["maxIterations"]:
                # PoB estimates the next batch from a fresh pool and larger
                # hits, sharing the iteration budget across the recursion.
                batch = max(1, (deplete(scale * step) - 1) * step - 1)
                if batch == float("inf"):
                    return batch
            hits += batch
        if not life and scale == 1:
            hits -= overkill / total
        if hits * total * scale >= max_damage:
            return float("inf")
        return max(0, hits)

    return deplete(1)


def ehp(row):
    """Combine the hit simulation with evasion and the raw enemy hit."""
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


def mana_cost(row, *, per_second=False):
    if row.get("special"):
        return None
    source = row["perMinute"] if per_second else row
    base = rounded(source["base"] / source["divisor"], 2)
    if not per_second:
        base += row["extra"]
    cost = floor(base * (floor(row["support"] * 10000) / 10000) + source["flat"])
    for scale in (1 + row["mods"]["inc"] / 100, row["manaMore"], row["costMore"]):
        cost = max(0, ceil(cost * scale) if scale < 1 else floor(cost * scale))
    cost = max(0, cost / factor(row["efficiency"]))
    if not per_second:
        cost = max(0, rounded(cost) + row["mods"]["base"])
    if row["hybrid"] > 0:
        cost = max(0, floor((1 - min(100, row["hybrid"]) / 100) * cost))
    return cost


def direct_dot(rows, cap, stack=None):
    damage = 0
    for row in rows:
        base = row["base"] + row.get("decay", 0) * row.get("uptime", 0) / 100
        damage += base * factor(row["mods"]) * (1 + row["multiplier"] / 100) * row["effective"]
        damage = min(damage, cap)
    if stack:
        damage = min(cap, damage * stack["speed"] * stack["duration"] * stack["mult"] * max(1, stack["quantity"]))
    return damage


def damaging_ailment(row, cap):
    """Weight ordinary and critical applications and the strongest active rolls."""
    crit = row["crit"] / 100
    chance = (row["onHit"] * (1 - crit) + row["onCrit"] * crit) / 100
    stacks = row["hit"] / 100 * chance * row["mult"]
    if "cooldown" in row:
        stacks *= row["duration"] / max(row["cooldown"], row["time"])
    elif row["speed"] > 0:
        stacks *= row["duration"] * row["speed"]
    if row["stacks"] > 0:
        stacks = row["stacks"]
    maximum = row["maximum"]
    potential = stacks / maximum
    roll = (stacks - (maximum - 1) / 2) / (stacks + 1) if potential > 1 else .5
    crit = 1 - (1 - crit) ** max(1, potential)
    ordinary = row["onHit"] * (1 - crit)
    critical = row["onCrit"] * crit

    def damage(lo, hi):
        return sum((p[lo] + (p[hi] - p[lo]) * roll) * p["more"] for p in row["parts"])

    hit_damage = damage("low", "high") * ordinary
    crit_damage = 0 if row.get("noCrit") else damage("critLow", "critHigh") * critical
    base = (hit_damage + crit_damage) / (ordinary + critical) * row["fraction"] * factor(row["magnitude"])
    rate = (factor(row["faster"]) + row["enemySpeed"] / 100) / factor(row["slower"])
    return min(cap, base * factor(row["effect"]) * rate * min(stacks, maximum) * row["effective"])


def base_damage(row, scale, suffix):
    """Damage before conversion. Added-damage modifiers apply only to flat additions."""
    bound = row[suffix]
    flat = (bound["added"] + bound["enemy"]) * factor(row["mods"])
    return (bound["source"] + bound["bonus"] + flat) * scale


def roll_average(row, critical):
    """PoB uses a 1:2 weighted range for the lucky portion of damage rolls."""
    lo, hi = ("critLow", "critHigh") if critical else ("low", "high")
    lucky = row.get("lucky") or row.get("criticalLucky" if critical else "ordinaryLucky")
    chance = 1 if lucky else min(row["chance"], 100) / 100
    regular = (row[lo] + row[hi]) / 2
    best = (row[lo] + 2 * row[hi]) / 3
    return regular * (1 - chance) + best * chance


def conversion_matrix(raw):
    """Apply gem conversion first, then global conversion once to each part."""
    def fractions(modifiers):
        shares = {k: max(0, modifiers[k]) / 100 for k in ELEMENTS}
        total = sum(max(0, modifiers[k]) for k in ELEMENTS)
        if total > 100:
            shares = {k: v * (100 / total) for k, v in shares.items()}
        return shares, 1 - min(1, total / 100)

    global_ = {k: fractions(raw["global"][k]) for k in ELEMENTS}
    matrix = {}
    for src in ELEMENTS:
        skill, unconverted = fractions(raw["skill"][src])
        converted = {dst: unconverted * global_[src][0][dst] for dst in ELEMENTS}
        for mid, amount in skill.items():
            if amount:
                shares, retained = global_[mid]
                converted[mid] += amount * retained
                for dst in ELEMENTS:
                    converted[dst] += amount * shares[dst]
        # Whole percentages are rounded separately. The unconverted part
        # comes from their sum, not from the unrounded intermediate shares.
        percents = {k: rounded(v * 100) for k, v in converted.items()}
        result = {k: v / 100 for k, v in percents.items()}
        result[src] += 1 - min(1, sum(percents.values()) / 100)
        matrix[src] = result
    return matrix


def converted_base(raw, matrix, base):
    converted = {dst: sum(base[src] * matrix[src][dst] for src in ELEMENTS) for dst in ELEMENTS}
    result = dict(converted)
    for src in ELEMENTS:
        for dst in ELEMENTS:
            gain = max(0, raw["gain"][src][dst]) + max(0, raw["skillGain"][src][dst])
            result["Cold" if raw.get("cold") else dst] += converted[src] * gain / 100
    return result


def full_damage(full):
    """Merge actor contributions, independently of PoB's final display rows."""
    strongest = dict.fromkeys(("BleedDPS", "CorruptingBloodDPS", "IgniteDPS", "BurningGroundDPS",
                               "PoisonDPS", "CausticGroundDPS"), 0)
    direct = impale = decay = dot = 0
    cull = 1
    for group in full["groups"]:
        for actor in ("minion", "player"):
            if actor == "minion" and not group.get(actor):
                continue
            out = group[actor]
            count = group["count"]
            if actor == "player" and group.get("minion") and group.get("once"):
                count = 1
            direct += max(0, out["TotalDPS"]) * count
            impale += max(0, out["ImpaleDPS"]) * count
            dot += max(0, out["TotalDot"]) * (count if actor == "player" and group.get("stack") else 1)
            decay += max(0, out["DecayDPS"])
            cull = max(cull, out["CullMultiplier"])
            for k in strongest:
                strongest[k] = max(strongest[k], out[k])
    total_dot = min(full["cap"], sum(strongest.values()) + decay + dot)
    return total_dot, (direct + impale + total_dot) * cull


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
        if "deflect" in m:
            d = m["deflect"]
            check("DeflectionRating", lambda: deflection_rating(d, calculated["Armour"], calculated["Evasion"]))
            check("DeflectChance", lambda: deflect_chance(d, calculated["DeflectionRating"], enemy_accuracy(m["evade"])))
            check("DeflectEffect", lambda: min(100, max(0, d["base"] + d["bonus"])))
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
        e = m.get("ehp", {})
        if "raw" in e:
            check("totalEnemyDamageIn", lambda: sum(t["damage"] + (t["low"] + t["high"]) / 2 for t in e["raw"]))
        if "sim" in e:
            check("NumberOfMitigatedDamagingHits", lambda: mitigated_hits(e))
        check("TotalEHP", lambda: ehp(dict(e, hits=calculated.get("NumberOfMitigatedDamagingHits", e["hits"]),
                                         incoming=calculated.get("totalEnemyDamageIn", e["incoming"]))))
    for key, formula in (("HitChance", hit), ("CritChance", crit), ("CritMultiplier", crit_multiplier)):
        check(key, lambda: aggregate(m["offense"], formula))
    check("Speed", lambda: skill_speed(m["offense"], action_speed(m["movement"])))
    if "ManaCost" in stats:
        check("ManaCost", lambda: mana_cost(m["manaCost"]))
    if "ManaCostPerSecond" in stats and not m.get("offense", {}).get("specialCost"):
        if "perMinute" in m.get("manaCost", {}):
            check("ManaCostPerSecond", lambda: mana_cost(m["manaCost"], per_second=True))
        elif "ManaCost" in calculated and "Speed" in calculated:
            check("ManaCostPerSecond", lambda: calculated["ManaCost"] *
                  skill_speed(m["offense"], action_speed(m["movement"]), cost=True))
    if "damage" in m:
        raw = m["damage"]
        try:
            matrix = conversion_matrix(raw)
            for idx, hand in enumerate(raw["hands"], 1):
                for element, roll in (hand.get("rolls") or {}).items():
                    check(f"{element}HitAverage.{idx}", lambda: roll_average(roll, False))
                    check(f"{element}CritAverage.{idx}", lambda: roll_average(roll, True))
                for suffix in ("Min", "Max"):
                    bounds = converted_base(raw, matrix, hand[suffix])
                    for element in ELEMENTS:
                        if "flat" in hand:
                            name = f"{element}{suffix}Base.{idx}"
                            flat = base_damage(hand["flat"][element], hand["scale"], suffix)
                            if flat or hand[suffix][element]:
                                calculated[name] = flat
                        key = f"{element}Summed{suffix}Base.{idx}"
                        if hand[suffix][element] or bounds[element] or (m.get("references") or {}).get(key):
                            calculated[key] = bounds[element]
        except (ArithmeticError, KeyError, TypeError, ValueError, IndexError):
            calculated["DamageConversion"] = None
    if "dots" in m:
        check("TotalDot", lambda: direct_dot(m["dots"], m["combined"]["cap"], m.get("stack")))
    if m.get("ailments"):
        for key, row in m["ailments"].items():
            check(key, lambda: damaging_ailment(row, m["combined"]["cap"]))
    if "TotalDotDPS" in m.get("references", {}):
        check("TotalDotDPS", lambda: min(m["combined"]["cap"],
              calculated.get("TotalDot", stats.get("TotalDot", 0)) + sum(m["combined"]["components"])))
    if "CombinedDPS" in stats and "combined" in m:
        check("CombinedDPS", lambda: combined_damage(m["combined"], calculated, stats))
    if "FullDPS" in stats and "full" in m:
        check("FullDotDPS", lambda: full_damage(m["full"])[0])
        check("FullDPS", lambda: full_damage(m["full"])[1])
