// Real graph and PoB in a fresh Chrome profile. Use an isolated local server.
// NODE_PATH points to playwright-core. No account, external requests or game files.
'use strict'
const assert=require('node:assert/strict')
const {chromium}=require('playwright-core')
const {readFileSync}=require('node:fs')
const {join}=require('node:path')
const port=Number(process.argv[2])
assert(Number.isInteger(port)&&port>0&&port<65536)
const origin='http://127.0.0.1:'+port
const xml=readFileSync(join(__dirname,'..','data','example.xml'),'utf8')
const widths=[320,375,640,768,850,1024,1280,1440,1920]

async function check(browser){
  const p=await browser.newPage({viewport:{width:1440,height:950}})
  const errors=[],calls={},responses={}
  const start=Date.now()
  const log=(...args)=>console.log(((Date.now()-start)/1000).toFixed(1),...args)
  p.setDefaultTimeout(125000)
  p.on('pageerror',err=>errors.push(err.stack))
  p.on('response',async r=>{
    const route=new URL(r.url()).pathname
    if(r.status()>=400)errors.push([r.status(),route])
    if(route==='/api/build-upgrades'||route==='/api/plan'){
      responses[route]=await r.json()
      log(route,r.status())
    }
  })
  await p.route('**/*',async route=>{
    const req=route.request(),url=new URL(req.url())
    if(url.origin!==origin)return route.abort()
    if(url.pathname==='/api/account')return route.fulfill({json:{available:false,connected:false}})
    if(url.pathname==='/api/live')return route.fulfill({json:{migrated:true,version:1,level:17,claimed:[]}})
    if(url.pathname==='/api/pob-trader'&&req.postDataJSON()?.action==='status')
      return route.fulfill({json:{state:'off'}})
    if(req.method()!=='GET'){
      if(!['/api/calculate','/api/passive-route','/api/build-upgrades','/api/plan','/api/build-warnings','/api/meta-supports'].includes(url.pathname)){
        errors.push('Unexpected request '+url.pathname)
        return route.abort()
      }
      calls[url.pathname]=(calls[url.pathname]||0)+1
    }
    await route.continue()
  })
  async function save(name){
    if(process.env.ADVISOR_SCREENSHOTS)await p.screenshot({path:join(process.env.ADVISOR_SCREENSHOTS,name+'.png')})
  }
  async function layout(section){
    for(const width of widths){
      await p.setViewportSize({width,height:950})
      const overflow=await p.evaluate(()=>{
        const host=document.getElementById('lvAdvice')
        return [document.documentElement.scrollWidth-innerWidth,host.scrollWidth-host.clientWidth]
      })
      assert(Math.max(...overflow)<=1,section+' '+width+' '+overflow)
    }
    await p.setViewportSize({width:1440,height:950})
    assert.deepEqual(errors,[])
  }
  const jump=selector=>p.evaluate(s=>window.scrollTo(0,document.querySelector(s).getBoundingClientRect().top+scrollY-10),selector)
  const wait=async()=>{
    await p.waitForSelector('#avGear[aria-busy=false] .avLead strong')
    await p.waitForSelector('#avTree .avTag')
  }
  await p.goto(origin+'/')
  await p.waitForSelector('#mbBegin')
  log('fresh profile')
  const cases=await p.evaluate(()=>{
    const stats={FireResist:75,ColdResist:75,LightningResist:75,ChaosResist:100,
      MissingFireResist:0,MissingColdResist:0,MissingLightningResist:0,MissingChaosResist:0,
      EffectiveMovementSpeedMod:1.18}
    function test(hits,focus){
      const base={stats,level:75,profile:{ci:true,projectile:true,hits}}
      const model=window.waystoneAdvice(base,focus)
      const tone=value=>model.check(value).match(/class="avRule (\w+)"/)?.[1]
      return {ready:model.covered&&!model.early,farm:model.headline,
        chaos:tone('Monsters deal 10% of Damage as Extra Chaos Damage'),
        armour:tone('Монстры бронированы'),resistance:tone('+20% to Monster Elemental Resistance'),
        hidden:tone('Неопознано'),extra:tone('Monsters deal 20% of Damage as Extra Cold Damage'),
        stacked:model.check('Monsters deal 20% of Damage as Extra Cold Damage\n20% increased Monster Damage').includes('avVerdict avoid')}
    }
    return [test({Physical:200},'projectile'),test({Physical:30,Lightning:170},'projectile'),
            test({Lightning:200},'minion')]
  })
  assert(cases[0].ready&&cases[0].stacked)
  assert.match(cases[0].farm,/Разлом|Breach/)
  assert.deepEqual([cases[0].chaos,cases[0].hidden,cases[0].extra],['fit','avoid','care'])
  assert.deepEqual(cases.map(c=>[c.armour,c.resistance]),[['avoid','fit'],['fit','avoid'],['care','care']])
  const load=async build=>assert(await p.evaluate(value=>window.setPersonalBuild(value,{sameSource:true}),build))
  await load(xml)
  log('accepted')
  await p.waitForSelector('#avMaps .avLead')
  await save('import')
  await wait()
  await layout('overview')
  await save('overview')
  log((await p.innerText('#lvAdvice')).replace(/\n/g,' '))
  const report=responses['/api/build-upgrades'],plan=responses['/api/plan']
  assert.equal(report.before.level,17)
  assert.equal(report.upgrades[0].slot,'Weapon 1')
  assert(report.upgrades[0].major&&report.upgrades[0].values.TotalDPS>20)
  for(const slot of ['Ring 1','Ring 2','Amulet'])assert(report.upgrades.some(r=>r.slot===slot))
  assert.equal(plan.winner.points,15)
  assert.equal(plan.interval,5)
  await p.click('[data-advice=Gear]')
  assert(await p.locator('#avGearBody details.avSwap').first().evaluate(n=>n.open))
  assert((await p.locator('#avGearBody .avActions a').first().getAttribute('href')).startsWith('https://www.pathofexile.com/trade2/search/poe2/'))
  await jump('#lvAdvice')
  await save('gear')
  await layout('gear')
  await p.click('[data-advice=Tree]')
  assert(await p.isHidden('#avGearBody'))
  assert.equal(await p.locator('#avTreeBody [data-chapter]').count(),3)
  assert.match(await p.innerText('.avStepGain'),/PoB/)
  const firstAction=plan.winner.actions[0]
  assert.equal(firstAction.name,'Attack Damage')
  assert.match(firstAction.graphId,/^option:/)
  await p.locator('.avPath a').first().click()
  await p.waitForFunction(name=>document.querySelector('main h2')?.innerText.includes(name),firstAction.name)
  await p.goBack()
  await wait()
  await p.click('[data-advice=Tree]')
  for(let i=0;i<3;i++){
    await p.click('[data-chapter="'+i+'"]')
    await jump('#avTreeBody')
    await save('route'+(i+1))
    assert.equal(await p.locator('.avPath li').count(),5)
    assert.equal(await p.locator('.avDiagram .future').count(),5)
    assert.equal(await p.locator('.avPath li>span').first().innerText(),String(1+5*i))
    await layout('route'+i)
  }
  await p.click('[data-advice=Maps]')
  assert(await p.locator('.avAtlas a').count()>3)
  await p.fill('#avStone','20% increased Monster Damage\n+20% more Waystones found in Area\nМонстры наносят 12% от их урона в виде дополнительного урона от молнии\n<iframe src="about:blank">')
  assert.equal(await p.locator('#avCheck .avRule.avoid').count(),2)
  assert.equal(await p.locator('#avCheck .avRule.bonus').count(),1)
  assert.equal(await p.locator('#avCheck iframe').count(),0)
  assert.match(await p.innerText('#avCheck .avUnknown'),/iframe/)
  assert(await p.isVisible('#avCheck .avVerdict.avoid'))
  await jump('#avMapsBody')
  await save('waystones')
  await layout('waystones')
  await p.fill('#avStone','Area has patches of Mana Siphoning Ground\nМонстры накладывают цепких лиан при нанесении удара: 1\nAbysses lead to an Abyssal Boss\nПровалы Бездны в области всегда содержат награды')
  assert.equal(await p.locator('#avCheck .avRule.avoid').count(),3)
  assert.equal(await p.locator('#avCheck .avRule.bonus').count(),1)
  assert.equal(await p.locator('#avCheck .avUnknown').count(),0)
  await p.fill('#avStone','Область имеет участки замёрзшей земли\nОбласть содержит участки заряженной земли\n+25% к бонусу критического урона монстров')
  assert.equal(await p.locator('#avCheck .avRule.avoid').count(),2)
  assert.equal(await p.locator('#avCheck .avRule.care').count(),1)
  assert.equal(await p.locator('#avCheck .avUnknown').count(),0)
  await p.fill('#avStone','unknown modifier')
  assert(await p.isVisible('#avCheck .avVerdict.unknown'))
  await p.fill('#avStone','')
  await jump('.avAtlas')
  await save('atlas')
  await p.reload()
  await wait()
  log('restored')
  await p.waitForTimeout(1700)
  for(const key of ['calculate','build-upgrades','plan'])assert.equal(calls['/api/'+key],1,'duplicate '+key)
  await load(xml.replace('<Build level="17"','<Build level="65"'))
  assert(await p.isVisible('#avPrep'))
  assert(!await p.isVisible('#avGear .avLead strong'))
  await wait()
  assert.equal(responses['/api/build-upgrades'].before.level,65)
  assert.equal(responses['/api/plan'].level,65)
  assert.match(await p.innerText('#avPrep'),/65/)
  await jump('.lvHero')
  await save('maps65')
  await layout('early endgame')
  await p.click('[data-advice=Gear]')
  await p.click('#avGearBody a[href="#optimizer/trade"]')
  await p.waitForSelector('#optLive[aria-pressed=true]')
  await p.waitForSelector('#optTrader [data-trader="install"]')
  await p.goBack()
  await wait()
  await p.click('[data-advice=Gear]')
  await p.locator('#avGearBody [data-sim]').first().click()
  await p.waitForURL('**/#optimizer')
  await p.waitForFunction(()=>[...document.querySelectorAll('textarea')].some(n=>n.value.includes('Atlas Trial')))
  assert.deepEqual(errors,[])
  log('ADVISOR_OK',calls)
}

;(async()=>{
  const browser=await chromium.launch({channel:'chrome'})
  try{await check(browser)}finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1})
