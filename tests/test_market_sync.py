from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from poegraph.market import _catalogue, market_report
from poegraph.market_data import ALL, API, EXCHANGE, digest
from poegraph.market_sync import MarketUpdates
from tools.fetch_market import fetch


class PriceArchive(unittest.TestCase):
    def test_damaged_response_is_replaced_only_after_successful_download(self):
        url = API+"leagues"
        path = self.root/(digest(url.encode())+".json.gz")
        path.write_bytes(b"truncated")
        with patch("tools.fetch_market.open_page") as open_page:
            with self.assertRaises(ValueError):
                fetch(url, None, offline=True, cache=self.root)
            open_page.assert_not_called()
            response = open_page.return_value.__enter__.return_value
            response.geturl.return_value = url
            response.headers = {}
            response.read.return_value = b"[]"
            row = fetch(url, "test", cache=self.root)
            self.assertEqual(fetch(url, None, offline=True, cache=self.root), row)
            open_page.assert_called_once()

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.seen = []
        self.clock = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.u = MarketUpdates(self.root, self.read)
        self.addCleanup(self.u.stop)

    def read(self, url, contact, *, cache):
        category = url.split("=")[-1]
        self.seen.append(category)
        row = dict(primaryValue=2)
        if category in EXCHANGE:
            row.update(id="ring", volumePrimaryValue=12, maxVolumeCurrency="chaos")
        else:
            row.update(name="Band", baseType="Iron Ring", corrupted=False, listingCount=9, itemId="ring")
        return dict(data=dict(core=dict(primary="divine", rates={"chaos":52}),lines=[row],
                              items=[dict(id="ring",name="Ring")]),
                    observed=self.clock,source=url,sha256="b"*64,etag=None)

    def finish(self):
        for _ in range(500):
            s = self.u.snapshot()
            if not s["running"]:
                return s
            time.sleep(.01)
        self.fail("Refresh timed out")

    def test_only_complete_profile_local_snapshots_are_exposed(self):
        self.u.check()
        self.assertFalse(self.seen)
        self.u.action({"action":"check"})
        s = self.finish()
        self.assertTrue(s["key"])
        self.assertEqual(tuple(self.seen), ALL)
        self.assertNotIn(s["key"], _catalogue())
        self.assertIn(s["key"], _catalogue(self.u.folder))
        self.assertEqual(market_report(None,None,dict(key=s["key"],rates="1"),self.u.folder)
                         ["groups"]["Currency"]["rates"]["chaos"],52)
        self.u.action({"action":"check"})
        self.assertEqual(tuple(self.seen), ALL)
        again = MarketUpdates(self.root, self.read)
        again.action({"action":"configure","automatic":True})
        self.assertTrue(MarketUpdates(self.root, self.read).automatic)
        self.assertEqual(tuple(self.seen), ALL)
        self.assertFalse(again.snapshot()["running"])
        with self.assertRaises(ValueError):
            self.u.action({"action":"check","url":"other source"})

    def test_failure_and_cancellation_leave_the_bundle_usable(self):
        original = _catalogue()
        def partial(*args, **kwargs):
            if len(self.seen) == 3:
                raise ValueError("unavailable")
            return self.read(*args, **kwargs)
        self.u.read = partial
        self.u.action({"action":"check"})
        self.assertTrue(self.finish()["failed"])
        self.assertEqual(_catalogue(self.u.folder), original)
        def stop(*args, **kwargs):
            self.u.action({"action":"configure","automatic":False})
            return self.read(*args, **kwargs)
        self.u.checked = 0
        self.u.read = stop
        self.u.action({"action":"configure","automatic":True})
        self.assertFalse(self.finish()["automatic"])
        self.assertEqual(_catalogue(self.u.folder), original)
