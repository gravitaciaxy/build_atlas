"""Level-appropriate rare item benchmarks from the local PoB and RePoE tables."""
from collections import defaultdict
from decimal import Decimal, ROUND_DOWN
import json
import re

from .calculator import BUY_SLOTS, SLOTS, _item_text
from .craft import spawn_weight
from .gear_slots import CHARMS, COINS, FLASKS, LIMBS, SUPPLIES, slots_for
from .trade_search import _trade_url, requirements


ELEMENTS = ("Fire", "Cold", "Lightning")
ATTRIBUTES = {"Str": "Strength", "Dex": "Dexterity", "Int": "Intelligence"}
_RINGS = {"Fire": "Ruby Ring", "Cold": "Sapphire Ring", "Lightning": "Topaz Ring", "Chaos": "Amethyst Ring"}
_AMULETS = {"Str": "Amber Amulet", "Dex": "Jade Amulet", "Int": "Lapis Amulet"}
_ARMOUR = {"Str": "Armour", "Dex": "Evasion", "Int": "Energy Shield"}


def _bases(db, sid, level):
    rows = db.execute("""
        SELECT b.name,b.props,p.dst
        FROM nodes b INDEXED BY by_kind
        CROSS JOIN nodes g ON g.sid=b.sid AND g.id='game_base:'||json_extract(b.props,'$.baseTypeId')
        CROSS JOIN edges p ON p.sid=g.sid AND p.src=g.id AND p.rel='HAS_CRAFT_POOL'
        WHERE b.sid=? AND b.kind='base' AND json_extract(g.props,'$.release_state')='released'
          AND json_extract(g.props,'$.drop_level')<=? AND g.name=b.name
    """, (sid, level))
    result = {}
    for name, raw, pool in rows:
        base = json.loads(raw)
        if (base.get("hidden") or base["tags"].get("not_for_sale") or name.startswith("Runeforged ")
                or base["req"].get("level", 1) > level or "{" in base.get("implicit", "")
                or "Modifier allowed" in base.get("implicit", "")):
            continue
        result[name] = dict(base, pool=pool)
    return result


def _pool(db, sid, base, level):
    """Ordinary, non-conditional affixes confirmed by both sources at this item level."""
    kind = {"Jewel": "Jewel", "Flask": "Flask", "Charm": "Charm",
            "Prospero's Coin": "AssassinCoin"}.get(base["type"], "Item")
    prefix = "mod:" if kind == "Item" else "mod:" + kind + ":"
    rows = db.execute("""
        SELECT m.props,e.props FROM edges e
        CROSS JOIN nodes m ON m.sid=e.sid AND m.id=?||substr(e.dst,10)
        WHERE e.sid=? AND e.src=? AND e.rel='POOL_MEMBER' AND m.source=?
    """, (prefix, sid, base["pool"], "Data/Mod"+kind+".lua"))
    result = {}
    for raw, external in rows:
        mod, other = json.loads(raw), json.loads(external)
        if (mod.get("type") not in ("Prefix", "Suffix") or mod["level"] > level
                or mod["type"].lower() != other["type"] or mod["level"] != other["level"]
                or mod["group"] != other["group"] or spawn_weight(mod, base["tags"])[1] <= 0):
            continue
        prior = result.get(mod["group"])
        if not prior or (mod["level"], mod["modId"]) > (prior["level"], prior["modId"]):
            result[mod["group"]] = mod
    return result


def _roll(line):
    # A reproducible mid roll, never the top end of a tier.
    def middle(match):
        a, b = map(Decimal, match.groups())
        precision = min(a.as_tuple().exponent, b.as_tuple().exponent)
        midpoint = ((a+b)/2).quantize(Decimal(1).scaleb(precision), rounding=ROUND_DOWN)
        return format(midpoint, "f")
    return re.sub(r"\((\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)\)", middle, line)


