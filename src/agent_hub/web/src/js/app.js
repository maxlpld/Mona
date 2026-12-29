// Agent Hub web interface: one page for the app window, SPM Studio's panel, browsers and the iPhone web app.
import { api, ApiError } from './api.js';
import { h, icon, button, clear, toast, notice, menu, promptDialog, confirmDialog, dialog, put, plain, statusMark, fitBars, setConfirmations } from './ui.js';
import { initBridge, bridge, call, applyHostTheme, hostTheme, readHostTheme, appSystemDark } from './bridge.js';
import { ChatView } from './chat.js';
import { CalendarView, meetingPopup } from './calendar.js';
import { TodoView } from './todo.js';
import { NotesView } from './notes.js';
import { CodeView } from './code.js';
import { LatexView } from './latex.js';
import { SlidesView } from './slides.js';
import { PosterView } from './poster.js';
import { PdfView } from './pdf.js';
import { CadView } from './cad.js';
import { AgentsView } from './agents.js';
import { WorkshopView, startSliceAgent } from './workshop.js';
import { BoardsView } from './boards.js';
import { resumeSave, keepWindowCurrent } from './save.js';
import { refreshApps } from './linked.js';
import { WORDMARK, MODULE_ICONS } from './mona.js';
import { applyTheme, applyCachedTheme, themeChoice, onHostThemeNeeded, useAppSystemDark } from './themes.js';
import { MailView } from './mail.js';
import { SettingsView } from './settings.js';
import { setupTravel } from './travel.js';
import { ProjectView, importProject, projectIcon, projectName, pictureIcon, PROJECT_ICONS, PROJECT_COLORS } from './project.js';
import { NewspaperView, startPrintAgent } from './newspaper.js';
import { LearnView } from './learn.js';
import { AstroView } from './astro.js';
import { runWizard } from './onboarding.js';
import { usageRings } from './usage.js';
import { shortcutsHelp } from './keys.js';
import { setImageEditorState } from './imageedit.js';

export const state = {
  projects: [], chats: [], runs: {}, backends: [], settings: {}, device: null, hello: null,
  view: 'chat', chatId: '', page: '', query: '', collapsed: {}, connected: false, unread: {}, badges: {}, agents: [],
};
// 0.24: the pages of each side of the switch at the top left (Chat · Code)
const CODE_VIEWS = ['code'];
let lastChatHash = '#/chat';
let beforeSettings = '#/chat';          // 0.27: where Settings goes back to
const views = {};
let reloadTimer = null;

// ---------------------------------------------------------------- boot
// 0.14: the app's window never scrolls (each page scrolls inside itself). A browser can still scroll it, for
// example to show a control that has focus; it then stayed shifted and the app looked blank until a restart. Put it
// back at once, except while a phone keyboard moves the page to show the text field being typed into.
function keepWindowInPlace() {
  const typing = () => {
    const a = document.activeElement;
    if (!a) return false;
    const textual = a.isContentEditable || a.tagName === 'TEXTAREA' ||
      (a.tagName === 'INPUT' && !['checkbox', 'radio', 'button', 'submit', 'file', 'range', 'color'].includes(a.type));
    return textual && window.matchMedia && window.matchMedia('(pointer: coarse)').matches;
  };
  const reset = () => {
    if ((window.scrollX || window.scrollY) && !typing()) window.scrollTo(0, 0);
    const root = document.scrollingElement;
    if (root && (root.scrollTop || root.scrollLeft) && !typing()) { root.scrollTop = 0; root.scrollLeft = 0; }
  };
  window.addEventListener('scroll', reset, { passive: true });
  document.addEventListener('focusout', () => setTimeout(reset, 0));
}

async function boot() {
  keepWindowInPlace();
  fitBars();                                               // 0.23.2: headers never draw buttons over each other
  const theme = safeGet('agent-hub-theme');
  if (theme) document.documentElement.dataset.theme = theme;
  await initBridge();
  const b = bridge();
  useAppSystemDark(appSystemDark);
  if (b) readHostTheme(await call('theme'));     // 0.14: does the app give colours (SPM Studio) or not (Mona's own app)?
  applyCachedTheme(hostTheme());         // 0.10: the theme chosen in Settings › Personalisation
  let hostToken = '';
  if (b) {
    hostToken = await call('token');
    if (hostToken) api.setToken(hostToken);
    if (hostTheme()) applyHostTheme(await call('theme'));
    onHostThemeNeeded(async () => applyHostTheme(await call('theme')));
    // the host's theme changed: followed unless Personalisation says to keep Mona's own theme inside the host;
    // in Mona's own app this is the system turning light or dark: "Mona (automatic)" follows it
    if (b.themeChanged) b.themeChanged.connect((json) => {
      readHostTheme(json);
      if (hostTheme()) { if (!state.settings || themeChoice(state.settings, true) === '') applyHostTheme(json); }
      else applyTheme(themeChoice(state.settings || {}, false), false);
    });
    // the host (an editor, the to-do list …) asks: a new chat with the text, sent when asked to
    if (b.askAssistant) b.askAssistant.connect((text, send) => newChat('', '', { text, send }));
    document.documentElement.classList.add('in-host');
  }
  const pairCode = (location.hash.match(/pair=([A-Za-z0-9-]+)/) || [])[1];
  if (pairCode) { history.replaceState(null, '', location.pathname); return pairScreen(pairCode); }
  // 0.10: pair once. A browser or a home-screen app that lost its storage gets the token back from this site's
  // sign-in cookie instead of asking for a new pairing code
  if (!api.token && !b) {
    try { const r = await api.get('/api/v1/session'); if (r.token) api.setToken(r.token); } catch {}
  }
  if (!api.token) return pairScreen('');
  try {
    state.hello = await api.get('/api/v1/hello');
    state.device = await api.get('/api/v1/me');
  } catch (err) {
    if (err.status === 401) { forgetSignIn(b); return pairScreen(''); }
    return offlineScreen(err);           // 0.24: only when this device never opened Mona before (nothing kept here)
  }
  state.offline = !!api.offline.down;
  if (!b) api.post('/api/v1/session').catch(() => {});          // keep the sign-in cookie fresh (about a year)
  // 0.9.2: a server pairing made in this window before is shared with every window on this computer (the app
  // and the SPM Studio panel), so the other one connects by itself
  if (b && b.rememberToken && !hostToken && state.device && state.device.kind !== 'local') call('rememberToken', api.token);
  finishAppUpdate(b);
  // 0.26.2: only what happens from now on. Without this every page that was opened got the last events once more: old
  // messages popped up again and a start screen was drawn over what had just been opened
  try { const s = await api.get('/api/v1/state'); if (s.epoch && !api.epoch) { api.seq = s.seq || 0; api.epoch = s.epoch; } } catch {}
  await loadAll();
  // 0.24: the app window's Save dialogs open in the default folder (Settings › General › Default folder)
  if (b && typeof b.setSaveFolder === 'function' && state.device && state.device.kind === 'local') {
    api.get('/api/v1/docs/settings').then((d) => call('setSaveFolder', d.documents_home || '')).catch(() => {});
  }
  applyTheme(themeChoice(state.settings, hostTheme()), hostTheme());
  if (!state.settings.first_run_done && state.device.kind === 'local' && !state.offline) {
    await runWizard(document.getElementById('root'), state);
    await loadAll();
  }
  layout();
  setupTravel(els.travel);                                 // 0.31.7: the desktop app's offline copy
  api.addEventListener('event', (e) => onEvent(e.detail));
  api.addEventListener('status', (e) => onStatus(e.detail));
  api.addEventListener('unauthorized', () => { forgetSignIn(b); pairScreen(''); });
  api.connect();
  startSliceAgent();                 // 0.26: the app window slices for a server (Workshop › Printers)
  startPrintAgent();                 // the app window prints Purrview when the engine asks (Settings › Purrview)
  window.addEventListener('hashchange', route);
  route();
  registerServiceWorker();
  if (b) call('ready');
  // 0.21.2: a file that waited for this window to restart is saved now; a window older than the server updates itself
  if (b) resumeSave().catch(() => {}).then(() => keepWindowCurrent(state.hello && state.hello.version)).catch(() => {});
}

