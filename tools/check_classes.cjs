// Real local calculator, isolated storage. No access to account, files, or live log.
'use strict'
const {chromium}=require('playwright-core')
const assert=require('node:assert/strict')
const port=Number(process.argv[2]||8726)
assert(Number.isInteger(port)&&port>0&&port<65536)
const base='http://127.0.0.1:'+port
const manual=process.argv.includes('--import')
const classes=['Druid','Duelist','Huntress','Mercenary','Monk','Ranger','Shadow','Sorceress','Warrior','Witch']

;(async()=>{
  const browser=await chromium.launch({channel:'chrome'})
  const p=await browser.newPage({viewport:{width:1366,height:930}})
  p.setDefaultTimeout(75000)
  const errors=[]
  const weapons={Druid:'Talisman',Duelist:'Sword',Huntress:'Spear',Mercenary:'Crossbow',Monk:'Quarterstaff',
    Ranger:'Bow',Shadow:'Dagger',Sorceress:'Staff',Warrior:'Mace',Witch:'Wand'}
  await p.context().grantPermissions(['clipboard-write'],{origin:base})
  await p.addInitScript(()=>{
    Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>{window.copiedVendor=text}}})
  })
  p.on('pageerror',err=>errors.push(err.message))
  await p.route('**/*',route=>{
    const req=route.request(),url=new URL(req.url())
    if(url.origin!==base)return route.abort()
    if(url.pathname==='/api/live')return route.fulfill({json:{migrated:true,level:1,claimed:[],steps:[],version:1}})
    if(url.pathname==='/api/zones')return route.fulfill({json:[]})
    if(url.pathname==='/api/account')return route.fulfill({json:{available:false,connected:false}})
    if(req.method()!=='GET'&&!['/api/passive-route','/api/calculate'].includes(url.pathname))return route.abort()
    return route.continue()
  })
  const screenshot=async name=>{
    if(process.env.ATLAS_SHOTS)await p.screenshot({path:process.env.ATLAS_SHOTS+'/'+name+'.png',fullPage:true})
  }
  const layout=async width=>{
    await p.setViewportSize({width,height:930})
    assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0)
  }
  try{
    await p.goto(base+'/#character')
    await p.waitForSelector('#mbClass')
    assert.deepEqual(await p.locator('#mbClass option').allTextContents(),classes)
    await screenshot('start')
    await layout(375)
    await layout(1366)
    for(const hero of classes){
      if(manual){
        const url=base+'/api/example?hero='+hero
        const {build}=await (await p.request.get(url)).json()
        if(!await p.locator('#mbManage').evaluate(el=>el.open))await p.click('#mbManageTitle')
        if(!await p.locator('#mbReplace').evaluate(el=>el.open))await p.click('#mbReplace > summary')
        await p.fill('#mbCode',build)
      }else await p.selectOption('#mbClass',hero)
      const request=p.waitForResponse(r=>r.url().endsWith('/api/calculate'))
      await p.click(manual?'#mbForm button[type=submit]':'#mbDemo')
      const response=await request
      const result=await response.json()
      assert.equal(response.status(),200,hero+' '+result.error)
      assert.equal(result.before.className,hero)
      assert(result.adaptive?.ranks.length>1,hero+' missing gem progression')
      assert(result.adaptive?.supports.length>0,hero+' missing support choices')
      await p.waitForSelector('#lvPath .lvMap')
      assert.match(await p.innerText('.lvHero .eyebrow'),new RegExp(hero,'i'))
      if(!manual)assert.equal(await p.inputValue('#lvClass'),hero)
      else{
        assert.equal(await p.locator('#lvClass').count(),0)
        const label=await p.innerText('.lvHero h1')
        await p.reload()
        await p.waitForSelector('#lvPath .lvMap')
        assert.equal(await p.innerText('.lvHero h1'),label)
        assert.equal(await p.evaluate(()=>window.personalExport().className),hero)
      }
      assert.equal(await p.locator('.lvStages button').count(),4)
      assert.equal(await p.locator('.lvStages [aria-current=step]').count(),1)
      assert.equal(await p.locator('.lvStages [aria-pressed=true]').count(),1)
      assert((await p.locator('.lvNodes li').count())>0)
      if(hero!=='Duelist'){
        const page=await p.innerText('.lvHero h1')+' '+await p.innerText('#lvStageView')
        assert.doesNotMatch(page,/Knight|Duelist|Cyclone|Greentusk|Charged Slash|Bloodied Blade|Загрузи пример|Choose a leveling goal/i)
        assert(page.includes(result.adaptive.primary))
        assert(page.includes(result.adaptive.supports[0]))
        assert.equal(await p.inputValue('#lvFocus'),result.adaptive.focus)
        assert.equal(await p.locator('#lvReady progress').count(),1)
      }
      if(hero==='Ranger'||hero==='Witch')await screenshot(hero)
      await p.click('.lvVendor summary')
      const filter=await p.textContent('#lvRegex')
      assert.match(filter,/^"[a-z ^|]+"$/)
      const match=new RegExp(filter.slice(1,-1),'i')
      assert(match.test(weapons[hero]),hero+' '+filter+' '+JSON.stringify(result.before.weaponTypes))
      if(hero==='Ranger')assert(!match.test('Crossbow'))
      assert(match.test('12% increased Movement Speed'))
      assert(!match.test('Socketed Jewel'))
      await p.click('#lvCopyRegex')
      assert.equal(await p.evaluate(()=>window.copiedVendor),filter)
      await layout(375)
      await layout(1366)
      const current=await p.innerText('#lvReady')
      await p.locator('.lvStages button').last().click()
      assert.notEqual(await p.innerText('#lvReady'),current)
      const nextFilter=await p.textContent('#lvRegex')
      if(manual||hero!=='Duelist'){
        const {ranks}=result.adaptive
        const currentRank=ranks.filter(r=>r.level<=result.before.level).at(-1)||ranks[0]
        for(const [key,term] of [['Int','to intelligence'],['Dex','to dexterity'],['Str','to strength']]){
          const missing=r=>r[key.toLowerCase()]>result.before.stats[key]
          assert.equal(filter.includes(term),missing(currentRank),hero+' current '+term)
          assert.equal(nextFilter.includes(term),missing(ranks.at(-1)),hero+' final '+term)
        }
      }
      await p.click('.lvBack')
      assert.equal(await p.textContent('#lvRegex'),filter)
      assert.equal(await p.innerText('#lvReady'),current)
      await layout(375)
      await layout(1366)
      await p.click('nav [href="#campaign"]')
      await p.waitForSelector('#campaignCharacter')
      assert.match(await p.innerText('#campaignCharacter'),new RegExp(hero))
      assert.equal(await p.locator('.guideReference:visible').count(),hero==='Duelist'?2:0)
      console.log(hero,result.adaptive.primary,result.adaptive.focus,result.adaptive.supports[0])
      // Navigate to a fresh document. A hash-only navigation during startup
      // could precede the installation of the hashchange listener.
      await p.goto(base+'/?after='+hero+'#character')
      await p.waitForSelector(manual?'#lvPath .lvMap':'#mbBegin')
      assert.deepEqual(errors,[])
    }
    console.log('PASS 10 classes, stages, recommendations, paths, campaign and layout',manual?'XML + reload':'preview')
  }catch(err){
    console.error(errors,await p.locator('#main').innerText().then(s=>s.slice(0,600)))
    throw err
  }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1})
