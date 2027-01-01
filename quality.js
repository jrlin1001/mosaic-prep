// Project revisions are explicit. The editor never changes active pixels in place.
function describeReview(review) {
  const counts = Object.values(review.valid_counts)
  const range = counts.length ? ' · '+Math.min(...counts)+'–'+Math.max(...counts)+' measured cells per marker' : ''
  txt('reviewMode', (review.table_mode==='qc' ? 'Adaptive QC · '+review.blanked_values+' excluded values left blank' : 'Original measurements')+range)
}
function showImageQC(report) {
  modal('iqReady','Image QC saved')
  txt('iqStats',report.sampled_windows+' windows per marker · '+(100*report.sampled_fraction).toFixed(2)+'% of image sampled · '+(100*report.tissue_fraction).toFixed(1)+'% of sampled pixels classified as tissue · '+report.flagged_channels+' channels to inspect')
  txt('iqPath',report.path)
  $('iqLink').href=report.url
}
;(() => {
  let rules=[], generation=0
  function choices(id,exclude=[]) {
    const field=$(id)
    field.replaceChildren()
    v.names.forEach((name,i)=>{if(!exclude.includes(i)) field.add(new Option(name+' · cycle '+v.cycles[i],i))})
  }
  $('iqOpen').onclick=()=>{
    choices('iqAnchor')
    $('iqAnchor').value=v.anchor
    modal('iqPage','Image QC')
  }
  $('iqScan').onclick=()=>job('imageqc',{folder:v.folder,anchor:+$('iqAnchor').value,grid:+$('iqGrid').value,size:+$('iqSize').value,compare:$('iqCompare').checked})
  function resetPreview() {
    generation++
    show('bgPair',false)
    txt('msg','')
    for(const id of ['bgExp','bgCtrl','bgScale']) $(id).disabled=$('bgBlank').value===''
  }
  function edit() {
    const target=+$('bgTarget').value
    const r=rules.find(rule=>rule.target===target)
    choices('bgBlank',[target])
    $('bgBlank').prepend(new Option('Constant only',''))
    $('bgBlank').value=r?.blank??''
    $('bgScale').value=r?.scale??1
    $('bgExp').value=r?.exposure??1
    $('bgCtrl').value=r?.blank_exposure??1
    $('bgOffset').value=r?.offset??0
    resetPreview()
  }
  function list() {
    const el=$('bgList')
    el.replaceChildren()
    if(!rules.length) el.textContent='No corrections'
    for(const r of rules) {
      const row=document.createElement('div'), button=document.createElement('button'), remove=document.createElement('button')
      row.className='row'
      button.textContent=v.names[r.target]+' − '+(r.blank===null?'':(r.scale*r.exposure/r.blank_exposure).toPrecision(4)+' × '+v.names[r.blank]+' − ')+r.offset
      button.onclick=()=>{$('bgTarget').value=r.target;edit()}
      remove.textContent='Remove'
      remove.onclick=()=>{rules=rules.filter(x=>x!==r);list();edit()}
      row.append(button,remove)
      el.append(row)
    }
  }
  $('bgOpen').onclick=()=>{
    rules=v.background.slice()
    choices('bgTarget',v.anchors)
    const first=selected.find(i=>!v.anchors.includes(i))
    if(first!==undefined)$('bgTarget').value=first
    $('bgReuse').checked=false
    show('bgReuseRow',!!v.cells)
    modal('bgPage','Background correction')
    edit()
    list()
  }
  $('bgTarget').onchange=edit
  for(const id of ['bgBlank','bgExp','bgCtrl','bgScale','bgOffset']) $(id).oninput=resetPreview
  function rule() {
    const target=+$('bgTarget').value,b=$('bgBlank').value
    const value=id=>$(id).valueAsNumber
    const r={target,blank:b===''?null:+b,scale:b===''?1:value('bgScale'),offset:value('bgOffset'),exposure:b===''?1:value('bgExp'),blank_exposure:b===''?1:value('bgCtrl')}
    if(!(r.offset>=0&&r.scale>0&&r.exposure>0&&r.blank_exposure>0&&(b!==''||r.offset>0))) throw Error('Choose a control or a positive offset. Check exposure and scale.')
    return r
  }
  $('bgTry').onclick=async()=>{
    resetPreview()
    const ticket=generation
    const a=await api('bgpreview',{folder:v.folder,point,rule:rule()})
    if(ticket!==generation)return
    $('bgBefore').src=a.before
    $('bgAfter').src=a.after
    txt('bgInfo','Shared range '+a.limits.map(x=>Number(x).toFixed(1)).join('–')+' · mean '+a.mean_before.toFixed(1)+' → '+a.mean_after.toFixed(1)+' · '+(100*a.below_zero_fraction).toFixed(1)+'% clipped · '+(100*a.missing_blank_fraction).toFixed(1)+'% missing control · input first percentile '+a.suggested_offset.toFixed(1))
    show('bgPair')
  }
  $('bgAdd').onclick=async()=>{
    const r=rule()
    rules=rules.filter(x=>x.target!==r.target).concat(r)
    list()
  }
  $('bgSave').onclick=()=>job('background',{folder:v.folder,rules,reuse:$('bgReuse').checked})
})()
$('refreshQC').onclick=()=>job('refreshqc',{folder:v.folder})
$('correction').addEventListener('change',()=>show('extraDarkRow',$('correction').value==='fit'))
