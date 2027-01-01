'use strict';
// Geometry exchange uses unrotated, full-resolution source pixels throughout.
// Boxes and ellipses have two opposite corners. Polygon rings are open in
// memory. Only GeoJSON closes them and uses an outline for simple shapes.
const RoiExchange=(()=>{
  const maxBytes=20*1024*1024,maxItems=10000,maxVertices=200000;
  const equal=(a,b)=>a[0]===b[0]&&a[1]===b[1];
  const isPath=t=>['point','line','polyline'].includes(t);
  const aliases=new Map([['rectangle','box'],['rect','box'],['oval','ellipse'],['circle','ellipse']]);
  function clean(value,n=100){
    if(value==null)return '';
    invariant(['string','number'].includes(typeof value),'Invalid ROI label.');
    const s=String(value).trim();
    invariant(!s.includes('\0')&&s.length<=n,'Invalid or oversized ROI label.');
    return s
  }
  function color(v){
    if(typeof v==='string'&&/^#[0-9a-f]{6}$/i.test(v))return v.toLowerCase();
    if(Number.isSafeInteger(v))return '#'+(v&0xffffff).toString(16).padStart(6,'0');
    if(Array.isArray(v)&&v.length>=3&&v.every(n=>Number.isInteger(n)&&n>=0&&n<=255))
      return '#'+v.slice(0,3).map(n=>n.toString(16).padStart(2,'0')).join('')
  }
  // Keep only typed style fields and source metadata, never arbitrary objects
  // (e.g. QuPath measurements, uploaded HTML, or nested annotation trees).
  function style(s){
    invariant(s&&typeof s==='object'&&!Array.isArray(s),'Invalid point or line style.');
    const out={};
    if(['ring','cross','dot','star'].includes(s.marker))out.marker=s.marker;
    for(const [key,min,max] of [['size',2,30],['weight',.1,100],['opacity',0,100]])
      if(Number.isFinite(s[key]))out[key]=clamp(s[key],min,max);
    for(const key of ['dashed','head','label'])if(typeof s[key]==='boolean')out[key]=s[key];
    if(color(s.ink))out.ink=color(s.ink);
    return out
  }
  function provenance(o){
    invariant(o&&typeof o==='object'&&!Array.isArray(o),'Invalid OMERO metadata.');
    const out={};
    for(const key of ['roi','shape','kind','label','description','originalCategory','image'])
      if(o[key]!=null)out[key]=clean(o[key],4096);
    for(const key of ['stroke','fill'])if(color(o[key]))out[key]=color(o[key]);
    for(const key of ['z','t','c','alpha','opacity','width'])if(Number.isFinite(o[key])||o[key]===null)out[key]=o[key];
    for(const key of ['start','end'])if(typeof o[key]==='boolean')out[key]=o[key];
    return out
  }
  function bounds(points){
    let x=Infinity,y=Infinity,u=-Infinity,v=-Infinity;
    for(const [a,b] of points){
      x=Math.min(x,a);y=Math.min(y,b);u=Math.max(u,a);v=Math.max(v,b)
    }
    invariant(u>x&&v>y,'An ROI has zero width or height.');
    return [[x,y],[u,v]]
  }
  function validateRing(ring){
    if(ring.length>1&&equal(ring[0],ring.at(-1)))ring.pop();
    invariant(ring.length>=3&&signedArea(ring)!==0,'A polygon needs at least three vertices and nonzero area.')
  }
  function signedArea(ring){
    let twice=0;
    const [x,y]=ring[0];
    for(let i=1;i<ring.length-1;i++){
      const [a,b]=ring[i],[c,d]=ring[i+1];
      twice+=(a-x)*(d-y)-(b-y)*(c-x)
    }
    return twice
  }
  function normalize(m,geo=false){
    const hint=clean(m.type).toLowerCase();
    let type=aliases.get(hint)||hint||'polygon';
    invariant(isPath(type)||['box','ellipse','polygon'].includes(type),'Unsupported ROI shape.');
    const checked=points=>{
      invariant(Array.isArray(points)&&points.length,'Missing ROI coordinates.');
      return points.map(p=>{
        invariant(Array.isArray(p)&&p.length>=2&&p.slice(0,2).every(x=>Number.isFinite(x)&&Math.abs(x)<2**32),
          'Invalid ROI vertex. Use finite source pixel coordinates.');
        return [p[0],p[1]]
      })
    };
    let points=checked(m.points);
    const holes=(m.holes||[]).map(checked);
    if(geo&&!isPath(type)&&holes.length)type='polygon';
    invariant(!holes.length||type==='polygon','Only polygons can have holes.');
    if(isPath(type)){
      invariant(type==='point'?points.length===1:
        (type==='polyline'||points.length===2)&&points.some(p=>!equal(p,points[0])),
        'Check point count or line length.')
    }else if(type==='polygon'){
      validateRing(points);
      holes.forEach(validateRing)
    }else{
      if(geo)validateRing(points);
      else invariant(points.length===2,'A rectangle or ellipse needs two opposite corners.');
      points=bounds(points)
    }
    const waypoint=Number(m.waypoint===''?1:m.waypoint??1);
    invariant(Number.isSafeInteger(waypoint)&&waypoint>0,'Invalid ROI waypoint.');
    const item={type,points,holes,waypoint,name:clean(m.name,512),category:clean(m.category,160)||'Unclassified',
      layer:clean(m.layer)||'General',author:clean(m.author),color:color(m.color)||'#ffe261'};
    // A category or layer named "Exclude" is still just a label. Only an
    // explicit area role can affect QC. Omit neutral roles for older readers.
    const role=clean(m.qcRole).toLowerCase();
    invariant(!role||['annotation','include','exclude'].includes(role),'Use Annotation, Include or Exclude for the QC role.');
    if(!isPath(type)&&role&&role!=='annotation')item.qcRole=role;
    if(m.waypoints?.length){
      invariant(Array.isArray(m.waypoints)&&m.waypoints.every(n=>Number.isSafeInteger(n)&&n>0),
        'Invalid list of source waypoints.');
      item.waypoints=[...new Set(m.waypoints)]
    }
    if(m.note)item.note=clean(m.note,2048);
    if(type==='point'&&Number.isSafeInteger(+m.number)&&+m.number>0)item.number=+m.number;
    if(m.style&&isPath(type))item.style=style(m.style);
    if(m.omero)item.omero=provenance(m.omero);
    return item
  }
  function fromCSV(text,add){
    const [header,...rows]=readRows(text,',');
    const names=(header||[]).map(s=>s.trim().toLowerCase()),id=names.includes('roi_id')?'roi_id':'id';
    invariant([id,'x','y'].every(k=>names.includes(k))&&new Set(names).size===names.length,
      'Use a geometry CSV with roi_id, x and y. A membership CSV contains cell IDs only.');
    invariant(rows.length>0&&rows.length<=maxVertices,'Use a CSV with 1 to 200,000 vertices.');
    const groups=new Map();
    for(const row of rows){
      invariant(row.length===names.length,'Inconsistent ROI CSV column count.');
      const get=k=>(row[names.indexOf(k)]||'').trim();
      // Mosaic Viewer prefixes formula-like labels and leading apostrophes.
      const field=k=>get(k).replace(/^'(?='|\s*[=+@-])/,'');
      const key=get(id),index=Number(get('ring')||0);
      invariant(key&&get('x')&&get('y')&&Number.isInteger(index)&&index>=0&&index<10000,
        'Missing ROI ID, coordinates or invalid ring.');
      if(!groups.has(key)){
        invariant(groups.size<maxItems,'Use at most 10,000 ROIs.');
        groups.set(key,{type:get('shape'),waypoint:get('waypoint'),name:field('name'),category:field('category'),
          color:get('color'),layer:field('layer'),author:field('author'),note:field('note'),number:get('number'),
          style:get('style')&&JSON.parse(get('style')),omero:get('omero')&&JSON.parse(get('omero')),
          waypoints:get('waypoints')&&JSON.parse(get('waypoints')),qcRole:get('qc_role').toLowerCase(),rings:new Map()})
      }
      const g=groups.get(key);
      invariant(g.type===get('shape')&&g.waypoint===get('waypoint'),'Use one shape and waypoint per ROI ID.');
      invariant(g.qcRole===get('qc_role').toLowerCase(),'Use one QC role per ROI ID.');
      if(!g.rings.has(index))g.rings.set(index,[]);
      const vertices=g.rings.get(index),v=Number(get('vertex')||vertices.length);
      invariant(Number.isSafeInteger(v)&&v>=0,'Invalid CSV vertex index.');
      vertices.push({v,point:[Number(get('x')),Number(get('y'))]})
    }
    for(const g of groups.values()){
      const [points,...holes]=Array.from({length:g.rings.size},(_,i)=>{
        const ring=g.rings.get(i);
        invariant(ring,'Number rings from zero without gaps.');
        return ring.sort((a,b)=>a.v-b.v).map(({v,point},j)=>{
          invariant(!j||v!==ring[j-1].v,'Duplicate CSV vertex index.');
          return point
        })
      });
      add({...g,points,holes})
    }
  }
  function fromGeoJSON(text,add){
    const data=JSON.parse(text),features=Array.isArray(data)?data:data?.type==='FeatureCollection'?data.features:[data];
    invariant(Array.isArray(features),'Invalid GeoJSON feature collection.');
    let skipped=0;
    for(const f of features){
      const g=f?.type==='Feature'?f.geometry:f,p=f?.properties||{},c=p.classification;
      const kind=clean(p.objectType||p.object_type).toLowerCase();
      if(kind&&kind!=='annotation'||g?.plane?.t||g?.plane?.z||
          !['Polygon','MultiPolygon','Point','MultiPoint','LineString','MultiLineString'].includes(g?.type)){
        skipped++;continue
      }
      const category=(typeof c==='string'?c:c?.name||(Array.isArray(c?.names)&&c.names.join(': ')))||p.category||p.class;
      const meta={category,color:color(c?.color??c?.colorRGB)||color(p.color)||color(p.stroke),name:p.name||p.label,
        layer:p.layer,author:p.author,note:p.note,number:p.number,style:p.mosaicStyle,omero:p.omero,
        waypoint:p.waypoint,waypoints:p.waypoints,qcRole:p.qcRole??p.qc_role};
      const parts=g.type.startsWith('Multi')?g.coordinates:[g.coordinates];
      invariant(Array.isArray(parts)&&parts.length,'Missing GeoJSON geometry.');
      for(const part of parts){
        invariant(Array.isArray(part),'Invalid GeoJSON coordinates.');
        if(g.type.endsWith('Polygon')){
          const [points,...holes]=part,hint=clean(p.shape).toLowerCase();
          const type=g.isEllipse?'ellipse':aliases.has(hint)||hint==='ellipse'||hint==='box'?hint:'polygon';
          add({...meta,type,points,holes})
        }else if(g.type.endsWith('Point'))add({...meta,type:'point',points:[part]});
        else add({...meta,type:part.length===2&&p.shape!=='Polyline'?'line':'polyline',points:part})
      }
    }
    return skipped
  }
  function parse(text,format){
    invariant(typeof text==='string'&&text.length<=maxBytes&&new TextEncoder().encode(text).length<=maxBytes,
      'Choose a geometry file up to 20 MiB.');
    text=text.replace(/^\uFEFF/,'');
    invariant(['csv','geojson','qupath'].includes(format),'Choose ROI CSV or GeoJSON.');
    const items=[];
    let vertices=0;
    function add(item){
      invariant(items.length<maxItems,'Use at most 10,000 ROIs.');
      const m=normalize(item,format!=='csv');
      vertices+=m.points.length+m.holes.reduce((sum,h)=>sum+h.length,0);
      invariant(vertices<=maxVertices,'Use at most 200,000 ROI vertices.');
      items.push(m)
    }
    const skipped=(format==='csv'?fromCSV:fromGeoJSON)(text,add)||0;
    return {items,skipped}
  }
  function outline(m){
    if(m.type==='polygon')return [m.points,...m.holes];
    const [[x,y],[u,v]]=m.points;
    if(m.type==='box')return [[[x,y],[u,y],[u,v],[x,v]]];
    return [Array.from({length:128},(_,i)=>{
      const a=i*Math.PI/64;
      return [(u+x+(u-x)*Math.cos(a))/2,(v+y+(v-y)*Math.sin(a))/2]
    })]
  }
  function csvLabel(s=''){
    if(/^\s*[=+@-]|^'/.test(s))s="'"+s;
    return '"'+s.replaceAll('"','""')+'"'
  }
  function stringify(items,format,mpp){
    invariant(['csv','geojson','qupath'].includes(format),'Choose ROI CSV or GeoJSON.');
    invariant(items.length&&items.length<=maxItems,'Choose 1 to 10,000 ROIs.');
    const csv=format==='csv',hasSource=items.some(m=>m.omero),hasViews=items.some(m=>m.waypoints?.length);
    const hasRoles=items.some(m=>m.qcRole&&m.qcRole!=='annotation'&&!isPath(m.type));
    const rows=['roi_id,waypoint,shape,name,category,color,ring,vertex,x,y,layer,author,note,number,length_px,length_um,style'+
      (hasSource?',omero':'')+(hasViews?',waypoints':'')+(hasRoles?',qc_role':'')];
    const features=[];
    let bytes=0;
    for(const [i,input] of items.entries()){
      const {type,points,holes,name,category,color,layer,author,waypoint,waypoints,note,number,style,omero,qcRole}=normalize(input);
      const shape=type==='box'?'Rectangle':type==='ellipse'?
        (Math.abs(points[1][0]-points[0][0]-points[1][1]+points[0][1])<1e-6?'Circle':'Oval'):
        type[0].toUpperCase()+type.slice(1);
      const path=isPath(type),line=path&&type!=='point';
      const length_px=line?points.reduce((d,[x,y],j)=>j?d+Math.hypot(x-points[j-1][0],y-points[j-1][1]):0,0):undefined;
      const length_um=line&&Number.isFinite(mpp)&&mpp>0?length_px*mpp:undefined;
      if(csv){
        const tail=[csvLabel(layer),csvLabel(author),csvLabel(note),number,length_px,length_um,style&&csvLabel(JSON.stringify(style))];
        if(hasSource)tail.push(omero&&csvLabel(JSON.stringify(omero)));
        if(hasViews)tail.push(waypoints&&csvLabel(JSON.stringify(waypoints)));
        if(hasRoles)tail.push(qcRole||'annotation');
        [points,...holes].forEach((ring,j)=>ring.forEach(([x,y],v)=>{
          const row=[i+1,waypoint,shape,csvLabel(name),csvLabel(category),color,j,v,x,y,...tail].join(',');
          bytes+=row.length+2;
          invariant(bytes<=maxBytes,'CSV exceeds 20 MiB. Choose fewer regions or use GeoJSON.');
          rows.push(row)
        }));
        continue
      }
      const geometry=path?{type:line?'LineString':'Point',coordinates:line?points:points[0]}:
        {type:'Polygon',coordinates:outline({type,points,holes}).map((ring,j)=>{
          if((signedArea(ring)>0)!==(j===0))ring.reverse();
          return [...ring,ring[0]]
        })};
      const properties={name,layer,author,category,color,shape,waypoint,waypoints,note,number,mosaicStyle:style,omero,length_px,length_um,qcRole};
      if(format==='qupath'){
        const rgb=color.slice(1).match(/../g).map(n=>parseInt(n,16));
        properties.objectType='annotation';properties.color=rgb;
        if(category!=='Unclassified')properties.classification={name:category,color:rgb};
        if(type==='ellipse')geometry.isEllipse=true
      }
      features.push({type:'Feature',geometry,properties})
    }
    const text=csv?rows.join('\r\n')+'\r\n':JSON.stringify({type:'FeatureCollection',features});
    invariant(new TextEncoder().encode(text).length<=maxBytes,'Export exceeds 20 MiB. Choose fewer regions.');
    return text
  }
  return {parse,stringify,normalize}
})();
