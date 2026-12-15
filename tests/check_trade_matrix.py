"""Exercise each class and each supported price token once without contacting trade."""
import base64
import gzip
import json
import math
import unittest
from urllib.parse import urlparse

from poegraph.leveling_examples import examples
from poegraph.trade_search import trade_search


# Keep the expected currency tokens and slot categories separate from the UI.
CASES = {
    "Druid": ("chaos", "Talisman"),
    "Duelist": ("exalted", "Two Hand Sword"),
    "Huntress": ("divine", "Spear"),
    "Mercenary": ("vaal", "Crossbow"),
    "Monk": ("aug", "Staff"),
    "Ranger": ("transmute", "Bow"),
    "Shadow": ("regal", "Dagger"),
    "Sorceress": ("annul", "Staff"),
    "Warrior": ("alch", "Two Hand Mace"),
    "Witch": ("mirror", "Wand"),
}


class TradeMatrix(unittest.TestCase):
    def test_character_and_price_are_preserved(self):
        heroes = examples()
        self.assertEqual(set(CASES), set(heroes))
        for hero, (currency, category) in CASES.items():
            with self.subTest(hero=hero, currency=currency):
                result = trade_search(dict(build=heroes[hero], slot="Weapon 1", objective="TotalDPS",
                                           league="Conquerors of Wraeclast", budget=1, currency=currency))
                url = urlparse(result["url"])
                self.assertEqual((url.scheme, url.netloc), ("https", "www.pathofexile.com"))
                plain = gzip.decompress(base64.urlsafe_b64decode(url.path.split("/")[-1])).decode()
                self.assertNotRegex(plain, "PathOfBuilding|lastCharacterHash|mainSocketGroup")
                query = json.loads(plain)
                filters = query["filters"]
                self.assertEqual(result["category"], category)
                self.assertEqual(filters["req_filters"]["filters"]["lvl"]["max"], 17)
                self.assertEqual(filters["trade_filters"]["filters"]["price"], dict(option=currency, max=1))
                weights = query["stats"][0]["filters"]
                self.assertEqual(len(weights), result["filters"])
                self.assertTrue(weights and all(math.isfinite(x["value"]["weight"]) for x in weights))
                print(hero, category, result["skill"], len(weights), currency, flush=True)


if __name__ == "__main__":
    unittest.main()
