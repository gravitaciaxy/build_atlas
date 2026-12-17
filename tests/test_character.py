import copy
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from poegraph.calculator import calculate
from poegraph.character import (MAX_JSON, _prepare_character, import_character,
                                import_character_json, select_group)


ROOT = Path(__file__).resolve().parents[1]
DEMO = (ROOT / "data/example.xml").read_text("utf8")


def fixture():
    # Synthetic GGG response. These passive IDs are the local example's path.
    hashes = [int(s) for s in ET.fromstring(DEMO).find("Tree/Spec").get("nodes").split(",")]
    def item(name, slot, *implicit):
        return {"name": "", "typeLine": name, "baseType": name, "rarity": "Normal",
                "inventoryId": slot, "ilvl": 10, "note": "DO_NOT_FORWARD",
                "implicitMods": [{"description": mod} for mod in implicit]}
    def level(value):
        return [{"name": "Level", "values": [[str(value), 0]]}]
    return {"character": {
        "name": "DO_NOT_FORWARD", "league": "DO_NOT_FORWARD", "realm": "poe2",
        "id": "DO_NOT_FORWARD", "class": "Duelist", "level": 17,
        "passives": {"hashes": hashes, "specialisations": {"set1": [], "set2": []},
                     "skill_overrides": {"42350": {"name": "Strength"}, "61438": {"name": "Strength"},
                                         "28510": {"name": "Dexterity"}},
                     "jewel_data": {}, "quest_stats": ["+30 to Spirit"]},
        "jewels": [],
        "equipment": [item("Bastard Sword", "Weapon"), item("Amber Amulet", "Amulet", "+12 to Strength"),
                      item("Iron Ring", "Ring", "Adds 1 to 4 Physical Damage to Attacks")],
        "skills": [{"typeLine": "Charged Slash", "properties": level(5), "socketedItems": [
            {"typeLine": "Rapid Attacks I", "support": True, "properties": level(1)}
        ]}],
    }}


