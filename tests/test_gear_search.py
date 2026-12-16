from decimal import Decimal
from itertools import product
import json
import os
import subprocess
import threading
import time
import unittest
from unittest.mock import patch

from poegraph import engine, optimizer
from poegraph.calculator import SLOTS
from poegraph.gear_search import _Ranking, _space, gear_search
from tests.test_optimizer import ARMOUR, DEMO, RING, snapshot


def request(**changes):
    return {"build": DEMO, "items": [RING, ARMOUR], "budget": 1, **changes}


def many_items():
    # 96 distinct physical loadouts, 48 cheaper duplicate purchases and 48 over budget.
    equipment = [RING, ARMOUR, dict(RING, slot="Ring 1")]
    for slot, base in (("Gloves", "Gauze Wraps"), ("Boots", "Frayed Shoes"), ("Helmet", "Brimmed Helm")):
        item = f"Rarity: Magic\n{base}\nItem Level: 7\nImplicits: 0\n+20 to maximum Life"
        equipment.append(dict(item=item, slot=slot, cost=0.1))
    return equipment + [dict(ARMOUR, item=ARMOUR["item"].replace("+35", "+30")),
                        dict(RING, cost=0.05), dict(RING, cost=5)]


def row(score=10, **changes):
    base = snapshot(score, passives=dict(paid=[10], connected=True, weapon=[0, 0, 0],
                                         spent=1, asc=0, secondary=0, extra=0))
    return {**base, **changes}


