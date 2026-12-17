// Run with a local server with the catalogue enabled in a disposable profile.
'use strict'
const {chromium}=require('playwright-core')
const assert=require('node:assert/strict')
const port=Number(process.argv[2])
assert(Number.isInteger(port)&&port>0&&port<65536)
const base='http://127.0.0.1:'+port
;(async()=>{
  const browser=await chromium.launch({channel:'chrome'})
  try{
    const p=await browser.newPage({viewport:{width:1366,height:930}})
    const errors=[]
    p.on('pageerror',err=>{errors.push(err.message);console.error(err.message)})
    p.setDefaultTimeout(150000)
    await p.route('**/*',route=>{
      const req=route.request(), url=new URL(req.url())
      if(url.origin!==base)return route.abort()
      if(url.pathname==='/api/live')return route.fulfill({json:{migrated:true,level:1,claimed:[],steps:[],version:1}})
      if(url.pathname==='/api/zones')return route.fulfill({json:[]})
      if(url.pathname==='/api/account')return route.fulfill({json:{available:false,connected:false}})
      if(req.method()!=='GET'&&!['/api/passive-route','/api/calculate','/api/plan','/api/ascendancy-plan'].includes(url.pathname))return route.abort()
      return route.continue()
    })
    await p.goto(base+'/#character')
    await p.waitForSelector('#mbClass')
    const heroes=await p.locator('#mbClass option').allTextContents()
    assert.equal(heroes.length,10)
    const data=await (await p.request.get(base+'/api/overview')).json()
    assert(data.passiveMeta.count>=10)
    const check=async label=>{
      assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),label+' overflows')
      assert.deepEqual(errors,[])
    }
    await p.selectOption('#mbClass','Witch')
    await p.click('#mbDemo')
    await p.waitForSelector('#lvPath .lvMap')
    for(const hero of ['Witch',...heroes.filter(h=>h!=='Witch')]){
      if(hero!=='Witch'){
        await p.selectOption('#lvClass',hero)
        await p.waitForFunction(hero=>document.querySelector('.lvHero .eyebrow')?.textContent.includes(hero),hero)
        await p.waitForSelector('#lvPath .lvMap')
      }
      const goals=data.passiveMeta.goals.filter(g=>g.className===hero)
      assert(goals.length>0,hero)
      const campaign=data.campaignPlans.routes[hero]
      const saved=await p.evaluate(()=>window.personalExport().build)
      await p.click('#lvChoose')
      if(hero==='Monk'||hero==='Sorceress'){
        await p.click('#lvGoal [data-plan=skill][data-skill="Flicker Strike"]')
        await p.locator('.lvHero h1').filter({hasText:'Flicker Strike'}).waitFor()
        const row=p.locator('#lvReady .lvRequirement').filter({hasText:'Quarterstaff'})
        assert.equal(await row.count(),1)
        assert.equal(await row.locator('.lvCheck.yes').count(),hero==='Monk'?1:0)
        assert.equal(await p.evaluate(()=>window.personalExport().build),saved)
        await p.click('#lvChoose')
      }
      await p.click('#lvGoal [data-plan=campaign]')
      await p.waitForSelector('#lvGoal [data-plan=campaign][aria-pressed=true]',{state:'attached'})
      await p.waitForSelector('#lvPath .lvMap')
      const buttons=p.locator('.lvStages button')
      assert.equal(await buttons.count(),4)
      const current=campaign.stages.findLastIndex(stage=>stage.level<=17)
      assert.equal(await buttons.nth(current).getAttribute('aria-current'),'step',hero)
      if(process.env.ATLAS_SHOTS&&hero==='Witch')await p.screenshot({path:process.env.ATLAS_SHOTS+'/campaign.png',fullPage:true})
      await p.setViewportSize({width:375,height:840})
      for(const [i,step] of campaign.stages.entries()){
        await buttons.nth(i).click()
        const links=await p.locator('#lvLinks').innerText()
        for(const group of step.groups)for(const name of group)assert(links.includes(name),hero+' / '+name)
        await check(hero+' campaign '+i)
      }
      assert.equal(await p.evaluate(()=>window.personalExport().build),saved)
      await p.setViewportSize({width:1366,height:930})
      await p.click('#lvChoose')
      const options=p.locator('#lvGoal [data-plan=meta]')
      assert.equal(await options.count(),goals.length,hero)
      const g=goals.find(g=>g.skill==='Essence Drain')||goals[0]
      await p.locator('#lvGoal [data-plan=meta]').filter({hasText:g.skill}).first().click()
      await p.waitForFunction(value=>document.querySelector('.lvHero h1')?.textContent.includes(value),g.skill)
      await p.waitForSelector('#lvPath .lvMap')
      await p.setViewportSize({width:375,height:840})
      await check(hero)
      await p.setViewportSize({width:1366,height:930})
      await check(hero)
      const stages=p.locator('.lvStages button')
      assert.equal(await stages.count(),4,hero)
      assert.equal(await stages.last().getAttribute('aria-pressed'),'true',hero)
      const ascendancy=await p.locator('#lvGoal [data-plan=meta][aria-pressed=true]').getAttribute('data-ascendancy')
      assert((await p.locator('#lvReady').innerText()).includes(ascendancy))
      const before=await p.evaluate(()=>window.personalExport().build)
      await p.click('.lvBack')
      await p.waitForSelector('.lvStages [aria-current=step][aria-pressed=true]')
      assert.equal(await p.evaluate(()=>window.personalExport().build),before)
      await stages.last().click()
      await p.waitForSelector('.lvBack')
      console.log(hero,goals.length,g.skill)
      if(process.env.ATLAS_SHOTS&&hero==='Witch')await p.screenshot({path:process.env.ATLAS_SHOTS+'/destination.png'})
      if(hero==='Witch'){
        await p.selectOption('#lvPlanPoints','3')
        for(const [button,api] of [['#lvPlanRun','plan'],['#lvAscendRun','ascendancy-plan']]){
          const request=p.waitForResponse(r=>r.url().endsWith('/api/'+api))
          await p.click(button)
          const res=await request, result=await res.json()
          assert(res.ok(),JSON.stringify(result.error))
          console.log(api,result.tested,result.rejected,result.reasons)
          assert(result.tested>0)
          if(api==='plan')assert(result.winner?.actions.length>0)
          else assert(result.ascensions.length>0)
          await p.waitForFunction(()=>!window.plannerBusy())
          await check(api)
        }
      }
    }
    console.log('GOALS_OK')
  }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1})