class CharacterSchemaTests(unittest.TestCase):
    def test_free_quest_override_is_not_a_passive_node(self):
        hero = fixture()["character"]
        p = hero["passives"]
        p["hashes"].append(61559)
        reward = dict(id="QuestFlagRewardPassiveTattoo2_2Used", isFree=True, name="Cold Tattoo",
                      stats=["+5% to [Resistances|Cold Resistance]"], ignored="DO_NOT_FORWARD")
        p["skill_overrides"]["61559"] = reward
        clean, _ = _prepare_character(hero)
        self.assertNotIn(61559, clean["passives"]["hashes"])
        self.assertNotIn("61559", clean["passives"]["skill_overrides"])
        self.assertEqual(clean["questOptions"], {"Tasalio's Test": reward["stats"]})
        self.assertNotIn("DO_NOT_FORWARD", json.dumps(clean))
        for bad in (dict(isFree=False), dict(isFree=1), dict(id="OtherPassive"),
                    dict(stats=[42]), dict(stats=["x" * 2048])):
            p["skill_overrides"]["61559"] = dict(reward, **bad)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                _prepare_character(hero)
        p["hashes"].remove(61559)
        p["skill_overrides"]["61559"] = reward
        with self.assertRaisesRegex(ValueError, "Награда"):
            _prepare_character(hero)

    def test_null_reward_override_is_not_a_passive_or_a_choice(self):
        hero = fixture()["character"]
        passive = hero["passives"]
        passive["hashes"].append(22820)
        passive["skill_overrides"]["22820"] = None
        clean, _ = _prepare_character(hero)
        self.assertEqual(clean["questFlags"], {"Medallion": True})
        self.assertNotIn("22820", clean["passives"]["skill_overrides"])
        self.assertNotIn(22820, clean["passives"]["hashes"])
        passive["skill_overrides"]["42350"] = None
        with self.assertRaises(ValueError):
            _prepare_character(hero)

    def test_only_quest_flags_leave_the_passive_list(self):
        hero = fixture()["character"]
        passive = hero["passives"]
        original = list(passive["hashes"])
        passive["hashes"].extend([17386, 34570, 46213, 13254, 53403, 999999])
        clean, _ = _prepare_character(hero)
        self.assertEqual(clean["passives"]["hashes"], original + [13254, 53403, 999999])
        self.assertEqual(set(clean["questFlags"]), {"Beira", "King In The Mists", "Candlemass"})
        passive["specialisations"]["set2"].append(14354)
        with self.assertRaisesRegex(ValueError, "Награда"):
            _prepare_character(hero)

    def test_non_game_fields_excluded_and_missing_ids_remain_distinct(self):
        source = fixture()
        original = copy.deepcopy(source)
        clean, _ = _prepare_character(source)
        self.assertNotIn("DO_NOT_FORWARD", json.dumps(clean))
        self.assertEqual(source, original)
        self.assertEqual(len({i["id"] for i in clean["equipment"]}), 3)
        self.assertEqual(clean["equipment"][0]["frameType"], 0)
        self.assertEqual(_prepare_character(source["character"])[0], clean)

    def test_invalid_inputs_never_reach_pob(self):
        with patch("poegraph.character._calculate") as worker:
            for bad in ({"characters": []}, {}, {"character": []},
                        {"character": {"name": "just a list entry", "level": 2, "class": "Ranger"}},
                        {"character": {**fixture()["character"], "level": True}},
                        {"character": {**fixture()["character"], "level": 101}},
                        {"character": {**fixture()["character"], "skills": [{"typeLine": "A\0B"}]}},
                        {"character": {**fixture()["character"], "passives": {"hashes": [1, 1]}}},
                        {"character": {**fixture()["character"], "passives": {"hashes": [], "hashes_ex": []}}},
                        {"character": {**fixture()["character"], "equipment": [{"inventoryId": "Weapon"}]}},
                        {"character": {**fixture()["character"], "skills": [{}]}}):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    import_character(bad)
            for bad in (b"\x80", b"[]" + b" " * MAX_JSON, "bad", "https://example.org/", b'{"a":1}'):
                with self.assertRaises(ValueError):
                    import_character_json(bad)
            worker.assert_not_called()

    def test_duplicate_slot_and_malformed_property(self):
        hero = fixture()["character"]
        hero["equipment"].append(hero["equipment"][0])
        with self.assertRaisesRegex(ValueError, "слот"):
            _prepare_character(hero)
        hero["equipment"].pop()
        hero["skills"][0]["properties"][0]["values"] = [[{}, 0]]
        with self.assertRaises(ValueError):
            _prepare_character(hero)

    def test_invalid_and_disabled_groups(self):
        with patch("poegraph.character.calculate") as run:
            for invalid in (False, 0, "1", 2, -1):
                with self.assertRaises(ValueError):
                    select_group(DEMO, invalid)
            for changed in (DEMO.replace('enabled="true"', 'enabled="false"'),
                            DEMO.replace('set1="true"', 'set1="false"')):
                with self.assertRaisesRegex(ValueError, "отключена"):
                    select_group(changed, 1)
            run.assert_not_called()

    def test_removed_groups_do_not_shift_the_selector_or_promote_a_support(self):
        root = ET.fromstring(DEMO)
        skills = root.find("Skills/SkillSet")
        main = skills.find("Skill")
        skills.insert(0, ET.Element("Skill", enabled="true", removed="true"))
        with patch("poegraph.character.calculate", return_value={"before": {"mainGroup": 1}}) as run:
            select_group(ET.tostring(root, encoding="unicode"), 1)
            run.assert_called_once()
            main.find("Gem").set("enabled", "false")
            with self.assertRaisesRegex(ValueError, "отключена"):
                select_group(ET.tostring(root, encoding="unicode"), 1)
            main.find("Gem").set("enabled", "true")
            root.find("Items/ItemSet").set("weaponSet", "3")
            main.set("set2", "false")
            with self.assertRaisesRegex(ValueError, "отключена"):
                select_group(ET.tostring(root, encoding="unicode"), 1)
            run.assert_called_once()


@unittest.skipUnless(os.name == "nt" and (ROOT / ".cache/pob/runtime/lua51.dll").is_file(),
                     "requires the pinned PoB2 Windows runtime")
