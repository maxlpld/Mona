// 0.18: the LaTeX page, SPM Studio's LaTeX editor moved into Mona with the same options, so it works on every
// device (the phone too) and Mona can write in it. 0.20: it opens from the Code page. The layout: the project's files and outline on the left, the
// source in the middle, the PDF and the compile log on the right, Mona beside them working in the same project.
// Compiling, syncing and packages run on the computer where Mona's engine runs.
import { saveInApp, saveAs } from './save.js';
import { Home, pdfThumb, textThumb, locationField, byChanged, byName } from './home.js';
import { api } from './api.js';
import { h, icon, button, clear, toast, menu, dialog, confirmDialog, promptDialog, put, popover } from './ui.js';
import { Editor } from './editor.js';
import { GrammarChecker } from './latexcheck.js';
import { ChatView } from './chat.js';
import { openPdf } from './pdfreader.js';
import { download } from './preview.js';
import { linkedApps, askApp } from './linked.js';
import { openImageEditor, EDITABLE as EDITABLE_PICTURE, graphicsAt, graphicsPaths, resolveGraphic } from './imageedit.js';

const LAST = 'mona-latex-project';
const PDF_MIN = 560;                          // 0.31.4: the PDF's small size (it was always this wide)
const SIZES = 'mona-latex-sizes';
const B = '/api/v1/docs/latex';
const BINARY = /\.(png|jpe?g|pdf|svg|gif|eps|zip)$/i;
const IMAGE = /\.(png|jpe?g|gif|svg)$/i;
export const SYMBOLS = {
  Greek: String.raw`\alpha \beta \gamma \delta \epsilon \varepsilon \zeta \eta \theta \kappa \lambda \mu \nu \xi \pi \rho \sigma \tau \phi \varphi \chi \psi \omega \Gamma \Delta \Theta \Lambda \Xi \Pi \Sigma \Phi \Psi \Omega`,
  Operators: String.raw`\pm \mp \times \div \cdot \circ \otimes \oplus \nabla \partial \sum \prod \int \oint \iint \sqrt{} \frac{}{} \infty \propto \hbar \ell \Re \Im`,
  Relations: String.raw`\leq \geq \neq \approx \sim \simeq \equiv \ll \gg \in \notin \subset \subseteq \cup \cap \forall \exists`,
  Arrows: String.raw`\to \leftarrow \rightarrow \Rightarrow \Leftarrow \leftrightarrow \Leftrightarrow \mapsto \uparrow \downarrow \longrightarrow`,
  Accents: String.raw`\hat{} \bar{} \vec{} \tilde{} \dot{} \ddot{} \overline{} \mathbf{} \mathrm{} \mathcal{} \mathbb{}`,
  Units: String.raw`\SI{}{} \si{} \num{} \angstrom \nano\metre \micro\metre \kelvin \volt \milli\volt \electronvolt \pico\ampere \nano\ampere \hertz \tesla \degree`,
};
const GLYPHS = { alpha: 'α', beta: 'β', gamma: 'γ', delta: 'δ', epsilon: 'ϵ', varepsilon: 'ε', zeta: 'ζ', eta: 'η', theta: 'θ',
  kappa: 'κ', lambda: 'λ', mu: 'μ', nu: 'ν', xi: 'ξ', pi: 'π', rho: 'ρ', sigma: 'σ', tau: 'τ', phi: 'ϕ', varphi: 'φ', chi: 'χ',
  psi: 'ψ', omega: 'ω', Gamma: 'Γ', Delta: 'Δ', Theta: 'Θ', Lambda: 'Λ', Xi: 'Ξ', Pi: 'Π', Sigma: 'Σ', Phi: 'Φ', Psi: 'Ψ',
  Omega: 'Ω', pm: '±', mp: '∓', times: '×', div: '÷', cdot: '·', circ: '∘', otimes: '⊗', oplus: '⊕', nabla: '∇', partial: '∂',
  sum: '∑', prod: '∏', int: '∫', oint: '∮', iint: '∬', sqrt: '√', frac: '⁄', infty: '∞', propto: '∝', hbar: 'ℏ', ell: 'ℓ',
  Re: 'ℜ', Im: 'ℑ', leq: '≤', geq: '≥', neq: '≠', approx: '≈', sim: '∼', simeq: '≃', equiv: '≡', ll: '≪', gg: '≫', in: '∈',
  notin: '∉', subset: '⊂', subseteq: '⊆', cup: '∪', cap: '∩', forall: '∀', exists: '∃', to: '→', leftarrow: '←',
  rightarrow: '→', Rightarrow: '⇒', Leftarrow: '⇐', leftrightarrow: '↔', Leftrightarrow: '⇔', mapsto: '↦', uparrow: '↑',
  downarrow: '↓', longrightarrow: '⟶', hat: 'â', bar: 'ā', vec: 'v⃗', tilde: 'ã', dot: 'ȧ', ddot: 'ä', overline: 'x̅',
  mathbf: 'B', mathrm: 'R', mathcal: '𝒞', mathbb: 'ℝ', SI: 'SI', si: 'si', num: '1.0', angstrom: 'Å', kelvin: 'K', volt: 'V',
  electronvolt: 'eV', hertz: 'Hz', tesla: 'T', degree: '°' };
const BRACED = new Set(['begin', 'end', 'section', 'subsection', 'textbf', 'textit', 'emph', 'label', 'ref', 'cite', 'caption',
  'includegraphics', 'usepackage', 'chapter', 'subsubsection', 'frametitle', 'mathrm', 'mathbf', 'text', 'frac', 'sqrt', 'SI',
  'si', 'num', 'eqref', 'href', 'url', 'input', 'title', 'author', 'footnote', 'texttt', 'underline', 'textcolor']);

function store(key, value) { try { localStorage.setItem(key, typeof value === 'string' ? value : JSON.stringify(value)); } catch {} }
function load(key, json = false) {
  try { const v = localStorage.getItem(key); return json ? JSON.parse(v || 'null') : (v || ''); } catch { return json ? null : ''; }
}
// 0.31.6: what the compiler leaves behind, hidden from the file list unless asked for
const BUILD_FILE = /(^|\/)[^/]*\.(aux|log|fls|fdb_latexmk|out|synctex(\.gz)?|bbl|blg|toc|lof|lot|nav|snm|vrb|xdv|bcf|run\.xml|idx|ilg|ind|glo|gls|glg|ist|acn|acr|alg|lol|thm|dvi)$|(^|\/)pdflatex\d*\.fls$/i;
const BUILD_DIRS = /(^|\/)(\.spm_build|_minted[^/]*|\.git)(\/|$)/;
const qs = (o) => '?' + new URLSearchParams(o).toString();
const baseName = (p) => String(p || '').split(/[\\/]/).filter(Boolean).pop() || p;
const phone = () => window.matchMedia && window.matchMedia('(max-width: 760px), (max-height: 500px) and (orientation: landscape) and (max-width: 1000px)').matches;

// Pick local files (Upload, Insert figure, Import): resolves with the chosen File objects
export function pickFiles(accept = '', multiple = false) {
  return new Promise((resolve) => {
    const input = h('input', { type: 'file', accept, multiple, style: { display: 'none' } });
    input.addEventListener('change', () => { resolve([...input.files]); input.remove(); });
    document.body.append(input);
    input.click();
  });
}

