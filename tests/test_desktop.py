import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from poegraph.desktop import DesktopFiles, DesktopHandler
from poegraph.server import LocalServer
from poegraph.store import ROOT
from poegraph.tracking import Tracker


class DesktopTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "Мои сборки"
        self.folder.mkdir()
        (self.folder / "Demo.xml").write_bytes((ROOT / "data/example.xml").read_bytes())
        self.log = self.root / "Client.txt"
        self.log.write_bytes(b'2026/12/15 11:58:52 [DEBUG Client 42] Generating level 17 area "G2_10_1"\n')
        self.original = self.root / "default/Client.txt"
        self.server = LocalServer(("127.0.0.1", 0), DesktopHandler)
        self.addCleanup(self.server.server_close)
        self.server.session_key = b"per-session"
        self.server.tracker = Tracker(self.original, self.root / "tracker.json")
        self.roots = patch("poegraph.local_character._roots", return_value=[self.root / "missing"])
        self.roots.start()
        self.addCleanup(self.roots.stop)
        self.files = DesktopFiles(self.root, self.server)

    def test_log_switch_cancel_restore_reset(self):
        tracker = self.server.tracker
        tracker.change("level", 23)
        result = self.files.command("pick-log\t" + str(self.log))
        self.assertEqual(result["log"], dict(custom=True, path=str(self.log), available=True))
        self.assertEqual(tracker.snapshot()["name"], "Mawdun Quarry")
        self.assertEqual(self.files.command("pick-log\t"), result)
        self.assertEqual(DesktopFiles(self.root, self.server).custom, {"log": self.log})
        with patch("poegraph.desktop.find_log", return_value=self.original):
            self.assertFalse(self.files.command("auto-log")["log"]["custom"])
        self.assertIsNone(tracker.snapshot()["zoneId"])
        self.assertFalse(tracker.snapshot()["online"])
        self.assertEqual(tracker.snapshot()["level"], 23)
        self.assertEqual(json.loads(self.files.file.read_text("utf8")), {})

    def test_unavailable_path_is_remembered_until_reset(self):
        self.files.command("pick-builds\t" + str(self.folder))
        self.folder.rename(self.root / "moved")
        files = DesktopFiles(self.root, self.server)
        result = files.command("paths")
        self.assertEqual(result["builds"], dict(custom=True, available=False, path=str(self.folder)))
        self.assertFalse(files.command("auto-builds")["builds"]["custom"])
        self.assertIsNone(self.server.builds_folder)

    def test_invalid_selection_preserves_preferences(self):
        self.files.command("pick-builds\t" + str(self.folder))
        before = self.files.file.read_bytes()
        for request in ("pick-log\t" + str(self.folder / "Demo.xml"),
                        "pick-builds\t" + str(self.log), "pick-log\tClient.txt",
                        "pick-builds\t../Builds", "pick-builds\t" + self.folder.anchor):
            self.assertIn("error", self.files.command(request))
            self.assertEqual(self.files.file.read_bytes(), before)

    def test_native_override_only_and_desktop_session_required(self):
        threading.Thread(target=self.server.serve_forever, args=(.01,), daemon=True).start()
        self.addCleanup(self.server.shutdown)
        origin = "http://127.0.0.1:%s" % self.server.server_port

        def call(payload=None, key="per-session"):
            url = origin + ("/api/live" if payload is None else "/api/local-character")
            headers = {"Content-Type": "application/json", "X-Atlas": "1", "Origin": origin}
            if key:
                headers["X-Atlas-Desktop"] = key
            request = Request(url, json.dumps(payload).encode() if payload is not None else None, headers)
            with urlopen(request, timeout=5) as response:
                return json.load(response)

        for key in ("", "wrong"):
            for data in (None, {"name": "Demo"}):
                with self.assertRaises(HTTPError) as err:
                    call(data, key)
                self.assertEqual(err.exception.code, 403)
        self.assertNotIn(str(self.root), str(call()))
        with self.assertRaises(HTTPError) as err:
            call({"name": "Demo", "folder": str(self.folder)})
        self.assertEqual(err.exception.code, 400)
        self.files.command("pick-builds\t" + str(self.folder))
        result = call({"name": "Demo"})
        self.assertNotIn(str(self.root), str(result))
        self.assertEqual(result["file"], "Demo.xml")
        self.assertIn("PathOfBuilding2", result["build"])
        self.files.command("auto-builds")
        with self.assertRaises(HTTPError) as err:
            call({"name": "Demo"})
        self.assertEqual(err.exception.code, 400)
