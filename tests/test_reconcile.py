from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from poegraph.audit import audit
from poegraph.craft import craft_pool
from poegraph.external_effects import REVISION, VERSION
from poegraph.game_items import load
from poegraph.luautil import runtime
from poegraph.reconciliation_sources import (
    COIN_LEVELS, EXPORT_RULES, SOURCES, STARTS, TREE_STATS, coin_versions_match,
)
from poegraph.resolve_conflicts import _format_change, reconcile
from poegraph.store import DB, ROOT, Graph, connect, encode, latest
from tests.check_reconciliation_sources import check_template


class ProofTests(unittest.TestCase):
    def test_formatting_does_not_remove_logical_conditions_or_formula_brackets(self):
        skill = "AscendancyHuntress2Notable1"
        a = ["Vivid Stampede", "A (B OR C)", "Grants Skill: Vivid Stampede"]
        b = ["Vivid Stampede", "A (B OR C)", "Grants Skill: {Vivid Stampede}"]
        self.assertEqual(_format_change(skill, a, b), "skillLabel")
        for altered in ("A B OR C", "(A B) OR C", "A {B OR C}", "A (B AND C)", "A (B OR C) +1"):
            self.assertIsNone(_format_change(skill, a, [b[0], altered, b[2]]))
        self.assertIsNone(_format_change(skill, a, [b[0], b[1], "Grants Skill: {Vivid Stampede} if A"]))
        self.assertIsNone(_format_change("AscendancyMonk1Notable5",
                                         ["Name", "A", "B C"], ["Name", "A B • C"]))

    def test_partial_wrong_or_unrelated_links_do_not_close_a_gap(self):
        with tempfile.TemporaryDirectory() as work:
            db = connect(Path(work) / "sample.sqlite")
            try:
                graph = Graph()
                for code in ("A", "B", "C", "D"):
                    graph.node("external_effect:" + code, "external_effect", code,
                               {"effectId": "A" if code == "B" else code, "externalVersion": VERSION,
                                "externalRevision": REVISION,
                                "data": {"active_skill": {"id": code}, "stat_sets": [{"id": code}]}}, "test")
                graph.node("spectre:Demo", "spectre", "Demo", {"skillList": list("ABCD")}, "test")
                # Only A has the right ID, declaration position and graph edge.
                for index, code in ((1, "A"), (2, "B"), (1, "C")):
                    graph.edge("spectre:Demo", "EXACT_EFFECT_ID", "external_effect:" + code,
                               {"index": index}, "test")
                sid = graph.save(db, "1.0", "test", "test")
                report = audit(db, sid, all_gaps=True)
                item = next(x for x in report["checks"] if x["code"] == "spectre")
                self.assertEqual((item["gaps"], item["externalConfirmed"], item["unresolved"]), (1, 0, 1))
                example, = item["examples"]
                self.assertFalse(example["externalConfirmed"])
                self.assertEqual(example["evidence"], ["external_effect:A"])
                self.assertEqual(example["missing"], ["external_effect:" + k for k in "BCD"])
                self.assertEqual(report["reconciliation"]["records"], [])
            finally:
                db.close()


