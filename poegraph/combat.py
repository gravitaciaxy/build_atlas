"""Model an explicit combat scenario in a disposable copy of the active PoB set."""
import json
from xml.etree import ElementTree as ET


def mana_shortfall(stats):
    """Estimated mana per second still needed while using the selected skill."""
    # PoB CalcOffence already includes ManaOnHitRate in ManaLeechGainRate.
    # The latter can be absent on skills using the average damage display.
    gains = stats.get("ManaLeechGainRate", stats.get("ManaOnHitRate", 0))
    return max(0, stats.get("ManaCostPerSecond", 0) - stats.get("ManaRegen", 0) - gains)


def encode(options):
    """Only numeric counts and known switches cross the worker boundary."""
    if isinstance(options, dict):
        if options in ({"mode": "original"}, {"mode": "auto"}):
            return json.dumps(options).encode()
        counts = {"rage", "frenzy", "power", "endurance"}
        checks = {"moving", "momentum"}
        if (options.keys() == counts | checks | {"mode"} and options["mode"] == "manual"
                and all(type(options[k]) is int and 0 <= options[k] <= 999 for k in counts)
                and all(type(options[k]) is bool for k in checks)):
            return json.dumps(options).encode()
    raise ValueError("Проверь условия боя и количество зарядов.")


def configured_xml(xml, options, inputs):
    """Keep inactive sets and unrelated conditions, including custom modifiers."""
    from .calculator import _active

    if options["mode"] == "original":
        return xml.decode("utf-8")
    root = ET.fromstring(xml)
    # PoB uses the materialised Input values. Atlas also recomputes them after
    # changing gear or passives. SaveDB strips this local hint on final export.
    root.set("atlasCombat", options["mode"])
    section = root.find("Config")
    if section is None:
        section = ET.SubElement(root, "Config", activeConfigSet="1")
        ET.SubElement(section, "ConfigSet", id="1")
    current = _active(section, "ConfigSet")
    for node in list(current):
        if node.tag in ("Input", "Placeholder") and node.get("name") in inputs:
            current.remove(node)
    for name, value in sorted(inputs.items()):
        if value is True:
            ET.SubElement(current, "Input", name=name, boolean="true")
        elif value:
            ET.SubElement(current, "Input", name=name, number=str(value))
    return ET.tostring(root, encoding="unicode")


