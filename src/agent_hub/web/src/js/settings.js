// Settings: every AI option lives here (a host app duplicates none of it). The pages, their one-sentence intros and
// the search texts come from the engine (agent_hub.settings_layout, shared with the native window): General, AI
// accounts, Agents, Models & usage, Permissions, Mode & server, Skills, Calendar · To-do · Email, Voice, Updates,
// About, and the host app's own pages (named by what they contain, e.g. Literature) when running inside a host app.
// Older page addresses still open the right page.
import { api, Client } from './api.js';
import { h, icon, button, clear, toast, dialog, confirmDialog, toggle, select, field, put, markdown } from './ui.js';
import { bridge, call, hostTheme } from './bridge.js';
import { reinstallNote } from './save.js';
import { THEMES, findTheme, applyTheme, themeChoice } from './themes.js';
import { subscribePush, unsubscribePush, pushState } from './push.js';
import { guideView, diagram } from './guide.js';
import { chooseFolder } from './home.js';
import { VERSIONS, EFFORT_LABELS, effortsFor, agentMark } from './picker.js';

const FALLBACK_PAGES = [
  ['general', 'General', 'settings'], ['accounts', 'AI accounts', 'key'], ['agents', 'Agents', 'users'],
  ['routing', 'Models & usage', 'usage'], ['permissions', 'Permissions', 'shield'], ['privacy', 'Privacy & offline AI', 'eye-off'], ['mode', 'Mode & server', 'server'],
  ['research', 'Research sources', 'book'], ['commands', 'Commands', 'prompt'], ['code', 'Code', 'code'], ['skills', 'Skills', 'skill'], ['calendar', 'Calendar', 'calendar'], ['todo', 'To-do', 'todo'], ['email', 'Email', 'mail'],
  ['voice', 'Voice', 'mic'], ['newspaper', 'Purrview', 'newspaper'],
  ['personalization', 'Personalisation', 'palette'], ['devices', 'Devices', 'devices'],
  ['github', 'GitHub', 'branch'], ['updates', 'Updates', 'download'], ['about', 'About', 'info'],
].map(([key, title, ic]) => ({ key, title, icon: ic, intro: '' }));
// 0.4 page names → 0.5 pages
const OLD = { models: 'accounts', usage: 'routing', devices: 'mode', notifications: 'general', profile: 'general',
  worktrees: 'code', organizer: 'calendar', mail: 'email' };
const SERVER_SUMMARY = ['Your server runs the agents, so they keep working when your PC is off.',
  'Your phone and PC reach it through Tailscale, a private network.', 'Nothing is open to the internet.'];
// each page: [section title ('' = none), builder]
const SECTIONS = {
  general: [['Interface', 'page_general'], ['Start', 'sec_start'], ['Files', 'sec_files'], ['Notifications', 'page_notifications'],
    ['Back up and move', 'sec_backup'], ['Export and import settings', 'sec_share'], ['Share a profile', 'page_profile']],
  accounts: [['Cloud subscriptions', 'sec_subscriptions'], ['Claude Code and Codex', 'sec_agents'], ['API keys and local models', 'page_models']],
  agents: [['', 'sec_specialists']],
  research: [['Zotero', 'sec_zotero'], ['Consensus', 'sec_consensus'], ['Research agents', 'sec_research_agents']],
  commands: [['', 'page_commands']],
  code: [['Editor', 'sec_code_editor'], ['Python', 'sec_code_python'], ['Access', 'sec_code_access'], ['Git', 'sec_worktrees_advanced'], ['', 'sec_code_latex']],
  routing: [['New chats', 'page_routing'], ['Usage rings', 'sec_rings'], ['Observed usage', 'page_usage']],
  permissions: [['', 'page_permissions']],
  // 0.33: what leaves this computer, a filter you can test, and a model that works offline
  privacy: [['Protections', 'sec_privacy_protect'], ['What leaves this computer', 'sec_privacy_out'], ['Test the filter', 'sec_privacy_test'],
    ['Spelling and grammar', 'sec_grammar_local'], ['Offline AI', 'sec_local_ai']],
  mode: [['', 'page_mode'], ['Server guide', 'sec_guide'], ['Devices', 'page_devices']],
  personalization: [['Theme', 'sec_themes'], ['Usage', 'sec_usage_icons']],
  devices: [['', 'page_devices']],
  skills: [['', 'page_skills']],
  calendar: [['', 'page_calendar']],
  todo: [['', 'page_todo']],
  email: [['', 'page_email']],
  voice: [['', 'page_voice']],
  newspaper: [['', 'np_intro'], ['Schedule', 'np_schedule'], ['Edition', 'np_edition'], ['Interests', 'np_interests'],
    ['Sources', 'np_sources'], ['Writing model & budget', 'np_model'], ['Library access', 'np_library'],
    ['Printing', 'np_printing'], ['Feed & notifications', 'np_feed'], ['Writing notes', 'np_notes'],
    ['Research crew', 'np_crew']],
  updates: [['', 'page_updates']],
  github: [['', 'page_github']],
  about: [['', 'page_about']],
};
// 0.19: the settings pages in groups (a page not named here, such as a host's page, goes to "Pages")
const NAV_GROUPS = [
  ['Basics', ['general', 'personalization', 'voice']],
  ['AI', ['accounts', 'agents', 'routing', 'permissions', 'privacy', 'skills', 'commands', 'research']],
  ['Pages', null],
  ['System', ['mode', 'devices', 'github', 'updates', 'about']],
];
// pages whose sections fold (the first one open): long pages become a short list of what can be set
const FOLD_FROM = 4;
const AGENT_CARDS = [
  ['claude', 'Claude Code', 'prompt', "Anthropic's coding agent, uses your Claude subscription.", 'npm install -g @anthropic-ai/claude-code', 'claude auth login'],
  ['codex', 'Codex', 'run', "OpenAI's agent, uses your ChatGPT subscription.", 'npm install -g @openai/codex', 'codex login'],
];
// the same three states as the native window (settings_sections.agent_state)
export function agentState(key, acc) {
  const info = acc[key] || {};
  const installed = !!info.installed;
  const signed = !!info.signed_in;
  if (!installed) return ['missing', 'Not installed'];
  if (!signed) return ['signed-out', 'Installed, not signed in'];
  return ['ready', 'Installed and signed in'];
}
// a collapsed "Advanced" part with the line chevron icon
export function collapsible(title, ...children) {
  return h('details', { class: 'collapsible' }, h('summary', {}, icon('chevron-down', 'chev'), h('span', {}, title)),
    h('div', { class: 'collapsible-body' }, ...children));
}

export class SettingsView {
  constructor(state, hooks) { this.state = state; this.hooks = hooks; this.layout = null; }

  close() { if (this.hooks.close) this.hooks.close(); else history.back(); }

  async loadLayout() {
    if (this.layout) return this.layout;
    let host = { label: '', pages: [] };
    if (bridge()) { try { host = JSON.parse(await call('hostPages')) || host; } catch {} }
    try {
      const pages = (host.pages || []).map((x) => ({ title: x.title, icon: x.icon || '', intro: x.intro || '', place: x.place || 'page' }));
      this.layout = await api.get('/api/v1/settings/layout' + (pages.length ? '?pages=' + encodeURIComponent(JSON.stringify(pages)) : ''));
    } catch { this.layout = { pages: FALLBACK_PAGES, entries: [] }; }
    this.host = host;
    return this.layout;
  }

  async mount(container, page) {
    const layout = await this.loadLayout();
    const keys = layout.pages.map((p) => p.key);
    page = OLD[page] || page;
    this.page = keys.includes(page) ? page : 'general';
    this.search = h('input', { type: 'search', class: 'settings-search', placeholder: 'Search settings', 'aria-label': 'Search settings',
      oninput: () => this.filter() });
    this.navItems = layout.pages.map((p) => h('button', { class: 'nav-item' + (p.key === this.page ? ' active' : ''), type: 'button',
      'data-page': p.key, title: p.intro, onclick: () => { location.hash = '#/settings/' + p.key; } }, icon(p.icon), h('span', {}, p.title)));
    // 0.19: the pages in four groups (the same pages as before), so the list reads at a glance
    const grouped = [];
    this.navGroups = [];
    for (const [name, keys] of NAV_GROUPS) {
      const items = this.navItems.filter((b) => (keys ? keys.includes(b.dataset.page) : !NAV_GROUPS.some(([, k]) => k && k.includes(b.dataset.page))));
      items.sort((a, b) => (keys ? keys.indexOf(a.dataset.page) - keys.indexOf(b.dataset.page) : 0));
      if (!items.length) continue;
      const label = h('div', { class: 'nav-group' }, name);
      this.navGroups.push([label, items]);
      grouped.push(label, ...items);
    }
    this.nav = h('nav', { class: 'settings-nav', 'aria-label': 'Settings pages' }, h('div', { class: 'side-section' }, 'Settings'),
      h('div', { class: 'settings-search-row' }, this.search), grouped);
    this.body = h('div', { class: 'settings-page' });
    // 0.27: Settings closes like a sheet: the cross where the gear always is (or Esc, or Ctrl+,) goes back to where you were
    container.append(h('div', { class: 'chat' }, h('div', { class: 'topbar' }, this.hooks.menuButton(),
      h('div', { class: 'titles' }, h('h1', {}, 'Settings')),
      button('Close settings (Esc)', { icon: 'close', iconOnly: true, kind: 'ghost settings-close', onclick: () => this.close() })),
    h('div', { class: 'settings', style: { flex: 1, minHeight: 0 } }, this.nav, this.body)));
    this.render();
  }

  // Search every option: labels, help texts (tooltips), sections and page names. Pages without a match are hidden and
  // the matching options are listed; choosing one opens its page.
  filter() {
    const words = this.search.value.toLowerCase().split(/\s+/).filter(Boolean);
    const titles = Object.fromEntries(this.layout.pages.map((p) => [p.key, p.title]));
    const hits = words.length ? this.layout.entries.filter((e) => titles[e.page] &&
      words.every((w) => [e.label, e.help, e.section, titles[e.page], e.key].join(' ').toLowerCase().includes(w))) : [];
    const pagesHit = new Set(hits.map((e) => e.page));
    for (const b of this.navItems) b.hidden = words.length > 0 && !pagesHit.has(b.dataset.page);
    for (const [label, items] of this.navGroups || []) label.hidden = items.every((b) => b.hidden);
    if (!words.length) { this.render(); return; }
    put(this.body, h('div', {}, h('h2', {}, 'Search'),
      hits.length ? h('div', { class: 'section search-results' }, hits.map((e) => h('button', { class: 'list-row result', type: 'button',
        onclick: () => { this.search.value = ''; for (const b of this.navItems) b.hidden = false; for (const [label] of this.navGroups || []) label.hidden = false;
          this.openSection = e.section; location.hash = '#/settings/' + e.page; if (this.page === e.page) this.render(); } },
        h('div', { class: 'grow' }, e.label, h('small', {}, `${titles[e.page]} › ${e.section}${e.help ? ' — ' + e.help : ''}`)))))
        : h('p', { class: 'muted' }, 'No setting matches.')));
  }

  refresh() { this.render(); }
  onEvent(e) { if (['devices.changed', 'skills.changed', 'research.changed'].includes(e.type) && this.state.view === 'settings') this.render(); }

  get conf() { return this.state.settings; }

  async save(fields) {
    try {
      this.state.settings = await api.put('/api/v1/settings', fields);
      toast('Saved');
    } catch (e) { toast(e.message, 'error'); }
    return this.state.settings;
  }

  async render() {
    if (!this.layout || !this.body) return;           // an event before the page has loaded: mount() renders it
    const spec = this.layout.pages.find((p) => p.key === this.page) || this.layout.pages[0];
    const page = clear(this.body).appendChild(h('div', {}));
    page.append(h('h2', {}, spec.title), spec.intro ? h('p', { class: 'muted page-intro' }, spec.intro) : null);
    // 0.13.1: every section starts at once, in its own place: a slow check no longer holds back the
    // sections below it
    const drawing = [];
    const sections = (spec.host ? [['', 'page_host']] : SECTIONS[spec.key]) || [];
    const fold = sections.filter(([t]) => t).length >= FOLD_FROM;
    let firstTitled = true;
    if (fold) {
      const all = button('Show all sections', { kind: 'ghost small fold-all', onclick: () => {
        const folds = [...page.querySelectorAll('details.settings-fold')];
        const open = folds.some((d) => !d.open);
        for (const d of folds) d.open = open;
        all.querySelector('span').textContent = open ? 'Close all sections' : 'Show all sections';
      } });
      page.append(h('div', { class: 'row fold-row' }, all));
    }
    const wanted = this.openSection;                    // a search result: its section is opened
    this.openSection = '';
    for (const [title, name] of sections) {
      const inner = h('div', {});
      let box;
      if (fold && title) {
        const key = `mona-settings-open:${spec.key}:${title}`;
        let open = firstTitled;
        try { const kept = localStorage.getItem(key); if (kept !== null) open = kept === '1'; } catch {}
        if (wanted) open = wanted === title;
        firstTitled = false;
        box = h('details', { class: 'settings-section settings-fold', open, 'data-section': title },
          h('summary', {}, icon('chevron-down', 'chev'), h('span', {}, title)), h('div', { class: 'fold-body' }, inner));
        box.addEventListener('toggle', () => { try { localStorage.setItem(key, box.open ? '1' : '0'); } catch {} });
      } else {
        box = h('div', { class: 'settings-section' });
        if (title) box.append(h('h3', { class: 'section-title' }, title));
        box.append(inner);
      }
      page.append(box);
      drawing.push((async () => {
        try {
          await this[name].call(this, inner, spec);
          inner.querySelectorAll(':scope > h2').forEach((x) => x.remove());          // older pages had their own title
        } catch (e) { inner.append(h('p', { class: 'muted' }, e.message)); }
      })());
    }
    await Promise.all(drawing);
  }

  // ------------------------------------------------------------ pages and sections
  page_general(p) {
    const c = this.conf;
    let theme = '';
    try { theme = localStorage.getItem('agent-hub-theme') || ''; } catch {}
    p.append(
      h('div', { class: 'section' },
        field('Interface', select([['native', 'Native window'], ['web', 'Web pages (this one)']], c.interface,
          (v) => this.save({ interface: v })), 'Applies the next time Mona starts.'),
        field('Start in', select([['chat', 'Chat'], ['code', 'Code']], c.app_mode || 'chat', (v) => this.save({ app_mode: v })),
          'The switch at the top left (Ctrl+.).'),
        hostTheme() ? null : field('Theme', select([['', 'Same as the system'], ['light', 'Light'], ['dark', 'Dark']], theme, (v) => {
          try { v ? localStorage.setItem('agent-hub-theme', v) : localStorage.removeItem('agent-hub-theme'); } catch {}
          if (v) document.documentElement.dataset.theme = v; else delete document.documentElement.dataset.theme;
          applyTheme(themeChoice(this.conf, hostTheme()), hostTheme());     // 0.14: Mona / Mona Night follow it
        })),
        toggle('Enter sends', c.send_with_enter !== false, (v) => this.save({ send_with_enter: v }), 'Shift+Enter adds a line. When off, Ctrl+Enter sends.'),
        toggle('Sort new chats', c.auto_sort !== 'off', (v) => this.save({ auto_sort: v ? 'ask' : 'off' }),
          'Suggest a project for a new chat that clearly fits one.'),
        h('div', { class: 'row' }, button('Keyboard shortcuts (F1)', { icon: 'keyboard', onclick: () => import('./keys.js').then((k) => k.shortcutsHelp()) }))));
  }

  // 0.14: export the settings to a file (no personal data, no secrets, no permissions), import such a file
  sec_share(p) {
    const interests = h('input', { type: 'checkbox' });
    const file = h('input', { type: 'file', accept: '.json,application/json', class: 'sr-only', onchange: async () => {
      const f = file.files[0];
      file.value = '';
      if (!f) return;
      let data;
      try { data = JSON.parse(await f.text()); } catch { toast('This file is not a Mona settings file.', 'error'); return; }
      try {
        const preview = await api.post('/api/v1/settings/import', { data });
        const label = (k) => (preview.labels || {})[k] || k.replace(/_/g, ' ');
        const names = [...preview.settings.map(label), ...preview.newspaper.map((k) => 'Purrview › ' + label(k))];
        if (!names.length) { toast('These settings are the same as yours: nothing to change.'); return; }
        const ok = await confirmDialog(`Import ${names.length} setting${names.length > 1 ? 's' : ''}?`,
          'They replace yours: ' + names.slice(0, 18).join(', ') + (names.length > 18 ? ` and ${names.length - 18} more` : '') +
          '. Your accounts, folders, permissions and secrets are never changed by a file.', 'Import');
        if (!ok) return;
        await api.post('/api/v1/settings/import', { data, apply: true });
        this.state.settings = await api.get('/api/v1/settings');
        this._np = null;
        toast('Settings imported');
        this.render();
      } catch (e) { toast(e.message, 'error'); }
    } });
    p.append(h('div', { class: 'section' },
      h('p', { class: 'small-text muted' }, 'A file with your settings, to give to someone or to use on another installation. It never ' +
        'contains your names, addresses, accounts, folders, server, printer or secrets, nor what agents may do without asking.'),
      h('label', { class: 'check-row small-text' }, interests, ' Include my Purrview interests (keywords, authors, journals, feeds)'),
      h('div', { class: 'row' },
        button('Export settings', { icon: 'download', onclick: async () => {
          try {
            const r = await api.request('GET', '/api/v1/settings/export' + (interests.checked ? '?interests=1' : ''), undefined, { raw: true });
            const url = URL.createObjectURL(await r.blob());
            const a = h('a', { href: url, download: `mona-settings-${new Date().toISOString().slice(0, 10)}.json` });
            document.body.append(a); a.click(); a.remove();
            setTimeout(() => URL.revokeObjectURL(url), 60000);
          } catch (e) { toast(e.message, 'error'); }
        } }),
        button('Import settings…', { icon: 'upload', onclick: () => file.click() }), file)));
  }

  // 0.10: Personalisation — the theme (kept in the settings: the same on every device, still chosen after a restart)
  sec_themes(p) {
    const chosen = this.conf.theme_name || '';
    const card = (id, name, note, vars) => {
      const v = vars || {};
      const swatch = h('div', { class: 'theme-swatch', style: { background: v['--window'] || 'var(--window)', borderColor: v['--border'] || 'var(--border)' } },
        h('span', { style: { background: v['--sidebar'] || 'var(--sidebar)' } }),
        h('span', { style: { background: v['--surface-alt'] || 'var(--surface-alt)' } }),
        h('span', { class: 'dot', style: { background: v['--accent'] || 'var(--accent)' } }),
        h('span', { class: 'line', style: { background: v['--text'] || 'var(--text)' } }));
      return h('button', { class: 'theme-card' + (id === chosen ? ' active' : ''), type: 'button', 'aria-pressed': String(id === chosen),
        onclick: async () => {
          // inside a host app, picking a theme here means: use it instead of the host's theme
          await this.save(hostTheme() ? { theme_name: id, host_theme: 'own' } : { theme_name: id });
          applyTheme(id, hostTheme()); this.render();
        } },
      swatch, h('strong', {}, name), h('small', {}, note));
    };
    const mona = findTheme('mona');
    const hostName = (this.host && this.host.label) || 'the host app';
    if (hostTheme()) p.append(h('div', { class: 'section' }, toggle(`Follow ${hostName}'s theme`, (this.conf.host_theme || 'follow') === 'follow',
      async (v) => { const s = await this.save({ host_theme: v ? 'follow' : 'own' }); applyTheme(themeChoice(s, true), true); this.render(); },
      `Mona takes ${hostName}'s colours and changes with them. Off: the theme picked below.`)));
    p.append(h('div', { class: 'theme-grid' },
      card('', 'Mona (automatic)', 'Mona by day, Mona Night by night, like the system.', mona.vars),
      THEMES.map((t) => card(t.id, t.name, t.note, t.vars)),
      card('classic', 'Classic', 'The warm look from before Mona.', null)),
    hostTheme() ? h('p', { class: 'muted small-text' }, `Inside ${(this.host && this.host.label) || 'a host app'}, "Mona (automatic)" uses its colours.`) : null);
  }