export function saveBlob(blob, name) {
  if (saveInApp(blob, name)) return;                    // 0.21.1: in the app window, its Save dialog (a download link is not followed there)
  const url = URL.createObjectURL(blob);
  const a = h('a', { href: url, download: name, rel: 'noopener' });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export class LatexView {
  constructor(state, hooks) {
    this.state = state;
    this.hooks = hooks;
    this.path = '';
    this.info = null;
    this.tabs = [];                     // {file, text, saved, mtime, binary}
    this.active = '';
    this.words = {};
    this.markers = {};
    this.pdfDoc = null;
    this.zoom = 'width';
    this.sizes = Object.assign({ side: 230, pdf: 560, chat: 360, sideOpen: true, pdfOpen: true, chatOpen: false, logsOpen: false },
      load(SIZES, true) || {});
    // 0.23.2: hiding the file list made the editor vanish and the PDF switch was easy to miss: everything shown again once
    if ((this.sizes.layout || 0) < 2) { Object.assign(this.sizes, { sideOpen: true, pdfOpen: true, layout: 2 }); store(SIZES, this.sizes); }
    if (phone()) Object.assign(this.sizes, { sideOpen: false, pdfOpen: false, chatOpen: false });
    // 0.23.2: turning a phone or tablet across the phone width closes the side panels (phone) or brings back the
    // ones you had open (tablet, computer), so a page never ends up covered by its own panels after a rotation
    if (window.matchMedia) window.matchMedia('(max-width: 760px), (max-height: 500px) and (orientation: landscape) and (max-width: 1000px)').addEventListener('change', (e) => this.phoneChanged(e.matches));
  }

  // ================================================================== mounting
  async mount(container) {
    this.container = container;
    this.shell();
    try { this.overview = await api.get(B); } catch (e) { put(this.mainEl, h('div', { class: 'empty' }, h('p', {}, e.message))); return; }
    const wanted = this.path || load(LAST);
    if (wanted) {
      try { await this.openProject(wanted, true); return; } catch { /* gone: the list */ }
    }
    this.welcome();
  }

  // the editor's frame; the start screen (welcome) replaces it, opening a project brings it back
  shell() {
    if (this.page && this.page.isConnected && this.page.classList.contains('latex-page')) return;
    put(this.container);
    this.titleEl = h('h1', {}, 'LaTeX');
    this.subEl = h('div', { class: 'sub' });
    this.actionsEl = h('div', { class: 'row doc-actions' });
    this.backEl = button('All LaTeX projects', { icon: 'arrow-left', iconOnly: true, kind: 'ghost back-btn', onclick: () => this.welcomeAgain() });
    const top = h('div', { class: 'topbar' }, this.hooks.menuButton(), this.backEl, h('div', { class: 'titles' }, this.titleEl, this.subEl), this.actionsEl);
    this.mainEl = h('div', { class: 'doc-main' });
    this.page = h('div', { class: 'doc-page latex-page' }, top, this.mainEl);
    this.container.append(this.page);
  }

  // 0.24: LaTeX has its own page again, with its own start screen (it was part of Code from 0.20)
  toCode() { this.path = ''; this.info = null; store(LAST, ''); this.welcome(); }
  goHome() { return this.welcomeAgain(); }

  // Open a project from another page
  async openFromCode(path) { this.path = path; store(LAST, path); location.hash = '#/latex'; }

  // Open a project from wherever the user is: this editor when it is shown, else through its page
  go(path) { return this.container && this.container.isConnected && location.hash.startsWith('#/latex') ? this.openProject(path) : this.openFromCode(path); }

  // The LaTeX part of the Code page's start screen
  async codeCard() {
    let ov;
    try { ov = this.overview = await api.get(B); } catch { return []; }
    const row = (p) => h('button', { type: 'button', class: 'recent-folder', title: p.path, onclick: () => this.openFromCode(p.path) },
      icon('tex'), h('span', { class: 'grow' }, h('span', { class: 'recent-name' }, p.name),
        h('span', { class: 'muted small-text recent-path' }, new Date(p.modified * 1000).toLocaleString())));
    const others = (ov.recent || []).filter((r) => !(ov.projects || []).some((p) => p.path === r.path));
    const local = this.state.device && this.state.device.kind === 'local';
    return [h('h3', {}, 'LaTeX'),
      h('p', { class: 'muted small-text' }, 'Papers and reports with a live PDF beside the source. Mona writes and corrects with you.'),
      ov.tex ? null : this.noTex(() => this.hooks.codeHome && this.hooks.codeHome()),
      h('div', { class: 'row' },
        button('New LaTeX project', { icon: 'plus', onclick: () => this.newProjectDialog() }),
        button('Import…', { icon: 'import', title: 'A project archive (.zip) or its files (.tex, .bib, figures)', onclick: () => this.importAny() }),
        local ? button('Open a project folder…', { icon: 'folder-open', onclick: () => this.openFolderDialog() }) : null),
      ...(ov.projects || []).map(row), ...others.map(row)];
  }

  // No LaTeX on the engine's computer: one click installs Mona's own engine (no administrator)
  noTex(after) {
    const box = h('div', { class: 'section no-tex' });
    const start = async () => {
      put(box, h('p', {}, 'Installing LaTeX for Mona…'));
      try {
        let job = await api.post(`${B}/engine`, {});
        while (job.running) { await new Promise((r) => setTimeout(r, 1200)); job = await api.get(`${B}/install/${job.id}`); put(box, h('p', {}, (job.lines || []).slice(-1)[0] || 'Installing LaTeX for Mona…')); }
        if (!job.ok) throw new Error(job.message);
        toast('LaTeX is installed');
        this.overview = await api.get(B);
        box.remove();
        if (after) after();
      } catch (e) { put(box, h('p', { class: 'warn-text' }, String(e.message || e)), button('Try again', { onclick: start })); }
    };
    put(box, h('p', {}, h('strong', {}, 'LaTeX is not installed on the computer where Mona runs. '), 'You can write, but not compile yet.'),
      h('div', { class: 'row' }, button('Install LaTeX', { kind: 'primary', icon: 'download', onclick: start }),
        h('span', { class: 'muted small-text' }, 'One click, about 15 MB, no administrator. Packages are fetched when a document needs them.')),
      h('details', { class: 'small-text muted' }, h('summary', {}, 'Other ways'), h('p', {}, (this.overview && this.overview.install_hint) || '')));
    return box;
  }

  // One Import for everything: an archive of a project, or its files
  async importAny() {
    const files = await pickFiles('', true);
    if (!files.length) return;
    try {
      const zip = files.length === 1 && /\.zip$/i.test(files[0].name);
      const first = zip ? files[0] : (files.find((f) => /\.tex$/i.test(f.name) && /main/i.test(f.name)) || files.find((f) => /\.tex$/i.test(f.name)) || files[0]);
      toast('Importing…');
      const info = await api.request('POST', `${B}/import${qs({ name: first.name })}`, first, { type: zip ? 'application/zip' : 'application/octet-stream' });
      for (const f of files) {
        if (f === first) continue;
        const folder = /\.(png|jpe?g|gif|svg|eps|pdf)$/i.test(f.name) ? 'figures/' : '';
        await api.request('POST', `${B}/upload${qs({ path: info.path, file: folder + f.name })}`, f);
      }
      await this.go(info.path);
    } catch (e) { toast(e.message, 'error'); }
  }

  conf() { return (this.overview && this.overview.settings) || {}; }

  // ================================================================== no project yet
  // 0.24: the start screen, like the Posters page: new, import, then every project with its first page
  welcome() {
    this.path = '';
    this.info = null;
    store(LAST, '');
    const ov = this.overview || {};
    const others = (ov.recent || []).filter((r) => !(ov.projects || []).some((p) => p.path === r.path));
    const items = [...(ov.projects || []), ...others];
    const local = this.state.device && this.state.device.kind === 'local';
    const home = new Home({
      title: 'LaTeX', sub: 'Papers, reports and theses, compiled here — from the computer or the phone.',
      menuButton: this.hooks.menuButton,
      before: !ov.tex ? this.noTex(() => this.welcome()) : null,
      choices: [
        { title: 'New project', text: 'From a template (article, paper, thesis, talk) or a blank page.', icon: 'tex', onclick: () => this.newProjectDialog() },
        { title: 'Import', text: 'A project archive (.zip) or its files (.tex, .bib, figures).', icon: 'import', onclick: () => this.importAny() },
        local ? { title: 'Open a folder', text: 'A LaTeX project already on this computer.', icon: 'folder-open', plus: false, onclick: () => this.openFolderDialog() } : null,
      ].filter(Boolean),
      heading: 'Projects', items, sortKey: 'mona-latex-sort',
      sorts: [['recent', 'Last changed', byChanged()], ['name', 'Name', byName()]],
      search: (p) => p.name + ' ' + p.path,
      empty: { icon: 'tex', title: 'No LaTeX project yet.', text: 'Start one above, or import the project you already have.' },
      card: (p) => ({
        title: p.name, icon: 'tex', tip: p.path, changed: p.modified,
        meta: [p.main, p.overleaf ? 'synced online' : ''].filter(Boolean).join(' · '),
        badge: p.overleaf ? h('span', { class: 'chip small' }, icon('share'), 'Synced') : null,
        thumb: p.pdf ? (box) => pdfThumb(box, `${B}/pdf${qs({ path: p.path })}`)
          : p.main ? async (box) => { const f = await api.get(`${B}/file${qs({ path: p.path, file: p.main })}`); textThumb(box, String(f.content || f.text || '').split('\\begin{document}').pop()); } : null,
        open: () => this.openProject(p.path),
        menu: (anchor) => menu(anchor, [
          { label: 'Open', icon: 'folder-open', onclick: () => this.openProject(p.path) },
          { label: 'Download source (.zip)', icon: 'download', onclick: () => this.downloadZipOf(p) },
          p.pdf ? { label: 'Download PDF', icon: 'file-pdf', onclick: () => this.downloadPdfOf(p) } : null,
        ]),
      }),
      footer: h('span', {}, 'Projects are in ', h('code', {}, ov.root || ''), ' (Settings › General › Default folder). Mona writes and corrects them with you: open a project and ask in the Mona panel.'),
    });
    home.render(this.container);
    this.page = home.el;
  }

  async downloadZipOf(p) {
    try { await saveAs(p.name + '.zip', 'application/zip', async () => (await api.request('GET', `${B}/zip${qs({ path: p.path })}`, undefined, { raw: true })).blob(), { pickFirst: true }); }
    catch (e) { toast(e.message, 'error'); }
  }

  async downloadPdfOf(p) {
    try { await saveAs(p.name + '.pdf', 'application/pdf', async () => (await api.request('GET', `${B}/pdf${qs({ path: p.path })}`, undefined, { raw: true })).blob(), { pickFirst: true }); }
    catch (e) { toast(e.message, 'error'); }
  }

  async importZip() {
    const [file] = await pickFiles('.zip,application/zip');
    if (!file) return;
    try {
      const info = await api.request('POST', `${B}/import${qs({ name: file.name.replace(/\.zip$/i, '') })}`, file, { type: 'application/zip' });
      await this.openProject(info.path);
    } catch (e) { toast(e.message, 'error'); }
  }

  async importOverleaf() {
    const link = await promptDialog('Import an online project', 'Link or id of the project on your online LaTeX service');
    if (!link) return;
    toast('Fetching the project…');
    try { const info = await api.post('/api/v1/docs/overleaf/import', { project: link }); await this.openProject(info.path); }
    catch (e) { toast(e.message, 'error'); }
  }

  async openFolderDialog() {
    const path = await promptDialog('Open project', 'Folder of a LaTeX project on this computer');
    if (!path) return;
    try { const info = await api.post(`${B}/open`, { path }); await this.go(info.path); } catch (e) { toast(e.message, 'error'); }
  }

  // ================================================================== a project is open
  async openProject(path, quiet = false) {
    this.shell();
    const info = await api.get(`${B}/project${qs({ path })}`).catch((e) => { if (!quiet) toast(e.message, 'error'); throw e; });
    if (this.path !== info.path) {
      if (this.dirty() && !await confirmDialog('Unsaved changes', 'Save the changes of the open project first?', 'Save')) return;
      await this.saveAll();
      this.tabs = [];
      this.active = '';
      this.chatId = '';
      this.pdfDoc = null;
    }
    this.path = info.path;
    this.info = info;
    store(LAST, this.path);
    this.layout();
    this.renderTop();
    this.renderTree();
    if (info.main) await this.openFile(info.main);
    else this.renderEditor();
    if (info.pdf) this.loadPdf();
    if (info.result) this.showResult(info.result);
    this.renderOutline();
    this.startChat();
    this.reportOpen();
    if (this.autoOn() && !info.pdf) this.scheduleCompile(400);
  }

  dirty() { return this.tabs.some((t) => !t.binary && t.text !== t.saved); }
  tab(file) { return this.tabs.find((t) => t.file === file); }
  autoOn() { return this.conf().latex_autocompile !== false; }

  layout() {
    this.sideEl = h('aside', { class: 'doc-side' });
    this.tabsEl = h('div', { class: 'code-tabs', role: 'tablist' });
    this.ribbonEl = h('div', { class: 'doc-ribbon' });
    this.editorHost = h('div', { class: 'code-editor' });
    this.statusEl = h('div', { class: 'code-status small-text' });
    this.pdfBar = h('div', { class: 'pdf-bar' });
    this.pdfView = h('div', { class: 'latex-pdf-pages' }, h('p', { class: 'muted pad' }, 'Press Recompile (Ctrl+Enter) to see the PDF.'));
    this.logEl = h('div', { class: 'latex-logs' });
    // 0.31.4 (asked for): drag the PDF's left edge to make it wider; the size it had is the smallest (double-click)
    this.pdfGrip = h('div', { class: 'pdf-grip', role: 'separator', 'aria-orientation': 'vertical', 'aria-label': 'Width of the PDF',
      title: 'Drag to widen the PDF · double-click: back to the small size', onpointerdown: (e) => this.dragPdf(e),
      ondblclick: () => { this.sizes.pdf = PDF_MIN; store(SIZES, this.sizes); this.applySizes(); this.refitPdf(); } });
    this.pdfPane = h('section', { class: 'doc-pdf' }, this.pdfGrip, this.pdfBar, this.pdfView, this.logEl);
    this.pdfView.addEventListener('wheel', (e) => {             // Ctrl + wheel (or a pinch on a touchpad): zoom
      if (!e.ctrlKey) return;
      e.preventDefault();
      clearTimeout(this.wheelTimer);
      this.wheelZoom = (this.wheelZoom || this.scale || 1) * (e.deltaY < 0 ? 1.1 : 1 / 1.1);
      this.wheelTimer = setTimeout(() => { const z = this.wheelZoom; this.wheelZoom = 0; this.setZoom(z); }, 120);
    }, { passive: false });
    this.chatHost = h('div', { class: 'code-chat-body' });
    this.chatPane = h('aside', { class: 'code-chat doc-chat' }, h('div', { class: 'code-chat-head' }, h('strong', {}, 'Mona'),
      h('span', { class: 'muted small-text grow' }, 'works in this project'),
      button('Open in Chats', { icon: 'chat', iconOnly: true, kind: 'ghost small', onclick: () => this.chatId && (location.hash = '#/chat/' + this.chatId) }),
      button('Hide', { icon: 'close', iconOnly: true, kind: 'ghost small', onclick: () => this.toggle('chatOpen') })), this.chatHost);
    const center = h('div', { class: 'code-center' }, this.ribbonEl, this.tabsEl, this.editorHost, this.statusEl);
    put(this.mainEl, this.sideEl, center, this.pdfPane, this.chatPane);
    if (!this.editor) {
      const c = this.conf();
      this.editor = new Editor({ tabSize: 2, wrap: c.latex_wrap !== false, fontSize: Math.round((c.latex_font_size || 11) * 1.25),
        onChange: (text) => this.edited(text), onSave: () => this.saveAll(true), onCursor: (cur) => this.cursorMoved(cur) });
      this.completer = new Completer(this);
      this.checker = new GrammarChecker(this);                     // 0.31.6: spelling and grammar
      this.editor.el.addEventListener('contextmenu', (e) => this.editorMenu(e));
      // 0.31.6 (asked for): double-click a word of the .tex: the PDF shows where it is
      this.editor.ta.addEventListener('dblclick', () => setTimeout(() => { if (!this.pictureUnderCursor(true)) this.syncToPdf(true); }, 0));
    }
    // 0.31.6: double-click the PDF: the .tex opens at that line
    this.pdfView.addEventListener('dblclick', (e) => {
      const slot = e.target.closest && e.target.closest('.pdf-page');
      if (!slot || !this.scale) return;
      const r = slot.getBoundingClientRect();
      clearTimeout(this.pdfClickTimer);
      this.syncToSource(Number(slot.dataset.page), (e.clientX - r.left) / this.scale, (e.clientY - r.top) / this.scale);
    });
    // 0.32: a click on a picture of the PDF opens it in the picture editor
    this.pdfView.addEventListener('click', (e) => this.clickPdf(e));
    this.pdfView.addEventListener('mousemove', (e) => { if (!this.hoverPending) { this.hoverPending = true; requestAnimationFrame(() => { this.hoverPending = false; this.hoverPdf(e); }); } });
    this.fillRibbon();
    this.renderPdfBar();
    this.renderLogs();
    this.applySizes();
  }

  phoneChanged(isPhone) {
    const saved = load(SIZES, true) || {};
    for (const k of ['sideOpen', 'pdfOpen', 'chatOpen']) this.sizes[k] = isPhone ? false : (k in saved ? saved[k] : { sideOpen: true, pdfOpen: true, chatOpen: false }[k]);
    if (!this.mainEl || !this.mainEl.isConnected) return;
    this.applySizes();
    if (this.renderTop) this.renderTop();
    if (this.sizes.pdfOpen) this.renderPdf();
    if (this.editor) requestAnimationFrame(() => this.editor.fit());
  }

  applySizes() {
    const s = this.sizes;
    this.mainEl.style.setProperty('--side-w', s.side + 'px');
    this.mainEl.style.setProperty('--pdf-w', Math.max(PDF_MIN, s.pdf || PDF_MIN) + 'px');
    this.mainEl.classList.toggle('pdf-sized', (s.pdf || 0) > PDF_MIN);   // 0.31.4: dragged wider: that width, not a share
    this.mainEl.style.setProperty('--chat-w', s.chat + 'px');
    for (const k of ['side', 'pdf', 'chat']) this.mainEl.classList.toggle('no-' + k, !s[k + 'Open']);
    this.logEl.hidden = !s.logsOpen;
  }

  // ------------------------------------------------------------------ 0.31.6: SyncTeX
  async syncToPdf(quiet = false) {
    const t = this.tab(this.active);
    if (!t || t.binary || !/\.tex$/i.test(t.file) || !this.pdfDoc) return;
    const { line } = this.editor.cursor();
    let r;
    try { r = await api.get(`${B}/synctex/forward${qs({ path: this.path, file: t.file, line })}`); }
    catch (e) { if (!quiet) toast(e.message, 'error'); return; }
    if (!r.boxes || !r.boxes.length) { if (!quiet) toast('This line is not in the PDF yet: recompile.'); return; }
    if (!this.sizes.pdfOpen) { this.sizes.pdfOpen = true; this.applySizes(); await this.renderPdf(); }
    this.showSync(r.boxes);
  }

  showSync(boxes) {
    const page = boxes[0].page;
    const slot = this.pdfView.querySelector(`.pdf-page[data-page="${page}"]`);
    if (!slot) return;
    this.pdfView.querySelectorAll('.sync-mark').forEach((m) => m.remove());
    const sc = this.scale || 1;
    for (const b of boxes.filter((x) => x.page === page)) {
      slot.append(h('div', { class: 'sync-mark', style: { left: (b.x * sc - 2) + 'px', top: (b.y * sc - 2) + 'px',
        width: (b.w * sc + 4) + 'px', height: (b.h * sc + 4) + 'px' } }));
    }
    const view = this.pdfView;
    const vr = view.getBoundingClientRect();
    const sr = slot.getBoundingClientRect();
    const target = view.scrollTop + (sr.top - vr.top) + boxes[0].y * sc - view.clientHeight / 3;
    view.scrollTo({ top: Math.max(0, target), behavior: Math.abs(target - view.scrollTop) > 3000 ? 'auto' : 'smooth' });
  }

  async syncToSource(page, x, y) {
    let r;
    try { r = await api.get(`${B}/synctex/inverse${qs({ path: this.path, page, x: x.toFixed(2), y: y.toFixed(2) })}`); }
    catch (e) { toast(e.message, 'error'); return; }
    if (!r.file) { toast('Nothing of your files there (a class or a package made it).'); return; }
    if (r.file !== this.active) await this.openFile(r.file, { line: r.line });
    else this.editor.goto(r.line);
    this.editor.flash(r.line);
    this.editor.reveal(r.line);
    const slot = this.pdfView.querySelector(`.pdf-page[data-page="${page}"]`);
    if (slot) {
      this.pdfView.querySelectorAll('.sync-mark').forEach((m) => m.remove());
      const sc = this.scale || 1;
      slot.append(h('div', { class: 'sync-mark', style: { left: (x * sc - 40) + 'px', top: (y * sc - 9) + 'px', width: '80px', height: '18px' } }));
    }
  }

  dragPdf(e) {
    if (e.button !== 0) return;
    e.preventDefault();
    const grip = this.pdfGrip;
    grip.setPointerCapture(e.pointerId);
    const main = this.mainEl.getBoundingClientRect();
    const right = this.pdfPane.getBoundingClientRect().right;
    const side = this.sizes.sideOpen ? this.sideEl.getBoundingClientRect().width : 0;
    const chat = this.sizes.chatOpen ? this.chatPane.getBoundingClientRect().width : 0;
    const most = Math.max(PDF_MIN, main.width - side - chat - 260);   // the editor keeps some room
    this.mainEl.classList.add('resizing');
    const move = (ev) => {
      this.sizes.pdf = Math.round(Math.max(PDF_MIN, Math.min(most, right - ev.clientX)));
      this.applySizes();
    };
    const up = () => {
      grip.removeEventListener('pointermove', move);
      grip.removeEventListener('pointerup', up);
      grip.removeEventListener('pointercancel', up);
      this.mainEl.classList.remove('resizing');
      store(SIZES, this.sizes);
      if (this.editor) this.editor.fit();
      this.refitPdf();
    };
    grip.addEventListener('pointermove', move);
    grip.addEventListener('pointerup', up);
    grip.addEventListener('pointercancel', up);
  }

  refitPdf() { if (this.zoom === 'width' || this.zoom === 'page') this.renderPdf(); }

  toggle(key) {
    this.sizes[key] = !this.sizes[key];
    if (phone() && this.sizes[key]) for (const k of ['sideOpen', 'pdfOpen', 'chatOpen']) if (k !== key && key !== 'logsOpen') this.sizes[k] = false;
    store(SIZES, this.sizes);
    this.applySizes();
    this.renderTop();
    if (key === 'chatOpen' && this.sizes.chatOpen) this.startChat();
    if (this.editor) requestAnimationFrame(() => this.editor.fit());
    if (key === 'pdfOpen' && this.sizes.pdfOpen) this.renderPdf();
  }

  // ------------------------------------------------------------------ header
  renderTop() {
    const info = this.info;
    this.titleEl.textContent = info.name;
    const r = info.result;
    const badge = r ? (r.errors || (!r.ok && !r.pdf) ? h('span', { class: 'error-badge', title: 'Errors' }, String(r.errors || '!'))
      : r.warnings ? h('span', { class: 'warn-badge', title: 'Warnings' }, String(r.warnings)) : null) : null;
    put(this.subEl, h('span', { class: 'muted small-text' }, info.main || 'no main document'), badge,
      this.compileState ? h('span', { class: 'muted small-text' }, this.compileState) : null);
    put(this.actionsEl,
      button('Menu', { icon: 'menu', kind: 'tool', title: 'Project: new, import, save as, templates, download', onclick: (e) => this.projectMenu(e.currentTarget) }),
      button('Files', { icon: 'sidebar', iconOnly: true, kind: this.sizes.sideOpen ? 'ghost active' : 'ghost', onclick: () => this.toggle('sideOpen') }),
      ...linkedApps().map((app) => button('From ' + app.name, { icon: 'scan', kind: 'ghost', title: `Insert a figure from ${app.name}`, onclick: (e) => this.fromAppMenu(e.currentTarget, app) })),
      button('Packages', { icon: 'download', kind: 'tool', title: 'Find a LaTeX package by name, add it to the document and install it', onclick: () => this.addPackageDialog() }),
      button(info.overleaf ? 'Sync (linked)' : 'Sync', { icon: 'share', kind: 'tool', title: info.overleaf ? 'Linked to the online project ' + info.overleaf : 'Push this project to an online LaTeX service through Git, or pull its changes', onclick: (e) => this.overleafMenu(e.currentTarget) }),
      button(this.sizes.chatOpen ? 'Hide Mona' : 'Mona', { icon: 'ai', kind: this.sizes.chatOpen ? 'ghost active' : 'ghost', onclick: () => this.toggle('chatOpen') }),
      h('span', { class: 'sep' }),
      button('Auto-compile', { icon: 'refresh', kind: this.autoOn() ? 'ghost active' : 'ghost', title: 'Compile automatically while you type', onclick: () => this.setConf({ latex_autocompile: !this.autoOn() }).then(() => { this.renderTop(); if (this.autoOn()) this.compile(); }) }),
      h('span', { class: 'split-btn' },
        button(info.compiling ? 'Compiling…' : 'Recompile', { icon: 'run', kind: 'primary', title: 'Compile the project (Ctrl+Enter)', onclick: () => this.compile() }),
        button('Compile options', { icon: 'chevron-down', iconOnly: true, kind: 'primary', onclick: (e) => this.compileMenu(e.currentTarget) })),
      button('Logs', { icon: 'logs', kind: this.sizes.logsOpen ? 'ghost active' : 'ghost', title: 'Errors, warnings and the raw log', onclick: () => { this.toggle('logsOpen'); if (this.sizes.logsOpen && !this.sizes.pdfOpen) this.toggle('pdfOpen'); } }),
      button('PDF', { icon: 'file-pdf', kind: this.sizes.pdfOpen ? 'ghost active' : 'ghost', title: this.sizes.pdfOpen ? 'Hide the live PDF' : 'Show the live PDF', onclick: () => this.toggle('pdfOpen') }));
  }

  async setConf(changes) {
    try { this.overview.settings = await api.patch('/api/v1/docs/settings', changes); } catch (e) { toast(e.message, 'error'); }
  }

  projectMenu(anchor) {
    const texs = this.info.tex_files || [];
    menu(anchor, [
      { label: 'New project…', icon: 'plus', onclick: () => this.newProjectDialog() },
      { label: 'All projects', icon: 'folder-open', onclick: () => this.welcomeAgain() },
      { label: 'Import…', icon: 'import', onclick: () => this.importAny() },
      '-',
      { label: 'Save', hint: 'Ctrl+S', icon: 'save', onclick: () => this.saveAll(true) },
      { label: 'Save as… (copy the project)', onclick: () => this.saveAs() },
      { label: 'Save as template…', onclick: () => this.saveTemplate() },
      '-',
      { label: 'Download source (.zip)', icon: 'download', onclick: () => this.downloadZip() },
      { label: 'Download PDF', icon: 'file-pdf', onclick: () => this.downloadPdf() },
      '-',
      { label: 'Main document…', onclick: () => this.chooseMain(texs) },
      { label: 'Packages: find, add, install…', icon: 'download', onclick: () => this.addPackageDialog() },
      { label: 'Update a LaTeX package…', onclick: () => this.installDialog() },
      { label: 'Word count', onclick: () => this.wordCount() },
      { label: 'Editor settings…', icon: 'settings', onclick: () => this.editorSettings() },
      '-',
      { label: 'Close', icon: 'close', onclick: () => this.closeProject() },
    ]);
  }

  async welcomeAgain() {
    await this.saveAll();
    try { this.overview = await api.get(B); } catch {}
    this.toCode();
  }

  async closeProject() {
    await this.saveAll();
    store(LAST, '');
    this.welcomeAgain();
  }

  async newProjectDialog() {
    const name = h('input', { type: 'text', value: '', placeholder: 'Project name' });
    const template = h('select', {}, ...(this.overview.templates || []).map((t) => h('option', { value: t.name, selected: t.name === this.conf().latex_default_template || t.label === this.conf().latex_default_template }, t.label)), h('option', { value: '(none)' }, 'Minimal article'));
    const where = locationField(this.overview.root || '', 'Where the project goes');       // 0.24: asked every time
    const ok = await dialog('New LaTeX project', h('div', { class: 'form' }, h('label', { class: 'field' }, h('span', {}, 'Name'), name),
      h('label', { class: 'field' }, h('span', {}, 'Template'), template),
      h('label', { class: 'field' }, h('span', {}, 'Location'), where.el)), [{ label: 'Cancel' }, { label: 'Create', kind: 'primary', value: () => 'ok' }]);
    if (ok !== 'ok') return;
    const folder = where.value() && where.value() !== this.overview.root ? where.value() : '';
    try { const info = await api.post(B, { name: name.value.trim() || 'Untitled', template: template.value, folder }); await this.go(info.path); }
    catch (e) { toast(e.message, 'error'); }
  }

  async chooseMain(texs) {
    const sel = h('select', {}, texs.map((f) => h('option', { value: f, selected: f === this.info.main }, f)));
    const ok = await dialog('Main document', h('label', { class: 'field' }, h('span', {}, 'The file that is compiled'), sel),
      [{ label: 'Cancel' }, { label: 'Use it', kind: 'primary', value: () => 'ok' }]);
    if (ok !== 'ok') return;
    try { this.info = await api.patch(`${B}/project`, { path: this.path, main: sel.value }); this.renderTop(); this.compile(); } catch (e) { toast(e.message, 'error'); }
  }

  compileMenu(anchor) {
    const found = new Set((this.overview.engines || {}).found || []);
    const labels = (this.overview.engines || {}).labels || {};
    menu(anchor, [
      ...Object.entries(labels).map(([key, label]) => ({ label: (key === this.info.engine ? '● ' : '') + label + (found.has(key) ? '' : '  (not installed)'),
        onclick: () => found.has(key) ? this.setEngine(key) : toast(label + ' is not installed on the computer where Mona runs.', 'error') })),
      '-',
      { label: 'Recompile from scratch', icon: 'refresh', onclick: () => this.compile(true) },
      { label: 'Stop compilation', icon: 'stop', onclick: () => api.post(`${B}/stop`, { path: this.path }).catch(() => {}) },
      { label: 'Delete build files', icon: 'trash', onclick: async () => { await api.del(`${B}/build${qs({ path: this.path })}`).catch(() => {}); toast('Build files deleted'); } },
    ]);
  }

  async setEngine(engine) {
    try { this.info = await api.patch(`${B}/project`, { path: this.path, engine }); this.compile(); } catch (e) { toast(e.message, 'error'); }
  }

  fromAppMenu(anchor, app) {
    menu(anchor, [
      { label: 'Export the open scan into this document…', icon: 'scan', onclick: () => this.exportFromScan(app) },
      { label: 'Insert a figure file…', icon: 'image', onclick: () => this.insertFigureFile() },
    ]);
  }

  async exportFromScan(app) {
    if (!app.live) { toast(`Open ${app.name} (on the computer linked to Mona) with a scan first.`, 'error'); return; }
    if (!(app.state || {}).scan) { toast(`Open a scan in ${app.name} first.`, 'error'); return; }
    toast(`${app.name} is exporting the scan: finish the export there…`);
    try {
      const r = await askApp(app.id, { action: 'export_figure', target: 'latex', project: this.path });
      if (r.message && /^ERROR/.test(r.message)) { toast(r.message.replace(/^ERROR:\s*/, ''), 'error'); return; }
      const figure = (r.summary || '').match(/figure:(\S+)/);
      await this.refreshInfo();
      if (figure) await this.insertFigureText(figure[1]);
      else toast(r.summary || 'Done');
    } catch (e) { toast(e.message, 'error'); }
  }

  // ------------------------------------------------------------------ ribbon
  fillRibbon() {
    const e = () => this.editor;
    const b = (label, iconName, title, fn, opts = {}) => button(label, { icon: iconName, iconOnly: !!opts.iconOnly, kind: 'ghost small', title, onclick: fn });
    const sep = () => h('span', { class: 'sep' });
    put(this.ribbonEl,
      b('Undo', 'undo', 'Undo (Ctrl+Z)', () => { e().focus(); document.execCommand('undo'); }, { iconOnly: true }),
      b('Redo', 'redo', 'Redo (Ctrl+Shift+Z)', () => { e().focus(); document.execCommand('redo'); }, { iconOnly: true }), sep(),
      b('Section', '', 'Insert a heading', (ev) => menu(ev.currentTarget, ['part', 'chapter', 'section', 'subsection', 'subsubsection', 'paragraph'].map((n) =>
        ({ label: n[0].toUpperCase() + n.slice(1), onclick: () => this.snippet(`\\${n}{§¤}\n`) })))), sep(),
      b('Bold', 'bold', 'Bold (Ctrl+B)', () => this.wrap('\\textbf{', '}'), { iconOnly: true }),
      b('Italic', 'italic', 'Italic (Ctrl+I)', () => this.wrap('\\textit{', '}'), { iconOnly: true }),
      b('Underline', 'underline', 'Underline', () => this.wrap('\\underline{', '}'), { iconOnly: true }), sep(),
      b('$x$', '', 'Inline math', () => this.wrap('$', '$')),
      b('\\[x\\]', '', 'Display math (Ctrl+Shift+M)', () => this.wrap('\\[\n  ', '\n\\]')),
      b('Equation', 'sigma', 'Numbered equation', () => this.snippet('\\begin{equation}\n  §¤\n  \\label{eq:}\n\\end{equation}\n'), { iconOnly: true }),
      b('Symbols', 'sparkle', 'Symbols', (ev) => this.symbols(ev.currentTarget), { iconOnly: true }), sep(),
      b('Bulleted list', 'list', 'Bulleted list', () => this.snippet('\\begin{itemize}\n  \\item §¤\n\\end{itemize}\n'), { iconOnly: true }),
      b('Numbered list', 'numbered', 'Numbered list', () => this.snippet('\\begin{enumerate}\n  \\item §¤\n\\end{enumerate}\n'), { iconOnly: true }), sep(),
      b('Figure', 'image', 'Insert a figure (copied into figures/)', () => this.insertFigureFile()),
      b('Table', 'table', 'Insert a table', () => this.insertTable()),
      b('Package', 'plus', 'Add a package to the preamble (\\usepackage); installs it if missing', () => this.addPackageDialog()), sep(),
      b('ref', '', 'Cross-reference', () => this.snippet('\\ref{§}')),
      b('cite', '', 'Citation', () => this.snippet('\\cite{§}')),
      b('link', 'link', 'Hyperlink', () => this.snippet('\\href{§}{¤}')),
      b('Comment', 'comment', 'Comment / uncomment lines (Ctrl+/)', () => { e().focus(); e().toggleComment(); }, { iconOnly: true }),
      h('span', { class: 'grow' }),
      b('Find', 'search', 'Find and replace (Ctrl+F)', () => e().openFind(false), { iconOnly: true }));
  }

  symbols(anchor) {
    const groups = Object.entries(SYMBOLS).map(([group, list]) => h('div', { class: 'sym-group' }, h('div', { class: 'muted small-text' }, group),
      h('div', { class: 'sym-grid' }, list.split(' ').map((cmd) => {
        const name = cmd.replace(/^\\/, '').split('{')[0].split('\\')[0];
        return h('button', { type: 'button', class: 'sym', title: cmd, onclick: () => { box.close(); this.snippet(cmd.includes('{}') ? cmd.replace('{}', '{§}') : cmd + ' '); } },
          GLYPHS[name] || name.slice(0, 4));
      }))));
    const box = popover(anchor, h('div', { class: 'symbols' }, groups), { label: 'Symbols' });
  }

  // text helpers (through the editor, so Ctrl+Z undoes them)
  snippet(text) {
    const ed = this.editor;
    const t = this.tab(this.active);
    if (!t || t.binary) return;
    const ta = ed.ta;
    const sel = ta.value.slice(ta.selectionStart, ta.selectionEnd);
    let body = text.includes('¤') ? text.replace('¤', sel) : text;
    const at = body.indexOf('§');
    body = body.replace('§', '');
    const start = ta.selectionStart;
    ed.insert(body);
    if (at >= 0) ta.setSelectionRange(start + at, start + at);
    ed.cursorMoved();
  }

  wrap(before, after) {
    const ed = this.editor;
    const ta = ed.ta;
    const t = this.tab(this.active);
    if (!t || t.binary) return;
    const s = ta.selectionStart;
    const sel = ta.value.slice(s, ta.selectionEnd);
    ed.insert(before + sel + after);
    if (!sel) ta.setSelectionRange(s + before.length, s + before.length);
  }

  // ------------------------------------------------------------------ files
  // 0.31.6 (asked for): folders open and close (remembered per project; the active file's folders stay open),
  // and the build files (.aux, .log, .synctex.gz …) are hidden unless asked for
  renderTree() {
    const info = this.info;
    const openKey = 'mona-latex-open:' + this.path;
    if (this.openDirsFor !== this.path) { this.openDirs = new Set(load(openKey, true) || []); this.openDirsFor = this.path; }
    const showBuild = load('mona-latex-build-files') === '1';
    const saveOpen = () => store(openKey, [...this.openDirs]);
    if (this.active && this.active.includes('/')) {
      const parts = this.active.split('/');
      for (let i = 1; i < parts.length; i += 1) this.openDirs.add(parts.slice(0, i).join('/'));
    }
    const head = h('div', { class: 'doc-side-head' }, h('strong', { class: 'grow' }, 'FILES'),
      button('New file', { icon: 'plus', iconOnly: true, kind: 'ghost small', onclick: () => this.newFile(false) }),
      button('New folder', { icon: 'folder', iconOnly: true, kind: 'ghost small', onclick: () => this.newFile(true) }),
      button('Upload files into the project', { icon: 'upload', iconOnly: true, kind: 'ghost small', onclick: () => this.upload() }),
      button(showBuild ? 'Hide the build files' : 'Show the build files (.aux, .log …)', { icon: showBuild ? 'eye-off' : 'eye', iconOnly: true, kind: 'ghost small',
        onclick: () => { store('mona-latex-build-files', showBuild ? '0' : '1'); this.renderTree(); } }),
      button('Close every folder', { icon: 'chevron-up', iconOnly: true, kind: 'ghost small', onclick: () => { this.openDirs.clear(); saveOpen(); this.renderTree(); } }));
    const list = h('div', { class: 'doc-files' });
    const byFolder = {};
    const files = info.files.filter((f) => showBuild || !BUILD_FILE.test(f.path) || f.path === info.main);
    for (const f of files) { const dir = f.path.includes('/') ? f.path.slice(0, f.path.lastIndexOf('/')) : ''; (byFolder[dir] ||= []).push(f); }
    const allDirs = (info.folders || []).filter((d) => showBuild || !BUILD_DIRS.test(d));
    const shown = (dir) => {                         // every folder above it is open
      const parts = dir.split('/');
      for (let i = 1; i < parts.length; i += 1) if (!this.openDirs.has(parts.slice(0, i).join('/'))) return false;
      return true;
    };
    const fileRow = (f, depth) => {
      const isMain = f.path === info.main;
      return h('button', { type: 'button', class: 'doc-file' + (f.path === this.active ? ' active' : ''), title: f.path,
        style: { paddingLeft: depth * 14 + 22 + 'px' }, onclick: () => (EDITABLE_PICTURE.test(f.path) ? this.editPicture(f.path) : this.openFile(f.path)),
        oncontextmenu: (e) => { e.preventDefault(); this.fileMenu(e, f.path, false); } },
      icon(/\.tex$/.test(f.path) ? 'tex' : IMAGE.test(f.path) ? 'image' : /\.pdf$/i.test(f.path) ? 'file-pdf' : 'file'),
      h('span', { class: 'grow' }, baseName(f.path)), isMain ? h('span', { class: 'muted small-text' }, 'main') : null,
      button('More', { icon: 'more', iconOnly: true, kind: 'ghost tiny', onclick: (e) => { e.stopPropagation(); this.fileMenu(e, f.path, false); } }));
    };
    const walk = (dir, depth) => {                     // folders first, then files, like a file manager
      const subs = allDirs.filter((d) => (d.includes('/') ? d.slice(0, d.lastIndexOf('/')) : '') === dir)
        .sort((a, b) => baseName(a).localeCompare(baseName(b), undefined, { sensitivity: 'base' }));
      for (const sub of subs) {
        if (!shown(sub)) continue;
        const open = this.openDirs.has(sub);
        const count = files.filter((f) => f.path.startsWith(sub + '/')).length;
        list.append(h('button', { type: 'button', class: 'doc-folder' + (open ? ' open' : ''), 'aria-expanded': String(open), title: sub,
          style: { paddingLeft: depth * 14 + 6 + 'px' },
          onclick: () => { if (open) this.openDirs.delete(sub); else this.openDirs.add(sub); saveOpen(); this.renderTree(); },
          oncontextmenu: (e) => { e.preventDefault(); this.fileMenu(e, sub, true); } },
        icon(open ? 'chevron-down' : 'chevron-right'), icon(open ? 'folder-open' : 'folder'), h('span', { class: 'grow' }, baseName(sub)),
        h('span', { class: 'muted small-text' }, String(count))));
        if (open) walk(sub, depth + 1);
      }
      for (const f of (byFolder[dir] || []).sort((a, b) => baseName(a.path).localeCompare(baseName(b.path), undefined, { sensitivity: 'base' }))) list.append(fileRow(f, depth));
    };
    walk('', 0);
    this.outlineEl = h('div', { class: 'doc-outline' });
    put(this.sideEl, head, list, h('div', { class: 'doc-side-head' }, h('strong', {}, 'OUTLINE')), this.outlineEl);
    this.renderOutline();
  }

  fileMenu(e, path, folder) {
    const anchor = e.currentTarget || e.target;
    menu(anchor, [
      { label: 'New file…', icon: 'plus', onclick: () => this.newFile(false, folder ? path : '') },
      { label: 'New folder…', icon: 'folder', onclick: () => this.newFile(true, folder ? path : '') },
      { label: 'Upload files…', icon: 'upload', onclick: () => this.upload(folder ? path : '') },
      !folder && /\.tex$/.test(path) ? { label: 'Set as main document', onclick: async () => { this.info = await api.patch(`${B}/project`, { path: this.path, main: path }); this.renderTop(); this.renderTree(); this.compile(); } } : null,
      !folder && IMAGE.test(path) || /\.pdf$/i.test(path) && !folder ? { label: 'Insert as figure', icon: 'image', onclick: () => this.insertFigureText(path) } : null,
      !folder && IMAGE.test(path) ? { label: 'Add to a presentation…', icon: 'slides', onclick: () => this.toPresentation(path) } : null,
      !folder && (EDITABLE_PICTURE.test(path) || /\.pdf$/i.test(path)) ? { label: 'Edit the picture…', icon: 'brush', onclick: () => this.editPicture(path) } : null,
      !folder && EDITABLE_PICTURE.test(path) ? { label: 'Show it (no editing)', icon: 'eye', onclick: () => this.openFile(path) } : null,
      '-',
      { label: 'Rename…', icon: 'rename', onclick: () => this.rename(path) },
      !folder ? { label: 'Download', icon: 'download', onclick: () => download({ key: 'l:' + path + Date.now(), url: `${B}/raw${qs({ path: this.path, file: path })}`, name: baseName(path) }) } : null,
      { label: 'Delete', icon: 'trash', danger: true, onclick: () => this.remove(path) },
    ]);
  }

  async newFile(folder, inside = '') {
    const name = await promptDialog(folder ? 'New folder' : 'New file', 'Name (inside the project)', inside ? inside + '/' : (folder ? '' : 'sections/new.tex'));
    if (!name) return;
    try {
      await api.post(`${B}/create`, { path: this.path, file: name, folder });
      await this.refreshInfo();
      if (!folder) this.openFile(name);
    } catch (e) { toast(e.message, 'error'); }
  }

  async upload(folder = '') {
    const files = await pickFiles('', true);
    for (const f of files) {
      try { await api.request('POST', `${B}/upload${qs({ path: this.path, file: (folder ? folder + '/' : '') + f.name })}`, f); }
      catch (e) { toast(e.message, 'error'); }
    }
    if (files.length) { await this.refreshInfo(); toast(`${files.length} file(s) uploaded`); }
  }

  async rename(path) {
    const to = await promptDialog('Rename', 'New name (inside the project)', path);
    if (!to || to === path) return;
    try {
      await api.post(`${B}/rename`, { path: this.path, file: path, to });
      const t = this.tab(path);
      if (t) { t.file = to; if (this.active === path) this.active = to; }
      await this.refreshInfo();
    } catch (e) { toast(e.message, 'error'); }
  }

  async remove(path) {
    if (!await confirmDialog('Delete', `Delete ${path}?`, 'Delete', 'danger')) return;
    try {
      await api.del(`${B}/file${qs({ path: this.path, file: path })}`);
      this.tabs = this.tabs.filter((t) => t.file !== path && !t.file.startsWith(path + '/'));
      if (this.active === path || this.active.startsWith(path + '/')) this.active = this.tabs.length ? this.tabs[0].file : '';
      await this.refreshInfo();
      this.renderEditor();
    } catch (e) { toast(e.message, 'error'); }
  }

  async refreshInfo() {
    try { this.info = await api.get(`${B}/project${qs({ path: this.path })}`); } catch { return; }
    this.renderTree();
    this.renderTop();
  }

  async openFile(file, opts = {}) {
    let t = this.tab(file);
    if (!t) {
      if (BINARY.test(file)) t = { file, binary: true };
      else {
        try {
          const r = await api.get(`${B}/file${qs({ path: this.path, file })}`);
          t = r.binary ? { file, binary: true } : { file, text: r.content, saved: r.content, mtime: r.mtime };
        } catch (e) { toast(e.message, 'error'); return; }
      }
      this.tabs.push(t);
    }
    this.active = file;
    this.renderEditor(opts.line);
    this.renderTree();
    this.reportOpen();
  }

  closeTab(file) {
    const t = this.tab(file);
    if (t && !t.binary && t.text !== t.saved) this.saveFile(t);
    this.tabs = this.tabs.filter((x) => x.file !== file);
    if (this.active === file) this.active = this.tabs.length ? this.tabs[this.tabs.length - 1].file : '';
    this.renderEditor();
  }

  renderTabs() {
    put(this.tabsEl, this.tabs.map((t) => h('div', { class: 'code-tab' + (t.file === this.active ? ' active' : ''), role: 'tab',
      onclick: () => { this.active = t.file; this.renderEditor(); this.reportOpen(); } },
    h('span', {}, baseName(t.file) + (!t.binary && t.text !== t.saved ? ' •' : '')),
    button('Close ' + t.file, { icon: 'close', iconOnly: true, kind: 'ghost tiny', onclick: (e) => { e.stopPropagation(); this.closeTab(t.file); } }))));
  }

  renderEditor(line) {
    this.renderTabs();
    const t = this.tab(this.active);
    if (!t) { put(this.editorHost, h('p', { class: 'muted pad' }, 'Open a file on the left.')); return; }
    if (t.binary) {
      const url = `${B}/raw${qs({ path: this.path, file: t.file })}`;
      const box = h('div', { class: 'doc-binary' });
      put(this.editorHost, box);
      if (IMAGE.test(t.file)) {
        api.request('GET', url, undefined, { raw: true }).then((r) => r.blob()).then((b) => {
          box.append(h('img', { src: URL.createObjectURL(b), alt: t.file, ondblclick: () => this.editPicture(t.file) }), h('div', { class: 'row' },
            EDITABLE_PICTURE.test(t.file) ? button('Edit the picture', { icon: 'brush', kind: 'primary', onclick: () => this.editPicture(t.file) }) : null,
            button('Insert as figure', { icon: 'image', onclick: () => this.insertFigureText(t.file) })));
        }).catch((e) => box.append(h('p', {}, e.message)));
      } else box.append(h('p', { class: 'muted' }, t.file), button('Download', { icon: 'download', onclick: () => download({ key: 'b' + Date.now(), url, name: baseName(t.file) }) }));
      return;
    }
    put(this.editorHost, this.editor.el);
    this.editor.set(t.text, t.file, { line });
    if (this.checker) this.checker.refresh();
    this.applyMarkers();
    this.renderOutline();
  }

  edited(text) {
    const t = this.tab(this.active);
    if (!t || t.binary) return;
    const was = t.text === t.saved;
    t.text = text;
    if (was) this.renderTabs();
    clearTimeout(this.saveTimer);
    if (this.conf().latex_autosave !== false) this.saveTimer = setTimeout(() => this.saveFile(t), 1500);
    clearTimeout(this.outlineTimer);
    this.outlineTimer = setTimeout(() => this.renderOutline(), 500);
    if (this.autoOn()) this.scheduleCompile();
    this.completer.typed();
  }

  async saveFile(t) {
    if (!t || t.binary || t.text === t.saved || t.saving) return true;
    t.saving = true;
    const text = t.text;
    try {
      const r = await api.put(`${B}/file`, { path: this.path, file: t.file, content: text, base_mtime: t.mtime });
      if (r.conflict) {
        t.saving = false;
        const keep = await dialog('Changed elsewhere', h('p', {}, `${t.file} was changed elsewhere (Mona, a sync or another device) while you edited it.`),
          [{ label: 'Load their version', value: () => 'theirs' }, { label: 'Keep mine', kind: 'primary', value: () => 'mine' }]);
        if (keep === 'theirs') { t.text = t.saved = r.content; t.mtime = r.mtime; if (t.file === this.active) this.renderEditor(this.editor.cursor().line); return true; }
        t.mtime = r.mtime;
        return this.saveFile(t);
      }
      t.saved = text;
      t.mtime = r.mtime;
      this.renderTabs();
      return true;
    } catch (e) { toast(e.message, 'error'); return false; } finally { t.saving = false; }
  }

  async saveAll(announce = false) {
    let ok = true;
    for (const t of this.tabs) ok = (await this.saveFile(t)) && ok;
    if (announce && ok) toast('Saved');
    return ok;
  }

  cursorMoved(cur) {
    const words = this.words[this.active];
    const pic = this.pictureOnLine();
    put(this.statusEl, h('span', {}, `${baseName(this.active)} · line ${cur.line}, column ${cur.col}` + (words !== undefined ? ` · ${words} words` : '')),
      pic ? button('Edit ' + baseName(pic), { icon: 'brush', kind: 'ghost tiny status-pic', title: 'Open this figure in the picture editor (or double-click its name)', onclick: () => this.editPicture(pic) }) : null,
      h('span', { class: 'grow' }), this.compileState ? h('span', {}, this.compileState) : null);
    clearTimeout(this.reportTimer);
    this.reportTimer = setTimeout(() => this.reportOpen(), 1200);
  }

  reportOpen() {
    if (!this.path) return;
    const cur = this.editor ? this.editor.cursor() : { line: 0, selection: '' };
    api.put('/api/v1/docs/open/latex', { path: this.path, file: this.active, line: cur.line, selection: cur.selection }).catch(() => {});
  }

  async renderOutline() {
    if (!this.outlineEl) return;
    const t = this.tab(this.active);
    if (!t || t.binary || !/\.tex$/.test(t.file)) { clear(this.outlineEl); return; }
    let r;
    try { r = await api.post(`${B}/outline`, { text: t.text }); } catch { return; }
    this.words[t.file] = r.words;
    put(this.outlineEl, r.outline.map((o) => h('button', { type: 'button', class: 'outline-item', style: { paddingLeft: (Math.max(0, o.level - 1) * 12 + 6) + 'px' },
      onclick: () => this.editor.goto(o.line) }, o.title)));
  }

  editorMenu(e) {
    const sel = this.editor.cursor().selection;
    e.preventDefault();
    const anchor = { getBoundingClientRect: () => new DOMRect(e.clientX, e.clientY, 1, 1), focus: () => this.editor.focus() };
    const pic = this.pictureOnLine();
    menu(anchor, [
      pic ? { label: 'Edit the picture ' + baseName(pic), icon: 'brush', onclick: () => this.editPicture(pic) } : null,
      { label: sel ? 'Ask Mona about this' : 'Ask Mona about this line', icon: 'ai', onclick: () => this.askAbout(sel || this.currentLineText()) },
      { label: 'Toggle comment', hint: 'Ctrl+/', icon: 'comment', onclick: () => this.editor.toggleComment() },
      { label: 'Find and replace', hint: 'Ctrl+H', icon: 'search', onclick: () => this.editor.openFind(true) },
    ]);
  }

  // ------------------------------------------------------------------ 0.32: the picture editor
  projectFiles() { return ((this.info && this.info.files) || []).map((f) => f.path); }

  // the figure named by an \includegraphics on the cursor's line (or near it)
  pictureOnLine() {
    const t = this.tab(this.active);
    if (!t || t.binary || !/\.tex$/i.test(t.file) || !this.editor) return '';
    const line = this.currentLineText();
    const m = /\\include(?:graphics|svg)\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}/.exec(line);
    if (!m) return '';
    const dir = t.file.includes('/') ? t.file.slice(0, t.file.lastIndexOf('/') + 1) : '';
    const main = (this.info && this.tab(this.info.main) && this.tab(this.info.main).text) || t.text;
    return resolveGraphic(m[1].trim(), this.projectFiles(), [...graphicsPaths(main), ...graphicsPaths(t.text), dir].filter((x, i, a) => a.indexOf(x) === i));
  }

  // a double-click on the name of a figure opens it
  pictureUnderCursor(open) {
    const ta = this.editor.ta, v = ta.value, at = ta.selectionStart;
    const start = v.lastIndexOf('\n', at - 1) + 1, end = (v.indexOf('\n', at) + 1 || v.length + 1) - 1;
    const line = v.slice(start, end), col = at - start;
    const m = /\\include(?:graphics|svg)\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}/.exec(line);
    if (!m || col < m.index || col > m.index + m[0].length) return false;
    const pic = this.pictureOnLine();
    if (pic && open) this.editPicture(pic);
    return !!pic;
  }

  async editPicture(file) {
    if (/\.pdf$/i.test(file) && !await confirmDialog('Edit this PDF figure as a picture?', `${baseName(file)} is a PDF: in the picture editor it becomes pixels (at a good resolution), and its shapes cannot be edited as shapes. The original is kept, to go back to.`, 'Edit it', 'primary')) return;
    const recompile = () => { if (this.autoOn()) this.scheduleCompile(400); };
    await openImageEditor({ source: { kind: 'latex', path: this.path, file }, title: baseName(file), onSaved: recompile });
    const t = this.tab(file);
    if (t && t.binary && this.active === file) this.renderEditor();
    this.refreshInfo();
  }

  // the pictures drawn on a page of the PDF, in its coordinates (scale 1): images and included PDF figures
  async pageImages(n) {
    this.imageBoxes ||= new Map();
    const key = (this.pdfStamp || 0) + ':' + n;
    if (this.imageBoxes.has(key)) return this.imageBoxes.get(key);
    const task = (async () => {
      const { pdfjs } = await import('./pdfreader.js');
      const L = await pdfjs(), OPS = L.OPS, page = await this.pdfDoc.getPage(n), vp = page.getViewport({ scale: 1 });
      const list = await page.getOperatorList();
      const mul = (m, k) => [m[0] * k[0] + m[2] * k[1], m[1] * k[0] + m[3] * k[1], m[0] * k[2] + m[2] * k[3], m[1] * k[2] + m[3] * k[3], m[0] * k[4] + m[2] * k[5] + m[4], m[1] * k[4] + m[3] * k[5] + m[5]];
      let ctm = [1, 0, 0, 1, 0, 0];
      const stack = [], out = [];
      const add = (m, bb) => {
        const [x0, y0, x1, y1] = bb || [0, 0, 1, 1];
        const pts = [[x0, y0], [x1, y0], [x0, y1], [x1, y1]].map(([x, y]) => vp.convertToViewportPoint(m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]));
        const xs = pts.map((q) => q[0]), ys = pts.map((q) => q[1]);
        const b = { x: Math.min(...xs), y: Math.min(...ys), w: Math.max(...xs) - Math.min(...xs), h: Math.max(...ys) - Math.min(...ys) };
        if (b.w > 18 && b.h > 18 && b.w < vp.width * 1.01 && b.h < vp.height * 1.01) out.push(b);
      };
      for (let i = 0; i < list.fnArray.length; i += 1) {
        const fn = list.fnArray[i], args = list.argsArray[i];
        if (fn === OPS.save) stack.push(ctm);
        else if (fn === OPS.restore) ctm = stack.pop() || ctm;
        else if (fn === OPS.transform) ctm = mul(ctm, args);
        else if (fn === OPS.paintFormXObjectBegin) { stack.push(ctm); if (args[0]) ctm = mul(ctm, args[0]); if (args[1]) add(ctm, args[1]); }
        else if (fn === OPS.paintFormXObjectEnd) ctm = stack.pop() || ctm;
        else if (fn === OPS.paintImageXObject || fn === OPS.paintInlineImageXObject || fn === OPS.paintImageMaskXObject || fn === OPS.paintImageXObjectRepeat) add(ctm);
      }
      // the innermost first: a picture inside a figure's frame wins
      return out.sort((a, b) => a.w * a.h - b.w * b.h);
    })().catch(() => []);
    this.imageBoxes.set(key, task);
    return task;
  }

  // a click on a picture of the PDF: the \includegraphics that made it, then its file in the editor
  async pictureAtPdf(page, x, y) {
    const boxes = await this.pageImages(page);
    const b = boxes.find((q) => x >= q.x && x <= q.x + q.w && y >= q.y && y <= q.y + q.h);
    if (!b) return null;
    let r;
    try { r = await api.get(`${B}/synctex/inverse${qs({ path: this.path, page, x: (b.x + b.w / 2).toFixed(2), y: (b.y + b.h / 2).toFixed(2) })}`); } catch { return null; }
    if (!r.file) return null;
    let text = (this.tab(r.file) || {}).text;
    if (text === undefined) { try { text = (await api.get(`${B}/file${qs({ path: this.path, file: r.file })}`)).content || ''; } catch { return null; } }
    const dir = r.file.includes('/') ? r.file.slice(0, r.file.lastIndexOf('/') + 1) : '';
    const main = (this.info && this.tab(this.info.main) && this.tab(this.info.main).text) || '';
    const file = graphicsAt(text, r.line, this.projectFiles(), [...graphicsPaths(main), ...graphicsPaths(text), dir]);
    return file ? { file, box: b } : null;
  }

  async hoverPdf(e) {
    const slot = e.target.closest && e.target.closest('.pdf-page');
    if (!slot || !this.scale || !this.pdfDoc) return;
    const r = slot.getBoundingClientRect(), x = (e.clientX - r.left) / this.scale, y = (e.clientY - r.top) / this.scale;
    const boxes = await this.pageImages(Number(slot.dataset.page));
    const b = boxes.find((q) => x >= q.x && x <= q.x + q.w && y >= q.y && y <= q.y + q.h);
    slot.classList.toggle('over-picture', !!b);
    let mark = slot.querySelector('.pdf-picture-mark');
    if (!b) { if (mark) mark.remove(); return; }
    if (!mark) { mark = h('div', { class: 'pdf-picture-mark' }, h('span', {}, icon('brush'), 'Edit the picture')); slot.append(mark); }
    const sc = this.scale;
    Object.assign(mark.style, { left: b.x * sc + 'px', top: b.y * sc + 'px', width: b.w * sc + 'px', height: b.h * sc + 'px' });
  }

  async clickPdf(e) {
    const slot = e.target.closest && e.target.closest('.pdf-page');
    if (!slot || !this.scale || !this.pdfDoc || e.detail > 1) return;
    const r = slot.getBoundingClientRect(), page = Number(slot.dataset.page), x = (e.clientX - r.left) / this.scale, y = (e.clientY - r.top) / this.scale;
    clearTimeout(this.pdfClickTimer);
    this.pdfClickTimer = setTimeout(async () => {               // a double-click is SyncTeX, not this
      const hit = await this.pictureAtPdf(page, x, y);
      if (hit) this.editPicture(hit.file);
    }, 280);
  }

  currentLineText() { const v = this.editor.value; const s = this.editor.ta.selectionStart; return v.slice(v.lastIndexOf('\n', s - 1) + 1, (v.indexOf('\n', s) + 1 || v.length + 1) - 1); }

  // ------------------------------------------------------------------ figures, tables, packages
  async insertFigureFile() {
    const files = await pickFiles('.pdf,.png,.jpg,.jpeg,.svg,.eps,image/*', true);
    for (const f of files) {
      try {
        const r = await api.request('POST', `${B}/figure${qs({ path: this.path, name: f.name })}`, f);
        await this.insertFigureText(r.path);
      } catch (e) { toast(e.message, 'error'); }
    }
    if (files.length) this.refreshInfo();
  }

  async insertFigureText(relative, caption = '') {
    let t = this.tab(this.active);
    if (!t || t.binary || !/\.tex$/.test(t.file)) { if (!this.info.main) return; await this.openFile(this.info.main); t = this.tab(this.active); }
    const ta = this.editor.ta;
    try {
      const r = await api.post(`${B}/figure-text`, { text: t.text, cursor: ta.selectionStart, relative, caption });
      this.replaceText(r.text, r.end);
      toast('Figure inserted: ' + relative);
      if (this.autoOn()) this.scheduleCompile();
    } catch (e) { toast(e.message, 'error'); }
  }

  // replace the whole text in one undo step, keeping what did not change
  replaceText(text, cursorAt = null) {
    const old = this.editor.value;
    let a = 0;
    while (a < old.length && a < text.length && old[a] === text[a]) a += 1;
    let b = 0;
    while (b < old.length - a && b < text.length - a && old[old.length - 1 - b] === text[text.length - 1 - b]) b += 1;
    this.editor.insert(text.slice(a, text.length - b), a, old.length - b);
    if (cursorAt !== null) { this.editor.ta.setSelectionRange(cursorAt, cursorAt); this.editor.reveal(text.slice(0, cursorAt).split('\n').length); }
  }

  async insertTable() {
    const rows = h('input', { type: 'number', min: 1, max: 60, value: 3 });
    const cols = h('input', { type: 'number', min: 1, max: 20, value: 3 });
    const booktabs = h('input', { type: 'checkbox', checked: true });
    const ok = await dialog('Insert table', h('div', { class: 'form' }, h('label', { class: 'field' }, h('span', {}, 'Rows'), rows),
      h('label', { class: 'field' }, h('span', {}, 'Columns'), cols), h('label', { class: 'check' }, booktabs, ' Publication style (booktabs)')),
    [{ label: 'Cancel' }, { label: 'Insert', kind: 'primary', value: () => 'ok' }]);
    if (ok !== 'ok') return;
    try {
      if (booktabs.checked) await this.ensurePackages(['booktabs'], '', false);
      const r = await api.post(`${B}/table`, { rows: +rows.value, cols: +cols.value, booktabs: booktabs.checked });
      this.snippet(r.snippet);
    } catch (e) { toast(e.message, 'error'); }
  }

  // 0.20: type a name, pick the package: it is added to the document and installed where LaTeX looks for it
  async addPackageDialog() {
    const query = h('input', { type: 'search', placeholder: 'Name or what it does, e.g. siunitx, chemical formulas, tikz', 'aria-label': 'Search packages' });
    const options = h('input', { type: 'text', placeholder: 'options (optional), e.g. separate-uncertainty' });
    const list = h('div', { class: 'package-list', role: 'listbox', 'aria-label': 'Packages found' });
    const state = h('div', { class: 'muted small-text' }, 'Type at least two letters.');
    const chosen = new Set();
    let timer = 0;
    let seq = 0;
    const draw = (rows) => {
      put(list, rows.map((p) => {
        const box = h('input', { type: 'checkbox', checked: chosen.has(p.key), onchange: () => { if (box.checked) chosen.add(p.key); else chosen.delete(p.key); } });
        return h('label', { class: 'package-row' }, box, h('span', { class: 'grow' }, h('strong', {}, p.key), ' ', h('span', { class: 'muted' }, p.caption || '')),
          p.installed === true ? h('span', { class: 'badge' }, 'installed') : p.installed === false ? h('span', { class: 'badge warn' }, 'will be installed') : null);
      }));
    };
    const search = async () => {
      const text = query.value.trim();
      if (text.length < 2) { put(list); state.textContent = 'Type at least two letters.'; return; }
      const mine = ++seq;
      state.textContent = 'Searching…';
      try {
        const r = await api.get(`${B}/packages${qs({ search: text })}`);
        if (mine !== seq) return;
        let rows = r.packages || [];
        if (!rows.length && /^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(text)) rows = [{ key: text, caption: 'not in the catalogue: use this name as typed', installed: null }];
        if (rows.length === 1 || (rows[0] && rows[0].key === text.toLowerCase())) chosen.add(rows[0].key);
        state.textContent = rows.length ? 'Tick the packages to add.' : 'Nothing found.';
        draw(rows);
      } catch (e) { state.textContent = e.message; }
    };
    query.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(search, 250); });
    setTimeout(() => query.focus(), 50);
    const ok = await dialog('Packages', h('div', { class: 'form package-dialog' },
      h('label', { class: 'field' }, h('span', {}, 'Find a package'), query), state, list,
      h('label', { class: 'field' }, h('span', {}, 'Options'), options),
      h('p', { class: 'muted small-text' }, 'Each package is added to the preamble of the main document and, when it is missing, installed on the computer where Mona runs.')),
    [{ label: 'Cancel' }, { label: 'Add and install', kind: 'primary', value: () => 'ok' }]);
    if (ok !== 'ok') return;
    const wanted = [...chosen];
    if (!wanted.length && /^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(query.value.trim())) wanted.push(query.value.trim());
    if (!wanted.length) return;
    await this.ensurePackages(wanted, options.value.trim(), false);
    await this.installByName(wanted);
  }

  async installByName(names) {
    this.compileState = `Installing ${names.join(', ')}…`;
    this.renderTop();
    const said = [];
    for (const name of names) {
      try {
        let job = await api.post(`${B}/package`, { name });
        while (job.running) { await new Promise((r) => setTimeout(r, 1200)); job = await api.get(`${B}/install/${job.id}`); }
        said.push(job.message || name);
        if (!job.ok) toast(job.message, 'error');
      } catch (e) { toast(e.message, 'error'); }
    }
    this.compileState = '';
    this.renderTop();
    if (said.length) toast(said[said.length - 1]);
    this.compile();
  }

  async ensurePackages(names, options, install) {
    const main = this.info.main;
    if (!main) return;
    const t = this.tab(main) || (await this.openFile(main, {}), this.tab(main));
    const r = await api.post(`${B}/packages`, { text: t.text, names, options });
    if (r.text !== t.text) {
      if (this.active === main) this.replaceText(r.text);
      else { t.text = r.text; await this.saveFile(t); }
    }
    toast(r.added.length ? 'Added ' + r.added.join(', ') : 'Already in the preamble');
    if (install && r.missing.length) await this.install(r.missing.map((p) => ({ kind: 'missing', file: p + '.sty', package: p })), false);
    else if (this.autoOn()) this.scheduleCompile();
  }

  async installDialog() {
    const name = await promptDialog('Update a LaTeX package', 'Package name, e.g. siunitx');
    if (!name || !name.trim()) return;
    const update = await confirmDialog('Install or update', `Update ${name} if it is installed already? (Cancel: install it)`, 'Update');
    this.install([{ kind: update ? 'outdated' : 'missing', file: update ? '' : name.trim() + '.sty', package: name.trim() }], update);
  }

  async install(packages, update) {
    if (this.installing) return;
    let how = {};
    try { how = await api.get(`${B}/install`); } catch {}
    if (!how.manager) { toast('No LaTeX package manager was found on the computer where Mona runs.', 'error'); return; }
    const names = packages.map((p) => p.package).join(', ');
    if (!await confirmDialog(update ? 'Update package' : 'Install package', `${update ? 'Update' : 'Install'} ${names} with ${how.how}?\n\nThis needs an internet connection and can take a minute.`, update ? 'Update' : 'Install')) return;
    this.installing = true;
    this.sizes.logsOpen = true; this.applySizes();
    this.rawLog = (this.rawLog || '') + `\n----- ${update ? 'Updating' : 'Installing'} ${names} -----\n`;
    this.renderLogs('raw');
    this.compileState = `Installing ${names}…`;
    this.renderTop();
    try {
      let job = await api.post(`${B}/install`, { packages, update });
      while (job.running) { await new Promise((r) => setTimeout(r, 1500)); job = await api.get(`${B}/install/${job.id}`); this.rawLog = this.rawLog.split('\n----- ')[0] + `\n----- ${names} -----\n` + job.lines.join('\n'); this.renderLogs('raw'); }
      this.compileState = job.message.slice(0, 120);
      toast(job.message, job.ok ? '' : 'error');
      if (job.ok) this.compile();
    } catch (e) { toast(e.message, 'error'); } finally { this.installing = false; this.renderTop(); }
  }

  async toPresentation(file) {
    let decks = [];
    try { decks = (await api.get('/api/v1/docs/slides')).decks; } catch {}
    if (!decks.length) { toast('Create a presentation first (Presentations page).', 'error'); return; }
    const sel = h('select', {}, decks.map((d) => h('option', { value: d.path }, d.title)));
    const ok = await dialog('Add to a presentation', h('label', { class: 'field' }, h('span', {}, 'Presentation (a new slide)'), sel),
      [{ label: 'Cancel' }, { label: 'Add', kind: 'primary', value: () => 'ok' }]);
    if (ok !== 'ok') return;
    try {
      const blob = await (await api.request('GET', `${B}/raw${qs({ path: this.path, file })}`, undefined, { raw: true })).blob();
      const { addFigureToDeck } = await import('./slides.js');
      await addFigureToDeck(sel.value, new File([blob], baseName(file)));
      toast('Added on a new slide');
    } catch (e) { toast(e.message, 'error'); }
  }

  // ------------------------------------------------------------------ compiling
  scheduleCompile(ms) {
    clearTimeout(this.compileTimer);
    this.compileTimer = setTimeout(() => this.compile(), ms || Math.max(300, this.conf().latex_autocompile_delay_ms || 1200));
  }

  async compile(clean = false) {
    if (!this.path) return;
    if (!this.info.main) { toast('No .tex file with \\documentclass in this project.', 'error'); return; }
    clearTimeout(this.compileTimer);                      // this compilation is the one that was scheduled
    await this.saveAll();
    if (this.compilingNow) { this.pendingCompile = true; return; }
    this.compilingNow = true;
    this.compileState = 'Compiling…';
    this.info.compiling = true;
    this.renderTop();
    try {
      let r = await api.post(`${B}/compile`, { path: this.path, clean, wait: 25 });
      while (r.compiling) r = await api.get(`${B}/compile${qs({ path: this.path, wait: 25 })}`);
      if (r.result) this.showResult(r.result);
    } catch (e) { toast(e.message, 'error'); } finally {
      this.compilingNow = false;
      this.info.compiling = false;
      this.renderTop();
      if (this.pendingCompile) { this.pendingCompile = false; this.scheduleCompile(); }
    }
  }

  showResult(r) {
    this.info.result = r;
    this.rawLog = r.log || '';
    this.compileState = (r.ok ? 'Compiled' : r.pdf ? 'Compiled with errors' : 'Failed') + ` · ${r.seconds.toFixed ? r.seconds.toFixed(1) : r.seconds} s · ${r.engine}`;
    if (r.pdf) this.loadPdf();
    else if (!r.ok) { put(this.pdfView, h('p', { class: 'muted pad' }, 'No PDF yet — see Logs.' + (/No LaTeX installation/.test(r.log) ? '\n\n' + r.log.slice(0, 400) : ''))); this.sizes.logsOpen = true; this.applySizes(); }
    if ((r.needs || []).length && !this.sizes.logsOpen) { this.sizes.logsOpen = true; this.applySizes(); }
    this.renderLogs();
    this.renderTop();
    this.applyMarkers();
  }

  applyMarkers() {
    const r = this.info && this.info.result;
    const lines = this.editor ? this.editor.hl.children : [];
    for (const n of lines) { n.classList.remove('err', 'warn'); n.removeAttribute('title'); }
    if (!r || !this.active) return;
    const mine = (e) => {
      const name = (e.file || '').replace(/\\/g, '/').replace(/^\.\//, '');
      return name === this.active || (name && this.active.endsWith(name)) || (!name && e.line && this.active === this.info.main);
    };
    for (const e of r.entries || []) {
      if (!e.line || e.level === 'badbox' || !mine(e)) continue;
      const n = lines[e.line - 1];
      if (n) { n.classList.add(e.level === 'error' ? 'err' : 'warn'); n.title = e.message; }
    }
  }

  renderLogs(tab) {
    if (!this.logEl) return;
    this.logTab = tab || this.logTab || 'list';
    const r = this.info && this.info.result;
    const summary = r ? `${r.ok ? 'Compiled' : 'Failed'} in ${Number(r.seconds).toFixed(1)} s · ${r.errors} error(s) · ${r.warnings} warning(s) · ${r.badboxes} bad box(es)` : 'No compilation yet';
    const needs = (r && r.needs) || [];
    const missing = needs.filter((n) => n.kind === 'missing');
    const outdated = needs.filter((n) => n.kind === 'outdated');
    const packages = needs.length ? h('div', { class: 'doc-panel row' },
      h('span', { class: 'grow' }, [missing.length ? 'Not installed: ' + missing.map((n) => n.package).join(', ') : '', outdated.length ? 'Too old: ' + outdated.map((n) => n.package).join(', ') : ''].filter(Boolean).join(' · ')),
      needs.slice(0, 4).map((n) => button(n.label, { kind: 'small', title: n.detail || (n.file ? 'LaTeX could not find ' + n.file : n.package), onclick: () => this.install([n], n.kind === 'outdated') })),
      missing.length > 1 ? button('Install all', { kind: 'small primary', onclick: () => this.install(missing, false) }) : null) : null;
    const list = h('div', { class: 'log-list' }, (r ? r.entries : []).map((e) => h('button', { type: 'button', class: 'log-entry ' + e.level, onclick: () => this.jumpTo(e.file, e.line) },
      h('span', { class: 'log-level' }, { error: 'Error', warning: 'Warning', badbox: 'Box' }[e.level]),
      h('span', { class: 'grow' }, e.message + (e.context ? '   ⟶ ' + e.context : '')), h('span', { class: 'muted small-text' }, e.where))));
    const raw = h('pre', { class: 'log-raw' }, this.rawLog || '');
    put(this.logEl,
      h('div', { class: 'row log-head' }, h('strong', { class: 'grow' }, summary),
        button('Ask Mona to fix', { icon: 'ai', kind: 'small', disabled: !r || (r.ok && !r.errors), onclick: () => this.askFix() }),
        button('Hide', { icon: 'close', iconOnly: true, kind: 'ghost small', onclick: () => this.toggle('logsOpen') })),
      packages,
      h('div', { class: 'seg' }, button('Errors and warnings', { kind: this.logTab === 'list' ? 'small active' : 'small', onclick: () => this.renderLogs('list') }),
        button('Raw log', { kind: this.logTab === 'raw' ? 'small active' : 'small', onclick: () => this.renderLogs('raw') })),
      this.logTab === 'list' ? list : raw);
    if (this.logTab === 'raw') raw.scrollTop = raw.scrollHeight;
  }

  async jumpTo(file, line) {
    let target = '';
    if (file) {
      const rel = file.replace(/\\/g, '/').replace(/^\.\//, '');
      target = (this.info.files.find((f) => f.path === rel || rel.endsWith(f.path)) || {}).path || '';
    }
    target = target || this.active || this.info.main;
    if (target) await this.openFile(target, { line });
    if (line) this.editor.goto(line);
  }

  // ------------------------------------------------------------------ PDF
  renderPdfBar() {
    put(this.pdfBar,
      button('Zoom out', { icon: 'zoom-out', iconOnly: true, kind: 'ghost small', onclick: () => this.setZoom((this.scale || 1) / 1.2) }),
      button('Zoom in', { icon: 'zoom-in', iconOnly: true, kind: 'ghost small', onclick: () => this.setZoom((this.scale || 1) * 1.2) }),
      button('Width', { icon: 'fit', kind: 'ghost small', title: 'Fit the page width', onclick: () => this.setZoom('width') }),
      button('Page', { kind: 'ghost small', title: 'Show the whole page', onclick: () => this.setZoom('page') }),
      this.pageLabel = h('span', { class: 'muted small-text grow' }),
      button('Open the PDF in a new tab', { icon: 'float', iconOnly: true, kind: 'ghost small', onclick: () => this.openPdfTab() }),
      button('Save a copy of the PDF', { icon: 'download', iconOnly: true, kind: 'ghost small', onclick: () => this.downloadPdf() }));
  }

  setZoom(z) { this.zoom = typeof z === 'number' ? Math.max(0.2, Math.min(6, z)) : z; this.renderPdf(); }

  async loadPdf() {
    try {
      const resp = await api.request('GET', `${B}/pdf${qs({ path: this.path })}`, undefined, { raw: true });
      this.pdfBytes = new Uint8Array(await resp.arrayBuffer());
      if (this.pdfDoc) { try { this.pdfDoc.destroy(); } catch {} }
      this.pdfDoc = await openPdf(this.pdfBytes.slice());
      this.pdfStamp = (this.pdfStamp || 0) + 1;
      this.renderPdf();
    } catch (e) { put(this.pdfView, h('p', { class: 'muted pad' }, e.message)); }
  }

  // 0.31.4 (the PDF took long to show): each page is drawn only when it comes near the view, the first one at once;
  // a newer drawing (zoom, resize, recompile) stops the older one
  async renderPdf() {
    const doc = this.pdfDoc;
    if (!doc || !this.sizes.pdfOpen) return;
    const token = (this.pdfToken = (this.pdfToken || 0) + 1);
    const keep = this.pdfView.scrollTop / Math.max(1, this.pdfView.scrollHeight);
    const width = Math.max(200, this.pdfView.clientWidth - 24);
    const height = Math.max(200, this.pdfView.clientHeight - 24);
    const ratio = window.devicePixelRatio || 1;
    const first = await doc.getPage(1);
    if (token !== this.pdfToken) return;
    const base = first.getViewport({ scale: 1 });
    const scale = this.zoom === 'width' ? width / base.width : this.zoom === 'page' ? Math.min(width / base.width, height / base.height) : this.zoom;
    this.scale = scale;
    const slots = [];
    for (let n = 1; n <= doc.numPages; n += 1) {
      const slot = h('div', { class: 'pdf-page', 'data-page': String(n), style: { flex: 'none' } });   // never shrunk to fit
      slot.style.width = Math.floor(base.width * scale) + 'px';      // the size of page 1 until this page is drawn
      slot.style.height = Math.floor(base.height * scale) + 'px';
      slots.push(slot);
    }
    const draw = async (slot) => {
      if (slot.drawn) return;
      slot.drawn = true;
      const page = await doc.getPage(Number(slot.dataset.page));
      if (token !== this.pdfToken) return;
      const vp = page.getViewport({ scale: scale * ratio });
      const canvas = h('canvas', { width: Math.floor(vp.width), height: Math.floor(vp.height) });
      canvas.style.width = Math.floor(vp.width / ratio) + 'px';
      canvas.style.display = 'block';
      slot.style.width = canvas.style.width;
      slot.style.height = Math.floor(vp.height / ratio) + 'px';
      try { await page.render({ canvasContext: canvas.getContext('2d'), viewport: vp }).promise; } catch { slot.drawn = false; return; }
      if (token !== this.pdfToken) return;
      slot.querySelectorAll('canvas').forEach((c) => c.remove());
      slot.prepend(canvas);                       // 0.31.6: the SyncTeX marks on the page stay
    };
    put(this.pdfView, slots);
    this.pdfView.scrollTop = keep * this.pdfView.scrollHeight;
    const near = () => {                                 // the pages in view and one screen around them
      if (token !== this.pdfToken) return;
      const view = this.pdfView;
      const top = view.scrollTop - view.clientHeight, bottom = view.scrollTop + 2 * view.clientHeight;
      const base0 = slots[0] ? slots[0].offsetTop : 0;
      for (const slot of slots) {
        const y = slot.offsetTop - base0;
        if (y + slot.offsetHeight >= top && y <= bottom) draw(slot);
      }
    };
    const update = () => {
      const at = this.pdfView.scrollTop + 40;
      let p = 1;
      slots.forEach((c, i) => { if (c.offsetTop - (slots[0] ? slots[0].offsetTop : 0) <= at) p = i + 1; });
      this.pageLabel.textContent = `${p} / ${slots.length}`;
      clearTimeout(this.nearTimer);
      this.nearTimer = setTimeout(near, 60);
    };
    this.pdfView.onscroll = update;
    near();
    update();
  }

  openPdfTab() {
    if (!this.pdfBytes) { toast('Compile the project first.', 'error'); return; }
    window.open(URL.createObjectURL(new Blob([this.pdfBytes], { type: 'application/pdf' })), '_blank', 'noopener');
  }

  downloadPdf() {
    if (!this.pdfBytes) { toast('Compile the project first.', 'error'); return; }
    saveBlob(new Blob([this.pdfBytes], { type: 'application/pdf' }), this.info.name + '.pdf');
  }

  async downloadZip() {
    await this.saveAll();
    download({ key: 'z' + Date.now(), url: `${B}/zip${qs({ path: this.path })}`, name: this.info.name + '.zip' });
  }

  // ------------------------------------------------------------------ project actions
  async saveAs() {
    await this.saveAll();
    const name = await promptDialog('Save as', 'Project name', this.info.name + ' copy');
    if (!name) return;
    try { const info = await api.post(`${B}/copy`, { path: this.path, name }); await this.openProject(info.path); toast('Saved as ' + info.name); }
    catch (e) { toast(e.message, 'error'); }
  }

  async saveTemplate() {
    await this.saveAll();
    const name = await promptDialog('Save as template', 'Template name', this.info.name);
    if (!name) return;
    const figures = await confirmDialog('Save as template', 'Include the figures of the project?', 'Include');
    try { const r = await api.post(`${B}/template`, { path: this.path, name, include_figures: figures }); toast(`“${name}” is now in the template list.`); this.overview = await api.get(B); void r; }
    catch (e) { toast(e.message, 'error'); }
  }

  async wordCount() {
    await this.saveAll();
    try {
      const r = await api.get(`${B}/words${qs({ path: this.path })}`);
      dialog('Word count', h('div', {}, h('p', {}, h('strong', {}, `About ${r.total} words in the text`)),
        h('ul', {}, r.files.slice(0, 30).map((f) => h('li', {}, `${f.file}: ${f.words}`)))), [{ label: 'OK', kind: 'primary' }]);
    } catch (e) { toast(e.message, 'error'); }
  }

  async editorSettings() {
    const c = this.conf();
    const size = h('input', { type: 'number', min: 7, max: 28, value: c.latex_font_size || 11 });
    const delay = h('input', { type: 'number', min: 300, max: 10000, step: 100, value: c.latex_autocompile_delay_ms || 1200 });
    const wrap = h('input', { type: 'checkbox', checked: c.latex_wrap !== false });
    const autosave = h('input', { type: 'checkbox', checked: c.latex_autosave !== false });
    const author = h('input', { type: 'text', value: c.author || '', placeholder: 'For {{author}} in new projects' });
    const folder = h('input', { type: 'text', value: c.latex_figures_folder || 'figures' });
    const grammar = h('input', { type: 'checkbox', checked: c.latex_grammar !== false });          // 0.31.6
    const language = h('select', {}, [['auto', 'Found by itself'], ['en-GB', 'English (UK)'], ['en-US', 'English (US)'], ['fr', 'French'],
      ['de-CH', 'German (Switzerland)'], ['de-DE', 'German (Germany)'], ['it', 'Italian'], ['es', 'Spanish']].map(([v, l]) =>
      h('option', { value: v, selected: (c.latex_grammar_language || 'auto') === v }, l)));
    const gserver = h('input', { type: 'text', value: c.latex_grammar_server || '', placeholder: 'empty: the public checking service' });
    const ok = await dialog('Editor settings', h('div', { class: 'form' },
      h('label', { class: 'field' }, h('span', {}, 'Font size (pt)'), size), h('label', { class: 'field' }, h('span', {}, 'Auto-compile after (ms)'), delay),
      h('label', { class: 'check' }, wrap, ' Wrap long lines'), h('label', { class: 'check' }, autosave, ' Save automatically while typing'),
      h('label', { class: 'field' }, h('span', {}, 'Author of new projects'), author), h('label', { class: 'field' }, h('span', {}, 'Figures folder'), folder),
      h('label', { class: 'check' }, grammar, ' Underline spelling and grammar mistakes'),
      h('label', { class: 'field' }, h('span', {}, 'Language of the text'), language),
      h('label', { class: 'field' }, h('span', {}, 'Checking server'), gserver),
      h('p', { class: 'muted small-text' }, 'The text of the paragraphs you write (without the LaTeX commands) is sent to the checking server. To keep it on your own computers, run your own checking server and put its address here.')),
    [{ label: 'Cancel' }, { label: 'Save', kind: 'primary', value: () => 'ok' }]);
    if (ok !== 'ok') return;
    await this.setConf({ latex_font_size: +size.value, latex_autocompile_delay_ms: +delay.value, latex_wrap: wrap.checked,
      latex_autosave: autosave.checked, author: author.value, latex_figures_folder: folder.value.trim() || 'figures',
      latex_grammar: grammar.checked, latex_grammar_language: language.value, latex_grammar_server: gserver.value.trim() });
    if (this.checker) { this.checker.off = false; this.checker.cache.clear(); this.checker.refresh(); }
    this.editor.setFontSize(Math.round(+size.value * 1.25));
    this.editor.setWrap(wrap.checked);
  }

  // ------------------------------------------------------------------ sync with an online LaTeX service (Git)
  overleafMenu(anchor) {
    const linked = this.info.overleaf;
    menu(anchor, [
      linked ? { label: 'Push to the online project', icon: 'upload', onclick: () => this.overleaf('push') } : null,
      linked ? { label: 'Pull changes from the online project', icon: 'download', onclick: () => this.overleaf('pull') } : null,
      linked ? { label: 'Open the online project', icon: 'link', onclick: () => this.overleaf('page') } : null,
      linked ? '-' : null,
      { label: linked ? 'Link to another online project…' : 'Link to an online project…', icon: 'link', onclick: () => this.overleafLink() },
      { label: 'Upload a file to an online project…', icon: 'upload', onclick: () => this.overleafUpload() },
      '-',
      { label: 'Sync settings…', icon: 'settings', onclick: () => overleafSettings() },
    ]);
  }

  async overleaf(action, project = '') {
    await this.saveAll();
    if (action === 'page') { const info = await api.get('/api/v1/docs/overleaf'); window.open(`${info.server}/project/${this.info.overleaf}`, '_blank', 'noopener'); return; }
    toast('Syncing…');
    try {
      const r = await api.post('/api/v1/docs/overleaf/run', { path: this.path, action, project });
      toast('Sync: ' + r.result);
      if (action === 'pull') await this.reloadFromDisk(true);
      await this.refreshInfo();
      if (action === 'pull') this.compile();
    } catch (e) { toast(e.message, 'error'); }
  }

  async overleafLink() {
    let info = {};
    try { info = await api.get('/api/v1/docs/overleaf'); } catch {}
    if (!info.token) { toast('Add the Git token of your online LaTeX service first (Sync settings).', 'error'); overleafSettings(); return; }
    const link = await promptDialog('Link to an online project', 'Link or id of the project on your online LaTeX service');
    if (!link) return;
    await this.overleaf('link', link);
    const pull = await confirmDialog('Linked', 'Pull the files of the online project first? (Cancel: push this project there now)', 'Pull');
    this.overleaf(pull ? 'pull' : 'push');
  }

  async overleafUpload() {
    const [file] = await pickFiles();
    if (!file) return;
    const project = await promptDialog('Upload to an online project', 'Link or id of the project', this.info.overleaf || '');
    if (!project) return;
    const folder = await promptDialog('Upload to an online project', 'Folder in that project', 'figures');
    try { await api.request('POST', `/api/v1/docs/overleaf/upload${qs({ project, folder: folder || 'figures', name: file.name })}`, file); toast('Uploaded'); }
    catch (e) { toast(e.message, 'error'); }
  }

  // ------------------------------------------------------------------ Mona
  async startChat() {
    if (!this.chatHost) return;
    if (!this.sizes.chatOpen && !this.chatId) return;      // 0.20: its chat is made when Mona's pane is first opened
    try { if (!this.chatId) this.chatId = (await api.post('/api/v1/docs/chat', { kind: 'latex', path: this.path })).id; }
    catch (e) { put(this.chatHost, h('p', { class: 'muted pad' }, e.message)); return; }
    if (!this.chatView) {
      this.chatView = new ChatView(this.state, { menuButton: () => h('span'), openChat: (id) => { location.hash = '#/chat/' + id; },
        newChat: () => { location.hash = '#/chat'; }, refreshList: () => {}, context: () => this.contextText(), noAutoFocus: true });
    }
    clear(this.chatHost);
    this.chatView.mount(this.chatHost, this.chatId);
  }

  contextText() {
    const cur = this.editor ? this.editor.cursor() : { line: 0, selection: '' };
    const parts = [`[LaTeX page] Project: ${this.path}`, `Open file: ${this.active} (line ${cur.line})`];
    if (cur.selection && cur.selection.trim()) parts.push('Selected:\n```latex\n' + cur.selection.slice(0, 6000) + '\n```');
    if (this.extraContext) { parts.push(this.extraContext); this.extraContext = ''; }
    return parts.join('\n');
  }

  async ask(text, send) {
    if (!this.sizes.chatOpen) this.toggle('chatOpen');
    try { if (!this.chatId) this.chatId = (await api.post('/api/v1/docs/chat', { kind: 'latex', path: this.path })).id; }
    catch (e) { toast(e.message, 'error'); return; }
    this.state.pendingAsk = { chat: this.chatId, text, send };
    await this.startChat();
  }

  askAbout(text) {
    const line = this.editor.cursor().line;
    this.ask(`In my LaTeX project “${this.info.name}”, file ${this.active}, near line ${line}:\n\n\`\`\`latex\n${text.slice(0, 4000)}\n\`\`\`\n\n`, false);
  }

  askFix() {
    const r = this.info.result || {};
    const lines = (r.entries || []).filter((e) => e.level === 'error').slice(0, 8).map((e) => `- ${e.where}: ${e.message}`);
    if (!lines.length) lines.push('No parsed error; end of the log:\n```\n' + (r.log || '').slice(-2500) + '\n```');
    this.ask(`My LaTeX project “${this.info.name}” does not compile (${r.engine || this.info.engine}). Please fix it (read the files first if needed) and tell me what was wrong.\n\n` + lines.join('\n'), true);
  }

  // ------------------------------------------------------------------ live changes (Mona, a sync, another device)
  onEvent(e) {
    if (this.chatView && this.chatHost && this.chatHost.isConnected) this.chatView.onEvent(e);   // 0.32.2: Mona's panel streams live, as in Chats
    if (e.type === 'apps.changed' && this.info) this.renderTop();
    if (e.type !== 'docs.changed' || !this.path || e.path !== this.path) return;
    if (e.compiled) {                                     // finished here or on another device: show its result
      if (!this.compilingNow) api.get(`${B}/compile${qs({ path: this.path })}`).then((r) => { if (r.result) this.showResult(r.result); }).catch(() => {});
      return;
    }
    if (e.by === 'compile') return;
    if (e.open) { this.openFile(e.open); return; }
    if (e.by === 'image') {                               // 0.32: a picture changed in the picture editor (here, Mona, another device)
      const t = this.tab(e.file);
      if (t && t.binary && this.active === e.file) this.renderEditor();
      if (this.autoOn()) this.scheduleCompile(500);
      return;
    }
    clearTimeout(this.reloadTimer);
    this.reloadTimer = setTimeout(() => this.reloadFromDisk(e.by !== 'you'), 300);
  }

  async reloadFromDisk(announce) {
    let info;
    try { info = await api.get(`${B}/project${qs({ path: this.path })}`); } catch { return; }
    const changed = [];
    for (const t of this.tabs) {
      if (t.binary || t.saving) continue;
      const f = info.files.find((x) => x.path === t.file);
      if (!f || Math.abs(f.mtime - (t.mtime || 0)) < 0.001) continue;
      let r;
      try { r = await api.get(`${B}/file${qs({ path: this.path, file: t.file })}`); } catch { continue; }
      if (r.content === t.saved) { t.mtime = r.mtime; continue; }
      if (t.text !== t.saved) continue;                    // unsaved edits here: the save asks which to keep
      t.text = t.saved = r.content;
      t.mtime = r.mtime;
      changed.push(t.file);
      if (t.file === this.active) this.replaceInPlace(r.content);
    }
    this.info = Object.assign(info, { result: this.info.result });
    this.renderTree();
    this.renderTop();
    if (changed.length && announce) toast('Updated: ' + changed.map(baseName).join(', '));
    if (changed.length && this.autoOn()) this.scheduleCompile();
  }

  replaceInPlace(text) {
    const ta = this.editor.ta;
    const pos = ta.selectionStart;
    const scroll = this.editor.el.scrollTop;
    this.editor.set(text, this.active);
    ta.setSelectionRange(Math.min(pos, text.length), Math.min(pos, text.length));
    this.editor.el.scrollTop = scroll;
    this.applyMarkers();
    this.renderOutline();
  }

  onKey(e) {
    const mod = e.ctrlKey || e.metaKey;
    if (!this.path) return false;
    if (mod && e.key === 'Enter') { e.preventDefault(); this.compile(); return true; }
    if (mod && e.key.toLowerCase() === 's') { e.preventDefault(); this.saveAll(true); return true; }
    if (!this.editor || !this.editor.el.contains(document.activeElement)) return false;     // typing elsewhere (Mona)
    if (mod && e.key.toLowerCase() === 'b' && !e.shiftKey) { e.preventDefault(); this.wrap('\\textbf{', '}'); return true; }
    if (mod && e.key.toLowerCase() === 'i' && !e.shiftKey) { e.preventDefault(); this.wrap('\\textit{', '}'); return true; }
    if (mod && e.shiftKey && e.key.toLowerCase() === 'm') { e.preventDefault(); this.wrap('\\[ ', ' \\]'); return true; }
    return false;
  }
}

// ================================================================== completions (commands, environments, labels …)
// 0.31.6 (asked for, like the online editors): the list opens from the first letter after \, the usual commands
// come first with what they write (\begin{itemize} writes the whole list with its \end), Tab or Enter takes one,
// and Enter after a \begin{…} line adds its \end{…} (and the first \item of a list); Enter after an \item starts
// the next \item, and Enter on an empty \item ends the list's items.
const LIST_ENVS = new Set(['itemize', 'enumerate', 'description']);
const ENV = (name, body = '$0', opt = '') => ({ label: `begin{${name}}`, hint: 'environment', snippet: `\\begin{${name}}${opt}\n\t${body}\n\\end{${name}}` });
const SNIPPETS = [
  ENV('itemize', '\\item $0'), ENV('enumerate', '\\item $0'), ENV('description', '\\item[$0] '),
  ENV('figure', '\\centering\n\t\\includegraphics[width=0.8\\linewidth]{$0}\n\t\\caption{}\n\t\\label{fig:}', '[htbp]'),
  ENV('table', '\\centering\n\t\\caption{}\n\t\\label{tab:}\n\t\\begin{tabular}{ll}\n\t\t$0\n\t\\end{tabular}', '[htbp]'),
  ENV('equation', '$0'), ENV('equation*', '$0'), ENV('align', '$0'), ENV('align*', '$0'), ENV('center', '$0'),
  ENV('tabular', '$0 & \\\\', '{ll}'), ENV('minipage', '$0', '{0.48\\linewidth}'), ENV('frame', '\\frametitle{$0}'), ENV('abstract', '$0'),
  ENV('quote', '$0'), ENV('verbatim', '$0'), ENV('subfigure', '\\centering\n\t\\includegraphics[width=\\linewidth]{$0}\n\t\\caption{}', '{0.48\\linewidth}'),
  { label: 'begin', hint: 'environment', snippet: '\\begin{$0}' }, { label: 'end', hint: 'close', snippet: '\\end{$0}' },
  { label: 'item', hint: 'list item', snippet: '\\item $0' },
  ...['section', 'subsection', 'subsubsection', 'chapter', 'paragraph', 'section*', 'subsection*'].map((c) => ({ label: c + '{}', hint: 'heading', snippet: `\\${c}{$0}` })),
  ...['textbf', 'textit', 'emph', 'underline', 'texttt', 'textsc', 'footnote', 'caption', 'label', 'ref', 'eqref', 'cite', 'url',
    'mathrm', 'mathbf', 'mathit', 'mathcal', 'text', 'sqrt', 'vec', 'hat', 'bar', 'overline', 'usepackage', 'input', 'include',
    'vspace', 'hspace', 'si', 'num', 'title', 'author', 'date'].map((c) => ({ label: c + '{}', hint: 'command', snippet: `\\${c}{$0}` })),
  { label: 'frac{}{}', hint: 'fraction', snippet: '\\frac{$0}{}' }, { label: 'SI{}{}', hint: 'value and unit', snippet: '\\SI{$0}{}' },
  { label: 'href{}{}', hint: 'link', snippet: '\\href{$0}{}' }, { label: 'textcolor{}{}', hint: 'colour', snippet: '\\textcolor{$0}{}' },
  { label: 'includegraphics[]{}', hint: 'picture', snippet: '\\includegraphics[width=0.8\\linewidth]{$0}' },
  { label: 'left( \\right)', hint: 'brackets', snippet: '\\left( $0 \\right)' }, { label: 'sum_{}^{}', hint: 'sum', snippet: '\\sum_{$0}^{}' },
  { label: 'int_{}^{}', hint: 'integral', snippet: '\\int_{$0}^{}' },
  ...['centering', 'noindent', 'newline', 'newpage', 'clearpage', 'maketitle', 'tableofcontents', 'hline', 'toprule', 'midrule',
    'bottomrule', 'linewidth', 'textwidth', 'today', 'LaTeX', 'cdot', 'times', 'pm', 'approx', 'infty', 'partial', 'nabla',
    'alpha', 'beta', 'gamma', 'delta', 'epsilon', 'theta', 'lambda', 'mu', 'pi', 'sigma', 'tau', 'phi', 'omega', 'Omega', 'Delta',
    'leq', 'geq', 'neq', 'rightarrow', 'quad', 'qquad', 'ldots', 'dots'].map((c) => ({ label: c, hint: '', snippet: `\\${c}$0` })),
];

class Completer {
  constructor(view) {
    this.view = view;
    this.cache = {};
    this.box = null;
    this.items = [];
    this.index = 0;
    view.editor.el.addEventListener('keydown', (e) => this.key(e), true);
    // 0.31.6: only when the editor has really lost the focus (a moment's blur closed the list while typing)
    view.editor.ta.addEventListener('blur', () => setTimeout(() => { if (document.activeElement !== view.editor.ta) this.hide(); }, 150));
    view.editor.ta.addEventListener('beforeinput', (e) => this.dollar(e));
    view.editor.ta.addEventListener('click', () => this.hide());
  }

  isTex() { const t = this.view.tab(this.view.active); return t && !t.binary && /\.(tex|sty|cls|bib)$/i.test(t.file); }

  context() {
    const ta = this.view.editor.ta;
    const v = ta.value;
    const s = ta.selectionStart;
    const before = v.slice(v.lastIndexOf('\n', s - 1) + 1, s);
    let m = before.match(/\\(cite[a-zA-Z]*|ref|eqref|autoref|cref|Cref|pageref|input|include|includegraphics|begin|end|usepackage)(?:\[[^\]]*\])?\{([^}{]*)$/);
    if (m) {
      const cmd = m[1];
      const kind = cmd.includes('cite') ? 'cite' : /ref$/i.test(cmd) ? 'ref' : /^(begin|end)$/.test(cmd) ? 'env' : cmd === 'usepackage' ? 'package' : 'file';
      return { kind, prefix: m[2].split(',').pop().trim() };
    }
    m = before.match(/\\([A-Za-z@]*)$/);
    if (m) return { kind: 'command', prefix: m[1] };
    return { kind: null, prefix: '' };
  }

  async words(kind) {
    const key = kind + ':' + this.view.path;
    if (!this.cache[key] || ['ref', 'cite', 'file'].includes(kind) && Date.now() - this.cache[key].at > 15000) {
      const texts = this.view.tabs.filter((t) => !t.binary).map((t) => t.text);
      try { this.cache[key] = { at: Date.now(), words: (await api.post(`${B}/complete`, { path: this.view.path, kind, texts: kind === 'command' || kind === 'ref' ? texts : [] })).words }; }
      catch { return []; }
    }
    return this.cache[key].words;
  }

  async typed(force = false) {
    if (!this.isTex()) { this.hide(); return; }
    const ctx = this.context();
    const { kind, prefix } = ctx;
    if (!kind || (kind === 'command' && prefix.length < 1 && !force)) { this.hide(); return; }
    const all = await this.words(kind);
    const now = this.context();                       // still the same place after the answer came
    if (now.kind !== kind || now.prefix !== prefix) return;
    const p = prefix.toLowerCase();
    let items = [];
    if (kind === 'command') {
      const seen = new Set();
      for (const sn of SNIPPETS) if (sn.label.toLowerCase().startsWith(p)) { items.push(sn); seen.add(sn.label.replace(/[{[(].*$/, '')); }
      for (const w of all) if (w.toLowerCase().startsWith(p) && !seen.has(w)) { items.push({ label: w, hint: '' }); seen.add(w); }
    } else items = all.filter((w) => w.toLowerCase().startsWith(p)).map((w) => ({ label: w, hint: '' }));
    items = items.slice(0, 60);
    if (!items.length || (items.length === 1 && items[0].label === prefix && !force)) { this.hide(); return; }
    this.kind = kind;
    this.prefix = prefix;
    this.items = items;
    this.index = 0;
    this.show();
  }

  show() {
    const ed = this.view.editor;
    if (!this.box) { this.box = h('div', { class: 'completions', role: 'listbox' }); ed.inner.append(this.box); }
    put(this.box, this.items.map((it, i) => h('div', { class: 'completion' + (i === this.index ? ' active' : ''), role: 'option',
      'aria-selected': String(i === this.index), onmousedown: (e) => { e.preventDefault(); this.index = i; this.accept(); } },
    h('span', {}, (this.kind === 'command' ? '\\' : '') + it.label), it.hint ? h('span', { class: 'cmp-hint' }, it.hint) : null)));
    const xy = ed.caretXY();                           // 0.31.6: right under the cursor, wrapped lines too
    this.box.hidden = false;
    this.box.style.top = (xy.top + xy.height + 2) + 'px';
    this.box.style.left = Math.max(0, Math.min(xy.left - 8, ed.inner.clientWidth - 290)) + 'px';
    const active = this.box.children[this.index];
    if (active) active.scrollIntoView({ block: 'nearest' });
  }

  hide() { if (this.box) this.box.hidden = true; this.items = []; }

  key(e) {
    if (e.ctrlKey && e.key === ' ') { e.preventDefault(); this.typed(true); return; }
    if (this.items.length && this.box && !this.box.hidden) {
      if (e.key === 'ArrowDown') { e.preventDefault(); e.stopPropagation(); this.index = (this.index + 1) % this.items.length; this.show(); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); e.stopPropagation(); this.index = (this.index - 1 + this.items.length) % this.items.length; this.show(); }
      else if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); e.stopPropagation(); this.accept(); }
      else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); this.hide(); }
      return;
    }
    if (e.key === 'Enter' && !e.shiftKey && !e.ctrlKey && !e.metaKey && !e.altKey && !e.isComposing && this.isTex() && this.smartEnter()) {
      e.preventDefault();
      e.stopPropagation();
    }
  }

  // Enter after \begin{env}: its \end; in a list, the next \item (an empty \item ends the items)
  smartEnter() {
    const ed = this.view.editor;
    const ta = ed.ta;
    const s = ta.selectionStart;
    if (s !== ta.selectionEnd) return false;
    const v = ta.value;
    const lineStart = v.lastIndexOf('\n', s - 1) + 1;
    let lineEnd = v.indexOf('\n', s);
    if (lineEnd < 0) lineEnd = v.length;
    const before = v.slice(lineStart, s);
    const after = v.slice(s, lineEnd);
    const indent = before.match(/^\s*/)[0];
    const unit = '  ';
    let m = before.match(/^\s*\\begin\{([^}]+)\}(\[[^\]]*\]|\{[^}]*\})*\s*$/);
    if (m && !after.trim()) {
      const env = m[1].trim();
      if (!this.closed(v, s, env)) {
        const first = LIST_ENVS.has(env) ? '\\item ' : '';
        ed.insert(`\n${indent}${unit}${first}\n${indent}\\end{${env}}`);
        const at = s + 1 + indent.length + unit.length + first.length;
        ta.setSelectionRange(at, at);
        return true;
      }
      return false;
    }
    m = before.match(/^(\s*)\\item(\[[^\]]*\])?(\s*)(.*)$/);
    if (m && this.inList(v, s)) {
      if (!m[4].trim() && !after.trim()) {                // an empty \item: the items end here
        ed.insert(indent.slice(0, Math.max(0, indent.length - unit.length)), lineStart, lineEnd);
        return true;
      }
      ed.insert(`\n${m[1]}\\item `);
      return true;
    }
    return false;
  }

  closed(v, s, env) {                                   // is the \begin{env} before s already closed below?
    const re = new RegExp('\\\\(begin|end)\\{' + env.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\}', 'g');
    re.lastIndex = s;
    let depth = 1;
    let m;
    while ((m = re.exec(v))) {
      depth += m[1] === 'begin' ? 1 : -1;
      if (depth === 0) return true;
    }
    return false;
  }

  inList(v, s) {                                         // the innermost open environment is a list
    const re = /\\(begin|end)\{([^}]+)\}/g;
    const stack = [];
    let m;
    const text = v.slice(0, s);
    while ((m = re.exec(text))) {
      if (m[1] === 'begin') stack.push(m[2]);
      else if (stack.length && stack[stack.length - 1] === m[2]) stack.pop();
    }
    return stack.length > 0 && LIST_ENVS.has(stack[stack.length - 1]);
  }

  accept() {
    const it = this.items[this.index];
    if (!it) return;
    const kind = this.kind;
    const ed = this.view.editor;
    const ta = ed.ta;
    const s = ta.selectionStart;
    this.hide();
    if (kind === 'command' && it.snippet) {             // writes the whole thing, the cursor where it belongs
      const v = ta.value;
      const from = s - this.prefix.length - 1;
      const lineStart = v.lastIndexOf('\n', from - 1) + 1;
      const indent = v.slice(lineStart, from).match(/^\s*/)[0];
      let end = s;
      while (end < v.length && /[A-Za-z@*]/.test(v[end])) end += 1;   // the rest of a word already there
      const text = it.snippet.replace(/\n/g, '\n' + indent).replace(/\t/g, '  ');
      const at = text.indexOf('$0');
      ed.insert(text.replace('$0', ''), from, end);
      const pos = from + (at < 0 ? text.length : at);
      ta.setSelectionRange(pos, pos);
      if (/\\(begin|ref|eqref|cite|input|includegraphics|usepackage|label)\{\$0/.test(it.snippet) || /\\begin\{\$0/.test(it.snippet)) setTimeout(() => this.typed(true), 0);
      return;
    }
    const word = it.label;
    ed.insert(word, s - this.prefix.length, s);
    let after = ta.selectionStart;
    const v = ta.value;
    if (kind === 'env') {
      const lineStart = v.lastIndexOf('\n', after - 1) + 1;
      if (/\\begin\{[^}]*$/.test(v.slice(lineStart, after))) {
        if (v[after] === '}') after += 1; else ed.insert('}', after, after), after += 1;
        if (!this.closed(ta.value, after, word)) {
          const indent = v.slice(lineStart).match(/^\s*/)[0];
          const first = LIST_ENVS.has(word) ? '\\item ' : '';
          ed.insert(`\n${indent}  ${first}\n${indent}\\end{${word}}`, after, after);
          ta.setSelectionRange(after + indent.length + 3 + first.length, after + indent.length + 3 + first.length);
        } else ta.setSelectionRange(after, after);
      } else if (v[after] === '}') ta.setSelectionRange(after + 1, after + 1);
      return;
    }
    if (kind === 'command' && BRACED.has(word)) {
      ed.insert(word === 'frac' ? '{}{}' : '{}', after, after);
      ta.setSelectionRange(after + 1, after + 1);
      if (['begin', 'ref', 'cite', 'eqref', 'input', 'includegraphics'].includes(word)) setTimeout(() => this.typed(true), 0);
    }
  }

  // $ closes itself, as in SPM Studio's editor
  dollar(e) {
    if (e.inputType !== 'insertText' || e.data !== '$') return;
    const ta = this.view.editor.ta;
    const s = ta.selectionStart;
    const v = ta.value;
    if (s !== ta.selectionEnd || v[s - 1] === '\\') return;
    if (v[s] === '$') { e.preventDefault(); ta.setSelectionRange(s + 1, s + 1); return; }
    const next = v[s];
    if (!next || /\s|[)\]}]/.test(next)) { e.preventDefault(); this.view.editor.insert('$$'); ta.setSelectionRange(s + 1, s + 1); }
  }
}

