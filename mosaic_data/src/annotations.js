'use strict';
// A label mapping belongs to one source field. Keep its categories intact so
// users can give several clusters the same name and later separate them again.
const ClusterLabels=(()=>{
  const key=value=>String(value??'').trim();
  function groups(table,source){
    invariant(table.cols.includes(source)&&source!==table.key,'Choose a cluster column.');
    const counts=new Map();
    for(const row of table.rows){
      const k=key(row[source]);
      if(k)counts.set(k,(counts.get(k)||0)+1)
      invariant(counts.size<=256,'Choose a column with at most 256 cluster values.')
    }
    invariant(counts.size,'This column has no cluster values.');
    return counts
  }
  function output(table){
    const used=new Set(table.cols.map(normal));
    let name='ClusterAnnotation';
    for(let i=2;used.has(normal(name));i++)name='ClusterAnnotation'+i;
    return name
  }
  function value(raw,labels){
    const k=key(raw);
    return k?labels.get(k)||k:null
  }
  function decorate(table,mapping){
    if(!mapping||!table.cols.includes(mapping.source))return table;
    const {column,source,labels}=mapping;
    invariant(!table.cols.some(c=>normal(c)===normal(column)),'The annotation column is already in use.');
    const cols=table.cols.slice(),added=new Set((table.defs||[]).filter(d=>!d.replace).map(GateMath.name));
    const first=cols.findIndex(k=>added.has(k));
    cols.splice(first<0?cols.length:first,0,column);
    const index=new Map(),rows=table.rows.map(original=>{
      const row=Object.create(original);
      row[column]=value(original[source],labels);
      index.set(row[table.key],row);
      return row
    });
    return {...table,cols,index,rows}
  }
  function csv(table,{source,column,labels}){
    // Quote embedded delimiters and keep spreadsheet formulas as text.
    const field=v=>{
      let s=String(v??'');
      if(typeof v==='string'&&/^\s*[=+@-]/.test(s)&&!Number.isFinite(Number(s)))s="'"+s;
      return '"'+s.replaceAll('"','""')+'"'
    };
    const line=fields=>fields.map(field).join(',');
    return [line([table.key,source,column]),...table.rows.map(r=>
      line([r[table.key],r[source],value(r[source],labels)]))].join('\r\n')
  }
  return {groups,output,decorate,csv}
})();

function createAnnotations({el,get,onApply,toast}){
  const dialog=document.createElement('dialog');
  dialog.id='annotationDialog';
  dialog.setAttribute('aria-labelledby','annotationTitle');
  dialog.innerHTML=`
    <div class="line heading"><h2 id="annotationTitle">Annotate clusters</h2><button id="annotationCancel">Cancel</button></div>
    <p id="annotationNote"></p>
    <p id="annotationReplace" hidden></p>
    <div class="line" id="annotationTools">
      <input type="search" id="annotationFilter" aria-label="Find a cluster or label" placeholder="Find a cluster or label">
      <small id="annotationCount" role="status"></small>
    </div>
    <div id="annotationList">
      <div class="annotationRow annotationHead"><span>Cluster</span><span>Cells</span><span>Label</span></div>
      <div id="annotationRows"></div>
    </div>
    <p id="annotationInfo"><small>Leave a label blank to keep the original name. Give clusters the same label to group them. Export CSV saves these labels and cell IDs for the whole slide.</small></p>
    <p class="error" id="annotationError" role="alert"></p>
    <div class="line" id="annotationActions">
      <button id="annotationClear">Clear labels</button><span class="push"></span>
      <button id="annotationExport">Export CSV</button>
      <button id="annotationApply" class="primary">Apply labels</button>
    </div>`;
  document.body.append(dialog);
  const list=el('annotationRows'),filter=el('annotationFilter');
  // Applying edits to an already decorated table always starts with its
  // original view, without accumulating extra columns or row wrappers.
  const originals=new WeakMap();
  let active=null,draft=null;
  function decorate(table){
    const source=originals.get(table)||table;
    const result=ClusterLabels.decorate(source,active);
    if(result!==source)originals.set(result,source);
    return result
  }
  function state(){
    return active?{source:active.source,column:active.column,labels:active.labels.size}:null
  }
  function close(){
    dialog.close();draft=null;list.replaceChildren()
  }
  function reset(){active=null;close()}
  function collect(){
    invariant(get().table===draft.table,'The data changed. Reopen Annotate clusters.');
    const labels=new Map();
    for(const {input,k} of draft.entries){
      const s=input.value.trim();
      if(s&&s!==k)labels.set(k,s)
    }
    return {source:draft.source,column:draft.column,labels}
  }
  function update(){
    const names=new Set();
    for(const {k,input} of draft.entries)names.add(input.value.trim()||k);
    el('annotationCount').textContent=draft.entries.length+' clusters · '+names.size+' labels'
  }
  function open(column){
    try{
      const {table}=get(),source=active&&column===active.column?active.source:column;
      const counts=ClusterLabels.groups(table,source);
      const existing=source===active?.source;
      draft={table,source,column:active?.column||ClusterLabels.output(table),entries:[]};
      el('annotationNote').textContent='Label '+source+' in a new '+draft.column+' column. The original data stays unchanged.';
      const replace=el('annotationReplace');
      replace.hidden=!active||existing;
      replace.textContent=replace.hidden?'':'Applying replaces the labels for '+active.source+' in this session.';
      el('annotationClear').disabled=!existing;
      el('annotationError').textContent='';filter.value='';
      const collator=new Intl.Collator('en',{numeric:true});
      list.replaceChildren();
      for(const k of [...counts.keys()].sort(collator.compare)){
        const row=document.createElement('label'),name=document.createElement('span');
        const count=document.createElement('span'),input=document.createElement('input');
        row.className='annotationRow';name.title=name.textContent=k;
        count.textContent=counts.get(k).toLocaleString('en-US');
        input.type='text';input.dataset.cluster=k;input.placeholder=k;
        input.setAttribute('aria-label','Label for '+k);
        input.value=existing?active.labels.get(k)||'':'';
        row.append(name,count,input);list.append(row);draft.entries.push({row,input,k})
      }
      update();dialog.showModal();filter.focus()
    }catch(e){toast(e.message)}
  }
  function apply(clear){
    try{
      const next=collect();
      invariant(clear||next.labels.size,'Enter a new label or use Clear labels to restore the original groups.');
      const previous=active;
      active=clear?null:next;
      close();
      try{onApply(next.source)}catch(e){active=previous;toast(e.message)}
    }catch(e){el('annotationError').textContent=e.message}
  }
  filter.oninput=()=>{
    const q=filter.value.trim().toLowerCase();
    for(const {row,input,k} of draft.entries)
      row.hidden=!k.toLowerCase().includes(q)&&!input.value.toLowerCase().includes(q)
  };
  list.oninput=()=>{el('annotationError').textContent='';update()};
  el('annotationExport').onclick=()=>{
    try{
      const text=ClusterLabels.csv(draft.table,collect());
      const link=document.createElement('a');
      link.href=URL.createObjectURL(new Blob([text],{type:'text/csv;charset=utf-8'}));
      link.download='Mosaic-Data-cluster-labels.csv';link.click();
      setTimeout(()=>URL.revokeObjectURL(link.href),10000)
    }catch(e){el('annotationError').textContent=e.message}
  };
  el('annotationApply').onclick=()=>apply(false);
  el('annotationClear').onclick=()=>apply(true);
  el('annotationCancel').onclick=dialog.oncancel=close;
  return {open,decorate,reset,state}
}