  sec_usage_icons(p) {
    const c = this.conf;
    p.append(h('div', { class: 'section' },
      field('Usage icons', select([['mona', 'Fish for Claude, kibble bowl for ChatGPT, yarn for the others'], ['rings', 'Rings']],
        c.usage_icons || 'mona', async (v) => { await this.save({ usage_icons: v }); this.hooks.refreshUsage && this.hooks.refreshUsage(); }),
      'Each one empties as the limit of its account is used: full, three quarters, half, nearly empty.')));
  }

  async sec_start(p) {
    const c = this.conf;
    p.append(h('div', { class: 'section' },
      toggle('Run in background', !!c.keep_running, (v) => this.save({ keep_running: v }),
        'Chats keep running after you close the window.'),
      h('div', { class: 'field' }, h('span', {}, 'Start with the system'), await this.serviceRow(),
        h('small', {}, 'Starts the engine when you log in.')),
      h('div', { class: 'row' }, button('Run first-run setup again', { icon: 'sparkle', onclick: async () => {
        await this.save({ first_run_done: false }); location.reload(); } }))));
  }

  async sec_files(p) {
    const c = this.conf;
    // 0.24: the default folder of new projects (LaTeX, presentations, posters, PDFs) and the first place an export
    // is saved; you are still asked each time
    let docs = {};
    try { docs = await api.get('/api/v1/docs/settings'); } catch {}
    const folderIn = h('input', { type: 'text', value: docs.documents_root || '', placeholder: docs.documents_home || '~/Documents/Mona', 'aria-label': 'Default folder' });
    const saveFolder = async (value) => {
      try { await api.patch('/api/v1/docs/settings', { documents_root: value }); toast(value ? 'Default folder: ' + value : 'Default folder: Documents › Mona'); if (bridge() && bridge().setSaveFolder) call('setSaveFolder', value || docs.documents_home || ''); }
      catch (e) { toast(e.message, 'error'); }
    };
    folderIn.addEventListener('change', () => saveFolder(folderIn.value.trim()));
    p.append(h('div', { class: 'section' },
      h('label', { class: 'field' }, h('span', {}, 'Default folder'), h('div', { class: 'row location-field' }, folderIn,
        button('Change…', { icon: 'folder-open', kind: 'small', onclick: async () => { const f = await chooseFolder('Default folder', folderIn.value.trim() || docs.documents_home || ''); if (f) { folderIn.value = f; saveFolder(f); } } })),
        h('small', {}, 'New LaTeX projects, presentations, posters and PDFs go here first (each in its own subfolder), and exports are saved here first. You are still asked each time. Empty: Documents › Mona.'))));
    const roots = h('textarea', { rows: 3, placeholder: 'One folder per line, e.g. ~/Downloads' }, (c.file_search_roots || []).join('\n'));
    p.append(h('div', { class: 'section' },
      toggle('Attach file paths', c.attach_paths !== false, (v) => this.save({ attach_paths: v }),
        'A file path written in a message is attached to it.'),
      h('label', { class: 'field' }, h('span', {}, 'Search folders'), roots,
        h('small', {}, 'Where the assistant looks for a file you name. Empty: Downloads, Desktop, Documents, then your home folder. Key and password files are never read.')),
      h('div', { class: 'row' }, button('Save folders', { onclick: () => this.save({ file_search_roots: roots.value.split('\n').map((s) => s.trim()).filter(Boolean) }) }))));
    // 0.26: 3D printing
    const slicer = h('input', { type: 'text', value: c.slicer_path || '', placeholder: 'found by itself', onchange: () => this.save({ slicer_path: slicer.value.trim() }) });
    p.append(h('div', { class: 'section' }, h('h2', {}, '3D printing'),
      toggle('Ask before Mona prints', c.print_ask !== false, (v) => this.save({ print_ask: v }), 'A print Mona starts, continues or stops waits for your tap on its card.'),
      h('label', { class: 'field' }, h('span', {}, 'Slicer'), slicer, h('small', {}, 'Your own slicer on the computer where Mona runs: the program, or its unpacked folder. Empty: found by itself, or installed on the Printers page.')),
      h('div', { class: 'row' }, button('Open the Printers page', { icon: 'printer3d', onclick: () => { location.hash = '#/workshop/printers'; } }))));
    // 0.28: Purrsuit — the animations of a lesson are rendered by Manim on the computer where Mona runs
    const manim = h('div', { class: 'section' }, h('h2', {}, 'Purrsuit'));
    p.append(manim);
    const quality = h('select', { 'aria-label': 'Animation quality', onchange: () => this.save({ manim_quality: quality.value }) },
      [['low', 'Low (fastest)'], ['medium', 'Medium (720p)'], ['high', 'High (1080p)']].map(([v, t]) => h('option', { value: v, selected: (c.manim_quality || 'medium') === v }, t)));
    const py = h('input', { type: 'text', value: c.manim_python || '', placeholder: 'found by itself', onchange: () => this.save({ manim_python: py.value.trim() }) });
    const status = h('div', { class: 'list-row' });
    const show = async () => {
      let st = {};
      try { st = await api.get('/api/v1/learn/manim'); } catch (e) { put(status, h('small', {}, e.message)); return; }
      const inst = st.install || {};
      put(status, h('div', { class: 'grow' }, st.available ? 'Manim is ready' : 'Manim is not installed',
        h('small', {}, st.available ? (st.latex ? 'Formulas in animations: LaTeX is installed.' : 'Formulas in animations are written as text: LaTeX (with dvisvgm) is not installed.')
          : inst.error || inst.log || 'Mona installs it by herself in her own folder after an update (nothing to run). Curves with sliders work without it.')),
      st.available ? null : button(inst.running ? 'Installing…' : inst.error ? 'Try again' : 'Install Manim now', { icon: 'download', kind: 'small', disabled: !!inst.running, onclick: async () => {
        try { await api.post('/api/v1/learn/manim/install'); } catch (e) { toast(e.message, 'error'); } show(); } }));
      if (inst.running) setTimeout(() => { if (status.isConnected) show(); }, 4000);
    };
    show();
    manim.append(status,
      h('label', { class: 'field' }, h('span', {}, 'Animation quality'), quality, h('small', {}, 'Lesson animations: low is fastest, high is sharpest.')),
      h('label', { class: 'field' }, h('span', {}, 'Manim Python'), py, h('small', {}, 'A Python that has Manim, on the computer where Mona runs. Empty: found by itself.')));
  }

  sec_backup(p) {
    p.append(h('div', { class: 'section' }, h('p', { class: 'muted' }, 'Move your chats and settings to another computer, without secrets.'),
    h('div', { class: 'row' }, button('Export setup (.zip)', { icon: 'export', onclick: () => this.exportSetup() }),
      this.state.device && this.state.device.kind === 'local' ? button('Import a setup…', { icon: 'import', onclick: () => this.importSetup() }) : null)));
  }

  async sec_subscriptions(p) {
    let a = { lines: [], accounts: {} };
    try { a = await api.get('/api/v1/accounts'); } catch {}
    const row = (title, line, signed, installed, cmd) => h('div', { class: 'list-row' },
      h('div', { class: 'grow' }, title, h('small', {}, line)),
      installed && !signed ? h('code', { class: 'small-text' }, cmd) : null);
    const acc = a.accounts || {};
    p.append(h('div', { class: 'section' },
      h('p', { class: 'muted small-text' }, 'A claude.ai or chatgpt.com subscription works through its agent: Claude Code or Codex.'),
      row('Claude subscription', a.lines[0] || '', (acc.claude || {}).signed_in, (acc.claude || {}).installed, 'claude auth login'),
      row('ChatGPT subscription (Codex)', a.lines[1] || '', (acc.codex || {}).signed_in, (acc.codex || {}).installed, 'codex login'),
      h('div', { class: 'row' }, button('Refresh accounts', { icon: 'refresh', onclick: async () => {
        try { await api.post('/api/v1/accounts/refresh'); toast('Looked again'); this.render(); } catch (e) { toast(e.message, 'error'); }
      } }))));
  }

  async sec_agents(p) {
    let a = { lines: [], accounts: {} };
    try { a = await api.get('/api/v1/accounts'); } catch {}
    const acc = a.accounts || {};
    const result = h('p', { class: 'muted small-text', role: 'status' });
    for (const [key, title, ic, purpose, install, login] of AGENT_CARDS) {
      const [state, line] = agentState(key, acc);
      const label = { missing: 'Install help', 'signed-out': 'Sign in', ready: 'Test' }[state];
      const act = async () => {
        if (state === 'missing') { dialog('Install ' + title, h('div', {}, h('p', {}, 'Install it with npm (Node.js 20 or later) on the computer where the engine runs:'),
          h('pre', { class: 'notes-text' }, install), h('p', { class: 'muted' }, 'Then sign in, and press Look again under Advanced.')), [{ label: 'Close' }]); return; }
        if (state === 'signed-out') { dialog('Sign in to ' + title, h('div', {}, h('p', {}, 'Run this in a terminal on the computer where the engine runs:'),
          h('pre', { class: 'notes-text' }, login), h('p', { class: 'muted' }, 'Then press Look again under Advanced.')), [{ label: 'Close' }]); return; }
        result.textContent = 'Testing…';
        try { const r = await api.post('/api/v1/accounts/refresh'); result.textContent = `${title}: ${agentState(key, r.accounts || {})[1]}.`; }
        catch (e) { result.textContent = e.message; }
      };
      const idx = { claude: 0, codex: 1 }[key];
      const adv = collapsible('Advanced',
        h('p', { class: 'muted small-text' }, a.lines[idx] || ''),
        h('p', { class: 'small-text' }, 'Install command: ', h('code', {}, install)),
        h('p', { class: 'small-text' }, 'Sign in: ', h('code', {}, login)),
        h('div', { class: 'row' }, button('Look again', { icon: 'refresh', onclick: async () => {
          try { await api.post('/api/v1/accounts/refresh'); this.render(); } catch (e) { toast(e.message, 'error'); } } })));
      p.append(h('div', { class: 'section agent-card', 'data-agent': key },
        h('div', { class: 'agent-head' }, icon(ic, 'agent-icon'), h('div', { class: 'grow' }, h('h3', {}, title), h('p', {}, purpose),
          h('p', { class: 'agent-status' + (state === 'ready' ? '' : ' muted') }, line)),
        button(label, { kind: 'primary', onclick: act })), adv));
    }
    p.append(result);
    p.append(this.moreAccounts());
  }

  // 0.27: more than one Claude or ChatGPT account (work and personal …): each its own sign-in folder, its own usage
  // and "one at a time", picked in the message box like a model
  moreAccounts() {
    const list = (this.conf.agent_accounts || []).slice();
    const backends = this.state.backends || [];
    const save = async (next) => { await this.save({ agent_accounts: next }); if (this.hooks.reload) await this.hooks.reload(); this.render(); };
    const signIn = (a, b) => {
      const home = (b && b.account_home) || '(the account folder)';
      const claude = a.kind === 'claude-code';
      const cmd = claude ? `CLAUDE_CONFIG_DIR="${home}" claude` : `CODEX_HOME="${home}" codex login --device-auth`;
      const docker = claude ? `docker compose exec agent-hub env CLAUDE_CONFIG_DIR="${home}" claude` : `docker compose exec agent-hub env CODEX_HOME="${home}" codex login --device-auth`;
      dialog(`Sign in: ${a.name}`, h('div', {},
        h('p', {}, `Run this in a terminal where Mona's engine runs${claude ? ', then type /login and follow the link' : ' and follow the link'} with your ${a.name} account:`),
        h('pre', { class: 'notes-text copyable' }, cmd),
        h('p', { class: 'muted small-text' }, 'On a server in Docker (in the folder of docker-compose.yml):'),
        h('pre', { class: 'notes-text copyable' }, docker),
        h('p', { class: 'muted small-text' }, 'A terminal beside any chat (the terminal button at the top of a chat) works too. Then press Look again.')),
      [{ label: 'Close' }, { label: 'Look again', kind: 'primary', value: async () => { await api.post('/api/v1/backends/refresh').catch(() => {}); if (this.hooks.reload) await this.hooks.reload(); this.render(); } }]);
    };
    const rows = list.map((a, i) => {
      const b = backends.find((x) => x.key === `${a.kind}@${a.id}`);
      const ready = b && b.ready !== false;
      return h('div', { class: 'list-row account-row' }, icon(a.kind === 'claude-code' ? 'prompt' : 'run'),
        h('div', { class: 'grow' }, h('strong', {}, a.name), h('div', { class: 'muted small-text' },
          `${a.kind === 'claude-code' ? 'Claude Code' : 'Codex'} · ${ready ? 'signed in' : 'not signed in yet'}`)),
        button(ready ? 'Sign in again' : 'Sign in', { kind: ready ? 'small' : 'primary small', onclick: () => signIn(a, b) }),
        button('Rename', { icon: 'rename', iconOnly: true, kind: 'ghost small', onclick: async () => {
          const { promptDialog } = await import('./ui.js');
          const n = await promptDialog('Rename the account', 'Name', a.name);
          if (n && n.trim()) { const next = list.slice(); next[i] = { ...a, name: n.trim() }; save(next); }
        } }),
        button('Remove', { icon: 'trash', iconOnly: true, kind: 'ghost small', onclick: async () => {
          if (await confirmDialog('Remove this account?', `${a.name} is no longer offered in the message box. Its sign-in folder stays on the engine computer until you delete it.`, 'Remove', 'danger solid')) save(list.filter((x) => x !== a));
        } }));
    });
    const add = (kind) => async () => {
      const { promptDialog } = await import('./ui.js');
      const n = await promptDialog(kind === 'claude-code' ? 'Another Claude account' : 'Another ChatGPT account', 'Name (e.g. Work)', '');
      if (!n || !n.trim()) return;
      const id = Math.random().toString(36).slice(2, 8).replace(/[^a-z0-9]/g, 'x').padEnd(6, 'x');
      await save(list.concat({ id, kind, name: n.trim() }));
      const a = { id, kind, name: n.trim() };
      signIn(a, (this.state.backends || []).find((x) => x.key === `${kind}@${id}`));
    };
    return h('div', { class: 'section more-accounts' }, h('h3', {}, 'More accounts'),
      h('p', { class: 'muted small-text' }, 'Another Claude or ChatGPT account, for example work and personal. Each one signs in on its own, keeps its own usage ' +
        'and works in parallel with the others; you switch between them in the message box, like a model.'),
      rows.length ? h('div', { class: 'list' }, rows) : null,
      h('div', { class: 'row' }, button('Add a Claude account', { icon: 'plus', kind: 'small', onclick: add('claude-code') }),
        button('Add a ChatGPT account', { icon: 'plus', kind: 'small', onclick: add('codex') })));
  }

  async sec_worktrees_advanced(p) {
    const inner = h('div', {});
    p.append(collapsible('Worktrees and GitHub', inner));
    await this.page_worktrees(inner);
  }

  // 0.24: the specialist agents — the full page is Agents in the sidebar; here what they are and a way there
  sec_specialists(p) {
    const list = this.state.agents || [];
    p.append(h('div', { class: 'section' },
      h('p', {}, 'Agents are specialists any model can work as: Searcher finds sources, Reader reads them faithfully, Writer explains, Reviewer checks, Planner plans, Coder codes — and the ones you add.'),
      h('p', { class: 'muted small-text' }, 'Pick them with the Agents button next to the model in the message box. With none picked, all are available and the model decides which help. Write @reviewer (or another name) in a message to ask one for that message only.'),
      h('div', { class: 'agent-strip' }, list.map((a) => h('span', { class: 'chip', title: a.description || '' }, agentMark(a), a.name))),
      h('div', { class: 'row' }, button('Open the Agents page', { kind: 'primary', icon: 'users', onclick: () => { location.hash = '#/agents'; } }))));
  }

  // ------------------------------------------------------------ 0.33: Privacy & offline AI
  sec_privacy_protect(p) {
    const c = this.conf;
    const terms = h('textarea', { rows: 3, placeholder: 'One per line: your name, your employer, a colleague, a project code name…',
      'aria-label': 'Private words' }, (c.privacy_terms || []).join('\n'));
    const search = h('input', { type: 'text', value: c.privacy_search_url || '', placeholder: 'empty: DuckDuckGo (no account, no cookies)' });
    p.append(h('div', { class: 'section' },
      toggle('Hide personal details', c.privacy_pseudonymise !== false, (v) => this.save({ privacy_pseudonymise: v }),
        'Before a message goes to a cloud model through an API key, or to a web search: e-mail addresses, phone, bank and card numbers, IP addresses, '
        + 'private host names, your user name in paths, keys and the words below become placeholders such as [EMAIL_1]. The answer is turned back here.'),
      field('Private words', terms, 'Always replaced before anything leaves this computer.'),
      h('div', { class: 'row' }, button('Save the words', { kind: 'small', icon: 'save', onclick: () =>
        this.save({ privacy_terms: terms.value.split('\n').map((t) => t.trim()).filter(Boolean) }) })),
      toggle('Local model finds names', c.privacy_local_filter !== false, (v) => this.save({ privacy_local_filter: v }),
        'When a local model is running, it also finds names of people, places and organisations — on this computer — before a message goes out.'),
      toggle('Agents\' own statistics', !!c.privacy_agent_telemetry, (v) => this.save({ privacy_agent_telemetry: v }),
        'Off: Claude Code and Codex run with their telemetry, crash reports and surveys turned off. Their work itself still goes to Anthropic or OpenAI.'),
      toggle('Local model uses web', c.privacy_web !== false, (v) => this.save({ privacy_web: v }),
        'When online: a private search and public pages only (no cookies, no referrer, nothing of your home network).'),
      field('Own search (SearXNG)', search, 'For example http://127.0.0.1:8888.'),
      h('div', { class: 'row' }, button('Save the address', { kind: 'small', icon: 'save', onclick: () => this.save({ privacy_search_url: search.value.trim() }) })),
      toggle('Public grammar server', !!c.privacy_public_grammar, (v) => this.save({ privacy_public_grammar: v }),
        'Let the LaTeX editor send the text being checked to api.languagetool.org. Off: only your own server (or one running on this computer).')));
  }

