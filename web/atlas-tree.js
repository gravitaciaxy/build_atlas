// The Atlas has separate roots. Never spend the player's points or try to
// infer their allocations from a PoB passive tree.
'use strict';
(() => {
  const names={generic:'Общее дерево',breach:'Разлом',ritual:'Ритуал',delirium:'Делириум',
    expedition:'Экспедиция',abyss:'Бездна',temple:'Храм'}
  const genericKeys=['shrines','essence','moreEssence','boxes','stones','bosses','spirits','rares']
  const treeFor=key=>genericKeys.includes(key)?'generic':key
  const pathFor=key=>data.advisor.paths?.[key]||[]
  const lastFor=key=>pathFor(key).at(-1)?.id
  const nodeLink=n=>`<a href="${go(n)}" class="egLink" lang="en">${esc(dataName(n))} ↗</a>`
  let graph,observer,demoProgress=[],sessionProgress,rollback
  const dataName=id=>graph.nodes[id]?.name||''
  const walk=(start,allowed)=>{
    const queue=[start],seen=new Set(queue)
    for(const id of queue){
      for(const to of graph.nodes[id].links){
        if(!seen.has(to)&&(!allowed||allowed.has(to))){
          queue.push(to);seen.add(to)
        }
      }
    }
    return seen
  }
  function connected(saved){
    const keep=new Set()
    for(const start of Object.values(graph.starts)){
      for(const id of walk(start,saved))if(id!==start)keep.add(id)
    }
    return keep
  }
  function pathTo(start,goal,marks){
    if(!goal||goal===start)return []
    // With no allocations, follow the order of the verified branch. Once
    // marked, all connected passives are valid origins for the next step.
    const queue=[...walk(start,marks)],parent=new Map(queue.map(id=>[id,null]))
    if(parent.has(goal))return []
    for(const id of queue){
      for(const next of graph.nodes[id].links){
        if(parent.has(next))continue
        parent.set(next,id)
        if(next===goal){
          const route=[]
          for(let n=next;parent.get(n)!==null;n=parent.get(n))route.push(n)
          return route.reverse()
        }
        queue.push(next)
      }
    }
    return []
  }
  function storage(demo){
    const key='build-atlas:atlas:'+data.advisor.league+':'+graph.digest
    let list=demo?demoProgress:sessionProgress
    if(!list)try{list=JSON.parse(localStorage.getItem(key))}catch{}
    const marks=connected(new Set(Array.isArray(list)?list:[]))
    function save(){
      const values=[...marks]
      if(demo){demoProgress=values;return true}
      sessionProgress=values
      try{localStorage.setItem(key,JSON.stringify(values));return true}catch{return false}
    }
    return {marks,save,key:demo?'demo':key}
  }
  function routing(m,mode,focus,marks){
    const picks=m?.picks||[],wait=m?.wait||[]
    const available=picks.filter(r=>graph.nodes[lastFor(r.key)])
    const next=rows=>rows.find(r=>!marks.has(lastFor(r.key)))||rows[0]
    const auto=next(available)
    const manual=genericKeys.includes(mode)||Object.hasOwn(names,mode)
    const key=manual?(mode==='generic'?next(available.filter(r=>genericKeys.includes(r.key)))?.key:mode):auto?.key
    const tree=treeFor(key)||'generic',start=graph.starts[tree],members=walk(start)
    const goal=members.has(focus)?focus:members.has(lastFor(key))?lastFor(key):start
    const suggestion=available.find(r=>lastFor(r.key)===goal)
    const owned=[...members].filter(id=>marks.has(id))
    const path=suggestion&&!owned.length?pathFor(suggestion.key).map(r=>r.id):pathTo(start,goal,marks)
    const risk=wait.find(r=>lastFor(r.key)===goal||path.includes(lastFor(r.key)))
    return {tree,start,members,goal,path,owned,suggestion,risk,auto,manual}
  }

  function recommendations(rows,advice,later){
    if(!rows.length)return ''
    return `<section class="atAdvice"><h2>${later?'Какие узлы отложить':'Что фармить'}</h2>
      ${rows.map(({key,name,why})=>{
        const target=lastFor(key),price=!later&&advice.marketGroups[key]
        return `<article>
          <div class="egLine"><h3>${esc(name)}</h3>
            ${price?`<a href="#market/prices?group=${price}">Цены на рынке →</a>`:''}</div>
          <p>${esc(why)}</p>
          ${target?`<a class="atJump" href="#atlas/${key}">${esc(dataName(target))} →</a>`:''}</article>`
      }).join('')}</section>`
  }

  // Position the actual nodes in screen space. Buttons stay keyboard
  // navigable and readable at any zoom. Only the connecting lines use SVG.
  function diagram(root,route,marks,wait,choose){
    const {goal,path,members,start}=route
    const here=s=>root.querySelector(s)
    const panel=here('.atScreen')
    const ids=[...members],nodes=graph.nodes,steps=new Map(path.map((id,i)=>[id,i+1]))
    const index=new Map(ids.map((id,i)=>[id,i]))
    const danger=new Set(wait.map(r=>lastFor(r.key)))
    const names=ids.map(id=>id===start?'Старт':dataName(id))
    const edges=[],chain=new Set()
    const anchor=path.length?(nodes[path[0]].links.find(x=>marks.has(x))||start):goal
    for(let i=0;i<path.length;i++)chain.add([path[i-1]||anchor,path[i]].sort().join('|'))
    for(const id of ids)for(const to of nodes[id].links){
      if(id<to)edges.push({id,to,hot:chain.has(id+'|'+to),done:[id,to].every(n=>marks.has(n)||n===start)})
    }
    const label=(id,i)=>{
      const state=marks.has(id)?'Взято':steps.has(id)?'Шаг '+steps.get(id):danger.has(id)?'Отложить':''
      return names[i]+(state?' · '+state:'')
    }
    const star='<svg aria-hidden="true" viewBox="0 0 24 24"><path d="M12 1 15 9 23 12 15 15 12 23 9 15 1 12 9 9Z" fill="currentColor"/><circle cx="12" cy="12" r="2" fill="#172333"/></svg>'
    const hub='<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4"><circle cx="12" cy="12" r="8"/><path d="M1 12h22M12 1v22M4 4l16 16M20 4 4 20"/><circle cx="12" cy="12" r="3" fill="currentColor"/></svg>'
    panel.innerHTML=`<svg class="atEdges" aria-hidden="true">${edges.map(e=>`<line class="${e.hot?'hot':e.done?'done':''}"/>`).join('')}</svg>
      ${ids.map((id,i)=>{
        const kind=nodes[id].kind,done=marks.has(id),risky=danger.has(id)
        const state=done?'done':risky?'later':steps.has(id)?'step':''
        return `<button type="button" class="atNode ${kind} ${state}${goal===id?' chosen':''}" data-node="${i}"
          tabindex="${goal===id?0:-1}" aria-label="${esc(label(id,i))}" aria-pressed="${id===goal}">
          <span>${id===start?hub:done?'✓':steps.get(id)||(risky?'!':kind==='keystone'?star:kind==='notable'?'◆':'')}</span></button>`
      }).join('')}
      <div class="atTip" hidden></div>`
    const buttons=Array.from(panel.querySelectorAll('button')),lines=panel.querySelectorAll('line')
    const tip=here('.atTip')
    let w=0,h=0,zoom=1,cx=0,cy=0,scale=1,fit=1,drag,move=false,points=[]
    const extent=list=>{
      const xs=list.map(i=>nodes[i].point[0]),ys=list.map(i=>nodes[i].point[1])
      const minX=Math.min(...xs),minY=Math.min(...ys),maxX=Math.max(...xs),maxY=Math.max(...ys)
      return {x:(minX+maxX)/2,y:(minY+maxY)/2,width:Math.max(1,maxX-minX),height:Math.max(1,maxY-minY)}
    }
    const limits=extent(ids)
    const clamp=(n,min,max)=>Math.max(min,Math.min(max,n))
    const closest=Math.min(...edges.map(e=>{
      const [x,y]=nodes[e.id].point,[a,b]=nodes[e.to].point
      return Math.hypot(x-a,y-b)
    }))
    function paint(){
      scale=fit*zoom
      cx=clamp(cx,limits.x-limits.width/2,limits.x+limits.width/2)
      cy=clamp(cy,limits.y-limits.height/2,limits.y+limits.height/2)
      points=ids.map(id=>{
        const [x,y]=nodes[id].point
        return [w/2+(x-cx)*scale,h/2+(y-cy)*scale]
      })
      const size=clamp(closest*scale*.72,12,33)
      panel.style.setProperty('--at-dot',size+'px')
      panel.style.setProperty('--at-hit',clamp(closest*scale*.97,16,43)+'px')
      buttons.forEach((b,i)=>{
        const [x,y]=points[i]
        b.style.left=x+'px'
        b.style.top=y+'px'
      })
      edges.forEach(({id,to},i)=>{
        const [x,y]=points[index.get(id)],[a,b]=points[index.get(to)]
        lines[i].setAttribute('x1',x);lines[i].setAttribute('y1',y)
        lines[i].setAttribute('x2',a);lines[i].setAttribute('y2',b)
      })
      here('#atOut').disabled=zoom<=1
      here('#atIn').disabled=zoom>=6
      here('#atScale').textContent=num(Math.round(100*zoom))+'%'
      tip.hidden=true
    }
    function center(all){
      const target=all?limits:extent([...path,anchor,goal])
      zoom=all?1:clamp(Math.min((w-85)/(target.width+180),(h-85)/(target.height+180),.265)/fit,1,6)
      const midpoint=(n,mid,span,size)=>{
        const slack=Math.max(0,span/2-(size-80)/2/(zoom*fit))
        return clamp(n,mid-slack,mid+slack)
      }
      cx=midpoint(target.x,limits.x,limits.width,w)
      cy=midpoint(target.y,limits.y,limits.height,h)
      paint()
    }
    function measure(){
      if(!panel.isConnected){watch.disconnect();return}
      if(w===panel.clientWidth&&h===panel.clientHeight)return
      w=panel.clientWidth;h=panel.clientHeight
      fit=Math.min((w-64)/limits.width,(h-70)/limits.height)
      if(fit>0)center(false)
    }
    const watch=new ResizeObserver(measure)
    observer?.disconnect();observer=watch
    watch.observe(panel);measure()
    const adjust=factor=>{zoom=clamp(zoom*factor,1,6);paint()}
    here('#atOut').onclick=()=>adjust(1/1.35)
    here('#atIn').onclick=()=>adjust(1.35)
    here('#atFit').onclick=()=>center(true)
    here('#atCenter').onclick=()=>center(false)
    function pointTo(i,focus){
      const b=buttons[i]
      const [x,y]=points[i]
      if(focus&&(x<22||x>w-22||y<22||y>h-22)){
        ;[cx,cy]=nodes[ids[i]].point
        paint()
      }
      buttons.forEach(btn=>{btn.tabIndex=btn===b?0:-1})
      if(focus)b.focus({preventScroll:true})
      showTip(i)
    }
    function showTip(i){
      if(!points.length||drag)return
      const [x,y]=points[i]
      tip.textContent=label(ids[i],i)
      tip.hidden=false
      const half=tip.offsetWidth/2+5
      tip.style.left=clamp(x,half,w-half)+'px'
      tip.style.top=(y>tip.offsetHeight+32?y-tip.offsetHeight-27:y+26)+'px'
    }

    const keys={ArrowUp:[0,-1],ArrowDown:[0,1],ArrowRight:[1,0],ArrowLeft:[-1,0]}
    buttons.forEach((b,i)=>{
      b.onmouseenter=()=>showTip(i)
      b.onfocus=()=>showTip(i)
      b.onblur=b.onmouseleave=()=>{tip.hidden=true}
      b.onclick=e=>{
        if(move&&e.detail)return
        choose(ids[i],e.detail===0)
      }
      b.onkeydown=e=>{
        if(e.key==='Escape'){tip.hidden=true;return}
        if(e.key==='Home'){e.preventDefault();pointTo(0,true);return}
        if(!Object.hasOwn(keys,e.key))return
        e.preventDefault()
        const [vx,vy]=keys[e.key],[x,y]=points[i]
        let best=Infinity,dest=i
        points.forEach(([a,b],j)=>{
          const ahead=vx*(a-x)+vy*(b-y)
          const side=Math.abs(vy*(a-x)-vx*(b-y))
          if(ahead<1)return
          const cost=ahead+2*side+side*side/ahead
          if(cost<best){best=cost;dest=j}
        })
        pointTo(dest,true)
      }
    })
    panel.onpointerdown=e=>{
      if(!e.isPrimary||e.button!==0)return
      move=false
      drag={x:e.clientX,y:e.clientY,cx,cy,id:e.pointerId}
    }
    panel.onpointermove=e=>{
      if(!drag||drag.id!==e.pointerId)return
      const x=e.clientX-drag.x,y=e.clientY-drag.y
      if(!move&&Math.hypot(x,y)<5)return
      if(!move)panel.setPointerCapture(e.pointerId)
      move=true
      cx=drag.cx-x/scale;cy=drag.cy-y/scale;paint()
    }
    panel.onpointerup=panel.onpointercancel=panel.onlostpointercapture=()=>{drag=null}
    panel.onpointerleave=()=>{if(!move)drag=null}
    // Avoid focus scrolling the clipped canvas instead of its viewport.
    panel.onscroll=()=>{panel.scrollLeft=0;panel.scrollTop=0}
  }

  function lines(stats){
    return stats.map(line=>`<p lang="en">${esc(line)}</p>`).join('')
  }
  function guide(route,m,marks){
    const {goal,path,start,risk,suggestion,owned}=route
    const node=graph.nodes[goal],next=path[0]
    const intro=risk?'Лучше отложить · '+risk.name:suggestion?'По билду · '+suggestion.name:''
    const why=risk?.why||suggestion?.why
    const complete=goal!==start&&marks.has(goal)
    const head=goal===start?'Старт дерева':dataName(goal)
    const alternative=m?.picks.find(r=>lastFor(r.key)&&lastFor(r.key)!==goal&&!marks.has(lastFor(r.key)))
    const label=complete?'Уже отмечено':!next?'Обзор ветки':risk||!suggestion?'Просмотр пути':'Следующее очко'
    const proceed=next&&m?`<button type="button" class="btn ${risk?'':'main'}" id="atMark">
      ${risk?'Уже взято в игре':'Отметить взятым'} <span aria-hidden="true">✓</span></button>`:''
    return `<aside class="atGuide" aria-label="План для дерева">
      <div class="atFeature">
        <div class="eyebrow ${risk?'atDanger':''}">${label}</div>
        <h2 id="atNext" tabindex="-1">${esc(next?dataName(next):head)}</h2>
        ${next||complete?`<div class="atEffect">${lines(graph.nodes[next||goal].stats)}</div>`:
          '<p>Выбери узел на схеме или найди его по названию. Покажу порядок от старта или от твоих отметок.</p>'}
        ${why?`<p class="atWhy"><b class="${risk?'atDanger':''}">${esc(intro)} · </b>${esc(why)}</p>`:''}
        ${proceed}
        ${complete&&m?'<button class="btn" type="button" id="atUnmark">Снять отметку</button>':''}
      </div>
      ${next?`<div class="atPath"><div class="egLine"><h3>Путь к цели</h3>
        <span>Осталось очков · ${num(path.length)}</span></div>
        <ol>${path.map((id,i)=>`<li><span>${i+1}</span>${nodeLink(id)}</li>`).join('')}</ol>
        ${path.length>1?`<div class="atEffect">${lines(node.stats)}</div>`:''}</div>`:''}
      ${node.options.length?`<details><summary>Варианты узла · ${num(node.options.length)}</summary>
        <ol class="atOptions">${node.options.map(group=>`<li>${lines(group)}</li>`).join('')}</ol></details>`:''}
      ${!next&&goal!==start?`<p class="atData">${nodeLink(goal)}</p>`:''}
      ${alternative&&goal!==start?`<div class="atOther"><h3>${suggestion&&!risk?'Следующая цель':'Совет по билду'}</h3>
        <a class="atJump" href="#atlas/${alternative.key}">${esc(alternative.name)} · ${esc(dataName(lastFor(alternative.key)))} →</a>
        <p>${esc(alternative.why)}</p></div>`:''}
      ${goal===start?`<div class="atPath"><h3>Узлы рядом со стартом</h3>
        ${node.links.map(key=>`<button class="egText atNear" type="button" data-choose="${esc(key)}">${esc(dataName(key))} →</button>`).join('')}</div>`:''}
      ${owned.length?`<details id="atOwned"><summary>Отмечено в этом дереве · ${num(owned.length)}</summary>
        ${owned.map(id=>`<button class="egText atNear" type="button" data-choose="${esc(id)}">✓ ${esc(dataName(id))}</button>`).join('')}
        <button type="button" class="btn" id="atReset">Сбросить отметки этого дерева</button></details>`:''}
      </aside>`
  }
  function canvas(route){
    return `<div class="atCanvas"><div class="atCanvasHead">
        <h2>${names[route.tree]}</h2>
        <div class="atSearch"><input type="search" id="atFind" autocomplete="off" maxlength="120"
          aria-label="Поиск по узлам этого дерева" placeholder="Название или эффект узла" aria-controls="atMatches">
          <div id="atMatches" hidden></div></div></div>
      <div class="atScreen" role="group" aria-label="Узлы Атласа" aria-describedby="atHelp"></div>
      <div class="atTools">
        <div class="atZoom"><button id="atOut" type="button" aria-label="Уменьшить масштаб">−</button>
          <span id="atScale"></span><button id="atIn" type="button" aria-label="Увеличить масштаб">+</button></div>
        <button type="button" class="egText" id="atFit">Всё дерево</button>
        <button type="button" class="egText" id="atCenter">К цели</button>
      </div>
      <div class="atLegend"><span>Маршрут</span><span>Взято</span><span>Отложить</span>
      <small id="atHelp">Перетащи схему или используй стрелки и Enter.</small></div>
    </div>`
  }

  window.renderAtlasTree=(root,tree,m,mode,hero)=>{
    observer?.disconnect()
    if(!tree){
      root.innerHTML='<div class="egJoin"><p>Для этой версии не нашлось подходящей схемы Атласа.</p><a class="btn" href="#maps">К картам →</a></div>'
      return
    }
    graph=tree
    const demo=!!hero?.demo
    const progress=m?storage(demo):{marks:new Set()},{marks}=progress
    const skill=hero?.base.profile
    const style=skill?.projectile?'Снаряды':skill?.area?'Урон по площади':m?.model.melee?'Ближний бой':''
    const move=hero?.base.stats.EffectiveMovementSpeedMod
    const here=s=>root.querySelector(s)
    let focus='',message=''
    function show(){
      const route=routing(m,mode,focus,marks)
      const active=route.manual?route.tree:'auto'
      const restore=m&&rollback?.key===progress.key
      const summary=m?`<div class="atBuild">
          <strong>${esc(m.headline)}</strong>
          ${style?`<span>${style}${(skill?.area||skill?.projectile)&&Number.isFinite(move)?
            ' · Скорость бега '+num(Math.round(move*100))+'%':''}</span>`:''}
          <span>${esc(m.gap)}${m.early?' · '+esc(m.prep):''}</span>
          ${focus||route.manual?'<a id="atReturn" href="#atlas">Вернуть совет по билду →</a>':''}</div>`:''
      root.innerHTML=`<div class="atBlock">
          ${summary}
          <div class="atTrees" role="group" aria-label="Деревья Атласа">
            ${Object.entries({auto:'По билду',...names}).filter(([k])=>m||k!=='auto').map(([k,name])=>{
              const current=k===(m?active:route.tree)
              return `<a href="#atlas${k==='auto'?'':'/'+k}" ${current?'aria-current="page"':''}>${name}</a>`
            }).join('')}
          </div>
          <div class="atSplit">${canvas(route)}${guide(route,m,marks)}</div>
          <div class="atFoot"><span>${demo?'Учебные отметки действуют только в этом окне.':
            'Отмечай взятые узлы вручную. Отметки хранятся на этом устройстве для лиги'}${demo?'':' '+esc(data.advisor.league)+'.'}
            Доступность очков проверь в игре.</span>
            <a class="egLink" href="${esc(graph.source)}" target="_blank" rel="noopener noreferrer">PoE2DB ↗</a>
          </div>
          <div class="atNotice" ${!restore&&!message?'hidden':''}>
            <span role="status">${esc(message)}</span>${restore?'<button class="egText" type="button" id="atUndo">Отменить последнее действие</button>':''}
          </div>
        </div>
        ${m?`<div class="egGrid atRec">${recommendations(m.picks,m,false)}${recommendations(m.wait,m,true)}</div>`:''}`
      function choose(id,keyboard=false){
        if(!route.members.has(id))return
        focus=id
        message=''
        show()
        const item=here('.atNode.chosen')
        if(keyboard)item.focus({preventScroll:true})
        else if(innerWidth<=840)here('.atGuide').scrollIntoView({block:'nearest'})
      }
      function change(action,note){
        rollback={key:progress.key,values:[...marks]}
        action()
        message=progress.save()?note:'Не удалось сохранить отметки. Они действуют только в этом окне.'
        show()
        ;(here('#atMark')||here('#atNext')).focus({preventScroll:true})
      }
      function backToAuto(e){
        if(e.currentTarget.hash===location.hash){
          e.preventDefault()
          focus='';message='';show()
          here('.atTrees a[aria-current]').focus({preventScroll:true})
        }
      }
      for(const a of root.querySelectorAll('.atTrees a,#atReturn,.atJump')){
        a.onclick=e=>{
          if(e.ctrlKey||e.shiftKey||e.altKey||e.metaKey)return
          backToAuto(e)
          if(a.classList.contains('atJump'))root.scrollIntoView({block:'start'})
        }
      }
      for(const b of root.querySelectorAll('[data-choose]'))b.onclick=()=>choose(b.dataset.choose)
      if(here('#atMark'))here('#atMark').onclick=()=>{
        const id=route.path[0]
        if(!id||!graph.nodes[id].links.some(n=>marks.has(n)||n===route.start))return
        change(()=>marks.add(id),'Взято · '+dataName(id))
      }
      if(here('#atUnmark'))here('#atUnmark').onclick=()=>{
        const test=new Set(marks);test.delete(route.goal)
        if(connected(test).size!==test.size){
          here('.atNotice').hidden=false
          here('.atNotice [role=status]').textContent='Этот узел соединяет другие с началом ветки. Сними отметки с дальних узлов.'
          here('.atNotice').scrollIntoView({block:'nearest'})
          return
        }
        change(()=>marks.delete(route.goal),'Отметка снята · '+dataName(route.goal))
      }
      if(here('#atReset'))here('#atReset').onclick=()=>{
        change(()=>route.owned.forEach(id=>marks.delete(id)),'Сброшены отметки · '+names[route.tree])
      }
      if(here('#atUndo'))here('#atUndo').onclick=()=>{
        marks.clear()
        rollback.values.forEach(id=>marks.add(id))
        rollback=null
        message=progress.save()?'Действие отменено.':'Отмена действует только в этом окне.'
        focus=''
        show();here('#atNext').focus({preventScroll:true})
      }
      const search=here('#atFind'),found=here('#atMatches')
      const filter=()=>{
        const q=search.value.trim().toLowerCase()
        found.hidden=!q
        if(!q){found.replaceChildren();return}
        const hits=[...route.members].filter(id=>id!==route.start&&
          [dataName(id),...graph.nodes[id].stats].some(s=>s.toLowerCase().includes(q)))
        found.innerHTML=hits.map(id=>`<button type="button" data-result="${esc(id)}">
          <b>${esc(dataName(id))}</b> <small>${esc(graph.nodes[id].stats[0])}</small></button>`).join('')
          ||'<p role="status">В этом дереве совпадений нет.</p>'
      }
      search.oninput=search.onfocus=filter
      found.onclick=e=>{
        const item=e.target.closest('button')
        if(item)choose(item.dataset.result,e.detail===0)
      }
      here('.atSearch').onkeydown=e=>{
        const item=e.target.closest('button')
        if(e.key==='Escape'){search.focus();search.value='';filter();return}
        if(e.key==='ArrowDown'||e.key==='ArrowUp'){
          e.preventDefault()
          const down=e.key==='ArrowDown'
          const next=item?(down?item.nextElementSibling:item.previousElementSibling):
            (down?found.firstElementChild:found.lastElementChild)
          ;(next||search).focus()
        }
        if(e.key==='Enter'&&e.target===search)found.querySelector('button')?.click()
      }
      const searchBox=here('.atSearch')
      searchBox.onfocusout=e=>{
        if(!searchBox.contains(e.relatedTarget))found.hidden=true
      }
      diagram(root,route,marks,m?.wait||[],choose)
    }
    show()
  }
})()
