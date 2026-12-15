from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from poegraph import game_art


class GameArtTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        cache = patch.object(game_art, "CACHE", Path(temp.name))
        cache.start()
        self.addCleanup(cache.stop)
        self.addCleanup(game_art._local.cache_clear)
        self.addCleanup(game_art.catalogue.cache_clear)
        game_art._local.cache_clear()
        game_art.catalogue.cache_clear()

    def test_offline_fallback_and_allowlist(self):
        (game_art.CACHE / "intro.webp").write_bytes(b"invalid")
        with patch.object(game_art, "build_opener") as network:
            for name in ("intro.webp", "invalid.webp", "../game_art.py", "/art/intro.webp"):
                self.assertIsNone(game_art.image(name))
            values = game_art.catalogue()
            self.assertFalse(values["complete"])
            self.assertFalse(values["intro"])
            self.assertFalse(values["icons"])
            network.assert_not_called()

    def test_explicit_download_checks_bytes_then_uses_local_copy(self):
        raw = b"RIFF" + b"\x04\x00\x00\x00" + b"WEBP"
        record = {"url": "https://web.poecdn.com/test.webp", "sha256": sha256(raw).hexdigest()}
        with patch.dict(game_art._load("sources"), {"intro.webp": record}, clear=True), \
                patch.object(game_art, "build_opener") as factory:
            get = factory.return_value.open
            get.side_effect = [BytesIO(raw + b"corrupt"), BytesIO(raw)]
            self.assertFalse(game_art.install()["intro"])
            self.assertTrue(game_art.install()["complete"])
            self.assertEqual(game_art.image("intro.webp"), raw)
            self.assertTrue(game_art.install()["intro"])
            self.assertEqual(get.call_count, 2)

    def test_class_and_passive_variants(self):
        display = game_art._load("display")
        sources = game_art._load("sources")
        for key, path in display["icons"].items():
            self.assertIn(path, sources, key)
        self.assertNotEqual(display["icons"]["skill:Charged Slash"], display["icons"]["gem:Charged Slash"])
        self.assertEqual(display["classes"]["Knight"], ["background-duelist.webp", 0, 1, 2, 2])
        sheet = game_art._load("passives")
        variant = sheet["variants"]["44605:Guts and Glory"]
        self.assertEqual(sheet["passives"][str(variant)], [147, 1350, 49])
        for x, y, size in sheet["passives"].values():
            self.assertLessEqual(x + size, 1176)
            self.assertLessEqual(y + size, 1606)
