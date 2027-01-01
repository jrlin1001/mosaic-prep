'use strict';
// Keep populations as cell IDs. A selection can be captured once, then used as a
// stable parent population while the user visits other rows in the linked views.
function createCompare({el,get,onSelect,onAnnotate,toast}){
  const panel=el('comparePanel');
  panel.innerHTML=`
    <div id="cmpTools">
      <label>Group by <select id="cmpGroup"></select></label>
      <button id="cmpAnnotate">Annotate</button>
      <label>Within <select id="cmpScope"></select></label>
      <button id="cmpCapture" title="Use the current cell selection as a fixed subset">Use selection</button>
      <label>Show <select id="cmpMeasure"></select></label>
      <button id="cmpSummaryCsv" title="Export the heatmap and current A vs B statistics">Summary CSV</button>
    </div>
    <div id="cmpBody">
      <div class="cmp-block">
        <div class="cmp-heading"><strong id="cmpTitle"></strong><span id="cmpSize"></span>
          <span class="push"></span>Low<i class="cmp-scale"></i>High</div>
        <div id="cmpMatrix" aria-label="Population heatmap"></div>
        <div id="cmpHint"></div>
      </div>
      <div class="cmp-block">
        <div class="cmp-heading">
          <label>Reference <select id="cmpReference"></select></label>
          <button id="cmpPin" title="Keep the current row as B while browsing other populations">Pin A as B</button>
          <span class="push"></span><button id="cmpFit" aria-pressed="true" title="Fit both populations or use the entire slide range">Fit</button>
        </div>
        <div id="cmpLegend"><button id="cmpA" title="Select population A"></button><button id="cmpB" title="Select reference cells"></button><span id="cmpShared"></span></div>
        <div id="cmpCharts">
          <div id="cmpDistribution"><div class="cmp-heading"><strong id="cmpMarker"></strong><span id="cmpUnits"></span></div>
            <div id="cmpPlot"><canvas id="cmpHist" role="img"></canvas></div>
            <div id="cmpValues"></div>
          </div>
          <div id="cmpRankBlock"><div class="cmp-heading" title="Kolmogorov–Smirnov distance. A larger gap between the two distributions ranks higher."><strong>Marker rank</strong>KS D</div><div id="cmpRank"></div></div>
        </div>
      </div>
    </div>`;
  const group=el('cmpGroup'),scope=el('cmpScope'),measure=el('cmpMeasure'),ref=el('cmpReference'),
        matrix=el('cmpMatrix'),rank=el('cmpRank'),canvas=el('cmpHist');
  const count=n=>n.toLocaleString('en-US');
  const label=(id,s)=>{el(id).textContent=s;el(id).title=s};
  const number=new Intl.NumberFormat('en-US',{maximumSignificantDigits:4});
  function display(v,k){
    if(v==null)return '—';
    return table.binary.has(k)?v.toFixed(1)+'%':number.format(v)
  }
  function button(text,title,action){
    const b=document.createElement('button');
    b.textContent=text;b.title=title;b.setAttribute('aria-label',title);b.onclick=action;
    return b
  }
  function options(field,choices,wanted=field.value){
    field.replaceChildren(...choices.map(([key,name])=>new Option(name,key)));
    if(choices.some(([key])=>key===wanted))field.value=wanted
  }
  let table,rows,categories,groups=[],universe=[],sets,markers=[],stats=[],ranked=[];
  let active='',marker='',pin=null,snapshot=null,fit=true,A,B;
  const source=()=>group.value.startsWith('field:')?group.value.slice(6):null;

  function fields(t){
    const coords=Object.values(Embedding.pairs(t.numeric)).flat();
    const names=[];
    for(const key of t.cols){
      if([t.key,t.xi,t.yi,...coords].includes(key)||t.binary.has(key))continue;
      const numeric=t.numeric.includes(key),known=/cluster|phenotype|celltype|annotation|leiden|louvain|kmeans|class|population/.test(normal(key));
      const unique=new Set();
      for(const row of t.rows){
        const value=row[key];
        if(value==null||value==='')continue;
        if(numeric&&!known&&!Number.isInteger(value)){unique.clear();break}
        unique.add(String(value).trim());
        if(unique.size>256)break
      }
      if(unique.size&&unique.size<=256)names.push({key,known})
    }
    return names.sort((a,b)=>+b.known-+a.known)
  }
  function controls(data,preferred){
    const {annotation,rois,axes}=data;
    const gates=[...table.binary.keys()],choices=[];
    for(const {key} of categories)choices.push(['field:'+key,key]);
    if(rois.length)choices.push(['rois','Checked ROIs']);
    for(const key of gates)choices.push(['gate:'+key,key+' ±']);
    choices.push(['selection','Selection vs rest']);
    const fallback=annotation?'field:'+annotation.column:categories.length?'field:'+categories[0].key:choices[0][0];
    options(group,choices,preferred||group.value||fallback);
    el('cmpAnnotate').disabled=!source();
    el('cmpAnnotate').title=source()?'Label the clusters in '+source():'Group by a cluster field first. Use Add data to join labels.';
    const filters=[['all','All in scope']];
    if(snapshot)filters.push(['captured','Selection · '+count(snapshot.size)]);
    for(const key of gates)filters.push(['+'+key,key+' +'],['-'+key,key+' −']);
    const singles=gates.filter(k=>!table.binary.get(k).pair);
    const pair=axes.two?[axes.x+'p',axes.y+'p']:singles.length===2?singles:[];
    if(pair.length===2&&pair.every(k=>table.binary.has(k)))
      filters.push(['pair:'+JSON.stringify(pair),pair.join(' + ')+' +']);
    options(scope,filters);
    const numeric=GateData.markers(table).filter(k=>k!==table.key&&k!==source());
    const main=numeric.filter(k=>!categories.some(c=>c.known&&c.key===k)&&
      !/^(dna|dapi|hoechst|area|perimeter|eccentricity|solidity|majoraxis|minoraxis|x?umap|x?tsne|centroid|cluster|leiden|louvain)/.test(normal(k)));
    sets=new Map();
    if(main.length)sets.set('markers',main);
    if(gates.length)sets.set('gates',gates);
    if(numeric.length)sets.set('numeric',numeric);
    const titles={markers:'Markers',gates:'Gate %',numeric:'All numeric'};
    options(measure,[...sets.keys()].map(k=>[k,titles[k]]));
    measure.disabled=sets.size<2
  }
  function populate(data){
    let subset=rows,filter=scope.value;
    if(filter==='captured')subset=rows.filter(r=>snapshot.has(r[table.key]));
    else if(filter.startsWith('pair:')){
      const keys=JSON.parse(filter.slice(5));
      subset=rows.filter(r=>keys.every(k=>GateData.status(table,k,r)===1))
    }else if(filter!=='all'){
      const key=filter.slice(1),target=+(filter[0]==='+');
      subset=rows.filter(r=>GateData.status(table,key,r)===target)
    }
    universe=subset.map(r=>r[table.key]);
    const column=source();
    if(group.value==='rois'){
      const ids=new Set(universe);
      groups=data.rois.filter(g=>data.checked.includes(g.key)).map(g=>({...g,ids:g.ids.filter(id=>ids.has(id))}))
    }else if(column){
      const buckets=new Map();
      for(const r of subset){
        const name=String(r[column]??'').trim(),key=name?'v:'+name:'missing';
        if(!buckets.has(key))buckets.set(key,{key,name:name||'(missing)',ids:[]});
        buckets.get(key).ids.push(r[table.key])
      }
      groups=[...buckets.values()].sort((a,b)=>a.name.localeCompare(b.name,undefined,{numeric:true}))
    }else{
      const selection=group.value==='selection',key=group.value.slice(5);
      groups=selection?[{key:'in',name:'Selection',ids:[]},{key:'out',name:'Remaining',ids:[]}]:
        [{key:'pos',name:key+' +',ids:[]},{key:'neg',name:key+' −',ids:[]},{key:'na',name:'No call',ids:[]}];
      for(const row of subset){
        const id=row[table.key],v=selection?+snapshot.has(id):GateData.status(table,key,row);
        groups[v==null?2:1-v].ids.push(id)
      }
      if(!selection&&!groups[2].ids.length)groups.pop()
    }
    A=groups.find(g=>g.key===active)||groups.find(g=>g.ids.length)||groups[0];
    active=A?.key||''
  }
  function drawMatrix(){
    markers=sets.get(measure.value)||[];
    const binary=measure.value==='gates';
    label('cmpTitle',binary?'Positive calls':'Median by marker');
    label('cmpSize',count(universe.length)+' in scope');
    const hint=!groups.length&&group.value==='rois'?'Check regions in the ROI manager.':
      !universe.length?'No cells in this scope. Change Within or switch to All cells.':
      group.value==='selection'?'Use selection to refresh the groups, draw ROIs or add cluster labels.':
      !markers.length?'No measurements available.':
      binary?'Each cell shows the percent positive among known calls.':
        'Color scales per marker. Click a value to select its cells and distribution.';
    label('cmpHint',hint);
    const head=document.createElement('div');head.className='cmp-head';
    head.append(button('Population · n','Population and cell count',null));
    head.firstChild.disabled=true;
    for(const key of markers){
      const b=button(key,'Show '+key,()=>chooseMarker(key));b.dataset.marker=key;head.append(b)
    }
    matrix.style.setProperty('--columns',markers.length||1);
    const nodes=[head];
    stats=groups.map(g=>markers.map(k=>CompareStats.summary(table,g.ids,k)));
    const ranges=markers.map((k,j)=>{
      const values=stats.map(s=>s[j].value).filter(Number.isFinite);
      return binary?[0,100]:[Math.min(...values),Math.max(...values)]
    });
    groups.forEach((g,i)=>{
      const row=document.createElement('div');row.className='cmp-row';row.dataset.key=g.key;
      const name=button('',g.name+' · '+count(g.ids.length)+' cells',()=>chooseRow(g));
      const text=document.createElement('span');text.textContent=g.name;
      name.append(text,count(g.ids.length));name.disabled=!g.ids.length;
      if(g.color)name.style.borderLeft='3px solid '+g.color;
      row.append(name);
      markers.forEach((k,j)=>{
        const {value,n}=stats[i][j],[min,max]=ranges[j],s=display(value,k);
        const cell=button(s,g.name+' · '+k+' · '+s+' · '+count(n)+' measured',()=>chooseRow(g,k));
        cell.disabled=!g.ids.length;cell.dataset.marker=k;
        if(value!=null){
          const f=max===min ? .5 : (value-min)/(max-min);
          cell.style.setProperty('--heat',Math.round(f*100)+'%');
          cell.className='cmp-cell'+(f>.46?' light':'')
        }
        row.append(cell)
      });
      nodes.push(row)
    });
    matrix.replaceChildren(...nodes)
  }
  function drawChart(){
    if(panel.hidden)return;
    if(!marker||!A){canvas.width=1;canvas.setAttribute('aria-label','No measurements');return}
    CompareStats.draw(canvas,table,A.ids,B.ids,marker,fit)
  }
  function chooseMarker(key,reveal=false){
    marker=key||'';
    const item=ranked.find(s=>s.key===marker);
    for(const b of panel.querySelectorAll('button[data-marker]')){
      const current=b.dataset.marker===marker;
      b.classList.toggle('current',current);
      b.setAttribute('aria-pressed',current&&(!b.closest('.cmp-row')||b.parentElement.classList.contains('a')))
    }
    if(reveal){
      const cell=matrix.querySelector('.cmp-head .current');
      if(cell){
        const x=cell.getBoundingClientRect().left-matrix.getBoundingClientRect().left;
        const frozen=matrix.querySelector('button').offsetWidth;
        matrix.scrollLeft+=Math.min(0,x-frozen-5)+Math.max(0,x+cell.offsetWidth+4-matrix.clientWidth)
      }
    }
    label('cmpMarker',marker||'No measurements');
    const binary=table.binary.has(marker);
    label('cmpUnits',marker?(binary?'Gate call':'ln(1+|x|) · signed'):'');
    el('cmpFit').disabled=binary||!marker;
    label('cmpValues',item?(binary?'Positive':'Median')+'  '+display(item.medianA,marker)+' vs '+display(item.medianB,marker)+
      '  ·  n '+count(item.nA)+' / '+count(item.nB):'Choose a population.');
    drawChart()
  }
  function contrast(reference=ref.value){
    const choices=[['rest','Rest of scope'],...groups.filter(g=>g!==A).map(g=>[g.key,g.name])];
    if(pin)choices.unshift(['pinned','Pinned · '+pin.name]);
    if(!reference&&group.value==='rois')reference=groups.find(g=>g!==A&&g.ids.length)?.key;
    options(ref,choices,reference||'rest');
    if(ref.value==='pinned'){
      const kept=new Set(pin.ids);B={...pin,ids:universe.filter(id=>kept.has(id))}
    }else{
      const specific=groups.find(g=>g.key===ref.value);
      if(specific)B=specific;
      else{
        const left=new Set(A?.ids);
        B={name:'Rest of scope',ids:universe.filter(id=>!left.has(id))}
      }
    }
    const right=new Set(B.ids),overlap=A?.ids.filter(id=>right.has(id)).length;
    label('cmpShared',overlap?count(overlap)+' shared':'');
    for(const [code,g] of [['A',A],['B',B]]){
      const id='cmp'+code;
      label(id,code+'  '+(g?g.name+' · '+count(g.ids.length):'—'));
      el(id).disabled=!g?.ids.length
    }
    el('cmpPin').disabled=!pin&&!A?.ids.length;
    el('cmpPin').textContent=pin?'Unpin':'Pin A as B';
    el('cmpPin').title=pin?'Remove the pinned reference':'Keep these IDs as a reference within the active scope';
    for(const [i,row] of matrix.querySelectorAll('.cmp-row').entries()){
      row.classList.toggle('a',groups[i]===A);row.classList.toggle('b',groups[i]===B);
      row.firstChild.setAttribute('aria-pressed',groups[i]===A)
    }
    ranked=A?CompareStats.compare(table,A.ids,B.ids,markers):[];
    rank.replaceChildren();
    if(!A?.ids.length||!B.ids.length)rank.textContent='Choose two nonempty groups to rank markers.';
    else for(const {key,d} of ranked){
      const b=button('',key+' · KS D '+(d==null?'unavailable':d.toFixed(4)),()=>chooseMarker(key,true));
      b.dataset.marker=key;
      const span=document.createElement('span');span.textContent=key;
      b.append(span,d==null?'—':d.toFixed(3));b.style.setProperty('--d',(d||0)*100+'%');rank.append(b)
    }
    el('cmpSummaryCsv').disabled=!markers.length||!A;
    chooseMarker(markers.includes(marker)?marker:ranked[0]?.key)
  }
  function chooseRow(g,key){
    const next=ref.value===g.key?A.key:ref.value;
    if(key)marker=key;
    active=g.key;A=g;contrast(next);onSelect(g.ids)
  }
  function refresh(force=false,preferred){
    if(panel.hidden)return;
    const data=get(),changed=table!==data.table;
    if(!force&&!changed&&rows===data.rows)return;
    table=data.table;rows=data.rows;
    if(changed)categories=fields(table);
    controls(data,preferred);
    if(group.value==='selection'&&!snapshot)snapshot=new Set(data.selected);
    populate(data);drawMatrix();contrast()
  }
  function reset(){
    table=rows=categories=snapshot=pin=A=B=null;
    groups=[];ranked=[];universe=[];stats=[];sets=null;marker=active='';fit=true;
    el('cmpFit').textContent='Fit';el('cmpFit').setAttribute('aria-pressed',true);
    for(const node of [matrix,rank,group,scope,ref,measure])node.replaceChildren()
  }
  function regroup(value){
    active='';ref.value=pin?'pinned':'';refresh(true,value)
  }
  function open(rois){
    if(rois){pin=null;scope.value='all';regroup('rois')}
    else refresh(true)
  }
  group.onchange=()=>{
    if(group.value==='selection'){
      snapshot=new Set(get().selected);
      if(scope.value==='captured')scope.value='all'
    }
    regroup(group.value)
  };
  scope.onchange=()=>refresh(true);
  el('cmpCapture').onclick=()=>{
    const {selected}=get();
    if(!selected.size)return toast('Select cells in tissue, UMAP, a gate or a region first.');
    snapshot=new Set(selected);
    if(group.value==='selection')scope.value='all';
    else{
      if(!scope.querySelector('[value=captured]'))scope.add(new Option('Selection','captured'));
      scope.value='captured'
    }
    active='';refresh(true)
  };
  el('cmpAnnotate').onclick=()=>onAnnotate(source());
  measure.onchange=()=>{marker='';drawMatrix();contrast()};
  ref.onchange=()=>contrast();
  el('cmpPin').onclick=()=>{
    if(pin){pin=null;contrast('rest');return}
    pin={name:A.name,ids:A.ids.slice()};
    A=groups.find(g=>g!==A&&g.ids.length)||A;active=A.key;contrast('pinned')
  };
  el('cmpA').onclick=()=>onSelect(A.ids);
  el('cmpB').onclick=()=>onSelect(B.ids);
  el('cmpFit').onclick=()=>{
    fit=!fit;el('cmpFit').textContent=fit?'Fit':'Full';el('cmpFit').setAttribute('aria-pressed',fit);drawChart()
  };
  el('cmpSummaryCsv').onclick=()=>{
    const lines=[['GroupBy','Within','ScopeN','Population','Cells','Marker','Statistic','Value','Measured','A','B','A_value','B_value','A_n','B_n','KS_D','Shared']];
    const shared=new Set(B.ids),overlap=A.ids.filter(id=>shared.has(id)).length;
    const byKey=new Map(ranked.map(s=>[s.key,s]));
    groups.forEach((g,i)=>markers.forEach((k,j)=>{
      const {value,n}=stats[i][j],s=byKey.get(k);
      lines.push([group.selectedOptions[0].text,scope.selectedOptions[0].text,universe.length,g.name,g.ids.length,k,
        table.binary.has(k)?'percent positive':'median',value,n,...(g===A?[A.name,B.name,s.medianA,s.medianB,s.nA,s.nB,s.d,overlap]:Array(8).fill(''))])
    }));
    const quote=v=>{
      let s=String(v??'');
      if(typeof v==='string'&&/^\s*[=+@-]/.test(s))s="'"+s;
      return '"'+s.replaceAll('"','""')+'"'
    };
    const a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob([lines.map(line=>line.map(quote).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}));
    a.download='Mosaic-Data-comparison.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),10000)
  };
  new ResizeObserver(drawChart).observe(canvas);
  return {open,refresh,reset,source,setGroup:key=>regroup(key?'field:'+key:'')}
}
