// 0.13: the Code page, a light editor in the spirit of VS Code. On the left the folder's files (and what Mona
// changed, waiting for review); in the middle tabs, the editor and below it the output and a terminal; on the right
// Mona, working in the same folder. Mona's changes show live, the new lines in green and the old in red, each
// change accepted or rejected on its own. Run starts the open file in the folder's .venv; when it fails, one click
// asks Mona to look at the error.
import { api } from './api.js';
import { h, icon, button, clear, toast, notice, menu, dialog, confirmDialog, promptDialog, put } from './ui.js';
import { Editor } from './editor.js';
import { highlightLines, languageOf } from './highlight.js';
import { renderPreview, codeSource, previewKind, documentMarkdown, kindIcon, download } from './preview.js';
import { ChatView } from './chat.js';
import { Home, locationField } from './home.js';

const LAST = 'mona-code-folder';
const SIZES = 'mona-code-sizes';
const ANSI = /\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07/g;
const TEXT_PREVIEW = ['markdown', 'html'];

function store(key, value) { try { localStorage.setItem(key, typeof value === 'string' ? value : JSON.stringify(value)); } catch {} }
function load(key, json = false) {
  try { const v = localStorage.getItem(key); return json ? JSON.parse(v || 'null') : (v || ''); } catch { return json ? null : ''; }
}
const q = (folder, extra = {}) => '?' + new URLSearchParams({ folder, ...extra }).toString();
// close the dialog that holds `el` (ui.js dialogs close through their own Close button)
const closeOf = (el) => () => { const o = el.closest('.overlay'); if (o) o.querySelector('.dialog-head button').click(); };
const baseName = (p) => String(p || '').split(/[\\/]/).filter(Boolean).pop() || p;

export class CodeView {
  constructor(state, hooks) {
    this.state = state;
    this.hooks = hooks;
    this.folder = '';
    this.info = null;
    this.tabs = [];                 // {path, name, kind: 'text'|'view', text, saved, mtime, readOnly, line, review, split}
    this.active = '';
    this.expanded = new Set(['']);
    this.dirs = {};
    this.changes = [];
    this.venvSaid = new Set();                          // folders already told they have no .venv (this session)
    this.jobs = {};
    this.runJob = '';
    this.termJob = '';
    this.termCwd = '';
    this.termHistory = load('mona-code-history', true) || [];
    this.histPos = -1;
    this.panelTab = 'output';
    this.sideTab = 'files';
    this.extraContext = '';
    this.early = {};
    this.sizes = Object.assign({ side: 250, chat: 380, panel: 220, panelOpen: true, chatOpen: true, sideOpen: true }, load(SIZES, true) || {});
    if (window.matchMedia && window.matchMedia('(max-width: 760px), (max-height: 500px) and (orientation: landscape) and (max-width: 1000px)').matches) {    // a phone: the editor first
      this.sizes.sideOpen = false;
      this.sizes.chatOpen = false;
    }
    // 0.23.2: turning a phone or tablet across the phone width closes the side panels (phone) or brings back the
    // ones you had open (tablet, computer), so a page never ends up covered by its own panels after a rotation
    if (window.matchMedia) window.matchMedia('(max-width: 760px), (max-height: 500px) and (orientation: landscape) and (max-width: 1000px)').addEventListener('change', (e) => this.phoneChanged(e.matches));
  }

  conf() { return this.state.settings || {}; }

  // ------------------------------------------------------------ mounting
  async mount(container) {
    this.container = container;
    this.shell();
    let overview;
    try { overview = await api.get('/api/v1/code'); } catch (e) { this.message(e.message); return; }
    this.overview = overview;
    this.mounted(overview);
  }

  // the editor's frame (top bar and main area); the start screen replaces it, opening a folder brings it back
  shell() {
    if (this.page && this.page.isConnected && this.page.classList.contains('code-page')) return;
    clear(this.container);
    this.titleEl = h('h1', {}, 'Code');
    this.subEl = h('div', { class: 'sub' });
    this.actionsEl = h('div', { class: 'row code-actions' });
    this.backEl = button('All folders and projects', { icon: 'arrow-left', iconOnly: true, kind: 'ghost back-btn', onclick: () => this.goHome() });
    const top = h('div', { class: 'topbar' }, this.hooks.menuButton(), this.backEl, h('div', { class: 'titles' }, this.titleEl, this.subEl), this.actionsEl);
    this.mainEl = h('div', { class: 'code-main' });
    this.page = h('div', { class: 'code-page' }, top, this.mainEl);
    this.container.append(this.page);
  }

  async mounted(overview) {
    if (!overview.allowed) {
      // 0.13.2: the way to turn it on, on a desktop engine and on a server
      put(this.mainEl, h('div', { class: 'empty' }, icon('code'), h('h2', {}, 'Code'),
        h('p', {}, 'The Code page runs programs and changes files on the computer where Mona\'s engine runs, so it ' +
          'is off for paired devices until you allow it there:'),
        h('p', {}, h('strong', {}, 'Mona on your PC: '), 'Settings › Code › Use from paired devices, on that PC.'),
        h('p', {}, h('strong', {}, 'Mona on a server: '), 'run once on the server ', h('code', {}, 'agent-hub code allow'),
          ' (Docker: ', h('code', {}, 'docker compose exec agent-hub agent-hub code allow'), ').'),
        h('p', { class: 'muted small-text' }, 'Then reload this page.')));
      return;
    }
    if (this.pending) {                      // 0.27: a project chat switched to Code: its folder, the same chat beside it
      const { folder, chat } = this.pending;
      this.pending = null;
      this.forceHome = false;
      await this.openWith(folder, chat);
      return;
    }
    const wanted = this.forceHome ? '' : (this.folder || load(LAST));
    this.forceHome = false;
    if (wanted && (overview.folders.some((f) => f.path === wanted) || overview.projects.some((p) => p.path === wanted) ||
        (overview.host_folders || []).some((f) => f.path === wanted))) {
      await this.openFolder(wanted, true);
    } else this.welcome();
  }

  message(text) {
    this.shell();
    put(this.mainEl, h('div', { class: 'empty' }, icon('code'), h('h2', {}, 'Code'), h('p', {}, text)));
  }

  // 0.20: back to the list of folders and projects, from anywhere in the Code page
  async goHome() {
    this.forceHome = false;
    if (this.folder) { try { await this.save(); } catch {} }
    try { this.overview = await api.get('/api/v1/code'); } catch {}
    this.welcome();
  }

  // ------------------------------------------------------------ no folder yet
  // 0.24: the start screen of Code, like the Posters page: ways to start at the top, then your folders as cards
  // with a preview (their files, languages, git branch). LaTeX has its own page again.
  welcome() {
    this.folder = '';
    store(LAST, '');                                     // coming back to Code shows this list, not the last folder
    if (this.hooks.changed) this.hooks.changed();
    const ov = this.overview || { folders: [], projects: [] };
    const pathInput = h('input', { type: 'text', placeholder: (ov.home || '~') + '/my-project', 'aria-label': 'Folder path' });
    const openTyped = () => pathInput.value.trim() && this.openFolder(pathInput.value.trim());
    pathInput.addEventListener('keydown', (e) => { if (e.key === 'Enter') openTyped(); });
    const items = [...ov.folders.map((f) => ({ ...f, kind: 'folder' })),
      ...ov.projects.filter((p) => !ov.folders.some((f) => f.path === p.path)).map((p) => ({ path: p.path, name: p.name, kind: 'project' }))];
    const linked = hostFolderGroups(ov, (f) => this.openFolder(f.path));
    const home = new Home({
      title: 'Code', sub: 'Edit, run and improve code with Mona: you see every change and accept or reject it.',
      menuButton: this.hooks.menuButton,
      choices: [
        { title: 'Open a folder', text: 'Browse the folders of the computer where Mona runs.', icon: 'folder-open', plus: false, onclick: () => this.browse() },
        { title: 'New folder', text: 'Start a new project in an empty folder (in your default folder, or where you choose).', icon: 'plus', onclick: () => this.newFolder() },
      ],
      afterChoices: h('div', { class: 'row code-path-row' }, pathInput, button('Open', { onclick: openTyped })),
      heading: 'Folders', items, sortKey: 'mona-code-sort',
      sorts: [['recent', 'Last opened', (x, y) => (y.opened || 0) - (x.opened || 0)], ['name', 'Name', (x, y) => String(x.name).localeCompare(String(y.name))]],
      search: (f) => f.name + ' ' + f.path,
      empty: { icon: 'code', title: 'No folder yet.', text: 'Open a folder above: Mona keeps it here for next time.' },
      card: (f) => ({
        title: f.name || baseName(f.path), icon: 'folder', tip: f.path,
        meta: f.kind === 'project' ? 'Mona project · ' + f.path : f.path, changed: f.opened || 0,
        thumb: async (box) => {
          const p = await api.get('/api/v1/code/peek' + q(f.path));
          put(box, h('div', { class: 'code-peek' },
            h('div', { class: 'code-peek-files' }, p.files.slice(0, 8).map((e) => h('div', { class: 'code-peek-file' }, icon(e.dir ? 'folder' : 'file'), h('span', {}, e.name))),
              p.count > 8 ? h('div', { class: 'muted small-text' }, `+ ${p.count - 8} more`) : null),
            h('div', { class: 'code-peek-tags' }, p.branch ? h('span', { class: 'chip small' }, icon('branch'), p.branch) : null,
              p.languages.map((l) => h('span', { class: 'chip small' }, l)))));
        },
        open: () => this.openFolder(f.path),
        menu: f.kind === 'folder' ? (anchor) => menu(anchor, [
          { label: 'Open', icon: 'folder-open', onclick: () => this.openFolder(f.path) },
          { label: 'Remove from this list', icon: 'close', onclick: async () => { await api.del('/api/v1/code/recent' + q('', { path: f.path })).catch(() => {}); this.goHome(); } },
        ]) : null,
      }),
      after: linked.length ? [h('div', { class: 'poster-head' }, h('h2', {}, 'Linked applications')), ...linked] : [],
    });
    home.render(this.container);
    home.el.classList.add('code-welcome');               // the name hosts and tests know the start screen by
    this.page = home.el;
  }

