"""Observed changes by node, JSON pointer and incident edge, in release order."""
from collections import defaultdict
from itertools import zip_longest
import json
import re

_ABSENT = object()


def releases(db):
    """Keep the most recently activated import of each distinct PoB revision."""
    rows = db.execute("""
        SELECT s.*,a.activated_utc FROM snapshots s JOIN activations a USING(sid)
        ORDER BY a.event DESC
    """)
    snapshots = {}
    for r in rows:
        snapshots.setdefault((r["patch"], r["revision"]), dict(r))
    def version(s):
        return tuple(map(int, re.findall(r"\d+", s)))
    return sorted(snapshots.values(), key=lambda s: (version(s["patch"]), version(s["pob"]), s["sid"]))


def delta(a, b, path=""):
    """Preserve child presence independently of null/false/zero and JSON types."""
    if isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(a.keys() | b.keys()):
            token = key.replace("~", "~0").replace("/", "~1")
            yield from delta(a.get(key, _ABSENT), b.get(key, _ABSENT), path + "/" + token)
    elif isinstance(a, list) and isinstance(b, list):
        for i, (old, new) in enumerate(zip_longest(a, b, fillvalue=_ABSENT)):
            yield from delta(old, new, f"{path}/{i}")
    elif type(a) is not type(b) or a != b:
        row = {"path": path, "change": "added" if a is _ABSENT else "removed" if b is _ABSENT else "changed"}
        if a is not _ABSENT:
            row["before"] = a
        if b is not _ABSENT:
            row["after"] = b
        yield row


def _identity(db, sid, key, kind, props):
    """Never infer identity solely from similar text."""
    if kind == "passive":
        # Older trees only expose a numeric hash. Reject reused hashes with different names.
        n = db.execute("SELECT id,name FROM nodes WHERE sid=? AND kind='passive' "
                       "AND json_extract(props,'$.skill')=?", (sid, props.get("skill"))).fetchone()
        if n and (n["id"].startswith("passive:hash:") or key.startswith("passive:hash:")):
            if props.get("name") and n["name"] == props["name"]:
                return n["id"], "skill+name"
            return None, "ambiguous"
    if kind == "base" and props.get("baseTypeId"):
        row = db.execute("SELECT id FROM nodes WHERE sid=? AND kind='base' "
                         "AND json_extract(props,'$.baseTypeId')=? LIMIT 2",
                         (sid, props["baseTypeId"])).fetchall()
        if len(row) == 1:
            return row[0]["id"], "baseTypeId"
    return key, "id"


def _edges(db, sid, key):
    data = defaultdict(list)
    for row in db.execute("""
        SELECT 'out', rel, dst, props FROM edges WHERE sid=? AND src=?
        UNION ALL
        SELECT 'in', rel, src, props FROM edges WHERE sid=? AND dst=? AND src<>?
        ORDER BY 1,2,3,4
    """, (sid, key, sid, key, key)):
        direction, rel, other, raw = row
        data[(direction, rel, other)].append(raw)
    return data


def _edge_delta(a, b):
    for key in sorted(a.keys() | b.keys()):
        if a.get(key) == b.get(key):
            continue
        direction, rel, other = key
        old, new = set(a.get(key, [])), set(b.get(key, []))
        # Parallel relationships form a set, never assume that the nth row
        # in one observation represents the nth row in another.
        yield {"direction": direction, "rel": rel, "other": other,
               "before": [json.loads(p) for p in sorted(old-new)],
               "after": [json.loads(p) for p in sorted(new-old)]}


def _pointer(path):
    if not isinstance(path, str) or not path.startswith("/") or re.search(r"~(?![01])", path):
        raise ValueError("Invalid JSON pointer")
    tokens = [part.replace("~1", "/").replace("~0", "~") for part in path[1:].split("/")]
    if tokens[0] not in ("name", "props"):
        raise ValueError("Only node properties and name have a timeline")
    return tokens


def _resolve(value, tokens):
    for token in tokens:
        if isinstance(value, dict) and token in value:
            value = value[token]
        elif (isinstance(value, list) and len(token) < 12 and re.fullmatch(r"0|[1-9][0-9]*", token)
              and int(token) < len(value)):
            value = value[int(token)]
        else:
            return _ABSENT
    return value


