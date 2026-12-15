"""The offline planner must use the exact endgame cohort or abstain."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from poegraph.passive_meta import SNAPSHOT, _aggregate, passive_meta
from tools.update_passive_meta import Catalogue, from_pob, main


class GuideSampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(SNAPSHOT.read_text("utf8"))
        cls.catalogue = Catalogue()
        cls.knight = next(g for g in cls.data["guides"] if g["skill"] == "Cyclone"
                          and g["ascendancy"] == "Knight" and "RaidDex" in g["author"])

    def test_published_trees_are_connected_in_current_pob(self):
        heroes = set()
        for guide in self.data["guides"]:
            with self.subTest(source=guide["url"]):
                self.assertEqual(self.catalogue.validate(deepcopy(guide)), guide)
                self.assertTrue(guide["url"].startswith("https://"))
                self.assertTrue(guide["gems"])
                self.assertLessEqual(guide["date"], self.data["date"])
                heroes.add(guide["className"])
        self.assertEqual(len(heroes), 10)

    def test_precise_matching(self):
        self.assertIsNone(_aggregate(self.data, "Duelist", None, "Cyclone"))
        self.assertIsNone(_aggregate(self.data, "Duelist", "Knight", "Spark"))
        self.assertIsNone(_aggregate(self.data, "Mercenary", "Knight", "Cyclone"))
        self.assertIsNone(_aggregate(self.data, "Duelist", "Knight", "Cyclone Strike"))
        self.assertIsNone(_aggregate(dict(self.data, treeVersion="0_5"), "Duelist", "Knight", "Cyclone"))
        self.assertEqual(_aggregate(self.data, "Ranger", "None", "ICE SHOT")["ascendancy"], "Deadeye")
        master = _aggregate(self.data, "Duelist", "Master at Arms", "Cyclone")
        self.assertGreaterEqual(master["count"], 2)
        self.assertNotIn(36189, master["nodes"])  # Bannerlord belongs to Knight.
        self.assertIn(50042, master["nodes"])

    def test_guide_shares_and_choices(self):
        sample = _aggregate(self.data, "Duelist", "Knight", "Cyclone")
        self.assertEqual(sample["count"], 2)
        self.assertEqual(len(sample["trees"]), len(sample["sources"]))
        self.assertEqual(sample["nodes"][36189], 0.5)
        self.assertEqual(sample["nodes"][7040], 1)
        self.assertNotIn(50986, sample["nodes"])  # Free class start.
        self.assertNotIn(63526, sample["attributes"])  # Authors disagree.
        self.assertEqual(sample["attributes"][49657], "Strength")
        self.assertEqual(sample["gems"][0], "Close Combat II")
        self.assertIn("Balanced Longsword", sample["items"])

    def test_reject_incompatible_sources(self):
        for change in ({"ascendancy": "Master at Arms"}, {"level": 26}, {"nodes": [1]},
                       {"attributes": {"36189": "str"}}, {"nodes": self.knight["nodes"] + [999999]}):
            with self.assertRaises(ValueError):
                self.catalogue.validate(dict(self.knight, **change))

    def export(self):
        nodes = ",".join(map(str, self.knight["nodes"]))
        return f"""<PathOfBuilding2>
        <Build level="90" className="Duelist" ascendClassName="Knight" targetVersion="0_1"
               mainSocketGroup="1" accountName="PrivateAccount"/>
        <Tree activeSpec="2">
          <Spec treeVersion="0_5"/>
          <Spec treeVersion="1_0" classId="3" ascendClassId="2" nodes="{nodes}">
            <Overrides><AttributeOverride strNodes="49657"/></Overrides>
          </Spec>
        </Tree>
        <Skills><Skill enabled="true">
          <Gem nameSpec="Cyclone"/><Gem nameSpec="Momentum"/>
          <Gem nameSpec="Impale" enabled="false"/><Gem nameSpec="PrivateNote"/>
        </Skill></Skills><Notes>PrivateData</Notes>
        </PathOfBuilding2>"""

    def test_local_sample_is_offline_private_and_atomic(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "sample.xml"
            out = Path(temp) / "sample.json"
            path.write_text(self.export(), "utf8")
            with (patch("tools.update_passive_meta.LOCAL", out),
                  patch("tools.update_passive_meta.refresh", side_effect=AssertionError),
                  patch("poegraph.passive_meta.LOCAL", out),
                  patch("sys.argv", ["tool", "--pob", str(path), str(path)])):
                main()
                saved = out.read_text("utf8")
                self.assertNotIn("Private", saved)
                rows = json.loads(saved)["guides"]
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["gems"], ["Momentum"])
                self.assertEqual(rows[0]["attributes"], {"49657": "str"})
                # The same public tree imported locally cannot vote twice.
                self.assertEqual(passive_meta("Duelist", "Knight", "Cyclone")["count"], 2)
                path.write_text(self.export().replace('classId="3"', 'classId="1"'), "utf8")
                with self.assertRaises(ValueError):
                    main()
                self.assertEqual(out.read_text("utf8"), saved)
                out.write_text("{", "utf8")
                self.assertEqual(passive_meta("Duelist", "Knight", "Cyclone")["count"], 2)

    def test_local_exports_require_current_tree_and_main_skill(self):
        for source in (self.export().replace("1_0", "0_5"),
                       self.export().replace("Cyclone", "Unknown"),
                       self.export().replace('mainSocketGroup="1"', 'mainSocketGroup="2"')):
            with self.assertRaises(ValueError):
                from_pob(self.catalogue, source, self.data["date"])


if __name__ == "__main__":
    unittest.main()
