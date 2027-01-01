/* Statistics are per marker. Missing measurements do not enter a denominator.
   A cell shared by two ROIs contributes once to each population. */
'use strict';
const CompareStats=(()=>{
  function values(table,ids,key){
    const binary=table.binary?.has(key),data=new Float64Array(ids.size);
    let n=0;
    for(const id of ids){
      const row=table.index.get(id);
      const v=binary?GateData.status(table,key,row):row?.[key];
      if(Number.isFinite(v))data[n++]=v
    }
    return data.subarray(0,n)
  }
  function center(data,binary){
    const n=data.length;
    if(!n)return null;
    if(binary)return 100*data.reduce((sum,v)=>sum+v,0)/n;
    const i=Math.floor(n/2);
    if(n%2)return data[i];
    const sum=data[i-1]+data[i];
    return Number.isFinite(sum)?sum/2:data[i-1]/2+data[i]/2
  }
  function summary(table,ids,key){
    const binary=table.binary?.has(key),data=values(table,new Set(ids),key);
    if(!binary)data.sort();
    return {value:center(data,binary),n:data.length}
  }
  // Advance both empirical CDFs past all ties before measuring the gap.
  // Compute on the raw values, independently of display transforms and bins.
  function ks(a,b){
    if(!a.length||!b.length)return null;
    let i=0,j=0,max=0;
    while(i<a.length||j<b.length){
      const value=Math.min(a[i]??Infinity,b[j]??Infinity);
      while(a[i]===value)i++;
      while(b[j]===value)j++;
      max=Math.max(max,Math.abs(i*b.length-j*a.length))
    }
    return max/(a.length*b.length)
  }
  function compare(table,idsA,idsB,markers){
    const left=new Set(idsA),right=new Set(idsB);
    return markers.map(key=>{
      const binary=table.binary?.has(key);
      const a=values(table,left,key).sort(),b=values(table,right,key).sort();
      return {key,d:ks(a,b),nA:a.length,nB:b.length,medianA:center(a,binary),medianB:center(b,binary)}
    }).sort((a,b)=>(b.d??-1)-(a.d??-1))
  }
  function histogram(table,idsA,idsB,key,fit){
    const binary=table.binary?.has(key),bins=binary?2:44;
    const groups=[idsA,idsB].map(ids=>values(table,new Set(ids),key));
    const [nA,nB]=groups.map(data=>data.length);
    if(!nA&&!nB)return null;
    let lo=0,hi=1;
    if(!binary){
      const scale=v=>GateMath.transform(v,'log1p');
      // Fit covers the full extent of the compared groups, Full the slide.
      const range=table.ranges?.get(key);
      lo=Infinity;hi=-Infinity;
      for(const data of groups)for(let i=0;i<data.length;i++){
        const x=data[i]=scale(data[i]);
        lo=Math.min(lo,x);hi=Math.max(hi,x)
      }
      if(!fit&&range)[lo,hi]=range.map(scale);
      if(hi===lo){lo-=.5;hi+=.5}
      else if(fit){
        const pad=(hi-lo)*.025;
        lo-=pad;hi+=pad
      }
    }
    const series=groups.map(data=>{
      const counts=new Float64Array(bins);
      for(const v of data){
        const bin=binary?v:clamp(Math.floor((v-lo)/(hi-lo)*bins),0,bins-1);
        counts[bin]++
      }
      return counts.map(count=>100*count/(data.length||1))
    });
    return {series,nA,nB,binary,lo,hi}
  }
  function draw(canvas,table,idsA,idsB,key,fit=true){
    const w=canvas.clientWidth,h=canvas.clientHeight,dpr=window.devicePixelRatio||1;
    if(!w||!h)return;
    const rw=Math.round(w*dpr),rh=Math.round(h*dpr);
    if(canvas.width!==rw||canvas.height!==rh){canvas.width=rw;canvas.height=rh}
    const ctx=canvas.getContext('2d');
    ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);
    const data=histogram(table,idsA,idsB,key,fit);
    const description=data?key+' · '+data.nA+' measured vs '+data.nB+' measured · percent per bin':'No measured cells';
    canvas.setAttribute('aria-label',description);
    ctx.font=(w<280?'10':'11')+'px Interface, system-ui';ctx.fillStyle='#bdc6da';
    if(!data||w<105||h<55){
      ctx.textAlign='center';ctx.fillText(description,w/2,h/2,w-4);return
    }
    const {series,nA,nB,binary,lo,hi}=data;
    const left=39,bottom=h-23,width=w-left-16,height=bottom-11;
    const peak=Math.max(...series[0],...series[1]);
    const steps=h<110?2:4,top=binary?100:Math.min(100,steps*Math.ceil(peak/steps));
    ctx.textAlign='right';ctx.lineWidth=1;ctx.strokeStyle='#33394a';
    for(let i=0;i<=steps;i++){
      const y=bottom-i*height/steps;
      ctx.fillText(top*i/steps+'%',left-5,y+3);
      ctx.beginPath();ctx.moveTo(left,y);ctx.lineTo(left+width,y);ctx.stroke()
    }
    ctx.textAlign='center';
    const ticks=binary?[{f:.25,label:'0'}, {f:.75,label:'1'}]:
      GateMath.ticks(lo,hi,'raw',clamp(Math.floor(width/55)+1,2,9));
    for(const {f,label} of ticks){
      ctx.fillText(label,Math.min(w-22,left+width*f),bottom+16,40)
    }
    // Show coincident traces with alternating colors, including identical ROIs.
    for(const i of [1,0]){
      if(!(i?nB:nA))continue;
      const color=i?'#8eafff':'#ffde79',dx=width/series[i].length;
      ctx.lineWidth=1.8;ctx.strokeStyle=color;ctx.fillStyle=color+'25';
      if(!i&&nB&&series[0].every((v,k)=>series[1][k]===v))ctx.setLineDash([5,4]);
      ctx.beginPath();ctx.moveTo(left,bottom);
      series[i].forEach((p,k)=>{
        const y=bottom-height*p/top;
        ctx.lineTo(left+k*dx,y);ctx.lineTo(left+(k+1)*dx,y)
      });
      ctx.lineTo(left+width,bottom);ctx.fill();ctx.stroke();ctx.setLineDash([])
    }
  }
  return {summary,compare,histogram,draw}
})();