class SearchCase(unittest.TestCase):
    def test_all_twenty_rows_against_independent_enumeration(self):
        # Two prices for each of ten items. This checks the search bookkeeping,
        # not the compatibility of the text with the slot in the real engine.
        items = [dict(RING, slot=slot, cost=price) for slot in SLOTS for price in (2, 1)]
        _, unique, space = _space(items, Decimal(13))
        self.assertEqual((space["total"], space["unique"]), (59049, 1024))

        def scenarios(slots):
            # A coupled bonus, plus an infeasible pair with high apparent DPS.
            clear = 10 + sum(slots) + 35 * ({0, 3} <= slots)
            boss = 10 + sum(10 - i for i in slots) + 20 * ({6, 9} <= slots)
            return clear, boss, 50 if {1, 2} <= slots else 100

        ranking = _Ranking()
        original = [row(), row()]
        for variants in unique.values():
            slots = {(i - 1) // 2 for i in variants[0][0]}
            clear, boss, life = scenarios(slots)
            results = [row(stats=dict(TotalDPS=dps, Life=life)) for dps in (clear, boss)]
            ranking.add(variants, results, original, "TotalDPS", {"Life": 80}, True)

        # Independent oracle: rebuild every purchase explicitly, no duplicate reuse.
        expected, over, rejected = [], 0, 0
        for purchases in product((0, 1, 2), repeat=10):
            cost = sum(purchases)
            if cost > 13:
                over += 1
                continue
            slots = {i for i, price in enumerate(purchases) if price}
            clear, boss, life = scenarios(slots)
            if life < 80:
                rejected += 1
                continue
            ids = [2*i + 3 - price for i, price in enumerate(purchases) if price]
            expected.append((-min(clear, boss), cost, len(ids), ids))
        self.assertEqual(space["overBudget"], over)
        self.assertEqual(ranking.counts["accepted"], len(expected))
        self.assertEqual(ranking.counts["rejectedCount"], rejected)
        self.assertEqual(ranking.counts["cacheHits"], 59049 - over - 1024)
        actual = [(-r["score"], r["cost"], len(r["ids"]), r["ids"]) for r in ranking.ranked()]
        self.assertEqual(actual, sorted(expected)[:10])

    def test_multiple_connected_frontiers_are_deduplicated(self):
        sample = row()
        sample["level"] = 20
        sample["passives"].update(targets=[{"id": 11},{"id": 12}], refunds=[],
                                  neighbours={"11":[{"id": 13}],"12":[{"id": 13}]})
        tree = dict(mode="add", limit=3, depth=2)
        paths = optimizer.optimizer_tree.search_moves(tree, sample)
        self.assertEqual([tuple(n["id"] for n in p["path"]) if p else () for p in paths],
                         [(), (11,), (11,12), (11,13), (12,), (12,13)])
        with self.assertRaises(ValueError):
            optimizer.optimizer_tree.search_moves(dict(tree, limit=2), sample)
        for invalid in [dict(tree, depth=True), dict(tree, depth=7), dict(tree, refund=10),
                        dict(tree, mode="swap"), dict(tree, target=[])]:
            with self.assertRaises(ValueError):
                self.start(tree=invalid)

    @unittest.skipUnless(os.name == "nt" and engine._DLL.is_file(), "requires pinned Windows PoB2")
    def test_real_joint_tree_gear_search_and_fresh_pob_import(self):
        job = self.finish(self.start(items=[RING], tree=dict(mode="add", depth=2, limit=18)), timeout=360)
        self.assertEqual(job["state"], "done", job["error"])
        self.assertEqual((job["trees"],job["total"],job["accepted"]), (21,42,42))
        self.assertTrue(job["optimal"] and job["result"]["verified"] and job["result"]["code"])
        best = job["result"]["ranked"][0]
        self.assertEqual(best["ids"], [1])
        self.assertEqual([n["id"] for n in best["tree"]["path"]], [13081,44605])
        self.assertEqual(best["scenarios"][0]["passives"]["spent"], 18)
        self.assertAlmostEqual(best["score"], 41.862631, places=5)

    def setUp(self):
        self.lock = threading.BoundedSemaphore(1)

    def start(self, **args):
        return gear_search({"action": "start", "request": request(**args)}, self.lock)

    def poll(self, job, action="status"):
        return gear_search({"action": action, "id": job["id"]}, self.lock)

    def finish(self, job, timeout=10):
        deadline = time.monotonic() + timeout
        while job["state"] in ("running", "verifying", "stopping"):
            if time.monotonic() > deadline:
                self.poll(job, "cancel")
                self.fail(f"Search stalled at {job}")
            time.sleep(0.03)
            job = self.poll(job)
        json.dumps(job, allow_nan=False)
        return job

    def test_strict_input_boundaries_and_original_only_budget(self):
        with patch.object(optimizer, "_run", return_value=[[row()]]) as run:
            for invalid in (dict(items=[]), dict(items=[RING]*21), dict(budget=-1), dict(strict=0),
                            dict(tree={"mode": "add"}), dict(enemy="Elite"), dict(minima={"Fake": 0}),
                            dict(objective="Fake"), dict(items=[dict(RING, cost=1e-11)])):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    self.start(**invalid)
            run.assert_not_called()
            items = [dict(RING, slot=slot) for slot in SLOTS for _ in range(2)]
            job = self.finish(self.start(items=items, budget=0, minima={"Life": 105}))
            self.assertEqual((job["total"], job["planned"], job["overBudget"]), (59049, 1, 59048))
            self.assertEqual(job["space"]["Weapon 1"], [0, 1, 2])
            self.assertEqual((job["evaluated"], job["accepted"], job["rejectedCount"]), (1, 0, 1))
            self.assertTrue(job["complete"])
            self.assertFalse(job["optimal"] or job["result"]["verified"])
            self.assertEqual(job["unresolved"], 0)

    def test_budget_and_tiebreak_use_decimal_even_when_float_totals_coincide(self):
        items = [dict(RING, cost=1e-10), dict(ARMOUR, cost=999999999999), dict(RING, cost=0)]
        rows = [[row(5)], [row(100), row(1)], [row(101), row(102)], [row(200), row(150)]]
        rows[0].append(row(5))
        with (patch.object(optimizer, "_run", return_value=rows) as run,
              patch.object(optimizer, "_confirm", return_value={"verified": True})):
            job = self.finish(self.start(items=items, budget=10**12, enemy="Boss"))
            self.assertEqual((job["engineRuns"], job["cacheHits"]), (4, 2))
            self.assertEqual([p["ids"] for p in run.call_args.args[3]], [[], [1], [2], [2, 1]])
            report = job["result"]
            self.assertEqual([x["ids"] for x in report["ranked"]], [[2, 3], [2, 1], [2], [], [3], [1]])
            self.assertEqual(report["ranked"][0]["score"], 150)
            self.assertTrue(job["optimal"])
            job = self.finish(self.start(items=items, budget=999999999999, enemy="Boss"))
            self.assertEqual((job["planned"], job["overBudget"], job["cacheHits"]), (5, 1, 1))
            self.assertEqual(run.call_args.args[3][-1]["ids"], [2, 3])

    def test_unmeasured_candidates_never_prove_an_optimum(self):
        cases = [{"error": "item"}, {"error": "slot"}, row(warnings=["Unknown mod"]),
                 row(stats={"Life": 1}), row(crosscheck={"failed": ["Life"], "skipped": []}),
                 row(passives={**row()["passives"], "paid": [11]}), row(mainGroup=2)]
        with patch.object(optimizer, "_confirm", return_value={"verified": True}):
            for candidate in cases:
                with (self.subTest(candidate=candidate),
                      patch.object(optimizer, "_run", return_value=[[row()], [candidate]])):
                    job = self.finish(self.start(items=[RING]))
                    self.assertTrue(job["complete"] and job["result"]["verified"])
                    self.assertFalse(job["optimal"])
                    self.assertEqual((job["unresolved"], job["accepted"], job["rejectedCount"]), (1, 1, 1))
            with patch.object(optimizer, "_run", return_value=[[row()], [row(99, warnings=["Unknown mod"])]]):
                job = self.finish(self.start(items=[RING], strict=False))
                self.assertEqual((job["accepted"], job["warningCount"]), (2, 1))
                self.assertFalse(job["optimal"])

    def test_timeout_splits_batch_and_keeps_real_baseline(self):
        seen = []

        def fake(xml, other, choices, plans, *, cancel):
            if len(plans) > 2:
                raise optimizer._BatchTimeout("timeout")
            seen.extend(plan["ids"] for plan in plans)
            # The first result in batch 2 has a different skill. Never use it
            # as a reference for the last, valid loadout.
            return [[row(100, skill="Wrong")] if p["ids"] == [2] else [row(10 + len(p["ids"]))]
                    for p in plans]

        with (patch.object(optimizer, "_run", side_effect=fake),
              patch.object(optimizer, "_confirm", return_value={"verified": True})):
            job = self.finish(self.start())
            self.assertEqual(seen, [[], [1], [2], [2, 1]])
            self.assertEqual((job["retries"], job["engineRuns"], job["rejectedCount"]), (1, 4, 1))
            self.assertEqual(job["result"]["ranked"][0]["ids"], [2, 1])

    def test_unchecked_floor_prevents_claiming_optimality(self):
        unknown = row(100, crosscheck={"skipped": ["Life"], "failed": []})
        with (patch.object(optimizer, "_run", return_value=[[row()], [unknown]]),
              patch.object(optimizer, "_confirm", return_value={"verified": True})):
            job = self.finish(self.start(items=[RING], minima={"Life": 80}))
        self.assertEqual((job["accepted"], job["unresolved"]), (1, 1))
        self.assertFalse(job["optimal"])
        self.assertIn("Life", job["result"]["rejected"][0]["reasons"][0])

    def test_failed_or_unconfirmed_run_cannot_publish_partial_winner(self):
        with patch.object(optimizer, "_run", side_effect=optimizer._BatchTimeout("timeout")):
            job = self.finish(self.start(items=[RING]))
            self.assertEqual(job["state"], "failed")
            self.assertFalse(job["complete"] or job["optimal"] or job["result"])
        with (patch.object(optimizer, "_run", return_value=[[row()], [row(30)]]),
              patch.object(optimizer, "_confirm", side_effect=RuntimeError("unstable"))):
            job = self.finish(self.start(items=[RING]))
            self.assertTrue(job["complete"])
            self.assertEqual((job["state"], job["error"]), ("failed", "unstable"))
            self.assertFalse(job["optimal"] or job["result"])

    def test_cancel_while_waiting_does_not_release_someone_elses_engine(self):
        with self.lock, patch.object(optimizer, "_run") as run:
            job = self.start()
            with self.assertRaises(RuntimeError):
                self.start()
            with self.assertRaises(ValueError):
                self.poll({"id": "wrong"}, "cancel")
            self.assertEqual(self.poll(job)["state"], "running")
            stopped = self.finish(self.poll(job, "cancel"))
            self.assertEqual((stopped["state"], stopped["evaluated"]), ("cancelled", 0))
            self.assertFalse(self.lock.acquire(blocking=False))
            run.assert_not_called()

    @unittest.skipUnless(os.name == "nt" and engine._DLL.is_file(), "requires pinned Windows PoB2")
    def test_real_interrupt_then_96_unique_loadouts_and_reimport(self):
        processes = []
        launched = threading.Event()
        popen = subprocess.Popen

        def capture(*args, **kwargs):
            process = popen(*args, **kwargs)
            processes.append(process)
            launched.set()
            return process

        with patch.object(engine.subprocess, "Popen", side_effect=capture):
            job = self.start(items=many_items(), objective="Life")
            self.assertTrue(launched.wait(10))
            self.assertEqual(self.poll(job, "cancel")["state"], "stopping")
            stopped = self.finish(job)
            self.assertEqual(stopped["state"], "cancelled")
            self.assertIsNone(stopped["result"])
            self.assertFalse(stopped["optimal"])
            self.assertIsNotNone(processes[0].poll())
            self.assertTrue(self.lock.acquire(blocking=False))
            self.lock.release()

        job = self.finish(self.start(items=many_items(), objective="Life"), timeout=360)
        self.assertEqual(job["state"], "done", job["error"])
        self.assertEqual((job["total"], job["planned"], job["overBudget"]), (192, 144, 48))
        self.assertEqual((job["evaluated"], job["engineRuns"], job["cacheHits"]), (144, 96, 48))
        self.assertEqual((job["accepted"], job["rejectedCount"], job["unresolved"]), (144, 0, 0))
        self.assertTrue(job["complete"] and job["optimal"])
        result = job["result"]
        self.assertTrue(result["verified"] and result["code"])
        self.assertEqual(len(result["ranked"]), 10)
        best = result["ranked"][0]
        self.assertEqual((best["score"], best["ids"]), (451, [6, 2, 4, 5, 3, 8]))
        self.assertEqual(best["cost"], 0.65)