def _select_bases(bases, slot, equip, stats, focus, elements, attrs, *, complementary=False):
    kind = equip.get("kind") or slot.removesuffix(" 1").removesuffix(" 2")
    if kind == "Ring":
        names = [_RINGS[e] for e in elements[:2]] + ["Prismatic Ring",
                 "Pearl Ring" if focus == "spell" else "Iron Ring", "Lazuli Ring"]
        return [bases[n] for n in names if n in bases][:2]
    if kind == "Amulet":
        names = [_AMULETS[attrs[0]], "Stellar Amulet", _AMULETS[attrs[1]], "Azure Amulet", "Crimson Amulet"]
        return [bases[n] for n in names if n in bases][:3]
    if kind == "Belt":
        return [bases[n] for n in ("Plate Belt", "Wide Belt", "Rawhide Belt") if n in bases][:1]
    if slot in FLASKS:
        resource = "Life" if slot == "Flask 1" else "Mana"
        choices = [b for b in bases.values() if b["type"] == "Flask" and b["subType"] == resource]
        return sorted(choices, key=lambda b: b["flask"][resource.lower()], reverse=True)[:1]
    if slot in CHARMS:
        options = ("Thawing Charm", "Staunching Charm", "Stone Charm", "Antidote Charm")
        # A stronger roll may improve an existing trigger. Changing the
        # trigger itself would silently remove an ailment defence.
        return [bases[n] for n in ([equip["base"]] if equip else options) if n in bases]
    if slot.startswith("Jewel "):
        return [bases[n] for n in ("Ruby", "Emerald", "Sapphire") if n in bases]
    if slot in COINS:
        return [bases["Prospero's Coin"]] if "Prospero's Coin" in bases else []
    if slot.startswith("Weapon") and not equip:
        return []  # No guess about weapon proficiency, dual wielding or an empty offhand.
    current = bases.get(equip.get("base"))
    if kind == "Staff" and not current:
        return []  # PoB shares the category between casting staves and quarterstaves.
    if kind in ("Wand", "Sceptre") or kind == "Staff" and not current.get("weapon"):
        return [current] if current else []
    desired = (current or {}).get("subType") or _ARMOUR[max(ATTRIBUTES, key=lambda a: stats.get(a, 0))]
    best, stretch = [], []
    for base in bases.values():
        if base["type"] != kind:
            continue
        if kind == "Staff" and base.get("subType") != current.get("subType"):
            continue
        short = sum(max(0, base["req"].get(a.lower(), 0)-stats.get(a, 0)) for a in ATTRIBUTES)
        if short and not complementary:
            continue
        w = base.get("weapon", {})
        power = (w.get("PhysicalMin", 0) + w.get("PhysicalMax", 0)) * w.get("AttackRateBase", 0)
        preference = int(base.get("subType") == desired) if kind in SLOTS else 0
        key = (preference, power, base["req"].get("level", 1), base["name"])
        if short:
            stretch.append((short, key, base))
        else:
            best.append((key, base))
    ordered = [b for _, b in sorted(best, reverse=True)]
    selected = ordered[:2]
    if stretch:
        # A new amulet can unlock a better base. Keep both a reachable
        # step and the strongest option for the joint requirement check.
        for extra in (min(stretch)[2], max(stretch, key=lambda b: b[1])[2]):
            if extra not in selected:
                selected.append(extra)
    if slot.startswith("Weapon"):
        # A special implicit on the strongest bases may not be parsed by
        # PoB. Try a plain base and the current base as independent controls.
        plain = next((b for b in ordered if not b.get("implicit")), None)
        for fallback in (plain, current):
            if fallback and fallback not in selected:
                selected.append(fallback)
    return selected


