// The displayed channels are separately stretched. Positions and edits use native pixels.
;(() => {
 const dlg=$('qc'), canvas=$('qMap'), ctx=canvas.getContext('2d')
 let ref,mov,meta,center,row,report,seq=0,timer,blink,frame=0,waiting=false,last
 const num=(x,n=2)=>x==null?'—':x.toFixed(n)
 const pair=()=>({folder:v.folder,reference:+$('qRef').value,moving:+$('qMov').value})
 let landmarks=[],active=-1,placing=false,lossLayer
 const local=()=>$('qScope').value==='local'
 const draft=()=>local()?{...pair(),points:landmarks.map(p=>({...p})),radius:+$('qRadius').value}:{...pair(),field:$('qScope').value==='tile'?row?.id:null,dx:+$('qDX').value,dy:+$('qDY').value}
 const changed=()=>local()?landmarks.some(p=>Math.hypot(p.dx,p.dy)>=.01):!!(draft().dx||draft().dy)
 function placingMode(value){
   placing=value;txt('qPlace',value?'Click image · cancel':'Place point')
   $('qPlace').classList.toggle('activeBtn',value);$('qPlace').setAttribute('aria-pressed',String(value))
 }
 function choose(index){
   active=index
   const current=landmarks[active]
   $('qPoints').replaceChildren(...landmarks.map((p,i)=>new Option('Point '+(i+1)+' · '+num(p.x,0)+', '+num(p.y,0),i)))
   if(!current)$('qPoints').add(new Option('No points yet',''))
   else $('qPoints').value=index
   offsets(current?.dx||0,current?.dy||0)
   controls();draw()
 }
 function clearPoints(){landmarks=[];placingMode(false);choose(-1)}
 const editable=()=>v.cycles[pair().moving]!==1&&v.cycles[pair().moving]!==v.cycles[pair().reference]
 function message(s=''){txt('qError',s);show('qError',!!s)}
 function progress(s=''){txt('qLoading',s);show('qLoading',!!s)}
 function action(f){return async()=>{if(waiting)return;message();try{await f()}catch(e){message(e.message);progress()}}}
 function controls(){
   show('qEdit',editable());show('qLocked',!editable())
   $('qScope').options[1].disabled=!row||report?.kind!=='tile'
   $('qAuto').disabled=!report||waiting
   show('qLocal',local());show('qKeepBox',!!v.cells)
   txt('qAuto',local()?'Suggest landmarks':'Suggest shift')
   $('qDX').disabled=$('qDY').disabled=local()&&!landmarks[active]
   $('qRemove').disabled=!landmarks[active]
   $('qLoss').disabled=!lossLayer||changed()
   $('qSave').disabled=waiting||!changed()||last!==JSON.stringify(draft())||!editable()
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
   if(lossLayer&&!changed()&&$('qLoss').checked)ctx.drawImage(lossLayer,0,0)
   if(local())landmarks.forEach((p,i)=>{
      const X=(p.x-x)/s,Y=(p.y-y)/s
      ctx.lineWidth=2;ctx.strokeStyle=i===active?'#ffe672':'#c8b5ff'
      if(i===active){ctx.setLineDash([3,5]);ctx.beginPath();ctx.arc(X,Y,Math.max(0,+$('qRadius').value)/s,0,Math.PI*2);ctx.stroke();ctx.setLineDash([])}
      ctx.beginPath();ctx.arc(X,Y,i===active?7:4,0,Math.PI*2);ctx.stroke();ctx.fillStyle='#1e1429';ctx.fill()
   })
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
     let overlay=null
     if(data.loss){overlay=new Image();overlay.src='data:image/png;base64,'+data.loss;await overlay.decode()}
     if(token!==seq)return
     lossLayer=overlay;ref=images[0];mov=images[1];meta=data;last=JSON.stringify(p)
     canvas.width=data.width;canvas.height=data.height
     txt('qZoom',center?'Native crop · '+data.rect.slice(0,2).join(', '):'1 : '+data.scale+' · Click to inspect')
     txt('qDraft',local()?landmarks.length+' landmarks · Preview only. Save to rescan the corrected cycle.':(p.dx||p.dy)?'Preview only · X '+num(p.dx)+'  Y '+num(p.dy)+' px. Table shows saved alignment.':'Preview a translation in native pixels. The table shows the saved alignment.')
     draw();controls()
   }catch(e){if(token===seq)message(e.message)}
   finally{if(token===seq)progress()}
 }
 function offsets(x=0,y=0){$('qDX').value=x;$('qDY').value=y}
 function change(point=null){
   center=point;row=report=meta=lossLayer=null;show('qTissue',false);$('qLoss').checked=false
   $('qKeep').checked=false;clearPoints();ctx.clearRect(0,0,canvas.width,canvas.height)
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
   const loss=report.loss;show('qTissue',!!loss)
   if(loss){
     const box=$('qFractions');box.replaceChildren()
     for(const [k,title,color] of [['candidate','Possible loss','#ff7a8c'],['uncovered','Uncovered','#9cb5ff'],['uncertain','Uncertain','#ffca72']]){
       const el=document.createElement('span');el.style.color=color;el.textContent='● '+title+' '+(loss.reference_samples?num(100*loss.fractions[k],1)+'%':'n/a');box.append(el)
     }
     const c=loss.cell_counts;txt('qCells',c.retained===undefined?'Use Tissue to show the map.':c.candidate.toLocaleString()+' labels with possible loss · '+c.uncovered.toLocaleString()+' uncovered')
     txt('qLossText',loss.warnings.join(' '));txt('qLossFolder',loss.folder)
   }
   txt('qSummary',report.flagged+' / '+report.rows.length+' '+kind+'s flagged')
   txt('qHint','Median residual '+num(report.median_shift)+' px · Select a row to inspect. Arrows show direction, enlarged for visibility.')
   list.replaceChildren();show('qList');show('qReport');txt('qCSV',report.csv)
   function line(el,values){
     for(const value of values){const span=document.createElement('span');span.textContent=value;el.append(span)}
     list.append(el)
   }
   line(document.createElement('div'),[kind==='tile'?'Tile':'Region','NCC','Shift px','Proxy'])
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
     await api(save?'qcrevise':'qcscan',save?{...draft(),reuse:!!v.cells&&$('qKeep').checked,recheck:true}:{...pair(),loss:v.cycles[pair().reference]!==v.cycles[pair().moving]})
     do{
       await new Promise(r=>setTimeout(r,320));state=await api('status');progress(state.message)
     }while(state.running)
     if(state.error)throw Error(state.error)
     if(save){dlg.close();loadView(state.view);$('info').click();txt('heading','Revision saved · recheck registration')}
     else{report=state.qc;window.QCDesk?.record(v,report);row=null;clearPoints();txt('qDetails','');offsets();$('qScope').value='cycle';table()}
   }finally{waiting=false;$('qbody').inert=false;dlg.classList.remove('busy');progress();controls()}
   if(!save)await render()
 }
 function mode(){
   clearInterval(blink);$('qMix').disabled=$('qMode').value==='blink'
   if($('qMix').disabled)blink=setInterval(()=>{frame++;draw()},550)
   draw()
 }
 function openQC(request){
   for(const k of ['qRef','qMov'])$(k).replaceChildren(...v.names.map((n,i)=>new Option(v.cycles[i]+' · '+n,i)))
   $('qRef').value=request?.reference ?? v.anchors[0]
   $('qMov').value=request?.moving ?? (v.anchors.length>1?v.anchors.at(-1):(v.anchor===0?1:0))
   txt('qTitle',v.title);txt('qDevice',v.device.toUpperCase());$('qMode').value='overlay';$('qMix').value=50
   dlg.showModal();mode();change(request?.point)
 }
 $('qcOpen').onclick=action(()=>openQC())
 window.openRegistrationQC=request=>action(()=>openQC(request))()
 $('qClose').onclick=()=>dlg.close()
 dlg.oncancel=e=>{if(waiting)e.preventDefault()}
 dlg.onclose=()=>{++seq;clearInterval(blink);clearTimeout(timer);meta=ref=mov=null}
 $('qRef').onchange=$('qMov').onchange=action(change)
 $('qScan').onclick=action(()=>run(false));$('qSave').onclick=action(()=>run(true))
 $('qFit').onclick=action(()=>{center=null;return render()})
 $('qMode').onchange=mode;$('qMix').oninput=$('qBoxes').onchange=$('qLoss').onchange=draw
 $('qScope').onchange=$('qUndo').onclick=action(()=>{clearPoints();offsets();return render()})
 $('qPlace').onclick=()=>placingMode(!placing)
 $('qRemove').onclick=action(()=>{landmarks.splice(active,1);choose(landmarks.length-1);return render()})
 $('qPoints').onchange=()=>choose(+$('qPoints').value)
 $('qRadius').onchange=action(render)
 $('qAuto').onclick=action(async()=>{
   const p=draft(),a=await api('qcsuggest',{...p,local:local()})
   if(!dlg.open||JSON.stringify(p)!==JSON.stringify(draft()))return
   if(local()){landmarks=a.points;placingMode(false);choose(0)}
   else offsets(+a.dx.toFixed(3),+a.dy.toFixed(3))
   await render()
 })
 $('qDX').oninput=$('qDY').oninput=()=>{
   if(local()&&landmarks[active]){landmarks[active].dx=+$('qDX').value;landmarks[active].dy=+$('qDY').value}
   ++seq;last=null;controls();clearTimeout(timer);message()
   timer=setTimeout(render,240)
 }
 canvas.onclick=e=>{
   if(!meta||waiting)return
   const b=canvas.getBoundingClientRect(),w=meta.width,h=meta.height,f=Math.min(b.width/w,b.height/h)
   const x=(e.clientX-b.left-(b.width-w*f)/2)/f,y=(e.clientY-b.top-(b.height-h*f)/2)/f
   if(x<0||x>w||y<0||y>h)return
   const X=Math.min(v.w-1,Math.round(meta.rect[0]+x*meta.scale)),Y=Math.min(v.h-1,Math.round(meta.rect[1]+y*meta.scale))
   if(local()&&placing){landmarks.push({x:X,y:Y,dx:0,dy:0});placingMode(false);choose(landmarks.length-1)}
   else center=[X,Y]
   message();render()
 }
})()
