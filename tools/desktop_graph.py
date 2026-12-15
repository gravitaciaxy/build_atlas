"""Publish the visible Build Atlas releases as a single portable SQLite file."""
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from poegraph.history import releases
from poegraph.store import _SCHEMA, connect


def export_graph(source: Path, destination: Path) -> Path:
    """Keep release IDs and activation order, omitting superseded imports and private tables."""
    if source.resolve() == destination.resolve() or (destination.exists() and source.samefile(destination)):
        raise ValueError("The export must be separate from the source database")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        staged = Path(temp).resolve() / "graph.sqlite3"
        # A fresh schema also avoids copying free pages or any local SQL extensions.
        with closing(sqlite3.connect(staged)) as output:
            output.execute("PRAGMA journal_mode=DELETE")
            output.executescript(_SCHEMA)

        with closing(connect(source, readonly=True)) as db, db:
            db.execute("ATTACH DATABASE ? AS package", (staged.as_uri() + "?mode=rw",))
            db.execute("PRAGMA package.cache_size=-65536")
            # Keep one read snapshot, including activation selection, during a live rebuild.
            db.execute("BEGIN")
            versions = releases(db)
            if not versions:
                raise ValueError("Build the graph before exporting it")
            for version in versions:
                sid = (version["sid"],)
                db.execute("""
                    INSERT INTO package.snapshots
                    SELECT sid,patch,pob,revision,digest,observed_utc FROM main.snapshots WHERE sid=?
                """, sid)
                db.execute("""
                    INSERT INTO package.activations
                    SELECT event,sid,activated_utc FROM main.activations WHERE sid=? ORDER BY event DESC LIMIT 1
                """, sid)
                nodes = db.execute("""
                    INSERT INTO package.nodes
                    SELECT sid,id,kind,name,props,source FROM main.nodes WHERE sid=?
                """, sid)
                if not nodes.rowcount:
                    raise ValueError(f"Empty graph for snapshot {sid[0]}")
                db.execute("""
                    INSERT INTO package.edges
                    SELECT sid,src,rel,dst,props,source FROM main.edges WHERE sid=?
                """, sid)

        # Validate using the same read-only connection as the distributed server.
        with closing(connect(staged, readonly=True)) as output:
            if (releases(output) != versions
                    or output.execute("PRAGMA journal_mode").fetchone()[0] != "delete"
                    or output.execute("PRAGMA quick_check").fetchone()[0] != "ok"):
                raise ValueError("The exported graph failed validation")
        # Never pair the new database with journal files from another installation.
        if any(Path(str(destination) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
            raise ValueError("The export destination has SQLite journal files")
        staged.replace(destination)
    return destination
