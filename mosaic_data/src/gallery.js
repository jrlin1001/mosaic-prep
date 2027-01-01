/* The gallery reads small, registered image crops from the current tissue
   source. It never resamples a screenshot or changes the detail camera. */
'use strict';
function createGallery({el,get,onPick,toast}){
  const dialog=document.createElement('dialog'),pageSize=25;
  dialog.id='gallery';dialog.setAttribute('aria-labelledby','galleryTitle');
  dialog.innerHTML=`
    <div class="line heading">
      <h2 id="galleryTitle">Cell gallery</h2>
      <div id="galleryChannels" aria-label="Visible channels"></div>
      <button id="galleryDone">Done</button>
    </div>
    <div class="galleryTools">
      <select id="gallerySource" aria-label="Cells to show"></select>
      <label>Field <select id="galleryField" title="Width of each tissue crop"></select></label>
      <label><input type="checkbox" id="galleryOutline" checked> Outline</label>
      <button id="galleryShuffle" title="Draw a new random sample without replacement">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h3c5 0 7 12 12 12h3m-4-4 4 4-4 4M3 18h3c2 0 3-2 4-3m4-6c1-2 2-3 4-3h3m-4-4 4 4-4 4"/></svg>Shuffle
      </button>
    </div>
    <div id="galleryGrid" aria-busy="false"></div>
    <div class="line galleryFooter">
      <small id="galleryInfo"></small>
      <button id="galleryPrev" aria-label="Previous page"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m15 5-7 7 7 7"/></svg></button>
      <span id="galleryPage" aria-live="polite"></span>
      <button id="galleryNext" aria-label="Next page"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 5 7 7-7 7"/></svg></button>
    </div>`;
  document.body.append(dialog);
  const source=el('gallerySource'),grid=el('galleryGrid'),info=el('galleryInfo');
  const field=el('galleryField'),outline=el('galleryOutline'),button=el('galleryButton');
  const number=n=>n.toLocaleString('en-US');
  const labels={pass:'Pass',review:'Review',fail:'Fail'};
  let state,ids=[],start=0,hidden=0,revision=0;
  function refresh(){
    const {image,table,g}=get();
    button.disabled=!image||!table.xy;
    button.title=button.disabled?'The cell gallery requires centroid columns':'Inspect up to 25 cells at a time';
    if(dialog.open&&(state.image!==image||state.table!==table||state.g!==g))dialog.close()
  }
  function open(requested){
    const s=get(),{image,g,table,selected,rows,layers,qc}=s;
    if(!image||!table.xy){toast('The cell gallery requires centroid columns.');return}
    state=s;
    const options=[];
    function add(name,label,count){
      const o=new Option(label+' · '+number(count),name);
      o.disabled=!count;options.push(o)
    }
    if(selected.size)add('selected','Selected',selected.size);
    if(rows!==table.rows)add('scope','In scope',rows.length);
    add('all','All cells',table.rows.length);
    if(qc?.active){
      add('flagged','QC flagged',qc.flagged.size);
      for(const [key,label] of Object.entries(labels))add(key,'QC '+label.toLowerCase(),qc[key].size)
    }
    source.replaceChildren(...options);
    if(options.some(o=>o.value===requested))source.value=requested;
    const legend=el('galleryChannels');
    legend.replaceChildren();
    layers.forEach((layer,i)=>{
      if(!layer.on||!layer.gain)return;
      const span=document.createElement('span');
      span.textContent=image.channels[i].name;
      span.style.setProperty('--ink',layer.color);
      legend.append(span)
    });
    if(!legend.childElementCount)legend.textContent='No visible channels';
    legend.title=[...legend.children].map(c=>c.textContent).join(', ');
    const index=field.selectedIndex;
    const sizes=image.mpp?[20,40,80]:[32,64,128];
    field.replaceChildren(...sizes.map(n=>new Option(n+(image.mpp?' µm':' px'),n/(image.mpp||g.kx))));
    field.selectedIndex=index<0?1:index;
    outline.disabled=!s.reader;
    outline.parentElement.title=s.reader?'Trace the central '+s.mask+' using the original segmentation mask':'Open a segmentation mask for outlines';
    if(!dialog.open)dialog.showModal();
    populate()
  }
  function populate(){
    const {selected,rows,table,g,qc}=state,key=source.value;
    const candidates=key==='all'?table.index.keys():key==='scope'?rows.map(r=>r[table.key]):
      key==='selected'?selected:qc[key];
    ids=[];hidden=0;
    for(const id of candidates){
      const row=table.index.get(id),x=row?.[table.xi],y=row?.[table.yi];
      if(Number.isFinite(x)&&Number.isFinite(y)&&g.contains(x+.5,y+.5))ids.push(id);
      else hidden++
    }
    start=0;
    // Avoid presenting a contiguous strip of tissue when IDs follow scan order.
    if(ids.length>pageSize)shuffle();
    else render()
  }
  function shuffle(){
    for(let i=ids.length-1;i>0;i--){
      const j=Math.floor(Math.random()*(i+1));
      [ids[i],ids[j]]=[ids[j],ids[i]]
    }
    start=0;render()
  }
  function describe(message){
    info.textContent=message;info.title=message
  }
  function hint(){
    describe(hidden?number(hidden)+' outside the image or missing centroids':
      grid.querySelector('[data-error]')?'Some crops or outlines are unavailable':
      ids.length?'Choose a cell to locate it on the tissue.':'No cells in this group.')
  }
  function render(){
    const token=++revision,s=state,end=Math.min(ids.length,start+pageSize);
    const active=()=>dialog.open&&token===revision;
    const showMask=outline.checked&&!!s.reader;
    el('galleryPrev').disabled=start===0;
    el('galleryNext').disabled=end===ids.length;
    el('galleryShuffle').disabled=ids.length<=pageSize;
    el('galleryPage').textContent=ids.length?number(start+1)+'–'+number(end)+' of '+number(ids.length):'0 cells';
    grid.replaceChildren();grid.classList.toggle('few',ids.length<=4);hint();
    const jobs=[];
    for(const id of ids.slice(start,end)){
      const tile=document.createElement('button'),canvas=document.createElement('canvas');
      const status=s.qc?.status?.get(id),reason=s.qc?.reasons?.get(id);
      const description=['Cell '+id,labels[status],reason].filter(Boolean).join(' · ');
      tile.dataset.cell=id;
      tile.title=description;
      tile.setAttribute('aria-label','Locate '+description);
      if(status)tile.dataset.qc=status;
      const tag=document.createElement('span');
      tag.textContent=id;
      tile.append(canvas,tag);grid.append(tile);
      tile.onclick=()=>{dialog.close();onPick(id)};
      tile.onfocus=tile.onmouseenter=()=>describe(tile.title);
      tile.onblur=tile.onmouseleave=hint;
      const row=s.table.index.get(id),[x,y]=s.g.image(row[s.table.xi]+.5,row[s.table.yi]+.5);
      jobs.push({id,tile,canvas,x,y})
    }
    if(!jobs.length){
      grid.textContent='No cells with centroids in this image.';
      grid.setAttribute('aria-busy','false');return
    }
    grid.setAttribute('aria-busy','true');
    const side=+field.value;
    const span=side*(Math.abs(Math.cos(s.angle))+Math.abs(Math.sin(s.angle)));
    const pixels=Math.min(448,Math.ceil(jobs[0].tile.clientWidth*Math.max(1.5,devicePixelRatio||1)));
    const scale=pixels/side;
    const drawer=s.image.galleryDrawer();
    for(const job of jobs){
      job.canvas.width=job.canvas.height=pixels;
      job.ctx=job.canvas.getContext('2d',{alpha:false});
      job.matrix=new DOMMatrix().translate(pixels/2,pixels/2).scale(s.fx,s.fy)
        .rotate(s.angle*180/Math.PI).scale(scale).translate(-job.x,-job.y)
    }
    function error(job,message){
      job.tile.dataset.error='';job.tile.title+=' · '+message
    }
    // Only one crop owns the tile queue at a time. Share the decoded planes
    // with the detail view, keeping stale async callbacks off newer pages.
    let i=0,scheduled=false;
    function schedule(){
      if(active()&&!scheduled){scheduled=true;requestAnimationFrame(paint)}
    }
    function paint(){
      scheduled=false;
      if(!active())return;
      const since=performance.now();
      while(i<jobs.length){
        const job=jobs[i],{x,y,ctx,matrix}=job;
        ctx.save();ctx.setTransform(matrix);
        if(s.focused)ctx.filter='grayscale(1)';
        const view={x:x-span/2,y:y-span/2,w:span,h:span,scale};
        const draw=drawer(ctx,view,s.layers,schedule);
        ctx.restore();
        if(draw.waiting)return;
        if(draw.missing)error(job,s.image.galleryError||'Missing image tile');
        i++;
        if(performance.now()-since>9){schedule();return}
      }
      if(showMask)outlines();
      else complete()
    }
    async function outlines(){
      for(const job of jobs){
        if(!active())return;
        try{
          if(!await trace(job,s.g,s.reader,span))error(job,'No matching label')
        }catch{error(job,'Mask unavailable')}
      }
      if(active())complete()
    }
    function complete(){
      grid.setAttribute('aria-busy','false');hint()
    }
    schedule()
  }
  // Follow the target label only. Read in original mask pixels, independently
  // of preview resolution, and transform all four edge directions to screen.
  async function trace({x,y,id,ctx,matrix,canvas},g,reader,span){
    const [a,b]=g.mask(x-span/2,y-span/2),[u,v]=g.mask(x+span/2,y+span/2);
    const step=Math.max(1,Math.ceil(Math.max(u-a,v-b)/512));
    const left=Math.max(g.x,Math.floor(a)-step),top=Math.max(g.y,Math.floor(b)-step);
    const w=Math.min(g.x+g.w,Math.ceil(u)+step)-left,h=Math.min(g.y+g.h,Math.ceil(v)+step)-top;
    const labels=await reader.read(left,top,w,h,step),stride=Math.ceil(w/step);
    const path=new Path2D();
    let found=false;
    for(let k=0;k<labels.length;k++){
      if(labels[k]!==id)continue;
      found=true;
      const i=k%stride,j=Math.floor(k/stride);
      if(!i||labels[k-1]!==id){path.moveTo(i,j);path.lineTo(i,j+1)}
      if(i===stride-1||labels[k+1]!==id){path.moveTo(i+1,j);path.lineTo(i+1,j+1)}
      if(labels[k-stride]!==id){path.moveTo(i,j);path.lineTo(i+1,j)}
      if(labels[k+stride]!==id){path.moveTo(i,j+1);path.lineTo(i+1,j+1)}
    }
    if(!found||!canvas.clientWidth)return false;
    const transform=matrix.translate(...g.image(left,top)).scale(step/g.kx,step/g.ky);
    const outlinePath=new Path2D();
    outlinePath.addPath(path,transform);
    const unit=canvas.width/canvas.clientWidth;
    ctx.lineCap='round';ctx.lineWidth=2.6*unit;ctx.strokeStyle='#080913b8';ctx.stroke(outlinePath);
    ctx.lineWidth=1.15*unit;ctx.strokeStyle='#ffe688';ctx.stroke(outlinePath);
    return true
  }
  button.onclick=()=>open();
  el('galleryDone').onclick=()=>dialog.close();
  el('galleryPrev').onclick=()=>{start-=pageSize;render()};
  el('galleryNext').onclick=()=>{start+=pageSize;render()};
  el('galleryShuffle').onclick=shuffle;
  source.onchange=populate;
  field.onchange=outline.onchange=render;
  dialog.onclose=()=>{
    if(dialog.open)return;
    revision++;state=null;ids=[];grid.replaceChildren()
  };
  return {open,refresh}
}
