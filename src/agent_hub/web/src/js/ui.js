// Small DOM helpers: h() builds elements, icon() returns a line icon, plus toasts, dialogs, menus and a safe
// Markdown subset for replies (text is escaped first; no HTML from the model is ever inserted).
import { ICONS } from './icons.js';
import { toHtml } from './formula.js';

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === 'html') el.innerHTML = v;
    else if (v === true) el.setAttribute(k, '');
    else el.setAttribute(k, v);
  }
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

// Text from external tools (status, activity, tool names, model labels) without emoji or pictographic symbols.
const PICTO = /[\p{Extended_Pictographic}\u{1F1E6}-\u{1F1FF}\u{2300}-\u{23FF}\u{25A0}-\u{25FF}\u{2600}-\u{27BF}\u{2B00}-\u{2BFF}\u{FE00}-\u{FE0F}\u{200D}\u{20E3}]/gu;
export function plain(text, limit = 0) {
  const raw = String(text ?? '');
  let out = raw.replace(PICTO, '');
  if (out !== raw) out = out.replace(/^[\s|·:-]+/, '');
  out = out.replace(/[ \t]{2,}/g, ' ').trim();
  return limit ? out.slice(0, limit) : out;
}

// Status mark of a chat (tabs, sidebar, header): idle or read → nothing; running → a subtle line spinner (muted);
// waiting for you → the line warning icon (accent); error → the line warning icon (error colour); queued → the line
// clock icon (muted); a finished reply not read yet → a small accent dot (the only dot).
export function statusMark(st, unread = false) {
  const titles = { running: 'Working', approval: 'Needs your answer', error: 'Error', interrupted: 'Interrupted',
    queued: 'Waiting for a free model', done: 'Reply ready' };
  const el = document.createElement('span');
  el.className = 'mark mark-' + (st === 'interrupted' ? 'error' : st) + (st === 'done' && unread ? ' unread' : '');
  el.setAttribute('aria-hidden', 'true');
  if (st === 'running') el.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round"><circle cx="12" cy="12" r="7" opacity=".25"/><path d="M12 5a7 7 0 0 1 7 7"/></svg>';
  else if (st === 'approval' || st === 'error' || st === 'interrupted') el.append(icon('warning'));
  else if (st === 'queued') el.append(icon('clock'));
  if ((st === 'done' && unread) || titles[st] && st !== 'done') el.title = titles[st];
  return el;
}

export function icon(name, cls = '') {
  const span = document.createElement('span');
  span.className = 'icon ' + cls;
  span.setAttribute('aria-hidden', 'true');
  span.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" ' +
    'stroke-linecap="round" stroke-linejoin="round">' + (ICONS[name] || ICONS.circle) + '</svg>';
  return span;
}

export function button(label, opts = {}) {
  const b = h('button', { class: 'btn ' + (opts.kind || '') + (opts.iconOnly ? ' icon-only' : ''), type: 'button', title: opts.title || (opts.iconOnly || opts.icon ? label : null),
    'aria-label': opts.iconOnly || opts.icon ? label : null, onclick: opts.onclick, disabled: opts.disabled, 'data-key': opts.key });
  if (opts.icon) b.append(icon(opts.icon));
  if (!opts.iconOnly) b.append(h('span', {}, label));
  return b;
}

export function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }

