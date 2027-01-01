// 0.32.1: the rest of the picture editor — what its menus (imagemenus.js) run: layer masks, guides and the grid,
// snapping, perspective, warp, calligraphy, spiral, spray, measure and straighten, the vector eraser; path operations;
// effects, gradients, arrow heads, clips and masks of shapes; text on a path; the history of versions kept on the
// engine; and the commands Mona runs through the open editor (image_run). Mixed into ImageEditor.
import { api } from './api.js';
import { h, icon, button, toast, dialog, promptDialog } from './ui.js';
import { canvas, copyCanvas, clamp, hexRgb, colourRegion, maskCanvas, blur } from './imagetools.js';
import { boolean, division, strokeOutline, offset, polygonsToPath, simplifyD, reverseD, splitD, spiralD, calligraphyD, elementPath } from './imagepaths.js';
import { commands, palette, ALL_ADJUSTMENTS, ALL_FILTERS } from './imagemenus.js';

const SVGNS = 'http://www.w3.org/2000/svg';
const B = '/api/v1/images';
const uid = () => Math.random().toString(36).slice(2, 10);
const r2 = (v) => Math.round(v * 100) / 100;
const isDefs = (el) => el.tagName.toLowerCase() === 'defs';
const toBlob = (c) => new Promise((res, rej) => c.toBlob((b) => (b ? res(b) : rej(new Error('the picture could not be made'))), 'image/png'));

export const EXTRA_TOOLS = [
  ['perspective', 'Perspective (drag the four corners)', 'view-iso', 'transform', 'raster', 'Shift+P'],
  ['warp', 'Warp (push the pixels)', 'warp', 'retouch', 'raster', 'Shift+W'],
  ['measure', 'Measure (and straighten)', 'measure', 'transform', 'any', 'Shift+M'],
  ['calligraphy', 'Calligraphy pen', 'calligraphy', 'vector', 'vector', 'Ctrl+F6'],
  ['spiral', 'Spiral', 'spiral', 'vector', 'vector', 'F9'],
  ['spray', 'Spray (copies of the shape picked)', 'spray', 'vector', 'vector', 'A+Shift'],
  ['vector-eraser', 'Shape eraser (touch shapes to delete them)', 'eraser', 'vector', 'vector', 'Shift+E'],
];

