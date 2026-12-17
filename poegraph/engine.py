"""Isolated Windows worker for fixed calculations against the pinned PoB2 engine."""

from contextlib import contextmanager
import ctypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import threading

if __name__ == "__main__":
    # The isolated -I worker has no package search path.
    from runpy import run_path
    MATH_INPUTS = run_path(str(Path(__file__).with_name("math_inputs.py")))["MATH_INPUTS"]
    COMBAT = run_path(str(Path(__file__).with_name("combat.py")))["COMBAT"]
else:
    from .combat import COMBAT
    from .math_inputs import MATH_INPUTS


_POB = Path(__file__).resolve().parents[1] / ".cache" / "pob"
_DLL = _POB / "runtime" / "lua51.dll"
_SHA256 = "b11ad41b03d7aabe379fc38c1a490cfc53d7ab7d4d99c5bfadbbb27c09883e29"
_BOOT = b"""
arg = {}
package.path = './?.lua;../runtime/lua/?.lua;../runtime/lua/?/init.lua'
package.cpath = ''
package.preload['lua-utf8'] = open_utf8
open_utf8 = nil
-- Ignore local profile settings, including any previous build or account.
local open = io.open
io.open = function(path, mode)
    if path:match("Settings%.xml$") then return nil end
    return open(path, mode)
end
dofile('HeadlessWrapper.lua')
assert(newBuild, 'PoB initialization failed')
"""
_BASELINES = _BOOT + b"""
local requested = ...
local first = requested == 0 and 1 or requested
local last = requested == 0 and 100 or requested
newBuild()
build.characterLevelAutoMode = false
build.characterLevel = first
-- PoB checks the campaign reward boxes even on a new level-one character.
for key in pairs(build.configTab.input) do
    if key:match("^quest") then build.configTab.input[key] = false end
end
build.configTab:BuildModList()
local results = {}
for id, class in pairs(build.spec.tree.classes) do
    build.spec:SelectClass(id)
    local rows = {}
    for level = first, last do
        build.characterLevel = level
        build.configTab:UpdateLevel()
        local stats = build.calcsTab.calcs.buildOutput(build, "MAIN").player.output
        assert(stats.Life and stats.Str and stats.Dex and stats.Int, class.name)
        rows[#rows + 1] = {Life=stats.Life, Str=stats.Str, Dex=stats.Dex, Int=stats.Int}
    end
    results[class.name] = rows
end
return require('dkjson').encode(results)
"""

