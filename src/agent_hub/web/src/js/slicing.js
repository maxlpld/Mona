// 0.26: from a model to a print, in one window: which printer, how fine, which filament for each colour — slice — then
// what it takes (time, filament) and Start. A print only starts from the button here, or after your yes to Mona.
import { api } from './api.js';
import { h, icon, button, toast, put, dialog, select, toggle } from './ui.js';
import { saveAs } from './save.js';

const LAST = 'mona-slice-options';
const load = () => { try { return JSON.parse(localStorage.getItem(LAST) || '{}') || {}; } catch { return {}; } };
const keep = (o) => { try { localStorage.setItem(LAST, JSON.stringify(o)); } catch {} };
const QUALITY = [['extra-fine', 'Extra fine · 0.08 mm'], ['fine', 'Fine · 0.12 mm'], ['optimal', 'Optimal · 0.16 mm'], ['standard', 'Standard · 0.20 mm'], ['draft', 'Draft · 0.24 mm'], ['extra-draft', 'Fast draft · 0.28 mm']];
const PLATES = [['textured', 'Textured PEI'], ['smooth', 'Smooth PEI / high temperature'], ['cool', 'Cool plate'], ['engineering', 'Engineering plate']];

export function duration(s) {
  if (!s && s !== 0) return '';
  const m = Math.round(s / 60);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, '0')} min`;
}
export const swatch = (c, title = '') => h('i', { class: 'swatch', style: { background: c || 'transparent' }, title: title || c });

/** What a sliced file says, in one line. */
export function sliceFacts(s) {
  const r = s.result || {};
  return [duration(r.seconds), r.grams ? `${r.grams} g` : '', r.layers ? `${r.layers} layers` : '', s.model_name].filter(Boolean).join(' · ');
}

/** The picture of a sliced file (it needs the sign-in, so it is fetched). */
export function slicePicture(s) {
  const box = h('div', { class: 'slice-pic' }, icon('cube'));
  api.request('GET', `/api/v1/slices/${s.id}/picture`, undefined, { raw: true }).then((r) => r.blob()).then((b) => { const url = URL.createObjectURL(b); put(box, h('img', { src: url, alt: '', onload: () => URL.revokeObjectURL(url) })); }).catch(() => {});
  return box;
}

export async function downloadSlice(s) {
  try { await saveAs(`${s.title}.gcode.3mf`, 'model/3mf', async () => (await api.request('GET', `/api/v1/slices/${s.id}/file`, undefined, { raw: true })).blob(), { pickFirst: true }); } catch (e) { toast(e.message, 'error'); }
}

/** {project, colors} to slice a model, or {slice} for a file that is sliced already. */
export async function printDialog({ project = '', colors = [''], slice = null }) {
  let all;
  try { all = await api.get('/api/v1/printers'); } catch (e) { toast(e.message, 'error'); return; }
  const box = h('div', { class: 'print-box' });
  const shown = dialog(slice ? `Print “${slice.title}”` : `Print “${project}”`, box, []);
  const alive = () => box.isConnected;
  const close = () => { const o = box.closest('.overlay'); if (o) { const x = o.querySelector('.dialog-head .btn'); if (x) x.click(); else o.remove(); } };
  const opts = { quality: 'standard', infill: 15, supports: false, brim: false, copies: 1, plate: 'textured', ...load() };
  opts.copies = 1;
  let pid = ''; let slots = []; let cur = slice; let busy = false; let said = '';
  const printer = () => all.printers.find((p) => p.id === pid);
  const single = (p) => (p.nozzles || 1) < 2;

  const listen = (ev) => {
    const e = ev.detail;
    if (!alive()) { api.removeEventListener('event', listen); return; }
    if (e.type === 'slice.changed' && cur && e.slice && e.slice.id === cur.id) { cur = e.slice; draw(); }
    if (e.type === 'printers.changed' || e.type === 'printer.changed') { clearTimeout(listen.t); listen.t = setTimeout(async () => { const r = await api.get('/api/v1/printers').catch(() => null); if (r && alive()) { all = r; if (!busy && !box.contains(document.activeElement)) draw(); } }, 1500); }
  };
  api.addEventListener('event', listen);
  shown.then(() => api.removeEventListener('event', listen));

  const wanted = () => (cur && cur.state === 'done' ? ((cur.result || {}).filaments || []).map((f) => ({ color: f.color, type: f.type })) : colors.map((c) => ({ color: c || '', type: '' })));
  async function pick(id) {
    pid = id; said = '';
    const p = printer();
    slots = [];
    const types = p ? p.status.filaments.filter((f) => !f.empty).map((f) => f.type) : [];
    const main = [...new Set(types)].sort((a, b) => types.filter((t) => t === b).length - types.filter((t) => t === a).length || (b === 'PLA') - (a === 'PLA'))[0] || '';      // one material for the whole print, as Mona does
    if (types.length) { try { slots = (await api.post(`/api/v1/printers/${id}/match`, { filaments: wanted().map((w) => ({ ...w, type: w.type || main })) })).slots.map((s) => s.slot); } catch {} }
    const loaded = p ? p.status.filaments.filter((f) => !f.empty) : [];
    slots = wanted().map((_, i) => (slots[i] === undefined || slots[i] === null ? (loaded[0] || {}).slot ?? null : slots[i]));
    if (cur && cur.made_here && cur.printer !== id && project) cur = null;           // sliced for another printer
    if (alive()) draw();
  }

  const printers = () => h('div', { class: 'print-printers', role: 'radiogroup', 'aria-label': 'Printer' }, all.printers.map((p) => {
    const no = !single(p) || (slice && slice.model && p.model_code && slice.model !== p.model_code);
    return h('button', { type: 'button', role: 'radio', 'aria-checked': String(p.id === pid), class: 'print-printer' + (p.id === pid ? ' on' : ''), disabled: no, title: no ? (single(p) ? `This file was sliced for the ${slice.model_name}` : 'Has several nozzles: slice in its own slicer') : '', onclick: () => pick(p.id) },
      h('strong', {}, p.name), h('small', {}, `${p.model} · ${p.online ? { idle: 'ready', finished: 'ready', failed: 'ready', printing: 'printing', paused: 'paused', preparing: 'starting' }[p.status.state] || p.status.state : p.why || 'offline'}`));
  }));

  const filamentRows = () => {
    const p = printer();
    const loaded = p ? p.status.filaments.filter((f) => !f.empty) : [];
    if (!loaded.length) return h('p', { class: 'muted small-text' }, 'This printer does not say which filament is loaded: PLA is assumed.');
    const mixed = new Set(slots.map((s) => (loaded.find((x) => x.slot === s) || {}).type).filter(Boolean));
    return h('div', { class: 'print-filaments' }, mixed.size > 1 ? h('p', { class: 'small-text cad-warn' }, `${[...mixed].join(' and ')} in one print seldom stick to each other.`) : null, wanted().map((w, i) => {
      const f = loaded.find((x) => x.slot === slots[i]);
      return h('label', { class: 'print-filament' }, w.color ? swatch(w.color, 'Colour in the model') : h('span', { class: 'muted small-text' }, 'Filament'), icon('chevron-right'), f ? swatch(f.color) : null,
        h('select', { 'aria-label': 'Filament', onchange: (e) => { slots[i] = +e.target.value; draw(); } }, loaded.map((x) => h('option', { value: x.slot, selected: x.slot === slots[i] }, `${x.label} · ${x.name || x.type}`))));
    }));
  };

  function draw() {
    if (!alive()) return;
    if (!all.printers.length) {
      put(box, h('div', { class: 'desk-empty' }, icon('printer3d'), h('p', {}, 'No printer is connected yet.'), button('Connect a printer', { kind: 'primary', onclick: () => { close(); location.hash = '#/workshop/printers'; } })));
      return;
    }
    const p = printer();
    const parts = [printers()];
    if (!cur) {
      parts.push(filamentRows(), h('div', { class: 'print-options' },
        h('label', { class: 'field' }, h('span', {}, 'Quality'), select(QUALITY, opts.quality, (v) => { opts.quality = v; keep(opts); }, 'Quality')),
        h('label', { class: 'field' }, h('span', {}, 'Plate'), select(PLATES, opts.plate, (v) => { opts.plate = v; keep(opts); }, 'Plate')),
        h('label', { class: 'field' }, h('span', {}, 'Infill (%)'), h('input', { type: 'number', min: 0, max: 100, step: 5, value: opts.infill, onchange: (e) => { opts.infill = Math.max(0, Math.min(100, +e.target.value || 0)); e.target.value = opts.infill; keep(opts); } })),
        h('label', { class: 'field' }, h('span', {}, 'Copies'), h('input', { type: 'number', min: 1, max: 50, value: opts.copies, onchange: (e) => { opts.copies = Math.max(1, Math.min(50, +e.target.value || 1)); e.target.value = opts.copies; } }))),
      h('div', { class: 'print-toggles' }, toggle('Supports', opts.supports, (v) => { opts.supports = v; keep(opts); }), toggle('Brim (holds small feet)', opts.brim, (v) => { opts.brim = v; keep(opts); })));
      const sl = all.slicer;
      if (!sl.ready) parts.push(h('div', { class: 'print-note' }, icon('warning'), h('span', { class: 'grow' }, 'There is no slicer on the computer where Mona runs yet.'), button('Set it up', { kind: 'small', onclick: () => { close(); location.hash = '#/workshop/printers'; } })));
      parts.push(foot(button(busy ? 'Slicing…' : 'Slice', { kind: 'primary', icon: 'layers', disabled: busy || !p || !sl.ready, onclick: go })));
    } else if (cur.state === 'running' || cur.state === 'waiting') {
      parts.push(h('div', { class: 'print-wait' }, h('div', { class: 'update-track' }, h('div', { class: 'update-fill indeterminate' })), h('p', { role: 'status' }, cur.state === 'waiting' ? 'Slicing in the desktop app…' : 'Slicing…')), foot(button('Stop', { onclick: async () => { await api.del(`/api/v1/slices/${cur.id}`).catch(() => {}); cur = null; draw(); } })));
    } else if (cur.state === 'failed') {
      parts.push(h('div', { class: 'print-note bad' }, icon('warning'), h('span', { class: 'grow' }, cur.error || 'Slicing failed')), foot(project ? button('Change the settings', { kind: 'primary', onclick: () => { cur = null; draw(); } }) : null));
    } else {
      const sending = cur.sending;
      parts.push(h('div', { class: 'print-result' }, slicePicture(cur), h('div', {}, h('strong', {}, duration((cur.result || {}).seconds) || 'Sliced'), h('p', { class: 'muted' }, sliceFacts(cur).replace(duration((cur.result || {}).seconds) + ' · ', '')),
        ((cur.result || {}).warnings || []).slice(0, 3).map((w) => h('p', { class: 'small-text cad-warn' }, w)))),
      filamentRows(),
      h('div', { class: 'print-toggles' }, toggle('Level the bed first', opts.leveling !== false, (v) => { opts.leveling = v; keep(opts); }), toggle('Timelapse', !!opts.timelapse, (v) => { opts.timelapse = v; keep(opts); })));
      if (p && !p.can_start) parts.push(h('div', { class: 'print-note' }, icon('info'), h('span', {}, p.via === 'cloud' ? 'This printer is connected through its account, which only lets Mona watch it. Download the file for the maker’s app, or connect the printer with its address and access code.' : p.online ? p.help : `${p.name} is not reachable: ${p.why}`)));
      const working = p && ['printing', 'paused', 'preparing'].includes(p.status.state);
      if (p && p.can_start && working && !sending) parts.push(h('div', { class: 'print-note' }, icon('clock'), h('span', {}, `${p.name} is busy with “${p.status.job}”. The sliced file waits under Print files.`)));
      parts.push(foot(project ? button('Change the settings', { onclick: () => { cur = null; draw(); }, disabled: busy }) : null, button('Download', { icon: 'download', onclick: () => downloadSlice(cur) }),
        button(sending ? (sending.percent < 100 ? `Sending… ${sending.percent} %` : 'Starting…') : p ? `Start on ${p.name}` : 'Start', { kind: 'primary', icon: 'play', disabled: busy || !p || !p.can_start || working, onclick: start })));
    }
    put(box, parts);
  }
  const foot = (...b) => h('div', { class: 'print-foot' }, said ? h('p', { class: 'cad-warn grow' }, said) : h('span', { class: 'grow' }), b);

  async function go() {
    busy = true; said = ''; draw();
    try { cur = await api.post('/api/v1/slices', { project, printer: pid, options: { quality: opts.quality, infill: opts.infill, supports: opts.supports, brim: opts.brim, copies: opts.copies, plate: opts.plate }, slots: slots.some((s) => s !== null) ? slots : null }); } catch (e) { said = e.message; }
    busy = false; draw();
  }

  async function start() {
    busy = true; said = ''; draw();
    try {
      const mapping = slots.some((s) => s !== null) ? slots : null;
      const r = await api.post(`/api/v1/printers/${pid}/print`, { slice: cur.id, mapping, options: { leveling: opts.leveling !== false, timelapse: !!opts.timelapse } });
      toast(r.note ? `${printer().name}: ${r.note}` : `${printer().name} is starting “${cur.title}”`);
      close();
      return;
    } catch (e) { said = e.message; }
    busy = false; draw();
  }

  draw();
  const best = all.printers.filter((p) => single(p) && (!slice || !slice.model || slice.model === p.model_code));
  const first = best.find((p) => p.id === (slice || {}).printer) || best.find((p) => p.can_start && !['printing', 'paused', 'preparing'].includes(p.status.state)) || best.find((p) => p.online) || best[0];
  if (first) await pick(first.id);
}