// Replace the content of ``el`` (arrays are flattened, null / false skipped).
export function put(el, ...children) {
  clear(el);
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

// 0.27: fewer notifications. A plain confirmation of what you just did and can already see ("Saved", "Copied",
// "New note: …", "… is on the page") is not shown any more; errors, warnings, progress and anything you could not
// see otherwise still are. Settings › General › Notifications › Show confirmations brings them back.
const CONFIRMATION = new RegExp('^(saved|copied|sent|uploaded|undone|updated|deleted|removed|moved|renamed|archived|' +
  'pinned|unpinned|done|new note|conversation copied|token removed|key saved|key removed|merged|discarded|keep working)\\b|' +
  '( saved| is on the page| are on the page| frame is on the page| is now in the template list)', 'i');
let showConfirmations = false;
export function setConfirmations(on) { showConfirmations = !!on; }
export function isConfirmation(text) {
  return typeof text === 'string' && CONFIRMATION.test(text.trim()) && !/\b(not|no|cannot|could not|failed|error)\b/i.test(text);
}

export function toast(text, kind = '') {
  if (!kind && !showConfirmations && isConfirmation(text)) return h('div');      // a quiet confirmation: nothing shown
  const box = document.getElementById('toasts');
  const t = h('div', { class: 'toast ' + kind, role: 'status' }, text);
  box.append(t);
  setTimeout(() => t.classList.add('out'), 3800);
  setTimeout(() => t.remove(), 4400);
  return t;
}

// 0.20.1: a notice in the app's own look: it says one thing, offers one action, and leaves by itself. Clicking the
// text shows the details (when there are some); the cross dismisses it at once.
export function notice(text, { detail = '', label = '', onclick = null, iconName = 'info', seconds = 9 } = {}) {
  const box = document.getElementById('toasts');
  let timer = 0;
  const close = () => { clearTimeout(timer); t.classList.add('out'); setTimeout(() => t.remove(), 500); };
  const more = detail ? h('div', { class: 'notice-detail small-text muted', hidden: true }, detail) : null;
  const main = h('button', { type: 'button', class: 'notice-text', title: detail ? 'Show the details' : '',
    onclick: () => { if (more) { more.hidden = !more.hidden; clearTimeout(timer); } } }, text);
  const t = h('div', { class: 'toast notice', role: 'status' },
    h('div', { class: 'notice-row' }, icon(iconName), main,
      label ? button(label, { kind: 'small', onclick: () => { close(); if (onclick) onclick(); } }) : null,
      button('Dismiss', { icon: 'close', iconOnly: true, kind: 'ghost small', onclick: close })), more);
  box.append(t);
  timer = setTimeout(close, seconds * 1000);
  t.addEventListener('mouseenter', () => clearTimeout(timer));
  t.addEventListener('mouseleave', () => { timer = setTimeout(close, 4000); });
  return t;
}

// A toast with one action (Undo): stays 10 s, the button removes it.
export function actionToast(text, label, onclick, iconName = '') {
  const box = document.getElementById('toasts');
  const b = button(label, { kind: 'small', icon: iconName, onclick: () => { t.remove(); onclick(); } });
  const t = h('div', { class: 'toast with-action', role: 'status' }, h('span', {}, text), b);
  box.append(t);
  setTimeout(() => t.classList.add('out'), 9400);
  setTimeout(() => t.remove(), 10000);
  return t;
}

export function dialog(title, body, actions = []) {
  return new Promise((resolve) => {
    const prev = document.activeElement;
    const close = (value) => { overlay.remove(); if (prev && prev.focus) prev.focus(); resolve(value); };
    const box = h('div', { class: 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': title },
      h('div', { class: 'dialog-head' }, h('h2', {}, title),
        button('Close', { icon: 'close', iconOnly: true, kind: 'ghost', onclick: () => close(null) })),
      h('div', { class: 'dialog-body' }, body),
      actions.length ? h('div', { class: 'dialog-actions' }, actions.map((a) =>
        button(a.label, { kind: a.kind || '', icon: a.icon, onclick: async () => {
          const v = a.value ? await a.value() : a.label;
          if (v !== false) close(v);
        } }))) : null);
    const overlay = h('div', { class: 'overlay', onclick: (e) => { if (e.target === overlay) close(null); } }, box);
    overlay.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.stopPropagation(); close(null); } });
    document.body.append(overlay);
    const first = box.querySelector('input, textarea, select, .dialog-actions .btn.primary') || box.querySelector('button');
    if (first) first.focus();
  });
}

export async function confirmDialog(title, text, okLabel = 'OK', kind = 'primary') {
  return (await dialog(title, h('p', {}, text), [{ label: 'Cancel' }, { label: okLabel, kind, value: () => 'ok' }])) === 'ok';
}

export async function promptDialog(title, label, value = '') {
  const input = h('input', { type: 'text', value, 'aria-label': label });
  const res = await dialog(title, h('label', { class: 'field' }, h('span', {}, label), input),
    [{ label: 'Cancel' }, { label: 'OK', kind: 'primary', value: () => input.value }]);
  return res === null || res === 'Cancel' ? null : res;
}

