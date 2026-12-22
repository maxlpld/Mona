// 0.26: a 3D model beside the chat: turn it, move its sliders and see it change at once. Shape models (model.scad) are
// built here in the background (Manifold); exact parts (model.json, the CAD page) with OpenCascade, their variables as
// sliders. What you set is saved with the model, so Mona knows it, and it is the same on every device.
import { api } from './api.js';
import { h, icon, button, toast, menu, put, promptDialog } from './ui.js';
import { VersionBar } from './versions.js';
import { saveAs } from './save.js';
import { value as calc, fmt } from './cad/expr.js';
import { evalVars } from './cad/model.js';
import { reportBuild } from './cad/report.js';
import { printDialog } from './slicing.js';

const B = '/api/v1/cad';
const qs = (o) => '?' + new URLSearchParams(o).toString();
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const COLOR = /^#[0-9a-f]{6}$/i;

// one background builder: a call at a time, the newest wins
class Builder {
  constructor(url) { this.url = url; this.calls = new Map(); this.seq = 0; }
  call(cmd, data = {}) {
    if (!this.w) {
      this.w = new Worker(this.url, { type: 'module' });
      this.w.onmessage = (e) => { const c = this.calls.get(e.data.id); if (!c) return; this.calls.delete(e.data.id); if (e.data.error) c.no(Object.assign(new Error(e.data.error), { line: e.data.line })); else c.yes(e.data.result); };
      this.w.onerror = (e) => { for (const c of this.calls.values()) c.no(new Error(e.message || 'the builder stopped')); this.calls.clear(); this.w = null; };
    }
    const id = ++this.seq;
    return new Promise((yes, no) => { this.calls.set(id, { yes, no }); this.w.postMessage({ id, cmd, ...data }); });
  }
  end() { if (this.w) this.w.terminate(); this.w = null; this.calls.clear(); }
}

// ---- the controls of the parameters, in groups; ``now(p)`` its value, ``set(p, value, final)``
export function controls(params, now, set, reset) {
  const groups = new Map();
  for (const p of params) { const g = p.group || ''; if (!groups.has(g)) groups.set(g, []); groups.get(g).push(p); }
  const rows = new Map();
  const digits = (p) => Math.max(0, Math.min(4, (String(p.step || '').split('.')[1] || '').length));
  const row = (p) => {
    const v = now(p);
    const back = button(`Reset ${p.label}`, { icon: 'undo', iconOnly: true, kind: 'ghost tiny param-reset', onclick: () => { reset(p); } });
    let input; let sync;
    if (p.type === 'number') {
      const slide = h('input', { type: 'range', min: Math.min(p.min, v), max: Math.max(p.max, v), step: p.step, 'aria-label': p.label });
      const box = h('input', { type: 'number', step: p.step, class: 'param-num', 'aria-label': p.label + ' (number)' });
      const paint = (x) => { slide.style.setProperty('--at', (100 * (x - +slide.min) / ((+slide.max - +slide.min) || 1)) + '%'); };
      slide.addEventListener('input', () => { const x = +(+slide.value).toFixed(digits(p) || 0); box.value = x; paint(x); set(p, x, false); });
      slide.addEventListener('change', () => set(p, +(+slide.value).toFixed(digits(p) || 0), true));
      box.addEventListener('change', () => { if (box.value === '' || !Number.isFinite(+box.value)) { box.value = now(p); return; } set(p, +box.value, true); sync(+box.value); });
      sync = (x) => { slide.min = Math.min(p.min, x); slide.max = Math.max(p.max, x); slide.value = x; if (document.activeElement !== box) box.value = x; paint(x); };
      input = [box, slide];
    } else if (p.type === 'boolean') {
      const c = h('input', { type: 'checkbox', role: 'switch', 'aria-label': p.label, onchange: () => set(p, c.checked, true) });
      sync = (x) => { c.checked = !!x; };
      input = h('label', { class: 'toggle' }, c, h('span', { class: 'switch' }));
    } else if (p.type === 'choice') {
      const s = h('select', { 'aria-label': p.label, onchange: () => { const o = p.options[s.selectedIndex]; set(p, o.value, true); } }, p.options.map((o) => h('option', {}, o.label)));
      sync = (x) => { s.selectedIndex = Math.max(0, p.options.findIndex((o) => same(o.value, x))); };
      input = s;
    } else if (p.type === 'vector') {
      const boxes = p.value.map((_, i) => h('input', { type: 'number', step: 'any', class: 'param-num', 'aria-label': `${p.label} ${i + 1}`, onchange: () => set(p, boxes.map((b) => +b.value || 0), true) }));
      sync = (x) => boxes.forEach((b, i) => { if (document.activeElement !== b) b.value = x[i]; });
      input = h('div', { class: 'param-vec' }, boxes);
    } else if (typeof p.value === 'string' && COLOR.test(p.value)) {
      const c = h('input', { type: 'color', 'aria-label': p.label, oninput: () => set(p, c.value, false), onchange: () => set(p, c.value, true) });
      sync = (x) => { c.value = COLOR.test(x) ? x : p.value; };
      input = c;
    } else {
      const t = h('input', { type: 'text', 'aria-label': p.label, oninput: () => set(p, t.value, false), onchange: () => set(p, t.value, true) });
      sync = (x) => { if (document.activeElement !== t) t.value = x; };
      input = t;
    }
    const wide = p.type === 'number';
    const el = h('div', { class: 'param' + (wide ? ' wide' : ''), title: p.name }, h('span', { class: 'param-label' }, p.label), back, input);
    const fresh = () => { const x = now(p); sync(x); el.classList.toggle('changed', !same(x, p.value)); };
    fresh();
    rows.set(p.name, fresh);
    return el;
  };
  const el = h('div', { class: 'params' }, [...groups].map(([g, list]) => h('details', { class: 'param-group', open: true }, h('summary', {}, icon('chevron-down'), g || 'Sizes'), list.map(row))));
  return { el, sync: () => rows.forEach((f) => f()) };
}

