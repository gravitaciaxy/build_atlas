'use strict'
;(() => {
  const origins = {base:'Базовое свойство',local:'Локальное правило',shared:'Общее правило',cache:'Кеш строк PoB'}
  const link = (id,name) => `<a class="link" href="${go(id,sid)}">${esc(name)} ↗</a>`
  function expression(tokens) {
    const stack = []
    for (const token of tokens) {
      if (token === 'NOT') stack.push('не ' + stack.pop())
      else if (token === 'AND' || token === 'OR') {
        const right = stack.pop(), left = stack.pop()
        stack.push(`(${left} ${token === 'AND' ? 'и' : 'или'} ${right})`)
      } else stack.push(token)
    }
    return esc(stack.join(' или '))
  }

  function constraints(s) {
    return `<div class="mech-expression">
      ${s.required.length ? `<div>Требуется · ${expression(s.required)}</div>` : ''}
      ${s.excluded.length ? `<div>Исключается · ${expression(s.excluded)}</div>` : ''}
      ${s.added.length ? `<div>Может добавить · ${esc(s.added.join(', '))}</div>` : ''}
      ${s.trigger ? '<div>Триггер игрока</div>' : ''}
      ${s.ignoreMinion ? '<div>Типы приспешников игнорируются</div>' : ''}</div>`
  }

  function modifier(m) {
    const value = m.value != null && typeof m.value !== 'object' ? ` · ${esc(m.value)}` : ''
    return `<span>${m.nested ? '↳ ' : ''}${esc(m.field)} <small>${esc(m.operation)}${value}</small>
      ${m.invalid ? `<span class="remove">${esc(m.invalid)}</span>` : ''}</span>`
  }
  function rule(r) {
    const value = r.origin === 'base' ? '' : !r.activeInput ? ' · без входа' :
      r.input == null ? ' · неизвестно' : ` · вход ${num(r.input)}`
    const relevant = [...r.conversions,...r.triggers,...r.conditions]
    return `<div class="mech-rule">
      <small>${r.statSet}. ${esc(r.label)} · ${origins[r.origin]}${value}</small>
      <div class="flex">${r.modifiers.map(modifier).join('') || '<span class="muted">Нет модификаторов в таблице</span>'}</div>
      ${relevant.length ? `<div class="mech-when">${relevant.map(esc).join(' · ')}</div>` : ''}
      ${link(r.id,r.name)}</div>`
  }

  function renderSupport(data) {
    if (data.support) return constraints(data)
    return `<h3>Поддержки и триггеры</h3>
      <p class="sub">Сначала проверь типы умения игрока. Связка учитывает добавленные типы в порядке выбора. Гнёзда, семейства, стоимость и фактическое срабатывание требуют проверки в билде.</p>
      <details class="mech-types"><summary>Итоговые типы · ${data.types.length}</summary>${esc(data.types.join(', '))}</details>
      ${data.checks.length < 10 ? `<form id="mech-add" class="mech-add">
        <input type="search" autocomplete="off" placeholder="Например, Cast on Critical" aria-label="Поиск поддержки" id="mech-search">
        <select id="mech-options" aria-label="Эффект поддержки"></select>
        <button class="btn" type="submit">Добавить</button>
      </form>` : ''}
      <div aria-live="polite">${data.checks.map((s,i)=>`<div class="mech-check">
        <div class="bet"><div>${i+1}. ${link(s.id,s.name)} ·
          <span class="${s.compatible?'add':'remove'}">${esc(s.reason)}</span></div>
          <button type="button" class="btn" data-remove="${i}" aria-label="Убрать ${esc(s.name)}">Убрать</button></div>
        ${constraints(s)}
        </div>`).join('')}</div>`
  }

  function fillOptions(box, data) {
    const search = box.querySelector('#mech-search')
    if (!search) return
    const select = box.querySelector('#mech-options')
    const button = box.querySelector('#mech-add button')
    function update() {
      const term = search.value.toLowerCase().trim()
      const options = data.options.filter(o =>
        !data.checks.some(c=>c.id === o.id) && (o.name+' '+o.id).toLowerCase().includes(term))
      select.innerHTML = [true,false].map(flag=>{
        const group = options.filter(o=>o.matches===flag)
        return group.length ? `<optgroup label="${flag ? 'Сейчас проходит' : 'Сейчас исключено'} · ${group.length}">
          ${group.map(o=>`<option value="${esc(o.id)}">${o.trigger ? 'Триггер · ' : ''}${esc(o.name)}</option>`).join('')}</optgroup>` : ''
      }).join('') || '<option value="">Не найдено</option>'
      button.disabled = !select.value
    }
    search.oninput=update
    update()
  }

  function controls(data) {
    return `<form id="mech-level" class="flex">
      <label>Уровень эффекта <select name="level">${data.levels.map(l=>`<option ${l===data.level?'selected':''}>${l}</option>`).join('')}</select></label>
      <label>Качество <input type="number" min="0" max="100" name="quality" value="${data.quality}" required> %</label>
      <label><input type="checkbox" name="alt" ${data.alt?'checked':''}> Доп. качество</label>
      <button class="btn" type="submit">Пересчитать</button></form>`
  }

  function display(data) {
    const score = r=>!r.activeInput ? 3 : r.conversions.length || r.triggers.length ? 0 : r.conditions.length ? 1 : 2
    const rules = data.rules.sort((a,b)=>score(a)-score(b))
    return `${renderSupport(data)}
      <div class="mech-heading"><div class="eyebrow">Характеристики эффекта</div>${link(data.id,data.name)}</div>
      ${controls(data)}
      <p class="sub">Входы до применения множителей, флагов и условий. Знак ＋ означает дополнительный урон, стрелка → означает конвертацию. ${data.callback?'В PoB также есть отдельная функция расчёта.':''}</p>
      ${rules.slice(0,3).map(rule).join('')}
      ${rules.length>3 ? `<details data-rest><summary>Ещё правил · ${rules.length-3}</summary>${rules.slice(3).map(rule).join('')}</details>` : ''}
      <details data-inputs><summary>Входы по наборам свойств</summary><pre>${esc(JSON.stringify(data.values,null,2))}</pre></details>
      ${data.unmapped.length ? `<details><summary>Без правила в картах PoB · ${data.unmapped.length}</summary>
       <p>Часть ID нужна для описаний или учитывается отдельно в коде.</p>${data.unmapped.map(esc).join('<br>')}</details>` : ''}`
  }

  window.mechanicsPanel = n => {
    if (n.kind==='mechanic_rule') {
      const p=n.props
      return `<div class="mech-panel">
        <div class="eyebrow">${origins[p.origin]}${p.partial?' · частичный разбор':''}</div>
        <p>${p.modifiers.map(modifier).join('<br>') || 'Нет объявленных модификаторов'}</p>
        <div class="mech-when">${[...p.conversions,...p.triggers,...p.conditions].map(esc).join(' · ')}</div>
        <p class="sub">Условия отдельных полей и флаги приведены в исходных данных ниже.</p>
        </div>`
    }
    if (n.kind!=='skill' && n.kind!=='gem') return ''
    return '<div class="mech-panel" id="mech-panel"><p class="small">Загрузка механик…</p></div>'
  }
  window.mountMechanics = (n,req) => {
    const box=document.getElementById('mech-panel')
    if (!box) return
    let generation=0
    async function refresh(selected=[], config={}, focus='') {
      const id=++generation
      box.setAttribute('aria-busy','true')
      try {
        const data=await api('mechanics',{sid,id:n.id,supports:selected.join(','),...config})
        if(req!==view || id!==generation) return
        const preserved = ['rest','inputs'].filter(k=>box.querySelector(`[data-${k}]`)?.open)
        box.innerHTML=display(data)
        fillOptions(box,data)
        for(const k of preserved) {
          const el=box.querySelector(`[data-${k}]`)
          if(el) el.open=true
        }
        const add=box.querySelector('#mech-add')
        if(add) add.onsubmit=e=>{
          e.preventDefault()
          const value=box.querySelector('#mech-options').value
          if(value) refresh([...selected,value],config,'#mech-search')
        }
        box.querySelectorAll('[data-remove]').forEach(b=>b.onclick=()=>{
          refresh(selected.filter((_,i)=>i!==+b.dataset.remove),config,'#mech-search')
        })
        box.querySelector('#mech-level').onsubmit=e=>{
          e.preventDefault()
          const fields=new FormData(e.target)
          refresh(selected,{level:fields.get('level'),quality:fields.get('quality'),
            alt:fields.has('alt')?'1':'0'},'#mech-level button')
        }
        if(focus) box.querySelector(focus)?.focus({preventScroll:true})
      } catch(error) {
        if(req!==view || id!==generation) return
        if(box.querySelector('form')) toast(error.message)
        else box.innerHTML=`<p class="small">${esc(error.message)}</p>`
      } finally {
        if (id===generation) box.removeAttribute('aria-busy')
      }
    }
    refresh()
  }
})()
