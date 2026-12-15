"""Dated 0.1 areas and monster IDs for the snapshot predating WorldAreas.lua.

The two sources have different schemas. Use only ID, name, act, level, town and
waypoint from LocalIdentity's area dump. Some of its links contain row numbers
instead of IDs. All links and packs come from the February RePoE export.
"""
from collections import Counter
import gzip
from hashlib import sha256
import json

from .store import ROOT, encode


_LOCAL = "https://raw.githubusercontent.com/LocalIdentity/poe2-data/6a49dbd72e745d338958525c4c570b4891719c72/data/"
AREAS = _LOCAL + "worldareas.json"
VARIETIES = _LOCAL + "monstervarieties.json"
WORLD = "https://raw.githubusercontent.com/repoe-fork/poe2/a67420a846adfb950d96e7c384e38b874eeb8e61/world_areas.json"
SOURCES = {
    AREAS: "9a2e68a8107385ae50cc9d2dfcc34546e6e1734bbe8e98b2b1fcd302561d5bbb",
    VARIETIES: "84086b176e0761c3338f1470383166584436a5b3f4f19e13bc0091ea15c80523",
    WORLD: "119e0d90e837af52d4cac0ae772ad8f83c736c9a827347ed2b77e5c2c6d0cb67",
}
ARCHIVE = ROOT / "data/world-data-0.1.json.gz"
SHA256 = "5fb1fb278e75dfa08eeb9037c50a0fce96f580c4b1467d20e7297611ce11be69"

# Keep these in the archive only. No level, test/filming/prototype, cinematic
# or explicitly marked DNT. The other IDs are records, not guarantees of access.
EXCLUDED = frozenset({
    "NULL", "CharacterSelect", "PersonalHideout", "GuildHideout__", "VFXTest", "G_login",
    "G1_WorldMap", "G2_WorldMap", "G3_WorldMap", "TN_WorldMap", "AncestralTrialTest",
    "AssetShowcase", "BlackTest", "BlacksmithShowcase", "DGRMulti", "Delirium_VastiriOutskirts",
    "Design", "Design_Lite", "DoodadTest", "ExpeditionSubArea_Precursor", "G2_1_cinematic",
    "G2_7_arena_cinematic", "KaruiShowcase", "MaterialsTest", "Programming", "Programming_Lite",
    "PrototypeProcession", "TGRMulti", "TerrainInstanceTest1", "TerrainInstanceTest2", "kitavafilming",
})


def _members(pack):
    for code, props in pack["monsters"].items():
        yield code, "PACK_MEMBER", props
    for code, props in (pack["additional_monsters"] or {}).items():
        yield code, "PACK_EXTRA", props
    for code, count in Counter(pack["boss_monsters"]).items():
        yield code, "PACK_LEADER", {"references": count}


def normalize(raw):
    """Rebuild the small offline archive from three independently pinned blobs."""
    for url, checksum in SOURCES.items():
        if sha256(raw[url]).hexdigest() != checksum:
            raise ValueError(f"Unexpected historical export: {url}")
    world = json.loads(raw[WORLD])
    areas = {r["Id"]: dict(name=r["Name"], act=r["Act"], level=r["AreaLevel"],
                           hasWaypoint=r["HasWaypoint"], isTown=r["IsTown"])
             for r in json.loads(raw[AREAS])}
    names = {r["Id"]: r["Name"] for r in json.loads(raw[VARIETIES])}
    if (len(world), len(areas), len(names)) != (385, 386, 1873) or not EXCLUDED <= world.keys():
        raise ValueError("Unexpected 0.1 area or variety identities")
    ids = set()
    for code, row in world.items():
        if code != row["id"] or areas.get(code) != dict(
                name=row["name"], act=row["act"], level=row["area_level"],
                hasWaypoint=row["has_waypoint"], isTown=row["is_town"]):
            raise ValueError(f"Inconsistent 0.1 area: {code}")
        ids.update(row["bosses"])
        for pack in row["packs"] or []:
            ids.update(mid for mid, _, _ in _members(pack))
    # Keep every RePoE row, but only the relevant fields in the other two files.
    return encode(dict(world=world, areas=areas, names={k: names[k] for k in ids})).encode()