// Mona (0.10): the sidebar uses the module icons of the brand board (in the text colour); the line icons elsewhere
const NAV_ICONS = { chat: 'chat', calendar: 'calendar', todo: 'tasks', notes: 'docs', mail: 'mail', newspaper: 'research',
  settings: 'settings', code: 'tools', latex: 'files', pdf: 'data', slides: 'projects', poster: 'experiments', agents: 'team', cad: 'tools' };
const NAV_LINE = { astro: 'saturn', learn: 'agent-teacher', latex: 'tex', pdf: 'file-pdf', slides: 'slides', poster: 'poster', agents: 'users', code: 'code', cad: 'printer3d', boards: 'board' };
function navIcon(name) {
  if (NAV_LINE[name]) return icon(NAV_LINE[name]);     // the line icons say best what these pages make
  const mona = MODULE_ICONS[NAV_ICONS[name]];
  return mona ? h('span', { class: 'icon mona-icon', 'aria-hidden': 'true', html: mona }) : icon(name);
}

// Mona (0.10): the wordmark — the logo, a thin rule and the name — in the current text colour
export function brandMark() {
  return h('span', { class: 'mona-wordmark', role: 'img', 'aria-label': 'Mona', html: WORDMARK });
}

function forgetSignIn(b) {
  api.setToken('');
  if (b && b.rememberToken) call('rememberToken', '');
  if (!b) api.del('/api/v1/session').catch(() => {});
}

function safeGet(k) { try { return localStorage.getItem(k) || ''; } catch { return ''; } }

export async function loadAll() {
  const seen = { ...(state.runSeq || {}) };
  const [projects, chats, settings, backends, st, agents] = await Promise.all([
    api.get('/api/v1/projects'), api.get('/api/v1/chats?archived=all'), api.get('/api/v1/settings'),
    api.get('/api/v1/backends'), api.get('/api/v1/state').catch(() => ({ runs: {} })),
    api.get('/api/v1/agents').catch(() => ({ agents: [] }))]);
  state.agents = agents.agents || [];
  state.projects = projects.projects;
  state.chats = chats.chats;
  state.settings = settings;
  setConfirmations(settings.show_confirmations);          // 0.27
  state.backends = backends.backends;
  // 0.11.1: a chat whose live events came in during these requests keeps the newer state they brought
  const runs = st.runs || {};
  for (const [chat, run] of Object.entries(state.runs || {})) {
    if (((state.runSeq || {})[chat] || 0) !== (seen[chat] || 0)) runs[chat] = run;
  }
  state.runs = runs;
  loadBadges();
}

// Calendar, To-do and Email badges: events left today, tasks due today or overdue, unread mail + waiting drafts.
async function loadBadges() {
  try { state.badges = await api.get('/api/v1/badges'); } catch { state.badges = {}; }
  if (els.nav) renderNav();
}

// ---------------------------------------------------------------- screens without the main layout
function pairScreen(code) {
  const root = clear(document.getElementById('root'));
  const codeInput = h('input', { type: 'text', value: code, placeholder: 'ABCD2345', autocomplete: 'one-time-code',
    'aria-label': 'Pairing code', style: { textTransform: 'uppercase', letterSpacing: '.1em' } });
  const nameInput = h('input', { type: 'text', value: guessDevice(), 'aria-label': 'Device name' });
  const status = h('p', { class: 'muted', role: 'status' });
  const go = async () => {
    status.textContent = 'Pairing…';
    try {
      const r = await api.post('/api/v1/pair', { code: codeInput.value, name: nameInput.value });
      api.setToken(r.token);
      if (bridge() && bridge().rememberToken) await call('rememberToken', r.token);   // for every window here
      if (!bridge()) await api.post('/api/v1/session').catch(() => {});             // and in this browser
      location.hash = '';
      location.reload();
    } catch (err) {
      status.textContent = err.message;
    }
  };
  root.append(h('div', { class: 'center-page' }, h('div', { class: 'panel' },
    h('div', { class: 'brand' }, brandMark()),
    h('h1', {}, 'Pair this device'),
    h('p', { class: 'muted' }, 'On the computer or server where Mona runs, open Settings › Devices › Pair a new ' +
      'device (or run "agent-hub pair"). Scan the QR code, or type the code shown there.'),
    h('label', { class: 'field' }, h('span', {}, 'Pairing code'), codeInput),
    h('label', { class: 'field' }, h('span', {}, 'Name of this device'), nameInput),
    h('div', { class: 'row' }, button('Pair', { kind: 'primary', icon: 'key', onclick: go })), status)));
  codeInput.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(); });
  if (code) go(); else codeInput.focus();
}

function guessDevice() {
  const ua = navigator.userAgent;
  if (/iPhone/.test(ua)) return 'iPhone';
  if (/iPad/.test(ua)) return 'iPad';
  if (/Android/.test(ua)) return 'Android phone';
  if (/Mac/.test(ua)) return 'Mac browser';
  if (/Windows/.test(ua)) return 'Windows browser';
  return 'Browser';
}

function offlineScreen(err) {
  const root = clear(document.getElementById('root'));
  root.append(h('div', { class: 'center-page' }, h('div', { class: 'panel' },
    h('div', { class: 'brand' }, icon('wifi-off'), 'Mona'),
    h('h1', {}, 'The engine cannot be reached'),
    h('p', { class: 'muted' }, err.message + ' If it runs on a server, check that this device is connected to ' +
      'Tailscale and that the server is on.'),
    button('Try again', { kind: 'primary', icon: 'refresh', onclick: () => location.reload() }))));
}

// ---------------------------------------------------------------- main layout
// 0.24: a calmer sidebar. At the top the switch Chat · Code (like Claude); under Chat: New chat, search, Agents, the
// pages grouped as Organise and Create (each group folds), then your chats by project. Under Code: your folders.
let els = {};
const FOLD = 'mona-nav-folded';
function folded() { try { return JSON.parse(localStorage.getItem(FOLD) || '{}') || {}; } catch { return {}; } }
function setFolded(v) { try { localStorage.setItem(FOLD, JSON.stringify(v)); } catch {} }

