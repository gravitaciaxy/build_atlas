'use strict'
;(()=>{
  const names={
    Currency:'Валюта',Fragments:'Фрагменты',Abyss:'Кости Бездны',UncutGems:'Неогранённые камни',
    LineageSupportGems:'Камни родословной',Essences:'Эссенции',SoulCores:'Ядра душ',
    Idols:'Идолы',Runes:'Руны',Ritual:'Знамения',Expedition:'Экспедиция',
    Delirium:'Жидкие эмоции',Breach:'Катализаторы',Verisium:'Веризий',Forgemarks:'Метки',
    UniqueWeapons:'Уникальное оружие',UniqueArmours:'Уникальная броня',UniqueAccessories:'Аксессуары',
    UniqueFlasks:'Флаконы',UniqueCharms:'Обереги',UniqueJewels:'Самоцветы',
    UniqueSanctumRelics:'Реликвии',UniqueTablets:'Уникальные таблички',PrecursorTablets:'Таблички предтеч'
  }
  const historyKey='build-atlas:build-history:1.0'
  const stamp=t=>new Date(t).toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'short',timeZone:'UTC'})+' UTC'
  const val=v=>v==null?'—':Number(v).toLocaleString('ru-RU',{maximumSignificantDigits:5})
  const sign=v=>v==null?'—':(v>0?'+':'')+val(v)
  const link=(name,id,sid)=>id?`<a class="link" href="${go(id,sid)}">${esc(name)} ↗</a>`:esc(name)
  const opt=(value,text,selected)=>`<option value="${esc(value)}" ${selected?'selected':''}>${esc(text)}</option>`
  const cls=n=>n>0?'add':n<0?'remove':'muted'
  const tabs={prices:'Цены',meta:'Мета',guides:'Гайды',builds:'История билдов'}
  function spark(trend){
    const points=trend.filter(x=>x!=null)
    if(points.length<2)return '—'
    const lo=Math.min(...points),hi=Math.max(...points)
    const xy=(x,i)=>`${3+i*68/(trend.length-1)} ${hi===lo?13:23-(x-lo)*20/(hi-lo)}`
    const path=trend.map((x,i)=>x==null?'':(trend[i-1]==null?'M':'L')+xy(x,i)).join(' ')
    const dots=trend.map((x,i)=>x==null?'':`<circle cx="${xy(x,i).split(' ')[0]}" cy="${xy(x,i).split(' ')[1]}" r="1.7"/>`).join('')
    const tip=trend.map(x=>x==null?'—':val(x)+'%').join(' → ')
    return `<span class="market-spark ${cls(points.at(-1))}" title="${tip}" aria-label="${tip}">
      <svg viewBox="0 0 74 26" aria-hidden="true"><path d="${path}" fill="none" stroke="currentColor" stroke-width="1.8"/>${dots}</svg>${sign(points.at(-1))}%</span>`
  }

  function priceTable(root,a){
    const cats=Object.keys(a.groups), all=cats.flatMap(cat=>a.groups[cat].rows.map(r=>({...r,cat})))
    const count=all.filter(r=>r.node).length,unit=a.groups.Currency.unit
    const recent=all.filter(r=>r.cat==='Currency'&&['chaos','exalted'].includes(r.id)&&r.value)
    root.innerHTML=`<div class="market-summary">
      <div><small>Позиции</small><b>${num(all.length)}</b></div>
      <div><small>Связаны с графом</small><b>${num(count)}</b></div>
      ${recent.map(r=>`<div><small>1 ${esc(unit)} в ${esc(r.id)}</small><b>≈ ${val(a.groups.Currency.rates[r.id]??1/r.value)}</b></div>`).join('')}
      </div>
      <div class="panel mtop">
      <div class="flex market-filters">
        <input id="mkSearch" type="search" aria-label="Название или база" placeholder="Название или база">
        <select id="mkGroup" aria-label="Категория">${opt('','Все категории')}
          ${cats.map(c=>opt(c,names[c]+' · '+a.groups[c].rows.length)).join('')}</select>
        <select id="mkSort" aria-label="Сортировка">
          <option value="default">По категории</option><option value="asc">Сначала дешевле</option>
          <option value="desc">Сначала дороже</option><option value="name">По названию</option></select>
        <div class="flex market-switches">
          <label><input id="mkGap" type="checkbox" class="tick"> Без связи с графом</label>
          ${a.before?'<label><input id="mkChanged" type="checkbox" class="tick"> Цена изменилась</label>':''}
        </div>
      </div>
      <div class="bet market-counts"><p id="mkTotal" aria-live="polite"></p><p id="mkCompared"></p></div>
      <p class="sub market-legend">${a.before?'Разница между снимками рассчитана в '+esc(unit)+'.':'Нет более раннего снимка этой лиги.'} График показывает отдельную динамику poe.ninja, для биржи — по самой активной паре.</p>
      <div class="market-scroll"><table><thead><tr>
        <th>Название и база</th><th>Цена · ${esc(unit)}</th>${a.before?'<th>Между снимками</th>':''}
        <th>Объём / лоты</th><th>Тренд poe.ninja</th><th>Источник</th>
      </tr></thead><tbody id="mkRows"></tbody></table></div>
      <div id="mkMore" class="mtop"></div>
      <p class="sub">На бирже указан объём в ${esc(unit)}. Для предметов из тайников показано число предложений.
        Оценка цены не учитывает конкретные значения модификаторов.</p>
      <p class="sub">Наведи курсор на график, чтобы увидеть ряд значений.</p>
      <details class="mtop"><summary>Проверка данных по категориям</summary>
      <p>Связь с графом требует одного совпадения имени и типа. У уникальных предметов сверяется также база.
         Пустая связь может означать другой вариант или отсутствие подходящей записи в PoB.</p>
      ${cats.map(c=>{const g=a.groups[c];return `<p>${textLink(g.source,names[c])} · ${stamp(g.observed)} · связь с графом ${g.linked} / ${g.rows.length}
        ${g.missing.length?`<br>Без новой цены · ${g.missing.map(esc).join(', ')}`:''}</p>`}).join('')}</details>
      </div>`
    const narrow=window.matchMedia('(max-width:760px)')
    let expanded=false
    function render(limit=narrow.matches?8:40){
      const q=$('#mkSearch').value.toLowerCase().trim(),cat=$('#mkGroup').value,order=$('#mkSort').value
      const gap=$('#mkGap').checked,changed=$('#mkChanged')?.checked
      const matches=all.filter(r=>(!cat||r.cat===cat)&&(!gap||!r.node)&&(!changed||r.change)&&
        [r.name,r.base,r.id,r.variant].join(' ').toLowerCase().includes(q))
      if(order==='name')matches.sort((x,y)=>x.name.localeCompare(y.name))
      if(order==='asc'||order==='desc')matches.sort((x,y)=>x.value==null?1:y.value==null?-1:(x.value-y.value)*(order==='asc'?1:-1))
      $('#mkTotal').textContent=matches.length?`Показано ${num(Math.min(limit,matches.length))} из ${num(matches.length)}`:'Ничего не найдено. Измени запрос или фильтры.'
      if(a.before){
        const diff=matches.filter(r=>r.change!=null)
        const same=diff.filter(r=>r.change===0).length
        $('#mkCompared').textContent=`Изменились · ${num(diff.length-same)}  /  Без изменений · ${num(same)}  /  Без сравнения · ${num(matches.length-diff.length)}`
      }
      $('#mkRows').innerHTML=matches.slice(0,limit).map(r=>{
        const group=a.groups[r.cat],base=[r.base,r.variant,r.corrupted?'осквернено':''].filter(Boolean).join(' · ')
        return `<tr><td>${link(r.name,r.node,a.sid)}<small>${esc(base||names[r.cat])}</small></td>
          <td data-label="Цена · ${esc(unit)}"><b>${val(r.value)}</b></td>
          ${a.before?`<td data-label="Между снимками" class="${cls(r.change)}">${r.change!=null?sign(r.change)+'%':r.added?'Новое':'—'}<small>${r.before!=null?'было '+val(r.before):''}</small></td>`:''}
          <td data-label="${r.listings!=null?'Предложения':'Объём'}">${val(r.listings??r.volume)}<small>${r.listings!=null?'лотов':esc(unit)}</small>
            ${r.priorListings!=null&&r.priorListings!==r.listings?`<small>было ${num(r.priorListings)}</small>`:''}</td>
          <td data-label="Тренд poe.ninja">${spark(r.trend)}${r.pair?`<small>Пара с ${esc(r.pair)}</small>`:''}</td>
          <td>${textLink(group.source,'poe.ninja')}<small>${stamp(group.observed)}</small></td></tr>`
      }).join('')
      $('#mkMore').innerHTML=matches.length>limit?'<button class="btn">Показать ещё</button>':''
      if(matches.length>limit)$('#mkMore button').onclick=()=>{expanded=true;render(limit+(narrow.matches?8:50))}
    }
    for(const id of ['#mkSearch','#mkGroup','#mkSort','#mkGap','#mkChanged'])if($(id))$(id).oninput=()=>{expanded=false;render()}
    const resize=()=>{if(root.isConnected&&!expanded)render()}
    narrow.addEventListener('change',resize)
    window.addEventListener('hashchange',()=>narrow.removeEventListener('change',resize),{once:true})
    // Farming advice can deep-link to a category of the local price snapshot.
    const group=new URLSearchParams(location.hash.split('?')[1]).get('group')
    if(cats.includes(group))$('#mkGroup').value=group
    render()
  }

  function meta(root,a){
    if(!a.meta.length){root.innerHTML='<p class="note">Для этой лиги сводок пока нет.</p>';return}
    const skills=a.meta.filter(m=>m.usage.length).at(-1)
    root.innerHTML=`<p class="note">Доли восхождений в опубликованных выборках poe.ninja. Размеры выборок различаются.
      Изменение в процентных пунктах рассчитано только для общих строк соседних сводок. Популярность не измеряет урон или выживаемость.</p>
      <div class="market-grid mtop">${a.meta.map((m,i)=>`<section class="panel">
        <div class="eyebrow">${stamp(m.observed)}</div><h2>${num(m.sample)} персонажей</h2>
        <p class="sub">Сводка ${textLink(m.source,m.publisher)}${i?' · разница в п. п.':''}</p>
        <div class="mtop">${m.rank.map(r=>`<div class="market-rank">
          ${link(r.name,r.node,a.sid)}<b>${val(r.share)}%</b>
          ${i?`<span class="${cls(r.delta)}">${sign(r.delta)}</span>`:''}
          <div class="market-bar"><i style="width:${r.share}%"></i></div></div>`).join('')}</div>
      </section>`).join('')}</div>
      ${skills?`<div class="panel mtop"><h2>Умения в опубликованной выборке</h2>
      <p class="sub">${textLink(skills.source,skills.publisher)} · ${stamp(skills.observed)} · ${num(skills.sample)} персонажей всех классов.
       У одного персонажа может быть несколько умений.</p>
      <div class="market-grid mtop">${['main','spirit'].map(t=>`<section>
        <h3>${t==='main'?'Основные умения':'Умения духа'}</h3>
        <table>${skills.usage.filter(r=>r.type===t).map(r=>`<tr><td>${link(r.name,r.node,a.sid)}</td>
          <td>${num(r.count)}</td><td>${num(Math.round(r.count/skills.sample*10000)/100)}%</td></tr>`).join('')}</table>
      </section>`).join('')}</div></div>`:''}`
  }

  function publicGuidePicker(root,a){
    const all=a.publicGuides||[]
    const classes=[...new Set(all.map(g=>g.className))].sort()
    if(!classes.length)return
    const active=window.personalExport?.().className
    root.innerHTML=`<div class="bet"><h2>Сравнение билдов</h2>
      <label>Класс <select id="mkHero">${classes.map(c=>opt(c,c,c===active)).join('')}</select></label></div>
      <p class="sub">Деревья из опубликованных гайдов для версии 1.0. Дата относится к гайду. Снимок цен не меняет дерево.</p>
      <div id="mkPair"></div><div id="mkTrees"></div>`
    const hero=$('#mkHero')
    function choose(){
      const rows=all.filter(g=>g.className===hero.value)
      const title=g=>g.ascendancy+' · '+g.skill+' · '+g.author
      const count=Math.min(rows.length,2)
      $('#mkPair').innerHTML=`<div class="market-grid">${rows.slice(0,count).map((_,i)=>
        `<label>Вариант ${i+1}<select>${rows.map((g,j)=>opt(j,title(g),i===j)).join('')}</select></label>`).join('')}</div>`
      const fields=[...$('#mkPair').querySelectorAll('select')]
      function draw(){
        const pair=fields.map(field=>rows[Number(field.value)])
        const [x,y]=pair
        const both=y&&x!==y
        const common=(a,b)=>a.filter(k=>b.includes(k))
        const shared=both?common(x.nodes,y.nodes):[]
        const gems=both?common(x.gems.map(g=>g.name),y.gems.map(g=>g.name)):[]
        const nodes=both?common(x.notables.map(n=>n.id),y.notables.map(n=>n.id)):[]
        const links=(rows,highlight)=>rows.map(r=>`<span class="${highlight(r)?'add':''}">${highlight(r)?'✓ ':''}${link(r.name,r.id,a.sid)}</span>`).join(' · ')
        $('#mkTrees').innerHTML=`${both?`<p class="note mtop">Общих узлов · ${num(shared.length)}. Общих камней · ${num(gems.length)}. Совпадения отмечены галочкой.</p>`:''}
          <div class="market-grid mtop">${[...new Set(pair)].map(g=>`<article class="panel">
            <div class="eyebrow">${esc(g.ascendancy)} · ${levelText(g.level)} · ${esc(g.date)}</div>
            <h2>${gameIcon('skill',g.skill,'lvGuideSkill')} ${link(g.skill,g.skillId,a.sid)}</h2>
            ${textLink(g.url,g.author)}
            <h3 class="mtop">Камни в билде</h3><p>${links(g.gems,r=>gems.includes(r.name))||'—'}</p>
            <details class="mtop"><summary>Значимые и ключевые узлы · ${num(g.notables.length)}</summary>
              <p>${links(g.notables,r=>nodes.includes(r.id))||'—'}</p></details>
            <details class="mtop"><summary>Экипировка из гайда</summary><p>${g.items.map(esc).join(' · ')||'—'}</p></details>
          </article>`).join('')}</div>`
        $('#mkStages').hidden=hero.value!=='Duelist'
      }
      fields.forEach(f=>f.onchange=draw)
      draw()
    }
    hero.onchange=choose
    choose()
  }
  function guides(root,a){
    const skills=a.meta.filter(m=>m.usage.length).at(-1)
    const supportLinks=stage=>stage.groups.map(([active,...supports])=>{
      const g=stage.links[active], usage=skills?.usage.find(r=>r.name===active)
      return `<div class="market-gem">${gameIcon('skill',active,'lvGuideSkill')}<b>${link(active,g.node,a.sid)}</b>
        ${g.level>0?`<span class="small"> · от ур. ${g.level}</span>`:''}
        ${supports.length?`<p>${supports.map(s=>gameIcon('skill',s,'lvSupportIcon')+link(s,stage.links[s].node,a.sid)).join(' · ')}</p>`:''}
        <p class="sub">${[g.setup,usage?num(usage.count)+' в выборке':''].filter(Boolean).map(esc).join(' · ')}</p></div>`
    }).join('')
    root.innerHTML=`<section id="mkPublic"></section><section id="mkStages" class="mtop">
      <h2>Прокачка Duelist по этапам</h2>
      <p class="note">Сравнение отдельных этапов из гайдов для Duelist. Уровни и требования к экипировке взяты из графа 1.0.
       Указаны цены только перечисленных уникальных предметов без осквернения. Переход на новое умение отражает совет автора.
       ${skills?`Частота относится ко всей лиге в выборке ${textLink(skills.source,skills.publisher)} от ${stamp(skills.observed)}.`:''}</p>
      <div class="market-grid mtop">${a.guides.map(guide=>`<section class="panel">
        <div class="bet"><h2>${esc(guide.author)}</h2>${link(guide.target,guide.node,a.sid)}</div>
        ${textLink(guide.source,'Гайд на Mobalytics')}
        ${guide.stages.map(stage=>`<h3 class="mtop">${esc(stage.title)}</h3>
          ${supportLinks(stage)}
          ${stage.priced.map(p=>`<div class="note mtop">${link(p.name,p.node,a.sid)} · ${esc(p.base)}
            <p>${p.quote?`${val(p.quote.value)} ${esc(p.quote.unit)} · ${num(p.quote.listings)} лотов · ${textLink(p.quote.source,'poe.ninja')}`:'Нет однозначной цены'}</p>
            ${p.node?'':'<p class="sub">В графе нет точного совпадения имени и базы.</p>'}</div>`).join('')}
          ${stage.priced.length>1&&stage.priced.every(p=>p.quote)?`<p class="mtop">Всего за указанные предметы · ${val(stage.priced.reduce((s,p)=>s+p.quote.value,0))} divine</p>`:''}`).join('')}
      </section>`).join('')}</div></section>`
    publicGuidePicker($('#mkPublic'),a)
  }


  function diffBuilds(old,now,a){
    function removed(first,second){
      const rest=[...second]
      return first.filter(x=>{
        const i=rest.indexOf(x)
        if(i<0)return true
        rest.splice(i,1)
        return false
      })
    }
    const ability=x=>x.groups.flatMap(([n,...supports])=>[n,...supports.map(s=>n+' + '+s)])
    const slots=[...new Set([...Object.keys(old.gear),...Object.keys(now.gear)])]
      .filter(s=>old.gear[s]!==now.gear[s])
    const added=removed(ability(now),ability(old)),gone=removed(ability(old),ability(now))
    const taken=removed(now.passives,old.passives),refunded=removed(old.passives,now.passives)
    const passive=id=>Object.hasOwn(a.passives,id)?link(...a.passives[id],a.sid):esc(id)
    const levels=[]
    now.groups.forEach((g,i)=>g.forEach((name,j)=>{
      const matches=old.groups.flatMap((v,k)=>v[0]===g[0]&&v.includes(name)?[k]:[])
      if(matches.length!==1||now.groups.filter(v=>v[0]===g[0]).length!==1)return
      const k=matches[0], before=old.levels?.[k]?.[old.groups[k].indexOf(name)], after=now.levels?.[i]?.[j]
      if(before&&after&&before.join('/')!==after.join('/'))levels.push(name+' '+before.join('/')+' → '+after.join('/'))
    }))
    return `<p>Уровень ${old.level} → ${now.level} · узлы дерева
      <span class="add">+${taken.length}</span> /
      <span class="remove">−${refunded.length}</span></p>
      ${taken.length?`<p>Взяты · ${taken.map(passive).join(', ')}</p>`:''}
      ${refunded.length?`<p>Сняты · ${refunded.map(passive).join(', ')}</p>`:''}
      <p class="sub">Изменения экипировки · ${slots.map(esc).join(', ')||'нет'}</p>
      ${levels.length?`<p>Уровень / качество · ${levels.map(esc).join(', ')}</p>`:''}
      ${added.length?`<p class="add">Добавлено · ${added.map(esc).join(', ')}</p>`:''}
      ${gone.length?`<p class="remove">Убрано · ${gone.map(esc).join(', ')}</p>`:''}`
  }
  function compareGuides(a,now,skill){
    if(now.class!=='Duelist')return ''
    const stages=a.guides.flatMap(g=>g.stages.map(s=>({g,s})))
    return `<h3 class="mtop">Сверка с гайдом</h3>
      <label>Этап<select id="mkStage">${stages.map(({g,s},i)=>opt(i,g.author+' · '+s.title,!i)).join('')}</select></label>
      ${stages.map(({g,s},i)=>{
        const found=s.groups.filter(([first])=>now.groups.some(group=>group[0]===first)).length
        const missing=s.priced.filter(p=>!Object.values(now.uniques||{}).some(([n,b])=>p.name===n&&p.base===b))
        return `<div data-stage="${i}" ${i?'hidden':''}>
          <p class="sub">${textLink(g.source,g.target)} · первые камни групп ${found} из ${s.groups.length}</p>
          ${s.groups.map(([first,...supports])=>{
            const groups=now.groups.filter(group=>group[0]===first)
            const need=s.links[first].level
            const absent=groups.length===1?supports.filter(n=>!groups[0].includes(n)):[]
            const issue=need>now.level?'требуется уровень '+need:!groups.length?'нет группы':
                groups.length>1?'несколько групп':absent.length?'нет поддержек · '+absent.join(', '):'совпадает'
            return `<p class="market-gem">${link(first,skill(first),a.sid)} · ${esc(issue)}</p>`
          }).join('')}
          ${missing.length?`<p class="sub">Не найдены среди уникальных предметов · ${missing.map(p=>esc(p.name)+' ('+esc(p.base)+')').join(', ')}</p>`:''}
          <p class="sub">Сверяются названия и уровень героя. Лишние камни, свойства вещей и другие требования здесь не проверяются.</p>
        </div>`
      }).join('')}`
  }
  function compareTree(a,now){
    const hero=now.class
    const refs=(a.publicGuides||[]).filter(g=>g.className===hero)
    if(!refs.length)return ''
    const owned=new Set(now.passives.map(String))
    const active=new Set(now.groups.map(group=>group[0]))
    const gems=new Set(now.groups.flat())
    const score=g=>(g.ascendancy===now.ascendancy?2:0)+(active.has(g.skill)?1:0)
    refs.sort((a,b)=>score(b)-score(a))
    return `<h3 class="mtop">Сравнение с деревом из гайда</h3>
      <label>Цель для ${esc(hero)}<select id="mkTree">${refs.map((g,i)=>opt(i,g.ascendancy+' · '+g.skill+' · '+g.author,i===0)).join('')}</select></label>
      ${refs.map((g,i)=>{
        const missing=g.notables.filter(n=>!owned.has(String(n.code)))
        const found=g.nodes.filter(n=>owned.has(String(n))).length
        const need=g.gems.filter(n=>!gems.has(n.name))
        return `<div data-tree-ref="${i}" ${i?'hidden':''}>
          <p>${textLink(g.url,g.author)} · ${levelText(g.level)} · ${esc(g.date)}</p>
          <p>Совпали узлы · ${num(found)} из ${num(g.nodes.length)}. Камни по названию · ${num(g.gems.length-need.length)} из ${num(g.gems.length)}.</p>
          ${missing.length?`<details><summary>Ещё не взяты значимые и ключевые узлы · ${num(missing.length)}</summary><p>${missing.map(n=>link(n.name,n.id,a.sid)).join(' · ')}</p></details>`:''}
          ${need.length?`<details><summary>Камни из гайда вне активных групп · ${num(need.length)}</summary><p>${need.map(n=>link(n.name,n.id,a.sid)).join(' · ')}</p></details>`:''}
          <p class="sub">Сравнение с конечным деревом. Порядок прокачки и совместимость камней проверяй в <a class="link" href="#character">«Моём билде»</a>.</p>
        </div>`
      }).join('')}`
  }
  function builds(root,a){
    const active=window.personalExport?.()
    let snapshots=[]
    try{
      const cached=JSON.parse(localStorage.getItem(historyKey)||'[]')
      if(Array.isArray(cached))snapshots=cached.filter(s=>s&&s.patch==='1.0'&&Array.isArray(s.groups)&&s.groups.every(Array.isArray)
        &&s.gear&&Array.isArray(s.passives)&&Number.isInteger(s.level)).slice(0,20)
    }catch{toast('Не удалось открыть локальную историю.')}
    root.innerHTML=`<div class="split">
      <section class="panel">
        <h2>Сохранить этап билда</h2>
        <p class="sub">Сравни дерево, умения и экипировку на разных этапах. Чтобы обновить текущего персонажа, открой <a class="link" href="#character">«Мой билд»</a>.</p>
        <form class="stack mtop" id="mkImport">
          ${active?.build?`<div class="flex"><button type="button" class="btn" id="mkUse">Вставить текущий билд</button><span class="small">${active.demo?'Пример · ':''}${esc(active.label)}</span></div>`:''}
          <label>Метка этапа <input id="mkTitle" maxlength="64" placeholder="Например, перед актом 3"></label>
          <label>Код экспорта PoB 2 или XML
            <textarea id="mkBuild" required spellcheck="false" placeholder="Вставь код или выбери файл" rows="4" maxlength="2097152"></textarea></label>
          <input type="file" id="mkFile" accept=".xml" aria-label="Загрузить XML билда">
          <div class="flex"><button type="submit" class="btn main">Сохранить этап</button>
            <button type="button" class="btn" id="mkDemo">Вставить пример</button></div>
          <div id="mkMessage" aria-live="polite"></div>
        </form>
        <p class="sub">Локально хранятся последние 20 сводок с именами и базами уникальных предметов. Полные тексты предметов и код экспорта не сохраняются.</p>
        <details class="mtop"><summary>Как сравниваются этапы</summary><p>Учитываются выбранное дерево, включённые камни и слоты выбранного набора.
         Уровень и качество сравниваются при однозначном совпадении группы по первому камню. Изменение текста предмета отмечается по хешу.</p></details>
      </section><div id="mkHistory" class="stack"></div></div>`
    const input=$('#mkBuild'),label=$('#mkTitle'),message=$('#mkMessage')
    const box=$('#mkHistory'),controls=$('#mkImport')
    if($('#mkUse'))$('#mkUse').onclick=()=>{
      if(input.value.trim()&&input.value!==active.build&&!confirm('Заменить введённый код текущим билдом?'))return
      input.value=active.build
      message.textContent=active.demo?'Загружен учебный пример.':'Текущий билд готов к сохранению.'
      label.focus()
    }
    $('#mkDemo').onclick=async()=>{
      if(input.value.trim()&&!confirm('Заменить введённый код примером?'))return
      try{input.value=(await api('example')).build;message.textContent='Пример готов. Можно изменить его перед сохранением.'}
      catch(e){message.textContent=e.message}
    }
    $('#mkFile').onchange=async e=>{
      const file=e.target.files[0]
      if(!file)return
      try{
        if(file.size>2097152)throw new Error('Лимит файла — 2 МиБ.')
        input.value=await file.text();message.textContent='XML загружен.'
      }catch(e){message.textContent=e.message}
      e.target.value=''
    }
    function saveLocal(next){
      try{localStorage.setItem(historyKey,JSON.stringify(next))}
      catch{message.textContent='Браузер не смог сохранить историю.';return false}
      snapshots=next
      draw()
      return true
    }
    controls.onsubmit=async e=>{
      e.preventDefault()
      const btn=controls.querySelector('button[type=submit]')
      btn.disabled=true;message.textContent='Читаю экспорт…'
      const build=input.value,title=label.value.trim()
      try{
        const res=await fetch('/api/build-summary',{method:'POST',headers:{'X-Atlas':'1','Content-Type':'application/json'},body:JSON.stringify({build})})
        const result=await res.json()
        if(!res.ok)throw new Error(result.error||'Ошибка чтения билда')
        if(!controls.isConnected)return
        if(saveLocal([{...result,title},...snapshots].slice(0,20))){
          if(input.value===build)input.value=''
          if(label.value.trim()===title)label.value=''
          message.textContent='Сохранено локально.'
        }
      }catch(e){message.textContent=e.message}
      finally{btn.disabled=false}
    }
    function draw(){
      if(!snapshots.length){box.innerHTML='<p class="note">Здесь появятся сохранённые этапы, изменения дерева и связок камней.</p>';return}
      const describe=s=>[s.title||stamp(s.observed),s.class,s.ascendancy!=='None'&&s.ascendancy,'ур. '+s.level].filter(Boolean).join(' · ')
      const select=i=>snapshots.map((s,k)=>opt(k,describe(s),i===k)).join('')
      box.innerHTML=`<section class="panel">
        <label>Снимок <select id="mkNow">${select(0)}</select></label>
        ${snapshots.length>1?`<label class="mtop">Сравнить с <select id="mkOld">${select(1)}</select></label>`:''}
        <div id="mkDiff" class="mtop"></div>
        <button id="mkDelete" class="btn mtop">Удалить выбранный снимок</button></section>`
      function compare(){
        const now=snapshots[+$('#mkNow').value], old=snapshots[+$('#mkOld')?.value]
        const skill=n=>Object.hasOwn(a.gems,n)?a.gems[n]:null
        const uniques=Object.entries(now.uniques||{})
        const offers=Object.entries(a.groups).filter(([cat])=>cat.startsWith('Unique')).flatMap(([,g])=>g.rows)
        $('#mkDiff').innerHTML=`<p class="sub">${stamp(now.observed)} · ${now.passives.length} узлов · ${Object.keys(now.gear).length} слотов</p>
          ${old?`<div class="note mtop">${diffBuilds(old,now,a)}</div>`:''}
          ${uniques.length?`<h3 class="mtop">Уникальные предметы</h3>
            <p class="sub">Оценка на дату выбранного снимка цен. Свойства конкретного экземпляра могут отличаться.</p>
            ${uniques.map(([slot,[n,b,c]])=>{
              const rows=offers.filter(x=>x.name===n&&x.base===b&&x.corrupted===c)
              const row=rows.length===1&&!rows[0].variant&&rows[0].listings?rows[0]:null
              return `<p class="market-gem">${esc(slot)} · ${link(n,row?.node,a.sid)} · ${esc(b)}
                <br>${row?.value?val(row.value)+' '+esc(a.groups.Currency.unit)+' · '+num(row.listings)+' лотов':'Нет однозначной цены'}</p>`
            }).join('')}`:''}
          <h3 class="mtop">Включённые камни</h3>
          ${now.groups.map(g=>`<p class="market-gem">${g.map(n=>link(n,skill(n),a.sid)).join(' · ')}</p>`).join('')||'<p class="sub">Нет включённых камней.</p>'}
          ${compareTree(a,now)}${compareGuides(a,now,skill)}`
        if($('#mkTree'))$('#mkTree').onchange=e=>box.querySelectorAll('[data-tree-ref]').forEach(row=>row.hidden=row.dataset.treeRef!==e.target.value)
        if($('#mkStage'))$('#mkStage').onchange=e=>box.querySelectorAll('[data-stage]').forEach(row=>row.hidden=row.dataset.stage!==e.target.value)
      }
      $('#mkNow').onchange=compare
      if($('#mkOld'))$('#mkOld').onchange=compare
      $('#mkDelete').onclick=()=>{
        const i=+$('#mkNow').value
        if(confirm('Удалить из локальной истории «'+describe(snapshots[i])+'»?'))saveLocal(snapshots.filter((s,k)=>i!==k))
      }
      compare()
    }
    draw()
  }
  function priceSync(a,page){
    const root=$('#mkSync')
    if(!root)return
    const button=$('#mkCheck'), automatic=$('#mkAutomatic'), info=$('#mkInfo')
    let timer
    function show(s){
      clearTimeout(timer)
      automatic.checked=s.automatic
      button.disabled=s.running||s.retryAt>Date.now()/1000
      info.textContent=s.running?`Собираю цены · ${s.count} / ${s.total}`:
        s.failed?'Не удалось собрать все категории. Предыдущий снимок сохранён.':
        button.disabled?'Следующая проверка доступна с '+stamp(s.retryAt*1000):
        'В архив попадает только полный снимок всех категорий.'
      if(s.key&&s.key!==a.key){
        const link=document.createElement('a')
        link.className='link'
        link.href='#market/'+page+'/'+s.key
        link.textContent='Открыть новый снимок'
        info.append(' · ',link)
      }
      timer=setTimeout(()=>{if(root.isConnected)update()},s.running?1500:60000)
    }
    async function update(data){
      clearTimeout(timer)
      button.disabled=automatic.disabled=true
      try{
        const result=await (data?post('market-sync',data):api('market-sync'))
        if(root.isConnected)show(result)
      }catch(err){
        info.textContent=err.message
        automatic.checked=a.sync.automatic
        button.disabled=false
      }finally{automatic.disabled=false}
    }
    automatic.onchange=()=>update({action:'configure',automatic:automatic.checked})
    button.onclick=()=>update({action:'check'})
    show(a.sync)
  }
  window.market=async function(parts,req){
    const page=Object.hasOwn(tabs,parts[1])?parts[1]:'prices'
    const params=page==='builds'?{builds:'1',guides:'1'}:page==='guides'?{guides:'1'}:{}
    if(parts[2])params.key=parts[2]
    if(parts[3])params.before=parts[3]
    main.innerHTML='<p class="muted">Сверяю снимок цен с графом…</p>'
    const a=await api('market',params)
    if(req!==view)return
    const current=a.catalogue.find(x=>x.key===a.key)
    const previous=a.catalogue.filter(x=>x.league===current.league&&x.observed<current.observed)
    const suffix='/'+a.key+(a.before?'/'+a.before:'')
    const options=(set,key)=>set.map(c=>opt(c.key,c.league+' · '+stamp(c.observed),c.key===key)).join('')
    main.innerHTML=`<section id="market">
      <div class="market-head"><div class="market-title"><div class="eyebrow">PoE 2 / Локальный архив</div><h1>Рынок и мета</h1></div>
        <div class="market-snap"><label>Снимок цен <select id="mkSnapshot">${options(a.catalogue,a.key)}</select></label>
        ${previous.length&&page==='prices'?`<label>Сравнить с <select id="mkBefore">${previous.map(c=>opt(c.key,stamp(c.observed),c.key===a.before)).join('')}</select></label>`:''}</div>
        <div class="flex market-tabs">${Object.entries(tabs).map(([id,name])=>`<a href="#market/${id}${suffix}" class="btn ${id===page?'main':''}" ${id===page?'aria-current="page"':''}>${name}</a>`).join('')}
          <a class="btn" href="#optimizer">Найти замены для билда →</a></div>
      </div>
      ${a.sync&&page==='prices'?`<section class="panel mtop" id="mkSync">
        <div class="flex"><button type="button" class="btn" id="mkCheck">Обновить цены</button>
        <label><input id="mkAutomatic" type="checkbox"> Собирать цены раз в 6 часов, пока приложение открыто</label></div>
        <p class="small">poe.ninja · Только общие цены лиги. Снимки хранятся на этом компьютере.</p>
        <p role="status" id="mkInfo" class="sub"></p></section>`:''}
      <div id="mkContent"></div></section>`
    priceSync(a,page)
    $('#mkSnapshot').onchange=e=>{location.hash='#market/'+page+'/'+e.target.value}
    if($('#mkBefore'))$('#mkBefore').onchange=e=>{location.hash='#market/prices/'+a.key+'/'+e.target.value}
    const render={prices:priceTable,meta,guides,builds}
    render[page]($('#mkContent'),a)
  }
})()
