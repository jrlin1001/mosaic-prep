/* A fixed, unrotated whole-image view. Cache the active image and annotation
   layers so only the locator moves when the detail camera changes. */
'use strict';
function createOverview({el,onMove,onZoom,redraw,reportSoon,renderLayers,onClose}){
  const panel=el('overviewPanel'),canvas=el('overview');
  const context=canvas.getContext('2d',{alpha:false});
  const layer=document.createElement('canvas'),bg=layer.getContext('2d',{alpha:false});
  let scene=null,signature='',bounds=null,dragId=null;

  function status(message,busy=false){
    canvas.setAttribute('aria-busy',String(busy));
    el('overviewStatus').textContent=message;
    el('overviewStatus').hidden=!message
  }
  function invalidate(){signature=''}
  function toggle(){
    panel.hidden=!panel.hidden;
    el('splitView').setAttribute('aria-pressed',String(!panel.hidden));
    if(panel.hidden){dragId=null;bounds=null;scene=null;signature='';onClose()}
    redraw();reportSoon()
  }
  el('splitView').onclick=toggle;
  new ResizeObserver(redraw).observe(canvas);

  function draw(image,mix,group,inverse,w,h,focused,raw){
    if(panel.hidden||!canvas.clientWidth||!canvas.clientHeight)return;
    const width=canvas.clientWidth,height=canvas.clientHeight;
    const ratio=Math.min(devicePixelRatio||1,2);
    const W=Math.round(width*ratio),H=Math.round(height*ratio);
    const k=Math.min(width/image.width,height/image.height);
    const x=(width-image.width*k)/2,y=(height-image.height*k)/2;
    bounds={x,y,k,image};
    if(el('overviewGroup').textContent!==group)el('overviewGroup').textContent=group;
    const key=JSON.stringify([W,H,width,height,mix,focused,raw]);
    if(image!==scene||key!==signature){
      scene=image;signature=key;
      if(layer.width!==W||layer.height!==H){
        layer.width=canvas.width=W;layer.height=canvas.height=H
      }
      bg.setTransform(1,0,0,1,0,0);
      bg.fillStyle=focused?'#080808':'#05060a';bg.fillRect(0,0,W,H);
      bg.setTransform(k*ratio,0,0,k*ratio,x*ratio,y*ratio);
      const view={x:0,y:0,w:image.width,h:image.height,scale:k};
      bg.save();
      if(focused)bg.filter='grayscale(1)';
      const result=image.drawOverview(bg,{...view,scale:k*ratio},mix,()=>{
        if(scene===image){invalidate();redraw()}
      });
      bg.restore();
      const waiting=result.waiting+renderLayers(bg,view);
      if(result.missing)status(image.overviewError||'Some overview tiles are unavailable.');
      else status(waiting?'Loading overview…':'',!!waiting)
    }
    context.setTransform(1,0,0,1,0,0);
    context.drawImage(layer,0,0);
    // Project all four corners, rather than the bounding box used for tile
    // reads. This preserves the true footprint at rotated/flipped waypoints.
    const path=new Path2D();
    for(const [u,v] of [[0,0],[w,0],[w,h],[0,h]]){
      const p=inverse.transformPoint({x:u,y:v});
      path.lineTo(x+p.x*k,y+p.y*k)
    }
    path.closePath();
    context.save();
    context.setTransform(ratio,0,0,ratio,0,0);
    context.beginPath();context.rect(x,y,image.width*k,image.height*k);context.clip();
    context.lineWidth=4;context.strokeStyle='#060a11b8';context.stroke(path);
    context.lineWidth=1.8;context.strokeStyle='#71f4d4';context.stroke(path);
    context.restore()
  }

  function move(e,clampOutside=false){
    if(!bounds)return false;
    const {x,y,k,image}=bounds,box=canvas.getBoundingClientRect();
    const u=(e.clientX-box.left-x)/k,v=(e.clientY-box.top-y)/k;
    if(!clampOutside&&(u<0||u>image.width||v<0||v>image.height))return false;
    onMove(u,v);
    return true
  }
  canvas.onpointerdown=e=>{
    if(e.button||!e.isPrimary||!move(e))return;
    dragId=e.pointerId;canvas.setPointerCapture(dragId)
  };
  canvas.onpointermove=e=>{if(dragId===e.pointerId)move(e,true)};
  canvas.onpointerup=canvas.onlostpointercapture=canvas.onpointercancel=e=>{
    if(dragId===e.pointerId)dragId=null
  };
  canvas.onwheel=e=>{e.preventDefault();if(move(e))onZoom(e.deltaY)};
  canvas.onkeydown=e=>{
    const step={ArrowUp:[0,-1],ArrowDown:[0,1],ArrowRight:[1,0],ArrowLeft:[-1,0]}[e.key];
    if(!step||!bounds)return;
    e.preventDefault();e.stopPropagation();
    const {width,height}=bounds.image,f=e.shiftKey ? .1 : .02;
    onMove(step[0]*width*f,step[1]*height*f,true)
  };

  const panes=createPaneLayout(el);
  return {draw,invalidate,layout:panes.layout,visible:()=>!panel.hidden,
    reset(){
      if(panel.hidden)toggle();
      panes.reset()
    }
  }
}

