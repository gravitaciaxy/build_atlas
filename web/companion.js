'use strict'
let live, zones=[], offline=false
async function post(path,payload){
  const res=await fetch('/api/'+path,{method:'POST',headers:{'Content-Type':'application/json','X-Atlas':'1'},body:JSON.stringify(payload)})
  const result=await res.json()
  if(!res.ok)throw Object.assign(new Error(result.error||'Ошибка сервера'),{status:res.status})
  return result
}
function syncLive(s){
  if(live && s.version<=live.version && !offline)return
  const was=live, changed=s.zoneId!==was?.zoneId, oldLevel=level
  const rewardsChanged=JSON.stringify(s.claimed)!==JSON.stringify([...checked])
  offline=false
  live=s;level=s.level;checked=new Set(s.claimed)
  if(changed&&s.act>=1&&s.act<=6)act=s.act
  if(changed||rewardsChanged||oldLevel!==level)save()
  if(!$('#live'))return
  renderLive()
  if(oldLevel!==level){$('#level').value=level;guide()}
  if(changed)renderRewards()
  else if(rewardsChanged){
    for(const box of document.querySelectorAll('#objectives input'))box.checked=checked.has(box.value)
    progress()
  }
  if(rewardsChanged||oldLevel!==level)updateBudget()
}
async function command(action,value){
  try{syncLive(await post('live',{action,value}))}
  catch(e){
    toast(e.message)
    if($('#live')){$('#level').value=level;renderLive();renderRewards()}
  }
}
async function startLive(){
  async function poll(){
    try{
      if(!zones.length)zones=await api('zones')
      let state=await api('live')
      if(!state.migrated)state=await post('live',{action:'migrate',value:[...checked]})
      syncLive(state)
      window.refreshGameProgress?.(state.version)
    }catch{
      if(!offline){offline=true;if($('#live'))renderLive()}
    }
    setTimeout(poll,1300)
  }
  await poll()
}
function renderFarming(){
  const host=$('#live'), atlas=data?.campaignPlans?.atlas
  if(!host||!atlas)return
  const profile=window.campaignProfile?.()
  const heroLevel=profile?.level||live?.level||level
  const end=live?.name==='The Ziggurat Refuge'||live?.act>6
  const first=atlas.tiers[0]
  let box=$('#farmPlan')
  if(!box){
    box=document.createElement('details')
    box.id='farmPlan';box.className='panel'
    host.after(box)
  }
  const prevGoal=$('#farmGoal')?.value||'stones'
  const prevTarget=$('#farmTarget')?.value
  const signature=JSON.stringify([profile?.className,profile?.level,profile?.stats?.FireResist,
    profile?.stats?.ColdResist,profile?.stats?.LightningResist,heroLevel,live?.level,end,live?.online])
  if(box.dataset.key===signature)return
  box.dataset.key=signature
  const expanded=end||heroLevel>=first.level
  if(expanded&&box.dataset.ready!=='yes')box.open=true
  box.dataset.ready=expanded?'yes':'no'
  const gear=profile?.stats
  const gaps=['Fire','Cold','Lightning'].filter(x=>gear?.[x+'Resist']<0)
  const below=atlas.tiers.filter(t=>t.level<=heroLevel).at(-1)
  const link=r=>`<a class="link" href="${go(r.id)}">${esc(r.name)} ↗</a>`
  const useLevel=profile&&!live?.online&&live?.level!==profile.level&&live
  box.innerHTML=`<summary>После актов · Атлас и фарм</summary>
    <div class="farmBody">
      <div class="bet"><strong>${profile?esc(profile.className):'Трекер кампании'} · ${levelText(heroLevel)}</strong>
        ${useLevel?'<button class="btn" id="farmUseLevel">Взять уровень из билда для трекера</button>':''}</div>
      <p>${end?'У Doryani забери книгу и Waystone. Прочитай книгу и вставь камень в Map Device.':
        'Закончи шестой акт и открой The Ziggurat Refuge. У Doryani забери книгу и первый Waystone.'}</p>
      <p class="sub">Первый ориентир · ${link({id:'waystone:1',name:'Waystone T1'})} · ${levelText(first.level)}
        ${below&&below.tier>1?` · По уровню зоны до T${below.tier} (${levelText(below.level)})`:''}</p>
      <p class="small">Уровень зоны помогает сравнить карты. Доступ и сложность зависят от твоего Атласа и свойств карты.</p>
      ${gaps.length?`<p class="warm">Перед повышением тира проверь отрицательные сопротивления · ${gaps.map(k=>k+' '+num(gear[k+'Resist'])+'%').join(', ')} · <a class="link" href="#optimizer">Сравнить экипировку →</a></p>`:''}
      <label>Цель фарма <select id="farmGoal">
        <option value="stones">Запас Waystone</option>
        <option value="xp">Опыт</option>
        <option value="essences">Эссенции</option>
        ${atlas.targets.length?'<option value="unique">Уникальный предмет</option>':''}
      </select></label>
      <label id="farmPick">Предмет <select id="farmTarget">
        ${atlas.targets.map(t=>`<option value="${esc(t.id)}">${esc(t.item)}</option>`).join('')}
      </select></label>
      <div id="farmResult" aria-live="polite"></div>
    </div>`
  const goal=$('#farmGoal'),target=$('#farmTarget')
  goal.value=prevGoal
  if(prevTarget)target.value=prevTarget
  function draw(){
    const key=goal.value, branch=atlas.branches[key]
    $('#farmPick').hidden=key!=='unique'
    const t=atlas.targets.find(t=>t.id===target.value)
    if(key==='unique'&&t){
      $('#farmResult').innerHTML=`<b>${link(t.map)} → ${esc(t.boss)}</b>
        <p>${link({id:t.id,name:t.item})} · ${textLink(t.url,t.wikiDate?'PoE2 Wiki · '+t.wikiDate.slice(0,10):'PoB')}</p>
        ${t.map.noXP?'<p class="warm">На этой карте нельзя получить или потерять опыт.</p>':''}
        <p class="small">Проверь условия входа. Выпадение с босса не гарантировано.</p>`
      return
    }
    const maps=atlas.goals[key]||[]
    const tip={stones:'Ищи сундук с Waystone на одной из этих карт.',
      xp:'Бонус к опыту. Монстры на этой карте не оставляют предметов.',
      essences:'Здесь редкие монстры заключены в эссенции. Босс поглощает их эссенции.'}
    $('#farmResult').innerHTML=maps.length?`<p>${tip[key]}</p>
      <div class="farmMaps">${maps.map(link).join('')}</div>
      ${branch?.length?`<details><summary>Ветка от старта Атласа</summary>
        <ol>${branch.map(step=>`<li>${link(step)}<small>${esc(step.stats.find(x=>x.includes('Waystone'))||step.stats[0])}</small></li>`).join('')}</ol>
        <p class="small">Проверь доступные очки и уже взятые узлы в игре.</p></details>`:''}`:
      '<p>В этом снимке нет подходящих карт.</p>'
  }
  goal.onchange=target.onchange=draw
  if(useLevel)$('#farmUseLevel').onclick=()=>command('level',profile.level)
  draw()
}
window.addEventListener('personalbuildchange',renderFarming)
function renderLive(){
  const el=$('#live'),s=live
  renderFarming()
  if(!s||offline){el.innerHTML='<p class="note">Связь с трекером прервана. Повторяю подключение…</p>';return}
  const expanded=!!$('#live .livefoot details[open]')
  const moreOpen=!!$('#steps details[open]')&&el.dataset.zone===s.zoneId
  el.dataset.zone=s.zoneId||''
  const zoneLevel=s.areaLevel&&!/town/i.test(s.zoneId),delta=s.level-s.areaLevel
  const state=s.manual?'Просмотр':!s.auto?'На паузе':s.online?'Client.txt':'Журнал не найден'
  const stamp=s.zoneAt?.replaceAll('/','.')||''
  const sorted=[...zones].sort((a,b)=>a.act-b.act||a.name.localeCompare(b.name))
  const status=s.manual?'Вернуться к игре':s.auto?'Пауза':'Продолжить'
  const task=r=>`<label class="step ${r.done?'complete':''}">
      <input class="tick" type="checkbox" value="${esc(r.id)}" ${r.done?'checked':''} ${r.auto?'disabled':''}>
      <span>${esc(r.text)} ${r.optional?'<small>По желанию</small>':''}
      ${r.reward?`<strong>${esc(r.reward)}</strong>`:''}${r.auto?`<small>${r.signal?'Реплика · '+esc(r.signal):'Переход из журнала'}</small>`:''}</span></label>`
  const first=s.steps.length>6?3:s.steps.length
  const missingLog=window.buildAtlasDesktop && s.auto && !s.manual && !s.online
  el.innerHTML=`<div class="bet livehead">
    <div><div class="eyebrow">${s.act?'Акт '+s.act+' &nbsp; / &nbsp; ':''}${esc(state)}</div>
      <div class="flex"><h2>${esc(s.name||'Ожидаю входа в локацию')}</h2>
      ${zoneLevel?`<span class="tag ${Math.abs(delta)>2?'gold':''}" title="Уровень персонажа минус уровень зоны">Зона ${s.areaLevel} · ${delta===0?'±0':delta>0?'+'+delta:delta}</span>`:''}</div>
    </div>
    <div class="flex">
      ${s.manual||!s.auto?`<button class="btn main" id="resume">${status}</button>`:''}
      ${s.supportsOverlay?`<button class="btn" id="overlay">${s.overlay?'Скрыть оверлей':'Показать оверлей'}</button>`:''}
      ${s.clickthrough?'<button class="btn main" id="unlock">Вернуть клики</button>':''}
    </div></div>
    ${s.profileAmbiguous?'<p class="warm">В журнале несколько персонажей. Укажи уровень кампании вручную. В «Моём билде» уровень отслеживается по нику.</p>':''}
    <div id="steps">${missingLog?'<p class="sub">Открой «Файлы» и выбери Client.txt в папке logs игры. Пока журнал недоступен, зону можно выбрать вручную.</p>':''}
      ${s.steps.slice(0,first).map(task).join('')||
      (missingLog?'':'<p class="sub">Нет маршрута для этой зоны. Можно выбрать другую в настройках.</p>')}
      ${s.steps.length>first?`<details ${moreOpen?'open':''}><summary>Остальные шаги · ${s.steps.length-first}</summary>${s.steps.slice(first).map(task).join('')}</details>`:''}</div>
    <div class="livefoot bet"><details ${expanded?'open':''}><summary>Настроить трекер</summary>
      <div class="flex mtop">
      <select id="preview" aria-label="Предпросмотр зоны"><option value="">По журналу игры</option>
      ${sorted.map(z=>`<option value="${esc(z.id)}" ${z.id===s.manual?'selected':''}>${z.act} · ${esc(z.name)}</option>`).join('')}</select>
      <button id="autotrack" class="btn">${s.auto?'Остановить чтение':'Включить чтение'}</button>
      ${s.supportsOverlay?`<label class="flex"><input type="checkbox" class="tick" id="pass" ${s.clickthrough?'checked':''}>Пропускать клики в игру</label>
      <button class="btn" id="resetPos">Вернуть окно вправо</button>`:''}</div>
      <p class="sub">Трекер читает зоны, уровни всех классов и отдельные реплики NPC в локальном Client.txt. Чат не сохраняется. Переходы и распознанные события отмечаются автоматически. Подтверди награды вручную. В режиме просмотра отметки тоже сохраняются.</p>
      <p class="small">Уровень ${s.levelManual?'задан вручную':'из журнала · '+esc(s.levelAt)}. ${s.supportsOverlay?'Тяни окно за заголовок. Ромб фиксирует его положение. Для игры подойдёт оконный режим без рамки.':''}</p>
      ${s.source?textLink(s.source,'Источник маршрута'):''}
      </details><span class="small">${s.manual?'Показана выбранная зона':stamp?(s.fromZone?'Из '+esc(s.fromZone):'Последний вход')+' · '+esc(stamp):'Жду событие зоны'}</span></div>`
  $('#steps').onchange=e=>command('step',{id:e.target.value,done:e.target.checked})
  $('#preview').onchange=e=>command('manual',e.target.value||null)
  $('#autotrack').onclick=()=>command('auto',!s.auto)
  if($('#resume'))$('#resume').onclick=()=>command('auto',true)
  if($('#unlock'))$('#unlock').onclick=()=>command('clickthrough',false)
  if(s.supportsOverlay){
    $('#overlay').onclick=()=>command('overlay',!s.overlay)
    $('#pass').onchange=e=>command('clickthrough',e.target.checked)
    $('#resetPos').onclick=()=>command('pos',null)
  }
}
const gearSlots=['Weapon 1','Weapon 2','Helmet','Body Armour','Gloves','Boots','Amulet','Ring 1','Ring 2','Belt']
const sampleItem=`Item Class: Two Hand Swords
Rarity: Normal
Rippled Longsword
--------
Two Hand Sword
Physical Damage: 18-38
Critical Hit Chance: 8.00%
Attacks per Second: 1.25
--------
Requirements:
Level: 16
Str: 21
Dex: 16
--------
Item Level: 17
--------
Hits have 10% chance to refresh Bleeding Duration (implicit)`
const metrics=[
 ['Урон',[['TotalDPS','DPS основного умения'],['AverageDamage','Средний урон за атаку'],['AverageHit','Средний урон попадания'],['FullDPS','Full DPS по настройкам PoB'],['TotalDot','Урон со временем / с'],['Speed','Атак или применений / с'],['HitChance','Шанс попадания','%'],['CritChance','Шанс крита','%']]],
 ['Защита',[['Life','Здоровье'],['EnergyShield','Энергетический щит'],['Armour','Броня'],['Evasion','Уклонение'],['EvadeChance','Шанс уклонения','%'],['BlockChance','Шанс блока','%'],['TotalEHP','Эффективное здоровье'],['PhysicalMaximumHitTaken','Макс. физический удар'],['FireResist','Огонь','%'],['ColdResist','Холод','%'],['LightningResist','Молния','%'],['ChaosResist','Хаос','%']]],
 ['Ресурсы и атрибуты',[['ManaUnreserved','Свободная мана'],['ManaCost','Стоимость маны'],['ManaCostPerSecond','Расход маны / с'],['ManaRegen','Восстановление маны / с'],['LifeRegen','Восстановление здоровья / с'],['SpiritUnreserved','Свободный дух'],['Str','Сила'],['Dex','Ловкость'],['Int','Интеллект']]]
]
const calcState={item:'',slot:'Weapon 1',result:null,running:false}
const historyKey='build-atlas:pob-history:1.0'
function getHistory(){
  try{const h=JSON.parse(localStorage.getItem(historyKey));return Array.isArray(h)?h:[]}catch{return []}
}
function saveReport(report){
  try{localStorage.setItem(historyKey,JSON.stringify([report,...getHistory()].slice(0,20)))}
  catch{toast('Не удалось сохранить историю расчётов')}
}
function historyList(){
  const history=getHistory()
  $('#reports').innerHTML=history.length?`<details><summary>История расчётов · ${history.length}</summary>
    <p class="small">Последние 20 результатов хранятся локально. Код экспорта и текст предмета в историю не входят.</p>
    ${history.map((r,i)=>`<button class="report" data-report="${i}"><span>${esc(r.date)} · ${esc(r.before.className)} ${esc(r.before.level)} · ${esc(r.before.skill)}${r.demo?' · пример':''}</span><b>${r.after?esc(r.after.items?.[r.slot])+' · ':''}${esc(num((r.after||r.before).stats.TotalDPS??0))} DPS ↗</b></button>`).join('')}</details>`:''
  $('#reports').onclick=e=>{
    const row=e.target.closest('button[data-report]')
    if(row&&!calcState.running){calcState.result={...history[+row.dataset.report],historical:true};renderReport();$('#out').scrollIntoView({block:'start'})}
  }
}
function renderReport(){
  const out=$('#out'),r=calcState.result
  if(!out)return
  if(calcState.running){out.innerHTML='<div class="panel pending">PoB пересчитывает билд…</div>';return}
  if(!r){out.innerHTML='';return}
  const {before:a,after:b,slot}=r
  const fmt=(v,u='')=>Number.isFinite(v)?num(v)+u:'—'
  const delta=(key,u)=>{
    const x=a.stats[key],y=b.stats[key]
    if(!Number.isFinite(x)||!Number.isFinite(y))return '—'
    const d=y-x, sign=d>0?'+':''
    const cost=key==='ManaCost'||key==='ManaCostPerSecond'
    const cls=d===0?'muted':(d>0)!==cost?'add':'remove'
    const rel=d&&x>0&&key==='TotalDPS'?' ('+sign+fmt(100*d/x,'%')+')':''
    return `<span class="${cls}">${sign}${fmt(d,u?' п.п.':'')}${rel}</span>`
  }
  const statTable=metrics.map(([group,rows])=>{
    const show=rows.filter(([k])=>(Number.isFinite(a.stats[k])||Number.isFinite(b?.stats[k]))&&
      (!['FullDPS','TotalDot'].includes(k)||a.stats[k]||b?.stats[k]))
    if(!show.length)return ''
    return `<tr class="category"><th colspan="${b?4:2}">${group}</th></tr>`+show.map(([k,label,u])=>`<tr>
      <td>${label}</td><td>${fmt(a.stats[k],u)}</td>${b?`<td>${fmt(b.stats[k],u)}</td><td>${delta(k,u)}</td>`:''}</tr>`).join('')
  }).join('')
  out.innerHTML=`<section class="panel">
    ${r.historical?'<p class="note">Сохранённый результат. Текущий билд и поля ввода не изменились.</p>':''}
    <div class="bet"><div><div class="eyebrow">${r.demo?'Пример · ':''}${esc(a.className)} · ${esc(a.ascendancy||'без восхождения')} · ${levelText(esc(a.level))}</div>
    <h2>${esc(a.skill)}${b&&a.skill!==b.skill?' → '+esc(b.skill):''}</h2></div>
    <span class="small">${esc(r.date)} · PoB ${esc(cur.pob)}</span></div>
    <p class="sub">${a.enemy&&a.enemy!=='None'?'Противник '+esc(a.enemy):'Обычный противник'}${a.enemyLevel?' · '+levelText(esc(a.enemyLevel)):''} · набор ${esc(a.weaponSet)}. Условия боя взяты из экспорта.</p>
    ${b?`<div class="swap"><small>${esc(slot)}</small> ${esc(a.items?.[slot]||'Пусто')} <span>→</span> ${esc(b.items?.[slot]||'Пусто')}</div>`:''}
    ${r.warnings.map(x=>`<p class="note mtop">${esc(x)}</p>`).join('')}
    ${a.showAverage?'<p class="sub">Для этого умения PoB показывает средний урон за действие. DPS вынесен отдельно.</p>':''}
    <div class="tablewrap"><table><thead><tr><th>Показатель</th><th>${b?'Было':'Значение'}</th>${b?'<th>Стало</th><th>Изменение</th>':''}</tr></thead><tbody>${statTable}</tbody></table></div>
    ${window.optimizerChecks(a,b?' до замены':'')}
    ${b?window.optimizerChecks(b,' после замены'):''}
    <details class="mtop"><summary>Экипировка из экспорта</summary>
      ${Object.entries(a.items||{}).map(([k,v])=>`<div class="bet"><span class="muted">${esc(k)}</span><b>${esc(v)}</b></div>`).join('')}</details>
    <p class="small mtop">DPS основного умения — TotalDPS в PoB. Full DPS зависит от включённых в расчёт групп. Неподдержанные моды и условия боя могут менять результат. Проверь предупреждения PoB перед покупкой.</p>
    </section>`
}

function singleItemFields(){
  return `<div id="calcFields">
    <div class="bet"><h2>Замена одного предмета</h2>
      <label class="flex">Слот <select id="slot">${gearSlots.map(s=>`<option ${calcState.slot===s?'selected':''}>${s}</option>`).join('')}</select></label>
    </div>
    <p class="sub">Вставь текст предмета из английского клиента. Оставь поле пустым для расчёта текущего билда.</p>
    <textarea id="item" aria-label="Новый предмет" spellcheck="false" placeholder="Ctrl+C в игре, затем Ctrl+V сюда">${esc(calcState.item)}</textarea>
  </div>`
}
async function calculateItem(build,demo){
  const c=calcState
  c.running=true
  try{
    const res=await post('calculate',{build,item:c.item,slot:c.slot})
    c.result={...res,date:new Date().toLocaleString('ru-RU'),slot:c.slot,demo}
    saveReport(c.result)
  }finally{c.running=false}
}
