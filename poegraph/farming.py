"""Project only sourced map goals from the same observation as the campaign."""
import json
from collections import defaultdict, deque

from .drop_sources import drop_sources


# Game strings must not change when the user switches the application language.
WAYSTONE_TIER = {
    "names": ["waystone (tier ", "путевой камень (ур. ", "путевой камень (уровень "],
    "fields": ["waystone tier", "уровень путевого камня"],
}


# Fragments of 1.0 Waystone lines, independent of the UI language. A copied
# item can be in either game locale. Every fragment in one group must match
# the same line. Unrecognised lines stay visible for manual review.
# Reference: https://poe2db.tw/us/Waystones and /ru/Waystones
WAYSTONE_LINES = {
    "Fire": [["extra fire", "damage"], ["дополнительн", "урона от огня"]],
    "Cold": [["extra cold", "damage"], ["дополнительн", "урона от холода"]],
    "Lightning": [["extra lightning", "damage"], ["дополнительн", "урона от молнии"]],
    "Chaos": [["extra chaos", "damage"], ["дополнительн", "урона хаос"], ["дополнительн", "урона от хаоса"]],
    "penetration": [["damage penetrates", "elemental resistances"], ["пробивает", "сопротивлений стихиям"]],
    "maximum": [["maximum player resistances"], ["maximum resistances", "players"],
                ["максимум сопротивлений игроков"], ["максимальн", "сопротивлен", "игрок"]],
    "weakness": [["elemental weakness"], ["уязвимостью к стихиям"]],
    "speed": [["attack", "cast", "movement speed", "monster"], ["скорость атаки", "передвижения монстров"]],
    "damage": [["increased monster damage"], ["увеличение урона монстров"]],
    "crit": [["monster", "critical hit chance"], ["monster", "critical damage bonus"],
             ["монстр", "шанса критического удара"], ["монстр", "множителя критического удара"],
             ["монстр", "бонусу критического урона"]],
    "slow": [["temporal chains"], ["путами времени"]],
    "enfeeble": [["enfeeble"], ["слабостью"]],
    "flask": [["reduced flask charges"], ["уменьшение зарядов флакон"]],
    "recovery": [["less recovery", "life"], ["восстановления здоровья", "меньше"]],
    "cooldown": [["less cooldown recovery"], ["меньше скорости перезарядки"]],
    "armour": [["monsters are armoured"], ["монстры бронированы"]],
    "break": [["monster", "break armour"], ["монстры разрушают броню"]],
    "evasion": [["monsters are evasive"], ["монстры уклончивы"]],
    "accuracy": [["monster", "accuracy rating"], ["меткость монстров"]],
    "resistance": [["monster elemental resistance"], ["сопротивлению монстров стихиям"]],
    "shield": [["monster", "extra", "energy shield"], ["монстр", "дополнительного энергетического щита"]],
    "life": [["more monster life"], ["больше здоровья монстров"]],
    "poison": [["monster", "poison on hit"], ["монстр", "отравление"]],
    "bleed": [["monster", "bleeding"], ["монстр", "кровотечение"]],
    "aoe": [["monster", "area of effect"], ["монстр", "увеличение области действия"]],
    "projectiles": [["monster", "additional projectiles"], ["монстр", "дополнительных снарядов"]],
    "antiCrit": [["monster", "reduced extra damage", "critical hits"],
                 ["монстр", "уменьшение дополнительного урона", "критических ударов"]],
    "antiCurse": [["less effect of curses", "monster"], ["меньше эффекта проклятий на монстрах"]],
    "ailment": [["monster", "ailment threshold"], ["монстр", "порога состояний"]],
    "application": [["monster", "ailment application"], ["наложения стихийных состояний", "монстр"]],
    "stun": [["monster", "stun buildup"], ["монстр", "накопления шкалы оглушения"]],
    "stunRes": [["monster", "stun threshold"], ["монстр", "порога оглушения"]],
    "burn": [["ignited ground"], ["подожженной земли"]],
    "chill": [["chilled ground"], ["охлажденной земли"], ["замерзшей земли"]],
    "shock": [["shocked ground"], ["шокированной земли"], ["заряженной земли"]],
    "pause": [["deal no damage", "second"], ["не наносят урона", "секунд"]],
    "fatigue": [["less", "movement", "recently", "skill"], ["меньше скорости передвижения", "недавнее"]],
    "vines": [["monsters", "grasping vines"], ["монстры", "цепких лиан"]],
    "marked": [["players", "marked for death"], ["игроки обрекаются на смерть"]],
    "siphon": [["mana siphoning ground"], ["вытягивающей ману земли"]],
    "souls": [["rare monsters", "eat the souls"], ["rare monsters", "eaten souls"],
              ["редкие обитатели", "пожирают души"], ["поглощаемые души", "редких монстров"]],
    "power": [["monsters have", "more effectiveness"], ["больше эффективности монстров"]],
    "abyss": [["additional abysses"], ["additional incubator queens"], ["abysses spawn", "monsters"],
              ["overrun by the abyssal"], ["abyss", "at least magic"], ["abysses lead", "depths"],
              ["дополнительных бездн"], ["дополнительных царевен инкубатора"],
              ["бездны порождают", "монстров"], ["захвачена монстрами бездны"],
              ["бездны", "как минимум волшебных"], ["ведут к глубинам бездны"]],
    "abyssRares": [["rare monsters", "from abysses"], ["rare monsters", "abyssal modifiers"],
                   ["abyssal monsters", "increased difficulty"], ["из бездн", "редких монстров"],
                   ["редкие обитатели", "свойствами бездны"], ["сложность монстров бездны"]],
    "abyssBoss": [["abysses lead", "abyssal boss"], ["бездны ведут к боссу"]],
    "abyssRewards": [["abyssal monsters", "increased experience"], ["abyss pits", "always have rewards"],
                     ["монстры бездны", "количество опыта"], ["провалы бездны", "содержат награды"]],
    "rares": [["rare monsters", "additional modifier"], ["rare monsters", "more chance of monster modifiers"],
              ["дополнительных свойств у редких монстров"],
              ["шанса появления свойств у редких монстров"]],
    "stones": [["more waystones"], ["increased waystones found"], ["больше находимых", "путевых камней"],
               ["увеличение количества", "путевых камней"]],
    "rarity": [["more rarity of items"], ["больше редкости находимых"]],
    "pack": [["more pack size"], ["больше размера групп"]],
    "magic": [["more magic and rare monsters"], ["increased rare monsters"], ["больше магических и редких монстров"],
              ["больше волшебных и редких монстров"], ["увеличение количества редких монстров"]],
    "hidden": [["unidentified"], ["неопознано"], ["не опознано"]],
}


