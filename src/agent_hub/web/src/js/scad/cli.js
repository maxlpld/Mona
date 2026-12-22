// 0.26: builds a model on the computer of the engine (Node.js), so Mona can check what she made and a print can start
// without a page open.  node cli.js <project folder> [--no-pictures]
// Reads model.scad (+ params.json) or model.json; writes build/status.json, build/parts/*.stl, build/*.png, preview.png.
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { build } from './eval.js';
import { parameters } from './lang.js';
import { readMesh, writeStl, write3mf } from './mesh.js';
import { makeFont, needsText } from './text.js';
import { draw } from './draw.js';

const here = path.dirname(fileURLToPath(import.meta.url));
const vendor = path.resolve(here, '../../vendor');
const folder = path.resolve(process.argv[2] || '.');
const out = path.join(folder, 'build');
const read = (f) => fs.readFileSync(path.join(folder, f));
const mod = (f) => import(pathToFileURL(path.join(vendor, f)).href);

function png({ width, height, data }) {
  const table = Array.from({ length: 256 }, (_, i) => { let c = i; for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
  const crc = (b) => { let c = 0xFFFFFFFF; for (const x of b) c = table[(c ^ x) & 255] ^ (c >>> 8); return (c ^ 0xFFFFFFFF) >>> 0; };
  const chunk = (t, d) => { const h = Buffer.concat([Buffer.from(t), d]); const l = Buffer.alloc(4); l.writeUInt32BE(d.length); const e = Buffer.alloc(4); e.writeUInt32BE(crc(h)); return Buffer.concat([l, h, e]); };
  const head = Buffer.alloc(13); head.writeUInt32BE(width, 0); head.writeUInt32BE(height, 4); head[8] = 8; head[9] = 2;
  const raw = Buffer.alloc((width * 3 + 1) * height); for (let y = 0; y < height; y++) Buffer.from(data.buffer, y * width * 3, width * 3).copy(raw, y * (width * 3 + 1) + 1);
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', head), chunk('IDAT', zlib.deflateSync(raw)), chunk('IEND', Buffer.alloc(0))]);
}

async function fromScript() {
  const source = read('model.scad').toString('utf8');
  let values = {};
  try { values = JSON.parse(read('params.json').toString('utf8')).values || {}; } catch {}
  const K = await (await mod('manifold/manifold.js')).default({ wasmBinary: fs.readFileSync(path.join(vendor, 'manifold/manifold.wasm')) });
  K.setup();
  const files = {}; const sources = {};
  const list = (dir) => { try { return fs.readdirSync(path.join(folder, dir)); } catch { return []; } };
  for (const dir of ['', 'imports']) for (const n of list(dir)) {
    const rel = dir ? dir + '/' + n : n;
    if (/\.(stl|obj|3mf)$/i.test(n) && source.includes(n)) files[rel] = files[n] = await readMesh(n, read(rel));
    else if (/\.scad$/i.test(n) && n !== 'model.scad') sources[n] = read(rel).toString('utf8');
  }
  let font = null;
  if (needsText(source + Object.values(sources).join('\n'))) { const ot = await mod('opentype/opentype.js'); font = await makeFont(async (n) => fs.readFileSync(path.join(vendor, 'pdfjs/standard_fonts', n)), ot.default || ot); }
  const r = build(source, K, { values, files, sources, font, seconds: 90 });
  return { bodies: r.bodies, bounds: r.bounds, extra: { parameters: parameters(source).map((p) => ({ ...p, now: p.name in values ? values[p.name] : p.value })), log: r.log, warnings: r.warnings } };
}

async function fromFeatures() {
  const model = JSON.parse(read('model.json').toString('utf8'));
  const occt = await mod('occt/replicad_single.js'); const replicad = await mod('replicad/replicad.js'); const kernel = await import('../cad/kernel.js');
  replicad.setOC(await occt.default({ wasmBinary: fs.readFileSync(path.join(vendor, 'occt/replicad_single.wasm')) }));
  kernel.setKernel(replicad);
  const files = {};
  for (const f of model.features || []) if (f.type === 'import' && f.file) { try { files[f.file] = new Blob([read(f.file)]); } catch {} }
  const { state, features, vars, varErrors } = await kernel.build(model, { files });
  const m = kernel.meshes(state);
  const bad = m.bodies.filter((b) => b.error);
  return { bodies: m.bodies.filter((b) => b.vertices), bounds: m.bounds, extra: { features: features.map((f, i) => ({ id: f.id, type: (model.features[i] || {}).type, name: (model.features[i] || {}).name, ok: f.ok, ...(f.error ? { error: f.error } : {}), ...(f.warning ? { warning: f.warning } : {}) })), variables: vars, variable_errors: varErrors, warnings: bad.map((b) => `${b.name}: ${b.error}`) } };
}

const script = fs.existsSync(path.join(folder, 'model.scad'));
const t0 = Date.now();
fs.mkdirSync(path.join(out, 'parts'), { recursive: true });
let status;
try {
  const { bodies, bounds, extra } = script ? await fromScript() : await fromFeatures();
  for (const n of fs.readdirSync(path.join(out, 'parts'))) fs.unlinkSync(path.join(out, 'parts', n));
  bodies.forEach((b, i) => fs.writeFileSync(path.join(out, 'parts', `${i + 1}.stl`), writeStl([b])));
  if (bodies.length) fs.writeFileSync(path.join(out, 'model.3mf'), write3mf(bodies, path.basename(folder)));
  if (bodies.length && !process.argv.includes('--no-pictures')) {
    for (const v of ['iso', 'front', 'top', 'right']) fs.writeFileSync(path.join(out, v + '.png'), png(draw(bodies, v)));
    fs.writeFileSync(path.join(folder, 'preview.png'), png(draw(bodies, 'iso', 480, 360)));
  }
  const size = bounds ? bounds[1].map((v, i) => +(v - bounds[0][i]).toFixed(3)) : null;
  status = { ok: true, ...extra, size, bounds, parts: bodies.map((b, i) => ({ name: b.name, color: b.color || null, file: `build/parts/${i + 1}.stl`, triangles: b.triangles.length / 3, volume_mm3: b.volume == null ? null : +b.volume.toFixed(2) })) };
  if (!bodies.length) Object.assign(status, { ok: false, error: 'the model has no shape' });
} catch (e) { status = { ok: false, error: (e && e.message) || String(e), line: (e && e.line) || 0, parts: [] }; }
status.built = new Date().toISOString();
status.ms = Date.now() - t0;
if (status.ok) status.views = ['build/iso.png', 'build/front.png', 'build/top.png', 'build/right.png'];
status.key = process.env.MONA_BUILD_KEY || '';
fs.writeFileSync(path.join(out, 'status.json'), JSON.stringify(status, null, 1));
process.stdout.write(JSON.stringify({ ok: status.ok, error: status.error || '' }) + '\n');
process.exit(0);
