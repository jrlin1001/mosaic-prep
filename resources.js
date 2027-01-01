// Queue telemetry runs independently of status polling and never blocks a job.
;(() => {
 const dlg=document.getElementById('batchDialog')
 const monitor=document.createElement('section')
 monitor.id='bResources'
 monitor.setAttribute('aria-label','Computer usage and estimated remaining work')
 monitor.hidden=true
 document.getElementById('bKpis').after(monitor)
 let output='',busy=false,timer=0,ticket=0

 function node(tag,text){
   const n=document.createElement(tag)
   n.textContent=text
   return n
 }
 function size(n){
   if(n==null)return '—'
   for(const unit of ['B','KiB','MiB','GiB','TiB']){
     if(n<1024||unit==='TiB')return Number(n.toFixed(n<10?1:0))+' '+unit
     n/=1024
   }
 }
 const percent=n=>n==null?'—':Math.round(n)+'%'
 function time(n){
   if(n==null)return '—'
   if(n<1)return '<1 s'
   if(n<60)return Math.ceil(n)+' s'
   if(n<3600)return Math.round(n/60)+' min'
   return Number((n/3600).toFixed(1))+' h'
 }
 function refresh(r){
   const meters=node('div','')
   meters.className='br-meters'
   function meter(name,value,amount,description){
     const cell=node('div','')
     cell.append(node('span',name),node('b',value))
     cell.title=description
     if(amount!=null){
        const track=node('div',''),bar=node('i','')
        bar.style.width=Math.max(0,Math.min(amount,100))+'%'
        track.append(bar);cell.append(track)
     }
     meters.append(cell)
   }
   meter('CPU',percent(r.cpu),r.cpu,'All processors on this computer')
   meter('RAM',percent(r.ram_percent),r.ram_percent,size(r.ram_free)+' available of '+size(r.ram_total))
   const free=r.disk_total?100*r.disk_free/r.disk_total:null
   meter('Disk free',size(r.disk_free),free,'Free space on the '+size(r.disk_total)+' output volume.')
   const gpu=r.gpus[0]
   if(gpu){
     const vram=g=>g.total_mib?size(g.used_mib*1048576)+' / '+size(g.total_mib*1048576):'—'
     const describe='System usage includes other applications.\n'+r.gpus.map(g=>'GPU '+g.index+' · '+percent(g.percent)+' · '+vram(g)).join('\n')
     meter('GPU '+gpu.index,percent(gpu.percent),gpu.percent,describe)
     meter('VRAM used',gpu.total_mib?size(gpu.used_mib*1048576):'—',gpu.total_mib?100*gpu.used_mib/gpu.total_mib:null,describe)
   }else meter('GPU','—',null,'NVIDIA telemetry unavailable on this computer.')
   const e=r.estimate
   const warn=r.disk_free!=null&&e.output_bytes!=null&&e.output_bytes>=r.disk_free
   const note=node('small','')
   let message='System usage'
   if(e.remaining){
     const stats=[]
     if(busy&&e.seconds!=null)stats.push(time(e.seconds))
     if(e.output_bytes!=null)stats.push(size(e.output_bytes)+' output')
     message=stats.length?'Est. remaining '+stats.join(' · ')+' based on '+e.sample+' slide'+(e.sample!==1?'s':''):'Waiting for comparable slides'
   }
   if(warn){
     note.className='bm-alert'
     message='Check disk space · '+message
   }
   note.textContent=message
   note.title='Usage includes other applications. Estimates use average stage times and output sizes from up to eight completed slides and the observed peak concurrency. Large slides, retries and temporary files may require more time or space.'
   monitor.replaceChildren(meters,note)
 }
 function visible(){
   return dlg.open&&!document.getElementById('bLive').hidden&&!monitor.hidden
 }
 function stop(){
   clearTimeout(timer)
   ticket++
   output=''
   monitor.hidden=true
 }
 async function poll(id){
   if(id!==ticket)return
   if(!visible())return stop()
   if(document.visibilityState!=='hidden'){
     try{
       const result=await api('batchResources',{output})
       if(id!==ticket)return
       refresh(result)
     }catch{
       if(id!==ticket)return
       monitor.replaceChildren(node('small','System usage unavailable. Retrying…'))
     }
   }
   timer=setTimeout(()=>poll(id),busy?2500:8000)
 }
 window.batchResources=(path,tab,running=true)=>{
   if(tab!=='queue'||!path)return stop()
   if(output===path&&busy===running)return
   stop()
   busy=running
   output=path
   monitor.hidden=false
   monitor.replaceChildren(node('small','Checking system usage…'))
   poll(ticket)
 }
 dlg.addEventListener('close',stop)
})()
