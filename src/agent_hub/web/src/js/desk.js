// 0.26: the desk beside a chat: tabs with 3D models, live apps, boards and printers on the right, terminals below the
// chat. Mona opens tabs when she makes something; you open them with +. They are the same on every device.
import { api } from './api.js';
import { h, icon, button, clear, toast, menu, dialog, put } from './ui.js';
import { ModelPane } from './modelpane.js';
import { AppPane } from './apppane.js';
import { BoardPane } from './boardpane.js';
import { TerminalPane } from './terminalpane.js';
import { PrintersPane } from './printers.js';
import { AstroPane, importPictures } from './astro.js';
import { TelescopePane } from './telescope.js';
import { pickFiles } from './latex.js';
import { ImagePane } from './imageedit.js';

export const CLIENT = Math.random().toString(36).slice(2, 12);
export const MODEL_FILES = /\.(stl|step|stp|3mf|obj|scad)$/i;
const SIZES = 'mona-desk-sizes';
const PANES = { model: ModelPane, app: AppPane, board: BoardPane, terminal: TerminalPane, printers: PrintersPane, astro: AstroPane, telescope: TelescopePane, image: ImagePane };   // 0.29: astro · 0.32: image
const ICONS = { model: 'cube', app: 'app-window', board: 'board', terminal: 'prompt', printers: 'printer3d', astro: 'saturn', telescope: 'telescope', image: 'image' };
const load = () => { try { return JSON.parse(localStorage.getItem(SIZES) || '{}') || {}; } catch { return {}; } };
const store = (v) => { try { localStorage.setItem(SIZES, JSON.stringify(v)); } catch {} };
const narrow = () => window.matchMedia('(max-width: 900px), (max-height: 500px) and (orientation: landscape) and (max-width: 1000px)').matches;
const uid = () => Math.random().toString(36).slice(2, 10);

export class Desk {
  // chat: the ChatView (ask(text, send), chatId, ensureChat()); side and below: the two places
  constructor(state, chat, side, below, hooks = {}) {
    Object.assign(this, { state, chat, side, below, hooks });
    this.panes = new Map();
    this.data = { tabs: [], active: '', open: false };
    this.sizes = Object.assign({ side: 0.48, below: 260 }, load());
    this.mq = window.matchMedia('(max-width: 900px)');
    this.onSize = () => this.render();
    this.mq.addEventListener('change', this.onSize);
  }

  destroy() { this.mq.removeEventListener('change', this.onSize); for (const p of this.panes.values()) p.destroy(); this.panes.clear(); clear(this.side); clear(this.below); }

  set(data) {
    this.data = { tabs: [], active: '', open: false, ...(data || {}) };
    for (const [id, p] of [...this.panes]) if (!this.data.tabs.some((t) => t.id === id)) { p.destroy(); p.host.remove(); this.panes.delete(id); }
    this.render();
  }

  async save() {
    const id = await this.chat.ensureChat();
    try { await api.request('PUT', `/api/v1/chats/${id}/desk`, { ...this.data, client: CLIENT }); } catch (e) { toast(e.message, 'error'); }
    if (this.hooks.changed) this.hooks.changed();
  }

  onEvent(e) {
    if (e.type === 'desk.changed' && e.chat === this.chat.chatId && e.client !== CLIENT) { this.set(e.desk); if (this.hooks.changed) this.hooks.changed(); return; }
    for (const p of this.panes.values()) if (p.onEvent) p.onEvent(e);
  }

  // where a tab lives: terminals below the chat (on a phone everything is in one place)
  place(t) { return t.kind === 'terminal' && !narrow() && this.sizes.terminal !== 'side' ? 'below' : 'side'; }
  tabs(place) { return this.data.tabs.filter((t) => this.place(t) === place); }

  open(kind, ref, title) {
    let t = this.data.tabs.find((x) => x.kind === kind && x.ref === ref);
    if (!t) { t = { id: uid(), kind, ref, title }; this.data.tabs.push(t); }
    this.front(t);
    this.render();
    this.save();
    return t;
  }

