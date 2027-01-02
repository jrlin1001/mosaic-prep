'use strict';

const byId = id => document.getElementById(id);
const all = selector => Array.from(document.querySelectorAll(selector));
const sections = all('article section');
const navLinks = all('aside a[href^="#"],header .links a[href^="#"]');
const jump = document.querySelector('.jump select');
for (const a of all('aside a[href^="#"]')) jump.add(new Option(a.textContent, a.hash));
jump.add(new Option('Back to top', '#top'));
jump.addEventListener('change', () => {
  if (!jump.value) return;
  // The address may still refer to a section the reader scrolled away from.
  if (location.hash === jump.value) byId(jump.value.slice(1)).scrollIntoView();
  else location.hash = jump.value;
});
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

// Registered half-resolution composites from AppendDemo/Mosaic_Prep_Quickstart.html.
// Synthetic centroids in native pixels. Join truth/means.csv (loss_fraction = 1)
// to adaptive/cells_review.csv by CellID and group by QC_cycle_003.
async function appendExample() {
  const candidate = [
    [881,577], [969,601], [910,675], [956,570], [977,526], [930,686], [920,637], [911,518],
    [833,652], [947,518], [851,715], [865,687], [851,655], [807,698], [887,553], [817,568],
    [866,715], [899,697], [920,588], [935,598], [824,612], [818,645], [968,653], [820,596],
    [832,529], [921,544], [806,620], [825,702], [838,632], [942,659], [849,546], [807,584],
    [904,573], [924,561], [967,547], [899,654], [958,687], [835,603], [819,548], [906,541],
    [973,568], [885,532], [859,533], [850,561], [968,621], [938,644], [951,610], [953,644],
    [931,615], [836,554], [810,655], [873,565], [995,631], [796,610], [884,652], [984,652],
    [822,583], [935,531], [942,545], [882,701], [852,574], [980,634], [979,583], [815,675],
    [891,673], [903,641], [817,631], [979,678], [937,576], [850,668], [893,582], [923,655],
    [947,589], [905,557], [940,628], [956,702], [928,668], [836,584], [985,558], [876,674],
    [806,638], [954,671], [836,670], [846,689],
  ];
  const uncertain = [
    [993,529], [999,583], [789,643], [821,515], [984,505], [999,679], [967,507], [990,616],
    [910,716], [925,506], [852,513], [1002,715], [789,582], [997,547], [790,627], [795,558],
    [946,717], [793,523], [793,507],
  ];
  const cycles = [
    {markers: ['DNA_1','PanCK','CD45','CD31'], offset: [0,0], stats: ['Reference','—','—']},
    {markers: ['DNA_2','CD3','CD8','Ki67'], offset: [12,-8], stats: ['20 / 20','0.0015 px','0']},
    {markers: ['DNA_3','CD20','CD68','SMA'], offset: [-9,11], stats: ['20 / 20','0.0221 px','84']}
  ];
  const images = await Promise.all(cycles.map(async (_,i) => {
    const im = new Image();
    im.src = 'assets/append-' + (i+1) + '.webp';
    await im.decode();
    return im;
  }));
  const board = byId('appendSlide'), ctx = board.getContext('2d');
  const buttons = all('#appendExample button');
  const grid = byId('appendGrid'), zoom = byId('appendZoom'), flags = byId('appendFlags');
  let index = 2;
  function draw() {
    const {markers, offset, stats} = cycles[index];
    buttons.forEach((b,i) => b.setAttribute('aria-pressed',String(i === index)));
    all('#appendMarkers span').forEach((s,i) => {s.textContent = markers[i];});
    all('#appendReadout dd').forEach((s,i) => {s.textContent = stats[i];});
    const scale = zoom.checked ? 1.5 : 0.5;
    ctx.save();
    ctx.translate(board.width/2,board.height/2);
    ctx.scale(scale,scale);
    ctx.translate(zoom.checked ? -896 : -768,zoom.checked ? -612 : -624);
    ctx.drawImage(images[index],0,0,1536,1248);
    if (grid.checked) {
      ctx.lineWidth = 1.4/scale;
      ctx.strokeStyle = '#e9eaff88';
      for (let y=0;y<4;y++) for (let x=0;x<5;x++) {
        ctx.strokeRect(x*288+offset[0],y*288+offset[1],384,384);
      }
    }
    ctx.lineWidth = 2.4/scale;
    ctx.setLineDash([8/scale,5/scale]);
    ctx.strokeStyle = '#fff';
    ctx.strokeRect(784,500,224,224);
    ctx.setLineDash([]);
    if (flags.checked) {
      ctx.fillStyle = '#ffe38b';
      ctx.strokeStyle = '#71f7ff';
      ctx.lineWidth = 1.6/scale;
      for (const [x,y] of candidate) {
        ctx.beginPath(); ctx.arc(x,y,3,0,2*Math.PI); ctx.fill();
      }
      for (const [x,y] of uncertain) {
        ctx.beginPath(); ctx.arc(x,y,4,0,2*Math.PI); ctx.stroke();
      }
    }
    ctx.restore();
    // Native pixel spacing is 0.5 µm in both axes.
    const length = zoom.checked ? 50 : 100;
    ctx.fillStyle = '#070718cd';
    ctx.fillRect(18,board.height-80,2*length*scale+30,64);
    ctx.fillStyle = '#fff';
    ctx.font = 'bold 25px system-ui';
    ctx.fillText(length+' µm',33,board.height-48);
    ctx.fillRect(33,board.height-37,2*length*scale,5);
    byId('appendLegend').hidden = !flags.checked;
    board.setAttribute('aria-label','Synthetic cycle '+(index+1)+' showing '+markers.join(', ')+
      (zoom.checked ? ' around the square' : ' across the slide')+
      (index===2 ? ' with signal removed inside the square.' : ' with intact signal inside the square.')+
      (flags.checked ? ' Cycle 3 flags mark 84 candidates and 19 uncertain nuclei.' : ''));
  }
  buttons.forEach((b,i) => b.addEventListener('click',() => {index=i;draw();}));
  flags.addEventListener('change',() => {if (flags.checked) zoom.checked=true;draw();});
  grid.addEventListener('change',draw);
  zoom.addEventListener('change',draw);
  draw();
  byId('appendExample').hidden = false;
  trackSection();
}
appendExample().catch(() => {byId('appendExample').hidden = true;});

