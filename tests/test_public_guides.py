"""Published guide comparisons and prices must stay separate from private builds."""
from contextlib import closing
from unittest import TestCase
from unittest.mock import patch

from poegraph.market import _graph, market_report, public_guides
from poegraph.market_data import MARKET, prices
from poegraph.store import connect, latest


class PublicGuides(TestCase):
    def test_all_classes_have_comparable_trees(self):
        with closing(connect(readonly=True)) as db:
            sid = latest(db)["sid"]
            classes = {name for name, in db.execute(
                "SELECT name FROM nodes WHERE sid=? AND kind='class'", (sid,))}
            report = market_report(db, sid, {"guides": "1"})
            rows = report["publicGuides"]
            self.assertEqual(classes, {row["className"] for row in rows})
            for name in classes:
                self.assertGreaterEqual(sum(g["className"] == name for g in rows), 2)
            for g in rows:
                self.assertTrue(g["url"].startswith("https://"))
                self.assertEqual(len(g["nodes"]), len(set(g["nodes"])))
                self.assertTrue(g["nodes"])
                self.assertTrue(all(n["code"] in g["nodes"] for n in g["notables"]))
            self.assertEqual(public_guides(db, sid, _graph(db, sid), "Other league"), [])

    def test_guide_picker_ignores_local_references(self):
        data = {"treeVersion":"1_0", "league":"L", "guides":[{"url":""}]}
        with patch("poegraph.market.public_data",return_value=data), closing(connect(readonly=True)) as db:
            self.assertEqual(public_guides(db, latest(db)["sid"], {}, "L"), [])

    def test_third_snapshot_uses_both_additions_and_disappearances(self):
        from poegraph.market import compare_prices
        earlier, later = (prices(next(MARKET.glob(prefix + "-*.json.gz")))
                          for prefix in ("2026-12-15T102804","2026-12-15T185850"))
        groups = compare_prices(later, earlier)
        rows = [r for g in groups.values() for r in g["rows"]]
        self.assertEqual((len(groups),len(rows)),(24,1411))
        self.assertEqual(sum(r["added"] for r in rows),35)
        self.assertEqual(sum(len(g["missing"]) for g in groups.values()),6)
        self.assertEqual(sum(bool(r["change"]) for r in rows),1331)