  front(t) { if (this.place(t) === 'below') this.belowActive = t.id; else this.data.active = t.id; this.data.open = true; }

  // 0.27.2: up to three terminals side by side below the chat (one on a phone); the one you click is in front
  columns(n) { this.sizes.split = Math.max(1, Math.min(3, n)); store(this.sizes); this.render(); }
  shownBelow(tabs, active) {
    const n = Math.min(narrow() ? 1 : (this.sizes.split || 1), tabs.length);
    let list = (this.shownIds || []).filter((id) => tabs.some((t) => t.id === id));
    if (!list.includes(active)) {
      const slot = list.indexOf(this.lastBelow);
      if (slot >= 0 && list.length >= n) list[slot] = active; else list.push(active);
    }
    for (const t of tabs) if (list.length < n && !list.includes(t.id)) list.push(t.id);
    while (list.length > n) list.splice(list.findIndex((id) => id !== active), 1);
    list.sort((a, b) => tabs.findIndex((t) => t.id === a) - tabs.findIndex((t) => t.id === b));     // in the order of the tabs
    this.shownIds = list;
    this.lastBelow = active;
    return list;
  }

  close(t) {
    this.data.tabs = this.data.tabs.filter((x) => x !== t);
    const p = this.panes.get(t.id);
    if (p) { if (p.closed) p.closed(); p.destroy(); p.host.remove(); this.panes.delete(t.id); }
    if (this.data.active === t.id) this.data.active = (this.tabs('side').slice(-1)[0] || {}).id || '';
    if (!this.data.tabs.length) this.data.open = false;
    this.render();
    this.save();
  }

  toggle(force) {
    this.data.open = force === undefined ? !this.data.open : force;
    if (this.data.open && !this.data.tabs.length) { this.data.open = false; return false; }
    this.render();
    this.save();
    return this.data.open;
  }

  pane(t) {
    let p = this.panes.get(t.id);
    if (!p) {
      const Pane = PANES[t.kind];
      const host = h('div', { class: 'desk-pane', role: 'tabpanel' });
      p = new Pane(t.ref, {
        host, state: this.state, client: CLIENT, chatId: () => this.chat.chatId,
        ask: (text, send = false, files = []) => { if (narrow()) this.toggle(false); this.chat.askFrom(text, send, files); },
        open: (kind, ref, title) => this.open(kind, ref, title), close: () => this.close(t),
        retitle: (title, ref) => { t.title = title; if (ref) t.ref = ref; this.renderTabs(); this.save(); },
        recolor: () => this.renderTabs(),
      });
      p.host = host;
      this.panes.set(t.id, p);
      Promise.resolve(p.mount(host)).catch((e) => put(host, h('div', { class: 'desk-empty' }, icon('warning'), h('p', {}, e.message), button('Close this tab', { kind: 'small', onclick: () => this.close(t) }))));
    }
    return p;
  }

