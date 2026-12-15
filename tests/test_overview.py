"""First start on a fresh SQLite graph, before any planner statistics exist."""
from contextlib import closing
from pathlib import Path
import unittest

from poegraph.server import rewards
from poegraph.store import connect, encode


class FirstOpenTests(unittest.TestCase):
    def test_rewards_only_visit_requested_kinds_and_keep_order(self):
        with closing(connect(Path(":memory:"))) as db:
            db.executemany("INSERT INTO snapshots VALUES (?, '1.0', 'test', 'rev', ?, 'now')",
                           [(1, "old"), (2, "current")])
            rows = [(2, f"gem:{i}", "gem", "irrelevant", "{}", "") for i in range(10000)]
            for sid, event, act, order in [(2, "quest", 1, 2), (1, "boss", 2, 1),
                                          (2, "boss", 1, 1), (2, "event", 2, 1)]:
                rows.append((sid, event, event, event, encode(dict(id=event, act=act, order=order)), ""))
            db.executemany("INSERT INTO nodes VALUES (?,?,?,?,?,?)", rows)
            # A full scan costs over 50k SQLite operations. Count VM steps
            # instead of timing a shared Windows machine.
            db.set_progress_handler(lambda: 1, 5000)
            self.assertEqual([r["id"] for r in rewards(db, 2)], ["boss", "quest", "event"])
            self.assertEqual([r["id"] for r in rewards(db, 1)], ["boss"])
