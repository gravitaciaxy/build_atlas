from contextlib import chdir
import os
from pathlib import Path
import re
import shutil
import tempfile
import unittest
from unittest.mock import patch

from lupa.lua51 import LuaRuntime

from tools import pob_refresh as refresh


ROOT = Path(__file__).resolve().parents[1]
POB = ROOT / ".cache" / "pob"


class SnapshotTimerTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime()
        self.lua.execute("""
            now, count = 100, 0
            os.time = function() return now end
            realmList = {{realmCode="poe2"}}
            main = {mode="BUILD", onFrameFuncs={}, api={ERROR_NO_AUTH="No auth token"}}
            function main.api:DownloadCharacter(realm, name, cb)
                assert(realm=="poe2" and name=="Test" and not pending)
                count, pending = count+1, cb
            end
            function new(kind)
                if kind=="ButtonControl" then
                    return {ButtonControl=function(obj, anchor, pos, label, fn)
                        obj.onClick = fn
                        return obj
                    end}
                end
                assert(kind=="CheckBoxControl")
                return {CheckBoxControl=function(obj, anchor, pos, label, fn, tip, state)
                    obj.state = state
                    return obj
                end}
            end
            dkjson = {decode=function(body)
                if body=="bad" then error("invalid JSON") end
                return {character={realm="poe2",name=body,passives={},equipment={},skills={}}}
            end}
            picker = {selIndex=1,list={{char={name="Test"}},{char={name="Other"}}}}
            self = {charImportMode="SELECTCHAR",build={},
                    controls={charSelect=picker, accountRealm={selIndex=1}}}
            self.build.importTab = self
        """)
        self.lua.execute((ROOT / "tools/pob_refresh.lua").read_text("utf8"))
        self.lua.execute("""
            box = self.controls.autoRefreshSnapshot
            function click()
                assert(box.enabled())
                box.state = not box.state
                box.changeFunc(box.state)
            end
            function tick(elapsed)
                now = now + (elapsed or 0)
                for _, f in pairs(main.onFrameFuncs) do f() end
            end
            function finish(body, err)
                local cb = pending
                pending = nil
                cb(body, err)
            end
        """)

    def test_opt_in_no_overlap_no_catch_up_and_stop(self):
        self.lua.execute("""
            tick(3600)
            assert(not box.state and count==0)
            click()
            tick()
            tick(300)
            assert(count==1)
            finish("Test")
            tick(179)
            assert(count==1)
            tick(1)
            assert(count==2)
            finish("Test")
            tick(3600)
            assert(count==3)
            click()
            finish("Test")
            tick(3600)
            assert(count==3 and self.charImportMode=="SELECTCHAR" and not box.state)
        """)

    def test_stop_on_switch_close_and_failure(self):
        for event in ('picker.selIndex=2', 'main.mode="LIST"', 'self.build.importTab={}',
                      'self.charImportMode="AUTHENTICATION"', 'finish("bad")', 'finish("Other")',
                      'finish(nil, "No auth token")', 'finish(999, "Response code: 429")',
                      'finish(nil, "network error")'):
            with self.subTest(event=event):
                self.lua.execute("""
                    main.mode="BUILD"
                    picker.selIndex, self.build.importTab, self.charImportMode = 1, self, "SELECTCHAR"
                    count, pending = 0, nil
                    click()
                    tick()
                """)
                self.lua.execute(event)
                self.lua.execute("""
                    tick(360)
                    if pending then finish("Test") end
                    tick(360)
                    assert(not box.state and not next(main.onFrameFuncs) and count==1)
                """)

    def test_force_refresh_resets_schedule_and_never_overlaps(self):
        self.lua.execute("""
            local refresh = self.controls.refreshCharacterNow
            assert(not refresh.shown())
            click()
            tick()
            assert(not refresh.enabled())
            finish("Test")
            tick(90)
            assert(refresh.enabled() and refresh.shown())
            refresh.onClick()
            tick()
            assert(count==2 and not refresh.enabled())
            finish("Test")
            tick(179)
            assert(count==2)
            tick(1)
            assert(count==3)
        """)


