(()=>{
'use strict';
const $=id=>document.getElementById(id), put=(id,t)=>$(id).textContent=t;
const iconPaths={
 embedding:'M5 7a1 1 0 1 1 2 0 1 1 0 1 1-2 0M8 11a1 1 0 1 1 2 0 1 1 0 1 1-2 0M3 13a1 1 0 1 1 2 0 1 1 0 1 1-2 0M13 16a1 1 0 1 1 2 0 1 1 0 1 1-2 0M18 18a1 1 0 1 1 2 0 1 1 0 1 1-2 0M17 12a1 1 0 1 1 2 0 1 1 0 1 1-2 0M15 5a1 1 0 1 1 2 0 1 1 0 1 1-2 0',
 info:'M12 3a9 9 0 1 1 0 18 9 9 0 1 1 0-18ZM12 11v5m0-9v.6',
 terminal:'M4 6l6 6-6 6m9 0h7',
 minus:'M5 12h14',plus:'M5 12h14M12 5v14',
 fit:'M3 9V4h5m8 0h5v5M8 20H3v-5m18 0v5h-5M8 9h8v6H8z',
 full:'M4 9V4h5m6 0h5v5M9 20H4v-5m16 0v5h-5',
 split:'M2 4h7v16H2zM12 4h10v16H12zM4 10h3v4H4z',
 sidebar:'M3 4h18v16H3zM15 4v16M7 9l3 3-3 3',
 layers:'M2 7l10 5 10-5-10-5ZM2 12l10 5 10-5M2 17l10 5 10-5',
 table:'M3 4h18v16H3zM3 9h18M3 15h18M10 9v11',
 gate:'M3 20V12h3v8M9 20V5h3v15M15 20v-9h3v9M21 3v18M2 20h20',
 chain:'M10 14a5 5 0 0 0 7 .4l4-4a5 5 0 0 0-7-7l-2 2M14 10a5 5 0 0 0-7-.4l-4 4a5 5 0 0 0 7 7l2-2',
 bin:'M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7',
 plot:'M3 3v18h18M8 15h.1m2.9-6h.1m3.9 4h.1m.9-8h.1M20 9h.1M11 17h.1M6 12h.1',
 search:'M10 3a7 7 0 1 1 0 14 7 7 0 1 1 0-14Zm5 12 6 6',
 download:'M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4',
 down:'M5 9l7 7 7-7',tune:'M3 6h3m5 0h10M3 18h10m5 0h3M6 4h5v4H6zM13 16h5v4h-5z',
 contour:'M2 13C2 4 13 3 19 6S21 20 12 20S2 18 2 13ZM6 13C6 6 18 6 18 12S6 19 6 13ZM10 12a2 2 0 1 0 4 0a2 2 0 1 0-4 0',
 reset:'M4 11a8 8 0 1 1 1 6M4 5v6h6',
 cross:'M12 4a8 8 0 1 1 0 16 8 8 0 1 1 0-16ZM12 1v5m0 12v5M1 12h5m12 0h5M11 12h2',
 pointer:'M4 3l16 9-7 1-3 7Z',close:'M6 6l12 12M6 18 18 6',
 eye:'M2 12S6 5 12 5s10 7 10 7-4 7-10 7S2 12 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z',
 hide:'M3 3l18 18M10 5q7-1 12 7l-3 4M6 7l-4 5q6 9 14 6'
};
const icon=k=>'<svg viewBox="0 0 24 24" aria-hidden="true" '+(k==='plot'?'style="stroke-width:2.45"':'')+'><path d="'+iconPaths[k]+'"/></svg>';
for(const el of document.querySelectorAll('[data-icon]')){
 el.insertAdjacentHTML('afterbegin',icon(el.dataset.icon));
 if(el.title)el.setAttribute('aria-label',el.title);
}
const fmt=(n,d=0)=>n.toLocaleString('en-US',{maximumFractionDigits:d,minimumFractionDigits:d});
const setOn=(el,on)=>el.setAttribute('aria-pressed',String(on));
const slider=el=>el.style.setProperty('--p',el.value/el.max*100+'%');
const field=$('field'),ctx=field.getContext('2d',{alpha:false}),plot=$('plot'),pc=plot.getContext('2d');
let selected=new Set(),mask='cell',visible=true,raw=false,only=false,scatter=false,sort='',order=1;
let z=1,cx=0,cy=0,angle=0,fx=1,fy=1,drag=null,brush=null,points=[],plotFrame=0,frame=0,activeRows=[],screenW=0,screenH=0;
let storyGroup=0,autoRGB=true,gateMix=null;
let image,g,overlay,overviewMask,openingView,channels=[],mix=[],rasters={},table=measurements(null),palette=paletteFor(table,''),cfg={};
let baseTable=GateData.source(table,[]),linkGroup=true,matched={cols:[],links:[],unmatched:[]},shown=table.cols,gating=false;
let qcOpen=false,joined=null,comparing=false,mapOpen=false,mapPairs={},scatterSettings=null;
const mapKind=$('mapKind'),mapAxes=()=>mapPairs[mapKind.value];
let revision=0,loading=false,stopped=false,lastError='',lastMissing='',toastTimer,reportTimer,clickCount=0,hoverCount=0;
const missing=new Set(), one=()=>selected.size===1?table.index.get(selected.values().next().value):null;
const valueAt=(row,k)=>row?.[k], idOf=r=>r[table.key], hasPoint=r=>table.xy&&Number.isFinite(r?.[table.xi])&&Number.isFinite(r?.[table.yi]);
const pos=r=>g.image(r[table.xi]+.5,r[table.yi]+.5);
function toast(msg,ms=5000){
  clearTimeout(toastTimer);put('toast',msg);$('toast').hidden=!msg;
  if(msg&&ms)toastTimer=setTimeout(()=>$('toast').hidden=true,ms)
}
function warn(e){lastError=e.message||String(e);toast(lastError,8000);reportSoon()}
function uiTag(tag,text,cl){
  const el=document.createElement(tag);if(text!=null)el.textContent=text;if(cl)el.className=cl;return el
}
function show(id,title){
  for(const k of ['choose','info','clients','help'])$(k).hidden=k!==id;
  put('dlgTitle',title);if(!$('notes').open)$('notes').showModal();$('notes').scrollTop=0;
}
$('close').onclick=()=>$('notes').close();
$('about').onclick=()=>show('help','Mosaic Data · 1.8.1');
$('api').onclick=()=>{
  show('clients','Universal API · v1');
  const field=table.binary.keys().next().value||'';
  const snippet=field&&/^[A-Za-z0-9_-]+$/.test(field)?field:'';
  put('examples',[
    'MATLAB', 'v = mosaicData.attach("URL");',snippet?'v.selectGate("'+snippet+'");':'', 'ids = v.getSelection();',
    '\nPython', 'v = Viewer.attach("URL")', snippet?'v.select_gate("'+snippet+'")':'', 'ids = v.get_selection()',
    '\nR', 'v <- mosaicData(url = "URL")', snippet?'v$selectGate("'+snippet+'")':'', 'ids <- v$getSelection()'
  ].filter(Boolean).join('\n'));
  put('selPreview','Selection · '+(selected.size?[...selected].slice(0,16).join(', ')+(selected.size>16?' …':''):'No cells selected'))
};
$('copyURL').onclick=async()=>{
  try{await navigator.clipboard.writeText(location.href);put('copyURL','Copied');setTimeout(()=>put('copyURL','Copy session URL'),1800)}
  catch{put('selPreview','Copy the URL from your browser address bar.')}
};
async function request(path,data){
  const r=await fetch(path,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
  if(!r.ok)throw Error((await r.json()).error||'Session request failed.');
  return r
}
const json=async(path,data)=>(await request(path,data)).json();
$('shutdown').onclick=async()=>{
  stopped=true;await json('close',{}).catch(()=>{});$('notes').close();
  document.body.replaceChildren(uiTag('p','Session ended. You can close this tab.'));document.body.style.padding='30px';
};
async function fileFor(file,url){
  const {name,size}=file;
  if(size<16*1024**2||/\.(?:png|jpe?g|csv|tsv|txt)$/i.test(name)){
    return new File([await (await request(url)).blob()],name);
  }
  // Align small HTTP reads to 512 KiB pages and reuse nearby tile data.
  const cache=new Map(),unit=524288;
  async function fetchBytes(a,b){
    const r=await fetch(url,{headers:{Range:'bytes='+a+'-'+(b-1)}});
    if(r.status!==206)throw Error('Could not read '+name+'. Check that the file is still available.');
    return r.arrayBuffer()
  }
  async function range(a,b){
    if(b<=a)return new ArrayBuffer(0);
    if(b-a>unit*2)return fetchBytes(a,b);
    const parts=[];
    for(let i=Math.floor(a/unit)*unit;i<b;i+=unit){
      if(!cache.has(i)){
        if(cache.size>=40)cache.delete(cache.keys().next().value);
        cache.set(i,fetchBytes(i,Math.min(i+unit,size)).catch(e=>{cache.delete(i);throw e}))
      }
      const raw=await cache.get(i);parts.push(raw.slice(Math.max(0,a-i),Math.min(b-i,unit)))
    }
    return parts.length===1?parts[0]:new Blob(parts).arrayBuffer()
  }
  return {name,size,url,arrayBuffer:()=>range(0,size),slice:(a=0,b=size)=>({
    arrayBuffer:()=>range(a,Math.min(size,b)),text:async()=>new TextDecoder().decode(await range(a,Math.min(size,b)))
  })};
}
async function configured(group='file'){
  const c=await json(group==='file'?'config':group+'/config'),local={};
  await Promise.all(Object.entries(c.inputs).map(async ([k,v])=>{
    if(k==='table')invariant(v.size<=256*1024**2,'Reduce the measurement table to 256 MiB or less.');
    local[k]=await fileFor(v,group+'/'+k)
  }));
  return {...c,...local}
}
function boundsInput(id){
  const s=$(id).value.trim();
  return s?s.split(/[\s,]+/).map(Number):null
}
$('openFiles').onclick=()=>{show('choose','Open local files');put('loadError','')};
$('openNow').onclick=()=>load(async()=>{
  const files={};
  for(const k of ['story','mask','nuclei','table'])files[k]=$(k+'File').files[0];
  invariant(files.story,'Choose the local story or image first.');
  return {...files,fromBrowser:true,idColumn:$('keyField').value.trim(),bounds:boundsInput('bounds')}
});
$('tryDemo').onclick=$('demoSynthetic').onclick=()=>load(()=>configured('synthetic'));
$('demoFull').onclick=()=>load(async()=>{
  try{return await configured('full')}
  catch(e){throw Error('Could not open the full Exemplar story. From a GitHub checkout, run python tools/prepare_demo.py first, or use the 4× preview.')}
});
$('demoLow').onclick=()=>load(()=>configured('low'));
const exampleRois=async()=>RoiExchange.parse(await (await request('Exemplar-001-rois.geojson')).text(),'geojson');
$('demoRois').onclick=()=>load(async()=>({...await configured('rois'),roiDemo:true}));
async function load(provider,initial=false){
  if(loading)return;loading=true;clearTimeout(reportTimer);
  $('busy').hidden=false;put('busy','Opening dataset…');put('loadError','');
  $('tryDemo').disabled=$('demoSynthetic').disabled=$('openNow').disabled=$('demoFull').disabled=$('demoRois').disabled=$('demoLow').disabled=true;
  try{
    const c=await provider();
    invariant(!c.table||c.table.size<=256*1024**2,'Reduce the measurement table to 256 MiB or less.');
    const [im,cell,nucleus,t]=await Promise.all([MosaicSources.open(c.story),
      c.mask?MosaicMasks.open(c.mask):null,c.nuclei?MosaicMasks.open(c.nuclei):null,
      c.table?c.table.arrayBuffer().then(async bytes=>{
        if(c.fromBrowser)c.csvRevision=await csvDigest(bytes);
        return measurements(new TextDecoder().decode(bytes),c.idColumn,c.table.name)
      }):measurements(null)]);
    invariant(!cell||!nucleus||(cell.width===nucleus.width&&cell.height===nucleus.height),'Both label masks must use the same source dimensions.');
    const map=registration(im,cell||nucleus,c.bounds);
    // A source checkout can run the example before its annotated HTML is built.
    if(c.roiDemo&&!im.storyRois?.items.length){
      im.fileRois=await exampleRois();
      if(im.waypoints[1])im.start=1
    }
    const source=GateData.source(t,im.channels);
    const preset=c.synthetic?{marker:'CD3',threshold:.5}:c.demoGate;
    const starter=preset&&GateData.allowed(source,preset.marker)?preset:null;
    const active=GateData.derive(source,starter?[starter]:[]);
    autoRGB=true;gateMix=null;
    image=im;cfg=c;rasters={cell,nucleus};g=map;baseTable=source;table=active;
    imageQc.reset();
    linkGroup=true;gating=false;matched={cols:[],links:[],unmatched:[]};
    $('tryDemo').hidden=!!c.synthetic;mask=cell?'cell':nucleus?'nucleus':'cell';
    selected.clear();clickCount++;hoverCount++;raw=false;visible=true;only=false;scatter=false;lastError='';lastMissing='';
    put('file',image.title);$('file').title=c.story.name;document.title=image.title+' · Mosaic Data';
    $('search').value='';$('other').replaceChildren();$('extra').open=false;
    $('mode').value=cell||nucleus?'outline':'center';
    $('alpha').value=cell||nucleus?42:90;
    $('notes').close();toast('');setOn($('raw'),false);setOn($('visible'),true);
    $('waypoint').replaceChildren(...image.waypoints.map((w,i)=>new Option(w.name,i)));
    $('storyPanel').hidden=!image.waypoints.length;
    $('group').replaceChildren(...image.groups.map((a,i)=>new Option(a.name,i)));
    $('group').hidden=image.groups.length<=1;
    $('maskPanel').hidden=!cell&&!nucleus&&!t.xy;
    $('cell').disabled=!cell;$('nucleus').disabled=!nucleus;
    document.querySelector('.seg').hidden=!cell&&!nucleus;
    $('drawer').hidden=!table.rows.length&&!cell&&!nucleus;
    changeMask(mask);visit(image.start||0);
    setTable(active,c.colorBy||(starter?starter.marker+'p':''));panel(false,!!starter);
    if(starter){
      editor.focus(starter.marker);
      $('mode').value='both';$('alpha').value=70;refreshLayer()
    }
    if(c.demoGate)toast('Example cutoff for Exemplar-001. Set thresholds for your own data.',5500);
    if(!t.rows.length)togglePanel(false);
    if(c.colorBy&&$('color').value!==c.colorBy){
      lastError='Unknown table column '+c.colorBy;toast(lastError,9000)
    }
    openingView={mask,mode:$('mode').value,opacity:$('alpha').value,color:$('color').value};
    $('resetView').disabled=false;
    resize();syncAlignment();
    if(g.source.startsWith('Inferred'))toast('Assuming both images show the same full field. Check alignment in the header.',7500);
    if(!t.rows.length&&overlay)toast('Click a label to select its ID. Add a table in Files for measurements.');
    if(!overlay&&t.rows.length&&!t.xy)toast('No label mask or centroid coordinates. Only the table and plot can be linked.');
  }catch(e){
    if(!image||$('notes').open){show('choose','Open local files');put('loadError',e.message)}
    lastError=e.message;if(image)toast(lastError,9000)
  }finally{
    loading=false;$('busy').hidden=true;
    $('tryDemo').disabled=$('demoSynthetic').disabled=$('openNow').disabled=$('demoFull').disabled=$('demoRois').disabled=$('demoLow').disabled=false;
    redraw();if(!initial)reportSoon()
  }
}
function syncAlignment(){
  const scale=Math.abs(g.kx-g.ky)<.012?+g.kx.toFixed(3)+'×':'Custom';
  put('alignment',scale);
  $('alignment').append(uiTag('span',scale==='Custom'?' alignment':' · '+image.width+' × '+image.height));
  if(missing.size)$('alignment').prepend('⚠ ');
  $('alignment').classList.toggle('warn',missing.size>0||g.source.startsWith('Inferred'));
  $('alignment').title=(missing.size?'Unmatched labels detected · ':'')+g.source+' · Click to check alignment or enter crop coordinates'
}
$('alignment').onclick=()=>{
  if(!image)return $('openFiles').click();
  show('info','Resolution and registration');
  const m=rasters[mask];
  put('dimensions',image.format+' · '+image.width+' × '+image.height+' px'+(m?'  /  '+m.format+' labels · '+m.width+' × '+m.height+' px · '+m.bits+' bit':'  /  No label mask'));
  put('geometry',g.source+' · X scale '+(+g.kx.toFixed(5))+' · Y scale '+(+g.ky.toFixed(5))+'. Full-mask bounds ['+g.bounds.join(', ')+'].');
  put('warnings',missing.size?'Observed '+missing.size+' labels without measurement rows in sampled tiles. Examples include '+[...missing].slice(0,8).join(', ')+'.':'');
  $('reframe').value=cfg.bounds?.join(', ')||'';put('alignError','')
};
$('applyBounds').onclick=()=>{
  try{
    const b=boundsInput('reframe');g=registration(image,rasters[mask],b);cfg.bounds=b;missing.clear();if(gating)updatePreview(editor.preview());
    syncAlignment();$('notes').close();refresh();redraw()
  }catch(e){put('alignError',e.message)}
};
function changeMask(k){
  mask=k;overlay?.destroy();overlay=rasters[k]?new LabelOverlay(rasters[k],redraw,warn):null;
  overviewMask?.destroy();overviewMask=null;overview.invalidate();
  missing.clear();syncAlignment();setOn($('cell'),k==='cell');setOn($('nucleus'),k==='nucleus');
  for(const o of $('mode').options)o.disabled=o.value==='center'?!table.xy:!overlay
}
const contrast=createContrast({redraw,toast});
function channelUI(){
  channels=image.channels.map((c,i)=>({...c,...mix[i]}));
  syncGateChannels(editor.axes(),true)
}
function channelRows(){
  contrast.connect(image);
  $('channels').replaceChildren();$('other').replaceChildren();
  const layers=gateMix?.layers||mix;
  const order=gateMix?.order||channels.map((_,i)=>i);
  for(const i of order){
    const c=gateMix?{...image.channels[i],...layers[i]}:channels[i];
    const el=uiTag('div',null,'ch'),eye=uiTag('button',null,'eye');
    const color=uiTag('input'),label=uiTag('span',c.name),gain=uiTag('input'),out=uiTag('output');
    el.append(eye,color,label,gain,out);label.title=c.name;eye.title='Toggle '+c.name;eye.setAttribute('aria-label',eye.title);
    color.type='color';color.title='Color of '+c.name;color.disabled=c.rgb||!!gateMix;gain.type='range';gain.min=0;gain.max=200;
    gain.setAttribute('aria-label',c.name+' gain');
    const update=()=>{
      el.classList.toggle('off',!c.on);setOn(eye,c.on);eye.innerHTML=icon(c.on?'eye':'hide');
      color.value=c.color;el.style.setProperty('--c',c.color);gain.value=c.gain;slider(gain);out.textContent=Math.round(c.gain)+'%';
      layers[i]={on:c.on,gain:c.gain,color:c.color}
    };
    const onToggle=()=>{
      if(gateMix){redraw();reportSoon()}else bindData()
    };
    eye.onclick=()=>{c.on=!c.on;update();onToggle()};
    gain.oninput=()=>{const off=!c.on;c.gain=+gain.value;c.on=true;update();if(off)onToggle();redraw();reportSoon()};
    color.oninput=()=>{c.color=color.value;update();changeColor();redraw()};
    color.onchange=()=>bindData();
    contrast.attach(el,i);
    $(gateMix||c.on||channels.length<=4?'channels':'other').append(el);update()
  }
  linkChannelLabels();
  $('extra').hidden=!$('other').children.length;$('extra').querySelector('summary').textContent='Other channels ('+$('other').children.length+')';
}
function visit(i){
  const way=image.waypoints[i];
  invariant(way||(!image.waypoints.length&&!i),'Unknown waypoint.');
  $('waypoint').value=String(i);storyGroup=way?.group||0;
  put('desc',way?.description||'');$('desc').hidden=!way?.description;
  mix=structuredClone(way?.mix||image.groups[0].mix);channelUI();
  angle=(way?.angle||0)*Math.PI/180;fx=way?.flipH?-1:1;fy=way?.flipV?-1:1;
  inspect();
  if(way&&!way.fit){cx=way.x;cy=way.y;z=way.scale*screenW}else fit();
  redraw();reportSoon()
}
function countMode(counts){
  const button=$('gateCountMode');
  setOn(button,counts);
  button.title=counts?'Show percentages first':'Show counts first';
  $('gates').dataset.primary=counts?'counts':'percentages'
}
$('gateCountMode').onclick=()=>countMode($('gates').dataset.primary!=='counts');
function setTable(t,preferred=''){
  if(mapOpen||comparing||qcOpen)panel(false);
  qc.reset();roi.reset();join.reset();annotations.reset();compare.reset();joined=null;scatterSettings=null;
  $('joinData').disabled=!t.rows.length;
  resetPlotZoom();resetScope(t);
  countMode(false);
  focused=false;reference=null;focusGains.clear();focusIndex=-1;
  filterKeys='';autoY=false;$('gateFilter').replaceChildren();$('plotScale').value='ln';plotFitted=true;
  $('plotInk').value='density';$('jetKey').hidden=false;plotCache=null;
  contourCount=10;manager.reset();writer.reset();gateView='gates';previewLayer=null;contours=null;
  table=t;sort=t.key;order=1;only=false;missing.clear();syncAlignment();$('search').value='';
  $('mode').querySelector('[value="center"]').disabled=!t.xy;
  if(!t.xy&&$('mode').value==='center'&&overlay)$('mode').value='outline';
  $('maskPanel').hidden=!overlay&&!t.xy;
  if(t.rows.length)$('drawer').hidden=false;
  bindData(preferred,{reset:true});roi.restore()
}
const unique=a=>[...new Set(a)];
const composite=GateData.composite,intensity=GateData.intensity;
function groupData(){
  return GateData.linked(table,channels,image.groups[storyGroup]?.order)
}
function brighten(name){
  $('color').value=name;
  if(overlay&&$('mode').value==='outline')$('mode').value='both';
  if(+$('alpha').value<65)$('alpha').value=72;
  changeColor();showMasks()
}
const current=()=>({table,base:baseTable,cfg,image,joined});
const exportAll=()=>downloadRows(table.index.keys(),'cells');
// Attach a single table by stable cell IDs. Validate all gate dependencies
// against the candidate table before swapping the live rows and palettes.
function attachData(result){
  invariant(!manager.records.batch(),'End the current gate review before changing data.');
  invariant(!editor.dirty(),'Apply, record or revert the current gate edits before changing data.');
  const source=result?baseTable:joined.source;
  const candidate=result?GateData.source(result.base,image.channels):source;
  let derived;
  try{derived=GateData.derive(candidate,table.defs)}
  catch(e){
    if(!result)throw Error('Remove the applied gates that depend on the added columns first. '+e.message);
    throw e
  }
  const before=result?$('color').value:joined.color;
  const target=result?Embedding.annotation(candidate,result.columns):before;
  const mapping=annotations.state();
  const decorated=annotations.decorate(derived);
  if(mapping&&!candidate.cols.includes(mapping.source))annotations.reset();
  joined=result?{...result,source,color:before}:null;
  cellHover.clear();
  if(mapOpen||comparing)panel(false);
  compare.reset();
  baseTable=candidate;table=decorated;manager.rebind();qc.rebind();regionKey="";
  bindData(target??before,{rules:true});
  if(result){
    const added=Object.keys(mapPairs).find(method=>mapPairs[method]?.some(k=>result.columns.includes(k)));
    if(added)mapKind.value=added;
    panel(!!added,false,!!added);
    if(target)brighten(target);
    $('sheet').scrollLeft=0;
    toast(fmt(result.matched)+' cells matched · '+result.columns.length+' columns added',3200)
  }else{
    resetPlotZoom();
    toast('Added columns removed. The source file is unchanged.',3000)
  }
}
const join=createJoin({el:$,get:()=>({...current(),example:!!cfg.exemplar}),
  onJoin:attachData,onRemove:()=>attachData(null),
  onDownload:()=>downloadRows(table.index.keys(),'joined'),
  example:async()=>{
    if(!cfg.exemplar)return null;
    const name='Exemplar-001-umap.csv';
    return new File([await (await request(name)).blob()],name)
  }
});
$('joinData').onclick=()=>join.open();
const writer=csvWriter({get:current,json,onExport:exportAll,toast,onSaved:reportSoon});
const manager=gateManager({get:current,onEdit:openRule,onRender:renderRules,onWrite:saveCsv,toast,
  dirty:()=>editor.dirty(),onRecordChange:()=>editor.reload()});
function saveCsv(){if(manager.records.active())return manager.records.csv();writer.open(editor.dirty())}
function openRule(d){
  panel(false,true);
  if(d.pair)editor.pair(...d.pair);
  else editor.focus(d.marker)
}
function renderRules(defs,color){
  const next=annotations.decorate(GateData.derive(baseTable,defs));
  cfg.demoGate=null;lastError='';table=next;
  bindData(color??$('color').value,{rules:true});
  if(color&&table.cols.includes(color))brighten(color)
}
function pickGate(ids){
  selected=new Set(ids);only=false;clickCount++;
  $('search').value='';setOn($('raw'),raw=false);refresh()
}
const markerColor=k=>matched.links.find(l=>l.value===k)?.ch.color||GateData.binaryColors.positive;
const editor=gateEditor({el:$,records:manager.records,markerColor,onApply:({defs,colorBy})=>manager.apply(defs,colorBy),onSelect:pickGate,onView:k=>{standardLayer();brighten(k)},
  onPreview:updatePreview,onExport:exportAll,onManage:manager.open,onWrite:saveCsv,onError:warn,
  isLocked:manager.isLocked,canReplace:manager.canReplace});
$('manageGates').onclick=manager.open;
let gateView='gates',previewLayer=null,contours=null,contourCount=10;
// Focus can use any individual plane, including one outside the current mix.
// The underlying channel group still drives linked table columns and API state.
let focused=false,focusIndex=-1,reference=null;
const focusGains=new Map();
function planeFor(marker){
  if(!marker||!image)return -1;
  const candidates=image.channels.map((ch,i)=>({ch,i}));
  let hits=candidates.filter(({ch})=>ch.name===marker);
  if(!hits.length)hits=candidates.filter(({ch})=>normal(ch.name)===normal(marker));
  return hits.length===1&&!hits[0].ch.rgb?hits[0].i:-1
}
// A transient group shares the calibration of each plane, but owns its gains
// and visibility. The story group, data links and API commands remain intact.
function syncGateChannels(a,force=false){
  const toggle=$('gateRGB'),picker=$('group'),hint=$('gateRGBHint');
  const two=gating&&a.two;
  const x=two?planeFor(a.x):-1,y=two?planeFor(a.y):-1;
  const available=two&&x>=0&&y>=0&&x!==y;
  const active=autoRGB&&available;
  toggle.hidden=!two;toggle.disabled=!available;
  setOn(toggle,active);
  toggle.title=active?'Restore the story group':'Show DNA in blue, X in green and Y in red';
  let message='';
  if(two&&!available)message='Gate RGB needs separate image planes for X and Y. Showing the story group.';
  if(force||!!gateMix!==active||active&&(gateMix.x!==x||gateMix.y!==y)){
    picker.querySelector('[value="rgb"]')?.remove();
    gateMix=null;
    if(active){
      // Prefer the current DNA cycle. A marker used as an axis keeps its axis color.
      const nuclei=channels.map((c,i)=>i).filter(i=>i!==x&&i!==y&&!channels[i].rgb&&
        /^(dna|dapi|hoechst)/.test(normal(channels[i].name)));
      const dna=nuclei.find(i=>mix[i].on)??nuclei[0];
      const layers=mix.map(()=>({on:false})),order=[];
      const enable=(i,color)=>{
        order.push(i);layers[i]={on:true,color,gain:mix[i].gain||100}
      };
      if(dna!=null)enable(dna,'#0000ff');
      enable(x,'#00ff00');enable(y,'#ff0000');
      const label=channels[x].name+' × '+channels[y].name;
      gateMix={x,y,dna,layers,order,label};
      picker.add(new Option(label,'rgb'))
    }
    picker.value=active?'rgb':String(storyGroup);
    picker.hidden=!active&&image.groups.length<=1;
    channelRows();reportSoon()
  }
  if(gateMix&&gateMix.dna==null)message='No separate DNA plane. Showing X and Y only.';
  hint.hidden=!message;hint.textContent=message
}
$('gateRGB').onclick=()=>{
  autoRGB=!autoRGB;updatePreview(editor.preview())
};
function focusControls(){
  const before=focused?focusIndex:-1;
  const a=editor.axes(),target=a.two?a.y:a.x;
  syncGateChannels(a);
  focusIndex=planeFor(target);
  const button=$('gateFocus');
  button.disabled=focusIndex<0;
  if(focused&&focusIndex<0&&gating)toast('No separate image plane for '+target+'. Restored the channel group.');
  focused=focused&&gating&&focusIndex>=0;
  // Preserve a preexisting lock on leaving focus. A user can unlock X to
  // adjust the reference without changing which plane appears on screen.
  if(before!==(focused?focusIndex:-1))reportSoon();
  if((!focused||!a.two)&&autoY){$('gateFilter').value='all';autoY=false}
  if(focused&&a.two){
    // Preserve a manual unlock across X/Y swaps so a second click can undo the swap.
    if(reference&&reference.x===a.y&&reference.y===a.x){
      reference={x:a.x,y:a.y,wasLocked:a.lockX}
    }else if(!reference||reference.x!==a.x){
      reference={x:a.x,y:a.y,wasLocked:a.lockX};editor.setReference(true);
      if(!$('gateFilter').value||$('gateFilter').value==='all')autoY=true
    }else reference.y=a.y
  }else if(reference){
    if(a.two&&a.x===reference.x)editor.setReference(reference.wasLocked);
    reference=null
  }
  $('mixPanel').hidden=focused;$('focusPanel').hidden=!focused;
  contrast.focus(focused?focusIndex:-1);
  setOn(button,focused);
  put('focusButton',a.two?'Focus Y':'Focus');
  button.title=button.disabled?'This marker has no separate grayscale image plane':
    focused?'Return to the full channel group (G)':'Show '+target+' alone in grayscale (G)';
  if(focused){
    put('focusMarker',(a.two?'Y  ·  ':'')+target);
    const sliderEl=$('focusGain');
    if(!focusGains.has(focusIndex))focusGains.set(focusIndex,mix[focusIndex].gain||100);
    sliderEl.value=focusGains.get(focusIndex);
    slider(sliderEl);put('focusLevel',sliderEl.value+'%');
    $('focusReference').hidden=!a.two;
    put('focusReference',a.two?'X reference  ·  '+a.x+(editor.axes().lockX?'  ·  Locked':''):'')
  }
}
function focusMix(){
  return mix.map((layer,i)=>i===focusIndex?
    {on:true,color:'#ffffff',gain:+$('focusGain').value}:{on:false})
}
$('gateFocus').onclick=$('endFocus').onclick=()=>{
  focused=!focused;updatePreview(editor.preview());reportSoon()
};
$('focusGain').oninput=()=>{
  const el=$('focusGain');focusGains.set(focusIndex,+el.value);
  slider(el);put('focusLevel',el.value+'%');redraw()
};
let filterKeys='',autoY=false;
function filterControls(x,y){
  const select=$('gateFilter'),signature=JSON.stringify([x,y]);
  if(filterKeys!==signature){
    const last=select.value;
    const options=y?[['all','All calls'],['any','Any positive'],['x',x+'+  (X)'],['y',y+'+  (Y)'],['both','Double positive']]:
      [['all','All calls'],['any','Positive only']];
    select.replaceChildren(...options.map(([v,label])=>new Option(label,v)));
    if(options.some(([v])=>v===last))select.value=last;
    filterKeys=signature
  }
  if(autoY&&y)select.value='y';
  $('filterRow').hidden=false;put('colorLabel','Table color');
  return select.value
}
$('gateFilter').onchange=()=>{autoY=false;updatePreview(editor.preview());showMasks()};
function standardLayer(){
  if(gating){gateView='gates';updatePreview(null,true)}
}
function updatePreview(p,standard=false){
  focusControls();
  if(gating&&!standard&&!p)p=editor.preview();
  const bar=$('gateViews'),legend=$('gateLegend'),key=$('previewKey');
  key.replaceChildren();key.hidden=true;
  $('filterRow').hidden=true;put('colorLabel','Color by');
  bar.hidden=!gating||!table.rows.length;
  previewLayer=null;contours=null;legend.hidden=true;
  if(!bar.hidden){
    for(const btn of bar.querySelectorAll('[data-view]')){
      setOn(btn,btn.dataset.view===gateView&&!standard);
      btn.disabled=btn.dataset.view==='density'?!table.xy:!overlay&&!table.xy
    }
    const x=p?.x,y=p?.y;
    if(x&&(overlay||table.xy)){
      const value=rule=>{
        if(!rule.imported)return row=>GateMath.call(row[rule.marker],rule);
        const k=[...table.binary].find(([,d])=>d.marker===rule.marker)?.[0];
        return row=>GateData.status(table,k,row)
      };
      const xv=value(x),yv=y&&value(y);
      function category(row){
        if(!row)return 4;
        const a=xv(row),b=y?yv(row):0;
        return a==null||b==null?4:a+b*2
      }
      const title=x.marker+(y?' × '+y.marker:'');
      if(gateView==='density'&&table.xy){
        legend.textContent=title+' · '+(y?'Double-positive':'Positive')+' density contours';
        const control=uiTag('label',null,'contourKey');
        control.innerHTML=icon('contour')+'Contours';
        const select=uiTag('select'),range=uiTag('small');
        select.id='contourCount';select.setAttribute('aria-label','Tissue contour levels');
        select.append(...Density.contourCounts.map(n=>new Option(n,n)));
        select.value=String(contourCount);
        control.append(select,range);key.append(control);
        function trace(){
          const levels=Density.contourLevels(contourCount);
          contours=gateContours(table.rows,r=>hasPoint(r)&&category(r)===(y?3:1),pos,image,levels);
          const pct=levels.map(t=>Math.round(t*1000)/10);
          range.textContent=pct[0]+'–'+pct.at(-1)+'% of peak';
          control.title=pct.join('%, ')+'% of peak density'
        }
        select.onchange=()=>{contourCount=+select.value;trace();invalidateLayers()};
        trace()
      }else if(gateView==='intensity'){
        const marker=(focused&&y?y:x).marker;
        previewLayer=paletteFor(table,marker);
        legend.textContent=marker+' · intensity'
      }else{
        const positive=y?'#39d9a0':markerColor(x.marker);
        const colors=['#617494',positive,'#ff6985','#ffdc69','#988b9c'],bytes=colors.map(rgb);
        const filter=filterControls(x.marker,y?.marker);
        const included=i=>filter==='all'||(i>0&&i<4&&(filter==='any'||i===3||
          (filter==='x'&&i===1)||(filter==='y'&&i===2)));
        const code=id=>{
          const c=category(table.index.get(id));
          return included(c)?c:0
        };
        previewLayer={category:code,positiveOnly:filter!=='all',bytes:id=>bytes[code(id)],color:id=>colors[code(id)]};
        legend.textContent=title+' · '+(editor.applied()?'Gates':'Preview')+
          (filter==='all'?'':' · '+$('gateFilter').selectedOptions[0].text);
        const labels=y?['Neither',x.marker+' only',y.marker+' only','Both +']:['Negative',x.marker+'+'];
        labels.forEach((text,i)=>{
          const dot=uiTag('i',null,'key'),label=uiTag('span',text);
          dot.style.setProperty('--c',colors[i]);label.prepend(dot);
          label.classList.toggle('muted',!included(i));key.append(label)
        })
      }
      if(gateView==='intensity'){
        const bar=uiTag('i',null,'heatbar');key.append('Low',bar,'High')
      }
      key.hidden=false;legend.hidden=false
    }else if(gateView!=='gates'){
      legend.textContent='Set a valid threshold first';legend.hidden=false
    }
  }
  invalidateLayers()
}
for(const btn of $('gateViews').querySelectorAll('[data-view]'))btn.onclick=()=>{
  gateView=btn.dataset.view;updatePreview(editor.preview());showMasks()
};
// Only a new table or a gate edit can change the plot inputs. Image controls
// must leave the pending cutoffs, reference lock, scales and axes alone.
function bindPlots(markers,reset){
  mapPairs=Embedding.pairs(table.numeric);
  const previous=mapKind.value,available=Object.keys(mapPairs).filter(method=>mapPairs[method]);
  mapKind.replaceChildren(...available.map(method=>new Option(Embedding.labels[method],method)));
  if(!reset&&available.includes(previous))mapKind.value=previous;
  mapKind.disabled=available.length<2;
  $('qcTab').disabled=$('compareTab').disabled=$('umapTab').disabled=!table.rows.length;
  $('umapTab').title=available.length?'View '+available.map(k=>Embedding.labels[k]).join(' or ')+' linked to tissue':
    'Add precomputed UMAP or t-SNE coordinates by cell ID';
  if(mapOpen&&!available.length)plotMode(false);
  const axes=table.numeric,standard=['ECAD','CD45'];
  const defaults=standard.every(k=>markers.includes(k))?standard:
    unique([...markers.filter(k=>!/^(DNA|DAPI|Hoechst)/i.test(k)),...markers,...axes]);
  $('gateTab').disabled=!markers.length;$('manageGates').disabled=!markers.length&&!table.binary.size;
  $('gateCount').hidden=!table.binary.size;put('gateCount',table.binary.size);
  updateRegion(transform());
  editor.configure(table,baseTable,markers,defaults,region);
  const old=[$('xCol').value,$('yCol').value];
  const pair=!reset&&old.every(k=>axes.includes(k))?old:defaults;
  for(const [i,id] of ['xCol','yCol'].entries()){
    $(id).replaceChildren(...axes.map(k=>new Option(k,k)));
    $(id).value=pair[i]||pair[0]||''
  }
  $('plotTab').disabled=axes.length<2
}
function bindData(preferred,{reset=false,rules=false}={}){
  const add=$('joinData');
  add.classList.toggle('attached',!!joined);
  add.querySelector('span').textContent=joined?'Data · '+joined.columns.length:'Add data';
  add.title=joined?'Review, export or remove joined columns':'Add data by cell ID';
  add.setAttribute('aria-label',add.title);
  add.querySelector('svg').innerHTML='<path d="'+iconPaths[joined?'chain':'plus']+'"/>';
  const last=$('color').value,prev=matched;
  matched=groupData();
  const follows=linkGroup&&matched.cols.length>0;
  setOn($('linkGroup'),linkGroup);$('linkGroup').disabled=!table.rows.length;
  const hint=$('linkHint');
  hint.hidden=!linkGroup||!table.rows.length||(!matched.unmatched.length&&follows);
  hint.textContent=matched.unmatched.length?(follows?'Unmatched · ':'All columns · no match for ')+matched.unmatched.join(', '):'All columns · no channels enabled';
  const visibleCols=new Set([table.key,annotations.state()?.column,...(joined?.columns||[]),...matched.cols,table.xi,table.yi,'Area']);
  shown=follows?table.cols.filter(k=>visibleCols.has(k)):table.cols;
  if(!shown.includes(sort)){sort=table.key;order=1}
  const all=GateData.markers(baseTable);
  if(reset||rules)bindPlots(all,reset);
  else if(gating&&!editor.axes().two){
    editor.draw();
    if(previewLayer&&gateView==='gates')updatePreview(editor.preview())
  }
  const priority=matched.links.map(l=>l.value).filter(k=>all.includes(k));
  const panelMarkers=unique([...priority.filter(k=>!/^DNA|^DAPI|^Hoechst/i.test(k)),...priority]);
  const gates=matched.links.filter(l=>l.gate);
  const special=[];
  if(priority.length&&!table.cols.includes(intensity))special.push(new Option('Group intensity',intensity));
  if(table.binary.size&&!table.cols.includes(composite))special.push(new Option('Group gates',composite));
  const cols=follows?unique([...matched.cols,...table.cols]):table.cols;
  $('color').replaceChildren(new Option('Single color',''),...special,...cols.map(k=>new Option(k===table.key?'Cell ID':k,k)));
  let color=preferred??last;
  if(preferred===undefined&&!gating&&linkGroup&&prev.cols.includes(last)&&!matched.cols.includes(last))
    color=table.binary.has(last)?(gates[0]?.gate||composite):(panelMarkers[0]||'');
  if(color===composite&&!table.binary.size)color='';
  $('color').value=color;
  if($('color').selectedIndex<0)$('color').value='';
  $('umapColor').replaceChildren(...[...$('color').options].map(o=>new Option(o.text,o.value)));
  linkChannelLabels();
  if((scatter&&$('plotTab').disabled)||(gating&&$('gateTab').disabled))panel(false);
  changeColor();renderGrid();refresh()
}
function linkChannelLabels(){
  const channelNames=matched.links;
  for(const label of document.querySelectorAll('.ch span')){
    const item=channelNames.find(l=>l.ch.name===label.textContent);
    delete label.dataset.linked;label.onclick=null;
    if(!item)continue;
    label.dataset.linked=item.value||item.gate;
    label.title='Color by '+label.dataset.linked;
    label.onclick=()=>{standardLayer();brighten(label.dataset.linked)}
  }
}
$('linkGroup').onclick=()=>{linkGroup=!linkGroup;bindData()};
function changeGroup(i){
  storyGroup=i;mix=structuredClone(image.groups[i].mix);channelUI()
}
$('group').onchange=()=>{
  if($('group').value==='rgb')return;
  if(gateMix)autoRGB=false;
  changeGroup(+$('group').value);bindData()
};
$('reset').onclick=()=>{
  if(gateMix){contrast.reset(gateMix.order);channelUI();redraw();return}
  const group=image.groups[storyGroup];
  contrast.reset(mix.flatMap((v,i)=>v.on||group.mix[i].on||group.order?.includes(i)?[i]:[]));
  $('group').onchange()
};
$('waypoint').onchange=()=>{visit(+$('waypoint').value);bindData()};
function changeColor(){
  $('umapColor').value=$('color').value;
  palette=GateData.palette(table,$('color').value,matched.links);
  $('gradient').hidden=!palette.scale;
  if(palette.scale){put('lo',fmt(palette.scale[0],2));put('hi',fmt(palette.scale[1],2))}
  inspect();
  $('categories').replaceChildren();$('categories').hidden=!palette.categories.size;
  const legend=[...palette.categories];
  if(!table.binary.has($('color').value)&&legend.length<=200)
    legend.sort(([a],[b])=>a.localeCompare(b,'en',{numeric:true}));
  for(const [k,v] of legend.slice(0,16)){
    const label=uiTag('span',k),dot=uiTag('i',null,'key');dot.style.setProperty('--c',v);label.prepend(dot);$('categories').append(label)
  }
  if(palette.categories.size>16)$('categories').append(uiTag('span','+'+(palette.categories.size-16)+' more'));
  roi.refresh();refreshLayer();schedulePlot()
}
function invalidateLayers(){
  overlay?.invalidate();overviewMask?.invalidate();overview.invalidate();redraw()
}
function refreshLayer(){
  slider($('alpha'));put('opacity',$('alpha').value+'%');invalidateLayers();reportSoon()
}
function showMasks(){
  if(!visible)$('visible').click();if(raw)$('raw').click();refreshLayer()
}
for(const k of ['cell','nucleus'])$(k).onclick=()=>{changeMask(k);showMasks();inspect()};
$('color').oninput=()=>{standardLayer();changeColor();showMasks()};
$('mode').oninput=$('alpha').oninput=showMasks;
$('visible').onclick=()=>{visible=!visible;setOn($('visible'),visible);if(raw)$('raw').click();refreshLayer()};
$('raw').onclick=()=>{raw=!raw;setOn($('raw'),raw);roi.refresh();redraw();reportSoon()};
function layoutButtons(){
  const full=document.body.classList.contains('max'),side=$('toggleSidebar');
  const open=!full&&!$('sidebar').hidden;
  setOn($('expand'),full);
  side.setAttribute('aria-expanded',String(open));
  side.title=(open?'Hide':'Show')+' sidebar (B)';
  side.setAttribute('aria-label',side.title);layoutPlots();reportSoon()
}
$('toggleSidebar').onclick=()=>{
  const open=$('toggleSidebar').getAttribute('aria-expanded')==='true';
  document.body.classList.remove('max');
  $('sidebar').hidden=open;layoutButtons()
};
$('expand').onclick=()=>{document.body.classList.toggle('max');layoutButtons()};
const wheelScale=delta=>Math.exp(clamp(-delta*.002,-.4,.4));
const overview=createOverview({el:$,redraw,reportSoon,onZoom:delta=>zoom(wheelScale(delta)),
  onClose(){overviewMask?.destroy();overviewMask=null},
  renderLayers(context,view){
    if(!raw&&!overviewMask&&overlay){
      overviewMask=new LabelOverlay(overlay.reader,()=>{overview.invalidate();redraw()},warn,{overview:true})
    }
    return drawLayers(context,view,overviewMask,true)
  },
  onMove(x,y,relative){
    if(!image)return;
    cx=relative?cx+x:x;cy=relative?cy+y:y;
    constrain();redraw();reportSoon()
  }
});
// Camera operates in unrotated story pixels. Use the inverse of the exact
// display matrix when resolving pointer hits and reporting a viewport.
function transform(){
  return new DOMMatrix().translate(screenW/2,screenH/2).scale(fx,fy).rotate(angle*180/Math.PI).scale(z).translate(-cx,-cy)
}
function pointAt(x,y){const p=transform().inverse().transformPoint({x,y});return [p.x,p.y]}
function limits(){
  const c=Math.abs(Math.cos(angle)),s=Math.abs(Math.sin(angle));
  const w=(c*screenW+s*screenH)/z,h=(s*screenW+c*screenH)/z;
  const x=Math.max(0,cx-w/2),y=Math.max(0,cy-h/2);
  return {x,y,w:Math.min(image.width,cx+w/2)-x,h:Math.min(image.height,cy+h/2)-y,scale:z}
}
function viewport(){
  const a=limits(),[x,y]=g.mask(a.x,a.y);
  return [x,y,Math.min(g.x+g.w-x,a.w*g.kx),Math.min(g.y+g.h-y,a.h*g.ky)]
}
function scaleFor(w,h){
  const c=Math.abs(Math.cos(angle)),s=Math.abs(Math.sin(angle));
  return Math.min(screenW/(c*w+s*h),screenH/(s*w+c*h))
}
function fit(){if(!image)return;cx=image.width/2;cy=image.height/2;z=scaleFor(image.width,image.height);redraw();reportSoon()}
function constrain(){
  cx=clamp(cx,0,image.width);cy=clamp(cy,0,image.height);
  const min=scaleFor(image.width,image.height);
  z=clamp(z,min*.7,Math.max(32,16*g.kx,min*3))
}
function zoom(n,x=screenW/2,y=screenH/2){
  if(!image)return;
  const [u,v]=pointAt(x,y);z*=n;constrain();
  const [a,b]=pointAt(x,y);cx+=u-a;cy+=v-b;constrain();redraw();reportSoon()
}
function frameBounds([x,y,w,h]){
  invariant(g.contains(x+w/2,y+h/2),'The requested region is outside this story.');
  [cx,cy]=g.image(x+w/2,y+h/2);z=scaleFor(w/g.kx,h/g.ky);constrain();redraw();reportSoon()
}
function locate(ids){
  let left=Infinity,right=-Infinity,top=Infinity,bottom=-Infinity;
  for(const id of ids){
    const r=table.index.get(id);if(!hasPoint(r))continue;
    const x=r[table.xi]+.5,y=r[table.yi]+.5;
    if(!g.contains(x,y))continue;
    left=Math.min(left,x);right=Math.max(right,x);top=Math.min(top,y);bottom=Math.max(bottom,y)
  }
  invariant(isFinite(left),'No matching centroids inside this image.');
  const margin=Math.max(62,.10*Math.max(right-left,bottom-top));
  frameBounds([left-margin,top-margin,right-left+2*margin,bottom-top+2*margin])
}
function redraw(){if(!frame)frame=requestAnimationFrame(paint)}
// Both panes share display settings and classification. Read label tiles
// independently to avoid replacing the detail view's queue during navigation.
function drawLayers(ctx,view,labels,miniature=false){
  const mode=$('mode').value,qcLayer=qcOpen&&qc.layer(),colors=qcLayer||previewLayer||palette;
  let pending=0;
  if(!raw){
    const before=missing.size,opacity=+$('alpha').value/100;
    const gateStyle=!!qcLayer||!!colors.category&&gating&&!contours,positiveOnly=!!colors.positiveOnly;
    if(gateStyle&&visible&&opacity){
      ctx.save();ctx.fillStyle='#000';ctx.globalAlpha=opacity*(focused ? .14 : .42);
      ctx.fillRect(0,0,image.width,image.height);ctx.restore()
    }
    if(visible&&contours&&opacity){
      ctx.save();ctx.globalAlpha=opacity;
      Density.stroke(ctx,contours,view.scale);
      ctx.restore()
    }
    if(labels)pending+=labels.draw(ctx,view,g,{mode,visible:visible&&!contours,opacity,gateStyle,positiveOnly,palette:colors,matched:table.index,missing,selected});
    if(missing.size!==before){
      if(!before){
        syncAlignment();
        toast('Some labels have no measurement row. Check the resolution button for details.',6500)
      }
      reportSoon()
    }
    if(mode==='center'&&table.xy&&(visible||selected.size)){
      ctx.save();
      const unit=(miniature?clamp(view.scale/g.kx,.32,1):1)/view.scale;
      for(const row of table.rows){
        if(!hasPoint(row))continue;
        const id=idOf(row),pick=selected.has(id);if((!visible||contours)&&!pick)continue;
        const [x,y]=pos(row);if(x<view.x||x>view.x+view.w||y<view.y||y>view.y+view.h)continue;
        const code=gateStyle?colors.category(id):1,positive=code>0&&code<4;
        if(positiveOnly&&!positive&&!pick)continue;
        ctx.globalAlpha=pick?1:gateStyle?opacity*(positive?2-opacity:.24):opacity;
        ctx.fillStyle=pick?'#ffe176':colors.color(id);
        ctx.beginPath();ctx.arc(x,y,(pick?4:gateStyle&&positive?2.7:2.1)*unit,0,Math.PI*2);ctx.fill();
        if(gateStyle&&(pick||positive)){
          ctx.strokeStyle=pick?'#fff':'#07080e';ctx.lineWidth=1.25*unit;ctx.stroke()
        }
      }
      ctx.restore()
    }
  }
  if(!raw)roi.draw(ctx,view,miniature);
  return pending
}
// Viewport analysis is a display filter. Retain all raw measurements,
// selections and rules for the API, Gate manager and CSV write-back.
let region=null,regionKey='',localScope=false,roiScope=false;
const scopeButton=$('cellScope'),analysisRows=()=>region?.rows??table.rows;
function scopeLabel(){
  setOn(scopeButton,localScope);
  scopeButton.classList.toggle('roi-scope',roiScope);
  scopeButton.querySelector('span').textContent=roiScope?'ROIs · '+fmt(region.rows.length):localScope?'Visible cells':'All cells';
  scopeButton.setAttribute('aria-label',localScope?'Return to all cells':'Limit analysis to visible cells');
  scopeButton.title=scopeButton.disabled?'Visible cells requires X and Y centroids.':
    roiScope?'Analyzing checked ROIs. Click for all cells. Applied gates still classify the whole table.':
    localScope?fmt(region.rows.length)+' of '+fmt(table.rows.length)+' cells in the image viewport. Click for all cells.':
    'Limit the table, plots, Auto and gate counts to visible cells. Gates and CSV writes always apply to all cells.'
}
function resetScope(t){
  cellHover.clear();
  localScope=false;roiScope=false;region=null;regionKey='';scopeButton.disabled=!t.xy;scopeLabel();
  if(qc.filtered())updateRegion(transform())
}
function updateRegion(matrix){
  // Quality filters intersect the spatial scope. Keep original indices so the
  // gates use the same rows as the table, Compare, scatter and linked UMAP.
  const filter=qc.filtered(),view=localScope&&!roiScope;
  if(!localScope&&!filter){
    if(!region)return false;
    region=null;regionKey='';cellHover.clear();scopeLabel();return true
  }
  const key=view?[matrix.a,matrix.b,matrix.c,matrix.d,matrix.e,matrix.f,screenW,screenH,...g.bounds].join(','):roiScope?'rois':'all';
  if(regionKey===key&&region?.source===table)return false;
  const viewport=view?cellsInView(table,g,matrix,screenW,screenH):null;
  const ids=roiScope?roi.union():null;
  const indices=[],rows=[];
  for(let j=0,n=viewport?.indices.length??table.rows.length;j<n;j++){
    const index=view?viewport.indices[j]:j,row=table.rows[index],id=idOf(row);
    if((!ids||ids.has(id))&&(!filter||filter.has(id))){indices.push(index);rows.push(row)}
  }
  const spatial=roiScope?'Checked ROIs':view?'Visible cells':'';
  const scope=filter?[spatial,'QC '+qc.filterName()].filter(Boolean).join(' · '):spatial;
  regionKey=key;
  if(region?.source===table&&region.scope===scope&&region.rows.length===rows.length&&
    indices.every((n,i)=>n===region.indices[i]))return false;
  region={rows,indices,source:table,roi:roiScope,qc:!!filter,scope};scopeLabel();cellHover.clear();
  return true
}
function useRoiScope(){
  // Changing the checked set must not leave stale gate counts or a stale plot.
  regionKey='';
  if(roi.checked().length){
    localScope=roiScope=true;updateRegion(transform())
  }else resetScope(table);
  $('sheet').scrollTop=0;resetPlotZoom();editor.setSubset(region);refreshRows();reportSoon()
}
scopeButton.onclick=()=>{
  if(!table.xy)return;
  if(localScope)resetScope(table);
  else{
    localScope=true;updateRegion(transform());
    toast('Visible cells · Applied gates and CSV writes still cover all cells.',3500)
  }
  $('sheet').scrollTop=0;resetPlotZoom();editor.setSubset(region);refreshRows();reportSoon()
};
function paint(){
  frame=0;if(!image||!screenW||!screenH||stopped)return;
  constrain();const view=limits(),matrix=transform(),dpr=field.width/screenW;
  if(updateRegion(matrix)){editor.setSubset(region);refreshRows()}
  ctx.setTransform(1,0,0,1,0,0);ctx.fillStyle=focused?'#080808':'#05060a';ctx.fillRect(0,0,field.width,field.height);
  ctx.setTransform(new DOMMatrix().scale(dpr).multiply(matrix));
  const layers=contrast.layers(focused?focusMix():gateMix?.layers||mix);
  if(focused){ctx.save();ctx.filter='grayscale(1)'}
  const result=image.draw(ctx,{...view,scale:view.scale*dpr},layers,redraw);
  if(focused)ctx.restore();
  if(result.missing&&lastMissing!==image.lastError){lastMissing=image.lastError;warn(Error(image.lastError||'Missing source tiles.'))}
  const pending=result.waiting+drawLayers(ctx,view,overlay);
  if(overview.visible()){
    const label=focused?image.channels[focusIndex].name:gateMix?.label||image.groups[storyGroup]?.name||'';
    overview.draw(image,layers,label,matrix.inverse(),screenW,screenH,focused,raw)
  }
  $('busy').hidden=!pending&&!loading;
  if(!loading)put('busy',pending?'Loading tiles · '+pending:'');
  const b=$('bubble'),r=one();b.hidden=true;
  if(!raw&&hasPoint(r)){
    const [u,v]=pos(r),{x,y}=matrix.transformPoint({x:u,y:v}),offset=clamp(Math.sqrt((+r.Area||125)/Math.PI)*z/g.kx*.85+4,8,65);
    if(x>0&&x+offset+115<screenW&&y>offset+35&&y<screenH){
      b.hidden=false;b.textContent='Cell '+idOf(r);b.style.left=x+offset+'px';b.style.top=y-offset-23+'px'
    }
  }
  put('fit',+(z*100).toFixed(z<.1?2:0)+'%');
  const unit=image.mpp||1,target=92*unit/z,power=10**Math.floor(Math.log10(target));
  const dist=power*(target/power>=5?5:target/power>=2?2:1);
  $('scale').firstElementChild.textContent=+dist.toPrecision(4)+(image.mpp?' µm':' px');
  $('scale').lastElementChild.style.width=dist*z/unit+'px'
}
function resize(){
  const prev=image&&screenW?scaleFor(image.width,image.height):null,ratio=Math.min(2,devicePixelRatio||1);
  screenW=Math.max(1,field.clientWidth);screenH=Math.max(1,field.clientHeight);
  field.width=Math.round(screenW*ratio);field.height=Math.round(screenH*ratio);
  if(image&&prev){z*=scaleFor(image.width,image.height)/prev;redraw();reportSoon()}
}
async function hit(x,y){
  if(!image)return {};
  const [u,v]=pointAt(x,y),[a,b]=g.mask(u,v);
  if(!g.contains(a,b))return {};
  if($('mode').value==='center'&&table.xy){
    let id=0,best=6/z;
    for(const r of table.rows){
      if(!hasPoint(r))continue;
      const [rx,ry]=pos(r),d=Math.hypot(rx-u,ry-v);if(d<best){id=idOf(r);best=d}
    }
    return {x:Math.floor(a),y:Math.floor(b),id}
  }
  return {x:Math.floor(a),y:Math.floor(b),id:overlay?await overlay.labelAt(a,b):0}
}
field.onwheel=e=>{e.preventDefault();zoom(wheelScale(e.deltaY),e.offsetX,e.offsetY)};
field.onpointerdown=e=>{
  if(e.button||!image)return;field.setPointerCapture(e.pointerId);
  drag={x:e.offsetX,y:e.offsetY,cx,cy,inverse:transform().inverse()};field.style.cursor='grabbing'
};
let hoverFrame=0;
const cellHover=createCellHover({
  el:$,pos,transform,hasPoint,
  get:()=>({image,g,z,table,matched,scatter,gating,editor,points,umap:mapOpen}),
  cancelHit(){hoverCount++;cancelAnimationFrame(hoverFrame);$('cursor').hidden=true}
});
const roi=createRoi({
  el:$,field,pointAt,toast,example:exampleRois,clearHover:()=>cellHover.clear(),
  get:()=>({table,g,image,raw,exemplar:cfg.exemplar,color:$('color').value}),
  onScope(){
    only=false;$('search').value='';togglePanel(true);useRoiScope();
    toast('Analyzing checked ROIs. Applying gates and updating CSV still cover all cells.',4500)
  },
  onLocate({x,y,u,v}){
    if(raw)$('raw').click();
    cx=(x+u)/2;cy=(y+v)/2;
    z=scaleFor(Math.max(100/g.kx,(u-x)*1.3),Math.max(100/g.ky,(v-y)*1.3));
    constrain();redraw();reportSoon()
  },
  redraw(changed){if(changed)overview.invalidate();redraw()},
  onChange(){
    qc.roisChanged();
    if(roiScope)useRoiScope();
    else if(comparing)compare.refresh(true);
    reportSoon()
  },
  onCompare:()=>panel(false,false,false,true,true),
  onSelect(ids,add){
    if(!add)selected.clear();
    for(const id of ids)selected.add(id);
    only=false;clickCount++;$('search').value='';setOn($('raw'),raw=false);refresh()
  }
});
const annotations=createAnnotations({
  el:$,get:()=>({table}),toast,
  onApply(source){
    const column=annotations.state()?.column||source;
    table=annotations.decorate(GateData.derive(baseTable,table.defs));
    if(updateRegion(transform()))editor.setSubset(region);
    bindData(column);
    compare.setGroup(column);
    if(column&&table.cols.includes(column))brighten(column)
  }
});
const compare=createCompare({
  el:$,toast,onSelect:pickGate,onAnnotate:annotations.open,
  get:()=>({table,rows:analysisRows(),selected,rois:roi.list(),checked:roi.checked(),
    annotation:annotations.state(),axes:editor.axes()})
});
const gallery=createGallery({
  el:$,toast,onPick:id=>choose(id,false,true),
  get:()=>({image,g,table,selected,rows:analysisRows(),reader:overlay?.reader,mask,angle,fx,fy,focused,
    layers:contrast.layers(focused?focusMix():gateMix?.layers||mix),qc:qc.result()})
});
const imageQc=createImageQc({
  el:$,get:()=>({image,g,reader:rasters[mask],mask,rois:roi.list().filter(r=>r.checked)}),
  locate({x,y,w,h}){
    cx=x+w/2;cy=y+h/2;z=scaleFor(w*1.08,h*1.08);
    constrain();redraw();reportSoon()
  }
});
const qc=createQc({
  el:$,get:()=>({table:baseTable,rois:roi.list()}),toast,
  manage:()=>roi.open(),onSelect:pickGate,onGallery:()=>gallery.open('flagged'),
  onChange(){
    regionKey='';updateRegion(transform());editor.setSubset(region);
    $('sheet').scrollTop=0;resetPlotZoom();refreshRows();inspect();invalidateLayers();reportSoon()
  },
  onOverlay(){showMasks();invalidateLayers()}
});
field.onpointermove=e=>{
  if(!image)return;
  const x=e.offsetX,y=e.offsetY,num=++hoverCount;
  cancelAnimationFrame(hoverFrame);
  if(drag){
    const a=drag.inverse.transformPoint({x,y}),b=drag.inverse.transformPoint(drag);
    cx=drag.cx+b.x-a.x;cy=drag.cy+b.y-a.y;constrain();redraw();$('cursor').hidden=true;return
  }
  if(e.buttons||e.pointerType==='touch')return;
  hoverFrame=requestAnimationFrame(async()=>{
    try{
      const r=await hit(x,y);if(num!==hoverCount)return;
      $('cursor').hidden=r.x==null;
      put('cursor',(r.id?'Cell '+r.id+'  ·  ':'')+'X '+r.x+'   Y '+r.y);
      cellHover.tissue(r.id,e.clientX,e.clientY)
    }catch(err){if(num===hoverCount)warn(err)}
  })
};
field.onpointerup=async e=>{
  const prior=drag;drag=null;field.style.cursor='crosshair';
  if(prior&&Math.hypot(e.offsetX-prior.x,e.offsetY-prior.y)<4){
    const num=++clickCount;
    try{const {id}=await hit(e.offsetX,e.offsetY);if(num===clickCount&&(id||!e.shiftKey))choose(id,e.shiftKey,false)}catch(err){warn(err)}
  }else reportSoon()
};
field.onlostpointercapture=field.onpointercancel=()=>{drag=null;field.style.cursor='crosshair'};
$('plus').onclick=()=>zoom(1.25);$('minus').onclick=()=>zoom(.8);$('fit').onclick=fit;
$('home').onclick=()=>{if(image)$('waypoint').onchange()};
// Reset presentation only. Reopening the table would discard drafts, locks,
// review history and CSV write-back state.
$('resetView').onclick=()=>{
  if(!image||loading)return;
  roi.cancel();contrast.reset();contourCount=10;
  document.body.classList.remove('max');
  $('sidebar').hidden=false;
  overview.reset();
  togglePanel(!!table.rows.length);layoutButtons();
  $('sidebar').scrollTop=0;$('extra').open=false;
  resize();
  autoRGB=true;focused=false;focusGains.clear();gateView='gates';
  autoY=false;$('gateFilter').value='all';
  visible=true;raw=false;linkGroup=true;
  setOn($('visible'),true);setOn($('raw'),false);
  countMode(false);qc.resetView();resetScope(table);resetPlotZoom();editor.setSubset(null);
  if(mask!==openingView.mask)changeMask(openingView.mask);
  $('mode').value=openingView.mode;$('alpha').value=openingView.opacity;
  $('plotScale').value=mapOpen?'raw':'ln';plotFitted=true;plotCache=null;brush=null;
  if(mapOpen){[$('xCol').value,$('yCol').value]=mapAxes();scatterSettings.scale='ln';scatterSettings.ink='density'}
  $('plotInk').value=mapOpen?'table':'density';$('jetKey').hidden=mapOpen;
  $('gateRawTicks').checked=$('plotRawTicks').checked=false;
  if(!$('gateTab').disabled)$('gateFit').click();
  visit(image.start||0);
  bindData(mapOpen&&joined?Embedding.annotation(table,joined.columns)||openingView.color:openingView.color);
  updatePreview(gating?editor.preview():null);
  if(gating)editor.draw();
  schedulePlot();reportSoon()
};
function inspect(){
  gallery.refresh();
  const n=selected.size,r=one(),area=$('selection');
  $('clear').disabled=$('export').disabled=$('only').disabled=!n;
  put('only',fmt(n)+' selected');setOn($('only'),only);area.replaceChildren();
  if(!n){area.append(uiTag('p','Click a cell to see its measurements. Shift-click to add labels.'));return}
  const list=[...selected].map(id=>table.index.get(id)).filter(Boolean);
  const fieldMean=k=>{
    let count=0,sum=0;for(const v of list){const value=GateData.status(table,k,v);if(Number.isFinite(value)){sum+=value;count++}}
    return count?sum/count:null
  };
  const head=uiTag('div',null,'line');head.append(uiTag('h3',n===1?'Cell '+selected.values().next().value:fmt(n)+' cells'));
  if(table.xy&&list.length){
    const btn=uiTag('button',r?'Center':'Fit selection');btn.id='locate';btn.onclick=()=>{try{locate(selected)}catch(e){toast(e.message)}};head.append(btn)
  }
  area.append(head);
  if(r&&qc.result()){
    const id=idOf(r),result=qc.result(),status=result.status.get(id);
    const line=uiTag('p','QC · '+(status==='pass'?'Pass':status==='review'?'Review':'Fail')+
      (result.reasons.has(id)?' · '+result.reasons.get(id):''),'qcStatus');
    line.dataset.status=status;area.append(line)
  }
  if(n!==list.length)area.append(uiTag('p',fmt(n-list.length)+' selected IDs have no table row.'));
  if(!list.length)return;
  const meta=[];
  if(hasPoint(r))meta.push('X '+fmt(r[table.xi],1)+'  Y '+fmt(r[table.yi],1));
  if(fieldMean('Area')!=null)meta.push((r?'':'Mean ')+fmt(fieldMean('Area'),r?0:1)+' px²');
  area.append(uiTag('div',meta.join('  ·  '),'meta'));
  const annotation=$('color').value;
  if(table.cols.includes(annotation)&&annotation!==table.key&&!table.numeric.includes(annotation)&&!table.binary.has(annotation)){
    const counts=new Map();
    for(const row of list){
      const v=row[annotation];
      if(v!=null&&v!=='')counts.set(v,(counts.get(v)||0)+1)
    }
    const groups=[...counts].sort((a,b)=>b[1]-a[1]);
    const label=uiTag('div',annotation+' · '+(groups.length?groups.slice(0,3).map(([v,n])=>r?v:v+' ('+fmt(n)+')').join(', '):'—'),'meta');
    label.title=groups.slice(0,30).map(([v,n])=>v+' · '+fmt(n)).join('\n');area.append(label)
  }
  const byName=new Map(channels.filter(c=>c.on).map(c=>[normal(c.name),c.color]));
  const names=shown.filter(k=>(table.numeric.includes(k)||table.binary.has(k))&&![table.xi,table.yi,'Area'].includes(k));
  for(const {gate,ch} of matched.links)if(gate)byName.set(normal(gate),ch.color);
  const show=unique([...(names.includes(annotation)?[annotation]:[]),...names.filter(k=>byName.has(normal(k))),...names]).filter(k=>shown.includes(k)&&k!==table.key).slice(0,6);
  for(const k of show){
    const bar=uiTag('div',null,'measure'),track=uiTag('div'),a=uiTag('i'),v=fieldMean(k);
    bar.style.setProperty('--c',byName.get(normal(k))||'#bba6ff');
    const [min,max]=table.binary.has(k)?[0,1]:table.ranges.get(k)||[0,1];
    a.style.width=100*clamp((v-Math.min(0,min))/(max-Math.min(0,min)||1),0,1)+'%';
    const text=table.binary.has(k)&&v!=null?(r?(v?'Positive':'Negative'):fmt(v*100,1)+'%'):(v!=null?fmt(v,2):(r?.[k]||'—'));
    track.append(a);bar.append(uiTag('span',k),track,uiTag('b',text));bar.title=k+' · '+(v??r?.[k]??'');area.append(bar)
  }
  area.append(uiTag('small',n>1?'Means of matched rows':'Measurements from the active table'))
}
// Render only a window of the table. One ordered ID set links all three views.
let previous=-1,prevEnd=-1;
function refreshRows(){
  gallery.refresh();
  if(comparing)compare.refresh();
  const q=$('search').value.trim();
  plotCache=null;
  activeRows=analysisRows().filter(r=>(!only||selected.has(idOf(r)))&&String(idOf(r)).includes(q));
  activeRows.sort((a,b)=>{
    const x=a[sort],y=b[sort];
    if(x==null||y==null)return (x==null)-(y==null);
    return order*(typeof x==='string'?x.localeCompare(y):x-y)
  });
  $('gridTab').title=fmt(activeRows.length)+' cells listed · '+fmt(table.rows.length)+' total';
  put('count',fmt(activeRows.length));$('noResults').hidden=!!activeRows.length;
  put('noResults',region?.qc&&!region.rows.length?'No cells match this QC filter in the current scope.':roiScope&&!region.rows.length?'No cells in the checked ROIs.':localScope&&!region.rows.length?'No cells in view. Zoom out or switch to All cells.':table.rows.length?'No matching cells.':'No table loaded. Select a label and use CSV to export its ID.');
  drawRows(true);schedulePlot()
}
function renderGrid(){
  $('head').replaceChildren();
  for(const k of shown){
    const th=uiTag('th'),btn=uiTag('button',k+(sort===k?(order===1?' ↑':' ↓'):''));
    th.scope='col';th.setAttribute('aria-sort',sort===k?(order===1?'ascending':'descending'):'none');
    btn.title=k;btn.onclick=()=>{order=sort===k?-order:1;sort=k;$('sheet').scrollTop=0;renderGrid()};
    const channel=matched.links.find(l=>l.value===k||l.gate===k)?.ch||channels.find(c=>normal(c.name)===normal(k));
    if(channel){const dot=uiTag('i',null,'key');dot.style.setProperty('--c',channel.color);btn.prepend(dot)}
    th.append(btn);$('head').append(th)
  }
  refreshRows()
}
function drawRows(force){
  const sheet=$('sheet'),offset=Math.floor(sheet.scrollTop/29),from=Math.min(activeRows.length,Math.max(0,offset-12));
  const end=Math.min(activeRows.length,offset+Math.ceil(sheet.clientHeight/29)+14);
  if(!force&&previous===from&&prevEnd===end)return;
  previous=from;prevEnd=end;
  const list=document.createDocumentFragment();
  function space(n){
    if(n<1)return;const tr=uiTag('tr',null,'space'),td=uiTag('td');
    td.colSpan=shown.length;td.style.height=n*29+'px';tr.append(td);list.append(tr)
  }
  space(from);
  for(let i=from;i<end;i++){
    const r=activeRows[i],tr=uiTag('tr'),id=idOf(r);
    tr.dataset.cell=id;tr.tabIndex=0;tr.setAttribute('aria-selected',selected.has(id));
    for(const k of shown){
      const v=r[k],td=uiTag('td',typeof v==='number'&&k!==table.key?fmt(v,Number.isInteger(v)?0:2):v??'—');
      if(table.binary.has(k)){
        const status=GateData.status(table,k,r),link=matched.links.find(l=>l.gate===k);
        if(status!=null)td.dataset.binary=status;
        if(link)td.style.setProperty('--pos',link.ch.color)
      }
      if(k===table.key)td.prepend(uiTag('i'));
      td.title=String(v??'');tr.append(td)
    }
    list.append(tr)
  }
  space(activeRows.length-end);$('body').replaceChildren(list)
}
$('sheet').onscroll=()=>drawRows(false);
function refresh(scrollID){
  if(!selected.size)only=false;
  if(scrollID&&!String(scrollID).includes($('search').value.trim()))$('search').value='';
  if(only||activeRows.length!==analysisRows().length||$('search').value)refreshRows();
  if(scrollID&&!scatter){
    const i=activeRows.findIndex(r=>idOf(r)===scrollID);
    if(i>=0)$('sheet').scrollTop=Math.max(0,29*(i-Math.max(0,Math.floor(($('sheet').clientHeight/29-2)/2))))
  }
  roi.refresh();inspect();drawRows(true);refreshLayer();schedulePlot()
}
function choose(id,add,center){
  if(!add)selected.clear();if(id&&raw)$('raw').click();
  if(id){
    if(add&&selected.has(id))selected.delete(id);else selected.add(id);
    if(center&&!add&&table.xy)try{locate([id])}catch(e){toast(e.message)}
  }
  refresh(center?0:id)
}
$('body').onclick=e=>{const tr=e.target.closest('[data-cell]');if(tr)choose(+tr.dataset.cell,e.shiftKey,true)};
$('body').onkeydown=e=>{if(e.key==='Enter')choose(+e.target.closest('tr').dataset.cell,e.shiftKey,true)};
$('search').oninput=()=>{$('sheet').scrollTop=0;renderGrid()};
$('search').onkeydown=e=>{if(e.key==='Enter'&&activeRows.length)choose(idOf(activeRows.find(a=>idOf(a)===+$('search').value)||activeRows[0]),false,true)};
$('only').onclick=()=>{only=!only;setOn($('only'),only);$('search').value='';$('sheet').scrollTop=0;renderGrid()};
$('clear').onclick=()=>{selected.clear();only=false;$('search').value='';renderGrid();refresh()};
function downloadRows(ids,name){
  const a=uiTag('a');a.download='Mosaic-Data-'+name+'.csv';
  a.href=URL.createObjectURL(new Blob([csvRows(table,ids)],{type:'text/csv;charset=utf-8'}));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),10000)
}
$('export').onclick=()=>downloadRows(selected,'selection');

let plotFitted=true,plotCache=null;
const fitCache=new WeakMap();
$('plotFit').onclick=()=>{plotFitted=!plotFitted;resetPlotZoom()};
$('plotInk').onchange=()=>{$('jetKey').hidden=$('plotInk').value!=='density';schedulePlot()};
$('gateRawTicks').addEventListener('change',()=>{
  $('plotRawTicks').checked=$('gateRawTicks').checked;schedulePlot()
});
$('plotRawTicks').onchange=()=>{
  $('gateRawTicks').checked=$('plotRawTicks').checked;
  $('gateRawTicks').dispatchEvent(new Event('change'))
};
// Independent windows in fractions of each fitted (or full) transformed axis.
// A pan or wheel event never changes the tissue camera or cell selection.
const fullAxis=()=>({start:0,span:1});
let plotX=fullAxis(),plotY=fullAxis(),panMode=false,plotClick=0;
function plotZoomed(){return plotX.span<1||plotY.span<1}
function setPan(on){
  panMode=on;setOn($('plotPan'),on);
  plot.style.cursor=on?'grab':'crosshair'
}
function resetPlotZoom(){
  clearTimeout(plotClick);brush=null;
  plotX=fullAxis();plotY=fullAxis();setPan(false);schedulePlot()
}
function zoomPlot(e,factor,x=.5,y=.5){
  if(brush)return;
  clearTimeout(plotClick);
  // Anchor a measurement at the same screen coordinate until we hit a limit.
  function adjust(axis,at){
    const span=clamp(axis.span/factor,1/64,1);
    axis.start=clamp(axis.start+(axis.span-span)*clamp(at,0,1),0,1-span);
    axis.span=span
  }
  const axis=e.shiftKey?'x':e.altKey?'y':y<0?'x':x<0?'y':'both';
  if(axis!=='y')adjust(plotX,x);
  if(axis!=='x')adjust(plotY,y);
  if(!plotZoomed())setPan(false);
  schedulePlot()
}
plot.onwheel=e=>{
  e.preventDefault();
  const W=plot.clientWidth-76,H=plot.clientHeight-36;
  if(W<=0||H<=0)return;
  const delta=(e.deltaY||e.deltaX)*(e.deltaMode===1?16:e.deltaMode===2?H:1);
  zoomPlot(e,wheelScale(delta),(e.offsetX-48)/W,1-(e.offsetY-12)/H)
};
plot.ondblclick=resetPlotZoom;
$('plotPan').onclick=()=>setPan(!panMode);
$('plotReset').onclick=resetPlotZoom;
$('plotPlus').onclick=e=>zoomPlot(e,1.5);
$('plotMinus').onclick=e=>zoomPlot(e,1/1.5);
function scatterScale(marker,scale,tickCount,axis,domain){
  let [lo,hi]=domain||table.ranges.get(marker).map(v=>GateMath.transform(v,scale)),fit=null;
  if(scale==='ln'||scale==='log1p'){
    if(!fitCache.has(table))fitCache.set(table,new Map());
    const cache=fitCache.get(table);
    const key=scale+':'+marker;
    if(!cache.has(key)){
      const values=Float64Array.from(table.rows,r=>GateMath.transform(r[marker],scale));
      // For the unshifted natural log, derive the domain from positive
      // measurements only, even when the column minimum is zero.
      if(scale==='ln'){
        lo=Infinity;hi=-Infinity;
        for(const v of values)if(Number.isFinite(v)){lo=Math.min(lo,v);hi=Math.max(hi,v)}
      }
      cache.set(key,{lo,hi,fit:GateMath.fitRange(values,lo,hi)})
    }
    ({lo,hi,fit}=cache.get(key));
    if(plotFitted&&fit)({lo,hi}=fit)
  }
  const start=lo+axis.start*(hi-lo),end=start+axis.span*(hi-lo);
  return {ticks:GateMath.ticks(start,end,$('plotRawTicks').checked?scale:'raw',tickCount),fit,
    window:f=>hi===lo ? .5 : (clamp(f,0,1)-axis.start)/axis.span,
    fraction:value=>{
      const v=GateMath.transform(value,scale);
      if(!Number.isFinite(v))return NaN;
      return hi===lo ? .5 : (v-lo)/(hi-lo)
    }}
}
// Use the available workspace, including changes from hiding the sidebar.
// Existing canvases and their pointer handlers stay mounted in either layout.
function layoutPlots(){
 const work=$('work'),drawer=$('drawer');
 const tall=!comparing&&(scatter||gating)&&!drawer.hidden&&!drawer.classList.contains('shut')&&
   !document.body.classList.contains('max')&&work.clientWidth>=740&&work.clientHeight>=530;
 work.classList.toggle('tall',tall);
 overview.layout(tall)
}
function togglePanel(open){
 $('drawer').classList.toggle('shut',!open);$('collapse').setAttribute('aria-expanded',open);
 layoutPlots()
}
$('collapse').onclick=()=>togglePanel($('drawer').classList.contains('shut'));
function configurePlot(){
  const label=mapOpen?Embedding.labels[mapKind.value]:'Scatter';
  if(mapOpen)[$('xCol').value,$('yCol').value]=mapAxes();
  $('plotNav').setAttribute('aria-label',label+' navigation');
  plot.setAttribute('aria-label',label+' plot of cells. Drag to select, scroll to zoom, right-drag to pan and double-click to reset.');
  plotCache=null;points=[];resetPlotZoom()
}
mapKind.onchange=()=>{cellHover.clear();configurePlot()};
function plotMode(next){
  if(mapOpen===next)return;
  const x=$('xCol'),y=$('yCol'),scale=$('plotScale'),ink=$('plotInk');
  if(next){
    scatterSettings={x:x.value,y:y.value,scale:scale.value,ink:ink.value};
    scale.value='raw';ink.value='table'
  }else if(scatterSettings){
    if(table.numeric.includes(scatterSettings.x)&&table.numeric.includes(scatterSettings.y)){
      x.value=scatterSettings.x;y.value=scatterSettings.y
    }
    scale.value=scatterSettings.scale;ink.value=scatterSettings.ink;scatterSettings=null
  }
  mapOpen=next;
  $('plotPanel').classList.toggle('embedding',mapOpen);
  $('mapPicker').hidden=$('umapPaint').hidden=$('umapInfo').hidden=!mapOpen;
  x.parentElement.hidden=y.parentElement.hidden=scale.parentElement.hidden=$('plotOptions').hidden=mapOpen;
  $('jetKey').hidden=ink.value!=='density';
  configurePlot()
}
function panel(showPlot,showGates=false,showMap=false,showCompare=false,useRois=false,showQc=false){
 comparing=showCompare;qcOpen=showQc;
 $('qcPanel').hidden=!qcOpen;
 if(comparing)showPlot=showMap=!!mapAxes();
 plotMode(showMap);
 const beside=comparing&&showMap;
 $('work').classList.toggle('comparing',comparing);
 $('comparePanel').hidden=!comparing;
 $('overviewFrame').hidden=beside;
 const holder=$(beside?'overviewPanel':'drawer');
 if($('plotPanel').parentElement!==holder)holder.append($('plotPanel'));
 cellHover.clear();
 if(!showPlot){clearTimeout(plotClick);brush=null;setPan(false)}
 scatter=showPlot;gating=showGates;togglePanel(true);
 $('drawer').classList.toggle('editing',gating);
 $('sheet').hidden=scatter||gating||comparing||qcOpen;$('plotPanel').hidden=!scatter;$('gates').hidden=!gating;
 for(const [id,on] of [['plotTab',scatter&&!mapOpen],['umapTab',mapOpen&&!comparing],['gateTab',gating],['compareTab',comparing],['qcTab',qcOpen],['gridTab',!scatter&&!gating&&!comparing&&!qcOpen]]){
   $(id).classList.toggle('active',on);setOn($(id),on)
 }
 editor.setActive(gating);
 if(!gating){gateView='gates';updatePreview(null)}
 if(comparing)compare.open(useRois);
 if(qcOpen){qc.open();if(qc.layer())showMasks()}
 if(scatter)schedulePlot();else if(gating)editor.draw();else refresh(one()?idOf(one()):null)
}
$('gridTab').onclick=()=>panel(false);$('plotTab').onclick=()=>panel(true);
$('gateTab').onclick=()=>panel(false,true);
$('qcTab').onclick=()=>panel(false,false,false,false,false,true);
$('compareTab').onclick=()=>panel(false,false,false,true);
$('umapTab').onclick=()=>{
  if(!mapAxes())return join.open({embedding:true});
  panel(true,false,true);
  if(!$('color').value){
    const k=Embedding.annotation(table,joined?.columns||table.cols.filter(c=>c!==table.key&&!table.numeric.includes(c)));
    if(k)brighten(k)
  }
};
$('umapColor').onchange=()=>{
  $('plotInk').value='table';$('jetKey').hidden=true;
  $('color').value=$('umapColor').value;
  changeColor();showMasks()
};
function schedulePlot(){
 cancelAnimationFrame(plotFrame);
 if(scatter)plotFrame=requestAnimationFrame(drawPlot)
}
function drawPlot(){
 const W=plot.clientWidth,H=plot.clientHeight,ratio=window.devicePixelRatio||1;
 if(W<=76||H<=36||!scatter||table.numeric.length<2)return;
 plot.width=Math.round(W*ratio);plot.height=Math.round(H*ratio);pc.scale(ratio,ratio);
 const k=$('xCol').value,l=$('yCol').value,scale=$('plotScale').value;
 put('plotXLabel',mapOpen?k:'X · '+k);put('plotYLabel',mapOpen?l:'Y · '+l);
 $('plotXLabel').title='X · '+k;$('plotYLabel').title='Y · '+l;
 const domain=mapOpen?Embedding.domain(table,k,l,W-76,H-36):null;
 const X=scatterScale(k,scale,clamp(Math.floor(W/110),3,9),plotX,domain?.[0]);
 const Y=scatterScale(l,scale,clamp(Math.floor((H-36)/38)+1,3,14),plotY,domain?.[1]);
 const px=f=>48+f*(W-76),py=f=>H-24-f*(H-36);
 pc.font='11px Interface, sans-serif';pc.fillStyle='#bdc6da';pc.strokeStyle='#2c3443';
 function line(x1,y1,x2,y2){
   pc.beginPath();pc.moveTo(x1,y1);pc.lineTo(x2,y2);pc.stroke()
 }
 pc.textAlign='center';
 for(const {f,label} of X.ticks){
   const x=px(f);
   line(x,py(0),x,py(1));pc.fillText(label,x,H-6,50)
 }
 pc.textAlign='right';
 for(const {f,label} of Y.ticks){
   const y=py(f);
   line(px(0),y,px(1),y);pc.fillText(label,px(0)-7,y+3,40)
 }
 // Keep individual point coordinates for click/brush selection. Only
 // recalculate density when the plotted rows or the mapping have changed.
 const mapping=JSON.stringify([k,l,scale,mapOpen,plotFitted,plotX,plotY,W,H,ratio]);
 if(plotCache?.mapping!==mapping){
   plotCache={mapping,atEdge:0,missing:0};points=[];
   for(const r of activeRows){
     const x=X.fraction(r[k]),y=Y.fraction(r[l]);
     if(!Number.isFinite(x)||!Number.isFinite(y)){plotCache.missing++;continue}
     // Fit pins only sparse tails to the base range. Never pile up points
     // outside a zoomed window along its edges, or let a brush pick them.
     const u=X.window(x),v=Y.window(y);
     if(u<0||u>1+1e-12||v<0||v>1+1e-12)continue;
     if(x<0||x>1||y<0||y>1)plotCache.atEdge++;
     points.push({x:px(clamp(u,0,1)),y:py(clamp(v,0,1)),id:idOf(r)})
   }
 }
 const {atEdge}=plotCache;
 if(mapOpen)put('umapInfo',fmt(points.length)+' plotted · linear axes'+
   (plotCache.missing?' · '+fmt(plotCache.missing)+' missing coordinates':''));
 $('plotRawTicks').parentElement.hidden=scale==='raw';
 const hint=$('plotTools').querySelector('small');
 const zoomed=plotZoomed(),magnification=axis=>fmt(1/axis.span,axis.span===1?0:1);
 const xZoom=magnification(plotX),yZoom=magnification(plotY);
 $('plotMinus').disabled=$('plotPan').disabled=$('plotReset').disabled=!zoomed;
 $('plotPlus').disabled=plotX.span===1/64&&plotY.span===1/64;
 put('plotMag',xZoom===yZoom?xZoom+'×':'X '+xZoom+'  Y '+yZoom);
 $('plotReset').title='Restore plot range · X '+xZoom+'× · Y '+yZoom+'×';
 hint.textContent=zoomed?fmt(points.length)+' in view · Double-click to reset':
   scale==='ln'?fmt(points.length)+' plotted · positive X and Y only':'Drag to select. Shift adds cells.';
 if(!points.length){
   pc.textAlign='center';
   pc.fillText(region?.qc&&!region.rows.length?'No cells match this QC filter':roiScope&&!region.rows.length?'No cells in checked ROIs':localScope&&!region.rows.length?'No cells in view':zoomed?'No points here. Double-click to reset.':
     scale==='ln'?'No positive pairs. Choose ln(1+x) or Linear.':'No cells to plot.',W/2,H/2,W-20)
 }
 $('plotFit').hidden=!(X.fit||Y.fit);setOn($('plotFit'),plotFitted);
 put('plotFit',plotFitted?'Fit · '+fmt(atEdge)+' at edge':'Full range');
 $('plotFit').title=plotFitted?'Show the full range. Outlying cells are currently placed at the plot edges.':'Fit the axes to the data';
 if($('plotInk').value==='density'){
   plotCache.density??=Density.render(W-76,H-36,points.length,
     i=>(points[i].x-48)/(W-76),i=>(points[i].y-12)/(H-36),ratio);
   pc.drawImage(plotCache.density,48,12,W-76,H-36)
 }else{
   pc.fillStyle='#69dec897';
   for(const p of points){
     if($('color').value)pc.fillStyle=palette.color(p.id);
     pc.beginPath();pc.arc(p.x,p.y,1.85,0,Math.PI*2);pc.fill()
   }
 }
 if(selected.size){
   pc.save();pc.strokeStyle='#0a0b16';pc.lineWidth=1.3;pc.fillStyle='#ffed9d';
   for(const p of points)if(selected.has(p.id)){
     pc.beginPath();pc.arc(p.x,p.y,3.6,0,Math.PI*2);pc.fill();pc.stroke()
   }
   pc.restore()
 }
 if(brush&&!brush.pan){
  const box=[brush.a,brush.b,brush.x-brush.a,brush.y-brush.b];pc.fillStyle='#ffea7d22';pc.fillRect(...box);pc.strokeStyle='#ffe688';pc.strokeRect(...box)
 }
}
plot.oncontextmenu=e=>e.preventDefault();
plot.onpointerdown=e=>{
 if(brush||e.button>2)return;
 clearTimeout(plotClick);
 const pan=panMode||e.button!==0;
 if(pan&&!plotZoomed())return;
 plot.setPointerCapture(e.pointerId);
 brush={a:e.offsetX,b:e.offsetY,x:e.offsetX,y:e.offsetY,pan,id:e.pointerId};
 if(pan)plot.style.cursor='grabbing'
};
plot.onpointermove=e=>{
 if(brush?.id!==e.pointerId)return;
 if(brush.pan){
   const dx=(e.offsetX-brush.x)/(plot.clientWidth-76),dy=(e.offsetY-brush.y)/(plot.clientHeight-36);
   plotX.start=clamp(plotX.start-dx*plotX.span,0,1-plotX.span);
   plotY.start=clamp(plotY.start+dy*plotY.span,0,1-plotY.span)
 }
 brush.x=e.offsetX;brush.y=e.offsetY;schedulePlot()
};
plot.onpointerup=e=>{
 if(brush?.id!==e.pointerId)return;
 const {a,b,pan}=brush,x=e.offsetX,y=e.offsetY,add=e.shiftKey;brush=null;
 if(pan){setPan(panMode);return}
 if(Math.hypot(x-a,y-b)<4){
   let hit=null,best=9;
   for(const p of points){
     const d=Math.hypot(x-p.x,y-p.y);
     if(d<best){best=d;hit=p.id}
   }
   // A double-click must reset the plot without selecting or navigating
   // to either clicked point. Rectangular brushes are always immediate.
   schedulePlot();
   plotClick=setTimeout(()=>{if(scatter)choose(hit,add,true)},320);
   return
 }
 if(!add)selected.clear();if(raw)$('raw').click();
 for(const p of points)if((p.x-a)*(p.x-x)<=0&&(p.y-b)*(p.y-y)<=0)selected.add(p.id);
 refresh()
};
plot.onlostpointercapture=plot.onpointercancel=e=>{
 if(brush?.id===e.pointerId){brush=null;setPan(panMode);schedulePlot()}
};
document.onkeydown=e=>{
 if(document.querySelector('dialog[open]'))return;
 if((e.ctrlKey||e.metaKey)&&table.rows.length){
   const key=e.key.toLowerCase();
   if(key==='s'){e.preventDefault();saveCsv();return}
   if(!/INPUT|TEXTAREA/.test(e.target.tagName)&&['z','y'].includes(key)){
     e.preventDefault();manager.step(key==='y'||e.shiftKey);return
   }
 }
 if(/INPUT|SELECT|TEXTAREA/.test(e.target.tagName)||e.ctrlKey||e.metaKey||e.altKey)return;
 if(e.key.toLowerCase()==='g'&&gating){e.preventDefault();$('gateFocus').click();return}
 const id=({b:'toggleSidebar',v:'splitView',f:'expand',m:'raw','+':'plus','=':'plus','-':'minus','0':'fit',escape:document.body.classList.contains('max')?'expand':'clear'})[e.key.toLowerCase()];
 if(id){e.preventDefault();$(id).click()}
};
$('plotScale').onchange=$('xCol').onchange=$('yCol').onchange=resetPlotZoom;
$('swapPlot').onclick=()=>{
 const x=$('xCol'),y=$('yCol');
 [x.value,y.value]=[y.value,x.value];
 [plotX,plotY]=[plotY,plotX];
 clearTimeout(plotClick);brush=null;schedulePlot()
};
function stateReport(){
  const view={ids:[...selected],colorBy:$('color').value||'',mode:$('mode').value,mask,opacity:+$('alpha').value/100,
    visible,imageOnly:raw,group:image?.groups[storyGroup]?.name||'',linkGroup,gates:table.defs||[],channels:mix.flatMap((c,i)=>c.on?[image.channels[i].name]:[])};
  if(image){view.viewport=viewport();if(image.waypoints.length)view.waypoint=+$('waypoint').value}
  const dataset=image?{title:image.title,width:image.width,height:image.height,mpp:image.mpp,
    maskSize:overlay?[overlay.reader.width,overlay.reader.height]:null,bounds:g.bounds,
    scale:[g.kx,g.ky],alignment:g.source,rows:table.rows.length,idColumn:table.key,columns:table.cols,
    groupNames:image.groups.map(gr=>gr.name),groupColumns:matched.cols,unmatchedChannels:matched.unmatched,
    gateChannels:gateMix&&!focused?gateMix.order.filter(i=>gateMix.layers[i].on).map(i=>({
      name:image.channels[i].name,color:gateMix.layers[i].color,role:i===gateMix.x?'X':i===gateMix.y?'Y':'DNA'
    })):null,
    focusChannel:focused?image.channels[focusIndex].name:null,splitView:overview.visible(),sidebarVisible:$('toggleSidebar').getAttribute('aria-expanded')==='true',
    joined:joined?{columns:joined.columns,matched:joined.matched,missing:joined.missing,extra:joined.extra}:null,
    umap:mapPairs.umap,tsne:mapPairs.tsne,clusterAnnotation:annotations.state(),
    qc:qc.report(),roiScope,rois:roi.all().map(({key,name,ids,checked,area,type,color,category,layer,waypoint,qcRole})=>
      ({key,name,count:ids.length,checked,area,type,color,category,layer,waypoint,qcRole:qcRole||'annotation'})),
    written:writer.saved(),browserFile:!!cfg.fromBrowser,binaryColumns:[...table.binary.keys()],gateCounts:table.gateCounts,synthetic:!!cfg.synthetic,demoGate:!!cfg.demoGate,
    channelNames:image.channels.map(c=>c.name),maskNames:Object.keys(rasters).filter(k=>rasters[k]),
    waypoints:image.waypoints.map(w=>w.name),unmatchedLabelsObserved:missing.size}:{};
  return {seen:revision,view,dataset,ready:!!image,error:lastError}
}
// Resizing the new panes can trigger a report as the page opens. Wait for
// the initial session read so defaults cannot overwrite a saved gate on reload.
let sending=Promise.resolve(),applying=false,restoring=true;
function report(){
  if(stopped||loading)return;
  const payload=stateReport();
  sending=sending.then(()=>json('report',payload)).catch(()=>{});
  return sending
}
function reportSoon(){
  clearTimeout(reportTimer);if(!loading&&!restoring&&!applying&&!stopped)reportTimer=setTimeout(report,100)
}
async function apply(cmd,restoreDemo=false){
  cellHover.clear();
  if(!image)throw Error('Open a dataset first.');
  // Prepare gates and resolve all identifiers before switching any panels.
  let src=baseTable,next=table,dropped=false;
  if(cmd.tableRevision){
    const text=await (await request('updated')).text();
    src=GateData.source(measurements(text,cfg.idColumn),image.channels)
  }
  if(cmd.tableRevision||cmd.gates!==undefined){
    // A replacement table can inherit user rules, never the preview's sample cutoff.
    const defs=cmd.gates??GateData.compatible(src,table.defs.filter(d=>!cfg.demoGate||d.marker!==cfg.demoGate.marker));
    dropped=!cmd.gates&&defs.length!==table.defs.length;
    next=GateData.derive(src,defs);
    if(!cmd.tableRevision)next=annotations.decorate(next)
  }
  let nextIDs=cmd.ids;
  if(cmd.selectGate!=null)nextIDs=GateData.select(next,cmd.selectGate);
  const group=cmd.group==null?null:image.groups.findIndex(v=>v.name===cmd.group);
  invariant(group!==-1,'Unknown channel group '+cmd.group+'.');
  const way=cmd.waypoint==null?null:image.waypoints[cmd.waypoint];
  if(cmd.waypoint!=null)invariant(way,'Unknown waypoint.');
  if(cmd.mask)invariant(rasters[cmd.mask],'The '+cmd.mask+' mask is unavailable.');
  if(cmd.mode)invariant(cmd.mode==='center'?next.xy:overlay,'This mode needs '+(cmd.mode==='center'?'centroid columns.':'a mask.'));
  const names=cmd.channels&&new Set(cmd.channels);
  if(names)for(const k of names)invariant(image.channels.some(c=>c.name===k),'Unknown channel '+k);
  if(cmd.colorBy&&!next.cols.includes(cmd.colorBy)){
    const layers=image.groups[group]?.mix||way?.mix||mix;
    const hypothetical=image.channels.map((c,i)=>({...c,on:names?names.has(c.name):layers[i].on}));
    const active=GateData.linked(next,hypothetical);
    const valid=(cmd.colorBy===composite&&next.binary.size)||
      (cmd.colorBy===intensity&&active.links.some(l=>GateData.markers(src).includes(l.value)));
    invariant(valid,'Unknown or unavailable color column '+cmd.colorBy+'.')
  }
  if(cmd.gates&&!cmd.tableRevision)manager.check(next.defs);
  if(!restoreDemo&&(cmd.gates||cmd.tableRevision))cfg.demoGate=null;
  if(way)visit(cmd.waypoint);
  if(group!=null)changeGroup(group);
  if(names){mix.forEach((c,i)=>c.on=names.has(image.channels[i].name));channelUI()}
  if(cmd.linkGroup!=null)linkGroup=cmd.linkGroup;
  if(cmd.mask)changeMask(cmd.mask);
  if(cmd.mode)$('mode').value=cmd.mode;
  if(cmd.opacity!=null)$('alpha').value=Math.round(cmd.opacity*100);
  if(cmd.tableRevision){
    cfg={...cfg,exemplar:false,fromBrowser:false,writableCsv:false,table:null,csvRevision:null};
    baseTable=src;setTable(next,cmd.colorBy??$('color').value);
    if(dropped)toast('Demo or incompatible gates were removed for the new table.')
  }else if(next!==table||group!=null||way||names||cmd.linkGroup!=null){
    table=next;if(cmd.gates)manager.external();
    bindData(cmd.colorBy,{rules:cmd.gates!==undefined})
  }else if(cmd.colorBy!=null){
    $('color').value=cmd.colorBy;changeColor()
  }
  if(cmd.colorBy!=null)standardLayer();
  if(nextIDs){selected=new Set(nextIDs);only=false;$('search').value='';clickCount++}
  if(cmd.imageOnly!=null)raw=cmd.imageOnly;else if(nextIDs||cmd.colorBy||cmd.mask)raw=false;
  if(cmd.visible!=null)visible=cmd.visible;
  setOn($('visible'),visible);setOn($('raw'),raw);
  refresh(nextIDs?.[0]);
  if(cmd.viewport)frameBounds(cmd.viewport);
  if(cmd.zoomTo?.length)locate(cmd.zoomTo);
  constrain()
}
async function sync(){
  if(stopped)return;
  try{
    if(loading||writer.busy())return;
    const changes=await json('changes?after='+revision);
    if(loading||writer.busy())return;
    if(restoring||changes.revision!==revision){
      const initial=restoring;
      const saved=initial&&image&&!Object.keys(changes.command).length?await json('state'):null;
      if(loading||writer.busy())return;
      clearTimeout(reportTimer);applying=true;revision=changes.revision;
      try{
        if(Object.keys(changes.command).length){
          lastError='';await apply(changes.command)
        }else if(saved){
          const state=saved;
          // A user file can share the preview's title. Only restore its example
          // gate on the bundled table, never on a different launch or old CSV.
          if(state.ready&&!state.dataset?.joined&&!state.dataset?.written&&!state.dataset?.browserFile&&state.dataset?.title===image.title&&(!state.dataset.demoGate||cfg.demoGate)){
            const cmd={ids:state.ids,colorBy:state.colorBy,tableRevision:state.dataset.demoGate?0:state.tableRevision};
            for(const k of ['opacity','visible','imageOnly','group','linkGroup','gates','channels','waypoint','viewport'])if(state[k]!=null)cmd[k]=state[k];
            if(overlay)cmd.mask=state.mask;
            if(overlay||table.xy)cmd.mode=state.mode;
            await apply(cmd,state.dataset.demoGate)
          }
        }
      }catch(e){warn(e)}
      finally{restoring=false;applying=false;await report()}
    }
  }catch(e){
    if(!stopped)toast('The local session is unavailable. Check the launcher.',3000)
  }finally{if(!stopped)setTimeout(()=>sync(),document.hidden?1250:270)}
}
async function main(){
  resize();new ResizeObserver(resize).observe(field);
  new ResizeObserver(layoutPlots).observe($('work'));
  new ResizeObserver(schedulePlot).observe(plot);
  new ResizeObserver(()=>drawRows(true)).observe($('sheet'));
  await load(()=>configured(),true);
  await sync();
}
main().catch(warn)
})();
