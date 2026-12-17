	-- Optional local snapshot timer for PoB 2 v0.26.0. Off for each new build.
	do
		local picker = self.controls.charSelect
		local box = new("CheckBoxControl"):CheckBoxControl({ "LEFT", picker, "RIGHT" },
			{ 200, 0, 18 }, "Auto-refresh (3 min)", nil,
			"Refresh the selected character every 3 minutes while this build is open.\n" ..
			"Enable Sync editor to update the open build too.", false)
		self.controls.autoRefreshSnapshot = box
		local editor = new("CheckBoxControl"):CheckBoxControl({ "BOTTOMRIGHT", box, "TOPRIGHT" },
			{ 0, -4, 18 }, "Sync editor", nil,
			"Fetch the character and update level, tree, jewels, gear and skills.\n" ..
			"Wait if the local Build Atlas tracker has a newer level for this character.\n" ..
			"Manual edits pause editor sync. No automatic save.", false)
		self.controls.autoRefreshEditor = editor
		local latest, applied, edited, pending, rewardNote
		local nextAt = 0
		local function requestFresh()
			latest, pending, nextAt = nil, false, 0
		end
		local refresh = new("ButtonControl"):ButtonControl({ "LEFT", self.controls.charSelectLeague, "RIGHT" },
			{ 14, 0, 110, 18 }, "Refresh now", requestFresh)
		refresh.shown = function() return box.state end
		refresh.enabled = function() return self.charImportMode == "SELECTCHAR" and nextAt > 0 end
		self.controls.refreshCharacterNow = refresh
		local function active()
			return main.mode == "BUILD" and not main.newMode and self.build.importTab == self
		end
		local function selected()
			local row = picker.list[picker.selIndex]
			local realm = realmList[self.controls.accountRealm.selIndex]
			if row and row.char and realm and realm.realmCode == "poe2" then
				return row.char.name
			end
		end
		box.enabled = function()
			return box.state or (self.charImportMode == "SELECTCHAR" and selected() ~= nil)
		end
		editor.enabled = function()
			return editor.state or (self.charImportMode == "SELECTCHAR" and selected() ~= nil)
		end

		local function pause(status)
			editor.state = false
			applied, edited, pending, rewardNote = nil, nil, nil, nil
			if status then self.charImportStatus = status end
		end

		local function stop(status)
			pause()
			latest = nil
			main.onFrameFuncs[box] = nil
			box.state = false
			if status then self.charImportStatus = status end
		end

		-- PoB removes shared items from every set when replacing equipment.
		local function blocked()
			local b, c = self.build, self.controls
			if #b.treeTab.specList ~= 1 or #b.itemsTab.itemSetOrderList ~= 1
				or #b.skillsTab.skillSetOrderList ~= 1 or #b.configTab.configSetOrderList ~= 1 then
				return "Use a build with one tree, item set, skill set and configuration."
			end
			if not (c.charImportTreeClearJewels.state and c.charImportItemsClearItems.state
				and c.charImportItemsClearSkills.state) or c.charImportItemsIgnoreWeaponSwap.state then
				return "Check all three Delete options and uncheck Ignore weapon swap."
			end
		end

		-- Import itself marks the build unsaved. Compare the heads of PoB's undo
		-- histories instead, including edits made while a download is in flight.
		local function watchEdits()
			local b = self.build
			local spec, tree, items = b.spec, b.spec.undo[1], b.itemsTab.undo[1]
			local skills, config = b.skillsTab.undo[1], b.configTab.undo[1]
			local level, auto = b.characterLevel, b.characterLevelAutoMode
			edited = function()
				return b.spec ~= spec or spec.undo[1] ~= tree or b.itemsTab.undo[1] ~= items
					or b.skillsTab.undo[1] ~= skills or b.configTab.undo[1] ~= config
					or b.characterLevel ~= level or b.characterLevelAutoMode ~= auto
			end
		end

		-- A granted effect can appear both in skills[] and in a PoB-generated
		-- group. Only merge an unambiguous pair with the same effect and origin.
		local function mergeGrants(hero)
			local origins, grants = {}, {}
			local function unique(map, key, value)
				if map[key] == nil then map[key] = value else map[key] = false end
			end
			for _, skill in ipairs(hero.skills) do
				unique(origins, skill.typeLine, skill.inventoryId == "AscendancySkills" and "tree"
					or skill.inventoryId == nil and "item" or false)
			end
			local b = self.build
			local list = b.skillsTab.socketGroupList
			local primary = list[b.mainSocketGroup]
			for _, group in ipairs(list) do
				local gem = group.gemList[1]
				local origin = group.sourceNode and "tree" or group.sourceItem and "item"
				if origin and gem and gem.skillId and origins[gem.nameSpec] == origin then
					unique(grants, gem.skillId, group)
				end
			end
			for i = #list, 1, -1 do
				local group = list[i]
				local gem = group.gemList[1]
				local grant = gem and not group.source and grants[gem.skillId]
				if grant and #grant.gemList == 1 then
					for j = 2, #group.gemList do t_insert(grant.gemList, group.gemList[j]) end
					b.skillsTab:ProcessSocketGroup(grant)
					if primary == group then primary = grant end
					t_remove(list, i)
					grants[gem.skillId] = nil
				end
			end
			if primary then b.mainSocketGroup = isValueInArray(list, primary) end
		end

		-- Free quest passives in the PoE 2 response are not allocated tree
		-- nodes. The mapping is checked against poegraph.character._QUEST_FLAGS.
		local rewardNodes = {
			[34570]="Beira", [46213]="King In The Mists", [17386]="Candlemass",
			[49308]="Sisters of Garukhan Shrine", [14354]="Ignagduk", [49123]="Blackjaw",
			[9654]="Silent Hall", [48343]="Molten Shrine", [55625]="Lythara",
			[22820]="Medallion", [52660]="Venom Draught", [30762]="Tawhoa's Test",
			[61559]="Tasalio's Test", [7855]="Ngamahu's Test", [64768]="Goddess of Justice",
			[61963]="Tribal Medicine", [7753]="Uhtred's Boon", [44745]="Vorana's Boon",
			[57906]="Medved's Boon",
		}
		local function rewardKey(text)
			return escapeGGGString(text):lower():gsub("%s+", " "):gsub("^ ", ""):gsub(" $", "")
		end
		local function importTree(hero)
			-- Only edit the disposable import copy. The API response and the
			-- snapshot used to detect subsequent changes stay intact.
			local p, flags, choices = hero.passives, {}, {}
			for _, nodes in pairs(p.specialisations) do
				for _, id in ipairs(nodes) do assert(not rewardNodes[id]) end
			end
			for i = #p.hashes, 1, -1 do
				local id = p.hashes[i]
				local info = rewardNodes[id]
				if info then
					assert(not flags[info])
					local override = p.skill_overrides[tostring(id)]
					if override then
						assert(type(override) == "table" and override.isFree == true and type(override.id) == "string"
							and override.id:match("^QuestFlagRewardPassive[%w_]+$"))
						if type(override.stats) == "table" then
							choices[info] = rewardKey(table.concat(override.stats, " "))
						end
					end
					flags[info] = true
					p.skill_overrides[tostring(id)] = nil
					t_remove(p.hashes, i)
				end
			end
			for key in pairs(p.skill_overrides) do assert(not rewardNodes[tonumber(key)]) end
			self:ImportPassiveTreeAndJewels(hero)
			local b, config = self.build, self.build.configTab
			local act = tonumber(tostring(b.Act):match("^Act (%d+)$"))
			if act and act >= 1 and act <= 6 and hero.level < b.acts[b.maxActs].level then
				config.input.resistancePenalty = -10 * (act - 1)
			elseif not next(flags) then
				return false
			end
			-- Reuse the native switches populated from quest_stats. Neither
			-- duplicate an existing reward nor apply arbitrary text as a mod.
			local spirit = {["King In The Mists"]=true, Ignagduk=true, Lythara=true}
			local exactSpirit = flags["King In The Mists"] or flags.Ignagduk or flags.Lythara
			for _, quest in ipairs(data.questRewards) do
				local info = quest.Info
				if quest.useConfig and (flags[info] or (exactSpirit and spirit[info])) then
					local key = "quest" .. quest.Description .. quest.Area .. info
					if quest.Stat then
						config.input[key] = flags[info] == true
					elseif quest.Options and choices[info] then
						for _, option in ipairs(quest.Options) do
							if rewardKey(option) == choices[info] then
								config.input[key] = option
								break
							end
						end
					end
					if config.input[key] and config.input[key] ~= "None" then flags[info] = nil end
				end
			end
			config:BuildModList()
			config:UpdateControls()
			config.modFlag, b.buildFlag = true, true
			return next(flags) ~= nil
		end

		local function importEditor(hero)
			local checkRewards = importTree(hero)
			self:ImportItemsAndSkills(hero)
			mergeGrants(hero)
			self.lastCharacterHash = common.sha1(hero.name)
			self.lastLeague = hero.league
			wipeGlobalCache()
			self.build.calcsTab:BuildOutput(true)
			self.build:RefreshStatList()
			watchEdits()
			return checkRewards
		end

		-- A recent, automatic level event is a lower bound, never a source
		-- of gear, passives or a synthetic API level. No game files are read.
		local function trackedLevel(name)
			local folder = os.getenv("LOCALAPPDATA")
			if not folder or not folder:match("^%a:[/\\]") then return end
			local file = io.open(folder .. "/Build Atlas/tracker.json", "rb")
			if not file then return end
			local raw = file:read(262145)
			file:close()
			if not raw or #raw > 262144 then return end
			local state = dkjson.decode(raw)
			if type(state) ~= "table" or state.auto ~= true then return end
			local profile = require("sha2").sha256(name)
			local event = state
			if type(state.levelEvents) == "table" then
				-- The campaign tracker cannot identify a party member, but the
				-- selected PoB character gives us an exact, case-sensitive hash.
				-- Validate only its newest event. Never resurrect an older level.
				event = nil
				for i = #state.levelEvents, 1, -1 do
					local candidate = state.levelEvents[i]
					if type(candidate) == "table" and candidate.profile == profile then
						event = candidate
						break
					end
				end
			elseif state.levelEvents ~= nil or state.profileAmbiguous or state.levelManual ~= false then
				return
			end
			if type(event) ~= "table" or event.profile ~= profile or type(event.levelAt) ~= "string"
				or type(event.level) ~= "number" or event.level % 1 ~= 0 or event.level < 1 or event.level > 100 then return end
			local y, m, d, h, min, s = event.levelAt:match("^(%d%d%d%d)/(%d%d)/(%d%d) (%d%d):(%d%d):(%d%d)$")
			if not y then return end
			local stamp = os.time({year=y,month=m,day=d,hour=h,min=min,sec=s})
			if stamp and os.date("%Y/%m/%d %H:%M:%S", stamp) == event.levelAt then
				local age = os.time() - stamp
				if age >= 0 and age <= 3600 then return event.level end
			end
		end

		local function updateEditor()
			pending = false
			local b, hero = self.build, latest
			local tree = b.latestTree
			local p = hero.passives
			if type(hero.level) ~= "number" or hero.level < 1 or hero.level > 100
				or type(hero.league) ~= "string" or type(hero.jewels) ~= "table"
				or type(p.hashes) ~= "table" or type(p.specialisations) ~= "table"
				or type(p.skill_overrides) ~= "table" or type(p.jewel_data) ~= "table"
				or type(p.quest_stats) ~= "table" or not (tree.classNameMap[hero.class]
				or tree.ascendNameMap[hero.class] or tree.internalAscendNameMap[hero.class]) then
				return pause("Incomplete character. Editor sync off.")
			end
			local row = picker.list[picker.selIndex]
			local valid, logged = pcall(trackedLevel, hero.name)
			local known = math.max(tonumber(row.char.level) or 0, applied and applied.level or 0,
				valid and logged or 0)
			if hero.level < known then
				self.charImportStatus = s_format("API lvl %d, waiting for lvl %d", hero.level, known)
				return
			end
			local detail = s_format("lvl %d at %s", hero.level, os.date("%H:%M:%S"))
			if applied and tableDeepEquals(applied, hero) and tableDeepEquals(hero, applied) then
				self.charImportStatus = "Editor current, " .. detail .. rewardNote
				return
			end
			local ok, backup = pcall(b.SaveDB, b, "code")
			if not ok or not backup then return pause("Cannot back up build. Editor sync off.") end
			local imported, checkRewards = pcall(importEditor, copyTable(hero))
			if not imported then
				stop()
				main:SetMode("BUILD", b.dbFileName or false, b.buildName, backup)
				main:OpenMessagePopup("Editor sync stopped", "Import failed. Reloading the previous build from memory.")
				return
			end
			row.char.level = hero.level
			if row.detail then row.detail = row.detail:gsub("lvl %d+", "lvl " .. hero.level, 1) end
			applied = hero
			rewardNote = checkRewards and ". Check Quest Rewards." or ""
			self.charImportStatus = "Editor updated, " .. detail .. rewardNote
		end

		editor.changeFunc = function(enabled)
			if not enabled then return pause("Editor sync off. Snapshot timer on.") end
			editor.state = false
			local name, reason = selected(), blocked()
			if reason then return main:OpenMessagePopup("Sync editor", reason) end
			main:OpenConfirmPopup("Sync editor", "Replace this build's level, tree, jewels, gear and skills with " ..
				name .. "'s?\nQuest settings and resistance penalties also follow the character.\n" ..
				"Checks the local Build Atlas tracker for a newer level.\n" ..
				"Save any edits you want to keep first. Sync does not save to disk.", "Sync", function()
				if not active() or selected() ~= name or self.charImportMode ~= "SELECTCHAR" or blocked() then return end
				if not box.state then
					box.state = true
					box.changeFunc(true)
				end
				editor.state = true
				watchEdits()
				requestFresh()
			end)
		end

		box.changeFunc = function(enabled)
			local name = selected()
			if not enabled or not name then
				stop("Auto-refresh off.")
				return
			end
			requestFresh()
			local function tick()
				if not active() then return stop() end
				if name ~= selected() then return stop("Selection changed. Auto-refresh off.") end
				if editor.state and (edited() or blocked()) then
					pause("Build changed. Editor sync off.")
				end
				if self.charImportMode == "IMPORTING" then
					return
				elseif self.charImportMode ~= "SELECTCHAR" then
					stop()
				elseif os.time() >= nextAt then
					self.charImportMode = "IMPORTING"
					self.charImportStatus = "Refreshing snapshot..."
					main.api:DownloadCharacter("poe2", name, function(body, err)
						if self.charImportMode ~= "IMPORTING" then return end
						self.charImportMode = "SELECTCHAR"
						if main.onFrameFuncs[box] ~= tick then return end
						if not active() then return stop() end
						if err == main.api.ERROR_NO_AUTH or err == "Response code: 401" then
							self.charImportMode = "AUTHENTICATION"
							stop("Sign in again. Auto-refresh off.")
						elseif err == "Response code: 429" then
							stop("Rate limited. Auto-refresh off.")
						elseif err or type(body) ~= "string" then
							stop("Download failed. Auto-refresh off.")
						elseif name ~= selected() then
							stop("Selection changed. Auto-refresh off.")
						else
							local ok, data = pcall(dkjson.decode, body)
							local hero = ok and type(data) == "table" and data.character
							if type(hero) ~= "table" or hero.name ~= name or hero.realm ~= "poe2"
								or hero.deleted or hero.expired
								or type(hero.passives) ~= "table" or type(hero.equipment) ~= "table"
								or type(hero.skills) ~= "table" then
								stop("Invalid snapshot. Auto-refresh off.")
								return
							end
							self.charImportStatus = "Snapshot received, lvl " .. tostring(hero.level) .. " at " .. os.date("%H:%M:%S")
							-- Ignore account metadata and XP-only changes. Apply on the
							-- next frame, after checking selection and local edits again.
							latest = {name=name, class=hero.class, level=hero.level, league=hero.league,
								passives=hero.passives, jewels=hero.jewels, equipment=hero.equipment, skills=hero.skills}
							pending = editor.state
							nextAt = os.time() + 180
						end
					end)
				elseif pending and not main.popups[1] and not self.build.itemsTab.displayItem then
					updateEditor()
				end
			end
			main.onFrameFuncs[box] = tick
		end
	end
