import base64
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch

from poegraph import editorial_guides, guide_sources, meta_sync as sync, passive_meta
from poegraph.store import DB


def example():
    return json.loads(passive_meta.SNAPSHOT.read_text("utf8"))


def provider(catalogue, fetch, *, select, error):
    row = fetch("catalogue")
    if select(row["url"]):
        yield row


def offline(*args, **kwargs):
    raise OSError("offline")


class PublicInputs(unittest.TestCase):
    def test_only_known_public_urls_no_redirects(self):
        self.assertTrue(sync._allowed(editorial_guides.INDEX))
        self.assertTrue(sync._allowed("https://poebuilds.app/poe2/planner-data.js"))
        for url in ["https://raiddex.com/en/path-of-exile-2/builds/a", "file:///C:/test",
                    "https://poe.ninja/poe2/builds", "https://metabot.gg/api/data",
                    "https://metabot.gg/en/path-of-exile-2/meta?player=user",
                    "https://metabot.gg@localhost/en/path-of-exile-2/meta",
                    "https://poe2source.com/build-guides/../other", "http://poe2source.com/builds"]:
            self.assertFalse(sync._allowed(url), url)
        self.assertIsNone(sync._NoRedirect().redirect_request("anywhere"))

    def test_editorial_tree_encoding_rejects_bad_counts_and_unknown_version(self):
        row = next(g for g in example()["guides"] if g["author"] == "MetaBot.GG")
        raw = bytearray([1, 0, 4, 16, len(row["nodes"])])
        before = 0
        for node in row["nodes"]:
            value, before = node - before, node
            while value >= 128:
                raw.append(128 | (value & 127))
                value >>= 7
            raw.extend([value, 0])
        def decode(data):
            return editorial_guides._allocation(base64.urlsafe_b64encode(data).decode().rstrip("="))
        self.assertEqual(decode(raw), row["nodes"])
        for invalid in [raw[:-1], raw + b"\x00", b"\x02"+raw[1:]]:
            with self.assertRaises((ValueError, IndexError)):
                decode(invalid)

    def test_repeated_trees_and_updated_guide_are_one_vote(self):
        first, second = example()["guides"][:2]
        copy = dict(first, url="https://example.org/mirror", nodes=list(reversed(first["nodes"])))
        self.assertEqual(sync.merge([first], [copy]), [first])
        revised = dict(second, url=first["url"], date=first["date"])
        self.assertEqual(sync.merge([first], [revised]), [revised])
        self.assertEqual(sync.merge([first], [dict(revised, date="2000-01-01")]), [first])

    def test_daily_starts_rotate_past_first_twelve_and_reuse_index(self):
        data = example()
        urls = [f"https://sanctumbuilds.com/b/test-{i:02}" for i in range(25)]
        reads, selected = [], []

        def index(url):
            reads.append(url)
            return urls

        def discover(catalogue, fetch, *, select, error):
            selected.extend(url for url in fetch("index") if select(url))
            return iter(())

        with patch.object(sync.league_meta, "refresh", return_value=data["ladder"]):
            _, seen, _ = sync.refresh(data, sources=[discover], catalogue=object(), fetch=index)
            self.assertEqual(selected, urls[:12])
            yesterday = {url: stamp - 86401 for url, stamp in seen.items()}
            sync.refresh(data, sources=[discover], catalogue=object(), fetch=index, checked=yesterday)
            self.assertEqual(selected, urls[:24])
            self.assertEqual(reads, ["index", "index"])


