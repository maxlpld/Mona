// 0.25: the CAD page. Parts are recipes of features (sketch, extrude, revolve, hole, fillet …) kept on the computer
// where Mona runs; each device rebuilds the 3D part from the recipe in a worker (OpenCascade), so the phone, the
// laptop and the PC show the same part, and Mona builds and changes parts by editing the recipe — from what you
// describe or from a photo of a hand sketch. The start screen lists every part with its picture.
import { api } from './api.js';
import { h, icon, button, clear, toast, notice, menu, dialog, confirmDialog, promptDialog, put, popover } from './ui.js';
import { Home, byChanged, byName, imageThumb } from './home.js';
import { ChatView } from './chat.js';
import { saveAs } from './save.js';
import { pickFiles } from './latex.js';
import { FEATURES, OPERATIONS, HOLES, PLANES, featureLabel, newId, emptyModel, frame, evalVars } from './cad/model.js';
import { value, fmt, variables } from './cad/expr.js';
import { reportBuild } from './cad/report.js';
import { workshopTabs, modelPage } from './workshop.js';
import { printDialog } from './slicing.js';

const B = '/api/v1/cad';
const SIZES = 'mona-cad-sizes';
const qs = (o) => '?' + new URLSearchParams(o).toString();
const clone = (o) => JSON.parse(JSON.stringify(o));
const phone = () => window.matchMedia && window.matchMedia('(max-width: 760px), (max-height: 500px) and (orientation: landscape) and (max-width: 1000px)').matches;
// a tablet: fingers and a pencil, and not much width
const touch = () => !!(window.matchMedia && window.matchMedia('(pointer: coarse)').matches);
const tablet = () => touch() && !phone() && window.innerWidth < 1250;
function store(key, v) { try { localStorage.setItem(key, JSON.stringify(v)); } catch {} }
function load(key) { try { return JSON.parse(localStorage.getItem(key) || 'null'); } catch { return null; } }
const isNum = (s) => /^-?\d+(\.\d+)?$/.test(String(s).trim());
const asValue = (s) => (isNum(s) ? +String(s).trim() : String(s).trim());

// the tools above the 3D view: [type, label]
const MAIN_TOOLS = ['sketch', 'extrude', 'revolve', 'hole', 'fillet', 'chamfer', 'shell'];
const MORE_TOOLS = ['box', 'cylinder', 'sphere', 'linear_pattern', 'circular_pattern', 'mirror', 'loft', 'transform', 'boolean'];

export class CadView {
  constructor(state, hooks) {
    this.state = state;
    this.hooks = hooks;
    this.project = '';
    this.sizes = Object.assign({ treeOpen: true, propsOpen: true, chatOpen: false }, tablet() ? { propsOpen: false } : {}, load(SIZES) || {});
    if (phone()) Object.assign(this.sizes, { treeOpen: false, propsOpen: false, chatOpen: false });
    this.files = {};
  }

  // ================================================================== mount, routes
  async mount(container, page) {
    this.container = container;
    this.turn = (this.turn || 0) + 1;
    clearTimeout(this.homeTimer);
    this.leaveEditor();
    const project = decodeURIComponent(page || '');
    if (project) { try { await this.open(project); return; } catch (e) { toast(e.message, 'error'); } }
    await this.home();
  }

  goHome() { if (this.project) location.hash = '#/cad'; }

  onKey(e) {
    if (!this.project) return false;
    if (this.sketcher) return false;                    // the sketch editor has its own keys
    if (e.target.closest && e.target.closest('input, textarea, select, [contenteditable]')) return false;
    const mod = e.ctrlKey || e.metaKey;
    if (mod && e.key.toLowerCase() === 'z') { e.preventDefault(); if (e.shiftKey) this.redo(); else this.undo(); return true; }
    if (mod && e.key.toLowerCase() === 'y') { e.preventDefault(); this.redo(); return true; }
    if (mod && e.key.toLowerCase() === 's') { e.preventDefault(); this.save(true); return true; }
    if (e.key === 'Escape') { if (this.pickMode) { this.endPick(); return true; } if (this.selection.length) { this.selection = []; this.showMarks(); this.renderProps(); return true; } return false; }
    if (e.key === 'Delete' && this.current) { e.preventDefault(); this.deleteFeature(this.current); return true; }
    if (mod || e.altKey) return false;
    const views = { 1: 'front', 2: 'top', 3: 'right', 0: 'iso', 7: 'iso' };
    if (views[e.key] && this.viewer) { this.viewer.view(views[e.key]); return true; }
    if (e.key === 'f' && this.viewer) { this.viewer.fit(); return true; }
    if (e.key === 's' && !e.shiftKey) { this.newSketch(); return true; }
    if (e.key === 'e') { this.addFeature('extrude'); return true; }
    return false;
  }

  // 0.26: another page opens
  away() { clearTimeout(this.homeTimer); if (this.shape) this.leaveEditor(); }

  onEvent(e) {
    if (this.chatView && this.chatHost && this.chatHost.isConnected) this.chatView.onEvent(e);   // 0.32.2: Mona's panel streams live, as in Chats
    if (this.shape) { this.shape.onEvent(e); return; }
    if (e.type !== 'docs.changed' || e.kind !== 'cad') return;
    if (!this.project) {
      if (this.homeEl && this.homeEl.isConnected && this.state.view === 'cad' && !document.querySelector('.overlay')) { clearTimeout(this.homeTimer); this.homeTimer = setTimeout(() => { if (this.onStart()) this.home(); }, 400); }
      return;
    }
    if (e.project !== this.project && !(e.path || '').endsWith('/' + this.project)) return;
    if (e.by === 'agent' || e.by === 'you') this.checkRemote(e.by);
  }

