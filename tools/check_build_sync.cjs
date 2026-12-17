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
const knight = JSON.parse(readFileSync(join(root,'data','knight.json'),'utf8'))
const leveling = {
  guides:[{author:knight.author,target:'Knight',source:knight.source,
    stages:[{title:'Акт 2',fromLevel:knight.from_level,toLevel:knight.to_level,groups:knight.groups,items:[]}]},
    ...JSON.parse(readFileSync(join(root,'data','market','guides.json'),'utf8'))],
  gems:{Cyclone:{level:22,tier:7,str:24,dex:24,setup:'Dual Swords, Two Hand Sword'},
    "Gladiator's Prowess":{level:31,tier:9},'Charged Slash':{level:0,tier:1}}
}
const hero = '#mbBody .lvHero h2'
function xml(level, group=1) {
  return template.replace('<Build level="17"', '<Build level="' + level + '"')
    .replace('mainSocketGroup="1"', 'mainSocketGroup="' + group + '"')
}

async function run(browser) {
  const context = await browser.newContext({serviceWorkers:'block'})
  const page = await context.newPage()
  page.setDefaultTimeout(7500)
  await page.clock.install()
  const requests = [], errors = [], calculated = [], scenarios = []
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
  let level = 17, otherHero = false, logLevel = null, version=1, reject=false
  let sourceTime = 1700000000, localMatch='hash', progressUnavailable=false
  function progress(sourceLevel) {
    return {online:true, sourceLevel, playerLevel:logLevel, level:logLevel,
      act:2, name:'Mawdun Quarry', zoneAt:'2026/12/15 10:11:12', levelAt:'2026/12/15 10:11:13',
      enemyLevel:logLevel?30:null, areaLevel:30, penalty:logLevel?-10:null,
      recent:logLevel?[{name:'Mawdun Quarry',level:logLevel,levelAt:'2026/12/15 10:11:13'}]:[]}
  }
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
    if(path === '/' || /^\/[a-z0-9_-]+\.(js|css|svg|json|webp|png|woff2)$/.test(path)){
      const file = path === '/' ? 'index.html' : path.slice(1)
      return route.fulfill({path:join(root, 'web', file)})
    }
    const body = request.method() === 'POST' ? request.postDataJSON() : {}
    switch(path){
      case '/api/overview':
        return json({apiVersion:9, pobDesktop:true, snapshots:[{sid:21, pob:'v0.26.0'}], rewards:[],leveling})
      case '/api/passive-route': {
        const from={id:97,name:'Attack Speed',x:0,y:0,owned:true,stats:[]}
        const next={id:7,graphId:'passive:7',name:'Strike',x:100,y:50,notable:true,stats:['10% increased Attack Damage']}
        return json({path:[next],fromName:from.name,fromId:from.id,goal:next.name,focus:body.focus,
          reason:'Тестовый маршрут',map:{nodes:[from,next],edges:[[from.id,next.id]]}})
      }
      case '/api/example': return json({build:xml(17)})
      case '/api/market':
        return url.searchParams.get('rates')==='1' ?
          json({groups:{Currency:{unit:'divine',rates:{},names:{}}}}) : unknown()
      case '/api/live': return json({migrated:true, version, level:17, claimed:[]})
      case '/api/character-progress':
        assert.equal(body.source.name,name)
        if(progressUnavailable)return json({error:'Unavailable'},503)
        return json(progress(body.sourceLevel))
      case '/api/optimize': {
        const target={id:7,name:'Strike',stats:['10% increased Attack Damage']}
        if(body.tree.mode==='inspect')return json({tree:{spent:16,maximum:40,targets:[target]}})
        assert.equal(body.passiveAdvice,true)
        assert.equal(body.strict,true)
        const original={skillId:undefined,weaponSet:1,level:logLevel,enemy:'None',enemyLevel:30,
          stats:{TotalDPS:25},passives:{spent:16},unchangedUtility:true,warnings:['Flask 1']}
        return json({original:[original],evaluated:2,verified:!reject,
          ranked:reject?[]:[{tree:{target},score:30,scenarios:[{stats:{},passives:{spent:17}}]},{score:25}],
          rejected:reject?[{reasons:['Missing Strength'],warnings:['Check gear']}]:[]})
      }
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
          return json({file:'fixture.xml', match:localMatch, matches:1, digest, build})
        return json({name, sourceTime, digest, build, level, mainGroup:1,
          groups:skills.map((skill,i)=>({name:skill, index:i+1, enabled:true})),
          warnings:['Medallion','По оценке PoB сейчас акт 3.']})
      }
      case '/api/character-group':
        return json({build:body.build.replace(/mainSocketGroup="\d+"/, 'mainSocketGroup="' + body.index + '"')})
      case '/api/build-summary': return json({groups:skills.map(skill => [skill])})
      case '/api/calculate': {
        scenarios.push(body.combat)
        const sourceLevel = Number(body.build.match(/<Build level="(\d+)"/)?.[1])
        const game=body.game?progress(sourceLevel):undefined
        const lvl=game?.playerLevel||sourceLevel
        const group = Number(body.build.match(/mainSocketGroup="(\d+)"/)?.[1])
        if(!lvl || !skills[group-1])return json({error:'Invalid test XML'}, 400)
        calculated.push(lvl)
        const original = body.persist ? body.build.replace('<Notes>do-not-keep</Notes>', '') : undefined
        const manual=body.combat?.mode==='manual'
        const cleanBuild=original?.replace(/<Build level="\d+"/,'<Build level="'+lvl+'"')
          .replace('<PathOfBuilding2>',manual?'<PathOfBuilding2 atlasCombat="manual">':'<PathOfBuilding2>')
        const combat={rage:0,frenzy:0,power:0,endurance:0,moving:false,momentum:false,
          rageMax:44,frenzyMax:3,powerMax:3,enduranceMax:3,sources:{rage:['Rage I']},
          squireMark:true,hasMomentum:false,...(manual?{...body.combat,originalDPS:20}:{})}
        const adaptive={primary:skills[group-1],linked:group===1?['Rapid Attacks I']:[],supports:[],
          ranks:[1,17,22,32].map((level,i)=>({level,rank:i+1}))}
        return json({warnings:[], cleanBuild,adaptive,sourceBuild:game?.playerLevel||manual?original:undefined,
          progress:game,links:[['Charged Slash','Rapid Attacks I'],['Sword Slash']], before:{
          combat, level:lvl, className:'Duelist', mainGroup:group, skill:skills[group-1],
          enemy:'None', enemyLevel:game?.enemyLevel||lvl, weaponSet:1, requiredLevel:1,
          items:{'Weapon 1':'Bastard Sword'}, weaponTypes:{'Weapon 1':'Two Hand Sword'},
          stats:{Life:130+12*lvl, EnergyShield:0, TotalEHP:400, TotalDPS:25, Str:28, Dex:25,
            FireResist:10, ColdResist:10, LightningResist:10, ChaosResist:0}
        }})
      }
      default: return unknown()
    }
  })

  const waitBuild = async (lvl,group=1) => {
    // The free plan places its main skill in h1, a guide places it in h2.
    await page.locator('#mbBody .lvHero').filter({hasText:skills[group-1]})
      .filter({has:page.locator('h2').filter({hasText:' · ' + lvl + ' ур.'})}).waitFor()
    assert.equal(await page.evaluate(()=>window.personalExport().build), xml(lvl,group))
  }
  const settings = async (section,tab=page) => {
    const expand = async (selector,summary) => {
      if(await tab.locator(selector).getAttribute('open')===null)await tab.click(summary)
    }
    await expand('#mbManage','#mbManageTitle')
    if(section)await expand(section,section+' > summary')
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
    await page.locator(hero+', #mbBegin').waitFor()
    await tick()
    assert.equal(requests.length, before, 'A stopped source kept polling')
  }

  try {
    await page.goto(origin+'/#character')
    await page.click('#mbBegin')
    await waitBuild(17)
    assert.equal(requests[0].path,'/api/pob-last')
    assert.deepEqual(scenarios.at(-1),{mode:'auto'})
    await page.click('#mbCombat > summary')
    assert.match(await page.innerText('#mbCombat'),/Sniper’s Mark/)
    await page.selectOption('#mbCombatMode','manual')
    await page.fill('#mbCombatRage','45')
    assert.equal(await page.evaluate(()=>document.querySelector('#mbCombatForm').checkValidity()),false)
    await page.fill('#mbCombatRage','12')
    await page.fill('#mbCombatFrenzy','2')
    await page.check('#mbCombatMoving')
    await tick()
    assert.equal(await page.inputValue('#mbCombatRage'),'12')
    await page.click('#mbCombatApply')
    await page.locator('#mbCombat').filter({hasText:'20 DPS → 25 DPS'}).waitFor()
    assert.deepEqual(scenarios.at(-1),{mode:'manual',rage:12,frenzy:2,power:0,endurance:0,moving:true,momentum:false})
    assert.equal(await page.evaluate(()=>window.personalSourceBuild()),xml(17))
    assert.match(await page.evaluate(()=>window.personalExport().build),/atlasCombat="manual"/)
    await page.reload()
    await page.locator('#mbCombat > summary').filter({hasText:'Rage 12'}).click()
    assert.equal(await page.evaluate(()=>window.personalExport().combatLabel),'Вручную · Rage 12 · Frenzy 2 · В движении')
    await page.selectOption('#mbCombatMode','original')
    await page.click('#mbCombatApply')
    await page.locator('#mbCombat > summary').filter({hasText:'Из PoB'}).waitFor()
    await waitBuild(17)
    assert.equal(await page.evaluate(()=>window.characterSnapshot().auto),true)
    console.log('Combat defaults, manual values, reload and original XML with the live link intact')
    await page.locator('.lvStages [aria-current="step"][data-stage="1"]').waitFor()
    await page.locator('#lvRoute a[href*="passive"]').first().waitFor()
    await settings('#charConnect')
    await page.click('#charRefreshHelp > summary')
    assert.match(await page.innerText('#charRefreshHelp'),/pob-refresh\.cmd[\s\S]*Auto-refresh \(3 min\)/)
    assert.match(await page.innerText('#charSource'),/локальный файл каждые 10 с/)
    const originalStamp = await page.innerText('#charSourceTime')
    const beforeRefresh = calculated.length
    await settings('#mbReplace')
    await page.fill('#mbCode','draft')
    sourceTime+=180
    await tick()
    assert.equal(await page.inputValue('#mbCode'),'draft')
    assert.equal(await page.innerText('#charSourceTime'),originalStamp)
    await page.click('#mbReset')
    await page.selectOption('#charGroup','2')
    await tick()
    await page.waitForFunction(t=>document.querySelector('#charSourceTime')?.textContent===
      new Date(t*1000).toLocaleString('ru-RU'),sourceTime)
    assert.notEqual(await page.innerText('#charSourceTime'),originalStamp)
    assert.equal(await page.inputValue('#charGroup'),'2')
    assert.equal(calculated.length,beforeRefresh)
    console.log('Fresh PoB timestamp without recalculation, draft loss or resetting a pending skill')
    await page.click('#charSwitch')
    await waitBuild(17,2)
    assert.deepEqual(scenarios.at(-1),{mode:'original'})
    await page.reload()
    await waitBuild(17,2)
    await settings()
    assert.equal(await page.inputValue('#charGroup'),'2')
    console.log('Selected group and character restored after reload')

    level=16
    await tick()
    await page.locator('#charMessage').filter({hasText:'уровень ниже предыдущего'}).waitFor()
    await waitBuild(17,2)
    assert.equal(await page.evaluate(()=>window.personalExport().sourceLevel),17)
    level=17
    progressUnavailable=true
    version++
    await tick()
    await page.locator('#mbProgressError').waitFor()
    await waitBuild(17,2)
    progressUnavailable=false
    await tick()
    await page.waitForSelector('#mbProgressError',{state:'detached'})
    console.log('Older character responses are ignored and interrupted progress checks recover')

    logLevel=29
    version++
    await tick()
    await waitBuild(29,2)
    assert.equal(await page.evaluate(()=>window.personalSourceBuild()),xml(17,2))
    await tick()
    await page.locator('#charMessage').filter({hasText:'В Client.txt уровень выше'}).waitFor()
    assert.equal(await page.evaluate(()=>window.campaignProfile().level),29)
    assert.match(await page.innerText('.mbLocation'),/Mawdun Quarry.*30/)
    assert.match(await page.textContent('#mbWarnings'),/Medallion/)
    assert.doesNotMatch(await page.textContent('#mbWarnings'),/акт 3/)
    await page.locator('#mbHistory > summary').click()
    assert.match(await page.innerText('#mbHistory ol'),/29 ур\./)
    await page.uncheck('#mbFollow')
    await waitBuild(17,2)
    assert.match(await page.textContent('#mbWarnings'),/акт 3/)
    await page.reload()
    await tick()
    await waitBuild(17,2)
    await page.locator('#mbHistory > summary').click()
    assert.equal(await page.isChecked('#mbFollow'),false)
    await page.check('#mbFollow')
    await waitBuild(29,2)
    await page.click('#lvCompare > summary')
    await page.check('#mbPoint')
    await page.click('#mbFind')
    await page.locator('#mbPlan .lvMap').waitFor()
    assert.match(await page.innerText('#mbPlan'),/Strike · №7/)
    assert.match(await page.innerText('#mbPlan'),/Attack Speed · №97/)
    assert.match(await page.innerText('#mbPlan'),/флаконов/)
    reject=true
    await page.click('#mbFind')
    await page.locator('#mbPlan').filter({hasText:'Missing Strength'}).waitFor()
    assert.match(await page.innerText('#mbPlan'),/Check gear/)
    logLevel=null
    version++
    await tick()
    await waitBuild(17,2)
    assert.equal(await page.isChecked('#mbPoint'),false)
    console.log('Log-only refresh, PoB restore, one-point map and visible strict rejection')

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

    await settings()
    await page.click('#charAuto')
    await checkNoPoll()
    await waitBuild(18,2)
    await settings()
    await page.click('#mbForget')
    await page.waitForFunction(()=>!window.personalExport().build)
    await checkNoPoll()
    assert.equal(await page.evaluate(()=>window.personalExport().build),'')
    console.log('Disabling updates and forgetting a build both survived reload')

    await settings('#charConnect')
    await page.fill('#charName',name)
    await page.click('#charFind')
    await waitBuild(18)
    assert.deepEqual(scenarios.at(-1),{mode:'original'})
    await page.reload()
    await waitBuild(18)
    level = 19
    await tick()
    await waitBuild(19)
    assert.equal(requests.at(-1).path,'/api/local-character')
    assert.equal(requests.at(-1).name,name)
    console.log('Saved XML by nickname, reload and automatic update')

    localMatch='filename'
    level=20
    await tick()
    await page.locator('#mbAlert').filter({hasText:'Совпало только имя файла'}).waitFor()
    await waitBuild(19)
    await page.reload()
    await waitBuild(19)
    await page.locator('#mbAlert').filter({hasText:'Совпало только имя файла'}).waitFor()
    assert.equal(await page.evaluate(()=>window.characterSnapshot().source.match),'hash')
    localMatch='hash'
    await tick()
    await waitBuild(20)
    console.log('A filename fallback cannot displace a confirmed hero, even on reload')

    await settings('#mbReplace')
    await page.fill('#mbCode',xml(20).replace('<Tree ', '<Notes>do-not-keep</Notes><Tree '))
    await page.click('#mbForm button[type=submit]')
    // The old and new builds have the same title, level and cleaned XML.
    // Wait for the manual save to finish before simulating a fresh launch.
    await page.waitForFunction(()=>!window.personalDirty()&&!window.characterSnapshot())
    await waitBuild(20)
    await checkNoPoll()
    await waitBuild(20)
    await settings('#mbReplace')
    await page.click('#mbDemo')
    await waitBuild(17)
    assert.equal(await page.evaluate(()=>window.campaignProfile()),null)
    await checkNoPoll()
    await waitBuild(20)
    console.log('Manual import kept only the clean XML and survived a demo preview')

    calculated.length = 0
    await writeXml(21)
    await settings('.ps-panel')
    await page.click('.ps-pick')
    await waitBuild(21)
    await settings()
    await page.locator('.ps-status').filter({hasText:'Автообновление включено'}).waitFor()
    await settings('#mbReplace')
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
    await settings(null,second)
    await second.locator('.ps-status').filter({hasText:'Автообновление включено'}).waitFor()
    await tick()
    await writeXml(22)
    await tick()
    await page.locator('#optName').filter({hasText:'22 ур.'}).waitFor()
    await second.locator(hero).filter({hasText:'22 ур.'}).waitFor()
    await second.locator('.lvStages [aria-current="step"][data-stage="2"]').waitFor()
    await second.close()
    await page.click('header nav a[href="#character"]')
    await waitBuild(22)
    await settings('.ps-panel')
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
