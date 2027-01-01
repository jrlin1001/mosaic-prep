/* Store polygons in story coordinates. Sample the original centroids
   through the same registration used for drawing masks and centering cells. */
'use strict';
function createRoi({el,field,pointAt,get,onSelect,redraw,toast,clearHover,onCompare,onChange,onScope,onLocate,example}){
  const stage=field.parentElement;
  el('toggleInspector').insertAdjacentHTML('beforebegin',`
    <button type="button" id="roiButton" aria-label="Draw a polygon ROI" aria-pressed="false" disabled>
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 6l13-2 3 11-9 6-9-5z"/>
        <g fill="currentColor"><circle cx="5" cy="6" r="1.5"/><circle cx="18" cy="4" r="1.5"/>
        <circle cx="21" cy="15" r="1.5"/><circle cx="12" cy="21" r="1.5"/><circle cx="3" cy="16" r="1.5"/></g></svg>
      <span>ROI</span>
    </button>
    <button id="roiMenu" title="Manage ROIs and QC roles" aria-label="Manage, import or export ROIs" aria-haspopup="dialog">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 9l7 7 7-7"/></svg>
    </button>`);
  stage.insertAdjacentHTML('beforeend',`
    <div class="float" id="roiPanel" hidden>
      <div id="roiEdit" hidden>
        <small id="roiHint" role="status"></small>
        <div><button id="roiUndo" title="Undo last vertex (Backspace)">Undo</button>
          <button id="roiFinish" title="Finish ROI (Enter). Hold Shift to add cells.">Finish</button>
          <button id="roiCancel" title="Cancel drawing (Esc)">Cancel</button></div>
      </div>
      <div id="roiSummary" hidden>
        <div><button id="roiSelect" title="Select the cells in this ROI again. Hold Shift to add."></button>
          <button id="roiClear" aria-label="Remove current ROI" title="Remove ROI and keep the current cell selection">×</button></div>
        <small id="roiArea"></small><small id="roiValue"></small><small id="roiQc" hidden></small>
        <div class="roiTools">
          <button id="roiManage" title="Name, select and export regions"></button>
          <button id="roiCompare" title="Compare checked regions">Compare</button>
        </div>
      </div>
    </div>`);
  const button=el('roiButton'),panel=el('roiPanel');
  const dialog=document.createElement('dialog');
  dialog.id='roiManager';dialog.setAttribute('aria-labelledby','roiTitle');
  dialog.innerHTML=`
    <div class="line heading"><h2 id="roiTitle">Regions of interest</h2><button id="roiDone">Done</button></div>
    <div class="roiBar">
      <button id="roiImport">Import file</button>
      <input type="file" id="roiFile" accept=".geojson,.json,.csv" hidden>
      <button id="roiExample" hidden>Exemplar-001 ROIs</button>
      <span class="push"></span>
      <select id="roiFormat" aria-label="ROI export format">
        <option value="geojson">GeoJSON</option><option value="csv">Mosaic CSV</option><option value="qupath">QuPath GeoJSON</option>
      </select><button id="roiSave">Export checked</button>
    </div>
    <div class="roiBar"><label>File coordinates <select id="roiFrame"><option value="source">Original pixels</option>
      <option value="story">Story pixels</option></select></label><small id="roiCalibration"></small></div>
    <p id="roiStatus" role="status"></p>
    <div class="line"><label><input type="checkbox" id="roiAll"> All shapes</label>
      <small id="roiCheckedCount"></small></div>
    <div id="roiList"></div>
    <p id="roiNotice" role="status"></p>
    <small id="roiRoleHint" hidden>QC uses roles even when unchecked. <b>Include</b> limits QC to those areas. <b>Exclude</b> takes priority.</small>
    <small id="roiPrivacy">Geometry exports include names, categories, layers and available author and source metadata. Review before sharing.</small>
    <div class="line roiActions">
      <button id="roiMembership" title="Export one membership column per checked region for all cells">Membership CSV</button>
      <button id="roiAnalyze" title="Limit the table, Gates and UMAP to the union of checked regions">Analyze checked</button>
      <button id="roiUnion">Select union</button>
      <button id="roiCompareChecked" class="primary">Compare</button>
    </div>`;
  document.body.append(dialog);
  const regions=[];
  const roles={annotation:'Annotation',include:'Include',exclude:'Exclude'};
  const {isArea,register,mapShape}=RoiGeometry;
  const list=()=>regions.filter(isArea);
  const chosen=()=>regions.filter(r=>r.checked&&isArea(r));
  const checked=()=>chosen().map(r=>r.key);
  let revision=0;
  const union=()=>{
    const ids=new Set();
    for(const region of chosen())for(const id of region.ids)ids.add(id);
    return ids
  };
  let sequence=0,shape=null,draft=null,cursor=null,add=false,registration=null;
  let summaryShape=null,summaryTable=null,summaryColor=null;
  const format=value=>value.toLocaleString('en-US',{maximumSignificantDigits:4});
  function summarize(){
    const {table,color,image}=get(),{ids,area}=shape;
    panel.style.setProperty('--roi',shape.color);
    const canSelect=table.xy&&isArea(shape);
    el('roiSelect').hidden=!canSelect;
    el('roiSelect').textContent=shape.name+' · '+ids.length.toLocaleString('en-US')+(ids.length===1?' cell':' cells');
    el('roiSelect').title=shape.name+' · Select cells again. Hold Shift to add.';
    el('roiManage').textContent='ROIs ('+regions.length+')';
    el('roiCompare').disabled=!table.xy||!chosen().length;
    const mm2=area*(image.mpp/1000)**2;
    const size=mm2>0?format(mm2)+' mm²':format(area)+' px²';
    el('roiArea').textContent=!canSelect?shape.name:shape.outside?'Outside this field':shape.partial?'Partial ROI · '+size+' total':
      mm2>0?size+' · '+format(ids.length/mm2)+' cells/mm²':size;
    const qc=el('roiQc');
    qc.hidden=shape.qcRole==='annotation';
    qc.dataset.role=shape.qcRole;
    qc.textContent=(shape.qcRole==='include'?'+':'−')+' QC '+roles[shape.qcRole];
    const value=el('roiValue');
    value.textContent=value.title='';
    if(!ids.length||!color||color===table.key||!table.cols.includes(color))return;
    let n=0,sum=0;
    const binary=table.binary.has(color),numeric=table.ranges.has(color),counts=new Map();
    for(const id of ids){
      const row=table.index.get(id);
      if(!row)continue;
      const v=binary?GateData.status(table,color,row):row[color];
      if(v==null||v==='')continue;
      if(binary||numeric)sum+=v;
      else counts.set(v,(counts.get(v)||0)+1);
      n++
    }
    if(!n)return;
    const label=binary?color+' · '+(100*sum/n).toFixed(1)+'% positive':
      numeric?'Mean '+color+' · '+format(sum/n):'';
    if(label){
      value.textContent=label;value.title=label+' ('+n+' measured cells)'
    }else{
      const groups=[...counts].sort((a,b)=>b[1]-a[1]);
      value.textContent=groups[0][0]+' · '+(100*groups[0][1]/n).toFixed(1)+'%';
      value.title=color+' · '+n+' labeled cells\n'+groups.slice(0,20).map(([k,m])=>k+' · '+m).join('\n')
    }
  }
  function refresh(){
    const {table,raw,color,g}=get();
    if(regions.length&&registration!==g){
      registration=g;
      for(const region of regions)register(region,table,g);
      if(dialog.open)renderList();
      summaryShape=null;redraw(true);onChange()
    }
    if(draft&&(raw||!get().image)){draft=null;cursor=null}
    el('roiMenu').disabled=!get().image||!!draft;
    button.disabled=!get().image;
    button.title=draft?'Cancel ROI (Esc)':!table.xy?'Draw a polygon for Image QC':
      'Draw a polygon ROI. Hold Shift to add cells to the selection.';
    button.setAttribute('aria-pressed',String(!!draft));
    panel.hidden=raw||(!shape&&!draft);
    el('roiEdit').hidden=!draft;
    el('roiSummary').hidden=!!draft||!shape;
    if(draft){
      panel.style.removeProperty('--roi');
      el('roiUndo').disabled=!draft.length;
      el('roiFinish').disabled=draft.length<3;
      el('roiHint').textContent=draft.length<3?'Click to place ROI vertices':'Double-click or Enter to finish'
    }else if(shape&&(summaryShape!==shape||summaryTable!==table||summaryColor!==color)){
      summarize();summaryShape=shape;summaryTable=table;summaryColor=color
    }
  }
  function cancel(){
    draft=null;cursor=null;summaryShape=null;refresh();redraw()
  }
  function reset(){
    revision++;RoiGeometry.reset();
    dialog.close();el('roiList').replaceChildren();regions.length=0;sequence=0;
    el('roiFrame').value='source';el('roiFormat').value='geojson';status('');
    shape=registration=summaryShape=summaryTable=null;cancel();redraw(true)
  }
  function undo(){
    draft.pop();cursor=null;refresh();redraw()
  }
  function finish(shift){
    if(!draft||draft.length<3)return;
    const area=RoiGeometry.area(draft,true);
    if(!area){toast('Draw a polygon without crossing edges. Use Undo to move back.');return}
    do{sequence++}while(regions.some(r=>normal(r.name)==='roi'+sequence));
    const name='ROI '+sequence,key='roi-'+sequence;
    const color=sequence===1?'#ffe688':categoryColors[(sequence-2)%categoryColors.length];
    const {table,g}=get();registration=g;
    shape=register({type:'polygon',key,name,points:draft,holes:[],color,checked:true,qcRole:'annotation',
      layer:'General',category:'Unclassified',author:'',waypoint:(+el('waypoint').value||0)+1},table,g);
    regions.push(shape);cancel();if(table.xy)onSelect(shape.ids,add||shift);redraw(true);onChange()
  }
  el('roiFinish').onclick=e=>finish(e.shiftKey);
  el('roiUndo').onclick=undo;el('roiCancel').onclick=cancel;
  el('roiSelect').onclick=e=>onSelect(shape.ids,e.shiftKey);
  function changed(){
    summaryShape=null;refresh();redraw(true);onChange()
  }
  function remove(region){
    regions.splice(regions.indexOf(region),1);
    if(shape===region)shape=regions.at(-1)||null;
    if(!shape){dialog.close();el('roiList').replaceChildren()}
    changed();
    if(dialog.open)renderList()
  }
  function checkSummary(){
    const n=regions.filter(r=>r.checked).length,total=regions.length;
    el('roiAll').checked=n===total;
    el('roiAll').indeterminate=n>0&&n<total;
    el('roiCheckedCount').textContent=n+' of '+total+' checked';
    const distinct=union().size;
    el('roiSave').disabled=!n;
    el('roiAll').disabled=!total;
    el('roiRoleHint').hidden=!regions.some(r=>r.qcRole!=='annotation');
    el('roiUnion').disabled=el('roiAnalyze').disabled=!distinct;
    el('roiCompareChecked').disabled=el('roiMembership').disabled=!chosen().length||!get().table.xy;
    el('roiNotice').textContent=!total?'Draw a polygon on the tissue or import Viewer CSV or GeoJSON.':
      !n?'Choose one or more shapes.':!chosen().length?'Points and lines are annotations. Check an area to analyze cells.':
      !get().table.xy?'Image QC can measure pixels in checked areas. Cell selection requires centroids.':
      distinct.toLocaleString('en-US')+' distinct cells across checked regions. Overlapping cells count once in the union.'
  }
  function renderList(){
    calibration();
    const body=el('roiList');body.replaceChildren();
    if(regions.length){
      const head=document.createElement('div');head.className='roiColumns';
      head.innerHTML='<span>Name and shape</span><span>QC role</span><span>Category</span><span>Layer</span><span>Cells</span>';body.append(head)
    }
    for(const r of regions){
      const line=document.createElement('div');
      line.className='roiItem';line.dataset.roi=r.key;line.style.setProperty('--roi',r.color);
      const check=document.createElement('input'),name=document.createElement('input'),
        select=document.createElement('button'),del=document.createElement('button');
      check.type='checkbox';check.checked=r.checked;
      check.onchange=()=>{r.checked=check.checked;changed();checkSummary()};
      name.type='text';name.maxLength=512;name.value=r.name;name.title='Rename region';
      const dot=document.createElement('input'),details=document.createElement('div'),meta=document.createElement('small');
      dot.type='color';dot.value=r.color;dot.title='Change outline color';
      dot.onchange=()=>{r.color=dot.value;line.style.setProperty('--roi',r.color);changed()};
      const field=(key,maxLength)=>{
        const input=document.createElement('input');
        input.type='search';input.value=r[key];input.maxLength=maxLength;
        input.onchange=()=>{r[key]=input.value=input.value.trim()||r[key];changed()};
        input.onkeydown=e=>{if(e.key==='Enter')input.blur()};
        return input
      };
      const category=field('category',160),layer=field('layer',100);
      category.title='Category';layer.title='Layer';
      const role=document.createElement('select');
      role.className='roiRole';
      if(isArea(r)){
        for(const [value,label] of Object.entries(roles))role.add(new Option(label,value));
        role.title='QC uses all assigned roles, including unchecked areas. Exclude takes priority. Annotation leaves QC unchanged.';
        role.onchange=()=>{
          r.qcRole=line.dataset.role=role.value;
          changed();checkSummary()
        }
      }else{
        role.add(new Option('Annotation','annotation'));
        role.disabled=true;role.title='Points and lines are annotations only.'
      }
      role.value=line.dataset.role=r.qcRole;
      const type=({box:'Rectangle',ellipse:'Ellipse',polygon:'Polygon',point:'Point',line:'Line',polyline:'Polyline'})[r.type];
      const locator=document.createElement('button');
      locator.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="7"/><path d="M12 1v6m0 10v6M1 12h6m10 0h6"/></svg>';
      locator.title='Zoom to shape';locator.disabled=r.outside;
      locator.onclick=()=>{shape=r;dialog.close();refresh();redraw(true);onLocate(r.bounds)};
      meta.textContent=type+(r.outside?' · outside':r.partial?' · partial':'')+(r.holes.length?' · '+r.holes.length+(r.holes.length===1?' hole':' holes'):'')+
        (r.omero?.roi!=null?' · OMERO '+r.omero.roi:'')+(r.author?' · '+r.author:'');
      meta.title=meta.textContent+' · Waypoint '+(r.waypoints||[r.waypoint]).join(', ');
      details.append(name,meta);
      select.textContent=r.ids.length.toLocaleString('en-US')+(r.ids.length===1?' cell':' cells');
      select.disabled=!r.ids.length;
      if(!isArea(r)||!get().table.xy)select.textContent='—';
      select.title='Select these cells. Hold Shift to add.';
      select.onclick=e=>{shape=r;dialog.close();onSelect(r.ids,e.shiftKey);redraw(true)};
      del.textContent='×';del.title='Remove region and retain the current selection';
      del.onclick=()=>remove(r);
      function label(){
        check.setAttribute('aria-label','Check '+r.name);
        for(const [node,key] of [[role,'QC role of '],[category,'Category of '],[layer,'Layer of '],[dot,'Color of '],[locator,'Locate ']])
          node.setAttribute('aria-label',key+r.name);
        name.setAttribute('aria-label','Name of '+r.name);
        select.setAttribute('aria-label','Select '+r.name);
        del.setAttribute('aria-label','Remove '+r.name)
      }
      name.onchange=()=>{
        const next=name.value.trim();
        if(!next||regions.some(a=>a!==r&&normal(a.name)===normal(next))){
          name.value=r.name;el('roiNotice').textContent='Choose a unique, nonempty region name.';return
        }
        name.value=r.name=next;label();changed();checkSummary()
      };
      name.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();name.blur()}};
      label();line.append(check,dot,details,role,category,layer,select,locator,del);body.append(line)
    }
    checkSummary()
  }
  el('roiAll').onchange=e=>{
    for(const region of regions)region.checked=e.target.checked;
    changed();renderList()
  };
  function status(message,error=false){
    const info=el('roiStatus');info.textContent=message;info.hidden=!message;
    info.classList.toggle('error',error)
  }
  function calibration(){
    const {g}=get();
    el('roiCalibration').textContent=el('roiFrame').value==='source'?
      'Origin '+g.x+', '+g.y+' · scale '+format(g.kx)+(g.kx===g.ky?'':' / '+format(g.ky))+'×':
      'Unrotated story · origin 0, 0 · scale 1×'
  }
  function append({items,skipped=0,duplicates=0},source,embedded=false){
    const {g,table}=get(),names=new Set(regions.map(r=>normal(r.name)));
    const batch=[];
    let next=sequence,outside=0,partial=0;
    for(const item of items){
      const key='roi-'+(++next),base=item.name||'ROI '+next;
      let name=base;
      for(let suffix=2;names.has(normal(name));suffix++){
        const tag=' ('+suffix+')';name=base.slice(0,512-tag.length)+tag
      }
      const r={...item,name,key,checked:true,qcRole:item.qcRole||'annotation',original:source?{points:item.points,holes:item.holes}:null};
      try{register(r,table,g)}
      catch(e){if(!embedded)throw e;skipped++;continue}
      if(r.outside){outside++;continue}
      if(r.partial)partial++;
      names.add(normal(name));batch.push(r)
    }
    if(batch.length){
      sequence=next;registration=g;regions.push(...batch);
      shape=batch.find(isArea)||batch[0];
      if(get().raw)el('raw').click();
      changed()
    }
    const n=batch.filter(isArea).length;
    const notes=[n+' area'+(n===1?'':'s')+' added'];
    if(n<batch.length)notes.push(batch.length-n+' point/line marks');
    if(duplicates)notes.push(duplicates+' repeated waypoint copies combined');
    if(partial)notes.push(partial+' partial');
    if(outside)notes.push(outside+' outside this field');
    if(skipped)notes.push(skipped+' skipped');
    if(!batch.length)notes.push('Check file coordinates and slide identity.');
    status(notes.join(' · '),!batch.length);
    if(dialog.open)renderList();
    if(embedded&&(outside||skipped))toast(notes.join(' · '),5500)
  }
  function restore(){
    const {image}=get(),data=image.fileRois||image.storyRois;
    if(data&&(data.items.length||data.skipped))append(data,!!image.fileRois,true)
  }
  async function importRegions(read,source){
    const before=revision;
    try{
      const parsed=await read();
      if(revision===before)append(parsed,source)
    }catch(e){if(revision===before)status(e.message,true)}
  }
  el('roiFrame').onchange=calibration;
  el('roiImport').onclick=()=>el('roiFile').click();
  el('roiFile').onchange=e=>{
    const file=e.target.files[0];e.target.value='';if(!file)return;
    importRegions(async()=>{
      invariant(file.size<=20*1024*1024,'Choose an ROI file up to 20 MiB.');
      return RoiExchange.parse(await file.text(),/\.csv$/i.test(file.name)?'csv':'geojson')
    },el('roiFrame').value==='source')
  };
  el('roiExample').onclick=()=>importRegions(async()=>{
    const data=await example(),names=new Set(regions.map(r=>normal(r.name)));
    data.items=data.items.filter(r=>!names.has(normal(r.name)));
    invariant(data.items.length,'All four example regions are already here.');
    return data
  },true);
  el('roiSave').onclick=()=>{
    try{
      const {image,g}=get(),format=el('roiFormat').value,source=el('roiFrame').value==='source';
      const items=regions.filter(r=>r.checked).map(r=>source?{...r,...(r.original||mapShape(r,g.mask))}:r);
      const mpp=source?(g.kx===g.ky?image.mpp/g.kx:null):image.mpp;
      const text=RoiExchange.stringify(items,format,mpp);
      const link=document.createElement('a'),csv=format==='csv';
      link.download='Mosaic-Data-ROIs.'+(format==='qupath'?'qupath.geojson':format);
      link.href=URL.createObjectURL(new Blob([text],{type:csv?'text/csv;charset=utf-8':'application/geo+json'}));
      link.click();setTimeout(()=>URL.revokeObjectURL(link.href),10000)
    }catch(e){status(e.message,true)}
  };
  function open(){
    if(el('roiMenu').disabled)return;
    el('roiExample').hidden=!get().exemplar;
    renderList();dialog.showModal()
  }
  el('roiMenu').onclick=el('roiManage').onclick=open;
  el('roiAnalyze').onclick=()=>{dialog.close();onScope()};
  el('roiDone').onclick=()=>dialog.close();
  el('roiClear').onclick=()=>remove(shape);
  el('roiUnion').onclick=()=>{dialog.close();onSelect([...union()],false)};
  el('roiCompare').onclick=el('roiCompareChecked').onclick=()=>{dialog.close();onCompare()};
  el('roiMembership').onclick=()=>{
    // One row per cell ID allows the CSV to be joined again, including overlaps.
    const selected=chosen(),sets=selected.map(r=>new Set(r.ids));
    const headers=['CellID',...selected.map(r=>'"ROI_'+r.name.replaceAll('"','""')+'"')];
    const rows=[headers.join(',')];
    for(const id of get().table.index.keys())rows.push([id,...sets.map(ids=>+ids.has(id))].join(','));
    const a=document.createElement('a');
    a.download='Mosaic-Data-ROI-membership.csv';
    a.href=URL.createObjectURL(new Blob([rows.join('\r\n')],{type:'text/csv;charset=utf-8'}));
    a.click();setTimeout(()=>URL.revokeObjectURL(a.href),10000)
  };
  button.onclick=e=>{
    if(draft){cancel();return}
    if(get().raw)el('raw').click();
    clearHover();button.blur();draft=[];add=e.shiftKey;refresh();redraw()
  };
  // Do not let a drawing gesture start a pan or a delayed mask hit test.
  function location(e){
    const [x,y]=pointAt(e.offsetX,e.offsetY),{g}=get();
    return [clamp(x,0,g.w/g.kx),clamp(y,0,g.h/g.ky)]
  }
  for(const type of ['pointerdown','pointermove','pointerup','click','pointerleave']){
    field.addEventListener(type,e=>{
      if(!draft)return;
      e.stopImmediatePropagation();
      if(type==='pointerleave'){cursor=null;redraw();return}
      if(type==='pointermove'){cursor=location(e);redraw();return}
      if(type!=='click'||e.button)return;
      const p=location(e),q=pointAt(e.offsetX+1,e.offsetY),o=pointAt(e.offsetX,e.offsetY);
      const pixel=Math.hypot(q[0]-o[0],q[1]-o[1]);
      const near=(v,r)=>v&&Math.hypot(p[0]-v[0],p[1]-v[1])<=pixel*r;
      if(draft.length>=3&&(near(draft[0],6)||e.detail>=2&&near(draft.at(-1),5))){
        finish(e.shiftKey);return
      }
      if(near(draft.at(-1),1))return;
      if(!draft.length&&e.shiftKey)add=true;
      draft.push(p);cursor=null;refresh();redraw()
    },true)
  }
  document.addEventListener('keydown',e=>{
    if(!draft||e.defaultPrevented||e.ctrlKey||e.metaKey||e.altKey||document.querySelector('dialog[open]'))return;
    if(e.key!=='Escape'&&e.target.closest('input,select,textarea,button,[contenteditable],[role="separator"]'))return;
    if(!['Escape','Enter','Backspace'].includes(e.key))return;
    e.preventDefault();e.stopImmediatePropagation();
    if(e.key==='Escape')cancel();
    else if(e.key==='Enter')finish(e.shiftKey);
    else undo()
  },true);
  function draw(ctx,view,miniature){
    for(const region of regions)if(region!==shape)outline(ctx,view,miniature,region);
    if(shape)outline(ctx,view,miniature,shape);
    if(draft?.length&&!miniature)outline(ctx,view,false,null)
  }
  function outline(ctx,view,miniature,region){
    const editing=!region,points=editing?draft:region.points;
    const unit=1/view.scale;
    ctx.save();
    ctx.lineJoin='round';ctx.lineCap='round';
    ctx.beginPath();
    if(editing){
      ctx.moveTo(...points[0]);
      for(let i=1;i<points.length;i++)ctx.lineTo(...points[i]);
      if(cursor)ctx.lineTo(...cursor)
    }else RoiGeometry.trace(ctx,region,unit);
    const include=region?.qcRole==='include',exclude=region?.qcRole==='exclude';
    const ink=include?'#78f2c6':'#ff8593';
    if(include||exclude){
      ctx.fillStyle=ink+'20';ctx.fill('evenodd')
    }
    ctx.strokeStyle='#0b0d18';ctx.lineWidth=unit*(miniature?3:4);ctx.stroke();
    ctx.strokeStyle=region?.color||'#ffe688';
    ctx.lineWidth=unit*(miniature?1.4:region===shape?2.6:2);
    if(region&&(!region.checked||region.style?.dashed))ctx.setLineDash([4*unit,3*unit]);
    ctx.stroke();
    if((include||exclude)&&!miniature){
      // Preserve the category outline. Anchor a small upright + or − to the
      // boundary, even on a rotated or flipped waypoint.
      const {u,y,v}=region.bounds;
      const [a,b]=region.type==='polygon'?points[Math.floor(points.length/2)]:[u,(y+v)/2];
      const m=ctx.getTransform(),p=m.transformPoint({x:a,y:b}),ratio=unit*Math.hypot(m.a,m.b);
      ctx.setTransform(ratio,0,0,ratio,p.x,p.y);ctx.setLineDash([]);
      ctx.beginPath();ctx.arc(0,0,7.5,0,Math.PI*2);
      ctx.fillStyle='#10141e';ctx.fill();ctx.lineWidth=1.5;ctx.strokeStyle=ink;ctx.stroke();
      ctx.beginPath();ctx.lineWidth=2;ctx.moveTo(-3.5,0);ctx.lineTo(3.5,0);
      if(include){ctx.moveTo(0,-3.5);ctx.lineTo(0,3.5)}
      ctx.stroke()
    }
    if(editing){
      if(points.length>1){
        ctx.beginPath();ctx.moveTo(...(cursor||points.at(-1)));ctx.lineTo(...points[0]);
        ctx.setLineDash([4*unit,4*unit]);ctx.stroke();ctx.setLineDash([])
      }
      ctx.fillStyle='#191b24';
      for(let i=0;i<points.length;i++){
        ctx.beginPath();ctx.arc(...points[i],unit*(i?3:5),0,2*Math.PI);ctx.fill();ctx.stroke()
      }
    }
    ctx.restore()
  }
  return {draw,refresh,cancel,reset,list,checked,union,restore,open,all:()=>regions.slice()}
}
