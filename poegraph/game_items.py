"""Exact cross-references into a pinned game data export, including non-playable records."""
from collections import defaultdict
import gzip
import hashlib
import json
import unicodedata
from math import isclose

from .store import ROOT, encode

REVISION = "70f3cab9de23ffec9f1f514741074f02380405ab"
BASE = "https://raw.githubusercontent.com/repoe-fork/poe2/" + REVISION + "/data/"
VERSION = "1.0.0.4"
ARCHIVE = ROOT / "data" / "repoe-items"
# Git blob OIDs as returned by the repository tree of Export 1.0.0.4.
BLOBS = {
    "mods": "86562fdafc2c4610a18d98915d426d03f7602b89",
    "mods_by_base": "986586371f92dddc07dbe3ca762920e779af5f01",
    "base_items": "8c516d7022b14a07f1bd6d44e5cb6fe69d26497e",
    "uniques": "0e69f0fd868e7f721f0cee349c4baa9f2ab45966",
    "default_monster_stats": "31fdfd58dd7adb207aad6a8c92a1c1db7982b113",
    "augments": "9a0945e2247c41c3d7cd2d21b2217b33c9159aef",
}


def checked(name, raw):
    if hashlib.sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest() != BLOBS[name]:
        raise ValueError(f"Unexpected RePoE blob {name}")
    return json.loads(raw)


def load(name):
    with gzip.open(ARCHIVE / f"{name}.json.gz", "rb") as file:
        return checked(name,file.read())


def _stat(g, row, source):
    key = "stat:" + row["id"]
    if key not in g.nodes:
        g.node(key, "stat", row["id"], source=source)
    return key


def _mods(g, mods):
    source = BASE + "mods.json"
    for code, row in mods.items():
        key = "game_mod:" + code
        g.node(key,"game_mod",code,{"externalVersion":VERSION,**row},source)
        for i, stat in enumerate(row["stats"],1):
            g.edge(key,"ROLLS_STAT",_stat(g,stat,source),
                   {"position":i,"min":stat["min"],"max":stat["max"]},source)
        for effect in row["grants_effects"]:
            target = "external_effect:" + effect["granted_effect_id"]
            if target in g.nodes:
                g.edge(key,"MOD_GRANTS_EFFECT",target,{"level":effect["level"]},source)
        for gem in row["grants_skill_gems"]:
            if "external_gem:"+gem in g.nodes:
                g.edge(key,"MOD_GRANTS_GEM","external_gem:"+gem,source=source)
    for key, node in list(g.nodes.items()):
        if node.kind == "mod":
            props = json.loads(node.props)
            code = props["modId"]
            if code in mods:
                level = props.get("level")
                g.edge(key,"MOD_IDENTITY","game_mod:"+code,dict(
                    pobLevel=level,externalLevel=mods[code]["required_level"],
                    levelAgrees=level==mods[code]["required_level"]),source)
        elif node.kind == "essence":
            for item, code in json.loads(node.props)["mods"].items():
                if code in mods:
                    g.edge(key,"ESSENCE_GAME_MOD","game_mod:"+code,{"itemType":item},source)


def _bases(g, bases):
    source = BASE + "base_items.json"
    for code, row in bases.items():
        key = "game_base:" + code
        # The raw table includes hidden, legacy and unnamed records.
        props = {k:v for k,v in row.items() if v is not None}
        props["properties"] = {k:v for k,v in row["properties"].items() if v is not None}
        g.node(key,"game_base",row["name"] or code,{"externalVersion":VERSION,"baseTypeId":code,**props},source)
        for i, mod in enumerate(row["implicits"],1):
            g.edge(key,"IMPLICIT_MOD","game_mod:"+mod,{"position":i},source)
    for key, n in list(g.nodes.items()):
        if n.kind in ("base","currency"):
            code = json.loads(n.props).get("baseTypeId")
            if code in bases:
                g.edge(key,"BASE_IDENTITY","game_base:"+code,{"nameAgrees":n.name==bases[code]["name"]},source)
        if n.kind=="verisium_recipe":
            for i, row in enumerate(json.loads(n.props)["outcomes"],1):
                code = row["baseTypeId"]
                if code in bases:
                    g.edge(key,"RECIPE_GAME_OUTCOME","game_base:"+code,{"position":i,
                           "nameAgrees":row["name"]==bases[code]["name"]},source)


