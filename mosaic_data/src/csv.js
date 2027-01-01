'use strict';
async function csvDigest(bytes){
  const hash=await crypto.subtle.digest('SHA-256',bytes);
  return Array.from(new Uint8Array(hash),n=>n.toString(16).padStart(2,'0')).join('')
}
function csvWriter({get,json,onExport,toast,onSaved}){
  const $=id=>document.getElementById(id);
  const dialog=document.createElement('dialog');dialog.id='saveCsvDialog';
  dialog.setAttribute('aria-labelledby','writeTitle');
  dialog.innerHTML=`
    <div class="line heading"><h2 id="writeTitle">Save cell measurements</h2></div>
    <p id="writeTarget"></p><div id="writeColumns"></div>
    <p id="writeInfo"></p><p id="writeError" role="alert" class="error"></p>
    <div class="line"><button id="cancelSave">Cancel</button><span class="push"></span>
    <button id="saveCopy">Save As</button><button class="primary" id="confirmWrite">Update CSV</button></div>`;
  document.body.append(dialog);
  let active=false,folder=null,snapshot=null;
  const written=new Map();
  const reset=()=>{written.clear();folder=null;snapshot=null;dialog.close()};
  const error=t=>$('writeError').textContent=t;
  const busy=()=>active;
  function block(flag){
    active=flag;for(const id of ['confirmWrite','saveCopy','cancelSave'])$(id).disabled=flag
  }
  function open(dirty){
    if(active)return;
    const {cfg,table,base,joined}=get();
    snapshot=table;
    const local=cfg.fromBrowser&&/\.(csv|tsv)$/i.test(cfg.table?.name)&&!!window.showDirectoryPicker;
    const writable=!joined&&(local||cfg.writableCsv);
    const defs=table.defs||[],names=defs.map(GateMath.name);
    const replace=names.filter(k=>written.has(k)||base.binary.has(k));
    const additions=names.filter(k=>!replace.includes(k));
    const prior=new Map([...base.binary,...written]);
    const remaining=[...written.keys()].filter(k=>!names.includes(k));
    const stale=[...prior].filter(([k,d])=>d.pair&&!names.includes(k)&&d.pair.some(m=>names.includes(m+'p'))).map(([k])=>k);
    $('writeTarget').textContent=(cfg.table?.name||'Session table')+' · '+table.rows.length.toLocaleString('en-US')+' rows · '+table.key;
    const list=$('writeColumns');list.replaceChildren();
    for(const [action,items] of [['Add',additions],['Replace',replace],['Keep on disk',remaining]])if(items.length){
      const p=document.createElement('p'),b=document.createElement('b');b.textContent=action+'  ';
      p.append(b,items.join(', '));list.append(p)
    }
    $('writeInfo').textContent=joined?
      'Save As exports all measurements, joined columns and applied gates. Remove joined data before updating the original CSV.':writable?
      'A backup will be saved next to the original before updating it.'+(local?' Choose the folder containing this exact table when prompted.':''):
      'This session supports Save As. For direct updates, open a local CSV in Edge or Chrome, or launch with a writable table path.';
    const problem=joined?'':dirty?'Apply or discard your plot edits first. Save As includes only applied gates.':
      !names.length?'Apply a gate before updating the file.':stale.length?'Reapply dependent gates before updating the file · '+stale.join(', '):'';
    error(problem);
    $('confirmWrite').disabled=!writable||!!problem;
    $('confirmWrite').textContent=local&&!folder?'Choose folder & update':'Update CSV';
    $('saveCopy').disabled=!table.rows.length;
    dialog.showModal()
  }
  async function write(handle,bytes,check){
    const stream=await handle.createWritable();
    try{await stream.write(bytes);if(check)await check();await stream.close()}
    catch(e){await stream.abort().catch(()=>{});throw e}
  }
  async function saveBrowser(cfg,payload){
    // The classic file chooser grants read access only. Ask for the containing
    // directory once so that both the original and a sibling backup are writable.
    const dir=folder||await window.showDirectoryPicker({mode:'readwrite',id:'mosaic-csv'});
    const handle=await dir.getFileHandle(cfg.table.name);
    const verify=async()=>{
      const bytes=await (await handle.getFile()).arrayBuffer();
      invariant(await csvDigest(bytes)===cfg.csvRevision,'CSV changed or wrong folder. Reopen the table before saving.');
      return bytes
    };
    const bytes=await verify();
    const text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes);
    const merged=await json('compose',{...payload,text});
    const output=new TextEncoder().encode(merged.text);
    const revision=await csvDigest(output);
    const backup=cfg.table.name+'.'+crypto.randomUUID()+'.bak';
    const bak=await dir.getFileHandle(backup,{create:true});
    await write(bak,bytes);
    invariant(await csvDigest(await (await bak.getFile()).arrayBuffer())===cfg.csvRevision,'Backup verification failed.');
    await verify();await write(handle,output,verify);
    invariant(await csvDigest(await (await handle.getFile()).arrayBuffer())===revision,'Saved file changed. Check backup '+backup);
    folder=dir;
    return {backup,revision}
  }
  dialog.oncancel=e=>{if(active)e.preventDefault()};
  $('cancelSave').onclick=()=>dialog.close();
  $('saveCopy').onclick=()=>{if(get().table!==snapshot)return error('The table changed. Reopen Save CSV.');dialog.close();onExport()};
  $('confirmWrite').onclick=async()=>{
    const {table,cfg,base,joined}=get();
    if(joined)return;
    if(active)return;
    if(table!==snapshot)return error('The table changed. Reopen Save CSV.');
    block(true);error('');$('confirmWrite').textContent='Saving…';
    try{
      const columns=Object.fromEntries(table.defs.map(GateMath.name).map(k=>[k,table.rows.map(r=>GateData.status(table,k,r))]));
      const replace=Object.keys(columns).filter(k=>written.has(k)||base.binary.has(k));
      const payload={columns,replace,ids:table.rows.map(r=>r[table.key]),idColumn:table.key};
      const result=cfg.fromBrowser?await saveBrowser(cfg,payload):await json('writeback',{...payload,revision:cfg.csvRevision});
      cfg.csvRevision=result.revision;
      for(const d of table.defs)written.set(GateMath.name(d),d);
      dialog.close();toast('Saved '+cfg.table.name+' · backup '+result.backup,9000);onSaved()
    }catch(e){
      if(e.name!=='AbortError')error(e.name==='NotFoundError'?'Choose the folder containing '+cfg.table.name+'.':e.message);
      folder=null
    }finally{block(false);$('confirmWrite').textContent=cfg.fromBrowser?'Choose folder & update':'Update CSV'}
  };
  return {open,reset,busy,saved:()=>!!written.size}
}
