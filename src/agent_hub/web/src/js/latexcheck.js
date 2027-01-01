// 0.31.6 (asked for): spelling and grammar in the LaTeX editor. Mistakes are underlined — red for spelling, orange
// for grammar, blue for style — and a click (or the cursor) on one shows what is wrong with the fixes to pick.
// Only the paragraphs that changed are checked again, a few seconds after typing stops; the answers are kept, so
// going back to a file or undoing a change costs nothing.
import { api } from './api.js';
import { h, toast } from './ui.js';

const ROUTE = '/api/v1/docs/latex/check';
const IGNORE_KEY = 'mona-latex-ignore';
const MAX_BATCH = 12000;
const GAP_MS = 400;                        // 0.33.2: the checker runs where Mona runs, no need to wait

function hash(s) {
  let x = 5381;
  for (let i = 0; i < s.length; i += 1) x = ((x << 5) + x + s.charCodeAt(i)) | 0;
  return x + ':' + s.length;
}

// The paragraphs of a text (blank lines between them), with where each begins
function paragraphs(text) {
  const out = [];
  const re = /\n[ \t]*\n/g;
  let start = 0;
  let m;
  while ((m = re.exec(text))) {
    if (m.index > start) out.push({ start, text: text.slice(start, m.index) });
    start = m.index + m[0].length;
  }
  if (start < text.length) out.push({ start, text: text.slice(start) });
  return out.filter((p) => /[A-Za-zÀ-ÿ]{2,}/.test(p.text.replace(/\\[A-Za-z@]+|%.*$/gm, '')));
}

// Put underline spans into a line of coloured HTML: ranges are [start, end, kind] in characters of the line's text
export function markHtml(html, ranges) {
  if (!ranges.length) return html;
  let out = '';
  let pos = 0;
  let open = '';
  const kindAt = (p) => { for (const [s, e, k] of ranges) if (p >= s && p < e) return k; return ''; };
  for (let i = 0; i < html.length;) {
    const c = html[i];
    if (c === '<') {
      const end = html.indexOf('>', i);
      if (open) { out += '</span>'; open = ''; }
      out += html.slice(i, end + 1);
      i = end + 1;
      continue;
    }
    let len = 1;
    if (c === '&') { const semi = html.indexOf(';', i); if (semi > i && semi - i < 10) len = semi - i + 1; }
    const k = kindAt(pos);
    if (k !== open) {
      if (open) out += '</span>';
      if (k) out += `<span class="gm gm-${k}">`;
      open = k;
    }
    out += html.slice(i, i + len);
    i += len;
    pos += 1;
  }
  if (open) out += '</span>';
  return out;
}

export class GrammarChecker {
  constructor(view) {
    this.view = view;
    this.cache = new Map();                   // paragraph hash → [{offset (in the paragraph), length, …}]
    this.queue = [];
    this.busy = false;
    this.lastAt = 0;
    this.waitUntil = 0;
    this.matches = [];
    this.text = '';
    this.off = false;
    this.ignored = new Set((() => { try { return JSON.parse(localStorage.getItem(IGNORE_KEY) || '[]'); } catch { return []; } })());
    const ed = view.editor;
    ed.decorate = (lines) => this.decorate(lines);
    ed.ta.addEventListener('input', () => this.edited());
    ed.ta.addEventListener('click', () => this.popAtCursor());     // a click on an underline: what is wrong, and the fixes
    ed.ta.addEventListener('keydown', (e) => { if (e.key === 'Escape') this.hidePop(); else if (!/^(Shift|Control|Alt|Meta)$/.test(e.key)) this.hidePop(); });
    ed.ta.addEventListener('blur', () => setTimeout(() => { if (!this.pop || !this.pop.contains(document.activeElement)) this.hidePop(); }, 200));
    ed.el.addEventListener('scroll', () => this.hidePop(), { passive: true });
  }

  enabled() {
    const t = this.view.tab(this.view.active);
    return !this.off && this.view.conf().latex_grammar !== false && t && !t.binary && /\.(tex|md|txt)$/i.test(t.file);
  }

