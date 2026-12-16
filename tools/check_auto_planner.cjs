// node tools/check_auto_planner.cjs (Chrome + playwright-core). All PoB
// responses are fixtures. The browser never opens a real character or server.
'use strict'
const {chromium}=require('playwright-core')
const assert=require('node:assert/strict')
const {join}=require('node:path')
const origin='http://127.0.0.1:8726'
const goal={className:'Duelist',ascendancy:'Knight',skill:'Cyclone',count:3,focus:'melee',gems:[],items:[]}
const meta={revision:'test',count:3,goals:[goal],date:'2026-01-01'}
const fixture=level=>{
  const skills=level===54?['Cyclone','Charged Slash']:['Charged Slash','Cyclone']
  return `<PathOfBuilding2><Build level="${level}"/><Skills activeSkillSet="2">
    <SkillSet id="1"><Skill enabled="true"><Gem nameSpec="Other set"/></Skill></SkillSet>
    <SkillSet id="2">
      <Skill enabled="true" removed="true"><Gem nameSpec="Removed"/></Skill>
      <Skill enabled="false"><Gem nameSpec="Disabled"/></Skill>
      <Skill enabled="true" set1="false" set2="true"><Gem nameSpec="Swap"/></Skill>
      ${skills.map(name=>`<Skill enabled="true"><Gem nameSpec="${name}"/></Skill>`).join('')}
      <Skill enabled="true"><Gem nameSpec="Support" skillId="SupportTest"/></Skill>
      <Skill enabled="true" source="Item:1"><Gem nameSpec="Item"/></Skill>
      <Skill enabled="true"><Gem nameSpec="Disabled" enabled="false"/></Skill>
    </SkillSet></Skills></PathOfBuilding2>`
}
const node={id:7,name:'Strike',stats:['Melee damage'],graphId:'passive:7'}
function result(body){
  const {clear,boss,bossWeight}=body.roles
  const roles=[
    {role:'clear',group:clear,enemy:'None',skill:'Charged Slash',weight:1-bossWeight/100,dps:100},
    {role:'boss',group:boss,enemy:'Boss',skill:'Cyclone',weight:bossWeight/100,dps:200}
  ]
  const delta={TotalDPS:999,Life:3}, gains=[-2,10],combined=-2+12*bossWeight/100
  const action={...node,op:'add',delta,gains,combined}
  const winner={goal:'Strike',points:1,actions:[action],path:[node],fromName:'Start',delta,gains,combined,score:2}
  return {roles,winner,alternatives:[],tested:1,rejected:0,reasons:[],warnings:['Import warning'],
    skill:'Cyclone',currentSkill:'Charged Slash',level:53,base:{},provisional:true}
}