def _item(slot, base, pool, wanted, level):
    supply = slot in SUPPLIES
    counts, mods = defaultdict(int), {}
    for group in wanted:
        mod = pool.get(group)
        if not mod or group in mods or counts[mod["type"]] >= (1 if supply else 2):
            continue
        counts[mod["type"]] += 1
        mods[group] = mod
        if len(mods) == 4:
            break
    if not mods:
        return None
    implicit = base.get("implicit", "").splitlines()
    # Do not silently give a level-one wand a high-level granted skill.
    implicit = [_roll(line.replace("Grants Skill: Level (1-20)", "Grants Skill: Level 1"))
                for line in implicit]
    lines = [_roll(line) for mod in mods.values() for line in mod["lines"]]
    if any(re.search(r"\([0-9.-]+-[0-9.-]+\)|[{}]", line) for line in implicit + lines):
        return None
    title = ["Rarity: MAGIC"] if supply else ["Rarity: RARE", "Atlas Trial"]
    text = "\n".join([*title, base["name"], "Quality: 0",
                      f"Item Level: {level}", f"Implicits: {len(implicit)}", *implicit, *lines])
    return {"slot": slot, "base": base["name"], "category": base["type"], "item": _item_text(text),
            "baseLevel": base["req"].get("level", 1),
            "implicit": implicit, "mods": lines, "affixes": list(mods.values())}


def search_url(db, sid, item, league, level, budget, currency, *, without=None):
    # All identifiers and values come from the public item data. Neither the
    # character nor the text pasted by the player is part of the trade query.
    filters = []
    for mod in item["affixes"]:
        for key, lines in mod.get("tradeHashes", {}).items():
            stat = "explicit.stat_" + key
            row = db.execute("SELECT name FROM nodes WHERE sid=? AND id=? AND kind='trade_filter'",
                             (sid, "filter:" + stat)).fetchone()
            if not row:
                continue
            line = _roll(lines[0])
            values = re.findall(r"-?\d+(?:\.\d+)?", line)
            value = {"min": float(values[0])} if len(values) == 1 else {}
            if value and " reduced " in line and " increased " in row[0]:
                # The site indexes reduced flask charges as negative increases.
                value = {"max": -value["min"]}
            filters.append(dict(id=stat, value=value))
    rarity = "magic" if item.get("slot") in SUPPLIES else "rare"
    query = {"status": {"option": "securable"}, "type": item["base"],
             "stats": [{"type": "and", "filters": filters}],
             "filters": {"type_filters": {"filters": {"rarity": {"option": rarity}}},
                         "req_filters": requirements(level, without, slot=item.get("slot"),
                                                      category=item.get("category"))}}
    if budget is not None:
        query["filters"]["trade_filters"] = {"filters": {"price": {"option": currency, "max": budget}}}
    return _trade_url(league, query)


