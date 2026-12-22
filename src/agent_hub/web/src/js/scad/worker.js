// 0.26: builds models in the background, so a slider never freezes the page.
// {id, cmd: 'build', source, values, files: {name: ArrayBuffer}, sources: {name: text}} → {id, result} (meshes ready to draw)
// {id, cmd: 'export', format: 'stl' | '3mf', title} → {id, result: {data}}
import { build } from './eval.js';
import { parameters } from './lang.js';
import { readMesh, shade, writeStl, write3mf } from './mesh.js';
import { makeFont, needsText } from './text.js';

let kernel = null;
let font = null;
const meshes = new Map();
let last = null;

const lib = () => (kernel ||= (async () => { const m = await (await import('../../vendor/manifold/manifold.js')).default(); m.setup(); return m; })());
const letters = () => (font ||= (async () => {
  const ot = await import('../../vendor/opentype/opentype.js');
  return makeFont(async (n) => new Uint8Array(await (await fetch(new URL('../../vendor/pdfjs/standard_fonts/' + n, import.meta.url))).arrayBuffer()), ot.default || ot);
})().catch(() => { font = null; return null; }));

self.onmessage = async (event) => {
  const { id, cmd } = event.data || {};
  try {
    if (cmd === 'build') {
      const { source, values = {}, files = {}, sources = {} } = event.data;
      const K = await lib();
      const ready = {};
      for (const [name, data] of Object.entries(files)) { const key = name + ':' + data.byteLength; if (!meshes.has(key)) meshes.set(key, await readMesh(name, data)); ready[name] = meshes.get(key); }
      const all = source + Object.values(sources).join('\n');
      const r = build(source, K, { values, files: ready, sources, font: needsText(all) ? await letters() : null });
      last = r.bodies;
      const bodies = r.bodies.map((b) => ({ name: b.name, color: b.color, volume: b.volume, area: b.area, min: b.min, max: b.max, count: b.triangles.length / 3, ...shade(b) }));
      const transfer = bodies.flatMap((b) => [b.vertices.buffer, b.normals.buffer, b.triangles.buffer, b.lines.buffer]);
      self.postMessage({ id, result: { ...r, bodies, parameters: parameters(source) } }, transfer);
    } else if (cmd === 'export') {
      if (!last || !last.length) throw new Error('there is no shape to export yet');
      const data = event.data.format === '3mf' ? write3mf(last, event.data.title) : writeStl(event.data.part !== undefined ? [last[event.data.part]] : last);
      self.postMessage({ id, result: { data } }, [data.buffer]);
    } else throw new Error('unknown command ' + cmd);
  } catch (e) { self.postMessage({ id, error: (e && e.message) || String(e), line: (e && e.line) || 0 }); }
};