  render() {
    const d = this.data;
    const side = this.tabs('side'), below = this.tabs('below');
    if (side.length && !side.some((t) => t.id === d.active)) d.active = side[side.length - 1].id;
    if (below.length && !below.some((t) => t.id === this.belowActive)) this.belowActive = below[below.length - 1].id;
    for (const [where, el, tabs, active] of [['side', this.side, side, d.active], ['below', this.below, below, this.belowActive]]) {
      const show = d.open && tabs.length > 0;
      el.hidden = !show;
      if (!show) { for (const t of tabs) { const p = this.panes.get(t.id); if (p && p.hide) p.hide(); } continue; }
      if (!el.firstChild) {
        const strip = h('div', { class: 'desk-tabs', role: 'tablist' }), stage = h('div', { class: 'desk-stage' });
        el.append(this.grip(where), h('div', { class: 'desk-box' }, strip, stage));
        el._strip = strip; el._stage = stage;
      }
      const shown = where === 'below' ? this.shownBelow(tabs, active) : [active];
      el._stage.classList.toggle('split', shown.length > 1);
      el._stage.style.setProperty('--cols', String(shown.length));
      for (const id of shown) {
        const t = tabs.find((x) => x.id === id);
        const p = this.pane(t);
        el._stage.append(p.host);                                   // in the order they are shown
        p.host.classList.toggle('focused', shown.length > 1 && id === active);
        if (!p.host._focus) { p.host._focus = true; p.host.addEventListener('pointerdown', () => { if (this.belowActive !== t.id && this.place(t) === 'below') { this.belowActive = t.id; this.lastBelow = t.id; this.renderTabs(); for (const q of this.panes.values()) q.host.classList.toggle('focused', q === p && (this.shownIds || []).length > 1); } }); }
        const was = p.host.hidden;
        p.host.hidden = false;
        if (p.show) requestAnimationFrame(() => p.show(was));
      }
      for (const x of tabs) { const q = this.panes.get(x.id); if (q && !shown.includes(x.id)) { q.host.hidden = true; if (q.hide) q.hide(); } }
    }
    this.side.style.setProperty('--desk-side', Math.round(this.sizes.side * 100) + '%');
    this.below.style.setProperty('--desk-below', this.sizes.below + 'px');
    this.side.classList.toggle('full', !!this.full && !this.side.hidden);
    this.renderTabs();
  }

  renderTabs() {
    for (const [where, el, active] of [['side', this.side, this.data.active], ['below', this.below, this.belowActive]]) {
      if (!el._strip) continue;
      const tabs = this.tabs(where);
      put(el._strip,
        narrow() ? button('Back to the chat', { icon: 'chat', iconOnly: true, kind: 'ghost small', onclick: () => this.toggle(false) }) : null,
        tabs.map((t) => { const p = this.panes.get(t.id); const color = p && p.hostColor; const seen = where === 'below' && (this.shownIds || []).includes(t.id);
          return h('div', { class: 'desk-tab' + (t.id === active ? ' on' : '') + (seen ? ' shown' : '') + (color ? ' remote' : ''), role: 'tab', 'aria-selected': String(t.id === active), title: t.title || t.ref, style: color ? { '--term-host': color } : {} },
          h('button', { type: 'button', class: 'desk-tab-name', onclick: () => { this.front(t); this.render(); this.save(); } }, icon(ICONS[t.kind]), h('span', {}, t.title || t.ref)),
          button('Close ' + (t.title || 'the tab'), { icon: 'close', iconOnly: true, kind: 'ghost desk-x', onclick: () => this.close(t) })); }),
        where === 'below' || tabs.some((t) => t.kind === 'terminal') ? button('New terminal', { icon: 'prompt', iconOnly: true, kind: 'ghost small desk-new-term', onclick: () => this.terminal() }) : null,
        button('Open something beside the chat', { icon: 'plus', iconOnly: true, kind: 'ghost small desk-plus', onclick: (e) => this.addMenu(e.currentTarget) }),
        where === 'below' && !narrow() && tabs.length > 1 ? button('Side by side', { icon: 'layout-columns', iconOnly: true, kind: 'ghost small desk-split', onclick: (e) => menu(e.currentTarget, [1, 2, 3].filter((n) => n <= tabs.length).map((n) => ({
          label: n === 1 ? 'One terminal at a time' : `${n} side by side`, icon: (this.sizes.split || 1) === n ? 'check' : 'layout-columns', onclick: () => this.columns(n) }))) }) : null,
        h('span', { class: 'spacer' }),
        where === 'side' && !narrow() ? button(this.full ? 'Show the chat again' : 'Use the whole width', { icon: this.full ? 'layout-columns' : 'layout-single', iconOnly: true, kind: 'ghost small', onclick: () => { this.full = !this.full; this.render(); } }) : null,
        where === 'below' ? button('Move the terminals to the right', { icon: 'desk-panel', iconOnly: true, kind: 'ghost small', onclick: () => this.moveTerminals('side') }) : null,
        button('Hide', { icon: where === 'below' ? 'chevron-down' : 'chevron-right', iconOnly: true, kind: 'ghost small', onclick: () => { this.full = false; this.toggle(false); } }));
    }
  }

