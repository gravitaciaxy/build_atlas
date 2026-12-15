import base64
import sqlite3
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET
import zlib

from poegraph.leveling import passive_route
from poegraph.store import DB, ROOT, Graph, _SCHEMA, connect


def build(ids="", *, class_id=3, extra=""):
    return ('<PathOfBuilding2><Build level="17" targetVersion="0_1"/><Tree>'
            f'<Spec classId="{class_id}" treeVersion="1_0" nodes="{ids}">{extra}</Spec>'
            '</Tree></PathOfBuilding2>')


class SharedTreeTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(_SCHEMA)
        graph = Graph()
        for i, name in [(3, "Duelist"), (9, "Mercenary"), (2, "Ranger")]:
            graph.node("class:" + name, "class", name, {"integerId": i}, "test")

        def node(i, name, stat="", **props):
            graph.node(f"passive:{i}", "passive", name,
                       {"skill": i, "stats": [stat] if stat else [], **props}, "test")

        node(1, "Start", classesStart=["Duelist", "Mercenary"])
        node(2, "Attribute", "+5 to any Attribute", isAttribute=True)
        node(3, "Attack Speed", "3% increased Attack Speed")
        node(4, "Strike", "10% increased Attack Damage", isNotable=True)
        node(5, "Safe", "20% increased Armour", isNotable=True)
        node(6, "Other start", classesStart=["Ranger"])
        node(7, "Wrong route", "35% increased Attack Damage", isNotable=True)
        node(8, "Socket", isJewelSocket=True)
        node(9, "Keystone", isKeystone=True)
        node(10, "Ascendancy", ascendancyName="Knight")
        node(11, "Locked", unlockConstraint={"nodes": [999]})
        node(12, "Choice", isMultipleChoice=True)
        node(13, "Armour Break", "Break 50% increased Armour", isNotable=True)
        node(14, "Spell", "20% increased Spell Damage", isNotable=True)
        node(15, "Second neighbour")
        node(16, "Third neighbour")
        for a, b in [(2, 1), (2, 3), (4, 3), (2, 5), (1, 13), (3, 14), (15, 5), (15, 16)] + [
                (a, b) for x in (6, 8, 9, 10, 11, 12) for a, b in [(1, x), (x, 7)]]:
            graph.edge(f"passive:{a}", "CONNECTED_TO", f"passive:{b}", source="test")
        graph.save(self.db, "1.0", "test", "test")
        points = {i: (i * 10, -i * 2) for i in range(1, 17)}
        self.enterContext(patch("poegraph.leveling._tree_data", return_value=({"3": "3", "8": "9"}, {}, points)))

    def route(self, source, **params):
        return passive_route(self.db, {"build": source, **params})

    def test_from_start_then_continue_from_paid_node(self):
        route = self.route(build())
        self.assertEqual([s["id"] for s in route["path"]], [2, 3, 4])
        self.assertEqual(route["fromName"], "Duelist")
        self.assertEqual(route["focus"], "melee")
        self.assertEqual(route["goal"], "Strike")
        self.assertEqual(self.route(build("1,2,3"))["path"], route["path"][-1:])
        self.assertEqual(self.route(build("1,2,3,4"))["path"], [])

    def test_exact_neighbor_maps_only_the_requested_step_even_for_another_focus(self):
        route = self.route(build("1,2"), nodeId=3, focus="defense")
        self.assertEqual((route["fromId"], route["fromName"]), (2, "Attribute"))
        self.assertEqual(route["goal"], "Attack Speed")
        self.assertEqual(route["path"], [{"id": 3, "name": "Attack Speed", "graphId": "passive:3",
                                          "stats": ["3% increased Attack Speed"]}])
        self.assertIn([2, 3], route["map"]["edges"])
        nodes = {p["id"]: p for p in route["map"]["nodes"]}
        self.assertTrue(nodes[2]["owned"])
        self.assertFalse(nodes[3]["owned"])
        self.assertEqual(self.route(build("1,2,3"), nodeId=4)["fromId"], 3)

    def test_invalid_exact_step_never_falls_back_to_another_node(self):
        for node_id in (None, True, 3.0, "3", [], {}, 0, 1, 2, 4, 6, 8, 9, 10, 11, 12, 999):
            with self.subTest(node_id=node_id):
                result = self.route(build("1,2"), nodeId=node_id)
                self.assertEqual(result["path"], [])
                self.assertTrue(result["reason"])
                self.assertNotIn("map", result)
        self.assertEqual(self.route(build(), nodeId=2)["path"], [])  # Attribute choice
        specialized = build("1,2,3", extra='<WeaponSet2 nodes="3"/>')
        for node_id in (3, 4):  # A weapon node or a node accessible only through it
            self.assertEqual(self.route(specialized, nodeId=node_id)["path"], [])

    def test_map_only_contains_real_shared_connections_within_two_hops(self):
        area = self.route(build("1,2"))["map"]
        nodes = {p["id"]: p for p in area["nodes"]}
        self.assertEqual(set(nodes), {1, 2, 3, 4, 5, 13, 14, 15})
        self.assertEqual({i for i, p in nodes.items() if p["owned"]}, {1, 2})
        self.assertTrue(nodes[4]["notable"])
        self.assertFalse(nodes[3]["notable"])
        self.assertEqual(area["edges"], [[1, 2], [1, 13], [2, 3], [2, 5], [3, 4], [3, 14], [5, 15]])
        specialized = build("1,2,5", extra='<WeaponSet2 nodes="5"/>')
        self.assertNotIn(5, [p["id"] for p in self.route(specialized)["map"]["nodes"]])

    def test_active_spec_compressed_export_and_guided_route(self):
        xml = build("1,2,3,4").replace("<Tree>", '<Tree activeSpec="2">').replace(
            "</Tree>", '<Spec classId="3" treeVersion="1_0" nodes="2"/></Tree>')
        source = base64.urlsafe_b64encode(zlib.compress(xml.encode())).decode()
        route = self.route(source, target=build("1,2,5"))
        self.assertEqual([s["id"] for s in route["path"]], [5])
        self.assertEqual(route["fromId"], 2)
        self.assertEqual(self.route(source, target=build("1,2,4"))["path"], [])
        self.assertEqual(self.route(source, target=build("1,2"))["path"], [])

    def test_focus_and_excluded_shortcuts(self):
        self.assertEqual(self.route(build(), focus="defense")["goal"], "Safe")
        self.assertEqual(self.route(build(), focus="spell")["goal"], "Spell")
        self.assertEqual(self.route(build(), focus="attack")["goal"], "Strike")
        for blocked in (8, 9, 10, 11, 12):
            with self.subTest(blocked=blocked):
                self.assertEqual(self.route(build(), target=build(f"1,{blocked},7"))["path"], [])

    def test_weapon_points_cannot_extend_a_shared_route(self):
        specialized = build("1,2,3", extra='<WeaponSet2 nodes="3"/>')
        self.assertEqual(self.route(specialized)["path"], [])
        target = build("1,2,3,4", extra='<WeaponSet3 nodes="4"/>')
        self.assertEqual(self.route(build(), target=target)["path"], [])

    def test_invalid_or_incompatible_inputs_have_explanations(self):
        for params in ({"build": "broken"}, {"build": build("9999")}, {"build": build("3")},
                       {"build": build("1,6")}, {"target": build("2,5", class_id=8)},
                       {"target": "invalid"}, {"focus": "invalid"}, {"focus": [1]},
                       {"build": build().replace('treeVersion="1_0"', 'treeVersion="0_5"')}):
            with self.subTest(params=params):
                result = passive_route(self.db, {"build": build(), **params})
                self.assertEqual(result["path"], [])
                self.assertEqual(result["goal"], "")
                self.assertTrue(result["reason"])


