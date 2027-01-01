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

// The two nuclear channels are unshifted native QC previews. Only the view is translated.
async function registrationExample() {
  const lab=byId('shiftLab'), board=byId('shiftView'), pen=board.getContext('2d');
  const x=byId('moveX'), y=byId('moveY');
  const [fixed,moving]=await Promise.all([1,10].map(async (channel) => {
    const im=new Image();
    im.src='assets/qc-DNA_'+channel+'.png';
    await im.decode();
    const plane=document.createElement('canvas');
    plane.width=im.width; plane.height=im.height;
    const g=plane.getContext('2d');
    g.drawImage(im,0,0);
    g.globalCompositeOperation='multiply';
    g.fillStyle=channel===1?'#00d9ff':'#ff407d';
    g.fillRect(0,0,plane.width,plane.height);
    return plane;
  }));
  function draw(){
    const dx=4+Number(x.value),dy=-3+Number(y.value);
    pen.globalCompositeOperation='source-over';
    pen.drawImage(fixed,-16,-16);
    pen.globalCompositeOperation='lighter';
    pen.drawImage(moving,dx-16,dy-16);
    pen.globalCompositeOperation='source-over';
    pen.fillStyle='#080917c9';pen.fillRect(10,board.height-37,94,30);
    pen.fillStyle='#fff';pen.font='bold 12px system-ui';
    pen.fillText('50 µm',20,board.height-22);
    pen.fillRect(20,board.height-17,50/0.65,3);
    byId('valX').textContent=Number(x.value).toFixed(2)+' px';
    byId('valY').textContent=Number(y.value).toFixed(2)+' px';
    byId('residual').textContent=Math.hypot(dx,dy).toFixed(2)+' px from original';
  }
  x.oninput=y.oninput=draw;
  byId('estimate').onclick=()=>{x.value=-3.95;y.value=2.88;draw();};
  byId('displace').onclick=()=>{x.value=0;y.value=0;draw();};
  lab.hidden=false;byId('shiftNote').hidden=false;
  draw();trackSection();
}
registrationExample().catch(()=>{byId('shiftLab').hidden=true;});

// Measured values from validation/v09/results.json, grouped by the last changed cycle.
const savedCycles = {
  '9': ['0.121 px', '220 labels', '1,768 labels', 'Prep retained 32 channels and measured 4. Field 28 was flagged. The batch paused after saving this stage.'],
  '10': ['0.281 px', '233 labels', '2,543 labels', 'After restart, Prep retained 36 channels and measured 4. Fields 15, 23 and 28 were flagged.'],
  'edit': ['0.086 px', '235 labels', '2,471 labels', 'With 27 landmarks, Prep remeasured cycle 10. The same three fields stayed flagged. All earlier measurements were unchanged.']
};
for (const button of all('[data-cycle]')) {
  button.addEventListener('click', () => {
    const saved = savedCycles[button.dataset.cycle];
    all('[data-cycle]').forEach(b => b.setAttribute('aria-pressed', String(b === button)));
    all('#cycleStats strong').forEach((el, i) => { el.textContent = saved[i]; });
    byId('cycleText').textContent = saved[3];
  });
}
