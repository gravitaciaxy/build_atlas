from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from lupa.luajit21 import LuaRuntime

from poegraph import pob_trader as trader, trade_listings
from poegraph.store import ROOT
from poegraph.trade_advice import _compare, trade_advice
from tests.test_trade_advice import REQUEST, snapshot


POB = ROOT / ".cache/pob"
QUERY = dict(status={"option": "securable"}, stats=[dict(type="weight", filters=[dict(id="explicit.test")])],
             filters=dict(type_filters={"filters": {"category": {"option": "accessory.ring"}}}))
RING = dict(id="hash7", amount=1, currency="exalted", seller="Tester#0001", weight=10,
            text="Rarity: Rare\nStorm Eye\nIron Ring\nItem Level: 7\nImplicits: 1\n"
                 "Adds 1 to 4 Physical Damage to Attacks\n+20 to maximum Life")
SLOTS = [dict(slot=k, url="test", skillRisk=False, rarity=None) for k in ("Ring 2", "Ring 1")]


class ListingsTests(unittest.TestCase):
    def test_primary_orb_is_not_always_divine(self):
        source = {"groups": {"Currency": {"unit": "chaos", "rates": {"exalted": 8, "divine": .04},
                                           "rows": [], "observed": "test"}}}
        with patch("poegraph.trade_listings._catalogue", return_value={}), \
                patch("poegraph.trade_listings._batch", return_value=source):
            rates, cap, _ = trade_listings.pricing("Test", None, "any", 2, "divine")
        self.assertEqual((rates["chaos"], cap), (1, 400))
        self.assertIsNone(trade_listings._candidate(dict(RING, amount=401), "Ring 1", QUERY, 1, 2,
                                                     "divine", rates))

    def test_missing_id_on_partial_page_is_unconfirmed(self):
        report = {"upgrades": [dict(listing=key) for key in ("partial", "malformed", "sold")]}
        results = [dict(ids=["other"], total=2, time=1), dict(ids=[None], total=1, time=1),
                   dict(ids=[], total=0, time=1)]
        with patch.object(trader, "request", return_value=results):
            trade_listings.verify(None, "Test", report, {u["listing"]: QUERY for u in report["upgrades"]})
        self.assertEqual(report["expired"], 1)
        self.assertEqual([u["listing"] for u in report["upgrades"]], ["partial", "malformed"])
        self.assertTrue(all("verified" not in u for u in report["upgrades"]))

    def test_auto_currency_uses_league_rates_and_verifies_original_price(self):
        source = {"groups": {"Currency": {"unit": "divine", "rates": {"exalted": 200, "chaos": 25},
                                           "rows": [], "observed": "test"}}}
        with patch("poegraph.trade_listings._catalogue", return_value={}), \
                patch("poegraph.trade_listings._batch", return_value=source) as batch:
            rates, cap, stamp = trade_listings.pricing("Test", None, "any", 2, "chaos")
        batch.assert_called_once_with({}, None, "Test")
        self.assertEqual((cap, stamp), (16, "test"))
        entries = [dict(RING, id=str(n), amount=amount, currency=currency) for n, (amount, currency)
                   in enumerate([(16, "exalted"), (16.01, "exalted"), (2, "chaos"), (1, "divine"), (1, "other")])]
        report = {"slots": SLOTS[:1]}
        with patch.object(trader, "request", return_value=[dict(items=entries, time=10)]) as fetch:
            items, exact = trade_listings.listings(None, "Test", [dict(slot="Ring 2", query=QUERY)], report,
                                                   2, "chaos", rates=rates, max_exalted=cap)
        price = fetch.call_args.args[2][0]["filters"]["trade_filters"]["filters"]["price"]
        self.assertEqual(price, {"max": 16})
        self.assertEqual([(i["cost"], i["currency"], i["equivalent"]) for i in items],
                         [(16, "exalted", 2), (2, "chaos", 2)])
        self.assertEqual(report["missingRates"], 1)
        self.assertEqual(exact["0"]["filters"]["trade_filters"]["filters"]["price"],
                         {"option": "exalted", "min": 16, "max": 16})

    def test_unlimited_keeps_prices_unknown_to_snapshot_and_ranks_by_gain(self):
        rows = [dict(slot="Ring 2", query=QUERY)]
        entries = [dict(RING, id="a", amount=170, currency="other"), RING,
                   dict(RING, id="b", amount=0), dict(RING, id="c", currency="<invalid>")]
        with patch.object(trader, "request", return_value=[dict(items=entries, time=10)]) as fetch:
            items, exact = trade_listings.listings(None, "Test", rows, {"slots": SLOTS[:1]}, None,
                                                   "exalted", rates={}, max_exalted=0)
        self.assertNotIn("option", fetch.call_args.args[2][0]["filters"]["trade_filters"]["filters"]["price"])
        self.assertEqual(len(items), 2)
        self.assertIsNone(items[0]["equivalent"])
        self.assertEqual(items[0]["currency"], "other")
        self.assertEqual(exact["a"]["filters"]["trade_filters"]["filters"]["price"]["option"], "other")
        results = [[snapshot(n)] for n in (100, 160, 150)]
        with patch("poegraph.optimizer._run", return_value=results):
            report = _compare(b"a", b"", items, "TotalEHP", {}, True, "", results[0][0])
        self.assertEqual(report["upgrades"][0]["listing"], "a")
        json.dumps(report, allow_nan=False)

    def test_price_modes_are_live_only_and_budget_is_explicit(self):
        with patch("poegraph.trade_advice._generate") as worker:
            for change in (dict(priceMode="any"), dict(priceMode="unlimited"), dict(live=True, priceMode="all"),
                           dict(live=True, priceMode="any", budget=None), dict(live=True, budget=None)):
                with self.assertRaises(ValueError):
                    trade_advice(None, dict(REQUEST, **change))
            worker.assert_not_called()

    def test_stale_status_explains_that_the_window_may_be_minimized(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "status.json").write_text(json.dumps({"state": "ready", "time": int(time.time()) - 25}))
            self.assertEqual(trader._status(path), "paused")

    def test_auto_preserves_resists_and_checks_each_encounters_own_dps(self):
        def cases(ehp, boss_dps, fire=75):
            pair = [snapshot(ehp, enemy="None"), snapshot(ehp, enemy="Boss")]
            pair[0]["stats"].update(TotalDPS=100, FireResist=fire)
            pair[1]["stats"].update(TotalDPS=boss_dps, FireResist=fire)
            return pair

        rows = [cases(100, 50), cases(200, 46), cases(150, 48), cases(300, 50, 74)]
        items = [dict(name=str(i), slot="Ring 2", cost=1, item=RING["text"]) for i in range(3)]
        with patch("poegraph.optimizer._run", return_value=rows):
            result = _compare(b"a", b"b", items, "TotalEHP", {}, True, "Boss", rows[0][0], automatic=True)
        self.assertEqual([u["name"] for u in result["upgrades"]], ["1"])
        self.assertEqual(len(result["rejected"]), 2)

    def test_only_rare_current_prices_from_selected_currency_within_budget(self):
        rows = [dict(slot=s["slot"], query=QUERY) for s in SLOTS]
        invalid = [dict(RING, **change) for change in (
            {"amount": 0}, {"amount": True}, {"amount": 1.01}, {"amount": -1},
            {"amount": float("nan")}, {"currency": "divine"}, {"text": "broken"},
            {"text": RING["text"].replace("Rare", "Unique")}, {"id": "../test"}, {"seller": ""})]
        report = {"slots": SLOTS}
        for batch in (invalid, [RING, RING]):
            with patch.object(trader, "request", return_value=[dict(items=batch, time=4321)]) as fetch:
                items, exact = trade_listings.listings(None, "Standard", rows, report, 1, "exalted")
            queries = fetch.call_args.args[2]
            self.assertEqual(len(queries), 1)
            self.assertEqual(queries[0]["filters"]["type_filters"]["filters"]["rarity"]["option"], "rare")
            if batch is invalid:
                self.assertFalse(items)
            else:
                self.assertEqual([i["slot"] for i in items], ["Ring 2", "Ring 1"])
                filters = exact["hash7"]["filters"]["trade_filters"]["filters"]
                self.assertEqual(filters["price"], dict(min=1, max=1, option="exalted"))
                self.assertEqual(filters["account"], dict(input=RING["seller"]))
                self.assertEqual(exact["hash7"]["type"], "Iron Ring")
        self.assertNotIn("rarity", QUERY["filters"]["type_filters"]["filters"])

    def test_sold_ambiguous_mismatched_ids_and_malformed_links(self):
        report = {"upgrades": [dict(listing=key) for key in ["sold", "two", "exact", "exact", "bad"]]}
        results = [dict(ids=[], time=1), dict(ids=["two", "other"], search="multi", time=2),
                   dict(ids=["exact"], search="abcD", time=3), dict(ids=["bad"], search="../no", time=4)]
        with patch.object(trader, "request", return_value=results):
            trade_listings.verify(None, "Test League", report, {u["listing"]: QUERY for u in report["upgrades"]})
        self.assertEqual(report["expired"], 1)
        first, *others = report["upgrades"]
        self.assertEqual(first["url"], "https://www.pathofexile.com/trade2/search/poe2/Test%20League/abcD")
        self.assertEqual(first["verified"], 3)
        self.assertEqual(len(others), 2)
        self.assertTrue(all("verified" not in row for row in others))

    def test_skip_uniques_skill_risks_and_bound_searches(self):
        slots = [dict(SLOTS[0], slot=str(n), rarity="UNIQUE" if n == 1 else "RARE", skillRisk=n == 2)
                 for n in range(10)]
        rows = [dict(slot=s["slot"], query=QUERY) for s in slots]
        self.assertEqual(list(trade_listings._searches(rows, slots, "exalted", 1)), ["0", "3", "4", "5"])

    def test_unavailable_never_substitutes_snapshot_for_listings(self):
        with patch("poegraph.trade_advice._generate") as worker:
            for live in ("true", 1, None):
                with self.assertRaises(ValueError):
                    trade_advice(None, dict(REQUEST, live=live))
            worker.assert_not_called()
        self.assertEqual(trader.trader_action(None, {"action": "status"}), {"state": "missing"})
        with self.assertRaises(trader.TraderUnavailable):
            trader.request(None, "Standard", [QUERY])
        with self.assertRaises(TypeError):
            trader.trader_action(None, {"action": "install", "path": "other"})
        before = dict(snapshot(50), className="Duelist", weaponSet=1, unsupported=[], operands={})
        scan = dict(before=before, warnings=[], slots=[dict(slot="Ring 2", query=QUERY)])
        with (patch("poegraph.trade_advice._generate", return_value=scan),
              patch("poegraph.trade_advice._catalogue") as catalogue):
            report = trade_advice(None, dict(REQUEST, live=True))
            self.assertEqual(report["traderState"], "missing")
            self.assertIsNone(report["observed"])
            catalogue.assert_not_called()


