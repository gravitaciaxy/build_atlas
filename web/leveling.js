// The guide compares a selected stage with the latest accepted PoB snapshot.
// Browsing a later milestone never changes the character, level or tracker.
'use strict';
(() => {
  const focuses={melee:'Ближний бой',attack:'Атаки',spell:'Заклинания',projectile:'Снаряды',minion:'Приспешники',defense:'Защита'}
  const labels={'Weapon 1':'Правая рука','Weapon 2':'Левая рука',Helmet:'Шлем','Body Armour':'Нагрудник',
    Gloves:'Перчатки',Boots:'Сапоги',Belt:'Пояс',Amulet:'Амулет','Ring 1':'Кольцо 1','Ring 2':'Кольцо 2'}
  const swords={'Two Hand Sword':'Двуручный меч','Dual Swords':'Два меча','One Hand Sword':'Одноручный меч',Talisman:'Талисман'}
  const symbols={
    gem:'M3 9 7 4h10l4 5-9 12L3 9Zm0 0h18M10 4 8 9l4 12 4-12-2-5',
    tree:'M10 7a2.5 2.5 0 1 1 4 0 2.5 2.5 0 0 1-4 0ZM6 16l5-8m2 0 5 8M7 18h10M2 18a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0Zm15 0a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0Z',
    gear:'M4 5l8-3 8 3v6c0 5-4 9-8 11-4-2-8-6-8-11ZM12 3v18',
    goal:'M5 22V3l5-1 6 2 4-1v11l-4 1-6-2-5 1',
    arrow:'m9 6 6 6-6 6',change:'M3 8h17l-4-4M21 16H4l4 4',done:'m5 12 5 5L20 6',
    hero:'M5 20v-1a7 5 0 0 1 14 0v1M8 7a4 4 0 1 0 8 0 4 4 0 1 0-8 0Z',
    up:'M4 15 12 7l8 8'
  }
  const icon=id=>`<svg class="lvIcon" viewBox="0 0 24 24" aria-hidden="true"><path d="${symbols[id]}"/></svg>`
  // Only render exact matches from the game's catalogue. A name from a build
  // must never become part of a URL or select an unrelated illustration.
  function gameIcon(kind,name,style){
    const file=data?.art?.icons?.[kind+':'+name]
    return file?`<img class="${style}" alt="" src="/art/${esc(file)}">`:''
  }
  window.gameIcon=gameIcon
  function portrait(hero){
    const frames=data?.art?.classes
    const base=frames?.[hero.className], asc=frames?.[hero.ascendancy]
    if(!Array.isArray(base))return ''
    const [image,x,y,cols,rows]=asc?.[0]===base[0]?asc:base
    return `<div class="lvPortrait" aria-hidden="true" style="background-image:url(/art/${esc(image)});background-size:${cols*100}% ${rows*100}%;background-position:${x*100/(cols-1)}% ${y*100/(rows-1)}%"></div>`
  }
  function passiveIcon(step,hero){
    const {passives,variants}=data?.art||{}
    if(!passives)return ''
    const key=step.id+':'+step.name
    const rect=passives[variants[key+':'+hero]??variants[key]??step.id]
    if(!rect)return ''
    const [x,y,size]=rect
    return `<i class="lvPassive" aria-hidden="true" style="background-size:${117600/size}% ${160600/size}%;background-position:${100*x/(1176-size)}% ${100*y/(1606-size)}%"></i>`
  }
  function levelGap(count){
    if(document.documentElement.lang==='en')return count===1?'1 more level':num(count)+' more levels'
    return 'Ещё '+num(count)+' ур.'
  }
  function requirements(name,a,gems,equipped=false,checkSetup=false){
    const g=gems[name]||{}, stats=a.stats
    const list=[]
    function number(label,have,need,unit){
      if(!need)return
      const ok=Number.isFinite(have)&&have>=need
      list.push({label,ok,value:`${have??'?'}/${need}`,hint:have==null?'Проверь в PoB':
        ok?'Хватает':unit?`Ещё ${num(need-have)} ${unit}`:levelGap(need-have)})
    }
    number('Уровень',a.level,g.level)
    number('Сила',stats.Str,g.str,'силы')
    number('Ловкость',stats.Dex,g.dex,'ловкости')
    number('Интеллект',stats.Int,g.int,'инт.')
    if(!equipped)number('Свободный дух',stats.SpiritUnreserved,g.spirit,'духа')
    if(g.setup&&(!equipped||checkSetup)){
      const types=String(g.setup).split(',').map(t=>t.trim())
      const main=a.weaponTypes?.['Weapon 1'], off=a.weaponTypes?.['Weapon 2']
      // PoB groups both caster staves and quarterstaves under Staff.
      // Use the base, even for an item with a separate rare or unique name.
      const base=a.gear?.['Weapon 1']?.base||a.items['Weapon 1']
      const quarterstaff=main==='Warstaff'||main==='Staff'&&/\bQuarterstaff$/.test(base)
      const match=types.find(t=>t==='Dual Swords'?main==='One Hand Sword'&&off===main:
        t===main||t==='Quarterstaff'&&quarterstaff)
      list.push({label:'Оружие',ok:!!match,value:match?(swords[match]||match):'Проверить',
        hint:match?'Подходит':types.map(t=>swords[t]||t).join(' или ')})
    }
    return list
  }

  // Build Atlas authors these routes. The separate public guides never
  // receive credit for steps that are absent from their own sources.
  const campaignNotes={
    Druid:'Возьми Talisman для Furious Slam. Для групп начни с радиуса, затем сравни повторный удар от Aftershock.',
    Duelist:'Оставь Charged Slash основным умением. Сравни Chain для групп и Elemental Armament для одной цели.',
    Huntress:'Начни с Whirling Slash и перейди на Rake. Оставь Disengage для отхода после атаки.',
    Mercenary:'Сначала снизь броню с Armour Piercing Rounds. После полного пробития переключись на High Velocity Rounds.',
    Monk:'Оставляй дистанцию для Glacial Cascade. Для ближнего боя подготовь Ice Strike и Tempest Bell.',
    Ranger:'Перед боем с боссом поставь Lightning Rod на его пути. Для групп попробуй Chain на Lightning Arrow.',
    Shadow:'Для одиночной цели используй Viper Strike. Для группы начни с Pestilent Volley и проверь накопление яда.',
    Sorceress:'Сначала поставь Flame Wall. После перехода на Fireball направляй снаряды через стену.',
    Warrior:'Начни с Rolling Slam. Когда враг готов к тяжёлому оглушению, используй Boneshatter.',
    Witch:'Начни с Contagion. После получения Essence Drain накладывай оба эффекта на одну цель.'
  }
  function options(a){
    const duelist=a.className==='Duelist'
    const knight=duelist&&(!a.ascendancy||a.ascendancy==='Knight')
    const master=duelist&&(!a.ascendancy||a.ascendancy==='Master at Arms')
    const plans=[]
    if(knight)plans.push({id:'knight',title:'Knight · Cyclone',info:'Прокачка через Charged Slash. Переход на Cyclone с 22-го уровня.'},
      {id:'green',title:'Knight · Greentusk',info:'Вариант Big Ducks с переходом на Cyclone после получения Greentusk.'})
    if(master)plans.push({id:'master',title:'Master at Arms · Cyclone',info:'Вариант Ronarray с Greentusk и Wake of Destruction.'})
    const automatic={id:'adaptive',title:'Развивать '+a.skill,info:'Этапы по уровню камня, поддержки и пассивки для своего умения.'}
    if(['Charged Slash','Cyclone','Bloodied Blade'].includes(a.skill))plans.push(automatic)
    else plans.unshift(automatic)
    const route=data.campaignPlans?.routes?.[a.className]
    if(route)plans.push({id:'campaign',title:'Кампания · '+route.stages.at(-1).groups[0][0],info:campaignNotes[a.className]})
    return plans
  }

  // Persist only the identity. Resolve the current catalogue again after
  // imports, level-ups and guide updates, including changes in Ascendancy.
  function metaGoals(a){
    return (data.passiveMeta?.goals||[]).filter(g=>g.className===a.className&&
      (!a.ascendancy||a.ascendancy==='None'||a.ascendancy===g.ascendancy))
  }
  const sameGoal=(g,key)=>g.ascendancy===key.ascendancy&&g.skill===key.skill
  const metaTitle=g=>`${g.ascendancy} · ${g.skill}`

  // Use real character requirements from each gem rank. Keep the next unlock
  // and a later milestone in view even after a level-up or a skill swap.
  function milestones(a,plan,groups){
    const ranks=plan.ranks||[]
    const skill=plan.primary||a.skill
    const group=[skill,...(plan.linked||[])]
    const other=[...(groups||[])]
    const slot=other.findIndex(g=>g.length===group.length&&g.every((name,i)=>
      name===(i===0&&plan.originalPrimary?plan.originalPrimary:group[i])))
    if(slot>=0)other.splice(slot,1)
    if(!ranks.length)return {current:0,stages:[{label:'Текущий билд',range:levelText(a.level),
      skill,groups:groups||[],items:[]}]}
    const now=Math.max(0,ranks.findLastIndex(r=>r.level<=a.level))
    const last=ranks.length-1
    const picks=new Set([now,Math.min(last,now+1),Math.min(last,now+4),last])
    for(let i=now-1;i>=0&&picks.size<4;i--)picks.add(i)
    const order=[...picks].sort((x,y)=>x-y)
    const stages=order.map(i=>{
      const rank=ranks[i]
      const additions=plan.supports.slice(0,Math.max(1,i-now+1))
      const start=Math.max(1,rank.level)
      const end=ranks[i+1]?.level-1
      const range=levelText(end>start?start+'–'+end:i===last?start+'+':start)
      return {skill,rank,label:'Камень · '+rank.rank,range,
        groups:[[...group,...additions],...other],items:[]}
    })
    return {current:order.indexOf(now),stages}
  }

  function model(b){
    const a=b.base, dest=b.destination, target=dest?.target, plans=options(a)
    const goals=metaGoals(a)
    const roles=window.passiveRoles.selection(b)
    const automatic=!b.demo&&!dest?.id&&roles.mode==='auto'&&roles.pair
    const meta=dest?.id==='meta'&&!target?goals.find(g=>sameGoal(g,dest)):
      automatic?goals.find(g=>g.ascendancy===a.ascendancy&&g.skill===b.adaptive.roles.goal):null
    const skillGoal=dest?.id==='skill'&&!target&&Object.hasOwn(data.skillGoals||{},dest.skill)?dest.skill:null
    const unavailable=!target&&(dest?.id==='meta'&&!meta||dest?.id==='skill'&&!skillGoal)
    const guides=data.leveling?.guides||[]
    const author=name=>guides.find(g=>g.author===name)
    // A fresh personal import follows the character. The demo can open
    // a specific author's guide. Never infer that goal from a skill name.
    const primary=b.demo?plans[0]:plans.find(p=>p.id==='adaptive')
    const selected=plans.find(p=>p.id===(dest?.id==='free'?'adaptive':dest?.id))||primary
    const kind=target?'own':meta?'meta':skillGoal?'skill':guides.length&&!unavailable?selected.id:'adaptive'
    // Keep the destination pinned across imports. Once it is the active gem,
    // use its actual rank, links and recommendations from the character.
    const activeGoal=skillGoal&&skillGoal===b.adaptive?.primary
    const auto=kind==='adaptive'||activeGoal?(b.adaptive||{}):null
    const switching=kind==='skill'&&!activeGoal
    const campaign=kind==='campaign'?data.campaignPlans.routes[a.className]:null
    const gems={...data.leveling?.gems,...(campaign?data.campaignPlans.gems:{}),...auto?.gems,...target?.gems}
    if(meta?.requirements)gems[meta.skill]=meta.requirements
    if(skillGoal)gems[skillGoal]=data.skillGoals[skillGoal]
    const hasItem=name=>Object.values(a.items).some(piece=>piece===name||piece.startsWith(name+' '))
    const stages=[]
    let current=0, title=selected.title
    function add(label,range,source,groups,skill,items=[]){
      stages.push({label,range,source,groups,skill,items})
    }
    if(kind==='knight'){
      const early=author('Cliptis'), middle=author('madarapoe'), links=middle.stages[0].groups
      const cyclone=gems.Cyclone.level, finish=gems["Gladiator's Prowess"].level
      const start=middle.stages[0].fromLevel
      add('Старт',levelText(`1–${start-1}`),early,early.stages[0].groups,'Charged Slash')
      add('Связки',levelText(`${start}–${cyclone-1}`),middle,links.filter(g=>g[0]!=='Cyclone'),'Charged Slash')
      add('Cyclone',levelText(`${cyclone}–${finish-1}`),middle,links,'Cyclone')
      add('Усиление',levelText(`${finish}+`),early,early.stages[1].groups,'Cyclone')
      current=a.level<start?0:a.level<cyclone?1:a.level<finish?2:3
    }else if(kind==='green'||kind==='master'){
      const guide=author(kind==='green'?'Big Ducks':'Ronarray')
      const [first,second]=guide.stages, items=second.items.map(pair=>pair[0])
      add('Подготовка','До Greentusk',guide,first.groups,'Charged Slash',items)
      add('Cyclone','С Greentusk',guide,second.groups,'Cyclone',items)
      current=Number(hasItem('Greentusk')&&a.level>=gems.Cyclone.level)
    }else if(campaign){
      for(const [i,step] of campaign.stages.entries()){
        const next=campaign.stages[i+1], skill=step.groups[0][0]
        const range=levelText(next?step.level+'–'+(next.level-1):step.level+'+')
        add(['Старт','Связки','Усиление','Финал кампании'][i],range,null,step.groups,skill)
        if(a.level>=step.level)current=i
      }
    }else if(target){
      title=`${target.ascendancy||a.className} · ${target.skill}`
      add('Моя цель',levelText(target.level),null,target.groups,target.skill)
    }else if(switching){
      title=`${a.ascendancy||a.className} · ${skillGoal}`
      add('Целевое умение',levelText(Math.max(1,gems[skillGoal].level)),null,[[skillGoal]],skillGoal)
    }else if(meta){
      title=metaTitle(meta)
      // The guide is a destination. Show verified ranks for the imported
      // skill separately, without inventing a leveling order for the author.
      if(b.adaptive?.ranks?.length){
        const progress=milestones(a,b.adaptive,b.groups)
        const remaining=progress.stages.slice(progress.current)
        if(remaining.length>1){
          stages.push(...remaining.slice(0,3).map(s=>({...s,leveling:true})))
        }
      }
      // Aggregate support and item names are alternatives, never a socket
      // group to install or equipment requirements for this character.
      add('Эндгейм',meta.ascendancy,null,[[meta.skill]],meta.skill)
    }else{
      title=`${a.ascendancy||a.className} · ${auto.primary||a.skill}`
      const progress=milestones(a,auto,b.groups)
      stages.push(...progress.stages)
      current=progress.current
    }
    return {a,kind,plans,stages,current,gems,title,target,hasItem,auto,meta,goals,skillGoal,switching,unavailable,campaign,
      autoPath:!!data.advisor||!b.demo&&roles.mode==='auto'&&roles.pair}
  }

  // The same skill can be used in several groups. Compare supports within
  // a single group, preserving multiplicity, instead of merging those groups.
  function compareGroup(group,groups){
    const [active,...supports]=group
    const hits=(groups||[]).filter(g=>g[0]===active).map(g=>{
      const pool=g.slice(1)
      const found=supports.map(name=>{
        const i=pool.indexOf(name)
        if(i<0)return false
        pool.splice(i,1)
        return true
      })
      return {found,score:found.filter(Boolean).length}
    })
    const best=hits.sort((x,y)=>y.score-x.score)[0]
    return best?[true,...best.found]:group.map(()=>false)
  }

  function stepInfo(b,m,index){
    const {a,kind,gems,stages,auto,target}=m, stage=stages[index]
    const links=stage.groups.map((group,i)=>{
      const found=compareGroup(group,auto?.primary&&i===0?[[auto.primary,...auto.linked]]:b.groups)
      const req=requirements(group[0],a,gems,found[0],m.switching)
      return {group,found,req,blocked:req.find(r=>!r.ok),missing:group.filter((_,k)=>!found[k])}
    }).sort((x,y)=>Number(y.group[0]===stage.skill)-Number(x.group[0]===stage.skill))
    const missingItem=stage.items.find(name=>!m.hasItem(name))
    const checkSkill=kind==='knight'&&index===0?'Charged Slash':auto||target||m.meta||m.campaign||m.skillGoal?stage.skill:'Cyclone'
    const req=requirements(checkSkill,a,stage.rank?{[checkSkill]:stage.rank}:gems,
      b.groups?.some(g=>g[0]===checkSkill),m.switching)
    if(stage.rank&&auto.level!=null)req.push({label:'Уровень камня',value:`${auto.level}/${stage.rank.rank}`,
      ok:auto.level>=stage.rank.rank,hint:'Нужен камень умения'})
    if(target&&target.level>1)req.unshift({label:'Уровень цели',value:`${a.level}/${target.level}`,
      ok:a.level>=target.level,hint:a.level>=target.level?'Достигнут':levelGap(target.level-a.level)})
    for(const name of stage.items)req.push({label:name,ok:m.hasItem(name),value:m.hasItem(name)?'Надето':'Нужно',hint:''})
    const skill=links.find(l=>l.group[0]===stage.skill)
    if(m.campaign&&b.groups){
      for(const link of links){
        const missing=link.missing
        req.push({label:link.group[0],value:link.found.filter(Boolean).length+'/'+link.group.length,
          ok:!missing.length&&!link.blocked,hint:link.blocked?.hint||missing.join(' · ')})
      }
    }
    if(m.meta||m.switching){
      if(!gems[checkSkill]?.tier)req.push({label:'Требования камня',value:'Неизвестны',ok:false,hint:'Проверь в PoB'})
      if(b.groups)req.push({label:'Умение в связках',ok:!!skill?.found[0],value:skill?.found[0]?'Есть':'Нужно',hint:''})
      if(m.meta)req.push({label:'Восхождение',value:m.meta.ascendancy,ok:a.ascendancy===m.meta.ascendancy,
        hint:'Сравни варианты в разделе пассивок'})
    }
    const gap=links.find(l=>!l.blocked&&l.missing.length)
    let action
    if(a.disabled){
      action=['Проверь основное умение',String(a.disabled),'mbInspect']
    }else if(m.meta&&!gems[checkSkill]?.tier){
      action=[`Проверь ${checkSkill} в PoB`,'Требования камня неизвестны. Проверь их перед сменой умения.','lvLinks']
    }else if(auto&&!stage.rank){
      action=['Проверь основное умение',`Для ${a.skill} нет однозначной прогрессии камня. Выбери активный камень в PoB и обнови билд. Пассивки и экипировку можно проверить сейчас.`,'lvPath']
    }else if(stage.rank&&index!==m.current){
      action=[`${stage.skill} · камень ${stage.rank.rank}`,'Сравни требования этого этапа со своим уровнем и характеристиками.','lvReady']
    }else if(stage.rank&&req.some(r=>!r.ok&&r.label!=='Уровень камня')){
      const missing=req.find(r=>!r.ok)
      action=[`Подготовь ${stage.skill} · камень ${stage.rank.rank}`,`${missing.label} · ${missing.value}. ${missing.hint}. Сверь требования следующего улучшения.`,'lvReady']
    }else if(target&&target.build===b.build){
      action=['Цель достигнута','Текущий билд совпадает с целевым. Можно выбрать следующий ориентир.','lvChoose']
    }else if(!b.groups){
      action=['Проверь связки в PoB','У текущего билда нет данных о группах камней. Ниже показан ориентир без сравнения.','lvLinks']
    }else if(missingItem&&index===0){
      action=[`Найди ${missingItem}`,`Пока оставь Charged Slash. Перед переходом проверь требования Cyclone и новый комплект в PoB.`,'lvGear']
    }else if(skill?.blocked){
      const r=skill.blocked
      action=[`Подготовь ${stage.skill}`,`${r.label} · ${r.value}. ${r.hint}. Проверь требования перед сменой умения.`,'lvReady']
    }else if(auto&&gap){
      const name=gap.missing[0], tier=gems[name]?.tier
      action=[`Проверь ${name}`,`Поддержка для ${stage.skill}${tier?' · тир '+tier:''}. Перед установкой проверь свободное гнездо и стоимость умения в PoB.`,'lvLinks']
    }else if(stage.rank&&auto.level!=null&&auto.level<stage.rank.rank){
      action=[`Улучши ${stage.skill} до ${stage.rank.rank}`,'По уровню и характеристикам камень уже доступен. Проверь расход ресурса перед улучшением.','lvReady']
    }else if(gap){
      const name=gap.missing[0], tier=gems[name]?.tier
      action=[gap.found[0]?`Добавь ${name}`:`Подготовь ${name}`,
        gap.found[0]?`Поддержка для ${gap.group[0]}${tier?' · тир '+tier:''}. Проверь свободное гнездо в этой связке.`:
        `Этого умения нет в активных связках PoB.${tier?' Нужен камень умения тира '+tier+'.':''}`,'lvLinks']
    }else if((m.meta||m.campaign||m.switching)&&stage.skill!==a.skill){
      action=[`Сравни ${stage.skill} в PoB`,'Камень уже есть в активных связках. Для проверки урона выбери его основным умением в PoB.','lvLinks']
    }else if(missingItem){
      action=[`Найди ${missingItem}`,'Этого предмета пока нет в активном комплекте.','lvGear']
    }else if(m.meta&&a.ascendancy!==m.meta.ascendancy&&req.slice(0,-1).every(r=>r.ok)){
      action=[`Проверь восхождение ${m.meta.ascendancy}`,'В разделе пассивок нажми «Восхождение», чтобы сравнить доступные пути в PoB.','lvPath']
    }else if(req.some(r=>!r.ok)){
      const r=req.find(r=>!r.ok)
      action=[`Подготовь ${checkSkill}`,`${r.label} · ${r.value}. ${r.hint}.`,'lvReady']
    }else{
      action=['Проверь следующие пассивки','Сравни путь по дереву и бонусы ближайшего узла. Расходуй очки только при наличии свободных.','lvPath']
    }
    const art=action[2]==='lvLinks'&&b.groups?gameIcon('gem',gap?.missing[0],'lvNextArt'):
      action[2]==='lvGear'?gameIcon('item',missingItem,'lvNextArt'):
      action[2]==='lvReady'?gameIcon('gem',checkSkill,'lvNextArt'):''
    return {stage,links,req,checkSkill,action,art}
  }

  function linkRows(links,m,known){
    const {gems}=m
    if(!links.length)return '<p class="sub">В активном наборе PoB нет включённых связок.</p>'
    return links.map(({group,found,req,blocked},i)=>{
      const [name,...supports]=group
      const state=!known?'По плану':blocked?blocked.label==='Уровень'?'С '+levelText(gems[name].level):'Условия':
        found.every(Boolean)?'Есть':found[0]?'Дополнить':'Добавить'
      const gemLink=gem=>gameIcon('gem',gem,'lvInventoryGem')+(gems[gem]?.id?`<a class="link" href="${go(gems[gem].id)}">${esc(gem)} ↗</a>`:esc(gem))
      const details=req.map(r=>r.label+' '+r.value+(r.hint&&!r.ok?' · '+r.hint:''))
      return `<details class="lvGroup" data-group="${i}">
        <summary>${gameIcon('skill',name,'lvStone')}<span class="lvGemName"><b>${esc(name)}</b>
          <span class="lvSupports">${supports.length?supports.map((s,k)=>`<span class="${found[k+1]?'add':''}">${gameIcon('skill',s,'lvSupportIcon')}${known?(found[k+1]?'✓ ':'+ '):''}${esc(s)}</span>`).join(''):
            m.meta||m.switching?'<span>Целевое умение</span>':'<span>Без указанных поддержек</span>'}</span></span>
          <span class="lvState ${state==='Есть'?'add':blocked?'muted':'warm'}">${state}</span>${icon('arrow')}</summary>
        <div class="lvGroupInfo"><p>${known?(found[0]?'Умение есть в активном наборе PoB.':'Умения нет в активном наборе PoB.'):'Сравнение с импортом недоступно.'}
        ${gems[name]?.tier?'Тир '+gems[name].tier+'.':''}</p>
        ${details.length?`<p>${esc(details.join(' · '))}</p>`:''}
        <p class="lvInventory">${group.map(gem=>`<span>${gemLink(gem)}</span>`).join('')}</p></div>
      </details>`
    }).join('')
  }

  function sourceLink(url,label){
    return /^https:\/\//i.test(url)?textLink(url,label):esc(label)
  }
  function ladderCredit(){
    const ladder=data.passiveMeta?.ladder
    if(!ladder)return ''
    return `<p class="lvFine">Доли восхождений в лиге · ${sourceLink(ladder.url,ladder.publisher)}
      · ${num(ladder.sample)} персонажей · ${esc(ladder.date)}</p>`
  }
  function ascendancyShare(asc){
    const share=data.passiveMeta?.ladder?.shares?.[asc]
    return Number.isFinite(share)?` · ${num(share)}% выборки`:''
  }
  function metaNotes(goal){
    const supports=[...new Set(goal.gems||[])]
    const sources=goal.sources?.length?goal.sources:[{author:goal.source,url:goal.url}]
    return `${supports.length?`<h3>Варианты поддержек</h3>
      <div class="lvSupports">${supports.map(s=>`<span>${gameIcon('skill',s,'lvSupportIcon')}${esc(s)}</span>`).join('')}</div>
      <p class="lvFine">Поддержки собраны по гайдам. Совместимость каждого варианта с твоей связкой и свободные гнёзда проверь в PoB.</p>`:''}
      <details class="lvMetaSources"><summary>Источники · ${num(goal.count)}</summary>
        ${sources.map(s=>`<p>${sourceLink(s.url,s.author)}${s.level?' · '+levelText(esc(s.level)):''}${s.date?' · '+esc(s.date):''}</p>`).join('')}
      </details>
      ${ladderCredit()}`
  }

  // The game searches the English item text, including its type. Only emit
  // known fragments, never interpolate a name from imported XML into a regex.
  function vendorSearch(m,stage,weakest){
    const {a}=m
    const types={'One Hand Sword':'sword','Two Hand Sword':'sword','Dual Swords':'sword',
      'One Hand Mace':'mace','Two Hand Mace':'mace','One Hand Axe':'axe','Two Hand Axe':'axe',
      Crossbow:'crossbow',Bow:'^bow| bow',Spear:'spear',Dagger:'dagger',Claw:'claw',
      Quarterstaff:'quarterstaff',Staff:'staff|staves',Wand:'wand',Sceptre:'sceptre',
      Talisman:'talisman',Flail:'flail',Focus:'focus'}
    const setup=String(m.gems[stage.skill]?.setup||'').split(',').map(t=>t.trim())
    const preferred=setup.filter(t=>Object.hasOwn(types,t))
    const weapons=preferred.length?preferred:[a.weaponTypes?.['Weapon 1']]
    const phrases=new Set(weapons.filter(t=>Object.hasOwn(types,t)).map(t=>types[t]))
    const need=stage.rank||m.gems[stage.skill]||{}
    for(const [key,word] of [['Str','strength'],['Dex','dexterity'],['Int','intelligence']]){
      if(Number.isFinite(a.stats[key])&&a.stats[key]<need[key.toLowerCase()])phrases.add('to '+word)
    }
    const resistance={FireResist:'fire res',ColdResist:'cold res',LightningResist:'lightning res'}
    if(weakest&&a.stats[weakest]<75)phrases.add(resistance[weakest])
    if(!a.items.Boots||a.level<65)phrases.add('movement speed')
    const focus=m.auto?.focus||m.campaign?.focus||m.meta?.focus||m.gems[m.skillGoal]?.focus
    if(focus==='spell')phrases.add('spell damage|cast speed')
    if(focus==='minion')phrases.add('minion')
    if(['attack','melee','projectile'].includes(focus))phrases.add('damage to attacks')
    phrases.add('maximum life')
    const pattern='"'+[...phrases].join('|')+'"'
    return `<details class="lvVendor"><summary>Поиск у торговца · EN</summary>
      <p class="lvFine">Вставь строку в поиск торговца в английской версии игры. Подсветится любое совпадение. Проверь уровень, цену и эффект замены в минмаксе.</p>
      <code id="lvRegex">${esc(pattern)}</code>
      <button type="button" class="btn" id="lvCopyRegex">Скопировать фильтр</button>
      <span class="lvFine" id="lvCopyStatus" role="status"></span></details>`
  }
  function gear(m,stage){
    const {a,target}=m
    const elements={FireResist:'огню',ColdResist:'холоду',LightningResist:'молнии'}
    const weakest=Object.keys(elements).filter(k=>Number.isFinite(a.stats[k])).sort((x,y)=>a.stats[x]-a.stats[y])[0]
    const open=Object.keys(labels).filter(k=>!k.startsWith('Weapon')&&!a.items[k])
    const diffs=target?Object.keys(labels).filter(k=>target.items[k]&&a.items[k]!==target.items[k]):[]
    const goals=target?diffs.map(k=>[labels[k],(a.items[k]||'Пусто')+' → '+target.items[k]]):
      stage.items.map(name=>[name,m.hasItem(name)?'Уже надето':'Нет в активном комплекте'])
    if(stage.rank){
      for(const [key,name] of [['Str','Сила'],['Dex','Ловкость'],['Int','Интеллект']]){
        const deficit=stage.rank[key.toLowerCase()]-a.stats[key]
        if(deficit>0)goals.push([`${name} · +${deficit}`,`Столько не хватает для ${stage.skill} на уровне камня ${stage.rank.rank}. Проверь амулет и кольца.`])
      }
    }
    if(weakest&&a.stats[weakest]<0)goals.push([`Сопротивление ${elements[weakest]} · ${a.stats[weakest]}%`,
      `До нуля не хватает ${-a.stats[weakest]} п. п.${open.length?' Проверь свободный слот «'+labels[open[0]]+'».':''}`])
    if(open.length)goals.push(['Свободные слоты',open.map(k=>labels[k]).join(' · ')])
    if(m.auto){
      if(weakest&&a.stats[weakest]>=0)goals.push([`Сопротивление ${elements[weakest]} · ${a.stats[weakest]}%`,
        'Самое низкое из трёх стихийных сопротивлений. Сравни защиту до и после замены.'])
      const current=a.items['Weapon 1']
      if(current)goals.push([current,`Сравни замену для ${stage.skill} в минмаксе. Сохрани нужные характеристики и сопротивления.`])
    }else if(!target)goals.push(['Проверяй оружие раз в 5–10 уровней',
      `Сейчас — ${a.items['Weapon 1']||'пусто'}. Сравни замену по урону основного умения.`,a.items['Weapon 1']])
    return `<section class="panel lvBlock" id="lvGear" tabindex="-1">
      <h2>${icon('gear')}Экипировка</h2>
      ${target?'<p class="sub">Сравнение слотов по названию, без свойств предметов.</p>':''}
      ${m.meta?.items?.length?`<h3>Базы предметов из гайдов</h3>
        <div class="lvSupports">${[...new Set(m.meta.items)].map(n=>`<span>${gameIcon('item',n,'lvSupportIcon')}${esc(n)}</span>`).join('')}</div>
        <p class="lvFine">Это ориентиры для поиска. Перед заменой сравни свойства конкретного предмета в PoB.</p>`:''}
      ${goals.map(([title,hint,item])=>`<div class="lvItem">${gameIcon('item',item||title,'lvGearArt')}<b>${esc(title)}</b><p>${esc(hint)}</p></div>`).join('')||
        '<p class="sub">По доступным данным явных пробелов в экипировке нет.</p>'}
      ${vendorSearch(m,stage,weakest)}
      <button id="mbOptimize" class="btn" type="button">Сравнить в минмаксе →</button></section>`
  }

  function supportResults(report){
    const format=value=>Number.isFinite(value)?num(+value.toFixed(2)):'—'
    const scenes=report.rows.flatMap(row=>row.scenarios)
    const warnings=[...new Set(scenes.flatMap(s=>s.warnings))]
    const unchecked=scenes.some(s=>s.unchecked?.some(k=>['CombinedDPS','ManaCostPerSecond'].includes(k)))
    const line=(s,i,extra)=>{
      const enemy=i?'Босс':'Обычный враг'
      const delta=extra&&Number.isFinite(s.change)?` (${s.change>0?'+':''}${format(s.change)}%)`:''
      return `<div><span>${enemy} · ${levelText(report.enemyLevels[i])}</span>
        ${s.applied?`<span>${format(s.stats.CombinedDPS)} DPS${delta}</span>
        <span>${format(s.stats.ManaCostPerSecond)} маны/с</span>`:
        '<span class="warm">PoB не подтвердил связку</span>'}</div>`
    }
    return `<p class="lvFine">В каждом варианте проверяем одну новую поддержку. Урон по одной цели (CombinedDPS) не показывает охват группы врагов.</p>
      ${report.rows.map(r=>`<div class="lvTrial"><b>${r.support?'+ '+esc(r.support):esc(report.skill)+' · сейчас'}</b>
        ${r.scenarios.map((s,i)=>line(s,i,r.support)).join('')}</div>`).join('')}
      ${unchecked?'<p class="lvFine">Часть значений получена из PoB без отдельной сверки.</p>':''}
      ${warnings.length?`<details class="lvFine"><summary class="warm">Предупреждения PoB · ${warnings.length}</summary>
        ${window.pobNotices({warnings},labels)}</details>`:''}`
  }
  async function testSupports(button,b){
    const output=button.parentElement.querySelector('[role=status]')
    button.disabled=true
    output.textContent='Сравниваю поддержки в PoB…'
    try{
      const result=await post('compare-supports',{build:b.build,group:b.base.mainGroup,supports:b.adaptive.supports})
      // Changing the stage, profile or import detaches this particular output.
      if(output.isConnected)output.innerHTML=supportResults(result)
    }catch(error){output.textContent=error.message}
    finally{button.disabled=false}
  }
  function stageContext(b,m,i){
    if(!m.stages[i].leveling)return m
    return {...m,kind:'adaptive',meta:null,auto:b.adaptive,gems:{...m.gems,...b.adaptive.gems}}
  }
  function sections(b,m,i){
    m=stageContext(b,m,i)
    const {stage,links,req,checkSkill,action,art}=stepInfo(b,m,i)
    const preview=i!==m.current
    const stageLabel=preview?'Просмотр этапа':'Следующий шаг'
    const note=m.campaign?'Build Atlas · '+esc(stage.range):stage.source?`${textLink(stage.source.source,stage.source.author)} · ${esc(stage.source.author==='madarapoe'?'Акт 2, 16–28 ур.':stage.source.stages.find(s=>s.groups===stage.groups)?.title||'Кампания')}`:
      m.target?'Целевой билд из PoB':m.meta?esc(m.meta.ascendancy)+ascendancyShare(m.meta.ascendancy):
      m.switching?'Требования PoB':m.auto?.metaSupports?.length?'PoB · гайды и RePoE':
      m.auto?.recommended?'PoB · рекомендации RePoE':'Твой активный набор PoB'
    const target=m.target, filled=req.filter(r=>r.ok).length
    const state=target?`${levelText(target.level)} в целевом билде`:`${levelText(m.a.level)} у персонажа`
    const primary=preview?
      `<button class="lvBack" type="button" data-stage="${m.current}">Вернуться к моему этапу</button>`:
      `<button class="lvJump" type="button" data-jump="${action[2]}" aria-label="Подробнее о следующем шаге">${icon('arrow')}</button>`
    return `<div class="lvCallout">${art}<div><div class="eyebrow">${stageLabel}${preview?' · '+esc(stage.range):''}</div>
      <h2>${esc(action[0])}</h2><p>${esc(action[1])}</p></div>${primary}</div>
      <div class="lvGrid"><div class="lvColumn"><section id="lvLinks" class="panel lvBlock" tabindex="-1">
       <div class="lvHeading"><h2>${icon('gem')}Камни и связки</h2><span class="small">${note}</span></div>
       ${linkRows(links,m,!!b.groups)}
       ${m.campaign?`<p class="lvFine">Если поддержка той же серии уже стоит, замени её. Тиры показывают порядок улучшений. Перед сменой проверь доступность камня и число гнёзд.</p>`:''}
       ${m.skillGoal==='Flicker Strike'?'<p class="lvFine">Для дополнительных ударов Flicker Strike расходует заряды энергии (Power Charges).</p>':''}
       ${m.switching?'<p class="lvFine">После перехода выбери это умение основным в PoB и обнови персонажа. Появятся этапы по рангам камня и проверка связки.</p>':
         m.meta?metaNotes(m.meta):`<p class="lvFine">${m.auto?.metaSupports?.length?
          `Из эндгейм-гайдов · ${m.auto.metaSupports.map(esc).join(' · ')}. Проверены типы умений. Проверь гнёзда и эффект в PoB.
           ${(m.auto.metaSources||[]).map(g=>sourceLink(g.url,g.author)).join(' · ')}`:
          m.auto?(m.auto.recommended?
          '✓ Уже установлено · + Поддержка из RePoE. Проверены типы умений. Проверь гнёзда и эффект в PoB.':
          'Показаны связки из PoB. Для этой группы нет проверенной рекомендации по новой поддержке.'):
          (b.groups?'✓ Есть в связке &nbsp; · &nbsp; + Нужно добавить. ':'')+'Совместимость и свободные гнёзда проверь в PoB.'}</p>`}
       ${!preview&&!m.switching&&b.adaptive?.supports?.length&&Number.isInteger(b.base.mainGroup)?`<div class="lvTrials">
         <button type="button" class="btn" id="lvTestSupports">Сравнить поддержки в PoB</button>
         <p class="lvFine">${esc(b.base.skill)} · для примерки нужно одно свободное гнездо. Проверь его доступность в игре.</p>
         <div role="status" aria-live="polite"></div></div>`:''}
      </section>
      <div id="lvTreeSlot"></div></div>
      <div class="lvColumn"><section id="lvReady" class="panel lvBlock" tabindex="-1"><h2>${gameIcon('skill',checkSkill,'lvGuideSkill')||icon('goal')}${stage.rank?esc(checkSkill)+' · '+stage.rank.rank:'Цель · '+esc(checkSkill)}</h2>
        ${req.length?`<div class="lvMeter"><span>${m.meta?'Базовые условия цели':filled===req.length?'Условия выполнены':'Выполнено условий'}</span><b>${filled} из ${req.length}</b></div>
        <progress value="${filled}" max="${req.length}" aria-label="Условия для цели"></progress>
        ${req.map(r=>`<div class="lvRequirement">
        <span class="lvCheck ${r.ok?'yes':''}" aria-hidden="true">${r.ok?icon('done'):'·'}</span>
        <span>${esc(r.label)}<span class="visually-hidden"> · ${r.ok?'Есть':'Нужно'}</span></span>
        <b>${esc(r.value)}</b>${r.ok||!r.hint?'':`<small>${esc(r.hint)}</small>`}</div>`).join('')}
        <p class="lvFine">${stage.rank?'Требования камня по данным PoB. ':m.gems[checkSkill]?.tier?'Минимум для камня тира '+m.gems[checkSkill].tier+'. ':''}${preview?'Сравнение с текущим персонажем.':esc(state)+'.'}</p>`:
        `<p class="sub">${esc(m.a.className)} · ${levelText(esc(m.a.level))}</p>`}
        ${target||!req.length?['Life','EnergyShield','TotalDPS'].map((k,j)=>`<div class="lvItem">${['Здоровье','Энерг. щит','DPS умения'][j]} · ${num(m.a.stats[k]??0)}${target?' → '+num(target.stats[k]??0):''}</div>`).join(''):''}
        ${target?'<p class="lvFine">У каждого билда свои настройки боя и основное умение.</p>':''}
        <button type="button" class="lvRouteLink" data-jump="lvPath" hidden></button>
      </section>
      ${gear(m,stage)}</div></div>
      ${stage.source?`<p class="lvSource">Build Atlas разделяет этапы по требованиям камней и предметов. Связки взяты из гайдов ${[...new Set(m.stages.map(s=>s.source))].map(s=>textLink(s.source,s.author)).join(' и ')}. Дерево построено отдельно по твоему персонажу.</p>`:''}`
  }

  // Fit the suggested path, keeping nearby branches in their PoB positions.
  function treeMap(r){
    if(!r.map?.nodes?.length)return ''
    const points=new Map(r.map.nodes.map(n=>[n.id,n]))
    const path=[r.fromId,...r.path.map(n=>n.id)]
    // A longer plan can branch from several owned nodes. Number steps in
    // spending order but connect them only along real passive-tree edges.
    const edges=r.edges??path.slice(1).map((id,i)=>[path[i],id])
    const route=[...new Set([...path,...edges.flat()])].map(id=>points.get(id))
    if(!edges.length||route.some(n=>!n))return ''
    const bounds=key=>{
      const values=route.map(p=>p[key]),lo=Math.min(...values),hi=Math.max(...values)
      return {mid:(hi+lo)/2,size:hi-lo}
    }
    const x=bounds('x'), y=bounds('y')
    const width=r.compact?340:560
    const scale=Math.min((width-92)/x.size,160/y.size,r.compact ? .65 : .33)
    if(!Number.isFinite(scale))return ''
    const pos=p=>[width/2+(p.x-x.mid)*scale,120+(p.y-y.mid)*scale]
    const line=(i,j)=>{
      const [x1,y1]=pos(points.get(i)),[x2,y2]=pos(points.get(j))
      return `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" class="${points.get(i).owned&&points.get(j).owned?'owned':''}"/>`
    }
    const marks=r.map.nodes.filter(n=>!route.includes(n)).concat(route)
    const gap=Math.min(...edges.map(([i,j])=>{
      const a=points.get(i),b=points.get(j)
      return Math.hypot(a.x-b.x,a.y-b.y)*scale
    }))
    const size=Math.max(7,Math.min(15,gap*.39))
    return `<div class="lvMap"><svg role="img" aria-label="Маршрут от ${esc(r.fromName)} до ${esc(r.goal)}" viewBox="0 0 ${width} 240">
      ${r.map.edges.map(pair=>line(...pair)).join('')}
      ${edges.map(pair=>`<polyline points="${pair.map(id=>pos(points.get(id)).join(',')).join(' ')}"/>`).join('')}
      ${marks.map(n=>{
        const k=path.indexOf(n.id),[cx,cy]=pos(n)
        const state=k>0?'future':n.owned?'owned':''
        return `<g class="${state}" transform="translate(${cx} ${cy})"><title>${esc(n.name)} · ${esc(n.stats.join(' · '))}</title>
          ${k===path.length-1||k===0?`<circle class="halo" r="${size+5}"/>`:''}
          <circle r="${k>=0?size:n.notable?8:5}"/>
          ${k>=0?`<text y=".34em" font-size="${size*1.1}">${k?(r.numbers?.get(n.id)??k):'✓'}</text>`:''}</g>`
      }).join('')}
      </svg><div class="lvLegend"><span class="add">● Взято</span><span class="warm">● По порядку</span></div></div>`
  }

  window.passiveStepMap=treeMap

  function showShortcut(m){
    m.advisor?.showRoute()
    const shortcut=document.querySelector('#lvReady .lvRouteLink')
    const route=m.planned||m.route
    if(!shortcut)return
    shortcut.hidden=!route?.path.length
    if(!shortcut.hidden){
      const title=route.provisional?'Предварительно':m.autoPath&&!m.planned?'Временный путь':'Пассивки'
      const gain=Number.isFinite(route.combined)?' · '+(route.combined>0?'+':'')+num(route.combined)+'%':''
      shortcut.innerHTML=`${icon('tree')}<span>${title} · ${esc(route.goal)} · ${route.points??route.path.length} очк.${gain}</span>${icon('arrow')}`
    }
  }

  function pathPanel(root,b,m,tree){
    let focus=(!m.unavailable&&b.destination?.focus)||m.gems[m.skillGoal]?.focus||m.meta?.focus||m.auto?.focus||m.campaign?.focus||(!m.auto&&!m.target?'melee':b.adaptive?.focus||'defense')
    root.className='panel lvBlock'
    root.id='lvPath'
    root.tabIndex=-1
    root.innerHTML=`<div class="lvHeading"><h2>${icon('tree')}Пассивки</h2>
      ${m.target?'<span class="small">По целевому дереву</span>':`<select id="lvFocus" aria-label="Приоритет для пассивок">
      ${Object.entries(focuses).map(([v,name])=>`<option value="${v}" ${focus===v?'selected':''}>${name}</option>`).join('')}</select>`}</div>
      <div id="lvRoute" role="status"></div>
      <details id="lvCompare"><summary>Проверить прирост урона за одно очко</summary>${tree}</details>`
    const panel=root.querySelector('#lvRoute'), picker=root.querySelector('#lvFocus')
    const resetPlan=window.renderPassivePlanner?.(panel,b,m,()=>focus,passiveIcon,(route,report,note)=>{
      m.planned=route
      m.report=report
      m.planNote=note
      showShortcut(m)
    })
    let request=0
    async function update(){
      const seq=++request
      m.route=null
      showShortcut(m)
      panel.textContent='Строю путь по дереву…'
      try{
        const r=await post('passive-route',{build:b.build,focus,target:m.target?.build})
        if(seq!==request||!panel.isConnected)return
        m.route=r
        showShortcut(m)
        panel.innerHTML=r.path.length?
          `<p class="sub">От ${esc(r.fromName)} до <strong>${esc(r.goal)}</strong> · ${r.path.length} очк.</p>
           ${treeMap(r)}
           <ol class="lvNodes">${r.path.map((n,k)=>`<li><span>${k+1}</span>${passiveIcon(n,m.a.className)}<div>
             <a href="${go(n.graphId)}">${esc(n.name)} ↗</a>
             <p>${n.stats.map(esc).join(' · ')}</p></div></li>`).join('')}</ol>
           <p class="lvFine">${esc(r.reason)} <a class="link" href="#campaign">Проверить очки кампании →</a></p>`:
          `<p class="sub">${esc(r.reason)}</p>`
      }catch(error){if(seq===request){panel.textContent='Путь недоступен. '+error.message;m.advisor?.showRoute()}}
    }
    if(picker)picker.onchange=()=>{
      focus=picker.value
      // Changing a priority alone must not pin an inferred endgame goal.
      b.destination={...(!m.unavailable&&b.destination),focus}
      resetPlan?.()
      window.savePersonalBuild()
      update()
    }
    update()
  }

  function skillOptions(m,query){
    const catalogue=data.skillGoals
    const term=query.trim().toLowerCase().replace(/\s+/g,' ')
    const names=term?Object.keys(catalogue).filter(name=>
      name.toLowerCase().includes(term)||catalogue[name].aliases?.some(s=>s.toLowerCase().includes(term))):
      [...new Set([m.skillGoal,'Flicker Strike'])].filter(name=>name&&Object.hasOwn(catalogue,name))
    return names.map(name=>{
      const {level,setup,aliases}=catalogue[name], selected=name===m.skillGoal
      const alias=aliases&&document.documentElement.lang==='ru'?' · '+esc(aliases[0]):''
      return `<button type="button" class="lvOption" data-plan="skill" data-skill="${esc(name)}" aria-pressed="${selected}">
        ${gameIcon('skill',name,'lvGuideSkill')}<span><b>${esc(name)}${alias}</b>
        <small>${levelText(Math.max(1,level))}${setup?' · '+esc(setup):''}</small></span>
        ${icon(selected?'done':'arrow')}</button>`
    }).join('')||(term?'<p class="lvFine">Камень не найден. Проверь английское название умения.</p>':'')
  }

  function goalDialog(m){
    return `<dialog class="desktop-dialog" id="lvGoal" aria-labelledby="lvGoalTitle">
      <div class="files-title"><h2 id="lvGoalTitle">Выбери цель прокачки</h2>
        <button type="button" class="desktop-close" aria-label="Закрыть" data-close>×</button></div>
      ${data.skillGoals?`<label for="lvSkillSearch">Цель по умению</label>
        <input id="lvSkillSearch" type="search" autocomplete="off" spellcheck="false"
          placeholder="Название умения, например Фликер или Spark" aria-controls="lvSkillOptions">
        <div class="lvMetaOptions" id="lvSkillOptions" role="group" aria-label="Активные камни">${skillOptions(m,'')}</div>
        <h3>Прокачка · ${esc(m.a.className)}</h3>`:''}
      ${m.plans.map(p=>`<button type="button" class="lvOption" data-plan="${p.id}" aria-pressed="${p.id===m.kind}">
        <span><b>${esc(p.title)}</b><small>${esc(p.info)}</small></span>${icon(p.id===m.kind?'done':'arrow')}</button>`).join('')}
      ${m.goals.length?`<h3 id="lvMetaTitle">Эндгейм по гайдам</h3>
        <div class="lvMetaOptions" role="group" aria-labelledby="lvMetaTitle">
        ${m.goals.map(g=>`<button type="button" class="lvOption" data-plan="meta"
          data-ascendancy="${esc(g.ascendancy)}" data-skill="${esc(g.skill)}" aria-pressed="${g===m.meta}">
          ${gameIcon('skill',g.skill,'lvGuideSkill')}<span><b>${esc(g.skill)}</b>
          <small>${esc(g.ascendancy)}${ascendancyShare(g.ascendancy)} · Сборки · ${num(g.count)}</small></span>
          ${icon(g===m.meta?'done':'arrow')}</button>`).join('')}
        </div>${ladderCredit()}`:''}
      <form id="lvForm">
        <h3>Свой целевой билд из PoB 2</h3>
        <p class="sub">Выбери XML или вставь код экспорта для ${esc(m.a.className)}. Текущий персонаж останется на месте.</p>
        <input type="file" id="lvFile" accept=".xml" aria-label="Файл целевого билда">
        <textarea id="lvCode" rows="2" placeholder="Код PoB 2 или XML" aria-label="Код целевого билда" spellcheck="false"></textarea>
        <p role="status" id="lvFeedback"></p>
        <button type="submit" class="btn main">Сделать целью</button>
      </form></dialog>`
  }

  const browsing=new WeakMap()
  window.renderLeveling=(root,b,ui)=>{
    const m=model(b), {a,current,stages}=m
    const nick=window.characterSnapshot()?.source.name
    let index=browsing.get(b)==='destination'&&m.meta?stages.length-1:
      stages[browsing.get(b)]?browsing.get(b):current
    const title=b.demo?'Пример · '+a.className:nick?nick+' · '+a.className:a.className
    root.innerHTML=`<section class="lvHero">
      ${portrait(a)}
      <div class="eyebrow">${esc(title)} · Динамический билд</div>
      <h1>${esc(m.title)}</h1>
      <h2>${m.auto?.primary?'План по основному умению':esc(a.skill)} · ${levelText(esc(a.level))}</h2>
      ${m.campaign?`<p class="lvFine">План Build Atlas · ${esc(campaignNotes[a.className])}</p>`:''}
      ${m.unavailable?'<p class="warm">Выбранная цель больше недоступна для этого персонажа. Показан план по текущему умению.</p>':''}
      <div id="mbProgress" hidden></div>
      <div class="flex">
        ${b.demo&&data.exampleClasses?`<select id="lvClass" aria-label="Класс для примера">${data.exampleClasses.map(name=>
          `<option ${a.className===name?'selected':''}>${esc(name)}</option>`).join('')}</select>`:''}
        <button type="button" class="btn" id="lvChoose">${icon('goal')}Сменить цель</button>
        ${ui.restore?'<button type="button" class="btn" id="mbRestore">Вернуться к моему билду</button>':
          `<button type="button" class="lvPlain" id="lvManage">${icon('change')}${b.demo?'Импортировать героя':'Обновить персонажа'}</button>`}
      </div>
    </section>
    ${data.advisor?'<section id="lvAdvice" aria-label="Советы по текущему билду"></section>':''}
    ${m.meta&&stages.length>1?`<p class="lvFine">Первые этапы показывают рост текущего умения ${esc(b.adaptive.primary)}. В «Эндгейме» собраны ориентиры из гайдов для ${esc(m.meta.skill)}.</p>`:''}
    ${stages.length>1?`<div class="lvStages" role="group" aria-label="Этапы прокачки">
      ${stages.map((s,k)=>`<button type="button" data-stage="${k}" ${k===current?'aria-current="step"':''}>
        <span class="lvStop">${k+1}</span><span class="lvLabel">
          <small>${esc(s.range)}${k===current?'<em>Сейчас</em>':''}</small><b>${esc(s.label)}</b>
        </span></button>`).join('')}</div>`:''}
    <div id="lvStageView"></div>${goalDialog(m)}`
    const get=id=>root.querySelector('#'+id)
    if(get('lvAdvice'))m.advisor=window.renderAdvisor(get('lvAdvice'),b,m,{icon,labels,swords,passiveIcon})
    if(get('lvClass'))get('lvClass').onchange=e=>ui.preview(e.target.value)
    const dialog=get('lvGoal')
    const search=get('lvSkillSearch')
    if(search){
      const results=get('lvSkillOptions')
      search.oninput=()=>{
        results.innerHTML=skillOptions(m,search.value)
        results.scrollTop=0
      }
      search.onkeydown=e=>{
        if(e.key==='Enter'&&!e.isComposing&&search.value.trim()&&results.childElementCount===1)
          results.querySelector('button')?.click()
      }
    }
    const stageView=get('lvStageView')
    function show(i){
      index=i
      const path=get('lvPath'), optimize=get('mbOptimize')
      stageView.innerHTML=sections(b,m,i)
      showShortcut(m)
      if(path)get('lvTreeSlot').replaceWith(path)
      else pathPanel(get('lvTreeSlot'),b,m,ui.tree)
      if(optimize)get('mbOptimize').replaceWith(optimize)
      for(const button of root.querySelectorAll('.lvStages button')){
        button.setAttribute('aria-pressed',String(+button.dataset.stage===i))
      }
    }
    show(index)
    root.onclick=e=>{
      const btn=e.target.closest('button')
      if(!btn)return
      if(btn.id==='lvTestSupports')return testSupports(btn,b)
      if(btn.id==='lvCopyRegex'){
        const code=get('lvRegex'),status=get('lvCopyStatus')
        const select=()=>{
          if(!code.isConnected)return
          window.getSelection().selectAllChildren(code)
          status.textContent='Строка выделена. Нажми Ctrl+C'
        }
        try{
          navigator.clipboard.writeText(code.textContent).then(()=>{status.textContent='Скопировано'},select)
        }catch{select()}
        return
      }
      if(btn.id==='lvChoose'){
        if(search?.value){search.value='';search.oninput()}
        dialog.showModal()
        dialog.scrollTop=0
      }
      if(btn.id==='lvManage')ui.manage()
      if(btn.hasAttribute('data-close'))dialog.close()
      if(btn.dataset.plan){
        let destination={id:btn.dataset.plan}
        if(destination.id==='skill')destination.skill=btn.dataset.skill
        if(destination.id==='meta'){
          const goal=metaGoals(a).find(g=>sameGoal(g,btn.dataset))
          if(!goal){
            note.textContent='Каталог обновился. Открой выбор цели заново.'
            return
          }
          const {ascendancy,skill,focus}=goal
          destination={id:'meta',ascendancy,skill,focus}
        }
        dialog.close()
        browsing.delete(b)
        if(destination.id==='meta')browsing.set(b,'destination')
        ui.choose(destination)
      }
      if(btn.dataset.stage!==undefined){
        const back=btn.classList.contains('lvBack')
        const step=Number(btn.dataset.stage)
        browsing.set(b,step)
        show(step)
        if(back)root.querySelector('.lvStages [aria-current]').focus()
      }
      if(btn.dataset.jump){
        const node=document.getElementById(btn.dataset.jump)
        if(node.tagName==='BUTTON')return node.click()
        if(node.tagName==='DETAILS')node.open=true
        if(node.id==='lvLinks'){
          const {links}=stepInfo(b,stageContext(b,m,index),index)
          const gap=links.findIndex(l=>!l.blocked&&l.missing.length)
          const row=node.querySelector(`[data-group="${gap}"]`)
          if(row)row.open=true
        }
        node.scrollIntoView({block:'start'})
        node.focus({preventScroll:true})
      }
    }
    const form=get('lvForm'), code=get('lvCode'), file=get('lvFile'), note=get('lvFeedback')
    file.onchange=()=>{if(file.files.length)code.value=''}
    code.oninput=()=>{if(code.value)file.value=''}
    form.onsubmit=async e=>{
      e.preventDefault()
      const chosen=file.files[0]
      const controls=dialog.querySelectorAll('input,textarea,button:not([data-close])')
      for(const c of controls)c.disabled=true
      note.textContent='Проверяю цель в PoB…'
      note.className='sub'
      const token={}
      dialog.onclose=()=>{token.closed=true}
      try{
        if(chosen?.size>2*1024*1024)throw new Error('Для XML лимит 2 МиБ.')
        const build=chosen?await chosen.text():code.value.trim()
        if(!build)throw new Error('Выбери файл или вставь код цели.')
        const {before,links,cleanBuild,gems}=await post('calculate',{build,persist:true,destination:true})
        if(!dialog.isConnected||!dialog.open||token.closed)return
        if(!cleanBuild||before.className!==a.className)throw new Error('Нужен целевой билд того же класса — '+a.className+'.')
        if(a.ascendancy&&before.ascendancy&&before.ascendancy!==a.ascendancy)
          throw new Error('Восхождения различаются. Выбери цель для '+a.ascendancy+'.')
        if(!links)throw new Error('В цели не удалось прочитать группы камней. Проверь набор PoB.')
        const {level,ascendancy,skill,items,stats}=before
        dialog.close()
        browsing.delete(b)
        await ui.choose({id:'own',target:{level,ascendancy,skill,items,stats,groups:links,build:cleanBuild,gems}})
      }catch(error){note.className='remove';note.textContent=error.message}
      finally{for(const c of controls)c.disabled=false}
    }
  }
})()