  // ================================================================== start screen
  // 0.26.2: is the start screen (still) what is shown? A part that is being opened must not be covered by it again
  onStart() { return !this.project && !this.shape && this.homeEl && this.homeEl.isConnected && this.state.view === 'cad' && /^#\/cad\/?$/.test(location.hash) && !document.querySelector('.overlay'); }

  async home() {
    this.project = '';
    const turn = this.turn = (this.turn || 0) + 1;
    let ov;
    try { ov = await api.get(B); } catch (e) { ov = { projects: [], root: '', error: e.message }; }
    if (turn !== this.turn) return;                      // something else was opened meanwhile
    const home = new Home({
      title: 'Workshop', sub: 'Models, 3D printers and prints.', before: workshopTabs('models'),
      menuButton: this.hooks.menuButton,
      choices: [
        { title: 'Model with Mona', text: 'Say what you want: it appears beside the chat, with sliders.', icon: 'sparkle', onclick: () => this.hooks.newChat('Make a 3D model of ') },
        { title: 'New part', text: 'Start from a sketch on a plane.', icon: 'cube', onclick: () => this.createDialog() },
        { title: 'From a sketch or photo', text: 'Mona builds the part from your drawing.', icon: 'camera', onclick: () => this.fromPicture() },
        { title: 'Import', text: 'STL, STEP, 3MF, OBJ, or a part saved from Mona.', icon: 'import', onclick: () => this.importFiles() },
      ],
      heading: 'Models', items: ov.projects || [], sortKey: 'mona-cad-sort',
      sorts: [['recent', 'Last changed', byChanged()], ['name', 'Name', byName('title')]],
      search: (p) => p.title + ' ' + p.project,
      empty: { icon: 'cube', title: ov.error || 'No model yet.', text: 'Start a new part, or let Mona build one from a photo of your sketch.' },
      card: (p) => ({
        title: p.title, icon: 'cube', changed: p.modified,
        meta: p.kind === 'script' ? ['shape model', (p.colors || []).length > 1 ? `${p.colors.length} colours` : '', p.errors ? 'to fix' : ''].filter(Boolean).join(' · ') : [`${p.features} feature${p.features === 1 ? '' : 's'}`, p.parts ? `${p.parts} part${p.parts > 1 ? 's' : ''}` : '', p.errors ? `${p.errors} to fix` : ''].filter(Boolean).join(' · '),
        thumb: p.preview ? async (box) => { const r = await api.request('GET', `${B}/file${qs({ project: p.project, file: 'preview.png' })}`, undefined, { raw: true }); await imageThumb(box, URL.createObjectURL(await r.blob())); } : null,
        open: () => { location.hash = '#/cad/' + encodeURIComponent(p.project); },
        menu: (anchor) => menu(anchor, [
          { label: 'Open', icon: 'eye', onclick: () => { location.hash = '#/cad/' + encodeURIComponent(p.project); } },
          { label: 'Open beside a chat', icon: 'desk-panel', onclick: () => this.hooks.deskChat('model', p.project, p.title) },
          { label: 'Print…', icon: 'printer3d', onclick: () => printDialog({ project: p.project, colors: p.colors && p.colors.length ? [...new Set(p.colors)] : [''] }) },
          { label: 'Duplicate', icon: 'copy', onclick: async () => { await api.post(`${B}/copy`, { project: p.project }); this.home(); } },
          { label: 'Rename…', icon: 'rename', onclick: async () => { const t = await promptDialog('Rename', 'Name', p.title); if (t) { await api.post(`${B}/rename`, { project: p.project, title: t }); this.home(); } } },
          { label: 'Download (.zip)…', icon: 'download', onclick: () => this.downloadZip(p.project) },
          '-',
          { label: 'Delete', icon: 'trash', danger: true, onclick: async () => { if (await confirmDialog('Delete this part?', `${p.title} goes to the trash of the CAD folder.`, 'Delete', 'danger')) { try { await api.del(`${B}/project${qs({ project: p.project })}`); } catch (e) { toast(e.message, 'error'); } if (this.onStart()) this.home(); } } },
        ]),
      }),
      footer: h('span', {}, 'Your parts are in ', h('code', {}, ov.root || ''), ' (Settings › General › Default folder).'),
    });
    home.render(this.container);
    this.homeEl = home.el;
    this.homeEl.addEventListener('dragover', (e) => { if ([...(e.dataTransfer.types || [])].includes('Files')) e.preventDefault(); });
    this.homeEl.addEventListener('drop', (e) => { if (!e.dataTransfer.files.length) return; e.preventDefault(); this.importList([...e.dataTransfer.files]); });
  }

  async createDialog() {
    const title = await promptDialog('New part', 'Name', 'Part');
    if (title === null) return;
    const r = await api.post(B, { title: title.trim() || 'Part' });
    location.hash = '#/cad/' + encodeURIComponent(r.project);
  }

  async importFiles() {
    const files = await pickFiles('.step,.stp,.stl,.3mf,.obj,.scad,.json,.zip', true);
    if (files.length) await this.importList(files);
  }

  async importList(files) {
    let last = '';
    for (const f of files) {
      try { last = (await api.request('POST', `${B}/import${qs({ name: f.name })}`, f)).project; }
      catch (e) { toast(`${f.name}: ${e.message}`, 'error'); }
    }
    if (last && files.length === 1) location.hash = '#/cad/' + encodeURIComponent(last);
    else this.home();
  }

  // a photo or a drawing: a new part, the picture kept in sketches/, and Mona asked to build it
  async fromPicture(projectName = '') {
    const files = await pickFiles('image/*,.pdf', false);
    if (!files.length) return;
    const file = files[0];
    const what = await promptDialog('Build from a sketch', 'Anything Mona should know (optional): material, what it holds, sizes not on the drawing…', '');
    if (what === null) return;
    let project = projectName;
    if (!project) project = (await api.post(B, { title: file.name.replace(/\.[^.]+$/, '') || 'Part from sketch' })).project;
    try { await api.request('POST', `${B}/file${qs({ project, file: 'sketches/' + file.name })}`, file); } catch (e) { toast(e.message, 'error'); }
    this.pendingAsk = { files: [file], text: `Build this part from my sketch (also saved as sketches/${file.name}). Put the main dimensions in variables, check the result in build/ and tell me what you had to guess.` + (what.trim() ? `\n\n${what.trim()}` : '') };
    if (projectName) this.askMona();
    else location.hash = '#/cad/' + encodeURIComponent(project);
  }

  async downloadZip(project) {
    try { await saveAs(project + '.zip', 'application/zip', async () => (await api.request('GET', `${B}/zip${qs({ project })}`, undefined, { raw: true })).blob(), { pickFirst: true }); }
    catch (e) { toast(e.message, 'error'); }
  }

  // ================================================================== the editor
  leaveEditor() {
    if (this.shape) { this.shape.destroy(); this.shape = null; }
    clearInterval(this.poll);
    this.poll = 0;
    if (this.sketcher) { this.sketcher.destroy(); this.sketcher = null; }
    if (this.viewer) { this.viewer.destroy(); this.viewer = null; }
    if (this.unwatch) { this.unwatch(); this.unwatch = null; }
    this.project = '';
  }

  async open(project) {
    const turn = this.turn = (this.turn || 0) + 1;
    clearTimeout(this.homeTimer);
    const r = await api.get(`${B}/model${qs({ project })}`);
    if (turn !== this.turn) return;
    this.leaveEditor();
    if (r.kind === 'script') { this.shape = await modelPage(this.container, r.project, this.state, this.hooks); return; }      // 0.26: a shape model
    this.project = r.project;
    this.folder = r.path;
    this.model = r.model;
    this.mtime = r.mtime;
    this.saved = JSON.stringify(this.model);
    this.history = [this.saved];
    this.future = [];
    this.current = '';
    this.selection = [];
    this.result = null;
    this.chatId = '';
    this.chatView = null;
    this.shell();
    const { Viewer } = await import('./cad/viewer.js');
    if (turn !== this.turn) return;                      // left again while it loaded
    this.viewer = new Viewer(this.viewHost, { click: (e) => this.viewClick(e), dblclick: (e) => this.viewDouble(e) });
    this.renderAll();
    this.rebuild(true);
    // other devices and Mona change the model too: look every few seconds while the page is open
    this.poll = setInterval(() => { if (!this.page || !this.page.isConnected) { this.save(); this.leaveEditor(); return; } if (!document.hidden) this.checkRemote(''); }, 2500);
    api.put('/api/v1/docs/open/cad', { path: this.folder }).catch(() => {});
    if (this.pendingAsk) setTimeout(() => this.askMona(), 50);
  }

  shell() {
    this.titleEl = h('h1', { class: 'cad-title', title: 'Rename', onclick: () => this.rename() });
    this.subEl = h('div', { class: 'sub' });
    this.actionsEl = h('div', { class: 'row doc-actions' });
    const back = button('All parts', { icon: 'arrow-left', iconOnly: true, kind: 'ghost back-btn', onclick: () => { this.save(); location.hash = '#/cad'; } });
    const top = h('div', { class: 'topbar' }, this.hooks.menuButton(), back, h('div', { class: 'titles' }, this.titleEl, this.subEl), this.actionsEl);
    this.treeEl = h('aside', { class: 'doc-side cad-tree' });
    this.viewHost = h('div', { class: 'cad-view' });
    this.toolsEl = h('div', { class: 'cad-tools', role: 'toolbar', 'aria-label': 'Features' });
    this.infoEl = h('div', { class: 'cad-info small-text' });
    this.center = h('div', { class: 'code-center cad-center' }, this.toolsEl, this.viewHost, this.infoEl);
    this.propsEl = h('aside', { class: 'doc-pdf cad-props' });
    this.chatHost = h('div', { class: 'code-chat-body' });
    this.chatPane = h('aside', { class: 'code-chat doc-chat' }, h('div', { class: 'code-chat-head' }, h('strong', {}, 'Mona'),
      h('span', { class: 'muted small-text grow' }, 'builds and changes this part'),
      button('Build from a sketch or photo', { icon: 'camera', iconOnly: true, kind: 'ghost small', onclick: () => this.fromPicture(this.project) }),
      button('Open in Chats', { icon: 'chat', iconOnly: true, kind: 'ghost small', onclick: () => this.chatId && (location.hash = '#/chat/' + this.chatId) }),
      button('Hide', { icon: 'close', iconOnly: true, kind: 'ghost small', onclick: () => this.toggle('chatOpen') })), this.chatHost);
    this.mainEl = h('div', { class: 'doc-main cad-main' }, this.treeEl, this.center, this.propsEl, this.chatPane);
    this.page = h('div', { class: 'doc-page cad-page' }, top, this.mainEl);
    put(this.container, this.page);
    this.applySizes();
    if (this.sizes.chatOpen) this.startChat();
  }

  applySizes() {
    this.mainEl.classList.toggle('no-side', !this.sizes.treeOpen);
    this.mainEl.classList.toggle('no-pdf', !this.sizes.propsOpen);
    this.mainEl.classList.toggle('no-chat', !this.sizes.chatOpen);
  }

  toggle(key, force) {
    this.sizes[key] = force === undefined ? !this.sizes[key] : force;
    if (phone() && this.sizes[key]) for (const k of ['treeOpen', 'propsOpen', 'chatOpen']) if (k !== key) this.sizes[k] = false;
    store(SIZES, this.sizes);
    this.applySizes();
    this.renderTop();
    if (key === 'chatOpen' && this.sizes.chatOpen) this.startChat();
  }

  renderAll() { this.renderTop(); this.renderTools(); this.renderTree(); this.renderProps(); this.renderInfo(); }

  renderTop() {
    if (!this.model) return;
    this.titleEl.textContent = (this.model.title || this.project) + (this.dirty ? ' •' : '');
    const errors = this.result ? this.result.features.filter((f) => !f.ok).length : 0;
    put(this.subEl, h('span', { class: 'muted small-text' },
      this.building ? 'Building…' : this.result ? `${this.model.features.length} feature${this.model.features.length === 1 ? '' : 's'} · ${this.result.bodies.length} part${this.result.bodies.length === 1 ? '' : 's'}` : 'Loading the geometry kernel…'),
    errors ? h('button', { type: 'button', class: 'cad-err-chip', onclick: () => this.select(this.result.features.find((f) => !f.ok).id) }, icon('warning'), `${errors} to fix`) : null);
    put(this.actionsEl,
      button('File', { icon: 'menu', kind: 'tool', onclick: (e) => this.fileMenu(e.currentTarget) }),
      button('Features', { icon: 'sidebar', iconOnly: true, kind: this.sizes.treeOpen ? 'ghost active' : 'ghost', onclick: () => this.toggle('treeOpen') }),
      button('Undo (Ctrl+Z)', { icon: 'undo', iconOnly: true, kind: 'ghost', onclick: () => this.undo() }),
      button('Redo (Ctrl+Y)', { icon: 'redo', iconOnly: true, kind: 'ghost', onclick: () => this.redo() }),
      button('Views', { icon: 'view-iso', iconOnly: true, kind: 'ghost', onclick: (e) => this.viewMenu(e.currentTarget) }),
      button('Measure', { icon: 'measure', iconOnly: true, kind: this.pickMode === 'measure' ? 'ghost active' : 'ghost', onclick: () => this.measureMode() }),
      button(this.sizes.chatOpen ? 'Hide Mona' : 'Mona', { icon: 'ai', kind: this.sizes.chatOpen ? 'ghost active' : 'ghost', onclick: () => this.toggle('chatOpen') }),
      h('span', { class: 'sep' }),
      button('Print…', { icon: 'printer3d', kind: 'ghost', onclick: async () => { if (!this.result || !this.result.bodies.length) { toast('There is no part to print yet'); return; } await this.save(true); printDialog({ project: this.project }); } }),
      button('Export', { icon: 'export', kind: 'primary', onclick: (e) => this.exportMenu(e.currentTarget) }),
      button('Properties', { icon: 'layout-columns', iconOnly: true, kind: this.sizes.propsOpen ? 'ghost active' : 'ghost', onclick: () => this.toggle('propsOpen') }));
  }

  renderTools() {
    const b = (type) => button(FEATURES[type][0], { icon: FEATURES[type][1], kind: 'ghost small cad-tool', title: FEATURES[type][0] + ' — ' + FEATURES[type][2], onclick: () => (type === 'sketch' ? this.newSketch() : this.addFeature(type)) });
    put(this.toolsEl, MAIN_TOOLS.map(b),
      button('More', { icon: 'more', kind: 'ghost small cad-tool', onclick: (e) => menu(e.currentTarget, MORE_TOOLS.map((t) => ({ label: FEATURES[t][0], icon: FEATURES[t][1], onclick: () => this.addFeature(t) }))) }));
  }

  renderInfo() {
    if (this.measure && this.measure.result) { put(this.infoEl, this.measure.result); return; }
    if (this.pickMode) { put(this.infoEl, h('span', {}, this.pickHint || 'Tap the part'), button('Done', { kind: 'small', onclick: () => this.endPick() })); return; }
    put(this.infoEl, h('span', { class: 'muted' }, phone() || touch() ? 'One finger or the pencil turns, two fingers move and zoom.' : 'Left drag turns, right drag or Shift moves, the wheel zooms. Keys 1 2 3 0: front, top, right, iso.'));
  }

  fileMenu(anchor) {
    menu(anchor, [
      { label: 'New part…', icon: 'plus', onclick: () => this.createDialog() },
      { label: 'All parts', icon: 'folder-open', onclick: () => { this.save(); location.hash = '#/cad'; } },
      { label: 'Import a STEP or STL into this part…', icon: 'import', onclick: () => this.importInto() },
      { label: 'Build from a sketch or photo (Mona)…', icon: 'camera', onclick: () => this.fromPicture(this.project) },
      '-',
      { label: 'Export STEP…', icon: 'export', onclick: () => this.exportAs('step') },
      { label: 'Export STL (3D printing)…', icon: 'export', onclick: () => this.exportAs('stl') },
      { label: 'Export OBJ…', icon: 'export', onclick: () => this.exportAs('obj') },
      { label: 'Download the project (.zip)…', icon: 'download', onclick: () => { this.save(true); this.downloadZip(this.project); } },
      '-',
      { label: 'Duplicate', icon: 'copy', onclick: async () => { await this.save(true); const r = await api.post(`${B}/copy`, { project: this.project }); location.hash = '#/cad/' + encodeURIComponent(r.project); } },
      { label: 'Rename…', icon: 'rename', onclick: () => this.rename() },
      '-',
      { label: 'Delete this part…', icon: 'trash', danger: true, onclick: async () => {         // 0.27
        if (!(await confirmDialog('Delete this part?', `${(this.model && this.model.title) || this.project} goes to the trash of the CAD folder.`, 'Delete', 'danger'))) return;
        clearTimeout(this.saveTimer);
        this.saved = JSON.stringify(this.model);         // nothing is saved into the part being deleted
        this.dirty = false;
        try { await api.del(`${B}/project${qs({ project: this.project })}`); location.hash = '#/cad'; } catch (e) { toast(e.message, 'error'); }
      } },
    ]);
  }

  exportMenu(anchor) {
    const parts = this.result ? this.result.bodies.map((b) => b.name) : [];
    menu(anchor, [
      { label: 'STEP (for CAD, machining)…', onclick: () => this.exportAs('step') },
      { label: 'STL (3D printing)…', onclick: () => this.exportAs('stl') },
      { label: 'OBJ…', onclick: () => this.exportAs('obj') },
      parts.length > 1 ? '-' : null,
      ...(parts.length > 1 ? parts.map((n) => ({ label: `Only ${n} (STEP)…`, onclick: () => this.exportAs('step', [n]) })) : []),
      ...(parts.length > 1 ? parts.map((n) => ({ label: `Only ${n} (STL)…`, onclick: () => this.exportAs('stl', [n]) })) : []),
    ]);
  }

  viewMenu(anchor) {
    const v = (name, label, key) => ({ label, hint: key, onclick: () => this.viewer.view(name) });
    menu(anchor, [
      v('iso', 'Isometric', '0'), v('front', 'Front', '1'), v('top', 'Top', '2'), v('right', 'Right', '3'), v('back', 'Back'), v('left', 'Left'), v('bottom', 'Bottom'),
      '-',
      { label: 'Fit the part', hint: 'F', icon: 'fit', onclick: () => this.viewer.fit() },
      { label: this.viewer.helperGroup.visible ? 'Hide the grid' : 'Show the grid', onclick: () => { this.viewer.showGrid = !this.viewer.helperGroup.visible; this.viewer.helperGroup.visible = this.viewer.showGrid; this.viewer.render(); } },
      { label: this.showSketches ? 'Hide the sketches' : 'Show all sketches', onclick: () => { this.showSketches = !this.showSketches; this.drawSketches(); } },
      '-',
      { label: 'Section view…', icon: 'section', onclick: () => this.sectionDialog(anchor) },
    ]);
  }

  sectionDialog(anchor) {
    const b = this.result && this.result.bounds;
    if (!b) return;
    let axis = this.section ? this.section.axis : 'Y';
    const k = () => ({ X: 0, Y: 1, Z: 2 })[axis];
    const slider = h('input', { type: 'range', min: 0, max: 1000, value: 500, 'aria-label': 'Where' });
    const apply = () => { const t = +slider.value / 1000; const at = b[0][k()] + (b[1][k()] - b[0][k()]) * t; this.section = { axis, t }; this.viewer.setSection(axis, at); };
    if (this.section) slider.value = String(Math.round(this.section.t * 1000));
    slider.addEventListener('input', apply);
    const axes = h('div', { class: 'row' }, ['X', 'Y', 'Z'].map((a) => button(a, { kind: 'small' + (a === axis ? ' active' : ''), onclick: (e) => { axis = a; e.currentTarget.parentNode.querySelectorAll('.btn').forEach((x) => x.classList.toggle('active', x === e.currentTarget)); apply(); } })));
    apply();
    popover(anchor, h('div', { class: 'cad-pop' }, h('strong', {}, 'Section view'), axes, slider,
      button('Off', { kind: 'small', onclick: () => { this.section = null; this.viewer.setSection(null); document.querySelectorAll('.popover').forEach((p) => p.close && p.close()); } })));
  }

  async rename() {
    const t = await promptDialog('Rename', 'Name', this.model.title || this.project);
    if (!t) return;
    await this.save(true);
    const r = await api.post(`${B}/rename`, { project: this.project, title: t });
    this.model.title = t;
    this.saved = JSON.stringify(this.model);
    if (r.project !== this.project) { location.hash = '#/cad/' + encodeURIComponent(r.project); return; }
    this.renderTop();
  }

  // ================================================================== the model: changes, undo, saving, sync
  change(mutate, { rebuild = true, keepSelection = false } = {}) {
    mutate(this.model);
    const now = JSON.stringify(this.model);
    if (now === this.history[this.history.length - 1]) return;
    this.history.push(now);
    if (this.history.length > 300) this.history.shift();
    this.future = [];
    this.dirty = true;
    if (!keepSelection && this.current && !this.model.features.some((f) => f.id === this.current)) this.current = '';
    this.renderTree();
    this.renderTop();
    if (rebuild) this.rebuild();
    this.saveSoon();
  }

  undo() {
    if (this.history.length < 2) return;
    this.future.push(this.history.pop());
    this.model = JSON.parse(this.history[this.history.length - 1]);
    this.dirty = true;
    this.renderAll(); this.rebuild(); this.saveSoon();
  }

  redo() {
    if (!this.future.length) return;
    const next = this.future.pop();
    this.history.push(next);
    this.model = JSON.parse(next);
    this.dirty = true;
    this.renderAll(); this.rebuild(); this.saveSoon();
  }

  saveSoon() { clearTimeout(this.saveTimer); this.saveTimer = setTimeout(() => this.save(), 700); }

  async save(now = false) {
    clearTimeout(this.saveTimer);
    if (!this.project || !this.model) return;
    const text = JSON.stringify(this.model);
    if (text === this.saved) { this.dirty = false; return; }
    if (this.saving) { this.saveSoon(); return; }
    this.saving = true;
    try {
      const r = await api.put(`${B}/model`, { project: this.project, model: this.model, base_mtime: this.mtime });
      if (r.conflict) await this.conflict(r);
      else { this.mtime = r.mtime || this.mtime; this.saved = text; this.dirty = false; }
    } catch (e) {
      if (api.offline && api.offline.down) { this.saved = text; this.dirty = false; }     // kept in the outbox, sent later
      else if (now) toast(e.message, 'error');
    } finally { this.saving = false; this.renderTop(); }
  }

  async conflict(r) {
    const theirs = r.model;
    const pick = await dialog('Changed elsewhere', h('p', {}, 'This part was changed on another device or by Mona while you edited it.'),
      [{ label: 'Keep theirs', value: () => 'theirs' }, { label: 'Keep mine', kind: 'primary', value: () => 'mine' }]);
    if (pick === 'mine') {
      const w = await api.put(`${B}/model`, { project: this.project, model: this.model });
      this.mtime = w.mtime; this.saved = JSON.stringify(this.model); this.dirty = false;
    } else {
      this.model = theirs; this.mtime = r.mtime; this.saved = JSON.stringify(theirs); this.dirty = false;
      this.history.push(this.saved);
      this.renderAll(); this.rebuild();
    }
  }

  // the model changed on the engine (Mona, another device): take it when nothing is waiting to be saved here
  async checkRemote(by) {
    if (!this.project || this.saving || this.sketcher) return;
    let st;
    try { st = await api.get(`${B}/stat${qs({ project: this.project })}`); } catch { return; }
    if (!st || Math.abs(st.mtime - this.mtime) < 0.001) return;
    if (this.dirty) { await this.save(); return; }
    let r;
    try { r = await api.get(`${B}/model${qs({ project: this.project })}`); } catch { return; }
    if (JSON.stringify(r.model) === this.saved) { this.mtime = r.mtime; return; }
    this.model = r.model; this.mtime = r.mtime; this.saved = JSON.stringify(r.model);
    this.history.push(this.saved);
    this.renderAll();
    this.rebuild();
    this.lastBuildBy = by === 'agent' || this.chatBusy() ? 'agent' : 'other';
    if (this.lastBuildBy === 'agent') notice('Mona changed the part', { iconName: 'ai', seconds: 4 });
  }

  chatBusy() { const run = this.chatId && this.state.runs && this.state.runs[this.chatId]; return !!(run && ['running', 'approval', 'queued'].includes(run.state)); }

  // ================================================================== building
  worker() {
    if (!this._worker) {
      this._worker = new Worker(new URL('./cad/worker.js', import.meta.url), { type: 'module' });
      this._calls = new Map();
      this._seq = 0;
      this._worker.onmessage = (e) => { const c = this._calls.get(e.data.id); if (!c) return; this._calls.delete(e.data.id); if (e.data.error) c.reject(new Error(e.data.error)); else c.resolve(e.data.result); };
      this._worker.onerror = (e) => { for (const c of this._calls.values()) c.reject(new Error(e.message || 'the geometry kernel stopped')); this._calls.clear(); this._worker = null; };
    }
    return this._worker;
  }

  call(cmd, data = {}) {
    const w = this.worker();
    const id = ++this._seq;
    return new Promise((resolve, reject) => { this._calls.set(id, { resolve, reject }); w.postMessage({ id, cmd, ...data }); });
  }

  async importFilesFor(model) {
    const out = {};
    for (const f of model.features) {
      if (f.type !== 'import' || !f.file || f.suppressed) continue;
      if (!this.files[f.file]) {
        try { const r = await api.request('GET', `${B}/file${qs({ project: this.project, file: f.file })}`, undefined, { raw: true }); this.files[f.file] = await r.arrayBuffer(); }
        catch { continue; }
      }
      out[f.file] = this.files[f.file].slice(0);
    }
    return out;
  }

  rebuild(first = false) {
    clearTimeout(this.buildTimer);
    this.buildPending = true;
    this.buildTimer = setTimeout(() => { this.buildPending = false; this.runBuild(first); }, first ? 0 : 120);
  }

  async runBuild(first) {
    if (this.buildRunning) { this.buildAgain = true; return; }
    this.buildRunning = true;
    this.building = true;
    this.renderTop();
    const model = clone(this.model);
    const project = this.project;
    try {
      const files = await this.importFilesFor(model);
      const t0 = Date.now();
      const result = await this.call('build', { model, files });
      if (project !== this.project) return;
      this.result = result;
      this.result.ms = Date.now() - t0;
      this.viewer.setBodies(result.bodies, result.bounds);
      if (this.section) this.viewer.setSection(this.section.axis, result.bounds ? result.bounds[0][({ X: 0, Y: 1, Z: 2 })[this.section.axis]] + (result.bounds[1][({ X: 0, Y: 1, Z: 2 })[this.section.axis]] - result.bounds[0][({ X: 0, Y: 1, Z: 2 })[this.section.axis]]) * this.section.t : 0);
      this.drawSketches();
      this.showMarks();
      this.building = false;
      this.renderTop(); this.renderTree(); this.renderProps();
      this.reportSoon(JSON.stringify(model));
    } catch (e) {
      this.building = false;
      this.renderTop();
      if (first) put(this.infoEl, h('span', { class: 'cad-warn' }, 'The geometry kernel could not start here: ' + e.message));
      else toast(e.message, 'error');
    } finally {
      this.buildRunning = false;
      if (this.buildAgain) { this.buildAgain = false; this.runBuild(false); }
    }
  }

  // after a build: the picture of the start screen, and status + views for Mona (build/)
  reportSoon(modelText) {
    clearTimeout(this.reportTimer);
    this.reportTimer = setTimeout(() => this.report(modelText), this.chatBusy() || this.lastBuildBy === 'agent' ? 200 : 1500);
  }

  async report(modelText) {
    if (!this.result || !this.viewer || this.sketcher || modelText !== JSON.stringify(this.model) || this.reported === modelText) return;
    this.reported = modelText;
    const project = this.project;
    await reportBuild({ project, model: this.model, mtime: this.mtime, result: this.result, viewer: this.viewer, still: () => project === this.project });
  }

  // ================================================================== sketches in the 3D view, highlights
  drawSketches() {
    if (!this.viewer || !this.result) return;
    const list = [];
    for (const f of this.model.features) {
      const s = this.result.sketches[f.id];
      if (!s) continue;
      if (this.showSketches || f.id === this.current || this.usesSketch(this.current, f.id)) list.push({ ...s, active: f.id === this.current });
    }
    this.viewer.setSketches(list);
  }

  usesSketch(featureId, sketchId) {
    const f = this.model.features.find((x) => x.id === featureId);
    return !!f && (f.sketch === sketchId || (f.sketches || []).includes(sketchId));
  }

  showMarks() {
    if (!this.viewer) return;
    const marks = [];
    for (const s of this.selection) {
      if (s.kind === 'edge') { const pts = this.viewer.edgePoints(s.body, s.index); if (pts) marks.push({ kind: 'edge', points: pts }); }
      if (s.kind === 'face') { const pts = this.viewer.facePoints(s.body, s.index); if (pts) marks.push({ kind: 'face', points: pts }); }
    }
    if (this.measure) for (const p of this.measure.points || []) marks.push({ kind: 'point', point: p });
    this.viewer.setMarks(marks);
  }

  // ================================================================== clicks in the 3D view
  viewClick(e) {
    if (this.sketcher) return;
    if (this.pickMode === 'measure') return this.measureClick(e);
    const want = this.pickMode === 'edges' ? 'edge' : this.pickMode === 'faces' || this.pickMode === 'face' ? 'face' : 'any';
    const hit = this.viewer.pick(e.clientX, e.clientY, want);
    if (this.pickMode === 'face') { if (hit) this.pickDone(hit); return; }
    if (!hit) { if (!this.pickMode) { this.selection = []; this.showMarks(); this.renderProps(); } return; }
    const same = (s) => s.kind === hit.kind && s.body === hit.body && s.index === hit.index;
    if (this.pickMode) {
      this.selection = this.selection.some(same) ? this.selection.filter((s) => !same(s)) : [...this.selection, hit];
      this.showMarks();
      this.applyPick();
      return;
    }
    this.selection = e.shiftKey || e.ctrlKey || e.metaKey ? (this.selection.some(same) ? this.selection.filter((s) => !same(s)) : [...this.selection, hit]) : [hit];
    this.showMarks();
    this.renderProps();
  }

  viewDouble(e) {
    if (this.sketcher) return;
    const hit = this.viewer.pick(e.clientX, e.clientY, 'face');
    if (hit) this.newSketch({ face: { near: hit.point.map((v) => +v.toFixed(4)) }, body: hit.body });
  }

  // choosing edges or faces for the feature being edited (fillet, chamfer, shell)
  startPick(mode, featureId, hint) {
    this.pickMode = mode;
    this.pickFeature = featureId;
    this.pickHint = hint;
    const f = this.model.features.find((x) => x.id === featureId);
    this.selection = [];
    this.showMarks();
    this.renderInfo();
    this.renderTop();
    if (f && this.viewer) this.viewer.render();
  }

  applyPick() {
    const f = this.model.features.find((x) => x.id === this.pickFeature);
    if (!f) return;
    const key = this.pickMode === 'edges' ? 'edges' : 'faces';
    const near = this.selection.map((s) => ({ near: s.point.map((v) => +v.toFixed(4)) }));
    this.change((m) => { const g = m.features.find((x) => x.id === f.id); g[key] = near.length === 1 ? near[0] : near.length ? near : (key === 'edges' ? 'all' : { side: '+Z' }); }, { keepSelection: true });
    this.renderProps();
  }

  endPick() {
    this.pickMode = '';
    this.pickFeature = '';
    this.pickResolve = null;
    this.selection = [];
    this.measure = null;
    this.showMarks();
    this.renderInfo();
    this.renderTop();
  }

  pickDone(hit) {
    const resolve = this.pickResolve;
    this.endPick();
    if (resolve) resolve(hit);
  }

  measureMode() {
    if (this.pickMode === 'measure') { this.endPick(); return; }
    this.pickMode = 'measure';
    this.measure = { points: [], result: null };
    this.pickHint = 'Tap two points of the part to measure between them';
    this.showMarks(); this.renderInfo(); this.renderTop();
  }

  measureClick(e) {
    const hit = this.viewer.pick(e.clientX, e.clientY, 'any');
    if (!hit) return;
    const m = this.measure;
    if (m.points.length >= 2) m.points = [];
    m.points.push(hit.point);
    if (m.points.length === 2) {
      const [a, b] = m.points;
      const d = b.map((v, i) => v - a[i]);
      m.result = h('span', {}, h('strong', {}, fmt(Math.hypot(...d), 3) + ' mm'), h('span', { class: 'muted' }, `  ΔX ${fmt(d[0], 3)} · ΔY ${fmt(d[1], 3)} · ΔZ ${fmt(d[2], 3)}`), button('Done', { kind: 'small', onclick: () => this.endPick() }));
    } else m.result = h('span', {}, `Point at ${hit.point.map((v) => fmt(v, 2)).join(', ')} — tap a second point`, button('Done', { kind: 'small', onclick: () => this.endPick() }));
    this.showMarks();
    this.renderInfo();
  }

  // ================================================================== features: add, select, delete, move
  lastSketch(before = this.model.features.length) {
    for (let i = Math.min(before, this.model.features.length) - 1; i >= 0; i--) if (this.model.features[i].type === 'sketch' && !this.model.features[i].suppressed) return this.model.features[i];
    return null;
  }

  insertIndex() {
    const i = this.model.features.findIndex((f) => f.id === this.current);
    const rb = this.model.rollback;
    if (rb !== null && rb !== undefined) return rb;
    return i >= 0 ? i + 1 : this.model.features.length;
  }

  insert(f) {
    const at = this.insertIndex();
    this.change((m) => {
      m.features.splice(at, 0, f);
      if (m.rollback !== null && m.rollback !== undefined) m.rollback = at + 1;
    });
    this.select(f.id);
  }

  addFeature(type) {
    const m = this.model;
    const f = { id: newId(m, { sketch: 's', hole: 'h' }[type] || 'f'), type };
    const sk = this.lastSketch(this.insertIndex());
    const edgesFrom = () => (this.selection.filter((s) => s.kind === 'edge').length ? (this.selection.filter((s) => s.kind === 'edge').map((s) => ({ near: s.point.map((v) => +v.toFixed(4)) }))) : null);
    const facesFrom = () => (this.selection.filter((s) => s.kind === 'face').length ? this.selection.filter((s) => s.kind === 'face').map((s) => ({ near: s.point.map((v) => +v.toFixed(4)) })) : null);
    switch (type) {
      case 'extrude': if (!sk) { toast('Draw a sketch first (Sketch, above the view)'); return; } Object.assign(f, { sketch: sk.id, distance: 10, operation: m.features.some((x) => x.type !== 'sketch') ? 'add' : 'new' }); break;
      case 'revolve': if (!sk) { toast('Draw a sketch first'); return; } Object.assign(f, { sketch: sk.id, angle: 360 }); break;
      case 'hole': if (!sk) { toast('Draw a sketch with points (or circles) where the holes go, then add the hole'); return; } Object.assign(f, { sketch: sk.id, size: 'M3', fit: 'clearance', through: true }); break;
      case 'fillet': { const e = edgesFrom(); Object.assign(f, { radius: 1, edges: e ? (e.length === 1 ? e[0] : e) : { direction: 'Z' } }); break; }
      case 'chamfer': { const e = edgesFrom(); Object.assign(f, { distance: 0.5, edges: e ? (e.length === 1 ? e[0] : e) : { side: '+Z' } }); break; }
      case 'shell': { const fc = facesFrom(); Object.assign(f, { thickness: 2, faces: fc ? (fc.length === 1 ? fc[0] : fc) : { side: '+Z' } }); break; }
      case 'box': Object.assign(f, { size: [20, 20, 10], position: [0, 0, 0], centered: 'xy' }); break;
      case 'cylinder': Object.assign(f, { radius: 5, height: 10, position: [0, 0, 0], axis: 'Z' }); break;
      case 'sphere': Object.assign(f, { radius: 5, position: [0, 0, 0] }); break;
      case 'linear_pattern': Object.assign(f, { features: this.repeatable().slice(-1), direction: 'X', count: 3, spacing: 10 }); break;
      case 'circular_pattern': Object.assign(f, { features: this.repeatable().slice(-1), axis: 'Z', origin: [0, 0, 0], count: 6, angle: 360 }); break;
      case 'mirror': Object.assign(f, { plane: 'YZ' }); break;
      case 'transform': Object.assign(f, { translate: [0, 0, 0] }); break;
      case 'boolean': { const parts = this.result ? this.result.bodies.map((b) => b.name) : []; if (parts.length < 2) { toast('Combining needs two parts or more'); return; } Object.assign(f, { operation: 'add', body: parts[0], tools: parts.slice(1) }); break; }
      case 'loft': { const sks = m.features.filter((x) => x.type === 'sketch').slice(-2).map((x) => x.id); if (sks.length < 2) { toast('A loft needs two sketches (on different planes)'); return; } Object.assign(f, { sketches: sks }); break; }
      default: break;
    }
    this.insert(f);
    if (!this.sizes.propsOpen) this.toggle('propsOpen', true);
    if ((type === 'fillet' || type === 'chamfer') && !edgesFrom()) this.startPick('edges', f.id, 'Tap the edges to round (tap again to leave one out)');
    if (type === 'shell' && !facesFrom()) this.startPick('faces', f.id, 'Tap the faces to open');
  }

  repeatable() { return this.model.features.filter((f) => ['extrude', 'revolve', 'hole', 'box', 'cylinder', 'sphere', 'loft', 'linear_pattern', 'circular_pattern', 'mirror'].includes(f.type)).map((f) => f.id); }

  select(id) {
    this.current = id;
    this.renderTree();
    this.renderProps();
    this.drawSketches();
    if ((phone() || tablet()) && id && !this.sizes.propsOpen) this.toggle('propsOpen', true);
  }

  async deleteFeature(id) {
    const f = this.model.features.find((x) => x.id === id);
    if (!f) return;
    const users = this.model.features.filter((x) => x.sketch === id || (x.sketches || []).includes(id) || (x.features || []).includes(id));
    if (users.length && !(await confirmDialog('Delete this feature?', `${featureLabel(f)} is used by ${users.map(featureLabel).join(', ')}, which will fail until you choose something else.`, 'Delete', 'danger'))) return;
    this.change((m) => {
      const i = m.features.findIndex((x) => x.id === id);
      m.features.splice(i, 1);
      if (m.rollback !== null && m.rollback !== undefined && m.rollback > i) m.rollback -= 1;
    });
    this.current = '';
    this.renderProps();
  }

  moveFeature(id, delta) {
    this.change((m) => {
      const i = m.features.findIndex((x) => x.id === id);
      const j = i + delta;
      if (i < 0 || j < 0 || j >= m.features.length) return;
      [m.features[i], m.features[j]] = [m.features[j], m.features[i]];
    });
  }

  // ================================================================== the feature list (left)
  renderTree() {
    if (!this.treeEl || !this.model) return;
    const report = new Map(((this.result && this.result.features) || []).map((r) => [r.id, r]));
    const rb = this.model.rollback;
    const rows = [];
    this.model.features.forEach((f, i) => {
      if (rb !== null && rb !== undefined && i === rb) rows.push(this.rollbackRow());
      const r = report.get(f.id) || {};
      const [label, ic] = FEATURES[f.type] || [f.type, 'circle'];
      const row = h('div', { class: 'cad-feat' + (f.id === this.current ? ' active' : '') + (f.suppressed ? ' suppressed' : '') + (r.ok === false ? ' failed' : '') + (rb !== null && rb !== undefined && i >= rb ? ' rolled' : ''),
        role: 'button', tabindex: '0', title: r.error || FEATURES[f.type] && FEATURES[f.type][2] || '',
        onclick: () => this.select(f.id), ondblclick: () => (f.type === 'sketch' ? this.editSketch(f.id) : null),
        onkeydown: (e) => { if (e.key === 'Enter') { if (f.type === 'sketch') this.editSketch(f.id); else this.select(f.id); } },
        oncontextmenu: (e) => { e.preventDefault(); this.featureMenu(e.currentTarget, f); } },
      icon(ic), h('span', { class: 'cad-feat-name' }, f.name || label), r.ok === false ? icon('warning', 'cad-feat-warn') : null,
      button('More', { icon: 'more', iconOnly: true, kind: 'ghost small', onclick: (e) => { e.stopPropagation(); this.featureMenu(e.currentTarget, f); } }));
      rows.push(row);
    });
    if (rb !== null && rb !== undefined && rb >= this.model.features.length) rows.push(this.rollbackRow());
    const vars = this.model.variables || [];
    const { values, errors } = variables(vars);
    const parts = (this.result && this.result.bodies) || [];
    put(this.treeEl,
      h('div', { class: 'cad-tree-head' }, h('strong', {}, 'Features'), h('span', { class: 'spacer' }),
        button('New sketch (S)', { icon: 'pen', iconOnly: true, kind: 'ghost small', onclick: () => this.newSketch() })),
      h('div', { class: 'cad-feats' }, h('div', { class: 'cad-feat origin' }, icon('move'), h('span', { class: 'cad-feat-name muted' }, 'Origin and the planes Top, Front, Right')),
        rows.length ? rows : h('p', { class: 'muted small-text pad' }, 'Start with a sketch: tap Sketch and choose a plane, or double-tap a flat face of a part.')),
      h('div', { class: 'cad-tree-head' }, h('strong', {}, 'Variables'), h('span', { class: 'spacer' }),
        button('Add a variable', { icon: 'plus', iconOnly: true, kind: 'ghost small', onclick: () => this.editVariable(-1) })),
      h('div', { class: 'cad-vars' }, vars.length ? vars.map((v, i) => h('button', { type: 'button', class: 'cad-var' + (errors[v.name] ? ' failed' : ''), title: errors[v.name] || v.note || '', onclick: () => this.editVariable(i) },
        h('code', {}, v.name), h('span', { class: 'muted' }, ' = ', String(v.value)), String(v.value) !== String(values[v.name]) && values[v.name] !== undefined ? h('span', { class: 'muted small-text' }, ' → ' + fmt(values[v.name], 4)) : null))
        : h('p', { class: 'muted small-text pad' }, 'Sizes you name here (wall = 3) can be used in every value: wall * 2.')),
      h('div', { class: 'cad-tree-head' }, h('strong', {}, 'Parts'), h('span', { class: 'muted small-text' }, String(parts.length))),
      h('div', { class: 'cad-parts' }, parts.map((b) => h('div', { class: 'cad-part' },
        h('label', { class: 'cad-part-name' }, h('input', { type: 'checkbox', checked: !this.hiddenParts || !this.hiddenParts.has(b.name), 'aria-label': 'Show ' + b.name,
          onchange: (e) => { this.hiddenParts ||= new Set(); if (e.target.checked) this.hiddenParts.delete(b.name); else this.hiddenParts.add(b.name); this.viewer.setHidden(b.name, !e.target.checked); } }), b.name),
        h('span', { class: 'muted small-text' }, b.error ? b.error : b.bounds ? b.bounds[1].map((v, i) => fmt(v - b.bounds[0][i], 2)).join(' × ') + ' mm' : '')))));
  }

  rollbackRow() {
    return h('div', { class: 'cad-rollback', title: 'Features below are not built. Tap to build everything again.' },
      h('span', {}, 'Rolled back here'), button('Roll to the end', { kind: 'ghost small', onclick: () => this.change((m) => { m.rollback = null; }) }));
  }

  featureMenu(anchor, f) {
    const i = this.model.features.findIndex((x) => x.id === f.id);
    menu(anchor, [
      f.type === 'sketch' ? { label: 'Edit the sketch', icon: 'pen', onclick: () => this.editSketch(f.id) } : { label: 'Edit', icon: 'edit', onclick: () => this.select(f.id) },
      { label: 'Rename…', icon: 'rename', onclick: async () => { const t = await promptDialog('Rename', 'Name', featureLabel(f)); if (t !== null) this.change((m) => { m.features[i].name = t.trim() || undefined; }); } },
      { label: f.suppressed ? 'Build it again' : 'Suppress (skip it)', icon: f.suppressed ? 'eye' : 'eye-off', onclick: () => this.change((m) => { m.features[i].suppressed = !f.suppressed || undefined; }) },
      { label: 'Roll back to before it', icon: 'history', onclick: () => this.change((m) => { m.rollback = i; }) },
      { label: 'Move up', icon: 'arrow-up', onclick: () => this.moveFeature(f.id, -1) },
      { label: 'Move down', icon: 'arrow-down', onclick: () => this.moveFeature(f.id, 1) },
      { label: 'Ask Mona about it…', icon: 'ai', onclick: () => { this.select(f.id); this.askMona(`About the feature "${featureLabel(f)}" (${f.id}): `, false); } },
      '-',
      { label: 'Delete', icon: 'trash', danger: true, onclick: () => this.deleteFeature(f.id) },
    ]);
  }

  async editVariable(i) {
    const list = this.model.variables || [];
    const v = i >= 0 ? list[i] : { name: '', value: '' };
    const name = h('input', { type: 'text', value: v.name, placeholder: 'wall', 'aria-label': 'Name' });
    const val = h('input', { type: 'text', value: String(v.value), placeholder: '3 or len / 2', 'aria-label': 'Value' });
    const note = h('input', { type: 'text', value: v.note || '', placeholder: 'What it is (optional)', 'aria-label': 'Note' });
    const actions = [{ label: 'Cancel' }];
    if (i >= 0) actions.push({ label: 'Delete', value: () => 'delete' });
    actions.push({ label: 'Save', kind: 'primary', value: () => {
      const n = name.value.trim();
      if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(n)) { toast('A name of letters, digits and _ (starting with a letter)', 'error'); return false; }
      if (list.some((x, k) => x.name === n && k !== i)) { toast('There is already a variable of that name', 'error'); return false; }
      const others = { ...variables(list.filter((_, k) => k !== i)).values };
      try { value(val.value.trim() || '0', others); } catch (e) { toast(e.message, 'error'); return false; }
      return 'save';
    } });
    const r = await dialog(i >= 0 ? 'Variable' : 'New variable', h('div', { class: 'cad-var-form' },
      h('label', { class: 'field' }, h('span', {}, 'Name'), name), h('label', { class: 'field' }, h('span', {}, 'Value (a number or a formula)'), val), h('label', { class: 'field' }, h('span', {}, 'Note'), note)), actions);
    if (r === 'delete') this.change((m) => { m.variables.splice(i, 1); });
    else if (r === 'save') {
      const entry = { name: name.value.trim(), value: asValue(val.value || '0'), ...(note.value.trim() ? { note: note.value.trim() } : {}) };
      this.change((m) => {
        m.variables ||= [];
        if (i >= 0) {
          const old = m.variables[i].name;
          m.variables[i] = entry;
          if (old !== entry.name) renameVariable(m, old, entry.name);
        } else m.variables.push(entry);
      });
    }
  }