  async newFolder() {
    let root = '';
    try { root = ((await api.get('/api/v1/docs/settings')) || {}).documents_home || ''; } catch {}
    const name = h('input', { type: 'text', placeholder: 'my-project', 'aria-label': 'Folder name' });
    const where = locationField(root ? root + '/Code' : '');
    const ok = await dialog('New folder', h('div', { class: 'form' }, h('label', { class: 'field' }, h('span', {}, 'Name'), name),
      h('label', { class: 'field' }, h('span', {}, 'Location'), where.el)), [{ label: 'Cancel' }, { label: 'Create', kind: 'primary', value: () => 'ok' }]);
    if (ok !== 'ok' || !name.value.trim()) return;
    const base = where.value().replace(/[\\/]+$/, '');
    try {
      const r = await api.post('/api/v1/code/mkdir', { path: base + '/' + name.value.trim() });
      await this.openFolder(r.path);
    } catch (e) { toast(e.message, 'error'); }
  }

  async browse(start = '') {
    let at = start || (this.folder ? this.folder : '');
    const list = h('div', { class: 'browse-list' });
    const where = h('div', { class: 'browse-path small-text' });
    const show = async (path) => {
      try {
        const r = await api.get('/api/v1/code/browse?path=' + encodeURIComponent(path || ''));
        at = r.path;
        where.textContent = r.path;
        put(list, r.parent ? h('button', { type: 'button', class: 'browse-item', onclick: () => show(r.parent) }, icon('arrow-left'), '..') : null,
          ...r.folders.map((f) => h('button', { type: 'button', class: 'browse-item', ondblclick: () => choose(f.path), onclick: () => show(f.path) },
            icon('folder'), f.name)));
      } catch (e) { toast(e.message, 'error'); }
    };
    const body = h('div', { class: 'browse' }, where, list);
    const close = closeOf(body);
    const choose = (path) => { close(); this.openFolder(path); };
    dialog('Open a folder', body, [{ label: 'Cancel' },
      { label: 'Open this folder', kind: 'primary', value: () => { this.openFolder(at); return 'open'; } }]);
    show(at);
  }

  // 0.27: open a folder with a chat that already exists (Chat · Code in a project's message box)
  async openWith(folder, chatId) {
    this.wantedChat = chatId || '';
    if (chatId && !this.sizes.chatOpen) { this.sizes.chatOpen = true; }
    await this.openFolder(folder);
    this.wantedChat = '';
    if (this.folder && chatId && this.chatId !== chatId) { this.chatId = chatId; await this.startChat(); }
  }

  // ------------------------------------------------------------ a folder is open
  async openFolder(path, quiet = false) {
    this.shell();
    let info;
    try {
      info = await api.post('/api/v1/code/open', { path });
    } catch (e) {
      try { info = await api.get('/api/v1/code/folder' + q(path)); }          // a Mona project's folder
      catch { if (!quiet) toast(e.message, 'error'); this.welcome(); return; }
    }
    if (this.folder !== info.path) {
      this.tabs = [];
      this.active = '';
      this.dirs = {};
      this.expanded = new Set(['']);
      this.chatId = this.wantedChat || '';
      this.termCwd = info.path;
    }
    this.folder = info.path;
    this.info = info;
    store(LAST, this.folder);
    api.get('/api/v1/code').then((ov) => { this.overview = ov; if (this.hooks.changed) this.hooks.changed(); }).catch(() => {});
    this.layout();
    await this.loadDir('');
    this.renderTree();
    this.renderTop();
    const remembered = info.tabs || {};
    for (const p of (remembered.open || []).slice(0, 12)) if (!this.tabs.some((t) => t.path === p)) await this.openFile(p, { background: true, quiet: true });
    if (remembered.active && this.tabs.some((t) => t.path === remembered.active)) this.activate(remembered.active);
    else if (this.tabs.length) this.activate(this.tabs[0].path);
    else this.renderEditor();
    this.refreshChanges();
    await this.restoreDrafts();
    await this.refreshJobs();
    this.showLastRun();
    this.startChat();
    this.watch();
  }

  // 0.13.2: the last program run in this folder (from any device), with its output; still running: it goes on here
  async showLastRun() {
    const runs = Object.values(this.jobs).filter((j) => j.folder === this.folder && j.kind !== 'terminal')
      .sort((a, b) => b.started - a.started);
    if (!runs.length) return;
    let job;
    try { job = await api.get(`/api/v1/code/jobs/${runs[0].id}`); } catch { return; }
    this.runJob = job.id;
    clear(this.outputEl);
    appendOut(this.outputEl, 'cmd', `${job.state === 'running' ? 'Running' : 'Ran'} ${job.title}\n`, this.linker());
    for (const o of job.output || []) appendOut(this.outputEl, o.stream, o.text, this.linker());
    if (job.state === 'running') { this.inputRow.hidden = false; this.buildInputRow(); this.renderTop(); return; }
    if (this.endedJobs) this.endedJobs.delete(job.id);         // drawn again in this (new) output area
    this.jobEnded(job);
  }

  layout() {
    this.sideEl = h('aside', { class: 'code-side' });
    this.tabsEl = h('div', { class: 'code-tabs', role: 'tablist' });
    this.barEl = h('div', { class: 'code-bar' });
    this.editorHost = h('div', { class: 'code-editor' });
    this.panelTabsEl = h('div', { class: 'panel-tabs' });
    this.outputEl = h('div', { class: 'console', role: 'log', 'aria-label': 'Program output' });
    this.inputRow = h('div', { class: 'console-input', hidden: true });
    this.termEl = h('div', { class: 'console terminal', role: 'log', 'aria-label': 'Terminal' });
    this.termRow = h('div', { class: 'console-input' });
    this.panelBody = h('div', { class: 'panel-body' });
    this.panelEl = h('div', { class: 'code-panel' }, this.panelTabsEl, this.panelBody);
    this.statusEl = h('div', { class: 'code-status small-text' });
    const center = h('div', { class: 'code-center' }, this.tabsEl, this.barEl, this.editorHost,
      this.resizer('panel', 'row'), this.panelEl, this.statusEl);
    this.chatHost = h('div', { class: 'code-chat-body' });
    this.chatPane = h('aside', { class: 'code-chat' }, h('div', { class: 'code-chat-head' }, h('strong', {}, 'Mona'),
      h('span', { class: 'muted small-text grow' }, 'works in this folder'),
      button('Open in Chats', { icon: 'chat', iconOnly: true, kind: 'ghost small', onclick: () => this.chatId && (location.hash = '#/chat/' + this.chatId) }),
      button('Hide', { icon: 'close', iconOnly: true, kind: 'ghost small', onclick: () => this.toggle('chatOpen') })), this.chatHost);
    put(this.mainEl, this.sideEl, this.resizer('side', 'col'), center, this.resizer('chat', 'col'), this.chatPane);
    this.applySizes();
    if (!this.editor) {
      const c = this.conf();
      this.editor = new Editor({ tabSize: c.code_tab_size || 4, wrap: c.code_wrap !== false, fontSize: c.code_font_size || 13,
        onChange: (text) => this.edited(text), onSave: () => this.save(), onCursor: (cur) => this.renderStatus(cur) });
    }
    this.buildPanel();
  }

  phoneChanged(isPhone) {
    const saved = load(SIZES, true) || {};
    for (const k of ['sideOpen', 'chatOpen']) this.sizes[k] = isPhone ? false : (k in saved ? saved[k] : { sideOpen: true, chatOpen: true }[k]);
    if (!this.mainEl || !this.mainEl.isConnected) return;
    this.applySizes();
    if (this.renderTop) this.renderTop();
    if (this.editor) requestAnimationFrame(() => this.editor.fit && this.editor.fit());
  }

  applySizes() {
    const s = this.sizes;
    this.mainEl.style.setProperty('--side-w', s.side + 'px');
    this.mainEl.style.setProperty('--chat-w', s.chat + 'px');
    this.mainEl.style.setProperty('--panel-h', s.panel + 'px');
    this.mainEl.classList.toggle('no-panel', !s.panelOpen);
    this.mainEl.classList.toggle('no-chat', !s.chatOpen);
    this.mainEl.classList.toggle('no-side', !s.sideOpen);
  }

  toggle(key) {
    this.sizes[key] = !this.sizes[key];
    store(SIZES, this.sizes);
    this.applySizes();
    if (this.editor) requestAnimationFrame(() => this.editor.fit());
    this.renderTop();
  }

