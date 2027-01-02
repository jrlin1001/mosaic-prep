// Batch Manager. Only constant markup goes through innerHTML. The local API
// owns input validation, checkpoints and scheduling, including on page reopen.
;(() => {
 const dlg = document.createElement('dialog')
 dlg.id = 'batchDialog'
 dlg.setAttribute('aria-labelledby','bTitle')
 dlg.innerHTML = `
 <div class="bm-head">
   <div class="bm-brand"><svg width="26" height="26" viewBox="0 0 28 28" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M2 8l12-6 12 6-12 6z"/><path d="M2 14l12 6 12-6" stroke="#9eaffb"/><path d="M2 20l12 6 12-6" stroke="#67e3c3"/></svg><h2 id="bTitle">Batch Manager</h2></div>
   <nav aria-label="Batch views" class="bm-tabs">
    <button data-btab="setup" aria-pressed="true">Set up</button>
    <button data-btab="queue" disabled>Run monitor</button>
    <button data-btab="qc" disabled>Cohort QC</button>
   </nav>
   <div class="bm-close"><span id="bDevice" class="bm-pill"></span><button class="ghost" id="bClose" aria-label="Close Batch Manager">×</button></div>
 </div>
 <div id="bError" role="alert" hidden></div>
 <div class="bm-panel" id="bSetup">
   <div class="bm-left bm-scroll">
     <div class="bm-line"><h3>Slide inputs</h3><span class="bm-muted" id="bCount"></span><button id="bAdd" class="bm-link">+ Add slide</button></div>
     <div class="bm-sources" role="group" aria-label="Select input method">
       <button data-source="folder" aria-pressed="true">Folder</button>
       <button data-source="sheet">Excel / CSV</button>
       <button data-source="json">JSON manifest</button>
     </div>
     <div class="bm-line"><input id="bSource" aria-label="Input path" placeholder="Folder containing slides or sample folders"><button id="bChoose">Browse</button><button id="bLoad" class="bm-action">Discover</button></div>
     <p id="bGuide"></p>
     <section id="bRev" hidden>
       <div class="bm-line"><b class="grow">New revision</b><button id="bDetach">Detach</button></div>
       <small id="bParent"></small>
       <label>Rerun from<select id="bRestart"></select></label>
       <label><input type="checkbox" id="bKeep"> Include copies of other completed slides</label>
       <small>Verified earlier stages are copied. Changes upstream can trigger more work. Review decisions stay with the original run.</small>
     </section>
     <div id="bWarnings" hidden></div>
     <div id="bList"></div>
     <div id="bEmpty"><svg viewBox="0 0 66 49" width="66" height="49" fill="none" stroke="currentColor" stroke-width="1.6"><rect x="2" y="8" width="48" height="38" rx="5"/><rect x="15" y="2" width="48" height="38" rx="5" fill="#202438" stroke="#b9a6ff"/><path d="M20 30l8-8 5 4 10-11 16 15" stroke="#67e3c3"/><circle cx="29" cy="12" r="3"/></svg><b>Start with your slide folder</b><span>Prep groups cycles, masks and H&amp;E images by specimen.<br>Check the matches before you start processing.</span></div>
     <div class="bm-line bm-files"><span class="bm-muted">Sample sheet</span><button id="bCsv">CSV</button><button id="bExcel">Excel</button><button id="bSavePlan" class="bm-link">Save run plan ↓</button></div>
   </div>
   <div class="bm-right bm-scroll">
     <div class="bm-line"><h3>Processing template</h3><button id="bSaveTemplate" class="bm-link">Save as…</button></div>
     <div class="bm-line"><select id="bTemplate" aria-label="Processing template"></select><button id="bDeleteTemplate" hidden aria-label="Delete template">Delete</button></div>
     <div id="bNameRow" class="bm-line" hidden><input id="bPresetName" aria-label="Template name" maxlength="70" placeholder="Template name"><button id="bSaveName">Save</button><button id="bCancelName" class="ghost">Cancel</button></div>
     <p id="bRecipeInfo"></p>
     <div id="bRecipe">
       <label>Cell analysis<select id="bAnalysis">
         <option value="off">Keep existing / skip</option><option value="quant">Quantify existing mask</option>
         <option value="nuclei">Cellpose nuclei + quantify</option><option value="cyto3">Cellpose cyto3 + quantify</option>
         <option value="watershed">Watershed + quantify</option>
       </select></label>
       <label id="bDiaRow" hidden>Diameter in pixels<input type="number" id="bDia" min="5" max="100" value="17"></label>
       <div class="bm-twin"><label>H&amp;E registration<select id="bFit"><option value="input">As listed</option><option value="affine">Affine</option><option value="similarity">Similarity</option><option value="rigid">Rigid</option><option value="deformable">Local refinement</option><option value="off">Skip</option></select></label>
       <label>Raw illumination<select id="bCorrection"><option value="input">As listed</option><option value="fit">BaSiCPy</option><option value="supplied">Supplied</option><option value="none">None</option></select></label></div>
       <div class="bm-line bm-checks"><label><input type="checkbox" id="bQC" checked> Image QC</label>
       <label><input type="checkbox" id="bOme"> Export image</label></div>
       <label>Raw cycle rotation<select id="bRotation"><option value="input">As listed</option><option value="off">Off</option><option value="check">Check only</option><option value="auto">Correct when confident</option></select></label>
       <label id="bMaskRow">Saved mask<select id="bMaskCompression"><option value="fast">Deflate · fast</option><option value="compact" selected>Deflate · compact</option><option value="lzw">LZW</option><option value="none">Uncompressed</option></select></label>
       <label id="bFormatRow">Image format<select id="bFormat"><option value="tiff">OME-TIFF · full resolution</option><option value="pyramid">OME-TIFF · pyramidal</option><option value="zarr">OME-Zarr · multiscale</option></select></label>
       <label id="bOmeRow">Image compression<select id="bOmeCompression"><option value="fast" selected>Deflate · fast</option><option value="compact">Deflate · compact</option><option value="lzw">LZW</option><option value="none">Uncompressed</option></select></label>
       <label id="bGeneralRow"><input id="bGeneral" type="checkbox"> Include registration, seams and cells in General QC</label>
       <div class="bm-twin" id="bQOpts"><label>Windows per axis<input id="bGrid" type="number" min="1" max="12" value="2"></label><label>Width in pixels<input id="bSize" type="number" min="64" max="512" value="256"></label></div>
       <label>Mosaic story<select id="bScale"><option value="0">Skip export</option></select></label>
     </div>
     <h3 class="bm-rule">Resources</h3>
     <div class="bm-twin">
       <label>Concurrent slides<select id="bSlots"><option value="0">Automatic</option><option value="1">1 · Sequential</option></select></label>
       <label>GiB per slide<input type="number" id="bRam" min="1" max="256" step="0.5" value="3"></label>
     </div>
     <p id="bCapacity"></p>
   </div>
 </div>
 <div class="bm-panel" id="bLive" hidden>
    <div class="bm-top">
     <div class="bm-kpis" id="bKpis"></div>
     <div class="bm-line bm-search"><input aria-label="Find slide" type="search" id="bSearch" placeholder="Find slide…"><select id="bFilter" aria-label="Filter slides"><option value="all">All slides</option><option value="attention">QC warnings</option><option value="he">H&amp;E fits</option><option value="pendingQC">Review pending</option><option value="approved">Approved</option><option value="revisit">Revisit</option><option value="running">Running</option><option value="complete">Complete</option><option value="failed">Failed</option></select><span class="bm-muted" id="bShown"></span><div id="bExports" hidden><button id="bDownloadCSV">QC table ↓</button><button id="bDownloadHTML">HTML report ↓</button></div></div>
    </div>
    <div class="bm-split">
      <div class="bm-scroll" id="bResults"></div>
      <div class="bm-scroll" id="bDetail"></div>
    </div>
 </div>
 <div class="bm-foot">
    <div id="bOutBox">
      <div class="bm-line"><label for="bOutput">Batch folder</label><input id="bOutput" placeholder="Empty output folder or saved batch"><button id="bFolder">Browse</button><button id="bInspect">Open saved run</button></div>
      <div class="bm-line"><span id="bHint" class="bm-muted" role="status">Use a fresh folder outside your inputs.</span><button id="bCheck">Check inputs</button><button id="bTest" title="Run the selected sample separately, using a fresh sibling folder">Test one slide</button><button id="bStart" class="primary">Start batch →</button></div>
    </div>
    <div id="bMonitorFoot" hidden><progress id="bAll"></progress><div class="bm-line"><div class="grow"><strong id="bProgress" role="status"></strong><div class="bm-muted" id="bRunPath"></div></div><button id="bPause">Pause after stage</button><button id="bResume" class="primary" hidden>Resume</button><button id="bBack" hidden>Back to setup</button></div></div>
 </div>`
 document.body.append(dlg)
 const all = selector=>Array.from(dlg.querySelectorAll(selector))
 const clean = el=>el.value.trim().replace(/^"|"$/g,'')
 const field = (id,val)=>{$(id).value=val}
 const el = (tag,cls='',label)=>{
   const e=document.createElement(tag);e.className=cls
   if(label!==undefined)e.textContent=label
   return e
 }
 const button=(name,fn,cls='')=>{const b=el('button',cls,name);b.onclick=fn;return b}
 const pause = ms=>new Promise(resolve=>setTimeout(resolve,ms))
 const cards=new Map(), versions=new Map()
 let slides=[],source='folder',tab='setup',busy=false,pending=false,run=null,trial=0,edit=-1,selected='',epoch=0,capTicket=0
 let revision=null,visible=[]
 let templates=[], modified=false,reading=false
 function error(message=''){
   txt('bError',message); show('bError',!!message)
 }
 function handle(fn){
   return async(...args)=>{error();try{await fn(...args)}catch(e){error(e.message)}}
 }
 function save(name,blob){
    const a=el('a')
    a.href=URL.createObjectURL(blob);a.download=name;a.click()
    setTimeout(()=>URL.revokeObjectURL(a.href),60000)
 }
 function download(name,data){
    save(name,new Blob([Uint8Array.from(atob(data),c=>c.charCodeAt(0))]))
 }
 function pick(btn,input,file,after){
    btn.onclick=handle(async()=>{
       const a=await api('browse',{file:typeof file==='function'?file():file})
       if(a.path){input.value=a.path;input.dispatchEvent(new Event('input'));if(after)after()}
    })
 }
 function view(name){
   tab=name
   const setup=tab==='setup'
   for(const b of all('[data-btab]')){
     b.disabled=(b.dataset.btab==='setup'?busy:!run)||pending
     b.setAttribute('aria-pressed',b.dataset.btab===name)
   }
   show('bSetup',setup);show('bOutBox',setup)
   show('bLive',!setup);show('bMonitorFoot',!setup)
   show('bExports',name==='qc')
   if(!setup)render()
   else capacity()
 }
 for(const b of all('[data-btab]')) b.onclick=()=>{error();view(b.dataset.btab)}
 function sourceMode(kind){
   source=kind
   all('[data-source]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.source===source))
   const [ph,help,load]={
     folder:['Folder containing slides or sample folders','Group files by specimen folder or filename. Use cycle1, cycle2 and HE for paired images.','Discover'],
     sheet:['Path to .xlsx or .csv','One row per acquisition. Paths can be relative to the sheet. Download a blank sheet below.','Import'],
     json:['Path to a batch manifest (.json)','Import a complete run plan with individual settings for each slide.','Load plan']
   }[kind]
   field('bSource','');$('bSource').placeholder=ph
   txt('bGuide',help);txt('bLoad',load)
 }
 all('[data-source]').forEach(b=>b.onclick=()=>sourceMode(b.dataset.source))
 pick($('bChoose'),$('bSource'),()=>source!=='folder')
 pick($('bFolder'),$('bOutput'),false)
 const defaultRecipe={analysis:'off',diameter:17,grid:2,size:256,story:8,ome:false,ome_format:'tiff',rotation:'input',ome_compression:'fast',mask_compression:'compact',correction:'input',fit:'input',image_qc:true,general_qc:false}
 for(const n of [1,2,4,8,16,32,64,128])$('bScale').add(new Option(n===1?'Full resolution':n+'× downsampled',n))
 for(let n=2;n<=8;n++)$('bSlots').add(new Option('Up to '+n,n))
 function settings(){
   if($('bTemplate').value==='plan')return null
   return {analysis:$('bAnalysis').value,diameter:Number($('bDia').value),grid:Number($('bGrid').value),
     size:Number($('bSize').value),story:Number($('bScale').value),ome:$('bOme').checked,
     rotation:$('bRotation').value,ome_format:$('bFormat').value,ome_compression:$('bOmeCompression').value,mask_compression:$('bMaskCompression').value,
     correction:$('bCorrection').value,fit:$('bFit').value,image_qc:$('bQC').checked,general_qc:$('bGeneral').checked}
 }
 function recipeInfo(){
   const t=$('bTemplate').value,plan=t==='plan'
   show('bRecipe',!plan);show('bSaveTemplate',!plan);show('bDeleteTemplate',t.startsWith('saved'))
   show('bDiaRow',!['off','quant'].includes($('bAnalysis').value))
   show('bMaskRow',!['off','quant'].includes($('bAnalysis').value))
   show('bOmeRow',$('bOme').checked);show('bFormatRow',$('bOme').checked)
   const zarr=$('bFormat').value==='zarr',codec=$('bOmeCompression')
   codec.querySelector('[value=lzw]').disabled=zarr
   if(zarr&&codec.value==='lzw')codec.value='fast'
   show('bQOpts',$('bQC').checked);show('bGeneralRow',$('bQC').checked)
   txt('bRecipeInfo',plan?'Use the processing and output settings in each imported slide. Choose another template to override them.':
     (modified?'Modified settings. ':'')+'Applies to every slide. H&E runs only for listed companions.')
 }
 function chooseRecipe(t){
   field('bTemplate',t)
   const c=t.startsWith('saved')?templates[Number(t.slice(5))].settings:{...defaultRecipe,...(t==='mask'?{analysis:'quant',story:2}:{})}
   for(const [id,val] of Object.entries({bRotation:c.rotation,bFormat:c.ome_format||'tiff',bMaskCompression:c.mask_compression,bOmeCompression:c.ome_compression,bAnalysis:c.analysis,bDia:c.diameter,bGrid:c.grid,bSize:c.size,bScale:c.story,bCorrection:c.correction,bFit:c.fit}))field(id,val)
   $('bOme').checked=c.ome;$('bQC').checked=c.image_qc;$('bGeneral').checked=!!c.general_qc
   modified=false;show('bNameRow',false);recipeInfo();capacity()
 }
 async function refreshTemplates(opts={}){
   const r=await api('batchTemplates',opts)
   templates=r.items
   $('bTemplate').replaceChildren(new Option('Image QC + story','standard'),new Option('Existing masks + QC + story','mask'),new Option('Use slide settings from JSON','plan'))
   templates.forEach((t,i)=>$('bTemplate').add(new Option(t.name,'saved'+i)))
   chooseRecipe(opts.name&&opts.action==='save'?'saved'+templates.findIndex(t=>t.name===opts.name):'standard')
 }
 $('bTemplate').onchange=()=>chooseRecipe($('bTemplate').value)
 $('bRecipe').oninput=()=>{modified=true;recipeInfo();capacity()}
 $('bSaveTemplate').onclick=()=>{show('bNameRow');$('bPresetName').focus()}
 $('bCancelName').onclick=()=>show('bNameRow',false)
 $('bSaveName').onclick=handle(async()=>{
   const name=clean($('bPresetName')),exists=templates.some(t=>t.name===name)
   if(exists&&!confirm('Replace this saved template?'))return
   await refreshTemplates({action:'save',name,settings:settings(),replace:exists});field('bPresetName','')
 })
 $('bDeleteTemplate').onclick=handle(()=>{
    const name=templates[Number($('bTemplate').value.slice(5))].name
    if(confirm('Remove '+name+' from your saved templates?'))return refreshTemplates({action:'delete',name})
 })
 function schedule(){return {max_parallel:Number($('bSlots').value),memory_gb:Number($('bRam').value)}}
 async function capacity(){
   const ticket=++capTicket
   await pause(160)
   if(ticket!==capTicket)return
   try{
     const rows=withDevice(slides)
     const c=await api('batchCapacity',{schedule:schedule(),slides:rows})
     if(ticket===capTicket)txt('bCapacity','Up to '+c.slots+' at once · '+(c.available_gb??'Unknown')+' GiB available. '+c.reason+'. RAM is an estimate.')
   }catch(e){if(ticket===capTicket)txt('bCapacity',e.message)}
 }
 $('bSlots').onchange=$('bRam').oninput=capacity


 // Keep JSON-only options on each slide when the user corrects a path.
 const basename=p=>String(p||'').split(/[\\/]/).filter(Boolean).pop()||'Select a source'
 const labelKind={project:'Project',stitched:'Stitched / Orion',raw:'Raw tiles'}
 function browseRow(parent,label,obj,key,mode,placeholder='Full local path'){
   const row=el('div','bm-line bm-browse')
   const name=el('label','',label),path=el('input'),pickButton=button('Browse')
   path.value=obj[key]??'';path.placeholder=placeholder;path.setAttribute('aria-label',label)
   path.oninput=()=>{obj[key]=clean(path);if(key!=='path'&&!obj[key])delete obj[key]}
   pick(pickButton,path,mode)
   row.append(name,path,pickButton);parent.append(row)
   return path
 }
 function num(parent,name,obj,key,initial=0){
   const label=el('label','bm-small',name),input=el('input')
   input.type='number';input.min='0';input.value=obj[key]??initial
   input.oninput=()=>{obj[key]=input.valueAsNumber}
   label.append(input);parent.append(label);return label
 }
 function select(parent,name,options,value,update){
   const input=el('select')
   input.setAttribute('aria-label',name)
   for(const [key,label] of Object.entries(options))input.add(new Option(label,key))
   input.value=value;input.onchange=()=>update(input.value);parent.append(input);return input
 }
 function acquisition(parent,slide,obj,index){
   const first=index<0,opts=first?slide.options:obj
   const block=el('div','bm-block'),row=el('div','bm-line')
   block.append(row);parent.append(block)
   row.append(el('b','',first?'Reference':'Append '+(index+1)))
   const selectKind=select(row,'Acquisition type',first?labelKind:{stitched:'Stitched / Orion',raw:'Raw tiles'},
     first?slide.kind:obj.stitched_input?'stitched':'raw',kind=>{
       if(first){
          if(!confirm('Changing input type resets its import options. Continue?')){selectKind.value=slide.kind;return}
          slide.kind=kind;slide.options=kind==='project'?{}:{anchor:0}
       }else obj.stitched_input=kind==='stitched'
       list()
     })
   if(!first||slide.kind!=='project')num(row,'DNA',opts,first?'anchor':'moving_anchor')
   if(!first)row.append(button('Remove',()=>{slide.append.splice(index,1);list()},'bm-link'))
   browseRow(block,'Input',obj,'path',()=>selectKind.value==='stitched')
   if(first&&slide.kind==='stitched'){
     browseRow(block,'Mask',opts,'mask',true,'Optional label TIFF')
     browseRow(block,'Table',opts,'table',true,'Optional matching measurements CSV')
   }
   if(first&&slide.kind!=='project'){
     const line=el('div','bm-line')
     const pixel=el('input');pixel.type='number';pixel.min='0.001';pixel.step='any';pixel.placeholder='Metadata'
     pixel.setAttribute('aria-label','Pixel size in micrometers');pixel.value=opts.pixel??''
     pixel.oninput=()=>{if(pixel.value)opts.pixel=pixel.valueAsNumber;else delete opts.pixel}
     line.append(el('label','','µm/px'),pixel)
     if(slide.kind==='stitched'){
       select(line,'Mask type',{nuclei:'Nuclei',cells:'Cells'},opts.kind||'nuclei',v=>{opts.kind=v})
     }
     block.append(line)
   }
 }
 function editRow(parent,slide,i){
    const row=el('div','bm-line')
    const id=el('input');id.value=slide.id;id.placeholder='Slide ID';id.setAttribute('aria-label','Slide ID')
    id.oninput=()=>{slide.id=clean(id)}
    row.append(el('label','','Slide ID'),id,button('Remove slide',()=>{
      slides.splice(i,1);trial=0;edit=-1;list()
    },'bm-link bm-bad'),button('Done',()=>{edit=-1;list()},'bm-action'))
    parent.append(row,el('p','','Channel numbers start at 0. Use the matching nuclear marker for each cycle.'))
    acquisition(parent,slide,slide,-1)
    slide.append.forEach((a,j)=>acquisition(parent,slide,a,j))
    const h=slide.histology
    if(h){
      const block=el('div','bm-block')
      browseRow(block,'H&E',h,'path',true)
      const row=el('div','bm-line')
      num(row,'IF index',h,'channel')
      select(row,'Section',{same:'Same section',serial:'Serial sections'},h.section||'same',v=>{h.section=v})
      select(row,'H&E fit',{rigid:'Rigid',similarity:'Similarity',affine:'Affine',deformable:'Local refinement'},h.mode||'affine',v=>{h.mode=v})
      row.append(button('Remove',()=>{delete slide.histology;list()},'bm-link'))
      block.append(row);parent.append(block)
    }
    const extra=el('div','bm-line')
    extra.append(button('+ Later acquisition',()=>{
      slide.append.push({path:'',stitched_input:slide.kind!=='raw',moving_anchor:0});list()
    },'bm-link'))
    if(!h)extra.append(button('+ Pair H&E',()=>{
      slide.histology={path:'',channel:slide.options.anchor??0,section:'same',mode:'affine'};list()
    },'bm-link'))
    parent.append(extra)
 }
 function list(){
   const out=$('bList');out.replaceChildren()
   show('bEmpty',!slides.length)
   txt('bCount',slides.length+' slides · '+slides.filter(s=>s.histology).length+' paired')
   for(const [i,s] of slides.entries()){
      s.options??={};s.append??=[]
      const slot=el('div','bm-specimen'+(edit===i?' editing':''))
      const radio=el('input');radio.type='radio';radio.name='bmPilot';radio.checked=i===trial
      radio.setAttribute('aria-label','Select '+s.id+' for one-slide test');radio.title='Select for one-slide test'
      radio.onchange=()=>{trial=i;hint()}
      const top=el('div','bm-line')
      const open=button('',()=>{edit=edit===i?-1:i;list()},'bm-expand')
      open.setAttribute('aria-expanded',edit===i)
      const title=el('div','grow')
      title.append(el('b','',s.id||'Untitled slide'),el('small','',basename(s.path)))
      open.title=s.path;open.append(title,el('span','bm-muted',labelKind[s.kind]))
      if(s.append.length)open.append(el('span','bm-pill',(s.append.length+1)+' inputs'))
      if(s.options.mask)open.append(el('span','bm-pill','Mask'))
      if(s.histology)open.append(el('span','bm-pill he','H&E'))
      open.append(el('span','bm-chevron',edit===i?'−':'+'))
      top.append(radio,open);slot.append(top)
      if(edit===i)editRow(slot,s,i)
      out.append(slot)
   }
   hint();capacity()
 }
 function hint(){
   txt('bHint',slides[trial]?'Test '+slides[trial].id+' separately before the full batch.':'Choose an empty output folder outside your inputs.')
 }
 $('bAdd').onclick=()=>{
   let n=slides.length+1
   while(slides.some(s=>s.id==='Slide-'+n))n++
   edit=slides.length;slides.push({id:'Slide-'+n,kind:'stitched',path:'',options:{anchor:0}})
   list();$('bList').lastChild.scrollIntoView({block:'nearest'})
 }
 async function loadSlides(){
    const path=clean($('bSource')),kind=source
    if(!path)throw Error('Choose an input path first.')
    if(slides.length&&!confirm('Replace the current slide list with these inputs?'))return
    freeze(true);$('bLoad').disabled=true;txt('bHint','Reading input metadata…')
    try{
      const result=await api('batchInputs',{path,kind})
      detach();slides=result.slides
      trial=0;edit=-1
      if(kind==='json')chooseRecipe('plan')
      else if($('bTemplate').value==='plan')chooseRecipe('standard')
      const warnings=result.warnings||[]
      if(!slides.length&&!warnings.length)warnings.push('No slides found. Check your folder or import a sample sheet.')
      show('bWarnings',!!warnings.length);txt('bWarnings',warnings.join('\n'))
      list()
    }finally{freeze(false);$('bLoad').disabled=false;hint()}
 }
 $('bLoad').onclick=handle(loadSlides)
 $('bSource').onkeydown=e=>{if(e.key==='Enter')$('bLoad').click()}
 function withDevice(rows){
   const gpu=$('device').value==='cuda'
   return rows.map(s=>{
     if(settings()===null && (s.options?.device || !gpu || revision))return s
     return {...s,options:{...s.options,device:$('device').value}}
   })
 }
 async function plan(one=false,check=false){
   if(!slides.length)throw Error('Discover a folder, import a sheet or add a slide.')
   return api('batchPlan',{slides:withDevice(one?[slides[trial]]:slides),settings:settings(),device:$('device').value,check})
 }
 $('bCheck').onclick=handle(async()=>{
   txt('bHint','Checking inputs…')
   try{const m=await plan(false,true);txt('bHint','Checked '+m.slides.length+' slides. Review DNA indices and H&E matches.')}
   catch(e){hint();throw e}
 })
 $('bSavePlan').onclick=handle(async()=>{
   const m=await plan();save('batch-plan.json',new Blob([JSON.stringify(m,null,2)],{type:'application/json'}))
 })
 for(const [id,format] of [['bCsv','csv'],['bExcel','xlsx']])$(id).onclick=handle(async()=>{
    const r=await api('batchSheet',{slides,format})
    download('Mosaic-samples.'+format,r.data)
 })
 function secs(n){
   if(n==null)return '—'
   if(n<60)return n.toFixed(n<10?1:0)+' s'
   return Math.floor(n/60)+'m '+Math.floor(n%60)+'s'
 }
 const count=n=>n==null?'—':n.toLocaleString()
 const fmt=(n,m=3)=>n==null?'—':n.toFixed(m)
 const pct=n=>n==null?'—':(n*100).toFixed(1)+'%'
 const stage=n=>({histology:'H&E registration',image_qc:'Image QC',quant:'Quantify',segment:'Segment',open:'Open project',assemble:'Assemble',story:'Mosaic story',ome:'Image export',import:'Import'}[n]||String(n||'').replace('append-','Append '))
 function progress(value,max){
    const bar=el('progress');bar.max=max;bar.value=value;return bar
 }
 function thumb(c,he=false){
   const data=he?c?.he_thumb:c?.if_thumb
   if(!data)return el('span','bm-placeholder',he?'H&E':'IF')
   const img=el('img');img.src='data:image/jpeg;base64,'+data;img.alt=he?'Aligned H&E':c.caption
   img.title=img.alt;return img
 }
 function tag(s){return el('span','bm-pill '+s.status,s.status)}
 function summarize(){
    const rows=run.slides,n=rows.length,done=rows.filter(s=>s.status==='complete').length
    const failed=rows.filter(s=>s.status==='failed').length,active=rows.filter(s=>s.status==='running').length
    const total=rows.reduce((a,s)=>a+s.steps.length,0),complete=rows.reduce((a,s)=>a+s.done.length,0)
    const k=$('bKpis');k.replaceChildren()
    const flagged=rows.filter(s=>cards.get(s.id)?.warnings.length).length
    const fits=rows.filter(s=>cards.get(s.id)?.he).length
    const pairs=tab==='queue'?[['Completed',done+' / '+n],['Active',active],['Failed',failed],['Slides with flags',flagged],['Elapsed',secs(run.elapsed_s)]]:
      [['Slides',n],['Image QC',rows.filter(s=>cards.get(s.id)?.windows).length],['Slides with flags',flagged],['H&E fits',fits],['Failed',failed]]
    for(const [name,value] of pairs){
      const m=el('div');m.append(el('small','',name),el('b',value&&['Slides with flags','Failed'].includes(name)?'bm-alert':'',value))
      k.append(m)
    }
    $('bAll').max=total;$('bAll').value=complete
    txt('bProgress',(busy?'Running':run.status==='running'?'Interrupted or open elsewhere':run.status)+' · '+complete+' / '+total+' stages'+(run.schedule?.slots?' · capacity '+run.schedule.slots:'')+(run.peak_parallel?' · peak '+run.peak_parallel:''))
    txt('bRunPath',run.output+(run.revision?' · revision of '+run.revision.source:''));$('bRunPath').title=run.output
    show('bPause',busy);show('bBack',!busy)
    show('bResume',!busy&&run.status!=='complete')
    txt('bResume',run.status==='failed'?'Retry failed slides':'Resume')
    $('bDownloadCSV').disabled=$('bDownloadHTML').disabled=busy
 }
 function render(){
    if(!run||tab==='setup')return
    summarize()
    window.batchResources?.(run.output,tab,busy)
    const filter=$('bFilter').value,search=clean($('bSearch')).toLowerCase()
    const rows=run.slides.filter(s=>s.id.toLowerCase().includes(search)&&
      (filter==='all'||s.status===filter||filter==='attention'&&cards.get(s.id)?.warnings.length||filter==='he'&&cards.get(s.id)?.he||
       (filter==='pendingQC'?'pending':filter)===decisionState(cards.get(s.id))))
    visible=rows.map(s=>s.id)
    const out=$('bResults'),focus=out.contains(document.activeElement)?document.activeElement.dataset.slide:null
    const pos=out.scrollTop
    out.classList.toggle('bm-cards',tab==='qc')
    out.replaceChildren()
    txt('bShown',rows.length+' shown')
    if(!rows.length)out.append(el('p','','No matching slides.'))
    if(!rows.some(s=>s.id===selected))selected=rows[0]?.id||''
    for(const s of rows){
       const c=cards.get(s.id)
       const row=button('',()=>{selected=s.id;render()},tab==='qc'?'bm-card':'bm-task')
       row.dataset.slide=s.id;row.setAttribute('aria-pressed',selected===s.id)
       const info=el('div','grow'),head=el('div','bm-line')
       head.append(el('b','grow',s.id),tag(s));info.append(head)
       const images=el('div','bm-pair');images.append(thumb(c))
       if(tab==='qc'&&c?.he_thumb)images.append(thumb(c,true))
       row.append(images,info)
       if(tab==='qc'){
         info.append(el('small','',count(c?.channels)+' channels · '+count(c?.objects)+' objects'))
         if(c?.review)info.append(el('small',decisionState(c)==='revisit'?'bm-alert':'','Slide QC · '+c.review.qc+(c.he?'  /  H&E · '+c.review.he:'')))
         if(c?.he)info.append(el('small','','H&E score '+fmt(c.he.score)+' · '+pct(c.he.overlap_fraction)+' overlap'))
         info.append(el('small',c?.warnings.length?'bm-alert':'bm-muted',c?.warnings[0]||(s.error?'Failed · open details':c?.windows?'No image QC flags':'No image QC recorded')))
       }else{
         const message=s.error||s.message||(s.status==='complete'?'Complete':stage(s.current)||'Waiting')
         const line=el('small',s.error?'bm-bad':'',message)
         line.title=message;info.append(line,progress(s.done.length,s.steps.length))
         const metrics=el('div','bm-time')
         metrics.append(el('strong','',secs(s.elapsed_s)),el('small','',s.done.length+' / '+s.steps.length))
         row.append(metrics)
       }
       out.append(row)
       if(focus===s.id)row.focus({preventScroll:true})
    }
    out.scrollTop=pos
    detail(rows.find(s=>s.id===selected))
 }


 function decisionState(c){
    if(!c?.review)return ''
    const r=c.review
    if(r.qc==='revisit'||r.he==='revisit')return 'revisit'
    return r.qc==='approved'&&(!c.he||r.he==='approved')?'approved':'pending'
 }
 function reviewForm(out,s,c){
    const r=c.review, session=epoch
    const query={output:run.output,id:s.id,revision:r.revision}
    const box=el('div','bm-decision')
    box.append(el('h3','bm-rule','Review decision'))
    if(r.saved_utc)box.append(el('small','','Saved '+new Date(r.saved_utc).toLocaleString()+' · revision '+r.count))
    const inputs=el('div','bm-line'),check=el('label','bm-inspected'),inspected=el('input')
    inspected.type='checkbox';inspected.checked=r.he==='approved'
    check.append(inspected,'I inspected native landmarks across this section.')
    function pickState(name,value){
       const l=el('label','grow',name),sel=el('select')
       sel.setAttribute('aria-label',name)
       for(const [key,label] of [['pending','Pending'],['approved','Approved'],['revisit','Revisit']])sel.add(new Option(label,key))
       sel.value=value;l.append(sel);inputs.append(l);return sel
    }
    const qc=pickState('Slide QC',r.qc), he=c.he?pickState('H&E fit',r.he):null
    if(he){
       const sites=el('select'),tools=el('div','bm-line'),panel=el('div')
       sites.setAttribute('aria-label','Native crop location')
       for(const [where,p] of [['Center','55'],['Upper left','22'],['Upper right','82'],['Lower left','28'],['Lower right','88']])sites.add(new Option(where,p))
       const inspect=button('Inspect crop',handle(async()=>{
          inspect.disabled=true
          try{
             const [h,w]=c.shape,[x,y]=[Math.floor(w*Number(sites.value[0])/10),Math.floor(h*Number(sites.value[1])/10)]
             const crop=await api('batchDecision',{...query,op:'crop',x,y})
             const stack=el('div','bm-overlay'),fixed=el('img'),aligned=el('img'),mix=el('input')
             fixed.alt=c.he.marker;aligned.alt='Aligned H&E'
             fixed.src=crop.fixed;aligned.src=crop.aligned;stack.append(fixed,aligned)
             mix.type='range';mix.min=0;mix.max=100;mix.value=50;mix.setAttribute('aria-label','H&E opacity')
             mix.oninput=()=>{aligned.style.opacity=Number(mix.value)/100};mix.oninput()
             panel.replaceChildren(stack,mix,el('small','',c.he.marker+' ↔ H&E · '+crop.rect[2]+' × '+crop.rect[3]+' native pixels'))
          }finally{inspect.disabled=false}
       }))
       sites.onchange=()=>{panel.replaceChildren();inspect.click()}
       tools.append(sites,inspect);box.append(tools,panel)
       if(c.he.section==='serial')box.append(el('p','bm-alert','Serial sections support region comparisons only.'))
    }
    const note=el('textarea'),label=el('label','','Local note · excluded from reports')
    note.value=r.note;note.maxLength=1200;note.rows=2;label.append(note)
    const controls=el('div','bm-line'),status=el('small','bm-story-path')
    status.setAttribute('role','status')
    const exportStory=async()=>{
       status.textContent='Creating paired story…'
       try{
          const result=await api('batchStory',{...query,scale:Number(scale.value)})
          status.textContent='Saved '+result.story
       }catch(e){status.textContent='Story export failed. Your saved decision is unchanged.';throw e}
    }
    const saveDecision=button('Save review',handle(async()=>{
       box.inert=true
       try{
          status.textContent='Saving review…'
          const updated=await api('batchDecision',{...query,qc:qc.value,he:he?.value||'pending',inspected:inspected.checked,note:note.value})
          if(session!==epoch)return
          c.review=updated
          if(c.he)c.he.reviewed=updated.he==='approved'
          render()
       }catch(e){status.textContent='Review not saved.';throw e}
       finally{box.inert=false}
    }),'primary')
    controls.append(saveDecision)
    box.append(inputs,check,label,controls)
    const scale=el('select'),story=button('Export paired story',handle(async()=>{
       box.inert=true
       try{await exportStory()}finally{box.inert=false}
    }),'bm-action')
    if(he){
       const opts=el('div','bm-line')
       scale.setAttribute('aria-label','Paired story downsampling')
       for(const n of [1,2,4,8,16,32,64,128]){
          if(Math.ceil(c.shape[0]/n)*Math.ceil(c.shape[1]/n)<=18000000)scale.add(new Option(n+'×',n))
       }
       if(Array.from(scale.options).some(o=>o.value==='4'))scale.value=4
       opts.append(scale,story);box.append(opts)
    }
    function controlsState(){
       check.hidden=he?.value!=='approved'
       saveDecision.disabled=!check.hidden&&!inspected.checked
       story.disabled=!scale.length||decisionState(c)!=='approved'||qc.value!==r.qc||he?.value!==r.he||!inspected.checked
       story.title='Save both approvals to export a linked IF and H&E story.'
    }
    inputs.onchange=inspected.onchange=controlsState
    controlsState();box.append(status);out.append(box)
 }
 function detail(s){
   const out=$('bDetail'),pos=out.dataset.id===s?.id?out.scrollTop:0
   const c=s&&cards.get(s.id)
   // Background thumbnail fetches for other slides must not erase a draft.
   const stamp=tab==='qc'&&!busy&&c?.review?epoch+'-'+s.id+'-'+c.review.revision:''
   if(stamp&&out.dataset.review===stamp)return
   out.dataset.review=stamp
   out.replaceChildren()
   if(!s)return
   out.dataset.id=s.id
   const header=el('div','bm-line')
   header.append(el('h2','grow',s.id),tag(s));out.append(header)
   function line(label,value){
     const l=el('div','bm-value')
     l.append(el('span','',label),el('b','',value));out.append(l)
   }
   if(s.error)out.append(el('p','bm-bad',s.error))
   if(c?.if_thumb||c?.he_thumb){
     const pair=el('div','bm-pair')
     pair.append(thumb(c))
     if(c.he_thumb)pair.append(thumb(c,true))
     out.append(pair,el('small','',(c.caption||'Reference')+(c.he_thumb?'  /  Aligned H&E':'')))
   }
   if(c?.channels){
     line('Cycles / channels',c.cycles+' / '+c.channels)
     line('Objects',count(c.objects))
     if(c.fields!=null)line('Registration flags',count(c.flagged)+' / '+count(c.fields))
     if(c.loss!=null)line('Peak candidate tissue loss',pct(c.loss))
     if(c.excluded!=null)line('Excluded measurements',count(c.excluded))
   }
   if(c?.he){
     const h=c.he
     out.append(el('h3','bm-rule','H&E · '+(h.reviewed?'Approved':c.review?.he==='revisit'?'Revisit':'Awaiting review')))
     line('Structural score',fmt(h.score))
     line('Overlap',pct(h.overlap_fraction))
     line('Landmark RMS',fmt(h.landmark_rms_px,2)+' thumbnail px')
     out.append(el('p','',h.method+' · '+(h.section==='serial'?'Serial sections':'Same section')+'. Check landmarks across several native crops.'))
   }
   if(c?.windows){
     out.append(el('h3','bm-rule','Image QC · '+c.windows+' windows / marker'))
     if(!c.flagged_channels)out.append(el('small','','No flagged channels in sampled windows.'))
     for(const m of c.markers.filter(m=>m.flags))line(m.marker,m.flags)
   }
   for(const w of c?.warnings||[])out.append(el('p','bm-alert',w))
   for(const w of c?.notes||[])out.append(el('small','',w))
   if(stamp)reviewForm(out,s,c)
   out.append(el('h3','bm-rule','Processing stages'))
   for(const step of s.steps){
     const active=s.current===step&&s.status==='running'
     const secsNow=active&&s.stage_started_at?Math.max(0,Date.now()/1000-s.stage_started_at):null
     line((s.skipped.includes(step)?'↻ ':s.done.includes(step)?'✓ ':active?'● ':'')+stage(step),
       s.skipped.includes(step)?'Reused':active?secs(secsNow):secs(s.timings?.[step]))
   }
   if(!busy&&s.project){
      out.append(button('Open project →',()=>{dlg.close();job('open',{path:s.project,device:$('device').value})},'bm-open primary'))
   }
   for(const key of ['project','story','ome','image_qc','histology']){
     if(!s[key])continue
     out.append(el('small','bm-path',s[key]))
   }
   if(!busy && !pending && ['complete','failed','paused'].includes(run.status)){
     const row=el('div','revisionRow')
     const scope=el('select')
     scope.id='bScope';scope.setAttribute('aria-label','Slides to revise')
     for(const [v,label] of [['one','This slide'],['visible','Filtered slides ('+visible.length+')'],['failed','Failed slides'],['flagged','QC warnings']])scope.add(new Option(label,v))
     const revise=button('Revise…',handle(()=>reviseRows(scope.value,s.id)),'bm-action')
     revise.id='bRevise'
     row.append(scope,revise);out.append(row)
   }
   out.scrollTop=pos
 }
 function detach(){
   revision=null;show('bRev',false);$('bAdd').disabled=false
   txt('bStart','Start batch')
 }
 $('bDetach').onclick=()=>{detach();hint()}
 async function reviseRows(scope,id){
   const source=run.output
   const ids=scope==='one'?[id]:scope==='visible'?visible.slice():scope
   const subset=await api('batchSelect',{output:source,ids})
   if(source!==run?.output||busy)throw Error('The active run changed.')
   const group=run.slides.filter(r=>subset.slides.some(s=>s.id===r.id))
   revision={source}
   slides=subset.slides;trial=0;edit=-1
   const at=$('bRestart')
   at.replaceChildren(new Option('First changed or unfinished stage','auto'),new Option('Entire slide','all'))
   for(const key of group[0].steps)if(group.every(r=>r.steps.includes(key)))at.add(new Option(stage(key),key))
   if(group.every(r=>r.status==='complete'))at.value=group.every(r=>r.steps.includes('image_qc'))?'image_qc':'auto'
   $('bKeep').checked=false
   txt('bParent',group.length+' selected from '+source)
   show('bRev');show('bWarnings',false)
   $('bAdd').disabled=true
   sourceMode('json');chooseRecipe('plan')
   field('bOutput',source.replace(/[\\/]+$/,'')+'-revision-'+Date.now())
   list();view('setup');txt('bStart','Run revision')
   $('bRestart').focus()
 }
 $('bSearch').oninput=$('bFilter').onchange=render
 function reset(){
    epoch++;selected='';run=null;cards.clear();versions.clear()
    field('bFilter','all');field('bSearch','')
 }
 async function refreshCards(){
   if(reading||!run)return
   reading=true
   const now=epoch
   try{
     for(;;){
       const key=s=>s.project+'|'+s.done.length+'|'+s.status
       const targets=run.slides.filter(s=>s.project&&versions.get(s.id)!==key(s)).slice(0,4)
       if(!targets.length)break
       const data=await api('batchCards',{output:run.output,ids:targets.map(s=>s.id)})
       if(now!==epoch)return
       for(const s of targets)versions.set(s.id,key(s))
       for(const c of data.cards)cards.set(c.id,c)
       render()
     }
   }catch(e){if(now===epoch)error(e.message)}
   finally{
      reading=false
      if(now!==epoch&&run)refreshCards()
   }
 }
 function update(data){
    run=data
    if(tab==='setup')view('queue')
    else render()
    refreshCards()
 }
 function freeze(value){
    pending=value
    $('bSetup').inert=value;$('bOutBox').inert=value
    $('bClose').disabled=value||busy
 }
 async function launch(resume=false,one=false){
    if(pending||busy)return
    const originalTab=tab
    let output=resume?run.output:clean($('bOutput'))
    if(!output)throw Error('Choose an empty local output folder first.')
    if(one)output=output.replace(/[\\/]+$/,'')+'-pilot-'+Date.now()
    const d={output,resume,schedule:schedule()}
    let started=false
    freeze(true);txt('bHint','Checking inputs…')
    try{
       if(!resume)d.manifest=await plan(one,true)
       if(!resume&&revision)d.revision={...revision,restart:$('bRestart').value,keep_complete:!one&&$('bKeep').checked}
       await api('batchrun',d)
       started=true;reset()
       if(!one)detach()
       busy=true;freeze(false)
       $('bPause').disabled=false;txt('bPause','Pause after stage')
       // Allow pause immediately, even during the first metadata check.
       run={slides:[],output,status:'running',elapsed_s:0}
       view('queue')
       for(;;){
          const s=await api('status')
          if(!s.running){
             if(s.error)throw Error(s.error)
             busy=false;update(s.batch);break
          }
          try{update(await api('batchstatus',{output}))}
          catch(e){txt('bProgress',s.message||'Preparing inputs…')}
          await pause(700)
       }
    }finally{
       busy=false;freeze(false);hint()
       if(!run?.slides?.length)reset()
       view(!run?'setup':started?tab:originalTab)
    }
 }
 $('bPause').onclick=handle(async()=>{
    await api('batchpause');$('bPause').disabled=true;txt('bPause','Pausing after active stages…')
 })
 $('bStart').onclick=handle(()=>launch())
 $('bTest').onclick=handle(()=>launch(false,true))
 $('bResume').onclick=handle(()=>launch(true))
 $('bBack').onclick=()=>{error();view('setup')}
 async function inspect(){
   const output=clean($('bOutput'))
   if(!output)throw Error('Choose a saved batch folder.')
   const status=await api('batchstatus',{output})
   detach()
   reset()
   if(status.schedule){
     field('bSlots',status.schedule.max_parallel);field('bRam',status.schedule.memory_gb)
   }
   update(status)
 }
 $('bInspect').onclick=handle(inspect)
 for(const format of ['csv','html']){
    const btn=$('bDownload'+format.toUpperCase())
    btn.onclick=handle(async()=>{
      btn.disabled=true
      try{
        const r=await api('batchReport',{output:run.output,format})
        download('Mosaic-cohort-QC.'+format,r.data)
      }finally{btn.disabled=false}
    })
 }
 async function open(){
    error();txt('bDevice',$('device').value.toUpperCase())
    dlg.showModal();if(!$('bTemplate').length)await refreshTemplates()
    if(!run)view('setup')
    else view(tab)
 }
 $('batchOpen').onclick=handle(open)
 window.openBatchManager=handle(async(kind,path)=>{
    await open();view('setup')
    if(kind==='resume'){field('bOutput',path);await inspect()}
    else{sourceMode(kind==='sheet'?'sheet':'json');field('bSource',path);await loadSlides()}
 })
 $('bClose').onclick=()=>dlg.close()
 dlg.oncancel=e=>{if(busy||pending)e.preventDefault()}
 sourceMode('folder');list()
})()
