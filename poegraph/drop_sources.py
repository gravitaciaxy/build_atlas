"""Read acquisition evidence for exactly one graph observation, without live lookups."""

import json
import re
from functools import lru_cache
from urllib.parse import quote

from .store import REPO, ROOT


_DROP = re.compile(r"Drops from unique\{([^{}]+)\}(?: in normal\{([^{}]+)\})?")
_VARIANT = re.compile(r"\{variant:([1-9]\d*(?:,[1-9]\d*)*)\}")


@lru_cache(maxsize=1)
def _observations():
    path = ROOT / "data/wiki-drops-1.0.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _wiki(row, bases):
    observations = _observations()
    if row["patch"] != observations.get("patch") or row["revision"] != observations.get("pobRevision"):
        return None
    entry = observations["items"].get(row["id"])
    if not entry or row["name"] != entry["name"]:
        return None
    # A renamed, ambiguous or legacy-only base cannot inherit the observation.
    definite = [b for b in bases if b["condition"] in (None, "Current") and b["name"] == entry["base"]]
    if len(definite) != 1:
        return None
    return {
        "url": f"https://www.poe2wiki.net/w/index.php?oldid={entry['revision']}",
        "observedUtc": observations["observedUtc"], "revisedUtc": entry["revisedUtc"],
        "base": entry["base"], "restricted": entry.get("restricted"), "dropLevel": entry.get("dropLevel"),
        "method": entry.get("method"), "source": entry.get("source"), "area": entry.get("area"),
        "inputs": list(entry.get("inputs", ())),
    }


def _url(revision, source):
    if source.startswith(("https://raw.githubusercontent.com/repoe-fork/poe2/", "https://poe2db.tw/us/")):
        return source
    if source.startswith("Data/") and re.fullmatch(r"[a-f0-9]{40}", revision):
        return f"{REPO}/blob/{revision}/src/{quote(source)}"
    return None


def _level(value):
    return value if type(value) is int and value > 0 else None


def _base(db, sid, revision, row, condition=None):
    """Only attach RePoE fields by the exact item metadata ID, never by label."""
    data = json.loads(row["props"])
    source = _url(revision, row["source"])
    external, external_url = {}, None
    if row["kind"] == "game_base":
        external, external_url = data, source
    elif data.get("baseTypeId"):
        match = db.execute("""
            SELECT n.props, n.source FROM edges e
            JOIN nodes n ON n.sid=e.sid AND n.id=e.dst
            WHERE e.sid=? AND e.src=? AND e.rel='BASE_IDENTITY'
              AND e.dst=? AND n.kind='game_base'
        """, (sid, row["id"], "game_base:" + data["baseTypeId"])).fetchone()
        if match:
            candidate = json.loads(match["props"])
            if candidate.get("baseTypeId") == data["baseTypeId"]:
                external, external_url = candidate, _url(revision, match["source"])
    required = _level(data.get("req", {}).get("level"))
    external_required = _level((external.get("requirements") or {}).get("level"))
    return {
        "id": row["id"], "name": row["name"], "condition": condition,
        "requiredLevel": required or external_required, "dropLevel": _level(external.get("drop_level")),
        "releaseState": external.get("release_state"), "hidden": bool(data.get("hidden")),
        "url": external_url or source, "requiredLevelUrl": source if required else external_url,
    }


def _variants(relation, edge, labels):
    if relation == "VARIANT_BASE_MATCH":
        return edge.get("variants") or []
    raw = edge.get("condition", "")
    match = _VARIANT.fullmatch(raw)
    if match:
        indexes = [int(x) for x in match[1].split(",")]
        if all(i <= len(labels) for i in indexes):
            return [labels[i - 1] for i in indexes]
    return [raw] if raw else []