def history(db, sid, key, *, compare=None, field=None):
    tokens = _pointer(field) if field is not None else None
    anchor = db.execute("SELECT * FROM nodes WHERE sid=? AND id=?", (sid, key)).fetchone()
    if anchor is None:
        raise LookupError("Unknown observation")
    props, kind = json.loads(anchor["props"]), anchor["kind"]
    versions = releases(db)
    # Also support a historical (non-current) import selected by its sid.
    if not any(s["sid"] == sid for s in versions):
        selected = dict(db.execute("SELECT * FROM snapshots WHERE sid=?", (sid,)).fetchone())
        versions = [selected if (selected["patch"], selected["revision"]) == (s["patch"], s["revision"])
                    else s for s in versions]
    rename = None
    if kind == "base":
        for s in reversed(versions):
            pairs = db.execute("""SELECT p.name, b.id FROM nodes p JOIN edges e ON e.sid=p.sid AND e.src=p.id
                JOIN nodes b ON b.sid=e.sid AND b.id=e.dst
                WHERE p.sid=? AND e.rel='RENAMED_TO' AND (p.name=? OR b.id=?)""",
                               (s["sid"], anchor["name"], key)).fetchall()
            if len(pairs) == 1:
                rename = ("base:" + pairs[0][0], pairs[0][1])
                break
    if compare is not None:
        indexed = {s["sid"]: s for s in versions}
        if len(compare) != 2 or sid not in compare or any(i not in indexed for i in compare):
            raise ValueError("Invalid snapshot selection")
        versions = [indexed[i] for i in compare]
    observations = []
    prev, prev_edges = None, {}
    for s in versions:
        i = s["sid"]
        row = {"sid": i, "patch": s["patch"], "pob": s["pob"], "observed_utc": s["observed_utc"],
               "revision": s["revision"], "status": "unobserved", "fields": [], "edges": []}
        observations.append(row)
        if not db.execute("SELECT 1 FROM nodes WHERE sid=? AND kind=? LIMIT 1", (i, kind)).fetchone():
            continue
        match, by = (key, "id") if i == sid else _identity(db, i, key, kind, props)
        if rename and i != sid and by != "baseTypeId":
            exists = db.execute("SELECT id FROM nodes WHERE sid=? AND id IN (?,?)", (i, *rename)).fetchall()
            if len(exists) == 1:
                match, by = exists[0][0], "RenamedBases_1_0"
            elif len(exists) > 1:
                match, by = None, "ambiguous"
        row["match"] = by
        if match is None:
            row["status"] = "ambiguous"
            prev = None
            continue
        n = db.execute("SELECT name,kind,props,source FROM nodes WHERE sid=? AND id=? AND kind=?",
                       (i, match, kind)).fetchone()
        if not n:
            row["status"] = "absent"
            prev = None
            continue
        value = {"name": n["name"], "props": json.loads(n["props"])}
        row.update(id=match, source=n["source"], name=n["name"], status="present")
        if tokens is not None:
            actual = _resolve(value, tokens)
            if actual is _ABSENT:
                row["status"] = "missingField"
            else:
                row["value"] = actual
            continue
        edges = _edges(db, i, match)
        if prev is not None:
            row["fields"] = list(delta(prev, value))
            row["edges"] = list(_edge_delta(prev_edges, edges))
            row["status"] = "changed" if row["fields"] or row["edges"] else "unchanged"
        prev, prev_edges = value, edges
    return dict(id=key, kind=kind, name=anchor["name"], observations=observations)


def changed_nodes(db, before, after, kind, state, offset=0, search="", *, in_english=False):
    if state not in ("added", "removed", "changed") or not 0 <= offset <= 1000000:
        raise ValueError("Invalid change filter")
    src, dst = (before, after) if state == "removed" else (after, before)
    name = "display_name(a.name)" if in_english and kind in ("route_step", "reward", "baseline") else "a.name"
    rows = db.execute(f"""
        SELECT a.id, a.name, a.kind, a.sid FROM nodes a LEFT JOIN nodes b ON b.sid=? AND a.id=b.id
        WHERE a.sid=? AND a.kind=? AND (instr(lower({name}),lower(?)) OR instr(lower(a.id),lower(?)))
          AND CASE WHEN ?='changed' THEN b.id IS NOT NULL AND
              (a.name<>b.name OR CASE a.kind
              WHEN 'base' THEN json_remove(a.props,'$.baseTypeId')<>json_remove(b.props,'$.baseTypeId')
              WHEN 'mod' THEN json_remove(a.props,'$.statOrder')<>json_remove(b.props,'$.statOrder')
              ELSE a.props<>b.props END)
              ELSE b.id IS NULL END
        ORDER BY a.name COLLATE NOCASE,a.id LIMIT 41 OFFSET ?
    """, (dst, src, kind, search[:120], search[:120], state, offset)).fetchall()
    return {"rows": [dict(row) for row in rows[:40]], "more": len(rows) > 40}
