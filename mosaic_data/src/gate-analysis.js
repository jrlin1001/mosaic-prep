/* Candidate thresholds are always returned in the gate's storage units.
   Only estimation is sampled. Previews, odds ratios and writes use actual calls. */
'use strict';
const GateAnalysis=(()=>{
  const finite=Number.isFinite, repeats=12, cap=2500;
  const directional=method=>['detect','coexpress','exclusive'].includes(method);
  // Quadrants are indexed by 2*X + Y. Do not replace structural zeros
  // with pseudocounts or include rows with a missing call.
  function odds([nn,np,pn,pp]){
    const a=nn*pp,b=np*pn;
    return a||b?a/b:null
  }
  function oddsText(counts){
    const v=odds(counts);
    if(v===null)return '—';
    if(v===Infinity)return '∞';
    if(!v)return '0';
    if(v<.01||v>=1e4)return v.toExponential(2);
    if(v<1)return v.toFixed(3);
    return v.toFixed(2)
  }
  function percentile(sorted,q){
    const u=(sorted.length-1)*q,i=Math.floor(u),f=u-i;
    return sorted[i]*(1-f)+sorted[Math.ceil(u)]*f
  }
  function resample(data,iteration){
    let seed=0x79530c1^Math.imul(0x9e3779b9,iteration);
    return Array.from({length:Math.min(data.length,cap)},()=>{
      seed^=seed<<13;seed^=seed>>>17;seed^=seed<<5;
      return data[Math.floor((seed>>>0)/4294967296*data.length)]
    })
  }
  function prepare(table,{x,y,reference,scale='ln',op='>=',removeZero=false,bound=.05,
                          negativeGroup=1,negativeMode='percentile',quantile=99,multiplier=3}){
    const two=!!y,target=y||x,dim=two?2:1;
    const cache=new Map();
    function sample(kind){
      const paired=directional(kind),parent=kind==='conditional'||kind==='negative';
      const group=kind==='negative'?negativeGroup:1;
      const key=paired?'paired':parent?'group'+group:'all';
      if(!cache.has(key)){
        // Sample within the parent to retain rare populations on large slides.
        const select=r=>finite(r[x])&&(!removeZero||r[x]>0&&r[y]>0)&&reference(r)===group?group:null;
        cache.set(key,paired?GateMath.pairedSample(table,x,y,reference,removeZero):
          parent?GateMath.sample(table,target,removeZero,select).map(p=>p.value):
          GateMath.sample(table,target,removeZero))
      }
      return cache.get(key)
    }
    function estimate(kind,iteration=0){
      const data=sample(kind),values=iteration?resample(data,iteration):data;
      const n=values.length;
      if(directional(kind))return GateMath.splitPairs(values.slice(),kind,scale);
      if(kind==='peak'||kind==='conditional'){
        const a=GateMath.suggest(values,scale,dim,bound);
        if(kind==='conditional'&&(a?.n||0)<20)return {reason:'Need 20 usable X+ cells with a measurable Y distribution.'};
        return a||{reason:'No usable peak. Check the plot scale and intensity range.'}
      }
      let raw,fit;
      if(kind==='mixture'){
        fit=GateMixture.fit(values.map(v=>GateMath.transform(v,scale,dim)));
        if(fit.reason)return fit;
        raw=GateMath.inverse(fit.cut,scale,dim)
      }else if(kind==='negative'){
        const mad=negativeMode==='mad';
        const a=mad?values.filter(v=>v>0).map(Math.log):values.slice();
        if(a.length<20)return {reason:'Need 20 usable cells in the negative reference.'};
        a.sort((a,b)=>a-b);
        if(a[0]===a.at(-1))return {reason:'No intensity spread in the negative reference.'};
        if(mad){
          if(!finite(multiplier)||multiplier<=0||multiplier>10)return {reason:'Set the MAD multiplier above 0 and up to 10.'};
          const mid=percentile(a,.5);
          const deviation=percentile(a.map(v=>Math.abs(v-mid)).sort((x,y)=>x-y),.5);
          if(!(deviation>0))return {reason:'Zero median absolute deviation in the reference.'};
          raw=Math.exp(mid+multiplier*1.4826*deviation)
        }else{
          if(!finite(quantile)||quantile<50||quantile>100)return {reason:'Set a reference percentile from 50 to 100.'};
          raw=percentile(a,quantile/100)
        }
        fit={n:a.length,group:negativeGroup}
      }else return {reason:'Unknown gate method.'};
      const threshold=scale==='cycif'?Math.log(raw):raw;
      if(!finite(threshold)||!finite(raw)||raw<=0&&(scale==='ln'||scale==='cycif'))
        return {reason:'No usable cutoff on this scale.'};
      return {...fit,threshold}
    }
    function counts(threshold){
      const rule={scale,op,threshold},out=[0,0,0,0];
      for(const row of table.rows){
        const a=two?reference(row):0,b=GateMath.call(row[target],rule);
        if((a===0||a===1)&&b!=null)out[2*a+b]++
      }
      return out
    }
    // Test threshold repeatability on the same fixed set of target values.
    // With monotone cutoffs, the positive count difference equals the
    // number of calls that changed. Failed refits never count as agreement.
    function stability(kind,result){
      const test=sample('peak'),count=t=>{
        let k=0;
        const rule={threshold:t,scale,op};
        for(const row of test)k+=GateMath.call(row,rule);
        return k
      };
      const baseline=count(result.threshold);
      let matched=0,fitted=0;
      for(let i=1;i<=repeats;i++){
        const a=estimate(kind,i);
        if(a.reason)continue;
        fitted++;
        if(Math.abs(count(a.threshold)-baseline)<=.02*test.length)matched++
      }
      return {matched,fitted,repeats}
    }
    return {estimate,counts,stability}
  }
  return {prepare,odds,oddsText,directional,repeats,cap}
})();