_EQUIPMENT = _BOOT + MATH_INPUTS + COMBAT + b"""
local json = require('dkjson')
-- No profile, saved builds or external downloads are needed for this calculation.
io.open = function() return nil end
local fields = {
    'Life', 'LifeUnreserved', 'Mana', 'ManaUnreserved', 'EnergyShield', 'Armour',
    'Evasion', 'Spirit', 'SpiritUnreserved', 'BlockChance', 'EvadeChance',
    'Str', 'Dex', 'Int', 'ReqStr', 'ReqDex', 'ReqInt', 'FireResist', 'ColdResist',
    'LightningResist', 'ChaosResist', 'FireResistOverCap', 'ColdResistOverCap',
    'MissingFireResist', 'MissingColdResist', 'MissingLightningResist', 'MissingChaosResist',
    'LightningResistOverCap', 'ChaosResistOverCap', 'TotalDPS', 'CombinedDPS',
    'FullDPS', 'TotalDot', 'AverageDamage', 'AverageHit', 'CritChance', 'CritMultiplier',
    'HitChance', 'Speed', 'ManaCost', 'ManaCostPerSecond', 'ManaRegen', 'LifeRegen',
    'ManaLeechGainRate', 'LifeLeechGainRate', 'LifeOnHitRate', 'ManaOnHitRate',
    'TotalEHP', 'PhysicalMaximumHitTaken', 'FireMaximumHitTaken', 'ColdMaximumHitTaken',
    'LightningMaximumHitTaken', 'ChaosMaximumHitTaken', 'EffectiveMovementSpeedMod',
}
-- Item:BuildModList skips the whole line if the parser leaves any 'extra'
-- text, even when it recognized part of the modifier. Match its variant check.
local function checkMods(item, slotName, unsupported, inactiveSupplies)
    for _, lines in ipairs({item.buffModLines, item.enchantModLines, item.runeModLines,
                            item.implicitModLines, item.explicitModLines}) do
        for _, line in ipairs(lines) do
            -- When buying gear, charms stay off in all scenarios. Their
            -- exact, built-in trigger is metadata, not a permanent stat.
            local trigger = inactiveSupplies and item.type == 'Charm' and line.line == item.base.implicit
                and line.line:match('^Used when ') and #line.modList == 0
            if line.extra and not trigger and not line.disabled and item:GetModLineVariantCount(line) > 0 then
                -- Mark the exact built-in kill effect, never pasted text in
                -- an explicit, rune or enchant slot. Keep reporting the line.
                local purify = lines == item.implicitModLines and item.base.type == 'Two Hand Sword'
                    and (slotName == 'Weapon 1' or slotName == 'Weapon 2')
                    and line.line == 'Purifies on Killing Blow' and line.line == item.base.implicit
                table.insert(unsupported, {
                    slot=slotName, line=line.line, partial=#line.modList > 0,
                    purifyImplicit=purify or nil,
                })
            end
        end
    end
end
-- Export operands at the boundary between PoB's modifier engine and its final
-- aggregation. Python recomputes pools and per-hand hit DPS from these values.
local function operands(player)
    local db, out, skill = player.modDB, player.output, player.mainSkill
    local pools, hits = {}, {}
    for _, key in ipairs({'Life', 'Mana', 'Spirit'}) do
        pools[key] = {
            base=db:Sum('BASE', nil, key), extra=db:Sum('BASE', nil, 'Extra'..key),
            total=db:Sum('BASE', nil, key..'Total'), inc=db:Sum('INC', nil, key),
            more=db:More(nil, key), override=db:Override(nil, key),
            converted=db:Sum('BASE', nil, key..'ConvertToEnergyShield',
                             key..'ConvertToArmour', key..'ConvertToEvasion'),
        }
    end
    local function hit(row)
        if not row or not row.AverageDamage then return end
        local components = {}
        for _, name in ipairs({'Physical','Lightning','Cold','Fire','Chaos'}) do
            components[name] = {ordinary=row[name..'HitAverage'], critical=row[name..'CritAverage']}
        end
        hits[#hits+1] = {
            components=components, crit=row.CritChance, hit=row.HitChance,
            mult=row.DpsMultiplier, averageHit=row.AverageHit,
        }
    end
    local flags = skill.activeEffect.statSet.skillFlags
    if flags.attack then
        hit(out.MainHand)
        hit(out.OffHand)
    else
        hit(out)
    end
    return {
        pools=pools, chaosInoculation=out.ChaosInoculation, hands=hits,
        extended=mathInputs(build.calcsTab.mainEnv),
        speed=out.HitSpeed or out.Speed, quantity=out.QuantityMultiplier or 1,
        fakeHit=flags.fakeHit, combined=skill.skillData.combinesHitsWhenDualWielding,
    }
end
local function numericStats(output)
    local stats = {}
    for _, key in ipairs(fields) do
        local value = output[key == 'ManaCostPerSecond' and 'ManaPerSecondCost' or key]
        if type(value) == 'number' and math.abs(value) < math.huge then
            stats[key] = value
        end
    end
    return stats
end
local function equipmentData(item)
    local data = {base=item.baseName, level=item.itemLevel, rarity=item.rarity, kind=item.base.type}
    if item.type == 'Belt' then data.charmSlots = item.charmLimit or 0 end
    if item.type == 'Charm' then data.buff = item.base.charm.buff end
    local effects = item.flaskData or item.charmData
    if effects then
        data.recovery = effects.lifeTotal or effects.manaTotal
        data.instant = effects.lifeInstant or effects.manaInstant
        data.duration = effects.duration
        data.charges = effects.chargesUsed
        data.capacity = effects.chargesMax
    end
    return data
end
-- Mirror SkillsTab:UpdateGlobalGemCountAssignments for the active skill
-- set, including alternate weapon sets. Do not guess which skills to turn
-- off. Only show a breakdown when it matches the engine's own warning.
local function countedGroups(warnings)
    local count
    for _, warning in ipairs(warnings) do
        count = warning:match('^You have too many gem groups allocated%. Max allowed is %d+%. You have (%d+) non%-item/non%-granted gem groups allocated%.$')
        if count then break end
    end
    if not count then return end
    local groups = {}
    for index, group in ipairs(build.skillsTab.socketGroupList) do
        if group.enabled then
            for _, gem in ipairs(group.gemList) do
                local effect = gem.grantedEffect or gem.gemData and gem.gemData.grantedEffect
                if gem.enabled and not (gem.fromItem or gem.fromTree
                        or effect and (effect.support or effect.fromItem or effect.fromTree)) then
                    local sets, total = {}, build.itemsTab:GetWeaponSetCount()
                    for n = 1, total do
                        if group['set'..n] then sets[#sets+1] = n end
                    end
                    groups[#groups+1] = {
                        index=index, main=index == build.mainSocketGroup,
                        name=gem.gemData and gem.gemData.name or effect and effect.name or '?',
                        sets=#sets > 0 and #sets < total and sets or nil,
                    }
                    break
                end
            end
        end
    end
    if #groups == tonumber(count) then return groups end
end
local function snapshot(warnings, withGear, shopping)
    -- On import PoB counts the saved groups before CalcSetup marks default
    -- attacks and other grants as fromItem/fromTree. Recount after grants
    -- resolve, just as the Skills tab does. A round-trip must not turn a
    -- weapon's default attack into an extra player-allocated skill.
    local previous = GlobalGemAssignments.GemGroupCount
    build.skillsTab:UpdateGlobalGemCountAssignments()
    if previous ~= GlobalGemAssignments.GemGroupCount then
        wipeGlobalCache()
        build.calcsTab:BuildOutput(true)
        build:RefreshStatList()
    end
    local tab = build.itemsTab
    local env = build.calcsTab.mainEnv
    local skill = env.player.mainSkill
    local stats = numericStats(env.player.output)
    local items = setmetatable({}, {__jsontype='object'})
    local gear = withGear and setmetatable({}, {__jsontype='object'}) or nil
    local weaponTypes = setmetatable({}, {__jsontype='object'})
    local selected, allocated = setmetatable({}, {__jsontype='object'}), {}
    for id in pairs(build.spec.allocNodes) do allocated[#allocated+1] = id end
    local unsupported = {}
    local current, required = tab.activeItemSet.weaponSet, 0
    local sockets = {}
    for key, control in pairs(tab.slots) do
        local equip = tab.items[control.selItemId]
        local socket = withGear and control.nodeId and build.spec.allocNodes[control.nodeId]
        if socket and not socket.charmSocket and not socket.expansionJewel then
            sockets[#sockets+1] = key
        else
            socket = nil
        end
        if equip and (not control.nodeId or shopping and socket)
                and (not control.weaponSet or control.weaponSet == current) then
            local slotName = baseWeaponSlotName(key)
            selected[key] = control.selItemId
            items[slotName] = equip.name or equip.baseName
            if gear then gear[slotName] = equipmentData(equip) end
            if slotName == 'Weapon 1' or slotName == 'Weapon 2' then
                weaponTypes[slotName] = equip.base.type
            end
            required = math.max(required, equip.requirements.level or 0)
            checkMods(equip, slotName, unsupported, shopping and not control.active)
        end
    end
    table.sort(sockets)
    for _, warning in ipairs(build.controls.warnings.lines) do
        if type(warning) == 'string' then
            table.insert(warnings, (warning:gsub('%^x%x%x%x%x%x%x', ''):gsub('%^%d', '')))
        end
    end
    if skill.disableReason then table.insert(warnings, skill.disableReason) end
    local group = build.skillsTab.socketGroupList[build.mainSocketGroup]
    local raw = operands(env.player)
    local flags = skill.activeEffect.statSet.skillFlags
    local profile = {attack=flags.attack or false, spell=flags.spell or false,
                     melee=flags.melee or false, area=flags.area or false,
                     projectile=flags.projectile or false, ci=raw.chaosInoculation or false}
    -- Only the actual hit components of the active skill, after conversions.
    -- Do not infer the damage type of a DoT or a minion from the weapon.
    local hits = setmetatable({}, {__jsontype='object'})
    if not raw.fakeHit then
        for _, hand in ipairs(raw.hands) do
            for name, component in pairs(hand.components) do
                local value = component.ordinary or 0
                if value > 0 and value < math.huge then hits[name] = (hits[name] or 0) + value end
            end
        end
    end
    profile.hits = hits
    -- Read the modifiers applied by PoB. A flag, a choice and quest_stats
    -- can all describe the same reward. Never add anything to the result.
    local quests = {}
    for _, key in ipairs({"FireResist", "ColdResist", "LightningResist"}) do
        quests[key] = env.modDB:Sum("BASE", {source="Quest"}, key, "ElementalResist")
    end
    return {
        stats=stats, combat=combatState(env), items=items, gear=gear, shopping=shopping or nil,
        resistance={penalty=env.configInput.resistancePenalty or -60, quests=quests},
        extraRing=env.modDB:Flag(nil, 'AdditionalRingSlot') or false,
        sockets=withGear and sockets or nil, coins=env.modDB:Flag(nil, 'EnableProsperosCoins') or false,
        charmLimit=math.min(3, env.modDB:Override(nil, 'CharmLimit') or env.modDB:Sum('BASE', nil, 'CharmLimit')),
        unsupported=unsupported, skill=skill.activeEffect.grantedEffect.name,
        allocated=allocated, selected=selected, skillId=skill.activeEffect.grantedEffect.id,
        weaponTypes=weaponTypes, mainGroup=build.mainSocketGroup,
        groupSkill=group and group.mainActiveSkill or 1,
        requiredLevel=required, disabled=skill.disableReason or false, operands=raw, profile=profile,
        className=build.spec.curClassName, level=build.characterLevel, weaponSet=current,
        enemyLevel=env.enemyLevel, enemy=build.configTab.input.enemyIsBoss,
        showAverage=skill.activeEffect.statSet.skillFlags.showAverage or false,
        ascendancy=build.spec.curAscendClassId ~= 0 and build.spec.curAscendClassName or '',
    }
end
local function loadOriginal(xml, explicitCombat)
    wipeGlobalCache()
    loadBuildFromXML(xml, 'Local calculator')
    if __mainObject__.promptMsg or not build.spec or build.targetVersion ~= liveTargetVersion then return false end
    local mode = not explicitCombat and xml:match('^<PathOfBuilding2[^>]- atlasCombat="(%w+)"')
    scenario = nil
    if mode == "auto" then
        scenario = {mode=mode}
        -- A new main group may need different movement and support conditions
        -- before the baseline, just as it does after a passive or item change.
        applyCombat(scenario)
    elseif mode == "manual" then
        local state = combatState(build.calcsTab.mainEnv)
        state.mode = mode
        scenario = state
    end
    return true
end
-- Main hand must be selected before the off-hand slot is validated.
local function equip(swaps, layout, shopping)
    local tab = build.itemsTab
    local ids = {}
    local protected = {}
    local off = weaponSetSlotName('Weapon 2', tab.activeItemSet.weaponSet)
    if shopping then
        -- Protect actual item IDs, including the inactive weapon sets. Two
        -- rares with the same name can have completely different modifiers.
        local changed = {}
        for _, swap in ipairs(swaps) do
            changed[weaponSetSlotName(swap.slot, tab.activeItemSet.weaponSet)] = true
        end
        for key, control in pairs(tab.slots) do
            if not changed[key] and (control.selItemId or 0) > 0 then
                protected[key] = control.selItemId
            end
        end
    elseif layout then
        local main = weaponSetSlotName('Weapon 1', tab.activeItemSet.weaponSet)
        if not tab.slots[main] or not tab.slots[off] then return 'slot' end
        -- Replace the entire active pair in this disposable copy. In particular,
        -- do not depend on PopulateSlots to drop the previous second item.
        for key, control in pairs(tab.slots) do
            if key ~= main and key ~= off and (control.selItemId or 0) > 0 then
                protected[key] = control.selItemId
            end
        end
        tab.slots[off]:SetSelItemId(0)
        tab.slots[main]:SetSelItemId(0)
    end
    for _, swap in ipairs(swaps) do
        local item = new('Item'):Item(swap.item)
        if not item.base then return 'item' end
        if layout and item.base.type ~= swap.expectedType then return swap.role end
        local target = weaponSetSlotName(swap.slot, tab.activeItemSet.weaponSet)
        if not tab.slots[target] or not tab:IsItemValidForSlot(item, target) then
            return 'slot'
        end
        tab:AddItem(item, true)
        tab.slots[target]:SetSelItemId(item.id)
        ids[target] = item.id
    end
    tab:PopulateSlots()
    wipeGlobalCache()
    build.calcsTab:BuildOutput(true)
    if scenario then applyCombat(scenario) end
    build:RefreshStatList()
    for key, id in pairs(ids) do
        if tab.slots[key].selItemId ~= id or not tab:IsItemValidForSlot(tab.items[id], key) then
            return 'slot'
        end
    end
    if layout == 'twoHand' and tab.slots[off].selItemId ~= 0 then return 'occupied' end
    for key, id in pairs(protected) do
        if not tab.slots[key] or tab.slots[key].selItemId ~= id then return shopping and 'slot' or 'lost' end
    end
end
"""