  async sec_privacy_out(p) {
    const info = await api.get('/api/v1/privacy');
    const when = (t) => new Date(t * 1000).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' });
    const labels = { EMAIL: 'e-mail', PHONE: 'phone', IBAN: 'bank', CARD: 'card', IP: 'IP', MAC: 'hardware address', HOST: 'host',
      USER: 'user name', SECRET: 'secret', PRIVATE: 'private word', NAME: 'name', PLACE: 'place', ORG: 'organisation' };
    const replaced = (r) => Object.entries(r || {}).map(([k, n]) => `${n} ${labels[k] || k}`).join(', ');
    p.append(h('div', { class: 'section' },
      h('h4', {}, 'Stays on this computer'),
      h('ul', { class: 'small-text privacy-local' }, (info.local || []).map((t) => h('li', {}, t))),
      h('h4', {}, 'Can leave — and only then'),
      h('p', { class: 'muted small-text' }, 'Every service Mona can talk to, when it happens, what it must receive to work, and what Mona does about it.'),
      h('div', { class: 'privacy-services' }, info.services.map((x) => h('div', { class: 'privacy-service' },
        h('div', {}, h('strong', {}, x.service), h('span', { class: 'muted small-text' }, ' · ' + x.hosts)),
        h('div', { class: 'small-text' }, h('span', { class: 'muted' }, 'When: '), x.when || ''),
        h('div', { class: 'small-text' }, h('span', { class: 'muted' }, 'Must receive: '), x.must),
        h('div', { class: 'small-text' }, h('span', { class: 'muted' }, 'Protection: '), x.protection)))),
      h('h4', {}, 'Recent requests'),
      info.log.length ? h('div', { class: 'privacy-log' }, info.log.slice(0, 60).map((r) => h('div', { class: 'privacy-log-row small-text' },
        h('span', { class: 'muted' }, when(r.at)), h('span', {}, `${r.service} → ${r.host}`), h('span', { class: 'muted' }, r.purpose),
        h('span', {}, replaced(r.replaced) ? 'replaced: ' + replaced(r.replaced) : (r.note || 'nothing personal found'))))) :
        h('p', { class: 'muted' }, 'No request logged yet. Only what leaves this computer is logged: the service, the address, the size and what was replaced — never the text.'),
      h('div', { class: 'row' }, button('Clear the log', { kind: 'small', icon: 'trash', onclick: async () => {
        await api.request('DELETE', '/api/v1/privacy/log'); this.render(); } }))));
  }

  sec_privacy_test(p) {
    const text = h('textarea', { rows: 4, placeholder: 'Paste a message: see exactly what a cloud model would receive. Nothing is sent anywhere.',
      'aria-label': 'Text to test' });
    const out = h('pre', { class: 'privacy-preview', hidden: true });
    const note = h('p', { class: 'muted small-text' });
    p.append(h('div', { class: 'section' }, text, h('div', { class: 'row' }, button('Show what would be sent', { icon: 'eye', onclick: async () => {
      const r = await api.post('/api/v1/privacy/preview', { text: text.value });
      out.hidden = false; out.textContent = r.sent;
      const parts = Object.entries(r.replaced).map(([k, n]) => `${n} × ${r.labels[k] || k}`);
      note.textContent = (parts.length ? 'Replaced: ' + parts.join(', ') + '.' : 'Nothing personal found.') +
        (r.local_filter ? ' The local model helped.' : '') + ` A web search would send: “${r.search_words}”.`;
    } })), out, note));
  }

  async sec_grammar_local(p) {
    const box = h('div', { class: 'section' });
    p.append(box);
    let timer = 0;
    const draw = async () => {
      const s = await api.get('/api/v1/grammar/local');
      clear(box);
      box.append(
        h('p', { class: 'small-text' }, s.installed
          ? `Installed: LanguageTool ${s.version} runs on this computer when the LaTeX editor checks a text${s.running ? ' (running now)' : ''}. Nothing is sent to the internet.`
          : `The LaTeX editor checks spelling and grammar with a checker that runs on this computer. Install it once (about ${s.size_mb} MB, and Java when the computer has none).`),
        s.installed ? null : h('div', { class: 'row' }, button('Install', { icon: 'download', disabled: s.job && s.job.running, onclick: async () => {
          await api.post('/api/v1/grammar/local/install', {}); follow(); } })),
        s.job && (s.job.running || (s.job.lines || []).length) ? h('div', { class: 'privacy-job small-text' },
          s.job.running && s.job.percent ? h('progress', { max: 100, value: s.job.percent }) : null,
          h('pre', {}, (s.job.lines || []).slice(-6).join('\n') + (s.job.error ? '\n' + s.job.error : ''))) : null);
      return s;
    };
    const follow = () => {
      clearInterval(timer);
      timer = setInterval(async () => {
        if (!box.isConnected) { clearInterval(timer); return; }
        const s = await draw();
        if (!s.job || !s.job.running) clearInterval(timer);
      }, 1500);
    };
    const s = await draw();
    if (s.job && s.job.running) follow();
  }

  async sec_local_ai(p) {
    const gb = (b) => b ? (b / 1024 ** 3).toFixed(1) + ' GB' : '?';
    const box = h('div', { class: 'section' });
    p.append(box);
    const draw = async () => {
      const s = await api.get('/api/v1/local');
      const rec = s.recommendation;
      const hw = rec.hardware;
      const acc = rec.accelerator;
      const pick = rec.pick;
      clear(box);
      box.append(
        h('p', { class: 'small-text' }, h('strong', {}, hw.computer || hw.hostname), ` · ${gb(hw.ram_bytes)} RAM · ${(hw.cpu || {}).name || ''} · `
          + acc.offload + (acc.build === 'vulkan' && !hw.vulkan ? ' (Vulkan missing: sudo apt install mesa-vulkan-drivers libvulkan1)' : '')),
        h('p', { class: 'muted small-text' }, 'Measured on this computer. The speeds below are estimates until you run the test.'),
        h('div', { class: 'privacy-services' }, rec.models.map((m) => h('div', { class: 'privacy-service' + (pick && m.id === pick.id ? ' picked' : '') },
          h('div', {}, h('strong', {}, `${m.label} ${m.quant}`), h('span', { class: 'muted small-text' }, ` · ${m.gb} GB · ~${m.estimate.tokens_per_s} words/s (estimate)`),
            pick && m.id === pick.id ? h('span', { class: 'chip' }, 'recommended') : null),
          h('div', { class: 'small-text muted' }, m.note + (m.fits ? '' : ' — ' + m.why)),
          h('div', { class: 'row' }, button(s.installed && s.installed.model === m.id ? 'Installed' : 'Install', {
            kind: 'small', icon: 'download', disabled: !m.fits || (s.job && s.job.running) || (s.installed && s.installed.model === m.id),
            onclick: async () => { await api.post('/api/v1/local/install', { model: m.id }); follow(); } }))))),
        s.installed ? h('p', { class: 'small-text' }, `Installed: ${s.installed.label} (llama.cpp ${s.installed.llama}, ${s.installed.build === 'vulkan' ? 'GPU (Vulkan)' : 'CPU'} version). `
          + (s.running ? `Running now, ${gb(s.memory_bytes)} in memory.` : 'Stopped: it starts when a chat on "Local · ' + s.installed.label + '" needs it.')) : null,
        toggle('Local models use tools', this.conf.local_tools !== false, (v) => this.save({ local_tools: v }),
          'Files, Python, the picture editor, the board and terminals, with the usual approvals. Off: chat only.'),
        field('Stop the model after', select([['5', '5 minutes'], ['15', '15 minutes'], ['60', '1 hour'], ['0', 'never']], String(s.idle_minutes),
          async (v) => { await api.put('/api/v1/local', { idle_minutes: Number(v) }); }), 'Quiet for this long: the model leaves the memory.'),
        h('div', { class: 'row' },
          button('Measure on this computer', { icon: 'usage', disabled: !s.installed || (s.job && s.job.running), onclick: async () => {
            await api.post('/api/v1/local/benchmark', {}); follow(); } }),
          s.running ? button('Stop it now', { icon: 'stop', kind: 'small', onclick: async () => { await api.post('/api/v1/local/stop', {}); draw(); } }) : null),
        s.job && (s.job.running || (s.job.lines || []).length) ? h('div', { class: 'privacy-job small-text' },
          s.job.running && s.job.percent ? h('progress', { max: 100, value: s.job.percent }) : null,
          h('pre', {}, (s.job.lines || []).slice(-8).join('\n') + (s.job.error ? '\n' + s.job.error : ''))) : null,
        (s.benchmarks || []).length ? h('div', { class: 'privacy-log' }, s.benchmarks.map((b) => h('div', { class: 'privacy-log-row small-text' },
          h('span', {}, `${b.computer} · ${b.model}`), h('span', {}, `${b.decode_tps ?? '?'} words/s`), h('span', {}, `first word ${b.ttft_s ?? '?'} s`),
          h('span', {}, `${gb(b.memory_bytes)} · ${b.passed}/${b.tasks.length} tasks`)))) : null);
      return s;
    };
    let timer = 0;
    const follow = () => {
      clearInterval(timer);
      timer = setInterval(async () => {
        if (!box.isConnected) { clearInterval(timer); return; }
        const s = await draw();
        if (!s.job || !s.job.running) clearInterval(timer);
      }, 1500);
    };
    const s = await draw();
    if (s.job && s.job.running) follow();
  }

  sec_rings(p) {
    const c = this.conf;
    p.append(h('div', { class: 'section' },
      toggle('Usage rings', c.usage_rings !== false, (v) => this.save({ usage_rings: v }),
        'One ring per cloud account in the sidebar, as reported by the provider.'),
      toggle('Refresh at start', !!c.usage_auto_refresh, (v) => this.save({ usage_auto_refresh: v }),
        'Update values older than 3 hours. For Claude this sends one tiny request.')));
  }

  async page_updates(p) {
    let host = null;
    if (bridge()) { try { host = JSON.parse(await call('hostUpdate')); } catch {} }
    const hello = this.state.hello || {};
    const hostButton = host && host.action ? h('div', { class: 'row' }, button(host.action, { icon: 'download', onclick: () => call('openHostUpdate') })) : null;
    const hosted = host && host.versions ? host.versions : null;
    if (host && host.label && !hosted) {
      p.append(h('div', { class: 'section' }, h('p', {}, `Mona ${hello.version || ''}`),
        h('p', { class: 'muted' }, `Mona comes with ${host.host}: it is updated together with ${host.host}.`), hostButton));
      return;
    }
    const status = h('p', { class: 'muted', role: 'status' }, 'Not checked yet.');
    const notes = h('div', { class: 'release-notes' });
    const local = this.state.device && this.state.device.kind === 'local';
    const remote = !local && !hosted;              // a phone or a PC connected to a server: the server is updated
    // 0.11: one button updates everything this device uses — the server (or the engine here) and, in the desktop
    // app connected to a server, the app itself — with a progress bar for each
    let appInfo = null;
    if (bridge() && remote) { try { appInfo = JSON.parse(await call('appUpdateInfo')); } catch {} }
    const withApp = !!(appInfo && appInfo.can);
    const bars = h('div', { class: 'update-bars' });
    const bar = (label) => {
      const fill = h('div', { class: 'update-fill' });
      const text = h('span', { class: 'muted small-text' }, 'Waiting');
      const row = h('div', { class: 'update-bar' }, h('div', { class: 'update-head' }, h('strong', {}, label), text),
        h('div', { class: 'update-track', role: 'progressbar', 'aria-label': label + ' update', 'aria-valuemin': 0, 'aria-valuemax': 100 }, fill));
      bars.append(row);
      return (pct, msg, failed = false) => {
        fill.style.width = Math.max(0, Math.min(100, pct)) + '%';
        fill.classList.toggle('failed', failed);
        row.querySelector('.update-track').setAttribute('aria-valuenow', String(pct));
        text.textContent = msg + (failed ? '' : ` · ${Math.round(pct)} %`);
      };
    };
    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    const updateServer = async (show) => {
      const before = (this.state.hello || {}).version;
      const r = await api.post('/api/v1/updates/install', { background: true });
      // 0.22: a server that already has the release is not a failure — the app window may still be the old one
      if (!r.ok && (r.current || /^already up to date/i.test(r.error || ''))) { show(100, 'Already up to date'); return { ok: true }; }
      if (!r.ok) { show(0, r.error || 'Not installed', true); return { ok: false }; }
      if (!r.started && !r.restarting) { show(100, 'Installed'); return { ok: true, restartApp: !!bridge() && !remote }; }
      for (;r.started;) {                         // follow the engine's progress, then wait for it to come back
        await sleep(700);
        let pr;
        try { pr = await api.get('/api/v1/updates/progress'); } catch { pr = { state: 'restarting' }; }
        if (pr.state === 'failed') { show(0, 'Not installed: ' + (pr.error || ''), true); return { ok: false }; }
        if (pr.state === 'done') { show(100, 'Installed'); return { ok: true, restartApp: !!bridge() && !remote }; }
        if (pr.state === 'restarting') break;
        show(pr.percent || 5, pr.message || 'Working');
      }
      show(96, 'Restarting');
      for (let i = 0; i < 180; i++) {              // up to about three minutes
        await sleep(1000);
        try { const hi = await api.get('/api/v1/hello'); if (hi.version && hi.version !== before) { show(100, `Mona ${hi.version} is running`); return { ok: true, reload: true }; } } catch {}
      }
      show(96, 'Restarting is taking long: reload the page in a moment', true);
      return { ok: false };
    };
    const updateApp = (show) => new Promise((resolve) => {
      const b = bridge();
      const onProgress = (json) => {
        let pr = {};
        try { pr = JSON.parse(json); } catch {}
        if (pr.state === 'failed') { show(0, 'Not installed: ' + (pr.error || ''), true); done({ ok: false }); }
        else if (pr.state === 'done') { show(100, pr.message || 'Installed'); done({ ok: true, restartApp: pr.restart !== undefined ? !!pr.restart : pr.message !== 'Already up to date' }); }
        else show(pr.percent || 3, pr.message || 'Working');
      };
      const done = (v) => { try { b.updateProgress.disconnect(onProgress); } catch {} resolve(v); };
      b.updateProgress.connect(onProgress);
      // 0.22: an update of the app that already runs (started when the window opened) is followed, not refused
      call('updateApp').then(async (started) => {
        if (started) return;
        let info = {};
        try { info = JSON.parse(await call('appUpdateInfo')); } catch {}
        if (info.updating) { show((info.last && info.last.percent) || 5, (info.last && info.last.message) || 'Updating'); return; }
        if (info.restart_needed) { show(100, 'Installed'); done({ ok: true, restartApp: true }); return; }
        show(0, 'Already updating', true); done({ ok: false });
      });
    });
    const install = button(remote && !withApp ? 'Update the server' : 'Update Mona', { kind: 'primary', icon: 'download', disabled: true, onclick: async () => {
      install.disabled = true;
      if (hosted) {                               // inside a host app: into the user versions folder (as before)
        status.textContent = 'Downloading and checking the SHA-256 checksum…';
        try {
          const r = await api.post('/api/v1/updates/install', { hosted: true, needs: hosted.needs });
          status.textContent = r.ok ? `Installed Mona ${r.version} (checksum, wheel and files verified) in your user folder. ${host.host} uses it from its next start.` : 'Not installed: ' + r.error;
          if (!r.ok) install.disabled = false;
        } catch (e) { status.textContent = 'Not installed: ' + e.message; install.disabled = false; }
        return;
      }
      clear(bars);
      status.textContent = 'Updating… you can keep this page open; it reloads by itself at the end.';
      // 0.22: while both halves are followed, the page does not reload by itself when the server comes back with its
      // new version — that reload used to cut the app's own update off before the app was restarted, so the window
      // stayed the old one. The marker lets a page that was reloaded anyway finish the job (see finishAppUpdate).
      this.state.updating = true;
      try { sessionStorage.setItem('mona-updating', '1'); } catch {}
      const jobs = [updateServer(bar(remote ? 'Server' : 'Mona'))];
      if (withApp) jobs.push(updateApp(bar('This app')));
      const results = await Promise.all(jobs.map((j) => j.catch((e) => ({ ok: false, error: e.message }))));
      const restart = results.some((r) => r.restartApp) && bridge();
      if (results.some((r) => !r.ok)) {
        this.state.updating = false;
        // the half that worked is not left unfinished: an installed app is restarted even if the server failed
        status.textContent = restart ? 'Not everything was updated (see above). The app restarts with its new version…' : 'Not everything was updated: see above, then try again.';
        if (restart) setTimeout(() => call('restartApp'), 2500); else { install.disabled = false; try { sessionStorage.removeItem('mona-updating'); } catch {} }
        return;
      }
      status.textContent = 'Everything is up to date.';
      if (restart) { status.textContent = 'Restarting the app…'; setTimeout(() => call('restartApp'), 800); }
      else { this.state.updating = false; try { sessionStorage.removeItem('mona-updating'); } catch {} if (results.some((r) => r.reload)) setTimeout(() => location.reload(), 1200); }
    } });
    // 0.22: this window was updated on disk but never restarted (an earlier update was cut off): say so, and finish
    if (appInfo && appInfo.restart_needed && !appInfo.updating) {
      p.append(h('div', { class: 'section', role: 'status' }, h('p', {}, h('strong', {}, `Mona ${appInfo.installed} is installed for this app; the window still runs ${appInfo.version}.`)),
        h('div', { class: 'row' }, button('Restart the app', { kind: 'primary', icon: 'refresh', onclick: () => call('restartApp') }))));
    }
    const check = async () => {
      status.textContent = 'Checking the Mona releases on GitHub…';
      try {
        const r = await api.get('/api/v1/updates/check');
        if (r.error) { status.textContent = r.error; return; }
        const appOld = withApp && appInfo.version && appInfo.version !== r.version;
        status.textContent = r.newer || appOld ? `Mona ${r.version} is available (${remote ? 'server' : 'you have'} ${r.current}${withApp ? ', this app ' + appInfo.version : ''}).` : `You have the latest version (${r.current}).`;
        install.disabled = !((r.newer || appOld) && r.wheel);
        // 0.11: the release notes as text (Markdown with its line breaks joined), not raw source
        const prose = String(r.notes || '').replace(/\n(?=[ \t]{2,}\S)/g, ' ').replace(/[ \t]{2,}/g, ' ');
        put(notes, r.notes ? h('div', { class: 'section release-notes-body' }, h('h3', {}, `What's new in ${r.version}`), h('div', { class: 'body', html: markdown(prose) })) : null);
      } catch (e) { status.textContent = e.message; }
    };
    // 0.12.1: a host that loads Mona as a module ships no copy of its own (hosted.bundled is empty)
    const module = !!(hosted && !hosted.bundled);
    const source = hosted ? { bundled: `the version that comes with ${host.host}`, user: module ? `the Mona module of ${host.host}` : 'installed from the Updates page',
      standalone: 'from the Mona app on this computer', environment: 'installed in the Python environment' }[hosted.source] || '' : '';
    const back = hosted ? h('div', { class: 'row' },
      module ? null : button('Return to the bundled version', { onclick: async () => {
        await call('useAgentHubVersion', 'bundled'); status.textContent = `${host.host} uses the Mona that comes with it from its next start. The installed versions are kept.`; } }),
      hosted.previous && hosted.source === 'user' ? button(`Use the previous version (${hosted.previous})`, { onclick: async () => {
        await call('useAgentHubVersion', hosted.previous); status.textContent = `${host.host} uses Mona ${hosted.previous} from its next start.`; } }) : null) : null;
    p.append(h('div', { class: 'section' }, h('p', {}, h('strong', {}, `Mona ${hosted ? hosted.active : hello.version || ''}`), source ? ' — ' + source : ''),
      hosted ? h('p', { class: 'muted small-text' }, module
        ? `Mona is a module of ${host.host}: it is updated here, on its own, and ${host.host}'s updates never change it. ${host.host} uses the newest version that fits it from its next start.`
        : `Comes with ${host.host} ${hosted.host_version || ''}: Mona ${hosted.bundled}. Mona can also be updated on its own; ${host.host} then uses the newest version that fits it.`) : null,
      hosted && hosted.note ? h('p', { class: 'warn-text small-text' }, hosted.note) : null,
      h('div', { class: 'row' }, button(hosted ? 'Check for Mona updates' : 'Check now', { icon: 'refresh', onclick: check }), install), bars,
      back,
      toggle('Check at start', !!this.conf.update_check_at_start, (v) => this.save({ update_check_at_start: v }),
        'Look for a new release once when the app opens.'),
      status, remote ? h('p', { class: 'muted small-text' }, withApp ? 'Updates your server and this app together; nothing to type anywhere.' : 'The update is installed on your server, whichever device you press it on; nothing to type there.') : null));
    // 0.21.3: the app window on this computer is from before 0.11 — it has no update of its own, and the button
    // above never reached it: said here, with the one line that installs it again
    if (bridge() && remote && !appInfo) p.append(h('div', { class: 'section' }, h('p', {}, h('strong', {}, 'The Mona app on this computer')), reinstallNote()));
    p.append(notes);
    if (hostButton) p.append(hostButton);
    if (!hosted) check();                          // 0.11: check at once, so the button is ready
  }