async function run(browser){
  const page=await browser.newPage()
  page.setDefaultTimeout(7500)
  await page.clock.install()
  const errors=[], plans=[],points=[]
  let release,failOnce=true
  page.on('pageerror',err=>errors.push(err.message))
  page.on('dialog',dialog=>dialog.accept())
  await page.route('**/*',async route=>{
    const request=route.request(), url=new URL(request.url()), path=url.pathname
    const json=(body,status=200)=>route.fulfill({json:body,status})
    if(url.origin!==origin)return route.abort()
    if(path==='/'||/^\/[a-z-]+\.(js|css|svg)$/.test(path))
      return route.fulfill({path:join(__dirname,'..','web',path==='/'?'index.html':path.slice(1))})
    const body=request.method()==='POST'?request.postDataJSON():{}
    switch(path){
      case '/api/overview':return json({snapshots:[{pob:'v0.26.0'}],leveling:{},passiveMeta:meta,rewards:[]})
      case '/api/live':return json({migrated:true,version:1,level:53,claimed:[]})
      case '/api/zones':return json([])
      case '/api/passive-meta':return json(meta)
      case '/api/account':return json({available:false})
      case '/api/passive-route':return json({path:[node],goal:'Quick',reason:'Quick path'})
      case '/api/calculate':{
        const level=Number(body.build.match(/level="(\d+)"/)[1])
        const clear=level===54?4:3,boss=7-clear
        const adaptive={primary:'Charged Slash',linked:[],roles:level===55?undefined:{clear,boss,bossWeight:50,goal:'Cyclone'}}
        return json({adaptive,warnings:[],cleanBuild:body.build,links:[['Charged Slash'],['Cyclone']],
          before:{...goal,skill:'Charged Slash',weaponSet:1,level,mainGroup:clear,items:{},stats:{TotalDPS:500}}})
      }
      case '/api/plan':
        plans.push(body)
        if(plans.length===1)await new Promise(resolve=>{release=resolve})
        else if(failOnce){failOnce=false;return json({error:'Busy'},429)}
        return json(result(body))
      case '/api/ascendancy-plan':
        assert.deepEqual(body.roles,{clear:4,boss:3,bossWeight:75})
        return json({tested:0,reasons:['No steps'],ascensions:[],warnings:[],rejected:0})
      case '/api/optimize':{
        if(body.tree.mode==='inspect')return json({tree:{targets:[node],spent:2,maximum:10}})
        points.push(body)
        const {roles,winner}=result(body)
        const original=roles.map(r=>({mainGroup:r.group,enemy:r.enemy,weaponSet:1,level:54,
          passives:{spent:2},stats:{TotalDPS:r.dps}}))
        return json({original,roles,provisional:true,evaluated:2,verified:true,rejected:[],
          ranked:[{tree:{target:node},score:winner.combined,gains:winner.gains,
            scenarios:winner.gains.map((v,i)=>({passives:{spent:3},stats:{TotalDPS:roles[i].dps*(1+v/100)}}))},{score:0}]})
      }
      default:errors.push(path);return route.abort()
    }
  })
  const tick=async(ms=1500)=>page.clock.fastForward(ms)
  const load=level=>page.evaluate(xml=>window.setPersonalBuild(xml,{sameSource:true}),fixture(level))
  await page.goto(origin+'/#character')
  await page.waitForSelector('#mbBegin')
  assert(await load(53))
  assert.equal(await page.inputValue('#lvRoleMode'),'auto')
  assert.match(await page.innerText('.lvHero h1'),/Knight · Cyclone/)
  await tick()
  await page.waitForFunction(()=>window.passiveRoles.automatic())
  assert.deepEqual(plans[0].roles,{clear:3,boss:4,bossWeight:50})
  assert.equal(plans[0].guide,'meta')
  assert.equal(plans[0].points,5)
  assert(await load(54),'A background plan must not prevent a new import')
  release()
  await page.waitForFunction(()=>!window.passiveRoles.automatic())
  assert(!await page.isVisible('#lvPlanResult'))
  await tick()
  await page.locator('#lvPlanStatus').filter({hasText:'повторит'}).waitFor()
  await tick(3500)
  await page.locator('#lvPlanResult .planProvisional').waitFor()
  assert.deepEqual(plans.at(-1).roles,{clear:4,boss:3,bossWeight:50})
  assert.equal(await page.locator('#lvPlanResult .planGains').count(),2)
  assert.match(await page.innerText('#lvPlanResult'),/100 → 98 DPS.*-2%[\s\S]*200 → 220 DPS.*\+10%/)
  assert.doesNotMatch(await page.innerText('#lvPlanResult'),/999/)
  assert.match(await page.innerText('.lvRouteLink'),/Strike.*\+4%/)
  await page.evaluate(()=>window.renderPersonalBuild())
  await tick()
  assert.equal(plans.length,3,'Remount must reuse the latest result')
  await page.selectOption('#lvRoleMode','pair')
  assert(!await page.isVisible('#lvPlanResult'))
  assert.deepEqual(await page.locator('#lvRoleClear option').evaluateAll(nodes=>nodes.map(n=>n.value)),['3','4'])
  await page.selectOption('#lvBossWeight','75')
  await page.click('#lvAscendRun')
  await page.locator('#lvAscendResult').filter({hasText:'No steps'}).waitFor()
  await page.click('#lvCompare > summary')
  await page.check('#mbPoint')
  await page.click('#mbFind')
  await page.locator('#mbPlan .planGains').waitFor()
  assert.deepEqual(points[0].roles,{clear:4,boss:3,bossWeight:75})
  assert.deepEqual(points[0].minima,{})
  assert.match(await page.innerText('#mbPlan'),/\+7%/)
  await page.selectOption('#lvBossWeight','25')
  assert.equal(await page.innerText('#mbPlan'),'')
  await page.reload()
  await page.waitForSelector('#lvRoleClear')
  assert.equal(await page.inputValue('#lvBossWeight'),'25')
  assert(await load(53))
  assert.equal(await page.inputValue('#lvRoleClear'),'3')
  assert.equal(await page.inputValue('#lvRoleBoss'),'4')
  await page.selectOption('#lvRoleMode','single')
  await tick()
  assert.match(await page.innerText('.lvHero h1'),/Charged Slash/)
  assert(await load(55))
  await page.selectOption('#lvRoleMode','auto')
  await tick()
  assert.equal(plans.length,3,'Skill names alone must not trigger auto mode')
  assert.deepEqual(errors,[])
  console.log('PASS auto path, stale results, busy retry, two-role gains, group indices, manual choice and single fallback')
}
;(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true})
  try {await run(browser)}finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1})