_CHARACTER = _EQUIPMENT + b"""
-- Data only, no calls to the account, profile or download controls.
local raw = ...
local character = assert(json.decode(raw))
newBuild()
local tree = build.spec.tree
if not (tree.classNameMap[character.class] or tree.ascendNameMap[character.class]
        or tree.internalAscendNameMap[character.class]) then
    return json.encode({error='class'})
end
local notices = {}
main.OpenMessagePopup = function(_, title, message)
    if title == 'Unrecognised Gems' then table.insert(notices, message) end
end
local tab = build.importTab
tab.controls.charImportItemsIgnoreWeaponSwap.state = false
for _, jewel in ipairs(character.jewels) do
    if jewel.inventoryId == 'PassiveJewels' and not build.latestTree.jewelSlots[jewel.x + 1] then
        return json.encode({error='jewel'})
    end
end
tab:ImportPassiveTreeAndJewels(character)
-- Some game versions send quest flags in hashes instead of quest_stats.
-- Use PoB's own switches (never add a second copy as a custom modifier).
local config = build.configTab
local rewards, unresolvedRewards = {}, {}
local spirit = {["King In The Mists"]=true, Ignagduk=true, Lythara=true}
local flags = character.questFlags
local exactSpirit = flags["King In The Mists"] or flags.Ignagduk or flags.Lythara
local function rewardKey(text)
    return escapeGGGString(text):lower():gsub("%s+", " "):gsub("^ ", ""):gsub(" $", "")
end
for _, quest in ipairs(data.questRewards) do
    local info = quest.Info
    if quest.useConfig and (flags[info] or (exactSpirit and spirit[info])) then
        local key = "quest" .. quest.Description .. quest.Area .. info
        if quest.Stat then
            config.input[key] = flags[info] == true
        elseif quest.Options and character.questOptions and character.questOptions[info] then
            -- A free skill override describes a choice even when quest_stats
            -- contains only boss counts. Use the complete native option once.
            local chosen = rewardKey(table.concat(character.questOptions[info], " "))
            for _, option in ipairs(quest.Options) do
                if rewardKey(option) == chosen then
                    config.input[key] = option
                    break
                end
            end
        end
        if flags[info] and config.input[key] and config.input[key] ~= "None" then
            rewards[info] = config.input[key]
        end
    end
end
for info in pairs(flags) do
    if not rewards[info] then unresolvedRewards[#unresolvedRewards+1] = info end
end
-- Build.lua reports "Act N", whereas the upstream importer only recognises
-- numeric acts. Do not apply a level 82 Pinnacle encounter to a campaign hero.
local act = tonumber(tostring(build.Act):match("^Act (%d+)$"))
if act and act >= 1 and act <= 6 and character.level < build.acts[build.maxActs].level then
    config.input.resistancePenalty = -10 * (act - 1)
    config.input.enemyIsBoss = "None"
    config.input.enemyLevel = character.level
else
    act = nil
end
if next(flags) or act then
    config:BuildModList()
    config:UpdateControls()
    config.modFlag = true
end
tab:ImportItemsAndSkills(character)
-- The API can include the same skill that PoB just generated from a node
-- or item. Some effects lack PoB's fromTree/fromItem flags. Only reconcile
-- an unambiguous grant with its exact skill ID, never two socketed skills.
local function unique(map, key, value)
    if map[key] == nil then map[key] = value else map[key] = false end
end
local origins = {}
for _, skill in ipairs(character.skills) do
    unique(origins, skill.typeLine, skill.grantSource or false)
end
local list = build.skillsTab.socketGroupList
local main = list[build.mainSocketGroup]
local grants = {}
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
        for j = 2, #group.gemList do
            table.insert(grant.gemList, group.gemList[j])
        end
        build.skillsTab:ProcessSocketGroup(grant)
        if main == group then main = grant end
        table.remove(list, i)
        grants[gem.skillId] = nil
    end
end
if main then build.mainSocketGroup = isValueInArray(list, main) end
wipeGlobalCache()
build.calcsTab:BuildOutput(true)
build:RefreshStatList()
local warnings, imported, groups, unresolved = {}, {}, {}, {}
for key, override in pairs(character.passives.skill_overrides) do
    local node = build.spec.nodes[tonumber(key)]
    if not node or node.dn ~= override.name then unresolved[#unresolved+1] = key end
end
for _, slot in pairs(build.itemsTab.slots) do
    local equip = build.itemsTab.items[slot.selItemId]
    if equip and equip.uniqueID then imported[equip.uniqueID] = slot.slotName end
end
for index, group in ipairs(build.skillsTab.socketGroupList) do
    local gems = {}
    for _, gem in ipairs(group.gemList) do
        gems[#gems+1] = gem.nameSpec
    end
    groups[#groups+1] = {index=index, name=gems[1] or group.label, gems=gems, enabled=group.enabled}
end
local before = snapshot(warnings)
return json.encode({xml=build:SaveDB('Atlas'), snapshot=before, unresolvedRewards=unresolvedRewards, act=act,
                    imported=imported, groups=groups, notices=notices, unresolved=unresolved})
"""

