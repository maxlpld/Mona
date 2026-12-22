// 0.25: the sketch editor of the CAD page. It draws over the 3D view, looking straight at the sketch's plane:
// lines (one after the other until you press Esc or close the shape), rectangles, circles, arcs, slots, polygons and
// points; it snaps to the points already there (and adds "coincident"), to horizontal and vertical (and adds the
// constraint), and to round values. Select to drag, to constrain (horizontal, parallel, tangent, equal …) and to
// dimension (a number or a formula with the model's variables). Pan with two fingers, the right button or Shift;
// zoom with a pinch or the wheel. Works with a finger, a pen or a mouse.
import { h, icon, button, put, toast, promptDialog, menu } from '../ui.js';
import { evalEntities, entityId, toWorld, arcEnds, profiles } from './model.js';
import { solve, writeBack, formulaLocks, CONSTRAINTS, DIMENSIONS } from './solver.js';
import { value, fmt } from './expr.js';

const SVG = 'http://www.w3.org/2000/svg';
const s = (tag, attrs = {}) => { const el = document.createElementNS(SVG, tag); for (const [k, v] of Object.entries(attrs)) if (v !== undefined && v !== null) el.setAttribute(k, v); return el; };
const clone = (o) => JSON.parse(JSON.stringify(o));
const TOOLS = [
  ['select', 'Select', 'pointer'], ['line', 'Line (L)', 'sketch-line'], ['rect', 'Rectangle (R)', 'sketch-rect'], ['circle', 'Circle (C)', 'sketch-circle'],
  ['arc', 'Arc (A)', 'sketch-arc'], ['slot', 'Slot', 'sketch-slot'], ['polygon', 'Polygon', 'sketch-polygon'], ['point', 'Point (P)', 'sketch-point'],
];
const KEYS = { l: 'line', r: 'rect', c: 'circle', a: 'arc', p: 'point', s: 'select' };

export class Sketcher {
  // feature: the sketch (raw, from the model), frame: its plane, vars: the model's variables
  constructor(viewer, host, panel, { feature, frame, vars, onChange, onDone }) {
    this.viewer = viewer;
    this.host = host;
    this.panel = panel;
    this.sketch = clone(feature);
    this.sketch.entities ||= [];
    this.sketch.constraints ||= [];
    this.frame = frame;
    this.vars = vars;
    this.onChange = onChange;
    this.onDone = onDone;
    this.tool = 'line';
    this.selected = new Set();       // entity ids, constraint keys ('k:3'), point refs ('p:l1.to')
    this.draft = null;
    this.hover = null;
    this.history = [clone(this.sketch)];
    this.future = [];
    this.svg = s('svg', { class: 'cad-sketch-layer' });
    host.append(this.svg);
    this.toolbar = h('div', { class: 'cad-sketch-tools', role: 'toolbar', 'aria-label': 'Sketch tools' });
    host.append(this.toolbar);
    this.status = h('div', { class: 'cad-sketch-status small-text' });
    host.append(this.status);
    this.solveNow();
    this.bind();
    this.prevRendered = viewer.hooks.rendered;
    viewer.hooks.rendered = () => this.draw();
    viewer.lookAt(frame);
    this.renderTools();
    this.renderPanel();
  }

  destroy() {
    this.svg.remove();
    this.toolbar.remove();
    this.status.remove();
    this.viewer.hooks.rendered = this.prevRendered;
    removeEventListener('keydown', this.keyHandler, true);
  }

  // ------------------------------------------------------------ model
  solveNow(drag = null) {
    const ents = evalEntities(this.sketch, this.vars);
    if (!this.sketch.constraints.length && !drag) { this.solved = { entities: ents, ok: true, free: null, failing: [] }; return; }
    try {
      this.solved = solve(ents, this.sketch.constraints, this.vars, { locks: formulaLocks(this.sketch), drag });
      this.sketch.entities = writeBack(this.sketch.entities, this.solved.entities);
      this.solved.entities = evalEntities(this.sketch, this.vars);
    } catch (e) {
      this.solved = { entities: ents, ok: false, free: null, failing: [], messages: [{ message: e.message }] };
    }
  }

  commit(label = '') {
    this.solveNow();
    this.history.push(clone(this.sketch));
    if (this.history.length > 200) this.history.shift();
    this.future = [];
    this.draw();
    this.renderPanel();
    if (this.onChange) this.onChange(this.sketch, label);
  }
  undo() { if (this.history.length < 2) return; this.future.push(this.history.pop()); this.sketch = clone(this.history[this.history.length - 1]); this.selected.clear(); this.solveNow(); this.draw(); this.renderPanel(); if (this.onChange) this.onChange(this.sketch); }
  redo() { if (!this.future.length) return; const n = this.future.pop(); this.history.push(n); this.sketch = clone(n); this.solveNow(); this.draw(); this.renderPanel(); if (this.onChange) this.onChange(this.sketch); }

  ents() { return this.solved.entities; }
  ent(id) { return this.ents().find((e) => e.id === id); }
  raw(id) { return this.sketch.entities.find((e) => e.id === id); }

  // ------------------------------------------------------------ geometry on screen
  scr(p) { return this.viewer.screen(toWorld(this.frame, p)); }
  local(e) { const r = this.viewer.canvas.getBoundingClientRect(); return this.viewer.planePoint(e.clientX, e.clientY, this.frame) || [0, 0]; }
  pxPerUnit() { const a = this.scr([0, 0]), b = this.scr([1, 0]); return Math.hypot(b[0] - a[0], b[1] - a[1]) || 1; }
  gridStep() {
    const ppu = this.pxPerUnit();
    const raw = 14 / ppu;
    const p = Math.pow(10, Math.floor(Math.log10(raw)));
    return [1, 2, 5, 10].map((m) => m * p).find((v) => v >= raw) || 10 * p;
  }

  // the named points of the sketch: [{ref, at}]
  points() {
    const out = [{ ref: 'origin', at: [0, 0] }];
    for (const e of this.ents()) {
      if (e.type === 'point') out.push({ ref: e.id, at: e.at });
      if (e.type === 'line') out.push({ ref: e.id + '.from', at: e.from }, { ref: e.id + '.to', at: e.to });
      if (e.type === 'circle') out.push({ ref: e.id + '.center', at: e.center });
      if (e.type === 'arc') { const [a, b] = arcEnds(e); out.push({ ref: e.id + '.center', at: e.center }, { ref: e.id + '.start', at: a }, { ref: e.id + '.end', at: b }); }
      if (e.type === 'rect') { const [x, y] = e.corner, [w, hh] = e.size; out.push({ ref: e.id + '.c0', at: [x, y] }, { ref: e.id + '.c1', at: [x + w, y] }, { ref: e.id + '.c2', at: [x + w, y + hh] }, { ref: e.id + '.c3', at: [x, y + hh] }, { ref: e.id + '.center', at: [x + w / 2, y + hh / 2] }); }
    }
    return out;
  }