  // one of the host app's own pages (its widgets are Qt: they open in their own window)
  async page_host(p, spec) {
    p.append(h('div', { class: 'section' }, h('div', { class: 'list-row' }, icon(spec.icon || 'plug'),
      h('div', { class: 'grow' }, spec.title, h('small', {}, 'Opens in its own window.')),
      button('Open', { kind: 'primary', onclick: () => call('openHostPage', spec.title) }))));
  }

  async page_mode(p) {
    // 0.24: a device of a server keeps working while the server cannot be reached
    p.append(h('div', { class: 'section' }, h('h3', {}, 'Working offline'),
      h('p', { class: 'muted small-text' }, 'When the server cannot be reached (no Wi-Fi, travelling), this device keeps what it opened: notes, tasks, events, chats and documents. What you change meanwhile is kept here and sent to the server by itself as soon as it answers again — a small bar shows the sync while you keep working.'),
      h('p', { class: 'small-text' }, (() => { const st = api.offline.status(); return st.pending ? `${st.pending} change(s) waiting to be synced.` : 'Nothing waiting to be synced.'; })())));
    const c = this.conf;
    const stored = c.mode || '';
    const current = stored || 'direct';
    const choices = [['direct', 'Cloud only (no agents)', 'Chat with cloud or local models. No agents, no file tools.', 'cloud'],
      ['local', 'This computer', 'Agents run here in the background, also when the window is closed.', 'laptop'],
      ['remote', 'My server', 'Agents run on your own server; this app is one of its devices.', 'server']];
    const card = ([key, title, text, ic]) => h('button', { class: 'mode-card' + (current === key ? ' active' : ''), type: 'button',
      'aria-pressed': String(current === key), onclick: async () => { await this.save({ mode: key }); this.render(); } },
    icon(ic), h('h4', {}, title), h('p', {}, text));
    p.append(h('div', { class: 'modes' }, choices.map(card)));
    // the server address with its test beside it; Connect when this window can switch engines
    const url = h('input', { type: 'url', value: c.remote_url || '', placeholder: 'https://your-server.tailnet.ts.net', 'aria-label': 'Server address' });
    const out = h('div', { role: 'status' });
    const test = async () => {
      put(out, h('p', { class: 'muted' }, 'Testing…'));
      const rows = await testConnection(url.value);
      put(out, rows.map((r) => h('div', { class: 'check-row ' + (r.ok ? 'ok' : 'bad') }, icon(r.ok ? 'check' : 'warning'),
        h('div', {}, h('b', {}, r.name), ' — ', r.text, r.fix ? h('div', { class: 'small-text muted' }, r.fix) : null))));
    };
    p.append(h('div', { class: 'field' }, h('span', {}, 'Server address'),
      h('div', { class: 'row address-row' }, url, button('Test connection', { icon: 'refresh', onclick: test }),
        bridge() ? button('Connect', { kind: 'primary', icon: 'link', onclick: async () => {
          await this.save({ remote_url: url.value, mode: 'remote' });
          const ok = await call('connectTo', url.value);
          if (!ok) toast('Type the pairing code from the server in the window that opens.');
        } }) : null,
        bridge() && c.remote_url ? button('Use this computer again', { onclick: async () => { await this.save({ remote_url: '' }); call('connectTo', ''); } }) : null),
      h('small', {}, 'The https address of your server on Tailscale.')), out);
    // technical options: collapsed
    const hosts = h('input', { type: 'text', value: (c.serve_hosts || []).join(', '), placeholder: 'myserver.tail1234.ts.net' });
    const port = h('input', { type: 'number', min: 1, max: 65535, value: c.server_port || 8765, style: { width: '120px' } });
    p.append(collapsible('Advanced',
      h('p', { class: 'muted small-text' }, `This engine answers on ${location.host || 'this computer'} · version ${this.state.hello ? this.state.hello.version : ''}.`),
      field('Tailscale names', hosts, "This server's Tailscale names; other names are refused."),
      field('Port', port, 'The engine listens on 127.0.0.1 at this port. Default 8765.'),
      h('div', { class: 'row' }, button('Save', { onclick: () => this.save({ serve_hosts: hosts.value.split(',').map((x) => x.trim()).filter(Boolean),
        server_port: Math.max(1, Math.min(65535, Number(port.value) || 8765)) }) })),
      toggle('Listen on all networks', !!c.listen_everywhere, async (v) => {
        if (v) {
          const ok = await confirmDialog('Open the engine to your network?', 'Every device on your network could then reach the engine. ' +
            'Paired-device tokens still protect it, but Tailscale Serve is safer. Continue?', 'I understand', 'danger solid');
          if (!ok) { this.render(); return; }
          await this.save({ listen_everywhere: true, listen_everywhere_acknowledged: true });
        } else await this.save({ listen_everywhere: false, listen_everywhere_acknowledged: false });
      }, 'Only after the warning. Tailscale Serve is the safe way.'),
      h('div', { class: 'row' }, button('Move my setup to a server (.zip)', { icon: 'export', onclick: () => this.exportSetup() }))));
    if (stored === '') p.append(h('p', { class: 'muted small-text' }, 'Not chosen yet: Mona works as Cloud only until you pick.'));
  }

  async sec_guide(p) {
    p.append(await diagram('overview'),
      ...SERVER_SUMMARY.map((x) => h('p', {}, x)),
      h('p', {}, h('a', { href: '#', onclick: async (e) => { e.preventDefault(); dialog('Server guide', await guideView(), [{ label: 'Close' }]); } },
        'Read the full guide')));
  }

  async serviceRow() {
    let st = {};
    try { st = await api.get('/api/v1/service'); } catch {}
    const local = this.state.device && this.state.device.kind === 'local';
    return h('div', { class: 'row' }, h('span', { class: 'pill ' + (st.installed ? 'ok' : '') }, st.installed ? 'Installed' : 'Not installed'),
      local ? button(st.installed ? 'Remove the service' : 'Install the service', { onclick: async () => {
        try { await api.post('/api/v1/service', { enable: !st.installed }); this.render(); } catch (e) { toast(e.message, 'error'); }
      } }) : h('span', { class: 'muted small-text' }, 'Change it on the engine computer.'));
  }

  async exportSetup() {
    const resp = await api.request('GET', '/api/v1/export', undefined, { raw: true });
    const a = h('a', { href: URL.createObjectURL(await resp.blob()), download: 'agent-hub-setup.zip' });
    document.body.append(a); a.click(); a.remove();
  }

  importSetup() {
    const input = h('input', { type: 'file', accept: '.zip', onchange: async () => {
      const f = input.files[0];
      if (!f) return;
      try {
        const r = await api.request('POST', '/api/v1/import', new Uint8Array(await f.arrayBuffer()), { type: 'application/zip' });
        toast(`Imported: ${r.chats} chats, ${r.projects} projects, ${r.skills} skills (existing ones kept)`);
      } catch (e) { toast(e.message, 'error'); }
    } });
    input.click();
  }

  async page_models(p) {
    const [b, prov] = await Promise.all([api.get('/api/v1/backends'), api.get('/api/v1/providers')]);
    this.state.backends = b.backends;
    p.append(h('h2', {}, 'Models & accounts'),
      h('p', { class: 'muted' }, 'API keys stay in the system keyring, or in the encrypted file on a server.'),
      h('div', { class: 'section' }, h('div', { class: 'row' }, h('h3', { style: { flex: 1 } }, 'Available now'),
        button('Detect again', { icon: 'refresh', kind: 'small', onclick: async () => { await api.post('/api/v1/backends/refresh'); this.render(); } })),
      b.backends.length ? b.backends.map((x) => h('div', { class: 'list-row' }, icon(x.tools ? 'ai' : x.group === 'local' ? 'laptop' : 'cloud'),
        h('div', { class: 'grow' }, x.label, h('small', {}, `${x.note || ''}${x.tools ? ' · agent with tools' : ' · chat only'}`)))) :
        h('p', { class: 'muted' }, 'Nothing found yet. Install an agent, start Ollama, or add an API key below.')));
    const providerSel = h('select', { 'aria-label': 'Provider' }, Object.entries(prov.catalog).map(([k, v]) => h('option', { value: k }, v.label || k)));
    const found = h('datalist', { id: 'provider-models' });
    const model = h('input', { type: 'text', list: 'provider-models', placeholder: 'model name — or press Find models', 'aria-label': 'Model' });
    const base = h('input', { type: 'url', placeholder: 'only for custom / local endpoints' });
    const key = h('input', { type: 'password', placeholder: 'API key (not needed for local models)', autocomplete: 'off' });
    // 0.22: the models of the account are listed (no id to know by heart), for every provider — Gemini included
    const findStatus = h('span', { class: 'muted small-text', role: 'status' });
    const find = button('Find models', { icon: 'search', kind: 'small', title: 'Ask the provider which models this key can use', onclick: async () => {
      findStatus.textContent = 'Asking the provider…';
      try {
        const r = await api.post('/api/v1/providers/models', { provider: providerSel.value, base: base.value, api_key: key.value });
        put(found, r.models.map((m) => h('option', { value: m })));
        findStatus.textContent = r.models.length ? `${r.models.length} models: choose one in the Model box.` : 'The provider listed no model: type its name.';
        if (r.models.length && !model.value) model.focus();
      } catch (e) { findStatus.textContent = e.message; }
    } });
    const chooseModels = async (c) => {
      let list = c.models || [];
      const status = h('p', { class: 'muted small-text', role: 'status' }, list.length ? '' : 'Asking the provider…');
      const filter = h('input', { type: 'search', placeholder: 'Filter', 'aria-label': 'Filter the models' });
      const rows = h('div', { class: 'model-rows' });
      const chosen = new Set([c.model].concat(c.enabled || []));
      let main = c.model;
      const draw = () => put(rows, list.filter((m) => m.toLowerCase().includes(filter.value.toLowerCase())).map((m) => h('label', { class: 'check model-row' },
        h('input', { type: 'checkbox', checked: chosen.has(m), onchange: (e) => { if (e.target.checked) chosen.add(m); else { chosen.delete(m); if (main === m) main = [...chosen][0] || ''; } draw(); } }),
        h('span', { class: 'grow' }, ' ' + m),
        chosen.has(m) ? h('label', { class: 'check small-text muted', title: 'The model of this account when none is named' }, h('input', { type: 'radio', name: 'main-model', checked: main === m, onchange: () => { main = m; } }), ' main') : null)));
      filter.addEventListener('input', draw);
      const refresh = async () => {
        try { list = (await api.post('/api/v1/providers/models', { id: c.id })).models; status.textContent = list.length ? '' : 'The provider listed no model.'; for (const m of chosen) if (m && !list.includes(m)) list.unshift(m); draw(); }
        catch (e) { status.textContent = e.message; }
      };
      draw();
      refresh();
      const ok = await dialog(`Models of ${c.label || c.provider}`, h('div', { class: 'form' }, h('p', { class: 'muted small-text' }, 'Each ticked model is a choice of its own wherever a model is picked: chats, projects and Notes.'), filter, status, rows),
        [{ label: 'Cancel' }, { label: 'Save', kind: 'primary', value: () => 'ok' }]);
      if (ok !== 'ok') return;
      if (!chosen.size || !main) { toast('Keep at least one model', 'error'); return; }
      try { await api.patch('/api/v1/providers/' + c.id, { model: main, enabled: [...chosen].filter((m) => m !== main) }); this.render(); } catch (e) { toast(e.message, 'error'); }
    };
    p.append(h('h3', {}, 'API keys and local models'), h('div', { class: 'section' },
      prov.connections.map((c) => h('div', { class: 'list-row' }, h('div', { class: 'grow' }, `${c.label || c.provider} · ${[c.model].concat(c.enabled || []).join(', ')}`,
        h('small', {}, `${c.provider}${c.base ? ' · ' + c.base : ''}${c.has_key ? ' · key stored' : ''}`)),
      button('Models…', { kind: 'small', title: 'Choose which models of this account to offer', onclick: () => chooseModels(c) }),
      button('Remove', { icon: 'trash', iconOnly: true, kind: 'ghost', onclick: async () => {
        if (await confirmDialog('Remove account', `Remove ${c.label || c.provider}?`, 'Remove', 'danger solid')) {
          await api.del('/api/v1/providers/' + c.id); this.render();
        }
      } }))),
      h('div', { class: 'row' }, h('div', { style: { flex: 1, minWidth: '160px' } }, field('Provider', providerSel)),
        h('div', { style: { flex: 1, minWidth: '160px' } }, field('Model', model))),
      field('Address', base), field('API key', key), found,
      h('div', { class: 'row' }, find, findStatus),
      button('Add account', { kind: 'primary', icon: 'plus', onclick: async () => {
        try {
          await api.post('/api/v1/providers', { provider: providerSel.value, model: model.value, base: base.value, api_key: key.value });
          key.value = '';
          this.render();
        } catch (e) { toast(e.message, 'error'); }
      } })));
  }

  // 0.24: no Auto any more. New chats start with the model, version, effort and agents chosen here; each chat
  // changes them in its message box.
  page_routing(p) {
    const c = this.conf;
    const backends = this.state.backends || [];
    const kind = (key) => ((backends.find((x) => x.key === key) || {}).kind || '');
    const versionBox = h('div');
    const effortBox = h('div');
    const drawChoices = () => {
      const k = kind(this.conf.default_backend) || ((backends.find((x) => x.tools && x.ready !== false) || {}).kind || '');
      const versions = VERSIONS[k];
      put(versionBox, versions ? field('Version', h('input', { value: this.conf.default_model || '', placeholder: versions.map((v) => v[1]).join(', '), list: 'mona-versions',
        onchange: (e) => this.save({ default_model: e.target.value.trim() }) }), h('datalist', { id: 'mona-versions' }, versions.filter((v) => v[0]).map((v) => h('option', { value: v[0] }, v[1])))) : null);
      const efforts = effortsFor(k);
      put(effortBox, efforts.length ? field('Effort', select([['', 'Default']].concat(efforts.map((e) => [e, EFFORT_LABELS[e]])), this.conf.default_effort || '', (v) => this.save({ default_effort: v }))) : null);
    };
    drawChoices();
    const agents = this.state.agents || [];
    const chosen = new Set(c.default_agents || []);
    const agentRow = h('div', { class: 'agent-strip' }, h('button', { type: 'button', class: 'chip' + (chosen.size ? '' : ' active'), onclick: () => { this.save({ default_agents: [] }).then(() => this.render()); } }, agentMark(null), 'All (the model decides)'),
      agents.map((a) => h('button', { type: 'button', class: 'chip' + (chosen.has(a.id) ? ' active' : ''), title: a.description || '', onclick: () => {
        if (chosen.has(a.id)) chosen.delete(a.id); else chosen.add(a.id);
        this.save({ default_agents: [...chosen] }).then(() => this.render());
      } }, agentMark(a), a.name)));
    p.append(h('div', { class: 'section' },
      h('p', { class: 'muted small-text' }, 'Mona never chooses a model by itself: each chat uses the model, version and effort shown in its message box. New chats start with these.'),
      field('Model', select([['', 'The first signed-in agent']].concat(backends.map((x) => [x.key, x.label + (x.ready === false ? ' (not signed in)' : '')])),
        c.default_backend || '', async (v) => { await this.save({ default_backend: v, default_model: '', default_effort: '' }); drawChoices(); })),
      versionBox, effortBox,
      h('div', { class: 'field' }, h('span', {}, 'Agents'), agentRow),
      field('Busy model', select([['ask', 'Ask me which model to use'], ['auto', 'Switch to a free model'], ['queue', 'Wait until it is free']],
        c.when_busy, (v) => this.save({ when_busy: v }))),
      (backends).filter((x) => x.ready === false).map((x) =>
        h('p', { class: 'muted small-text' }, `${x.label}: ${x.ready_note || 'not signed in'}.`)),
      collapsible('Requests at once, brainstorming',
        h('h3', {}, 'Requests at once, per account'),
        Object.entries(c.limits || {}).map(([g, n]) => h('div', { class: 'list-row' }, h('div', { class: 'grow' },
          { anthropic: 'Claude subscription', openai: 'ChatGPT subscription', local: 'This computer', api: 'API keys' }[g] || g),
        h('input', { type: 'number', min: 1, max: 8, value: n, style: { width: '80px' }, 'aria-label': 'Parallel requests',
          onchange: (e) => this.save({ limits: { ...c.limits, [g]: Number(e.target.value) } }) }))),
        h('h3', {}, 'Brainstorming'),
        field('Brainstorming model', select([['', "The chat's own model"]].concat(backends.map((x) => [x.key, x.label])), c.brainstorm_backend || '', (v) => this.save({ brainstorm_backend: v }))),
        toggle('Web research (read-only)', c.brainstorm_research, (v) => this.save({ brainstorm_research: v })),
        field('Token budget (0 = no limit)', h('input', { type: 'number', min: 0, step: 1000, value: c.brainstorm_budget_tokens,
          onchange: (e) => this.save({ brainstorm_budget_tokens: Number(e.target.value) }) })))));
  }

  // ------------------------------------------------------------ 0.12: research sources
  async researchState() { return api.get('/api/v1/research'); }