export function menu(anchor, items) {
  document.querySelectorAll('.menu').forEach((m) => m.remove());
  const m = h('div', { class: 'menu', role: 'menu' }, items.filter(Boolean).map((it) => it === '-' ? h('hr') :
    h('button', { class: 'menu-item' + (it.danger ? ' danger' : ''), role: 'menuitem', type: 'button',
      onclick: () => { m.remove(); it.onclick(); } }, it.icon ? icon(it.icon) : null, h('span', {}, it.label),
      it.hint ? h('kbd', {}, it.hint) : null)));
  document.body.append(m);
  placeInView(m, anchor.getBoundingClientRect());
  const away = (e) => { if (!m.contains(e.target)) { m.remove(); document.removeEventListener('pointerdown', away, true); } };
  setTimeout(() => document.addEventListener('pointerdown', away, true));
  m.addEventListener('keydown', (e) => {
    const items = [...m.querySelectorAll('.menu-item')];
    const i = items.indexOf(document.activeElement);
    if (e.key === 'ArrowDown') { items[(i + 1) % items.length].focus(); e.preventDefault(); }
    if (e.key === 'ArrowUp') { items[(i - 1 + items.length) % items.length].focus(); e.preventDefault(); }
    if (e.key === 'Escape') { m.remove(); anchor.focus(); }
  });
  const first = m.querySelector('.menu-item');
  if (first) first.focus();
  return m;
}

// A popover anchored to an element: wraps its text, sizes to its content up to a sensible width, and is placed
// (and kept) inside the window at any size and zoom. Closes on Escape or a click elsewhere.
export function popover(anchor, content, opts = {}) {
  document.querySelectorAll('.popover').forEach((p) => p.remove());
  const box = h('div', { class: 'popover', role: opts.role || 'dialog', 'aria-label': opts.label || null, tabindex: '-1' }, content);
  document.body.append(box);
  const place = () => placeInView(box, anchor.getBoundingClientRect(), opts.above);
  place();
  const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(place) : null;
  if (ro) ro.observe(box);
  const close = () => { box.remove(); if (ro) ro.disconnect(); document.removeEventListener('pointerdown', away, true);
    removeEventListener('resize', place); };
  const away = (e) => { if (!box.contains(e.target) && !anchor.contains(e.target)) close(); };
  setTimeout(() => document.addEventListener('pointerdown', away, true));
  addEventListener('resize', place);
  box.addEventListener('keydown', (e) => { if (e.key === 'Escape') { close(); anchor.focus(); } });
  box.close = close;
  box.place = place;
  (box.querySelector('button, select, input, [tabindex="0"]') || box).focus();
  return box;
}

// Position ``el`` (position: fixed) next to the rectangle ``r`` and inside the viewport.
export function placeInView(el, r, above = false) {
  const margin = 8;
  el.style.maxWidth = Math.min(420, innerWidth - 2 * margin) + 'px';
  el.style.maxHeight = (innerHeight - 2 * margin) + 'px';
  const w = el.offsetWidth, hgt = el.offsetHeight;
  const below = r.bottom + 6, top = r.top - hgt - 6;
  let y = above ? (top >= margin ? top : below) : (below + hgt <= innerHeight - margin ? below : top);
  y = Math.max(margin, Math.min(y, innerHeight - hgt - margin));
  const x = Math.max(margin, Math.min(r.left, innerWidth - w - margin));
  el.style.left = x + 'px';
  el.style.top = y + 'px';
}

export function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

