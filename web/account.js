'use strict';
(() => {
  const localDelay=10_000, accountDelay=125_000
  const root=()=>document.getElementById('characterSync')
  const visible=()=>!document.hidden
  const el=id=>root()?.querySelector('#'+id)
  const time=()=>new Date().toLocaleTimeString('ru-RU')
  const apiAccount=(action,args={})=>post('account',{action,...args})
  const state={
    nick:'', accountName:'', status:null, roster:[], accountError:'', loading:false,
    source:null, auto:false, due:0, message:'', tone:'', busy:false, generation:0
  }
  let timer, accountRequest=0, started=false
  const active=()=>state.busy||state.auto
  window.characterSyncActive=active
  window.characterImportBusy=()=>state.busy
  // Keep failed imports visible where a player is about to shop, even
  // when the character settings are collapsed or another poll starts.
  window.gearImportIssue=()=>state.issue||''
  window.refreshGearImport=()=>{
    const src=state.source
    if(src&&['last','local','account'].includes(src.mode)&&!window.optimizerBusy?.())
      return load(src.mode,src.name,{force:true})
  }
  // An explicit shopping search can arrive between two normal sync ticks.
  // Compare the local digest now. No account requests, clipboard or UI actions.
  window.checkGearImport=async()=>{
    const src=state.source
    if(!['last','local'].includes(src?.mode))return !state.issue&&window.checkGearProgress()
    // Let an existing background poll finish before reading its digest.
    if(state.busy){
      await new Promise(resolve=>{
        const done=()=>{
          clearTimeout(timer)
          window.removeEventListener('gearimportchange',check)
          resolve()
        }
        const check=()=>{if(!state.busy)done()}
        const timer=setTimeout(done,60000)
        window.addEventListener('gearimportchange',check)
      })
    }
    if(state.busy||window.personalDirty()||state.source?.mode!==src.mode||state.source.name!==src.name)return false
    const ok=await window.pollPersonalSource(
      ()=>state.source?.mode===src.mode&&state.source.name===src.name&&load(src.mode,src.name,{poll:true,gear:true}),()=>false)
    return !!ok&&state.source?.mode===src.mode&&state.source.name===src.name&&!state.issue&&window.checkGearProgress()
  }
  function gearIssue(issue=''){
    state.issue=issue
    window.dispatchEvent(new Event('gearimportchange'))
  }
  function notifyFileSync(){
    window.dispatchEvent(new Event(active()?'charactersyncactive':'charactersyncidle'))
  }
  function message(text,tone=''){
    state.message=text
    state.tone=tone
    const node=el('charMessage')
    if(node){
      node.dataset.tone=tone
      if(node.textContent!==text)node.textContent=text
    }
  }
  function next(){
    clearTimeout(timer)
    if(!started||!state.auto||!visible()||state.busy)return
    timer=setTimeout(()=>{
      if(!visible()||!state.auto)return
      if(window.personalDirty()||window.optimizerBusy?.()){
        message('Автообновление на паузе. Заверши расчёт или очисти ручной ввод.','warn')
        state.due=Date.now()+localDelay
        next()
        return
      }
      const source=state.source
      window.pollPersonalSource(()=>{
        if(state.auto&&state.source===source)return load(source.mode,source.name,{poll:true})
      },()=>{
        if(!state.auto||state.source!==source)return
        state.due=Date.now()+(source.mode==='account'?accountDelay:localDelay)
        next()
      })
    },Math.max(0,state.due-Date.now()))
  }
  function stop(clear=false){
    state.auto=false
    state.generation++
    state.busy=false
    clearTimeout(timer)
    if(clear){state.source=null;gearIssue()}
    message(clear?'':state.source?.mode==='last'?
      'Build Atlas больше не проверяет файл. Чтобы остановить запросы к игре, сними галочку Auto-refresh в PoB.':
      'Автообновление выключено. Текущий билд сохранён локально.')
    if(!clear)window.savePersonalBuild()
    update()
    notifyFileSync()
  }
  window.clearCharacterSync=()=>stop(true)
  // Keep only the metadata needed to locate and recalculate this character.
  // The account session, roster and raw API response never go into IndexedDB.
  window.characterSnapshot=()=>{
    const src=state.source
    if(!src)return null
    const fields=['mode','name','digest','file','match','matches','sourceTime','mainGroup','groups',
      'questRewards','warnings','importWarnings','updated']
    return {auto:state.auto,source:Object.fromEntries(fields.map(k=>[k,src[k]]))}
  }
  window.restoreCharacterLink=link=>{
    clearTimeout(timer)
    state.generation++
    state.busy=false
    const src=link?.source
    state.source=src||null
    gearIssue()
    state.nick=src?.mode==='local'?src.name:''
    if(el('charName'))el('charName').value=state.nick
    state.auto=!!(link?.auto&&src?.name&&['local','last','account'].includes(src.mode))
    state.due=0
    message('')
    update()
    if(started){notifyFileSync();next()}
  }
  window.startCharacterSync=()=>{started=true;next()}

  function accountView(){
    const node=el('charAuth')
    if(!node)return
    const {status,loading,accountError,roster,accountName}=state
    const unavailable=status?.available===false&&!status.connected
    el('charAccessHint').hidden=!unavailable
    el('charMoreLabel').textContent=unavailable?'Импорт JSON и условия входа в GGG':'Импорт JSON персонажа'
    let body=''
    if(status?.connected){
      body=`<div class="flex">
        ${roster.length?`<label>Персонаж PoE 2
          <select id="charAccountName">${roster.map(c=>`<option value="${esc(c.name)}" ${accountName===c.name?'selected':''}>
            ${esc(c.name)} · ${esc(c.class)} · ${levelText(esc(c.level))} · ${esc(c.league)}</option>`).join('')}</select>
          </label>
          <button type="button" class="btn" id="charPull">Импорт из аккаунта</button>`:''}
        <button type="button" class="btn" id="charList">Обновить список</button>
        <button type="button" class="btn" id="charLogout">Отключить аккаунт</button></div>
        ${!roster.length&&!loading&&!accountError?'<p>В аккаунте не найдено персонажей PoE 2.</p>':''}`
    }else if(status?.available){
      body=`<div class="flex"><button type="button" class="btn" id="charLogin">Войти через Path of Exile</button>
        <span class="small">Доступ к персонажам по OAuth. Вводи пароль только на сайте Path of Exile.</span></div>`
    }else if(accountError){
      body='<button type="button" id="charRetry" class="btn">Проверить подключение</button>'
    }
    node.innerHTML=body+(loading?'<p role="status">Проверяю подключение…</p>':'')+
      (accountError?`<p role="alert" class="remove">${esc(accountError)}</p>`:'')
    node.querySelectorAll('button,select').forEach(button=>button.disabled=loading||state.busy)
    if(el('charAccountName'))el('charAccountName').onchange=e=>{state.accountName=e.target.value}
    if(el('charPull'))el('charPull').onclick=()=>load('account',state.accountName)
    for(const [id,op] of Object.entries({charLogin:'login',charList:'list',charLogout:'disconnect',charRetry:'status'})){
      if(el(id))el(id).onclick=()=>account(op)
    }
  }
  async function account(action='status'){
    if(action==='login'&&window.personalDirty()&&
       !window.confirm('Вход перезагрузит страницу. Несохранённый черновик очистится. Продолжить?'))return
    if(action==='disconnect'&&state.source?.mode==='account')stop()
    const request=++accountRequest
    state.loading=true
    state.accountError=''
    accountView()
    try{
      if(action==='login'){
        const {url}=await apiAccount('login')
        const dest=new URL(url)
        if(dest.origin!=='https://www.pathofexile.com'||dest.pathname!=='/oauth/authorize'||dest.username||dest.password)
          throw new Error('Вход отменён. Неверный адрес авторизации Path of Exile.')
        if(request===accountRequest&&root())location.assign(dest.href)
        return
      }
      if(action==='disconnect'){
        await apiAccount('disconnect')
        if(request!==accountRequest)return
        state.status={available:true,connected:false}
        state.accountName=''
        state.roster=[]
        if(state.source?.mode==='account'){stop(true);window.savePersonalBuild()}
        message('Аккаунт отключён. Локальную копию можно удалить кнопкой «Забыть билд».')
        return
      }
      const status=await apiAccount('status')
      if(request!==accountRequest)return
      state.status=status
      if(status.connected){
        const {characters}=await apiAccount('list')
        if(request!==accountRequest)return
        state.roster=characters
        if(!characters.some(c=>c.name===state.accountName))state.accountName=characters[0]?.name||''
      }else{
        state.roster=[]
        state.accountName=''
      }
    }catch(error){
      if(request===accountRequest)state.accountError=error.message
    }finally{
      if(request===accountRequest){state.loading=false;accountView()}
    }
  }

  function showSourceTime(seconds){
    const stamp=el('charSourceTime')
    if(stamp)stamp.textContent=new Date(seconds*1000).toLocaleString('ru-RU')
  }
  function sourceView(){
    const node=el('charSource')
    if(!node)return
    const src=state.source
    if(!src){node.innerHTML='';return}
    const local=src.mode==='local'
    const last=src.mode==='last'
    const title=local?'Сохранение PoB':last?'Последний импорт PoB':src.mode==='account'?'Аккаунт PoE 2':'Файл JSON'
    const groups=src.groups?.filter(g=>g.enabled!==false)||[]
    const interval=local||last?'10 с':'125 с'
    node.innerHTML=`<div class="charSummary">
      <div><b>${title}${src.name?' · '+esc(src.name):''}</b>
        ${last?'<p class="small">Получено в PoB · <span id="charSourceTime"></span></p>':
          `<span class="small"> · загружено ${esc(src.updated)}</span>`}
        ${local?`<p class="small">${esc(src.file)} · ${src.match==='hash'?'совпал хеш ника':'совпало только имя файла, проверь персонажа'}${src.matches>1?' · найдено файлов '+esc(src.matches):''}</p>`:''}
      </div>
      ${src.mode!=='json'?`<button type="button" id="charAuto" class="btn">${state.auto?'Остановить автообновление':'Автообновление · каждые '+interval}</button>`:''}
    </div>
    ${state.auto&&last?`<p class="small">Пока окно видно, Build Atlas проверяет локальный файл каждые ${interval}. Обновление из игры включается отдельно в PoB.</p>`:
      state.auto?`<p class="small">Проверяем ${local?'сохранённый XML':'данные в GGG'} каждые ${interval} в любом открытом разделе. После перезагрузки проверка продолжится.</p>`:''}
    ${src.questRewards?.length?`<p class="small">Награды в расчёте PoB · ${src.questRewards.map(esc).join(', ')}</p>`:''}
    ${groups.length?`<div class="flex charGroups">
      <label>Основное умение
        <select id="charGroup">${groups.map(g=>`<option value="${esc(g.index)}" ${g.index===src.mainGroup?'selected':''}>
          №${esc(g.index)} · ${esc(g.name)}</option>`).join('')}</select>
      </label>
      <button type="button" class="btn" id="charSwitch">Пересчитать умение</button>
    </div>`:''}`
    if(last)showSourceTime(src.sourceTime)
    if(el('charAuto'))el('charAuto').onclick=()=>{
      if(state.auto){stop();return}
      if(window.hasLinkedFile?.())return message('Сначала отключи привязку XML кнопкой «Забыть файл».','warn')
      state.auto=true
      state.due=Date.now()
      message('Автообновление включено.','ok')
      window.savePersonalBuild()
      update()
      notifyFileSync()
      next()
    }
    if(el('charSwitch'))el('charSwitch').onclick=()=>{
      const index=Number(el('charGroup').value)
      if(index===src.mainGroup)return message('Это умение уже выбрано.')
      load(src.mode,src.name,{index})
    }
  }
  function update(){
    if(!root())return
    sourceView()
    message(state.message,state.tone)
    controls()
  }
  function controls(){
    if(!root())return
    for(const control of root().querySelectorAll('input,select,button')){
      if(control.id==='launchPob')continue
      control.disabled=(state.busy&&!(control.id==='charAuto'&&state.auto))||
        (!!control.closest('#charAuth')&&state.loading)
    }
  }

  async function importJSON(file){
    if(file.size>2*1024*1024)throw new Error('Файл JSON больше 2 МиБ.')
    let raw
    try{raw=JSON.parse((await file.text()).replace(/^\uFEFF/,''))}
    catch{throw new Error('Не удалось прочитать JSON персонажа в UTF-8.')}
    if(!raw||Array.isArray(raw)||typeof raw!=='object')throw new Error('Нужен объект персонажа в формате JSON.')
    // Keep only the fields read by _prepare_character, even for an unwrapped response.
    const hero=Object.hasOwn(raw,'character')?raw.character:raw
    if(!hero||Array.isArray(hero)||typeof hero!=='object')throw new Error('В файле нет записи персонажа PoE 2.')
    const fields=['class','level','equipment','jewels','passives','skills','deleted','expired']
    const data={character:Object.fromEntries(fields.filter(k=>Object.hasOwn(hero,k)).map(k=>[k,hero[k]]))}
    return post('character-import',{data})
  }
  async function changeGroup(row,index){
    const {build}=await post('character-group',{build:row.build,index})
    // The automatic choice described by the initial import no longer applies.
    // The recalculated PoB summary below shows the actual skill and encounter.
    const warnings=(row.warnings||[]).map(w=>w.startsWith('PoB выбрал умение ')
      ? 'Проверь бой и оценочный штраф сопротивлений перед сравнением.' : w)
    return {...row,build,mainGroup:index,skill:undefined,warnings}
  }
  async function load(mode,name,{poll=false,index=null,file=null,force=false,gear=false}={}){
    if(state.busy||!visible()&&!gear)return
    if(window.personalDirty())return message('Сначала заверши расчёт или очисти ручной ввод.','warn')
    if(mode!=='json'&&mode!=='last'&&!name)return message('Укажи имя персонажа.','warn')
    const old=state.source
    let same=old?.mode===mode&&old.name===name&&mode!=='json'
    if(!poll&&index===null&&state.auto&&!same&&
        !window.confirm('Остановить автообновление выбранного персонажа после нового импорта?'))return
    if(poll&&window.hasLinkedFile?.()){
      stop()
      return message('Обновление остановлено. Уже подключён XML.','warn')
    }
    const token=++state.generation
    const active=()=>state.generation===token
    const valid=()=>active()&&!window.personalDirty()
    const previous=same&&!force?old.digest||'':''
    state.busy=true
    window.dispatchEvent(new Event('gearimportchange'))
    clearTimeout(timer)
    if(!poll){
      message(index!==null?'Меняю основное умение…':mode==='local'?'Проверяю локальные XML…':'Загружаю персонажа…')
      update()
    }
    let redraw=!poll
    notifyFileSync()
    try{
      let row
      if(index!==null){
        row=await changeGroup({...old,build:window.personalSourceBuild()},index)
      }else if(mode==='local')row=await post('local-character',{name,previous})
      else if(mode==='last'){
        row=await post('pob-last',{name,previous})
        if(!row.name||name&&row.name!==name)throw new Error('В PoB выбран другой персонаж.')
        name=row.name
        same=old?.mode===mode&&old.name===name
      }
      else if(mode==='account')row=await apiAccount('pull',{name,previous})
      else row=await importJSON(file)
      if(!valid())return
      // While PoB rewrites a file the only remaining match can be an
      // unrelated XML named after the character. Never silently lose identity.
      if(same&&mode==='local'&&old.match==='hash'&&row.match!=='hash'){
        if(poll){
          gearIssue('Ник в XML больше не подтверждён.')
          return message('Ник в XML больше не подтверждён. Совпало только имя файла. Сохранён прежний билд. Повторю проверку.','warn')
        }
        if(!window.confirm('Ник в XML больше не подтверждён. Заменить билд по одному имени файла?'))return
      }
      if(same&&index===null&&(mode==='last'||mode==='account')&&row.build){
        // Compare two character snapshots. A game level overlaid on the
        // calculator or a planned level from a saved XML is not a snapshot.
        const previousLevel=window.personalExport().sourceLevel
        if(Number.isInteger(row.level)&&row.level<previousLevel){
          if(poll){
            gearIssue('В новом ответе уровень ниже предыдущего.')
            return message('В новом ответе уровень ниже предыдущего. Сохранён прежний билд. Повторю проверку.','warn')
          }
          if(!window.confirm('В новом ответе уровень ниже предыдущего. Заменить сохранённый билд?'))return
        }
      }
      // The digest covers clean XML only. Import metadata can change while
      // the actual tree and gear stay identical.
      if(mode==='local'&&previous&&previous===row.digest&&!row.build&&row.match!==old.match)
        row.build=window.personalSourceBuild()
      if(!row.build){
        if(!previous||previous!==row.digest)throw new Error('Нет данных для импорта.')
        gearIssue()
        if(mode==='local'&&(old.file!==row.file||old.matches!==row.matches)){
          Object.assign(old,{file:row.file,matches:row.matches})
          redraw=true
          window.savePersonalBuild()
        }
        if(mode==='last'&&old.sourceTime!==row.sourceTime){
          // A fresh PoB response may contain the same build. Keep the pending
          // skill selection and the last calculation intact.
          old.sourceTime=row.sourceTime
          showSourceTime(row.sourceTime)
          window.savePersonalBuild()
        }
        if(mode==='last'&&window.campaignProfile()?.level>window.personalExport().sourceLevel)
          message('В Client.txt уровень выше, чем в последнем ответе PoB. Для обновления дерева и вещей нажми Sync в PoB или дождись следующего автообновления.','warn')
        else message((mode==='last'?'Файл PoB проверен в ':'Проверено в ')+time()+'. Изменений нет.','ok')
        return true
      }
      if((mode==='account'||mode==='last')&&same&&index===null){
        const selected=old.groups?.find(g=>g.index===old.mainGroup)
        const options=selected?row.groups?.filter(g=>g.name===selected.name&&g.enabled!==false)||[]:[]
        const found=options.find(g=>g.index===selected.index)||(options.length===1?options[0]:null)
        if(selected&&!found){
          const warning='Прежнее умение недоступно. Проверь выбор основного умения в новом импорте.'
          row.warnings=[...(row.warnings||[]),warning]
          row.importWarnings=[...(row.importWarnings||[]),warning]
        }
        if(found&&found.index!==row.mainGroup){
          row=await changeGroup(row,found.index)
          if(!valid())return
        }
      }
      message('PoB проверяет дерево и экипировку…')
      const {build,...source}=row
      const auto=(same||index!==null)?state.auto:['last','local'].includes(mode)
      const commit=()=>{
        state.source={...source,mode,name,updated:time()}
        if(index===null)gearIssue()
        state.auto=auto
        redraw=true
      }
      const ok=await window.setPersonalBuild(build,{fromCharacter:true,shouldApply:valid,sameSource:same||index!==null,
        character:{...source,mode,name},commit})
      if(!active())return
      if(!ok){
        if(!valid())return
        throw new Error('Импорт не применён. Проверь экспорт и сообщения PoB.')
      }
      message('Билд пересчитан в '+state.source.updated+'.','ok')
      return true
    }catch(error){
      if(!active())return
      if(old&&index===null&&(same||poll||mode==='last'&&old.mode==='last'&&!name))gearIssue(error.message)
      if(poll&&mode==='account'){
        state.auto=false
        redraw=true
        window.savePersonalBuild()
      }
      message(error.message+(poll?(state.auto?' Оставили последний билд. Повторим проверку.':' Автообновление остановлено.'):''),
        poll?'warn':'error')
    }finally{
      if(token===state.generation){
        state.busy=false
        window.dispatchEvent(new Event('gearimportchange'))
        if(!active()||window.personalDirty())message('Импорт приостановлен. Предыдущий билд сохранён.','warn')
        if(state.auto)state.due=Date.now()+(state.source.mode==='account'?accountDelay:localDelay)
        if(redraw)update()
        else controls()
        notifyFileSync()
        next()
      }
    }
  }

  window.renderCharacterSync=()=>{
    const mount=root()
    if(!mount)return
    if(!el('charName')){
      mount.innerHTML=`<details id="charConnect" ${window.personalExport().build?'':'open'}>
      <summary>Обновить импорт или сменить персонажа</summary>
      <div class="charOptions">
        <div class="charImport">
          <h2>Из Path of Building 2</h2>
          <p class="sub" id="charLastHelp" hidden>Загрузи героя после импорта в PoB 2. Сохранять XML не нужно.</p>
          <div class="flex">
            <button type="button" class="btn main" id="charLast" aria-describedby="charLastHelp" hidden>Последний импорт PoB</button>
            <button type="button" class="btn" id="launchPob" hidden>Открыть PoB 2</button>
          </div>
        </div>
        <form id="charFindForm">
          <h2><label for="charName">Сохранение по нику</label></h2>
          <p class="sub" id="charHelp">Введи точное имя героя для поиска XML или сверки последнего импорта.${window.buildAtlasDesktop?' Папку для поиска можно выбрать в разделе «Файлы».':''}</p>
          <div class="flex"><input id="charName" type="text" spellcheck="false" required maxlength="64"
            placeholder="Ник персонажа" autocomplete="off" aria-describedby="charHelp">
            <button id="charFind" type="submit" class="btn">Найти в PoB</button>
          </div>
        </form>
      </div>
      <details id="charHelpPanel"><summary>Как перенести персонажа из игры</summary>
        <ol>
          <li>В установленном PoB 2 открой новую сборку и нажми Import/Export Build → Authorize with Path of Exile. Подтверди вход на сайте игры.</li>
          <li>Выбери PoE2, лигу и героя. Импортируй Passive Tree and Jewels и Items and Skills.</li>
          <li>Вернись сюда и нажми «Последний импорт PoB». Для работы с изменениями в редакторе сохрани сборку через Ctrl+S и выбери «Найти в PoB» по нику или «Связать XML PoB».</li>
        </ol>
        <p>При ручном обновлении снова нажми Items and Skills в PoB. Открытие списка героев может заменить последний ответ.</p>
        <a class="link" href="https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/3d6df1a6600976d50131baa5698e606f31e51db5/src/Classes/ImportTab.lua" target="_blank" rel="noopener noreferrer">Команды импорта PoB 2 ↗</a>
      </details>
      ${data.pobDesktop?`<details id="charRefreshHelp"><summary>Как обновлять героя через PoB каждые 3 минуты</summary>
        <ol>
          <li>Для PoB 2 v0.26.0 доступен дополнительный патч. Закрой PoB и запусти <code>pob-refresh.cmd</code> из папки с исходным кодом Build Atlas.</li>
          <li>Открой билд в PoB. В Import/Export Build → Character Import при необходимости войди в аккаунт. Нажми Start, выбери героя и включи <b>Auto-refresh (3 min)</b>.</li>
          <li>PoB сразу запросит данные. Дождись ответа и один раз нажми «Последний импорт PoB» в Build Atlas, если этот источник ещё не подключён.</li>
        </ol>
        <p>Чтобы обновлять и открытый билд PoB, выбери <b>Sync editor</b> и нажми Sync. Таймер включится сам. Сохраняй билд вручную через Ctrl+S.</p>
        <p>Пока билд открыт, PoB запрашивает данные каждые 3 минуты. При следующем открытии снова выбери режим. Чтобы остановить запросы, сними Auto-refresh.</p>
        <p>Build Atlas проверяет файл PoB каждые 10 секунд, пока окно видно. Повторять импорт не нужно.</p>
      </details>`:''}
      <div id="charAuth"></div>
      <details id="charMore"><summary id="charMoreLabel">Разовый импорт JSON персонажа</summary>
        <p id="charAccessHint" hidden>Прямой вход здесь не настроен. <a class="link" href="https://www.pathofexile.com/developer/docs" target="_blank" rel="noopener noreferrer">GGG приостановила приём новых приложений ↗</a>. Импортируй персонажа в PoB 2 и нажми «Последний импорт PoB» или выбери сохранённый XML.</p>
        <p>Выбери локальный JSON персонажа PoE 2 в формате API GGG, до 2 МиБ. Не загружай пароли, данные сессии и ключи доступа.</p>
        <label>Файл персонажа <input type="file" id="charJSON" accept=".json,application/json"></label>
      </details>
      </details>
      <div id="charSource"></div>
      <p id="charMessage" role="status"></p>`
      el('charName').value=state.nick
      el('charName').oninput=e=>{state.nick=e.target.value}
      el('charLast').onclick=()=>load('last',el('charName').value.trim())
      el('charFindForm').onsubmit=e=>{
        e.preventDefault()
        state.nick=el('charName').value
        load('local',state.nick.trim())
      }
      el('charJSON').onchange=e=>{
        const file=e.target.files[0]
        e.target.value=''
        if(file)load('json','',{file})
      }
    }
    accountView()
    update()
    if(!state.status&&!state.loading&&!state.accountError)account()
    next()
  }
  function resume(){
    if(state.source?.mode!=='account')state.due=0
    next()
  }
  document.addEventListener('visibilitychange',resume)
  window.addEventListener('pageshow',resume)
  window.addEventListener('focus',resume)
})()
