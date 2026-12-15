"""Project only sourced map goals from the same observation as the campaign."""
import json
from collections import defaultdict

from .drop_sources import drop_sources


def _branch(db, sid, ids):
    previous, steps = "atlas:AtlasGenericStart", []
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


def farming(db, sid):
    def nodes(kind):
        return db.execute("SELECT id,name,props FROM nodes WHERE sid=? AND kind=? ORDER BY name COLLATE NOCASE",
                          (sid, kind))

    tiers = sorted((json.loads(r["props"]) for r in nodes("waystone")), key=lambda r: r["tier"])
    if not tiers or tiers[0]["tier"] != 1:
        return None
    goals = {"stones": [], "xp": [], "essences": []}
    bosses = defaultdict(list)
    for row in nodes("atlas_map"):
        p = json.loads(row["props"])
        entry = {"id": row["id"], "name": row["name"]}
        if "map one chest contains waystone [1]" in p["stats"]:
            goals["stones"].append(entry)
        if any("increased Experience gain" in line for line in p["stats"]) and "Monsters drop no items" in p["stats"]:
            goals["xp"].append(entry)
        if any("Rare Monsters trapped in Essences" in line for line in p["stats"]):
            goals["essences"].append(entry)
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
                                "map": maps[0], "url": url, "wikiDate": date})
    return {"tiers": tiers, "goals": goals, "targets": targets,
            "branches": {
                "stones": _branch(db, sid, ["WhiteRogueExilesSmall", "WhiteRogueExilesNotable", "WhiteGenericNotable3_"]),
                "essences": _branch(db, sid, ["WhiteEssencesSmall", "WhiteEssencesNotable"]),
            }}