  resizer(which, dir) {
    const r = h('div', { class: `resizer ${dir} r-${which}`, role: 'separator', 'aria-orientation': dir === 'col' ? 'vertical' : 'horizontal' });
    r.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      r.setPointerCapture(e.pointerId);
      const start = dir === 'col' ? e.clientX : e.clientY;
      const was = this.sizes[which];
      const move = (ev) => {
        const d = (dir === 'col' ? ev.clientX : ev.clientY) - start;
        const v = which === 'side' ? was + d : was - d;
        this.sizes[which] = Math.max(which === 'panel' ? 80 : 160, Math.min(which === 'panel' ? 700 : 760, v));
        this.applySizes();
      };
      const up = () => { r.removeEventListener('pointermove', move); r.removeEventListener('pointerup', up); store(SIZES, this.sizes); if (this.editor) this.editor.fit(); };
      r.addEventListener('pointermove', move);
      r.addEventListener('pointerup', up);
    });
    return r;
  }

  // ------------------------------------------------------------ top bar
  renderTop() {
    if (!this.folder) return;
    const py = (this.info && this.info.python) || {};
    this.backEl.hidden = false;
    this.titleEl.textContent = baseName(this.folder);
    this.titleEl.title = this.folder;
    const pending = this.changes.length;
    put(this.subEl,
      h('span', { class: 'muted small-text code-folder-path', title: this.folder }, this.folder),
      py.venv ? h('button', { type: 'button', class: 'pill', title: py.python, onclick: () => this.packages() },
        `${py.venv}${py.version ? ' · Python ' + py.version : ''}`) : null,
      pending ? h('button', { type: 'button', class: 'pill review-pill', onclick: () => { this.sideTab = 'changes'; this.renderTree(); } },
        icon('merge'), `${pending} file${pending > 1 ? 's' : ''} changed by Mona`) : null);
    // 0.20.1: a folder of Python code without a virtual environment: said once, as a notice that leaves by itself
    // (a folder of notes or LaTeX is not asked for one)
    if (!py.venv && py.has_python && !this.venvSaid.has(this.folder)) {
      this.venvSaid.add(this.folder);
      notice('This folder has no virtual environment yet.', { label: 'Create .venv', onclick: () => this.createVenv(),
        detail: 'Run and Packages use the folder\'s own environment (.venv). Without one they use the Python of the computer where Mona runs.' });
    }
    const running = this.runJob && this.jobs[this.runJob] && this.jobs[this.runJob].state === 'running';
    const runBtn = button(running ? 'Running…' : 'Run', { kind: 'primary', icon: 'run', onclick: () => this.run() });
    runBtn.title = 'Run the open file (F5)' + (this.info && this.info.run_command ? ` · run command: ${this.info.run_command}` : '');
    const toggle = (key, label, ic) => button((this.sizes[key] ? 'Hide ' : 'Show ') + label, { icon: ic, iconOnly: true,
      kind: this.sizes[key] ? 'ghost active' : 'ghost', onclick: () => this.toggle(key) });
    put(this.actionsEl,
      h('span', { class: 'split-btn' }, runBtn,
        button('Run options', { icon: 'chevron-down', iconOnly: true, kind: 'primary', onclick: (e) => this.runMenu(e.currentTarget) })),
      running ? button('Stop', { icon: 'stop', kind: 'danger', onclick: () => this.stop(this.runJob) }) : null,
      button('Packages', { icon: 'download', kind: 'tool', onclick: () => this.packages() }),
      button('Format', { icon: 'sparkle', kind: 'tool', title: 'Format the open file', onclick: () => this.format() }),
      h('span', { class: 'tool-group', role: 'group', 'aria-label': 'Panes' },
        toggle('sideOpen', 'the files', 'sidebar'), toggle('panelOpen', 'the output (Ctrl+`)', 'layout-single'), toggle('chatOpen', 'Mona', 'chat')),
      button('More', { icon: 'more', iconOnly: true, kind: 'ghost', onclick: (e) => this.moreMenu(e.currentTarget) }));
  }

  moreMenu(anchor) {
    menu(anchor, [
      { label: 'Open another folder…', icon: 'folder-open', onclick: () => this.browse() },
      { label: 'All folders and projects', icon: 'history', onclick: () => this.goHome() },
      '-',
      { label: 'Go to file… (Ctrl+P)', icon: 'search', onclick: () => this.quickOpen() },
      { label: 'Search in the folder (Ctrl+Shift+F)', icon: 'search', onclick: () => { this.sideTab = 'search'; this.renderTree(); } },
      { label: this.sizes.sideOpen ? 'Hide the file list' : 'Show the file list', icon: 'sidebar', onclick: () => this.toggle('sideOpen') },
      '-',
      { label: 'Code settings', icon: 'settings', onclick: () => { location.hash = '#/settings/code'; } },
    ]);
  }

  runMenu(anchor) {
    const cmd = (this.info && this.info.run_command) || '';
    menu(anchor, [
      { label: 'Run the open file', icon: 'run', hint: 'F5', onclick: () => this.run(true) },
      { label: cmd ? `Run: ${cmd}` : 'Set a run command for this folder…', icon: 'prompt', onclick: () => (cmd ? this.run(false, cmd) : this.setRunCommand()) },
      cmd ? { label: 'Change the run command…', icon: 'edit', onclick: () => this.setRunCommand() } : null,
      '-',
      { label: 'Ask Mona to run and test it', icon: 'ai', onclick: () => this.askMona('Run this project (or the open file), check the output, and fix what fails.') },
    ]);
  }

  async setRunCommand() {
    const cur = (this.info && this.info.run_command) || '';
    const v = await promptDialog('Run command', 'Command run by Run in this folder (in its .venv). Empty: run the open file.', cur);
    if (v === null) return;
    await api.put('/api/v1/code/run-command', { folder: this.folder, command: v.trim() });
    this.info.run_command = v.trim();
    this.renderTop();
  }

  // ------------------------------------------------------------ the file list
  async loadDir(path) {
    try { this.dirs[path] = (await api.get('/api/v1/code/tree' + q(this.folder, { path }))).entries; }
    catch (e) { this.dirs[path] = []; if (path === '') toast(e.message, 'error'); }
  }

  async refreshTree() {
    await Promise.all([...this.expanded].map((p) => this.loadDir(p)));
    this.renderTree();
  }

  renderTree() {
    if (!this.sideEl) return;
    const tabBtn = (key, label, ic, count) => h('button', { type: 'button', class: 'side-tab' + (this.sideTab === key ? ' active' : ''),
      title: label, onclick: () => { this.sideTab = key; this.renderTree(); } }, icon(ic), h('span', {}, label), count ? h('span', { class: 'badge' }, count) : null);
    const head = h('div', { class: 'side-tabs' }, tabBtn('files', 'Files', 'folder'), tabBtn('changes', 'Changes', 'merge', this.changes.length),
      tabBtn('search', 'Search', 'search'));
    if (this.sideTab === 'changes') return put(this.sideEl, head, this.changesList());
    if (this.sideTab === 'search') return put(this.sideEl, head, this.searchBox());
    const tools = h('div', { class: 'side-tools' }, h('span', { class: 'side-folder', title: this.folder }, baseName(this.folder)),
      button('New file', { icon: 'plus', iconOnly: true, kind: 'ghost small', onclick: () => this.create('', false) }),
      button('New folder', { icon: 'folder', iconOnly: true, kind: 'ghost small', onclick: () => this.create('', true) }),
      button('Refresh', { icon: 'refresh', iconOnly: true, kind: 'ghost small', onclick: () => this.refreshTree() }),
      button('Collapse all', { icon: 'chevron-up', iconOnly: true, kind: 'ghost small', onclick: () => { this.expanded = new Set(['']); this.renderTree(); } }));
    const tree = h('div', { class: 'tree', role: 'tree' });
    tree.addEventListener('contextmenu', (e) => { if (e.target === tree) { e.preventDefault(); this.itemMenu(e, { path: '', dir: true, name: baseName(this.folder) }); } });
    this.treeItems(tree, '', 0);
    put(this.sideEl, head, tools, tree);
  }

  treeItems(box, path, depth) {
    const changed = new Map(this.changes.map((c) => [c.path, c.status]));
    for (const e of this.dirs[path] || []) {
      const open = e.dir && this.expanded.has(e.path);
      const status = changed.get(e.path) || (e.dir && [...changed.keys()].some((k) => k.startsWith(e.path + '/')) ? 'inside' : '');
      const row = h('div', { class: 'tree-item' + (e.path === this.active ? ' active' : '') + (e.heavy ? ' heavy' : '') + (status ? ' st-' + status : ''),
        role: 'treeitem', tabindex: '0', 'aria-expanded': e.dir ? String(open) : null, title: e.path, style: { paddingLeft: 8 + depth * 14 + 'px' },
        onclick: () => (e.dir ? this.toggleDir(e.path) : this.openFile(e.path)),
        oncontextmenu: (ev) => { ev.preventDefault(); this.itemMenu(ev, e); },
        onkeydown: (ev) => { if (ev.key === 'Enter') { ev.preventDefault(); e.dir ? this.toggleDir(e.path) : this.openFile(e.path); } if (ev.key === 'Delete') this.remove(e); if (ev.key === 'F2') this.rename(e); } },
      e.dir ? icon(open ? 'chevron-down' : 'chevron-right', 'twisty') : h('span', { class: 'twisty' }),
      icon(e.dir ? (e.venv ? 'shield' : open ? 'folder-open' : 'folder') : kindIcon(e.name)),
      h('span', { class: 'tree-name' }, e.name),
      status && status !== 'inside' ? h('span', { class: 'tree-status', title: { added: 'New (Mona)', modified: 'Changed by Mona', deleted: 'Deleted by Mona' }[status] }, { added: 'A', modified: 'M', deleted: 'D' }[status]) : null,
      e.venv ? h('span', { class: 'tree-status venv', title: 'Virtual environment' }, 'venv') : null);
      box.append(row);
      if (open) this.treeItems(box, e.path, depth + 1);
    }
  }

  async toggleDir(path) {
    if (this.expanded.has(path)) this.expanded.delete(path);
    else { this.expanded.add(path); if (!this.dirs[path]) await this.loadDir(path); }
    this.renderTree();
  }

  itemMenu(ev, e) {
    const parent = e.dir ? e.path : e.path.split('/').slice(0, -1).join('/');
    menu(ev.currentTarget || ev.target, [
      !e.dir ? { label: 'Open', icon: 'file', onclick: () => this.openFile(e.path) } : null,
      !e.dir ? { label: 'Run', icon: 'run', onclick: () => this.run(true, '', e.path) } : null,
      { label: 'New file here…', icon: 'plus', onclick: () => this.create(parent, false) },
      { label: 'New folder here…', icon: 'folder', onclick: () => this.create(parent, true) },
      e.path ? '-' : null,
      e.path ? { label: 'Rename…', icon: 'rename', hint: 'F2', onclick: () => this.rename(e) } : null,
      e.path ? { label: 'Delete', icon: 'trash', hint: 'Del', onclick: () => this.remove(e) } : null,
      '-',
      { label: 'Copy the path', icon: 'copy', onclick: () => navigator.clipboard.writeText(this.folder + (e.path ? '/' + e.path : '')) },
      { label: 'Open in the terminal', icon: 'prompt', onclick: () => { this.termCwd = this.folder + (parent ? '/' + parent : ''); this.showPanel('terminal'); } },
      e.path ? { label: 'Ask Mona about this', icon: 'ai', onclick: () => this.askMona(`Look at ${e.path}${e.dir ? '/' : ''} and tell me what it does.`) } : null,
    ]);
  }

  async create(parent, dir) {
    const name = await promptDialog(dir ? 'New folder' : 'New file', parent ? `In ${parent}/` : 'In the folder', '');
    if (!name || !name.trim()) return;
    const path = (parent ? parent + '/' : '') + name.trim().replace(/^\/+/, '');
    try {
      await api.post('/api/v1/code/create', { folder: this.folder, path, dir });
      this.expanded.add(parent);
      for (let p = path.split('/').slice(0, -1), i = 1; i <= p.length; i += 1) this.expanded.add(p.slice(0, i).join('/'));
      await this.refreshTree();
      if (!dir) this.openFile(path);
    } catch (e) { toast(e.message, 'error'); }
  }

  async rename(e) {
    const to = await promptDialog('Rename', 'New name or path', e.path);
    if (!to || to === e.path) return;
    try {
      const r = await api.post('/api/v1/code/rename', { folder: this.folder, path: e.path, to: to.trim() });
      for (const t of this.tabs) if (t.path === e.path || t.path.startsWith(e.path + '/')) t.path = r.path + t.path.slice(e.path.length);
      if (this.active === e.path) this.active = r.path;
      await this.refreshTree();
      this.renderTabs();
    } catch (err) { toast(err.message, 'error'); }
  }

  async remove(e) {
    if (!await confirmDialog(`Delete ${e.name}?`, e.dir ? 'The folder and everything in it are deleted.' : 'The file is deleted.', 'Delete', 'danger solid')) return;
    try {
      await api.del('/api/v1/code/file' + q(this.folder, { path: e.path }));
      this.tabs = this.tabs.filter((t) => !(t.path === e.path || t.path.startsWith(e.path + '/')));
      if (!this.tabs.some((t) => t.path === this.active)) this.active = this.tabs.length ? this.tabs[0].path : '';
      await this.refreshTree();
      this.renderTabs();
      this.renderEditor();
    } catch (err) { toast(err.message, 'error'); }
  }

  // ------------------------------------------------------------ search
  searchBox() {
    const input = h('input', { type: 'search', placeholder: 'Search in the folder', 'aria-label': 'Search in the folder', value: this.lastSearch || '' });
    const results = h('div', { class: 'search-results' });
    const go = async () => {
      this.lastSearch = input.value;
      if (!input.value.trim()) { clear(results); return; }
      put(results, h('p', { class: 'muted small-text' }, 'Searching…'));
      try {
        const r = await api.get('/api/v1/code/search' + q(this.folder, { q: input.value }));
        const byFile = {};
        for (const hit of r.hits) (byFile[hit.path] ||= []).push(hit);
        put(results, r.hits.length ? null : h('p', { class: 'muted small-text' }, 'Nothing found.'),
          ...Object.entries(byFile).map(([path, hits]) => h('div', { class: 'search-file' },
            h('button', { type: 'button', class: 'search-path', onclick: () => this.openFile(path) }, icon(kindIcon(path)), path),
            ...hits.filter((x) => x.line).map((x) => h('button', { type: 'button', class: 'search-hit', onclick: () => this.openFile(path, { line: x.line }) },
              h('span', { class: 'muted' }, x.line + ' '), x.text)))));
      } catch (e) { put(results, h('p', { class: 'muted small-text' }, e.message)); }
    };
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(); });
    setTimeout(() => input.focus(), 0);
    if (this.lastSearch) go();
    return h('div', { class: 'side-search' }, input, results);
  }

  async quickOpen() {
    if (!this.folder) return;
    let files = [];
    try { files = (await api.get('/api/v1/code/files' + q(this.folder))).files; } catch (e) { toast(e.message, 'error'); return; }
    const input = h('input', { type: 'search', placeholder: 'File name', 'aria-label': 'Go to file' });
    const list = h('div', { class: 'quick-list' });
    let shown = [];
    let sel = 0;
    let close;
    const render = () => {
      const words = input.value.toLowerCase().split(/\s+/).filter(Boolean);
      shown = files.filter((f) => words.every((w) => f.toLowerCase().includes(w)))
        .sort((a, b) => a.split('/').length - b.split('/').length || a.length - b.length).slice(0, 60);
      sel = Math.min(sel, Math.max(0, shown.length - 1));
      put(list, ...shown.map((f, i) => h('button', { type: 'button', class: 'quick-item' + (i === sel ? ' sel' : ''), onclick: () => { close(); this.openFile(f); } },
        icon(kindIcon(f)), h('span', {}, baseName(f)), h('span', { class: 'muted small-text' }, f))));
    };
    input.addEventListener('input', () => { sel = 0; render(); });
    input.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown') { e.preventDefault(); sel = Math.min(shown.length - 1, sel + 1); render(); }
      if (e.key === 'ArrowUp') { e.preventDefault(); sel = Math.max(0, sel - 1); render(); }
      if (e.key === 'Enter' && shown[sel]) { e.preventDefault(); close(); this.openFile(shown[sel]); }
    });
    const body = h('div', { class: 'quick-open' }, input, list);
    close = closeOf(body);
    dialog('Go to file', body, [{ label: 'Close' }]);
    render();
    setTimeout(() => input.focus(), 0);
  }

  // ------------------------------------------------------------ tabs and files
  tab(path) { return this.tabs.find((t) => t.path === path); }

  async openFile(path, opts = {}) {
    let t = this.tab(path);
    if (!t) {
      let r;
      try { r = await api.get('/api/v1/code/file' + q(this.folder, { path })); }
      catch (e) { if (!opts.quiet) toast(e.message, 'error'); return; }
      const kind = previewKind(r.name);
      t = { path: r.path, name: r.name, mtime: r.mtime, line: opts.line || 0 };
      if (r.binary || r.too_large) Object.assign(t, { kind: 'view', text: '', saved: '' });
      else Object.assign(t, { kind: 'text', text: r.content, saved: r.content, readOnly: false, split: false, canPreview: TEXT_PREVIEW.includes(kind) });
      this.tabs.push(t);
    } else if (opts.line) t.line = opts.line;
    if (!opts.background) {
      this.activate(t.path);
      if (this.sizes.sideOpen && window.matchMedia && window.matchMedia('(max-width: 760px), (max-height: 500px) and (orientation: landscape) and (max-width: 1000px)').matches) this.toggle('sideOpen');
    } else this.renderTabs();
    this.rememberTabs();
  }

  activate(path) {
    this.active = path;
    this.renderTabs();
    this.renderEditor();
    if (this.sideTab === 'files') this.renderTree();
    this.rememberTabs();
  }

  rememberTabs() {
    clearTimeout(this.tabTimer);
    this.tabTimer = setTimeout(() => {
      if (!this.folder) return;
      api.put('/api/v1/code/tabs' + q(this.folder), { open: this.tabs.map((t) => t.path), active: this.active }).catch(() => {});
    }, 600);
  }

  renderTabs() {
    if (!this.tabsEl) return;
    const changed = new Set(this.changes.map((c) => c.path));
    put(this.tabsEl, ...this.tabs.map((t) => {
      const dirty = t.kind === 'text' && t.text !== t.saved;
      const el = h('div', { class: 'code-tab' + (t.path === this.active ? ' active' : '') + (changed.has(t.path) ? ' pending' : ''), role: 'tab',
        'aria-selected': String(t.path === this.active), title: t.path,
        onclick: () => this.activate(t.path), onauxclick: (e) => { if (e.button === 1) this.closeTab(t.path); } },
      icon(kindIcon(t.name)), h('span', { class: 'tab-name' }, t.name),
      dirty ? h('span', { class: 'dirty-dot', title: 'Not saved', 'aria-label': 'Not saved' }) : null,
      button('Close ' + t.name, { icon: 'close', iconOnly: true, kind: 'ghost tiny', onclick: (e) => { e.stopPropagation(); this.closeTab(t.path); } }));
      return el;
    }));
  }

  async closeTab(path) {
    const t = this.tab(path);
    if (!t) return;
    if (t.kind === 'text' && t.text !== t.saved &&
      !await confirmDialog(`Close ${t.name} without saving?`, 'Your changes in this file are lost.', 'Close without saving', 'danger')) return;
    if (t.kind === 'text' && t.text !== t.saved) api.del('/api/v1/code/draft' + q(this.folder, { path })).catch(() => {});
    const i = this.tabs.indexOf(t);
    this.tabs.splice(i, 1);
    if (this.active === path) this.active = (this.tabs[i] || this.tabs[i - 1] || {}).path || '';
    this.renderTabs();
    this.renderEditor();
    this.rememberTabs();
  }

  edited(text) {
    const t = this.tab(this.active);
    if (!t || t.kind !== 'text' || t.reviewing) return;
    const wasDirty = t.text !== t.saved;
    t.text = text;
    if (wasDirty !== (t.text !== t.saved)) this.renderTabs();
    if (t.split) { clearTimeout(this.splitTimer); this.splitTimer = setTimeout(() => this.renderSplit(t), 300); }
    this.keepDraft(t);
  }

  // 0.13.2: unsaved edits are kept on the engine, so another device (your laptop, your phone) gets them too
  keepDraft(t) {
    clearTimeout(t.draftTimer);
    t.draftTimer = setTimeout(() => {
      if (!this.folder) return;
      if (t.text !== t.saved) api.put('/api/v1/code/draft', { folder: this.folder, path: t.path, content: t.text, base_mtime: t.mtime }).catch(() => {});
      else api.del('/api/v1/code/draft' + q(this.folder, { path: t.path })).catch(() => {});
    }, 1200);
  }

  async restoreDrafts() {
    let drafts = {};
    try { drafts = (await api.get('/api/v1/code/drafts' + q(this.folder))).drafts || {}; } catch { return; }
    for (const [path, d] of Object.entries(drafts)) {
      if (!this.tab(path)) await this.openFile(path, { background: true, quiet: true });
      const t = this.tab(path);
      if (!t || t.kind !== 'text' || t.text === d.content) continue;
      if (t.text !== t.saved) continue;                       // this window has its own unsaved edits: they stay
      t.text = d.content;
      t.restored = true;
      if (d.base_mtime && Math.abs(d.base_mtime - t.mtime) > 0.001) t.conflict = true;    // changed on disk since
    }
    this.renderTabs();
    if (this.tab(this.active)) this.renderEditor();
  }

  async save(path = this.active, force = false) {
    const t = this.tab(path);
    if (!t || t.kind !== 'text' || t.reviewing) return true;
    let content = t.text;
    if (this.conf().code_format_on_save) {
      try { content = (await api.post('/api/v1/code/format', { folder: this.folder, path: t.path, content })).content; } catch {}
    }
    try {
      const r = await api.put('/api/v1/code/file', { folder: this.folder, path: t.path, content, base_mtime: force ? null : t.mtime, force });
      t.mtime = r.mtime;
      t.saved = content;
      if (content !== t.text) { t.text = content; if (path === this.active) this.editor.set(content, t.name, { line: this.editor.cursor().line }); }
      t.conflict = false;
      t.restored = false;
      this.renderTabs();
      this.renderBar();
      return true;
    } catch (e) {
      if (e.status === 409) {
        t.conflict = true;
        this.renderBar();
        toast(`${t.name} changed on disk: reload it, or save yours over it.`, 'error');
      } else toast(e.message, 'error');
      return false;
    }
  }

  async reloadTab(t, keepCursor = true) {
    try {
      const r = await api.get('/api/v1/code/file' + q(this.folder, { path: t.path }));
      t.mtime = r.mtime;
      if (t.kind === 'text' && !r.binary) {
        t.text = r.content;
        t.saved = r.content;
        t.conflict = false;
      }
      if (t.path === this.active) {
        const line = keepCursor && this.editor ? this.editor.cursor().line : 0;
        this.renderEditor(line);
      }
      this.renderTabs();
    } catch {
      // the file was deleted: the tab stays (unsaved) so nothing is lost
      t.saved = '\u0000deleted';
      this.renderTabs();
    }
  }

  // ------------------------------------------------------------ the editor area
  renderEditor(line = 0) {
    if (!this.editorHost) return;
    if (this.freeView) { this.freeView(); this.freeView = null; }
    const t = this.tab(this.active);
    this.renderBar();
    if (!t) {
      put(this.editorHost, h('div', { class: 'code-empty' }, icon('code'), h('p', {}, 'Open a file on the left, or press Ctrl+P.'),
        h('p', { class: 'muted small-text' }, 'F5 runs the open file · Ctrl+S saves · Ctrl+/ comments · Tab / Shift+Tab indent · Ctrl+F finds')));
      this.renderStatus(null);
      return;
    }
    const change = this.changes.find((c) => c.path === t.path);
    if (change && !t.editAnyway) { this.renderReview(t); return; }
    t.reviewing = false;
    if (t.kind === 'view') {
      const box = h('div', { class: 'view-preview' });
      put(this.editorHost, box);
      renderPreview(box, codeSource(this.folder, t.path)).then((free) => { this.freeView = free; });
      this.renderStatus(null);
      return;
    }
    const c = this.conf();
    this.editor.setTabSize(c.code_tab_size || 4);
    this.editor.setWrap(c.code_wrap !== false);
    this.editor.setFontSize(c.code_font_size || 13);
    this.editor.set(t.text, t.name, { line: line || t.line || 0 });
    t.line = 0;
    if (t.split) {
      this.splitEl = h('div', { class: 'split-preview doc-preview' });
      put(this.editorHost, h('div', { class: 'code-split' }, this.editor.el, this.splitEl));
      this.renderSplit(t);
    } else put(this.editorHost, this.editor.el);
    requestAnimationFrame(() => { this.editor.fit(); this.editor.focus(); });
  }

  renderSplit(t) {
    if (!this.splitEl || !t) return;
    if (previewKind(t.name) === 'html') {
      const f = h('iframe', { sandbox: '', class: 'html-preview', title: 'Preview' });
      f.srcdoc = t.text;
      put(this.splitEl, f);
    } else this.splitEl.innerHTML = documentMarkdown(t.text);
  }

  renderBar() {
    if (!this.barEl) return;
    const t = this.tab(this.active);
    if (!t) { put(this.barEl); return; }
    const crumbs = t.path.split('/');
    const change = this.changes.find((c) => c.path === t.path);
    put(this.barEl, h('span', { class: 'crumbs small-text' }, ...crumbs.flatMap((c, i) => [i ? h('span', { class: 'muted' }, ' / ') : null, h('span', {}, c)])),
      h('span', { class: 'spacer' }),
      t.conflict ? h('span', { class: 'bar-warn small-text' }, icon('warning'), 'Changed on disk',
        button('Reload', { kind: 'small', onclick: () => this.reloadTab(t, true) }),
        button('Save mine', { kind: 'small', onclick: () => this.save(t.path, true) })) : null,
      t.restored && t.text !== t.saved ? h('span', { class: 'bar-warn small-text' }, icon('history'), 'Unsaved changes from your other device',
        button('Save', { kind: 'small', onclick: () => this.save(t.path, t.conflict) }),
        button('Discard', { kind: 'small', onclick: () => { t.restored = false; api.del('/api/v1/code/draft' + q(this.folder, { path: t.path })).catch(() => {}); this.reloadTab(t, true); } })) : null,
      change && t.editAnyway ? button('Review Mona\'s changes', { icon: 'merge', kind: 'small', onclick: () => { t.editAnyway = false; this.renderEditor(); } }) : null,
      t.canPreview && !change ? button(t.split ? 'Hide the preview' : 'Preview', { icon: 'layout-columns', kind: 'small ghost', onclick: () => { t.split = !t.split; this.renderEditor(this.editor.cursor().line); } }) : null,
      t.kind === 'view' ? button('Download', { icon: 'download', kind: 'small ghost', onclick: () => download(codeSource(this.folder, t.path)) }) : null);
  }

  renderStatus(cur) {
    if (!this.statusEl) return;
    const t = this.tab(this.active);
    if (!t || !cur) { put(this.statusEl, h('span', { class: 'muted' }, this.folder ? baseName(this.folder) : '')); return; }
    const c = this.conf();
    put(this.statusEl, h('span', {}, `Ln ${cur.line}, Col ${cur.col}`),
      cur.selection ? h('span', {}, `(${cur.selection.length} selected)`) : null,
      h('span', { class: 'spacer' }),
      h('span', {}, `Spaces: ${c.code_tab_size || 4}`), h('span', {}, languageOf(t.name)),
      (this.info && this.info.python && this.info.python.venv) ? h('span', {}, `${this.info.python.venv}`) : null);
  }

  // ------------------------------------------------------------ Mona's changes: green new lines, red old lines
  async renderReview(t) {
    t.reviewing = true;
    let change = null;
    try { change = (await api.get('/api/v1/code/changes/file' + q(this.folder, { path: t.path }))).change; } catch {}
    if (this.active !== t.path) return;
    if (!change) { t.reviewing = false; await this.refreshChanges(); return; }
    const hunks = change.hunks;
    let current = '';
    if (change.status !== 'deleted') {
      try { const r = await api.get('/api/v1/code/file' + q(this.folder, { path: t.path })); current = r.binary ? '' : r.content; t.mtime = r.mtime; t.text = current; t.saved = current; } catch {}
    }
    const lang = languageOf(t.name);
    const newLines = change.status === 'deleted' ? [] : current.split('\n');
    const newHl = highlightLines(newLines.join('\n'), lang);
    const oldHl = change.old != null ? highlightLines(change.old, lang) : [];
    const rows = h('div', { class: 'diff', style: { '--ed-font': (this.conf().code_font_size || 13) + 'px' } });
    const line = (cls, num, html, sign) => {
      const d = h('div', { class: 'dl ' + cls }, h('span', { class: 'dn' }, num || ''), h('span', { class: 'ds' }, sign), h('span', { class: 'dc' }));
      d.lastChild.innerHTML = html || ' ';
      return d;
    };
    let j = 0;
    const context = (from, to, isEnd) => {
      const n = to - from;
      if (n <= 0) return;
      const keep = 3;
      if (n > keep * 2 + 2) {
        if (from > 0) for (let k = from; k < from + keep; k += 1) rows.append(line('eq', k + 1, newHl[k], ' '));
        const hidden = h('button', { type: 'button', class: 'dl fold' }, `${n - (from > 0 ? keep : 0) - (isEnd ? 0 : keep)} unchanged lines`);
        const start = from > 0 ? from + keep : from;
        const end = isEnd ? to : to - keep;
        hidden.onclick = () => { const frag = document.createDocumentFragment(); for (let k = start; k < end; k += 1) frag.append(line('eq', k + 1, newHl[k], ' ')); hidden.replaceWith(frag); };
        rows.append(hidden);
        if (!isEnd) for (let k = to - keep; k < to; k += 1) rows.append(line('eq', k + 1, newHl[k], ' '));
      } else for (let k = from; k < to; k += 1) rows.append(line('eq', k + 1, newHl[k], ' '));
    };
    hunks.forEach((hk, idx) => {
      context(j, hk.new_start, false);
      rows.append(h('div', { class: 'hunk-bar' }, h('span', { class: 'small-text muted' },
        `Change ${idx + 1} of ${hunks.length}: ${hk.new_lines.length ? '+' + hk.new_lines.length : ''} ${hk.old_lines.length ? '−' + hk.old_lines.length : ''}`),
      h('span', { class: 'spacer' }),
      button('Accept', { icon: 'check', kind: 'small success', onclick: () => this.answer('accept', t.path, hk.id) }),
      button('Reject', { icon: 'undo', kind: 'small', onclick: () => this.answer('reject', t.path, hk.id) })));
      hk.old_lines.forEach((_, k) => rows.append(line('del', hk.old_start + k + 1, oldHl[hk.old_start + k], '−')));
      hk.new_lines.forEach((_, k) => rows.append(line('add', hk.new_start + k + 1, newHl[hk.new_start + k], '+')));
      j = hk.new_start + hk.new_lines.length;
    });
    context(j, newLines.length, true);
    const head = h('div', { class: 'review-head' }, icon('merge'),
      h('span', { class: 'grow' }, h('strong', {}, { added: 'New file from Mona', deleted: 'Mona deleted this file', modified: 'Mona changed this file' }[change.status]),
        h('span', { class: 'muted small-text' }, ` · ${hunks.length} change${hunks.length > 1 ? 's' : ''} · green: new, red: removed`)),
      button('Accept all', { icon: 'check', kind: 'small success', onclick: () => this.answer('accept', t.path, '') }),
      button('Reject all', { icon: 'undo', kind: 'small', onclick: () => this.answer('reject', t.path, '') }),
      change.status !== 'deleted' ? button('Edit', { icon: 'edit', kind: 'small ghost', onclick: () => { t.editAnyway = true; this.renderEditor(); } }) : null);
    put(this.editorHost, h('div', { class: 'review' }, head, rows));
    this.renderStatus(null);
  }

  async answer(what, path, hunk) {
    try {
      await api.post('/api/v1/code/changes/' + what, { folder: this.folder, path, hunk });
      await this.refreshChanges();
      const t = this.tab(path);
      if (t) {
        if (what === 'reject' && !(this.changes.some((c) => c.path === path))) {
          try { await this.reloadTab(t, false); } catch {}
        }
        if (!this.changes.some((c) => c.path === path)) t.editAnyway = false;
        if (this.active === path) this.renderEditor();
      }
      if (what === 'reject') this.refreshTree();
    } catch (e) { toast(e.message, 'error'); this.refreshChanges(); }
  }

  changesList() {
    const box = h('div', { class: 'changes' });
    if (!this.changes.length) {
      box.append(h('p', { class: 'muted small-text pad' }, 'Nothing waits for review. When Mona changes files in this folder, they appear here and in the editor, the new lines in green and the old ones in red.'));
      return box;
    }
    box.append(h('div', { class: 'row pad' },
      button('Accept all', { icon: 'check', kind: 'small success', onclick: async () => { await api.post('/api/v1/code/changes/accept-all', { folder: this.folder }); await this.refreshChanges(); this.renderEditor(); } }),
      button('Reject all', { icon: 'undo', kind: 'small', onclick: async () => {
        if (!await confirmDialog('Reject every change?', 'Every file Mona changed goes back to how it was; new files are removed.', 'Reject all', 'danger')) return;
        await api.post('/api/v1/code/changes/reject-all', { folder: this.folder });
        await this.refreshChanges();
        for (const t of this.tabs) if (t.kind === 'text' && t.text === t.saved) await this.reloadTab(t, false);
        this.refreshTree();
        this.renderEditor();
      } })));
    for (const c of this.changes) {
      box.append(h('button', { type: 'button', class: 'change-item st-' + c.status + (c.path === this.active ? ' active' : ''), onclick: () => this.openFile(c.path).then(() => { const t = this.tab(c.path); if (t) { t.editAnyway = false; this.renderEditor(); } }) },
        icon(kindIcon(c.path)), h('span', { class: 'grow change-path' }, c.path),
        c.added ? h('span', { class: 'plus' }, '+' + c.added) : null, c.removed ? h('span', { class: 'minus' }, '−' + c.removed) : null));
    }
    return box;
  }

  async refreshChanges() {
    if (!this.folder) return;
    try { this.changes = (await api.get('/api/v1/code/changes' + q(this.folder))).changes; } catch { this.changes = []; }
    this.renderTop();
    this.renderTabs();
    if (this.sideTab !== 'search') this.renderTree();
  }

  // ------------------------------------------------------------ live: Mona (or another program) changed files
  watch() {
    clearInterval(this.watchTimer);
    const ping = () => { if (this.folder && document.visibilityState === 'visible' && this.container && this.container.isConnected) api.post('/api/v1/code/watch', { folder: this.folder }).catch(() => {}); };
    ping();
    this.watchTimer = setInterval(ping, 20000);
  }

  async filesChanged(e) {
    const paths = e.paths || [];
    if (e.by === 'you' && paths.every((p) => this.tab(p) && this.tab(p).text === this.tab(p).saved)) { this.refreshTree(); return; }
    await this.refreshChanges();
    for (const t of this.tabs) {
      if (paths.length && !paths.includes(t.path)) continue;
      if (t.kind !== 'text') { if (t.path === this.active) this.renderEditor(); continue; }
      const pending = this.changes.some((c) => c.path === t.path);
      if (t.text !== t.saved && !pending) { if (e.by !== 'you') { t.conflict = true; if (t.path === this.active) this.renderBar(); } continue; }
      if (pending && t.path === this.active && !t.editAnyway) { this.renderEditor(); continue; }
      if (t.text === t.saved) await this.reloadTab(t, true);
    }
    // a file Mona just created opens by itself, so its changes can be read and accepted
    if (e.by === 'agent') {
      for (const c of this.changes) if (c.status === 'added' && !this.tab(c.path) && paths.includes(c.path) && this.tabs.length < 15) await this.openFile(c.path, { background: true, quiet: true });
    }
    this.refreshTree();
  }

  // ------------------------------------------------------------ running, the output and the terminal
  buildPanel() {
    const tab = (key, label) => h('button', { type: 'button', class: 'panel-tab' + (this.panelTab === key ? ' active' : ''), onclick: () => this.showPanel(key) }, label);
    const failed = this.lastRun && this.lastRun.code;
    put(this.panelTabsEl, tab('output', 'Output'), tab('terminal', 'Terminal'), h('span', { class: 'spacer' }),
      failed ? button('Ask Mona to fix this', { icon: 'ai', kind: 'small primary', onclick: () => this.fixFromConsole() })
        : button('Ask Mona about the output', { icon: 'ai', kind: 'small ghost', onclick: () => this.fixFromConsole(false) }),
      button('Clear', { icon: 'trash', iconOnly: true, kind: 'ghost small', onclick: () => clear(this.panelTab === 'terminal' ? this.termEl : this.outputEl) }),
      button('Hide', { icon: 'chevron-down', iconOnly: true, kind: 'ghost small', onclick: () => this.toggle('panelOpen') }));
    this.buildTermRow();
    put(this.panelBody, this.panelTab === 'terminal' ? h('div', { class: 'console-wrap' }, this.termEl, this.termRow)
      : h('div', { class: 'console-wrap' }, this.outputEl, this.inputRow));
    this.panelBody.style.fontSize = (this.conf().code_font_size || 13) + 'px';
  }

  showPanel(key) {
    this.panelTab = key;
    if (!this.sizes.panelOpen) this.toggle('panelOpen');
    this.buildPanel();
    if (key === 'terminal' && this.termInput) setTimeout(() => this.termInput.focus(), 0);
  }

  buildTermRow() {
    const cwd = this.termCwd || this.folder;
    const rel = cwd === this.folder ? baseName(this.folder) : cwd.startsWith(this.folder) ? baseName(this.folder) + cwd.slice(this.folder.length) : cwd;
    const running = this.termJob && this.jobs[this.termJob] && this.jobs[this.termJob].state === 'running';
    this.termInput = h('input', { type: 'text', class: 'term-input', spellcheck: 'false', autocomplete: 'off',
      placeholder: running ? 'Input for the running command (Ctrl+C stops it)'
        : 'Type a command' + (this.info && this.info.python && this.info.python.venv ? ` (${this.info.python.venv} is active)` : ''), 'aria-label': 'Terminal command' });
    this.termInput.addEventListener('keydown', (e) => this.termKey(e));
    put(this.termRow, h('span', { class: 'prompt' }, running ? '>' : rel + ' $'), this.termInput,
      running ? button('Stop', { icon: 'stop', kind: 'small ghost', onclick: () => this.stop(this.termJob) }) : null);
  }

  async termKey(e) {
    const input = this.termInput;
    if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
      e.preventDefault();
      if (!this.termHistory.length) return;
      this.histPos = e.key === 'ArrowUp' ? Math.min(this.termHistory.length - 1, this.histPos + 1) : Math.max(-1, this.histPos - 1);
      input.value = this.histPos < 0 ? '' : this.termHistory[this.termHistory.length - 1 - this.histPos];
      return;
    }
    if (e.key === 'c' && e.ctrlKey && this.termJob && this.jobs[this.termJob] && this.jobs[this.termJob].state === 'running' && !input.selectionEnd) {
      e.preventDefault(); this.stop(this.termJob); return;
    }
    if (e.key !== 'Enter') return;
    e.preventDefault();
    const command = input.value;
    input.value = '';
    this.histPos = -1;
    const running = this.termJob && this.jobs[this.termJob] && this.jobs[this.termJob].state === 'running';
    if (running) {
      try { await api.post(`/api/v1/code/jobs/${this.termJob}/input`, { text: command }); } catch (err) { toast(err.message, 'error'); }
      return;
    }
    if (!command.trim()) return;
    if (this.termHistory[this.termHistory.length - 1] !== command) { this.termHistory.push(command); this.termHistory = this.termHistory.slice(-200); store('mona-code-history', this.termHistory); }
    if (/^\s*(clear|cls)\s*$/.test(command)) { clear(this.termEl); return; }
    appendOut(this.termEl, 'cmd', (this.termRow.querySelector('.prompt') || {}).textContent + ' ' + command + '\n');
    try {
      const r = await api.post('/api/v1/code/terminal', { folder: this.folder, command, cwd: this.termCwd || this.folder });
      if (r.state === 'cd') { this.termCwd = r.cwd; this.buildTermRow(); setTimeout(() => this.termInput.focus(), 0); return; }
      this.termJob = r.id;
      this.track(r);
      this.buildTermRow();
      setTimeout(() => this.termInput.focus(), 0);
    } catch (err) { appendOut(this.termEl, 'stderr', err.message + '\n'); }
  }

  // F5 / Run: the folder's run command when one is set, otherwise the open file (saved first)
  async run(fileOnly = false, command = '', path = '') {
    if (!this.folder) return;
    const runCommand = (this.info && this.info.run_command) || '';
    const target = path || this.active;
    const t = this.tab(target);
    if (t && t.kind === 'text' && t.text !== t.saved && !await this.save(t.path)) return;
    const body = { folder: this.folder };
    if (command) body.command = command;
    else if (!fileOnly && !path && runCommand) body.command = runCommand;
    else if (target) {
      const kind = previewKind(target);
      if ((kind === 'html' || kind === 'markdown') && t) { t.split = true; this.activate(target); return; }
      body.path = target;
    } else { toast('Open the file to run, or set a run command (the arrow next to Run).'); return; }
    try {
      const r = await api.post('/api/v1/code/run', body);
      this.runJob = r.id;
      this.lastRun = null;
      this.panelTab = 'output';
      if (!this.sizes.panelOpen) this.toggle('panelOpen');
      this.buildPanel();
      clear(this.outputEl);
      appendOut(this.outputEl, 'cmd', `Running ${r.title}\n`, this.linker());
      this.inputRow.hidden = false;
      this.buildInputRow();
      this.track(r);
      if (r.state !== 'running' && !this.ended(r.id)) this.jobEnded(r);
      this.renderTop();
    } catch (e) { toast(e.message, 'error'); }
  }

  buildInputRow() {
    const input = h('input', { type: 'text', class: 'term-input', placeholder: 'Input for the program (Enter sends it)', 'aria-label': 'Program input' });
    input.addEventListener('keydown', async (e) => {
      if (e.key !== 'Enter') return;
      e.preventDefault();
      const text = input.value;
      input.value = '';
      try { await api.post(`/api/v1/code/jobs/${this.runJob}/input`, { text }); } catch (err) { toast(err.message, 'error'); }
    });
    put(this.inputRow, h('span', { class: 'prompt' }, '>'), input);
  }

  // the page now knows this job: replay what it printed (or how it ended) before that
  track(r) {
    this.jobs[r.id] = r;
    const waiting = this.early[r.id] || [];
    delete this.early[r.id];
    for (const e of waiting) this.onEvent(e);
  }

  async stop(id) {
    if (!id) return;
    try { await api.post(`/api/v1/code/jobs/${id}/stop`); } catch (e) { toast(e.message, 'error'); }
  }

  async refreshJobs() {
    try {
      const r = await api.get('/api/v1/code/jobs' + q(this.folder));
      for (const j of r.jobs) this.jobs[j.id] = j;
    } catch {}
  }

  jobEnded(job) {
    if (this.ended(job.id)) return;
    (this.endedJobs ||= new Set()).add(job.id);
    const secs = job.ended && job.started ? ` (${(job.ended - job.started).toFixed(1)} s)` : '';
    const target = job.kind === 'terminal' ? this.termEl : this.outputEl;
    if (job.kind === 'terminal') {
      if (job.code) appendOut(target, 'meta', `exit code ${job.code}\n`);
      this.buildTermRow();
      if (this.panelTab === 'terminal') setTimeout(() => this.termInput && this.termInput.focus(), 0);
      return;
    }
    appendOut(target, job.code ? 'fail' : 'ok', job.state === 'stopped' ? `Stopped${secs}\n` : job.code ? `Failed with exit code ${job.code}${secs}\n` : `Finished${secs}\n`);
    if (job.id === this.runJob) {
      this.inputRow.hidden = true;
      this.lastRun = job;
      this.buildPanel();
    }
    if (job.kind === 'venv' || job.kind === 'pip') this.refreshPython();
    this.renderTop();
  }

  linker() {
    return (text) => {
      // Python tracebacks, compiler messages: "File "x.py", line 3" and "x.c:12:5" open the file at that line
      const re = /File "([^"]+)", line (\d+)|((?:[A-Za-z]:)?[\w./\\-]+\.[A-Za-z]{1,5}):(\d+)(?::\d+)?/g;
      const frag = document.createDocumentFragment();
      let last = 0;
      let m;
      while ((m = re.exec(text))) {
        const file = m[1] || m[3];
        const lineNo = +(m[2] || m[4]);
        const rel = this.relPath(file);
        if (rel === null) continue;
        frag.append(text.slice(last, m.index));
        frag.append(h('a', { href: '#', class: 'console-link', onclick: (e) => { e.preventDefault(); this.openFile(rel, { line: lineNo }); } }, m[0]));
        last = m.index + m[0].length;
      }
      frag.append(text.slice(last));
      return frag;
    };
  }

  relPath(file) {
    let f = String(file).replace(/\\/g, '/');
    const base = this.folder.replace(/\\/g, '/');
    if (f.startsWith(base + '/')) f = f.slice(base.length + 1);
    else if (/^(\/|[A-Za-z]:\/)/.test(f) || f.includes('site-packages') || f.startsWith('<')) return null;
    return f.replace(/^\.\//, '');
  }

  outputText(limit = 8000) {
    const el = this.panelTab === 'terminal' ? this.termEl : this.outputEl;
    return (el.textContent || '').slice(-limit);
  }

  fixFromConsole(failed = true) {
    const out = this.outputText();
    if (!out.trim()) { toast('The output is empty.'); return; }
    const what = this.panelTab === 'terminal' ? 'The terminal' : `Running ${(this.lastRun && this.lastRun.title) || 'the program'}`;
    this.extraContext = `${what} printed this${this.lastRun && this.lastRun.code ? ` and failed with exit code ${this.lastRun.code}` : ''}:\n\`\`\`\n${out}\n\`\`\``;
    this.askMona(failed ? 'Find the cause of the error in the output and fix it.' : 'Look at the output and tell me what it means.');
  }

  // ------------------------------------------------------------ Python: venv and packages
  async refreshPython() {
    try { this.info.python = await api.get('/api/v1/code/python' + q(this.folder)); } catch {}
    this.renderTop();
  }

  async createVenv() {
    try {
      const r = await api.post('/api/v1/code/venv', { folder: this.folder });
      this.attachJob(r, 'Creating the virtual environment (.venv) …');
    } catch (e) { toast(e.message, 'error'); }
  }

  attachJob(r, title) {
    this.runJob = r.id;
    this.showPanel('output');
    clear(this.outputEl);
    appendOut(this.outputEl, 'cmd', title + '\n');
    this.track(r);
    if (r.state !== 'running' && !this.ended(r.id)) this.jobEnded(r);
  }

  ended(id) { return !!(this.endedJobs && this.endedJobs.has(id)); }

  async packages() {
    const py = (this.info && this.info.python) || {};
    const list = h('div', { class: 'pkg-list' }, h('p', { class: 'muted small-text' }, 'Loading…'));
    const filter = h('input', { type: 'search', placeholder: 'Filter', 'aria-label': 'Filter packages' });
    const spec = h('input', { type: 'text', placeholder: 'numpy pandas==2.2 "requests>=2"', 'aria-label': 'Packages to install' });
    let close;
    const install = async (specs) => {
      if (!specs.trim()) return;
      try { const r = await api.post('/api/v1/code/packages', { folder: this.folder, specs }); close(); this.attachJob(r, 'pip install ' + specs); }
      catch (e) { toast(e.message, 'error'); }
    };
    spec.addEventListener('keydown', (e) => { if (e.key === 'Enter') install(spec.value); });
    let all = [];
    const draw = () => {
      const f = filter.value.toLowerCase();
      put(list, ...all.filter((p) => !f || p.name.toLowerCase().includes(f)).map((p) => h('div', { class: 'pkg-row' },
        h('span', { class: 'grow' }, p.name), h('span', { class: 'muted small-text' }, p.version),
        button('Remove ' + p.name, { icon: 'trash', iconOnly: true, kind: 'ghost small', onclick: async () => {
          if (!await confirmDialog(`Remove ${p.name}?`, 'pip uninstall runs in this folder\'s environment.', 'Remove', 'danger')) return;
          try { const r = await api.del('/api/v1/code/packages' + q(this.folder, { name: p.name })); close(); this.attachJob(r, 'pip uninstall ' + p.name); }
          catch (e) { toast(e.message, 'error'); }
        } }))));
      if (!all.length) list.append(h('p', { class: 'muted small-text' }, 'No packages.'));
    };
    filter.addEventListener('input', draw);
    const body = h('div', { class: 'packages' },
      py.venv ? h('p', { class: 'small-text' }, icon('check'), ` ${py.venv}${py.version ? ' · Python ' + py.version : ''} — installs go into this folder's environment.`)
        : h('div', { class: 'warn-box small-text' }, icon('warning'), h('span', {}, ' No virtual environment: packages would go into ' + (py.base_python || 'the system Python') + '. '),
          button('Create .venv', { kind: 'small primary', onclick: () => { close(); this.createVenv(); } })),
      h('div', { class: 'row' }, spec, button('Install', { kind: 'primary', icon: 'download', onclick: () => install(spec.value) })),
      py.has_requirements ? button('Install requirements.txt', { icon: 'download', kind: 'small', onclick: () => install('-r requirements.txt') }) : null,
      py.has_pyproject ? button('Install this project (pip install -e .)', { icon: 'download', kind: 'small', onclick: () => install('-e .') }) : null,
      h('h4', {}, 'Installed'), filter, list);
    close = closeOf(body);
    dialog('Packages', body, [{ label: 'Close' }]);
    try {
      const r = await api.get('/api/v1/code/packages' + q(this.folder));
      all = r.packages || [];
      if (r.error) { put(list, h('p', { class: 'muted small-text' }, r.error)); return; }
      draw();
    } catch (e) { put(list, h('p', { class: 'muted small-text' }, e.message)); }
  }

  async format() {
    const t = this.tab(this.active);
    if (!t || t.kind !== 'text' || t.reviewing) return;
    try {
      const r = await api.post('/api/v1/code/format', { folder: this.folder, path: t.path, content: this.editor.value });
      if (r.content !== this.editor.value) {
        const line = this.editor.cursor().line;
        this.editor.insert(r.content, 0, this.editor.value.length);
        this.editor.goto(line);
      }
      toast(r.by === 'mona' ? 'Indentation and spacing tidied' : `Formatted with ${r.by}`);
    } catch (e) { toast(e.message, 'error'); }
  }

  // ------------------------------------------------------------ Mona beside the code
  async startChat() {
    if (!this.chatHost) return;
    try {
      if (!this.chatId) this.chatId = (await api.post('/api/v1/code/chat', { folder: this.folder })).id;
    } catch (e) { put(this.chatHost, h('p', { class: 'muted pad' }, e.message)); return; }
    if (!this.chatView) {
      this.chatView = new ChatView(this.state, {
        modeSwitch: true, inCode: true,                         // 0.27: Chat · Code in its message box
        menuButton: () => h('span'), openChat: (id) => { location.hash = '#/chat/' + id; },
        newChat: () => { location.hash = '#/chat'; }, refreshList: () => {},
        openFile: (f) => this.openFromChat(f), context: () => this.contextText(), noAutoFocus: true,
      });
    }
    clear(this.chatHost);
    this.chatView.mount(this.chatHost, this.chatId);
  }

  contextText() {
    const parts = [`[Code page] Folder: ${this.folder}`];
    const t = this.tab(this.active);
    if (t && this.editor && t.kind === 'text') {
      const cur = this.editor.cursor();
      parts.push(`Open file: ${t.path} (line ${cur.line}${t.text !== t.saved ? ', not saved yet' : ''})`);
      if (cur.selection && cur.selection.trim()) {
        const startLine = this.editor.value.slice(0, this.editor.ta.selectionStart).split('\n').length;
        parts.push(`Selected (from line ${startLine}):\n\`\`\`\n${cur.selection.slice(0, 8000)}\n\`\`\``);
      }
    }
    if (this.extraContext) { parts.push(this.extraContext); this.extraContext = ''; }
    return parts.join('\n');
  }

  async askMona(text) {
    if (!this.sizes.chatOpen) this.toggle('chatOpen');
    if (!this.chatView || !this.chatId) await this.startChat();
    const cv = this.chatView;
    if (cv && cv.prefill) cv.prefill(text, true);
  }

  openFromChat(f) {
    const rel = this.relPath(f.path);
    if (rel !== null && f.path.replace(/\\/g, '/').startsWith(this.folder.replace(/\\/g, '/') + '/')) this.openFile(rel);
    else toast(`${f.name} is outside this folder: open it from Chats to read it.`);
  }

  // ------------------------------------------------------------ events and keys
  onEvent(e) {
    if (this.chatView && this.chatHost && this.chatHost.isConnected) this.chatView.onEvent(e);   // Mona beside the code
    if (!this.folder) return;
    if ((e.type === 'code.output' && !this.jobs[e.job]) || (e.type === 'code.job' && e.job && !this.jobs[e.job.id])) {
      // a quick program can finish before the page knows its job: kept and replayed by track()
      if ((e.folder || (e.job && e.job.folder)) === this.folder) {
        const id = e.type === 'code.output' ? e.job : e.job.id;
        (this.early[id] ||= []).push(e);
        setTimeout(() => { delete this.early[id]; }, 30000);
      }
      return;
    }
    if (e.type === 'code.output') {
      const job = this.jobs[e.job];
      const target = job.kind === 'terminal' ? this.termEl : this.outputEl;
      if (job.kind !== 'terminal' && e.job !== this.runJob) return;
      appendOut(target, e.stream, e.text, this.linker());
    } else if (e.type === 'code.job' && e.job && e.job.folder === this.folder) {
      this.jobs[e.job.id] = e.job;
      if (e.job.state !== 'running' && e.job.state !== 'starting') this.jobEnded(e.job);
      else this.renderTop();
    } else if (e.type === 'code.changed' && e.folder === this.folder) {
      clearTimeout(this.changeTimer);
      this.changeTimer = setTimeout(() => this.filesChanged(e), e.final ? 50 : 250);
    } else if (e.type === 'code.python' && e.folder === this.folder) {
      this.info.python = e.python;
      this.renderTop();
    } else if (e.type === 'settings.changed' && this.editor) {
      setTimeout(() => { if (this.tab(this.active) && !this.tab(this.active).reviewing) this.renderEditor(this.editor.cursor().line); }, 300);
    }
  }

  // keys of the Code page; true when handled (app.js then does nothing else with the key)
  onKey(e) {
    const mod = e.ctrlKey || e.metaKey;
    const k = e.key.toLowerCase();
    if (!this.folder) return false;
    if (e.key === 'F5') { e.preventDefault(); this.run(); return true; }
    if (mod && k === 'p' && !e.shiftKey) { e.preventDefault(); this.quickOpen(); return true; }
    if (mod && e.shiftKey && k === 'f') {
      e.preventDefault();
      this.sideTab = 'search';
      if (!this.sizes.sideOpen) this.toggle('sideOpen');
      this.renderTree();
      return true;
    }
    if (mod && (e.key === '`' || e.code === 'Backquote')) { e.preventDefault(); this.toggle('panelOpen'); return true; }
    if (mod && k === 's') { e.preventDefault(); this.save(); return true; }
    if (e.altKey && k === 'w') { e.preventDefault(); if (this.active) this.closeTab(this.active); return true; }
    return false;
  }
}

