/* A single attachment augments the original rows in memory. Matching uses
   the measurement IDs, never row order or the current image resolution. */
'use strict';
const DataJoin=(()=>{
  const aliases=['cellid','objectnumber','label','objectid','id'];
  const blank=s=>/^(?:na|n\/a|nan|null)?$/i.test(s);
  const decimal=/^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i;
  function parse(text,name,base){
    const sep=/\.tsv$/i.test(name)||text.split(/[\r\n]/,1)[0].includes('\t')?'\t':',';
    const rows=readRows(text.replace(/^\uFEFF/,''),sep);
    invariant(rows.length>1,'Choose a CSV or TSV with headers and at least one data row.');
    const header=rows.shift().map(s=>s.trim()),keys=header.map(normal);
    invariant(keys.every(Boolean)&&new Set(keys).size===keys.length,
      'Use distinct column names, including after case, spaces and punctuation are ignored.');
    const si=keys.indexOf('slidename'),slides=new Set();
    for(let i=0;i<rows.length;i++){
      const row=rows[i];
      invariant(row.length===header.length,'Check the number of columns in data row '+(i+1)+'.');
      if(si>=0){
        const slide=row[si].trim();
        invariant(slide,'Missing slideName in data row '+(i+1)+'.');
        slides.add(slide)
      }
    }
    const id=[normal(base.key),...aliases].find(k=>keys.includes(k));
    return {name,header,rows,si,slides:[...slides],key:header[keys.indexOf(id)]||''}
  }
  function preview(file,base,table,key,slide){
    const {header,si,slides,name}=file,ki=header.indexOf(key);
    invariant(ki>=0&&ki!==si,'Choose the column that matches '+base.key+'.');
    if(si>=0){
      invariant(slides.includes(slide),'Choose the slide for these measurements.');
      const sourceSlide=base.cols.find(k=>normal(k)==='slidename');
      if(sourceSlide)invariant(base.rows.every(row=>String(row[sourceSlide]??'').trim()===slide),
        'The selected slide does not match the measurement slideName.')
    }
    const byID=new Map();
    let matched=0;
    for(const row of file.rows){
      if(si>=0&&row[si].trim()!==slide)continue;
      const input=row[ki].trim(),id=Number(input);
      invariant(decimal.test(input)&&Number.isInteger(id)&&id>0&&id<=4294967295,
        'Use positive integer cell IDs in '+key+'.');
      invariant(!byID.has(id),'Duplicate '+key+' '+id+' in this slide. Provide one row per cell.');
      byID.set(id,row);
      if(base.index.has(id))matched++
    }
    // Existing measurements, applied calls and virtual color fields win.
    // Also skip names that could become the primary key on re-open.
    // With a CellID key, Label remains available as a cell annotation.
    const rank=aliases.indexOf(normal(base.key));
    const higher=rank<0?aliases:aliases.slice(0,rank);
    const reserved=new Set([...base.cols,...table.cols,...higher,'@group/gates','@group/intensity'].map(normal));
    const fields=[];
    header.forEach((column,j)=>{
      if(j===ki||j===si)return;
      const blocked=reserved.has(normal(column));
      let lo=Infinity,hi=-Infinity;
      if(!blocked)for(const [id,row] of byID){
        if(!base.index.has(id))continue;
        const s=row[j].trim();
        if(blank(s))continue;
        const v=Number(s);
        if(!decimal.test(s)||!Number.isFinite(v)){lo=Infinity;break}
        lo=Math.min(lo,v);hi=Math.max(hi,v)
      }
      fields.push({column,j,blocked,range:lo<=hi?[lo,hi]:null})
    });
    return {base,table,name,key,slide,fields,byID,matched,missing:base.rows.length-matched,extra:byID.size-matched}
  }
  function attach(plan,selected){
    const {base,name,key,slide,byID,matched,missing,extra}=plan;
    invariant(matched,'No cell IDs match. Check the slide and ID column.');
    const fields=plan.fields.filter(f=>!f.blocked&&selected.has(f.column));
    invariant(fields.length&&fields.length===selected.size,'Choose one or more new columns.');
    const columns=fields.map(f=>f.column),numeric=base.numeric.slice(),ranges=new Map(base.ranges);
    for(const {column,range} of fields)if(range){
      numeric.push(column);ranges.set(column,range)
    }
    const index=new Map(),rows=base.rows.map(original=>{
      const row=Object.create(original),id=original[base.key],addition=byID.get(id);
      for(const {column,j,range} of fields){
        const s=addition?.[j].trim()||'';
        row[column]=!s?null:range?(blank(s)?null:Number(s)):s
      }
      index.set(id,row);return row
    });
    return {name,key,slide,matched,missing,extra,columns,
      base:{...base,cols:[...base.cols,...columns],rows,index,numeric,ranges}}
  }
  return {parse,preview,attach}
})();

