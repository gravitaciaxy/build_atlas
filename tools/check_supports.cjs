// Run against an isolated Build Atlas test server with Chrome and playwright-core.
'use strict'
const assert=require('node:assert/strict')
const {chromium}=require('playwright-core')
const port=Number(process.argv[2])
assert(Number.isInteger(port)&&port>0&&port<65536)
const origin='http://127.0.0.1:'+port

;(async()=>{
  const browser=await chromium.launch({channel:'chrome'})
  try{
    const page=await browser.newPage({viewport:{width:1280,height:940}})
    const errors=[]
    page.setDefaultTimeout(90000)
    page.on('pageerror',err=>errors.push(err.message))
    await page.route('**/*',route=>{
      const req=route.request(), url=new URL(req.url())
      if(url.origin!==origin)return route.abort()
      if(url.pathname==='/api/account')return route.fulfill({json:{available:false,connected:false}})
      if(url.pathname==='/api/live')return route.fulfill({json:{migrated:true,level:1,claimed:[],steps:[],version:1}})
      if(req.method()!=='GET'&&!['/api/passive-route','/api/calculate','/api/compare-supports'].includes(url.pathname))
        return route.abort()
      return route.continue()
    })
    await page.goto(origin+'/#character')
    await page.selectOption('#mbClass','Ranger')
    await page.click('#mbDemo')
    await page.waitForSelector('#lvTestSupports')
    const current=await page.evaluate(()=>window.personalExport())
    const response=page.waitForResponse(r=>r.url().endsWith('/api/compare-supports'))
    await page.click('#lvTestSupports')
    const answer=await response, report=await answer.json()
    assert.equal(answer.status(),200,report.error)
    assert.equal(report.skill,'Lightning Arrow')
    assert.equal(report.rows.length,4)
    await page.waitForSelector('.lvTrial')
    assert.equal(await page.locator('.lvTrial>div').count(),8)
    assert.deepEqual(await page.evaluate(()=>window.personalExport()),current)
    for(const width of [375,768,1280,1920]){
      await page.setViewportSize({width,height:940})
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1))
      if(process.env.ATLAS_SHOTS)
        await page.locator('.lvTrials').screenshot({path:process.env.ATLAS_SHOTS+'/supports-'+width+'.png'})
    }
    await page.click('.lvStages button:not([aria-current])')
    assert.equal(await page.locator('.lvTrial').count(),0)
    assert.deepEqual(errors,[])
    console.log('SUPPORTS_OK',await page.locator('html').getAttribute('lang'))
  }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1})
