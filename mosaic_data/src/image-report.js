'use strict';
const ImageReport=(()=>{
  const esc=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
  const num=(n,k=2)=>Number.isFinite(n)?n.toLocaleString('en-US',{maximumFractionDigits:k}):'—';
  const pct=(v,n=1)=>n&&Number.isFinite(v)?num(v/n*100,2)+'%':'—';
  const range=s=>s.n?s.p99-s.p01:null;
  const ratio=s=>s.p50>0?s.p99/s.p50:null;
  const source=c=>({raw:'TIFF intensities',story:'Display-scaled story',rgb:'Rendered RGB'})[c.kind]+' · '+c.bits+' bit';
  const metrics={median:'Median',range:'P99 − P01',meanGradient:'Local gradient',zero:'Zero %',ceiling:'Ceiling %',p99:'P99',missing:'Missing %'};
  function value(s,k){
    if(k==='missing')return s.total?100*s.missing/s.total:null;
    if(!s.n)return null;
    if(k==='range')return s.range??range(s);
    if(k==='median')return s.median??s.p50;
    return k==='zero'||k==='ceiling'?100*s[k]/s.n:s[k]
  }
  const reasons=s=>[!s.n?'No data':s.min===s.max?'Flat':null,s.missing?'Missing pixels':null,
    Math.abs(s.batchScore)>3.5?'Unusual slide median':null,
    s.n&&s.ceiling/s.n>=.01?'≥1% at ceiling':null,s.n&&s.zero/s.n>=.99?'≥99% zero':null].filter(Boolean);
  function render(c,b){
    const {w,h,pixels}=c.preview;
    const canvas=document.createElement('canvas');canvas.width=w;canvas.height=h;
    const ctx=canvas.getContext('2d'),out=ctx.createImageData(w,h);
    const intensity=(v,[lo,hi])=>Math.max(0,Math.min(255,Math.round(255*(v-lo)/(hi-lo))));
    for(let i=0;i<pixels.length;i++){
      if(!Number.isFinite(pixels[i])||b&&!Number.isFinite(b.preview.pixels[i]))continue;
      const a=intensity(pixels[i],c.limits);
      out.data[4*i]=b?intensity(b.preview.pixels[i],b.limits):a;
      out.data[4*i+1]=a;out.data[4*i+2]=b?0:a;out.data[4*i+3]=255
    }
    ctx.putImageData(out,0,0);return canvas.toDataURL('image/png')
  }
  function windowChannels(sections,{shared,low,high}){
    const limits=new Map();
    for(const r of sections)for(const c of r.channels){
      const s=c.stats;
      let lo=s[low],hi=s[high];
      if(!(hi>lo)){lo=s.min;hi=s.max}
      const key=shared?c.key:c;
      if(!(hi>lo))continue;
      const prev=limits.get(key)||[Infinity,-Infinity];
      limits.set(key,[Math.min(lo,prev[0]),Math.max(hi,prev[1])])
    }
    for(const r of sections)for(const c of r.channels){
      c.limits=limits.get(shared?c.key:c)||[0,2**c.bits-1];
      c.url=render(c)
    }
  }
  function histogram(channels,options,colors){
    const lines=channels.map(c=>{
      const hist=options.logX?c.logHist:c.stats.hist;
      return hist.map(v=>{
        const height=colors?v*100/(c.stats.n||1):v;
        return options.logY?Math.log1p(height):height
      })
    });
    const peak=lines.reduce((max,v)=>Math.max(max,...v),.0001);
    const paths=lines.map((v,j)=>{
      const d=v.map((n,i)=>`H${i*4}V${(58-56*n/peak).toFixed(2)}h4`).join('');
      return `<path d="M0 58${d}${colors?'':'V58Z'}" fill="${colors?'none':'#79dcca'}" stroke="${colors?colors[j%colors.length]:'#79dcca'}" stroke-width="${colors?1.1:.4}"/>`
    });
    return `<svg class="iqHist" viewBox="0 0 256 60" role="img" aria-label="Histogram with 64 bins"><path d="M0 2H256M0 30H256M0 58H256" stroke="#3e4654"/>${paths.join('')}</svg>
      <div class="iqBetween iqSub"><span>0</span><span>${options.logX?'ln(1 + intensity)':'Intensity'} · ${options.logY?'ln(1 + ':' ' }${colors?'%':'count'}${options.logY?')':''}</span><span>${num(2**channels[0].bits-1)}</span></div>`
  }
  function palette(t){
    return t==null?'#242834':`hsl(${t<0?211:14} ${Math.round(15+65*Math.abs(t))}% ${Math.round(17+25*Math.abs(t))}%)`
  }
  const table=(head,rows,cl='')=>`<div class="iqTable"><table class="${cl}"><thead><tr>${head.map(h=>'<th scope="col">'+esc(h)+'</th>').join('')}</tr></thead><tbody>${rows.map(r=>'<tr>'+r+'</tr>').join('')}</tbody></table></div>`;
  const cells=list=>list.map(t=>`<td>${esc(t)}</td>`).join('');
  function matrix(r,i){
    const names=r.channels.map(c=>c.name);
    return table(['Pearson r',...names],r.pairs.map((row,j)=>cells([names[j]])+row.map(({n,r},k)=>{
      const tip=names[j]+' × '+names[k]+' · '+num(n)+' paired pixels';
      return `<td style="background:${palette(r)}"><button class="iqPair" data-pair="${i},${j},${k}" title="${esc(tip)}" aria-label="${esc(tip)}">${num(r,3)}</button></td>`
    }).join('')),'iqMatrix')
  }
  function cycles(r){
    return r.cycles.map(({a,c,ratio,pair,delta})=>cells([r.label,a.name+' → '+c.name,
      num(ratio,3),num(pair.r,3),num(pair.n),pct(a.foreground),pct(c.foreground),
      delta==null?'—':num(100*delta)+' pp',num(a.stats.meanGradient),num(c.stats.meanGradient)]))
  }
  function tileMap(c,metric,interactive=false){
    const {cols,rows,cells}=c.tiles,vs=cells.map(s=>value(s,metric)),valid=vs.filter(Number.isFinite);
    const lo=Math.min(...valid),hi=Math.max(...valid);
    const blocks=vs.map((v,i)=>{
      const t=v==null?null:hi===lo ? 0.5 : (v-lo)/(hi-lo);
      const color=t==null?'transparent':`hsl(${220-198*t} 82% ${38+t*19}%)`;
      const title=metrics[metric]+' '+num(v)+' · '+num(cells[i].n)+' pixels';
      const tag=interactive?'button':'span';
      return `<${tag} data-tile="${i}" title="${title}" aria-label="${title}" style="background:${color}"></${tag}>`
    });
    return `<div class="iqMap" style="grid-template-columns:repeat(${cols},1fr);grid-template-rows:repeat(${rows},1fr)">${blocks.join('')}</div>
      <div class="iqBetween iqSub"><span>${num(lo)}</span><span>${metrics[metric]} · low to high</span><span>${num(hi)}</span></div>`
  }
  function measurements(c){
    const s=c.stats;
    return [['Median',num(s.p50)],['P99 − P01',num(range(s))],['Min – max',num(s.min)+' – '+num(s.max)],
      ['P01 – P99',num(s.p01)+' – '+num(s.p99)],['Zero',pct(s.zero,s.n)],['Ceiling',pct(s.ceiling,s.n)],
      ['Mean ± SD',num(s.mean)+' ± '+num(s.sd)],['Gradient',num(s.meanGradient)],
      ['P05 – P95',num(s.p05)+' – '+num(s.p95)],['P99 / P50',num(ratio(s))],['Valid',pct(s.n,s.total)],['Missing',num(s.missing)],['Tile median span',num(c.tileSpread)]];
  }
  function card(c,i,j,options){
    const s=c.stats,pairs=measurements(c);
    return `<article class="iqCard">
      <div class="iqBetween"><strong>${esc(c.name)}</strong><span class="iqSub">${num(s.n)} px</span></div>
      <button class="iqExpand" data-channel="${i},${j}" title="Enlarge image and inspect local QC">
        <img class="iqThumb" alt="${esc(c.name)}" src="${c.url}"></button>
      <div class="iqBetween iqSub"><span>${source(c)}</span><span>${c.limits.map(n=>num(n)).join(' – ')}</span></div>
      <div class="iqWarn">${reasons(s).join(' · ')}</div>
      ${histogram([c],options)}
      <dl>${pairs.map(([k,v])=>`<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>
      ${tileMap(c,options.tile)}
    </article>`
  }
  function overview(sections,opts){
    const names=new Map();
    let n=0,w=0;
    for(const r of sections)for(const c of r.channels){
      names.set(c.key,c);n++;if(reasons(c.stats).length)w++
    }
    const items=[...names.values()];
    const scales=items.map(c=>sections.map(r=>value(r.channels.find(k=>k.key===c.key)?.stats||{},opts.metric)).filter(Number.isFinite));
    return {items,scales,n,w}
  }
  function summary(sections,warnings,opts){
    const {items,scales,n,w}=overview(sections,opts);
    const rows=sections.map((r,i)=>cells([r.label])+items.map((c,k)=>{
      const j=r.channels.findIndex(ch=>ch.key===c.key);
      if(j<0)return '<td>—</td>';
      const s=r.channels[j].stats,v=value(s,opts.metric);
      const lo=Math.min(...scales[k]),hi=Math.max(...scales[k]);
      const t=v==null?null:hi===lo?0:2*(v-lo)/(hi-lo)-1;
      const flags=reasons(s);
      return `<td style="background:${palette(t)}"><button data-channel="${i},${j}" title="${esc(c.name+' · '+source(c)+' · '+(flags.join(', ')||'Inspect channel'))}">${num(v)}${flags.length?' !':''}</button></td>`
    }).join(''));
    const dna=sections.flatMap(cycles);
    const stats=[[new Set(sections.map(r=>r.slide)).size,'Slides'],[sections.filter(r=>r.roi).length,'ROIs'],[n,'Channel images'],[w,'For review']];
    const mixed=items.some(c=>items.some(k=>k.name===c.name&&k.key!==c.key));
    return `<div class="iqStats">${stats.map(([v,k])=>`<div><strong>${num(v)}</strong> ${v===1?k.replace(/s$/,''):k}</div>`).join('')}</div>
      ${warnings.map(x=>`<p class="iqWarn">${esc(x)}</p>`).join('')}
      <h3>${metrics[opts.metric]} across samples and regions</h3>
      <p class="iqSub">Blue is low and orange is high within each channel. An exclamation mark indicates missing data, flat intensity, ≥99% zero, ≥1% at the encoded ceiling or an unusual slide median. Review the image before interpreting flags.</p>
      ${table(['Sample / region',...items.map(c=>c.name+(mixed?' · '+source(c):''))],rows)}
      ${dna.length?`<h3>DNA cycle consistency</h3>
        <p class="iqSub">Each cycle is compared with the first selected DNA channel. Coverage estimates the fraction above each channel’s Otsu threshold across the entire region. Δ is in percentage points. A flat reference has no threshold.</p>
        ${table(['Region','Reference → cycle','Median ratio','Pearson r','Paired px','Ref. cover','Coverage','Δ cover','Ref. gradient','Gradient'],dna)}`:''}`
  }
  function section(r,i,opts){
    const {g,channels}=r;
    const origins=[...new Set(channels.map(c=>source(c)+' · '+c.factor+'× source level'))].join(' / ');
    return `<div class="iqSection" id="iqRegion${i}">
      <h3>${esc(r.label)}</h3>
      <p class="iqSub">${origins} · ${r.width} × ${r.height} px · Sample every ${g.step} px${r.mpp?' ('+num(g.step*r.mpp,3)+' µm)':''} · ${esc(r.filterName||'All pixels')} · ${num(r.included)} of ${num(r.total)} positions (${pct(r.included,r.total)})</p>
      <div class="iqCards">${channels.map((c,j)=>card(c,i,j,opts)).join('')}</div>
      <div class="iqCorrelations"><h3>Channel correlation</h3>
        <p class="iqSub">Pearson r · Blue −1 / neutral 0 / orange +1. Each pair uses only shared valid pixels. A dash means constant signal or fewer than two paired pixels. Shared background can inflate correlation.</p>
        ${matrix(r,i)}</div></div>`
  }
  const hues=['#6ee7cb','#ffbb73','#c0a8ff','#fb829b','#87bfff','#d9df72','#f3a4ff','#72e4f8'];
  function compare(sections,key,opts){
    const matches=[];
    for(const [i,r] of sections.entries())for(const [j,c] of r.channels.entries())
      if(c.key===key)matches.push({i,j,c,r});
    if(!matches.length)return '';
    const first=matches[0].c;
    return `<h3>${esc(first.name)} · ${source(first)}</h3>
      <p class="iqSub">Frequency as a percentage of valid pixels. Check calibration and display windows before comparing slides. Colors repeat after eight regions.</p>
      ${histogram(matches.map(m=>m.c),opts,hues)}
      <div class="iqCards">${matches.map(({i,j,c,r},idx)=>`<article class="iqMatch">
      <strong style="color:${hues[idx%hues.length]}">${esc(r.label)}</strong>
      <button class="iqExpand" data-channel="${i},${j}"><img src="${c.url}" alt="${esc(c.name)}"></button>
      <div class="iqBetween iqSub"><span>Median ${num(c.stats.p50)}</span><span>P99 ${num(c.stats.p99)}</span></div>
      </article>`).join('')}</div>`
  }
  function scatter(c,b){
    const canvas=document.createElement('canvas');canvas.width=440;canvas.height=300;
    const ctx=canvas.getContext('2d'),x=c.preview.pixels,y=b.preview.pixels;
    const pos=(v,s)=>s.max>s.min?(v-s.min)/(s.max-s.min):.5;
    ctx.fillStyle='#8fe9d67a';
    for(let i=0;i<x.length;i++)if(Number.isFinite(x[i])&&Number.isFinite(y[i]))
      ctx.fillRect(4+429*pos(x[i],c.stats),292-288*pos(y[i],b.stats),2,2);
    return canvas.toDataURL()
  }
  function detail(r,j,k,metric){
    const c=r.channels[j],b=r.channels[k],s=c.stats;
    const pair=b?r.pairs[j][k]:null;
    const panel=(url,label)=>`<div><img src="${url}" alt="${esc(label)}"><p>${esc(label)}</p></div>`;
    const {w,h}=c.preview;
    return `<h3>${esc(r.label)}</h3>
      ${b?`<p>r = ${num(pair.r,4)} · ${num(pair.n)} paired pixels. The plot shows aligned preview samples.</p>
        <div class="iqPairs">${panel(c.url,c.name+' · green')+panel(b.url,b.name+' · red')+
          panel(render(c,b),'Overlay')+panel(scatter(c,b),'X '+c.name+' ('+num(s.min)+'–'+num(s.max)+') · Y '+b.name+' ('+num(b.stats.min)+'–'+num(b.stats.max)+')')}</div>`:
      `<p>${esc(c.name)} · ${source(c)} · Display ${c.limits.map(n=>num(n)).join(' – ')} · Median ${num(s.p50)} · ${num(s.n)} valid pixels</p>
       <div class="iqDetailImage" style="width:min(100%,${Math.min(900,Math.round(530*w/h))}px);aspect-ratio:${w}/${h}">
       <img src="${c.url}" alt="${esc(c.name)}">${tileMap(c,metric,r.active)}</div>
       <p class="iqSub">${r.active?'Choose a tile to locate it on the active slide.':'Open this slide in Files to navigate its image.'} Local gradient depends on pixel spacing and tissue texture.</p>`}`
  }

  function methods(sections,opts){
    const rawOnly=sections.every(r=>r.channels.every(c=>c.kind==='raw'));
    return `<details class="iqMethods"><summary>How to read these measurements · ${rawOnly?'Grayscale TIFF':'Includes display-scaled or RGB pixels'}</summary><p class="iqSub">${rawOnly?'Grayscale TIFF measurements use stored pixel values.':'Mosaic stories use display-scaled values. RGB components cannot recover individual stains. For original intensities use grayscale TIFF.'}
    ${opts.shared?'Shared windows use the outer limits for each matching marker, source type and bit depth.':'Each thumbnail has its own window.'}
    Window ${opts.low.toUpperCase()} – ${opts.high.toUpperCase()}, falling back to min – max, then the encoded range.
    Counts and correlations use the sampling grid, independent of these limits. Missing pixels are excluded. Zeros are included.
    Local maps span each image’s own low and high. Gradient is the mean absolute difference of adjacent valid samples. Compare only at matching spacing.
    The encoded ceiling can differ from detector saturation. Tile median span measures spatial variation, including tissue structure. Median flags use |modified z| &gt; 3.5 with ≥5 matching whole slides and nonzero median absolute deviation.</p></details>`
  }
  function csv(sections,kind){
    const head=['Slide','Scope','ROI'],rows=[];
    const columns={
      summary:['Channel','Kind','Bits','Step','Total','Valid','Missing','Min','P01','P05','Median','P95','P99','Max','Range','P99_P01','Mean','SD','Zero','Ceiling','MeanGradient','EdgePairs','P99_Median','LevelFactor','Filter','RegionSamples','PixelSizeUm','OriginX','OriginY','Width','Height','TileMedianSpan','BatchMedianZ','Review'],
      correlation:['ChannelA','ChannelB','N','Pearson'],
      cycles:['Reference','Channel','N','Pearson','MedianRatio','CoverageChange','ReferenceGradient','Gradient','ReferenceCoverage','Coverage']
    };
    rows.push(head.concat(columns[kind]));
    for(const r of sections){
      const base=[r.slide,r.scope,r.roi],g=r.g;
      if(kind==='cycles')for(const {a,c,pair,ratio,delta} of r.cycles)
        rows.push([...base,a.name,c.name,pair.n,pair.r,ratio,delta,a.stats.meanGradient,c.stats.meanGradient,a.foreground,c.foreground]);
      r.channels.forEach((c,j)=>{
        const s=c.stats;
        if(kind==='summary')rows.push([...base,c.name,c.kind,c.bits,g.step,s.total,s.n,s.missing,s.min,s.p01,s.p05,s.p50,s.p95,s.p99,s.max,
          s.n?s.max-s.min:null,range(s),s.mean,s.sd,s.zero,s.ceiling,s.meanGradient,s.edgePairs,ratio(s),c.factor,
          r.filterName||'all',r.total,r.mpp||null,g.x,g.y,g.w,g.h,c.tileSpread,s.batchScore,reasons(s).join(' / ')]);
        if(kind==='correlation')for(let k=j;k<r.channels.length;k++){
          const pair=r.pairs[j][k];
          rows.push([...base,c.name,r.channels[k].name,pair.n,pair.r])
        }
      })
    }
    const field=v=>{
      if(v==null)return '';
      if(typeof v==='number')return String(v);
      return '"'+(/^\s*[=+\-@]/.test(v)?"'":'')+v.replaceAll('"','""')+'"'
    };
    return rows.map(row=>row.map(field).join(',')).join('\r\n')+'\r\n'
  }
  async function zip(sections){
    const safe=t=>t.replace(/[^a-zA-Z0-9_-]+/g,'_').slice(0,48),parts=new Map();
    sections.forEach((r,i)=>r.channels.forEach((c,j)=>{
      const path=`${i+1}_${safe(r.slide)}_${safe(r.roi||'slide')}/${j+1}_${safe(c.name)}.png`;
      parts.set(path,Uint8Array.from(atob(c.url.split(',')[1]),x=>x.charCodeAt(0)))
    }));
    return GateBook.imageZip(parts)
  }
  async function html(report,sections){
    const response=await fetch('image-qc.css');
    if(!response.ok)throw Error('Unable to embed report styles.');
    const css=await response.text(),copy=report.cloneNode(true);
    // Export only local presentation data. No live viewer URLs or scripts.
    copy.querySelector('.iqMethods').open=true;
    for(const btn of copy.querySelectorAll('button')){
      const span=document.createElement('span');
      span.className=btn.className;span.title=btn.title;span.append(...btn.childNodes);btn.replaceWith(span)
    }
    const links=sections.map((r,i)=>`<a href="#iqRegion${i}">${esc(r.label)}</a>`);
    return `<!doctype html><html lang="en"><head><meta charset="utf-8">
      <meta name="viewport" content="width=device-width,initial-scale=1">
      <meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'">
      <title>Image QC · Mosaic Data</title><style>${css}</style></head>
      <body class="iqOffline"><div class="iqPage"><h1>Image QC <small> · Mosaic Data v1.8.1</small></h1>
      <nav>${links.join(' ')}</nav>${copy.innerHTML}</div></body></html>`
  }
  return {esc,metrics,source,windowChannels,summary,section,compare,methods,detail,html,csv,zip,
    num,pct,value,measurements,reasons,overview}
})();
