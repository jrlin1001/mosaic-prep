'use strict';
// A record session holds thresholds, never a derived measurement table. Only
// the explicit transfer in Apply gates can pass a selection to the manager.
function createGateRecords({dialog,get,onEdit,refresh,draw,notice,download,toast,apply,canReplace}){
  const $=id=>document.getElementById(id);
  dialog.querySelector('.heading').insertAdjacentHTML('afterend',`
    <div class="line" id="gmModes">
      <button id="gmApplied" aria-pressed="true">Apply gates</button>
      <button id="gmRecord" aria-pressed="false">Record only</button>
      <small id="gmModeInfo"></small>
    </div>
    <div id="recTransfer" hidden>
      <div class="line"><span id="recSummary"></span><button id="gmConfirmSelected">Apply selected</button></div>
    </div>
    <section id="recordPanel" hidden>
      <div class="line recFields">
        <label>Slide<select id="recSlide"></select></label>
        <input id="recName" aria-label="New slide name" placeholder="New slide name">
        <button id="recAdd">Add slide</button>
      </div>
      <div class="line recTools">
        <button id="recAll">Select all</button><button id="recClear">Clear selection</button>
        <small id="recCount"></small><span class="push"></span>
        <input type="search" placeholder="Find a marker" aria-label="Find a marker" id="recSearch">
      </div>
      <div id="recList">
        <table><thead><tr><th>Batch</th><th>Marker</th><th id="recUnits">Cutoff · ln</th><th>Reference</th><th>Actions</th></tr></thead>
        <tbody id="recRows"></tbody></table>
      </div>
      <div class="line recFields">
        <label>X reference<select id="recRef"></select></label>
        <label>ln cutoff<input id="recRefValue" type="number" step="any" placeholder="Review first"></label>
        <span class="push"></span><button id="recStart" class="primary">Review selected</button>
      </div>
      <small id="recPlan"></small>
    </section>`);
  $('gmLoad').insertAdjacentHTML('afterend','<button id="recCsv" hidden>Save gateTable.csv</button><button id="recExcel" hidden>Save gateTable.xlsx</button>');
  const bar=document.createElement('div');
  bar.id='recordBar';bar.hidden=true;bar.className='line';
  bar.innerHTML=`<strong>Record only</strong><span id="recProgress"></span>
    <button id="recBack">Back</button><button id="recSkip">Skip</button>
    <button id="recStop">End review</button>`;
  document.querySelector('header').after(bar);
  let active=false,ledger=null,book=null,slide='',queue=null,modified=false;
  const selected=new Set();
  const currentName=()=>(get().cfg.table?.name?.replace(/\.(csv|tsv)$/i,'')||get().image.title||'Slide 1').trim()||'Slide 1';
  const available=()=>GateData.markers(get().base);
  const ordered=()=>[...new Set([...ledger.rows[0].slice(1),...available()])];
  const chosen=()=>ordered().filter(k=>selected.has(k));
  const strict=()=>ledger?.units==='cycif';
  const report=t=>dialog.open?notice(t):toast(t);
  function guard(fn){
    return (...args)=>{try{return fn(...args)}catch(e){report(e.message)}}
  }
  function status(){
    bar.hidden=!active;
    $('recProgress').textContent=slide+(queue?'  ·  '+(queue.i+1)+' / '+queue.keys.length+'  ·  '+
      (queue.ref&&queue.keys[queue.i]!==queue.ref?queue.ref+' × ':'')+queue.keys[queue.i]:'')+
      (modified?'  ·  Unsaved':'');
    $('recSkip').hidden=$('recBack').hidden=!queue;
    $('recBack').disabled=!queue?.i;
    $('recStop').textContent=queue?'End review':'Gate manager'
  }
  function defaultRef(){
    const k=$('recRef').value;
    const rule=ledger.rule(slide,k)||get().table.defs.find(d=>d.marker===k);
    $('recRefValue').value=rule&&GateMath.rawCut(rule)>0?GateMath.logCut(rule):'';
    $('recRefValue').disabled=!k
  }
  function plan(){
    const ref=$('recRef').value,n=selected.size;
    $('recStart').disabled=!n||!slide;
    $('recStart').textContent='Review selected ('+n+')';
    $('recPlan').textContent=!ref?'Review each selected marker in 1D.':
      (selected.has(ref)||!$('recRefValue').value?'Review '+ref+' in 1D first. ':'Use the fixed cutoff without recording '+ref+'. ')+
      'Keep '+ref+' on X for the remaining markers in 2D.';
    const markers=new Set(available());
    const missing=ledger.rows[0].slice(1).filter(k=>!markers.has(k)).length;
    $('recCount').textContent=n+' selected'+(missing?' · '+missing+' unavailable, retained':'')
  }
  function rows(){
    const body=$('recRows'),markers=new Set(available()),ref=$('recRef').value;
    const query=$('recSearch').value.trim().toLowerCase();
    body.replaceChildren();
    for(const k of ordered()){
      if(!k.toLowerCase().includes(query))continue;
      const row=body.insertRow(),present=markers.has(k),d=ledger.rule(slide,k);
      row.dataset.marker=k;
      const check=document.createElement('input');
      check.type='checkbox';check.checked=selected.has(k);check.disabled=!present;
      check.setAttribute('aria-label','Review '+k);
      check.onchange=()=>{if(check.checked)selected.add(k);else selected.delete(k);plan()};
      row.insertCell().append(check);
      const label=row.insertCell();label.textContent=k;label.title=k;
      const cutoff=row.insertCell();
      cutoff.textContent=d?String(+GateMath.logCut(d).toPrecision(8)):'—';
      if(d)cutoff.title=String(GateMath.logCut(d));
      const role=row.insertCell();
      role.textContent=!present?'Unavailable':ref===k?'X reference':ref?'Y target':'1D';
      if(ref===k)role.className='ok';
      const actions=row.insertCell();
      if(!present||!slide)continue;
      const action=(title,fn)=>{
        const b=document.createElement('button');b.textContent=title;b.onclick=guard(fn);actions.append(b)
      };
      action('Review',()=>start([k]));
      if(d)action('Clear',()=>{put([{marker:k,threshold:null}]);refresh();draw()})
    }
    plan()
  }
  function render(){
    status();
    $('gmApplied').setAttribute('aria-pressed',String(!active));
    $('gmRecord').setAttribute('aria-pressed',String(active));
    $('gmModeInfo').textContent=active?'Save cutoffs separately. Quantification and applied gates stay unchanged.':'Apply calls in memory. Save CSV writes them to the cell table.';
    for(const id of ['gmRows','gmWrite','gmCsv','gmJson'])$(id).hidden=active;
    dialog.querySelector('.gm-filters').hidden=active;
    for(const id of ['recordPanel','recCsv','recExcel'])$(id).hidden=!active;
    $('gmFile').accept=active?'.csv,.xlsx':'.json,.csv,.xlsx';
    $('gmLoad').textContent=active?'Load CSV / Excel':'Load gates';
    $('gmImport').textContent=active?'Open gate table':'Apply slide gates';
    $('recTransfer').hidden=true;
    if(!active){
      if(ledger&&slide&&selected.size){
        const ready=chosen().filter(k=>ledger.rule(slide,k));
        $('recTransfer').hidden=false;
        $('recSummary').textContent=slide+' · '+ready.length+' of '+selected.size+' selected with cutoffs'+(ready.length?' · '+ready.join(', '):'');
        $('gmConfirmSelected').disabled=!ready.length;
      }
      return false
    }
    $('gmUndo').disabled=!ledger.canUndo();$('gmRedo').disabled=!ledger.canRedo();
    $('recSlide').replaceChildren(...ledger.rows.slice(1).map(r=>new Option(r[0],r[0])));
    if(!slide)$('recSlide').prepend(new Option('Choose a slide…',''));
    $('recSlide').value=slide;
    const prior=$('recRef').value,markers=available();
    $('recRef').replaceChildren(new Option('None · 1D',''),...markers.map(k=>new Option(k,k)));
    if(markers.includes(prior))$('recRef').value=prior;
    $('recUnits').textContent='Cutoff · ln(x) '+(strict()?'>':'≥');
    defaultRef();rows();
    notice(!slide?'Choose a row or add a slide for '+currentName()+' before recording.':
      'Current data · '+currentName()+(book?' · Excel copies keep all sheets and metadata.':'')+(modified?' · Unsaved changes.':''));
    return true
  }
  function mode(next){
    if(active===next)return;
    active=next;queue=null;$('gmLoadPanel').hidden=true;
    if(!ledger){
      slide=currentName();ledger=GateLedger.create([['slideName'],[slide]])
    }
    refresh();draw()
  }
  function load(sheet,key,template){
    if(modified&&!confirm('Replace the unsaved gate table? Cancel to save a copy first.'))return;
    ledger=sheet;slide=key;book=template;queue=null;modified=false;
    selected.clear();$('recRef').value='';$('recSearch').value='';
    const markers=new Set(available());
    for(const k of ledger.rows[0].slice(1))if(markers.has(k))selected.add(k);
    $('gmLoadPanel').hidden=true;refresh();draw();
    notice('Opened '+(ledger.rows.length-1)+' slides. Check the selected slide against the current cell table. Exports use ln cutoffs.')
  }
  function reset(){
    queue=null;selected.clear();$('recSearch').value='';$('recRef').value='';$('recName').value='';
    if(ledger){
      const match=ledger.rows.slice(1).find(r=>r[0]===currentName());
      slide=match?.[0]||'';
      if(!slide&&!book&&!modified&&ledger.rows.length===2&&ledger.rows[0].length===1){
        slide=currentName();ledger=GateLedger.create([['slideName'],[slide]])
      }
      if(!slide)$('recName').value=currentName()
    }
    status()
  }
  function put(rules){
    invariant(slide,'Choose a slide in Gate manager before recording.');
    if(ledger.put(slide,rules))modified=true;
    status()
  }
  function step(redo){
    if(queue)return report('End the batch review before using Undo or Redo.');
    if(redo?ledger.redo():ledger.undo()){modified=true;refresh();draw()}
  }
  function csv(){
    if(ledger.rows[0].length<2)return report('Record a cutoff first.');
    download('gateTable.csv',ledger.csv(),'text/csv');
    modified=false;status();report('Downloaded all recorded cutoffs as gateTable.csv.')
  }
  async function excel(){
    if(ledger.rows[0].length<2)return report('Record a cutoff first.');
    try{
      const data=ledger.csv(),source=ledger,blob=await GateBook.write(ledger.rows.map(r=>r.slice()),book);
      download('gateTable.xlsx',blob,blob.type);
      if(ledger===source&&ledger.csv()===data)modified=false;
      status();report('Downloaded a workbook copy with recorded cutoffs.')
    }catch(e){report(e.message)}
  }
  function review(){
    const k=queue.keys[queue.i],x=queue.ref;status();
    dialog.close();
    onEdit(x&&k!==x?{pair:[x,k]}:{marker:k})
  }
  function start(keys){
    const ref=$('recRef').value,input=$('recRefValue');
    let reference=null;
    if(ref){
      if(input.value||input.validity.badInput){
        const t=input.valueAsNumber,raw=GateMath.fromLogCut(t);
        invariant(Number.isFinite(raw),'Enter a valid ln reference or leave it blank to review first.');
        reference=strict()?{marker:ref,threshold:t,scale:'cycif',op:'>'}:{marker:ref,threshold:raw}
      }
      if(keys.includes(ref)||!reference)keys=[ref,...keys.filter(k=>k!==ref)]
    }
    queue={keys,ref,reference,i:0,recorded:new Set()};
    review()
  }
  function end(){
    const count=queue?.recorded.size;
    queue=null;status();refresh();draw();
    if(count!=null)notice('Recorded '+count+' markers for '+slide+'. Save a copy to keep your changes.');
    dialog.showModal()
  }
  function move(delta){
    if(queue.i+delta<0)return;
    if(queue.ref&&!queue.reference&&queue.keys.length>1&&delta>0)
      return report('Record the reference cutoff first or end the review.');
    queue.i+=delta;
    if(queue.i===queue.keys.length)end();else review()
  }
  const save=guard(rules=>{
    if(!queue){
      put(rules);refresh();report('Recorded '+rules.map(d=>d.marker).join(', ')+' for '+slide+'.');return
    }
    const k=queue.keys[queue.i],d=rules.at(-1);
    invariant(k===d.marker,'Reopen the batch to confirm the current target.');
    put([d]);queue.recorded.add(k);
    if(k===queue.ref)queue.reference=d;
    move(1)
  });
  $('gmRecord').onclick=()=>mode(true);
  $('gmApplied').onclick=()=>mode(false);
  $('recSlide').onchange=()=>{slide=$('recSlide').value;$('recName').value='';refresh();draw()};
  $('recAdd').onclick=guard(()=>{
    slide=ledger.addSlide($('recName').value);$('recName').value='';modified=true;refresh();draw()
  });
  $('recAll').onclick=()=>{for(const k of available())selected.add(k);rows()};
  $('recClear').onclick=()=>{selected.clear();rows()};
  $('recSearch').oninput=rows;
  $('recRef').onchange=()=>{defaultRef();rows()};
  $('recRefValue').oninput=plan;
  $('recStart').onclick=guard(()=>start(chosen()));
  $('recSkip').onclick=()=>move(1);$('recBack').onclick=()=>move(-1);$('recStop').onclick=end;
  $('recCsv').onclick=csv;$('recExcel').onclick=excel;
  $('gmConfirmSelected').onclick=guard(()=>{
    invariant(!active,'Switch to Apply gates first.');
    const defs=get().table.defs.slice(),changes=chosen().map(k=>ledger.rule(slide,k)).filter(Boolean);
    invariant(changes.length,'Choose markers with recorded cutoffs.');
    for(const d of changes){
      const i=defs.findIndex(r=>r.marker===d.marker);
      if(get().base.binary.has(GateMath.name(d))){
        invariant(defs[i]?.replace||canReplace(d.marker),'First allow replacement of '+GateMath.name(d)+' in Gate manager.');
        d.replace=true
      }
      if(i<0)defs.push(d);else defs[i]=d
    }
    if(apply(defs))notice('Applied '+changes.length+' recorded gates in memory. Undo restores the previous rules.')
  });
  dialog.addEventListener('keydown',e=>{
    if(active&&(e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();csv()}
  });
  window.addEventListener('beforeunload',e=>{if(modified){e.preventDefault();e.returnValue=true}});
  return {render,load,reset,step,save,move,csv,excel,strict,end,active:()=>active,batch:()=>queue,
    rule:k=>queue?.ref===k?queue.reference:ledger.rule(slide,k)}
}
