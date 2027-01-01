// Main-slide comparison and the pair dialog use exactly the same saved fits.
(() => {
  const controls = $('pairControls')
  const chooser = document.createElement('select')
  const toggle = document.createElement('button')
  const note = document.createElement('small')
  chooser.id = 'pairViewChoice'
  chooser.setAttribute('aria-label', 'Saved histology fit')
  toggle.id = 'pairViewAlignment'
  note.setAttribute('role', 'status')
  controls.append(chooser, toggle, note)
  for (const event of ['pointerdown', 'wheel', 'click', 'dblclick']) {
    controls.addEventListener(event, e => e.stopPropagation())
  }

  let folder = null, aligned = true, generation = 0
  const metadata = new Map()
  const label = id => id.slice(5, 9) + '-' + id.slice(9, 11) + '-' + id.slice(11, 13) +
    ' · ' + id.slice(14, 16) + ':' + id.slice(16, 18) + ':' + id.slice(18, 20) +
    ' · ' + id.slice(-6)

  function update() {
    const info = metadata.get(chooser.value)
    const serial = info?.section === 'serial'
    toggle.textContent = aligned ? 'Aligned' : 'Original'
    toggle.setAttribute('aria-pressed', String(aligned))
    toggle.title = aligned ? 'Show the companion before alignment' : 'Show the registered companion'
    const text = []
    if (serial) text.push('Serial section · regions only')
    if (!aligned) text.push(info?.calibrated === false ? 'Assuming equal pixel sizes' : 'Top-left origin')
    note.textContent = text.join(' · ')
    note.hidden = !text.length
    chooser.title = info ? info.name + ' · ' + info.marker + ' · ' + chooser.value : chooser.value
  }

  function load(view, preferred) {
    const same = folder === view?.folder
    const chosen = preferred || (same && chooser.value)
    const ids = view?.pairs || []
    folder = view?.folder
    generation++
    if (!same) metadata.clear()
    if (!same || preferred) aligned = true
    chooser.replaceChildren(...ids.map(id => {
      const info = metadata.get(id)
      return new Option(info ? info.kind + ' · ' + info.name + ' · ' + label(id) : label(id), id)
    }))
    if (ids.includes(chosen)) chooser.value = chosen
    update()
  }

  function changed() {
    generation++
    update()
    window.PrepView.refreshPair()
  }
  chooser.onchange = () => { aligned = true; changed() }
  toggle.onclick = () => { aligned = !aligned; changed() }

  async function image(rect, scale) {
    const id = chooser.value, token = generation
    if (!id) throw Error('Pair a companion slide before comparing it with IF.')
    const result = await api('pairPreview', {
      folder, id, rect, scale, aligned, digest: metadata.get(id)?.digest
    })
    const {data, ...info} = result
    if (generation === token) {
      metadata.set(id, info)
      chooser.selectedOptions[0].textContent = info.kind + ' · ' + info.name + ' · ' + label(id)
      update()
    }
    return data
  }
  window.PairView = {load, image}
})()
