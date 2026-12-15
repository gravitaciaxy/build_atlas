import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from poegraph.tracking import SIGNALS, Tail, Tracker, _CLASS_BY_TITLE, read_routes


ROOT = Path(__file__).resolve().parents[1]
TREE = ROOT / ".cache/pob/src/TreeData/1_0/tree.lua"
QUARRY = "G2_10_1"
MINE = "G2_10_2"
CARAVAN = "G2_town"
KETH = "G2_4_1"


def zone(second, code=QUARRY, level=17):
    return (f'2026/12/15 11:58:{second:02d} 768707750 2caa05ff [DEBUG Client 21708] '
            f'Generating level {level} area "{code}" with seed 42\r\n').encode()


def info(second, text, clock="01:54"):
    return (f"2026/12/15 {clock}:{second:02d} 732463312 3ef23181 [INFO Client 21608] "
            f": {text}\r\n").encode()


def level_event(second, hero, level):
    return info(second, f"{hero} is now level {level}", clock="11:58")


LEVEL = info(48, "Test (Duelist) is now level 17")


def transition(tracker, origin, destination):
    return next(s for s in tracker.steps(origin) if s["to"] == destination)


class LogCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "Client.txt"
        self.state = Path(tmp.name) / "tracker.json"

    def append(self, *lines):
        with self.path.open("ab") as log:
            log.writelines(lines)


class TailTests(LogCase):
    def test_chat_invalid_classes_names_and_levels_do_not_bind_character(self):
        self.append(info(47, "%Other: Test (Duelist) is now level 22"),
                    info(48, "#Other: Test (Knight) is now level 33"),
                    info(49, "Other (Not A Class) is now level 44"),
                    info(49, "@Other (Monk) is now level 44"),
                    info(49, "Other! (Lich) is now level 44"),
                    info(50, "Test (Duelist) is now level 0"),
                    info(51, "Test (Duelist) is now level 101"))
        self.assertEqual(Tail(self.path).read(), [])

    @unittest.skipUnless(TREE.is_file(), "needs the pinned PoB tree")
    def test_campaign_titles_match_the_pinned_game_tree(self):
        from poegraph.luautil import runtime
        classes = runtime().execute(TREE.read_text(encoding="utf-8-sig")).classes
        titles = {}
        for hero in classes.values():
            titles[hero.name.encode()] = hero.name
            for asc in hero.ascendancies.values():
                titles[asc.name.encode()] = hero.name
        self.assertEqual(len(set(titles.values())), 10)
        self.assertEqual(len(titles), 37)
        self.assertEqual(_CLASS_BY_TITLE, titles)

    def test_fragment_crlf_and_idle_reads(self):
        tail = Tail(self.path)
        self.append(b"unrelated log line\n", zone(53)[:-1])
        self.assertEqual(tail.read(), [])
        self.append(b"\n", LEVEL[:30])
        self.assertEqual(tail.read(), [("zone", "2026/12/15 11:58:53", QUARRY, 17)])
        self.assertEqual(tail.read(), [])
        self.append(LEVEL[30:])
        (kind, stamp, (profile, base), level), = tail.read()
        self.assertEqual((kind, stamp, level), ("level", "2026/12/15 01:54:48", 17))
        self.assertEqual(profile, hashlib.sha256(b"Test").hexdigest())
        self.assertEqual(base, "Duelist")
        self.assertEqual(tail.read(), [])

    def test_rotation_truncation_and_same_size_rewrite(self):
        tail = Tail(self.path)
        self.append(zone(53), LEVEL[:-5])
        self.assertEqual(len(tail.read()), 1)
        self.path.rename(self.path.with_name("Client.old.txt"))
        self.append(zone(54, MINE, 18), zone(55, KETH, 21))
        self.assertEqual([e[2] for e in tail.read()], [MINE, KETH])
        self.path.write_bytes(zone(56))
        self.assertEqual([e[2] for e in tail.read()], [QUARRY])
        self.path.write_bytes(zone(57, MINE, 18))
        self.assertEqual([e[2] for e in tail.read()], [MINE])
        self.assertEqual(tail.read(), [])


