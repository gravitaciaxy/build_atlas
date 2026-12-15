import json
import unittest

from poegraph.extra_guides import INDEX, NINTH_INDEX, discover, discover_ninth


SITE = "https://poe2source.com/build-guides/"


class Catalogue:
    # Sorceress illustrates the difference between PoB slot 6 and game ID 7.
    classes = {("Sorceress", "Stormweaver"): (6, 1, 7, "Sorceress1")}

    def validate(self, row):
        if row["skill"] != "Spark" or len(row["nodes"]) != 84:
            raise ValueError("Invalid fixture")
        return row


def fixture(slug="new-spark", level=87):
    build = {
        "name": "Level and swap", "game": "poe2", "className": "Sorceress",
        "ascendClassName": "Stormweaver", "mainSkill": {"name": "Ember Fusillade"},
        "tree": {"specs": []}, "skills": {"skillSets": []},
        "gear": {"activeItemSetId": "1", "items": [{"slot": "Helmet", "baseType": "Crown"}],
                 "itemSets": []},
    }
    stats = {}
    for i, title, lvl in ((1, "Early Maps", 69), (2, "Final Build", level)):
        build["tree"]["specs"].append({
            "index": i, "title": title, "treeVersion": "1_0", "classId": 7, "ascendClassId": 1,
            "nodes": list(range(1, 87)), "weaponSet1": [85], "weaponSet2": [86],
            "attributeChoices": {"strength": [5], "dexterity": [85], "intelligence": [32, 86]},
        })
        stats[title.lower()] = {"mainSkill": "Spark", "level": lvl}
        build["skills"]["skillSets"].append({
            "id": str(i), "title": title, "groups": [{
                "isMain": True, "enabled": True, "activeGemIndex": 1,
                "gems": [{"name": "Spark", "enabled": True}, {"name": "Support", "enabled": True},
                         {"name": "Disabled", "enabled": False}],
            }],
        })
        build["gear"]["itemSets"].append({
            "id": str(i), "title": title, "items": "$b:props:build:gear:items" if i == 1 else [
                {"slot": "Weapon 1", "baseType": "Wand"},
                {"slot": "Weapon 1 Swap", "baseType": "Staff"}],
        })
    return {"build": build, "guideStats": {"stages": stats}, "madeFor": "1.0",
            "subtitle": "by Test Author", "savedAt": "2026-12-15", "guideSlug": slug}


def page(data):
    stream = json.dumps(data, separators=(",", ":"))
    return "".join(f"<script>self.__next_f.push({json.dumps([1, chunk])})</script>"
                   for chunk in (stream[:17], stream[17:]))


class ExtraGuideTests(unittest.TestCase):
    def test_public_links_only_select_and_validate_stage(self):
        index = f"""
            <a href="/build-guides/ignored"></a>
            <a href="/builds/private"></a>
            <a href="//other.invalid/build-guides/host"></a>
            <a href="/build-guides/../account"></a>
            <a href="{SITE}new-spark/"></a>
            <a href="/build-guides/new-spark"></a>"""
        calls = []

        def fetch(url):
            calls.append(url)
            return index if url == INDEX else page(fixture())

        row, = discover(Catalogue(), fetch, select=lambda url: not url.endswith("ignored"))
        self.assertEqual(calls, [INDEX, SITE + "new-spark"])
        self.assertEqual((row["skill"], row["level"]), ("Spark", 87))
        self.assertEqual(row["items"], ["Wand"])
        self.assertEqual(row["gems"], ["Support"])
        self.assertEqual(row["attributes"], {"5": "str", "32": "int"})
        self.assertEqual(row["nodes"], list(range(1, 85)))
        self.assertEqual(row["author"], "Test Author (PoE Source)")

    def test_same_level_prefers_more_shared_nodes_and_resolves_gear(self):
        data = fixture()
        data["guideStats"]["stages"]["early maps"]["level"] = 87
        data["build"]["tree"]["specs"][1]["weaponSet2"].append(81)
        pages = {INDEX: '<a href="/build-guides/new-spark">', SITE + "new-spark": page(data)}
        row, = discover(Catalogue(), pages.__getitem__)
        self.assertEqual(row["items"], ["Crown"])

    def test_malformed_page_does_not_block_another_guide_or_add_duplicate_votes(self):
        names = ["bad", "leveling", "old", "wrong", "unknown", "main", "mirror"]
        rows = {slug: fixture(slug) for slug in names}
        rows["leveling"]["guideStats"]["stages"]["final build"]["level"] = 79
        rows["old"]["madeFor"] = "0.5"
        rows["wrong"]["build"]["tree"]["specs"][1]["classId"] = 6
        rows["unknown"]["build"]["tree"]["specs"][1]["nodes"].pop(0)
        pages = {SITE + slug: page(row) for slug, row in rows.items()}
        pages[SITE + "bad"] = "<script>throw new Error()</script>"
        pages[INDEX] = "".join(f'<a href="{SITE}{name}">' for name in names)
        errors = []
        row, = discover(Catalogue(), pages.__getitem__, error=lambda url, exc: errors.append(url))
        self.assertEqual(row["url"], SITE + "main")
        self.assertEqual(errors, [SITE + x for x in ("bad", "wrong", "unknown")])


