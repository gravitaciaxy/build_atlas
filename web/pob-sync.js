// One read-only PoB2 save per browser origin. No directory access or file writes.
(() => {
  'use strict'
  const LIMIT = 2 * 1024 * 1024, INTERVAL = 3000, SETTLE = 450
  const DB = 'build-atlas:pob-file', STORE = 'source', KEY = 'current'
  const UNLINKED = DB + ':unlinked'
  const supported = window.isSecureContext && typeof window.showOpenFilePicker === 'function'
  const permission = {mode:'read'}
  const root = () => document.getElementById('fileSync')
  const otherSource = () => !!window.characterSyncActive?.()
  const preview = () => !!handle && window.personalExport().demo
  // F5 restores the snapshot before starting either source. Switching sections
  // only mounts/unmounts controls, it must not cancel an in-flight file read.
  const visible = () => started && !document.hidden && !otherSource() && !preview()
  const dirty = () => window.personalDirty() || !!window.optimizerBusy?.()
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms))
  const changes = supported && window.BroadcastChannel ? new BroadcastChannel(DB) : null
  const pause = 'Автообновление на паузе. Заверши расчёт или очисти ручной ввод.'
  const wrongFormat = 'Нужен XML сборки Path of Building 2. Сохрани её в PoB через Ctrl+S.'
  let connection, handle, timer, generation = 0, busy = false, restored = false, started = false
  let unavailable = false, needsPermission = false, failedDigest, retryAfter = 0, lastUpdate = '', checking = false
  let message = '', tone = ''

  function database() {
    if (!connection) connection = new Promise((resolve, reject) => {
      const request = indexedDB.open(DB, 1)
      request.onupgradeneeded = () => request.result.createObjectStore(STORE)
      request.onsuccess = () => {
        request.result.onversionchange = () => { request.result.close(); connection = null }
        resolve(request.result)
      }
      request.onerror = () => reject(request.error)
      request.onblocked = () => reject(new Error('IndexedDB blocked'))
    }).catch(error => { connection = null; throw error })
    return connection
  }

  // Wait for commit, not just request success. Persist only a FileSystemFileHandle.
  async function source(action, fileHandle) {
    const db = await database()
    return new Promise((resolve, reject) => {
      const tx = db.transaction(STORE, action === 'get' ? 'readonly' : 'readwrite')
      const store = tx.objectStore(STORE)
      const request = action === 'put' ? store.put(fileHandle, KEY) : store[action](KEY)
      tx.oncomplete = () => resolve(request.result)
      tx.onabort = () => reject(tx.error)
    })
  }

  // A failed IndexedDB deletion must not silently restore a forgotten file.
  // Only a boolean lives here, never the filename, the handle or the build.
  function setUnlinked(value) {
    try {
      if (value) localStorage.setItem(UNLINKED, '1')
      else localStorage.removeItem(UNLINKED)
    } catch {}
  }
  function skipRestore() {
    const saved = window.personalExport()
    if (saved.build && !saved.linkedFile) return true
    try { return localStorage.getItem(UNLINKED) === '1' }
    catch { return false }
  }

  function update(text = message, state = tone) {
    message = text
    tone = state
    const el = root()
    if (!el || !el.querySelector('.ps-status')) return
    const paused = otherSource() || preview()
    const show = (name, value) => { el.querySelector('.ps-' + name).hidden = !value }
    show('actions', !paused)
    show('hint', !paused)
    el.querySelector('.ps-help').hidden = paused
    const panel = el.querySelector('.ps-panel')
    panel.hidden = paused
    if (handle && !panel.dataset.linked) panel.open = true
    panel.dataset.linked = handle ? 'yes' : ''
    show('pick', supported && !handle)
    show('once', !handle)
    show('forget', !!handle || !!window.personalExport().linkedFile)
    show('check', !!handle)
    el.querySelector('.ps-name').textContent = handle?.name || ''
    el.querySelector('.ps-check').textContent = needsPermission ? 'Разрешить чтение' : 'Проверить сейчас'
    for (const button of el.querySelectorAll('button:not(.ps-forget)')) button.disabled = busy && !checking
    const status = el.querySelector('.ps-status')
    const notice = preview() ? 'Обновление XML приостановлено на время просмотра примера.'
      : paused ? 'Чтобы подключить XML PoB, приостанови обновления персонажа.' : message
    if (status.textContent !== notice) status.textContent = notice
    status.dataset.tone = paused ? '' : tone
    el.querySelector('.ps-hint').textContent = !supported
      ? window.buildAtlasDesktop ? 'Здесь доступен разовый импорт. Для автообновления найди сохранение по нику и включи обновление.'
        : 'В этом браузере доступен разовый импорт. Для автообновления открой приложение в Chrome или Edge на компьютере.'
      : handle ? 'Проверяем файл каждые 3 секунды, пока страница видна. «Забыть файл» отключит обновления и сохранит текущую сборку.'
      : 'Сохрани сборку в PoB через Ctrl+S. Свяжи её XML для автоматического обновления после сохранений.'
  }

  function schedule(delay = INTERVAL) {
    clearTimeout(timer)
    if (supported && visible() && !busy && (handle || !restored))
      timer = setTimeout(() => window.pollPersonalSource(() => run('poll'), () => schedule()), delay)
  }

  function reset() {
    generation++
    clearTimeout(timer)
    busy = needsPermission = checking = false
    handle = failedDigest = null
    unavailable = false
    lastUpdate = ''
  }

  async function forget() {
    const linked = !!handle || !!window.personalExport().linkedFile
    reset()
    restored = true
    const id = generation
    setUnlinked(true)
    busy = true
    update('Отключаем автообновление…', '')
    let removed = false
    try {
      await source('delete')
      removed = true
      if (id === generation) setUnlinked(false)
    } catch {}
    if (id !== generation) return false
    try {
      if (linked) await window.detachPersonalFile?.()
      if (id !== generation) return false
      if (removed) update(linked ? 'Автообновление отключено.' : '', '')
      else update('Чтение остановлено. Не удалось удалить привязку XML из хранилища браузера.', 'error')
      return removed
    } catch {
      if (id === generation) update('Чтение остановлено. Не удалось сохранить отключение файла.', 'error')
      return false
    } finally {
      if (id === generation) {
        busy = false
        changes?.postMessage('reload')
        update()
      }
    }
  }

  class InvalidFile extends Error {}
  async function read(file) {
    if (!/\.xml$/i.test(file.name)) throw new InvalidFile(wrongFormat)
    if (file.size > LIMIT) throw new InvalidFile('XML больше 2 МиБ. Выбери сборку меньшего размера.')
    if (!file.size) throw new InvalidFile('Файл пуст. Дождись сохранения сборки в PoB.')
    const bytes = await file.arrayBuffer()
    // Hash the unfiltered original. The persisted XML omits PoB notes and account data.
    const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))
    const fileDigest = Array.from(digest, v => v.toString(16).padStart(2, '0')).join('')
    try { return {xml:new TextDecoder('utf-8', {fatal:true}).decode(bytes), fileDigest} }
    catch { throw new InvalidFile('Сохрани XML в кодировке UTF-8.') }
  }

  function validate(xml) {
    if (/<!DOCTYPE|<!ENTITY|\0/i.test(xml)) throw new InvalidFile(wrongFormat)
    const doc = new DOMParser().parseFromString(xml, 'application/xml')
    if (doc.documentElement?.nodeName !== 'PathOfBuilding2' || doc.querySelector('parsererror') ||
        !doc.querySelector('PathOfBuilding2 > Build') || !doc.querySelector('PathOfBuilding2 > Tree'))
      throw new InvalidFile(wrongFormat)
  }

  function problem(error) {
    if (error instanceof InvalidFile) return error.message
    if (error.name === 'NotFoundError') return 'Файл перемещён или удалён. Забудь старый файл и выбери новый.'
    if (['NotAllowedError', 'SecurityError'].includes(error.name)) {
      needsPermission = !!handle
      return handle ? 'Браузер закрыл доступ. Разреши чтение или выбери файл заново.'
        : 'Браузер не открыл файл. Попробуй разовый импорт XML.'
    }
    return 'Не удалось прочитать файл. Дождись сохранения в PoB и попробуй ещё раз.'
  }

  function current() {
    update((lastUpdate ? 'Обновлено в ' + lastUpdate + '. ' : 'Сборка актуальна. ') +
      (unavailable ? 'Привязку не удалось сохранить. Она действует до перезагрузки.' : 'Автообновление включено.'), unavailable ? 'warn' : 'ok')
  }

  async function run(action, file) {
    if (otherSource()) { update(); return }
    if (busy || !visible()) return
    if (dirty()) { update(pause, 'warn'); schedule(); return }
    busy = true
    const id = generation
    const active = () => id === generation && visible()
    const shouldApply = () => active() && !dirty()
    const manual = action !== 'poll'
    checking = !manual && restored
    clearTimeout(timer)
    update()
    try {
      let candidate = handle
      if (action === 'pick') {
        // Both permission prompts must run directly in a click handler.
        const [picked] = await window.showOpenFilePicker({
          multiple:false, excludeAcceptAllOption:true, startIn:'documents',
          types:[{description:'Path of Building 2', accept:{'application/xml':['.xml']}}]
        })
        candidate = picked
      } else if (action === 'poll' && !restored) {
        if (skipRestore()) { restored = true; return }
        try { candidate = await source('get') }
        catch {
          if (active()) update('Не удалось проверить привязку XML в этом браузере. Повторим автоматически.', 'warn')
          return
        }
        if (!active()) return
        restored = true
        if (skipRestore()) return
        handle = candidate
        update()
        if (!candidate) {
          if (window.personalExport().linkedFile) update('Привязка файла недоступна. Сборка сохранена, выбери XML ещё раз.', 'warn')
          return
        }
      }
      if (!shouldApply()) return
      if (candidate) {
        const permissionState = action === 'check' && needsPermission
          ? await candidate.requestPermission(permission) : await candidate.queryPermission(permission)
        if (!shouldApply()) return
        needsPermission = permissionState !== 'granted'
        if (needsPermission) {
          update('Разреши браузеру прочитать выбранный XML.' + (handle ? '' : ' Выбери файл заново.'), 'warn')
          return
        }
        file = await candidate.getFile()
      }
      if (!shouldApply()) return
      const {xml, fileDigest} = await read(file)
      if (!shouldApply()) return
      const saved = window.personalExport()
      if (handle && saved.linkedFile && saved.build && !saved.demo && saved.fileDigest === fileDigest) {
        failedDigest = null
        current()
        return
      }
      if (!manual && failedDigest === fileDigest && Date.now() < retryAfter) {
        update('Не удалось импортировать эту версию. Повторим через несколько секунд. Можно нажать «Проверить сейчас».', 'warn')
        return
      }

      // PoB may truncate and then rewrite a file. Compare contents, even if
      // size and modification time did not change.
      if (candidate) {
        checking = false
        update()
        await wait(SETTLE)
        if (!shouldApply()) return
        const next = await candidate.getFile()
        if (!shouldApply()) return
        const stable = await read(next)
        if (!shouldApply()) return
        if (stable.fileDigest !== fileDigest) {
          update(handle ? 'PoB ещё сохраняет сборку. Повторим проверку.' : 'Файл изменился во время чтения. Выбери его повторно.', 'warn')
          return
        }
      }
      validate(xml)
      update('Проверяем сборку…', '')
      const accepted = await window.setPersonalBuild(xml, {fromFile:true, shouldApply, linkedFile:!!candidate, fileDigest,
        sameSource:!!candidate && action !== 'pick' && saved.linkedFile})
      if (id !== generation) return
      if (!accepted) {
        if (handle && shouldApply()) {
          failedDigest = fileDigest
          retryAfter = Date.now() + 30_000
        }
        update('Сборка не принята. Проверь экспорт PoB и активное дерево 1.0.', 'error')
        return
      }
      lastUpdate = new Date().toLocaleTimeString('ru-RU')
      failedDigest = null
      if (!candidate) { update('Сборка импортирована однократно.', 'ok'); return }
      if (action === 'pick') {
        handle = candidate
        restored = true
        try {
          await source('put', handle)
          if (id !== generation) return
          setUnlinked(false)
          unavailable = false
          changes?.postMessage('reload')
        } catch {
          if (id !== generation) return
          setUnlinked(true)
          unavailable = true
        }
      }
      current()
    } catch (error) {
      if (active() && error.name !== 'AbortError') update(problem(error), 'error')
    } finally {
      if (id === generation) {
        busy = checking = false
        if (visible() && dirty()) update(pause, 'warn')
        else update()
        schedule()
      }
    }
  }

  window.renderFileSync = () => {
    const el = root()
    if (!el) return
    clearTimeout(timer)
    el.innerHTML = `<details class="ps-panel"><summary>Открыть XML или связать файл PoB</summary>
    <div class="ps-actions">
      <button class="btn ps-pick" type="button">Связать XML PoB</button>
      <button class="btn ps-once" type="button">Разовый импорт XML</button>
      <input type="file" accept=".xml" hidden>
      <strong class="ps-name"></strong>
      <button class="btn ps-check" type="button">Проверить сейчас</button>
      <button class="btn ps-forget" type="button">Забыть файл</button>
    </div>
    <div class="ps-hint"></div>
    <details class="ps-help"><summary>Где найти XML?</summary>
    <p>В PoB открой Options и наведи курсор на Build save path. Подсказка покажет стандартный путь. Если указан свой путь, открой его. Выбери файл с именем сборки до 2 МиБ.</p></details>
    </details>
    <div class="ps-status" role="status"></div>`
    const input = el.querySelector('input')
    input.onchange = () => {
      const file = input.files[0]
      input.value = ''
      if (file) run('once', file)
    }
    el.querySelector('.ps-pick').onclick = () => run('pick')
    el.querySelector('.ps-once').onclick = () => {
      if (otherSource()) update()
      else if (dirty()) update(pause, 'warn')
      else input.click()
    }
    el.querySelector('.ps-check').onclick = () => run('check')
    el.querySelector('.ps-forget').onclick = forget
    update()
    schedule(0)
  }
  window.startPobFileSync = () => {
    if (started) return
    started = true
    if (skipRestore()) restored = true
    schedule(0)
  }
  window.hasLinkedFile = () => !!handle || !!window.personalExport().linkedFile
  window.forgetPobFile = forget
  if (changes) changes.onmessage = () => {
    reset()
    restored = false
    update('', '')
    schedule(0)
  }
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) clearTimeout(timer)
    else schedule(0)
  })
  window.addEventListener('focus', () => schedule(0))
  window.addEventListener('pageshow', () => schedule(0))
  window.addEventListener('charactersyncactive', () => { clearTimeout(timer); update() })
  window.addEventListener('charactersyncidle', () => { update(); schedule(0) })
  window.addEventListener('personalbuildchange', () => { update(); schedule() })
})()
