import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from poegraph import __version__
from poegraph.desktop import DesktopHandler
from poegraph.server import LocalServer
from poegraph.updates import ReleaseChecker, MAX_RESPONSE, fetch_latest, version_number


class Releases(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.checker = ReleaseChecker(self.root)
        https = patch("poegraph.updates.HTTPSConnection")
        self.addCleanup(https.stop)
        self.connection = https.start()
        self.response = self.connection.return_value.getresponse.return_value
        self.response.status = 200

    def release(self, tag, **extra):
        data = {"tag_name": tag, "prerelease": False, "draft": False, **extra}
        self.response.read.return_value = json.dumps(data).encode()

    def test_numeric_version_order_and_strict_tags(self):
        self.assertGreater(version_number("v0.10.0"), version_number("0.9.9"))
        self.assertEqual(version_number("v" + __version__), version_number(__version__))
        for invalid in ("v1.0", "v1.01.0", "1.0.0-rc1", "1.0.0\n", "a", "", 123, None, "v1.0.0/"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                version_number(invalid)

    def test_public_request_and_no_remote_html_or_download_links(self):
        self.release("v9.0.0", html_url="https://invalid.test/", body="remote text")
        result = self.checker.check()
        self.assertEqual(result["latest"], "9.0.0")
        self.assertTrue(result["update"])
        self.assertNotIn("invalid.test", str(result))
        self.assertNotIn("remote text", str(result))
        self.connection.assert_called_once_with("api.github.com", timeout=5)
        self.connection.return_value.request.assert_called_once_with(
            "GET", "/repos/gravitaciaxy/build_atlas/releases/latest",
            headers={"Accept": "application/vnd.github+json", "User-Agent": "BuildAtlas/" + __version__})
        self.connection.return_value.close.assert_called_once()

    def test_offline_first_run_then_manual_refresh_and_cache(self):
        self.response.status = 403
        self.assertEqual(self.checker.check()["status"], "offline")
        self.release("v" + __version__)
        self.response.status = 200
        self.assertEqual(self.checker.check()["status"], "offline")
        self.assertEqual(self.connection.call_count, 1)
        manual = self.checker.action({"action": "check"})
        self.assertEqual(manual["status"], "ok")
        self.assertFalse(manual["update"])
        self.assertIsInstance(manual["checkedAt"], int)
        with patch("poegraph.updates.time.monotonic", return_value=self.checker.due + 1):
            self.release("v9.0.0")
            self.assertTrue(self.checker.check()["update"])
        self.assertEqual(self.connection.call_count, 3)

    def test_ignores_drafts_prereleases_missing_and_untrusted_versions(self):
        for flag in ("prerelease", "draft"):
            self.release("v9.0.0", **{flag: True})
            self.assertIsNone(fetch_latest())
        self.response.status = 404
        self.assertEqual(self.checker.check()["status"], "empty")
        self.response.status = 200
        for raw in (b"[]", b'{"tag_name": "bad", "draft":false,"prerelease":false}', b"<html>",
                    b" " * (MAX_RESPONSE + 1)):
            self.response.read.return_value = raw
            result = self.checker.check(manual=True)
            self.assertFalse(result["update"])
            self.assertEqual(result["status"], "offline")

    def test_opt_out_is_persistent_and_manual_check_does_not_opt_in(self):
        self.release("v9.0.0")
        self.checker.action({"action": "automatic", "value": False})
        checker = ReleaseChecker(self.root)
        self.assertEqual(checker.check()["status"], "disabled")
        self.connection.assert_not_called()
        self.assertTrue(checker.action({"action": "check"})["update"])
        self.assertFalse(ReleaseChecker(self.root).check()["automatic"])
        self.assertEqual(self.connection.call_count, 1)
        checker.action({"action": "automatic", "value": True})
        self.assertEqual(self.connection.call_count, 2)

    def test_requests_cannot_set_url_or_preference_indirectly(self):
        for payload in ({"action": "automatic", "value": "false"},
                        {"action": "check", "url": "https://invalid.test"}, {"action": "save"}):
            with self.assertRaises(ValueError):
                self.checker.action(payload)
        self.connection.assert_not_called()

    def test_desktop_routes_require_session_and_handle_network_loss(self):
        server = LocalServer(("127.0.0.1", 0), DesktopHandler)
        server.session_key = b"test-session"
        server.updates = self.checker
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, args=(.01,), daemon=True).start()
        self.addCleanup(server.shutdown)
        origin = "http://127.0.0.1:%s" % server.server_port

        def request(action=None, auth=True):
            headers = {"Content-Type": "application/json", "Origin": origin, "X-Atlas": "1"}
            if auth:
                headers["X-Atlas-Desktop"] = "test-session"
            data = json.dumps(action).encode() if action else None
            url = origin + "/api/releases" + ("" if action else "?")
            with urlopen(Request(url, data, headers), timeout=3) as reply:
                return json.load(reply)

        with self.assertRaises(HTTPError) as error:
            request(auth=False)
        self.assertEqual(error.exception.code, 403)
        error.exception.close()
        self.connection.assert_not_called()
        self.release("v9.0.0")
        self.assertTrue(request()["update"])
        self.connection.side_effect = TimeoutError
        fallback = request({"action": "check"})
        self.assertEqual(fallback["status"], "offline")
        self.assertEqual(fallback["latest"], "9.0.0")
        server.updates = None
        with self.assertRaises(HTTPError) as error:
            request()
        self.assertEqual(error.exception.code, 404)
        error.exception.close()