NINTH = "https://ninthskygames.com/en/poe2/guides/"


def ninth_set(name, extra, *, main=True):
    return {"name": name, "pob": {
        "className": "Sorceress", "ascendancy": "Stormweaver",
        "classId": 7, "ascendClassId": 1, "level": 92, "treeVersion": "1_0",
        "nodes": [str(i) for i in range(1, 85)] + [str(extra)],
        "slots": [{"slot": "Helmet", "item": {"base": "Crown"}}],
        "skills": [{"main": main, "enabled": True, "gems": [
            {"name": "Spark", "enabled": True, "support": False},
            {"name": "Support", "enabled": True, "support": True},
            {"name": "Other", "enabled": True, "support": False},
        ]}],
    }}


def ninth_page(variants):
    return ('<script type="application/ld+json">{"dateModified":"2026-12-13"}</script>'
            + page({"variants": variants}))


class NinthTests(unittest.TestCase):
    def test_only_shared_tree_across_final_pair(self):
        pages = {
            NINTH_INDEX: '<a href="/en/poe2/guides/spark-maps"><a href="/en/poe2/guides/skip">',
            NINTH + "spark-maps": ninth_page([
                ninth_set("Act 3 · Weapon set 1", 87),
                ninth_set("Final · Weapon set 1", 85, main=False),
                ninth_set("Final · Weapon set 2", 86),
            ]),
        }
        calls = []

        def fetch(url):
            calls.append(url)
            return pages[url]

        row, = discover_ninth(Catalogue(), fetch, select=lambda url: not url.endswith("skip"))
        self.assertEqual(calls, [NINTH_INDEX, NINTH + "spark-maps"])
        self.assertEqual(row["nodes"], list(range(1, 85)))
        self.assertEqual(row["gems"], ["Support"])
        self.assertEqual(row["items"], ["Crown"])
        self.assertEqual(row["date"], "2026-12-13")

    def test_old_ambiguous_and_partial_builds_do_not_vote(self):
        old = ninth_set("Build", 85)
        old["pob"]["treeVersion"] = "0_4"
        unmarked = [ninth_set("Weapon set 1 · Spark", 85, main=False),
                    ninth_set("Weapon set 2 · Comet", 86, main=False)]
        conflict = [ninth_set("Weapon set 1", 85), ninth_set("Weapon set 2", 86)]
        conflict[1]["pob"]["skills"][0]["gems"][0]["name"] = "Comet"
        pages = {
            NINTH + "old": ninth_page([old]),
            NINTH + "mixed": ninth_page(unmarked),
            NINTH + "different": ninth_page(conflict),
            NINTH + "partial": ninth_page([ninth_set("Weapon set 1", 85)]),
            NINTH + "spark-setup": ninth_page(unmarked),
        }
        pages[NINTH_INDEX] = "".join(f'<a href="{url}">' for url in pages)
        errors = []
        row, = discover_ninth(Catalogue(), pages.__getitem__, error=lambda url, exc: errors.append(url))
        self.assertEqual(row["url"], NINTH + "spark-setup")
        self.assertFalse(errors)