_COMPARE = _EQUIPMENT + b"""
local xml, raw, slot, combat = ...
if not loadOriginal(xml, combat) then return json.encode({error='load'}) end
local originalDPS, inputs
if combat then
    local options = json.decode(combat)
    if options.mode ~= "original" then
        originalDPS = build.calcsTab.mainEnv.player.output.TotalDPS
        scenario = options
        inputs = applyCombat(options)
    end
end
local warnings = {}
local before = snapshot(warnings, true)
before.skillGroups = countedGroups(warnings)
before.combat.originalDPS = originalDPS
local after = json.null
if #raw > 0 then
    local err = equip({{slot=slot, item=raw}})
    if err then return json.encode({error=err}) end
    after = snapshot(warnings)
    if after.requiredLevel > build.characterLevel then
        table.insert(warnings, 'Required level: ' .. after.requiredLevel)
    end
end
return json.encode({before=before, after=after, warnings=warnings, combatInputs=inputs})
"""

_BATCH = _EQUIPMENT + b"""
local xml, other, raw = ...
local job = assert(json.decode(raw))
if job.probes then
    -- Standalone exports, one fresh PoB build per case. effectList contains
    -- the supports PoB actually applied, unlike the unfiltered supportList.
    local results = {}
    for i, source in ipairs(job.probes) do
        if not loadOriginal(source) then
            results[i] = {error='load'}
        else
            local warnings, applied = {}, {}
            local main = build.calcsTab.mainEnv.player.mainSkill
            for _, effect in ipairs(main.effectList or {}) do
                if effect.grantedEffect.support and not effect.superseded then
                    applied[#applied+1] = effect.grantedEffect.id
                end
            end
            local row = snapshot(warnings)
            row.warnings, row.applied = warnings, applied
            results[i] = row
        end
        collectgarbage('step', 500)
    end
    return json.encode({results=results})
end
if job.trade then
    local steps = {}
    if job.trade.order then
        -- Replay the verified purchase order in a disposable copy. The
        -- second item cannot borrow attributes from the third purchase.
        local function replay()
            if not loadOriginal(job.trade.original) then return end
            for i, swap in ipairs(job.trade.order) do
                local calculate = build.calcsTab:GetMiscCalculator()
                local name = weaponSetSlotName(swap.slot, build.itemsTab.activeItemSet.weaponSet)
                steps[swap.slot] = numericStats(calculate({repSlotName=name}))
                if i < #job.trade.order and equip({swap}, nil, true) then return end
            end
        end
        pcall(replay)
    end
    if not loadOriginal(xml) then return json.encode({error='load'}) end
    local trade, warnings = job.trade, {}
    local before, tab = snapshot(warnings, trade.combined, trade.combined), build.itemsTab
    if trade.inspect or trade.slots then before.skillGroups = countedGroups(warnings) end
    if trade.allEquipment then
        for _, name in ipairs(before.sockets) do
            table.insert(trade.slots or trade.inspect, name)
        end
    end
    local gaps = {}
    if trade.automatic then
        local output = build.calcsTab.mainEnv.player.output
        for _, name in ipairs({'FireResist','ColdResist','LightningResist'}) do
            local gap = output['Missing'..name]
            if gap and gap > 0 then gaps[name] = gap end
        end
        -- Use PoB's own caps, including modifiers to maximum resistances.
        local defend = next(gaps) or (before.stats.TotalDPS or 0) <= 0
        trade.objective = (defend and before.stats.TotalEHP) and 'TotalEHP' or 'TotalDPS'
    end
    local calculate = build.calcsTab:GetMiscCalculator()
    -- Let the engine decide whether an unequipped off hand can take a
    -- shield, focus or quiver. Never insert an item into the original set.
    local function offhandBase()
        if not trade.combined or not before.weaponTypes['Weapon 1'] or before.weaponTypes['Weapon 2'] then return end
        local off = weaponSetSlotName('Weapon 2', before.weaponSet)
        local types = before.profile.spell and {'Quiver', 'Focus', 'Shield'} or {'Quiver', 'Shield', 'Focus'}
        for _, name in ipairs(types) do
            for _, base in ipairs(data.itemBaseLists[name] or data.itemBaseLists[name .. ': Armour'] or {}) do
                if not base.base.tags.not_for_sale and ((base.base.req or {}).level or 1) <= before.level
                        and tab:IsItemValidForSlot({base=base.base, type=name}, off) then
                    return {baseName=base.name, base=base.base, type=name}
                end
            end
        end
    end
    local example = offhandBase()
    if example then before.openOffhand = example.type end
    if trade.inspect then
        local slots = setmetatable({}, {__jsontype='object'})
        for _, name in ipairs(trade.inspect) do
            local slot = tab.slots[weaponSetSlotName(name, before.weaponSet)]
            local item = slot and tab.items[slot.selItemId]
            if item then
                local ok, output = pcall(calculate, {repSlotName=slot.slotName})
                slots[name] = {base=item.baseName, rarity=item.rarity, kind=item.base.type, level=item.itemLevel,
                               without=ok and numericStats(output) or nil}
            end
        end
        return json.encode({before=before, slots=slots, warnings=warnings})
    end
    if trade.preview then
        -- Rank templates in isolation. Never add them to the item set, and
        -- leave final eligibility and scores to the full equipment reruns.
        local minima = trade.minima or {}
        local fullDPS = trade.objective == 'FullDPS' or minima.FullDPS ~= nil
        local headers = {str=true, dex=true, int=true, strength=true, dexterity=true, intelligence=true}
        local function estimate(row)
            local slot = weaponSetSlotName(row.slot, before.weaponSet)
            if not tab.slots[slot] then return false end
            local item = new('Item'):Item(row.item or trade.texts[row.text])
            if not item.base or (item.requirements.level or 0) > before.level
                or not tab:IsItemValidForSlot(item, slot)
                or (row.slot == 'Ring 3' and not before.extraRing)
                or (row.slot:match('^Jewel ') and (not tab.slots[slot].nodeId
                    or not build.spec.allocNodes[tab.slots[slot].nodeId] or item.base.subType))
                or (row.slot:match('^Weapon') and (not trade.combined or before.weaponTypes[row.slot])
                    and item.base.type ~= before.weaponTypes[row.slot]) then
                return false
            end
            if trade.strict then
                local unsupported = {}
                checkMods(item, row.slot, unsupported, trade.combined)
                for _, mod in ipairs(unsupported) do
                    -- Match calculator._mod_warnings for clipboard requirements.
                    if not headers[mod.line:lower():match('^(%a+):%s*%d+$')] then return false end
                end
            end
            local output = calculate({repSlotName=slot, repItem=item}, fullDPS)
            local function below(key, floor)
                local have = output[key]
                return type(have) == 'number' and type(floor) == 'number' and have < floor
            end
            -- A second item can make up for a lost attribute. Only the
            -- complete rebuild can disqualify an item in a package search.
            if not trade.combined then
                for _, attr in ipairs({'Str', 'Dex', 'Int'}) do
                    if below(attr, output['Req'..attr]) then return false end
                end
            end
            for key, floor in pairs(minima) do
                if below(key, floor) then return false end
            end
            if trade.profile then
                if trade.describe then
                    return {stats=numericStats(output), gear=equipmentData(item)}
                end
                return numericStats(output)
            end
            local value = output[trade.objective]
            if type(value) == 'number' and math.abs(value) < math.huge then return value end
            return false
        end
        local preview = {}
        for i, row in ipairs(trade.preview) do
            local ok, value = pcall(estimate, row)
            preview[i] = ok and value or false
        end
        return json.encode({before=before, preview=preview})
    end
    -- Load the pinned stat IDs directly. The desktop InitMods fallback can
    -- download/write files and must never run inside the local worker.
    local modData = LoadModule('Data/QueryMods')
    -- On Windows clock() measures wall time since process startup. Reserve
    -- the last ten seconds of the worker for removals and JSON serialization.
    local function expired() return os.clock() >= 50 end
    local labels = {}
    if trade.slots then
        for _, group in ipairs({'Explicit', 'Implicit', 'Corrupted'}) do
            for _, entry in pairs(modData[group]) do
                labels[entry.tradeMod.id] = entry.tradeMod.text
            end
        end
    end
    -- StartQuery defaults to a Diamond jewel when no item is equipped. Give
    -- only the generator a level-appropriate base, never equip a placeholder.
    local function emptyBase(category)
        local stats, defence = before.stats, 'Armour'
        if trade.objective == 'EnergyShield' or (stats.Int or 0) > math.max(stats.Str or 0, stats.Dex or 0) then
            defence = 'Energy Shield'
        elseif (stats.Dex or 0) > (stats.Str or 0) then
            defence = 'Evasion'
        end
        -- Regular armour bases are grouped by defence. Jewellery has no subtype.
        local bases = data.itemBaseLists[category .. ': ' .. defence] or data.itemBaseLists[category]
        for _, base in ipairs(bases or {}) do
            if not base.base.tags.not_for_sale and ((base.base.req or {}).level or 1) <= before.level then
                return base.name
            end
        end
    end
    local function search(row)
        local slot = tab.slots[weaponSetSlotName(row.slot, before.weaponSet)]
        local item = slot and tab.items[slot.selItemId]
        row.empty = not item
        if row.slot == 'Ring 3' and not before.extraRing then return 'locked' end
        local vacant = row.slot == 'Weapon 2' and example
        if not item and (not trade.slots or not slot or (row.slot:match('^Weapon') and not vacant)) then return 'empty' end
        row.category = item and item.base.type or vacant and vacant.type or row.slot:gsub(' %d+$', '')
        row.rarity = item and item.rarity
        if trade.combined and item then row.base, row.level = item.baseName, item.itemLevel end
        -- Attribute requirements must be affordable without the old item,
        -- including when the user requests just one PoB search.
        row.without = item and numericStats(calculate({repSlotName=slot.slotName})) or before.stats
        if expired() then return 'timeout' end
        local generator = new('TradeQueryGenerator')
        function generator:InitMods() self.modData = modData end
        generator:TradeQueryGenerator(tab.tradeQuery)
        generator.tradeTypeIndex = 1 -- PoB instant buyout (securable)
        if not item then
            local base = vacant and vacant.baseName or (row.category == 'Jewel' and 'Ruby') or emptyBase(row.category)
            if not base then return 'unsupported' end
            generator.itemsTab = {build=build, items={[slot.selItemId]=vacant or {baseName=base}}}
        end
        generator.requesterCallback = function(_, result, err)
            if not err then row.query = result end
        end
        local weights = {{stat=trade.objective, weightMult=1}}
        if trade.combined and (before.stats.TotalDPS or 0) > 0 and (before.stats.TotalEHP or 0) > 0 then
            -- A resistance deficit should not turn a sword search into
            -- a search for Strength, or a DPS goal leave boots unsearched.
            local weapon = row.slot:match('^Weapon') and row.category ~= 'Shield' and row.category ~= 'Focus'
            local attack = weapon and .94 or (trade.objective == 'TotalDPS' and .72 or .24)
            if row.slot == 'Belt' or row.slot == 'Boots' or row.category == 'Shield' then attack = .12 end
            weights = {{stat='TotalDPS', weightMult=attack}, {stat='TotalEHP', weightMult=1-attack}}
        end
        generator:StartQuery(slot, {
            statWeights=weights,
            jewelType=row.category == 'Jewel' and 'Base' or nil,
            maxPrice=trade.budget, maxPriceType=trade.currency,
            maxLevel=before.level, includeMirrored=true, includeCorrupted=true,
        })
        generator.itemsTab = tab
        local ctx = generator.calcContext
        if not ctx.co then return 'unsupported' end
        if trade.slots then
            -- GetTime() is a no-op in headless mode, so PoB's coroutine
            -- may never yield. Check the deadline between individual mods.
            ctx.calcFunc = function(override)
                if expired() then error('timeout', 0) end
                return calculate(override, trade.objective == 'FullDPS')
            end
        end
        if not item and ctx.baseStatValue >= data.misc.maxStatIncrease * 1000 then
            -- A blank base can already hit PoB's ratio cap (e.g. first ES
            -- armour). Compare affixes to that blank base in this case.
            ctx.baseOutput = ctx.calcFunc({repSlotName=slot.slotName, repItem=ctx.testItem})
            ctx.baseStatValue = 1000
        end
        -- Reject a failed coroutine rather than returning partial weights.
        while coroutine.status(ctx.co) ~= 'dead' do
            local ok, err = coroutine.resume(ctx.co, generator)
            if not ok then error(err, 0) end
        end
        generator:FinishQuery()
        if not row.query then return 'weights' end
        if not trade.slots then return end
        if not item then row.query.stats[1].value.min = 0 end
        local seen = {}
        for _, filter in ipairs(row.query.stats[1].filters) do
            local label = labels[filter.id]
            if label and not seen[label] and filter.value.weight > 0 then
                row.mods[#row.mods+1], seen[label] = label, true
                if #row.mods == 5 then break end
            end
        end
    end
    if not trade.slots then
        local row = {slot=trade.slot}
        local err = search(row)
        if err then return json.encode({error=err}) end
        return json.encode({query=row.query, category=row.category, without=row.without, before=before})
    end
    local rows = {}
    for _, name in ipairs(trade.slots) do
        local row = {slot=name, mods={}, stepWithout=steps[name]}
        local depth = #main.popups
        local ok, err = pcall(search, row)
        if ok then
            row.error = err
        else
            while #main.popups > depth do main:ClosePopup() end
            row.error, row.query = err == 'timeout' and 'timeout' or 'failed', nil
        end
        rows[#rows+1] = row
    end
    return json.encode({before=before, warnings=warnings, slots=rows, objective=trade.objective, gaps=gaps})
end
-- Restrict one-step search to standard, shared, single-choice nodes.
local function ordinary(node, allowAttribute, ascendancy)
    return node and (node.type == 'Normal' or node.type == 'Notable')
        and node.ascendancyName == ascendancy and (allowAttribute or not node.isAttribute) and not node.isFreeAllocate
        and not node.isGrantedPassive and not node.isMultipleChoice and not node.isMultipleChoiceOption
        and not node.isMultipleChoiceVariant and not node.variantRequirement and not node.unlockConstraint
        and not node.containJewelSocket and not node.conqueredBy and not node.expansionJewel
        and not node.expansionJewelNode and (node.allocMode or 0) == 0
        and #(node.intuitiveLeapLikesAffecting or {}) == 0
end
local function refundable(node, allowAttribute)
    return ordinary(node, allowAttribute) and node.alloc and #node.depends == 1 and node.depends[1] == node
end
local function accessible(node, allowAttribute, ascendancy)
    if not ordinary(node, allowAttribute, ascendancy) or node.alloc or not node.path then return false end
    local path = build.spec:GetEffectiveAllocationPath(node)
    return path and #path == 1 and path[1] == node
end
local function describe(node)
    return {id=node.id, name=node.dn, stats=node.sd, kind=node.type}
end
local function passives(scan)
    local spec = build.spec
    local points, asc, secondary, _, a, b, c = spec:CountAllocNodes()
    local spent = points - a - b - c + math.max(a,b,c)
    local extra = build.calcsTab.mainEnv.player.output.ExtraPoints or 0
    local result = {spent=spent, asc=asc, secondary=secondary, extra=extra,
                    weapon={a,b,c}, paid={}, connected=true}
    for id, node in pairs(spec.allocNodes) do
        if not node.isFreeAllocate and node.type ~= 'ClassStart' and node.type ~= 'AscendClassStart' then
            result.paid[#result.paid+1] = id
            if not node.connectedToStart then result.connected = false end
        end
    end
    table.sort(result.paid)
    if scan then
        result.targets, result.refunds = {}, {}
        for id, node in pairs(spec.nodes) do
            if accessible(node) then result.targets[#result.targets+1] = describe(node) end
            if refundable(node) then result.refunds[#result.refunds+1] = describe(node) end
        end
        local function byId(a,b) return a.id < b.id end
        table.sort(result.targets, byId)
        table.sort(result.refunds, byId)
        -- Build the neighbourhood once. Only PoB can tell us which regular
        -- nodes are available in this particular export, including jewels.
        if type(scan) == 'number' and scan > 1 then
            local frontier, seen = {}, {}
            result.neighbours = {}
            for _, item in ipairs(result.targets) do
                frontier[#frontier+1] = spec.nodes[item.id]
                seen[item.id] = true
            end
            for distance=2,scan do
                local nextNodes = {}
                for _, node in ipairs(frontier) do
                    local children = {}
                    for _, linked in ipairs(node.linked) do
                        if ordinary(linked) and not linked.alloc then
                            children[#children+1] = describe(linked)
                            if not seen[linked.id] then
                                nextNodes[#nextNodes+1] = linked
                                seen[linked.id] = true
                            end
                        end
                    end
                    result.neighbours[tostring(node.id)] = children
                end
                frontier = nextNodes
            end
        end
    end
    return result
end
local function changeTree(move)
    local spec = build.spec
    spec.allocMode = 0
    if move.refund then
        local node = spec.nodes[move.refund]
        if not refundable(node) then return false end
        spec:DeallocNode(node)
    end
    for _, id in ipairs(move.path or {move.target}) do
        local node = spec.nodes[id]
        if not accessible(node) then return false end
        spec:AllocNode(node)
        if not (node.alloc and node.connectedToStart) then return false end
    end
    return true
end
local function evaluate(source, ids, move, layout)
    -- Reload for each proposal, including its original equipment and config.
    -- A failed swap must not change the baseline of any later proposal.
    if not loadOriginal(source) then return {error='load'} end
    if move and not changeTree(move) then return {error='passive'} end
    if #ids > 0 or move then
        local swaps = {}
        for _, i in ipairs(ids) do swaps[#swaps+1] = job.items[i] end
        local err = equip(swaps, layout, job.shopping)
        if err then return {error=err} end
    end
    local warnings = {}
    local result = snapshot(warnings, job.shopping, job.shopping)
    result.passives = passives(job.scan)
    result.warnings = warnings
    if job.export then result.xml = build:SaveDB('Atlas') end
    return result
end
if job.routes then
    local function step(move, asc)
        local spec, id = build.spec, move.id
        local branch
        if asc then
            local choice = spec.tree.ascendNameMap[asc]
            if not choice or choice.class ~= spec.curClass or not choice.ascendClass.startNodeId then return false end
            if spec.curAscendClassId == 0 then spec:SelectAscendClass(choice.ascendClassId) end
            if spec.curAscendClassName ~= asc or move.op ~= 'add' then return false end
            branch = spec.nodes[choice.ascendClass.startNodeId].ascendancyName
        end
        local node = spec.nodes[id]
        if not ordinary(node, not asc, branch) or node.aliasPassiveSocket then return false end
        spec.allocMode = 0
        if move.op == 'refund' then
            if not refundable(node, true) then return false end
            spec:DeallocNode(node)
            return not node.alloc
        end
        if node.isAttribute then
            if not move.attr or not spec:IsUnlockedAttributeForNodeId(id, move.attr) then return false end
            spec.attributeIndex = spec:GetAttributeIndexForNodeId(id, move.attr)
        elseif move.attr then
            return false
        end
        if move.op == 'attribute' then
            if not node.isAttribute or not node.alloc or node.dn == move.attr then return false end
            spec:SwitchAttributeNode(id, spec.attributeIndex)
            spec:BuildAllDependsAndPaths()
        elseif move.op == 'add' and accessible(node, not asc, branch) then
            spec:AllocNode(node)
        else
            return false
        end
        return node.alloc and node.connectedToStart and (not node.isAttribute or node.dn == move.attr)
    end
    local function capture()
        local warnings = {}
        local result = snapshot(warnings)
        result.warnings, result.passives = warnings, passives(false)
        local choices = setmetatable({}, {__jsontype='object'})
        for id, node in pairs(build.spec.allocNodes) do
            if node.isAttribute then choices[tostring(id)] = node.dn end
        end
        result.passives.choices = choices
        return result
    end
    if not loadOriginal(xml) then return json.encode({error='load'}) end
    local base, rows = capture(), {}
    for i, route in ipairs(job.routes) do
        -- Reuse the immutable input, never a previous candidate's modified build.
        if i > 1 and not loadOriginal(xml) then return json.encode({error='load'}) end
        local row = {}
        for j, move in ipairs(route) do
            if not step(move, job.ascendancies and job.ascendancies[i]) then
                row[j] = {error='passive'}
                break
            end
            equip({}) -- Recheck equipment, invalidate caches and recalculate at every step.
            row[j] = capture()
        end
        rows[i] = row
        collectgarbage('step', 500)
    end
    return json.encode({base=base, results=rows})
end
local results = {}
if job.texts then
    for _, row in ipairs(job.items) do row.item = job.texts[row.text] end
end
for i, ids in ipairs(job.combinations) do
    local move = job.moves and job.moves[i]
    local layout = job.layouts and job.layouts[i]
    local row = {evaluate(xml, ids, move, layout)}
    if #other > 0 then row[2] = evaluate(other, ids, move, layout) end
    results[#results+1] = row
    collectgarbage('step', 500)
end
return json.encode({results=results})
"""