@unittest.skipUnless((POB / "src/Classes/ImportTab.lua").is_file(), "needs PoB 2 v0.26.0")
class InstallerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        folder = self.root / "Classes"
        folder.mkdir()
        shutil.copyfile(POB / "manifest.xml", self.root / "manifest.xml")
        for name in ("PoEAPI.lua", "ImportTab.lua"):
            shutil.copyfile(POB / "src/Classes" / name, folder / name)
        self.tab, self.backup = folder / "ImportTab.lua", folder / refresh.BACKUP
        self.original = self.tab.read_bytes()

    def test_repeat_install_and_restore_byte_for_byte(self):
        for newline in (b"\n", b"\r\n"):
            original = self.original.replace(b"\r\n", b"\n").replace(b"\n", newline)
            self.tab.write_bytes(original)
            refresh.configure(self.root, "status")
            self.assertFalse(self.backup.exists())
            refresh.configure(self.root, "install")
            refresh.configure(self.root, "install")
            self.assertEqual(self.backup.read_bytes(), original)
            installed = self.tab.read_bytes()
            self.assertEqual(installed.count(b"Auto-refresh (3 min)"), 1)
            LuaRuntime().compile(installed)
            refresh.configure(self.root, "remove")
            self.assertEqual(self.tab.read_bytes(), original)
            self.backup.unlink()

    def test_never_overwrite_another_mod_or_a_different_backup(self):
        self.backup.write_bytes(b"other")
        with self.assertRaises(ValueError):
            refresh.configure(self.root, "install")
        self.assertEqual(self.tab.read_bytes(), self.original)
        self.assertEqual(self.backup.read_bytes(), b"other")
        self.backup.write_bytes(self.original)
        self.tab.write_bytes(b"local edit")
        for action in ("install", "remove"):
            with self.assertRaises(ValueError):
                refresh.configure(self.root, action)
            self.assertEqual(self.tab.read_bytes(), b"local edit")

    def test_upgrade_snapshot_only_addon_preserves_original_backup(self):
        self.backup.write_bytes(self.original)
        old = self.original + b"\n-- previous release\n"
        self.tab.write_bytes(old)
        with patch.object(refresh, "SNAPSHOT_SHA256", refresh._hash(old)):
            self.assertIn("Snapshot-only", refresh.configure(self.root, "status"))
            self.assertEqual(self.tab.read_bytes(), old)
            refresh.configure(self.root, "install")
        self.assertIn(b"Sync editor", self.tab.read_bytes())
        self.assertEqual(self.backup.read_bytes(), self.original)
        refresh.configure(self.root, "remove")
        self.assertEqual(self.tab.read_bytes(), self.original)

    def test_upgrade_first_editor_patch(self):
        self.backup.write_bytes(self.original)
        old = self.original + b"\n-- previous editor\n"
        self.tab.write_bytes(old)
        with patch.object(refresh, "EDITOR_SHA256", refresh._hash(old)):
            self.assertIn("earlier Sync editor", refresh.configure(self.root, "status"))
            refresh.configure(self.root, "install")
        self.assertIn(b"Refresh now", self.tab.read_bytes())
        self.assertEqual(self.backup.read_bytes(), self.original)

    def test_upgrade_last_event_patch_preserves_original_backup(self):
        self.backup.write_bytes(self.original)
        old = self.original + b"\n-- previous level check\n"
        self.tab.write_bytes(old)
        with patch.object(refresh, "LAST_EVENT_SHA256", refresh._hash(old)):
            self.assertIn("earlier Sync editor", refresh.configure(self.root, "status"))
            self.assertEqual(self.tab.read_bytes(), old)
            self.assertIn("Updated", refresh.configure(self.root, "install"))
        self.assertIn(b"candidate.profile == profile", self.tab.read_bytes())
        self.assertEqual(self.backup.read_bytes(), self.original)
        refresh.configure(self.root, "remove")
        self.assertEqual(self.tab.read_bytes(), self.original)

    def test_update_quest_stats_only_editor_without_touching_original_backup(self):
        self.backup.write_bytes(self.original)
        old = self.original + b"\n-- previous editor with quest_stats only\n"
        self.tab.write_bytes(old)
        with patch.object(refresh, "QUEST_STATS_ONLY_SHA256", refresh._hash(old)):
            self.assertIn("earlier Sync editor", refresh.configure(self.root, "status"))
            self.assertEqual(self.tab.read_bytes(), old)
            self.assertIn("Updated", refresh.configure(self.root, "install"))
        self.assertIn(b"local rewardNodes", self.tab.read_bytes())
        self.assertEqual(self.backup.read_bytes(), self.original)
        refresh.configure(self.root, "remove")
        self.assertEqual(self.tab.read_bytes(), self.original)

    def test_editor_and_atlas_agree_on_all_free_reward_ids(self):
        from poegraph.character import _QUEST_FLAGS

        snippet = (ROOT / "tools/pob_refresh.lua").read_text("utf8")
        table = snippet.split("local rewardNodes = {", 1)[1].split("}", 1)[0]
        pairs = re.findall(r'\[(\d+)\]="([^"]+)"', table)
        self.assertEqual(len(pairs), len(_QUEST_FLAGS))
        self.assertEqual({int(k): v for k, v in pairs}, _QUEST_FLAGS)

    @unittest.skipUnless(os.name == "nt" and (POB / "runtime/lua51.dll").is_file(),
                         "requires the pinned PoB2 Windows runtime")
    def test_real_import_tab_without_network_or_profile(self):
        from poegraph import engine

        refresh.configure(self.root, "install")
        # Substitute only this Lua source in the headless runtime. PoB's cache
        # and the installed desktop program are both outside the test fixture.
        substitute = b"""
            local load = loadfile
            loadfile = function(path, ...)
                if path == "Classes/ImportTab.lua" then
                    return loadstring([====[IMPORT_TAB]====])
                end
                return load(path, ...)
            end
        """.replace(b"IMPORT_TAB", self.tab.read_bytes())
        script = engine._BOOT.replace(b"dofile('HeadlessWrapper.lua')",
                                      substitute + b"dofile('HeadlessWrapper.lua')") + b"""
            ConPrintf = function() end
            newBuild()
            local tab = build.importTab
            local box = tab.controls.autoRefreshSnapshot
            assert(not box.state and not box:IsShown())
            tab.charImportMode = "SELECTCHAR"
            tab.controls.charSelect.list = {{char={name="Test"},detail="Duelist lvl 16"}}
            tab.controls.charSelect.selIndex = 1
            tab.lastCharacterHash = "keep"
            local now, received = os.time(), 0
            local hero = {realm="poe2",name="Test",class="Duelist",level=16,league="Test",
                          passives={hashes={},specialisations={},skill_overrides={},jewel_data={},quest_stats={}},
                          equipment={},skills={},jewels={}}
            local realTime, getenv = os.time, os.getenv
            os.time = function(date) return date and realTime(date) or now end
            os.getenv = function(key)
                if key == "LOCALAPPDATA" then return "C:/PoB-Test" end
                return getenv(key)
            end
            local tracker = {auto=true, levelManual=false, profile=require("sha2").sha256("Test"),
                             level=18, levelAt=os.date("%Y/%m/%d %H:%M:%S",now)}
            local open = io.open
            io.open = function(path, mode)
                if path == "C:/PoB-Test/Build Atlas/tracker.json" then
                    assert(mode == "rb")
                    return {read=function() return require("dkjson").encode(tracker) end, close=function() end}
                end
                if path == "poe_api_response.json" then
                    assert(mode == "w")
                    return open("snapshot.tmp", "w")
                end
                return open(path,mode)
            end
            main.api.authToken, main.api.refreshToken, main.api.tokenExpiry = "test", "test", now + 3600
            function launch:DownloadPage(url, cb)
                assert(url:match("/character/poe2/Test$"))
                received = received + 1
                cb({header="HTTP/1.1 200 OK", body=require("dkjson").encode({character=hero})})
            end
            build.viewMode = "IMPORT"
            runCallback("OnFrame")
            assert(box:IsShown() and box:IsEnabled() and received==0)
            GetCursorPos = function() return box:GetPos() end
            box:OnKeyDown("LEFTBUTTON")
            box:OnKeyUp("LEFTBUTTON")
            build.viewMode = "TREE"
            runCallback("OnFrame")
            assert(not launch.promptMsg, launch.promptMsg)
            assert(received==1 and box.state and tab.lastCharacterHash=="keep")
            assert(tab.charImportStatus:match("Snapshot received"))
            now = now + 180
            hero.level = 17
            runCallback("OnFrame")
            assert(not launch.promptMsg, launch.promptMsg)
            assert(received==2 and box.state and tab.lastCharacterHash=="keep")

            -- Sync must fetch again even with an active snapshot timer. GGG
            -- can still return the old level after a confirmed level-up.
            local editor = tab.controls.autoRefreshEditor
            local function frame()
                runCallback("OnFrame")
                assert(not launch.promptMsg, launch.promptMsg)
            end
            local function toggle(control)
                GetCursorPos = function() return control:GetPos() end
                control:OnKeyDown("LEFTBUTTON")
                control:OnKeyUp("LEFTBUTTON")
            end
            build.viewMode = "IMPORT"
            frame()
            local _, editorY = editor:GetPos()
            local _, timerY = box:GetPos()
            assert(editorY + editor.height <= timerY)
            toggle(editor)
            main:ClosePopup()
            frame()
            assert(not editor.state and tab.lastCharacterHash=="keep")
            toggle(editor)
            main.popups[1].controls.confirm:Click()
            frame()
            frame()
            assert(editor.state and received==3 and tab.lastCharacterHash=="keep")
            assert(tab.charImportStatus:match("API lvl 17, waiting for lvl 18"), tab.charImportStatus)
            local refreshNow = tab.controls.refreshCharacterNow
            local function refreshEditor()
                assert(refreshNow:IsShown() and refreshNow:IsEnabled())
                refreshNow:Click()
                frame()
                frame()
            end
            hero.level = 18
            refreshEditor()
            assert(editor.state and received==4 and build.characterLevel==18, tab.charImportStatus)
            local undo = build.spec.undo[1]
            local function advance()
                now = now + 180
                frame()
                frame()
            end
            hero.experience = 2345
            advance()
            assert(received==5 and editor.state and undo==build.spec.undo[1])
            tracker.profileAmbiguous = true
            tracker.levelEvents = {
                {profile=tracker.profile, levelAt=tracker.levelAt, level=18},
                {profile=tracker.profile, levelAt=tracker.levelAt, level=19},
                {profile=require("sha2").sha256("test"), levelAt=tracker.levelAt, level=60}
            }
            refreshEditor()
            assert(tab.charImportStatus:match("waiting for lvl 19") and undo==build.spec.undo[1])
            -- A matching old event is not a lower bound. Neither a different
            -- name nor its case variant may block the selected character.
            tracker.profileAmbiguous = false
            tracker.levelEvents[1].profile = "another character"
            tracker.levelEvents[2].levelAt = os.date("%Y/%m/%d %H:%M:%S",now-7200)
            hero.level = 17
            refreshEditor()
            assert(tab.charImportStatus:match("waiting for lvl 18") and undo==build.spec.undo[1])
            hero.level, hero.class = 18, "Duelist2"
            hero.passives.hashes = {3731, 36189}
            hero.passives.skill_overrides["36189"] = {name="Bannerlord of the Vaal"}
            hero.equipment = {{name="",typeLine="Bastard Sword",frameType=0,ilvl=10,id="item",inventoryId="Weapon"}}
            hero.skills = {{typeLine="Cyclone",inventoryId="SkillSlots",properties={{name="Level",values={{"5",0}}}}},
                           {typeLine="Vaal Standard",inventoryId="AscendancySkills",properties={{name="Level",values={{"7",0}}}}}}
            build.viewMode = "TREE"
            advance()
            assert(editor.state and received==8 and build.characterLevel==18, tab.charImportStatus)
            assert(tab.controls.charSelect.list[1].detail=="Duelist lvl 18")
            assert(build.spec.allocNodes[36189] and build.spec.curAscendClassName=="Knight")
            assert(build.itemsTab.slots["Weapon 1"].selItemId~=0)
            local count, cyclone = 0, false
            for _, group in ipairs(build.skillsTab.socketGroupList) do
                local gem = group.gemList[1]
                if gem.nameSpec=="Vaal Standard" then count=count+1 end
                if gem.nameSpec=="Cyclone" and gem.level==5 then cyclone=true end
            end
            assert(count==1 and cyclone)
            build.skillsTab:AddUndoState()
            hero.level = 19
            advance()
            assert(not editor.state and box.state and received==9 and build.characterLevel==18)
            -- Sync editor can also start the timer. Dropping the timer stops both.
            toggle(box)
            tracker.levelEvents, tracker.level, tracker.levelManual = nil, 90, true
            toggle(editor)
            main.popups[1].controls.confirm:Click()
            advance()
            assert(box.state and editor.state and build.characterLevel==19 and received==10)
            -- Three fixed rewards and three free choices can be present in
            -- the passive response even when quest_stats contains no resists.
            local function resists()
                local out = build.calcsTab.mainEnv.player.output
                return {out.FireResistTotal, out.ColdResistTotal, out.LightningResistTotal, out.ChaosResistTotal}
            end
            local baseline = resists()
            local function checkRewards()
                local after = resists()
                for i = 1, 4 do
                    local wanted = i == 4 and 0 or 15
                    assert(after[i] == baseline[i]+wanted, "Quest resistance "..i.." changed by "..(after[i]-baseline[i]))
                end
                assert(build.spec.allocNodes[36189] and not build.spec.allocNodes[7855])
                assert(build.configTab.input["questAct 1ClearfellBeira"])
                assert(build.configTab.input["questAct 4Halls Of The DeadNgamahu's Test"]=="+5% to Fire Resistance")
                assert(editor.state and box.state)
            end
            hero.passives.hashes = {3731, 36189, 34570, 49308, 49123, 7855, 61559, 30762}
            for id, value in pairs({[7855]={"Tattoo3_2Used_", "Fire"}, [61559]={"Tattoo2_2Used", "Cold"},
                                     [30762]={"Tattoo1_2Used","Lightning"}}) do
                hero.passives.skill_overrides[tostring(id)] = {
                    id="QuestFlagRewardPassive"..value[1], isFree=true,
                    stats={"+5% to [Resistances|"..value[2].." Resistance]"}}
            end
            hero.passives.quest_stats = {"61 [BrokenFace|Broken Boss Faces]"}
            advance()
            checkRewards()
            hero.passives.quest_stats = {"+10% to Fire Resistance", "+10% to Cold Resistance",
                "+10% to Lightning Resistance", "+5% to Fire Resistance", "+5% to Cold Resistance",
                "+5% to Lightning Resistance"}
            advance()
            checkRewards()
            -- An unrecognised multi-line override must never grant the
            -- recognised first line or inject its own modifiers.
            hero.passives.quest_stats = {}
            hero.passives.skill_overrides["7855"].stats[2] = "+99999 to maximum Life"
            advance()
            local after = resists()
            assert(after[1] == baseline[1]+10 and after[2] == baseline[2]+15 and after[3] == baseline[3]+15)
            assert(build.calcsTab.mainEnv.player.output.Life < 99999)
            assert(tab.charImportStatus:match("Quest Rewards"),tab.charImportStatus)
            advance()
            assert(tab.charImportStatus:match("Editor current") and tab.charImportStatus:match("Quest Rewards"))
            hero.passives.hashes = {3731, 36189}
            hero.passives.skill_overrides = {["36189"]={name="Bannerlord of the Vaal"}}
            advance()
            assert(not tab.charImportStatus:match("Quest Rewards"))
            for i, value in ipairs(resists()) do assert(value==baseline[i]) end
            toggle(box)
            assert(not editor.state and not box.state)
            -- An error after importing the tree must restore the in-memory
            -- build, including unsaved edits, without writing a build file.
            main.disableDevAutoSave = true
            build.characterLevel = 23
            function tab:ImportItemsAndSkills() error("simulated failure") end
            toggle(editor)
            main.popups[1].controls.confirm:Click()
            advance()
            assert(main.newMode=="BUILD" and not box.state and not editor.state)
            frame()
            assert(build.characterLevel==23 and build.spec.allocNodes[36189])
            assert(build.itemsTab.slots["Weapon 1"].selItemId~=0 and not build.dbFileName)
            return "OK"
        """
        from poegraph.local_character import last_import

        snapshot = self.root / "poe_api_response.json"
        script = script.replace(b"snapshot.tmp", snapshot.as_posix().encode())
        with patch.object(engine, "_BASELINES", script), chdir(POB / "src"):
            self.assertEqual(engine._run(1), "OK")
        _, payload = last_import(self.root / "PoB.exe", "Test")
        self.assertEqual(payload["character"]["level"], 19)
