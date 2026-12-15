'use strict'
;(()=>{
  const stamp = s => `PoE ${s.patch} · ${s.pob}${s.counts && !s.counts.gem?' · только дерево':''}`
  const label = {present:'Есть в снимке',absent:'Нет записи',ambiguous:'ID неоднозначен',missingField:'Нет поля',
                 unobserved:'Нет этого раздела',changed:'Есть изменения',unchanged:'Без изменений'}
  function show(value){
    const text=JSON.stringify(value)
    if(text===undefined)return '<span class="muted">нет поля</span>'
    if(text.length>160)return `<details><summary>${esc(text.slice(0,85))}…</summary><pre>${esc(JSON.stringify(value,null,2))}</pre></details>`
    return esc(text)
  }

  // Keep the last comparison while following a mod link. Nothing is written to a profile.
  let draft
  window.nodeTools = n => `<details class="node-tool" id="historyPanel"><summary>История свойств и связей</summary>
      <div id="observations" class="mtop">Сверяю версии…</div></details>
    ${n.kind==='base'?`<details class="node-tool" id="poolPanel"><summary>Крафт · доступные модификаторы</summary>
      <p class="small mtop">Выбери вариант, чтобы убрать из списка остальные моды той же группы. Нажми на название мода для просмотра его истории.</p>
      <div class="flex mtop"><label>Уровень предмета <input id="craftLevel" type="number" min="1" max="100" value="100"></label>
      <select id="craftType" aria-label="Тип модификатора"><option value="">Все типы</option><option value="Prefix">Префикс</option><option value="Suffix">Суффикс</option></select>
      <input id="craftSearch" type="search" aria-label="Поиск модификатора" placeholder="Например, maximum Life"></div>
      <div id="craftChosen"></div><div class="small" role="status" id="craftNotice"></div>
      <p class="small mtop" id="craftCount" aria-live="polite"></p><div id="poolRows" class="relations"></div>
      <div id="craftNext" class="flex"></div><div id="craftSources" class="flex small mtop"></div>
      <p class="small">Первый подходящий тег базы определяет вес, даже если он нулевой. Вес не равен шансу. Сравнение групп не проверяет редкость, число свободных мест, особые способы крафта и доступность в лиге.</p></details>`:''}`

  window.setupTools = (n,req) => {
    const historyPanel=$('#historyPanel')
    let loaded=false
    historyPanel.ontoggle=async()=>{
      if(!historyPanel.open||loaded)return
      loaded=true
      try{
        const selected=new URLSearchParams(location.hash.split('?')[1])
        const before=+selected.get('before'),after=+selected.get('after')
        const pair=before&&after&&[before,after].includes(sid)&&[before,after].every(i=>data.snapshots.some(s=>s.sid===i))
        const h=await api('history',{sid,id:n.id,...(pair?{before,after}:{})})
        if(req!==view)return
        const hasHistory=h.observations.filter(s=>s.id).length>1
        $('#observations').innerHTML=`<p class="small">${pair?`Сравнение выбранных снимков. <a class="link" href="${go(n.id,sid)}">Все версии ↗</a>`:'Снимки по порядку версий.'} Дата импорта не указывает, когда правка появилась в игре. В путях массивы отсчитываются от нуля.</p>
         ${hasHistory?`<input type="search" class="mtop" id="fieldSearch" aria-label="Поиск изменения" placeholder="Поле, значение или связь">
           <form id="seriesForm" class="flex mtop">
             <input id="seriesPath" placeholder="/props/…" aria-label="Путь к свойству" required>
             <button class="btn">По всем версиям</button>
           </form>
           <p class="small">Нажми на путь к полю ниже, чтобы увидеть его значение в каждом снимке.</p>
           <div id="seriesValues" aria-live="polite"></div>`:''}<div id="fieldRows"></div>`
        let sequence=0
        async function timeline(field){
          const current=++sequence, box=$('#seriesValues')
          $('#seriesPath').value=field
          box.textContent='Сверяю версии…'
          try{
            const result=await api('history',{sid,id:n.id,field})
            if(req!==view||current!==sequence)return
            const rows=result.observations
            const numeric=rows.filter(s=>typeof s.value==='number')
            const max=Math.max(0,...numeric.map(s=>Math.abs(s.value)))
            box.innerHTML=`<div class="tablewrap"><table><thead><tr><th>Версия</th><th>Значение</th></tr></thead>
              <tbody>${rows.map(s=>`<tr><td>${s.id?`<a class="link" href="${go(s.id,s.sid)}">${esc(stamp(s))}</a>`:esc(stamp(s))}</td>
                <td>${s.status==='present'?show(s.value):`<span class="muted">${label[s.status]}</span>`}
                ${max&&typeof s.value==='number'&&numeric.length>1&&numeric.every(x=>x.value>=0)?
                  `<meter min="0" max="${max}" value="${s.value}" aria-hidden="true"></meter>`:''}</td></tr>`).join('')}</tbody></table></div>`
            box.scrollIntoView({block:'nearest'})
          }catch(err){if(current===sequence)box.textContent=err.message}
        }
        function fill(){
          const term=($('#fieldSearch')?.value||'').trim().toLowerCase()
          const keep=x=>!term||JSON.stringify(x).toLowerCase().includes(term)
          $('#fieldRows').innerHTML=h.observations.map(s=>{
            const fields=s.fields.filter(keep),edges=s.edges.filter(keep)
            if(term&&!fields.length&&!edges.length)return ''
            const title=`${esc(stamp(s))} · ${label[s.status]}`
            const name=s.id?`<a class="link" href="${go(s.id,s.sid)}">${esc(s.name)} ↗</a>`:''
            return `<article class="time-row"><div class="bet"><strong>${title}</strong>${name}</div>
            <div class="small">${esc(s.observed_utc.slice(0,10))} · ${esc(s.revision.slice(0,8))} ${s.match?' · '+esc(s.match):''}</div>
            ${fields.length?`<details ${fields.length<8||term?'open':''}><summary>Поля · ${num(fields.length)}</summary>
              ${fields.map(r=>`<div class="diff-row"><code><button class="jump-count" data-path="${esc(r.path)}">${esc(r.path)}</button></code><div class="remove">${show(r.before)}</div><div class="add">${show(r.after)}</div></div>`).join('')}</details>`:''}
            ${edges.length?`<details><summary>Связи · ${num(edges.length)}</summary>${edges.map(r=>`<div class="diff-row"><code>${r.direction==='out'?'→':'←'} ${esc(relation[r.rel]||r.rel)} · ${esc(r.other)}</code>
            <div class="remove">${r.before.length?show(r.before):'—'}</div><div class="add">${r.after.length?show(r.after):'—'}</div></div>`).join('')}</details>`:''}</article>`
          }).join('')||'<p class="small mtop">Совпадений нет.</p>'
        }
        if(hasHistory){
          $('#fieldSearch').oninput=fill
          $('#seriesForm').onsubmit=e=>{e.preventDefault();timeline($('#seriesPath').value.trim())}
          $('#fieldRows').onclick=e=>{
            const field=e.target.closest('[data-path]')
            if(field)timeline(field.dataset.path)
          }
        }
        fill()
      }catch(e){if(req===view){$('#observations').textContent=e.message;loaded=false}}
    }
    const params=new URLSearchParams(location.hash.split('?')[1])
    if(params.has('before')||params.has('history'))historyPanel.open=true
    const panel=$('#poolPanel')
    if(!panel)return
    const level=$('#craftLevel'),search=$('#craftSearch'),type=$('#craftType')
    if(draft?.sid!==sid||draft?.id!==n.id)draft={sid,id:n.id,level:100,query:'',type:'',picks:new Map()}
    const state=draft, picks=state.picks
    level.value=state.level
    search.value=state.query
    type.value=state.type
    let count=0,pool
    const group=m=>m.group||m.id
    const affix=m=>m.type==='Prefix'?'Префикс':m.type==='Suffix'?'Суффикс':m.type
    const modLink=m=>`<a class="link" href="${go(m.id,sid)}?history=1">${esc(m.name)}</a>`
    function filter(){
      state.query=search.value
      state.type=type.value
      if(!pool)return
      const q=search.value.trim().toLowerCase()
      const match=m=>(!type.value||type.value===m.type)&&[m.name,m.affix,m.group,m.type,affix(m),m.id,m.tag,...m.lines].join(' ').toLowerCase().includes(q)
      const free=m=>!picks.has(group(m))
      const matches=pool.mods.filter(match),rows=matches.filter(free)
      const next=pool.future.find(m=>match(m)&&free(m))
      $('#craftCount').textContent=`${pool.pool} · ${rows.length} из ${pool.mods.length} · уровень ${pool.level}${pool.hidden?' · скрытая база':''}${matches.length>rows.length?` · занятые группы скрыли ${matches.length-rows.length}`:''}`
      const observed=m=>!pool.gamePool?'':!m.external?' · вне группы RePoE':m.external.conditional?' · условие RePoE':' · RePoE от '+m.external.level+' ур.'
      const line=(m,selected)=>`<div class="adj"><div>${modLink(m)}
        <div class="small">${esc([affix(m),m.affix,m.group,m.tag].filter(Boolean).join(' · '))}</div>
        <small>PoB от ${m.level} ур. · вес ${num(m.weight)}${esc(observed(m))}</small></div>
        <button class="btn" data-craft="${esc(m.id)}" aria-label="${selected?'Убрать':'Выбрать'} ${esc(m.name)}">${selected?'Убрать':'Выбрать'}</button></div>`
      $('#craftChosen').innerHTML=picks.size?`<h3>Выбрано · ${picks.size}</h3>${[...picks.values()].map(m=>line(m,true)).join('')}`:''
      const empty=matches.length?'Эти группы уже заняты. Убери выбранный вариант, чтобы заменить его.':!pool.mods.length?'На этом уровне нет модов с положительным весом для тегов базы.':'Подходящих модов нет.'
      $('#poolRows').innerHTML=rows.map(m=>line(m,false)).join('')||`<p class="muted">${empty}</p>`
      $('#craftNext').innerHTML=(next?`<button class="btn" data-level="${next.level}">Показать с ур. ${next.level}</button><span class="small">${esc(next.name)}</span>`:'')+
        (!rows.length&&(q||type.value)?'<button class="btn" id="craftClear">Сбросить фильтры</button>':'')
    }
    async function refresh(){
      const seq=++count
      pool=null
      for(const id of ['poolRows','craftNext','craftChosen','craftNotice','craftSources'])$('#'+id).textContent=''
      const valid=!!level.value&&level.checkValidity()
      level.setAttribute('aria-invalid',String(!valid))
      if(!valid){$('#craftCount').textContent='Укажи целый уровень от 1 до 100.';return}
      $('#craftCount').textContent='Проверяю веса…'
      try{
        const result=await api('craft',{sid,id:n.id,level:level.valueAsNumber})
        if(req!==view||seq!==count)return
        pool=result
        state.level=pool.level
        const removed=[]
        for(const [key,m] of picks)if(!pool.mods.some(x=>x.id===m.id)){picks.delete(key);removed.push(m.name)}
        if(removed.length)$('#craftNotice').textContent=`Сняты из-за уровня · ${removed.join(', ')}`
        $('#craftSources').innerHTML=sourceLink(pool.source)+(pool.gamePool?
          `<a class="link" href="${go(pool.gamePool,sid)}">Группа RePoE ↗</a>`:'<span>Для этой базы и версии нет группы RePoE.</span>')
        filter()
      }catch(e){if(req===view&&seq===count)$('#craftCount').textContent=e.message}
    }
    panel.onclick=e=>{
      const btn=e.target.closest('button')
      if(!btn||!pool)return
      if(btn.dataset.level){level.value=btn.dataset.level;refresh();return}
      if(btn.id==='craftClear'){type.value='';search.value='';filter();search.focus();return}
      const mod=pool.mods.find(m=>m.id===btn.dataset.craft)
      if(!mod)return
      const key=group(mod)
      if(picks.has(key))picks.delete(key)
      else picks.set(key,mod)
      $('#craftNotice').textContent=''
      filter()
      const target=[...panel.querySelectorAll('button[data-craft]')].find(x=>x.dataset.craft===mod.id)
      ;(target||search).focus({preventScroll:true})
    }
    panel.ontoggle=()=>{state.open=panel.open;if(panel.open&&!pool)refresh()}
    level.oninput=refresh
    search.oninput=type.onchange=filter
    if(params.get('craft')==='1'||state.open){
      panel.open=true
      requestAnimationFrame(()=>{if(req===view)panel.scrollIntoView({block:'start'})})
    }
  }

  window.versionChanges = async (parts,req) => {
    const getSnap=(i,fallback)=>data.snapshots.find(s=>s.sid===+parts[i])||fallback
    const a=getSnap(1,data.snapshots.find(s=>s.patch==='0.5')||data.snapshots[1]), b=getSnap(2,cur)
    if(!a){main.innerHTML='<h1>Версии</h1><p>История пока не загружена.</p>';return}
    const options=s=>data.snapshots.map(t=>`<option value="${t.sid}" ${t===s?'selected':''}>${esc(stamp(t))}</option>`).join('')
    main.innerHTML=`<div class="eyebrow">История графа</div><h1>Сравнение версий</h1>
      <div class="flex"><select id="fromStamp" aria-label="Исходный снимок">${options(a)}</select> → <select id="toStamp" aria-label="Целевой снимок">${options(b)}</select></div>
      <p class="sub mtop">В таблице только разделы, которые есть в обоих снимках. Сравнение по ID учитывает технические поля и переименования. Для баз исключён baseTypeId, для модов — statOrder. Подробная история узла включает также поля и связи, пропущенные в сводке.</p>
      <div class="history-layout mtop"><section class="panel tablewrap" id="changeSummary">Сверяю записи…</section>
      <div class="stack"><section class="panel" id="changedList"><h2>Что изменилось</h2><p class="muted">Нажми на число в таблице, чтобы посмотреть записи.</p></section>
      ${[a,b].map(s=>`<section class="panel"><div class="eyebrow">${esc(stamp(s))}</div><h2>${num(s.nodes)} узлов</h2><p class="sub">${num(s.edges)} связей · импорт ${esc(s.observed_utc.slice(0,10))}</p>
      <div class="flex mtop"><a class="btn" href="#graph/${s.sid}">Граф</a><a class="link" href="#coverage/${s.sid}">Аудит</a>${textLink(data.repo+'/tree/'+s.revision,s.revision.slice(0,8))}</div></section>`).join('')}</div></div>`
    $('#fromStamp').onchange=$('#toStamp').onchange=()=>{location.hash='#changes/'+$('#fromStamp').value+'/'+$('#toStamp').value}
    if(a===b){$('#changeSummary').textContent='Выбери два разных снимка.';return}
    const params={before:a.sid,after:b.sid}
    const diff=await api('changes',params)
    if(req!==view)return
    const states={added:'Новые',changed:'Изменены',removed:'Убраны'}
    const kinds=Object.keys(diff).filter(k=>a.counts[k]&&b.counts[k]).sort((x,y)=>diff[y].changed-diff[x].changed)
    const cell=(k,state)=>diff[k][state]?`<button type="button" class="jump-count ${state}" data-kind="${esc(k)}" data-state="${state}" aria-label="${esc(types[k]||k)} · ${states[state]}">${num(diff[k][state])}</button>`:'—'
    $('#changeSummary').innerHTML=`<table><thead><tr><th>Раздел</th><th>Новые</th><th>Изменены</th><th>Убраны</th></tr></thead><tbody>
      ${kinds.map(k=>`<tr><td>${esc(types[k]||k)}</td>${Object.keys(states).map(state=>`<td>${cell(k,state)}</td>`).join('')}</tr>`).join('')}</tbody></table>`
    let seq=0,timer
    function choose(kind,state,scroll){
      clearTimeout(timer)
      $('#changedList').innerHTML=`<div class="eyebrow">${states[state]} · ${num(diff[kind][state])}</div><h2>${esc(types[kind]||kind)}</h2>
      <input type="search" id="findChange" placeholder="Название или ID" aria-label="Поиск изменений"><p class="small mtop">В карточке раскрой «История свойств и связей».</p>
      <div class="relations" id="changeResults"></div><div class="flex mtop" id="changePaging"></div>`
      async function load(offset=0){
        const id=++seq
        try{
          const answer=await api('changes',{...params,kind,state,offset,q:$('#findChange').value})
          if(req!==view||id!==seq)return
          $('#changeResults').innerHTML=answer.rows.map(r=>`<a class="result" href="${go(r.id,r.sid)}?before=${a.sid}&after=${b.sid}">${esc(r.name)}<small>${esc(r.id)}</small></a>`).join('')||'<p class="small">Совпадений нет.</p>'
          $('#changeResults').scrollTop=0
          $('#changePaging').innerHTML=`${offset?'<button class="btn" id="backPage">Назад</button>':''}${answer.more?'<button class="btn" id="nextPage">Далее</button>':''}`
          if($('#backPage'))$('#backPage').onclick=()=>load(offset-40)
          if($('#nextPage'))$('#nextPage').onclick=()=>load(offset+40)
        }catch(e){if(req===view&&id===seq)$('#changeResults').textContent=e.message}
      }
      $('#findChange').oninput=()=>{clearTimeout(timer); timer=setTimeout(()=>{if(req===view)load()},170)}
      load()
      if(scroll)$('#changedList').scrollIntoView({block:'nearest'})
    }
    $('#changeSummary').onclick=e=>{const btn=e.target.closest('button');if(btn)choose(btn.dataset.kind,btn.dataset.state,true)}
    if(kinds.includes('skill')&&diff.skill.changed)choose('skill','changed',false)
  }
})()
