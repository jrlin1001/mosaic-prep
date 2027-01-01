// Match each incoming acquisition to an earlier marker on the fixed IF canvas.
function markerOptions(id, includeDefault=false) {
  const items=v.names.map((name,i)=>new Option('Cycle '+v.cycles[i]+' · '+name,i))
  if(includeDefault)items.unshift(new Option('Default · '+v.names[v.anchor],''))
  $(id).replaceChildren(...items)
  $(id).value=includeDefault?'':String(v.anchor)
}
function setReference(tag){
  markerOptions(tag+'Ref',true)
  $(tag+'X').value=$(tag+'Y').value=''
  $(tag+'X').closest('details').open=false
  const check=$(tag==='tile'?'checkAppend':'checkStitched')
  check.checked=true
  function refresh(){
    const partial=!!(pathVal(tag+'X')||pathVal(tag+'Y'))
    const direct=v.stitched||partial||!!pathVal(tag+'Ref')
    check.disabled=partial
    if(partial)check.checked=true
    if(tag==='tile'){
      show('extra',direct)
      txt('appendPolicy',direct?'Match incoming tiles directly to the selected marker. Verify overlap and correction.':'Use the original assembly settings. Select a specific reference for a new grid.')
    }
  }
  $(tag+'Here').onclick=()=>{
    if(!rect)throw Error('Open a region on the IF slide first.')
    $(tag+'X').value=rect[0]
    $(tag+'Y').value=rect[1]
    refresh()
  }
  $(tag+'X').oninput=$(tag+'Y').oninput=$(tag+'Ref').onchange=refresh
  refresh()
}
function referenceOptions(tag){
  const opts={},ref=pathVal(tag+'Ref'),x=pathVal(tag+'X'),y=pathVal(tag+'Y')
  if(ref!=='')opts.reference_channel=Number(ref)
  if(x!==''||y!==''){
    if(x===''||y==='')throw Error('Enter both X and Y for a partial scan.')
    if(tag==='st'&&$('manualOffset').checked)throw Error('Use either an estimated origin or a known offset.')
    opts.origin_yx=[Number(y),Number(x)]
  }
  return opts
}

