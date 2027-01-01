/* A comparison is a snapshot. Discard it on scope, table or gate changes.
   Keep X identical for all rows so Y estimates can be compared directly. */
'use strict';
function createGateComparison(){
  const panel=document.createElement('dialog');
  panel.id='gateComparison';
  panel.setAttribute('aria-labelledby','compareTitle');
  panel.innerHTML=`
    <div class="line"><h2 id="compareTitle">Compare gates</h2>
      <button id="closeComparison" aria-label="Close comparison">Close</button></div>
    <div id="compareContext"></div>
    <div class="gc-list"><table aria-label="Proposed cutoffs">
      <thead><tr><th>Method</th><th>Cutoff</th><th>Positive</th>
        <th title="Double positives divided by all measured X+ cells">Y+ in X+</th>
        <th title="Y+ among measured X− cells">Y+ in X−</th>
        <th title="Odds ratio for the four quadrants">OR</th>
        <th>Stability</th><th aria-label="Action"></th></tr></thead>
      <tbody></tbody></table></div>
    <p id="compareStatus" role="status"></p>
    <small><strong>Stability</strong> counts how many of ${GateAnalysis.repeats} resamples (up to ${GateAnalysis.cap.toLocaleString('en-US')} cells each)
    reproduce at least 98% of target calls. Failed fits count as misses. A high score can occur with rare populations.
    Check the tissue before applying.</small>`;
  document.body.append(panel);
  const body=panel.querySelector('tbody'),status=panel.querySelector('#compareStatus');
  panel.querySelector('#closeComparison').onclick=()=>panel.close();
  const add=(parent,tag,text,cls)=>{
    const child=document.createElement(tag);
    child.textContent=text;
    if(cls)child.className=cls;
    parent.append(child);
    return child
  };
  let run=0;
  function dismiss(){run++;if(panel.open)panel.close()}
  function open({engine,two,context,current,scale,op,units,negative,preview}){
    const id=++run;
    panel.querySelector('#compareContext').textContent=context;
    panel.dataset.axes=two?'2':'1';
    const headers=panel.querySelectorAll('th');
    headers[1].textContent='Cutoff · '+units;headers[2].textContent=two?'Y+':'X+';
    body.replaceChildren();
    const fmt=v=>v.toLocaleString('en-US'),pct=(a,b)=>b?(100*a/b).toFixed(1)+'%':'—';
    function row(kind,name,note,result){
      const tr=add(body,'tr','');
      tr.dataset.method=kind;
      const label=add(tr,'td',name);
      if(note)add(label,'small',note);
      if(result.reason){
        const cell=add(tr,'td',result.reason,'gc-skip');
        cell.colSpan=two?7:4;return
      }
      const {threshold}=result,rule={threshold,op,scale};
      const raw=GateMath.rawCut(rule),mode=GateMath.cutoffUnits(scale,raw);
      const shown=GateMath.logCut(rule,mode);
      const cut=add(tr,'td',(mode==='log1p'&&units==='ln'?'ln+ ':'')+String(+shown.toPrecision(7)),'gc-cut');
      cut.title='Intensity '+(op==='>'?'>':'≥')+' '+raw;
      const counts=engine.counts(threshold);
      const [nn,np,pn,pp]=counts,total=nn+np+pn+pp;
      const pos=add(tr,'td',pct(np+pp,total));
      pos.title=fmt(np+pp)+' of '+fmt(total);
      if(two){
        add(tr,'td',pct(pp,pn+pp)).title=fmt(pp)+' of '+fmt(pn+pp)+' X+';
        add(tr,'td',pct(np,nn+np)).title=fmt(np)+' of '+fmt(nn+np)+' X−';
        add(tr,'td',GateAnalysis.oddsText(counts)).title='(++ × −−) / (+− × −+)'
      }
      const score=add(tr,'td','—','gc-score');
      if(kind==='current'){add(tr,'td','');return}
      const metrics=engine.stability(kind,result);
      const {matched,fitted,repeats}=metrics;
      score.textContent=matched+' / '+repeats;
      score.title=fitted+' successful fits in '+repeats+' resamples';
      const bar=add(score,'div','');
      add(bar,'div','').style.width=100*matched/repeats+'%';
      const button=add(add(tr,'td',''),'button','Preview');
      button.setAttribute('aria-label','Preview '+name);
      button.onclick=()=>{
        if(id!==run||!panel.open)return;
        dismiss();preview(kind,result)
      }
    }
    if(current)row('current','Current cutoff','',current);
    const methods=[['peak','Density peak','Target distribution'],['mixture','Gaussian mixture','Two components']];
    if(two)methods.push(['negative','Negative reference',negative],
      ['conditional','Conditional peak','X+ parent only'],
      ['coexpress','Co-expression','Higher Y+ rate in X+'],['exclusive','Mutual exclusion','Lower Y+ rate in X+']);
    status.textContent='Estimating cutoffs…';
    panel.showModal();panel.scrollTop=0;
    // Yield between fits so the dialog can paint, scroll and close on a large table.
    function next(){
      if(id!==run||!panel.open)return;
      const [kind,name,note]=methods.shift();
      const result=engine.estimate(kind);
      row(kind,name,note,result);
      if(methods.length)setTimeout(next,0);
      else status.textContent='Preview updates the draft only. Use Apply gates to accept it.'
    }
    setTimeout(next,0)
  }
  return {open,dismiss}
}
