// 0.28: the widgets of a Purrsuit lesson, drawn from the blocks the tutor writes in a reply (agent_hub/learn/blocks.py
// reads the same format): the lesson map, the node taught now, quizzes graded here, predictions, curves with a slider
// per parameter (and a play button that sweeps one), Manim animations rendered by the engine, and what was kept in
// the knowledge record. Text is escaped everywhere; formulas go through formula.js; curves through mathexpr.js.
import { api } from './api.js';
import { h, icon, button, toast, markdown, put } from './ui.js';
import { toHtml } from './formula.js';
import { compile } from './mathexpr.js';

const KINDS = ['map', 'step', 'quiz', 'predict', 'plot', 'anim', 'record'];
const BLOCK = new RegExp('<learn-(' + KINDS.join('|') + ')>[ \\t]*(?:\\r?\\n)?([\\s\\S]*?)\\s*</learn-\\1>', 'g');
const fx = (text, tag = 'span', cls = 'fx') => h(tag, { class: cls, html: toHtml(String(text ?? '')) });

function dedent(code) {
  const lines = String(code).replace(/\t/g, '    ').split('\n');
  const ind = Math.min(...lines.filter((l) => l.trim()).map((l) => l.match(/^ */)[0].length));
  return lines.map((l) => l.slice(Number.isFinite(ind) ? ind : 0)).join('\n').trim();
}
function unfence(body) { const m = /^```[a-zA-Z]*\s*\n([\s\S]*?)\n```$/.exec(body.trim()); return m ? m[1] : body; }

// [{text} | {kind, data | code, error}] in order
export function parseBlocks(text) {
  const out = [];
  let at = 0;
  const s = String(text || '');
  for (const m of s.matchAll(BLOCK)) {
    if (m.index > at) out.push({ text: s.slice(at, m.index) });
    const body = unfence(m[2]);
    if (m[1] === 'anim') out.push({ kind: 'anim', code: dedent(body) });
    else {
      try {
        const data = JSON.parse(body);
        out.push(data && typeof data === 'object' && !Array.isArray(data) ? { kind: m[1], data } : { kind: m[1], error: 'not a JSON object' });
      } catch (e) { out.push({ kind: m[1], error: 'not valid JSON' }); }
    }
    at = m.index + m[0].length;
  }
  if (at < s.length) out.push({ text: s.slice(at) });
  return out;
}

export const hasBlocks = (text) => /<learn-(map|step|quiz|predict|plot|anim|record)>/.test(String(text || ''));

// a reply being written: finished blocks as short notes, the one being written as "preparing…"
const LABEL = { map: 'the lesson map', step: 'the next step', quiz: 'a quiz', predict: 'a question', plot: 'a plot', anim: 'an animation', record: 'your knowledge' };
export function streamingText(text) {
  let s = String(text || '').replace(BLOCK, (all, kind) => `\n*(${LABEL[kind]})*\n`);
  const open = s.search(/<learn-(map|step|quiz|predict|plot|anim|record)>/);
  if (open >= 0) s = s.slice(0, open) + `\n*Preparing ${LABEL[s.slice(open).match(/<learn-(\w+)>/)[1]]}…*`;
  else s = s.replace(/<l?e?a?r?n?-?\w*$/, '');
  return s;
}

// ---------------------------------------------------------------- progress (as blocks.py's progress)
export function latestMap(messages) {
  for (let i = (messages || []).length - 1; i >= 0; i -= 1) {
    const m = messages[i];
    if (m.role !== 'assistant' || !hasBlocks(m.content)) continue;
    const maps = parseBlocks(m.content).filter((b) => b.kind === 'map' && b.data && Array.isArray(b.data.nodes));
    if (maps.length) return cleanMap(maps[maps.length - 1].data);
  }
  return null;
}
function cleanMap(d) {
  const seen = new Set();
  const nodes = (d.nodes || []).filter((n) => n && n.id && !seen.has(String(n.id)) && seen.add(String(n.id)))
    .slice(0, 30).map((n) => ({ id: String(n.id), title: String(n.title || n.id), needs: (n.needs || []).map(String) }));
  return { goal: String(d.goal || ''), nodes };
}
export function progress(messages) {
  const map = latestMap(messages);
  const done = new Set();
  let current = '', answered = 0, right = 0;
  for (const m of messages || []) {
    if (m.role === 'user' && m.learn) { answered += 1; if (m.learn.correct === true) { right += 1; if (m.learn.node) done.add(String(m.learn.node)); } }
    if (m.role === 'assistant' && hasBlocks(m.content)) {
      for (const b of parseBlocks(m.content)) {
        if (b.kind === 'step' && b.data) { current = String(b.data.node || current); for (const x of b.data.done || []) done.add(String(x)); }
      }
    }
  }
  const ids = map ? map.nodes.map((n) => n.id) : [];
  const mastered = ids.length ? [...done].filter((x) => ids.includes(x)) : [...done];
  const phase = !map ? 'probe' : ids.length && ids.every((x) => mastered.includes(x)) ? 'done' : 'teach';
  return { map, current, done: mastered, answered, right, phase };
}

