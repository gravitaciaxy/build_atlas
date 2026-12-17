// Read the current character only. The Atlas and Waystone are independent
// trees. In particular a character import is not proof of Atlas access.
'use strict';
(() => {
  const elements={Fire:'Огонь',Cold:'Холод',Lightning:'Молния',Chaos:'Хаос'}
  const extra={Fire:'Добавочный урон огнём',Cold:'Добавочный урон холодом',
    Lightning:'Добавочный урон молнией',Chaos:'Добавочный урон хаосом'}
  const labels={avoid:'Пропусти',care:'С осторожностью',fit:'Подходит',bonus:'Награда',unknown:'Проверь вручную'}
  const line=(id,tone,title,why)=>({id,tone,title,why})
  // The user can play in English while keeping the app in Russian. Reuse
  // English search fragments from the same rules as the clipboard checker.
  function term(id){
    if(document.documentElement.lang!=='ru')return ''
    const words=data.advisor.patterns?.[id]?.[0]||[]
    const match=words.filter(w=>!['monster','monsters','players','damage','second','extra'].includes(w)).join(' … ')
    return match?` <small class="avTerm" lang="en">${esc(match)}</small>`:''
  }
  const render=r=>`<li class="avRule ${r.tone}"><b>${esc(r.title)}</b>${r.source?
    `<small class="avSource">${esc(r.source)}</small>`:term(r.id)}<span>${esc(r.why)}</span></li>`
  const summary=rows=>`<ul class="avRules">${rows.map(render).join('')}</ul>`
  // Match combat.mana_shortfall. PoB's combined rate already includes on-hit mana.
  window.manaBudget=stats=>{
    const cost=stats.ManaCostPerSecond||0
    const gain=(stats.ManaRegen||0)+(stats.ManaLeechGainRate??stats.ManaOnHitRate??0)
    return {cost,gain,missing:Math.max(0,cost-gain)}
  }

  function assess(stats,profile,focus){
    const res=Object.keys(elements).map(key=>{
      const value=stats[key+'Resist'],missing=stats['Missing'+key+'Resist']
      const gap=Number.isFinite(value)&&Number.isFinite(missing)?Math.max(0,missing):null
      return {key,value,gap,immune:key==='Chaos'&&!!profile.ci,over:stats[key+'ResistOverCap']||0,
        text:elements[key]+' '+(Number.isFinite(value)?num(value)+'%':'?')}
    })
    const elemental=res.slice(0,3).sort((a,b)=>(b.gap??100)-(a.gap??100)||a.value-b.value)
    const weak=elemental[0],chaos=res[3],covered=elemental.every(r=>r.gap===0)
    const fragile=elemental.some(r=>r.gap===null||r.gap>=15)
    const weakChaos=chaos.value<25&&!profile.ci
    const crit=stats.CritChance>=30&&stats.CritMultiplier>1
    const evasion=!!stats.Evasion&&stats.EvadeChance>=25
    const melee=profile.melee||focus==='melee',attack=profile.attack||melee||['attack','projectile'].includes(focus)&&!profile.spell
    const hits=profile.hits||{},total=Object.values(hits).reduce((a,b)=>a+b,0)
    const measured=total>0&&focus!=='minion'&&!(stats.TotalDot>stats.TotalDPS*.5)
    const elementalHit=measured&&elemental.reduce((a,r)=>a+(hits[r.key]||0),0)>=.5*total
    const physicalHit=measured&&(hits.Physical||0)>=.5*total
    const rating=flag=>flag?'avoid':'care'
    const rules=[]
    function add(...args){rules.push(line(...args))}
    for(const r of [...elemental,chaos]){
      const immune=r.key==='Chaos'&&profile.ci
      add(r.key,immune?'fit':rating(r.gap===null||r.gap>=15||r.value<25),extra[r.key],
        immune?'В PoB включён Chaos Inoculation. Урон хаосом не проходит.':
        r.gap===null?r.text+' · Проверь предел сопротивления в PoB.':
        r.gap?r.text+' · До предела ещё '+num(r.gap)+' п. п.':r.text+' · Сопротивление у предела. Не сочетай с пробитием.')
    }
    const ciReason='В PoB включён Chaos Inoculation.'
    add('penetration','avoid','Пробитие сопротивлений','Особенно опасно вместе с добавочным уроном от стихий.')
    add('weakness',rating(elemental.some(r=>r.over<20)),'Уязвимость к стихиям',
      'Минимальный запас сверх предела · '+num(Math.max(0,Math.min(...elemental.map(r=>r.over))))+' п. п. Проверь силу проклятия.')
    add('maximum',rating(elemental.some(r=>r.gap!==null&&r.gap<10)||!profile.ci&&chaos.gap!==null&&chaos.gap<10),
      'Снижение максимума сопротивлений','Сравни новый предел с текущими сопротивлениями. Избыток сверх предела здесь не помогает.')
    add('recovery',rating(!!stats.EnergyShield||!!stats.LifeRegen||!!stats.LifeLeechGainRate),
      'Меньше восстановления','В затяжном бою сложнее восполнить здоровье или щит.')
    add('crit',rating(fragile||melee),'Критические удары монстров','Опасны вместе с усилением урона или скорости.')
    add('speed',rating(fragile||melee),'Ускорение монстров','Остаётся меньше времени для отхода.')
    add('projectiles',rating(fragile||melee),'Дополнительные снаряды','Избегай узких проходов и боя вплотную.')
    add('damage',rating(fragile),'Больше урона монстров','Усиливает каждый опасный удар.')
    add('rares',rating(fragile),'Дополнительные свойства редких монстров','Не сочетай с усилениями редких врагов на Атласе.')
    add('antiCrit',rating(crit),'Меньше урона от критов','Шанс крита основного умения · '+num(stats.CritChance||0)+'%.')
    add('armour',physicalHit?'avoid':elementalHit?'fit':'care','Бронированные монстры',
      physicalHit?'Не меньше половины удара приходится на физический урон.':
      elementalHit?'В твоём ударе преобладает стихия. Проверь оставшуюся физическую часть.':'Проверь долю физического урона.')
    add('resistance',elementalHit?'avoid':physicalHit?'fit':'care','Сопротивления монстров стихиям',
      elementalHit?'Не меньше половины удара приходится на стихии.':
      physicalHit?'Основная часть удара физическая.':'Проверь пробитие и долю урона стихиями.')
    add('evasion',rating(attack&&stats.HitChance<95),'Уклончивые монстры',
      attack&&Number.isFinite(stats.HitChance)?'Сейчас шанс попадания · '+num(stats.HitChance)+'%. Проверь меткость.':'Проверь, зависит ли умение от меткости.')
    add('accuracy',rating(evasion),'Меткость монстров','Если защита строится на уклонении, получишь больше попаданий.')
    add('break',rating(stats.Armour>0&&stats.Armour>stats.Evasion),'Разрушение брони','Растёт риск серии физических ударов.')
    add('poison',profile.ci?'fit':rating(weakChaos),'Отравление',profile.ci?ciReason:chaos.text+' · Проверь защиту от яда.')
    add('bleed','care','Кровотечение','Проверь снятие кровотечения.')
    add('slow',rating(melee),'Путы времени','Замедление мешает выйти из опасной зоны.')
    add('enfeeble','care','Слабость','Закладывай больше времени на убийство редких врагов.')
    add('cooldown','care','Медленнее перезарядка','Отложи, если основное или защитное умение зависит от отката.')
    add('flask','care','Меньше зарядов флаконов','Проверь, хватает ли восстановления без флаконов.')
    add('life','care','Больше здоровья монстров','Не сочетай с таймером, если зачистка уже медленная.')
    add('shield','care','Щит у монстров','Дополнительный запас защиты затянет бой.')
    add('antiCurse','care','Слабее проклятия','Отложи, если снижаешь ими сопротивления.')
    add('ailment','care','Выше порог состояний','Сложнее замораживать и накладывать шок.')
    add('application',rating(fragile),'Усиленные состояния','Проверь защиту от заморозки, шока и поджога.')
    add('stun','care','Усиленное оглушение','Проверь свой порог оглушения.')
    add('stunRes','care','Выше порог оглушения','Сложнее оглушить противника.')
    add('aoe',rating(melee&&fragile),'Больше область действия','Нужен больший запас дистанции для отхода.')
    add('burn',rating(res[0].value<50),'Подожжённая земля',res[0].text+' · Не стой на горящей земле.')
    add('chill','care','Охлаждённая земля','Замедляет отход.')
    add('shock',rating(fragile),'Шокированная земля','Не сочетай с усилениями урона.')
    add('pause','avoid','Пауза в нанесении урона','Особенно опасна в боях на время.')
    add('fatigue','avoid','Накопительное замедление','Частое использование умений мешает двигаться.')
    add('vines',rating(melee||fragile),'Цепкие лианы','После попадания сложнее отойти. Особенно опасно в ближнем бою.')
    add('marked',rating(melee||fragile),'Метка смерти','После убийства редкого или уникального врага пережди действие метки.')
    const manaPressure=window.manaBudget(stats).missing>0
    add('siphon',rating(manaPressure||melee||fragile),'Земля вытягивает ману',
      manaPressure?'По расчёту PoB расход маны уже превышает её восстановление.':'Обходи участки, которые оставят тебя без маны для атаки или отхода.')
    add('souls',rating(fragile||melee),'Редкие враги пожирают души','Убей редкого монстра до зачистки окружающей группы.')
    add('power',rating(fragile),'Повышенная эффективность монстров','Не сочетай с другими усилениями урона, если защита проседает.')
    add('abyss',rating(fragile),'Больше встреч с Бездной','Проверь, успеваешь ли зачищать волны и отходить от провалов.')
    add('abyssRares',rating(fragile||melee),'Усиленные монстры Бездны','Не совмещай с дополнительными свойствами редких монстров.')
    add('abyssBoss',rating(fragile),'Босс Бездны','Нужен устойчивый урон по одной цели. Сначала проверь его на обычном боссе карты.')
    add('abyssRewards','bonus','Опыт или награды Бездны','Для фарма Бездны, если справляешься с волнами.')
    add('stones','bonus','Больше путевых камней','Бери для поддержания запаса карт.')
    add('rarity','bonus','Выше редкость предметов','Полезно при поиске экипировки.')
    add('pack',fragile?'care':'bonus','Крупнее группы','Для быстрой зачистки по площади.')
    add('magic',fragile?'care':'bonus','Больше магических и редких врагов','Проверь скорость убийства редких монстров.')
    add('hidden','avoid','Неопознанный предмет','Сначала опознай камень.')
    return {res,weak,fragile,covered,melee,elementalHit,physicalHit,rules:Object.fromEntries(rules.map(r=>[r.id,r]))}
  }


  // The tier is distinct from item level. A magic name may also include an
  // affix, so preserve any text beyond the recognised base for review.
  function readTier(s){
    const format=data.advisor.waystoneTier
    if(!format)return null
    const field=s.match(/^([^:]+):\s*(\d{1,3})$/)
    if(field&&format.fields.includes(field[1].trim()))return {tier:Number(field[2]),exact:true}
    for(const prefix of format.names){
      const start=s.indexOf(prefix)
      if(start<0)continue
      const value=s.slice(start+prefix.length).match(/^(\d{1,3})\)/)
      if(value)return {tier:Number(value[1]),exact:s===prefix+value[0]}
    }
    return null
  }

  // Never label a pasted Waystone safe. Rewards do not offset dangerous
  // affixes. A line with no matching rule is retained verbatim and escaped.
  function inspect(text,rules,patterns,tiers,level){
    if(!text.trim())return ''
    const matched=new Map(),unknown=[],numbers=new Set()
    for(const raw of text.slice(0,12000).split(/\r?\n/)){
      const s=raw.trim().toLowerCase().replace(/\s+/g,' ').replace(/\u0451/g,'\u0435')
      if(!s||/^-+$/.test(s))continue
      const parsed=readTier(s)
      if(parsed)numbers.add(parsed.tier)
      if(parsed?.exact)continue
      const matches=Object.entries(patterns).filter(([id,groups])=>rules[id]&&groups.some(parts=>parts.every(word=>s.includes(word))))
      if(!matches.length)unknown.push(raw)
      for(const [id] of matches){
        if(!matched.has(id))matched.set(id,[])
        matched.get(id).push(raw.trim())
      }
    }
    if(numbers.size>1)return '<p class="avVerdict care">Разные тиры в тексте. Вставь один камень целиком.</p>'
    const [tier]=numbers
    const zone=tiers?.find(t=>t.tier===tier)
    const higher=zone?.level>level
    const levelTip=level<tiers?.[0]?.level?'Сначала закончи кампанию и подготовься к T1.':
      higher?'Уровень зоны выше уровня героя. Для пробы возьми камень ниже.':''
    const info=zone?`<p class="avTier ${higher?'warm':''}">T${num(tier)} · Зона ${levelText(zone.level)} · Герой ${levelText(level)}
      ${levelTip?' · '+levelTip:''}</p>`:
      numbers.size?'<p class="warm">Такого тира нет в справочнике. Проверь камень в игре.</p>':''
    const rows=[...matched].map(([id,lines])=>({...rules[id],source:lines.join('\n')}))
    const danger=rows.filter(r=>r.tone==='avoid')
    const stacked=['Fire','Cold','Lightning','Chaos','speed','damage','crit','projectiles','shock','penetration','weakness','maximum','power','marked']
      .filter(id=>matched.has(id)&&rules[id].tone!=='fit').length>=2
    const caution=higher||(numbers.size&&!zone)||rows.some(r=>r.tone==='care')
    const tone=danger.length||stacked?'avoid':caution?'care':'unknown'
    const heading=tone==='avoid'?'Лучше пропустить':tone==='care'?'Сначала проверь риски':
      !rows.length?'Свойства не распознаны':unknown.length?'Есть строки без оценки':'Явных запретов среди распознанных строк нет'
    return `<p class="avVerdict ${tone}"><b>${heading}</b> · ${num(rows.length)} распознано</p>${info}
      ${stacked?'<p class="remove">Несколько усилений входящего урона на одной карте. Возьми другой камень.</p>':''}
      ${Object.keys(labels).map(key=>rows.filter(r=>r.tone===key).map(r=>render({...r,title:labels[key]+' · '+r.title})).join(''))
        .filter(Boolean).map(html=>`<ul class="avRules">${html}</ul>`).join('')}
      ${unknown.length?`<details class="avUnknown" open><summary>Без оценки, включая заголовки · ${num(unknown.length)}</summary>
        <p>Проверь эти строки вручную.</p><pre>${esc(unknown.join('\n'))}</pre></details>`:''}
      <p class="lvFine">Проверены только знакомые свойства. Учитывай величину модов, Атлас и механику боя.</p>`
  }

  function tactics(model,base,focus,early){
    const {fragile,covered,melee}=model
    const area=base.profile?.area||base.profile?.projectile||(!base.profile&&focus==='projectile')
    const mobile=base.stats.EffectiveMovementSpeedMod>=1.15
    const picks=[],wait=[]
    function take(key,name,why){picks.push({key,name,why})}
    function defer(key,name,why){wait.push({key,name,why})}
    if(early||!covered){
      take('shrines','Святилища','Собирай усиления до сложных боёв. Сначала увеличь частоту появления, затем силу и длительность.')
      take('essence','Эссенции','Освобождай по одной цели на низком тире. Если редкие монстры умирают медленно, пропускай их.')
      defer('moreEssence','Усиленные эссенции','Встречается больше редких врагов и свойств.')
    }else if(area){
      take('breach','Разлом','Снаряды или урон по площади помогают чистить волны. Ветка полезна для развития амулета в Древе генезиса.')
      take(mobile?'delirium':'abyss',mobile?'Делириум':'Бездна',
        mobile?'Скорость бега позволяет следовать за туманом. Цель фарма — жидкие эмоции.':
          'Зачищай волны у разломов в земле. В конце ветки получишь дополнительную яму.')
      defer('bosses','Дополнительные боссы','Сначала проверь урон по одной цели без усилений.')
    }else{
      take('essence','Эссенции','Попробуй бой с одной редкой целью. Подними тир, когда сможешь быстро её убивать.')
      take(melee?'ritual':'expedition',melee?'Ритуал':'Экспедиция',
        melee?'В тесном круге держись в движении. Ветка даёт ещё один переброс и удешевляет отсрочку наград.':
          'Начни с коротких цепочек ради журналов. Прочти свойства каждого остатка до подрыва.')
      defer('delirium','Делириум','Проверь, успеваешь ли за туманом с текущей скоростью зачистки.')
    }
    if(!wait.some(r=>r.key==='bosses'))defer('bosses','Дополнительные боссы','Круги призыва могут вызвать второго босса.')
    defer('rares','Сильные редкие монстры','Лишнее свойство может усилить уже опасную комбинацию.')
    if(fragile){
      defer('breach','Разлом','Сначала компенсируй нехватку сопротивлений. Толпа затрудняет отступление.')
      defer('delirium','Делириум','Пока в защите есть пробелы, не усложняй карту туманом.')
    }
    if(!early&&covered)take('stones','Запас путевых камней','Если не хватает карт, попробуй ветку изгнанников. Оцени, справляешься ли с ними.')
    return {picks,wait}
  }

  // Only an explicit map property in this observation can justify naming a
  // location. Encounters such as Breach are selected by their Atlas marker.
  const goals={
    stones:['Путевые камни','Открывай сундуки. В одном из них есть путевой камень.'],
    xp:['Опыт','Здесь больше опыта, но монстры не оставляют предметов.'],
    essences:['Эссенции','Освобождай редких монстров по одному. Босс поглощает их эссенции.'],
    chests:['Экипировка','Открывай сундуки. Все они волшебные или редкие, а редкость находок повышена.'],
    gold:['Золото','Ищи зарытые сокровища. Все выпавшие предметы превращаются в золото.'],
    rares:['Редкие монстры','Здесь больше редких монстров и есть их копии. Сначала проверь урон на обычной карте.'],
    omens:['Знамения','Ищи алтари знамений. Учитывай темноту в области.']
  }
  const mapLink=r=>`<a class="link" lang="en" href="${go(r.id)}">${esc(r.name)} ↗</a>`
  function farmRoute(atlas,primary,early,model,items,goalItems){
    const {weak,fragile}=model
    const maps=atlas?.goals||{}
    const available=Object.keys(goals).filter(k=>maps[k]?.length)
    const start=primary.key==='shrines',waves=primary.key==='breach'
    const aimed=start?'stones':waves?'xp':'essences'
    const main=available.includes(aimed)?aimed:available.includes('stones')?'stones':null
    const next=main?maps[main][0].name:''
    const access=early?'После актов · T1':fragile?'Начни с T1':'На освоенном тире'
    const action=start?'Ищи святилища перед сложными боями.':
      waves?'Выбери карту со значком Разлома (Breach).':'Ищи значок эссенций (Essences).'
    const why=start?(weak.gap?weak.text+' · '+num(weak.gap)+' п. п. до предела. ':
      weak.gap===null?'Проверь сопротивления в PoB. ':'')+
      'Сначала набери запас камней без усиления редких монстров. Если этих карт рядом нет, выбери обычную карту без опасных модов.':
      waves?'Снаряды или урон по площади помогают чистить волны. Если не успеваешь, снизь тир.':
      'Проверь, как быстро убиваешь одну редкую цель. К карте с несколькими эссенциями переходи после этой проверки.'
    const named=main==='stones'?'За камнями — '+next:main==='xp'?'За опытом — '+next+' (без добычи с монстров)':
      main==='essences'?'За эссенциями — '+next:action
    const hint=access+' · '+named
    const option=key=>`<div class="avFarmRow"><b>${goals[key][0]}</b>
        <div>${maps[key].map(mapLink).join(' · ')}<p>${goals[key][1]}</p></div></div>`
    const other=available.filter(k=>k!==main)
    const targets=atlas?.targets||[]
    // PoB renders equipped uniques as "Title, Base". Do not infer a desired
    // unique from a base shared by many items or from a partial title.
    const worn=new Set(Object.values(items||{})),wanted=new Set(Object.values(goalItems||{}))
    const needed=targets.filter(t=>{
      const names=[t.item,...(t.bases||[]).map(base=>t.item+', '+base)]
      return names.some(n=>wanted.has(n))&&!names.some(n=>worn.has(n))
    })
    const alternatives=()=>other.length||targets.length?`<details class="avFarmMore">
        <summary id="avGoalsSummary">Другие цели фарма</summary>
        ${other.map(option).join('')}
        ${targets.length?`<label for="avUnique">Уникальный предмет с босса</label>
          <select id="avUnique"><option value="">Выбери предмет</option>
          ${targets.map((t,i)=>`<option value="${i}">${esc(t.item)}</option>`).join('')}</select>
          <div id="avDrop" role="status"></div>`:''}</details>`:''
    const startNode=data.advisor.paths?.[primary.key]?.[0]
    const render=()=>`<section class="avFarm"><h3>${access}</h3>
        <p><b>${action}</b> ${esc(why)}</p>
        ${startNode?`<p>Первый узел ветки · ${mapLink(startNode)}</p>`:''}
        ${main?option(main):'<p class="warm">Нет подтверждённых карт для этой цели.</p>'}
        ${needed.length?`<div class="avWanted"><h4>Для целевого билда PoB</h4>
          ${needed.map(target=>drop(target)).join('')}</div>`:''}
        ${alternatives()}</section>`
    function drop(t){
      if(!t)return ''
      return `<p>${mapLink(t.map)} → ${esc(t.boss)} → ${mapLink({id:t.id,name:t.item})}</p>
        ${t.map.noXP?'<p class="warm">На этой карте нельзя получить или потерять опыт.</p>':''}
        <p class="lvFine">Проверь доступ к боссу. Предмет выпадает не всегда. ${textLink(t.url,t.wikiDate?'PoE2 Wiki':'PoB')}</p>`
    }
    return {hint,render,main,access,action,why,needed,drop:index=>drop(targets[index])}
  }

  const marketGroups={essence:'Essences',breach:'Breach',abyss:'Abyss',delirium:'Delirium',
    expedition:'Expedition',ritual:'Ritual'}
  // Keep the pasted stone in this window only. Re-evaluate the same text
  // after a character update or when moving between My Build and Maps.
  let stone=''
  window.bindWaystone=(field,draw)=>{
    field.value=stone
    field.oninput=()=>{stone=field.value;draw(stone)}
    draw(stone)
  }
  function branches(rows,deferred){
    return rows.map(({key,name,why})=>{
      const path=data.advisor.paths?.[key]||[]
      const links=(deferred?path.slice(-1):path).map(r=>`<a class="link" href="${go(r.id)}" title="${esc(r.stats.join(' · '))}">${esc(r.name)}</a>`)
      const prices=!deferred&&marketGroups[key]?
        `<a class="link avPrices" href="#market/prices?group=${marketGroups[key]}">Цены на рынке · ${name} →</a>`:''
      return `<div class="avBranch"><b>${name}</b><p>${why}</p>${links.join(' → ')}${prices}</div>`
    }).join('')
  }

  window.farmGoals=goals
  window.waystoneAdvice=(base,focus,goalItems)=>{
    const atlas=data.campaignPlans?.atlas
    const first=atlas?.tiers?.[0]?.level||65,early=base.level<first
    const model=assess(base.stats,base.profile||{},focus)
    const {weak,rules,fragile,covered,melee,elementalHit,physicalHit}=model
    const {picks,wait}=tactics(model,base,focus,early)
    const route=farmRoute(atlas,picks[0],early,model,base.items,goalItems)
    const off=Object.values(rules).filter(r=>r.tone==='avoid'&&r.id!=='hidden')
    const weakest=off.findIndex(rule=>rule.id===weak.key)
    if(weakest>0)off.unshift(...off.splice(weakest,1))
    const priorities=off.slice(0,4)
    for(const key of ['penetration','maximum','weakness',elementalHit?'resistance':physicalHit?'armour':melee?'speed':'projectiles']){
      if(rules[key].tone==='avoid'&&!priorities.includes(rules[key]))priorities.push(rules[key])
    }
    const good=picks[0].key==='breach'?[rules.pack,rules.stones,rules.rarity]:[rules.stones,rules.rarity]
    if(!early&&covered&&!good.includes(rules.pack))good.push(rules.pack)
    const fits=Object.values(rules).filter(r=>r.tone==='fit')
    const stage=early?'К первым картам':fragile?'Сначала защита':covered?'Фарм после кампании':'Добери сопротивления'
    const headline=picks.slice(0,2).map(p=>p.name).join(' · ')
    const prep=early?`До уровня зоны T1 ещё ${num(first-base.level)} ур.`:
      `Уровень зоны T1 достигнут. ${fragile?'Обнови защиту перед повышением тира.':'Если кампания пройдена, проверь билд на карте без опасных модов.'}`
    const gap=weak.gap?weak.text+' · '+num(weak.gap)+' п. п. до предела':covered?'Сопротивления стихиям у предела':'Уточни пределы сопротивлений'
    const suggestion=priorities[0]||rules.penetration
    const details=()=>`<div class="avMapIntro">
          <h3>${stage}</h3>
          <p>${prep} Доступные карты проверь в игре.</p>
          <div class="avRes">${model.res.map(r=>r.immune?'<span class="add">Хаос · Иммунитет</span>':
            `<span class="${r.gap>=15?'warm':r.gap===0?'add':''}">${r.text}${r.gap>0?' · +'+num(r.gap)+' п. п. до предела':''}</span>`).join('')}</div>
        </div>
        <div class="avColumns avNext">
          ${route.render()}
          <section><h3><label for="avStone">Проверить путевой камень</label></h3>
            <p id="avPasteHint">Наведи на камень в игре, нажми Ctrl+C и вставь сюда · RU / EN</p>
            <textarea rows="3" maxlength="12000" spellcheck="false" id="avStone" aria-describedby="avPasteHint" placeholder="Ctrl+V"></textarea>
            <div id="avCheck" role="status"></div>
          </section>
        </div>
        <div class="avColumns">
          <section><h4 class="remove">Какие свойства пропускать</h4>${summary(priorities)}
            ${off.length>priorities.length?`<details><summary>Другие риски · ${off.length-priorities.length}</summary>${summary(off.filter(r=>!priorities.includes(r)))}</details>`:''}
          </section>
          <section><h4 class="add">Что искать на картах</h4>${summary(good)}
            <p class="lvFine">Бери бонусы, только если подходят остальные свойства карты.</p>
            ${fits.length?`<details><summary>Какие моды меньше мешают билду</summary>${summary(fits)}</details>`:''}
          </section>
        </div>
        <div class="avColumns avAtlas">
          <section><h4 class="add">Что фармить и куда вложить очки</h4>${branches(picks,false)}</section>
          <section><h4 class="warm">Какие узлы Атласа отложить</h4>${branches(wait,true)}</section>
        </div>
        <p class="lvFine">Пути показаны от начала соответствующей ветки. Взятые очки Атласа и доходность фарма не учитываются.
          <a class="link" href="#maps">Карты и цели фарма →</a>
          · <a class="link" href="#atlas">Атлас →</a>
          · ${textLink('https://poe2db.tw/'+(document.documentElement.lang==='ru'?'ru':'us')+'/Waystones','Свойства камней')}
          · ${textLink('https://poe2db.tw/us/Atlas_passive_skill','Атлас')}</p>`
    return {early,first,headline,short:route.hint,bonus:good[0],skip:suggestion,term,prep,gap,weak,fragile,covered,
      route,picks,wait,model,priorities,good,off,fits,marketGroups,stage,summary,
      details,drop:route.drop,check:value=>inspect(value,rules,data.advisor.patterns||{},atlas?.tiers,base.level)}
  }
})()
