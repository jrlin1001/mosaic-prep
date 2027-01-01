'use strict';
// The embedding is already computed. Keep both axes signed and use the same
// distance per screen pixel on the initial view, regardless of pane shape.
const Embedding=(()=>{
  const labels={umap:'UMAP',tsne:'t-SNE'};
  function pairs(numeric){
    const names=new Map();
    for(const key of numeric){
      const n=normal(key).replace(/^x(?=umap|tsne)/,'');
      if(!/^(umap|tsne)[012xy]$/.test(n))continue;
      names.set(n,names.has(n)?null:key)
    }
    function axes(method){
      for(const suffixes of [['1','2'],['0','1'],['x','y']]){
        const pair=suffixes.map(n=>names.get(method+n));
        if(pair.every(Boolean))return pair
      }
      return null
    }
    return {umap:axes('umap'),tsne:axes('tsne')}
  }
  const cache=new WeakMap();
  function domain(table,x,y,width,height){
    let bounds=cache.get(table);
    if(!bounds||bounds.x!==x||bounds.y!==y){
      bounds={x,y,x0:Infinity,x1:-Infinity,y0:Infinity,y1:-Infinity};
      for(const row of table.rows){
        const a=row[x],b=row[y];
        if(!Number.isFinite(a)||!Number.isFinite(b))continue;
        bounds.x0=Math.min(a,bounds.x0);bounds.x1=Math.max(a,bounds.x1);
        bounds.y0=Math.min(b,bounds.y0);bounds.y1=Math.max(b,bounds.y1)
      }
      cache.set(table,bounds)
    }
    const {x0,x1,y0,y1}=bounds;
    if(!Number.isFinite(x0))return [table.ranges.get(x),table.ranges.get(y)];
    const units=1.07*(Math.max((x1-x0)/width,(y1-y0)/height)||1/Math.min(width,height));
    const range=(center,length)=>[center-length*units/2,center+length*units/2];
    return [range((x0+x1)/2,width),range((y0+y1)/2,height)]
  }
  function annotation(table,columns){
    const fields=columns.filter(k=>!/^x?(umap|tsne)/.test(normal(k)));
    return fields.find(k=>/^(celltypes?|phenotypes?|clusters?|leiden|louvain|annotation)$/i.test(normal(k)))||
      fields.find(k=>!table.numeric.includes(k))||fields[0]
  }
  return {labels,pairs,domain,annotation}
})();
