'use strict';
// Embedded and drawn geometry is in unrotated story pixels. Imported source
// vertices stay anchored to the original image if the crop is corrected later.
const RoiGeometry=(()=>{
  const isArea=r=>['box','ellipse','polygon'].includes(r.type);
  const cross=([a,b],[c,d],[x,y])=>(c-a)*(y-b)-(d-b)*(x-a);
  const within=(x,a,b)=>x>=Math.min(a,b)&&x<=Math.max(a,b);
  const onEdge=(p,a,b)=>within(p[0],a[0],b[0])&&within(p[1],a[1],b[1])&&cross(a,b,p)===0;
  function contains(points,x,y){
    let inside=false;
    const point=[x,y];
    for(let i=0,j=points.length-1;i<points.length;j=i++){
      const a=points[j],b=points[i];
      if(onEdge(point,a,b))return true;
      if((a[1]>y)!==(b[1]>y)&&x<a[0]+(y-a[1])*(b[0]-a[0])/(b[1]-a[1]))inside=!inside
    }
    return inside
  }
  function area(points,checkCrossings=false){
    let twice=0;
    for(let i=0,n=points.length;i<n;i++){
      const a=points[i],b=points[(i+1)%n];
      twice+=cross(points[0],a,b);
      if(!checkCrossings)continue;
      for(let j=i+2;j<n;j++){
        if(i===0&&j===n-1)continue;
        const c=points[j],d=points[(j+1)%n];
        if(onEdge(a,c,d)||onEdge(b,c,d)||onEdge(c,a,b)||onEdge(d,a,b)||
          cross(a,b,c)*cross(a,b,d)<0&&cross(c,d,a)*cross(c,d,b)<0)return 0
      }
    }
    return Math.abs(twice)/2
  }
  function mapShape(shape,project){
    const ring=points=>points.map(([x,y])=>project(x,y));
    return {points:ring(shape.points),holes:(shape.holes||[]).map(ring)}
  }
  function bounds(points){
    let x=Infinity,y=Infinity,u=-Infinity,v=-Infinity;
    for(const [a,b] of points){x=Math.min(a,x);y=Math.min(b,y);u=Math.max(a,u);v=Math.max(b,v)}
    return {x,y,u,v}
  }
  // Index once for a full set of regions. A grid keeps small regions local
  // without allocating a separate dense mask the size of the slide.
  let cache;
  function index(table,g){
    if(cache?.table===table&&cache.g===g)return cache;
    const n=Math.min(160,Math.max(1,Math.ceil(Math.sqrt(table.rows.length/80))));
    const col=x=>clamp(Math.floor(x*g.kx*n/g.w),0,n-1);
    const row=y=>clamp(Math.floor(y*g.ky*n/g.h),0,n-1);
    const bins=new Map();
    for(const r of table.rows){
      const x=r[table.xi],y=r[table.yi];
      if(!Number.isFinite(x)||!Number.isFinite(y)||!g.contains(x+.5,y+.5))continue;
      const [a,b]=g.image(x+.5,y+.5),key=row(b)*n+col(a);
      if(!bins.has(key))bins.set(key,[]);
      bins.get(key).push([a,b,r[table.key]])
    }
    cache={table,g,n,col,row,bins};return cache
  }
  function inclusionTest(r){
    const {x,y,u,v}=r.bounds||bounds(r.points);
    return (a,b)=>{
      if(a<x||b<y||a>u||b>v)return false;
      if(r.type==='box')return true;
      if(r.type==='ellipse')return ((2*a-x-u)/(u-x))**2+((2*b-y-v)/(v-y))**2<=1;
      return contains(r.points,a,b)&&!(r.holes||[]).some(h=>contains(h,a,b))
    }
  }
  function members(r,table,g){
    if(!isArea(r)||!table.xy||r.outside)return [];
    const {x,y,u,v}=r.bounds,{n,col,row,bins}=index(table,g),ids=[];
    const inside=inclusionTest(r);
    for(let j=row(y);j<=row(v);j++)for(let i=col(x);i<=col(u);i++){
      for(const [a,b,id] of bins.get(j*n+i)||[])if(inside(a,b))ids.push(id)
    }
    return ids
  }
  function register(r,table,g){
    if(r.original)Object.assign(r,mapShape(r.original,g.image));
    const {x,y,u,v}=r.bounds=bounds(r.points);
    const width=g.w/g.kx,height=g.h/g.ky;
    r.outside=isArea(r)?u<=0||v<=0||x>=width||y>=height:u<0||v<0||x>width||y>height;
    r.partial=!r.outside&&(x<0||y<0||u>width||v>height);
    r.area=r.type==='polygon'?area(r.points,r.points.length<=512)-r.holes.reduce((sum,h)=>sum+area(h,h.length<=512),0):
      isArea(r)?(u-x)*(v-y)*(r.type==='ellipse'?Math.PI/4:1):null;
    invariant(!isArea(r)||r.area>0&&Number.isFinite(r.area),'Check the boundary of '+r.name+'. It has no positive area.');
    r.ids=members(r,table,g);
    return r
  }
  // Preserve true curves for ellipse rendering, export and membership.
  function trace(ctx,r,unit){
    const {x,y,u,v}=r.bounds;
    if(r.type==='box')ctx.rect(x,y,u-x,v-y);
    else if(r.type==='ellipse')ctx.ellipse((x+u)/2,(y+v)/2,(u-x)/2,(v-y)/2,0,0,2*Math.PI);
    else if(r.type==='point'){
      const radius=clamp(Number(r.style?.size)||4,2,16)*unit;
      ctx.arc(x,y,radius,0,2*Math.PI)
    }else for(const points of [r.points,...r.holes]){
      ctx.moveTo(...points[0]);
      for(let i=1;i<points.length;i++)ctx.lineTo(...points[i]);
      if(r.type==='polygon')ctx.closePath()
    }
  }
  return {register,mapShape,area,isArea,trace,bounds,inclusionTest,reset(){cache=null}}
})();