def _worker_stream(stream, mode):
    """Keep the request and response binary, even in a windowed executable."""
    if stream is not None:
        return stream.buffer
    # A GUI bootloader may skip Python's standard streams. subprocess.run
    # still supplies the child with two inheritable Windows pipe handles.
    import msvcrt
    get_handle = ctypes.windll.kernel32.GetStdHandle
    get_handle.restype = ctypes.c_void_p
    handle = get_handle(-10 if mode == "rb" else -11)
    if not handle or handle == ctypes.c_void_p(-1).value:
        raise OSError("Missing PoB2 worker pipe")
    flags = os.O_BINARY | (os.O_RDONLY if mode == "rb" else os.O_WRONLY)
    return os.fdopen(msvcrt.open_osfhandle(handle, flags), mode)


def _series(lua, state):
    """Run at most three related batches in one private, disposable PoB VM.

    Only the boot code is shared. Each batch creates its own local variables
    and loadOriginal always rebuilds from the accepted XML, clearing caches.
    """
    incoming = _worker_stream(sys.stdin, "rb")
    outgoing = _worker_stream(sys.stdout, "wb")
    lua.lua_settop.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lua.lua_settop.restype = None
    for index in range(3):
        size = int.from_bytes(incoming.read(4), "little")
        if not size:
            break
        if size > 8 * 1024 * 1024:
            raise ValueError("Invalid batch size")
        payload = incoming.read(size)
        args = payload.split(b"\0")
        if len(payload) != size or len(args) != 3:
            raise ValueError("Invalid batch")
        script = _BATCH if not index else _BATCH.removeprefix(_BOOT)
        if lua.luaL_loadstring(state, script):
            raise RuntimeError("Invalid PoB batch script")
        for arg in args:
            lua.lua_pushlstring(state, arg, len(arg))
        if lua.lua_pcall(state, len(args), 1, 0):
            raise RuntimeError(lua.lua_tolstring(state, -1, None))
        result = lua.lua_tolstring(state, -1, None)
        lua.lua_settop(state, 0)
        outgoing.write(b"\nPOB_RESULT:" + result + b"\n")
        outgoing.flush()


