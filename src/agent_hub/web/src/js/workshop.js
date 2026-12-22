// 0.26: the Workshop: your models (the CAD page), your 3D printers and what was sliced, under one roof.
import { api } from './api.js';
import { h, icon, button, toast, put, confirmDialog, timeAgo, statusMark } from './ui.js';
import { PrintersPane } from './printers.js';
import { ModelPane } from './modelpane.js';
import { printDialog, sliceFacts, slicePicture, downloadSlice, swatch } from './slicing.js';
import { pickFiles } from './latex.js';
import { CLIENT } from './desk.js';
import { bridge, call } from './bridge.js';

// 0.26: the app window slices for the server it is connected to, when its computer has a slicer
let agent = null;
export async function startSliceAgent(now = false) {
  const b = bridge();
  if (!b || typeof b.slicerHere !== 'function' || !b.sliced) return;
  const beat = async () => {
    try {
      const me = await api.get('/api/v1/me');
      if (me.kind === 'local') return;                      // the engine of this computer finds the slicer itself
      agent.id = me.id;
      await api.post('/api/v1/slicer/helper', { slicer: JSON.parse(await call('slicerHere')).name || '', name: 'the desktop app' });
    } catch {}
  };
  if (agent) { if (now) beat(); return; }
  agent = { id: '' };
  b.sliced.connect((sid, data, error) => { api.post(`/api/v1/slices/${sid}/result`, { data, error }).catch((e) => toast('The sliced file could not be sent: ' + e.message, 'error')); });
  api.addEventListener('event', async (ev) => {
    const e = ev.detail;
    if (e.type !== 'slice.ask' || !agent.id || e.device !== agent.id) return;
    try { await call('sliceHere', e.slice, JSON.stringify(await api.get(`/api/v1/slices/${e.slice}/job`))); } catch (err) { api.post(`/api/v1/slices/${e.slice}/result`, { data: '', error: err.message }).catch(() => {}); }
  });
  beat();
  setInterval(beat, 60000);
}

export function workshopTabs(on) {
  return h('nav', { class: 'workshop-tabs', 'aria-label': 'Workshop' }, [['models', 'Models', 'cube', '#/cad'], ['printers', 'Printers', 'printer3d', '#/workshop/printers'], ['files', 'Print files', 'layers', '#/workshop/files']].map(([k, l, ic, to]) =>
    h('a', { href: to, class: k === on ? 'on' : '', 'aria-current': k === on ? 'page' : null }, icon(ic), h('span', {}, l))));
}

/** A shape model over the whole page (exact parts have the CAD editor). */
export async function modelPage(container, project, state, hooks) {
  const host = h('div', { class: 'desk-pane solo' });
  const title = h('h1', {}, project);
  put(container, h('div', { class: 'doc-page' }, h('div', { class: 'topbar' }, hooks.menuButton(), button('All models', { icon: 'arrow-left', iconOnly: true, kind: 'ghost back-btn', onclick: () => { location.hash = '#/cad'; } }), h('div', { class: 'titles' }, title),
    h('div', { class: 'row' }, button('Work on it with Mona', { icon: 'ai', kind: 'primary', onclick: () => hooks.deskChat('model', pane.ref, pane.ref) }))), host));
  const pane = new ModelPane(project, { state, client: CLIENT, host, chatId: () => '', ask: (text, send) => hooks.deskChat('model', pane.ref, pane.ref, text, send), open: () => {}, close: () => { location.hash = '#/cad'; },
    retitle: (t) => { title.textContent = t; history.replaceState(null, '', '#/cad/' + encodeURIComponent(t)); } });
  await pane.mount(host);
  return pane;
}

export class WorkshopView {
  constructor(state, hooks) { this.state = state; this.hooks = hooks; }

