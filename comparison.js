// Compare native previews without modifying the analysis or the current project.
let pinFolder, pins=[], candidates=[]
const methods={nuclei:'Cellpose nuclei',cyto3:'Cyto3',watershed:'Watershed',custom:'Custom Cellpose',mesmer:'Mesmer',unmicst:'UnMICST + S3'}
function setupMethods(view) {
  if(pinFolder!==view.folder) {
    pinFolder=view.folder
    pins=[]
    candidates=[]
  }
  for(const [model,ready] of Object.entries(view.optional_models)) {
    const item=$('model').querySelector('option[value="'+model+'"]')
    item.disabled=!ready
    item.textContent=methods[model]+(ready?'':' · configure first')
  }
  renderSetup()
}
function updateMethod() {
  const model=$('model').value
  show('cyto',['cyto3','mesmer','custom'].includes(model))
  txt('secondRole',model==='mesmer'?'Membrane or cytoplasm marker':'Nuclear counterstain')
  show('growth',['nuclei','watershed'].includes(model))
  $('cpdevice').disabled=model==='watershed'
  if(model==='watershed') $('cpdevice').value='cpu'
  $('diameter').value=model==='cyto3'?30:17
  for(const id of ['flow','prob']) $(id).disabled=!['nuclei','cyto3','custom'].includes(model)
  $('diameter').disabled=['mesmer','unmicst'].includes(model)
}
function segmentationOptions() {
  const model=$('model').value
  const secondary=!$('cyto').hidden&&$('secondary').value!==''?+$('secondary').value:null
  return {model,channel:+$('marker').value,device:$('cpdevice').value,diameter:+$('diameter').value,secondary,
    flow:+$('flow').value,prob:+$('prob').value,min_size:+$('minSize').value,
    expansion:$('growth').hidden?0:+$('expandPx').value}
}
function candidateTitle(a) {
  const inputs=[v.names[a.channel]]
  if(a.secondary!==null)inputs.push(v.names[a.secondary])
  return [methods[a.model],inputs.join(' + '),...(['mesmer','unmicst'].includes(a.model)?[]:['Ø '+a.diameter+' px']),
    ...(a.expansion?['+'+a.expansion+' px']:[]),'min '+a.min_size,
    ...(['nuclei','cyto3','custom'].includes(a.model)?['flow '+a.flow,'p '+a.prob]:[]),a.device.toUpperCase()].join(' · ')
}
function el(tag,t) {
  const item=document.createElement(tag)
  if(t!==undefined)item.textContent=t
  return item
}
function center() {
  return (point||[v.w/2,v.h/2]).map((x,i)=>Math.max(0,Math.min(Math.floor(x),(i?v.h:v.w)-1)))
}
function renderSetup() {
  txt('pinPoint','Pin crop'+(pins.length?' · '+pins.length:''))
  function removable(id,items,describe) {
    $(id).replaceChildren()
    items.forEach((item,i)=>{
      const b=el('button',describe(item,i)+' ×')
      b.onclick=()=>{items.splice(i,1);txt('msg','');renderSetup()}
      $(id).append(b)
    })
  }
  removable('pointList',pins,p=>p.join(', '))
  removable('compareList',candidates,(a,i)=>(i+1)+'. '+candidateTitle(a))
  $('addCandidate').disabled=candidates.length===4
  $('runCompare').disabled=candidates.length<2
}
$('pinPoint').onclick=()=>{
  const location=center()
  if(pins.some(p=>String(p)===String(location)))return fail(Error('This center is pinned. Click another region first.'))
  if(pins.length===6)return fail(Error('Remove a pin in Cell analysis to add another.'))
  pins.push(location)
  $('compareSetup').open=true
  renderSetup()
}
$('addCandidate').onclick=()=>{
  const a=segmentationOptions()
  if(a.secondary===a.channel||a.model==='mesmer'&&a.secondary===null)return txt('msg','Select two distinct markers for this method.')
  if(candidates.some(b=>candidateTitle(a)===candidateTitle(b)))return txt('msg','Change a setting before adding another candidate.')
  txt('msg','')
  candidates.push(a)
  renderSetup()
}
$('runCompare').onclick=()=>job('compare',{folder:v.folder,candidates,points:pins.length?pins:[center()]})
function backToSettings() {modal('cells','Cell analysis')}
$('backToCells').onclick=backToSettings
function selectCandidate(a) {
  $('model').value=a.model
  updateMethod()
  for(const [id,value] of Object.entries({marker:a.channel,secondary:a.secondary??'',cpdevice:a.device,diameter:a.diameter,expandPx:a.expansion,flow:a.flow,prob:a.prob,minSize:a.min_size}))$(id).value=value
  $('compareSetup').open=false
  backToSettings()
}
function showComparison(report) {
  const grid=$('comparisonGrid')
  grid.style.setProperty('--candidate-count',String(candidates.length))
  grid.replaceChildren()
  report.regions.forEach((region,i)=>{
    const [x,y,w,h]=region.rect
    grid.append(el('h3','Region '+(i+1)+' · x '+x+' · y '+y+' · '+w+' × '+h+' px'))
    region.results.forEach((r,j)=>{
      const a=candidates[j],card=el('article')
      card.append(el('strong',(j+1)+'. '+methods[a.model]),el('p',candidateTitle(a).split(' · ').slice(1).join(' · ')))
      if(r.error)card.append(el('p',r.error))
      else {
        const image=el('img')
        image.alt=methods[a.model]+' outlines for region '+(i+1)
        image.src='data:image/png;base64,'+r.data
        const use=el('button','Use these settings')
        use.onclick=()=>selectCandidate(a)
        card.append(image,el('p',r.objects.toLocaleString()+' objects · '+(100*r.coverage).toFixed(1)+'% area · '+r.seconds.toFixed(2)+' s'),use)
      }
      grid.append(card)
    })
    const pairs=el('p','Foreground Dice   '+region.pairs.map(p=>(p.a+1)+' vs '+(p.b+1)+'   '+(p.dice===null?'—':p.dice.toFixed(3))).join('     ·     '))
    pairs.className='group'
    grid.append(pairs)
  })
  modal('comparePage','Segmentation comparison')
  $('modal').scrollTop=0
}