function layout() {
  const root = clear(document.getElementById('root'));
  els.search = h('input', { type: 'search', placeholder: 'Search chats', 'aria-label': 'Search chats',
    oninput: (e) => { state.query = e.target.value.toLowerCase(); renderChatList(); } });
  els.chatList = h('nav', { class: 'chat-list', 'aria-label': 'Chats' });
  els.codeList = h('nav', { class: 'chat-list code-list', 'aria-label': 'Code folders' });
  els.nav = h('div', { class: 'nav' });
  els.rings = h('div', { class: 'rings', 'aria-label': 'Usage' });
  els.conn = h('div', { class: 'conn', role: 'status' });
  els.travel = h('button', { type: 'button', class: 'travel', hidden: true, 'aria-label': 'Offline copy' });   // 0.31.7
  els.sync = h('div', { class: 'sync-bar', role: 'status', hidden: true });
  els.banner = h('div');
  els.modeSwitch = h('div', { class: 'mode-switch', role: 'tablist', 'aria-label': 'Chat or Code' },
    h('button', { type: 'button', role: 'tab', 'data-mode': 'chat', onclick: () => switchMode('chat') }, icon('chat'), h('span', {}, 'Chat')),
    h('button', { type: 'button', role: 'tab', 'data-mode': 'code', onclick: () => switchMode('code') }, icon('code'), h('span', {}, 'Code')));
  els.newBtn = h('button', { type: 'button', class: 'side-new', onclick: () => (inCode() ? views.code.goHome() : newChat()) });
  els.sidebar = h('aside', { class: 'sidebar' },
    h('div', { class: 'side-top drag-region' },
      h('div', { class: 'brand' }, brandMark()),
      button('Hide sidebar (Ctrl+B)', { icon: 'sidebar', iconOnly: true, kind: 'ghost hide-phone', onclick: toggleSidebar })),
    els.modeSwitch,
    h('div', { class: 'side-actions' }, els.newBtn),
    h('div', { class: 'side-search' }, els.search),
    h('div', { class: 'side-scroll' }, els.nav,
    els.listHead = h('div', { class: 'side-section' }, 'Projects',
      button('Import a project (.zip or .tar, up to 5 GB)', { icon: 'import', iconOnly: true, kind: 'ghost small', onclick: pickProjectZip }),
      button('New project', { icon: 'plus', iconOnly: true, kind: 'ghost small', onclick: newProject })),
    els.chatList, els.codeList), h('div', { class: 'side-bottom' }, els.sync, els.rings, els.travel, els.conn));
  els.view = h('section', { class: 'view', id: 'view' });
  els.main = h('main', { class: 'main' }, els.banner, els.view);
  els.app = h('div', { id: 'app', class: state.settings.sidebar === false ? 'no-sidebar' : '' }, els.sidebar, els.main);
  els.app.addEventListener('click', (e) => {
    if (els.app.classList.contains('drawer') && !els.sidebar.contains(e.target) && !e.target.closest('.menu-toggle')) {
      els.app.classList.remove('drawer');
    }
  });
  root.append(els.app);
  wireWindow(els.app);
  renderNav();
  renderChatList();
  renderRings();
  onStatus({ connected: api.connected });
  api.offline.addEventListener('change', (e) => renderSync(e.detail));
  api.offline.addEventListener('synced', (e) => { if (e.detail.count) notice(`Synced ${e.detail.count} change${e.detail.count > 1 ? 's' : ''} made offline`, { iconName: 'check', seconds: 4 }); scheduleReload(300); });
  api.offline.addEventListener('notice', (e) => toast(e.detail));
  api.offline.addEventListener('conflict', () => renderSync(api.offline.status()));
  renderSync(api.offline.status());
  setImageEditorState(state);                                       // 0.32: the picture editor's chat beside it
  views.chat = new ChatView(state, { openChat, newChat, refreshList: renderChatList, menuButton, desk: true, modeSwitch: true, openInCode });
  views.calendar = new CalendarView(state, { menuButton });
  views.todo = new TodoView(state, { menuButton });
  views.notes = new NotesView(state, { menuButton, newChat: (text) => newChat('', '', { text, send: false }) });
  views.mail = new MailView(state, { menuButton });
  // 0.24: LaTeX has its own page again (with its own start screen); Code lists folders only
  views.code = new CodeView(state, { menuButton, latex: () => views.latex, changed: renderCodeList });   // 0.13
  views.latex = new LatexView(state, { menuButton });                // 0.18: moved from SPM Studio
  views.slides = new SlidesView(state, { menuButton });
  views.poster = new PosterView(state, { menuButton });     // 0.21: abstracts and posters, one project per conference
  views.pdf = new PdfView(state, { menuButton, newChat: (text) => newChat('', '', { text, send: false }) });           // 0.24: PDFs without making a note first
  const ask = (text) => newChat('', '', { text, send: false });
  views.cad = new CadView(state, { menuButton, deskChat, newChat: ask });                   // 0.25: parts, built on every device and by Mona
  views.workshop = new WorkshopView(state, { menuButton, deskChat });       // 0.26: printers and print files, beside the models
  views.boards = new BoardsView(state, { menuButton, deskChat });           // 0.26
  views.agents = new AgentsView(state, { menuButton, reload: async () => { const r = await api.get('/api/v1/agents').catch(() => null); if (r) state.agents = r.agents; } });
  refreshApps();
  views.project = new ProjectView(state, { menuButton, newChat, openChat, chatMenu, editProject, projectMenu, shortAgo,
    openInCode, refreshList: renderChatList, openLinked });
  views.paper = new NewspaperView(state, { menuButton, refreshBadges: loadBadges });
  views.learn = new LearnView(state, { menuButton, refreshList: renderChatList });     // 0.28: Purrsuit
  views.astro = new AstroView(state, { menuButton, deskChat, newChat: (text) => newChat('', '', { text, send: false }) });   // 0.29: Astrophoto
  views.settings = new SettingsView(state, { menuButton, reload: async () => { await loadAll(); renderNav(); renderChatList(); },
    close: () => { location.hash = beforeSettings && !beforeSettings.startsWith('#/settings') ? beforeSettings : '#/chat'; } });
  document.addEventListener('keydown', globalKeys);
  renderBanner();
  setTimeout(checkUpdates, 3000);
}

function inCode() { return CODE_VIEWS.includes(state.view); }

// 0.27: Chat · Code inside a project: the Code page opens the chat's folder with the same chat beside the editor
function openInCode(folder, chatId) {
  if (!views.code) return;
  views.code.pending = { folder, chat: chatId };
  if (state.view === 'code') { const p = views.code.pending; views.code.pending = null; views.code.openWith(p.folder, p.chat); }
  else location.hash = '#/code';
}
window.addEventListener('mona-open-folder', (e) => openInCode(e.detail, ''));

// 0.31.4: open what is linked to a project on its own page
function openLinked(kind, path) {
  const name = String(path).split('/').filter(Boolean).pop() || '';
  if (kind === 'latex' && views.latex) views.latex.openFromCode(path);
  else if (kind === 'slides' && views.slides) { views.slides.path = path; location.hash = '#/slides'; }
  else if (kind === 'poster') location.hash = '#/poster/' + encodeURIComponent(name);
  else if (kind === 'cad') location.hash = '#/cad/' + encodeURIComponent(name);
  else openInCode(path, '');
}

// Chat · Code: Code opens the Code page (your folders); Chat goes back to where you were
function switchMode(mode) {
  if (mode === (inCode() ? 'code' : 'chat')) { if (mode === 'code' && views.code) { views.code.forceHome = true; views.code.goHome(); } return; }
  if (mode === 'code') location.hash = '#/code';
  else location.hash = lastChatHash || '#/chat';
  api.put('/api/v1/settings', { app_mode: mode }).catch(() => {});
}

// ---------------------------------------------------------------- the window's own buttons (Linux app, 0.24)
// The desktop app has no system title bar: minimise, maximise and close are drawn in the top right of every page,
// an empty part of a top bar moves the window, a double-click maximises it.
function windowButtons() {
  const b = bridge();
  const act = (what) => () => { try { b.windowAction(what); } catch {} };
  return h('div', { class: 'win-buttons', role: 'group', 'aria-label': 'Window' },
    button('Minimise', { icon: 'win-min', iconOnly: true, kind: 'ghost win-btn', onclick: act('minimize') }),
    button('Maximise', { icon: 'win-max', iconOnly: true, kind: 'ghost win-btn win-max', onclick: act('maximize') }),
    button('Close', { icon: 'close', iconOnly: true, kind: 'ghost win-btn win-close', onclick: act('close') }));
}

async function wireWindow(app) {
  const b = bridge();
  if (!b || typeof b.windowFrameless !== 'function') return;
  let on = false;
  try { on = !!(await call('windowFrameless')); } catch {}
  if (!on) return;
  state.frameless = true;
  app.classList.add('frameless');
  document.documentElement.classList.add('frameless');
  placeSettingsButton();
  const frameColor = () => { try { b.setFrameColor(getComputedStyle(document.body).backgroundColor || '#fff'); } catch {} };
  frameColor();
  new MutationObserver(frameColor).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'style', 'class'] });
  const draggable = (t) => {
    if (!t || !t.closest) return false;
    if (t.closest('button, a, input, select, textarea, [contenteditable="true"], .menu, .popover, [role="tab"], .model-pill, .chip, .titles h1')) return false;
    return !!t.closest('.topbar, .cal-bar, .drag-region');
  };
  app.addEventListener('mousedown', (e) => {
    if (e.button !== 0 || e.detail > 1 || !draggable(e.target)) return;
    try { b.windowAction('move'); } catch {}
  });
  app.addEventListener('dblclick', (e) => { if (draggable(e.target)) { try { b.windowAction('maximize'); } catch {} } });
  if (b.windowStateChanged) b.windowStateChanged.connect((st) => {
    document.documentElement.classList.toggle('win-maximized', st === 'maximized' || st === 'fullscreen');
    document.querySelectorAll('.win-max').forEach((x) => { x.replaceChildren(icon(st === 'normal' ? 'win-max' : 'win-restore')); x.title = st === 'normal' ? 'Maximise' : 'Restore'; });
  });
}

