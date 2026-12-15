'use strict';
(async()=>{
  const $=id=>document.getElementById(id)
  const nfmt=new Intl.NumberFormat('ru-RU'), num=v=>nfmt.format(v)
  const esc=v=>String(v??'').replace(/[<>"'&]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
  const embedded=$('atlas-data').textContent.trim()
  const external=!embedded
  const path=new URLSearchParams(location.search)
  const data=external?await (await fetch('/api/map'+(path.has('sid')?'?sid='+encodeURIComponent(path.get('sid')):''))).json():JSON.parse(embedded)
  $('atlas-data').remove()
  const {nodes:N,edges:E,kinds:K,relations:R}=data
  // Localised names are also bundled in the portable file, which can run without Build Atlas.
  const names={"guide":"Гайд","class":"Класс","baseline":"Расчёт PoB","ascendancy":"Восхождение","passive":"Пассивка","option":"Вариант","base":"База предмета","unique":"Уникальный предмет","mod":"Модификатор","gem":"Камень","skill":"Эффект","skill_tag":"Тег камня","skill_type":"Тип умения","item_tag":"Тег предмета","item_type":"Тип предмета","requirement":"Требование","rune":"Руна / вставка","reward":"Награда","area":"Локация","quest":"Задание","act":"Акт","event":"Событие","boss":"Босс","budget":"Бюджет очков","mechanic":"Механика","BASE_STATS":"Базовые характеристики","HAS_PASSIVE":"Пассивка","HAS_VARIANT":"Вариант","REPLACES":"Замещает","ASCENDS_TO":"Восхождение","STARTS_AT":"Старт дерева","CONNECTED_TO":"Связь дерева","HAS_OPTION":"Вариант на выбор","GRANTS_GEM_EFFECT":"Даёт эффект","GRANTS_SKILL":"Даёт умение","SUGGESTS":"Совет автора","SUGGESTED_SUPPORT":"Поддержка из гайда","ALLOWS_SETUP":"Допустимый набор","ALLOWS_TYPE":"Тип экипировки","HAS_SKILL_TYPE":"Свойство","HAS_TAG":"Тег","HAS_TYPE":"Тип","HAS_BASE":"База","HAS_VARIANT_BASE":"Вариант базы","POSSIBLE_BASE":"Возможная база","POSSIBLE_MOD":"Возможный мод","CAN_TRANSFORM_TO":"Вариант крафта","WEIGHT_FOR_TAG":"Вес для тега","CREATES":"Создаёт","MODIFIES":"Модифицирует","CAN_ENTER":"Возможен переход","TARGETS":"Цель","REWARDS":"Награда","CONTAINS_AREA":"Локация","HAS_OBJECTIVE":"Цель","ADDS_POINTS":"Начисляет очки","COVERS":"Этап","NEEDS_TYPE":"Требуется","REQUIRES_TYPE_EXPR":"Тип в условии поддержки","EXCLUDES_TYPE_EXPR":"Тип в исключении","ADDS_SKILL_TYPE":"Добавляет тип","HAS_MINION_SKILL_TYPE":"Тип умения приспешника","POSSIBLE_TRANSFORMATION":"Возможное превращение","external_effect":"Эффект RePoE","external_gem":"Камень RePoE","game_augment":"Вставка RePoE","game_base":"База RePoE","game_level":"Уровень монстра RePoE","game_mod":"Модификатор RePoE","game_pool":"Моды по тегам RePoE","game_unique":"Уникальный предмет RePoE","monster_pack":"Группа монстров","monster_variety":"ID монстра","world_record":"Зона RePoE","atlas_map":"Карта Атласа","atlas_option":"Выбор в Атласе","atlas_passive":"Пассивка Атласа","catalog":"Каталог PoE2DB","tree_card":"Пассивка PoE2DB","cost":"Стоимость умения","damage_type":"Вид урона","device_recipe":"Рецепт устройства карт","encounter":"Встреча в Атласе","mechanic_condition":"Условие","mechanic_rule":"Правило механики","minion":"Приспешник","monster_level":"Базовые параметры монстра","pob_table":"Таблица PoB","previous_base":"Прежнее имя базы","scale_rule":"Масштабирование","trade_query":"Торговый запрос","trigger":"Триггер","waystone":"Путевой камень","waystone_mod":"Мод путевого камня","equipment_pair":"Сочетание экипировки","equipment_class":"Класс экипировки","skill_field":"Поле умения PoB","stat":"Характеристика игры","stat_scope":"Раздел справочника","stat_description":"Шаблон описания","stat_line":"Строка свойства","pob_stat":"Параметр PoB","skill_stat_map":"Правило умения","mod_group":"Группа модов","mod_tag":"Тег мода","trade_hash":"Торговый хеш","trade_filter":"Фильтр торговли","db_card":"Карточка PoE2DB","currency":"Валюта","essence":"Эссенция","liquid_emotion":"Жидкая эмоция","emotion":"Эмоция","verisium_recipe":"Рецепт Verisium","world_area":"Зона игры","monster_name":"Название монстра","boss_name":"Название босса","monster_tag":"Тег монстра","area_tag":"Тег локации","spectre":"Призрак","route":"Маршрут зоны","route_step":"Шаг маршрута","npc":"Персонаж кампании","npc_signal":"Реплика NPC","EFFECT_ID_MATCH":"Точный ID эффекта","EXACT_EFFECT_ID":"Эффект по ID в RePoE","EXTERNAL_GRANTS":"Даёт эффект RePoE","MOD_GRANTS_EFFECT":"Эффект модификатора","MOD_GRANTS_GEM":"Камень модификатора","GEM_ID_MATCH":"Точный ID камня","EXTERNAL_RECOMMENDS":"Рекомендованная поддержка RePoE","EXACT_GEM_ID":"Камень по ID в RePoE","AUGMENT_LABEL":"Совпадение имени вставки","BASE_IDENTITY":"ID базы в RePoE","RECIPE_GAME_OUTCOME":"Исход крафта по ID","AUGMENT_BASE":"Основа вставки","LEVEL_CHECK":"Сверка уровня","MOD_IDENTITY":"Точный ID мода","IMPLICIT_MOD":"Встроенный мод","POOL_MEMBER":"Возможный мод","ESSENCE_GAME_MOD":"Мод эссенции по ID","CONDITIONAL_MEMBER":"Условный мод","HAS_CRAFT_POOL":"Группа модов","UNIQUE_LABEL":"Совпадение имени уникального предмета","HAS_MONSTER_PACK":"Группа монстров","AREA_BOSS_ID":"ID из списка боссов","BOSS_ID_CANDIDATE":"Возможный ID босса","PACK_LEADER":"Лидер группы","PACK_MEMBER":"Участник группы","VARIETY_IDENTITY":"Точный ID монстра","PACK_EXTRA":"Дополнительный монстр","EXTERNAL_TYPE":"Тип RePoE","ROLLS_STAT":"Характеристика и диапазон","EXTERNAL_STAT":"Характеристика RePoE","AUGMENT_STAT":"Характеристика вставки","AREA_IDENTITY":"Сверка зоны","CONNECTS_AREA":"Выход в зону","PARENT_TOWN":"Связанный город","ROUTE_AREA_CANDIDATE":"Зона с уникальным названием","VERIFIED_UNIQUE_BASE":"База по свойствам обеих карточек","VARIANT_BASE_MATCH":"Свойство варианта PoB","IN_DIRECTORY":"В каталоге","ATLAS_CONNECTION":"Сосед в Атласе","HAS_ENCOUNTER":"Босс карты","RENAMED_TO":"Новое имя","BOSS_NAME_CANDIDATE":"Совпадение имени босса","RESOURCE_COST":"Стоимость по уровням","CONVERTS_FROM":"Конвертирует из","CONVERTS_TO":"Конвертирует в","GAINS_FROM":"Дополнительно от","GAINS_AS":"Дополнительно в виде","USES_TRADE_FILTER":"Точный ID фильтра","SKILL_LABEL_MATCH":"Название умения совпало с PoE2DB","REQUIRES_CONDITION":"Требует условия","SETS_CONDITION":"Устанавливает условие","GLOBAL_EFFECT":"Глобальный эффект","SCALES_BY":"Масштабируется по","EXCLUDES_CONDITION":"Исключает условие","HAS_MECHANIC":"Применяет правило","DECLARES_MECHANIC":"Объявляет правило","SUMMONS":"Призывает","AREA_LEVEL":"Базовый уровень зоны","ALLOCATES":"Выделяет пассивку","SCALE_TEMPLATE":"Шаблон масштабирования","FILTERS_SKILL":"Ограничение по умению","FILTERS_TYPE":"Ограничение по типу","READS_STAT":"Использует характеристику","MISSING_MECHANIC":"Нет правила в таблицах","COST_STAT":"ID стоимости","TREE_IDENTITY":"Сверка с деревом PoE2DB","TRIGGER_FIELD":"Поле триггера","DESECRATED_MOD":"Мод осквернения карты","AREA_NAME_CANDIDATE":"Совпадение названия зоны","CURRENCY_NAME_CANDIDATE":"Совпадение названия валюты","USES_DAMAGE_TYPE":"Вид урона","USES_MECHANIC_FIELD":"Применяет параметр","MAIN_CLASS":"Основная рука","OFF_CLASS":"Вторая рука","DEFAULT_GEM":"Умение по умолчанию","USES_EQUIPMENT_CLASS":"Класс предмета","DISPLAY_GEM":"Умение из свойства базы","REFERENCES_FIELD":"Ссылается на параметр","HAS_CONSTANT_STAT":"Постоянное значение","HAS_INDEXED_STAT":"Значения по уровням","HAS_QUALITY_STAT":"От качества","HAS_ALT_QUALITY_STAT":"От альтернативного качества","NOT_MINION_STAT":"Исключение для приспешников","DECLARES_STAT_MAP":"Локальное правило","HAS_SKILL_STAT_MAP":"Общее правило","IN_SCOPE":"Раздел справочника","USES_SCOPE":"Использует раздел","INHERITS_SCOPE":"Наследует описания","DESCRIBES_STAT":"Описывает ID","MATCHES_TEMPLATE":"Кандидат по тексту","CACHE_PARSES_AS":"Разбор из кеша PoB","HAS_STAT_LINE":"Исходная строка","IN_MOD_GROUP":"В группе модов","HAS_MOD_TAG":"Тег модификатора","HAS_TRADE_HASH":"Торговый хеш","VERIFIED_BASE_ID":"ID базы совпал","VERIFIED_IMPLICIT_STAT":"Встроенное свойство · PoE2DB","CRAFT_DATA":"Данные крафта","ESSENCE_FOR_TYPE":"Эссенция для типа","ESSENCE_MOD":"Мод от эссенции","EMOTION_FAMILY":"Семейство эмоций","EMOTION_FOR_JEWEL":"Для самоцвета","EMOTION_MOD":"Мод от эмоции","HAS_VERISIUM_RECIPE":"Рецепт Verisium","VERISIUM_OUTCOME":"Исход рецепта","ANOINT_REQUIRES":"Требуется для нанесения","HAS_MONSTER_TAG":"Тег монстра","SPAWNS_IN":"Встречается в зоне","LISTS_MONSTER":"Монстр в зоне","USES_SKILL":"Использует умение","HAS_AREA_TAG":"Тег локации","HAS_MONSTER_NAME":"Название монстра","LISTS_BOSS":"Босс в зоне","MATCHES_WORLD_AREA":"Совпадение зоны","MATCHES_BOSS_NAME":"Совпадение имени босса","FOR_WORLD_AREA":"Маршрут для зоны","HAS_ROUTE_STEP":"Шаг маршрута","SUGGESTS_OBJECTIVE":"Цель гайда","SUGGESTS_NEXT_ROUTE":"Переход по гайду","HAS_SIGNAL":"Реплика","HINTS_AT_STEP":"Признак выполнения шага"}
  const label=v=>names[v]||v
  const domains=[
   ['Персонаж','#f1c17c',-28,-216,'class baseline ascendancy passive option tree_card requirement budget guide'],
   ['Умения','#ba98ff',-288,16,'gem skill skill_tag skill_type skill_field skill_stat_map trigger external_effect external_gem cost minion damage_type'],
   ['Свойства','#70d4ec',25,20,'stat stat_line stat_description stat_scope pob_stat pob_table mechanic mechanic_rule mechanic_condition scale_rule'],
   ['Предметы','#ff9686',300,-154,'base unique game_base game_unique equipment_pair equipment_class item_tag item_type db_card previous_base trade_filter trade_hash trade_query'],
   ['Крафт','#6bd9af',330,122,'rune essence game_augment game_pool game_mod mod mod_group mod_tag currency verisium_recipe emotion liquid_emotion'],
   ['Мир','#76aaff',-175,232,'monster_name boss_name monster_pack monster_level monster_tag monster_variety game_level world_area world_record spectre area_tag'],
   ['Атлас','#ee91c6',120,240,'atlas_passive atlas_map atlas_option waystone waystone_mod device_recipe catalog encounter'],
   ['Кампания','#b8d97c',-361,-200,'act area quest event boss reward route route_step npc npc_signal']
  ]
  const domain=K.map(k=>Math.max(0,domains.findIndex(d=>d[4].split(' ').includes(k))))
  const types=K.map(()=>[]), counts=K.map(()=>new Map()), byId=new Map()
  const offset=new Uint32Array(N.length+1), index=new Uint32Array(E.length/3*2)
  const typeName=i=>label(K[N[i][2]])
  const name=i=>N[i][1]
  const color=k=>domains[domain[k]][1]
  const dot=k=>`<i class="dot" style="--c:${color(k)}"></i>`
  const tag=i=>N[i][2]
  N.forEach(([id,,k],i)=>{types[k].push(i);byId.set(id,i)})
  // Two entries per edge retain the same source, destination and relation.
  for(let i=0;i<E.length;i+=3){
    offset[E[i]+1]++;offset[E[i+1]+1]++
    let a=tag(E[i]),b=tag(E[i+1]);if(a>b)[a,b]=[b,a]
    counts[a].set(b,(counts[a].get(b)||0)+1)
  }
  for(let i=1;i<offset.length;i++)offset[i]+=offset[i-1]
  const fill=offset.slice()
  for(let i=0;i<E.length;i+=3){index[fill[E[i]]++]=i;index[fill[E[i+1]]++]=i}
  const degree=i=>offset[i+1]-offset[i]
  function adjacent(i,fn){
    for(let j=offset[i];j<offset[i+1];j++){
      const e=index[j],out=E[e]===i
      if(E[e]===E[e+1]&&j>offset[i]&&index[j-1]===e)continue
      fn(out?E[e+1]:E[e],R[E[e+2]],out,e)
    }
  }
  const quick=['ascendancy:Knight','guide:madarapoe:act2','skill:ArcPlayer','skill:CyclonePlayer','base:Ruby Ring','catalog:atlas','class:Duelist','class:Witch']
    .map(k=>byId.get(k)).filter(v=>v!==undefined)
  const canvas=$('map'),ctx=canvas.getContext('2d')
  let root=null,selected=null,level=2,route=null,target=null,stack=[],hidden=new Set()
  let vertices=[],lines=[],hover=null,frame=0
  let width=0,height=0,scale=1,tx=0,ty=0,limit=45,list=[],searchResults=[]
  const selectType=k=>{selected=k;sidebar();paint()}
  function remember(){
    stack.push({root,level,selected,route});if(stack.length>60)stack.shift()
  }
  function focus(id,save=true){
    if(save)remember()
    root=id;selected=id;route=null;target=null;hidden.clear();render()
  }
  const rank={TARGETS:1,ASCENDS_TO:2,SUGGESTS:3,CREATES:4,MODIFIES:5,CAN_ENTER:6,
    HAS_PASSIVE:7,CONNECTED_TO:8,GRANTS_GEM_EFFECT:9,GRANTS_SKILL:10,HAS_BASE:11,HAS_MECHANIC:13,
    HAS_TAG:70,IN_DIRECTORY:80,USES_SCOPE:90,IN_SCOPE:90,EXTERNAL_STAT:82,MATCHES_TEMPLATE:92}
  function neighbors(i){
    const peers=new Map()
    adjacent(i,(to,rel,out)=>{
      if(to===i)return
      const priority=(rank[rel]||40)+(out?0:1)
      if(!peers.has(to)||peers.get(to)>priority)peers.set(to,priority)
    })
    return [...peers.keys()].sort((a,b)=>peers.get(a)-peers.get(b)||degree(a)-degree(b)||a-b)
  }
  function network(){
    const marked=new Map([[root,{i:root,d:0,parent:null}]])
    let layer=[root]
    const cap=190
    for(let step=1;step<=level&&layer.length&&marked.size<cap;step++){
      // All branches receive a slot before any one hub consumes the next layer.
      const lists=layer.map(i=>({i,row:neighbors(i),pos:0}))
      layer=[]
      let more=true
      while(more&&marked.size<cap){
        more=false
        for(const x of lists){
          while(x.pos<x.row.length&&marked.has(x.row[x.pos]))x.pos++
          if(x.pos===x.row.length)continue
          const i=x.row[x.pos++]
          marked.set(i,{i,d:step,parent:x.i});layer.push(i);more=true
          if(marked.size>=cap)break
        }
      }
    }
    const pairs=new Map()
    for(const i of marked.keys())adjacent(i,(j,rel,out)=>{
      if(!out||!marked.has(j)||j===i)return
      const k=i+'>'+j
      if(!pairs.has(k))pairs.set(k,{a:i,b:j,rel,count:0})
      pairs.get(k).count++
    })
    lines=[...pairs.values()]
    const children=new Map()
    for(const v of marked.values()){
      if(!children.has(v.parent))children.set(v.parent,[])
      children.get(v.parent).push(v)
    }
    const spiral=(v,lo,hi)=>{
      const row=children.get(v.i)||[]
      let a=lo
      for(const ch of row){
        const b=a+(hi-lo)/row.length, mid=(a+b)/2
        ch.x=v.x+Math.cos(mid)*(v.d?83:175);ch.y=v.y+Math.sin(mid)*(v.d?83:175)
        spiral(ch,mid-1.25,mid+1.25);a=b
      }
    }
    marked.get(root).x=marked.get(root).y=0
    spiral(marked.get(root),-2.6,Math.PI*2-2.6)
    vertices=[...marked.values()].map(v=>({...v,k:tag(v.i),r:v.d===0?13:v.d===1?7.5:4.7,text:name(v.i)}))
  }
  function overview(){
    lines=[];vertices=[]
    const serial=domains.map(()=>0)
    K.forEach((kind,k)=>{
      const d=domains[domain[k]],j=serial[domain[k]]++,a=j*2.39996
      const x=d[2]+38*Math.sqrt(j)*Math.cos(a),y=d[3]+38*Math.sqrt(j)*Math.sin(a)
      vertices.push({i:k,k,x,y,ax:d[2],ay:d[3],text:label(kind),r:5+3.3*Math.log10(types[k].length+1)})
      counts[k].forEach((count,b)=>{if(k!==b)lines.push({a:k,b,count})})
    })
  }
  function pathTo(start,end){
    if(start===end)return
    const parent=new Int32Array(N.length).fill(-1),via=new Int32Array(N.length)
    const queue=[start];parent[start]=start
    for(let x=0;x<queue.length&&parent[end]<0;x++){
      const u=queue[x]
      adjacent(u,(v,rel,out,e)=>{if(parent[v]===-1){parent[v]=u;via[v]=e;queue.push(v)}})
    }
    target=null
    if(parent[end]<0){sidebar();$('status').textContent='Между этими узлами нет пути в снимке.';return}
    const nodes=[end],edges=[]
    for(let k=end;k!==start;k=parent[k]){
      const e=via[k];edges.push({a:E[e],b:E[e+1],rel:R[E[e+2]],count:1});nodes.push(parent[k])
    }
    remember();root=start;selected=end;route={nodes:nodes.reverse(),edges:edges.reverse()}
    hidden.clear();render()
  }
  function chain(){
    lines=route.edges
    const cols=Math.max(2,Math.round(Math.sqrt(route.nodes.length*1.7)))
    vertices=route.nodes.map((i,j)=>{
      const row=Math.floor(j/cols),col=row%2?cols-1-j%cols:j%cols
      return {i,k:tag(i),x:col*205,y:row*122,r:10,text:name(i)}
    })
  }
  function layout(){
    const dict=new Map(vertices.map(v=>[v.i,v]))
    for(const l of lines){l.u=dict.get(l.a);l.v=dict.get(l.b)}
    if(route)return
    const global=root===null
    for(const v of vertices){v.dx=v.dy=0}
    for(let step=0;step<125;step++){
      const cool=1-step/130
      for(let i=0;i<vertices.length;i++){
        const a=vertices[i]
        for(let j=0;j<i;j++){
          const b=vertices[j],x=a.x-b.x||.002,y=a.y-b.y||.001
          const d2=x*x+y*y,d=Math.sqrt(d2)
          const force=(global?680:390)/(d2+32)+Math.max(0,a.r+b.r+(global?27:16)-d)*.23
          const px=x/d*force,py=y/d*force
          a.dx+=px;a.dy+=py;b.dx-=px;b.dy-=py
        }
      }
      for(const {u,v} of lines){
        const x=u.x-v.x,y=u.y-v.y,d=Math.hypot(x,y)||1
        const f=global?.0028:(d-(u.d===0||v.d===0?157:82))*.038/d
        u.dx-=x*f;u.dy-=y*f;v.dx+=x*f;v.dy+=y*f
      }
      for(const v of vertices){
        if(!global&&v.i===root)continue
        const pull=global?.05:.004
        v.dx=(v.dx+((v.ax||0)-v.x)*pull)*.69
        v.dy=(v.dy+((v.ay||0)-v.y)*pull)*.69
        v.x+=Math.max(-15,Math.min(15,v.dx))*cool
        v.y+=Math.max(-15,Math.min(15,v.dy))*cool
      }
    }
  }
  function fit(){
    const axis=k=>vertices.map(v=>v[k]),x=axis('x'),y=axis('y')
    const X=Math.max(...x),Y=Math.max(...y),left=Math.min(...x),top=Math.min(...y)
    scale=Math.min(1.6,(width-(width<550?62:136))/Math.max(5,X-left),(height-185)/Math.max(5,Y-top))
    scale=Math.max(.08,scale);tx=(width-(X+left)*scale)/2;ty=(height-(Y+top)*scale)/2
    paint()
  }
  function zoom(f,x=width/2,y=height/2){
    const s=Math.max(.05,Math.min(9,scale*f))/scale
    tx=x-(x-tx)*s;ty=y-(y-ty)*s;scale*=s;paint()
  }
  function resize(){
    width=canvas.clientWidth;height=canvas.clientHeight
    const density=Math.min(2,window.devicePixelRatio||1)
    canvas.width=width*density;canvas.height=height*density;ctx.setTransform(density,0,0,density,0,0)
    fit()
  }
  const visible=v=>!hidden.has(domain[v.k])||v.i===selected||v.i===root
  function paint(){if(!frame)frame=requestAnimationFrame(draw)}
  function draw(){
    frame=0;ctx.clearRect(0,0,width,height)
    const global=root===null,lit=hover?.i??selected
    const highlight=lit!==null&&!route&&(global||lit!==root||hover)
    const direct=new Set([lit])
    for(const v of vertices){
      v.hit=null;v.px=v.x*scale+tx;v.py=v.y*scale+ty;v.size=Math.max(2.6,Math.min(29,v.r*Math.pow(scale,scale<.64?.8:.44)))
    }
    for(const l of lines){
      const {u,v}=l
      if(!visible(u)||!visible(v))continue
      const hot=l.a===lit||l.b===lit
      if(hot){direct.add(l.a);direct.add(l.b)}
      const x=v.px-u.px,y=v.py-u.py,d=Math.hypot(x,y)
      if(d<1)continue
      const w=global?Math.log10(1+l.count):Math.log2(1+l.count)
      ctx.globalAlpha=route?.86:hot?.72:highlight?.055:global?.16+.08*w:.41
      ctx.lineWidth=route?2:hot?1.6:global?.53+w*.32:.75+w*.13
      ctx.strokeStyle=ctx.fillStyle=hot||route?color(v.k):global&&domain[u.k]===domain[v.k]?color(v.k):'#8da4c4'
      ctx.beginPath();ctx.moveTo(u.px,u.py);ctx.lineTo(v.px,v.py);ctx.stroke()
      if(!global&&(route||hot||scale>1.3)&&d>u.size+v.size+11){
        const a=Math.atan2(y,x),t=d-v.size-3
        ctx.save();ctx.translate(u.px+x*t/d,u.py+y*t/d);ctx.rotate(a)
        ctx.beginPath();ctx.moveTo(0,0);ctx.lineTo(-6,-3.3);ctx.lineTo(-6,3.3);ctx.closePath();ctx.fill();ctx.restore()
      }
    }
    const shown=vertices.filter(v=>visible(v)&&v.px>=0&&v.px<=width&&v.py>=0&&v.py<=height)
    for(const v of shown){
      const c=color(v.k),x=v.px,y=v.py,r=v.size,hot=v.i===lit||v.i===selected
      ctx.globalAlpha=highlight&&!direct.has(v.i)?.28:1
      if(hot||v.i===root||global){
        const g=ctx.createRadialGradient(x,y,0,x,y,r*3.1)
        g.addColorStop(0,c+(hot?'80':'44'));g.addColorStop(1,c+'00')
        ctx.fillStyle=g;ctx.fillRect(x-3.1*r,y-3.1*r,6.2*r,6.2*r)
      }
      ctx.fillStyle=c;ctx.beginPath();ctx.arc(x,y,r,0,2*Math.PI);ctx.fill()
      if(hot||v.i===root){
        ctx.strokeStyle=hot?'#fff':c;ctx.lineWidth=1.5;ctx.beginPath();ctx.arc(x,y,r+4.4,0,Math.PI*2);ctx.stroke()
      }
    }
    const used=shown.map(v=>[v.px-v.size-2,v.py-v.size-2,v.px+v.size+2,v.py+v.size+2])
    used.push([0,0,Math.min(width,365),77],[width-61,height-213,width,height-62],[0,height-$('legend').offsetHeight-18,width,height])
    const score=v=>(v.i===lit?5000:0)+(v.i===root?4000:0)+(direct.has(v.i)?500:0)+v.r*10-(v.text.length*.3)
    for(const v of shown.sort((a,b)=>score(b)-score(a))){
      if(highlight&&!direct.has(v.i)&&scale<1.6)continue
      const focus=v.i===lit||v.i===root
      ctx.font=(focus?'650 15px':v.r>10?'550 13px':'450 12px')+' "Segoe UI", system-ui, sans-serif'
      const text=v.text.length>(scale>1.45?38:24)?v.text.slice(0,scale>1.45?36:22)+'…':v.text
      const w=ctx.measureText(text).width+8,h=20,x=v.px,y=v.py,m=v.size+(focus?9:5)
      const candidates=[[x-w/2,y+m],[x-w/2,y-m-h],[x+m,y-h/2],[x-m-w,y-h/2]]
      const spot=candidates.find(([a,b])=>a>=1&&a+w<width&&b>=1&&b+h<height&&!used.some(([l,t,r,d])=>a<r&&a+w>l&&b<d&&b+h>t))
      if(!spot)continue
      const [l,t]=spot;used.push([l-3,t-1,l+w+3,t+h+1])
      ctx.globalAlpha=1;ctx.textBaseline='middle'
      ctx.fillStyle='#0c111acd';ctx.fillRect(l,t,w,h)
      ctx.fillStyle=focus?color(v.k):'#dbe3f1';ctx.fillText(text,l+4,t+h/2)
      v.hit=[l,t,l+w,t+h]
    }

    ctx.globalAlpha=1
  }

  function drawList(){
    const term=$('filter').value.toLowerCase().trim()
    const rows=term?list.filter(row=>row.search.includes(term)):list
    const code=rows.slice(0,limit).map(r=>r.html).join('')
    $('list').innerHTML=code+(rows.length>limit?`<button id="more">Ещё · ${num(rows.length-limit)}</button>`:rows.length?'':'<p>Совпадений нет.</p>')
    if($('more'))$('more').onclick=()=>{limit+=80;drawList()}
  }
  function item(i,desc=null,action="focus"){
    return `<button type="button" class="item" data-${action}="${i}" title="${esc(N[i][0])}">${dot(tag(i))}
      <span>${esc(name(i))}<small>${esc(desc??typeName(i))}</small></span><em>${num(degree(i))}</em></button>`
  }
  function sidebar(){
    const global=root===null,s=selected
    let buttons='',heading=''
    $('filter').value='';limit=45;list=[]
    $('section').textContent=global?'Весь граф · по типам':route?'Кратчайший путь':typeName(s)
    $('section').style.color=s===null?'':color(global?s:tag(s))
    $('title').textContent=global?(s===null?'Карта связей':label(K[s])):name(s)
    if(global){
      if(s===null){
        $('description').innerHTML=`<p>${num(N.length)} узлов · ${num(E.length/3)} связей</p>
        <p>Один круг объединяет записи одного типа. Чем больше круг, тем больше записей. Толщина линии отражает число связей между типами.</p>`
        heading='Типы узлов · '+K.length
        K.map((_,k)=>k).sort((a,b)=>types[b].length-types[a].length).forEach(k=>list.push({
          search:(label(K[k])+' '+K[k]).toLowerCase(),
          html:`<button class="item" data-kind="${k}">${dot(k)}<span>${esc(label(K[k]))}</span><em>${num(types[k].length)}</em></button>`}))
      }else{
        $('description').textContent=num(types[s].length)+' записей этого типа. Выбери запись, чтобы посмотреть её соседей.'
        buttons='<button data-all>К списку типов</button>'
        heading='Записи · '+num(types[s].length)
        // List rows are generated lazily for kinds with tens of thousands of nodes.
        list=types[s].map(i=>({search:(name(i)+' '+N[i][0]).toLowerCase(),get html(){return item(i,N[i][0])}}))
      }
    }else{
      const outgoing=[],incoming=[]
      adjacent(s,(i,rel,out)=>{
        const desc=(out?'→ ':'← ')+label(rel)+' · '+typeName(i)
        ;(out?outgoing:incoming).push({i,rel,desc})
      })
      $('description').innerHTML=`<code>${esc(N[s][0])}</code><p>Исходящих · ${num(outgoing.length)}　Входящих · ${num(incoming.length)}</p>`
      if(external)buttons=`<a href="/#graph/${data.sid}/${encodeURIComponent(N[s][0])}">Карточка ↗</a>`
      if(s!==root||route)buttons=`<button data-focus="${s}">В центр</button>`+buttons
      buttons+=`<button id="pathStart">${target===null?'Найти путь':'Отменить путь'}</button>`
      if(route){
        heading=`Переходов в пути · ${route.edges.length}`
        $('description').insertAdjacentHTML('beforeend','<p>Путь допускает оба направления. Стрелка показывает направление исходной связи.</p>')
        route.nodes.forEach((v,j)=>{
          const e=route.edges[j-1]
          list.push({search:'',html:(e?`<div class="step">${e.a===v?'↑':'↓'} ${esc(label(e.rel))}</div>`:'')+item(v,typeName(v),'pick')})
        })
      }else{
        const all=[...outgoing,...incoming].sort((a,b)=>(rank[a.rel]||40)-(rank[b.rel]||40))
        heading='Все связи · '+num(all.length)
        list=all.map(({i,rel,desc})=>({search:(desc+' '+name(i)+' '+N[i][0]+' '+rel).toLowerCase(),
          get html(){return item(i,desc)}}))
      }
    }
    if(!route&&s===null)buttons=quick.slice(0,5).map(i=>`<button data-focus="${i}">${esc(name(i))}</button>`).join('')
    $('actions').innerHTML=buttons
    $('listTitle').textContent=heading;$('filterRow').hidden=!!route
    $('list').scrollTop=0;drawList()
    $('query').placeholder=target===null?'Найти узел по имени или ID':'Куда из '+name(target)+'?'
    if($('pathStart'))$('pathStart').onclick=()=>{
      target=target===null?selected:null;sidebar()
      if(target!==null){$('query').value='';$('query').focus();search()}
    }
  }
  function render(){
    hover=null;$('tip').hidden=true
    $('back').disabled=!stack.length
    $('depth').hidden=!!route||root===null
    $('overview').setAttribute('aria-pressed',String(root===null))
    document.querySelectorAll('[data-level]').forEach(b=>b.setAttribute('aria-pressed',String(+b.dataset.level===level)))
    if(route)chain()
    else if(root===null)overview()
    else network()
    layout()
    const present=new Set(vertices.map(v=>domain[v.k]))
    $('legend').innerHTML=route?'':domains.map(([title,c],i)=>present.has(i)?
      `<button data-domain="${i}" aria-pressed="true"><i class="dot" style="--c:${c}"></i>${title}</button>`:'').join('')
    const summary=route?'Поиск в обоих направлениях':root===null?K.length+' типов · выбери круг для просмотра записей':
      'В центре · '+name(root).slice(0,36)+'　/　узлов на карте · '+vertices.length+(vertices.length===190?' (лимит)':'')
    $('status').textContent=summary
    sidebar();fit()
  }
  function choose(i){
    if(target!==null&&i!==target)pathTo(target,i)
    else focus(i)
    $('results').hidden=true;$('query').value='';$('query').blur()
  }
  function pick(i){
    if(root===null)selectType(i)
    else if(target!==null&&i!==target)pathTo(target,i)
    else{selected=i;sidebar();paint()}
  }
  function search(){
    const q=$('query').value.trim().toLowerCase()
    const k=Number($('type').value)
    let rows=[]
    if(!q&&k<0)searchResults=quick
    else{
      for(let j=0;j<(k<0?N.length:types[k].length);j++){
        const i=k<0?j:types[k][j]
        const t=name(i).toLowerCase(),id=N[i][0].toLowerCase()
        if(q&&!t.includes(q)&&!id.includes(q))continue
        const score=(id===q?0:t===q?1:t.startsWith(q)?2:t.includes(q)?3:4)*100+
         (['skill','class','ascendancy','base','gem','passive'].includes(K[tag(i)])?0:10)+(id.endsWith('player')?0:1)
        rows.push({i,score})
        if(!q&&rows.length===50)break
      }
      searchResults=rows.sort((a,b)=>a.score-b.score).slice(0,50).map(r=>r.i)
    }
    $('matches').innerHTML=(!q&&k<0?'<p>Быстрый переход</p>':rows.length>=50?'<p>Первые 50 результатов. Уточни запрос или тип.</p>':'')+
      (searchResults.map(i=>item(i,typeName(i)+' · '+N[i][0])).join('')||'<p>Совпадений нет</p>')
    $('matches').scrollTop=0;$('results').hidden=false
  }
  $('version').innerHTML=`<b>PoE 2 · ${esc(data.patch)} · ${esc(data.pob)}</b>${num(N.length)} узлов · ${num(E.length/3)} связей`
  $('type').innerHTML='<option value="-1">Все типы</option>'+K.map((_,k)=>k).sort((a,b)=>label(K[a]).localeCompare(label(K[b]),'ru'))
    .map(k=>`<option value="${k}">${esc(label(K[k]))} · ${num(types[k].length)}</option>`).join('')
  $('type').onchange=search;$('query').onfocus=search;$('query').oninput=search
  $('query').onkeydown=e=>{
    if(e.key==='Enter'&&searchResults.length){e.preventDefault();choose(searchResults[0])}
    if(e.key==='ArrowDown'){$('matches').querySelector('button')?.focus();e.preventDefault()}
  }
  $('filter').oninput=()=>{limit=45;drawList()}
  $('back').onclick=()=>{
    if(!stack.length)return
    ;({root,level,selected,route}=stack.pop());target=null;hidden.clear();render()
  }
  $('overview').onclick=()=>focus(null)
  $('fit').onclick=fit;$('plus').onclick=()=>zoom(1.32);$('minus').onclick=()=>zoom(1/1.32)
  document.addEventListener('keydown',e=>{
    if(e.key==='Escape'){$('results').hidden=true;$('query').blur();target=null;sidebar();return}
    if(['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName))return
    if(e.key==='/'){e.preventDefault();$('query').focus()}
    if(e.key==='+'||e.key==='=')zoom(1.3)
    if(e.key==='-')zoom(1/1.3)
  })
  document.addEventListener('pointerdown',e=>{if(!e.target.closest('.lookup'))$('results').hidden=true})
  document.addEventListener('click',e=>{
    const b=e.target.closest('button')
    if(!b)return
    const d=b.dataset
    if('kind' in d)selectType(+d.kind)
    if('all' in d)selectType(null)
    if('pick' in d)pick(+d.pick)
    if('focus' in d)choose(+d.focus)
    if('level' in d&&level!==+d.level){remember();level=+d.level;selected=root;hidden.clear();render()}
    if('domain' in d){
      const i=+d.domain
      if(hidden.has(i))hidden.delete(i);else hidden.add(i)
      b.setAttribute('aria-pressed',String(!hidden.has(i)));paint()
    }
  })
  function hit(x,y){
    return vertices.find(v=>visible(v)&&Math.hypot(x-v.px,y-v.py)<=v.size+5)||
      vertices.find(v=>visible(v)&&v.hit&&v.hit[0]<=x&&x<v.hit[2]&&v.hit[1]<=y&&y<v.hit[3])
  }
  const pos=e=>{const b=canvas.getBoundingClientRect();return [e.clientX-b.left,e.clientY-b.top]}
  let grab=null,previousTap=null,previousTime=0
  canvas.onpointerdown=e=>{
    if(!e.isPrimary||e.button!==0)return
    const [x,y]=pos(e)
    canvas.setPointerCapture(e.pointerId)
    grab={x,y,v:hit(x,y),moved:false};$('tip').hidden=true;canvas.style.cursor='grabbing'
  }
  canvas.onpointermove=e=>{
    if(!e.isPrimary)return
    const [x,y]=pos(e)
    if(grab){
      const {x:ox,y:oy,v}=grab,dx=x-ox,dy=y-oy
      if(!grab.moved&&Math.hypot(dx,dy)<4)return
      grab.moved=true
      if(v){v.x+=dx/scale;v.y+=dy/scale}
      else{tx+=dx;ty+=dy}
      grab.x=x;grab.y=y;paint();return
    }
    const v=hit(x,y)
    if(v===hover)return
    hover=v;canvas.style.cursor=v?'pointer':'grab'
    const tip=$('tip');tip.hidden=!v
    if(v){
      tip.innerHTML=esc(v.text)+`<small>${root===null?num(types[v.k].length)+' записей':esc(typeName(v.i))+' · связей '+num(degree(v.i))}</small>`
      tip.style.left=Math.max(6,Math.min(x+15,width-tip.offsetWidth-7))+'px'
      tip.style.top=Math.max(6,y-tip.offsetHeight-14)+'px'
    }
    paint()
  }
  canvas.onpointerup=e=>{
    if(!e.isPrimary||!grab)return
    const {v,moved}=grab;grab=null;hover=null;$('tip').hidden=true;canvas.style.cursor='grab'
    if(!moved&&v){
      const now=performance.now()
      if(previousTap===v&&now-previousTime<400&&root!==null)focus(v.i)
      else pick(v.i)
      previousTap=v;previousTime=now
    }
    paint()
  }
  canvas.onpointerleave=()=>{hover=null;$('tip').hidden=true;paint()}
  canvas.onpointercancel=()=>{grab=null;canvas.onpointerleave()}
  canvas.addEventListener('wheel',e=>{e.preventDefault();hover=null;$('tip').hidden=true;zoom(Math.exp(-Math.max(-180,Math.min(180,e.deltaY))*.0024),...pos(e))},{passive:false})
  new ResizeObserver(resize).observe(canvas)
  resize()
  const dest=byId.get(new URLSearchParams(location.hash.slice(1)).get('id'))
  focus(dest??null,false)
})().catch(err=>{document.getElementById('status').textContent='Ошибка загрузки карты · '+err.message})
