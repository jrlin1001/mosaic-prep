/* Local XLSX gate tables. Keep every other workbook part intact. Never
   evaluate formulas, attach workbook XML to the page or follow external links. */
'use strict';
const GateBook = (() => {
  const sheetNS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main';
  const relNS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships';
  const packageNS = 'http://schemas.openxmlformats.org/package/2006';
  const mime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
  const encoder = new TextEncoder(), decoder = new TextDecoder('utf-8', {fatal:true});
  const maxCells = 250000, maxPart = 12e6, maxFile = 32e6;
  const check = (ok, reason) => { if (!ok) throw Error(reason); };
  const elements = (node, tag) => Array.from(node.getElementsByTagNameNS('*', tag));
  const text = node => elements(node, 't').filter(t => t.parentNode.localName !== 'rPh')
    .map(t => t.textContent).join('');
  function xml(parts, key) {
    check(parts.has(key), 'Incomplete XLSX workbook. Check the workbook and worksheet files.');
    const source = decoder.decode(parts.get(key));
    check(!/<!DOCTYPE|<!ENTITY/i.test(source), 'Unsupported XLSX document type.');
    const doc = new DOMParser().parseFromString(source, 'application/xml');
    check(!elements(doc, 'parsererror').length, 'Invalid XML in XLSX workbook.');
    return doc;
  }
  function letters(column) {
    let name = '';
    for (let i = column + 1; i; i = Math.floor((i - 1) / 26))
      name = String.fromCharCode(65 + (i - 1) % 26) + name;
    return name;
  }
  function columnOf(cell, row) {
    const match = /^([A-Z]{1,3})([1-9]\d*)$/.exec(cell.getAttribute('r'));
    check(match && +match[2] === row, 'Invalid worksheet cell address.');
    const col = [...match[1]].reduce((n, c) => n * 26 + c.charCodeAt(0) - 64, 0) - 1;
    check(col < 16384, 'Invalid worksheet column.');
    return col;
  }
  function valueOf(cell, strings, label) {
    const address = cell.getAttribute('r'), type = cell.getAttribute('t') || 'n';
    check(!elements(cell, 'f').length, 'Paste values in place of formulas in Gating (' + address + ').');
    let value = elements(cell, 'v')[0]?.textContent.trim() ?? '';
    // Excel can retain the type and formatting of a cleared cell.
    if (!value && type !== 'inlineStr') return '';
    if (type === 'inlineStr') value = text(cell);
    else if (type === 's') {
      check(/^\d+$/.test(value) && +value < strings.length, 'Invalid shared string in ' + address + '.');
      value = strings[+value];
    } else check(type === 'n' || type === 'str', 'Unsupported cell type in Gating (' + address + ').');
    check(value.length <= 32767, 'Oversized cell in Gating (' + address + ').');
    value = value.trim();
    if (label || !value) return value;
    if (/^nan$/i.test(value)) return '';
    check(/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(value) && Number.isFinite(+value),
      'Expected a numeric cutoff or blank in ' + address + '.');
    return +value;
  }
  async function read(file) {
    check(file.size <= maxFile, 'Choose an XLSX workbook under 32 MB.');
    const entries = await MosaicSources.zipEntries(file, {
      limit: key => key.endsWith('/') ? 0 : maxPart, maxFiles:1024, maxExpanded:maxFile
    });
    const parts = new Map();
    for (const [key, load] of entries) {
      check(!/vbaProject\.bin$/i.test(key), 'Save a macro-free XLSX workbook first.');
      parts.set(key, await load());
    }
    const sheets = elements(xml(parts, 'xl/workbook.xml'), 'sheet');
    const candidates = sheets.length === 1 ? sheets : sheets.filter(s => /^gating$/i.test(s.getAttribute('name')));
    check(candidates.length === 1, 'Choose a workbook with one Gating sheet or just one worksheet.');
    const sheet = candidates[0];
    const id = sheet.getAttributeNS(relNS, 'id');
    const rels = elements(xml(parts, 'xl/_rels/workbook.xml.rels'), 'Relationship');
    const rel = rels.find(r => id && r.getAttribute('Id') === id);
    check(rel && rel.getAttribute('Type') === relNS + '/worksheet' &&
      (!rel.hasAttribute('TargetMode') || rel.getAttribute('TargetMode') === 'Internal'),
      'Expected a local Gating worksheet.');
    const target = rel.getAttribute('Target') || '';
    const key = target.startsWith('/') ? target.slice(1) : 'xl/' + target;
    const strings = parts.has('xl/sharedStrings.xml') ?
      elements(xml(parts, 'xl/sharedStrings.xml'), 'si').map(text) : [];
    const doc = xml(parts, key), data = elements(doc, 'sheetData')[0];
    check(data, 'Missing worksheet data.');
    const rows = [], indices = [];
    let width = 0, usedWidth = 0, last = 0, count = 0;
    for (const row of elements(data, 'row')) {
      const i = Number(row.getAttribute('r'));
      check(Number.isInteger(i) && i > last && i <= 1048576, 'Invalid worksheet row.');
      last = i;
      const values = [];
      let previous = -1;
      for (const cell of elements(row, 'c')) {
        const j = columnOf(cell, i);
        check(j > previous && ++count <= maxCells, 'Invalid or oversized gate table.');
        usedWidth = Math.max(usedWidth, j + 1);
        previous = j;
        const entry = valueOf(cell, strings, !rows.length || j === 0);
        if (entry !== '') values[j] = entry;
      }
      if (!values.length) continue;
      if (!rows.length) {
        check(/^slidename$/i.test(values[0]), 'Expected slideName in the first column.');
        width = values.length;
      }
      check(values.length <= width && values[0], 'Missing marker or slide name in row ' + i + '.');
      check(width * (rows.length + 1) <= maxCells, 'Gate table exceeds 250,000 cells.');
      rows.push(Array.from({length:width}, (_, j) => values[j] ?? ''));
      indices.push(i);
    }
    check(rows.length && rows[0].every(Boolean), 'Expected slideName and marker headers.');
    return {rows, parts, key, indices, usedWidth, original:rows.map(row => row.slice())};
  }

  function emptyBook() {
    const key = 'xl/worksheets/sheet1.xml', parts = new Map();
    const put = (name, source) => parts.set(name, encoder.encode(source));
    put('[Content_Types].xml', '<Types xmlns="' + packageNS + '/content-types">' +
      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>' +
      '<Default Extension="xml" ContentType="application/xml"/>' +
      '<Override PartName="/xl/workbook.xml" ContentType="' + mime + '.main+xml"/>' +
      '<Override PartName="/' + key + '" ContentType="' + mime + '.worksheet+xml"/></Types>');
    const link = (type, target) => '<Relationships xmlns="' + packageNS + '/relationships">' +
      '<Relationship Id="rId1" Type="' + relNS + '/' + type + '" Target="' + target + '"/></Relationships>';
    put('_rels/.rels', link('officeDocument', 'xl/workbook.xml'));
    put('xl/workbook.xml', '<workbook xmlns="' + sheetNS + '" xmlns:r="' + relNS + '">' +
      '<sheets><sheet name="Gating" sheetId="1" r:id="rId1"/></sheets></workbook>');
    put('xl/_rels/workbook.xml.rels', link('worksheet', 'worksheets/sheet1.xml'));
    put(key, '<worksheet xmlns="' + sheetNS + '"><dimension ref="A1"/><sheetData/></worksheet>');
    return {key, parts, indices:[], original:[]};
  }

  async function write(rows, book = null) {
    const {key, parts, indices, original, usedWidth = 0} = book || emptyBook();
    const width = rows[0]?.length;
    check(width && width <= 16384 && rows.length * width <= maxCells && /^slidename$/i.test(rows[0][0]),
      'Invalid or oversized gate table.');
    check(rows.length >= original.length && width >= (original[0]?.length || 0),
      'Export would remove existing slides or markers.');
    const doc = xml(parts, key), data = elements(doc, 'sheetData')[0];
    const create = tag => doc.createElementNS(data.namespaceURI, tag);
    const byIndex = new Map(elements(data, 'row').map(r => [+r.getAttribute('r'), r]));
    let last = +data.lastElementChild?.getAttribute('r') || 0, changed = false, textLength = 0;
    for (let i = 0; i < rows.length; i++) {
      const values = rows[i], index = indices[i] || ++last;
      check(values.length === width && index <= 1048576, 'Invalid gate table row.');
      let row = byIndex.get(index);
      if (!row) {
        row = create('row');
        row.setAttribute('r', index);
        data.append(row);
      }
      const cells = elements(row, 'c');
      let k = 0;
      for (let j = 0; j < width; j++) {
        const value = values[j], label = !i || !j;
        check(label ? typeof value === 'string' && value.trim() && value.length <= 32767 &&
          !/[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]/.test(value) : value === '' || Number.isFinite(value),
          'Invalid gate table value at ' + letters(j) + index + '.');
        if (value === (original[i]?.[j] ?? '')) continue;
        changed = true;
        if (label) {
          textLength += value.length;
          check(textLength <= maxPart, 'Gating sheet exceeds 12 MB.');
        }
        while (k < cells.length && columnOf(cells[k], index) < j) k++;
        let cell = cells[k];
        if (!cell || columnOf(cell, index) !== j) {
          cell = create('c');
          cell.setAttribute('r', letters(j) + index);
          row.insertBefore(cell, cells[k] || null);
          row.removeAttribute('spans');
        }
        cell.replaceChildren();
        cell.removeAttribute('t');
        if (value === '') continue;
        const child = create(label ? 't' : 'v');
        child.textContent = String(value);
        if (label) {
          cell.setAttribute('t', 'inlineStr');
          const inline = create('is');
          inline.append(child);
          cell.append(inline);
        } else cell.append(child);
      }
    }
    if (!changed) return zip(parts);
    if (rows.length > original.length || width > usedWidth)
      elements(doc, 'dimension')[0]?.setAttribute('ref', 'A1:' + letters(Math.max(width, usedWidth) - 1) + last);
    const output = new Map(parts);
    const sheet = encoder.encode(new XMLSerializer().serializeToString(doc));
    check(sheet.length <= maxPart, 'Gating sheet exceeds 12 MB.');
    output.set(key, sheet);
    return zip(output);
  }

  // Standard single-volume ZIP. The local and central headers share the same
  // flags, compression method, timestamp, CRC, lengths and UTF-8 file name.
  async function zip(parts, images = false) {
    const limit = images ? 512 * 1024 * 1024 : maxFile;
    check(parts.size < 65535, 'Too many files for a single ZIP.');
    const chunks = [], directory = [];
    let offset = 0, size = 0, total = 0;
    for (const [key, data] of parts) {
      total += data.length;
      check(total <= limit, images ? 'Export fewer slides at a time.' : 'Expanded workbook exceeds 32 MB.');
      const name = encoder.encode(key);
      const compressed = images ? data : new Uint8Array(await new Response(
        new Blob([data]).stream().pipeThrough(new CompressionStream('deflate-raw'))).arrayBuffer());
      const local = new DataView(new ArrayBuffer(30));
      local.setUint32(0, 0x04034b50, true);
      local.setUint16(4, 20, true);
      local.setUint16(6, 0x800, true);
      local.setUint16(8, images ? 0 : 8, true);
      local.setUint16(12, 33, true); // 1980-01-01
      local.setUint32(14, MosaicSources.crc32(data), true);
      local.setUint32(18, compressed.length, true);
      local.setUint32(22, data.length, true);
      local.setUint16(26, name.length, true);
      const central = new DataView(new ArrayBuffer(46));
      central.setUint32(0, 0x02014b50, true);
      central.setUint16(4, 20, true);
      new Uint8Array(central.buffer).set(new Uint8Array(local.buffer, 4), 6);
      central.setUint32(42, offset, true);
      chunks.push(local, name, compressed);
      directory.push(central, name);
      offset += local.byteLength + name.length + compressed.length;
      size += central.byteLength + name.length;
    }
    const end = new DataView(new ArrayBuffer(22));
    end.setUint32(0, 0x06054b50, true);
    end.setUint16(8, parts.size, true);
    end.setUint16(10, parts.size, true);
    end.setUint32(12, size, true);
    end.setUint32(16, offset, true);
    const file = new Blob([...chunks, ...directory, end], {type:images ? 'application/zip' : mime});
    check(file.size <= limit, images ? 'Export fewer slides at a time.' : 'Compressed workbook exceeds 32 MB.');
    return file;
  }
  return Object.freeze({read, write, imageZip:parts=>zip(parts,true)});
})();
