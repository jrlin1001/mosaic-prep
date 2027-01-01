/* Mosaic Viewer stores both axes in unrotated image heights. Convert once to
   story pixels. The same registration used for drawn ROIs handles the source
   crop, downsampling and centroid lookup later. */
'use strict';
const RoiStory=(()=>{
  const paths=['point','line','polyline'];
  const text=(s,max=512)=>typeof s==='string'?s.trim().slice(0,max):'';
  const color=s=>typeof s==='string'&&/^#[0-9a-f]{6}$/i.test(s)?s.toLowerCase():'';
  const list=v=>Array.isArray(v)?v:[];
  function palette(exhibit){
    const colors=new Map([['Unclassified','#ffe261'],['Tumor','#ff6484'],['Stroma','#55d6bf'],
      ['Immune','#70baff'],['Necrosis','#c79aff']]);
    for(const c of list(exhibit.MosaicCategories)){
      if(text(c?.name)&&color(c.color))colors.set(text(c.name,160),color(c.color))
    }
    return colors
  }
  // Use the same shape validation as CSV and GeoJSON. A bad annotation must
  // not prevent the image or its other valid annotations from opening.
  function shape(type,raw,meta,height,colors){
    const pixels=ring=>ring.map(p=>{
      invariant(Array.isArray(p)&&p.length===2&&p.every(Number.isFinite),'Invalid story vertex.');
      return [p[0]*height,p[1]*height]
    });
    if(!Array.isArray(raw)||raw.length>200000)return null;
    try{
      const o=meta?.omero;
      const category=text(meta?.category,160)||text(o?.originalCategory,160)||'Unclassified';
      // Slideport keeps the individual stroke unless a user reclassifies the shape.
      const original=!o?.originalCategory||o.originalCategory===category;
      const stroke=original&&(color(o?.stroke)||color(o?.fill));
      return RoiExchange.normalize({type,points:pixels(raw),holes:(meta?.holes??[]).map(pixels),
        name:text(meta?.name)||text(o?.label),category,layer:meta?.layer,author:meta?.author,qcRole:meta?.qcRole,
        color:color(meta?.ink)||color(meta?.color)||stroke||colors.get(category),
        style:paths.includes(type)?meta:undefined,note:meta?.note,number:meta?.number,omero:o})
    }catch{return null}
  }
  function ordered(marks,order){
    // The waypoint stores each kind separately. Newer viewers also save the
    // drawing sequence. Fall back to file order for incomplete legacy lists.
    if(!Array.isArray(order)||marks.includes(null))return marks;
    const types=order.filter(t=>t!=='arrow');
    if(types.length!==marks.length)return marks;
    const groups=new Map();
    for(let i=marks.length-1;i>=0;i--){
      const m=marks[i];
      if(!groups.has(m.type))groups.set(m.type,[]);
      groups.get(m.type).push(m)
    }
    const result=types.map(t=>groups.get(t)?.pop());
    return result.every(Boolean)?result:marks
  }
  function read(exhibit,height){
    const result={items:[],skipped:0,duplicates:0},colors=palette(exhibit);
    const views=list(exhibit.Stories).flatMap(s=>list(s?.Waypoints));
    if(!views.length&&exhibit.FirstViewport)views.push(exhibit.FirstViewport);
    const seen=new Map();
    let count=0;
    for(const [i,w] of views.entries()){
      if(!w)continue;
      const waypoint=i+1,marks=[],occurrences=new Map();
      const entries=v=>{
        if(v!=null&&!Array.isArray(v))result.skipped++;
        return list(v)
      };
      const fields=w.MosaicRegionInfo;
      const boxes=w.Overlays??(w.Overlay?[w.Overlay]:[]);
      entries(boxes).forEach((r,j)=>{
        if(r?.x===-100&&r.y===-100)return; // Empty legacy Minerva overlay.
        if(!r||![r.x,r.y,r.width,r.height].every(Number.isFinite)||r.width<=0||r.height<=0){
          result.skipped++;return
        }
        marks.push(shape('box',[[r.x,r.y],[r.x+r.width,r.y+r.height]],fields?.box?.[j],height,colors))
      });
      entries(w.MosaicEllipses).forEach((r,j)=>marks.push(shape('ellipse',
        [[r?.x,r?.y],[r?.u,r?.v]],fields?.ellipse?.[j],height,colors)));
      entries(w.MosaicPolygons).forEach((p,j)=>marks.push(shape('polygon',p,fields?.polygon?.[j],height,colors)));
      for(const p of entries(w.MosaicPaths)){
        marks.push(paths.includes(p?.type)?shape(p.type,p.points,p,height,colors):null)
      }
      for(const a of entries(w.Arrows)){
        // Earlier Slideport stories tagged open vectors as arrows. Ordinary
        // narrative arrows and text labels have no region geometry.
        const o=a?.MosaicVector;
        if(!paths.includes(o?.kind)){result.skipped++;continue}
        marks.push(shape(o.kind,o.vertices,{name:a.MosaicName,layer:a.MosaicLayer,author:a.MosaicAuthor,
          category:a.MosaicCategory,omero:o,marker:'dot',size:4,weight:o.width,
          opacity:Number.isFinite(o.alpha)?o.alpha*100:100,head:o.end},height,colors))
      }
      for(const item of ordered(marks,w.MosaicMarkOrder)){
        if(!item){result.skipped++;continue}
        if(item.omero&&exhibit.OMEROImageID!=null){
          const id=exhibit.OMEROImageID;
          if(typeof id==='string'||Number.isSafeInteger(id))item.omero.image=String(id).slice(0,100)
        }
        // Compare geometry and labels, style, holes and source metadata. Match
        // one copy per waypoint, retaining repeated marks on the same view.
        const key=JSON.stringify(item),n=occurrences.get(key)||0;
        occurrences.set(key,n+1);
        const copies=seen.get(key)||[];
        if(copies[n]){
          copies[n].waypoints.push(waypoint);
          result.duplicates++;
          continue
        }
        const size=item.holes.reduce((sum,h)=>sum+h.length,item.points.length);
        if(result.items.length>=10000||count+size>200000){result.skipped++;continue}
        count+=size;
        item.waypoint=waypoint;item.waypoints=[waypoint];
        copies.push(item);seen.set(key,copies);
        result.items.push(item)
      }
    }
    return result
  }
  return {read}
})();
