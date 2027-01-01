/* Slide-wide, non-destructive quality checks. A single result drives both
   tissue panes, analysis row subsets, the gallery and the cell inspector. */
'use strict';
function createQc({el,get,toast,manage,onSelect,onGallery,onChange,onOverlay}){
  const panel=el('qcPanel'),filter=el('qcFilter');
  const names={area:'Cell area',dna:'DNA intensity',cycle:'Cycle consistency',roi:'ROI roles'};
  const labels={pass:'Pass',review:'Review',fail:'Fail'};
  const colors={pass:'#56dfb8',fail:'#ff647f',review:'#ffcf5f',none:'#73798b'};
  const bytes=Object.fromEntries(Object.entries(colors).map(([k,c])=>[k,rgb(c)]));
  const fmt=n=>n.toLocaleString('en-US'),set=(id,t)=>el(id).textContent=t;
  panel.innerHTML=`
    <div class="qcLayout">
      <div class="qcList">
        <div class="qcLine"><strong>Checks</strong><span>Flagged</span></div>
        <div id="qcRules"></div>
      </div>
      <div class="qcEdit">
        <div id="qcInputs">
          <div class="qcLine qcFields">
            <label><span id="qcColumnTitle">Column</span><select id="qcColumn"></select></label>
            <label id="qcVs">vs <select id="qcTarget" aria-label="Comparison DNA"></select></label>
            <button id="qcSuggest" title="Suggest limits from median and absolute deviations across this slide">Auto</button>
          </div>
          <div class="qcLine qcLimits">
            <label>Min <input type="number" id="qcLo" step="any"></label>
            <label>Max <input type="number" id="qcHi" step="any"></label>
            <span id="qcUnits"></span>
          </div>
          <div class="qcChart"><canvas id="qcHist" aria-label="Full-slide distribution. Drag either boundary or edit Min and Max."></canvas></div>
          <div class="qcLine qcFoot"><button id="qcFit" aria-pressed="true" title="Toggle fitted and full histogram ranges. All values count for QC.">Fit</button><span id="qcNote"></span><button id="qcMissing" hidden></button></div>
        </div>
        <div id="qcRois" hidden>
          <strong id="qcRoiCount"></strong>
          <div>Include keeps cells in any included area. Exclude removes cells even where regions overlap. Annotation is neutral.</div>
          <button id="qcManage">Manage ROI roles</button>
          <small>Roles apply independently of the Compare checkboxes.</small>
        </div>
      </div>
      <div class="qcResults">
        <div class="qcLine"><strong id="qcTotal"></strong><label><input type="checkbox" checked id="qcPaint"> Overlay</label></div>
        <div id="qcBar"></div>
        <div id="qcTotals"></div>
        <div class="qcLine qcActions"><button id="qcGallery" title="Inspect flagged cells in the gallery">View flagged</button><button id="qcCsv" title="Save QC flags by cell ID as a separate CSV">QC CSV</button></div>
        <small id="qcHint" role="status"></small>
      </div>
    </div>`;
  let config=null,active='area',result=null,dist=null,bins=null,drag=null,fitted=true;
  const checks={},tabs={},counts={},summary={},bars={};
  const column=el('qcColumn'),target=el('qcTarget'),lo=el('qcLo'),hi=el('qcHi'),paint=el('qcPaint');
  const canvas=el('qcHist'),ctx=canvas.getContext('2d');
  const filtered=()=>result&&filter.value!=='all'?result[filter.value]:null;
  const filterName=()=>filter.selectedOptions[0].text;
  function select(ids){
    if(!ids?.size)return;
    onSelect(ids)
  }
  for(const [key,title] of Object.entries(names)){
    const box=checks[key]=document.createElement('input');
    box.type='checkbox';box.id='qcEnable-'+key;box.setAttribute('aria-label','Enable '+title);
    const tab=tabs[key]=document.createElement('button');
    tab.textContent=title;tab.id='qcRule-'+key;
    const count=counts[key]=document.createElement('button');
    count.title='Select all cells flagged by '+title;count.className='qcCount';
    const row=document.createElement('div');row.append(box,tab,count);el('qcRules').append(row);
    tab.onclick=()=>{active=key;render()};
    box.onchange=()=>{
      active=key;config[key].enabled=box.checked;
      calculate();render();if(result&&paint.checked)onOverlay()
    };
    count.onclick=()=>select(result?.flags[key])
  }
  for(const [k,name] of Object.entries(labels)){
    const bar=bars[k]=document.createElement('i');bar.style.backgroundColor=colors[k];el('qcBar').append(bar);
    const button=summary[k]=document.createElement('button');
    button.id='qc-'+k;button.title='Select '+name.toLowerCase()+' cells';button.style.setProperty('--qcColor',colors[k]);
    const label=document.createElement('span');label.textContent=name;
    button.append(label,document.createElement('b'),document.createElement('small'));
    button.onclick=()=>select(result?.[k]);
    el('qcTotals').append(button)
  }
  function resetView(){filter.value='all';paint.checked=true;fitted=true;bins=null;if(config&&!panel.hidden)render()}
  function reset(){
    config=result=dist=drag=bins=null;active='area';resetView();filter.hidden=true;el('qcTab').removeAttribute('data-active')
  }
  function assigned(){return get().rois.filter(r=>r.qcRole==='include'||r.qcRole==='exclude')}
  function init(){
    if(!config){
      config=QcMath.defaults(get().table);
      active=config.area.column?'area':config.dna.column?'dna':'area'
    }
  }
  function rebind(){
    if(!config)return;
    const {table}=get(),{numeric}=QcMath.columns(table),fresh=QcMath.defaults(table);
    for(const k of ['area','dna'])if(!numeric.includes(config[k].column))config[k]=fresh[k];
    const rule=config.cycle;
    if(!numeric.includes(rule.reference)||rule.targets.some(k=>!numeric.includes(k)))config.cycle=fresh.cycle;
    calculate(false);if(!panel.hidden)render()
  }
  function roisChanged(){
    if(!config&&!assigned().length)return;
    init();calculate();if(!panel.hidden)render()
  }
  function calculate(notify=true){
    const {table,rois}=get();
    const any=config.area.enabled||config.dna.enabled||config.cycle.enabled||config.roi.enabled&&assigned().length;
    const next=any&&QcMath.evaluate(table,config,rois);
    result=next?.active?next:null;
    if(!result)filter.value='all';
    filter.hidden=!result;
    el('qcTab').toggleAttribute('data-active',!!result);
    if(!panel.hidden)update();
    if(notify)onChange()
  }
  function open(){init();render()}
  function update(){
    const {table}=get(),n=table.rows.length;
    for(const k in names){
      tabs[k].setAttribute('aria-pressed',String(k===active));
      const enabled=result?.enabled[k];
      checks[k].checked=!!config[k].enabled&&(k!=='roi'||!!assigned().length);
      checks[k].disabled=k==='roi'?!table.xy||!assigned().length:k==='cycle'?!config.cycle.reference||!config.cycle.targets.length:!config[k].column;
      counts[k].textContent=enabled?fmt(result.counts[k]):'–';counts[k].disabled=!enabled||!result.counts[k]
    }
    for(const k in labels){
      const size=result?.[k].size||0,pct=n?100*size/n:0;
      summary[k].disabled=!size;summary[k].children[1].textContent=result?fmt(size):'–';
      summary[k].lastChild.textContent=result?pct.toFixed(1)+'%':'';
      bars[k].style.width=pct+'%'
    }
    set('qcTotal',fmt(n)+' cells · slide');
    paint.disabled=el('qcCsv').disabled=!result;
    el('qcGallery').disabled=!table.xy||!result?.flagged.size;
    set('qcHint',!result?'Enable a check to review cells.':filtered()?'QC filter applies to analysis. Gate writes still cover all rows.':'Select a count or filter analysis beside QC.');
    const missing=active==='roi'?0:dist?.missing||0;
    el('qcMissing').hidden=!missing;el('qcMissing').disabled=!result?.enabled[active];
    set('qcMissing',fmt(missing)+' missing / ≤0');
    el('qcMissing').title='Select every cell missing a usable value, including cells failing another test.';
    draw()
  }
  function render(){
    const {table}=get(),roles=assigned(),r=config[active],cycle=active==='cycle',roi=active==='roi';
    el('qcRois').hidden=!roi;el('qcInputs').hidden=roi;
    drag=null;
    if(roi){
      const inc=roles.filter(r=>r.qcRole==='include').length;
      set('qcRoiCount',fmt(inc)+' included · '+fmt(roles.length-inc)+' excluded');
      el('qcManage').disabled=!table.xy;
      update();return
    }
    const {numeric,dna}=QcMath.columns(table);
    const key=cycle?r.reference:r.column;
    set('qcColumnTitle',cycle?'Ref':'Column');
    column.replaceChildren(new Option('Choose…',''),...numeric.map(k=>new Option(k,k)));
    column.value=key;
    el('qcVs').hidden=!cycle;
    if(cycle){
      const others=dna.filter(k=>k!==key);
      target.disabled=!key;target.replaceChildren(new Option('Choose…',''));
      if(others.length>1)target.add(new Option('All DNA ('+others.length+')','*'));
      for(const k of numeric)if(k!==key)target.add(new Option(k,k));
      target.value=r.targets.length>1?'*':r.targets[0]||''
    }
    dist=QcMath.distribution(table,active,r);
    set('qcUnits',cycle?'Centered ln(ref / target)':active==='dna'?'ln(intensity)':'Area · px²');
    const ready=!!key&&(!cycle||r.targets.length>0);
    el('qcSuggest').disabled=lo.disabled=hi.disabled=!ready||!dist.values.length;
    el('qcFit').hidden=!dist.values.length;
    set('qcNote',!ready?'Choose '+(cycle?'two DNA channels.':'a measurement.') :
      !dist.values.length?'No positive measurements.':cycle?fmt(dist.values.length)+' valid pairs · per-pair medians':
        fmt(dist.values.length)+' positive cells · drag limits');
    lo.value=ready?r.lo:'';hi.value=ready?r.hi:'';
    bins=null;update()
  }
  function suggest(enable=false){
    const r=config[active],d=QcMath.distribution(get().table,active,r);
    Object.assign(r,{lo:d.lo,hi:d.hi});if(enable)r.enabled=true;
    calculate();render()
  }
  column.onchange=()=>{
    const r=config[active];
    if(active==='cycle'){
      const old=r.reference;r.reference=column.value;
      const others=QcMath.columns(get().table).dna.filter(k=>k!==r.reference);
      if(!r.reference)r.targets=[];
      else if(r.targets.length===1&&r.targets[0]===r.reference&&old)r.targets=[old];
      else if(!r.targets.length||r.targets.length>1)r.targets=others;
      if(!r.targets.length)r.enabled=false
    }else{r.column=column.value;if(!r.column)r.enabled=false}
    suggest()
  };
  target.onchange=()=>{
    const r=config.cycle;
    r.targets=target.value==='*'?QcMath.columns(get().table).dna.filter(k=>k!==r.reference):target.value?[target.value]:[];
    if(!r.targets.length||!r.reference)r.enabled=false;
    suggest()
  };
  el('qcSuggest').onclick=()=>suggest(true);
  el('qcManage').onclick=manage;
  el('qcMissing').onclick=()=>select(result?.missing[active]);
  el('qcGallery').onclick=onGallery;
  paint.onchange=()=>{if(paint.checked)onOverlay();else onChange()};
  filter.onchange=()=>{update();onChange()};
  lo.onchange=hi.onchange=()=>{
    const a=lo.valueAsNumber,b=hi.valueAsNumber;
    if(!Number.isFinite(a)||!Number.isFinite(b)||a>b||active==='area'&&a<0){
      toast('Enter valid limits with the lower value first.');render();return
    }
    Object.assign(config[active],{lo:a,hi:b,enabled:true});
    bins=null;calculate()
  };

  // Hold the range steady while dragging even if a handle moves past the data.
  function draw(){
    if(panel.hidden||active==='roi'||!dist)return;
    const w=canvas.clientWidth,h=canvas.clientHeight;
    if(w<40||h<30)return;
    const dpr=Math.min(2,devicePixelRatio||1);
    canvas.width=w*dpr;canvas.height=h*dpr;ctx.scale(dpr,dpr);
    const a=dist.values,r=config[active];
    if(!a.length)return;
    if(!bins){
      // Fit keeps the central 98% plus both handles. Tail observations
      // outside this visual range still enter every QC decision.
      const trim=fitted?Math.floor(a.length*.01):0;
      let left=Math.min(a[trim],r.lo),right=Math.max(a[a.length-1-trim],r.hi);
      const pad=.055*(right-left||1);
      left=active==='area'?Math.max(0,left-pad):left-pad;right+=pad;
      const counts=new Uint32Array(112),range=right-left;
      let outside=0;
      for(const x of a){
        if(x<left||x>right){outside++;continue}
        counts[clamp(Math.floor((x-left)/range*counts.length),0,counts.length-1)]++
      }
      el('qcFit').setAttribute('aria-pressed',String(fitted));
      set('qcFit',fitted?'Fit'+(outside?' · '+fmt(outside)+' outside':''):'Full');
      set('qcNote',active==='cycle'?fmt(a.length)+' pairs':fmt(a.length)+' positive cells');
      el('qcNote').title=active==='cycle'?'Each valid log ratio is centered on its slide median':'Drag either line to set a cutoff';
      bins={left,right,counts,peak:Math.max(...counts)}
    }
    const {left,right,counts,peak}=bins,width=w-26;
    const x=v=>13+width*(v-left)/(right-left);
    const lower=x(r.lo),upper=x(r.hi),base=h-19,step=width/counts.length;
    ctx.fillStyle='#65e4bb0c';ctx.fillRect(lower,0,upper-lower,base);
    ctx.font='10px Interface, sans-serif';ctx.textAlign='center';
    const ticks=w>350?5:3;
    for(let i=0;i<ticks;i++){
      const value=left+(right-left)*i/(ticks-1),u=x(value);
      ctx.fillStyle='#272c3a';ctx.fillRect(u,0,1,base);
      ctx.fillStyle='#aeb8cc';ctx.fillText(String(+value.toPrecision(3)),clamp(u,22,w-22),h-5,43)
    }
    for(let i=0;i<counts.length;i++){
      const u=13+i*step,height=counts[i]?Math.max(1,(base-9)*counts[i]/peak):0;
      ctx.fillStyle=u+step/2<lower||u+step/2>upper?'#eb7187':'#56ceb5';
      ctx.fillRect(u,base-height,step+.25,height)
    }
    for(const u of [lower,upper]){
      ctx.fillStyle='#f3e9ff';ctx.fillRect(u-1,2,2,base-2);
      ctx.beginPath();ctx.moveTo(u-6,1);ctx.lineTo(u+6,1);ctx.lineTo(u,9);ctx.fill()
    }
  }
  el('qcFit').onclick=()=>{fitted=!fitted;bins=null;draw()};
  const valueAt=e=>{
    const rect=canvas.getBoundingClientRect();
    return bins.left+(bins.right-bins.left)*clamp((e.clientX-rect.left-13)/(rect.width-26),0,1)
  };
  function move(e){
    if(!drag||!bins)return;
    const r=config[active],value=valueAt(e);
    const limit=active==='area'?Math.round(value):+value.toFixed(4);
    r[drag]=drag==='lo'?Math.min(limit,r.hi):Math.max(limit,r.lo);
    lo.value=r.lo;hi.value=r.hi;draw()
  }
  canvas.onpointerdown=e=>{
    if(!bins||e.button!==0||!dist?.values.length)return;
    const v=valueAt(e),r=config[active];
    drag=v<(r.lo+r.hi)/2?'lo':'hi';
    canvas.setPointerCapture(e.pointerId);move(e)
  };
  canvas.onpointermove=move;
  canvas.onpointerup=canvas.onlostpointercapture=()=>{
    if(!drag)return;
    drag=null;config[active].enabled=true;calculate()
  };
  new ResizeObserver(draw).observe(canvas);

  el('qcCsv').onclick=()=>{
    if(!result)return;
    const keys=['area','dna','cycle','roi'];
    const rows=['CellID,QC_Area,QC_DNA,QC_Cycle,QC_ROI,QC_Pass,QC_Status,QC_Reason'];
    for(const id of get().table.index.keys()){
      const values=keys.map(k=>result.enabled[k]?+!result.flags[k].has(id):'');
      const reason=(result.reasons.get(id)||'').replace(/^[\s]*[=+@-]/,"'$&").replaceAll('"','""');
      rows.push([id,...values,+result.pass.has(id),labels[result.status.get(id)],'"'+reason+'"'].join(','))
    }
    const link=document.createElement('a');
    link.href=URL.createObjectURL(new Blob([rows.join('\r\n')],{type:'text/csv;charset=utf-8'}));
    link.download='Mosaic-Data-QC.csv';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),10000)
  };
  function layer(){
    if(!result||!paint.checked)return null;
    const allowed=filtered();
    const status=id=>result.status.get(id)||'none';
    return {category:id=>allowed&&!allowed.has(id)?0:status(id)==='pass'?1:status(id)==='fail'?2:status(id)==='review'?3:4,
      positiveOnly:!!allowed,bytes:id=>bytes[status(id)],color:id=>colors[status(id)]}
  }
  function report(){
    if(!result)return null;
    return {filter:filter.value,pass:result.pass.size,review:result.review.size,fail:result.fail.size,
      counts:result.counts,enabled:result.enabled,limits:config,cycleMissing:result.missing.cycle.size}
  }
  return {open,reset,resetView,rebind,roisChanged,layer,filtered,filterName,report,result:()=>result}
}