class TrackerTests(LogCase):
    @classmethod
    def setUpClass(cls):
        cls.routes = json.loads((ROOT / "data/routes12.json").read_text("utf8"))

    def tracker(self):
        return Tracker(self.path, self.state, routes=self.routes)

    def test_new_campaign_starts_at_one_until_a_valid_character_event(self):
        tracker = self.tracker()
        self.assertEqual(tracker.snapshot()["level"], 1)
        self.append(zone(1, MINE, 37), info(2, "#Party: Member (Monk) is now level 50"))
        tracker.poll()
        self.assertEqual(tracker.snapshot()["level"], 1)
        self.assertFalse(tracker.snapshot()["profileAmbiguous"])
        self.append(level_event(3, "Игрок (Acolyte of Chayula)", 35))
        tracker.poll()
        self.assertEqual(tracker.snapshot()["level"], 35)
        self.assertFalse(tracker.snapshot()["levelManual"])
        self.assertNotIn("Игрок", self.state.read_text("utf8"))

    def test_every_title_can_start_campaign_and_follow_same_hero_across_ascension(self):
        for i, (title, base) in enumerate(_CLASS_BY_TITLE.items()):
            with self.subTest(title=title):
                name = "Hero"
                self.path.write_bytes(level_event(1, f"{name} ({title.decode()})", 16))
                state = self.state.with_name(f"state-{i}.json")
                tracker = Tracker(self.path, state, routes=self.routes)
                self.assertEqual(tracker.snapshot()["level"], 16)
                self.assertEqual(tracker.character_context(name)["level"], 16)
                self.append(level_event(2, f"{name} ({base})", 17),
                            level_event(3, f"Somebody ({base})", 87))
                tracker.poll()
                self.assertEqual(tracker.snapshot()["level"], 17)
                self.assertFalse(tracker.snapshot()["profileAmbiguous"])
                self.assertEqual(tracker.character_context("Somebody")["level"], 87)
                self.assertNotIn(name, state.read_text("utf8"))

    def test_mixed_first_log_does_not_bind_to_last_member_or_next_line(self):
        self.append(level_event(1, "Hero (Sorceress)", 12),
                    level_event(2, "Party (Stormweaver)", 27), zone(7))
        tracker = self.tracker()
        self.assertTrue(tracker.snapshot()["profileAmbiguous"])
        self.assertEqual(tracker.snapshot()["level"], 1)
        self.assertEqual(tracker.character_context("Hero")["level"], 12)
        self.assertEqual(tracker.character_context("Party")["level"], 27)
        tracker.change("level", 12)
        self.append(level_event(3, "Party (Stormweaver)", 28))
        tracker.poll()
        for current in (tracker, self.tracker()):
            self.assertTrue(current.snapshot()["profileAmbiguous"])
            self.assertEqual(current.snapshot()["level"], 12)
            self.assertTrue(current.snapshot()["levelManual"])
        self.path.write_bytes(level_event(4, "Hero (Sorceress)", 13)
                              + level_event(5, "Hero (Stormweaver)", 14))
        restored = self.tracker()
        self.assertFalse(restored.snapshot()["profileAmbiguous"])
        self.assertEqual(restored.snapshot()["level"], 14)

    def test_multiple_levels_in_one_second_match_the_build_without_replaying_over_manual_input(self):
        self.append(level_event(1, "Hero (Witch)", 12), level_event(1, "Hero (Witch)", 13))
        tracker = self.tracker()
        self.assertEqual(tracker.snapshot()["level"], 13)
        self.assertEqual(tracker.character_context("Hero")["level"], 13)
        tracker.change("level", 10)
        self.assertEqual(self.tracker().snapshot()["level"], 10)

    def test_legacy_duelist_profile_survives_upgrade_even_when_another_hero_levels_last(self):
        self.state.write_text(json.dumps(dict(profile=hashlib.sha256(b"Test").hexdigest(),
                                              level=29, levelAt="2026/12/15 11:58:01",
                                              levelManual=True, claimed=["kabala"])), "utf8")
        self.append(level_event(1, "Test (Duelist)", 17),
                    level_event(2, "Test (Monk)", 88),
                    level_event(3, "Party (Knight)", 34))
        tracker = self.tracker()
        self.assertEqual(tracker.snapshot()["level"], 29)
        self.assertEqual(tracker.snapshot()["claimed"], ["kabala"])
        self.append(level_event(4, "Test (Master at Arms)", 30))
        tracker.poll()
        self.assertEqual(self.tracker().snapshot()["level"], 30)
        self.assertNotIn("profileClass", tracker.snapshot())
        self.assertNotIn("Test", self.state.read_text("utf8"))

    def test_exact_system_dialogue_in_correct_zone_only(self):
        prefix = b'2026/12/15 11:58:52 771318187 3ef23181 [INFO Client 21708] '
        cue = b'Risu, Faridun Defector: Winds praise you!\r\n'
        self.append(zone(50), prefix+cue, zone(51, MINE, 18), prefix+b': #Test: '+cue)
        tracker = self.tracker()
        self.assertFalse(any(s["done"] for s in tracker.steps(MINE)))
        self.append(prefix+cue)
        tracker.poll()
        steps = self.tracker().steps(MINE)
        self.assertEqual([i for i,s in enumerate(steps) if s["auto"]], [0,2,3])
        self.assertEqual(steps[2]["signal"], "Risu, Faridun Defector")
        self.assertEqual(tracker.snapshot()["claimed"], [])
        self.assertNotIn("Winds praise", self.state.read_text("utf8"))

    def test_no_dialogue_grants_rewards_and_hub_indices_are_valid(self):
        tracker = Tracker(self.path,self.state,routes=read_routes())
        for cue in SIGNALS.values():
            for idx in cue["steps"]:
                step = tracker.routes[cue["zone"]]["steps"][idx]
                self.assertIsNone(step["objective"])
                self.assertIsNone(step["to"])
        for zone_id, incoming in tracker.hubs.items():
            for origin, order in incoming.items():
                self.assertIn(origin,tracker.routes)
                self.assertEqual(len(order),len(set(order)))
                self.assertLess(max(order),len(tracker.routes[zone_id]["steps"]))

    def test_manual_level_survives_old_log_until_new_character_event(self):
        self.append(LEVEL, zone(53))
        tracker = self.tracker()
        tracker.change("level", 19)
        restored = self.tracker()
        self.assertEqual(restored.snapshot()["level"], 19)
        self.assertTrue(restored.snapshot()["levelManual"])
        self.append(info(49, "Test (Duelist) is now level 20"))
        restored.poll()
        self.assertFalse(restored.snapshot()["levelManual"])
        self.assertEqual(restored.snapshot()["level"], 20)

    def test_character_binding_ignores_party_chat_and_others_across_restart(self):
        self.append(LEVEL)
        tracker = self.tracker()
        self.assertFalse(tracker.snapshot()["levelManual"])
        self.append(info(49, "%Other: Test (Duelist) is now level 77"),
                    info(50, "Other (Duelist) is now level 78"),
                    info(51, "Other (Knight) is now level 79"),
                    info(52, "Test (Monk) is now level 80"),
                    info(53, "Test (Duelist) is now level 101"))
        tracker.poll()
        self.assertEqual(tracker.snapshot()["level"], 17)
        self.assertEqual(self.tracker().snapshot()["level"], 17)
        self.append(info(54, "Test (Knight) is now level 18."))
        tracker.poll()
        self.assertEqual(tracker.snapshot()["level"], 18)
        self.assertNotIn("Test", self.state.read_text("utf8"))

    def test_build_uses_exact_log_name_and_raw_zone_instead_of_manual_settings(self):
        # An already bound campaign must stay on its own level even though
        # the named build's different base class is now also supported.
        self.append(level_event(0, "Main (Monk)", 50), zone(1, MINE, 30),
                    info(2, "%Other: Герой (Monk) is now level 42"),
                    info(3, "#Other: Герой (Monk) is now level 43"))
        tracker = self.tracker()
        tracker.change("level", 80)
        tracker.change("manual", KETH)
        unknown = tracker.character_context("Герой")
        self.assertTrue(unknown["online"])
        self.assertIsNone(unknown["level"])
        self.assertIsNone(unknown["zoneId"])
        self.assertEqual(unknown["recent"], [])

        self.append(level_event(4, "Герой (Martial Artist)", 29))
        tracker.poll()
        live = tracker.character_context("Герой")
        self.assertEqual((live["level"], live["areaLevel"], live["act"]), (29, 30, 2))
        self.assertEqual((live["zoneId"], live["name"]), (MINE, "Mawdun Mine"))
        self.assertEqual((tracker.snapshot()["level"], tracker.snapshot()["zoneId"]), (80, KETH))
        self.assertIsNone(tracker.character_context("герой")["level"])
        self.assertNotIn("Герой", self.state.read_text("utf8"))
        self.assertNotIn("profile", str(live))
        self.assertNotIn("levelEvents", tracker.snapshot())

    def test_level_history_is_per_name_bounded_and_survives_restart(self):
        self.append(zone(1, QUARRY, 17), level_event(2, "Test (Duelist)", 17))
        tracker = self.tracker()
        self.append(zone(3, MINE, 20), *(level_event(i, "Test (Knight)", i) for i in range(18, 24)),
                    level_event(23, "Other (Monk)", 79), zone(24, CARAVAN, 32))
        tracker.poll()
        former = tracker.character_context("Test")
        self.assertEqual(former["level"], 23)
        self.assertIsNone(former["name"])
        self.assertIsNone(former["areaLevel"])
        self.assertEqual([e["level"] for e in former["recent"]], [19, 20, 21, 22, 23])
        self.assertTrue(all(e["zoneId"] == MINE and e["areaLevel"] == 20 for e in former["recent"]))
        active = tracker.character_context("Other")
        self.assertEqual((active["level"], active["zoneId"], active["areaLevel"]), (79, CARAVAN, 32))
        self.assertEqual(active["recent"][0]["zoneId"], MINE)
        self.assertEqual(tracker.snapshot()["level"], 23)
        self.assertEqual(self.tracker().character_context("Test"), former)
        self.path.write_bytes(zone(25, KETH, 21))
        restored = self.tracker()
        self.assertEqual(restored.character_context("Test"), former)
        self.assertEqual(restored.character_context("Other")["zoneId"], KETH)

    def test_existing_tracker_recovers_zone_at_level_up_without_replaying_steps(self):
        self.state.write_text(json.dumps(dict(zone=MINE, zoneAt="2026/12/15 11:58:03",
                                              areaLevel=25, visited=[MINE], level=80)), "utf8")
        self.append(zone(1, QUARRY, 19), level_event(2, "Test (Monk)", 20), zone(3, MINE, 25))
        tracker = self.tracker()
        observed = tracker.character_context("Test")
        self.assertEqual((observed["zoneId"], observed["level"]), (MINE, 20))
        self.assertEqual(observed["recent"][0]["zoneId"], QUARRY)
        self.assertEqual(observed["recent"][0]["areaLevel"], 19)
        self.assertEqual(tracker.snapshot()["visited"], [MINE])
        self.assertEqual(tracker.snapshot()["level"], 80)

    def test_paused_missing_or_replaced_log_cannot_apply_previous_observations(self):
        self.append(LEVEL, zone(1))
        tracker = self.tracker()
        tracker.change("level", 80)
        self.assertEqual(tracker.character_context("Test")["level"], 17)
        tracker.change("auto", False)
        self.assertFalse(tracker.character_context("Test")["online"])
        self.assertIsNone(tracker.character_context("Test")["level"])
        tracker.change("auto", True)
        self.path.unlink()
        tracker.poll()
        self.assertIsNone(tracker.character_context("Test")["zoneId"])
        another = self.path.with_name("new.txt")
        another.write_bytes(zone(2, MINE, 18))
        switched = Tracker(another, self.state, routes=self.routes)
        self.assertIsNone(switched.character_context("Test")["level"])
        tracker.set_log(another)
        self.assertTrue(tracker.character_context("Test")["online"])
        self.assertIsNone(tracker.character_context("Test")["level"])

    def test_only_live_directed_transitions_complete_steps(self):
        self.append(zone(50), zone(51, MINE, 18), zone(52, CARAVAN))
        tracker = self.tracker()
        self.assertEqual(tracker.snapshot()["visited"], [CARAVAN])
        self.assertFalse(transition(tracker, QUARRY, "Mawdun Mine")["done"])
        self.append(zone(53))
        tracker.poll()
        self.assertEqual(tracker.snapshot()["name"], "Mawdun Quarry")
        self.assertTrue(transition(tracker, CARAVAN, "Mawdun Quarry")["auto"])
        self.append(zone(54, MINE, 18))
        tracker.poll()
        self.assertTrue(transition(tracker, QUARRY, "Mawdun Mine")["done"])
        self.assertFalse(transition(tracker, MINE, "The Ardura Caravan")["done"])
        self.append(zone(55, CARAVAN))
        tracker.poll()
        restored = self.tracker()
        self.assertEqual(restored.snapshot()["fromZone"], "Mawdun Mine")
        self.assertEqual(restored.snapshot()["steps"][0]["to"], "The Halani Gates")
        self.assertTrue(transition(restored, MINE, "The Ardura Caravan")["auto"])
        self.assertTrue(transition(restored, QUARRY, "Mawdun Mine")["auto"])
        self.assertFalse(any(s["done"] for s in restored.steps(MINE) if not s["to"]))
        self.assertEqual(restored.snapshot()["claimed"], [])

    def test_restart_does_not_invent_transitions_within_one_second(self):
        self.append(zone(51),zone(51,MINE,18))
        self.assertEqual(self.tracker().snapshot()["visited"], [MINE])
        restored = self.tracker()
        self.assertFalse(transition(restored, QUARRY, "Mawdun Mine")["done"])
        self.assertEqual(restored.snapshot()["visited"], [MINE])

    def test_claim_only_by_explicit_confirmation_and_manual_undo(self):
        self.append(zone(53, KETH, 21))
        tracker = self.tracker()
        reward = next(s for s in tracker.steps(KETH) if s["objective"] == "kabala")
        self.assertFalse(reward["done"])
        self.assertFalse(reward["auto"])
        self.assertEqual(tracker.snapshot()["claimed"], [])
        tracker.change("step", {"id": reward["id"], "done": True})
        restored = self.tracker()
        self.assertEqual(restored.snapshot()["claimed"], ["kabala"])
        self.append(zone(54, CARAVAN))
        restored.poll()
        with self.assertRaises(ValueError):
            restored.change("step", {"id": reward["id"], "done": False})
        restored.change("claim", {"id": "kabala", "done": False})
        self.assertFalse(any(s["done"] for s in self.tracker().steps(KETH)))

    def test_pause_resume_and_manual_zone_do_not_invent_transitions(self):
        self.append(LEVEL, zone(53))
        tracker = self.tracker()
        tracker.change("auto", False)
        self.append(info(49, "Test (Duelist) is now level 18"), zone(54, MINE, 18))
        tracker.poll()
        self.assertEqual(tracker.snapshot()["zoneId"], QUARRY)
        self.assertEqual(tracker.snapshot()["level"], 17)
        manual = tracker.change("manual", KETH)
        self.assertEqual((manual["name"], manual["act"], manual["areaLevel"]), ("Keth", 2, 21))
        self.assertNotIn(KETH, manual["visited"])
        restored = self.tracker()
        self.assertFalse(restored.snapshot()["auto"])
        self.assertEqual(restored.snapshot()["zoneId"], KETH)
        resumed = restored.change("auto", True)
        self.assertIsNone(resumed["manual"])
        self.assertEqual((resumed["zoneId"], resumed["level"]), (MINE, 18))
        self.assertTrue(transition(restored, QUARRY, "Mawdun Mine")["auto"])
        with self.assertRaises(ValueError):
            restored.change("manual", "not-a-zone")

    def test_missing_log_and_english_zone_fallback(self):
        tracker = self.tracker()
        self.assertFalse(tracker.snapshot()["online"])
        self.append(info(49, "You have entered Mawdun Mines."))
        tracker.poll()
        view = tracker.snapshot()
        self.assertTrue(view["online"])
        self.assertEqual((view["zoneId"], view["name"], view["areaLevel"]), (MINE, "Mawdun Mine", 18))
        self.append(zone(53, MINE, 23))
        tracker.poll()
        self.assertEqual(tracker.snapshot()["areaLevel"], 23)
        self.path.unlink()
        tracker.poll()
        self.assertFalse(tracker.snapshot()["online"])
        self.assertEqual(tracker.snapshot()["zoneId"], MINE)