def records(raw=None):
    if raw is None:
        raw = gzip.decompress(ARCHIVE.read_bytes())
    if sha256(raw).hexdigest() != SHA256:
        raise ValueError("Unexpected normalized world data for 0.1")
    return json.loads(raw)


def _listed(names, code):
    return "/NPC/" not in code and names[code] and "[DNT" not in names[code]


def _variety(g, names, code):
    key = "monster_variety:" + code
    g.node(key, "monster_variety", names[code], {"id": code, "nameSource": "0.1.1"}, VARIETIES)
    return key


def _links(g, record, row, names):
    """Area bosses and pack leaders are different roles even for a shared ID."""
    bosses, monsters = set(), set()
    for code, count in Counter(row["bosses"]).items():
        status = "listed" if _listed(names, code) else "npc_reference"
        g.edge(record, "AREA_BOSS_ID", _variety(g, names, code),
               {"references": count, "status": status}, WORLD)
        if status == "listed":
            bosses.add(names[code])
    for pack in row["packs"] or []:
        key = "monster_pack:" + pack["id"]
        g.node(key, "monster_pack", pack["id"], pack, WORLD)
        g.edge(record, "HAS_MONSTER_PACK", key, source=WORLD)
        for code, rel, props in _members(pack):
            g.edge(key, rel, _variety(g, names, code), props, WORLD)
            if _listed(names, code):
                monsters.add(names[code])
    return sorted(bosses), sorted(monsters)


def import_archive_world_01(g):
    """Use only for 0.1, after import_archive_world supplied the level tables."""
    if any(n.kind in ("world_area", "world_record") for n in g.nodes.values()):
        raise ValueError("Cannot combine the 0.1 archive with an existing area table")
    data = records()
    areas = {k: v for k, v in data["world"].items() if k not in EXCLUDED}
    for code, row in sorted(areas.items()):
        area = "world_area:" + code
        record = "world_record:" + code
        fields = data["areas"][code]
        level = "monster_level:" + str(fields["level"])
        if level not in g.nodes:
            raise ValueError(f"Missing historical monster levels: {level}")
        props = {k: v for k, v in row.items() if k != "packs"}
        props.update(packIds=[p["id"] for p in row["packs"] or []],
                     packListAvailable=row["packs"] is not None, export="2025-02-08")
        g.node(record, "world_record", row["name"], props, WORLD)
        for dst, count in Counter(row["connections"]).items():
            if dst not in areas:
                raise ValueError(f"Unknown 0.1 connection: {dst}")
            g.edge(record, "CONNECTS_AREA", "world_record:" + dst, {"references": count}, WORLD)
        if town := row["parent_town"]:
            if not areas[town]["is_town"]:
                raise ValueError(f"Invalid 0.1 parent town: {town}")
            g.edge(record, "PARENT_TOWN", "world_record:" + town, source=WORLD)
        bosses, monsters = _links(g, record, row, data["names"])
        detail = dict(fields, id=code, baseName=fields["name"], tags=row["tags"],
                      bossVarieties=bosses, packListAvailable=props["packListAvailable"],
                      export="0.1.1", listsSource=WORLD, namesSource=VARIETIES)
        if row["packs"] is not None:
            detail["monsterVarieties"] = monsters
        g.node(area, "world_area", fields["name"], detail, AREAS)
        g.edge(area, "AREA_IDENTITY", record, dict(nameAgrees=fields["name"] == row["name"],
               actAgrees=fields["act"] == row["act"], levelAgrees=fields["level"] == row["area_level"]), WORLD)
        g.edge(area, "AREA_LEVEL", level, source=AREAS)
        g.edge(record, "AREA_LEVEL", level, source=WORLD)
        for kind, labels, rel, source in (("area_tag", row["tags"], "HAS_AREA_TAG", WORLD),
                                          ("boss_name", bosses, "LISTS_BOSS", VARIETIES),
                                          ("monster_name", monsters, "LISTS_MONSTER", VARIETIES)):
            for name in labels:
                key = kind + ":" + name
                g.node(key, kind, name, source=source)
                g.edge(area, rel, key, source=WORLD)
