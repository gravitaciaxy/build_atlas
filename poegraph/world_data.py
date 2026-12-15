"""PoE2 1.0.0.4 world records, kept separate from PoB world names and travel advice."""
from collections import Counter, defaultdict
import gzip
import hashlib
import json

from .store import ROOT


REVISION = "70f3cab9de23ffec9f1f514741074f02380405ab"
SOURCE = f"https://raw.githubusercontent.com/repoe-fork/poe2/{REVISION}/data/world_areas.json"
SHA256 = "d7060fae357002a015c9fb1699d68d84bb653503e0f3ec8ca52ec29485599f0e"
ARCHIVE = ROOT / "data/world-data-1.0.0.4.json.gz"
# The export includes a sentinel, editor/test scenes and [DNT]/[DNT-UNUSED] rows.
# Keep these in the source archive, never infer playable areas from them.
EXCLUDED = frozenset({
    "NULL", "BlackTest", "Programming", "Programming_Lite", "Design", "Design_Lite",
    "DomesFilming", "HideoutBeast", "Delirium_VastiriOutskirts", "G4_ship",
    "G4_6", "G4_12", "G5_3_2", "G6_7",
})


def records(raw=None):
    if raw is None:
        raw = gzip.decompress(ARCHIVE.read_bytes())
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError("Unexpected RePoE PoE2 world_areas.json revision")
    source = json.loads(raw)
    if len(source) != 558 or not EXCLUDED <= source.keys() or any(
            row["id"] != key for key, row in source.items()):
        raise ValueError("Unexpected area identity in world_areas.json")
    return {key: row for key, row in source.items() if key not in EXCLUDED}


def _monster(g, code):
    if not code.startswith("Metadata/Monsters/"):
        raise ValueError("Invalid monster variety ID")
    key = "monster_variety:" + code
    # Use the technical suffix unless the complete ID exists in PoB's spectres.
    # Do not promote a shared name or a single boss slot to an identity.
    spectre = "spectre:" + code
    known = spectre in g.nodes and g.nodes[spectre].kind == "spectre"
    name = g.nodes[spectre].name if known else code.rsplit("/", 1)[-1]
    g.node(key, "monster_variety", name, {"id": code, "nameSource": "spectre" if known else "id"}, SOURCE)
    if known:
        g.edge(spectre, "VARIETY_IDENTITY", key, source=SOURCE)
    return key


def _pack(g, row):
    key = "monster_pack:" + row["id"]
    g.node(key, "monster_pack", row["id"], row, SOURCE)
    for slot, member in row["monsters"].items():
        target = _monster(g, member["monster_variety"])
        g.edge(key, "PACK_MEMBER", target, {"slot": slot, "weight": member["weight"],
                                          "flag": member["flag"]}, SOURCE)
    for code, extra in (row["additional_monsters"] or {}).items():
        g.edge(key, "PACK_EXTRA", _monster(g, code), extra, SOURCE)
    for code, count in Counter(row["boss_monsters"]).items():
        g.edge(key, "PACK_LEADER", _monster(g, code), {"references": count}, SOURCE)
    return key


def import_world_data(g):
    """Run after the current world, spectres, campaign routes and monster levels."""
    areas = records()
    candidates = defaultdict(list)
    for code, row in sorted(areas.items()):
        key = "world_record:" + code
        packs = row["packs"] or []
        props = {k: v for k, v in row.items() if k != "packs"}
        props.update(packIds=[p["id"] for p in packs], export="1.0.0.4",
                     unresolvedConnections=sorted(set(row["connections"]) - areas.keys()))
        g.node(key, "world_record", row["name"] or code, props, SOURCE)
        level = "monster_level:" + str(row["area_level"])
        if level in g.nodes:
            g.edge(key, "AREA_LEVEL", level, source=SOURCE)
        for dest, count in Counter(row["connections"]).items():
            if dest in areas:
                g.edge(key, "CONNECTS_AREA", "world_record:" + dest, {"references": count}, SOURCE)
        if town := row["parent_town"]:
            if town not in areas or not areas[town]["is_town"]:
                raise ValueError(f"Unknown parent town {town}")
            g.edge(key, "PARENT_TOWN", "world_record:" + town, source=SOURCE)
        for pack in packs:
            g.edge(key, "HAS_MONSTER_PACK", _pack(g, pack), source=SOURCE)
        bosses = Counter(row["bosses"])
        for boss, count in bosses.items():
            status = "npc_reference" if "/NPC/" in boss else "listed"
            g.edge(key, "AREA_BOSS_ID", _monster(g, boss),
                   {"references": count, "status": status}, SOURCE)
        area = "world_area:" + code
        if area not in g.nodes:
            continue
        pob = json.loads(g.nodes[area].props)
        agrees = {"nameAgrees": pob["baseName"] == row["name"],
                  "actAgrees": pob["act"] == row["act"],
                  "levelAgrees": pob["level"] == row["area_level"]}
        g.edge(area, "AREA_IDENTITY", key, agrees, SOURCE)
        names = set(pob.get("bossVarieties", ()))
        if all(agrees.values()) and len(bosses) == len(names) == 1:
            boss, = bosses
            name, = names
            if "/NPC/" not in boss and "boss_name:" + name in g.nodes:
                candidates[boss].append((name, code))

    # Each candidate needs only one distinct ID and one name per area, with no
    # contradictory singletons in other areas. Boss phases are never paired by order.
    for boss, matches in candidates.items():
        names = {name for name, _ in matches}
        if len(names) == 1:
            g.edge("boss_name:" + matches[0][0], "BOSS_ID_CANDIDATE", "monster_variety:" + boss,
                   {"by": "single_name_and_id", "areas": sorted(code for _, code in matches)}, SOURCE)

    route = "route:6-The Ziggurat Refuge"
    if route in g.nodes:
        destinations = [k for k, r in areas.items() if r["name"] == g.nodes[route].name]
        if destinations == ["G_Endgame_Town"] and areas[destinations[0]]["is_town"]:
            g.edge(route, "ROUTE_AREA_CANDIDATE", "world_record:G_Endgame_Town",
                   {"by": "unique_name", "routeAct": 6, "worldAct": areas[destinations[0]]["act"]}, SOURCE)
