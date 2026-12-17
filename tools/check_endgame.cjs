// node tools/check_endgame.cjs PORT against an isolated server with no account
// or game log. Run in each UI language. Optional ENDGAME_AXE=1 uses axe-core.
'use strict'
const assert=require('node:assert/strict')
const {chromium}=require('playwright-core')
const port=Number(process.argv[2])
assert(Number.isInteger(port)&&port>0&&port<65536)
const origin='http://127.0.0.1:'+port

async function run(browser){
  const page=await browser.newPage({viewport:{width:1366,height:940}})
  const errors=[],posts=[],accessibility=[]
  const failed=[]
  let requests=0,fail=true
  page.setDefaultTimeout(25000)
  page.on('pageerror',err=>errors.push(err.message))
  page.on('requestfailed',r=>{if(r.resourceType()==='script')failed.push([r.url(),r.failure()?.errorText])})
  await page.route('**/*',async r=>{
    const req=r.request(),url=new URL(req.url()),path=url.pathname
    if(url.origin!==origin)return r.abort()
    if(path==='/api/live')return r.fulfill({json:{migrated:true,version:1,level:1,claimed:[]}})
    if(path==='/api/account')return r.fulfill({json:{available:false,connected:false}})
    if(path==='/api/pob-trader'&&req.postDataJSON()?.action==='status')
      return r.fulfill({json:{state:'off'}})
    if(path==='/api/endgame'){
      requests++
      if(fail){fail=false;return r.fulfill({status:503,json:{}})}
    }
    if(req.method()!=='GET'){
      posts.push(path)
      if(!['/api/calculate','/api/passive-route','/api/plan','/api/build-upgrades',
            '/api/build-warnings','/api/meta-supports','/api/ascendancy-plan'].includes(path)){
        errors.push('Unexpected request '+path)
        return r.abort()
      }
    }
    return r.continue()
  })
  const checkAxe=async name=>{
    if(!process.env.ENDGAME_AXE)return
    if(!await page.evaluate(()=>!!window.axe)){
      await page.route(origin+'/endgame-axe.js',route=>route.fulfill({
        path:require.resolve('axe-core'),contentType:'text/javascript'}))
      await page.addScriptTag({url:origin+'/endgame-axe.js'})
    }
    const violations=await page.evaluate(async()=>(
      await axe.run({include:['header','#endgame']})
    ).violations.map(v=>[v.id,v.nodes.slice(0,4).map(n=>n.target)]))
    if(violations.length)accessibility.push([name,violations])
  }
  async function checkLayout(){
    for(const width of [320,375,390,500,610,720,840,850,1024,1180,1181,1280,1440,1920]){
      await page.setViewportSize({width,height:900})
      const bad=await page.evaluate(async()=>{
        await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
        return [document.documentElement,...document.querySelectorAll('header .top, header nav,#endgame,.atSplit,.atTools,.egGrid,.atGuide,.egDirectory,.atTrees')]
          .filter(el=>el.scrollWidth>el.clientWidth+1).map(el=>[el.id||el.className||el.tagName,el.scrollWidth,el.clientWidth])
      })
      assert.deepEqual(bad,[],JSON.stringify({width,bad}))
    }
    await page.setViewportSize({width:1366,height:940})
  }
  const go=async tab=>{
    await page.locator('header a[href="#'+tab+'"]').click()
    await page.waitForSelector(tab==='maps'?'#egSearch':'.atNode')
    assert.equal(await page.getAttribute('header nav a[aria-current=page]','href'),'#'+tab)
    assert.equal(await page.title(),await page.innerText('header nav a[aria-current=page]')+' · Build Atlas')
  }
  const next=()=>page.innerText('#atNext')
  const update=opts=>page.evaluate(params=>{
    // Exercise the same event listener used by an XML refresh. The real PoB
    // import and its persistence are tested separately below.
    window.personalMapBuild=()=>({
      base:{level:params.level??75,className:'Ranger',skill:params.skill||'Lightning Arrow',
        stats:{FireResist:75,ColdResist:params.cold??75,LightningResist:75,ChaosResist:22,
          MissingFireResist:0,MissingColdResist:75-(params.cold??75),MissingLightningResist:0,MissingChaosResist:53,
          EffectiveMovementSpeedMod:params.speed||1.25},
        profile:{attack:true,projectile:!params.melee,melee:!!params.melee,ci:!!params.ci,
          hits:params.melee?{Physical:400}:{Lightning:700}},items:params.worn||{}},
      goalItems:params.goal,demo:params.demo})
    window.dispatchEvent(new Event('personalbuildchange'))
  },opts)

  await page.goto(origin+'/#maps')
  await page.click('#endgame .egJoin button')
  await page.waitForSelector('#egSearch')
  const lang=await page.getAttribute('html','lang')
  assert.equal(requests,2)
  assert.equal(await page.locator('#egStone').count(),0)
  assert.equal(await page.getAttribute('.egJoin a','href'),'#character')
  assert.match(await page.innerText('#egCount'),/218/)
  await checkAxe('empty maps')
  await go('atlas')
  assert.equal(await page.locator('.atNode').count(),81)
  assert.equal(await page.locator('#atMark').count(),0)
  await go('maps')
  assert.equal(requests,2)
  await page.evaluate(()=>{window.originalMapBuild=window.personalMapBuild})
  await update({cold:35})
  assert.match(await page.innerText('#egPick'),/Barren Marsh/)
  const stone='Waystone (Tier 5)\nMonsters deal 24% of Damage as Extra Cold\n20% more Waystones found in Area'
  await page.fill('#egStone',stone)
  assert.equal(await page.locator('#egCheck .avRule.avoid').count(),1)
  await page.selectOption('#egFilter','risks')
  if(await page.isVisible('#egMore'))await page.click('#egMore')
  assert.match(await page.innerText('#egResults'),/Karui Castle/)
  assert.match(await page.innerText('#egResults'),/The Fractured Lake/)
  await page.focus('#egStone')
  await update({melee:true,skill:'Melee <img src=x onerror=alert(1)>',goal:{Belt:'Darkness Enthroned, Fine Belt'}})
  assert.match(await page.innerText('#egPick'),/The Silent Cave/)
  assert.match(await page.innerText('.egWanted'),/Vessel of Kulemak.*Darkness Enthroned/)
  assert.equal(await page.locator('.egBuild img[src=x]').count(),0)
  assert.equal(await page.inputValue('#egStone'),stone)
  assert.equal(await page.locator('#egCheck .avRule.avoid').count(),0)
  assert.equal(await page.locator('#egCheck .avRule.care').count(),1)
  assert.equal(await page.evaluate(()=>document.activeElement.id),'egStone')
  assert.match(await page.innerText('#egResults'),/Molten Vault/)
  assert.doesNotMatch(await page.innerText('#egResults'),/Karui Castle/)
  await update({goal:{Belt:'Darkness Enthroned, Fine Belt'},worn:{Belt:'Darkness Enthroned, Fine Belt'}})
  assert.equal(await page.locator('.egWanted').count(),0)
  assert.match(await page.innerText('#egResults'),/Hive Colony/)
  await page.selectOption('#egFilter','build')
  assert.equal(await page.locator('#egResults li').count(),1)
  assert.match(await page.innerText('#egResults'),/Untainted Paradise/)
  await page.selectOption('#egFilter','')
  assert.match(await page.innerText('#egPick'),/Untainted Paradise/)
  assert.match(await page.innerText('#egPick'),/Разлом.*Делириум|Breach.*Delirium/)
  await page.selectOption('#egGoal','gold')
  assert.match(await page.innerText('#egPick'),/Castaway/)
  await page.selectOption('#egGoal','')
  await page.selectOption('#egUnique',{label:'Heroic Tragedy'})
  assert.match(await page.innerText('#egDrop'),/Obscure Island.*Olroth/)
  await page.fill('#egSearch','Kulemak')
  assert.match(await page.innerText('#egResults'),/The Well of Souls/)
  await page.fill('#egSearch','Darkness Enthroned')
  assert.match(await page.innerText('#egResults'),/The Well of Souls/)
  await page.fill('#egSearch','<img onerror=alert(1)>')
  assert(await page.isVisible('#egNoResults'))
  await page.fill('#egSearch','')
  await page.selectOption('#egFilter','stones')
  assert.equal(await page.locator('#egResults li').count(),5)
  await page.selectOption('#egFilter','')
  await page.click('#egMore')
  assert.equal(await page.locator('#egResults li').count(),24)
  await checkLayout()
  await checkAxe('maps')
  if(lang==='en')assert.doesNotMatch(await page.innerText('#endgame'),/[а-яё]/i)

  await go('atlas')
  assert.equal(await next(),'Hiveblood Quantity')
  assert.equal(await page.locator('.atPath li').count(),4)
  assert.equal(await page.locator('.atNode.step').count(),4)
  assert.equal(await page.locator('.atEdges line.hot').count(),4)
  await checkAxe('atlas')
  await page.click('#atMark')
  assert.equal(await next(),'Diverse Control')
  assert.equal(await page.locator('.atPath li').count(),3)
  await page.click('#atUndo')
  assert.equal(await next(),'Hiveblood Quantity')
  await page.click('#atMark')
  await update({cold:35})
  assert.equal(await next(),'Scattered Relics')
  assert.equal(await page.locator('.atNode.done').count(),0)
  await page.click('#atMark')
  assert.equal(await next(),'Seasonal Blessing')
  await page.click('#atMark')
  assert.match(await next(),/Edict.s Aftermath/)
  await page.click('#atOwned summary')
  await page.locator('#atOwned [data-choose]').filter({hasText:'Scattered Relics'}).click()
  await page.click('#atUnmark')
  assert.match(await page.innerText('.atNotice'),/соединяет|connects/)
  await page.click('#atOwned summary')
  await page.click('#atReset')
  assert.equal(await page.locator('.atNode.done').count(),0)
  await page.click('#atUndo')
  assert.equal(await page.locator('.atNode.done').count(),2)
  await update({speed:1})
  assert.equal(await next(),'Diverse Control')
  assert.match(await page.innerText('.atBuild'),/Бездна|Abyss/)
  await update({ci:true})
  await go('maps')
  assert.match(await page.innerText('.egRes'),/Иммунитет|Immune/)
  await go('atlas')
  await update({melee:true})
  assert.match(await next(),/Edict.s Aftermath/)
  await page.fill('#atFind','Seasonal Blessing')
  await page.press('#atFind','ArrowDown')
  await page.keyboard.press('Enter')
  assert.equal(await next(),'Seasonal Blessing')
  assert(await page.isVisible('#atUnmark'))
  await page.click('#atUnmark')
  await page.click('#atReturn')
  assert.match(await next(),/Edict.s Aftermath/)
  await page.click('#atFit')
  assert.equal(await page.innerText('#atScale'),'100%')
  await page.click('#atIn')
  assert.equal(await page.innerText('#atScale'),'135%')
  await page.click('#atCenter')
  await page.locator('.atNode.chosen').focus()
  await page.keyboard.press('Home')
  assert(await page.locator('.atNode.start').evaluate(el=>el===document.activeElement))
  await page.keyboard.press('ArrowUp')
  assert(await page.evaluate(()=>document.activeElement.matches('.atNode:not(.start)')))
  await page.keyboard.press('Enter')
  assert(await page.locator('.atNode.chosen').evaluate(el=>el===document.activeElement))
  await checkLayout()
  let total=0
  for(const [tree,count] of Object.entries({generic:81,ritual:37,breach:33,expedition:25,delirium:32,abyss:36,temple:37})){
    await page.click('.atTrees a[href="#atlas/'+tree+'"]')
    await page.waitForSelector('.atTrees a[aria-current][href="#atlas/'+tree+'"]')
    assert.equal(await page.locator('.atNode').count(),count)
    total+=count
    await page.click('#atFit')
    const visible=await page.evaluate(()=>{
      const view=document.querySelector('.atScreen').getBoundingClientRect()
      return [...document.querySelectorAll('.atNode')].every(b=>{
        const r=b.getBoundingClientRect()
        return r.left>=view.left&&r.top>=view.top&&r.bottom<=view.bottom&&r.right<=view.right
      })
    })
    assert(visible,tree)
  }
  assert.equal(total,281)
  await page.click('.atTrees a[href="#atlas/breach"]')
  await page.waitForSelector('.atTrees a[aria-current][href="#atlas/breach"]')
  assert.equal(await next(),'Diverse Control')
  await page.click('.atNode.done')
  assert.equal(await next(),'Hiveblood Quantity')
  await checkAxe('selected node')
  if(lang==='en')assert.doesNotMatch(await page.innerText('#endgame'),/[а-яё]/i)
  await update({demo:true})
  assert.equal(await next(),'Hiveblood Quantity')
  await page.click('#atMark')
  await page.click('#atMark')
  await update({})
  assert.equal(await next(),'Diverse Control')
  await go('maps')
  assert.equal(await page.inputValue('#egStone'),stone)
  await page.click('#egClear')
  assert.equal(await page.inputValue('#egStone'),'')
  assert.equal(requests,2)
  assert(!posts.includes('/api/calculate'))
  // A real example calculated by the running PoB worker, without switching
  // to the character tab. Reopen this origin and check persisted marks.
  await page.evaluate(()=>{window.personalMapBuild=window.originalMapBuild})
  assert(await page.evaluate(async()=>{
    const {build}=await api('example')
    return window.setPersonalBuild(build,{sameSource:true})
  }))
  assert.match(await page.innerText('#egPick'),/Barren Marsh/)
  await page.fill('#egStone','Путевой камень (Ур. 5)\nМонстры бронированы')
  assert.match(await page.innerText('#egCheck .avTier'),/T5.*69.*17/)
  await go('atlas')
  await page.waitForSelector('.atNode')
  assert.equal(await next(),'Seasonal Blessing')
  await page.reload()
  await page.waitForSelector('#atNext').catch(async e=>{
    console.error('Reload',page.url(),errors,failed,(await page.innerText('body')).slice(0,600))
    throw e
  })
  assert.equal(await next(),'Seasonal Blessing')
  assert.equal(posts.filter(v=>v==='/api/calculate').length,1)
  await go('maps')
  assert.equal(await page.inputValue('#egStone'),'')
  assert.match(await page.innerText('#egPick'),/Barren Marsh/)
  assert.deepEqual(errors,[])
  assert.deepEqual(accessibility,[])
  console.log('ENDGAME_OK',lang,total,'passives, 7 trees, 218 map listings, live advice, restoration, keyboard, 14 widths')
}
;(async()=>{
  const browser=await chromium.launch({channel:'chrome'})
  try{await run(browser)}finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1})
