'use strict';

const byId = id => document.getElementById(id);
const all = selector => Array.from(document.querySelectorAll(selector));
const sections = all('article section');
const navLinks = all('aside a[href^="#"],header .links a[href^="#"]');
const jump = document.querySelector('.jump select');
for (const a of all('aside a[href^="#"]')) jump.add(new Option(a.textContent, a.hash));
jump.add(new Option('Back to top', '#top'));
jump.addEventListener('change', () => { if (jump.value) location.hash = jump.value; });
function trackSection() {
  let active = '';
  for (const s of sections) {
    if (s.getBoundingClientRect().top <= 128) active = '#' + s.id;
  }
  if (window.innerHeight + scrollY >= document.documentElement.scrollHeight - 4) active = '#help';
  for (const a of navLinks) {
    if (a.hash === active) a.setAttribute('aria-current', 'location');
    else a.removeAttribute('aria-current');
  }
  jump.value = active;
}
window.addEventListener('scroll', trackSection, {passive: true});
window.addEventListener('resize', trackSection);
trackSection();

const dialog = document.querySelector('dialog');
if (dialog.showModal) {
  for (const a of all('.shot')) a.addEventListener('click', e => {
    if (e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    const img = dialog.querySelector('img');
    img.src = a.href;
    img.alt = a.querySelector('img').alt;
    dialog.showModal();
  });
  dialog.addEventListener('click', () => dialog.close());
}

// The default link remains useful during a build or if GitHub rate-limits requests.
async function linkWindows() {
  const response = await fetch('https://api.github.com/repos/jrlin1001/mosaic-prep/releases/tags/v0.5.0',
    {credentials:'omit',referrerPolicy:'no-referrer'});
  if (!response.ok) return;
  const release = await response.json();
  const name = 'Mosaic-Prep-0.5.0-Windows-x64.zip';
  if (!release.assets.some(a => a.name === name && a.state === 'uploaded' && a.size > 0)) return;
  const install = byId("install").firstChild;
  install.textContent = install.textContent.replace("Once the standalone ZIP is available, extract it", "Extract the standalone ZIP");
  for (const a of all('[data-windows]')) {
    a.href = 'https://github.com/jrlin1001/mosaic-prep/releases/download/v0.5.0/' + name;
    a.querySelector('span').textContent = a.classList.contains('button') ? 'Windows ZIP' : 'Download Windows ZIP';
  }
}
linkWindows().catch(() => {});

// Unmodified display tiles from the 4× Exemplar-002 story, level 0, columns 1 and 2, row 0.
// Markers 0, 2, 1 and 5 correspond to DNA_1, CD45, KERATIN and CD8A in this story.
async function practice() {
  const canvas = byId('tissue');
  const ctx = canvas.getContext('2d');
  const buttons = all('[data-layer]');
  const presets = all('[data-cycles]');
  const layers = await Promise.all(buttons.map(async button => {
    const layer = document.createElement('canvas');
    layer.width = canvas.width;
    layer.height = canvas.height;
    const pen = layer.getContext('2d');
    await Promise.all([1,2].map(async x => {
      const tile = new Image();
      tile.src = 'assets/marker-' + button.dataset.layer + '-' + x + '.png';
      await tile.decode();
      pen.drawImage(tile, 512*x-806, -117);
    }));
    pen.globalCompositeOperation = 'multiply';
    pen.fillStyle = button.style.getPropertyValue('--color');
    pen.fillRect(0,0,layer.width,layer.height);
    return layer;
  }));
  function render() {
    ctx.fillStyle = '#000';
    ctx.fillRect(0,0,canvas.width,canvas.height);
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';
    const markers = [];
    buttons.forEach((button, i) => {
      if (button.getAttribute('aria-pressed') !== 'true') return;
      ctx.drawImage(layers[i], 0, 0);
      markers.push(button.textContent);
    });
    ctx.restore();
    // Acquisition pitch 0.65 µm per pixel × 4 downsample.
    ctx.fillStyle = '#0e0e18ca';
    ctx.fillRect(11,canvas.height-42,105,34);
    ctx.fillStyle = '#fff';
    ctx.fillRect(25,canvas.height-18,200/2.6,3);
    ctx.font = 'bold 15px system-ui, sans-serif';
    ctx.fillText('200 µm',35,canvas.height-23);
    canvas.setAttribute('aria-label','Exemplar-002 tissue with ' + markers.join(', ') + ' at fourfold downsampling.');
    trackSection();
  }
  presets.forEach(preset => preset.addEventListener('click', () => {
    const old = preset.dataset.cycles === '8';
    presets.forEach(p => p.setAttribute('aria-pressed', String(p === preset)));
    buttons.forEach((button,i) => {
      button.disabled = old && i>=2;
      button.setAttribute('aria-pressed', String(!button.disabled));
    });
    render();
  }));
  buttons.forEach(button => button.addEventListener('click', () => {
    const on = button.getAttribute('aria-pressed') === 'true';
    if (on && buttons.filter(b => b.getAttribute('aria-pressed') === 'true').length === 1) return;
    button.setAttribute('aria-pressed',String(!on));
    render();
  }));
  byId('hint').textContent = 'Switch to 8 cycles to hide KERATIN and CD8A, or toggle individual markers.';
  byId('fallback').hidden = true;
  byId('lab').hidden = false;
  render();
}
practice().catch(() => { byId('fallback').hidden = false; byId('lab').hidden = true; });
