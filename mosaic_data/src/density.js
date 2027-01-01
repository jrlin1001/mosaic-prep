/* Point density on transformed scatter coordinates, and isolines on the
   smoothed tissue grid. Cell IDs, gates and picking stay upstream. */
'use strict';
const Density=(()=>{
  const unit=x=>Math.max(0,Math.min(1,x));
  const stops=[[66,107,255],[0,204,255],[25,237,128],[255,239,48],[255,132,32],[255,48,37]];
  const jet=Array.from({length:256},(_,i)=>{
    const z=i*(stops.length-1)/255,k=Math.min(stops.length-2,Math.floor(z));
    return stops[k].map((v,j)=>Math.round(v+(stops[k+1][j]-v)*(z-k)))
  });

  // A fixed square grid keeps density independent of panel shape and DPI.
  // Deposit each point bilinearly. Padding prevents opposite edges wrapping.
  function estimate(n,xAt,yAt){
    const bins=128,stride=bins+5,counts=new Float64Array(stride*stride);
    for(let i=0;i<n;i++){
      const u=xAt(i),v=yAt(i);
      if(!Number.isFinite(u)||!Number.isFinite(v))continue;
      const x=unit(u)*bins,y=unit(v)*bins;
      const col=Math.min(bins-1,Math.floor(x)),row=Math.min(bins-1,Math.floor(y));
      const p=col+2+(row+2)*stride,a=x-col,b=y-row;
      counts[p]+=(1-a)*(1-b);counts[p+1]+=a*(1-b);
      counts[p+stride]+=(1-a)*b;counts[p+stride+1]+=a*b
    }
    // Separable binomial smoothing. Use a peak weight of one so an isolated
    // dot stays blue, even on a sparse plot. Log compression reveals subpeaks.
    function smooth(src,dst,s){
      for(let y=2;y<stride-2;y++)for(let x=2;x<stride-2;x++){
        const i=x+y*stride;
        dst[i]=src[i]+(4*(src[i-s]+src[i+s])+src[i-2*s]+src[i+2*s])/6
      }
    }
    const temp=new Float64Array(counts.length);
    smooth(counts,temp,1);smooth(temp,counts,stride);
    let peak=4;
    for(const d of counts)peak=Math.max(peak,d);
    const scale=Math.log1p((peak-1)/6);
    return (u,v)=>{
      const x=unit(u)*bins,y=unit(v)*bins;
      const col=Math.floor(x),row=Math.floor(y);
      const p=col+2+(row+2)*stride,a=x-col,b=y-row;
      const d=(1-b)*((1-a)*counts[p]+a*counts[p+1])+
        b*((1-a)*counts[p+stride]+a*counts[p+stride+1]);
      return Math.log1p(Math.max(0,d-1)/6)/scale
    }
  }

  function render(width,height,n,xAt,yAt,ratio=1){
    const canvas=document.createElement('canvas');
    const w=canvas.width=Math.max(1,Math.round(width*ratio));
    const h=canvas.height=Math.max(1,Math.round(height*ratio));
    const ctx=canvas.getContext('2d'),image=ctx.createImageData(w,h),data=image.data;
    const density=estimate(n,xAt,yAt);
    // Rasterize only real marker footprints. Smoothing colors the points
    // without filling unobserved areas. Coverage is independent of row order.
    const radius=1.5*ratio,edge=(radius+.5)**2;
    for(let i=0;i<n;i++){
      const u=xAt(i),v=yAt(i);
      if(!Number.isFinite(u)||!Number.isFinite(v))continue;
      const x=unit(u)*w-.5,y=unit(v)*h-.5;
      const left=Math.max(0,Math.ceil(x-radius-.5)),right=Math.min(w-1,x+radius+.5);
      const top=Math.max(0,Math.ceil(y-radius-.5)),bottom=Math.min(h-1,y+radius+.5);
      for(let row=top;row<=bottom;row++){
        const span=edge-(row-y)**2;
        for(let col=left;col<=right;col++){
          const k=4*(col+row*w)+3;
          if(data[k]===255)continue;
          const alpha=255*(span-(col-x)**2)/(2*radius);
          if(alpha>data[k])data[k]=alpha
        }
      }
    }
    for(let y=0;y<h;y++)for(let x=0;x<w;x++){
      const p=4*(x+y*w);
      if(!data[p+3])continue;
      const color=jet[Math.round(255*density((x+.5)/w,(y+.5)/h))];
      data[p]=color[0];data[p+1]=color[1];data[p+2]=color[2]
    }
    ctx.putImageData(image,0,0);
    return canvas
  }
  // Densify each interval without moving the five original contour levels.
  // Doubling the count overlays one extra line between each existing pair.
  const contourCounts=Object.freeze([5,10,15,20]);
  function contourLevels(count=10){
    const anchors=[0,.12,.27,.46,.68,.88], steps=count/5;
    return Array.from({length:count},(_,index)=>{
      const i=Math.floor(index/steps),f=(index%steps+1)/steps;
      return (1-f)*anchors[i]+f*anchors[i+1]
    })
  }
  // Marching squares on samples at bin centers. Join crossings shared by
  // adjacent cells before smoothing so each ridge has a continuous stroke.
  // Coordinates stay in story units so camera changes only need a repaint.
  function contours(values,w,h,width,height,levels=contourLevels()){
    const path=new Path2D();
    let peak=0;
    for(const v of values)if(Number.isFinite(v))peak=Math.max(peak,v);
    if(!peak||w<2||h<2)return path;
    const first=new Int32Array(2*w*h),second=new Int32Array(first.length);
    function link(a,b){
      if(first[a]<0)first[a]=b;else second[a]=b;
      if(first[b]<0)first[b]=a;else second[b]=a
    }
    for(const fraction of levels){
      const level=fraction*peak;
      first.fill(-1);second.fill(-1);
      for(let y=0;y<h-1;y++)for(let x=0;x<w-1;x++){
        const i=x+y*w;
        const a=values[i]-level,b=values[i+1]-level,c=values[i+w+1]-level,d=values[i+w]-level;
        if(!Number.isFinite(a+b+c+d))continue;
        // Edge 2*i extends right, 2*i+1 down. Each crossing has at most
        // two neighbors, one per adjacent square. Never close the image rim.
        const top=2*i,right=top+3,bottom=top+2*w,left=top+1;
        const code=(a>=0?1:0)|(b>=0?2:0)|(c>=0?4:0)|(d>=0?8:0);
        switch(code){
          case 1:case 14:link(top,left);break;
          case 2:case 13:link(top,right);break;
          case 3:case 12:link(left,right);break;
          case 4:case 11:link(right,bottom);break;
          case 6:case 9:link(top,bottom);break;
          case 7:case 8:link(left,bottom);break;
          case 5:case 10:{
            // Asymptotic decider for bilinear saddles. In a perfect tie
            // keep the two high islands separate in either orientation.
            const det=a*c-b*d;
            if(det>0||det===0&&code===10){link(top,right);link(bottom,left)}
            else {link(top,left);link(right,bottom)}
          }
        }
      }
      // Trace open paths first, then the remaining closed loops.
      for(const open of [true,false])for(let start=0;start<first.length;start++){
        if(first[start]<0||open&&second[start]>=0)continue;
        const points=[];
        let prev=-1,edge=start;
        while(edge>=0&&first[edge]>=0){
          const i=edge>>1,down=edge&1,j=i+(down?w:1);
          const f=(level-values[i])/(values[j]-values[i]);
          const x=(i%w+.5+(down?0:f))*width/w,y=(Math.floor(i/w)+.5+(down?f:0))*height/h;
          const last=points.at(-1);
          if(!last||last.x!==x||last.y!==y)points.push({x,y});
          const next=first[edge]===prev?second[edge]:first[edge];
          first[edge]=-1;prev=edge;edge=next
        }
        if(points.length<(open?2:3))continue;
        const a=points[0],b=points.at(-1);
        if(open)path.moveTo(a.x,a.y);
        else path.moveTo((a.x+b.x)/2,(a.y+b.y)/2);
        for(let k=open?1:0;k<points.length-(open?1:0);k++){
          const p=points[k],q=points[(k+1)%points.length];
          path.quadraticCurveTo(p.x,p.y,(p.x+q.x)/2,(p.y+q.y)/2)
        }
        if(open)path.lineTo(b.x,b.y);else path.closePath()
      }
    }
    return path
  }
  function stroke(ctx,path,scale){
    ctx.save();
    ctx.lineJoin=ctx.lineCap='round';
    ctx.lineWidth=3/scale;ctx.strokeStyle='rgba(12,12,12,.85)';ctx.stroke(path);
    ctx.lineWidth=1.3/scale;ctx.strokeStyle='#fff';ctx.stroke(path);
    ctx.restore()
  }
  return {render,estimate,contours,stroke,contourLevels,contourCounts}
})();
