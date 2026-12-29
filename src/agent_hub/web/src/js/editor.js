// 0.13: the Code page's editor. A textarea (typing, selection, undo, the system's input methods) over a
// coloured copy of the text; both wrap at the window's edge the same way, so long lines continue on the next line
// and line numbers stay beside the line they belong to. Indentation follows the code: Enter keeps the indent and
// adds a level after ":" or an opening bracket, Tab / Shift+Tab indent or outdent the selected lines, closing
// brackets and quotes are added, Ctrl+/ comments lines, Ctrl+F finds and replaces, Ctrl+G goes to a line.
import { h, button, escapeHtml } from './ui.js';
import { highlightLines, languageOf, COMMENTS } from './highlight.js';

const PAIRS = { '(': ')', '[': ']', '{': '}', '"': '"', "'": "'", '`': '`' };
const CLOSERS = new Set([')', ']', '}']);
const DEDENT_AFTER = /^\s*(return|pass|break|continue|raise)\b/;

export class Editor {
  constructor(opts = {}) {
    this.opts = opts;               // { tabSize, wrap, fontSize, onChange, onSave, onCursor, readOnly }
    this.name = '';
    this.lang = 'text';
    this.tab = opts.tabSize || 4;
    this.rendered = [];
    this.frame = 0;
    this.el = h('div', { class: 'ed' + (opts.wrap === false ? ' nowrap' : '') });
    this.inner = h('div', { class: 'ed-inner' });
    this.hl = h('pre', { class: 'ed-hl', 'aria-hidden': 'true' });
    this.ta = h('textarea', { class: 'ed-ta', spellcheck: 'false', autocapitalize: 'off', autocomplete: 'off',
      autocorrect: 'off', wrap: opts.wrap === false ? 'off' : 'soft', 'aria-label': 'Code editor' });
    this.findBar = h('div', { class: 'ed-find', hidden: true });
    this.inner.append(this.hl, this.ta);
    this.el.append(this.findBar, this.inner);
    if (opts.fontSize) this.el.style.setProperty('--ed-font', opts.fontSize + 'px');
    this.ta.addEventListener('input', () => this.changed());
    this.ta.addEventListener('keydown', (e) => this.key(e));
    this.ta.addEventListener('beforeinput', (e) => this.beforeInput(e));
    for (const ev of ['keyup', 'click', 'select', 'focus']) this.ta.addEventListener(ev, () => this.cursorMoved());
    if (window.ResizeObserver) new ResizeObserver(() => this.fit()).observe(this.el);
  }

  // ------------------------------------------------------------ content
  set(text, name, opts = {}) {
    this.name = name || '';
    this.lang = languageOf(this.name);
    this.ta.value = text;
    this.ta.readOnly = !!opts.readOnly || !!this.opts.readOnly;
    this.el.classList.toggle('readonly', this.ta.readOnly);
    this.rendered = [];
    clearChildren(this.hl);
    this.paint(true);
    if (opts.line) this.goto(opts.line);
    else { this.ta.setSelectionRange(0, 0); this.el.scrollTop = 0; }
  }

  get value() { return this.ta.value; }

  setWrap(wrap) {
    this.el.classList.toggle('nowrap', !wrap);
    this.ta.setAttribute('wrap', wrap ? 'soft' : 'off');
    this.fit();
  }

  setTabSize(n) { this.tab = Math.max(1, Math.min(8, n || 4)); this.el.style.setProperty('--ed-tab', this.tab); }

  setFontSize(px) { this.el.style.setProperty('--ed-font', px + 'px'); this.fit(); }

  focus() { this.ta.focus({ preventScroll: true }); }

  changed() {
    cancelAnimationFrame(this.frame);
    this.frame = requestAnimationFrame(() => this.paint());
    if (this.opts.onChange) this.opts.onChange(this.ta.value);
  }

