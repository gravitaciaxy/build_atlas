'use strict';
(()=>{
  const fields={dualMain:'Основная рука',dualOff:'Вторая рука',twoHand:'Двуручный меч'}
  const names={dual:'Два одноручных',twoHand:'Один двуручный'}
  const fmt=v=>Number.isFinite(v)?num(v):'—'
  function report(r,s){
    const base=r.original[0], [a,b]=r.variants
    const lead=r.winner===a.id?a:b, other=lead===a?b:a
    const lower=Math.min(...r.original.map(row=>row.stats?.TotalDPS))
    const result=!r.verified?'Оба комплекта сравнить не удалось':!r.winner?'Равный DPS':
      `${names[lead.id]} · ${fmt(lead.score)} DPS${other.score>0?' (+'+fmt((lead.score/other.score-1)*100)+'%)':''}`
    const stats=[['TotalDPS','DPS умения'],['AverageDamage','Урон за действие'],['Speed','Атак / с'],['HitChance','Попадание, %'],['CritChance','Крит, %'],['Life','Здоровье'],['TotalEHP','Эфф. здоровье'],['BlockChance','Блок, %'],['FireResist','Огонь, %'],['ColdResist','Холод, %'],['LightningResist','Молния, %'],['ManaCostPerSecond','Расход маны / с']]
    return `<section class="panel mtop">
      <div class="eyebrow">${s.demo?'Пример · ':''}${esc(base.className)} · ${levelText(esc(base.level))} · ${esc(base.skill)}</div>
      <h2 class="${r.verified?'add':'warm'}">${result}</h2>
      <p class="sub">${r.verified?'Оба варианта проверены повторным импортом.':'Проверь причины исключения под таблицей.'}
      ${r.original.length>1?'Для каждого варианта берём меньший DPS из двух боёв.':'Сравниваем DPS в условиях билда.'}
      ${r.verified&&r.winner&&lower>=lead.score?'Текущая экипировка не уступает лучшему из предложенных вариантов.':''}</p>
      ${!s.strict?'<p class="warm">Предварительный результат. Варианты с предупреждениями PoB разрешены.</p>':''}
      ${base.showAverage?'<p class="note mtop">Для этого умения PoB показывает средний урон за действие. Более высокий DPS может сопровождаться меньшим уроном за одно действие.</p>':''}
      ${r.original.map((o,i)=>{
        const rows=[o,a.scenarios[i],b.scenarios[i]]
        return `<h3 class="mtop">${i?'Второй бой':'Исходный бой'} · ${!o.enemy||o.enemy==='None'?'Обычный противник':esc(o.enemy)} · ур. ${esc(o.enemyLevel)}</h3>
        <div class="tablewrap"><table><thead><tr><th>Показатель</th><th>Сейчас</th><th>Пара ${a.eligible?'':'⚠'}</th><th>Двуручный ${b.eligible?'':'⚠'}</th></tr></thead>
        <tbody>${stats.filter(([key])=>rows.some(row=>Number.isFinite(row?.stats?.[key]))).map(([key,title])=>
          `<tr><td>${title}</td>${rows.map((row,j)=>`<td class="${key==='TotalDPS'&&j&&r.variants[j-1].eligible?'warm':''}">${fmt(row?.stats?.[key])}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
        ${(o.warnings||[]).map(w=>`<p class="note">Исходный билд · ${esc(w)}</p>`).join('')}`
      }).join('')}
      <div class="calcgrid mtop">${r.variants.map(v=>`<div><h3>${names[v.id]} · ${v.verified?'проверено':'исключено'}</h3>
        <p>${['Weapon 1','Weapon 2'].map(slot=>esc(v.scenarios[0]?.items?.[slot]||'—')).join(' / ')}</p>
        ${[...v.reasons,...v.warnings].map(w=>`<p class="remove">${esc(w)}</p>`).join('')}
        ${v.scenarios.map((row,i)=>window.optimizerChecks(row,i?' · второй бой':' · экспорт')).join('')}
        ${v.verified&&v.code?`<details><summary>Код для PoB 2</summary><textarea readonly aria-label="${names[v.id]}">${esc(v.code)}</textarea><button type="button" class="btn" data-copy-set="${v.id}">Скопировать код</button></details>`:''}</div>`).join('')}</div>
    </section>`
  }

  function inputs(values){
    const field=key=>`<label class="setField">${fields[key]}
      <textarea data-weapon="${key}" name="${key}" required placeholder="Вставь текст предмета с Rarity" spellcheck="false">${esc(values[key])}</textarea>
    </label>`
    return `<div id="setsRoot">
      <div class="bet"><h2>Два одноручных меча или один двуручный</h2><span class="small">Цель · DPS умения</span></div>
      <p class="sub">Скопируй каждый меч целиком через Ctrl+C в английском клиенте игры. PoB сравнит оба варианта с текущей экипировкой.</p>
      <div class="weaponGrid mtop">
        <section><h3><span>А</span> Два одноручных</h3><div class="weaponPair">${field('dualMain')}${field('dualOff')}</div></section>
        <section><h3><span>Б</span> Один двуручный</h3>${field('twoHand')}</section>
      </div>
      <p class="sub">При расчёте двуручного меча PoB освободит вторую руку. Умение, дерево и остальные вещи в обоих вариантах одинаковые.</p>
    </div>`
  }
  window.weaponComparison={inputs,report}
})()
