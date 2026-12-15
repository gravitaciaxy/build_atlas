"""Opt-in online verification, outside normal discovery. No files are written."""
from hashlib import sha256
import json
import unittest
from urllib.request import Request, urlopen

from poegraph.luautil import runtime
from poegraph.reconciliation_sources import ARC, COIN_LEVELS, EXPORT_RULES, SOURCES, STARTS, TREE_STATS
from poegraph.store import encode


def _read(key):
    source = SOURCES[key]
    request = Request(source["url"], headers={"User-Agent": "Build-Atlas-Data-Review"})
    with urlopen(request, timeout=30) as response:
        contents = response.read()
    if sha256(contents).hexdigest() != source["sha256"]:
        raise ValueError(f"{key}: file checksum differs from pinned export")
    if source["url"].endswith(".json"):
        return json.loads(contents)
    # Only an exact match to the pinned blob can reach the Lua reader.
    return runtime().execute(contents.decode("utf-8-sig"))


def check_template(test, rows, stat):
    _, index, template = EXPORT_RULES[stat]
    record = rows[index]
    test.assertEqual(list(record.stats.values()), [stat])
    rule = record[1][1]
    test.assertEqual((rule.limit[1][1], rule.limit[1][2]), (1, 1 if stat == ARC else "#"))
    test.assertIsNone(rule[1])
    test.assertEqual(rule.text, template)


class SourceChecks(unittest.TestCase):
    def test_coin_levels_and_full_records(self):
        pob = _read("pobCoins")
        previous = _read("coinsPrevious")
        levels = {code: mod.level for code, mod in pob.items()}
        self.assertEqual(len(levels), 319)
        self.assertEqual(levels, {code: previous[code]["required_level"] for code in levels})
        self.assertEqual(COIN_LEVELS, {k: v["required_level"] for k, v in previous.items()
                                       if v["domain"] == "assassin_coin" and v["required_level"] > 1})
        before = {k: previous[k] for k in COIN_LEVELS}
        del previous
        current = _read("coinsCurrent")
        after = {k: current[k] for k in COIN_LEVELS}
        self.assertEqual({k: dict(v, required_level=1) for k, v in before.items()}, after)
        for key, rows in (("coinsPrevious", before), ("coinsCurrent", after)):
            self.assertEqual(sha256(encode(rows).encode()).hexdigest(), SOURCES[key]["subsetSha256"])

    def test_tree_nodes_and_raw_stats(self):
        for name, stats in TREE_STATS.items():
            tree = _read(name)["passives"]
            for code, (skill, stat, value) in stats.items():
                node = tree[str(skill)]
                self.assertEqual((node["hash"], node["id"], node["stats"][stat]), (skill, code, value))
            if name == "tree05":
                classes = _read("ascendancies05")
                for code, (skill, internal, title, alias) in STARTS.items():
                    node = tree[str(skill)]
                    self.assertTrue(node["is_ascendancy_starting_node"])
                    self.assertEqual((node["hash"], node["id"], node["ascendancy"], node["name"], node["stats"]),
                                     (skill, code, internal, alias, {}))
                    self.assertFalse(classes[internal]["disabled"])
                    self.assertEqual(classes[internal]["name"], title)

    def test_templates_in_first_10_export(self):
        for key in ("stat10", "passive10"):
            records = _read(key)
            for stat, (source, _, _) in EXPORT_RULES.items():
                if key == source:
                    check_template(self, records, stat)


if __name__ == "__main__":
    unittest.main()