;(()=>{
  let inventory=[],advice=[],poll=0,scanToken=0
  const visible=page=>$('modal').open&&activePage===page
  const row=(id,title)=>{const x=el('div','');x.className='row';$(id).append(x);return x}
  function renderPlan(){
    const boxes=$('planRows')
    boxes.replaceChildren()
    const n=Number($('pinWidth').value)
    if(!Number.isInteger(n)||n<=0)return txt('planMessage','Choose a whole number of pixels.')
    const w=Math.min(v.w,n),h=Math.min(v.h,n)
    function choice(description,box,checked){
      const label=el('label',''),c=document.createElement('input')
      label.className='row'
      c.type='checkbox';c.checked=checked;c.value=JSON.stringify(box)
      label.append(c,document.createTextNode(description+' · '+box[0]+', '+box[1]+' · '+box[2]+' × '+box[3]+' px'))
      boxes.append(label)
    }
    pins.forEach(([x,y],i)=>choice('Pin '+(i+1),[Math.max(0,Math.min(v.w-w,x-Math.floor(w/2))),Math.max(0,Math.min(v.h-h,y-Math.floor(h/2))),w,h],true))
    advice.forEach(a=>choice('Cycle '+a.cycle+' · '+a.reason,a.box,false))
    txt('planMessage',boxes.childElementCount?'Choose only regions you want to revisit.':'No flagged areas or pinned crops. Select a location on the slide and use Pin crop.')
  }
  function stopWatch(){
    clearInterval(poll);poll=0;scanToken++
    $('monitor').checked=false
  }
  async function revisit(watch){
    stopWatch()
    modal('revisitPage','Adaptive cycling')
    show('regionsPane',!watch);show('incomingPane',watch)
    $('watchTab').classList.toggle('activeBtn',watch)
    $('planTab').classList.toggle('activeBtn',!watch)
    txt('planResult','')
    if(watch){inventory=[];$('inRows').replaceChildren();txt('inStatus','');return}
    markerOptions('revisitRef')
    advice=[]
    renderPlan()
    const folder=v.folder
    const items=await api('suggestions',{folder})
    if(v.folder===folder&&visible('revisitPage')){advice=items.rows;renderPlan()}
  }
  $('revisitOpen').onclick=$('planTab').onclick=()=>revisit(false)
  $('incoming').onclick=$('watchTab').onclick=()=>revisit(true)
  $('pinWidth').oninput=renderPlan
  $('savePlan').onclick=async()=>{
    const choices=Array.from($('planRows').querySelectorAll(':checked'),c=>c.value)
    const boxes=Array.from(new Set(choices),s=>JSON.parse(s))
    const markers=pathVal('newPanel').split(',').map(s=>s.trim()).filter(Boolean)
    try{
      await job('revisit',{folder:v.folder,boxes,markers,reference_channel:+$('revisitRef').value})
      const a=state.followup
      txt('planResult',a.regions+' region(s) · '+a.markers.join(', ')+'\n'+a.path)
    }finally{modal('revisitPage','Adaptive cycling')}
  }
  $('inChoose').onclick=async()=>{
    const a=await api('browse',{file:false})
    if(a.path){$('inPath').value=a.path;inventory=[];await scan()}
  }
  $('inPath').oninput=()=>{stopWatch();inventory=[];$('inRows').replaceChildren();txt('inStatus','')}
  $('modal').addEventListener('close',()=>{if(!visible('revisitPage'))stopWatch()})
  $('monitor').onchange=()=>{
    if(!$('monitor').checked)return stopWatch()
    poll=setInterval(()=>{
      if(!visible('revisitPage')||$('incomingPane').hidden)return stopWatch()
      scan().catch(e=>{stopWatch();fail(e)})
    },10000)
    return scan().catch(e=>{stopWatch();fail(e)})
  }
  $('scanCycles').onclick=()=>scan()
  async function scan(){
    const path=pathVal('inPath'),folder=v.folder,token=++scanToken
    const {rows}=await api('scanincoming',{folder,path})
    if(token!==scanToken||!visible('revisitPage')||folder!==v.folder)return
    $('inRows').replaceChildren();txt('msg','')
    for(const r of rows){
      const stable=inventory.some(b=>b.path===r.path&&b.status==='check'&&b.signature===r.signature)
      const status=r.status==='check'?(stable?'unchanged since last scan':'verify completeness'):r.status
      const wrap=row('inRows'),name=el('span',r.name+' · '+r.files+' TIFF(s) · '+status)
      name.className='grow';name.title=r.path;wrap.append(name)
      if(r.status!=='check')continue
      for(const stitched of (r.kind==='image'?[true,false]:[false])){
        const b=el('button',stitched?'Stitched':'Tiles')
        b.onclick=async()=>{
          stopWatch()
          const again=await api('scanincoming',{folder,path})
          if(!again.rows.some(a=>a.path===r.path&&a.signature===r.signature&&a.status==='check'))throw Error('Acquisition changed. Scan again.')
          if(stitched){openStitched(true);$('imagePath').value=r.path;await $('readBase').onclick()}
          else{extending=true;await inspect(false,r.path)}
        }
        wrap.append(b)
      }
    }
    inventory=rows
    txt('inStatus',(rows.length?rows.length+' candidate(s)':'No new acquisitions detected')+' · '+new Date().toLocaleTimeString())
  }

  // A pair is identified by the source stamps and a digest of the exact fitted transform.
  let pair=null, images={}, points=[[],[]], detail=null, detailToken=0
  // Keep the current overlay in view when opening the transfer options.
  const pairPage=$('pairPage'),inputs=document.createElement('div')
  inputs.id='pairInputs'
  for(const child of Array.from(pairPage.children)){
    if(child===$('pairWork'))break
    inputs.append(child)
  }
  const steps=document.createElement('div')
  steps.className='pairSteps'
  steps.innerHTML='<button data-pane="inputs">1 · Images</button><button data-pane="match">2 · Match</button><button data-pane="check">3 · Review</button><small class="clip grow"></small>'
  pairPage.prepend(steps,inputs)
  function step(name){
    pairPage.dataset.pane=name
    for(const el of steps.querySelectorAll('button')){
      const id=el.dataset.pane
      el.disabled=(id==='match'&&!pair)||(id==='check'&&!pair?.id)
      el.setAttribute('aria-pressed',id===name)
    }
    const context=steps.querySelector('small')
    context.textContent=pair?[pair.marker,$('pairKind').value,$('pairSection').selectedOptions[0].textContent,pair.source.path.split(/[\\/]/).pop()].join(' · '):''
    context.title=context.textContent
    $('modal').scrollTop=0
  }
  for(const el of steps.querySelectorAll('button'))el.onclick=()=>step(el.dataset.pane)
  const onSlide=document.createElement('button')
  onSlide.id='comparePairSlide'
  onSlide.textContent='Compare on slide'
  onSlide.onclick=()=>{$('modal').close();window.PrepView.comparePair()}
  $('mapPair').after(onSlide)
  const image=async src=>{const item=new Image();item.src=src;await item.decode();return item}
  const canvasNames=['fixedCanvas','movingCanvas']
  function unlock(){ $('reviewPair').checked=false;$('writePair').disabled=true;txt('pairResult','') }
  function resetFit(){
    detailToken++;detail=null
    if(pair)pair.id=null
    show('pairReview',false)
    $('pairFiles').open=false
    step(!pair?'inputs':pairPage.dataset.pane==='check'?'match':pairPage.dataset.pane)
    unlock()
  }
  function resetInputs(){
    pair=null;images={};points=[[],[]];resetFit()
    show('pairWork',false);txt('msg','')
    txt('pairMeta','Inspect a bright DNA marker with a companion TIFF or a small JPEG or PNG image.')
  }
  function listPairs(){
    $('pairList').replaceChildren(...v.pairs.map(id=>new Option(id,id)))
    show('pairList',v.pairs.length);show('loadPair',v.pairs.length)
  }
  $('pairOpen').onclick=()=>{
    modal('pairPage','Pair histology with IF')
    resetInputs();markerOptions('pairChannel');listPairs()
    for(const k of ['companionPath','companionPixel','mapRois','mapPoints','mapMask'])$(k).value=''
    $('pairKind').value='H&E';$('pairModel').value='affine';$('pairSection').value='same'
    $('toFrame').value='if';$('imagePair').checked=false;$('storyPair').checked=true
    const scale=$('pairScale')
    scale.replaceChildren()
    for(let n=1;n<=128;n*=2)if(Math.ceil(v.w/n)*Math.ceil(v.h/n)<=18000000)scale.add(new Option(n===1?'Native':n+'× downsample',n))
    scale.value=String(Math.max(Number(scale.options[0]?.value)||1,Math.max(v.w,v.h)>2400?4:1))
    $('storyPair').checked=!!scale.length
  }
  $('companionPath').oninput=()=>{$('companionPixel').value='';resetInputs()}
  $('companionPixel').oninput=$('pairChannel').onchange=resetInputs
  $('pairChoose').onclick=async()=>{
    const a=await api('browse',{file:true})
    if(a.path){$('companionPath').value=a.path;$('companionPath').oninput();await $('readPair').onclick()}
  }
  $('pairSection').onchange=$('pairKind').onchange=$('pairModel').onchange=()=>{resetFit();landmarks()}
  async function work(task,options){
    try{
      await job(task,{folder:v.folder,options})
      v=state.view
      return state.followup
    }finally{modal('pairPage','Pair histology with IF')}
  }
  function options(){
    return {path:pathVal('companionPath'),channel:+$('pairChannel').value,pixel:pathVal('companionPixel')?+$('companionPixel').value:null}
  }
  $('readPair').onclick=async()=>{
    if(!pathVal('companionPath'))throw Error('Choose a companion image.')
    resetInputs()
    await install(await work('pairinspect',options()))
  }
  $('loadPair').onclick=async()=>{
    resetInputs()
    await install(await work('pairload',{id:$('pairList').value}))
  }
  async function install(result){
    const [fixed,moving,aligned]=await Promise.all([image(result.fixed),image(result.moving),result.aligned?image(result.aligned):null])
    pair=result;images={fixed,moving,aligned};detail=null;detailToken++
    unlock();listPairs()
    $('companionPath').value=result.source.path;$('pairChannel').value=String(result.channel)
    $('companionPixel').value=result.moving_pixel??''
    const dims=a=>a[1]+' × '+a[0]
    txt('pairMeta',result.marker+' · '+dims(result.fixed_shape)+' at '+result.fixed_pixel+' µm/px   /   Companion · '+dims(result.moving_shape)+' at '+(result.moving_pixel?result.moving_pixel+' µm/px':'unknown spacing'))
    show('pairWork',true);show('pairReview',!!result.fit)
    if(result.fit){
      const f=result.fit
      $('pairList').value=result.id;$('pairModel').value=f.mode;$('pairKind').value=result.kind;$('pairSection').value=result.section
      show('cellTransfers',result.section==='same')
      show('useAnalysis',!!v.cells)
      txt('pairMetrics',f.method+' · r '+f.score.toFixed(3)+' · '+(100*f.overlap_fraction).toFixed(1)+'% overlap'+(f.landmark_rms_px===null?'':' · '+result.matches+' pairs · RMS '+f.landmark_rms_px.toFixed(2)+' thumbnail px'))
      txt('pairWarnings',f.warnings.join(' ')+' Local correlation is a review aid. Zero includes unsupported areas.')
      txt('transformPath',result.path)
      $('transformPath').title=result.path
      paintReview()
      window.PairView.load(v,result.id)
      window.PrepView.refreshPair()
    }
    step(result.fit?'check':'match')
    landmarks()
  }
  function paint(id,base,over=null){
    const canvas=$(id)
    canvas.width=base.width;canvas.height=base.height
    const ctx=canvas.getContext('2d')
    ctx.drawImage(base,0,0)
    if(over){ctx.globalAlpha=$('blendPair').value/100;ctx.drawImage(over,0,0);ctx.globalAlpha=1}
    return ctx
  }
  function landmarks(){
    if(!pair)return
    const [fixed,moving]=points,manual=fixed.length>0,min=['affine','deformable'].includes($('pairModel').value)?3:2
    $('undoLandmark').disabled=$('clearLandmarks').disabled=!manual
    $('fitPair').disabled=manual&&(fixed.length!==moving.length||moving.length<min)
    txt('fitPair',manual?'Align from landmarks':'Align automatically')
    txt('pairHint',(manual?moving.length+' pairs · next click '+(fixed.length===moving.length?'fixed IF':'moving companion')+'. ':'Automatic uses tissue texture. ')+
      'For manual alignment click IF, then the same point on the companion. Use at least '+min+' well-spaced pairs.')
    canvasNames.forEach((id,i)=>{
      const ctx=paint(id,i?images.moving:images.fixed),r=Math.max(4,Math.min(ctx.canvas.width,ctx.canvas.height)/52)
      points[i].forEach(([x,y],n)=>{
        ctx.fillStyle='#191d2d';ctx.strokeStyle='#65ffe0';ctx.lineWidth=r*.16
        ctx.beginPath();ctx.arc(x+.5,y+.5,r,0,Math.PI*2);ctx.fill();ctx.stroke()
        ctx.fillStyle='#fff';ctx.textAlign='center';ctx.textBaseline='middle';ctx.font='bold '+r+'px sans-serif'
        ctx.fillText(n+1,x+.5,y+.5)
      })
    })
  }
  function clickAt(e,w,h){
    const box=e.currentTarget.getBoundingClientRect()
    return [[e.clientX-box.left,box.width,w],[e.clientY-box.top,box.height,h]].map(([p,s,n])=>Math.max(0,Math.min(n-1,p*n/s-.5)))
  }
  canvasNames.forEach((id,i)=>$(id).onclick=e=>{
    if((points[0].length===points[1].length?0:1)!==i)throw Error('Alternate between IF and companion, starting with IF.')
    if(points[i].length>=256)throw Error('Use at most 256 landmark pairs.')
    txt('msg','');resetFit();points[i].push(clickAt(e,$(id).width,$(id).height));landmarks()
  })
  $('undoLandmark').onclick=()=>{resetFit();points[points[0].length===points[1].length?1:0].pop();landmarks()}
  $('clearLandmarks').onclick=()=>{resetFit();points=[[],[]];landmarks()}
  $('fitPair').onclick=async()=>{
    const input={...options(),identity:pair.identity,mode:$('pairModel').value,kind:$('pairKind').value,section:$('pairSection').value}
    if(points[0].length)Object.assign(input,{fixed_points:points[0],moving_points:points[1]})
    resetFit()
    await install(await work('pairfit',input))
  }
  function paintReview(){
    if(!pair?.id)return
    const ctx=paint('overlayPair',images.fixed,images.aligned)
    if(detail){
      const [x,y,w,h]=detail.rect,sx=images.fixed.width/v.w,sy=images.fixed.height/v.h
      ctx.strokeStyle='#67ffda';ctx.lineWidth=3;ctx.strokeRect(x*sx,y*sy,w*sx,h*sy)
      paint('localPair',detail.fixed,detail.aligned)
      txt('detailTitle','Native IF · '+x+', '+y+' · '+w+' × '+h+' px')
      return
    }
    txt('detailTitle','Local r · dark = 0 or absent, mint = 1 · click for detail')
    const target=paint('localPair',images.fixed),grid=pair.fit.confidence
    const w=images.fixed.width/grid[0].length,h=images.fixed.height/grid.length
    grid.forEach((row,j)=>row.forEach((r,i)=>{
      target.fillStyle='rgba('+[10+80*r,14+232*r,42+155*r,.8].join(',')+')'
      target.fillRect(i*w,j*h,w,h)
    }))
  }
  $('blendPair').oninput=paintReview
  $('mapPair').onclick=()=>{detail=null;detailToken++;paintReview()}
  $('overlayPair').onclick=$('localPair').onclick=async e=>{
    if(detail&&e.currentTarget===$('localPair'))return
    const [x,y]=clickAt(e,v.w,v.h).map(Math.round),token=++detailToken
    const a=await api('pairdetail',{folder:v.folder,id:pair.id,digest:pair.digest,x,y})
    const [fixed,aligned]=await Promise.all([image(a.fixed),image(a.aligned)])
    if(token!==detailToken)return
    detail={fixed,aligned,rect:a.rect};paintReview()
  }
  $('useAnalysis').onclick=()=>{
    $('toFrame').value='moving';$('mapRois').value=''
    $('mapPoints').value=v.cells.table?v.cells.path+'/cells.csv':''
    $('mapMask').value=v.cells.path+'/labels.tif';unlock()
  }
  $('toFrame').onchange=()=>{for(const k of ['mapPoints','mapRois','mapMask'])$(k).value='';unlock()}
  $('pairFiles').addEventListener('input',e=>{if(e.target!==$('reviewPair'))unlock()})
  for(const button of $('pairFiles').querySelectorAll('[data-path]'))button.addEventListener('click',unlock)
  $('reviewPair').onchange=()=>{$('writePair').disabled=!$('reviewPair').checked}
  $('writePair').onclick=async()=>{
    const same=pair.section==='same'
    const outputs=await work('pairexport',{id:pair.id,digest:pair.digest,reviewed:$('reviewPair').checked,
      story:$('storyPair').checked,image:$('imagePair').checked,scale:+$('pairScale').value,
      channels:Array.from(new Set([pair.channel,...selected])),inverse:$('toFrame').value==='moving',
      points:same?pathVal('mapPoints'):null,rois:pathVal('mapRois'),mask:same?pathVal('mapMask'):null})
    unlock()
    txt('pairResult',outputs.files.join(' · ')+'\n'+outputs.path)
    $('pairResult').scrollIntoView({block:'nearest'})
  }
})()