// The two H&E views are the original and the registered output of the synthetic
// Orion exercise. The reference IF image is Prep's three-channel rendering.
function pairComparison() {
  const stage = byId('pairStage'), wipe = byId('wipe'), zoom = byId('pairZoom');
  const modes = all('[data-fit]');
  function split() {
    stage.style.setProperty('--line-x', wipe.value + '%');
    wipe.setAttribute('aria-valuetext', wipe.value + '% fluorescence, ' + (100 - wipe.value) + '% H&E');
  }
  wipe.addEventListener('input', split);
  modes.forEach(button => button.addEventListener('click', () => {
    const aligned = button.dataset.fit === 'aligned';
    modes.forEach(item => item.setAttribute('aria-pressed', String(item === button)));
    byId('pairedHE').hidden = !aligned;
  }));
  zoom.addEventListener('click', () => {
    zoom.setAttribute('aria-pressed', String(stage.classList.toggle('zoomed')));
  });
  split();
  byId('pairExample').hidden = false;
}

// Match the desktop app's clipping and image-relative center coordinates.
// Display-sized crops are scaled to the 1,536 × 1,248 px synthetic reference.
function revisitExample() {
  const view = byId('pinView'), box = byId('pinBox'), size = byId('pinSize');
  const width = 1536, height = 1248;
  let cx, cy;
  function position(x, y) {
    const side = Number(size.value);
    const left = Math.max(0, Math.min(width - side, Math.floor(x) - side / 2));
    const top = Math.max(0, Math.min(height - side, Math.floor(y) - side / 2));
    cx = left + side / 2;
    cy = top + side / 2;
    box.style.left = 100 * left / width + '%';
    box.style.top = 100 * top / height + '%';
    box.style.width = 100 * side / width + '%';
    box.style.height = 100 * side / height + '%';
    byId('pinOrigin').textContent = left + ', ' + top + ' px';
    byId('pinCenter').textContent = cx / 2 + ', ' + cy / 2 + ' µm';
  }
  function reset() { position(896, 612); }
  view.addEventListener('click', e => {
    if (!e.detail) return reset();
    const b = view.getBoundingClientRect();
    position((e.clientX - b.left) * width / b.width, (e.clientY - b.top) * height / b.height);
  });
  view.addEventListener('keydown', e => {
    const d = {ArrowLeft:[-1,0], ArrowRight:[1,0], ArrowUp:[0,-1], ArrowDown:[0,1]}[e.key];
    if (!d) return;
    e.preventDefault();
    const step = e.shiftKey ? 1 : 16;
    position(cx + step * d[0], cy + step * d[1]);
  });
  size.addEventListener('change', () => position(cx, cy));
  byId('pinReset').addEventListener('click', reset);
  reset();
  byId('pinExample').hidden = false;
}
pairComparison();
revisitExample();
trackSection();

const exampleCycle = byId('example-cycle');
function reportRotation() {
  const { angle, corner, action } = exampleCycle.selectedOptions[0].dataset;
  const decision = action === 'corrected'
    ? 'Prep applied the correction and refined the tile positions.'
    : 'Below 0.1 px, Prep left the cycle unrotated.';
  byId('example-result').textContent =
    `Cycle ${exampleCycle.value} · ${angle}° estimated correction · ${corner} px at a corner · 7 of 7 fields usable. ${decision}`;
}
exampleCycle.addEventListener('change', reportRotation);
reportRotation();
