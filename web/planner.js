// Plans are specific to one accepted character snapshot and one destination.
// Retain the checked plan with that snapshot. A new import needs a new PoB run.
'use strict';
(() => {
  const cache=new WeakMap()
  const key='build-atlas:planner:1'
  let busy=false,autoRunning=false
  window.plannerBusy=()=>busy
  let pollTimer,requesting=false
  const timestamp=t=>new Date(t*1000).toLocaleString('ru-RU',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'})
  window.drawBuildMeta=()=>{
    const box=document.getElementById('mbMeta'),m=data?.passiveMeta
    if(!box||!m)return
    const open=box.querySelector('details')?.open
    box.hidden=false
    box.innerHTML=`<details ${open?'open':''}><summary>Мета · Сборки ${num(m.count)} · Цели ${num(m.goals.length)}
      <span>${m.running?'Идёт проверка…':m.status==='offline'?'Локальная копия':m.automatic?'Автообновление включено':'Вручную'}</span></summary>
      <div class="metaTools">
        <label><input class="tick" type="checkbox" ${m.automatic?'checked':''}> Проверять каждые 6 часов, пока открыто приложение</label>
        <button type="button" class="btn" ${m.running?'disabled':''}>Обновить мету</button>
      </div>
      <p role="status">${m.running?`Проверено деревьев · ${num(m.received)}`:
        m.status==='offline'?'Источники недоступны. Сохранены предыдущие данные.':
        m.status==='partial'?'Часть источников недоступна. Сохранены их последние данные.':
        m.checkedAt?`Последняя проверка · ${timestamp(m.checkedAt)}`:`Встроенная выборка · ${esc(m.date)}`}</p>
      <p>Проверяем публичные гайды и популярность восхождений. Персонаж и файлы PoB остаются на компьютере.</p>
      ${m.ladder?`<p>${citation({source:m.ladder.publisher,url:m.ladder.url})} · ${esc(m.ladder.date)} · ${num(m.ladder.sample)} персонажей лиги</p>`:''}
      <p>В «Сменить цель» доступны подходящие билды твоего класса. В выборку входят проверенные деревья уровней 80–100.</p>
    </details>`
    box.querySelector('input').onchange=e=>syncMeta({action:'configure',automatic:e.target.checked})
    box.querySelector('button').onclick=()=>syncMeta({action:'refresh'})
  }
  async function syncMeta(action){
    if(requesting){
      if(action)setTimeout(()=>syncMeta(action),500)
      return
    }
    clearTimeout(pollTimer)
    requesting=true
    let delay=data.passiveMeta.automatic&&!data.passiveMeta.checkedAt?12000:45000
    try{
      const prior=data.passiveMeta
      if(document.hidden&&!action)return
      const response=action?await post('passive-meta',action):await api('passive-meta',{revision:prior.revision})
      const next={...prior,...response}
      if(next.running)delay=3000
      if(await window.useBuildMeta(next)){
        window.drawBuildMeta()
        if(action?.action==='refresh'&&!next.running)toast('Повтори через минуту')
        if(prior.revision!==next.revision)toast('Мета обновлена. Рекомендации пересчитаны.')
      }else delay=3000
    }catch{
      if(action)toast('Не удалось обновить мету. Проверь локальный сервер.')
      window.drawBuildMeta()
    }finally{
      requesting=false
      pollTimer=setTimeout(()=>syncMeta(),delay)
    }
  }
  window.startBuildMeta=()=>{
    if(!data.passiveMeta)return
    syncMeta()
    document.addEventListener('visibilitychange',()=>{if(!document.hidden)syncMeta()})
  }

  function settings(){
    let s
    try{s=JSON.parse(localStorage.getItem(key))}catch{}
    return {points:[2,3,4,5,6].includes(s?.points)?s.points:5,
      refund:s?.refund!==false,attribute:s?.attribute!==false}
  }

  // PoB keeps disabled groups in the index, but moves removed groups to a
  // separate collection. The compact gem list on the character card omits both.
  const skillCache=new WeakMap()
  function skillGroups(b){
    if(skillCache.has(b))return skillCache.get(b)
    const root=new DOMParser().parseFromString(b.build,'application/xml').documentElement
    const children=(parent,tag)=>Array.from(parent?.children||[]).filter(n=>n.tagName===tag)
    function active(section,tag){
      const parent=children(root,section)[0], sets=children(parent,tag)
      const id=parent?.getAttribute('active'+tag)||'1'
      return sets.length?sets.find(n=>n.getAttribute('id')===id):parent
    }
    const weapon=Number(active('Items','ItemSet')?.getAttribute('weaponSet')||b.base.weaponSet||1)
    const included=n=>n.getAttribute('removed')!=='true'
    const groups=[]
    children(active('Skills','SkillSet'),'Skill').filter(included).forEach((group,i)=>{
      const read=k=>group.getAttribute(k)
      if(read('source')||read('active')!=='true'&&read('enabled')!=='true')return
      const sets=['set1','set2'].map(k=>(read(k)??'true')==='true')
      sets.push(read('set3')===null?sets.every(Boolean):read('set3')==='true')
      if(sets.some(Boolean)&&!sets[weapon-1])return
      const gem=children(group,'Gem')[0]
      const name=gem?.getAttribute('nameSpec')?.trim()
      if(!name||name.length>120||(gem.getAttribute('enabled')??'true')!=='true'||
          gem.getAttribute('gemId')?.includes('/SupportGem')||gem.getAttribute('skillId')?.startsWith('Support'))return
      groups.push({group:i+1,name})
    })
    skillCache.set(b,groups)
    return groups
  }
  function selection(b){
    const groups=skillGroups(b), prior=b.passiveRoles
    const find=(name,index)=>{
      const matches=groups.filter(g=>g.name===name)
      return matches.length===1?matches[0]:matches.find(g=>g.group===index)
    }
    const mode=prior?.mode||'auto', auto=b.adaptive?.roles
    function choose(role){
      if(mode==='pair'&&prior[role])return find(prior[role].name,prior[role].group)
      return groups.find(g=>g.group===auto?.[role])
    }
    let clear=choose('clear'), boss=choose('boss')
    const pair=mode!=='single'&&!!clear&&!!boss&&clear!==boss
    const unavailable=mode==='pair'&&!pair
    clear??=groups.find(g=>g.group===b.base.mainGroup&&g!==boss)||groups.find(g=>g!==boss)
    if(!boss||boss===clear)boss=groups.find(g=>g!==clear)
    const weight=mode==='pair'?prior.bossWeight:auto?.bossWeight
    const bossWeight=[25,50,75].includes(weight)?weight:50
    return {groups,clear,boss,pair,bossWeight,unavailable,mode:unavailable?'single':mode}
  }
  function roleRequest(b){
    const {pair,clear,boss,bossWeight}=selection(b)
    return pair?{clear:clear.group,boss:boss.group,bossWeight}:undefined
  }
  function roleGoal(b,m){
    if(m.kind!=='adaptive')return
    const {mode,pair,clear,boss}=selection(b)
    if(!pair)return
    const name=b.destination?.id==='adaptive'?b.adaptive?.primary:mode==='auto'?b.adaptive?.roles?.goal:undefined
    if(name===clear.name||name===boss.name)return name
  }
  function roleFields(b,m){
    const {groups,clear,boss,pair,bossWeight,unavailable,mode}=selection(b)
    const goal=m.target?.skill||m.meta?.skill||(m.auto?roleGoal(b,m):m.stages.at(-1)?.skill)
    const options=chosen=>groups.map(g=>`<option value="${g.group}" ${g===chosen?'selected':''}>№${g.group} · ${esc(g.name)}</option>`).join('')
    return `<div class="planRoleFields">
      <label>Умения в PoB<select id="lvRoleMode">
        <option value="auto" ${mode==='auto'?'selected':''}>Автобилд</option>
        <option value="single" ${mode==='single'?'selected':''}>Основное · ${esc(b.base.skill)}</option>
        <option value="pair" ${mode==='pair'?'selected':''} ${groups.length<2?'disabled':''}>Две роли вручную</option>
      </select></label>
      ${mode==='pair'?`<label>Зачистка · обычный враг<select id="lvRoleClear">${options(clear)}</select></label>
        <label>Босс<select id="lvRoleBoss">${options(boss)}</select></label>
        <label>Вес босса<select id="lvBossWeight">${[25,50,75].map(w=>`<option value="${w}" ${bossWeight===w?'selected':''}>${w}%</option>`).join('')}</select></label>`:''}
      ${mode==='auto'&&pair?`<div class="planAuto"><b>Цель · ${esc(goal||boss.name)}</b>
        <div>Зачистка · ${esc(clear.name)} · ${100-bossWeight}% <span>Босс · ${esc(boss.name)} · ${bossWeight}%</span></div></div>`:''}
      </div>
      ${unavailable?'<p class="warm">Сохранённая пара умений недоступна. Выбрано основное умение.</p>':''}
      ${pair?`<p class="small">${mode==='pair'?`Вес зачистки · ${100-bossWeight}%. `:''}Приоритет помогает отобрать пути к цели. PoB проверяет оба умения на каждом шаге. Короткий путь без PoB общий для двух ролей.</p>`:
        mode==='auto'?`<p class="small">Расчёт по основному умению · ${esc(b.base.skill)}.</p>`:''}`
  }
  function changeRoles(b,field){
    const current=selection(b)
    const next={mode:current.mode,clear:current.clear,boss:current.boss,bossWeight:current.bossWeight}
    if(field.id==='lvRoleMode')next.mode=field.value
    else if(field.id==='lvBossWeight')next.bossWeight=Number(field.value)
    else{
      const role=field.id==='lvRoleClear'?'clear':'boss', other=role==='clear'?'boss':'clear'
      const chosen=current.groups.find(g=>g.group===Number(field.value))
      if(chosen===next[other])next[other]=next[role]
      next[role]=chosen
    }
    b.passiveRoles=next
    window.savePersonalBuild()
    window.resetPassiveComparison(b,field.id)
  }
  function checkRoles(r,expected){
    if(!r.roles&&r.tested===0&&r.reasons?.length)return
    if(!expected&&!r.roles?.length)return
    if(!expected||r.roles?.length!==2||r.roles.some((v,i)=>{
      const key=i?'boss':'clear'
      return v.role!==key||v.group!==expected[key]||v.enemy!==(i?'Boss':'None')||
        v.weight!==(i?expected.bossWeight:100-expected.bossWeight)/100||!Number.isFinite(v.dps)||!v.skill
    }))throw new Error('В расчёте PoB изменились роли или группы умений. Проверь выбор и повтори расчёт.')
  }
  const roleNames=['Зачистка','Босс']
  const percent=v=>`<b class="${v>0?'add':v<0?'remove':''}">${v>0?'+':''}${num(v)}%</b>`
  function gains(roles,row){
    if(!roles?.length)return ''
    const combined=row.combined??row.score
    if(!Number.isFinite(combined)||row.gains?.length!==2||!row.gains.every(Number.isFinite))
      throw new Error('PoB не вернул прирост урона для обеих ролей.')
    return `<div class="planGains">${roles.map(({skill,dps,weight},i)=>{
      const gain=row.gains[i], after=row.scenarios?.[i]?.stats?.TotalDPS??dps*(1+gain/100)
      return `<div><small>${roleNames[i]} · ${esc(skill)} · ${num(weight*100)}%</small>
        ${num(dps)} → ${num(after)} DPS · ${percent(gain)}</div>`
    }).join('')}<div><small>С учётом весов</small>${percent(combined)}</div></div>`
  }
  const provisional=r=>r.provisional?
    '<div class="planProvisional"><b>Предварительный прогноз</b>Сохранились предупреждения исходного импорта PoB. Проверь их перед распределением очков.</div>':''
  window.passiveRoles={request:roleRequest,check:checkRoles,gains,provisional,selection,automatic:()=>autoRunning}

  const metrics={TotalDPS:'DPS',Life:'Здоровье',EnergyShield:'Энерг. щит',TotalEHP:'EHP',
    Str:'Сила',Dex:'Ловкость',Int:'Интеллект',
    LightningResist:'Молния',ColdResist:'Холод',FireResist:'Огонь',ChaosResist:'Хаос',ManaCost:'Расход маны',
    ReqStr:'Требуется силы',ReqDex:'Требуется ловкости',ReqInt:'Требуется интеллекта',
    ManaRegen:'Мана/с',HitChance:'Шанс попадания',EffectiveMovementSpeedMod:'Скорость бега ×'}
  const attributes={Strength:'Сила',Dexterity:'Ловкость',Intelligence:'Интеллект'}
  const attr=name=>esc(attributes[name]||name)
  const citation=s=>/^https:\/\//i.test(s.url)?textLink(s.url,s.source):esc(s.source)
  function changes(delta,roles){
    const values=Object.entries(metrics).filter(([k])=>(!roles?.length||k!=='TotalDPS')&&Number.isFinite(delta?.[k])&&Math.abs(delta[k])>=.001)
    if(!values.length&&roles?.length)return ''
    if(!values.length)return '<span>Без изменений по этим показателям</span>'
    return values.map(([k,label])=>{
      const d=delta[k]
      const gain=k.startsWith('Req')||k==='ManaCost'?d<0:d>0
      return `<span>${label} <b class="${gain?'add':'remove'}">${d>0?'+':''}${num(d)}${k.endsWith('Resist')?'%':''}</b></span>`
    }).join('')
  }

  function gem(req,base,delta){
    if(!req)return ''
    const values=['Str','Dex','Int'].map(k=>{
      const need=req[k.toLowerCase()]
      if(!need)return ''
      const after=base[k]+(delta[k]||0)
      return `<span class="${after<need?'warm':''}">${metrics[k]} ${Number.isFinite(after)?num(after):'?'}/${num(need)}</span>`
    })
    return `<p class="planGem">Камень ${esc(req.skill)} · ранг ${esc(req.rank)} · ${levelText(esc(req.level))}
      <span class="planStats">${values.join('')}</span></p>`
  }

  // Fit each disconnected branch separately so a remote cluster cannot
  // shrink a pair of neighbouring steps into the same marker.
  function branchMaps(p,numbers=new Map()){
    if(!p.edges?.length)return window.passiveStepMap(p)
    const roots=new Map(),parts=new Map()
    p.edges.forEach(([parent,id],i)=>{
      const start=roots.get(parent)??parent
      roots.set(id,start)
      if(!numbers.has(id))numbers.set(id,i+1)
      if(!parts.has(start))parts.set(start,[])
      parts.get(start).push([parent,id])
    })
    if(parts.size===1)return window.passiveStepMap({...p,numbers})
    return `<div class="planMaps">${[...parts].map(([fromId,edges])=>{
      const start=p.map.nodes.find(n=>n.id===fromId)
      const path=p.path.filter(n=>roots.get(n.id)===fromId)
      const fromName=start.name,goal=path.at(-1).name
      const map=window.passiveStepMap({...p,fromId,fromName,goal,edges,path,numbers,compact:true})
      return `<div><b>${esc(fromName)} → ${esc(goal)}</b>${map}</div>`
    }).join('')}</div>`
  }

  function stageMaps(p,actions){
    const stepIds=new Set(actions.filter(a=>a.op==='add').map(a=>a.id))
    const edges=p.edges.filter(([,id])=>stepIds.has(id))
    if(!edges.length)return ''
    const numbers=new Map(p.path.map((n,i)=>[n.id,i+1]))
    const fromId=edges[0][0]
    const path=p.path.filter(n=>stepIds.has(n.id))
    const earlier=new Set(p.path.slice(0,numbers.get(path[0].id)-1).map(n=>n.id))
    const nodes=p.map.nodes.map(n=>earlier.has(n.id)?{...n,owned:true}:n)
    const fromName=nodes.find(n=>n.id===fromId).name
    return branchMaps({...p,fromId,fromName,edges,path,goal:path.at(-1).name,map:{...p.map,nodes},compact:true},numbers)
  }
  window.passiveStageMaps=stageMaps

  function action(a,asc,number,passiveIcon,parent,roles){
    const name=a.graphId?`<a href="${go(a.graphId)}">${esc(a.name)} ↗</a>`:esc(a.name)
    const add=a.op==='add'
    const title=add?`Взять ${name}${a.attr?' · '+attr(a.attr):''}`:
      a.op==='refund'?`Вернуть очко · ${name}`:`Сменить атрибут · ${attr(a.previous)} → ${attr(a.attr)}`
    return `<li><span>${add?number:a.op==='refund'?'−':'↔'}</span>${passiveIcon(a)}
      <div>${asc&&(a.spent%2===1||number===1)?`<small class="planTrial">Восхождение · ${a.spent}${a.spent%2===1?'–'+(a.spent+1):''} очк.</small>`:''}
        ${!asc&&parent?`<small class="planTrial">${esc(parent.name)} · №${parent.id} → №${a.id}</small>`:''}
        <b>${title}</b> ${window.passivePurpose?.(a)||''}
        ${a.op==='attribute'?`<p>${name} · №${esc(a.id)}</p>`:''}
        ${a.stats?.length?`<p>${a.stats.map(esc).join(' · ')}</p>`:''}
        ${gains(roles,a)}
        <div class="planStats">${changes(a.delta,roles)}</div>
      </div></li>`
  }

  function route(p,r,asc,passiveIcon){
    let n=0
    const edits=p.actions.some(a=>a.op!=='add')
    const first=p.actions[0]
    const branchFrom=id=>{
      const edge=p.edges?.find(e=>e[1]===id)
      return edge&&p.map.nodes.find(node=>node.owned&&node.id===edge[0])
    }
    const steps=p.actions.map(a=>action(a,asc,a.op==='add'?++n:null,passiveIcon,branchFrom(a.id),r.roles))
    const chunks=[]
    if(r.interval){
      for(let i=0;i<steps.length;i+=r.interval){
        const end=Math.min(i+r.interval,steps.length)
        const last=p.actions[end-1]
        chunks.push(`<details class="planChunk" ${i?'':'open'}>
          <summary>Шаги ${i+1}–${end} · ${esc(last.attr?attributes[last.attr]:last.name)}</summary>
          ${stageMaps(p,p.actions.slice(i,end))}
          <ol class="lvNodes">${steps.slice(i,end).join('')}</ol></details>`)
      }
    }
    return `<div class="planRoute">
      <h3>${p.ascendancy?esc(p.ascendancy)+' · ':''}Первое очко · ${first.attr?attr(first.attr):esc(first.name)}</h3>
      <p>Путь до ${esc(p.goal)} · ${num(p.points)} очк.${p.path.length>p.points?` · с возвратом очка, всего узлов ${p.path.length}`:''}</p>
      ${p.reference?`<p>${esc(p.reference)}</p>`:''}
      ${p.matches>0?`<p>${r.source==='target'?'Новых узлов из цели':'Новых узлов из гайдов'} · ${num(p.matches)} / ${p.path.length}</p>`:''}
      ${p.extra>0?`<p class="add">Дополнительные очки общего дерева · +${num(p.extra)}</p>`:''}
      ${asc&&Number.isFinite(p.popularity)?`<p>Доля восхождения в выборке лиги · ${num(p.popularity)}%</p>`:''}
      ${p.remaining>0?`<p class="warm">Дальше до ${esc(p.destination)} ещё ${num(p.remaining)} очк.</p>`:''}
      ${gains(r.roles,p)}
      <div class="planStats planTotal">${changes(p.delta,r.roles)}</div>
      ${(r.roleRequirements||[r.requirement]).map(req=>gem(req,r.base,p.delta)).join('')}
      ${edits?'<p class="warm">Сначала проверь стоимость изменений в игре. Расход золота не учтён.</p>':''}
      ${!chunks.length&&p.path?.length?branchMaps(p):''}
      <p>От ${esc(p.fromName)} · На каждом шаге показана разница с текущим билдом.</p>
      ${chunks.length?chunks.join(''):`<ol class="lvNodes">${steps.join('')}</ol>`}
    </div>`
  }

  function source(r,asc){
    const {meta,league}=r
    const reason=r.source==='target'?
      (asc?'Приоритет у восхождения из твоей цели.':'Приоритет у общих узлов целевого дерева PoB. Ключевые пассивки, самоцветы и наборы оружия исключены.'):
      r.source==='guides'?'Приоритет у путей из выборки гайдов. Частоты относятся только к этим гайдам.':
      'Ориентир — выбранный приоритет и умение. Подходящей выборки гайдов нет.'
    const info=meta&&[meta.league,meta.date,meta.ascendancy].filter(Boolean).map(esc).join(' · ')
    return `<div class="planSource">
      <p><b>Цель · ${esc(r.skill)}</b> · ${reason}</p>
      ${meta?`<details><summary>Гайдов в выборке · ${num(meta.count)} · ${esc(meta.skill)}</summary>
        <p>${meta.sources?.length?info:citation(meta)+' · '+info}</p>
        ${(meta.sources||[]).map(g=>`<p>${citation({url:g.url,source:g.author})} · ${esc(g.date)} · ${levelText(esc(g.level))}</p>`).join('')}
        ${meta.gems?.length?`<p>Камни · ${meta.gems.map(esc).join(' · ')}</p>`:''}
        ${meta.items?.length?`<p>Предметы · ${meta.items.map(esc).join(' · ')}</p>`:''}
      </details>`:''}
      ${r.roles?.length?`<p>Прогноз PoB · ${r.roles.map(v=>esc(v.skill)+' '+num(v.dps)+' DPS').join(' · ')} · ${levelText(esc(r.level))}</p>
        <p>Защита и расход маны показаны для зачистки.</p>
        ${r.roleGuides?.length?`<p>Гайдов по умениям · ${r.roleGuides.map(g=>esc(g.skill)+' '+num(g.count)).join(' · ')}</p>`:''}`:
        `<p>Прогноз PoB · ${esc(r.currentSkill)} · ${levelText(esc(r.level))} · текущие вещи и камни.</p>`}
      ${asc?'<p>Очки восхождения считаются отдельно. Часть вариантов пропущена, включая узлы с дополнительным выбором и Bannerlord.</p>':''}
      ${asc&&league?`<details><summary>Как учитывается популярность</summary>
        <p>Доля восхождения в лиге немного влияет на выбор. Она не показывает частоту связки с твоим умением.</p>
        <p>${citation(league)} · ${esc(league.league)} · ${esc(league.date)} · ${num(league.sample)}</p>
      </details>`:''}
    </div>`
  }

  function result(r,asc,passiveIcon,focus){
    const [best,...others]=asc?r.ascensions:[r.winner,...r.alternatives]
    return `${provisional(r)}${source(r,asc)}
      ${best?`<details class="planOther"><summary>Как выбрали путь · ${num(best.score)}</summary>
        <p>PoB проверяет каждый шаг. Путь исключается при потере здоровья, щита, EHP или сопротивлений относительно исходного билда.</p>
        ${r.interval?'<p>Для трёх этапов учитываем прирост DPS и EHP, попадания, скорость бега, расход и восстановление маны. Важны первые очки и сочетание урона, защиты и полезных эффектов. Категории узлов определены по тексту бонусов. Условия боя могут исключить часть эффектов.</p>':
          r.roles?.length?'<p>Для каждого умения считаем изменение DPS относительно его исходного урона. В общей оценке учитываем прирост в процентах и вес каждой роли.</p>':
          `<p>В расчётной части оценки 75% даёт итог, 25% — среднее по шагам. Берём изменения в процентах · ${focus==='defense'?`EHP + ${num(.2)} × DPS`:`DPS + ${num(.35)} × EHP`}.</p>`}
        <p>Совпадения с целевым деревом или гайдами и сокращение нехватки атрибутов дают дополнительные баллы. Они могут перевесить прирост урона. Возврат очка и смена атрибута снижают оценку.</p>
      </details>`:''}
      ${r.warnings.length?`<details class="planOther"><summary class="warm">Предупреждения PoB · ${r.warnings.length}</summary>
        ${r.warnings.map(w=>`<p>${esc(w)}</p>`).join('')}</details>`:''}
      ${best?route(best,r,asc,passiveIcon):'<p class="warm">Не нашлось подходящего пути. Проверь ограничения расчёта.</p>'}
      ${others.map(p=>`<details class="planOther"><summary>${p.ascendancy?esc(p.ascendancy)+' · ':'Другой путь · '}${esc(p.goal)} · ${num(p.points)} очк. · оценка ${num(p.score)}</summary>
        ${route(p,r,asc,passiveIcon)}</details>`).join('')}
      <details class="planOther" ${best?'':'open'}><summary>Проверено · ${num(r.tested)} &nbsp; Исключено · ${num(r.rejected)}</summary>
        <p>Сравнение ограничено выбранными маршрутами. Обнови персонажа и повтори расчёт после смены умения или вещей.</p>
        ${r.reasons.map(t=>`<p>${esc(t)}</p>`).join('')}
      </details>`
  }

  window.renderPassivePlanner=(quick,b,m,focus,icon,onRoute)=>{
    const host=document.createElement('div')
    host.id='lvPlanner'
    quick.before(host)
    const s=settings(), roles=roleRequest(b)
    const forecast=!!data.advisor
    const automatic=forecast||!!roles&&selection(b).mode==='auto'&&!b.demo
    const goalSkill=m.skillGoal||m.meta?.skill
    const signature=()=>JSON.stringify([s,roles,b.passiveRoles?.mode,roleGoal(b,m),m.kind,goalSkill,m.meta?.ascendancy,focus()])
    host.innerHTML=`<p>Сравни пути до важных узлов, включая проходные пассивки. Восхождение можно рассчитать отдельно.</p>
      <div id="lvRoles">${roleFields(b,m)}</div>
      <div class="planButtons">
        <label>${forecast?'Очков за этап':'Очки'} <select id="lvPlanPoints">${[2,3,4,5,6].map(n=>`<option value="${n}" ${s.points===n?'selected':''}>${n}</option>`).join('')}</select></label>
        <button type="button" class="btn main" id="lvPlanRun">${automatic?'Пересчитать путь':'Подобрать путь'}</button>
        <button type="button" class="btn" id="lvAscendRun">Восхождение</button>
      </div>
      <div class="planOptions">
        <label><input class="tick" id="lvPlanRefund" type="checkbox" ${s.refund?'checked':''}> Возврат очка</label>
        <label><input class="tick" id="lvPlanAttribute" type="checkbox" ${s.attribute?'checked':''}> Смена атрибута</label>
      </div>
      <p role="status" id="lvPlanStatus" class="warm"></p>
      <details id="lvPlanResult" hidden><summary>Общее дерево</summary><div></div></details>
      <details id="lvAscendResult" hidden><summary>Восхождение</summary><div></div></details>
      <details class="planQuick" open><summary>Короткий путь без расчёта PoB</summary></details>`
    const get=id=>host.querySelector('#'+id)
    const panel={plan:get('lvPlanResult'),asc:get('lvAscendResult')}
    const note=get('lvPlanStatus'),fast=host.querySelector('.planQuick')
    fast.append(quick)
    const passiveIcon=step=>icon(step,m.a.className)
    let state=cache.get(b)
    function draw(which){
      const slot=panel[which],r=state[which]
      slot.hidden=!r
      slot.open=!!r&&state.active===which
      slot.lastElementChild.innerHTML=r?result(r,which==='asc',passiveIcon,state.focus):''
      if(which==='plan'){
        const winner=r?.winner
        slot.firstElementChild.textContent=winner&&roles?
          `${r.provisional?'Предварительно · ':''}${winner.goal} · ${num(winner.points)} очк. · ${winner.combined>0?'+':''}${num(winner.combined)}%`:'Общее дерево'
        fast.open=!r?.winner
        fast.firstElementChild.textContent=automatic&&!r?'Временный путь без расчёта PoB':'Короткий путь без расчёта PoB'
        onRoute(winner&&{...winner,provisional:r.provisional},r,state.message)
      }
    }
    function reset(){
      clearTimeout(state?.timer)
      state={destination:b.destination,focus:focus(),options:signature(),revision:data.passiveMeta?.revision,update,schedule}
      const saved=forecast&&window.readAdvice(b,'plan',state.options)
      if(saved?.winner){state.plan=saved;state.active='plan'}
      cache.set(b,state)
      draw('plan')
      draw('asc')
      note.textContent=''
      schedule()
    }
    // The character page can remount while PoB is still evaluating a plan.
    // Only the most recent view of this particular snapshot should be updated.
    function update(which,message){
      if(!host.isConnected)return
      note.textContent=message
      if(message&&which==='plan')onRoute(null,null,message)
      if(!message){
        panel[which==='asc'?'plan':'asc'].open=false
        draw(which)
      }
    }
    const same=state&&state.destination===b.destination&&state.focus===focus()&&state.options===signature()
    const repeat=same&&state.revision!==data.passiveMeta?.revision&&state.active
    if(!same||state.revision!==data.passiveMeta?.revision)reset()
    else{
      state.update=update
      state.schedule=schedule
      draw('plan')
      draw('asc')
      note.textContent=state.message||''
      schedule()
    }
    host.onchange=e=>{
      if(e.target.closest('#lvRoles'))return changeRoles(b,e.target)
      s.points=Number(get('lvPlanPoints').value)
      s.refund=get('lvPlanRefund').checked
      s.attribute=get('lvPlanAttribute').checked
      try{localStorage.setItem(key,JSON.stringify(s))}catch{}
      reset()
    }
    function blocked(){
      return busy||autoRunning||get('lvPlanRun').disabled||window.optimizerBusy?.()||window.personalDirty?.()||window.characterImportBusy?.()
    }
    // One run per accepted build, destination and plan settings. A remount
    // takes over the timer or the in-flight response from the previous view.
    function schedule(delay=1000){
      if(!automatic||state.attempted||state.plan)return
      const token=state
      clearTimeout(token.timer)
      token.timer=setTimeout(()=>{
        if(!host.isConnected||cache.get(b)!==token||token.attempted)return
        if(document.hidden||blocked())return schedule()
        run('plan',true)
      },delay)
    }
    async function run(which,background=false){
      if(blocked()){
        note.textContent='Дождись завершения расчёта или заверши импорт персонажа.'
        return
      }
      const asc=which==='asc',token=state
      if(!asc){clearTimeout(token.timer);token.attempted=true}
      note.textContent=token.message=background?(roles?'Автобилд проверяет пути для зачистки и босса в PoB…':'Автобилд проверяет путь по основному умению в PoB…'):
        asc?'Сравниваю варианты восхождения в PoB…':'Проверяю маршруты в PoB…'
      if(background)autoRunning=true
      else {busy=true;window.setPlannerStatus(note.textContent)}
      try{
        const r=await post(asc?'ascendancy-plan':'plan',{build:b.build,target:m.target?.build,
          stats:b.base.stats,skill:b.base.skill,weaponSet:b.base.weaponSet,focus:focus(),guide:m.kind,
          ascendancy:m.meta?.ascendancy,goalSkill,roles,roleGoal:roleGoal(b,m),
          ...(forecast&&!asc?{forecast:true,weapons:Object.values(b.base.weaponTypes||{})}:{}),...s})
        if(cache.get(b)!==token||token.destination!==b.destination||b.build!==window.personalExport().build)return
        checkRoles(r,roles)
        token.message=''
        token[which]=r
        if(forecast&&!asc&&r.winner)window.rememberAdvice(b,'plan',token.options,r)
        token.active=which
        token.update(which,'')
      }catch(error){
        if(cache.get(b)!==token)return
        token.message=error.message
        if(background&&error.status===429&&(token.retries||0)<8){
          token.retries=(token.retries||0)+1
          token.attempted=false
          token.message='PoB занят. Автобилд повторит расчёт автоматически.'
          token.schedule(Math.min(7000,1800*token.retries))
        }
        token.update(which,token.message)
      }
      finally{
        if(background)autoRunning=false
        else {busy=false;window.setPlannerStatus('')}
      }
    }
    get('lvPlanRun').onclick=()=>run('plan')
    get('lvAscendRun').onclick=()=>run('asc')
    if(repeat&&!automatic)queueMicrotask(()=>{if(host.isConnected&&!document.hidden)run(repeat)})
    return reset
  }
})()