export const extras = {
  // ================================================================ the commands
  commandList() {
    if (!this._commands) this._commands = commands(this, this.allTools());
    return this._commands;
  },

  // by hand (byHand: its dialog when it has parameters) or by Mona (params given)
  async runCommand(id, params = {}, byHand = false) {
    const c = this.commandList().find((x) => x.id === id);
    if (!c) throw new Error(`there is no command “${id}”`);
    if (c.when && !byHand && !c.when(this)) throw new Error(`“${c.label}” needs ${c.params || 'something picked first'} (a selection, shapes…)`);
    if (c.when && byHand && !c.when(this)) { toast(`“${c.label.replace(/…$/, '')}” needs a selection or shapes picked first`); return null; }
    this.byHand = byHand;
    try { return await c.run(params || {}); } finally { this.byHand = false; }
  },

  catalog() {
    return this.commandList().map((c) => ({ id: c.id, label: c.label.replace(/…$/, ''), menu: c.menu, params: c.params || '' }));
  },

  async sendCatalog() {
    try { await api.put(B + '/catalog', { commands: this.catalog() }); } catch {}
  },

  // Mona asked the editor to run a command (image_run): the first page that shows the picture does it
  async onCommand(e) {
    if (e.image !== this.id || this.gone) return;
    try { if (!(await api.post(`${B}/commands/${e.request}/claim`, { client: this.client })).ok) return; } catch { return; }
    let res = { ok: true };
    try {
      await this.flush();
      const p = { ...(e.params || {}) };
      if (p.layer !== undefined) {
        const la = this.layers.find((l) => l.id === p.layer || l.name === p.layer);
        if (!la) throw new Error(`there is no layer “${p.layer}”`);
        this.active = la.id; this.renderSide();
      }
      if (p.select) this.selectBy(p.select);
      if (p.shapes) {
        const ids = new Set([].concat(p.shapes).map(String));
        this.picked = this.allObjects().filter((el) => ids.has(el.dataset.id));
        if (!this.picked.length) throw new Error('none of these shapes is there');
      }
      const note = await this.runCommand(e.command, p, false);
      await this.flush();
      res = { ok: true, rev: this.rev, note: typeof note === 'string' ? note : '' };
      this.renderSide(); this.drawUi();
    } catch (err) { res = { ok: false, error: err.message || String(err) }; }
    try { await api.post(`${B}/commands/${e.request}/done`, res); } catch {}
  },

  allTools() { return this.TOOLS_ALL; },

  // ================================================================ adjustments and filters (by hand: live, by Mona: at once)
  async runSpec(kind, spec, p = {}) {
    const given = Object.keys(p).filter((k) => !['layer', 'select', 'shapes'].includes(k));
    if (this.byHand || (!given.length && spec[2].length && !this.o.headless)) {
      if (this.byHand) { this.panel = kind === 'adjust' ? 'adjust' : 'filters'; if (this.sideHidden) this.toggleSide(true); this.renderSide(); return this.liveEdit(kind, spec); }
    }
    const params = Object.fromEntries(spec[2].map((x) => [x[0], x[2] === 'colour' || x[2] === 'choice' ? x[3 + (x[2] === 'choice' ? 1 : 0)] : x[5]]));
    Object.assign(params, p);
    this.applySpec(kind, spec, params);
    if (kind === 'filter') this.lastSpec = { kind, spec, params };
    return '';
  },

  applySpec(kind, spec, params, scope = '') {
    const targets = scope === 'all' ? this.layers.filter((l) => l.kind === 'raster') : [this.target('raster')];
    this.step(spec[1], targets.map((l) => l.id), () => {
      for (const la of targets) {
        const base = copyCanvas(la.el);
        const src = base.getContext('2d').getImageData(0, 0, this.W, this.H);
        const out = kind === 'adjust' ? (spec[3](src.data, params, src), src) : (spec[3](src, params) || src);
        const tmp = canvas(this.W, this.H); tmp.getContext('2d').putImageData(out, 0, 0);
        this.throughSelection(la, base, (k) => { k.globalCompositeOperation = 'copy'; k.drawImage(tmp, 0, 0); k.globalCompositeOperation = 'source-over'; });
      }
    });
  },

  applyAdjust(key, params, scope) {
    const spec = ALL_ADJUSTMENTS.find((a) => a[0] === key);
    if (spec) this.applySpec('adjust', spec, params, scope);
  },

  repeatFilter() { if (this.lastSpec) this.applySpec(this.lastSpec.kind, this.lastSpec.spec, this.lastSpec.params); },

  specs(kind) { return kind === 'adjust' ? ALL_ADJUSTMENTS : ALL_FILTERS; },

  async histogramDialog() {
    const la = this.layer();
    const c = await this.composite({ sketch: false });
    const d = (la && la.kind === 'raster' ? la.el : c).getContext('2d').getImageData(0, 0, this.W, this.H).data;
    const hist = [new Uint32Array(256), new Uint32Array(256), new Uint32Array(256), new Uint32Array(256)];
    for (let i = 0; i < d.length; i += 4) { if (!d[i + 3]) continue; hist[0][d[i]] += 1; hist[1][d[i + 1]] += 1; hist[2][d[i + 2]] += 1; hist[3][Math.round(0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2])] += 1; }
    const cv = canvas(512, 200), k = cv.getContext('2d');
    const mx = Math.max(...hist.map((x) => Math.max(...x)));
    [['rgba(224,49,49,.5)', 0], ['rgba(47,158,68,.5)', 1], ['rgba(25,113,194,.5)', 2], ['rgba(40,40,40,.65)', 3]].forEach(([col, ch]) => {
      k.fillStyle = col; k.beginPath(); k.moveTo(0, 200);
      for (let v = 0; v < 256; v += 1) k.lineTo(v * 2, 200 - Math.sqrt(hist[ch][v] / mx) * 196);
      k.lineTo(512, 200); k.fill();
    });
    cv.className = 'ie-hist';
    let n = 0, sum = 0;
    for (let v = 0; v < 256; v += 1) { n += hist[3][v]; sum += v * hist[3][v]; }
    await dialog('Histogram', h('div', {}, cv, h('p', { class: 'muted small-text' }, `${la && la.kind === 'raster' ? 'Layer “' + la.name + '”' : 'The picture'} · ${n.toLocaleString()} pixels · mean value ${(sum / Math.max(1, n)).toFixed(1)}`)), [{ label: 'Close', kind: 'primary' }]);
  },

  // ================================================================ selections
  selectBy(p) {
    if (!p) return;
    const mode = p.mode || 'replace';
    if (p.polygon) this.selectPolygon(p.polygon, mode);
    else if (p.ellipse) this.selectShape([p.ellipse[0], p.ellipse[1]], [p.ellipse[2], p.ellipse[3]], 'ellipse', mode);
    else if (p.box) this.selectShape([p.box[0], p.box[1]], [p.box[2], p.box[3]], 'rect', mode);
    else if (p.colour_at) this.selectColour(p.colour_at, p.contiguous !== false, mode);
    else if (Array.isArray(p) && p.length === 4) this.selectShape([p[0], p[1]], [p[2], p[3]], 'rect', mode);
  },

  alphaToSelection() {
    const la = this.layer();
    if (!la || la.kind !== 'raster') { toast('Pick a pixel layer first'); return; }
    this.setSelection(copyCanvas(la.el), null);
  },

  maskToSelection() {
    const la = this.layer();
    if (!la || !la.mask) return;
    this.setSelection(this.maskAlpha(la), null);
  },

  selectSharpen() {
    if (!this.sel) return;
    const c = copyCanvas(this.sel.mask), k = c.getContext('2d'), d = k.getImageData(0, 0, this.W, this.H);
    for (let i = 3; i < d.data.length; i += 4) d.data[i] = d.data[i] > 127 ? 255 : 0;
    k.putImageData(d, 0, 0);
    this.setSelection(c, null);
  },

  grownMask(m, px) {
    const c = copyCanvas(m), k = c.getContext('2d'), d = k.getImageData(0, 0, this.W, this.H);
    blur(d, Math.abs(px) / 2);
    for (let i = 3; i < d.data.length; i += 4) d.data[i] = px > 0 ? (d.data[i] > 8 ? 255 : 0) : (d.data[i] > 247 ? 255 : 0);
    k.putImageData(d, 0, 0);
    return c;
  },

  selectBorder(px) {
    if (!this.sel) return;
    const outer = this.grownMask(this.sel.mask, px), inner = this.grownMask(this.sel.mask, -px), k = outer.getContext('2d');
    k.globalCompositeOperation = 'destination-out'; k.drawImage(inner, 0, 0);
    this.setSelection(outer, null);
  },

  selectRemoveHoles() {
    if (!this.sel) return;
    // what is outside, reached from the edges, stays outside; everything else is in
    const d = this.sel.mask.getContext('2d').getImageData(0, 0, this.W, this.H);
    const inv = new ImageData(this.W, this.H);
    for (let i = 0; i < d.data.length; i += 4) { const out = d.data[i + 3] < 128; inv.data[i] = inv.data[i + 1] = inv.data[i + 2] = out ? 255 : 0; inv.data[i + 3] = 255; }
    const reach = new Uint8Array(this.W * this.H);
    for (const [x, y] of [[0, 0], [this.W - 1, 0], [0, this.H - 1], [this.W - 1, this.H - 1]]) {
      if (inv.data[(y * this.W + x) * 4] === 255 && !reach[y * this.W + x]) { const m = colourRegion(inv, x, y, 10, true); for (let j = 0; j < m.length; j += 1) if (m[j]) reach[j] = 1; }
    }
    const out = new Uint8Array(this.W * this.H);
    for (let j = 0; j < out.length; j += 1) out[j] = reach[j] ? 0 : 255;
    this.setSelection(maskCanvas(out, this.W, this.H), null);
  },

  // the outline of the selection as a shape (traced on a coarse grid, then smoothed)
  selectionToPath() {
    if (!this.sel) return;
    const k = Math.max(1, Math.round(Math.max(this.W, this.H) / 700)), w = Math.ceil(this.W / k), hh = Math.ceil(this.H / k);
    const small = canvas(w, hh), sk = small.getContext('2d');
    sk.drawImage(this.sel.mask, 0, 0, w, hh);
    const d = sk.getImageData(0, 0, w, hh).data, inside = (x, y) => x >= 0 && y >= 0 && x < w && y < hh && d[(y * w + x) * 4 + 3] > 127;
    // the edges between inside and outside cells, joined into loops
    const edges = new Map(), key = (x, y) => x + ',' + y;
    const addE = (a, b) => { edges.set(key(...a), b); };
    for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) {
      if (!inside(x, y)) continue;
      if (!inside(x, y - 1)) addE([x, y], [x + 1, y]);
      if (!inside(x + 1, y)) addE([x + 1, y], [x + 1, y + 1]);
      if (!inside(x, y + 1)) addE([x + 1, y + 1], [x, y + 1]);
      if (!inside(x - 1, y)) addE([x, y + 1], [x, y]);
    }
    let path = '';
    while (edges.size) {
      const [start] = edges.keys();
      let cur = start.split(',').map(Number), pts = [];
      while (edges.has(key(...cur))) { pts.push(cur); const nx = edges.get(key(...cur)); edges.delete(key(...cur)); cur = nx; }
      if (pts.length > 2) path += 'M' + pts.map(([x, y]) => r2(x * k) + ' ' + r2(y * k)).join(' L') + ' Z ';
    }
    if (!path) return;
    const la = this.target('vector');
    const d2 = simplifyD(path.trim(), k * 0.8);
    this.step('Selection to a shape', [], () => { this.picked = this.addSvg(la, `<path d="${d2}" fill="none" stroke="${this.opt.stroke}" stroke-width="${this.opt.width}" fill-rule="evenodd"/>`); });
    this.setTool('objects');
  },

  strokeSelection(p = {}) {
    if (!this.sel) return;
    const la = this.target('raster'), width = +p.width || this.opt.size / 2 || 3, colour = p.colour || this.fg;
    this.step('Stroke the selection', [la.id], () => {
      const k = la.el.getContext('2d');
      if (this.sel.path) { k.save(); k.strokeStyle = colour; k.lineWidth = width; k.lineJoin = 'round'; k.stroke(this.sel.path); k.restore(); return; }
      const ring = copyCanvas(this.sel.mask), rk = ring.getContext('2d'), d = rk.getImageData(0, 0, this.W, this.H), out = new ImageData(this.W, this.H), [r, g, b] = hexRgb(colour), rr = Math.ceil(width / 2);
      const inside = (x, y) => x >= 0 && y >= 0 && x < this.W && y < this.H && d.data[(y * this.W + x) * 4 + 3] > 127;
      for (let y = 0; y < this.H; y += 1) for (let x = 0; x < this.W; x += 1) {
        const me = inside(x, y);
        if (me && inside(x - 1, y) && inside(x + 1, y) && inside(x, y - 1) && inside(x, y + 1)) continue;
        if (!me) continue;
        for (let dy = -rr; dy <= rr; dy += 1) for (let dx = -rr; dx <= rr; dx += 1) {
          if (dx * dx + dy * dy > rr * rr) continue;
          const xx = x + dx, yy = y + dy; if (xx < 0 || yy < 0 || xx >= this.W || yy >= this.H) continue;
          const o = (yy * this.W + xx) * 4; out.data[o] = r; out.data[o + 1] = g; out.data[o + 2] = b; out.data[o + 3] = 255;
        }
      }
      const tmp = canvas(this.W, this.H); tmp.getContext('2d').putImageData(out, 0, 0); k.drawImage(tmp, 0, 0);
    });
  },

  async copyMerged() {
    const c = await this.composite({ sketch: false }), k = c.getContext('2d');
    if (this.sel) { k.globalCompositeOperation = 'destination-in'; k.drawImage(this.sel.mask, 0, 0); }
    this.clip = c;
    toast('Copied (every layer)');
  },

  zoomToSelection() {
    const b = this.sel ? this.maskBounds(this.sel.mask) : this.bboxOf(this.picked);
    if (!b) return;
    const r = this.viewport.getBoundingClientRect(), pad = 40;
    this.z = clamp(Math.min((r.width - pad * 2) / Math.max(1, b[2] - b[0]), (r.height - pad * 2) / Math.max(1, b[3] - b[1])), 0.02, 64);
    this.ox = r.width / 2 - (b[0] + b[2]) / 2 * this.z; this.oy = r.height / 2 - (b[1] + b[3]) / 2 * this.z;
    this.applyView();
  },

  // ================================================================ view: grid, guides, snapping
  toggleView(key) {
    this.view = this.view || {};
    this.view[key] = !this.view[key];
    this.opt.view = this.view; this.storeOptions();
    this.drawUi();
  },

  async gridDialog(p = {}) {
    let size = +p.size;
    if (!size) {
      const v = await promptDialog('Grid spacing', 'Pixels', String((this.view && this.view.gridSize) || 50));
      size = +v;
    }
    if (!(size > 1)) return;
    this.view = { ...(this.view || {}), gridSize: size, grid: true };
    this.opt.view = this.view; this.storeOptions();
    this.drawUi();
  },

  async addGuide(dir, at) {
    if (at === undefined || at === null || at === '') {
      const v = await promptDialog(dir === 'h' ? 'New horizontal guide' : 'New vertical guide', 'Position in pixels (or a percentage, e.g. 50%)', '50%');
      if (v === null || v === undefined || v === '') return;
      at = /%$/.test(String(v)) ? parseFloat(v) / 100 * (dir === 'h' ? this.H : this.W) : +v;
    }
    this.guides = [...(this.guides || []), { dir, at: +at }];
    this.saveGuides();
    this.drawUi();
  },

  clearGuides() { this.guides = []; this.saveGuides(); this.drawUi(); },
  saveGuides() { try { localStorage.setItem('mona-image-guides:' + this.id, JSON.stringify(this.guides || [])); } catch {} },
  loadGuides() { try { this.guides = JSON.parse(localStorage.getItem('mona-image-guides:' + this.id) || '[]'); } catch { this.guides = []; } },

  snapPoint(p) {
    const v = this.view || {};
    let [x, y] = p;
    const tol = 8 / this.z;
    if (v.snapGrid && v.gridSize) { const g = v.gridSize; const sx = Math.round(x / g) * g, sy = Math.round(y / g) * g; if (Math.abs(sx - x) < tol * 1.5) x = sx; if (Math.abs(sy - y) < tol * 1.5) y = sy; }
    if (v.snapGuides !== false && this.guides && this.guides.length) for (const g of this.guides) { if (g.dir === 'v' && Math.abs(x - g.at) < tol) x = g.at; if (g.dir === 'h' && Math.abs(y - g.at) < tol) y = g.at; }
    return [x, y];
  },

  overlayExtras(k) {
    let s = '';
    const v = this.view || {};
    if (v.grid) {
      const g = v.gridSize || 50;
      if (g * this.z >= 4) {
        let d = '';
        for (let x = g; x < this.W; x += g) d += `M${x} 0V${this.H}`;
        for (let y = g; y < this.H; y += g) d += `M0 ${y}H${this.W}`;
        s += `<path d="${d}" stroke="rgba(43,127,255,.35)" stroke-width="${k}" fill="none"/>`;
      }
    }
    for (const g of this.guides || []) s += g.dir === 'h' ? `<line x1="0" x2="${this.W}" y1="${g.at}" y2="${g.at}" stroke="#00b8d9" stroke-width="${k}" stroke-dasharray="${6 * k} ${3 * k}"/>`
      : `<line y1="0" y2="${this.H}" x1="${g.at}" x2="${g.at}" stroke="#00b8d9" stroke-width="${k}" stroke-dasharray="${6 * k} ${3 * k}"/>`;
    const a = this.act;
    if (a && a.kind === 'measure') {
      const [x0, y0] = a.a, [x1, y1] = a.b;
      s += `<line x1="${x0}" y1="${y0}" x2="${x1}" y2="${y1}" stroke="#ff8f00" stroke-width="${1.5 * k}"/><circle cx="${x0}" cy="${y0}" r="${4 * k}" fill="#ff8f00"/><circle cx="${x1}" cy="${y1}" r="${4 * k}" fill="#ff8f00"/>`;
    } else if (this.measured) {
      const [x0, y0, x1, y1] = this.measured;
      s += `<line x1="${x0}" y1="${y0}" x2="${x1}" y2="${y1}" stroke="#ff8f00" stroke-width="${1.5 * k}" stroke-dasharray="${5 * k} ${3 * k}"/>`;
    }
    if (a && a.kind === 'spiral') s += `<path d="${spiralD(a.a[0], a.a[1], Math.hypot(a.b[0] - a.a[0], a.b[1] - a.a[1]), this.opt.turns || 3)}" fill="none" stroke="${this.opt.stroke}" stroke-width="${this.opt.width}"/>`;
    if (a && a.kind === 'calligraphy' && a.pts.length > 1) s += `<path d="${calligraphyD(a.pts, this.opt.nib || 16, this.opt.nibAngle ?? 30, this.opt.thinning ?? 0.4)}" fill="${this.opt.strokeOn ? this.opt.stroke : this.fg}"/>`;
    if (this.tool === 'perspective' && this.persp) {
      const q = this.persp.q;
      s += `<polygon points="${q.map((p) => p.join(',')).join(' ')}" fill="none" stroke="#2b7fff" stroke-width="${1.5 * k}"/>`;
      q.forEach((p, i) => { s += `<rect data-corner="${i}" class="ie-handle" x="${p[0] - 6 * k}" y="${p[1] - 6 * k}" width="${12 * k}" height="${12 * k}" fill="#fff" stroke="#2b7fff" stroke-width="${1.5 * k}"/>`; });
    }
    if ((this.tool === 'warp' || this.tool === 'spray' || this.tool === 'vector-eraser') && this.hover && !this.pointers.size) {
      const rr = (this.tool === 'warp' ? this.opt.size : this.tool === 'spray' ? (this.opt.sprayRadius || 60) : 8 / this.z * this.z) / (this.tool === 'vector-eraser' ? this.z : 2);
      s += `<circle cx="${this.hover[0]}" cy="${this.hover[1]}" r="${rr}" fill="none" stroke="#111" stroke-width="${k}" stroke-dasharray="${3 * k} ${3 * k}"/>`;
    }
    return s;
  },

  // ================================================================ the new tools
  extBegin(p, e) {
    const t = this.tool;
    if (t === 'measure') { this.act = { kind: 'measure', a: p, b: p }; return true; }
    if (t === 'spiral') { this.target('vector'); this.act = { kind: 'spiral', a: this.snapPoint(p), b: p }; return true; }
    if (t === 'calligraphy') { const la = this.target('vector'); this.act = { kind: 'calligraphy', layer: la, pts: [[p[0], p[1], e.pointerType === 'pen' ? (e.pressure || 0.5) : 1]] }; return true; }
    if (t === 'vector-eraser') { this.act = { kind: 'vector-eraser', before: this.snap([]), gone: 0 }; this.eraseAt(e); return true; }
    if (t === 'spray') {
      const la = this.target('vector');
      this.act = { kind: 'spray', layer: la, before: this.snap([]), last: p, made: 0 };
      this.sprayAt(p); return true;
    }
    if (t === 'warp') {
      const la = this.target('raster');
      this.act = { kind: 'warp', layer: la, last: p, before: this.snap([la.id]) };
      this.busyStroke = true; return true;
    }
    if (t === 'perspective') {
      const hd = e.target && e.target.dataset && e.target.dataset.corner;
      if (!this.persp) this.startPerspective();
      if (hd !== undefined) { this.act = { kind: 'persp', i: +hd }; return true; }
      return true;
    }
    return false;
  },

  extDrag(p, e) {
    const a = this.act;
    if (!a) return false;
    if (a.kind === 'measure') { a.b = e.shiftKey ? this.level(a.a, p) : p; this.measureInfo(a.a, a.b); this.drawUi(); return true; }
    if (a.kind === 'spiral') { a.b = p; this.drawUi(); return true; }
    if (a.kind === 'calligraphy') { const l = a.pts[a.pts.length - 1]; if (Math.hypot(l[0] - p[0], l[1] - p[1]) * this.z > 1.5) a.pts.push([p[0], p[1], e.pointerType === 'pen' ? (e.pressure || 0.5) : 1]); this.drawUi(); return true; }
    if (a.kind === 'vector-eraser') { this.eraseAt(e); return true; }
    if (a.kind === 'spray') { if (Math.hypot(p[0] - a.last[0], p[1] - a.last[1]) * this.z > 14) { a.last = p; this.sprayAt(p); } return true; }
    if (a.kind === 'warp') { this.warpDab(a.last, p); a.last = p; return true; }
    if (a.kind === 'persp') { this.persp.q[a.i] = p; this.previewPerspective(); this.drawUi(); return true; }
    return false;
  },

  extFinish(p, e) {
    const a = this.act;
    if (!a || !['measure', 'spiral', 'calligraphy', 'vector-eraser', 'spray', 'warp', 'persp'].includes(a.kind)) return false;
    this.act = null;
    if (a.kind === 'measure') { this.measured = [...a.a, ...a.b]; this.measureInfo(a.a, a.b); this.renderOpts(); this.drawUi(); return true; }
    if (a.kind === 'spiral') {
      const r = Math.hypot(a.b[0] - a.a[0], a.b[1] - a.a[1]);
      if (r * this.z > 4) { const la = this.target('vector'); this.step('Spiral', [], () => { this.picked = this.addSvg(la, `<path d="${spiralD(a.a[0], a.a[1], r, this.opt.turns || 3)}" ${this.styleAttrs({ ...this.style(), fill: 'none' })}/>`); }); }
      this.drawUi(); return true;
    }
    if (a.kind === 'calligraphy') {
      if (a.pts.length > 1) this.step('Calligraphy', [], () => { this.picked = this.addSvg(a.layer, `<path d="${calligraphyD(a.pts, this.opt.nib || 16, this.opt.nibAngle ?? 30, this.opt.thinning ?? 0.4)}" fill="${this.opt.strokeOn ? this.opt.stroke : this.fg}" stroke="none"/>`); });
      this.drawUi(); return true;
    }
    if (a.kind === 'vector-eraser' || a.kind === 'spray') { if (a.gone || a.made) this.pushHistory(a.kind === 'spray' ? 'Spray' : 'Erase shapes', a.before, this.snap([])); this.drawUi(); return true; }
    if (a.kind === 'warp') { this.busyStroke = false; this.pushHistory('Warp', a.before, this.snap([a.layer.id])); return true; }
    if (a.kind === 'persp') { this.drawUi(); return true; }
    return false;
  },

  level(a, p) { const dx = p[0] - a[0], dy = p[1] - a[1]; return Math.abs(dx) > Math.abs(dy) ? [p[0], a[1]] : [a[0], p[1]]; },

  measureInfo(a, b) {
    const dx = b[0] - a[0], dy = b[1] - a[1], len = Math.hypot(dx, dy), ang = Math.atan2(-dy, dx) * 180 / Math.PI;
    this.measureText = `${len.toFixed(1)} px · ${ang.toFixed(1)}° · Δx ${dx.toFixed(0)} · Δy ${dy.toFixed(0)}`;
    const t = this.optsEl && this.optsEl.querySelector('.ie-measure');
    if (t) t.textContent = this.measureText;
  },

  straighten() {
    if (!this.measured) return;
    const [x0, y0, x1, y1] = this.measured;
    let ang = Math.atan2(y1 - y0, x1 - x0) * 180 / Math.PI;
    if (Math.abs(ang) > 45 && Math.abs(ang) < 135) ang = ang > 0 ? ang - 90 : ang + 90;            // a vertical line
    else if (Math.abs(ang) >= 135) ang = ang > 0 ? ang - 180 : ang + 180;
    this.measured = null;
    this.rotateFree(-ang);
  },

  eraseAt(e) {
    const el = this.objectAt(e);
    if (!el) return;
    el.remove();
    this.picked = this.picked.filter((x) => x !== el);
    if (this.act) this.act.gone += 1;
    this.drawUi();
  },

  sprayAt(p) {
    const a = this.act, la = a.layer, r = this.opt.sprayRadius || 60;
    const src = this.picked[0];
    const n = Math.max(1, Math.round(this.opt.sprayCount || 3));
    for (let i = 0; i < n; i += 1) {
      const ang = Math.random() * Math.PI * 2, d = Math.sqrt(Math.random()) * r, x = p[0] + d * Math.cos(ang), y = p[1] + d * Math.sin(ang);
      const scale = 1 + ((this.opt.sprayScale ?? 30) / 100) * (Math.random() * 2 - 1), rot = (this.opt.sprayRotate ?? 30) * (Math.random() * 2 - 1);
      let el;
      if (src) {
        el = src.cloneNode(true); el.dataset.id = uid();
        const b = this.bboxOf([src]) || [0, 0, 0, 0], cx = (b[0] + b[2]) / 2, cy = (b[1] + b[3]) / 2;
        this.transformEl(el, new DOMMatrix().translate(x, y).rotate(rot).scale(scale).translate(-cx, -cy));
      } else {
        const g = document.createElementNS(SVGNS, 'g');
        g.innerHTML = `<circle cx="${r2(x)}" cy="${r2(y)}" r="${r2(Math.max(1, this.opt.width) * scale)}" fill="${this.opt.strokeOn ? this.opt.stroke : this.fg}"/>`;
        el = g.firstElementChild; el.dataset.id = uid();
      }
      la.el.append(el);
      a.made += 1;
    }
    this.drawUi();
  },

  // the pixels under the brush pushed the way the pointer goes
  warpDab(from, to) {
    const la = this.act.layer, k = la.el.getContext('2d'), r = this.opt.size;
    const dx = to[0] - from[0], dy = to[1] - from[1];
    if (!dx && !dy) return;
    const x0 = Math.max(0, Math.floor(to[0] - r)), y0 = Math.max(0, Math.floor(to[1] - r)), x1 = Math.min(this.W, Math.ceil(to[0] + r)), y1 = Math.min(this.H, Math.ceil(to[1] + r));
    const w = x1 - x0, hh = y1 - y0;
    if (w < 1 || hh < 1) return;
    const sx0 = Math.max(0, x0 - Math.ceil(Math.abs(dx)) - 1), sy0 = Math.max(0, y0 - Math.ceil(Math.abs(dy)) - 1);
    const sx1 = Math.min(this.W, x1 + Math.ceil(Math.abs(dx)) + 1), sy1 = Math.min(this.H, y1 + Math.ceil(Math.abs(dy)) + 1), sw = sx1 - sx0;
    const src = k.getImageData(sx0, sy0, sw, sy1 - sy0).data, out = k.getImageData(x0, y0, w, hh), d = out.data, strength = this.opt.strength ?? 0.5;
    for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) {
      const px = x0 + x, py = y0 + y, dist = Math.hypot(px - to[0], py - to[1]);
      if (dist >= r) continue;
      const f = Math.pow(1 - dist / r, 2) * strength * 1.6;
      const qx = clamp(px - dx * f - sx0, 0, sw - 1), qy = clamp(py - dy * f - sy0, 0, sy1 - sy0 - 1);
      const ix = Math.floor(qx), iy = Math.floor(qy), ax = qx - ix, ay = qy - iy, ix1 = Math.min(sw - 1, ix + 1), iy1 = Math.min(sy1 - sy0 - 1, iy + 1);
      const o = (y * w + x) * 4;
      for (let c = 0; c < 4; c += 1) d[o + c] = (src[(iy * sw + ix) * 4 + c] * (1 - ax) + src[(iy * sw + ix1) * 4 + c] * ax) * (1 - ay) + (src[(iy1 * sw + ix) * 4 + c] * (1 - ax) + src[(iy1 * sw + ix1) * 4 + c] * ax) * ay;
    }
    k.putImageData(out, x0, y0);
  },

  // ---- perspective: four corners; the layer (or the selection) drawn through them, triangle by triangle
  startPerspective() {
    const la = this.target('raster');
    if (!la) return;
    const b = (this.sel && this.maskBounds(this.sel.mask)) || this.maskBounds(la.el) || [0, 0, this.W, this.H];
    const piece = copyCanvas(la.el), pk = piece.getContext('2d');
    if (this.sel) { pk.globalCompositeOperation = 'destination-in'; pk.drawImage(this.sel.mask, 0, 0); }
    const rest = copyCanvas(la.el), rk = rest.getContext('2d');
    if (this.sel) { rk.globalCompositeOperation = 'destination-out'; rk.drawImage(this.sel.mask, 0, 0); } else rk.clearRect(0, 0, this.W, this.H);
    this.persp = { layer: la, box: b, q: [[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]], piece, rest, before: this.snap([la.id]) };
    this.renderOpts(); this.drawUi();
  },

  drawPerspective(k, piece, box, q, n = 16) {
    const [x0, y0, x1, y1] = box, w = x1 - x0, hh = y1 - y0;
    const at = (u, v) => {   // bilinear between the four corners
      const top = [q[0][0] + (q[1][0] - q[0][0]) * u, q[0][1] + (q[1][1] - q[0][1]) * u], bot = [q[3][0] + (q[2][0] - q[3][0]) * u, q[3][1] + (q[2][1] - q[3][1]) * u];
      return [top[0] + (bot[0] - top[0]) * v, top[1] + (bot[1] - top[1]) * v];
    };
    const tri = (s0, s1, s2, d0, d1, d2) => {
      k.save();
      k.beginPath(); k.moveTo(...d0); k.lineTo(...d1); k.lineTo(...d2); k.closePath();
      // a little larger, so the seams do not show
      k.lineWidth = 1; k.clip();
      const den = (s0[0] * (s2[1] - s1[1]) - s1[0] * s2[1] + s2[0] * s1[1] + (s1[0] - s2[0]) * s0[1]);
      if (!den) { k.restore(); return; }
      const a = -(s0[1] * (d2[0] - d1[0]) - s1[1] * d2[0] + s2[1] * d1[0] + (s1[1] - s2[1]) * d0[0]) / den;
      const b = (s1[1] * d2[1] + s0[1] * (d1[1] - d2[1]) - s2[1] * d1[1] + (s2[1] - s1[1]) * d0[1]) / den;
      const c = (s0[0] * (d2[0] - d1[0]) - s1[0] * d2[0] + s2[0] * d1[0] + (s1[0] - s2[0]) * d0[0]) / den;
      const d = -(s1[0] * d2[1] + s0[0] * (d1[1] - d2[1]) - s2[0] * d1[1] + (s2[0] - s1[0]) * d0[1]) / den;
      const e = (s0[0] * (s2[1] * d1[0] - s1[1] * d2[0]) + s0[1] * (s1[0] * d2[0] - s2[0] * d1[0]) + (s2[0] * s1[1] - s1[0] * s2[1]) * d0[0]) / den;
      const f = (s0[0] * (s2[1] * d1[1] - s1[1] * d2[1]) + s0[1] * (s1[0] * d2[1] - s2[0] * d1[1]) + (s2[0] * s1[1] - s1[0] * s2[1]) * d0[1]) / den;
      k.setTransform(a, b, c, d, e, f);
      k.drawImage(piece, 0, 0);
      k.restore();
    };
    for (let j = 0; j < n; j += 1) for (let i = 0; i < n; i += 1) {
      const u0 = i / n, u1 = (i + 1) / n, v0 = j / n, v1 = (j + 1) / n;
      const s00 = [x0 + w * u0, y0 + hh * v0], s10 = [x0 + w * u1, y0 + hh * v0], s01 = [x0 + w * u0, y0 + hh * v1], s11 = [x0 + w * u1, y0 + hh * v1];
      const d00 = at(u0, v0), d10 = at(u1, v0), d01 = at(u0, v1), d11 = at(u1, v1);
      const grow = (pts) => { const cx = (pts[0][0] + pts[1][0] + pts[2][0]) / 3, cy = (pts[0][1] + pts[1][1] + pts[2][1]) / 3; return pts.map(([x, y]) => [x + (x - cx) * 0.02, y + (y - cy) * 0.02]); };
      const [a0, a1, a2] = grow([d00, d10, d11]); tri(s00, s10, s11, a0, a1, a2);
      const [b0, b1, b2] = grow([d00, d11, d01]); tri(s00, s11, s01, b0, b1, b2);
    }
  },

  previewPerspective() {
    const P = this.persp, k = P.layer.el.getContext('2d');
    k.setTransform(1, 0, 0, 1, 0, 0); k.globalCompositeOperation = 'copy'; k.drawImage(P.rest, 0, 0); k.globalCompositeOperation = 'source-over';
    this.drawPerspective(k, P.piece, P.box, P.q, 8);
  },

  applyPerspective() {
    const P = this.persp;
    if (!P) return;
    const k = P.layer.el.getContext('2d');
    k.setTransform(1, 0, 0, 1, 0, 0); k.globalCompositeOperation = 'copy'; k.drawImage(P.rest, 0, 0); k.globalCompositeOperation = 'source-over';
    this.drawPerspective(k, P.piece, P.box, P.q, 24);
    this.persp = null; this.sel = null; this.outline = null;
    this.pushHistory('Perspective', P.before, this.snap([P.layer.id]));
    this.renderOpts(); this.drawUi(); this.drawAnts();
  },

  cancelPerspective() {
    const P = this.persp;
    if (!P) return;
    this.restore(P.before);
    this.persp = null; this.renderOpts(); this.drawUi();
  },

  // ================================================================ the picture and its layers
  rotateFree(angle) {
    if (angle === undefined || angle === null || angle === '') {
      return promptDialog('Rotate the picture', 'Degrees, clockwise', '1.5').then((v) => { if (v !== null && v !== '' && +v) this.rotateFree(+v); });
    }
    const a = +angle * Math.PI / 180, W = this.W, H = this.H;
    const nw = Math.round(Math.abs(W * Math.cos(a)) + Math.abs(H * Math.sin(a))), nh = Math.round(Math.abs(W * Math.sin(a)) + Math.abs(H * Math.cos(a)));
    const m = new DOMMatrix().translate(nw / 2, nh / 2).rotate(+angle).translate(-W / 2, -H / 2);
    this.transformAll('Rotate', nw, nh, (k, src) => { k.setTransform(m); k.imageSmoothingQuality = 'high'; k.drawImage(src, 0, 0); }, m);
    return '';
  },

  trimColour() {
    const la = this.layers.find((l) => l.kind === 'raster' && l.visible);
    if (!la) return;
    const d = la.el.getContext('2d').getImageData(0, 0, this.W, this.H).data, ref = [d[0], d[1], d[2], d[3]];
    const same = (i) => Math.abs(d[i] - ref[0]) + Math.abs(d[i + 1] - ref[1]) + Math.abs(d[i + 2] - ref[2]) + Math.abs(d[i + 3] - ref[3]) < 24;
    let x0 = this.W, y0 = this.H, x1 = -1, y1 = -1;
    for (let y = 0; y < this.H; y += 1) for (let x = 0; x < this.W; x += 1) if (!same((y * this.W + x) * 4)) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
    if (x1 >= 0) this.crop([x0, y0, x1 + 1, y1 + 1]);
  },

  async resolutionDialog(p = {}) {
    let dpi = +p.dpi;
    if (!dpi) {
      const v = await promptDialog('Print size and resolution', `Pixels per inch (now ${this.info.dpi || 'not set'}; at 300 ppi this picture is ${(this.W / 300 * 2.54).toFixed(1)} × ${(this.H / 300 * 2.54).toFixed(1)} cm)`, String(this.info.dpi || 300));
      dpi = +v;
    }
    if (!(dpi > 0)) return '';
    this.info.dpi = Math.round(dpi);
    this.dpiChanged = true;
    this.changed([]);
    return `${this.info.dpi} ppi: ${(this.W / dpi * 2.54).toFixed(2)} × ${(this.H / dpi * 2.54).toFixed(2)} cm`;
  },

  async propertiesDialog() {
    const i = this.info;
    const rows = [['File', i.file || '—'], ['Format', String(i.format || '').toUpperCase()], ['Size', `${this.W} × ${this.H} px`], ['Resolution', i.dpi ? `${i.dpi} ppi (${(this.W / i.dpi * 2.54).toFixed(1)} × ${(this.H / i.dpi * 2.54).toFixed(1)} cm)` : 'not set'],
      ['Layers', String(this.layers.length)], ['Shapes', String(this.allObjects().length)], ['Version', String(i.rev)]];
    await dialog('Properties', h('dl', { class: 'ie-props' }, rows.flatMap(([k, v]) => [h('dt', {}, k), h('dd', {}, v)])), [{ label: 'Close', kind: 'primary' }]);
  },

  async duplicatePicture() {
    const c = await this.composite({ sketch: false });
    try {
      const doc = await api.request('POST', `${B}/upload?name=${encodeURIComponent((this.info.title || 'picture').replace(/\.[^.]+$/, '') + ' copy.png')}`, await toBlob(c));
      const { openImageEditor } = await import('./imageedit.js');
      toast('A copy was made: it opens now');
      setTimeout(() => openImageEditor({ doc }), 50);
    } catch (e) { toast(e.message, 'error'); }
  },

  exportAs(ext) {
    const type = { png: 'image/png', jpg: 'image/jpeg', webp: 'image/webp', svg: 'image/svg+xml' }[ext];
    return this.exportFile(type, ext);
  },

  mergeVisible() {
    const vis = this.layers.filter((l) => l.visible && l.kind !== 'sketch');
    if (vis.length < 2) return;
    this.composite({ sketch: false }).then((c) => {
      const before = this.snapAll();
      const la = { id: uid().slice(0, 8), name: 'Merged', kind: 'raster', visible: true, opacity: 1, blend: 'normal', locked: false, el: c };
      const at = Math.min(...vis.map((l) => this.layers.indexOf(l)));
      this.layers = this.layers.filter((l) => !vis.includes(l));
      this.layers.splice(at, 0, la);
      this.active = la.id;
      this.layout();
      this.pushHistory('Merge the visible layers', before, this.snap([la.id]));
      this.renderSide();
    });
  },

  newLayer(kind, p = {}) {
    const before = this.snap([]);
    const la = this.addLayer(kind, p.name, { fill: p.fill || null });
    this.pushHistory('New layer', before, this.snap([la.id]));
    this.renderSide();
    return `layer “${la.name}” (id ${la.id})`;
  },

  layerFromVisible() {
    this.composite({ sketch: false }).then((c) => {
      this.step('New from what is visible', [], () => { const la = this.addLayer('raster', 'Visible'); la.el.getContext('2d').drawImage(c, 0, 0); this.dirtyPx.add(la.id); });
      this.renderSide();
    });
  },

  async pickPictureLayer() {
    const { pickFiles } = await import('./latex.js');
    const [f] = await pickFiles('image/*');
    if (f) this.pasteImage(f);
  },

  toggleLock(la) { if (!la) return; this.step(la.locked ? 'Unlock' : 'Lock', [], () => { la.locked = !la.locked; }); this.pointerFor(); this.renderSide(); },
  toggleVisible(la) { if (!la) return; this.step(la.visible ? 'Hide a layer' : 'Show a layer', [], () => { la.visible = !la.visible; this.styleLayer(la); }); this.renderSide(); },
  async renameLayer(la, name) {
    if (!la) return;
    if (!name) name = await promptDialog('Rename the layer', 'Name', la.name);
    if (name) { this.step('Rename', [], () => { la.name = String(name).slice(0, 60); }); this.renderSide(); }
  },
  async layerOpacity(v) {
    const la = this.layer();
    if (!la) return;
    if (v === undefined) { const s = await promptDialog('Opacity of the layer', 'Percent', String(Math.round(la.opacity * 100))); if (s === null || s === '') return; v = +s / 100; }
    this.step('Opacity', [], () => { la.opacity = clamp(+v > 1 ? +v / 100 : +v, 0, 1); this.styleLayer(la); });
    this.renderSide();
  },
  layerBlend(mode) {
    const la = this.layer();
    if (!la) return;
    if (!mode) { this.panel = 'layers'; this.renderSide(); return; }
    this.step('Blend mode', [], () => { la.blend = mode; this.styleLayer(la); });
    this.renderSide();
  },

  stack(where) {
    const la = this.layer();
    if (!la) return;
    this.step('Layer order', [], () => {
      if (where === 'reverse') { const sk = this.layers.filter((l) => l.kind === 'sketch'); this.layers = [...this.layers.filter((l) => l.kind !== 'sketch').reverse(), ...sk]; }
      else {
        const i = this.layers.indexOf(la);
        this.layers.splice(i, 1);
        const j = where === 'top' ? this.layers.length : where === 'bottom' ? 0 : where === 'up' ? Math.min(this.layers.length, i + 1) : Math.max(0, i - 1);
        this.layers.splice(j, 0, la);
      }
      this.layout();
    });
    this.renderSide();
  },

  offsetLayer(p = {}) {
    const la = this.target('raster');
    let dx = +p.dx, dy = +p.dy;
    const go = (x, y) => {
      dx = Math.round(x) || 0; dy = Math.round(y) || 0;
      this.step('Offset', [la.id], () => {
        const src = copyCanvas(la.el), k = la.el.getContext('2d');
        k.clearRect(0, 0, this.W, this.H);
        for (const ox of [-this.W, 0, this.W]) for (const oy of [-this.H, 0, this.H]) k.drawImage(src, ((dx % this.W) + ox), ((dy % this.H) + oy));
      });
    };
    if (Number.isFinite(dx) && Number.isFinite(dy) && (p.dx !== undefined || p.dy !== undefined)) { go(dx || 0, dy || 0); return; }
    promptDialog('Offset the layer (it wraps around)', 'x, y in pixels (e.g. “50%, 0” for half the width)', `${Math.round(this.W / 2)}, ${Math.round(this.H / 2)}`).then((v) => {
      if (!v) return;
      const [a, b] = String(v).split(',').map((s, i) => (/%/.test(s) ? parseFloat(s) / 100 * (i ? this.H : this.W) : +s));
      go(a, b || 0);
    });
  },

  cropLayerToSelection() {
    const la = this.target('raster');
    if (!this.sel) return;
    this.step('Crop the layer', [la.id], () => { const k = la.el.getContext('2d'); k.globalCompositeOperation = 'destination-in'; k.drawImage(this.sel.mask, 0, 0); k.globalCompositeOperation = 'source-over'; });
  },

  // ================================================================ layer masks (white shows, black hides)
  maskAlpha(la) {
    const c = canvas(this.W, this.H), k = c.getContext('2d');
    const d = la.mask.getContext('2d').getImageData(0, 0, this.W, this.H), out = k.createImageData(this.W, this.H);
    for (let i = 0; i < d.data.length; i += 4) out.data[i + 3] = d.data[i];
    k.putImageData(out, 0, 0);
    return c;
  },

  async refreshMask(la) {
    if (!la.el) return;
    if (!la.mask) { la.el.style.webkitMaskImage = la.el.style.maskImage = ''; if (la.maskUrl) URL.revokeObjectURL(la.maskUrl); la.maskUrl = ''; return; }
    const url = URL.createObjectURL(await toBlob(this.maskAlpha(la)));
    if (la.maskUrl) setTimeout(((u) => () => URL.revokeObjectURL(u))(la.maskUrl), 500);
    la.maskUrl = url;
    for (const k of ['maskImage', 'webkitMaskImage']) la.el.style[k] = `url(${url})`;
    for (const k of ['maskSize', 'webkitMaskSize']) la.el.style[k] = '100% 100%';
    for (const k of ['maskRepeat', 'webkitMaskRepeat']) la.el.style[k] = 'no-repeat';
  },

  addMask(kind) {
    const la = this.layer();
    if (!la || la.kind !== 'raster') { toast('A mask goes on a pixel layer'); return; }
    const m = canvas(this.W, this.H), k = m.getContext('2d');
    k.fillStyle = kind === 'black' ? '#000' : '#fff'; k.fillRect(0, 0, this.W, this.H);
    if (kind === 'selection' && this.sel) { k.fillStyle = '#000'; k.fillRect(0, 0, this.W, this.H); const t = copyCanvas(this.sel.mask), tk = t.getContext('2d'); tk.globalCompositeOperation = 'source-in'; tk.fillStyle = '#fff'; tk.fillRect(0, 0, this.W, this.H); k.drawImage(t, 0, 0); }
    if (kind === 'alpha') {
      const d = la.el.getContext('2d').getImageData(0, 0, this.W, this.H), out = k.getImageData(0, 0, this.W, this.H);
      for (let i = 0; i < d.data.length; i += 4) { out.data[i] = out.data[i + 1] = out.data[i + 2] = d.data[i + 3]; out.data[i + 3] = 255; }
      k.putImageData(out, 0, 0);
      const lk = la.el.getContext('2d'), ld = lk.getImageData(0, 0, this.W, this.H);
      for (let i = 3; i < ld.data.length; i += 4) ld.data[i] = 255;
      lk.putImageData(ld, 0, 0);
    }
    this.step('Add a mask', kind === 'alpha' ? [la.id] : [], () => { la.mask = m; });
    this.dirtyPx.add('mask:' + la.id);
    this.maskEdit = true;
    this.refreshMask(la);
    this.renderSide(); this.renderOpts();
  },

  toggleMaskEdit() { this.maskEdit = !this.maskEdit; this.renderSide(); this.renderOpts(); toast(this.maskEdit ? 'Painting on the mask: black hides, white shows' : 'Painting on the layer'); },

  invertMask() {
    const la = this.layer();
    if (!la || !la.mask) return;
    this.step('Invert the mask', ['mask:' + la.id], () => { const k = la.mask.getContext('2d'); k.globalCompositeOperation = 'difference'; k.fillStyle = '#fff'; k.fillRect(0, 0, this.W, this.H); k.globalCompositeOperation = 'source-over'; });
    this.refreshMask(la);
  },

  applyMask() {
    const la = this.layer();
    if (!la || !la.mask) return;
    const a = this.maskAlpha(la);
    this.step('Apply the mask', [la.id, 'mask:' + la.id], () => { const k = la.el.getContext('2d'); k.globalCompositeOperation = 'destination-in'; k.drawImage(a, 0, 0); k.globalCompositeOperation = 'source-over'; la.mask = null; });
    this.maskEdit = false;
    this.refreshMask(la); this.renderSide(); this.renderOpts();
  },

  deleteMask() {
    const la = this.layer();
    if (!la || !la.mask) return;
    this.step('Delete the mask', ['mask:' + la.id], () => { la.mask = null; });
    this.maskEdit = false;
    this.refreshMask(la); this.renderSide(); this.renderOpts();
  },

  // ================================================================ shapes
  objs(la) { return [...la.el.children].filter((c) => !isDefs(c)); },
  allObjects() { return this.layers.filter((l) => l.kind !== 'raster').flatMap((l) => this.objs(l)); },

  pickAll() {
    const la = this.layer();
    if (!la || la.kind === 'raster') { this.picked = this.allObjects(); } else this.picked = this.objs(la);
    this.setTool('objects');
  },

  defsOf(la) {
    let d = [...la.el.children].find(isDefs);
    if (!d) { d = document.createElementNS(SVGNS, 'defs'); la.el.prepend(d); }
    return d;
  },

  transformShapes(p = {}) {
    if (!this.picked.length) return;
    const bb = this.bboxOf(this.picked) || [0, 0, 0, 0], cx = (bb[0] + bb[2]) / 2, cy = (bb[1] + bb[3]) / 2;
    const sx = +(p.scaleX ?? p.scale ?? 1), sy = +(p.scaleY ?? p.scale ?? 1);
    let m = new DOMMatrix().translate(+(p.dx || 0), +(p.dy || 0)).translate(cx, cy).rotate(+(p.angle || 0)).scale(sx > 10 ? sx / 100 : sx, sy > 10 ? sy / 100 : sy);
    if (p.skewX) m = m.skewX(+p.skewX);
    if (p.skewY) m = m.skewY(+p.skewY);
    m = m.translate(-cx, -cy);
    this.step('Transform', [], () => this.picked.forEach((el) => this.transformEl(el, m)));
    this.drawUi();
  },

  async shapeTransformDialog() {
    const f = (label, v) => { const i = h('input', { type: 'number', value: v, step: 'any' }); return [i, h('label', { class: 'field' }, h('span', {}, label), i)]; };
    const [dx, l1] = f('Move across (px)', 0), [dy, l2] = f('Move down (px)', 0), [sc, l3] = f('Scale (%)', 100), [an, l4] = f('Rotate (degrees)', 0), [kx, l5] = f('Skew across (degrees)', 0), [ky, l6] = f('Skew down (degrees)', 0);
    const r = await dialog('Transform the shapes', h('div', { class: 'ie-form two' }, l1, l2, l3, l4, l5, l6), [{ label: 'Cancel' }, { label: 'Apply', kind: 'primary', value: () => 'ok' }]);
    if (r === 'ok') this.transformShapes({ dx: +dx.value, dy: +dy.value, scale: (+sc.value || 100) / 100, angle: +an.value, skewX: +kx.value, skewY: +ky.value });
  },

  arrangeGrid(p = {}) {
    const els = [...this.picked];
    if (els.length < 2) return;
    const cols = Math.max(1, +p.columns || Math.ceil(Math.sqrt(els.length))), gap = +(p.gap ?? 20);
    const boxes = els.map((el) => this.bboxOf([el]) || [0, 0, 0, 0]);
    const cw = Math.max(...boxes.map((b) => b[2] - b[0])), ch = Math.max(...boxes.map((b) => b[3] - b[1])), start = this.bboxOf(els);
    this.step('Arrange in a grid', [], () => els.forEach((el, i) => {
      const b = boxes[i], x = start[0] + (i % cols) * (cw + gap), y = start[1] + Math.floor(i / cols) * (ch + gap);
      this.transformEl(el, new DOMMatrix().translate(x - b[0], y - b[1]));
    }));
    this.drawUi();
  },

  hideShapes(hide) {
    const els = hide ? this.picked : this.allObjects().filter((el) => el.getAttribute('visibility') === 'hidden');
    this.step(hide ? 'Hide shapes' : 'Show shapes', [], () => els.forEach((el) => (hide ? el.setAttribute('visibility', 'hidden') : el.removeAttribute('visibility'))));
    if (hide) this.picked = [];
    this.renderSide(); this.drawUi();
  },

  lockShapes(lock) {
    const els = lock ? this.picked : this.allObjects().filter((el) => el.dataset.locked);
    this.step(lock ? 'Lock shapes' : 'Unlock shapes', [], () => els.forEach((el) => (lock ? el.setAttribute('data-locked', '1') : el.removeAttribute('data-locked'))));
    if (lock) this.picked = [];
    this.renderSide(); this.drawUi();
  },

  styleShapes(p = {}) {
    if (!Object.keys(p).filter((k) => !['shapes', 'layer', 'select'].includes(k)).length) { this.setTool('objects'); this.renderOpts(); return; }
    const map = { fill: 'fill', stroke: 'stroke', width: 'stroke-width', dash: 'stroke-dasharray', opacity: 'opacity', linecap: 'stroke-linecap', linejoin: 'stroke-linejoin' };
    for (const [k, attr] of Object.entries(map)) if (p[k] !== undefined) this.applyStyle(attr, String(p[k]));
    if (p.linecap || p.linejoin) this.step('Style', [], () => this.picked.forEach((el) => { if (p.linecap) el.setAttribute('stroke-linecap', p.linecap); if (p.linejoin) el.setAttribute('stroke-linejoin', p.linejoin); }));
  },

  gradientFill(kind, p = {}) {
    const from = p.from || this.fg, to = p.to || this.bg, angle = +(p.angle || 0);
    this.step('Gradient fill', [], () => {
      for (const el of this.picked) {
        const la = this.layerOf(el); if (!la) continue;
        const defs = this.defsOf(la), id = 'g' + uid();
        const a = angle * Math.PI / 180, x2 = 0.5 + Math.cos(a) / 2, y2 = 0.5 + Math.sin(a) / 2;
        const g = document.createElementNS(SVGNS, kind === 'radial' ? 'radialGradient' : 'linearGradient');
        g.setAttribute('id', id);
        if (kind !== 'radial') { g.setAttribute('x1', r2(1 - x2)); g.setAttribute('y1', r2(1 - y2)); g.setAttribute('x2', r2(x2)); g.setAttribute('y2', r2(y2)); }
        g.innerHTML = `<stop offset="0" stop-color="${from}"/><stop offset="1" stop-color="${to}"/>`;
        defs.append(g);
        (el.tagName.toLowerCase() === 'g' ? [...el.querySelectorAll('rect,ellipse,circle,path,polygon,text')] : [el]).forEach((x) => x.setAttribute('fill', `url(#${id})`));
      }
    });
    this.drawUi();
  },

  markers(where) {
    this.step('Arrow heads', [], () => {
      for (const el of this.picked) {
        const la = this.layerOf(el); if (!la) continue;
        const items = el.tagName.toLowerCase() === 'g' ? [...el.querySelectorAll('path,line,polyline')] : [el];
        for (const x of items) {
          x.removeAttribute('marker-start'); x.removeAttribute('marker-end');
          if (where === 'none') continue;
          const col = x.getAttribute('stroke') && x.getAttribute('stroke') !== 'none' ? x.getAttribute('stroke') : this.opt.stroke, id = 'm' + uid();
          const mk = document.createElementNS(SVGNS, 'marker');
          for (const [k, v] of Object.entries({ id, viewBox: '0 0 10 10', refX: '8', refY: '5', markerWidth: '6', markerHeight: '6', orient: 'auto-start-reverse' })) mk.setAttribute(k, v);
          mk.innerHTML = `<path d="M0 0 L10 5 L0 10 Z" fill="${col}"/>`;
          this.defsOf(la).append(mk);
          if (where === 'end' || where === 'both') x.setAttribute('marker-end', `url(#${id})`);
          if (where === 'start' || where === 'both') x.setAttribute('marker-start', `url(#${id})`);
        }
      }
    });
    this.drawUi();
  },

  shapeEffect(kind, p = {}) {
    this.step(kind === 'none' ? 'Remove the effects' : 'Effect', [], () => {
      for (const el of this.picked) {
        const la = this.layerOf(el); if (!la) continue;
        if (kind === 'none') { el.removeAttribute('filter'); continue; }
        const id = 'f' + uid(), f = document.createElementNS(SVGNS, 'filter');
        f.setAttribute('id', id); f.setAttribute('x', '-50%'); f.setAttribute('y', '-50%'); f.setAttribute('width', '200%'); f.setAttribute('height', '200%');
        const r = +(p.radius ?? (kind === 'glow' ? 6 : kind === 'shadow' ? 4 : 3)), col = p.colour || (kind === 'glow' ? '#ffd43b' : '#000000');
        if (kind === 'blur') f.innerHTML = `<feGaussianBlur stdDeviation="${r}"/>`;
        else if (kind === 'shadow') f.innerHTML = `<feDropShadow dx="${+(p.dx ?? 4)}" dy="${+(p.dy ?? 4)}" stdDeviation="${r}" flood-color="${col}" flood-opacity="${+(p.opacity ?? 0.45)}"/>`;
        else f.innerHTML = `<feGaussianBlur in="SourceAlpha" stdDeviation="${r}" result="b"/><feFlood flood-color="${col}"/><feComposite in2="b" operator="in" result="g"/><feMerge><feMergeNode in="g"/><feMergeNode in="g"/><feMergeNode in="SourceGraphic"/></feMerge>`;
        this.defsOf(la).append(f);
        el.setAttribute('filter', `url(#${id})`);
      }
    });
    this.drawUi();
  },

  clipShapes(kind) {
    if (this.picked.length < 2) return;
    const la = this.layerOf(this.picked[0]);
    const ordered = this.objs(la).filter((x) => this.picked.includes(x));
    const top = ordered[ordered.length - 1], rest = ordered.slice(0, -1);
    this.step(kind === 'clip' ? 'Clip' : 'Mask', [], () => {
      const id = (kind === 'clip' ? 'c' : 'k') + uid(), holder = document.createElementNS(SVGNS, kind === 'clip' ? 'clipPath' : 'mask');
      holder.setAttribute('id', id);
      top.removeAttribute('data-id');
      holder.append(top);
      this.defsOf(la).append(holder);
      const g = document.createElementNS(SVGNS, 'g'); g.dataset.id = uid(); g.dataset.kind = kind;
      g.setAttribute(kind === 'clip' ? 'clip-path' : 'mask', `url(#${id})`);
      rest[rest.length - 1].after(g);
      rest.forEach((el) => g.append(el));
      this.picked = [g];
    });
    this.drawUi();
  },

  releaseClip() {
    const groups = this.picked.filter((el) => el.dataset.kind === 'clip' || el.dataset.kind === 'mask');
    if (!groups.length) return;
    this.step('Release', [], () => {
      for (const g of groups) {
        const la = this.layerOf(g), ref = (g.getAttribute('clip-path') || g.getAttribute('mask') || '').replace(/^url\(#|\)$/g, '');
        const holder = ref && la.el.querySelector('#' + CSS.escape(ref));
        const kids = [...g.children];
        for (const k of kids) g.before(k);
        if (holder) for (const k of [...holder.children]) { k.dataset.id = uid(); g.before(k); }
        if (holder) holder.remove();
        g.remove();
        this.picked = kids;
      }
    });
    this.drawUi();
  },

  async shapesToPixels() {
    if (!this.picked.length) return;
    const inner = this.picked.map((el) => el.outerHTML).join('');
    const la = this.layerOf(this.picked[0]);
    const defs = la ? ([...la.el.children].find(isDefs) || { outerHTML: '' }).outerHTML : '';
    const im = await this.svgImage(defs + inner);
    const els = this.picked;
    const target = this.layers.slice(0, this.layers.indexOf(la)).reverse().find((l) => l.kind === 'raster') || this.layers.find((l) => l.kind === 'raster');
    if (!target) return;
    this.step('Shapes to pixels', [target.id], () => { target.el.getContext('2d').drawImage(im, 0, 0, this.W, this.H); els.forEach((el) => el.remove()); });
    this.picked = [];
    this.drawUi();
  },

  // ================================================================ path operations
  async pathOp(op, p = {}) {
    const els = this.picked.filter((el) => el.isConnected);
    if (!els.length) return '';
    const la = this.layerOf(els[0]);
    if (!la) return '';
    const ordered = this.objs(la).filter((x) => els.includes(x));
    const style = (el) => {
      const s = el.tagName.toLowerCase() === 'g' ? el.querySelector('path,rect,ellipse,circle,polygon') || el : el;
      return ['fill', 'stroke', 'stroke-width', 'opacity', 'stroke-dasharray'].map((a) => (s.getAttribute(a) ? ` ${a}="${s.getAttribute(a)}"` : '')).join('');
    };
    const one = (d, st) => `<path d="${d}"${st} fill-rule="evenodd"/>`;
    let markup = '', remove = ordered;
    try {
      if (op === 'union' || op === 'difference' || op === 'intersection' || op === 'exclusion') {
        const res = await boolean(op, ordered, la.el);
        markup = one(polygonsToPath(res), style(ordered[0]));
      } else if (op === 'division') {
        const parts = await division(ordered[0], ordered[ordered.length - 1], la.el);
        markup = parts.map((m) => one(polygonsToPath(m), style(ordered[0]))).join('');
      } else if (op === 'stroke') {
        markup = '';
        for (const el of ordered) {
          const sw = +((el.getAttribute('stroke-width')) || this.opt.width || 1), col = el.getAttribute('stroke') && el.getAttribute('stroke') !== 'none' ? el.getAttribute('stroke') : this.opt.stroke;
          markup += `<path d="${polygonsToPath(await strokeOutline(el, la.el, sw))}" fill="${col}" stroke="none" fill-rule="nonzero"/>`;
        }
      } else if (op === 'outset' || op === 'inset') {
        let dist = +p.distance;
        if (!dist) { const v = await promptDialog(op === 'outset' ? 'Outset (grow)' : 'Inset (shrink)', 'By how many pixels', '4'); dist = +v; }
        if (!dist) return '';
        markup = '';
        for (const el of ordered) markup += one(polygonsToPath(await offset(el, la.el, op === 'outset' ? Math.abs(dist) : -Math.abs(dist))), style(el));
      } else if (op === 'combine') {
        const d = ordered.map((el) => this.pathInLayer(el, la)).join(' ');
        markup = one(d, style(ordered[0]));
      } else if (op === 'break') {
        markup = ordered.flatMap((el) => splitD(this.pathInLayer(el, la)).map((d) => `<path d="${d}"${style(el)}/>`)).join('');
      } else if (op === 'simplify' || op === 'reverse') {
        markup = ordered.map((el) => `<path d="${op === 'simplify' ? simplifyD(this.pathInLayer(el, la), Math.max(0.6, 2 / this.z)) : reverseD(this.pathInLayer(el, la))}"${style(el)}/>`).join('');
      }
    } catch (e) { toast(e.message, 'error'); throw e; }
    if (!markup) return '';
    this.step({ union: 'Union', difference: 'Difference', intersection: 'Intersection', exclusion: 'Exclusion', division: 'Division', stroke: 'Stroke to path',
      outset: 'Outset', inset: 'Inset', combine: 'Combine', break: 'Break apart', simplify: 'Simplify', reverse: 'Reverse' }[op], [], () => {
      const anchor = remove[remove.length - 1];
      const made = [];
      const g = document.createElementNS(SVGNS, 'g'); g.innerHTML = markup;
      for (const el of [...g.children]) { el.dataset.id = uid(); anchor.before(el); made.push(el); }
      remove.forEach((el) => el.remove());
      this.picked = made;
    });
    this.drawUi();
    return '';
  },

  // a shape's outline as a path in the layer's coordinates (its own transform applied)
  pathInLayer(el, la) {
    const m = la.el.getCTM().inverse().multiply(el.getCTM());
    const d = elementPath(el);
    if (m.isIdentity) return d;
    // the transform is applied point by point (curves stay curves under any affine change)
    return d.replace(/([MLCQZ])([^MLCQZ]*)/gi, (all, c, nums) => {
      const v = (nums.match(/-?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?/g) || []).map(Number), out = [];
      for (let i = 0; i + 1 < v.length; i += 2) { const q = new DOMPoint(v[i], v[i + 1]).matrixTransform(m); out.push(r2(q.x), r2(q.y)); }
      return c.toUpperCase() + out.join(' ') + ' ';
    }).trim();
  },

  // ================================================================ text
  addTextAt(p = {}) {
    const la = this.target(this.layer() && this.layer().kind === 'sketch' ? 'sketch' : 'vector');
    const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;');
    const size = +p.size || this.opt.fontSize, x = +(p.x ?? this.W / 2), y = +(p.y ?? this.H / 2);
    const lines = String(p.text || 'Text').split('\n').map((l, i) => `<tspan x="${x}" dy="${i ? '1.2em' : '0'}">${esc(l)}</tspan>`).join('');
    this.step('Text', [], () => {
      this.picked = this.addSvg(la, `<text x="${x}" y="${y}" font-family="${(p.font || this.opt.font).replace(/"/g, "'")}" font-size="${size}" fill="${p.colour || this.fg}"${p.bold ? ' font-weight="bold"' : ''}${p.italic ? ' font-style="italic"' : ''}${p.anchor ? ` text-anchor="${p.anchor}"` : ''}>${lines}</text>`);
    });
    this.drawUi();
  },

  textStyle(k) {
    const texts = this.picked.filter((el) => el.tagName.toLowerCase() === 'text');
    if (!texts.length) {
      if (k === 'bold') this.opt.bold = !this.opt.bold; else if (k === 'italic') this.opt.italic = !this.opt.italic;
      else if (k === 'bigger' || k === 'smaller') this.opt.fontSize = Math.max(4, Math.round(this.opt.fontSize * (k === 'bigger' ? 1.2 : 1 / 1.2)));
      this.storeOptions(); this.renderOpts(); return;
    }
    this.step('Text', [], () => texts.forEach((t) => {
      if (k === 'bold') { if (t.getAttribute('font-weight') === 'bold') t.removeAttribute('font-weight'); else t.setAttribute('font-weight', 'bold'); }
      else if (k === 'italic') { if (t.getAttribute('font-style') === 'italic') t.removeAttribute('font-style'); else t.setAttribute('font-style', 'italic'); }
      else if (k === 'bigger' || k === 'smaller') t.setAttribute('font-size', r2(+(t.getAttribute('font-size') || 16) * (k === 'bigger' ? 1.2 : 1 / 1.2)));
      else t.setAttribute('text-anchor', k);
    }));
    this.drawUi();
  },

  textOnPath() {
    const text = this.picked.find((el) => el.tagName.toLowerCase() === 'text'), path = this.picked.find((el) => el.tagName.toLowerCase() !== 'text');
    if (!text || !path) { toast('Pick a text and a shape (Shift+click)'); return; }
    const la = this.layerOf(path);
    this.step('Text on the path', [], () => {
      let p = path;
      if (p.tagName.toLowerCase() !== 'path') { const q = document.createElementNS(SVGNS, 'path'); q.setAttribute('d', this.pathInLayer(p, la)); for (const a of ['stroke', 'stroke-width', 'fill']) if (p.getAttribute(a)) q.setAttribute(a, p.getAttribute(a)); q.dataset.id = p.dataset.id || uid(); p.replaceWith(q); p = q; }
      if (!p.id) p.id = 'p' + uid();
      const words = [...text.querySelectorAll('tspan')].map((t) => t.textContent).join(' ') || text.textContent;
      text.removeAttribute('x'); text.removeAttribute('y');
      text.innerHTML = `<textPath href="#${p.id}" startOffset="2%">${words.replace(/&/g, '&amp;').replace(/</g, '&lt;')}</textPath>`;
    });
    this.drawUi();
  },

  textOffPath() {
    const texts = this.picked.filter((el) => el.tagName.toLowerCase() === 'text' && el.querySelector('textPath'));
    this.step('Text off the path', [], () => texts.forEach((t) => {
      const words = t.textContent, b = this.bboxOf([t]) || [10, 30];
      t.setAttribute('x', r2(b[0])); t.setAttribute('y', r2(b[1] + +(t.getAttribute('font-size') || 16)));
      t.innerHTML = `<tspan x="${r2(b[0])}" dy="0">${words.replace(/&/g, '&amp;').replace(/</g, '&lt;')}</tspan>`;
    }));
    this.drawUi();
  },

  // ================================================================ the versions kept on the engine
  async historyPanel() {
    const box = h('div', { class: 'ie-history' }, h('p', { class: 'muted small-text pad' }, 'Every save is kept (the last 40): go back to any of them, also days later. Going back keeps the picture as it is now too.'));
    const list = h('div', { class: 'ie-hist-list' });
    box.append(list);
    const local = this.undoStack.slice().reverse().map((e) => h('div', { class: 'ie-hist-row local' }, icon('undo'), h('span', {}, e.label), h('span', { class: 'muted small-text' }, 'now')));
    if (local.length) list.append(h('div', { class: 'ie-mp-head' }, 'Since you opened it (Ctrl+Z)'), ...local.slice(0, 15));
    try {
      const { versions } = await api.request('GET', `${B}/${this.id}/history`, undefined, { noCache: true });
      if (versions.length) list.append(h('div', { class: 'ie-mp-head' }, 'Kept versions'));
      for (const v of versions) {
        const when = new Date(v.when * 1000);
        const img = h('img', { class: 'ie-hist-thumb', alt: '', loading: 'lazy' });
        api.request('GET', `${B}/${this.id}/history/${encodeURIComponent(v.id)}`, undefined, { raw: true, noCache: true }).then((r) => r.blob()).then((b) => { img.src = URL.createObjectURL(b); }).catch(() => {});
        list.append(h('div', { class: 'ie-hist-row' + (v.undone ? ' undone' : '') }, img,
          h('div', { class: 'ie-hist-text' }, h('strong', {}, v.undone ? 'Undone: ' + (v.why || 'a change') : 'Before: ' + (v.why || 'a change')),
            h('span', { class: 'muted small-text' }, `${when.toLocaleDateString()} ${when.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })} · ${v.by === 'mona' ? 'Mona' : 'you'} · ${v.width} × ${v.height}`)),
          button('Go back to this', { icon: 'history', iconOnly: true, kind: 'ghost small', onclick: () => this.restoreVersion(v.id) })));
      }
      if (!versions.length && !local.length) list.append(h('p', { class: 'muted pad' }, 'No change yet.'));
    } catch (e) { list.append(h('p', { class: 'muted pad' }, e.message)); }
    return box;
  },

  async restoreVersion(vid) {
    await this.flush();
    try {
      await api.post(`${B}/${this.id}/history/${encodeURIComponent(vid)}/restore`, { client: this.client });
      this.undoStack = []; this.redoStack = [];
      await this.reload();
      toast('Back to that version (what you had is kept in the history)');
      this.showPanel('history');
    } catch (e) { toast(e.message, 'error'); }
  },

  async engineRedo() {
    await this.flush();
    try { await api.post(`${B}/${this.id}/redo`, { client: this.client }); await this.reload(); } catch (e) { toast(e.message, 'error'); }
  },

  showPanel(name) { this.panel = name; if (this.sideHidden) this.toggleSide(true); this.renderSide(); },

  openPalette() { palette(this); },

  // ================================================================ the objects of the layers panel (as in a vector program)
  objectRows(la) {
    const rows = [];
    const label = (el) => {
      const t = el.tagName.toLowerCase();
      if (t === 'text') return 'Text “' + (el.textContent || '').trim().slice(0, 24) + '”';
      if (el.dataset.kind === 'arrow') return 'Arrow';
      if (el.dataset.kind === 'clip') return 'Clipped group';
      if (el.dataset.kind === 'mask') return 'Masked group';
      if (el.dataset.latex) return 'Formula';
      return { path: 'Path', rect: 'Rectangle', ellipse: 'Ellipse', circle: 'Circle', line: 'Line', polygon: 'Polygon', polyline: 'Line', g: 'Group', image: 'Picture' }[t] || t;
    };
    for (const el of this.objs(la).reverse()) {
      const on = this.picked.includes(el), hidden = el.getAttribute('visibility') === 'hidden';
      rows.push(this.dragRow({ el, layer: la }, h('div', { class: 'ie-obj-row' + (on ? ' on' : '') + (hidden ? ' hidden' : ''), onclick: (e) => {
        e.stopPropagation();
        this.active = la.id;
        this.picked = e.shiftKey ? (on ? this.picked.filter((x) => x !== el) : [...this.picked, el]) : [el];
        if (!['objects', 'nodes'].includes(this.tool)) this.setTool('objects'); else { this.renderOpts(); this.drawUi(); }
        this.renderSide();
      } },
      h('button', { type: 'button', class: 'ie-eye', 'aria-label': hidden ? 'Show' : 'Hide', onclick: (e) => { e.stopPropagation(); this.step(hidden ? 'Show a shape' : 'Hide a shape', [], () => (hidden ? el.removeAttribute('visibility') : el.setAttribute('visibility', 'hidden'))); this.renderSide(); this.drawUi(); } }, icon(hidden ? 'eye-off' : 'eye')),
      h('span', { class: 'ie-obj-name' }, label(el)),
      el.dataset.locked ? icon('lock') : null,
      button('Delete', { icon: 'trash', iconOnly: true, kind: 'ghost tiny', onclick: (e) => { e.stopPropagation(); this.step('Delete', [], () => el.remove()); this.picked = this.picked.filter((x) => x !== el); this.renderSide(); this.drawUi(); } }))));
    }
    return rows;
  },

  // ================================================================ 0.32.2: by hand as well as Mona
  // the colour of a swatch, the foreground well or Text colour goes to the shapes picked: a text takes it as its fill,
  // a shape with a line as its line, a filled shape without a line as its fill
  colourPicked(c, live = false, textOnly = false) {
    const els = this.picked.filter((el) => el.isConnected);
    if (!els.length || !/^#[0-9a-f]{3,8}$/i.test(String(c))) return;
    const apply = () => {
      for (const el of els) {
        const all = el.tagName.toLowerCase() === 'g' ? [el, ...el.querySelectorAll('*')] : [el];
        for (const x of all) {
          const tag = x.tagName.toLowerCase();
          if (tag === 'tspan' || tag === 'defs') continue;
          const inArrow = x.parentNode && x.parentNode.dataset && x.parentNode.dataset.kind === 'arrow';
          if (tag === 'text') { x.setAttribute('fill', c); continue; }
          if (textOnly || tag === 'g' || tag === 'image') continue;
          if (inArrow && tag === 'polygon') { x.setAttribute('fill', c); continue; }
          const stroke = x.getAttribute('stroke'), fill = x.getAttribute('fill');
          if (stroke && stroke !== 'none') x.setAttribute('stroke', c);
          else if (fill && fill !== 'none') x.setAttribute('fill', c);
          else x.setAttribute('stroke', c);
        }
      }
    };
    // while a colour well is dragged, one step for the whole drag (not one per colour passed)
    if (live && this._liveColour && this._liveColour.els.every((x, i) => x === els[i]) && Date.now() - this._liveColour.at < 1500) {
      apply(); this._liveColour.at = Date.now(); this.changed([]);
    } else {
      this.step('Colour', [], apply);
      this._liveColour = live ? { els, at: Date.now() } : null;
    }
    this.drawUi();
    this.renderSide();
  },

  dragRow(item, row) {
    row._layer = item.layer; row._el = item.el;
    row.addEventListener('pointerdown', (e) => this.startRowDrag(e, item));
    return row;
  },

  // drag a layer (its place in the stack) or a shape (its place in a layer, or into another layer) in the Layers panel
  startRowDrag(e, item) {
    if (e.button !== 0 || (e.target.closest && e.target.closest('button, input, select, canvas.mask'))) return;
    const row = e.currentTarget, list = row.closest('.ie-layers');
    if (!list) return;
    const x0 = e.clientX, y0 = e.clientY, id = e.pointerId;
    let on = false, target = null;
    const clearMarks = () => list.querySelectorAll('.drop-before, .drop-after, .drop-into').forEach((r) => r.classList.remove('drop-before', 'drop-after', 'drop-into'));
    const move = (ev) => {
      if (ev.pointerId !== id) return;
      if (!on) {
        if (Math.hypot(ev.clientX - x0, ev.clientY - y0) < 6) return;
        on = true; row.classList.add('dragging'); list.classList.add('ie-dragging');
        try { row.setPointerCapture(id); } catch {}
      }
      ev.preventDefault();
      clearMarks();
      target = this.rowTarget(list, ev.clientY, item);
      if (target) target.row.classList.add(target.into ? 'drop-into' : target.above ? 'drop-before' : 'drop-after');
    };
    const end = (ev) => {
      if (ev.pointerId !== id) return;
      window.removeEventListener('pointermove', move, true); window.removeEventListener('pointerup', end, true); window.removeEventListener('pointercancel', end, true);
      clearMarks(); row.classList.remove('dragging'); list.classList.remove('ie-dragging');
      if (!on) return;
      row.addEventListener('click', (c) => { c.stopPropagation(); c.preventDefault(); }, { capture: true, once: true });     // a drag is not a click
      if (ev.type === 'pointerup' && target) this.dropRow(item, target);
    };
    window.addEventListener('pointermove', move, true); window.addEventListener('pointerup', end, true); window.addEventListener('pointercancel', end, true);
  },

  rowTarget(list, y, item) {
    const rows = [...list.querySelectorAll(item.el ? '.ie-layer-row, .ie-obj-row' : '.ie-layer-row')];
    for (const r of rows) {
      const b = r.getBoundingClientRect();
      if (y < b.top || y > b.bottom) continue;
      const above = y < b.top + b.height / 2;
      if (!item.el) return r._layer && r._layer !== item.layer ? { row: r, layer: r._layer, above } : null;
      if (r._el) return r._el !== item.el && !r._layer.locked ? { row: r, layer: r._layer, el: r._el, above } : null;
      return r._layer && r._layer.kind !== 'raster' && !r._layer.locked ? { row: r, layer: r._layer, into: true } : null;
    }
    const last = rows[rows.length - 1];                    // below every row: to the bottom
    if (!item.el && last && y > last.getBoundingClientRect().bottom && last._layer !== item.layer) return { row: last, layer: last._layer, above: false };
    return null;
  },

  dropRow(item, t) {
    if (!item.el) {                                        // a layer: the list shows the top of the stack first
      const la = item.layer;
      this.step('Move a layer', [], () => {
        this.layers.splice(this.layers.indexOf(la), 1);
        const i = this.layers.indexOf(t.layer);
        this.layers.splice(t.above ? i + 1 : i, 0, la);
        this.layout();
      });
      this.renderSide();
      return;
    }
    const el = item.el;
    this.step('Move a shape', [], () => {
      if (t.into) t.layer.el.appendChild(el);              // on a layer: on top of its shapes
      else if (t.above) t.el.after(el);                    // shown above = drawn after
      else t.el.before(el);
    });
    this.active = t.layer.id;
    this.picked = [el];
    this.openObjects = { ...(this.openObjects || {}), [t.layer.id]: true };
    this.renderOpts(); this.drawUi(); this.renderSide();
  },
};