COMBAT = br"""
local chargeNames = {frenzy="Frenzy", power="Power", endurance="Endurance"}
-- PoB can leave valid charge-generation lines unparsed. Match the complete
-- event from the pinned item data rather than infer a charge from any suffix.
local chargeEvents = {
    ['on hit']=true, ['on critical hit']=true, ['on kill']=true, ['when you block']=true,
    ['when you consume a corpse']=true, ['when you take a critical hit']=true,
    ['on killing a frozen enemy']=true, ['on hit while bleeding']=true,
    ['when you stun']=true, ['when you stun an enemy']=true, ['when you stun with melee damage']=true,
    ['when hit while channelling']=true, ['when you heavy stun a rare or unique enemy']=true,
    ['when you consume an elemental infusion']=true, ['when your shades die']=true,
    ['on killing an enemy affected by fewer than 5 poisons']=true,
    ['on killing an enemy affected by at least 5 poisons']=true,
}
local function applies(support, skill)
    return not support.superseded and support.isSupporting
        and support.isSupporting[skill.activeEffect.srcInstance]
end
local function combatState(env)
    local player = env.player
    local db, out, main = player.modDB, player.output, player.mainSkill
    local sources = {rage={}, frenzy={}, power={}, endurance={}}
    local state = {
        rage=out.Rage or 0, rageMax=out.MaximumRage or 0, sources=sources,
        moving=db:Flag(nil, "Condition:Moving") or false,
        momentum=db:Flag(nil, "Condition:Moved2m") or false,
        cyclone=main.activeEffect.grantedEffect.id == "CyclonePlayer" and not main.disableReason,
        hasMomentum=false, squireMark=false,
    }
    for key, name in pairs(chargeNames) do
        state[key] = out[name.."Charges"] or 0
        state[key.."Max"] = out[name.."ChargesMax"] or 0
    end
    local function add(key, label)
        if not isValueInArray(sources[key], label) then table.insert(sources[key], label) end
    end
    -- Generation and consumption are different skill types. A support must
    -- actually apply to an enabled skill in PoB, not just exist in the XML.
    local function generator(effect, label)
        local description = effect.description or ""
        for key, name in pairs(chargeNames) do
            if description:find(name.." Charge", 1, true) then add(key, label) end
        end
    end
    local canMelee, canAttack, onHit, losesRage = false, false, false, false
    for _, skill in ipairs(player.activeSkillList) do
        local effect = skill.activeEffect.grantedEffect
        -- The list is composed from all weapon sets, including swap-only skills.
        local group = skill.socketGroup
        local active = not group or (group.enabled ~= false and group['set'..env.weaponSet] ~= false)
        local squire = false
        for _, support in ipairs(skill.supportList or {}) do
            if support.grantedEffect.id == "SquireCompanionSupport" and applies(support,skill) then squire = true end
        end
        if active and squire and effect.id == "SnipersMarkPlayer" then state.squireMark = true end
        if active and not squire and not skill.disableReason and not skill.skillTypes[SkillType.UsedByProxy] then
            local types = skill.skillTypes
            local attack = types[SkillType.Attack] and types[SkillType.Hit]
            canAttack = canAttack or attack
            canMelee = canMelee or (attack and types[SkillType.Melee])
            if effect.skillTypes and effect.skillTypes[SkillType.GeneratesCharges] then
                generator(effect, effect.name)
            end
            for _, support in ipairs(skill.supportList or {}) do
                if applies(support,skill) then
                    local ge = support.grantedEffect
                    if ge.id == "SupportMomentumPlayer" and skill == main then state.hasMomentum = true end
                    if isValueInArray(ge.addSkillTypes or {}, SkillType.GeneratesCharges) then
                        generator(ge, effect.name.." + "..ge.name)
                    end
                    if attack and types[SkillType.Melee] and (ge.id or ""):match("^SupportRagePlayer") then
                        add("rage", effect.name.." + "..ge.name)
                        onHit = true
                    end
                end
            end
        end
    end
    -- CanGainRage alone also matches costs, kill triggers and warcries.
    -- Only model sustained hits for a repeatable source with a matching attack.
    local rageNodes = {}
    local axe, sword = db.conditions.UsingAxe, db.conditions.UsingSword
    local function modifier(line, label, passive)
        line = line:lower()
        if line:find("lose all rage on reaching maximum rage", 1, true) then losesRage = true end
        local event = line:match("^gain [1-9]%d* rage on (.+)$") or line:match("^grants [1-9]%d* rage on (.+)$")
        if state.rageMax > 0 and canAttack and event and (
                (canMelee and (event == "melee hit" or event == "melee weapon hit" or axe and event == "melee axe hit"))
                or event == "attack hit" or event == "hit" or (axe and event == "hit with axes")
                or ((axe or sword) and event == "hit with axes or swords")
                or event:match("^hit with attacks, no more than once every [%d%.]+ seconds$")) then
            if passive then
                rageNodes[label] = (rageNodes[label] or 0) + 1
            else
                add("rage", label)
            end
            onHit = true
        end
        local gain = line:gsub("^[1-9]%d*%% chance to ", "")
        local key, trigger = gain:match("^gain an? (%a+) charge (.+)$")
        if chargeNames[key] and chargeEvents[trigger] then add(key, label) end
    end
    for _, node in pairs(env.allocNodes) do
        for _, line in ipairs(node.sd or {}) do modifier(line, node.dn, true) end
    end
    for label, count in pairs(rageNodes) do
        add("rage", count == 1 and label or label.." x"..count)
    end
    for slot, item in pairs(player.itemList) do
        for _, group in pairs({item.buffModLines, item.enchantModLines, item.runeModLines,
                              item.implicitModLines, item.explicitModLines}) do
            for _, line in ipairs(group) do
                if not line.disabled and item:GetModLineVariantCount(line) > 0 then
                    modifier(line.line, baseWeaponSlotName(slot))
                end
            end
        end
    end
    -- Resonance redirects each type. Conduit grants the charges to allies.
    if env.allocNodes[25520] then
        sources.power, sources.frenzy, sources.endurance = sources.frenzy, sources.endurance, sources.power
    end
    if env.allocNodes[33979] then sources.power, sources.frenzy, sources.endurance = {}, {}, {} end
    for _, list in pairs(sources) do table.sort(list) end
    return state, onHit and not losesRage
end

local scenario
local function applyCombat(options)
    local state, onHit = combatState(build.calcsTab.mainEnv)
    local automatic = options.mode == "auto"
    local moving = automatic and state.cyclone or options.moving or false
    local rage = automatic and (onHit and state.rageMax or 0) or options.rage
    local inputs = {
        multiplierRage=math.min(rage, state.rageMax),
        conditionMoving=moving,
        momentumDamage=state.hasMomentum and (automatic and state.cyclone or options.momentum or false),
        channellingCycloneCheck=state.cyclone,
    }
    if moving then inputs.conditionStationary = false end
    for key, name in pairs(chargeNames) do
        local count = automatic and (#state.sources[key] > 0 and 1 or 0) or options[key]
        count = math.min(count, state[key.."Max"])
        inputs["use"..name.."Charges"] = count > 0
        inputs["override"..name.."Charges"] = count
    end
    local config, changed = build.configTab, false
    for name, value in pairs(inputs) do
        if not value or value == 0 then value = nil end
        if config.input[name] ~= value or config.placeholder[name] ~= nil then
            config.input[name], config.placeholder[name] = value, nil
            changed = true
        end
    end
    if changed then
        config:BuildModList()
        wipeGlobalCache()
        build.calcsTab:BuildOutput(true)
        build:RefreshStatList()
    end
    return inputs
end
"""