  // ================================================================== properties (right): the selected feature
  renderProps() {
    if (!this.propsEl || this.sketcher) return;
    const f = this.model.features.find((x) => x.id === this.current);
    if (!f) { put(this.propsEl, this.selectionPanel()); return; }
    const r = ((this.result && this.result.features) || []).find((x) => x.id === f.id) || {};
    const idx = this.model.features.indexOf(f);
    const set = (key, v) => this.change((m) => { const g = m.features[idx]; if (v === undefined || v === '') delete g[key]; else g[key] = v; }, { keepSelection: true });
    const num = (label, key, def, hint = '') => {
      const input = h('input', { type: 'text', class: 'cad-num', value: f[key] === undefined ? String(def) : String(f[key]), 'aria-label': label });
      input.addEventListener('change', () => { try { value(input.value || '0', evalVars(this.model).values); set(key, asValue(input.value)); } catch (e) { toast(e.message, 'error'); input.value = String(f[key] === undefined ? def : f[key]); } });
      return h('label', { class: 'cad-field' }, h('span', {}, label), input, hint ? h('small', { class: 'muted' }, hint) : null);
    };
    const vec3 = (label, key, def) => {
      const cur = f[key] || def;
      return h('div', { class: 'cad-field' }, h('span', {}, label), h('div', { class: 'cad-vec' }, [0, 1, 2].map((k) => {
        const input = h('input', { type: 'text', class: 'cad-num', value: String(cur[k]), 'aria-label': label + ' ' + 'xyz'[k] });
        input.addEventListener('change', () => { try { value(input.value || '0', evalVars(this.model).values); const v = (f[key] || def).slice(); v[k] = asValue(input.value); set(key, v); } catch (e) { toast(e.message, 'error'); } });
        return input;
      })));
    };
    const choice = (label, key, options, def) => h('label', { class: 'cad-field' }, h('span', {}, label),
      h('select', { onchange: (e) => set(key, e.target.value === '' ? undefined : (e.target.value === 'true' ? true : e.target.value)) },
        options.map(([v, l]) => h('option', { value: String(v), selected: String(f[key] === undefined ? def : f[key]) === String(v) }, l))));
    const check = (label, key) => h('label', { class: 'toggle-line' }, h('input', { type: 'checkbox', checked: !!f[key], onchange: (e) => set(key, e.target.checked || undefined) }), ' ', label);
    const sketches = this.model.features.slice(0, idx).filter((x) => x.type === 'sketch');
    const sketchChoice = (key = 'sketch') => choice('Sketch', key, sketches.map((s) => [s.id, featureLabel(s) + ' (' + s.id + ')']), f[key] || '');
    const parts = (this.result ? this.result.bodies.map((b) => b.name) : []);
    const op = () => [choice('Result', 'operation', OPERATIONS, f.operation || (f.type === 'hole' ? 'cut' : 'add')),
      parts.length ? h('label', { class: 'cad-field' }, h('span', {}, f.operation === 'new' ? 'Name of the new part' : 'Part'),
        h('input', { type: 'text', list: 'cad-parts-list', value: f.body || '', placeholder: f.operation === 'new' ? 'Part ' + (parts.length + 1) : (parts[parts.length - 1] || ''), onchange: (e) => set('body', e.target.value.trim() || undefined) }),
        h('datalist', { id: 'cad-parts-list' }, parts.map((p) => h('option', { value: p })))) : null];
    const regions = () => {
      const s = this.result && this.result.sketches[f.sketch];
      if (!s || (s.profiles || []).length < 2) return null;
      const chosen = f.profiles === undefined || f.profiles === 'all' ? null : new Set([].concat(f.profiles).map(Number));
      return h('div', { class: 'cad-field' }, h('span', {}, 'Regions'), h('div', { class: 'row wrap' },
        s.profiles.map((p, k) => h('label', { class: 'toggle-line small-text' }, h('input', { type: 'checkbox', checked: !chosen || chosen.has(k), onchange: (e) => {
          const now = new Set(chosen || s.profiles.map((_, j) => j));
          if (e.target.checked) now.add(k); else now.delete(k);
          set('profiles', now.size === s.profiles.length ? undefined : [...now].sort());
        } }), ` ${k + 1} (${fmt(p.area, 1)} mm²)`))));
    };
    const selection = (key, kind) => h('div', { class: 'cad-field' }, h('span', {}, kind === 'edges' ? 'Edges' : 'Faces'),
      h('div', { class: 'cad-sel-text small-text' }, describeSelection(f[key])),
      h('div', { class: 'row wrap' },
        button(this.pickMode && this.pickFeature === f.id ? 'Done' : 'Pick in the view', { kind: 'small' + (this.pickMode && this.pickFeature === f.id ? ' active' : ''), icon: 'focus', onclick: () => (this.pickMode && this.pickFeature === f.id ? this.endPick() : this.startPick(kind, f.id, kind === 'edges' ? 'Tap the edges (again to leave one out)' : 'Tap the faces')) }),
        button('Preset', { kind: 'small', icon: 'chevron-down', onclick: (e) => menu(e.currentTarget, (kind === 'edges' ? EDGE_PRESETS : FACE_PRESETS).map(([l, v]) => ({ label: l, onclick: () => set(key, v) }))) }),
        button('Write it', { kind: 'small', icon: 'code', title: 'The selection as text (see the guide)', onclick: async () => { const t = await promptDialog('Selection', 'JSON (for example {"direction": "Z"})', JSON.stringify(f[key] === undefined ? 'all' : f[key])); if (t !== null) { try { set(key, JSON.parse(t)); } catch { toast('This is not valid JSON', 'error'); } } } })));
    const body = [];
    switch (f.type) {
      case 'sketch': {
        const plane = typeof f.plane === 'string' || !f.plane ? (f.plane || 'XY') : f.plane.face ? 'face' : 'custom';
        body.push(button('Edit the sketch', { icon: 'pen', kind: 'primary', onclick: () => this.editSketch(f.id) }),
          h('label', { class: 'cad-field' }, h('span', {}, 'Plane'), h('select', { onchange: (e) => { if (e.target.value === 'face') this.pickFacePlane(f.id); else set('plane', e.target.value); } },
            [['XY', PLANES.XY.label], ['XZ', PLANES.XZ.label], ['YZ', PLANES.YZ.label], ['face', 'A flat face (pick it)…'], ...(plane === 'custom' ? [['custom', 'Custom']] : [])].map(([v, l]) => h('option', { value: v, selected: v === plane }, l)))),
          num('Offset', 'offset', 0, 'moves the plane along its normal'),
          h('p', { class: 'muted small-text' }, `${(f.entities || []).length} element${(f.entities || []).length === 1 ? '' : 's'}, ${(f.constraints || []).length} constraint${(f.constraints || []).length === 1 ? '' : 's'}` + (r.sketch ? ` · ${r.sketch.profiles.length} closed region${r.sketch.profiles.length === 1 ? '' : 's'}` : '')));
        break;
      }
      case 'extrude': body.push(sketchChoice(), regions(), choice('Extent', 'extent', [['distance', 'Distance'], ['through', 'Through all']], f.extent || 'distance'),
        f.extent === 'through' ? null : num('Distance', 'distance', 10), choice('Direction', 'direction', [['normal', 'Along the normal'], ['reverse', 'Opposite'], ['symmetric', 'Both sides (symmetric)']], f.direction || 'normal'), ...op()); break;
      case 'revolve': {
        const s = this.result && this.result.sketches[f.sketch];
        const lines = s ? s.entities.filter((e) => e.type === 'line') : [];
        body.push(sketchChoice(), regions(), choice('Axis', 'axis', [['', 'Automatic'], ['y', 'Sketch y axis'], ['x', 'Sketch x axis'], ...lines.map((l) => [l.id, 'Line ' + l.id])], f.axis || ''), num('Angle', 'angle', 360), ...op());
        break;
      }
      case 'hole': body.push(sketchChoice(),
        choice('Size', 'size', [['', 'Diameter below'], ...Object.keys(HOLES).map((k) => [k, k])], f.size || ''),
        f.size ? choice('Fit', 'fit', [['clearance', 'Clearance (normal)'], ['close', 'Close'], ['loose', 'Loose'], ['tap', 'Tap drill (for a thread)']], f.fit || 'clearance') : num('Diameter', 'diameter', 3.4),
        check('Through all', 'through'), f.through ? null : num('Depth', 'depth', 10),
        choice('Head', '_head', [['', 'None'], ['cbore', 'Counterbore'], ['csink', 'Countersink']], f.counterbore ? 'cbore' : f.countersink ? 'csink' : ''),
        f.counterbore ? [num('Counterbore diameter', '_cbd', f.counterbore.diameter), num('Counterbore depth', '_cbh', f.counterbore.depth)] : null,
        f.countersink ? [num('Countersink diameter', '_csd', f.countersink.diameter), num('Countersink angle', '_csa', f.countersink.angle || 90)] : null,
        choice('Direction', 'direction', [['', 'Towards the part'], ['normal', 'Along the normal'], ['reverse', 'Against the normal']], f.direction || ''), ...op());
        break;
      case 'fillet': body.push(num('Radius', 'radius', 1), selection('edges', 'edges')); break;
      case 'chamfer': body.push(num('Distance', 'distance', 0.5), selection('edges', 'edges')); break;
      case 'shell': body.push(num('Wall thickness', 'thickness', 2), selection('faces', 'faces')); break;
      case 'box': body.push(vec3('Size', 'size', [20, 20, 10]), vec3('Position', 'position', [0, 0, 0]), choice('Position is', 'centered', [['false', 'The lowest corner'], ['xy', 'Centre of the bottom'], ['true', 'The centre']], String(f.centered === undefined ? false : f.centered)), ...op()); break;
      case 'cylinder': body.push(num('Radius', 'radius', 5), num('Height', 'height', 10), vec3('Base centre', 'position', [0, 0, 0]), choice('Axis', 'axis', [['Z', 'Z'], ['X', 'X'], ['Y', 'Y'], ['-Z', '−Z']], f.axis || 'Z'), ...op()); break;
      case 'sphere': body.push(num('Radius', 'radius', 5), vec3('Centre', 'position', [0, 0, 0]), ...op()); break;
      case 'linear_pattern': body.push(this.featurePicker(f, idx), choice('Direction', 'direction', [['X', 'X'], ['Y', 'Y'], ['Z', 'Z'], ['-X', '−X'], ['-Y', '−Y'], ['-Z', '−Z']], f.direction || 'X'), num('Count', 'count', 3), num('Spacing', 'spacing', 10),
        choice('Second direction', 'direction2', [['', 'None'], ['X', 'X'], ['Y', 'Y'], ['Z', 'Z']], f.direction2 || ''), f.direction2 ? [num('Count 2', 'count2', 2), num('Spacing 2', 'spacing2', 10)] : null); break;
      case 'circular_pattern': body.push(this.featurePicker(f, idx), choice('Axis', 'axis', [['Z', 'Z'], ['X', 'X'], ['Y', 'Y']], f.axis || 'Z'), vec3('Through the point', 'origin', [0, 0, 0]), num('Count', 'count', 6), num('Angle', 'angle', 360, '360 = evenly all around')); break;
      case 'mirror': body.push(choice('Plane', 'plane', [['YZ', 'YZ (left ↔ right)'], ['XZ', 'XZ (front ↔ back)'], ['XY', 'XY (top ↔ bottom)']], typeof f.plane === 'string' ? f.plane : 'YZ'), this.featurePicker(f, idx, 'Mirror these features (none: the whole part)')); break;
      case 'transform': body.push(h('label', { class: 'cad-field' }, h('span', {}, 'Part'), h('select', { onchange: (e) => set('body', e.target.value) }, parts.map((p) => h('option', { value: p, selected: p === (f.body || parts[parts.length - 1]) }, p)))),
        vec3('Move by', 'translate', [0, 0, 0]), num('Turn (degrees)', '_angle', (f.rotate && f.rotate.angle) || 0), choice('Around', '_axis', [['Z', 'Z'], ['X', 'X'], ['Y', 'Y']], (f.rotate && f.rotate.axis) || 'Z')); break;
      case 'boolean': body.push(choice('Operation', 'operation', [['add', 'Join'], ['cut', 'Subtract'], ['intersect', 'Intersect']], f.operation || 'add'),
        h('label', { class: 'cad-field' }, h('span', {}, 'Keep the part'), h('select', { onchange: (e) => set('body', e.target.value) }, parts.map((p) => h('option', { value: p, selected: p === f.body }, p)))),
        h('div', { class: 'cad-field' }, h('span', {}, 'With'), parts.filter((p) => p !== f.body).map((p) => h('label', { class: 'toggle-line small-text' }, h('input', { type: 'checkbox', checked: (f.tools || []).includes(p), onchange: (e) => set('tools', e.target.checked ? [...(f.tools || []), p] : (f.tools || []).filter((t) => t !== p)) }), ' ', p))),
        check('Keep the other parts too', 'keep')); break;
      case 'loft': body.push(h('div', { class: 'cad-field' }, h('span', {}, 'Through the sketches (in order)'), sketches.map((s) => h('label', { class: 'toggle-line small-text' }, h('input', { type: 'checkbox', checked: (f.sketches || []).includes(s.id), onchange: (e) => set('sketches', e.target.checked ? [...(f.sketches || []), s.id] : (f.sketches || []).filter((x) => x !== s.id)) }), ' ', featureLabel(s)))), check('Straight sides (ruled)', 'ruled'), ...op()); break;
      case 'import': body.push(h('p', { class: 'small-text' }, 'From ', h('code', {}, f.file || '')), vec3('Move by', 'position', [0, 0, 0]), ...op()); break;
      default: body.push(h('p', { class: 'muted small-text' }, 'Edit this feature in the model, or ask Mona.'));
    }
    // a few keys of the forms above stand for nested values: hole heads, the turn of a move
    for (const el of body.flat()) if (el && el.querySelectorAll) wireNested(el, f, (mutate) => this.change((m) => mutate(m.features[idx]), { keepSelection: true }));
    put(this.propsEl,
      h('div', { class: 'cad-props-head' }, icon((FEATURES[f.type] || ['', 'circle'])[1]),
        h('input', { type: 'text', class: 'cad-name', value: featureLabel(f), 'aria-label': 'Name', onchange: (e) => set('name', e.target.value.trim() || undefined) }),
        button('Close', { icon: 'close', iconOnly: true, kind: 'ghost small', onclick: () => this.select('') })),
      r.ok === false ? h('div', { class: 'cad-error small-text' }, icon('warning'), h('span', {}, r.error), button('Ask Mona to fix it', { kind: 'small', icon: 'ai', onclick: () => this.askMona(`The feature "${featureLabel(f)}" (${f.id}) fails: ${r.error}. Please fix it.`, true) })) : null,
      r.warning ? h('div', { class: 'cad-error small-text' }, icon('info'), h('span', {}, r.warning)) : null,
      h('div', { class: 'cad-props-section' }, ...body.flat().filter(Boolean)),
      h('div', { class: 'cad-props-foot row wrap' },
        button(f.suppressed ? 'Build it again' : 'Suppress', { kind: 'small', icon: f.suppressed ? 'eye' : 'eye-off', onclick: () => set('suppressed', !f.suppressed || undefined) }),
        button('Delete', { kind: 'small', icon: 'trash', onclick: () => this.deleteFeature(f.id) })));
  }

