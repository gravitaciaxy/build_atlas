// Plans are specific to one accepted character snapshot and one destination.
// Persist only the search settings. A new import always needs a new PoB run.
'use strict';
(() => {
  const cache=new WeakMap()
  const key='build-atlas:planner:1'
  let busy=false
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

  const metrics={TotalDPS:'DPS',Life:'Здоровье',EnergyShield:'Энерг. щит',TotalEHP:'EHP',
    Str:'Сила',Dex:'Ловкость',Int:'Интеллект',
    LightningResist:'Молния',ColdResist:'Холод',FireResist:'Огонь',ChaosResist:'Хаос',ManaCost:'Расход маны',
    ReqStr:'Требуется силы',ReqDex:'Требуется ловкости',ReqInt:'Требуется интеллекта'}
  const attributes={Strength:'Сила',Dexterity:'Ловкость',Intelligence:'Интеллект'}
  const attr=name=>esc(attributes[name]||name)
  const citation=s=>/^https:\/\//i.test(s.url)?textLink(s.url,s.source):esc(s.source)
  function changes(delta){
    const values=Object.entries(metrics).filter(([k])=>Number.isFinite(delta?.[k])&&Math.abs(delta[k])>=.001)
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
  function branchMaps(p){
    if(!p.edges?.length)return window.passiveStepMap(p)
    const roots=new Map(),parts=new Map(),numbers=new Map()
    p.edges.forEach(([parent,id],i)=>{
      const start=roots.get(parent)??parent
      roots.set(id,start)
      numbers.set(id,i+1)
      if(!parts.has(start))parts.set(start,[])
      parts.get(start).push([parent,id])
    })
    if(parts.size===1)return window.passiveStepMap(p)
    return `<div class="planMaps">${[...parts].map(([fromId,edges])=>{
      const start=p.map.nodes.find(n=>n.id===fromId)
      const path=p.path.filter(n=>roots.get(n.id)===fromId)
      const fromName=start.name,goal=path.at(-1).name
      const map=window.passiveStepMap({...p,fromId,fromName,goal,edges,path,numbers,compact:true})
      return `<div><b>${esc(fromName)} → ${esc(goal)}</b>${map}</div>`
    }).join('')}</div>`
  }

  function action(a,asc,number,passiveIcon,parent){
    const name=a.graphId?`<a href="${go(a.graphId)}">${esc(a.name)} ↗</a>`:esc(a.name)
    const add=a.op==='add'
    const title=add?`Взять ${name}${a.attr?' · '+attr(a.attr):''}`:
      a.op==='refund'?`Вернуть очко · ${name}`:`Сменить атрибут · ${attr(a.previous)} → ${attr(a.attr)}`
    return `<li><span>${add?number:a.op==='refund'?'−':'↔'}</span>${passiveIcon(a)}
      <div>${asc&&(a.spent%2===1||number===1)?`<small class="planTrial">Восхождение · ${a.spent}${a.spent%2===1?'–'+(a.spent+1):''} очк.</small>`:''}
        ${!asc&&parent?`<small class="planTrial">${esc(parent.name)} · №${parent.id} → №${a.id}</small>`:''}
        <b>${title}</b>
        ${a.op==='attribute'?`<p>${name} · №${esc(a.id)}</p>`:''}
        ${a.stats?.length?`<p>${a.stats.map(esc).join(' · ')}</p>`:''}
        <div class="planStats">${changes(a.delta)}</div>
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
    return `<div class="planRoute">
      <h3>${p.ascendancy?esc(p.ascendancy)+' · ':''}Первое очко · ${first.attr?attr(first.attr):esc(first.name)}</h3>
      <p>Путь до ${esc(p.goal)} · ${num(p.points)} очк.${p.path.length>p.points?` · с возвратом очка, всего узлов ${p.path.length}`:''}</p>
      ${p.reference?`<p>${esc(p.reference)}</p>`:''}
      ${p.matches>0?`<p>${r.source==='target'?'Новых узлов из цели':'Новых узлов из гайдов'} · ${num(p.matches)} / ${p.path.length}</p>`:''}
      ${p.extra>0?`<p class="add">Дополнительные очки общего дерева · +${num(p.extra)}</p>`:''}
      ${asc&&Number.isFinite(p.popularity)?`<p>Доля восхождения в выборке лиги · ${num(p.popularity)}%</p>`:''}
      ${p.remaining>0?`<p class="warm">Дальше до ${esc(p.destination)} ещё ${num(p.remaining)} очк.</p>`:''}
      <div class="planStats planTotal">${changes(p.delta)}</div>
      ${gem(r.requirement,r.base,p.delta)}
      ${edits?'<p class="warm">Сначала проверь стоимость изменений в игре. Расход золота не учтён.</p>':''}
      ${p.path?.length?branchMaps(p):''}
      <p>От ${esc(p.fromName)} · На каждом шаге показана разница с текущим билдом.</p>
      <ol class="lvNodes">${p.actions.map(a=>action(a,asc,a.op==='add'?++n:null,passiveIcon,branchFrom(a.id))).join('')}</ol>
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
      <p>Прогноз PoB · ${esc(r.currentSkill)} · ${levelText(esc(r.level))} · текущие вещи и камни.</p>
      ${asc?'<p>Очки восхождения считаются отдельно. Часть вариантов пропущена, включая узлы с дополнительным выбором и Bannerlord.</p>':''}
      ${asc&&league?`<details><summary>Как учитывается популярность</summary>
        <p>Доля восхождения в лиге немного влияет на выбор. Она не показывает частоту связки с твоим умением.</p>
        <p>${citation(league)} · ${esc(league.league)} · ${esc(league.date)} · ${num(league.sample)}</p>
      </details>`:''}
    </div>`
  }

  function result(r,asc,passiveIcon,focus){
    const [best,...others]=asc?r.ascensions:[r.winner,...r.alternatives]
    return `${source(r,asc)}
      ${best?`<details class="planOther"><summary>Как выбрали путь · ${num(best.score)}</summary>
        <p>PoB проверяет каждый шаг. Путь исключается при потере здоровья, щита, EHP или сопротивлений относительно исходного билда.</p>
        <p>В расчётной части оценки 75% даёт итог, 25% — среднее по шагам. Берём изменения в процентах · ${focus==='defense'?`EHP + ${num(.2)} × DPS`:`DPS + ${num(.35)} × EHP`}.</p>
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
    const s=settings()
    host.innerHTML=`<p>Сравни пути до важных узлов, включая проходные пассивки. Восхождение можно рассчитать отдельно.</p>
      <div class="planButtons">
        <label>Очки <select id="lvPlanPoints">${[2,3,4,5,6].map(n=>`<option ${s.points===n?'selected':''}>${n}</option>`).join('')}</select></label>
        <button type="button" class="btn main" id="lvPlanRun">Подобрать путь</button>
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
        fast.open=!r?.winner
        onRoute(r?.winner)
      }
    }
    function reset(){
      state={destination:b.destination,focus:focus(),options:JSON.stringify(s),revision:data.passiveMeta?.revision,update}
      cache.set(b,state)
      draw('plan')
      draw('asc')
      note.textContent=''
    }
    // The character page can remount while PoB is still evaluating a plan.
    // Only the most recent view of this particular snapshot should be updated.
    function update(which,message){
      if(!host.isConnected)return
      note.textContent=message
      if(!message){
        panel[which==='asc'?'plan':'asc'].open=false
        draw(which)
      }
    }
    const same=state&&state.destination===b.destination&&state.focus===focus()&&state.options===JSON.stringify(s)
    const repeat=same&&state.revision!==data.passiveMeta?.revision&&state.active
    if(!same||state.revision!==data.passiveMeta?.revision)reset()
    else{
      state.update=update
      draw('plan')
      draw('asc')
    }
    host.onchange=()=>{
      s.points=Number(get('lvPlanPoints').value)
      s.refund=get('lvPlanRefund').checked
      s.attribute=get('lvPlanAttribute').checked
      try{localStorage.setItem(key,JSON.stringify(s))}catch{}
      reset()
    }
    async function run(which){
      if(busy)return
      if(window.optimizerBusy?.()||window.personalDirty?.()||window.characterImportBusy?.()){
        note.textContent='Дождись завершения расчёта или заверши импорт персонажа.'
        return
      }
      const asc=which==='asc',token=state
      busy=true
      note.textContent=asc?'Сравниваю варианты восхождения в PoB…':'Проверяю маршруты в PoB…'
      window.setPlannerStatus(note.textContent)
      try{
        const r=await post(asc?'ascendancy-plan':'plan',{build:b.build,target:m.target?.build,
          stats:b.base.stats,skill:b.base.skill,weaponSet:b.base.weaponSet,focus:focus(),guide:m.kind,
          ascendancy:m.meta?.ascendancy,goalSkill:m.meta?.skill,...s})
        if(cache.get(b)!==token||token.destination!==b.destination)return
        token[which]=r
        token.active=which
        token.update(which,'')
      }catch(error){if(cache.get(b)===token)token.update(which,error.message)}
      finally{
        busy=false
        window.setPlannerStatus('')
      }
    }
    get('lvPlanRun').onclick=()=>run('plan')
    get('lvAscendRun').onclick=()=>run('asc')
    if(repeat)queueMicrotask(()=>{if(host.isConnected&&!document.hidden)run(repeat)})
    return reset
  }
})()
