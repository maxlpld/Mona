// 0.32: the picture editor. Opens wherever a picture is used — a figure of a LaTeX project (its file, the PDF, the
// \includegraphics in the source), a picture of a slide or a poster, a figure of an abstract, a photo in a chat — and
// writes every change back into that file, so the PDF, the slide or the poster shows it at once.
//
// The tools of a paint program and of a vector drawing program in one: layers (pixels, shapes, and sketches for Mona)
// with opacity and blend modes; selections (rectangle, ellipse, lasso, magic wand, by colour; add, subtract,
// intersect; invert, grow, shrink, feather); brush, pencil, airbrush, eraser, bucket fill, gradient, clone, heal,
// smudge, blur and sharpen, dodge and burn, colour picker; move, crop, rotate, flip, scale, canvas size; adjustments
// (levels, curves, brightness and contrast, hue and saturation, colour balance, exposure, threshold, posterize, black
// and white, sepia, invert, auto levels, colour to transparency) and filters (blur, sharpen, reduce noise, noise,
// pixelate, edges, emboss, vignette, drop shadow); shapes (rectangle, ellipse, polygon and star, line, arrow, Bézier
// pen, freehand, text, formula) with fill, stroke, dashes, nodes, align and distribute, order, group.
//
// Mona works on the same picture: draw roughly what you want with the Sketch tool, then ask her ("remove my sketches
// and do it properly"); she sees the picture and your sketch, changes the layers, and each of her changes can be
// undone. The document lives on the engine (agent_hub/imaging): layers, history, the file.
import { api } from './api.js';
import { h, icon, button, toast, notice, menu, popover, put, clear, confirmDialog, promptDialog, dialog } from './ui.js';
import { saveAs } from './save.js';
import { extras, EXTRA_TOOLS } from './imageextras.js';
import { menubar, ALL_ADJUSTMENTS, ALL_FILTERS } from './imagemenus.js';
import { canvas, copyCanvas, clamp, hexRgb, rgbHex, colourRegion, maskCanvas, maskOutline,
  heal, blur, curveLut, parsePath, pathString, shapeToPath, smoothPath, polygonPoints, arrowSvg } from './imagetools.js';

const B = '/api/v1/images';
export const CLIENT = Math.random().toString(36).slice(2, 12);
export const EDITABLE = /\.(png|jpe?g|webp|gif|bmp|tiff?|svg)$/i;
const SVGNS = 'http://www.w3.org/2000/svg';
const OPTS = 'mona-image-tools';
const BLENDS = ['normal', 'multiply', 'screen', 'overlay', 'darken', 'lighten', 'color-dodge', 'color-burn', 'hard-light', 'soft-light',
  'difference', 'exclusion', 'hue', 'saturation', 'color', 'luminosity'];
const BLEND_LABEL = { normal: 'Normal', multiply: 'Multiply', screen: 'Screen', overlay: 'Overlay', darken: 'Darken only', lighten: 'Lighten only',
  'color-dodge': 'Dodge', 'color-burn': 'Burn', 'hard-light': 'Hard light', 'soft-light': 'Soft light', difference: 'Difference', exclusion: 'Exclusion',
  hue: 'Hue', saturation: 'Saturation', color: 'Colour', luminosity: 'Value' };
const SKETCH_COLOUR = '#e03131';
const uid = () => Math.random().toString(36).slice(2, 10);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const narrow = () => window.matchMedia('(max-width: 760px), (max-height: 500px) and (orientation: landscape) and (max-width: 1000px)').matches;
let appState = null;
export function setImageEditorState(s) { appState = s; }

// The tools: key, label, icon, group, what layer they work on, shortcut
const TOOLS = [
  ['pan', 'Hand (move the view)', 'move', 'view', 'any', 'Space'],
  ['zoom', 'Zoom', 'zoom-in', 'view', 'any', 'Z'],
  ['rect-select', 'Rectangle selection', 'select-rect', 'select', 'raster', 'R'],
  ['ellipse-select', 'Ellipse selection', 'select-ellipse', 'select', 'raster', 'O'],
  ['lasso', 'Free selection (lasso)', 'lasso', 'select', 'raster', 'F'],
  ['wand', 'Magic wand (similar colours, touching)', 'wand', 'select', 'raster', 'W'],
  ['by-colour', 'Select by colour (everywhere)', 'palette', 'select', 'raster', 'Shift+O'],
  ['move', 'Move (the selection, the layer or the shapes)', 'arrow-shape', 'transform', 'any', 'M'],
  ['crop', 'Crop', 'crop', 'transform', 'any', 'Shift+C'],
  ['brush', 'Brush', 'brush', 'paint', 'raster', 'B'],
  ['pencil', 'Pencil (hard edge)', 'pencil', 'paint', 'raster', 'P'],
  ['airbrush', 'Airbrush', 'airbrush', 'paint', 'raster', 'A'],
  ['eraser', 'Eraser', 'eraser', 'paint', 'raster', 'E'],
  ['bucket', 'Bucket fill', 'bucket', 'paint', 'raster', 'K'],
  ['gradient', 'Gradient', 'gradient', 'paint', 'raster', 'G'],
  ['clone', 'Clone (Alt+click: the source)', 'clone', 'retouch', 'raster', 'C'],
  ['heal', 'Heal (paint over what must disappear)', 'heal', 'retouch', 'raster', 'H'],
  ['smudge', 'Smudge', 'smudge', 'retouch', 'raster', 'S'],
  ['blurbrush', 'Blur and sharpen', 'droplet', 'retouch', 'raster', 'J'],
  ['dodge', 'Dodge and burn', 'dodge', 'retouch', 'raster', 'D'],
  ['picker', 'Colour picker', 'eyedropper', 'retouch', 'any', 'I'],
  ['objects', 'Select shapes (move, scale, rotate)', 'focus', 'vector', 'vector', 'V'],
  ['nodes', 'Edit nodes', 'nodes', 'vector', 'vector', 'N'],
  ['shape-rect', 'Rectangle', 'sketch-rect', 'vector', 'vector', ''],
  ['shape-ellipse', 'Ellipse', 'sketch-circle', 'vector', 'vector', ''],
  ['shape-polygon', 'Polygon and star', 'star-shape', 'vector', 'vector', ''],
  ['line', 'Line', 'sketch-line', 'vector', 'vector', 'L'],
  ['arrow', 'Arrow', 'arrow-right', 'vector', 'vector', 'Shift+A'],
  ['pen', 'Pen (Bézier curves)', 'bezier', 'vector', 'vector', 'Shift+P'],
  ['freehand', 'Freehand line', 'pen', 'vector', 'vector', 'Shift+F'],
  ['text', 'Text', 'text', 'vector', 'vector', 'T'],
  ['sketch', 'Sketch for Mona (what you want, roughly)', 'marker', 'mona', 'sketch', 'Q'],
];
for (const t of EXTRA_TOOLS) {                       // 0.32.1: perspective, warp, measure, calligraphy, spiral, spray, shape eraser
  const at = TOOLS.map((x) => x[3]).lastIndexOf(t[3]);
  TOOLS.splice(at + 1, 0, t);
}
const TOOL = Object.fromEntries(TOOLS.map((t) => [t[0], { key: t[0], label: t[1], icon: t[2], group: t[3], works: t[4], keys: t[5] }]));
const PAINT = new Set(['brush', 'pencil', 'airbrush', 'eraser', 'clone', 'heal', 'smudge', 'blurbrush', 'dodge']);
const DEFAULT_OPT = { size: 18, hardness: 0.75, opacity: 1, flow: 0.25, tolerance: 32, contiguous: true, merged: false, gradient: 'linear', gradientTo: 'bg',
  selMode: 'replace', fill: '#ffffff', fillOn: false, stroke: '#1a1a1a', strokeOn: true, width: 3, dash: '', radius: 0, sides: 5, star: false, inner: 0.5,
  font: 'Inter, Helvetica, Arial, sans-serif', fontSize: 36, bold: false, italic: false, sketchColour: SKETCH_COLOUR, sketchWidth: 5, dodgeMode: 'dodge',
  exposure: 0.25, blurMode: 'blur', strength: 0.5, aligned: true, bothHeads: false, opacityShape: 1, feather: 0, turns: 3, nib: 16, nibAngle: 30, thinning: 0.4, sprayRadius: 60, sprayCount: 3, sprayScale: 30, sprayRotate: 30 };

function loadOpt() { try { return Object.assign({}, DEFAULT_OPT, JSON.parse(localStorage.getItem(OPTS) || '{}')); } catch { return { ...DEFAULT_OPT }; } }
function storeOpt(o) { try { localStorage.setItem(OPTS, JSON.stringify(o)); } catch {} }
const r2 = (v) => Math.round(v * 100) / 100;

function cleanSvg(s) {
  return String(s || '').replace(/<\s*(script|foreignObject|iframe|object|embed|style)\b[\s\S]*?<\s*\/\s*\1\s*>/gi, '')
    .replace(/<\s*(script|foreignObject|iframe|object|embed|style)\b[^>]*\/?>/gi, '')
    .replace(/\son[a-z]+\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)/gi, '').replace(/javascript:/gi, '');
}

function toBlob(c, type = 'image/png', q = 0.95) { return new Promise((res, rej) => c.toBlob((b) => (b ? res(b) : rej(new Error('the picture could not be made'))), type, q)); }
function loadImage(src) { return new Promise((res, rej) => { const im = new Image(); im.onload = () => res(im); im.onerror = () => rej(new Error('a picture could not be read')); im.src = src; }); }

// ====================================================================== opening
// From a page: the editor over the whole window, with Mona beside it. Resolves when it is closed.
export async function openImageEditor({ source, title = '', onSaved = null, attach = null, doc = null } = {}) {
  let info = doc;
  try { if (!info) info = await api.post(B + '/open', { source, title }); } catch (e) { toast(e.message, 'error'); return null; }
  return new Promise((resolve) => {
    const prev = document.activeElement;
    const root = h('div', { class: 'ie-overlay', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'Picture editor' });
    document.body.append(root);
    document.documentElement.classList.add('ie-open');
    const ed = new ImageEditor(info.id, { host: root, chat: true, onSaved, attach, close: async () => {
      await ed.flush();
      ed.destroy(); root.remove(); document.documentElement.classList.remove('ie-open');
      if (prev && prev.focus) prev.focus();
      resolve(ed.info);
    } });
    ed.mount().catch((e) => { toast(e.message, 'error'); ed.o.close(); });
  });
}

// A picture of a chat (a File or Blob) → drawn on, then given back as a new PNG (with the sketches: they are the point)
export async function drawOnPicture(file, name, onDone) {
  let doc;
  try { doc = await api.request('POST', `${B}/upload?name=${encodeURIComponent(name || file.name || 'picture.png')}`, file); } catch (e) { toast(e.message, 'error'); return; }
  await openImageEditor({ doc, attach: async (blob, text) => { await onDone(new File([blob], (String(name || 'picture').replace(/\.[^.]+$/, '') || 'picture') + ' drawn.png', { type: 'image/png' }), text); } });
}

export async function newPicture(onDone) {
  const doc = await api.post(B + '/new', { width: 1600, height: 1000, title: 'Drawing' });
  await openImageEditor({ doc, attach: onDone ? async (blob, text) => onDone(new File([blob], 'drawing.png', { type: 'image/png' }), text) : null });
}