function createJoin({el,get,onJoin,onRemove,onDownload,example}){
  const dialog=document.createElement('dialog');
  dialog.id='joinDialog';dialog.setAttribute('aria-labelledby','joinTitle');
  dialog.innerHTML=`
    <div class="line heading"><h2 id="joinTitle">Add data</h2><button id="joinClose">Done</button></div>
    <div id="joinHint" hidden>
      <strong>Link a precomputed map to the tissue</strong>
      <p>Include one row per cell with its ID and two numeric columns named
        <b>UMAP1, UMAP2</b> or <b>tSNE1, tSNE2</b>. You can include both pairs and a cluster or cell type column.</p>
      <p id="joinReplace" hidden>Export the current data if needed, then remove it before adding a different file.</p>
    </div>
    <p id="joinSource"></p>
    <div id="joinPicker">
      <div class="line"><input id="joinFile" type="file" accept=".csv,.tsv,.txt" hidden>
        <button id="joinChoose">Choose CSV / TSV</button>
        <button id="joinExample" hidden>Exemplar-001 UMAP</button></div>
      <div id="joinMap" hidden>
        <strong id="joinName"></strong>
        <label>Cell ID column<select id="joinKey"></select></label>
        <label id="joinSlideLabel">Slide<select id="joinSlide"></select></label>
      </div>
    </div>
    <div id="joinInfo" role="status"></div>
    <div id="joinFields" hidden>
      <div class="line"><b id="joinCount"></b><span class="push"></span>
        <button id="joinAll">All</button><button id="joinNone">None</button></div>
      <div id="joinColumns"></div>
      <small id="joinConflicts" hidden>Existing and reserved columns are skipped.</small>
      <small id="joinMissing" role="status" hidden>Select both numeric coordinates for UMAP or t-SNE. For annotations alone, use Add data.</small>
    </div>
    <p id="joinError" class="error" role="alert"></p>
    <div class="line" id="joinActions">
      <small>Source files stay unchanged.</small><span class="push"></span>
      <button id="joinApply" class="primary" disabled>Add columns</button>
      <button id="joinRemove" hidden>Remove data</button>
      <button id="joinExport" class="primary" hidden>Export merged CSV</button>
    </div>`;
  document.body.append(dialog);
  let file=null,plan=null,revision=0;
  const format=n=>n.toLocaleString('en-US');
  const info=r=>format(r.matched)+' matched · '+format(r.missing)+' unmatched cells · '+format(r.extra)+' extra IDs';
  const error=e=>el('joinError').textContent=e?.message||'';
  function clear(){
    plan=null;error();
    el('joinInfo').textContent='';el('joinFields').hidden=true;
    el('joinColumns').replaceChildren();el('joinApply').disabled=true
  }
  function reset(){
    revision++;file=null;clear();
    el('joinMap').hidden=true;dialog.close()
  }
  function open({embedding=false}={}){
    reset();
    const {base,joined,example:demo}=get();
    el('joinTitle').textContent=embedding?'UMAP / t-SNE':joined?'Added data':'Add data';
    el('joinHint').hidden=!embedding;
    el('joinReplace').hidden=!joined;
    el('joinPicker').hidden=el('joinApply').hidden=!!joined;
    el('joinExport').hidden=el('joinRemove').hidden=!joined;
    el('joinExample').hidden=!demo;
    if(joined){
      el('joinSource').textContent=[joined.name,joined.slide,joined.columns.join(', ')].filter(Boolean).join(' · ');
      el('joinInfo').textContent=info(joined)
    }else{
      el('joinSource').textContent='Match a local table to '+format(base.rows.length)+' cells by '+base.key+
        '. Use slideName for files with multiple slides.'
    }
    dialog.showModal()
  }
  const boxes=()=>el('joinColumns').querySelectorAll('input:enabled');
  const selection=()=>new Set([...boxes()].filter(b=>b.checked).map(b=>b.value));
  function count(){
    const chosen=selection(),n=chosen.size;
    el('joinCount').textContent=n+' of '+boxes().length+' new columns';
    let missing=false;
    if(!el('joinHint').hidden){
      const numeric=plan.fields.filter(f=>f.range&&chosen.has(f.column)).map(f=>f.column);
      const pairs=Embedding.pairs([...plan.base.numeric,...numeric]);
      missing=!pairs.umap&&!pairs.tsne
    }
    el('joinMissing').hidden=!missing;
    el('joinApply').disabled=!plan?.matched||!n||missing
  }
  function preview(){
    clear();
    if(!file)return;
    const key=el('joinKey').value,slide=el('joinSlide').value;
    if(!key||file.si>=0&&!slide)return;
    try{
      const {base,table}=get();
      plan=DataJoin.preview(file,base,table,key,slide);
      el('joinInfo').textContent=info(plan);
      invariant(plan.matched,'No cell IDs match. Check the slide and ID column.');
      const list=el('joinColumns');
      for(const {column,blocked,range} of plan.fields){
        const label=document.createElement('label'),box=document.createElement('input');
        box.type='checkbox';box.value=column;box.disabled=blocked;box.checked=!blocked;
        const kind=document.createElement('small');
        kind.textContent=blocked?'Skipped':range?'Numeric':'Text';
        label.append(box,column,kind);list.append(label)
      }
      el('joinFields').hidden=!plan.fields.length;
      el('joinConflicts').hidden=!plan.fields.some(c=>c.blocked);
      count();
      invariant(boxes().length,'This file has no new columns to add.')
    }catch(e){error(e)}
  }
  async function load(source){
    const id=++revision;
    const stale=()=>id!==revision||!dialog.open;
    file=null;clear();el('joinMap').hidden=true;
    el('joinInfo').textContent='Reading data…';
    try{
      const input=await source();
      if(stale())return;
      invariant(input,'No example is available for this slide.');
      const text=await input.text();
      if(stale())return;
      file=DataJoin.parse(text,input.name,get().base);
      el('joinName').textContent=input.name;
      const keys=file.header.filter((_,i)=>i!==file.si);
      el('joinKey').replaceChildren(new Option('Choose ID column…',''),...keys.map(k=>new Option(k,k)));
      el('joinKey').value=file.key;
      el('joinSlideLabel').hidden=file.si<0;
      el('joinSlide').replaceChildren(new Option('Choose slide…',''),...file.slides.map(s=>new Option(s,s)));
      if(file.slides.length===1)el('joinSlide').value=file.slides[0];
      el('joinMap').hidden=false;preview()
    }catch(e){if(!stale()){clear();error(e)}}
  }
  el('joinChoose').onclick=()=>el('joinFile').click();
  el('joinFile').onchange=e=>{
    const input=e.target.files[0];e.target.value='';
    if(input)load(()=>input)
  };
  el('joinExample').onclick=()=>load(example);
  el('joinKey').onchange=el('joinSlide').onchange=preview;
  el('joinColumns').onchange=count;
  for(const id of ['joinAll','joinNone'])el(id).onclick=()=>{
    for(const box of boxes())box.checked=id==='joinAll';
    count()
  };
  el('joinApply').onclick=()=>{
    try{
      const {base,table,joined}=get();
      invariant(!joined&&base===plan?.base&&table===plan.table,'The table changed. Open Add data again.');
      onJoin(DataJoin.attach(plan,selection()));reset()
    }catch(e){error(e)}
  };
  el('joinRemove').onclick=()=>{try{onRemove();reset()}catch(e){error(e)}};
  el('joinExport').onclick=()=>{try{onDownload()}catch(e){error(e)}};
  el('joinClose').onclick=reset;
  dialog.oncancel=reset;
  return {open,reset}
}