  // snap a position: to a point (within 12 px), else to the grid
  snap(p, except = '') {
    const sp = this.scr(p);
    let best = null;
    for (const q of this.points()) {
      if (except && q.ref.startsWith(except)) continue;
      const d = Math.hypot(...this.scr(q.at).map((v, i) => v - sp[i]));
      if (d < 12 && (!best || d < best.d)) best = { ...q, d };
    }
    if (best) return { at: best.at.slice(), ref: best.ref };
    const g = this.gridStep();
    return { at: [Math.round(p[0] / g) * g, Math.round(p[1] / g) * g], ref: '' };
  }

  // the entity (or point) under the pointer: {kind: 'point', ref} | {kind: 'entity', id} | {kind: 'dim', index}
  hit(e) {
    const r = this.viewer.canvas.getBoundingClientRect();
    const sp = [e.clientX - r.left, e.clientY - r.top];
    for (const lab of this.labels || []) if (Math.abs(lab.x - sp[0]) < lab.w / 2 + 4 && Math.abs(lab.y - sp[1]) < 10) return { kind: 'dim', index: lab.index };
    let best = null;
    for (const q of this.points()) {
      if (q.ref === 'origin') continue;
      const d = Math.hypot(...this.scr(q.at).map((v, i) => v - sp[i]));
      if (d < 10 && (!best || d < best.d)) best = { kind: 'point', ref: q.ref, d };
    }
    if (best) return best;
    for (const ent of this.ents()) {
      const d = this.distance(ent, sp);
      if (d < 8 && (!best || d < best.d)) best = { kind: 'entity', id: ent.id, d };
    }
    return best;
  }

  distance(ent, sp) {
    const seg = (a, b) => { const A = this.scr(a), B = this.scr(b); const dx = B[0] - A[0], dy = B[1] - A[1]; const t = Math.max(0, Math.min(1, ((sp[0] - A[0]) * dx + (sp[1] - A[1]) * dy) / ((dx * dx + dy * dy) || 1))); return Math.hypot(sp[0] - A[0] - t * dx, sp[1] - A[1] - t * dy); };
    const poly = (pts, closed) => { let m = Infinity; for (let i = 0; i < pts.length - (closed ? 0 : 1); i++) m = Math.min(m, seg(pts[i], pts[(i + 1) % pts.length])); return m; };
    if (ent.type === 'line') return seg(ent.from, ent.to);
    if (ent.type === 'circle' || ent.type === 'arc') {
      const c = this.scr(ent.center);
      const r = ent.radius * this.pxPerUnit();
      const d = Math.abs(Math.hypot(sp[0] - c[0], sp[1] - c[1]) - r);
      if (ent.type === 'circle') return d;
      return poly(this.arcPoints(ent), false);
    }
    if (ent.type === 'point') return Math.hypot(...this.scr(ent.at).map((v, i) => v - sp[i]));
    return poly(this.outline(ent), ent.type !== 'spline' || ent.closed);
  }

  arcPoints(e) { let a1 = e.end; while (a1 <= e.start) a1 += 360; const pts = []; const n = Math.max(6, Math.ceil((a1 - e.start) / 6)); for (let i = 0; i <= n; i++) { const t = (e.start + (a1 - e.start) * i / n) * Math.PI / 180; pts.push([e.center[0] + e.radius * Math.cos(t), e.center[1] + e.radius * Math.sin(t)]); } return pts; }
  outline(e) {
    const ps = profiles([{ ...e, construction: false }]);
    if (e.type === 'spline' && !e.closed) return e.points;
    return ps.length ? ps[0].poly : [];
  }

  // ------------------------------------------------------------ drawing
  draw() {
    const r = this.viewer.canvas.getBoundingClientRect();
    this.svg.setAttribute('viewBox', `0 0 ${r.width} ${r.height}`);
    this.svg.setAttribute('width', r.width);
    this.svg.setAttribute('height', r.height);
    this.svg.replaceChildren();
    const P = (p) => this.scr(p).map((v) => v.toFixed(1)).join(',');
    const path = (pts, closed) => 'M' + pts.map(P).join('L') + (closed ? 'Z' : '');
    const failing = new Set((this.solved.failing || []).map((i) => i));
    // regions, lightly filled
    for (const p of profiles(this.ents())) {
      const d = path(p.poly, true);
      this.svg.append(s('path', { d, class: 'sk-region' }));
    }
    // axes through the origin
    const o = this.scr([0, 0]);
    this.svg.append(s('line', { x1: o[0] - 2000, y1: o[1], x2: o[0] + 2000, y2: o[1], class: 'sk-axis' }), s('line', { x1: o[0], y1: o[1] - 2000, x2: o[0], y2: o[1] + 2000, class: 'sk-axis' }));
    for (const e of this.ents()) {
      const cls = 'sk-ent' + (e.construction ? ' construction' : '') + (this.selected.has(e.id) ? ' selected' : '') + (this.hover && this.hover.id === e.id ? ' hover' : '');
      let el;
      if (e.type === 'line') el = s('path', { d: path([e.from, e.to]), class: cls });
      else if (e.type === 'circle') { const c = this.scr(e.center); el = s('circle', { cx: c[0], cy: c[1], r: Math.abs(e.radius) * this.pxPerUnit(), class: cls }); }
      else if (e.type === 'arc') el = s('path', { d: path(this.arcPoints(e)), class: cls });
      else if (e.type === 'point') { const c = this.scr(e.at); el = s('circle', { cx: c[0], cy: c[1], r: 3.5, class: cls + ' sk-pointent' }); }
      else { const pts = this.outline(e); el = s('path', { d: path(pts, !(e.type === 'spline' && !e.closed)), class: cls }); }
      el.dataset.id = e.id;
      this.svg.append(el);
    }
    // the points you can snap to and drag
    for (const q of this.points()) {
      if (q.ref === 'origin') continue;
      const c = this.scr(q.at);
      const sel = this.selected.has('p:' + q.ref);
      this.svg.append(s('rect', { x: c[0] - 3, y: c[1] - 3, width: 6, height: 6, class: 'sk-point' + (sel ? ' selected' : '') + (this.hover && this.hover.ref === q.ref ? ' hover' : '') }));
    }
    this.svg.append(s('circle', { cx: o[0], cy: o[1], r: 4, class: 'sk-origin' }));
    // dimensions: a label each, clickable to change its value
    this.labels = [];
    this.sketch.constraints.forEach((c, i) => {
      if (!DIMENSIONS.has(c.type)) return;
      const at = this.dimAnchor(c);
      if (!at) return;
      const p = this.scr(at);
      const txt = (c.type === 'diameter' ? '⌀' : c.type === 'radius' ? 'R' : '') + (typeof c.value === 'number' ? fmt(c.value, 3) : String(c.value)) + (c.type === 'angle' ? '°' : '');
      const w = 8 + txt.length * 6.6;
      const g = s('g', { class: 'sk-dim' + (failing.has(i) ? ' failing' : '') + (this.selected.has('k:' + i) ? ' selected' : '') });
      g.append(s('rect', { x: p[0] - w / 2, y: p[1] - 9, width: w, height: 18, rx: 4 }));
      const t = s('text', { x: p[0], y: p[1] + 4, 'text-anchor': 'middle' });
      t.textContent = txt;
      g.append(t);
      this.svg.append(g);
      this.labels.push({ x: p[0], y: p[1], w, index: i });
    });
    // the shape being drawn
    if (this.draft) this.drawDraft(path);
    this.renderStatus();
  }