  featurePicker(f, idx, label = 'Repeat these features') {
    const list = this.model.features.slice(0, idx).filter((x) => ['extrude', 'revolve', 'hole', 'box', 'cylinder', 'sphere', 'loft', 'linear_pattern', 'circular_pattern', 'mirror'].includes(x.type));
    return h('div', { class: 'cad-field' }, h('span', {}, label), list.length ? list.map((x) => h('label', { class: 'toggle-line small-text' },
      h('input', { type: 'checkbox', checked: (f.features || []).includes(x.id), onchange: (e) => this.change((m) => { const g = m.features[idx]; g.features = e.target.checked ? [...(g.features || []), x.id] : (g.features || []).filter((y) => y !== x.id); if (!g.features.length) delete g.features; }, { keepSelection: true }) }),
      ' ', featureLabel(x))) : h('p', { class: 'muted small-text' }, 'No feature to repeat before this one.'));
  }

  selectionPanel() {
    const sel = this.selection;
    if (!sel.length) {
      return h('div', { class: 'cad-props-section' }, h('h3', {}, 'Nothing selected'),
        h('p', { class: 'muted small-text' }, 'Tap a feature in the list to change it, or tap the part: a face to sketch on it, edges to round or bevel them. Double-tap a flat face to start a sketch on it.'),
        h('p', { class: 'muted small-text' }, 'Mona can build and change the part: open Mona and describe what you need, or send a photo of a hand sketch.'));
    }
    const faces = sel.filter((s) => s.kind === 'face'), edges = sel.filter((s) => s.kind === 'edge');
    const p = sel[sel.length - 1].point.map((v) => fmt(v, 3)).join(', ');
    return h('div', { class: 'cad-props-section' },
      h('h3', {}, [faces.length ? `${faces.length} face${faces.length > 1 ? 's' : ''}` : '', edges.length ? `${edges.length} edge${edges.length > 1 ? 's' : ''}` : ''].filter(Boolean).join(', ')),
      h('p', { class: 'muted small-text' }, `On ${sel[0].body}, at ${p}`),
      h('div', { class: 'cad-actions' },
        faces.length === 1 ? button('Sketch on this face', { icon: 'pen', kind: 'primary small', onclick: () => this.newSketch({ face: { near: faces[0].point.map((v) => +v.toFixed(4)) }, body: faces[0].body }) }) : null,
        edges.length ? button('Fillet', { icon: 'fillet', kind: 'small', onclick: () => this.addFeature('fillet') }) : null,
        edges.length ? button('Chamfer', { icon: 'chamfer', kind: 'small', onclick: () => this.addFeature('chamfer') }) : null,
        faces.length ? button('Shell (open these faces)', { icon: 'shell', kind: 'small', onclick: () => this.addFeature('shell') }) : null,
        button('Ask Mona about this', { icon: 'ai', kind: 'small', onclick: () => this.askMona(`About the ${sel.map((s) => s.kind + ' at [' + s.point.map((v) => fmt(v, 3)).join(', ') + '] of ' + s.body).join('; ')}: `, false) })));
  }