// Each separator sizes one pane. Store the requested dimensions separately
// for each layout so shrinking the window needn't discard a preferred size.
function createPaneLayout(el){
  const work=el('work'),gates=el('gates');
  const preferences=new Map();
  let tall=false;
  const clamp=(n,min,max)=>Math.max(min,Math.min(max,n));

  function splitter(id,label,parent){
    const handle=el(id)||document.createElement('div');
    if(parent)parent.append(handle);
    handle.id=id;
    handle.className='splitter';
    handle.tabIndex=0;
    handle.setAttribute('role','separator');
    let spec,drag=null;
    function change(value){
      if(value===null)preferences.delete(spec.key);
      else preferences.set(spec.key,clamp(value,spec.min,spec.max));
      if(id==='sidebarDivider')sizeSidebar();
      layout(tall)
    }
    handle.onpointerdown=e=>{
      if(e.button||!e.isPrimary||!spec)return;
      e.preventDefault();
      drag={...spec,id:e.pointerId,origin:e[spec.coord]};
      handle.setPointerCapture(e.pointerId)
    };
    handle.onpointermove=e=>{
      if(drag?.id!==e.pointerId||drag.key!==spec.key)return;
      change(drag.value+(e[drag.coord]-drag.origin)*drag.factor)
    };
    handle.onpointerup=handle.onpointercancel=handle.onlostpointercapture=e=>{
      if(drag?.id===e.pointerId)drag=null
    };
    handle.ondblclick=()=>change(null);
    handle.onkeydown=e=>{
      if(!spec)return;
      const step=spec.coord==='clientX'?{ArrowLeft:-1,ArrowRight:1}:{ArrowUp:-1,ArrowDown:1};
      const n=e.key in step?spec.value+step[e.key]*spec.step:
        {Home:spec.min,End:spec.max,Enter:null}[e.key];
      if(n!==undefined){e.preventDefault();e.stopPropagation();change(n)}
    };

    // A negative factor sizes the pane on the right or below the handle.
    return (key,axis,min,initial,max,factor=1,name=label)=>{
      max=Math.max(min,max);
      const value=clamp(preferences.get(key)??initial,min,max);
      const percent=id==='divider'||id==='heightDivider';
      spec={key,min,max,value,factor,coord:axis==='x'?'clientX':'clientY',
        step:Math.sign(factor)*(percent?2:16)};
      handle.title='Drag to resize '+name.toLowerCase()+'. Double-click to reset.';
      handle.setAttribute('aria-label',name);
      handle.setAttribute('aria-orientation',axis==='x'?'vertical':'horizontal');
      handle.setAttribute('aria-valuemin',Math.round(min));
      handle.setAttribute('aria-valuemax',Math.round(max));
      handle.setAttribute('aria-valuenow',Math.round(value));
      handle.setAttribute('aria-valuetext',Math.round(value)+(percent?'%':' pixels'));
      work.parentElement.style.setProperty('--'+id,value+(percent?'%':'px'));
      return value
    }
  }

  const side=splitter('sidebarDivider','Sidebar width');
  const left=splitter('divider','Overview width');
  const overview=splitter('heightDivider','Overview height');
  const drawer=splitter('drawerDivider','Data panel height');
  const controls=splitter('controlDivider','Gate controls width',gates.querySelector('.ge-left'));
  const counts=splitter('countDivider','Gate counts width',gates.querySelector('.ge-right'));
  const chart=splitter('chartDivider','Gate controls height',gates.querySelector('.ge-center'));
  const tools=splitter('plotDivider','Scatter controls width',el('plotTools'));

  // Update the outer boundary before the #work resize observer runs.
  // Changing sidebar width inside that observer would resize #work again.
  const narrow=matchMedia('(max-width:735px)');
  function sizeSidebar(){
    if(narrow.matches)side('mobile','y',gates.hidden?440:615,.76*innerHeight,Math.max(800,1.2*innerHeight),1,'Workspace height');
    else side('sidebar','x',260,clamp(.22*innerWidth,276,330),Math.min(540,innerWidth-448),-1)
  }
  window.addEventListener('resize',sizeSidebar);
  sizeSidebar();
  function layout(usePlot){
    tall=usePlot;
    const mobile=narrow.matches;
    const tab=!el('qcPanel').hidden?'qc':!el('comparePanel').hidden?'compare':!gates.hidden?'gate'+(gates.dataset.dim||1):!el('plotPanel').hidden?'scatter':'cells';
    const two=tab==='gate2',gate=two||tab==='gate1';
    const w=Math.max(1,work.clientWidth),h=work.clientHeight;
    const stacked=!tall&&w<(mobile?608:740);
    work.classList.toggle('stacked',stacked);
    if(tall){
      const width=left('plot','x',Math.max(23,25000/w),38,Math.min(55,100*(w-439)/w),100/w,'Plot width');
      const detail=w*(1-width/100)-9,area=h-el('tabs').offsetHeight;
      overview('overviewHeight','y',20,36,Math.min(66,100*(area-225)/area),100/area);
      controls('tallControls','x',238,detail*5/9,detail-184);
      // Keep the gate controls compact and give the remaining height to the tissue.
      const height=two?clamp(.205*innerHeight,166,184):gate?134:116;
      drawer(tab+'Tools','y',two?160:gate?128:94,height,area-180,-1);
      return
    }
    if(tab==='compare')left('comparison','x',Math.max(18,6600/w),32,52,100/w);
    else left('overview','x',Math.max(15,6600/w),23,40,100/w);
    // Separate minima keep the field, the plot and the controls usable.
    let min=tab==='scatter'?208:106,initial=clamp(.26*innerHeight,178,275);
    if(tab==='qc'){
      min=218;initial=w<=720?431:clamp(.31*innerHeight,248,320)
    }else if(tab==='compare'){
      min=250;initial=clamp(.45*innerHeight,330,470)
    }else if(gate&&stacked){
      min=two?350:314;
      initial=two?clamp(.59*innerHeight,392,472):346
    }else if(gate){
      min=two?224:198;
      initial=two?clamp(.34*innerHeight,250,335):clamp(.29*innerHeight,224,292)
    }
    const size=drawer(tab+(stacked?'Stack':'Drawer'),'y',min,Math.min(initial,h-158),h-136,-1);
    if(tab==='scatter')tools('scatterWidth','x',mobile?110:150,mobile?134:178,Math.min(w-184,410));
    if(!gate)return;
    // Use the actual grid's padding and gaps when bounding the inner tracks.
    const css=getComputedStyle(gates),gap=parseFloat(css.columnGap);
    const room=w-2*parseFloat(css.paddingLeft)-(stacked?1:2)*gap;
    if(stacked){
      controls('stackControls','x',w<=405?198:208,room*1.3/2.3,room-(w<=405?136:156));
      chart(tab+'Height','y',two?148:116,two?156:126,size-el('tabs').offsetHeight-150,-1)
    }else{
      const small=innerWidth<=1000,limit=room-154;
      const width=controls('gateControls','x',212,small?220:clamp(.21*innerWidth,240,288),limit-158);
      counts('gateCounts','x',158,small?166:clamp(.16*innerWidth,188,228),limit-width,-1)
    }
  }
  // A new tab or a 1D/2D switch can change the controls without resizing #work.
  const observer=new MutationObserver(()=>{if(narrow.matches)sizeSidebar();layout(tall)});
  for(const node of [gates,el('plotPanel'),el('comparePanel'),el('qcPanel')])observer.observe(node,{attributeFilter:['hidden','data-dim']});
  return {layout,reset(){
    preferences.clear();
    sizeSidebar();
    layout(tall)
  }}
}
