// 0.26: a board to think on: handwriting (pen pressure, the hand may rest on the glass), shapes, text and formulas,
// pictures, on a sheet without edges. Beside a chat or on its own page. Mona sees it, and turns handwriting into notes,
// to-dos or a 3D model. It is saved by itself and is the same on every device.
import { api } from './api.js';
import { h, icon, button, toast, menu, put, dialog, promptDialog, popover } from './ui.js';
import { bounds, draw, hit, ink, INK, moved, picture, scaled, textSize, toPng } from './boarddraw.js';
import { toHtml, hasMath } from './formula.js';
import { readPhoto, svgUrl, chooseModel } from './capture.js';
import { TodoView } from './todo.js';
import { pickFiles } from './latex.js';
import { saveAs } from './save.js';

const PREF = 'mona-board-tool';
const load = () => { try { return JSON.parse(localStorage.getItem(PREF) || '{}') || {}; } catch { return {}; } };
const id = () => Math.random().toString(36).slice(2, 10);
const SHAPES = [['line', 'Line', 'sketch-line'], ['arrow', 'Arrow', 'arrow-shape'], ['rect', 'Rectangle', 'sketch-rect'], ['ellipse', 'Ellipse', 'sketch-circle']];
const PAPERS = [['dots', 'Dots'], ['lines', 'Lines'], ['squares', 'Squares'], ['none', 'Plain']];

export class BoardPane {
  constructor(ref, ctx) {
    this.ref = ref; this.ctx = ctx;
    this.items = []; this.undoList = []; this.redoList = [];
    this.view = { x: 0, y: 0, k: 1 };
    this.sel = new Set();
    this.o = Object.assign({ tool: 'pen', shape: 'line', color: 'auto', size: 2.6 }, load());
    if (!['pen', 'marker', 'eraser', 'select', 'text', 'shape', 'move'].includes(this.o.tool)) this.o.tool = 'pen';
    this.touches = new Map();
  }