class PoBImportTests(unittest.TestCase):
    def test_knight_import_keeps_grants_once_with_supports_and_null_reward(self):
        hero = fixture()["character"]
        hero.update({"class": "Duelist2", "level": 31})
        passive = hero["passives"]
        passive["hashes"].extend([3731, 36189, 22820])
        passive["skill_overrides"].update({
            "36189": {"name": "Bannerlord of the Vaal"}, "22820": None})
        hero["equipment"].append({
            "inventoryId": "Belt", "name": "Keelhaul", "typeLine": "Linen Belt",
            "rarity": "Unique", "grantedSkills": [
                {"name": "Grants Skill", "values": [["Level 6 Geyser", 25]]}]})
        hero["skills"][:0] = [
            {"typeLine": "Vaal Standard", "inventoryId": "AscendancySkills",
             "properties": [{"name": "Level", "values": [["9", 0]]}],
             "socketedItems": [{"typeLine": "Magnified Area I", "support": True}]},
            {"typeLine": "Geyser", "inventoryId": None,
             "properties": [{"name": "Level", "values": [["6", 0]]}]}]
        result = import_character(hero)
        self.assertEqual(result["ascendancy"], "Knight")
        self.assertIn("Medallion", " ".join(result["warnings"]))
        self.assertNotIn("Medallion", result["questRewards"])
        self.assertEqual(result["groups"][result["mainGroup"] - 1]["name"], result["skill"])
        groups = ET.fromstring(result["build"]).findall("Skills/SkillSet/Skill")
        for name, origin in [("Vaal Standard", "Tree:36189"), ("Geyser", "Item:")]:
            matches = [group for group in groups if group.find("Gem").get("nameSpec") == name]
            self.assertEqual(len(matches), 1)
            self.assertTrue(matches[0].get("source", "").startswith(origin))
        self.assertIn(["Vaal Standard", "Magnified Area I"], [g["gems"] for g in result["groups"]])

    def test_campaign_hash_rewards_are_applied_once_on_reimport(self):
        hero = fixture()["character"]
        passive = hero["passives"]
        passive["quest_stats"] = ["20 [BrokenFace|Broken Boss Faces]"]
        def stats():
            result = import_character(hero)
            self.assertTrue(result["verified"])
            self.assertEqual((result["enemy"], result["enemyLevel"]), ("None", 17))
            return calculate(result["build"])["before"]["stats"]
        baseline = stats()
        passive["hashes"].extend([17386, 34570, 46213])
        flags = stats()
        passive["quest_stats"].extend(["+20 to maximum Life", "+10% to Cold Resistance", "+30 to Spirit"])
        both = stats()
        for field, gain in (("Life", 20), ("ColdResist", 10)):
            self.assertEqual(flags[field] - baseline[field], gain)
            self.assertEqual(both[field], flags[field])
        # CalcDefence.lua floors an otherwise empty non-overridden resource at 1.
        self.assertEqual((baseline["Spirit"], flags["Spirit"], both["Spirit"]), (1, 30, 30))

    def test_choice_rewards_survive_reimport_without_double_counting(self):
        hero = fixture()["character"]
        p = hero["passives"]
        p["quest_stats"] = ["61 [BrokenFace|Broken Boss Faces]"]
        initial = calculate(import_character(hero)["build"])["before"]["stats"]
        # The API sends these free choices as overrides, outside quest_stats.
        options = {
            7855: ("Tattoo3_2Used_", ["+5% to [Resistances|Fire Resistance]"]),
            30762: ("Tattoo1_2Used", ["+5% to [Resistances|Lightning Resistance]"]),
            61559: ("Tattoo2_2Used", ["+5% to [Resistances|Cold Resistance]"]),
            22820: ("MedallionHyenaActive", ["30% increased [Charm] Effect Duration", "+1 [Charm] Slot"]),
            52660: ("SnakeLadyPotionUsed2", ["30% increased [AilmentThreshold|Elemental Ailment Threshold]"]),
            64768: ("JusticeScaleActive1_", ["30% increased Life Recovery from [Flask|Flasks]"]),
            61963: ("Act4RakiataTotemUsed", ["+15% of [Armour|Armour] also applies to [ElementalDamage|Elemental Damage]",
                                             "Gain [Deflect|Deflection Rating] equal to 12% of [Evasion|Evasion Rating]",
                                             "12% [FasterESRechargeStart|faster start of Energy Shield Recharge]"]),
        }
        for node, (ident, lines) in options.items():
            p["hashes"].append(node)
            p["skill_overrides"][str(node)] = dict(id="QuestFlagRewardPassive" + ident, isFree=True, stats=lines)
        for include_totals in (False, True):
            if include_totals:
                p["quest_stats"].extend(options[n][1][0] for n in (7855, 30762, 61559))
            result = import_character(hero)
            self.assertTrue(result["verified"], result["warnings"])
            self.assertEqual(len(result["questRewards"]), len(options))
            snapshot = calculate(result["build"])["before"]
            allocated = ET.fromstring(result["build"]).find("Tree/Spec").get("nodes")
            self.assertTrue(set(options).isdisjoint(map(int, allocated.split(","))))
            for key in ("FireResist", "ColdResist", "LightningResist"):
                self.assertEqual(snapshot["stats"][key] - initial[key], 5)
                self.assertEqual(snapshot["resistance"]["quests"][key], 5)

    def test_unknown_free_choice_cannot_inject_stats(self):
        hero = fixture()["character"]
        p = hero["passives"]
        p["hashes"].append(7855)
        p["skill_overrides"]["7855"] = dict(id="QuestFlagRewardPassiveTattoo3_2Used_", isFree=True,
                                            stats=["+5% to Fire Resistance", "+99999 to maximum Life"])
        result = import_character(hero)
        self.assertFalse(result["verified"])
        self.assertNotIn("Ngamahu's Test", result["questRewards"])
        self.assertNotIn("99999 to maximum Life", result["build"])

    def test_character_json_and_group_change_roundtrip(self):
        data = fixture()
        result = import_character_json(json.dumps(data).encode("utf-8-sig"))
        self.assertNotIn("DO_NOT_FORWARD", json.dumps(result))
        self.assertTrue(result["verified"])
        self.assertEqual(result["className"], "Duelist")
        self.assertEqual(result["level"], 17)
        self.assertEqual(result["items"]["Weapon 1"], "Bastard Sword")
        self.assertEqual(result["items"]["Ring 1"], "Iron Ring")
        self.assertEqual(result["items"]["Amulet"], "Amber Amulet")
        self.assertEqual(result["mainGroup"], 1)
        self.assertEqual(result["groups"][0]["gems"], ["Charged Slash", "Rapid Attacks I"])
        root = ET.fromstring(result["build"])
        self.assertEqual(root.find("Skills/SkillSet/Skill/Gem").get("level"), "5")
        nodes = set(map(int, root.find("Tree/Spec").get("nodes").split(",")))
        self.assertTrue(set(data["character"]["passives"]["hashes"]).issubset(nodes))
        changed = select_group(result["build"], 2)["build"]
        self.assertEqual(root.find("Build").get("mainSocketGroup"), "1")
        after = calculate(changed)["before"]
        self.assertEqual(after["skill"], "Sword Slash")
        self.assertEqual(after["stats"]["Str"], 38)
        self.assertEqual(after["stats"]["Dex"], 21)
        self.assertEqual(after["stats"]["Spirit"], 30)

    def test_ascendancy_missing_items_and_unknown_gems_are_visible(self):
        hero = fixture()["character"]
        hero["class"] = "Knight"
        hero["passives"]["hashes"].remove(29328)
        hero["passives"]["specialisations"]["set1"].append(29328)
        hero["equipment"].append({"name": "", "typeLine": "Unrecognised Base", "frameType": 0,
                                  "inventoryId": "Helm", "ilvl": 10})
        hero["skills"].append({"typeLine": "Unrecognised Gem", "properties": []})
        result = import_character(hero)
        self.assertEqual(result["ascendancy"], "Knight")
        spec = ET.fromstring(result["build"]).find("Tree/Spec")
        self.assertEqual(spec.find("WeaponSet1").get("nodes"), "29328")
        self.assertNotIn("варианты узлов", " ".join(result["warnings"]))
        self.assertNotIn("Helmet", result["items"])
        self.assertIn("Unrecognised Base", " ".join(result["warnings"]))
        self.assertIn("Unrecognised Gem", " ".join(result["warnings"]))