  // Colour the lines and update only the lines that changed (a long file stays quick to type in)
  paint(all = false) {
    let lines = highlightLines(this.ta.value, this.lang);
    if (this.decorate) lines = this.decorate(lines);          // 0.31.6: underlines (spelling, grammar) on top
    const nodes = this.hl.children;
    for (let i = 0; i < lines.length; i += 1) {
      if (!all && this.rendered[i] === lines[i] && nodes[i]) continue;
      if (nodes[i]) nodes[i].innerHTML = lines[i];
      else this.hl.append(lineNode(lines[i]));
    }
    while (nodes.length > lines.length) this.hl.lastChild.remove();
    this.rendered = lines;
    this.el.style.setProperty('--ed-gutter', String(String(lines.length).length + 1.5) + 'ch');
    this.fit();
    this.cursorMoved();
  }

  // The textarea is as tall (and, without wrapping, as wide) as the coloured text: the outer box scrolls both
  fit() {
    // 0.31.6: the textarea is absolute, so it never sizes the coloured text: one measure, no reset to 0 (faster typing)
    const height = Math.max(this.hl.scrollHeight, this.el.clientHeight) + 'px';
    if (this.ta.style.height !== height) this.ta.style.height = height;
    if (this.el.classList.contains('nowrap')) {
      this.ta.style.width = Math.max(this.hl.scrollWidth, this.el.clientWidth) + 'px';
      this.hl.style.width = this.ta.style.width;
    } else {
      this.ta.style.width = '';
      this.hl.style.width = '';
    }
  }

  // ------------------------------------------------------------ the cursor
  cursor() {
    const pos = this.ta.selectionStart;
    const before = this.ta.value.slice(0, pos);
    const line = before.split('\n').length;
    const col = pos - before.lastIndexOf('\n');
    return { line, col, selection: this.ta.value.slice(this.ta.selectionStart, this.ta.selectionEnd) };
  }

  cursorMoved() {
    const { line } = this.cursor();
    if (this.curLine !== line) {
      const old = this.hl.children[(this.curLine || 1) - 1];
      if (old) old.classList.remove('cur');
      this.curLine = line;
    }
    const node = this.hl.children[line - 1];
    if (node) node.classList.add('cur');
    if (this.opts.onCursor) this.opts.onCursor(this.cursor());
  }

  goto(line, select = false) {
    const lines = this.ta.value.split('\n');
    const n = Math.max(1, Math.min(lines.length, line | 0));
    let pos = 0;
    for (let i = 0; i < n - 1; i += 1) pos += lines[i].length + 1;
    this.ta.focus({ preventScroll: true });
    this.ta.setSelectionRange(pos, select ? pos + lines[n - 1].length : pos);
    this.reveal(n);
    this.cursorMoved();
  }

  // 0.31.6: where a character of the text is drawn, in the scrolled box (for pop-ups beside the cursor)
  caretXY(offset = this.ta.selectionStart) {
    const v = this.ta.value;
    const line = v.slice(0, offset).split('\n').length;
    const node = this.hl.children[line - 1];
    if (!node) return { top: 0, left: 0, height: 20 };
    const start = v.lastIndexOf('\n', offset - 1) + 1;
    const col = offset - start;
    const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
    let left = col;
    let t;
    while ((t = walker.nextNode())) {
      if (left <= t.length) {
        const r = document.createRange();
        r.setStart(t, left);
        r.setEnd(t, left);
        const rects = r.getClientRects();
        const rect = rects.length ? rects[rects.length - 1] : r.getBoundingClientRect();
        const box = this.inner.getBoundingClientRect();
        if (rect && (rect.width || rect.height)) return { top: rect.top - box.top, left: rect.left - box.left, height: rect.height || 20, line };
        break;
      }
      left -= t.length;
    }
    return { top: node.offsetTop, left: 0, height: 20, line };
  }

