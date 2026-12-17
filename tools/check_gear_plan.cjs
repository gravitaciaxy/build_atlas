// Run against a temporary local profile. No Trader, game files or external network.
'use strict'
const {chromium}=require('playwright-core')
const assert=require('node:assert/strict')
const {readFileSync}=require('node:fs')
const {join}=require('node:path')
const port=Number(process.argv[2])
assert(Number.isInteger(port)&&port>0&&port<65536)
const origin='http://127.0.0.1:'+port
const xml=readFileSync(join(__dirname,'..','data','example.xml'),'utf8')

// These prices and rolls test the selection logic only.
function example(source){
  const doc=new DOMParser().parseFromString(source,'application/xml')
  function set(node,attributes){
    for(const [key,value] of Object.entries(attributes))node.setAttribute(key,value)
  }
  doc.documentElement.setAttribute('atlasCombat','auto')
  set(doc.querySelector('Build'),{level:57,ascendClassName:'Knight'})
  set(doc.querySelector('Spec'),{ascendClassId:2,ascendancyInternalId:'Duelist2'})
  set(doc.querySelector('Input[name="enemyLevel"]'),{number:57})
  const [main,support]=doc.querySelectorAll('Gem')
  set(main,{nameSpec:'Cyclone',skillId:'CyclonePlayer',variantId:'Cyclone',level:13,
    gemId:'Metadata/Items/Gems/SkillGemCyclone'})
  set(support,{nameSpec:'Momentum',skillId:'SupportMomentumPlayer',variantId:'MomentumSupport',
    gemId:'Metadata/Items/Gems/SupportGemMomentum'})
  const rare=(name,base,...mods)=>['Rarity: RARE',name,base,'Item Level: 57','Implicits: 0',...mods].join('\n')
  const ring=(name,...mods)=>rare(name,'Iron Ring','Adds 1 to 4 Physical Damage to Attacks',...mods)
    .replace('Implicits: 0','Implicits: 1')
  function original(id,slot,text){
    let node=doc.querySelector('Item[id="'+id+'"]')
    if(!node){
      node=doc.createElement('Item')
      set(node,{id})
      doc.querySelector('Items').append(node)
      const field=doc.createElement('Slot')
      set(field,{name:slot,itemId:id})
      doc.querySelector('ItemSet').append(field)
    }
    node.textContent='\n'+text+'\n'
  }
  original(1,'Weapon 1',rare('Sun Edge','Shortsword','Adds 19 to 37 Physical Damage',
    '78% increased Physical Damage','12% increased Attack Speed'))
  for(const [id,slot] of [[2,'Ring 1'],[5,'Ring 2']])
    original(id,slot,ring('Old '+id,'+15% to Fire Resistance','+15% to Cold Resistance'))
  original(3,'Amulet',rare('Sun Emblem','Amber Amulet','+12 to Strength','+22 to Strength',
    '+32 to Dexterity').replace('Implicits: 0','Implicits: 1'))
  original(4,'Body Armour',rare('Starting Plate','Rusted Cuirass','+18 to maximum Life',
    '+30% to Fire Resistance','+30% to Cold Resistance','+35% to Lightning Resistance'))
  original(6,'Boots',rare('Starting Walk','Iron Greaves','+20% to Fire Resistance',
    '+10% to Cold Resistance','+30% to Lightning Resistance'))
  original(7,'Helmet',rare('Starting Helmet','Wrapped Greathelm','+20% to Lightning Resistance'))
  return {build:new XMLSerializer().serializeToString(doc),items:[
    [4,ring('Storm Coil','+35% to Fire Resistance','+38 to maximum Life')],
    [6,ring('Frost Eye','+35% to Cold Resistance','+41 to maximum Life')],
    [7,ring('Shining Hollow','+36% to Cold Resistance','+105 to maximum Life')],
    [4,rare('Dawn Brand','Shortsword','Adds 26 to 44 Physical Damage','117% increased Physical Damage','19% increased Attack Speed')],
    [3,rare('Duskwalk','Iron Greaves','+28% to Fire Resistance','+20% to Cold Resistance',
      '+30% to Lightning Resistance','+67 to maximum Life','20% increased Movement Speed')],
    [3,rare('Iron Grasp','Plated Mitts','12% increased Attack Speed','Adds 8 to 14 Physical Damage to Attacks','+58 to maximum Life')],
    [5,rare('Sun Crown','Wrapped Greathelm','+27% to Lightning Resistance','+65 to maximum Life')],
    [5,rare('Rook Guard','Rusted Cuirass','+30% to Fire Resistance','+30% to Cold Resistance',
      '+35% to Lightning Resistance','+95 to maximum Life')],
    [4,rare('Bright Emblem','Amber Amulet','+32 to Strength','+32 to Dexterity','+47 to maximum Life')],
    [4,rare('Storm Chain','Rawhide Belt','+77 to maximum Life','+26% to Lightning Resistance')],
    [7,rare('Dawn Shield','Splintered Tower Shield','+24 to maximum Life','+15% to Cold Resistance')],
    [9,rare('Vengeful Edge','Shortsword','Adds 40 to 65 Physical Damage','150% increased Physical Damage','20% increased Attack Speed')]
  ]}
}

