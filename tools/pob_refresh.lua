	-- Optional local snapshot timer for PoB 2 v0.26.0. Off for each new build.
	do
		local picker = self.controls.charSelect
		local box = new("CheckBoxControl"):CheckBoxControl({ "LEFT", picker, "RIGHT" },
			{ 200, 0, 18 }, "Auto-refresh (3 min)", nil,
			"Refresh the selected character in poe_api_response.json while this build is open.\n" ..
			"Does not replace the tree, items or skills in the editor.", false)
		self.controls.autoRefreshSnapshot = box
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

		local function stop(status)
			main.onFrameFuncs[box] = nil
			box.state = false
			if status then self.charImportStatus = status end
		end

		box.changeFunc = function(enabled)
			local name = selected()
			if not enabled or not name then
				stop("Auto-refresh off.")
				return
			end
			local nextAt = 0
			local function tick()
				if main.mode ~= "BUILD" or self.build.importTab ~= self then
					stop()
				elseif name ~= selected() then
					stop("Selection changed. Auto-refresh off.")
				elseif self.charImportMode == "IMPORTING" then
					return
				elseif self.charImportMode ~= "SELECTCHAR" then
					stop()
				elseif os.time() >= nextAt then
					self.charImportMode = "IMPORTING"
					self.charImportStatus = "Refreshing snapshot..."
					-- The same PoB download and limiter as the import buttons. Skip the
					-- editor callbacks, including updates to the build's character hash.
					main.api:DownloadCharacter("poe2", name, function(body, err)
						if self.charImportMode ~= "IMPORTING" then return end
						self.charImportMode = "SELECTCHAR"
						if main.onFrameFuncs[box] ~= tick then return end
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
								or type(hero.passives) ~= "table" or type(hero.equipment) ~= "table"
								or type(hero.skills) ~= "table" then
								stop("Invalid snapshot. Auto-refresh off.")
								return
							end
							self.charImportStatus = "Snapshot received at " .. os.date("%H:%M:%S")
							nextAt = os.time() + 180
						end
					end)
				end
			end
			main.onFrameFuncs[box] = tick
		end
	end