  pickFacePlane(id) {
    this.pickMode = 'face';
    this.pickHint = 'Tap the flat face to sketch on';
    this.renderInfo();
    this.pickResolve = (hit) => this.change((m) => { const f = m.features.find((x) => x.id === id); f.plane = { face: { near: hit.point.map((v) => +v.toFixed(4)) }, ...(hit.body ? { body: hit.body } : {}) }; }, { keepSelection: true });
  }

  // ================================================================== sketches
  async newSketch(plane = null) {
    if (this.sketcher) return;
    if (!plane) {
      plane = await new Promise((resolve) => {
        const anchor = this.toolsEl.querySelector('.cad-tool') || this.toolsEl;
        menu(anchor, [
          { label: PLANES.XY.label, onclick: () => resolve('XY') },
          { label: PLANES.XZ.label, onclick: () => resolve('XZ') },
          { label: PLANES.YZ.label, onclick: () => resolve('YZ') },
          this.result && this.result.bodies.length ? { label: 'A flat face of the part…', onclick: () => resolve('face') } : null,
        ]);
      });
      if (plane === 'face') {
        plane = await new Promise((resolve) => { this.pickMode = 'face'; this.pickHint = 'Tap the flat face to sketch on'; this.renderInfo(); this.pickResolve = resolve; });
        if (!plane) return;
        plane = { face: { near: plane.point.map((v) => +v.toFixed(4)) }, body: plane.body };
      }
    }
    const f = { id: newId(this.model, 's'), type: 'sketch', plane: plane.face ? { face: plane.face, ...(plane.body ? { body: plane.body } : {}) } : plane, entities: [], constraints: [] };
    this.insert(f);
    await this.editSketch(f.id);
  }

