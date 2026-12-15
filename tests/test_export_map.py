from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from poegraph.store import Graph, connect
from tools.export_map import CSS, JS, JSON, embedded_json, export_map, render, snapshot


class MapExportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / "atlas.sqlite3"
        self.output = self.root / "Карты" / "1.0.html"
        self.template = self.root / "graph-map.html"
        self.html = f"<!doctype html>\n<head>{CSS}</head><body>{JSON}{JS}</body>"
        self.template.write_text(self.html, encoding="utf-8")
        (self.root / "graph-map.css").write_text("body{color:lime}", encoding="utf-8")
        (self.root / "graph-map.js").write_text(
            "const graph = JSON.parse(document.getElementById('atlas-data').textContent);", encoding="utf-8"
        )
        self.label = '☀ Лёд </ScRiPt><script>alert(1)</script><!-- & " \\1'
        with closing(connect(self.db)) as con:
            g = Graph()
            g.node("z", "skill", self.label, {"comment": "SECRET PROPS"}, "private source")
            g.node("a", "base", "Atlas", source="private source")
            g.node("b", "base", "Atlas", source="private source")
            g.edge("z", "grants", "a", {"rank": 2}, "private source")
            g.edge("z", "grants", "a", {"rank": 1}, "private source")
            g.edge("a", "affects", "z", source="private source")
            g.edge("b", "affects", "b", source="private source")
            self.sid = g.save(con, "1.0", "v2", "revision")
            g2 = Graph()
            g2.node("old", "oldKind", "Old", source="older source")
            self.other = g2.save(con, "1.0", "v1", "another", activate=False)
            g2.save(con, "0.5", "v0", "earlier")

    def export(self, sid=None, output=None):
        return export_map(output or self.output, sid, database=self.db, web=self.root)

    def read(self):
        text = self.output.read_text("utf-8")
        body = text.split(JSON.removesuffix("</script>"), 1)[1].split("</script>", 1)[0]
        self.assertNotIn("<", body)
        self.assertNotIn("SECRET PROPS", text)
        self.assertNotIn("private source", text)
        self.assertNotIn("graph-map.css", text)
        self.assertNotIn("graph-map.js", text)
        self.assertEqual(text.lower().count("</script>"), 2)
        self.assertIn("body{color:lime}", text)
        self.assertIn("JSON.parse(document", text)
        return json.loads(body)

    def test_exact_nodes_parallel_edges_activation_and_reproducibility(self):
        self.assertEqual(self.export(), (self.sid, 3, 4))
        first = self.output.read_bytes()
        data = self.read()
        self.assertEqual(set(data), {"sid", "patch", "pob", "digest", "observed_utc",
                                     "kinds", "relations", "nodes", "edges"})
        self.assertEqual(data["sid"], self.sid)
        self.assertEqual(data["kinds"], ["base", "skill"])
        self.assertEqual(data["relations"], ["affects", "grants"])
        self.assertEqual(data["nodes"], [["a", "Atlas", 0], ["b", "Atlas", 0], ["z", self.label, 1]])
        self.assertEqual(data["edges"], [0, 2, 0, 1, 1, 0, 2, 0, 1, 2, 0, 1])
        self.assertEqual(self.export(self.other), (self.other, 1, 0))
        self.assertEqual(self.read()["edges"], [])
        self.export()
        self.assertEqual(self.output.read_bytes(), first)

    def test_stale_id_or_interrupted_write_does_not_destroy_export(self):
        self.export()
        previous = self.output.read_bytes()
        for sid in (999, 0, True, 2**64, "1"):
            with self.subTest(sid=sid), self.assertRaises((ValueError, LookupError)):
                self.export(sid)
        with patch("tools.export_map.os.replace", side_effect=OSError("interrupted")), self.assertRaises(OSError):
            self.export(self.other)
        self.assertEqual(self.output.read_bytes(), previous)
        self.assertEqual(list(self.output.parent.iterdir()), [self.output])

    def test_protect_database_template_and_unrelated_html(self):
        existing = self.root / "notes.html"
        existing.write_text("unrelated", encoding="utf-8")
        for path in (existing, self.template, self.db):
            before = path.read_bytes()
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.export(output=path)
            self.assertEqual(before, path.read_bytes())
        with self.assertRaises(sqlite3.OperationalError):
            export_map(self.output, database=self.root / "absent.db", web=self.root)
        self.assertFalse((self.root / "absent.db").exists())

    def test_reject_ambiguous_template_or_unsafe_inline_script(self):
        for text in (self.html.replace(JS, ""), self.html + JSON):
            self.template.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError):
                render({}, web=self.root)
        self.template.write_text(self.html, encoding="utf-8")
        (self.root / "graph-map.js").write_text("let x='</ScRiPt>'", encoding="utf-8")
        with self.assertRaises(ValueError):
            render({}, web=self.root)

    def test_missing_edge_target_cannot_silently_disappear(self):
        with closing(connect(self.db)) as con:
            con.execute("PRAGMA foreign_keys=OFF")
            con.execute("DELETE FROM nodes WHERE sid=? AND id='z'", (self.sid,))
            with self.assertRaisesRegex(ValueError, "отсутствует узел"):
                snapshot(con, self.sid)
        self.assertEqual(json.loads(embedded_json([self.label])), [self.label])
