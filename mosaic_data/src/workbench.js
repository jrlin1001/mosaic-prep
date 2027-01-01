/* Gate workbench. Only Apply mutates the session table. Display coordinates,
   numerical cutoffs and the calls used for writing are intentionally separate. */
'use strict';
function gateEditor({el,records,markerColor,onApply,onSelect,onView,onPreview,onExport,onManage,onWrite,onError,
                     isLocked=()=>false,canReplace=()=>false}){
  const root=el('gates'), qColors=['#617494','#ff6985','#39d9a0','#ffdc69'];
  const fmt=n=>n.toLocaleString('en-US');
  const pct=(n,total)=>total?(100*n/total).toFixed(1)+'%':'—';
  const icon=path=>'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+path+'"/></svg>';
  function axisFields(tag,id){
    return '<div class="ge-axis" id="axis'+tag+'">'+
      '<label for="marker'+id+'" title="'+(id?'Y target':'X marker or 2D reference')+'">'+tag+'</label><select aria-label="'+tag+' marker" id="marker'+id+'"></select>'+
      '<select id="gateOp'+id+'" aria-label="'+tag+' comparison"><option value=">=">≥</option><option value=">">&gt;</option></select>'+
      '<span class="ge-entry"><span class="ge-unit" aria-hidden="true">ln</span>'+
      '<input type="number" step="any" id="cut'+id+'" aria-label="'+tag+' positive threshold"></span></div>'
  }
  function scaleControl(tag,id){
    return '<label>'+tag+'<span>scale</span><select id="gateScale'+id+'" aria-label="'+tag+' scale">'+
      '<option value="ln">ln(x)</option><option value="log1p">ln(1+x)</option><option value="raw">Raw</option>'+
      '<option value="asinh">asinh</option><option value="cycif">CyCIF</option></select></label>'
  }
  root.innerHTML=`
    <div class="ge-left">
      <div class="ge-top">
        <div class="ge-switch"><button id="gate1D" aria-pressed="true" title="Gate a marker on a histogram">1D</button>
        <button id="gate2D" aria-pressed="false" title="Gate two markers on a density plot">2D</button></div>
        <button id="gatePrev" aria-label="Previous marker" title="Previous marker (←)">${icon('M15 5l-7 7 7 7')}</button>
        <button id="gateNext" aria-label="Next marker" title="Next marker (→)">${icon('M9 5l7 7-7 7')}</button>
        <span class="ge-gap"></span>
        <label class="ge-method ge-one">
          <span id="methodLabel1">Peak</span>${icon('M6 9l6 6 6-6')}
          <select id="gateMethod1" aria-label="1D Auto method">
            <option value="peak">Density peak</option>
            <option value="mixture">Gaussian mixture</option>
          </select>
        </label>
        <label class="ge-method ge-two" title="Choose how 2D Auto estimates cutoffs">
          <span id="methodLabel">Detect</span>${icon('M6 9l6 6 6-6')}
          <select id="gateMethod" aria-label="2D Auto method">
            <option value="detect">Detect relationship</option>
            <option value="coexpress">Co-expression</option>
            <option value="exclusive">Mutual exclusion</option>
            <option value="negative">Negative reference</option>
            <option value="conditional">Conditional peak · X+ parent</option>
            <option value="mixture">Gaussian mixture · Y</option>
            <option value="peak">Density peak · Y</option>
            <option value="independent">Independent peaks</option>
          </select>
        </label>
        <button id="gateAuto" title="Suggest a cutoff from the dominant density peak">Auto</button>
        <button id="gateOptions" title="Gate and plot settings" aria-label="Gate and plot settings">${icon('M3 7h4m4 0h10M3 17h10m4 0h4M7 5h4v4H7zM13 15h4v4h-4z')}</button>
      </div>
      ${axisFields('X','')}
      ${axisFields('Y','Y')}
      <div class="ge-scales">${scaleControl('X','')}${scaleControl('Y','Y')}</div>
      <div class="ge-pair-options">
        <label title="Keep X fixed as a reference while stepping through Y targets"><input id="gateLock" type="checkbox">Lock X reference</label>
        <label title="Create a double-positive column from X and Y"><input id="gatePair" type="checkbox">Save ++<span id="pairName">Double positive</span></label>
      </div>
      <div class="ge-actions">
        <button class="primary" id="saveGate"></button>
        <button id="gateRevert" title="Discard preview edits (Esc)" aria-label="Discard preview edits" hidden>${icon('M9 5l-5 5 5 5M4 10h10a5 5 0 0 1 0 10h-2')}</button>
        <button id="removeGate" title="Remove gate" aria-label="Remove gate" hidden>${icon('M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7')}</button>
      </div>
    </div>
    <div class="ge-center">
      <div class="ge-heading"><strong id="formula"></strong><div class="ge-stat"><span id="frequency"></span><span id="gateOdds" hidden></span></div></div>
      <div id="gateAdvice" role="status" hidden></div>
      <div class="ge-chart">
        <canvas id="hist" aria-label="Distribution of marker values. Drag the threshold line or edit the cutoff."></canvas>
        <canvas id="gateScatter" aria-label="Two-marker density. Drag a line to move one cutoff, or the intersection to move both."></canvas>
      </div>
      <div class="ge-hints">
        <div id="gateRange" hidden>
          <div class="ge-switch">
            <button id="gateFit" aria-pressed="true" title="Fit the main distribution without changing gate counts">Fit</button>
            <button id="gateFull" aria-pressed="false" title="Show the entire measured range">Full</button>
          </div>
          <span id="gateEdges"></span>
        </div>
        <span id="gateUnits"></span><span id="gateHint"></span>
      </div>
    </div>
    <div class="ge-right">
      <div class="ge-singles">
        <button id="positive"><span><i></i>Positive</span><b></b><small></small></button>
        <button id="negative"><span><i></i>Negative</span><b></b><small></small></button>
      </div>
      <div class="ge-quads">
        ${[1,3,0,2].map(i=>'<button id="q'+['NN','NP','PN','PP'][i]+'"><span><i></i>'+['− −','− +','+ −','+ +'][i]+'</span><b></b><small></small></button>').join('')}
      </div>
      <div class="ge-files ge-review">
        <button id="gateCompare" title="Compare cutoffs, positive fractions and stability">${icon('M3 20h18M6 16V8M12 16V4M18 16v-6')}Compare</button>
        <button id="gateManage" aria-label="Gate manager">${icon('M3 4h18v16H3zM3 9h18M3 14h18M9 9v11')}<span>Gate manager</span></button>
      </div>
      <div class="ge-files">
        <button id="gateWrite" title="Review changes and save gates to the measurement CSV">Save CSV</button>
        <button id="exportAll" title="Download all cells and applied gates as a separate CSV" aria-label="All cells CSV">${icon('M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4')}All cells</button>
      </div>
    </div>
    <dialog id="gateEditorOptions" aria-labelledby="gateSettingsTitle">
      <div class="line"><h2 id="gateSettingsTitle">Gate and plot settings</h2><button id="gateOptionsClose" aria-label="Close gate settings">Done</button></div>
      <h3>Negative reference</h3>
      <p>Choose a group you expect to be negative for Y. The percentile uses raw Y. The robust cutoff uses the median of ln(Y) plus k × 1.4826 × MAD on positive values.</p>
      <label>Reference cells<select id="gateReference"><option value="1">X+ cells</option><option value="0">X− cells</option></select></label>
      <label>Estimate<select id="gateNegMode"><option value="percentile">Percentile</option><option value="mad">Median + scaled MAD</option></select></label>
      <label>Percentile (%)<input id="gatePercentile" type="number" min="50" max="100" step="any" required value="99"></label>
      <label hidden>Multiplier k<input id="gateMultiplier" type="number" min="0.01" max="10" step="any" required value="3"></label>
      <h3>Gate estimation</h3>
      <p><strong>2D Auto</strong> fixes X and estimates Y, except for Independent peaks. Detect compares Y+ rates in X+ and X− cells. Co-expression favors a higher rate in X+, Mutual exclusion a lower rate. These methods require 20 cells per group.</p>
      <p><strong>Conditional peak</strong> fits Y in the X+ parent. Select Save ++ to record the child population in an optional column. Y alone still classifies the full table. <strong>Gaussian mixture</strong> uses the crossing between two fitted components. Weak fits leave the cutoff unchanged.</p>
      <p><strong>Compare</strong> previews alternative target cutoffs with X fixed. OR is the odds ratio (++ × −−) / (+− × −+). A dash means undefined. No correction is added to empty quadrants.</p>
      <p><strong>1D and Independent peaks</strong> estimate a cutoff from the dominant density peak using up to 50,000 measured values. A dashed line marks the peak. The bound sets the percentage of peak height used to estimate the peak width. Visible cells limits Auto and preview counts to the current field. Applying gates and saving calls always use the entire table.</p>
      <label>Peak bound (%)<input id="gateBound" type="number" required step="any" min="1" max="50" value="5"></label>
      <label class="ge-check"><input type="checkbox" id="gateZero">Estimate from rows with positive marker values only</label>
      <p><strong>Plot scales</strong></p>
      <label class="ge-check"><input type="checkbox" id="gateRawTicks">Label log axes in raw measurement units</label>
      <p>Enter <strong>ln(x)</strong> cutoffs. For example, ln(1500) ≈ 7.31322. The default plot uses the same natural log. Auto uses the plot scale to estimate a cutoff. Changing tick labels leaves the cutoff unchanged.</p>
      <p>When fewer than 0.5% of measurements occupy over 35% of an ln(x) or ln(1+x) axis, Fit places these outliers at the edges. Full restores their exact positions. Both views use every measured value for gate calls.</p>
      <p>The default ln(x) plot shows positive values. Counts include all finite measurements. Choose <strong>ln(1+x)</strong> to include zero and negative values. The plot and fields then use sign(x) × ln(1 + |x|). Raw and asinh change the plot and keep the cutoff in natural log units.</p>
      <p>CyCIF uses a natural log cutoff. Auto and the plot use ln(x + 3) in 1D and ln(x + 5) in 2D. Calls use x &gt; exp(cutoff). The plot line shows the actual decision boundary.</p>
      <small>Use the arrows to review markers. Enter applies and advances. In Record only, Enter saves thresholds to the gate table instead. Esc discards preview edits. Lock X keeps the reference fixed during 2D review.</small>
    </dialog>`;
  const swap=el('swapPlot').cloneNode(true);
  swap.id='swapGate';
  el('formula').after(swap);
  const axis=(tag,id)=>({tag,marker:el('marker'+id),cut:el('cut'+id),scale:el('gateScale'+id),op:el('gateOp'+id)});
  const X=axis('X',''),Y=axis('Y','Y');
  const rawTicks=el('gateRawTicks'),natural=a=>['log1p','ln','cycif'].includes(a.scale.value);
  const save=el('saveGate'),remove=el('removeGate'),hist=el('hist'),scatter=el('gateScatter'),
        lock=el('gateLock'),pairBox=el('gatePair'),hint=el('gateHint'),settings=el('gateEditorOptions');
  const positive=el('positive'),negative=el('negative');
  const method=el('gateMethod'),advice=el('gateAdvice');
  const single=el('gateMethod1'),comparison=createGateComparison();
  const methodNames={detect:'Detect',coexpress:'Co-express',exclusive:'Exclusive',independent:'Independent',
    peak:'Peak',mixture:'Mixture',conditional:'Conditional',negative:'Neg. ref.'};
  const refGroup=el('gateReference'),refMode=el('gateNegMode'),quantile=el('gatePercentile'),multiplier=el('gateMultiplier');
  refMode.onchange=()=>{
    multiplier.parentElement.hidden=refMode.value!=='mad';
    quantile.parentElement.hidden=refMode.value==='mad'
  };
  const quadrants=['NN','NP','PN','PP'].map((suffix,i)=>{
    const button=el('q'+suffix);
    button.style.setProperty('--quad',qColors[i]);
    button.onclick=()=>select(i);
    return button
  });
  let table,base,names=[],two=false,active=false,pairTouched=false,state=null;
  let dim=1,density=null,drag=null,autoText='',pairRule=null,existingPair=false,fitPlots=true;
  let subset=null,hoverCache=null;
  const rows=()=>subset?.rows??table.rows;
  const scopeName=()=>subset?.scope||(subset?.roi?'Checked ROIs':subset?'Visible cells':'All cells');
  const axes=()=>two?[X,Y]:[X];
  // Axis changes alone must not rewrite gates or change calls. Remember each
  // marker's display preference through rebinds without changing the API.
  const viewScales=new Map();
  const recording=records.active;
  const locked=a=>(two&&a===X&&lock.checked)||!recording()&&(isLocked(a.marker.value)||
    table.defs.some(d=>d.pair?.includes(a.marker.value)&&isLocked(GateMath.name(d))));
  const label=k=>[...base.binary].find(([,d])=>d.marker===k)?.[0]||k+'p';
  const key=a=>a.marker.value;
  // Applied AND columns retain their original name when the axes trade places.
  let outputPair;
  const pairKey=()=>GateMath.name({pair:outputPair});
  function fillMarkers(a,k){
    const options=names.map(name=>{
      const item=new Option(name+((recording()?records.rule(name):table.binary.has(label(name)))?'  ✓':''),name);
      if(a===Y)item.disabled=name===key(X);
      return item
    });
    a.marker.replaceChildren(...options);
    if(names.includes(k)&&!(a===Y&&k===key(X)))a.marker.value=k
  }
  // Keep the full-precision boundary separate from its compact label. Returning
  // to a saved gate, locking X or swapping axes must never round its cutoff.
  const unitsName=a=>a.units==='log1p'?'ln(1+x)':'ln';
  function showCut(a,threshold){
    const raw=a.scale.value==='cycif'?Math.exp(threshold):threshold;
    a.units=GateMath.cutoffUnits(a.scale.value,raw);
    const log=GateMath.logCut({threshold,scale:a.scale.value},a.units);
    a.exact=threshold;
    a.cut.value=Number.isFinite(log)?String(+log.toPrecision(7)):'';
    a.label=a.cut.value
  }
  function readCut(a){
    const value=a.cut.valueAsNumber;
    if(!Number.isFinite(value))return NaN;
    if(a.cut.value===a.label)return a.exact;
    return a.scale.value==='cycif'?value:GateMath.fromLogCut(value,a.units)
  }
  function setup(a){
    const marker=key(a);
    a.saved=recording()?records.rule(marker):table.defs.find(g=>g.marker===marker);
    a.output=a.saved?marker+'p':label(marker);
    a.replace=!recording()&&!!(a.saved?.replace||canReplace(marker));
    a.imported=!recording()&&!a.saved&&!a.replace&&base.binary.has(a.output);
    a.conflict=!recording()&&!a.imported&&!GateData.allowed(base,marker,a.replace);
    const scale=GateMath.displayScale(a.saved?.scale);
    const preferred=viewScales.get(marker)||(scale==='asinh'?'asinh':'ln');
    a.scale.value=recording()?(records.strict()?'cycif':'ln'):scale==='cycif'?'cycif':preferred;
    if(a.scale.value==='ln'&&a.saved?.threshold<=0)a.scale.value='log1p';
    a.op.value=a.saved?.op||(a.scale.value==='cycif'?'>':'>=');
    a.cut.placeholder=a.imported?'Imported':a.conflict?'Unavailable':'Cutoff';
    showCut(a,a.imported||a.conflict?undefined:a.saved?.threshold);
    a.seedCut=!a.imported&&!a.conflict&&!a.saved;
    a.suggestion=null;a.modified=false;
    if(a.seedCut&&records.batch()){
      const sample=GateMath.sample(subset?{...base,rows:subset.rows}:base,marker,el('gateZero').checked);
      const suggestion=GateMath.suggest(sample,a.scale.value,two?2:1,el('gateBound').valueAsNumber/100);
      if(suggestion){a.suggestion=suggestion;showCut(a,suggestion.threshold)}
      else {showCut(a,undefined);a.cut.placeholder='Enter ln'}
      a.seedCut=false
    }
  }
  function restrict(a){
    const fixed=locked(a);
    a.marker.disabled=!!records.batch()||two&&a===X&&lock.checked;
    if(a===X){
      swap.disabled=a.marker.disabled;
      swap.title=swap.disabled?'Clear Lock X reference to swap axes':'Swap X and Y axes'
    }
    a.cut.disabled=a.imported||a.conflict||fixed;
    a.scale.disabled=recording()||a.conflict||fixed;
    a.op.disabled=recording()||a.cut.disabled||a.scale.value==='cycif';
    a.cut.title=a.imported?'Supplied gate. Use Gate manager to enable replacement.':
      fixed?'Locked threshold':'Natural log cutoff';
    a.scale.title=a.scale.value==='cycif'?'CyCIF display with a natural log cutoff':
      a.scale.value==='log1p'?'Signed natural log with zero included':
      a.scale.value==='ln'?'Natural log of positive measurements':'Plot scale only. Cutoffs use natural logs.'
  }
  // Keep a supplied binary column distinct from a threshold inferred on new data.
  function rule(a){
    if(a.imported)return {marker:key(a),imported:true};
    const t=readCut(a);
    if(!Number.isFinite(t)||a.conflict||!key(a))return null;
    const r={marker:key(a),threshold:t};
    if(['asinh','cycif'].includes(a.scale.value))r.scale=a.scale.value;
    if(a.op.value==='>'||r.scale==='cycif')r.op='>';
    if(a.replace)r.replace=true;
    if(!Number.isFinite(GateMath.rawCut(r))||(r.scale==='cycif'&&GateMath.rawCut(r)<=0))return null;
    const old=a.saved;
    return old&&old.threshold===t&&(old.scale==='cycif')===(r.scale==='cycif')&&
      (old.op||(old.scale==='cycif'?'>':'>='))===a.op.value?old:r
  }
  const call=(r,a)=>a.imported?GateData.status(table,a.output,r):GateMath.call(r[a.rule.marker],a.rule);
  function initPlot(){
    for(const a of axes()){
      let lo=Infinity,hi=-Infinity;
      const marker=key(a),scale=a.scale.value;
      const v=new Float64Array(table.rows.length);
      for(let i=0;i<v.length;i++){
        const raw=table.rows[i][marker];
        const x=Number.isFinite(raw)?GateMath.transform(raw,scale,dim):NaN;
        v[i]=x;
        if(Number.isFinite(x)){lo=Math.min(x,lo);hi=Math.max(x,hi)}
      }
      a.allNumbers=v;
      if(lo===Infinity){lo=0;hi=1}
      if(lo===hi){const pad=Math.abs(lo)*.05||.5;lo-=pad;hi+=pad}
      a.full={lo,hi};
      // Fit in display coordinates, including ln(x+5) in 2D CyCIF review.
      // Keep the histogram's existing ln and signed-log behavior.
      const canFit=two||scale==='ln'||scale==='log1p';
      a.fit=canFit?GateMath.fitRange(v,lo,hi):null
    }
    setRange();
  }
  function updateUnits(){
    const units=el('gateUnits');
    const same=!two||X.units===Y.units,parts=same?[unitsName(X)]:[];
    for(const a of axes()){
      const label=unitsName(a),prefix=a.cut.previousElementSibling;
      prefix.textContent=a.units==='log1p'?'ln+':'ln';
      const entry=a.cut.parentElement;
      if(a.cut.value.length>9&&a.rule)entry.dataset.short=String(+a.cut.valueAsNumber.toPrecision(7));
      else delete entry.dataset.short;
      a.cut.setAttribute('aria-label',a.tag+' natural log threshold ('+label+')');
      if(!a.rule||a.imported)continue;
      const fields=two?[a.tag]:[];
      if(!same)fields.push(label);
      fields.push(String(+a.cut.valueAsNumber.toPrecision(4)));
      parts.push(fields.join(' '))
    }
    if(rawTicks.checked||!axes().some(natural))parts.push('raw ticks');
    else if(axes().some(a=>a.scale.value==='cycif'))parts.push('CyCIF ticks ln(x+'+(two?5:3)+')');
    units.textContent=parts.join(' · ');
    units.title=axes().map(equation).join('  ·  ')
  }
  // Keep axes stable across tissue pans. Only the drawn rows and the
  // denominator change, so moving the camera cannot move a draft cutoff.
  function setSubset(next){
    if(subset===next)return;
    subset=next;
    if(!state)return;
    for(const a of axes())a.suggestion=null;
    autoText='';
    setRange();update(false)
  }
  function setRange(){
    hoverCache=null;
    for(const a of axes()){
      a.numbers=subset?Float64Array.from(subset.indices,i=>a.allNumbers[i]):a.allNumbers;
      const {lo,hi}=fitPlots&&a.fit?a.fit:a.full;
      a.lo=lo;a.hi=hi;
      // Only seed new gates. Switching Fit / Full must never move a cutoff.
      if(a.seedCut)
        showCut(a,GateMath.fromDisplay(lo/2+hi/2,a.scale.value,dim));
      a.seedCut=false
    }
    const bins=X.bins=new Uint32Array(80);
    let plotted=0,edges=0;
    for(let i=0;i<X.numbers.length;i++){
      const x=X.numbers[i],y=two?Y.numbers[i]:NaN;
      if(!Number.isFinite(x)||(two&&!Number.isFinite(y)))continue;
      if(x<X.lo||x>X.hi||two&&(y<Y.lo||y>Y.hi)){
        edges++;
        if(two)continue
      }
      plotted++;
      if(!two)bins[clamp(Math.floor((x-X.lo)/(X.hi-X.lo)*bins.length),0,bins.length-1)]++
    }
    X.plotted=plotted;density=null;
    el('gateRange').hidden=!axes().some(a=>a.fit);
    el('gateFit').setAttribute('aria-pressed',String(fitPlots));
    el('gateFull').setAttribute('aria-pressed',String(!fitPlots));
    el('gateEdges').textContent=edges?fmt(edges)+(two?' hidden':' at edges'):'';
    el('gateEdges').title=edges?'Full shows all '+fmt(edges)+' outliers at their measured positions. Counts include all measured cells.':''
  }
  const exportButton=el('exportAll'),writeButton=el('gateWrite');
  const exportLabel=exportButton.innerHTML,exportTitle=exportButton.title,writeTitle=writeButton.title;
  function resetPlot(swapping=false){
    comparison.dismiss();
    if(!swapping){autoText='';pairTouched=false}
    drag=null;
    dim=two?2:1;
    root.dataset.dim=dim;
    el('gate1D').setAttribute('aria-pressed',String(!two));
    el('gate2D').setAttribute('aria-pressed',String(two));
    const batch=records.batch(),rec=recording();
    el('gate1D').disabled=lock.disabled=!!batch;
    el('gate2D').disabled=!!batch||names.length<2;
    el('gatePrev').disabled=batch?batch.i===0:names.length<=dim;
    el('gateNext').disabled=!batch&&names.length<=dim;
    pairBox.parentElement.hidden=rec;
    writeButton.textContent=rec?'Gate CSV':'Save CSV';
    writeButton.title=rec?'Download recorded gate values for all slides':writeTitle;
    exportButton.innerHTML=rec?'Gate Excel':exportLabel;
    exportButton.setAttribute('aria-label',rec?'Save gate table as Excel':'All cells CSV');
    exportButton.title=rec?'Save a workbook copy':exportTitle;
    if(!names.length){state=null;if(active)onPreview(null);return}
    if(two){
      if(!swapping||!table.binary.has(pairKey())){
        outputPair=[key(X),key(Y)];
        const reverse=[key(Y),key(X)];
        if(!table.binary.has(pairKey())&&table.binary.get(GateMath.name({pair:reverse}))?.pair)
          outputPair=reverse
      }
      pairRule=table.defs.find(r=>r.pair&&GateMath.name(r)===pairKey());
      const allow=canReplace(pairKey())||pairRule?.replace;
      existingPair=base.binary.has(pairKey())&&!pairRule&&!allow;
      const canCreate=GateData.canPair(base,outputPair,!!allow);
      // Keep a deliberately chosen output through a swap, never across new pairs.
      pairBox.checked=!!pairRule||(canCreate&&swapping&&pairBox.checked);
      pairBox.disabled=!!pairRule||!canCreate||isLocked(pairKey());
      if(rec){pairRule=null;pairBox.checked=false;pairBox.disabled=true}
      el('pairName').textContent=pairKey();
      el('pairName').title=existingPair?'Supplied column protected':pairRule?'Remove the applied pair with the trash button':pairKey()
    }
    for(const a of axes())restrict(a);
    initPlot();update()
  }
  function configure(t,src,markers,defaults,region=null){
    subset=region;
    const fresh=base!==src;
    const x=fresh?t.defs.find(d=>!d.pair)?.marker||defaults[0]:key(X);
    const y=fresh?defaults.find(k=>k!==x):key(Y);
    if(fresh){viewScales.clear();fitPlots=true;method.value='detect';single.value='peak'}
    base=src;table=t;names=markers;
    if(fresh||names.length<2)two=false;
    if(!two||!names.includes(key(X)))lock.checked=false;
    fillMarkers(X,x);
    fillMarkers(Y,y);
    if(names.length)setup(X);
    if(two)setup(Y);
    resetPlot()
  }
  function focus(k){
    if(!names.includes(k))return false;
    two=false;lock.checked=false;
    X.marker.value=k;setup(X);resetPlot();return true
  }
  function showPair(x,y){
    if(!names.includes(x)||!names.includes(y)||x===y)return false;
    two=true;lock.checked=!!records.batch();X.marker.value=x;fillMarkers(Y,y);
    setup(X);setup(Y);resetPlot();return true
  }
  function changeMode(pairMode){
    if(pairMode===two||!names.length||pairMode&&names.length<2)return;
    two=pairMode;lock.checked=false;
    if(two){fillMarkers(Y,key(Y));setup(Y)}
    resetPlot()
  }
  function changeMarker(a){
    setup(a);
    if(two&&a===X){
      const old=key(Y);
      fillMarkers(Y,old);
      if(key(Y)!==old)setup(Y)
    }
    resetPlot()
  }
  swap.onclick=()=>{
    if(!two||lock.checked)return;
    // Snapshot both input sets first. An ordinary marker change would reset
    // the cutoff to its saved value and lose any edits still in preview.
    const draft=a=>({marker:key(a),cut:a.cut.value,scale:a.scale.value,op:a.op.value,
      units:a.units,label:a.label,exact:a.exact,modified:a.modified,suggestion:a.suggestion});
    const x=draft(X),y=draft(Y);
    X.marker.value=y.marker;fillMarkers(Y,x.marker);
    for(const [a,d] of [[X,y],[Y,x]]){
      setup(a);
      a.cut.value=d.cut;a.scale.value=d.scale;a.op.value=d.op;
      a.units=d.units;a.label=d.label;a.exact=d.exact;
      a.modified=d.modified;a.suggestion=d.suggestion;a.seedCut=false
    }
    autoText='';resetPlot(true)
  };
  function step(direction){
    if(records.batch())return records.move(direction);
    if(names.length<=dim)return;
    const a=two?Y:X;
    let i=names.indexOf(key(a));
    do{i=(i+direction+names.length)%names.length}while(two&&names[i]===key(X));
    a.marker.value=names[i];changeMarker(a)
  }
  function preview(){
    if(!state?.valid)return null;
    return two?{x:X.rule,y:Y.rule}:{x:X.rule}
  }
  function dirty(){
    return !!(state&&!state.applied&&(pairTouched||axes().some(a=>a.modified&&a.rule!==a.saved)))
  }
  function publish(){
    if(active)onPreview(recording()||two||dirty()?preview():null)
  }
  function setActive(enabled){
    if(active===enabled)return;
    active=enabled;
    if(active){draw();publish()}else onPreview(null)
  }
  function axisState(){return {x:key(X),y:two?key(Y):null,two,lockX:two&&lock.checked}}
  // Called while the image preview updates. Avoid publishing recursively.
  function setReference(enabled){
    if(records.batch()||!two||lock.checked===!!enabled)return;
    lock.checked=!!enabled;restrict(X);
    updateAuto()
    draw()
  }
  function equation(a){
    const cut=a.rule?String(+a.cut.valueAsNumber.toPrecision(7)):'…',marker=key(a);
    const term=a.units==='log1p'?'signed ln(1+'+marker+')':'ln('+marker+')';
    return a.output+(a.imported?' · Imported':' = '+term+(a.op.value==='>'?' > ':' ≥ ')+cut)
  }
  function classify(row){
    const x=call(row,X);
    if(!two||x==null)return x;
    const y=call(row,Y);
    return y==null?null:2*x+y
  }
  function update(repaintImage=true){
    comparison.dismiss();
    advice.hidden=true;
    for(const a of axes())a.rule=rule(a);
    updateUnits();
    const valid=axes().every(a=>a.rule);
    const createPair=two&&pairBox.checked&&!pairRule;
    const applied=valid&&!createPair&&axes().every(a=>a.imported||a.rule===a.saved);
    const counts=[0,0,0,0],count=rows().length;
    let total=0;
    if(valid){
      for(const r of rows()){
        const i=classify(r);
        if(i!=null){counts[i]++;total++}
      }
    }
    state={valid,applied,counts,total,createPair};
    el('gateRevert').hidden=!dirty();
    for(const a of axes())if(!a.cut.disabled){
      a.cut.title='Natural log cutoff · '+equation(a)
    }
    const form=el('formula');
    if(two){
      const parts=axes().map(a=>{
        const tag=document.createElement('span');
        tag.className='ge-'+a.tag;
        tag.textContent=a.tag+' · '+key(a);
        const role=document.createElement('small');
        role.textContent=a===X?'reference':'target';
        tag.append(role);return tag
      });
      form.replaceChildren(...parts)
    }else form.textContent=equation(X);
    form.title=axes().map(equation).join('  ·  ');
    el('frequency').textContent=valid?pct(counts[two?3:1],total)+(two?' double positive':' positive'):'';
    const ratio=el('gateOdds');
    ratio.hidden=!two;
    if(two){
      const value=valid?GateAnalysis.oddsText(counts):'—';
      ratio.textContent='OR '+value;
      ratio.title='Odds ratio (++ × −−) / (+− × −+) · '+scopeName()+
        (valid?' · ('+counts[3]+' × '+counts[0]+') / ('+counts[2]+' × '+counts[1]+')':'')+
        (value==='—'?' · Undefined':'');
      ratio.setAttribute('aria-label','Odds ratio '+(value==='—'?'undefined':value))
    }
    if(two&&method.value==='conditional'&&valid)parentSummary();
    const details=[];
    if(subset)details.push(fmt(count)+(subset.qc?' · '+scopeName():subset.roi?' in ROIs':' in view'));
    if(!valid)details.push(axes().some(a=>a.conflict)?'Output name already in use':'Enter a valid log cutoff');
    else {
      if(!applied)details.push(autoText||'Preview');
      if(total!==count)details.push(fmt(count-total)+' missing');
      if(X.plotted<total)details.push(fmt(X.plotted)+' plotted');
      for(const a of axes()){
        if(a.imported)continue;
        const f=pos(a);
        if(!(f>=0&&f<=1))details.push(a.tag+' cutoff off plot')
      }
      if(!details.length)details.push(fmt(total)+' measured');
      if(axes().some(a=>!a.cut.disabled))details.push(two?'Drag cutoffs':'Drag to adjust')
    }
    hint.textContent=details.join(' · ');
    hint.title=hint.textContent;
    // Both summaries use measured cells as the denominator. The display
    // preference only moves the two values and never changes selection.
    (two?quadrants:[negative,positive]).forEach((b,i)=>{
      b.disabled=!(two||recording()?valid:applied)||!counts[i];
      b.querySelector('b').textContent=valid?fmt(counts[i]):'—';
      b.querySelector('small').textContent=valid?pct(counts[i],total):'—';
      b.title=two?'Select '+key(X)+(i&2?'+':'−')+' / '+key(Y)+(i&1?'+':'−')+' cells':
        applied||recording()?'Select '+fmt(counts[i])+' cells':'Apply the gate before selecting cells'
    });
    save.disabled=!valid;
    save.textContent=two?(applied?(pairRule?'Show double positives':'Show X gate'):'Apply gates'):
      (applied?'Show ':X.saved?'Update ':'Create ')+X.output;
    save.title=applied?'Color by the applied gate':'Apply to all '+fmt(table.rows.length)+' cells. Save CSV writes the applied gates to disk.';
    updateAuto()
    remove.hidden=recording()||(two?!pairRule:!X.saved);
    if(recording()){
      const batch=records.batch();
      save.textContent=batch?(batch.i+1===batch.keys.length?'Record & finish':'Record & next'):(two?'Record cutoffs':'Record cutoff');
      save.title='Record natural log values in the gate table only';
    }
    remove.disabled=two?isLocked(pairKey()):locked(X);
    remove.title=two?'Remove '+pairKey():'Remove '+X.output+' and its dependent double gates';
    draw();if(repaintImage)publish()
  }
  function apply(){
    if(!state?.valid)return false;
    if(recording()){records.save(axes().map(a=>a.rule));return false}
    const colorBy=two&&pairBox.checked?pairKey():X.output;
    if(state.applied){onView(colorBy);return true}
    const defs=table.defs.slice();
    for(const a of axes()){
      if(a.imported||a.rule===a.saved)continue;
      const i=defs.findIndex(d=>d.marker===key(a));
      if(i<0)defs.push(a.rule);else defs[i]=a.rule
    }
    if(state.createPair){
      const d={pair:outputPair};
      if(canReplace(pairKey()))d.replace=true;
      defs.push(d)
    }
    return onApply({defs,colorBy})
  }
  function removeCurrent(){
    if(recording())return;
    const marker=key(X);
    const defs=table.defs.filter(d=>two?d!==pairRule:d.marker!==marker&&!d.pair?.includes(marker));
    onApply({defs,colorBy:marker})
  }
  function revert(){
    for(const a of axes())setup(a);
    resetPlot()
  }
  function select(index){
    if(!state?.valid)return;
    const ids=[];
    for(const r of rows())if(classify(r)===index)ids.push(r[table.key]);
    onSelect(ids)
  }
  const selectedMethod=()=>two?method:single;
  const target=()=>two?Y:X;
  const groupName=()=>refGroup.value==='1'?'X+':'X−';
  const referenceLabel=()=>groupName()+' · '+(refMode.value==='mad'?multiplier.value+' × scaled MAD':'P'+quantile.value);
  function updateAuto(){
    const selector=selectedMethod(),kind=selector.value,button=el('gateAuto');
    el(two?'methodLabel':'methodLabel1').textContent=methodNames[kind];
    selector.parentElement.title=selector.selectedOptions[0].text+' · Choose Auto method';
    const unavailable=rows().length<2||target().cut.disabled||(two&&!X.rule);
    el('gateCompare').disabled=unavailable;
    button.disabled=kind==='independent'?rows().length<2||axes().every(a=>a.cut.disabled):
      unavailable;
    button.title=kind==='independent'?'Estimate each editable cutoff from its density peak':
      target().cut.disabled?'Choose an editable target.':two&&!X.rule?'Enter a valid X cutoff first.':
      methodNames[kind]+(two?' · Keep X fixed and suggest Y':' · Suggest X');
    if(subset)button.title+=' · '+scopeName()+' only'
  }
  function parentSummary(){
    const [, ,pn,pp]=state.counts;
    advice.hidden=false;
    advice.classList.remove('warning');
    advice.textContent='Within X+ · '+fmt(pp)+' / '+fmt(pp+pn)+' Y+ ('+pct(pp,pp+pn)+')';
    advice.title='Double-positive fraction among X+ cells with measured Y'+
      (recording()?'':pairBox.checked?' · Child column '+pairKey():pairBox.disabled?'':' · Select Save ++ to add the child column')
  }
  method.onchange=single.onchange=()=>{
    advice.hidden=true;updateAuto();
    if(two&&method.value==='conditional'&&state?.valid)parentSummary()
  };
  function validSettings(){
    for(const input of [el('gateBound'),refMode.value==='mad'?multiplier:quantile]){
      if(input.checkValidity())continue;
      if(!settings.open)settings.showModal();
      input.focus();input.reportValidity();return false
    }
    return true
  }
  function estimator(){
    const a=target();
    return GateAnalysis.prepare({...base,rows:rows()},{
      x:key(X),y:two?key(Y):null,reference:r=>call(r,X),scale:a.scale.value,op:a.op.value,
      bound:el('gateBound').valueAsNumber/100,removeZero:el('gateZero').checked,
      negativeGroup:+refGroup.value,negativeMode:refMode.value,quantile:quantile.valueAsNumber,
      multiplier:multiplier.valueAsNumber
    })
  }
  function previewEstimate(kind,result){
    const a=target();
    const {positive,negative,n,yes,no,reason}=result;
    let summary=reason,detail=reason?'No cutoffs changed.':fmt(n)+' cells used for estimation';
    if(!reason){
      selectedMethod().value=kind;
      a.suggestion=Number.isFinite(result.peak)?result:null;
      a.modified=true;showCut(a,result.threshold);
      autoText='Auto preview';update();
      if(GateAnalysis.directional(kind)){
        summary=methodNames[result.mode]+' · Y+ in X+ '+pct(yes,positive)+' vs X− '+pct(no,negative);
        detail=fmt(n)+' paired cells ('+fmt(positive)+' X+, '+fmt(negative)+' X−)'
      }else if(kind==='negative'){
        summary='Negative reference · '+referenceLabel()+' · '+fmt(n)+' cells'
      }else if(kind==='conditional'){
        summary=advice.textContent;
        if(!recording()&&pairBox.checked)detail+=' · Child column '+pairKey()
      }else if(kind==='mixture'){
        summary='Gaussian mixture · '+result.weights.map(w=>pct(w,1)).join(' / ');
        detail+=' · Low and high fitted weights · BIC gain '+result.bicGain.toFixed(1)
      }
    }
    advice.textContent=summary||'';
    advice.title=(summary?summary+' · ':'')+detail;
    advice.classList.toggle('warning',!!reason);
    advice.hidden=!summary
  }
  el('gateCompare').onclick=()=>{
    if(!validSettings())return;
    const a=target();
    comparison.open({engine:estimator(),two,context:(two?equation(X)+' fixed  ·  Y = ':'X = ')+key(a)+
      '  ·  '+scopeName()+' ('+fmt(rows().length)+')',
      current:a.rule,scale:a.scale.value,op:a.op.value,units:a.scale.value==='log1p'?'ln(1+x)':'ln',
      negative:referenceLabel(),preview:previewEstimate})
  };
  function autoGate(){
    if(!validSettings())return;
    const kind=selectedMethod().value;
    if(kind!=='independent'){previewEstimate(kind,estimator().estimate(kind));return}
    const bound=el('gateBound');
    const failed=[];
    let changed=false;
    for(const a of axes()){
      if(a.cut.disabled)continue;
      const data=GateMath.sample(subset?{...base,rows:subset.rows}:base,key(a),el('gateZero').checked);
      const suggestion=GateMath.suggest(data,a.scale.value,dim,bound.valueAsNumber/100);
      if(!suggestion){failed.push(key(a));continue}
      a.suggestion=suggestion;a.modified=true;
      showCut(a,suggestion.threshold);
      changed=true
    }
    if(failed.length)onError('No suggestion for '+failed.join(', ')+'. Check the plot scale and range of measured values.');
    if(changed){autoText='Auto preview';update()}
  }

  // Canvas geometry is expressed in CSS pixels so hit testing works at any
  // Windows display scale. Only the cached density map depends on the data.
  const fit=(n,a)=>(n-a.lo)/(a.hi-a.lo);
  // Skip out-of-range pairs in both the density and the hover lookup.
  // Clamping them to the frame would create a false band along the edge.
  function plotFraction(a,i){
    const n=a.numbers[i];
    return n>=a.lo&&n<=a.hi?fit(n,a):NaN
  }
  const pos=a=>a.rule&&!a.imported?
    fit(GateMath.transform(GateMath.rawCut(a.rule),a.scale.value,dim),a):NaN;
  function region(canvas){
    const w=canvas.clientWidth,h=canvas.clientHeight;
    if(canvas===hist)return {w,h,l:0,t:0,pw:w,ph:h-22};
    const l=w<280?34:48,t=9;
    return {w,h,l,t,pw:w-l-9,ph:h-t-21}
  }
  function hoverPoints(){
    if(!two||!state||!active)return [];
    const {w,h,l,t,pw,ph}=region(scatter);
    if(hoverCache?.w===w&&hoverCache.h===h)return hoverCache.points;
    const points=[],data=rows();
    for(let i=0;i<data.length;i++){
      const u=plotFraction(X,i),v=plotFraction(Y,i);
      if(Number.isFinite(u)&&Number.isFinite(v))
        points.push({id:data[i][table.key],x:l+pw*u,y:t+ph*(1-v)})
    }
    hoverCache={w,h,points};
    return points
  }
  function renderDensity(w,h,ratio){
    if(density?.width===Math.round(w*ratio)&&density.height===Math.round(h*ratio))return density;
    density=Density.render(w,h,X.numbers.length,i=>plotFraction(X,i),i=>1-plotFraction(Y,i),ratio);
    return density
  }
  function draw(){
    if(!state)return;
    const canvas=two?scatter:hist;
    const {w,h,l,t,pw,ph}=region(canvas);
    if(pw<1||ph<1)return;
    const dpr=window.devicePixelRatio||1;
    const rw=Math.round(w*dpr),rh=Math.round(h*dpr);
    if(canvas.width!==rw||canvas.height!==rh){canvas.width=rw;canvas.height=rh}
    const ctx=canvas.getContext('2d');
    ctx.setTransform(dpr,0,0,dpr,0,0);
    ctx.clearRect(0,0,w,h);
    ctx.fillStyle='#0e1118';ctx.fillRect(l,t,pw,ph);
    const x=l+pw*pos(X),y=two?t+ph*(1-pos(Y)):NaN;
    const right=l+pw,bottom=t+ph;
    const inX=x>=l&&x<=right,inY=y>=t&&y<=bottom;
    function line(ax,ay,bx,by,color,width=1){
      ctx.beginPath();ctx.strokeStyle=color;ctx.lineWidth=width;
      ctx.moveTo(ax,ay);ctx.lineTo(bx,by);ctx.stroke()
    }
    // The domain is already transformed. Label it directly for ln axes,
    // or use the inverse for raw labels. Neither option moves the cutoff.
    const ticks=(a,n)=>GateMath.ticks(a.lo,a.hi,natural(a)&&!rawTicks.checked?'raw':a.scale.value,n,dim);
    ctx.font=(w<280?'10':'11')+'px Interface, system-ui';
    ctx.fillStyle='#c4cada';ctx.textAlign='center';ctx.textBaseline='top';
    let edge=-Infinity;
    for(const {f,label} of ticks(X,clamp(Math.floor(pw/72)+1,2,10))){
      const vx=l+pw*f,width=Math.min(ctx.measureText(label).width,pw/2-4);
      const tx=clamp(vx,l+width/2+3,right-width/2-3);
      if(tx-width/2<edge+5)continue;
      line(vx,t,vx,bottom,'#ffffff19');
      line(vx,bottom,vx,bottom+3,'#acb6cd8c');
      ctx.fillText(label,tx,bottom+5,Math.max(1,width+1));edge=tx+width/2
    }
    if(two){
      ctx.textAlign='right';ctx.textBaseline='middle';
      for(const {f,label} of ticks(Y,clamp(Math.floor(ph/38)+1,2,14))){
        const vy=bottom-ph*f;
        line(l,vy,right,vy,'#ffffff19');
        line(l-3,vy,l,vy,'#acb6cd8c');
        ctx.fillText(label,l-6,vy,l-7)
      }
      if(Number.isFinite(x)&&Number.isFinite(y)){
        const xx=clamp(x,l,right),yy=clamp(y,t,bottom);
        for(let i=0;i<4;i++){
          ctx.fillStyle=qColors[i]+'12';
          ctx.fillRect(i&2?xx:l,i&1?t:yy,i&2?right-xx:xx-l,i&1?yy-t:bottom-yy)
        }
      }
      ctx.drawImage(renderDensity(pw,ph,dpr),l,t,pw,ph);
    }else {
      for(let i=1;i<4;i++)line(l,t+ph*i/4,right,t+ph*i/4,'#ffffff10');
      const accent=markerColor(key(X));
      root.style.setProperty('--pos',accent);
      const peak=Math.max(1,...X.bins),width=pw/X.bins.length;
      for(let i=0;i<X.bins.length;i++){
        if(!X.bins[i])continue;
        const height=Math.max(1,(ph-10)*X.bins[i]/peak);
        ctx.fillStyle=(i+.5)*width>=x?accent:'#627390';
        ctx.fillRect(i*width,bottom-height,Math.max(1,width-1),height)
      }
    }
    if(!X.plotted){
      ctx.textAlign='center';ctx.font='12px system-ui';ctx.fillStyle='#b1b6c5';
      ctx.fillText(subset?.qc&&!subset.rows.length?'No cells match this QC filter':subset?.roi&&!subset.rows.length?'No cells in checked ROIs':subset&&!subset.rows.length?'No cells in view':'No values on this scale',l+pw/2,t+ph/2,pw)
    }
    for(const a of axes()){
      if(!a.suggestion)continue;
      const u=fit(a.suggestion.peak,a);
      if(u<0||u>1)continue;
      ctx.setLineDash([3,3]);
      if(a===X)line(l+u*pw,t,l+u*pw,bottom,'#fff9');
      else line(l,bottom-u*ph,right,bottom-u*ph,'#fff9');
      ctx.setLineDash([])
    }
    if(inX){
      const color=two?qColors[2]:qColors[3];
      line(x,t,x,bottom,'#0c101bc4',4);
      if(two&&lock.checked)ctx.setLineDash([6,3]);
      line(x,t,x,bottom,color,2);
      ctx.setLineDash([]);
      ctx.fillStyle=color;ctx.beginPath();
      ctx.moveTo(x-6,t);ctx.lineTo(x+6,t);ctx.lineTo(x,t+8);ctx.fill()
    }
    if(inY){
      line(l,y,right,y,'#0c101bc4',4);
      line(l,y,right,y,qColors[1],2);
      ctx.fillStyle=qColors[1];ctx.beginPath();
      ctx.moveTo(l,y-6);ctx.lineTo(l,y+6);ctx.lineTo(l+8,y);ctx.fill()
    }
    if(inX&&inY){
      ctx.beginPath();ctx.arc(x,y,4.5,0,Math.PI*2);
      ctx.strokeStyle='#11151d';ctx.lineWidth=1.5;ctx.fillStyle='#fff';ctx.fill();ctx.stroke()
    }
  }
  function coordinates(e){
    const canvas=e.currentTarget,box=canvas.getBoundingClientRect();
    const {l,t,pw,ph}=region(canvas);
    const x=(e.clientX-box.left-l)/pw,y=1-(e.clientY-box.top-t)/ph;
    const dx=Math.abs(pw*(x-clamp(pos(X),0,1))),dy=two?Math.abs(ph*(y-clamp(pos(Y),0,1))):Infinity;
    let targets=axes().filter(a=>!a.cut.disabled);
    if(targets.length===2&&(dx>10||dy>10||!Number.isFinite(dx+dy))){
      if(!Number.isFinite(dx))targets=[X];
      else if(!Number.isFinite(dy))targets=[Y];
      else targets=[dx<=dy?X:Y]
    }
    return {targets,x,y}
  }
  function move(e){
    const {targets,x,y}=coordinates(e);
    if(!drag){
      e.currentTarget.style.cursor=!targets.length?'default':targets.length>1?'move':targets[0]===X?'ew-resize':'ns-resize';
      return
    }
    if(e.pointerId!==drag.id)return;
    for(const a of drag.axes){
      const v=clamp(a===X?x:y,0,1);
      const value=GateMath.fromDisplay(a.lo+v*(a.hi-a.lo),a.scale.value,dim);
      if(Number.isFinite(value))showCut(a,value);
      a.suggestion=null;a.modified=true
    }
    autoText='';update()
  }
  for(const canvas of [hist,scatter]){
    canvas.onpointerdown=e=>{
      if(e.button!==0||drag)return;
      const {targets}=coordinates(e);
      if(!targets.length)return;
      drag={axes:targets,id:e.pointerId};
      canvas.setPointerCapture(e.pointerId);
      move(e)
    };
    canvas.onpointermove=move;
    canvas.onlostpointercapture=canvas.onpointercancel=canvas.onpointerup=()=>{drag=null}
  }
  for(const a of [X,Y]){
    a.marker.onchange=()=>changeMarker(a);
    a.cut.oninput=a.op.onchange=()=>{
      a.suggestion=null;autoText='';a.modified=true;update()
    };
    a.scale.onchange=()=>{
      if(a.scale.value!=='cycif')viewScales.set(key(a),a.scale.value);
      if(!a.imported){
        const raw=a.rule?GateMath.rawCut(a.rule):NaN;
        if(a.scale.value==='cycif'){
          a.op.value='>';showCut(a,raw>0?Math.log(raw):NaN)
        }else {
          if(raw<=0&&a.scale.value==='ln'){
            a.scale.value='log1p';viewScales.set(key(a),'log1p');
            onError('A cutoff at or below zero requires the signed ln(1+x) scale.')
          }
          showCut(a,raw)
        }
        a.modified=true
      }
      a.suggestion=null;autoText='';restrict(a);initPlot();update()
    }
  }
  lock.onchange=()=>{restrict(X);update()};
  pairBox.onchange=()=>{pairTouched=pairBox.checked;update()};
  positive.onclick=()=>select(1);negative.onclick=()=>select(0);
  save.onclick=apply;remove.onclick=removeCurrent;
  el('gateRevert').onclick=revert;
  el('gate1D').onclick=()=>changeMode(false);
  el('gate2D').onclick=()=>changeMode(true);
  el('gatePrev').onclick=()=>step(-1);
  el('gateNext').onclick=()=>step(1);
  el('gateAuto').onclick=autoGate;
  rawTicks.onchange=()=>{updateUnits();draw()};
  el('gateFit').onclick=()=>{fitPlots=true;setRange();update()};
  el('gateFull').onclick=()=>{fitPlots=false;setRange();update()};
  el('gateOptions').onclick=()=>settings.showModal();
  el('gateOptionsClose').onclick=()=>{
    if(validSettings())settings.close()
  };
  // A cancelled edit must not block unrelated methods on the next Auto.
  const numericOptions=[el('gateBound'),quantile,multiplier];
  settings.oncancel=()=>{
    for(const input of numericOptions)if(!input.checkValidity())input.value=input.defaultValue
  };
  el('gateManage').onclick=onManage;el('gateWrite').onclick=onWrite;
  el('exportAll').onclick=()=>recording()?records.excel():onExport();
  document.addEventListener('keydown',e=>{
    // In the tall layout the root uses display:contents. Test a real control.
    if(!active||!state||e.defaultPrevented||e.altKey||e.ctrlKey||e.metaKey||
        document.querySelector('dialog[open]')||!X.marker.getClientRects().length||
        e.target.matches('[role="separator"]'))return;
    if(e.key==='Escape'&&dirty()&&(root.contains(e.target)||e.target===document.body)){
      e.preventDefault();e.stopImmediatePropagation();revert();return
    }
    const typing=e.target.matches('input,select,textarea,[contenteditable]');
    if(e.key==='Enter'&&!e.repeat&&(e.target===X.cut||e.target===Y.cut||!typing&&!e.target.closest('button'))){
      e.preventDefault();
      if(apply())step(1)
    }else if(!typing&&['ArrowLeft','ArrowRight'].includes(e.key)){
      e.preventDefault();step(e.key==='ArrowLeft'?-1:1)
    }
  });
  new ResizeObserver(draw).observe(root.querySelector('.ge-chart'));
  function reload(){
    if(!names.length)return;
    if(!records.batch()&&lock.disabled)lock.checked=false;
    for(const a of axes()){
      fillMarkers(a,key(a));setup(a)
    }
    resetPlot()
  }
  return {reload,configure,setSubset,hoverPoints,draw,focus,pair:showPair,setActive,axes:axisState,setReference,preview,dirty,applied:()=>!recording()&&!!state?.applied}
}
