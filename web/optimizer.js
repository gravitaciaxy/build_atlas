'use strict';
(() => {
  const units={divine:'div',chaos:'chaos',exalted:'ex',vaal:'vaal'}
  const blank = (currency='exalted',slot='Weapon 1') => ({slot, cost:'', currency, item:''})
  const state = {build:'', budget:'1', budgetCurrency:'exalted', budgetEdited:false, rates:{}, demo:false, source:'', mode:'gear', codeOpen:false,
                 weapons:{dualMain:'',dualOff:'',twoHand:''}, weaponResult:null, examples:null, objective:'TotalDPS', enemy:'', strict:true, items:[blank()], tree:null,
                 limits:[], running:'', error:'', notice:'', result:null}
  const trade = {slot:'Weapon 1',league:null,need:'',result:null,error:'',pending:null,
                 live:false,automatic:false,connection:'',checkedBuild:'',lastRun:0,priceMode:'fixed',checkedAt:''}
  const priceModes={fixed:'Только валюта бюджета',any:'Авто · в бюджете',unlimited:'Авто · без лимита'}
  const priceHints={
    fixed:'Ищу лоты только в валюте бюджета.',
    any:'Ищу в разных валютах. Сверяю бюджет по курсам выбранной лиги из снимка рынка.',
    unlimited:'Ищу максимальный прирост во всех валютах. Бюджет применяется только к комплекту и ручной ссылке.'
  }
  const traderKey='atlas.pobTrader.v1'
  try{
    const saved=JSON.parse(localStorage.getItem(traderKey))
    if(Object.hasOwn(priceModes,saved?.priceMode))trade.priceMode=saved.priceMode
    if(saved?.automatic===true){
      trade.live=trade.automatic=true
      if(typeof saved.league==='string')trade.league=saved.league
      if(Number(saved.budget)>0&&/^[a-z0-9-]+$/.test(saved.currency)){
        state.budget=String(saved.budget)
        state.budgetCurrency=saved.currency
        state.budgetEdited=true
      }
    }
  }catch{}
  const goals = {
    TotalDPS:'DPS основного умения', AverageDamage:'Средний урон за действие',
    FullDPS:'Full DPS по группам PoB', TotalDot:'Урон со временем / с',
    Life:'Здоровье', EnergyShield:'Энергетический щит', TotalEHP:'Эффективное здоровье',
    PhysicalMaximumHitTaken:'Макс. физический удар', EffectiveMovementSpeedMod:'Скорость бега ×'
  }
  const tradeGoals={TotalEHP:'Выживаемость',TotalDPS:'Урон',Life:goals.Life,EnergyShield:goals.EnergyShield,
    EffectiveMovementSpeedMod:'Скорость бега',PhysicalMaximumHitTaken:goals.PhysicalMaximumHitTaken,
    TotalDot:'Урон со временем',AverageDamage:goals.AverageDamage,FullDPS:'Full DPS'}
  const limits = {...goals, FireResist:'Огонь %', ColdResist:'Холод %', LightningResist:'Молния %',
    ChaosResist:'Хаос %', Armour:'Броня', Evasion:'Уклонение', ManaUnreserved:'Свободная мана',
    SpiritUnreserved:'Свободный дух', LifeUnreserved:'Свободное здоровье', HitChance:'Шанс попадания %',
    BlockChance:'Блок %', FireMaximumHitTaken:'Макс. удар огнём', ColdMaximumHitTaken:'Макс. удар холодом',
    LightningMaximumHitTaken:'Макс. удар молнией', ChaosMaximumHitTaken:'Макс. удар хаосом'}
  const enemies = {'':'Только условия экспорта',None:'Экспорт и обычный враг', Boss:'Экспорт и босс',
                   Pinnacle:'Экспорт и Pinnacle', Uber:'Экспорт и Uber'}
  const selected=(entries, key)=>Object.entries(entries).map(([v,label])=>
    `<option value="${esc(v)}" ${v===key?'selected':''}>${esc(label)}</option>`).join('')
  const price = n=>n.toLocaleString('ru-RU',{maximumFractionDigits:10})
  let exchange, exchangeRequest
  const unitName=id=>units[id]??exchange?.names[id]??id
  const rate=id=>id==='divine'?1:Number(state.rates[id]||exchange?.rates[id])
  const rounded=value=>Number(value.toFixed(10))
  function currencyOptions(id){
    return selected(units,id)+(exchange?.extra?
      `<optgroup label="Другие валюты">${selected(exchange.extra,id)}</optgroup>`:'')+
      (!Object.hasOwn(units,id)&&!Object.hasOwn(exchange?.extra||{},id)?selected({[id]:id},id):'')
  }
  function loadExchange(){
    // Keep quotes and their exchange rate on the same local market snapshot.
    return exchangeRequest??=api('market',{rates:1}).then(({key,groups,league})=>{
      if(trade.league===null&&league){
        trade.league=league
        if($('#optTradeLeague'))$('#optTradeLeague').value=league
      }
      const {unit,rates,names={},rows=[],observed}=groups.Currency
      if(unit!=='divine')throw new Error('В снимке другая базовая валюта.')
      // Servers already running before the compact rates API return the full table.
      for(const row of rows){
        if(row.value>0)rates[row.id]??=1/row.value
        names[row.id]=row.name
      }
      const extra=Object.entries(names).filter(([id])=>!Object.hasOwn(units,id)&&
        /^[a-z0-9-]+$/.test(id)&&Number.isFinite(rates[id])&&rates[id]>0)
      extra.sort((a,b)=>a[1].localeCompare(b[1],'en'))
      exchange={key,rates,names,observed,extra:extra.length?Object.fromEntries(extra):null}
    }).catch(()=>{exchange={rates:{},names:{}}}).then(()=>{
      document.querySelectorAll('#optimizer .optPrice select').forEach(field=>{
        field.innerHTML=currencyOptions(field.value)
      })
      syncPrices()
    })
  }
  function syncPrices(redraw=true){
    const box=$('#optExchange')
    if(!box)return
    const s=state, needed=new Set()
    for(const row of s.items){
      if(row.currency!==s.budgetCurrency)needed.add(s.budgetCurrency).add(row.currency)
      if(row.quote)needed.add(row.currency)
    }
    needed.delete('divine')
    const currencies=[...needed]
    box.hidden=!currencies.length
    if(redraw)$('#optRates').innerHTML=currencies.map(id=>{
      const label=esc(unitName(id)), known=exchange?.rates[id]
      const hint=known?known.toLocaleString('ru-RU',{maximumSignificantDigits:7}):'Курс'
      return `<label>1 div = <input id="${id==='chaos'?'optRate':'optRate-'+id}" data-rate="${id}"
        type="number" step="any" min="0.0000000001" max="1000000000000" placeholder="${hint}"
        aria-label="Курс в ${label} за 1 div" value="${esc(s.rates[id])}"> ${label}</label>`
    }).join('')
    const info=$('#optRateInfo')
    const missing=currencies.filter(id=>!(rate(id)>0))
    if(!exchange)info.textContent='Загружаю курс…'
    else if(missing.length)info.textContent=`Укажи курс за 1 div для ${missing.map(unitName).join(', ')}.`
    else if(currencies.some(id=>s.rates[id]))info.textContent=exchange.observed?
      'Чтобы вернуть курс из снимка, очисти поле.':'Используется введённый курс.'
    else info.textContent=`Снимок poe.ninja · ${new Date(exchange.observed).toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'short'})}`
    s.items.forEach((row,i)=>{
      if(!row.quote)return
      const value=rounded(row.quote.value*rate(row.currency))
      row.cost=Number.isFinite(value)&&value>0?String(value):''
      $(`[data-index="${i}"] [data-cost]`).value=row.cost
    })
  }
  const fmt = n=>Number.isFinite(n)?num(n):'—'
  const ids = row=>{
    const parts=row.ids.map(i=>'№'+i)
    if(row.tree){
      const source=row.tree.refund?row.tree.refund.id+' → ':''
      parts.push('узел '+source+(row.tree.path||[row.tree.target]).map(n=>n.id).join(' → '))
    }
    return parts.join(' + ')||'Без замен'
  }
  const nodeLabel = n=>esc(`${n.name} · ${n.id} · ${(n.stats||[]).join(', ')}`)
  function resetTree(){
    state.tree=null
    if(!state.items.length)state.items.push(blank(state.budgetCurrency))
  }
  async function inspectTree(){
    if(!ensureBuild())return
    await run('PoB проверяет пути и зависимости узлов…',async()=>{
      const {tree}=await post('optimize',{build:state.build,tree:{mode:'inspect'}})
      if(!tree.targets.length)throw new Error('В текущем дереве нет доступных соседних узлов для такого поиска.')
      state.tree={...tree,mode:tree.refunds.length?'swap':'add',depth:1,limit:tree.spent,target:'',refund:String(tree.refunds[0]?.id||'')}
      if(state.items.length===1&&!state.items[0].item&&!state.items[0].cost)state.items=[]
      if(!state.budget)state.budget='0'
    })
  }
  function treeFields(t){
    if(!t)return `<div class="flex mtop"><h3>Дерево пассивок</h3>
      <button class="btn" type="button" id="optInspect">Найти соседние узлы</button></div>
      <p class="sub">Сравни одно новое очко или перенос одного очка. Можно оставить экипировку без изменений.</p>`
    const choices=(rows,id,label)=>`<option value="">${label} · ${rows.length}</option>`+
      rows.map(n=>`<option value="${n.id}" ${String(n.id)===id?'selected':''}>${nodeLabel(n)}</option>`).join('')
    return `<div class="optTree note mtop">
      <div class="flex"><h3>Дерево · потрачено ${t.spent} очк.</h3>
        <button id="optTreeOff" type="button" class="btn">Отключить подбор узлов</button></div>
      <div class="optGrid mtop">
        <label>Действие<select id="optMode">${selected(t.refunds.length?
          {swap:'Вернуть одно и взять соседнее',add:'Взять за свободное очко'}:{add:'Взять за свободное очко'},t.mode)}</select></label>
        <label>Всего доступно очков, включая потраченные
          <input required id="optPoints" type="number" step="1" min="${t.spent}" max="${t.maximum}" value="${esc(t.limit)}"></label>
        ${t.mode==='swap'?`<label>Снять без потери зависимых узлов<select id="optRefund">${choices(t.refunds,t.refund,'Любой')}</select></label>`:''}
        <label>Первый узел<select id="optTarget">${choices(t.targets,t.target,'Любой доступный')}</select></label>
        ${t.mode==='add'?`<label>Сколько очков перебрать<select id="optDepth">${[1,2,3,4,5,6].map(n=>`<option value="${n}" ${n===t.depth?'selected':''}>${n}</option>`).join('')}</select></label>`:''}
      </div>
      <p class="sub">Укажи реальный бюджет очков с учётом полученных наград. ${t.maximum} — верхняя граница со всеми наградами. В перебор входят общие узлы Normal и Notable без выбора эффекта. Стоимость возврата в золоте в бюджет вещей не входит.</p>
    </div>`
  }
  const showError = text=>{
    state.error=text
    const box=$('#optError')
    if(box){box.textContent=text;if(text)box.scrollIntoView({block:'nearest'})}
  }
  function invalidate(scope=state.mode){
    if(scope==='item')calcState.result=null
    if(scope==='gear'||scope==='fight')state.result=null
    if(scope==='weapons'||scope==='fight')state.weaponResult=null
    state.notice=''
    showError('')
    if(state.mode==='item'&&$('#out'))$('#out').innerHTML=''
    else $('#optReport').innerHTML=''
    $('#optInfo').textContent=''
  }
  function candidate(row,i){
    const source=row.quote||row.estimate
    return `<div class="optCandidate" data-index="${i}">
      <div class="flex">
        <b class="warm">№${i+1}</b>
        <select data-slot aria-label="Слот №${i+1}">${gearSlots.map(s=>`<option ${s===row.slot?'selected':''}>${s}</option>`).join('')}</select>
        <div class="optPrice">
          <label>Цена <input type="number" step="any" min="0" max="1000000000000" required data-cost
            aria-label="Цена №${i+1}" value="${esc(row.cost)}" placeholder="—"></label>
          <select id="optCurrency${i}" data-currency aria-label="Валюта цены №${i+1}">${currencyOptions(row.currency)}</select>
        </div>
        ${state.items.length>1||state.tree?`<button class="btn" type="button" data-remove="${i}" aria-label="Удалить №${i+1}">Убрать</button>`:''}
      </div>
      <textarea required data-item aria-label="Предмет №${i+1}" spellcheck="false"
        placeholder="Текст предмета на английском с Rarity">${esc(row.item)}</textarea>
      <p class="small" data-quote>${source?`poe.ninja · ${esc(source.league)} · ${esc(source.observed)} · предложений ${num(source.listings)}`:''}</p>
    </div>`
  }
  function threshold(row,i){
    return `<div class="flex optLimit" data-limit="${i}">
      <select aria-label="Порог ${i+1}">${selected(limits,row.key)}</select>
      <label>≥ <input type="number" required step="any" min="-1000000" max="1000000000000" value="${esc(row.value)}" aria-label="Минимум ${i+1}"></label>
      <button class="btn" type="button" aria-label="Убрать порог ${i+1}" data-drop="${i}">×</button></div>`
  }
  async function run(status,job,{tradeMode='',quiet=false}={}){
    if(state.running||window.plannerBusy?.())return
    state.running=status
    try{
      if(tradeMode)startTradeProgress(tradeMode)
      else invalidate()
      render()
      if(tradeMode&&!quiet)$('#optTradeResult')?.scrollIntoView({block:'nearest'})
      await job()
    }catch(err){
      if(tradeMode)trade.error=err.message
      else state.error=err.message
    }
    finally{
      state.running=''
      if(trade.pending)clearInterval(trade.pending.timer)
      trade.pending=null
      if(pendingPersonal){pendingPersonal=false;syncPersonal()}
      render()
      if(tradeMode&&!quiet)$('#optTradeResult')?.scrollIntoView({block:trade.result?.slots?'start':'nearest'})
      else if(state.error)$('#optError')?.scrollIntoView({block:'nearest'})
    }
  }
  async function sample(){
    if((state.build||state.items.some(i=>i.item)||calcState.item||Object.values(state.weapons).some(Boolean))&&!window.confirm('Заменить билд, настройки и предметы во всех трёх режимах учебным примером?'))return
    await run('Загружаю пример…',async()=>{
      const {build,sets}=await api('example')
      clearTrade()
      trade.need=''
      Object.assign(calcState,{item:sampleItem,slot:'Weapon 1',result:null})
      Object.assign(state,{build,demo:true,source:'Пример',codeOpen:false,weapons:{...sets},examples:sets,weaponResult:null,result:null, budget:'0.3', objective:'TotalDPS', enemy:'Boss', strict:true,tree:null,
        budgetCurrency:'divine',budgetEdited:false,rates:{},limits:[{key:'Life',value:'360',example:true}],
        items:[
          {slot:'Ring 2',cost:'0.1',item:'Rarity: Magic\nIron Ring\nItem Level: 7\nImplicits: 1\nAdds 1 to 4 Physical Damage to Attacks\n+20 to maximum Life'},
          {slot:'Body Armour',cost:'0.2',item:'Rarity: Magic\nRusted Cuirass\nItem Level: 12\nImplicits: 0\n+35 to maximum Life\n+12% to Fire Resistance'},
          {slot:'Ring 2',cost:'0.2',item:'Rarity: Magic\nIron Ring\nItem Level: 7\nImplicits: 1\nAdds 1 to 4 Physical Damage to Attacks\nAdds 2 to 4 Physical Damage to Attacks'}
        ].map(row=>({...row,currency:'divine',example:true})),notice:'В полях учебные предметы и условные цены.'})
    })
  }
  async function quote(){
    const matches=[]
    for(const row of state.items){
      const lines=row.item.trim().split(/\r?\n/).map(s=>s.trim())
      const n=lines.findIndex(s=>/^Rarity: Unique$/i.test(s))
      if(row.cost===''&&n>=0&&lines[n+1]&&lines[n+2])
        matches.push({row, fields:{name:lines[n+1],base:lines[n+2],corrupted:lines.includes('Corrupted')}})
    }
    if(!matches.length)return showError('Нужны уникальные предметы с пустым полем цены, английским именем и базой.')
    await run('Проверяю локальный снимок…',async()=>{
      await loadExchange()
      const {quotes}=await post('quotes',{key:exchange.key,items:matches.map(m=>m.fields)})
      quotes.forEach((q,i)=>{
        if(q)matches[i].row.quote=q
      })
      state.notice=`Цены найдены для ${quotes.filter(Boolean).length} из ${matches.length}. Проверь лигу и свойства вручную. Для остальных укажи цену сам.`
    })
  }
  let search=null, cancelling=false
  window.addEventListener('pagehide',()=>{
    if(search)fetch('/api/gear-search',{method:'POST',keepalive:true,
      headers:{'Content-Type':'application/json','X-Atlas':'1'},
      body:JSON.stringify({action:'cancel',id:search.id})}).catch(()=>{})
  })
  function showSearch(){
    const box=$('#optProgress')
    if(!box||!search)return
    const s=search
    const status=s.state==='verifying'?'Проверяю лучший комплект повторным импортом…':
      cancelling||s.state==='stopping'?'Останавливаю подбор…':
      s.trees===0?'Проверяю доступные узлы в PoB…':
      `Проверено ${num(s.evaluated)} из ${num(s.planned)} · подходит ${num(s.accepted)} · сверх бюджета ${num(s.overBudget)}`
    box.hidden=false
    box.querySelector('progress').max=Math.max(1,s.planned)
    box.querySelector('progress').value=s.evaluated
    box.querySelector('[role=status]').textContent=status
    const btn=box.querySelector('button')
    btn.disabled=cancelling||s.state==='stopping'
    btn.onclick=async()=>{
      const id=s.id
      cancelling=true
      showSearch()
      try{await post('gear-search',{action:'cancel',id})}
      catch(err){
        if(search?.id===id){cancelling=false;showSearch();toast(err.message)}
      }
    }
  }
  async function exhaustive(request){
    search=await post('gear-search',{action:'start',request})
    try{
      let retries=0
      for(;;){
        if(search.state==='done')return search.result
        if(search.state==='failed')throw new Error(search.error)
        if(search.state==='cancelled'){
          state.notice='Подбор остановлен. Условия и предметы сохранены в форме.'
          return null
        }
        showSearch()
        await new Promise(resolve=>setTimeout(resolve,750))
        try{
          search=await post('gear-search',{action:'status',id:search.id})
          retries=0
        }catch(err){
          if(++retries>=4){
            await post('gear-search',{action:'cancel',id:search.id}).catch(()=>{})
            throw err
          }
        }
      }
    }finally{search=null;cancelling=false}
  }
  async function submit(full=false){
    const t=state.tree
    const tree=t?{mode:t.mode,limit:Number(t.limit)}:undefined
    if(t?.mode==='swap'&&t.refund)tree.refund=Number(t.refund)
    if(t?.target)tree.target=Number(t.target)
    if(t?.mode==='add'&&t.depth>1){
      full=true
      tree.depth=t.depth
    }
    const minima = Object.fromEntries(state.limits.map(l=>[l.key,Number(l.value)]))
    if(Object.keys(minima).length!==state.limits.length)return showError('Выбери разные показатели для всех порогов.')
    await run(full?'Полный перебор идёт локально. Оставь приложение открытым.':'PoB проверяет сочетания и повторно загружает лучший комплект. Это может занять минуту…',async()=>{
      // Use the smallest traded unit to retain precision in the optimizer's
      // decimal sums. A single-currency search does not need an exchange rate.
      const used=new Set([state.budgetCurrency])
      for(const row of state.items)if(Number(row.cost)>0)used.add(row.currency)
      let scale=1, budgetFactor=1
      if(used.size>1){
        await loadExchange()
        for(const id of used){
          if(!Number.isFinite(rate(id))||rate(id)<=0)throw new Error(`Укажи курс ${unitName(id)} за 1 div.`)
        }
        scale=Math.max(...[...used].map(rate))
        budgetFactor=scale/rate(state.budgetCurrency)
      }
      const amount=(value,unit)=>{
        if(used.size===1||!Number(value)||rate(unit)===scale)return Number(value)
        const cost=rounded(value*(scale/rate(unit)))
        if(!Number.isFinite(cost)||cost>1e12)throw new Error('Слишком большая сумма после пересчёта. Проверь цену и курс.')
        return cost
      }
      const request={
        build:state.build, objective:state.objective, enemy:state.enemy, strict:state.strict,
        budget:amount(state.budget,state.budgetCurrency), minima, tree,
        items:state.items.map(({slot,item,cost,currency})=>({slot,item,cost:amount(cost,currency)}))
      }
      const result=full?await exhaustive(request):await post('optimize',request)
      if(result)state.result={...result,budgetFactor}
    })
  }
  function checkTable(snapshot,stage=''){
    const c=snapshot.crosscheck
    if(!c)return ''
    return `<details class="mtop"><summary>Сверка формул${stage} · проверено ${c.checks.length} · пропущено ${c.skipped.length}</summary>
      <p>Python сверяет ресурсы, защиту и урон по исходным значениям PoB. Для поддерживаемых связок проверяются конвертация, постепенный урон, Full DPS и расход ресурсов для EHP. Ниже видно, какие расчёты удалось повторить для этого билда.</p>
      ${c.failed?.length?`<p class="remove">Расхождения · ${esc(c.failed.join(', '))}</p>`:''}
      ${c.unverified?.length?`<p>Только PoB · ${esc(c.unverified.join(', '))}</p>`:''}
      ${c.skipped.length?`<p>Пропущено — ${esc(c.skipped.join(', '))}</p>`:''}
      <div class="tablewrap"><table><thead><tr><th>Стат</th><th>Python</th><th>PoB</th></tr></thead><tbody>
      ${c.checks.map(line=>`<tr><td>${esc(line.stat)}</td><td>${fmt(line.python)}</td><td class="${line.ok?'add':'remove'}">${fmt(line.pob)}</td></tr>`).join('')}
      </tbody></table></div></details>`
  }
  function comparison(row,report){
    const stats=Array.from(new Set([report.objective,...state.limits.map(l=>l.key),'Life','TotalEHP','EnergyShield',
        'FireResist','ColdResist','LightningResist','ChaosResist','TotalDPS','AverageDamage','PhysicalMaximumHitTaken']))
    return `<div class="optCompare">
      ${row.scenarios.map((after,i)=>{
        const before=report.original[i]
        const enemy=after.enemy==='None'?'Обычный противник':after.enemy==='Boss'?'Босс':after.enemy
        return `<div><h3>${i?'Второй бой':'Экспорт'} · ${esc(enemy||'по умолчанию')} · ур. ${esc(after.enemyLevel)}</h3>
        <div class="tablewrap"><table><thead><tr><th>Показатель</th><th>Было</th><th>Стало</th><th>Δ</th></tr></thead><tbody>
        ${stats.map(key=>{
          const a=before.stats[key],b=after.stats[key],diff=b-a
          return `<tr><td>${limits[key]}</td><td>${fmt(a)}</td><td>${fmt(b)}</td>
            <td class="${diff>0?'add':diff<0?'remove':''}">${diff>0?'+':''}${fmt(diff)}</td></tr>`
        }).join('')}</tbody></table></div>${checkTable(after)}</div>`
      }).join('')}</div>`
  }
  function reportHTML(r){
    const best=r.ranked[0], base=r.original[0]
    const unit=esc(unitName(state.budgetCurrency)), total=cost=>price(cost/r.budgetFactor)
    return `<div class="optResults">
      <div class="eyebrow">${esc(base.className)} · ${levelText(esc(base.level))} · ${esc(base.skill)} · ${goals[r.objective]}</div>
      <h2>${!best?(r.unresolved?'Нет подтверждённых комплектов':'Подходящих комплектов нет'):r.optimal===false?'Предварительный результат · '+ids(best):best.ids.length||best.tree?'Лучший комплект · '+ids(best):'Лучше оставить текущий билд'}</h2>
      <p class="sub">Сочетаний ${num(r.total)} · сверх бюджета ${num(r.overBudget)} · проверено ${num(r.evaluated)} · подходит ${num(r.accepted??r.ranked.length)}</p>
      ${r.trees?`<p>Вариантов дерева с исходным · ${num(r.trees)}</p>`:''}
      ${r.complete?`<p class="${r.optimal?'add':'sub'}">${r.optimal?r.trees?'Проверены все сочетания введённых вещей и выбранных вариантов дерева в бюджете.':'Проверены все сочетания введённых вещей в бюджете. Дерево без изменений.':best||r.unresolved?'Оптимум не подтверждён.':'Все сочетания исключены по условиям.'}
        · Без оценки ${num(r.unresolved)} · с предупреждениями ${num(r.warningCount)} · повторов ${num(r.cacheHits)}</p>`:''}
      ${!state.strict?'<p class="remove">Разрешены комплекты с предупреждениями PoB. Результаты предварительные.</p>':''}
      ${base.showAverage?'<p class="sub">В PoB для этого умения показан средний урон за действие. TotalDPS рассчитан отдельно.</p>':''}
      ${best?`<div class="optBest">
        <div class="flex"><strong>${fmt(best.score)}</strong> ${esc(goals[r.objective])} · ${total(best.cost)} ${unit} · повторный расчёт и импорт совпали</div>
        ${best.tree?`<p>Потрачено очков · ${base.passives.spent} → ${best.scenarios[0].passives.spent} · возвратов ${best.tree.refund?1:0}</p>
        ${best.tree.refund?`<p>Снять · ${nodeLabel(best.tree.refund)}</p>`:''}
        ${(best.tree.path||[best.tree.target]).map((n,i)=>`<p>Взять · ${i+1}. ${nodeLabel(n)}</p>`).join('')}`:''}
        ${best.ids.map(id=>{
          const c=state.items[id-1]
          return `<p>№${id} · ${c.slot} · ${esc(base.items[c.slot]||'пусто')} → <b>${esc(best.scenarios[0].items[c.slot])}</b> · ${price(Number(c.cost))} ${esc(unitName(c.currency))}</p>`
        }).join('')}
        ${best.warnings.map(w=>`<p class="remove">${esc(w)}</p>`).join('')}
        ${r.code?`<details><summary>Код проверенного билда для PoB 2</summary>
          <p>Активное дерево и исходный бой. Скопируй код в Import/Export Build.</p>
          <textarea aria-label="Код PoB 2" readonly id="optCode">${esc(r.code)}</textarea>
          <button type="button" class="btn" id="optCopy">Скопировать код</button></details>`:'<p>Код превышает лимит 512 КиБ.</p>'}
      </div>
      ${comparison(best,r)}
      <details class="mtop"><summary>${r.accepted>r.ranked.length?'Лучшие комплекты':'Все подходящие комплекты'} · ${r.ranked.length}</summary>
      <p>Звёздочкой отмечены варианты, где рост цены даёт новый максимум. В двух боях сравнивается худший результат. При равенстве предпочтительны меньшая цена, сохранение дерева и меньше замен.</p>
      <div class="tablewrap"><table><thead><tr><th>Комплект</th><th>${unit}</th><th>Экспорт</th>
      ${r.original.length===2?'<th>Второй бой</th>':''}<th>Итог</th></tr></thead><tbody>
      ${r.ranked.map(row=>`<tr><td>${row.frontier?'★ ':''}${ids(row)}${row.warnings.length?' ⚠':''}</td><td>${total(row.cost)}</td>
      ${row.values.map(n=>`<td>${fmt(n)}</td>`).join('')}<td class="warm">${fmt(row.score)}</td></tr>`).join('')}
      </tbody></table></div>
      ${r.ranked.slice(1).map(row=>`<details><summary>Разобрать · ${ids(row)}</summary>${row.warnings.map(w=>`<p>${esc(w)}</p>`).join('')}${comparison(row,r)}</details>`).join('')}</details>`:''}
      ${r.rejected.length?`<details class="mtop" ${best?'':'open'}><summary>Причины исключения · ${r.rejected.length}${r.rejectedCount>r.rejected.length?' из '+num(r.rejectedCount):''}</summary>
        ${r.rejected.map(row=>`<p><b>${ids(row)}</b> · ${[...row.reasons,...row.warnings].map(esc).join(' ')}</p>`).join('')}</details>`:''}
    </div>`
  }
  const modes={
    gear:['Предметы и пассивки','Подобрать комплект'],
    weapons:['Комплекты оружия','Сравнить комплекты'],
    item:['Один предмет','Рассчитать в PoB']
  }
  function changeBuild(build,source,demo=false){
    const s=state
    if(s.build!==build||s.demo!==demo){
      clearTrade()
      resetTree()
      s.result=null
      s.weaponResult=null
      calcState.result=null
    }
    if(s.demo!==demo&&!s.budgetEdited){
      s.budget=demo?'0':'1'
      s.budgetCurrency=demo?'divine':'exalted'
      for(const row of s.items)if(!row.item&&!row.cost&&!row.edited)row.currency=s.budgetCurrency
    }
    if(s.demo&&!demo){
      s.items=s.items.filter(row=>!row.example)
      if(!s.items.length)s.items=[blank(s.budgetCurrency)]
      if(calcState.item===sampleItem)calcState.item=''
      for(const field of Object.keys(s.weapons)){
        if(s.weapons[field]===s.examples?.[field])s.weapons[field]=''
      }
      s.limits=s.limits.filter(row=>!row.example)
      s.examples=null
    }
    Object.assign(s,{build,source,demo,notice:'',error:'',codeOpen:!build})
  }
  function buildPanel(s){
    const active=window.personalExport?.()
    const personal=active?.build&&s.build===active.build
    const name=personal?active.label:s.demo?'Duelist · 17 ур. · Charged Slash':s.source
    return `<section class="optSource">
      <div class="bet"><div class="optOrigin">
        <div class="eyebrow">${s.demo?'Учебный пример':personal?'Мой билд':'Исходный билд'}</div>
        <h2 id="optName">${s.build?esc(name||'Код PoB 2'):'Выбери персонажа или код PoB'}</h2>
        ${personal&&active.combatLabel?`<div class="small">${esc(active.combatLabel)}</div>`:''}
      </div>
      <div class="flex">
        ${active?.build&&!personal?'<button type="button" class="btn" id="optPersonal">Взять мой билд</button>':
          `<a class="btn" href="#character">${personal?'К персонажу':'Мой билд'} →</a>`}
        <label class="filelink btn">Открыть XML<input id="optFile" type="file" accept=".xml,.txt"></label>
        <button type="button" class="btn" id="optEdit" aria-controls="optCodeField" aria-expanded="${s.codeOpen}">${s.codeOpen?'Свернуть код':s.build?'Изменить код':'Вставить код'}</button>
      </div></div>
      <div id="optCodeField" ${s.codeOpen?'':'hidden'}>
        <textarea id="optBuild" aria-label="Экспорт PoB 2" spellcheck="false" placeholder="Код из Build Sharing или XML с деревом 1.0"></textarea>
        <div class="small">Один билд для всех режимов. Для автосохранения подключи персонажа через «Мой билд». Черновики расчёта остаются до перезагрузки.</div>
      </div>
    </section>`
  }
  const tradeStages={
    waiting:'PoB занят другим расчётом. Повторю поиск автоматически',
    scan:'Оцениваю экипировку и выбираю слоты',
    listings:'Ищу редкие вещи на трейде',
    snapshot:'Подбираю вещи из снимка рынка',
    preview:'Оцениваю подходящие замены',
    simulate:'Примеряю вещи в PoB',
    verify:'Сверяю цены и наличие лучших лотов',
    link:'Рассчитываю веса свойств в PoB'
  }
  function tradeTime(run){
    const seconds=Math.floor((performance.now()-run.start)/1000)
    return Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0')
  }
  function startTradeProgress(mode){
    const run=trade.pending={mode,start:performance.now(),stage:mode==='link'?'link':'scan',count:null,
      runId:crypto.randomUUID().replaceAll('-','')}
    run.timer=setInterval(async()=>{
      const clock=$('[data-trade-time]')
      if(clock)clock.textContent=tradeTime(run)
      if(mode==='link'||run.polling||document.hidden)return
      run.polling=true
      try{
        const {stage,count}=await api('trade-progress',{runId:run.runId})
        if(trade.pending!==run||!Object.hasOwn(tradeStages,stage)||stage===run.stage)return
        run.stage=stage
        run.count=count
        const label=$('[data-trade-stage]')
        if(label)label.textContent=stageLabel(run)
      }catch{
        // A missed progress update must not interrupt the actual search.
      }finally{run.polling=false}
    },1000)
  }
  function stageLabel({stage,count}){
    return tradeStages[stage]+(count?` · ${count}`:'')+'…'
  }
  async function requestAdvice(payload){
    const run=trade.pending
    for(;;){
      try{return await post('trade-advice',payload)}
      catch(err){
        // Only retry a request explicitly rejected by the local engine gate.
        if(err.status!==429||performance.now()-run.start>45000)throw err
        run.stage='waiting'
        const label=$('[data-trade-stage]')
        if(label)label.textContent=stageLabel(run)
        await new Promise(resolve=>setTimeout(resolve,3000))
      }
    }
  }
  function tradeLoader(){
    const run=trade.pending
    return `<div class="tradeLoader">
      <strong data-trade-stage>${esc(stageLabel(run))}</strong>
      <span data-trade-time aria-hidden="true">${tradeTime(run)}</span>
      <div class="tradeTrack" aria-hidden="true"></div>
    </div>`
  }
  function clearTrade(){
    trade.result=null
    trade.error=''
    const box=$('#optTradeResult')
    if(box)box.replaceChildren()
  }
  function checkTradeURL(href){
    const url=new URL(href)
    if(url.origin!=='https://www.pathofexile.com'||url.username||url.password||!url.pathname.startsWith('/trade2/search/poe2/'))
      throw new Error('Не удалось проверить ссылку на трейд.')
  }
  const traderStates={
    missing:'Нужен установленный Path of Building Community для PoE 2.',
    unsupported:'Эта версия Trader не поддерживается. Подключение доступно для оригинального PoB 2 v0.26.0.',
    off:'Для поиска объявлений подключи дополнение к Trader в настольном PoB 2.',
    restart:'Перезапусти PoB 2 и открой в нём билд. Оставь PoB открытым.',
    paused:'Trader не отвечает. Разверни окно PoB 2 с открытым билдом и оставь его на заднем плане. Если PoB закрыт, запусти его.',
    login:'Войди через Trader в PoB 2 и оставь билд открытым.',
    ready:'Trader подключён',
    failed:'Trader не вернул данные. Проверь лигу и вход в PoB 2.',
    timeout:'Trader не успел ответить. Оставь PoB открытым и повтори позже.',
    noSlots:'Нет подходящих слотов для безопасной замены редкой вещью.'
  }
  function traderPanel(){
    const connection=trade.connection, ready=connection==='ready'
    return `<div class="flex">
      <span class="${ready?'add':'sub'}">${traderStates[connection]||'Проверяю подключение к PoB 2…'}</span>
      ${connection==='off'?'<button type="button" class="btn" data-trader="install">Подключить Trader</button>':''}
      ${connection==='restart'?'<button type="button" class="btn" data-trader="open">Открыть PoB 2</button>':''}
      ${connection?'<button type="button" class="btn" data-trader="status">Проверить</button>':''}
      ${['ready','restart','login','paused'].includes(connection)?'<button type="button" class="btn" data-trader="remove">Отключить</button>':''}
      ${trade.checkedAt?`<span class="small">Проверено · ${esc(trade.checkedAt)}</span>`:''}
    </div>
    <label class="flex"><input type="checkbox" id="optTradeAuto" ${trade.automatic?'checked':''}>
      Искать замены при открытии Минмакса и обновлении «Моего билда»</label>`
  }
  function saveTrader(){
    try{
      const prefs={priceMode:trade.priceMode,automatic:trade.automatic}
      if(trade.automatic)Object.assign(prefs,{league:trade.league,budget:state.budget,currency:state.budgetCurrency})
      localStorage.setItem(traderKey,JSON.stringify(prefs))
    }catch{}
  }
  let connectionTimer,autoTimer
  function realCharacter(){
    return trade.live&&trade.automatic&&state.source==='Мой билд'&&!state.demo&&state.build
      &&state.build===window.personalExport?.().build
  }
  function showTradeTip(){
    const box=$('#mbTrade')
    if(!box)return
    box.hidden=!realCharacter()||!!document.querySelector('#gpMount[data-waiting],#gpMount[aria-busy=true],#gpResult:not([hidden])')
    if(box.hidden){box.replaceChildren();return}
    if(trade.pending){
      box.innerHTML=tradeLoader()
      return
    }
    const result=trade.result, best=result?.live&&result.upgrades?.[0]
    let message=trade.error||result?.error||traderStates[result?.traderState]
    if(!message&&best){
      const gain=best.score-result.baseline
      const change=result.baseline>0?fmt(100*gain/result.baseline)+'%':fmt(gain)
      message=`${best.slot} → ${best.name} · ${goals[result.objective]} +${change} · ${price(best.cost)} ${unitName(best.currency)}`
    }
    if(!message&&result?.live)message='Среди проверенных лотов нет доступных улучшений.'
    if(!message&&trade.connection!=='ready')message=traderStates[trade.connection]
    box.innerHTML=`<div class="panel bet"><div><b>Редкие · объявления</b>
      <p class="sub">${esc(message||'Проверяю подключение к PoB 2…')}</p>
      ${best?.url?textLink(best.url,best.verified?'Открыть объявление':'Поиск у продавца'):''}</div>
      <a class="link" href="#optimizer/trade">Минмакс →</a></div>`
  }
  window.renderTradeTip=()=>{
    showTradeTip()
    if(realCharacter()&&!state.running&&state.build!==trade.checkedBuild)connectTrader()
  }
  window.refreshSingleTradeTip=showTradeTip
  const tradingView=()=>$('#optTradeNeed')||($('#mbTrade:not([hidden])')&&realCharacter())
  function scheduleTrades(){
    clearTimeout(autoTimer)
    if(!realCharacter()||trade.connection!=='ready'||!tradingView()||state.build===trade.checkedBuild)return
    autoTimer=setTimeout(async()=>{
      if(!realCharacter()||!tradingView()||state.build===trade.checkedBuild)return
      if(state.running||window.plannerBusy?.()||window.gearPlanBusy?.()||window.personalDirty?.()||document.hidden)return scheduleTrades()
      if(trade.league?.trim()&&(trade.priceMode==='unlimited'||Number(state.budget)>0))await findTrades(true,true)
    },Math.max(1200,trade.lastRun+60000-Date.now()))
  }
  async function connectTrader(action='status',manual=false){
    clearTimeout(connectionTimer)
    if(action==='install'&&!confirm('Дополнение изменит Classes/TradeQuery.lua в установленном PoB 2 и сохранит исходник в BuildAtlasTrader. Поиск передаёт в Trader только фильтры. После подключения перезапусти PoB. Установить дополнение?'))return
    if(action==='remove'&&!confirm('Убрать дополнение из PoB 2 и выключить автоподбор? После этого перезапусти PoB.'))return
    const check=manual&&action==='status'&&$('#optTrader [data-trader="status"]')
    if(check){check.disabled=true;check.textContent='Проверяю…'}
    try{
      if(action==='open'){await post('open-pob',{});action='status'}
      const {state:connection}=await post('pob-trader',{action})
      trade.connection=connection
      if(check){
        trade.checkedAt=new Date().toLocaleTimeString('ru-RU')
        toast(traderStates[connection]||traderStates.failed)
      }
      if(action==='remove'){
        trade.automatic=false
        saveTrader()
        clearTrade()
      }
    }catch(err){
      trade.connection='failed'
      toast(err.message)
    }
    const panel=$('#optTrader')
    if(!trade.live||!tradingView())return
    if(panel){
      panel.innerHTML=traderPanel()
      $('#optTradeAdvise').disabled=trade.connection!=='ready'
    }
    showTradeTip()
    if(['restart','login','paused'].includes(trade.connection))connectionTimer=setTimeout(()=>{
      if(trade.live&&tradingView()&&!state.running)connectTrader()
    },6000)
    await loadExchange()
    scheduleTrades()
  }
  async function findTrades(auto=false,quiet=false){
    const s=state
    if(s.running||window.plannerBusy?.())return
    clearTrade()
    if(!ensureBuild(message=>{
      trade.error=message
      $('#optTradeResult').innerHTML=tradeResult()
    }))return
    if(auto&&trade.live){
      trade.checkedBuild=s.build
      trade.lastRun=Date.now()
      saveTrader()
    }
    const status=auto&&trade.live?'PoB проверяет экипировку, ищет редкие вещи и сверяет лучшие лоты. Это может занять несколько минут…':
      auto?'PoB проверяет слоты и примеряет вещи из снимка рынка. Это может занять минуту…':'PoB рассчитывает веса свойств…'
    await run(status,async()=>{
      if(trade.league===null)await loadExchange()
      const unlimited=auto&&trade.live&&trade.priceMode==='unlimited'
      const league=trade.league?.trim(), budget=unlimited?null:Number(s.budget)
      if(!league)throw new Error('Введи название лиги для поиска на трейде.')
      if(!unlimited&&!(budget>0))throw new Error('Для поиска на трейде укажи бюджет больше нуля, например 1 ex.')
      const request={build:s.build,objective:s.objective,league,budget,currency:s.budgetCurrency}
      if(auto){
        const minima=Object.fromEntries(s.limits.map(l=>[l.key,Number(l.value)]))
        if(s.limits.some(l=>l.value===''))throw new Error('Заполни или убери пустой порог в подборе комплекта.')
        if(Object.keys(minima).length!==s.limits.length)throw new Error('Выбери разные показатели для всех порогов.')
        const result=await requestAdvice({...request,runId:trade.pending.runId,need:trade.need,enemy:s.enemy,strict:s.strict,minima,
          ...(trade.live?{live:true,priceMode:trade.priceMode}:{})})
        for(const row of [...result.slots,...result.upgrades])if(row.url)checkTradeURL(row.url)
        if(s.objective!==result.objective){
          s.objective=result.objective
          s.result=null
          s.notice=s.error=''
        }
        trade.result=result
        if(result.traderState&&result.traderState!=='noSlots')trade.connection=result.traderState
        return
      }
      const result=await post('trade-search',{...request,slot:trade.slot})
      checkTradeURL(result.url)
      trade.result=result
      const empty=s.items.find(row=>!row.edited&&!row.item&&!row.cost)
      if(empty)Object.assign(empty,{slot:trade.slot,currency:s.budgetCurrency})
    },{tradeMode:auto?'advice':'link',quiet})
  }
  function addTradeItem(index){
    const row=trade.result.upgrades[index], items=state.items
    const currency=row.currency||state.budgetCurrency
    let target=items.find(c=>c.slot===row.slot&&c.item===row.item&&
      (!trade.result.live||c.currency===currency&&Number(c.cost)===row.cost))
    if(!target){
      target=items.find(c=>!c.edited&&!c.item&&!c.cost)
      if(!target){
        if(items.length>=20)return toast('В подборе уже 20 предметов. Убери один и повтори.')
        target=blank(state.budgetCurrency)
        items.push(target)
      }
      // Keep the price shown in the recommendation even with custom exchange rates.
      Object.assign(target,{slot:row.slot,item:row.item,cost:String(row.cost),currency,estimate:row.quote})
      invalidate()
      render()
    }
    $(`[data-index="${items.indexOf(target)}"] [data-item]`)?.focus()
  }
  function upgradeCard(r,row,index){
    const delta=row.score-r.baseline
    const gain=r.baseline>0?`+${fmt(Number((delta/r.baseline*100).toPrecision(3)))}%`:`+${fmt(delta)}`
    const benefits=[],costs=[]
    for(const key of ['Life','EnergyShield','FireResist','ColdResist','LightningResist','ChaosResist',
        'Armour','Evasion','BlockChance','SpiritUnreserved','TotalDPS','TotalEHP','PhysicalMaximumHitTaken',
        'EffectiveMovementSpeedMod']){
      if(key===r.objective)continue
      const diff=Math.min(...row.scenarios.map((a,i)=>a.stats[key]-r.original[i].stats[key]||0))
      if(diff<-.0005)costs.push(`${limits[key]} ${fmt(diff)}`)
      if(diff>.0005)benefits.push(`${limits[key]} +${fmt(diff)}`)
    }
    return `<article class="optUpgrade">
      <div class="bet"><div>
        <div class="small">${!index?'Лучший вариант · ':''}${esc(row.slot)} · ${esc(r.before.items[row.slot]||'пусто')} →</div>
        <h3>${esc(row.name)} <span class="small">${esc(row.base)}</span></h3>
      </div><div class="optGain"><b class="add">${gain}</b> ${fmt(r.baseline)} → ${fmt(row.score)}</div></div>
      ${benefits.length?`<p class="small">${benefits.slice(0,4).join(' · ')}</p>`:''}
      ${costs.length?`<p class="small warm">Снизится · ${costs.join(' · ')}</p>`:''}
      ${row.warnings.map(w=>`<p class="remove">${esc(w)}</p>`).join('')}
      <div class="bet"><div class="flex">
        <b>${r.live?'':'≈ '}${price(row.cost)} ${esc(unitName(row.currency||state.budgetCurrency))}</b>
        ${r.priceMode==='any'&&row.currency!==r.budgetCurrency&&Number.isFinite(row.equivalent)?
          `<span class="small">≈ ${price(rounded(row.equivalent))} ${esc(unitName(r.budgetCurrency))}</span>`:''}
        ${r.live?`${textLink(row.url,row.verified?'Открыть объявление':'Поиск у продавца')}
          <span class="small">${esc(row.seller)} · ${new Date((row.verified||row.fetched)*1000).toLocaleTimeString('ru-RU')}</span>
          <span class="${row.verified?'add':'warm'}">${row.verified?'ID лота подтверждён':'Точное совпадение не подтверждено'}</span>`:textLink(row.url,'На трейде')}
      </div><button type="button" class="btn" data-trade-add="${index}">В подбор комплекта</button></div>
      <details><summary>Свойства и сравнение в PoB</summary>
        ${r.live?`<p class="small optListing">ID · ${esc(row.listing)}</p>`:''}
        <pre>${row.mods.map(esc).join('\n')}</pre>${comparison(row,r)}
      </details>
    </article>`
  }
  function tradeSlot(s){
    const needs=Object.entries(s.needs).map(([k,v])=>`${limits[k]||k} +${fmt(v)}`)
    const reasons={empty:'Нет предмета для определения типа',unsupported:'Тип не поддерживается',
      failed:'Не удалось рассчитать веса',timeout:'PoB не успел рассчитать веса',weights:'Нет полезных свойств для цели'}
    return `<div class="optSlot" data-trade-slot="${esc(s.slot)}">
      <div><b>${esc(s.slot)}</b> · ${esc(s.current||'пусто')}
        ${s.rarity==='UNIQUE'?'<span class="warm"> · Уникальный предмет</span>':''}
        ${s.current?`<p class="small">Вклад в цель · ${s.contribution>0?'+':''}${fmt(s.contribution)}</p>`:''}
      </div><div>
        ${s.skillRisk?'<p class="warm">Без вещи пропадает DPS умения.</p>':''}
        ${needs.length?`<p class="warm">Восполнить · ${needs.join(' · ')}</p>`:''}
        ${s.mods.length?`<p class="small">${s.mods.map(esc).join(' · ')}</p>`:''}
      </div>${s.url?textLink(s.url,'Искать на трейде'):`<span class="small">${reasons[s.unavailable]}</span>`}
    </div>`
  }
  function autoReason(r){
    if(!r.automatic)return ''
    const gaps=Object.entries(r.gaps).map(([k,v])=>`${limits[k]} · ${fmt(v)}`)
    return `<p class="sub">${gaps.length&&r.objective==='TotalEHP'?
      `Авто · до максимума сопротивлений не хватает · ${gaps.join(' · ')}. Приоритет у выживаемости.`:
      r.objective==='TotalDPS'?'Авто · сопротивления стихиям закрыты. Приоритет у урона.':'Авто · приоритет у выживаемости.'}
      Для каждого боя сохраняю DPS, EHP, сопротивления и остальные проверенные показатели PoB.</p>`
  }
  function listingSummary(r){
    if(r.traderState)return `<p class="warm">${traderStates[r.traderState]||traderStates.failed}</p>`
    return `<p class="sub">${esc(r.league)} · ${r.searched.map(esc).join(' · ')} · ${new Date(r.observed).toLocaleString('ru-RU')}</p>
        <p class="sub">${r.priceMode==='unlimited'?'Объявлений без лимита · ':'Объявлений в бюджете · '}${r.listings} · полных примерок · ${r.evaluated} · лучших вариантов · ${r.upgrades.length}</p>
        ${r.priceMode==='any'&&r.ratesObserved?`<p class="small">Курсы poe.ninja · ${new Date(r.ratesObserved).toLocaleString('ru-RU')}</p>`:''}
        ${r.missingRates?`<p class="warm">Пропущено лотов без курса для проверки бюджета · ${r.missingRates}</p>`:''}
        ${r.partial?'<p class="warm">Trader ответил только по части слотов.</p>':''}
        ${r.expired?`<p class="warm">Исключено при повторной проверке · ${r.expired}. Цена или наличие изменились.</p>`:''}
        ${r.upgrades.length?'<p class="small">По одной замене за раз. Цена и наличие могут измениться после проверки.</p>':''}`
  }
  function tradeAdvice(r){
    const b=r.before, count=r.upgrades.length
    const heading=`${goals[r.objective]} · ${fmt(r.baseline??b.stats[r.objective])}`
    return `<div class="bet"><h3>${heading}</h3>
      <span class="small">${esc(b.className)} · ${levelText(b.level)} · ${esc(b.skill)} · ${esc(enemies[state.enemy])}</span></div>
      ${autoReason(r)}
      ${r.warnings.map(w=>`<p class="remove">${esc(w)}</p>`).join('')}
      ${r.live?listingSummary(r):''}
      ${r.error?`<p class="remove">${esc(r.error)}</p>`:r.traderState?'':
        !r.observed?'<p class="sub">Нет снимка цен для этой лиги. Можно искать по свойствам ниже.</p>':
        `${r.live?'':`<p class="sub">${r.screened?`Быстрая оценка · ${r.screened} · `:''}Проверено замен · ${r.evaluated} · улучшений · ${count} · <a class="link" href="#market">poe.ninja</a> · ${new Date(r.observed).toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'short'})}</p>`}
        ${count?`${r.live?'':`<p class="sub">По одной замене со средними значениями свойств${state.enemy?' · итог по худшему бою':''}. Сверь цену и свойства в объявлении.</p>`}
          ${upgradeCard(r,r.upgrades[0],0)}
          ${count>1?`<details><summary>Другие улучшения · ${count-1}</summary>${r.upgrades.slice(1).map((u,i)=>upgradeCard(r,u,i+1)).join('')}</details>`:''}`:
          `<p>${r.live?'Среди проверенных лотов нет доступных улучшений. Попробуй другую валюту или бюджет.':
            r.evaluated?'Среди проверенных вещей нет прироста с этими условиями.':'В снимке нет подходящих уникальных вещей в бюджете для этого уровня.'}</p>`}
        ${r.rejected.length?`<details><summary>Причины исключения · ${r.rejected.length}</summary>${r.rejected.map(x=>
          `<p><b>${esc(x.slot)} · ${esc(x.name)}</b> · ${[...x.reasons,...x.warnings].map(esc).join(' ')}</p>`).join('')}</details>`:''}`}
      <details class="optSlotList" ${count?'':'open'}><summary>Экипировка из PoB и поиск по свойствам · ${r.slots.filter(s=>s.url).length} ссылок</summary>
        <p class="sub">Вклад показывает, сколько ты потеряешь без вещи в условиях экспорта. Сначала идут свободные слоты и вещи с небольшим вкладом. Проверь требования и эффекты уникальных предметов.</p>
        ${r.slots.map(tradeSlot).join('')}
      </details>`
  }
  function tradeResult(){
    if(trade.pending)return tradeLoader()
    if(trade.error)return `<p class="remove">${esc(trade.error)}</p>`
    const r=trade.result
    if(!r)return ''
    if(r.slots)return tradeAdvice(r)
    return `<div class="bet optTradeReady">
      <div>
        <b>${esc(r.category)} · до ${price(Number(state.budget))} ${esc(unitName(state.budgetCurrency))}</b>
        <p class="small">${esc(r.skill)} · ${levelText(esc(r.level))} · свойств с весами ${num(r.filters)}</p>
      </div>
      <div class="flex">
        <a id="optTradeLink" class="btn main" href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">Открыть на трейде ↗</a>
        <button id="optTradeCopy" type="button" class="btn">Скопировать ссылку</button>
      </div>
    </div>
    <p class="sub">Сумма весов помогает отобрать вещи. Чтобы проверить прирост в PoB, вставь текст предмета ниже, выбери тот же слот и укажи цену объявления.</p>`
  }
  async function copyTrade(){
    const link=$('#optTradeLink')
    try{await navigator.clipboard.writeText(link.href);toast('Ссылка скопирована')}
    catch{link.focus();toast('Скопируй адрес через контекстное меню ссылки.')}
  }
  function tradeFields(s){
    return `<section class="optTrade" aria-labelledby="optTradeTitle">
      <div class="bet"><h2 id="optTradeTitle">Поиск на трейде</h2>
        <div class="optModes">
          <button type="button" class="btn" id="optSnapshot" aria-pressed="${!trade.live}">Уникальные · снимок</button>
          <button type="button" class="btn" id="optLive" aria-pressed="${trade.live}">Редкие · объявления</button>
        </div>
      </div>
      ${trade.live?`<p class="sub">Оставь цель пустой для автовыбора. PoB проверит до четырёх слабых слотов и до десяти лотов на каждый.</p>
        <div id="optTrader" role="status">${traderPanel()}</div>
        <div class="tradePricing"><label>Валюта лотов
          <select id="optTradePriceMode" aria-describedby="optPriceHint">${selected(priceModes,trade.priceMode)}</select>
        </label><p class="sub" id="optPriceHint">${priceHints[trade.priceMode]}</p></div>`:
        '<p class="sub">PoB проверит экипировку, примерит уникальные вещи из снимка рынка и подберёт свойства для поиска по слотам. Билд остаётся на устройстве.</p>'}
      <div class="optControls">
        <label>Что улучшить в билде?
          <input id="optTradeNeed" type="text" list="optTradeGoals" maxlength="160" autocomplete="off"
            placeholder="${trade.live?'Авто':'Например, выживаемость'}" value="${esc(trade.need)}">
          <datalist id="optTradeGoals">
            <option value="Авто"></option>
            ${Object.values(tradeGoals).map(g=>`<option value="${g}"></option>`).join('')}
          </datalist>
        </label>
        <div class="optBudget"><label for="optBudget">${trade.live&&trade.priceMode==='unlimited'?'Бюджет комплекта':'Бюджет'}</label>
          <div class="optPrice">
            <input id="optBudget" type="number" min="0" max="1000000000000" step="any" required value="${esc(s.budget)}">
            <select id="optBudgetCurrency" aria-label="Валюта бюджета">${currencyOptions(s.budgetCurrency)}</select>
          </div>
        </div>
        <label>Лига<input id="optTradeLeague" type="text" spellcheck="false" placeholder="Название лиги" value="${esc(trade.league)}"></label>
        <button type="button" class="btn main" id="optTradeAdvise" aria-busy="${trade.pending?.mode==='advice'}"
          ${trade.live&&trade.connection!=='ready'?'disabled':''}>${trade.pending?.mode==='advice'?'Ищу замены…':'Найти замены'}</button>
      </div>
      ${data.advisor?.shopping&&s.build&&s.build===window.personalExport?.().build?`<div class="bet optKitLink">
        <p class="sub">Сравни несколько замен сразу с общим бюджетом и проверкой сопротивлений.</p>
        <button id="optKit" type="button" class="btn">Перенести бюджет в «План покупок» →</button>
      </div>`:''}
      <div class="optControls optTradeManual">
        <label>Цель для сравнения<select id="optGoal">${selected(goals,s.objective)}</select></label>
        <label>Один слот<select id="optTradeSlot">${gearSlots.map(slot=>`<option ${slot===trade.slot?'selected':''}>${slot}</option>`).join('')}</select></label>
        <button type="button" class="btn" id="optTradeSearch" aria-busy="${trade.pending?.mode==='link'}">${trade.pending?.mode==='link'?'Готовлю ссылку…':'Создать ссылку'}</button>
      </div>
      <div id="optTradeResult" role="status">${tradeResult()}</div>
    </section>`
  }
  function gearFields(s){
    return `${tradeFields(s)}
      <div class="bet"><h2>Подбор комплекта</h2>
      <button class="btn" type="button" id="optAdd" ${s.items.length>=20?'disabled':''}>+ Предмет</button></div>
      <p class="sub">Подбор сравнивает только добавленные вещи с текущей экипировкой. Вставь английский текст из объявления или игры. Для своих вещей поставь цену 0.</p>
      <div class="optGrid mtop">${s.items.map(candidate).join('')}</div>
      <div class="flex mtop">
        <button class="btn" type="button" id="optQuotes">Заполнить цены уникальных</button>
        <span class="small">Только для пустых цен · <a class="link" href="#market">снимок poe.ninja</a></span>
      </div>
      <div id="optExchange" class="mtop" hidden>
        <div class="flex" id="optRates"></div>
        <p class="sub" id="optRateInfo"></p>
      </div>
      <div class="optBelow${s.tree?' hasTree':''}">
        <section>${treeFields(s.tree)}</section>
        <section>
          <div class="flex mtop"><h3>Минимальные показатели</h3><button class="btn" type="button" id="optLimit" ${s.limits.length===Object.keys(limits).length?'disabled':''}>+ Порог</button></div>
          <div class="flex">${s.limits.map(threshold).join('')}</div>
        </section>
      </div>`
  }
  function controls(s){
    if(s.mode==='item')return ''
    return `<div class="optControls">
      <label>Противник<select id="optEnemy">${selected(enemies,s.enemy)}</select></label>
      <label class="flex"><input type="checkbox" class="tick" id="optStrict" ${s.strict?'checked':''}>Отсеивать варианты с предупреждениями PoB</label>
      </div>
      <details class="optRules"><summary>Как сравниваем варианты</summary>
        <p>Если выбраны два боя, оцениваем каждый вариант по худшему результату. Во втором бою меняется только тип врага. Настройки противника и предупреждений общие для подбора и оружия.</p>
        <p>Уровень, атрибуты, доступность умения и расхождения формул проверяем всегда. При строгой проверке даже нераспознанное свойство текущего предмета может исключить вариант.</p>
        ${s.mode==='gear'?'<p>До 20 предметов. Быстрый подбор проверяет до 64 комплектов с исходным билдом, для двух боёв до 32. Полный перебор проверяет все сочетания в бюджете с текущим деревом и показывает до 10 лучших.</p>':''}
      </details>`
  }
  function reportHints(s,report){
    if(!report||s.mode==='item')return ''
    const hints=[]
    if(s.mode==='gear'&&!s.tree&&report.overBudget>0&&report.evaluated===1)
      hints.push('Все замены дороже бюджета. PoB проверил только текущую экипировку. Сверь цены предметов, бюджет и выбранные валюты.')
    const blocked=s.mode==='gear'?report.rejected:report.variants
    if(s.strict&&blocked.some(row=>row.reasons.some(text=>text.includes('Есть предупреждения PoB')))){
      hints.push('Есть варианты с предупреждениями PoB. Для предварительного сравнения сними флажок «Отсеивать варианты с предупреждениями PoB» и повтори расчёт.')
      if(s.mode==='gear')hints.push('Для поиска на трейде снимать флажок не нужно.')
    }
    return hints.length?`<p class="note mtop">${hints.join(' ')}</p>`:''
  }
  function render(){
    const root=$('#optimizer')
    if(!root){showTradeTip();return}
    const s=state, gear=s.mode==='gear', item=s.mode==='item'
    const result=gear?s.result:item?calcState.result:s.weaponResult
    root.innerHTML=`<div class="bet pageHead">
      <div><div class="eyebrow">Локальный расчёт · PoB ${esc(cur.pob)}</div><h1>Минмакс билда</h1></div>
      <button type="button" class="btn" id="optSample" ${s.running?'disabled':''}>Пример</button>
    </div>
    <form id="optForm"><fieldset ${s.running?'disabled':''}>
      ${buildPanel(s)}
      <div class="optModes" role="group" aria-label="Задача минмакса">
        ${Object.entries(modes).map(([key,[label]])=>`<a href="#optimizer${key==='gear'?'':'/'+key}" ${s.mode===key?'aria-current="page"':''}>${label}</a>`).join('')}
      </div>
      <section class="panel optTask">
        ${gear?gearFields(s):item?singleItemFields():window.weaponComparison.inputs(s.weapons)}
        <div class="optFooter">${controls(s)}
        <div class="flex optRun">
          ${gear&&s.tree?.mode==='add'&&s.tree.depth>1?'':`<button type="submit" class="btn main">${modes[s.mode][1]}</button>`}
          ${gear?'<button type="submit" id="optAll" class="btn">Полный перебор</button>':''}
          ${item?'<button id="toOpt" type="button" class="btn">Добавить в подбор</button>':''}
        </div></div>
        ${gear&&!s.running?`<p class="small">${s.tree?'Полный перебор сравнит каждый комплект с исходным деревом и выбранными вариантами пассивок. Расчёт может занять несколько часов.':'Полный перебор оставляет дерево без изменений и может занять несколько часов.'}</p>`:''}
        <p id="optInfo" class="sub" role="status">${esc(s.running||s.notice)}</p>
        <p id="optError" role="alert" class="remove">${esc(s.error)}</p>
      </section>
    </fieldset></form>
    <div id="optProgress" class="panel" hidden>
      <div class="flex"><progress aria-label="Ход подбора"></progress><span role="status"></span>
      <button type="button" class="btn">Остановить подбор</button></div>
    </div>
    <div id="optReport" aria-live="polite" tabindex="-1">
      ${reportHints(s,result)}
      ${item?'<div id="out"></div>':result?(gear?reportHTML(result):window.weaponComparison.report(result,s)):''}
    </div>
    ${item?'<div id="reports" class="mtop"></div>':''}`
    showSearch()
    $('#optBuild').value=s.build
    $('#optSample').onclick=sample
    if($('#optPersonal'))$('#optPersonal').onclick=()=>usePersonal()
    $('#optEdit').onclick=()=>{
      s.codeOpen=$('#optCodeField').hidden
      $('#optCodeField').hidden=!s.codeOpen
      $('#optEdit').textContent=s.codeOpen?'Свернуть код':s.build?'Изменить код':'Вставить код'
      $('#optEdit').setAttribute('aria-expanded',s.codeOpen)
      if(s.codeOpen)$('#optBuild').focus()
    }
    if(item){
      renderReport();historyList()
      $('#toOpt').onclick=()=>window.fromCalculator({build:s.build,demo:s.demo,item:calcState.item,slot:calcState.slot})
    }
    if(gear){
      $('#optQuotes').onclick=quote
      $('#optLive').onclick=()=>switchMarket(true)
      $('#optSnapshot').onclick=()=>switchMarket(false)
      if(trade.live){
        $('#optTrader').onclick=e=>{
          const action=e.target.closest('[data-trader]')?.dataset.trader
          if(action)connectTrader(action,true)
        }
        if(!s.running)connectTrader()
      }
      $('#optTradeSearch').onclick=()=>findTrades()
      $('#optTradeAdvise').onclick=()=>findTrades(true)
      if($('#optKit'))$('#optKit').onclick=()=>window.useGearBudget(s.build,$('#optBudget').value,
        $('#optBudgetCurrency').value,$('#optTradeLeague').value)
      root.querySelectorAll('[data-trade-add]').forEach(btn=>btn.onclick=()=>addTradeItem(+btn.dataset.tradeAdd))
      if($('#optTradeCopy'))$('#optTradeCopy').onclick=copyTrade
      $('#optTradeNeed').onkeydown=$('#optTradeLeague').onkeydown=e=>{
        if(e.key==='Enter'&&!e.isComposing){
          e.preventDefault()
          if(!$('#optTradeAdvise').disabled)findTrades(trade.live||e.target.id==='optTradeNeed'||!!trade.need.trim())
        }
      }
      loadExchange()
      syncPrices()
    }
    if($('#optInspect'))$('#optInspect').onclick=inspectTree
    if($('#optTreeOff'))$('#optTreeOff').onclick=()=>{invalidate();resetTree();render()}
    $('#optForm').oninput=e=>{
      const t=e.target, card=t.closest('[data-index]'), limit=t.closest('[data-limit]')
      if(t.id==='optFile')return
      if(t.id==='optTradePriceMode'){
        trade.priceMode=t.value
        $('#optPriceHint').textContent=priceHints[t.value]
        $('label[for="optBudget"]').textContent=t.value==='unlimited'?'Бюджет комплекта':'Бюджет'
        trade.checkedBuild=''
        clearTrade()
        saveTrader()
        scheduleTrades()
        return
      }
      if(t.id==='optTradeAuto'){
        trade.automatic=t.checked
        saveTrader()
        scheduleTrades()
        return
      }
      if(trade.live&&['optTradeLeague','optTradeNeed','optBudget','optBudgetCurrency'].includes(t.id)){
        clearTimeout(autoTimer)
        if(trade.automatic)queueMicrotask(saveTrader)
      }
      if(t.id==='optTradeSlot'||t.id==='optTradeLeague'||t.id==='optTradeNeed'){
        trade[{optTradeSlot:'slot',optTradeLeague:'league',optTradeNeed:'need'}[t.id]]=t.value
        if(t.id==='optTradeNeed'){
          const match=Object.keys(tradeGoals).find(k=>tradeGoals[k].toLowerCase()===t.value.trim().toLowerCase())
          if(match&&s.objective!==match){s.objective=match;$('#optGoal').value=match;invalidate()}
        }
        clearTrade()
        return
      }
      if(['optGoal','optBudget','optBudgetCurrency','optEnemy','optStrict'].includes(t.id)||limit)clearTrade()
      invalidate(['optEnemy','optStrict'].includes(t.id)?'fight':s.mode)
      if(card){
        const row=s.items[+card.dataset.index]
        row.edited=true
        if(row.estimate&&!t.hasAttribute('data-slot')){
          if(t.hasAttribute('data-item')){card.querySelector('[data-cost]').value='';row.cost=''}
          delete row.estimate
          card.querySelector('[data-quote]').textContent=''
        }
        if(t.hasAttribute('data-slot'))row.slot=t.value
        else if(t.hasAttribute('data-currency')){row.currency=t.value;syncPrices()}
        else{
          if(t.hasAttribute('data-item')){
            row.item=t.value
            delete row.example
            if(row.quote){card.querySelector('[data-cost]').value='';row.cost=''}
          }else row.cost=t.value
          if(row.quote){
            delete row.quote;card.querySelector('[data-quote]').textContent=''
            syncPrices()
          }
        }
      }else if(limit){
        const row=s.limits[+limit.dataset.limit]
        delete row.example
        row[t.tagName==='SELECT'?'key':'value']=t.value
      }else if(t.id==='optBuild'){
        const pos=t.selectionStart
        const redraw=s.demo||s.tree||s.source!=='Код PoB 2'
        changeBuild(t.value,'Код PoB 2')
        s.codeOpen=true
        if(redraw){render();$('#optBuild').focus();$('#optBuild').setSelectionRange(pos,pos)}
        else $('#optName').textContent=s.build?'Код PoB 2':'Выбери персонажа или код PoB'
      }
      else if(t.dataset.weapon)s.weapons[t.dataset.weapon]=t.value
      else if(t.id==='item')calcState.item=t.value
      else if(t.id==='slot')calcState.slot=t.value
      else if(t.id==='optMode'){s.tree.mode=t.value;render();$('#optMode').focus()}
      else if(t.id==='optDepth'){s.tree.depth=Number(t.value);render();$('#optDepth').focus()}
      else if(t.id==='optRefund')s.tree.refund=t.value
      else if(t.id==='optTarget')s.tree.target=t.value
      else if(t.id==='optPoints')s.tree.limit=t.value
      else if(t.id==='optGoal'){s.objective=t.value;trade.need='';$('#optTradeNeed').value=''}
      else if(t.id==='optBudget'){s.budget=t.value;s.budgetEdited=true}
      else if(t.id==='optBudgetCurrency'){s.budgetCurrency=t.value;s.budgetEdited=true;syncPrices()}
      else if(t.dataset.rate){s.rates[t.dataset.rate]=t.value;syncPrices(false)}
      else if(t.id==='optEnemy')s.enemy=t.value
      else if(t.id==='optStrict')s.strict=t.checked
    }
    $('#optFile').onchange=async e=>{
      const file=e.target.files[0]
      if(!file)return
      if(file.size>2097152)return showError('Файл превышает лимит в 2 МиБ.')
      await run('Читаю XML…',async()=>changeBuild(await file.text(),file.name))
    }
    if(gear){
      $('#optLimit').onclick=()=>{
        clearTrade();invalidate()
        const key=['Life',...Object.keys(limits)].find(k=>!s.limits.some(l=>l.key===k))
        if(key)s.limits.push({key,value:''})
        render();$('#optimizer .optLimit:last-child input')?.focus()
      }
      $('#optAdd').onclick=()=>{
        invalidate();s.items.push(blank(s.budgetCurrency,trade.result?.url?trade.slot:undefined));render();$('#optimizer .optCandidate:last-child select')?.focus()
      }
      root.querySelectorAll('[data-remove]').forEach(btn=>btn.onclick=()=>{
        const index=Number(btn.dataset.remove)
        const restoreFocus=document.activeElement===btn
        invalidate();s.items.splice(index,1);render()
        if(restoreFocus){
          const next=root.querySelector(`[data-index="${Math.min(index,s.items.length-1)}"] [data-slot]`)||$('#optAdd')
          next?.focus()
        }
      })
      root.querySelectorAll('[data-drop]').forEach(btn=>btn.onclick=()=>{
        const index=Number(btn.dataset.drop)
        const restoreFocus=document.activeElement===btn
        clearTrade();invalidate();s.limits.splice(index,1);render()
        if(restoreFocus){
          const next=root.querySelector(`[data-limit="${Math.min(index,s.limits.length-1)}"] select`)||$('#optLimit')
          next?.focus()
        }
      })
    }
    $('#optForm').onsubmit=async e=>{
      e.preventDefault()
      if(s.running||!ensureBuild())return
      const mode=s.mode
      const restoreFocus=document.activeElement===e.submitter
      if(gear)await submit(e.submitter?.id==='optAll')
      else if(item)await run('PoB пересчитывает билд…',()=>calculateItem(s.build,s.demo))
      else await run('Сравниваю оба комплекта и проверяю повторный импорт…',async()=>{
        s.weaponResult=await post('optimize',{mode:'sets',build:s.build,...s.weapons,enemy:s.enemy,strict:s.strict})
      })
      if(mode===s.mode&&!s.error){
        const report=$('#optReport')
        report?.scrollIntoView({block:'start'})
        if(restoreFocus&&document.activeElement===document.body)report?.focus({preventScroll:true})
      }
    }
    if($('#optCopy'))$('#optCopy').onclick=()=>copyCode($('#optCode'))
    root.querySelectorAll('[data-copy-set]').forEach(btn=>btn.onclick=()=>copyCode(btn.parentNode.querySelector('textarea')))
  }
  async function copyCode(input){
    try{await navigator.clipboard.writeText(input.value);toast('Код скопирован')}
    catch{input.select();toast('Нажми Ctrl+C, чтобы скопировать код')}
  }
  function switchMarket(live){
    if(live===trade.live)return
    const selector=live?'#optLive':'#optSnapshot'
    const restoreFocus=document.activeElement===$(selector)
    clearTimeout(connectionTimer)
    clearTimeout(autoTimer)
    trade.live=live
    clearTrade()
    render()
    if(restoreFocus)$(selector)?.focus({preventScroll:true})
  }
  function ensureBuild(error=showError){
    if(state.build.trim())return true
    if($('#optCodeField').hidden)$('#optEdit').click()
    $('#optBuild').focus()
    error('Сначала подключи персонажа или вставь код PoB 2.')
    return false
  }
  function usePersonal(){
    const active=window.personalExport?.()
    if(!active?.build){location.hash='character';return}
    if(state.build&&state.build!==active.build&&!confirm('Заменить исходный билд во всех режимах? Твои предметы сохранятся.'))return
    changeBuild(active.build,'Мой билд',active.demo)
    render()
  }
  window.optimizerChecks=checkTable
  window.optimizerBusy=()=>!!state.running||!!window.plannerBusy?.()||!!window.gearPlanBusy?.()
  window.optimizerDirty=()=>!!(state.running || calcState.item || state.items.some(i=>i.item||i.cost) ||
    Object.values(state.weapons).some(Boolean) || state.build && !state.demo && state.build!==window.personalExport?.().build)
  let pendingPersonal=false
  function syncPersonal(){
    if(state.running){pendingPersonal=true;return}
    if(state.source!=='Мой билд'&&(state.build||state.source))return
    const active=window.personalExport()
    if(state.build===active.build&&state.demo===active.demo)return
    const focused=document.activeElement
    const field=focused?.closest('#optimizer')?focused:null
    const selector=field?.id?'#'+field.id:field?.dataset.weapon?'[data-weapon="'+field.dataset.weapon+'"]':null
    const card=field?.closest('[data-index]')
    const slot=card?.dataset.index
    const pos=field?.selectionStart
    changeBuild(active.build,active.build?'Мой билд':'',active.demo)
    state.notice=active.build?'Билд обновлён. Повтори расчёт для новых характеристик.':''
    render()
    if($('#mbTrade'))window.renderTradeTip()
    const target=selector?$(selector):card?$('#optimizer [data-index="'+slot+'"] '+field.tagName):null
    target?.focus({preventScroll:true})
    if(target&&typeof pos==='number')target.setSelectionRange(pos,pos)
  }
  window.addEventListener('personalbuildchange',syncPersonal)
  window.fromCalculator=({build,item='',slot='Weapon 1',demo=false})=>{
    if(state.running)return toast('Дождись завершения расчёта')
    if(!build.trim())return $('#optimizer')?ensureBuild():toast('Сначала загрузи билд')
    if(state.build&&state.build!==build&&!confirm('Заменить исходный билд во всех режимах? Твои предметы сохранятся.'))return
    if(state.build!==build||state.demo!==demo)changeBuild(build,'Мой билд',demo)
    else if(!item&&window.personalExport().build===build)state.source='Мой билд'
    if(item.trim()&&!state.items.some(row=>row.item===item&&row.slot===slot)){
      const empty=state.items.find(row=>!row.item&&!row.cost)
      if(empty)Object.assign(empty,{item,slot})
      else if(state.items.length<20)state.items.push({...blank(state.budgetCurrency),item,slot})
      else return toast('В подборе уже 20 предметов. Убери один и повтори.')
      state.result=null
      state.notice='Предмет добавлен. Укажи его цену или поставь 0 для своей вещи.'
    }
    if(location.hash==='#optimizer')render()
    else location.hash='optimizer'
  }
  window.renderOptimizer=mode=>{
    if(!state.running&&Date.now()-trade.lastRun>300000)trade.checkedBuild=''
    // Keep an existing set of quotes and their rates on one observation.
    if(!state.running&&!state.items.some(row=>row.quote))exchangeRequest=null
    const active=window.personalExport?.()
    if(!state.running&&active?.build&&(!state.build||state.source==='Мой билд'&&state.build!==active.build))
      changeBuild(active.build,'Мой билд',active.demo)
    const listings=mode==='trade'
    if(listings&&!trade.live&&!state.running){trade.live=true;clearTrade()}
    const next=Object.hasOwn(modes,mode)?mode:'gear'
    if(state.mode!==next){state.notice='';state.error=''}
    state.mode=next
    render()
    if(listings){
      $('#optLive')?.focus({preventScroll:true})
      $('#optTradeTitle')?.scrollIntoView({block:'start'})
    }
  }
})()