  async mount(container, page) {
    this.away();
    if (page !== 'printers' && page !== 'files') { location.replace('#/cad'); return; }
    this.page = page;
    this.body = h('div', { class: 'workshop-body' });
    this.actions = h('div', { class: 'row doc-actions' });
    put(container, h('div', { class: 'doc-page workshop' }, h('div', { class: 'topbar' }, this.hooks.menuButton(), h('div', { class: 'titles' }, h('h1', {}, 'Workshop')), this.actions), h('div', { class: 'poster-scroll' }, h('div', { class: 'poster-home' }, workshopTabs(page), this.body))));
    if (page === 'printers') await this.printers(); else await this.files();
  }

  away() { if (this.pane) { this.pane.destroy(); this.pane = null; } this.page = ''; }
  goHome() { location.hash = '#/cad'; }

  // ---- printers, and the slicer below them
  async printers() {
    this.pane = new PrintersPane();
    put(this.actions, button('Connect a printer', { icon: 'plus', kind: 'primary', onclick: (e) => this.pane.connectMenu(e.currentTarget) }));
    const host = h('div', {}), slicer = h('section', { class: 'slicer-box' });
    put(this.body, host, slicer);
    this.pane.onload = (d) => this.slicer(slicer, d.slicer);
    try { await this.pane.mount(host); } catch (e) { put(host, h('p', { class: 'cad-warn' }, e.message)); }
  }

  slicer(box, s) {
    clearTimeout(this.slicerTimer);
    const again = () => { this.slicerTimer = setTimeout(async () => { if (box.isConnected && this.pane) { const r = await api.get('/api/v1/printers').catch(() => null); if (r) this.slicer(box, r.slicer); } }, 1200); };
    const ins = s.installing;
    const run = (file = '') => api.post('/api/v1/slicer/install', { file }).then((r) => this.slicer(box, { ...s, installing: r }), (e) => toast(e.message, 'error'));
    if (ins && ins.state === 'running') {
      put(box, h('h2', {}, 'Slicer'), h('p', { role: 'status' }, `${ins.step || 'Downloading'}… ${ins.percent || 0} %`), h('div', { class: 'update-track' }, h('div', { class: 'update-fill', style: { width: (ins.percent || 2) + '%' } })));
      again(); return;
    }
    if (s.ready) {
      put(box, h('h2', {}, 'Slicer'), h('p', {}, icon('check'), ` The slicer is ready${s.where && s.where !== 'here' ? ` (in ${s.where})` : ''}.`),
        s.missing.length ? h('div', { class: 'print-note bad' }, icon('warning'), h('div', {}, 'It needs a few system libraries on that computer. In a terminal there: ', h('code', {}, `sudo apt install ${s.packages.join(' ') || s.missing.join(' ')}`), ' — with Docker, take the new docker-compose.yml and build again.')) : null);
      return;
    }
    put(box, h('h2', {}, 'Slicer'), h('p', {}, 'To turn models into prints, Mona uses a free, open source slicer with the settings made for each printer. It runs on the computer where Mona runs.'),
      ins && ins.state === 'failed' ? h('div', { class: 'print-note bad', role: 'alert' }, icon('warning'), h('div', {}, h('strong', {}, 'The slicer was not installed. '), ins.error)) : s.cannot ? h('div', { class: 'print-note bad' }, icon('warning'), h('div', {}, 'It cannot be installed here yet: ' + s.cannot + '.')) : null,
      h('div', { class: 'row' }, button(ins && ins.state === 'failed' ? 'Try again' : 'Install the slicer', { kind: 'primary', icon: 'download', disabled: !!s.cannot, onclick: () => run() }), (s.appimages || []).map((f) => button('Use the one already downloaded', { icon: 'file-archive', title: f, onclick: () => run(f) }))),
      h('p', { class: 'muted small-text' }, 'About 140 MB from the project’s own releases. Have your own already? Give its place in Settings › General › 3D printing.'));
    this.inApp(box);
  }

