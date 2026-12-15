'use strict'
function graphVocabulary(){
  Object.assign(types,{
    external_effect:'Эффект RePoE',external_gem:'Камень RePoE',game_augment:'Вставка RePoE',
    game_base:'База RePoE',game_level:'Уровень монстра RePoE',game_mod:'Модификатор RePoE',
    game_pool:'Моды по тегам RePoE',game_unique:'Уникальный предмет RePoE',monster_pack:'Группа монстров',
    monster_variety:'ID монстра',world_record:'Зона RePoE',
    atlas_map:'Карта Атласа',atlas_option:'Выбор в Атласе',atlas_passive:'Пассивка Атласа',
    catalog:'Каталог PoE2DB',tree_card:'Пассивка PoE2DB',cost:'Стоимость умения',damage_type:'Вид урона',
    device_recipe:'Рецепт устройства карт',encounter:'Встреча в Атласе',mechanic_condition:'Условие',
    mechanic_rule:'Правило механики',minion:'Приспешник',monster_level:'Базовые параметры монстра',
    pob_table:'Таблица PoB',previous_base:'Прежнее имя базы',scale_rule:'Масштабирование',
    trade_query:'Торговый запрос',trigger:'Триггер',waystone:'Путевой камень',waystone_mod:'Мод путевого камня',
    map_mod:'Свойство карты в архиве PoB',
    equipment_pair:'Сочетание экипировки',equipment_class:'Класс экипировки',skill_field:'Поле умения PoB',
    stat:'Характеристика игры',stat_scope:'Раздел справочника',stat_description:'Шаблон описания',
    stat_line:'Строка свойства',pob_stat:'Параметр PoB',skill_stat_map:'Правило умения',
    mod_group:'Группа модов',mod_tag:'Тег мода',trade_hash:'Торговый хеш',trade_filter:'Фильтр торговли',
    db_card:'Карточка PoE2DB',currency:'Валюта',essence:'Эссенция',liquid_emotion:'Жидкая эмоция',
    emotion:'Эмоция',verisium_recipe:'Рецепт Verisium',world_area:'Зона игры',monster_name:'Название монстра',
    boss_name:'Название босса',monster_tag:'Тег монстра',area_tag:'Тег локации',spectre:'Призрак',
    route:'Маршрут зоны',route_step:'Шаг маршрута',npc:'Персонаж кампании',npc_signal:'Реплика NPC'
  })
  Object.assign(relation,{
    EFFECT_ID_MATCH:'Точный ID эффекта',EXACT_EFFECT_ID:'Эффект по ID в RePoE',EXTERNAL_GRANTS:'Даёт эффект RePoE',
    MOD_GRANTS_EFFECT:'Эффект модификатора',MOD_GRANTS_GEM:'Камень модификатора',GEM_ID_MATCH:'Точный ID камня',
    EXTERNAL_RECOMMENDS:'Рекомендованная поддержка RePoE',EXACT_GEM_ID:'Камень по ID в RePoE',
    AUGMENT_LABEL:'Совпадение имени вставки',BASE_IDENTITY:'ID базы в RePoE',RECIPE_GAME_OUTCOME:'Исход крафта по ID',
    AUGMENT_BASE:'Основа вставки',LEVEL_CHECK:'Сверка уровня',MOD_IDENTITY:'Точный ID мода',
    IMPLICIT_MOD:'Встроенный мод',POOL_MEMBER:'Возможный мод',ESSENCE_GAME_MOD:'Мод эссенции по ID',
    CONDITIONAL_MEMBER:'Условный мод',HAS_CRAFT_POOL:'Группа модов',UNIQUE_LABEL:'Совпадение имени уникального предмета',
    HAS_MONSTER_PACK:'Группа монстров',AREA_BOSS_ID:'ID из списка боссов',BOSS_ID_CANDIDATE:'Возможный ID босса',
    PACK_LEADER:'Лидер группы',PACK_MEMBER:'Участник группы',VARIETY_IDENTITY:'Точный ID монстра',PACK_EXTRA:'Дополнительный монстр',
    EXTERNAL_TYPE:'Тип RePoE',ROLLS_STAT:'Характеристика и диапазон',EXTERNAL_STAT:'Характеристика RePoE',
    AUGMENT_STAT:'Характеристика вставки',AREA_IDENTITY:'Сверка зоны',CONNECTS_AREA:'Выход в зону',
    PARENT_TOWN:'Связанный город',ROUTE_AREA_CANDIDATE:'Зона с уникальным названием',
    VERIFIED_UNIQUE_BASE:'База по свойствам обеих карточек',VARIANT_BASE_MATCH:'Свойство варианта PoB',
    IN_DIRECTORY:'В каталоге',ATLAS_CONNECTION:'Сосед в Атласе',HAS_ENCOUNTER:'Босс карты',
    RENAMED_TO:'Новое имя',BOSS_NAME_CANDIDATE:'Совпадение имени босса',RESOURCE_COST:'Стоимость по уровням',
    CONVERTS_FROM:'Конвертирует из',CONVERTS_TO:'Конвертирует в',GAINS_FROM:'Дополнительно от',GAINS_AS:'Дополнительно в виде',
    USES_TRADE_FILTER:'Точный ID фильтра',SKILL_LABEL_MATCH:'Название умения совпало с PoE2DB',
    REQUIRES_CONDITION:'Требует условия',SETS_CONDITION:'Устанавливает условие',GLOBAL_EFFECT:'Глобальный эффект',
    SCALES_BY:'Масштабируется по',EXCLUDES_CONDITION:'Исключает условие',HAS_MECHANIC:'Применяет правило',
    DECLARES_MECHANIC:'Объявляет правило',SUMMONS:'Призывает',AREA_LEVEL:'Базовый уровень зоны',ALLOCATES:'Выделяет пассивку',
    SCALE_TEMPLATE:'Шаблон масштабирования',FILTERS_SKILL:'Ограничение по умению',FILTERS_TYPE:'Ограничение по типу',
    READS_STAT:'Использует характеристику',MISSING_MECHANIC:'Нет правила в таблицах',COST_STAT:'ID стоимости',
    TREE_IDENTITY:'Сверка с деревом PoE2DB',TRIGGER_FIELD:'Поле триггера',DESECRATED_MOD:'Мод осквернения карты',
    AREA_NAME_CANDIDATE:'Совпадение названия зоны',CURRENCY_NAME_CANDIDATE:'Совпадение названия валюты',
    USES_DAMAGE_TYPE:'Вид урона',USES_MECHANIC_FIELD:'Применяет параметр',
    MAIN_CLASS:'Основная рука',OFF_CLASS:'Вторая рука',DEFAULT_GEM:'Умение по умолчанию',
    USES_EQUIPMENT_CLASS:'Класс предмета',DISPLAY_GEM:'Умение из свойства базы',REFERENCES_FIELD:'Ссылается на параметр',
    HAS_CONSTANT_STAT:'Постоянное значение',HAS_INDEXED_STAT:'Значения по уровням',
    HAS_QUALITY_STAT:'От качества',HAS_ALT_QUALITY_STAT:'От альтернативного качества',
    NOT_MINION_STAT:'Исключение для приспешников',DECLARES_STAT_MAP:'Локальное правило',HAS_SKILL_STAT_MAP:'Общее правило',
    IN_SCOPE:'Раздел справочника',USES_SCOPE:'Использует раздел',INHERITS_SCOPE:'Наследует описания',
    DESCRIBES_STAT:'Описывает ID',MATCHES_TEMPLATE:'Кандидат по тексту',CACHE_PARSES_AS:'Разбор из кеша PoB',
    HAS_STAT_LINE:'Исходная строка',IN_MOD_GROUP:'В группе модов',HAS_MOD_TAG:'Тег модификатора',
    HAS_TRADE_HASH:'Торговый хеш',VERIFIED_BASE_ID:'ID базы совпал',VERIFIED_IMPLICIT_STAT:'Встроенное свойство · PoE2DB',
    CRAFT_DATA:'Данные крафта',ESSENCE_FOR_TYPE:'Эссенция для типа',ESSENCE_MOD:'Мод от эссенции',
    EMOTION_FAMILY:'Семейство эмоций',EMOTION_FOR_JEWEL:'Для самоцвета',EMOTION_MOD:'Мод от эмоции',
    HAS_VERISIUM_RECIPE:'Рецепт Verisium',VERISIUM_OUTCOME:'Исход рецепта',ANOINT_REQUIRES:'Требуется для нанесения',
    HAS_MONSTER_TAG:'Тег монстра',SPAWNS_IN:'Встречается в зоне',LISTS_MONSTER:'Монстр в зоне',
    USES_SKILL:'Использует умение',HAS_AREA_TAG:'Тег локации',HAS_MONSTER_NAME:'Название монстра',
    LISTS_BOSS:'Босс в зоне',MATCHES_WORLD_AREA:'Совпадение зоны',MATCHES_BOSS_NAME:'Совпадение имени босса',
    FOR_WORLD_AREA:'Маршрут для зоны',HAS_ROUTE_STEP:'Шаг маршрута',SUGGESTS_OBJECTIVE:'Цель гайда',
    SUGGESTS_NEXT_ROUTE:'Переход по гайду',HAS_SIGNAL:'Реплика',HINTS_AT_STEP:'Признак выполнения шага'
  })
}
function acquisitionPanel(a){
  if(!a)return ''
  const src=(url,name)=>typeof url==='string'&&url.startsWith('https://')?textLink(url,name):esc(name)
  const methods={drop:'Выпадение',encounter:'Встреча',chest:'Сундук',exchange:'Обмен',
    runeforging:'Runeforging',corruption:'Осквернение',sacrifice:'Жертвоприношение'}
  const wiki=a.wiki
  const wikiLabels={'Hidden cave altar':'Алтарь в скрытой пещере',
    'Lichborn exiles':'Изгнанники Lichborn',
    'Monsters possessed by an Azmeri spirit':'Монстры, одержимые духом Азмери'}
  return `<section class="note mtop" id="acquisition">
    <h3>Как получить предмет</h3>
    ${a.status==='unobtainable'?'<p class="warm">PoB помечает предмет как недоступный для получения.</p>':''}
    ${a.status==='unknown'&&!wiki?.method?'<p>Источник получения в этом снимке не указан.</p>':''}
    ${wiki?`<div class="mtop" id="wikiDrop">
      <p>${src(wiki.url,'PoE 2 Wiki')} · ${esc(String(wiki.revisedUtc).slice(0,10))}</p>
      ${wiki.method?`<p>${esc(methods[wiki.method]||wiki.method)}${wiki.source?' · '+esc(wikiLabels[wiki.source]||wiki.source):''}${wiki.area?' · '+esc(wiki.area):''}</p>`:''}
      ${wiki.inputs?.length?`<p>${wiki.method==='corruption'?'Один из вариантов · ':'Потребуется · '}${wiki.inputs.map(esc).join(' · ')}</p>`:''}
      ${wiki.dropLevel!=null?`<p>Уровень выпадения по данным вики · ${num(wiki.dropLevel)}</p>`:''}
      <p class="small">Версия статьи может отличаться от текущего патча. Проверь условия по ссылке.</p>
    </div>`:''}
    ${a.requiredLevel!=null?`<p>Уровень для экипировки · ${num(a.requiredLevel)}</p>`:''}
    ${a.dropLevel!=null?`<p>Уровень выпадения по таблице · ${num(a.dropLevel)}</p>`:''}
    ${(a.sources||[]).map(row=>`<p>${row.kind==='transformation'?'Возможное превращение через Verisium из':'Источник'} · ${src(row.url,row.name)}
      ${row.area?' · '+esc(row.area):''}${row.condition&&row.kind!=='transformation'?' · '+esc(row.condition):''}</p>`).join('')}
    ${a.leagues?.length?`<p>Лиги · ${a.leagues.map(esc).join(' · ')}</p>`:''}
    ${(a.bases||[]).map(b=>`<p>${src(b.url,b.name)}${b.condition?' · '+esc(b.condition):''}
      ${b.dropLevel==null||a.dropLevel===b.dropLevel?'':' · Уровень выпадения базы · '+num(b.dropLevel)}
      ${b.releaseState?' · '+esc(b.releaseState):''}${b.hidden?' · Скрытая запись':''}</p>`).join('')}
    <p class="small">Уровень базы не гарантирует выпадение уникального предмета. ${a.url?src(a.url,'Данные предмета'):''}</p>
  </section>`
}
function factSummary(node){
  const p=node.props,escLink=(key,title)=>`<a class="link" href="${go(key,sid)}">${esc(title)} ↗</a>`
  if(node.kind==='external_effect'||node.kind==='external_gem')return `<div class="note">RePoE ${esc(p.externalVersion)} · ${esc(p.effectId||p.gameId)}<br>${esc(p.data.active_skill?.description||p.data.base_item?.release_state||'Значения см. в исходных данных.')}<br>Наличие записи не гарантирует расчёт эффекта в PoB.</div>`
  if(node.kind==='game_mod')return `<p class="note">${esc(p.domain)} · ${esc(p.generation_type)} · уровень ${p.required_level} · RePoE ${esc(p.externalVersion)}<br>${esc(p.text||'Текст в таблице не указан')}<br>${p.stats.map(s=>escLink('stat:'+s.id,s.id)+' · '+num(s.min)+' … '+num(s.max)).join('<br>')}</p>`
  if(node.kind==='game_base')return `<p class="note">RePoE ${esc(p.externalVersion)} · ${esc(p.item_class)} · ${esc(p.release_state)}<br>${esc(p.baseTypeId)}<br>Уровень выпадения по таблице · ${num(p.drop_level)}. Наличие записи не гарантирует выпадение в лиге.</p>`
  if(node.kind==='world_record')return `<p class="note">RePoE ${esc(p.export)} · ${esc(p.id)} · уровень ${p.area_level} · групп монстров ${num(p.packIds.length)}<br>${p.has_waypoint?'Есть путевая точка.':''} Связи зон в таблице не учитывают квестовые условия.</p>`
  if(node.kind==='spectre'||node.kind==='minion'){
    const external=node.links.filter(l=>l.rel==='EXACT_EFFECT_ID')
    return `<p class="note">Умений в списке · ${num(p.skillList.length)}. Без определения в PoB · ${num(p.unresolvedSkills?.length||0)}. По ID в RePoE · ${num(external.length)}.${external.length?'<br>'+external.map(l=>escLink(l.id,l.name)).join(' · '):''}</p>`
  }
  if(node.kind==='mod'){
    const ref=node.links.find(l=>l.rel==='MOD_IDENTITY')
    if(ref)return `<p class="note">${esc(p.type||p.pool)} · уровень PoB ${p.level} · ${escLink(ref.id,'Диапазоны и ID характеристик')}${ref.props.levelAgrees?'':'<br>Уровень в таблице RePoE отличается · '+ref.props.externalLevel}</p>`
  }
  if(node.kind==='catalog')return `<p class="note">PoE2DB · ${esc(p.observed_utc.slice(0,10))} · версия ${esc(p.patch)}<br>${Object.entries(p.counts).map(([k,v])=>esc(({nodes:'Узлы',starts:'Стартовые точки',maps:'Записи карт',tiers:'Тиры',recipes:'Рецепты',mods:'Модификаторы'})[k]||k)+' · '+num(v)).join(' / ')}</p>`
  if(node.kind==='atlas_map')return `<p class="note">Боссы · ${p.bosses.map(x=>esc(x.name)).join(', ')||'в каталоге не указаны'}<br>${p.stats.map(esc).join('<br>')}<br>Записей в каталоге · ${p.listings}. Связь с зоной PoB основана на названии.</p>`
  if(node.kind==='monster_level')return `<p class="note">Уровень ${p.level} · здоровье ${num(p.monsterLifeTable)} · броня ${num(p.monsterArmourTable)} · уклонение ${num(p.monsterEvasionTable)} · точность ${num(p.monsterAccuracyTable)}<br>До применения множителей конкретного монстра и зоны.</p>`
  if(node.kind==='waystone'||node.kind==='device_recipe')return `<p class="note">${esc(p.area||'Карта')} · уровень области ${num(p.level)}</p>`
  if(node.kind==='encounter')return textLink(p.url,'Карточка босса')
  if(node.kind==='stat_line'){
    const status={absent:'Точной строки нет в кеше PoB.',parsed:'В кеше PoB есть разбор этой строки.',partial:'PoB разобрал строку частично.',unparsed:'В кеше PoB строка осталась без разбора.'}
    return `<p class="note">${status[p.cache]} Совпадений с шаблонами по тексту — ${p.templateCandidates}. Для выбора ID требуется контекст конкретного источника.</p>`
  }
  if(node.kind==='stat_description')return `<p class="note">ID · ${p.stats.map(k=>escLink('stat:'+k,k)).join(' · ')}</p>`
  if(node.kind==='db_card')return `<p class="note">Наблюдение PoE2DB от ${esc(p.observed_utc.slice(0,10))} · ${esc(p.baseTypeId)}<br>${p.mods.map(m=>esc(m.family)+' · '+esc(m.text)).join('<br>')}${p.skills?.length?'<br>Умения · '+p.skills.map(esc).join(', '):''}</p>`
  if(node.kind==='base'){
    const verified=node.links.filter(l=>l.rel==='VERIFIED_IMPLICIT_STAT')
    const card=node.links.find(l=>l.rel==='VERIFIED_BASE_ID')
    return `<div class="note">${p.implicit?esc(p.implicit):'Встроенное свойство не указано.'}
      ${card?`<div class="proof">ID базы и название подтверждены · ${escLink(card.id,'карточка PoE2DB')}</div>`:''}
      ${verified.length?verified.map(l=>`<div class="proof">${escLink(l.id,l.name)} · ${esc(l.props.scope)} ${esc(l.props.value)} · ${textLink(l.source,'PoE2DB')}</div>`).join(''):
        p.implicit?'<br>В этом снимке нет независимого подтверждения ID свойства.':''}</div>`
  }
  return ''
}
function edgeDetails(l){
  const text=Object.entries(l.props).map(([k,v])=>k+' = '+(typeof v==='object'?JSON.stringify(v):v)).join(' · ')
  if(!text)return ''
  return `<br><small>${esc(text.length>170?text.slice(0,167)+'…':text)}</small>`
}
async function coverage(parts,req){
  const s=data.snapshots.find(x=>x.sid===+parts[1])||cur
  const stamp=new Date(s.observed_utc).toLocaleDateString('ru-RU')
  main.innerHTML=`<div class="bet auditHead">
    <div><div class="eyebrow">PoE 2 &nbsp; / &nbsp; Снимок от ${stamp}</div><h1>Данные игры</h1></div>
    <select aria-label="Снимок" id="auditVersion">${data.snapshots.map(v=>`<option value="${v.sid}" ${s.sid===v.sid?'selected':''}>PoE ${v.patch} · PoB ${v.pob}</option>`).join('')}</select>
    </div>
    <div class="flex auditLinks">
      <a class="btn main" target="_blank" rel="noopener" href="/map?sid=${s.sid}">Карта связей ↗</a>
      <a class="btn" href="#graph/${s.sid}">Поиск по графу</a>
      <a class="btn" href="#changes">Сравнение версий</a>
    </div>
    ${s.counts.skill?`<details class="auditExamples"><summary>Примеры в графе</summary>
       <div class="flex">${s.counts.db_card?`<a class="link" href="${go('base:Rippled Longsword',s.sid)}">Сверка с PoE2DB ↗</a>`:''}
       <a class="link" href="${go('skill:ArcPlayer',s.sid)}">Умение Arc ↗</a>
       <a class="link" href="${go('mod:IncreasedLife1',s.sid)}">Модификатор Life ↗</a></div>
      </details>`:'<p class="sub">Архив содержит только дерево персонажа.</p>'}
    <div class="auditIntro"><div><small>Узлы</small><strong>${num(s.nodes)}</strong></div><div><small>Связи</small><strong>${num(s.edges)}</strong></div><div><small>Файлы описаний</small><strong id="auditFiles">…</strong></div></div>
    <div class="bet auditHead"><h2>Покрытие данных</h2>
      <a class="link" href="/api/coverage?sid=${s.sid}&amp;all=1" download="audit-${s.sid}.json">Скачать все пропуски · JSON ↓</a></div>
    <div id="auditReport"><p class="sub" role="status">Проверяю связи в снимке графа…</p></div>`
  $('#auditVersion').onchange=e=>{location.hash='#coverage/'+e.target.value}
  let a
  try{a=await api('coverage',{sid:s.sid})}
  catch{
    if(req!==view)return
    $('#auditFiles').textContent='—'
    $('#auditReport').innerHTML='<div class="flex mtop"><p role="alert">Не удалось загрузить отчёт.</p><button class="btn" id="auditRetry">Повторить</button></div>'
    $('#auditRetry').onclick=()=>coverage(parts,req)
    return
  }
  if(req!==view)return
  $('#auditFiles').textContent=num(a.sourceFiles)
  const examples=rows=>rows.map(r=>`<a class="link" href="${go(r.id,s.sid)}">${esc(r.name)} ↗</a>`).join(' · ')
  const groups=[...new Set(a.checks.map(x=>x.group))]
  const proof=a.verification
  const total=field=>num(Object.values(proof.lua).reduce((sum,r)=>sum+r[field],0))
  const selfTest=proof?`<details class="proofRun"><summary>${proof.failures.length?'Самопроверка выявила ошибки':proof.tests?'Самопроверка пройдена':'Целостность проверена'} · ${esc(new Date(proof.verified_utc).toLocaleString('ru-RU'))}</summary>
    <p class="sub">Сводка последнего запуска для базы, включавшей этот снимок. Проверены SQLite, внешние ключи и контрольные суммы SHA-256.</p>
    ${proof.tests?`<p>Запущено тестов · ${num(proof.tests.run)}. Ошибок и сбоев · ${num(proof.tests.failures+proof.tests.errors)}. Пропущено · ${num(proof.tests.skipped)}.</p>`:''}
    ${proof.lua?`<p>С Lua из трёх версий PoB сверено ${total('pairs')} пар «умение и поддержка» и ${total('values')} значений характеристик.</p>`:''}
    ${proof.failures.map(e=>`<p>${esc(e)}</p>`).join('')}
    <a class="link" href="/api/verification?sid=${s.sid}" download="verification.json">Скачать отчёт о проверке</a></details>`:'<p class="small">Для этого снимка нет отчёта. Команда verify.cmd проверяет базу, код и расчёты PoB.</p>'
  function renderCheck(r){
    const line=`<span>${esc(r.title)}</span><b>${num(r.linked)} / ${num(r.total)}</b>`
    const external=r.externalConfirmed?`<p>Совпали все нужные ID во внешнем источнике · ${num(r.externalConfirmed)}. Осталось без подтверждения · ${num(r.unresolved)}. Для расчёта по-прежнему нужна формула PoB.</p>`:''
    return r.gaps?`<details><summary>${line}</summary><p>Пропусков в источнике · ${num(r.gaps)}</p>${external}${examples(r.examples)}</details>`:`<div class="auditOK">${line}</div>`
  }
  function reconciliation(r){
    if(!r?.total)return ''
    const rules={
      archive_format:'Разметка или перенос строки в архиве',
      archive_ascendancy:'Описание восхождения в архиве',
      archive_owl_feathers:'Owl Feathers · прибавление единицы при отображении',
      archive_reservation:'Смена знака при отображении резерва',
      archive_pierce:'Пробитие в архивной версии',
      archive_pin_cap:'Предел Pin в архивной версии',
      archive_brinerot:'Описание Brinerot в архивной версии',
      coin_version_change:'Уровни монет изменились между версиями RePoE',
      archive_difference:'Архивные значения требуют подтверждения',
      coin_floor:'Уровни 0 и 1 дают одинаковый отбор предметов',
      coin_disabled:'Нулевой вес в обеих таблицах',
      coin_threshold:'Спорный порог монеты. Для крафта принят более строгий уровень PoB',
      energy_blade:'Один ID для двух вариантов Energy Blade',
      snare:'Совпадение ID в RePoE', brinerot_text:'Разные формулировки эффекта Brinerot',
      pin_cap:'Ограничение Pin в описании PoB', pierce_text:'Разные формулировки пробития',
      unused_boss:'Исключённая запись босса', unknown:'Нужна проверка источников'
    }
    return `<section class="panel" id="reconciliation"><div class="eyebrow">Сверка источников</div>
      <h2>Объяснено ${num(r.resolved)} из ${num(r.total)}</h2>
      <p class="sub">Спорных значений · ${num(r.uncertain)}. Без разбора · ${num(r.unreviewed)}. Исходные значения сохранены в отчёте.</p>
      ${[...r.groups].sort((a,b)=>Number(a.status==='resolved')-Number(b.status==='resolved')).map(g=>
        `<details class="mismatch" data-rule="${esc(g.rule)}"><summary class="${g.status==='resolved'?'':'warm'}">${esc(rules[g.rule]||rules.unknown)} · ${num(g.count)}</summary>
          ${g.rule==='coin_version_change'?'<p>В RePoE 1.0.0.2.8 уровни совпадали с PoB. В версии 1.0.0.4 у этих модификаторов указан уровень 1. Крафт в приложении использует пороги PoB. Реальный порог в игре не подтверждён.</p>':''}
          ${examples(g.examples)}
          ${[...new Set((r.records||[]).filter(x=>x.rule===g.rule).flatMap(x=>x.used?.sourceKeys||[]))].map(k=>{
            const src=r.sources?.[k]
            return src?`<p>${textLink(src.url,src.version+' · '+k)} · ${esc(src.utc)}</p>`:''
          }).join('')}</details>`).join('')}
      </section>`
  }
  function renderGroup(group){
    const checks=a.checks.filter(r=>r.group===group)
    const gaps=checks.filter(r=>r.gaps).length
    return `<details class="auditSection"><summary><span>${esc(group)}</span><b class="${gaps?'warm':'add'}">${gaps?'С пропусками · '+gaps+' из '+checks.length:'Все связи найдены'}</b></summary>
      <div>${checks.map(renderCheck).join('')}</div></details>`
  }
  $('#auditReport').innerHTML=`<p class="sub">Строк с пропусками · ${num(a.checks.filter(r=>r.gaps).length)} из ${num(a.checks.length)}. Раскрой раздел и выбери строку, чтобы увидеть примеры.</p>
    ${selfTest}
    <div class="auditGrid mtop">
    <div class="stack">
    <section class="panel"><h3>Проверки по разделам</h3>${groups.map(renderGroup).join('')}</section>
    ${s.sid===cur.sid?`<details class="panel" id="ruleReview"><summary>Разобрать пробелы в механиках</summary>
      <p class="sub">В списке указаны умение, набор характеристик и входной ID. Один ID может участвовать в нескольких расчётах.</p>
      <form class="flex"><input type="search" aria-label="ID умения или свойства" placeholder="skill:ArcPlayer" maxlength="512">
        <button class="btn">Найти по ID</button></form>
      <div id="rulePages"></div></details>`:''}
    </div>
    <div class="stack">
      ${reconciliation(a.reconciliation)}
      ${a.repoeDifferences?.length?`<section class="panel"><div class="eyebrow">PoB и RePoE</div><h2>Различия при совпадении ID · ${num(a.repoeDifferences.reduce((sum,x)=>sum+x.count,0))}</h2>
        <p class="sub">Слева значение из PoB, справа из RePoE. Сравниваем требуемый уровень модификатора и название базы. Для каждого различия доступны обе записи.</p>
        <details><summary>Посмотреть различия</summary>${a.repoeDifferences.map(x=>`<details class="mismatch"><summary>${x.field==='level'?esc(x.pool)+' · ур. ':''}${esc(x.pob)} → ${esc(x.external)} · ${num(x.count)}</summary>
          ${x.examples.map(r=>`<p>${esc(r.name)}<br><a class="link" href="${go(r.id,s.sid)}">PoB ↗</a> · <a class="link" href="${go(r.other,s.sid)}">RePoE ↗</a></p>`).join('')}</details>`).join('')}</details></section>`:''}
      ${a.discrepancies.length?`<section class="panel"><div class="eyebrow">PoB и PoE2DB</div><h2>Расхождения · ${num(a.discrepancies.length)}</h2>
        <p class="sub">Сравнение названий, свойств и списков боссов. Разница формулировок может оказаться редакторской правкой.</p>
        <details><summary>Посмотреть расхождения</summary>${a.discrepancies.map(x=>`<details class="mismatch"><summary>${esc(x.name)}</summary>
          <p><a class="link" href="${go(x.id,s.sid)}">PoB ↗</a><br>${x.pob.map(esc).join('<br>')||'Не указано'}</p>
          <p><a class="link" href="${go(x.other,s.sid)}">PoE2DB ↗</a><br>${x.external.map(esc).join('<br>')||'Не указано'}</p></details>`).join('')}</details></section>`:''}
      ${s.counts.stat_line?`
      <section class="panel"><div class="eyebrow">Предметы и пассивки</div><h2>Совпадения по тексту</h2>
      <p class="sub">Сравниваем уникальные строки со справочниками общих и пассивных свойств. Даже единственное совпадение остаётся кандидатом.</p>
      ${a.templates.map((t,i)=>`<details class="auditRow"><summary><span>${['Нет совпадения','Один шаблон','Несколько шаблонов'][i]}</span><b>${num(t.count)}</b></summary>${examples(t.examples)}</details>`).join('')}
      <p class="sub">В кеше PoB полностью разобрано ${num(a.cache.parsed||0)} строк. Частично — ${num(a.cache.partial||0)}, без разбора — ${num(a.cache.unparsed||0)}. Для ${num(a.cache.absent||0)} строк в кеше нет точной записи.</p></section>
      <section class="panel"><div class="eyebrow">Ограничения</div><h2>За пределами снимка</h2>
      <p class="sub">В самом PoB без определения эффекта остались ${num(a.missingGemEffects)} связей камней и ${num(a.missingSpectreSkills)} связей призраков. ${s.counts.external_effect?'Соответствия в RePoE показаны отдельно. Наличие ID не гарантирует поддержку формулы в PoB.':'Часть логики задана в коде PoB.'}</p>
      <p class="sub">${s.counts.db_card?'Свойства PoE2DB сверены по карточкам на момент наблюдения.':'Для этой версии нет карточек баз PoE2DB.'} В графе нет полной таблицы выпадения предметов. <a class="link" href="#market">Цены и мета</a> хранятся отдельно.</p>
      `: '<section class="panel"><h2>Архив дерева</h2><p class="sub">Другие игровые данные в этот снимок не входят.</p>'}
      ${textLink(data.repo+'/tree/'+s.revision,'Ревизия PoB '+s.revision.slice(0,7))}</section>
    </div></div>`
  const review=$('#ruleReview')
  if(!review)return
  const names={invalid:'Ошибка аргументов',flag:'Флаг PoB',code:'Правило в другом наборе',empty:'Пустое объявление',missing:'Нет подтверждения'}
  const evidenceLabels={values:'Входные числа',corroborated:'Сверено с RePoE',conflicts:'Значения расходятся',
    described:'С описанием',inherited:'Передача GlobalEffect',contextFlags:'Флаг в наборе',
    implicit:'Единица по умолчанию',unknown:'Без расшифровки',displayOnly:'Только отображение',
    handled:'Обработка в коде',overrides:'Заменяет общее правило',reference:'Есть пример в другом наборе'}
  const box=$('#rulePages'), input=review.querySelector('input')
  let page=0
  async function load(key='',offset=0){
    const request=++page
    box.textContent='Проверяю правила…'
    try{
      const result=await api('mechanic-review',{sid:s.sid,key,offset})
      if(req!==view||request!==page)return
      if(!result.available){box.textContent='Для этой версии нет разбора.';return}
      const filters=Object.entries(result.counts).map(([k,n])=>
        `<button type="button" class="btn" aria-pressed="${key===k}" data-kind="${esc(k)}">${names[k]} · ${num(n)}</button>`).join('')
      box.innerHTML=`<div class="flex mtop">${filters}<button class="btn" data-kind="">Все</button></div>
        <p class="small">Совпадение чисел не доказывает формулу. Одна строка может иметь несколько подтверждений.</p>
        <div class="flex mtop">${Object.entries(result.evidence||{}).map(([k,n])=>
          `<button type="button" class="btn" aria-pressed="${key===k}" data-kind="${esc(k)}">${esc(evidenceLabels[k]||k)} · ${num(n)}</button>`).join('')}</div>
        <p class="small" role="status">Найдено · ${num(result.matched)}${result.matched?` · ${num(offset+1)}–${num(offset+result.rows.length)}`:''}</p>
        ${result.rows.map(r=>`<details class="mismatch"><summary>${esc(r.effectName||names[r.kind])} · ${esc(r.name)}</summary>
          <p>${esc(r.detail)}</p>
          ${r.referenceText?`<p>Пример из другого набора · ${esc(r.referenceText)}. Применимость к этому эффекту не подтверждена.</p>`:''}
          ${r.meaning?`<p>${esc(r.meaning)}</p>`:''}
          ${r.valueText?`<p class="small">${esc(r.valueText)}</p>`:''}
          <div class="flex">
            ${r.inputSource?textLink(r.inputSource,'Входные данные'):''}
            ${r.referenceSource?textLink(r.referenceSource,'Другой набор'):''}
            ${r.handlerSource?textLink(r.handlerSource,'Обработка в PoB'):''}
            ${r.meaningSource?textLink(r.meaningSource,'Описание'):''}
            ${r.mergeSource?textLink(r.mergeSource,'GlobalEffect'):''}
            ${r.flagSource?textLink(r.flagSource,'Флаг PoB'):''}
            ${r.formulaSource?textLink(r.formulaSource,'CalcTools'):''}
            ${r.externalSource?textLink(r.externalSource,'RePoE'):''}
          </div>
          <div class="flex">${r.effect?`<a class="link" href="${go(r.effect,s.sid)}">${esc(r.effectName)} ↗</a>`:''}
          ${r.statSet?`<span>Набор ${num(r.statSet)} · ${esc(r.label||'')}</span>`:''}
          ${r.rule?`<a class="link" href="${go(r.rule,s.sid)}">Правило ↗</a>`:''}
          ${r.source?textLink(r.source,'Источник'):''} ${r.proof?textLink(r.proof,'Проверка'):''}</div></details>`).join('')}
        <div class="flex mtop">${offset?'<button class="btn" id="rulePrev">Назад</button>':''}
        ${result.more?'<button class="btn" id="ruleNext">Дальше</button>':''}</div>`
      box.querySelectorAll('[data-kind]').forEach(b=>b.onclick=()=>{input.value='';load(b.dataset.kind)})
      function turn(next){load(key,next);review.scrollIntoView({block:'start'})}
      if($('#rulePrev'))$('#rulePrev').onclick=()=>turn(Math.max(0,offset-40))
      if($('#ruleNext'))$('#ruleNext').onclick=()=>turn(offset+result.rows.length)
    }catch(err){
      if(request===page){box.textContent=err.message;page=0}
    }
  }
  review.ontoggle=()=>{if(review.open&&!page)load()}
  review.querySelector('form').onsubmit=e=>{e.preventDefault();load(input.value.trim())}
}