  moveTerminals(where) { this.sizes.terminal = where; store(this.sizes); const t = this.data.tabs.find((x) => x.kind === 'terminal'); if (t) this.front(t); this.render(); }

  grip(where) {
    const g = h('div', { class: 'desk-grip ' + where, role: 'separator', 'aria-label': 'Resize', tabindex: '0' });
    const set = (e) => {
      if (where === 'side') { const r = this.side.parentElement.getBoundingClientRect(); this.sizes.side = Math.max(0.24, Math.min(0.76, (r.right - e.clientX) / r.width)); this.side.style.setProperty('--desk-side', (this.sizes.side * 100).toFixed(1) + '%'); }
      else { const r = this.below.parentElement.getBoundingClientRect(); this.sizes.below = Math.round(Math.max(120, Math.min(r.height * 0.75, r.bottom - e.clientY))); this.below.style.setProperty('--desk-below', this.sizes.below + 'px'); }
    };
    g.addEventListener('pointerdown', (e) => {
      e.preventDefault(); g.setPointerCapture(e.pointerId); document.documentElement.classList.add('desk-resizing');
      const move = (ev) => set(ev);
      const up = () => { g.removeEventListener('pointermove', move); document.documentElement.classList.remove('desk-resizing'); store(this.sizes); for (const p of this.panes.values()) if (p.show && !p.host.hidden) p.show(false); };
      g.addEventListener('pointermove', move); g.addEventListener('pointerup', up, { once: true }); g.addEventListener('pointercancel', up, { once: true });
    });
    g.addEventListener('keydown', (e) => { const k = { ArrowLeft: 0.03, ArrowRight: -0.03, ArrowUp: 30, ArrowDown: -30 }[e.key]; if (!k) return; if (where === 'side' && Math.abs(k) < 1) this.sizes.side = Math.max(0.24, Math.min(0.76, this.sizes.side + k)); else if (where === 'below' && Math.abs(k) > 1) this.sizes.below = Math.max(120, this.sizes.below + k); store(this.sizes); this.render(); });
    return g;
  }

  // ------------------------------------------------------------ opening things
  addMenu(anchor) {
    menu(anchor, [
      { label: '3D model…', icon: 'cube', onclick: () => this.pickModel() },
      { label: 'Import a 3D file (STL, STEP, 3MF)…', icon: 'import', onclick: () => this.addModelFile() },
      { label: 'Board', icon: 'board', onclick: () => this.pickBoard() },
      { label: 'Terminal', icon: 'prompt', onclick: () => this.terminal() },
      { label: 'Live app…', icon: 'app-window', onclick: () => this.pickApp() },
      { label: '3D printers', icon: 'printer3d', onclick: () => this.open('printers', '', '3D printers') },
      { label: 'Sky picture…', icon: 'saturn', onclick: () => this.pickPicture() },
      { label: 'Telescope', icon: 'telescope', onclick: () => this.open('telescope', '', 'Telescope') },
      { label: 'Picture to edit…', icon: 'brush', onclick: () => this.pickImage() },
      { label: 'New drawing', icon: 'marker', onclick: () => this.newImage() },
      this.data.tabs.some((t) => t.kind === 'terminal') && this.sizes.terminal === 'side' && !narrow() ? { label: 'Move the terminals below the chat', icon: 'dock', onclick: () => this.moveTerminals('below') } : null,
    ]);
  }

  // 0.32: a picture in the picture editor beside the chat (Mona edits it with you)
  async pickImage() {
    const [f] = await pickFiles('image/*,.svg,.tif,.tiff');
    if (!f) return;
    try {
      const doc = await api.request('POST', `/api/v1/images/upload?name=${encodeURIComponent(f.name)}`, f);
      this.open('image', doc.id, doc.title || f.name);
    } catch (e) { toast(e.message, 'error'); }
  }

  async newImage() {
    try { const doc = await api.post('/api/v1/images/new', { width: 1600, height: 1000, title: 'Drawing' }); this.open('image', doc.id, 'Drawing'); } catch (e) { toast(e.message, 'error'); }
  }