def _branch(db, sid, ids, start="AtlasGenericStart"):
    previous, steps = "atlas:" + start, []
    for token in ids:
        key = "atlas:" + token
        row = db.execute("""
            SELECT n.name, n.props FROM edges e JOIN nodes n ON n.sid=e.sid AND n.id=e.dst
            WHERE e.sid=? AND e.src=? AND e.rel='ATLAS_CONNECTION' AND e.dst=? AND n.kind='atlas_passive'
        """, (sid, previous, key)).fetchone()
        if not row:
            return []
        steps.append({"id": key, "name": row["name"], "stats": json.loads(row["props"])["stats"]})
        previous = key
    return steps


def atlas_paths(db, sid):
    """Only show paths reachable from the matching Atlas or mechanic start."""
    starts = {row[0].removeprefix("atlas:") for row in db.execute(
        "SELECT dst FROM edges WHERE sid=? AND src='catalog:atlas' AND rel='STARTS_AT'", (sid,))}
    links = defaultdict(list)
    for src, dst in db.execute("""SELECT src,dst FROM edges WHERE sid=? AND src GLOB 'atlas:*'
            AND rel='ATLAS_CONNECTION' ORDER BY src,dst""", (sid,)):
        links[src[6:]].append(dst[6:])
    paths = {}
    for start in sorted(starts):
        queue = deque([(start, [])])
        seen = {start}
        while queue:
            key, path = queue.popleft()
            for other in links[key]:
                if other not in seen and other not in starts:
                    seen.add(other)
                    queue.append((other, path + [other]))
                    paths[start, other] = path + [other]

    branches = {
        "shrines": ("Generic", "WhiteShrinesNotable"),
        "essence": ("Generic", "WhiteEssencesSmall"),
        "moreEssence": ("Generic", "WhiteEssencesNotable"),
        "rares": ("Generic", "WhiteUpgradedRaresGeneric1"),
        "bosses": ("Generic", "WhiteStoneCircleNotable"),
        "spirits": ("Generic", "WhiteAzmeriSpiritNotable"),
        "boxes": ("Generic", "WhiteStrongboxSmall"),
        "ritual": ("Ritual", "AtlasRitualNotable8"),
        "breach": ("Breach", "AtlasBreachNotable4"),
        "abyss": ("Abyss", "AtlasAbyssNotable12"),
        "delirium": ("Delirium", "AtlasDeliriumNotable16"),
        "expedition": ("Expedition", "AtlasExpeditionNotable10"),
        "temple": ("Incursion", "AtlasIncursionNotable7"),
    }
    result = {}
    for key, (category, end) in branches.items():
        start = "Atlas" + category + ("Start_" if category == "Incursion" else "Start")
        route = paths.get((start, end))
        if route:
            result[key] = _branch(db, sid, route, start)
    # Prefer Rogue Exiles for sustain, avoiding a detour through extra bosses.
    result["stones"] = _branch(db, sid, ["WhiteRogueExilesSmall", "WhiteRogueExilesNotable", "WhiteGenericNotable3_"])
    return {key: steps for key, steps in result.items() if steps}