// the lesson map as a list in the order of its dependencies (each node after the ones it needs)
export function mapView(map, prog, opts = {}) {
  if (!map || !map.nodes.length) return h('p', { class: 'muted small-text' }, 'The map appears once Mona knows where you start.');
  const order = [], placed = new Set(), byId = Object.fromEntries(map.nodes.map((n) => [n.id, n]));
  const visit = (n, depth = 0) => {
    if (placed.has(n.id) || depth > 40) return;
    placed.add(n.id);
    for (const need of n.needs) if (byId[need]) visit(byId[need], depth + 1);
    order.push(n);
  };
  map.nodes.forEach((n) => visit(n));
  const level = {};
  for (const n of order) level[n.id] = Math.max(0, ...n.needs.filter((x) => level[x] !== undefined).map((x) => level[x] + 1));
  return h('ol', { class: 'learn-map' + (opts.compact ? ' compact' : '') }, order.map((n) => {
    const st = prog.done.includes(n.id) ? 'done' : prog.current === n.id ? 'current' : n.needs.every((x) => prog.done.includes(x)) ? 'ready' : 'later';
    const tip = { done: 'Mastered', current: 'Being taught now', ready: 'Ready to learn', later: 'Needs: ' + n.needs.map((x) => (byId[x] || {}).title || x).join(', ') }[st];
    return h('li', { class: 'learn-node ' + st, style: `--level: ${Math.min(level[n.id] || 0, 6)}`, title: tip },
      h('span', { class: 'learn-dot', 'aria-hidden': 'true' }, st === 'done' ? icon('check') : null),
      fx(n.title, 'span', 'learn-node-title fx'), h('span', { class: 'sr-only' }, ' — ' + tip));
  }));
}

// ---------------------------------------------------------------- one reply
// ctx: { chatId, messages, index (of this message), send(text, learn), prefill(text), last (newest reply) }
export function renderLearn(m, ctx) {
  const body = h('div', { class: 'body learn-body' });
  const parts = parseBlocks(m.content);
  const next = (ctx.messages || []).slice(ctx.index + 1).find((x) => x.role === 'user');
  const prog = progress((ctx.messages || []).slice(0, ctx.index + 1));
  let n = -1;
  for (const p of parts) {
    if (p.text !== undefined) { if (p.text.trim()) body.append(h('div', { html: markdown(p.text) })); continue; }
    n += 1;
    if (p.error) { body.append(h('div', { class: 'learn-card learn-error' }, icon('warning'), ` This ${LABEL[p.kind] || 'block'} could not be read (${p.error}).`)); continue; }
    const answer = next && next.learn && next.learn.block === n ? next : null;
    const w = { map: mapCard, step: stepPill, quiz: quizCard, predict: predictCard, plot: plotCard, anim: animCard, record: recordNote }[p.kind];
    try { body.append(w(p, { ...ctx, block: n, answer, prog, answeredLater: !!next })); }
    catch (e) { body.append(h('div', { class: 'learn-card learn-error' }, icon('warning'), ' ' + e.message)); }
  }
  return body;
}

function mapCard(p, ctx) {
  const map = cleanMap(p.data);
  return h('div', { class: 'learn-card learn-mapcard' }, h('div', { class: 'learn-card-head' }, icon('nodes'), h('strong', {}, 'Lesson map'),
    map.goal ? fx(map.goal, 'span', 'muted fx') : null), mapView(map, ctx.prog, { compact: true }));
}

