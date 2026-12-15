import json
import tempfile
import unittest
from pathlib import Path

from poegraph.tracking import SIGNALS, Tail, Tracker, read_routes


ROOT = Path(__file__).resolve().parents[1]
QUARRY = "G2_10_1"
MINE = "G2_10_2"
CARAVAN = "G2_town"
KETH = "G2_4_1"


def zone(second, code=QUARRY, level=17):
    return (f'2026/12/15 11:58:{second:02d} 768707750 2caa05ff [DEBUG Client 21708] '
            f'Generating level {level} area "{code}" with seed 42\r\n').encode()


def info(second, text):
    return (f"2026/12/15 01:54:{second:02d} 732463312 3ef23181 [INFO Client 21608] "
            f": {text}\r\n").encode()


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
    def test_chat_and_non_target_levels_do_not_bind_character(self):
        self.append(info(47, "%Other: Test (Duelist) is now level 22"),
                    info(48, "#Other: Test (Knight) is now level 33"),
                    info(49, "Other (Monk) is now level 44"),
                    info(50, "Test (Duelist) is now level 0"),
                    info(51, "Test (Duelist) is now level 101"))
        self.assertEqual(Tail(self.path).read(), [])

    def test_fragment_crlf_and_idle_reads(self):
        tail = Tail(self.path)
        self.append(b"unrelated log line\n", zone(53)[:-1])
        self.assertEqual(tail.read(), [])
        self.append(b"\n", LEVEL[:30])
        self.assertEqual(tail.read(), [("zone", "2026/12/15 11:58:53", QUARRY, 17)])
        self.assertEqual(tail.read(), [])
        self.append(LEVEL[30:])
        (kind, stamp, profile, level), = tail.read()
        self.assertEqual((kind, stamp, level), ("level", "2026/12/15 01:54:48", 17))
        self.assertNotIn("Test", profile)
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