// ---------------------------------------------------------------- working offline (0.24)
function renderSync(st) {
  if (!els.sync) return;
  const { offline, pending, syncing, done, total, conflicts } = st || {};
  state.offline = !!offline;
  document.documentElement.classList.toggle('is-offline', !!offline);
  if (!offline && !pending && !syncing && !conflicts) { els.sync.hidden = true; return; }
  els.sync.hidden = false;
  const pct = syncing && total ? Math.round(100 * done / total) : 0;
  put(els.sync,
    h('div', { class: 'sync-line' }, icon(offline ? 'wifi-off' : syncing ? 'refresh' : conflicts ? 'warning' : 'upload', syncing ? 'spin' : ''),
      h('span', {}, offline ? (pending ? `Offline · ${pending} change${pending > 1 ? 's' : ''} kept here` : 'Offline · you can keep working')
        : syncing ? `Syncing ${Math.min(done + 1, total)} of ${total}…` : conflicts ? `${conflicts} file${conflicts > 1 ? 's' : ''} changed on both sides` : `${pending} change${pending > 1 ? 's' : ''} to sync`),
      conflicts && !syncing ? button('Choose', { kind: 'small', onclick: chooseConflicts }) : null),
    syncing ? h('div', { class: 'sync-progress' }, h('div', { style: { width: pct + '%' } })) : null);
}

async function chooseConflicts() {
  const off = api.offline;
  for (let i = off.conflicts.length - 1; i >= 0; i -= 1) {
    const c = off.conflicts[i];
    const r = await dialog('Changed on both sides', h('p', {}, `“${c.label || c.body.path || c.body.file || 'A file'}” was changed on another device while you worked offline. Which version do you keep?`),
      [{ label: 'Later' }, { label: 'The other version', value: () => 'theirs' }, { label: 'Mine', kind: 'primary', value: () => 'mine' }]);
    if (r === 'mine') await off.keepMine(i).catch((e) => toast(e.message, 'error'));
    else if (r === 'theirs') await off.keepTheirs(i);
    else break;
  }
  scheduleReload(200);
}

export function menuButton() {
  return button('Menu', { icon: 'menu', iconOnly: true, kind: 'ghost only-phone menu-toggle', onclick: (e) => {
    e.stopPropagation();
    // 0.9.1: on a wide window this button only shows while the sidebar is hidden, and brings it back
    if (els.app.classList.contains('no-sidebar')) {          // the side panel was closed: this button brings it back
      toggleSidebar();
      if (!window.matchMedia('(max-width: 760px), (max-height: 500px) and (orientation: landscape) and (max-width: 1000px), (min-width: 761px) and (max-width: 1024px) and (pointer: coarse) and (orientation: portrait)').matches) return;
    }
    els.app.classList.add('drawer');
    const first = els.sidebar.querySelector('.nav-item');
    if (first) first.focus();
  } });
}

function toggleSidebar() {
  els.app.classList.toggle('no-sidebar');
  api.put('/api/v1/settings', { sidebar: !els.app.classList.contains('no-sidebar') }).catch(() => {});
}

function renderNav() {
  const counts = state.badges || {};
  const tips = { calendar: 'event(s) left today', todo: 'task(s) due today or overdue', mail: 'unread message(s) and draft(s) waiting' };
  const code = inCode();
  els.app.classList.toggle('mode-code', code);
  els.modeSwitch.querySelectorAll('button').forEach((x) => { const on = x.dataset.mode === (code ? 'code' : 'chat'); x.classList.toggle('on', on); x.setAttribute('aria-selected', String(on)); });
  put(els.newBtn, icon(code ? 'folder-open' : 'chat-new'), h('span', {}, code ? 'Open a folder' : 'New chat'), h('kbd', {}, code ? '' : 'Ctrl N'));
  els.newBtn.title = code ? 'Your folders of code' : 'New chat (Ctrl+N)';
  els.listHead.hidden = code;
  els.chatList.hidden = code;
  els.codeList.hidden = !code;
  els.search.parentElement.hidden = code;
  if (code) { put(els.nav); renderCodeList(); return; }
  const here = (view) => state.view === view || (view === 'cad' && state.view === 'workshop');      // 0.26: the Workshop: models, printers, print files
  const item = (view, label, key, count) => h('button', { class: 'nav-item' + (here(view) ? ' active' : ''),
    type: 'button', 'data-view': view, title: label + (key ? ` (${key})` : ''), onclick: () => {
      if (here(view) && views[view] && views[view].goHome) { views[view].goHome(); return; }      // again: its start screen
      location.hash = '#/' + view;
    } },
  navIcon(view === 'paper' ? 'newspaper' : view), h('span', {}, label),
  view === 'paper' && counts.paper ? h('span', { class: 'dot unread-dot', 'aria-label': 'New edition' })
    : count ? h('span', { class: 'badge', title: `${count} ${tips[view] || ''}` }, count > 99 ? '99+' : count) : null);
  const fold = folded();
  const group = (key, title, items) => {
    const open = !fold[key] || items.some((x) => x.classList.contains('active'));
    const head = h('button', { type: 'button', class: 'nav-group-head', 'aria-expanded': String(open), onclick: () => { const f = folded(); f[key] = open; setFolded(f); renderNav(); } },
      h('span', {}, title), icon(open ? 'chevron-down' : 'chevron-right'));
    return h('div', { class: 'nav-group' + (open ? '' : ' folded') }, head, open ? h('div', { class: 'nav-group-items' }, items) : null);
  };
  put(els.nav,
    group('organise', 'Organise', [item('calendar', 'Calendar', 'Ctrl+2', counts.calendar || 0), item('todo', 'To-do', 'Ctrl+3', counts.todo || 0),
      item('notes', 'Notes', 'Ctrl+6'), item('boards', 'Boards', ''), item('mail', 'Email', 'Ctrl+4', counts.mail || 0), item('paper', 'Purrview', 'Ctrl+5'), item('learn', 'Purrsuit', '')]),
    group('create', 'Create', [item('cad', 'Workshop', ''), item('astro', 'Astrophoto', ''), item('latex', 'LaTeX', ''), item('pdf', 'PDF', ''), item('slides', 'Presentations', 'Ctrl+8'), item('poster', 'Posters', 'Ctrl+9'), item('agents', 'Agents', '')]));
}

// Code mode: your folders, newest first (the Code page's own list, in the sidebar)
async function renderCodeList() {
  if (!els.codeList || !inCode()) return;
  let ov = views.code && views.code.overview;
  if (!ov) { try { ov = await api.get('/api/v1/code'); if (views.code) views.code.overview = ov; } catch { ov = { folders: [], projects: [] }; } }
  const current = views.code && views.code.folder;
  const rows = (ov.folders || []).map((f) => h('button', { type: 'button', class: 'chat-item' + (current === f.path ? ' active' : ''), title: f.path,
    onclick: () => { if (state.view !== 'code') location.hash = '#/code'; views.code.openFolder(f.path); } },
  icon('folder'), h('span', { class: 'title' }, f.name || f.path.split(/[\\/]/).filter(Boolean).pop())));
  // 0.27: your projects stay in the sidebar in Code too (those with a folder open it in the editor)
  const projects = state.projects.filter((p) => !p.archived && p.folder).map((p) => h('button', { type: 'button',
    class: 'chat-item project-item' + (current === p.folder ? ' active' : ''), title: p.folder, onclick: () => openInCode(p.folder, '') },
  icon('folder-closed'), h('span', { class: 'title' }, p.name)));
  put(els.codeList, projects.length ? h('div', { class: 'side-section' }, 'Projects') : null, projects,
    h('div', { class: 'side-section' }, 'Folders'),
    rows.length ? rows : h('p', { class: 'muted small-text side-empty' }, 'Open a folder to start.'));
}

