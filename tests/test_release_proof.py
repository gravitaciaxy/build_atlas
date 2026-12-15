import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from poegraph import __version__
from poegraph.store import Graph, connect
from tools.package_desktop import verified_report


class ProofTests(unittest.TestCase):
    def test_only_complete_results_match_the_exact_input(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("tools.package_desktop.ROOT", root))
        self.enterContext(patch("poegraph.verify.ROOT", root))
        from poegraph.verify import source_digest
        (root / "web").mkdir()
        script = root / "web" / "app.js"
        script.write_bytes(b"ok\r\n")
        db = root / "var" / "graph.sqlite3"
        conn = connect(db)
        try:
            g = Graph()
            g.node("demo", "class", "Example", source="fixture")
            sid = g.save(conn,"1.0","v1","example")
            digest = conn.execute("SELECT digest FROM snapshots WHERE sid=?", (sid,)).fetchone()[0]
        finally:
            conn.close()
        path = root / "var" / "verification.json"
        report = dict(version=__version__, source_sha256=source_digest(), failures=[],
                      tests=dict(run=1, skipped=0, successful=True), lua={"v1":True},
                      observations=[dict(sid=sid,digest=digest)])
        self.assertIsNone(verified_report(db))
        for bad in [dict(lua=None),dict(failures=["failed"]),dict(version="other"),
                    dict(tests=dict(report["tests"],skipped=1)),dict(observations=[])]:
            path.write_text(json.dumps(report | bad),"utf8")
            self.assertIsNone(verified_report(db))
        path.write_text(json.dumps(report),"utf8")
        script.write_bytes(b"ok\n")
        self.assertEqual(verified_report(db),path)
        script.write_bytes(b"changed")
        self.assertIsNone(verified_report(db))