function stepPill(p, ctx) {
  const map = ctx.prog.map || { nodes: [] };
  const node = map.nodes.find((x) => x.id === String(p.data.node || ''));
  return h('div', { class: 'learn-step' }, icon('agent-teacher'), h('span', {}, 'Now: '), fx(node ? node.title : p.data.node || 'next step', 'strong'),
    map.nodes.length ? h('span', { class: 'muted' }, ` · ${ctx.prog.done.length} of ${map.nodes.length} mastered`) : null);
}

function quizCard(p, ctx) {
  const d = p.data;
  const choices = Array.isArray(d.choices) ? d.choices.slice(0, 8) : null;
  if (!choices || !choices.length) return openCard(d.question || '', 'open', p, ctx);
  const right = Number.isInteger(d.answer) ? d.answer : -1;
  const card = h('div', { class: 'learn-card learn-quiz', role: 'group', 'aria-label': 'Quiz' }, h('div', { class: 'learn-card-head' }, icon('help'), h('strong', {}, 'Quiz')), fx(d.question, 'div', 'learn-q fx'));
  const list = h('div', { class: 'learn-choices' });
  const why = h('div', { class: 'learn-why', hidden: true });
  const show = (chosen) => {
    list.querySelectorAll('button').forEach((b, i) => {
      b.disabled = true;
      b.classList.toggle('right', i === right);
      b.classList.toggle('wrong', i === chosen && chosen !== right);
      b.classList.toggle('chosen', i === chosen);
    });
    if (chosen >= 0) {
      put(why, h('strong', {}, chosen === right ? 'Right. ' : right >= 0 ? 'Not quite. ' : ''), d.why ? fx(d.why) : null);
      why.hidden = false;
    }
  };
  choices.forEach((c, i) => list.append(h('button', { type: 'button', class: 'learn-choice', onclick: async () => {
    show(i);
    const ok = right >= 0 ? i === right : null;
    const text = `Quiz — “${plainText(d.question)}”: I chose “${plainText(c)}”` + (ok === null ? '.' : ok ? ' (right).' : ` (wrong; the answer was “${plainText(choices[right])}”).`);
    try { await ctx.send(text, { node: String(d.node || ''), correct: ok, kind: 'quiz', block: ctx.block, choice: i }); }
    catch (e) { toast(e.message, 'error'); }
  } }, h('span', { class: 'learn-letter' }, String.fromCharCode(65 + i)), fx(c))));
  card.append(list, why);
  if (ctx.answer) show(Number.isInteger(ctx.answer.learn.choice) ? ctx.answer.learn.choice : -1);
  else if (ctx.answeredLater) list.querySelectorAll('button').forEach((b) => { b.disabled = true; });
  return card;
}

function openCard(prompt, kind, p, ctx) {
  const d = p.data;
  const card = h('div', { class: 'learn-card learn-' + kind }, h('div', { class: 'learn-card-head' }, icon(kind === 'predict' ? 'thought' : 'edit'),
    h('strong', {}, kind === 'predict' ? 'Your prediction' : 'Your answer')), fx(prompt, 'div', 'learn-q fx'));
  if (ctx.answer || ctx.answeredLater) {
    const said = ctx.answer ? (ctx.answer.display || ctx.answer.content || '').replace(/^[^:]*:\s*/, '') : '';
    if (said) card.append(h('div', { class: 'learn-said' }, said));
    return card;
  }
  const box = h('textarea', { rows: 2, placeholder: kind === 'predict' ? 'What do you expect, and why?' : 'Your answer', 'aria-label': kind === 'predict' ? 'Your prediction' : 'Your answer' });
  const go = async () => {
    const v = box.value.trim();
    if (!v) return;
    const lead = kind === 'predict' ? `My prediction (“${plainText(prompt)}”): ` : `My answer to “${plainText(prompt)}”: `;
    try { await ctx.send(lead + v, { node: String(d.node || ''), kind, block: ctx.block }); box.disabled = true; sendBtn.disabled = true; }
    catch (e) { toast(e.message, 'error'); }
  };
  box.addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey || !e.shiftKey)) { e.preventDefault(); go(); } });
  const sendBtn = button(kind === 'predict' ? 'Predict' : 'Answer', { kind: 'primary small', icon: 'send', onclick: go });
  card.append(h('div', { class: 'learn-answer' }, box, sendBtn),
    button(kind === 'predict' ? 'I don’t know — explain' : 'Give me a hint', { kind: 'ghost small', onclick: () => ctx.send(kind === 'predict' ? 'I don’t know, explain it.' : 'I am stuck: give me the smallest hint.', { node: String(d.node || ''), kind, block: ctx.block }).catch((e) => toast(e.message, 'error')) }));
  return card;
}
function predictCard(p, ctx) { return openCard(p.data.prompt || p.data.question || '', 'predict', p, ctx); }