def _run(level: int) -> str | None:
    if Path.cwd() != _POB / "src" or not -4 <= level <= 100:
        raise ValueError("Invalid PoB2 worker context")
    if hashlib.sha256(_DLL.read_bytes()).hexdigest() != _SHA256:
        raise RuntimeError("Unexpected PoB2 lua51.dll")
    with os.add_dll_directory(str(_DLL.parent)):
        lua = ctypes.CDLL(str(_DLL))
        # PyInstaller redirects the Windows DLL search path away from the
        # worker's cwd. Load by absolute Unicode path and register with Lua.
        utf8 = ctypes.CDLL(str(_DLL.with_name("lua-utf8.dll")))
        ptr = ctypes.c_void_p
        integer = ctypes.c_int
        lua.luaL_newstate.argtypes = []
        lua.luaL_newstate.restype = ptr
        lua.luaL_openlibs.argtypes = [ptr]
        lua.luaL_openlibs.restype = None
        lua.lua_pushcclosure.argtypes = [ptr, ptr, integer]
        lua.lua_pushcclosure.restype = None
        lua.lua_setfield.argtypes = [ptr, integer, ctypes.c_char_p]
        lua.lua_setfield.restype = None
        lua.luaL_loadstring.argtypes = [ptr, ctypes.c_char_p]
        lua.lua_pushinteger.argtypes = [ptr, ctypes.c_ssize_t]
        lua.lua_pushinteger.restype = None
        lua.lua_pushlstring.argtypes = [ptr, ctypes.c_char_p, ctypes.c_size_t]
        lua.lua_pushlstring.restype = None
        lua.lua_pcall.argtypes = [ptr, integer, integer, integer]
        lua.lua_tolstring.argtypes = [ptr, integer, ptr]
        lua.lua_tolstring.restype = ctypes.c_char_p
        lua.lua_close.argtypes = [ptr]
        lua.lua_close.restype = None
        state = lua.luaL_newstate()
        if not state:
            raise MemoryError("Cannot initialize Lua")
        try:
            lua.luaL_openlibs(state)
            lua.lua_pushcclosure(state, utf8.luaopen_utf8, 0)
            lua.lua_setfield(state, -10002, b"open_utf8")  # LUA_GLOBALSINDEX in 5.1
            if level == -4:
                return _series(lua, state)
            script = {-3: _CHARACTER, -2: _BATCH, -1: _COMPARE}.get(level, _BASELINES)
            status = lua.luaL_loadstring(state, script)
            if not status:
                if level < 0:
                    args = _worker_stream(sys.stdin, "rb").read().split(b"\0")
                    if len(args) not in {-3: (1,), -2: (3,), -1: (3, 4)}[level]:
                        raise ValueError("Invalid worker request")
                    for arg in args:
                        lua.lua_pushlstring(state, arg, len(arg))
                else:
                    lua.lua_pushinteger(state, level)
                status = lua.lua_pcall(state, len(args) if level < 0 else 1, 1, 0)
            result = (lua.lua_tolstring(state, -1, None) or b"").decode("utf-8", "replace")
            if status:
                raise RuntimeError(result)
            return result
        finally:
            lua.lua_close(state)


