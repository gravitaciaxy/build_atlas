// node tools/check_farming.cjs PORT. Only use an isolated tracker with no log.
'use strict'
const assert = require('node:assert/strict')
const {chromium} = require('playwright-core')
const base='http://127.0.0.1:'+Number(process.argv[2])
;(async()=>{
  const browser=await chromium.launch({channel:'chrome'})
  try{
    const page=await browser.newPage()
    const errors=[]
    page.on('pageerror',err=>errors.push(err.message))
    page.setDefaultTimeout(10000)
    await page.route('**/*',route=>{
      const request=route.request()
      if(new URL(request.url()).origin!==base)return route.abort()
      return route.continue()
    })
    await page.goto(base+'/#campaign')
    await page.locator('#farmPlan').waitFor()
    const en=await page.locator('html').getAttribute('lang')==='en'
    assert.equal(await page.locator('#farmUseLevel').count(),0)
    await page.evaluate(()=>{
      if(live.online)throw new Error('Requires isolated tracker')
      window.campaignProfile=()=>({level:75,className:'Ranger',stats:{FireResist:-7}})
      window.dispatchEvent(new Event('personalbuildchange'))
    })
    await page.locator('#farmUseLevel').waitFor()
    assert.match(await page.locator('#farmPlan').innerText(),/Ranger.*75/)
    assert.match(await page.locator('#farmPlan').innerText(),/Fire -7%/)
    assert.equal(await page.locator('#farmResult .farmMaps a').count(),5)
    for(const goal of ['xp','essences','unique']){
      await page.selectOption('#farmGoal',goal)
      if(goal==='xp')assert.match(await page.locator('#farmResult').innerText(),/Untainted Paradise/)
      if(goal==='essences')assert.match(await page.locator('#farmResult').innerText(),/The Silent Cave/)
      if(goal==='unique'){
        await page.selectOption('#farmTarget','unique:Heroic Tragedy')
        assert.match(await page.locator('#farmResult').innerText(),/Obscure Island.*Olroth/)
        await page.selectOption('#farmTarget','unique:Darkness Enthroned')
        assert.match(await page.locator('#farmResult').innerText(),/The Well of Souls.*Vessel of Kulemak/)
      }
      if(en)assert.doesNotMatch(await page.locator('#farmPlan').innerText(),/[а-яё]/i)
      for(const width of [375,1366]){
        await page.setViewportSize({width,height:820})
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),goal+' overflow')
      }
    }
    assert.deepEqual(errors,[])
    console.log('FARMING_OK',en?'en':'ru')
  }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1})
