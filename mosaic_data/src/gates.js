/* Raw values stay immutable. Each gate is computed against its numeric source
   column, independent of the display gain, camera or current row selection. */
'use strict';
const GateData=(()=>{
  const binaryColors={positive:'#54e4b7',negative:'#617494',unknown:'#988b9c'};
  const composite='@group/gates',intensity='@group/intensity';
  const defined=Number.isFinite;
  function match(cols,name){
    if(cols.includes(name))return name;
    const list=cols.filter(k=>normal(k)===normal(name));
    return list.length===1?list[0]:null
  }
  function markers(base){
    return base.numeric.filter(k=>k!==base.xi&&k!==base.yi&&!base.binary.has(k))
  }
  // Resolve concatenated names against the actual headers, not a naive 'p'
  // split. A marker such as pERK can itself start with (or contain) p.
  function pairsFor(fields,k){
    const choices=[];
    for(let i=1;i<k.length-2;i++){
      if(k[i]!=='p')continue;
      const a=k.slice(0,i),b=k.slice(i+1,-1);
      if(fields.includes(a)&&fields.includes(b)&&normal(a)!==normal(b))choices.push([a,b])
    }
    return choices
  }
  function source(t,channels=[]){
    // Supplied calls can be displayed and selected without guessing thresholds.
    const binary=new Map(), fields=t.cols.filter(k=>k!==t.key);
    for(const k of fields){
      if(!/p$/i.test(k))continue;
      const name=k.slice(0,-1);
      const marker=match(fields,name)||match(channels.map(c=>c.name),name);
      const pairs=pairsFor(fields,k);
      if(!name||Number(!!marker)+pairs.length!==1)continue;
      const values=new Map();
      let ok=true;
      for(const r of t.rows){
        let v=r[k];
        if(typeof v==='string'){
          const s=v.trim().toLowerCase();
          v=({true:1,false:0,'1':1,'0':0})[s]??(/^(na|nan|null|n\/a)?$/.test(s)?null:NaN)
        }
        if(v!==null&&v!==0&&v!==1){ok=false;break}
        values.set(r[t.key],v)
      }
      if(ok)binary.set(k,marker?{marker,values}:{pair:pairs[0],values})
    }
    return summarize({...t,binary,defs:[]})
  }
  function available(t,name,replace){
    const matches=t.cols.filter(c=>normal(c)===normal(name));
    return !matches.length||(replace===true&&matches.length===1&&t.binary.has(name))
  }
  function allowed(t,marker,replace=false){
    const name=marker+'p';
    return markers(t).includes(marker)&&!pairsFor(t.cols,name).length&&
      available(t,name,replace)&&(!t.binary.has(name)||t.binary.get(name).marker===marker)
  }
  function canPair(t,pair,replace=false){
    if(!Array.isArray(pair)||pair.length!==2||!pair.every(m=>markers(t).includes(m))||
       normal(pair[0])===normal(pair[1]))return false;
    // The stored pair references the exact output names. A normalized
    // channel link such as CD_3p is fine for viewing but unsafe for CD3pCD8p.
    if(!pair.every(m=>allowed(t,m,true)))return false;
    const name=GateMath.name({pair});
    return !match(t.cols,name.slice(0,-1))&&pairsFor(t.cols,name).length===1&&
      available(t,name,replace)&&(!t.binary.has(name)||!!t.binary.get(name).pair)
  }
  function input(t,marker){
    const output=marker+'p';
    return t.binary.get(output)?.marker===marker?output:null
  }
  // A table replacement has its own supplied columns. Never carry permission
  // to replace those columns forward from a previous table.
  function compatible(t,defs){
    const keep=new Set(defs.filter(d=>!d.pair&&allowed(t,d.marker)).map(d=>d.marker));
    return defs.filter(d=>d.pair?canPair(t,d.pair)&&d.pair.every(m=>keep.has(m)||input(t,m)):
      keep.has(d.marker)).map(({replace,...rule})=>rule)
  }
  function derive(t,defs){
    invariant(Array.isArray(defs),'Expected a list of binary gates.');
    if(!defs.length)return t;
    const used=new Set(),added=new Map(),singles=[],pairs=[];
    for(const def of defs){
      invariant(def&&typeof def==='object'&&!Array.isArray(def),'Expected a gate definition.');
      invariant(!('replace' in def)||typeof def.replace==='boolean','Invalid replace flag.');
      if('pair' in def){
        invariant(Object.keys(def).every(k=>['pair','replace'].includes(k))&&
          canPair(t,def.pair,def.replace),'Choose two different markers with an available double-gate column.')
      }else{
        const {marker,threshold,scale='raw',op}=def;
        invariant(Object.keys(def).every(k=>['marker','threshold','scale','op','replace'].includes(k)),
          'Unknown gate setting.');
        invariant(markers(t).includes(marker),'Choose a numeric source marker. Cannot gate '+marker+'.');
        invariant(defined(threshold),'Enter a finite threshold for '+marker+'.');
        invariant(GateMath.scales.includes(scale),'Unknown gate scale.');
        invariant(op===undefined||op==='>'||op==='>=','Choose > or ≥.');
        if(scale==='cycif'){
          invariant(op!=='>=','CyCIF uses strict >.');
          invariant(defined(Math.exp(threshold))&&Math.exp(threshold)>0,'CyCIF threshold is out of range.')
        }
        invariant(allowed(t,marker,def.replace),'The source table already contains '+marker+'p or its name is ambiguous. Its values are protected.')
      }
      const name=GateMath.name(def);
      invariant(!used.has(normal(name)),'Duplicate gate for '+name+'.');
      used.add(normal(name));
      const rule=def.pair?{...def,pair:[...def.pair]}:{...def};
      added.set(name,rule);
      if(!rule.pair)singles.push([name,rule,GateMath.rawCut(rule),rule.scale==='cycif'||rule.op==='>'])
    }
    // Resolve dependencies after parsing every rule, regardless of input order.
    const binary=new Map([...t.binary,...added]),lookup={binary,key:t.key};
    for(const [name,rule] of added){
      if(!rule.pair)continue;
      const [a,b]=rule.pair.map(m=>input(lookup,m));
      invariant(a&&b,'Define both single gates before calculating '+name+'.');
      pairs.push([name,a,b])
    }
    const rows=[],index=new Map();
    for(const r of t.rows){
      const row=Object.create(r);
      for(const [name,rule,cut,strict] of singles){
        const v=r[rule.marker];
        row[name]=defined(v)?Number(strict?v>cut:v>=cut):null
      }
      for(const [name,a,b] of pairs){
        const x=status(lookup,a,row),y=status(lookup,b,row);
        row[name]=x==null||y==null?null:x*y
      }
      rows.push(row);index.set(row[t.key],row)
    }
    // Match direct CSV updates: keep replacements in place and append new
    // gate columns in definition order, independent of evaluation order.
    const cols=[...new Set([...t.cols,...added.keys()])];
    const ranges=new Map(t.ranges);
    for(const k of added.keys())ranges.set(k,[0,1]);
    return summarize({...t,cols,rows,index,binary,ranges,numeric:cols.filter(k=>ranges.has(k)),defs:[...added.values()]})
  }
  function status(t,k,r){
    if(!r)return null;
    const gate=t.binary.get(k);
    return gate?.values?gate.values.get(r[t.key]):r[k]
  }
  function stats(t,k){
    const info={positive:0,negative:0,missing:0};
    for(const row of t.rows){
      const val=status(t,k,row);
      info[val===1?'positive':val===0?'negative':'missing']++
    }
    return info
  }
  function summarize(t){
    t.gateCounts=Object.fromEntries([...t.binary.keys()].map(k=>[k,stats(t,k)]));
    return t
  }
  function select(t,text){
    const name=text.replace(/=[01]$/,''),which=text.endsWith('=0')?0:1;
    invariant(t.binary.has(name),'Unknown binary gate '+name+'.');
    return t.rows.filter(row=>status(t,name,row)===which).map(row=>row[t.key])
  }
  function linked(t,channels,order=[]){
    const data=t.cols.filter(k=>k!==t.key),links=[],cols=[],unmatched=[];
    for(const i of new Set([...order,...channels.map((_,i)=>i)])){
      const ch=channels[i];if(!ch?.on)continue;
      const value=match(data,ch.name);
      const gate=match([...t.binary.keys()],(value||ch.name)+'p');
      if(!value&&!gate){unmatched.push(ch.name);continue}
      const keys=[value,gate].filter(Boolean);
      links.push({ch,value,gate});cols.push(...keys)
    }
    const active=new Set(links.map(l=>l.value));
    for(const [name,def] of t.binary){
      if(def.pair&&def.pair.every(m=>active.has(m)))cols.push(name)
    }
    return {links,unmatched,cols:[...new Set(cols)]}
  }
  function palette(t,key,links){
    if(t.cols.includes(key)&&!t.binary.has(key))return paletteFor(t,key);
    const categories=new Map(),cache=new Map(),unknown=binaryColors.unknown,negative=binaryColors.negative;
    let bytes;
    if(t.binary.has(key)){
      const positive=links.find(x=>x.gate===key)?.ch.color||binaryColors.positive;
      categories.set('1 · Positive',positive);categories.set('0 · Negative',negative);
      bytes=id=>{
        const v=status(t,key,t.index.get(id));
        const c=v===1?positive:v===0?negative:unknown;
        if(!cache.has(c))cache.set(c,rgb(c));
        return cache.get(c)
      }
    }else if(key===composite||key===intensity){
      const binary=key===composite;
      const layers=[];
      for(const {value,gate,ch} of links){
        const k=binary?gate:value;
        if(!k||layers.some(l=>l.k===k)||(!binary&&!t.ranges.has(k)))continue;
        categories.set(k,ch.color);
        const [lo,hi]=t.ranges.get(k)||[0,1];
        layers.push({k,c:rgb(ch.color),lo,hi})
      }
      const none=rgb(negative),na=rgb(unknown);
      if(binary&&layers.length)categories.set('All negative',negative);
      if(!layers.length)categories.set('No active gates',unknown);
      bytes=id=>{
        if(cache.has(id))return cache.get(id);
        const row=t.index.get(id);if(!row)return na;
        let known=0,sum=0,r=0,g=0,b=0;
        for(const {k,c,lo,hi} of layers){
          const v=binary?status(t,k,row):row[k];
          if(!defined(v))continue;
          const a=binary?v:(hi===lo?0.5:clamp((v-lo)/(hi-lo),0,1));
          r+=c[0]*a;g+=c[1]*a;b+=c[2]*a;known++;sum+=a
        }
        const out=!known?na:binary&&!sum?(known===layers.length?none:na):
          [r,g,b].map(a=>Math.min(255,Math.round(a)));
        cache.set(id,out);return out
      }
    }else return paletteFor(t,key);
    if(t.binary.has(key)||(key===composite&&categories.size>1))categories.set('Missing',unknown);
    return {scale:null,categories,bytes,color:id=>'rgb('+bytes(id).join(',')+')'}
  }
  return {source,derive,allowed,canPair,compatible,markers,select,stats,status,linked,palette,binaryColors,composite,intensity}
})();
