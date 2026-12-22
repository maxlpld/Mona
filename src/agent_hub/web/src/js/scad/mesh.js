// 0.26: triangle meshes — reading .stl, .obj and .3mf, writing .stl and coloured .3mf, smooth or sharp shading for the
// 3D view, and small .zip files. Used by the page, by its worker and by the engine's builder (cli.js).

// ---------------------------------------------------------------- reading
const bytesOf = (data) => (data instanceof Uint8Array ? data : new Uint8Array(data));

/** {vertices: Float32Array, triangles: Uint32Array} of a .stl, .obj or .3mf file */
export async function readMesh(name, data) {
  const b = bytesOf(data);
  const ext = String(name).toLowerCase().split('.').pop();
  let mesh;
  if (ext === 'stl') mesh = readStl(b);
  else if (ext === 'obj') mesh = readObj(new TextDecoder().decode(b));
  else if (ext === '3mf') mesh = await read3mf(b);
  else throw new Error('a mesh is a .stl, .obj or .3mf file');
  if (!mesh.triangles.length) throw new Error('this file has no 3D shape in it');
  return weld(mesh);
}

export function readStl(b) {
  const v = new DataView(b.buffer, b.byteOffset, b.byteLength);
  const n = b.length >= 84 ? v.getUint32(80, true) : 0;
  if (b.length >= 84 && 84 + n * 50 === b.length || (n && 84 + n * 50 <= b.length && !/^\s*solid[\s\S]*facet/.test(new TextDecoder().decode(b.subarray(0, 600))))) {
    const p = new Float32Array(n * 9);
    for (let i = 0; i < n; i++) for (let k = 0; k < 9; k++) p[i * 9 + k] = v.getFloat32(84 + i * 50 + 12 + k * 4, true);
    return { vertices: p, triangles: Uint32Array.from({ length: n * 3 }, (_, i) => i) };
  }
  const p = [];
  const re = /vertex\s+(\S+)\s+(\S+)\s+(\S+)/g;
  const text = new TextDecoder().decode(b);
  for (let m = re.exec(text); m; m = re.exec(text)) p.push(+m[1], +m[2], +m[3]);
  const verts = Float32Array.from(p.slice(0, Math.floor(p.length / 9) * 9));
  return { vertices: verts, triangles: Uint32Array.from({ length: verts.length / 3 }, (_, i) => i) };
}

function readObj(text) {
  const p = []; const t = [];
  for (const line of text.split('\n')) {
    const w = line.trim().split(/\s+/);
    if (w[0] === 'v') p.push(+w[1], +w[2], +w[3]);
    else if (w[0] === 'f') { const f = w.slice(1).map((x) => { const i = parseInt(x, 10); return i < 0 ? p.length / 3 + i : i - 1; }); for (let i = 2; i < f.length; i++) t.push(f[0], f[i - 1], f[i]); }
  }
  return { vertices: Float32Array.from(p), triangles: Uint32Array.from(t) };
}