  async sec_zotero(p) {
    const st = await this.researchState();
    const z = st.zotero;
    const result = h('p', { class: 'small-text', role: 'status' });
    const test = async () => {
      result.textContent = 'Testing…';
      try { const r = await api.post('/api/v1/research/zotero/test'); result.textContent = r.message; result.className = 'small-text ' + (r.connected ? '' : 'problem error'); }
      catch (e) { result.textContent = e.message; }
    };
    const key = h('input', { type: 'password', autocomplete: 'off', placeholder: z.has_key ? 'Saved (type to replace)' : 'Zotero API key (read-only is enough)' });
    const web = z.mode === 'web';
    p.append(h('div', { class: 'section' },
      h('p', { class: 'small-text muted' }, 'The agents can search your library, read abstracts and notes, and the full text Zotero indexed. Nothing in Zotero is changed.'),
      toggle('Use my Zotero library', z.enabled, async (v) => { await this.save({ zotero_enabled: v }); this.render(); }),
      z.enabled ? h('div', {},
        field('How to reach Zotero', select([['auto', 'Automatic: the Zotero app, else its database file'], ['database', 'The Zotero database file on this computer'],
          ['local', 'The Zotero app on this computer (7 or later)'], ['web', 'zotero.org with an API key (Mona on a server)']], z.mode,
          async (v) => { await this.save({ zotero_mode: v }); this.render(); })),
        web ? h('div', {},
          h('p', { class: 'muted small-text' }, 'On zotero.org: Settings › Security › Create new private key (read access is enough). The Library ID is the number shown there as “Your user ID”.'),
          h('div', { class: 'grid2' },
            field('Library type', select([['user', 'My library'], ['group', 'A group library']], z.library_type, (v) => this.save({ zotero_library_type: v }))),
            field('Library ID', h('input', { value: z.library_id, inputmode: 'numeric', onchange: (e) => this.save({ zotero_library_id: e.target.value.trim() }) }))),
          field('API key', key),
          h('div', { class: 'row' },
            button('Save key', { icon: 'key', onclick: async () => {
              try { const r = await api.post('/api/v1/research/zotero/key', { key: key.value }); key.value = ''; toast('Key ' + r.stored); this.render(); }
              catch (e) { toast(e.message, 'error'); } } }),
            z.has_key ? button('Remove key', { icon: 'trash', kind: 'ghost', onclick: async () => { await api.del('/api/v1/research/zotero/key'); this.render(); } }) : null))
          : h('div', {},
            field('Zotero data folder', h('input', { value: z.data_dir, placeholder: 'Empty: found automatically', onchange: (e) => this.save({ zotero_data_dir: e.target.value.trim() }) })),
            h('div', { class: 'row' }, button('Test', { icon: 'check', onclick: test }), button('Find Zotero', { icon: 'search', onclick: async () => {
              result.textContent = 'Looking…';
              try {
                const d = await api.post('/api/v1/research/zotero/detect');
                result.textContent = d.found ? `Found: ${d.app ? 'the Zotero app answers' : ''}${d.app && d.data_dir ? '; ' : ''}${d.data_dir ? d.items + ' items in ' + d.data_dir : ''}.`
                  : 'No Zotero library on the computer that runs Mona. ' + (d.app_hint || '') + ' If Mona runs on a server, choose zotero.org with an API key.';
              } catch (e) { result.textContent = e.message; }
            } }))),
        web ? h('div', { class: 'row' }, button('Test', { icon: 'check', onclick: test })) : null, result) : null));
  }

  async sec_consensus(p) {
    const st = await this.researchState();
    const c = st.consensus;
    const address = h('input', { type: 'url', placeholder: 'https://… (the address after signing in)' });
    const apiKey = h('input', { type: 'password', autocomplete: 'off', placeholder: 'Consensus API key (only if your organisation gave you one)' });
    const result = h('p', { class: 'small-text', role: 'status' });
    const pasteBox = h('div', { class: 'row', style: { display: 'none' } }, h('div', { class: 'grow' }, field('Finish the sign-in', address)),
      button('Finish', { kind: 'primary', onclick: async () => {
        try { await api.post('/api/v1/research/consensus/finish', { address: address.value }); toast('Signed in to Consensus'); this.render(); }
        catch (e) { toast(e.message, 'error'); } } }));
    const signIn = async () => {
      result.textContent = 'Opening Consensus…';
      try {
        const r = await api.post('/api/v1/research/consensus/signin', { origin: location.origin });
        if (bridge()) call('openExternal', r.url); else window.open(r.url, '_blank', 'noopener');
        result.textContent = r.paste ? 'Sign in on consensus.app. The browser then shows an error page: copy its address and paste it below.'
          : 'Sign in on consensus.app; this page updates when it is done. If the browser ends on an error page, paste its address below.';
        pasteBox.style.display = '';
      } catch (e) { result.textContent = e.message; }
    };
    p.append(h('div', { class: 'section' },
      h('p', { class: 'small-text muted' }, 'Search peer-reviewed papers with your own Consensus account. Your password is typed on consensus.app only; Mona keeps a search-only sign-in in the keyring.'),
      toggle('Use Consensus', c.enabled, async (v) => { await this.save({ consensus_enabled: v }); this.render(); }),
      c.enabled ? h('div', {},
        h('p', { class: 'agent-status' + (c.signed_in ? '' : ' muted') }, c.signed_in ? (c.api_key ? 'Connected with an API key.' : 'Signed in to Consensus.') : 'Not signed in.'),
        h('div', { class: 'row' },
          button(c.signed_in ? 'Sign in again' : 'Sign in to Consensus', { kind: c.signed_in ? '' : 'primary', icon: 'key', onclick: signIn }),
          c.signed_in ? button('Test', { icon: 'check', onclick: async () => {
            result.textContent = 'Testing…';
            try { const r = await api.post('/api/v1/research/consensus/test'); result.textContent = r.message; } catch (e) { result.textContent = e.message; } } }) : null,
          c.signed_in ? button('Sign out', { icon: 'away', kind: 'ghost', onclick: async () => { await api.del('/api/v1/research/consensus'); this.render(); } }) : null),
        result, pasteBox,
        collapsible('API key instead', field('API key', apiKey), button('Save key', { icon: 'key', onclick: async () => {
          try { const r = await api.post('/api/v1/research/consensus/key', { key: apiKey.value }); apiKey.value = ''; toast('Key ' + r.stored); this.render(); }
          catch (e) { toast(e.message, 'error'); } } }))) : null));
  }

  async sec_research_agents(p) {
    const st = await this.researchState();
    p.append(h('div', { class: 'section' },
      h('p', { class: 'small-text muted' }, 'The research agents (Searcher, Reader, Synthesist, Reviewer) use these sources first, then the web, and give exact citations. ' +
        'Address it with /research, or let Mona call it when a message asks for papers or sources.'),
      toggle('Research automatically', st.research_auto, (v) => this.save({ research_auto: v }),
        'A message asking for papers or sources gets the research crew and your sources, without /research.'),
      h('p', { class: 'muted small-text' }, 'Quick searches without a model: /zotero <words> and /consensus <question>.')));
  }

  // ------------------------------------------------------------ 0.13: the Code page
  sec_code_editor(p) {
    const c = this.conf;
    p.append(h('div', { class: 'section' },
      h('p', { class: 'small-text muted' }, 'The Code page (Ctrl+7) edits, runs and reviews code with Mona. ',
        h('a', { href: '#/code' }, 'Open it')),
      field('Indent size', select([['2', '2 spaces'], ['4', '4 spaces'], ['8', '8 spaces']], String(c.code_tab_size || 4),
        (v) => this.save({ code_tab_size: parseInt(v, 10) })), 'Spaces added by Tab and by the automatic indentation.'),
      toggle('Wrap long lines', c.code_wrap !== false, (v) => this.save({ code_wrap: v }),
        'A line longer than the window continues on the next line, and follows the window when it is resized.'),
      field('Font size', select([['11', '11'], ['12', '12'], ['13', '13'], ['14', '14'], ['15', '15'], ['16', '16'], ['18', '18'], ['20', '20']],
        String(c.code_font_size || 13), (v) => this.save({ code_font_size: parseInt(v, 10) }))),
      toggle('Format on save', !!c.code_format_on_save, (v) => this.save({ code_format_on_save: v }),
        'Python with ruff or black when the folder (or this computer) has one; other files get tidy indentation and no trailing spaces.')));
  }

  sec_code_python(p) {
    const c = this.conf;
    const local = this.state.device && this.state.device.kind === 'local';
    const input = h('input', { value: c.code_python || '', placeholder: 'Empty: found automatically (python3, python, py)', disabled: !local,
      onchange: (e) => this.save({ code_python: e.target.value.trim() }) });
    p.append(h('div', { class: 'section' },
      h('p', { class: 'small-text muted' }, 'A folder with a .venv (or venv, env) uses it by itself: Run, the terminal and the package list all work inside it. ' +
        'Create one with the button on the Code page.'),
      field('Python interpreter', input, local ? 'Used to create a .venv, and to run code in a folder that has none.'
        : 'Can only be changed on the engine computer.')));
  }

  // 0.22: LaTeX on the computer where Mona runs — is it there, and one button that installs it (with what happens)
  async sec_code_latex(p) {
    const box = h('div', { class: 'section latex-setup' });
    p.append(h('h3', {}, 'LaTeX'), box);
    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    const draw = async () => {
      let st;
      try { st = await api.get('/api/v1/docs/latex/status'); } catch (e) { put(box, h('p', { class: 'muted' }, e.message)); return; }
      const log = h('pre', { class: 'install-log small-text', hidden: true, 'aria-live': 'polite' });
      const status = h('p', { role: 'status' });
      const bar = h('div', { class: 'update-track', hidden: true, role: 'progressbar', 'aria-label': 'Installing LaTeX' }, h('div', { class: 'update-fill indeterminate' }));
      const follow = async (job) => {
        install.disabled = true; bar.hidden = false; log.hidden = false;
        status.textContent = 'Installing LaTeX on the computer where Mona runs…';
        while (job && job.running) {
          log.textContent = (job.lines || []).join('\n'); log.scrollTop = log.scrollHeight;
          await sleep(1000);
          try { job = await api.get('/api/v1/docs/latex/install/' + job.id); } catch (e) { job = { running: false, ok: false, message: e.message }; }
          if (!box.isConnected) return;
        }
        bar.hidden = true;
        log.textContent = ((job && job.lines) || []).join('\n');
        if (job && job.ok) { toast('LaTeX is installed'); await draw(); return; }
        status.className = 'warn-text';
        status.textContent = 'LaTeX was not installed: ' + ((job && job.message) || 'unknown error');
        install.disabled = false;
        install.querySelector('span').textContent = 'Try again';
      };
      const install = button('Install LaTeX', { kind: 'primary', icon: 'download', title: 'Installs Mona\'s own LaTeX engine on the computer where Mona runs: one click, about 15 MB, no administrator',
        onclick: async () => { try { follow(await api.post('/api/v1/docs/latex/engine', {})); } catch (e) { status.className = 'warn-text'; status.textContent = e.message; } } });
      if (st.installed) {
        status.textContent = `LaTeX is installed where Mona runs (${st.where}): ${st.engines.join(', ')}.`;
        put(box, h('div', { class: 'list-row' }, icon('check'), h('div', { class: 'grow' }, status, h('small', {}, 'Documents, formulas in slides and the Code page compile from every device.'))));
      } else {
        status.textContent = 'LaTeX is not installed on the computer where Mona runs.';
        put(box, status, h('div', { class: 'row' }, install, h('span', { class: 'muted small-text' }, 'One click, about 15 MB, no administrator. Packages are fetched when a document needs them.')), bar, log,
          h('details', { class: 'small-text muted' }, h('summary', {}, 'Other ways'), h('p', {}, st.hint || '')));
        if (st.job) follow(st.job);                        // an install already going on (the first start, another device)
        else if (st.last && st.last.ok === false) { status.className = 'warn-text'; status.textContent = 'The last install did not work: ' + (st.last.message || ''); }
      }
      box.append(toggle('Install LaTeX by itself when it is missing', st.auto, async (v) => { try { await api.patch('/api/v1/docs/settings', { latex_auto_install: v }); } catch (e) { toast(e.message, 'error'); } },
        'Checked once, when Mona starts on a computer without LaTeX.'));
    };
    await draw();
  }

  sec_code_access(p) {
    const c = this.conf;
    const local = this.state.device && this.state.device.kind === 'local';
    const t = toggle('Use from paired devices', !!c.code_remote, async (v) => {
      if (v && !await confirmDialog('Let paired devices use the Code page?', 'A phone or browser paired with this engine could then open folders, ' +
        'change files and run programs on this computer.', 'Allow', 'danger solid')) { this.render(); return; }
      await this.save({ code_remote: v });
    }, local ? 'On by default: your paired phone, laptop and browsers continue the same folders, files and Mona chat. Off: only on this computer.'
      : c.code_remote ? 'On: you can continue your code from this device. Turning it off here works; turning it on again only on the engine computer.'
        : 'Off. Turning it on is only possible on the engine computer.');
    if (!local && !c.code_remote) t.querySelectorAll('input').forEach((i) => { i.disabled = true; });   // 0.13.2: off from anywhere
    // 0.13.2: with Mona on a server every browser is a paired device: the server's command line decides
    const server = h('div', { class: 'small-text muted', style: { marginTop: '8px' } },
      'Mona on a server, or not at the engine computer? Run this once on it (over SSH; in Docker: ',
      h('code', {}, 'docker compose exec agent-hub agent-hub code allow'), '):',
      h('pre', { class: 'code-line' }, 'agent-hub code allow'),
      'Then every paired device (your PC, laptop, iPhone) continues the same folders, files and Mona chat. ',
      h('code', {}, 'agent-hub code deny'), ' turns it off again.');
    p.append(h('div', { class: 'section' }, t, c.code_remote ? null : server));
  }

  // ------------------------------------------------------------ 0.12: commands
  async page_commands(p) {
    let list = [];
    try { list = (await api.get('/api/v1/commands')).commands; } catch (e) { p.append(h('p', { class: 'muted' }, e.message)); return; }
    p.append(h('p', { class: 'small-text muted' }, 'Type / at the start of a message to see them. @claude, @codex and @local anywhere in a message send it to that AI; @reviewer, @searcher … ask that agent.'));
    const groups = [...new Set(list.map((c) => c.group))];
    for (const g of groups) {
      p.append(h('h4', {}, g), h('div', { class: 'section commands-table' }, list.filter((c) => c.group === g).flatMap((c) => [
        h('code', {}, c.name + (c.args ? ' ' + c.args : '')),
        h('div', { class: 'cmd-desc' }, c.description)])));
    }
  }

  page_permissions(p) {
    const c = this.conf;
    const folders = h('textarea', { rows: 3 }, (c.extra_folders || []).join('\n'));
    p.append(h('h2', {}, 'Permissions'),
      h('div', { class: 'section' },
        field('Where agents edit freely', select([['app', 'App folders only'],
          ['folders', 'App folders and the folders below'], ['everywhere', 'Anywhere in my home folder']], c.access_mode, (v) => this.save({ access_mode: v }))),
        field('Extra folders (one per line)', folders),
        button('Save folders', { onclick: () => this.save({ extra_folders: folders.value.split('\n').map((s) => s.trim()).filter(Boolean) }) }),
        toggle('Full access', c.full_access, async (v) => {
          if (v && !await confirmDialog('Turn on Full access?', 'Agents will run commands and change files without approval. ' +
            'Sending anything still asks.', 'Turn on', 'danger solid')) { this.render(); return; }
          await this.save({ full_access: v });
        }, 'Agents run file and shell tools without approval. Sending anything still asks.')),
      h('h3', {}, '“Always allow” answers'), h('div', { class: 'section' },
        (c.always_rules || []).length ? c.always_rules.map((r, i) => h('div', { class: 'list-row' }, h('div', { class: 'grow' },
          r.tool + (r.prefix ? ': ' + r.prefix : r.path ? ': ' + r.path : '')),
        button('Remove', { icon: 'trash', iconOnly: true, kind: 'ghost', onclick: () => this.save({ always_rules: c.always_rules.filter((_, j) => j !== i) }).then(() => this.render()) })))
          : h('p', { class: 'muted' }, 'None.')));
  }

