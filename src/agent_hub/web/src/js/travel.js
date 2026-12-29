// 0.31.7 (asked for): the offline copy of the desktop app, in one line at the bottom of the sidebar.
// No server: a crossed-out Wi-Fi and how many changes wait. Syncing: a ring that fills as the files go. A click
// shows the details: sync now, back to the server, work offline now, what to keep on this computer, conflicts.
import { bridge, call } from './bridge.js';
import { h, icon, put, popover, button, toast } from './ui.js';

let el = null;
let info = null;
let touched = 0;

function ring(fraction) {
  const r = 7;
  const c = 2 * Math.PI * r;
  const f = Math.max(0.03, Math.min(1, fraction || 0));
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', '0 0 18 18');
  svg.setAttribute('class', 'travel-ring');
  svg.setAttribute('aria-hidden', 'true');
  const back = document.createElementNS(ns, 'circle');
  for (const [k, v] of Object.entries({ cx: 9, cy: 9, r, fill: 'none', 'stroke-width': 2.2, class: 'travel-ring-back' })) back.setAttribute(k, v);
  const front = document.createElementNS(ns, 'circle');
  for (const [k, v] of Object.entries({ cx: 9, cy: 9, r, fill: 'none', 'stroke-width': 2.2, class: 'travel-ring-front',
    'stroke-dasharray': `${c * f} ${c}`, transform: 'rotate(-90 9 9)', 'stroke-linecap': 'round' })) front.setAttribute(k, v);
  svg.append(back, front);
  return svg;
}

function size(n) {
  if (!n) return '0 MB';
  if (n >= 1024 ** 3) return (n / 1024 ** 3).toFixed(1) + ' GB';
  return Math.max(1, Math.round(n / 1024 ** 2)) + ' MB';
}

function ago(t) {
  if (!t) return 'never';
  const s = Math.round(Date.now() / 1000 - t);
  if (s < 60) return 'just now';
  if (s < 3600) return Math.round(s / 60) + ' min ago';
  if (s < 86400) return Math.round(s / 3600) + ' h ago';
  return Math.round(s / 86400) + ' d ago';
}

function fraction(i) {
  if (i.bytes_total) return i.bytes_done / i.bytes_total;
  return i.total ? i.done / i.total : 0;
}

function render() {
  if (!el || !info || !info.phase) { if (el) el.hidden = true; return; }
  el.hidden = false;
  const local = info.mode === 'local';
  document.documentElement.classList.toggle('offline-copy', local);     // "Connected" would speak of this computer's Mona
  let content;
  let cls = 'travel';
  if (info.phase === 'syncing') {
    content = [ring(fraction(info)), h('span', {}, info.total ? `Syncing ${info.done} / ${info.total}` : 'Comparing…')];
    cls += ' syncing';
  } else if (info.online === false) {
    const n = info.pending || 0;
    content = [icon('wifi-off'), h('span', {}, local ? `Offline${n ? ` · ${n} change${n > 1 ? 's' : ''} to sync` : ' · working here'}` : 'Server out of reach')];
    cls += ' offline';
  } else if (local) {
    content = [ring(info.back_wanted ? 1 : 0.5), h('span', {}, 'Server back · switching soon')];
    cls += ' back';
  } else if (info.phase === 'error') {
    content = [icon('warning'), h('span', {}, 'Offline copy: ' + (info.message || 'not synced'))];
    cls += ' error';
  } else {
    content = [icon('laptop'), h('span', {}, 'Offline copy ready')];
  }
  el.className = cls;
  el.title = local ? 'Working on this computer\'s copy' : 'Offline copy: ' + ago(info.last_sync);
  put(el, ...content);
}

function details() {
  const i = info || {};
  const local = i.mode === 'local';
  const areas = new Set(i.areas || []);
  const checks = Object.entries(i.all_areas || {}).map(([k, label]) => {
    const box = h('input', { type: 'checkbox', checked: areas.has(k), onchange: () => {
      if (box.checked) areas.add(k); else areas.delete(k);
      call('travelAction', 'areas', JSON.stringify([...areas]));
    } });
    return h('label', { class: 'check' }, box, ' ' + label);
  });
  const conflicts = (i.conflicts || []).slice(-5).reverse();
  const where = local ? 'You are working on this computer\'s copy: your chats, projects, notes, to-do, calendar and documents are all here; only the AI needs the server. What you change is sent as soon as the server answers again.'
    : i.online === false ? 'The server does not answer. The window changes to this computer\'s copy in a few seconds.'
      : 'Your chats, projects, notes, to-do, calendar and documents are copied to this computer, so they open (and LaTeX compiles) without the network.';
  popover(el, h('div', { class: 'travel-pop' },
    h('strong', {}, local ? 'Working offline' : 'Offline copy'),
    h('p', { class: 'muted small-text' }, where),
    h('p', { class: 'small-text' }, `Last sync: ${ago(i.last_sync)} · ${size(i.size)} on this computer`
      + (i.pending ? ` · ${i.pending} change${i.pending > 1 ? 's' : ''} waiting` : '')),
    i.message ? h('p', { class: 'small-text muted' }, i.message) : null,
    conflicts.length ? h('div', { class: 'travel-conflicts' }, h('span', { class: 'small-text' }, 'Changed on both sides (both kept):'),
      conflicts.map((c) => h('div', { class: 'small-text muted', title: c.kept }, c.path + ' → ' + c.kept.split('/').pop()))) : null,
    h('div', { class: 'row wrap' },
      i.online ? button('Sync now', { kind: 'small', icon: 'refresh', onclick: () => { call('travelAction', 'sync', ''); toast('Syncing…'); } }) : null,
      local && i.online ? button('Back to the server', { kind: 'small primary', icon: 'server', onclick: () => call('travelAction', 'server', '') }) : null,
      !local ? button('Work offline now', { kind: 'small', icon: 'wifi-off', onclick: () => call('travelAction', 'local', '') }) : null,
      button('Open the folder', { kind: 'small ghost', icon: 'folder-open', onclick: () => call('travelAction', 'folder', '') })),
    h('div', { class: 'travel-areas' }, h('span', { class: 'small-text' }, 'Keep on this computer:'), h('div', { class: 'travel-area-list' }, checks))),
  { label: 'Offline copy', above: true });
}

export async function setupTravel(target) {
  const b = bridge();
  el = target;
  if (!b || typeof b.travelState !== 'function') { el.hidden = true; return; }
  try { info = JSON.parse((await call('travelState')) || '{}'); } catch { info = null; }
  render();
  el.onclick = () => details();
  if (b.travelChanged) b.travelChanged.connect((json) => { try { info = JSON.parse(json); } catch { return; } render(); });
  const touch = () => { const now = Date.now(); if (now - touched > 4000) { touched = now; call('touch'); } };
  document.addEventListener('keydown', touch, true);
  document.addEventListener('pointerdown', touch, true);
}
