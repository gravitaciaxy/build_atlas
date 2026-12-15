"""PoB crafting tables. References describe listed options, never odds or ownership."""
from collections import Counter, defaultdict
import json
from pathlib import Path

from .items import _load
from .luautil import plain


def _essences(g, rows):
    source = "Data/Essence.lua"
    for code, row in rows.items():
        key = "essence:" + code
        g.node(key, "essence", row["name"], {**row, "baseTypeId": code}, source)
        if "currency:" + code in g.nodes:
            g.edge("currency:" + code, "CRAFT_DATA", key, source=source)
        for item_type, mod in row["mods"].items():
            # Some keys are subtypes, or have no corresponding item in this release.
            if "item_type:" + item_type in g.nodes:
                g.edge(key, "ESSENCE_FOR_TYPE", "item_type:" + item_type, {"modId": mod}, source)
            if "mod:" + mod in g.nodes:
                g.edge(key, "ESSENCE_MOD", "mod:" + mod, {"itemType": item_type}, source)


def _emotions(g, rows):
    source = "Data/LiquidEmotions.lua"
    families = {}
    for code, row in rows.items():
        key = "liquid_emotion:" + code
        g.node(key, "liquid_emotion", row["name"], {**row, "baseTypeId": code}, source)
        if "currency:" + code in g.nodes:
            g.edge("currency:" + code, "CRAFT_DATA", key, source=source)
        # Tree recipes store the emotion itself. They do not specify a particular
        # currency variant (e.g. Ancient versus ordinary).
        _, separator, family = row["name"].rpartition("Liquid ")
        if separator and family:
            if family not in families:
                families[family] = "emotion:" + family
                g.node(families[family], "emotion", family, source=source)
            g.edge(key, "EMOTION_FAMILY", families[family], source=source)
        for colour, slots in row["mods"].items():
            base = "base:" + ("Time-Lost " if row["radiusJewel"] else "") + colour
            for slot, mod in slots.items():
                if base in g.nodes:
                    g.edge(key, "EMOTION_FOR_JEWEL", base, {"slot": slot, "modId": mod}, source)
                if "mod:Jewel:" + mod in g.nodes:
                    g.edge(key, "EMOTION_MOD", "mod:Jewel:" + mod,
                           {"colour": colour, "radiusJewel": row["radiusJewel"], "slot": slot}, source)
    for key, node in g.nodes.items():
        if node.kind == "passive":
            recipe = json.loads(node.props).get("recipe", [])
            if recipe and all(name in families for name in recipe):
                for name, count in Counter(recipe).items():
                    g.edge(key, "ANOINT_REQUIRES", families[name], {"count": count}, node.source)


def _verisium(g, recipes):
    source = "Data/VerisiumCrafts.lua"
    by_name = defaultdict(list)
    by_id = {}
    for key, node in g.nodes.items():
        if node.kind in ("currency", "base"):
            by_name[node.name].append(key)
            code = json.loads(node.props).get("baseTypeId")
            if code:
                by_id[code] = key
    # Older base tables only provide names. Do not equate multiple distinct
    # outcome IDs with a single similarly named base in that case.
    ids_by_name = defaultdict(set)
    for outcomes in recipes.values():
        for outcome in outcomes:
            ids_by_name[outcome["name"]].add(outcome["baseTypeId"])
    for name, outcomes in recipes.items():
        key = "verisium_recipe:" + name
        g.node(key, "verisium_recipe", name, {"outcomes": outcomes}, source)
        if len(by_name[name]) == 1:
            g.edge(by_name[name][0], "HAS_VERISIUM_RECIPE", key, source=source)
        for outcome in outcomes:
            code, label = outcome["baseTypeId"], outcome["name"]
            dest = by_id.get(code)
            if not dest and len(ids_by_name[label]) == len(by_name[label]) == 1:
                candidate = by_name[label][0]
                if not json.loads(g.nodes[candidate].props).get("baseTypeId"):
                    dest = candidate
            if dest:
                g.edge(key, "VERISIUM_OUTCOME", dest, {"baseTypeId": code}, source)


def import_craft(g, data: Path, lua):
    """Run after items and tree. The currency directory can include legacy entries."""
    def read(name):
        return plain(_load(lua, data / name))

    for code, name in read("CurrencyNames.lua").items():
        g.node("currency:" + code, "currency", name, {"baseTypeId": code}, "Data/CurrencyNames.lua")
    _essences(g, read("Essence.lua"))
    _emotions(g, read("LiquidEmotions.lua"))
    _verisium(g, read("VerisiumCrafts.lua"))


def spawn_weight(mod, tags):
    """Same first-match precedence as ItemClass:GetModSpawnWeight, base tags only."""
    for tag, value in zip(mod["weightKey"], mod["weightVal"], strict=True):
        if tags.get(tag):
            for other, multiplier in zip(mod.get("weightMultiplierKey", ()),
                                         mod.get("weightMultiplierVal", ()), strict=True):
                if tags.get(other):
                    return tag, value * multiplier / 100
            return tag, value
    return None, 0


def craft_pool(db, sid, base_id, level, exclude=()):
    if type(level) is not int or not 1 <= level <= 100 or len(exclude) > 12:
        raise ValueError("Invalid craft parameters")
    row = db.execute("SELECT props FROM nodes WHERE sid=? AND id=? AND kind='base'",
                     (sid, base_id)).fetchone()
    if not row:
        raise LookupError("Unknown base")
    base = json.loads(row[0])
    game_pool = db.execute("SELECT dst FROM edges WHERE sid=? AND src=? AND rel='HAS_CRAFT_POOL'",
                           (sid, "game_base:" + base.get("baseTypeId",""))).fetchone()
    members = {}
    if game_pool:
        for key,rel,raw in db.execute("SELECT dst,rel,props FROM edges WHERE sid=? AND src=?",
                                      (sid,game_pool[0])):
            if rel in ("POOL_MEMBER","CONDITIONAL_MEMBER"):
                members[key.removeprefix("game_mod:")] = {"conditional": rel=="CONDITIONAL_MEMBER",
                                                           **json.loads(raw)}
    pool = {"Jewel": "Jewel", "Charm": "Charm", "Flask": "Flask",
            "Prospero's Coin": "AssassinCoin"}.get(base["type"], "Item")
    rows = db.execute("SELECT id,name,props FROM nodes WHERE sid=? AND kind='mod' "
                      "AND source=? ORDER BY name,id", (sid, f"Data/Mod{pool}.lua"))
    candidates, future = [], []
    for key, name, raw in rows:
        mod = json.loads(raw)
        if mod.get("group") in exclude:
            continue
        tag, weight = spawn_weight(mod, base["tags"])
        if weight > 0:
            required = mod.get("level", 0)
            if required > 100:
                continue
            bucket = candidates if required <= level else future
            bucket.append({"id": key, "name": name, "tag": tag, "weight": weight,
                           "type": mod["type"], "group": mod.get("group"), "level": required,
                           "affix": mod.get("affix"), "lines": mod.get("lines", []),
                           "external": members.get(mod["modId"])})
    return {"level": level, "pool": pool, "mods": candidates, "hidden": bool(base.get("hidden")),
            "future": sorted(future, key=lambda row: row["level"]), "source": f"Data/Mod{pool}.lua",
            "gamePool": game_pool[0] if game_pool else None}
