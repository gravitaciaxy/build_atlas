import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen, Request
from unittest.mock import patch

from poegraph.server import LocalServer, Handler
from poegraph.tracking import Tracker


class LocalApiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        server = LocalServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        self.tracker = server.tracker = Tracker(Path(tmp.name)/"Client.txt", Path(tmp.name)/"s.json", overlay=False)
        self.address = "http://127.0.0.1:%s" % server.server_port
        t = threading.Thread(target=server.serve_forever,args=(.01,),daemon=True)
        t.start()
        self.addCleanup(server.shutdown)

    def visit(self,route,data=None,origin=None):
        headers={"X-Atlas":"1","Content-Type":"application/json","Origin":origin or self.address}
        body = json.dumps(data).encode() if data is not None else None
        req = Request(self.address+"/api/"+route, data=body,headers=headers)
        with urlopen(req, timeout=5) as r:
            return json.load(r)

    def test_tracker_and_calculator_errors(self):
        live = self.visit("live")
        self.assertNotIn("profile",live)
        self.assertNotIn("profileClass",live)
        self.assertFalse(live["profileAmbiguous"])
        self.assertEqual(live["level"],1)
        self.assertFalse(live["supportsOverlay"])
        self.assertFalse(live["online"])
        zone = self.visit("live",{"action":"manual","value":"G2_10_1"})
        self.assertEqual(zone["name"],"Mawdun Quarry")
        self.assertTrue(any("Artificer" in r["reward"] for r in zone["steps"]))
        self.assertEqual(self.visit("live")["version"],zone["version"])
        with self.assertRaises(HTTPError) as err:
            self.visit("live",{"action":"level","value":33},origin="https://example.org")
        self.assertEqual(err.exception.code,403)
        self.assertEqual(self.visit("live")["level"],live["level"])
        with self.assertRaises(HTTPError) as err:
            self.visit("calculate",{"build":"bad export!"})
        self.assertEqual(err.exception.code,400)

    def test_engine_does_not_block_campaign_or_run_twice(self):
        xml=self.visit("example")["build"]
        self.assertIn("PathOfBuilding2",xml)
        def fake(build,item,slot):
            self.assertEqual(build,xml)
            self.assertEqual(self.visit("live")["level"],1)
            with self.assertRaises(HTTPError) as err:
                self.visit("calculate",{"build":xml})
            self.assertEqual(err.exception.code,429)
            return {"ok":True}
        with patch("poegraph.server.calculate",fake):
            self.assertTrue(self.visit("calculate",{"build":xml})["ok"])

    def test_shopping_uses_its_own_worker_and_shares_only_progress_for_this_run(self):
        run_id = "38b6" * 8
        route = "gear-plan-progress?runId=" + run_id
        request = {"build": "test", "source": "targets", "runId": run_id, "budget": 10}

        def fake(db, payload, *, trader, progress):
            self.assertNotIn("runId", payload)
            self.assertIsNone(trader)
            progress("simulate", 28)
            self.assertEqual(self.visit(route), {"stage": "simulate", "count": 28})
            self.assertEqual(self.visit(route+"0"), {})
            self.assertEqual(self.visit("trade-progress?runId="+run_id), {})
            self.assertTrue(self.visit("calculate", {"build": "test"})["ok"])
            with self.assertRaises(HTTPError) as err:
                self.visit("gear-plan", request)
            self.assertEqual(err.exception.code, 429)
            return {"status": "empty"}

        with patch("poegraph.server.gear_plan", fake), patch("poegraph.server.pob_desktop") as desktop, \
                patch("poegraph.server.calculate", return_value={"ok": True}):
            with self.assertRaises(HTTPError) as err:
                self.visit("gear-plan", {**request, "runId": "invalid"})
            self.assertEqual(err.exception.code, 400)
            self.assertEqual(self.visit("gear-plan", request), {"status": "empty"})
            self.assertEqual(self.visit(route), {})
            desktop.assert_not_called()

    def test_paired_plan_leaves_the_import_worker_available(self):
        data = {"roles": {"clear": 1, "boss": 2}}
        def fake(db, payload, *, ascendancy):
            self.assertFalse(ascendancy)
            self.assertTrue(self.visit("calculate", {"build": "test"})["ok"])
            with self.assertRaises(HTTPError) as err:
                self.visit("plan", data)
            self.assertEqual(err.exception.code, 429)
            return {"done": True}
        with patch("poegraph.server.plan_build", fake), patch("poegraph.server.calculate", return_value={"ok": True}):
            self.assertTrue(self.visit("plan", data)["done"])

    def test_trade_progress_is_scoped_to_the_active_search_and_cleared_on_exit(self):
        run_id = "1" * 32
        route = "trade-progress?runId=" + run_id

        def fake(db, payload, folder, *, trader, progress):
            self.assertNotIn("runId", payload)
            progress("listings")
            self.assertEqual(self.visit(route), {"stage": "listings", "count": None})
            self.assertEqual(self.visit("trade-progress?runId=" + "2" * 32), {})
            self.assertEqual(self.visit("trade-progress"), {})
            progress("simulate", 6)
            self.assertEqual(self.visit(route), {"stage": "simulate", "count": 6})
            if payload["fail"]:
                raise ValueError("failed")
            return {"ok": True}

        with patch("poegraph.server.trade_advice", fake):
            self.assertTrue(self.visit("trade-advice", {"runId": run_id, "fail": False})["ok"])
            self.assertEqual(self.visit(route), {})
            with self.assertRaises(HTTPError) as err:
                self.visit("trade-advice", {"runId": run_id, "fail": True})
            self.assertEqual(err.exception.code, 400)
            self.assertEqual(self.visit(route), {})
            with self.assertRaises(HTTPError):
                self.visit("trade-advice", {"runId": "invalid"})

    def test_only_personal_import_receives_filtered_export(self):
        xml = self.visit("example")["build"].replace("</PathOfBuilding2>",
            '<Import lastCharacterHash="private"/><Notes>private</Notes></PathOfBuilding2>')
        with patch("poegraph.server.calculate", side_effect=lambda *args: {"before": {}}):
            self.assertNotIn("cleanBuild", self.visit("calculate", {"build": xml}))
            res = self.visit("calculate", {"build": xml, "persist": True})
            self.assertIn("<Tree", res["cleanBuild"])
            self.assertNotIn("private", res["cleanBuild"])
            self.assertNotIn("<Import", res["cleanBuild"])

    def test_log_binding_recalculates_a_clean_copy_only(self):
        source = {"mode": "last", "name": "Hero"}
        self.tracker.tail.path.write_bytes(
            b'2026/12/15 21:00:00 [DEBUG Client 42] Generating level 30 area "G2_9_2"\n'
            b'2026/12/15 21:00:10 [INFO Client 42] : Hero (Duelist) is now level 29\n')
        self.tracker.poll()
        context = self.visit("character-progress", dict(source=source, sourceLevel=17))
        self.assertEqual((context["playerLevel"], context["enemyLevel"], context["penalty"]), (29, 30, -10))
        self.assertNotIn("Hero", str(context))
        xml = self.visit("example")["build"].replace("</PathOfBuilding2>",
            '<Import lastCharacterHash="private"/><Notes>private</Notes></PathOfBuilding2>')
        request = dict(build=xml, persist=True, game=source)
        with patch("poegraph.server.calculate", return_value={"before": dict(level=29, enemy="None", enemyLevel=30)}) as run:
            response = self.visit("calculate", request)
            self.assertEqual(context, response["progress"])
            self.assertEqual(run.call_args.args[0], response["cleanBuild"])
            self.assertIn('level="29"', response["cleanBuild"])
            self.assertIn('level="17"', response["sourceBuild"])
            self.assertNotIn("private", str(response))
            for bad in (dict(destination=True), dict(game=dict(source, path="bad")), dict(persist=False)):
                with self.assertRaises(HTTPError) as err:
                    self.visit("calculate", {**request, **bad})
                self.assertEqual(err.exception.code, 400)
            run.assert_called_once()

    def test_combat_uses_tracked_level_and_retains_source_for_reset(self):
        source = {"mode": "last", "name": "Hero"}
        self.tracker.tail.path.write_bytes(
            b'2026/12/15 21:00:10 [INFO Client 42] : Hero (Duelist) is now level 29\n')
        self.tracker.poll()
        xml = self.visit("example")["build"].replace("</PathOfBuilding2>",
            '<Notes>private</Notes></PathOfBuilding2>')
        request = dict(build=xml, persist=True, game=source, combat={"mode": "auto"})

        def fake(build, *, combat):
            self.assertEqual(combat, {"mode": "auto"})
            self.assertIn('level="29"', build)
            self.assertNotIn("private", build)
            changed = build.replace("</ConfigSet>", '<Input name="multiplierRage" number="30"/></ConfigSet>')
            return {"before": {"level": 29}, "cleanBuild": changed}

        with patch("poegraph.server.calculate", fake):
            response = self.visit("calculate", request)
        self.assertIn('name="multiplierRage"', response["cleanBuild"])
        self.assertNotIn("multiplierRage", response["sourceBuild"])
        self.assertIn('level="17"', response["sourceBuild"])
        self.assertNotIn("private", str(response))

    def test_bad_combat_settings_never_start_worker(self):
        xml = self.visit("example")["build"]
        manual = dict(mode="manual", rage=10, frenzy=1, power=0, endurance=0, moving=True, momentum=False)
        request = dict(build=xml, persist=True, combat={"mode": "auto"})
        with patch("poegraph.calculator._calculate") as run:
            for bad in (dict(destination=True), dict(item="Ring"), dict(persist=False),
                        dict(combat={"mode": "auto", "power": 8}), dict(combat="auto"),
                        *(dict(combat={**manual, **change}) for change in (
                            dict(moving=1), dict(rage=-1), dict(power=1.5), dict(frenzy=True),
                            dict(endurance=1000), dict(mode="script")))):
                with self.subTest(bad=bad), self.assertRaises(HTTPError) as err:
                    self.visit("calculate", {**request, **bad})
                self.assertEqual(err.exception.code, 400)
            run.assert_not_called()

    def test_last_pob_response_is_local_pinned_to_character_and_deduplicated(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "Path of Building-PoE2.exe"
            response = exe.with_name("poe_api_response.json")
            build = {"class":"Duelist", "level":25, "equipment":[], "passives":{"hashes":[]}, "skills":[]}
            hero = dict(build, realm="poe2", name="Имя", inventory=["private"], id="private", metadata="private")

            def save():
                response.write_text(json.dumps({"character":hero}), encoding="utf-8-sig")

            save()
            with patch("poegraph.server.pob_desktop",return_value=exe), \
                    patch.object(Handler,"character",return_value={"build":"xml","verified":True}) as convert:
                first = self.visit("pob-last",{})
                convert.assert_called_once_with({"character":build})
                self.assertEqual(set(first), {"name", "digest", "sourceTime", "build", "verified"})
                self.assertEqual(first["sourceTime"], response.stat().st_mtime_ns // 10**9)
                self.assertEqual((first["name"],first["build"]), ("Имя","xml"))
                self.assertNotIn("private", str(first))
                self.assertNotIn(tmp, str(first))
                query = dict(name=first["name"],previous=first["digest"])
                hero["inventory"] = []
                save()
                unchanged = self.visit("pob-last",query)
                self.assertEqual(unchanged, dict(name="Имя",digest=first["digest"],
                                                sourceTime=response.stat().st_mtime_ns // 10**9,build=""))
                for payload, origin, status in [({"path":"Settings.xml"}, None, 400), ({}, "https://example.org", 403)]:
                    with self.assertRaises(HTTPError) as err:
                        self.visit("pob-last",payload,origin)
                    self.assertEqual(err.exception.code,status)
                hero["name"] = "Другой"
                save()
                with self.assertRaises(HTTPError) as err:
                    self.visit("pob-last",query)
                self.assertEqual(err.exception.code,400)
                self.assertNotIn("Другой", err.exception.read().decode())
                convert.assert_called_once()
                hero.update(name="Имя",level=26)
                save()
                updated = self.visit("pob-last",query)
                self.assertNotEqual(updated["digest"],first["digest"])
                self.assertEqual(convert.call_count,2)