  dimAnchor(c) {
    try {
      const pt = (ref) => { const q = this.points().find((x) => x.ref === ref) || (this.ent(ref) && this.ent(ref).type === 'point' ? { at: this.ent(ref).at } : null); return q ? q.at : null; };
      if (c.type === 'length') { const e = this.ent(c.a); return [(e.from[0] + e.to[0]) / 2, (e.from[1] + e.to[1]) / 2]; }
      if (c.type === 'radius' || c.type === 'diameter') { const e = this.ent(String(c.a).split('.')[0]); const a = 45 * Math.PI / 180; return [e.center[0] + e.radius * Math.cos(a), e.center[1] + e.radius * Math.sin(a)]; }
      if (c.type === 'width' || c.type === 'height') { const e = this.ent(String(c.a).split('.')[0]); return c.type === 'width' ? [e.corner[0] + e.size[0] / 2, e.corner[1] - 2.5 / this.pxPerUnit() * 6] : [e.corner[0] - 2.5 / this.pxPerUnit() * 8, e.corner[1] + e.size[1] / 2]; }
      if (c.type === 'angle') { const e = this.ent(c.a); return e.to; }
      if (c.type === 'distance') {
        const a = pt(c.a);
        const bEnt = c.b && this.ent(c.b);
        const b = bEnt && bEnt.type === 'line' ? [(bEnt.from[0] + bEnt.to[0]) / 2, (bEnt.from[1] + bEnt.to[1]) / 2] : pt(c.b || 'origin');
        if (!a || !b) return null;
        return [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      }
    } catch { return null; }
    return null;
  }

  drawDraft(path) {
    const d = this.draft;
    const add = (el) => { el.setAttribute('class', 'sk-ent draft'); this.svg.append(el); };
    if (d.tool === 'line' && d.from && d.at) add(s('path', { d: path([d.from, d.at]) }));
    if (d.tool === 'rect' && d.from && d.at) add(s('path', { d: path([d.from, [d.at[0], d.from[1]], d.at, [d.from[0], d.at[1]]], true) }));
    if ((d.tool === 'circle' || d.tool === 'arc') && d.center && d.at) {
      const c = this.scr(d.center);
      const r = Math.hypot(d.at[0] - d.center[0], d.at[1] - d.center[1]);
      if (d.tool === 'circle' || !d.start) add(s('circle', { cx: c[0], cy: c[1], r: r * this.pxPerUnit() }));
      else {
        const a0 = Math.atan2(d.start[1] - d.center[1], d.start[0] - d.center[0]) * 180 / Math.PI;
        const a1 = Math.atan2(d.at[1] - d.center[1], d.at[0] - d.center[0]) * 180 / Math.PI;
        add(s('path', { d: path(this.arcPoints({ center: d.center, radius: Math.hypot(d.start[0] - d.center[0], d.start[1] - d.center[1]), start: a0, end: a1 })) }));
      }
    }
    if (d.tool === 'slot' && d.from && d.at) add(s('path', { d: path(this.outline({ type: 'slot', from: d.from, to: d.at, width: Math.max(1e-3, Math.hypot(d.at[0] - d.from[0], d.at[1] - d.from[1]) * 0.25) }), true) }));
    if (d.tool === 'polygon' && d.points && d.points.length) add(s('path', { d: path([...d.points, d.at || d.points[d.points.length - 1]]) }));
    if (d.hint) {
      const c = this.scr(d.at || [0, 0]);
      const t = s('text', { x: c[0] + 12, y: c[1] - 10, class: 'sk-hint' });
      t.textContent = d.hint;
      this.svg.append(t);
    }
  }

  renderStatus() {
    const n = this.solved.free;
    const bad = (this.solved.failing || []).length;
    put(this.status,
      bad ? h('span', { class: 'cad-warn' }, `${bad} constraint${bad > 1 ? 's' : ''} cannot be kept`) : n === 0 ? h('span', {}, 'Fully defined') : n ? h('span', { class: 'muted' }, `${n} degree${n > 1 ? 's' : ''} of freedom left`) : null,
      this.draft && this.draft.tool === 'line' && this.draft.from ? button('Stop the line', { kind: 'small ghost', title: 'Stop the line (Esc)', onclick: () => { this.draft = null; this.draw(); } })
        : this.draft && this.draft.tool === 'polygon' && (this.draft.points || []).length > 2 ? button('Close the shape', { kind: 'small ghost', title: 'Close the shape (Enter)', onclick: () => this.closePolygon() }) : null);
  }

  renderTools() {
    put(this.toolbar,
      TOOLS.map(([k, label, ic]) => button(label, { icon: ic === 'pointer' ? 'edit' : ic, iconOnly: true, kind: 'ghost' + (this.tool === k ? ' active' : ''), onclick: () => this.setTool(k) })),
      h('span', { class: 'sep' }),
      button('Constrain', { icon: 'constraint', iconOnly: true, kind: 'ghost', onclick: (e) => this.constrainMenu(e.currentTarget) }),
      button('Dimension (D)', { icon: 'dimension', iconOnly: true, kind: 'ghost', onclick: () => this.dimension() }),
      button('Construction (G)', { icon: 'construction', iconOnly: true, kind: 'ghost', onclick: () => this.toggleConstruction() }),
      h('span', { class: 'sep' }),
      button('Undo', { icon: 'undo', iconOnly: true, kind: 'ghost', onclick: () => this.undo() }),
      button('Redo', { icon: 'redo', iconOnly: true, kind: 'ghost', onclick: () => this.redo() }),
      button('Delete', { icon: 'trash', iconOnly: true, kind: 'ghost', onclick: () => this.deleteSelected() }),
      h('span', { class: 'sep' }),
      button('Done', { icon: 'check', kind: 'primary small', onclick: () => this.finish(true) }),
      button('Cancel', { icon: 'close', iconOnly: true, kind: 'ghost', onclick: () => this.finish(false) }));
  }

  setTool(t) { this.tool = t; this.draft = null; this.renderTools(); this.draw(); }

  // ------------------------------------------------------------ panel (right): what is selected, the constraints
  renderPanel() {
    if (!this.panel) return;
    const list = [...this.selected].filter((k) => !k.includes(':'));
    const sel = list.map((id) => this.raw(id)).filter(Boolean);
    const field = (label, get, set, hint = '') => {
      const input = h('input', { type: 'text', value: get(), 'aria-label': label, class: 'cad-num' });
      input.addEventListener('change', () => {
        try { value(input.value.trim() || '0', this.vars); } catch (err) { toast(err.message, 'error'); input.value = get(); return; }
        set(/^-?\d+(\.\d+)?$/.test(input.value.trim()) ? +input.value.trim() : input.value.trim());
        this.commit();
      });
      return h('label', { class: 'cad-field' }, h('span', {}, label), input, hint ? h('small', { class: 'muted' }, hint) : null);
    };
    const pair = (label, e, key) => [field(label + ' x', () => String(e[key][0]), (v) => { e[key][0] = v; }), field(label + ' y', () => String(e[key][1]), (v) => { e[key][1] = v; })];
    const body = [];
    if (sel.length === 1) {
      const e = sel[0];
      body.push(h('h3', {}, { line: 'Line', circle: 'Circle', arc: 'Arc', rect: 'Rectangle', point: 'Point', polygon: 'Polygon', slot: 'Slot', regular: 'Regular polygon', spline: 'Spline' }[e.type] || e.type, ' ', h('span', { class: 'muted small-text' }, e.id)));
      if (e.type === 'line') body.push(...pair('Start', e, 'from'), ...pair('End', e, 'to'));
      if (e.type === 'circle' || e.type === 'arc') body.push(...pair('Centre', e, 'center'), field('Radius', () => String(e.radius), (v) => { e.radius = v; }));
      if (e.type === 'arc') body.push(field('Start angle', () => String(e.start), (v) => { e.start = v; }), field('End angle', () => String(e.end), (v) => { e.end = v; }));
      if (e.type === 'rect') body.push(...(e.center ? pair('Centre', e, 'center') : pair('Corner', e, 'corner')), field('Width', () => String(e.size[0]), (v) => { e.size[0] = v; }), field('Height', () => String(e.size[1]), (v) => { e.size[1] = v; }), field('Corner radius', () => String(e.radius || 0), (v) => { e.radius = v; }));
      if (e.type === 'point') body.push(...pair('Position', e, 'at'));
      if (e.type === 'slot') body.push(...pair('Start', e, 'from'), ...pair('End', e, 'to'), field('Width', () => String(e.width), (v) => { e.width = v; }));
      if (e.type === 'regular') body.push(...pair('Centre', e, 'center'), field('Radius', () => String(e.radius), (v) => { e.radius = v; }), field('Sides', () => String(e.sides), (v) => { e.sides = v; }));
      body.push(h('label', { class: 'toggle-line' }, h('input', { type: 'checkbox', checked: !!e.construction, onchange: (ev) => { e.construction = ev.target.checked; this.commit(); } }), ' Construction (not part of the shape)'));
    } else if (sel.length > 1) body.push(h('p', { class: 'muted small-text' }, `${sel.length} selected. Constrain them with the toolbar, or press Delete.`));
    else body.push(h('p', { class: 'muted small-text' }, 'Draw with the tools above the view. Tap a line, a circle or a point to select it; drag a point to move it. Values accept formulas with the variables (Variables in the feature list).'));
    const cons = this.sketch.constraints.map((c, i) => h('div', { class: 'cad-con' + ((this.solved.failing || []).includes(i) ? ' failing' : '') + (this.selected.has('k:' + i) ? ' selected' : '') },
      h('button', { type: 'button', class: 'cad-con-name', onclick: () => { this.selected.clear(); this.selected.add('k:' + i); this.draw(); this.renderPanel(); } },
        CONSTRAINTS[c.type] || c.type, ' ', h('span', { class: 'muted small-text' }, [c.a, c.b, c.about].filter(Boolean).join(' · '))),
      DIMENSIONS.has(c.type) ? h('input', { type: 'text', class: 'cad-num', value: String(c.value), 'aria-label': 'Value', onchange: (ev) => { try { value(ev.target.value, this.vars); c.value = /^-?\d+(\.\d+)?$/.test(ev.target.value.trim()) ? +ev.target.value : ev.target.value.trim(); this.commit(); } catch (err) { toast(err.message, 'error'); } } }) : null,
      button('Remove', { icon: 'close', iconOnly: true, kind: 'ghost small', onclick: () => { this.sketch.constraints.splice(i, 1); this.selected.clear(); this.commit(); } })));
    put(this.panel,
      h('div', { class: 'cad-props-section' }, ...body),
      h('div', { class: 'cad-props-section' }, h('h3', {}, 'Constraints ', h('span', { class: 'muted small-text' }, String(cons.length))),
        cons.length ? cons : h('p', { class: 'muted small-text' }, 'None yet. Lines drawn almost level become horizontal; points dropped on points join.')));
  }

  // ------------------------------------------------------------ input
  bind() {
    const svg = this.svg;
    let drag = null, panning = null, pen = false, penDown = null, again = '';          // pen: once a pencil was used, fingers only move the view
    const pointers = new Map();
    for (const t of ['touchstart', 'touchmove']) svg.addEventListener(t, (e) => e.preventDefault(), { passive: false });      // no scrolling, no handwriting field
    svg.addEventListener('contextmenu', (e) => e.preventDefault());
    svg.addEventListener('wheel', (e) => { e.preventDefault(); this.viewer.zoom(Math.pow(1.0015, e.deltaY * (e.deltaMode === 1 ? 30 : 1)), e.clientX, e.clientY); }, { passive: false });
    svg.addEventListener('pointerdown', (e) => {
      if (e.pointerType === 'touch' && penDown !== null) return;                    // the hand rests on the glass while the pencil draws
      if (e.pointerType === 'pen') { pen = true; penDown = e.pointerId; pointers.clear(); panning = null; }
      svg.setPointerCapture(e.pointerId);
      pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (pointers.size === 2) { if (drag) { drag = null; this.solveNow(); } if (this.draft && this.draft.fresh) this.draft = null; const [a, b] = [...pointers.values()]; panning = { pinch: Math.hypot(a.x - b.x, a.y - b.y), x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }; return; }
      if (e.button === 2 || e.button === 1 || e.shiftKey && this.tool !== 'select' || (e.pointerType === 'touch' && pen)) { panning = { x: e.clientX, y: e.clientY }; return; }
      const p = this.local(e);
      if (this.tool === 'select') {
        const hit = this.hit(e);
        if (!hit) { if (!e.ctrlKey && !e.metaKey && !e.shiftKey) this.selected.clear(); this.draw(); this.renderPanel(); return; }
        if (hit.kind === 'dim') { this.editDimension(hit.index); return; }
        const key = hit.kind === 'point' ? 'p:' + hit.ref : hit.id;
        if (e.ctrlKey || e.metaKey || e.shiftKey || this.multi) { if (this.selected.has(key)) this.selected.delete(key); else this.selected.add(key); }
        else if (e.pointerType !== 'mouse') { again = this.selected.has(key) ? key : ''; this.selected.add(key); }      // taps add up (there is no Ctrl key); a tap beside clears
        else if (!this.selected.has(key)) { this.selected.clear(); this.selected.add(key); }
        const ref = hit.kind === 'point' ? hit.ref : this.dragRef(hit.id, p);
        drag = ref ? { ref, moved: false, from: [e.clientX, e.clientY] } : null;
        this.draw(); this.renderPanel();
        return;
      }
      this.toolDown(this.snap(p), e);
      this.draw();
    });
    svg.addEventListener('pointermove', (e) => {
      if (e.pointerType === 'touch' && !pointers.has(e.pointerId)) return;
      if (pointers.has(e.pointerId)) pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (panning) {
        if (pointers.size === 2) {
          const [a, b] = [...pointers.values()];
          const d = Math.hypot(a.x - b.x, a.y - b.y), m = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
          if (panning.pinch) this.viewer.zoom(panning.pinch / d, m.x, m.y);
          this.viewer.pan(m.x - panning.x, m.y - panning.y);
          panning = { pinch: d, x: m.x, y: m.y };
        } else { this.viewer.pan(e.clientX - panning.x, e.clientY - panning.y); panning = { x: e.clientX, y: e.clientY }; }
        return;
      }
      const p = this.local(e);
      if (drag) {
        const sp = this.snap(p, drag.ref.split('.')[0]);
        if (!drag.moved && drag.from && Math.hypot(e.clientX - drag.from[0], e.clientY - drag.from[1]) < (e.pointerType === 'mouse' ? 2 : 8)) return;
        drag.moved = true;
        drag.snapRef = sp.ref;
        this.solveNow({ ref: drag.ref, to: sp.at });
        if (!this.sketch.constraints.length) this.moveFree(drag.ref, sp.at);
        this.draw();
        return;
      }
      if (this.tool === 'select') { const hit = this.hit(e); const old = JSON.stringify(this.hover); this.hover = hit ? { id: hit.id, ref: hit.ref } : null; if (old !== JSON.stringify(this.hover)) this.draw(); return; }
      if (this.draft) { const sp = this.snap(p); this.ownStart(sp); this.draft.at = sp.at; this.draft.snapRef = sp.ref; this.draft.hint = this.hintFor(); this.draw(); }
      else { this.draft = { tool: this.tool, at: this.snap(p).at }; this.draw(); }
    });
    const up = (e) => {
      if (again && !(drag && drag.moved)) { this.selected.delete(again); this.draw(); this.renderPanel(); }
      again = '';
      if (e.pointerId === penDown) penDown = null;
      if (!pointers.delete(e.pointerId)) return;
      if (panning) { if (!pointers.size) panning = null; return; }
      if (drag) {
        if (drag.moved) {
          if (drag.snapRef && !this.sketch.constraints.some((c) => c.type === 'coincident' && [c.a, c.b].includes(drag.ref) && [c.a, c.b].includes(drag.snapRef)) && drag.snapRef !== drag.ref) {
            this.sketch.constraints.push({ type: 'coincident', a: drag.ref, b: drag.snapRef });
          }
          this.commit('Moved');
        }
        drag = null;
        return;
      }
      if (e.type === 'pointercancel') { if (this.draft) this.draft.pressed = false; return; }
      if (this.draft) this.draft.fresh = false;
      if (this.tool !== 'select' && this.draft && this.draft.pressed) this.toolUp(this.snap(this.local(e)));
    };
    svg.addEventListener('pointerup', up);
    svg.addEventListener('pointercancel', up);
    svg.addEventListener('dblclick', () => { if (this.draft && this.draft.tool === 'polygon') this.closePolygon(); });
    this.keyHandler = (e) => {
      if (e.target.closest && e.target.closest('input, textarea, [contenteditable]')) return;
      const mod = e.ctrlKey || e.metaKey;
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); if (this.draft && (this.draft.from || this.draft.center || this.draft.points)) { this.draft = null; this.draw(); } else if (this.tool !== 'select') this.setTool('select'); else this.finish(true); return; }
      if (mod && e.key.toLowerCase() === 'z') { e.preventDefault(); e.stopPropagation(); if (e.shiftKey) this.redo(); else this.undo(); return; }
      if (mod && e.key.toLowerCase() === 'y') { e.preventDefault(); e.stopPropagation(); this.redo(); return; }
      if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); e.stopPropagation(); this.deleteSelected(); return; }
      if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); if (this.draft && this.draft.tool === 'polygon') this.closePolygon(); else this.finish(true); return; }
      if (mod || e.altKey) return;
      const k = e.key.toLowerCase();
      if (KEYS[k]) { e.preventDefault(); e.stopPropagation(); this.setTool(KEYS[k]); }
      else if (k === 'd') { e.preventDefault(); e.stopPropagation(); this.dimension(); }
      else if (k === 'g') { e.preventDefault(); e.stopPropagation(); this.toggleConstruction(); }
      else if (k === 'h') { e.preventDefault(); e.stopPropagation(); this.addConstraint('horizontal'); }
      else if (k === 'v') { e.preventDefault(); e.stopPropagation(); this.addConstraint('vertical'); }
    };
    addEventListener('keydown', this.keyHandler, true);
  }

  // with no constraint at all, a drag simply moves the point
  moveFree(ref, at) {
    const [id, part] = ref.split('.');
    const e = this.raw(id);
    if (!e) return;
    const set = (key) => { if (typeof e[key][0] !== 'string') e[key][0] = Math.round(at[0] * 1e6) / 1e6; if (typeof e[key][1] !== 'string') e[key][1] = Math.round(at[1] * 1e6) / 1e6; };
    if (e.type === 'point') set('at');
    else if (e.type === 'line') set(part === 'to' ? 'to' : 'from');
    else if ((e.type === 'circle' || e.type === 'arc') && (!part || part === 'center')) set('center');
    else if (e.type === 'circle' && part === 'radius') { const c = this.ent(id).center; e.radius = Math.round(Math.hypot(at[0] - c[0], at[1] - c[1]) * 1e6) / 1e6; }
    else if (e.type === 'rect' && !e.center) {
      const ev = this.ent(id);
      const corner = { c0: [0, 0], c1: [1, 0], c2: [1, 1], c3: [0, 1] }[part];
      if (!corner) { e.corner = [at[0] - ev.size[0] / 2, at[1] - ev.size[1] / 2]; }
      else {
        const x0 = corner[0] ? ev.corner[0] : ev.corner[0] + ev.size[0], y0 = corner[1] ? ev.corner[1] : ev.corner[1] + ev.size[1];
        e.corner = [Math.min(x0, at[0]), Math.min(y0, at[1])]; e.size = [Math.abs(at[0] - x0), Math.abs(at[1] - y0)];
      }
    }
    this.solved = { entities: evalEntities(this.sketch, this.vars), ok: true, free: null, failing: [] };
  }

  dragRef(id, p) {
    const e = this.ent(id);
    if (!e) return null;
    if (e.type === 'point') return id;
    if (e.type === 'circle') return id + '.radius';
    if (e.type === 'arc') return id + '.center';
    if (e.type === 'rect') return id + '.center';
    if (e.type === 'line') return Math.hypot(p[0] - e.from[0], p[1] - e.from[1]) < Math.hypot(p[0] - e.to[0], p[1] - e.to[1]) ? id + '.from' : id + '.to';
    return null;
  }

  hintFor() {
    const d = this.draft;
    if (!d || !d.at) return '';
    if (d.tool === 'line' && d.from) return fmt(Math.hypot(d.at[0] - d.from[0], d.at[1] - d.from[1]), 2) + ' mm';
    if (d.tool === 'rect' && d.from) return `${fmt(Math.abs(d.at[0] - d.from[0]), 2)} × ${fmt(Math.abs(d.at[1] - d.from[1]), 2)}`;
    if ((d.tool === 'circle' || d.tool === 'arc') && d.center && !d.start) return 'R ' + fmt(Math.hypot(d.at[0] - d.center[0], d.at[1] - d.center[1]), 2);
    return '';
  }

  // ------------------------------------------------------------ drawing tools
  toolDown(sp, e) {
    const t = this.tool;
    const d = this.draft && this.draft.tool === t ? this.draft : (this.draft = { tool: t, at: sp.at });
    d.pressed = true;
    d.fresh = !(d.from || d.center || d.points);          // begun with this touch: a second finger takes it back
    if (t === 'point') {
      const id = entityId(this.sketch, 'p');
      this.sketch.entities.push({ id, type: 'point', at: sp.at.slice() });
      if (sp.ref) this.sketch.constraints.push({ type: 'coincident', a: id, b: sp.ref });
      this.draft = null;
      this.commit('Point');
      return;
    }
    if (t === 'line') {
      if (!d.from) { d.from = sp.at; d.fromRef = sp.ref; return; }
      if (d.chained && e.pointerType !== 'mouse') { d.press = sp; return; }      // a tap ends the next line here, a stroke is a line of its own
      this.addLine(d, sp);
      return;
    }
    if (t === 'rect' || t === 'slot') { if (!d.from) { d.from = sp.at; d.fromRef = sp.ref; } else this.finishTwoClick(sp); return; }
    if (t === 'circle') { if (!d.center) { d.center = sp.at; d.centerRef = sp.ref; } else this.finishCircle(sp); return; }
    if (t === 'arc') {
      if (!d.center) { d.center = sp.at; d.centerRef = sp.ref; return; }
      if (!d.start) { d.start = sp.at; d.startRef = sp.ref; return; }
      this.finishArc(sp);
      return;
    }
    if (t === 'polygon') {
      d.points ||= [];
      if (d.points.length >= 3 && Math.hypot(...this.scr(sp.at).map((v, i) => v - this.scr(d.points[0])[i])) < 12) { this.closePolygon(); return; }
      d.points.push(sp.at);
    }
  }

  // a pencil or a finger that draws while lines go on from the last end: the stroke starts where it was put down
  ownStart(sp) {
    const d = this.draft;
    if (!d.press || !d.pressed || d.moved || Math.hypot(...this.scr(sp.at).map((v, i) => v - this.scr(d.press.at)[i])) <= 14) return;
    d.moved = true;
    if (d.press.ref !== d.fromRef) Object.assign(d, { from: d.press.at, fromRef: d.press.ref, chained: false, chainStart: '' });
  }

  // press-and-drag also draws (a finger): the release finishes the shape when it moved far enough
  toolUp(sp) {
    const d = this.draft;
    if (!d) return;
    const pressed = d.pressed; d.pressed = false;
    const far = (a) => a && Math.hypot(...this.scr(sp.at).map((v, i) => v - this.scr(a)[i])) > 14;
    if (d.tool === 'line' && d.press) { d.pressed = pressed; this.ownStart(sp); d.pressed = false; const end = d.moved ? sp : d.press; d.press = null; if (Math.hypot(end.at[0] - d.from[0], end.at[1] - d.from[1]) > 1e-9) this.addLine(d, end); d.moved = false; }
    else if (d.tool === 'line' && d.from && far(d.from) && !d.chained) this.addLine(d, sp);
    else if ((d.tool === 'rect' || d.tool === 'slot') && d.from && far(d.from)) this.finishTwoClick(sp);
    else if (d.tool === 'circle' && d.center && far(d.center)) this.finishCircle(sp);
  }

  addLine(d, sp) {
    if (Math.hypot(sp.at[0] - d.from[0], sp.at[1] - d.from[1]) < 1e-9) return;
    const id = entityId(this.sketch, 'l');
    this.sketch.entities.push({ id, type: 'line', from: d.from.slice(), to: sp.at.slice() });
    if (d.fromRef) this.sketch.constraints.push({ type: 'coincident', a: id + '.from', b: d.fromRef });
    if (sp.ref) this.sketch.constraints.push({ type: 'coincident', a: id + '.to', b: sp.ref });
    const ang = Math.abs(Math.atan2(sp.at[1] - d.from[1], sp.at[0] - d.from[0]) * 180 / Math.PI);
    if (!(d.fromRef && sp.ref)) {
      if (ang < 3 || ang > 177) this.sketch.constraints.push({ type: 'horizontal', a: id });
      else if (Math.abs(ang - 90) < 3) this.sketch.constraints.push({ type: 'vertical', a: id });
    }
    const closed = sp.ref && d.chainStart && sp.ref === d.chainStart;
    this.commit('Line');
    // keep drawing from the end, until Esc or the shape closes
    this.draft = closed || (sp.ref && d.chained && sp.ref !== id + '.to' && this.ents().some((e) => e.id !== id && sp.ref.startsWith(e.id))) ? null
      : { tool: 'line', from: this.ent(id).to, fromRef: id + '.to', at: sp.at, chained: true, chainStart: d.chainStart || d.fromRef || id + '.from' };
    this.draw();
  }

  finishTwoClick(sp) {
    const d = this.draft;
    if (d.tool === 'rect') {
      const w = sp.at[0] - d.from[0], hh = sp.at[1] - d.from[1];
      if (Math.abs(w) < 1e-9 || Math.abs(hh) < 1e-9) return;
      const id = entityId(this.sketch, 'r');
      this.sketch.entities.push({ id, type: 'rect', corner: [Math.min(d.from[0], sp.at[0]), Math.min(d.from[1], sp.at[1])], size: [Math.abs(w), Math.abs(hh)] });
      if (d.fromRef === 'origin') this.sketch.constraints.push({ type: 'coincident', a: id + (w > 0 ? (hh > 0 ? '.c0' : '.c3') : (hh > 0 ? '.c1' : '.c2')), b: 'origin' });
      this.draft = null;
      this.commit('Rectangle');
    } else {
      const len = Math.hypot(sp.at[0] - d.from[0], sp.at[1] - d.from[1]);
      if (len < 1e-9) return;
      const id = entityId(this.sketch, 's');
      this.sketch.entities.push({ id, type: 'slot', from: d.from.slice(), to: sp.at.slice(), width: Math.round(len * 0.25 * 1000) / 1000 });
      this.draft = null;
      this.commit('Slot');
    }
  }

  finishCircle(sp) {
    const d = this.draft;
    const r = Math.hypot(sp.at[0] - d.center[0], sp.at[1] - d.center[1]);
    if (r < 1e-9) return;
    const id = entityId(this.sketch, 'c');
    this.sketch.entities.push({ id, type: 'circle', center: d.center.slice(), radius: Math.round(r * 1e4) / 1e4 });
    if (d.centerRef) this.sketch.constraints.push({ type: 'coincident', a: id + '.center', b: d.centerRef });
    this.draft = null;
    this.commit('Circle');
  }

  finishArc(sp) {
    const d = this.draft;
    const r = Math.hypot(d.start[0] - d.center[0], d.start[1] - d.center[1]);
    if (r < 1e-9) return;
    const a0 = Math.atan2(d.start[1] - d.center[1], d.start[0] - d.center[0]) * 180 / Math.PI;
    const a1 = Math.atan2(sp.at[1] - d.center[1], sp.at[0] - d.center[0]) * 180 / Math.PI;
    const id = entityId(this.sketch, 'a');
    this.sketch.entities.push({ id, type: 'arc', center: d.center.slice(), radius: Math.round(r * 1e4) / 1e4, start: Math.round(((a0 % 360) + 360) % 360 * 1e4) / 1e4, end: Math.round(((a1 % 360) + 360) % 360 * 1e4) / 1e4 });
    if (d.centerRef) this.sketch.constraints.push({ type: 'coincident', a: id + '.center', b: d.centerRef });
    if (d.startRef) this.sketch.constraints.push({ type: 'coincident', a: id + '.start', b: d.startRef });
    this.draft = null;
    this.commit('Arc');
  }

  closePolygon() {
    const d = this.draft;
    if (!d || !d.points || d.points.length < 3) { this.draft = null; this.draw(); return; }
    this.sketch.entities.push({ id: entityId(this.sketch, 'g'), type: 'polygon', points: d.points.map((p) => p.slice()) });
    this.draft = null;
    this.commit('Polygon');
  }

  // ------------------------------------------------------------ constraints and dimensions
  selection() {
    const ents = [], pts = [];
    for (const k of this.selected) {
      if (k.startsWith('p:')) pts.push(k.slice(2));
      else if (!k.startsWith('k:')) ents.push(k);
    }
    return { ents, pts, types: ents.map((id) => (this.ent(id) || {}).type) };
  }

  constrainMenu(anchor) {
    const { ents, pts, types } = this.selection();
    const lines = ents.filter((_, i) => types[i] === 'line');
    const circles = ents.filter((_, i) => types[i] === 'circle' || types[i] === 'arc');
    const items = [];
    const add = (type, label) => items.push({ label, onclick: () => this.addConstraint(type) });
    if (lines.length >= 1 || pts.length === 2) { add('horizontal', 'Horizontal (H)'); add('vertical', 'Vertical (V)'); }
    if (pts.length === 2) add('coincident', 'Coincident');
    if (pts.length === 1 && lines.length === 1) { add('onLine', 'Point on line'); add('midpoint', 'Midpoint'); }
    if (pts.length === 1 && circles.length === 1) add('onCircle', 'Point on circle');
    if (lines.length === 2) { add('parallel', 'Parallel'); add('perpendicular', 'Perpendicular'); add('equal', 'Equal length'); }
    if (circles.length === 2) { add('equal', 'Equal radius'); add('concentric', 'Concentric'); add('tangent', 'Tangent'); }
    if (lines.length === 1 && circles.length === 1) add('tangent', 'Tangent');
    if (pts.length === 2 && lines.length === 1) add('symmetric', 'Symmetric about the line');
    if (pts.length >= 1 || ents.length >= 1) add('fix', 'Fix in place');
    if (!items.length) { toast('Select lines, circles or points first (tap them; Shift or Ctrl adds to the selection)'); return; }
    menu(anchor, items);
  }

  addConstraint(type) {
    const { ents, pts, types } = this.selection();
    const lines = ents.filter((_, i) => types[i] === 'line');
    const circles = ents.filter((_, i) => types[i] === 'circle' || types[i] === 'arc');
    const C = this.sketch.constraints;
    const push = (c) => C.push(c);
    if (type === 'horizontal' || type === 'vertical') { if (pts.length === 2) push({ type, a: pts[0], b: pts[1] }); else lines.forEach((l) => push({ type, a: l })); }
    else if (type === 'coincident' && pts.length === 2) push({ type, a: pts[0], b: pts[1] });
    else if ((type === 'onLine' || type === 'midpoint') && pts.length && lines.length) push({ type, a: pts[0], b: lines[0] });
    else if (type === 'onCircle' && pts.length && circles.length) push({ type, a: pts[0], b: circles[0] });
    else if ((type === 'parallel' || type === 'perpendicular') && lines.length === 2) push({ type, a: lines[0], b: lines[1] });
    else if (type === 'equal' && (lines.length === 2 || circles.length === 2)) push({ type, a: (lines.length === 2 ? lines : circles)[0], b: (lines.length === 2 ? lines : circles)[1] });
    else if (type === 'concentric' && circles.length === 2) push({ type, a: circles[0], b: circles[1] });
    else if (type === 'tangent' && (lines.length + circles.length === 2)) push({ type, a: (lines[0] || circles[0]), b: circles[circles.length - 1] });
    else if (type === 'symmetric' && pts.length === 2 && lines.length === 1) push({ type, a: pts[0], b: pts[1], about: lines[0] });
    else if (type === 'fix') { pts.forEach((p) => push({ type, a: p })); ents.forEach((id) => { const e = this.ent(id); if (e.type === 'point') push({ type, a: id }); else if (e.type === 'line') { push({ type, a: id + '.from' }); push({ type, a: id + '.to' }); } else if (e.center) push({ type, a: id + '.center' }); }); }
    else { toast('This constraint needs another selection'); return; }
    this.commit(type);
  }

  async dimension() {
    const { ents, pts, types } = this.selection();
    let c = null, current = 0;
    if (ents.length === 1 && types[0] === 'line' && !pts.length) { const e = this.ent(ents[0]); current = Math.hypot(e.to[0] - e.from[0], e.to[1] - e.from[1]); c = { type: 'length', a: ents[0] }; }
    else if (ents.length === 1 && (types[0] === 'circle' || types[0] === 'arc')) { const e = this.ent(ents[0]); current = types[0] === 'circle' ? e.radius * 2 : e.radius; c = { type: types[0] === 'circle' ? 'diameter' : 'radius', a: ents[0] }; }
    else if (ents.length === 1 && types[0] === 'rect') {
      const which = await new Promise((resolve) => menu(this.toolbar, [{ label: 'Width', onclick: () => resolve('width') }, { label: 'Height', onclick: () => resolve('height') }]));
      const e = this.ent(ents[0]); current = which === 'width' ? e.size[0] : e.size[1]; c = { type: which, a: ents[0] };
    } else if (pts.length === 2 || (pts.length === 1 && !ents.length)) {
      const a = pts[0], b = pts[1] || 'origin';
      const pa = this.points().find((q) => q.ref === a).at, pb = this.points().find((q) => q.ref === b).at;
      const axis = await new Promise((resolve) => menu(this.toolbar, [{ label: 'Distance', onclick: () => resolve('') }, { label: 'Horizontal distance', onclick: () => resolve('x') }, { label: 'Vertical distance', onclick: () => resolve('y') }]));
      current = axis === 'x' ? Math.abs(pb[0] - pa[0]) : axis === 'y' ? Math.abs(pb[1] - pa[1]) : Math.hypot(pb[0] - pa[0], pb[1] - pa[1]);
      c = { type: 'distance', a, b, ...(axis ? { axis } : {}) };
    } else if (pts.length === 1 && ents.length === 1 && types[0] === 'line') {
      const e = this.ent(ents[0]); const p = this.points().find((q) => q.ref === pts[0]).at;
      const d = [e.to[0] - e.from[0], e.to[1] - e.from[1]];
      current = Math.abs(d[0] * (p[1] - e.from[1]) - d[1] * (p[0] - e.from[0])) / (Math.hypot(...d) || 1);
      c = { type: 'distance', a: pts[0], b: ents[0] };
    } else if (ents.length === 2 && types.every((t) => t === 'line')) {
      const [l1, l2] = ents.map((id) => this.ent(id));
      const d1 = [l1.to[0] - l1.from[0], l1.to[1] - l1.from[1]], d2 = [l2.to[0] - l2.from[0], l2.to[1] - l2.from[1]];
      current = Math.abs(Math.atan2(d1[0] * d2[1] - d1[1] * d2[0], d1[0] * d2[0] + d1[1] * d2[1]) * 180 / Math.PI);
      c = { type: 'angle', a: ents[0], b: ents[1] };
    }
    if (!c) { toast('Select a line, a circle, two points or two lines to dimension'); return; }
    const v = await promptDialog(CONSTRAINTS[c.type], 'Value (a number or a formula with variables)', fmt(current, 4));
    if (v === null) return;
    try { value(v, this.vars); } catch (err) { toast(err.message, 'error'); return; }
    c.value = /^-?\d+(\.\d+)?$/.test(v.trim()) ? +v.trim() : v.trim();
    this.sketch.constraints.push(c);
    this.commit('Dimension');
  }

  async editDimension(i) {
    const c = this.sketch.constraints[i];
    const v = await promptDialog(CONSTRAINTS[c.type], 'Value (a number or a formula with variables)', String(c.value));
    if (v === null) return;
    try { value(v, this.vars); } catch (err) { toast(err.message, 'error'); return; }
    c.value = /^-?\d+(\.\d+)?$/.test(v.trim()) ? +v.trim() : v.trim();
    this.commit('Dimension');
  }

  toggleConstruction() {
    const { ents } = this.selection();
    if (!ents.length) { toast('Select lines or circles to turn into construction geometry'); return; }
    const on = !ents.every((id) => this.raw(id).construction);
    for (const id of ents) this.raw(id).construction = on;
    this.commit('Construction');
  }

  deleteSelected() {
    if (!this.selected.size) return;
    const ids = new Set([...this.selected].filter((k) => !k.includes(':')));
    const cons = new Set([...this.selected].filter((k) => k.startsWith('k:')).map((k) => +k.slice(2)));
    const uses = (ref) => ref && ids.has(String(ref).split('.')[0]);
    this.sketch.entities = this.sketch.entities.filter((e) => !ids.has(e.id));
    this.sketch.constraints = this.sketch.constraints.filter((c, i) => !cons.has(i) && !uses(c.a) && !uses(c.b) && !uses(c.about));
    this.selected.clear();
    this.commit('Delete');
  }

  finish(keep) {
    this.draft = null;
    if (this.onDone) this.onDone(keep ? this.sketch : null);
  }
}
