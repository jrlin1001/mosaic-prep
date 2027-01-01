// Hardware detection is read-only. Only the explicit button starts a download.
;(()=>{
 const btn=document.createElement('button')
 btn.id='gpuSetup'
 btn.type='button'
 btn.title='GPU detection and optional acceleration'
 btn.setAttribute('aria-haspopup','dialog')
 btn.textContent='GPU setup'
 $('device').before(btn)
 const panel=document.createElement('dialog')
 panel.id='gpuPanel'
 panel.setAttribute('aria-labelledby','gpuTitle')
 panel.innerHTML=`<div class="row"><h2 class="grow" id="gpuTitle">GPU acceleration</h2>
 <button id="gpuClose">Close</button></div>
 <div class="gpuCard"><strong id="gpuModel"></strong><div id="gpuMemory"></div></div>
 <p id="gpuReason"></p><p id="gpuData"></p>
 <div id="gpuState" role="status"></div>
 <progress id="gpuProgress" hidden></progress>
 <div class="row"><button class="primary" id="gpuDownload" hidden></button>
 <button id="gpuStop" hidden>Cancel setup</button></div>
 <details id="gpuExtra"><summary>Processing and storage</summary>
 <p>GPU mode accelerates supported registration, illumination correction, Cellpose and marker measurements. Check the inference device in Cell analysis. Batch Manager admits one GPU slide at a time.</p>
 <p>Choose CPU in the toolbar to process without CUDA. For CPU-only startup, launch the Windows executable with <code>--device cpu</code>.</p>
 <small id="gpuPath"></small></details>`
 document.body.append(panel)
 let hw={},timer,requesting=false
 window.setupGPU=a=>{hw=a;btn.textContent=a.cuda?'GPU ready':'GPU setup';btn.title=a.cuda?a.name:'GPU detection and optional acceleration'}
 const bytes=n=>(n/1e9).toFixed(2)+' GB'
 function draw(s){
   const p=s.progress,active=['downloading','extracting','testing'].includes(p.state)
   const offer=s.bundled&&s.build&&!s.installed&&!active&&!s.active
   txt('gpuModel',s.name||hw.name||'CPU mode')
   txt('gpuMemory',[s.memory_mb||hw.memory_mb?((s.memory_mb||hw.memory_mb)/1024).toFixed(1)+' GiB VRAM':'',s.capability?'Compute '+s.capability:'',s.build?'CUDA 12.'+s.build.slice(-1):''].filter(Boolean).join('  ·  '))
   txt('gpuReason',hw.cuda?'CUDA self-test passed. Choose CPU or CUDA GPU in the toolbar.':s.reason||hw.reason||'CPU is available.')
   txt('gpuData',offer||active?'Optional download from PyTorch · '+bytes(s.bytes)+'. Allow 12 GB of free space. Setup verifies the file and tests CUDA before use. No images are uploaded.':s.bundled?'CPU processing is available offline.':hw.cuda?'Source environment with CUDA.':'The source edition uses the PyTorch installed in your environment. See GPU.md for setup.')
   txt('gpuPath',s.target?'Runtime folder · '+s.target:'')
   txt('gpuDownload','Download CUDA '+(s.build?'12.'+s.build.slice(-1):'')+' runtime')
   show('gpuDownload',!!offer);show('gpuStop',active);show('gpuProgress',active)
   txt('gpuState',p.message+(p.state==='downloading'?' '+bytes(p.done)+' / '+bytes(s.bytes):''))
   $('gpuState').classList.toggle('gpuError',p.state==='error')
   $('gpuProgress').max=s.bytes||1;$('gpuProgress').value=p.done
   btn.textContent=active?'GPU '+Math.floor(p.done*100/s.bytes)+'%':hw.cuda?'GPU ready':p.state==='ready'?'Restart Prep':'GPU setup'
   clearTimeout(timer)
   if(active)timer=setTimeout(()=>refresh(),850)
 }
 async function refresh(task='gpuStatus'){
   if(requesting)return
   requesting=true
   try{draw(await api(task,task==='gpuInstall'?{consent:true}:{}))}
   catch(e){txt('gpuState',e.message)}
   finally{requesting=false}
 }
 btn.onclick=()=>{panel.showModal();refresh()}
 $('gpuClose').onclick=()=>panel.close()
 $('gpuDownload').onclick=()=>refresh('gpuInstall')
 $('gpuStop').onclick=()=>refresh('gpuCancel')
})()