def _pools(g):
    source = BASE + "mods_by_base.json"
    for category, groups in load("mods_by_base").items():
        for tags, group in groups.items():
            code = hashlib.sha256(encode([category,tags]).encode()).hexdigest()[:20]
            key = "game_pool:" + code
            g.node(key,"game_pool",category or tags or code,
                   {"category":category,"tags":tags.split(","),"externalVersion":VERSION},source)
            for base in group["bases"]:
                g.edge("game_base:"+base,"HAS_CRAFT_POOL",key,source=source)
            for kind, families in group["mods"].items():
                for family, members in families.items():
                    for mod, level in members.items():
                        g.edge(key,"POOL_MEMBER","game_mod:"+mod,
                               dict(type=kind,group=family,level=level),source)
            for mod in group["conditional_mods"] or ():
                g.edge(key,"CONDITIONAL_MEMBER","game_mod:"+mod,source=source)


def _augments(g, bases):
    source = BASE + "augments.json"
    def label(value):
        return "".join(c for c in unicodedata.normalize("NFD", value) if not unicodedata.combining(c))
    runes = defaultdict(list)
    for key, node in g.nodes.items():
        if node.kind == "rune":
            runes[label(node.name)].append(key)
    for code, row in load("augments").items():
        key = "game_augment:" + code
        name = bases[code]["name"]
        g.node(key,"game_augment",name,{"externalVersion":VERSION,**row},source)
        g.edge(key,"AUGMENT_BASE","game_base:"+code,source=source)
        if len(runes[label(name)]) == 1:
            rune, = runes[label(name)]
            g.edge(rune,"AUGMENT_LABEL",key,{"exact":g.nodes[rune].name==name},source)
        for category, info in row["categories"].items():
            for field in ("stats","bonded_stats"):
                for i, stat in enumerate(info.get(field,()),1):
                    g.edge(key,"AUGMENT_STAT",_stat(g,stat,source),dict(category=category,
                           bonded=field=="bonded_stats",local=stat["local"],position=i),source)


def _uniques(g):
    source = BASE + "uniques.json"
    unique = defaultdict(list)
    for key, n in g.nodes.items():
        if n.kind=="unique":
            unique[n.name].append(key)
    for code, row in load("uniques").items():
        key = "game_unique:" + code
        g.node(key,"game_unique",row["name"],{"externalVersion":VERSION,**row},source)
        for other in unique[row["name"]]:
            g.edge(other,"UNIQUE_LABEL",key,source=source)


def _levels(g):
    source = BASE + "default_monster_stats.json"
    columns = dict(accuracy="monsterAccuracyTable",ally_life="monsterAllyLifeTable",
                   armour="monsterArmourTable",evasion="monsterEvasionTable",life="monsterLifeTable",
                   physical_damage="monsterDamageTable")
    for level, row in load("default_monster_stats").items():
        target = "game_level:" + level
        g.node(target,"game_level","Monster · " + level,{"externalVersion":VERSION,**row},source)
        key = "monster_level:" + level
        values = json.loads(g.nodes[key].props)
        diff = [k for k,v in columns.items() if not isclose(row[k],values[v],rel_tol=1e-10)]
        g.edge(key,"LEVEL_CHECK",target,{"checked":sorted(columns),"differences":diff},source)


def import_game_items(g):
    _mods(g,load("mods"))
    bases=load("base_items")
    _bases(g,bases)
    _augments(g,bases)
    _pools(g)
    _uniques(g)
    _levels(g)
