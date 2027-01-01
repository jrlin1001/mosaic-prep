// Temporary linked cursors live outside the image and plot canvases. Hovering
// never redraws a mask, changes the selection, or reports a new API state.
'use strict';
function createCellHover({el,get,hasPoint,pos,transform,cancelHit}){
  const field=el('field'),mini=el('overview'),plot=el('plot'),gate=el('gateScatter');
  const tip=document.createElement('div'),rings=new Map(),indexes=new WeakMap();
  tip.id='cellInspector';tip.hidden=true;tip.setAttribute('role','tooltip');
  document.body.append(tip);
  const toggle=el('toggleInspector'),preference='mosaicData.inspector';
  let enabled=false;
  function setInspector(on){
    enabled=on;
    toggle.setAttribute('aria-pressed',String(on));
    toggle.title=(on?'Hide':'Show')+' floating cell inspector';
    if(!on)tip.hidden=true
  }
  // Remember only the toggle in this tab. Storage can be disabled in private windows.
  try{setInspector(sessionStorage.getItem(preference)==='on')}catch{setInspector(false)}
  toggle.onclick=()=>{
    setInspector(!enabled);
    try{sessionStorage.setItem(preference,enabled?'on':'off')}catch{}
  };
  for(const canvas of [field,mini,plot,gate]){
    const ring=document.createElement('i');
    ring.className='hoverRing';ring.hidden=true;
    ring.id=canvas.id+'Hover';ring.setAttribute('aria-hidden','true');
    canvas.after(ring);rings.set(canvas,ring)
  }

  // The data arrays are replaced whenever a plot's display mapping changes.
  // Index once per mapping, in CSS pixels, including clamped edge points.
  function lookup(list){
    if(indexes.has(list))return indexes.get(list);
    const byId=new Map(),bins=new Map();
    const bin=(i,j)=>i+65536*j;
    for(const p of list){
      byId.set(p.id,p);
      const k=bin(Math.floor(p.x/16),Math.floor(p.y/16));
      if(!bins.has(k))bins.set(k,[]);
      bins.get(k).push(p)
    }
    function nearest(x,y){
      let best=7*7,point;
      for(let i=Math.floor((x-7)/16);i<=Math.floor((x+7)/16);i++)
        for(let j=Math.floor((y-7)/16);j<=Math.floor((y+7)/16);j++){
          const cluster=bins.get(bin(i,j));if(!cluster)continue;
          for(const p of cluster){
            const d=(x-p.x)**2+(y-p.y)**2;
            if(d<best){best=d;point=p}
          }
        }
      return point
    }
    const index={byId,nearest};indexes.set(list,index);return index
  }
  function number(x){
    if(!Number.isFinite(x))return '—';
    return Math.abs(x)>=1e6||x!==0&&Math.abs(x)<.001?x.toExponential(2):String(+x.toFixed(3))
  }
  function describe(state,row,note){
    const {table,editor,scatter,gating,matched}=state;
    const preview=gating?editor.preview():null;
    const rules=[preview?.x,preview?.y].filter(Boolean);
    const axes=scatter?[el('xCol').value,el('yCol').value]:gating?[editor.axes().x,editor.axes().y]:[];
    const color=el('color').value;
    const active=[...axes,table.binary.get(color)?.marker||color,...matched.links.map(l=>l.value)];
    const markers=[...new Set(active.filter(k=>table.numeric.includes(k)))].slice(0,axes.length?2:4);
    if(!markers.length)markers.push(...GateData.markers(table).slice(0,4));
    tip.replaceChildren();
    const add=(tag,text,cls)=>{
      const node=document.createElement(tag);
      node.textContent=text;if(cls)node.className=cls;
      tip.append(node);return node
    };
    add('strong','Cell '+row[table.key]);
    if(preview&&!editor.applied())add('span','Preview','hoverPreview');
    if(table.cols.includes(color)&&color!==table.key&&!table.numeric.includes(color)&&!table.binary.has(color))
      add('span',color+' · '+(row[color]??'—'),'hoverNote');
    if(state.umap){
      for(const k of axes)add('span',k+' · '+number(row[k]),'hoverNote');
      if(color&&!axes.includes(color)&&table.numeric.includes(color))add('span',color+' · '+number(row[color]),'hoverNote')
    }else if(markers.length){
      for(const label of ['Marker','Raw','ln(x)','Gate'])add('small',label);
      for(const k of markers){
        const value=GateData.status(table,k,row);
        const rule=rules.find(r=>r.marker===k);
        const call=table.binary.has(k)?k:[...table.binary].find(([,d])=>d.marker===k)?.[0];
        const result=rule&&!rule.imported?GateMath.call(value,rule):call?GateData.status(table,call,row):undefined;
        add('span',k,'hoverMarker');
        add('span',number(value));add('span',value>0?number(Math.log(value)):'—');
        const badge=add('b',result===1?'+':result===0?'−':result===null?'?':'·');
        if(result===0||result===1)badge.dataset.call=result
      }
    }
    if(note)add('span',note,'hoverNote')
  }
  function hide(){
    tip.hidden=true;
    for(const ring of rings.values())ring.hidden=true
  }
  function mark(canvas,x,y,size){
    const ring=rings.get(canvas);
    ring.style.left=x+'px';ring.style.top=y+'px';
    ring.style.width=ring.style.height=size+'px';ring.hidden=false
  }
  function show(canvas,id,pointerX,pointerY,state){
    const {table,image,g,z,scatter,gating,editor,points}=state;
    const row=table.index.get(id);
    if(!row||!image){hide();return}
    const chart=scatter?plot:gating&&editor.axes().two?gate:null;
    const point=chart?.clientWidth&&lookup(scatter?points:editor.hoverPoints()).byId.get(id);
    let note='';
    hide();
    if(point)mark(chart,point.x,point.y,14);
    if(canvas===field&&chart?.clientWidth&&!point)note='Outside the plotted data';
    if(hasPoint(row)){
      const [u,v]=pos(row),p=transform().transformPoint({x:u,y:v});
      if(g.contains(row[table.xi]+.5,row[table.yi]+.5)){
        if(p.x>=0&&p.y>=0&&p.x<field.clientWidth&&p.y<field.clientHeight){
          const radius=Math.sqrt(Math.max(0,Number(row.Area)||0)/Math.PI)*z/g.kx;
          mark(field,p.x,p.y,clamp(2*radius+6,18,64))
        }else if(canvas!==field)note='Outside the detail view';
        if(mini.clientWidth){
          const w=mini.clientWidth,h=mini.clientHeight,k=Math.min(w/image.width,h/image.height);
          mark(mini,w/2+(u-image.width/2)*k,h/2+(v-image.height/2)*k,12)
        }
      }else if(canvas!==field)note='Outside this image'
    }else if(canvas!==field)note='No cell coordinates';
    if(!enabled)return;
    if(tip.dataset.id!==String(id)||tip.dataset.note!==note){
      describe(state,row,note);
      tip.dataset.id=id;tip.dataset.note=note
    }
    tip.hidden=false;
    // Prefer the source pane, flipping at its edges before crossing into
    // the linked view. Leave the point under the cursor unobstructed.
    const box=canvas.getBoundingClientRect();
    function place(at,size,lo,hi,limit){
      const a=at+18,b=at-size-18;
      const start=a+size<=hi-4? a : b>=lo+4? b : a+size<=limit-6? a : b;
      return clamp(start,6,Math.max(6,limit-size-6))
    }
    tip.style.left=place(pointerX,tip.offsetWidth,box.left,box.right,innerWidth)+'px';
    tip.style.top=place(pointerY,tip.offsetHeight,box.top,box.bottom,innerHeight)+'px'
  }
  let frame=0;
  function clear(){
    cancelHit();cancelAnimationFrame(frame);frame=0;
    hide();delete tip.dataset.id
  }
  for(const canvas of [plot,gate]){
    canvas.addEventListener('pointermove',e=>{
      if(e.buttons||e.pointerType==='touch')return;
      const {offsetX:x,offsetY:y,clientX,clientY}=e;
      cancelAnimationFrame(frame);
      frame=requestAnimationFrame(()=>{
        frame=0;
        const state=get();
        const list=canvas===plot?state.points:state.editor.hoverPoints();
        const p=lookup(list).nearest(x,y);
        if(p)show(canvas,p.id,clientX,clientY,state);else hide()
      })
    })
  }
  for(const canvas of [field,plot,gate])canvas.addEventListener('pointerleave',clear);
  for(const type of ['pointerdown','pointercancel','keydown','wheel','scroll','resize','blur'])
    window.addEventListener(type,clear,{capture:true,passive:true});
  return {clear,tissue:(id,x,y)=>show(field,id,x,y,get())}
}