// 0.27: like Claude — your projects first (each opens its own page: a message box, its chats and its files), then
// your chats, newest first, with the project they belong to in small letters.
const SHOWN_CHATS = 60;
export function renderChatList() {
  if (!els.chatList) return;
  const scroller = els.chatList.closest('.side-scroll');
  const keepTop = scroller ? scroller.scrollTop : 0;              // redrawing the list never jumps to the top
  const q = state.query;
  const chats = state.chats.filter((c) => !c.archived && (!q || (c.title || '').toLowerCase().includes(q)));
  const count = {};
  for (const c of state.chats) if (!c.archived && c.project) count[c.project] = (count[c.project] || 0) + 1;
  const list = clear(els.chatList);
  const projects = state.projects.filter((p) => !p.archived && (!q || p.name.toLowerCase().includes(q)));
  for (const p of projects) {
    const here = state.view === 'project' && state.page === p.id;
    const row = h('button', { class: 'chat-item project-item' + (here ? ' active' : ''), type: 'button', title: p.folder ? `${p.name} — ${p.folder}` : p.name,
      'data-project': p.id, onclick: () => { location.hash = '#/project/' + p.id; },
      oncontextmenu: (e) => { e.preventDefault(); projectMenu(row, p); } },
    projectIcon(p, here), projectName(p, 'span', { class: 'title' }), h('span', { class: 'chat-when' }, count[p.id] || ''));   // 0.31.4: its icon and colours
    list.append(row);
  }
  if (!projects.length && !q) list.append(h('button', { type: 'button', class: 'chat-item side-empty-action', onclick: newProject }, icon('plus'), h('span', { class: 'title' }, 'New project')));
  // 0.27.2 (asked for): a project's chats are on its page only; here the chats that belong to no project
  const loose = q ? chats : chats.filter((c) => c.mode !== 'learn' && (!c.project || !state.projects.some((p) => p.id === c.project && !p.archived)));   // a search finds all · 0.28: lessons are on Purrsuit's page
  const pinned = loose.filter((c) => c.pinned);
  const rest = loose.filter((c) => !c.pinned);
  list.append(h('div', { class: 'side-section chats-head' }, 'Chats'));
  if (pinned.length) list.append(...pinned.map(chatItem));
  const more = state.moreChats ? rest : rest.slice(0, SHOWN_CHATS);
  list.append(...more.map(chatItem));
  if (rest.length > more.length) list.append(h('button', { type: 'button', class: 'chat-item more-chats', onclick: () => { state.moreChats = true; renderChatList(); } },
    h('span', { class: 'title muted' }, `Show ${rest.length - more.length} more`)));
  if (!loose.length) list.append(h('p', { class: 'muted small-text side-empty' }, q ? 'No chat matches.' : 'No chat outside the projects.'));
  if (scroller) scroller.scrollTop = keepTop;
}

function chatItem(c, i, all, { inProject = false } = {}) {
  const project = !inProject && c.project ? state.projects.find((p) => p.id === c.project) : null;
  const run = state.runs[c.id];
  const st = (run && run.state) || c.state || 'idle';
  const el = h('button', { class: 'chat-item' + (state.chatId === c.id && state.view === 'chat' ? ' active' : ''),
    type: 'button', 'data-chat': c.id, title: c.title,
    onclick: () => openChat(c.id), oncontextmenu: (e) => { e.preventDefault(); chatMenu(el, c); } },
    statusMark(st, !!state.unread[c.id]), c.mode === 'brainstorm' ? icon('brainstorm') : null,
    h('span', { class: 'title' }, c.title || 'New chat', project ? projectName(project, 'small', { class: 'chat-project' }) : null),
    h('span', { class: 'chat-when' }, shortAgo(c.updated || c.created)));
  return el;
}

// 0.26: how long ago, short enough for the list
export function shortAgo(ts) {
  if (!ts) return '';
  const s = Math.max(0, Date.now() / 1000 - (typeof ts === 'number' ? ts : Date.parse(ts) / 1000));
  if (!Number.isFinite(s)) return '';
  return s < 60 ? 'now' : s < 3600 ? `${Math.floor(s / 60)}m` : s < 86400 ? `${Math.floor(s / 3600)}h` : s < 604800 ? `${Math.floor(s / 86400)}d` : s < 31536000 ? `${Math.floor(s / 604800)}w` : `${Math.floor(s / 31536000)}y`;
}

export function chatMenu(anchor, c) {
  menu(anchor, [
    { label: 'Rename', icon: 'rename', onclick: async () => {
      const t = await promptDialog('Rename chat', 'Title', c.title || '');
      if (t !== null) await api.patch(`/api/v1/chats/${c.id}`, { title: t });
    } },
    { label: c.pinned ? 'Unpin' : 'Pin', icon: 'pin', onclick: () => api.patch(`/api/v1/chats/${c.id}`, { pinned: !c.pinned }) },
    { label: 'Move to project…', icon: 'folder', onclick: () => moveDialog(c) },
    { label: 'Archive', icon: 'archive', onclick: () => api.patch(`/api/v1/chats/${c.id}`, { archived: true }) },
    '-',
    { label: 'Delete', icon: 'trash', danger: true, onclick: async () => {
      if (await confirmDialog('Delete chat', `Delete “${c.title}”? This cannot be undone.`, 'Delete', 'danger solid')) {
        await api.del(`/api/v1/chats/${c.id}`).catch((e) => toast(e.message, 'error'));
        if (state.chatId === c.id) location.hash = '#/chat';
      }
    } },
  ]);
}

async function moveDialog(c) {
  const sel = h('select', {}, [{ id: '', name: 'General' }, ...state.projects].map((p) =>
    h('option', { value: p.id, selected: p.id === (c.project || '') }, p.name)));
  const r = await dialog('Move chat', h('label', { class: 'field' }, h('span', {}, 'Project'), sel),
    [{ label: 'Cancel' }, { label: 'Move', kind: 'primary', value: () => sel.value }]);
  if (r !== null && r !== 'Cancel') await api.patch(`/api/v1/chats/${c.id}`, { project: r });
}

export function projectMenu(anchor, p) {
  if (!p.id) return;
  menu(anchor, [
    { label: 'New chat here', icon: 'chat-new', onclick: () => newChat(p.id) },
    { label: 'New brainstorming here', icon: 'brainstorm', onclick: () => newChat(p.id, 'brainstorm') },
    { label: 'Open the project', icon: 'folder-open', onclick: () => { location.hash = '#/project/' + p.id; } },
    { label: 'Edit project…', icon: 'edit', onclick: () => editProject(p) },
    '-',
    { label: 'Delete project', icon: 'trash', danger: true, onclick: async () => {
      if (await confirmDialog('Delete project', `Delete “${p.name}”? Its chats move to General.`, 'Delete', 'danger solid')) {
        await api.del(`/api/v1/projects/${p.id}`);
      }
    } },
  ]);
}

function pickProjectZip() {
  const input = h('input', { type: 'file', accept: '.zip,.tar,.tgz,.gz,.xz,.bz2', class: 'sr-only', onchange: async (e) => {   // 0.31.4: .tar too
    const file = e.target.files[0];
    input.remove();
    if (!file) return;
    try {
      const r = await importProject(file);
      toast(`Imported “${r.project.name}” (${r.files} file(s))` + (r.missing.length ? ` — fill in your values: ${r.missing.join(', ')}` : ''));
      await loadAll();
      renderChatList();
      location.hash = '#/project/' + r.project.id;
    } catch (err) { toast(err.message, 'error'); }
  } });
  document.body.append(input);
  input.click();
}

