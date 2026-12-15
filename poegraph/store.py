"""One immutable graph per observation of a patch. An import never edits earlier facts."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "var" / "poe.sqlite3"
REPO = "https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    sid INTEGER PRIMARY KEY,
    patch TEXT NOT NULL,
    pob TEXT NOT NULL,
    revision TEXT NOT NULL,
    digest TEXT NOT NULL UNIQUE,
    observed_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE TABLE IF NOT EXISTS activations (
    event INTEGER PRIMARY KEY,
    sid INTEGER NOT NULL REFERENCES snapshots,
    activated_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
INSERT INTO activations(sid)
  SELECT sid FROM snapshots s WHERE NOT EXISTS (SELECT 1 FROM activations a WHERE a.sid=s.sid)
  ORDER BY sid;
CREATE TABLE IF NOT EXISTS nodes (
    sid INTEGER NOT NULL REFERENCES snapshots,
    id TEXT NOT NULL,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    props TEXT NOT NULL,
    source TEXT NOT NULL,
    PRIMARY KEY (sid, id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS by_kind ON nodes(sid,kind,name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS by_name ON nodes(sid,name COLLATE NOCASE);
CREATE TABLE IF NOT EXISTS edges (
    sid INTEGER NOT NULL,
    src TEXT NOT NULL,
    rel TEXT NOT NULL,
    dst TEXT NOT NULL,
    props TEXT NOT NULL,
    source TEXT NOT NULL,
    PRIMARY KEY (sid, src, rel, dst, props),
    FOREIGN KEY (sid,src) REFERENCES nodes(sid,id),
    FOREIGN KEY (sid,dst) REFERENCES nodes(sid,id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS by_target ON edges(sid,dst,rel);
"""


def connect(path=DB, *, readonly=False):
    if readonly:
        con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(path, timeout=30)
        # A large import can spill dirty pages before COMMIT. Keep readers on
        # the previous complete snapshot while the writer fills the next one.
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(_SCHEMA)
    con.execute("PRAGMA foreign_keys=ON")
    con.row_factory = sqlite3.Row
    return con


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


class Node(NamedTuple):
    kind: str
    name: str
    props: str
    source: str


class Graph:
    def __init__(self):
        self.nodes: dict[str, Node] = {}
        self.edges: dict[tuple[str, str, str, str], str] = {}

    def node(self, id, kind, name, props=None, source=""):
        if not id or not kind or not name or not source:
            raise ValueError(f"Incomplete node: {id!r}, {name!r}, {source!r}")
        node = Node(kind, name, encode(props or {}), source)
        if self.nodes.setdefault(id, node) != node:
            raise ValueError(f"Conflicting definitions for {id}")

    def edge(self, src, rel, dst, props=None, source=""):
        if not src or not rel or not dst or not source:
            raise ValueError(f"Incomplete edge: {src!r} {rel!r} {dst!r}, {source!r}")
        key = (src, rel, dst, encode(props or {}))
        if self.edges.setdefault(key, source) != source:
            raise ValueError(f"Conflicting sources for {key}")

    def save(self, con, patch, pob, revision, *, activate=True):
        missing = {n for s, _, d, _ in self.edges for n in (s, d) if n not in self.nodes}
        if missing:
            raise ValueError(f"Unresolved graph links: {sorted(missing)[:10]}")
        nodes = sorted(self.nodes.items())
        edges = sorted(self.edges.items())
        checksum = hashlib.sha256(encode([patch, pob, revision]).encode())
        for batch in (nodes, edges):
            for row in batch:
                checksum.update(encode(row).encode())
        digest = checksum.hexdigest()
        with con:
            row = con.execute("SELECT sid FROM snapshots WHERE digest=?", (digest,)).fetchone()
            if row:
                if activate and latest(con, patch)["sid"] != row[0]:
                    con.execute("INSERT INTO activations(sid) VALUES(?)", (row[0],))
                return row[0]
            sid = con.execute(
                "INSERT INTO snapshots(patch,pob,revision,digest) VALUES(?,?,?,?)",
                (patch, pob, revision, digest),
            ).lastrowid
            con.executemany("INSERT INTO nodes VALUES(?,?,?,?,?,?)",
                            ((sid, key, *n) for key, n in nodes))
            con.executemany("INSERT INTO edges VALUES(?,?,?,?,?,?)",
                            ((sid, *key, source) for key, source in edges))
            con.execute("INSERT INTO activations(sid) VALUES(?)", (sid,))
            if not activate:
                # Preserve the current release when adding earlier observations.
                prior = con.execute("SELECT a.sid FROM activations a JOIN snapshots s USING(sid) "
                                    "WHERE s.patch=? AND s.sid<>? ORDER BY event DESC LIMIT 1",
                                    (patch, sid)).fetchone()
                if prior:
                    con.execute("INSERT INTO activations(sid) VALUES(?)", (prior[0],))
        return sid


def latest(con, patch=None):
    row = con.execute(
        "SELECT s.*, a.activated_utc FROM snapshots s JOIN activations a USING(sid) "
        "WHERE (? IS NULL OR patch=?) "
        "ORDER BY CAST(patch AS INTEGER) DESC, "
        "CAST(substr(patch,instr(patch,'.')+1) AS INTEGER) DESC, a.event DESC LIMIT 1",
        (patch, patch),
    ).fetchone()
    if row is None:
        raise LookupError(f"No graph for {patch or 'latest'}")
    return dict(row)


def changes(con, before, after):
    """Compare like identities across revisions, regardless of load order."""
    rows = con.execute("""
        WITH a AS (SELECT * FROM nodes WHERE sid=?),
             b AS (SELECT * FROM nodes WHERE sid=?)
        SELECT b.kind, SUM(a.id IS NULL) AS added,
               SUM(a.id IS NOT NULL AND (a.name<>b.name OR CASE b.kind
                    WHEN 'base' THEN json_remove(a.props,'$.baseTypeId')<>json_remove(b.props,'$.baseTypeId')
                    WHEN 'mod' THEN json_remove(a.props,'$.statOrder')<>json_remove(b.props,'$.statOrder')
                    ELSE a.props<>b.props END)) AS changed,
               0 AS removed FROM b LEFT JOIN a USING(id) GROUP BY b.kind
        UNION ALL
        SELECT a.kind, 0, 0, COUNT(*) FROM a LEFT JOIN b USING(id)
        WHERE b.id IS NULL GROUP BY a.kind
    """, (before, after))
    result = {}
    for kind, added, changed, removed in rows:
        rec = result.setdefault(kind, dict(added=0, changed=0, removed=0))
        rec["added"] += added
        rec["changed"] += changed
        rec["removed"] += removed
    return result
