'use strict';
// A small level-of-detail cache in label coordinates. Hit tests always read
// full-resolution labels, independently of the current display sampling.
class LabelOverlay{
  constructor(reader,paint,onError,{overview=false}={}){
    this.reader=reader;this.paint=paint;this.onError=onError;
    // Each pane owns its queue and rendered tiles. The reader still shares
    // decoded TIFF blocks, with one background request to leave room for detail.
    this.overview=overview;
    this.parallel=overview?1:3;
    this.capacity=overview?16:100;
    this.tiles=new Map();this.epoch=0;this.active=0;this.queue=[];this.dead=false;
  }
  invalidate(){this.epoch++}
  destroy(){this.dead=true;this.queue=[];this.tiles.clear()}
  async labelAt(x,y){
    x=Math.floor(x);y=Math.floor(y);
    if(x<0||y<0||x>=this.reader.width||y>=this.reader.height)return 0;
    return (await this.reader.read(x,y,1,1))[0]
  }
  pump(){
    while(this.active<this.parallel&&this.queue.length&&!this.dead){
      const t=this.queue.shift();
      if(this.tiles.has(t.key))continue;
      this.tiles.set(t.key,t);this.active++;
      this.reader.read(t.x0,t.y0,t.x1-t.x0,t.y1-t.y0,t.step).then(ids=>{
        if(!this.dead){t.ids=ids;t.epoch=-1}
      }).catch(err=>{
        if(!this.dead&&!this.failed){this.failed=true;this.onError(err)}
        t.failed=true;
      }).finally(()=>{this.active--;if(!this.dead){this.pump();this.paint()}});
    }
  }
  // Depth 1 is the inner boundary of each individual cell, including both
  // sides of shared edges. Depths 2 and 3 allow a wider stroke and a dark
  // inner rim. Cache geometry independently of the gate, opacity and selection.
  contours(t){
    if(t.depth)return t.depth;
    const {ids,stride}=t,depth=t.depth=new Uint8Array(ids.length);
    for(let i=0;i<ids.length;i++){
      const id=ids[i];
      if(id&&(ids[i-stride]!==id||ids[i+stride]!==id||ids[i-1]!==id||ids[i+1]!==id||
              i%stride===0||i%stride===stride-1))depth[i]=1
    }
    for(let d=1;d<=2;d++)for(let i=0;i<ids.length;i++){
      if(ids[i]&&!depth[i]&&(depth[i-1]===d||depth[i+1]===d||
          depth[i-stride]===d||depth[i+stride]===d))depth[i]=d+1
    }
    return depth
  }
  gatePixels(t,settings,out,stroke){
    const {mode,selected,palette,visible,opacity,matched,positiveOnly}=settings;
    const {ids,nx,ny,ox,oy,stride}=t;
    const depth=mode==='fill'&&!selected.size?null:this.contours(t);
    const cache=new Map(),ink=[6,10,21],white=[255,255,255],gold=[255,226,101];
    const strong=255*opacity*(2-opacity),fill=mode==='fill',outline=mode==='outline';
    let last=-1,style;
    for(let y=0,j=0;y<ny;y++)for(let x=0;x<nx;x++,j+=4){
      const i=x+ox+(y+oy)*stride,id=ids[i];
      if(!id)continue;
      if(id!==last){
        last=id;style=cache.get(id);
        if(style===undefined){
          if(matched?.size&&!matched.has(id))settings.missing.add(id);
          if(selected.has(id))style={edge:white,line:255,color:gold,body:125,rim:215};
          else if(!visible||mode==='center'||!opacity)style=null;
          else{
            const gate=palette.category(id),positive=gate>0&&gate<4;
            if(positiveOnly&&!positive)style=null;
            else{
              const color=palette.bytes(id);
              // A fully opaque Fill is also the exact categorical label map.
              const body=fill?255*opacity*(positive?1:.2+.8*opacity**6):
                outline?0:opacity*(positive?84:gate===4?24:12);
              style={color,edge:color,body,line:fill?0:positive?strong:opacity*(gate===4?94:64),
                rim:!fill&&positive?opacity*174:0}
            }
          }
          cache.set(id,style)
        }
      }
      if(!style)continue;
      const d=depth?.[i];
      let color=style.color,alpha=style.body;
      if(style.line&&d&&d<=stroke){color=style.edge;alpha=style.line}
      else if(style.rim&&d===stroke+1){color=ink;alpha=style.rim}
      if(!alpha)continue;
      out[j]=color[0];out[j+1]=color[1];out[j+2]=color[2];out[j+3]=alpha
    }
  }
  renderTile(t,settings,stroke){
    const {mode,selected,palette,visible,opacity,matched}=settings;
    const {ids,nx,ny,ox,oy,stride}=t;
    const tile=t.canvas||(t.canvas=document.createElement('canvas'));
    tile.width=nx;tile.height=ny;
    const ctx=tile.getContext('2d'),image=ctx.createImageData(nx,ny),out=image.data;
    let last=-1,col,pick;
    if(stroke)this.gatePixels(t,settings,out,stroke);
    else for(let y=0;y<ny;y++)for(let x=0;x<nx;x++){
      const i=x+ox+(y+oy)*stride,id=ids[i];if(!id)continue;
      if(id!==last){
        last=id;pick=selected.has(id);
        col=pick?[255,226,101]:palette.bytes(id);
        if(matched&&matched.size&&!matched.has(id))settings.missing.add(id);
      }
      if(!pick&&(!visible||mode==='center'||opacity===0))continue;
      const edge=x+ox===0||x+ox===stride-1||ids[i-1]!==id||ids[i-stride]!==id||!ids[i+1]||!ids[i+stride]||
        (pick&&(ids[i+1]!==id||ids[i+stride]!==id));
      if(!pick&&mode==='outline'&&!edge)continue;
      const j=(y*nx+x)*4;
      out[j]=col[0];out[j+1]=col[1];out[j+2]=col[2];
      out[j+3]=pick?(edge?255:125):opacity*(mode==='both'&&!edge?106:255);
    }
    ctx.putImageData(image,0,0);t.epoch=this.epoch;t.stroke=stroke;
  }
  draw(ctx,view,g,settings){
    if(this.dead||(!settings.visible&&!settings.selected.size)||
       (settings.mode==='center'&&!settings.selected.size)){this.queue=[];return 0}
    const {width,height}=this.reader;
    let step=2**Math.max(0,Math.floor(Math.log2(Math.min(g.kx,g.ky)/view.scale)+.16));
    const [a,b]=g.mask(view.x,view.y),[c,d]=g.mask(view.x+view.w,view.y+view.h);
    if(this.overview){
      // Include partial tiles on both edges of a cropped story. The whole
      // overview has to stay resident while the locator moves.
      const spans=(start,end)=>Math.ceil(end/(384*step))-Math.floor(start/(384*step));
      while(spans(Math.max(g.x,a),Math.min(g.x+g.w,c))*
            spans(Math.max(g.y,b),Math.min(g.y+g.h,d))>this.capacity)step*=2
    }else{
      // Limit simultaneous tiles even on 4K displays and extreme rotations.
      while(Math.ceil(view.w*g.kx/(384*step))*Math.ceil(view.h*g.ky/(384*step))>90)step*=2
    }
    // Nearest-neighbor display can drop single-sample edges at fractional
    // zoom. Use two samples there and include the entire rim across seams.
    const stroke=settings.gateStyle?(view.scale*step<Math.max(g.kx,g.ky)?2:1):0;
    const size=384*step,halo=3*step,queue=[],needed=new Set();
    let waiting=0;
    ctx.save();ctx.scale(1/g.kx,1/g.ky);ctx.translate(-g.x,-g.y);
    ctx.beginPath();ctx.rect(g.x,g.y,g.w,g.h);ctx.clip();ctx.imageSmoothingEnabled=false;
    for(let y=Math.floor(Math.max(g.y,b)/size)*size;y<Math.min(g.y+g.h,d);y+=size)
      for(let x=Math.floor(Math.max(g.x,a)/size)*size;x<Math.min(g.x+g.w,c);x+=size){
        const key=[x,y,step].join(':');needed.add(key);
        const t=this.tiles.get(key);
        if(!t){
          const x0=Math.max(0,x-halo),y0=Math.max(0,y-halo),x1=Math.min(width,x+size+halo),y1=Math.min(height,y+size+halo);
          const nx=Math.ceil(Math.min(size,width-x)/step),ny=Math.ceil(Math.min(size,height-y)/step);
          queue.push({key,x0,y0,x1,y1,step,nx,ny,ox:(x-x0)/step,oy:(y-y0)/step,stride:Math.ceil((x1-x0)/step)});
          waiting++;continue;
        }
        if(t.failed)continue;
        if(!t.ids){waiting++;continue}
        this.tiles.delete(key);this.tiles.set(key,t);
        if(t.epoch!==this.epoch||t.stroke!==stroke)this.renderTile(t,settings,stroke);
        ctx.drawImage(t.canvas,x,y,t.nx*step,t.ny*step);
      }
    ctx.restore();
    this.queue=queue;this.pump();
    for(const [key,t] of this.tiles){
      if(this.tiles.size<=this.capacity)break;
      if(!needed.has(key)&&(t.ids||t.failed))this.tiles.delete(key);
    }
    return waiting;
  }
}
