// Maps and Atlas always reflect the last accepted character, even while
// a recommendation, gear calculation or another import is in progress.
'use strict';
(() => {
  let directory,request
  const draft={goal:'',unique:'',search:'',filter:'',limit:8}
  const link=(row,style='')=>`<a class="egLink ${style}" href="${go(row.id)}" lang="en">${esc(row.name)} ↗</a>`
  const opt=(key,label)=>`<option value="${esc(key)}">${esc(label)}</option>`
  const mapName=id=>directory.maps.find(r=>r.id===id)
  const atlas=()=>data.campaignPlans?.atlas
  const identity=({base:a,demo})=>`<a class="egBuild" href="#character">
    ${window.gameIcon('skill',a.skill,'egSkill')}
    <span>${demo?'<b>Пример</b> · ':''}${esc(a.ascendancy&&a.ascendancy!=='None'?a.ascendancy:a.className)} · ${levelText(a.level)}
    <strong>${esc(a.skill)} ↗</strong></span></a>`
  function pageHead(page,hero){
    const isMap=page==='maps'
    return `<div class="egHead"><h1>${isMap?'Карты':'Атлас'}</h1>
      ${hero?identity(hero):''}
      <a class="egSwitch" href="${isMap?'#atlas':'#maps'}">${isMap?'Открыть Атлас →':'Выбрать карту →'}</a></div>
      ${hero?'':`<section class="egJoin"><div><h2>Подключи персонажа</h2>
      <p>${isMap?'По билду я подберу цель фарма и отмечу опасные свойства путевого камня.':
        'По билду я выделю подходящие ветки и покажу, куда вложить следующее очко.'}</p></div>
      <a class="btn main" href="#character">Импорт или пример →</a></section>`}`
  }
  function resists(m){
    return `<div class="egRes">${m.model.res.map(r=>r.immune?
      '<div class="ok"><span>Хаос</span><i aria-hidden="true"><i></i></i><small>Иммунитет</small></div>':
      `<div class="${r.gap>=15?'low':r.gap===0?'ok':''}">
      <span>${esc(r.text)}</span>
      <i aria-hidden="true"><i style="width:${Math.max(0,Math.min(100,100*(r.value||0)/Math.max(1,(r.value||0)+(r.gap||0))))}%"></i></i>
      <small>${r.gap===null?'Нет данных':r.gap?'+ '+num(r.gap)+' п. п. до капа':'У предела'}</small></div>`).join('')}</div>`
  }
  function mapPick(m){
    const g=atlas()?.goals||{}
    const keys=Object.keys(farmGoals).filter(k=>g[k]?.length)
    const goal=keys.includes(draft.goal)?draft.goal:m?.route.main||keys[0]
    if(!g[goal]?.length)return '<p>Для этой цели нет подтверждённых карт.</p>'
    const [main,...others]=g[goal], entry=mapName(main.id)
    return `<div class="egLine">
        <label class="eyebrow" for="egGoal">Цель фарма</label>
        <select id="egGoal">${m?opt('','По билду'):''}${keys.map(k=>opt(k,farmGoals[k][0])).join('')}</select>
      </div>
      <div class="egDestination">
        <div class="egSubtitle">${farmGoals[goal][0]}${m?' · '+esc(m.route.access):''}</div>
        <h2>${link(main)}</h2>
        <p>${farmGoals[goal][1]}</p>
      </div>
      ${entry?.bosses.length?`<div class="egBoss">Босс · <span lang="en">${esc(entry.bosses.join(' · '))}</span></div>`:''}
      ${others.length?`<div class="egAlso">Подойдут и ${others.map(r=>link(r)).join(' · ')}</div>`:''}
      ${m?`<div class="egReason"><div class="egLine"><h3>${esc(m.headline)}</h3>
        <a href="#atlas">Узлы Атласа →</a></div>
        <p>${esc(m.route.action)} ${esc(m.route.why)}</p>
        ${m.early?`<p class="warm">${esc(m.prep)} Сначала закончи кампанию.</p>`:''}
        ${goal==='rares'&&(!m.covered||m.early)?'<p class="warm">Для этого героя отложи усиленных редких монстров.</p>':''}
        <small>Встречи проверяй по значкам на своём Атласе.</small></div>`:''}`
  }

  function modColumn(m,skip){
    const {rules}=m.model
    const list=skip?m.priorities:m.good
    const rest=skip?m.off.filter(r=>!list.includes(r)):m.fits
    const caution=Object.values(rules).filter(r=>r.tone==='care')
    const more=(title,rows)=>rows.length?`<details><summary>${title} · ${num(rows.length)}</summary>${m.summary(rows)}</details>`:''
    return `<section class="egMods"><h2 class="${skip?'remove':'add'}">${skip?'Какие моды пропускать':'Что искать на картах'}</h2>
      ${m.summary(list)}
      ${more(skip?'Остальные риски':'Что меньше мешает билду',rest)}
      ${skip?more('Требуют проверки',caution):'<p class="egMuted">Бонусы к наградам не снижают риск от остальных свойств.</p>'}
      </section>`
  }
  function stoneColumn(m){
    return `<section class="egStone"><div class="egLine">
      <h2><label for="egStone">Проверить путевой камень</label></h2>
      <button type="button" class="egText" id="egClear">Очистить</button></div>
      ${resists(m)}
      <p id="egPasteHint">Наведи на камень в игре, нажми <kbd>Ctrl+C</kbd> и вставь сюда. Подойдут оба языка.</p>
      <textarea id="egStone" rows="4" maxlength="12000" spellcheck="false" aria-describedby="egPasteHint" placeholder="Ctrl+V"></textarea>
      <div id="egCheck" role="status"></div>
      <div id="egInstead"><span class="add">Ищи</span> ${esc(m.bonus.title)}${m.term(m.bonus.id)}
      <br><span class="remove">Пропускай</span> ${esc(m.skip.title)}${m.term(m.skip.id)}</div></section>`
  }

  // Only warn on properties that are present on this exact map entry.
  // Unknown layouts and encounter access can't be inferred from its name.
  function conflict(row,goal,m){
    if(!m)return ''
    const plan=m.picks.map(p=>p.key)
    if(row.noSplinters&&plan.includes('breach'))return 'Монстры Разлома не дают осколков.'
    if(row.noBossRitual&&plan.includes('ritual'))return 'В зоне босса нет Ритуала.'
    if(row.ambush&&m.fragile)return 'Засада при нехватке сопротивлений.'
    if(row.powerful&&(m.early||!m.covered||plan.includes('breach')))
      return 'Сильный босс. Сначала проверь урон по одной цели.'
    if(goal==='rares'&&(m.early||!m.covered))return 'Копии редких монстров опасны для этой защиты.'
    return ''
  }
  function catalogue(root,m){
    const g=atlas()?.goals||{},targets=atlas()?.targets||[]
    const byMap=new Map()
    for(const t of targets){
      if(!byMap.has(t.map.id))byMap.set(t.map.id,[])
      byMap.get(t.map.id).push(t)
    }
    const rewards=new Map(Object.entries(g).flatMap(([key,rows])=>rows.map(r=>[r.id,key])))
    const wanted=new Set(m?.route.needed.map(t=>t.map.id)||[])
    const notes=new Map(directory.maps.map(r=>[r.id,conflict(r,rewards.get(r.id),m)]))
    const recommended=r=>m&&(wanted.has(r.id)||rewards.get(r.id)===m.route.main)
    const weight=row=>wanted.has(row.id)?0:recommended(row)?1:notes.get(row.id)?5:rewards.has(row.id)?2:byMap.has(row.id)?3:4
    const rows=[...directory.maps].sort((a,b)=>weight(a)-weight(b))
    const result=root.querySelector('#egResults'),next=root.querySelector('#egMore')
    const search=root.querySelector('#egSearch'),filter=root.querySelector('#egFilter')
    search.value=draft.search
    filter.innerHTML=opt('','Все карты и области')+(m?opt('build','По билду')+
      opt('risks','Есть ограничения для билда'):'')+opt('unique','С уникальными предметами')+
      Object.keys(farmGoals).filter(k=>g[k]?.length).map(k=>opt(k,farmGoals[k][0])).join('')
    if(Array.from(filter.options).some(o=>o.value===draft.filter))filter.value=draft.filter
    const names=(row)=>[row.name,...row.bosses,...(byMap.get(row.id)||[]).map(t=>t.item)]
    function display(){
      const q=search.value.toLowerCase().trim(),key=filter.value
      const matches=rows.filter(r=>(!key||(key==='unique'?byMap.has(r.id):key==='build'?recommended(r):
        key==='risks'?notes.get(r.id):rewards.get(r.id)===key))
        &&names(r).some(s=>s.toLowerCase().includes(q)))
      root.querySelector('#egCount').textContent='Найдено · '+num(matches.length)
      result.innerHTML=matches.slice(0,draft.limit).map(r=>{
        const reward=rewards.get(r.id),items=byMap.get(r.id)||[]
        return `<li><div>${link(r)}${wanted.has(r.id)?'<b class="add">Цель PoB</b>':
          recommended(r)?'<b class="add">По билду</b>':''}</div>
          <div lang="en">${esc(r.bosses.join(' · '))||'—'}</div>
          <div>${reward?farmGoals[reward][0]:r.quest?'По заданию':!items.length&&!r.noXP?'—':''}
          ${items.map(t=>link({id:t.id,name:t.item})).join(' · ')}
          ${r.noXP?'<small class="warm">Без получения и потери опыта</small>':''}
          ${reward==='xp'?'<small class="warm">Монстры не оставляют предметов.</small>':''}
          ${reward==='gold'?'<small class="warm">Все предметы превращаются в золото.</small>':''}
          ${notes.get(r.id)?`<small class="remove">${esc(notes.get(r.id))}</small>`:''}</div></li>`
      }).join('')
      root.querySelector('#egNoResults').hidden=matches.length>0
      next.hidden=draft.limit>=matches.length
    }
    search.oninput=filter.onchange=()=>{
      draft.search=search.value;draft.filter=filter.value;draft.limit=8;display()
    }
    next.onclick=()=>{
      const i=draft.limit
      draft.limit+=16;display()
      result.children[i]?.querySelector('a')?.focus()
    }
    display()
  }

  function mapsPage(root,m){
    const targets=atlas()?.targets||[]
    const needed=m?.route.needed||[]
    const drop=t=>m?m.drop(targets.indexOf(t)):`<p>${link(t.map)} → ${esc(t.boss)} → ${link({name:t.item,id:t.id})}</p>
      ${t.map.noXP?'<p class="warm">Без получения и потери опыта</p>':''}
      <p class="egMuted">Проверь доступ к боссу. Предмет выпадает не всегда. ${textLink(t.url,t.wikiDate?'PoE2 Wiki':'PoB')}</p>`
    root.innerHTML=`<div class="egGrid${m?'':' egSingle'}">
      <section id="egPick" class="egPick" aria-label="Подбор карты"></section>
      ${m?stoneColumn(m):''}</div>
      ${needed.length?`<section class="egWanted"><h2>Для целевого билда PoB</h2>${needed.map(drop).join('')}</section>`:''}
      ${m?`<div class="egGrid egRules">${modColumn(m,false)}${modColumn(m,true)}</div>`:''}
      <section class="egDirectory"><div class="egLine">
        <h2>Карты и боссы</h2><span id="egCount" role="status"></span></div>
        ${targets.length?`<div class="egUnique"><label for="egUnique">Уникальный предмет с босса</label>
          <select id="egUnique"><option value="">Выбери предмет</option>
            ${targets.map(t=>opt(t.id,t.item)).join('')}</select>
          <div id="egDrop" role="status"></div></div>`:''}
        <div class="egFilters">
          <input id="egSearch" type="search" aria-label="Поиск по карте, боссу или предмету" maxlength="160" placeholder="Карта, босс или предмет на английском">
          <select id="egFilter" aria-label="Награда"></select>
        </div>
        <div class="egTitles"><span>Карта или область</span><span>Боссы</span><span>Награды и особенности</span></div>
        <ul id="egResults"></ul><p id="egNoResults" hidden>Совпадений нет. Попробуй другое название или цель.</p>
        <button id="egMore" class="btn" type="button" hidden>Показать ещё</button>
        <p class="egMuted">Список включает особые области. Наличие доступа проверь в игре. Прочерк означает, что в справочнике нет сведений.
        ${textLink('https://poe2db.tw/'+(document.documentElement.lang==='ru'?'ru':'us')+'/Waystones','Свойства камней')}</p>
      </section>`
    const pick=root.querySelector('#egPick')
    function refreshPick(){
      pick.innerHTML=mapPick(m)
      const goal=pick.querySelector('#egGoal')
      if(!goal)return
      if(m||draft.goal)goal.value=draft.goal
      goal.onchange=()=>{
        draft.goal=goal.value
        refreshPick()
        pick.querySelector('#egGoal').focus({preventScroll:true})
      }
    }
    refreshPick()
    if(m){
      const field=root.querySelector('#egStone'),clear=root.querySelector('#egClear')
      window.bindWaystone(field,value=>{
        root.querySelector('#egInstead').hidden=!!value.trim()
        clear.disabled=!value
        root.querySelector('#egCheck').innerHTML=m.check(value)
      })
      clear.onclick=()=>{field.value='';field.oninput();field.focus()}
    }
    const unique=root.querySelector('#egUnique')
    if(unique){
      unique.value=draft.unique
      unique.onchange=()=>{
        draft.unique=unique.value
        const t=targets.find(t=>t.id===draft.unique)
        root.querySelector('#egDrop').innerHTML=t?drop(t):''
      }
      unique.onchange()
    }
    catalogue(root,m)
  }

  function display(root,page,path){
    const hero=window.personalMapBuild()
    const m=hero&&window.waystoneAdvice(hero.base,hero.focus,hero.goalItems)
    const active=root.contains(document.activeElement)?document.activeElement:null
    const open=Array.from(root.querySelectorAll('details')).map(d=>d.open)
    const scroll=window.scrollY
    root.innerHTML=pageHead(page,hero)+'<div class="egBody"></div>'
    root.querySelector('h1').tabIndex=-1
    const body=root.querySelector('.egBody')
    if(page==='maps')mapsPage(body,m)
    else window.renderAtlasTree(body,directory.diagram,m,path,hero)
    root.querySelectorAll('details').forEach((el,i)=>{if(open[i])el.open=true})
    if(active){
      const next=active.id&&document.getElementById(active.id)
      if(next){
        next.focus({preventScroll:true})
        if(active.selectionStart!=null)next.setSelectionRange(active.selectionStart,active.selectionEnd)
      }else root.querySelector('h1')?.focus({preventScroll:true})
    }
    if(scroll)window.scrollTo(0,scroll)
  }
  window.renderEndgame=async(page,path,req)=>{
    const root=document.createElement('div')
    root.id='endgame'
    root.dataset.page=page
    main.replaceChildren(root)
    if(!directory){
      root.innerHTML='<p role="status">Загружаю карты и дерево Атласа…</p>'
      try{
        request??=api('endgame')
        const result=await request
        if(result.sid!==cur.sid||!Array.isArray(result.maps))throw new Error()
        directory=result
      }catch{
        request=null
        if(req!==view)return
        root.innerHTML=`<div class="egJoin"><p role="alert">Не удалось загрузить карты. Проверь локальный сервер Build Atlas.</p>
          <button type="button" class="btn">Повторить</button></div>`
        root.querySelector('button').onclick=()=>window.renderEndgame(page,path,req)
        return
      }
    }
    if(req!==view||!root.isConnected)return
    display(root,page,path)
    root.refresh=()=>display(root,page,path)
  }
  function refresh(){document.getElementById('endgame')?.refresh?.()}
  window.addEventListener('personalbuildchange',refresh)
  window.addEventListener('mapprofilechange',refresh)
})()