// 0.27: a project gets its folder when it is made (a git repository: one worktree per chat)
export async function newProject() {
  const name = h('input', { type: 'text', placeholder: 'e.g. Mona', 'aria-label': 'Name' });
  const folder = h('input', { type: 'text', placeholder: 'Optional: a folder on the engine computer, e.g. /home/agenthub/github/Mona', 'aria-label': 'Folder' });
  const instr = h('textarea', { rows: 4, placeholder: 'Optional: how Mona works in this project (you can change it later)', 'aria-label': 'Instructions' });
  const pick = button('Choose…', { icon: 'folder-open', kind: 'small', onclick: async () => {
    const { chooseFolder } = await import('./home.js');
    const f = await chooseFolder('Folder of the project', folder.value.trim());
    if (f) { folder.value = f; if (!name.value.trim()) name.value = f.split(/[\\/]/).filter(Boolean).pop() || ''; }
  } });
  setTimeout(() => name.focus(), 50);
  const r = await dialog('New project', h('div', {}, h('label', { class: 'field' }, h('span', {}, 'Name'), name),
    h('label', { class: 'field' }, h('span', {}, 'Folder'), h('div', { class: 'row folder-row' }, folder, pick)),
    h('label', { class: 'field' }, h('span', {}, 'Instructions for every chat'), instr)),
  [{ label: 'Cancel' }, { label: 'Create', kind: 'primary', value: () => 'ok' }]);
  if (r !== 'ok' || !name.value.trim()) return;
  try {
    const p = await api.post('/api/v1/projects', { name: name.value.trim(), folder: folder.value.trim(), instructions: instr.value });
    state.projects.push(p);
    renderChatList();
    location.hash = '#/project/' + p.id;
  } catch (e) { toast(e.message, 'error'); }
}

export async function editProject(p) {
  const name = h('input', { type: 'text', value: p.name });
  const folder = h('input', { type: 'text', value: p.folder || '', placeholder: 'A folder on the engine computer (a git repository gets one worktree per chat)' });
  const instr = h('textarea', { rows: 6 }, p.instructions || '');
  const pick = button('Choose…', { icon: 'folder-open', kind: 'small', onclick: async () => {
    const { chooseFolder } = await import('./home.js');
    const f = await chooseFolder('Folder of the project', folder.value.trim());
    if (f) folder.value = f;
  } });
  // 0.31.4: the colour of its icon and of its name, and its icon (one of Mona's, or a picture imported)
  const look = { color: p.color || '', text_color: p.text_color || '', icon: p.icon || '' };
  const preview = h('div', { class: 'project-look-preview' });
  const showPreview = () => put(preview, projectIcon({ ...p, ...look, name: name.value }), projectName({ ...look, name: name.value || 'Project' }));
  name.addEventListener('input', showPreview);
  const swatches = (key, label) => {
    const custom = h('input', { type: 'color', 'aria-label': label + ': another colour', value: look[key] || '#888888',
      oninput: (e) => { look[key] = e.target.value; mark(); showPreview(); } });
    const row = h('div', { class: 'swatches', role: 'group', 'aria-label': label });
    const mark = () => row.querySelectorAll('.swatch').forEach((b) => b.classList.toggle('on', (b.dataset.c || '') === look[key]));
    row.append(h('button', { type: 'button', class: 'swatch swatch-none', 'data-c': '', title: 'Default', 'aria-label': 'Default colour',
      onclick: () => { look[key] = ''; mark(); showPreview(); } }),
    ...PROJECT_COLORS.map((c) => h('button', { type: 'button', class: 'swatch', 'data-c': c, title: c, 'aria-label': c, style: { background: c },
      onclick: () => { look[key] = c; custom.value = c; mark(); showPreview(); } })), custom);
    mark();
    return h('div', { class: 'field' }, h('span', {}, label), row);
  };
  const iconGrid = h('div', { class: 'icon-choices', role: 'group', 'aria-label': 'Icon' });
  const markIcon = () => iconGrid.querySelectorAll('.icon-choice').forEach((b) => b.classList.toggle('on', (b.dataset.i || '') === (look.icon.startsWith('data:') ? 'data' : look.icon)));
  const fileIn = h('input', { type: 'file', accept: 'image/*', class: 'sr-only', onchange: async () => {
    const f = fileIn.files[0];
    if (!f) return;
    try { look.icon = await pictureIcon(f); markIcon(); showPreview(); } catch (e) { toast(e.message, 'error'); }
    fileIn.value = '';
  } });
  iconGrid.append(...PROJECT_ICONS.map((n) => h('button', { type: 'button', class: 'icon-choice', 'data-i': n === 'folder-closed' ? '' : n, title: n, 'aria-label': n,
    onclick: () => { look.icon = n === 'folder-closed' ? '' : n; markIcon(); showPreview(); } }, icon(n))),
  h('button', { type: 'button', class: 'icon-choice icon-import', 'data-i': 'data', title: 'Import a picture', 'aria-label': 'Import a picture',
    onclick: () => fileIn.click() }, icon('upload')), fileIn);
  markIcon();
  showPreview();
  const r = await dialog('Edit project', h('div', {}, h('label', { class: 'field' }, h('span', {}, 'Name'), name),
    h('div', { class: 'field' }, h('span', {}, 'Look'), preview),
    h('div', { class: 'field' }, h('span', {}, 'Icon'), iconGrid),
    swatches('color', 'Icon colour'), swatches('text_color', 'Name colour'),
    h('label', { class: 'field' }, h('span', {}, 'Folder'), h('div', { class: 'row folder-row' }, folder, pick)),
    h('label', { class: 'field' }, h('span', {}, 'Instructions for every chat'), instr)),
  [{ label: 'Cancel' }, { label: 'Save', kind: 'primary', value: () => 'save' }]);
  if (r === 'save') {
    try {
      const saved = await api.patch(`/api/v1/projects/${p.id}`, { name: name.value, folder: folder.value, instructions: instr.value, ...look });
      Object.assign(p, saved);
      const mine = state.projects.find((x) => x.id === p.id);
      if (mine && mine !== p) Object.assign(mine, saved);
      renderChatList();
      if (state.view === 'project' && state.page === p.id) route();
    } catch (e) { toast(e.message, 'error'); }
  }
}

export async function newChat(project = '', mode = '', ask = null) {
  const chat = await api.post('/api/v1/chats', { project, mode, backend: state.settings.default_backend || 'auto' });
  state.chats.unshift(chat);
  // a question from the host belongs to this new chat only (another chat's view still loading must not take it)
  if (ask) state.pendingAsk = { chat: chat.id, text: ask.text, send: ask.send };
  openChat(chat.id);
}

