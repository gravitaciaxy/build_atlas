import os
from pathlib import Path
import tempfile
import unittest
from xml.etree import ElementTree as ET

from poegraph.calculator import _prepare, calculate
from poegraph.progress import character_progress, progress_build
from poegraph.store import ROOT
from poegraph.tracking import Tracker
from tests.test_tracking import info, level_event, zone


HERO = {"mode": "last", "name": "Hero"}
DEMO = (ROOT / "data/example.xml").read_text("utf8")


class ProgressTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        log = Path(tmp.name) / "Client.txt"
        log.write_bytes(zone(1, "G2_9_2", 30) + info(2, "Hero (Duelist) is now level 29"))
        self.tracker = Tracker(log, Path(tmp.name) / "state.json", overlay=False)

    def test_level_and_enemy_are_independent_and_only_active_preset_changes(self):
        root = ET.fromstring(_prepare(DEMO))
        root.find("Build").attrib.update(level="80", characterLevelAutoMode="true")
        config = root.find("Config")
        config.clear()
        config.set("activeConfigSet", "2")
        for i in ("1", "2"):
            group = ET.SubElement(config, "ConfigSet", id=i)
            ET.SubElement(group, "Input", name="enemyIsBoss", string="Pinnacle")
            ET.SubElement(group, "Input", name="resistancePenalty", number="-60")
            ET.SubElement(group, "Placeholder", name="enemyLevel", number="82")
            ET.SubElement(group, "Input", name="conditionLeeching", boolean="true")
        source = ET.tostring(root)
        xml, context = progress_build(source, self.tracker, {**HERO, "mode": "local"})
        self.assertEqual(context["sourceLevel"], 80)
        self.assertEqual(context["playerLevel"], 29)
        self.assertEqual(context["enemyLevel"], 30)
        after = ET.fromstring(xml)
        self.assertEqual(after.find("Build").get("level"), "29")
        self.assertEqual(after.find("Build").get("characterLevelAutoMode"), "false")
        self.assertEqual(ET.tostring(root.find("Config/ConfigSet")), ET.tostring(after.find("Config/ConfigSet")))
        current = after.find("Config/ConfigSet[@id='2']")
        self.assertEqual({e.get("name"): e.get("string") or e.get("number") or e.get("boolean") for e in current},
                         {"enemyIsBoss": "None", "enemyLevel": "30", "resistancePenalty": "-10",
                          "conditionLeeching": "true"})
        self.assertIsNone(current.find("Placeholder"))
        for tag in ("Tree", "Items", "Skills"):
            self.assertEqual(ET.tostring(root.find(tag)), ET.tostring(after.find(tag)))

    def test_missing_paused_manual_and_older_log_never_override_actual_character(self):
        xml = _prepare(DEMO)
        for name in ("Other", "hero"):
            self.assertEqual(progress_build(xml, self.tracker, {**HERO, "name": name})[0], xml)
        signed = xml.replace(b'level="17"', b'level="31"', 1)
        self.assertEqual(progress_build(signed, self.tracker, HERO)[0], signed)
        self.tracker.change("level", 61)
        self.tracker.change("manual", "G2_10_1")
        state = character_progress(self.tracker, HERO, 17)
        self.assertEqual((state["playerLevel"], state["zoneId"]), (29, "G2_9_2"))
        self.tracker.change("auto", False)
        self.assertEqual(progress_build(xml, self.tracker, HERO)[0], xml)

    def test_endgame_hub_keeps_encounter_settings(self):
        with self.tracker.tail.path.open("ab") as log:
            log.write(zone(4, "G_Endgame_Town", 1))
        self.tracker.poll()
        state = character_progress(self.tracker, HERO, 17)
        self.assertEqual(state["name"], "The Ziggurat Refuge")
        self.assertIsNone(state["enemyLevel"])
        self.assertIsNone(state["penalty"])

    def test_hideout_is_not_act_one_and_does_not_remove_the_endgame_penalty(self):
        self.tracker.world.update(MapDecay=("Decay", 10), HideoutShoreline=("Shoreline Hideout", 1))
        with self.tracker.tail.path.open("ab") as log:
            log.write(zone(3, "MapDecay", 65) + level_event(4, "Hero (Knight)", 70)
                      + zone(5, "HideoutShoreline", 65))
        self.tracker.poll()
        root = ET.fromstring(_prepare(DEMO))
        config = root.find("Config")
        config.clear()
        group = ET.SubElement(config, "ConfigSet", id="1")
        ET.SubElement(group, "Input", name="resistancePenalty", number="-60")
        ET.SubElement(group, "Input", name="enemyIsBoss", string="Pinnacle")
        xml, context = progress_build(ET.tostring(root), self.tracker, HERO)
        self.assertEqual((context["name"], context["playerLevel"]), ("Shoreline Hideout", 70))
        self.assertEqual((context["act"], context["enemyLevel"], context["penalty"]), (None, None, None))
        after = ET.fromstring(xml)
        self.assertEqual(after.find("Build").get("level"), "70")
        self.assertEqual(ET.tostring(config), ET.tostring(after.find("Config")))

    def test_special_instances_never_pick_a_campaign_preset_even_without_map_history(self):
        for i, (key, act) in enumerate((("PersonalHideout", 1), ("GuildHideout", 4), ("Sanctum_1", 2),
                                        ("Abyss_Hub", 2), ("G2_WorldMap", 2), ("Conquerors_Prison", 1)), 4):
            with self.subTest(zone=key):
                self.tracker.world[key] = (key, act)
                with self.tracker.tail.path.open("ab") as log:
                    log.write(zone(i, key, 65))
                self.tracker.poll()
                state = character_progress(self.tracker, HERO, 17)
                self.assertEqual((state["zoneId"], state["playerLevel"]), (key, 29))
                self.assertIsNone(state["act"])
                self.assertIsNone(state["penalty"])
                self.assertIsNone(state["enemyLevel"])

    def test_returning_to_a_story_zone_cannot_erase_later_progress(self):
        self.tracker.world["MapDecay"] = ("Decay", 10)
        with self.tracker.tail.path.open("ab") as log:
            log.write(zone(3, "G1_town", 1))
        self.tracker.poll()
        self.assertIsNone(character_progress(self.tracker, HERO, 17)["penalty"])
        with self.tracker.tail.path.open("ab") as log:
            log.write(zone(4, "MapDecay", 65) + level_event(5, "Hero (Knight)", 70)
                      + zone(6, "G6_town", 1))
        self.tracker.poll()
        state = character_progress(self.tracker, HERO, 70)
        self.assertEqual((state["zoneId"], state["playerLevel"]), ("G6_town", 70))
        self.assertIsNone(state["enemyLevel"])
        self.assertIsNone(state["penalty"])

    def test_town_and_ambiguous_location_do_not_set_zone_level_as_character(self):
        with self.tracker.tail.path.open("ab") as log:
            log.write(zone(4, "G2_town", 1))
        self.tracker.poll()
        state = character_progress(self.tracker, HERO, 17)
        self.assertEqual((state["playerLevel"], state["enemyLevel"]), (29, 29))
        with self.tracker.tail.path.open("ab") as log:
            log.write(info(5, "Other (Knight) is now level 66"))
        self.tracker.poll()
        state = character_progress(self.tracker, HERO, 17)
        self.assertEqual((state["playerLevel"], state["enemyLevel"], state["penalty"]), (29, None, None))

    @unittest.skipUnless(os.name == "nt" and (ROOT / ".cache/pob/runtime/lua51.dll").is_file(),
                         "requires the pinned PoB2 runtime")
    def test_actual_calculation_uses_game_encounter(self):
        xml, _ = progress_build(_prepare(DEMO), self.tracker, HERO)
        result = calculate(xml.decode("utf8"))["before"]
        self.assertEqual((result["level"], result["enemyLevel"], result["enemy"]), (29, 30, "None"))
        self.assertEqual(result["crosscheck"]["failed"], [])
        self.assertEqual(result["resistance"]["penalty"], -10)

    @unittest.skipUnless(os.name == "nt" and (ROOT / ".cache/pob/runtime/lua51.dll").is_file(),
                         "requires the pinned PoB2 runtime")
    def test_endgame_quest_rewards_and_default_penalty_survive_a_hideout_import(self):
        from poegraph.character import import_character
        from tests.test_character import fixture

        hero = fixture()["character"]
        hero["level"] = 70
        p = hero["passives"]
        p["hashes"].extend((34570, 49308, 49123))
        p["quest_stats"] = ["+10% to Cold Resistance", "+10% to Fire Resistance", "+10% to Lightning Resistance"]
        for node, choice, element in ((7855, "Tattoo3_2Used_", "Fire"), (30762, "Tattoo1_2Used", "Lightning"),
                                      (61559, "Tattoo2_2Used", "Cold")):
            p["hashes"].append(node)
            p["skill_overrides"][str(node)] = dict(id="QuestFlagRewardPassive" + choice, isFree=True,
                                                   stats=[f"+5% to [Resistances|{element} Resistance]"])
        self.tracker.world["HideoutShoreline"] = ("Shoreline Hideout", 1)
        with self.tracker.tail.path.open("ab") as log:
            log.write(zone(4, "HideoutShoreline", 65) + level_event(5, "Hero (Duelist)", 70))
        self.tracker.poll()
        build = import_character(hero)["build"]
        xml, context = progress_build(_prepare(build), self.tracker, HERO)
        self.assertIsNone(context["penalty"])
        before = calculate(xml.decode("utf8"), combat={"mode": "auto"})["before"]
        self.assertEqual(before["resistance"], {"penalty": -60, "quests": {
            "FireResist": 15, "ColdResist": 15, "LightningResist": 15}})
        reference = calculate(build, combat={"mode": "auto"})["before"]
        for key in ("FireResist", "ColdResist", "LightningResist", "ChaosResist", "TotalEHP"):
            self.assertAlmostEqual(before["stats"][key], reference["stats"][key])
