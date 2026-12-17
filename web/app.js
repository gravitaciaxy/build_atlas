'use strict'
// Deferred scripts run after the initial blocking stylesheets settle. Retry
// a missing local sheet once, preserving its place in the cascade.
for(const sheet of document.querySelectorAll('link[rel="stylesheet"]')){
  // Chromium can attach a sheet with inaccessible rules after a failed load.
  try{if(sheet.sheet?.cssRules.length)continue}catch{}
  const retry=sheet.cloneNode()
  retry.href=sheet.href+'?retry=1'
  sheet.replaceWith(retry)
}
const $ = s=>document.querySelector(s)
const esc = v=>String(v??'').replace(/[<>"'&]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const num = n=>Number(n).toLocaleString('ru-RU')
const levelText = value=>document.documentElement.lang==='en'?'Lv. '+value:value+' ур.'
const types = {guide:'Гайд',class:'Класс',baseline:'Расчёт PoB',ascendancy:'Восхождение',passive:'Пассивка',option:'Вариант',base:'База предмета',unique:'Уникальный предмет',mod:'Модификатор',gem:'Камень',skill:'Эффект',skill_tag:'Тег камня',skill_type:'Тип умения',item_tag:'Тег предмета',item_type:'Тип предмета',requirement:'Требование',rune:'Руна / вставка',reward:'Награда',area:'Локация',quest:'Задание',act:'Акт',event:'Событие',boss:'Босс',budget:'Бюджет очков',mechanic:'Механика'}
const relation = {BASE_STATS:'Базовые характеристики',HAS_PASSIVE:'Пассивка',HAS_VARIANT:'Вариант',REPLACES:'Замещает',ASCENDS_TO:'Восхождение',STARTS_AT:'Старт дерева',CONNECTED_TO:'Связь дерева',HAS_OPTION:'Вариант на выбор',GRANTS_GEM_EFFECT:'Даёт эффект',GRANTS_SKILL:'Даёт умение',SUGGESTS:'Совет автора',SUGGESTED_SUPPORT:'Поддержка из гайда',ALLOWS_SETUP:'Допустимый набор',ALLOWS_TYPE:'Тип экипировки',HAS_SKILL_TYPE:'Свойство',HAS_TAG:'Тег',HAS_TYPE:'Тип',HAS_BASE:'База',HAS_VARIANT_BASE:'Вариант базы',POSSIBLE_BASE:'Возможная база',POSSIBLE_MOD:'Возможный мод',CAN_TRANSFORM_TO:'Вариант крафта',WEIGHT_FOR_TAG:'Вес для тега',CREATES:'Создаёт',MODIFIES:'Модифицирует',CAN_ENTER:'Возможен переход',TARGETS:'Цель',REWARDS:'Награда',CONTAINS_AREA:'Локация',HAS_OBJECTIVE:'Цель',ADDS_POINTS:'Начисляет очки',COVERS:'Этап',NEEDS_TYPE:'Требуется',REQUIRES_TYPE_EXPR:'Тип в условии поддержки',EXCLUDES_TYPE_EXPR:'Тип в исключении',ADDS_SKILL_TYPE:'Добавляет тип',HAS_MINION_SKILL_TYPE:'Тип умения приспешника',POSSIBLE_TRANSFORMATION:'Возможное превращение'}
graphVocabulary()
const storage = 'build-atlas:1.0:knight'
let data, cur, level=1, act=1, checked=new Set(), view=0, budgetSeq=0, toastTimer
let sid, picked, q='', kind='', searchSeq=0
const main=$('#main')
const go=(id,s=cur.sid)=>'#graph/'+s+'/'+encodeURIComponent(id)
const textLink=(url,name)=>`<a class="link" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(name)} ↗</a>`
const api = async (path,params={})=>{
  const res=await fetch('/api/'+path+'?'+new URLSearchParams(params))
  if (!res.ok) throw new Error('Не удалось загрузить данные. Проверь локальный сервер.')
  return res.json()
}
function toast(msg){
  $('#toast').textContent=msg; $('#toast').hidden=false
  clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('#toast').hidden=true,2800)
}
function restore(){
  try{
    const p=JSON.parse(localStorage.getItem(storage))
    if(p){
      if(Number.isInteger(p.level)&&p.level>=1&&p.level<=100) level=p.level
      if(Number.isInteger(p.act)&&p.act>=1&&p.act<=6) act=p.act
      checked=new Set(data.rewards.map(x=>x.id).filter(k=>p.claimed?.includes(k)))
    }
  }catch{toast('Не удалось прочитать локальный прогресс')}
}
function save(){
  try{localStorage.setItem(storage,JSON.stringify({level,act,claimed:[...checked]}))}
  catch{toast('Прогресс останется только до перезагрузки')}
}
function campaign(){
  main.innerHTML=`<section class="hero bet${data.art?.campaign?' withArt':''}">
    <div><div class="eyebrow">PoE 2 &nbsp; / &nbsp; Трекер наград</div><h1>Кампания</h1>
    <div class="level"><label for="level">Уровень</label><input id="level" type="number" min="1" max="100" value="${level}"></div></div>
    <div class="points" aria-live="polite" id="budget"></div></section>
  <section class="panel live" id="live"></section>
  <div class="split">
    <section class="panel">
      <div class="bet"><h2>Награды кампании</h2><span class="small" id="done"></span></div>
      <p class="sub">Отмечай награды после получения. Если выпала книга, сначала прочитай её.</p>
      <div class="tabs">${[1,2,3,4,5,6].map(a=>`<button data-act="${a}">Акт ${a}</button>`).join('')}</div>
      <div id="objectives"></div>
      <p class="note mtop" id="previous"></p>
      <p class="small mtop">Отметки синхронизируются с оверлеем и сохраняются на этом компьютере.</p>
    </section>
    <div class="stack">
      <section class="panel campaignBuild">
        <div class="eyebrow">Мой билд</div>
        <h2 id="campaignCharacter">${esc(window.personalExport?.().label||'Проверить персонажа')}</h2>
        <p class="sub">Отслеживаем уровень и зону по журналу игры. Для расчёта урона и защиты нужны данные из PoB 2.</p>
        <a class="btn mtop" href="#character">${window.personalExport?.().build?'Открыть билд':'Подключить персонажа'} →</a>
      </section>
      <details class="panel guideReference"><summary>Duelist · Справка по второму акту · madarapoe</summary>
      <section class="mtop" id="guide"></section></details>
      <details class="panel guideReference"><summary>Поиск у торговца · акт 2 · EN</summary>
      <p class="sub">Фильтр madarapoe подсвечивает предметы. Сравнить их можно в <a class="link" href="#optimizer">минмаксе</a>.</p>
      <pre id="regex">${esc(data.guide.vendor_regex)}</pre>
      <button class="btn" id="copy">Скопировать фильтр</button></details>
    </div>
  </div>`
  $('#level').onchange=e=>{
    const v=e.target.valueAsNumber
    if(!Number.isInteger(v)||v<1||v>100){e.target.value=level;toast('Уровень от 1 до 100');return}
    command('level',v)
  }
  $('.tabs').onclick=e=>{if(e.target.dataset.act){act=+e.target.dataset.act;save();renderRewards()}}
  $('#objectives').onchange=e=>{
    if(!e.target.matches('input[type=checkbox]'))return
    const id=e.target.value
    command('claim',{id,done:e.target.checked})
  }
  $('#copy').onclick=async()=>{
    try{await navigator.clipboard.writeText(data.guide.vendor_regex);toast('Regex скопирован')}
    catch{window.getSelection().selectAllChildren($('#regex'));toast('Строка выделена. Нажми Ctrl+C')}
  }
  renderLive();renderRewards();guide();updateBudget()
}
function characterPage(){
  main.innerHTML='<section id="personalBuild" aria-label="Мой билд"></section>'
  window.renderPersonalBuild?.()
  const launch=$('#launchPob')
  if(launch&&data.pobDesktop){
    launch.hidden=false
    $('#charLast').hidden=false
    $('#charLastHelp').hidden=false
    launch.onclick=async()=>{
      launch.disabled=true
      try{
        await post('open-pob',{})
        if($('#charHelpPanel'))$('#charHelpPanel').open=true
      }catch(e){toast(e.message)}
      finally{setTimeout(()=>{launch.disabled=false},2500)}
    }
  }
}
async function updateBudget(){
  const req=++budgetSeq
  try{
    const b=await api('budget',{level,claimed:[...checked].join(',')})
    if(req!==budgetSeq||!$('#budget'))return
    $('#budget').innerHTML=`<div class="metric"><small>Пассивки</small><strong>${b.total}</strong><div class="small">${b.level_points} за уровень + ${b.passive_points} за награды</div></div>
    <div class="metric" title="Включены в общее количество пассивных очков"><small>Для наборов</small><strong>${b.weapon_set_points}</strong><div class="small">Из пассивок</div></div>
    <div class="metric"><small>Восхождение</small><strong>${b.ascendancy_points}</strong><div class="small">За испытания</div></div>`
  }catch(e){toast(e.message)}
}
function progress(){
  const rows=data.rewards.filter(x=>x.act===act)
  $('#done').textContent=rows.filter(x=>checked.has(x.id)).length+' из '+rows.length+' отмечено'
  const prev=data.rewards.filter(r=>r.act<act&&r.passive_points&&!checked.has(r.id))
  $('#previous').innerHTML=prev.length?'Проверь награды из прошлых актов<br>'+prev.map(r=>`<a href="${go('objective:'+r.id)}">${esc(r.objective)} (+${r.passive_points})</a>`).join(' · '):'За кампанию доступно 24 дополнительных очка пассивок. Очки для наборов входят в это число.'
}
function renderRewards(){
  for(const t of document.querySelectorAll('[data-act]')){
    t.classList.toggle('selected',+t.dataset.act===act)
    t.setAttribute('aria-pressed',+t.dataset.act===act)
  }
  $('#objectives').innerHTML=data.rewards.filter(x=>x.act===act).map(x=>`
    <div class="row"><input class="tick" type="checkbox" id="r-${x.id}" value="${x.id}" ${checked.has(x.id)?'checked':''}>
      <div><label for="r-${x.id}">${esc(x.objective)}</label><div class="small">${esc(x.area)} · ${types[x.kind]}</div>
      <div class="reward">${esc(x.reward)}</div>
      <details><summary>Как получить</summary><p>${esc(x.condition)}</p><a class="mini" href="${go('objective:'+x.id)}">Связи в графе →</a> &nbsp; ${textLink(x.sources[0],'Источник')}</details></div>
      ${x.passive_points?'<span class="tag gold">+2 пассивки</span>':x.ascendancy_points?'<span class="tag">+2 восх.</span>':''}
    </div>`).join('')
  progress()
}
function guide(){
  const hero=window.personalExport?.().className
  for(const section of document.querySelectorAll('.guideReference'))section.hidden=hero!=='Duelist'
  if(hero!=='Duelist'||!$('#guide'))return
  const p=data.guide
  const lines=p.groups.map(([name,...supports])=>{
    const g=data.skills.find(s=>s.name===name)
    const locked=g.reqLevel>level
    const req=['Str','Dex','Int'].filter(k=>g['req'+k]).map(k=>g['req'+k]+' '+k).concat(g.setup||[],g.spirit?g.spirit+' Spirit':[])
    return `<a class="gem ${locked?'locked':''}" href="${go(g.id)}">
      <div class="bet"><strong><span class="icon"></span>${esc(name)}</strong><span class="${locked?'tag':'small'}">${locked?'С '+g.reqLevel+' ур.':'Тир '+g.tier+' ↗'}</span></div>
      <div class="small">${esc(supports.join(' · '))}</div>
      <div class="small warm">${esc(req.join(' · '))}</div></a>`
  })
  $('#guide').innerHTML=`<div class="bet"><div class="eyebrow">Гайд · акт 2</div>${textLink(p.source,p.author)}</div>
   <h2>Duelist Levelling Build</h2>
   <p class="sub">Уровни 16–28 · связки автора и минимальные требования камней</p>
   <div class="note mtop">${level<16||level>28?'Ты за пределами этого этапа. Список ниже относится только ко второму акту.':level<22?
   'Для зачистки автор предлагает Bloodied Blade → Charged Slash. До Cyclone ещё '+(22-level)+' ур.':
   'Уровня хватает для Cyclone. Проверь атрибуты и тип оружия перед сменой связки.'}</div>
   <div class="mtop">${lines.join('')}</div>
   <p class="note">Автор советует проверять оружие раз в ${p.review_interval.join('–')} уровней. Сначала сравни урон, требования и цену замены.</p>
   <p class="small">Чтобы проверить свою экипировку, <a class="link" href="#optimizer/item">сравни предмет в минмаксе →</a></p>`
}
function sourceLink(src){
  if(src.startsWith('PoB:'))return '<span class="small">Индекс по исходным записям PoB. Источники указаны у связанных узлов.</span>'
  if(/^https:\/\//.test(src))return textLink(src,'Источник')
  if(src.startsWith('data/'))return '<span class="small">Сводка кампании</span>'
  return textLink(data.repo+'/blob/'+data.snapshots.find(s=>s.sid===sid).revision+'/src/'+src.replace(/:(\d+)$/,'#L$1'),'PoB '+src)
}
function describe(n){
  const p=n.props
  const fact=factSummary(n)
  if(fact)return fact
  if(n.kind==='baseline'){
    const a=p.levels[level-1]
    return `<p class="note">Расчёт PoB · ${level} ур. · ${a.Life} Life · ${a.Str} Str · ${a.Dex} Dex · ${a.Int} Int<br>${esc(p.conditions)}</p>`
  }
  if(n.kind==='gem'&&p.Tier>0){
    const t=p.requirementsByLevel[String(p.Tier)]
    if(t)return `<p class="note">Тир ${p.Tier} · от ${Math.max(1,t.reqLevel)} ур. ${esc(['Str','Dex','Int'].filter(k=>t['req'+k]).map(k=>' · '+t['req'+k]+' '+k).join(''))} ${p.weaponRequirements?' · '+esc(p.weaponRequirements):''}</p>`
  }
  const lines=p.stats||p.lines
  const txt=p.description||p.condition||(Array.isArray(lines)?lines.slice(0,8).join(' · '):'')
  return txt?`<p class="note">${esc(txt)}</p>`:''
}
async function search(){
  const req=++searchSeq
  const arr=await api('search',{sid,kind,q})
  if(req!==searchSeq||!$('#results'))return
  $('#results').innerHTML=arr.map(r=>`<a class="result ${picked===r.id?'chosen':''}" href="${go(r.id,sid)}">${esc(r.name)}<small>${types[r.kind]||esc(r.kind)}</small></a>`).join('')||'<p class="small">Совпадений нет.</p>'
  $('#resultCount').textContent=arr.length===60?'Первые 60 совпадений':`Найдено ${arr.length}`
}
function network(n,links){
  const coords=[[17,20],[83,20],[17,50],[83,50],[17,80],[83,80]]
  const seen=new Set()
  const neighbors=links.filter(l=>!seen.has(l.id)&&seen.add(l.id)).slice(0,6)
  return `<div class="network"><svg aria-hidden="true">${neighbors.map((r,i)=>`<line x1="50%" y1="50%" x2="${coords[i][0]}%" y2="${coords[i][1]}%"/>`).join('')}</svg>
   <div class="satellite core" style="left:50%;top:50%"><b>${esc(n.name)}</b><small>${types[n.kind]}</small></div>
   ${neighbors.map((r,i)=>`<a href="${go(r.id,sid)}" class="satellite" title="${esc(r.name)} · ${esc(relation[r.rel]||r.rel)}" style="left:${coords[i][0]}%;top:${coords[i][1]}%"><b>${esc(r.name)}</b><small>${types[r.kind]}</small></a>`).join('')}</div>`
}
async function graph(parts,req){
  const snap=data.snapshots.find(x=>x.sid===+parts[1])||cur
  if(sid!==snap.sid){q='';kind='class'}
  sid=snap.sid
  const hero=window.personalExport?.().className
  picked=decodeURIComponent(parts.slice(2).join('/')||(sid===cur.sid&&hero?'class:'+hero:'class:Witch'))
  const n=await api('node',{sid,id:picked})
  if(req!==view)return
  const score=l=>({TARGETS:1,ASCENDS_TO:2,BASE_STATS:3,GRANTS_GEM_EFFECT:4,MODIFIES:5,CAN_ENTER:6,CREATES:7,GRANTS_SKILL:8,SUGGESTED_SUPPORT:9,HAS_TAG:45,HAS_SKILL_TYPE:44,STARTS_AT:39}[l.rel]||20)+(l.name==='Bannerlord'?-10:0)
  const priority=l=>({VERIFIED_UNIQUE_BASE:-17,VERIFIED_IMPLICIT_STAT:-16,VERIFIED_BASE_ID:-12,HAS_STAT_LINE:9,MATCHES_TEMPLATE:6,DESCRIBES_STAT:4,HAS_SKILL_STAT_MAP:2,HAS_INDEXED_STAT:3,HAS_ENCOUNTER:1,ATLAS_CONNECTION:1,IN_DIRECTORY:48,IN_SCOPE:50}[l.rel]??score(l))
  const links=n.links.sort((a,b)=>priority(a)-priority(b)||a.name.localeCompare(b.name))
  main.innerHTML=`<div class="bet"><div><div class="eyebrow">${num(snap.nodes)} узлов · ${num(snap.edges)} связей</div><h1>Граф знаний</h1></div>
    <select aria-label="Версия графа" id="version">${data.snapshots.map(s=>`<option value="${s.sid}" ${s.sid===sid?'selected':''}>PoE ${s.patch} · PoB ${s.pob}${s.counts.gem?"":" · только дерево"}</option>`).join('')}</select></div>
    <div class="flex"><a class="btn main" href="#coverage/${sid}">Покрытие данных</a><a class="btn" target="_blank" rel="noopener" href="/map?sid=${sid}#id=${encodeURIComponent(n.id)}">На отдельной карте ↗</a>${sid===cur.sid&&hero?`<a class="btn" href="${go('class:'+hero)}">${esc(hero)}</a>`:''}
      ${sid===cur.sid&&hero==='Duelist'?`<a class="btn" href="${go('ascendancy:Knight')}">Knight</a>
      <a class="btn" href="${go('guide:madarapoe:act2')}">Гайд madarapoe</a>
      <a class="btn" href="${go('mechanic:Blood Ground')}">Blood Ground</a>`:''}
      ${sid===cur.sid?`<a class="btn" href="${go('budget:passive_points')}">Очки кампании</a>`:''}
      ${snap.counts.gem?`<a class="btn" href="${go('skill:ArcPlayer',sid)}">Проверить поддержки</a>
      <a class="btn" id="openCraft" href="${go('base:Ruby Ring',sid)}?craft=1">Крафт</a>`:''}
      ${snap.counts.atlas_passive?`<a class="btn" href="${go('catalog:atlas',sid)}">Атлас</a>`:''}
      ${snap.counts.waystone?`<a class="btn" href="${go('catalog:waystones',sid)}">Карты и боссы</a>`:''}</div>
    <div class="graph"><aside class="panel"><input type="search" aria-label="Поиск по названию" id="find" placeholder="Например, Charged Slash" value="${esc(q)}">
    <select aria-label="Тип узла" id="kind"><option value="">Все типы</option>${Object.keys(types).filter(k=>snap.counts[k]).map(k=>`<option value="${k}" ${k===kind?'selected':''}>${types[k]} · ${num(snap.counts[k])}</option>`).join('')}</select>
    <p class="small" id="resultCount"></p><div class="results" id="results"></div></aside>
    <section class="panel"><div class="eyebrow">${types[n.kind]}</div><h2>${esc(n.name)}</h2>
    <div class="sub">${sourceLink(n.source)}</div>
    ${n.kind==='passive'?'<p class="sub">↔ Соседство в дереве. Доступность пути зависит от класса и условий узла.</p>':''}
    <div class="mtop">${describe(n)}</div>${acquisitionPanel(n.acquisition)}${nodeTools(n)}${mechanicsPanel(n)}${network(n,links)}
    <div class="bet"><h3>Все связи · ${num(links.length)}</h3><input type="search" id="filter" aria-label="Фильтр связей" placeholder="Фильтр связей"></div>
    <div class="relations mtop" id="links"></div>
    <details class="mtop"><summary>Исходные данные и параметры</summary><pre>${esc(JSON.stringify({id:n.id,...n.props},null,2))}</pre></details>
    <details class="mtop" id="rawLinks"><summary>Все связи с параметрами и источниками</summary><pre></pre></details>
    </section></div>`
  setupTools(n,req)
  mountMechanics(n,req)
  $('#rawLinks').ontoggle=e=>{if(e.target.open)e.target.querySelector('pre').textContent=JSON.stringify(links,null,2)}
  $('#version').onchange=e=>{location.hash='#graph/'+e.target.value}
  const craft=$('#openCraft')
  if(craft)craft.onclick=event=>{
    const panel=$('#poolPanel')
    if(panel&&craft.hash===location.hash&&!event.ctrlKey&&!event.metaKey&&!event.shiftKey){
      event.preventDefault()
      panel.open=true
      panel.scrollIntoView({block:'start'})
      panel.querySelector('summary')?.focus({preventScroll:true})
    }
  }
  let timer
  $('#find').oninput=e=>{
    q=e.target.value
    if(kind==='class'&&q){kind='';$('#kind').value=''}
    clearTimeout(timer);timer=setTimeout(()=>search().catch(e=>toast(e.message)),125)
  }
  $('#kind').onchange=e=>{kind=e.target.value;search().catch(e=>toast(e.message))}
  function list(limit=140){
    const filter=$('#filter').value.toLowerCase().trim()
    const matches=links.filter(l=>[l.name,l.id,l.rel,relation[l.rel],types[l.kind]].join(' ').toLowerCase().includes(filter))
    $('#links').innerHTML=matches.slice(0,limit)
      .map(l=>`<a class="adj" href="${go(l.id,sid)}"><span>${l.rel==='CONNECTED_TO'?'↔':l.outgoing?'→':'←'} ${esc(l.name)}${edgeDetails(l)}</span><small>${esc(relation[l.rel]||l.rel)}</small></a>`).join('')||'<p class="muted">Связей нет.</p>'
    if(matches.length>limit){
      $('#links').insertAdjacentHTML('beforeend',`<button id="nextLinks" class="btn">Ещё связи · ${num(matches.length-limit)}</button>`)
      $('#nextLinks').onclick=()=>list(limit+140)
    }
  }
  $('#filter').oninput=()=>list()
  list();await search()
}
async function render(){
  const legacy={'#sets':'#optimizer/weapons','#calc':'#optimizer/item','#personalBuild':'#character'}
  if(legacy[location.hash])history.replaceState(null,'',legacy[location.hash])
  const parts=location.hash.slice(1).split('?')[0].split('/')
  const page=parts[0]||'character',req=++view
  const focused=main.contains(document.activeElement)?document.activeElement:null
  const modeLink=focused?.matches('.optModes a[href^="#optimizer"]')
  searchSeq++
  const active=['graph','changes'].includes(page)?'coverage':page
  document.querySelectorAll('header nav a').forEach(l=>{
    const current=l.hash==='#'+active
    l.classList.toggle('active',current)
    if(current)l.setAttribute('aria-current','page')
    else l.removeAttribute('aria-current')
  })
  document.title=(document.querySelector('header nav a.active')?.textContent||'Кампания')+' · Build Atlas'
  window.scrollTo(0,0)
  try{
    if(page==='graph')await graph(parts,req)
    else if(page==='coverage')await coverage(parts,req)
    else if(page==='character')characterPage()
    else if(page==='maps'||page==='atlas')await window.renderEndgame(page,parts[1],req)
    else if(page==='market')await market(parts,req)
    else if(page==='optimizer'){main.innerHTML='<section id="optimizer"></section>';window.renderOptimizer(parts[1])}
    else if(page==='changes')await versionChanges(parts,req)
    else campaign()
  }catch(e){if(req===view)main.innerHTML=`<p class="note">${esc(e.message)} <a href="#graph">К графу</a></p>`}
  finally{
    if(req===view&&focused&&!focused.isConnected&&document.activeElement===document.body){
      const currentMode=modeLink&&main.querySelector('.optModes a[aria-current="page"]')
      const destination=currentMode||main
      destination.focus({preventScroll:!currentMode})
    }
  }
}
$('.skip').onclick=e=>{e.preventDefault();main.focus()}
window.addEventListener('personalbuildchange',()=>{
  const heading=$('#campaignCharacter')
  if(!heading)return
  const active=window.personalExport()
  guide()
  heading.textContent=active.label||'Проверить персонажа'
  $('.campaignBuild a').textContent=active.build?'Открыть билд →':'Подключить персонажа →'
})
api('overview').then(async result=>{
  if(!result.leveling && ['8726','8727'].includes(location.port)){
    const url='http://127.0.0.1:8728/'+location.hash
    main.innerHTML=`<section class="panel"><h1>Обновление Build Atlas</h1>
      <p>На этом порту работает прежняя версия с оверлеем. Обновлённая версия использует тот же трекер.</p>
      <a class="btn main" href="${esc(url)}">Открыть обновлённую версию</a>
      <p class="small">Если она недоступна, запусти run.cmd в папке проекта.</p></section>`
    return
  }
  data=result;cur=data.snapshots[0]
  restore()
  await Promise.all([startLive(),window.restorePersonalBuild()])
  window.startBuildMeta?.()
  window.addEventListener('hashchange',render)
  render()
  window.startCharacterSync()
  window.startPobFileSync()
}).catch(e=>{main.textContent=e.message})
