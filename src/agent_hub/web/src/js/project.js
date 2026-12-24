// Project files: the instructions the assistant follows, its playbooks (one per repeatable task), the kept
// templates, and the private values (your details and this project's values). "Share" exports everything except
// the private values, outputs and the inbox; whoever imports it is asked for their own values.
import { api } from './api.js';
import { h, icon, button, clear, toast, dialog, confirmDialog, promptDialog, put } from './ui.js';
import { fileCard, upload, openUrl, humanSize } from './files.js';

const SECTIONS = [
  ['playbooks', 'playbook', 'Playbooks', 'One file per repeatable task: when it applies, the steps, which field gets which value, the e-mails. The assistant writes one the first time it does a task with you, and asks you before changing it.'],
  ['templates', 'form', 'Templates and kept files', 'Blank forms and files used again and again. Drop a newer version with the same name to replace the old one (the old one is archived).'],
];

export class ProjectView {
  constructor(state, hooks) { this.state = state; this.hooks = hooks; }

  // 0.27: a project page like Claude's: its name, a message box that starts a chat in it, its chats, and on the
  // right what Mona knows about it (folder, instructions, playbooks, templates, values)
  async mount(container, pid) {
    this.container = container;
    this.pid = pid || 'general';
    this.project = this.state.projects.find((p) => p.id === this.pid) || { id: 'general', name: 'General' };
    const real = this.pid !== 'general';
    this.page = h('div', { class: 'project-page project-side-body' });
    this.chatsEl = h('div', { class: 'project-chats' });
    const top = h('div', { class: 'topbar' }, this.hooks.menuButton(),
      h('div', { class: 'titles' }, h('h1', {}, this.project.name),
        h('div', { class: 'sub' }, this.project.folder ? h('span', { title: this.project.folder }, icon('folder'), ' ', this.project.folder) : 'Project')),
      h('div', { class: 'row' },
        real ? button('Edit the project', { icon: 'edit', iconOnly: true, kind: 'ghost', onclick: async () => { await this.hooks.editProject(this.project); } }) : null,
        button('Share project (.zip)', { icon: 'share', iconOnly: true, kind: 'ghost', onclick: () => this.share() }),
        real ? button('More', { icon: 'more', iconOnly: true, kind: 'ghost', onclick: (e) => this.hooks.projectMenu(e.currentTarget, this.project) }) : null));
    this.input = h('textarea', { rows: 2, placeholder: `Start a chat in ${this.project.name}`, 'aria-label': 'Message' });
    this.brain = false;
    const brainBtn = button('Brainstorming: plan together, nothing is run', { icon: 'brainstorm', iconOnly: true, kind: 'ghost composer-toggle brainstorm-toggle', onclick: () => {
      this.brain = !this.brain; brainBtn.classList.toggle('on', this.brain); brainBtn.setAttribute('aria-pressed', String(this.brain)); } });
    brainBtn.append(h('span', { class: 'toggle-text' }, 'Brainstorm'));
    const send = button('Send', { icon: 'send', iconOnly: true, kind: 'primary send-btn', onclick: () => this.start() });
    this.input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey && this.state.settings.send_with_enter !== false) { e.preventDefault(); this.start(); }
    });
    this.input.addEventListener('input', () => { this.input.style.height = 'auto'; this.input.style.height = Math.min(this.input.scrollHeight, 300) + 'px'; });
    const composer = h('div', { class: 'composer project-composer' }, this.input,
      h('div', { class: 'composer-bar' }, h('div', { class: 'composer-left' }, brainBtn), h('span', { class: 'spacer' }), h('div', { class: 'composer-right' }, send)));
    const main = h('div', { class: 'project-main' }, h('div', { class: 'project-head' }, h('h2', {}, this.project.name),
      this.project.instructions ? h('p', { class: 'muted project-intro' }, this.project.instructions.split('\n')[0].slice(0, 200)) : null),
    composer, this.chatsEl);
    this.side = h('aside', { class: 'project-side', 'aria-label': 'Project knowledge' },
      h('div', { class: 'project-side-head' }, h('strong', {}, 'Project knowledge')), this.folderBox(), this.page);
    container.append(h('div', { class: 'chat' }, top, h('div', { class: 'project-split' }, main, this.side)));
    this.renderChats();
    if (!(window.matchMedia && window.matchMedia('(pointer: coarse)').matches)) this.input.focus();
    await this.load();
  }

  start() {
    const text = this.input.value.trim();
    if (!text) return;
    this.input.value = '';
    this.hooks.newChat(this.pid === 'general' ? '' : this.pid, this.brain ? 'brainstorm' : '', { text, send: true });
  }

  renderChats() {
    if (!this.chatsEl) return;
    const mine = this.state.chats.filter((c) => !c.archived && (c.project || 'general') === this.pid)
      .sort((a, b) => (b.updated || b.created || 0) - (a.updated || a.created || 0));
    put(this.chatsEl, h('div', { class: 'project-chats-head' }, h('span', {}, mine.length ? `${mine.length} chat${mine.length > 1 ? 's' : ''}` : 'No chat yet')),
      mine.map((c) => {
        const row = h('button', { type: 'button', class: 'project-chat', onclick: () => this.hooks.openChat(c.id),
          oncontextmenu: (e) => { e.preventDefault(); this.hooks.chatMenu(row, c); } },
        c.mode === 'brainstorm' ? icon('brainstorm') : icon('chat'),
        h('span', { class: 'project-chat-title' }, c.title || 'New chat'),
        h('span', { class: 'project-chat-when muted' }, this.hooks.shortAgo ? this.hooks.shortAgo(c.updated || c.created) : ''));
        return row;
      }));
  }

  folderBox() {
    const p = this.project;
    if (this.pid === 'general') return null;
    return h('div', { class: 'lib-section project-folder' }, h('h3', {}, icon('folder'), 'Folder'),
      p.folder ? h('p', {}, h('code', { title: p.folder }, p.folder))
        : h('p', { class: 'muted small-text' }, 'No folder yet. With a folder, Mona works in it; a git repository gets one worktree (branch) per chat, which you review with Review changes.'),
      h('div', { class: 'row' }, button(p.folder ? 'Change…' : 'Choose a folder…', { kind: 'small', icon: 'folder-open', onclick: async () => {
        const { chooseFolder } = await import('./home.js');
        const f = await chooseFolder('Folder of the project', p.folder || '');
        if (!f) return;
        try { Object.assign(p, await api.patch(`/api/v1/projects/${p.id}`, { folder: f })); this.mount(clear(this.container), this.pid); }
        catch (e) { toast(e.message, 'error'); }
      } }), /^(\/|~|[A-Za-z]:[\\/])/.test(p.folder || '') ? button('Open in Code', { kind: 'small', icon: 'code', onclick: () => { location.hash = '#/code'; setTimeout(() => window.dispatchEvent(new CustomEvent('mona-open-folder', { detail: p.folder })), 50); } }) : null),
      p.instructions !== undefined ? this.projectInstructions() : null);
  }

  projectInstructions() {
    const p = this.project;
    const area = h('textarea', { rows: 4, 'aria-label': 'Instructions for every chat' }, p.instructions || '');
    return h('div', { class: 'project-instr' }, h('h3', {}, icon('notes'), 'Instructions for every chat'),
      area, h('div', { class: 'row' }, button('Save', { kind: 'small', onclick: async () => {
        try { Object.assign(p, await api.patch(`/api/v1/projects/${p.id}`, { instructions: area.value })); area.defaultValue = area.value; toast('Saved'); }
        catch (e) { toast(e.message, 'error'); }
      } })));
  }

  refresh() { if (this.pid) this.load(); }

  onEvent(e) {
    if (e.type === 'chats.changed' && this.chatsEl && document.body.contains(this.chatsEl)) setTimeout(() => this.renderChats(), 300);
    if (e.type === 'library.changed' && (!e.project || e.project === this.pid) && document.body.contains(this.page)) this.load();
  }

  async load() {
    let lib;
    try { lib = await api.get(`/api/v1/projects/${this.pid}/library`); } catch (e) { put(this.page, h('p', { class: 'muted' }, e.message)); return; }
    this.lib = lib;
    let instructions = '';
    try {
      const r = await api.request('GET', `/api/v1/projects/${this.pid}/library/file?path=instructions.md`, undefined, { raw: true });
      instructions = await r.text();
    } catch {}
    const files = lib.files || [];
    put(this.page,
      lib.missing && lib.missing.length ? h('div', { class: 'banner' }, icon('warning'),
        h('span', {}, `Values the playbooks need but you have not given yet: ${lib.missing.join(', ')}. Fill them in below, or the assistant asks you the first time.`)) : null,
      this.instructionsSection(instructions),
      ...SECTIONS.map(([key, ic, title, text]) => this.filesSection(key, ic, title, text, files.filter((f) => f.section === key))),
      this.otherFiles(files),
      this.valuesSection('me', 'user', 'Your details', 'Used by every project: name, address, e-mail, phone, employee number … Saved only on this computer.', lib.me || {}, lib.missing.filter((k) => k.startsWith('me.')).map((k) => k.slice(3))),
      this.valuesSection('project', 'key', 'Project values', 'Values only this project uses: a supervisor\'s name and e-mail, the HR address, an account number …', lib.values || {}, lib.missing.filter((k) => !k.startsWith('me.'))),
      this.watchesSection(lib.watches || []),
      this.privateFiles(files),
      h('div', { class: 'lib-section' }, h('p', { class: 'muted small-text' }, 'Folder on the engine computer: ', h('code', {}, lib.folder))));
  }

  instructionsSection(text) {
    const area = h('textarea', { 'aria-label': 'instructions.md' }, text);
    return h('div', { class: 'lib-section lib-editor' }, h('h3', {}, icon('notes'), 'Instructions (instructions.md)'),
      h('p', { class: 'muted small-text' }, 'How the assistant works in this project, in your own words. It reads this at the start of every chat here.'),
      area, h('div', { class: 'row' }, button('Save instructions', { kind: 'primary', icon: 'check', onclick: async () => {
        await api.put(`/api/v1/projects/${this.pid}/library/file`, { path: 'instructions.md', content: area.value }).catch((e) => toast(e.message, 'error'));
        toast('Instructions saved');
      } })));
  }

  filesSection(key, ic, title, text, files) {
    const input = h('input', { type: 'file', multiple: true, class: 'sr-only', onchange: (e) => this.addFiles(e.target.files, key) });
    const drop = h('div', { class: 'lib-drop', role: 'button', tabindex: '0', onclick: () => input.click(),
      onkeydown: (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); input.click(); } } },
    icon('upload'), key === 'playbooks' ? ' Drop .md playbooks here, or click to choose' : ' Drop files here (any type), or click to choose');
    drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('drop-hint'); });
    drop.addEventListener('dragleave', () => drop.classList.remove('drop-hint'));
    drop.addEventListener('drop', (e) => { e.preventDefault(); drop.classList.remove('drop-hint'); this.addFiles(e.dataTransfer.files, key); });
    this[`progress_${key}`] = h('div', { class: 'lib-files' });
    return h('div', { class: 'lib-section' }, h('h3', {}, icon(ic), title,
      key === 'playbooks' ? button('New playbook', { icon: 'plus', kind: 'small', onclick: () => this.newPlaybook() }) : null),
    h('p', { class: 'muted small-text' }, text),
    h('div', { class: 'lib-files' }, files.map((f) => this.card(f)), this[`progress_${key}`]), drop, input);
  }

  otherFiles(files) {
    const rest = files.filter((f) => !['playbooks', 'templates', 'instructions', 'private', 'outputs', 'inbox'].includes(f.section));
    if (!rest.length) return null;
    return h('div', { class: 'lib-section' }, h('h3', {}, icon('folder'), 'Other files'),
      h('div', { class: 'lib-files' }, rest.map((f) => this.card(f))));
  }

  privateFiles(files) {
    const mine = files.filter((f) => ['outputs', 'inbox'].includes(f.section)).sort((a, b) => b.modified - a.modified).slice(0, 30);
    if (!mine.length) return null;
    return h('div', { class: 'lib-section' }, h('h3', {}, icon('inbox'), 'Filled copies and received files'),
      h('p', { class: 'muted small-text' }, 'Made by the assistant (outputs) or saved from e-mails (inbox). Private: never shared.'),
      h('div', { class: 'lib-files' }, mine.map((f) => this.card(f, true))));
  }

  card(f, privateFile = false) {
    const open = () => (f.path.endsWith('.md') && !privateFile ? this.editText(f.path) : openUrl(this.fileUrl(f.path), f.name));
    return fileCard(f, { compact: true, meta: `${humanSize(f.size)} · ${new Date(f.modified * 1000).toLocaleDateString()}`,
      onOpen: open,
      onRemove: async () => {
        if (await confirmDialog('Remove file', `Move “${f.path}” to the project's trash?`, 'Remove', 'danger solid')) {
          await api.del(`/api/v1/projects/${this.pid}/library/file?path=${encodeURIComponent(f.path)}`).catch((e) => toast(e.message, 'error'));
          this.load();
        }
      } });
  }

  fileUrl(path) { return `/api/v1/projects/${this.pid}/library/file?path=${encodeURIComponent(path)}`; }

  async addFiles(list, section) {
    const box = this[`progress_${section}`];
    const names = (this.lib.files || []).map((f) => f.path);
    for (const file of list || []) {
      const entry = { name: file.name, size: file.size, status: 'uploading', progress: 0 };
      const replacing = names.includes(`${section}/${file.name}`);
      const draw = () => { const el = fileCard(entry, { status: entry.status, progress: entry.progress, error: entry.error,
        meta: entry.status === 'error' ? entry.error : replacing ? 'Replaces the old version (archived)' : undefined, compact: true });
      if (entry.el) entry.el.replaceWith(el); else box.append(el); entry.el = el; };
      draw();
      try {
        const r = await upload(file, (fr) => { entry.progress = fr; draw(); }, `/api/v1/projects/${this.pid}/library/upload?section=${encodeURIComponent(section)}`);
        entry.status = 'ready';
        toast(r.private ? `${file.name}: ${r.values.length} private value(s) saved on this computer (the file itself is not kept)`
          : replacing ? `${file.name} replaced (the old version is archived)` : `${file.name} added to the project`);
      } catch (e) { entry.status = 'error'; entry.error = e.message; }
      draw();
    }
    setTimeout(() => this.load(), 600);
  }

  async editText(path) {
    let text = '';
    try { text = await (await api.request('GET', this.fileUrl(path), undefined, { raw: true })).text(); } catch {}
    const area = h('textarea', { rows: 22, style: { font: '13px/1.5 var(--mono)', width: '100%' } }, text);
    const r = await dialog(path, h('div', {}, area), [{ label: 'Cancel' }, { label: 'Save', kind: 'primary', value: () => 'save' }]);
    if (r === 'save') {
      await api.put(`/api/v1/projects/${this.pid}/library/file`, { path, content: area.value }).catch((e) => toast(e.message, 'error'));
      this.load();
    }
  }

  async newPlaybook() {
    const name = await promptDialog('New playbook', 'Short name (e.g. expenses, telework-form, order)');
    if (!name) return;
    const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'playbook';
    const body = `# ${name}\n\nWhen: …\n\nInputs: …\n\nSteps:\n1. …\n\nE-mail: to {{…}}, subject …\n`;
    await api.put(`/api/v1/projects/${this.pid}/library/file`, { path: `playbooks/${slug}.md`, content: body }).catch((e) => toast(e.message, 'error'));
    await this.load();
    this.editText(`playbooks/${slug}.md`);
  }

  valuesSection(scope, ic, title, text, values, missing) {
    const rows = h('tbody');
    const addRow = (k = '', v = '', isMissing = false) => {
      const key = h('input', { type: 'text', value: k, placeholder: scope === 'me' ? 'name' : 'supervisor.email', 'aria-label': 'Name' });
      const val = h('input', { type: 'text', value: v, placeholder: isMissing ? 'needed by a playbook' : 'value', 'aria-label': 'Value' });
      const tr = h('tr', { class: isMissing ? 'missing' : '' }, h('td', {}, key), h('td', {}, val),
        h('td', {}, button('Remove', { icon: 'close', iconOnly: true, kind: 'ghost small', onclick: () => tr.remove() })));
      rows.append(tr);
    };
    for (const [k, v] of Object.entries(values)) addRow(k, v);
    for (const k of missing || []) if (!(k in values)) addRow(k, '', true);
    const save = async () => {
      const out = {};
      for (const tr of rows.querySelectorAll('tr')) {
        const [k, v] = [...tr.querySelectorAll('input')].map((i) => i.value.trim());
        if (k && v) out[k] = v;
      }
      try { await api.put(`/api/v1/projects/${this.pid}/library/values`, { scope, values: out, replace: true }); toast(`${title} saved`); this.load(); }
      catch (e) { toast(e.message, 'error'); }
    };
    const input = h('input', { type: 'file', accept: '.json', class: 'sr-only', onchange: (e) => this.addFiles(e.target.files, 'templates') });
    return h('div', { class: 'lib-section' }, h('h3', {}, icon(ic), title), h('p', { class: 'muted small-text' }, text),
      h('div', { class: 'private-note' }, icon('shield'), h('span', {}, 'Private: kept only on this computer, never in a shared project and never on GitHub. ' +
        `You can also load a ${scope === 'me' ? 'me' : 'profile'}.private.json file here.`)), input,
      h('table', { class: 'values-table' }, rows),
      h('div', { class: 'row', style: { marginTop: '8px' } }, button('Add a value', { icon: 'plus', kind: 'small', onclick: () => addRow() }),
        button(`Load ${scope === 'me' ? 'me' : 'profile'}.private.json`, { icon: 'import', kind: 'small', onclick: () => input.click() }),
        button('Save', { kind: 'primary small', icon: 'check', onclick: save })));
  }

  watchesSection(watches) {
    if (!watches.length) return null;
    return h('div', { class: 'lib-section' }, h('h3', {}, icon('inbox'), 'Waiting for e-mails'),
      h('p', { class: 'muted small-text' }, 'When one of these arrives, its chat continues by itself. E-mails it prepares still wait for your Send.'),
      ...watches.map((w) => h('div', { class: 'row', style: { justifyContent: 'space-between' } },
        h('span', {}, `${w.from ? 'From ' + w.from : 'Any sender'}${w.subject ? ' · “' + w.subject + '”' : ''} — then: ${w.then.slice(0, 120)} (until ${w.expires.slice(0, 10)})`),
        button('Stop waiting', { kind: 'small', onclick: async () => { await api.del('/api/v1/watches/' + w.id); this.load(); } }))));
  }

  async share() {
    const lib = this.lib || {};
    const shared = (lib.files || []).filter((f) => !f.private);
    const r = await dialog('Share this project', h('div', {},
      h('p', {}, `The .zip holds the instructions, ${shared.filter((f) => f.section === 'playbooks').length} playbook(s) and ${shared.filter((f) => f.section === 'templates').length} kept file(s), and the names of the values the playbooks need.`),
      h('div', { class: 'private-note' }, icon('shield'), h('span', {}, 'Left out: your details, the project values, filled copies and received e-mail files. Whoever imports it is asked for their own values.')),
      h('p', { class: 'muted small-text' }, 'Check the kept files: a template you filled in yourself would still contain what you typed into it.')),
    [{ label: 'Cancel' }, { label: 'Download .zip', kind: 'primary', icon: 'download', value: () => 'go' }]);
    if (r === 'go') openUrl(`/api/v1/projects/${this.pid}/export`, `${(this.project.name || 'project').replace(/[^\w.-]+/g, '_')}.agent-hub-project.zip`);
  }
}

// Import a shared project (.zip) as a new project; returns it.
export async function importProject(file) {
  const r = await api.request('POST', `/api/v1/projects/import?name=`, file, { type: 'application/zip' });
  return r;
}
