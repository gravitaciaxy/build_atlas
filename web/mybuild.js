'use strict';
(() => {
  const s = {accepted:null, draft:'', busy:'', file:false, error:'', treeError:'', point:false, plan:null}
  const resist = {FireResist:'Огонь', ColdResist:'Холод', LightningResist:'Молния', ChaosResist:'Хаос'}
  const defenses = {Life:'Здоровье', EnergyShield:'Энерг. щит', TotalEHP:'EHP', ...resist}
  const fmt = (v, suffix='') => Number.isFinite(v) ? num(v)+suffix : '—'
  const dps = v => fmt(v,' DPS')
  const box = () => document.querySelector('#personalBuild')
  const slots = ['Ring 1','Ring 2','Helmet','Gloves','Boots','Body Armour','Belt','Amulet']

  // Keep the accepted snapshot and its source together. A failed parse, pending
  // poll or incomplete manual edit must never replace a known-good character.
  const shelf='build-atlas:personal-v1'
  const changes=window.BroadcastChannel?new BroadcastChannel(shelf):null
  // Two visible windows can notice the same save. Let the first one recalculate
  // and broadcast it. The other will check again on its normal interval.
  window.pollPersonalSource=(check,skip)=>{
    if(!navigator.locks?.request)return check()
    let started=false
    return navigator.locks.request(shelf+':poll',{ifAvailable:true},lock=>{
      started=true
      return lock?check():skip()
    }).catch(error=>{
      if(started)throw error
      return check()
    })
  }
  let connection, revision=0, queue=Promise.resolve(), pending=false, storageError='', hasSavedBuild=false
  function database(){
    if(!connection)connection=new Promise((resolve,reject)=>{
      const request=indexedDB.open(shelf,1)
      request.onupgradeneeded=()=>request.result.createObjectStore('builds')
      request.onsuccess=()=>{
        const db=request.result
        db.onversionchange=()=>{db.close();connection=null}
        resolve(db)
      }
      request.onblocked=request.onerror=()=>reject(new Error('IndexedDB unavailable'))
    }).catch(err=>{connection=null;throw err})
    return connection
  }
  async function record(value){
    const db=await database()
    return new Promise((resolve,reject)=>{
      const write=value!==undefined
      const tx=db.transaction('builds',write?'readwrite':'readonly')
      const store=tx.objectStore('builds')
      const read=store.get('current')
      let row,changed=false
      read.onsuccess=()=>{
        row=read.result||{revision:0,value:null}
        if(write&&(value===null||row.revision===revision)){
          row={revision:row.revision+1,value}
          store.put(row,'current')
          changed=true
        }
      }
      tx.oncomplete=()=>resolve({row,changed})
      tx.onabort=()=>reject(tx.error)
    })
  }
  function notify(){window.dispatchEvent(new Event('personalbuildchange'))}
  function showStorage(){
    const node=box()?.querySelector('#mbSaved')
    if(!node)return
    const saved=s.accepted
    node.classList.toggle('warm',!!storageError)
    node.textContent=storageError||(saved?.demo?'Учебный пример не заменяет сохранённый билд.':
      saved?'Сохранено локально · '+new Date(saved.savedAt).toLocaleString('ru-RU'):'')
  }
  async function restoreSaved(initial=false){
    if(!initial&&(s.busy||s.draft.trim())){pending=true;return}
    pending=false
    try{
      const {row}=await record()
      if(!initial&&row.revision===revision)return
      if(!initial&&(s.busy||s.draft.trim())){pending=true;return}
      const b=row.value?.accepted, link=row.value?.link
      revision=row.revision
      if(b&&(!b.build||typeof b.build!=='string'||!b.base?.stats||!b.base.items||
          !Array.isArray(b.warnings)||!Number.isFinite(b.savedAt)))throw new Error('Invalid snapshot')
      if(b?.warnings.length && (b.warningLanguage||'ru')!==document.documentElement.lang){
        // Only reformat existing messages. Never recalculate or upload a stored build.
        try {
          const warnings=await post('build-warnings',{warnings:b.warnings})
          if(row.revision!==revision||s.busy||s.draft.trim()){pending=true;return}
          b.warnings=warnings
          b.warningLanguage=document.documentElement.lang
        }catch{} // Keep original warnings if the local service is unavailable.
      }
      Object.assign(s,{accepted:b||null,plan:null,point:false,error:'',treeError:''})
      hasSavedBuild=!!b
      window.restoreCharacterLink(link)
      if(b&&box()?.querySelector('#charConnect'))box().querySelector('#charConnect').open=false
      if(!b&&box()?.querySelector('#charConnect'))box().querySelector('#charConnect').open=true
      storageError=''
      render()
      notify()
    }catch{
      storageError='Не удалось открыть сохранённый билд. Проверь доступ к данным сайта.'
      showStorage()
    }
  }
  function savePersonalBuild(clear=false){
    if(!clear&&(!s.accepted||s.accepted.demo))return Promise.resolve(true)
    const value=clear?null:{accepted:s.accepted,link:window.characterSnapshot()}
    queue=queue.then(async()=>{
      try{
        const {row,changed}=await record(value)
        if(!changed){
          pending=true
          storageError='Билд изменился в другой вкладке. Загружаем последнюю копию.'
          return false
        }
        revision=row.revision
        hasSavedBuild=!!row.value
        storageError=''
        changes?.postMessage(revision)
        return true
      }catch{
        storageError=clear?'Не удалось удалить локальную копию. Проверь доступ к данным сайта.':
          'Браузер не сохранил билд. Проверь свободное место и разрешения сайта.'
        return false
      }finally{showStorage()}
    })
    return queue
  }
  window.savePersonalBuild=()=>savePersonalBuild()
  window.restorePersonalBuild=()=>restoreSaved(true)
  window.detachPersonalFile=async()=>{
    if(!s.accepted?.linkedFile)return
    s.accepted={...s.accepted,linkedFile:false,fileDigest:''}
    await savePersonalBuild()
  }
  if(changes)changes.onmessage=({data})=>{
    if(data>revision)restoreSaved()
  }
  async function forgetBuild(){
    if(s.busy||!confirm('Удалить локальную копию билда и отключить автообновление? Файлы PoB останутся на компьютере.'))return
    status('Удаляю локальную копию…')
    try{
      window.clearCharacterSync()
      const detached=await window.forgetPobFile()
      if(!await savePersonalBuild(true))return
      if(detached===false)storageError='Копия удалена. Проверь разрешение на чтение XML в настройках браузера.'
      Object.assign(s,{accepted:null,plan:null,point:false,error:'',treeError:''})
      window.restoreCharacterLink(null)
      box()?.querySelector('#charConnect')?.setAttribute('open','')
      notify()
    }finally{status('');render()}
  }
  window.personalExport = () => {
    const b=s.accepted, a=b?.base
    return {build:b?.build||'', demo:b?.demo||false,linkedFile:!!b?.linkedFile,fileDigest:b?.fileDigest||'',
      label:a?`${a.className} · ${levelText(a.level)} · ${a.skill}`:''}
  }
  window.personalDirty = () => !!(s.draft.trim() || (s.busy && !s.file) || box()?.querySelector('#lvGoal[open]'))

  function importForm(b) {
    const form = `<form id="mbForm">
      <label for="mbCode"><b>Код экспорта или XML из PoB 2</b></label>
      <p class="sub" id="mbHelp">В PoB открой Import/Export Build → Build Sharing → Generate → Copy. Вставь код сюда. Ссылки Share не подходят.</p>
      <textarea id="mbCode" rows="2" required aria-describedby="mbHelp" spellcheck="false" autocomplete="off"
        placeholder="Вставь код или текст XML · дерево 1.0"></textarea>
      <div class="flex">
        <button type="submit" class="btn main">Импортировать билд</button>
        ${b?demoButton:''}
        <button type="button" class="btn" id="mbReset" ${s.draft?'':'hidden'}>Очистить ввод</button>
      </div>
      <p class="sub">После проверки билд сохранится локально. Вставленный код сам по себе не отслеживает изменения файла.</p>
    </form>`
    return `<details id="mbReplace" ${s.draft?'open':''}><summary>Вставить код или текст XML</summary>${form}</details>`
  }
  const demoButton='<button type="button" class="btn" id="mbDemo">Посмотреть пример · Duelist 17</button>'
  function targets(a) {
    const t = a.stats
    const values = Object.keys(resist).filter(k=>Number.isFinite(t[k]))
    const min = Math.min(...values.map(k=>t[k]))
    const weakest = values.filter(k=>t[k]===min)
    const empty = slots.filter(key=>!a.items[key])
    const attr = ['Str','Dex','Int'].filter(k=>Number.isFinite(t['Req'+k])&&Number.isFinite(t[k]))
      .map(k=>({key:k, margin:t[k]-t['Req'+k]})).sort((a,b)=>a.margin-b.margin)
    return `<div class="mbResists">
      ${Object.entries(resist).map(([k,label])=>`<div><span>${label}</span>
        <b class="${t[k]<0?'remove':''}">${fmt(t[k],'%')}</b></div>`).join('')}</div>
      ${values.length?`<p>Минимум по сопротивлениям · <strong>${weakest.map(k=>resist[k]).join(', ')} ${fmt(min,'%')}</strong>. ${min<0?`До нуля не хватает ${fmt(-min)} п. п.`:''}</p>`:''}
      ${empty.length?`<p>В экспорте пусто · ${empty.join(', ')}. В минмаксе можно проверить вещь для ${empty[0]} без замены занятого слота.</p>`:''}
      ${attr.length?`<p>Запас над требованиями · ${attr.map(v=>v.key+' '+(v.margin>0?'+':'')+fmt(v.margin)).join(' · ')}.</p>`:''}`
  }
  function summary(b) {
    const {base:a, groups, warnings} = b
    const metrics = {TotalDPS:'DPS умения', AverageDamage:'Средний урон', Life:'Здоровье', EnergyShield:'Энерг. щит', TotalEHP:'EHP'}
    const weapons = ['Weapon 1','Weapon 2'].filter(slot=>a.items[slot])
    const enemy = a.enemy && a.enemy!=='None' ? esc(a.enemy) : 'Обычный противник'
    return `<div class="mbReadout">
        <div class="mbStats">${Object.entries(metrics).map(([k,name])=>`<div><span>${name}</span><b>${fmt(a.stats[k])}</b></div>`).join('')}</div>
        <p class="sub">${enemy} · ${levelText(esc(a.enemyLevel))} ${a.showAverage?'· PoB показывает средний урон за действие.':''}</p>
        ${warnings.length?`<details class="mbWarnings" id="mbWarnings" ${a.disabled?'open':''}>
          <summary>Проверь перед сравнением · ${warnings.length}</summary>
          ${warnings.map(t=>`<p>${esc(t)}</p>`).join('')}</details>`:''}
        <div class="mbColumns">
          <div>
            <h3>Оружие · набор ${esc(a.weaponSet)}</h3>
            ${weapons.map(slot=>`<p><b>${esc(a.items[slot])}</b> · ${esc(a.weaponTypes?.[slot]||slot)}</p>`).join('') || '<p>Оружие отсутствует в расчёте.</p>'}
            <details id="mbGear"><summary>Вся экипировка · ${Object.keys(a.items).length}</summary>
              ${Object.entries(a.items).map(([k,v])=>`<div class="bet"><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join('')}</details>
            ${groups?.length?`<details id="mbGems"><summary>Группы камней · ${groups.length}</summary>
              ${groups.map(g=>`<p>${g.map(esc).join(' + ')}</p>`).join('')}
              <p class="small">Группы активного набора из XML. Их совместимость с каждым комплектом оружия проверяй в PoB.</p></details>`:''}
          </div>
          <div><h3>Что проверить при замене</h3>${targets(a)}</div>
        </div>
      </div>`
  }
  function treePanel(b) {
    const {base:a} = b
    const missing = Object.keys(defenses).filter(k=>!Number.isFinite(a.stats[k]))
    const reason = missing.length?'Не хватает показателей защиты · '+missing.map(k=>defenses[k]).join(', '):
      a.disabled || !Number.isFinite(a.stats.TotalDPS) || a.crosscheck?.failed?.length ? 'Проверь основное умение и предупреждения PoB перед подбором.' : ''
    return `<div class="mbTree">
      <h3>Следующее очко пассивок</h3>
      <p class="sub">Найдём соседний узел с наибольшим приростом DPS без потерь здоровья, щита, EHP и сопротивлений.</p>
      ${reason?`<p class="warm">${esc(reason)}</p>`:`<div class="flex mbBudget">
        <label><input id="mbPoint" class="tick" type="checkbox" ${s.point?'checked':''}>
          ${b.demo?'Допустить одно свободное очко для примера':'Есть одно свободное очко общего дерева'}</label>
        <button type="button" class="btn" id="mbFind" ${s.point?'':'disabled'}>Сравнить соседей</button>
      </div>`}
      <details id="mbRules"><summary>Условия подбора</summary><p>Проверяем одно свободное очко и соседние обычные или значимые узлы общего дерева без выбора эффекта. Бюджет наград проверь в «Кампании». Для возврата очка используй минмакс.</p></details>
      <div id="mbPlan" aria-live="polite">${s.plan?decision(s.plan):''}</div>
      <div role="alert" class="remove" id="mbTreeError">${esc(s.treeError)}</div>
    </div>`
  }

  function decision(r) {
    const best = r.ranked[0], base = r.original[0], start = base.stats.TotalDPS
    const usable = r.ranked.some(row=>!row.tree)
    const improved = r.verified && usable && best.tree && best.score > start
    const ties = improved ? r.ranked.slice(1).filter(row=>row.tree&&row.score===best.score) : []
    const node = t=>`${esc(t.name)} · №${esc(t.id)}`
    return `<article class="note">
      <p class="small">Проверено ${r.evaluated-1} соседних узлов и исходный билд · расход до ${base.passives.spent+1} очк.</p>
      ${improved?`<h3 class="add">${node(best.tree.target)}</h3>
        <p>${best.tree.target.stats.map(esc).join(' · ')}</p>
        <p><b>${fmt(start)} → ${dps(best.score)}</b> · +${dps(best.score-start)}${start>0?' (+'+fmt((best.score/start-1)*100,'%)') : ''}</p>
        <p>Потрачено очков · ${base.passives.spent} → ${best.scenarios[0].passives.spent}. Повторный расчёт и импорт совпали.</p>
        ${ties.length?`<p>Тот же DPS · ${ties.map(t=>node(t.tree.target)).join(', ')}.</p>`:''}
        <details><summary>Защита до и после</summary>
          ${Object.entries(defenses).map(([k,name])=>`<div class="bet"><span>${name}</span><b>${fmt(base.stats[k])} → ${fmt(best.scenarios[0].stats[k])}</b></div>`).join('')}</details>
        ${r.code?`<details><summary>Забрать проверенный код для PoB 2</summary>
          <p>Активное дерево с узлом №${esc(best.tree.target.id)}. Скопируй код в Import/Export Build.</p>
          <textarea id="mbOutput" aria-label="Код билда с выбранным узлом" readonly>${esc(r.code)}</textarea>
          <button type="button" class="btn" id="mbCopy">Скопировать код</button></details>`:''}`:
        `<p>${usable?'Среди проверенных соседей нет допустимого прироста DPS.':'Исходный билд не прошёл строгую проверку. Сравнение недоступно.'}</p>`}
      ${r.rejected.length?`<details><summary>Исключено · ${r.rejected.length}</summary>${r.rejected.map(row=>
        `<p><b>${row.tree?node(row.tree.target):'Исходный билд'}</b> · ${[...row.reasons,...row.warnings].map(esc).join(' ')}</p>`).join('')}</details>`:''}
    </article>`
  }
  function status(text, file=false) {
    s.busy=text
    s.file=file
    if(!text&&pending&&!s.draft.trim())restoreSaved()
    const root=box()
    if(!root)return
    root.querySelector('#mbStatus').textContent=text
    for(const input of root.querySelectorAll('#mbView button,#mbView input,#mbView textarea,#mbInput button,#mbInput input,#mbInput textarea')){
      input.disabled=Boolean(text)&&!(file&&input.id==='mbCode') || input.id==='mbFind'&&!s.point
    }
  }
  async function setPersonalBuild(build, {fromFile=false,fromCharacter=false,demo=false,importWarnings=[],
      shouldApply=()=>true,commit,linkedFile=false,fileDigest=''}={}) {
    const external=fromFile||fromCharacter
    const valid=()=>!(external&&window.personalDirty()) && shouldApply()
    if(s.busy||!valid())return false
    s.error=''
    status(demo?'Загружаю пример…':'PoB проверяет экспорт…',external)
    try{
      if(demo)build=(await api('example')).build
      if(!valid())return false
      const {before:base,warnings,cleanBuild,links}=await post('calculate',{build,persist:true})
      if(!demo&&!cleanBuild)throw new Error('Для сохранения билда перезапусти локальный сервер Build Atlas.')
      if(!valid())return false
      const groups=links===undefined?await post('build-summary',{build}).then(info=>info.groups).catch(()=>null):links
      if(!valid())return false
      if(!demo&&!fromFile&&window.hasLinkedFile?.()){
        if(!window.confirm('Отключить привязку XML PoB и загрузить новый билд?'))return false
        await window.forgetPobFile?.()
      }
      if(!valid())return false
      const oldName=window.characterSnapshot()?.source.name
      if(!fromCharacter)window.clearCharacterSync?.()
      commit?.()
      const newName=window.characterSnapshot()?.source.name
      const sameHero=!demo&&!s.accepted?.demo&&s.accepted?.base.className===base.className&&
        !(oldName&&newName&&oldName!==newName)
      const prior=sameHero?s.accepted.destination:null
      const destination=base.ascendancy&&prior?.target?.ascendancy&&prior.target.ascendancy!==base.ascendancy?null:prior
      const issues=new Set([...importWarnings,...warnings,...(base.disabled?[String(base.disabled)]:[])])
      if(base.requiredLevel>base.level)issues.add(`Для экипировки нужен уровень ${base.requiredLevel}.`)
      Object.assign(s,{accepted:{build:cleanBuild||build,base,groups,demo,destination,warnings:[...issues],
        warningLanguage:document.documentElement.lang,
        linkedFile,fileDigest,savedAt:Date.now()},draft:'',
        treeError:'', point:false, plan:null})
      await savePersonalBuild()
      notify()
      const connect=box()?.querySelector('#charConnect')
      if(connect)connect.open=false
      const settings=box()?.querySelector('#mbManage')
      if(settings?.open||demo){
        if(settings)settings.open=false
        if(box())window.scrollTo(0,0)
      }
      return true
    }catch(error){
      if(valid())s.error=error.message
      return false
    }finally{
      status('')
      render()
    }
  }
  async function compare() {
    if(s.busy||!s.point||!s.accepted)return
    s.plan=null
    s.treeError=''
    const {base,build}=s.accepted
    status('PoB ищет доступные узлы…')
    try{
      const {tree}=await post('optimize',{build,tree:{mode:'inspect'}})
      if(!tree.targets.length)throw new Error('В текущем дереве PoB не нашёл доступных соседних узлов для такого поиска.')
      if(tree.spent>=tree.maximum)throw new Error('Уже потрачен максимум очков для уровня. Можно проверить перенос в минмаксе.')
      if(tree.targets.length>63)throw new Error('Больше 63 соседних узлов. Выбери конкретный узел в минмаксе.')
      status(`PoB сравнивает ${tree.targets.length} узл. и проверяет лучший вариант повторным импортом…`)
      const minima=Object.fromEntries(Object.keys(defenses).map(key=>[key,base.stats[key]]))
      const report=await post('optimize',{build, objective:'TotalDPS', budget:0, items:[], strict:true,
        tree:{mode:'add',limit:tree.spent+1},minima})
      const prior=report.original[0]
      if(prior.level!==base.level||prior.skillId!==base.skillId||prior.weaponSet!==base.weaponSet||
        prior.stats.TotalDPS!==base.stats.TotalDPS||prior.passives.spent!==tree.spent)
        throw new Error('Расчёт исходного билда изменился. Обнови экспорт и повтори сравнение.')
      s.plan=report
    }catch(error){s.treeError=error.message}
    finally{status('');render()}
  }
  function render() {
    const root=box()
    if(!root)return
    const b=s.accepted
    const body=root.querySelector('#mbBody')
    const typing=document.activeElement?.id==='mbCode'&&s.draft?document.activeElement:null
    const open=new Set(Array.from(body.querySelectorAll('details[open][id]'),d=>d.id))
    const el=id=>body.querySelector('#'+id)
    const click=(id,fn)=>{if(el(id))el(id).onclick=fn}
    if(s.draft||s.error)el('mbManage').open=true
    el('mbManageTitle').textContent=b?'Импорт и обновление персонажа':'Другие способы импорта · ник, код или файл'
    el('mbInput').innerHTML=importForm(b)+`<div class="flex mbStorage"><span id="mbSaved" role="status" class="small"></span>
      ${b&&!b.demo?'<button type="button" class="btn" id="mbForget">Забыть билд</button>':''}</div>`
    el('mbError').textContent=s.error+(s.error&&b?' План по-прежнему относится к предыдущему импорту.':'')
    el('mbView').innerHTML=b?`<div id="lvPlan"></div>
      <details class="panel lvInspect" id="mbInspect"><summary>Характеристики и расчёт PoB${b.warnings.length?' · предупреждений '+b.warnings.length:''}</summary>
      ${summary(b)}<a class="link" href="#market/builds">История билдов →</a></details>`:
      `<section class="lvHero lvIntro${data.art?.intro?' withArt':''}"><div class="eyebrow">Build Atlas · PoE 2</div>
        <h1>План прокачки</h1>
        <p>Импортируй персонажа, чтобы увидеть следующие пассивки, нужные камни и приоритеты экипировки.</p>
        <div class="flex"><button type="button" class="btn main" id="mbBegin">${data.pobDesktop?'Последний импорт PoB':'Выбрать XML из PoB 2'}</button>
        ${demoButton}</div>
        <button type="button" class="lvHelp" id="mbHelpStart">Как импортировать героя из игры?</button></section>`
    const manage=()=>{
      el('mbManage').open=true
      el('charConnect').open=true
      el('mbManageTitle').focus({preventScroll:true})
      el('mbManage').scrollIntoView({block:'start'})
    }
    if(b)window.renderLeveling(el('lvPlan'),b,{
      manage,tree:treePanel(b),restore:b.demo&&hasSavedBuild,
      choose:async destination=>{
        if(s.accepted!==b||s.busy)return
        b.destination=destination
        await savePersonalBuild()
        if(s.accepted===b)render()
      }
    })
    click('mbBegin',()=>{
      if(s.draft.trim())return manage()
      if(data.pobDesktop)el('charLast').click()
      else body.querySelector('.ps-once').click()
    })
    click('mbHelpStart',()=>{
      manage()
      el('charHelpPanel').open=true
      el('charHelpPanel').scrollIntoView({block:'center'})
    })
    showStorage()
    click('mbForget',forgetBuild)
    click('mbRestore',()=>restoreSaved(true))
    el('mbView').querySelectorAll('details[id]').forEach(d=>{if(open.has(d.id))d.open=true})
    el('mbCode').value=s.draft
    el('mbCode').oninput=e=>{
      s.draft=e.target.value
      el('mbReset').hidden=!s.draft
      s.error=''
      el('mbError').textContent=''
    }
    el('mbForm').onsubmit=e=>{e.preventDefault();setPersonalBuild(s.draft)}
    click('mbDemo',()=>{
      if((!b||b.demo)&&!s.draft||window.confirm('Заменить текущий ввод и импорт учебным примером?'))setPersonalBuild('',{demo:true})
    })
    click('mbReset',()=>{s.draft='';s.error='';render();if(pending)restoreSaved()})
    const optimize=()=>window.fromCalculator({build:b.build,item:'',slot:'Weapon 1',demo:b.demo})
    click('mbOptimize',optimize)
    if(el('mbPoint'))el('mbPoint').onchange=e=>{
      s.point=e.target.checked;s.plan=null;s.treeError=''
      render()
      el('mbPoint').focus({preventScroll:true})
    }
    click('mbFind',compare)
    click('mbCopy',async()=>{
      try{await navigator.clipboard.writeText(s.plan.code);toast('Код скопирован')}
      catch{el('mbOutput')?.select();toast('Нажми Ctrl+C, чтобы скопировать код')}
    })
    status(s.busy,s.file)
    if(typing&&!el('mbCode').disabled){
      el('mbCode').focus({preventScroll:true})
      el('mbCode').setSelectionRange(typing.selectionStart,typing.selectionEnd)
    }
  }
  window.setPersonalBuild=setPersonalBuild
  window.renderPersonalBuild=()=>{
    const root=box()
    if(!root)return
    const newMount=!root.querySelector('#mbBody')
    if(newMount)root.innerHTML=`<div id="mbBody">
      <p id="mbStatus" role="status" class="warm"></p><p id="mbError" class="remove" role="alert"></p>
      <p id="mbAlert" role="status"></p>
      <div id="mbView"></div>
      <details class="panel lvInspect" id="mbManage"><summary id="mbManageTitle"></summary>
        <div id="characterSync"></div><div id="mbInput"></div><div id="fileSync"></div>
      </details></div>`
    render()
    if(newMount){
      window.renderCharacterSync?.()
      window.renderFileSync?.()
      const settings=root.querySelector('#mbManage')
      const showAlert=()=>{
        const alert=root.querySelector('#mbAlert')
        const msg=settings.querySelector('#charMessage[data-tone="warn"], #charMessage[data-tone="error"], .ps-status[data-tone="error"], .ps-status[data-tone="warn"]')
        alert.textContent=settings.open?'':msg?.textContent||''
        alert.className=msg?.dataset.tone==='error'?'remove':'warm'
      }
      settings.ontoggle=()=>{
        if(settings.open)root.querySelector('#charConnect').open=true
        showAlert()
      }
      new MutationObserver(showAlert).observe(settings,{subtree:true,childList:true,attributes:true,attributeFilter:['data-tone']})
      showAlert()
    }
  }
})()