def targets(db, sid, before, slots, focus, required, goal=None, *, complementary=False, locked=()):
    """Cover all active slots. Budget is handled by the search, not a fictional price."""
    level, stats = before["level"], before["stats"]
    bases, pools = _bases(db, sid, level), {}
    shield = before.get("profile", {}).get("ci") or stats.get("EnergyShield", 0) > stats.get("Life", 0)
    resource = ["EnergyShield", "LocalEnergyShield", "LocalEnergyShieldPercent"]
    if stats.get("EnergyShield", 0):
        resource.insert(0, "GlobalEnergyShieldPercent")
    life = ["IncreasedLife", "MaximumLifeIncreasePercent"]
    defence = (resource + life if shield else life[:1] + resource + life[1:])
    if before.get("profile", {}).get("ci"):
        defence = resource + ["IncreasedMana"]
    defence += ["LocalPhysicalDamageReductionRatingPercent", "LocalEvasionRatingIncreasePercent",
                "LocalPhysicalDamageReductionRating", "LocalEvasionRating", "PhysicalDamageReductionRating",
                "IncreasedMana"]
    damage = {
        "spell": ["GlobalIncreaseSpellSkillGemLevel", "SpellDamage", "IncreasedCastSpeed"],
        "minion": ["GlobalIncreaseMinionSpellSkillGemLevel", "MinionDamage", "MinionAttackSpeedAndCastSpeed"],
        "projectile": ["GlobalIncreaseProjectileSkillGemLevel", "PhysicalDamage", "LightningDamage"],
    }.get(focus, ["GlobalIncreaseMeleeSkillGemLevel", "PhysicalDamage", "LightningDamage"])
    weapons = ["LocalPhysicalDamagePercent", "LocalPhysicalDamage", "LocalIncreasedAttackSpeed"]
    if stats.get("HitChance", 100) < 95:
        weapons.append("LocalAccuracyRating")
    weapons.extend(["LocalCriticalStrikeChance", "LocalAccuracyRating"])
    caster = ["StaffMoreSpellDamage", "WandMoreSpellDamage", "GlobalIncreaseSpellSkillGemLevelWeapon",
              "IncreasedCastSpeed", "SpellCriticalStrikeChance", "ManaRegeneration"]
    seen = set()
    for slot in slots_for(before) if complementary else SLOTS:
        if slot in locked or slot in LIMBS:
            continue
        equip = slots.get(slot, before.get("gear", {}).get(slot, {}))
        if not equip and complementary and slot == "Weapon 2" and before.get("openOffhand"):
            equip = {"kind": before["openOffhand"]}
        if equip.get("rarity") in ("UNIQUE", "RELIC") or equip.get("base") == "Unset Ring":
            continue
        without = equip.get("without") or stats
        need = {a: max(stats.get("Req"+a, 0), (required or {}).get(a.lower(), 0)) - without.get(a, 0)
                for a in ATTRIBUTES}
        future = {a: (goal or {}).get(a.lower(), 0) - without.get(a, 0) for a in ATTRIBUTES}
        attrs = sorted(ATTRIBUTES, key=lambda a: (-max(0, need[a]), -max(0, future[a]), -stats.get(a, 0)))
        resist_types = ELEMENTS if before.get("profile", {}).get("ci") else (*ELEMENTS, "Chaos")
        elements = sorted(resist_types, key=lambda e: (
            # Preserve a resistance lost in the swap before addressing the largest deficit.
            -int(without.get(e+"Resist", 0) < stats.get(e+"Resist", 0)),
            stats.get("Missing"+e+"Resist", 1) <= 0, e == "Chaos",
            without.get(e+"Resist", 0), e))
        resists = [e+"Resistance" for e in elements]
        # Try to retain the old slot's contribution. Joint trials can still
        # shift a modifier to another slot using the other unrestricted orders.
        gaps = [ATTRIBUTES[a] for a in attrs if without.get(a, 0) < stats.get(a, 0)]
        keep = [e+"Resistance" for e in elements if
                without.get(e+"Resist", 0)+without.get(e+"ResistOverCap", 0) <
                stats.get(e+"Resist", 0)+stats.get(e+"ResistOverCap", 0)]
        sustain = [kind+"LeechPermyriad" for kind in ("Mana", "Life")
                   if without.get(kind+"LeechGainRate", 0) < stats.get(kind+"LeechGainRate", 0)]
        critical = sustain + gaps + keep
        selected = _select_bases(bases, slot, equip, without, focus, elements, attrs, complementary=complementary)
        if complementary and slot.startswith("Ring "):
            # Two different implicits can solve three resists. A single-slot
            # trial would favour the same implicit on both rings.
            for name in (*(_RINGS[e] for e in elements), "Prismatic Ring"):
                if name in bases and bases[name] not in selected:
                    selected.append(bases[name])
        for base in selected:
            if base["name"] not in pools:
                pools[base["name"]] = _pool(db, sid, base, level)
            pool = pools[base["name"]]
            resist = [r for r in resists if r.replace("Resistance", " Resistance") not in base.get("implicit", "")]
            utility = ["MovementVelocity"] if slot == "Boots" else []
            if stats.get("Spirit", 0) > without.get("Spirit", 0):
                utility.append("BaseSpirit")
            if slot in FLASKS:
                variants = [["FlaskIncreasedRecoveryAmount", "FlaskChargesUsed", "FlaskIncreasedMaxCharges"]]
            elif slot in CHARMS:
                variants = [["CharmIncreasedDuration", "FlaskChargesUsed", "FlaskIncreasedMaxCharges"]]
            elif slot.startswith("Jewel "):
                variants = [["MeleeDamage", "PhysicalDamagePercent", "AttackDamage", "IncreasedAttackSpeed",
                             "ProjectileDamage", "GlobalPhysicalDamageReductionRatingPercent"],
                            ["AttackDamage", "IncreasedSwordDamageForJewel", "IncreasedMaceDamageForJewel",
                             "IncreasedStaffDamageForJewel", "CriticalStrikeMultiplier", "StunDamageIncrease"],
                            ["WeaponSpellDamage", "IncreasedCastSpeed", "GlobalEnergyShieldPercent",
                             "ElementalDamagePercent", "MinionDamage", "MinionAttackSpeedAndCastSpeed"],
                            ["IncreasedSwordDamageForJewel", "MinionDamage", "MinionAttackSpeedAndCastSpeed",
                             "IncreasedBowDamageForJewel", "IncreasedAttackSpeed", "MeleeDamage"]]
            elif slot in COINS:
                variants = [["BlockPercent", "PhysicalDamageTakenAsFirePercent", "GlobalCooldownRecovery"]]
            elif base.get("weapon"):
                # Attack speed and skill levels can both raise mana use.
                # Also try a stronger hit at the original rate and gem cost.
                steady = [key for key in weapons if key != "LocalIncreasedAttackSpeed"]
                variants = [weapons, steady, ["LocalLightningDamage", "LocalColdDamage", "LocalIncreasedAttackSpeed",
                                      "LocalCriticalStrikeChance"],
                            ["GlobalIncreaseProjectileSkillGemLevelWeapon" if focus == "projectile"
                             else "GlobalIncreaseMeleeSkillGemLevelWeapon", *weapons]]
            elif base["type"] in ("Wand", "Staff"):
                variants = [caster, ["DamageGainedAsLightning", *caster]]
            else:
                variants = [utility + resist + defence, utility + damage + resist + defence,
                            utility + ["AllAttributes", "AllResistances"] + defence + resist]
                if slot in ("Gloves", "Amulet") or slot.startswith("Ring "):
                    speed = "IncreasedCastSpeed" if focus == "spell" else "IncreasedAttackSpeed"
                    variants.append([speed, *damage, "CriticalStrikeChance", *defence, *resist])
                if slot == "Body Armour" and stats.get("Spirit", 0):
                    variants.append(["BaseSpirit", *resist, *defence])
            boosts = [ATTRIBUTES[a] for a in attrs if max(need[a], future[a]) > 0]
            if boosts and slot not in SUPPLIES:
                variants.append([*boosts, "AllAttributes", *variants[0]])
            orders = [critical + variant for variant in variants]
            if complementary:
                # Do not insist on carrying every old suffix on the same
                # piece. Another slot may now provide the attribute or resist.
                orders.extend(variants)
                if slot in BUY_SLOTS and (not slot.startswith("Weapon") or base["type"] in ("Shield", "Focus")):
                    for i, first in enumerate(resist):
                        second = resist[(i+1) % len(resist)]
                        orders.append([*utility, first, second, *defence])
                        if slot.startswith("Ring ") or slot in ("Amulet", "Gloves", "Belt"):
                            orders.append([first, second, *damage, *defence])
                            orders.append([first, ATTRIBUTES[attrs[0]], *defence, *damage])
                    for a in attrs[:2]:
                        orders.append([ATTRIBUTES[a], "AllResistances", *utility, *resist, *defence])
            for order in orders:
                item = _item(slot, base, pool, order, level)
                if item and (slot, item["item"]) not in seen:
                    seen.add((slot, item["item"]))
                    yield item