async function read3mf(b) {
  const files = await unzip(b, (n) => /\.model$/i.test(n));
  const objects = new Map();
  const items = [];
  const attr = (s, n) => { const m = new RegExp(`(?:^|\\s)(?:\\w+:)?${n}="([^"]*)"`).exec(s); return m ? m[1] : null; };
  const matrix = (s) => { const m = (s || '1 0 0 0 1 0 0 0 1 0 0 0').trim().split(/\s+/).map(Number); return m.length === 12 ? m : [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0]; };
  const clean = (p) => String(p || '').replace(/^\//, '');
  const names = Object.keys(files);
  const main = names.find((n) => /^3d\/3dmodel\.model$/i.test(n)) || names[0];
  for (const [file, data] of Object.entries(files)) {
    const xml = new TextDecoder().decode(data);
    for (const m of xml.matchAll(/<object\s([^>]*)>([\s\S]*?)<\/object>/g)) {
      const id = clean(file) + '#' + attr(m[1], 'id');
      const verts = []; const tris = []; const parts = [];
      for (const v of m[2].matchAll(/<vertex\s([^>]*?)\/?>/g)) verts.push(+attr(v[1], 'x'), +attr(v[1], 'y'), +attr(v[1], 'z'));
      for (const t of m[2].matchAll(/<triangle\s([^>]*?)\/?>/g)) tris.push(+attr(t[1], 'v1'), +attr(t[1], 'v2'), +attr(t[1], 'v3'));
      for (const c of m[2].matchAll(/<component\s([^>]*?)\/?>/g)) parts.push({ id: clean(attr(c[1], 'path') || file) + '#' + attr(c[1], 'objectid'), m: matrix(attr(c[1], 'transform')) });
      objects.set(id, { verts, tris, parts });
    }
    if (file === main) for (const m of xml.matchAll(/<item\s([^>]*?)\/?>/g)) items.push({ id: clean(attr(m[1], 'path') || file) + '#' + attr(m[1], 'objectid'), m: matrix(attr(m[1], 'transform')) });
  }
  const p = []; const t = [];
  const put = (id, ms, deep = 0) => {
    const o = objects.get(id);
    if (!o || deep > 8) return;
    const base = p.length / 3;
    for (let i = 0; i < o.verts.length; i += 3) { let v = [o.verts[i], o.verts[i + 1], o.verts[i + 2]]; for (const m of ms) v = [0, 1, 2].map((k) => v[0] * m[k] + v[1] * m[3 + k] + v[2] * m[6 + k] + m[9 + k]); p.push(...v); }
    for (const i of o.tris) t.push(base + i);
    for (const c of o.parts) put(c.id, [c.m, ...ms], deep + 1);
  };
  for (const it of items) put(it.id, [it.m]);
  if (!t.length) for (const id of objects.keys()) put(id, []);
  return { vertices: Float32Array.from(p), triangles: Uint32Array.from(t) };
}

// corners at the same place become one vertex; empty triangles go
export function weld({ vertices, triangles }) {
  const map = new Map(); const out = []; const at = new Uint32Array(vertices.length / 3);
  const f = new Float32Array(3); const u = new Uint32Array(f.buffer);
  for (let i = 0; i < at.length; i++) {
    for (let k = 0; k < 3; k++) f[k] = vertices[i * 3 + k] + 0;
    const key = u[0] + ',' + u[1] + ',' + u[2];
    let j = map.get(key);
    if (j === undefined) { j = out.length / 3; map.set(key, j); out.push(f[0], f[1], f[2]); }
    at[i] = j;
  }
  const t = [];
  for (let i = 0; i < triangles.length; i += 3) { const a = at[triangles[i]]; const b = at[triangles[i + 1]]; const c = at[triangles[i + 2]]; if (a !== b && b !== c && a !== c) t.push(a, b, c); }
  return { vertices: Float32Array.from(out), triangles: Uint32Array.from(t) };
}

// ---------------------------------------------------------------- for the 3D view
/** Normals (smooth below ``crease`` degrees) and the lines of the sharp edges. */
export function shade({ vertices, triangles }, crease = 32) {
  const n = triangles.length / 3;
  const fn = new Float32Array(n * 3); const area = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const [a, b, c] = [triangles[i * 3] * 3, triangles[i * 3 + 1] * 3, triangles[i * 3 + 2] * 3];
    const ux = vertices[b] - vertices[a]; const uy = vertices[b + 1] - vertices[a + 1]; const uz = vertices[b + 2] - vertices[a + 2];
    const vx = vertices[c] - vertices[a]; const vy = vertices[c + 1] - vertices[a + 1]; const vz = vertices[c + 2] - vertices[a + 2];
    const x = uy * vz - uz * vy; const y = uz * vx - ux * vz; const z = ux * vy - uy * vx;
    const l = Math.hypot(x, y, z) || 1;
    fn[i * 3] = x / l; fn[i * 3 + 1] = y / l; fn[i * 3 + 2] = z / l; area[i] = l;
  }
  const count = new Uint32Array(vertices.length / 3 + 1);
  for (const v of triangles) count[v + 1]++;
  for (let i = 1; i < count.length; i++) count[i] += count[i - 1];
  const fill = count.slice(); const around = new Uint32Array(triangles.length);
  for (let i = 0; i < triangles.length; i++) around[fill[triangles[i]]++] = (i / 3) | 0;
  const limit = Math.cos(crease * Math.PI / 180);
  const pos = new Float32Array(triangles.length * 3); const nor = new Float32Array(triangles.length * 3);
  for (let i = 0; i < triangles.length; i++) {
    const f = (i / 3) | 0; const v = triangles[i];
    let x = 0; let y = 0; let z = 0;
    for (let k = count[v]; k < count[v + 1]; k++) { const g = around[k]; if (fn[g * 3] * fn[f * 3] + fn[g * 3 + 1] * fn[f * 3 + 1] + fn[g * 3 + 2] * fn[f * 3 + 2] >= limit) { x += fn[g * 3] * area[g]; y += fn[g * 3 + 1] * area[g]; z += fn[g * 3 + 2] * area[g]; } }
    const l = Math.hypot(x, y, z) || 1;
    for (let k = 0; k < 3; k++) pos[i * 3 + k] = vertices[v * 3 + k];
    nor[i * 3] = x / l; nor[i * 3 + 1] = y / l; nor[i * 3 + 2] = z / l;
  }
  const edges = new Map(); const lines = [];
  const nv = vertices.length / 3;
  for (let i = 0; i < triangles.length; i += 3) for (let k = 0; k < 3; k++) {
    const a = triangles[i + k]; const b = triangles[i + (k + 1) % 3];
    const key = a < b ? a * nv + b : b * nv + a; const f = i / 3; const g = edges.get(key);
    if (g === undefined) { edges.set(key, f); continue; }
    edges.delete(key);
    if (fn[g * 3] * fn[f * 3] + fn[g * 3 + 1] * fn[f * 3 + 1] + fn[g * 3 + 2] * fn[f * 3 + 2] < limit) lines.push(vertices[a * 3], vertices[a * 3 + 1], vertices[a * 3 + 2], vertices[b * 3], vertices[b * 3 + 1], vertices[b * 3 + 2]);
  }
  return { vertices: pos, normals: nor, triangles: Uint32Array.from({ length: triangles.length }, (_, i) => i), lines: Float32Array.from(lines) };
}

