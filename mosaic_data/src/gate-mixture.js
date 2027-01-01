/* Two Gaussian components on the selected intensity scale. All results,
   including the cut, are in the caller's transformed coordinates. */
'use strict';
const GateMixture=(()=>{
  const minVariance=1e-4; // SD floor of 1% of the sample SD during EM.

  // Group nearby observations to bound the cost of repeated EM fits in
  // Compare. Keep both moments of each bin. No tail trimming or sampling.
  function histogram(z){
    const bins=[],width=(z[z.length-1]-z[0])/1024;
    for(const x of z){
      let bin=bins.at(-1);
      if(!bin||x>=bin.end){
        bin={end:x+width,n:0,sum:0,squares:0};
        bins.push(bin)
      }
      bin.n++;bin.sum+=x;bin.squares+=x*x
    }
    return bins
  }

  function estimate(bins,z,fraction){
    const n=z.length;
    // Start with a hard split, then assign fractional membership to each
    // component. Log odds avoid underflow in the tails.
    let m0,m1,v0,v1,w0,w1,change;
    const split=z[Math.floor(n*fraction)];
    for(let iter=0;iter<200;iter++){
      let a=0,b=0,c=0,d=0,e=0,f=0;
      const odds=iter?Math.log(w1/w0)+.5*Math.log(v0/v1):0;
      for(const {n:k,sum,squares} of bins){
        const x=sum/k;
        const p=iter?1/(1+Math.exp(odds+.5*((x-m0)**2/v0-(x-m1)**2/v1))):Number(x<split);
        a+=p*k;b+=p*sum;c+=p*squares;
        d+=(1-p)*k;e+=(1-p)*sum;f+=(1-p)*squares
      }
      if(a<2||d<2)return null;
      const u=b/a,v=e/d,s=Math.max(minVariance,c/a-u*u),t=Math.max(minVariance,f/d-v*v);
      change=iter?Math.max(Math.abs(w0-a/n),Math.abs(m0-u),Math.abs(m1-v),
        Math.abs(v0-s),Math.abs(v1-t)):Infinity;
      w0=a/n;w1=d/n;m0=u;m1=v;v0=s;v1=t;
      if(change<1e-6)break
    }
    // Discard starts that still move appreciably at the iteration cap.
    if(!(m0<m1&&change<1e-4))return null;
    const l0=Math.log(w0)-.5*Math.log(v0),l1=Math.log(w1)-.5*Math.log(v1);
    const low=x=>l0-.5*(x-m0)**2/v0,high=x=>l1-.5*(x-m1)**2/v1;
    // Score the fit on the original observations. The standardized single
    // Gaussian has log likelihood -n/2 after dropping the shared constant.
    let ll=0;
    for(const x of z){
      const p=low(x),q=high(x);
      ll+=Math.max(p,q)+Math.log1p(Math.exp(-Math.abs(p-q)))
    }
    return {m0,m1,v0,v1,w0,w1,low,high,bicGain:2*ll+n-3*Math.log(n)}
  }

  function fit(values){
    const z=new Float64Array(Array.from(values).filter(Number.isFinite)).sort();
    const n=z.length,fail=reason=>({n,reason});
    if(n<40)return fail('Need at least 40 measured cells for a Gaussian mixture.');
    // Scaling to unit variance keeps the fit independent of intensity units.
    const mean=z.reduce((s,x)=>s+x/n,0);
    const scale=Math.sqrt(z.reduce((s,x)=>s+(x-mean)**2/n,0));
    if(!(scale>0&&Number.isFinite(scale))||z[0]===z[n-1])return fail('No usable intensity spread.');
    for(let i=0;i<n;i++)z[i]=(z[i]-mean)/scale;
    const bins=histogram(z);
    let best;
    for(const fraction of [.15,.5,.85]){
      const model=estimate(bins,z,fraction);
      if(model&&(!best||model.bicGain>best.bicGain))best=model
    }
    if(!best)return fail('Could not separate two Gaussian components.');
    const {m0,m1,v0,v1,w0,w1,low,high,bicGain}=best;
    if(Math.min(w0,w1)<Math.max(.02,10/n))return fail('Too few cells in one Gaussian component.');
    if(Math.min(v0,v1)<=minVariance)return fail('Too little spread in one Gaussian component.');
    const separation=(m1-m0)/Math.sqrt((v0+v1)/2);
    if(!(bicGain>=10&&separation>=1.5))return fail('Weak evidence for two distinct Gaussian components.');
    // The low density decreases and the high density increases between
    // means. Require one unique, interior crossing of the weighted curves.
    if(!(low(m0)>high(m0)&&low(m1)<high(m1)))return fail('No Gaussian crossing between the two means.');
    let left=m0,right=m1;
    for(let i=0;i<52;i++){
      const mid=(left+right)/2;
      if(low(mid)>high(mid))left=mid;else right=mid
    }
    const means=[m0,m1].map(m=>mean+scale*m),cut=mean+scale*(left+right)/2;
    if(!(means[0]<cut&&cut<means[1]))return fail('No resolvable cutoff between Gaussian components.');
    return {n,cut,means,sd:[Math.sqrt(v0)*scale,Math.sqrt(v1)*scale],weights:[w0,w1],separation,bicGain}
  }
  return {fit}
})();
