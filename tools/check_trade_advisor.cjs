// Usage: node tools/check_trade_advisor.cjs 8726 (local Build Atlas, Chrome, playwright-core).
// Ask the real local PoB worker for upgrades. Inspect URLs without opening the trade site.
'use strict'
const assert=require('node:assert/strict')
const {gunzipSync}=require('node:zlib')
const {chromium}=require('playwright-core')
const port=Number(process.argv[2]||8726)
assert(Number.isInteger(port)&&port>0&&port<65536)
const base='http://127.0.0.1:'+port
const league='Conquerors of Wraeclast'
const need='хочу повысить выживаемость'
const privateData=/atlas-test-private|PathOfBuilding2|Charged Slash|mainSocketGroup|lastCharacterHash/i

function tradeQuery(href){
  const url=new URL(href)
  assert.equal(url.origin,'https://www.pathofexile.com')
  assert.equal(url.username+url.password+url.search+url.hash,'')
  const parts=url.pathname.split('/'), encoded=parts.pop()
  assert.deepEqual(parts,['','trade2','search','poe2',encodeURIComponent(league)])
  const raw=gunzipSync(Buffer.from(encoded,'base64url')).toString('utf8')
  assert.doesNotMatch(raw,privateData)
  const query=JSON.parse(raw)
  assert.equal(query.status.option,'securable')
  assert.equal(query.filters.req_filters.filters.lvl.max,17)
  assert.deepEqual(query.filters.trade_filters.filters.price,{option:'divine',max:1})
  return query
}

