"""Parse public guide fixtures offline and verify against the pinned PoB tree."""
import json
import unittest

from poegraph.guide_sources import (Catalogue, PICKER, SANCTUM, SANCTUM_INDEX,
                                    discover, discover_picker, sanctum_guide)
from poegraph.passive_meta import SNAPSHOT


class SourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalogue()
        cls.guide = next(g for g in json.loads(SNAPSHOT.read_text("utf8"))["guides"]
                         if g["ascendancy"] == "Knight" and g["skill"] == "Cyclone")
        cls.ids = cls.guide["nodes"]
        cls.attr = next(n for n in cls.ids if cls.cat.tree.nodes[n].isAttribute)
        ordinary = [str(n) for n in cls.ids if not cls.cat.tree.nodes[n].ascendancyName]
        ascendancy = [str(n) for n in cls.ids if cls.cat.tree.nodes[n].ascendancyName]
        cls.assets = ('"cyclone-knight":{order:' + json.dumps(ordinary, separators=(",", ":"))
                      + ',ascOrder:' + json.dumps(ascendancy, separators=(",", ":"))
                      + ',attr:{' + str(cls.attr) + ':"dex"},stages:[{w1:["r","Balanced Longsword"]}]}')
        cls.page = """<script src="/assets/index-test.js"></script>
            Duelist / Knight · 1.0 league starter outline. 1.0 tree.
            Updated Dec 14, 2026. 97 points Level 90
            <strong>Shroud: Utility</strong><ul class="gem-list"><li>Shroud · level 20</li></ul>
            <strong>Cyclone: Main clear</strong><ul class="gem-list">
            <li>Cyclone · level 20</li><li>Rage II (support) · level 1</li></ul>"""

    def test_sanctum_discovers_only_selected_public_guides(self):
        pages = [SANCTUM + "/b/" + key for key in ("skip", "malformed", "cyclone-knight")]
        urls = pages + [pages[-1], "https://example.org/b/foreign", SANCTUM + "/b/../account"]
        calls, errors = [], []

        def fetch(url):
            calls.append(url)
            return {SANCTUM_INDEX: "".join("<loc>" + u + "</loc>" for u in urls),
                    pages[1]: self.page, pages[2]: self.page,
                    SANCTUM + "/assets/index-test.js": self.assets}[url]

        guides = list(discover(self.cat, fetch, select=lambda u: u != pages[0],
                               error=lambda u, exc: errors.append(u)))
        self.assertEqual(errors, [pages[1]])
        self.assertEqual(calls, [SANCTUM_INDEX, pages[1], SANCTUM + "/assets/index-test.js", pages[2]])
        self.assertEqual(len(guides), 1)
        self.assertEqual(guides[0]["nodes"], sorted(self.ids))
        self.assertEqual(guides[0]["skill"], "Cyclone")
        self.assertEqual(guides[0]["attributes"], {str(self.attr): "dex"})
        self.assertEqual(guides[0]["items"], ["Balanced Longsword"])
        self.assertEqual(guides[0]["gems"], ["Rage II"])

    def test_sanctum_rejects_mismatches_and_ambiguous_gems(self):
        for text in (self.page.replace("1.0 league", "0.5 league"),
                     self.page.replace(" / Knight ", " / Master at Arms ")):
            with self.assertRaises(ValueError):
                sanctum_guide(self.cat, text, self.assets)
        self.assertIsNone(sanctum_guide(self.cat, self.page.replace("Utility", "Main skill"),
                                       self.assets))

    def picker(self, *, change=None, title="Cyclone and Charged Slash", icon="Cyclone.webp"):
        planner = "https://maxroll.gg/poe2/planner/fixture"
        card = (f"id: 'dual', name: '{title}', className: 'Duelist', ascendancy: 'Knight',\n"
                f"    skillIcon: '{icon}', label: 'Author · Guide', url: '{planner}', "
                "type: 'Planner', patch: '1.0'")
        gems = {s: {"name": s} for s in ("Cyclone", "Charged Slash", "Rage II", "Momentum")}
        stage = {"level": 90, "name": "Endgame", "gear": {"slots": {"weapon": 0}},
                 "skills": [{"gems": [[s], ["Rage II"], ["Momentum"]]}
                            for s in ("Charged Slash", "Cyclone")],
                 "tree": {"version": "poe2-1.0", "classId": 3, "ascendancyId": 2,
                          "nodes": self.ids + [99999], "sets": {"99999": 1},
                          "choices": {str(self.attr): 1}}}
        stage["tree"].update(change or {})
        records = {"dual": {"saved": "2026-12-14", "url": planner, "stages": [stage],
                            "items": [{"name": "Balanced Longsword"}]}}
        return {PICKER + "/poe2/builds-ssf.js": card, PICKER + "/poe2/builds-trade.js": "",
                PICKER + "/poe2/planner-data.js": "window.poe2Gems = " + json.dumps(gems)
                + ";\nwindow.poe2PlannerData = " + json.dumps(records)}

    def test_picker_does_not_download_unselected_stages(self):
        files = self.picker()
        del files[PICKER + "/poe2/planner-data.js"]
        self.assertEqual(list(discover_picker(self.cat, files.__getitem__, select=lambda _: False)), [])

    def test_picker_matches_main_skill_and_excludes_set_points(self):
        row, = discover_picker(self.cat, self.picker().__getitem__)
        self.assertEqual(row["skill"], "Cyclone")
        self.assertEqual(row["gems"], ["Rage II", "Momentum"])
        self.assertEqual(row["nodes"], sorted(self.ids))
        self.assertEqual(row["attributes"], {str(self.attr): "dex"})
        self.assertEqual(row["items"], ["Balanced Longsword"])
        self.assertEqual(row["url"], PICKER + "/builds/dual/")

    def test_picker_excludes_uncertain_or_incompatible_builds(self):
        files = self.picker(icon="unrelated.webp")
        self.assertEqual(list(discover_picker(self.cat, files.__getitem__)), [])
        for change in ({"classId": 1}, {"version": "poe2-0.5"}, {"ascendancyId": 1}):
            errors = []
            rows = list(discover_picker(self.cat, self.picker(change=change).__getitem__,
                                        error=lambda url, exc: errors.append(url)))
            self.assertEqual(rows, [])
            self.assertEqual(errors, [PICKER + "/builds/dual/"])


if __name__ == "__main__":
    unittest.main()
