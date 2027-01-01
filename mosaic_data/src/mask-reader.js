/* Lossless, single-sample label rasters. No image/canvas color conversion. */
(function (root) {
  'use strict';

  const MiB = 1024 * 1024;
  const MAX_BLOCK = 64 * MiB, MAX_PNG = 128 * MiB, MAX_PIXELS = 16 * MiB;

  function check(test, message) {
    if (!test) throw new Error('Mask: ' + message);
  }

  async function bytes(file, offset, length) {
    check(Number.isSafeInteger(offset) && Number.isSafeInteger(length) &&
      offset >= 0 && length >= 0 && offset + length <= file.size, 'invalid or truncated file range.');
    const data = new Uint8Array(await file.slice(offset, offset + length).arrayBuffer());
    check(data.length === length, 'incomplete file read.');
    return data;
  }

  function view(buf) { return new DataView(buf.buffer, buf.byteOffset, buf.byteLength); }

  // Allocate the declared size only. Never expand an untrusted stream without a bound.
  async function inflate(blob, length) {
    check(typeof DecompressionStream === 'function', 'Deflate requires a browser with DecompressionStream.');
    const reader = blob.stream().pipeThrough(new DecompressionStream('deflate')).getReader();
    const data = new Uint8Array(length);
    let at = 0;
    try {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        check(at + value.length <= length, 'excess decompressed data.');
        data.set(value, at);
        at += value.length;
      }
    } catch (error) {
      await reader.cancel().catch(() => {});
      throw new Error('Mask: invalid Deflate data. ' + error.message);
    }
    check(at === length, 'truncated Deflate data.');
    return data;
  }

  // TIFF LZW codes run most-significant bit first, with the TIFF early width change.
  function lzw(input, length) {
    const output = new Uint8Array(length);
    const prefix = new Uint16Array(4096), suffix = new Uint8Array(4096), stack = new Uint8Array(4097);
    let pos = 0, bucket = 0, have = 0, written = 0, width = 9, next = 258, prev = -1, first = 0;
    for (;;) {
      while (have < width) {
        check(pos < input.length, 'truncated LZW stream.');
        bucket = (bucket << 8) | input[pos++];
        have += 8;
      }
      const token = (bucket >>> (have -= width)) & ((1 << width) - 1);
      if (token === 256) {
        width = 9; next = 258; prev = -1;
        continue;
      }
      if (token === 257) break;
      check(token < next || (token === next && prev >= 0), 'invalid LZW code.');
      let code = token, count = 0;
      if (code === next) { stack[count++] = first; code = prev; }
      while (code >= 258) {
        stack[count++] = suffix[code];
        code = prefix[code];
      }
      stack[count++] = first = code;
      check(written + count <= length, 'excess LZW data.');
      while (count) output[written++] = stack[--count];
      if (prev >= 0 && next < 4096) {
        prefix[next] = prev; suffix[next++] = first;
        if (width < 12 && next === (1 << width) - 1) width++;
      }
      prev = token;
    }
    check(written === length, 'truncated LZW data.');
    return output;
  }

  function packBits(input, length) {
    const out = new Uint8Array(length);
    let at = 0, written = 0;
    while (at < input.length) {
      const n = input[at++];
      if (n === 128) continue;
      const count = n < 128 ? n + 1 : 257 - n;
      check(written + count <= length && at + (n < 128 ? count : 1) <= input.length, 'invalid PackBits stream.');
      if (n < 128) { out.set(input.subarray(at, at + count), written); at += count; }
      else out.fill(input[at++], written, written + count);
      written += count;
    }
    check(written === length, 'truncated PackBits data.');
    return out;
  }

  // A cropped view may span many image blocks. read() returns row-major labels
  // at (x + i*step, y + j*step), without ever interpolating neighboring IDs.
  function raster(width, height, bits, pages, format, readInto) {
    return { width, height, bits, pages, format,
      async read(x, y, w, h, step = 1) {
        check([x,y,w,h,step].every(Number.isSafeInteger) && x >= 0 && y >= 0 &&
          w > 0 && h > 0 && x + w <= width && y + h <= height && step > 0, 'invalid crop or sampling step.');
        const stride = Math.ceil(w / step), size = stride * Math.ceil(h / step);
        check(size <= MAX_PIXELS, 'read at most 16,777,216 pixels at a time or increase the sampling step.');
        const out = new Uint32Array(size);
        await readInto(out, x, y, x + w, y + h, step, stride);
        return out;
      }
    };
  }

  // Copy one horizontal run, retaining the stored label even for WhiteIsZero.
  function copyRow(dst, dest, data, row, x, end, step, bits, le, signed = false) {
    const start = dest;
    if (bits === 32) {
      for (; x < end; x += step) dst[dest++] = data.getUint32(row + x * 4, le);
    } else if (bits === 16) {
      for (; x < end; x += step) dst[dest++] = data.getUint16(row + x * 2, le);
    } else if (bits === 8) {
      for (; x < end; x += step) dst[dest++] = data.getUint8(row + x);
    } else {
      const mask = (1 << bits) - 1;
      for (; x < end; x += step) {
        const bit = x * bits;
        dst[dest++] = (data.getUint8(row + Math.floor(bit / 8)) >>> (8 - bits - (bit & 7))) & mask;
      }
    }
    if (signed) {
      const sign = 2 ** (bits - 1);
      for (let i = start; i < dest; i++) check(dst[i] < sign, 'negative label encountered. Use nonnegative label IDs.');
    }
  }

  function undoPredictor(data, bits, rowBytes, le) {
    const size = bits / 8;
    for (let row = 0; row < data.byteLength; row += rowBytes) {
      let prev = 0;
      for (let p = row; p < row + rowBytes; p += size) {
        if (bits === 8) data.setUint8(p, prev = (prev + data.getUint8(p)) & 255);
        else if (bits === 16) data.setUint16(p, prev = (prev + data.getUint16(p, le)) & 65535, le);
        else data.setUint32(p, prev = (prev + data.getUint32(p, le)) >>> 0, le);
      }
    }
  }

  // Share ongoing decodes and cap both the decoded LRU and in-flight allocation.
  function blockCache() {
    const cache = new Map(), pending = new Map();
    let used = 0, tail = Promise.resolve();
    return function get(key, decode) {
      if (cache.has(key)) {
        const value = cache.get(key);
        cache.delete(key); cache.set(key, value);
        return Promise.resolve(value);
      }
      if (pending.has(key)) return pending.get(key);
      const result = tail.then(decode).then(value => {
        while (cache.size >= 512 || used + value.byteLength > MAX_BLOCK) {
          const oldest = cache.keys().next().value;
          used -= cache.get(oldest).byteLength;
          cache.delete(oldest);
        }
        cache.set(key, value);
        used += value.byteLength;
        return value;
      }).finally(() => pending.delete(key));
      pending.set(key, result);
      tail = result.then(() => {}, () => {});
      return result;
    };
  }

  // Coalesce the small, nearby directory reads made by local HTTP range
  // adapters. Keep at most 64 x 4 KiB of directory metadata per open file.
  const directoryBlocks = new WeakMap();
  async function metadata(file, offset, length) {
    const unit = 4096, start = Math.floor(offset / unit) * unit;
    if (file instanceof Blob || length > unit || offset + length > start + unit ||
        offset < 0 || offset + length > file.size) return bytes(file, offset, length);
    if (!directoryBlocks.has(file)) directoryBlocks.set(file, new Map());
    const cache = directoryBlocks.get(file);
    if (!cache.has(start)) {
      if (cache.size >= 64) cache.delete(cache.keys().next().value);
      cache.set(start, bytes(file, start, Math.min(unit, file.size - start)));
    }
    const data = await cache.get(start);
    return data.subarray(offset - start, offset - start + length);
  }

  const tiffIndexes = new WeakMap();
  async function tiff(file, header, page, subifd) {
    const le = header.getUint8(0) === 73;
    const version = header.getUint16(2, le), big = version === 43;
    check(version === 42 || big, 'unrecognized TIFF version.');
    check(!big || (header.byteLength >= 16 && header.getUint16(4, le) === 8 &&
      header.getUint16(6, le) === 0), 'invalid BigTIFF header.');
    function number(data, offset, size) {
      if (size === 1) return data.getUint8(offset);
      if (size === 2) return data.getUint16(offset, le);
      if (size === 4) return data.getUint32(offset, le);
      const n = Number(data.getBigUint64(offset, le));
      check(Number.isSafeInteger(n), 'TIFF offset or count exceeds browser precision.');
      return n;
    }
    const word = big ? 8 : 4, countSize = big ? 8 : 2, entrySize = big ? 20 : 12;
    async function directory(offset) {
      const count = number(view(await metadata(file, offset, countSize)), 0, countSize);
      check(count <= 8192, 'invalid TIFF directory size.');
      const start = offset + countSize, end = start + count * entrySize;
      return { start, end, count };
    }
    async function index() {
      const pages = [], seen = new Set();
      let offset = number(header, word, word);
      while (offset) {
        check(!seen.has(offset) && seen.size < 8192, 'cyclic or excessively long TIFF page list.');
        seen.add(offset);
        const dir = await directory(offset);
        pages.push(dir);
        offset = number(view(await metadata(file, dir.end, word)), 0, word);
      }
      return {pages, cached: blockCache()};
    }
    if (!tiffIndexes.has(file)) tiffIndexes.set(file, index());
    const {pages, cached} = await tiffIndexes.get(file);
    check(page < pages.length, 'page unavailable. This TIFF contains ' + pages.length + ' page(s).');
    const tags = new Map();
    async function loadDirectory(dir) {
      tags.clear();
      const entries = view(await metadata(file, dir.start, dir.count * entrySize));
      for (let at = 0; at < entries.byteLength; at += entrySize) {
        const tag = entries.getUint16(at, le), type = entries.getUint16(at + 2, le);
        const size = ({ 1: 1, 2: 1, 3: 2, 4: 4, 13: 4, 16: 8, 18: 8 })[type];
        if (size) tags.set(tag, { data: entries, pos: at + 4 + word, size, count: number(entries, at + 4, word) });
      }
    }
    await loadDirectory(pages[page]);
    function scalar(tag, fallback) {
      const e = tags.get(tag);
      if (!e) return fallback;
      check(e.count === 1, 'expected a single value in TIFF tag ' + tag + '.');
      return number(e.data, e.pos, e.size);
    }
    async function table(tag, n) {
      const e = tags.get(tag);
      check(e && e.count === n && n * e.size <= 16 * MiB, 'missing, inconsistent or oversized TIFF block table ' + tag + '.');
      let { data, pos, size } = e;
      if (n * size > word) {
        data = view(await metadata(file, number(data, pos, word), n * size));
        pos = 0;
      }
      return i => number(data, pos + i * size, size);
    }

    const sublevels = tags.get(330)?.count || 0;
    check(sublevels <= 128, 'too many TIFF subdirectories.');
    if (subifd !== -1) {
      check(Number.isInteger(subifd) && subifd >= 0 && subifd < sublevels, 'invalid TIFF subdirectory.');
      const addresses = await table(330, sublevels);
      await loadDirectory(await directory(addresses(subifd)));
    }
    async function description() {
      const e = tags.get(270);
      if (!e) return '';
      check(e.size === 1 && e.count <= 16 * MiB, 'TIFF description too large.');
      const raw = e.count <= word ? new Uint8Array(e.data.buffer, e.data.byteOffset + e.pos, e.count) :
        await bytes(file, number(e.data, e.pos, word), e.count);
      return new TextDecoder().decode(raw).replace(/\0+$/, '');
    }
    check(scalar(277, 1) === 1, 'use a single-channel grayscale TIFF label image.');
    const width = scalar(256), height = scalar(257), bits = scalar(258, 1);
    const compression = scalar(259, 1), predictor = scalar(317, 1), sample = scalar(339, 1);
    check(width > 0 && height > 0 && width * height <= Number.MAX_SAFE_INTEGER / 4, 'invalid TIFF dimensions.');
    check(scalar(32997, 1) === 1 && scalar(32998, 1) === 1 &&
      [0, 1].includes(scalar(262, 1)), 'use a single-channel grayscale TIFF label image.');
    check([1, 2, 4, 8, 16, 32].includes(bits) && (sample === 1 || (sample === 2 && bits >= 8)),
      'use integer labels up to 32 bits. Floating-point samples are unsupported.');
    check(scalar(274, 1) === 1 && scalar(266, 1) === 1, 'use top-left TIFF orientation and standard bit order.');
    check([1, 5, 8, 32946, 32773].includes(compression),
      'TIFF compression ' + compression + ' is unsupported. Use raw, LZW, Deflate or PackBits.');
    check(predictor === 1 || (predictor === 2 && bits >= 8), 'unsupported TIFF predictor.');
    const tiled = tags.has(324);
    const bw = tiled ? scalar(322) : width;
    let bh = tiled ? scalar(323) : Math.min(height, scalar(278, height));
    check(bw > 0 && bh > 0 && bw * bh <= Number.MAX_SAFE_INTEGER / 4, 'invalid TIFF block dimensions.');
    const nx = Math.ceil(width / bw), n = nx * Math.ceil(height / bh);
    let offsets = await table(tiled ? 324 : 273, n), sizes = await table(tiled ? 325 : 279, n);
    const rowBytes = Math.ceil(bw * bits / 8);
    check(rowBytes <= MAX_BLOCK, 'TIFF row exceeds 64 MiB. Retile the mask.');
    // Some writers store each row in a separate raw strip. Coalesce only if
    // there are no gaps, overlapping ranges, or sparse blocks.
    if (!tiled && compression === 1 && n > 1) {
      const first = offsets(0);
      let adjacent = first > 0;
      for (let i = 0; adjacent && i < n; i++) {
        adjacent = offsets(i) === first + i * rowBytes * bh &&
          sizes(i) === rowBytes * Math.min(bh, height - i * bh);
      }
      if (adjacent) {
        bh = height; offsets = () => first; sizes = () => rowBytes * height;
      }
    }
    // Divide even a multi-gigabyte raw strip into independent horizontal bands.
    const band = compression === 1 ? Math.min(bh, Math.max(1, Math.floor(2 * MiB / rowBytes))) : bh;
    check(band * rowBytes <= MAX_BLOCK, 'compressed TIFF block exceeds 64 MiB. Retile the mask.');
    const dirID = page + '/' + subifd + '/';
    function block(index, firstRow, rows, blockRows) {
      return cached(dirID + index + '/' + firstRow, async () => {
        const off = offsets(index), length = sizes(index), expanded = rows * rowBytes;
        if (!off && !length) return new DataView(new ArrayBuffer(expanded)); // sparse zero block
        check(off > 0 && length > 0 && off + length <= file.size, 'invalid TIFF block range.');
        let raw;
        if (compression === 1) {
          check(length >= rowBytes * blockRows, 'truncated TIFF strip or tile.');
          raw = await bytes(file, off + firstRow * rowBytes, expanded);
        } else {
          check(length <= MAX_BLOCK, 'compressed input block exceeds 64 MiB. Retile the mask.');
          if (compression === 8 || compression === 32946) {
            const chunk = file.slice(off, off + length);
            raw = await inflate(typeof chunk.stream === 'function' ? chunk : new Blob([await chunk.arrayBuffer()]), expanded);
          }
          else raw = (compression === 5 ? lzw : packBits)(await bytes(file, off, length), expanded);
        }
        const data = view(raw);
        if (predictor === 2) undoPredictor(data, bits, rowBytes, le);
        return data;
      });
    }

    const image = raster(width, height, bits, pages.length, big ? 'BigTIFF' : 'TIFF',
      async (out, x, y, endX, endY, step, stride) => {
        for (let iy = y; iy < endY;) {
          const by = Math.floor(iy / bh), top = by * bh;
          const blockRows = tiled ? bh : Math.min(bh, height - top);
          const first = Math.floor((iy - top) / band) * band, rows = Math.min(blockRows - first, band);
          const yStop = Math.min(endY, top + first + rows);
          for (let ix = x; ix < endX;) {
            const bx = Math.floor(ix / bw), left = bx * bw, xStop = Math.min(endX, left + bw);
            const data = await block(by * nx + bx, first, rows, blockRows);
            for (let yy = iy; yy < yStop; yy += step) {
              const dest = (yy - y) / step * stride + (ix - x) / step;
              copyRow(out, dest, data, (yy - top - first) * rowBytes, ix - left, xStop - left, step, bits, le, sample === 2);
            }
            ix += Math.ceil((xStop - ix) / step) * step;
          }
          iy += Math.ceil((yStop - iy) / step) * step;
        }
      });
    // Image QC groups its level-0 coordinates by storage block, then samples
    // the decoded bytes directly. Unlike label rendering, unallocated blocks
    // must remain missing rather than masquerading as black measurements.
    if (sample===1 && (bits===8 || bits===16)) image.qcBlock={
      width:bw,height:bh,band,
      async read(bx,by,first) {
        const index=by*nx+bx;
        if (!offsets(index) || !sizes(index)) return null;
        const blockRows=tiled?bh:Math.min(bh,height-by*bh);
        const data=await block(index,first,Math.min(band,blockRows-first),blockRows);
        return bits===8 ? (x,y)=>data.getUint8(y*rowBytes+x) :
          (x,y)=>data.getUint16(y*rowBytes+2*x,le);
      }
    };
    return Object.assign(image, {sublevels, description, signed: sample === 2, whiteIsZero: scalar(262, 1) === 0});
  }

  function paeth(a, b, c) {
    const p = a + b - c, da = Math.abs(p - a), db = Math.abs(p - b), dc = Math.abs(p - c);
    return da <= db && da <= dc ? a : db <= dc ? b : c;
  }

  async function png(file, page) {
    check(page === 0, 'PNG has a single page.');
    check(file.size <= MAX_PNG, 'PNG file exceeds 128 MiB. Use tiled TIFF.');
    const buf = await bytes(file, 0, file.size), data = view(buf), parts = [];
    let width, height, bits, done = false;
    const crcTable = new Uint32Array(256);
    for (let i = 0; i < 256; i++) {
      let c = i;
      for (let bit = 0; bit < 8; bit++) c = (c >>> 1) ^ (c & 1 ? 0xedb88320 : 0);
      crcTable[i] = c;
    }
    for (let at = 8; at + 12 <= buf.length;) {
      const length = data.getUint32(at), start = at + 8, end = start + length;
      check(end + 4 <= buf.length, 'truncated PNG chunk.');
      const type = String.fromCharCode(...buf.subarray(at + 4, start));
      let crc = 0xffffffff;
      for (let i = at + 4; i < end; i++) crc = crcTable[(crc ^ buf[i]) & 255] ^ (crc >>> 8);
      check(((crc ^ 0xffffffff) >>> 0) === data.getUint32(end), 'invalid PNG checksum.');
      if (type === 'IHDR') {
        check(at === 8 && length === 13, 'invalid PNG header.');
        width = data.getUint32(start); height = data.getUint32(start + 4); bits = buf[start + 8];
        check(width > 0 && height > 0 && [1, 2, 4, 8, 16].includes(bits) && buf[start + 9] === 0,
          'use single-channel grayscale PNG labels without an alpha channel.');
        check(!buf[start + 10] && !buf[start + 11] && !buf[start + 12], 'use a non-interlaced PNG mask.');
      } else if (type === 'IDAT') {
        check(parts.length < 32768, 'too many PNG chunks.');
        parts.push(buf.subarray(start, end));
      } else if (type === 'IEND') {
        done = true; break;
      } else check(type !== 'acTL' && (buf[at + 4] & 32), 'unsupported PNG chunk ' + type + '.');
      at = end + 4;
    }
    check(width && parts.length && done, 'incomplete PNG.');
    const rowBytes = Math.ceil(width * bits / 8) + 1, pixelBytes = Math.ceil(bits / 8);
    check(height * rowBytes <= MAX_PNG, 'decoded PNG exceeds 128 MiB. Use tiled TIFF.');
    const raw = await inflate(new Blob(parts), height * rowBytes);
    for (let row = 0; row < raw.length; row += rowBytes) {
      const filter = raw[row];
      check(filter < 5, 'unknown PNG filter.');
      if (!filter) continue;
      for (let i = row + 1; i < row + rowBytes; i++) {
        const left = i > row + pixelBytes ? raw[i - pixelBytes] : 0;
        const up = row ? raw[i - rowBytes] : 0;
        const corner = row && i > row + pixelBytes ? raw[i - rowBytes - pixelBytes] : 0;
        raw[i] += filter === 1 ? left : filter === 2 ? up : filter === 3 ? (left + up) >>> 1 : paeth(left, up, corner);
      }
    }
    const pixels = view(raw);
    return raster(width, height, bits, 1, 'PNG', (out, x, y, endX, endY, step, stride) => {
      for (let yy = y; yy < endY; yy += step)
        copyRow(out, (yy - y) / step * stride, pixels, 1 + yy * rowBytes, x, endX, step, bits, false);
    });
  }

  async function open(blob, { page = 0, subifd = -1 } = {}) {
    check(Number.isInteger(page) && page >= 0, 'use a zero-based integer page index.');
    check(blob && blob.size >= 8 && typeof blob.slice === 'function', 'choose a TIFF or grayscale PNG file.');
    const head = view(await metadata(blob, 0, Math.min(16, blob.size)));
    if (head.getUint32(0) === 0x89504e47 && head.getUint32(4) === 0x0d0a1a0a) return png(blob, page);
    const order = head.getUint16(0);
    check(order === 0x4949 || order === 0x4d4d, 'expected a TIFF, BigTIFF or grayscale PNG label image.');
    return tiff(blob, head, page, subifd);
  }

  root.MosaicMasks = Object.freeze({ open });
})(globalThis);
