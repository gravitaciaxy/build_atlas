import json
import unittest
from contextlib import closing

from poegraph.adaptive import _candidates, _effect, _gem
from poegraph.campaign_plans import campaign_plans
from poegraph.mechanics_query import support_checks
from poegraph.store import connect, latest


class CampaignRoutes(unittest.TestCase):
    def test_graph_supports_every_campaign_stage(self):
        with closing(connect(readonly=True)) as db:
            sid = latest(db, "1.0")["sid"]
            classes = {name for name, in db.execute(
                "SELECT name FROM nodes WHERE sid=? AND kind='class'", (sid,))}
            book = campaign_plans(db, sid)
            self.assertEqual(set(book["routes"]), classes)
            aliases = {token: json.loads(raw).get("aliases", [token]) for token, raw in db.execute(
                "SELECT name,props FROM nodes WHERE sid=? AND kind='skill_type'", (sid,))}
            for name, route in book["routes"].items():
                levels = [step["level"] for step in route["stages"]]
                self.assertEqual(levels, sorted(set(levels)))
                self.assertEqual((len(levels), levels[0]), (4, 1))
                for step in route["stages"]:
                    for group in step["groups"]:
                        with self.subTest(hero=name, group=group):
                            main = book["gems"][group[0]]
                            self.assertFalse(main["support"])
                            self.assertLessEqual(main["level"], step["level"])
                            gems = [_gem(db, sid, {"nameSpec": n})[1] for n in group]
                            options = {g["name"] for _, g, _ in _candidates(db, sid, gems[0], [])}
                            self.assertLessEqual(set(group[1:]), options)
                            self.assertEqual(len({g["gemFamily"] for g in gems[1:]}), len(gems)-1)
                            effects = [(g["grantedEffectId"], _effect(db, sid, g["grantedEffectId"])) for g in gems]
                            _, checks = support_checks(effects[0][1], effects[1:], aliases)
                            self.assertTrue(all(c["compatible"] for c in checks))