  // 0.31.6: show a line for a moment (after a jump from the PDF)
  flash(line) {
    const node = this.hl.children[line - 1];
    if (!node) return;
    node.classList.remove('flash');
    void node.offsetWidth;
    node.classList.add('flash');
    setTimeout(() => node.classList.remove('flash'), 1800);
  }

  reveal(line) {
    const node = this.hl.children[line - 1];
    if (!node) return;
    const top = node.offsetTop;
    const box = this.el;
    if (top < box.scrollTop + 20 || top > box.scrollTop + box.clientHeight - 40) box.scrollTop = Math.max(0, top - box.clientHeight / 3);
  }

  // ------------------------------------------------------------ editing (through the browser, so Ctrl+Z works)
  insert(text, selStart = null, selEnd = null) {
    if (selStart !== null) this.ta.setSelectionRange(selStart, selEnd === null ? selStart : selEnd);
    this.ta.focus({ preventScroll: true });
    const ok = document.execCommand && document.execCommand('insertText', false, text);
    if (!ok) {                                         // a browser without insertText: no undo for this step
      const { selectionStart: s, selectionEnd: e, value } = this.ta;
      this.ta.value = value.slice(0, s) + text + value.slice(e);
      this.ta.setSelectionRange(s + text.length, s + text.length);
      this.changed();
    }
  }

  lineRange() {
    const v = this.ta.value;
    const s = this.ta.selectionStart;
    let e = this.ta.selectionEnd;
    if (e > s && v[e - 1] === '\n') e -= 1;              // a selection ending at a line start leaves that line
    const start = v.lastIndexOf('\n', s - 1) + 1;
    let end = v.indexOf('\n', e);
    if (end < 0) end = v.length;
    return [start, end];
  }

  replaceLines(fn) {
    const [start, end] = this.lineRange();
    const lines = this.ta.value.slice(start, end).split('\n');
    const changed = fn(lines);
    const text = changed.join('\n');
    this.insert(text, start, end);
    this.ta.setSelectionRange(start, start + text.length);
  }

  key(e) {
    const mod = e.ctrlKey || e.metaKey;
    const v = this.ta.value;
    const s = this.ta.selectionStart;
    const end = this.ta.selectionEnd;
    if (mod && e.key.toLowerCase() === 's') { e.preventDefault(); e.stopPropagation(); if (this.opts.onSave) this.opts.onSave(); return; }
    if (mod && e.key.toLowerCase() === 'f' && !e.shiftKey) { e.preventDefault(); e.stopPropagation(); this.openFind(); return; }
    if (mod && e.key.toLowerCase() === 'h') { e.preventDefault(); e.stopPropagation(); this.openFind(true); return; }
    if (mod && e.key.toLowerCase() === 'g') { e.preventDefault(); e.stopPropagation(); this.askLine(); return; }
    if (e.key === 'Escape' && !this.findBar.hidden) { e.preventDefault(); this.closeFind(); return; }
    if (this.ta.readOnly) return;
    if (mod && (e.key === '/' || e.code === 'Slash')) { e.preventDefault(); e.stopPropagation(); this.toggleComment(); return; }
    if (mod && e.key === ']') { e.preventDefault(); this.indent(); return; }
    if (mod && e.key === '[') { e.preventDefault(); this.outdent(); return; }
    if (e.altKey && (e.key === 'ArrowUp' || e.key === 'ArrowDown') && !mod) { e.preventDefault(); this.moveLines(e.key === 'ArrowUp' ? -1 : 1, e.shiftKey); return; }
    if (mod && e.shiftKey && e.key.toLowerCase() === 'k') { e.preventDefault(); e.stopPropagation(); this.deleteLines(); return; }
    if (e.key === 'Tab' && !mod && !e.altKey) {
      e.preventDefault();
      if (e.shiftKey) this.outdent();
      else if (s !== end && v.slice(s, end).includes('\n')) this.indent();
      else {
        const col = s - (v.lastIndexOf('\n', s - 1) + 1);
        this.insert(' '.repeat(this.tab - (col % this.tab)));
      }
      return;
    }
    if (e.key === 'Enter' && !mod && !e.altKey && !e.isComposing) { e.preventDefault(); this.newline(); return; }
    if (e.key === 'Backspace' && s === end && s > 0 && !mod) {
      const lineStart = v.lastIndexOf('\n', s - 1) + 1;
      const before = v.slice(lineStart, s);
      if (before.length && /^ +$/.test(before)) {          // in the indentation: back one level
        e.preventDefault();
        const cut = before.length % this.tab || this.tab;
        this.insert('', s - Math.min(cut, before.length), s);
        return;
      }
      if (PAIRS[v[s - 1]] && v[s] === PAIRS[v[s - 1]]) { e.preventDefault(); this.insert('', s - 1, s + 1); return; }
    }
  }

