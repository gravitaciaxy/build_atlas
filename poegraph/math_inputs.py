"""Fixed raw operands for the independent arithmetic in mathcheck.py.

Loaded by both the isolated (-I) Windows worker and the packaged application.
Do not pass player input as source code, or recompute Lua's answers here.
"""

MATH_INPUTS = b"""
-- MAIN caches one calculation per group, including skills other than the
-- selected one. Never read FullDPS (or the final SkillDPS list) as an input.
local function groupInputs(env)
    local groups = {}
    local calcs = build.calcsTab.calcs
    local function parts(out)
        if not out then return nil end
        local row = {}
        for _, name in ipairs({'TotalDPS', 'BleedDPS', 'CorruptingBloodDPS', 'IgniteDPS',
            'BurningGroundDPS', 'PoisonDPS', 'CausticGroundDPS', 'ImpaleDPS', 'DecayDPS',
            'TotalDot', 'CullMultiplier'}) do
            row[name] = out[name] or 0
        end
        return row
    end
    for _, skill in ipairs(env.player.activeSkillList) do
        local group = skill.socketGroup
        if group and group.includeInFullDPS then
            local count, enabled = calcs.getActiveSkillCount(skill)
            if enabled then
                local uuid = cacheSkillUUID(skill, env)
                local cached = GlobalCache.cachedData.MAIN[uuid]
                local pass = skill == env.player.mainSkill and env or cached and cached.Env
                if not pass or pass.weaponSet ~= group.usingSkillSet or
                   cacheSkillUUID(pass.player.mainSkill, pass) ~= uuid then return nil end
                local active = pass.player.mainSkill
                if active.triggeredBy or active.skillData.triggered or calcs.hasTriggerConfig(active) then
                    return nil
                end
                if active.minion and not pass.minion then return nil end
                table.insert(groups, {
                    count=count, player=parts(pass.player.output),
                    minion=pass.minion and parts(pass.minion.output),
                    once=active.activeEffect.grantedEffect.name == 'Absolution' and
                         pass.modDB:Flag(false, 'Condition:AbsolutionSkillDamageCountedOnce'),
                    stack=active.activeEffect.statSet.skillFlags.DotCanStack,
                })
            end
        end
    end
    return {groups=groups, cap=data.misc.DotDpsCap}
end

local function mathInputs(env)
    local actor, db = env.player, env.player.modDB
    local enemy, out = actor.enemy.modDB, actor.output
    local misc = data.misc
    local function mods(store, cfg, ...)
        return {base=store:Sum('BASE', cfg, ...), inc=store:Sum('INC', cfg, ...),
                more=store:More(cfg, ...)}
    end
    local m = {attributes={}, reserved={}, regen={}, resists={}, armour={}, hitLimit={},
               full=groupInputs(env), references={FullDotDPS=out.FullDotDPS}}
    for _, key in ipairs({'Str', 'Dex', 'Int'}) do
        m.attributes[key] = mods(db, nil, key)
    end
    m.requirements = {
        sources={}, ignore=db:Flag(nil,'IgnoreAttributeRequirements'),
        highest=db:Flag(nil,'GemAttributeRequirementsSatisfiedByHighestAttribute'),
        strength=db:Flag(nil,'StrengthSatisfiesMeleeWeaponsAndSkills'),
        Item=mods(db,nil,'GlobalAttributeRequirements','GlobalItemAttributeRequirements'),
        Weapon=mods(db,nil,'GlobalAttributeRequirements','GlobalItemAttributeRequirements','GlobalWeaponAttributeRequirements'),
        Gem=mods(db,nil,'GlobalAttributeRequirements','GlobalGemAttributeRequirements'),
    }
    for _, req in ipairs(env.requirementsTable or {}) do
        local kind, melee = req.source
        if kind == 'Item' and req.sourceItem.base.weapon then
            kind = 'Weapon'
            local info = env.data.weaponTypeInfo[req.sourceItem.base.type]
            melee = info and info.melee
        elseif kind == 'Gem' then
            local gem = req.sourceGem and req.sourceGem.gemData
            melee = gem and gem.tags.melee
        end
        table.insert(m.requirements.sources, {kind=kind, melee=melee, Str=req.Str, Dex=req.Dex, Int=req.Int})
    end
    for _, key in ipairs({'Life', 'Mana', 'Spirit'}) do
        m.reserved[key] = {flat=actor['reserved_'..key..'Base'] or 0,
                           percent=actor['reserved_'..key..'Percent'] or 0}
    end
    for _, key in ipairs({'Life', 'Mana'}) do
        local name = key..'Regen'
        m.regen[key] = {
            disabled=db:Flag(nil, 'No'..name) or db:Flag(nil, 'CannotGain'..key),
            flat=db:Sum('BASE', nil, name), percent=db:Sum('BASE', nil, name..'Percent'),
            inc=db:Sum('INC', nil, name, key..'RecoveryRate'), more=db:More(nil, name, key..'RecoveryRate'),
            redirected=(key == 'Mana' and db:Flag(nil, name..'ToLifeRegen'))
                or db:Flag(nil, name..'ToEnergyShieldRegen') or db:Flag(nil, name..'ToRageRegen')
                or db:Flag(nil, name..'ToWardRegen'),
        }
    end
    m.block = {
        mods=mods(db, nil, 'BlockChance'), shield=out.ShieldBlockChance,
        replace=db:Override(nil, 'ReplaceShieldBlock'), cap=misc.BlockChanceCap,
        baseMax=db:Sum('BASE', nil, 'BaseBlockChanceMax'), extraMax=db:Sum('BASE', nil, 'BlockChanceMax'),
        override=db:Override(nil, 'BlockChanceMax'), toResist=db:Flag(nil, 'MaxBlockChanceModsApplyMaxResist'),
        maximum=db:Flag(nil, 'MaxBlockIfNotBlockedRecently'),
        disabled=db:Flag(nil, 'CannotBlockAttacks') or enemy:Flag(nil, 'CannotBeBlocked'),
        linked=db:Flag(nil, 'BlockAttackChanceIsEqualToParent') or db:Flag(nil, 'BlockAttackChanceIsEqualToPartyMember')
            or db:Flag(nil, 'MaximumBlockAttackChanceIsEqualToParent')
            or db:Flag(nil, 'MaximumBlockAttackChanceIsEqualToPartyMember'),
    }
    m.resistFloor, m.resistCap = misc.ResistFloor, misc.MaxResistCap
    for _, elem in ipairs({'Lightning', 'Cold', 'Fire', 'Chaos'}) do
        local key, elemental = elem..'Resist', elem ~= 'Chaos'
        m.resists[key] = {
            mods=mods(db, nil, key, elemental and 'ElementalResist'), override=db:Override(nil, key),
            max=db:Sum('BASE', nil, key..'Max', elemental and 'ElementalResistMax'),
            maxOverride=db:Override(nil, key..'Max'),
        }
    end
    local slots = {'Helmet', 'Gloves', 'Boots', 'Body Armour', 'Weapon 2', 'Weapon 3'}
    local resources = {'Armour','Evasion','EnergyShield','Life','Mana','Ward'}
    for _, src in ipairs(resources) do
        for _, dst in ipairs(resources) do
            if src ~= dst and (db:Sum('BASE', nil, src..'GainAs'..dst) ~= 0 or
                db:Sum('BASE', nil, src..'ConvertTo'..dst) ~= 0) then m.conversions = true end
        end
    end
    if not m.conversions then
        for _, key in ipairs({'Armour','Evasion','EnergyShield'}) do
            local keys = key == 'EnergyShield' and {key,'Defences'} or {key,'ArmourAndEvasion','Defences'}
            local row = {global=mods(db, nil, unpack(keys)), override=db:Override(nil, unpack(keys)),
                         total=db:Sum('BASE', nil, key..'Total'), slots={}}
            if key == 'EnergyShield' then row.disabled = db:Flag(nil, 'CannotHaveES') end
            for _, slot in ipairs(slots) do
                local item = actor.itemList[slot]
                if item and item.armourData then
                    local base = item:GetArmourDataValue(key, actor.level)
                    if base ~= 0 then
                        local cfg = {slotName=slot}
                        table.insert(row.slots, {base=base, inc=db:Sum('INC', cfg, unpack(keys)),
                                                more=db:More(cfg, unpack(keys))})
                    end
                end
            end
            m.armour[key] = row
        end
    end
    m.evade = {
        disabled=db:Flag(nil,'CannotEvade') or enemy:Flag(nil,'CannotBeEvaded'),
        always=db:Flag(nil,'AlwaysEvade'), unlucky=db:Flag(nil,'UnluckyEvade'),
        enemy=mods(enemy, nil, 'Accuracy'), chance=mods(enemy, nil, 'HitChance'),
        melee=mods(db, nil, 'MeleeEvasion'), meleeChance=mods(db, nil, 'EvadeChance','MeleeEvadeChance'),
        base=db:Sum('BASE', nil, 'EvadeChance'), cap=db:Max(nil,'EvadeChanceMax') or misc.EvadeChanceCap,
        distance=db:Sum('BASE', nil, 'Multiplier:enemyDistance'),
        penalty=db:Flag(nil,'EnemyAccuracyDistancePenalty'), split=out.splitEvade,
    }
    if not m.conversions then
        m.deflect = {
            rating=mods(db,nil,'DeflectionRating'), evasion=db:Sum('BASE',nil,'EvasionGainAsDeflection'),
            armour=db:Sum('BASE',nil,'ArmourGainAsDeflection'), lucky=db:Flag(nil,'DeflectIsLucky'),
            cap=misc.DeflectionChanceCap, base=misc.DeflectEffect, bonus=db:Sum('BASE',nil,'DeflectEffect'),
        }
        m.references.DeflectionRating = out.DeflectionRating
        m.references.DeflectChance = out.DeflectChance
        m.references.DeflectEffect = out.DeflectEffect
    end
    m.ehp = {
        category=env.configInput.enemyDamageType or 'Average', worst=env.configInput.EHPUnluckyWorstOf or 1,
        hits=out.NumberOfMitigatedDamagingHits, incoming=out.totalEnemyDamageIn,
        attack=out.EffectiveAttackDodgeChance, spell=out.EffectiveSpellDodgeChance,
        projectiles=out.specificTypeAvoidance and 0 or out.AvoidProjectilesChance,
        avoid=out.AvoidAllDamageFromHitsChance, Melee=out.MeleeEvadeChance, Spell=out.SpellEvadeChance,
        Projectile=out.ProjectileEvadeChance, SpellProjectile=out.SpellProjectileEvadeChance,
    }
    local function actionInc(key)
        if db:Flag(nil, 'UnaffectedBySlows') then return db:SumPositiveValues('INC', nil, key) end
        return db:Sum('INC', nil, key)
    end
    m.movement = {
        mods=mods(db, nil, 'MovementSpeed'), override=db:Override(nil, 'MovementSpeed'),
        linked=db:Flag(nil,'MovementSpeedEqualHighestLinkedPlayers'), minimum=db:Flag(nil,'MovementSpeedCannotBeBelowBase'),
        action=actionInc('ActionSpeed'), chains=actionInc('TemporalChainsActionSpeed'),
        minAction=db:Max(nil,'MinimumActionSpeed') or 0, maxReduction=db:Max(nil,'MaximumActionSpeedReduction'),
        chainsCap=misc.TemporalChainsEffectCap,
    }
    -- Inverse hit calculation only for single-type hits. Split hits use a
    -- separate iterative pool simulation in CalcDefence.
    local damages = {'Physical','Lightning','Cold','Fire','Chaos'}
    if m.ehp.category ~= 'DamageOverTime' then
        local e = m.ehp
        local enemyCfg = {keywordFlags=NOT64(KeywordFlag.MatchAll)}
        local category = e.category
        local block = (category == 'Melee' or category == 'Untyped') and 'BlockChance' or category..'BlockChance'
        local sim = {
            life=out.LifeRecoverable, shield=out.EnergyShieldRecoveryCap, mana=out.ManaUnreserved,
            ward=db:Sum('BASE',nil,'WardBypass') == 0 and out.Ward or 0,
            doubleChaos=not db:Flag(nil,'ChaosNotDoubleESDamage'), sharedMana=out.sharedMindOverMatter,
            block=out['Effective'..block], blockEffect=out.BlockEffect,
            suppress=out.EffectiveSpellSuppressionChance, suppressEffect=out.SpellSuppressionEffect,
            deflect=out.DeflectChance, deflectEffect=out.DeflectEffect,
            maxIterations=misc.ehpCalcMaxIterationsToCalc, speed=misc.ehpCalcSpeedUp,
            maxDamage=misc.ehpCalcMaxDamage, recoup=out.anyRecoup, types={},
        }
        if out.specificTypeAvoidance then
            sim.avoidCap, sim.projectiles = misc.AvoidChanceCap, out.AvoidProjectilesChance
        end
        local special = db:Flag(nil,'EternalLife')
        for _, key in ipairs({'preventedLifeLossTotal','VaalArcticArmourLife','FrostShieldLife','TotalSpectreLife',
            'TotalTotemLife','TotalVaalRejuvenationTotemLife','TotalRadianceSentinelLife','TotalCompanionLife',
            'AlliedEnergyShield','sharedAegis','sharedElementalAegis','sharedGuardAbsorb'}) do
            if (out[key] or 0) ~= 0 then special = true end
        end
        if not env.configInput.DisableEHPGainOnBlock then
            for _, key in ipairs({'LifeOnBlock','ManaOnBlock','EnergyShieldOnBlock','WardOnBlock',
                    'EnergyShieldOnSpellBlock','EnergyShieldOnSuppress','LifeOnSuppress'}) do
                if (out[key] or 0) ~= 0 then
                    sim.gains = sim.gains or {}
                    sim.gains[key] = out[key]
                end
            end
        end
        e.raw = {}
        for _, key in ipairs(damages) do
            local field = 'enemy'..key..'Damage'
            table.insert(e.raw, {
                damage=tonumber(env.configInput[field]) or tonumber(env.configPlaceholder[field]) or 0,
                low=enemy:Sum('BASE',enemyCfg,key..'Min'), high=enemy:Sum('BASE',enemyCfg,key..'Max'),
            })
            if (out[key..'Aegis'] or 0) ~= 0 or (out[key..'GuardAbsorb'] or 0) ~= 0 then special = true end
            sim.types[key] = {taken=out[key..'TakenHit'], bypass=out[key..'EnergyShieldBypass'],
                              avoid=out.specificTypeAvoidance and out['Avoid'..key..'DamageChance'] or nil,
                              mana=out[key..'MindOverMatter']}
        end
        if not special then e.sim = sim end
        m.references.totalEnemyDamageIn = e.incoming
        m.references.NumberOfMitigatedDamagingHits = e.hits
    end
    for _, key in ipairs(damages) do
        local shift = actor.damageShiftTable and actor.damageShiftTable[key]
        local single = shift and shift[key] == 100
        for _, other in ipairs(damages) do
            if key ~= other and ((out[other..'takenFlat'] or 0) ~= 0 or (shift and (shift[other] or 0) ~= 0)) then
                single = false
            end
        end
        if single then
            m.hitLimit[key] = {
                pool=out[key..'TotalHitPool'], flat=out[key..'takenFlat'],
                armour=out[key..'EffectiveAppliedArmour'], ratio=misc.ArmourRatio,
                taken=out[key..'AfterReductionTakenHitMulti'], mitigation=out.VaalArcticArmourMitigation,
                resist=out[key..'ResistTakenHitMulti'], reduction=out[key..'DamageReduction'],
                base=db:Flag(nil, 'SelfIgnoreBase'..key..'DamageReduction') and 0
                     or out['Base'..key..'DamageReductionWhenHit'] or out['Base'..key..'DamageReduction'],
                overwhelm=db:Flag(nil,'SelfIgnore'..key..'DamageReduction') and 0 or out[key..'EnemyOverwhelm'],
                maximum=out[key..'DamageReductionMax'], enemy=out[key..'EnemyDamageMult'],
            }
        end
    end
    local skill = actor.mainSkill
    local flags, sd, sm = skill.activeEffect.statSet.skillFlags, skill.skillData, skill.skillModList
    if flags.disable or not sm then return m end
    local cfg, level = skill.skillCfg, skill.activeEffect.grantedEffectLevel
    m.manaCost = {
        base=sm:Override(cfg,'BaseManaCostOverride') or (level.cost and level.cost.Mana) or 0,
        divisor=data.costs.Mana.Divisor, extra=sm:Sum('BASE',cfg,'ManaCostBase'),
        support=sm:More(cfg,'SupportManaMultiplier'), flat=sm:Sum('BASE',cfg,'ManaCostNoMult'),
        mods=mods(sm,cfg,'ManaCost','Cost'), manaMore=sm:More(cfg,'ManaCost'), costMore=sm:More(cfg,'Cost'),
        efficiency=mods(sm,cfg,'ManaCostEfficiency','CostEfficiency'),
        hybrid=sm:Sum('BASE',cfg,'HybridManaAndLifeCost_Life'),
        special=sm:Flag(cfg,'HasNoCost') or sm:Flag(cfg,'CostLifeInsteadOfMana')
                or sm:Flag(cfg,'SpellCostESInsteadOfMana') or skill.skillTypes[SkillType.ReservationBecomesCost],
    }
    -- A built-in drain (e.g. Cyclone) takes precedence over cost per use times speed.
    local drain = sm:Override(cfg,'BaseManaPerMinuteCostOverride') or (level.cost and level.cost.ManaPerMinute) or 0
    local flatDrain = sm:Sum('BASE',cfg,'ManaPerMinuteCostNoMult')
    if drain > 0 or flatDrain > 0 then
        m.manaCost.perMinute = {base=drain, divisor=data.costs.ManaPerMinute.Divisor, flat=flatDrain}
    end
    m.combined = {
        average=sd.showAverage, impale=out.ImpaleDPS or 0, cull=out.CullMultiplier,
        reservation=out.ReservationDpsMultiplier, cap=misc.DotDpsCap,
        components={out.TotalPoisonDPS or out.PoisonDPS or 0, out.CausticGroundDPS or 0,
                    out.TotalIgniteDPS or out.IgniteDPS or 0, out.BurningGroundDPS or 0,
                    out.TotalBleedDPS or out.BleedDPS or 0, out.CorruptingBloodDPS or 0, out.DecayDPS or 0},
    }
    m.references.TotalDotDPS = out.TotalDotDPS
    -- For two simultaneous weapon passes the global duration and resistance
    -- fields are overwritten. Restrict the per-ailment formula to one pass.
    if not flags.bothWeaponAttack and not flags.totem and not sd.triggeredOnDeath then
        local hit, hitCfg = out, cfg
        if flags.attack then
            hit = flags.weapon1Attack and out.MainHand or out.OffHand
            hitCfg = flags.weapon1Attack and skill.weapon1Cfg or skill.weapon2Cfg
        end
        m.ailments = {}
        for _, name in ipairs({'Poison','Ignite','Bleed'}) do
            local dot = skill[(flags.attack and not flags.weapon1Attack and 'OH' or '')..name:lower()..'Cfg']
            local key = name..'DPS'
            if dot and hit and hit[key] and out[key] then
                local a = {
                    onHit=hit[name..'ChanceOnHit'], onCrit=hit[name..'ChanceOnCrit'],
                    hit=hit.HitChance, crit=hit.CritChance, mult=hit.DpsMultiplier,
                    speed=out.HitSpeed or out.Speed, cooldown=hit.Cooldown, time=hit.HitTime or hit.Time,
                    duration=out[name..'Duration'], maximum=out[name..'StacksMax'],
                    stacks=enemy:Sum('BASE',nil,'Multiplier:'..name..'Stacks'),
                    magnitude=mods(sm,dot,'AilmentMagnitude'), effect=mods(sm,dot,'AilmentEffect'),
                    faster=mods(sm,hitCfg,name..'Faster'), slower=mods(sm,hitCfg,name..'Slower'),
                    enemySpeed=enemy:Sum('INC',nil,'Self'..name..'Faster'),
                    noCrit=sm:Flag(hitCfg,'AilmentsAreNeverFromCrit'), fraction=misc[name..'PercentBase'],
                    effective=out[name..'EffMult'] or 1, parts={},
                }
                for _, t in ipairs(damages) do
                    if hit[name..t..'Min'] then
                        local ordinary = sm:Override(hitCfg,name..t..'HitDamage')
                        local critical = sm:Override(hitCfg,name..t..'CritDamage')
                        table.insert(a.parts, {
                            more=sm:More(hitCfg,t..name..'Buildup'),
                            low=ordinary or hit[t..'StoredHitMin'] or 0, high=ordinary or hit[t..'StoredHitMax'] or 0,
                            critLow=critical or hit[t..'StoredCritMin'] or 0, critHigh=critical or hit[t..'StoredCritMax'] or 0,
                        })
                    end
                end
                if #a.parts > 0 then
                    m.references[key] = out[key]
                    m.ailments[key] = a
                end
            end
        end
    end
    -- Ground effects use their own buckets. Do not mix them with TotalDot.
    if skill.dotCfg and not (sm:Flag(nil,'dotIsBurningGround')
        or sm:Flag(nil,'dotIsCausticGround') or sm:Flag(nil,'dotIsCorruptingBlood')
        or sm:Flag(nil,'dotIsHeraldOfAsh') or skill.skillTypes[SkillType.Aura]) then
        local dots = {}
        for _, name in ipairs(damages) do
            local dotCfg, base = skill['dot'..name..'Cfg'], sd[name..'Dot'] or 0
            local decay = sd[name..'DotIfDecay'] or 0
            if sm:Flag(cfg,'DealNoDamageOverTime') or sm:Flag(cfg,'DealNo'..name,'DealNoDamage') then
                base, decay = 0, 0
            end
            if (out[name..'Dot'] or 0) > 0 and base == 0 and decay == 0 then
                -- A callback provided an additional component before preDotFunc.
                dots = nil
                break
            elseif base > 0 or decay > 0 then
                if not dotCfg then dots = nil break end
                local elemental = name ~= 'Physical' and name ~= 'Chaos'
                table.insert(dots, {base=base, decay=decay, uptime=out.DecayUptimeRatio or 0,
                    mods=mods(sm,dotCfg,'Damage',name..'Damage',elemental and 'ElementalDamage' or nil),
                    multiplier=sm:Override(dotCfg,'DotMultiplier') or
                        (sm:Sum('BASE',dotCfg,'DotMultiplier') + sm:Sum('BASE',dotCfg,name..'DotMultiplier')),
                    effective=out[name..'DotEffMult'] or 1})
            end
        end
        if dots and sm:Flag(nil,'DotCanStack') then
            local speed = out.Speed
            if AND64(skill.dotCfg.keywordFlags, KeywordFlag.Mine) ~= 0 then speed = out.MineLayingSpeed
            elseif AND64(skill.dotCfg.keywordFlags, KeywordFlag.Trap) ~= 0 then speed = out.TrapThrowingSpeed end
            m.stack = {speed=speed, duration=out.Duration, mult=out.DpsMultiplier,
                       quantity=sm:Sum('BASE', cfg,'QuantityMultiplier')}
        end
        m.dots = dots
    end
    -- Collect modifiers before normalization or final percent rounding.
    if skill.conversionTable and skill.conversionTable.Physical then
        local r = {skill={}, global={}, gain={}, skillGain={}, hands={}, cold=sm:Flag(cfg,'DamageGainIsOnlyCold')}
        for _, src in ipairs(damages) do
            local elem, nc = src ~= 'Physical' and src ~= 'Chaos', src ~= 'Chaos'
            r.skill[src], r.global[src], r.gain[src], r.skillGain[src] = {}, {}, {}, {}
            for _, dst in ipairs(damages) do
                local conv, gain, extra = 'DamageConvertTo'..dst, 'DamageGainAs'..dst, 'DamageAs'..dst
                r.skill[src][dst] = sm:Sum('BASE',cfg,'Skill'..conv,'Skill'..src..conv)
                r.global[src][dst] = sm:Sum('BASE',cfg,conv,src..conv,elem and 'Elemental'..conv or nil,
                                            nc and 'NonChaos'..conv or nil)
                r.gain[src][dst] = sm:Sum('BASE',cfg,extra,gain,src..extra,src..gain,
                    elem and 'Elemental'..extra or nil,elem and 'Elemental'..gain or nil,
                    nc and 'NonChaos'..extra or nil,nc and 'NonChaos'..gain or nil)
                r.skillGain[src][dst] = sm:Sum('BASE',cfg,'Skill'..gain,'Skill'..src..gain,
                    elem and 'SkillElemental'..gain or nil,nc and 'SkillNonChaos'..gain or nil)
            end
        end
        local function bounds(hand, source, hitCfg, offhand)
            if not hand or not hand.PhysicalSummedMinBase then return end
            local base = {Min={}, Max={}, rolls={}}
            table.insert(r.hands,base)
            -- Unarmed and Facebreaker replace the actor's weapon damage.
            -- Keep conversion checks but do not assume normal weapon inputs.
            if source and not flags.unarmed and not source.FacebreakerItemDamage then
                base.flat = {}
                base.scale = level.baseMultiplier or sd.baseMultiplier or 1
            end
            for _, key in ipairs(damages) do
                if base.flat then
                    local added = {mods=mods(sm,hitCfg,'Added'..key..'Damage','AddedDamage')}
                    base.flat[key] = added
                    for _, suffix in ipairs({'Min','Max'}) do
                        local name = key..suffix
                        local override = offhand and sd['setOffHand'..name]
                        added[suffix] = {source=override or source[name] or 0,
                            bonus=source[key..'Bonus'..suffix] or 0,
                            added=sm:Sum('BASE',hitCfg,name), enemy=enemy:Sum('BASE',hitCfg,'Self'..name)}
                        m.references[name..'Base.'..#r.hands] = hand[name..'Base']
                    end
                end
                if (hand[key..'Max'] or 0) ~= 0 or (hand[key..'CritMax'] or 0) ~= 0 then
                    local elem = key ~= 'Physical' and key ~= 'Chaos'
                    base.rolls[key] = {
                        low=hand[key..'Min'], high=hand[key..'Max'],
                        critLow=hand[key..'CritMin'], critHigh=hand[key..'CritMax'],
                        chance=sm:Sum('BASE',cfg,key..'LuckyHitsChance','LuckyHitsChance'),
                        lucky=sm:Flag(cfg,'LuckyHits') or elem and sm:Flag(cfg,'ElementalLuckHits'),
                        ordinaryLucky=key == 'Lightning' and sm:Flag(cfg,'LightningNoCritLucky'),
                        criticalLucky=sm:Flag(cfg,'CritLucky'),
                    }
                    for _, suffix in ipairs({'HitAverage','CritAverage'}) do
                        m.references[key..suffix..'.'..#r.hands] = hand[key..suffix]
                    end
                end
            end
            for _, suffix in ipairs({'Min','Max'}) do
                for _, key in ipairs(damages) do
                    base[suffix][key] = hand[key..suffix..'Base']
                    local name = key..'Summed'..suffix..'Base'
                    m.references[name..'.'..#r.hands] = hand[name]
                end
            end
        end
        if flags.attack then
            bounds(out.MainHand,actor.weaponData1,skill.weapon1Cfg,false)
            bounds(out.OffHand,actor.weaponData2,skill.weapon2Cfg,true)
        else
            bounds(out,sd,cfg,false)
        end
        if #r.hands > 0 then m.damage = r end
    end
    local function hand(row, cfg, weapon, offhand)
        if not row or not row.AverageDamage then return end
        local source = flags.attack and weapon or sd
        local rawCrit = source and source.CritChance or 0
        local attackRate = source and source.AttackRate
        if flags.attack then
            if source and source.type and source.type ~= 'None' then
                rawCrit = sm:Override(skill.skillCfg, 'WeaponBaseCritChance') or rawCrit
            end
            rawCrit = sd.CritChance or rawCrit
            if sd.attackTime and offhand then attackRate = 1000 / sd.attackTime end
        end
        local h = {
            accuracy=mods(sm, cfg, 'Accuracy','AccuracyVsEnemy'), hitMod=mods(sm, cfg, 'HitChance'),
            unavoidable=sm:Flag(cfg,'CannotBeEvaded') or sd.cannotBeEvaded
                or (env.mode_effective and enemy:Flag(nil,'CannotEvade')),
            penalty=mods(sm,cfg,'AccuracyPenalty'), ignoreDistance=db:Flag(cfg,'NoAccuracyDistancePenalty'),
            enemyBlock=enemy:Sum('BASE', cfg,'BlockChance'), reduceBlock=sm:Sum('BASE',cfg,'reduceEnemyBlock'),
            useMain=offhand and sm:Flag(nil,'Condition:OffHandAccuracyIsMainHandAccuracy'),
            critical=mods(sm,cfg,'CritChance'), baseCrit=rawCrit, critOverride=sm:Override(cfg,'CritChance'),
            baseOverride=sm:Override(cfg,'CritChanceBase'), mainBase=sm:Flag(cfg,'BaseCritFromMainHand'),
            cap=sm:Override(nil,'CritChanceCap') or sm:Sum('BASE',cfg,'CritChanceCap'),
            lucky=sm:Flag(cfg,'CritChanceLucky'), never=sm:Flag(cfg,'NeverCrit'),
            special=flags.unarmed or sm:Flag(cfg,'MainHandCritIsEqualToParent')
                or sm:Flag(cfg,'MainHandCritIsEqualToPartyMember') or sm:Flag(cfg,'AttackCritIsEqualToParentMainHand')
                or sm:Flag(cfg,'SpellSkillsCannotDealCriticalStrikesExceptOnFinalRepeat')
                or sm:Flag(cfg,'BifurcateCrit') or sm:Flag(cfg,'InevitableCriticalHits'),
            multiplier=mods(sm,cfg,'CritMultiplier'), noBonus=sm:Flag(cfg,'NoCritMultiplier'),
            bonusOverride=sm:Override(skill.skillCfg, 'CritMultiplier'),
            rate=attackRate, weaponInc=source and source.AttackSpeedInc or 0, speed=mods(sm,cfg,'Speed'),
            addedTime=sm:Sum('BASE',cfg,'TotalAttackTime') + sm:Sum('BASE',cfg,'TotalCastTime'),
        }
        table.insert(m.offense.hands,h)
    end
    m.offense = {
        hands={}, attack=flags.attack, effective=env.mode_effective, fake=flags.fakeHit,
        explosion=flags.monsterExplode and sd.hitChanceIsExplodeChance,
        enemyEvasion=mods(enemy, nil, 'Evasion'), noBlock=enemy:Flag(nil,'CannotBlockAttacks'),
        distance=env.modDB:Sum('BASE',nil,'Multiplier:enemyDistance'), start=misc.AccuracyFalloffStart,
        stop=misc.AccuracyFalloffEnd, penalty=misc.MaxAccuracyRangePenalty,
        enemyCrit=mods(enemy,nil,'SelfCritChance'), enemyBonus=mods(enemy,nil,'SelfCritMultiplier'),
        mainCrit=actor.weaponData1 and actor.weaponData1.CritChance,
        combined=flags.bothWeaponAttack and sd.combinesHitsWhenDualWielding,
        cast=skill.activeEffect.grantedEffect.castTime, override=sd.castTimeOverride,
        attackOverride=sd.castTimeOverridesAttackTime, attackInc=sd.attackSpeedMultiplier or 0,
        extraBase=sd.additionalAttackTime or 0, time=mods(sm,skill.skillCfg,'SkillAttackTime'),
        selfCast=flags.selfCast, repeats=out.Repeats or 1, ticks=misc.ServerTickRate,
        channel=skill.skillTypes[SkillType.Channel], cooldown=out.Cooldown,
        ignoreCooldown=sm:Flag(skill.skillCfg,'CooldownDoesNotLimitSkillSpeed'),
        offhand=sm:Flag(nil, 'UseOffhandAttackSpeed'), reload=sd.reloadTime, bolts=sd.boltCount,
        keep=sm:Sum('BASE',skill.skillCfg,'ChanceToNotConsumeAmmo'),
        instant=sm:Sum('BASE',skill.skillCfg,'InstantReloadChance'),
        specialSpeed=sd.triggered or sd.timeOverride or sd.fixedCastTime or flags.warcry or flags.unarmed
            or flags.totem or flags.mine or flags.trap or sm:Flag(nil,'HasTrauma'),
        specialCost=db:Flag(nil,'EnergyShieldProtectsMana') or sm:Flag(nil,'HasSeals'),
    }
    if flags.attack then
        hand(out.MainHand, skill.weapon1Cfg, actor.weaponData1, false)
        hand(out.OffHand, skill.weapon2Cfg, actor.weaponData2, true)
    else
        hand(out, skill.skillCfg)
    end
    return m
end
"""
