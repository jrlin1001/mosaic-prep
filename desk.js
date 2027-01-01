// Camera positions and saved QC locations are always native IF pixels.
;(() => {
  const stage = $('stage'), frame = $('frame'), mini = $('miniMap')
  const clamp = (x,a,b) => Math.max(a,Math.min(x,b))
  const tabs = [...document.querySelectorAll('[data-rail]')]
  const sections = tabs.map(b=>b.dataset.rail)
  let pane='channels', view='if', split=.5, previous=null, target=null, drag=null
  let camera, colors=[], gains=[], groups=[], refresh, ready=false
  let inFlight=false, queued=null, seq=0
  const hasPair=()=>!!v?.pairs?.length
  const pct=n=>Math.round(n*100)+'%'
  const brightness=()=> {
    txt('brightPct',pct(+$('gain').value))
    $('photo').style.filter='brightness('+$('gain').value+')'
    $('comparisonPhoto').style.filter=view==='cycle'?$('photo').style.filter:''
  }
  function shell(active){
    for(const id of ['name','namePipe','projectNav','side','desk'])show(id,active)
    show('landing',!active)
    $('assemble').open=false
    show('err',false)
  }
  window.returnToSlide=()=>{if(v){shell(true);layout()}}
  $('goImport').onclick=()=>ImportDesk.open()
  $('goBatch').onclick=()=>$('batchOpen').click()
  document.addEventListener('click',e=>{
    if(!e.target.closest('#assemble summary'))$('assemble').open=false
  })
  document.addEventListener('keydown',e=>{if(e.key==='Escape')$('assemble').open=false})
  function rail(k){
    pane=k
    for(const b of tabs){
      const on=b.dataset.rail===k
      b.setAttribute('aria-pressed',on)
      show(b.dataset.rail+'Pane',on)
    }
    const next=sections[(sections.indexOf(k)+1)%sections.length]
    txt('advance',({channels:'Back to channels',review:'Review slide',measure:'Measure cells',share:'Preview handoff'})[next]+'  →')
    if(k==='review')QCDesk.open()
    if(k==='share')handoff()
  }
  tabs.forEach(b=>b.onclick=()=>rail(b.dataset.rail))
  $('advance').onclick=()=>rail(sections[(sections.indexOf(pane)+1)%sections.length])
  $('jumpShare').onclick=()=>rail('share')
  $('goMeasure').onclick=()=>rail('measure')
  $('measureData').onclick=()=>publish(true)

  async function handoff(){
    const folder=v.folder, a=v.adaptive
    txt('shareChannels','Selected IF group · '+selected.map(i=>v.names[i]).join('  ·  '))
    show('goMeasure',!v.cells?.table)
    txt('handoffInfo',v.cells?.table?v.cells.count.toLocaleString()+' objects · '+v.names.length+
      ' markers. Review an editable copy with the native mask.':'Quantify the slide to create a linked Mosaic Data review.')
    txt('impactSummary',a?.review_table?'QC-adjusted copy · '+a.blanked_values.toLocaleString()+' blank values across '+a.cycles.length+
      ' checked cycle'+(a.cycles.length===1?'':'s')+'. Original values stay intact.':
      v.cells?.table?'Measured values · no current adaptive QC table.':'')
    txt('decisionCount','Reading project history…')
    try{
      const {events}=await api('deskReview',{folder,journalOnly:true})
      if(folder!==v.folder)return
      const last=[...new Map(events.map(r=>[r.key,r.status])).values()]
      txt('decisionCount',last.filter(s=>s==='accepted').length+' accepted · '+last.filter(s=>s==='revisit').length+
        ' to revisit · '+events.length+(events.length===1?' saved decision':' saved decisions'))
    }catch(e){if(folder===v.folder)txt('decisionCount',e.message)}
  }

  // A channel's style is independent of selection order and output measurements.
  function defaults(){
    const order=[...new Set([...defaultCh,...v.names.map((_,i)=>i)])]
    const palette=[...state.palette,'48bdff','ff9755','ff7acc','d5f680','b9d2ff','64e1ef']
    colors=v.names.map((_,i)=>palette[order.indexOf(i)%palette.length])
    gains=v.names.map(()=>1)
    selected=[...new Set(defaultCh)]
    $('search').value='';$('groupPick').value=''
    $('lockView').checked=true
    $('gain').value=1
    brightness()
  }
  function style(){
    return {channels:[...selected],colors:selected.map(i=>colors[i]),gains:selected.map(i=>gains[i]),lock:$('lockView').checked}
  }
  function legend(){
    $('keybar').replaceChildren(...selected.map(i=>{
      const dot=el('i'), item=el('span')
      dot.style.background='#'+colors[i]
      item.append(dot,document.createTextNode(v.names[i]))
      return item
    }))
  }
  function channels(focus){
    const list=$('list'),scroll=list.scrollTop, filter=$('search').value.trim().toLowerCase()
    let prev=0
    list.replaceChildren()
    txt('count',selected.length+' / '+v.names.length)
    v.names.forEach((n,i)=>{
      if(!n.toLowerCase().includes(filter))return
      if(prev!==v.cycles[i]){
        prev=v.cycles[i]
        list.append(el('h3',(v.kinds[prev-1]==='stitched'?'Stitched ':'Cycle ')+String(prev).padStart(2,'0')))
      }
      const on=selected.includes(i), row=el('div'), btn=el('button'), name=el('span',n), dot=el('i')
      row.className='plane'+(on?' on':'')
      row.style.setProperty('--tint','#'+colors[i])
      btn.id='marker'+i;btn.className='item'+(on?' active':'')
      btn.setAttribute('aria-pressed',on);btn.title=n
      name.className='grow clip';btn.append(dot,name);row.append(btn)
      btn.onclick=()=>{
        if(on&&selected.length===1)return fail(Error('Keep at least one marker visible.'))
        if(!on&&selected.length>=4)return fail(Error('Turn off a marker before adding a fifth.'))
        if(on)selected.splice(selected.indexOf(i),1)
        else selected.push(i)
        $('groupPick').value=''
        channels(i)
        if(view==='cycle')changeView('if')
        else draw()
      }
      if(on){
        const gain=el('input'), val=el('output',pct(gains[i])), color=el('input')
        Object.assign(gain,{type:'range',min:10,max:300,step:5,value:Math.round(gains[i]*100),className:'gainSlider',id:'gain'+i})
        gain.setAttribute('aria-label',n+' gain')
        gain.oninput=()=>{
          gains[i]=gain.value/100;val.value=pct(gains[i]);$('groupPick').value=''
          if(view==='cycle')changeView('if')
          else soon()
        }
        Object.assign(color,{type:'color',value:'#'+colors[i],className:'tint',title:'Change '+n+' color'})
        color.setAttribute('aria-label',color.title)
        color.oninput=()=>{
          colors[i]=color.value.slice(1);row.style.setProperty('--tint',color.value)
          $('groupPick').value=''
          if(view==='cycle')changeView('if')
          else soon()
        }
        row.append(gain,val,color)
      }
      list.append(row)
    })
    if(!list.children.length)list.append(el('small','No matching markers. Try a shorter name.'))
    list.scrollTop=scroll
    if(focus!=null)$('marker'+focus)?.focus({preventScroll:true})
  }
  $('search').oninput=()=>channels()
  $('reset').onclick=()=>{defaults();channels();changeView('if')}
  $('gain').oninput=brightness
  $('lockView').onchange=()=>{$('groupPick').value='';draw()}
  $('localContrast').onclick=()=>{
    $('lockView').checked=!$('lockView').checked
    $('lockView').onchange()
  }
  function menu(presets,name=''){
    groups=presets
    $('groupPick').replaceChildren(new Option('Channel groups',''),...groups.map(g=>new Option(g.name,g.name)))
    $('groupPick').value=name
  }
  $('groupPick').onchange=()=>{
    const g=groups.find(a=>a.name===$('groupPick').value)
    if(!g)return
    selected=g.channels.slice()
    selected.forEach((i,j)=>{colors[i]=g.colors[j];gains[i]=g.gains[j]})
    $('lockView').checked=g.lock;$('search').value=''
    channels();changeView('if')
  }
  const editGroup=()=>{
    const exists=groups.some(g=>g.name===$('groupName').value.trim())
    txt('groupCommit',exists?'Replace group':'Save')
    txt('groupMessage',exists?'A group with this name already exists.':'')
    show('groupDelete',exists)
  }
  $('groupSave').onclick=()=>{
    $('groupName').value=$('groupPick').value;editGroup()
    $('groupDialog').showModal();$('groupName').select()
  }
  $('groupCancel').onclick=()=>$('groupDialog').close()
  $('groupName').oninput=editGroup
  async function writeGroup(remove){
    const name=$('groupName').value.trim()
    if(remove&&!confirm('Remove the saved group “'+name+'”?'))return
    try{
      const r=await api('deskPresets',{folder:v.folder,...style(),name,remove})
      menu(r.presets,remove?'':name);$('groupDialog').close()
    }catch(e){txt('groupMessage',e.message)}
  }
  $('groupForm').onsubmit=e=>{e.preventDefault();writeGroup(false)}
  $('groupDelete').onclick=()=>writeGroup(true)

  // Keep both sides in a single physical coordinate system, including the
  // immediate low-resolution preview while a new native crop is in flight.
  function dimensions(){
    const w=stage.clientWidth,h=stage.clientHeight
    const fit=Math.min(w/v.w,h/v.h), s=fit*camera.z
    return {w,h,fit,s}
  }
  function placement(){
    const {w,h,s}=dimensions()
    const cw=Math.min(v.w,w/s),ch=Math.min(v.h,h/s)
    camera.x=clamp(camera.x,cw/2,v.w-cw/2)
    camera.y=clamp(camera.y,ch/2,v.h-ch/2)
    const x=Math.max(0,Math.floor(camera.x-cw/2)),y=Math.max(0,Math.floor(camera.y-ch/2))
    point=camera.z===1?null:[Math.floor(camera.x),Math.floor(camera.y)]
    return [x,y,Math.min(v.w,Math.ceil(camera.x+cw/2))-x,Math.min(v.h,Math.ceil(camera.y+ch/2))-y]
  }
  function layout(){
    if(!v||!camera||!stage.clientWidth||!stage.clientHeight)return
    const {w,h,s}=dimensions(),[x,y,cw,ch]=placement()
    if(rect){
      const ax=w/2+(rect[0]-camera.x)*s,ay=h/2+(rect[1]-camera.y)*s
      Object.assign(frame.style,{width:rect[2]*s+'px',height:rect[3]*s+'px',transform:'translate('+ax+'px,'+ay+'px)'})
      $('comparisonPhoto').style.clipPath='inset(0 0 0 '+clamp((split*w-ax)/(s*rect[2]),0,1)*100+'%)'
    }
    $('divider').style.left=split*100+'%'
    $('divider').setAttribute('aria-valuenow',Math.round(split*100))
    const len=[10000,5000,2000,1000,500,200,100,50,20,10,5,2,1,.5,.2,.1].find(k=>k*s/v.pixel<=120)
    show('ruler',!!len&&!!rect)
    if(len){
      $('ruler').firstChild.textContent=len>=1000?(len/1000)+' mm':len+' µm'
      $('ruler').lastChild.style.width=len*s/v.pixel+'px'
    }
    txt('zoomPct',pct(camera.z))
    $('zoomOut').disabled=camera.z<=1
    $('zoomIn').disabled=camera.z>=maxZoom()
    show('miniMap',camera.z>1.01&&!!mini.firstChild.getAttribute('src'))
    Object.assign(mini.lastChild.style,{left:100*x/v.w+'%',top:100*y/v.h+'%',width:100*cw/v.w+'%',height:100*ch/v.h+'%'})
    show('focusRing',!!target)
    if(target)Object.assign($('focusRing').style,{left:w/2+(target[0]-camera.x)*s+'px',top:h/2+(target[1]-camera.y)*s+'px'})
  }
  const maxZoom=()=>Math.max(8,Math.max(v.w,v.h)/96)
  const same=(a,b)=>a&&b&&a.every((n,i)=>n===b[i])
  function soon(){
    ++seq;clearTimeout(refresh)
    refresh=setTimeout(draw,135)
  }
  function zoom(z,dx=0,dy=0){
    const {s}=dimensions()
    camera.z=clamp(z,1,maxZoom())
    const delta=1/s-1/dimensions().s
    camera.x+=dx*delta;camera.y+=dy*delta
    layout();soon()
  }
  function jump(x,y){
    const {fit,w,h}=dimensions()
    target=[x,y]
    camera={x,y,z:clamp(Math.min(w,h)/512/fit,1.75,maxZoom())}
    layout()
  }
  function fit(){
    target=null;split=.5;camera={x:v.w/2,y:v.h/2,z:1}
    layout();draw()
  }
  $('zoomIn').onclick=()=>zoom(camera.z*1.5)
  $('zoomOut').onclick=()=>zoom(camera.z/1.5)
  $('fit').onclick=fit
  $('grid').onclick=()=>{grid=!grid;drawMap()}
  $('raw').onclick=()=>{raw=!raw;draw()}
  mini.onclick=e=>{
    const b=mini.getBoundingClientRect()
    camera.x=v.w*(e.clientX-b.left)/b.width;camera.y=v.h*(e.clientY-b.top)/b.height
    target=null;layout();draw()
  }
  stage.onwheel=e=>{
    if(e.target.closest('select, #miniMap'))return
    e.preventDefault()
    const b=stage.getBoundingClientRect()
    zoom(camera.z*Math.exp(-e.deltaY*(e.deltaMode ? .04 : .0019)),e.clientX-b.left-b.width/2,e.clientY-b.top-b.height/2)
  }
  stage.onpointerdown=e=>{
    if(e.button!==0||!rect||e.target.closest('#cycleControls,#miniMap,#pairControls'))return
    const divider=$('divider').contains(e.target)
    drag={id:e.pointerId,x:e.clientX,y:e.clientY,start:{...camera},divider,moved:false}
    stage.setPointerCapture(e.pointerId)
    stage.classList.toggle('dragging',!divider)
  }
  stage.onpointermove=e=>{
    if(!drag||drag.id!==e.pointerId)return
    if(drag.divider)split=clamp((e.clientX-stage.getBoundingClientRect().left)/stage.clientWidth,.025,.975)
    else{
      const dx=e.clientX-drag.x,dy=e.clientY-drag.y
      if(Math.abs(dx)+Math.abs(dy)<4&&!drag.moved)return
      const {s}=dimensions()
      camera.x=drag.start.x-dx/s;camera.y=drag.start.y-dy/s
      drag.moved=true
    }
    layout()
  }
  stage.onpointerup=e=>{
    if(!drag||drag.id!==e.pointerId)return
    if(!drag.divider){
      if(!drag.moved){
        const b=stage.getBoundingClientRect(),{s}=dimensions()
        const x=camera.x+(e.clientX-b.left-b.width/2)/s,y=camera.y+(e.clientY-b.top-b.height/2)/s
        if(x>=0&&x<v.w&&y>=0&&y<v.h){
          if(camera.z===1)jump(x,y)
          else{target=[x,y];camera.x=x;camera.y=y}
        }
      }
      layout();draw()
    }
  }
  stage.onlostpointercapture=()=>{drag=null;stage.classList.remove('dragging')}
  stage.onkeydown=e=>{
    if(e.target.closest('select, #pairControls, #cycleControls'))return
    if(e.target===$('divider')&&['ArrowLeft','ArrowRight','Home','End'].includes(e.key)){
      e.preventDefault()
      split=e.key==='Home' ? .025 : e.key==='End' ? .975 : clamp(split+(e.key==='ArrowLeft'?-.05:.05),.025,.975)
      layout();return
    }
    if(e.key==='+'||e.key==='=')zoom(camera.z*1.5)
    if(e.key==='-')zoom(camera.z/1.5)
    if(e.key.toLowerCase()==='f')fit()
  }
  new ResizeObserver(()=>{
    if(!ready||!stage.clientWidth)return
    layout()
    if(camera.z>1&&!same(placement(),rect))soon()
  }).observe(stage)

  function compareControls(){
    $('cycleMode').disabled=v.names.length<2
    $('heMode').title=hasPair()?'Compare with a saved histology fit':'Register an H&E or IHC slide first'
    $('localContrast').setAttribute('aria-pressed',!$('lockView').checked)
    $('raw').disabled=!v.can_raw
    $('raw').classList.toggle('activeBtn',raw)
    $('mask').classList.toggle('activeBtn',outlines)
    $('mask').disabled=view==='cycle'
    for(const k of ['if','cycle','he'])$(k+'Mode').setAttribute('aria-pressed',k===view)
    show('cycleControls',view==='cycle')
    show('pairControls',view==='he')
    show('keybar',view==='if')
    show('divider',view!=='if')
    show('comparisonPhoto',view!=='if')
    brightness()
  }
  const jpeg=a=>'data:image/jpeg;base64,'+a.data
  async function decode(url){const im=new Image();im.src=url;await im.decode();return im}
  async function paint(ticket){
    const box=placement(), mode=view
    const args={folder:v.folder,window:box,corrected:!raw,lock:$('lockView').checked}
    const single=id=>api('render',{...args,channels:[+$(id).value],colors:['ffffff']})
    let a,other
    if(mode==='cycle'){
      if($('leftMarker').value===$('rightMarker').value)throw Error('Select two different markers to compare.')
      const [left,right]=await Promise.all([single('leftMarker'),single('rightMarker')])
      a=left;other=jpeg(right)
    }else{
      a=await api('render',{...args,...style(),outlines})
      if(ticket!==seq)return
      if(mode==='he')other=await PairView.image(a.rect,a.scale)
    }
    if(ticket!==seq)return
    const imgs=await Promise.all([jpeg(a),other].filter(Boolean).map(decode))
    if(ticket!==seq)return
    $('photo').src=imgs[0].src
    if(other)$('comparisonPhoto').src=imgs[1].src
    if(camera.z===1&&mode==='if')mini.firstChild.src=imgs[0].src
    rect=a.rect
    drawMap();legend();layout();compareControls()
    show('frame');ready=true
    txt('coords',(a.scale===1?'Native pixels':'1 : '+a.scale)+(point?'  ·  x '+point[0]+'  y '+point[1]:'  ·  Overview'))
    txt('hint',mode!=='if'?'Drag divider to compare · Scroll to zoom':point?'Drag to pan · F to fit':'Click to inspect · Scroll to zoom')
  }
  // Coalesce rapid wheel/slider events; never put a late response on another slide.
  async function draw(){
    clearTimeout(refresh)
    const ticket=++seq
    if(!v||!stage.clientWidth)return
    show('err',false);show('wait')
    if(inFlight){
      if(queued)queued.resolve()
      return new Promise(resolve=>{queued={resolve}})
    }
    inFlight=true
    try{await paint(ticket)}
    catch(e){
      if(ticket===seq){
        show('frame',false);show('keybar',false);show('divider',false)
        fail(e)
      }
    }finally{
      inFlight=false
      if(queued){const q=queued;queued=null;draw().finally(q.resolve)}
      else show('wait',false)
    }
  }
  function changeView(k){
    if(k==='he'&&!hasPair())return $('pairOpen').click()
    if(view!==k){split=.5;show('frame',false)}
    view=k;compareControls()
    return draw()
  }
  $('cycleMode').onclick=()=>changeView('cycle')
  $('heMode').onclick=()=>changeView('he')
  $('ifMode').onclick=()=>changeView('if')
  $('leftMarker').onchange=$('rightMarker').onchange=()=>{show('frame',false);draw()}
  $('flipMarkers').onclick=()=>{
    const l=$('leftMarker'),r=$('rightMarker')
    ;[l.value,r.value]=[r.value,l.value]
    show('frame',false);draw()
  }
  function focus(x,y,reference,moving){
    $('leftMarker').value=reference;$('rightMarker').value=moving
    jump(x,y);split=.57
    raw=false;show('frame',false)
    return changeView('cycle')
  }
  function load(obj){
    const sameSlide=previous===obj.folder
    previous=obj.folder
    ++seq;ready=false
    show('frame',false);show('ruler',false)
    if(!sameSlide){
      view='if';rect=null;target=null;split=.5;raw=false;grid=false;point=null
      camera={x:v.w/2,y:v.h/2,z:1}
      mini.firstChild.removeAttribute('src')
      defaults()
      for(const id of ['leftMarker','rightMarker']){
        $(id).replaceChildren(...v.names.map((n,i)=>new Option('C'+v.cycles[i]+' · '+n,i)))
      }
      $('leftMarker').value=v.anchor
      $('rightMarker').value=v.anchors[1]??v.names.findIndex((_,i)=>i!==v.anchor)
    }
    if(view==='he'&&!hasPair())view='if'
    txt('slideStats',v.names.length+(v.names.length===1?' channel · ':' channels · ')+v.anchors.length+' cycle'+(v.anchors.length===1?'':'s'))
    $('name').title=v.title
    show('measureData',!!v.cells?.table)
    txt('methodSummary',v.cells?[v.cells.engine,v.cells.expansion?'Expansion '+v.cells.expansion+' px':''].filter(Boolean).join(' · '):'')
    PairView.load(v);QCDesk.load(v);survey()
    menu([])
    api('deskPresets',{folder:v.folder}).then(r=>{if(obj.folder===v.folder)menu(r.presets)}).catch(fail)
    channels();rail(sameSlide?pane:'channels');compareControls();layout();draw()
  }
  function survey(){
    const a=v.survey
    show('lastSurvey',!!a)
    $('lastSurvey').open=false
    if(!a)return
    const order=v.names.map((_,i)=>i).sort((i,j)=>Number(!!a.flags[j])-Number(!!a.flags[i]))
    txt('lastSurveySummary','Image QC · '+a.flags.filter(Boolean).length+' of '+v.names.length+' markers flagged')
    $('surveyLink').href=a.url
    $('surveyMarker').replaceChildren(...order.map(i=>new Option((a.flags[i]?'⚑  ':'')+v.names[i],i)))
    $('surveyMarker').onchange=()=>txt('surveyStats',a.sampled+' windows · '+(a.flags[+$('surveyMarker').value]||'No automatic flag'))
    $('surveyMarker').onchange()
  }
  $('surveyJump').onclick=()=>{
    const [x,y,w,h]=v.survey.box
    selected=[+$('surveyMarker').value];$('search').value='';$('groupPick').value=''
    raw=false;outlines=false;channels();jump(x+w/2,y+h/2);changeView('if')
  }
  window.PrepView={load,shell,draw,focus,survey,mark:(x,y)=>{jump(x,y);return changeView('if')},
    comparePair:()=>changeView('he'),refreshPair:()=>{
      compareControls()
      if(view==='he'){show('frame',false);return draw()}
    }}
})()
