/* One editor shared by the channel rows and grayscale focus. */
'use strict';
function createContrast({redraw,toast}){
  const defaults={black:0,white:255,gamma:1};
  const levels=new Map(), toggles=[];
  let image,index=-1,active=null,focusIndex=-1,request=0;
  const box=document.createElement('div');
  box.id='contrastEditor';
  box.innerHTML=`
    <div class="line"><b>Contrast</b>
      <button id="contrastAuto" title="Stretch the sampled 1st to 99th percentiles and restore gamma to 1">Auto 1–99%</button>
      <button id="contrastReset" title="Reset this channel’s black, white and gamma">Reset</button>
    </div>`;
  const auto=box.querySelector('#contrastAuto');
  function cancel(){
    request++;
    auto.disabled=false;
    auto.textContent='Auto 1–99%'
  }
  function close(){
    cancel();
    active?.setAttribute('aria-expanded','false');
    active=null;index=-1;box.remove()
  }
  function toggleButton(){
    const b=document.createElement('button');
    b.type='button';b.className='contrastButton';
    b.setAttribute('aria-expanded','false');
    b.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path fill="currentColor" stroke="none" d="M12 3a9 9 0 0 0 0 18Z"/></svg>';
    return b
  }
  const focusButton=toggleButton();
  focusButton.id='focusContrast';
  document.getElementById('focusMarker').after(focusButton);
  function mark(b,i){
    b.classList.toggle('adjusted',levels.has(i));
    b.title='Contrast for '+image.channels[i].name+(levels.has(i)?' · Adjusted':'');
    b.setAttribute('aria-label','Contrast for '+image.channels[i].name)
  }
  const controls={};
  function sync(){
    const values=levels.get(index)||defaults;
    for(const [k,{range,value}] of Object.entries(controls)){
      range.value=values[k]; value.value=values[k];
      range.style.setProperty('--p',100*(values[k]-range.min)/(range.max-range.min)+'%')
    }
  }
  function apply(next){
    cancel();
    if(next.black===0&&next.white===255&&next.gamma===1)levels.delete(index);
    else levels.set(index,next);
    mark(toggles[index],index);
    if(focusIndex===index)mark(focusButton,index);
    sync();redraw()
  }
  for(const [k,label,min,max,step] of [['black','Black',0,254,1],['white','White',1,255,1],['gamma','Gamma',.1,4,.05]]){
    const row=document.createElement('div');
    row.className='levelControl';
    row.innerHTML='<label for="level-'+k+'">'+label+'</label><input type="range" id="level-'+k+'"><input type="number" aria-label="'+label+' value">';
    const [range,value]=row.querySelectorAll('input');
    for(const input of [range,value])Object.assign(input,{min,max,step});
    controls[k]={range,value};
    function edit(input){
      const next={...defaults,...levels.get(index)};
      const v=input.valueAsNumber;
      if(!Number.isFinite(v))return sync();
      const clipped=Math.max(min,Math.min(max,v));
      if(k==='gamma')next.gamma=Math.round(clipped*20)/20;
      if(k==='black')next.black=Math.min(next.white-1,Math.round(clipped));
      if(k==='white')next.white=Math.max(next.black+1,Math.round(clipped));
      apply(next)
    }
    range.oninput=()=>edit(range);
    value.onchange=()=>edit(value);
    value.onkeydown=e=>{if(e.key==='Enter')value.blur()};
    box.append(row)
  }
  auto.onclick=async()=>{
    const id=++request;
    auto.disabled=true;auto.textContent='Sampling…';
    try{
      const next=await image.autoLevels(index);
      if(id===request)apply(next)
    }catch(e){
      if(id===request){cancel();toast(e.message)}
    }
  };
  box.querySelector('#contrastReset').onclick=()=>apply(defaults);
  box.onkeydown=e=>{
    if(e.key==='Escape'){e.stopPropagation();active.focus();close()}
  };
  function show(b,after,i){
    const collapse=b===active;
    close();
    if(collapse)return;
    index=i;active=b;
    b.setAttribute('aria-expanded','true');
    box.setAttribute('aria-label','Contrast for '+image.channels[i].name);
    sync();after.after(box);
    box.scrollIntoView({block:'nearest'})
  }
  focusButton.onclick=()=>show(focusButton,document.getElementById('focusGain').parentElement,focusIndex);
  return {
    connect(source){
      close();toggles.length=0;
      if(source!==image){levels.clear();focusIndex=-1;image=source}
    },
    attach(row,i){
      const b=toggleButton();
      mark(b,i);toggles[i]=b;
      b.onclick=()=>show(b,row,i);
      row.append(b)
    },
    focus(i){
      if(i===focusIndex)return;
      close();focusIndex=i;
      if(i>=0)mark(focusButton,i)
    },
    reset(indices){
      close();
      if(indices)for(const i of indices)levels.delete(i);
      else levels.clear();
      if(focusIndex>=0)mark(focusButton,focusIndex)
    },
    layers(mix){
      return levels.size?mix.map((layer,i)=>levels.has(i)?{...layer,levels:levels.get(i)}:layer):mix
    }
  }
}
