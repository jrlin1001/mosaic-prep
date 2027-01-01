'use strict';
// A single registered pixel grid per section, independent of the visible
// channel group, camera, cell filters and viewer contrast.
const ImageSurvey=(()=>{
  const dna=name=>/(?:^|[^a-z])(?:dna|dapi|hoechst)(?=$|[^a-z])/i.test(name);
  const isDNA=c=>c.kind!=='rgb'&&dna(c.name);
  const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
  function sampleGrid(image,r,count,resolution){
    const b=r?RoiGeometry.bounds(r.points):{x:0,y:0,u:image.width,v:image.height};
    const x=Math.max(0,Math.floor(b.x)),y=Math.max(0,Math.floor(b.y));
    const w=Math.min(image.width,Math.ceil(b.u))-x,h=Math.min(image.height,Math.ceil(b.v))-y;
    if(w<=0||h<=0)throw Error('No overlap with this image.');
    const limit=Math.min(524288,Math.floor(8388608/count));
    let step=Math.max(1,Math.ceil(Math.sqrt(w*h/limit)),resolution==='preview'?4:1);
    while(Math.ceil(w/step)*Math.ceil(h/step)>limit)step++;
    return {x,y,w,h,step,original:resolution==='original',cols:Math.ceil(w/step),rows:Math.ceil(h/step)}
  }

  // The label image can have a different scale in each direction. Read
  // bounded rectangles in label coordinates, including partial edge blocks.
  async function restrictMask(mask,grid,{reader,g},signal){
    const {x,y,cols,rows,step}=grid;
    const X=Array.from({length:cols},(_,j)=>Math.min(g.x+g.w-1,Math.floor(g.x+(x+j*step+.5)*g.kx)));
    const Y=Array.from({length:rows},(_,i)=>Math.min(g.y+g.h-1,Math.floor(g.y+(y+i*step+.5)*g.ky)));
    for(let i=0;i<rows;){
      let end=i+1;
      while(end<rows&&Y[end]-Y[i]<1024)end++;
      for(let j=0;j<cols;){
        signal.throwIfAborted();
        let right=j+1;
        while(right<cols&&X[right]-X[j]<1024)right++;
        const w=X[right-1]-X[j]+1,h=Y[end-1]-Y[i]+1;
        const labels=await reader.read(X[j],Y[i],w,h);
        for(let v=i;v<end;v++)for(let u=j;u<right;u++)
          if(!labels[(Y[v]-Y[i])*w+X[u]-X[j]])mask[v*cols+u]=0;
        j=right
      }
      i=end
    }
  }

  // Keep a small, aligned preview for re-windowing and pair inspection.
  // Statistics always use the larger grid, never these preview pixels.
  function preview(values,mask,g,size){
    const scale=Math.min(1,size/Math.max(g.cols,g.rows));
    const w=Math.max(1,Math.round(g.cols*scale)),h=Math.max(1,Math.round(g.rows*scale));
    const pixels=new Float32Array(w*h);
    for(let i=0;i<h;i++)for(let j=0;j<w;j++){
      const k=Math.floor((i+.5)*g.rows/h)*g.cols+Math.floor((j+.5)*g.cols/w);
      pixels[i*w+j]=mask[k]?values[k]:NaN
    }
    return {w,h,pixels}
  }
  function histogram(values,mask,bits){
    const hist=Array(64).fill(0),max=Math.log(2**bits);
    for(let i=0;i<values.length;i++)if(mask[i]&&Number.isFinite(values[i]))
      hist[Math.min(63,Math.floor(64*Math.log1p(values[i])/max))]++;
    return hist
  }
  const count=mask=>mask.reduce((sum,x)=>sum+x,0);
  function threshold(values,bits,area){
    const v=values.slice();
    for(let i=0;i<v.length;i++)if(!area[i])v[i]=NaN;
    return ImageStats.tissue(v,bits)
  }
  async function measure(source,r,config,signal,progress){
    const {image,slide,active}=source;
    const qc=image.qc;
    if(!qc)throw Error('This image has no readable pixels.');
    const channels=qc.channels.map((c,index)=>({...c,index})).filter(c=>!config.names||config.names.has(c.name));
    if(!channels.length)throw Error('No matching channels.');
    const g=sampleGrid(image,r,channels.length,config.resolution);
    const {cols,rows,step}=g,area=new Uint8Array(cols*rows).fill(1);
    if(r){
      const inside=RoiGeometry.inclusionTest(r);
      for(let i=0;i<rows;i++)for(let j=0;j<cols;j++)
        area[i*cols+j]=+inside(g.x+j*step+.5,g.y+i*step+.5)
    }
    const total=count(area),mask=area.slice();
    if(!total)throw Error('No sampled pixel centers in this region.');
    const roi=r?.name||'',label=slide+' · '+(roi||'Whole slide');
    const region={slide,active,roi,label,g,total,width:image.width,height:image.height,mpp:image.mpp,
      channels,format:image.format,pairs:[],cycles:[],filter:config.filter,scope:r?'roi':'slide'};
    const planes=new Map();
    async function read(index){
      if(!planes.has(index)){
        progress(label+' · '+qc.channels[index].name);
        await tick();signal.throwIfAborted();
        const values=await qc.read(index,g,signal);
        if(values.length!==area.length)throw Error('Unexpected pixel grid.');
        planes.set(index,values)
      }
      return planes.get(index)
    }
    if(config.filter==='mask'){
      if(!active||!source.reader)throw Error('Segmentation requires the current slide with a label mask.');
      await restrictMask(mask,g,source,signal);
      region.filterName=source.mask+' labels'
    }
    if(config.filter==='tissue'){
      let ref=config.ref?qc.channels.findIndex(c=>c.name===config.ref):qc.channels.findIndex(isDNA);
      if(ref<0&&config.ref)throw Error('Missing reference '+config.ref+'.');
      if(ref<0)ref=0;
      const c=qc.channels[ref],cut=threshold(await read(ref),c.bits,area);
      region.filterName=c.name+(cut.threshold==null?' · no foreground':' > '+cut.threshold);
      mask.set(cut.mask)
    }
    region.included=count(mask);
    for(const c of channels){
      const values=await read(c.index);
      c.factor=values.factor||1;
      c.stats=ImageStats.summarize(values,c.bits,mask,cols);
      c.key=JSON.stringify([c.name,c.kind,c.bits]);
      c.preview=preview(values,mask,g,config.thumbSize);
      c.logHist=histogram(values,mask,c.bits);
      c.tiles=ImageStats.tiles(values,c.bits,mask,cols);
      const medians=c.tiles.cells.map(t=>t.median).filter(Number.isFinite);
      c.tileSpread=medians.length>=2?Math.max(...medians)-Math.min(...medians):null;
      if(isDNA(c)){
        const cut=threshold(values,c.bits,area);
        c.threshold=cut.threshold;
        c.foreground=cut.threshold==null?null:count(cut.mask)/total
      }
    }
    for(let i=0;i<channels.length;i++){
      signal.throwIfAborted();await tick();
      const a=channels[i],v=planes.get(a.index),row=[];
      for(let j=0;j<channels.length;j++){
        const b=channels[j];
        row.push(j<i?region.pairs[j][i]:ImageStats.pearson(v,planes.get(b.index),mask))
      }
      region.pairs.push(row)
    }
    const first=channels.findIndex(isDNA);
    if(first>=0)channels.forEach((c,j)=>{
      if(j<=first||!isDNA(c))return;
      const a=channels[first],pair=region.pairs[first][j],base=a.stats.p50;
      region.cycles.push({a,c,pair,ratio:base>0&&c.stats.p50!=null?c.stats.p50/base:null,
        delta:c.foreground==null||a.foreground==null?null:c.foreground-a.foreground})
    });
    return region
  }

  // Only compare whole slides measured at the same sampling scale.
  // ROIs from the same sample are not independent replicates.
  function compareSlides(sections){
    const groups=new Map();
    for(const r of sections)if(r.scope==='slide')for(const c of r.channels){
      const key=JSON.stringify([c.key,r.mpp||0,r.g.step,c.factor]);
      if(!groups.has(key))groups.set(key,[]);
      groups.get(key).push(c)
    }
    for(const group of groups.values()){
      const scores=ImageStats.robustScores(group.map(c=>c.stats.p50));
      group.forEach((c,i)=>{c.stats.batchScore=scores[i]})
    }
  }
  async function run(current,files,config,signal,progress){
    const sections=[],warnings=[],used=new Set();
    const inputs=[...(current?[null]:[]),...files];
    if(!inputs.length)throw Error('Select the current slide or add local files.');
    if(files.length&&config.filter==='mask')throw Error('Use segmentation on the current slide alone. Added slides have no linked masks.');
    let budget=0;
    slides: for(const file of inputs){
      signal.throwIfAborted();
      try{
        progress('Opening '+(file?.name||current.image.title)+'…');
        const image=file?await MosaicSources.open(file):current.image;
        const title=image.title||file?.name||'Slide';
        let slide=title;
        for(let n=2;used.has(slide);n++)slide=title+' ('+n+')';
        used.add(slide);
        const rois=file?(image.storyRois?.items||[]).filter(RoiGeometry.isArea):current.rois;
        const areas=config.scope==='rois'?[]:[null];
        if(config.scope!=='slide'){
          if(!rois.length)warnings.push(slide+' · No '+(file?'embedded':'checked')+' area ROIs.');
          areas.push(...rois)
        }
        const thumbSize=Math.max(96,Math.min(336,Math.floor(Math.sqrt(24e6/
          (inputs.length*Math.max(1,areas.length)*Math.max(1,image.qc?.channels.length||1))))));
        for(const r of areas){
          try{
            const section=await measure(file?{image,slide,active:false}:{...current,slide,active:true},r,
              {...config,thumbSize},signal,progress);
            budget+=section.channels.reduce((s,c)=>s+c.preview.pixels.length,0);
            if(budget>48e6)throw Error('Report preview memory limit reached. Run smaller batches.');
            sections.push(section)
          }catch(e){
            signal.throwIfAborted();
            warnings.push(slide+' · '+(r?.name||'Whole slide')+' · '+e.message);
            if(budget>48e6)break slides
          }
        }
      }catch(e){signal.throwIfAborted();warnings.push(file?.name+' · '+e.message)}
    }
    if(!sections.length)throw Error(warnings.join(' ')||'No slides to analyze.');
    compareSlides(sections);
    return {sections,warnings}
  }
  return {run}
})();