  async editSketch(id) {
    if (this.sketcher) return;
    const idx = this.model.features.findIndex((x) => x.id === id);
    const f = this.model.features[idx];
    if (!f) return;
    this.select(id);
    // the plane: the main ones are known here; a face's needs the part as it is before this sketch
    let fr;
    if (!f.plane || typeof f.plane === 'string') {
      const p = PLANES[{ top: 'XY', front: 'XZ', right: 'YZ' }[f.plane] || f.plane || 'XY'] || PLANES.XY;
      fr = frame(p.origin, p.xDir, p.normal);
      let off = 0;
      try { off = value(f.offset === undefined ? 0 : f.offset, evalVars(this.model).values); } catch {}
      fr.origin = fr.origin.map((v, i) => v + off * fr.normal[i]);
    } else {
      await this.waitBuild();
      const s = this.result && this.result.sketches[id];
      if (!s) { toast('The face of this sketch was not found: pick another one in Properties', 'error'); return; }
      fr = s.frame;
    }
    // the part as it was before this sketch, drawn faintly behind
    const rollback = this.model.rollback;
    const { Sketcher } = await import('./cad/sketcher.js');
    this.page.classList.add('sketching');
    if (tablet()) {                                       // the whole width to draw on; the panels come back with Done
      this.panelsBefore = { treeOpen: this.sizes.treeOpen, propsOpen: this.sizes.propsOpen };
      Object.assign(this.sizes, { treeOpen: false, propsOpen: false });
      this.applySizes(); this.renderTop();
    } else if (!this.sizes.propsOpen && !phone()) this.toggle('propsOpen', true);
    this.sketchStart = JSON.stringify(f);
    this.sketcher = new Sketcher(this.viewer, this.viewHost, this.propsEl, {
      feature: f, frame: fr, vars: evalVars(this.model).values,
      onChange: () => {},
      onDone: (sketch) => this.endSketch(id, sketch, rollback),
    });
    put(this.infoEl, h('span', { class: 'muted' }, `Sketch on ${typeof f.plane === 'string' ? (PLANES[f.plane] || {}).label || f.plane : 'a face'}` + (touch() ? '. The pencil draws, fingers move and zoom. Press Done when it is finished.' : ' — Done or Enter to finish, Esc to stop a line.')));
    this.viewer.setSketches([]);
  }