def baseline(level: int) -> dict[str, dict[str, int | float]]:
    """Calculate stats at level 1–100 with a fresh build inside a child process."""
    if type(level) is not int or not 1 <= level <= 100:
        raise ValueError("level must be an integer from 1 to 100")
    return {name: rows[0] for name, rows in _calculate(level).items()}


def baselines() -> dict[str, list[dict[str, int | float]]]:
    """Run PoB once and return stats for levels 1 through 100 in ascending order."""
    return _calculate(0)


def _cancellable_worker(command, payload, options, cancel):
    """Interrupt only this job's private PoB process, including a blocked pipe write."""
    import threading

    if cancel.is_set():
        raise InterruptedError
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, **options) as child:
        finished = threading.Event()

        def watch():
            while not finished.wait(0.1):
                if cancel.is_set():
                    child.kill()
                    return

        watcher = threading.Thread(target=watch, daemon=True)
        try:
            watcher.start()
            # A single input write is important on Windows. The watcher stops
            # the process without resending the payload after short timeouts.
            stdout, stderr = child.communicate(payload, timeout=60)
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate()
            raise
        except BaseException:
            child.kill()
            raise
        finally:
            finished.set()
            if watcher.ident is not None:
                watcher.join()
        if cancel.is_set():
            raise InterruptedError
        return subprocess.CompletedProcess(command, child.returncode, stdout, stderr)


