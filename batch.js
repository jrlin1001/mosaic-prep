// Sequential, resumable local queue. Only static controls are constructed with HTML.
;(() => {
 const dialog = document.createElement('dialog')
 dialog.id = 'batchDialog'
 dialog.setAttribute('aria-labelledby','bTitle')
 dialog.innerHTML = `
  <div class="row"><h2 id="bTitle" class="grow">Batch processing</h2><button class="ghost" id="bClose">Close</button></div>
  <p>Each slide runs separately. Pause after the current stage or reopen the same output folder to resume.</p>
  <fieldset id="bSetup">
   <label for="bOutput">Batch output folder · choose an empty folder for a new run</label>
   <div class="row"><input class="grow" id="bOutput" placeholder="Full path to a local folder"><button id="bFolder">Browse</button><button id="bInspect">Check saved run</button><button id="bResume" class="activeBtn">Resume</button></div>
   <details id="bInputs" open><summary>New batch</summary>
    <div class="row"><label><input type="radio" name="bSource" id="bManual" checked> Slide list</label><label><input type="radio" name="bSource" id="bFile"> JSON manifest</label></div>
    <div id="bManifest" hidden><label for="bJSON">Path to manifest · use for custom acquisition and analysis settings</label>
      <div class="row"><input id="bJSON" class="grow" placeholder="slides.json"><button id="bChoose">Browse</button></div></div>
    <div id="bEditor"><p>Use matching DNA channels for repeated acquisitions. Channel indices start at 0. For existing projects the saved reference is used.</p>
      <div id="bRows"></div><button id="bAdd">+ Add slide</button></div>
    <div class="row end"><small class="grow" id="bHint"></small><button id="bStart" class="primary">Start batch</button></div>
   </details>
  </fieldset>
  <div class="row"><strong class="grow" id="bProgress" role="status"></strong><button id="bPause" hidden>Pause after stage</button></div>
  <p id="bError" role="alert"></p><div id="bResults"></div>`
 document.body.append(dialog)
 const clean = el => el.value.trim().replace(/^"|"$/g,'')
 let n = 0, busy = false, ticket = 0
 const handle = action => async () => {
    txt('bError','')
    try { await action() } catch(e) { txt('bError',e.message) }
 }
 function picker(btn,input,file) {
   btn.onclick = handle(async () => {
      const a = await api('browse',{file:file()})
      if(a.path){input.value=a.path;input.dispatchEvent(new Event('input'))}
   })
 }
 picker($('bFolder'),$('bOutput'),()=>false)
 picker($('bChoose'),$('bJSON'),()=>true)
 function acquisition(parent,first) {
   const row=document.createElement('div')
   row.className='bAcquisition row'
   row.innerHTML=`<select aria-label="Acquisition type" class="kind">
     ${first?'<option value="project">Project</option>':''}
     <option value="stitched">Stitched / Orion</option><option value="raw">Raw tiles</option></select>
     <input class="path grow" aria-label="Image or folder" placeholder="Full input path">
     <button class="pick">Browse</button><label>DNA <input type="number" min="0" step="1" class="anchor" value="0" aria-label="DNA channel index"></label>
     ${first?'':'<button class="delete" aria-label="Remove acquisition">×</button>'}`
   parent.append(row)
   const kind=row.querySelector('select')
   kind.onchange=()=>{row.querySelector('label').hidden=kind.value==='project'}
   kind.onchange()
   picker(row.querySelector('.pick'),row.querySelector('.path'),()=>kind.value==='stitched')
   if(!first)row.querySelector('.delete').onclick=()=>row.remove()
 }
 function add(){
   const row=document.createElement('div')
   row.className='bSlide'
   row.innerHTML=`<div class="row"><input class="bId" aria-label="Slide ID" placeholder="Slide ID">
    <label><input type="checkbox" class="cells"> Cellpose + quantify</label>
    <label><input type="checkbox" checked class="story"> Story (8× downsampled)</label>
    <label class="grow"><input type="checkbox" class="ome"> OME-TIFF</label>
    <button class="ghost remove">Remove</button></div>
    <div class="inputs"></div><button class="extra ghost">+ Later acquisition</button>`
   row.querySelector('.bId').value='Slide-'+String(++n).padStart(2,'0')
   row.querySelector('.remove').onclick=()=>row.remove()
   const inputs=row.querySelector('.inputs')
   acquisition(inputs,true)
   row.querySelector('.extra').onclick=()=>acquisition(inputs,false)
   $('bRows').append(row)
 }
 function manifest(){
   if($('bFile').checked)return clean($('bJSON'))
   const slides=Array.from($('bRows').children,row=>{
     const id=clean(row.querySelector('.bId'))
     const [base,...more]=Array.from(row.querySelectorAll('.bAcquisition'),item=>{
       const kind=item.querySelector('.kind').value,path=clean(item.querySelector('.path')),anchor=item.querySelector('.anchor').valueAsNumber
       if(!path||!Number.isInteger(anchor)||anchor<0)throw Error('Check the paths and DNA indices for '+id)
       return {path,kind,anchor}
     })
     const slide={id,path:base.path,kind:base.kind,options:{device:$('device').value}}
     if(base.kind!=='project')slide.options.anchor=base.anchor
     if(row.querySelector('.cells').checked)slide.analysis={mode:'both'}
     slide.append=more.map(a=>({path:a.path,stitched_input:a.kind==='stitched',moving_anchor:a.anchor}))
     if(row.querySelector('.story').checked)slide.story={scale:8}
     slide.ome=row.querySelector('.ome').checked
     return slide
   })
   if(!slides.length)throw Error('Add at least one slide.')
   return {slides}
 }
 function render(result){
   const out=$('bResults')
   out.replaceChildren()
   for(const s of result.slides){
     const row=document.createElement('div'),summary=document.createElement('div'),bar=document.createElement('progress')
     row.className='bResult row'
     summary.className='grow'
     summary.textContent=s.id+' · '+s.status+(s.current?' · '+s.current:'')+' · '+s.done.length+' / '+s.steps.length+' stages'+(s.skipped.length?' · '+s.skipped.length+' reused':'')
     bar.max=s.steps.length;bar.value=s.done.length
     row.append(summary,bar)
     if(s.project&&!busy){
       const btn=document.createElement('button')
       btn.textContent='Open project'
       btn.onclick=()=>{dialog.close();job('open',{path:s.project,device:$('device').value})}
       row.append(btn)
     }
     out.append(row)
     for(const name of ['error','story','ome']){
       if(!s[name])continue
       const note=document.createElement('small')
       note.className=name;note.textContent=s[name];out.append(note)
     }
   }
   if(!busy)txt('bProgress','Batch '+result.status+' · '+result.slides.length+' slide(s)')
 }
 function running(on) {
   busy=on;$('bSetup').disabled=on;$('bClose').disabled=on
   show('bPause',on);$('bPause').disabled=false
   if(on)$('bInputs').open=false
 }
 async function launch(resume){
   const output=clean($('bOutput'))
   if(!output)throw Error('Choose a batch output folder.')
   const d={output,resume}
   if(!resume)d.manifest=manifest()
   running(true)
   const cur=++ticket
   $('bResults').replaceChildren()
   txt('bProgress','Checking inputs…')
   try {
     await api('batchrun',d)
     for(;;){
       const s=await api('status')
       if(!s.running){
         running(false)
         if(s.error)throw Error(s.error)
         if(s.batch)render(s.batch)
         return
       }
       txt('bProgress',s.message||s.stage)
       try { const data=await api('batchstatus',{output});if(cur===ticket)render(data) } catch(e){ /* First checkpoint pending. */ }
       await new Promise(r=>setTimeout(r,600))
     }
   } catch(e){running(false);txt('bProgress','Batch interrupted');throw e}
 }
 $('batchOpen').onclick=()=>{
    txt('bHint','Slide list uses '+$('device').value.toUpperCase()+' with default settings. Check one slide before a full run.')
    dialog.showModal()
 }
 $('bPause').onclick=handle(async()=>{await api('batchpause');$('bPause').disabled=true;txt('bPause','Pause requested')})
 $('bOutput').oninput=()=>{ticket++;$('bResults').replaceChildren();txt('bProgress','');txt('bError','')}
 $('bStart').onclick=handle(()=>launch(false))
 $('bResume').onclick=handle(()=>launch(true))
 $('bInspect').onclick=handle(async()=>{
   const cur=++ticket,result=await api('batchstatus',{output:clean($('bOutput'))})
   if(ticket===cur){render(result);$('bInputs').open=false}
 })
 $('bFile').onchange=$('bManual').onchange=()=>{show('bManifest',$('bFile').checked);show('bEditor',$('bManual').checked)}
 $('bAdd').onclick=add
 $('bClose').onclick=()=>dialog.close()
 dialog.oncancel=e=>{if(busy)e.preventDefault()}
 add()
})()
