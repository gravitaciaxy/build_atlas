import json
import os
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from poegraph.i18n import CYRILLIC, english
from poegraph.store import DB, ROOT, connect, latest
from poegraph.theorycraft import _measurement, compare_supports, probes


DEMO = (ROOT / "data/example.xml").read_text("utf8")
REQUEST = dict(build=DEMO, group=1, supports=["Lightning Attunement", "Chain I"])


def snapshot(dps=10, **extra):
    return dict(identity=({}, []), stats={"CombinedDPS": dps}, disabled=False, applied=["existing"],
                warnings=[], crosscheck={"checks": [{"stat": "CombinedDPS", "ok": True}], "failed": []}) | extra


class TrialTests(unittest.TestCase):
    def test_inactive_links_warnings_and_unverified_values_get_no_gain(self):
        trial = snapshot(20, applied=["existing", "new"])
        self.assertEqual(_measurement(snapshot(), trial, "new")["change"], 100)
        for base in (snapshot(0), snapshot(warnings=["warning"]),
                     snapshot(crosscheck={"checks": [], "failed": []})):
            self.assertNotIn("change", _measurement(base, trial, "new"))
        for applied in (["existing"], ["new"]):
            row = _measurement(snapshot(), snapshot(applied=applied), "new")
            self.assertFalse(row["applied"])
            self.assertNotIn("stats", row)
        for change in (dict(level=99), dict(identity=({}, [1])), dict(mainGroup=3), dict(enemyLevel=1)):
            with self.assertRaises(ValueError):
                _measurement(snapshot(), trial | change, "new")

    def test_non_numeric_group_and_unknown_body_never_reach_the_worker(self):
        with patch("poegraph.theorycraft._calculate") as run:
            for change in (dict(group=True), dict(group=0), dict(other=0), dict(supports=[]),
                           dict(supports=["A", "A"]), dict(supports=["A", "B", "C", "D"]), dict(supports=[{}])):
                with self.assertRaises(ValueError) as err:
                    compare_supports(None, 1, REQUEST | change)
                self.assertNotRegex(english(str(err.exception)), CYRILLIC)
            run.assert_not_called()

    def test_no_partial_success_after_worker_error(self):
        with patch("poegraph.theorycraft._calculate", return_value={"results": []}):
            with self.assertRaises(RuntimeError):
                probes([DEMO])


@unittest.skipUnless(DB.is_file(), "Build graph first")
class GraphTrials(unittest.TestCase):
    def setUp(self):
        self.db = connect(readonly=True)
        self.addCleanup(self.db.close)
        self.sid = latest(self.db, "1.0")["sid"]

    def test_only_cuttable_supports_without_conflicting_families(self):
        with patch("poegraph.theorycraft._calculate") as run:
            for name in ("Rapid Attacks II", "Cyclone", "Unknown support"):
                with self.assertRaises(ValueError):
                    compare_supports(self.db, self.sid, REQUEST | dict(supports=[name]))
            run.assert_not_called()

    @unittest.skipUnless(os.name == "nt" and (ROOT / ".cache/pob/runtime/lua51.dll").is_file(),
                         "requires the pinned PoB2 Windows runtime")
    def test_real_effects_in_both_battles_and_nondefault_active_sets(self):
        root = ET.fromstring(DEMO)
        for section in ("Skills", "Config", "Items"):
            container = root.find(section)
            tag = section[:-1] + "Set" if section != "Config" else "ConfigSet"
            container.set("active" + tag, "4")
            container.find(tag).set("id", "4")
            container.insert(0, ET.Element(tag, id="1"))
        xml = ET.tostring(root, encoding="unicode")
        report = compare_supports(self.db, self.sid, dict(build=xml, group=1,
                                  supports=["Lightning Attunement", "Chain I", "Controlled Destruction"]))
        self.assertEqual(report["skill"], "Charged Slash")
        self.assertEqual(report["enemyLevels"], [17, 17])
        base, gain, neutral, incompatible = report["rows"]
        for i in range(2):
            self.assertGreater(gain["scenarios"][i]["change"], 20)
            self.assertEqual(neutral["scenarios"][i]["change"], 0)
            self.assertFalse(incompatible["scenarios"][i]["applied"])
            self.assertGreater(base["scenarios"][i]["stats"]["ManaCostPerSecond"], 0)
        self.assertNotIn("PathOfBuilding2", json.dumps(report, allow_nan=False))
