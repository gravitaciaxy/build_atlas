"""Online, read-only reproduction of the 0.1 world archive."""
import gzip
import unittest
from urllib.request import Request, urlopen

from poegraph.archive_world_01 import ARCHIVE, SOURCES, normalize


class ArchivedSources(unittest.TestCase):
    def test_original_exports_reproduce_every_byte(self):
        raw = {}
        for url in SOURCES:
            request = Request(url, headers={"User-Agent": "Build-Atlas-Data-Review"})
            with urlopen(request, timeout=30) as response:
                raw[url] = response.read()
        self.assertTrue(normalize(raw) == gzip.decompress(ARCHIVE.read_bytes()))
        raw[next(iter(SOURCES))] += b" "
        with self.assertRaisesRegex(ValueError, "Unexpected historical export"):
            normalize(raw)


if __name__ == "__main__":
    unittest.main()
