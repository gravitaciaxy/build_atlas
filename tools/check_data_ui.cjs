// Browser regression for the packaged graph, market and local build comparisons.
'use strict'
const {chromium}=require('playwright-core')
const assert=require('node:assert/strict')
const port=Number(process.argv[2])
assert(Number.isInteger(port)&&port>0&&port<65536)
const base='http://127.0.0.1:'+port
;(async()=>{
  const browser=await chromium.launch({channel:'chrome'})
  try{
    const page=await browser.newPage({viewport:{width:1366,height:880}})
    const errors=[]
    page.on('pageerror',err=>{errors.push(err.message);console.error(err.message)})
    page.setDefaultTimeout(60000)
    await page.route('**/*',route=>{
      const req=route.request(), url=new URL(req.url())
      if(url.origin!==base)return route.abort()
      if(url.pathname==='/api/account')return route.fulfill({json:{available:false,connected:false}})
      if(req.method()!=='GET'&&url.pathname!=='/api/build-summary')return route.abort()
      return route.continue()
    })
    const fits=async tag=>{
      for(const width of [375,1366]){
        await page.setViewportSize({width,height:880})
        const w=await page.evaluate(()=>document.documentElement.scrollWidth)
        assert(w<=width+1,tag+' overflow '+w+' at '+width)
      }
    }
    const click=async selector=>page.locator(selector).first().click()
    await page.goto(base+'/#coverage')
    await click('#ruleReview > summary')
    await click('#rulePages [data-kind=flag]')
    await page.locator('#rulePages [aria-pressed=true][data-kind=flag]').waitFor()
    await click('#rulePages details summary')
    await fits('audit')
    await click('#ruleNext')
    await page.locator('#rulePrev').waitFor()
    for(const key of ['inherited','conflicts','implicit','unknown']){
      const filter='#rulePages [data-kind='+key+']'
      await click(filter)
      await page.locator(filter+'[aria-pressed=true]').waitFor()
      await click('#rulePages details summary')
      assert(await page.locator('#rulePages details').first().locator('a[href^="https:"]').count()>0)
      await fits(key)
    }
    console.log('RULES_OK')
    const {snapshots}=await (await page.request.get(base+'/api/overview')).json()
    assert.equal(snapshots.length,11)
    const id='gem:Metadata/Items/Gems/SkillGemIceNova'
    await page.goto(base+'/#graph/'+snapshots[0].sid+'/'+encodeURIComponent(id))
    await click('#historyPanel > summary')
    await page.fill('#fieldSearch','/props/requirementsByLevel/15/reqInt')
    await click('#fieldRows button[data-path]')
    const entries=page.locator('#seriesValues tbody tr')
    await entries.first().waitFor()
    assert.equal(await entries.count(),11)
    assert.match(await entries.first().innerText(),/146/)
    assert.match(await entries.nth(4).innerText(),/113/)
    await fits('timeline')
    console.log('TIMELINE_OK')
    await page.goto(base+'/#market/guides')
    await page.locator('#mkTrees article').first().waitFor()
    const heroes=await page.locator('#mkHero option').allTextContents()
    assert.equal(heroes.length,10)
    for(const hero of heroes){
      await page.selectOption('#mkHero',hero)
      assert.equal(await page.locator('#mkTrees article').count(),2)
      assert.equal(await page.locator('#mkStages').isVisible(),hero==='Duelist')
      await fits(hero)
    }
    if(process.env.ATLAS_SHOTS)await page.screenshot({path:process.env.ATLAS_SHOTS+'/guides.png'})
    console.log('GUIDES_OK',heroes.length)
    await page.goto(base+'/#market/builds')
    const {build}=await (await page.request.get(base+'/api/example?hero=Witch')).json()
    await page.fill('#mkBuild',build)
    await click('#mkImport button[type=submit]')
    await page.locator('#mkTree').waitFor()
    assert.equal(await page.locator('#mkStage').count(),0)
    await page.selectOption('#mkTree',{index:1})
    assert(await page.locator('[data-tree-ref="1"]').isVisible())
    await fits('snapshot')
    assert.deepEqual(errors,[])
    console.log('BUILD_VS_GUIDE_OK')
  }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1})