@unittest.skipUnless(DB.exists(), "requires local graph")
class RefreshTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogue = guide_sources.Catalogue()

    def setUp(self):
        self.enterContext(patch.object(passive_meta, "_published", None))
        self.profile = Path(self.enterContext(TemporaryDirectory()))
        self.bundle = example()
        self.row = self.bundle["guides"].pop()
        self.s = sync.MetaUpdates(self.profile)
        self.addCleanup(self.s.stop)

    def test_add_and_replace_filter_downgrade_and_skip_unreachable(self):
        old = dict(self.bundle["ladder"], observed="2000-12-01T00:00:00+00:00")
        with patch.object(sync.league_meta, "refresh", return_value=old):
            result, checked, state = sync.refresh(self.bundle, fetch=lambda url: self.row,
                sources=[offline, provider], catalogue=self.catalogue)
            self.assertEqual(state["status"], "partial")
            self.assertEqual(result["ladder"], self.bundle["ladder"])
            self.assertIn(self.row, result["guides"])
            self.assertNotIn(self.row, self.bundle["guides"])
            self.assertIn(self.row["url"], checked)
            bad = dict(self.row, nodes=[999999])
            again, _, state = sync.refresh(result, fetch=lambda url: bad,
                sources=[provider], catalogue=self.catalogue)
            self.assertEqual(state["skipped"], 1)
            self.assertEqual(result["guides"], again["guides"])

    def test_repeated_checks_do_not_touch_user_files_or_resend_all_goals(self):
        status = self.s.snapshot()
        self.assertGreater(status["count"], 50)
        self.assertEqual(status["classes"], 10)
        self.assertNotIn("goals", self.s.snapshot(status["revision"]))
        self.assertNotIn("nodes", status["goals"][0])
        self.assertTrue(all(g["requirements"] for g in status["goals"]))
        self.s.action(dict(action="configure", automatic=False))
        self.s.check()
        self.assertFalse(self.s.running)
        other = sync.MetaUpdates(self.profile)
        self.addCleanup(other.stop)
        self.assertFalse(other.automatic)
        with patch.object(sync, "refresh", side_effect=offline):
            other.action(dict(action="refresh"))
            self.wait(other)
        self.assertEqual(other.info["status"], "offline")
        self.assertEqual(other.public["revision"], status["revision"])

    def wait(self, service):
        end = time.monotonic() + 8
        while service.running and time.monotonic() < end:
            time.sleep(.025)
        self.assertFalse(service.running)

    def test_publish_restart_cooldown_and_disabled_background(self):
        done = threading.Event()
        data = deepcopy(self.s.data)
        data["guides"][0]["gems"] = list(reversed(data["guides"][0]["gems"]))
        info = dict(self.s.info, checkedAt=int(time.time()), status="ok")
        old = self.s.public["revision"]
        def remote(*args, **kwargs):
            done.wait(3)
            return data, {}, info
        with patch.object(sync, "refresh", side_effect=remote) as fetch:
            self.s.check()
            self.assertTrue(self.s.running)
            self.s.action(dict(action="refresh"))
            self.assertEqual(self.s.public["revision"], old)
            done.set()
            self.wait(self.s)
            self.assertNotEqual(self.s.public["revision"], old)
            self.assertEqual(passive_meta.public_data(), data)
            other = sync.MetaUpdates(self.profile)
            self.addCleanup(other.stop)
            other.check()
            fetch.assert_called_once()
            self.assertEqual(other.public["revision"], self.s.public["revision"])
            self.assertGreater(other.due, time.time()+5*3600)
        self.s.cache.write_text("{", "utf8")
        backup = sync.MetaUpdates(self.profile)
        self.addCleanup(backup.stop)
        self.assertEqual(backup.public["revision"], old)

    def test_opt_out_mid_refresh_preserves_previous_good_snapshot(self):
        gate = threading.Event()
        def source(*args, **kwargs):
            gate.wait(3)
            return self.bundle, {}, self.s.info
        with patch.object(sync, "refresh", side_effect=source):
            self.s.check()
            self.s.action(dict(action="configure", automatic=False))
            gate.set()
            self.wait(self.s)
        self.assertFalse(self.s.cache.exists())
        self.assertNotEqual(passive_meta.public_data(), self.bundle)

    def test_checksum_version_and_league_guard(self):
        for change in (dict(treeVersion="0_5"), dict(league="Other"), {}):
            data = dict(self.bundle, **change)
            checksum = hashlib.sha256(sync._encoded(data)).hexdigest() if change else "bad"
            with self.assertRaises(ValueError):
                sync.restore(self.bundle, dict(data=data, checksum=checksum))


if __name__ == "__main__":
    unittest.main()