@unittest.skipUnless((POB / "src/Classes/TradeQuery.lua").is_file(), "Needs pinned PoB 2")
class DesktopTraderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.exe = self.root / "example.exe"
        self.path = self.root / "Classes/TradeQuery.lua"
        self.path.parent.mkdir()
        self.original = (POB / "src/Classes/TradeQuery.lua").read_bytes()
        self.path.write_bytes(self.original)

    def test_install_is_opt_in_idempotent_reversible_and_version_checked(self):
        self.assertEqual(trader._configure(self.exe, "status"), ("off", None))
        self.assertEqual(self.original, self.path.read_bytes())
        state, folder = trader._configure(self.exe, "install")
        self.assertEqual(state, "restart")
        self.assertEqual((folder / "TradeQuery.lua.bak").read_bytes(), self.original)
        trader._configure(self.exe, "install")
        self.assertEqual(self.path.read_bytes().count(trader._START), 1)
        self.assertEqual(trader._configure(self.exe, "remove"), ("off", None))
        self.assertEqual(self.path.read_bytes(), self.original)
        self.path.write_bytes(b"custom")
        self.assertEqual(trader._configure(self.exe, "install"), ("unsupported", None))
        self.assertEqual(self.path.read_bytes(), b"custom")

    def test_real_native_queue_with_offline_responses(self):
        _, folder = trader._configure(self.exe, "install")
        lua = LuaRuntime()
        lua.globals().jsonpath = str(POB / "runtime/lua/dkjson.lua")
        lua.globals().root = str(self.root)
        lua.execute("""
            function GetScriptPath() return root end
            package.loaded.dkjson = dofile(jsonpath)
            package.loaded["Classes.TradeHelpers"] = {}
            main = {onFrameFuncs={}, api={authToken="private-value"}}
            function main.api:ValidateAuth(cb) cb(true, false) end
            launch = {}
            function LoadModule() return {} end
            function escapeGGGString(s) return s end
            function newClass(k) _G[k] = {} return _G[k] end
            function new(k) return setmetatable({}, {__index=_G[k]}) end
            function launch:DownloadPage(url, cb, args)
                local json = require "dkjson"
                local response
                if args.body then
                    local request = json.decode(args.body)
                    assert(request.query.filters.type_filters.filters.rarity.option == 'rare')
                    assert(request.sort['statgroup.0'] == 'desc')
                    response={result={'hash7'},id='abcD'}
                else
                    response={result={{id='hash7', item={name='Storm Eye', typeLine='Iron Ring',
                            rarity='Rare', ilvl=7, implicitMods={{description='Adds 1 to 4 Physical Damage to Attacks'}},
                            explicitMods={{description='+20 to maximum Life'}}},
                        listing={account={name='Tester#0001'},whisper='private-value',
                            price={amount=1,currency='exalted'}}}}}
                end
                cb({header='HTTP/1.1 200',body=json.encode(response)})
            end
        """)
        lua.execute((POB / "src/Classes/TradeQueryRateLimiter.lua").read_text("utf8"))
        lua.execute((POB / "src/Classes/TradeQueryRequests.lua").read_text("utf8"))
        lua.execute(self.path.read_text("utf8"))
        lua.execute('new("TradeQuery"):TradeQuery({})')
        tick = lua.globals().main.onFrameFuncs.BuildAtlasTrader
        with ThreadPoolExecutor(max_workers=1) as pool:
            tick()
            self.assertEqual(trader._status(folder), "ready")
            queries = trade_listings._searches([dict(slot="Ring 2", query=QUERY)], SLOTS[:1], "exalted", 1)
            for verify in (False, True):
                future = pool.submit(trader.request, self.exe, "Test League", list(queries.values()), verify=verify)
                for _ in range(100):
                    tick()
                    if future.done():
                        break
                    time.sleep(.04)
                if not future.done():
                    # Stop the wait if a regression prevents the extension from replying.
                    info = trader._read(folder / "request.json", 131072)
                    if info:
                        (folder / (info["id"] + ".json")).write_text("{}")
                batch, = future.result(timeout=2)
                self.assertNotIn("private-value", json.dumps(batch))
                if verify:
                    self.assertEqual(batch["ids"], ["hash7"])
                    self.assertEqual(batch["search"], "abcD")
                else:
                    self.assertEqual(batch["items"][0]["text"], RING["text"])
            self.assertEqual(list(folder.glob("*.json")), [folder / "status.json"])
