/* Image QC uses registered raw, unsigned pixels on a common sample grid.
   Missing tiles are NaN. A zero intensity is a measurement, even in background. */
'use strict';
const ImageStats=(()=>{
  function checkMask(values,mask){
    if(mask&&mask.length!==values.length)throw new RangeError('ROI mask and pixel grid must match');
  }

  function levelsFor(bits){
    if(bits!==8&&bits!==16)throw new RangeError('Expected 8-bit or 16-bit pixels');
    return 2**bits;
  }

  function gridHeight(values,mask,width){
    checkMask(values,mask);
    if(!Number.isInteger(width)||width<1||values.length%width)
      throw new RangeError('Invalid pixel grid width');
    return values.length/width;
  }

  // Scan the same half-open pixel bounds for both whole grids and local tiles.
  function scan(values,levels,mask,width,{left,right,top,bottom},collect){
    let total=0,n=0,sum=0,min=levels,max=-1,edgePairs=0,diff=0,zero=0,ceiling=0;
    for(let y=top;y<bottom;y++){
      for(let x=left,i=y*width+left;x<right;x++,i++){
        if(mask&&!mask[i])continue;
        total++;
        const v=values[i];
        if(!Number.isFinite(v))continue;
        if(!Number.isInteger(v)||v<0||v>=levels)throw new RangeError('Pixel outside unsigned channel range');
        collect(v,n);
        n++;
        sum+=v;
        if(v===0)zero++;
        if(v===levels-1)ceiling++;
        if(v<min)min=v;
        if(v>max)max=v;
        // Mean absolute difference across horizontal and vertical neighbours.
        // Compare only at the same sample spacing. Never bridge ROI holes or rows.
        if(width&&x>left&&(!mask||mask[i-1])&&Number.isFinite(values[i-1])){
          edgePairs++;
          diff+=Math.abs(v-values[i-1]);
        }
        if(y>top&&(!mask||mask[i-width])&&Number.isFinite(values[i-width])){
          edgePairs++;
          diff+=Math.abs(v-values[i-width]);
        }
      }
    }
    return {total,n,min,max,zero,ceiling,mean:n?sum/n:null,
      edgePairs,meanGradient:edgePairs?diff/edgePairs:null};
  }

  // Linearly interpolate rank (n-1)*p.
  function percentile(n,p,at){
    if(!n)return null;
    const rank=(n-1)*p,lower=Math.floor(rank),v=at(lower);
    return v+(at(Math.ceil(rank))-v)*(rank-lower);
  }

  function summarize(values,bits,mask,width){
    const levels=levelsFor(bits),counts=new Uint32Array(levels),hist=Array(64).fill(0);
    const stride=width??(values.length||1);
    const bounds={left:0,right:stride,top:0,bottom:gridHeight(values,mask,stride)};
    const {total,n,min,max,mean,zero,ceiling,edgePairs,meanGradient}=
      scan(values,levels,mask,width??0,bounds,v=>counts[v]++);
    // Cumulative counts give exact order statistics without sorting or
    // modifying the source. Display bins span the entire encoded range.
    let ss=0,cumulative=0;
    for(let v=min;v<=max;v++){
      const count=counts[v];
      ss+=count*(v-mean)**2;
      hist[v>>(bits-6)]+=count;
      counts[v]=cumulative+=count;
    }
    function at(rank){
      let lo=min,hi=max;
      while(lo<hi){
        const mid=(lo+hi)>>1;
        if(counts[mid]>rank)hi=mid;
        else lo=mid+1;
      }
      return lo;
    }
    // SD is the population SD of the sampled grid.
    const q=p=>percentile(n,p,at);
    return {total,n,missing:total-n,min:n?min:null,max:n?max:null,mean,sd:n?Math.sqrt(ss/n):null,
      p01:q(.01),p05:q(.05),p50:q(.5),p95:q(.95),p99:q(.99),zero,ceiling,hist,edgePairs,meanGradient};
  }

  function tiles(values,bits,mask,width,divisions=8){
    const levels=levelsFor(bits),height=gridHeight(values,mask,width);
    if(!Number.isInteger(divisions)||divisions<1)throw new RangeError('Invalid tile count');
    if(!height)return {cols:0,rows:0,cells:[]};
    const cols=Math.min(divisions,width),rows=Math.min(divisions,height),cells=[];
    // Reuse one tile-sized buffer instead of allocating and scanning 65,536
    // histogram entries per tile for 16-bit channels.
    const buffer=new Uint16Array(Math.ceil(width/cols)*Math.ceil(height/rows));
    const collect=(v,i)=>buffer[i]=v,at=i=>buffer[i];
    for(let row=0;row<rows;row++){
      const top=Math.floor(row*height/rows),bottom=Math.floor((row+1)*height/rows);
      for(let col=0;col<cols;col++){
        const left=Math.floor(col*width/cols),right=Math.floor((col+1)*width/cols);
        const {n,total,zero,ceiling,meanGradient}=
          scan(values,levels,mask,width,{left,right,top,bottom},collect);
        buffer.subarray(0,n).sort();
        const median=percentile(n,.5,at);
        const range=n?percentile(n,.99,at)-percentile(n,.01,at):null;
        cells.push({n,total,median,range,meanGradient,zero,ceiling});
      }
    }
    return {cols,rows,cells};
  }

  // Otsu foreground estimate on one unsigned reference image. Pick the lowest
  // native threshold maximizing nLow*nHigh*(meanLow-meanHigh)^2. A flat or
  // missing reference has no two-class split, so it contributes no foreground.
  function tissue(values,bits){
    const levels=levelsFor(bits),counts=new Uint32Array(levels),mask=new Uint8Array(values.length);
    let n=0,sum=0;
    for(const v of values){
      if(!Number.isFinite(v)||v<0)continue;
      if(!Number.isInteger(v)||v>=levels)throw new RangeError('Pixel outside unsigned channel range');
      n++;
      sum+=v;
      counts[v]++;
    }
    let low=0,lowSum=0,best=-1,threshold=null;
    for(let v=0;v<levels;v++){
      if(!counts[v])continue;
      low+=counts[v];
      lowSum+=v*counts[v];
      const high=n-low;
      if(!high)break;
      const score=low*high*(lowSum/low-(sum-lowSum)/high)**2;
      if(score>best){
        best=score;
        threshold=v;
      }
    }
    if(threshold!==null){
      for(let i=0;i<values.length;i++)
        if(Number.isFinite(values[i])&&values[i]>threshold)mask[i]=1;
    }
    return {mask,threshold};
  }

  function pearson(x,y,mask){
    if(x.length!==y.length)throw new RangeError('Channel pixel grids must match');
    checkMask(x,mask);
    // Welford's centred sums over the intersection of finite samples.
    // Estimate both means here as missing pixels can differ between channels.
    let n=0,mx=0,my=0,xx=0,yy=0,xy=0;
    for(let i=0;i<x.length;i++){
      if(mask&&!mask[i])continue;
      const a=x[i],b=y[i];
      if(!Number.isFinite(a)||!Number.isFinite(b))continue;
      n++;
      const dx=a-mx,dy=b-my;
      mx+=dx/n;
      my+=dy/n;
      xx+=dx*(a-mx);
      yy+=dy*(b-my);
      xy+=dx*(b-my);
    }
    if(n<2||xx<=0||yy<=0)return {r:null,n};
    return {r:Math.min(1,Math.max(-1,xy/Math.sqrt(xx*yy))),n};
  }

  // Modified z-scores need both replication and a measurable spread.
  function robustScores(values){
    const observed=values.filter(Number.isFinite).sort((a,b)=>a-b);
    const median=sorted=>percentile(sorted.length,.5,i=>sorted[i]);
    const center=median(observed);
    const mad=median(observed.map(v=>Math.abs(v-center)).sort((a,b)=>a-b));
    return values.map(v=>observed.length>=5&&mad>0&&Number.isFinite(v) ? 0.67448975*(v-center)/mad : null)
  }
  return {summarize,tiles,tissue,pearson,robustScores};
})();
