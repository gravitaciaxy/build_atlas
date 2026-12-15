// Real graph and PoB workers in an isolated profile. No remote requests.
'use strict'
const assert=require('node:assert/strict')
const {chromium}=require('playwright-core')
const port=Number(process.argv[2])
assert(Number.isInteger(port)&&port>0&&port<65536)
const base='http://127.0.0.1:'+port
;(async()=>{
  const browser=await chromium.launch({channel:'chrome'})
  try{
    const p=await browser.newPage({viewport:{width:1366,height:930}})
    const errors=[]
    p.on('pageerror',err=>errors.push(err.message))
    p.setDefaultTimeout(220000)
    await p.route('**/*',route=>{
      const req=route.request(), url=new URL(req.url())
      if(url.origin!==base)return route.abort()
      if(url.pathname==='/api/account')return route.fulfill({json:{available:false,connected:false}})
      if(req.method()!=='GET'&&!['/api/gear-search','/api/optimize'].includes(url.pathname))return route.abort()
      return route.continue()
    })
    const check=async label=>{
      for(const width of [375,1366]){
        await p.setViewportSize({width,height:930})
        assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),label+' '+width)
      }
      assert.deepEqual(errors,[])
    }
    const data=await (await p.request.get(base+'/api/overview')).json()
    assert.equal(data.apiVersion,9)
    const sid=data.snapshots[0].sid
    const archive=data.snapshots.find(s=>s.pob==='v0.5.0')
    assert.equal(archive.counts.world_area,354)
    for(const id of ['unique:Ingenuity','unique:Headhunter','base:Runemastered Adorned Coat','unique:Death Articulated','unique:The Taming']){
      await p.goto(base+'/#graph/'+sid+'/'+encodeURIComponent(id))
      await p.waitForFunction(value=>document.querySelector('main h2')?.innerText.includes(value),id.split(':')[1])
      await p.waitForSelector('#acquisition')
      assert((await p.locator('#acquisition a').count())>0,id)
      if(id==='unique:Death Articulated')assert.match(await p.locator('#wikiDrop').innerText(),/The Skittermind/)
      if(id==='unique:The Taming')assert.match(await p.locator('#wikiDrop').innerText(),/Berek/)
      await check(id)
    }
    console.log('SOURCES_OK')
    await p.goto(base+'/#market/prices')
    await p.waitForSelector('#mkAutomatic')
    assert(!await p.isChecked('#mkAutomatic'))
    assert(await p.locator('#mkSnapshot option').count()>=4)
    await check('market')
    console.log('MARKET_OK')
    await p.goto(base+'/#optimizer')
    await p.click('#optSample')
    await p.locator('.optCandidate').nth(2).waitFor()
    await p.click('[data-remove="2"]')
    await p.click('[data-remove="1"]')
    await p.fill('[data-limit="0"] input','0')
    await p.selectOption('#optEnemy','')
    await p.click('#optInspect')
    await p.selectOption('#optMode','add')
    await p.fill('#optPoints','18')
    await p.selectOption('#optDepth','2')
    await p.selectOption('#optTarget','13081')
    await check('joint selection')
    await p.click('#optAll')
    await p.waitForSelector('#optProgress progress')
    await p.waitForSelector('#optForm fieldset:enabled')
    assert.equal(await p.locator('#optError').textContent(),'')
    const result=await p.locator('.optBest').innerText()
    assert(result.includes('13081')&&result.includes('44605'),result)
    assert((await p.inputValue('#optCode')).length>60)
    await check('joint result')
    if(process.env.ATLAS_SHOTS)await p.locator('.optBest').screenshot({path:process.env.ATLAS_SHOTS+'/joint.png'})
    console.log('JOINT_OK')
  }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1})