async function check(browser){
  const p=await browser.newPage({viewport:{width:1366,height:900}})
  const errors=[],requests=[]
  p.setDefaultTimeout(180000)
  p.on('pageerror',err=>errors.push(err.message))
  p.on('response',response=>{if(response.status()>=400)errors.push([response.status(),new URL(response.url()).pathname])})
  await p.route('**/*',async r=>{
    const req=r.request(),url=new URL(req.url()),path=url.pathname
    if(url.origin!==origin)return r.abort()
    if(path==='/api/account')return r.fulfill({json:{available:false,connected:false}})
    if(path==='/api/live')return r.fulfill({json:{migrated:true,version:1,level:57,claimed:[]}})
    if(path==='/api/pob-trader'&&req.postDataJSON()?.action==='status')return r.fulfill({json:{state:'off'}})
    if(req.method()!=='GET'){
      if(!['/api/plan','/api/passive-route','/api/build-upgrades','/api/meta-supports','/api/build-warnings',
            '/api/calculate','/api/gear-plan','/api/quotes'].includes(path)){
        errors.push('Unexpected request '+path)
        return r.abort()
      }
      if(path==='/api/gear-plan'){
        const data=req.postDataJSON()
        requests.push(data)
        if(data.source==='auto')return r.abort()
      }
    }
    return r.continue()
  })
  async function save(name,selector,height=900){
    if(!process.env.GEAR_SCREENSHOTS)return
    await p.setViewportSize({width:1366,height})
    await p.locator(selector).evaluate(node=>window.scrollTo(0,node.getBoundingClientRect().top+scrollY-10))
    await p.screenshot({path:join(process.env.GEAR_SCREENSHOTS,name+'.png')})
  }
  async function layout(){
    for(const width of [320,375,480,535,600,768,790,850,960,980,1024,1110,1280,1366,1920]){
      await p.setViewportSize({width,height:900})
      const overflow=await p.evaluate(()=>{const el=document.querySelector('#gpMount')
        return [document.documentElement.scrollWidth-innerWidth,el.scrollWidth-el.clientWidth]})
      assert(Math.max(...overflow)<2,width+' '+overflow)
    }
    await p.setViewportSize({width:1366,height:900})
    assert.deepEqual(errors,[])
  }
  async function search(){
    const message=p.waitForResponse('**/api/gear-plan')
    await p.click('#gpRun')
    await p.waitForSelector('#gpMount[aria-busy=true] #gpProgress b')
    assert(await p.locator('#gpBudget').isDisabled())
    const response=await message
    const body=await response.json()
    assert.equal(response.status(),200,body.error)
    await p.waitForSelector('#gpMount[aria-busy=false] .gpDisplay')
    assert.equal(await p.locator('#gpProblem').innerText(),'')
    return body
  }
  await p.goto(origin+'/')
  await p.waitForSelector('#mbBegin')
  const sample=await p.evaluate(example,xml)
  assert(await p.evaluate(value=>window.setPersonalBuild(value,{sameSource:true}),sample.build))
  await p.waitForSelector('#gpBudget')
  assert.equal(await p.inputValue('#gpBudget'),'10')
  assert.deepEqual(await p.evaluate(()=>window.manaBudget({ManaCostPerSecond:40,ManaRegen:8,
    ManaLeechGainRate:23,ManaOnHitRate:15})),{cost:40,gain:31,missing:9})
  assert(!await p.isChecked('#gpAuto'))
  await p.click('#gpMore')
  assert.equal(await p.locator('#gpKeep :checked').count(),0)
  await p.click('[data-preset=hands]')
  assert.equal(await p.locator('#gpKeep input:not(:checked)').count(),2)
  await p.click('[data-preset=all]')
  await save('slots','#gpMount')
  await layout()
  await p.click('#gpMore')
  await p.selectOption('#gpSource','manual')
  assert(await p.locator('#gpAuto').isHidden())
  assert(await p.locator('#gpFind').isHidden())
  for(let i=0;i<sample.items.length;i++){
    if(i>=2)await p.click('#gpAdd')
    assert.equal(await p.inputValue('#gpSlot'+i),'auto')
    await p.fill('#gpCost'+i,String(sample.items[i][0]))
    await p.fill('#gpItem'+i,sample.items[i][1])
  }
  console.log('12 manual offers')
  const result=await search()
  assert(result.verified&&result.plan.code)
  assert.deepEqual(result.plan.items.map(i=>i.slot),['Weapon 1','Boots','Gloves'])
  assert.deepEqual(result.plan.items.map(i=>i.cost),[4,3,3])
  assert.equal(result.plan.cost,10)
  assert.equal(result.plan.remaining,0)
  assert.equal(result.plan.together,false)
  for(const slot of ['Weapon 1','Weapon 2','Body Armour','Helmet','Gloves','Boots','Belt','Amulet','Ring 1','Ring 2'])
    assert(result.coverage[slot]>0,slot)
  for(const k of ['FireResist','ColdResist','LightningResist']){
    assert.equal(result.plan.items[1].step[k],75)
    assert(result.plan.items.every(i=>i.step[k]>=result.before.stats[k]))
  }
  for(const [k,[a,b]] of Object.entries(result.plan.comparison))assert(b>=a-1e-8,k)
  assert.equal(await p.locator('.gpProof .avChanges>div').count(),Object.keys(result.plan.comparison).length)
  assert(result.plan.after.TotalDPS>result.before.stats.TotalDPS*2)
  assert.equal(await p.locator('.gpItem').count(),3)
  assert.equal(await p.locator('.gpItem a').count(),0)
  await p.locator('.gpCoverage summary').click()
  await save('equipment','#gpMount',1480)
  await layout()
  await p.fill('#gpBudget','9')
  assert(await p.locator('#gpResult').isHidden())
  assert.equal(await p.locator('.gpItem').count(),0)
  await p.click('#gpMore')
  await p.click('[data-preset=rings]')
  await p.click('#gpMore')
  const rejected=await search()
  assert.equal(rejected.plan,null)
  assert.equal(rejected.verified,false)
  assert.deepEqual(rejected.pairFloor,{minimum:10,missing:1})
  assert((await p.locator('#gpDetails').innerText()).includes('1 ex'))
  await save('shortfall','#gpMount')
  await p.fill('#gpBudget','10')
  const pair=await search()
  assert(pair.plan.together&&pair.verified)
  assert.deepEqual(pair.plan.items.map(i=>i.cost).sort(),[4,6])
  await save('pair','#gpMount',1020)
  await layout()
  await p.reload()
  await p.waitForSelector('#gpBudget')
  assert.equal(await p.locator('.gpItem').count(),0)
  assert.equal(await p.inputValue('#gpItem0'),'')
  assert(!await p.evaluate(()=>JSON.stringify(localStorage).includes('Storm Coil')))
  await p.evaluate(()=>{location.hash='optimizer/trade'})
  await p.waitForSelector('#optKit')
  await p.fill('#optBudget','7.25')
  await p.selectOption('#optBudgetCurrency','divine')
  await p.fill('#optTradeLeague','Standard')
  await p.click('#optKit')
  await p.waitForSelector('#gpBudget')
  assert.equal(await p.inputValue('#gpBudget'),'7.25')
  assert.equal(await p.inputValue('#gpCurrency'),'divine')
  assert.equal(await p.inputValue('#gpLeague'),'Standard')
  assert.deepEqual(requests.map(r=>r.source),['manual','manual','manual'])
  console.log('Shared budget and manual trials passed')
  await p.selectOption('#gpSource','targets')
  await p.selectOption('#gpGoal','resists')
  await p.check('#gpAuto')
  await p.click('#gpMore')
  await p.click('[data-preset=rings]')
  await p.selectOption('#gpCount','2')
  await p.click('#gpMore')
  const targets=await search()
  assert(targets.verified&&targets.source==='targets')
  assert.equal(targets.plan.cost,null)
  assert.equal(targets.plan.items.reduce((v,i)=>v+i.limit,0),7.25)
  assert(await p.locator('.gpItem a').count()>0)
  assert.equal(await p.locator('.gpQuick a').count(),targets.plan.items.length)
  await layout()
  await p.reload()
  await p.waitForSelector('#gpDetails .gpItem')
  assert(await p.isChecked('#gpAuto'))
  assert.equal(await p.inputValue('#gpCount'),'2')
  assert.equal(await p.locator('#gpKeep input:not(:checked)').count(),2)
  assert.equal(requests.length,4)
  const newer=sample.build.replace(/(<Build\b[^>]* level=")57"/,(_,start)=>start+'58"')
  assert.notEqual(newer,sample.build)
  const refreshed=p.waitForResponse('**/api/gear-plan')
  assert(await p.evaluate(value=>window.setPersonalBuild(value,{sameSource:true}),newer))
  const response=await refreshed
  const updated=await response.json()
  assert.equal(response.status(),200,updated.error)
  assert.equal(updated.before.level,58)
  assert(updated.verified&&updated.source==='targets')
  assert.equal(requests.length,5)
  assert.equal(requests.at(-1).budget,7.25)
  assert.equal(requests.at(-1).currency,'divine')
  assert.equal(requests.at(-1).league,'Standard')
  assert.equal(requests.at(-1).goal,'resists')
  assert.equal(requests.at(-1).maxChanges,2)
  assert.deepEqual(requests.at(-1).locked,requests.at(-2).locked)
  assert(!requests.at(-1).items)
  await p.waitForSelector('#gpDetails .gpItem')
  await p.uncheck('#gpAuto')
  assert.equal(await p.evaluate(()=>JSON.parse(localStorage.getItem('atlas.gearPlan.v1')).autoRefresh),false)
  const links=p.waitForResponse('**/api/gear-plan')
  await p.click('#gpFind')
  const filters=await (await links).json()
  assert.equal(requests.at(-1).source,'links')
  assert.equal(filters.plan,null)
  assert(!filters.verified)
  assert.deepEqual(filters.searches.map(s=>s.slot),['Ring 1','Ring 2'])
  await p.waitForSelector('#gpBrowse .gpGrid a')
  assert.equal(await p.locator('#gpBrowse a').count(),2)
  assert.equal(await p.locator('#gpDetails .gpItem').count(),updated.plan.items.length)
  assert((await p.locator('#gpBrowse .gpGrid a').evaluateAll(a=>a.map(x=>x.href))).every(
    url=>url.startsWith('https://www.pathofexile.com/trade2/search/poe2/Standard/')))
  const savedLinks=()=>p.locator('#gpBrowse .gpGrid a').evaluateAll(a=>a.map(x=>x.href))
  const first=await savedLinks()
  assert(await p.evaluate(value=>window.setPersonalBuild(value,{sameSource:true}),newer))
  assert.deepEqual(await savedLinks(),first)
  assert.equal(await p.locator('#gpPrevious').count(),0)
  await p.reload()
  await p.waitForSelector('#gpBrowse .gpGrid a')
  assert.deepEqual(await savedLinks(),first)
  assert.equal(await p.locator('#gpPrevious').count(),0)
  assert.equal(requests.length,6)
  assert.equal(await p.locator('.gpQuick a').count(),updated.plan.items.length)
  await p.click('.gpLimits summary')
  await layout()
  await p.fill('#gpBudget','10')
  assert.equal(await p.locator('#gpResult a,#gpBrowse a').count(),0)
  const messages=await p.evaluate(()=>{
    const root=document.createElement('div')
    root.innerHTML=window.pobNotices({warnings:[
      'You have too many gem groups allocated. Max allowed is 1. You have 2 non-item/non-granted gem groups allocated.',
      'You have too many gem groups allocated. Max allowed is 1. You have 2 non-item/non-granted gem groups allocated.',
      'Set, Weapon 1 — PoB only partially recognized the modifier “Purifies on Killing Blow” and skipped the entire line.'
    ],before:{skillGroups:[{name:'Cyclone',index:1,main:true},{name:'<img src=x>',index:2,sets:[2]}]}})
    return [root.textContent,root.querySelectorAll('li').length,root.querySelectorAll('img').length]
  })
  assert.equal(messages[1],2)
  assert.equal(messages[2],0)
  assert(!/You have too many|only partially recognized/.test(messages[0]))
  assert(messages[0].includes('Purifies on Killing Blow'))
  assert.deepEqual(errors,[])
  console.log('GEAR_UI_OK',result.before.skill,result.coverage,result.plan.items.map(i=>i.slot))
}

;(async()=>{
  const browser=await chromium.launch({channel:'chrome'})
  try{await check(browser)}finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1})
