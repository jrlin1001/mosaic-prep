/* One slide per row, one natural-log boundary per marker. This model never
   receives measurement rows or calls GateData.derive. */
'use strict';
const GateLedger=(()=>{
  function name(value,kind){
    const text=typeof value==='string'||Number.isFinite(value)?String(value).trim():'';
    invariant(text&&!/[\0\r\n]/.test(text),'Expected a nonempty '+kind+' name.');
    return text
  }
  function markerName(value){
    const key=name(value,'marker');
    invariant(key.toLowerCase()!=='slidename','slideName is reserved for the slide identifier.');
    return key
  }
  function boundary(value,raw,marker){
    const text=typeof value==='string'?value.trim():value;
    if(text==null||text===''||Number.isNaN(text)||typeof text==='string'&&/^nan$/i.test(text))return '';
    const numeric=typeof text==='string'&&/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(text)?Number(text):text;
    const limit=Number.isFinite(numeric)?(raw?Math.log(numeric):numeric):NaN;
    invariant(Number.isFinite(limit)&&Number.isFinite(GateMath.fromLogCut(limit)),
      'Invalid '+(raw?'raw':'ln')+' cutoff for '+marker+'.');
    return limit
  }
  function create(grid,units='cycif'){
    invariant(['cycif','ln','raw'].includes(units),'Unknown gate units.');
    invariant(Array.isArray(grid)&&Array.isArray(grid[0])&&/^slidename$/i.test(String(grid[0][0]).trim()),
      'The first column must be slideName.');
    const head=['slideName',...Array.from(grid[0].slice(1),markerName)],rows=[head];
    invariant(new Set(head).size===head.length,'Use unique marker columns.');
    const slides=new Map(),past=[],future=[];
    function addSlide(value){
      const key=name(value,'slide');
      invariant(!slides.has(key),'Duplicate slide name '+key+'.');
      const row=Array(head.length).fill('');
      row[0]=key;slides.set(key,row);rows.push(row);
      past.length=future.length=0;
      return key
    }
    for(let i=1;i<grid.length;i++){
      const input=grid[i];
      invariant(Array.isArray(input)&&input.length===head.length,'Check gate table column counts in row '+(i+1)+'.');
      addSlide(input[0]);
      const row=rows[i];
      for(let j=1;j<head.length;j++)row[j]=boundary(input[j],units==='raw',head[j])
    }
    if(units==='raw')units='ln';
    function rule(slide,marker){
      const j=head.indexOf(marker,1),cut=slides.get(slide)?.[j];
      if(!Number.isFinite(cut))return null;
      return units==='cycif'?{marker,threshold:cut,scale:'cycif',op:'>'}:
        {marker,threshold:GateMath.fromLogCut(cut)}
    }
    // History holds only changed cells and the names of appended columns.
    // Undoing an append also removes the blank cells in all other slides.
    function edit({row,width,added,changes},forward){
      if(forward)for(const marker of added){
        head.push(marker);
        for(const r of slides.values())r.push('')
      }
      for(const [j,before,after] of changes)row[j]=forward?after:before;
      if(!forward&&added.length)for(const r of rows)r.length=width
    }
    function put(slide,rules){
      const row=slides.get(slide),width=head.length,seen=new Set(),added=[],changes=[];
      invariant(row,'Unknown slide '+slide+'.');
      invariant(Array.isArray(rules),'Expected single-marker cutoffs.');
      for(const d of rules){
        invariant(d&&typeof d==='object'&&!('pair' in d),'Record single-marker cutoffs only.');
        const marker=markerName(d.marker);
        invariant(!seen.has(marker),'Duplicate cutoff for '+marker+'.');
        seen.add(marker);
        invariant(d.threshold===null||Number.isFinite(d.threshold),'Invalid cutoff for '+marker+'.');
        const cut=boundary(d.threshold,d.scale!=='cycif',marker);
        let j=head.indexOf(marker,1);
        if(j<0){
          if(cut==='')continue;
          j=width+added.length;added.push(marker)
        }
        if(row[j]!==cut)changes.push([j,row[j]??'',cut])
      }
      if(!changes.length)return false;
      const entry={row,width,added,changes};
      edit(entry,true);past.push(entry);future.length=0;
      if(past.length>80)past.shift();
      return true
    }
    function move(from,to,forward){
      if(!from.length)return false;
      const entry=from.pop();edit(entry,forward);to.push(entry);return true
    }
    const quote=v=>'"'+String(v).replaceAll('"','""')+'"';
    const csv=()=>rows.map(row=>row.map(quote).join(',')).join('\r\n')+'\r\n';
    return {rows,units,rule,put,addSlide,csv,undo:()=>move(past,future,false),redo:()=>move(future,past,true),
      canUndo:()=>!!past.length,canRedo:()=>!!future.length}
  }
  return {create}
})();
