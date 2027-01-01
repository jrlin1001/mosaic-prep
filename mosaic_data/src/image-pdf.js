'use strict';
// Lay out the measured data rather than the visible tab. All positions
// are points on US Letter paper, with a 30 pt printable margin.
const ImagePdf=(()=>{
  const {num,pct,metrics,value,reasons,source,measurements,overview}=ImageReport;
  const ink='#192a41',muted='#4b6175',violet='#58469c',teal='#056e69',paper='#f1f5f8';
  const line='#d8e0e7',white='#ffffff',amber='#984510';
  const bold={bold:true},right={align:'right'},center={align:'center'};
  const width=552,left=30,end=582;
  const clean=x=>String(x).replace(/[\r\n\t]+/g,' ');
  function label(page,text,x,y,w,size=9,color=ink,style={}){
    page.text(clean(text),x,y,size,color,{...style,maxWidth:w})
  }
  function header(doc,pages,subject,title){
    const p=doc.page();pages.push(p);
    [violet,'#a16ba2','#15928b'].forEach((color,i)=>p.rect(left+i*2,22+i*4,13,2.7,color));
    p.text('MOSAIC DATA',54,31,9,ink,bold);
    p.text('IMAGE QC',133,31,9,violet,bold);
    label(p,subject,end,31,350,8.5,teal,{...right,...bold});
    p.rect(left,41,width,1,line);
    label(p,title,left,65,width,19,ink,bold);
    return p
  }
  function footer(p,i,n){
    p.rect(left,752,width,.7,line);
    p.text('Mosaic Data  v1.8.1     /     Image QC',left,767,8,muted);
    p.text((i+1)+'  /  '+n,end,767,8.5,ink,{...right,...bold})
  }
  const blend=(a,b,t)=>'#'+a.map((v,i)=>Math.round(v+(b[i]-v)*t).toString(16).padStart(2,'0')).join('');
  function color(t){
    if(!Number.isFinite(t))return '#e8ebef';
    return blend([245,247,250],t<0?[32,96,160]:[180,69,24],Math.min(1,Math.abs(t)))
  }
  function heat(p,x,y,w,h,t,caption){
    p.rect(x,y,w-.7,h-.7,color(t));
    label(p,caption,x+w/2,y+h/2+2.65,w-4,8.1,Math.abs(t)>.68?white:ink,center)
  }
  function reportOverview(doc,pages,{sections,warnings},opts){
    const {items,scales,n,w}=overview(sections,opts);
    const slides=new Set(sections.map(r=>r.slide)),single=slides.size===1;
    const rowName=r=>single?r.roi||'Whole slide':r.label;
    const regions=sections.filter(r=>r.roi).length;
    const counts=[[single?'Slide':'Slides',slides.size],[regions===1?'Region of interest':'Regions of interest',regions],
      [n===1?'Channel image':'Channel images',n],['For review',w]];
    let p,y;
    const start=()=>{
      p=header(doc,pages,'OVERVIEW','Image QC');
      label(p,single?sections[0].slide:'Across '+slides.size+' slides',left,82,width,11,muted);
      y=99
    };
    const room=h=>{if(y+h>741)start()};
    const note=text=>{room(14);label(p,text,left,y+9,width,8.5,muted);y+=13};
    const heading=t=>{label(p,t,left,y+14,width,12,ink,bold);y+=23};
    start();
    counts.forEach(([title,count],i)=>{
      const x=left+i*140;
      p.rect(x,y,132,43,i===3&&w?'#fff2e5':paper);
      p.rect(x,y,2.5,43,i===3&&w?amber:teal);
      p.text(num(count),x+10,y+19,15,i===3&&w?amber:ink,bold);
      p.text(title,x+10,y+34,8.5,muted)
    });
    y+=56;
    const mixed=items.some(c=>items.some(k=>k.name===c.name&&c.key!==k.key));
    // Keep text readable on large panels. Split in both directions, with
    // the slide column and marker names repeated for each new block.
    for(let first=0;first<items.length;first+=12){
      const names=items.slice(first,first+12),col=408/names.length;
      const title=metrics[opts.metric]+' across samples and regions';
      const columns=()=>{
        room(84);heading(title);
        p.rect(left,y,width,22,ink);
        label(p,'Sample / region',left+6,y+14,136,8,white,bold);
        names.forEach((c,j)=>{
          const x=left+144+(j+.5)*col;
          label(p,c.name,x,y+(mixed?10:14),col-4,8,white,{...bold,...center});
          if(mixed)label(p,c.kind+' '+c.bits,x,y+18,col-4,6.5,white,center)
        });
        y+=22
      };
      columns();
      for(const [i,r] of sections.entries()){
        if(y>717)columns();
        p.rect(left,y,143,20,i%2?'#e8eef4':paper);
        label(p,rowName(r),left+6,y+13,133,8.4,ink,bold);
        names.forEach((c,j)=>{
          const s=r.channels.find(k=>k.key===c.key)?.stats;
          const v=s?value(s,opts.metric):null;
          const scale=scales[first+j],lo=Math.min(...scale),hi=Math.max(...scale);
          const t=v==null?null:hi===lo?0:2*(v-lo)/(hi-lo)-1;
          heat(p,left+144+j*col,y,col,21,t,num(v)+(s&&reasons(s).length?' !':''))
        });
        y+=21
      }
      y+=5
    }
    note('Within each marker, blue indicates the lowest value and orange the highest. An exclamation mark flags a channel for review.');
    if(w){
      const flagged=[];
      for(const r of sections)for(const c of r.channels){
        const flags=reasons(c.stats);
        if(flags.length)flagged.push(rowName(r)+'   /   '+c.name+'     '+flags.join(' · '))
      }
      for(const item of flagged){
        room(17);label(p,item.replaceAll('≥','At least '),left,y+11,width,8.6,amber,bold);y+=15
      }
    }
    for(const msg of warnings){
      room(17);label(p,'Skipped    '+msg,left,y+11,width,8.6,amber,bold);y+=15
    }
    const cycles=sections.flatMap(r=>r.cycles.map(t=>[rowName(r),t]));
    if(cycles.length){
      const cols=[107,84,42,38,44,45,45,45,50,52];
      const drawRow=(data,head,i)=>{
        p.rect(left,y,width,18,head?ink:i%2?white:paper);
        let x=left;
        data.forEach((t,k)=>{
          const start=k<2;
          label(p,t,x+(start?5:cols[k]-5),y+12,cols[k]-9,head?7.4:8,head?white:ink,
            {align:start?'left':'right',bold:head||k===0});
          x+=cols[k]
        });
        y+=18
      };
      const labels=()=>{
        room(77);heading('DNA cycle consistency');
        drawRow(['Region','Reference / cycle','Ratio','r','Pairs','Ref. %','Cycle %','Diff. pp','Ref. grad.','Cycle grad.'],true)
      };
      y+=9;labels();
      for(const [i,[row,{a,c,pair,ratio,delta}]] of cycles.entries()){
        if(y>720)labels();
        drawRow([row,a.name+' / '+c.name,num(ratio,3),num(pair.r,3),num(pair.n),
          pct(a.foreground),pct(c.foreground),delta==null?'—':num(100*delta),num(a.stats.meanGradient),num(c.stats.meanGradient)],false,i)
      }
      y+=5;
      note('Ratio is the cycle median divided by the reference median. The r column gives Pearson correlation across shared valid pixels.');
      note('Coverage is the percent above each channel’s Otsu threshold. Diff. pp gives the change in percentage points from the reference.');
      note('Gradients measure differences between neighboring valid samples. Compare images with the same sample spacing.')
    }
    const kinds=new Set(items.map(c=>c.kind));
    y+=11;room(24+13*(4+kinds.size));heading('How to read this report');
    if(kinds.has('story'))note('Mosaic story intensities are display-scaled. Even full-size stories can differ from the original acquisition values.');
    if(kinds.has('rgb'))note('RGB components describe the rendered image and cannot recover individual stain intensities.');
    if(kinds.has('raw'))note('Grayscale TIFF measurements use stored unsigned values at the listed resolution level.');
    note('The sample grid includes measured zeros and excludes missing data. The encoded ceiling can differ from detector saturation.');
    note('Review flags mark missing or flat data, 99% or more zeros, 1% or more at the ceiling, or an unusual slide median.');
    note('An unusual median has an absolute modified z-score above 3.5 across at least five comparable slides with nonzero spread.');
    note('Each tile map spans its own range. Tissue structure and the sampling step affect texture, coverage and local intensity.')
  }
  function sectionInfo(p,r){
    const {g}=r;
    const origins=[...new Set(r.channels.map(c=>source(c)+' · '+c.factor+'× source level'))].join(' / ');
    const spacing=r.mpp?' ('+num(r.mpp*g.step,3)+' µm)':'';
    label(p,origins+'     /     '+r.width+' × '+r.height+' px     /     Sample every '+g.step+' px'+spacing,left,80,width,9,muted);
    label(p,(r.filterName||'All pixels')+'     /     '+num(r.included)+' of '+num(r.total)+' positions ('+pct(r.included,r.total)+')',
      left,92,width,9,muted)
  }
  function plot(p,c,opts,x,y){
    const hist=(opts.logX?c.logHist:c.stats.hist).map(n=>opts.logY?Math.log1p(n):n);
    const max=Math.max(1e-6,...hist);
    p.rect(x,y,104,33,'#e2f1ef');
    hist.forEach((v,i)=>{
      const h=32*v/max;
      if(h>0)p.rect(x+i*104/64,y+33-h,104/64,h,teal)
    });
    p.text('0',x,y+42,7,muted);
    p.text(num(2**c.bits-1),x+104,y+42,7,muted,right);
    p.text('Intensity',x+52,y+42,7,muted,center);
    const {cols,rows,cells}=c.tiles,vs=cells.map(s=>value(s,opts.tile)),valid=vs.filter(Number.isFinite);
    const lo=Math.min(...valid),hi=Math.max(...valid),dx=48/cols,dy=33/rows;
    vs.forEach((v,i)=>{
      const t=v==null?null:hi===lo?0:2*(v-lo)/(hi-lo)-1;
      p.rect(x+112+(i%cols)*dx,y+Math.floor(i/cols)*dy,dx-.35,dy-.35,t==null?'#e0e3e9':color(t))
    });
    label(p,num(lo)+' – '+num(hi),x+136,y+42,48,6.9,muted,center)
  }
  async function card(p,c,x,y,opts){
    p.rect(x,y,178,307,'#f4f7f9');
    const flags=reasons(c.stats).join(' · ').replaceAll('≥','At least ');
    p.rect(x,y,178,2,flags?amber:teal);
    label(p,c.name,x+9,y+16,104,11,ink,bold);
    label(p,num(c.stats.n)+' px',x+169,y+16,50,8,muted,right);
    p.rect(x+9,y+22,160,94,'#080b10');
    await p.gray(c.url,x+9,y+22,160,94);
    label(p,'Display   '+c.limits.map(v=>num(v)).join(' – '),x+9,y+127,160,8,muted);
    plot(p,c,opts,x+9,y+133);
    measurements(c).forEach(([k,v],i)=>{
      const baseline=y+188+i*8.65;
      const key=k.replace('−','-');
      label(p,key,x+9,baseline,66,7.55,muted);
      label(p,v,x+169,baseline,92,7.8,ink,{...right,bold:i<2})
    });
    if(flags)label(p,flags,x+9,y+303,159,7.5,amber,bold)
  }
  function correlations(doc,pages,r){
    const names=r.channels.map(c=>c.name),n=names.length;
    for(let row=0;row<n;row+=16)for(let col=0;col<n;col+=12){
      const rows=names.slice(row,row+16),cols=names.slice(col,col+12);
      const p=header(doc,pages,'CORRELATION',r.label);sectionInfo(p,r);
      p.text('Channel correlation',left,122,14,ink,bold);
      label(p,'Rows '+(row+1)+'–'+(row+rows.length)+'     /     Columns '+(col+1)+'–'+(col+cols.length),end,122,200,8.5,muted,right);
      const w=468/cols.length,h=Math.min(38,Math.floor(468/rows.length));
      p.rect(left,140,width,25,ink);
      p.text('Pearson r',left+6,156,9,white,bold);
      cols.forEach((name,j)=>label(p,name,left+84+(j+.5)*w,156,w-5,8,white,{...center,...bold}));
      rows.forEach((name,i)=>{
        const y=166+i*h;
        p.rect(left,y,83,h-1,paper);
        label(p,name,left+6,y+h/2+3,72,8.6,ink,bold);
        cols.forEach((_,j)=>{
          const {r:t}=r.pairs[row+i][col+j];
          heat(p,left+84+j*w,y,w,h,t,num(t,3))
        })
      });
      const y=166+h*rows.length+20;
      for(let i=0;i<100;i++)p.rect(left+1.8*i,y,1.85,7,color(i/49.5-1));
      p.text('-1',left,y+18,8,muted);
      p.text('0',left+90,y+18,8,muted,center);
      p.text('+1',left+180,y+18,8,muted,right);
      p.text('Negative to positive pixel correlation',left+195,y+7,9,ink,bold);
      p.text('Each coefficient uses the shared valid positions for that channel pair.',left,y+38,9,muted);
      p.text('A dash indicates a constant channel or fewer than two paired pixels. Shared background can increase correlation.',left,y+52,9,muted)
    }
  }

  async function build(report,opts,signal,status){
    const doc=PdfWriter.create(),pages=[];
    reportOverview(doc,pages,report,opts);
    for(const r of report.sections){
      const n=r.channels.length;
      for(let first=0;first<n;first+=6){
        status('Preparing PDF · '+r.label+' · Channels '+(first+1)+'–'+Math.min(n,first+6)+' of '+n);
        const p=header(doc,pages,'CHANNELS     /     '+(first+1)+'–'+Math.min(n,first+6)+' of '+n,r.label);
        sectionInfo(p,r);
        for(const [i,c] of r.channels.slice(first,first+6).entries()){
          signal.throwIfAborted();
          await card(p,c,left+i%3*187,102+Math.floor(i/3)*316,opts)
        }
        const contrast=(opts.shared?'Shared by marker':'Individual')+' · '+opts.low.toUpperCase()+' – '+opts.high.toUpperCase();
        const hist=(opts.logX?'ln(1 + intensity)':'Intensity')+' × '+(opts.logY?'ln(1 + count)':'count');
        label(p,contrast+'     /     '+hist+'     /     Local map · '+metrics[opts.tile].replace('−','-')+' (blue low to orange high)',
          left,742,width,8,muted)
      }
      correlations(doc,pages,r)
    }
    pages.forEach((page,i)=>footer(page,i,pages.length));
    return doc.finish()
  }
  return {build}
})();