// 0.26: a chat with something open beside it (a model, a board): the last chat about it, or a new one
export async function deskChat(kind, ref, title, text = '', send = false) {
  const KEY = 'mona-desk-chats';
  let map = {};
  try { map = JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch {}
  let id = map[`${kind}:${ref}`];
  if (!id || !state.chats.some((c) => c.id === id && !c.archived)) {
    const chat = await api.post('/api/v1/chats', { project: '', mode: '', backend: state.settings.default_backend || 'auto' });
    state.chats.unshift(chat);
    id = chat.id;
    map[`${kind}:${ref}`] = id;
    try { localStorage.setItem(KEY, JSON.stringify(map)); } catch {}
  }
  const desk = (await api.get(`/api/v1/chats/${id}`)).desk || { tabs: [] };
  let tab = desk.tabs.find((t) => t.kind === kind && t.ref === ref);
  if (!tab) { tab = { id: Math.random().toString(36).slice(2, 10), kind, ref, title }; desk.tabs.push(tab); }
  await api.put(`/api/v1/chats/${id}/desk`, { tabs: desk.tabs, active: tab.id, open: true });
  if (text) state.pendingAsk = { chat: id, text, send };
  openChat(id);
}

export function openChat(id) {
  if (location.hash !== '#/chat/' + id) location.hash = '#/chat/' + id; else route();
}

function route() {
  const parts = location.hash.replace(/^#\/?/, '').split('/');
  const view = ['chat', 'calendar', 'todo', 'notes', 'mail', 'settings', 'project', 'paper', 'code', 'latex', 'slides', 'pdf', 'agents'].includes(parts[0]) || ['poster', 'cad', 'workshop', 'boards', 'learn', 'astro'].includes(parts[0]) ? parts[0] : 'chat';   // 0.21: poster · 0.24: pdf, agents · 0.25: cad
  if (views[state.view] && views[state.view].away) views[state.view].away();       // 0.26: what runs beside a chat, cameras … stops
  state.view = view;
  if (!CODE_VIEWS.includes(view) && view !== 'settings') lastChatHash = location.hash || '#/chat';
  if (view !== 'settings') beforeSettings = location.hash || '#/chat';
  if (view === 'chat') state.chatId = parts[1] || state.chatId || (state.chats.find((c) => !c.archived) || {}).id || '';
  if (view === 'chat' && state.chatId) delete state.unread[state.chatId];
  state.page = view === 'settings' || view === 'project' || view === 'agents' ? (parts[1] || '') : view === 'paper' || view === 'notes' ? (parts[1] || '')
    : view === 'poster' ? parts.slice(1).join('/') : ['cad', 'workshop', 'boards', 'learn', 'astro'].includes(view) ? (parts[1] || '') : '';      // 0.21: #/poster/<project>/abstract | poster · 0.25: #/cad/<project>
  els.app.classList.remove('drawer');
  document.querySelectorAll('.popover, .menu').forEach((p) => (p.close ? p.close() : p.remove()));   // nothing stays over the new page
  renderNav();
  renderChatList();
  rememberFields(shownHash);
  clear(els.view);
  shownHash = location.hash || '#/chat';
  views[view].mount(els.view, view === 'chat' ? state.chatId : state.page);
  restoreFields(shownHash);
  watchTopbar();
}

// 0.27: text typed on a page and not saved yet stays when you open another page and come back (on this device).
// The message boxes keep their drafts themselves (chat.js); this covers every other text field of a page.
let shownHash = '';
const fieldMemory = {};
const FIELDS = 'textarea, input[type="text"], input:not([type])';
function fieldsOf(root) {
  const seen = {};
  return [...root.querySelectorAll(FIELDS)].filter((el) => !el.closest('.composer') && !el.readOnly && !el.disabled)
    .map((el) => { const name = el.tagName + '|' + (el.name || el.getAttribute('aria-label') || el.placeholder || ''); seen[name] = (seen[name] || 0) + 1; return [name + '|' + seen[name], el]; });
}
function rememberFields(hash) {
  if (!hash || !els.view) return;
  const kept = {};
  for (const [key, el] of fieldsOf(els.view)) if (el.value && el.value !== el.defaultValue) kept[key] = el.value;
  if (Object.keys(kept).length) fieldMemory[hash] = kept; else delete fieldMemory[hash];
}
function restoreFields(hash) {
  const kept = fieldMemory[hash];
  if (!kept || !window.MutationObserver) return;
  const apply = () => {
    for (const [key, el] of fieldsOf(els.view)) {
      if (key in kept && el.value === el.defaultValue) {
        el.value = kept[key];
        delete kept[key];
        el.dispatchEvent(new Event('input', { bubbles: true }));
      }
    }
    if (!Object.keys(kept).length) { delete fieldMemory[hash]; obs.disconnect(); }
  };
  const obs = new MutationObserver(apply);
  obs.observe(els.view, { childList: true, subtree: true });
  apply();
  setTimeout(() => obs.disconnect(), 4000);
}

// 0.12.1: every page has the Settings gear in the top-right corner of its top bar (the sidebar no longer lists it)
let topbarWatch = null;
function settingsButton() {
  const b = button('Settings (Ctrl+,)', { icon: 'settings', iconOnly: true, kind: 'ghost settings-btn', onclick: () => { location.hash = '#/settings'; } });
  if (MODULE_ICONS.settings) b.replaceChildren(h('span', { class: 'icon mona-icon', 'aria-hidden': 'true', html: MODULE_ICONS.settings }));
  b.setAttribute('aria-label', 'Settings');
  return b;
}
function placeSettingsButton() {
  const bar = els.view.querySelector('.topbar, .cal-bar');
  if (!bar) return;
  if (state.view !== 'settings' && !bar.querySelector('.settings-btn')) bar.append(settingsButton());
  if (state.frameless && !bar.querySelector('.win-buttons')) bar.append(windowButtons());
}
function watchTopbar() {
  placeSettingsButton();
  if (!topbarWatch && window.MutationObserver) {
    topbarWatch = new MutationObserver(() => placeSettingsButton());
    topbarWatch.observe(els.view, { childList: true, subtree: true });
  }
}

// ---------------------------------------------------------------- live events
function onStatus(s) {
  state.connected = !!s.connected;
  if (!els.conn) return;
  const server = state.hello && state.device && state.device.kind !== 'local';
  put(els.conn, icon(s.connected ? 'check' : 'wifi-off'),
    h('span', {}, s.connected ? (server ? 'Connected to the server' : 'Connected')
      : server && api.offline.down ? 'Server out of reach — working offline' : 'Reconnecting…'));
  if (s.resync) { reloadIfUpdated(); scheduleReload(); }
}

// 0.9.1: after an update the engine restarts; when it comes back with another version, load the new pages
// 0.22: an update of this app window that was cut off by a page reload is finished here. The Update button leaves a
// marker in this window; when the app then reports that a newer version is on disk than the one it runs, it is
// restarted (still updating: when its install is done). Without the marker nothing restarts by itself: Settings ›
// Updates says that a restart is missing and offers it.
async function finishAppUpdate(b) {
  let marked = false;
  try { marked = sessionStorage.getItem('mona-updating') === '1'; } catch {}
  if (!b || typeof b.appUpdateInfo !== 'function' || !marked) return;
  let info = null;
  try { info = JSON.parse(await call('appUpdateInfo')); } catch { return; }
  const restart = () => { try { sessionStorage.removeItem('mona-updating'); } catch {} toast('Restarting the app to finish the update…'); setTimeout(() => call('restartApp'), 1200); };
  if (info.updating && b.updateProgress) {
    state.updating = true;
    const onProgress = (json) => {
      let pr = {};
      try { pr = JSON.parse(json); } catch {}
      if (pr.state === 'done') { try { b.updateProgress.disconnect(onProgress); } catch {} if (pr.restart !== false) restart(); else state.updating = false; }
      else if (pr.state === 'failed') { try { b.updateProgress.disconnect(onProgress); } catch {} state.updating = false; try { sessionStorage.removeItem('mona-updating'); } catch {} toast('The app was not updated: ' + (pr.error || ''), 'error'); }
    };
    b.updateProgress.connect(onProgress);
  } else if (info.restart_needed) restart();
  else { try { sessionStorage.removeItem('mona-updating'); } catch {} }
}

async function reloadIfUpdated() {
  if (state.updating) return;                             // 0.22: the Update button is following both halves (settings.js)
  try {
    const hello = await api.get('/api/v1/hello');
    if (state.hello && hello.version && state.hello.version && hello.version !== state.hello.version) location.reload();
  } catch {}
}

function scheduleReload(ms = 150) {
  clearTimeout(reloadTimer);
  reloadTimer = setTimeout(async () => {
    try { await loadAll(); } catch { return; }
    renderChatList();
    renderRings();
    if (views[state.view] && views[state.view].refresh) views[state.view].refresh();
  }, ms);
}

function onEvent(e) {
  const chat = e.chat;
  if (chat && (e.type.startsWith('run.') || e.type.startsWith('chat.') || e.type.startsWith('approval.')))
    (state.runSeq ||= {})[chat] = (state.runSeq[chat] || 0) + 1;     // chat.js fetches again when these came in meanwhile
  if (chat && e.type.startsWith('run.')) {
    const run = state.runs[chat] ||= { chat, state: 'idle', partial: '', approvals: [], tool_approvals: [], cards: [] };
    if (e.type === 'run.state') {
      if (e.state === 'running' && !['running', 'approval'].includes(run.state)) { run.steps = []; run.activity = []; run.started = Date.now() / 1000; run.skew = 0; }      // 0.26: a new turn
      run.state = e.state;
      if (e.state === 'running') run.partial = '';
      updateDot(chat, e.state);
      if (bridge()) call('assistantState', e.state);
    } else if (e.type === 'run.delta') run.partial = e.reset ? (e.text || '') : (run.partial || '') + e.text;
    else if (e.type === 'run.info') run.info = plain(e.text);
    else if (e.type === 'run.added') run.added = e.added || [];
    else if (e.type === 'run.model') run.model = plain(e.label);
    else if (e.type === 'run.step') {                       // 0.26: a tool or a thought, begun or finished
      const list = run.steps ||= [];
      const i = list.findIndex((x) => x.id === e.step.id);
      if (i < 0) { list.push(e.step); if (e.step.took === undefined) run.skew = e.step.at - Date.now() / 1000; } else list[i] = e.step;
    } else if (e.type === 'run.activity') (run.activity ||= []).push(plain(e.text));
  }
  if (['chats.changed'].includes(e.type)) {
    clearTimeout(state._chatsTimer);
    state._chatsTimer = setTimeout(async () => {
      const r = await api.get('/api/v1/chats?archived=all').catch(() => null);
      if (r) { state.chats = r.chats; renderChatList(); }
      const p = await api.get('/api/v1/projects').catch(() => null);
      if (p) { state.projects = p.projects; renderChatList(); }
    }, 120);
  }
  if (e.type === 'settings.changed') api.get('/api/v1/settings').then((s) => { state.settings = s; setConfirmations(s.show_confirmations); renderBanner(); applyTheme(themeChoice(s, hostTheme()), hostTheme()); renderRings(); });
  if (e.type === 'backends.changed') api.get('/api/v1/backends').then((b) => { state.backends = b.backends; });
  if (e.type === 'agents.changed') api.get('/api/v1/agents').then((r) => { state.agents = r.agents || []; }).catch(() => {});
  if (['usage.changed', 'limits.changed'].includes(e.type)) renderRings();
  if (['organizer.changed', 'calendar.changed', 'todo.changed', 'mail.changed', 'outbox.changed', 'newspaper.ready'].includes(e.type)) loadBadges();
  const shown = e.data && e.data.chat && e.data.chat === state.chatId && state.view === 'chat';
  if (e.type === 'notify' && e.kind === 'meeting') {
    if (!bridge()) meetingPopup(e, () => { location.hash = '#/calendar'; });       // inside the app window the native popup shows
  } else if (e.type === 'notify' && document.visibilityState === 'visible' && e.kind !== 'run_finished' && !shown) {
    toast(e.title + (e.text ? ' — ' + e.text : ''));
  }
  if (e.type === 'notify' && bridge()) call('notify', e.title, e.text || '');
  if (e.type === 'overall' && bridge()) call('assistantState', e.state);
  for (const v of Object.values(views)) if (v && v.onEvent) v.onEvent(e);
}

function updateDot(chatId, st) {
  if (st === 'done' && !(state.view === 'chat' && state.chatId === chatId && document.hasFocus())) state.unread[chatId] = true;
  const mark = els.chatList && els.chatList.querySelector(`[data-chat="${chatId}"] .mark`);
  if (mark) mark.replaceWith(statusMark(st, !!state.unread[chatId]));
}

async function renderRings() {
  if (!els.rings || state.settings.usage_rings === false) return;
  try {
    const u = await api.get('/api/v1/usage');
    put(els.rings, usageRings(u, state.backends, state.settings.usage_icons || 'mona'));
  } catch {}
}

// Settings › Updates › Check at start (standalone, on the engine computer): once a day, a banner when newer.
async function checkUpdates() {
  if (state.settings.update_check_at_start === false || !(state.device && state.device.kind === 'local')) return;
  if (bridge()) { try { const hu = JSON.parse(await call('hostUpdate')); if (hu && hu.host) return; } catch {} }
  const today = new Date().toISOString().slice(0, 10);
  if (safeGet('agent-hub-update-check') === today) return;
  try { localStorage.setItem('agent-hub-update-check', today); } catch {}
  try {
    const r = await api.get('/api/v1/updates/check?auto=1');
    if (r.newer) els.banner.append(h('div', { class: 'banner' }, icon('download'), h('span', {}, `Mona ${r.version} is available. `),
      h('a', { href: '#/settings/updates' }, 'See what is new')));
  } catch {}
}

function renderBanner() {
  clear(els.banner);
  if (state.settings.full_access) {
    els.banner.append(h('div', { class: 'banner' }, icon('full'), h('span', {}, 'Full access is on: agents act without ' +
      'asking, except anything that sends something away (e-mail, pushes, uploads) — that always asks.'),
      h('span', { class: 'spacer' }), button('Turn off', { kind: 'small', onclick: () => api.put('/api/v1/settings', { full_access: false }) })));
  }
}

// ---------------------------------------------------------------- keyboard
function globalKeys(e) {
  if (document.querySelector('.overlay')) return;
  if (state.view === 'code' && views.code && views.code.onKey(e)) return;
  if (['latex', 'slides', 'poster', 'pdf', 'cad', 'boards', 'workshop', 'learn'].includes(state.view) && views[state.view].onKey && views[state.view].onKey(e)) return;   // 0.18, 0.21, 0.24, 0.25
  const mod = e.ctrlKey || e.metaKey;
  if (mod && e.key.toLowerCase() === 'n' && !e.shiftKey) { e.preventDefault(); newChat(); }
  else if (mod && e.shiftKey && e.key.toLowerCase() === 'n') { e.preventDefault(); newChat('', 'brainstorm'); }
  else if (mod && e.key.toLowerCase() === 'k') { e.preventDefault(); els.search.focus(); }
  else if (mod && ['1', '2', '3', '4', '5', '6', '7', '8', '9'].includes(e.key)) { e.preventDefault(); location.hash = '#/' + ['chat', 'calendar', 'todo', 'mail', 'paper', 'notes', 'code', 'slides', 'poster'][+e.key - 1]; }
  else if (mod && e.key === '.') { e.preventDefault(); switchMode(inCode() ? 'chat' : 'code'); }
  else if (mod && e.key === ',') { e.preventDefault(); if (state.view === 'settings') views.settings.close(); else location.hash = '#/settings'; }
  else if (e.key === 'Escape' && state.view === 'settings' && !document.querySelector('.popover, .menu') &&
    !(document.activeElement && ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName) && document.activeElement.value)) { e.preventDefault(); views.settings.close(); }
  else if (mod && e.key.toLowerCase() === 'b') { e.preventDefault(); toggleSidebar(); }
  else if (mod && e.shiftKey && e.key.toLowerCase() === 'm') { e.preventDefault(); const p = document.querySelector('.composer .model-pill:not(.agents-pill):not(.effort-pill)'); if (p) p.click(); }
  else if (mod && e.shiftKey && e.key.toLowerCase() === 'f') { e.preventDefault(); const f = document.querySelector('.topbar .full-access'); if (f) f.click(); }
  else if (e.altKey && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
    e.preventDefault();
    const items = [...els.chatList.querySelectorAll('.chat-item')];
    const i = items.findIndex((x) => x.dataset.chat === state.chatId);
    const next = items[Math.max(0, Math.min(items.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1)))];
    if (next) openChat(next.dataset.chat);
  } else if (e.key === 'F1') { e.preventDefault(); shortcutsHelp(); }
  else if (!['code', 'latex', 'slides', 'poster', 'pdf', 'cad', 'boards', 'workshop', 'learn'].includes(state.view) && views[state.view] && views[state.view].onKey) views[state.view].onKey(e);
}

// ---------------------------------------------------------------- offline shell, notifications
function registerServiceWorker() {
  // 0.24: also in the app window connected to a server, so it opens without the network (the local engine needs none)
  if (!('serviceWorker' in navigator)) return;
  if (bridge() && !(state.device && state.device.kind !== 'local' && location.protocol === 'https:')) return;
  navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => {});
  navigator.serviceWorker.addEventListener('message', (e) => {
    if (e.data && e.data.open) location.hash = e.data.open;
  });
}

boot().catch((err) => {
  console.error(err);
  offlineScreen(err instanceof ApiError ? err : new Error(String(err)));
});