  // A new file in the editor (or the same one again): what is known shows at once, the rest is checked
  refresh() {
    this.hidePop();
    this.text = this.view.editor.value;
    this.rebuild();
    this.view.editor.paint();
    this.schedule(400);
  }

  edited() {
    const now = this.view.editor.value;
    const old = this.text;
    if (old && this.matches.length) {         // keep the underlines in place while the change is checked again
      let p = 0;
      while (p < old.length && p < now.length && old[p] === now[p]) p += 1;
      let s = 0;
      while (s < old.length - p && s < now.length - p && old[old.length - 1 - s] === now[now.length - 1 - s]) s += 1;
      const delta = now.length - old.length;
      const oldEnd = old.length - s;
      this.matches = this.matches.filter((m) => m.offset + m.length <= p || m.offset >= oldEnd)
        .map((m) => (m.offset >= oldEnd ? { ...m, offset: m.offset + delta } : m));
    }
    this.text = now;
    this.hidePop();
    this.schedule(1800);
  }

  schedule(ms) {
    clearTimeout(this.timer);
    if (!this.enabled()) { if (this.matches.length) { this.matches = []; this.view.editor.paint(); } return; }
    this.timer = setTimeout(() => this.check(), ms);
  }

  rebuild() {
    const out = [];
    for (const p of paragraphs(this.text)) {
      const got = this.cache.get(hash(p.text));
      if (got) for (const m of got) out.push({ ...m, offset: m.offset + p.start });
    }
    this.matches = out.filter((m) => !this.isIgnored(m));
  }

  isIgnored(m) {
    const word = this.text.slice(m.offset, m.offset + m.length);
    return this.ignored.has('rule:' + m.rule) || (m.kind === 'spelling' && this.ignored.has('word:' + word.toLowerCase()));
  }

  async check() {
    if (!this.enabled()) return;
    const todo = paragraphs(this.text).filter((p) => !this.cache.has(hash(p.text)));
    if (!todo.length) { this.rebuild(); this.view.editor.paint(); return; }
    if (this.busy) { this.again = true; return; }
    const wait = Math.max(this.waitUntil - Date.now(), this.lastAt + GAP_MS - Date.now());
    if (wait > 0) { clearTimeout(this.timer); this.timer = setTimeout(() => this.check(), wait + 50); return; }
    // the paragraphs nearest the cursor first
    const at = this.view.editor.ta.selectionStart;
    todo.sort((a, b) => Math.abs(a.start - at) - Math.abs(b.start - at));
    const batch = [];
    let size = 0;
    for (const p of todo) {
      if (batch.length && size + p.text.length + 2 > MAX_BATCH) break;
      batch.push(p);
      size += p.text.length + 2;
    }
    const joined = batch.map((p) => p.text).join('\n\n');
    this.busy = true;
    this.lastAt = Date.now();
    try {
      const r = await api.post(ROUTE, { text: joined });
      if (r.off) { this.off = true; return; }
      if (r.retry) {                              // it is being installed or started: ask again by itself
        if (r.installing && !this.told) { this.told = true; toast('Installing Mona\'s own spelling and grammar checker, once. The underlines appear when it is ready.'); }
        this.waitUntil = Date.now() + r.retry * 1000;
        this.schedule(r.retry * 1000);
        return;
      }
      let base = 0;
      for (const p of batch) {
        const end = base + p.text.length;
        this.cache.set(hash(p.text), (r.matches || []).filter((m) => m.offset >= base && m.offset < end).map((m) => ({ ...m, offset: m.offset - base })));
        base = end + 2;
      }
      if (this.cache.size > 4000) this.cache.delete(this.cache.keys().next().value);
    } catch (e) {
      if (!this.warned) { this.warned = true; toast('Spelling and grammar: ' + e.message, 'error'); }
      this.waitUntil = Date.now() + 60000;
      return;
    } finally {
      this.busy = false;
    }
    if (this.text === this.view.editor.value) { this.rebuild(); this.view.editor.paint(); }
    if (paragraphs(this.text).some((p) => !this.cache.has(hash(p.text))) || this.again) { this.again = false; this.schedule(GAP_MS); }
  }

