// An explicit search for the accepted snapshot only. The draft stays in
// memory. No pasted items, seller names or live quotes go into the cache.
'use strict';
(() => {
  const jobs=new WeakMap()
  const key='atlas.gearPlan.v1'
  const units={exalted:'ex',chaos:'chaos',divine:'div',vaal:'vaal'}
  const goals={auto:'Авто',resists:'Кап стихий',damage:'Урон',defence:'Защита',attributes:'Атрибуты',utility:'Утилити'}
  const sources={auto:'Автопоиск лотов',targets:'Только фильтры',manual:'Свои варианты'}
  const steps={sync:'Сверяю экипировку с PoB',scan:'Проверяю текущую экипировку',links:'Готовлю ссылки на трейд',listings:'Ищу в Trader, осталось запросов',
    preview:'Примеряю вещи в PoB',combine:'Сравниваю сочетания в бюджете',
    simulate:'Проверяю комплекты в PoB',subsets:'Проверяю порядок замен и более дешёвые варианты',
    reselect:'Лот не подтвердился. Проверяю другие сочетания в PoB',
    confirm:'Повторно открываю комплект в PoB',weights:'Уточняю веса поиска с учётом остальных покупок',
    verify:'Сверяю цены и лоты. Оставь PoB развёрнутым'}
  const reasons={import:'PoB не подтвердил комплект',trader:'Поиск объявлений недоступен',
    enough:'Для проверенного ранга камня атрибутов хватает.',capped:'Все три сопротивления стихий уже у предела.',
    locked:'Нет доступных слотов. Сними ограничение с нужных вещей.',
    empty:'Нет вариантов в выбранном бюджете для доступных слотов.',
    unchanged:'Среди проверенных комплектов нет существенного улучшения для этой цели.',
    unsafe:'В бюджете не нашлось проверенного комплекта без нарушения условий. Оставь текущие вещи.',
    unconfirmed:'Комплект не подтверждён на трейде. Повтори автопоиск.'}
  const elements=['FireResist','ColdResist','LightningResist']
  const supplies={'Flask 1':'Флакон жизни','Flask 2':'Флакон маны','Charm 1':'Оберег 1','Charm 2':'Оберег 2','Charm 3':'Оберег 3'}
  const extra={'Arm 1':'Имплант руки 1','Arm 2':'Имплант руки 2','Leg 1':'Имплант ноги 1','Leg 2':'Имплант ноги 2'}
  const isAux=k=>Object.hasOwn(supplies,k)||Object.hasOwn(extra,k)||k.startsWith('Jewel ')||k.startsWith("Prospero")
  function slotLabels(base,defaults){
    const labels={...defaults}
    if(base.extraRing)labels['Ring 3']='Кольцо 3'
    for(const slot of base.sockets||[])if(/^Jewel \d+$/.test(slot))labels[slot]='Самоцвет · '+slot.split(' ')[1]
    for(const key of Object.keys(extra))if(base.items[key])labels[key]=extra[key]
    if(base.coins)for(const id of [1,2])labels["Prospero's Coin "+id]='Монета · '+id
    return {...labels,...supplies}
  }
  const names={FireResist:'Огонь',ColdResist:'Холод',LightningResist:'Молния',ChaosResist:'Хаос',
    Str:'Сила',Dex:'Ловкость',Int:'Интеллект',TotalDPS:'DPS',TotalEHP:'EHP',EffectiveMovementSpeedMod:'Скорость бега',
    CombinedDPS:'Суммарный DPS',FullDPS:'Полный DPS',TotalDot:'Постепенный урон',AverageDamage:'Средний урон',
    AverageHit:'Средний удар',HitChance:'Шанс попадания',Speed:'Скорость умения',CritChance:'Шанс крита',
    CritMultiplier:'Множитель крита',Life:'Здоровье',LifeUnreserved:'Свободное здоровье',EnergyShield:'Энерг. щит',
    Armour:'Броня',Evasion:'Уклонение',EvadeChance:'Шанс уклонения',BlockChance:'Шанс блока',Spirit:'Дух',
    SpiritUnreserved:'Свободный дух',Mana:'Мана',ManaUnreserved:'Свободная мана',ManaRegen:'Регенерация маны/с',
    LifeRegen:'Регенерация здоровья/с',ManaLeechGainRate:'Похищение и возврат маны/с',
    LifeLeechGainRate:'Похищение и возврат здоровья/с',ManaOnHitRate:'Мана от ударов/с',LifeOnHitRate:'Здоровье от ударов/с',
    ManaBalance:'Баланс маны/с',ManaAfterUse:'Мана после применения',charmLimit:'Места для оберегов',
    PhysicalMaximumHitTaken:'Макс. физический удар',FireMaximumHitTaken:'Макс. удар огнём',ColdMaximumHitTaken:'Макс. удар холодом',
    LightningMaximumHitTaken:'Макс. удар молнией',ChaosMaximumHitTaken:'Макс. удар хаосом'}
  const fmt=(n,d=1)=>Number.isFinite(n)?Number(n.toFixed(d)).toLocaleString('ru-RU',{maximumFractionDigits:d}):'—'
  const price=(n,r)=>fmt(n,10)+' '+units[r.currency]
  const select=(obj,value)=>Object.entries(obj).map(([v,label])=>
    `<option value="${esc(v)}"${v===String(value)?' selected':''}>${esc(label)}</option>`).join('')
  const blank=()=>({slot:'auto',cost:'',item:''})
  const getPrefs=k=>{try{return JSON.parse(localStorage.getItem(k))||{}}catch{return {}}}
  const amount=v=>/^\d+(?:[.,]\d{1,10})?$/.test(v.trim())?Number(v.replace(',','.')):NaN
  const gap=(s,k)=>s?.['Missing'+k]
  const capped=s=>elements.every(k=>gap(s,k)===0)
  const safeLink=(url,label)=>typeof url==='string'&&url.startsWith('https://www.pathofexile.com/trade2/search/poe2/')?textLink(url,label):''
  const percent=(a,b)=>a>0&&Number.isFinite(b)?100*(b-a)/a:0
  function statLabel(k){
    if(k.endsWith('ResistTotal'))return names[k.slice(0,-5)]+' с запасом'
    if(k.endsWith('ResistCap'))return names[k.slice(0,-3)]+' · предел'
    return names[k]||k
  }
  function proof(r){
    const checked=r.plan?.comparison
    if(!checked)return ''
    const rows=Object.entries(checked).sort(([,a],[,b])=>Number(b[1]>b[0]+1e-8)-Number(a[1]>a[0]+1e-8))
    const line=([key,[old,next]])=>{
      const percent=key.includes('Resist')||key.endsWith('Chance')||key==='EffectiveMovementSpeedMod'
      const show=v=>fmt(key==='EffectiveMovementSpeedMod'?v*100:v,2)+(percent?'%':'')
      return `<div>${esc(statLabel(key))}<span>${show(old)} → <b class="${next>old+1e-8?'add':''}">${show(next)}</b></span></div>`
    }
    return `<details class="gpProof"><summary>Без потерь по расчёту PoB · проверено показателей <b>${num(rows.length)}</b></summary>
      <div class="avChanges">${rows.map(line).join('')}</div>
      <p class="gpNotice">Баланс маны учитывает расход умения, регенерацию и возврат маны. Отрицательное значение означает дефицит. Условные эффекты, которые PoB не посчитал, здесь не учтены.</p></details>`
  }
  function rejected(r){
    const bad=Object.entries(r.rejectedLosses||{}).sort(([,a],[,b])=>b-a).slice(0,4)
    if(!bad.length||!['unchanged','unsafe'].includes(r.status))return ''
    return `<p class="gpNotice">Какие показатели снижались или не подтвердились в PoB</p>
      <div class="gpMeta">${bad.map(([k,n])=>`<span>${esc(statLabel(k))} · ${num(n)}</span>`).join('')}</div>
      <small>Числа показывают, сколько комплектов отсеяно по каждому показателю. У одного комплекта может быть несколько причин.</small>`
  }
  let working=0,lastMarket=0,transfer=null
  window.gearPlanBusy=()=>working>0
  window.useGearBudget=(build,budget,currency,league)=>{
    if(!build||window.personalExport().build!==build)return
    if(working)return toast('Дождись завершения подбора')
    if(!Object.hasOwn(units,currency))return toast('Для комплекта выбери ex, chaos, div или vaal')
    if(!(amount(String(budget))>0))return toast('Укажи общий бюджет больше нуля.')
    transfer={build,budget:String(budget),currency,league}
    location.hash='character'
  }

  // Re-importing the same character creates a new JS object, even if the
  // exported build did not change. Rebind the running job before repaint.
  window.carryGearPlan=(previous,next,sameHero)=>{
    if(!previous||previous===next)return
    const same=!!next&&sameHero&&!previous.demo&&!next.demo&&previous.build===next.build
    window.rebindGearScan?.(previous,same?next:null)
    const job=jobs.get(previous)
    if(job){
      clearTimeout(job.timer)
      jobs.delete(previous)
    }
    if(!next||!sameHero||previous.demo||next.demo||previous.base.className!==next.base.className)return
    const saved=previous.advice?.gearLinks
    if(saved&&!next.advice?.gearLinks){
      next.advice??={}
      next.advice.gearLinks=same||!saved.result?saved:{...saved,result:{...saved.result,stale:true}}
    }
    if(!same){
      // Rebind only the request waiting for this same hero's local import.
      // Recompute protected slots and discard all results for the old gear.
      if(job?.syncing){
        job.result=job.browse=null
        job.saved=window.readAdvice(next,'gearLinks',data.advisor.shopping)
        job.fixed=protectedSlots(next)
        job.owner=next
        jobs.set(next,job)
      }
      return
    }
    for(const kind of ['gear','kit'])if(previous.advice?.[kind]){
      next.advice??={}
      next.advice[kind]??=previous.advice[kind]
    }
    if(job){
      job.owner=next
      jobs.set(next,job)
    }
  }
  function rememberLinks(job){
    const plan=job.result?.source==='targets'&&job.result.verified?job.result.plan:null
    const search=job.browse?.searches?.length?job.browse:job.result?.searches?.length?job.result:null
    const r=search||(plan?job.result:null)
    // Whitelist only local filter URLs. A live listing, seller, pasted
    // item or build code must never enter the bookmark.
    const saved=r?{
      before:{level:r.before.level},league:r.league,currency:r.currency,budget:r.budget,
      goal:job.opts.goal,source:job.opts.source,maxChanges:job.opts.maxChanges,locked:[...job.locked],
      searches:search?.searches.map(({slot,url,weighted,requirements})=>({slot,url,weighted,requirements})),
      items:plan?.items.map(({slot,url,sumUrl,limit,requirements})=>({slot,url,sumUrl,limit,requirements}))
    }:null
    job.saved=saved
    window.rememberAdvice(job.owner,'gearLinks',data.advisor.shopping,saved)
  }
  function protectedSlots(b){
    return new Set(Object.entries(b.base.gear||{}).filter(([,v])=>
      ['UNIQUE','RELIC'].includes(v.rarity)||v.base==='Unset Ring').map(([k])=>k))
  }
  function init(b,labels){
    const prefs=getPrefs(key),trader=getPrefs('atlas.pobTrader.v1')
    const currency=prefs.currency||trader.currency
    const league=prefs.league||(trader.automatic&&trader.league)
    const limit=Number(prefs.maxChanges)
    const opts={budget:String(Number(prefs.budget)>0?prefs.budget:trader.automatic&&Number(trader.budget)>0?trader.budget:10),
      currency:Object.hasOwn(units,currency)?currency:'exalted',
      source:prefs.source==='targets'||b.demo?'targets':'auto',
      league:typeof league==='string'&&league.trim()?league:data.advisor.league,
      goal:Object.hasOwn(goals,prefs.goal)?prefs.goal:'auto',
      autoRefresh:!b.demo&&prefs.autoRefresh===true&&['auto','targets'].includes(prefs.source),
      maxChanges:[1,2,3,4,5].includes(limit)?limit:0}
    const fixed=protectedSlots(b)
    const storedLinks=window.readAdvice(b,'gearLinks',data.advisor.shopping)
    // Older max-attribute filters can hide every accessory on Trade.
    // Keep the old URLs accessible without reusing them as a fresh result.
    const legacy=[...(storedLinks?.items||[]),...(storedLinks?.searches||[])].some(s=>
      /^(Ring |Belt$|Amulet$|Jewel |Flask |Charm |Prospero)/.test(s.slot)&&s.requirements?.str)
    const bookmark=legacy?{...storedLinks,legacy:true}:storedLinks
    if(bookmark&&!opts.autoRefresh){
      const {budget,currency,league,source,goal,maxChanges}=bookmark
      Object.assign(opts,{budget:String(budget),currency,league,source,goal,maxChanges})
    }
    const stored=opts.autoRefresh?prefs.locked:bookmark?.locked
    const locks=Array.isArray(stored)?stored.filter(k=>Object.hasOwn(labels,k)&&!fixed.has(k)):[]
    const job={owner:b,opts,fixed,saved:bookmark,locked:new Set(locks),inputs:[blank(),blank()],busy:false,advanced:false,
      expanded:true,manualOpen:true,error:'',stage:'scan',count:0}
    const saved=window.readAdvice(b,'kit',signature(job))
    if(!legacy&&saved?.source==='targets'&&saved.verified&&opts.source==='targets')job.result=saved
    if(bookmark?.searches?.length&&!bookmark.stale&&!legacy&&
        JSON.stringify(signature(job))===JSON.stringify(signature({opts:bookmark,locked:bookmark.locked})))
      job.browse=bookmark
    job.waiting=opts.autoRefresh&&!job.result
    return job
  }
  function stopRefresh(job){
    clearTimeout(job.timer)
    job.waiting=false
    job.host.removeAttribute('data-waiting')
  }
  function scheduleRefresh(b,job){
    // One opt-in search per accepted import. Repainting the progress or
    // browsing stage previews must never start a second Trader request.
    clearTimeout(job.timer)
    if(!job.waiting||job.busy)return
    const run=()=>{
      if(!job.waiting||!job.host.isConnected||window.personalExport().build!==b.build)return
      if(!getPrefs(key).autoRefresh){
        stopRefresh(job)
        job.opts.autoRefresh=false
        job.host.querySelector('#gpAuto').checked=false
        job.draw()
        return
      }
      if(document.hidden||working||window.optimizerBusy?.()||window.characterImportBusy?.()||window.gearImportIssue?.()||
          window.personalDirty?.()||document.querySelector('#avGear[aria-busy=true]')){
        job.timer=setTimeout(run,1200)
        return
      }
      submit(b,job)
    }
    job.timer=setTimeout(run,Math.max(900,job.opts.source==='auto'?lastMarket+60000-Date.now():0))
  }
  function disableSavedRefresh(){
    try{
      const prefs=getPrefs(key)
      if(prefs.autoRefresh)localStorage.setItem(key,JSON.stringify({...prefs,autoRefresh:false,locked:[]}))
    }catch{}
  }
  function signature(job){
    const o=job.opts
    return [data.advisor.shopping,amount(String(o.budget)),o.currency,o.goal,o.source,o.league.trim(),o.maxChanges,[...job.locked].sort()]
  }
  function summary(r,labels){
    const plan=r?.plan
    if(!plan)return r?{title:'Пока без покупок',note:esc(reasons[r.status]||reasons.unsafe)}:null
    const title=plan.items.slice(0,3).map(i=>labels[i.slot]||i.slot).join(' + ')+
      (plan.items.length>3?' и ещё '+num(plan.items.length-3):'')
    const gain=plan.cost==null?'до '+price(r.budget,r):price(plan.cost,r)
    const res=capped(plan.after)?'Стихии у предела':elements.map(k=>fmt(plan.after[k])+'%').join(' / ')
    const hint=plan.cost==null?'Поиск по свойствам':r.source==='live'?'Лоты Trader':'Свои варианты'
    return {title,gain,after:plan.after,note:res+' · '+hint+'<span class="avSim">'+
      (r.provisional?'Примерка с оговорками PoB':'Весь комплект проверен в PoB')+'</span>'}
  }

  function compare(r){
    const a=r.before.stats,b=r.plan.after
    const tiles=[...elements,'ChaosResist'].filter(k=>Number.isFinite(b[k])&&Number.isFinite(a[k])).map(k=>{
      const missing=gap(b,k),cap=b[k]+missing
      const chaos=k==='ChaosResist'
      return `<div class="gpMetric"><span>${names[k]}</span><b>${fmt(a[k])}% → <strong class="${missing?(chaos?'':'warm'):'add'}">${fmt(b[k])}%</strong></b>
        <small>${!Number.isFinite(cap)?'':missing?'ещё '+fmt(missing)+' п. п. до '+fmt(cap)+'%':'кап '+fmt(cap)+'%'}</small></div>`
    })
    for(const k of ['TotalDPS','TotalEHP']){
      if(!Number.isFinite(b[k])||!Number.isFinite(a[k]))continue
      const gain=percent(a[k],b[k])
      tiles.push(`<div class="gpMetric gpPower"><span>${names[k]}</span><b>${fmt(a[k])} → ${fmt(b[k])}</b>
        <small class="${gain<0?'remove':gain>0?'add':''}">${Math.abs(gain)<.05?'Без изменений':(gain>0?'+':'')+fmt(gain)+'%'}</small></div>`)
    }
    const resources=['Str','Dex','Int'].filter(k=>Number.isFinite(b[k])&&Number.isFinite(a[k])&&(
      r.goal==='attributes'||r.repair||a[k]!==b[k]))
    const attrs=resources.map(k=>{
      const need=Math.max(b['Req'+k]||0,r.rankGoal?.[k.toLowerCase()]||0)
      return `<span>${names[k]} · ${fmt(a[k])} → <b class="${b[k]<need?'warm':'add'}">${fmt(b[k])}</b>${need?' / '+fmt(need):''}</span>`
    })
    return `<div class="gpMetrics">${tiles.join('')}</div>${attrs.length?`<div class="gpMeta">${attrs.join('')}</div>`:''}`
  }
  function reason(item,r){
    const a=item.without,b=r.plan.after
    if(item.supply){
      const current=item.previousSupply,next=item.supply
      if(next.recovery)return 'За одно применение · '+fmt(current?.recovery||0)+' → '+fmt(next.recovery)+' · '+fmt(next.duration)+' с'
      return 'Действует '+fmt(next.duration)+' с · зарядов за раз · '+fmt(next.charges)
    }
    if(!a)return 'Работает в составе проверенного комплекта.'
    const issues=[]
    for(const k of [...elements,'ChaosResist']){
      if(b[k]>a[k])issues.push(names[k]+' '+fmt(a[k])+'%')
    }
    for(const k of ['Str','Dex','Int']){
      if(a[k]<a['Req'+k])issues.unshift(names[k]+' '+fmt(a[k])+'/'+fmt(a['Req'+k]))
      else if(b[k]>a[k]&&a[k]<r.rankGoal?.[k.toLowerCase()])issues.push(names[k]+' '+fmt(a[k]))
    }
    if(!issues.length){
      for(const k of ['TotalDPS','TotalEHP']){
        if(b[k]>a[k]+.05)issues.push(names[k]+' '+fmt(a[k]))
      }
    }
    if(!issues.length&&b.EffectiveMovementSpeedMod>a.EffectiveMovementSpeedMod)
      issues.push(names.EffectiveMovementSpeedMod+' '+fmt(a.EffectiveMovementSpeedMod*100)+'%')
    return issues.length?'Без этой замены · '+issues.slice(0,3).join(' · '):'Учтено в общей проверке PoB.'
  }
  function properties(item){
    const lines=item.item.split(/\r?\n/).map(x=>x.trim())
    const index=lines.findIndex(x=>/^Implicits: \d+$/i.test(x))
    const start=index>=0?index+1:Math.max(lines.indexOf(item.base),lines.indexOf(item.name),1)+1
    const props=lines.slice(start).filter(x=>x&&!/^(?:-{2,}|(?:Quality|Level|Requirements|Item Level|Sockets|Str|Dex|Int|Strength|Dexterity|Intelligence|Note|Price|Armour|Evasion Rating|Energy Shield|Physical Damage|Attacks per Second|Critical Hit Chance):)/i.test(x))
    return [...(item.supply?.buff||[]),...props].slice(0,5).map(x=>`<span>${esc(x)}</span>`).join('')
  }
  function stepSummary(item){
    if(!item.step)return ''
    const step=item.step
    const damage=Number.isFinite(step.TotalDPS)?' · DPS '+fmt(step.TotalDPS):''
    return `<small>После шага · ${elements.map(k=>fmt(step[k])+'%').join(' / ')}${damage}</small>`
  }
  const outlines={
    Ring:'M8 5l2-3h4l2 3-4 4zM8 6a8 8 0 1 0 8 0M8 5h8',
    Weapon:'m7 14 12-12h3v3L10 17m-5-5 7 7M8 16l-5 5m-1-2 3 3',
    Amulet:'M3 2q1 7 9 10 8-3 9-10M12 12l4 4-4 6-4-6z',
    Boots:'M7 3h10v3H7zM8 6v8l-5 3v3h15l-1-14M4 17h13M9 10h4m-4 3h4',
    Helmet:'M4 12V9a8 7 0 0 1 16 0v3l-2 8-4 2v-8l5-3-7 1-7-1 5 3v8l-4-2zM12 2v7',
    Gloves:'m8 21-1-4-5-6q1-2 3-1l2 2V5a1.5 1.5 0 0 1 3 0v5-7a1.5 1.5 0 0 1 3 0v7-6a1.5 1.5 0 0 1 3 0v7-4a1.5 1.5 0 0 1 3 0v6l-2 8H8Zm1-3h8',
    Body:'M8 3q4 6 8 0l6 3-3 5-2-1 1 10-6 2-6-2 1-10-2 1-3-5zM12 7v14',
    Belt:'M2 8h6M2 8v8h6m8-8h6v8h-6M8 6h8v12H8zM13 12h6',
    Flask:'M8 3h8v3H8zM10 6v4a6 6 0 1 0 4 0V6M7 15h10',
    Jewel:'M3 9l4-5h10l4 5-9 12zM3 9h18M10 4 8 9l4 12 4-12-2-5',
    Charm:'M9 5a3 3 0 1 1 6 0 3 3 0 1 1-6 0Zm3 3 7 6-7 8-7-8zM12 11v7'
  }
  function purchase(item,index,r,labels,icon){
    const target=r.source==='targets',live=r.source==='live'
    const title=labels[item.slot]||item.slot
    const base=item.base||(item.item.split('\n')[2]||'')
    const desc=item.name||item.base
    const cost=target?'Лимит · '+price(item.limit,r):price(item.cost,r)
    const more=target?'Цена неизвестна':live?'Лот проверен':'Вариант №'+num(item.index)
    const path=outlines[item.slot.split(' ')[0]]
    const graphic=path?`<svg viewBox="0 0 24 24" class="lvIcon" aria-hidden="true"><path d="${path}"/></svg>`:icon('gear')
    return `<li class="gpItem${!item.url&&!item.sumUrl?' gpLocal':''}">
      <div class="gpIcon">${window.gameIcon('item',base,'avThumb')||graphic}</div>
      <div class="gpInfo"><b>${r.plan.together?'':(index+1)+'. '}${esc(title)} · ${esc(desc)}</b>
        <p>${item.current?esc(item.current):'Слот свободен'} → ${esc(item.base||desc)}</p>
        <p class="gpReason">${esc(reason(item,r))}</p>
        ${stepSummary(item)}
        ${requirementLine(item)}
        ${live?`<small>${esc(item.seller)}${Number.isFinite(item.tradeSum)?' · Sum '+fmt(item.tradeSum,2):''} · ${new Date(item.verified*1000).toLocaleTimeString('ru-RU')}</small>`:''}
        <details><summary>Свойства предмета</summary><pre>${esc(item.item)}</pre></details>
      </div>
      <div class="gpMods">${properties(item)}</div>
      <div class="gpCost"><b>${cost}</b><small>${more}</small></div>
      ${item.url||item.sumUrl?`<div class="gpLinks">${safeLink(item.sumUrl,'Трейд · Sum')}${safeLink(item.url,live?'Открыть лот':item.sumUrl?'По свойствам':'На трейд')}</div>`:''}
    </li>`
  }
  function slotsChecked(r){
    if(!r.coverage||['enough','capped','import'].includes(r.status))return ''
    const entries=Object.entries(r.coverage),core=entries.filter(([key])=>!isAux(key)),other=entries.filter(([key])=>isAux(key))
    const count=list=>list.filter(([,n])=>n).length
    const selected=new Set(r.plan?.items.map(i=>i.slot))
    const kept=new Set([...(r.locked||[]),...(r.protected||[])])
    const active=core.filter(([k])=>!kept.has(k)&&!r.inactive?.includes(k)&&!r.manualOnly?.includes(k))
    const checked=active.filter(([k])=>r.searched?.includes(k)).length
    const coverage=r.source==='live'?
      `Ответов по основным слотам · ${checked} из ${active.length} · С вариантами · ${count(active)}`:
      `Проверено основных слотов · ${count(core)} из ${core.length}`
    const list=slots=>`<div class="gpSlots">${slots.map(([key,n])=>{
        const status=kept.has(key)?'Закреплено':r.inactive?.includes(key)?'Нет подходящего типа':
          r.manualOnly?.includes(key)?'Только свои варианты':
          n?(selected.has(key)?'В комплекте':r.plan?'Оставить':'Прошли примерку')+' · '+num(n):
          r.source==='live'&&!r.searched?.includes(key)?'Нет ответа':r.source==='manual'?'Нет вариантов':'Нет подходящих вещей'
        return `<div><b>${esc(r.labels[key]||key)}</b><span class="${selected.has(key)?'add':''}">${status}</span></div>`
      }).join('')}</div>`
    return `<details class="gpCoverage">
      <summary>${coverage}${other.length?' · Дополнительно · '+count(other):''}</summary>
      ${list(core)}
      ${other.length?`<h4>Дополнительная экипировка</h4>${list(other)}`:''}
      ${r.plan?skipped(r):''}
      <p>Число рядом со слотом показывает, сколько вариантов прошло предварительную примерку. Один лот можно использовать только один раз.</p>
    </details>`
  }
  function skipped(r){
    return `${r.overBudget?.length?`<p>Дороже общего бюджета · № ${r.overBudget.map(num).join(', ')}.</p>`:''}
      ${r.skipped?.length?`<p>Не прошли примерку в выбранных слотах · № ${r.skipped.map(num).join(', ')}. Проверь уровень, свойства и доступные слоты.</p>`:''}`
  }
  function limitsNote(r){
    const protectedNames=r.protected?.map(k=>esc(r.labels[k]||k)).join(', ')
    return `<details class="gpMethod"><summary>Как проверен комплект</summary>
      <p>Вариантов · ${num(r.screened)}. Комплектов в PoB · ${num(r.evaluated)}. Прошли ограничения · ${num(r.safe)}.</p>
      ${r.narrowed?'<p>Из большого числа сочетаний в PoB проверена часть. Результат лучший среди проверенных вариантов.</p>':''}
      ${r.source==='live'?`<p>${num(r.listings)} лотов. Поиск по слотам · ${r.searched.map(k=>esc(r.labels[k]||k)).join(', ')}.</p>`:''}
      <p>«Авто» сравнивает общий прирост урона, защиты, сопротивлений и скорости с учётом цены и числа замен. Для самого дешёвого выхода на кап выбери «Кап стихий».</p>
      <p>Для любой цели сохраняю показатели текущего билда по расчёту PoB, включая DPS, EHP, защиту от сильных ударов, сопротивления с запасом, атрибуты, скорость и баланс маны. Дерево остаётся прежним.</p>
      <p>Для флаконов сравниваю восстановление за применение. Для оберегов учитываю места на поясе. Временные эффекты этих предметов отключены в расчёте.</p>
      <p>Sum помогает найти отдельный предмет. Веса разных поисков отличаются. Итог комплекта рассчитан в PoB со всеми заменами одновременно.</p>
      ${protectedNames?`<p>Сохранены особые предметы · ${protectedNames}.</p>`:''}
    </details>`
  }
  function requirementLine(item){
    const stats=['Str','Dex','Int'].map(k=>[k,item.requirements?.[k.toLowerCase()]?.max])
    const limits=stats.filter(([,v])=>Number.isFinite(v)).map(([k,v])=>names[k]+' ≤ '+num(v))
    return limits.length?`<small>${limits.join(' · ')}</small>`:''
  }
  function limitsHTML(searches,labels){
    const byLimits=new Map()
    for(const s of searches){
      const line=requirementLine(s)||(s.requirements?.lvl?
        '<small>У базы нет требований к атрибутам. Нужные бонусы проверяются отдельно.</small>':'')
      if(!line)continue
      if(!byLimits.has(line))byLimits.set(line,[])
      byLimits.get(line).push(esc(labels[s.slot]||s.slot))
    }
    return byLimits.size?`<details class="gpLimits"><summary>Лимиты атрибутов по слотам</summary>
      ${[...byLimits].map(([line,slots])=>`<p>${slots.join(', ')}<br>${line}</p>`).join('')}</details>`:''
  }
  function previousHTML(job,labels){
    const prior=job.saved
    if(!prior||job.result?.plan||job.result?.searches?.length)return ''
    const kit=(prior.items||[]).map(i=>safeLink(i.url||i.sumUrl,(labels[i.slot]||i.slot)+' · до '+price(i.limit,prior))+
      (i.url&&i.sumUrl?safeLink(i.sumUrl,(labels[i.slot]||i.slot)+' · Sum'):'')).join('')
    const links=job.browse?'':(prior.searches||[]).map(s=>safeLink(s.url,(labels[s.slot]||s.slot)+(s.weighted?' · Sum':''))).join('')
    if(!kit&&!links)return ''
    return `<section class="gpSearch" id="gpPrevious">
      <h3>Ссылки прошлого поиска</h3>
      <p>${esc(prior.league)} · ${num(prior.before.level)} ур.</p>
      <p class="warm">${prior.legacy?'Старые фильтры могут скрывать подходящие вещи. Нажми «Ссылки на трейд», чтобы обновить их.':
        prior.stale?'Билд изменился. Обнови поиск перед покупкой.':'Сохранённые фильтры. Проверь актуальность перед покупкой.'}</p>
      ${kit?`<p><b>Комплект · до ${price(prior.budget,prior)}</b></p><div class="gpGrid">${kit}</div>`:''}
      ${links?`<p><b>До ${price(prior.budget,prior)} за одну вещь</b></p><div class="gpGrid">${links}</div>`:''}
    </section>`
  }
  function searchHTML(r,labels){
    const links=(r.searches||[]).map(s=>safeLink(s.url,(labels[s.slot]||s.slot)+(s.weighted?' · Sum':''))).join('')
    if(!links)return `<p class="gpNotice">${r.status==='locked'?reasons.locked:'Для выбранных слотов не удалось создать фильтры.'}</p>`
    return `<section class="gpSearch" aria-label="Ссылки на трейд">
      <h3>Ссылки на трейд</h3>
      <p>${esc(r.league)} · до ${num(r.before.level)} ур. · <b>до ${price(r.budget,r)} за одну вещь</b></p>
      <div class="gpGrid">${links}</div>
      <p class="gpNotice">Требования рассчитаны без старой вещи. Sum сравнивает варианты одного слота. Проверь конкретную вещь в PoB перед покупкой.</p>
      ${limitsHTML(r.searches,labels)}
    </section>`
  }
  function planLinks(r,labels){
    if(!r.verified||!r.plan||r.source!=='targets')return ''
    const links=r.plan.items.map(i=>safeLink(i.url||i.sumUrl,(labels[i.slot]||i.slot)+' · '+
      (i.limit!=null?'до '+price(i.limit,r):price(i.cost,r)))).join('')
    if(!links)return ''
    return `<div class="gpQuick"><b>Ссылки на трейд</b>
      <div class="gpGrid">${links}</div></div>`
  }
  function verificationNotice(r){
    if(!r.unconfirmed)return ''
    const issues={absent:'По той же цене у продавца нет лота',different:'Нашёлся другой ID',
      ambiguous:'По ссылке несколько вещей',incomplete:'Неполный ответ по лоту',invalid:'Некорректная ссылка'}
    const detail=Object.entries(issues).filter(([k])=>r.verificationIssues?.[k])
      .map(([k,label])=>`${label} · ${num(r.verificationIssues[k])}`).join('. ')
    return `<p class="warm">Исключено лотов · ${num(r.unconfirmed)}. ${detail}</p>`
  }
  function traderHelp(state){
    const help={paused:'Открой билд в PoB и оставь окно развёрнутым. Trader сейчас на паузе.',
      login:'Войди в Trader через PoB и оставь билд открытым.',
      restart:'Перезапусти PoB и открой билд, чтобы запустить Trader.',
      off:'Подключи Trader в «Минмаксе» для поиска конкретных вещей.',
      missing:'Не найден установленный PoB 2. Для поиска лотов нужен Trader.',
      unsupported:'Эта версия PoB не поддерживает подключение Trader.',
      noSlots:'Для доступных слотов нет подходящих поисков. Проверь закреплённые вещи.',
      timeout:'Trader не успел ответить. Оставь PoB развёрнутым и повтори поиск через минуту.',
      partial:'Trader вернул только часть ответов. Повтори поиск через минуту.',
      failed:'Ошибка запроса к Trader. Проверь подключение в PoB и повтори поиск.'}
    return help[state]||'Trader не ответил. Повтори автопоиск позже.'
  }
  function reportHTML(result,helpers){
    const {labels,icon,differences,manaNotice}=helpers,r={...result,labels}
    const p=r.plan, target=r.source==='targets',live=r.source==='live'
    if(live&&r.status==='trader'){
      return `<h3>${r.verificationInterrupted?'Trader прервал проверку цен и лотов':reasons.trader}</h3>
        <p class="warm">${traderHelp(r.traderState)}</p>
        ${r.verificationInterrupted?'<p>Комплект прошёл примерку в PoB. Для покупки повтори автопоиск.</p>':''}
        <a class="link" href="#optimizer/trade">Настроить Trader →</a>${slotsChecked(r)}`
    }
    const notice=`${target&&p?'<p class="gpNotice">PoB примерил образцы вещей. Бюджет разделён между поисками. Предметов с такими свойствами по указанной цене может не быть.</p>':''}
      ${verificationNotice(r)}
      ${r.partial?`<p class="warm">Trader ответил только по части запросов. ${r.partialState?traderHelp(r.partialState):''}</p>`:''}
      ${r.temporaryOff?.length?'<p class="warm">В копии PoB отключены временные эффекты флаконов и оберегов. Они не засчитываются в кап сопротивлений.</p>':''}
      ${!p?skipped(r):''}
      ${!p&&r.pairFloor?`<p class="gpNotice">Две вещи для разных слотов стоят от ${price(r.pairFloor.minimum,r)}. Не хватает ${price(r.pairFloor.missing,r)}. Совместимость пары ещё не проверена.</p>`:''}
      ${window.pobNotices(r,labels)}
      ${live&&!r.supportsSupplies&&r.manualOnly?.some(k=>Object.hasOwn(supplies,k))?
        `<p class="gpNotice" role="status" id="gpTraderNote">Редкие вещи уже доступны. Для поиска флаконов и оберегов обнови дополнение.
          <button type="button" class="btn" id="gpUpgradeTrader">Обновить Trader</button></p>`:''}`
    if(!p||!r.verified)return `<h3>${reasons[r.status]||reasons.unsafe}</h3>
      ${rejected(r)}${r.searches?.length?searchHTML(r,labels):''}${notice}${slotsChecked(r)}${r.evaluated?limitsNote(r):''}`
    const a=r.before.stats,b=p.after
    const status=capped(b)?capped(a)?'Кап стихий сохранён':'Кап стихий закрыт':'До капа ещё есть дефицит'
    const budget=target?'Лимит на всё · '+price(r.budget,r):price(p.cost,r)+' из '+price(r.budget,r)
    const badge=target?'Примерка по свойствам':live?'Лоты Trader':'Цены из списка'
    const cap=p.items.length===1?'Одна замена':p.together?'Только вместе':r.provisional||target?'Порядок замен в примерке':'Меняй по порядку'
    const gaps=['Str','Dex','Int'].filter(k=>r.rankGoal?.[k.toLowerCase()]>b[k])
    return `<div class="gpHeadline"><div><span class="gpSource">${badge} · ${esc(r.league)}</span>
        <h3>${status}${r.provisional?' · предварительно':''}</h3></div><div class="gpTotal"><b>${budget}</b>
        <small>${target?'Фильтры на трейде':'Останется · '+price(p.remaining,r)}</small></div></div>
      ${planLinks(r,labels)}
      ${compare(r)}
      ${proof(r)}
      ${manaNotice(a,b)}
      ${gaps.length?`<p class="gpRank">Камень · ранг ${num(r.rankGoal.rank)} · ещё ${gaps.map(k=>names[k]+' +'+fmt(r.rankGoal[k.toLowerCase()]-b[k])).join(' · ')}</p>`:''}
      ${notice}
      <h4>${cap}</h4>
      ${p.together?'<p class="warm">Безопасный порядок по одному слоту не подтверждён. Отдельная замена может нарушить требования или снизить защиту.</p>':''}
      <ol class="gpItems">${p.items.map((item,i)=>purchase(item,i,r,labels,icon)).join('')}</ol>
      ${target?'<p>Подставь найденные вещи и цены через «Свои варианты» и перепроверь комплект перед покупкой.</p>':
        live?'<p>Перед покупкой сверь все лоты. Пока открыт план, цены и наличие могут измениться.</p>':''}
      <div class="gpFinish">${p.comparison?'':`<details><summary>Все изменения в PoB</summary>
        <div class="avChanges">${differences(a,b)}</div></details>`}
        ${p.code?'<button type="button" class="btn" id="gpCopy">Скопировать код PoB</button>':''}
      </div>
      <div id="gpFallback"></div>${slotsChecked(r)}${limitsNote(r)}`
  }
  function resistanceDetails(b){
    const r=b.base.resistance,stats=b.base.stats
    if(!Number.isFinite(r?.penalty)||!elements.every(k=>Number.isFinite(r.quests?.[k])))return ''
    const source=Number.isFinite(b.progress?.penalty)&&b.progress.penalty===r.penalty?'Client.txt':'PoB'
    const rewards=elements.map(k=>`<span>${names[k]} <b>${r.quests[k]>0?'+':''}${fmt(r.quests[k])}%</b></span>`).join('')
    const missing=elements.filter(k=>gap(stats,k)>0).map(k=>
      `<span>${names[k]} <b>${fmt(gap(stats,k))}%</b></span>`).join('')
    return `<details class="gpResistInfo"><summary>Как посчитаны сопротивления</summary>
      <div class="gpResists"><span>Штраф к стихиям · <b>${fmt(r.penalty)}%</b> · ${source}</span></div>
      <div class="gpResists"><span>Награды заданий (Quest Rewards)</span>${rewards}</div>
      <p>Штраф и награды уже учтены в расчёте PoB.</p>
      ${missing?`<div class="gpResists"><span>До капа стихий</span>${missing}</div>`:''}
    </details>`
  }
  function snapshot(b,labels){
    if(b.demo)return ''
    const source=window.characterSnapshot?.()?.source
    const types={last:'Последний импорт PoB',local:'Сохранение PoB',account:'Аккаунт PoE 2',json:'Файл JSON'}
    const kind=types[source?.mode]||'Импорт PoB'
    const stats=b.base.stats
    const res=[...elements,'ChaosResist'].filter(k=>Number.isFinite(stats[k]))
      .map(k=>`<span>${names[k]} <b>${fmt(stats[k])}%</b></span>`).join('')
    const items=Object.entries(labels).filter(([k])=>b.base.items[k]).map(([k,label])=>
      `<div><b>${esc(label)}</b><span>${esc(b.base.items[k])}</span></div>`).join('')
    return `<section class="gpSnapshot" aria-label="Исходная экипировка">
      <div class="gpOrigin">
        <span><b>${esc(b.base.skill)} · ${num(b.base.level)} ур.</b> · ${esc(kind)}<span id="gpStamp"></span></span>
        ${['last','local','account'].includes(source?.mode)?`<button type="button" class="link" id="gpRefresh">${source.mode==='last'?'Обновить из PoB':'Обновить импорт'}</button>`:''}
      </div>
      <div class="gpResists">${res}</div>
      ${resistanceDetails(b)}
      ${items?`<details><summary>Какие вещи учтены</summary><div class="gpSlots">${items}</div></details>`:''}
      <div id="gpSyncWarning" role="alert" hidden></div>
    </section>`
  }
  function showSync(){
    const host=document.getElementById('gpMount')
    const box=host?.querySelector('#gpSyncWarning')
    if(!box)return
    const src=window.characterSnapshot?.()?.source
    const issue=window.gearImportIssue?.()
    const button=host.querySelector('#gpRefresh')
    const busy=window.characterImportBusy?.()
    if(button)button.disabled=!!busy||host.getAttribute('aria-busy')==='true'
    host.querySelector('#gpStamp').textContent=src?.mode==='last'&&Number.isFinite(src.sourceTime)?
      ' · '+new Date(src.sourceTime*1000).toLocaleString('ru-RU'):''
    const text=issue?'Импорт не обновился. План и ссылки относятся к прежней экипировке. Перед покупкой обнови персонажа. '+issue:''
    if(box.textContent!==text)box.textContent=text
    box.hidden=!text
  }
  window.addEventListener('gearimportchange',showSync)
  function budgetForm(job,b,labels,icon){
    const o=job.opts
    const counts={0:'Все доступные',1:'1 вещь',2:'До 2 вещей',3:'До 3 вещей',4:'До 4 вещей',5:'До 5 вещей'}
    const fixed=k=>job.fixed.has(k)
    return `<form id="gpForm">
      <fieldset id="gpOptions">
        <div class="gpBar">
          <div class="gpLabel"><h2>План покупок</h2><button class="link" id="gpMore" type="button" aria-controls="gpAdvanced" aria-expanded="${job.advanced}">
            Настроить слоты ${icon('arrow')}</button></div>
          <div><label for="gpBudget">Бюджет на всё</label><div class="gpAmount">
            <input id="gpBudget" required inputmode="decimal" autocomplete="off" maxlength="24" value="${esc(o.budget)}">
            <select id="gpCurrency" aria-label="Валюта бюджета">${select(units,o.currency)}</select>
          </div></div>
          <div><label for="gpGoal">Приоритет</label><select id="gpGoal">${select(goals,o.goal)}</select></div>
          <div><label for="gpSource">Где искать</label><select id="gpSource">${select(sources,o.source)}</select></div>
          <button class="btn main" type="submit" id="gpRun">Подобрать комплект</button>
        </div>
        <div id="gpAdvanced" ${job.advanced?'':'hidden'}>
          <div class="gpParams"><div><label for="gpLeague">Лига на трейде</label><input id="gpLeague" maxlength="100" value="${esc(o.league)}"></div>
            <div><label for="gpCount">Сколько вещей менять</label><select id="gpCount">${select(counts,o.maxChanges)}</select></div>
            <div class="gpPresets"><button class="link" type="button" data-preset="all">Вся экипировка</button>
              <button class="link" type="button" data-preset="hands">Руки</button>
              <button class="link" type="button" data-preset="armour">Броня</button>
              <button class="link" type="button" data-preset="jewels">Украшения</button>
              <button class="link" type="button" data-preset="consumables">Пояс, флаконы и обереги</button>
              ${Object.keys(labels).some(k=>k.startsWith('Jewel '))?'<button class="link" type="button" data-preset="sockets">Самоцветы</button>':''}
              <button class="link" type="button" data-preset="rings">Только кольца</button></div>
          </div>
          <fieldset id="gpKeep"><legend>Оставить как есть</legend><div class="gpLocks">${Object.entries(labels).map(([k,label])=>
            `<label><input type="checkbox" value="${esc(k)}" ${job.locked.has(k)||fixed(k)?'checked':''} ${fixed(k)?'disabled':''}>${label}</label>`).join('')}</div>
          </fieldset>
          <p>Защищаю уникальные предметы и Unset Ring. Все цены в валюте бюджета. В Trader передаются только поисковые фильтры.</p>
        </div>
        <div class="gpTools">
          <div class="gpMeta" id="gpHint"></div>
          <button type="button" class="btn" id="gpFind" aria-controls="gpBrowse" aria-expanded="false">Ссылки на трейд</button>
        </div>
        ${b.demo?'':`<label class="gpAutoBox" id="gpAutoBox" ${o.source==='manual'?'hidden':''}>
          <input type="checkbox" id="gpAuto" ${o.autoRefresh?'checked':''}>
          <span>Повторять подбор при открытии и обновлении героя
          <small>После первого подбора сохраню эти настройки для всех героев. В режиме Trader поиск лотов запустится автоматически.</small></span></label>`}
        <details id="gpManual" ${o.source==='manual'?'':'hidden'} ${job.manualOpen?'open':''}>
          <summary>Свои вещи и цены</summary>
          <p>Скопируй вещь на английском через Ctrl+C и вставь сюда. Добавь по строке на каждый лот. PoB определит подходящие слоты. Для вещей из тайника укажи цену 0.</p>
          <div id="gpOffers"></div>
          <button type="button" id="gpAdd" class="btn">Добавить вариант</button>
        </details>
      </fieldset>
    </form>
    ${snapshot(b,labels)}
    <div id="gpProgress" role="status" aria-live="polite"></div>
    <div id="gpProblem" role="alert"></div>
    <div id="gpBrowse" hidden></div>
    <div id="gpResult" hidden></div>`
  }
  function manualForm(job,labels){
    return job.inputs.map((row,i)=>`<div class="gpOffer" data-index="${i}">
        <div><label for="gpSlot${i}">Вариант ${i+1}</label>
          <select data-field="slot" id="gpSlot${i}">${select({auto:'Авто · по вещи',...labels,Ring:'Кольцо · любое'},row.slot)}</select></div>
        <div><label for="gpCost${i}">Цена · ${units[job.opts.currency]}</label>
          <input data-field="cost" id="gpCost${i}" maxlength="24" inputmode="decimal" autocomplete="off" value="${esc(row.cost)}"></div>
        <div><label for="gpItem${i}">Текст предмета</label>
          <textarea data-field="item" id="gpItem${i}" rows="2" spellcheck="false" maxlength="32768" placeholder="Rarity: Rare">${esc(row.item)}</textarea></div>
        <button type="button" class="link" data-discard="${i}" aria-label="Удалить вариант ${i+1}">Удалить</button>
      </div>`).join('')
  }
  function hint(job,labels){
    const o=job.opts
    const open=Object.keys(labels).filter(k=>!job.locked.has(k)&&!job.fixed.has(k))
    const info=[!open.length?'Все слоты закреплены':!job.locked.size?'Вся экипировка':
      open.length<=3?open.map(k=>labels[k]).join(', '):'Доступно слотов · '+open.length]
    if(!job.locked.size&&job.fixed.size)info.push('Защищено · '+(Object.keys(labels).length-open.length))
    if(o.maxChanges&&o.maxChanges<open.length)info.push(o.maxChanges===1?'1 вещь':'До '+o.maxChanges+' замен')
    if(o.source!=='manual')info.push(o.league)
    if(job.waiting)info.push('Автоподбор в очереди')
    const source=o.source==='auto'?'Один комплект в бюджете. Без потерь по проверенным показателям PoB.':
      o.source==='manual'?'Сравню введённые цены без запроса к Trader.':'Подберу свойства и разделю бюджет между поисками. Цены не проверяются.'
    return `<span>${esc(info.join(' · '))}</span><span>${source}</span>`
  }
  async function submit(b,job,linksOnly=false){
    const o=job.opts,budget=amount(o.budget)
    if(job.busy||window.personalExport().build!==b.build)return
    stopRefresh(job)
    if(!(budget>0&&budget<=1e12)){
      job.error='Укажи общий бюджет больше нуля.'
      job.draw()
      return
    }
    const input={build:b.build,budget,currency:o.currency,goal:o.goal,league:o.league.trim(),
      locked:[...job.locked],source:linksOnly?'links':o.source,...(o.maxChanges?{maxChanges:o.maxChanges}:{})}
    if(input.source==='manual'){
      input.items=job.inputs.map(row=>({item:row.item.trim(),slot:row.slot,cost:amount(row.cost)}))
      while(input.items.length>1&&!input.items.at(-1).item&&!job.inputs[input.items.length-1].cost.trim())input.items.pop()
      if(input.items.some(i=>!i.item||!Number.isFinite(i.cost)||i.cost<0||i.cost>1e12)){
        job.error='В каждой строке нужны предмет и цена. Пустую строку можно удалить.'
        job.manualOpen=true
        job.draw()
        return
      }
    }
    if(!input.league){
      job.error='Укажи лигу в настройках слотов.'
      job.draw()
      return
    }
    if(!b.demo&&!linksOnly)try{
      const prefs={...o,budget,league:input.league}
      if(prefs.source==='manual'){
        prefs.autoRefresh=false
        delete prefs.source
      }
      if(prefs.autoRefresh)prefs.locked=input.locked
      localStorage.setItem(key,JSON.stringify(prefs))
    }catch{}
    if(input.source==='auto')lastMarket=Date.now()
    input.runId=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('')
    const active=()=>jobs.get(job.owner)===job&&window.personalExport().build===job.owner.build
    job.busy=true
    job.finding=linksOnly
    job.error=''
    job.stage=input.source==='auto'?'sync':linksOnly?'links':'scan'
    job.count=0
    job.elapsed=0
    job.expanded=true
    job.manualOpen=false
    job.draw()
    working++
    const start=performance.now()
    let polling=false
    const timer=setInterval(async()=>{
      if(!active()||!job.host.isConnected||polling)return
      job.elapsed=Math.floor((performance.now()-start)/1000)
      job.tick()
      if(job.syncing)return
      polling=true
      try{
        const {stage,count}=await api('gear-plan-progress',{runId:input.runId})
        if(active()&&job.busy&&Object.hasOwn(steps,stage)){
          job.stage=linksOnly?'links':stage
          job.count=count
          job.tick()
        }
      }catch{}finally{polling=false}
    },1250)
    try{
      if(input.source==='auto'){
        job.syncing=true
        const ok=await window.checkGearImport()
        job.syncing=false
        if(!active())return
        if(!ok||b.base.skill!==job.owner.base.skill){
          job.result=null
          throw new Error('Проверь импорт персонажа и основное умение, затем повтори автопоиск.')
        }
        b=job.owner
        input.build=b.build
        input.locked=[...job.locked]
        job.stage='scan'
        job.tick()
      }
      const result=await post('gear-plan',input)
      if(!active())return
      if(input.source==='auto'&&(result.source!=='live'||result.plan&&(!result.verified||
          !result.plan.items?.length||result.plan.items.some(i=>!i.verified||!i.url))))
        throw new Error('Trader не подтвердил все лоты. Повтори автопоиск.')
      if(result.status!=='trader'&&(result.before.level!==b.base.level||result.before.skill!==b.base.skill||
          result.before.className!==b.base.className||result.before.weaponSet!==b.base.weaponSet))
        throw new Error('Проверь актуальность импорта. Персонаж или умение изменились.')
      if(input.source==='auto'&&result.plan){
        // A large Trader search can take longer than PoB's sync interval.
        // Never sell a combination scored against superseded equipment.
        job.syncing=true
        job.stage='sync'
        job.count=0
        job.tick()
        const fresh=await window.checkGearImport()
        job.syncing=false
        if(!active())return
        if(!fresh||job.owner.build!==input.build){
          job.result=null
          throw new Error('Во время поиска изменился билд или прервалась синхронизация. Повтори автопоиск по текущим вещам.')
        }
      }
      if(linksOnly){
        job.browse=result
        job.folded=false
      }
      else{
        job.result=result
        job.folded=result.source==='live'
        if(result.searches?.length)job.browse=null
        window.rememberAdvice(job.owner,'kit',signature(job),result.source==='targets'&&result.verified?result:null)
      }
      if(result.searches?.length||result.verified&&result.source==='targets')rememberLinks(job)
    }catch(err){
      if(active()){
        job.error=err.message
        job.manualOpen=true
      }
    }finally{
      clearInterval(timer)
      working--
      job.busy=false
      job.syncing=false
      job.finding=false
      if(active()&&job.host.isConnected)job.draw()
    }
  }

  window.mountGearPlan=(host,b,helpers)=>{
    const {icon,summarize}=helpers,labels=slotLabels(b.base,helpers.labels)
    if(b.base.weaponTypes?.['Weapon 1']==='Two Hand Sword'&&!b.base.weaponTypes['Weapon 2'])
      labels['Weapon 1']=helpers.swords['Two Hand Sword']
    helpers={...helpers,labels}
    const job=jobs.get(b)||init(b,labels)
    if(job.syncing)job.locked=new Set([...job.locked].filter(k=>Object.hasOwn(labels,k)&&!job.fixed.has(k)))
    const moved=transfer?.build===b.build
    if(moved){
      Object.assign(job.opts,{budget:transfer.budget,currency:transfer.currency,
        league:transfer.league?.trim()||job.opts.league,source:b.demo?'targets':'auto',autoRefresh:false})
      job.waiting=false
      job.error=''
      job.result=null
      job.browse=null
      job.saved=null
    }
    transfer=null
    jobs.set(b,job)
    job.host=host
    const get=id=>host.querySelector('#'+id)
    host.innerHTML=budgetForm(job,b,labels,icon)
    const form=get('gpForm'),options=get('gpOptions'),result=get('gpResult')
    const manual=get('gpManual'),advanced=get('gpAdvanced'),progress=get('gpProgress')
    function offers(){
      get('gpOffers').innerHTML=manualForm(job,labels)
      get('gpAdd').disabled=job.inputs.length>=40
    }
    function browse(){
      const box=get('gpBrowse'),btn=get('gpFind')
      const previous=previousHTML(job,labels)
      box.hidden=!job.browse&&!previous
      btn.hidden=job.opts.source==='manual'||!!job.result?.searches?.length
      btn.setAttribute('aria-expanded',String(!!job.browse&&!job.folded))
      btn.textContent=job.finding?'Готовлю ссылки…':job.browse&&!job.folded?'Скрыть ссылки':job.result?.plan?'Поиск по слотам':'Ссылки на трейд'
      const content=previous+(job.browse?searchHTML(job.browse,labels)+(job.result?'':window.pobNotices(job.browse,labels)):'')
      box.innerHTML=content&&job.folded?
        `<details><summary>Сохранённые фильтры</summary>${content}</details>`:content
    }
    function edit(){
      if(job.busy)return
      stopRefresh(job)
      if(job.result){
        summarize(null)
        if(b.advice?.kit?.result)window.rememberAdvice(b,'kit',signature(job),null)
      }
      if(job.saved){
        window.rememberAdvice(b,'gearLinks',data.advisor.shopping,null)
        job.saved=null
      }
      job.result=null
      job.browse=null
      browse()
      job.error=''
      get('gpProblem').textContent=''
      result.replaceChildren()
      result.hidden=true
      window.refreshSingleTradeTip?.()
      get('gpHint').innerHTML=hint(job,labels)
      get('gpRun').textContent='Подобрать комплект'
    }
    function tick(){
      if(!job.busy)return
      const step=steps[job.stage]+(job.count?' · '+num(job.count):'')+'…'
      if(!progress.firstElementChild)progress.innerHTML='<b></b><span aria-hidden="true"></span>'
      if(progress.firstElementChild.textContent!==step)progress.firstElementChild.textContent=step
      progress.lastElementChild.textContent=num(job.elapsed)+' с'
    }
    function draw(){
      if(!host.isConnected)return
      host.toggleAttribute('data-waiting',!!job.waiting)
      get('gpHint').innerHTML=hint(job,labels)
      options.disabled=job.busy
      browse()
      get('gpProblem').textContent=job.error
      manual.open=job.manualOpen
      get('gpRun').textContent=job.busy&&!job.finding?'Проверяю…':job.result?'Подобрать заново':'Подобрать комплект'
      host.setAttribute('aria-busy',String(job.busy))
      showSync()
      job.busy?tick():progress.replaceChildren()
      result.hidden=!job.result
      if(job.result){
        result.innerHTML=`<details class="gpDisplay" ${job.expanded?'open':''}>
            <summary>Результат подбора</summary><div id="gpDetails">${reportHTML(job.result,helpers)}</div>
          </details>`
        result.firstElementChild.ontoggle=e=>{job.expanded=e.target.open}
        const upgrade=get('gpUpgradeTrader'),note=get('gpTraderNote')
        if(upgrade){
          upgrade.disabled=!!(job.busy||job.updating)
          if(job.traderNotice)note.textContent=job.traderNotice
          upgrade.onclick=async()=>{
            if(job.busy||job.updating||!confirm('Обновить дополнение в Classes/TradeQuery.lua установленного PoB 2? Исходная резервная копия сохранится. После обновления перезапусти PoB.'))return
            job.updating=true
            upgrade.disabled=true
            try{
              const {state}=await post('pob-trader',{action:'update'})
              if(state==='restart')job.traderNotice='Дополнение готово. Перезапусти PoB, открой билд и повтори автопоиск.'
              else job.error=state==='unsupported'?'Не удалось проверить версию дополнения или резервную копию. Файлы не изменены.':traderHelp(state)
            }catch(err){job.error=err.message}
            finally{job.updating=false;job.draw()}
          }
        }
      }else result.replaceChildren()
      summarize(summary(job.result,labels))
      window.refreshSingleTradeTip?.()
    }
    job.draw=draw
    job.tick=tick
    form.onsubmit=e=>{e.preventDefault();submit(b,job)}
    manual.ontoggle=()=>{job.manualOpen=manual.open}
    form.oninput=e=>{
      const target=e.target,o=job.opts
      if(target.id==='gpAuto'){
        o.autoRefresh=target.checked
        if(!o.autoRefresh){
          stopRefresh(job)
          disableSavedRefresh()
          get('gpHint').innerHTML=hint(job,labels)
          window.refreshSingleTradeTip?.()
        }else if(job.result){
          // Keep the validated, currently displayed budget without an
          // extra market call when the user has just run this search.
          try{localStorage.setItem(key,JSON.stringify({...o,budget:amount(o.budget),locked:[...job.locked]}))}catch{}
        }
        return
      }
      const fields={gpGoal:'goal',gpBudget:'budget',gpCurrency:'currency',gpSource:'source',gpCount:'maxChanges',gpLeague:'league'}
      if(target.dataset.field){
        const index=Number(target.closest('[data-index]').dataset.index)
        job.inputs[index][target.dataset.field]=target.value
      }else if(target.type==='checkbox'){
        target.checked?job.locked.add(target.value):job.locked.delete(target.value)
      }else if(fields[target.id]){
        o[fields[target.id]]=target.id==='gpCount'?Number(target.value):target.value
        if(target.id==='gpCurrency')offers()
        if(target.id==='gpSource'){
          manual.hidden=o.source!=='manual'
          if(get('gpAutoBox'))get('gpAutoBox').hidden=!manual.hidden
          if(!manual.hidden){
            manual.open=job.manualOpen=true
            o.autoRefresh=false
            if(get('gpAuto'))get('gpAuto').checked=false
            if(!b.demo)disableSavedRefresh()
          }
        }
      }
      edit()
    }
    host.onclick=async e=>{
      const btn=e.target.closest('button')
      if(!btn||job.busy)return
      if(btn.id==='gpRefresh'){
        await window.refreshGearImport?.()
        return
      }
      if(btn.id==='gpFind'){
        if(job.browse&&job.folded){
          job.folded=false
          browse()
        }else if(job.browse){
          job.browse=null
          rememberLinks(job)
          browse()
        }else await submit(b,job,true)
        return
      }
      if(btn.id==='gpMore'){
        job.advanced=!job.advanced
        advanced.hidden=!job.advanced
        btn.setAttribute('aria-expanded',String(job.advanced))
      }
      if(btn.dataset.preset){
        const presets={all:()=>true,hands:k=>k.startsWith('Weapon '),rings:k=>k.startsWith('Ring '),
          consumables:k=>Object.hasOwn(supplies,k)||k==='Belt',sockets:k=>k.startsWith('Jewel '),
          jewels:k=>k.startsWith('Ring ')||k==='Amulet'||k==='Belt',armour:k=>['Helmet','Gloves','Boots','Body Armour'].includes(k)}
        job.locked.clear()
        for(const box of get('gpKeep').querySelectorAll('input:not(:disabled)')){
          box.checked=!presets[btn.dataset.preset](box.value)
          if(box.checked)job.locked.add(box.value)
        }
        edit()
      }
      if(btn.id==='gpAdd'||btn.hasAttribute('data-discard')){
        if(btn.id==='gpAdd')job.inputs.push(blank())
        else job.inputs.splice(Number(btn.dataset.discard),1)
        if(!job.inputs.length)job.inputs.push(blank())
        offers()
        edit()
        get('gpSlot'+Math.min(Number(btn.dataset.discard??job.inputs.length-1),job.inputs.length-1))?.focus()
      }
      if(btn.id==='gpCopy'&&job.result?.plan?.code){
        const code=job.result.plan.code
        try{
          await navigator.clipboard.writeText(code)
          toast('Код комплекта скопирован')
        }catch{
          const field=get('gpFallback')
          if(!field)return
          field.innerHTML='<textarea aria-label="Код PoB" readonly rows="2"></textarea>'
          field.firstElementChild.value=code
          field.firstElementChild.select()
          toast('Нажми Ctrl+C, чтобы скопировать код')
        }
      }
    }
    offers()
    draw()
    scheduleRefresh(b,job)
    if(moved)requestAnimationFrame(()=>{
      if(host.isConnected){
        host.scrollIntoView({block:'center'})
        get('gpBudget').focus({preventScroll:true})
      }
    })
  }
})()