function recordNote(p) {
  const ideas = (p.data.ideas || []).filter((x) => x && x.text);
  if (!ideas.length) return h('span');
  return h('details', { class: 'learn-record' }, h('summary', {}, icon('book'), ` Kept in your knowledge: ${ideas.length} idea${ideas.length > 1 ? 's' : ''}`),
    h('ul', {}, ideas.map((x) => h('li', {}, fx(x.text)))));
}

function plainText(s) { return String(s ?? '').replace(/\s+/g, ' ').trim().slice(0, 300); }

// ---------------------------------------------------------------- curves with sliders
const PALETTE = ['--text', '#2f6db5', '#c4473a', '#2f8a57', '#c7881c', '#7d5bb5', '#b24f7f', '#3a8f9a'];

function niceStep(span, target) {
  const raw = span / Math.max(1, target);
  const mag = 10 ** Math.floor(Math.log10(raw));
  const f = raw / mag;
  return (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * mag;
}
const fmtNum = (v) => { if (!Number.isFinite(v)) return '—'; const a = Math.abs(v); return a !== 0 && (a < 1e-3 || a >= 1e5) ? v.toExponential(2) : String(Math.round(v * 1000) / 1000); };

export function plotCard(p, ctx = {}) {
  const d = p.data || {};
  const params = (d.params || []).filter((q) => q && /^[A-Za-z_]\w{0,15}$/.test(String(q.name || ''))).slice(0, 8).map((q) => {
    const min = Number(q.min ?? 0), max = Number(q.max ?? 1);
    const step = Number(q.step) > 0 ? Number(q.step) : (max - min) / 200;
    const value = Number.isFinite(Number(q.value)) ? Number(q.value) : (min + max) / 2;
    return { name: String(q.name), label: String(q.label || q.name), min, max, step, value, start: value };
  });
  const names = params.map((q) => q.name);
  const curves = [], errors = [];
  (d.curves || []).slice(0, 8).forEach((c, i) => {
    if (!c || !c.y) return;
    try {
      const para = c.x !== undefined && c.x !== null && c.x !== '';
      const vars = para ? ['t', ...names] : ['x', ...names];
      curves.push({ para, fx: para ? compile(c.x, vars) : null, fy: compile(c.y, vars), label: c.label === '' ? '' : String(c.label || (para ? `(${c.x}, ${c.y})` : `y = ${c.y}`)),
        color: c.color && /^(#[0-9a-fA-F]{3,8}|[a-z]+|rgb\([\d\s,.%]+\))$/.test(String(c.color)) ? String(c.color) : PALETTE[i % PALETTE.length],
        dash: !!c.dash, t: Array.isArray(c.t) && c.t.length === 2 ? c.t.map(Number) : [0, 2 * Math.PI] });
    } catch (e) { errors.push(`curve ${i + 1}: ${e.message}`); }
  });
  const points = (d.points || []).slice(0, 20).map((pt) => {
    try { return { fx: compile(String(pt.x), names), fy: compile(String(pt.y), names), label: String(pt.label || '') }; } catch { return null; }
  }).filter(Boolean);
  const X = d.x || {}, Y = d.y || {};
  const xr = [Number.isFinite(+X.min) ? +X.min : -5, Number.isFinite(+X.max) ? +X.max : 5];
  if (!(xr[0] < xr[1])) xr.splice(0, 2, -5, 5);
  const fixedY = Number.isFinite(+Y.min) && Number.isFinite(+Y.max) && +Y.min < +Y.max ? [+Y.min, +Y.max] : null;

  const canvas = h('canvas', { class: 'learn-canvas', role: 'img', 'aria-label': d.title ? 'Plot: ' + d.title : 'Plot' });
  const readout = h('div', { class: 'learn-readout muted small-text', 'aria-live': 'off' });
  const legend = h('div', { class: 'learn-legend' }, curves.filter((c) => c.label).map((c) => h('span', { class: 'learn-key' },
    h('span', { class: 'learn-swatch' + (c.dash ? ' dash' : ''), style: `--c: ${c.color.startsWith('--') ? `var(${c.color})` : c.color}` }), fx(c.label))));
  const values = () => Object.fromEntries(params.map((q) => [q.name, q.value]));
  let hover = null, playing = null, frame = 0;

  function draw() {
    const box = canvas.parentElement;
    if (!box) return;
    const css = getComputedStyle(canvas);
    const W = Math.max(240, box.clientWidth), H = Math.round(Math.min(380, Math.max(200, W * 0.56)));
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    if (canvas.width !== Math.round(W * dpr) || canvas.height !== Math.round(H * dpr)) { canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr); canvas.style.height = H + 'px'; }
    const g = canvas.getContext('2d');
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, W, H);
    const col = (v) => (v.startsWith('--') ? css.getPropertyValue(v).trim() || '#111' : v);
    const text = col('--text'), muted = col('--muted') || '#888', border = col('--border') || '#ddd';
    const font = css.getPropertyValue('--font').trim() || 'system-ui, sans-serif';
    const pad = { l: 46, r: 12, t: 12, b: 34 };
    const v = values();
    // samples
    const N = Math.min(900, Math.max(200, Math.round(W * 1.5)));
    const series = curves.map((c) => {
      const pts = [];
      for (let i = 0; i <= N; i += 1) {
        if (c.para) { const t = c.t[0] + (c.t[1] - c.t[0]) * i / N; pts.push([c.fx({ ...v, t }), c.fy({ ...v, t })]); }
        else { const x = xr[0] + (xr[1] - xr[0]) * i / N; pts.push([x, c.fy({ ...v, x })]); }
      }
      return pts;
    });
    let yr = fixedY;
    if (!yr) {
      const ys = series.flat().map((q) => q[1]).filter(Number.isFinite).sort((a, b) => a - b);
      const lo = ys.length ? ys[Math.floor(ys.length * 0.02)] : -1, hi = ys.length ? ys[Math.ceil(ys.length * 0.98) - 1] : 1;
      const span = hi - lo || Math.abs(hi) || 1;
      yr = [lo - span * 0.08, hi + span * 0.08];
    }
    const sx = (x) => pad.l + (x - xr[0]) / (xr[1] - xr[0]) * (W - pad.l - pad.r);
    const sy = (y) => H - pad.b - (y - yr[0]) / (yr[1] - yr[0]) * (H - pad.t - pad.b);
    // grid and ticks
    g.font = `11px ${font}`;
    g.lineWidth = 1;
    const xs = niceStep(xr[1] - xr[0], W / 90), ysT = niceStep(yr[1] - yr[0], H / 55);
    g.strokeStyle = border; g.fillStyle = muted; g.textAlign = 'center'; g.textBaseline = 'top';
    for (let x = Math.ceil(xr[0] / xs) * xs; x <= xr[1] + 1e-9; x += xs) {
      g.globalAlpha = 0.6; g.beginPath(); g.moveTo(sx(x), pad.t); g.lineTo(sx(x), H - pad.b); g.stroke(); g.globalAlpha = 1;
      g.fillText(fmtNum(x), sx(x), H - pad.b + 5);
    }
    g.textAlign = 'right'; g.textBaseline = 'middle';
    for (let y = Math.ceil(yr[0] / ysT) * ysT; y <= yr[1] + 1e-9; y += ysT) {
      g.globalAlpha = 0.6; g.beginPath(); g.moveTo(pad.l, sy(y)); g.lineTo(W - pad.r, sy(y)); g.stroke(); g.globalAlpha = 1;
      g.fillText(fmtNum(y), pad.l - 6, sy(y));
    }
    g.strokeStyle = muted;
    if (yr[0] < 0 && yr[1] > 0) { g.beginPath(); g.moveTo(pad.l, sy(0)); g.lineTo(W - pad.r, sy(0)); g.stroke(); }
    if (xr[0] < 0 && xr[1] > 0) { g.beginPath(); g.moveTo(sx(0), pad.t); g.lineTo(sx(0), H - pad.b); g.stroke(); }
    if (X.label) { g.textAlign = 'right'; g.textBaseline = 'bottom'; g.fillStyle = muted; g.fillText(String(X.label), W - pad.r, H - 2); }
    if (Y.label) { g.save(); g.translate(11, pad.t); g.rotate(-Math.PI / 2); g.textAlign = 'right'; g.textBaseline = 'middle'; g.fillText(String(Y.label), 0, 0); g.restore(); }
    // curves
    g.save();
    g.beginPath(); g.rect(pad.l, pad.t, W - pad.l - pad.r, H - pad.t - pad.b); g.clip();
    const jump = (H - pad.t - pad.b) * 1.5;
    series.forEach((pts, i) => {
      const c = curves[i];
      g.strokeStyle = col(c.color); g.lineWidth = 2; g.setLineDash(c.dash ? [6, 5] : []);
      g.beginPath();
      let pen = false, last = null;
      for (const [x, y] of pts) {
        if (!Number.isFinite(x) || !Number.isFinite(y)) { pen = false; continue; }
        const px = sx(x), py = sy(y);
        if (pen && last && Math.abs(py - last) > jump) pen = false;          // a pole: do not join across it
        if (pen) g.lineTo(px, py); else g.moveTo(px, py);
        pen = true; last = py;
      }
      g.stroke();
    });
    g.setLineDash([]);
    for (const pt of points) {
      const x = pt.fx(v), y = pt.fy(v);
      if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
      g.fillStyle = text; g.beginPath(); g.arc(sx(x), sy(y), 4, 0, 2 * Math.PI); g.fill();
      if (pt.label) { g.textAlign = 'left'; g.textBaseline = 'bottom'; g.fillText(pt.label, sx(x) + 6, sy(y) - 4); }
    }
    if (hover !== null) {
      const x = xr[0] + (hover - pad.l) / (W - pad.l - pad.r) * (xr[1] - xr[0]);
      if (x >= xr[0] && x <= xr[1]) {
        g.strokeStyle = muted; g.setLineDash([3, 3]); g.beginPath(); g.moveTo(hover, pad.t); g.lineTo(hover, H - pad.b); g.stroke(); g.setLineDash([]);
        const vals = curves.filter((c) => !c.para).map((c) => { const y = c.fy({ ...v, x }); if (Number.isFinite(y)) { g.fillStyle = col(c.color); g.beginPath(); g.arc(sx(x), sy(y), 3.5, 0, 2 * Math.PI); g.fill(); } return `${plainText(c.label).slice(0, 24)}: ${fmtNum(y)}`; });
        readout.textContent = `x = ${fmtNum(x)}` + (vals.length ? ' · ' + vals.join(' · ') : '');
      }
    } else readout.textContent = '';
    g.restore();
  }

  canvas.addEventListener('pointermove', (e) => { const r = canvas.getBoundingClientRect(); hover = e.clientX - r.left; draw(); });
  canvas.addEventListener('pointerleave', () => { hover = null; draw(); });

  const sliders = params.map((q) => {
    const out = h('output', { class: 'learn-val' }, fmtNum(q.value));
    const range = h('input', { type: 'range', min: q.min, max: q.max, step: q.step, value: q.value, 'aria-label': plainText(q.label),
      oninput: () => { q.value = Number(range.value); out.textContent = fmtNum(q.value); draw(); } });
    const play = button('Play ' + plainText(q.label), { icon: 'play', iconOnly: true, kind: 'ghost small learn-play', onclick: () => toggle(q, range, out, play) });
    q.ui = { range, out, play };
    return h('div', { class: 'learn-slider' }, fx(q.label, 'label', 'learn-pname fx'), range, out, play);
  });

  function toggle(q, range, out, play) {
    if (playing) { cancelAnimationFrame(frame); const was = playing; playing = null; was.ui.play.replaceChildren(icon('play')); if (was === q) return; }
    playing = q;
    play.replaceChildren(icon('pause'));
    const t0 = performance.now(), from = q.value, span = q.max - q.min;
    const phase0 = span ? (from - q.min) / span : 0;
    const tick = (now) => {
      if (playing !== q || !canvas.isConnected) { playing = null; return; }
      const s = (phase0 + (now - t0) / 4000) % 2;                      // 4 s from one end to the other, and back
      q.value = q.min + span * (s <= 1 ? s : 2 - s);
      range.value = q.value; out.textContent = fmtNum(q.value);
      draw();
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
  }

  const reset = params.length ? button('Reset', { icon: 'undo', kind: 'ghost small', onclick: () => { for (const q of params) { q.value = q.start; q.ui.range.value = q.value; q.ui.out.textContent = fmtNum(q.value); } draw(); } }) : null;
  const tell = ctx.prefill && params.length ? button('Ask Mona about this', { icon: 'chat', kind: 'ghost small', onclick: () =>
    ctx.prefill(`On the plot “${plainText(d.title || 'curves')}” I set ${params.map((q) => `${plainText(q.label)} = ${fmtNum(q.value)}`).join(', ')}: `) }) : null;
  const card = h('figure', { class: 'learn-card learn-plot' },
    d.title ? h('div', { class: 'learn-card-head' }, icon('chart'), fx(d.title, 'strong')) : null,
    h('div', { class: 'learn-canvas-box' }, canvas), readout, legend,
    params.length ? h('div', { class: 'learn-sliders' }, sliders) : null,
    errors.length ? h('div', { class: 'learn-error small-text' }, icon('warning'), ' ' + errors.join('; ')) : null,
    d.notes ? fx(d.notes, 'figcaption', 'muted fx') : null,
    reset || tell ? h('div', { class: 'row learn-plot-actions' }, reset, tell) : null);
  if (typeof ResizeObserver !== 'undefined') { const ro = new ResizeObserver(() => { if (!canvas.isConnected) { ro.disconnect(); return; } draw(); }); ro.observe(card); }
  requestAnimationFrame(draw);
  card.redraw = draw;
  return card;
}

// ---------------------------------------------------------------- animations (Manim, rendered by the engine)
const waiting = new Map();                  // id → [callbacks]
let listening = false;
function onAnim(id, fn) {
  if (!listening) {
    listening = true;
    api.addEventListener('event', (e) => {
      const ev = e.detail || {};
      if (ev.type !== 'learn.anim' || !waiting.has(ev.id)) return;
      for (const f of waiting.get(ev.id)) f(ev);
      if (['ready', 'failed'].includes(ev.state)) waiting.delete(ev.id);
    });
  }
  if (!waiting.has(id)) waiting.set(id, []);
  waiting.get(id).push(fn);
}

function animCard(p, ctx) {
  const stage = h('div', { class: 'learn-stage' }, h('div', { class: 'learn-wait' }, icon('refresh', 'spin'), h('span', {}, 'Preparing the animation…')));
  const card = h('figure', { class: 'learn-card learn-anim' }, stage,
    h('details', { class: 'learn-code' }, h('summary', {}, icon('code'), ' The scene (Manim)'), h('pre', { class: 'code' }, h('code', {}, p.code))));
  const show = async (st) => {
    if (st.state === 'ready') {
      try {
        const r = await api.request('GET', `/api/v1/learn/anim/${st.id}/video`, undefined, { raw: true });
        const url = URL.createObjectURL(await r.blob());
        const video = h('video', { src: url, controls: true, playsinline: true, muted: true, loop: true, preload: 'auto', 'aria-label': 'Animation' });
        video.muted = true;
        put(stage, video);
        video.play().catch(() => {});
      } catch (e) { put(stage, h('div', { class: 'learn-wait' }, icon('warning'), h('span', {}, e.message))); }
    } else if (st.state === 'failed') {
      const fixing = ctx.last && !/not installed/.test(st.error || '');
      put(stage, h('div', { class: 'learn-wait failed' }, icon('warning'),
        h('div', {}, h('strong', {}, /not installed/.test(st.error || '') ? 'Manim is not installed' : 'The animation could not be rendered'),
          h('pre', { class: 'small-text learn-err' }, st.error || ''),
          /not installed/.test(st.error || '') ? h('a', { href: '#/settings/general' }, 'Settings › General › Purrsuit') : fixing ? h('span', { class: 'muted small-text' }, 'Mona is correcting it.') : null)));
    } else {
      put(stage, h('div', { class: 'learn-wait' }, icon('refresh', 'spin'), h('span', {}, st.state === 'rendering' ? 'Mona is rendering the animation…' : 'The animation waits its turn…')));
    }
  };
  api.post('/api/v1/learn/anim', { code: p.code }).then((st) => {
    if (!['ready', 'failed'].includes(st.state)) onAnim(st.id, show);
    show(st);
  }).catch((e) => put(stage, h('div', { class: 'learn-wait failed' }, icon('warning'), h('span', {}, e.message))));
  return card;
}

export const _test = { parseBlocks, progress, streamingText };