  async page_skills(p) {
    const s = await api.get('/api/v1/skills');
    const src = h('textarea', { class: 'skill-input', rows: 3, 'aria-label': 'Add a skill',
      placeholder: 'https://github.com/owner/repo  ·  owner/repo  ·  npx skills add owner/repo --skill name  ·  /plugin marketplace add owner/repo  ·  a pasted SKILL.md' });
    const status = h('div', { class: 'muted small-text', role: 'status' });
    const preview = h('div', { class: 'skill-preview' });
    const view = await import('./chat.js');
    const cards = new view.ChatView(this.state, {});
    const show = (card) => put(preview, cards.skillCard(card, () => { put(preview); this.render(); }));
    const prepare = async (body, raw) => {
      status.textContent = 'Fetching it to show what it contains…';
      try {
        const card = raw ? await api.request('POST', '/api/v1/skills/prepare?name=' + encodeURIComponent(raw.name), raw.data, { type: 'application/zip' })
          : await api.post('/api/v1/skills/prepare', body);
        status.textContent = '';
        show(card);
      } catch (e) { status.textContent = e.message; }
    };
    const fromFile = async (f) => prepare(null, { name: f.name, data: new Uint8Array(await f.arrayBuffer()) });
    const upload = h('input', { type: 'file', accept: '.zip,.skill', class: 'sr-only', onchange: () => { if (upload.files[0]) fromFile(upload.files[0]); } });
    const folder = h('input', { type: 'file', class: 'sr-only', webkitdirectory: true, multiple: true, onchange: async () => {
      const files = [];
      for (const f of folder.files) {
        const bytes = new Uint8Array(await f.arrayBuffer());
        let bin = '';
        for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
        files.push({ path: f.webkitRelativePath || f.name, data: btoa(bin) });
      }
      if (files.length) prepare({ files });
    } });
    folder.setAttribute('webkitdirectory', '');
    const drop = h('div', { class: 'section skill-add' }, field('Add a skill', src, 'A GitHub link, owner/repo, an install command (read, never run) or a SKILL.md. You see it before it installs.'),
      h('div', { class: 'row' }, button('Preview', { kind: 'primary', icon: 'search', onclick: () => prepare({ input: src.value }) }),
        button('Import file', { icon: 'import', onclick: () => upload.click() }), upload,
        button('Import folder', { icon: 'folder', onclick: () => folder.click() }), folder,
        h('span', { class: 'muted small-text' }, 'or drop a .zip here')), status);
    drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('drop'); });
    drop.addEventListener('dragleave', () => drop.classList.remove('drop'));
    drop.addEventListener('drop', (e) => {
      e.preventDefault(); drop.classList.remove('drop');
      const f = e.dataTransfer.files[0];
      if (f && /\.(zip|skill)$/i.test(f.name)) fromFile(f); else status.textContent = 'Drop a .zip or .skill file (use Import folder for a folder).';
    });
    p.append(drop, preview);
    for (const card of s.pending) if (!card.chat) preview.append(cards.skillCard(card, () => this.render()));
    p.append(h('h3', { class: 'section-title' }, 'Installed skills'), h('div', { class: 'section' },
      s.skills.length ? s.skills.map((k) => h('div', { class: 'list-row skill-row' }, icon('skill'), h('div', { class: 'grow' }, h('strong', {}, k.name),
        k.description ? h('div', { class: 'one-line', title: k.description }, k.description.split('\n')[0]) : null,
        h('small', {}, `${k.origin || k.source}${k.pin ? ' · ' + k.pin : k.commit ? ' · commit ' + k.commit.slice(0, 12) : ''}`)),
      toggle('Enabled', k.enabled, async (v) => { await api.patch('/api/v1/skills/' + encodeURIComponent(k.name), { enabled: v }); }),
      button('Check for update', { icon: 'refresh', onclick: async () => {
        status.textContent = `Checking ${k.name}…`;
        try {
          const r = await api.post(`/api/v1/skills/${encodeURIComponent(k.name)}/update`);
          if (r.up_to_date) status.textContent = `${k.name} is up to date.`;
          else if (r.changed_locally) status.textContent = `${k.name} was changed on this computer since it was installed; the source has not changed.`;
          else { status.textContent = `A new version of ${k.name} is available: check it before updating.`; show(r); }
        } catch (e) { status.textContent = e.message; }
      } }),
      button('Remove', { icon: 'trash', onclick: async () => {
        if (await confirmDialog('Remove skill', `Remove the skill "${k.name}"? It is unlinked from every agent and deleted from the library.`, 'Remove', 'danger solid')) { await api.del('/api/v1/skills/' + encodeURIComponent(k.name)); this.render(); }
      } }))) : h('p', { class: 'muted' }, 'No skill installed yet.'),
      h('p', { class: 'muted small-text' }, 'Linked into: ' + (Object.keys(s.targets).join(', ') || 'no agent folder found on the engine computer'))),
      h('h3', {}, 'Tool servers (MCP)'), h('div', { class: 'section' },
        (s.mcp_servers || []).length ? s.mcp_servers.map((m, i) => h('div', { class: 'list-row' }, icon('plug'), h('div', { class: 'grow' }, m.name,
          h('small', {}, `${m.runtime || ''} · ${m.source} ${m.commit ? '· ' + m.commit.slice(0, 10) : ''}`)),
        toggle('', m.enabled, (v) => this.save({ mcp_servers: s.mcp_servers.map((x, j) => (j === i ? { ...x, enabled: v } : x)) }))))
          : h('p', { class: 'muted' }, 'None yet. Tool servers come from a preview card and stay off until you turn them on.')));
  }

  async page_worktrees(p) {
    const c = this.conf;
    const w = await api.get('/api/v1/worktrees');
    const root = h('input', { type: 'text', value: c.worktrees_root || '', placeholder: '~/github/.worktrees' });
    const ci = h('input', { type: 'text', value: c.ci_command || '', placeholder: '~/github/tools/local-ci when present' });
    p.append(h('h2', {}, 'Worktrees'),
      h('div', { class: 'section' }, toggle('Worktree per chat', c.worktrees !== false, (v) => this.save({ worktrees: v }),
        'A chat working in a repository gets its own branch and folder, merged after CI.'),
        field('Worktrees folder', root), field('CI command', ci),
        button('Save', { onclick: () => this.save({ worktrees_root: root.value.trim(), ci_command: ci.value.trim() }) })),
      h('h3', {}, 'Worktrees'), h('div', { class: 'section' }, w.worktrees.length ? w.worktrees.map((x) => h('div', { class: 'list-row' },
        icon('branch'), h('div', { class: 'grow' }, `${x.title} · ${x.branch}`, h('small', {}, `${x.state}${x.path ? ' · ' + x.path : ''}`)),
        x.path ? button('Open chat', { kind: 'small', onclick: () => { location.hash = '#/chat/' + x.chat; } }) : null))
        : h('p', { class: 'muted' }, 'None yet.')));
  }

  async page_devices(p) {
    const d = await api.get('/api/v1/devices');
    const local = this.state.device && this.state.device.kind === 'local';
    const pairBox = h('div', {});
    const makeCode = async () => {
        // 0.10: from any device already connected; the link uses the address this device uses
        const served = this.conf.serve_hosts && this.conf.serve_hosts[0] ? 'https://' + this.conf.serve_hosts[0] : '';
        const base = local || bridge() ? served : location.origin;
        const r = await api.post('/api/v1/devices/pairing', { base });
        put(pairBox, h('div', { class: 'section' }, h('div', { class: 'row', style: { alignItems: 'flex-start' } },
          r.qr ? h('div', { class: 'qr', html: r.qr, 'aria-label': 'Pairing QR code' }) : null,
          h('div', {}, h('p', {}, 'Scan with the phone camera, or open the address and type the code:'),
            h('div', { class: 'code-big' }, r.code), h('p', { class: 'small-text muted' }, r.link),
            h('p', { class: 'small-text muted' }, 'Valid once, for five minutes. On the iPhone, then Share › Add to Home Screen.'),
            button('New code', { kind: 'small', icon: 'refresh', onclick: () => makeCode() })))));
    };
    p.append(h('h2', {}, 'Devices'),
      h('p', { class: 'muted' }, 'Pair a phone or PC once; revoke it to cut it off at once.'),
      h('div', { class: 'section' }, d.devices.map((x) => h('div', { class: 'list-row' }, icon(x.kind === 'local' ? 'laptop' : /phone|iphone|android/i.test(x.name) ? 'phone' : 'devices'),
        h('div', { class: 'grow' }, x.name + (this.state.device && x.id === this.state.device.id ? ' (this device)' : ''),
          h('small', {}, `paired ${new Date(x.created * 1000).toLocaleDateString()} · last seen ${x.last_seen ? new Date(x.last_seen * 1000).toLocaleString() : 'never'}`)),
        local && x.kind !== 'local' ? button('Revoke', { kind: 'danger small', onclick: async () => {
          if (await confirmDialog('Revoke device', `Revoke ${x.name}? It must be paired again to connect.`, 'Revoke', 'danger solid')) { await api.del('/api/v1/devices/' + x.id); this.render(); }
        } }) : null))),
      h('div', {}, button('Pair a device', { kind: 'primary', icon: 'qr', onclick: () => makeCode() }), pairBox,
      h('p', { class: 'muted small-text' }, 'Any connected device can add another one. A device stays signed in: no new code is needed after closing the app.')));
  }

  async page_notifications(p) {
    const c = this.conf;
    const st = await pushState();
    p.append(h('h2', {}, 'Notifications'),
      h('div', { class: 'section' }, h('h3', {}, 'On this device'),
        h('p', { class: 'muted small-text' }, st.text),
        st.supported ? h('div', { class: 'row' }, st.subscribed ? button('Turn off on this device', { onclick: async () => { await unsubscribePush(); this.render(); } })
          : button('Turn on for this device', { kind: 'primary', icon: 'bell', onclick: async () => {
            try { await subscribePush(); toast('Notifications are on'); } catch (e) { toast(e.message, 'error'); }
            this.render();
          } }), st.subscribed ? button('Send a test', { onclick: () => api.post('/api/v1/push/test').then((r) => toast(r.accepted ? 'Sent' : 'The push service did not accept it')) }) : null) : null),
      h('div', { class: 'section' }, h('h3', {}, 'What is sent'),
        toggle('Approvals waiting', c.push_approval, (v) => this.save({ push_approval: v }), 'Notify you when an agent waits for your approval.'),
        toggle('Replies ready', c.push_run_finished, (v) => this.save({ push_run_finished: v }), 'Notify you when a reply is finished.'),
        toggle('Reminders', c.push_reminder, (v) => this.save({ push_reminder: v }), 'Calendar reminders and to-do deadlines.'),
        toggle('Meetings', c.push_meeting !== false, (v) => this.save({ push_meeting: v }), 'Phone notification before a meeting, with Join.'),
        toggle('3D prints', c.push_print !== false, (v) => this.save({ push_print: v }), 'A print finished, stopped or paused.'),
        h('p', { class: 'muted small-text' }, 'Encrypted for your device; the push service cannot read it.')),
      h('div', { class: 'section' }, h('h3', {}, 'In the app'),
        toggle('Show confirmations', !!c.show_confirmations, (v) => this.save({ show_confirmations: v }),
          'Short notices such as “Saved”, “Copied” or “New note” for what you just did. Off: only errors, warnings and what you could not see otherwise.')));
  }

  // ------------------------------------------------------------ GitHub (0.27): set up once, from any device. Mona
  // installs the GitHub CLI in your home folder (no administrator rights; on a server in Docker it stays on the volume,
  // so updates keep it), you sign in with a one-time code at github.com/login/device, git uses that sign-in, and
  // commits get your name and GitHub's private address. No token is ever typed into Mona or shown.
  async page_github(p) {
    const box = h('div');
    p.append(box);
    const draw = async () => {
      let st;
      try { st = await api.get('/api/v1/github'); } catch (e) { put(box, h('p', { class: 'muted' }, e.message)); return; }
      const step = (n, done, title, body) => h('div', { class: 'section gh-step' + (done ? ' done' : '') },
        h('h3', {}, h('span', { class: 'gh-num' }, done ? icon('check') : String(n)), title), body);
      const busy = (b, label) => { b.disabled = true; b.querySelector('span:not(.icon)') && (b.querySelector('span:not(.icon)').textContent = label); };
      const flow = st.login_flow || {};
      const install = button(st.installed ? 'Update the GitHub CLI' : 'Install the GitHub CLI', { kind: st.installed ? 'small' : 'primary', icon: 'download', onclick: async () => {
        busy(install, 'Installing…');
        try { const r = await api.post('/api/v1/github/install'); toast(`GitHub CLI ${r.version} is installed`, 'info'); } catch (e) { toast(e.message, 'error'); }
        draw();
      } });
      const signIn = button(flow.state === 'waiting' ? 'Waiting for GitHub…' : 'Sign in to GitHub', { kind: 'primary', icon: 'key', disabled: !st.installed, onclick: async () => {
        busy(signIn, 'Starting…');
        try { await api.post('/api/v1/github/login'); } catch (e) { toast(e.message, 'error'); }
        draw();
      } });
      const name = h('input', { type: 'text', value: st.identity.name || '', placeholder: 'Your name' });
      const mail = h('input', { type: 'text', value: st.identity.email || '', placeholder: 'id+login@users.noreply.github.com' });
      put(box,
        h('p', { class: 'muted' }, 'Once this is done, the agents in Mona can push, open pull requests and publish releases on your repositories — ' +
          'on the computer or server where Mona runs. Anything that sends something away still asks you first, unless you allowed it.'),
        step(1, st.installed, 'GitHub CLI', h('div', {},
          h('p', { class: 'small-text muted' }, st.installed ? `Installed${st.version ? ' — version ' + st.version : ''}: ${st.path}` :
            st.can_install ? 'Not installed. Mona downloads it from GitHub, checks it and puts it in your home folder (no administrator rights).' : 'Not installed: ' + 'see cli.github.com.'),
          st.can_install ? h('div', { class: 'row' }, install) : null)),
        step(2, !!st.login, 'Sign in', h('div', {},
          st.login ? h('p', {}, 'Signed in as ', h('strong', {}, st.login), '.') : null,
          !st.login && flow.state === 'waiting' && flow.code ? h('div', { class: 'gh-code' },
            h('p', {}, 'On any device, open ', h('a', { href: flow.url, target: '_blank', rel: 'noopener noreferrer' }, 'github.com/login/device'), ' and type this code:'),
            h('div', { class: 'gh-code-value' }, flow.code, button('Copy', { icon: 'copy', iconOnly: true, kind: 'ghost small', onclick: () => navigator.clipboard.writeText(flow.code) })),
            h('p', { class: 'muted small-text' }, 'This page updates by itself when GitHub confirms.'),
            button('Cancel', { kind: 'small', onclick: async () => { await api.post('/api/v1/github/login/cancel'); draw(); } })) : null,
          !st.login && flow.state === 'failed' ? h('p', { class: 'warn-text' }, flow.error) : null,
          st.error ? h('p', { class: 'warn-text small-text' }, st.error) : null,
          h('div', { class: 'row' }, st.login ? button('Sign out', { kind: 'small', onclick: async () => {
            if (await confirmDialog('Sign out of GitHub?', 'The agents in Mona can no longer push or publish until you sign in again.', 'Sign out')) { await api.post('/api/v1/github/logout').catch((e) => toast(e.message, 'error')); draw(); }
          } }) : flow.state === 'waiting' && flow.code ? null : signIn))),
        step(3, st.git_uses_gh && !!st.identity.email, 'Git uses this sign-in', h('div', {},
          h('p', { class: 'small-text muted' }, st.git_uses_gh ? 'git push and git pull use your GitHub sign-in.' : 'Not yet: git would ask for a password.'),
          h('div', { class: 'gh-identity' }, field('Name in commits', name), field('E-mail in commits', mail, "GitHub's private no-reply address keeps your own address out of public history.")),
          h('div', { class: 'row' },
            button('Save', { kind: 'small', onclick: async () => { try { await api.put('/api/v1/github/identity', { name: name.value, email: mail.value }); toast('Saved'); draw(); } catch (e) { toast(e.message, 'error'); } } }),
            st.login && !st.git_uses_gh ? button('Let git use the sign-in', { kind: 'primary small', onclick: async () => { try { await api.post('/api/v1/github/setup-git'); draw(); } catch (e) { toast(e.message, 'error'); } } }) : null))),
        h('p', { class: 'muted small-text' }, 'On a server you can also do it in a terminal: ', h('code', {}, 'agent-hub github setup'),
          ' (Docker: ', h('code', {}, 'docker compose exec agent-hub agent-hub github setup'), ').'));
      if (flow.state === 'waiting') { clearTimeout(this.ghTimer); this.ghTimer = setTimeout(() => { if (box.isConnected) draw(); }, 3000); }
    };
    await draw();
  }

  // ------------------------------------------------------------ Purrview (0.9): its own settings, stored by the
  // engine in newspaper/settings.json (secrets in the keyring or vault, write-only)
  async npConf(fresh = false) {
    if (!this._np || fresh) this._np = await api.get('/api/v1/newspaper/settings');
    return this._np;
  }

  async npSave(fields) {
    try { this._np = await api.put('/api/v1/newspaper/settings', fields); toast('Saved'); }
    catch (e) { toast(e.message, 'error'); }
    return this._np;
  }

  npList(label, key, c, hint, placeholder = 'One per line') {
    const area = h('textarea', { rows: 3, placeholder, 'data-np': key }, (c[key] || []).join('\n'));
    return h('div', {}, field(label, area, hint), h('div', { class: 'row' }, button('Save', { kind: 'small', onclick: () =>
      this.npSave({ [key]: area.value.split('\n').map((x) => x.trim()).filter(Boolean) }) })));
  }

  npNumber(label, key, c, min, max, hint = '', step = 1) {
    const input = h('input', { type: 'number', min: String(min), max: String(max), step: String(step), value: String(c[key]), 'data-np': key,
      onchange: (e) => this.npSave({ [key]: Number(e.target.value) }) });
    return field(label, input, hint);
  }

  npText(label, key, c, hint = '', type = 'text', placeholder = '') {
    return field(label, h('input', { type, value: c[key] || '', placeholder, 'data-np': key, onchange: (e) => this.npSave({ [key]: e.target.value.trim() }) }), hint);
  }

  async np_intro(p) {
    const c = await this.npConf(true);
    let checks = [];
    try { checks = (await api.get('/api/v1/newspaper/check')).checks || []; } catch {}
    p.append(h('p', { class: 'muted' }, 'Every day Mona finds newly published papers, reads the few that fit your interests in full ' +
      '(figures included) and explains each one faithfully, so you know what it is about and can decide whether to read it.'),
    checks.length ? h('div', { class: 'section' }, h('div', { class: 'setup-check', role: 'list', 'aria-label': 'Is Purrview ready' },
      checks.map((x) => [h('span', { class: 'dot ' + x.level, title: { ok: 'Ready', warn: 'Could be better', bad: 'Needs your attention' }[x.level] }),
        h('div', { role: 'listitem' }, h('b', {}, x.title + ': '), x.text,
          x.page ? h('a', { href: '#/settings/' + x.page }, 'Open') : null)])),
    h('div', { class: 'row', style: { marginTop: '10px' } }, button('Prepare an edition now', { icon: 'refresh', kind: 'primary', onclick: async () => {
      try { await api.post('/api/v1/newspaper/run'); toast('Preparing an edition'); location.hash = '#/paper'; } catch (e) { toast(e.message, 'error'); } } })))
      : (c.enabled ? null : h('p', { class: 'small-text muted' }, 'It is off until you turn it on below.')));
  }

  async np_schedule(p) {
    const c = await this.npConf();
    const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
    const chosen = new Set(c.days || []);
    p.append(h('div', { class: 'section' },
      toggle('Prepare every day', !!c.enabled, (v) => this.npSave({ enabled: v }), 'An edition of new papers is ready each morning.'),
      this.npText('Preparation time', 'time', c, "In the server's local time.", 'time'),
      h('div', { class: 'field' }, h('span', {}, 'Days of the week'), h('div', { class: 'row', role: 'group', 'aria-label': 'Days of the week' },
        days.map((d, i) => toggle(d, chosen.has(i), (v) => { v ? chosen.add(i) : chosen.delete(i); this.npSave({ days: [...chosen].sort() }); })))),
      toggle('Catch up after downtime', c.catch_up !== false, (v) => this.npSave({ catch_up: v }),
        'If the engine was off at that time, prepare it once when it starts. Never twice a day.')));
  }

  async np_edition(p) {
    const c = await this.npConf();
    p.append(h('div', { class: 'section' },
      this.npNumber('Number of papers', 'papers', c, 1, 6),
      this.npNumber('Reading time (minutes)', 'reading_minutes', c, 3, 120, 'About 200 words a minute; texts are shortened to fit.'),
      toggle('Background paper', c.background_slot !== false, (v) => this.npSave({ background_slot: v }), 'An older paper that helps to understand a new one.'),
      toggle('Exploration paper', c.exploration_slot !== false, (v) => this.npSave({ exploration_slot: v }), 'Outside your focus but close in method; at most one.'),
      this.npText('Language', 'language', c, 'The language of the presentation.'),
      this.npNumber('Keep editions (days)', 'retention_days', c, 1, 365, 'Older editions and their PDFs are deleted; starred articles stay.'),
      h('div', { class: 'row' }, button('Prepare an edition now', { icon: 'refresh', onclick: async () => {
        try { await api.post('/api/v1/newspaper/run'); toast('Preparing an edition'); location.hash = '#/paper'; } catch (e) { toast(e.message, 'error'); } } }))));
  }

  async np_interests(p) {
    const c = await this.npConf();
    const focus = h('textarea', { rows: 3, placeholder: 'For example: transport in thin films of System B', 'data-np': 'focus' }, c.focus || '');
    const interests = h('textarea', { rows: 3, placeholder: 'One per line: subject | weight from 0 to 1, e.g. Topic A | 0.5' },
      (c.interests || []).map((i) => `${i.text} | ${i.weight}`).join('\n'));
    let sug = { suggestions: [] };
    try { sug = await api.get('/api/v1/newspaper/suggestions'); } catch {}
    const projects = this.state.projects || [];
    const chosen = new Set(c.suggest_projects || []);
    p.append(h('div', { class: 'section' },
      field('Current focus', focus, 'What you work on now, in your own words. A changed focus fades out slowly.'),
      h('div', { class: 'row' }, button('Save focus', { kind: 'small', onclick: () => this.npSave({ focus: focus.value }) })),
      this.npList('Keywords', 'keywords', c, 'Words that describe your focus.'),
      field('Other interests', interests, 'Each with a weight from 0 to 1.'),
      h('div', { class: 'row' }, button('Save interests', { kind: 'small', onclick: () => this.npSave({ interests: interests.value.split('\n')
        .map((l) => l.split('|')).filter((x) => x[0].trim()).map((x) => ({ text: x[0].trim(), weight: Math.max(0, Math.min(1, Number(x[1] || 0.5))) })) }) })),
      this.npList('Seed papers (DOIs)', 'seed_dois', c, 'Papers that describe your interests well.', '10.1234/abcd'),
      this.npList('Followed authors', 'authors', c, 'Their new papers rank higher.'),
      this.npList('Muted topics', 'muted', c, 'Papers about these never appear.'),
      this.npNumber('Focus fade (days)', 'focus_half_life_days', c, 1, 365, 'After a change, the old focus loses half its weight in this many days.'),
      toggle('Suggest from chats', !!c.suggest_from_chats, (v) => this.npSave({ suggest_from_chats: v }),
        'Propose new keywords from recent chats of the projects below; nothing changes until you accept.'),
      h('div', { class: 'row', role: 'group', 'aria-label': 'Projects to read' }, projects.map((pr) => toggle(pr.name, chosen.has(pr.id), (v) => {
        v ? chosen.add(pr.id) : chosen.delete(pr.id); this.npSave({ suggest_projects: [...chosen] }); }))),
      (sug.suggestions || []).map((sgg) => h('div', { class: 'list-row' }, h('div', { class: 'grow' }, `Add the keyword “${sgg.keyword}”?`),
        button('Accept', { kind: 'small primary', onclick: async () => { await api.post('/api/v1/newspaper/suggestions/' + sgg.id, { accept: true }); this.render(); } }),
        button('Reject', { kind: 'small', onclick: async () => { await api.post('/api/v1/newspaper/suggestions/' + sgg.id, { accept: false }); this.render(); } })))));
  }

  async np_sources(p) {
    const c = await this.npConf();
    p.append(h('div', { class: 'section' },
      toggle('Published papers only', c.published_only !== false, (v) => this.npSave({ published_only: v }),
        'Preprints (arXiv and other servers) are left out; a paper counts once a journal has published it.'),
      field('Journals accepted', select([['established', 'Established journals, and the ones I list below'], ['any', 'Any journal']],
        c.journal_quality || 'established', (v) => this.npSave({ journal_quality: v })),
        'Established: an h-index of 100 or more, or highly cited for a young journal (figures from OpenAlex).'),
      toggle('Consensus', c.use_consensus !== false, (v) => this.npSave({ use_consensus: v }),
        'When you are signed in (Settings › Research sources): it finds published papers on your focus and gives each article its context.'),
      this.npList('Journals', 'journals', c, 'ISSN or name, looked up in OpenAlex. Always accepted.'),
      this.npList('arXiv categories', 'arxiv_categories', c, 'For example physics.gen-ph. With "Published papers only", an arXiv entry appears once it carries its journal\'s DOI.'),
      this.npList('Journal feeds (RSS)', 'rss_feeds', c, 'RSS addresses of journals you follow.', 'https://example.org/feed.rss'),
      this.npText('Contact e-mail', 'contact_email', c, 'Sent to the literature services as polite use requires; needed for Unpaywall. Kept private on the engine.', 'email', 'you@example.org'),
      toggle('OpenAlex', c.use_openalex !== false, (v) => this.npSave({ use_openalex: v })),
      toggle('Crossref', c.use_crossref !== false, (v) => this.npSave({ use_crossref: v })),
      toggle('Semantic Scholar', c.use_semantic_scholar !== false, (v) => this.npSave({ use_semantic_scholar: v }), 'References and citation counts, for background papers.')));
  }

  async np_model(p) {
    const c = await this.npConf();
    const models = (this.state.backends || []);
    const cloud = models.filter((b) => !b.tools || ['claude-code', 'codex'].includes(b.kind));
    const local = models.filter((b) => b.group === 'local');
    p.append(h('div', { class: 'section' },
      field('Writing model', select([['', 'Automatic: the first API key']].concat(cloud.map((b) => [b.key, b.label + (['claude-code', 'codex'].includes(b.kind) ? ' (subscription, usage guard)' : '')])),
        c.writing_backend || '', (v) => this.npSave({ writing_backend: v })), 'A subscription is used only when you pick it here, and only while the usage guard allows it.'),
      this.npText('Model name', 'writing_model', c, "Empty: the account's own model. A mid-size model is enough."),
      field('Shortlist model (local)', select([['', 'The local judge, if set']].concat(local.map((b) => [b.model || b.key, b.label])), c.shortlist_model || '',
        (v) => this.npSave({ shortlist_model: v }))),
      this.npText('Embedding model (local)', 'embedding_model', c, 'An Ollama embedding model, e.g. nomic-embed-text. Empty: word statistics on this computer.'),
      this.npNumber('Daily token budget', 'daily_token_budget', c, 0, 10000000, 'Input and output tokens per edition. Over it: fewer papers, then the next model.'),
      this.npNumber('Cost cap (USD, 0 = off)', 'cost_cap_usd', c, 0, 100, 'Checked on an estimate before writing.', 0.01),
      toggle('Batch requests', c.batch_api !== false, (v) => this.npSave({ batch_api: v }), 'Cheaper, slower requests when the account offers them.'),
      this.npNumber('Subscription guard (%)', 'guard_percent', c, 0, 100, 'A subscription is used only below this share of its window …'),
      this.npNumber('Guard reset (hours)', 'guard_hours', c, 0, 168, '… above it, only when its window resets within this many hours.'),
      field('When the model is unavailable', select([['chain', 'Another API key, then a local model, then the agents, then abstracts only'], ['abstract', 'Abstracts only']],
        c.fallback, (v) => this.npSave({ fallback: v }))),
      toggle('Let the agents write', c.agents_write !== false, (v) => this.npSave({ agents_write: v }),
        'Claude Code or Codex write the articles when no API key or local model can, within the subscription guard.'),
      toggle('Unknown usage is fine', c.guard_allow_unknown !== false, (v) => this.npSave({ guard_allow_unknown: v }),
        'An agent whose usage is not reported yet may still write.'),
      toggle('Recap, equations and figures', c.recap !== false, (v) => this.npSave({ recap: v }),
        'Each article explains the whole paper step by step, with its key equations and the figures that illustrate it.'),
      toggle('Papers read in full', c.require_full_text !== false, (v) => this.npSave({ require_full_text: v }),
        'A paper whose full text cannot be read gives way to the next best one that can.'),
      toggle('Fact-check each article', c.review_pass !== false, (v) => this.npSave({ review_pass: v }),
        'A second call reads the paper again and corrects the article.'),
      toggle('Show the figures to the model', c.read_figures !== false, (v) => this.npSave({ read_figures: v }),
        'The model looks at pictures of the figures before it explains them.'),
      this.npNumber('Text per paper (tokens)', 'token_cap', c, 1000, 64000, '24000 holds a whole paper.')));
  }

  async np_library(p) {
    const c = await this.npConf();
    let st = {};
    try { st = await api.get('/api/v1/newspaper/library/status'); } catch {}
    const pw = h('input', { type: 'password', placeholder: c.has_library_password ? 'Saved (type to replace)' : 'Password', autocomplete: 'off' });
    const doi = h('input', { type: 'text', placeholder: '10.1234/abcd' });
    const cookie = h('input', { type: 'password', placeholder: 'Session cookie (advanced)', autocomplete: 'off' });
    const signIn = async () => {
      try {
        const r = await api.post('/api/v1/newspaper/library/signin');
        if (bridge()) {
          const got = await call('librarySignIn', r.url);
          if (got) { await api.post('/api/v1/newspaper/library/session', { cookie: got }); toast('Signed in'); this.render(); }
        } else window.open(r.url, '_blank', 'noopener');
      } catch (e) { toast(e.message, 'error'); }
    };
    p.append(h('div', { class: 'section' },
      h('p', { class: 'small-text muted' }, "Your institution's terms of use for e-resources apply. The library is used only for the papers chosen for an edition " +
        '(never for candidates), one at a time with pauses, and an open-access copy is always tried first.'),
      toggle('Use my library', !!c.library_enabled, (v) => this.npSave({ library_enabled: v }), 'Off by default.'),
      this.npText('Proxy prefix', 'library_proxy', c, 'EZproxy style, https only.', 'url', 'https://library-proxy.example.edu/login?url='),
      field('Sign-in method', select([['session', 'Session: sign in once in a window (single sign-on, two-factor)'], ['password', 'Username and password (fallback)']],
        c.library_signin, (v) => this.npSave({ library_signin: v }))),
      c.library_signin === 'password' ? [this.npText('Username', 'library_username', c), field('Password', pw, 'Kept in the keyring or the server vault, never shown again.'),
        h('div', { class: 'row' }, button('Save password', { kind: 'small', onclick: () => { if (pw.value) this.npSave({ library_password: pw.value }); pw.value = ''; } }))] : null,
      this.npNumber('Daily maximum', 'library_daily_max', c, 0, 10, 'Full texts per day through the library, 10 at most.'),
      h('p', { class: 'small-text' }, `Session: ${st.state || 'none'} · used today: ${st.used_today || 0} · left: ${st.remaining ?? '—'}`),
      h('div', { class: 'row' }, button('Sign in now', { icon: 'key', onclick: signIn })),
      bridge() ? null : collapsible('Paste a session (advanced)', h('p', { class: 'small-text muted' }, 'In a browser without the app, sign in on the proxy page, then copy its session cookie here.'),
        cookie, button('Save session', { kind: 'small', onclick: async () => { await api.post('/api/v1/newspaper/library/session', { cookie: cookie.value }); cookie.value = ''; toast('Saved'); this.render(); } })),
      field('Test with a DOI', doi), h('div', { class: 'row' }, button('Test', { kind: 'small', onclick: async () => {
        try { const r = await api.post('/api/v1/newspaper/library/test', { doi: doi.value }); toast(r.ok ? `Found (${r.via})` : r.reason, r.ok ? '' : 'error'); }
        catch (e) { toast(e.message, 'error'); } } }))));
  }

  // 0.14: printing that says what works and what is missing, with the buttons to try and to repair it
  async np_printing(p) {
    const box = h('div', {});
    p.append(box);
    const when = (ts) => (ts ? new Date(ts * 1000).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : '');
    const draw = async (fresh = false) => {
      const c = await this.npConf(fresh);
      put(box, h('p', { class: 'muted small-text' }, 'Checking the printing setup…'));
      let k = { printers: [], status: {}, problems: [] };
      try { k = await api.get('/api/v1/newspaper/printing/check'); } catch (e) { k.problems = [e.message]; }
      const status = (name) => ({ ready: 'ready', printing: 'printing', paused: 'paused' }[(k.status || {})[name]] || (k.status || {})[name] || '');
      const line = (ok, label, value) => h('div', { class: 'check-line' + (ok ? ' ok' : ' bad') }, icon(ok ? 'check' : 'warning'),
        h('span', { class: 'check-label' }, label), h('span', { class: 'check-value' }, value));
      const renderer = k.renderer === 'weasyprint' ? `WeasyPrint ${k.weasyprint}` : k.renderer === 'chromium' ? 'headless Chromium (WeasyPrint missing)' : 'none';
      const target = c.printer || k.default || '';
      const actions = h('div', { class: 'row wrap' },
        button('Refresh printers', { icon: 'refresh', kind: 'small', onclick: () => draw(true) }),
        button('Check again', { icon: 'check', kind: 'small', onclick: () => draw(true) }),
        (!k.renderer || k.weasyprint_error === 'not installed') ? button('Repair', { icon: 'download', kind: 'small primary', onclick: async (e) => {
          const b = e.currentTarget; b.disabled = true; b.lastChild.textContent = 'Installing…';
          try {
            const r = await api.post('/api/v1/newspaper/printing/repair');
            toast(r.ok ? (r.installed.length ? 'Installed: ' + r.installed.join(', ') : 'Nothing was missing') : 'Repair failed: ' + r.log.slice(-200), r.ok ? '' : 'error');
          } catch (err) { toast(err.message, 'error'); }
          draw(true);
        } }) : null,
        button('Print a test page', { icon: 'newspaper', kind: 'small', onclick: async () => {
          try { const r = await api.post('/api/v1/newspaper/printers/test'); toast(r.ok ? 'Test page sent to ' + (target || 'the default printer') : r.error || r.output || 'Not printed', r.ok ? '' : 'error'); }
          catch (e) { toast(e.message, 'error'); }
          draw(true);
        } }),
        button('Generate a test PDF', { icon: 'file-pdf', kind: 'small', onclick: async () => {
          try {
            const r = await api.request('GET', '/api/v1/newspaper/printing/test-pdf', undefined, { raw: true });
            const url = URL.createObjectURL(await r.blob());
            const a = h('a', { href: url, download: 'daily-paper-test.pdf' }); document.body.append(a); a.click(); a.remove();
            setTimeout(() => URL.revokeObjectURL(url), 60000);
          } catch (e) { toast(e.message, 'error'); }
        } }),
        button('Print the latest edition now', { icon: 'run', kind: 'small', onclick: async () => {
          try {
            const r = await api.post('/api/v1/newspaper/printing/print-latest');
            toast(r.ok ? (r.where === 'device' ? 'Sent to ' + (r.devices || []).join(', ') : 'Printing on ' + (target || 'the default printer')) : (r.error || r.reason || 'Not printed'), r.ok ? '' : 'error');
          } catch (e) { toast(e.message, 'error'); }
          draw(true);
        } }));
      const printerOptions = [['', k.default ? `(the system's default: ${k.default})` : '(the system\'s default printer)']]
        .concat((k.printers || []).map((x) => [x, x + (status(x) ? ` — ${status(x)}` : '')]))
        .concat(c.printer && !(k.printers || []).includes(c.printer) ? [[c.printer, `${c.printer} — not found`]] : []);
      const what = c.print_enabled ? `Every day at ${c.print_time}, the day's edition (at most ${c.max_pages} page(s), ${c.paper}, ${c.duplex ? 'two-sided' : 'one-sided'}, ` +
        `${c.print_color !== false ? 'in colour' : 'in black and white'}, ${c.copies} cop${c.copies === 1 ? 'y' : 'ies'}) is printed ${c.print_where === 'device' ? 'on a paired desktop at home' : 'on ' + (target || 'the default printer')}.` : 'Nothing is printed automatically.';
      put(box,
        h('div', { class: 'section print-check' },
          h('h4', {}, 'Printing check'),
          line(!!k.renderer, 'PDF', renderer),
          k.deployment !== 'desktop' || k.platform !== 'win32' ? line(!!k.cups_client, 'Printing software (CUPS)', k.cups_client ? 'installed' : 'missing') : null,
          k.platform !== 'win32' ? line(!!k.cups_server, 'Printing service', k.cups_server ? 'reachable' : 'not reachable') : null,
          line((k.printers || []).length > 0, 'Printers found', (k.printers || []).length ? (k.printers || []).join(', ') : 'none'),
          line(!!target && (!k.selected_state || k.selected_state !== 'paused') && (!c.printer || (k.printers || []).includes(c.printer)), 'Printer used',
            target ? `${target}${k.selected_state ? ' (' + k.selected_state + ')' : ''}${!c.printer ? ', the system\'s default' : ''}` : 'none chosen'),
          k.last_ok ? line(true, 'Last printed', `${when(k.last_ok.ts)}${k.last_ok.where === 'device' ? ' on a paired desktop' : ''}`) : null,
          k.last_error ? line(false, 'Last error', `${when(k.last_error.ts)}: ${k.last_error.error || 'not printed'}`) : null,
          (k.problems || []).length ? h('ul', { class: 'check-problems small-text' }, (k.problems || []).map((x) => h('li', {}, x))) : h('p', { class: 'small-text muted' }, 'Everything needed to make and print Purrview is there.'),
          k.system_fix ? h('div', { class: 'small-text' }, 'Needs an administrator, once:', h('pre', { class: 'code-line' }, k.system_fix)) : null,
          actions),
        h('div', { class: 'section' },
          h('p', { class: 'small-text' }, what + ' This is a local action you set up here, so it does not ask for approval each day. A printing problem never stops the edition itself.'),
          toggle('Print every day', !!c.print_enabled, (v) => this.npSave({ print_enabled: v })),
          this.npText('Print time', 'print_time', c, '', 'time'),
          field('Where it prints', select([['engine', 'On the server (CUPS printer it can reach)'], ['device', 'On a paired desktop at home']], c.print_where, (v) => this.npSave({ print_where: v }))),
          field('No desktop online', select([['later', 'Print when one comes online later today'], ['skip', 'Skip that day']], c.print_offline, (v) => this.npSave({ print_offline: v }))),
          field('Printer', select(printerOptions, c.printer || '', async (v) => { await this.npSave({ printer: v }); draw(true); }),
            'Printers found by CUPS (most network printers are found by themselves). Works without a system default printer.'),
          this.npNumber('Copies', 'copies', c, 1, 10),
          toggle('Two-sided', c.duplex !== false, (v) => this.npSave({ duplex: v })),
          toggle('Colour', c.print_color !== false, (v) => this.npSave({ print_color: v }),
            k.platform === 'win32' ? 'Off: black and white. On Windows, the printer\'s own setting decides.' : 'Off: black and white (saves the colour ink).'),
          field('Paper size', select([['A4', 'A4'], ['Letter', 'Letter']], c.paper, (v) => this.npSave({ paper: v }))),
          this.npNumber('Page limit', 'max_pages', c, 1, 20, 'Short versions first, then smaller figures, no glossary, fewer articles. Text stays at 10 pt or more.')));
    };
    await draw();
  }

  async np_feed(p) {
    const c = await this.npConf();
    const base = (this.conf.serve_hosts || [])[0] ? 'https://' + this.conf.serve_hosts[0] : location.origin;
    const url = c.feed_token ? `${base}/feed/daily-paper.rss?token=${c.feed_token}` : '';
    p.append(h('div', { class: 'section' },
      toggle('Magic Mirror feed', !!c.feed_enabled, async (v) => { await this.npSave({ feed_enabled: v }); this.render(); },
        'Titles, the reason each was chosen, authors and links; no images. Reachable only where the engine is (this computer or your tailnet).'),
      url ? h('div', { class: 'field' }, h('span', {}, 'Feed address'), h('code', { class: 'small-text', style: { overflowWrap: 'anywhere' } }, url),
        h('div', { class: 'row' }, button('Copy', { kind: 'small', icon: 'copy', onclick: () => navigator.clipboard.writeText(url).then(() => toast('Copied')) }),
          button('Regenerate feed address', { kind: 'small', icon: 'refresh', onclick: async () => { await api.post('/api/v1/newspaper/feed/token'); await this.npConf(true); this.render(); } }))) : null,
      toggle('Notify when ready', c.push_ready !== false, (v) => this.npSave({ push_ready: v }), "\"Today's paper is ready\" on your devices.")));
  }

  async np_notes(p) {
    let n = { notes: '', comments: 0 };
    try { n = await api.get('/api/v1/newspaper/notes'); } catch {}
    const c = await this.npConf();
    const area = h('textarea', { rows: 8, placeholder: 'Nothing yet: the notes are written from your comments on articles.' }, n.notes || '');
    p.append(h('div', { class: 'section' },
      field('Writing notes', area, `300 words at most; they go into every writing request. ${n.comments} comment(s) so far.`),
      h('div', { class: 'row' }, button('Save notes', { kind: 'small', onclick: async () => { await api.put('/api/v1/newspaper/notes', { notes: area.value }); toast('Saved'); } }),
        button('Regenerate from comments', { kind: 'small', icon: 'refresh', onclick: async () => {
          try { const r = await api.post('/api/v1/newspaper/notes/regenerate'); area.value = r.notes; toast('Regenerated'); } catch (e) { toast(e.message, 'error'); } } })),
      this.npNumber('Condense every (days)', 'notes_every_days', c, 1, 60),
      this.npNumber('Or after comments', 'notes_after_comments', c, 1, 200)));
  }

  // the research crew (0.9.2): five agent roles that practise on every edition and help with research work
  async np_crew(p) {
    let cr = null;
    try { cr = await api.get('/api/v1/newspaper/crew'); } catch {}
    const c = await this.npConf();
    p.append(h('p', { class: 'muted' }, 'Every edition is practice for the research agents, the way reading papers is ' +
      'practice for you. They learn from the fact checker\'s corrections, your ratings, tags and comments, and which ' +
      'sources gave you good papers, and they keep a notebook of the papers read. Claude Code and Codex get them as ' +
      'skills (Settings › Skills), so they help when you write, search for sources or want something explained. ' +
      'Learning costs no tokens; the weekly reflection is one small request within the budget.'));
    p.append(h('div', { class: 'section' },
      toggle('Practise on each edition', c.crew_enabled !== false, async (v) => { await this.npSave({ crew_enabled: v }); this.render(); },
        'The research agents learn from every edition; they are the built-in Searcher, Reader, Writer, Synthesist and Reviewer.'),
      toggle('Weekly reflection', c.crew_reflection !== false, (v) => this.npSave({ crew_reflection: v }),
        'One small request a week writes practice notes from the corrections, ratings and comments.'),
      this.npNumber('Reflect every (days)', 'crew_reflect_days', c, 1, 60),
      toggle('Use in Purrview', c.crew_in_writing !== false, (v) => this.npSave({ crew_in_writing: v }),
        "The paper's own writing follows what the crew learned.")));
    if (!cr) return;
    p.append(h('p', { class: 'muted small-text' }, `Practice so far: ${cr.papers} paper(s) in ${cr.editions} edition(s); ` +
      `notebook: ${cr.notebook} paper(s), ${cr.glossary} term(s).`),
      h('div', { class: 'row' },
        button('Learn from past editions', { kind: 'small', icon: 'refresh', onclick: async () => {
          try { const r = await api.post('/api/v1/newspaper/crew/learn'); toast(`Learned from ${r.learned} edition(s)`); this.render(); } catch (e) { toast(e.message, 'error'); } } }),
        button('Reflect now', { kind: 'small', icon: 'ai', onclick: async () => {
          try { await api.post('/api/v1/newspaper/crew/reflect'); toast('Practice notes written'); this.render(); } catch (e) { toast(e.message, 'error'); } } }),
        button('Start the practice again', { kind: 'small', icon: 'trash', onclick: async () => {
          if (!(await confirmDialog('Start the practice again?', 'The notebook, the counts and the practice notes are erased; your editions, ratings and comments stay.', 'Start again'))) return;
          await api.post('/api/v1/newspaper/crew/forget', { confirm: true }); this.render(); } })));
    for (const r of cr.roles || []) {
      p.append(h('div', { class: 'section' }, h('h4', {}, r.title), h('p', { class: 'muted small-text' }, r.description),
        (r.lessons || []).length ? h('ul', { class: 'small-text' }, r.lessons.map((l) => h('li', { style: { whiteSpace: 'pre-wrap' } }, l)))
          : h('p', { class: 'muted small-text' }, 'Nothing learned yet.')));
    }
    const area = h('textarea', { rows: 6, placeholder: 'Written by the weekly reflection; you can edit them.' }, cr.practice_notes || '');
    p.append(h('div', { class: 'section' }, field('Practice notes', area, 'For the Reader and the Explainer; they also go into Purrview\'s writing.'),
      h('div', { class: 'row' }, button('Save notes', { kind: 'small', onclick: async () => {
        await api.put('/api/v1/newspaper/crew/notes', { notes: area.value }); toast('Saved'); } }))));
  }

  async page_voice(p) {
    const c = this.conf;
    let st = {};
    try { st = await api.get('/api/v1/voice/status'); } catch {}
    p.append(h('h2', {}, 'Voice'),
      h('p', { class: 'muted' }, 'Hold F11 or press the microphone; the text is inserted, never sent.'),
      h('div', { class: 'section' },
        field('Transcription', select([['vosk', 'Offline (Vosk): audio stays on the engine'], ['cloud', 'Cloud: one of your accounts']], c.voice_backend, (v) => this.save({ voice_backend: v }))),
        field('Language', select([['en', 'English'], ['fr', 'Français'], ['de', 'Deutsch']], c.voice_language, (v) => this.save({ voice_language: v }))),
        toggle('Allow cloud audio', c.voice_cloud_consent, (v) => this.save({ voice_cloud_consent: v }), 'Recordings are sent to that account for transcription.'),
        h('p', { class: 'muted small-text' }, `Vosk: ${st.vosk ? 'installed' : 'not installed'} · language model ${st.model ? 'present' : 'missing'}.`)));
  }

  page_calendar(p) {
    const c = this.conf;
    const sec = (title, ...kids) => h('div', { class: 'section' }, h('h3', {}, title), ...kids);
    const m = c.meeting_reminder_minutes ?? 5;
    p.append(
      sec('Display',
        field('Week starts on', select([['0', 'Monday'], ['6', 'Sunday']], String(c.calendar_week_start), (v) => this.save({ calendar_week_start: Number(v) }))),
        field('Opens in', select([['day', 'Day'], ['week', 'Week'], ['month', 'Month'], ['schedule', 'Schedule']], c.calendar_default_view, (v) => this.save({ calendar_default_view: v })))),
      sec('Reminders',
        field('Default notification', select([['-1', 'None'], ['0', 'At the start'], ['5', '5 min before'], ['10', '10 min before'], ['30', '30 min before'],
          ['60', '1 h before'], ['1440', '1 day before'], ...([-1, 0, 5, 10, 30, 60, 1440].includes(c.calendar_default_reminder ?? 10) ? [] : [[String(c.calendar_default_reminder), `${c.calendar_default_reminder} min before`]])],
        String(c.calendar_default_reminder ?? 10), (v) => this.save({ calendar_default_reminder: Number(v) })), 'Added to new events; each event can change it.'),
        toggle('Desktop notifications', c.calendar_notifications !== false, (v) => this.save({ calendar_notifications: v }), 'Show reminders while Mona runs.')),
      sec('Meeting reminders',
        toggle('Remind me before meetings', c.meeting_reminders !== false, (v) => this.save({ meeting_reminders: v }), 'A small window with Join appears before each meeting.'),
        field('When', select([['0', 'At the start'], ['1', '1 min before'], ['5', '5 min before'], ['10', '10 min before'], ['15', '15 min before'],
          ['30', '30 min before'], ...([0, 1, 5, 10, 15, 30].includes(m) ? [] : [[String(m), `${m} min before`]])], String(m),
        (v) => this.save({ meeting_reminder_minutes: Number(v) })), 'Each event can set its own time.'),
        field('Custom (minutes before)', h('input', { type: 'number', min: 0, max: 1440, value: m,
          onchange: (e) => this.save({ meeting_reminder_minutes: Math.max(0, Number(e.target.value) || 0) }) })),
        toggle('Also without a link', !!c.meeting_reminder_all_events, (v) => this.save({ meeting_reminder_all_events: v }), 'Timed events without a video call get the reminder too.'),
        toggle('Play a sound', c.meeting_reminder_sound !== false, (v) => this.save({ meeting_reminder_sound: v }))),
      sec('Assistant',
        toggle('Assistant uses calendar', c.assistant_organizer !== false, (v) => this.save({ assistant_organizer: v }), 'It reads your calendar and to-do list; changing your own items needs approval.'),
        toggle('Assistant reminders', c.assistant_reminders !== false, (v) => this.save({ assistant_reminders: v }), 'The assistant may add reminders you can dismiss.'),
        toggle('Prep and follow-up tasks', c.assistant_event_tasks !== false, (v) => this.save({ assistant_event_tasks: v }), 'The assistant may add to-dos linked to an event.')));
  }

  page_todo(p) {
    const c = this.conf;
    p.append(h('div', { class: 'section' }, h('h3', {}, 'Tasks'),
      toggle('Show completed tasks', c.todo_show_completed !== false, (v) => this.save({ todo_show_completed: v }), 'Done tasks stay in their list, crossed out.'),
      toggle('Tasks on the calendar', c.todo_on_calendar !== false, (v) => this.save({ todo_on_calendar: v }), 'A task with a deadline appears in the calendar, linked both ways.')),
    h('p', { class: 'muted small-text' }, 'Quick add understands dates, #tags, !priority and @List.'));
  }

  async page_email(p) {
    const c = this.conf;
    // 0.11: accounts from any device (also on a server); several accounts; aliases reply from the right address
    let accounts = [];
    let presets = { presets: [], secure: true };
    try { accounts = (await api.get('/api/v1/mail/accounts')).accounts || []; } catch {}
    try { presets = await api.get('/api/v1/mail/presets'); } catch {}
    const box = h('div', {});
    const list = h('div', {}, accounts.length ? accounts.map((a) => h('div', { class: 'list-row' }, icon('mail'),
      h('div', { class: 'grow' }, a.label || a.address, h('small', {}, [a.address].concat(a.aliases || []).join(' · ') +
        (a.enabled === false ? ' · paused' : ''))),
      button('Edit', { kind: 'small', onclick: () => put(box, this.mailForm(presets, a)) }),
      button('Remove', { kind: 'danger small', onclick: async () => {
        if (!(await confirmDialog('Remove account', `Remove ${a.address}? Its password is deleted too; no mail is deleted on the server.`, 'Remove', 'danger solid'))) return;
        await api.del('/api/v1/mail/accounts/' + a.id); this.render(); } })))
      : h('p', { class: 'muted' }, 'No account yet.'));
    p.append(h('div', { class: 'section' }, h('h3', {}, 'Accounts'), list,
      h('div', { class: 'row' }, button('Add an account', { kind: 'primary', icon: 'plus', onclick: () => put(box, this.mailForm(presets, null)) })),
      box,
      presets.secure ? null : h('p', { class: 'warn-text small-text' }, 'No secure keyring here: passwords are kept for this session only.'),
      toggle('Check in background', c.mail_poll !== false, (v) => this.save({ mail_poll: v }), 'Look for new mail while an account is connected.')),
    h('div', { class: 'section' }, h('h3', {}, 'Assistant'),
      toggle('Assistant drafts mail', c.assistant_mail !== false, (v) => this.save({ assistant_mail: v }), 'Drafts wait in the outbox; nothing is sent without your click.'),
      toggle('Spot admin e-mails', c.admin_mail_detection !== false, (v) => this.save({ admin_mail_detection: v }), 'A form or deadline in an e-mail becomes a to-do with a form card.'),
      toggle('Wait for answers', c.mail_watches !== false, (v) => this.save({ mail_watches: v }), 'A chat waiting for an e-mail (a signed form, an offer) goes on by itself when it arrives.')));
  }

  mailForm(presets, acc) {
    const list = presets.presets || [];
    const pick = (key) => list.find((x) => x.key === key) || list.find((x) => x.key === 'custom') || { imap: {}, smtp: {} };
    let preset = pick(acc ? acc.preset || 'custom' : 'gmail');
    const input = (value, attrs = {}) => h('input', { value: value ?? '', ...attrs });
    const address = input(acc && acc.address, { type: 'email', placeholder: 'you@example.org', disabled: !!acc, autocomplete: 'email' });
    const name = input(acc && acc.display_name, { placeholder: 'Your name, as recipients see it' });
    const password = input('', { type: 'password', autocomplete: 'new-password', placeholder: acc ? 'unchanged' : 'app password' });
    const aliases = input(((acc && acc.aliases) || []).join(', '), { placeholder: 'other@example.org, alias@example.org' });
    const imapHost = input((acc ? acc.imap : preset.imap).host, { placeholder: 'imap.example.org' });
    const imapPort = input((acc ? acc.imap : preset.imap).port, { type: 'number', style: { width: '90px' } });
    const smtpHost = input((acc ? acc.smtp : preset.smtp).host, { placeholder: 'smtp.example.org' });
    const smtpPort = input((acc ? acc.smtp : preset.smtp).port, { type: 'number', style: { width: '90px' } });
    const security = (v) => select([['ssl', 'SSL'], ['starttls', 'STARTTLS'], ['none', 'None']], v || 'ssl', () => {});
    let imapSec = security((acc ? acc.imap : preset.imap).security);
    let smtpSec = security((acc ? acc.smtp : preset.smtp).security);
    const username = input(acc && acc.username, { placeholder: 'usually the e-mail address' });
    const hint = h('p', { class: 'muted small-text' }, preset.hint || '');
    const servers = h('div', { class: 'grid2' },
      field('IMAP server', h('div', { class: 'row' }, imapHost, imapPort, imapSec)),
      field('SMTP server', h('div', { class: 'row' }, smtpHost, smtpPort, smtpSec)),
      field('User name', username));
    const status = h('p', { class: 'muted small-text', role: 'status' });
    const providers = select(list.map((x) => [x.key, x.label]), preset.key || 'custom', (v) => {
      preset = pick(v);
      imapHost.value = preset.imap.host || ''; imapPort.value = preset.imap.port || 993;
      smtpHost.value = preset.smtp.host || ''; smtpPort.value = preset.smtp.port || 587;
      imapSec.value = preset.imap.security || 'ssl'; smtpSec.value = preset.smtp.security || 'starttls';
      hint.textContent = preset.hint || '';
    });
    const fields = () => ({ address: address.value.trim(), display_name: name.value.trim(), preset: providers.value,
      label: address.value.trim(), aliases: aliases.value, username: username.value.trim(),
      imap: { host: imapHost.value.trim(), port: Number(imapPort.value) || 993, security: imapSec.value },
      smtp: { host: smtpHost.value.trim(), port: Number(smtpPort.value) || 587, security: smtpSec.value } });
    const test = button('Test the connection', { icon: 'refresh', onclick: async () => {
      status.textContent = 'Connecting…';
      try {
        const r = await api.post('/api/v1/mail/accounts/test', { ...fields(), id: acc ? acc.id : '', password: password.value });
        status.textContent = r.ok ? `Connected: ${r.folders.length} folder(s).` : 'Could not connect: ' + r.error;
      } catch (e) { status.textContent = 'Could not connect: ' + e.message; }
    } });
    const save = button(acc ? 'Save' : 'Add the account', { kind: 'primary', onclick: async () => {
      try {
        if (acc) await api.patch('/api/v1/mail/accounts/' + acc.id, { ...fields(), password: password.value });
        else await api.post('/api/v1/mail/accounts', { ...fields(), password: password.value });
        password.value = '';
        toast(acc ? 'Saved' : 'Account added');
        this.render();
      } catch (e) { status.textContent = e.message; }
    } });
    return h('div', { class: 'section mail-form' }, h('h3', {}, acc ? 'Edit ' + acc.address : 'New account'),
      field('Provider', providers), hint,
      field('E-mail address', address), field('Your name', name),
      field('Password', password, 'For Gmail, iCloud, Yahoo and others: an app password, made in the account\'s security settings.'),
      field('Other addresses of this account', aliases, 'Replies go out from the address the e-mail was written to.'),
      servers, h('div', { class: 'row' }, test, save, button('Cancel', { onclick: () => this.render() })), status);
  }

  // before 0.7 one page held the calendar, the to-do list and e-mail
  page_organizer(p) { this.page_calendar(p); this.page_todo(p); this.page_email(p); }

  async page_usage(p) {
    const u = await api.get('/api/v1/usage');
    p.append(h('h2', {}, 'Usage'),
      h('p', { class: 'muted' }, 'Limits are shown only as reported by each provider (Claude Code rate-limit events, the Codex session log, API ' +
        'rate-limit headers). Without a report: “not reported yet”, with the reason and a Refresh button. Token counts are those observed in Mona.'),
      h('div', { class: 'section' }, u.usage.length ? u.usage.map((r) => h('div', { class: 'list-row' }, h('div', { class: 'grow' },
        `${r.account || r.group}`, h('small', {}, `5 h: ${r.tokens_5h.toLocaleString()} tokens (${r.turns_5h} replies) · 7 days: ${r.tokens_week.toLocaleString()} tokens` +
          (r.estimated ? ` · ${Math.round(r.estimated_share * 100)} % estimated` : '') + (r.cost_usd_week !== null ? ` · $${r.cost_usd_week}` : ''))),
        r.official_page ? h('a', { href: r.official_page, target: '_blank', rel: 'noopener noreferrer' }, 'Provider page') : null)) : h('p', { class: 'muted' }, 'No use recorded yet.')),
      field('Warn above this many tokens in 5 hours (per account; 0 = off)', h('input', { type: 'number', min: 0, step: 50000,
        value: this.conf.usage_warn_tokens_5h, onchange: (e) => this.save({ usage_warn_tokens_5h: Number(e.target.value) }) })));
  }

  async page_profile(p) {
    p.append(h('h2', {}, 'Profile'),
      h('p', { class: 'muted' }, 'Share your model choices, skills and project templates; secrets and paths are removed.'),
      h('div', { class: 'row' }, button('Export profile', { icon: 'export', onclick: async () => {
        const prof = await api.get('/api/v1/profile');
        const a = h('a', { href: URL.createObjectURL(new Blob([JSON.stringify(prof, null, 1)], { type: 'application/json' })), download: 'agent-hub-profile.json' });
        document.body.append(a); a.click(); a.remove();
      } }), button('Import a profile…', { icon: 'import', onclick: () => {
        const input = h('input', { type: 'file', accept: '.json', onchange: async () => {
          try {
            const r = await api.post('/api/v1/profile', JSON.parse(await input.files[0].text()));
            toast(`Applied: ${r.settings.length} settings, ${r.projects_added} projects. Skills listed: ${r.skills_to_install.length} (install them in Skills & tools).`);
          } catch (e) { toast(e.message, 'error'); }
        } });
        input.click();
      } })));
  }

  page_about(p) {
    const hello = this.state.hello || {};
    p.append(h('h2', {}, 'About'), h('div', { class: 'section' },
      h('p', {}, `Mona ${hello.version || ''} · API v${hello.api || 1} · host contract ${(hello.contract || []).join('.')}`),
      h('p', { class: 'muted' }, 'MIT licence. Your data stays in the data folder of the engine; secrets in the keyring.'),
      h('p', {}, h('a', { href: 'https://github.com/maxlpld/Mona', target: '_blank', rel: 'noopener noreferrer' }, 'Project page')),
      button('Keyboard shortcuts (F1)', { icon: 'keyboard', onclick: () => import('./keys.js').then((k) => k.shortcutsHelp()) }),
      this.state.device && this.state.device.kind !== 'local' ? button('Forget this device', { kind: 'danger', onclick: () => {
        api.setToken(''); location.reload();
      } }) : null));
  }
}

