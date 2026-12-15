"""UI language selection, coverage and preservation of user and graph data."""
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from poegraph.i18n import (CYRILLIC, FRAGMENT, Language, catalog, english, english_response,
                           english_source, messages, saved_warnings)
from poegraph.overlay import Overlay
from poegraph.server import Handler, LocalServer, STATIC, WEB, query
from poegraph.store import ROOT
from poegraph.tracking import Tracker


class TranslationTests(unittest.TestCase):
    def test_all_ui_messages_including_graph_and_js_syntax(self):
        for filename, _ in set(STATIC.values()):
            if not filename.endswith((".html", ".js")) or filename == "language.js":
                continue
            with self.subTest(filename=filename):
                source = (WEB / filename).read_text("utf8")
                localized = english_source(filename, source)
                self.assertFalse(messages(localized), messages(localized))
                if filename.endswith(".html"):
                    self.assertIn('<html lang="en">', localized)
                elif shutil.which("node"):
                    subprocess.run(["node", "--check", "-"], input=localized.encode(), check=True)
                self.assertNotIn("'ru-RU'", localized)
                # Templates cannot add HTML, JS delimiters or extra escapes.
                for key, value in (catalog("graph-common") | catalog(filename)).items():
                    self.assertTrue(not value or FRAGMENT.fullmatch(value), (key, value))
                    self.assertEqual(value.count("\\"), key.count("\\"))

    def test_campaign_data(self):
        def check(value):
            if isinstance(value, dict):
                for v in value.values():
                    check(v)
            elif isinstance(value, list):
                for v in value:
                    check(v)
            elif isinstance(value, str) and CYRILLIC.search(value):
                self.assertNotRegex(english(value), CYRILLIC, value)

        for file in ("campaign.json", "routes12.json", "routes36.json", "market/guides.json"):
            check(json.loads((ROOT / "data" / file).read_text("utf8")))

    def test_preserve_character_and_item_text_in_both_languages(self):
        raw = ["В билде — Сила 13 из 17. Не хватает 4.",
               "Для Кампания не указан уровень. Проверь значение, выбранное PoB.",
               "По оценке PoB сейчас акт 3. Для расчёта выбран обычный противник ур. 34, штраф сопротивлений -20%.",
               "В билде, Ring 2 — PoB не распознал свойство «Сила {1}» и пропустил всю строку.",
               "Для экипировки нужен уровень 42.", "PoB original"]
        source = {"name": "Кампания", "build": "<Notes>Кампания</Notes>", "file": "Кампания.xml",
                  "items": [{"name": "Сила", "text": "Кампания"}]}
        result = english_response("/api/character-import", dict(source, warnings=raw))
        warnings = result.pop("warnings")
        self.assertEqual(result, source)
        self.assertEqual(warnings[0], "Current build — Strength 13 of 17. Short by 4.")
        self.assertIn("Кампания", warnings[1])
        self.assertIn("Сила {1}", warnings[3])
        self.assertEqual(warnings[-1], raw[-1])
        self.assertEqual(saved_warnings({"warnings": warnings}, False), raw)
        self.assertEqual(saved_warnings({"warnings": raw}, True), warnings)
        self.assertEqual(english("Экспорт · Есть предупреждения PoB."), "Export · PoB warnings found.")
        self.assertNotRegex(english("Ближайший значимый узел для атак. Маршрут по связям дерева, "
                                    "без расчёта эффекта в PoB. В узлах Attribute выбери нужную характеристику."),
                            CYRILLIC)

    def test_english_search_keeps_ids_and_source(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE nodes (id,kind,name,sid)")
        db.execute("INSERT INTO nodes VALUES ('baseline:Witch','baseline','Witch · уровни 1–100',1)")
        params = dict(sid=1, q="levels")
        self.assertEqual(query(db, "/api/search", params, in_english=True),
                         [dict(id="baseline:Witch", kind="baseline", name="Witch · levels 1–100")])
        self.assertEqual(query(db, "/api/search", params), [])
        self.assertEqual(query(db, "/api/search", dict(sid=1, q="Witch"))[0]["name"], "Witch · уровни 1–100")


class LanguageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.profile = Path(temp.name)
        server = self.server = LocalServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        server.language = Language(self.profile)
        server.tracker = Tracker(self.profile / "Client.txt", self.profile / "tracker.json", overlay=False)
        self.url = "http://127.0.0.1:" + str(server.server_port)
        threading.Thread(target=server.serve_forever, args=(.01,), daemon=True).start()
        self.addCleanup(server.shutdown)

    def request(self, path, payload=None, origin=None):
        data = json.dumps(payload).encode() if payload is not None else None
        headers = {"Content-Type": "application/json", "X-Atlas": "1", "Origin": origin or self.url}
        with urlopen(Request(self.url + path, data=data, headers=headers), timeout=5) as r:
            return json.load(r) if path.startswith("/api/") else r.read().decode()

    def test_language_persists_and_overlay_follows_without_changing_tracker(self):
        self.assertIn('lang="ru"', self.request("/"))
        original = self.request("/api/live", {"action": "manual", "value": "G2_10_1"})
        overlay = Overlay.__new__(Overlay)  # No native window in tests.
        overlay.language = self.server.language
        self.assertEqual(self.request("/api/language", {"language": "en"}), {"language": "en"})
        self.assertEqual(Language(self.profile).current, "en")
        self.assertIn("My Build", self.request("/"))
        self.assertIn('<html lang="en">', self.request("/map"))
        self.assertIn("en-US", self.request("/app.js"))
        current = self.request("/api/live")
        self.assertNotRegex(json.dumps(current["steps"], ensure_ascii=False), CYRILLIC)
        self.assertEqual(overlay.translate(" ДОП "), " OPT ")
        self.assertEqual(overlay.translate(original["steps"][0]["text"]), current["steps"][0]["text"])
        self.assertEqual(self.server.tracker.snapshot()["steps"], original["steps"])
        self.request("/api/language", {"language": "ru"})
        self.assertEqual(Language(self.profile, default="en").current, "ru")
        self.assertEqual(overlay.translate(" ДОП "), " ДОП ")
        self.assertEqual(self.request("/api/live")["steps"], original["steps"])

    def test_malformed_preference_and_rejected_updates(self):
        self.server.language.path.write_text("invalid", encoding="utf8")
        self.assertEqual(Language(self.profile, default="en").current, "en")
        for code in ("../en", "EN", {}, None):
            with self.assertRaises(HTTPError) as err:
                self.request("/api/language", {"language": code})
            self.assertEqual(err.exception.code, 400)
        with self.assertRaises(HTTPError) as err:
            self.request("/api/language", {"language": "en"}, origin="https://example.org")
        self.assertEqual(err.exception.code, 403)
        self.assertEqual(self.server.language.current, "ru")
        self.assertEqual(self.server.language.path.read_text("utf8"), "invalid")
        self.request("/api/language", {"language": "en"})
        with self.assertRaises(HTTPError) as err:
            self.request("/api/language", {"language": "de"})
        self.assertEqual(json.load(err.exception)["error"], "Check the request data.")