  decorate(lines) {
    if (!this.matches.length || this.text !== this.view.editor.value) return lines;
    const starts = [0];
    const v = this.text;
    for (let i = 0; i < v.length; i += 1) if (v[i] === '\n') starts.push(i + 1);
    const per = new Map();
    for (const m of this.matches) {
      let a = m.offset;
      const b = m.offset + m.length;
      let line = upper(starts, a);
      while (a < b && line < starts.length) {
        const lineEnd = line + 1 < starts.length ? starts[line + 1] - 1 : v.length;
        const e = Math.min(b, lineEnd);
        if (e > a) (per.get(line) || per.set(line, []).get(line)).push([a - starts[line], e - starts[line], m.kind]);
        line += 1;
        a = starts[line] ?? b;
      }
    }
    if (!per.size) return lines;
    return lines.map((html, i) => (per.has(i) ? markHtml(html, per.get(i)) : html));
  }

  // ------------------------------------------------------------ the pop-up with the fixes
  popAtCursor() {
    const ta = this.view.editor.ta;
    if (ta.selectionStart !== ta.selectionEnd) { this.hidePop(); return; }
    const at = ta.selectionStart;
    const m = this.matches.find((x) => at >= x.offset && at <= x.offset + x.length);
    if (!m) { this.hidePop(); return; }
    if (this.pop && this.popFor === m) return;
    this.showPop(m);
  }

  showPop(m) {
    this.hidePop();
    const ed = this.view.editor;
    const word = this.text.slice(m.offset, m.offset + m.length);
    const fix = (value) => {
      if (this.view.editor.value.slice(m.offset, m.offset + m.length) !== word) { this.hidePop(); return; }
      ed.insert(value, m.offset, m.offset + m.length);
      this.matches = this.matches.filter((x) => x !== m);
      this.hidePop();
      ed.paint();
    };
    const ignore = (key) => {
      this.ignored.add(key);
      try { localStorage.setItem(IGNORE_KEY, JSON.stringify([...this.ignored].slice(-2000))); } catch {}
      this.matches = this.matches.filter((x) => !this.isIgnored(x));
      this.hidePop();
      ed.paint();
    };
    const label = { spelling: 'Spelling', grammar: 'Grammar', style: 'Style' }[m.kind] || 'Note';
    this.pop = h('div', { class: 'gm-pop', role: 'dialog', 'aria-label': label },
      h('span', { class: 'gm-kind muted' }, label),
      h('div', { class: 'gm-msg' }, m.message || m.short || 'Possible mistake'),
      m.replacements && m.replacements.length ? h('div', { class: 'gm-fixes' }, m.replacements.map((r) => h('button', { type: 'button', class: 'gm-fix',
        onmousedown: (e) => { e.preventDefault(); fix(r); } }, r || '(remove)'))) : null,
      h('div', { class: 'row' },
        m.kind === 'spelling' ? h('button', { type: 'button', class: 'btn ghost small', onmousedown: (e) => { e.preventDefault(); ignore('word:' + word.toLowerCase()); } }, 'Add to my words') : null,
        h('button', { type: 'button', class: 'btn ghost small', onmousedown: (e) => { e.preventDefault(); ignore('rule:' + m.rule); } }, 'Ignore this kind'),
        h('button', { type: 'button', class: 'btn ghost small', onmousedown: (e) => { e.preventDefault(); this.hidePop(); } }, 'Close')));
    this.popFor = m;
    ed.inner.append(this.pop);
    const xy = ed.caretXY(m.offset);
    const width = Math.min(360, ed.inner.clientWidth - 20);
    this.pop.style.left = Math.max(4, Math.min(xy.left, ed.inner.clientWidth - width - 8)) + 'px';
    this.pop.style.top = (xy.top + xy.height + 4) + 'px';
  }

  hidePop() {
    if (this.pop) this.pop.remove();
    this.pop = null;
    this.popFor = null;
  }
}

function upper(starts, offset) {           // the line (0-based) that holds offset
  let lo = 0;
  let hi = starts.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (starts[mid] <= offset) lo = mid; else hi = mid - 1;
  }
  return lo;
}