  async terminal() {
    try {
      const id = await this.chat.ensureChat();
      const t = await api.post('/api/v1/terminals', { chat: id, cols: 100, rows: 24 });
      this.open('terminal', t.id, t.shell || 'Terminal');
    } catch (e) { toast(e.message, 'error'); }
  }

  async importModels(files) {
    for (const f of files || []) {
      try {
        const r = await api.request('POST', '/api/v1/cad/import?' + new URLSearchParams({ name: f.name, as: 'script' }), f);
        this.open('model', r.project, r.project);
      } catch (e) { toast(`${f.name}: ${e.message}`, 'error'); }
    }
  }

  // a list to choose from, with a way to make a new one
  async choose(title, items, make, empty) {
    let picked = null;
    const list = h('div', { class: 'desk-choose' }, items.length ? items.map((x) => h('button', { type: 'button', class: 'desk-choice', onclick: (e) => { picked = x; e.currentTarget.closest('.overlay').querySelector('.dialog-head .btn').click(); } }, icon(x.icon), h('span', {}, x.title), h('small', { class: 'muted' }, x.note || ''))) : h('p', { class: 'muted' }, empty));
    const r = await dialog(title, list, [{ label: 'Cancel' }, make ? { label: make, kind: 'primary', icon: 'plus', value: () => 'new' } : null].filter(Boolean));
    return picked || (r === 'new' ? 'new' : null);
  }

  async addModelFile() { this.importModels(await pickFiles('.stl,.step,.stp,.3mf,.obj,.scad', true)); }

  // what is still being typed, drawn or moved is saved now (before a message goes to Mona)
  async flush() { await Promise.all([...this.panes.values()].map((p) => (p.flush ? p.flush().catch(() => {}) : null))); }

  async pickModel() {
    const r = await api.get('/api/v1/cad').catch(() => ({ projects: [] }));
    const got = await this.choose('3D model', (r.projects || []).map((p) => ({ icon: 'cube', title: p.title, note: p.kind === 'script' ? 'shape model' : 'exact part', ref: p.project })), 'Ask Mona for a new one', 'No model yet.');
    if (got === 'new') this.chat.askFrom('Make a 3D model of ', false);
    else if (got) this.open('model', got.ref, got.title);
  }

  async pickBoard() {
    const r = await api.get('/api/v1/boards').catch(() => ({ boards: [] }));
    let got = (r.boards || []).length ? await this.choose('Board', r.boards.map((b) => ({ icon: 'board', title: b.title, ref: b.board })), 'New board', '') : 'new';
    if (got === 'new') got = { ref: (await api.post('/api/v1/boards', { title: '' })).board };
    if (got) this.open('board', got.ref, got.ref);
  }

  async pickPicture() {
    const r = await api.get('/api/v1/astro').catch(() => ({ pictures: [] }));
    const got = await this.choose('Sky picture', (r.pictures || []).map((p) => ({ icon: 'saturn', title: p.title, note: `${p.width} × ${p.height}`, ref: p.id })), 'Import a picture…', 'No picture yet.');
    if (got === 'new') { const [p] = await importPictures(await pickFiles('.tif,.tiff,.fits,.fit,.fts,.png,.jpg,.jpeg', false)); if (p) this.open('astro', p.id, p.title); }
    else if (got) this.open('astro', got.ref, got.title);
  }

  async pickApp() {
    const r = await api.get('/api/v1/live').catch(() => ({ apps: [] }));
    const got = await this.choose('Live app', (r.apps || []).map((a) => ({ icon: 'app-window', title: a.title, note: a.versions ? `${a.versions} version${a.versions > 1 ? 's' : ''}` : '', ref: a.app })), 'Ask Mona for a new one', 'A game, a simulation, a small tool: tell Mona what you want and it runs here.');
    if (got === 'new') this.chat.askFrom('Make a small app that ', false);
    else if (got) this.open('app', got.ref, got.title);
  }
}