@unittest.skipUnless(DB.is_file() and (ROOT / ".cache/pob/src/TreeData/1_0/tree.lua").is_file(),
                     "requires the local PoE 2 1.0 graph and bundled tree")
class LocalTreeTests(unittest.TestCase):
    def test_identical_attack_speed_names_do_not_replace_a_distant_hash(self):
        db = connect(readonly=True)
        self.addCleanup(db.close)
        source = build("59915")
        route = passive_route(db, {"build": source, "nodeId": 97})
        self.assertEqual((route["fromId"], route["fromName"]), (59915, "Attack Damage"))
        self.assertEqual([step["id"] for step in route["path"]], [97])
        self.assertEqual(route["goal"], "Attack Speed")
        self.assertIn([97, 59915], route["map"]["edges"])
        self.assertEqual(passive_route(db, {"build": source, "nodeId": 14254})["path"], [])

    def test_actual_class_variants_and_demo(self):
        db = connect(readonly=True)
        self.addCleanup(db.close)
        demo = (ROOT / "data/example.xml").read_text(encoding="utf-8")
        plan = passive_route(db, {"build": demo})
        self.assertEqual([s["id"] for s in plan["path"]], [13081, 44605])
        self.assertEqual(plan["goal"], "Guts and Glory")
        self.assertIn("15% increased Attack Damage", plan["path"][-1]["stats"])
        early = passive_route(db, {"build": build()})
        self.assertEqual([s["id"] for s in early["path"]], [59915, 97, 14254, 13081, 44605])
        self.assertEqual(early["path"][0]["name"], "Attack Damage")
        area = early["map"]
        nodes = {p["id"]: p for p in area["nodes"]}
        self.assertLessEqual(len(nodes), 60)
        self.assertEqual(nodes[50986]["name"], "Duelist")
        self.assertEqual((nodes[50986]["x"], nodes[50986]["y"]), (1.95, 1469.82))
        self.assertEqual((nodes[44605]["x"], nodes[44605]["y"]), (436.013, 2764.008))
        self.assertIn([13081, 44605], area["edges"])
        self.assertEqual(nodes[44605]["stats"], early["path"][-1]["stats"])
        mercenary = passive_route(db, {"build": build(class_id=8)})
        self.assertEqual(mercenary["path"][0]["name"], "Projectile Damage")
        self.assertEqual(mercenary["goal"], "Remorseless")
        self.assertEqual(passive_route(db, {"build": build(), "target": demo})["goal"], "Untouchable")

    def test_saving_progress_moves_the_next_step_and_then_the_goal(self):
        db = connect(readonly=True)
        self.addCleanup(db.close)
        hero = ET.parse(ROOT / "data/example.xml").getroot()
        spec = hero.find("Tree/Spec")
        for node, goal in [(13081, "Guts and Glory"), (44605, "Armed to the Teeth")]:
            spec.set("nodes", spec.get("nodes") + "," + str(node))
            result = passive_route(db, {"build": ET.tostring(hero, encoding="unicode")})
            self.assertEqual(result["fromId"], node)
            self.assertEqual(result["goal"], goal)
            self.assertNotIn(node, [s["id"] for s in result["path"]])

    def test_target_attribute_choices_and_internal_class_key(self):
        db = connect(readonly=True)
        self.addCleanup(db.close)
        source = build(class_id=8).replace("<Spec ", '<Spec classInternalId="3" ')
        target = build("59779,42350,61438,28510,56910",
                       extra='<Overrides><AttributeOverride strNodes="42350,61438" dexNodes="28510" '
                             'intNodes=""/></Overrides>')
        route = passive_route(db, {"build": source, "target": target})
        self.assertEqual([s["name"] for s in route["path"]],
                         ["Armour and Evasion", "Strength", "Strength", "Dexterity", "Untouchable"])
        self.assertEqual(route["path"][3]["stats"], ["+5 to Dexterity"])