  // typed characters: close brackets and quotes, step over a closer, outdent a lone closing bracket
  beforeInput(e) {
    if (this.ta.readOnly || e.inputType !== 'insertText' || !e.data || e.data.length !== 1) return;
    const ch = e.data;
    const v = this.ta.value;
    const s = this.ta.selectionStart;
    const end = this.ta.selectionEnd;
    const next = v[end] || '';
    const prev = v[s - 1] || '';
    if ((CLOSERS.has(ch) || `"'\``.includes(ch)) && s === end && next === ch) {
      e.preventDefault();
      this.ta.setSelectionRange(s + 1, s + 1);
      this.cursorMoved();
      return;
    }
    if (PAIRS[ch]) {
      const quote = `"'\``.includes(ch);
      if (s !== end) {                                     // wrap the selection
        e.preventDefault();
        const sel = v.slice(s, end);
        this.insert(ch + sel + PAIRS[ch], s, end);
        this.ta.setSelectionRange(s + 1, s + 1 + sel.length);
        return;
      }
      const roomAfter = !next || /[\s)\]},;:]/.test(next);
      if (quote && (/[\w\\]/.test(prev) || (this.lang === 'markdown' || this.lang === 'text'))) return;
      if (!roomAfter) return;
      e.preventDefault();
      this.insert(ch + PAIRS[ch]);
      this.ta.setSelectionRange(s + 1, s + 1);
      return;
    }
    if (CLOSERS.has(ch) && s === end) {
      const lineStart = v.lastIndexOf('\n', s - 1) + 1;
      const before = v.slice(lineStart, s);
      if (before.length >= this.tab && /^ +$/.test(before)) {
        e.preventDefault();
        this.insert(before.slice(this.tab) + ch, lineStart, s);
      }
    }
  }

  newline() {
    const v = this.ta.value;
    const s = this.ta.selectionStart;
    const end = this.ta.selectionEnd;
    const lineStart = v.lastIndexOf('\n', s - 1) + 1;
    const line = v.slice(lineStart, s);
    let indent = (line.match(/^[ \t]*/) || [''])[0];
    const trimmed = line.replace(/\s+$/, '');
    const last = trimmed.slice(-1);
    const next = v[end] || '';
    const unit = ' '.repeat(this.tab);
    if (this.lang === 'python' && DEDENT_AFTER.test(line) && !/[([{,\\]$/.test(trimmed)) {
      indent = indent.slice(0, Math.max(0, indent.length - this.tab));
    }
    const opens = (last === ':' && ['python', 'yaml'].includes(this.lang)) || ['{', '[', '('].includes(last) ||
      (this.lang === 'html' && /<[\w-][^/>]*>$/.test(trimmed) && !/<\/|\/>$/.test(trimmed));
    if (opens) {
      if (CLOSERS.has(next) && PAIRS[last] === next) {    // {|} becomes three lines with the cursor in the middle
        this.insert('\n' + indent + unit + '\n' + indent);
        const pos = s + 1 + indent.length + unit.length;
        this.ta.setSelectionRange(pos, pos);
        return;
      }
      this.insert('\n' + indent + unit);
      return;
    }
    this.insert('\n' + indent);
  }

  indent() {
    const unit = ' '.repeat(this.tab);
    this.replaceLines((lines) => lines.map((l) => (l.trim() ? unit + l : l)));
  }

  outdent() {
    const re = new RegExp(`^( {1,${this.tab}}|\\t)`);
    this.replaceLines((lines) => lines.map((l) => l.replace(re, '')));
  }

  toggleComment() {
    const [lineC, open, close] = COMMENTS[this.lang] || ['#'];
    if (lineC) {
      const esc = lineC.replace(/[.*+?^${}()|[\]\\/]/g, '\\$&');
      const re = new RegExp(`^(\\s*)${esc} ?`);
      this.replaceLines((lines) => {
        const all = lines.filter((l) => l.trim()).every((l) => re.test(l));
        const minIndent = Math.min(...lines.filter((l) => l.trim()).map((l) => l.match(/^\s*/)[0].length), 1e9);
        return lines.map((l) => (!l.trim() ? l : all ? l.replace(re, '$1') : l.slice(0, minIndent) + lineC + ' ' + l.slice(minIndent)));
      });
    } else if (open) {
      this.replaceLines((lines) => {
        const text = lines.join('\n');
        const t = text.trim();
        if (t.startsWith(open) && t.endsWith(close)) return [text.replace(open + ' ', '').replace(open, '').replace(' ' + close, '').replace(close, '')];
        return [open + ' ' + text + ' ' + close];
      });
    }
  }

  moveLines(dir, copy = false) {
    const v = this.ta.value;
    const [start, end] = this.lineRange();
    const block = v.slice(start, end);
    if (copy) { this.insert(block + '\n' + block, start, end); return; }
    if (dir < 0) {
      if (start === 0) return;
      const prevStart = v.lastIndexOf('\n', start - 2) + 1;
      const prev = v.slice(prevStart, start - 1);
      this.insert(block + '\n' + prev, prevStart, end);
      this.ta.setSelectionRange(prevStart, prevStart + block.length);
    } else {
      if (end >= v.length) return;
      let nextEnd = v.indexOf('\n', end + 1);
      if (nextEnd < 0) nextEnd = v.length;
      const nextLine = v.slice(end + 1, nextEnd);
      this.insert(nextLine + '\n' + block, start, nextEnd);
      const ns = start + nextLine.length + 1;
      this.ta.setSelectionRange(ns, ns + block.length);
    }
  }

  deleteLines() {
    const v = this.ta.value;
    const [start, end] = this.lineRange();
    this.insert('', start, Math.min(v.length, end + 1));
  }

  // ------------------------------------------------------------ find and replace, go to line
  openFind(replace = false) {
    const sel = this.ta.value.slice(this.ta.selectionStart, this.ta.selectionEnd);
    if (!this.findInput) {
      this.findInput = h('input', { type: 'search', placeholder: 'Find', 'aria-label': 'Find' });
      this.replaceInput = h('input', { type: 'text', placeholder: 'Replace', 'aria-label': 'Replace' });
      this.findCount = h('span', { class: 'muted small-text' });
      this.caseBox = h('input', { type: 'checkbox', 'aria-label': 'Match case' });
      this.findInput.addEventListener('input', () => this.countFound());
      this.findInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); this.findNext(e.shiftKey ? -1 : 1); }
        if (e.key === 'Escape') { e.preventDefault(); this.closeFind(); }
      });
      this.replaceInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); this.replaceOne(); }
        if (e.key === 'Escape') { e.preventDefault(); this.closeFind(); }
      });
      this.findBar.append(this.findInput, h('label', { class: 'small-text', title: 'Match case' }, this.caseBox, 'Aa'), this.findCount,
        button('Previous', { icon: 'chevron-up', iconOnly: true, kind: 'ghost small', onclick: () => this.findNext(-1) }),
        button('Next', { icon: 'chevron-down', iconOnly: true, kind: 'ghost small', onclick: () => this.findNext(1) }),
        this.replaceRow = h('span', { class: 'ed-replace' }, this.replaceInput,
          button('Replace', { kind: 'small', onclick: () => this.replaceOne() }),
          button('All', { kind: 'small', onclick: () => this.replaceAll() })),
        button('Close', { icon: 'close', iconOnly: true, kind: 'ghost small', onclick: () => this.closeFind() }));
    }
    this.findBar.hidden = false;
    if (replace) this.replaceShown = true;
    this.replaceRow.hidden = !this.replaceShown || this.ta.readOnly;
    if (sel && !sel.includes('\n')) this.findInput.value = sel;
    this.findInput.focus();
    this.findInput.select();
    this.countFound();
  }

  closeFind() { this.findBar.hidden = true; this.focus(); }

  matches() {
    const q = this.findInput ? this.findInput.value : '';
    if (!q) return [];
    const hay = this.caseBox.checked ? this.ta.value : this.ta.value.toLowerCase();
    const needle = this.caseBox.checked ? q : q.toLowerCase();
    const out = [];
    for (let i = hay.indexOf(needle); i >= 0 && out.length < 10000; i = hay.indexOf(needle, i + needle.length)) out.push(i);
    return out;
  }

  countFound() {
    const n = this.matches().length;
    this.findCount.textContent = this.findInput.value ? (n ? `${n} found` : 'No results') : '';
  }

  findNext(dir = 1) {
    const all = this.matches();
    if (!all.length) { this.countFound(); return; }
    const q = this.findInput.value;
    const from = dir > 0 ? this.ta.selectionEnd : this.ta.selectionStart - 1;
    let pos = dir > 0 ? all.find((i) => i >= from) : [...all].reverse().find((i) => i <= from);
    if (pos === undefined) pos = dir > 0 ? all[0] : all[all.length - 1];
    this.ta.setSelectionRange(pos, pos + q.length);
    this.reveal(this.ta.value.slice(0, pos).split('\n').length);
    this.cursorMoved();
    this.findCount.textContent = `${all.indexOf(pos) + 1} of ${all.length}`;
  }

  replaceOne() {
    if (this.ta.readOnly) return;
    const q = this.findInput.value;
    const sel = this.ta.value.slice(this.ta.selectionStart, this.ta.selectionEnd);
    const same = this.caseBox.checked ? sel === q : sel.toLowerCase() === q.toLowerCase();
    if (q && same) this.insert(this.replaceInput.value);
    this.findNext(1);
  }

  replaceAll() {
    if (this.ta.readOnly) return;
    const all = this.matches();
    if (!all.length) return;
    const q = this.findInput.value;
    const v = this.ta.value;
    let out = '';
    let last = 0;
    for (const i of all) { out += v.slice(last, i) + this.replaceInput.value; last = i + q.length; }
    out += v.slice(last);
    this.insert(out, 0, v.length);
    this.findCount.textContent = `${all.length} replaced`;
  }

  askLine() {
    const input = h('input', { type: 'number', min: 1, placeholder: 'Line', 'aria-label': 'Go to line', class: 'ed-goto' });
    const box = h('div', { class: 'ed-find' }, h('span', { class: 'small-text' }, 'Go to line'), input,
      button('Go', { kind: 'small', onclick: () => go() }));
    const go = () => { const v = parseInt(input.value, 10); box.remove(); if (v) this.goto(v, true); };
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); go(); } if (e.key === 'Escape') { box.remove(); this.focus(); } });
    this.el.prepend(box);
    input.focus();
  }
}

function lineNode(html) {
  const d = document.createElement('div');
  d.className = 'l';
  d.innerHTML = html;
  return d;
}

function clearChildren(el) { while (el.firstChild) el.removeChild(el.firstChild); }

export { escapeHtml };
