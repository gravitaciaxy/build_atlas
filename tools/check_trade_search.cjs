// Usage: node tools/check_trade_search.cjs 8726 (local Build Atlas, Chrome, playwright-core).
// Exercise the real PoB worker. Never visit the trade site or sign in.
'use strict'
const assert=require('node:assert/strict')
const {gunzipSync}=require('node:zlib')
const {chromium}=require('playwright-core')
const port=Number(process.argv[2]||8726)
assert(Number.isInteger(port)&&port>0&&port<65536)
const base='http://127.0.0.1:'+port

;(async()=>{
  const browser=await chromium.launch({channel:'chrome'})
  try{
    const page=await browser.newPage()
    const errors=[]
    page.setDefaultTimeout(75000)
    page.on('pageerror',err=>errors.push(err.message))
    await page.context().route('**/*',route=>{
      const req=route.request(), url=new URL(req.url())
      if(url.origin!==base){
        errors.push('Unexpected request to '+url.origin)
        return route.abort()
      }
      if(url.pathname==='/api/account')return route.fulfill({json:{available:false,connected:false}})
      if(req.method()!=='GET'&&url.pathname!=='/api/trade-search')return route.abort()
      return route.continue()
    })
    await page.goto(base+'/#optimizer')
    const {build}=await (await page.request.get(base+'/api/example')).json()
    await page.locator('#optEdit').waitFor()
    if(!await page.isVisible('#optBuild'))await page.click('#optEdit')
    await page.fill('#optBuild',build)
    assert.equal(await page.inputValue('[data-item]'),'')
    assert.equal(await page.inputValue('[data-cost]'),'')
    assert.equal(await page.inputValue('#optTradeSlot'),'Weapon 1')
    assert.equal(await page.inputValue('#optGoal'),'TotalDPS')
    assert(await page.isChecked('#optStrict'))
    const league='Conquerors of Wraeclast'
    await page.fill('#optTradeLeague',league)
    await page.selectOption('#optBudgetCurrency','exalted')
    const link=page.locator('#optTradeLink')
    for(const budget of [1,2]){
      await page.fill('#optBudget',String(budget))
      assert(!await link.isVisible(),'Stale trade link after changing the budget')
      const pending=page.waitForResponse(r=>r.url()===base+'/api/trade-search')
      await page.click('#optTradeSearch')
      const response=await pending, result=await response.json()
      assert(response.ok(),result.error)
      await link.waitFor()
      assert.equal(await link.getAttribute('target'),'_blank')
      assert.match(await link.getAttribute('rel'),/\bnoopener\b/)
      assert.equal(await link.getAttribute('href'),result.url)
      const url=new URL(result.url)
      assert.equal(url.origin,'https://www.pathofexile.com')
      const parts=url.pathname.split('/'), encoded=parts.pop()
      assert.deepEqual(parts,['','trade2','search','poe2',encodeURIComponent(league)])
      const query=JSON.parse(gunzipSync(Buffer.from(encoded,'base64url')))
      assert.equal(query.status.option,'securable')
      assert.equal(query.filters.type_filters.filters.category.option,'weapon.twosword')
      assert.equal(query.filters.req_filters.filters.lvl.max,17)
      assert.deepEqual(query.filters.trade_filters.filters.price,{option:'exalted',max:budget})
      const weights=query.stats.find(group=>group.type==='weight').filters
      assert(weights.length>0&&weights.length===result.filters)
      assert(weights.every(entry=>entry.id&&Number.isFinite(entry.value.weight)))
      assert.equal(result.skill,'Charged Slash')
      assert.equal(result.level,17)
      for(const width of [375,1366]){
        await page.setViewportSize({width,height:880})
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'width '+width)
      }
    }
    await page.selectOption('#optTradeSlot','Ring 1')
    assert(!await link.isVisible(),'Stale trade link after changing the slot')
    assert.equal(page.url(),base+'/#optimizer')
    assert.deepEqual(errors,[])
    console.log('TRADE_SEARCH_OK',await page.locator('html').getAttribute('lang'))
  }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1})
