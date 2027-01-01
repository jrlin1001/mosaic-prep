/* Local image sources for Mosaic Data. Uses Mosaic Viewer 2.6 exhibit, tile,
 * camera and layer conventions. The selected HTML is never mounted or run. */
(function (root) {
  'use strict';
  const MiB = 1024 * 1024, utf8 = new TextDecoder('utf-8', {fatal:true, ignoreBOM:true});
  const palette = ['818cff', '40e7bf', 'ff5282', 'ffbd54', '72d7ff', 'c18aff', 'fc644d', 'bbeb6d'];
  const check = (test, message) => { if (!test) throw new Error(message); };
  const clamp = (n, a, b) => Math.max(a, Math.min(b, n));
  const validSize = n => Number.isSafeInteger(n) && n > 0;
  const titleOf = file => (file.name || 'Image').replace(/(?:\.ome)?\.[^.]+$/i, '');
  const gain = n => clamp(Number(n ?? 100) || 0, 0, 200);
  const color = (value, i) => /^#?[\da-f]{6}$/i.test(value || '') ?
    '#' + String(value).replace(/^#/, '') : '#' + palette[i % palette.length];
  const mixOf = list => list.map(({on, gain, color}) => ({on, gain, color}));
  const canvas = (width, height) => Object.assign(document.createElement('canvas'), {width, height});
  const bytes = async (file, a, b) => new Uint8Array(await file.slice(a, Math.min(b, file.size)).arrayBuffer());
  const json = data => JSON.parse(utf8.decode(data).replace(/^\uFEFF/, ''));
  const tileName = /(?:^|\/)\d+_\d+_\d+\.(?:jpe?g|png|webp)$/i;
  function path(...parts) {
    const fields = parts.join('/').replaceAll('\\', '/').split('/').filter(x => x && x !== '.');
    check(!fields.some(x => x === '..' || /[:?#%\0]/.test(x)), 'Use relative paths inside the story package.');
    return fields.join('/');
  }
  function fromBase64(str) {
    const raw = atob(str), data = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i++) data[i] = raw.charCodeAt(i);
    return data;
  }
  function mime(key) {
    return 'image/' + key.split('.').pop().toLowerCase().replace(/^jpg$/, 'jpeg');
  }

  // Parse the bounded UTF-8 JSON header. Index offsets instead of loading a
  // second copy of the story's (potentially hundreds of MB) base64 payload.
  async function embedded(file) {
    const tag = /<script\b(?=[^>]*\bid=["']payload["'])(?=[^>]*\btype=["']application\/json["'])[^>]*>/i;
    const endTag = '</scr' + 'ipt>', sep = endTag + '<script type="application/octet-stream" class="mosaic-block">';
    let head, start, end;
    for (let n = 2 * MiB; n <= 32 * MiB; n *= 2) {
      // The last character of this bounded prefix may be a partial UTF-8 sequence.
      head = new TextDecoder('utf-8',{ignoreBOM:true}).decode(await bytes(file,0,Math.min(n,17000000)));
      const m = head.match(tag);
      check(m && m.index < MiB, 'Select an embedded Mosaic story HTML or a published ZIP.');
      start = m.index + m[0].length;
      end = head.indexOf(endTag, start);
      if (end > start || file.size <= n) break;
    }
    check(end > start && end - start <= 16e6, 'Incomplete or oversized Mosaic story settings.');
    const p = JSON.parse(head.slice(start, end));
    check(p.exhibit && !p.linked, 'Linked story HTML needs its tiles. Open the complete published ZIP.');
    const assets = new Map();
    if (Array.isArray(p.tiles)) {
      check(validSize(p.blockSize) && p.tiles.length <= 200000, 'Invalid Mosaic tile index.');
      let offset = new TextEncoder().encode(head.slice(0, end)).length;
      for (const [key, size] of p.tiles) {
        check(typeof key === 'string' && tileName.test(key) && validSize(size) && size <= 32e6 &&
          Math.ceil(size / p.blockSize) <= 4096, 'Invalid Mosaic tile.');
        const prefix = sep + 'data:' + mime(key) + ';base64,', base = offset;
        const count = Math.ceil(size / p.blockSize);
        offset += count * prefix.length + (count - 1) * Math.ceil(p.blockSize / 3) * 4 +
          Math.ceil((size - (count - 1) * p.blockSize) / 3) * 4;
        const stop = offset;
        check(stop + endTag.length <= file.size, 'Truncated Mosaic tile data.');
        assets.set(key, async () => {
          const text = utf8.decode(await bytes(file, base, stop + endTag.length));
          const chunks = [];
          let pos = 0;
          for (let i = 0; i < size; i += p.blockSize) {
            const length = Math.min(size - i, p.blockSize);
            check(text.startsWith(prefix, pos), 'Unexpected Mosaic tile encoding.');
            pos += prefix.length;
            const next = pos + Math.ceil(length / 3) * 4;
            const data = fromBase64(text.slice(pos, next));
            pos = next;
            check(data.length === length && text.startsWith(endTag, pos), 'Truncated Mosaic tile block.');
            chunks.push(data);
          }
          return new Blob(chunks, {type: mime(key)});
        });
      }
    } else {
      for (const [key, value] of Object.entries(p.assets || {})) {
        if (!tileName.test(key)) continue;
        check(typeof value === 'string' && /^data:image\/(jpeg|png|webp);base64,/i.test(value), 'Invalid embedded image.');
        assets.set(key, async () => new Blob([fromBase64(value.slice(value.indexOf(',') + 1))], {type:mime(key)}));
      }
    }
    return story(p.exhibit, assets, file);
  }

  // ZIP central-directory access keeps large collections of compressed image
  // tiles on disk. We never extract paths or interpret the ZIP's index.html.
  const crcTable = Uint32Array.from({length:256}, (_, a) => {
    for (let i = 0; i < 8; i++) a = a & 1 ? 0xedb88320 ^ (a >>> 1) : a >>> 1;
    return a;
  });
  function crc32(out) {
    let sum = -1;
    for (let i = 0; i < out.length; i++) sum = crcTable[(sum ^ out[i]) & 255] ^ (sum >>> 8);
    return (sum ^ -1) >>> 0;
  }
  async function unzipEntry(file, off, method, length, size, crc, directory) {
    const header = new DataView((await bytes(file, off, off + 30)).buffer);
    check(header.byteLength === 30 && header.getUint32(0, true) === 0x04034b50 &&
      !(header.getUint16(6, true) & 1) && header.getUint16(8, true) === method, 'Bad ZIP entry.');
    const start = off + 30 + header.getUint16(26, true) + header.getUint16(28, true);
    check(start + length <= directory, 'Incomplete ZIP entry.');
    const compressed = await bytes(file, start, start + length);
    let out = compressed;
    if (method === 8) {
      const reader = new Blob([compressed]).stream().pipeThrough(new DecompressionStream('deflate-raw')).getReader();
      let at = 0;
      out = new Uint8Array(size);
      for (;;) {
        const {value, done} = await reader.read();
        if (done) break;
        if (at + value.length > size) {
          await reader.cancel();
          throw new Error('Excess ZIP data.');
        }
        out.set(value, at); at += value.length;
      }
      check(at === size, 'Truncated ZIP data.');
    }
    check(size === out.length && crc32(out) === crc, 'Damaged ZIP entry.');
    return out;
  }
  async function zipEntries(file, {limit, maxFiles = 65534, maxExpanded = Infinity}) {
    const tail = new DataView((await bytes(file, Math.max(0, file.size - 65557), file.size)).buffer);
    let e = tail.byteLength - 22;
    while (e >= 0 && (tail.getUint32(e, true) !== 0x06054b50 ||
      tail.getUint16(e + 20, true) + e + 22 !== tail.byteLength)) e--;
    check(e >= 0 && tail.getUint32(e + 4, true) === 0, 'Select a complete single-volume ZIP file.');
    const count = tail.getUint16(e + 10, true), length = tail.getUint32(e + 12, true), base = tail.getUint32(e + 16, true);
    check(count === tail.getUint16(e + 8, true) && count < 65535 && length <= 32 * MiB &&
      base + length <= file.size - tail.byteLength + e, 'Use a standard ZIP with fewer than 65,535 files.');
    check(count <= maxFiles, 'Too many files in ZIP.');
    const raw = await bytes(file, base, base + length), dir = new DataView(raw.buffer);
    const entries = new Map();
    let total = 0, packed = 0;
    for (let i = 0, pos = 0; i < count; i++) {
      const u16 = j => dir.getUint16(pos + j, true), u32 = j => dir.getUint32(pos + j, true);
      check(pos + 46 <= length && u32(0) === 0x02014b50, 'Damaged ZIP directory.');
      const key = utf8.decode(raw.subarray(pos + 46, pos + 46 + u16(28))).replace(/^(\.\/)+/, '');
      const method = u16(10), crc = u32(16), compressed = u32(20), size = u32(24), off = u32(42), flags = u16(8);
      pos += 46 + u16(28) + u16(30) + u16(32);
      check(pos <= length, 'Damaged ZIP directory.');
      const maxSize = limit(key);
      if (!maxSize) continue;
      check(key && path(key) === key && !entries.has(key), 'Invalid or duplicate ZIP path.');
      total += size;
      packed += compressed;
      check((method === 8 || method === 0 && compressed === size) && !(flags & 1) &&
        off + 30 + compressed <= base && packed <= base &&
        size <= maxSize && compressed <= 33e6 && total <= maxExpanded,
        'Oversized or unsupported ZIP entry. Use stored or Deflate-compressed files without encryption.');
      entries.set(key, () => unzipEntry(file, off, method, compressed, size, crc, base));
    }
    return entries;
  }
  async function archive(file) {
    const manifest = /(?:^|\/)exhibit\.json$/i;
    const entries = await zipEntries(file, {
      limit: key => key.startsWith('__MACOSX/') ? 0 : manifest.test(key) ? 16e6 : tileName.test(key) ? 32e6 : 0
    });
    const assets = new Map(), manifests = [...entries.keys()].filter(key => manifest.test(key));
    check(manifests.length === 1, 'Choose a Mosaic or Minerva ZIP with exactly one exhibit.json.');
    const prefix = manifests[0].slice(0, -12);
    for (const [key, load] of entries) {
      if (tileName.test(key) && key.startsWith(prefix))
        assets.set(key.slice(prefix.length), async () => new Blob([await load()], {type:mime(key)}));
    }
    return story(json(await entries.get(manifests[0])()), assets, file);
  }

  function story(d, assets, file) {
    check(d.Images?.length === 1 && d.Groups?.length, 'Select a single-image Mosaic or Minerva story with channel groups.');
    const im = d.Images[0], width = im.Width, height = im.Height, max = im.MaxLevel ?? 0;
    const t = im.TileSize ?? 1024, [tw, th] = Array.isArray(t) ? t : [t, t];
    check([width,height,tw,th].every(validSize) && tw * th <= 16e6 &&
      Number.isInteger(max) && max >= 0 && max <= 31, 'Invalid story image or tile dimensions.');
    const channels = [], lookup = new Map(), paths = new Map(), tiles = new Map(), folders = new Set();
    for (const [key, load] of assets) {
      const id = path(key).replace(/\.[^.]+$/, '');
      check(!tiles.has(id), 'Duplicate image tile in story.');
      tiles.set(id, load); folders.add(id.slice(0, Math.max(0, id.lastIndexOf('/'))));
    }
    function add(c, rgb) {
      const folder = path(im.Path || '', c.Path || '');
      check(folders.has(folder), 'Missing story tiles for ' + c.Name + '. Open a self-contained package.');
      if (!paths.has(folder)) {
        const i = channels.length;
        paths.set(folder, i);
        channels.push({name:String(c.Name || 'Channel ' + (i+1)), folder, rgb, color:rgb ? '#ffffff' : color(null,i), on:false, gain:100});
      }
      lookup.set(c.Name, paths.get(folder));
    }
    for (const c of d.Channels || []) add(c, !!c.Rendered);
    const sets = d.Groups.map(g => {
      const ids = [];
      if (g.Path && (!d.Channels?.length || !g.Channels?.every(n => lookup.has(n)))) {
        add(g, true); ids.push(lookup.get(g.Name));
      } else for (const n of g.Channels || []) {
        check(lookup.has(n), 'Unknown channel in group ' + g.Name + '.');
        if (!ids.includes(lookup.get(n))) ids.push(lookup.get(n));
      }
      check(ids.length, 'Empty channel group.');
      return {g, ids};
    });
    check(channels.length * sets.length <= 2e6, 'Too many story groups or channels.');
    const seen = new Set();
    for (const {g,ids} of sets) ids.forEach((id,j) => {
      if (seen.has(id) || channels[id].rgb) return;
      channels[id].color = color(g.Colors?.[j], id); seen.add(id);
    });
    const groups = sets.map(({g,ids}) => {
      const mix = mixOf(channels);
      ids.forEach((id,j) => {
        mix[id] = {on:g.MosaicChannelActive?.[j] !== false, gain:gain(g.MosaicGains?.[j]),
          color:channels[id].rgb ? '#ffffff' : color(g.Colors?.[j] || channels[id].color,id)};
      });
      return {name:String(g.Name), mix, order:ids};
    });
    const views = (d.Stories || []).flatMap(s => s.Waypoints || []);
    if (!views.length) views.push({Name:'Overview', Description:d.Header, ...d.FirstViewport});
    const waypoints = views.map((w,i) => {
      const groupName = w.Group || d.FirstGroup || d.DefaultGroup || groups[0].name;
      const group = groups.findIndex(g => g.name === groupName);
      check(group >= 0, 'Unknown waypoint group ' + groupName + '.');
      const fit = !!w.MosaicFit || !w.Pan || !(Number(w.Zoom) > 0);
      const x = fit ? width/2 : w.Pan[0] * height, y = fit ? height/2 : w.Pan[1] * height;
      const angle = Number(w.MosaicRotation ?? d.Rotation ?? 0);
      // Mosaic measures Pan in image heights and Zoom in viewport widths.
      const scale = fit ? 0 : Number(w.Zoom) / height;
      check([x,y,angle,scale].every(Number.isFinite), 'Invalid waypoint position, zoom or rotation.');
      const layers = w.MosaicLayers;
      check(!layers || (Array.isArray(layers) && layers.length === channels.length), 'Invalid waypoint layers.');
      const mix = layers ? layers.map((v,j) => ({on:!!v.on,gain:gain(v.gain),color:color(v.color,j)})) : groups[group].mix;
      return {name:String(w.Name || 'View ' + (i+1)), description:String(w.Description || ''), group, x, y,
        angle, scale, fit, flipH:!!(w.MosaicFlipH ?? d.MosaicFlipH), flipV:!!(w.MosaicFlipV ?? d.MosaicFlipV), mix};
    });
    const start = Number.isInteger(d.MosaicStart) && waypoints[d.MosaicStart] ? d.MosaicStart : 0;
    channels.forEach((c,i) => Object.assign(c,waypoints[start].mix[i]));
    const r = d.MosaicRegion;
    const region = r ? (Array.isArray(r) ? r.slice(0,4) : [r.x,r.y,r.w,r.h]) : null;
    check(!region || (region.length === 4 && region.every(Number.isFinite) && region[0] >= 0 &&
      region[1] >= 0 && region[2] > 0 && region[3] > 0), 'Invalid Mosaic source region.');
    const downsample = Number(d.MosaicDownsample);
    const ppm = Number(d.PixelsPerMicron);
    const source = {title:String(d.Title || titleOf(file)), format:'Mosaic', width,height,channels,groups,waypoints,start,
      mpp:ppm > 0 && Number.isFinite(ppm) ? 1/ppm : 0, region, downsample:downsample > 0 && Number.isFinite(downsample) ? downsample : null};
    if(typeof RoiStory!=='undefined')source.storyRois=RoiStory.read(d,height);
    return render(source, tw, th, max, async (i,z,x,y) => {
      const load = tiles.get(path(channels[i].folder, z+'_'+x+'_'+y));
      check(load, 'Story tile unavailable.');
      const bitmap = await createImageBitmap(await load());
      check(bitmap.width * bitmap.height <= 16e6, 'Story tile is too large.');
      return bitmap;
    });
  }

  // Limit cache size independently of slide size. Source planes and completed
  // composites are cached separately so contrast changes can reuse decoded data.
  function lru(maxBytes) {
    const values = new Map();
    let used = 0;
    return {
      get(key) {
        const v = values.get(key);
        if (v) { values.delete(key); values.set(key, v); }
        return v?.item;
      },
      put(key,item,size) {
        if (size > maxBytes) return;
        if (values.has(key)) { used -= values.get(key).size; values.delete(key); }
        while (used + size > maxBytes || values.size >= 4096) {
          const oldest = values.keys().next().value;
          used -= values.get(oldest).size; values.delete(oldest);
        }
        values.set(key,{item,size}); used += size;
      }
    };
  }
  // Work in 8-bit display units. The story may already have been windowed.
  // Neither the channel planes in the cache nor the measurements are modified.
  function applyLevels(ctx,w,h,{black,white,gamma}) {
    const lut = new Uint8ClampedArray(256);
    for (let i=0; i<256; i++) lut[i]=255*clamp((i-black)/(white-black),0,1)**(1/gamma);
    const step = Math.max(1, Math.floor(1024*1024/w));
    for (let y=0; y<h; y+=step) {
      const pixels=ctx.getImageData(0,y,w,Math.min(step,h-y)), data=pixels.data;
      for (let j=0; j<data.length; j+=4) {
        data[j]=lut[data[j]]; data[j+1]=lut[data[j+1]]; data[j+2]=lut[data[j+2]];
      }
      ctx.putImageData(pixels,0,y);
    }
  }
  // Limit auto contrast to a spatially distributed sample, even on flat slides.
  // Nearest-neighbor sampling retains the intensity of individual pixels.
  function sampleLevels(hist,img,w,h,stride) {
    const W=Math.ceil(w/stride), H=Math.ceil(h/stride);
    const ctx=canvas(W,H).getContext('2d',{alpha:false});
    ctx.imageSmoothingEnabled=false;
    ctx.drawImage(img,0,0,w,h,0,0,W,H);
    const data=ctx.getImageData(0,0,W,H).data;
    for(let j=0;j<data.length;j+=4)hist[Math.max(data[j],data[j+1],data[j+2])]++;
  }
  function autoWindow(hist) {
    const n=hist.reduce((a,b)=>a+b,0);
    function rank(target) {
      let total=0;
      return hist.findIndex(count=>(total+=count)>=target);
    }
    let black=rank(.01*n), white=rank(.99*n);
    if(white<=black){black=rank(1);white=rank(n)}
    check(white>black,'The sampled channel is uniform. Set Black and White manually.');
    return {black,white,gamma:1};
  }

  // QC reads source intensities. Never sample the tinted, windowed, or
  // annotated viewport. A pre-rendered RGB group has three display planes,
  // even though it is a single layer in the viewer.
  function imageQC(source,bits,sample) {
    const refs=[], channels=[];
    source.channels.forEach(({name,rgb},i)=>{
      if (rgb) for (const [c,key] of ['R','G','B'].entries()) {
        refs.push({i,c});
        channels.push({name:source.format==='Mosaic'?name+' · '+key:key,bits,kind:'rgb'});
      } else {
        refs.push({i,c:0});
        channels.push({name,bits,kind:source.format==='Mosaic'?'story':'raw'});
      }
    });
    // Repeated stain names can refer to different planes or cycles.
    const used=new Set();
    for (const channel of channels) {
      const title=channel.name;
      for (let n=2;used.has(channel.name);n++) channel.name=title+' ('+n+')';
      used.add(channel.name);
    }
    source.qc={channels,async read(index,{x,y,w,h,step=1,original=false},signal) {
      signal?.throwIfAborted();
      check(Number.isInteger(index)&&refs[index], 'Unknown image QC channel.');
      check([x,y].every(Number.isSafeInteger)&&x>=0&&y>=0&&[w,h,step].every(validSize)&&
        x+w<=source.width&&y+h<=source.height,'Invalid image QC sampling region.');
      const cols=Math.ceil(w/step), rows=Math.ceil(h/step);
      check(cols*rows<=4*MiB,'Increase the image QC sampling step.');
      const out=new Float64Array(cols*rows).fill(NaN);
      const factor=await sample(refs[index],{x,y,w,h,step,original,cols,rows,out,signal});
      signal?.throwIfAborted();
      Object.defineProperty(out,'factor',{value:factor});
      return out;
    }};
  }

  // Keep native values whenever possible. Very large regions can touch every
  // storage block even for a sparse grid. Prefer the first adequate pyramid
  // level, never coarser than the grid, and bound work on flat slides.
  function qcFactor({x,y,step,cols,rows,original},levels) {
    const blocks=(p,n,size)=>Math.min(n,Math.floor((p+(n-1)*step)/size)-Math.floor(p/size)+1);
    let count, pixels, chosen;
    for (const {factor:f,tw,th} of levels) {
      if (f>step || (original && f!==1)) break;
      chosen=f;
      count=blocks(x,cols,tw*f)*blocks(y,rows,th*f);
      pixels=count*tw*th;
      if (count<=512&&pixels<=64*MiB) break;
    }
    check(count<=16384&&pixels<=1024*MiB,
      'Image QC would decode too much data. Choose a smaller ROI or a pyramidal image.');
    return chosen;
  }

  // Group samples by source tile. Integer division keeps the same level-0
  // origin across tile seams, crops and non-power-of-two sampling steps.
  async function qcTiles({x,y,step,cols,rows,out,signal},tw,th,factor,load,band=th) {
    const dx=tw*factor, dy=th*factor;
    for (let v=0;v<rows;) {
      const ty=Math.floor((y+v*step)/dy);
      // Very large uncompressed TIFF strips are decoded in bounded bands.
      const first=Math.floor((y+v*step-ty*dy)/(band*factor))*band;
      const stop=ty*dy+Math.min(first+band,th)*factor;
      const endY=Math.min(rows,Math.ceil((stop-y)/step));
      for (let u=0;u<cols;) {
        signal?.throwIfAborted();
        const tx=Math.floor((x+u*step)/dx), endX=Math.min(cols,Math.ceil(((tx+1)*dx-x)/step));
        let pixel;
        try { pixel=await load(tx,ty,first); }
        catch (error) {
          // A damaged or absent tile is a coverage gap, never black signal.
          if (error.name==='AbortError') throw error;
        }
        signal?.throwIfAborted();
        if (pixel) for (let j=v;j<endY;j++) {
          const py=Math.floor((y+j*step)/factor)-ty*th-first;
          for (let i=u;i<endX;i++) out[j*cols+i]=pixel(Math.floor((x+i*step)/factor)-tx*tw,py);
        }
        u=endX;
      }
      v=endY;
    }
    return factor;
  }

  function bitmapPixels(ctx,img,c,x=0,y=0) {
    const {width,height}=ctx.canvas;
    ctx.globalCompositeOperation='copy';
    ctx.drawImage(img,-x,-y);
    const {data}=ctx.getImageData(0,0,width,height);
    return (u,v)=>{
      const j=4*(v*width+u);
      return data[j+3]?data[j+c]:NaN;
    };
  }

  function render(source, tw, th, max, load) {
    const {width,height,channels} = source;
    // Share the decoded source pixels (and in-flight reads), never a viewport's
    // tile list or channel revision. A grayscale detail and a color overview
    // may need the same plane but produce different composites.
    const planes = lru(80*MiB), reading = new Map();
    function readPlane(i,z,x,y,w,h) {
      const key = [i,z,x,y].join('/');
      const cached = planes.get(key);
      if (cached) return cached;
      if (!reading.has(key)) {
        reading.set(key, load(i,z,x,y,w,h).then(img => {
          planes.put(key,img,img.width*img.height*4);
          return img;
        }).finally(() => reading.delete(key)));
      }
      return reading.get(key);
    }
    if (source.format==='Mosaic') imageQC(source,8,async ({i,c},grid)=>{
      const factor=qcFactor(grid,Array.from({length:max+1},(_,z)=>({factor:2**z,tw,th})));
      const ctx=canvas(tw,th).getContext('2d',{willReadFrequently:true});
      return qcTiles(grid,tw,th,factor,async (x,y)=>
        bitmapPixels(ctx,await readPlane(i,Math.log2(factor),x,y),c));
    });
    source.autoLevels=async i=>{
      const z=clamp(Math.floor(Math.log2(Math.max(width,height)/1024)),0,max);
      const W=Math.ceil(width/2**z), H=Math.ceil(height/2**z);
      const nx=Math.ceil(W/tw), ny=Math.ceil(H/th);
      const step=Math.max(1,Math.ceil(Math.max(Math.min(W,4*tw),Math.min(H,4*th))/512));
      const hist=new Uint32Array(256);
      for(let v=0;v<Math.min(ny,4);v++)for(let u=0;u<Math.min(nx,4);u++){
        const x=Math.floor((u+.5)*nx/Math.min(nx,4)), y=Math.floor((v+.5)*ny/Math.min(ny,4));
        const w=Math.min(W-x*tw,tw), h=Math.min(H-y*th,th);
        sampleLevels(hist,await readPlane(i,z,x,y,w,h),w,h,step);
      }
      return autoWindow(hist);
    };
    async function compose(active,z,x,y,w,h) {
      const output = canvas(w,h), ctx = output.getContext('2d',{alpha:false});
      ctx.fillStyle = 'black'; ctx.fillRect(0,0,w,h);
      ctx.globalCompositeOperation = 'lighter';
      let scratch, missing = 0, error;
      for (const [i,layer] of active) {
        let img;
        try { img = await readPlane(i,z,x,y,w,h); }
        catch (e) { error = e.message || String(e); missing++; continue; }
        let src = img;
        if (!channels[i].rgb || layer.levels) {
          if (!scratch) scratch = canvas(w,h).getContext('2d',{alpha:false,willReadFrequently:!!layer.levels});
          scratch.globalCompositeOperation = 'copy';
          scratch.drawImage(img,0,0);
          if (layer.levels) applyLevels(scratch,w,h,layer.levels);
          if (!channels[i].rgb) {
            scratch.globalCompositeOperation = 'multiply';
            scratch.fillStyle = layer.color; scratch.fillRect(0,0,w,h);
          }
          src = scratch.canvas;
        }
        for (let a = gain(layer.gain)/100; a > 0; a--) {
          ctx.globalAlpha = Math.min(a,1);
          ctx.drawImage(src,0,0);
        }
      }
      return {output,missing,error};
    }
    function drawer(maxPixels,concurrency,errorKey) {
      const state = {maxPixels,concurrency,errorKey,pending:new Set(),revision:0};
      return draw.bind(null,state);
    }
    function draw(state,ctx,view,mix,redraw) {
      const active = [];
      (mix || channels).forEach((layer,i) => {
        if (channels[i] && layer.on && layer.gain > 0)
          active.push([i,{gain:gain(layer.gain),color:color(layer.color,i),levels:layer.levels}]);
      });
      const id = JSON.stringify(active);
      if (id !== state.mix) {
        state.mix = id; state.revision++;
        state.ready = lru(state.maxPixels*4);
      }
      const {pending,ready,revision} = state;
      state.keys = new Set();
      ctx.save(); ctx.fillStyle = '#000'; ctx.fillRect(0,0,width,height);
      if (!active.length) { ctx.restore(); return {waiting:0,missing:0}; }
      let z = clamp(Math.floor(Math.log2(1/view.scale)+.36),0,max);
      let unit, dx, dy, left, top, right, bottom;
      // Rotated, high-DPI fields can exceed the composite cache. Use the
      // next coarser level instead of continuously evicting visible tiles.
      for (;;) {
        unit=2**z; dx=tw*unit; dy=th*unit;
        left=Math.max(0,Math.floor(view.x/dx)); top=Math.max(0,Math.floor(view.y/dy));
        right=Math.ceil(Math.min(width,view.x+view.w)/dx); bottom=Math.ceil(Math.min(height,view.y+view.h)/dy);
        const count = Math.max(0,right-left) * Math.max(0,bottom-top);
        const cols=Math.min(Math.ceil(width/unit),right*tw)-left*tw;
        const rows=Math.min(Math.ceil(height/unit),bottom*th)-top*th;
        if (count<=4096 && cols*rows<=state.maxPixels) break;
        if (z>=max || !Number.isFinite(z)) {
          source[state.errorKey] = 'This overview exceeds the display cache. Zoom in or use an image pyramid.';
          ctx.restore(); return {waiting:0,missing:count||1};
        }
        z++;
      }
      let waiting = 0, missing = 0;
      ctx.beginPath(); ctx.rect(0,0,width,height); ctx.clip();
      ctx.globalCompositeOperation = 'lighter';
      for (let y=top; y<bottom; y++) for (let x=left; x<right; x++) {
        const key = [revision,z,x,y].join('/'), entry = ready.get(key);
        state.keys.add(key);
        if (entry) {
          missing += entry.missing;
          if (entry.missing) source[state.errorKey]=entry.error;
          ctx.drawImage(entry.output,x*dx,y*dy,entry.output.width*unit,entry.output.height*unit);
          continue;
        }
        waiting++;
        if (pending.size >= state.concurrency || pending.has(key)) continue;
        const w = Math.min(tw,Math.ceil(width/unit)-x*tw), h = Math.min(th,Math.ceil(height/unit)-y*th);
        pending.add(key);
        compose(active,z,x,y,w,h).catch(error => {
          return {output:canvas(1,1),missing:1,error:error.message||String(error)};
        }).then(value => {
          if (state.keys.has(key)) ready.put(key,value,w*h*4);
          pending.delete(key); redraw();
        });
      }
      ctx.restore(); return {waiting,missing};
    }
    source.draw = drawer(36*MiB,4,'lastError');
    source.galleryDrawer = () => drawer(18*MiB,2,'galleryError');
    // One background tile at a time. TIFFs have sampled levels even without
    // native pyramids. A flat story can need its whole lowest level in cache.
    const lowest = Math.ceil(width/2**max)*Math.ceil(height/2**max);
    source.drawOverview = drawer(clamp(lowest,4*MiB,36*MiB),1,'overviewError');
    return source;
  }

  function rawSource(file,width,height,channels,format,mpp=0) {
    const groups = [];
    for (let base=0; base<channels.length; base+=4) {
      const mix = mixOf(channels);
      mix.forEach((layer,i) => { layer.on = i>=base && i<base+4; });
      groups.push({name:channels.length > 4 ? 'Panel '+(base/4+1) : 'Image',mix});
    }
    return {width,height,channels,groups,format,waypoints:[],start:0,title:titleOf(file),mpp,region:null,downsample:null};
  }
  function rgbSource(file,w,h,format) {
    return rawSource(file,w,h,[{name:'RGB',color:'#ffffff',on:true,gain:100,rgb:true}],format);
  }
  async function photo(file) {
    check(file.size <= 160*MiB, 'Use a tiled TIFF for large images.');
    const image = await createImageBitmap(file instanceof Blob ? file : new Blob([await file.arrayBuffer()]));
    const {width,height} = image;
    check(width*height <= 32e6, 'Use a tiled TIFF for images above 32 megapixels.');
    const s = rgbSource(file,width,height, /\.png$/i.test(file.name) ? 'PNG' : 'JPEG');
    imageQC(s,8,({c},grid)=>{
      const tw=Math.min(1024,width), th=Math.min(1024,height);
      const ctx=canvas(tw,th).getContext('2d',{willReadFrequently:true});
      return qcTiles(grid,tw,th,1,(x,y)=>bitmapPixels(ctx,image,c,x*tw,y*th));
    });
    s.autoLevels=async()=>{
      const hist=new Uint32Array(256);
      sampleLevels(hist,image,width,height,Math.ceil(Math.max(width,height)/512));
      return autoWindow(hist);
    };
    let adjusted, last;
    s.draw = (ctx,view,mix) => {
      const layer = (mix || s.channels)[0];
      if(last!==layer.levels){
        last=layer.levels; adjusted=null;
        if(last){
          adjusted=canvas(width,height);
          const scratch=adjusted.getContext('2d',{willReadFrequently:true});
          scratch.drawImage(image,0,0);
          applyLevels(scratch,width,height,last);
        }
      }
      ctx.save(); ctx.fillStyle='#000'; ctx.fillRect(0,0,width,height);
      ctx.globalCompositeOperation='lighter';
      if (layer.on) for (let a=gain(layer.gain)/100; a>0; a--) {
        ctx.globalAlpha=Math.min(1,a); ctx.drawImage(adjusted||image,0,0);
      }
      ctx.restore(); return {waiting:0,missing:0};
    };
    s.drawOverview = s.draw;
    s.galleryDrawer = () => s.draw;
    return s;
  }
  const maxLevel = (w,h) => Math.max(0,Math.ceil(Math.log2(Math.max(w,h)/512)));
  async function rgbTiff(file) {
    // The vendored RGB decoder needs a native Blob for FileReader.
    if (!(file instanceof Blob)) {
      check(file.size <= 160*MiB && file.arrayBuffer, 'Open this RGB TIFF directly from the file picker.');
      file = new File([await file.arrayBuffer()],file.name || 'Image.tif');
    }
    check(root.MosaicCodecs, 'RGB TIFF support requires the bundled image codecs.');
    const tif = await MosaicCodecs.fromBlob(file), page = await tif.getImage(0);
    check(await tif.getImageCount() === 1, 'Select a single-page RGB TIFF.');
    const width = page.getWidth(), height = page.getHeight(), dir = page.getFileDirectory();
    const bits = page.getBitsPerSample();
    check([3,4].includes(page.getSamplesPerPixel()) && page.getSampleFormat()===1 && [8,16].includes(bits) &&
      dir.getValue('PhotometricInterpretation') === 2 && (dir.getValue('Orientation') ?? 1) === 1 &&
      page.getTileWidth()*page.getTileHeight() <= 16e6, 'Use a top-left RGB TIFF or unsigned grayscale OME-TIFF.');
    const s=rgbSource(file,width,height,'RGB TIFF');
    imageQC(s,bits,({c},grid)=>{
      const tw=page.getTileWidth(), th=page.getTileHeight();
      const nx=Math.ceil(width/tw), ny=Math.ceil(height/th);
      const alpha=dir.getValue('ExtraSamples')?.[0];
      const samples=alpha===1||alpha===2?[c,3]:[c];
      const storage=page.isTiled?'Tile':'Strip';
      const factor=qcFactor(grid,[{factor:1,tw,th}]);
      return qcTiles(grid,tw,th,factor,async (x,y)=>{
        for (const k of samples) {
          const block=y*nx+x+(page.planarConfiguration===2?k*nx*ny:0);
          if (!Number(await dir.loadValueIndexed(storage+'Offsets',block)) ||
              !Number(await dir.loadValueIndexed(storage+'ByteCounts',block))) return null;
        }
        const box=[x*tw,y*th,Math.min(width,(x+1)*tw),Math.min(height,(y+1)*th)];
        const data=await page.readRasters({window:box,samples,interleave:true,signal:grid.signal});
        return (u,v)=>{
          const j=(v*data.width+u)*samples.length;
          return samples.length===1||data[j+1]?data[j]:NaN;
        };
      });
    });
    return render(s,512,512,maxLevel(width,height),async (i,z,x,y,w,h) => {
      const unit = 2**z, left = x*512*unit, top = y*512*unit;
      const out = canvas(w,h), ctx = out.getContext('2d'), image = ctx.createImageData(w,h);
      const side = Math.max(1,Math.floor(2048/unit));
      for (let v=0; v<h; v+=side) for (let u=0; u<w; u+=side) {
        const ww = Math.min(w-u,side), hh = Math.min(h-v,side);
        const box = [left+u*unit, top+v*unit, Math.min(width,left+(u+ww)*unit), Math.min(height,top+(v+hh)*unit)];
        const data = await page.readRasters({window:box,width:ww,height:hh,samples:[0,1,2],interleave:true});
        for (let j=0; j<ww*hh; j++) {
          const k = 4*((v+Math.floor(j/ww))*w+u+j%ww);
          for (let c=0; c<3; c++) image.data[k+c] = data[j*3+c] >>> (bits-8);
          image.data[k+3] = 255;
        }
      }
      ctx.putImageData(image,0,0); return out;
    });
  }

  const children = (el,name) => [...el.children].filter(x => x.localName === name);
  const attr = (el,key,fallback=0) => Number(el.getAttribute(key) ?? fallback);
  function ome(file, first, text) {
    const planes = [], {width,height,bits,pages} = first;
    let mpp = 0;
    if (!/<(?:[\w.-]+:)?OME[ >\r\n]/.test(text)) {
      check(pages<=512, 'Use a TIFF with up to 512 channels.');
      for (let i=0; i<pages; i++) planes.push({page:i,name:'Channel '+(i+1)});
      return {planes,mpp,format:'TIFF'};
    }
    check(!/<!DOCTYPE|<!ENTITY/i.test(text), 'External XML entities are unsupported.');
    const doc = new DOMParser().parseFromString(text,'application/xml'), root = doc.documentElement;
    const image = children(root,'Image')[0], pixels = image && children(image,'Pixels')[0];
    check(root.localName==='OME' && pixels, 'Invalid OME-XML metadata.');
    const n = attr(pixels,'SizeC');
    check(attr(pixels,'SizeT',1)===1 && attr(pixels,'SizeZ',1)===1,'Select a single Z plane and time point.');
    check(attr(pixels,'SizeX')===width && attr(pixels,'SizeY')===height && validSize(n) && n<=512 &&
      (!pixels.hasAttribute('Type') || pixels.getAttribute('Type')==='uint'+bits),'OME dimensions or type disagree with TIFF storage.');
    const cs = children(pixels,'Channel'), blocks = children(pixels,'TiffData');
    check(cs.every(c => attr(c,'SamplesPerPixel',1)===1), 'Use one grayscale plane per OME channel.');
    const mapping = new Map(), used = new Set();
    for (const block of blocks) {
      const uuid = children(block,'UUID')[0];
      check(!uuid || uuid.textContent.trim()===root.getAttribute('UUID') ||
        (!root.hasAttribute('UUID') && uuid.getAttribute('FileName')===file.name), 'Export the OME dataset to one TIFF.');
      const start = attr(block,'FirstC'), offset = attr(block,'IFD');
      const count = attr(block,'PlaneCount',block.hasAttribute('IFD') ? 1 : n);
      check([start,offset,count].every(v=>Number.isInteger(v)&&v>=0) && start+count<=n && offset+count<=pages &&
        !attr(block,'FirstT') && !attr(block,'FirstZ'), 'Invalid OME page index.');
      for (let i=0; i<count; i++) {
        check(!mapping.has(start+i) && !used.has(offset+i),'Overlapping OME plane definitions.');
        mapping.set(start+i,offset+i); used.add(offset+i);
      }
    }
    check((!blocks.length && pages>=n) || mapping.size===n, 'Incomplete OME channel list.');
    for (let i=0; i<n; i++) {
      const c = cs[i], rgb = Number(c?.getAttribute('Color')) >>> 8;
      planes.push({page:mapping.get(i)??i,name:c?.getAttribute('Name')?.trim() || 'Channel '+(i+1),
        color:rgb && rgb!==0xffffff ? rgb.toString(16).padStart(6,'0') : null});
    }
    const spacing = axis => {
      const key = 'PhysicalSize'+axis, unit = pixels.getAttribute(key+'Unit') || 'µm';
      return attr(pixels,key)*({'µm':1,'μm':1,um:1,mm:1000,nm:.001}[unit] || 0);
    };
    const x=spacing('X'), y=spacing('Y');
    if (x>0 && Math.abs(x-y)<=x*.001) mpp=x;
    return {planes,mpp,format:'OME-TIFF'};
  }

  // One fixed display window per channel across every tile and zoom level.
  // Sample the coarsest native level, or a small grid on large flat images.
  async function windowOf(plane) {
    const {width,height,bits} = plane, hist = new Uint32Array(2**bits);
    const count = width*height <= 4e6 ? 1 : 3;
    const w = count===1 ? width : Math.min(width,192), h = count===1 ? height : Math.min(height,192);
    const step = Math.max(1,Math.floor(Math.max(w,h)/512));
    let size=0;
    for (let y=0; y<count; y++) for (let x=0; x<count; x++) {
      const left = Math.round((width-w)*(x+.5)/count), top = Math.round((height-h)*(y+.5)/count);
      const sampled = await plane.read(left,top,w,h,step);
      for (const v of sampled) hist[v]++;
      size += sampled.length;
    }
    function percentile(fraction) {
      let n=0;
      for (let i=0; i<hist.length; i++) if ((n+=hist[i])>=size*fraction) return i;
      return hist.length-1;
    }
    const lo=percentile(.1), hi=percentile(.9985);
    return hi>lo ? [lo,hi] : [0,Math.max(1,percentile(1))];
  }
  async function tiff(file) {
    let first;
    try { first = await MosaicMasks.open(file); }
    catch (err) {
      if (/single-channel/.test(err.message)) return rgbTiff(file);
      throw new Error(err.message.replace(/^Mask: /,'Image: '));
    }
    const {width,height,bits} = first;
    check([8,16].includes(bits) && !first.signed, 'Use an 8- or 16-bit unsigned TIFF as image. Label IDs belong in the mask layer.');
    const meta = ome(file,first,await first.description());
    const names = new Set();
    const channels = meta.planes.map((p,i) => {
      let name=p.name, k=2;
      while (names.has(name)) name=p.name+' ('+(k++)+')';
      names.add(name);
      return {name,color:meta.planes.length===1?'#ffffff':color(p.color,i),on:i<4,gain:100,rgb:false};
    });
    const s = rawSource(file,width,height,channels,meta.format,meta.mpp);
    const planes = lru(20), windows = new Map();
    function levels(page) {
      if (planes.get(page)) return planes.get(page);
      const promise = (async () => {
        const full = page===0 ? first : await MosaicMasks.open(file,{page});
        check(full.width===width && full.height===height && full.bits===bits && !full.signed, 'TIFF planes must have matching dimensions and unsigned pixel types.');
        const levels = [{plane:full,factor:1}];
        for (let i=0; i<full.sublevels; i++) {
          const p = await MosaicMasks.open(file,{page,subifd:i});
          const f = 2**Math.round(Math.log2(Math.max(width,height)/Math.max(p.width,p.height)));
          if (f>1 && p.bits===bits && !p.signed && p.width===Math.ceil(width/f) && p.height===Math.ceil(height/f))
            levels.push({plane:p,factor:f});
        }
        return levels.sort((a,b)=>a.factor-b.factor);
      })();
      planes.put(page,promise,1); return promise;
    }
    // Choose a common physical resolution for the correlation grid, even
    // when different OME channels have different sets of native SubIFDs.
    const dimensions=({factor,plane:{qcBlock}})=>({factor,tw:qcBlock.width,th:qcBlock.band});
    let shared;
    imageQC(s,bits,async ({i},grid)=>{
      const list=await levels(meta.planes[i].page);
      const base=(await levels(0)).map(dimensions);
      if (!shared && qcFactor(grid,base)>1) {
        let available=base;
        for (const {page} of meta.planes) {
          grid.signal?.throwIfAborted();
          const factors=(await levels(page)).map(p=>p.factor);
          available=available.filter(p=>factors.includes(p.factor));
          if (available.length===1) break;
        }
        shared=available;
      }
      const factor=qcFactor(grid,shared||base);
      const level=list.find(p=>p.factor===factor);
      qcFactor(grid,[dimensions(level)]); // bound the actual channel's storage layout
      const block=level.plane.qcBlock;
      return qcTiles(grid,block.width,block.height,factor,block.read,block.band);
    });
    return render(s,512,512,maxLevel(width,height),async (i,z,x,y,w,h) => {
      const page=meta.planes[i].page, list=await levels(page), unit=2**z;
      const {plane,factor}=list.filter(q=>q.factor<=unit).at(-1), step=unit/factor;
      if (!windows.has(page)) windows.set(page,windowOf(list.at(-1).plane));
      const [lo,hi]=await windows.get(page);
      const left=x*512*step, top=y*512*step;
      const values=await plane.read(left,top,Math.min(plane.width-left,w*step),Math.min(plane.height-top,h*step),step);
      const tile=canvas(w,h), ctx=tile.getContext('2d'), image=ctx.createImageData(w,h);
      const k=255/(hi-lo);
      for (let j=0; j<values.length; j++) {
        const p=j*4, v=(values[j]-lo)*k;
        image.data[p]=image.data[p+1]=image.data[p+2]=plane.whiteIsZero?255-v:v;
        image.data[p+3]=255;
      }
      ctx.putImageData(image,0,0); return tile;
    });
  }
  async function open(file) {
    check(file && file.size>=8 && typeof file.slice==='function','Choose a Mosaic story, ZIP or image.');
    const data = await bytes(file,0,8);
    const magic = data[0]*256+data[1];
    if (magic===0x4949 || magic===0x4d4d) return tiff(file);
    if (magic===0x504b) return archive(file);
    if (magic===0x8950 || magic===0xffd8) return photo(file);
    return embedded(file);
  }
  root.MosaicSources = Object.freeze({open, zipEntries, crc32});
})(globalThis);
