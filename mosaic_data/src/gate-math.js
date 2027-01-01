/* Gate thresholds are raw intensities, except CycIF_setgate's natural-log
   threshold. Display transforms never change the underlying data or calls. */
'use strict';
const GateMath=(()=>{
  const finite=Number.isFinite;
  const scales=['raw','ln','log10','asinh','cycif'];
  // Older gate files use "log10" for positive-only axes. Their cutoffs
  // are raw, so we can display them in ln without rewriting the rules.
  const displayScale=scale=>scale==='log10'?'ln':scale;
  const offset=dim=>dim===2?5:3;
  const name=d=>d.pair?d.pair.map(m=>m+'p').join(''):d.marker+'p';
  function transform(v,scale='raw',dim=1){
    if(!finite(v))return NaN;
    switch(displayScale(scale)){
      case 'raw':return v;
      case 'ln':return v>0?Math.log(v):NaN;
      case 'log1p':return Math.sign(v)*Math.log1p(Math.abs(v));
      case 'asinh':return Math.asinh(v);
      case 'cycif':return v>-offset(dim)?Math.log(v+offset(dim)):NaN;
      default:return NaN
    }
  }
  function inverse(x,scale='raw',dim=1){
    if(!finite(x))return NaN;
    switch(displayScale(scale)){
      case 'raw':return x;
      case 'ln':return Math.exp(x);
      case 'log1p':return Math.sign(x)*Math.expm1(Math.abs(x));
      case 'asinh':return Math.sinh(x);
      case 'cycif':return Math.exp(x)-offset(dim);
      default:return NaN
    }
  }
  function rawCut(d){return d.scale==='cycif'?Math.exp(d.threshold):d.threshold}
  // The public v1 model keeps raw thresholds (except CyCIF). The editor,
  // gate manager and wide gate table show natural logarithms.
  function cutoffUnits(scale,raw){
    return scale==='log1p'||raw<=0?'log1p':'ln'
  }
  function logCut(d,units=cutoffUnits(d.scale,rawCut(d))){
    return d.scale==='cycif'?d.threshold:transform(d.threshold,units)
  }
  function fromLogCut(value,units='ln'){
    const raw=inverse(value,units);
    if(!finite(raw)||units==='ln'&&raw<=0)return NaN;
    // exp(ln(1500)) can be one ULP off. Prefer a simple decimal only
    // if it maps back to the very same log coordinate (exact ties matter).
    const decimal=+raw.toPrecision(15);
    return transform(decimal,units)===value?decimal:raw
  }
  function displayCut(d,dim=1){return transform(rawCut(d),d.scale,dim)}
  function fromDisplay(x,scale='raw',dim=1){
    const raw=inverse(x,scale,dim);
    return scale==='cycif'?Math.log(Math.max(Number.EPSILON,raw)):raw
  }

  // All coordinates here are already transformed. Only fit a sparse tail
  // when it takes over 35% of the axis and contains under 0.5% of values.
  // Keep the original array intact for counts, Auto and full-range review.
  function fitRange(values,lo,hi){
    const span=hi-lo;
    if(!(span>0&&finite(span)))return null;
    let n=0,left=0,right=0;
    for(const v of values){
      if(!finite(v))continue;
      n++;
      if(v<=lo+.35*span)left++;
      if(v>=hi-.35*span)right++
    }
    const k=Math.ceil(n*.005)-1;
    if(k<1||left>k&&right>k)return null;
    const sorted=new Float64Array(n);
    let i=0;
    for(const v of values)if(finite(v))sorted[i++]=v;
    sorted.sort();
    const start=left<=k?sorted[k]:lo,end=right<=k?sorted[n-1-k]:hi;
    if(!(end>start))return null;
    const pad=.08*(end-start);
    lo=Math.max(lo,start-pad);hi=Math.min(hi,end+pad);
    let count=0;
    for(const v of sorted)if(v<lo||v>hi)count++;
    return count?{lo,hi,count}:null
  }

  // lo and hi are display coordinates. Use short numbers in measurement
  // units for ticks. Place each label at its exact transformed coordinate.
  function ticks(lo,hi,scale='raw',count=5,dim=1){
    if(!finite(lo)||!finite(hi)||hi<lo||!finite(count))return [];
    const span=hi-lo,raw=f=>inverse(lo+f*span,scale,dim);
    if(!span)return finite(raw(0))?[{f:.5,label:String(+raw(0).toPrecision(6))}]:[];
    const steps=Math.min(31,Math.max(1,Math.round(count)-1)),out=[];
    const zero=(transform(0,scale,dim)-lo)/span;
    for(let i=0;i<=steps;i++){
      const at=i/steps,goal=raw(at);
      const low=raw(Math.max(0,at-.22/steps)),high=raw(Math.min(1,at+.22/steps));
      if(!finite(goal)||!finite(high-low))continue;
      let value=goal;
      if(zero>=0&&zero<=1&&i===Math.round(zero*steps))value=0;
      else {
        // Round raw tick labels to decimal multiples regardless of the
        // plotted scale. The windows leave space between labels.
        const unit=10**Math.floor(Math.log10(high-low));
        for(const step of [10*unit,5*unit,2*unit,unit]){
          if(!(step>0&&finite(step)))continue;
          const a=Math.ceil(low/step-1e-12),b=Math.floor(high/step+1e-12);
          if(a>b)continue;
          value=step*Math.max(a,Math.min(b,Math.round(goal/step)));break
        }
      }
      const f=(transform(value,scale,dim)-lo)/span;
      if(!finite(f))continue;
      const label=String(+value.toPrecision(6));
      if(label!==out.at(-1)?.label)out.push({f:Math.max(0,Math.min(1,f)),label})
    }
    return out
  }
  function call(v,d){
    if(!finite(v)||!finite(d.threshold))return null;
    const cut=rawCut(d);
    if(!finite(cut))return null;
    return Number(d.scale==='cycif'||d.op==='>'?v>cut:v>=cut)
  }

  // A stable sample makes the same table yield the same suggestion. The
  // sample and optional zero filter only affect estimation, never classification.
  const limit=50000;
  // Match prod(values)>0 without overflow or underflow on long panels.
  function positiveProduct(row,columns){
    let positive=true;
    for(const k of columns){
      if(!finite(row[k])||row[k]===0)return false;
      if(row[k]<0)positive=!positive
    }
    return positive
  }
  function sample(table,marker,removeZero=false,reference=null){
    const samples=[];
    let columns=[];
    if(removeZero){
      // CycIF_removezero uses columns 2 through the third column before
      // AREA, conventionally followed by two coordinates and then AREA.
      const raw=table.cols.filter(k=>!table.binary?.has(k));
      const area=raw.findIndex(k=>/^area$/i.test(k));
      const candidates=area>3?raw.slice(1,area-2):raw.slice(1);
      columns=candidates.filter(k=>table.numeric.includes(k)&&
        ![table.xi,table.yi].includes(k)&&!/^(area|xt|yt)$/i.test(k));
      if(!columns.includes(marker))columns.push(marker)
    }
    let seen=0,seed=0x415953;
    for(const row of table.rows){
      const value=row[marker];
      if(!finite(value)||!positiveProduct(row,columns))continue;
      // Keep X membership and Y together throughout reservoir sampling.
      const group=reference?reference(row):null;
      if(reference&&group!==0&&group!==1)continue;
      const item=reference?{group,value}:value;
      seen++;
      if(seen<=limit)samples.push(item);
      else {
        seed^=seed<<13;seed^=seed>>>17;seed^=seed<<5;
        const i=Math.floor((seed>>>0)/4294967296*seen);
        if(i<limit)samples[i]=item
      }
    }
    return samples
  }

  // Hold the X calls fixed and compare the two conditional Y distributions.
  // At every distinct Y split, the signed difference of positive fractions
  // is P(Y+ | X+) - P(Y+ | X-). Weight each group equally, even for rare X+.
  function suggestPair(table,{x,y,reference,mode='detect',scale='ln',removeZero=false}){
    return splitPairs(pairedSample(table,x,y,reference,removeZero),mode,scale)
  }
  function pairedSample(table,x,y,reference,removeZero){
    return sample(table,y,removeZero,r=>{
      if(!finite(r[x])||removeZero&&(r[x]<=0||r[y]<=0))return null;
      return reference(r)
    });
  }
  function splitPairs(pairs,mode,scale){
    const n=pairs.length,positive=pairs.reduce((s,r)=>s+r.group,0),negative=n-positive;
    const support={positive,negative,n};
    if(Math.min(positive,negative)<20)
      return {...support,reason:'Need at least 20 X+ and 20 X− cells with paired measurements.'};
    pairs.sort((a,b)=>a.value-b.value);
    let yes=positive,no=negative,best=null;
    for(let i=0;i<n-1;i++){
      const {group,value:lower}=pairs[i],upper=pairs[i+1].value;
      if(group)yes--;else no--;
      if(lower===upper)continue; // Never split ties, even with a strict gate.
      const delta=yes/positive-no/negative;
      const score=mode==='coexpress'?delta:mode==='exclusive'?-delta:Math.abs(delta);
      if(score<=0||best&&score<=best.score)continue;
      // Choose an interior boundary so > and ≥ give identical sample calls.
      // Use a log midpoint between positive observations and retain the
      // editor's raw versus CyCIF storage convention on every plot scale.
      let cut=lower>0?Math.sqrt(lower)*Math.sqrt(upper):lower/2+upper/2;
      if(cut<=0&&upper>0)cut=upper/2;
      if((scale==='ln'||scale==='cycif')&&cut<=0)continue;
      const threshold=scale==='cycif'?Math.log(cut):cut;
      const raw=rawCut({scale,threshold});
      if(!(lower<raw&&raw<upper))continue;
      best={threshold,score,delta,yes,no,mode:delta>0?'coexpress':'exclusive'}
    }
    // Conservative screening heuristic, not a significance test. A weak or
    // contradictory pattern must never force the requested classification.
    const minimum=Math.max(.05,1.36*Math.sqrt(1/positive+1/negative));
    if(!best||best.score<minimum)return {...support,minimum,
      reason:'Weak or unsupported pattern. Check X or choose Independent.'};
    return {...support,...best,minimum}
  }

  function quantile(sorted,q){
    const x=Math.min(sorted.length-1,Math.max(0,sorted.length*q-.5));
    const i=Math.floor(x),f=x-i;
    return f?sorted[i]*(1-f)+sorted[i+1]*f:sorted[i]
  }
  function suggest(values,scale='raw',dim=1,bound=.05){
    if(!finite(bound)||bound<.01||bound>.5)return null;
    const a=Array.from(values,v=>transform(v,scale,dim)).filter(finite).sort((x,y)=>x-y);
    const n=a.length;
    if(n<2||a[0]===a[n-1])return null;
    // Approximate ksdensity with a Gaussian normal-reference bandwidth.
    // Use the sample deviation for tied observations with zero MAD.
    const center=quantile(a,.5);
    let sigma=quantile(a.map(v=>Math.abs(v-center)).sort((x,y)=>x-y),.5)/.6744897501960817;
    if(!sigma){
      const mean=a.reduce((sum,x)=>sum+x/n,0);
      sigma=Math.sqrt(a.reduce((sum,x)=>sum+(x-mean)**2,0)/(n-1))
    }
    const h=sigma*(4/(3*n))**.2;
    if(!(h>0&&finite(h)))return null;
    const count=Math.max(100,Math.floor(n/200)),start=a[0]-3*h,end=a[n-1]+3*h;
    const step=(end-start)/(count-1),xi=i=>start+i*step;
    if(!(step>0&&finite(step)))return null;
    const f=new Float64Array(count);
    let peak=0;
    for(let i=0,first=0;i<count;i++){
      const x=xi(i);
      while(first<n&&a[first]<x-8*h)first++;
      for(let j=first;j<n&&a[j]<=x+8*h;j++){
        const z=(a[j]-x)/h;
        f[i]+=Math.exp(-.5*z*z)
      }
      if(f[i]>f[peak])peak=i
    }
    if(!f[peak])return null;
    // findgate3 reflects the one-based index of the left density crossing
    // about the mode and caps it halfway from that mode to the grid end.
    let left=peak,right=peak;
    const target=bound*f[peak];
    while(left>0&&f[left]>target)left--;
    while(right<count-1&&f[right]>target)right++;
    const index=Math.min(peak+(peak-left+1),Math.floor((peak+count-1)/2));
    // CycIF_setgate uses exp(gate) directly even though the automatic
    // estimate came from the shifted log histogram in the visualization.
    const threshold=scale==='cycif'?xi(index):inverse(xi(index),scale,dim);
    if(!finite(threshold)||!finite(rawCut({scale,threshold})))return null;
    return {threshold,peak:xi(peak),low:xi(Math.max(0,left-1)),
      high:Math.max(xi(right),quantile(a,.99)),n,bandwidth:h}
  }
  return {scales,name,displayScale,transform,inverse,rawCut,cutoffUnits,logCut,fromLogCut,displayCut,fromDisplay,fitRange,ticks,call,sample,suggest,suggestPair,pairedSample,splitPairs}
})();