  async mount(host) {
    this.canvas = h('canvas', { class: 'board-canvas', tabindex: '0', 'aria-label': 'Board' });
    this.mathEl = h('div', { class: 'board-math' });
    this.stage = h('div', { class: 'board-stage' }, this.canvas, this.mathEl);
    this.toolsEl = h('div', { class: 'board-tools', role: 'toolbar', 'aria-label': 'Drawing tools' });
    this.selEl = h('div', { class: 'board-sel', hidden: true });
    this.stage.append(this.toolsEl, this.selEl);
    host.classList.add('board-pane');
    host.append(h('div', { class: 'pane-bar board-bar' },
      button('To a note', { icon: 'notes', kind: 'small', title: 'Read the handwriting into a note', onclick: () => this.toNote() }),
      button('To the to-do list', { icon: 'todo', kind: 'small', title: 'Read the handwriting as tasks', onclick: () => this.toTodo() }),
      button('To a 3D model', { icon: 'cube', kind: 'small', title: 'Mona builds what is sketched', onclick: () => this.askMona(`Build a 3D model of what I sketched on the board “${this.ref}”. Take the sizes written on it, make the main ones adjustable, and tell me what you had to guess.`, true) }),
      button('Ask Mona', { icon: 'ai', kind: 'small', onclick: () => this.askMona(`On the board “${this.ref}”: `, false) }),
      h('span', { class: 'spacer' }),
      button('More', { icon: 'more', iconOnly: true, kind: 'ghost small', onclick: (e) => this.more(e.currentTarget) })), this.stage);
    const r = await api.get('/api/v1/boards/' + encodeURIComponent(this.ref));
    this.take(r);
    this.bind();
    this.obs = new ResizeObserver(() => this.resize());
    this.obs.observe(this.stage);
    this.themeObs = new MutationObserver(() => this.render());
    this.themeObs.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'data-tone', 'style'] });
    this.resize();
    this.fitAll(true);
    this.renderTools();
  }

  destroy() { if (this.dirty) this.save(); this.gone = true; if (this.obs) this.obs.disconnect(); if (this.themeObs) this.themeObs.disconnect(); }
  show() { this.resize(); }
  dark() { const c = getComputedStyle(this.stage).backgroundColor.match(/\d+/g) || [255, 255, 255]; return +c[0] + +c[1] + +c[2] < 380; }

  take(r) {
    this.items = (r.data.items || []).filter((i) => i && i.id);
    this.paper = r.data.paper || 'dots';
    this.mtime = r.mtime;
    this.base = this.items;
  }

  // ------------------------------------------------------------ drawing the screen
  resize() {
    const w = this.stage.clientWidth, hh = this.stage.clientHeight;
    if (!w || !hh) return;
    this.dpr = Math.min(3, window.devicePixelRatio || 1);
    if (this.canvas.width !== Math.round(w * this.dpr) || this.canvas.height !== Math.round(hh * this.dpr)) { this.canvas.width = Math.round(w * this.dpr); this.canvas.height = Math.round(hh * this.dpr); }
    this.w = w; this.hh = hh;
    this.paint();
  }

  render() { if (this.frame) return; this.frame = requestAnimationFrame(() => { this.frame = 0; this.paint(); }); }

  paint() {
    if (!this.w) return;
    const ctx = this.canvas.getContext('2d'), d = this.dpr, { x, y, k } = this.view;
    const dark = this.dark();
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
    ctx.setTransform(d, 0, 0, d, 0, 0);
    this.sheet(ctx, dark);
    ctx.setTransform(d * k, 0, 0, d * k, d * x, d * y);
    const seen = [-x / k, -y / k, (this.w - x) / k, (this.hh - y) / k];
    const math = [];
    const skip = (it) => { if (!hasMath(it.text)) return false; math.push(it); return true; };
    for (const it of this.items) {
      if (it.id === this.editing || (this.hidden && this.hidden.has(it.id))) continue;
      const b = bounds(it);
      if (b[0] > seen[2] || b[2] < seen[0] || b[1] > seen[3] || b[3] < seen[1]) continue;
      draw(ctx, it, dark, { skipMath: skip, ready: () => this.render() });
    }
    if (this.live) draw(ctx, this.live, dark);
    if (this.lasso) { ctx.strokeStyle = ink('blue', dark); ctx.lineWidth = 1.2 / k; ctx.setLineDash([5 / k, 4 / k]); ctx.beginPath(); this.lasso.forEach(([a, b], i) => (i ? ctx.lineTo(a, b) : ctx.moveTo(a, b))); ctx.stroke(); ctx.setLineDash([]); }
    if (this.sel.size) {
      const b = this.selBounds();
      ctx.strokeStyle = ink('blue', dark); ctx.lineWidth = 1.2 / k; ctx.setLineDash([5 / k, 4 / k]); ctx.strokeRect(b[0] - 4 / k, b[1] - 4 / k, b[2] - b[0] + 8 / k, b[3] - b[1] + 8 / k); ctx.setLineDash([]);
      ctx.fillStyle = ink('blue', dark); ctx.beginPath(); ctx.arc(b[2] + 4 / k, b[3] + 4 / k, 6 / k, 0, 7); ctx.fill();
      this.selEl.hidden = !!this.drag;
      this.selEl.style.left = Math.max(6, Math.min(this.w - 190, b[0] * k + x)) + 'px';
      this.selEl.style.top = Math.max(6, b[1] * k + y - 46) + 'px';
    } else this.selEl.hidden = true;
    // formulas are set in type, over the canvas
    put(this.mathEl, math.map((it) => h('div', { class: 'board-formula', style: { transform: `translate(${it.x * k + x}px, ${it.y * k + y}px) scale(${k})`, fontSize: it.size + 'px', color: ink(it.color || 'auto', dark) }, html: String(it.text).split('\n').map((l) => toHtml(l, false)).join('<br>') })));
  }

  sheet(ctx, dark) {
    if (this.paper === 'none') return;
    const { x, y, k } = this.view;
    let step = 28 * k; while (step < 14) step *= 2; while (step > 60) step /= 2;
    ctx.fillStyle = ctx.strokeStyle = dark ? 'rgba(255,255,255,.13)' : 'rgba(0,0,0,.12)';
    const ox = ((x % step) + step) % step, oy = ((y % step) + step) % step;
    if (this.paper === 'dots') { for (let a = ox; a < this.w; a += step) for (let b = oy; b < this.hh; b += step) ctx.fillRect(a - 0.75, b - 0.75, 1.5, 1.5); return; }
    ctx.lineWidth = 0.6; ctx.beginPath();
    for (let b = oy; b < this.hh; b += step) { ctx.moveTo(0, b); ctx.lineTo(this.w, b); }
    if (this.paper === 'squares') for (let a = ox; a < this.w; a += step) { ctx.moveTo(a, 0); ctx.lineTo(a, this.hh); }
    ctx.stroke();
  }

  fitAll(first = false) {
    if (!this.items.length || !this.w) { this.view = { x: 40, y: 40, k: 1 }; this.render(); return; }
    const bs = this.items.map(bounds);
    const b = [Math.min(...bs.map((v) => v[0])), Math.min(...bs.map((v) => v[1])), Math.max(...bs.map((v) => v[2])), Math.max(...bs.map((v) => v[3]))];
    const k = Math.min(first ? 1 : 2, (this.w - 60) / (b[2] - b[0] || 1), (this.hh - 110) / (b[3] - b[1] || 1));
    this.view = { k, x: this.w / 2 - k * (b[0] + b[2]) / 2, y: 60 + (this.hh - 60) / 2 - k * (b[1] + b[3]) / 2 };
    this.render();
  }

  zoom(f, cx, cy) { const k = Math.max(0.08, Math.min(12, this.view.k * f)), g = k / this.view.k; this.view = { k, x: cx - (cx - this.view.x) * g, y: cy - (cy - this.view.y) * g }; this.render(); }
  at(e) { const r = this.canvas.getBoundingClientRect(); return [(e.clientX - r.left - this.view.x) / this.view.k, (e.clientY - r.top - this.view.y) / this.view.k]; }

  // ------------------------------------------------------------ pen, finger, mouse
  bind() {
    const c = this.canvas;
    // iPadOS: what the pencil writes here is a drawing, not handwriting for a text field, and nothing scrolls or selects
    for (const t of ['touchstart', 'touchmove']) c.addEventListener(t, (e) => e.preventDefault(), { passive: false });
    c.addEventListener('pointerdown', (e) => this.down(e));
    c.addEventListener('pointermove', (e) => this.move(e));
    for (const t of ['pointerup', 'pointercancel']) c.addEventListener(t, (e) => this.up(e, t === 'pointercancel'));
    c.addEventListener('contextmenu', (e) => e.preventDefault());
    c.addEventListener('dblclick', (e) => { const [x, y] = this.at(e); const t = [...this.items].reverse().find((i) => i.type === 'text' && hit(i, x, y, 4)); if (t) this.write(t); });
    c.addEventListener('wheel', (e) => { e.preventDefault(); const r = c.getBoundingClientRect(); if (e.ctrlKey || e.metaKey) this.zoom(Math.exp(-e.deltaY * 0.01), e.clientX - r.left, e.clientY - r.top); else { this.view.x -= e.shiftKey ? e.deltaY : e.deltaX; this.view.y -= e.shiftKey ? 0 : e.deltaY; this.render(); } }, { passive: false });
    c.addEventListener('keydown', (e) => this.key(e));
    this.stage.addEventListener('paste', (e) => this.paste(e));
    this.stage.addEventListener('dragover', (e) => { e.preventDefault(); e.stopPropagation(); });
    this.stage.addEventListener('drop', (e) => { e.preventDefault(); e.stopPropagation(); for (const f of e.dataTransfer.files) if (/^image\//.test(f.type)) this.addPicture(f, this.at(e)); });
  }

  down(e) {
    this.commitText();
    this.canvas.focus({ preventScroll: true });
    if (e.pointerType === 'pen') {                                       // from now on fingers and the palm only move the sheet
      this.pen = true; this.penDown = true;
      if (this.ptr !== null && this.ptr !== undefined) this.cancelLive();                   // what the resting hand had begun
      this.touches.clear(); this.pinch = null;
    }
    if (e.pointerType === 'touch') {
      if (this.penDown) return;                                          // the hand rests on the glass while the pencil draws
      this.touches.set(e.pointerId, [e.clientX, e.clientY]);
      if (this.touches.size === 2) { this.cancelLive(); this.pinch = this.pinchState(); return; }
      if (this.touches.size > 2 || this.live) return;
    }
    this.canvas.setPointerCapture(e.pointerId);
    const [x, y] = this.at(e);
    const finger = e.pointerType === 'touch' && this.pen;
    let tool = this.o.tool;
    if (finger || e.button === 1 || e.button === 2 || this.space) tool = 'move';
    if (e.pointerType === 'pen' && (e.buttons & 32 || e.button === 5)) tool = 'eraser';           // the other end of the pen
    this.ptr = e.pointerId; this.active = tool;
    if (tool === 'move') { this.panFrom = [e.clientX, e.clientY, this.view.x, this.view.y]; return; }
    if (tool === 'pen' || tool === 'marker') { this.live = { id: id(), type: 'pen', tool, color: tool === 'marker' && this.o.color === 'auto' ? 'orange' : this.o.color, size: this.o.size, pts: [+x.toFixed(1), +y.toFixed(1), this.force(e)] }; this.render(); return; }
    if (tool === 'eraser') { this.before = this.items; this.erase(x, y); return; }
    if (tool === 'shape') { this.live = { id: id(), type: this.o.shape, color: this.o.color, size: this.o.size, x1: x, y1: y, x2: x, y2: y }; return; }
    if (tool === 'text') { e.preventDefault(); if (e.pointerType === 'mouse') this.write(null, x, y); else this.writeAt = [x, y]; return; }      // (a tablet shows its keyboard only when the finger is lifted)
    // select: on the corner, on the selection, on a thing, or a loop around things
    if (this.sel.size) {
      const b = this.selBounds(), k = this.view.k;
      if (Math.hypot(x - b[2] - 4 / k, y - b[3] - 4 / k) < 16 / k) { this.drag = { kind: 'scale', from: this.items, b }; return; }
      if (x > b[0] && x < b[2] && y > b[1] && y < b[3]) { this.drag = { kind: 'move', from: this.items, x, y }; return; }
    }
    const top = [...this.items].reverse().find((i) => hit(i, x, y, 6 / this.view.k));
    if (top) { this.sel = new Set([top.id]); this.drag = { kind: 'move', from: this.items, x, y }; this.selTools(); this.render(); return; }
    this.sel.clear(); this.lasso = [[x, y]]; this.render();
  }

  force(e) { return e.pointerType === 'pen' && e.pressure ? +e.pressure.toFixed(2) : 0.5; }
  pinchState() { const [a, b] = [...this.touches.values()]; const r = this.canvas.getBoundingClientRect(); return { d: Math.hypot(a[0] - b[0], a[1] - b[1]), cx: (a[0] + b[0]) / 2 - r.left, cy: (a[1] + b[1]) / 2 - r.top }; }

  move(e) {
    if (this.touches.has(e.pointerId)) this.touches.set(e.pointerId, [e.clientX, e.clientY]);
    if (this.pinch && this.touches.size >= 2) { const p = this.pinchState(); this.view.x += p.cx - this.pinch.cx; this.view.y += p.cy - this.pinch.cy; this.zoom(p.d / (this.pinch.d || 1), p.cx, p.cy); this.pinch = p; return; }
    if (e.pointerId !== this.ptr) return;
    const tool = this.active;
    if (tool === 'move') { this.view.x = this.panFrom[2] + e.clientX - this.panFrom[0]; this.view.y = this.panFrom[3] + e.clientY - this.panFrom[1]; this.render(); return; }
    const [x, y] = this.at(e);
    if (this.live && this.live.type === 'pen') {
      const all = e.getCoalescedEvents && e.getCoalescedEvents().length ? e.getCoalescedEvents() : [e];
      const p = this.live.pts;
      for (const ev of all) {
        const [a, b] = this.at(ev), n = p.length;
        const lx = p[n - 3], ly = p[n - 2];
        const nx = lx + (a - lx) * 0.7, ny = ly + (b - ly) * 0.7;                            // a steadier hand
        if (Math.hypot(nx - lx, ny - ly) * this.view.k < 1) continue;
        p.push(+nx.toFixed(1), +ny.toFixed(1), +(p[n - 1] * 0.5 + this.force(ev) * 0.5).toFixed(2));
      }
      this.live = { ...this.live };
      this.render(); return;
    }
    if (this.live) {
      let [X, Y] = [x, y];
      if (e.shiftKey) { const dx = X - this.live.x1, dy = Y - this.live.y1; if (['rect', 'ellipse'].includes(this.live.type)) { const s = Math.max(Math.abs(dx), Math.abs(dy)); X = this.live.x1 + Math.sign(dx || 1) * s; Y = this.live.y1 + Math.sign(dy || 1) * s; } else { const a = Math.round(Math.atan2(dy, dx) / (Math.PI / 12)) * Math.PI / 12, L = Math.hypot(dx, dy); X = this.live.x1 + L * Math.cos(a); Y = this.live.y1 + L * Math.sin(a); } }
      this.live = { ...this.live, x2: X, y2: Y }; this.render(); return;
    }
    if (tool === 'eraser' && this.before) { this.erase(x, y); return; }
    if (this.drag) {
      const g = this.drag;
      if (g.kind === 'move') this.items = g.from.map((i) => (this.sel.has(i.id) ? moved(i, x - g.x, y - g.y) : i));
      else { const k = Math.max(0.05, Math.min(20, Math.max((x - g.b[0]) / (g.b[2] - g.b[0] || 1), (y - g.b[1]) / (g.b[3] - g.b[1] || 1)))); this.items = g.from.map((i) => (this.sel.has(i.id) ? scaled(i, g.b[0], g.b[1], k) : i)); }
      this.render(); return;
    }
    if (this.lasso) { this.lasso.push([x, y]); this.render(); }
  }

  up(e, cancelled) {
    this.touches.delete(e.pointerId);
    if (e.pointerType === 'pen') this.penDown = false;
    if (this.touches.size < 2) this.pinch = null;
    if (e.pointerId !== this.ptr) return;
    this.ptr = null;
    const [ex, ey] = this.at(e), tap = !cancelled && e.pointerType !== 'mouse' && { x: e.clientX, y: e.clientY, t: performance.now() };
    if (this.writeAt) { const w = this.writeAt; this.writeAt = null; this.active = ''; if (!cancelled) this.write([...this.items].reverse().find((i) => i.type === 'text' && hit(i, w[0], w[1], 4)) || null, w[0], w[1], true); return; }
    // two taps on a text open it (a double click, for a finger and the pencil)
    if (tap && this.lastTap && ['select', 'move'].includes(this.active) && tap.t - this.lastTap.t < 380 && Math.hypot(tap.x - this.lastTap.x, tap.y - this.lastTap.y) < 14) {
      const t = [...this.items].reverse().find((i) => i.type === 'text' && hit(i, ex, ey, 4));
      this.lastTap = null;
      if (t) { this.drag = null; this.lasso = null; this.active = ''; this.write(t, 0, 0, true); return; }
    }
    this.lastTap = tap || null;
    if (this.live) {
      const it = this.live; this.live = null;
      const tiny = it.type !== 'pen' && Math.hypot(it.x2 - it.x1, it.y2 - it.y1) * this.view.k < 4;
      if (!cancelled && !tiny) this.change([...this.items, it]); else this.render();
    } else if (this.before) { const was = this.before; this.before = null; if (was !== this.items) { const now = this.items; this.items = was; this.change(now); } } else if (this.drag) { const g = this.drag; this.drag = null; if (g.from !== this.items) { const now = this.items; this.items = g.from; this.change(now, true); } else this.render(); } else if (this.lasso) {
      const L = this.lasso; this.lasso = null;
      if (L.length > 3) {
        const inside = (px, py) => { let c = false; for (let i = 0, j = L.length - 1; i < L.length; j = i++) if ((L[i][1] > py) !== (L[j][1] > py) && px < (L[j][0] - L[i][0]) * (py - L[i][1]) / (L[j][1] - L[i][1]) + L[i][0]) c = !c; return c; };
        for (const it of this.items) { const b = bounds(it); const pts = it.type === 'pen' ? it.pts.reduce((o, v, i, a) => (i % 9 === 0 ? [...o, [v, a[i + 1]]] : o), []) : [[(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]]; if (pts.filter(([a, c]) => inside(a, c)).length * 2 >= pts.length) this.sel.add(it.id); }
        if (this.sel.size) this.selTools();
      }
      this.render();
    }
    this.active = '';
  }

  cancelLive() { this.live = null; this.lasso = null; if (this.before) { this.items = this.before; this.before = null; } if (this.drag) { this.items = this.drag.from; this.drag = null; } this.ptr = null; this.render(); }
  erase(x, y) { const left = this.items.filter((i) => !hit(i, x, y, 7 / this.view.k)); if (left.length !== this.items.length) { this.items = left; this.render(); } }

  selBounds() { const bs = this.items.filter((i) => this.sel.has(i.id)).map(bounds); return bs.length ? [Math.min(...bs.map((v) => v[0])), Math.min(...bs.map((v) => v[1])), Math.max(...bs.map((v) => v[2])), Math.max(...bs.map((v) => v[3]))] : [0, 0, 0, 0]; }
  selTools() {
    put(this.selEl, button('Duplicate', { icon: 'copy', iconOnly: true, kind: 'ghost small', onclick: () => { const n = this.items.filter((i) => this.sel.has(i.id)).map((i) => ({ ...moved(i, 24, 24), id: id() })); this.sel = new Set(n.map((i) => i.id)); this.change([...this.items, ...n], true); } }),
      button('Colour', { icon: 'palette', iconOnly: true, kind: 'ghost small', onclick: (e) => this.colors(e.currentTarget, (c) => this.change(this.items.map((i) => (this.sel.has(i.id) && i.type !== 'image' ? { ...i, color: c } : i)), true)) }),
      button('Selection to a note', { icon: 'notes', iconOnly: true, kind: 'ghost small', onclick: () => this.toNote() }), button('Selection to the to-do list', { icon: 'todo', iconOnly: true, kind: 'ghost small', onclick: () => this.toTodo() }),
      button('Delete', { icon: 'trash', iconOnly: true, kind: 'ghost small', onclick: () => this.removeSel() }));
  }
  removeSel() { const s = this.sel; this.sel = new Set(); this.change(this.items.filter((i) => !s.has(i.id))); }

  // ------------------------------------------------------------ typing: text and $formulas$
  write(it, x = 0, y = 0, now = false) {
    this.commitText();
    const size = it ? it.size : Math.round(20 / Math.min(1.6, Math.max(0.6, this.view.k)));
    const t = it || { id: id(), type: 'text', x, y, text: '', size, color: this.o.color };
    this.editing = it ? it.id : '';
    const k = this.view.k;
    const area = h('textarea', { class: 'board-text', 'aria-label': 'Text on the board', placeholder: 'Text, or a $formula$', style: { left: t.x * k + this.view.x + 'px', top: t.y * k + this.view.y + 'px', fontSize: t.size * k + 'px', color: ink(t.color || 'auto', this.dark()) } });
    area.value = t.text;
    const grow = () => { const [w, hh] = textSize({ ...t, text: area.value || 'Text, or a $formula$' }); area.style.width = (w + 12) * k + 'px'; area.style.height = (hh + 6) * k + 'px'; };
    area.addEventListener('input', grow);
    area.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Escape' || (e.key === 'Enter' && (e.ctrlKey || e.metaKey))) { e.preventDefault(); this.commitText(); this.canvas.focus(); } });
    this.stage.append(area); grow();
    this.textBox = { area, t, old: it };
    if (now) area.focus(); else setTimeout(() => area.focus(), 0);
    this.render();
  }
  commitText() {
    const b = this.textBox;
    if (!b) return;
    this.textBox = null; this.editing = '';
    const text = b.area.value.replace(/\s+$/, '');
    b.area.remove();
    if (b.old) { if (text === b.old.text) this.render(); else this.change(text ? this.items.map((i) => (i.id === b.old.id ? { ...i, text } : i)) : this.items.filter((i) => i.id !== b.old.id)); } else if (text) this.change([...this.items, { ...b.t, text }]); else this.render();
  }

  async addPicture(file, where = null) {
    try {
      const bmp = await createImageBitmap(file);
      const k = Math.min(1, 1400 / Math.max(bmp.width, bmp.height));
      const cv = document.createElement('canvas'); cv.width = Math.round(bmp.width * k); cv.height = Math.round(bmp.height * k);
      cv.getContext('2d').drawImage(bmp, 0, 0, cv.width, cv.height);
      const src = cv.toDataURL(/png|gif|webp/.test(file.type) && cv.width * cv.height < 700_000 ? 'image/png' : 'image/jpeg', 0.86);
      const w = Math.min(cv.width, this.w * 0.6 / this.view.k), hh = w * cv.height / cv.width;
      const c = where || [(this.w / 2 - this.view.x) / this.view.k - w / 2, (this.hh / 2 - this.view.y) / this.view.k - hh / 2];
      picture(src, () => this.render());
      const it = { id: id(), type: 'image', x: c[0], y: c[1], w, h: hh, src };
      this.change([it, ...this.items]); this.tool('select'); this.sel = new Set([it.id]); this.selTools(); this.render();
    } catch { toast('This picture cannot be read', 'error'); }
  }
  paste(e) { const f = [...(e.clipboardData.files || [])].find((x) => /^image\//.test(x.type)); if (f) { e.preventDefault(); e.stopPropagation(); this.addPicture(f); } }

  key(e) {
    const mod = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
    const done = () => { e.preventDefault(); e.stopPropagation(); };
    if (mod && k === 'z') { done(); if (e.shiftKey) this.redo(); else this.undo(); } else if (mod && k === 'y') { done(); this.redo(); } else if (mod && k === 'a') { done(); this.tool('select'); this.sel = new Set(this.items.map((i) => i.id)); this.selTools(); this.render(); } else if (!mod && !e.altKey) {
      if ((k === 'delete' || k === 'backspace') && this.sel.size) { done(); this.removeSel(); } else if (k === 'escape' && this.sel.size) { done(); this.sel.clear(); this.render(); } else if (k === ' ' && !this.space) { done(); this.space = true; const off = (ev) => { if (ev.key === ' ') { this.space = false; window.removeEventListener('keyup', off); } }; window.addEventListener('keyup', off); } else { const t = { p: 'pen', m: 'marker', e: 'eraser', v: 'select', t: 'text', s: 'shape', h: 'move' }[k]; if (t) { done(); this.tool(t); } }
    }
  }

  // ------------------------------------------------------------ tools
  tool(t) { this.commitText(); this.o.tool = t; if (t !== 'select') this.sel.clear(); this.keepTool(); this.renderTools(); this.render(); }
  keepTool() { try { localStorage.setItem(PREF, JSON.stringify(this.o)); } catch {} }
  colors(anchor, pick) {
    const p = popover(anchor, h('div', { class: 'board-colors' }, Object.keys(INK).filter((c) => c !== 'paper').map((c) => h('button', { type: 'button', class: 'board-color', 'aria-label': c === 'auto' ? 'Ink' : c, title: c === 'auto' ? 'Ink' : c, style: { background: ink(c, this.dark()) }, onclick: () => { pick(c); document.querySelectorAll('.popover').forEach((x) => (x.close ? x.close() : x.remove())); } }))));
    return p;
  }
  renderTools() {
    const t = (name, label, ic, key) => button(`${label} (${key})`, { icon: ic, iconOnly: true, kind: 'ghost' + (this.o.tool === name ? ' active' : ''), onclick: () => this.tool(name) });
    const shape = SHAPES.find((s) => s[0] === this.o.shape) || SHAPES[0];
    put(this.toolsEl, t('pen', 'Pen', 'pen', 'P'), t('marker', 'Highlighter', 'marker', 'M'), t('eraser', 'Eraser', 'eraser', 'E'), t('select', 'Select', 'lasso', 'V'), t('text', 'Text and formulas', 'text', 'T'),
      button(`${shape[1]} (S)`, { icon: shape[2], iconOnly: true, kind: 'ghost' + (this.o.tool === 'shape' ? ' active' : ''), onclick: (e) => menu(e.currentTarget, SHAPES.map(([k, l, ic]) => ({ label: l, icon: ic, onclick: () => { this.o.shape = k; this.tool('shape'); } }))) }),
      h('span', { class: 'sep' }),
      h('button', { type: 'button', class: 'btn ghost', 'aria-label': 'Colour', title: 'Colour', onclick: (e) => this.colors(e.currentTarget, (c) => { this.o.color = c; this.keepTool(); this.renderTools(); }) }, h('span', { class: 'board-color now', style: { background: ink(this.o.color, this.dark()) } })),
      h('button', { type: 'button', class: 'btn ghost', 'aria-label': 'Thickness', title: 'Thickness', onclick: (e) => popover(e.currentTarget, h('div', { class: 'board-sizes' }, [1.4, 2.6, 4.5, 8].map((s) => h('button', { type: 'button', class: 'btn ghost' + (s === this.o.size ? ' active' : ''), 'aria-label': `${s} px`, onclick: () => { this.o.size = s; this.keepTool(); this.renderTools(); document.querySelectorAll('.popover').forEach((x) => (x.close ? x.close() : x.remove())); } }, h('i', { style: { height: Math.max(1.5, s) + 'px' } }))))) }, h('i', { class: 'board-size', style: { height: Math.max(1.5, this.o.size) + 'px' } })),
      h('span', { class: 'sep' }),
      button('Undo (Ctrl+Z)', { icon: 'undo', iconOnly: true, kind: 'ghost', disabled: !this.undoList.length, onclick: () => this.undo() }),
      button('Redo (Ctrl+Y)', { icon: 'redo', iconOnly: true, kind: 'ghost', disabled: !this.redoList.length, onclick: () => this.redo() }),
      button('Show everything', { icon: 'fit', iconOnly: true, kind: 'ghost', onclick: () => this.fitAll() }));
  }

  // ------------------------------------------------------------ changes, saving, other devices
  change(items, keepSel = false) {
    this.undoList.push(this.items); if (this.undoList.length > 200) this.undoList.shift();
    this.redoList = [];
    this.items = items;
    if (!keepSel) this.sel.clear();
    this.touched();
  }
  touched() { this.dirty = true; this.renderTools(); this.render(); clearTimeout(this.saveTimer); this.saveTimer = setTimeout(() => this.save(), 600); }
  undo() { if (!this.undoList.length) return; this.redoList.push(this.items); this.items = this.undoList.pop(); this.sel.clear(); this.touched(); }
  redo() { if (!this.redoList.length) return; this.undoList.push(this.items); this.items = this.redoList.pop(); this.sel.clear(); this.touched(); }

  save() { clearTimeout(this.saveTimer); this.saveRun = (this.saveRun || Promise.resolve()).then(() => this.saveNow()); return this.saveRun; }
  async flush() { this.commitText(); if (this.dirty) await this.save(); else if (this.saveRun) await this.saveRun; }

  async saveNow() {
    if (!this.dirty) return;
    this.dirty = false;
    const url = '/api/v1/boards/' + encodeURIComponent(this.ref);
    try {
      for (let i = 0; i < 4; i++) {
        const items = this.items;
        const r = await api.request('PUT', url, { data: { format: 'mona-board', version: 1, paper: this.paper, items }, base_mtime: this.mtime, client: this.ctx.client });
        this.mtime = r.mtime;
        if (!r.conflict) { this.base = items; break; }
        this.items = this.merge(r.data.items || []);                       // drawn on two devices at once: both are kept
        this.base = r.data.items || [];
      }
      const png = await toPng(this.items);
      if (png) await api.request('PUT', url + '/picture?box=' + png.box.map((v) => v.toFixed(1)).join(','), png);
    } catch (e) { this.dirty = true; if (!this.gone) toast('The board was not saved: ' + e.message, 'error'); }
  }

  merge(theirs) {
    const was = new Map((this.base || []).map((i) => [i.id, i])), mine = new Map(this.items.map((i) => [i.id, i])), there = new Set(theirs.map((i) => i.id));
    return [...theirs.filter((i) => !(was.has(i.id) && !mine.has(i.id))).map((i) => { const m = mine.get(i.id), w = was.get(i.id); return m && w && JSON.stringify(m) !== JSON.stringify(w) ? m : i; }),
      ...this.items.filter((i) => !there.has(i.id) && !was.has(i.id))];
  }

  async onEvent(e) {
    if (e.type !== 'board.changed' || e.board !== this.ref || e.client === this.ctx.client || this.gone) return;
    if (this.dirty || this.live || this.textBox) return;                  // merged when this device saves
    try {
      const r = await api.get('/api/v1/boards/' + encodeURIComponent(this.ref));
      if (this.dirty || this.live || this.gone) return;
      const was = this.items;
      this.take(r);
      if (e.by === 'mona') {                                             // what Mona drew can be undone like one's own strokes
        this.undoList.push(was); this.redoList = [];
        this.sel.clear(); this.renderTools();
        this.reveal(new Set(was.map((i) => i.id)));
      }
      this.render();
    } catch {}
  }

  // Mona's strokes appear one after the other, and the sheet moves so that they are seen
  reveal(old) {
    const fresh = this.items.filter((i) => !old.has(i.id));
    if (!fresh.length || !this.w) return;
    const bs = fresh.map(bounds), { x, y, k } = this.view;
    const b = [Math.min(...bs.map((v) => v[0])), Math.min(...bs.map((v) => v[1])), Math.max(...bs.map((v) => v[2])), Math.max(...bs.map((v) => v[3]))];
    if (b[0] * k + x < 0 || b[1] * k + y < 0 || b[2] * k + x > this.w || b[3] * k + y > this.hh) this.fitAll();
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    this.hidden = new Set(fresh.map((i) => i.id));
    const step = Math.max(1, Math.ceil(fresh.length / 45));
    clearInterval(this.revealTimer);
    this.revealTimer = setInterval(() => {
      for (const id2 of [...this.hidden].slice(0, step)) this.hidden.delete(id2);
      if (!this.hidden.size || this.gone) { clearInterval(this.revealTimer); this.hidden = null; }
      this.render();
    }, 28);
  }

  // ------------------------------------------------------------ handwriting → notes, tasks, Mona
  async file() {
    this.commitText();
    const items = this.sel.size ? this.items.filter((i) => this.sel.has(i.id)) : this.items;
    const png = await toPng(items);
    if (!png) { toast('Write something on the board first'); return null; }
    return new File([png], this.ref + '.png', { type: 'image/png' });
  }

  async toTodo() {
    const f = await this.file(); if (!f) return;
    const r = await readPhoto('todo', f); if (!r) return;
    if (!(r.tasks || []).length) { toast('No task was found on the board'); return; }
    const v = new TodoView(this.ctx.state, {});
    v.meta = await api.get('/api/v1/todo/lists');
    await v.reviewScan(r, 'board');
  }

  async toNote() {
    const f = await this.file(); if (!f) return;
    const r = await readPhoto('notes', f); if (!r) return;
    const have = ((await api.get('/api/v1/notes').catch(() => ({}))).notes || []).filter((n) => n.kind !== 'file').slice(0, 60);
    const area = h('textarea', { rows: 12, class: 'prompt-text', 'aria-label': 'The text read from the board' }); area.value = r.markdown || '';
    const title = h('input', { type: 'text', value: r.title || this.ref, 'aria-label': 'Title' });
    const where = h('select', { 'aria-label': 'Where', onchange: () => { titleRow.hidden = !!where.value; } }, h('option', { value: '' }, 'A new note'), have.map((n) => h('option', { value: n.id }, 'Add to: ' + (n.title || 'Untitled'))));
    const titleRow = h('label', { class: 'field' }, h('span', {}, 'Title'), title);
    const ok = await dialog('Your handwriting as text', h('div', { class: 'form' }, h('p', { class: 'muted small-text' }, 'Check and correct it; [?] marks a word that could not be read.'), h('label', { class: 'field' }, h('span', {}, 'Goes to'), where), titleRow, area,
      (r.drawings || []).length ? h('div', { class: 'capture-drawings' }, r.drawings.map((s) => h('figure', { class: 'capture-drawing' }, h('img', { src: svgUrl(s), alt: 'Drawing' })))) : null), [{ label: 'Cancel' }, { label: 'Save', kind: 'primary', value: () => 'ok' }]);
    if (ok !== 'ok') return;
    try {
      let note = where.value ? await api.get('/api/v1/notes/' + where.value) : await api.post('/api/v1/notes', { title: title.value.trim() || this.ref, body: '', kind: 'md' });
      let text = area.value;
      for (const [i, svg] of (r.drawings || []).entries()) {
        const { ref } = await api.request('POST', `/api/v1/notes/${note.id}/images?name=drawing-${i + 1}.svg`, new File([svg], `drawing-${i + 1}.svg`, { type: 'image/svg+xml' }));
        const mark = new RegExp(`^\\s*\\[\\[drawing ${i + 1}\\]\\]\\s*$`, 'mi');
        text = mark.test(text) ? text.replace(mark, ref) : text + '\n\n' + ref;
      }
      text = text.replace(/^\s*\[\[drawing \d+\]\]\s*$/gmi, '');
      note = await api.put('/api/v1/notes/' + note.id, { title: where.value ? note.title : title.value.trim() || this.ref, body: where.value ? (note.body || '').replace(/\s*$/, '') + '\n\n' + text : text });
      toast(where.value ? `Added to “${note.title || 'the note'}”` : 'Saved as a new note');
    } catch (e) { toast(e.message, 'error'); }
  }

  async askMona(text, send) { if (send && !this.items.length && !this.textBox) { toast('Draw or write something first'); return; } await this.flush(); this.ctx.ask(text, send); }

  more(anchor) {
    menu(anchor, [
      { label: 'Add a picture…', icon: 'image', onclick: async () => { for (const f of await pickFiles('image/*', true)) await this.addPicture(f); } },
      ...PAPERS.map(([k, l]) => ({ label: `Paper: ${l}${k === this.paper ? ' (now)' : ''}`, icon: 'layout-grid', onclick: () => { this.paper = k; this.touched(); } })),
      '-',
      { label: 'Save as a picture…', icon: 'download', onclick: () => saveAs(this.ref + '.png', 'image/png', async () => (await toPng(this.items)) || new Blob([]), { pickFirst: true }).catch((e) => toast(e.message, 'error')) },
      { label: 'Rename…', icon: 'rename', onclick: async () => { const t = await promptDialog('Rename the board', 'Name', this.ref); if (!t) return; try { await this.flush(); const r = await api.patch('/api/v1/boards/' + encodeURIComponent(this.ref), { title: t }); this.ref = r.board; this.ctx.retitle(r.board, r.board); } catch (e) { toast(e.message, 'error'); } } },
      { label: 'Model that reads handwriting…', icon: 'ai', onclick: () => chooseModel() },
      '-',
      { label: 'Clear the board', icon: 'trash', danger: true, onclick: () => { this.change([]); toast('Cleared: Undo brings it back'); } },
    ]);
  }
}