// The chat of a picture: the document's own chat when it comes from one (LaTeX, a presentation, a poster: Mona keeps
// the whole document in mind), else one of its own. Its desk lists the picture, so Mona's tools know which one is meant.
async function pictureChat(info) {
  const src = info.source || {};
  let id = '';
  if (['latex', 'slides', 'poster'].includes(src.kind)) {
    try { id = (await api.post('/api/v1/docs/chat', { kind: src.kind, path: src.kind === 'poster' ? src.project : src.path })).id; } catch { id = ''; }
  }
  if (!id) {
    const KEY = 'mona-image-chats';
    let map = {};
    try { map = JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch {}
    id = map[info.id];
    if (id) { try { await api.get(`/api/v1/chats/${id}`); } catch { id = ''; } }
    if (!id) {
      const chat = await api.post('/api/v1/chats', { project: '', mode: '', backend: (appState && appState.settings && appState.settings.default_backend) || 'auto' });
      id = chat.id;
      if (appState && appState.chats) appState.chats.unshift(chat);
      map[info.id] = id;
      try { localStorage.setItem(KEY, JSON.stringify(map)); } catch {}
    }
  }
  let desk = { tabs: [] };
  try { desk = (await api.get(`/api/v1/chats/${id}`)).desk || desk; } catch {}
  const tabs = (desk.tabs || []).filter((t) => !(t.kind === 'image' && t.ref === info.id));
  const tab = { id: 'img' + info.id.slice(-6), kind: 'image', ref: info.id, title: info.title || info.file || 'Picture' };
  tabs.push(tab);
  try { await api.put(`/api/v1/chats/${id}/desk`, { tabs, active: tab.id, open: !!desk.open }); } catch {}
  return id;
}

// ====================================================================== beside a chat (the desk)
export class ImagePane {
  constructor(ref, ctx) { this.ref = ref; this.ctx = ctx; }
  async mount(host) {
    const body = h('div', { class: 'ie-host' });
    this.title = h('strong', { class: 'pane-title' }, 'Picture');
    host.append(h('div', { class: 'pane-bar' }, icon('image'), this.title, h('span', { class: 'spacer' }),
      button('Open on its own', { icon: 'full', iconOnly: true, kind: 'ghost small', onclick: async () => { await this.editor.flush(); openImageEditor({ doc: this.editor.info }); } })), body);
    this.editor = new ImageEditor(this.ref, { host: body, compact: true, ask: (text, send) => this.ctx.ask(text, send),
      titled: (info) => { this.title.textContent = info.title || info.file || 'Picture'; } });
    try { await this.editor.mount(); } catch (e) { put(body, h('div', { class: 'desk-empty' }, icon('warning'), h('p', {}, e.message))); }
  }
  onEvent(e) { if (this.editor) this.editor.onEvent(e); }
  destroy() { if (this.editor) this.editor.destroy(); }
  show() { if (this.editor) this.editor.fit(); }
}

// ====================================================================== the editor
export class ImageEditor {
  constructor(id, o) {
    this.id = id; this.o = o;
    this.layers = [];                 // {id, name, kind, visible, opacity, blend, locked, el}
    this.active = '';
    this.opt = loadOpt();
    this.tool = this.opt.tool && TOOL[this.opt.tool] ? this.opt.tool : 'brush';
    this.fg = this.opt.fg || '#1a1a1a';
    this.bg = this.opt.bg || '#ffffff';
    this.z = 1; this.ox = 0; this.oy = 0;
    this.undoStack = []; this.redoStack = [];
    this.dirtyPx = new Set(); this.dirtyMeta = false;
    this.sel = null;                  // pixel selection {mask: canvas, path: Path2D|null, bbox}
    this.picked = [];                 // selected shapes (elements)
    this.pointers = new Map();
    this.panel = this.opt.panel || 'layers';
    this.saving = null;
    this.gone = false;
    this.client = CLIENT;
    this.TOOLS_ALL = TOOLS;
    this.view = this.opt.view || {};
  }

  storeOptions() { storeOpt(this.opt); }

  // ------------------------------------------------------------------ mounting
  async mount() {
    const o = this.o;
    this.root = h('div', { class: 'ie' + (o.compact ? ' compact' : '') + (o.chat ? ' with-chat' : ''), tabindex: '-1' });
    this.topEl = h('div', { class: 'ie-top' });
    this.toolsEl = h('div', { class: 'ie-tools', role: 'toolbar', 'aria-label': 'Tools' });
    this.optsEl = h('div', { class: 'ie-opts', role: 'toolbar', 'aria-label': 'Tool options' });
    this.world = h('div', { class: 'ie-world' });
    this.ui = document.createElementNS(SVGNS, 'svg');
    this.ui.setAttribute('class', 'ie-ui');
    this.ants = h('canvas', { class: 'ie-ants' });
    this.viewport = h('div', { class: 'ie-viewport', tabindex: '0', 'aria-label': 'The picture' }, this.world, this.ants);
    this.status = h('span', { class: 'ie-status muted small-text' });
    this.coords = h('span', { class: 'ie-coords muted small-text' });
    // the message to Mona is written in the Mona panel on the right (0.32.1: no bar under the picture)
    this.askBox = h('textarea', { rows: 3, class: 'ie-ask-text', placeholder: 'Tell Mona what to do — e.g. “remove my sketches and draw it properly”' });
    this.askBox.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); this.ask(); } e.stopPropagation(); });
    this.stage = h('div', { class: 'ie-stage' }, this.optsEl, this.viewport,
      h('div', { class: 'ie-foot' }, this.colourWell(), this.coords, h('span', { class: 'spacer' }), this.status));
    this.sideEl = h('aside', { class: 'ie-side' });
    this.loadGuides();
    this.menuEl = menubar(this);
    this.root.append(this.topEl, this.menuEl, h('div', { class: 'ie-body' }, this.toolsEl, this.stage, this.sideEl));
    put(o.host, this.root);
    this.onKeyBound = (e) => this.onKey(e);
    if (o.compact) this.root.addEventListener('keydown', this.onKeyBound); else window.addEventListener('keydown', this.onKeyBound, true);   // over a page: before its own keys
    this.onEventBound = (e) => this.onEvent(e.detail);
    if (!o.compact) api.addEventListener('event', this.onEventBound);
    this.ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => this.drawUi()) : null;
    if (this.ro) this.ro.observe(this.viewport);
    this.wireView();
    await this.reload(true);
    this.renderTools();
    this.renderTop();
    this.renderSide();
    this.antsTimer = setInterval(() => { if (this.sel) this.drawAnts(); }, 160);
    if (!o.compact) this.viewport.focus();
    this.sendCatalog();
  }

  destroy() {
    this.gone = true;
    clearInterval(this.antsTimer); clearTimeout(this.saveTimer);
    if (this.o.compact) this.root.removeEventListener('keydown', this.onKeyBound); else window.removeEventListener('keydown', this.onKeyBound, true);
    document.removeEventListener('paste', this.onPaste);
    api.removeEventListener('event', this.onEventBound);
    if (this.ro) this.ro.disconnect();
    if (this.chatView && this.chatView.away) this.chatView.away();
  }

  get W() { return this.info.width; }
  get H() { return this.info.height; }

  // ------------------------------------------------------------------ the document
  async reload(first = false) {
    const info = await api.request('GET', `${B}/${this.id}`, undefined, { noCache: true });
    const keepView = !first && this.info && this.info.width === info.width && this.info.height === info.height;
    this.info = info;
    if (this.o.titled) this.o.titled(info);
    const made = [];
    for (const m of info.layers) {
      const la = { ...m };
      if (m.kind === 'raster') {
        la.el = canvas(info.width, info.height);
        try {
          const r = await api.request('GET', `${B}/${this.id}/layer/${m.id}?rev=${info.rev}`, undefined, { raw: true, noCache: true });
          const bmp = await loadImage(URL.createObjectURL(await r.blob()));
          la.el.getContext('2d').drawImage(bmp, 0, 0);
          URL.revokeObjectURL(bmp.src);
          if (m.mask) {
            const rm = await api.request('GET', `${B}/${this.id}/layer/${m.id}?mask=1&rev=${info.rev}`, undefined, { raw: true, noCache: true });
            const mb = await loadImage(URL.createObjectURL(await rm.blob()));
            la.mask = canvas(info.width, info.height);
            la.mask.getContext('2d').drawImage(mb, 0, 0);
            URL.revokeObjectURL(mb.src);
          }
        } catch (e) { toast(e.message, 'error'); }
      } else {
        la.el = document.createElementNS(SVGNS, 'svg');
        la.el.innerHTML = cleanSvg(m.svg || '');
      }
      made.push(la);
    }
    this.layers = made;
    if (!this.layers.some((l) => l.id === this.active)) this.active = (this.layers.filter((l) => l.kind !== 'sketch').pop() || this.layers[0]).id;
    this.rev = info.rev;
    this.dirtyPx.clear(); this.dirtyMeta = false;
    this.picked = [];
    this.sel = null;
    this.layout();
    if (!keepView) requestAnimationFrame(() => this.fit());
    else this.applyView();
    this.renderSide();
    this.setStatus(info.by === 'mona' ? 'Changed by Mona' : 'Saved');
    // a version that no page drew yet (Mona's, or one the engine could not write): draw it and write the file
    if ((info.flat_rev || 0) < info.rev || info.pending_write) { this.redrawOnly = !info.pending_write; this.dirtyMeta = true; this.scheduleSave(200); }
    this.renderTop();
  }

  layout() {
    clear(this.world);
    this.world.style.width = this.W + 'px';
    this.world.style.height = this.H + 'px';
    for (const la of this.layers) {
      const el = la.el;
      el.classList.add('ie-layer');
      el.dataset.layer = la.id;
      if (la.kind !== 'raster') {
        el.setAttribute('viewBox', `0 0 ${this.W} ${this.H}`);
        el.setAttribute('width', this.W); el.setAttribute('height', this.H);
        el.setAttribute('xmlns', SVGNS);
        el.classList.toggle('sketch', la.kind === 'sketch');
      }
      this.styleLayer(la);
      this.world.append(el);
      if (la.kind === 'raster' && (la.mask || la.maskUrl)) this.refreshMask(la);
    }
    this.ui.setAttribute('viewBox', `0 0 ${this.W} ${this.H}`);
    this.ui.setAttribute('width', this.W); this.ui.setAttribute('height', this.H);
    this.world.append(this.ui);
    this.pointerFor();
  }

  styleLayer(la) {
    la.el.style.display = la.visible ? '' : 'none';
    la.el.style.opacity = String(la.opacity);
    la.el.style.mixBlendMode = la.blend === 'normal' ? '' : la.blend;
  }

  layer(id = this.active) { return this.layers.find((l) => l.id === id); }
  meta() { return this.layers.map((l) => ({ id: l.id, name: l.name, kind: l.kind, visible: l.visible, opacity: l.opacity, blend: l.blend, locked: !!l.locked,
    ...(l.kind !== 'raster' ? { svg: l.el.innerHTML } : l.mask ? { mask: true } : {}) })); }

  addLayer(kind, name, { above = this.active, fill = null } = {}) {
    const la = { id: uid().slice(0, 8), name: name || (kind === 'raster' ? 'Layer' : kind === 'sketch' ? 'Sketch for Mona' : 'Shapes'), kind, visible: true, opacity: 1, blend: 'normal', locked: false };
    if (kind === 'raster') {
      la.el = canvas(this.W, this.H);
      if (fill) { const c = la.el.getContext('2d'); c.fillStyle = fill; c.fillRect(0, 0, this.W, this.H); }
      this.dirtyPx.add(la.id);
    } else la.el = document.createElementNS(SVGNS, 'svg');
    let i = this.layers.findIndex((l) => l.id === above);
    if (kind === 'sketch') i = this.layers.length - 1;
    else if (i < 0) i = this.layers.length - 1;
    // shapes and pixels stay under the sketches
    while (kind !== 'sketch' && i >= 0 && this.layers[i] && this.layers[i].kind === 'sketch') i -= 1;
    this.layers.splice(i + 1, 0, la);
    this.active = la.id;
    this.layout();
    return la;
  }

  // the layer a tool works on: the active one if it is of the right kind, else the nearest of that kind (made if needed)
  target(kind) {
    if (kind === 'raster' && this.maskEdit) {                     // 0.32.1: painting on the layer's mask
      const m = this.layer();
      if (m && m.mask) { const proxy = { id: 'mask:' + m.id, kind: 'raster', parent: m, locked: false, name: m.name + ' (mask)' }; Object.defineProperty(proxy, 'el', { get: () => m.mask }); return proxy; }
    }
    const a = this.layer();
    if (kind === 'any') return a;
    if (a && a.kind === kind && !a.locked) return a;
    if (kind === 'vector' && a && a.kind === 'sketch' && ['objects', 'nodes', 'text', 'move'].includes(this.tool)) return a;
    const all = this.layers.filter((l) => l.kind === kind && !l.locked && l.visible);
    let la = all[all.length - 1];
    if (kind === 'raster' && a && a.kind !== 'raster') {
      const i = this.layers.indexOf(a);
      la = this.layers.slice(0, i + 1).reverse().find((l) => l.kind === 'raster' && !l.locked) || la;
    }
    if (!la) {
      const before = this.snap([]);
      la = this.addLayer(kind);
      this.pushHistory(kind === 'raster' ? 'New layer' : kind === 'sketch' ? 'Sketch layer' : 'Shapes layer', before, this.snap([la.id]));
    }
    if (la.id !== this.active) this.active = la.id;
    if (this.sideLayers !== this.layers.length + ':' + this.active) this.renderSide();
    return la;
  }

  // ------------------------------------------------------------------ history (Ctrl+Z here; Mona's changes: on the engine too)
  snap(lids) {
    const px = {};
    for (const id of lids) {
      if (String(id).startsWith('mask:')) { const l = this.layer(id.slice(5)); if (l && l.mask) px[id] = copyCanvas(l.mask); continue; }
      const l = this.layer(id);
      if (l && l.kind === 'raster') { px[id] = copyCanvas(l.el); if (l.mask) px['mask:' + id] = copyCanvas(l.mask); }
    }
    return { meta: this.meta(), w: this.W, h: this.H, px, active: this.active };
  }
  snapAll() { return this.snap(this.layers.filter((l) => l.kind === 'raster').map((l) => l.id)); }

  pushHistory(label, before, after) {
    this.undoStack.push({ label, before, after });
    this.lastLabel = label;
    if (this.panel === 'layers') this.renderSide();             // its shapes and thumbnails as they are now
    if (this.undoStack.length > 40) this.undoStack.shift();
    this.redoStack = [];
    this.changed(Object.keys(after.px).concat(Object.keys(before.px)));
    this.renderTop();
  }

  // run fn as one step of the history: lids are the pixel layers it changes ('all': every one, and the size)
  step(label, lids, fn) {
    const ids = lids === 'all' ? this.layers.filter((l) => l.kind === 'raster').map((l) => l.id) : lids;
    const before = this.snap(ids);
    const known = new Set(before.meta.map((m) => m.id));
    const r = fn();
    const now = this.layers.filter((l) => l.kind === 'raster').map((l) => l.id);
    // after: the layers it changed that are still there, and every pixel layer it made
    const ids2 = lids === 'all' ? now : [...new Set([...ids.filter((id) => this.layer(id)), ...now.filter((id) => !known.has(id))])];
    this.pushHistory(label, before, this.snap(ids2));
    return r;
  }

  restore(s) {
    const sizeChanged = s.w !== this.W || s.h !== this.H;
    this.info.width = s.w; this.info.height = s.h;
    const old = new Map(this.layers.map((l) => [l.id, l]));
    this.layers = s.meta.map((m) => {
      let la = old.get(m.id);
      if (!la || la.kind !== m.kind) {
        la = { ...m, el: m.kind === 'raster' ? canvas(s.w, s.h) : document.createElementNS(SVGNS, 'svg') };
      }
      Object.assign(la, { name: m.name, visible: m.visible, opacity: m.opacity, blend: m.blend, locked: m.locked });
      if (m.kind !== 'raster') la.el.innerHTML = m.svg || '';
      else if (!m.mask) la.mask = null;
      else if (!la.mask) la.mask = (() => { const c = canvas(s.w, s.h), k = c.getContext('2d'); k.fillStyle = '#fff'; k.fillRect(0, 0, s.w, s.h); return c; })();
      else if (sizeChanged && !s.px[m.id]) { const c = canvas(s.w, s.h); c.getContext('2d').drawImage(la.el, 0, 0); la.el = c; }
      return la;
    });
    for (const [id, px] of Object.entries(s.px)) {
      if (id.startsWith('mask:')) { const l = this.layer(id.slice(5)); if (l && l.mask !== null && s.meta.find((m) => m.id === l.id && m.mask)) { l.mask = copyCanvas(px); } continue; }
      const la = this.layer(id);
      if (!la) continue;
      if (la.el.width !== s.w || la.el.height !== s.h) la.el = canvas(s.w, s.h);
      const c = la.el.getContext('2d');
      c.globalCompositeOperation = 'source-over'; c.globalAlpha = 1;
      c.clearRect(0, 0, s.w, s.h); c.drawImage(px, 0, 0);
    }
    this.active = this.layer(s.active) ? s.active : this.layers[this.layers.length - 1].id;
    this.picked = [];
    this.layout();
    if (sizeChanged) { this.sel = null; this.fit(); }
    this.changed(Object.keys(s.px));
    this.renderSide();
    this.drawUi();
  }

  undo() {
    const e = this.undoStack.pop();
    if (!e) { if (this.info.can_undo) this.engineUndo(); return; }
    const now = this.snap(Object.keys(e.after.px));
    this.restore(e.before);
    this.redoStack.push({ label: e.label, before: e.before, after: now });
    this.renderTop();
  }

  redo() {
    const e = this.redoStack.pop();
    if (!e) { if (this.info.can_redo) this.engineRedo(); return; }
    this.restore(e.after);
    this.undoStack.push(e);
    this.renderTop();
  }

  async engineUndo() {
    await this.flush();
    try { await api.post(`${B}/${this.id}/undo`, { client: CLIENT }); await this.reload(); toast('Undone'); } catch (e) { toast(e.message, 'error'); }
  }

  // ------------------------------------------------------------------ saving: the layers to the engine, the picture into its file
  changed(lids = []) {
    this.redrawOnly = false;
    for (const id of lids) this.dirtyPx.add(id);
    for (const id of lids) if (String(id).startsWith('mask:')) { const la = this.layer(id.slice(5)); if (la) this.refreshMask(la); }
    this.dirtyMeta = true;
    this.setStatus('Not saved yet');
    this.scheduleSave();
  }

  scheduleSave(ms = 1100) {
    clearTimeout(this.saveTimer);
    this.saveTimer = setTimeout(() => this.save(), ms);
  }

  setStatus(t) { if (this.status) this.status.textContent = t; }

  async flush() {
    clearTimeout(this.saveTimer);
    if (this.saving) await this.saving;
    if (this.dirtyMeta || this.dirtyPx.size) await this.save();
  }

  async save() {
    if (this.gone && !this.dirtyMeta) return;
    if (this.saving) { await this.saving; if (!this.dirtyMeta && !this.dirtyPx.size) return; }
    if (this.busyStroke) { this.scheduleSave(600); return; }
    const run = (async () => {
      const px = [...this.dirtyPx];
      this.dirtyPx.clear(); this.dirtyMeta = false;
      this.setStatus('Saving…');
      try {
        const stage = async (blob) => { const key = uid() + uid(); await api.request('PUT', `${B}/${this.id}/stage/${key}`, blob, { type: 'image/png', noOffline: true }); return 'staged:' + key; };
        const rasters = {};
        for (const id of px) {
          if (String(id).startsWith('mask:')) { const la = this.layer(id.slice(5)); if (la && la.mask) rasters[id] = await stage(await toBlob(la.mask)); continue; }
          const la = this.layer(id);
          if (la && la.kind === 'raster') { rasters[id] = await stage(await toBlob(la.el)); if (la.mask && !px.includes('mask:' + id)) rasters['mask:' + id] = await stage(await toBlob(la.mask)); }
        }
        const plain = await this.composite({ sketch: false });
        const flat = await stage(await toBlob(plain));
        const withSketch = this.layers.some((l) => l.kind === 'sketch' && l.visible && l.el.childElementCount);
        const sketchC = withSketch ? await this.composite({ only: 'sketch' }) : null;
        const body = { base_rev: this.rev, layers: this.meta(), rasters, flat, width: this.W, height: this.H, client: CLIENT, write: !this.redrawOnly,
          label: this.lastLabel || '', history: !this.redrawOnly, dpi: this.info.dpi || undefined,
          sketch: sketchC ? await stage(await toBlob(sketchC)) : '' };
        if (!/svg/i.test(this.info.format)) body.file = this.info.sketch_in_file && withSketch ? await stage(await toBlob(await this.composite({ sketch: true }))) : await stage(await toBlob(plain));
        const r = await api.put(`${B}/${this.id}`, body);
        if (r.conflict) {
          notice('Mona changed this picture meanwhile: her version is shown', { iconName: 'ai', seconds: 6 });
          await this.reload();
          return;
        }
        this.rev = r.rev; this.info.rev = r.rev; this.info.flat_rev = r.rev; this.info.pending_write = false;
        if (!this.redrawOnly) { this.info.can_undo = true; this.info.can_redo = false; }
        if (r.written) this.redrawOnly = false;
        this.setStatus(r.written ? 'Saved into ' + (this.info.file || 'the file') : 'Saved');
        if (this.o.onSaved && r.written) this.o.onSaved(this.info, r);
      } catch (e) {
        for (const id of px) this.dirtyPx.add(id);
        this.dirtyMeta = true;
        this.setStatus('Not saved: ' + e.message);
        if (!this.gone) this.scheduleSave(5000);
      }
    })();
    this.saving = run;
    try { await run; } finally { if (this.saving === run) this.saving = null; }
  }

  // the picture: every visible layer (sketches: with them, without, or alone)
  async composite({ sketch = false, only = '' } = {}) {
    const c = canvas(this.W, this.H), ctx = c.getContext('2d');
    for (const la of this.layers) {
      if (!la.visible) continue;
      if (only && la.kind !== only) continue;
      if (!only && la.kind === 'sketch' && !sketch) continue;
      ctx.globalAlpha = la.opacity;
      ctx.globalCompositeOperation = la.blend === 'normal' ? 'source-over' : la.blend;
      if (la.kind === 'raster') {
        if (la.mask) {                                      // through its mask
          const t = copyCanvas(la.el), tk = t.getContext('2d');
          tk.globalCompositeOperation = 'destination-in'; tk.drawImage(this.maskAlpha(la), 0, 0);
          ctx.drawImage(t, 0, 0);
        } else ctx.drawImage(la.el, 0, 0);
      } else if (la.el.childElementCount) ctx.drawImage(await this.svgImage(la.el.innerHTML), 0, 0, this.W, this.H);
    }
    ctx.globalAlpha = 1; ctx.globalCompositeOperation = 'source-over';
    return c;
  }

  async svgImage(inner) {
    const doc = `<svg xmlns="${SVGNS}" xmlns:xlink="http://www.w3.org/1999/xlink" width="${this.W}" height="${this.H}" viewBox="0 0 ${this.W} ${this.H}">${inner}</svg>`;
    const url = URL.createObjectURL(new Blob([doc], { type: 'image/svg+xml' }));
    try { return await loadImage(url); } finally { setTimeout(() => URL.revokeObjectURL(url), 2000); }
  }

  svgDocument() {
    const parts = this.layers.filter((l) => l.visible && l.kind !== 'sketch').map((l) => {
      const st = `${l.opacity < 1 ? ` opacity="${l.opacity}"` : ''}${l.blend !== 'normal' ? ` style="mix-blend-mode:${l.blend}"` : ''}`;
      return l.kind === 'raster' ? `<image x="0" y="0" width="${this.W}" height="${this.H}" href="${l.el.toDataURL('image/png')}"${st}/>` : `<g${st}>${l.el.innerHTML}</g>`;
    });
    return `<svg xmlns="${SVGNS}" xmlns:xlink="http://www.w3.org/1999/xlink" width="${this.W}" height="${this.H}" viewBox="0 0 ${this.W} ${this.H}">\n${parts.join('\n')}\n</svg>\n`;
  }

  // ------------------------------------------------------------------ Mona
  async ask(text = '') {
    text = (text || this.askBox.value).trim();
    if (this.o.attach) {                                           // a picture for a chat: attached to the message being written
      await this.flush();
      const c = await this.composite({ sketch: true });
      this.askBox.value = '';
      await this.o.attach(await toBlob(c), '');
      if (this.o.close) this.o.close();
      return;
    }
    if (!text) { this.askBox.focus(); return; }
    await this.flush();
    this.askBox.value = '';
    const sketched = this.layers.some((l) => l.kind === 'sketch' && l.visible && l.el.childElementCount);
    const what = `Picture “${this.info.title || this.info.file}” in the picture editor (id ${this.id}${this.info.file ? ', file ' + this.info.file : ''})` +
      (sketched ? ', with my sketch on it' : '') + `: ${text}`;
    if (this.o.ask) { this.o.ask(what, true); return; }
    if (this.o.chat) { await this.showMona(); if (this.chatView) this.chatView.askFrom(what, true); }
  }

  async showMona() {
    this.panel = 'mona';
    this.renderSide();
    if (this.sideHidden) this.toggleSide(true);
    const host = this.sideEl.querySelector('.ie-mona');
    if (!host || host.dataset.mounted) return;
    try {
      if (!this.chatId) this.chatId = await pictureChat(this.info);
      if (this.chatView) { clear(host); host.dataset.mounted = '1'; await this.chatView.mount(host, this.chatId); return; }
      const { ChatView } = await import('./chat.js');
      this.chatView = new ChatView(appState || { settings: {}, chats: [], runs: {}, agents: [] }, { menuButton: () => h('span'), openChat: (id) => { location.hash = '#/chat/' + id; },
        newChat: () => {}, refreshList: () => {}, noAutoFocus: true, context: () => `[Picture editor] picture id ${this.id}, file ${this.info.file || '—'}, ${this.W} × ${this.H} px; use the image_look and image_edit tools.` });
      clear(host);
      host.dataset.mounted = '1';
      await this.chatView.mount(host, this.chatId);
    } catch (e) { delete host.dataset.mounted; put(host, h('p', { class: 'muted pad' }, e.message)); }
  }

  onEvent(e) {
    if (!e || this.gone) return;
    if (e.type === 'image.command') { this.onCommand(e); return; }
    if (this.chatView && this.chatView.onEvent) this.chatView.onEvent(e);
    if (e.type === 'image.changed' && e.image === this.id && e.client !== CLIENT && e.rev > (this.rev || 0)) {
      clearTimeout(this.evTimer);
      this.evTimer = setTimeout(async () => {
        if (this.busyStroke) return;
        await this.reload().catch(() => {});
        if (e.by === 'mona') notice('Mona changed the picture', { iconName: 'ai', seconds: 6, label: 'Undo', onclick: () => this.engineUndo() });
      }, 200);
    }
  }

  // ------------------------------------------------------------------ the view: zoom and pan
  fit() {
    const r = this.viewport.getBoundingClientRect();
    if (!r.width || !this.info) return;
    const pad = narrow() ? 12 : 32;
    this.z = Math.min((r.width - pad * 2) / this.W, (r.height - pad * 2) / this.H, 8);
    if (!(this.z > 0)) this.z = 1;
    this.ox = (r.width - this.W * this.z) / 2;
    this.oy = (r.height - this.H * this.z) / 2;
    this.applyView();
  }

  zoomAt(z, cx, cy) {
    const r = this.viewport.getBoundingClientRect();
    if (cx === undefined) { cx = r.width / 2; cy = r.height / 2; }
    z = clamp(z, 0.02, 64);
    const ix = (cx - this.ox) / this.z, iy = (cy - this.oy) / this.z;
    this.z = z; this.ox = cx - ix * z; this.oy = cy - iy * z;
    this.applyView();
  }

  applyView() {
    this.world.style.transform = `translate(${this.ox}px, ${this.oy}px) scale(${this.z})`;
    this.world.classList.toggle('pixels', this.z >= 3);
    if (this.zoomLabel) this.zoomLabel.textContent = Math.round(this.z * 100) + ' %';
    this.drawUi();
  }

  toImage(e) {
    const r = this.viewport.getBoundingClientRect();
    return [(e.clientX - r.left - this.ox) / this.z, (e.clientY - r.top - this.oy) / this.z];
  }
  toScreen(x, y) { return [x * this.z + this.ox, y * this.z + this.oy]; }

  wireView() {
    const vp = this.viewport;
    vp.addEventListener('wheel', (e) => {
      e.preventDefault();
      const r = vp.getBoundingClientRect();
      if (e.ctrlKey || e.metaKey) this.zoomAt(this.z * Math.exp(-e.deltaY * 0.01), e.clientX - r.left, e.clientY - r.top);
      else { this.ox -= e.deltaX; this.oy -= e.deltaY; this.applyView(); }
    }, { passive: false });
    vp.addEventListener('pointerdown', (e) => this.down(e));
    vp.addEventListener('pointermove', (e) => this.move(e));
    vp.addEventListener('pointerup', (e) => this.up(e));
    vp.addEventListener('pointercancel', (e) => this.up(e, true));
    vp.addEventListener('dblclick', (e) => this.double(e));
    vp.addEventListener('contextmenu', (e) => e.preventDefault());
    vp.addEventListener('dragover', (e) => { e.preventDefault(); });
    vp.addEventListener('drop', (e) => { e.preventDefault(); const f = [...(e.dataTransfer.files || [])].find((x) => /^image\//.test(x.type)); if (f) this.pasteImage(f); });
    this.onPaste = (e) => {
      if (this.gone || !this.root.isConnected || ['INPUT', 'TEXTAREA'].includes((document.activeElement || {}).tagName)) return;
      const f = [...((e.clipboardData && e.clipboardData.files) || [])].find((x) => /^image\//.test(x.type));
      if (f) { e.preventDefault(); this.pasteImage(f); } else if (this.clip) { e.preventDefault(); this.pasteInternal(); }
    };
    document.addEventListener('paste', this.onPaste);
  }

  pointerFor() {             // shapes can be clicked only with the shape tools
    const vectorTool = ['objects', 'nodes', 'text', 'move', 'vector-eraser'].includes(this.tool);
    for (const la of this.layers) if (la.kind !== 'raster') la.el.classList.toggle('hit', vectorTool && la.visible && !la.locked);
    this.viewport.dataset.tool = this.tool;
  }

  // ------------------------------------------------------------------ pointer: two fingers move and zoom, one draws
  down(e) {
    if (e.button === 2) return;
    if (e.target !== this.textBox) e.preventDefault();          // no text selected around the picture while drawing
    if (this.textBox && e.target !== this.textBox) this.textBox.blur();
    this.viewport.setPointerCapture(e.pointerId);
    this.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY, type: e.pointerType });
    if (e.pointerType === 'pen') this.penSeen = true;
    if (this.pointers.size === 2) {                           // a pinch: cancel the stroke begun by the first finger
      if (this.act) this.cancelAct();
      const [a, b] = [...this.pointers.values()];
      this.pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), cx: (a.x + b.x) / 2, cy: (a.y + b.y) / 2, z: this.z, ox: this.ox, oy: this.oy };
      return;
    }
    if (this.pointers.size > 2) return;
    const panning = e.button === 1 || this.spaceDown || this.tool === 'pan' || (e.pointerType === 'touch' && this.penSeen && this.opt.penOnly !== false);
    if (panning) { this.act = { kind: 'pan', x: e.clientX, y: e.clientY, ox: this.ox, oy: this.oy }; return; }
    const p = this.toImage(e);
    this.downAt = p;
    this.begin(p, e);
  }

  move(e) {
    const ptr = this.pointers.get(e.pointerId);
    if (ptr) { ptr.x = e.clientX; ptr.y = e.clientY; }
    if (this.pinch && this.pointers.size >= 2) {
      const [a, b] = [...this.pointers.values()];
      const d = Math.hypot(a.x - b.x, a.y - b.y), cx = (a.x + b.x) / 2, cy = (a.y + b.y) / 2, r = this.viewport.getBoundingClientRect();
      const z = clamp(this.pinch.z * d / Math.max(1, this.pinch.d), 0.02, 64);
      const ix = (this.pinch.cx - r.left - this.pinch.ox) / this.pinch.z, iy = (this.pinch.cy - r.top - this.pinch.oy) / this.pinch.z;
      this.z = z; this.ox = cx - r.left - ix * z; this.oy = cy - r.top - iy * z;
      this.applyView();
      return;
    }
    const p = this.toImage(e);
    if (this.coords) this.coords.textContent = p[0] >= 0 && p[1] >= 0 && p[0] < this.W && p[1] < this.H ? `${Math.floor(p[0])}, ${Math.floor(p[1])}` : '';
    this.hover = p;
    if (!this.act) { if (PAINT.has(this.tool) || this.tool === 'sketch' || this.pen) this.drawUi(); return; }
    if (this.act.kind === 'pan') { this.ox = this.act.ox + e.clientX - this.act.x; this.oy = this.act.oy + e.clientY - this.act.y; this.applyView(); return; }
    const evs = e.getCoalescedEvents ? e.getCoalescedEvents() : [e];
    for (const ev of evs.length ? evs : [e]) this.drag(this.toImage(ev), ev);
  }

  up(e, cancelled = false) {
    this.pointers.delete(e.pointerId);
    if (this.pinch) { if (this.pointers.size < 2) this.pinch = null; return; }
    if (!this.act) return;
    if (this.act.kind === 'pan') { this.act = null; return; }
    if (cancelled) { this.cancelAct(); return; }
    this.finish(this.toImage(e), e);
  }

  cancelAct() {
    const a = this.act;
    this.act = null;
    if (a && a.before && a.layer && a.layer.kind === 'raster' && a.beforePx) {
      const c = a.layer.el.getContext('2d'); c.globalCompositeOperation = 'source-over'; c.globalAlpha = 1; c.clearRect(0, 0, this.W, this.H); c.drawImage(a.beforePx, 0, 0);
    }
    if (a && a.temp) a.temp.remove();
    this.busyStroke = false;
    this.drawUi();
  }

  double(e) {
    if (this.tool === 'pen' && this.pen) { this.finishPen(); return; }
    if (this.tool === 'objects' || this.tool === 'text') {
      const el = this.objectAt(e);
      if (el && el.tagName.toLowerCase() === 'text') this.editText(el);
      else if (el && this.tool === 'objects') { this.picked = [el]; this.setTool('nodes'); }
    }
  }

  // ================================================================== what each tool does
  begin(p, e) {
    const t = this.tool;
    if (this.extBegin(p, e)) return;
    if (['shape-rect', 'shape-ellipse', 'shape-polygon', 'line', 'arrow', 'pen', 'text', 'rect-select', 'ellipse-select', 'crop', 'gradient'].includes(t)) p = this.snapPoint(p);
    const mods = { shift: e.shiftKey, alt: e.altKey, ctrl: e.ctrlKey || e.metaKey };
    const pressure = e.pointerType === 'pen' ? (e.pressure || 0.5) : 1;
    if (t === 'zoom') { this.zoomAt(this.z * (mods.alt ? 1 / 1.6 : 1.6), ...this.toScreen(...p)); return; }
    if (t === 'picker') { this.pickColour(p, mods.alt); return; }
    if (['rect-select', 'ellipse-select'].includes(t)) { this.act = { kind: 'sel-shape', a: p, b: p, mode: this.selMode(mods) }; return; }
    if (t === 'lasso') { this.act = { kind: 'lasso', pts: [p], mode: this.selMode(mods) }; return; }
    if (t === 'wand' || t === 'by-colour') { this.selectColour(p, t === 'wand', this.selMode(mods)); return; }
    if (t === 'crop') { this.act = { kind: 'crop', a: p, b: p }; return; }
    if (t === 'move') {
      const la = this.layer();
      if ((la && la.kind !== 'raster') || this.objectAt(e)) { this.beginObjects(p, e, !!(la && la.kind !== 'raster') && !this.objectAt(e)); return; }
      this.beginMovePixels(p); return;
    }
    if (t === 'bucket') { this.bucket(p); return; }
    if (t === 'gradient') { const la = this.target('raster'); if (!la) return; this.act = { kind: 'gradient', a: p, b: p, layer: la, beforePx: copyCanvas(la.el), before: this.snap([la.id]) }; this.busyStroke = true; return; }
    if (t === 'clone' && (mods.alt || this.cloneSetting)) { this.cloneSrc = p; this.cloneSetting = false; this.cloneOff = null; toast('Clone source set'); this.renderOpts(); this.drawUi(); return; }
    if (PAINT.has(t)) { this.beginPaint(p, pressure); return; }
    if (t === 'objects') { this.beginObjects(p, e, false); return; }
    if (t === 'nodes') { this.beginNodes(p, e); return; }
    if (['shape-rect', 'shape-ellipse', 'shape-polygon', 'line', 'arrow'].includes(t)) { this.target('vector'); this.act = { kind: 'shape', a: p, b: p }; return; }
    if (t === 'freehand' || t === 'sketch') { const la = this.target(t === 'sketch' ? 'sketch' : 'vector'); this.act = { kind: 'free', pts: [p], layer: la }; return; }
    if (t === 'pen') { this.penClick(p); return; }
    if (t === 'text') { const el = this.objectAt(e); if (el && el.tagName.toLowerCase() === 'text') this.editText(el); else this.editText(null, p); }
  }

  drag(p, e) {
    const a = this.act;
    if (!a) return;
    if (this.extDrag(p, e)) return;
    if (['shape', 'sel-shape', 'crop', 'gradient', 'pen-handle'].includes(a.kind)) p = this.snapPoint(p);
    const shift = e.shiftKey;
    if (a.kind === 'sel-shape' || a.kind === 'crop') { a.b = shift ? this.square(a.a, p) : p; this.drawUi(); return; }
    if (a.kind === 'lasso') { const l = a.pts[a.pts.length - 1]; if (Math.hypot(l[0] - p[0], l[1] - p[1]) * this.z > 2) a.pts.push(p); this.drawUi(); return; }
    if (a.kind === 'gradient') { a.b = p; this.drawGradient(a, shift); return; }
    if (a.kind === 'paint') { this.paintTo(p, e.pointerType === 'pen' ? (e.pressure || 0.5) : 1); return; }
    if (a.kind === 'float') { a.dx = Math.round(p[0] - a.p[0]); a.dy = Math.round(p[1] - a.p[1]); this.drawFloat(a); return; }
    if (a.kind === 'objects-move' || a.kind === 'objects-scale' || a.kind === 'objects-rotate' || a.kind === 'band') { this.dragObjects(p, e); return; }
    if (a.kind === 'node') { this.dragNode(p); return; }
    if (a.kind === 'shape') { a.b = p; a.shift = shift; this.drawUi(); return; }
    if (a.kind === 'free') { const l = a.pts[a.pts.length - 1]; if (Math.hypot(l[0] - p[0], l[1] - p[1]) * this.z > 1.5) a.pts.push(p); this.drawUi(); return; }
    if (a.kind === 'pen-handle') { a.node.c2 = p; a.node.c1 = [2 * a.node.p[0] - p[0], 2 * a.node.p[1] - p[1]]; this.drawUi(); }
  }

  finish(p, e) {
    if (this.extFinish(p, e)) return;
    const a = this.act;
    this.act = null;
    if (!a) return;
    if (a.kind === 'sel-shape') { this.selectShape(a.a, a.b, this.tool === 'ellipse-select' ? 'ellipse' : 'rect', a.mode); return; }
    if (a.kind === 'lasso') { if (a.pts.length > 2) this.selectPolygon(a.pts, a.mode); else this.selectNone(); return; }
    if (a.kind === 'crop') { const [x0, y0, x1, y1] = this.box(a.a, a.b); if (x1 - x0 > 2 && y1 - y0 > 2) { this.cropBox = [x0, y0, x1, y1]; this.renderOpts(); } this.drawUi(); return; }
    if (a.kind === 'gradient') { this.busyStroke = false; this.pushHistory('Gradient', a.before, this.snap([a.layer.id])); return; }
    if (a.kind === 'paint') { this.endPaint(a); return; }
    if (a.kind === 'float') { this.dropFloat(a); return; }
    if (a.kind.startsWith('objects') || a.kind === 'band') { this.endObjects(a, p, e); return; }
    if (a.kind === 'node') { this.pushHistory('Edit nodes', a.before, this.snap([])); this.drawUi(); return; }
    if (a.kind === 'shape') { this.makeShape(a, e.shiftKey); return; }
    if (a.kind === 'free') { this.makeFree(a); return; }
    if (a.kind === 'pen-handle') { this.drawUi(); }
  }

  square(a, p) { const d = Math.max(Math.abs(p[0] - a[0]), Math.abs(p[1] - a[1])); return [a[0] + Math.sign(p[0] - a[0] || 1) * d, a[1] + Math.sign(p[1] - a[1] || 1) * d]; }
  box(a, b, clip = true) {
    let x0 = Math.min(a[0], b[0]), y0 = Math.min(a[1], b[1]), x1 = Math.max(a[0], b[0]), y1 = Math.max(a[1], b[1]);
    if (clip) { x0 = clamp(Math.round(x0), 0, this.W); y0 = clamp(Math.round(y0), 0, this.H); x1 = clamp(Math.round(x1), 0, this.W); y1 = clamp(Math.round(y1), 0, this.H); }
    return [x0, y0, x1, y1];
  }

  // ------------------------------------------------------------------ selections (pixels)
  selMode(m) { return m.shift && m.alt ? 'intersect' : m.shift ? 'add' : m.alt ? 'subtract' : this.opt.selMode; }

  setSelection(maskC, path, mode = 'replace', label = 'Select') {
    if (this.opt.feather > 0) { const k = maskC.getContext('2d'); const d = k.getImageData(0, 0, this.W, this.H); blur(d, this.opt.feather); k.putImageData(d, 0, 0); path = null; }
    if (mode !== 'replace' && this.sel) {
      const c = copyCanvas(this.sel.mask), ctx = c.getContext('2d');
      ctx.globalCompositeOperation = { add: 'source-over', subtract: 'destination-out', intersect: 'destination-in' }[mode];
      ctx.drawImage(maskC, 0, 0);
      maskC = c; path = null;
    }
    this.sel = { mask: maskC, path };
    this.outline = null;
    if (this.isEmptyMask(maskC)) this.sel = null;
    this.drawAnts();
    this.renderOpts();
  }

  isEmptyMask(c) {
    const s = canvas(Math.min(256, c.width), Math.min(256, c.height)), k = s.getContext('2d');
    k.drawImage(c, 0, 0, s.width, s.height);
    const d = k.getImageData(0, 0, s.width, s.height).data;
    for (let i = 3; i < d.length; i += 4) if (d[i]) return false;
    return true;
  }

  selectShape(a, b, shape, mode) {
    const [x0, y0, x1, y1] = this.box(a, b, false);
    if (x1 - x0 < 1 || y1 - y0 < 1) { if (mode === 'replace') this.selectNone(); return; }
    const path = new Path2D();
    if (shape === 'ellipse') path.ellipse((x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2, 0, 0, Math.PI * 2);
    else path.rect(x0, y0, x1 - x0, y1 - y0);
    this.setSelection(this.pathMask(path), path, mode);
  }

  selectPolygon(pts, mode) {
    const path = new Path2D();
    pts.forEach(([x, y], i) => (i ? path.lineTo(x, y) : path.moveTo(x, y)));
    path.closePath();
    this.setSelection(this.pathMask(path), path, mode);
  }

  pathMask(path) { const c = canvas(this.W, this.H), k = c.getContext('2d'); k.fillStyle = '#000'; k.fill(path); return c; }

  sourceData(merged) {
    if (merged || this.opt.merged) {
      const c = canvas(this.W, this.H), k = c.getContext('2d');
      for (const la of this.layers) if (la.visible && la.kind === 'raster') { k.globalAlpha = la.opacity; k.drawImage(la.el, 0, 0); }
      return k.getImageData(0, 0, this.W, this.H);
    }
    const la = this.layers.find((l) => l.id === this.active && l.kind === 'raster') || this.target('raster');
    return la.el.getContext('2d').getImageData(0, 0, this.W, this.H);
  }

  selectColour(p, contiguous, mode) {
    if (p[0] < 0 || p[1] < 0 || p[0] >= this.W || p[1] >= this.H) return;
    const m = colourRegion(this.sourceData(), p[0], p[1], this.opt.tolerance, contiguous);
    this.setSelection(maskCanvas(m, this.W, this.H), null, mode);
  }

  selectAll() { const path = new Path2D(); path.rect(0, 0, this.W, this.H); this.setSelection(this.pathMask(path), path); }
  selectNone() { this.sel = null; this.outline = null; this.drawAnts(); this.renderOpts(); }
  selectInvert() {
    const c = canvas(this.W, this.H), k = c.getContext('2d');
    k.fillStyle = '#000'; k.fillRect(0, 0, this.W, this.H);
    if (this.sel) { k.globalCompositeOperation = 'destination-out'; k.drawImage(this.sel.mask, 0, 0); }
    this.setSelection(c, null);
  }
  async selectGrow(px) {
    if (!this.sel) return;
    const k = this.sel.mask.getContext('2d'), d = k.getImageData(0, 0, this.W, this.H);
    blur(d, Math.abs(px) / 2);
    for (let i = 3; i < d.data.length; i += 4) d.data[i] = px > 0 ? (d.data[i] > 8 ? 255 : 0) : (d.data[i] > 247 ? 255 : 0);
    const c = canvas(this.W, this.H); c.getContext('2d').putImageData(d, 0, 0);
    this.setSelection(c, null);
  }
  async selectFeather(px) {
    if (!this.sel) return;
    const c = copyCanvas(this.sel.mask), k = c.getContext('2d'), d = k.getImageData(0, 0, this.W, this.H);
    blur(d, px); k.putImageData(d, 0, 0);
    this.setSelection(c, null);
  }

  // the pixels of a layer through the selection: keep what is outside it as it was
  throughSelection(la, beforeC, fnDraw) {
    const ctx = la.el.getContext('2d');
    if (!this.sel) { fnDraw(ctx); return; }
    const tmp = copyCanvas(beforeC), tk = tmp.getContext('2d');
    fnDraw(tk);
    tk.globalCompositeOperation = 'destination-in'; tk.drawImage(this.sel.mask, 0, 0);
    const outside = copyCanvas(beforeC), ok = outside.getContext('2d');
    ok.globalCompositeOperation = 'destination-out'; ok.drawImage(this.sel.mask, 0, 0);
    ctx.globalCompositeOperation = 'source-over'; ctx.globalAlpha = 1;
    ctx.clearRect(0, 0, this.W, this.H);
    ctx.drawImage(outside, 0, 0);
    ctx.drawImage(tmp, 0, 0);
  }

  clearSelection() {
    const la = this.layer();
    if (la && la.kind !== 'raster') { this.deleteObjects(); return; }
    if (!la || !this.sel) return;
    this.step('Clear', [la.id], () => { const k = la.el.getContext('2d'); k.globalCompositeOperation = 'destination-out'; k.drawImage(this.sel.mask, 0, 0); k.globalCompositeOperation = 'source-over'; });
  }

  fillSelection(colour) {
    const la = this.target('raster');
    this.step('Fill', [la.id], () => {
      const before = copyCanvas(la.el);
      this.throughSelection(la, before, (k) => { k.globalCompositeOperation = 'source-over'; k.fillStyle = colour; k.fillRect(0, 0, this.W, this.H); });
    });
  }

  copySelection(cut = false) {
    const la = this.layer();
    if (la && la.kind !== 'raster') { this.clipShapes = this.picked.map((el) => el.outerHTML); if (cut) this.deleteObjects(); return; }
    if (!la) return;
    const c = copyCanvas(la.el), k = c.getContext('2d');
    if (this.sel) { k.globalCompositeOperation = 'destination-in'; k.drawImage(this.sel.mask, 0, 0); }
    this.clip = c;
    if (cut) this.clearSelection();
    try { if (navigator.clipboard && window.ClipboardItem) toBlob(c).then((b) => navigator.clipboard.write([new ClipboardItem({ 'image/png': b })])).catch(() => {}); } catch {}
  }

  pasteInternal() {
    if (this.clipShapes && this.clipShapes.length && (this.layer() || {}).kind !== 'raster') {
      const la = this.target('vector');
      this.step('Paste', [], () => { this.picked = this.clipShapes.map((s) => { const g = document.createElementNS(SVGNS, 'g'); g.innerHTML = s; const el = g.firstElementChild; el.dataset.id = uid(); this.transformEl(el, new DOMMatrix().translate(12, 12)); la.el.append(el); return el; }); });
      this.drawUi(); return;
    }
    if (!this.clip) return;
    const src = this.clip;
    this.step('Paste', [], () => { const la = this.addLayer('raster', 'Pasted'); la.el.getContext('2d').drawImage(src, 0, 0); this.dirtyPx.add(la.id); });
    this.renderSide();
  }

  async pasteImage(file) {
    const im = await loadImage(URL.createObjectURL(file));
    this.step('Paste a picture', [], () => {
      const la = this.addLayer('raster', file.name ? file.name.replace(/\.[^.]+$/, '') : 'Pasted');
      const k = Math.min(1, this.W / im.width, this.H / im.height), w = im.width * k, hh = im.height * k;
      la.el.getContext('2d').drawImage(im, (this.W - w) / 2, (this.H - hh) / 2, w, hh);
      this.dirtyPx.add(la.id);
    });
    this.renderSide();
  }

  // ------------------------------------------------------------------ painting
  beginPaint(p, pressure) {
    const la = this.target('raster');
    if (!la) return;
    if (this.tool === 'clone' && !this.cloneSrc) { toast('First set the source: Alt+click (or “Pick the source” above, then tap)'); return; }
    const beforePx = copyCanvas(la.el);
    this.busyStroke = true;
    this.act = { kind: 'paint', layer: la, beforePx, before: { meta: this.meta(), w: this.W, h: this.H, px: { [la.id]: beforePx }, active: this.active },
      stroke: canvas(this.W, this.H), last: p, carry: 0, dirty: null, start: p };
    if (this.tool === 'clone') { if (!this.opt.aligned || !this.cloneOff) this.cloneOff = [this.cloneSrc[0] - p[0], this.cloneSrc[1] - p[1]]; }
    if (this.tool === 'smudge') this.act.pick = null;
    this.dab(p, pressure);
    this.renderPaint();
    if (this.tool === 'airbrush') this.act.timer = setInterval(() => { if (this.act && this.act.kind === 'paint') { this.dab(this.act.last, 1); this.renderPaint(); } }, 50);
  }

  paintTo(p, pressure) {
    const a = this.act;
    const size = this.brushSize(pressure), spacing = Math.max(0.5, size * (this.tool === 'pencil' ? 0.12 : 0.18));
    let [x, y] = a.last;
    const dx = p[0] - x, dy = p[1] - y, dist = Math.hypot(dx, dy);
    let travelled = a.carry;
    while (travelled + spacing <= dist) {
      travelled += spacing;
      this.dab([x + dx * travelled / dist, y + dy * travelled / dist], pressure);
    }
    a.carry = dist ? (travelled - dist) : a.carry;
    if (dist >= spacing || dist === 0) { a.last = [x + dx * travelled / Math.max(dist, 1e-6), y + dy * travelled / Math.max(dist, 1e-6)]; a.carry = 0; }
    if (dist < spacing) return;
    a.last = p;
    this.renderPaint();
  }

  brushSize(pressure = 1) { return Math.max(1, this.opt.size * (this.opt.pressureSize !== false ? 0.25 + 0.75 * pressure : 1)); }

  grow(a, x, y, r) {
    const b = [Math.floor(x - r - 2), Math.floor(y - r - 2), Math.ceil(x + r + 2), Math.ceil(y + r + 2)];
    a.dirty = a.dirty ? [Math.min(a.dirty[0], b[0]), Math.min(a.dirty[1], b[1]), Math.max(a.dirty[2], b[2]), Math.max(a.dirty[3], b[3])] : b;
    a.frame = a.frame ? [Math.min(a.frame[0], b[0]), Math.min(a.frame[1], b[1]), Math.max(a.frame[2], b[2]), Math.max(a.frame[3], b[3])] : b;
  }

  dabShape(k, x, y, r, alpha, colour) {
    const hard = this.tool === 'pencil' ? 1 : this.opt.hardness;
    if (hard >= 0.99) { k.fillStyle = colour; k.globalAlpha = alpha; k.beginPath(); k.arc(x, y, r, 0, Math.PI * 2); k.fill(); k.globalAlpha = 1; return; }
    const g = k.createRadialGradient(x, y, r * hard, x, y, r);
    const [cr, cg, cb] = hexRgb(colour);
    g.addColorStop(0, `rgba(${cr},${cg},${cb},${alpha})`); g.addColorStop(1, `rgba(${cr},${cg},${cb},0)`);
    k.fillStyle = g; k.beginPath(); k.arc(x, y, r, 0, Math.PI * 2); k.fill();
  }

  dab(p, pressure) {
    const a = this.act, t = this.tool, la = a.layer;
    const [x, y] = p;
    const r = this.brushSize(pressure) / 2;
    this.grow(a, x, y, r);
    if (t === 'brush' || t === 'pencil' || t === 'eraser' || t === 'heal') {
      this.dabShape(a.stroke.getContext('2d'), x, y, r, 1, t === 'heal' ? '#ff3b30' : this.fg);
      return;
    }
    if (t === 'airbrush') { this.dabShape(a.stroke.getContext('2d'), x, y, r, this.opt.flow * 0.5, this.fg); return; }
    if (t === 'clone') {
      const d = Math.ceil(r * 2 + 2), tmp = canvas(d, d), tk = tmp.getContext('2d');
      this.dabShape(tk, d / 2, d / 2, r, 1, '#000');
      tk.globalCompositeOperation = 'source-in';
      const src = this.opt.merged ? this.mergedCanvas() : a.beforePx;
      tk.drawImage(src, -(x + this.cloneOff[0] - d / 2), -(y + this.cloneOff[1] - d / 2));
      a.stroke.getContext('2d').drawImage(tmp, x - d / 2, y - d / 2);
      return;
    }
    // smudge, blur and sharpen, dodge and burn: straight on the layer
    const k = la.el.getContext('2d');
    const d = Math.ceil(r * 2 + 2), sx = Math.round(x - d / 2), sy = Math.round(y - d / 2);
    if (sx + d < 0 || sy + d < 0 || sx > this.W || sy > this.H) return;
    const shape = canvas(d, d), sk = shape.getContext('2d');
    this.dabShape(sk, d / 2, d / 2, r, 1, '#000');
    const strength = this.opt.strength;
    if (t === 'smudge') {
      if (!a.pick) { a.pick = canvas(d, d); a.pick.getContext('2d').drawImage(la.el, -sx, -sy); return; }
      const tmp = copyCanvas(a.pick), tk = tmp.getContext('2d');
      tk.globalCompositeOperation = 'destination-in'; tk.drawImage(shape, 0, 0);
      k.globalAlpha = strength; k.drawImage(tmp, sx, sy); k.globalAlpha = 1;
      const pk = a.pick.getContext('2d');
      pk.globalAlpha = 1 - strength * 0.5; pk.drawImage(la.el, sx, sy, d, d, 0, 0, d, d); pk.globalAlpha = 1;
      return;
    }
    const img = k.getImageData(sx, sy, d, d), m = sk.getImageData(0, 0, d, d).data;
    if (t === 'blurbrush') {
      const blurred = new ImageData(new Uint8ClampedArray(img.data), d, d);
      blurCopy(blurred, Math.max(1, r / 4));
      const sharpen = this.opt.blurMode === 'sharpen';
      for (let i = 0; i < img.data.length; i += 4) {
        const w = m[i + 3] / 255 * strength * 0.6;
        for (let c = 0; c < 3; c += 1) img.data[i + c] = sharpen ? img.data[i + c] + (img.data[i + c] - blurred.data[i + c]) * w * 2 : img.data[i + c] + (blurred.data[i + c] - img.data[i + c]) * w;
      }
    } else if (t === 'dodge') {
      const ex = this.opt.exposure * 0.25, burn = this.opt.dodgeMode === 'burn';
      for (let i = 0; i < img.data.length; i += 4) {
        const w = m[i + 3] / 255 * ex;
        for (let c = 0; c < 3; c += 1) img.data[i + c] = burn ? img.data[i + c] * (1 - w) : img.data[i + c] + (255 - img.data[i + c]) * w;
      }
    }
    if (this.sel) {                                   // keep what is outside the selection
      const sm = this.sel.mask.getContext('2d').getImageData(sx, sy, d, d).data, old = k.getImageData(sx, sy, d, d).data;
      for (let i = 0; i < img.data.length; i += 4) { const w = sm[i + 3] / 255; for (let c = 0; c < 4; c += 1) img.data[i + c] = old[i + c] + (img.data[i + c] - old[i + c]) * w; }
    }
    k.putImageData(img, sx, sy);
  }

  mergedCanvas() {
    if (this._merged && this._mergedAt === this.act) return this._merged;
    const c = canvas(this.W, this.H), k = c.getContext('2d');
    for (const la of this.layers) if (la.visible && la.kind === 'raster') { k.globalAlpha = la.opacity; k.drawImage(la === this.act.layer ? this.act.beforePx : la.el, 0, 0); }
    this._merged = c; this._mergedAt = this.act;
    return c;
  }

  // the layer = before + the stroke (through the selection), only where it changed
  renderPaint() {
    const a = this.act, t = this.tool;
    if (!a || !a.dirty || ['smudge', 'blurbrush', 'dodge'].includes(t)) { if (a) a.dirty = null; this.drawUi(); return; }
    const [x0, y0, x1, y1] = [clamp(a.dirty[0], 0, this.W), clamp(a.dirty[1], 0, this.H), clamp(a.dirty[2], 0, this.W), clamp(a.dirty[3], 0, this.H)];
    a.dirty = null;
    const w = x1 - x0, hh = y1 - y0;
    if (w <= 0 || hh <= 0) return;
    const k = a.layer.el.getContext('2d');
    k.save();
    k.beginPath(); k.rect(x0, y0, w, hh); k.clip();
    k.globalCompositeOperation = 'copy';
    k.drawImage(a.beforePx, x0, y0, w, hh, x0, y0, w, hh);
    let stroke = a.stroke;
    if (this.sel && t !== 'heal') {
      const tmp = canvas(w, hh), tk = tmp.getContext('2d');
      tk.drawImage(a.stroke, x0, y0, w, hh, 0, 0, w, hh);
      tk.globalCompositeOperation = 'destination-in';
      tk.drawImage(this.sel.mask, x0, y0, w, hh, 0, 0, w, hh);
      stroke = null;
      k.globalCompositeOperation = t === 'eraser' ? 'destination-out' : 'source-over';
      k.globalAlpha = t === 'heal' ? 0.45 : this.opt.opacity;
      k.drawImage(tmp, x0, y0);
    }
    if (stroke) {
      k.globalCompositeOperation = t === 'eraser' ? 'destination-out' : 'source-over';
      k.globalAlpha = t === 'heal' ? 0.45 : this.opt.opacity;
      k.drawImage(stroke, x0, y0, w, hh, x0, y0, w, hh);
    }
    k.restore();
    this.drawUi();
  }

  endPaint(a = this.act) {
    this.act = null;
    if (!a) return;
    clearInterval(a.timer);
    if (this.tool === 'heal' && a.frame) {             // the painted part filled from what is around it
      const r = this.opt.size * 3;
      const x0 = clamp(Math.floor(a.frame[0] - r), 0, this.W), y0 = clamp(Math.floor(a.frame[1] - r), 0, this.H);
      const x1 = clamp(Math.ceil(a.frame[2] + r), 0, this.W), y1 = clamp(Math.ceil(a.frame[3] + r), 0, this.H);
      const w = x1 - x0, hh = y1 - y0;
      if (w > 1 && hh > 1) {
        const k = a.layer.el.getContext('2d');
        k.globalCompositeOperation = 'copy'; k.globalAlpha = 1;
        k.drawImage(a.beforePx, 0, 0);
        k.globalCompositeOperation = 'source-over';
        const img = k.getImageData(x0, y0, w, hh);
        const md = a.stroke.getContext('2d').getImageData(x0, y0, w, hh).data, mask = new Uint8Array(w * hh);
        for (let j = 0; j < mask.length; j += 1) mask[j] = md[j * 4 + 3] > 40 ? 1 : 0;
        heal(img, mask);
        k.putImageData(img, x0, y0);
      }
    }
    this.busyStroke = false;
    this.pushHistory(TOOL[this.tool].label, a.before, this.snap([a.layer.id]));
    this.drawUi();
  }

  bucket(p) {
    const la = this.target('raster');
    if (p[0] < 0 || p[1] < 0 || p[0] >= this.W || p[1] >= this.H) return;
    this.step('Bucket fill', [la.id], () => {
      const k = la.el.getContext('2d'), img = k.getImageData(0, 0, this.W, this.H);
      const ref = this.opt.merged ? this.sourceData(true) : img;
      const m = colourRegion(ref, p[0], p[1], this.opt.tolerance, this.opt.contiguous);
      const [r, g, b] = hexRgb(this.fg), a = this.opt.opacity, sm = this.sel ? this.sel.mask.getContext('2d').getImageData(0, 0, this.W, this.H).data : null;
      for (let j = 0, i = 0; j < m.length; j += 1, i += 4) {
        if (!m[j]) continue;
        const w = a * (sm ? sm[i + 3] / 255 : 1);
        if (!w) continue;
        img.data[i] += (r - img.data[i]) * w; img.data[i + 1] += (g - img.data[i + 1]) * w; img.data[i + 2] += (b - img.data[i + 2]) * w; img.data[i + 3] += (255 - img.data[i + 3]) * w;
      }
      k.putImageData(img, 0, 0);
    });
  }

  drawGradient(a, shift) {
    let [x1, y1] = a.b;
    if (shift) { const ang = Math.round(Math.atan2(y1 - a.a[1], x1 - a.a[0]) / (Math.PI / 12)) * Math.PI / 12, d = Math.hypot(x1 - a.a[0], y1 - a.a[1]); x1 = a.a[0] + d * Math.cos(ang); y1 = a.a[1] + d * Math.sin(ang); }
    const [fr, fg_, fb] = hexRgb(this.fg), [br, bgc, bb] = hexRgb(this.bg);
    this.throughSelection(a.layer, a.beforePx, (k) => {
      k.globalCompositeOperation = 'source-over'; k.globalAlpha = 1;
      k.clearRect(0, 0, this.W, this.H); k.drawImage(a.beforePx, 0, 0);
      const g = this.opt.gradient === 'radial' ? k.createRadialGradient(a.a[0], a.a[1], 0, a.a[0], a.a[1], Math.max(1, Math.hypot(x1 - a.a[0], y1 - a.a[1])))
        : k.createLinearGradient(a.a[0], a.a[1], x1, y1);
      g.addColorStop(0, `rgba(${fr},${fg_},${fb},1)`);
      g.addColorStop(1, this.opt.gradientTo === 'transparent' ? `rgba(${fr},${fg_},${fb},0)` : `rgba(${br},${bgc},${bb},1)`);
      k.globalAlpha = this.opt.opacity; k.fillStyle = g; k.fillRect(0, 0, this.W, this.H); k.globalAlpha = 1;
    });
    this.drawUi();
  }

  pickColour(p, toBg) {
    if (p[0] < 0 || p[1] < 0 || p[0] >= this.W || p[1] >= this.H) return;
    this.composite({ sketch: true }).then((c) => {
      const d = c.getContext('2d').getImageData(Math.floor(p[0]), Math.floor(p[1]), 1, 1).data;
      const hex = rgbHex(d[0], d[1], d[2]);
      if (toBg) this.bg = hex; else this.fg = hex;
      this.opt.fg = this.fg; this.opt.bg = this.bg; storeOpt(this.opt);
      this.paintWell();
    });
  }

  // ------------------------------------------------------------------ moving pixels
  beginMovePixels(p) {
    const la = this.target('raster');
    if (!la) return;
    const beforePx = copyCanvas(la.el);
    const piece = copyCanvas(la.el), pk = piece.getContext('2d');
    const rest = copyCanvas(la.el), rk = rest.getContext('2d');
    if (this.sel) {
      pk.globalCompositeOperation = 'destination-in'; pk.drawImage(this.sel.mask, 0, 0);
      rk.globalCompositeOperation = 'destination-out'; rk.drawImage(this.sel.mask, 0, 0);
    } else rk.clearRect(0, 0, this.W, this.H);
    this.busyStroke = true;
    this.act = { kind: 'float', layer: la, p, dx: 0, dy: 0, piece, rest, beforePx, before: { meta: this.meta(), w: this.W, h: this.H, px: { [la.id]: beforePx }, active: this.active } };
  }

  drawFloat(a) {
    const k = a.layer.el.getContext('2d');
    k.globalCompositeOperation = 'copy'; k.drawImage(a.rest, 0, 0);
    k.globalCompositeOperation = 'source-over'; k.drawImage(a.piece, a.dx, a.dy);
    this.selOffset = [a.dx, a.dy];
    this.drawUi(); this.drawAnts();
  }

  dropFloat(a) {
    this.busyStroke = false;
    this.selOffset = null;
    if (!a.dx && !a.dy) { this.drawUi(); return; }
    if (this.sel) {                                    // the selection moves with the pixels
      const c = canvas(this.W, this.H); c.getContext('2d').drawImage(this.sel.mask, a.dx, a.dy);
      let path = null;
      if (this.sel.path) { path = new Path2D(); path.addPath(this.sel.path, new DOMMatrix().translate(a.dx, a.dy)); }
      this.sel = { mask: c, path }; this.outline = null;
    }
    this.pushHistory('Move', a.before, this.snap([a.layer.id]));
    this.drawAnts();
  }

  // ------------------------------------------------------------------ the whole picture: crop, rotate, flip, size
  transformAll(label, newW, newH, drawRaster, vectorMatrix) {
    this.step(label, 'all', () => {
      for (const la of this.layers) {
        if (la.kind === 'raster') {
          const c = canvas(newW, newH), k = c.getContext('2d');
          drawRaster(k, la.el);
          la.el = c;
        } else if (vectorMatrix) for (const el of this.objs(la)) this.transformEl(el, vectorMatrix);
      }
      this.info.width = newW; this.info.height = newH;
    });
    this.sel = null; this.outline = null; this.cropBox = null;
    this.layout();
    this.fit();
    this.renderSide(); this.renderOpts();
  }

  crop(box) {
    const [x0, y0, x1, y1] = box.map(Math.round);
    if (x1 - x0 < 1 || y1 - y0 < 1) return;
    this.transformAll('Crop', x1 - x0, y1 - y0, (k, src) => k.drawImage(src, -x0, -y0), new DOMMatrix().translate(-x0, -y0));
  }

  cropToSelection() {
    if (!this.sel) return;
    const b = this.maskBounds(this.sel.mask);
    if (b) this.crop(b);
  }

  trim() {                    // cut away the transparent edges
    const c = canvas(this.W, this.H); const k = c.getContext('2d');
    for (const la of this.layers) if (la.visible && la.kind === 'raster') k.drawImage(la.el, 0, 0);
    const b = this.maskBounds(c);
    if (b) this.crop(b);
  }

  maskBounds(c) {
    const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
    let x0 = c.width, y0 = c.height, x1 = -1, y1 = -1;
    for (let y = 0; y < c.height; y += 1) for (let x = 0; x < c.width; x += 1) if (d[(y * c.width + x) * 4 + 3] > 8) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
    return x1 < 0 ? null : [x0, y0, x1 + 1, y1 + 1];
  }

  rotate(deg) {
    const W = this.W, H = this.H, turn = deg % 180 !== 0;
    const nw = turn ? H : W, nh = turn ? W : H;
    const m = deg === 90 ? new DOMMatrix([0, 1, -1, 0, H, 0]) : deg === 270 ? new DOMMatrix([0, -1, 1, 0, 0, W]) : new DOMMatrix([-1, 0, 0, -1, W, H]);
    this.transformAll('Rotate', nw, nh, (k, src) => { k.setTransform(m); k.drawImage(src, 0, 0); }, m);
  }

  flip(horizontal) {
    const m = horizontal ? new DOMMatrix([-1, 0, 0, 1, this.W, 0]) : new DOMMatrix([1, 0, 0, -1, 0, this.H]);
    this.transformAll(horizontal ? 'Flip horizontally' : 'Flip vertically', this.W, this.H, (k, src) => { k.setTransform(m); k.drawImage(src, 0, 0); }, m);
  }

  scaleImage(nw, nh) {
    const sx = nw / this.W, sy = nh / this.H;
    this.transformAll('Scale the picture', nw, nh, (k, src) => { k.imageSmoothingQuality = 'high'; k.drawImage(src, 0, 0, nw, nh); }, new DOMMatrix().scale(sx, sy));
  }

  canvasSize(nw, nh, ax, ay) {
    const dx = Math.round((nw - this.W) * ax), dy = Math.round((nh - this.H) * ay);
    this.transformAll('Canvas size', nw, nh, (k, src) => k.drawImage(src, dx, dy), new DOMMatrix().translate(dx, dy));
  }

  // transform of the active layer (or of the selection): scale, rotate, flip
  transformLayer({ scale = 1, angle = 0, flipH = false, flipV = false, skewX = 0, skewY = 0, dx = 0, dy = 0 }) {
    const la = this.layer();
    if (!la) return;
    if (scale > 10) scale /= 100;
    const cx = this.W / 2, cy = this.H / 2;
    const m = new DOMMatrix().translate(+dx || 0, +dy || 0).translate(cx, cy).rotate(+angle || 0).skewX(+skewX || 0).skewY(+skewY || 0).scale(flipH ? -scale : scale, flipV ? -scale : scale).translate(-cx, -cy);
    if (la.kind !== 'raster') { this.step('Transform', [], () => { for (const el of this.picked.length ? this.picked : this.objs(la)) this.transformEl(el, m); }); this.drawUi(); return; }
    this.step('Transform', [la.id], () => {
      const before = copyCanvas(la.el), k = la.el.getContext('2d');
      if (this.sel) {
        const piece = copyCanvas(before), pk = piece.getContext('2d');
        pk.globalCompositeOperation = 'destination-in'; pk.drawImage(this.sel.mask, 0, 0);
        const b = this.maskBounds(this.sel.mask) || [0, 0, this.W, this.H], sc = [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2];
        const m2 = new DOMMatrix().translate(+dx || 0, +dy || 0).translate(sc[0], sc[1]).rotate(+angle || 0).skewX(+skewX || 0).skewY(+skewY || 0).scale(flipH ? -scale : scale, flipV ? -scale : scale).translate(-sc[0], -sc[1]);
        k.globalCompositeOperation = 'destination-out'; k.drawImage(this.sel.mask, 0, 0);
        k.globalCompositeOperation = 'source-over'; k.setTransform(m2); k.drawImage(piece, 0, 0); k.setTransform(1, 0, 0, 1, 0, 0);
        this.sel = null; this.outline = null;
      } else { k.clearRect(0, 0, this.W, this.H); k.setTransform(m); k.imageSmoothingQuality = 'high'; k.drawImage(before, 0, 0); k.setTransform(1, 0, 0, 1, 0, 0); }
    });
    this.drawAnts();
  }

  // ------------------------------------------------------------------ adjustments and filters, with a live preview
  async liveEdit(kind, spec) {
    const la = this.target('raster');
    if (!la) return;
    const [key, title, params] = spec;
    const p = Object.fromEntries(params.map((x) => [x[0], x[2] === 'colour' ? x[3] : x[2] === 'choice' ? x[4] : x[5]]));
    if (key === 'tocolour') p.colour = '#ffffff';
    if (kind === 'filter') this.lastSpec = { kind, spec, params: p };
    const base = copyCanvas(la.el), before = { meta: this.meta(), w: this.W, h: this.H, px: { [la.id]: base }, active: this.active };
    // a preview on a smaller copy when the picture is large, the full size when applied
    const big = this.W * this.H > (kind === 'filter' ? 2.5e6 : 9e6);
    let queued = false;
    const run = (full) => {
      const src = base.getContext('2d').getImageData(0, 0, this.W, this.H);
      const out = kind === 'adjust' ? (spec[3](src.data, p, src), src) : (spec[3](src, p) || src);
      const tmp = canvas(this.W, this.H); tmp.getContext('2d').putImageData(out, 0, 0);
      this.throughSelection(la, base, (k) => { k.globalCompositeOperation = 'copy'; k.drawImage(tmp, 0, 0); k.globalCompositeOperation = 'source-over'; });
      void full;
    };
    const preview = () => { if (queued) return; queued = true; requestAnimationFrame(() => { queued = false; if (!big) run(false); }); };
    const rows = params.map(([name, label, min, max, stepv, def]) => {
      if (min === 'colour') {
        return h('label', { class: 'ie-slider' }, h('span', {}, label), h('input', { type: 'color', value: max, 'aria-label': label, oninput: (e) => { p[name] = e.target.value; preview(); } }));
      }
      if (min === 'choice') {
        return h('label', { class: 'ie-slider' }, h('span', {}, label), h('select', { 'aria-label': label, onchange: (e) => { p[name] = e.target.value; preview(); } },
          max.map(([v, l]) => h('option', { value: v, selected: v === stepv }, l))));
      }
      const val = h('span', { class: 'ie-val' }, String(def));
      const input = h('input', { type: 'range', min, max, step: stepv, value: def, 'aria-label': label,
        oninput: (e) => { p[name] = +e.target.value; val.textContent = String(+e.target.value); preview(); } });
      return h('label', { class: 'ie-slider' }, h('span', {}, label), input, val);
    });
    if (key === 'tocolour') {
      const col = h('input', { type: 'color', value: '#ffffff', oninput: (e) => { p.colour = e.target.value; preview(); } });
      rows.unshift(h('label', { class: 'ie-slider' }, h('span', {}, 'Colour'), col, button('Pick it on the picture', { icon: 'eyedropper', iconOnly: true, kind: 'ghost small',
        onclick: () => { this.pickOnce = (hex) => { col.value = hex; p.colour = hex; preview(); }; toast('Click the colour on the picture'); } })));
    }
    if (key === 'curves') rows.unshift(this.curveBox(p, preview));
    if (big) rows.push(h('p', { class: 'muted small-text' }, 'A large picture: press Preview to see it.'), button('Preview', { kind: 'small', onclick: () => run(false) }));
    else preview();
    const box = h('div', { class: 'ie-live' }, h('div', { class: 'ie-live-head' }, h('strong', {}, title), this.sel ? h('span', { class: 'muted small-text' }, 'in the selection') : null), rows,
      h('div', { class: 'row' }, button('Cancel', { kind: 'small', onclick: () => { const k = la.el.getContext('2d'); k.globalCompositeOperation = 'copy'; k.drawImage(base, 0, 0); k.globalCompositeOperation = 'source-over'; done(); } }),
        button('Apply', { kind: 'primary small', onclick: () => { run(true); this.pushHistory(title, before, this.snap([la.id])); done(); } })));
    const host = this.sideEl.querySelector('.ie-live-host');
    const done = () => { box.remove(); this.liveOpen = null; };
    if (this.liveOpen) this.liveOpen();
    this.liveOpen = () => { const k = la.el.getContext('2d'); k.globalCompositeOperation = 'copy'; k.drawImage(base, 0, 0); k.globalCompositeOperation = 'source-over'; box.remove(); };
    if (host) put(host, box); else popover(this.toolsEl, box);
  }

  curveBox(p, preview) {
    const size = 200, cv = h('canvas', { width: size, height: size, class: 'ie-curve', 'aria-label': 'Curve' });
    p.points = [[0, 0], [255, 255]];
    const draw = () => {
      const k = cv.getContext('2d'); k.clearRect(0, 0, size, size);
      k.strokeStyle = 'rgba(128,128,128,.35)'; for (let i = 1; i < 4; i += 1) { k.beginPath(); k.moveTo(i * size / 4, 0); k.lineTo(i * size / 4, size); k.moveTo(0, i * size / 4); k.lineTo(size, i * size / 4); k.stroke(); }
      const t = curveLut(p.points);
      k.strokeStyle = k.fillStyle = getComputedStyle(cv).color || '#333'; k.lineWidth = 2; k.beginPath();
      for (let x = 0; x < 256; x += 1) { const X = x / 255 * size, Y = size - t[x] / 255 * size; if (x) k.lineTo(X, Y); else k.moveTo(X, Y); }
      k.stroke();
      for (const [x, y] of p.points) { k.beginPath(); k.arc(x / 255 * size, size - y / 255 * size, 4, 0, Math.PI * 2); k.fill(); }
    };
    let drag = -1;
    const at = (e) => { const r = cv.getBoundingClientRect(); return [clamp((e.clientX - r.left) / r.width * 255), clamp(255 - (e.clientY - r.top) / r.height * 255)]; };
    cv.addEventListener('pointerdown', (e) => {
      cv.setPointerCapture(e.pointerId);
      const q = at(e);
      drag = p.points.findIndex(([x, y]) => Math.hypot(x - q[0], y - q[1]) < 14);
      if (drag < 0) { p.points.push(q); drag = p.points.length - 1; }
      draw(); preview();
    });
    cv.addEventListener('pointermove', (e) => { if (drag < 0) return; p.points[drag] = at(e); draw(); preview(); });
    cv.addEventListener('pointerup', () => { drag = -1; });
    cv.addEventListener('dblclick', (e) => { const q = at(e); const i = p.points.findIndex(([x, y]) => Math.hypot(x - q[0], y - q[1]) < 14); if (i > 0 && i < p.points.length - 1) { p.points.splice(i, 1); draw(); preview(); } });
    draw();
    return h('div', {}, cv, h('p', { class: 'muted small-text' }, 'Drag the curve; double-click a point to remove it.'));
  }

  // ------------------------------------------------------------------ shapes
  style() {
    const o = this.opt;
    return { fill: o.fillOn ? o.fill : 'none', stroke: o.strokeOn ? o.stroke : 'none', width: o.width, dash: o.dash, opacity: o.opacityShape };
  }

  styleAttrs(st = this.style()) {
    return `fill="${st.fill}" stroke="${st.stroke}" stroke-width="${st.width}" stroke-linejoin="round" stroke-linecap="round"${st.dash ? ` stroke-dasharray="${st.dash}"` : ''}${st.opacity < 1 ? ` opacity="${st.opacity}"` : ''}`;
  }

  addSvg(la, markup) {
    const g = document.createElementNS(SVGNS, 'g');
    g.innerHTML = markup;
    const els = [...g.children];
    for (const el of els) { if (!el.dataset.id) el.dataset.id = uid(); la.el.append(el); }
    return els;
  }

  makeShape(a, shift) {
    const t = this.tool, la = this.target('vector');
    let [x0, y0] = a.a, [x1, y1] = a.b;
    if (Math.hypot(x1 - x0, y1 - y0) * this.z < 3) { this.drawUi(); return; }
    let markup = '';
    if (t === 'shape-rect' || t === 'shape-ellipse') {
      if (shift) [x1, y1] = this.square(a.a, a.b);
      const [bx0, by0, bx1, by1] = this.box([x0, y0], [x1, y1], false);
      markup = t === 'shape-rect'
        ? `<rect x="${r2(bx0)}" y="${r2(by0)}" width="${r2(bx1 - bx0)}" height="${r2(by1 - by0)}"${this.opt.radius ? ` rx="${this.opt.radius}"` : ''} ${this.styleAttrs()}/>`
        : `<ellipse cx="${r2((bx0 + bx1) / 2)}" cy="${r2((by0 + by1) / 2)}" rx="${r2((bx1 - bx0) / 2)}" ry="${r2((by1 - by0) / 2)}" ${this.styleAttrs()}/>`;
    } else if (t === 'shape-polygon') {
      const rr = Math.hypot(x1 - x0, y1 - y0), rot = Math.atan2(y1 - y0, x1 - x0);
      markup = `<polygon points="${polygonPoints(x0, y0, rr, Math.max(3, this.opt.sides), this.opt.star, this.opt.inner, rot)}" ${this.styleAttrs()}/>`;
    } else {
      if (shift) { const ang = Math.round(Math.atan2(y1 - y0, x1 - x0) / (Math.PI / 12)) * Math.PI / 12, d = Math.hypot(x1 - x0, y1 - y0); x1 = x0 + d * Math.cos(ang); y1 = y0 + d * Math.sin(ang); }
      const st = this.style(); if (st.stroke === 'none') st.stroke = this.opt.stroke;
      markup = t === 'arrow' ? arrowSvg(x0, y0, x1, y1, st, this.opt.bothHeads) : `<line x1="${r2(x0)}" y1="${r2(y0)}" x2="${r2(x1)}" y2="${r2(y1)}" ${this.styleAttrs({ ...st, fill: 'none' })}/>`;
    }
    this.step(TOOL[t].label, [], () => { this.picked = this.addSvg(la, markup); });
    this.drawUi();
  }

  makeFree(a) {
    const la = a.layer;
    if (a.pts.length < 2) { a.pts.push([a.pts[0][0] + 0.5, a.pts[0][1] + 0.5]); }
    const d = smoothPath(a.pts, Math.max(0.6, 1.2 / this.z));
    const sketch = la.kind === 'sketch';
    const st = sketch ? { stroke: this.opt.sketchColour, width: this.opt.sketchWidth } : { stroke: this.opt.strokeOn ? this.opt.stroke : this.fg, width: this.opt.width };
    const markup = `<path d="${d}" fill="none" stroke="${st.stroke}" stroke-width="${st.width}" stroke-linecap="round" stroke-linejoin="round"${!sketch && this.opt.dash ? ` stroke-dasharray="${this.opt.dash}"` : ''}/>`;
    this.step(sketch ? 'Sketch' : 'Freehand line', [], () => { const els = this.addSvg(la, markup); if (!sketch) this.picked = els; });
    this.drawUi();
  }

  // the pen: click for a corner, click and drag for a curve; click the first point (or Enter, double-click) to finish
  penClick(p) {
    const la = this.target('vector');
    if (!this.pen) this.pen = { layer: la, nodes: [] };
    const first = this.pen.nodes[0];
    if (first && this.pen.nodes.length > 2 && Math.hypot(first.p[0] - p[0], first.p[1] - p[1]) * this.z < 10) { this.pen.closed = true; this.finishPen(); return; }
    const node = { p, c1: null, c2: null };
    this.pen.nodes.push(node);
    this.act = { kind: 'pen-handle', node };
    this.renderOpts();
    this.drawUi();
  }

  penPath(nodes, closed) {
    let d = `M${r2(nodes[0].p[0])} ${r2(nodes[0].p[1])}`;
    const seg = (a, b) => {
      const c1 = a.c2 || a.p, c2 = b.c1 || b.p;
      d += a.c2 || b.c1 ? ` C${r2(c1[0])} ${r2(c1[1])} ${r2(c2[0])} ${r2(c2[1])} ${r2(b.p[0])} ${r2(b.p[1])}` : ` L${r2(b.p[0])} ${r2(b.p[1])}`;
    };
    for (let i = 1; i < nodes.length; i += 1) seg(nodes[i - 1], nodes[i]);
    if (closed) { seg(nodes[nodes.length - 1], nodes[0]); d += ' Z'; }
    return d;
  }

  finishPen() {
    const pen = this.pen;
    this.pen = null; this.act = null;
    if (!pen || pen.nodes.length < 2) { this.drawUi(); this.renderOpts(); return; }
    const st = this.style();
    const markup = `<path d="${this.penPath(pen.nodes, pen.closed)}" ${this.styleAttrs({ ...st, fill: pen.closed ? st.fill : 'none', stroke: st.stroke === 'none' && !pen.closed ? this.opt.stroke : st.stroke })}/>`;
    this.step('Pen', [], () => { this.picked = this.addSvg(pen.layer, markup); });
    this.renderOpts();
    this.drawUi();
  }

  // ------------------------------------------------------------------ text
  editText(el, p) {
    if (this.textBox) this.textBox.blur();
    const la = el ? this.layers.find((l) => l.el.contains(el)) : this.target(this.layer() && this.layer().kind === 'sketch' ? 'sketch' : 'vector');
    if (!la) return;
    const o = this.opt;
    const size = el ? +(el.getAttribute('font-size') || o.fontSize) : (la.kind === 'sketch' ? 28 : o.fontSize);
    const colour = el ? el.getAttribute('fill') || '#000' : (la.kind === 'sketch' ? o.sketchColour : o.strokeOn && !o.fillOn ? o.stroke : o.fillOn ? o.fill : this.fg);
    const start = el ? [+(el.getAttribute('x') || 0), +(el.getAttribute('y') || 0) - size * 0.8] : p;
    const lines = el ? [...el.querySelectorAll('tspan')].map((t) => t.textContent) : [];
    if (el && !lines.length) lines.push(el.textContent);
    const [sx, sy] = this.toScreen(...start);
    const ta = h('textarea', { class: 'ie-textedit', spellcheck: 'true', value: lines.join('\n'),
      style: { left: sx + 'px', top: sy + 'px', fontSize: size * this.z + 'px', color: colour, fontFamily: el ? el.getAttribute('font-family') || o.font : o.font,
        fontWeight: (el ? el.getAttribute('font-weight') : o.bold ? 'bold' : '') || '', fontStyle: (el ? el.getAttribute('font-style') : o.italic ? 'italic' : '') || '' } });
    ta.value = lines.join('\n');
    if (el) el.style.visibility = 'hidden';
    const commit = () => {
      if (!this.textBox) return;
      this.textBox = null;
      const text = ta.value.replace(/\s+$/, '');
      ta.remove();
      if (el) el.style.visibility = '';
      const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
      const x = r2(start[0]), y = r2(start[1] + size * 0.8);
      const body = text.split('\n').map((l, i) => `<tspan x="${x}" dy="${i ? '1.2em' : '0'}">${esc(l) || ' '}</tspan>`).join('');
      if (!text) { if (el) this.step('Delete text', [], () => el.remove()); this.drawUi(); return; }
      if (el) { this.step('Edit text', [], () => { el.innerHTML = body; }); this.picked = [el]; }
      else {
        const markup = `<text x="${x}" y="${y}" font-family="${o.font.replace(/"/g, "'")}" font-size="${size}" fill="${colour}"${o.bold ? ' font-weight="bold"' : ''}${o.italic ? ' font-style="italic"' : ''}>${body}</text>`;
        this.step('Text', [], () => { this.picked = this.addSvg(la, markup); });
      }
      this.renderOpts();
      this.drawUi();
      this.renderSide();
    };
    ta.addEventListener('blur', commit);
    ta.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Escape' || (e.key === 'Enter' && (e.ctrlKey || e.metaKey))) { e.preventDefault(); ta.blur(); } });
    ta.addEventListener('input', () => { ta.style.height = 'auto'; ta.style.height = ta.scrollHeight + 'px'; ta.style.width = 'auto'; ta.style.width = Math.max(60, ta.scrollWidth + 8) + 'px'; });
    this.viewport.append(ta);
    this.textBox = ta;
    setTimeout(() => { ta.focus(); ta.dispatchEvent(new Event('input')); }, 0);
  }

  async formula(latex) {
    const src = h('textarea', { rows: 3, placeholder: 'E = mc^2   or   \\int_0^\\infty e^{-x^2}\\,dx = \\frac{\\sqrt\\pi}{2}' });
    const res = latex || await dialog('Insert a formula', h('label', { class: 'field' }, h('span', {}, 'LaTeX (without $)'), src), [{ label: 'Cancel' }, { label: 'Insert', kind: 'primary', value: () => src.value }]);
    if (!res || res === 'Cancel' || !String(res).trim()) return;
    try {
      const r = await api.post('/api/v1/docs/formula', { source: String(res).trim(), color: this.opt.strokeOn ? this.opt.stroke : this.fg, width_pt: 600, align: 'left' });
      if (!r.svg) throw new Error(r.error || 'the formula could not be made');
      const url = 'data:image/svg+xml;base64,' + btoa(unescape(encodeURIComponent(r.svg)));
      const k = (this.opt.fontSize / 12) * 1.33, w = (r.w || 100) * k, hh = (r.h || 30) * k;
      const la = this.target('vector');
      const x = (this.W - w) / 2, y = (this.H - hh) / 2;
      this.step('Formula', [], () => { this.picked = this.addSvg(la, `<image x="${r2(x)}" y="${r2(y)}" width="${r2(w)}" height="${r2(hh)}" href="${url}" data-latex="${String(res).trim().replace(/"/g, '&quot;')}"/>`); });
      this.setTool('objects');
    } catch (e) { toast(e.message, 'error'); }
  }

  // ------------------------------------------------------------------ selecting and changing shapes
  // the shape under the pointer: the one drawn there, else (a thin line, a small mark) the smallest whose frame,
  // with a margin of a few pixels on the screen, holds the point — so every old shape can be picked again
  objectAt(e) {
    const ok = (el) => el && el.getAttribute('visibility') !== 'hidden' && !el.dataset.locked && el.tagName.toLowerCase() !== 'defs';
    const topOf = (el) => {
      const la = this.layers.find((l) => l.kind !== 'raster' && l.el.contains(el) && l.el !== el && l.visible && !l.locked);
      if (!la) return null;
      let top = el;
      while (top.parentNode && top.parentNode !== la.el) top = top.parentNode;
      return top.parentNode === la.el && ok(top) ? top : null;
    };
    for (const el of document.elementsFromPoint(e.clientX, e.clientY)) {
      if (!this.world.contains(el)) continue;
      const t = topOf(el);
      if (t) return t;
    }
    const [x, y] = this.toImage(e), m = 7 / this.z;
    let best = null, area = Infinity;
    for (const la of [...this.layers].reverse()) {
      if (la.kind === 'raster' || !la.visible || la.locked) continue;
      for (const el of [...la.el.children].reverse()) {
        if (!ok(el)) continue;
        const b = this.bboxOf([el]);
        if (!b || x < b[0] - m || x > b[2] + m || y < b[1] - m || y > b[3] + m) continue;
        const a = Math.max(1, (b[2] - b[0]) * (b[3] - b[1]));
        if (a < area) { best = el; area = a; }
      }
      if (best) return best;
    }
    return null;
  }

  layerOf(el) { return this.layers.find((l) => l.el === el.parentNode); }

  bboxOf(els) {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    const wr = this.world.getBoundingClientRect();
    for (const el of els) {
      const r = el.getBoundingClientRect();
      if (!r.width && !r.height) continue;
      x0 = Math.min(x0, (r.left - wr.left) / this.z); y0 = Math.min(y0, (r.top - wr.top) / this.z);
      x1 = Math.max(x1, (r.right - wr.left) / this.z); y1 = Math.max(y1, (r.bottom - wr.top) / this.z);
    }
    return x1 < x0 ? null : [x0, y0, x1, y1];
  }

  matrixOf(el) {
    const t = el.transform && el.transform.baseVal && el.transform.baseVal.consolidate && el.transform.baseVal.consolidate();
    const m = t ? t.matrix : null;
    return m ? new DOMMatrix([m.a, m.b, m.c, m.d, m.e, m.f]) : new DOMMatrix();
  }

  setMatrix(el, m) {
    if (m.isIdentity) el.removeAttribute('transform');
    else el.setAttribute('transform', `matrix(${[m.a, m.b, m.c, m.d, m.e, m.f].map((v) => Math.round(v * 10000) / 10000).join(' ')})`);
  }

  transformEl(el, m) { this.setMatrix(el, m.multiply(this.matrixOf(el))); }

  beginObjects(p, e, moveOnly) {
    const handle = e.target && e.target.dataset && e.target.dataset.handle;
    if (handle && this.picked.length) {
      const bb = this.bboxOf(this.picked);
      const starts = this.picked.map((el) => this.matrixOf(el));
      const before = this.snap([]);
      if (handle === 'rot') { const c = [(bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2]; this.act = { kind: 'objects-rotate', c, a0: Math.atan2(p[1] - c[1], p[0] - c[0]), starts, before }; return; }
      const ax = handle.includes('w') ? bb[2] : handle.includes('e') ? bb[0] : (bb[0] + bb[2]) / 2;
      const ay = handle.includes('n') ? bb[3] : handle.includes('s') ? bb[1] : (bb[1] + bb[3]) / 2;
      this.act = { kind: 'objects-scale', handle, anchor: [ax, ay], bb, p0: p, starts, before };
      return;
    }
    const el = this.objectAt(e);
    if (el) {
      if (e.shiftKey) { this.picked = this.picked.includes(el) ? this.picked.filter((x) => x !== el) : [...this.picked, el]; }
      else if (!this.picked.includes(el)) this.picked = [el];
      const la = this.layerOf(el);
      if (la && la.id !== this.active) { this.active = la.id; this.renderSide(); }
      this.act = { kind: 'objects-move', p0: p, starts: this.picked.map((x) => this.matrixOf(x)), before: this.snap([]), moved: false };
      this.renderOpts(); this.drawUi();
      return;
    }
    if (moveOnly && this.picked.length) { this.act = { kind: 'objects-move', p0: p, starts: this.picked.map((x) => this.matrixOf(x)), before: this.snap([]) }; return; }
    if (!e.shiftKey) this.picked = [];
    this.act = { kind: 'band', a: p, b: p, add: e.shiftKey };
    this.renderOpts(); this.drawUi();
  }

  dragObjects(p, e) {
    const a = this.act;
    if (a.kind === 'band') { a.b = p; this.drawUi(); return; }
    if (a.kind === 'objects-move') {
      let dx = p[0] - a.p0[0], dy = p[1] - a.p0[1];
      if (e.shiftKey) { if (Math.abs(dx) > Math.abs(dy)) dy = 0; else dx = 0; }
      a.moved = a.moved || Math.hypot(dx, dy) * this.z > 1;
      const m = new DOMMatrix().translate(dx, dy);
      this.picked.forEach((el, i) => this.setMatrix(el, m.multiply(a.starts[i])));
    } else if (a.kind === 'objects-scale') {
      const [ax, ay] = a.anchor, bb = a.bb, hd = a.handle;
      const w0 = bb[2] - bb[0] || 1, h0 = bb[3] - bb[1] || 1;
      let sx = hd.includes('e') ? (p[0] - ax) / w0 : hd.includes('w') ? (ax - p[0]) / w0 : 1;
      let sy = hd.includes('s') ? (p[1] - ay) / h0 : hd.includes('n') ? (ay - p[1]) / h0 : 1;
      if (e.shiftKey || (hd.length === 2 && !e.altKey && this.picked.some((x) => ['text', 'image'].includes(x.tagName.toLowerCase())))) { const s = Math.max(Math.abs(sx), Math.abs(sy)); sx = Math.sign(sx || 1) * s; sy = Math.sign(sy || 1) * s; }
      if (hd.length === 1 && 'ns'.includes(hd)) sx = 1;
      if (hd.length === 1 && 'ew'.includes(hd)) sy = 1;
      const m = new DOMMatrix().translate(ax, ay).scale(sx || 0.001, sy || 0.001).translate(-ax, -ay);
      this.picked.forEach((el, i) => this.setMatrix(el, m.multiply(a.starts[i])));
    } else if (a.kind === 'objects-rotate') {
      let ang = (Math.atan2(p[1] - a.c[1], p[0] - a.c[0]) - a.a0) * 180 / Math.PI;
      if (e.shiftKey) ang = Math.round(ang / 15) * 15;
      const m = new DOMMatrix().translate(a.c[0], a.c[1]).rotate(ang).translate(-a.c[0], -a.c[1]);
      this.picked.forEach((el, i) => this.setMatrix(el, m.multiply(a.starts[i])));
    }
    this.drawUi();
  }

  endObjects(a) {
    if (a.kind === 'band') {
      const [x0, y0, x1, y1] = this.box(a.a, a.b, false);
      if (x1 - x0 > 1 || y1 - y0 > 1) {
        const hit = [];
        for (const la of this.layers) if (la.kind !== 'raster' && la.visible && !la.locked) for (const el of this.objs(la)) {
          if (el.getAttribute('visibility') === 'hidden' || el.dataset.locked) continue;
          const b = this.bboxOf([el]); if (b && b[0] < x1 && b[2] > x0 && b[1] < y1 && b[3] > y0) hit.push(el);
        }
        this.picked = a.add ? [...new Set([...this.picked, ...hit])] : hit;
      }
      this.renderOpts(); this.drawUi(); return;
    }
    if (a.kind === 'objects-move' && !a.moved) { this.drawUi(); return; }
    this.pushHistory({ 'objects-move': 'Move', 'objects-scale': 'Scale', 'objects-rotate': 'Rotate' }[a.kind], a.before, this.snap([]));
    this.drawUi();
  }

  deleteObjects() {
    if (!this.picked.length) return;
    const els = this.picked;
    this.step('Delete', [], () => { els.forEach((el) => el.remove()); });
    this.picked = []; this.renderOpts(); this.drawUi(); this.renderSide();
  }

  duplicateObjects() {
    if (!this.picked.length) return;
    this.step('Duplicate', [], () => {
      this.picked = this.picked.map((el) => { const c = el.cloneNode(true); c.dataset.id = uid(); el.after(c); this.transformEl(c, new DOMMatrix().translate(10, 10)); return c; });
    });
    this.drawUi();
  }

  order(where) {
    if (!this.picked.length) return;
    this.step('Order', [], () => {
      for (const el of where === 'up' || where === 'bottom' ? [...this.picked].reverse() : this.picked) {
        const p = el.parentNode;
        if (where === 'top') p.append(el);
        else if (where === 'bottom') p.prepend(el);
        else if (where === 'up' && el.nextElementSibling) el.nextElementSibling.after(el);
        else if (where === 'down' && el.previousElementSibling) el.previousElementSibling.before(el);
      }
    });
    this.drawUi();
  }

  group() {
    if (this.picked.length < 2) return;
    const parent = this.picked[0].parentNode;
    this.step('Group', [], () => {
      const g = document.createElementNS(SVGNS, 'g'); g.dataset.id = uid();
      const ordered = [...parent.children].filter((c) => this.picked.includes(c));
      ordered[ordered.length - 1].after(g);
      for (const el of ordered) g.append(el);
      this.picked = [g];
    });
    this.drawUi();
  }

  ungroup() {
    const groups = this.picked.filter((el) => el.tagName.toLowerCase() === 'g' && !el.dataset.kind);
    if (!groups.length) return;
    this.step('Ungroup', [], () => {
      const out = [];
      for (const g of groups) {
        const m = this.matrixOf(g);
        for (const c of [...g.children]) { this.setMatrix(c, m.multiply(this.matrixOf(c))); if (!c.dataset.id) c.dataset.id = uid(); g.before(c); out.push(c); }
        g.remove();
      }
      this.picked = out;
    });
    this.drawUi();
  }

  align(how) {
    const els = this.picked;
    if (!els.length) return;
    const all = els.length > 1 ? this.bboxOf(els) : [0, 0, this.W, this.H];
    this.step('Align', [], () => {
      if (how === 'dist-h' || how === 'dist-v') {
        const i0 = how === 'dist-h' ? 0 : 1, i1 = i0 + 2;
        const items = els.map((el) => ({ el, b: this.bboxOf([el]) })).filter((x) => x.b).sort((a, b) => a.b[i0] - b.b[i0]);
        if (items.length < 3) return;
        const total = items.reduce((s, x) => s + (x.b[i1] - x.b[i0]), 0), span = items[items.length - 1].b[i1] - items[0].b[i0], gap = (span - total) / (items.length - 1);
        let at = items[0].b[i0];
        for (const x of items) { const d = at - x.b[i0]; this.transformEl(x.el, how === 'dist-h' ? new DOMMatrix().translate(d, 0) : new DOMMatrix().translate(0, d)); at += x.b[i1] - x.b[i0] + gap; }
        return;
      }
      for (const el of els) {
        const b = this.bboxOf([el]);
        if (!b) continue;
        const dx = { left: all[0] - b[0], center: (all[0] + all[2]) / 2 - (b[0] + b[2]) / 2, right: all[2] - b[2] }[how] || 0;
        const dy = { top: all[1] - b[1], middle: (all[1] + all[3]) / 2 - (b[1] + b[3]) / 2, bottom: all[3] - b[3] }[how] || 0;
        this.transformEl(el, new DOMMatrix().translate(dx, dy));
      }
    });
    this.drawUi();
  }

  flipObjects(horizontal) {
    const bb = this.bboxOf(this.picked);
    if (!bb) return;
    const cx = (bb[0] + bb[2]) / 2, cy = (bb[1] + bb[3]) / 2;
    const m = new DOMMatrix().translate(cx, cy).scale(horizontal ? -1 : 1, horizontal ? 1 : -1).translate(-cx, -cy);
    this.step('Flip', [], () => this.picked.forEach((el) => this.transformEl(el, m)));
    this.drawUi();
  }

  applyStyle(key, value) {
    if (!this.picked.length) return;
    this.step('Style', [], () => {
      for (const el of this.picked) {
        const all = el.tagName.toLowerCase() === 'g' ? [...el.querySelectorAll('*')] : [el];
        for (const x of all) {
          const tag = x.tagName.toLowerCase();
          if (key === 'fill' && tag !== 'line' && !(x.parentNode && x.parentNode.dataset && x.parentNode.dataset.kind === 'arrow' && tag === 'line')) {
            if (tag === 'polygon' && x.parentNode.dataset.kind === 'arrow') continue;
            if (tag === 'tspan') continue;
            x.setAttribute('fill', value);
          } else if (key === 'stroke') {
            if (x.parentNode.dataset && x.parentNode.dataset.kind === 'arrow' && tag === 'polygon') x.setAttribute('fill', value);
            else if (tag !== 'text' && tag !== 'tspan') x.setAttribute('stroke', value);
          } else if (key === 'stroke-width' || key === 'stroke-dasharray') {
            if (tag === 'text' || tag === 'tspan' || tag === 'polygon' && x.parentNode.dataset.kind === 'arrow') continue;
            if (value) x.setAttribute(key, value); else x.removeAttribute(key);
          } else if (['font-family', 'font-size', 'font-weight', 'font-style'].includes(key) && tag === 'text') {
            if (value) x.setAttribute(key, value); else x.removeAttribute(key);
          }
        }
        if (key === 'opacity') { if (+value < 1) el.setAttribute('opacity', value); else el.removeAttribute('opacity'); }
      }
    });
    this.drawUi();
  }

  toPath() {
    const els = this.picked.filter((el) => ['rect', 'circle', 'ellipse', 'line', 'polyline', 'polygon'].includes(el.tagName.toLowerCase()));
    if (!els.length) return;
    this.step('To path', [], () => {
      this.picked = this.picked.map((el) => {
        if (!els.includes(el)) return el;
        const p = document.createElementNS(SVGNS, 'path');
        p.setAttribute('d', shapeToPath(el));
        for (const a of el.attributes) if (!['x', 'y', 'width', 'height', 'rx', 'ry', 'cx', 'cy', 'r', 'x1', 'y1', 'x2', 'y2', 'points'].includes(a.name)) p.setAttribute(a.name, a.value);
        el.replaceWith(p);
        return p;
      });
    });
    this.drawUi();
  }

  // ------------------------------------------------------------------ the node tool
  nodesOf(el) {
    const tag = el.tagName.toLowerCase();
    if (tag === 'path') return parsePath(el.getAttribute('d'));
    if (tag === 'line') return [{ c: 'M', p: [+el.getAttribute('x1'), +el.getAttribute('y1')] }, { c: 'L', p: [+el.getAttribute('x2'), +el.getAttribute('y2')] }];
    if (tag === 'polyline' || tag === 'polygon') {
      const pts = (el.getAttribute('points') || '').trim().split(/[\s,]+/).map(Number), out = [];
      for (let i = 0; i + 1 < pts.length; i += 2) out.push({ c: i ? 'L' : 'M', p: [pts[i], pts[i + 1]] });
      return out;
    }
    return null;
  }

  writeNodes(el, cmds) {
    const tag = el.tagName.toLowerCase();
    if (tag === 'path') el.setAttribute('d', pathString(cmds));
    else if (tag === 'line') { el.setAttribute('x1', r2(cmds[0].p[0])); el.setAttribute('y1', r2(cmds[0].p[1])); el.setAttribute('x2', r2(cmds[1].p[0])); el.setAttribute('y2', r2(cmds[1].p[1])); }
    else el.setAttribute('points', cmds.filter((c) => c.p.length).map((c) => r2(c.p[0]) + ',' + r2(c.p[1])).join(' '));
  }

  beginNodes(p, e) {
    const hd = e.target && e.target.dataset;
    if (hd && hd.node !== undefined && this.picked[0]) {
      const el = this.picked[0];
      this.act = { kind: 'node', el, cmds: this.nodesOf(el), i: +hd.node, j: +hd.pt, inv: this.matrixOf(el).inverse(), before: this.snap([]) };
      return;
    }
    const el = this.objectAt(e);
    if (el && !this.nodesOf(el) && ['rect', 'circle', 'ellipse'].includes(el.tagName.toLowerCase())) { this.picked = [el]; this.toPath(); this.drawUi(); return; }
    this.picked = el ? [el] : [];
    this.drawUi();
  }

  dragNode(p) {
    const a = this.act;
    const q = new DOMPoint(p[0], p[1]).matrixTransform(a.inv);
    const s = a.cmds[a.i];
    const old = [s.p[a.j * 2], s.p[a.j * 2 + 1]];
    s.p[a.j * 2] = q.x; s.p[a.j * 2 + 1] = q.y;
    const end = s.c === 'C' ? 2 : s.c === 'Q' ? 1 : 0;
    if (a.j === end) {                       // moving a point brings its handles with it
      const dx = q.x - old[0], dy = q.y - old[1];
      if (s.c === 'C') { s.p[2] += dx; s.p[3] += dy; }
      const nx = a.cmds[a.i + 1];
      if (nx && nx.c === 'C') { nx.p[0] += dx; nx.p[1] += dy; }
    }
    this.writeNodes(a.el, a.cmds);
    this.drawUi();
  }

  // ------------------------------------------------------------------ drawing the helpers over the picture
  drawUi() {
    if (!this.ui || !this.info) return;
    const z = this.z, k = 1 / z, ui = this.ui;
    let s = '';
    const a = this.act;
    const line = (x1, y1, x2, y2, extra = '') => `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#2b7fff" stroke-width="${1.2 * k}" ${extra}/>`;
    // the brush under the pointer
    if (this.hover && (PAINT.has(this.tool) || this.tool === 'sketch') && !this.pointers.size) {
      const rr = this.tool === 'sketch' ? this.opt.sketchWidth / 2 : this.brushSize(1) / 2;
      s += `<circle cx="${this.hover[0]}" cy="${this.hover[1]}" r="${Math.max(rr, 2 * k)}" fill="none" stroke="#fff" stroke-width="${2.5 * k}"/><circle cx="${this.hover[0]}" cy="${this.hover[1]}" r="${Math.max(rr, 2 * k)}" fill="none" stroke="#111" stroke-width="${k}"/>`;
    }
    if (this.tool === 'clone' && this.cloneSrc) {
      const c = this.act && this.act.kind === 'paint' && this.cloneOff ? [this.act.last[0] + this.cloneOff[0], this.act.last[1] + this.cloneOff[1]] : this.cloneSrc;
      s += `<path d="M${c[0] - 8 * k} ${c[1]} h${16 * k} M${c[0]} ${c[1] - 8 * k} v${16 * k}" stroke="#fff" stroke-width="${3 * k}"/><path d="M${c[0] - 8 * k} ${c[1]} h${16 * k} M${c[0]} ${c[1] - 8 * k} v${16 * k}" stroke="#111" stroke-width="${k}"/>`;
    }
    if (a && (a.kind === 'sel-shape' || a.kind === 'band' || a.kind === 'crop')) {
      const [x0, y0, x1, y1] = this.box(a.a, a.b, a.kind === 'crop');
      if (a.kind === 'sel-shape' && this.tool === 'ellipse-select') s += `<ellipse cx="${(x0 + x1) / 2}" cy="${(y0 + y1) / 2}" rx="${(x1 - x0) / 2}" ry="${(y1 - y0) / 2}" fill="rgba(43,127,255,.08)" stroke="#2b7fff" stroke-width="${1.2 * k}" stroke-dasharray="${4 * k} ${3 * k}"/>`;
      else s += `<rect x="${x0}" y="${y0}" width="${x1 - x0}" height="${y1 - y0}" fill="rgba(43,127,255,.08)" stroke="#2b7fff" stroke-width="${1.2 * k}" stroke-dasharray="${4 * k} ${3 * k}"/>`;
    }
    if (this.cropBox && !(a && a.kind === 'crop')) {
      const [x0, y0, x1, y1] = this.cropBox;
      s += `<path d="M0 0H${this.W}V${this.H}H0Z M${x0} ${y0}V${y1}H${x1}V${y0}Z" fill="rgba(0,0,0,.5)" fill-rule="evenodd"/><rect x="${x0}" y="${y0}" width="${x1 - x0}" height="${y1 - y0}" fill="none" stroke="#fff" stroke-width="${1.5 * k}"/>`;
      for (const t of [1 / 3, 2 / 3]) s += line(x0 + (x1 - x0) * t, y0, x0 + (x1 - x0) * t, y1, 'opacity=".5"') + line(x0, y0 + (y1 - y0) * t, x1, y0 + (y1 - y0) * t, 'opacity=".5"');
    }
    if (a && a.kind === 'lasso' && a.pts.length > 1) s += `<polyline points="${a.pts.map((q) => q.join(',')).join(' ')}" fill="rgba(43,127,255,.08)" stroke="#2b7fff" stroke-width="${1.2 * k}"/>`;
    if (a && a.kind === 'gradient') s += line(a.a[0], a.a[1], a.b[0], a.b[1]) + `<circle cx="${a.a[0]}" cy="${a.a[1]}" r="${4 * k}" fill="#fff" stroke="#2b7fff" stroke-width="${k}"/>`;
    if (a && a.kind === 'paint' && this.tool === 'heal') { /* the painted part shows in red on the layer */ }
    if (a && a.kind === 'shape') {
      let [x0, y0] = a.a, [x1, y1] = a.b;
      const t = this.tool, st = this.style();
      if ((t === 'shape-rect' || t === 'shape-ellipse') && a.shift) [x1, y1] = this.square(a.a, a.b);
      const [bx0, by0, bx1, by1] = this.box([x0, y0], [x1, y1], false);
      const attrs = this.styleAttrs({ ...st, fill: st.fill === 'none' ? 'rgba(43,127,255,.06)' : st.fill, stroke: st.stroke === 'none' ? '#2b7fff' : st.stroke });
      if (t === 'shape-rect') s += `<rect x="${bx0}" y="${by0}" width="${bx1 - bx0}" height="${by1 - by0}" rx="${this.opt.radius || 0}" ${attrs}/>`;
      else if (t === 'shape-ellipse') s += `<ellipse cx="${(bx0 + bx1) / 2}" cy="${(by0 + by1) / 2}" rx="${(bx1 - bx0) / 2}" ry="${(by1 - by0) / 2}" ${attrs}/>`;
      else if (t === 'shape-polygon') s += `<polygon points="${polygonPoints(x0, y0, Math.hypot(x1 - x0, y1 - y0), Math.max(3, this.opt.sides), this.opt.star, this.opt.inner, Math.atan2(y1 - y0, x1 - x0))}" ${attrs}/>`;
      else if (t === 'arrow') s += arrowSvg(x0, y0, x1, y1, { ...st, stroke: st.stroke === 'none' ? this.opt.stroke : st.stroke }, this.opt.bothHeads);
      else s += `<line x1="${x0}" y1="${y0}" x2="${x1}" y2="${y1}" stroke="${st.stroke === 'none' ? this.opt.stroke : st.stroke}" stroke-width="${st.width}" stroke-linecap="round"/>`;
    }
    if (a && a.kind === 'free' && a.pts.length > 1) {
      const sk = a.layer && a.layer.kind === 'sketch';
      s += `<polyline points="${a.pts.map((q) => q.join(',')).join(' ')}" fill="none" stroke="${sk ? this.opt.sketchColour : this.opt.strokeOn ? this.opt.stroke : this.fg}" stroke-width="${sk ? this.opt.sketchWidth : this.opt.width}" stroke-linecap="round" stroke-linejoin="round"/>`;
    }
    if (this.pen && this.pen.nodes.length) {
      const n = this.pen.nodes;
      const tail = this.hover && !(a && a.kind === 'pen-handle') ? [...n, { p: this.hover }] : n;
      if (tail.length > 1) s += `<path d="${this.penPath(tail, false)}" fill="none" stroke="#2b7fff" stroke-width="${1.5 * k}"/>`;
      for (const nd of n) {
        if (nd.c2) s += line(nd.c1[0], nd.c1[1], nd.c2[0], nd.c2[1]) + `<circle cx="${nd.c2[0]}" cy="${nd.c2[1]}" r="${3 * k}" fill="#2b7fff"/><circle cx="${nd.c1[0]}" cy="${nd.c1[1]}" r="${3 * k}" fill="#2b7fff"/>`;
        s += `<rect x="${nd.p[0] - 4 * k}" y="${nd.p[1] - 4 * k}" width="${8 * k}" height="${8 * k}" fill="#fff" stroke="#2b7fff" stroke-width="${1.2 * k}"/>`;
      }
    }
    // the shapes picked: their frame, the handles to scale and turn them
    this.picked = this.picked.filter((el) => el.isConnected);
    if (this.picked.length && ['objects', 'move', 'text', 'shape-rect', 'shape-ellipse', 'shape-polygon', 'line', 'arrow', 'pen', 'freehand'].includes(this.tool)) {
      const bb = this.bboxOf(this.picked);
      if (bb) {
        const [x0, y0, x1, y1] = bb, hs = 9 * k;
        s += `<rect x="${x0}" y="${y0}" width="${x1 - x0}" height="${y1 - y0}" fill="none" stroke="#2b7fff" stroke-width="${1.2 * k}" stroke-dasharray="${5 * k} ${3 * k}"/>`;
        if (this.tool === 'objects' || this.tool === 'move') {
          const pts = { nw: [x0, y0], n: [(x0 + x1) / 2, y0], ne: [x1, y0], e: [x1, (y0 + y1) / 2], se: [x1, y1], s: [(x0 + x1) / 2, y1], sw: [x0, y1], w: [x0, (y0 + y1) / 2] };
          for (const [key, [hx, hy]] of Object.entries(pts)) s += `<rect data-handle="${key}" class="ie-handle h-${key}" x="${hx - hs / 2}" y="${hy - hs / 2}" width="${hs}" height="${hs}" fill="#fff" stroke="#2b7fff" stroke-width="${1.4 * k}"/>`;
          s += line((x0 + x1) / 2, y0, (x0 + x1) / 2, y0 - 24 * k) + `<circle data-handle="rot" class="ie-handle h-rot" cx="${(x0 + x1) / 2}" cy="${y0 - 24 * k}" r="${hs / 1.6}" fill="#fff" stroke="#2b7fff" stroke-width="${1.4 * k}"/>`;
        }
      }
    }
    if (this.tool === 'nodes' && this.picked[0]) {
      const el = this.picked[0], cmds = this.nodesOf(el);
      if (cmds) {
        const m = this.matrixOf(el), at = (x, y) => { const q = new DOMPoint(x, y).matrixTransform(m); return [q.x, q.y]; };
        let prev = null;
        cmds.forEach((c, i) => {
          if (!c.p.length) return;
          const n = c.p.length / 2;
          const end = at(c.p[(n - 1) * 2], c.p[(n - 1) * 2 + 1]);
          for (let j = 0; j < n - 1; j += 1) {
            const cp = at(c.p[j * 2], c.p[j * 2 + 1]), anchor = j === 0 && prev ? prev : end;
            s += line(anchor[0], anchor[1], cp[0], cp[1], 'opacity=".7"') + `<circle data-node="${i}" data-pt="${j}" class="ie-handle" cx="${cp[0]}" cy="${cp[1]}" r="${4.5 * k}" fill="#2b7fff"/>`;
          }
          s += `<rect data-node="${i}" data-pt="${n - 1}" class="ie-handle" x="${end[0] - 5 * k}" y="${end[1] - 5 * k}" width="${10 * k}" height="${10 * k}" fill="#fff" stroke="#2b7fff" stroke-width="${1.4 * k}"/>`;
          prev = end;
        });
      }
    }
    s += this.overlayExtras(k);
    ui.innerHTML = s;
    ui.style.pointerEvents = 'none';
    for (const hd of ui.querySelectorAll('.ie-handle')) hd.style.pointerEvents = 'auto';
    this.drawAnts();
  }

  drawAnts() {
    const c = this.ants, r = this.viewport.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
    if (!r.width) return;
    if (c.width !== Math.round(r.width * dpr) || c.height !== Math.round(r.height * dpr)) { c.width = Math.round(r.width * dpr); c.height = Math.round(r.height * dpr); }
    const k = c.getContext('2d');
    k.setTransform(1, 0, 0, 1, 0, 0); k.clearRect(0, 0, c.width, c.height);
    if (!this.sel) return;
    const off = this.selOffset || [0, 0];
    k.setTransform(dpr * this.z, 0, 0, dpr * this.z, dpr * (this.ox + off[0] * this.z), dpr * (this.oy + off[1] * this.z));
    if (this.sel.path) {
      this.antPhase = ((this.antPhase || 0) + 1) % 8;
      k.lineWidth = 1 / this.z;
      k.setLineDash([4 / this.z, 4 / this.z]);
      k.strokeStyle = '#fff'; k.lineDashOffset = 0; k.stroke(this.sel.path);
      k.strokeStyle = '#000'; k.lineDashOffset = this.antPhase / this.z; k.stroke(this.sel.path);
      return;
    }
    if (!this.outline) this.outline = maskOutline(this.sel.mask);
    k.imageSmoothingEnabled = false;
    k.drawImage(this.outline, 0, 0, this.W, this.H);
  }

  // ================================================================== the interface
  renderTop() {
    if (!this.topEl || !this.info) return;
    const o = this.o, src = this.info.source || {};
    const where = { latex: 'LaTeX', slides: 'Presentation', poster: 'Poster', path: 'Folder', file: 'Chat', upload: 'Chat', new: 'New picture' }[src.kind] || '';
    this.zoomLabel = h('button', { type: 'button', class: 'ie-zoom', title: 'Zoom: click for 100 %', onclick: () => this.zoomAt(1) }, Math.round(this.z * 100) + ' %');
    put(this.topEl,
      o.close ? button(o.attach ? 'Cancel' : 'Done', { icon: o.attach ? 'close' : 'arrow-left', iconOnly: true, kind: 'ghost', onclick: () => o.close() }) : null,
      h('div', { class: 'ie-titles' }, h('strong', {}, this.info.title || this.info.file || 'Picture'),
        h('span', { class: 'muted small-text' }, [where, this.info.file && this.info.file !== this.info.title ? this.info.file : '', `${this.W} × ${this.H}`].filter(Boolean).join(' · '))),
      h('span', { class: 'spacer' }),
      button('Undo', { icon: 'undo', iconOnly: true, kind: 'ghost small', title: 'Undo (Ctrl+Z)' + (this.undoStack.length ? ': ' + this.undoStack[this.undoStack.length - 1].label : ''), disabled: !this.undoStack.length && !this.info.can_undo, onclick: () => this.undo() }),
      button('Redo', { icon: 'redo', iconOnly: true, kind: 'ghost small', title: 'Redo (Ctrl+Shift+Z)', disabled: !this.redoStack.length && !this.info.can_redo, onclick: () => this.redo() }),
      button('Version history', { icon: 'history', iconOnly: true, kind: 'ghost small', title: 'Every version kept — go back to any of them, also days later (Ctrl+H)', onclick: () => this.showPanel('history') }),
      h('span', { class: 'ie-sep' }),
      button('Zoom out', { icon: 'zoom-out', iconOnly: true, kind: 'ghost small', onclick: () => this.zoomAt(this.z / 1.25) }),
      this.zoomLabel,
      button('Zoom in', { icon: 'zoom-in', iconOnly: true, kind: 'ghost small', onclick: () => this.zoomAt(this.z * 1.25) }),
      button('Fit in the window', { icon: 'fit', iconOnly: true, kind: 'ghost small', onclick: () => this.fit() }),
      h('span', { class: 'ie-sep' }),
      button('Search every tool (/)', { icon: 'search', iconOnly: true, kind: 'ghost small ie-search-top', onclick: () => this.openPalette() }),
      button('Panels', { icon: 'sidebar', iconOnly: true, kind: 'ghost small ie-panels-btn', title: 'Layers, adjustments, filters, Mona', onclick: () => this.toggleSide() }),
      o.attach ? button('Attach to the message', { icon: 'attach', kind: 'primary small', onclick: () => this.ask() }) : null);
  }

  imageMenu(anchor) {
    menu(anchor, [
      { label: 'Crop to the selection', icon: 'crop', onclick: () => this.cropToSelection() },
      { label: 'Trim the transparent edges', icon: 'crop', onclick: () => this.trim() },
      '-',
      { label: 'Rotate 90° clockwise', icon: 'rotate', onclick: () => this.rotate(90) },
      { label: 'Rotate 90° anticlockwise', icon: 'rotate', onclick: () => this.rotate(270) },
      { label: 'Rotate 180°', icon: 'rotate', onclick: () => this.rotate(180) },
      { label: 'Flip horizontally', icon: 'flip-h', onclick: () => this.flip(true) },
      { label: 'Flip vertically', icon: 'flip-v', onclick: () => this.flip(false) },
      '-',
      { label: 'Scale the picture…', icon: 'compress', onclick: () => this.sizeDialog(false) },
      { label: 'Canvas size…', icon: 'canvas-size', onclick: () => this.sizeDialog(true) },
      { label: 'Transform the layer…', icon: 'rotate', onclick: () => this.transformDialog() },
      '-',
      { label: 'Flatten (one layer)', icon: 'layers', onclick: () => this.flatten() },
      { label: 'Save a copy as…', icon: 'export', onclick: (e) => this.exportMenu(anchor) },
      this.info.has_original && this.info.source && this.info.source.kind !== 'new' ? { label: 'Back to the original file…', icon: 'history', danger: true, onclick: () => this.revert() } : null,
    ]);
  }

  selectMenu(anchor) {
    menu(anchor, [
      { label: 'All', hint: 'Ctrl+A', onclick: () => this.selectAll() },
      { label: 'None', hint: 'Ctrl+Shift+A', onclick: () => this.selectNone() },
      { label: 'Invert', hint: 'Ctrl+I', onclick: () => this.selectInvert() },
      '-',
      { label: 'Grow by 5 px', onclick: () => this.selectGrow(5) },
      { label: 'Shrink by 5 px', onclick: () => this.selectGrow(-5) },
      { label: 'Feather (soft edge) 6 px', onclick: () => this.selectFeather(6) },
      '-',
      { label: 'Copy', hint: 'Ctrl+C', icon: 'copy', onclick: () => this.copySelection() },
      { label: 'Cut', hint: 'Ctrl+X', onclick: () => this.copySelection(true) },
      { label: 'Paste as a new layer', hint: 'Ctrl+V', onclick: () => this.pasteInternal() },
      { label: 'Delete what is selected', hint: 'Delete', icon: 'trash', onclick: () => this.clearSelection() },
      { label: 'Fill with the foreground colour', onclick: () => this.fillSelection(this.fg) },
      { label: 'Fill with the background colour', onclick: () => this.fillSelection(this.bg) },
      { label: 'Heal what is selected (make it disappear)', icon: 'heal', onclick: () => this.healSelection() },
    ]);
  }

  healSelection() {
    if (!this.sel) { toast('Select what must disappear first'); return; }
    const la = this.target('raster');
    const b = this.maskBounds(this.sel.mask);
    if (!b) return;
    this.step('Heal', [la.id], () => {
      const r = 24, x0 = clamp(b[0] - r, 0, this.W), y0 = clamp(b[1] - r, 0, this.H), x1 = clamp(b[2] + r, 0, this.W), y1 = clamp(b[3] + r, 0, this.H);
      const k = la.el.getContext('2d'), img = k.getImageData(x0, y0, x1 - x0, y1 - y0);
      const md = this.sel.mask.getContext('2d').getImageData(x0, y0, x1 - x0, y1 - y0).data, mask = new Uint8Array((x1 - x0) * (y1 - y0));
      for (let j = 0; j < mask.length; j += 1) mask[j] = md[j * 4 + 3] > 40 ? 1 : 0;
      heal(img, mask);
      k.putImageData(img, x0, y0);
    });
  }

  async sizeDialog(canvasOnly) {
    const w = h('input', { type: 'number', min: 1, max: 20000, value: this.W }), hh = h('input', { type: 'number', min: 1, max: 20000, value: this.H });
    const keep = h('input', { type: 'checkbox', checked: true });
    const ratio = this.W / this.H;
    w.addEventListener('input', () => { if (keep.checked) hh.value = Math.round(+w.value / ratio); });
    hh.addEventListener('input', () => { if (keep.checked) w.value = Math.round(+hh.value * ratio); });
    let anchor = [0.5, 0.5];
    const grid = canvasOnly ? h('div', { class: 'ie-anchor' }, [0, 0.5, 1].flatMap((y) => [0, 0.5, 1].map((x) => h('button', { type: 'button', class: 'ie-anchor-cell' + (x === 0.5 && y === 0.5 ? ' on' : ''), 'aria-label': `Anchor ${x} ${y}`,
      onclick: (e) => { anchor = [x, y]; e.currentTarget.parentNode.querySelectorAll('.on').forEach((b) => b.classList.remove('on')); e.currentTarget.classList.add('on'); } })))) : null;
    const body = h('div', { class: 'ie-form' }, h('label', { class: 'field' }, h('span', {}, 'Width (px)'), w), h('label', { class: 'field' }, h('span', {}, 'Height (px)'), hh),
      h('label', { class: 'check' }, keep, h('span', {}, 'Keep the proportions')), canvasOnly ? h('div', {}, h('p', { class: 'muted small-text' }, 'Where the picture stays'), grid) : null);
    const r = await dialog(canvasOnly ? 'Canvas size' : 'Scale the picture', body, [{ label: 'Cancel' }, { label: 'OK', kind: 'primary', value: () => 'ok' }]);
    if (r !== 'ok') return;
    const nw = clamp(Math.round(+w.value), 1, 20000), nh = clamp(Math.round(+hh.value), 1, 20000);
    if (nw * nh > 60e6) { toast('Too large: 60 megapixels at most', 'error'); return; }
    if (canvasOnly) this.canvasSize(nw, nh, anchor[0], anchor[1]); else this.scaleImage(nw, nh);
  }

  async transformDialog() {
    const sc = h('input', { type: 'number', min: 1, max: 1000, value: 100 }), ang = h('input', { type: 'number', min: -360, max: 360, value: 0 });
    const fh = h('input', { type: 'checkbox' }), fv = h('input', { type: 'checkbox' });
    const kx = h('input', { type: 'number', min: -80, max: 80, value: 0 }), ky = h('input', { type: 'number', min: -80, max: 80, value: 0 });
    const mx = h('input', { type: 'number', value: 0 }), my = h('input', { type: 'number', value: 0 });
    const body = h('div', { class: 'ie-form two' }, h('label', { class: 'field' }, h('span', {}, 'Scale (%)'), sc), h('label', { class: 'field' }, h('span', {}, 'Rotate (degrees, clockwise)'), ang),
      h('label', { class: 'field' }, h('span', {}, 'Skew across (degrees)'), kx), h('label', { class: 'field' }, h('span', {}, 'Skew down (degrees)'), ky),
      h('label', { class: 'field' }, h('span', {}, 'Move across (px)'), mx), h('label', { class: 'field' }, h('span', {}, 'Move down (px)'), my),
      h('label', { class: 'check' }, fh, h('span', {}, 'Flip horizontally')), h('label', { class: 'check' }, fv, h('span', {}, 'Flip vertically')),
      h('p', { class: 'muted small-text' }, this.sel ? 'Applies to what is selected.' : 'Applies to the active layer' + (this.picked.length ? ' (the shapes picked).' : '.')));
    const r = await dialog('Transform', body, [{ label: 'Cancel' }, { label: 'OK', kind: 'primary', value: () => 'ok' }]);
    if (r === 'ok') this.transformLayer({ scale: (+sc.value || 100) / 100, angle: +ang.value || 0, flipH: fh.checked, flipV: fv.checked, skewX: +kx.value || 0, skewY: +ky.value || 0, dx: +mx.value || 0, dy: +my.value || 0 });
  }

  flatten() {
    this.composite({ sketch: false }).then((c) => {
      const before = this.snapAll();
      const sketches = this.layers.filter((l) => l.kind === 'sketch');
      const la = { id: uid().slice(0, 8), name: 'Picture', kind: 'raster', visible: true, opacity: 1, blend: 'normal', locked: false, el: c };
      this.layers = [la, ...sketches];
      this.active = la.id;
      this.layout();
      this.pushHistory('Flatten', before, this.snap([la.id]));
      this.renderSide();
    });
  }

  async revert() {
    if (!await confirmDialog('Back to the original', 'The file goes back to how it was the first time you opened it here. What you did since stays in Undo.', 'Go back', 'danger')) return;
    await this.flush();
    try { this.info = await api.post(`${B}/${this.id}/revert`, {}); await this.reload(); this.undoStack = []; this.redoStack = []; this.renderTop(); if (this.o.onSaved) this.o.onSaved(this.info, { written: true }); } catch (e) { toast(e.message, 'error'); }
  }

  exportFile(type, ext) {
    const base = (this.info.file || this.info.title || 'picture').replace(/\.[^.]+$/, '');
    return saveAs(`${base}.${ext}`, type, async () => {
      if (ext === 'svg') return new Blob([this.svgDocument()], { type });
      const c = await this.composite({ sketch: !!this.info.sketch_in_file });
      if (ext === 'jpg') { const w = canvas(this.W, this.H), k = w.getContext('2d'); k.fillStyle = '#fff'; k.fillRect(0, 0, this.W, this.H); k.drawImage(c, 0, 0); return toBlob(w, type, 0.95); }
      return toBlob(c, type, 0.95);
    }, { pickFirst: true });
  }

  exportMenu(anchor) {
    const base = (this.info.file || this.info.title || 'picture').replace(/\.[^.]+$/, '');
    const out = async (type, ext) => {
      await saveAs(`${base}.${ext}`, type, async () => {
        if (ext === 'svg') return new Blob([this.svgDocument()], { type });
        const c = await this.composite({ sketch: !!this.info.sketch_in_file });
        if (ext === 'jpg') { const w = canvas(this.W, this.H), k = w.getContext('2d'); k.fillStyle = '#fff'; k.fillRect(0, 0, this.W, this.H); k.drawImage(c, 0, 0); return toBlob(w, type, 0.95); }
        return toBlob(c, type, 0.95);
      }, { pickFirst: true });
    };
    menu(anchor, [
      { label: 'PNG', icon: 'file-image', onclick: () => out('image/png', 'png') },
      { label: 'JPEG', icon: 'file-image', onclick: () => out('image/jpeg', 'jpg') },
      { label: 'WebP', icon: 'file-image', onclick: () => out('image/webp', 'webp') },
      { label: 'SVG (shapes stay shapes)', icon: 'file-image', onclick: () => out('image/svg+xml', 'svg') },
    ]);
  }

  // ------------------------------------------------------------------ the tools on the left
  setTool(t) {
    if (this.pen && t !== 'pen') this.finishPen();
    if (this.textBox) this.textBox.blur();
    if (this.cropBox && t !== 'crop') this.cropBox = null;
    this.tool = t;
    this.opt.tool = t; storeOpt(this.opt);
    this.pointerFor();
    this.renderTools();
    this.renderOpts();
    this.drawUi();
    const needs = TOOL[t].works, la = this.layer();
    if (la && needs !== 'any' && la.kind !== needs && !(needs === 'vector' && la.kind === 'sketch')) {
      const other = [...this.layers].reverse().find((l) => l.kind === needs && l.visible && !l.locked);
      if (other) { this.active = other.id; this.renderSide(); }
    }
  }

  renderTools() {
    const groups = [['view', ''], ['select', 'Select'], ['transform', ''], ['paint', 'Paint'], ['retouch', 'Retouch'], ['vector', 'Shapes'], ['mona', 'Mona']];
    put(this.toolsEl, groups.map(([g]) => h('div', { class: 'ie-tool-group' }, TOOLS.filter((t) => t[3] === g).map(([key, label, ic, , , keys]) =>
      h('button', { type: 'button', class: 'ie-tool' + (this.tool === key ? ' on' : '') + (key === 'sketch' ? ' sketch' : ''), 'aria-pressed': String(this.tool === key), 'aria-label': label,
        title: label + (keys ? ` (${keys})` : ''), 'data-tool': key, onclick: () => this.setTool(key) }, icon(ic))))));
  }

  // ------------------------------------------------------------------ the options of the tool (above the picture)
  renderOpts() {
    if (!this.optsEl) return;
    const o = this.opt, t = this.tool, save = () => storeOpt(o);
    const num = (key, label, min, max, stepv = 1, unit = '') => {
      const val = h('span', { class: 'ie-val' }, String(o[key]) + unit);
      return h('label', { class: 'ie-opt' }, h('span', {}, label), h('input', { type: 'range', min, max, step: stepv, value: o[key], 'aria-label': label,
        oninput: (e) => { o[key] = +e.target.value; val.textContent = String(+e.target.value) + unit; save(); if (key === 'feather') this.outline = null; this.drawUi(); } }), val);
    };
    const check = (key, label) => h('label', { class: 'ie-opt check' }, h('input', { type: 'checkbox', checked: !!o[key], onchange: (e) => { o[key] = e.target.checked; save(); } }), h('span', {}, label));
    const choice = (key, label, items) => h('label', { class: 'ie-opt' }, h('span', {}, label), h('select', { 'aria-label': label, onchange: (e) => { o[key] = e.target.value; save(); } },
      items.map(([v, l]) => h('option', { value: v, selected: String(o[key]) === String(v) }, l))));
    const colour = (key, label, onKey) => h('label', { class: 'ie-opt colour' }, h('span', {}, label), h('input', { type: 'color', value: o[key], 'aria-label': label,
      oninput: (e) => { o[key] = e.target.value; save(); if (onKey) this.applyStyle(onKey, e.target.value); } }));
    const items = [h('span', { class: 'ie-opt-title' }, TOOL[t].label)];
    const la0 = this.layer();
    if (this.maskEdit && la0 && la0.mask && (PAINT.has(t) || ['bucket', 'gradient'].includes(t))) {
      items.push(h('span', { class: 'ie-chip-mask' }, icon('layers'), 'On the mask: black hides, white shows'), button('Back to the layer', { kind: 'small', onclick: () => this.toggleMaskEdit() }));
    }
    if (t === 'measure') {
      items.push(h('span', { class: 'ie-measure muted small-text' }, this.measureText || 'Drag along something: its length and angle (Shift: level)'));
      if (this.measured) items.push(button('Straighten the picture', { icon: 'rotate', kind: 'primary small', title: 'Turns the picture so this line is level (or upright)', onclick: () => this.straighten() }));
    } else if (t === 'perspective') {
      items.push(h('span', { class: 'muted small-text' }, this.persp ? 'Drag the corners, then apply' : 'Click on the picture: four corners appear around the layer (or the selection)'));
      if (this.persp) items.push(button('Cancel', { kind: 'small', onclick: () => this.cancelPerspective() }), button('Apply', { icon: 'check', kind: 'primary small', onclick: () => this.applyPerspective() }));
    } else if (t === 'warp') {
      items.push(num('size', 'Size', 4, 400, 1, ' px'), num('strength', 'Strength', 0.05, 1, 0.05));
    } else if (t === 'vector-eraser') {
      items.push(h('span', { class: 'muted small-text' }, 'Drag over shapes to delete them (Ctrl+Z brings them back)'));
    }
    if (PAINT.has(t)) {
      items.push(num('size', 'Size', 1, 400, 1, ' px'));
      if (!['pencil', 'smudge', 'blurbrush', 'dodge'].includes(t)) items.push(num('hardness', 'Hardness', 0, 1, 0.05));
      if (['brush', 'pencil', 'airbrush', 'eraser', 'clone'].includes(t)) items.push(num('opacity', 'Opacity', 0.05, 1, 0.05));
      if (t === 'airbrush') items.push(num('flow', 'Flow', 0.02, 1, 0.02));
      if (['smudge', 'blurbrush'].includes(t)) items.push(num('strength', 'Strength', 0.05, 1, 0.05));
      if (t === 'blurbrush') items.push(choice('blurMode', 'Mode', [['blur', 'Blur'], ['sharpen', 'Sharpen']]));
      if (t === 'dodge') items.push(choice('dodgeMode', 'Mode', [['dodge', 'Dodge (lighter)'], ['burn', 'Burn (darker)']]), num('exposure', 'Exposure', 0.05, 1, 0.05));
      if (t === 'clone') items.push(check('aligned', 'Aligned'), check('merged', 'From every layer'), button(this.cloneSrc ? 'Pick another source' : 'Pick the source', { icon: 'focus', kind: 'small' + (this.cloneSetting ? ' active' : ''), onclick: () => { this.cloneSetting = true; toast('Tap where to copy from'); this.renderOpts(); } }));
      if (t === 'heal') items.push(h('span', { class: 'muted small-text' }, 'Paint over what must disappear: it is filled from around it.'));
    } else if (t === 'bucket') items.push(num('tolerance', 'Threshold', 0, 255), num('opacity', 'Opacity', 0.05, 1, 0.05), check('contiguous', 'Touching only'), check('merged', 'Look at every layer'));
    else if (t === 'gradient') items.push(choice('gradient', 'Shape', [['linear', 'Linear'], ['radial', 'Radial']]), choice('gradientTo', 'To', [['bg', 'Background colour'], ['transparent', 'Transparent']]), num('opacity', 'Opacity', 0.05, 1, 0.05));
    else if (['rect-select', 'ellipse-select', 'lasso', 'wand', 'by-colour'].includes(t)) {
      items.push(choice('selMode', 'Mode', [['replace', 'Replace'], ['add', 'Add (Shift)'], ['subtract', 'Subtract (Alt)'], ['intersect', 'Intersect']]), num('feather', 'Soft edge', 0, 60, 1, ' px'));
      if (t === 'wand' || t === 'by-colour') items.push(num('tolerance', 'Threshold', 0, 255), check('merged', 'Every layer'));
      if (this.sel) items.push(button('Select none', { kind: 'small', onclick: () => this.selectNone() }), button('Heal it', { icon: 'heal', kind: 'small', onclick: () => this.healSelection() }));
    } else if (t === 'crop') {
      items.push(h('span', { class: 'muted small-text' }, this.cropBox ? `${this.cropBox[2] - this.cropBox[0]} × ${this.cropBox[3] - this.cropBox[1]} px` : 'Drag a frame over the part to keep'));
      if (this.cropBox) items.push(button('Cancel', { kind: 'small', onclick: () => { this.cropBox = null; this.renderOpts(); this.drawUi(); } }), button('Crop', { icon: 'crop', kind: 'primary small', onclick: () => { const b = this.cropBox; this.cropBox = null; this.crop(b); } }));
      if (this.sel) items.push(button('Crop to the selection', { kind: 'small', onclick: () => this.cropToSelection() }));
    } else if (t === 'sketch') {
      items.push(colour('sketchColour', 'Colour'), num('sketchWidth', 'Width', 1, 40, 1, ' px'),
        h('span', { class: 'muted small-text' }, 'Draw roughly what you want, then ask Mona below. Sketches are never written into the file.'),
        button('Hide the sketches', { icon: 'eye-off', kind: 'small', onclick: () => this.setSketches(false) }),
        button('Clear the sketches', { icon: 'trash', kind: 'small', onclick: () => this.clearSketches() }));
    } else if (TOOL[t].group === 'vector' || t === 'move') {
      const picked = this.picked.length;
      items.push(h('label', { class: 'ie-opt check' }, h('input', { type: 'checkbox', checked: o.fillOn, onchange: (e) => { o.fillOn = e.target.checked; save(); this.applyStyle('fill', o.fillOn ? o.fill : 'none'); } }), h('span', {}, 'Fill')),
        colour('fill', 'Fill colour', o.fillOn ? 'fill' : ''),
        h('label', { class: 'ie-opt check' }, h('input', { type: 'checkbox', checked: o.strokeOn, onchange: (e) => { o.strokeOn = e.target.checked; save(); this.applyStyle('stroke', o.strokeOn ? o.stroke : 'none'); } }), h('span', {}, 'Line')),
        colour('stroke', 'Line colour', o.strokeOn ? 'stroke' : ''));
      const width = num('width', 'Width', 0.5, 60, 0.5, ' px');
      width.querySelector('input').addEventListener('change', () => this.applyStyle('stroke-width', String(o.width)));
      items.push(width, h('label', { class: 'ie-opt' }, h('span', {}, 'Dashes'), h('select', { 'aria-label': 'Dashes', onchange: (e) => { o.dash = e.target.value; save(); this.applyStyle('stroke-dasharray', o.dash); } },
        [['', 'Solid'], ['8 6', 'Dashed'], ['2 5', 'Dotted'], ['14 6 2 6', 'Dash and dot']].map(([v, l]) => h('option', { value: v, selected: o.dash === v }, l)))));
      const op = num('opacityShape', 'Opacity', 0.05, 1, 0.05);
      op.querySelector('input').addEventListener('change', () => this.applyStyle('opacity', String(o.opacityShape)));
      items.push(op);
      if (t === 'shape-rect') items.push(num('radius', 'Corners', 0, 200, 1, ' px'));
      if (t === 'shape-polygon') items.push(num('sides', 'Corners', 3, 24), check('star', 'Star'), num('inner', 'Star depth', 0.1, 0.95, 0.05));
      if (t === 'arrow') items.push(check('bothHeads', 'Both ends'));
      if (t === 'spiral') items.push(num('turns', 'Turns', 0.5, 20, 0.5));
      if (t === 'calligraphy') items.push(num('nib', 'Width', 1, 120, 1, ' px'), num('nibAngle', 'Angle', -90, 90, 1, '°'), num('thinning', 'Pressure', 0, 1, 0.05));
      if (t === 'spray') items.push(num('sprayRadius', 'Radius', 5, 400, 1, ' px'), num('sprayCount', 'Copies', 1, 20), num('sprayScale', 'Size varies', 0, 100, 1, ' %'), num('sprayRotate', 'Turns', 0, 180, 1, '°'),
        h('span', { class: 'muted small-text' }, this.picked.length ? 'Sprays copies of the shape picked' : 'Pick a shape first to spray copies of it (or dots)'));
      if (t === 'text' || picked && this.picked.some((x) => x.tagName.toLowerCase() === 'text')) {
        // 0.32.2: the colour of a text (its fill), also of a text written earlier and picked again
        const pickedText = this.picked.find((x) => x.tagName.toLowerCase() === 'text');
        const tc = (pickedText && pickedText.getAttribute('fill')) || (o.fillOn ? o.fill : this.fg);
        items.push(h('label', { class: 'ie-opt colour' }, h('span', {}, 'Text colour'), h('input', { type: 'color', value: /^#[0-9a-f]{6}$/i.test(tc) ? tc : '#1a1a1a', 'aria-label': 'Text colour',
          oninput: (e) => { this.fg = e.target.value; this.opt.fg = this.fg; save(); this.paintWell(); this.colourPicked(e.target.value, true, true); } })));
        const fonts = ['Inter, Helvetica, Arial, sans-serif', 'Times New Roman, Times, serif', 'Georgia, serif', 'Courier New, monospace', 'Latin Modern Roman, CMU Serif, serif', 'Arial, sans-serif', 'Helvetica, sans-serif'];
        items.push(h('label', { class: 'ie-opt' }, h('span', {}, 'Font'), h('select', { 'aria-label': 'Font', onchange: (e) => { o.font = e.target.value; save(); this.applyStyle('font-family', o.font); } },
          fonts.map((f) => h('option', { value: f, selected: o.font === f }, f.split(',')[0])))));
        const fs = num('fontSize', 'Size', 6, 400, 1, ' px');
        fs.querySelector('input').addEventListener('change', () => this.applyStyle('font-size', String(o.fontSize)));
        items.push(fs, button('Bold', { icon: 'bold', iconOnly: true, kind: 'ghost small' + (o.bold ? ' active' : ''), onclick: () => { o.bold = !o.bold; save(); this.applyStyle('font-weight', o.bold ? 'bold' : ''); this.renderOpts(); } }),
          button('Italic', { icon: 'italic', iconOnly: true, kind: 'ghost small' + (o.italic ? ' active' : ''), onclick: () => { o.italic = !o.italic; save(); this.applyStyle('font-style', o.italic ? 'italic' : ''); this.renderOpts(); } }));
      }
      if (t === 'text') items.push(button('Formula…', { icon: 'sigma', kind: 'small', onclick: () => this.formula() }));
      if (t === 'pen' && this.pen) items.push(button('Finish the line', { icon: 'check', kind: 'primary small', onclick: () => this.finishPen() }));
      if (picked) items.push(h('span', { class: 'ie-sep' }), this.objectButtons());
    } else if (t === 'picker') items.push(h('span', { class: 'muted small-text' }, 'Click: the foreground colour · Alt+click: the background colour'));
    put(this.optsEl, items);
  }

  objectButtons() {
    const b = (label, ic, fn) => button(label, { icon: ic, iconOnly: true, kind: 'ghost small', onclick: fn });
    return h('span', { class: 'ie-objbtns' },
      b('Raise to the top', 'front', () => this.order('top')), b('Raise', 'forward', () => this.order('up')), b('Lower', 'backward', () => this.order('down')), b('Lower to the bottom', 'back-layer', () => this.order('bottom')),
      b('Align', 'align-center', (e) => menu(e.currentTarget, [
        { label: 'Left edges', icon: 'align-left', onclick: () => this.align('left') }, { label: 'Centres (across)', icon: 'align-center', onclick: () => this.align('center') },
        { label: 'Right edges', icon: 'align-right', onclick: () => this.align('right') }, { label: 'Top edges', onclick: () => this.align('top') },
        { label: 'Middles (up and down)', onclick: () => this.align('middle') }, { label: 'Bottom edges', onclick: () => this.align('bottom') }, '-',
        { label: 'Distribute across', icon: 'distribute', onclick: () => this.align('dist-h') }, { label: 'Distribute up and down', icon: 'distribute', onclick: () => this.align('dist-v') }])),
      b('Group', 'group', () => this.group()), b('Ungroup', 'ungroup', () => this.ungroup()),
      b('Flip horizontally', 'flip-h', () => this.flipObjects(true)), b('Flip vertically', 'flip-v', () => this.flipObjects(false)),
      b('To path (edit its nodes)', 'nodes', () => { this.toPath(); this.setTool('nodes'); }),
      b('Duplicate', 'copy', () => this.duplicateObjects()), b('Delete', 'trash', () => this.deleteObjects()));
  }

  setSketches(visible) {
    const sk = this.layers.filter((l) => l.kind === 'sketch');
    if (!sk.length) return;
    this.step(visible ? 'Show the sketches' : 'Hide the sketches', [], () => sk.forEach((l) => { l.visible = visible; this.styleLayer(l); }));
    this.renderSide();
  }

  clearSketches() {
    const sk = this.layers.filter((l) => l.kind === 'sketch');
    this.step('Clear the sketches', [], () => sk.forEach((l) => { l.el.innerHTML = ''; }));
  }

  // ------------------------------------------------------------------ colours
  colourWell() {
    this.fgIn = h('input', { type: 'color', value: this.fg, class: 'ie-fg', 'aria-label': 'Foreground colour', title: 'Foreground colour (painting, filling)', oninput: (e) => { this.fg = e.target.value; this.opt.fg = this.fg; storeOpt(this.opt); this.colourPicked(this.fg, true); } });
    this.bgIn = h('input', { type: 'color', value: this.bg, class: 'ie-bg', 'aria-label': 'Background colour', title: 'Background colour (gradients)', oninput: (e) => { this.bg = e.target.value; this.opt.bg = this.bg; storeOpt(this.opt); } });
    const swatches = ['#000000', '#ffffff', '#e03131', '#f08c00', '#fab005', '#2f9e44', '#1971c2', '#7048e8', '#868e96'].map((c) =>
      h('button', { type: 'button', class: 'ie-swatch', style: { background: c }, 'aria-label': 'Colour ' + c, title: c, onclick: () => { this.fg = c; this.opt.fg = c; storeOpt(this.opt); this.paintWell(); this.colourPicked(c); } }));
    return h('div', { class: 'ie-colours' }, h('div', { class: 'ie-well' }, this.fgIn, this.bgIn),
      button('Swap the colours (X)', { icon: 'refresh', iconOnly: true, kind: 'ghost tiny', onclick: () => this.swapColours() }), h('div', { class: 'ie-swatches' }, swatches));
  }
  paintWell() { if (this.fgIn) { this.fgIn.value = this.fg; this.bgIn.value = this.bg; } if (this.pickOnce) { const f = this.pickOnce; this.pickOnce = null; f(this.fg); } }
  swapColours() { [this.fg, this.bg] = [this.bg, this.fg]; this.opt.fg = this.fg; this.opt.bg = this.bg; storeOpt(this.opt); this.paintWell(); }

  // ------------------------------------------------------------------ the panels on the right
  toggleSide(force) {
    this.sideHidden = force === undefined ? !this.sideHidden : !force;
    this.root.classList.toggle('side-hidden', !!this.sideHidden);
    this.root.classList.toggle('side-shown', !this.sideHidden);
    requestAnimationFrame(() => this.drawUi());
  }

  renderSide() {
    if (!this.sideEl || !this.info) return;
    this.sideLayers = this.layers.length + ':' + this.active;
    const tabs = [['layers', 'Layers', 'layers'], ['adjust', 'Colours', 'adjust'], ['filters', 'Filters', 'filters'], ['history', 'History', 'history'],
      ...((this.o.chat || this.o.ask) && !this.o.attach ? [['mona', 'Mona', 'ai']] : [])];
    if (!tabs.some((t) => t[0] === this.panel)) this.panel = 'layers';
    const keepChat = this.panel === 'mona' && this.chatView && this.sideEl.querySelector('.ie-mona[data-mounted]');
    const head = h('div', { class: 'ie-side-tabs', role: 'tablist' }, tabs.map(([k, l, ic]) => h('button', { type: 'button', role: 'tab', class: 'ie-side-tab' + (this.panel === k ? ' on' : ''), 'aria-selected': String(this.panel === k),
      onclick: () => { this.panel = k; this.opt.panel = k; storeOpt(this.opt); if (k === 'mona' && this.o.chat) this.showMona(); else this.renderSide(); } }, icon(ic), h('span', {}, l))),
    button('Close the panels', { icon: 'close', iconOnly: true, kind: 'ghost tiny ie-side-close', onclick: () => this.toggleSide(false) }));
    if (keepChat) { const old = this.sideEl.querySelector('.ie-side-tabs'); if (old) old.replaceWith(head); return; }
    let body;
    if (this.panel === 'layers') body = this.layersPanel();
    else if (this.panel === 'adjust' || this.panel === 'filters') {
      const kind = this.panel === 'adjust' ? 'adjust' : 'filter', list = kind === 'adjust' ? ALL_ADJUSTMENTS : ALL_FILTERS;
      const groups = new Map();
      for (const sp of list) { const g = (sp[4] || '').split(' › ')[1] || (kind === 'adjust' ? 'Colours' : 'Filters'); if (!groups.has(g)) groups.set(g, []); groups.get(g).push(sp); }
      body = h('div', { class: 'ie-list' }, h('div', { class: 'ie-live-host' }), [...groups.entries()].map(([g, items]) => h('details', { class: 'ie-group', open: groups.size < 4 || g === 'Colours' || g === 'Blur' },
        h('summary', {}, g, h('span', { class: 'muted small-text' }, String(items.length))),
        items.map((sp) => h('button', { type: 'button', class: 'ie-item', onclick: () => this.liveEdit(kind, sp) }, h('span', {}, sp[1]))))));
    } else if (this.panel === 'history') {
      body = h('div', { class: 'ie-list' }, h('p', { class: 'muted pad' }, 'Loading…'));
      this.historyPanel().then((box) => { if (this.panel === 'history' && body.isConnected) put(body, box); });
    } else body = this.monaPanel();
    put(this.sideEl, head, body);
  }

  monaPanel() {
    const chips = ['Do what I sketched, properly, and remove my sketches', 'Remove the background', 'Clean it up for a publication', 'Make the text and lines sharper and larger', 'Straighten it and crop the edges'];
    const quick = h('div', { class: 'ie-chips' }, chips.map((c) => h('button', { type: 'button', class: 'chip', onclick: () => this.ask(c) }, c)));
    if (this.o.chat) return h('div', { class: 'ie-mona-wrap' }, quick, h('div', { class: 'ie-mona' }, h('p', { class: 'muted pad' }, 'Opening the chat…')));
    return h('div', { class: 'ie-mona-wrap' }, h('p', { class: 'muted small-text pad' }, 'Sketch on the picture what you want (the red pen), then tell Mona. She sees the picture and your sketch, uses every tool of the editor, and each change she makes can be undone.'), quick,
      h('div', { class: 'ie-ask' }, this.askBox, button('Send to Mona', { icon: 'arrow-up', iconOnly: true, kind: 'primary small', onclick: () => this.ask() })));
  }

  layersPanel() {
    const list = h('div', { class: 'ie-layers' });
    for (const la of [...this.layers].reverse()) {
      const thumb = la.kind === 'raster' ? (() => { const c = canvas(40, Math.max(8, Math.round(40 * this.H / this.W))); c.getContext('2d').drawImage(la.el, 0, 0, c.width, c.height); c.className = 'ie-thumb'; return c; })()
        : h('span', { class: 'ie-thumb icon-thumb' }, icon(la.kind === 'sketch' ? 'marker' : 'shape'));
      const row = h('div', { class: 'ie-layer-row' + (la.id === this.active ? ' on' : '') + (la.kind === 'sketch' ? ' sketch' : ''), draggable: 'true', 'data-layer': la.id,
        onclick: () => { this.active = la.id; this.renderSide(); this.picked = []; this.drawUi(); } },
      h('button', { type: 'button', class: 'ie-eye', 'aria-label': la.visible ? 'Hide ' + la.name : 'Show ' + la.name, title: la.visible ? 'Hide' : 'Show',
        onclick: (e) => { e.stopPropagation(); this.step(la.visible ? 'Hide a layer' : 'Show a layer', [], () => { la.visible = !la.visible; this.styleLayer(la); }); this.renderSide(); } }, icon(la.visible ? 'eye' : 'eye-off')),
      thumb,
      la.mask ? (() => { const c = canvas(40, Math.max(8, Math.round(40 * this.H / this.W))); c.getContext('2d').drawImage(la.mask, 0, 0, c.width, c.height);
        c.className = 'ie-thumb mask' + (this.maskEdit && la.id === this.active ? ' editing' : ''); c.title = 'The mask: click to paint on it (black hides, white shows)';
        c.addEventListener('click', (e) => { e.stopPropagation(); this.active = la.id; this.toggleMaskEdit(); }); return c; })() : null,
      h('span', { class: 'ie-layer-name', title: { raster: 'Pixels', vector: 'Shapes', sketch: 'Sketch for Mona (not in the file)' }[la.kind] }, la.name),
      la.kind !== 'raster' && this.objs(la).length ? h('button', { type: 'button', class: 'ie-obj-toggle', title: 'Its shapes', 'aria-label': 'Show its shapes',
        onclick: (e) => { e.stopPropagation(); this.openObjects = { ...(this.openObjects || {}), [la.id]: !(this.openObjects || {})[la.id] }; this.renderSide(); } },
      String(this.objs(la).length), icon((this.openObjects || {})[la.id] ? 'chevron-up' : 'chevron-down')) : null,
      la.locked ? icon('lock') : null,
      button('Layer options', { icon: 'more', iconOnly: true, kind: 'ghost tiny', onclick: (e) => { e.stopPropagation(); this.layerMenu(e.currentTarget, la); } }));
      // 0.32.2: drag a layer up or down (mouse, pen or finger; a line shows where it goes); shapes dropped on it move into it
      row.draggable = false; row.removeAttribute('draggable');
      row._layer = la;
      row.addEventListener('pointerdown', (e) => this.startRowDrag(e, { layer: la }));
      list.append(row);
      // 0.32.1: the shapes of a shapes layer, each one to pick, hide or delete — also the ones drawn days ago
      const showObjs = (this.openObjects || {})[la.id] ?? (la.id === this.active && la.kind !== 'raster');
      if (la.kind !== 'raster' && showObjs) list.append(h('div', { class: 'ie-objs' }, this.objectRows(la)));
    }
    const la = this.layer();
    const props = la ? h('div', { class: 'ie-layer-props' },
      h('label', { class: 'ie-slider' }, h('span', {}, 'Opacity'), h('input', { type: 'range', min: 0, max: 1, step: 0.01, value: la.opacity, 'aria-label': 'Opacity of the layer',
        oninput: (e) => { la.opacity = +e.target.value; this.styleLayer(la); }, onchange: () => { this.changed([]); } }), h('span', { class: 'ie-val' }, Math.round(la.opacity * 100) + ' %')),
      h('label', { class: 'ie-slider' }, h('span', {}, 'Mode'), h('select', { 'aria-label': 'Blend mode', onchange: (e) => { this.step('Blend mode', [], () => { la.blend = e.target.value; this.styleLayer(la); }); } },
        BLENDS.map((b) => h('option', { value: b, selected: la.blend === b }, BLEND_LABEL[b]))))) : null;
    const add = h('div', { class: 'row ie-layer-add' },
      button('Pixels', { icon: 'plus', kind: 'small', title: 'New pixel layer (for painting)', onclick: () => { const b = this.snap([]); const n = this.addLayer('raster'); this.pushHistory('New layer', b, this.snap([n.id])); this.renderSide(); } }),
      button('Shapes', { icon: 'plus', kind: 'small', title: 'New shapes layer (vector)', onclick: () => { const b = this.snap([]); this.addLayer('vector'); this.pushHistory('New layer', b, this.snap([])); this.renderSide(); } }),
      button('Picture…', { icon: 'image', kind: 'small', title: 'Add a picture file as a layer', onclick: async () => { const { pickFiles } = await import('./latex.js'); const [f] = await pickFiles('image/*'); if (f) this.pasteImage(f); } }));
    return h('div', { class: 'ie-layers-panel' }, list, props, add);
  }

  moveLayer(id, toId) {
    const from = this.layers.findIndex((l) => l.id === id), to = this.layers.findIndex((l) => l.id === toId);
    if (from < 0 || to < 0) return;
    this.step('Move a layer', [], () => { const [la] = this.layers.splice(from, 1); this.layers.splice(to, 0, la); this.layout(); });
    this.renderSide();
  }

  layerMenu(anchor, la) {
    const i = this.layers.indexOf(la);
    menu(anchor, [
      { label: 'Rename…', icon: 'rename', onclick: async () => { const n = await promptDialog('Rename the layer', 'Name', la.name); if (n) { this.step('Rename', [], () => { la.name = n; }); this.renderSide(); } } },
      { label: 'Duplicate', icon: 'copy', onclick: () => this.duplicateLayer(la) },
      i < this.layers.length - 1 ? { label: 'Raise', icon: 'arrow-up', onclick: () => this.moveLayer(la.id, this.layers[i + 1].id) } : null,
      i > 0 ? { label: 'Lower', icon: 'arrow-down', onclick: () => this.moveLayer(la.id, this.layers[i - 1].id) } : null,
      i > 0 && la.kind === 'raster' ? { label: 'Merge down', icon: 'merge', onclick: () => this.mergeDown(la) } : null,
      la.kind === 'vector' || la.kind === 'sketch' ? { label: 'To pixels (rasterize)', icon: 'image', onclick: () => this.rasterize(la) } : null,
      la.kind === 'raster' ? { label: 'Fill with the background colour', onclick: () => { this.active = la.id; this.fillSelection(this.bg); } } : null,
      { label: la.locked ? 'Unlock' : 'Lock', icon: la.locked ? 'unlock' : 'lock', onclick: () => { this.step(la.locked ? 'Unlock' : 'Lock', [], () => { la.locked = !la.locked; }); this.pointerFor(); this.renderSide(); } },
      this.layers.length > 1 ? { label: 'Delete', icon: 'trash', danger: true, onclick: () => this.deleteLayer(la) } : null,
    ]);
  }

  duplicateLayer(la) {
    this.step('Duplicate layer', [], () => {
      const c = { ...la, id: uid().slice(0, 8), name: la.name + ' copy' };
      c.el = la.kind === 'raster' ? copyCanvas(la.el) : la.el.cloneNode(true);
      if (la.kind === 'raster') this.dirtyPx.add(c.id);
      this.layers.splice(this.layers.indexOf(la) + 1, 0, c);
      this.active = c.id;
      this.layout();
    });
    this.dirtyPx.add(this.active);
    this.renderSide();
  }

  deleteLayer(la) {
    this.step('Delete layer', la.kind === 'raster' ? [la.id] : [], () => { this.layers = this.layers.filter((l) => l !== la); this.active = (this.layers[this.layers.length - 1] || {}).id; this.layout(); });
    this.renderSide();
  }

  mergeDown(la) {
    const i = this.layers.indexOf(la);
    const below = this.layers.slice(0, i).reverse().find((l) => l.kind === 'raster');
    if (!below) return;
    this.step('Merge down', [below.id, la.id], () => {
      const k = below.el.getContext('2d');
      k.globalAlpha = la.opacity; k.globalCompositeOperation = la.blend === 'normal' ? 'source-over' : la.blend;
      if (la.visible) k.drawImage(la.el, 0, 0);
      k.globalAlpha = 1; k.globalCompositeOperation = 'source-over';
      this.layers = this.layers.filter((l) => l !== la);
      this.active = below.id;
      this.layout();
    });
    this.renderSide();
  }

  async rasterize(la) {
    const im = la.el.childElementCount ? await this.svgImage(la.el.innerHTML) : null;
    this.step('To pixels', [], () => {
      const c = canvas(this.W, this.H);
      if (im) c.getContext('2d').drawImage(im, 0, 0, this.W, this.H);
      const n = { id: uid().slice(0, 8), name: la.name, kind: 'raster', visible: la.visible, opacity: la.opacity, blend: la.blend, locked: false, el: c };
      this.layers.splice(this.layers.indexOf(la), 1, n);
      this.dirtyPx.add(n.id);
      this.active = n.id;
      this.layout();
    });
    this.dirtyPx.add(this.active);
    this.renderSide();
  }

  // ------------------------------------------------------------------ keys
  onKey(e) {
    if (this.gone || !this.root.isConnected) return;
    const tag = (e.target && e.target.tagName) || '';
    if (['INPUT', 'TEXTAREA', 'SELECT'].includes(tag) || (e.target && e.target.isContentEditable)) return;
    if (document.querySelector('.overlay') && !this.root.closest('.overlay')) return;     // a dialog is open over the editor
    if (this.o.compact && !this.root.contains(document.activeElement)) return;
    const mod = e.ctrlKey || e.metaKey, k = e.key;
    const handled = () => { e.preventDefault(); e.stopPropagation(); };
    if (k === ' ' && !mod) { if (!this.spaceDown) { this.spaceDown = true; this.viewport.classList.add('panning'); window.addEventListener('keyup', (ev) => { if (ev.key === ' ') { this.spaceDown = false; this.viewport.classList.remove('panning'); } }, { once: true }); } handled(); return; }
    if (mod && (k === 'z' || k === 'Z')) { if (e.shiftKey) this.redo(); else this.undo(); handled(); return; }
    if (mod && k === 'y') { this.redo(); handled(); return; }
    if (mod && (k === 'a' || k === 'A')) { if (e.shiftKey) this.selectNone(); else if ((this.layer() || {}).kind !== 'raster') { this.picked = this.objs(this.layer()); this.drawUi(); this.renderOpts(); } else this.selectAll(); handled(); return; }
    if (mod && k === 'i') { this.selectInvert(); handled(); return; }
    if (mod && k === 'c') { this.copySelection(); handled(); return; }
    if (mod && k === 'x') { this.copySelection(true); handled(); return; }
    if (mod && k === 'd') { this.duplicateObjects(); handled(); return; }
    if (mod && (k === 'g' || k === 'G')) { if (e.shiftKey) this.ungroup(); else this.group(); handled(); return; }
    if (mod && k === 's') { this.flush(); handled(); return; }
    if (mod && (k === '0')) { this.fit(); handled(); return; }
    if (mod) {                                       // the other shortcuts of the menus
      const want = 'Ctrl+' + (e.altKey ? 'Alt+' : '') + (e.shiftKey && k.length !== 1 ? 'Shift+' : e.shiftKey && /[a-z]/i.test(k) ? 'Shift+' : '') + (k.length === 1 ? k.toUpperCase() : k);
      const all = this.commandList().filter((c) => c.keys && (c.keys === want || c.keys.replace('Shift+Ctrl+', 'Ctrl+Shift+') === want) && (!c.when || c.when(this)));
      // shapes picked: the shape and path commands first (Ctrl+K combines them, on pixels it is Curves)
      const cmd = (this.picked.length && all.find((c) => /^(Path|Shapes|Text)/.test(c.menu))) || all.find((c) => !/^(Path|Shapes)/.test(c.menu)) || all[0];
      if (cmd) { this.runCommand(cmd.id, {}, true); handled(); }
      return;
    }
    if (k === 'Escape') {
      if (this.menuOpen && this.closeMenus) this.closeMenus();
      else if (this.root.querySelector('.ie-palette')) this.root.querySelector('.ie-palette').remove();
      else if (this.persp) this.cancelPerspective();
      else if (this.pen) { this.pen = null; this.act = null; this.drawUi(); }
      else if (this.cropBox) { this.cropBox = null; this.renderOpts(); this.drawUi(); }
      else if (this.picked.length) { this.picked = []; this.drawUi(); this.renderOpts(); }
      else if (this.sel) this.selectNone();
      else if (this.o.close && !this.o.compact) this.o.close();
      handled(); return;
    }
    if (k === 'Enter') { if (this.pen) this.finishPen(); else if (this.cropBox) { const b = this.cropBox; this.cropBox = null; this.crop(b); } handled(); return; }
    if (k === 'Delete' || k === 'Backspace') { if (this.picked.length) this.deleteObjects(); else this.clearSelection(); handled(); return; }
    if (k.startsWith('Arrow') && this.picked.length) {
      const d = e.shiftKey ? 10 : 1, m = new DOMMatrix().translate(k === 'ArrowLeft' ? -d : k === 'ArrowRight' ? d : 0, k === 'ArrowUp' ? -d : k === 'ArrowDown' ? d : 0);
      this.step('Nudge', [], () => this.picked.forEach((el) => this.transformEl(el, m))); this.drawUi(); handled(); return;
    }
    if (k === '[' || k === ']') { this.opt.size = clamp(Math.round(this.opt.size * (k === ']' ? 1.2 : 1 / 1.2)), 1, 400); storeOpt(this.opt); this.renderOpts(); this.drawUi(); handled(); return; }
    if (k === '+' || k === '=') { this.zoomAt(this.z * 1.25); handled(); return; }
    if (k === '-') { this.zoomAt(this.z / 1.25); handled(); return; }
    if (k === '0') { this.fit(); handled(); return; }
    if (k === '1') { this.zoomAt(1); handled(); return; }
    if (k === 'x' || k === 'X') { if (!e.shiftKey) { this.swapColours(); handled(); return; } }
    if (k === '/') { this.openPalette(); handled(); return; }
    if (k === 'Tab') { this.toggleSide(); handled(); return; }
    const want = (e.shiftKey ? 'Shift+' : '') + (k.length === 1 ? k.toUpperCase() : k);
    const tool = TOOLS.find((t) => t[5] === want);
    if (tool) { this.setTool(tool[0]); handled(); return; }
    const cmd = this.commandList().find((c) => c.keys === want && !c.id.startsWith('tool-'));
    if (cmd) { this.runCommand(cmd.id, {}, true); handled(); }
  }
}

Object.assign(ImageEditor.prototype, extras);        // 0.32.1: masks, guides, the new tools, path operations, history, Mona's commands

// a blur that only needs ImageData (the blur and sharpen brush)
function blurCopy(img, r) {
  const { width: w, height: hh, data } = img, src = new Uint8ClampedArray(data), rr = Math.max(1, Math.round(r));
  for (let y = 0; y < hh; y += 1) for (let x = 0; x < w; x += 1) {
    let s0 = 0, s1 = 0, s2 = 0, n = 0;
    for (let dy = -rr; dy <= rr; dy += 1) { const yy = y + dy; if (yy < 0 || yy >= hh) continue; for (let dx = -rr; dx <= rr; dx += 1) { const xx = x + dx; if (xx < 0 || xx >= w) continue; const o = (yy * w + xx) * 4; s0 += src[o]; s1 += src[o + 1]; s2 += src[o + 2]; n += 1; } }
    const o = (y * w + x) * 4; data[o] = s0 / n; data[o + 1] = s1 / n; data[o + 2] = s2 / n;
  }
  return img;
}

// ====================================================================== where pictures are used
// The \includegraphics around a line of a .tex file → the picture's file in the project (with the usual extensions)
export function graphicsAt(text, line, files, graphicsPath = []) {
  const lines = String(text || '').split('\n');
  const near = [];
  for (let d = 0; d <= 6; d += 1) for (const l of d ? [line - d, line + d] : [line]) if (l >= 1 && l <= lines.length) near.push(lines[l - 1]);
  for (const l of near) {
    const m = /\\includegraphics\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}/.exec(l) || /\\includesvg\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}/.exec(l);
    if (m) { const f = resolveGraphic(m[1].trim(), files, graphicsPath); if (f) return f; }
  }
  return '';
}

export function resolveGraphic(name, files, graphicsPath = []) {
  const set = new Set(files);
  const bases = ['', ...graphicsPath.map((g) => g.replace(/\/?$/, '/'))];
  for (const b of bases) {
    const p = (b + name).replace(/^\.\//, '');
    if (set.has(p) && (EDITABLE.test(p) || /\.pdf$/i.test(p))) return p;
    for (const ext of ['.png', '.jpg', '.jpeg', '.pdf', '.svg', '.webp']) if (set.has(p + ext) && (EDITABLE.test(p + ext) || ext === '.pdf')) return p + ext;
  }
  return '';
}

export function graphicsPaths(text) {
  const m = /\\graphicspath\s*\{((?:\s*\{[^}]*\})+)\s*\}/.exec(String(text || ''));
  return m ? [...m[1].matchAll(/\{([^}]*)\}/g)].map((x) => x[1]) : [];
}
