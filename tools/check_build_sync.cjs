// node tools/check_build_sync.cjs (requires Chrome and playwright-core).
// No live server is required. Serve the real UI from this checkout and
// intercept all requests, including PoB, tracker and account calls.
'use strict'
const assert = require('node:assert/strict')
const {createHash} = require('node:crypto')
const {readFileSync} = require('node:fs')
const {join} = require('node:path')
const {chromium} = require('playwright-core')

const root = join(__dirname, '..')
const origin = 'http://127.0.0.1:8726'
const name = 'Тест_Дуэлянт'
const skills = ['Charged Slash', 'Sword Slash']
const template = readFileSync(join(root, 'data', 'example.xml'), 'utf8').replace(/\r\n/g,'\n')
function xml(level, group=1) {
  return template.replace('<Build level="17"', '<Build level="' + level + '"')
    .replace('mainSocketGroup="1"', 'mainSocketGroup="' + group + '"')
}

async function run(browser) {
  const context = await browser.newContext({serviceWorkers:'block'})
  const page = await context.newPage()
  page.setDefaultTimeout(7500)
  await page.clock.install()
  const requests = [], errors = [], calculated = []
  // Use Chrome's temporary, origin-private file system. No access to a user's
  // actual saves is required. Only the native file chooser is substituted.
  await page.addInitScript(()=>{
    window.showOpenFilePicker = async () => {
      const dir = await navigator.storage.getDirectory()
      return [await dir.getFileHandle('linked.xml')]
    }
  })
  const writeXml = async lvl => page.evaluate(async contents=>{
    const dir = await navigator.storage.getDirectory()
    const file = await dir.getFileHandle('linked.xml',{create:true})
    const stream = await file.createWritable()
    await stream.write(contents)
    await stream.close()
  }, xml(lvl))
  let level = 17, otherHero = false
  page.on('pageerror', err => errors.push(err.message))
  page.on('dialog', dialog => dialog.accept())
  await context.route('**/*', route => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname
    const json = (body, status=200) => route.fulfill({json:body, status})
    const unknown = () => {
      errors.push('Unexpected request: ' + request.method() + ' ' + path)
      return route.abort()
    }
    if(url.origin !== origin)return unknown()
    if(path === '/' || /^\/[a-z-]+\.(js|css|svg)$/.test(path)){
      const file = path === '/' ? 'index.html' : path.slice(1)
      return route.fulfill({path:join(root, 'web', file)})
    }
    const body = request.method() === 'POST' ? request.postDataJSON() : {}
    switch(path){
      case '/api/overview':
        return json({apiVersion:4, pobDesktop:true, snapshots:[{sid:21, pob:'v0.26.0'}], rewards:[]})
      case '/api/example': return json({build:xml(17)})
      case '/api/market':
        return url.searchParams.get('rates')==='1' ?
          json({groups:{Currency:{unit:'divine',rates:{},names:{}}}}) : unknown()
      case '/api/live': return json({migrated:true, version:1, level:17, claimed:[]})
      case '/api/zones': return json([])
      case '/api/account':
        return body.action === 'status' ? json({available:false, connected:false}) : unknown()
      case '/api/pob-last':
      case '/api/local-character': {
        requests.push({path, ...body})
        if(otherHero || (body.name && body.name !== name))
          return json({error:'В PoB 2 импортирован другой герой.'}, 400)
        const digest = createHash('sha256').update(xml(level)).digest('hex')
        const build = body.previous === digest ? '' : xml(level)
        if(path === '/api/local-character')
          return json({file:'fixture.xml', match:'hash', matches:1, digest, build})
        return json({name, sourceTime:1700000000 + level, digest, build, mainGroup:1,
          groups:skills.map((skill,i)=>({name:skill, index:i+1, enabled:true})), warnings:[]})
      }
      case '/api/character-group':
        return json({build:body.build.replace(/mainSocketGroup="\d+"/, 'mainSocketGroup="' + body.index + '"')})
      case '/api/build-summary': return json({groups:skills.map(skill => [skill])})
      case '/api/calculate': {
        const lvl = Number(body.build.match(/<Build level="(\d+)"/)?.[1])
        const group = Number(body.build.match(/mainSocketGroup="(\d+)"/)?.[1])
        if(!lvl || !skills[group-1])return json({error:'Invalid test XML'}, 400)
        calculated.push(lvl)
        const cleanBuild = body.persist ? body.build.replace('<Notes>do-not-keep</Notes>', '') : undefined
        return json({warnings:[], cleanBuild, before:{
          level:lvl, className:'Duelist', mainGroup:group, skill:skills[group-1],
          enemy:'None', enemyLevel:lvl, weaponSet:1, requiredLevel:1,
          items:{'Weapon 1':'Bastard Sword'}, weaponTypes:{'Weapon 1':'Two Handed Sword'},
          stats:{Life:130+12*lvl, EnergyShield:0, TotalEHP:400, TotalDPS:25,
            FireResist:10, ColdResist:10, LightningResist:10, ChaosResist:0}
        }})
      }
      default: return unknown()
    }
  })

  const waitBuild = async (lvl,group=1) => {
    await page.locator('#mbBody h2').filter({hasText:skills[group-1] + ' · ' + lvl + ' ур.'}).waitFor()
    assert.equal(await page.evaluate(()=>window.personalExport().build), xml(lvl,group))
  }
  const tick = async () => {
    // Let Chrome deliver the interval, fetch and IndexedDB callbacks, without
    // sleeping through a real ten-second timer on each assertion.
    await page.clock.fastForward(11000)
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))))
  }
  const checkNoPoll = async () => {
    const before = requests.length
    await page.reload()
    await page.locator('#mbBody h2').waitFor()
    await tick()
    assert.equal(requests.length, before, 'A stopped source kept polling')
  }

  try {
    await page.goto(origin+'/#character')
    await page.click('#charLast')
    await waitBuild(17)
    await page.selectOption('#charGroup','2')
    await page.click('#charSwitch')
    await waitBuild(17,2)
    await page.reload()
    await waitBuild(17,2)
    assert.equal(await page.inputValue('#charGroup'),'2')
    console.log('Selected group and character restored after reload')

    await page.click('#mbOptimize')
    await page.locator('#optName').waitFor()
    await page.reload()
    await page.waitForFunction(value=>document.querySelector('#optBuild')?.value===value,xml(17,2))
    await page.fill('[data-item]','Synthetic candidate')
    level = 18
    await tick()
    await page.waitForFunction(value=>document.querySelector('#optBuild')?.value===value,xml(18,2))
    assert.equal(requests.at(-1).name,name)
    assert.match(requests.at(-1).previous,/^[a-f0-9]{64}$/)
    assert.equal(await page.inputValue('[data-item]'),'Synthetic candidate')
    console.log('Optimizer restored and followed PoB changes, preserving the selected skill')

    otherHero = true
    const oldCount = requests.length
    await page.click('header nav a[href="#character"]')
    await waitBuild(18,2)
    await tick()
    assert(requests.length > oldCount, 'No automatic source check')
    assert.equal(requests.at(-1).name,name)
    await page.reload()
    await waitBuild(18,2)
    otherHero = false
    console.log('Last working build survived a source mismatch and reload')

    await page.click('#charAuto')
    await checkNoPoll()
    await waitBuild(18,2)
    await page.click('#mbForget')
    await page.waitForFunction(()=>!window.personalExport().build)
    await checkNoPoll()
    assert.equal(await page.evaluate(()=>window.personalExport().build),'')
    console.log('Disabling updates and forgetting a build both survived reload')

    await page.fill('#charName',name)
    await page.click('#charFind')
    await waitBuild(18)
    await page.reload()
    await waitBuild(18)
    level = 19
    await tick()
    await waitBuild(19)
    assert.equal(requests.at(-1).path,'/api/local-character')
    assert.equal(requests.at(-1).name,name)
    console.log('Saved XML by nickname, reload and automatic update')

    await page.click('#mbReplace > summary')
    await page.fill('#mbCode',xml(20).replace('<Tree ', '<Notes>do-not-keep</Notes><Tree '))
    await page.click('#mbForm button[type=submit]')
    await waitBuild(20)
    await checkNoPoll()
    await waitBuild(20)
    await page.click('#mbReplace > summary')
    await page.click('#mbDemo')
    await waitBuild(17)
    await checkNoPoll()
    await waitBuild(20)
    console.log('Manual import kept only the clean XML and survived a demo preview')

    calculated.length = 0
    await writeXml(21)
    await page.click('.ps-panel > summary')
    await page.click('.ps-pick')
    await waitBuild(21)
    await page.locator('.ps-status').filter({hasText:'Автообновление включено'}).waitFor()
    await page.click('#mbReplace > summary')
    await page.click('#mbDemo')
    await waitBuild(17)
    await tick()
    await page.click('#mbRestore')
    await waitBuild(21)
    await page.click('#mbOptimize')
    await page.locator('#optName').waitFor()
    await page.reload()
    await page.locator('#optName').filter({hasText:'21 ур.'}).waitFor()
    const second = await context.newPage()
    second.on('pageerror', err => errors.push(err.message))
    await second.goto(origin+'/#character')
    await second.locator('.ps-status').filter({hasText:'Автообновление включено'}).waitFor()
    await tick()
    await writeXml(22)
    await tick()
    await page.locator('#optName').filter({hasText:'22 ур.'}).waitFor()
    await second.locator('#mbBody h2').filter({hasText:'22 ур.'}).waitFor()
    await second.close()
    await page.click('header nav a[href="#character"]')
    await waitBuild(22)
    await page.click('.ps-forget')
    await page.waitForFunction(()=>!window.personalExport().linkedFile)
    await page.locator('.ps-status').filter({hasText:'Автообновление отключено'}).waitFor()
    await writeXml(23)
    await checkNoPoll()
    await waitBuild(22)
    assert.deepEqual(calculated,[21,17,22])
    assert.deepEqual(errors,[])
    console.log('PASS linked XML survived preview and F5, updated two tabs with one calculation and stopped on unlink')
  } catch(error) {
    console.error('Route',page.url(),'requests',requests.map(r=>r.path),'errors',errors)
    console.error((await page.locator('main').innerText()).slice(0,600))
    throw error
  } finally { await context.close() }
}

;(async()=>{
  const browser = await chromium.launch({channel:'chrome',headless:true})
  try { await run(browser) } finally { await browser.close() }
})().catch(err=>{console.error(err); process.exitCode=1})
