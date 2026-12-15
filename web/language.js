// Both language names must remain readable regardless of the current UI language.
(() => {
  'use strict'
  const english = document.documentElement.lang === 'en'
  const button = document.getElementById('language')
  const target = english ? 'ru' : 'en'
  button.lang = target
  button.textContent = english ? 'Русский' : 'English'
  button.title = english ? 'Переключить на русский' : 'Switch to English'
  document.querySelector('.desktop-tools')?.append(button)
  if (window.buildAtlasDesktop) window.chrome?.webview?.postMessage(english ? 'language-en' : 'language-ru')

  button.addEventListener('click', async () => {
    const draft = window.personalDirty?.() || window.optimizerDirty?.() ||
      [...document.querySelectorAll('textarea')].some(el => !el.readOnly && el.id!=='optBuild' && el.value.trim())
    if (draft && !confirm(english
      ? 'Switching languages reloads the app. Unsaved input and running calculations will be lost. Continue?'
      : 'Приложение перезагрузится. Несохранённые данные и текущие расчёты будут потеряны. Сменить язык?')) return
    button.disabled = true
    try {
      await post('language', {language: target})
      location.reload()
    } catch {
      button.disabled = false
      toast(english ? 'Could not save your language preference.' : 'Не удалось сохранить выбор языка.')
    }
  })
})()
