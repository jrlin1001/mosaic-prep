// The displayed channels are separately stretched. Positions and edits use native pixels.
;(() => {
 const dlg=$('qc'), canvas=$('qMap'), ctx=canvas.getContext('2d')
 let ref,mov,meta,center,row,report,seq=0,timer,blink,frame=0,waiting=false,last
 const num=(x,n=2)=>x==null?'—':x.toFixed(n)
 const pair=()=>({folder:v.folder,reference:+$('qRef').value,moving:+$('qMov').value})
 const draft=()=>({...pair(),field:$('qScope').value==='tile'?row?.id:null,dx:+$('qDX').value,dy:+$('qDY').value})
 const editable=()=>v.cycles[pair().moving]!==1&&v.cycles[pair().moving]!==v.cycles[pair().reference]
 function message(s=''){txt('qError',s);show('qError',!!s)}
 function progress(s=''){txt('qLoading',s);show('qLoading',!!s)}
 function action(f){return async()=>{if(waiting)return;message();try{await f()}catch(e){message(e.message);progress()}}}
 function controls(){
   show('qEdit',editable());show('qLocked',!editable())
   $('qScope').options[1].disabled=!row||report?.kind!=='tile'
   $('qAuto').disabled=!report||waiting
   $('qSave').disabled=waiting||!(draft().dx||draft().dy)||last!==JSON.stringify(draft())||!editable()
   $('qScan').disabled=waiting||pair().reference===pair().moving
   $('qClose').disabled=waiting
 }
 function draw(){
   if(!meta||!dlg.open)return
   let {width:w,height:h,scale:s,rect:[x,y]}=meta, mix=+$('qMix').value/100,mode=$('qMode').value
   ctx.globalAlpha=1;ctx.globalCompositeOperation='source-over'
   ctx.fillStyle='#020306';ctx.fillRect(0,0,w,h)
   if(mode==='split'){
     ctx.drawImage(ref,0,0)
     ctx.save();ctx.beginPath();ctx.rect(w*mix,0,w,h);ctx.clip();ctx.drawImage(mov,0,0);ctx.restore()
     ctx.fillStyle='#eee';ctx.fillRect(w*mix,0,2,h)
   }else if(mode==='blink'){ctx.drawImage(frame%2?ref:mov,0,0)}
   else{
     ctx.globalCompositeOperation='lighter'
     ctx.globalAlpha=Math.min(1,2*(1-mix));ctx.drawImage(ref,0,0)
     ctx.globalAlpha=Math.min(1,2*mix);ctx.drawImage(mov,0,0)
   }
   ctx.globalAlpha=1;ctx.globalCompositeOperation='source-over'
   if(report&&$('qBoxes').checked)for(const r of report.rows){
     const l=(r.x-x)/s,t=(r.y-y)/s,rw=r.w/s,rh=r.h/s,sel=r===row
     ctx.strokeStyle=sel?'#fff':r.flag?'#ffae60':'#78e6ceaa';ctx.lineWidth=sel?3:1.5
     ctx.strokeRect(l,t,rw,rh)
     if(rw>35){
       ctx.fillStyle='#0b0d19df';ctx.fillRect(l+2,t+2,36,20)
       ctx.fillStyle=r.flag?'#ffd495':'#bdfaea';ctx.font='bold 13px sans-serif'
       ctx.fillText((r.flag?'! ':'')+(r.id+1),l+5,t+17)
     }
     if(r.reliable&&r.shift>0.5){
       const a=Math.atan2(r.dy,r.dx),d=Math.min(Math.min(rw,rh)*.4,8+r.shift*5)
       const x0=l+rw/2,y0=t+rh/2,X=x0+d*Math.cos(a),Y=y0+d*Math.sin(a)
       ctx.beginPath();ctx.moveTo(x0,y0);ctx.lineTo(X,Y)
       for(const k of [-.55,.55]){ctx.moveTo(X,Y);ctx.lineTo(X-7*Math.cos(a+k),Y-7*Math.sin(a+k))}ctx.stroke()
     }
   }
 }
 async function plane(b64,first){
   const im=new Image();im.src='data:image/png;base64,'+b64;await im.decode()
   const c=document.createElement('canvas');c.width=im.width;c.height=im.height
   const g=c.getContext('2d');g.drawImage(im,0,0);g.globalCompositeOperation='multiply'
   g.fillStyle=first?'#00d9ff':'#ff407d';g.fillRect(0,0,c.width,c.height)
   return c
 }
 async function render(){
   clearTimeout(timer)
   const token=++seq,p=draft()
   last=null;controls();progress('Rendering…')
   try{
     const data=await api('qcpreview',{...p,point:center})
     if(token!==seq)return
     const images=await Promise.all([plane(data.reference,true),plane(data.moving,false)])
     if(token!==seq)return
     ref=images[0];mov=images[1];meta=data;last=JSON.stringify(p)
     canvas.width=data.width;canvas.height=data.height
     txt('qZoom',center?'Native crop · '+data.rect.slice(0,2).join(', '):'1 : '+data.scale+' · Click to inspect')
     txt('qDraft',(p.dx||p.dy)?'Preview only · X '+num(p.dx)+'  Y '+num(p.dy)+' px. Table shows saved alignment.':'Preview a translation in native pixels. The table shows the saved alignment.')
     draw();controls()
   }catch(e){if(token===seq)message(e.message)}
   finally{if(token===seq)progress()}
 }
 function offsets(x=0,y=0){$('qDX').value=x;$('qDY').value=y}
 function change(){
   center=row=report=meta=null;ctx.clearRect(0,0,canvas.width,canvas.height)
   offsets();$('qScope').value='cycle'
   show('qList',false);show('qReport',false);txt('qDetails','')
   txt('qSummary','Alignment check')
   txt('qHint','Choose corresponding markers. Scan to estimate local shifts. Cyan and pink edges separate where features differ.')
   render()
 }
 function select(r){
   row=r
   for(const el of $('qList').querySelectorAll('button'))el.classList.toggle('current',+el.dataset.i===r.id)
   txt('qDetails',(r.reason||'Matched')+(r.reliable?' · X '+num(r.dx)+'  Y '+num(r.dy)+' px':' · No dependable shift'))
   if($('qScope').value==='tile')offsets()
   const [x,y,w,h]=r.sample||[r.x,r.y,r.w,r.h]
   center=[x+w/2,y+h/2];render()
 }
 function table(){
   const list=$('qList'),kind=report.kind
   txt('qSummary',report.flagged+' / '+report.rows.length+' '+kind+'s flagged')
   txt('qHint','Median residual '+num(report.median_shift)+' px · Select a row to inspect. Arrows show direction, enlarged for visibility.')
   list.replaceChildren();show('qList');show('qReport');txt('qCSV',report.csv)
   function line(el,values){
     for(const value of values){const span=document.createElement('span');span.textContent=value;el.append(span)}
     list.append(el)
   }
   line(document.createElement('div'),[kind==='tile'?'Tile':'Region','NCC','Shift px','Loss'])
   for(const r of [...report.rows].sort((a,b)=>Number(b.flag)-Number(a.flag)||a.id-b.id)){
     const b=document.createElement('button');b.dataset.i=r.id;b.title=r.reason||'Inspect region'
     b.classList.toggle('flag',!!r.flag);b.onclick=action(()=>select(r))
     line(b,[(r.flag?'! ':'')+(r.id+1),num(r.ncc),num(r.shift),r.loss==null?'—':num(100*r.loss,1)+'%'])
   }
   list.scrollTop=0;controls();draw()
 }
 async function run(save){
   if(save&&(last!==JSON.stringify(draft())||!editable()))throw Error('Wait for the preview to finish.')
   clearTimeout(timer);++seq;waiting=true;controls();dlg.classList.add('busy');$('qbody').inert=true
   try{
     progress(save?'Saving revision…':'Evaluating fields…')
     await api(save?'qcrevise':'qcscan',save?draft():pair())
     do{
       await new Promise(r=>setTimeout(r,320));state=await api('status');progress(state.message)
     }while(state.running)
     if(state.error)throw Error(state.error)
     if(save){dlg.close();loadView(state.view);$('info').click();txt('heading','Revision saved · recheck registration')}
     else{report=state.qc;row=null;txt('qDetails','');offsets();$('qScope').value='cycle';table()}
   }finally{waiting=false;$('qbody').inert=false;dlg.classList.remove('busy');progress();controls()}
   if(!save)await render()
 }
 function mode(){
   clearInterval(blink);$('qMix').disabled=$('qMode').value==='blink'
   if($('qMix').disabled)blink=setInterval(()=>{frame++;draw()},550)
   draw()
 }
 $('qcOpen').onclick=action(()=>{
   for(const k of ['qRef','qMov'])$(k).replaceChildren(...v.names.map((n,i)=>new Option(v.cycles[i]+' · '+n,i)))
   $('qRef').value=v.anchors[0];$('qMov').value=v.anchors.length>1?v.anchors.at(-1):(v.anchor===0?1:0)
   txt('qTitle',v.title);txt('qDevice',v.device.toUpperCase());$('qMode').value='overlay';$('qMix').value=50
   dlg.showModal();mode();change()
 })
 $('qClose').onclick=()=>dlg.close()
 dlg.oncancel=e=>{if(waiting)e.preventDefault()}
 dlg.onclose=()=>{++seq;clearInterval(blink);clearTimeout(timer);meta=ref=mov=null}
 $('qRef').onchange=$('qMov').onchange=action(change)
 $('qScan').onclick=action(()=>run(false));$('qSave').onclick=action(()=>run(true))
 $('qFit').onclick=action(()=>{center=null;return render()})
 $('qMode').onchange=mode;$('qMix').oninput=$('qBoxes').onchange=draw
 $('qScope').onchange=$('qUndo').onclick=action(()=>{offsets();return render()})
 $('qAuto').onclick=action(async()=>{
   const p=draft(),a=await api('qcsuggest',p)
   if(!dlg.open||JSON.stringify(p)!==JSON.stringify(draft()))return
   offsets(+a.dx.toFixed(3),+a.dy.toFixed(3));await render()
 })
 $('qDX').oninput=$('qDY').oninput=()=>{
   ++seq;last=null;controls();clearTimeout(timer);message()
   timer=setTimeout(render,240)
 }
 canvas.onclick=e=>{
   if(!meta||waiting)return
   const b=canvas.getBoundingClientRect(),w=meta.width,h=meta.height,f=Math.min(b.width/w,b.height/h)
   const x=(e.clientX-b.left-(b.width-w*f)/2)/f,y=(e.clientY-b.top-(b.height-h*f)/2)/f
   if(x<0||x>w||y<0||y>h)return
   center=[meta.rect[0]+x*meta.scale,meta.rect[1]+y*meta.scale];render()
 }
})()