// One piece of output into a console: colours by stream, \r rewrites the current line (progress bars),
// terminal colour codes are removed, file:line references become links.
export function appendOut(el, stream, text, linker) {
  if (!el) return;
  const clean = String(text).replace(ANSI, '');
  const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
  let line = el.lastElementChild;
  if (!line || line.dataset.closed || line.dataset.stream !== stream) {
    line = h('div', { class: 'out-line s-' + stream, 'data-stream': stream });
    el.append(line);
  }
  const parts = clean.split(/(\r\n|\n|\r)/);
  for (const part of parts) {
    if (part === '\n' || part === '\r\n') {
      line.dataset.closed = '1';
      if (linker && line.textContent) { const t = line.textContent; line.replaceChildren(linker(t)); }
      line = h('div', { class: 'out-line s-' + stream, 'data-stream': stream });
      el.append(line);
    } else if (part === '\r') {
      line.dataset.cr = '1';
    } else if (part) {
      if (line.dataset.cr) { line.textContent = ''; delete line.dataset.cr; }
      line.append(document.createTextNode(part));
    }
  }
  if (!line.textContent) line.dataset.closed = '';
  while (el.childElementCount > 5000) el.firstElementChild.remove();
  if (nearBottom) el.scrollTop = el.scrollHeight;
}

