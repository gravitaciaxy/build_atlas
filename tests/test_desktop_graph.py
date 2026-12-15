from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from poegraph.history import releases
from poegraph.store import Graph, connect, latest
from tools.desktop_graph import export_graph


class DesktopGraphTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / "исходный граф #1.sqlite3"
        self.destination = self.source.parent / "пакет" / "poe.sqlite3"
        self.db = connect(self.source)
        self.addCleanup(self.db.close)

    def save(self, patch, revision, label):
        graph = Graph()
        graph.node("a", "base", label, source="example")
        graph.node("b", "base", "B", source="example")
        for value in (1, 2):
            graph.edge("a", "TEST", "b", {"weight": value}, "example")
        return graph.save(self.db, patch, revision, revision)

    def test_only_visible_snapshots_and_last_activations(self):
        old = self.save("0.5", "v1", "A")
        current = self.save("1.0", "v3", "B")
        interim = self.save("1.0", "v2", "C")
        self.save("1.0", "v3", "superseded-graph")
        self.assertEqual(self.save("1.0", "v3", "B"), current)
        with self.db:
            self.db.execute("CREATE TABLE private(value)")
            self.db.execute("INSERT INTO private VALUES('private-data')")
        original = list(self.db.iterdump())

        self.assertEqual(export_graph(self.source, self.destination), self.destination)
        self.assertEqual(original, list(self.db.iterdump()))
        with closing(connect(self.destination, readonly=True)) as bundle:
            self.assertEqual(releases(bundle), releases(self.db))
            self.assertEqual(latest(bundle), latest(self.db))
            self.assertEqual([r["sid"] for r in releases(bundle)], [old, interim, current])
            self.assertEqual([tuple(r) for r in bundle.execute("SELECT event,sid FROM activations ORDER BY event")],
                             [(1, old), (3, interim), (5, current)])
            for table, count in (("snapshots", 3), ("nodes", 6), ("edges", 6)):
                self.assertEqual(bundle.execute(f"SELECT count(*) FROM {table}").fetchone()[0], count)
            self.assertEqual({r[0] for r in bundle.execute("SELECT name FROM sqlite_master WHERE type='index'")},
                             {r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='index'")})
            self.assertEqual(bundle.execute("PRAGMA journal_mode").fetchone()[0], "delete")
            self.assertFalse(bundle.execute("PRAGMA foreign_key_check").fetchall())
        self.assertEqual(list(self.destination.parent.iterdir()), [self.destination])
        content = self.destination.read_bytes()
        self.assertNotIn(b"superseded-graph", content)
        self.assertNotIn(b"private-data", content)

    def test_failed_update_keeps_previous_package(self):
        self.save("1.0", "v3", "A")
        export_graph(self.source, self.destination)
        original = self.destination.read_bytes()
        self.db.execute("PRAGMA foreign_keys=OFF")
        with self.db:
            self.db.execute("UPDATE edges SET dst='missing'")
        with self.assertRaises(sqlite3.IntegrityError):
            export_graph(self.source, self.destination)
        self.assertEqual(self.destination.read_bytes(), original)
        self.assertEqual(list(self.destination.parent.iterdir()), [self.destination])

    def test_refuses_source_or_empty_graph(self):
        with self.assertRaises(ValueError):
            export_graph(self.source, self.source)
        with self.assertRaises(ValueError):
            export_graph(self.source, self.destination)
        self.assertFalse(self.destination.exists())

    def test_refuses_leftover_journal(self):
        self.save("1.0", "v3", "A")
        self.destination.parent.mkdir()
        Path(str(self.destination) + "-wal").write_bytes(b"other")
        with self.assertRaises(ValueError):
            export_graph(self.source, self.destination)
        self.assertFalse(self.destination.exists())