def _unique_bases(db, sid, revision, key, props):
    # POSSIBLE_BASE and UNIQUE_LABEL are deliberately excluded. A collision
    # such as Two-Stone Ring can only be resolved by additional evidence.
    links = db.execute("""
        SELECT b.id, b.kind, b.name, b.props, b.source, e.rel, e.props AS edge
        FROM edges e JOIN nodes b ON b.sid=e.sid AND b.id=e.dst
        WHERE e.sid=? AND e.src=? AND b.kind='base'
          AND e.rel IN ('HAS_BASE','HAS_VARIANT_BASE','VERIFIED_UNIQUE_BASE','VARIANT_BASE_MATCH')
        ORDER BY b.id
    """, (sid, key))
    result, current = [], []
    for row in links:
        edge = json.loads(row["edge"])
        variants = _variants(row["rel"], edge, props.get("variants", []))
        base = _base(db, sid, revision, row, ", ".join(variants) or None)
        if row["rel"] == "VERIFIED_UNIQUE_BASE":
            base["identityUrl"] = _url(revision, edge["uniqueCard"]["source"])
            if not base["requiredLevel"]:
                base["requiredLevel"] = _level(edge["baseCard"]["req"].get("level"))
                base["requiredLevelUrl"] = _url(revision, edge["baseSource"])
        if row["rel"] in ("HAS_BASE", "VERIFIED_UNIQUE_BASE") or "Current" in variants:
            current.append(base)
        result.append(base)
    result.sort(key=lambda b: b not in current)
    return result, current[0] if len(current) == 1 else None


def _transformations(db, sid, revision, key):
    # Direction matters: material -> possible result. Ambiguous source IDs
    # and generic recipe names are insufficient evidence. Use the reverse
    # index even on packaged databases with no SQLite planner statistics.
    rows = db.execute("""
        SELECT b.id, b.name, e.source
        FROM edges e INDEXED BY by_target JOIN nodes b ON b.sid=e.sid AND b.id=e.src
        WHERE e.sid=? AND e.dst=? AND e.rel='CAN_TRANSFORM_TO' AND b.kind='base'
    """, (sid, key))
    return [{"kind": "transformation", "id": r["id"], "name": r["name"], "area": None,
             "condition": "Possible Verisium transformation", "url": _url(revision, r["source"])}
            for r in sorted(rows, key=lambda row: row["id"])]


def drop_sources(db, sid, key):
    """Return a JSON-ready item card, or None for other types of node.

    A released base is not proof of a world drop. In particular its drop
    level is never inherited by a unique, even when both names are exact.
    """
    row = db.execute("""
        SELECT n.id, n.name, n.kind, n.props, n.source, s.revision, s.patch
        FROM nodes n JOIN snapshots s ON s.sid=n.sid
        WHERE n.sid=? AND n.id=? AND n.kind IN ('unique','base','game_base')
    """, (sid, key)).fetchone()
    if not row:
        return None
    revision = row["revision"]
    url = _url(revision, row["source"])
    result = {"status": "unknown", "sources": [], "leagues": [], "url": url, "wiki": None}
    if row["kind"] != "unique":
        base = _base(db, sid, revision, row)
        result.update(requiredLevel=base["requiredLevel"], requiredLevelUrl=base["requiredLevelUrl"],
                      dropLevel=base["dropLevel"], bases=[base],
                      sources=_transformations(db, sid, revision, key))
    else:
        props = json.loads(row["props"])
        bases, current = _unique_bases(db, sid, revision, key, props)
        explicit = _level(props.get("level"))
        result.update(bases=bases, wiki=_wiki(row, bases),
                      requiredLevel=explicit or (current and current["requiredLevel"]),
                      requiredLevelUrl=url if explicit else (current and current["requiredLevelUrl"]),
                      dropLevel=None)
        for line in props["lines"]:
            if line.startswith("League: "):
                result["leagues"].append(line[8:])
            elif line == "Source: No longer obtainable":
                result["status"] = "unobtainable"
            elif line.startswith("Source: "):
                match = _DROP.fullmatch(line[8:])
                if match:
                    result["sources"].append({"kind": "drop", "name": match[1], "area": match[2],
                                              "condition": None, "url": url})
            elif match := re.fullmatch(r"Drop Level:?\s+([1-9]\d*)", line):
                result["dropLevel"] = int(match[1])
    if result["sources"] and result["status"] == "unknown":
        result["status"] = "documented"
    return result
