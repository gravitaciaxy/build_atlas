// node tools/check_map_advice.cjs PORT. Use a fresh, isolated server and
// playwright-core. No account, external requests or personal game files.
'use strict'
const assert=require('node:assert/strict')
const {join}=require('node:path')
const {chromium}=require('playwright-core')
const port=Number(process.argv[2])
assert(Number.isInteger(port)&&port>0&&port<65536)
const origin='http://127.0.0.1:'+port

async function check(browser){
  const page=await browser.newPage({viewport:{width:1440,height:950}})
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  page.on('response',res=>{if(res.status()>=400)errors.push([res.status(),res.url()])})
  page.setDefaultTimeout(45000)
  await page.route('**/*',async route=>{
    const request=route.request(),u=new URL(request.url())
    if(u.origin!==origin)return route.abort()
    if(u.pathname==='/api/live')return route.fulfill({json:{migrated:true,version:1,level:17,claimed:[]}})
    if(u.pathname==='/api/account')return route.fulfill({json:{available:false,connected:false}})
    if(u.pathname==='/api/pob-trader'&&request.postDataJSON()?.action==='status')
      return route.fulfill({json:{state:'off'}})
    if(request.method()!=='GET'&&!['calculate','build-upgrades','plan','build-warnings','passive-route','meta-supports']
        .includes(u.pathname.split('/').at(-1))){
      errors.push('Unexpected request '+u.pathname)
      return route.abort()
    }
    return route.continue()
  })
  await page.goto(origin)
  await page.waitForSelector('#mbBegin',{timeout:15000}).catch(async e=>{
    console.error(errors,(await page.innerText('body')).slice(0,800))
    throw e
  })
  const lang=await page.getAttribute('html','lang')
  const screen=async (name,selector)=>{
    if(process.env.MAP_SCREENS)await page.locator(selector).screenshot({
      path:join(process.env.MAP_SCREENS,lang+'-'+name+'.png')})
  }
  const profiles=await page.evaluate(()=>{
    // Equal level, different defences and hit profiles. Names and links
    // must come from this running server, even for an older observation.
    const stats={FireResist:75,ColdResist:75,LightningResist:75,ChaosResist:75,MissingFireResist:0,
      MissingColdResist:0,MissingLightningResist:0,MissingChaosResist:0,EffectiveMovementSpeedMod:1.2}
    const sample=(profile,extra={},level=75)=>{
      const m=window.waystoneAdvice({profile,level,stats:{...stats,...extra}})
      const view=document.createElement('template')
      view.innerHTML=m.details()
      return {main:m.short,mechanics:m.headline,skip:m.skip.id,bonus:m.bonus.id,
        node:view.content.querySelector('.avFarm a')?.innerText,
        map:view.content.querySelector('.avFarmRow a')?.innerText,
        higher:m.check('Waystone (Tier 16)\n25% more Waystones found in Area').includes('avTier warm'),
        choices:view.content.querySelectorAll('.avFarmRow a').length}
    }
    const archer={projectile:true,hits:{Lightning:700}}
    const results=[sample(archer),sample(archer,{ColdResist:38,MissingColdResist:37}),
      sample({melee:true,hits:{Physical:100}}),sample(archer,{EffectiveMovementSpeedMod:1}),
      sample(archer,{},55),sample(archer,{FireResist:undefined})]
    const atlas=data.campaignPlans.atlas
    try{
      data.campaignPlans.atlas=null
      results.push(sample(archer))
    }finally{data.campaignPlans.atlas=atlas}
    return results
  })
  const [fast,fragile,melee,slow,early,missing,empty]=profiles
  assert.match(fast.mechanics,/Разлом.*Делириум|Breach.*Delirium/)
  assert.match(slow.mechanics,/Разлом.*Бездна|Breach.*Abyss/)
  assert.match(fast.main,/Untainted Paradise/)
  assert.match(fast.node,/Hiveblood Quantity/)
  assert.equal(fast.bonus,'pack')
  assert(fast.higher)
  assert.match(melee.mechanics,/Ритуал|Ritual/)
  assert.match(melee.main,/The Silent Cave/)
  assert.match(melee.node,/Edict.s Aftermath/)
  for(const p of [fragile,early,missing]){
    assert.match(p.main,/T1.*Barren Marsh/)
    assert.match(p.node,/Scattered Relics/)
    assert.equal(p.bonus,'stones')
  }
  assert.equal(fragile.skip,'Cold')
  assert.equal(empty.choices,0)
  assert.doesNotMatch(empty.main,/Barren Marsh|Untainted Paradise|The Silent Cave/)
  assert.equal(fast.choices,11)
  {
    const desired=await page.evaluate(()=>{
      function route(wanted,worn){
        const base={stats:{},level:75,items:{Belt:worn}}
        const model=window.waystoneAdvice(base,'melee',{Belt:wanted})
        const view=document.createElement('template')
        view.innerHTML=model.details()
        return view.content.querySelector('.avWanted')?.textContent||''
      }
      const belt='Darkness Enthroned, Fine Belt'
      return [route(belt),route(belt,belt),route('Fine Belt'),route('Darkness Enthroned, Other Belt')]
    })
    assert.match(desired[0],/The Well of Souls.*Vessel of Kulemak.*Darkness Enthroned/)
    assert.deepEqual(desired.slice(1),['','',''])
  }
  const imported=await page.evaluate(async()=>{
    const {build}=await api('example')
    return window.setPersonalBuild(build,{sameSource:true})
  })
  assert(imported)
  const card=page.locator('#avMaps')
  assert.match(await card.innerText(),/Barren Marsh/)
  assert.match(await card.innerText(),/путевых камней|Waystones/i)
  assert.match(await card.innerText(),/молнией|lightning/i)
  const button=card.getByRole('button')
  await button.focus()
  await page.keyboard.press('Enter')
  assert.equal(await button.getAttribute('aria-expanded'),'true')
  const body=page.locator('#avMapsBody')
  assert.equal(await body.locator('.avFarm > .avFarmRow a').count(),5)
  const more=body.locator('.avFarmMore summary')
  await more.focus()
  await page.keyboard.press('Space')
  const select=body.locator('#avUnique')
  await select.selectOption({label:'Heroic Tragedy'})
  assert.match(await body.locator('#avDrop').innerText(),/Obscure Island.*Olroth/)
  assert.match(await body.locator('#avDrop .warm').innerText(),/опыт|experience/)
  await select.selectOption({label:'Darkness Enthroned'})
  assert.match(await body.locator('#avDrop').innerText(),/The Well of Souls.*Vessel of Kulemak/)
  if(lang==='en')assert.doesNotMatch(await body.innerText(),/[а-яё]/i)
  const field=body.locator('#avStone')
  const result=body.locator('#avCheck')
  await field.fill('Путевой камень (Ур. 5)\nМонстры бронированы\nНа 10% больше находимых в области путевых камней')
  assert.match(await result.locator('.avTier').innerText(),/T5.*69.*17/)
  assert.equal(await result.locator('.avRule.bonus').count(),1)
  await field.fill('Waystone (Tier 3)\nWaystone Tier: 9')
  assert.match(await result.innerText(),/Разные тиры|Multiple tiers/)
  await field.fill('Уровень путевого камня: 16\nУровень предмета: 82')
  assert.match(await result.locator('.avTier').innerText(),/T16.*80.*17/)
  await field.fill('Item Level: 77\n15% more Waystones found in Area')
  assert.equal(await result.locator('.avTier').count(),0)
  await field.fill('Waystone (Tier 99)\n20% more Waystones found in Area')
  assert.match(await result.innerText(),/нет в справочнике|Unknown tier/)
  await field.fill('Waystone (Tier 4)\n20% more Waystones found in Area\n' +
    'Monsters deal 20% of Damage as Extra Lightning\nMonster Damage Penetrates 12% Elemental Resistances\n'+
    '<img src=x onerror=alert(1)>')
  assert.match(await result.locator('.avTier').innerText(),/T4.*68.*17/)
  assert.equal(await result.locator('.avRule.avoid').count(),2)
  assert.equal(await result.locator('img').count(),0)
  assert.match(await result.locator('.avUnknown').innerText(),/onerror/)
  assert.match(await result.locator('.avRule.avoid').first().innerText(),/20%/)
  assert(await result.locator('.avVerdict.avoid').isVisible())
  for(const width of [320,375,640,768,850,1024,1280,1440,1920]){
    await page.setViewportSize({width,height:950})
    const overflow=await page.evaluate(()=>[document.documentElement,...document.querySelectorAll('#avMaps,#avMapsBody,.avFarm,.avNext')]
      .filter(el=>el.scrollWidth>el.clientWidth+1).map(el=>el.id||el.className||el.tagName))
    assert.deepEqual(overflow,[],String(width))
  }
  await page.setViewportSize({width:1440,height:950})
  await field.fill('Waystone (Tier 1)\n20% more Waystones found in Area\nMonsters deal 20% of Damage as Extra Lightning')
  assert.match(await result.locator('.avTier').innerText(),/кампанию|campaign/)
  assert.doesNotMatch(await result.locator('.avTier').innerText(),/камень ниже|lower tier/)
  await screen('goals','.avNext')
  await more.click()
  await screen('plan','#avMapsBody')
  await screen('card','.avOverview')
  if(process.env.MAP_AXE){
    await page.route(origin+'/map-test-axe.js',route=>route.fulfill({
      path:require.resolve('axe-core'),contentType:'text/javascript'}))
    await page.addScriptTag({url:origin+'/map-test-axe.js'})
    const failures=await page.evaluate(async()=>(await axe.run({include:['#avMaps','#avMapsBody']}))
      .violations.map(v=>[v.id,v.nodes.map(n=>n.target)]))
    assert.deepEqual(failures,[])
  }
  const market=body.locator('a[href="#market/prices?group=Essences"]')
  await market.click()
  await page.waitForSelector('#mkGroup')
  assert.equal(await page.inputValue('#mkGroup'),'Essences')
  assert.match(await page.innerText('#mkRows'),/Essence of/)
  assert.deepEqual(errors,[])
  console.log('MAP_ADVICE_OK',lang,fast.choices,'maps ·',profiles.length,'profiles')
}

;(async()=>{
  const browser=await chromium.launch({channel:'chrome'})
  try{await check(browser)}finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1})
