'use strict';
function createImageQc({el:$,get,locate}){
  const view=ImageReport,dialog=document.createElement('dialog');
  dialog.id='imageQc';dialog.setAttribute('aria-labelledby','iqTitle');
  dialog.innerHTML=`
    <div class="iqBar iqHead">
      <h2 id="iqTitle">Image QC</h2><span class="iqSub">Mosaic Data</span>
      <span class="push"></span>
      <button id="iqDone">Done</button>
    </div>
    <fieldset id="iqInputs">
      <div class="iqBar">
        <label><input id="iqCurrent" type="checkbox" checked><strong id="iqFilename"></strong></label>
        <label>Add slides <input id="iqFiles" type="file" accept=".html,.htm,.tif,.tiff,.zip,.png,.jpg,.jpeg" multiple></label>
        <button id="iqClear" hidden>Clear files</button>
        <span class="push"></span>
        <select id="iqScope" aria-label="Report scope">
          <option value="slide">Whole slides</option><option value="rois">Checked ROIs</option>
          <option value="both">Slides + ROIs</option></select>
        <button id="iqGenerate" class="primary">Generate report</button>
      </div>
      <details id="iqSettings"><summary>Sampling &amp; channels <span id="iqInfo"></span></summary>
        <div class="iqBar">
          <label>Pixels <select id="iqFilter"><option value="all">All pixels</option>
            <option value="tissue">Tissue estimate</option><option value="mask">Segmentation</option></select></label>
          <label id="iqRefLabel" hidden>Reference <select id="iqRef"></select></label>
          <label>Resolution <select id="iqResolution">
            <option value="auto">Automatic</option><option value="original">Original level</option>
            <option value="preview">Downsample ≥4×</option></select></label>
          <label>Channels <select id="iqMode"><option value="all">All channels</option><option value="pick">Choose markers</option></select></label>
        </div>
        <div class="iqBar" id="iqChoices" hidden></div>
        <p class="iqSub">All modes sample a regular grid of up to 524,288 positions per region. Original level always samples the finest available pixels. Tissue uses Otsu foreground on the first DNA channel or the first channel if DNA is absent. Choose a reference to override. Segmentation uses positive labels from the active mask on the current slide only.</p>
      </details>
    </fieldset>
    <div class="iqBar" id="iqProgress" hidden><span id="iqStatus" role="status"></span><button id="iqCancel" hidden>Cancel</button></div>
    <div id="iqStart">
      <div class="iqKicker">PIXEL ANALYSIS</div><h2>Review staining across slides and regions</h2>
      <p>Generate a report for the open image, add local slides, or do both. No cell table is required. Your images stay on this computer.</p>
      <div class="iqSteps"><div><strong>01 &nbsp; Overview</strong>Compare signal and repeated DNA cycles.</div>
        <div><strong>02 &nbsp; Channels</strong>Inspect images, histograms and local maps.</div>
        <div><strong>03 &nbsp; Correlation</strong>Open paired images and pixel scatter plots.</div>
        <div><strong>04 &nbsp; Compare</strong>Review a marker across samples and ROIs.</div></div>
      <p>Use the ROI manager to check regions on the current slide. Added stories use all embedded area ROIs. For original intensities, open a grayscale TIFF. Mosaic stories contain display-scaled pixels.</p>
    </div>
    <div id="iqTools" hidden>
      <div class="iqBar">
        <div id="iqTabs"><button data-tab="overview">Overview</button><button data-tab="channels">Channels</button><button data-tab="correlation">Correlation</button><button data-tab="compare">Compare</button></div>
        <select id="iqRegion" aria-label="Report region"></select>
        <select id="iqMarker" aria-label="Comparison channel"></select>
        <label id="iqMetricLabel">Show <select id="iqMetric"></select></label>
        <span class="push"></span><button id="iqDisplay">Display</button>
      </div>
      <div class="iqBar" id="iqPresentation" hidden>
        <label>Contrast <select id="iqContrast"><option value="auto">Per image</option><option value="shared">Shared by marker</option></select></label>
        <label>Limits <select id="iqWindow"><option value="p01,p99">P01 – P99</option><option value="p05,p95">P05 – P95</option><option value="min,max">Min – max</option></select></label>
        <label>Local map <select id="iqTile"></select></label>
        <label><input type="checkbox" id="iqLogX">ln(1 + intensity)</label>
        <label><input type="checkbox" id="iqLogY" checked>ln(1 + frequency)</label>
      </div>
    </div>
    <div id="iqScroll" class="iqPage" hidden><div id="iqReport"></div><div id="iqCompare"></div></div>
    <div class="iqBar" id="iqExports" hidden>
      <strong>Export</strong>
      <button id="iqSummaryCsv">Summary CSV</button><button id="iqCorrelationCsv">Correlation CSV</button>
      <button id="iqCyclesCsv">Cycles CSV</button><button id="iqZip">Thumbnails ZIP</button>
      <span class="push"></span><button id="iqHtml" disabled>Standalone HTML</button>
      <button id="iqPdf" class="primary" title="Download the complete report for all slides and ROIs" disabled>Download PDF</button>
    </div>`;
  document.body.append(dialog);
  const detail=document.createElement('dialog');
  detail.id='iqDetail';detail.className='iqPage';detail.setAttribute('aria-label','Image QC detail');
  detail.innerHTML=`<div class="iqBar"><button id="iqLocate">Locate in viewer</button>
    <label id="iqOverlay"><input type="checkbox" checked>Show tile map</label>
    <span class="push"></span><button id="iqBack">Back to report</button></div><div id="iqInspection"></div>`;
  document.body.append(detail);
  for(const [key,label] of Object.entries(view.metrics)){
    $('iqMetric').add(new Option(label,key));
    if(!['p99','missing'].includes(key))$('iqTile').add(new Option(label,key))
  }
  let report=null,controller=null,tab='overview',keys=[],region=0;
  const val=id=>$(id).value,checked=id=>$(id).checked;
  function status(message){
    $('iqStatus').textContent=message;
    $('iqProgress').hidden=!message
  }
  function visible(on){
    for(const id of ['iqScroll','iqTools','iqExports'])$(id).hidden=!on;
    $('iqHtml').disabled=$('iqPdf').disabled=!on;
    $('iqStart').hidden=on
  }
  function clear(){
    visible(false);report=null;keys=[];tab='overview';region=0;
    for(const id of ['iqReport','iqCompare','iqInspection'])$(id).replaceChildren();
    status('')
  }
  function reset(){
    controller?.abort();detail.close();dialog.close();clear();
    $('imageQcButton').disabled=!get().image?.qc;
    $('iqFiles').value='';$('iqCurrent').checked=true;$('iqScope').value='slide';
    $('iqFilter').value='all';$('iqMode').value='all';$('iqSettings').open=false;
    $('iqChoices').replaceChildren();$('iqRef').replaceChildren(new Option('Auto',''));
    for(const c of get().image?.qc?.channels||[]){
      const label=document.createElement('label'),box=document.createElement('input');
      box.type='checkbox';box.value=c.name;box.checked=true;
      label.append(box,c.name);$('iqChoices').append(label);$('iqRef').add(new Option(c.name,c.name))
    }
  }
  function settings(){
    const {image,rois,reader,mask}=get(),added=$('iqFiles').files.length;
    $('iqFilename').textContent=image.title;
    $('iqClear').hidden=!added;
    const opt=$('iqFilter').querySelector('[value="mask"]');
    opt.disabled=!reader||!!added||!checked('iqCurrent');
    opt.textContent=reader?'Segmentation · '+mask:'Segmentation (no mask)';
    if(opt.disabled&&val('iqFilter')==='mask')$('iqFilter').value='all';
    $('iqRefLabel').hidden=val('iqFilter')!=='tissue';
    $('iqChoices').hidden=val('iqMode')!=='pick';
    $('iqInfo').textContent=rois.length+' checked ROIs · '+(val('iqMode')==='pick'?'Matching names only':'All channels')+
      ' · '+$('iqFilter').selectedOptions[0].textContent+' · '+$('iqResolution').selectedOptions[0].textContent+
      (added?' · Added slides use embedded regions':'')
  }
  $('imageQcButton').onclick=()=>{settings();dialog.showModal()};
  $('iqDone').onclick=()=>dialog.close();
  dialog.onclose=()=>controller?.abort();
  $('iqBack').onclick=()=>detail.close();
  $('iqCancel').onclick=()=>controller?.abort();
  $('iqInputs').onchange=()=>{clear();settings()};
  $('iqClear').onclick=()=>{$('iqFiles').value='';clear();settings()};
  function options(){
    const [low,high]=val('iqWindow').split(',');
    return {low,high,shared:val('iqContrast')==='shared',logX:checked('iqLogX'),logY:checked('iqLogY'),
      tile:val('iqTile'),metric:val('iqMetric')}
  }
  function navigate(){
    $('iqScroll').dataset.tab=tab;
    for(const btn of $('iqTabs').children)btn.setAttribute('aria-pressed',String(btn.dataset.tab===tab));
    for(const [i,node] of $('iqReport').querySelectorAll('.iqSection').entries())
      node.classList.toggle('iqActive',i===region);
    $('iqRegion').hidden=!['channels','correlation'].includes(tab);
    $('iqMarker').hidden=tab!=='compare';
    $('iqMetricLabel').hidden=tab!=='overview';
    $('iqCompare').hidden=tab!=='compare';
    if(tab==='compare')$('iqCompare').innerHTML=view.compare(report.sections,keys[+val('iqMarker')],options());
    $('iqScroll').scrollTop=0
  }
  function paint(rewindow=true){
    const {sections,warnings}=report,opts=options();
    if(rewindow)view.windowChannels(sections,opts);
    $('iqReport').innerHTML='<div class="iqSummary">'+view.summary(sections,warnings,opts)+'</div>'+
      view.methods(sections,opts)+sections.map((r,i)=>view.section(r,i,opts)).join('');
    navigate()
  }
  $('iqTabs').onclick=e=>{if(e.target.dataset.tab){tab=e.target.dataset.tab;navigate()}};
  $('iqRegion').onchange=()=>{region=+val('iqRegion');navigate()};
  $('iqMarker').onchange=navigate;
  $('iqMetric').onchange=()=>paint(false);
  $('iqDisplay').onclick=()=>{$('iqPresentation').hidden=!$('iqPresentation').hidden};
  $('iqPresentation').onchange=e=>paint(['iqWindow','iqContrast'].includes(e.target.id));
  $('iqGenerate').onclick=async()=>{
    if(controller)return;
    clear();$('iqSettings').open=false;
    const job=controller=new AbortController();
    $('iqInputs').disabled=true;$('iqCancel').hidden=false;$('iqStart').hidden=true;
    try{
      const names=val('iqMode')==='pick'?new Set([...$('iqChoices').querySelectorAll(':checked')].map(x=>x.value)):null;
      report=await ImageSurvey.run(checked('iqCurrent')?get():null,[...$('iqFiles').files],{
        scope:val('iqScope'),filter:val('iqFilter'),ref:val('iqRef'),resolution:val('iqResolution'),names
      },job.signal,status);
      job.signal.throwIfAborted();
      const markers=new Map();
      $('iqRegion').replaceChildren();
      report.sections.forEach((r,i)=>{
        $('iqRegion').add(new Option(r.label,i));
        for(const c of r.channels)markers.set(c.key,c)
      });
      keys=[...markers.keys()];
      $('iqMarker').replaceChildren(...[...markers.values()].map((c,i)=>new Option(c.name+' · '+view.source(c),i)));
      $('iqCyclesCsv').disabled=!report.sections.some(r=>r.cycles.length);
      paint();visible(true);status('')
    }catch(e){
      clear();if(!job.signal.aborted)status(e.message)
    }finally{
      controller=null;$('iqCancel').hidden=true;$('iqInputs').disabled=false
    }
  };
  $('iqScroll').onclick=e=>{
    const btn=e.target.closest('[data-pair],[data-channel]');
    if(!btn)return;
    const [i,j,k]=(btn.dataset.pair||btn.dataset.channel).split(',').map(Number);
    const r=report.sections[i],{g}=r;
    $('iqInspection').innerHTML=view.detail(r,j,k,options().tile);
    $('iqLocate').hidden=!r.active;$('iqOverlay').hidden=k!=null;
    const go=rect=>{detail.close();dialog.close();locate(rect)};
    $('iqLocate').onclick=()=>go(g);
    $('iqOverlay').onchange=e=>detail.classList.toggle('iqNoTiles',!e.target.checked);
    $('iqInspection').onclick=e=>{
      const n=e.target.dataset.tile;
      if(!r.active||n==null||e.target.tagName!=='BUTTON')return;
      const {cols,rows}=r.channels[j].tiles,u=n%cols,v=Math.floor(n/cols);
      const x=p=>Math.min(g.w,Math.floor(p*g.cols/cols)*g.step),y=p=>Math.min(g.h,Math.floor(p*g.rows/rows)*g.step);
      go({x:g.x+x(u),y:g.y+y(v),w:x(u+1)-x(u),h:y(v+1)-y(v)})
    };
    detail.showModal()
  };
  function save(data,name,type){
    const link=document.createElement('a');
    link.href=URL.createObjectURL(data instanceof Blob?data:new Blob([data],{type}));
    link.download='ImageQC'+name;link.click();setTimeout(()=>URL.revokeObjectURL(link.href),30000)
  }
  for(const key of ['Summary','Correlation','Cycles']){
    $('iq'+key+'Csv').onclick=()=>save(view.csv(report.sections,key.toLowerCase()),'_'+key+'.csv','text/csv;charset=utf-8')
  }
  $('iqPdf').onclick=async()=>{
    if(controller||!report)return;
    const job=controller=new AbortController();
    $('iqPdf').disabled=$('iqInputs').disabled=true;
    $('iqTools').inert=true;$('iqCancel').hidden=false;
    try{
      status('Preparing PDF…');
      const data=await ImagePdf.build(report,options(),job.signal,status);
      job.signal.throwIfAborted();
      save(data,'.pdf','application/pdf');status('')
    }catch(err){status(job.signal.aborted?'':err.message)}
    finally{
      controller=null;$('iqCancel').hidden=true;$('iqInputs').disabled=false;
      $('iqTools').inert=false;$('iqPdf').disabled=!report
    }
  };
  $('iqExports').addEventListener('click',async e=>{
    if(!['iqHtml','iqZip'].includes(e.target.id))return;
    const zip=e.target.id==='iqZip';
    try{
      e.target.disabled=true;status('Preparing export…');
      const data=await (zip?view.zip(report.sections):view.html($('iqReport'),report.sections));
      save(data,zip?'_Thumbnails.zip':'.html','text/html;charset=utf-8');status('')
    }catch(err){status(err.message)}
    finally{e.target.disabled=!report}
  });
  return {reset}
}