def farming(db, sid):
    def nodes(kind):
        return db.execute("SELECT id,name,props FROM nodes WHERE sid=? AND kind=? ORDER BY name COLLATE NOCASE",
                          (sid, kind))

    tiers = sorted((json.loads(r["props"]) for r in nodes("waystone")), key=lambda r: r["tier"])
    if not tiers or tiers[0]["tier"] != 1:
        return None
    # Keep both the reward and the restriction in the matching rule. A map
    # with a similar name or just one of these stats is not interchangeable.
    goals = {key: [] for key in ("stones", "xp", "essences", "chests", "gold", "rares", "omens")}
    bosses = defaultdict(list)
    for row in nodes("atlas_map"):
        p = json.loads(row["props"])
        entry = {"id": row["id"], "name": row["name"]}
        stats = p["stats"]
        if "map one chest contains waystone [1]" in stats:
            goals["stones"].append(entry)
        if any("increased Experience gain" in line for line in stats) and "Monsters drop no items" in stats:
            goals["xp"].append(entry)
        if (any("Rare Monsters trapped in Essences" in s for s in stats)
                and any("absorbs Essences" in s for s in stats)):
            goals["essences"].append(entry)
        if ("All Chests are Magic or Rare" in stats
                and any("increased Rarity of Items found" in s for s in stats)):
            goals["chests"].append(entry)
        if "Contains buried treasure" in stats and "All items dropped are converted to Gold" in stats:
            goals["gold"].append(entry)
        if "Rare Monsters Are Mirrored" in stats and any("increased Rare Monsters" in s for s in stats):
            goals["rares"].append(entry)
        if any("Shrouded in Darkness" in s and "Contains Omen Altars" in s for s in stats):
            goals["omens"].append(entry)
        for boss in p["bosses"]:
            bosses[boss["name"]].append({**entry, "noXP": "Players cannot gain or lose experience" in p["stats"]})
    targets = []
    for row in nodes("unique"):
        evidence = drop_sources(db, sid, row["id"])
        if evidence["status"] == "unobtainable":
            continue
        wiki = evidence["wiki"]
        sources = [(s["name"], s["area"], s["url"], None) for s in evidence["sources"] if s["kind"] == "drop"]
        if wiki and wiki["method"] == "drop":
            sources.append((wiki["source"], wiki["area"], wiki["url"], wiki["revisedUtc"]))
        for source, area, url, date in sources:
            maps = [m for m in bosses.get(source, ()) if area is None or m["name"] == area]
            # A shared boss label alone can't disambiguate multiple encounters.
            if len(maps) == 1:
                targets.append({"item": row["name"], "id": row["id"], "boss": source,
                                "bases": json.loads(row["props"]).get("baseNames", []),
                                "map": maps[0], "url": url, "wikiDate": date})
    return {"tiers": tiers, "goals": goals, "targets": targets,
            "branches": {
                "stones": _branch(db, sid, ["WhiteRogueExilesSmall", "WhiteRogueExilesNotable", "WhiteGenericNotable3_"]),
                "essences": _branch(db, sid, ["WhiteEssencesSmall", "WhiteEssencesNotable"]),
            }}
