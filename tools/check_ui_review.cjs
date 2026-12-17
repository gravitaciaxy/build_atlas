// node tools/check_ui_review.cjs PORT (isolated Build Atlas server, Chrome, playwright-core).
'use strict'
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { join } = require('node:path')
const { chromium } = require('playwright-core')

const port = Number(process.argv[2])
assert(Number.isInteger(port) && port > 0 && port < 65536, 'Pass the isolated server port')
const origin = 'http://127.0.0.1:' + port
const build = readFileSync(join(__dirname, '..', 'data', 'example.xml'), 'utf8')
const endpoints = new Set(['/api/calculate', '/api/build-summary', '/api/passive-route', '/api/build-warnings'])

async function run(browser) {
  const context = await browser.newContext({ viewport: { width: 375, height: 900 }, serviceWorkers: 'block' })
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', err => errors.push(err.message))
  page.setDefaultTimeout(45000)
  await context.route('**/*', route => {
    const request = route.request()
    const url = new URL(request.url())
    if(url.origin !== origin)return route.abort()
    if(url.pathname === '/api/live')return route.fulfill({ json: { level: 1, version: 1, migrated: true, claimed: [] } })
    if(url.pathname === '/api/account')return route.fulfill({ json: { available: false, connected: false } })
    if(request.method() === 'GET' || endpoints.has(url.pathname))return route.continue()
    return route.abort()
  })

  const focus = selector => page.waitForFunction(selector => document.activeElement.matches(selector), selector)
  const assertLayout = async () => {
    for (const width of [320, 375, 768, 1280, 1920]) {
      await page.setViewportSize({ width, height: 900 })
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width)
    }
    await page.setViewportSize({ width: 375, height: 900 })
  }
  try {
    await page.goto(origin + '/#character')
    await page.waitForSelector('#mbBegin')
    const language = await page.locator('html').getAttribute('lang')
    await page.keyboard.press('Tab')
    await focus('.skip')
    await page.keyboard.press('Enter')
    await focus('#main')

    await page.locator('#mbHelpStart').press('Enter')
    await focus('#charHelpPanel summary')
    await page.locator('#mbReplace > summary').press('Enter')
    const code = page.locator('#mbCode')
    await code.fill('invalid-example')
    await page.locator('#mbForm button[type=submit]').press('Enter')
    await focus('#mbCode')
    assert.equal(await code.getAttribute('aria-invalid'), 'true')
    assert.ok((await page.locator('#mbCodeError').textContent()).trim())
    await assertLayout()
    await page.locator('#mbReset').press('Enter')
    await focus('#mbCode')
    assert.equal(await code.inputValue(), '')
    assert.equal(await code.getAttribute('aria-invalid'), null)

    await code.fill(build)
    await page.locator('#mbForm button[type=submit]').press('Enter')
    await focus('#mbView h1')
    await page.waitForSelector('.lvRequirement .visually-hidden')
    assert.equal(await page.locator('.lvCheck[aria-label]').count(), 0)
    await page.locator('#lvChoose').press('Enter')
    await page.waitForSelector('#lvGoal[open]')
    await page.keyboard.press('Escape')
    await focus('#lvChoose')
    await page.locator('#lvChoose').press('Enter')
    await page.locator('#lvGoal [data-plan="campaign"]').press('Enter')
    const campaign = page.locator('.lvHero .lvFine').filter({
      hasText: language === 'en' ? 'Build Atlas plan' : 'План Build Atlas'
    })
    await campaign.waitFor()
    await focus('#lvChoose')
    await page.reload()
    await campaign.waitFor()
    await assertLayout()

    await page.locator('#mbOptimize').press('Enter')
    await page.waitForSelector('#optSnapshot')
    const weapons = '.optModes a[href="#optimizer/weapons"]'
    await page.locator(weapons).press('Enter')
    await focus(weapons + '[aria-current="page"]')
    await page.locator('[name="dualMain"]').fill('weapon draft')
    const item = '.optModes a[href="#optimizer/item"]'
    await page.locator(item).press('Enter')
    await focus(item + '[aria-current="page"]')
    await page.locator(weapons).press('Enter')
    assert.equal(await page.locator('[name="dualMain"]').inputValue(), 'weapon draft')
    await assertLayout()
    await page.locator('.optModes a[href="#optimizer"]').press('Enter')
    await page.locator('#optLive').press('Enter')
    await focus('#optLive[aria-pressed="true"]')
    await page.locator('#optSnapshot').press('Enter')
    await focus('#optSnapshot[aria-pressed="true"]')
    await page.locator('#optAdd').press('Enter')
    await page.locator('[data-remove="1"]').press('Enter')
    await focus('[data-index="0"] [data-slot]')
    await assertLayout()
    await page.locator(item).press('Enter')
    page.once('dialog', dialog => dialog.accept())
    await page.locator('#optSample').press('Enter')
    await page.waitForFunction(() => document.querySelector('#item')?.value.includes('Rippled Longsword'))
    await page.locator('#optForm button[type=submit]').press('Enter')
    await focus('#optReport')
    assert.deepEqual(errors, [])
    console.log(`PASS ${language}: keyboard navigation, import feedback, goal persistence, minmax drafts and layout`)
  } finally {
    await context.close()
  }
}

;(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true })
  try { await run(browser) }
  finally { await browser.close() }
})().catch(err => { console.error(err); process.exitCode = 1 })
