import base64
import gzip
import json
import unittest
from unittest.mock import patch

from poegraph.i18n import CYRILLIC, english
from poegraph.optimizer import OBJECTIVES
from poegraph.store import ROOT
from poegraph.trade_advice import _compare, _objective, _shortlist, _slots, _unique_url, trade_advice


REQUEST = dict(build=(ROOT / "data/example.xml").read_text("utf8"), need="выживаемость",
               league="Conquerors of Wraeclast", budget=1, currency="exalted")


def snapshot(score, **extra):
    return dict(stats={"TotalEHP": score, "Life": 100}, level=17, requiredLevel=10, disabled=False,
                skill="Charged Slash", items={"Belt": "Old Belt"}, enemyLevel=17,
                crosscheck={"skipped": [], "failed": []}, warnings=[], **extra)


class TradeAdviceTests(unittest.TestCase):
    def test_goal_language_and_fallback(self):
        examples = {"хочу повысить выживаемость": "TotalEHP", "SURVIVABILITY": "TotalEHP",
                    "эффективное здоровье": "TotalEHP", "больше урона": "TotalDPS",
                    "ХП": "Life", "энергощит": "EnergyShield", "energy shield": "EnergyShield",
                    "Урон со временем": "TotalDot", "DoT DPS": "TotalDot", "Full DPS": "FullDPS",
                    "хочу быстрее бегать": "EffectiveMovementSpeedMod", "Скорость бега": "EffectiveMovementSpeedMod",
                    "Средний урон за действие": "AverageDamage", "Макс. физический удар": "PhysicalMaximumHitTaken",
                    "Max physical hit taken": "PhysicalMaximumHitTaken"}
        for text, key in examples.items():
            with self.subTest(text=text):
                self.assertEqual(_objective(text, "Life"), key)
        for key in OBJECTIVES:
            self.assertEqual(_objective(" ", key), key)
            self.assertEqual(_objective(key, None), key)

    def test_reject_ambiguous_or_malformed_requests_before_pob(self):
        with patch("poegraph.trade_advice._generate") as worker:
            for change in ({"need": "урон и выживаемость"}, {"need": "какая-то цель"}, {"need": "x" * 161},
                           {"need": []}, {"need": ""}, {"strict": 0}, {"enemy": "elite"},
                           {"minima": {"invalid": 9}}, {"currency": "fake"}, {"budget": 0},
                           {"league": "../Standard"}, {"url": "https://example.org"}):
                with self.subTest(change=change):
                    with self.assertRaises(ValueError) as err:
                        trade_advice(None, {**REQUEST, **change})
                    self.assertNotRegex(english(str(err.exception)), CYRILLIC)
            worker.assert_not_called()

    def test_slot_cost_order_and_requirements(self):
        before = {"stats": {"Life": 200, "FireResist": 75, "TotalDPS": 10},
                  "items": {"Belt": "B", "Ring 1": "A", "Weapon 1": "C"}}
        query = {"stats": [{"filters": [{"id": "test"}]}]}
        slots = _slots([
            dict(slot="Belt", query=query, without=dict(Life=175, TotalDPS=10, FireResist=64, ReqDex=15, Dex=12)),
            dict(slot="Ring 1", query=query, without=dict(Life=190, TotalDPS=10)),
            dict(slot="Weapon 1", query=query, without=dict(Life=200)),
            dict(slot="Ring 2", query=query, without=before["stats"]),
            dict(slot="Weapon 2", error="empty")
        ], before, "Life", "Test")
        self.assertEqual([s["slot"] for s in slots], ["Ring 2", "Ring 1", "Belt", "Weapon 1", "Weapon 2"])
        self.assertEqual(slots[2]["needs"], {"FireResist": 11, "Dex": 3})
        self.assertEqual(slots[2]["contribution"], 25)
        self.assertTrue(slots[3]["skillRisk"])
        self.assertNotIn("url", slots[4])

    def test_only_improvements_passing_constraints_and_both_encounters(self):
        items = [dict(name=str(i), slot="Belt", cost=price, item="Rarity: Magic\nRawhide Belt")
                 for i, price in enumerate((1, 0.8, 0.9, 0.3, 0.2, 0.1, 0.7))]
        rows = [[snapshot(a, enemy="None"), snapshot(b, enemy="Boss")] for a, b in
                [(10, 9), (50, 8), (9, 11), (20, 15), (15, 20), (35, 40), (25, 30), (23, 24)]]
        rows[5][0]["warnings"] = ["unsupported"]
        rows[6][1]["stats"]["Life"] = 20
        rows[7][0]["skill"] = "Other skill"
        with patch("poegraph.optimizer._run", return_value=rows) as worker:
            report = _compare(b"a", b"b", items, "TotalEHP", {"Life": 50}, True, "Boss", rows[0][0])
        self.assertEqual([p["ids"] for p in worker.call_args.args[3]], [[]] + [[i] for i in range(1, 8)])
        self.assertEqual(report["baseline"], 9)
        self.assertEqual([(i["cost"], i["score"]) for i in report["upgrades"]], [(0.3, 15), (0.9, 15)])
        self.assertEqual(len(report["rejected"]), 3)
        self.assertEqual(report["upgrades"][0]["scenarios"][1]["enemy"], "Boss")
        self.assertEqual(report["upgrades"][0]["scenarios"][1]["enemyLevel"], 17)

    def test_preview_orders_by_simulation_then_price_and_never_awards_a_score(self):
        items = [dict(slot="Belt", item=str(i), cost=c) for i, c in enumerate([1, 0.9, 0.8, 0.7])]
        args = (b"example", items, "Life", {"ColdResist": 10}, True, 2)
        with patch("poegraph.trade_advice._generate", return_value={"preview": [14, False, 21, 21]}) as worker:
            picks, total = _shortlist(*args)
        self.assertEqual(picks, [items[3], items[2]])
        self.assertEqual(total, 4)
        self.assertEqual(worker.call_args.args[1]["minima"], {"ColdResist": 10})
        self.assertTrue(all("score" not in p for p in picks))
        with patch("poegraph.trade_advice._generate", side_effect=RuntimeError):
            self.assertEqual(_shortlist(*args), (items[:2], 0))

    def test_link_does_not_send_build_or_template(self):
        url = _unique_url(dict(name="Example", base="Iron Ring", item="secret"), "My League", 17, 7, "exalted")
        prefix, token = url.rsplit("/", 1)
        self.assertEqual(prefix, "https://www.pathofexile.com/trade2/search/poe2/My%20League")
        query = json.loads(gzip.decompress(base64.urlsafe_b64decode(token)))
        self.assertEqual((query["name"], query["type"]), ("Example", "Iron Ring"))
        self.assertEqual(query["filters"]["req_filters"]["filters"]["lvl"]["max"], 17)
        self.assertEqual(query["filters"]["trade_filters"]["filters"]["price"], {"option": "exalted", "max": 7})
        self.assertNotIn("secret", str(query))

    def test_league_without_snapshot_keeps_weighted_searches(self):
        before = dict(snapshot(50), className="Duelist", weaponSet=1, unsupported=[], operands={})
        scan = dict(before=before, warnings=[], slots=[dict(slot="Belt", query={"stats": [{"filters": [1]}]})])
        with (patch("poegraph.trade_advice._generate", return_value=scan),
              patch("poegraph.trade_advice._catalogue", return_value={}),
              patch("poegraph.trade_advice.candidates") as shortlist):
            report = trade_advice(None, REQUEST)
        self.assertIsNone(report["observed"])
        self.assertIn("url", report["slots"][0])
        self.assertEqual(report["upgrades"], [])
        shortlist.assert_not_called()