  async endSketch(id, sketch, rollback) {
    const s = this.sketcher;
    this.sketcher = null;
    if (s) s.destroy();
    this.page.classList.remove('sketching');
    if (this.panelsBefore) { Object.assign(this.sizes, this.panelsBefore); this.panelsBefore = null; this.applySizes(); }
    const wasEmpty = this.sketchStart && !(JSON.parse(this.sketchStart).entities || []).length;
    if (wasEmpty && (!sketch || !sketch.entities.length)) {
      // a new sketch left empty: it goes
      this.change((m) => { m.features = m.features.filter((x) => x.id !== id); });
    } else if (sketch) this.change((m) => { const i = m.features.findIndex((x) => x.id === id); if (i >= 0) m.features[i] = { ...m.features[i], entities: sketch.entities, constraints: sketch.constraints }; m.rollback = rollback; }, { keepSelection: true });
    this.renderAll();
    this.rebuild();
    if (this.viewer) this.viewer.view('iso');
  }

  waitBuild() {
    return new Promise((resolve) => {
      const tick = () => (this.buildPending || this.buildRunning || this.building ? setTimeout(tick, 100) : resolve());
      tick();
    });
  }

  // ================================================================== importing and exporting
  async importInto() {
    const files = await pickFiles('.step,.stp,.stl', false);
    if (!files.length) return;
    const f = files[0];
    try {
      const r = await api.request('POST', `${B}/file${qs({ project: this.project, file: 'imports/' + f.name })}`, f);
      delete this.files[r.file];
      this.insert({ id: newId(this.model, 'i'), type: 'import', name: f.name.replace(/\.[^.]+$/, ''), file: r.file, operation: 'new', body: f.name.replace(/\.[^.]+$/, '') });
    } catch (e) { toast(e.message, 'error'); }
  }

