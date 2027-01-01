'use strict';
// Smooth positive cell centroids on a fixed story-space grid. Both image
// panes reuse the path across zoom levels and mask resolutions.
function gateContours(rows,test,pos,image,levels){
  const s=160/Math.max(image.width,image.height);
  const w=Math.max(2,Math.round(image.width*s)),h=Math.max(2,Math.round(image.height*s));
  const counts=new Float32Array(w*h),a=new Float32Array(w*h),b=new Float32Array(w*h);
  for(const row of rows)if(test(row)){
    const [x,y]=pos(row),u=Math.floor(x*w/image.width),v=Math.floor(y*h/image.height);
    if(u>=0&&u<w&&v>=0&&v<h)counts[v*w+u]++
  }
  const kernel=Array.from({length:15},(_,i)=>Math.exp(-((i-7)**2)/12));
  for(let i=0;i<a.length;i++)for(let j=-7;j<=7;j++){
    if(i%w+j>=0&&i%w+j<w)a[i]+=counts[i+j]*kernel[j+7]
  }
  for(let i=0;i<b.length;i++)for(let j=-7;j<=7;j++)b[i]+=(a[i+j*w]||0)*kernel[j+7];
  return Density.contours(b,w,h,image.width,image.height,levels)
}
function gateManager({get,onEdit,onRender,onWrite,toast,dirty,onRecordChange}){
  const $=id=>document.getElementById(id);
  const dialog=document.createElement('dialog');
  dialog.id='manager';dialog.setAttribute('aria-labelledby','managerTitle');
  dialog.innerHTML=`
    <div class="line heading"><h2 id="managerTitle">Gate manager</h2><span class="push"></span>
      <button id="gmUndo">Undo</button><button id="gmRedo">Redo</button><button id="gmClose">Done</button></div>
    <div class="line gm-filters"><input type="search" placeholder="Find a marker" aria-label="Filter markers" id="gmFind">
      <select id="gmFilter" aria-label="Show markers"><option value="all">All markers</option><option value="set">With calls</option><option value="review">Needs review</option></select>
      <small id="gmSummary"></small></div>
    <div id="gmRows"><table><thead><tr><th>Output</th><th>Rule</th><th>Positive</th><th>Status</th><th>Actions</th></tr></thead><tbody id="gmBody"></tbody></table></div>
    <p id="gmNotice" role="status"></p>
    <div class="line gm-actions"><button id="gmLoad">Load gates</button><input type="file" id="gmFile" accept=".json,.csv" hidden>
      <button id="gmJson" title="Full v1 rules, pairs and review status">Save gates.json</button><button id="gmCsv" title="Single thresholds in natural log units">Save gateTable.csv</button>
      <span class="push"></span><button id="gmWrite" class="primary">Save CSV</button></div>
    <div id="gmLoadPanel" hidden>
      <label>Slide<select id="gmSlide"></select></label>
      <label>Cutoffs<select id="gmUnits"><option value="ln">ln(x) ≥ gate</option><option value="cycif">CyCIF · ln(x) &gt; gate</option><option value="raw">Raw · x ≥ gate</option></select></label>
      <div class="line"><button id="gmImport" class="primary">Apply slide gates</button><button id="gmCancel">Cancel</button></div>
    </div>`;
  document.body.append(dialog);
  let locks=new Set(),approved=new Set(),permissions=new Set(),past=[],future=[],pending=null;
  const name=GateMath.name;
  const key=d=>d.pair?name(d):d.marker;
  const isLocked=k=>locks.has(k),canReplace=k=>permissions.has(k);
  const notice=t=>$('gmNotice').textContent=t;
  const error=e=>dialog.open?notice(e.message||String(e)):toast(e.message||String(e));
  const snapshot=()=>({defs:get().table.defs,locks:new Set(locks),approved:new Set(approved),permissions:new Set(permissions)});
  const same=(a,b)=>!a||!b?a===b:a.pair||b.pair?JSON.stringify(a.pair)===JSON.stringify(b.pair):
    a.threshold===b.threshold&&(a.scale||'raw')===(b.scale||'raw')&&(a.op||(a.scale==='cycif'?'>':'>='))===(b.op||(b.scale==='cycif'?'>':'>='));
  function changed(defs){
    const old=get().table.defs;
    const result=new Set([...old,...defs].filter(d=>!same(old.find(r=>name(r)===name(d)),defs.find(r=>name(r)===name(d)))).map(key));
    for(const d of [...old,...defs])if(d.pair?.some(m=>result.has(m)))result.add(key(d));
    return result
  }
  function check(defs){
    for(const k of changed(defs))invariant(!locks.has(k),'Unlock '+k+' in Gate manager before editing it or its inputs.')
  }
  function restore(s,color){
    const prev=snapshot();
    locks=s.locks;approved=s.approved;permissions=s.permissions;
    try{onRender(s.defs,color)}
    catch(e){locks=prev.locks;approved=prev.approved;permissions=prev.permissions;throw e}
    if(dialog.open)draw()
  }
  function commit(s,color){
    const old=snapshot();restore(s,color);past.push(old);if(past.length>80)past.shift();
    future=[];if(dialog.open)draw()
  }
  function step(redo){
    if(records.active())return records.step(redo);
    const from=redo?future:past,to=redo?past:future;
    if(!from.length)return;
    const current=snapshot();restore(from.at(-1));from.pop();to.push(current);
    if(dialog.open)draw();else toast(redo?'Redid gate edit':'Undid gate edit',1800)
  }
  function apply(defs,color,meta){
    try{
      check(defs);
      const s=snapshot();s.defs=defs;
      for(const k of changed(defs))s.approved.delete(k);
      if(meta){
        invariant((meta.locks===undefined||Array.isArray(meta.locks))&&
          (meta.approved===undefined||Array.isArray(meta.approved)),'Invalid gate review metadata.');
        s.approved.clear();
        for(const d of defs){
          if(meta.locks?.includes(key(d)))s.locks.add(key(d));
          if(meta.approved?.includes(key(d)))s.approved.add(key(d))
        }
      }
      commit(s,color);return true
    }catch(e){error(e);return false}
  }
  function external(){past=[];future=[];approved.clear();permissions.clear();if(dialog.open)draw()}
  function rebind(){
    // History and replacement permissions refer to the previous schema.
    past=[];future=[];permissions.clear();
    for(const k of approved)if(!get().table.defs.some(d=>key(d)===k))approved.delete(k)
  }
  function reset(){
    dialog.close();records.reset();locks.clear();external();pending=null;$('gmLoadPanel').hidden=true;
    $('gmFind').value='';$('gmFilter').value='all'
  }
  function toggle(field,k){
    const s=snapshot(),set=s[field];if(set.has(k))set.delete(k);else set.add(k);
    commit(s)
  }
  function button(title,action,disabled=false){
    const b=document.createElement('button');b.textContent=title;b.disabled=disabled;
    b.onclick=()=>{try{action()}catch(e){error(e)}};return b
  }
  // Applied pairs use the entire table, including points outside a local
  // preview. Cache per derived table so filtering the manager is inexpensive.
  const pairOdds=new WeakMap();
  function appliedOdds(table,out,pair){
    if(!pairOdds.has(table))pairOdds.set(table,new Map());
    const cache=pairOdds.get(table);
    if(!cache.has(out)){
      const counts=[0,0,0,0],[x,y]=pair.map(k=>k+'p');
      for(const row of table.rows){
        const a=GateData.status(table,x,row),b=GateData.status(table,y,row);
        if(a!=null&&b!=null)counts[2*a+b]++
      }
      cache.set(out,GateAnalysis.oddsText(counts))
    }
    return cache.get(out)
  }
  function draw(){
    if(records.render())return;
    const {base,table}=get(),rules=new Map(table.defs.map(d=>[name(d),d]));
    const markers=GateData.markers(base),entries=new Map(table.binary);
    for(const marker of markers)if(![...table.binary.values()].some(d=>d.marker===marker))entries.set(marker+'p',{marker});
    $('gmUndo').disabled=!past.length;$('gmRedo').disabled=!future.length;
    $('gmJson').disabled=!rules.size;$('gmCsv').disabled=!table.defs.some(d=>!d.pair);
    const filter=$('gmFilter').value,find=$('gmFind').value.toLowerCase();
    const body=$('gmBody');body.replaceChildren();
    let reviewed=0;
    for(const [out,d] of entries){
      const rule=rules.get(out),k=key(d),isSet=table.binary.has(out),imported=isSet&&!rule;
      const allow=d.pair?GateData.canPair(base,d.pair,true):GateData.allowed(base,d.marker,true);
      const locked=isLocked(k),reviewedHere=approved.has(k);
      if(reviewedHere)reviewed++;
      if(!out.toLowerCase().includes(find)||filter==='set'&&!isSet||filter==='review'&&reviewedHere)continue;
      const row=body.insertRow();row.dataset.gate=out;
      const cell=t=>{const td=row.insertCell();td.textContent=t;td.title=t;return td};
      cell(out);
      let expr=imported?'Supplied calls':'—';
      if(rule?.pair)expr=rule.pair.join(' AND ');
      else if(rule){
        const symbol=rule.scale==='cycif'||rule.op==='>'?' > ':' ≥ ';
        const label=GateMath.rawCut(rule)>0?'ln(x)':'signed ln(1+x)';
        expr=label+symbol+(+GateMath.logCut(rule).toPrecision(7))
      }
      cell(expr);
      const stats=table.gateCounts[out],n=stats&&stats.positive+stats.negative;
      const counts=cell(stats?stats.positive.toLocaleString('en-US')+' · '+(n?(100*stats.positive/n).toFixed(1)+'%':'—'):'—');
      if(stats)counts.title=stats.negative+' negative · '+stats.missing+' missing';
      if(rule?.pair){
        const or=document.createElement('small');
        or.textContent='OR '+appliedOdds(table,out,rule.pair);
        or.title='Odds ratio across all measured pairs';
        counts.append(or)
      }
      const status=cell(reviewedHere?'Approved':imported?(permissions.has(k)?'Editable':'Protected'):rule?'Applied':allow?'Unset':'Unavailable');
      if(reviewedHere)status.className='ok';
      const actions=row.insertCell();
      const edit=()=>{dialog.close();onEdit(d)};
      const viewOnly=imported&&!permissions.has(k);
      if(!d.pair||d.pair.every(m=>markers.includes(m))){
        actions.append(button(rule?'Edit':viewOnly?'View':'Set',edit,(!allow&&!imported)||(!d.pair&&!markers.includes(k))))
      }
      if(imported&&allow)actions.append(button(permissions.has(k)?'Protect':'Allow replacement',()=>toggle('permissions',k),locked));
      if(rule){
        actions.append(button(reviewedHere?'Unapprove':'Approve',()=>toggle('approved',k)));
        actions.append(button(locked?'Unlock':'Lock',()=>toggle('locks',k)));
        const dependentLock=table.defs.some(r=>r.pair?.includes(k)&&isLocked(key(r)));
        const remove=button('Remove',()=>apply(table.defs.filter(r=>r!==rule&&!r.pair?.includes(k))),locked||dependentLock);
        remove.title='Remove this rule and dependent pairs in memory. Existing CSV columns remain on disk.';
        actions.append(remove)
      }
    }
    $('gmSummary').textContent=rules.size+' applied · '+reviewed+' approved · '+locks.size+' locked';
    notice(dirty()?'Unapplied plot edits are excluded. Changing rules resets the plot.':'Apply changes before saving. Removing a rule keeps previously written CSV columns on disk.')
  }
  function download(file,data,type){
    const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([data],{type}));a.download=file;a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),10000)
  }
  function saveWide(){
    const {cfg,table,image}=get(),singles=table.defs.filter(d=>!d.pair);
    const strict=singles.every(d=>d.scale==='cycif');
    if(!strict&&singles.some(d=>d.scale==='cycif'||d.op==='>'))
      return notice('Use gates.json to preserve mixed or strict comparison rules.');
    if(singles.some(d=>GateMath.rawCut(d)<=0))
      return notice('Use gates.json for nonpositive thresholds. The wide table requires positive boundaries for ln(x).');
    const quote=v=>'"'+String(v).replaceAll('"','""')+'"';
    const slide=cfg.table?.name.replace(/\.csv$/i,'')||image.title;
    download('gateTable.csv',[['slideName',...singles.map(d=>d.marker)],[slide,...singles.map(d=>GateMath.logCut(d))]]
      .map(r=>r.map(quote).join(',')).join('\r\n')+'\r\n','text/csv');
    notice('Single thresholds saved in '+(strict?'CyCIF natural log (>)':'ln(x) (≥)')+' units. Use gates.json for pairs and review status.')
  }
  function loadDefs(defs,meta){
    invariant(Array.isArray(defs)&&defs.length,'No gates to load.');
    const {base}=get();
    const clean=defs.map(d=>{
      const {replace,...rule}=d;
      if(base.binary.has(name(rule))){
        invariant(permissions.has(key(rule)),'First allow replacement of '+name(rule)+' in Gate manager.');
        rule.replace=true
      }
      return rule
    });
    if(apply(clean,null,meta)){
      $('gmLoadPanel').hidden=true;notice('Loaded '+clean.length+' rules in memory. Undo restores the previous set.')
    }
  }
  const records=createGateRecords({dialog,get,onEdit,refresh:onRecordChange,draw,notice,download,toast,apply,canReplace});
  let request=0;
  $('gmFile').onchange=async e=>{
    const file=e.target.files[0],base=get().base;e.target.value='';if(!file)return;
    const id=++request,mode=records.active(),stale=()=>id!==request||base!==get().base||!dialog.open||mode!==records.active();
    pending=null;$('gmLoadPanel').hidden=true;
    try{
      invariant(/\.xlsx$/i.test(file.name)||file.size<8*1024*1024,'Gate file exceeds 8 MiB.');
      if(/\.json$/i.test(file.name)){
        invariant(!mode,'Open JSON rules under Apply gates. Record only accepts wide CSV and Excel tables.');
        const doc=JSON.parse(await file.text());if(stale())return;
        invariant(Array.isArray(doc)||doc?.version===undefined||doc.version===1,'Unsupported gate file version.');
        loadDefs(Array.isArray(doc)?doc:doc.gates,doc);return
      }
      const book=/\.xlsx$/i.test(file.name)?await GateBook.read(file):null;
      const grid=book?book.rows:readRows(await file.text(),',');
      if(stale())return;
      invariant(/^slidename$/i.test(String(grid[0]?.[0]).trim())&&grid.length>1,'Expected slideName followed by marker columns and at least one slide.');
      pending={grid,book};
      $('gmSlide').replaceChildren(...grid.slice(1).map((r,i)=>new Option(r[0],i)));
      const match=grid.slice(1).findIndex(r=>r[0]===get().cfg.table?.name?.replace(/\.(csv|tsv)$/i,''));
      if(match>=0)$('gmSlide').value=match;
      $('gmUnits').value=mode||book?'cycif':'ln';
      $('gmLoadPanel').hidden=false;notice(mode?'Choose a slide and check cutoff units. All rows will be kept.':'This replaces the applied rules. Use Record only to review a subset of markers.');
      $('gmLoadPanel').scrollIntoView({block:'nearest'})
    }catch(e){if(!stale())error(e)}
  };
  $('gmImport').onclick=()=>{
    try{
      const units=$('gmUnits').value,index=+$('gmSlide').value+1;
      const [header]=pending.grid,row=pending.grid[index];
      if(records.active()){
        const sheet=GateLedger.create(pending.grid,units);
        records.load(sheet,sheet.rows[index][0],pending.book);
        return
      }
      // Direct application reads only the selected row. Older raw gates can
      // include zero and negative boundaries which have no real logarithm.
      if(units==='raw'){
        invariant(row.length===header.length&&new Set(header).size===header.length,'Check gate table columns.');
        loadDefs(header.slice(1).flatMap((marker,i)=>{
          const s=String(row[i+1]).trim();
          return !s||/^nan$/i.test(s)?[]:[{marker,threshold:Number(s)}]
        }));
        return
      }
      const sheet=GateLedger.create([header,row],units);
      loadDefs(sheet.rows[0].slice(1).map(k=>sheet.rule(sheet.rows[1][0],k)).filter(Boolean))
    }catch(e){error(e)}
  };
  $('gmCancel').onclick=()=>$('gmLoadPanel').hidden=true;
  $('gmJson').onclick=()=>download('gates.json',JSON.stringify({version:1,gates:get().table.defs.map(({replace,...d})=>d),locks:[...locks],approved:[...approved]},null,2),'application/json');
  $('gmCsv').onclick=saveWide;
  $('gmLoad').onclick=()=>$('gmFile').click();
  $('gmWrite').onclick=()=>{dialog.close();onWrite()};
  $('gmUndo').onclick=()=>step(false);$('gmRedo').onclick=()=>step(true);
  $('gmFind').oninput=$('gmFilter').onchange=draw;
  $('gmClose').onclick=()=>dialog.close();
  const open=()=>{if(records.batch())return records.end();$('gmLoadPanel').hidden=true;draw();dialog.showModal()};
  return {records,apply,open,reset,rebind,isLocked,canReplace,check,external,step}
}