// "Test connection": each step of reaching a server, with what to fix.
export async function testConnection(url) {
  const rows = [];
  const add = (name, ok, text, fix = '') => rows.push({ name, ok, text, fix });
  let base = String(url || '').trim().replace(/\/$/, '');
  if (!/^https?:\/\//.test(base)) { add('Address', false, 'Give the full address, e.g. https://myserver.tail1234.ts.net'); return rows; }
  add('Address', base.startsWith('https://') || /127\.0\.0\.1|localhost/.test(base), base,
    base.startsWith('https://') ? '' : 'Use the HTTPS address of Tailscale Serve (needed for the iPhone, notifications and the microphone).');
  const c = new Client(base);
  try {
    const hello = await c.get('/api/v1/hello');
    add('Engine', true, `Mona ${hello.version}`);
  } catch (e) {
    add('Engine', false, e.message, 'Is this device on Tailscale? Is the server on, and "tailscale serve" set up? (Server guide, step 4.)');
    return rows;
  }
  if (base === location.origin) {
    try { const d = await api.get('/api/v1/diagnose'); d.checks.forEach((x) => add(x.name, x.ok, x.text, x.fix)); } catch {}
  } else add('Pairing', false, 'Not paired with this server yet', 'Connect, then type the code shown by "agent-hub pair" on the server.');
  return rows;
}
