// Unified input check. Only paths are sent to the local app. Use the same forms
// and job handlers as manual selection for all processing and validation.
;(() => {
  const desk = $('importDesk')
  desk.innerHTML = `
    <div class="intake-top">
      <h3>Local workspace</h3>
      <button id="importBack" class="ghost" hidden>← Back to slide</button>
    </div>
    <div class="intake-intro">
      <h1>Open images or a project</h1>
      <p>Start with tiles, a stitched slide or a saved project. Check the input before choosing how to process it.</p>
    </div>
    <div id="importBox">
      <label for="importPath">Local file or folder</label>
      <div class="intake-input">
        <input id="importPath" placeholder="Paste a path here" spellcheck="false" autocomplete="off">
        <button id="detectInput" class="primary">Check input</button>
      </div>
      <div class="intake-browse">
        <button id="importFile"><svg viewBox="0 0 20 20"><path d="M4 2h8l4 4v12H4Z M11 2v5h5M7 11h6M7 14h4"/></svg>Browse file</button>
        <button id="importFolder"><svg viewBox="0 0 20 20"><path d="M2 4h6l2 2h8v10H2ZM2 8h16"/></svg>Browse folder</button>
        <small>Images stay on this computer</small>
      </div>
      <div id="importStatus" role="status" hidden></div>
      <div id="importPreview" hidden>
        <b id="importType"></b>
        <div id="importFacts"></div>
        <p id="importAdvice"></p>
        <div class="intake-actions">
          <button id="importContinue" class="primary"></button>
          <button id="importAppend">Append to current slide</button>
          <button id="importPair">Pair with current IF</button>
        </div>
      </div>
    </div>
    <div class="intake-manual"><h3>Choose a workflow</h3></div>`

  const input = $('importPath')
  const box = $('importBox')
  desk.querySelector('.intake-manual').append($('demo'))
  const manual = {
    new: ['Raw tiles', 'MCMICRO or tile grid'],
    stitched: ['Stitched / Orion', 'IF stack or channel files'],
    open: ['Open project', 'Folder or project.json'],
    batchOpen: ['Batch', 'Slide list or saved run']
  }
  for (const [id, [title, detail]] of Object.entries(manual)) {
    const small = document.createElement('small')
    small.textContent = detail
    txt(id, title)
    $(id).append(small)
  }

  // If the user chooses a scene or workflow explicitly, keep their path.
  for (const id of ['new', 'open', 'stitched']) {
    $(id).addEventListener('click', () => {
      if (!$('landing').hidden && input.value.trim()) {
        $(id === 'stitched' ? 'imagePath' : 'path').value = input.value
      }
    })
  }

  let view = null, ticket = 0, suggestion = null
  function status(message, error = false) {
    txt('importStatus', message)
    $('importStatus').classList.toggle('problem', error)
    show('importStatus', !!message)
  }
  function reset() {
    ++ticket
    $('detectInput').disabled = false
    suggestion = null
    show('importPreview', false)
    status('')
  }
  function load(current) {
    view = current
    input.value = ''
    reset()
    show('importBack', !!view)
    $('importBack').title = view?.title || ''
    txt('importBack', '← Back to ' + (view?.title || 'slide'))
  }
  function open() {
    load(v)
    PrepView.shell(false)
    input.focus()
  }
  $('importBack').onclick = () => window.returnToSlide()
  const plural = (n, word) => n.toLocaleString() + ' ' + word + (n === 1 ? '' : 's')

  function preview(a) {
    const data = []
    if (a.cycles) data.push(plural(a.cycles, 'cycle'))
    if (a.fields) data.push(plural(a.fields, 'field'))
    if (a.channels) data.push(plural(a.channels, 'channel'))
    if (a.slides) data.push(plural(a.slides, 'slide'))
    if (a.status) data.push(a.status)
    if (a.size) data.push(a.size[1].toLocaleString() + ' × ' + a.size[0].toLocaleString() + ' px' + (a.fields ? ' per field' : ''))
    if (a.pixel) data.push(+Number(a.pixel).toPrecision(6) + ' µm/px')
    const info = {
      project: ['Mosaic Prep project', 'Open project', 'Prep will check the source files and reopen the saved assembly.'],
      raw: [a.grid ? 'Grid tiles' : 'Multi-field acquisition', 'Review assembly settings',
        (a.supplied ? 'Illumination profiles found. ' : '') + (a.grid ? 'Check the tile overlap and reference marker.' : 'Check the reference marker and correction mode.')],
      stitched: [a.files > 1 ? 'Single-channel TIFFs' : 'Stitched fluorescence image', 'Review slide settings',
        (a.scenes > 1 ? 'Check the selected series. ' : '') + 'Suggested reference marker · ' + a.reference + '. Confirm the pixel size before import.'],
      pair: ['Companion image', 'Pair with current IF', view ? 'Check the matching DNA channel and tissue section before alignment.' : 'Open the IF project first. Then choose Pair H&E / IHC and select this image.'],
      batch: ['Batch manifest', 'Set up batch', 'Review the manifest and select an empty output folder before starting.'],
      resume: ['Saved batch', 'View saved run', 'Check completed stages before resuming.']
    }[a.kind]
    txt('importType', info[0])
    txt('importFacts', data.join('   ·   '))
    const canAppend = !!view && ['raw', 'stitched'].includes(a.kind)
    const mismatch = canAppend && a.pixel && Math.abs(a.pixel - view.pixel) > 0.0001
    const reason = mismatch ? ' Pixel size differs from the current slide (' + Number(view.pixel.toPrecision(6)) + ' µm/px). Use matching calibration to append.' : ''
    txt('importAdvice', info[2] + reason)
    txt('importContinue', info[1])
    show('importContinue', a.kind !== 'pair' || !!view)
    show('importAppend', canAppend && !mismatch)
    show('importPair', !!view && a.kind === 'stitched' && a.channels === 1 && a.files === 1)
    status('')
    show('importPreview')
    suggestion = a
  }
  async function check() {
    reset()
    const path = pathVal('importPath')
    if (!path) { status('Paste a path or browse for a file or folder.', true); input.focus(); return }
    const token = ticket
    status('Checking local metadata…')
    $('detectInput').disabled = true
    try {
      const result = await api('detectInput', {path})
      if (token === ticket) preview(result)
    } catch (e) {
      if (token === ticket) status(e.message, true)
    } finally {
      if (token === ticket) $('detectInput').disabled = false
    }
  }
  async function browse(file) {
    const token = ++ticket
    $('detectInput').disabled = false
    status('')
    try {
      const a = await api('browse', {file})
      if (token === ticket && a.path) {
        input.value = a.path
        await check()
      }
    } catch (e) {
      if (token === ticket) status(e.message, true)
    }
  }
  function route(append = false, companion = false) {
    if (!suggestion) return
    const {kind, path} = suggestion
    if (kind === 'pair' || companion) {
      window.returnToSlide()
      $('pairOpen').click()
      $('companionPath').value = path
      $('companionPath').oninput()
      $('readPair').click()
    } else if (kind === 'project') {
      job('open', {path, device:$('device').value})
    } else if (kind === 'raw') {
      if (append) window.returnToSlide()
      pick(false, append)
      $('path').value = path
      $('inspect').click()
    } else if (kind === 'stitched') {
      if (append) window.returnToSlide()
      openStitched(append)
      $('imagePath').value = path
      $('readBase').click()
    } else {
      $('batchOpen').click()
      $('bOutput').value = kind === 'resume' ? path : ''
      $('bOutput').oninput()
      if (kind === 'resume') $('bInspect').click()
      else {
        $('bInputs').open = true
        $('bFile').checked = true
        $('bFile').onchange()
        $('bJSON').value = path
      }
    }
  }
  input.oninput = reset
  input.onkeydown = e => { if (e.key === 'Enter' && !$('detectInput').disabled) check() }
  $('detectInput').onclick = check
  $('importFile').onclick = () => browse(true)
  $('importFolder').onclick = () => browse(false)
  $('importContinue').onclick = () => route()
  $('importAppend').onclick = () => route(true)
  $('importPair').onclick = () => route(false, true)

  // Browsers normally omit the absolute path from a dropped file. Do not
  // guess the path from a filename or upload a slide to work around that.
  const landing = $('landing')
  landing.ondragover = e => { e.preventDefault(); box.classList.add('over') }
  landing.ondragleave = e => { if (!landing.contains(e.relatedTarget)) box.classList.remove('over') }
  landing.ondrop = e => {
    e.preventDefault()
    box.classList.remove('over')
    reset()
    const transfer = e.dataTransfer
    let path = (transfer.getData('text/plain') || transfer.getData('text/uri-list')).trim().replace(/^"|"$/g, '')
    if (/^file:\/\/\//i.test(path) && !/[\r\n]/.test(path)) {
      try {
        path = decodeURIComponent(new URL(path).pathname).replace(/^\/([A-Za-z]:\/)/, '$1')
      } catch { path = '' }
    }
    if (transfer.files.length > 1 || !/^(?:\/|[A-Za-z]:[\\/]|~\/)/.test(path) || /[\r\n]/.test(path)) {
      status('Drop a single path as text, or use Browse file or Browse folder for local images.', true)
      return
    }
    input.value = path
    input.focus()
    status('Select Check input to inspect this path.')
  }
  window.ImportDesk = {open, load}
  load(v)
})()