  async exportAs(format, parts = null) {
    if (!this.result || !this.result.bodies.length) { toast('There is no part to export yet'); return; }
    const name = (this.model.title || this.project) + (parts && parts.length === 1 ? ' - ' + parts[0] : '') + '.' + format;
    const mime = { step: 'model/step', stl: 'model/stl', obj: 'model/obj' }[format];
    try {
      await saveAs(name, mime, async () => {
        await this.waitBuild();
        const r = await this.call('export', { format, bodies: parts });
        return r.blob;
      }, { pickFirst: true });
    } catch (e) { toast(e.message, 'error'); }
  }

  // ================================================================== Mona
  async startChat() {
    if (!this.chatHost || !this.project) return;
    try { if (!this.chatId) this.chatId = (await api.post('/api/v1/docs/chat', { kind: 'cad', path: this.project })).id; }
    catch (e) { put(this.chatHost, h('p', { class: 'muted pad' }, e.message)); return; }
    if (!this.chatView) {
      this.chatView = new ChatView(this.state, { menuButton: () => h('span'), openChat: (id) => { location.hash = '#/chat/' + id; },
        newChat: () => { location.hash = '#/chat'; }, refreshList: () => {}, context: () => this.contextText(), noAutoFocus: true });
    }
    clear(this.chatHost);
    await this.chatView.mount(this.chatHost, this.chatId);
  }

  contextText() {
    const f = this.model && this.model.features.find((x) => x.id === this.current);
    const errs = this.result ? this.result.features.filter((r) => !r.ok).map((r) => `${r.id}: ${r.error}`) : [];
    return `[CAD page] Project folder: ${this.folder}\nModel: ${this.folder}/model.json` + (f ? `\nSelected feature: ${f.id} (${featureLabel(f)})` : '') +
      (this.selection.length ? `\nPicked on the part: ${this.selection.map((s) => `${s.kind} near [${s.point.map((v) => fmt(v, 3)).join(', ')}] of ${s.body}`).join('; ')}` : '') +
      (errs.length ? `\nFeatures that fail: ${errs.join('; ')}` : '');
  }

  // open Mona's pane, with a question (and pictures) ready or sent
  async askMona(text = '', send = true) {
    const pending = this.pendingAsk || { files: [], text };
    this.pendingAsk = null;
    if (!this.sizes.chatOpen) { this.sizes.chatOpen = true; if (phone()) { this.sizes.treeOpen = false; this.sizes.propsOpen = false; } store(SIZES, this.sizes); this.applySizes(); this.renderTop(); }
    await this.startChat();
    if (!this.chatView) return;
    if (pending.files && pending.files.length) this.chatView.addFiles(pending.files);
    this.chatView.prefill(pending.text || text, pending.text ? true : send);
  }
}

// ---------------------------------------------------------------- helpers
const EDGE_PRESETS = [
  ['All edges', 'all'], ['Vertical edges (along Z)', { direction: 'Z' }], ['Top edges', { side: '+Z' }], ['Bottom edges', { side: '-Z' }],
  ['Edges along X', { direction: 'X' }], ['Edges along Y', { direction: 'Y' }], ['Round edges (circles)', { type: 'circle' }], ['Straight edges', { type: 'line' }],
];
const FACE_PRESETS = [['Top face', { side: '+Z' }], ['Bottom face', { side: '-Z' }], ['Front face', { side: '-Y' }], ['Back face', { side: '+Y' }], ['Right face', { side: '+X' }], ['Left face', { side: '-X' }]];

export function describeSelection(sel) {
  if (sel === undefined || sel === 'all') return 'All';
  const one = (s) => {
    if (typeof s === 'string') return s;
    if (s.near) return 'picked at ' + s.near.map((v) => fmt(+v, 2)).join(', ');
    const parts = [];
    if (s.direction) parts.push('along ' + s.direction);
    if (s.facing) parts.push('facing ' + s.facing);
    if (s.side) parts.push({ '+Z': 'top', '-Z': 'bottom', '+X': 'right', '-X': 'left', '+Y': 'back', '-Y': 'front' }[String(s.side).toUpperCase()] || s.side);
    if (s.type) parts.push(s.type);
    if (s.radius !== undefined) parts.push('radius ' + s.radius);
    if (s.length !== undefined) parts.push('length ' + s.length);
    if (s.at) parts.push('at ' + Object.entries(s.at).map(([k, v]) => `${k} = ${v}`).join(', '));
    if (s.within) parts.push('inside a box');
    if (s.any) parts.push('any of ' + s.any.length);
    if (s.not) parts.push('except ' + one(s.not));
    return parts.join(', ') || JSON.stringify(s);
  };
  return Array.isArray(sel) ? (sel.every((s) => s && s.near) ? `${sel.length} picked` : sel.map(one).join('; ')) : one(sel);
}

// the form keys that stand for nested values (hole heads, the turn of a move)
function wireNested(el, f, change) {
  for (const sel of el.querySelectorAll('select, input')) {
    const label = sel.getAttribute('aria-label') || (sel.closest('label') && sel.closest('label').firstChild && sel.closest('label').firstChild.textContent) || '';
    const map = {
      Head: (v) => change((g) => { delete g.counterbore; delete g.countersink; delete g._head; if (v === 'cbore') { const s = HOLES[g.size] || HOLES.M3; g.counterbore = { diameter: s.cbore, depth: s.cdepth }; } if (v === 'csink') { const s = HOLES[g.size] || HOLES.M3; g.countersink = { diameter: s.head * 1.1 > 0 ? +(s.head * 1.1).toFixed(2) : 6, angle: 90 }; } }),
      'Counterbore diameter': (v) => change((g) => { g.counterbore.diameter = asValue(v); delete g._cbd; }),
      'Counterbore depth': (v) => change((g) => { g.counterbore.depth = asValue(v); delete g._cbh; }),
      'Countersink diameter': (v) => change((g) => { g.countersink.diameter = asValue(v); delete g._csd; }),
      'Countersink angle': (v) => change((g) => { g.countersink.angle = asValue(v); delete g._csa; }),
      'Turn (degrees)': (v) => change((g) => { delete g._angle; const a = asValue(v); if (!a) delete g.rotate; else g.rotate = { ...(g.rotate || { axis: 'Z', origin: [0, 0, 0] }), angle: a }; }),
      Around: (v) => change((g) => { delete g._axis; if (g.rotate) g.rotate.axis = v; }),
    }[label.trim()];
    if (!map) continue;
    sel.addEventListener('change', (e) => { e.stopImmediatePropagation(); map(e.target.value); }, { capture: true });
  }
}

// a variable renamed: every formula that uses it follows
function renameVariable(model, from, to) {
  const re = new RegExp(`\\b${from.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'g');
  const walk = (v) => {
    if (typeof v === 'string') return v.replace(re, to);
    if (Array.isArray(v)) return v.map(walk);
    if (v && typeof v === 'object') { const o = {}; for (const [k, x] of Object.entries(v)) o[k] = ['id', 'type', 'name', 'file', 'body', 'sketch', 'a', 'b', 'about'].includes(k) ? x : walk(x); return o; }
    return v;
  };
  model.features = model.features.map(walk);
  model.variables = model.variables.map((x) => ({ ...x, value: walk(x.value) }));
}