export class ModelPane {
  constructor(ref, ctx) { this.ref = ref; this.ctx = ctx; this.values = {}; this.files = {}; this.fileMarks = {}; this.at = null; this.mode = 'model'; }

  async mount(host) {
    const m = await api.get(`${B}/model${qs({ project: this.ref })}`);
    this.kind = m.kind === 'script' ? 'script' : 'features';
    this.versions = new VersionBar({ onView: (n) => this.showVersion(n), onRestore: async (n) => { try { const r = await api.post(`${B}/versions`, { project: this.ref, restore: n }); this.at = null; this.versions.set(r.versions); await this.fetch(); toast(`Version ${n} is back`); } catch (e) { toast(e.message, 'error'); } } });
    this.tabs = h('div', { class: 'seg-tabs', role: 'tablist' });
    this.viewHost = h('div', { class: 'cad-view model-view' });
    this.busyEl = h('span', { class: 'model-busy', hidden: true }, icon('refresh', 'spin'));
    this.infoEl = h('div', { class: 'model-info' });
    this.warnEl = h('div', { class: 'app-problems', hidden: true });
    this.paramsEl = h('div', { class: 'model-params' });
    this.sourceEl = h('textarea', { class: 'model-source', spellcheck: 'false', 'aria-label': 'Source of the model', oninput: () => this.edited() });
    this.stage = h('div', { class: 'model-stage' }, h('div', { class: 'model-3d' }, this.viewHost, this.busyEl, this.infoEl), this.paramsEl, this.sourceEl);
    host.classList.add('model-pane');
    host.append(h('div', { class: 'pane-bar' }, this.kind === 'script' ? this.tabs : null, this.versions.el, h('span', { class: 'spacer' }),
      button('Print…', { icon: 'printer3d', kind: 'small', title: 'Slice this model and start it on a printer', onclick: () => this.print() }),
      button('Export', { icon: 'download', iconOnly: true, kind: 'ghost small', onclick: (e) => this.exportMenu(e.currentTarget) }),
      button('More', { icon: 'more', iconOnly: true, kind: 'ghost small', onclick: (e) => this.more(e.currentTarget) })), this.warnEl, this.stage);
    this.setMode('model');
    this.builder = new Builder(this.kind === 'script' ? new URL('./scad/worker.js', import.meta.url) : new URL('./cad/worker.js', import.meta.url));
    const { Viewer } = await import('./cad/viewer.js');
    if (this.gone) return;
    this.viewer = new Viewer(this.viewHost, {});
    this.viewer.showGrid = true;
    this.themeObs = new MutationObserver(() => this.viewer && this.viewer.theme());
    this.themeObs.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'data-tone', 'style'] });
    await this.fetch();
    this.loadVersions();
  }

  destroy() { this.gone = true; if (this.dirty) this.save(); clearTimeout(this.reportTimer); if (this.themeObs) this.themeObs.disconnect(); if (this.viewer) this.viewer.destroy(); this.viewer = null; if (this.builder) this.builder.end(); }
  show() { if (this.viewer) this.viewer.resize(); }

  setMode(m) {
    this.mode = m;
    this.stage.classList.toggle('source', m === 'source');
    put(this.tabs, [['model', 'Model'], ['source', 'Source']].map(([k, l]) => h('button', { type: 'button', role: 'tab', 'aria-selected': String(k === m), class: k === m ? 'on' : '', onclick: () => this.setMode(k) }, l)));
    if (m === 'model') this.show();
  }

  // answers can come back in another order than they were asked: only the newest question counts
  async loadVersions() {
    const n = this.asked = (this.asked || 0) + 1;
    try { const r = await api.get(`${B}/versions${qs({ project: this.ref })}`); if (n === this.asked) this.versions.set(r.versions); } catch {}
  }

  // ------------------------------------------------------------ the model from the engine
  async fetch() {
    if (this.kind === 'script') {
      const r = await api.get(`${B}/script${qs({ project: this.ref })}`);
      this.take(r);
    } else {
      const r = await api.get(`${B}/model${qs({ project: this.ref })}`);
      this.model = r.model; this.mtime = r.mtime;
      this.defaults ||= Object.fromEntries((r.model.variables || []).map((v) => [v.name, v.value]));
      this.build();
    }
  }

  take(r) {
    this.source = r.source; this.values = { ...(r.values || {}) }; this.sources = r.sources || {}; this.list = r.files || []; this.mtime = r.mtime; this.node = r.node; this.key = r.key;
    if (document.activeElement !== this.sourceEl || !this.dirtySource) this.sourceEl.value = r.source;
    this.build();
  }

  async showVersion(n) {
    this.at = n;
    this.stage.classList.toggle('old', n !== null);
    if (n === null) { await this.fetch(); return; }
    try {
      const r = await api.get(`${B}/version${qs({ project: this.ref, n })}`);
      if (this.at !== n) return;
      if (this.kind === 'script') this.take({ ...r, mtime: this.mtime }); else { this.model = r.model; this.build(); }
    } catch (e) { toast(e.message, 'error'); }
  }

  async onEvent(e) {
    if (e.type !== 'docs.changed' || e.kind !== 'cad' || e.project !== this.ref || e.removed) return;
    if (e.client && e.client === this.ctx.client) return;
    this.loadVersions();
    if (this.at !== null) return;
    this.pull();
  }

  // take what changed on the engine; what is being moved here is saved first
  pull() {
    clearTimeout(this.pullTimer);
    this.pullTimer = setTimeout(async () => {
      if (this.dirty || this.saving) { this.behind = true; return; }
      this.behind = false;
      try {
        if (this.kind === 'script') {
          const r = await api.get(`${B}/script${qs({ project: this.ref })}`);
          if (this.dirty || this.saving || this.at !== null) { this.behind = true; return; }
          if (r.source !== this.source || !same(r.values, this.values) || !same(r.sources, this.sources) || !same(r.files, this.list)) this.take(r); else this.mtime = r.mtime;
        } else {
          const r = await api.get(`${B}/model${qs({ project: this.ref })}`);
          if (this.dirty || this.saving || this.at !== null) { this.behind = true; return; }
          if (!same(r.model, this.model)) { this.model = r.model; this.build(); }
          this.mtime = r.mtime;
        }
      } catch {}
    }, 120);
  }

  // ------------------------------------------------------------ building: one at a time, the newest last
  async build() {
    if (this.running) { this.again = true; return; }
    this.running = true;
    const busy = setTimeout(() => { this.busyEl.hidden = false; }, 250);
    try {
      do {
        this.again = false;
        const made = this.kind === 'script' ? await this.buildScript() : await this.buildPart();
        if (this.gone) return;
        this.result = made;
        this.viewer.setBodies(made.bodies, made.bounds);
        const size = this.viewer.size();                         // grown out of the view, or tiny in it: fit it again
        if (!this.fitted) this.fitted = size; else if (size > this.fitted * 1.35 || size < this.fitted * 0.6) { this.viewer.fit(); this.fitted = size; }
        this.problem(made.bodies.length ? '' : made.trouble || 'the model has no shape', 0, made.warnings || []);
        this.info();
        this.params();
      } while (this.again);
      if (this.at === null) this.reportSoon();
    } catch (e) {
      if (!this.gone) { this.problem(e.message, e.line); this.params(); }
    } finally { clearTimeout(busy); this.busyEl.hidden = true; this.running = false; if (this.again && !this.gone) this.build(); }
  }

  async data(file, mark) {
    if (!this.files[file] || this.fileMarks[file] !== mark) {
      const r = await api.request('GET', `${B}/file${qs({ project: this.ref, file })}`, undefined, { raw: true });
      this.files[file] = await r.arrayBuffer(); this.fileMarks[file] = mark;
    }
    return this.files[file].slice(0);
  }

  async buildScript() {
    const files = {};
    for (const f of this.list || []) {
      const short = f.file.split('/').pop();
      if (!this.source.includes(short)) continue;
      const d = await this.data(f.file, f.mtime);
      files[f.file] = d; if (short !== f.file) files[short] = d.slice(0);
    }
    const r = await this.builder.call('build', { source: this.source, values: this.values, files, sources: this.sources });
    this.parameters = r.parameters;
    return r;
  }

  async buildPart() {
    const files = {};
    for (const f of this.model.features || []) if (f.type === 'import' && f.file && !f.suppressed) { try { files[f.file] = await this.data(f.file, 0); } catch {} }
    const t0 = Date.now();
    const r = await this.builder.call('build', { model: JSON.parse(JSON.stringify(this.model)), files });
    r.ms = Date.now() - t0;
    const bad = r.features.filter((f) => !f.ok);
    if (bad.length) r.warnings = bad.map((f) => `${f.id}: ${f.error || 'does not build'}`);
    const vars = evalVars(this.model).values;
    this.parameters = (this.model.variables || []).map((v) => {
      const plain = typeof v.value === 'number' || /^-?\d+(\.\d+)?$/.test(String(v.value).trim());
      if (!plain) return null;                                    // a formula of other sizes: it follows them
      const base = +(this.defaults[v.name] !== undefined && Number.isFinite(+this.defaults[v.name]) ? this.defaults[v.name] : v.value);
      const a = Math.abs(base) || 10;
      return { name: v.name, label: v.comment || v.label || v.name.replace(/_/g, ' '), value: base, type: 'number', min: v.min ?? (base < 0 ? -2 * a : 0), max: v.max ?? 2 * a, step: Number.isInteger(base) && a >= 8 ? 1 : a > 2 ? 0.1 : 0.01, now: vars[v.name] };
    }).filter(Boolean);
    return r;
  }

  problem(text, line = 0, warnings = []) {
    const all = text ? [text] : warnings;
    this.warnEl.hidden = !all.length;
    if (!all.length) return;
    const said = (line ? `Line ${line}: ` : '') + all[0];
    put(this.warnEl, icon('warning'), h('span', { class: 'grow', title: all.join('\n') }, said.slice(0, 200)), all.length > 1 ? h('span', { class: 'muted' }, `+${all.length - 1}`) : null,
      button('Ask Mona to fix it', { kind: 'small', onclick: () => this.ctx.ask(`The model “${this.ref}” has a problem, please fix it: ${line ? `line ${line}: ` : ''}${all.slice(0, 5).join('; ')}`, true) }));
  }

  info() {
    const b = this.result.bounds;
    const bodies = this.result.bodies.filter((x) => x.vertices);
    const colors = [...new Set(bodies.map((x) => x.color).filter(Boolean))];
    const vol = bodies.reduce((n, x) => n + (x.volume || 0), 0) / 1000;
    put(this.infoEl, b ? h('strong', {}, b[1].map((v, i) => fmt(+(v - b[0][i]).toFixed(1))).join(' × ') + ' mm') : null,
      colors.length ? h('span', { class: 'swatches' }, colors.slice(0, 8).map((c) => h('i', { class: 'swatch', style: { background: c }, title: c }))) : null,
      vol ? h('span', { class: 'muted' }, `${fmt(+vol.toFixed(vol < 10 ? 2 : 1))} cm³`) : null);
  }

  // ------------------------------------------------------------ sliders
  now(p) { if (this.kind === 'script') return p.name in this.values ? this.values[p.name] : p.value; const v = (this.model.variables || []).find((x) => x.name === p.name); return v ? +calc(v.value, {}) : p.value; }

  params() {
    const list = this.parameters || [];
    const shape = JSON.stringify(list.map(({ now, ...p }) => p));
    if (this.controls && this.shape === shape) { this.controls.sync(); this.resetAll(); return; }
    this.shape = shape;
    if (!list.length) { this.controls = null; put(this.paramsEl, h('p', { class: 'muted small-text pad' }, 'This model has no sliders. Ask Mona to make a size adjustable.')); return; }
    this.controls = controls(list, (p) => this.now(p), (p, v, final) => this.setValue(p, v, final), (p) => this.setValue(p, p.value, true));
    this.allBtn = button('Reset all', { kind: 'ghost small', onclick: () => { for (const p of list) if (!same(this.now(p), p.value)) this.setValue(p, p.value, false); this.saveSoon(); this.controls.sync(); this.resetAll(); } });
    put(this.paramsEl, h('div', { class: 'params-head' }, h('span', {}, 'Parameters'), h('span', { class: 'spacer' }), this.allBtn), this.controls.el);
    this.resetAll();
  }

  resetAll() { if (this.allBtn) this.allBtn.disabled = !(this.parameters || []).some((p) => !same(this.now(p), p.value)); }

  setValue(p, v) {
    if (this.at !== null) { toast('This is an older version: go back to it to change it.'); this.controls.sync(); return; }
    if (this.kind === 'script') { if (same(v, p.value)) delete this.values[p.name]; else this.values[p.name] = v; }
    else { const x = (this.model.variables || []).find((y) => y.name === p.name); if (x) x.value = v; }
    this.build();
    this.saveSoon();
    if (this.controls) this.controls.sync();
    this.resetAll();
  }

  edited() {
    if (this.at !== null) { this.sourceEl.value = this.source; return; }
    this.dirtySource = true;
    clearTimeout(this.editTimer);
    this.editTimer = setTimeout(() => { this.source = this.sourceEl.value; this.build(); this.saveSoon(); }, 500);
  }

  async flush() { while (this.dirty || this.saving) { if (this.saving) await new Promise((r) => setTimeout(r, 40)); else await this.save(); } }

  saveSoon() { this.dirty = true; clearTimeout(this.saveTimer); this.saveTimer = setTimeout(() => this.save(), 350); }

  async save() {
    clearTimeout(this.saveTimer);
    if (this.saving) { this.saveSoon(); return; }
    this.saving = true;
    this.dirty = false;
    try {
      if (this.kind === 'script') {
        const body = { project: this.ref, values: this.values, client: this.ctx.client, base_mtime: this.mtime };
        if (this.dirtySource) body.source = this.source;
        const r = await api.request('PUT', `${B}/script`, body);
        if (r.conflict) { toast('Mona changed this model meanwhile: her version is shown.'); this.dirtySource = false; this.take(r); return; }
        this.dirtySource = false; this.mtime = r.mtime; if (r.key) this.key = r.key;
      } else {
        const r = await api.put(`${B}/model`, { project: this.ref, model: this.model, base_mtime: this.mtime });
        if (r.conflict) { this.model = r.model; this.build(); }
        this.mtime = r.mtime;
      }
    } catch (e) { if (!this.gone) toast(e.message, 'error'); } finally { this.saving = false; if (this.dirty) this.saveSoon(); else if (this.behind) this.pull(); }
  }

  // its picture for the start screen; without Node.js on the computer of the engine also the shapes for the slicer
  reportSoon() { clearTimeout(this.reportTimer); this.reportTimer = setTimeout(() => this.report().catch(() => {}), 1800); }

  async report() {
    if (this.gone || !this.viewer || !this.viewHost.offsetWidth || this.dirty || this.saving || !this.result || !this.result.bodies.length) return;
    if (this.kind === 'features') { await reportBuild({ project: this.ref, model: this.model, mtime: this.mtime, result: this.result, viewer: this.viewer, still: () => !this.gone }); return; }
    const send = (file, body) => api.request('POST', `${B}/file${qs({ project: this.ref, file })}`, body);
    await send('preview.png', await this.viewer.snapshot('iso', 480, 360));
    if (this.node !== false || !this.key) return;
    const key = this.key, r = this.result;
    const parts = [];
    for (const [i, b] of r.bodies.entries()) {
      const { data } = await this.builder.call('export', { format: 'stl', part: i });
      await send(`build/parts/${i + 1}.stl`, new Blob([data]));
      parts.push({ name: b.name, color: b.color || null, file: `build/parts/${i + 1}.stl`, triangles: b.count, volume_mm3: b.volume });
    }
    for (const v of ['iso', 'front', 'top', 'right']) await send(`build/${v}.png`, await this.viewer.snapshot(v, 800, 600));
    const size = r.bounds ? r.bounds[1].map((v, i) => +(v - r.bounds[0][i]).toFixed(3)) : null;
    await send('build/status.json', new Blob([JSON.stringify({ ok: true, parameters: (this.parameters || []).map((p) => ({ ...p, now: this.now(p) })), log: r.log, warnings: r.warnings, size, bounds: r.bounds, parts, built: new Date().toISOString(), ms: r.ms, views: ['build/iso.png', 'build/front.png', 'build/top.png', 'build/right.png'], key })]));
  }

  // ------------------------------------------------------------ out of here
  async print() {
    if (!this.result || !this.result.bodies.length) { toast('There is no shape to print yet'); return; }
    if (this.dirty) await this.save();
    clearTimeout(this.reportTimer);
    await this.report().catch(() => {});
    printDialog({ project: this.ref, colors: [...new Set(this.result.bodies.filter((b) => b.vertices).map((b) => b.color || ''))] });
  }

  async export(format) {
    const mime = { stl: 'model/stl', '3mf': 'model/3mf', step: 'model/step', obj: 'model/obj' }[format];
    try {
      await saveAs(`${this.ref}.${format}`, mime, async () => {
        const r = await this.builder.call('export', { format, title: this.ref, bodies: null });
        return r.blob || new Blob([r.data], { type: mime });
      }, { pickFirst: true });
    } catch (e) { toast(e.message, 'error'); }
  }

  exportMenu(anchor) {
    menu(anchor, (this.kind === 'script' ? [['stl', 'STL (3D printing)…'], ['3mf', '3MF (with its colours)…']] : [['step', 'STEP (CAD, machining)…'], ['stl', 'STL (3D printing)…'], ['obj', 'OBJ…']])
      .map(([f, label]) => ({ label, icon: 'export', onclick: () => this.export(f) })));
  }

  more(anchor) {
    const v = (name, label) => ({ label, icon: 'view-iso', onclick: () => this.viewer.view(name) });
    menu(anchor, [
      { label: 'Fit in the view', icon: 'fit', onclick: () => this.viewer.fit() }, v('iso', 'From the corner'), v('front', 'Front'), v('top', 'Top'), v('right', 'Right'),
      '-',
      { label: 'Keep this version', icon: 'save', onclick: async () => { if (this.dirty) await this.save(); const r = await api.post(`${B}/versions`, { project: this.ref, note: 'kept by you' }); this.versions.set(r.versions); toast(r.version ? `Kept as version ${r.version.n}` : 'Nothing changed since the last version'); } },
      this.kind === 'features' ? { label: 'Open on the CAD page', icon: 'cube', onclick: () => { location.hash = '#/cad/' + encodeURIComponent(this.ref); } } : null,
      { label: 'Rename…', icon: 'rename', onclick: async () => { const t = await promptDialog('Rename', 'Name', this.ref); if (!t) return; try { if (this.dirty) await this.save(); const r = await api.post(`${B}/rename`, { project: this.ref, title: t }); this.ref = r.project; this.ctx.retitle(r.project, r.project); } catch (e) { toast(e.message, 'error'); } } },
    ]);
  }
}