// ================================================================== sync settings (also from the Presentations page)
export async function overleafSettings() {
  let info = {};
  let conf = {};
  try { info = await api.get('/api/v1/docs/overleaf'); conf = await api.get('/api/v1/docs/settings'); } catch (e) { toast(e.message, 'error'); return; }
  const BUILT_IN = 'https://www.over' + 'leaf.com';        // the address used when none is given (not shown)
  const server = h('input', { type: 'text', value: conf.overleaf_server && conf.overleaf_server !== BUILT_IN ? conf.overleaf_server : '',
    placeholder: 'Address of your online LaTeX service' });
  const gitUrl = h('input', { type: 'text', value: conf.overleaf_git_url || '', placeholder: 'empty: from the server' });
  const token = h('input', { type: 'password', value: '', placeholder: info.token ? 'saved (type to replace)' : 'From the Git integration settings of your account there' });
  const ok = await dialog('Sync settings', h('div', { class: 'form' },
    h('p', { class: 'muted small-text' }, 'Mona pushes and pulls your projects through the Git access of your online LaTeX service. The token is kept in the keyring of the computer where Mona runs, never in a file.'),
    !info.git ? h('p', { class: 'warn-text' }, 'Git is not installed on the computer where Mona runs.') : null,
    h('label', { class: 'field' }, h('span', {}, 'Server'), server), h('label', { class: 'field' }, h('span', {}, 'Git address'), gitUrl),
    h('label', { class: 'field' }, h('span', {}, 'Git token'), token)),
  [info.token ? { label: 'Remove the token', value: () => 'remove' } : null, { label: 'Cancel' }, { label: 'Save', kind: 'primary', value: () => 'ok' }].filter(Boolean));
  if (ok === 'remove') { await api.put('/api/v1/docs/overleaf/token', { token: '' }); toast('Token removed'); return; }
  if (ok !== 'ok') return;
  try {
    await api.patch('/api/v1/docs/settings', Object.assign({ overleaf_git_url: gitUrl.value.trim() }, server.value.trim() ? { overleaf_server: server.value.trim() } : {}));
    if (token.value.trim()) await api.put('/api/v1/docs/overleaf/token', { token: token.value.trim() });
    toast('Saved');
  } catch (e) { toast(e.message, 'error'); }
}
