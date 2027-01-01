// Review on the fixed canvas. Decisions are journal entries, never changes to QC or measurements.
;(() => {
  const panel = $('qcDesk')
  panel.innerHTML = `
    <div class="qdLine"><h3>Registration</h3><small id="qdPairs"></small></div>
    <div class="qdLine" id="qdTools">
      <select id="qdScope" aria-label="Cycle pairs"></select><button id="qdScan">Scan pair</button>
    </div>
    <div id="qdBusy" role="status" hidden><span id="qdProgress"></span><button id="qdStop" hidden>Stop after pair</button></div>
    <p id="qdError" role="alert" hidden></p>
    <p id="qdHint"></p>
    <div id="qdQueue" hidden>
      <div class="qdCounts">
        <button id="qdAnyField" title="Inspect next field"><b id="qdN"></b>Fields</button>
        <button id="qdFlaggedField" title="Inspect next flagged field"><b id="qdNF"></b>Flagged</button>
        <button id="qdReturnField" title="Inspect next field marked for another look"><b id="qdNR"></b>Revisit</button>
        <button id="qdPendingField" title="Inspect next pending field"><b id="qdNP"></b>Pending</button>
      </div>
      <div class="qdActions">
        <button id="qdFlag">Next flagged</button><button id="qdNext">Next pending</button>
      </div>
      <div class="qdLine"><select id="qdFields" aria-label="Registration fields"></select>
        <button id="qdShow">Inspect</button></div>
      <p id="qdMedian"></p>
    </div>
    <div id="qdCard" hidden>
      <div class="qdLine"><strong id="qdTitle"></strong><span id="qdStatus"></span></div>
      <p id="qdReason"></p>
      <p id="qdDetail"></p>
      <div class="qdLine" id="qdLocation"><span id="qdXY"></span><button id="qdEdit" title="Open Registration QC with this marker pair">Registration tools ↗</button></div>
      <textarea id="qdNote" aria-label="Review note" placeholder="Optional note for this field" maxlength="500" rows="2"></textarea>
      <div class="qdActions">
        <button id="qdRevisit">Revisit</button><button id="qdAccept">Accept</button>
      </div>
      <div class="qdLine"><button id="qdPending" title="Save this note and leave this location pending">Set pending</button><span id="qdSaved" role="status"></span></div>
    </div>
    <div id="qdTissue" hidden>
      <div class="qdLine"><h3>Tissue coverage</h3><select id="qdCycle" aria-label="Cycle for tissue QC"></select></div>
      <p id="qdTissueHint"></p>
      <div id="qdCategories">
        <button id="qdCandidate">Possible loss <span></span></button>
        <button id="qdUncovered">Uncovered <span></span></button>
        <button id="qdUncertain">Uncertain <span></span></button>
      </div>
      <div id="qdRegions" hidden>
        <div class="qdLine"><strong id="qdCategory"></strong><button id="qdRegionNext">Next region</button></div>
        <select id="qdRegion" aria-label="Tissue regions"></select>
      </div>
      <p id="qdWarn"></p>
      <p id="qdImpact"></p>
    </div>
    <details id="qdHistory">
      <summary>Review history <span id="qdLogCount"></span></summary>
      <p>Decisions are local to this project. They leave QC flags, measurements and alignment unchanged.</p>
      <div id="qdEvents"></div>
    </details>`
  const categories = {
    candidate: ['Possible loss', 'Reduced signal can also reflect staining differences or misalignment.'],
    uncovered: ['Uncovered', 'The moving cycle has no coverage here. Missing data are distinct from zero intensity.'],
    uncertain: ['Uncertain', 'Evidence is inconclusive. Values are retained for review.']
  }
  const statuses = {accepted:'Accepted', revisit:'Revisit', pending:'Pending'}
  const format = n => n.toLocaleString()
  const px = n => n == null ? 'n/a' : n.toFixed(3) + ' px'
  const percent = n => n > 0 && n < .0001 ? '<0.01%' : (100*n).toFixed(2) + '%'
  const pairName = (s,p) => s.view.names[p.reference]+' → '+s.view.names[p.moving]
  const decision = (s,item) => s.latest.get(item.key)?.status || 'pending'
  const scope = s => $('qdScope').value === 'all' ? s.pairs : s.pairs.slice(+$('qdScope').value, +$('qdScope').value+1)
  let session

  function load(view) {
    session = null
    if (!view) return
    const pairs = view.anchors.slice(1).map((moving,i) => {
      const cycle=i+2, saved=view.adaptive?.cycles.find(c=>c.cycle===cycle)
      return {cycle, saved, reference:saved?.reference ?? view.anchors[0], moving:saved?.moving ?? moving}
    })
    session = {view,pairs,latest:new Map(),drafts:new Map(),started:false}
  }
  function noteError(message='') {
    txt('qdError',message)
    show('qdError',!!message)
  }
  // Reject completions from an earlier project, including a reopened copy at the same path.
  async function run(s, message, fn) {
    if (!s || s !== session || s.busy) return
    const previous=document.activeElement
    s.busy=true
    panel.setAttribute('aria-busy','true')
    for (const el of panel.children) el.inert=el.id!=='qdBusy'
    noteError()
    txt('qdProgress',message)
    show('qdBusy')
    try { await fn() }
    catch (err) { if (s===session) noteError(err.message) }
    finally {
      if (s===session) {
        s.busy=false
        show('qdBusy',false)
        show('qdStop',false)
        panel.removeAttribute('aria-busy')
        for (const el of panel.children) el.inert=false
        if (panel.contains(previous) && document.activeElement===document.body) previous.focus({preventScroll:true})
      }
    }
  }

  // Adaptive exports use Python csv.writer. Marker names can contain commas, quotes or newlines.
  function parseCSV(text) {
    const rows=[]
    let columns, row=[], value='', quoted=false
    for (let i=0;i<=text.length;i++) {
      const ch=text[i] ?? '\n'
      if (ch==='"') {
        if (quoted && text[i+1]==='"') { value+='"'; i++ }
        else quoted=!quoted
      } else if (!quoted && (ch===',' || ch==='\n')) {
        row.push(value); value=''
        if (ch==='\n') {
          if (!columns) columns=row
          else if (row.length===columns.length) rows.push(Object.fromEntries(columns.map((name,k)=>[name,row[k]])))
          else if (row.length!==1 || row[0]) throw Error('Incomplete QC report.')
          row=[]
        }
      } else if (quoted || ch!=='\r') value+=ch
    }
    if (quoted) throw Error('Incomplete QC report.')
    return rows
  }
  async function savedRows(pair,file) {
    const url='adaptive/cycle-'+String(pair.cycle).padStart(3,'0')+'/'+file
    const response=await fetch(url,{cache:'no-store'})
    if (!response.ok) throw Error('Could not open the saved QC report.')
    const bytes=await response.arrayBuffer()
    const hash=await crypto.subtle.digest('SHA-256',bytes)
    const digest=Array.from(new Uint8Array(hash),n=>n.toString(16).padStart(2,'0')).join('')
    if (digest!==pair.saved.files[file]) throw Error('The saved QC report changed. Recheck the project before review.')
    return parseCSV(new TextDecoder().decode(bytes))
  }
  function addReport(pair,rows,median) {
    pair.fields=rows.map(row=>({
      pair,row,
      key:['registration',pair.reference,pair.moving,row.id].join(':'),
      label:'C'+pair.cycle+' · Field '+(row.id+1)
    }))
    pair.median=median
  }
  function restore(s,report,preferAdaptive=false) {
    const pair=s.pairs.find(p=>p.moving===report.moving && p.reference===report.reference)
    if (!pair || (preferAdaptive && pair.saved)) return false
    addReport(pair,report.rows,report.median_shift)
    return true
  }
  // Keep a scan run in the advanced editor visible on return to the dashboard.
  function record(view,report) {
    const s=session
    if (s?.started && view.folder===s.view.folder && restore(s,report)) changeScope(s)
  }
  function history(s,events) {
    s.latest=new Map(events.map(e=>[e.key,e]))
    txt('qdLogCount','('+format(events.length)+')')
    const log=$('qdEvents')
    log.replaceChildren()
    // Keep long journals lightweight and page back through earlier activity.
    let remaining=events.length
    function page() {
      const stop=Math.max(0,remaining-25)
      while (remaining>stop) {
        const e=events[--remaining], [kind,ref,mov,id,y]=e.key.split(':')
        const where=kind==='registration'?'Field '+(+id+1):'x '+id+'  y '+y
        const node=document.createElement('div'), title=document.createElement('b'), time=document.createElement('small')
        title.textContent=where+' · '+statuses[e.status]
        time.textContent=pairName(s,{reference:ref,moving:mov})+' · '+new Date(e.at).toLocaleString()
        node.append(title,time,e.note)
        log.append(node)
      }
      if (remaining) {
        const button=document.createElement('button')
        button.textContent='Earlier decisions'
        button.onclick=()=>{button.remove(); page()}
        log.append(button)
      }
    }
    page()
  }
  async function open() {
    const s=session
    if (!s || s.started) return
    s.started=true
    const options=s.pairs.map((p,i)=>new Option(pairName(s,p),i))
    if (s.pairs.length>1) options.unshift(new Option('All cycle pairs','all'))
    $('qdScope').replaceChildren(...options)
    $('qdHistory').open=false
    history(s,[])
    changeScope(s)
    await run(s,'Loading reviews…',async()=>{
      const {events,reports=[]}=await api('deskReview',{folder:s.view.folder})
      if (s!==session) return
      history(s,events)
      for (const report of reports) restore(s,report,true)
      for (const pair of s.pairs) {
        if (!pair.saved || pair.fields) continue
        const rows=await savedRows(pair,'registration.csv')
        if (s!==session) return
        // Carried cycles may have a parent project's digest. savedRows checks the current manifest.
        if (rows.length!==pair.saved.fields || rows.some((r,i)=>+r.id!==i)) {
          throw Error('QC fields do not match the active project.')
        }
        addReport(pair,rows.map(r=>({
          id:+r.id, x:+r.x, y:+r.y, w:+r.w, h:+r.h, sample:JSON.parse(r.sample),
          flag:r.flag==='True', reason:r.reason,
          ncc:r.ncc ? +r.ncc : null, shift:r.shift ? +r.shift : null
        })),pair.saved.median_shift)
      }
      queue(s)
    })
  }

  function changeScope(s) {
    s.current=null
    show('qdCard',false)
    const reports=scope(s).filter(p=>p.saved)
    $('qdCycle').replaceChildren(...reports.map(p=>new Option('Cycle '+p.cycle,p.cycle)))
    show('qdTissue',!!reports.length)
    if (reports.length) displayTissue(s)
    queue(s)
  }
  function queue(s) {
    const pairs=scope(s), scanned=pairs.filter(p=>p.fields)
    const rows=scanned.flatMap(p=>p.fields).sort((a,b)=>Number(b.row.flag)-Number(a.row.flag))
    s.fields=rows
    const n=rows.length
    show('qdTools',!!pairs.length)
    show('qdQueue',!!n)
    txt('qdPairs',pairs.length?scanned.length+' / '+pairs.length+(pairs.length===1?' pair checked':' pairs checked'):'One cycle')
    txt('qdScan',(scanned.length===pairs.length?'Rescan':'Scan')+(pairs.length>1?' all':' pair'))
    const hint=!pairs.length?'Use Image QC for a single cycle. Append a cycle to compare repeated markers.':
      scanned.length<pairs.length?'Check that the paired markers show the same structures. Scan to measure registration.':''
    txt('qdHint',hint)
    show('qdHint',!!hint)
    if (!n) return
    const flagged=rows.filter(f=>f.row.flag).length
    const pending=rows.filter(f=>decision(s,f)==='pending').length
    txt('qdN',format(n))
    txt('qdNF',format(flagged))
    const revisit=rows.filter(f=>decision(s,f)==='revisit').length
    txt('qdNR',format(revisit))
    txt('qdNP',format(pending))
    $('qdFlag').disabled=$('qdFlaggedField').disabled=!flagged
    $('qdNext').disabled=$('qdPendingField').disabled=!pending
    $('qdReturnField').disabled=!revisit
    $('qdFields').replaceChildren(...rows.map((f,i)=>{
      const name=(f.row.flag?'⚑ ':'')+f.label+' · '+statuses[decision(s,f)]
      return new Option(name,i)
    }))
    if (rows.includes(s.current)) $('qdFields').value=rows.indexOf(s.current)
    txt('qdMedian',scanned.length===1?'Median residual '+px(scanned[0].median):'Flagged fields appear first. Decisions are independent of flags.')
  }
  async function scan(s) {
    await run(s,'Starting registration QC…',async()=>{
      const pairs=scope(s)
      show('qdStop',pairs.length>1)
      $('qdStop').disabled=false
      s.stop=false
      for (const [i,pair] of pairs.entries()) {
        if (s.stop || s!==session) return
        const {reference,moving}=pair
        const progress=msg=>txt('qdProgress','Pair '+(i+1)+' / '+pairs.length+' · '+msg)
        progress(pairName(s,pair))
        await api('qcscan',{folder:s.view.folder,reference,moving,loss:false})
        let status
        do {
          await new Promise(resolve=>setTimeout(resolve,350))
          status=await api('status')
          if (s!==session) return
          if (status.task!=='qcscan' || status.view?.folder!==s.view.folder) throw Error('Active job changed. Reopen your project.')
          progress(status.message)
        } while (status.running)
        if (status.error) throw Error(status.error)
        if (status.qc?.reference!==reference || status.qc?.moving!==moving) throw Error('Active marker pair changed.')
        addReport(pair,status.qc.rows,status.qc.median_shift)
        changeScope(s)
      }
    })
  }

  function displayTissue(s) {
    const pair=s.pairs.find(p=>p.cycle===+$('qdCycle').value), record=pair.saved
    s.tissue=pair
    show('qdRegions',false)
    if (s.current?.category) {
      s.current=null
      show('qdCard',false)
    }
    const labeled=record.cell_counts?.retained!=null
    txt('qdTissueHint',pairName(s,pair)+' · '+(labeled?'labels and ':'')+'% of reference samples')
    for (const name of Object.keys(categories)) {
      const button=$('qd'+name[0].toUpperCase()+name.slice(1))
      const value=record.fractions[name]
      button.querySelector('span').textContent=(labeled?format(record.cell_counts[name])+' · ':'')+(record.reference_samples?percent(value):'n/a')
      button.disabled=!value
      button.title=value?'Inspect regions, most affected first':'No affected samples'
    }
    txt('qdWarn',record.warnings.join(' '))
    show('qdWarn',!!record.warnings.length)
    const a=s.view.adaptive
    txt('qdImpact',a.review_table ? format(a.blanked_values)+' blank marker values across all cycles in the review table. Possible loss and missing coverage leave blanks. Original measurements are unchanged.' :
      'Sample fractions describe tissue coverage. A measured cell table is needed for per-marker exclusions.')
  }
  function tissue(s,category) {
    return run(s,'Opening tissue regions…',async()=>{
      const p=s.tissue
      p.regions ??= await savedRows(p,'tissue/regions.csv')
      if (s!==session) return
      const regions=p.regions.filter(r=>+r[category]>0).sort((a,b)=>b[category]-a[category])
      if (!regions.length) throw Error('No affected regions in this category.')
      s.regions=regions.map(r=>({
        pair:p, row:{x:+r.x,y:+r.y,w:+r.w,h:+r.h}, category, count:+r[category],
        label:'C'+p.cycle+' · '+categories[category][0],
        key:['tissue',p.reference,p.moving,r.x,r.y,r.w,r.h,category].join(':')
      }))
      txt('qdCategory',categories[category][0]+' · '+format(regions.length))
      $('qdRegion').replaceChildren(...regions.map((r,i)=>new Option('x '+r.x+'   y '+r.y+' · '+format(+r[category])+' samples',i)))
      $('qdRegionNext').disabled=regions.length<2
      show('qdRegions')
      await inspect(s,s.regions[0])
    })
  }
  async function inspect(s,item) {
    const {row:r,pair:p}=item
    const [x,y,w,h]=r.sample || [r.x,r.y,r.w,r.h]
    const cx=Math.max(0,Math.min(s.view.w-1,Math.floor(x+w/2)))
    const cy=Math.max(0,Math.min(s.view.h-1,Math.floor(y+h/2)))
    await PrepView.focus(cx,cy,p.reference,p.moving)
    if (s!==session) return
    s.current=item
    s.point=[cx,cy]
    if (item.category) $('qdRegion').value=s.regions.indexOf(item)
    else {
      $('qdFields').value=s.fields.indexOf(item)
      show('qdRegions',false)
    }
    txt('qdTitle',item.label)
    txt('qdXY','x '+cx+' · y '+cy+' px')
    txt('qdReason',item.category?categories[item.category][1]:r.flag?'Flagged · '+r.reason:'No automatic flag')
    $('qdReason').classList.toggle('qdWarn',!!item.category || r.flag)
    const detail=item.category?format(item.count)+' affected samples':'Residual '+px(r.shift)+' · NCC '+(r.ncc==null?'n/a':r.ncc.toFixed(3))
    txt('qdDetail',pairName(s,p)+' · '+detail)
    show('qdCard')
    updateNote(s)
    // Scroll only the rail, not the image canvas.
    $('qdCard').scrollIntoView({block:'nearest'})
  }
  function updateNote(s) {
    const {key}=s.current
    const event=s.latest.get(key)
    const status=decision(s,s.current)
    txt('qdStatus',statuses[status])
    $('qdStatus').dataset.status=status
    $('qdNote').value=s.drafts.get(key) ?? event?.note ?? ''
    txt('qdSaved',s.drafts.has(key)?'Note unsaved':event?'Saved in this project':'Decisions are local')
  }
  function save(s,status) {
    if (!s.current) return
    const {key}=s.current, note=$('qdNote').value.trim()
    return run(s,'Saving decision…',async()=>{
      const {events}=await api('deskReview',{folder:s.view.folder,key,status,note})
      if (s!==session) return
      history(s,events)
      s.drafts.delete(key)
      queue(s)
      updateNote(s)
    })
  }
  function next(s,predicate) {
    const rows=s.fields, i=rows.indexOf(s.current)+1
    const item=rows.slice(i).find(predicate) || rows.find(predicate)
    if (item) return run(s,'Opening field…',()=>inspect(s,item))
  }

  $('qdScope').onchange=()=>changeScope(session)
  $('qdCycle').onchange=()=>displayTissue(session)
  $('qdScan').onclick=()=>scan(session)
  $('qdStop').onclick=()=>{session.stop=true; $('qdStop').disabled=true}
  $('qdFields').onchange=$('qdShow').onclick=()=>run(session,'Opening field…',()=>inspect(session,session.fields[+$('qdFields').value]))
  $('qdAnyField').onclick=()=>next(session,()=>true)
  $('qdReturnField').onclick=()=>next(session,f=>decision(session,f)==='revisit')
  $('qdFlaggedField').onclick=$('qdFlag').onclick=()=>next(session,f=>f.row.flag)
  $('qdPendingField').onclick=$('qdNext').onclick=()=>next(session,f=>decision(session,f)==='pending')
  $('qdNote').oninput=()=>{
    session.drafts.set(session.current.key,$('qdNote').value)
    txt('qdSaved','Note unsaved')
  }
  $('qdAccept').onclick=()=>save(session,'accepted')
  $('qdRevisit').onclick=()=>save(session,'revisit')
  $('qdPending').onclick=()=>save(session,'pending')
  $('qdEdit').onclick=()=>{
    const {reference,moving}=session.current.pair
    window.openRegistrationQC({reference,moving,point:session.point})
  }
  for (const category of Object.keys(categories)) {
    $('qd'+category[0].toUpperCase()+category.slice(1)).onclick=()=>tissue(session,category)
  }
  $('qdRegion').onchange=()=>run(session,'Opening region…',()=>inspect(session,session.regions[+$('qdRegion').value]))
  $('qdRegionNext').onclick=()=>{
    const sel=$('qdRegion')
    sel.selectedIndex=(sel.selectedIndex+1)%sel.options.length
    sel.onchange()
  }
  window.QCDesk={load,open,record}
})()
