// Local acceptance run against the real worker. Use an isolated server profile.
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
    page.on('pageerror',err=>errors.push(err.message))
    page.setDefaultTimeout(120000)
    await page.route('**/*',route=>{
      const req=route.request(), url=new URL(req.url())
      if(url.origin!==base)return route.abort()
      if(url.pathname==='/api/account')return route.fulfill({json:{available:false,connected:false}})
      if(req.method()!=='GET'&&url.pathname!=='/api/gear-search')return route.abort()
      return route.continue()
    })
    const fits=async()=>{
      for(const width of [375,1366]){
        await page.setViewportSize({width,height:880})
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'width '+width)
      }
    }
    await page.goto(base+'/#optimizer')
    await page.locator('#optSample').click()
    await page.locator('.optCandidate').nth(2).waitFor()
    await page.locator('#optAll').click()
    await page.locator('#optProgress button').click()
    await page.locator('#optForm fieldset:enabled').waitFor()
    assert.equal(await page.locator('#optError').textContent(),'')
    assert.equal(await page.locator('#optCode').count(),0)
    await page.locator('#optAll').click()
    await page.locator('#optProgress progress').waitFor()
    await fits()
    await page.locator('#optForm fieldset:enabled').waitFor()
    assert.equal(await page.locator('#optError').textContent(),'')
    assert((await page.locator('#optCode').inputValue()).length>60)
    await page.locator('.optCompare details summary').first().click()
    assert(await page.locator('.optCompare details table tbody tr').count()>30)
    await fits()
    console.log(await page.locator('.optResults h2').textContent())
    await page.goto(base+'/#coverage')
    await page.locator('#reconciliation').waitFor()
    assert.match(await page.locator('#reconciliation h2').textContent(),/313.+313/)
    const coin=page.locator('#reconciliation [data-rule="coin_version_change"]')
    assert.match(await coin.textContent(),/17/)
    await coin.locator('summary').click()
    assert(await coin.locator('a[href^="https:"]').count()>=3)
    await fits()
    assert.deepEqual(errors,[])
    console.log('SEARCH_AUDIT_OK')
  }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1})