// ---------------------------------------------------------------- writing
export function writeStl(list) {
  const n = list.reduce((s, b) => s + b.triangles.length / 3, 0);
  const out = new Uint8Array(84 + n * 50); const v = new DataView(out.buffer);
  out.set(new TextEncoder().encode('Mona model').subarray(0, 80)); v.setUint32(80, n, true);
  let at = 84;
  for (const b of list) for (let i = 0; i < b.triangles.length; i += 3) {
    const p = [0, 1, 2].map((k) => { const j = b.triangles[i + k] * 3; return [b.vertices[j], b.vertices[j + 1], b.vertices[j + 2]]; });
    const u = p[1].map((x, k) => x - p[0][k]); const w = p[2].map((x, k) => x - p[0][k]);
    const c = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]]; const l = Math.hypot(...c) || 1;
    c.forEach((x, k) => v.setFloat32(at + k * 4, x / l, true));
    p.flat().forEach((x, k) => v.setFloat32(at + 12 + k * 4, x, true));
    at += 50;
  }
  return out;
}

/** One object made of its coloured parts, readable by slicers and 3D viewers. */
export function write3mf(list, title = 'Model') {
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const f = (x) => String(+x.toFixed(5));
  let xml = '<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">\n' +
    `<metadata name="Title">${esc(title)}</metadata>\n<resources>\n<basematerials id="1">${list.map((b, i) => `<base name="${esc(b.name || 'Part ' + (i + 1))}" displaycolor="${(b.color || '#c8c8c8').toUpperCase()}FF"/>`).join('')}</basematerials>\n`;
  list.forEach((b, i) => {
    const v = []; for (let k = 0; k < b.vertices.length; k += 3) v.push(`<vertex x="${f(b.vertices[k])}" y="${f(b.vertices[k + 1])}" z="${f(b.vertices[k + 2])}"/>`);
    const t = []; for (let k = 0; k < b.triangles.length; k += 3) t.push(`<triangle v1="${b.triangles[k]}" v2="${b.triangles[k + 1]}" v3="${b.triangles[k + 2]}"/>`);
    xml += `<object id="${i + 2}" type="model" pid="1" pindex="${i}" name="${esc(b.name || '')}"><mesh><vertices>${v.join('')}</vertices><triangles>${t.join('')}</triangles></mesh></object>\n`;
  });
  const top = list.length + 2;
  xml += `<object id="${top}" type="model" name="${esc(title)}"><components>${list.map((_, i) => `<component objectid="${i + 2}"/>`).join('')}</components></object>\n</resources>\n<build><item objectid="${top}"/></build>\n</model>`;
  const enc = (s) => new TextEncoder().encode(s);
  return zip([['[Content_Types].xml', enc('<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')],
    ['_rels/.rels', enc('<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')],
    ['3D/3dmodel.model', enc(xml)]]);
}