// 0.18: host folders grouped: one heading per application, then one row of folders per category
function hostFolderGroups(ov, open) {
  const groups = new Map();
  for (const f of ov.host_folders || []) {
    const app = f.app || ov.host || 'This application';
    if (app === 'Mona') continue;      // 0.20.1: Mona's own documents have their pages (LaTeX above, Presentations)
    if (!groups.has(app)) groups.set(app, new Map());
    const cats = groups.get(app);
    const cat = f.category || '';
    if (!cats.has(cat)) cats.set(cat, []);
    cats.get(cat).push(f);
  }
  const out = [];
  for (const [app, cats] of groups) {
    const synced = [...cats.values()].some((list) => list.some((f) => f.synced));
    const card = h('section', { class: 'home-card linked-app' },
      h('div', { class: 'row' }, h('h2', { class: 'grow' }, app), synced ? h('span', { class: 'pill' }, 'kept in step with ' + app) : null));
    for (const [cat, list] of cats) {
      if (cat) card.append(h('div', { class: 'home-label host-category' }, cat));
      card.append(h('div', { class: 'host-folders' }, list.map((f) =>
        h('button', { type: 'button', class: 'host-folder', title: f.path + (f.guide ? '\nGuide: ' + f.guide : ''), onclick: () => open(f) },
          icon('folder'), h('span', { class: 'recent-name' }, f.name),
          f.hint ? h('span', { class: 'muted small-text' }, f.hint) : null))));
    }
    out.push(card);
  }
  return out;
}
