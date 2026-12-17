"""The map directory and Atlas diagrams, from the active game observation."""
from collections import defaultdict
import json

from .store import ROOT


TREE_STARTS = {
    "generic": "atlas:AtlasGenericStart", "breach": "atlas:AtlasBreachStart",
    "ritual": "atlas:AtlasRitualStart", "delirium": "atlas:AtlasDeliriumStart",
    "expedition": "atlas:AtlasExpeditionStart", "abyss": "atlas:AtlasAbyssStart",
    "temple": "atlas:AtlasIncursionStart_",
}


def atlas_diagram(db, sid):
    row = db.execute("SELECT props FROM nodes WHERE sid=? AND id='catalog:atlas'", (sid,)).fetchone()
    if not row:
        return None
    source = json.loads(row[0])
    layout = json.loads((ROOT / "data/atlas-layout-1.0.json").read_bytes())
    if source.get("sha256") != layout["sha256"]:
        return None
    starts = {r[0] for r in db.execute(
        "SELECT dst FROM edges WHERE sid=? AND src='catalog:atlas' AND rel='STARTS_AT'", (sid,))}
    if starts != set(TREE_STARTS.values()):
        return None
    choices = defaultdict(list)
    for key, props in db.execute("""
            SELECT e.src, n.props FROM edges e JOIN nodes n ON n.sid=e.sid AND n.id=e.dst
            WHERE e.sid=? AND e.src GLOB 'atlas:*' AND e.rel='HAS_OPTION'
                AND n.kind='atlas_option' ORDER BY e.dst""", (sid,)):
        choices[key].append(json.loads(props)["stats"])
    nodes = {}
    for key, name, props in db.execute(
            "SELECT id,name,props FROM nodes WHERE sid=? AND kind='atlas_passive' ORDER BY id", (sid,)):
        p = json.loads(props)
        position = layout["positions"].get(str(p["skill"]))
        if not position:
            return None
        kind = ("start" if key in starts else "keystone" if p.get("isKeystone") else
                "notable" if p.get("isNotable") else "small")
        nodes[key] = dict(name=name, stats=p["stats"], kind=kind, point=position,
                          options=choices[key], links=[])
    # The export stores one record per line between neighbours. Keep both
    # endpoints navigable. Curated recommendations still use atlas_paths.
    for a, b in db.execute("""SELECT src,dst FROM edges WHERE sid=? AND src GLOB 'atlas:*'
                              AND rel='ATLAS_CONNECTION' ORDER BY src,dst""", (sid,)):
        if a not in nodes or b not in nodes:
            return None
        nodes[a]["links"].append(b)
        nodes[b]["links"].append(a)
    if not starts <= nodes.keys() or len(nodes) != len(layout["positions"]):
        return None
    return {"starts": TREE_STARTS, "nodes": nodes, "digest": layout["sha256"], "source": layout["source"]}


def endgame(db, sid):
    maps = []
    for key, name, props in db.execute("""SELECT id,name,props FROM nodes WHERE sid=? AND kind='atlas_map'
                                         ORDER BY name COLLATE NOCASE,id""", (sid,)):
        if "[DNT-UNUSED]" in name:
            continue
        p = json.loads(props)
        # The catalog also contains encounters and quest areas. A listing
        # alone is never evidence of a farmable reward or an unlocked tile.
        stats = p["stats"]
        maps.append({"id": key, "name": name, "bosses": [b["name"] for b in p["bosses"]],
                     "noXP": "Players cannot gain or lose experience" in stats,
                     "quest": "map is quest area [1]" in stats,
                     "powerful": ("map contains powerful map boss [1]" in stats
                                  or "Contains a Powerful Boss Encounter" in stats),
                     "ambush": "Area's inhabitants are lying in ambush" in stats,
                     "noSplinters": "Breach Monsters in Area do not drop Splinters" in stats,
                     "noBossRitual": "map block ritual at boss area [1]" in stats})
    return {"sid": sid, "maps": maps, "diagram": atlas_diagram(db, sid)}