;(async()=>{
  const browser=await chromium.launch({channel:'chrome'})
  try{
    const page=await browser.newPage()
    const errors=[]
    page.setDefaultTimeout(15000)
    page.on('pageerror',err=>errors.push(err.message))
    await page.context().route('**/*',route=>{
      const req=route.request(), url=new URL(req.url())
      if(url.origin!==base){
        errors.push('Unexpected request to '+url.origin)
        return route.abort()
      }
      if(url.pathname==='/api/account')return route.fulfill({json:{available:false,connected:false}})
      if(req.method()!=='GET'&&url.pathname!=='/api/trade-advice')return route.abort()
      return route.continue()
    })
    await page.goto(base+'/#optimizer')
    const {build}=await (await page.request.get(base+'/api/example')).json()
    await page.locator('#optEdit').waitFor()
    if(!await page.isVisible('#optBuild'))await page.click('#optEdit')
    await page.fill('#optBuild',build.replace('</PathOfBuilding2>',
      '<Import lastCharacterHash="atlas-test-private"/><Notes>atlas-test-private</Notes></PathOfBuilding2>'))
    await page.fill('#optTradeLeague',league)
    await page.selectOption('#optBudgetCurrency','divine')
    await page.fill('#optBudget','1')
    const manual='Rarity: Magic\nIron Ring\nItem Level: 7\nImplicits: 0\n+20 to maximum Life'
    await page.selectOption('[data-slot]','Ring 2')
    await page.fill('[data-item]',manual)
    await page.fill('[data-cost]','0.125')
    assert.equal(await page.inputValue('#optGoal'),'TotalDPS')
    const box=page.locator('#optTradeResult')
    const first=box.locator('.optUpgrade').first()
    async function advise(){
      await page.fill('#optTradeNeed',need)
      const pending=page.waitForResponse(r=>r.url()===base+'/api/trade-advice'&&r.request().method()==='POST',
        {timeout:180000})
      await page.press('#optTradeNeed','Enter')
      await box.locator('.tradeLoader').waitFor()
      assert.equal(await page.getAttribute('#optTradeAdvise','aria-busy'),'true')
      assert.match(await box.locator('[data-trade-time]').innerText(),/^\d+:\d{2}$/)
      assert((await box.locator('[data-trade-stage]').innerText()).trim())
      const response=await pending, result=await response.json()
      assert(response.ok(),result.error)
      assert.equal(result.objective,'TotalEHP')
      assert.doesNotMatch(JSON.stringify(result),/atlas-test-private/)
      assert(result.upgrades.length>0,'Expected at least one upgrade from the local price snapshot')
      await page.locator('#optForm fieldset:enabled').waitFor()
      assert.equal(await box.locator('.tradeLoader').count(),0)
      assert.equal(await page.getAttribute('#optTradeAdvise','aria-busy'),'false')
      await first.waitFor()
      assert.equal(await page.inputValue('#optGoal'),'TotalEHP')
      assert((await first.innerText()).includes(result.upgrades[0].name))
      return result
    }

    const {before,slots,upgrades}=await advise()
    assert.equal(before.skill,'Charged Slash')
    assert.equal(before.level,17)
    assert.equal(before.stats.Life,334)
    assert(Math.abs(before.stats.TotalEHP-380.933)<0.01)
    for(const slot of ['Weapon 1','Body Armour','Ring 1','Amulet']){
      assert(before.items[slot])
      assert.equal(slots.find(row=>row.slot===slot)?.current,before.items[slot])
    }
    const weighted=slots.filter(row=>row.url)
    assert(weighted.length>1,'Expected searches for more than one slot')
    for(const row of weighted){
      const group=tradeQuery(row.url).stats.find(group=>group.type==='weight')
      assert(group.filters.length>0&&group.filters.every(f=>f.id&&Number.isFinite(f.value.weight)))
    }
    for(const item of upgrades){
      assert(item.cost>0&&item.cost<=1)
      assert(item.score>before.stats.TotalEHP&&item.score<=upgrades[0].score)
      assert(item.item.includes(item.name))
      assert.equal(tradeQuery(item.url).name,item.name)
    }
    for(const details of await box.locator('details').all()){
      if(await details.isVisible()&&!await details.evaluate(el=>el.open))await details.locator(':scope > summary').click()
    }
    assert(await box.locator('[data-trade-slot]:visible').count()>1)
    const shown=await box.locator('a[href^="https:"]').evaluateAll(links=>links.map(a=>({
      href:a.href,target:a.target,rel:a.rel
    })))
    assert(shown.some(a=>a.href===upgrades[0].url))
    assert(shown.some(a=>weighted.some(row=>row.url===a.href)))
    for(const link of shown){
      assert.equal(link.target,'_blank')
      assert.match(link.rel,/\bnoopener\b/)
      tradeQuery(link.href)
    }
    for(const width of [375,1366]){
      await page.setViewportSize({width,height:880})
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'width '+width)
    }
    await page.fill('#optBudget','2')
    assert.equal(await box.locator('.optUpgrade,[data-trade-slot],a').count(),0,'Stale budget results')
    await page.fill('#optBudget','1')
    const best=(await advise()).upgrades[0]
    await first.locator('[data-trade-add]').click()
    const cards=page.locator('.optCandidate')
    assert.equal(await cards.count(),2)
    assert.equal(await cards.first().locator('[data-item]').inputValue(),manual)
    assert.equal(await cards.first().locator('[data-slot]').inputValue(),'Ring 2')
    assert.equal(await cards.first().locator('[data-cost]').inputValue(),'0.125')
    assert.equal(await cards.last().locator('[data-item]').inputValue(),best.item.replace(/\r\n/g,'\n'))
    assert.equal(await cards.last().locator('[data-slot]').inputValue(),best.slot)
    assert.equal(Number(await cards.last().locator('[data-cost]').inputValue()),best.cost)
    assert.equal(await cards.last().locator('[data-currency]').inputValue(),'divine')
    await page.selectOption('#optGoal','Life')
    assert.equal(await box.locator('.optUpgrade,[data-trade-slot],a').count(),0,'Stale objective results')
    assert.equal(page.url(),base+'/#optimizer')
    assert.deepEqual(errors,[])
    console.log('TRADE_ADVISOR_OK',await page.locator('html').getAttribute('lang'),best.name,best.score)
  }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1})
