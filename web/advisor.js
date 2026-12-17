// One view per accepted PoB snapshot. Looking at another stage of the
// leveling guide never changes the character used for any of the advice.
'use strict';
(() => {
  const jobs=new WeakMap()
  const attributes={Str:'Сила',Dex:'Ловкость',Int:'Интеллект'}
  const attrName={Strength:attributes.Str,Dexterity:attributes.Dex,Intelligence:attributes.Int}
  const metrics={TotalDPS:'DPS',TotalEHP:'Эффективное здоровье',Life:'Здоровье',EnergyShield:'Энерг. щит',
    EffectiveMovementSpeedMod:'Скорость бега',FireResist:'Огонь',ColdResist:'Холод',LightningResist:'Молния',
    ChaosResist:'Хаос',...attributes,SpiritUnreserved:'Свободный дух',ManaUnreserved:'Свободная мана',
    HitChance:'Шанс попадания',ManaCostPerSecond:'Расход маны/с',ManaRegen:'Восстановление маны/с',LifeRegen:'Восстановление здоровья/с'}
  const roles={damage:'Урон',defence:'Защита',utility:'Утилити',attribute:'Атрибут'}
  const fixed=(n,d=1)=>Number.isFinite(n)?num(Number(n.toFixed(d))):'—'
  const relative=(n,suffix='%')=>(n>0?'+':'')+fixed(n)+suffix
  function roleTags(list){
    return [...new Set(list)].filter(r=>Object.hasOwn(roles,r)).map(r=>`<span class="avTag ${r}">${roles[r]}</span>`).join('')
  }
  window.passivePurpose=action=>roleTags(action.purposes||[])
  function highlight(row,report){
    const value=row.values[row.strongest]
    if(row.strongest==='resists')return relative(value,' п. п.')+' к сопротивлениям'
    // Eligibility counts only the gap closed. Display the full stat change,
    // just like the expanded comparison, even if the new roll exceeds it.
    if(row.strongest==='attributes')return Object.keys(row.gained).map(k=>
      attributes[k]+' +'+num(row.after[k]-report.before.stats[k])).join(' · ')
    if(row.strongest==='speed')return relative(value,' п. п.')+' к бегу'
    return relative(value)+' '+(row.strongest==='TotalEHP'?'EHP':metrics[row.strongest==='pool'?row.pool:row.strongest])
  }
  function display(key,value){
    if(key==='EffectiveMovementSpeedMod')return fixed(value*100)+'%'
    return fixed(value)+(key.endsWith('Resist')||key==='HitChance'?'%':'')
  }
  function costs(row){
    const losses=['TotalDPS','TotalEHP','pool','speed'].filter(key=>row.values[key]<=-.1).map(key=>{
      if(key==='speed')return relative(row.values[key],' п. п.')+' к бегу'
      return relative(row.values[key])+' '+(key==='TotalEHP'?'EHP':metrics[key==='pool'?row.pool:key])
    })
    return losses.length?`<span class="avLoss">${esc(losses.join(' · '))}</span>`:''
  }
  function differences(before,after){
    return Object.entries(metrics).map(([k,label])=>{
      const a=before[k],b=after[k]
      if(!Number.isFinite(a)||!Number.isFinite(b)||display(k,a)===display(k,b))return ''
      const better=k==='ManaCostPerSecond'?b<a:b>a
      return `<div>${label}<span>${display(k,a)} → <b class="${better?'add':'remove'}">${display(k,b)}</b></span></div>`
    }).join('')
  }
  function manaNotice(before,after){
    const initial=window.manaBudget(before),next=window.manaBudget(after)
    if(next.missing<.1||next.missing<initial.missing+.1)return ''
    return `<p class="warm avMana">При непрерывном использовании умения в PoB
      расход · ${fixed(next.cost)}/с, восстановление · ${fixed(next.gain)}/с.
      Нехватка · ${fixed(initial.missing)} → ${fixed(next.missing)} маны/с. Проверь флакон и источники восстановления.</p>`
  }
  function tradePrefs(){
    const defaults={league:data.advisor.league}
    try{
      const prefs=JSON.parse(localStorage.getItem('atlas.pobTrader.v1'))
      if(!prefs?.automatic||!prefs.league?.trim())return defaults
      const {league,budget,currency}=prefs
      return prefs.priceMode==='unlimited'||!(+budget>0)?{league}:{league,budget:+budget,currency}
    }catch{return defaults}
  }
  // Keep the original text in the engine report for verification. Only
  // render a group breakdown if it accounts for the complete PoB count.
  window.pobNotices=(report,labels={'Weapon 1':'Правая рука','Weapon 2':'Левая рука'},folded=false)=>{
    const warnings=[...new Set([...(report.reasons||[]),...(report.warnings||[])])]
    const notes=warnings.filter(x=>x!=='Есть предупреждения PoB.'||warnings.length===1)
    if(!notes.length)return ''
    const message=text=>{
      const after=report.verified&&report.plan?.after
      const fixed=after&&Object.keys(attributes).find(k=>text.startsWith('Комплект — '+attributes[k]+' ')&&
        report.before?.stats?.[k]<report.before.stats['Req'+k]&&after[k]>=after['Req'+k])
      if(fixed)return `<p><b>${attributes[fixed]}</b> · до замены ${num(report.before.stats[fixed])} / ${num(report.before.stats['Req'+fixed])}.
        В примерке требование выполнено · ${num(after[fixed])} / ${num(after['Req'+fixed])}.</p>`
      const count=/^You have too many gem groups allocated\. Max allowed is (\d+)\. You have (\d+) non-item\/non-granted gem groups allocated\.$/.exec(text)
      if(count){
        const groups=report.before?.skillGroups
        const list=groups?.length===+count[2]?`<details class="avGroups"><summary>Какие группы учёл PoB</summary>
          <ul>${groups.map(g=>`<li>№${num(g.index)} · ${esc(g.name)}${g.main?' <b>· основная</b>':''}${g.sets?.length?' · набор '+g.sets.map(num).join(', '):''}</li>`).join('')}</ul></details>`:''
        return `<div class="avGroupNote"><p><b>Группы умений · ${count[2]} при лимите ${count[1]}</b>
          <span>В PoB → Skills проверь дубли и запасные связки во всех наборах оружия. Камни поддержки отдельно не считаются.</span></p>${list}</div>`
      }
      const mod=/^[^,\n]+, ([^,\n]+) — PoB [^«“]+[«“](.+)[»”] (?:[^«“]+)\.$/.exec(text)
      if(mod&&Object.hasOwn(labels,mod[1])){
        const slot=esc(labels[mod[1]]),line=esc(mod[2])
        if(mod[2]==='Purifies on Killing Blow'&&/^Weapon [12]$/.test(mod[1]))
          return `<p><b>${slot} · ${line}</b> <span>PoB не учитывает этот эффект при убийстве. Остальные свойства меча рассчитываются отдельно.</span></p>`
        return `<p><b>${slot}</b> · PoB пропустил свойство «${line}». Проверь эту строку в импорте.</p>`
      }
      return `<p>${esc(text)}</p>`
    }
    const body=`<div class="avWarnings">${notes.map(message).join('')}</div>`
    return folded?`<details class="avWarningDetails"><summary>Предупреждения PoB · ${num(notes.length)}</summary>${body}</details>`:body
  }
  function gearPanel(report,labels,icon){
    const {upgrades,before,thresholds:t,protected:locked}=report
    const major=upgrades.filter(row=>row.major).length
    const cap=report.budget?num(report.budget)+' '+report.currency:'без ограничения цены'
    const req=report.rankGoal||report.nextRank
    const gaps=req&&Object.keys(attributes).filter(k=>req[k.toLowerCase()]>before.stats[k])
    const row=(item,i)=>{
      const slot=labels[item.slot]||item.slot
      const url=item.url?.startsWith('https://www.pathofexile.com/trade2/search/poe2/')?item.url:null
      return `<details class="avSwap" ${i===0&&item.major?'open':''}>
        <summary><span class="avItemIcon">${window.gameIcon('item',item.base,'avThumb')||icon('gear')}</span>
          <span><b>${esc(slot)} · ${esc(item.base)}</b><small>${item.current?esc(item.current):'Слот свободен'}${item.currentLevel?' · ilvl '+num(item.currentLevel):''} → ${item.current===item.base?'Та же база с новыми свойствами':esc(item.base)}</small></span>
          <strong class="${item.major?'add':''}">${esc(highlight(item,report))}${costs(item)}</strong>${icon('arrow')}</summary>
        <div class="avComparison">
          <div><h4>Какие свойства искать</h4>
            ${item.implicit.map(line=>`<div class="avImplicit">${esc(line)}</div>`).join('')}
            ${item.mods.map(line=>`<div>${esc(line)}</div>`).join('')}
          </div>
          <div><h4>Что изменится в PoB</h4><div class="avChanges">${differences(before.stats,item.after)}</div>
            ${manaNotice(before.stats,item.after)}</div>
        </div>
        <div class="avActions">${url?textLink(url,'Похожие на трейде'):''}
          <button type="button" class="btn" data-sim="${i}">Сравнить в Минмаксе</button>
        </div>
      </details>`
    }
    return `<div class="avExplanation">
        <h3>${major?'Что искать сейчас':report.reasons?.length?'Проверь импорт':'Сравнение с текущими вещами'}</h3>
        <p>${esc(before.skill)} · ${levelText(before.level)} · ${num(report.screened)} вариантов · ${num(report.evaluated)} полных проверок в PoB</p>
        ${report.disabled?'<p class="warm">Основное умение недоступно. Проверь оружие и камни в PoB.</p>':''}
        <p>Каждая примерка меняет одну вещь. После покупки обнови билд перед следующей заменой. Наличие и цену проверяй на трейде.</p>
        <p class="lvFine">${esc(report.league)} · ${esc(cap)} · <a class="link" href="#optimizer/trade">Настроить поиск объявлений →</a></p>
        ${gaps?.length?`<p class="warm">Камень · ранг ${req.rank} · ещё ${gaps.map(k=>attributes[k]+' +'+num(req[k.toLowerCase()]-before.stats[k])).join(' · ')}</p>`:''}
        ${window.pobNotices(report,labels,!report.reasons?.length)}
      </div>
      ${upgrades.slice(0,major).map(row).join('')}
      ${major<upgrades.length?`<details class="avMinor"><summary>Небольшие улучшения · ${upgrades.length-major}</summary>
        ${upgrades.slice(major).map((u,i)=>row(u,i+major)).join('')}</details>`:''}
      ${!upgrades.length&&!report.reasons?.length?'<p>Среди проверенных вариантов нет подходящей замены. Можно сравнить конкретный предмет в Минмаксе.</p>':''}
      ${locked.length?`<p class="lvFine">Сохранены уникальные вещи · ${locked.map(s=>esc(labels[s]||s)).join(', ')}</p>`:''}
      <details class="avMethod"><summary>Когда стоит менять вещь</summary>
        <p>Порог совета — от ${t.TotalDPS}% DPS, ${t.TotalEHP}% эффективного здоровья, ${t.pool}% здоровья или щита, ${t.resists} п. п. сопротивлений в сумме,
          ${t.speed} п. п. скорости бега или ${t.attributes} единиц недостающих атрибутов для камня.</p>
        <p>Примеряем редкие вещи доступного уровня со средними значениями свойств. Отсекаем варианты, которые снижают проверенные показатели PoB. Для подбора реальных лотов открой «План покупок».</p>
      </details>`
  }
  window.rebindGearScan=(previous,next)=>{
    const job=jobs.get(previous)
    if(!job)return
    jobs.delete(previous)
    if(next){
      job.owner=next
      jobs.set(next,job)
    }else clearTimeout(job.timer)
  }
  function requestGear(b,job){
    clearTimeout(job.timer)
    job.pending=true
    job.error=''
    const active=()=>jobs.get(job.owner)===job&&window.personalExport().build===b.build
    async function run(){
      if(!active()||!job.root.isConnected){job.pending=false;return}
      if(document.hidden||window.characterImportBusy?.()){
        job.timer=setTimeout(run,1200)
        return
      }
      try{
        const result=await post('build-upgrades',{build:b.build,...job.prefs})
        if(!active())return
        if(result.before.level!==b.base.level||result.before.skill!==b.base.skill||
            result.before.className!==b.base.className||result.before.weaponSet!==b.base.weaponSet)
          throw new Error('Проверь актуальность импорта. Персонаж или умение изменились.')
        job.result=result
        window.rememberAdvice(job.owner,'gear',job.prefs,result)
        if(!b.base.profile)window.dispatchEvent(new Event('mapprofilechange'))
      }catch(error){
        if(!active())return
        if(error.status===429&&job.attempts<8){
          job.attempts++
          job.timer=setTimeout(run,Math.min(job.attempts*1800,7000))
          return
        }
        job.error=error.message
      }
      job.pending=false
      if(job.root.isConnected)job.draw()
    }
    job.timer=setTimeout(run,180)
  }
  function effects(row,report){
    const gains=[]
    if(Number.isFinite(row.combined))gains.push(relative(row.combined)+' DPS · две роли')
    else if(report?.base.TotalDPS>0&&row.delta.TotalDPS)gains.push(relative(100*row.delta.TotalDPS/report.base.TotalDPS)+' DPS')
    if(Number.isFinite(row.ehp)&&row.ehp)gains.push(relative(row.ehp)+' EHP')
    else if(!report?.roles&&report?.base.TotalEHP>0&&row.delta.TotalEHP)gains.push(relative(100*row.delta.TotalEHP/report.base.TotalEHP)+' EHP')
    return gains.join(' · ')
  }
  function stepEffect(action,previous,report){
    const changes=[]
    function note(value,label,suffix='%'){
      if(Number.isFinite(value)&&Math.abs(value)>=.05)changes.push(`<span class="${value>0?'add':'remove'}">${relative(value,suffix)} ${label}</span>`)
    }
    for(const [key,paired,label] of [['TotalDPS','combined','DPS'],['TotalEHP','ehp','EHP']]){
      const start=report.roles?100:report.base[key]
      const old=report.roles?previous?.[paired]:previous?.delta[key]
      const next=report.roles?action[paired]:action.delta[key]
      const before=start+(old||0)
      if(before>0)note(100*(next-(old||0))/before,label)
    }
    if(!report.roles){
      for(const key of ['EffectiveMovementSpeedMod','HitChance','ManaRegen','LifeRegen','Str','Dex','Int']){
        const change=action.delta[key]-(previous?.delta[key]||0)
        const speed=key==='EffectiveMovementSpeedMod'
        note(speed?100*change:change,metrics[key],speed||key==='HitChance'?' п. п.':'')
      }
    }
    return changes.length?`<small class="avStepGain">PoB · ${changes.join(' · ')}</small>`:''
  }
  function forecast(m,icon){
    const p=m.planned||m.route,first=p?.actions?.[0]||p?.path?.[0]
    if(!first)return {title:m.planNote||m.report||m.route?'Проверь дерево':'Строю маршрут…',
      note:esc(m.planNote||m.report?.reasons?.[0]||m.route?.reason||'Ищу ближайшие узлы от уже взятых пассивок.')}
    const verified=!!m.planned
    const prefix=first.op==='refund'?'Верни очко · ':first.op==='attribute'?'Смени атрибут · ':''
    const title=prefix+(attrName[first.attr]||first.name)
    const source=first.fromName||p.fromName
    const path=`${source?'От '+esc(source)+' · ':''}${num(p.points??p.path.length)} очк.${p.goal&&p.goal!==title?' → '+esc(p.goal):''}`
    if(!verified)return {title,note:`${path}<span class="avPending">${m.planNote||m.report?'Путь без проверки PoB':'Предварительно · считаю эффект в PoB…'}</span>`}
    const roles=roleTags(p.actions.flatMap(a=>a.purposes||[]))
    return {title,art:icon(first,m.a.className),note:`${path}<span class="avEffects">${p.provisional?'Предварительно · ':''}${effects(p,m.report)}</span>${roles}`}
  }

  function roadMap(m,icon,stage){
    const p=m.planned,r=m.report
    const more=`<button type="button" class="btn" data-jump="lvPath">Настройки и другие пути</button>`
    if(!p){
      const fallback=m.route?.path.length?window.passiveStepMap(m.route):''
      return `<h3>${r||m.planNote?'Проверь дерево':'Пока без проверки PoB'}</h3>
        <p>${esc(m.planNote||r?.reasons?.[0]||m.route?.reason||'Ищу ближайшие узлы от уже взятых пассивок.')}</p>${fallback}${more}`
    }
    const chunks=[]
    for(let i=0;i<p.actions.length;i+=r.interval||5)chunks.push(p.actions.slice(i,i+(r.interval||5)))
    const steps=chunks[stage]||chunks[0]
    const numbers=new Map(p.path.map((n,i)=>[n.id,i+1]))
    const map=window.passiveStageMaps(p,steps)
    const skill=r.roles?.map(role=>role.skill).join(' / ')||r.currentSkill||m.a.skill
    return `<h3>${p.points} очк. вперёд · ${esc(skill)}</h3>
      ${r.skill&&r.skill!==skill&&!r.roles?`<p>Цель · ${esc(r.skill)}</p>`:''}
      <p>На вкладках — прирост от текущего билда. В списке — эффект отдельного шага в PoB. Уровень и экипировка фиксированы.</p>
      ${p.provisional?'<p class="warm">Предварительный прогноз. Перед распределением очков проверь предупреждения PoB.</p>':''}
      <div class="avChapters" role="group" aria-label="Этапы маршрута">${chunks.map((chunk,i)=>{
        const n=i*(r.interval||5)
        const last=chunk.at(-1)
        return `<button type="button" data-chapter="${i}" aria-pressed="${chunk===steps}">
          <b>Шаги ${n+1}–${n+chunk.length}</b><span>${effects(last,r)||esc(attrName[last.attr]||last.name)}</span></button>`
      }).join('')}</div>
      <div class="avRoad">
        <ol class="avPath">${steps.map(a=>`<li><span>${a.op==='add'?numbers.get(a.id):a.op==='refund'?'−':'↔'}</span>
          ${icon(a,m.a.className)||'<i></i>'}<div>
            <small>${a.op==='add'?'От '+esc(a.fromName):a.op==='refund'?'Вернуть очко':'Сменить атрибут'} · №${a.id}</small>
            <a class="link" href="${go(a.graphId)}">${esc(attrName[a.attr]||a.name)} ↗</a> ${window.passivePurpose(a)}
            <p>${a.stats.map(esc).join(' · ')}</p>
            ${stepEffect(a,p.actions[p.actions.indexOf(a)-1],r)}
          </div></li>`).join('')}</ol>
        <div class="avDiagram">${map}
          ${steps.some(a=>a.op!=='add')?'<p class="warm">Возврат и смена атрибута могут стоить золота.</p>':''}
        </div>
      </div>
      <div class="avActions">${more}<a class="link" href="#campaign">Проверить очки кампании →</a></div>`
  }

  window.advisorMapBase=b=>b.base.profile?b.base:
    (jobs.get(b)?.result||window.readAdvice(b,'gear',tradePrefs()))?.before||b.base

  window.renderAdvisor=(root,b,m,{icon,labels,swords,passiveIcon})=>{
    const a=b.base
    const prefs=tradePrefs()
    let job=jobs.get(b)
    if(!job||JSON.stringify(job.prefs)!==JSON.stringify(prefs)){
      clearTimeout(job?.timer)
      job={owner:b,prefs,attempts:0,result:window.readAdvice(b,'gear',prefs)}
      jobs.set(b,job)
    }
    function mapModel(){
      // Refresh older imports which predate damage profiles on the first scan.
      return window.waystoneAdvice(window.advisorMapBase(b),b.adaptive?.focus,m.target?.items)
    }
    let maps=mapModel(),chapter=0,displayedRoute,shopping
    const get=id=>root.querySelector('#'+id)
    const head=(key,symbol,label,action)=>`<div class="avCard" id="av${key}">
       <h2>${icon(symbol)}${label}</h2>
       <div class="avSummary" aria-live="polite"></div>
       <button class="avToggle" type="button" data-advice="${key}" aria-controls="av${key}Body" aria-expanded="false">${action}${icon('arrow')}</button>
      </div>`
    root.innerHTML=`<div id="avPrep" hidden></div>
      <div class="avOverview">
        ${head('Gear','gear','Экипировка','Все замены')}
        ${head('Tree','tree','Следующее очко','Маршрут на дереве')}
        ${head('Maps','goal','Карты и фарм','Выбрать карту и проверить моды')}
      </div>
      <section id="avGearBody" class="avBody" aria-label="Замены экипировки" hidden></section>
      <section id="avTreeBody" class="avBody" aria-label="Порядок пассивок" hidden></section>
      <section id="avMapsBody" class="avBody" aria-label="Свойства карт и фарм" hidden></section>
      ${data.advisor.shopping?'<section id="gpMount" aria-label="План покупок"></section>':''}`
    function fill(key,{title,note,art='',gain=''}){
      const target=get('av'+key).querySelector('.avSummary')
      target.innerHTML=`<div class="avLead">${art}<b>${esc(title)}</b>${gain?`<strong class="add">${esc(gain)}</strong>`:''}</div>
        <div class="avNote">${note}</div>`
    }
    function gear(){
      const r=job.result
      const prep=maps.early?maps.gap:'Экипировка для карт · '+maps.gap
      if(job.error)return {title:'Примерка не завершена',note:esc(prep)}
      if(!r){
        const w=a.gear?.['Weapon 1']
        const weapon=w&&a.profile?.attack&&(w.rarity==='NORMAL'||w.rarity==='MAGIC'&&w.level<a.level-10)
        const free=['Ring 1','Ring 2','Amulet','Boots'].find(slot=>!a.items[slot])
        const hint=weapon?'Проверь оружие · '+a.items['Weapon 1']:free?'Свободный слот · '+labels[free]:prep
        return {title:hint,note:`${hint===prep?'':esc(prep)}<span class="avPending">Сравниваю вещи в PoB…</span>`}
      }
      const first=r.upgrades?.[0]
      const gap=Object.keys(attributes).find(k=>a.stats[k]<a.stats['Req'+k])
      if(gap){
        const free=['Amulet','Ring 1','Ring 2','Belt'].find(slot=>!a.items[slot])
        return {title:attributes[gap]+' · +'+num(a.stats['Req'+gap]-a.stats[gap]),
          note:'Сначала выполни требования текущей экипировки и камней.'+
            (free?`<span class="avSim">Ищи бонус к атрибуту · ${esc(labels[free]||free)} · слот свободен</span>`:'')}
      }
      if(r.disabled||r.reasons?.length)return {title:'Проверь импорт',note:r.disabled?
        'Основное умение недоступно. Проверь оружие и камни в PoB.':'Открой предупреждения или перейди к поиску в плане покупок.'}
      if(!first?.major)return {title:!r.evaluated?'Нет проверенной замены':'С покупкой можно подождать',
        note:`${first?'Лучший вариант · '+esc(highlight(first,r))+'<br>':'По результатам локальной примерки.<br>'}${esc(prep)}`}
      const itemType=a.weaponTypes?.[first.slot]
      const slot=swords[itemType]||labels[first.slot]||first.slot
      const others=r.upgrades.slice(1).filter(u=>u.major)
      const damage=first.strongest!=='TotalDPS'&&others.filter(u=>u.values.TotalDPS>=r.thresholds.TotalDPS)
        .sort((a,b)=>b.values.TotalDPS-a.values.TotalDPS)[0]
      const next=damage||others.find(u=>u.strongest!==first.strongest)||others[0]
      const second=next&&(swords[a.weaponTypes?.[next.slot]]||labels[next.slot]||next.slot)
      const extra=next&&(damage?relative(next.values.TotalDPS)+' DPS':highlight(next,r))
      const change=first.current===first.base?'Та же база с новыми свойствами · '+esc(first.base):
        first.current?esc(first.current)+' → '+esc(first.base):'Свободный слот → '+esc(first.base)
      return {title:slot,art:window.gameIcon('item',first.base,'avThumb'),gain:highlight(first,r),
        note:`${change}${costs(first)}<span class="avSim">${r.provisional?'Предварительно · PoB':'Примерка в PoB'}${next?' · '+esc(second)+' '+esc(extra):''}</span>`}
    }
    function showPrep(){
      const bar=get('avPrep')
      if(a.level<maps.first-10)return
      const key=maps.weak.key+'Resist'
      const choices=job.result?.upgrades.filter(u=>u.major&&u.after[key]>maps.weak.value)||[]
      const best=!shopping&&choices.sort((a,b)=>b.after[key]-a.after[key])[0]
      const label=maps.early?'Готовься к первым картам':a.level<maps.first+10&&!maps.covered?'Пора подбирать вещи для раннего эндгейма':'Экипировка для карт'
      const target=maps.early?maps.prep:'T1 · '+levelText(maps.first)
      const effect=shopping?.after&&maps.weak.text?' → '+num(shopping.after[key])+'% · комплект (PoB)':
        best?' → '+num(best.after[key])+'% · '+esc(best.base)+' (PoB)':''
      bar.hidden=false
      bar.innerHTML=`<b>${label}</b><span>${target}</span><span>${maps.weak.text&&effect?maps.weak.text:maps.gap}${effect}</span>`
    }
    function showRoute(){
      fill('Tree',forecast(m,passiveIcon))
      const body=get('avTreeBody')
      if(displayedRoute!==m.planned){chapter=0;displayedRoute=m.planned}
      if(!body.hidden)body.innerHTML=roadMap(m,passiveIcon,chapter)
    }
    function showGear(){
      showPrep()
      fill('Gear',shopping||gear())
      get('avGear').querySelector('h2').innerHTML=icon('gear')+(shopping?'Комплект по бюджету':job.result?.upgrades[0]?.major?'Что заменить сейчас':'Экипировка')
      get('avGear').querySelector('.avToggle').innerHTML=(shopping?'Замены по одному слоту':'Все замены')+icon('arrow')
      get('avGear').setAttribute('aria-busy',String(!!job.pending))
      get('avGearBody').innerHTML=job.result?gearPanel(job.result,labels,icon):
        `<h3>${maps.early?'Что улучшить сейчас':'Вещи для первых карт'}</h3>
         <p>${esc(maps.prep)} ${esc(maps.gap)}.</p>
         ${job.error?`<p class="warm">${esc(job.error)}</p><button class="btn" type="button" data-retry>Повторить примерку</button>`:
          '<p role="status">Подбираю редкие вещи доступного уровня. PoB сравнит изменения в каждом слоте.</p>'}`
    }
    function showMaps(){
      fill('Maps',{title:maps.headline,note:`<div>${esc(maps.short)}</div>
        <div class="avPick add">Ищи · ${esc(maps.bonus.title)}${maps.term(maps.bonus.id)}</div>
        <div class="avPick remove">Пропускай · ${esc(maps.skip.title)}${maps.term(maps.skip.id)}</div>`})
      const body=get('avMapsBody')
      const paste=get('avStone')
      const focused=body.contains(document.activeElement)?document.activeElement.id:''
      const choice=get('avUnique')?.value
      const expanded=body.querySelector('.avFarmMore')?.open
      body.innerHTML=maps.details()
      const target=get('avUnique')
      if(expanded)body.querySelector('.avFarmMore').open=true
      if(target){
        target.value=choice||''
        target.onchange=()=>{get('avDrop').innerHTML=maps.drop(target.value)}
        if(target.value)target.onchange()
      }
      const field=get('avStone')
      window.bindWaystone(field,value=>{get('avCheck').innerHTML=maps.check(value)})
      if(paste){
        field.value=paste.value
        field.oninput()
        field.setSelectionRange(paste.selectionStart,paste.selectionEnd)
      }
      if(focused)get(focused)?.focus({preventScroll:true})
    }
    function toggle(key){
      const body=get('av'+key+'Body')
      const open=body.hidden
      for(const btn of root.querySelectorAll('[data-advice]')){
        const visible=open&&btn.dataset.advice===key
        btn.setAttribute('aria-expanded',String(visible))
        get('av'+btn.dataset.advice+'Body').hidden=!visible
      }
      if(open&&key==='Tree')showRoute()
      if(open&&body.getBoundingClientRect().top>window.innerHeight-180)body.scrollIntoView({block:'start'})
    }
    root.onclick=e=>{
      const btn=e.target.closest('button')
      if(!btn)return
      if(btn.dataset.advice)toggle(btn.dataset.advice)
      if(btn.dataset.chapter!==undefined){
        chapter=Number(btn.dataset.chapter)
        showRoute()
        root.querySelector('[data-chapter][aria-pressed=true]')?.focus({preventScroll:true})
      }
      if(btn.hasAttribute('data-retry')&&!job.pending){
        job.attempts=0
        requestGear(b,job)
        showGear()
      }
      if(btn.dataset.sim!==undefined){
        const row=job.result.upgrades[Number(btn.dataset.sim)]
        if(row)window.fromCalculator({build:b.build,item:row.item,slot:row.slot,demo:!!b.demo})
      }
    }
    job.root=root
    job.draw=()=>{
      if(job.result&&!a.profile){maps=mapModel();showMaps()}
      showGear()
    }
    if(!job.pending&&!job.result&&!job.error)requestGear(b,job)
    showGear()
    showRoute()
    showMaps()
    if(get('gpMount'))window.mountGearPlan(get('gpMount'),b,{labels,icon,swords,differences,manaNotice,
      summarize:value=>{shopping=value;showGear()}})
    return {showRoute}
  }
})()
