// 0.26: what Mona is doing, live: the step in progress with its time and her own comments, and — with a click — every
// step with its details. After the reply the same list stays above it, folded ("Ran 2 scripts · 5 steps").
import { h, icon, put, plain } from './ui.js';

const ICON = { run: 'prompt', edit: 'edit', read: 'file', search: 'search', web: 'link', tool: 'tools', agent: 'users', plan: 'checklist', thought: 'thought', other: 'tools' };
export const seconds = (s) => (s === undefined || s === null ? '' : s < 1 ? '<1s' : s < 60 ? `${Math.round(s)}s` : `${Math.floor(s / 60)}m ${String(Math.round(s % 60)).padStart(2, '0')}s`);
const lastLines = (t, n = 420) => { const s = String(t || '').trim(); return s.length > n ? '…' + s.slice(-n).replace(/^\S*\s/, '') : s; };

// one step: a line, and its details when there are some
function stepRow(s, open) {
  const running = s.took === undefined && s.kind !== 'thought';
  const body = s.kind === 'thought' ? s.text : [s.body, s.result].filter(Boolean).length ? null : '';
  const has = s.kind === 'thought' ? (s.text || '').length > 140 : !!(s.body || s.result);
  const text = s.kind === 'thought' ? h('span', { class: 'step-thought' }, open.has(s.id) ? s.text : (s.text || '').trim().split('\n').join(' ').slice(0, 220))
    : h('span', { class: 'step-text' }, h('span', { class: 'step-title' }, s.title), s.detail && s.detail !== s.title ? h('span', { class: 'step-detail' }, s.detail) : null);
  const row = h('button', { type: 'button', class: 'step' + (s.ok === false ? ' failed' : '') + (running ? ' running' : '') + (has ? '' : ' plain'), 'aria-expanded': has ? String(open.has(s.id)) : null, disabled: !has,
    onclick: () => { if (open.has(s.id)) open.delete(s.id); else open.add(s.id); row.dispatchEvent(new CustomEvent('steps-toggle', { bubbles: true })); } },
  icon(s.ok === false ? 'warning' : ICON[s.kind] || 'tools'), text, h('span', { class: 'step-time' }, running ? '' : seconds(s.took)), has ? icon(open.has(s.id) ? 'chevron-down' : 'chevron-right', 'step-caret') : null);
  const parts = [row];
  if (has && open.has(s.id) && body === null) {
    parts.push(h('div', { class: 'step-body' }, s.body ? codeBlock(s.body, s.kind === 'edit') : null, s.result ? h('div', {}, h('div', { class: 'step-label' }, s.ok === false ? 'What went wrong' : 'Result'), codeBlock(s.result)) : null));
  }
  return parts;
}
function codeBlock(text, diff = false) {
  if (!diff) return h('pre', { class: 'step-code' }, text);
  return h('pre', { class: 'step-code' }, String(text).split('\n').map((l) => h('div', { class: l.startsWith('+ ') ? 'add' : l.startsWith('- ') ? 'del' : '' }, l || ' ')));
}

/** The folded steps above a finished reply. */
export function stepsOf(m) {
  if (!(m.steps || []).length) return null;
  const open = new Set();
  let shown = false;
  const list = h('div', { class: 'steps-list', hidden: true });
  const took = m.duration_s;
  const caret = h('span', {});
  const head = h('button', { type: 'button', class: 'steps-head', 'aria-expanded': 'false', onclick: () => { shown = !shown; draw(); } },
    h('span', { class: 'steps-title' }, m.steps_title || `${m.steps.length} steps`), h('span', { class: 'step-time' }, seconds(took)), caret);
  const draw = () => {
    head.setAttribute('aria-expanded', String(shown));
    put(caret, icon(shown ? 'chevron-down' : 'chevron-right', 'step-caret'));
    list.hidden = !shown;
    if (shown) put(list, m.steps.map((s) => stepRow(s, open)));
  };
  list.addEventListener('steps-toggle', draw);
  draw();
  return h('div', { class: 'steps' }, head, list);
}

/** The live block: kept while the reply is prepared, updated in place (a clock runs in it). */
export class LiveSteps {
  constructor() {
    this.open = new Set();
    this.shown = false;
    this.clock = h('span', { class: 'step-time' });
    this.title = h('span', { class: 'steps-title' });
    this.caret = h('span', {});
    this.comment = h('div', { class: 'steps-comment', 'aria-live': 'off' });
    this.list = h('div', { class: 'steps-list', hidden: true });
    this.head = h('button', { type: 'button', class: 'steps-head live', 'aria-expanded': 'false', title: 'Show every step', onclick: () => { this.shown = !this.shown; this.draw(); } },
      h('span', { class: 'mona-thinking', role: 'status' }, h('img', { src: 'img/mona-thinking.gif', alt: '', width: 34, height: 34 }), this.title), h('span', { class: 'spacer' }), this.clock, this.caret);
    this.list.addEventListener('steps-toggle', () => this.draw());
    this.el = h('div', { class: 'steps live' }, this.head, this.comment, this.list);
    this.timer = setInterval(() => { if (!this.el.isConnected && this.wasShown) { this.stop(); return; } this.wasShown = this.el.isConnected; this.tick(); }, 500);
  }

  stop() { clearInterval(this.timer); }

  update(run) { this.run = run; this.draw(); }

  tick() {
    const r = this.run;
    if (!r) return;
    const steps = r.steps || [];
    const now = Date.now() / 1000 + (r.skew || 0);
    const last = [...steps].reverse().find((s) => s.took === undefined && s.kind !== 'thought');
    this.clock.textContent = r.started ? seconds(Math.max(0, Date.now() / 1000 - r.started)) : '';
    const el = this.list.querySelector('.step.running .step-time');                 // the running step has its own clock
    if (el && last) el.textContent = seconds(Math.max(0, now - last.at));
  }

  draw() {
    const r = this.run || {};
    const steps = r.steps || [];
    const busy = [...steps].reverse().find((s) => s.took === undefined && s.kind !== 'thought');
    const last = steps[steps.length - 1];
    const act = (r.activity || []).slice(-1)[0];
    this.title.textContent = r.state === 'approval' ? 'Mona is waiting for your answer' : busy ? busy.title : last && last.kind === 'thought' ? 'Mona is thinking…' : r.partial ? 'Mona is writing…' : act ? 'Mona is working…' : 'Mona is thinking…';
    const thought = [...steps].reverse().find((s) => s.kind === 'thought' && (s.text || '').trim());
    const lines = [];
    if (busy && busy.detail) lines.push(h('div', { class: 'steps-now' }, busy.detail));
    if (thought && steps.indexOf(thought) >= steps.length - 3) lines.push(h('div', {}, lastLines(plain(thought.text))));
    put(this.comment, this.shown ? null : lines);
    this.comment.hidden = this.shown || !lines.length;
    this.head.setAttribute('aria-expanded', String(this.shown));
    this.caret.hidden = !steps.length;
    put(this.caret, icon(this.shown ? 'chevron-down' : 'chevron-right', 'step-caret'));
    this.list.hidden = !this.shown;
    if (this.shown) put(this.list, steps.map((s) => stepRow(s, this.open)));
    this.tick();
  }
}