// Safe Markdown subset: fenced code, inline code, bold, italic, headings, lists, links (http/https only).
export function markdown(text) {
  const blocks = String(text || '').split(/```/);
  let out = '';
  blocks.forEach((part, i) => {
    if (i % 2 === 1) {
      const nl = part.indexOf('\n');
      const lang = nl > 0 ? part.slice(0, nl).trim() : '';
      const code = nl > 0 ? part.slice(nl + 1) : part;
      out += `<pre class="code"><div class="code-head"><span>${escapeHtml(lang)}</span><button type="button" class="copy-code">Copy</button></div><code>${escapeHtml(code.replace(/\n$/, ''))}</code></pre>`;
      return;
    }
    const lines = part.split('\n');
    let list = '';
    for (const line of lines) {
      const li = line.match(/^\s*(?:[-*]|\d+\.)\s+(.*)$/);
      if (li) { if (!list) { out += '<ul>'; list = 'ul'; } out += '<li>' + inline(li[1]) + '</li>'; continue; }
      if (list) { out += '</ul>'; list = ''; }
      // 0.23: a picture of a note, ![caption](picture:name) — drawn by the Notes page, which knows the note
      const pic = line.match(/^\s*!\[([^\]]*)\]\(picture:([A-Za-z0-9_.\-]+)\)\s*$/);
      if (pic) { out += `<figure class="note-figure"><img data-note-image="${escapeHtml(pic[2])}" alt="${escapeHtml(pic[1])}">${pic[1] ? `<figcaption>${escapeHtml(pic[1])}</figcaption>` : ''}</figure>`; continue; }
      const hd = line.match(/^(#{1,4})\s+(.*)$/);
      if (hd) { out += `<h${hd[1].length + 2}>${inline(hd[2])}</h${hd[1].length + 2}>`; continue; }
      out += line.trim() ? '<p>' + inline(line) + '</p>' : '';
    }
    if (list) out += '</ul>';
  });
  return out;
}
// One line of Markdown, raw text in, safe HTML out. Inline code and links are escaped as they are; the prose between
// them goes through formula.js (0.15), which escapes it and draws $…$, \ce{} and formulas such as CO2.
const PROTECTED = /(`[^`]+`|\[[^\]]+\]\(https?:\/\/[^\s)]+\)|https?:\/\/[^\s<>"']+)/;
function inline(raw) {
  return String(raw).split(PROTECTED).map((piece, i) => {
    if (i % 2) {
      return escapeHtml(piece).replace(/^`([^`]+)`$/, '<code>$1</code>')
        .replace(/^\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)$/, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
    }
    return toHtml(piece);
  }).join('').replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, '$1<em>$2</em>');
}

export function timeAgo(ts) {
  if (!ts) return '';
  const s = (Date.now() / 1000) - ts;
  if (s < 60) return 'just now';
  if (s < 3600) return Math.floor(s / 60) + ' min ago';
  if (s < 86400) return Math.floor(s / 3600) + ' h ago';
  return new Date(ts * 1000).toLocaleDateString();
}

export function field(label, input, hint = '') {
  return h('label', { class: 'field' }, h('span', {}, label), input, hint ? h('small', {}, hint) : null);
}

export function toggle(label, checked, onchange, hint = '') {
  const input = h('input', { type: 'checkbox', role: 'switch', checked, onchange: (e) => onchange(e.target.checked) });
  return h('label', { class: 'toggle' }, input, h('span', { class: 'switch' }), h('span', { class: 'toggle-text' },
    h('span', {}, label), hint ? h('small', {}, hint) : null));
}

export function select(options, value, onchange, label = '') {
  const s = h('select', { onchange: (e) => onchange(e.target.value), 'aria-label': label || null },
    options.map(([v, t]) => h('option', { value: v, selected: v === value }, t)));
  return s;
}

// 0.23.2: page headers never draw their buttons over each other. A header whose buttons with their names do not fit
// (measured, whatever the screen) shows the secondary buttons as icons (the name stays as tooltip and for screen
// readers); what still does not fit scrolls sideways. Watches every header the pages put on screen.
export function fitBars(root = document.body) {
  if (!window.ResizeObserver || !window.MutationObserver) return;
  const BAR = '.code-actions, .doc-actions, .topbar > .row, .cal-bar > .row';      // 0.27: every top bar's buttons
  const fit = (bar) => {
    bar.classList.add('fitting');
    bar.classList.remove('compact');
    if (bar.scrollWidth > bar.clientWidth + 1) bar.classList.add('compact');
  };
  const sizes = new ResizeObserver((entries) => { for (const e of entries) fit(e.target); });
  const kids = new MutationObserver((records) => { for (const r of records) if (r.target.matches && r.target.matches(BAR)) fit(r.target); });
  const seen = new WeakSet();
  const watch = (bar) => { if (seen.has(bar)) return; seen.add(bar); sizes.observe(bar); kids.observe(bar, { childList: true }); fit(bar); };
  root.querySelectorAll(BAR).forEach(watch);
  new MutationObserver((records) => {
    for (const r of records) for (const n of r.addedNodes) {
      if (n.nodeType !== 1) continue;
      if (n.matches(BAR)) watch(n);
      else if (n.firstElementChild) n.querySelectorAll(BAR).forEach(watch);
    }
  }).observe(root, { childList: true, subtree: true });
}
