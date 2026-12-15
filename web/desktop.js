// Only the desktop host can choose files. The page never sends a path.
(() => {
  'use strict'
  const host = window.chrome?.webview
  if (!host || window.buildAtlasDesktop !== true) return

  const open = document.createElement('button')
  open.type = 'button'
  open.className = 'btn desktop-files'
  open.setAttribute('aria-haspopup', 'dialog')
  open.innerHTML = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    stroke-width="1.7" stroke-linejoin="round" aria-hidden="true">
    <path d="M2.5 18V5a1 1 0 0 1 1-1H9l2.5 3H20a1 1 0 0 1 1 1v2M2.5 19.5l2.6-9h17l-2.7 9Z"/>
  </svg>Файлы`
  const tools = document.createElement('div')
  tools.className = 'desktop-tools'
  tools.append(open)
  document.querySelector('header .top').append(tools)

  function row(key, title, hint, action, reset) {
    return `<section aria-labelledby="files-${key}" data-source="${key}">
      <div class="files-title"><h3 id="files-${key}">${title}</h3>
        <span class="files-state" role="status"></span></div>
      <p class="small">${hint}</p>
      <code dir="ltr"></code>
      <div class="flex">
        <button type="button" class="btn" data-action="pick-${key}">${action}</button>
        <button type="button" class="files-auto" data-action="auto-${key}"
          aria-label="Вернуть автопоиск ${reset}" hidden>Вернуть автопоиск</button>
      </div>
    </section>`
  }

  const dialog = document.createElement('dialog')
  dialog.className = 'desktop-dialog files-dialog'
  dialog.setAttribute('aria-labelledby', 'files-heading')
  dialog.innerHTML = `
    <div class="files-title">
      <h2 id="files-heading">Файлы игры и PoB</h2>
      <button type="button" class="desktop-close files-close" autofocus aria-label="Закрыть">×</button>
    </div>
    <p class="small">Build Atlas только читает эти файлы. Пути сохраняются на этом компьютере.</p>
    <p class="files-error" role="alert"></p>
    ${row('log', 'Журнал PoE 2', 'По журналу logs\\Client.txt трекер определяет текущую зону.',
          'Выбрать Client.txt', 'журнала PoE 2')}
    ${row('builds', 'Папка билдов PoB 2', 'Для поиска по нику нужна папка Builds с XML-файлами.',
          'Выбрать папку', 'папки билдов PoB 2')}
    <section aria-labelledby="art-heading">
      <div class="files-title"><h3 id="art-heading">Изображения PoE 2</h3>
        <span class="files-state" id="art-state" role="status"></span></div>
      <p class="small" id="art-source">Иллюстрации и значки загружаются с серверов GGG и PoE2DB. Данные билда не отправляются.</p>
      <button type="button" class="btn mtop" id="art-install">Загрузить изображения · 8 МБ</button>
      <p class="small mtop">© Grinding Gear Games. Build Atlas — независимый проект без участия и одобрения GGG.</p>
    </section>
  `
  document.body.append(dialog)
  const error = dialog.querySelector('.files-error')
  const rows = dialog.querySelectorAll('[data-source]')
  const actions = dialog.querySelectorAll('[data-action]')
  const install=dialog.querySelector('#art-install')
  const artState=dialog.querySelector('#art-state')
  function showArtState(message){
    const ready=!!data?.art?.complete
    install.hidden=ready
    dialog.querySelector('#art-source').hidden=ready
    artState.dataset.available=String(ready)
    artState.textContent=message||(ready?'Доступны офлайн':'Не загружены')
  }
  install.onclick=async()=>{
    install.disabled=true
    showArtState('Загружаем…')
    try {
      const art=await post('game-art',{action:'install'})
      if(art.busy){showArtState('Загрузка уже идёт');return}
      data.art=art
      showArtState(art.complete?'Готово. Перейди в нужный раздел заново.':'Часть изображений недоступна. Попробуй ещё раз.')
    } catch {showArtState('Не удалось загрузить изображения.')}
    finally {install.disabled=false}
  }
  function busy(value) {
    for (const button of actions) button.setAttribute('aria-disabled', String(value))
  }
  function send(action) {
    error.textContent = ''
    busy(true)
    try { host.postMessage(action) }
    catch {
      busy(false)
      error.textContent = 'Не удалось связаться с приложением. Закрой окно настроек и попробуй снова.'
    }
  }
  open.onclick = () => {
    showArtState()
    for (const row of rows) {
      const state = row.querySelector('.files-state')
      state.textContent = 'Проверяем…'
      delete state.dataset.available
      row.querySelector('code').textContent = ''
      row.querySelector('.files-auto').hidden = true
    }
    dialog.showModal()
    send('paths')
  }
  dialog.querySelector('.files-close').onclick = () => dialog.close()
  for (const button of actions) button.onclick = () => {
    if (button.getAttribute('aria-disabled') !== 'true') send(button.dataset.action)
  }
  host.addEventListener('message', ({data}) => {
    if (!dialog.open || data?.type !== 'paths') return
    busy(false)
    error.textContent = data.error || ''
    for (const row of rows) {
      const {path, available, custom} = data[row.dataset.source] || {}
      const state = row.querySelector('.files-state')
      state.dataset.available = String(available)
      state.textContent = available ? (custom ? 'Путь выбран вручную' : 'Путь найден автоматически')
        : (custom ? 'Путь недоступен' : 'Путь не найден')
      row.querySelector('code').textContent = path || 'Путь не указан'
      const auto = row.querySelector('.files-auto')
      if (!custom && document.activeElement === auto) row.querySelector('.btn').focus()
      auto.hidden = !custom
    }
  })

  const releases = document.createElement('button')
  releases.type = 'button'
  releases.className = 'btn desktop-releases'
  releases.setAttribute('aria-haspopup', 'dialog')
  releases.innerHTML = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    stroke-width="1.7" stroke-linejoin="round" aria-hidden="true">
    <path d="M3 3h9l9 9a1.5 1.5 0 0 1 0 2l-7 7a1.5 1.5 0 0 1-2 0l-9-9Z"/>
    <circle cx="8" cy="8" r="1.5"/>
  </svg>Релизы<span role="status"></span>`
  tools.append(releases)

  const panel = document.createElement('dialog')
  panel.className = 'desktop-dialog release-dialog'
  panel.setAttribute('aria-labelledby', 'release-heading')
  panel.innerHTML = `
    <div class="files-title">
      <h2 id="release-heading">Релизы Build Atlas</h2>
      <button type="button" class="desktop-close" autofocus aria-label="Закрыть">×</button>
    </div>
    <p class="small">Текущая версия · <strong>…</strong></p>
    <section>
      <h3 role="status">Проверяем обновления…</h3>
      <p class="small release-date"></p>
      <div class="flex">
        <a class="btn main" href="https://github.com/gravitaciaxy/build_atlas/releases"
          target="_blank" rel="noopener noreferrer">Релизы на GitHub ↗</a>
        <button class="btn" type="button" disabled>Проверить сейчас</button>
      </div>
      <p class="small">Для обновления скачай BuildAtlas-Windows-x64.zip, закрой Build Atlas и распакуй архив в новую папку. Настройки и прогресс сохранятся.</p>
    </section>
    <label><input class="tick" type="checkbox" disabled>Автоматически проверять обновления на GitHub</label>
    <p class="small release-notice">Build Atlas — независимый проект. Grinding Gear Games не участвует в разработке и не одобряла приложение.</p>
  `
  document.body.append(panel)
  releases.onclick = () => panel.showModal()
  panel.querySelector('.desktop-close').onclick = () => panel.close()
  const badge = releases.querySelector('span')
  const status = panel.querySelector('[role=status]')
  const automatic = panel.querySelector('input')
  const check = panel.querySelector('section button')
  let state, checking = false

  async function refresh(command) {
    if (checking || (!command && state?.automatic === false)) return
    checking = check.disabled = automatic.disabled = true
    status.textContent = command?.action === 'automatic' ? 'Сохраняем настройку…' : 'Проверяем обновления…'
    try {
      state = command ? await post('releases', command) : await api('releases')
      const {version, latest, update, checkedAt} = state
      const available = !!(update && latest)
      releases.classList.toggle('has-update', available)
      releases.title = available ? 'Доступна версия ' + latest : 'Релизы Build Atlas'
      badge.textContent = available ? 'Новая ' + latest : ''
      panel.querySelector('strong').textContent = version
      status.textContent = available ? 'Доступна версия ' + latest
        : state.status === 'ok' ? 'Установлена актуальная версия'
        : state.status === 'disabled' ? 'Автопроверка отключена'
        : state.status === 'empty' ? 'На GitHub пока нет релизов'
        : 'Не удалось связаться с GitHub'
      const date = checkedAt ? 'Последняя успешная проверка · ' + new Date(checkedAt * 1000).toLocaleString('ru-RU') : ''
      panel.querySelector('.release-date').textContent =
        (available && state.status === 'offline' ? 'GitHub сейчас недоступен. ' : '') + date
    } catch {
      status.textContent = command?.action === 'automatic'
        ? 'Не удалось сохранить настройку' : 'Не удалось проверить обновления'
    } finally {
      checking = check.disabled = false
      automatic.checked = !!state?.automatic
      automatic.disabled = !state
    }
  }
  check.onclick = () => refresh({action:'check'})
  automatic.onchange = () => refresh({action:'automatic', value:automatic.checked})
  window.addEventListener('load', () => {
    refresh()
    setInterval(() => refresh(), 6 * 60 * 60 * 1000)
  }, {once:true})
})()
