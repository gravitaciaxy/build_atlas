"""Offline invariants for the source archive, request cache, graph links and build comparisons."""
from collections import Counter
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from poegraph.market import (DEFAULT_LEAGUE, _quote, build_summary, compare_prices,
                             market_report, meta_history, quotes)
from poegraph.market_data import (ALL, API, MARKET, STASH, digest, normalise, overview_url,
                                  prices, save_prices)
from poegraph.store import DB, ROOT, connect, latest
from tools.fetch_market import fetch


BATCH = "c339ccea18103d5e82572d03941e9c897f7dc146c9ef2dd0f87cafb21553f36b"
ARCHIVE = MARKET / ("2026-12-15T101432-" + BATCH + ".json.gz")
SECOND = MARKET / "2026-12-15T102804-730d5d41ebbe3523a0f5f327af3ca3ecb3f5c19c2114893095f1f85380e98c0f.json.gz"
EXAMPLE = (ROOT / "data/example.xml").read_text("utf8")


class EconomyTests(unittest.TestCase):
    def setUp(self):
        self.data = prices(ARCHIVE)

    def test_published_archive(self):
        groups = self.data["groups"]
        self.assertEqual(self.data["league"], DEFAULT_LEAGUE)
        self.assertEqual(len(groups), 24)
        self.assertEqual(sum(len(g["rows"]) for g in groups.values()), 1382)
        self.assertEqual(sum(len(groups[c]["rows"]) for c in STASH if c.startswith("Unique")), 678)
        samples = 0
        for cat, g in groups.items():
            self.assertEqual(g["source"], overview_url(DEFAULT_LEAGUE, cat))
            self.assertEqual(g["unit"], "divine")
            self.assertEqual(datetime.fromisoformat(g["observed"]).utcoffset().total_seconds(), 0)
            self.assertRegex(g["sha256"], "^[0-9a-f]{64}$")
            seen = set()
            for row in g["rows"]:
                self.assertGreater(row["value"], 0)
                key = row["id"], row.get("variant"), row.get("corrupted")
                self.assertNotIn(key, seen)
                seen.add(key)
                samples += sum(x is not None for x in row["trend"])
        self.assertEqual(samples, 4585)
        self.assertEqual(groups["Currency"]["rates"], {"chaos": 26.25, "exalted": 146.1})

    def test_atomic_idempotent_archive_and_integrity(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder)
            groups = self.data["groups"]
            path = save_prices(DEFAULT_LEAGUE, groups, dest)
            self.assertEqual(path.name, ARCHIVE.name)
            self.assertEqual(save_prices(DEFAULT_LEAGUE, groups, dest), path)
            self.assertEqual(list(dest.iterdir()), [path])
            with self.assertRaises(ValueError):
                save_prices(DEFAULT_LEAGUE, {"Currency": groups["Currency"]}, dest)
            self.assertEqual(prices(path)["key"], BATCH)
            path.write_bytes(b"truncated")
            with self.assertRaises(ValueError):
                prices(path)

    def test_actual_second_observation(self):
        second = prices(SECOND)
        groups = compare_prices(second, self.data)
        self.assertEqual(len(groups), 24)
        self.assertEqual(sum(g["sha256"] == self.data["groups"][cat]["sha256"]
                             for cat, g in groups.items()), 23)
        self.assertFalse(any(g["missing"] for g in groups.values()))
        rows = [r for g in groups.values() for r in g["rows"]]
        self.assertEqual(len(rows), 1382)
        self.assertEqual(sum(v is not None for r in rows for v in r["trend"]), 4586)
        self.assertEqual(sum(r["change"] == 0 for r in rows), 1381)
        self.assertFalse(any(r["change"] is None or r["added"] for r in rows))
        changed, = [r for r in rows if r["change"]]
        self.assertEqual(changed["id"], "Hyrri's Ire Adorned Coat")
        self.assertEqual((changed["priorListings"], changed["listings"]), (629, 895))
        self.assertEqual((changed["before"], changed["value"]), (0.915, 0.1524))
        self.assertAlmostEqual(changed["change"], -83.3443, places=4)

    def test_exchange_rejects_bad_values_and_duplicate_ids(self):
        obj = {"core": {"primary": "divine", "rates": {}}, "items": [{"id": "x", "name": "X"}],
               "lines": [{"id": "x", "primaryValue": 0.1, "volumePrimaryValue": 12,
                          "maxVolumeCurrency": "chaos", "sparkline": {"data": [None, 0, -20]}}]}
        result = normalise("Currency", obj)["rows"][0]
        self.assertEqual(result["pair"], "chaos")
        self.assertEqual(result["trend"], [None, 0, -20])
        self.assertEqual(result["volume"], 12)
        for key in ("items", "lines"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                normalise("Currency", {**obj, key: obj[key]*2})
        for bad in (-1, float("inf"), float("nan"), True, "4"):
            obj["lines"][0]["primaryValue"] = bad
            with self.subTest(value=bad), self.assertRaises(ValueError):
                normalise("Currency", obj)
        obj["lines"][0]["primaryValue"] = 0
        self.assertIsNone(normalise("Currency", obj)["rows"][0]["value"])

    def test_optimizer_rates_match_quote_snapshot_without_loading_graph(self):
        source = self.data["groups"]["Currency"]
        original = deepcopy(source)
        rates = market_report(None, None, {"key": BATCH, "rates": "1"})
        self.assertEqual(rates["key"], BATCH)
        currency = rates["groups"]["Currency"]
        self.assertEqual(currency["unit"], "divine")
        self.assertEqual(currency["rates"]["divine"], 1)
        self.assertEqual(currency["rates"]["chaos"], 26.25)
        self.assertEqual(currency["rates"]["exalted"], 146.1)
        self.assertAlmostEqual(currency["rates"]["vaal"], 1 / 0.01029)
        self.assertEqual(currency["names"], {r["id"]: r["name"] for r in source["rows"]})
        self.assertEqual(set(currency["rates"]), set(currency["names"]))
        self.assertEqual(currency["observed"], source["observed"])
        self.assertNotIn("rows", currency)
        self.assertEqual(source, original)

    def test_optimizer_rates_skip_unusable_prices(self):
        invalid = [None, 0, -1, True, "2", float("inf"), float("nan"), 5e-324]
        rows = [dict(id=str(i), name="Unpriced", value=v) for i, v in enumerate(invalid)]
        rows.append(dict(id="vaal", name="Vaal Orb", value=0.01))
        source = dict(self.data["groups"]["Currency"], rows=rows, rates={"vaal": 0, "chaos": float("inf")})
        with patch("poegraph.market._batch", return_value={"key": BATCH, "groups": {"Currency": source}}):
            currency = market_report(None, None, {"rates": "1"})["groups"]["Currency"]
        self.assertEqual(currency["rates"], {"vaal": 100})
        self.assertEqual(currency["names"], {"vaal": "Vaal Orb"})

    def test_quotes_require_unique_base_and_corruption(self):
        item = {"name": "Blackheart", "base": "Iron Ring", "corrupted": False}
        items = [item, dict(item, corrupted=True), dict(item, base="Other"), dict(item, name="Missing")]
        q, *unpriced = quotes({"key": BATCH, "items": items})["quotes"]
        self.assertEqual(q["value"], 0.01996)
        self.assertEqual(q["listings"], 10000)
        self.assertEqual(unpriced, [None, None, None])
        self.assertNotEqual(_quote(self.data, "Wake of Destruction", "Secured Leggings", False)["value"],
                            _quote(self.data, "Wake of Destruction", "Runemastered Secured Leggings", False)["value"])
        self.assertIsNone(_quote(self.data, "Delirium Tablet", "Delirium Tablet", False))
        for bad in ([], [item]*21, [dict(item, corrupted=1)], [None]):
            with self.assertRaises(ValueError):
                quotes({"items": bad})
        with self.assertRaises(ValueError):
            quotes({"key": [], "items": [item]})

    def test_deltas_only_within_compatible_quoted_batches(self):
        newer = deepcopy(self.data)
        newer["observed"] = "2026-12-16T00:00:00+00:00"
        currency = newer["groups"]["Currency"]
        currency["observed"] = newer["observed"]
        currency["rows"][0]["value"] *= 1.25
        currency["rows"][1]["id"] = "x"
        lost = currency["rows"].pop(-1)
        result = compare_prices(newer, self.data)
        self.assertAlmostEqual(result["Currency"]["rows"][0]["change"], 25)
        self.assertTrue(result["Currency"]["rows"][1]["added"])
        self.assertIsNone(result["Currency"]["rows"][1]["change"])
        self.assertIn(lost["name"], result["Currency"]["missing"])
        self.assertIsNone(result["Abyss"]["rows"][0]["change"])
        currency["unit"] = "chaos"
        self.assertIsNone(compare_prices(newer, self.data)["Currency"]["rows"][0]["change"])
        with self.assertRaises(ValueError):
            compare_prices(self.data, newer)
        with self.assertRaises(ValueError):
            compare_prices({**newer, "league": "HC"}, self.data)

    def test_unavailable_or_ambiguous_unique_not_quoted(self):
        snapshot = deepcopy(self.data)
        items = snapshot["groups"]["UniqueAccessories"]["rows"]
        target = next(x for x in items if x["name"] == "Blackheart")
        for field, value in (("variant", "Specific roll"), ("value", None), ("listings", 0)):
            backup = target[field]
            target[field] = value
            self.assertIsNone(_quote(snapshot, "Blackheart", "Iron Ring", False))
            target[field] = backup
        items.append(target)
        self.assertIsNone(_quote(snapshot, "Blackheart", "Iron Ring", False))

    def test_http_cache_and_conditional_requests(self):
        url = API + "leagues"
        with tempfile.TemporaryDirectory() as folder, patch("tools.fetch_market.open_page") as open_page:
            cache = Path(folder)
            with self.assertRaises(FileNotFoundError):
                fetch(url, None, True, cache)
            response = open_page.return_value.__enter__.return_value
            response.read.return_value = b"[]"
            response.headers = {"ETag": "test"}
            response.geturl.return_value = url
            with patch("tools.fetch_market.utc", return_value="2026-12-12T10:00:00+00:00"):
                page = fetch(url, "example", cache=cache)
                self.assertEqual(page["sha256"], digest(b"[]"))
                self.assertEqual(fetch(url, "example", cache=cache), page)
                self.assertEqual(open_page.call_count, 1)
            open_page.side_effect = HTTPError(url, 304, "", {}, None)
            with patch("tools.fetch_market.utc", return_value="2026-12-12T10:09:59+00:00"):
                self.assertEqual(fetch(url, "example", cache=cache, revalidate=True), page)
                self.assertEqual(open_page.call_count, 1)
            with patch("tools.fetch_market.utc", return_value="2026-12-12T10:11:00+00:00"):
                self.assertGreater(fetch(url, "example", cache=cache, revalidate=True)["observed"], page["observed"])
                self.assertEqual(open_page.call_count, 2)
            with patch("tools.fetch_market.utc", return_value="2026-12-12T11:12:00+00:00"):
                repeated = fetch(url, "example", cache=cache)
            self.assertEqual(open_page.call_args.args[0].get_header("If-none-match"), "test")
            self.assertEqual(repeated["data"], page["data"])
            self.assertGreater(repeated["observed"], page["observed"])
            self.assertEqual(fetch(url, None, True, cache), repeated)
            with self.assertRaises(ValueError):
                fetch("https://poe.ninja/poe2/api/other", "example", cache=cache)

    def test_meta_missing_rows_are_unknown(self):
        old, new = meta_history({}, DEFAULT_LEAGUE)[:2]
        self.assertEqual(old["sample"], 104459)
        self.assertEqual(new["sample"], 110551)
        change = {r["name"]: r["delta"] for r in new["rank"]}
        self.assertEqual(change["Knight"], -0.9)
        self.assertEqual(change["Master at Arms"], 2.48)
        self.assertIsNone(change["Gemling Legionnaire"])
        self.assertFalse(meta_history({}, "Standard"))

    @unittest.skipUnless(DB.exists(), "Build graph first")
    def test_real_graph_joins(self):
        db = connect(readonly=True)
        self.addCleanup(db.close)
        sid = latest(db, "1.0")["sid"]
        report = market_report(db, sid, {"key": BATCH, "builds": "1"})
        self.assertEqual(report["passives"]["97"][0], "Attack Speed")
        self.assertEqual(report["gems"]["Cyclone"], "gem:Metadata/Items/Gems/SkillGemCyclone")
        groups = report["groups"]
        self.assertEqual(set(groups), set(ALL))
        self.assertEqual(groups["Currency"]["rates"], {"chaos": 26.25, "exalted": 146.1})
        self.assertNotIn("names", groups["Currency"])
        self.assertGreaterEqual(sum(g["linked"] for g in groups.values()), 981)
        matches = Counter()
        for cat, g in groups.items():
            for r in g["rows"]:
                if not r["node"]:
                    continue
                row = db.execute("SELECT kind, name, props FROM nodes WHERE sid=? AND id=?",
                                 (sid, r["node"])).fetchone()
                self.assertEqual(r["name"], row["name"])
                if cat.startswith("Unique"):
                    self.assertEqual(row["kind"], "unique")
                    self.assertIn(r["base"], json.loads(row["props"])["baseNames"])
                matches[cat] += 1
            self.assertEqual(g["linked"], matches[cat])
        self.assertEqual(len(report["guides"]), 4)
        for guide in report["guides"]:
            self.assertTrue(guide["node"])
            for stage in guide["stages"]:
                self.assertTrue(all(g["node"] for g in stage["links"].values()))
        self.assertEqual(report["guides"][0]["stages"][0]["links"]["Cyclone"]["level"], 22)
        self.assertNotIn("node", self.data["groups"]["Currency"]["rows"][0])


class SummaryTests(unittest.TestCase):
    def test_history_uses_the_same_links_as_the_active_build(self):
        from poegraph.leveling_guides import active_links
        xml = EXAMPLE.replace('weaponSet="1"', 'weaponSet="3"').replace("59779,97", "59779, 97")
        xml = xml.replace("</SkillSet>", """
            <Skill enabled="true" removed="true"><Gem nameSpec="Former"/></Skill>
            <Skill enabled="true" set1="true" set2="false"><Gem nameSpec="Swap"/></Skill>
            <Skill enabled="true"><Gem nameSpec="Off" enabled="false"/><Gem nameSpec="Support"/></Skill>
            <Skill active="true" set3="true"><Gem nameSpec=" Cyclone " level="7"/></Skill>
          </SkillSet>""")
        report = build_summary({"build": xml})
        self.assertIn("97", report["passives"])
        self.assertEqual(report["groups"], active_links(xml.encode(), 3))
        self.assertEqual(report["groups"], [["Charged Slash", "Rapid Attacks I"], ["Cyclone"]])
        self.assertEqual(report["levels"][-1], [["7", ""]])

    def test_build_history_excludes_raw_xml_and_gear(self):
        xml = EXAMPLE.replace("Rarity: NORMAL\nIron Ring", "Rarity: UNIQUE\nBlackheart\nIron Ring\nCorrupted")
        summary = build_summary({"build": xml})
        self.assertEqual(summary["level"], 17)
        self.assertEqual(len(summary["passives"]), 16)
        self.assertEqual(summary["groups"], [["Charged Slash", "Rapid Attacks I"]])
        self.assertEqual(summary["levels"], [[["5", "0"], ["1", "0"]]])
        self.assertEqual(summary["uniques"], {"Ring 1": ["Blackheart", "Iron Ring", True]})
        for text in ("PathOfBuilding2", "Item Level", "Bastard Sword", "Client.txt"):
            self.assertNotIn(text, json.dumps(summary))

    def test_disabled_gems_and_invalid_exports(self):
        xml = EXAMPLE.replace('level="1" quality="0" enabled="true"', 'level="1" quality="0" enabled="false"')
        self.assertEqual(build_summary({"build": xml})["groups"], [["Charged Slash"]])
        for bad in (None, "<bad>", "https://example.com", EXAMPLE.replace("59779,97", "abc"),
                    EXAMPLE.replace('activeItemSet="1"', 'activeItemSet="4"')):
            with self.assertRaises(ValueError):
                build_summary({"build": bad})
