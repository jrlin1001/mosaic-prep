'use strict';

// Display planes from the synthetic Orion demo, rendered by Prep with locked
// contrast at x=225, y=120, w=400, h=352. Only desk-shift uses the displaced
// second acquisition from the validation/v18 positive control.
(async function workspaceTour() {
  const get = id => document.getElementById('desk' + id);
  const tabs = [...document.querySelectorAll('.deskTabs button')];
  const canvas = get('Canvas');
  const ctx = canvas.getContext('2d');
  const layer = document.createElement('canvas');
  layer.width = canvas.width;
  layer.height = canvas.height;
  const paint = layer.getContext('2d');
  const images = {};
  const markers = [
    {name: 'DNA_1', plane: 'dna', color: '#788cff'},
    {name: 'CD45', plane: 'cd45', color: '#27e6bf'},
    {name: 'SMA', plane: 'sma', color: '#ff4f88'}
  ];
  let panel, saved, shifted, outlines, decision;

  try {
    await Promise.all(['dna', 'cd45', 'sma', 'registered', 'shift', 'labels'].map(async name => {
      const img = new Image();
      img.src = 'assets/desk-' + name + '.jpg';
      await img.decode();
      images[name] = img;
    }));
  } catch {
    get('Source').textContent = 'Tour images unavailable. Use the steps below with the downloaded Orion demo.';
    return;
  }

  for (const m of markers) {
    const row = document.createElement('div');
    row.innerHTML = `
      <input type="color" aria-label="${m.name} color" value="${m.color}">
      <button aria-pressed="true">${m.name}</button>
      <input type="range" min="0.1" max="2" step="0.05" value="1" aria-label="${m.name} gain">`;
    get('Markers').append(row);
    [m.tint, m.toggle, m.gain] = row.children;
    m.toggle.onclick = () => {
      m.toggle.setAttribute('aria-pressed', !visible(m));
      render();
    };
    m.tint.oninput = m.gain.oninput = render;
  }

  function visible(m) {
    return m.toggle.getAttribute('aria-pressed') === 'true';
  }

  function add(name, color, gain = 1) {
    paint.globalCompositeOperation = 'source-over';
    paint.filter = 'brightness(' + gain + ')';
    paint.drawImage(images[name], 0, 0);
    paint.filter = 'none';
    paint.globalCompositeOperation = 'multiply';
    paint.fillStyle = color;
    paint.fillRect(0, 0, layer.width, layer.height);
    ctx.globalCompositeOperation = 'lighter';
    ctx.drawImage(layer, 0, 0);
  }

  function render() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    let label, description;
    if (panel === 'deskReview') {
      add('dna', '#00ff00');
      add(shifted ? 'shift' : 'registered', '#ff00ff');
      label = shifted ? 'Control · +6 px' : 'Registered';
      description = 'Overlay of DNA_1 and DNA_2, ' + label;
      get('Shift').setAttribute('aria-pressed', shifted);
      get('Fit').setAttribute('aria-pressed', !shifted);
      get('Result').textContent = shifted ?
        'Flagged · 6.000 px residual. Would you revisit this field?' :
        'The original registration brings the nuclei back into alignment.';
      get('Revisit').disabled = get('Accept').disabled = !shifted;
      get('Revisit').setAttribute('aria-pressed', decision === 'Revisit');
      get('Accept').setAttribute('aria-pressed', decision === 'Accepted');
      get('Decision').textContent = 'Shifted control · ' + decision + ' · Flag retained';
    } else if (panel === 'deskMeasure') {
      if (outlines) ctx.drawImage(images.labels, 0, 0);
      else add('dna', markers[0].color);
      label = outlines ? 'DNA_1 + Mask' : 'DNA_1';
      description = outlines ? 'DNA_1 with nuclear mask outlines' : 'DNA_1 without outlines';
      get('Mask').setAttribute('aria-pressed', outlines);
    } else {
      const selected = markers.filter(visible);
      for (const m of selected) add(m.plane, m.tint.value, m.gain.value);
      const names = selected.map(m => m.name).join(' · ');
      get('Selection').textContent = names || 'Select a marker in Channels first.';
      get('Save').disabled = !selected.length;
      label = names ? 'IF' : 'All markers hidden';
      description = names ? 'IF group with ' + names : label;
    }
    canvas.setAttribute('aria-label', 'Synthetic Orion crop. ' + description);
    get('Caption').textContent = label;
  }

  function select(button) {
    panel = button.getAttribute('aria-controls');
    for (const tab of tabs) {
      tab.setAttribute('aria-pressed', tab === button);
      document.getElementById(tab.getAttribute('aria-controls')).hidden = tab !== button;
    }
    render();
  }

  function apply(group) {
    markers.forEach((m, i) => {
      m.toggle.setAttribute('aria-pressed', group ? group[i].on : true);
      m.tint.value = group ? group[i].tint : m.color;
      m.gain.value = group ? group[i].gain : 1;
    });
  }

  for (const tab of tabs) tab.onclick = () => select(tab);
  get('Save').onclick = () => {
    saved = markers.map(m => ({on: visible(m), tint: m.tint.value, gain: m.gain.value}));
    get('Restore').disabled = false;
    get('Group').textContent = 'Group saved. Change a marker, then restore.';
  };
  get('Restore').onclick = () => {
    apply(saved);
    get('Group').textContent = 'Saved colors, gains and markers restored.';
    render();
  };
  get('Shift').onclick = () => { shifted = true; render(); };
  get('Fit').onclick = () => { shifted = false; render(); };
  get('Revisit').onclick = () => { decision = 'Revisit'; render(); };
  get('Accept').onclick = () => { decision = 'Accepted'; render(); };
  get('Mask').onclick = () => { outlines = !outlines; render(); };
  get('Reset').onclick = () => {
    saved = null;
    shifted = outlines = true;
    decision = 'Pending';
    get('Restore').disabled = true;
    get('Group').textContent = 'Try hiding CD45 after saving.';
    apply();
    select(tabs[0]);
  };
  get('Reset').click();
  document.querySelector('.deskTour').hidden = false;
})();
