/* Source coordinates are the original label pixels, with pixel centres at i + .5.
   The display camera is in native story pixels. Use a common transform in both
   directions, including for an explicitly cropped or downsampled story. */
'use strict';
const invariant=(v,msg)=>{if(!v)throw Error(msg)};
const clamp=(n,a,b)=>Math.min(b,Math.max(a,n));
const normal=s=>s.toLowerCase().replace(/[ _.-]/g,'');
function registration(image, raster, bounds){
  const {width:iw,height:ih}=image, r=image.region, k=image.downsample;
  const mw=raster?.width,mh=raster?.height;
  let area,source;
  const fits=a=>Array.isArray(a)&&a.length===4&&a.every(Number.isSafeInteger)&&
    a[0]>=0&&a[1]>=0&&a[2]>0&&a[3]>0&&(!raster||(a[0]+a[2]<=mw&&a[1]+a[3]<=mh));
  if(bounds){
    invariant(fits(bounds),'Bounds must be a positive integer rectangle inside the original mask.');
    area=bounds;source='Manual bounds';
  }else if(raster&&iw===mw&&ih===mh){
    area=[0,0,mw,mh];source='Native pixels';
  }else if(fits(r)&&(r[0]||r[1]||!raster||r[2]===mw&&r[3]===mh||r[2]!==iw||r[3]!==ih)){
    area=r;source='Mosaic region';
  }else if(raster){
    invariant(!r||(!r[0]&&!r[1]),'The story crop lies outside the label image. Set its bounds in mask pixels.');
    invariant(Math.abs(iw*mh-ih*mw)<=Math.max(mw,mh,iw,ih)*1.5,
      'The mask and image have different aspect ratios. Set X, Y, width and height in full-mask pixels for a crop.');
    area=[0,0,mw,mh];source='Inferred full field';
  }else{
    area=[0,0,iw*(k||1),ih*(k||1)];source='Image pixels';
  }
  const [x,y,w,h]=area;
  // An explicit MosaicDownsample denotes block averaging with a partial final
  // row/column. With no factor, match the image edges separately along X and Y.
  const blocks=k>1&&Math.ceil(w/k)===iw&&Math.ceil(h/k)===ih;
  const kx=blocks?k:w/iw,ky=blocks?k:h/ih;
  if(blocks)source+=' · block sampling';
  return {x,y,w,h,kx,ky,source,bounds:area,mask:(u,v)=>[x+u*kx,y+v*ky],
    image:(u,v)=>[(u-x)/kx,(v-y)/ky],
    contains:(u,v)=>u>=x&&v>=y&&u<x+w&&v<y+h};
}
function readRows(text,sep){
  // RFC 4180 including quoted newlines and escaped double quotes.
  const out=[];let row=[],q=false,s='',end=false;
  for(let i=0;i<=text.length;i++){
    const c=i===text.length?'\n':text[i];
    if(q){
      if(c!=='"')s+=c;
      else if(text[i+1]==='"'){s+='"';i++}
      else{q=false;end=true}
    }else if(c===sep||c==='\r'||c==='\n'){
      row.push(s);s='';end=false;
      if(c!==sep){
        if(row.some(v=>v.trim()!==''))out.push(row);
        row=[];if(c==='\r'&&text[i+1]==='\n')i++;
      }
    }else if(c==='"'&&!s&&!end)q=true;
    else if(!end)s+=c;
    else invariant(c===' '||c==='\t','Malformed quoted CSV value.');
  }
  invariant(!q,'Unterminated quoted value.');return out;
}
function measurements(text,idColumn='',filename=''){
  if(text==null)return {cols:['CellID'],key:'CellID',rows:[],index:new Map(),numeric:[],ranges:new Map(),xy:false};
  text=text.replace(/^\uFEFF/,'');
  const sep=/\.tsv$/i.test(filename)||text.split(/[\r\n]/,1)[0].includes('\t')?'\t':',';
  const values=readRows(text,sep);
  invariant(values.length>=2,'Expected column names and at least one row.');
  const header=values.shift().map(s=>s.trim());
  invariant(header.every(Boolean)&&header.length===new Set(header).size,'Use unique, nonempty column names.');
  const infer=options=>options.map(k=>header.find(h=>normal(h)===k)).find(Boolean);
  const key=idColumn||infer(['cellid','objectnumber','label','objectid','id']);
  invariant(header.includes(key),'Choose the column containing integer mask IDs in Files.');
  const xi=infer(['xcentroid','centroidx','xt','x']),yi=infer(['ycentroid','centroidy','yt','y']);
  const rows=[],index=new Map(),numeric=[],ranges=new Map(),ki=header.indexOf(key);
  for(const [i,a] of values.entries()){
    invariant(a.length===header.length,'Inconsistent column count at data row '+(i+1)+'.');
    const id=Number(a[ki]);
    invariant(Number.isInteger(id)&&id>0&&id<=4294967295,'Invalid '+key+' at data row '+(i+1)+'. IDs must be 1 through 4294967295.');
    invariant(!index.has(id),'Duplicate '+key+' '+id+'. Use a table for one slide with one row per mask ID.');
    const row=Object.create(null);
    for(let j=0;j<header.length;j++)row[header[j]]=a[j];
    row[key]=id;rows.push(row);index.set(id,row);values[i]=null;
  }
  const cols=[key,...header.filter(k=>k!==key)];
  for(const k of cols.slice(1)){
    if(normal(k)==='slidename')continue; // Keep slide IDs such as 001 distinct from 1.
    let lo=Infinity,hi=-Infinity,ok=true;
    for(const row of rows){
      const v=row[k].trim();
      if(/^(?:NA|NaN|null|N\/A)?$/i.test(v))continue;
      if(!Number.isFinite(Number(v))){ok=false;break}
      lo=Math.min(lo,+v);hi=Math.max(hi,+v);
    }
    if(ok&&lo<=hi){
      for(const row of rows)row[k]=row[k].trim()&&isFinite(+row[k])?+row[k]:null;
      numeric.push(k);ranges.set(k,[lo,hi]);
    }
  }
  const xy=numeric.includes(xi)&&numeric.includes(yi);
  return {cols,key,sourceKeyIndex:ki,index,rows,numeric,ranges,xy,xi,yi};
}
function csvRows(table,ids){
  const esc=v=>'"'+String(v??'').replaceAll('"','""')+'"';
  // Only the displayed table pins the ID first. Keep the source order in CSV.
  let cols=table.cols;
  if(table.sourceKeyIndex>0){
    cols=cols.slice(1);
    cols.splice(table.sourceKeyIndex,0,table.key)
  }
  return [cols.map(esc).join(','),...[...ids].map(id=>{
    const row=table.index.get(id);
    return cols.map(k=>esc(k===table.key?id:row?.[k])).join(',');
  })].join('\r\n');
}
const categoryColors=['#8ecbff','#efab4a','#ff6aa6','#47eab4','#ad91ff','#ffeb70','#56b7c9','#e7a5e2','#bdde84','#ff725f','#a9ade2','#60c3a0'];
const rgb=hex=>hex.replace('#','').match(/../g).map(v=>parseInt(v,16));
function paletteFor(table,col){
  const scale=table.ranges.get(col),categories=new Map(),cache=new Map(),unknown='#858896';
  const byID=col===table.key;
  if(col&&!scale&&!byID){
    for(const r of table.rows)if(r[col]&&!categories.has(r[col]))categories.set(r[col],categoryColors[categories.size%categoryColors.length]);
  }
  const gradient=Array.from({length:256},(_,j)=>{
    const f=j*2/255,p=[[81,103,206],[45,219,164],[255,242,121]],i=+(f>=1);
    return '#'+p[i].map((a,d)=>Math.round(a+(p[i+1][d]-a)*(f-i)).toString(16).padStart(2,'0')).join('');
  });
  function color(id){
    if(!col)return '#beffef';
    if(byID)return categoryColors[id%categoryColors.length];
    const v=table.index.get(id)?.[col];if(v==null)return unknown;
    if(!scale)return categories.get(v)||unknown;
    return gradient[Math.round(255*clamp((v-scale[0])/(scale[1]-scale[0]||1),0,1))];
  }
  return {color,scale,categories,bytes(id){
    const hex=color(id);
    if(!cache.has(hex))cache.set(hex,rgb(hex));return cache.get(hex)
  }};
}

// A visible cell is defined by its registered centroid, even when part of
// the mask crosses the edge. The inverse camera bounding box would also
// include the four off-screen corners of a rotated field.
function cellsInView(table,registration,matrix,width,height){
  const {xi,yi}=table,{a,b,c,d,e,f}=matrix,{kx,ky}=registration;
  const rows=[],indices=[];
  for(let i=0;i<table.rows.length;i++){
    const row=table.rows[i],x=row[xi],y=row[yi];
    if(!Number.isFinite(x)||!Number.isFinite(y)||!registration.contains(x+.5,y+.5))continue;
    const u=(x+.5-registration.x)/kx,v=(y+.5-registration.y)/ky;
    const px=a*u+c*v+e,py=b*u+d*v+f;
    if(px>=0&&px<width&&py>=0&&py<height){rows.push(row);indices.push(i)}
  }
  return {rows,indices}
}