def _command(level):
    if os.name != "nt" or not _DLL.is_file():
        raise RuntimeError("The pinned Windows PoB2 runtime is required")
    args = ["--pob-worker"] if getattr(sys, "frozen", False) else ["-I", str(Path(__file__).resolve())]
    command = [sys.executable, *args, str(level)]
    options = dict(
        cwd=_POB / "src",
        creationflags=subprocess.CREATE_NO_WINDOW,
        env={k: v for k, v in os.environ.items() if k not in {"CI", "REGENERATE_MOD_CACHE"}},
    )
    return command, options


@contextmanager
def upgrade_session():
    """Use one engine startup for slot inspection, shortlisting and full trials."""
    command, options = _command(-4)
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, **options) as child:
        expiry = threading.Timer(90, child.kill)
        expiry.daemon = True
        expiry.start()

        def batch(payload):
            child.stdin.write(len(payload).to_bytes(4, "little") + payload)
            child.stdin.flush()
            for line in child.stdout:
                if line.startswith(b"POB_RESULT:"):
                    return json.loads(line.removeprefix(b"POB_RESULT:"))
            raise RuntimeError("Missing PoB batch response")

        try:
            yield batch
            child.stdin.close()
            if child.wait() != 0:
                raise RuntimeError("PoB не завершил проверку комплектов. Проверь экспорт и локальный движок.")
        finally:
            expiry.cancel()
            if child.poll() is None:
                child.kill()


def _calculate(level: int, payload: bytes = b"", *, cancel=None) -> dict:
    command, options = _command(level)
    if cancel is None:
        process = subprocess.run(command, input=payload, capture_output=True, timeout=60, **options)
    else:
        process = _cancellable_worker(command, payload, options, cancel)
    if process.returncode:
        raise RuntimeError(f"PoB2 exited with {process.returncode}: {process.stdout} {process.stderr}")
    for line in process.stdout.splitlines():
        if line.startswith(b"POB_RESULT:"):
            return json.loads(line.removeprefix(b"POB_RESULT:"))
    raise RuntimeError(f"No PoB2 output: {process.stdout} {process.stderr}")


def worker_main(level: int) -> int:
    """Dispatch before starting the desktop UI or its local server."""
    try:
        result = _run(level)
        if result is None:
            return 0
        output = _worker_stream(sys.stdout, "wb")
        output.write(b"\nPOB_RESULT:" + result.encode("utf-8") + b"\n")
        output.flush()
    except Exception:
        if not getattr(sys, "frozen", False):
            raise
        # Let the parent report a failed calculation without a GUI crash dialog.
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(worker_main(int(sys.argv[1])))