@unittest.skipUnless(DB.is_file(), "Build the pinned graph first")
class ReconciliationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = connect(readonly=True)
        cls.addClassCleanup(cls.db.close)
        cls.sid = latest(cls.db, "1.0")["sid"]
        cls.full = audit(cls.db, cls.sid, all_gaps=True)
        cls.review = cls.full["reconciliation"]
        cls.records = cls.review["records"]

    def test_one_decision_per_original_pair_with_checked_sources(self):
        # A change in the IDs, field values or labels requires review even
        # if the aggregate count happens to be exactly the same.
        self.assertEqual(self.review["rawDigest"],
                         "46511f66675c0b2a5f562a9fb443e6f1350ff3ccc0f6986499838eda3fb0e961")
        self.assertEqual([self.review[k] for k in ("total", "resolved", "uncertain", "unreviewed")],
                         [313, 313, 0, 0])
        pairs = [(r["id"], r["other"]) for r in self.full["discrepancies"]]
        for group in self.full["repoeDifferences"]:
            self.assertEqual(group["count"], len(group["examples"]))
            pairs.extend((r["id"], r["other"]) for r in group["examples"])
        self.assertEqual(len(set(pairs)), 313)
        self.assertCountEqual(pairs, [(r["id"], r["other"]) for r in self.records])
        ids = {k for r in self.records for k in (r["id"], r["other"], *r["evidence"])}
        found = {row[0] for row in self.db.execute(
            "SELECT id FROM nodes WHERE sid=? AND id IN (SELECT value FROM json_each(?))",
            (self.sid, encode(sorted(ids))))}
        self.assertEqual(ids - found, set())
        self.assertEqual(Counter(r["rule"] for r in self.records),
                         dict(coin_floor=280, coin_disabled=2, coin_version_change=17, energy_blade=2,
                              snare=2, brinerot_text=1, pin_cap=1, pierce_text=6, unused_boss=2))
        self.assertEqual(set(self.review["sources"]), {"coinsCurrent", "coinsPrevious", "pobCoins"})
        for r in self.records:
            self.assertTrue(r["used"] and r["evidence"], r["id"])
            self.assertEqual(r["status"], "resolved")

    def test_all_coin_thresholds_against_the_raw_archives_and_filter(self):
        file = ROOT / ".cache/pob/src/Data/ModAssassinCoin.lua"
        self.assertEqual(sha256(file.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
                         SOURCES["pobCoins"]["sha256"])
        pob = runtime().execute(file.read_text(encoding="utf-8-sig"))
        raw = load("mods")
        pool = load("mods_by_base")["Coin"]["default"]
        coins = [r for r in self.records if r["field"] == "level"]
        self.assertEqual(len(coins), 299)
        disputed = []
        for r in coins:
            key = r["id"].removeprefix("mod:AssassinCoin:")
            mod = raw[key]
            self.assertEqual(r["other"], "game_mod:" + key)
            self.assertEqual(r["pob"], pob[key].level)
            self.assertEqual(r["external"], mod["required_level"])
            self.assertEqual(r["used"]["weight"], pob[key].weightVal[1])
            self.assertEqual(r["used"]["weight"], mod["spawn_weights"][0]["weight"])
            actual = pool["mods"][mod["generation_type"]].get(mod["type"], {}).get(key)
            self.assertEqual(actual, 1 if r["used"]["weight"] else None)
            difference = [i for i in range(1, 101) if (r["pob"] <= i) != (r["external"] <= i)]
            if difference:
                self.assertEqual(r["rule"], "coin_version_change")
                self.assertEqual(r["used"]["previousLevel"], COIN_LEVELS[key])
                self.assertEqual(r["used"]["previousLevel"], r["pob"])
                self.assertEqual(r["used"]["catalogueLevel"], r["external"])
                self.assertEqual(set(r["used"]["sourceKeys"]), set(self.review["sources"]))
                self.assertEqual(r["used"]["disputedRange"], [min(difference), max(difference)])
                self.assertIsNone(r["used"]["gameLevel"])
                # See docs/reconciliation.md for the independently observed
                # PoE2DB table and the exact normalization of the 17 matches.
                lines = "".join(pob[key][i] for i in range(1, len(pob[key]) + 1))
                disputed.append((r["external"], pob[key].type, "".join(lines.split())))
            else:
                self.assertNotIn("disputedRange", r["used"])
        self.assertEqual(len(disputed), len(COIN_LEVELS))
        self.assertEqual(sha256(encode(sorted(disputed)).encode()).hexdigest(),
                         "6a2110b9cde57c6ff2f8e382fb2723fff531d5d1d330e7fe6af7904c4c03e299")
        # Check both sides of each discontinuity, including the zero-weight rows.
        for base in pool["bases"]:
            for level in (1, 74, 75, 76, 77, 78, 79, 100):
                result = craft_pool(self.db, self.sid, "base:Prospero's Coin:" + base.split("/")[-1], level)
                present = {m["id"] for m in result["mods"]}
                for row in coins:
                    threshold = row["used"]["minItemLevel"]
                    self.assertEqual(row["id"] in present, threshold is not None and threshold <= level, row["id"])

    def test_coin_version_proof_requires_every_field_of_all_17_mods(self):
        nodes = {"game_mod:" + key: dict(raw, externalVersion=SOURCES["coinsCurrent"]["version"])
                 for key, raw in load("mods").items() if key in COIN_LEVELS}
        self.assertTrue(coin_versions_match(nodes))
        key = "game_mod:AssassinCoinTurtleCharm1"
        record = nodes.pop(key)
        self.assertFalse(coin_versions_match(nodes))
        for change in (dict(externalVersion="new"), dict(required_level=75), dict(stats=[]), dict(name="new")):
            nodes[key] = {**record, **change}
            self.assertFalse(coin_versions_match(nodes))

    def test_dated_export_rules_are_reproducible_from_matching_local_blobs(self):
        for key in ("stat10", "passive10"):
            source = SOURCES[key]
            file = ROOT / ".cache/pob/src/Data/StatDescriptions" / source["url"].rsplit("/", 1)[-1]
            raw = file.read_bytes().replace(b"\r\n", b"\n")
            self.assertEqual(sha256(raw).hexdigest(), source["sha256"])
            rows = runtime().execute(raw.decode("utf-8-sig"))
            for stat, (source_key, _, _) in EXPORT_RULES.items():
                if key == source_key:
                    check_template(self, rows, stat)

    def test_identity_templates_and_unused_entries_are_scoped(self):
        blades = [r["used"] for r in self.records if r["rule"] == "energy_blade"]
        self.assertEqual({b["alias"] for b in blades}, {"Energy Blade"})
        self.assertEqual(len({b["baseTypeId"] for b in blades}), 2)
        self.assertEqual({b["itemClass"] for b in blades}, {"One Hand Sword", "Two Hand Sword"})
        for r in self.records:
            used = r["used"]
            if r["field"] == "stats":
                self.assertEqual(used["text"], r["external"][1])
                self.assertTrue(r["evidence"][0].startswith("description:"))
            if r["rule"] == "pin_cap":
                self.assertEqual((used["percentPerEnemy"], used["capPercent"]), (10, 50))
            if r["rule"] == "snare":
                self.assertEqual((used["statId"], used["value"]), ("local_apply_snare_on_hit", 1))
                self.assertIsNone(used["modifierScope"])
            if r["rule"] == "unused_boss":
                self.assertEqual(used["bosses"], [])
                self.assertEqual(used["excluded"], r["external"])

    def test_unseen_values_are_not_silently_accepted(self):
        coin = next(r for r in self.records if r["rule"] == "coin_version_change")
        cap = next(r for r in self.full["discrepancies"] if r["id"] == "passive:physical34")
        unknown = dict(cap, external=[cap["name"], cap["external"][1].replace("50%", "60%")])
        conflicts = {("level", "AssassinCoin", 76, 7): [(coin["id"], coin["other"])]}
        result = reconcile(self.db, self.sid, {coin["id"]: coin["name"]}, conflicts, [unknown])
        self.assertEqual((result["total"], result["unreviewed"]), (2, 2))
        self.assertTrue(all(r["used"] is None and r["rule"] == "unknown" for r in result["records"]))

    def test_full_export_includes_each_gap_and_keeps_raw_counts(self):
        expected = dict(gem=8, skill=3, craft=1, verisium=11, equipment=14, implicit=2, minion=11, spectre=440)
        actual = {}
        refs = set()
        for row in self.full["checks"]:
            items = row["examples"]
            self.assertEqual(len({x["id"] for x in items}), row["gaps"], row["code"])
            self.assertEqual(row["total"] - row["linked"], row["gaps"])
            self.assertEqual(row["gaps"] - row["externalConfirmed"], row["unresolved"])
            self.assertEqual(sum(x["externalConfirmed"] for x in items), row["externalConfirmed"])
            for entry in items:
                if entry["externalConfirmed"]:
                    self.assertTrue(entry["evidence"] and not entry["missing"])
                refs.update(entry["evidence"])
            if row["externalConfirmed"]:
                actual[row["code"]] = row["externalConfirmed"]
            if row["code"] in ("spectre", "minion", "verisium"):
                self.assertEqual(sum(len(x["evidence"]) for x in items),
                                 {"spectre": 1775, "minion": 27, "verisium": 38}[row["code"]])
        self.assertEqual(actual, expected)
        found = {r[0] for r in self.db.execute(
            "SELECT id FROM nodes WHERE sid=? AND id IN (SELECT value FROM json_each(?))",
            (self.sid, encode(sorted(refs))))}
        self.assertEqual(refs - found, set())

    def test_default_report_limits_examples_only(self):
        brief = audit(self.db, self.sid)
        self.assertEqual(brief["reconciliation"], self.review)
        for summary, full in zip(brief["checks"], self.full["checks"], strict=True):
            self.assertLessEqual(len(summary["examples"]), 4)
            self.assertTrue(all(set(r) == {"id", "name"} for r in summary["examples"]))
            self.assertEqual({**summary, "examples": []}, {**full, "examples": []})
        json.dumps(brief, allow_nan=False)

    def test_archived_text_uses_only_the_reviewed_same_revision(self):
        versions = {
            "v0.24.0": dict(archive_format=66, archive_ascendancy=4,
                            archive_owl_feathers=1, archive_reservation=1),
            "v0.25.0": dict(archive_pierce=6, archive_pin_cap=1, archive_brinerot=1),
        }
        for version, rules in versions.items():
            sid, = self.db.execute("""SELECT sid FROM snapshots WHERE pob=?
                                      ORDER BY sid DESC LIMIT 1""", (version,)).fetchone()
            report = audit(self.db, sid)
            review = report["reconciliation"]
            self.assertEqual((review["resolved"], review["uncertain"], review["unreviewed"]),
                             (sum(rules.values()), 0, 0))
            self.assertEqual(Counter(r["rule"] for r in review["records"]), rules)
            formats = Counter()
            for record in review["records"]:
                used = record["used"]
                self.assertEqual(used["revision"], version)
                self.assertEqual(used["source"], "pob")
                if record["rule"] == "archive_format":
                    formats[used["format"]] += 1
                    continue
                code = record["id"].removeprefix("passive:")
                for key in used["sourceKeys"]:
                    self.assertEqual(review["sources"][key], SOURCES[key])
                if code in STARTS:
                    self.assertEqual((used["skill"], used["ascendancyId"], used["ascendancyName"],
                                      used["startNodeName"]), STARTS[code])
                    self.assertEqual(used["referenceText"], record["pob"][0])
                    self.assertEqual(used["startNodeName"], record["external"][0])
                    self.assertIn("ascendancy:" + record["pob"][0], record["evidence"])
                    continue
                tree = "tree05" if version == "v0.24.0" else "tree10"
                self.assertEqual((used["skill"], used["statId"], used["rawValue"]), TREE_STATS[tree][code])
                self.assertEqual(used["referenceText"], record["external"][1])
                if tree == "tree05":
                    expected = ("add_one", 2, 3) if record["rule"] == "archive_owl_feathers" else ("negate", -20, 20)
                    self.assertEqual((used["operator"], used["rawValue"], used["displayValue"]), expected)
                    self.assertTrue(record["evidence"][-1].startswith("description:stat_descriptions:"))
                else:
                    key, index, template = EXPORT_RULES[used["statId"]]
                    self.assertEqual(used["templateIndex"], index)
                    self.assertEqual(used["sourceKeys"], [tree, key])
                    self.assertEqual(used["referenceText"], template.format(used["rawValue"]))
            if version == "v0.24.0":
                self.assertEqual(formats, dict(lineBreaks=58, skillLabel=2, plural=2, bullets=4))
            # A change in one observed value invalidates the historical review.
            changed = report["discrepancies"]
            changed[0] = dict(changed[0], external=[*changed[0]["external"], "New condition"])
            self.assertEqual(reconcile(self.db, sid, {}, {}, changed)["unreviewed"], len(changed))