// ---------------------------------------------------------------- .zip
const CRC = (() => { const t = new Uint32Array(256); for (let i = 0; i < 256; i++) { let c = i; for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; t[i] = c >>> 0; } return t; })();
const crc32 = (b) => { let c = 0xFFFFFFFF; for (let i = 0; i < b.length; i++) c = CRC[(c ^ b[i]) & 255] ^ (c >>> 8); return (c ^ 0xFFFFFFFF) >>> 0; };
export function zip(entries) {
  const parts = []; const dir = []; let at = 0;
  for (const [name, data] of entries) {
    const n = new TextEncoder().encode(name); const c = crc32(data);
    const h = new DataView(new ArrayBuffer(30)); h.setUint32(0, 0x04034b50, true); h.setUint16(4, 20, true); h.setUint16(6, 0x800, true); h.setUint16(12, 0x21, true); h.setUint32(14, c, true); h.setUint32(18, data.length, true); h.setUint32(22, data.length, true); h.setUint16(26, n.length, true);
    const d = new DataView(new ArrayBuffer(46)); d.setUint32(0, 0x02014b50, true); d.setUint16(4, 20, true); d.setUint16(6, 20, true); d.setUint16(8, 0x800, true); d.setUint16(14, 0x21, true); d.setUint32(16, c, true); d.setUint32(20, data.length, true); d.setUint32(24, data.length, true); d.setUint16(28, n.length, true); d.setUint32(42, at, true);
    parts.push(new Uint8Array(h.buffer), n, data); dir.push(new Uint8Array(d.buffer), n); at += 30 + n.length + data.length;
  }
  const size = dir.reduce((s, x) => s + x.length, 0);
  const e = new DataView(new ArrayBuffer(22)); e.setUint32(0, 0x06054b50, true); e.setUint16(8, entries.length, true); e.setUint16(10, entries.length, true); e.setUint32(12, size, true); e.setUint32(16, at, true);
  const all = [...parts, ...dir, new Uint8Array(e.buffer)]; const out = new Uint8Array(all.reduce((s, x) => s + x.length, 0)); let p = 0;
  for (const x of all) { out.set(x, p); p += x.length; }
  return out;
}
export async function unzip(b, want = () => true) {
  const v = new DataView(b.buffer, b.byteOffset, b.byteLength); let e = b.length - 22;
  while (e >= 0 && v.getUint32(e, true) !== 0x06054b50) e--;
  if (e < 0) throw new Error('this file is damaged (not a .zip inside)');
  let at = v.getUint32(e + 16, true); const count = v.getUint16(e + 10, true); const out = {}; let total = 0;
  for (let i = 0; i < count && v.getUint32(at, true) === 0x02014b50; i++) {
    const how = v.getUint16(at + 10, true); const size = v.getUint32(at + 20, true); const nl = v.getUint16(at + 28, true); const local = v.getUint32(at + 42, true);
    const name = new TextDecoder().decode(b.subarray(at + 46, at + 46 + nl));
    if (want(name)) {
      const s = local + 30 + v.getUint16(local + 26, true) + v.getUint16(local + 28, true); const raw = b.subarray(s, s + size);
      const data = how === 0 ? raw : new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).arrayBuffer());
      total += data.length; if (total > 600e6) throw new Error('this file is too large'); out[name] = data;
    }
    at += 46 + nl + v.getUint16(at + 30, true) + v.getUint16(at + 32, true);
  }
  return out;
}