  // the app window of a computer that is connected to a server: it can slice for the server
  async inApp(box) {
    const b = bridge();
    if (!b || typeof b.slicerHere !== 'function' || !this.state.device || this.state.device.kind === 'local') return;
    let st = {};
    try { st = JSON.parse(await call('slicerHere')); } catch { return; }
    if (!box.isConnected) return;
    const row = h('div', { class: 'print-note' }, icon('laptop'));
    const busy = st.installing && st.installing.state === 'running';
    row.append(h('div', { class: 'grow' }, busy ? `Installing on this computer… ${st.installing.percent || 0} %` : st.name ? 'The slicer on this computer is used while this window is open.' : 'Mona runs on a server. The slicer can also live on this computer: this window then slices for it.',
      st.installing && st.installing.state === 'failed' ? h('p', { class: 'cad-warn' }, st.installing.error) : null));
    if (!st.name && !busy && st.can_install) row.append(button('Install on this computer', { kind: 'small', onclick: async () => { await call('installSlicerHere'); this.slicer(box, (await api.get('/api/v1/printers')).slicer); } }));
    box.append(row);
    if (busy) setTimeout(() => { row.remove(); this.inApp(box); }, 1200);
    else if (st.name) startSliceAgent(true);
  }

  // ---- what was sliced
  async files() {
    put(this.actions, button('Add a sliced file', { icon: 'upload', kind: 'ghost', title: 'A .gcode.3mf from your slicer', onclick: async () => {
      for (const f of await pickFiles('.3mf', true)) { try { await api.request('POST', '/api/v1/slices/file?' + new URLSearchParams({ name: f.name }), f); } catch (e) { toast(`${f.name}: ${e.message}`, 'error'); } }
      this.fill();
    } }));
    this.list = h('div', { class: 'slice-list' });
    put(this.body, this.list);
    await this.fill();
  }

  async fill() {
    if (this.page !== 'files') return;
    let r;
    try { r = await api.get('/api/v1/slices'); } catch (e) { put(this.list, h('p', { class: 'cad-warn' }, e.message)); return; }
    put(this.list, r.slices.length ? r.slices.map((s) => this.row(s)) : h('div', { class: 'desk-empty' }, icon('layers'), h('h2', {}, 'Nothing sliced yet'), h('p', {}, 'Open a model and choose Print…, ask Mona to slice it, or add a sliced file from your slicer.')));
  }

  row(s) {
    const waiting = ['running', 'waiting'].includes(s.state);
    return h('article', { class: 'slice-row' }, slicePicture(s), h('div', { class: 'grow' }, h('strong', {}, s.title),
      h('div', { class: 'muted small-text' }, waiting ? [statusMark('running'), ' Slicing…'] : s.state === 'failed' ? h('span', { class: 'cad-warn' }, s.error) : sliceFacts(s)),
      h('div', { class: 'muted small-text' }, h('span', { class: 'swatches' }, (s.filaments || []).map((f) => swatch(f.color, f.type))), ' ', timeAgo(s.created), s.printed ? ` · printed on ${s.printed.name} ${timeAgo(s.printed.at)}` : '')),
    s.state === 'done' ? button('Print…', { icon: 'play', kind: 'small primary', onclick: () => printDialog({ slice: s }) }) : null,
    s.state === 'done' ? button('Download', { icon: 'download', iconOnly: true, kind: 'ghost small', onclick: () => downloadSlice(s) }) : null,
    button('Delete', { icon: 'trash', iconOnly: true, kind: 'ghost small', onclick: async () => { if (await confirmDialog('Delete this print file?', `${s.title}: the model itself stays.`, 'Delete', 'danger')) { await api.del('/api/v1/slices/' + s.id).catch((e) => toast(e.message, 'error')); this.fill(); } } }));
  }

  onEvent(e) {
    if (this.pane) this.pane.onEvent(e);
    if (this.page === 'files' && e.type === 'slice.changed' && this.list && this.list.isConnected) { clearTimeout(this.timer); this.timer = setTimeout(() => this.fill(), 300); }
  }
}
