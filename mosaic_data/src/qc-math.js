/* QC operates on one slide's original measurements. Zoom, gate thresholds,
   channel visibility and the current row selection never change the baseline. */
'use strict';
const QcMath=(()=>{
  const positive=x=>Number.isFinite(x)&&x>0;
  const types=['area','dna','cycle'];
  const byRule=()=>({area:new Set(),dna:new Set(),cycle:new Set(),roi:new Set()});

  function columns(table){
    const numeric=table.numeric.filter(k=>k!==table.key&&k!==table.xi&&k!==table.yi&&!table.binary?.has(k));
    const dna=numeric.filter(k=>/^(?:dna|dapi|hoechst)(?:cycle|cyc|round)?\d*$/.test(normal(k)))
      .sort((a,b)=>normal(a).localeCompare(normal(b),'en',{numeric:true}));
    const areas=['area','cellarea','areacell','areashapearea','nucleusarea','nucleararea'];
    const area=numeric.filter(k=>areas.includes(normal(k)))
      .sort((a,b)=>areas.indexOf(normal(a))-areas.indexOf(normal(b)));
    return {numeric,dna,area}
  }

  function targets(numeric,rule){
    if(!numeric.includes(rule.reference)||!Array.isArray(rule.targets))return [];
    return [...new Set(rule.targets)].filter(k=>k!==rule.reference&&numeric.includes(k))
  }

  function median(sorted){
    const n=sorted.length,i=n>>1;
    return n%2?sorted[i]:(sorted[i-1]+sorted[i])/2
  }

  // Equal ratios stay tied across different intensity levels. Extreme positive
  // signals may overflow or underflow during division, so fall back to ln(a)−ln(b).
  function ratio(a,b){
    const value=a/b;
    return positive(value)?Math.log(value):Math.log(a)-Math.log(b)
  }
  function suggest(kind,values){
    const area=kind==='area',cycle=kind==='cycle';
    if(!values.length)return {lo:area?0:-1,hi:1};
    const sorted=area?values.map(Math.log).sort():values;
    const center=cycle?0:median(sorted);
    const deviations=sorted.map(x=>Math.abs(x-center)).sort();
    // For very small samples avoid automatically cutting off usable tails.
    const width=values.length<20?deviations.at(-1):3.5*1.4826*median(deviations);
    const half=width||Math.log(1.25);
    if(area){
      const lo=Math.floor(Math.exp(center-half)),hi=Math.ceil(Math.exp(center+half));
      return {lo,hi:Math.min(hi,Number.MAX_VALUE)}
    }
    return {lo:Math.floor((center-half)*1e4)/1e4,hi:Math.ceil((center+half)*1e4)/1e4}
  }

  // Changes to the two cutoffs must not keep sorting the same measurements.
  // Rows are immutable. Attachments and dataset changes supply new arrays.
  const cache=new WeakMap();
  function distribution(table,kind,rule){
    invariant(types.includes(kind),'Unknown QC rule.');
    const rows=table.rows,{numeric}=columns(table);
    const cycle=kind==='cycle',pairs=cycle?targets(numeric,rule):[];
    const key=cycle?JSON.stringify([rule.reference,...pairs]):numeric.includes(rule.column)?rule.column:'';
    if(!cache.has(rows))cache.set(rows,{});
    const entry=cache.get(rows);
    if(entry[kind]?.key===key)return entry[kind].result;
    const centers=new Map(),invalid=new Uint8Array(rows.length);
    const data=new Float64Array(rows.length*(cycle?pairs.length:1));
    let n=0;
    if(cycle){
      for(const target of pairs){
        const start=n;
        for(let i=0;i<rows.length;i++){
          const a=rows[i][rule.reference],b=rows[i][target];
          if(positive(a)&&positive(b))data[n++]=ratio(a,b);
          else invalid[i]=1
        }
        if(n===start)continue;
        const center=median(data.subarray(start,n).sort());
        centers.set(target,center);
        for(let j=start;j<n;j++)data[j]-=center
      }
    }else if(key){
      for(let i=0;i<rows.length;i++){
        const v=rows[i][key];
        if(positive(v))data[n++]=kind==='area'?v:Math.log(v);
        else invalid[i]=1
      }
    }
    const values=data.subarray(0,n).sort();
    const result={values,centers,missing:invalid.reduce((a,b)=>a+b,0),...suggest(kind,values)};
    entry[kind]={key,result};
    return result
  }

  function defaults(table){
    const {area,dna}=columns(table);
    const config={
      area:{enabled:false,column:area[0]||''},
      dna:{enabled:false,column:dna[0]||''},
      cycle:{enabled:false,reference:dna[0]||'',targets:dna.slice(1)},
      roi:{enabled:true}
    };
    for(const kind of types){
      const rule=config[kind],{lo,hi}=distribution(table,kind,rule);
      Object.assign(rule,{lo,hi})
    }
    return config
  }

  function evaluate(table,config,rois=[]){
    const {numeric}=columns(table),{area,dna,cycle={}}=config;
    const targetsUsed=targets(numeric,cycle);
    const enabled={
      area:!!area?.enabled&&numeric.includes(area.column),
      dna:!!dna?.enabled&&numeric.includes(dna.column),
      cycle:!!cycle.enabled&&targetsUsed.length>0,
      roi:false
    };
    for(const kind of types)if(enabled[kind]){
      const {lo,hi}=config[kind];
      invariant(Number.isFinite(lo)&&Number.isFinite(hi)&&lo<=hi,
        'Enter an ordered lower and upper limit for '+kind+' QC.')
    }
    const centers=enabled.cycle?distribution(table,'cycle',cycle).centers:new Map();
    const included=new Set(),excluded=new Map();
    let restrict=false;
    if(table.xy&&config.roi?.enabled!==false)for(const r of rois){
      if(r.type&&!['box','ellipse','polygon'].includes(r.type))continue;
      if(r.qcRole==='include'){
        enabled.roi=restrict=true;
        for(const id of r.ids)included.add(id)
      }else if(r.qcRole==='exclude'){
        enabled.roi=true;
        for(const id of r.ids)excluded.set(id,r.name)
      }
    }
    const pass=new Set(),fail=new Set(),review=new Set(),flagged=new Set();
    const status=new Map(),reasons=new Map(),flags=byRule(),missing=byRule();
    const active=Object.values(enabled).some(Boolean);
    const invalid=(key,x)=>key+(!Number.isFinite(x)?' missing':x===0?' zero':' negative');
    const checks=['area','dna'].filter(kind=>enabled[kind]);
    for(const row of table.rows){
      const id=row[table.key];
      let hard=false,note='';
      function flag(kind,message,unknown=false){
        flags[kind].add(id);
        if(unknown)missing[kind].add(id);
        else hard=true;
        note+=(note?' · ':'')+message
      }
      if(enabled.roi){
        if(!Number.isFinite(row[table.xi])||!Number.isFinite(row[table.yi]))flag('roi','Centroid missing',true);
        else if(excluded.has(id))flag('roi','Excluded ROI: '+excluded.get(id));
        else if(restrict&&!included.has(id))flag('roi','Outside included ROIs')
      }
      for(const kind of checks){
        const {column,lo,hi}=config[kind],v=row[column];
        if(!positive(v)){flag(kind,invalid(column,v),true);continue}
        const x=kind==='area'?v:Math.log(v);
        if(x<lo||x>hi)flag(kind,column+(x<lo?' low':' high'))
      }
      if(enabled.cycle){
        const ref=row[cycle.reference];
        if(!positive(ref))flag('cycle',invalid(cycle.reference,ref),true);
        for(const target of targetsUsed){
          const value=row[target];
          if(!positive(value)){flag('cycle',invalid(target,value),true);continue}
          if(!positive(ref))continue;
          const x=ratio(ref,value)-centers.get(target);
          if(x<cycle.lo||x>cycle.hi)flag('cycle',cycle.reference+'/'+target+(x<cycle.lo?' low':' high'))
        }
      }
      // Count one cell once even when several channels / rules are flagged.
      // Keep every reason, including missing values on a definite failure.
      if(note){
        flagged.add(id);reasons.set(id,note);
        (hard?fail:review).add(id);
        status.set(id,hard?'fail':'review')
      }else{pass.add(id);status.set(id,'pass')}
    }
    const counts=Object.fromEntries(Object.entries(flags).map(([name,ids])=>[name,ids.size]));
    return {active,enabled,pass,fail,review,flagged,status,reasons,flags,missing,counts,centers}
  }

  return {columns,distribution,defaults,evaluate}
})();
