// 0.21: the abstract editor of the Poster page — a page like a text document: styles (title, authors, affiliation,
// text, caption, references), fonts and sizes, bold / italic / underline / strike, sub- and superscript, colours,
// alignment, line spacing, lists, indents, tables, figures the text flows around, formulas, symbols, links, page
// breaks, find and replace, page setup with a page limit, undo; saved by itself, exported in every usual format,
// and placed on a poster with one button. Mona's pane works in the project folder.
import { api } from './api.js';
import { h, icon, button, clear, toast, notice, menu, dialog, confirmDialog, promptDialog, popover, put } from './ui.js';
import { ChatView } from './chat.js';
import { toHtml } from './formula.js';
import { pickFiles } from './latex.js';
import { formulaFor } from './slides.js';
import { bridge } from './bridge.js';
import { saveAs } from './save.js';
import { ensureFonts, familiesIn, reportFonts, fontList, fontsDialog } from './fonts.js';
import { library } from './assets.js';
import { openImageEditor } from './imageedit.js';

const B = '/api/v1/docs/poster';
const qs = (o) => '?' + new URLSearchParams(o).toString();
const phone = () => window.matchMedia && window.matchMedia('(max-width: 760px), (max-height: 500px) and (orientation: landscape) and (max-width: 1000px)').matches;
const ZOOM = 'mona-abstract-zoom';
const CHAT = 'mona-abstract-chat';
function store(key, value) { try { localStorage.setItem(key, String(value)); } catch {} }
function load(key) { try { return localStorage.getItem(key) || ''; } catch { return ''; } }

// ---- the HTML the page accepts (the twin of documents/richdoc.py: the engine cleans what is saved, too)
const BLOCKS = new Set(['P', 'DIV', 'H1', 'H2', 'H3', 'H4', 'LI', 'BLOCKQUOTE', 'FIGCAPTION', 'TD', 'TH']);
const TAGS = new Set([...BLOCKS, 'SPAN', 'B', 'STRONG', 'I', 'EM', 'U', 'S', 'STRIKE', 'DEL', 'SUB', 'SUP', 'A', 'CODE', 'FONT',
  'BR', 'HR', 'UL', 'OL', 'TABLE', 'THEAD', 'TBODY', 'TFOOT', 'TR', 'COLGROUP', 'COL', 'FIGURE', 'IMG']);
const DROP = new Set(['SCRIPT', 'STYLE', 'IFRAME', 'OBJECT', 'EMBED', 'HEAD', 'TITLE', 'META', 'LINK', 'SVG', 'MATH', 'NOSCRIPT',
  'TEMPLATE', 'FORM', 'INPUT', 'BUTTON', 'SELECT', 'TEXTAREA', 'VIDEO', 'AUDIO', 'CANVAS']);
const STYLE = new Set(['font-family', 'font-size', 'font-weight', 'font-style', 'font-variant', 'text-decoration', 'text-decoration-line',
  'color', 'background-color', 'text-align', 'line-height', 'margin-top', 'margin-bottom', 'margin-left', 'margin-right', 'text-indent',
  'padding-left', 'vertical-align', 'width', 'height', 'list-style-type', 'letter-spacing', 'white-space']);
const PASTE_DROP = new Set(['font-family', 'font-size', 'color', 'background-color', 'line-height', 'margin-top', 'margin-bottom',
  'margin-left', 'margin-right', 'text-indent', 'padding-left', 'width', 'height', 'letter-spacing', 'white-space']);
const ROLES = ['title', 'authors', 'affiliation', 'heading', 'body', 'caption', 'references', 'note'];
const CLASSES = new Set(['ab-fig', 'ab-math', 'ab-pagebreak', 'ab-ph', 'placeholder']);
const BAD = /url\s*\(|expression\s*\(|javascript:|@import|[<>{}\\]/i;

function cleanStyle(text, paste) {
  const keep = [];
  for (const part of String(text || '').split(';')) {
    const i = part.indexOf(':');
    if (i < 0) continue;
    const key = part.slice(0, i).trim().toLowerCase();
    const value = part.slice(i + 1).trim();
    if (!STYLE.has(key) || !value || BAD.test(value) || (paste && PASTE_DROP.has(key))) continue;
    keep.push(`${key}: ${value}`);
  }
  return keep.join('; ');
}

// HTML from a file, an agent or the clipboard → a fragment with only what an abstract may hold.
export function cleanDoc(html, paste = false) {
  const doc = new DOMParser().parseFromString(String(html || ''), 'text/html');
  const out = document.createDocumentFragment();
  const walk = (src, dst) => {
    for (const n of src.childNodes) {
      if (n.nodeType === 3) { dst.append(n.textContent); continue; }
      if (n.nodeType !== 1) continue;
      const tag = n.tagName.toUpperCase();
      if (DROP.has(tag)) continue;
      if (!TAGS.has(tag)) { walk(n, dst); continue; }
      const cls = [...n.classList].filter((c) => CLASSES.has(c));
      if (paste && (tag === 'FIGURE' || tag === 'IMG')) continue;       // pictures come in through Insert, not the clipboard
      let name = tag === 'FONT' ? 'span' : tag.toLowerCase();
      if (paste && (tag === 'DIV' || /^H[1-4]$/.test(tag))) name = 'p';
      const el = document.createElement(name);
      let style = cleanStyle(n.getAttribute('style'), paste);
      if (tag === 'FONT' && !paste) {
        if (n.getAttribute('color')) style += (style ? '; ' : '') + 'color: ' + n.getAttribute('color').replace(/[^#\w(), .%]/g, '');
        if (n.getAttribute('face')) style += (style ? '; ' : '') + 'font-family: ' + n.getAttribute('face').replace(/[^\w ,'"-]/g, '');
      }
      const align = (n.getAttribute('align') || '').toLowerCase();
      if (['left', 'right', 'center', 'justify'].includes(align) && !/text-align/.test(style) && BLOCKS.has(tag)) style += (style ? '; ' : '') + 'text-align: ' + align;
      if (style) el.setAttribute('style', style);
      if (cls.length) el.className = cls.join(' ');
      const role = n.getAttribute('data-role');
      if (ROLES.includes(role) && !paste) el.setAttribute('data-role', role);
      if (tag === 'FIGURE' && ['left', 'right', 'center', 'none'].includes(n.getAttribute('data-wrap'))) el.setAttribute('data-wrap', n.getAttribute('data-wrap'));
      if (tag === 'SPAN' && n.getAttribute('data-latex')) el.setAttribute('data-latex', n.getAttribute('data-latex').slice(0, 4000));
      if (tag === 'IMG') {
        const media = n.getAttribute('data-media') || '';
        const src = n.getAttribute('src') || '';
        if (/^media\/[A-Za-z0-9_\-. ()]+$/.test(media) && !media.includes('..')) el.setAttribute('data-media', media);
        else if (/^data:image\/(png|jpeg|gif|svg\+xml);base64,[A-Za-z0-9+/=\s]+$/.test(src)) el.setAttribute('src', src);
        else continue;
        el.setAttribute('alt', (n.getAttribute('alt') || '').slice(0, 300));
      }
      if (tag === 'A') {
        const href = (n.getAttribute('href') || '').trim();
        if (/^(https?:\/\/|mailto:)/i.test(href)) { el.setAttribute('href', href); el.setAttribute('rel', 'noopener noreferrer'); }
      }
      if (tag === 'TD' || tag === 'TH') for (const k of ['colspan', 'rowspan']) if (/^\d+$/.test(n.getAttribute(k) || '') && +n.getAttribute(k) > 1) el.setAttribute(k, n.getAttribute(k));
      walk(n, el);
      dst.append(el);
    }
  };
  walk(doc.body, out);
  return out;
}

const SYMBOLS = [
  ['Greek', 'αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΦΨΩ'],
  ['Maths', '±×·÷≈≠≤≥≪≫∝∞∂∇∑∏∫√∈∉⊂∪∩∀∃ℏ'],
  ['Arrows and units', '→←↔⇒⇌↑↓°′″Åµ‰‑–—…•©™'],
];
const LINE_SPACINGS = [['1.15', 'Single'], ['1.32', '1.15'], ['1.725', '1.5'], ['2.3', 'Double']];
const COLOURS = ['#000000', '#444444', '#888888', '#C00000', '#E36C09', '#BF9000', '#38761D', '#0B5394', '#1155CC', '#674EA7', '#A64D79', '#FFFFFF'];
const MARKS = ['#FFFF00', '#B6F2A5', '#A5E8F2', '#FFC9E3', '#FFD966', '#D9D9D9'];

export class AbstractEditor {
  constructor(state, hooks) {
    this.state = state;
    this.hooks = hooks;             // menuButton, back(), openPoster(id), overview()
    this.project = '';
    this.doc = null;
    this.undoStack = [];
    this.redoStack = [];
    this.media = new Map();
    this.zoom = +load(ZOOM) || 0;   // 0 = fit the window when it is narrower than the page
    this.chatOpen = load(CHAT) === '1' && !phone();
    document.addEventListener('selectionchange', () => this.onSelection());
    addEventListener('pagehide', () => this.flush());
    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') this.flush(); });
    addEventListener('resize', () => { if (this.page && this.page.isConnected) this.applyZoom(); });
  }

  // ------------------------------------------------------------------ opening
  async mount(container, project) {
    await this.flush();
    this.container = container;
    this.project = project;
    this.overview = await this.hooks.overview();
    this.titleEl = h('h1', {}, 'Abstract');
    this.subEl = h('div', { class: 'sub' });
    this.actionsEl = h('div', { class: 'row doc-actions' });
    const back = button('Back to the project', { icon: 'arrow-left', iconOnly: true, kind: 'ghost back-btn', onclick: async () => { await this.flush(); this.hooks.back(); } });
    const top = h('div', { class: 'topbar' }, this.hooks.menuButton(), back, h('div', { class: 'titles' }, this.titleEl, this.subEl), this.actionsEl);
    this.ribbonEl = h('div', { class: 'doc-ribbon ab-ribbon' });
    this.contextEl = h('div', { class: 'ab-context', hidden: true });
    this.styleEl = h('style', {});
    this.page = h('div', { class: 'ab-page', contenteditable: 'true', spellcheck: 'true', role: 'textbox', 'aria-multiline': 'true', 'aria-label': 'Text of the abstract' });
    this.guides = h('div', { class: 'ab-guides', 'aria-hidden': 'true' });
    this.sheet = h('div', { class: 'ab-sheet' }, this.page, this.guides);
    this.scroller = h('div', { class: 'ab-scroll' }, this.sheet);
    this.statusEl = h('div', { class: 'ab-status' });
    this.chatHost = h('div', { class: 'code-chat-body' });
    this.chatEl = h('aside', { class: 'doc-chat ab-chat' }, this.chatHost);
    // the tools of a figure or a table lie over the top of the page area: showing them does not move the page
    // under the pointer (a second click would land on another paragraph)
    this.bodyEl = h('div', { class: 'ab-body' }, h('div', { class: 'ab-main' }, this.contextEl, this.scroller, this.statusEl), this.chatEl);
    this.root = h('div', { class: 'doc-page ab-editor' }, this.styleEl, top, this.ribbonEl, this.bodyEl);
    container.append(this.root);
    this.bindPage();
    try {
      await this.open();
    } catch (e) {
      put(this.bodyEl, h('div', { class: 'empty' }, h('p', {}, e.message)));
    }
  }

  async open() {
    const r = await api.get(`${B}/abstract${qs({ project: this.project })}`);
    this.info = r.project;
    this.doc = r.abstract;
    this.mtime = r.mtime;
    this.css = r.css;
    this.undoStack = [];
    this.redoStack = [];
    this.dirty = false;
    this.figure = null;
    this.chatId = '';
    this.setHtml(this.doc.html);
    this.applyPage();
    this.renderTop();
    const first = this.page.querySelector('p, h1, h2, h3, h4, li');
    this.range = document.createRange();                  // the tool row shows the first paragraph until you click
    this.range.selectNodeContents(first || this.page);
    this.range.collapse(true);
    this.fillRibbon();
    this.applyChat();
    this.refreshStatus();
    this.reportOpen();
    try { document.execCommand('styleWithCSS', false, true); document.execCommand('defaultParagraphSeparator', false, 'p'); } catch {}
    this.fontKey = '';
    this.loadFonts();
  }

  // 0.22: the fonts of the abstract are those of the computer where Mona runs (fonts.js) — the same files its PDF is
  // made with, so the page and the PDF show the same font and break their lines at the same places. A font that is
  // replaced is named once.
  fontNames() {
    const styles = (this.doc && this.doc.styles) || {};
    const names = [(styles.base || {})['font-family'] || 'Times New Roman'];
    for (const props of Object.values(styles)) if (props && props['font-family']) names.push(props['font-family']);
    names.push('Arial');                                  // the place holder of an empty figure
    return names.concat(familiesIn(this.page ? this.page.innerHTML : (this.doc && this.doc.html) || ''));
  }

  async loadFonts(again = false) {
    if (!this.doc) return [];
    const names = this.fontNames();
    const key = names.join('|');
    if (!again && key === this.fontKey) return this.fontInfos || [];
    this.fontKey = key;
    let infos = [];
    try { infos = await ensureFonts(names); } catch { return []; }
    this.fontInfos = infos;
    if (this.page && this.page.isConnected) this.refreshStatus();      // the page count follows the real widths
    reportFonts(infos);
    return infos;
  }

  setHtml(html) {
    clear(this.page).append(cleanDoc(html));
    if (!this.page.querySelector('p, h1, h2, h3, h4, li, table, figure')) this.page.append(h('p', { 'data-role': 'body' }, h('br')));
    this.hydrate();
  }

  // what the stored HTML does not carry: which parts can be typed in, and the pictures' addresses
  hydrate() {
    for (const fig of this.page.querySelectorAll('figure.ab-fig')) {
      fig.setAttribute('contenteditable', 'false');
      const cap = fig.querySelector('figcaption');
      if (cap) cap.setAttribute('contenteditable', 'true');
      if (!fig.querySelector('img') && !fig.querySelector('.ab-ph')) fig.prepend(h('div', { class: 'ab-ph' }, 'Figure place holder'));
      if (!fig.querySelector('img')) fig.classList.add('placeholder');
      const ph = fig.querySelector('.ab-ph');
      if (ph) ph.title = 'Click to choose the picture';
    }
    for (const el of this.page.querySelectorAll('.ab-math, .ab-pagebreak')) el.setAttribute('contenteditable', 'false');
    for (const img of this.page.querySelectorAll('img[data-media]')) {
      img.draggable = false;
      if (!img.getAttribute('src')) this.mediaUrl(img.getAttribute('data-media')).then((u) => { img.src = u; }).catch(() => { img.alt = 'Missing: ' + img.getAttribute('data-media'); });
    }
    for (const a of this.page.querySelectorAll('a[href]')) a.setAttribute('rel', 'noopener noreferrer');
  }

  // 0.32: a figure in the picture editor; each save goes into its file and the figure here shows it
  async editPicture(img) {
    const src = img.getAttribute('data-media');
    if (!src || /\.(gif|pdf)$/i.test(src)) { if (src) toast('This figure cannot be edited here: replace it with a PNG, JPEG or SVG'); return; }
    const fresh = () => {
      const key = this.project + '|' + src;
      this.media.delete(key);
      for (const im of this.page.querySelectorAll(`img[data-media="${CSS.escape(src)}"]`)) this.mediaUrl(src).then((u) => { im.src = u; }).catch(() => {});
    };
    await openImageEditor({ source: { kind: 'poster', project: this.project, file: src }, title: src.split('/').pop(), onSaved: fresh });
    fresh();
  }

  mediaUrl(src) {
    const key = this.project + '|' + src;
    if (!this.media.has(key)) {
      const p = api.request('GET', `${B}/media${qs({ project: this.project, file: src })}`, undefined, { raw: true }).then((r) => r.blob()).then((b) => URL.createObjectURL(b));
      p.catch(() => this.media.delete(key));
      this.media.set(key, p);
    }
    return this.media.get(key);
  }

  // the HTML to save: no editing marks, no temporary picture addresses
  html() {
    const copy = this.page.cloneNode(true);
    for (const el of copy.querySelectorAll('.ab-handle, .ab-found')) el.replaceWith(...(el.classList.contains('ab-found') ? el.childNodes : []));
    for (const el of copy.querySelectorAll('[contenteditable]')) el.removeAttribute('contenteditable');
    for (const el of copy.querySelectorAll('.selected')) el.classList.remove('selected');
    for (const el of copy.querySelectorAll('[class=""]')) el.removeAttribute('class');
    for (const img of copy.querySelectorAll('img[data-media]')) img.removeAttribute('src');
    for (const el of copy.querySelectorAll('[title]')) el.removeAttribute('title');
    for (const el of copy.querySelectorAll('[draggable], [rel]')) { el.removeAttribute('draggable'); el.removeAttribute('rel'); }
    return copy.innerHTML;
  }

  // ------------------------------------------------------------------ page, zoom, page count
  box() {
    const sizes = (this.overview && this.overview.pages) || { A4: [210, 297] };
    let [w, hh] = sizes[this.doc.page.size] || sizes.A4;
    if (this.doc.page.orientation === 'landscape') [w, hh] = [hh, w];
    return { w, h: hh, m: this.doc.page.margins_mm || [25, 25, 25, 25] };
  }

  applyPage() {
    const b = this.box();
    this.styleEl.textContent = String(this.css || '').replaceAll('{scope}', '.ab-page');
    Object.assign(this.sheet.style, { width: b.w + 'mm', padding: b.m.map((v) => v + 'mm').join(' ') });
    this.applyZoom();
    this.refreshStatus();
  }

  fitZoom() {
    const avail = this.scroller.clientWidth - 24;
    const wide = this.box().w * 96 / 25.4;
    return avail > 0 && avail < wide ? Math.max(0.3, avail / wide) : 1;
  }

  applyZoom() {
    const z = this.zoom || this.fitZoom();
    this.sheet.style.zoom = String(z);
    if (this.zoomEl) this.zoomEl.textContent = Math.round(z * 100) + '%';
  }

  setZoom(z) {
    this.zoom = z ? Math.min(3, Math.max(0.3, Math.round(z * 100) / 100)) : 0;
    store(ZOOM, this.zoom || '');
    this.applyZoom();
  }

  // pages the text fills: its height against the height of a page between the margins (the PDF is the proof)
  pages() {
    const b = this.box();
    const area = Math.max(20, b.h - b.m[0] - b.m[2]);
    const sheet = this.sheet.getBoundingClientRect();
    const text = this.page.getBoundingClientRect();
    if (!sheet.width) return { pages: 1, area, b };
    const mm = text.height / sheet.width * b.w;
    const breaks = this.page.querySelectorAll('.ab-pagebreak').length;
    return { pages: Math.max(1, Math.ceil((mm - 0.6) / area), breaks + 1), area, b };
  }

  refreshStatus() {
    if (!this.doc || !this.page.isConnected) return;
    const { pages, area, b } = this.pages();
    const limit = +this.doc.page_limit || 0;
    this.sheet.style.minHeight = (b.m[0] + b.m[2] + pages * area) + 'mm';
    clear(this.guides);
    for (let k = 1; k < pages; k += 1) {
      this.guides.append(h('div', { class: 'ab-break' + (limit && k >= limit ? ' over' : ''), style: { top: (b.m[0] + k * area) + 'mm' } },
        h('span', {}, `Page ${k + 1}`)));
    }
    if (limit && pages > limit) this.guides.append(h('div', { class: 'ab-over', style: { top: (b.m[0] + limit * area) + 'mm' } }));
    const text = [...this.page.querySelectorAll('p, h1, h2, h3, h4, li, td, th, figcaption')].filter((el) => el.getAttribute('data-role') !== 'note')
      .map((el) => el.textContent).join(' ').replace(/​/g, '');
    const words = (text.match(/\S+/g) || []).length;
    const over = limit && pages > limit;
    const zoomOut = button('Zoom out', { icon: 'zoom-out', iconOnly: true, kind: 'ghost small', onclick: () => this.setZoom((this.zoom || this.fitZoom()) - 0.1) });
    const zoomIn = button('Zoom in', { icon: 'zoom-in', iconOnly: true, kind: 'ghost small', onclick: () => this.setZoom((this.zoom || this.fitZoom()) + 0.1) });
    this.zoomEl = h('button', { type: 'button', class: 'ab-zoom', title: 'Zoom: click to fit the window', onclick: () => this.setZoom(0) }, Math.round((this.zoom || this.fitZoom()) * 100) + '%');
    put(this.statusEl,
      h('span', { class: 'ab-pages' + (over ? ' over' : ''), role: 'status' }, over ? icon('warning') : null,
        `${pages} page${pages > 1 ? 's' : ''}` + (limit ? ` · limit ${limit}` : '') + (over ? ' — shorten the text or the figure' : '')),
      h('span', { class: 'muted' }, `${words} words · ${text.replace(/\s+/g, ' ').trim().length} characters`),
      h('span', { class: 'grow' }), h('span', { class: 'muted ab-saved' }, this.dirty ? 'Saving…' : 'Saved'), zoomOut, this.zoomEl, zoomIn);
  }

  // ------------------------------------------------------------------ top row
  title() { return (this.info && this.info.title) || 'Abstract'; }

  renderTop() {
    this.titleEl.textContent = this.title();
    put(this.subEl, h('span', { class: 'muted small-text' }, 'Abstract' + (this.info && this.info.event ? ' · ' + this.info.event : '')));
    const hasPoster = !!(this.info && this.info.poster);
    put(this.actionsEl,
      button('File', { icon: 'menu', kind: 'tool', title: 'Page setup, templates, import, print', onclick: (e) => this.fileMenu(e.currentTarget) }),
      button('Export', { icon: 'export', kind: 'tool', title: 'Save the abstract as a file: PDF, .docx, .odt, .rtf, HTML, Markdown, LaTeX, text', onclick: (e) => this.exportMenu(e.currentTarget) }),
      button(this.chatOpen ? 'Hide Mona' : 'Ask Mona about this abstract', { icon: 'ai', iconOnly: true, kind: this.chatOpen ? 'ghost active' : 'ghost', onclick: () => this.toggleChat() }),
      h('span', { class: 'sep' }),
      button(hasPoster ? 'Poster' : 'To poster', { icon: 'poster', kind: 'primary', title: hasPoster ? 'Open the poster, or bring it up to date with this abstract'
        : 'Make the poster: title, authors, text and figures of this abstract are placed on it', onclick: (e) => this.posterButton(e.currentTarget) }));
  }

  fileMenu(anchor) {
    menu(anchor, [
      { label: 'Page setup…', icon: 'file', onclick: () => this.pageSetup() },
      { label: 'Document fonts…', icon: 'font', onclick: () => fontsDialog(this.fontNames(), () => this.loadFonts(true)) },
      { label: 'Rename the project…', icon: 'rename', onclick: () => this.rename() },
      '-',
      { label: 'Save as template…', icon: 'template', onclick: () => this.saveTemplate() },
      { label: 'Replace with an imported document…', icon: 'import', onclick: () => this.importInto() },
      '-',
      { label: 'Find and replace…', hint: 'Ctrl+F', icon: 'search', onclick: () => this.find() },
      { label: 'Print…', hint: 'Ctrl+P', icon: 'print', onclick: () => this.print() },
      { label: 'Download the project (.zip)', icon: 'archive', onclick: () => this.downloadProject() },
    ]);
  }

  exportMenu(anchor) {
    const icons = { pdf: 'file-pdf', docx: 'file-doc', odt: 'file-doc', rtf: 'file-doc', html: 'code', md: 'file', tex: 'tex', txt: 'file' };
    menu(anchor, ((this.overview && this.overview.exports) || []).map((x) => ({ label: x.label, icon: icons[x.format] || 'file', onclick: () => this.export(x.format) })));
  }

  // You are asked where to save first (the app's Save dialog, or the browser's), then the file is made and written,
  // and a notice says where it went — or why it did not.
  async export(format) {
    await this.flush();
    const kind = ((this.overview && this.overview.exports) || []).find((x) => x.format === format) || {};
    const archive = (format === 'md' || format === 'tex') && !!this.page.querySelector('figure.ab-fig img[data-media]');
    const stem = (this.info && this.info.export_stem) || (this.title() + ' - abstract');
    let r = null;
    let t = null;
    try {
      const done = await saveAs(archive ? `${stem} (${format}).zip` : `${stem}.${format}`, archive ? 'application/zip' : kind.mime, async () => {
        t = toast('Making the file…');
        r = await api.post(`${B}/export`, { project: this.project, format });
        return { blob: new Blob([Uint8Array.from(atob(r.data), (c) => c.charCodeAt(0))], { type: r.mime }), name: r.name };
      }, { pickFirst: true });
      if (!done.saved || !r) return;
      if (format === 'pdf' && r.page_limit && r.pages > r.page_limit) {
        notice(`The PDF has ${r.pages} pages — the limit is ${r.page_limit}.`, { iconName: 'warning', detail: 'Shorten the text, make the figure smaller, or change the limit in File › Page setup.' });
      }
      for (const w of r.warnings || []) notice('Check the file: something could not be put in it.', { iconName: 'warning', detail: w, seconds: 14 });
      if (format === 'pdf' && r.fonts) reportFonts(r.fonts.fonts || [], 'the PDF shows the same fonts as this page');     // 0.22
    } catch (e) {
      // without a PDF renderer on the engine computer a browser can still print to a PDF file
      if (format === 'pdf' && /PDF renderer/.test(e.message) && !bridge()) { toast('No PDF renderer where Mona runs: choose “Save as PDF” in the print window.'); this.print(); } else toast(e.message, 'error');
    } finally { if (t) t.remove(); }
  }

  async print() {
    if (bridge()) { toast('The app window cannot print a page: export the PDF (Export › PDF) and print that file.'); return; }
    const b = this.box();
    const holder = h('div', { class: 'print-abstract' }, h('div', { class: 'ab-page' }));
    holder.firstChild.innerHTML = this.page.innerHTML;
    for (const el of holder.querySelectorAll('.ab-handle')) el.remove();
    const style = h('style', {}, `@page { size: ${b.w}mm ${b.h}mm; margin: ${b.m.map((v) => v + 'mm').join(' ')}; } ` +
      '@media print { body > *:not(.print-abstract) { display: none !important; } html, body { height: auto !important; overflow: visible !important; background: #fff !important; } .print-abstract { display: block !important; } }');
    document.body.append(style, holder);
    // 0.22: printed once the fonts and the pictures are really there (no fixed wait)
    try {
      await this.loadFonts();
      if (document.fonts && document.fonts.ready) await document.fonts.ready;
      await Promise.all([...holder.querySelectorAll('img')].map((im) => (im.complete ? null : new Promise((res) => { im.onload = res; im.onerror = res; setTimeout(res, 6000); }))));
    } catch { /* print what there is */ }
    const done = () => { window.removeEventListener('afterprint', done); holder.remove(); style.remove(); };
    window.addEventListener('afterprint', done);
    setTimeout(done, 120000);
    window.print();
  }

  async downloadProject() {
    await this.flush();
    try { await saveAs(this.title() + '.zip', 'application/zip', async () => (await api.request('GET', `${B}/zip${qs({ project: this.project })}`, undefined, { raw: true })).blob(), { pickFirst: true }); }
    catch (e) { toast(e.message, 'error'); }
  }

  async rename() {
    const name = await promptDialog('Rename the project', 'Name', this.title());
    if (!name) return;
    try { this.info = await api.patch(`${B}/project`, { project: this.project, title: name }); this.renderTop(); } catch (e) { toast(e.message, 'error'); }
  }

  async saveTemplate() {
    await this.flush();
    const name = await promptDialog('Save as template', 'Template name', this.title());
    if (!name) return;
    try { await api.post(`${B}/template`, { project: this.project, kind: 'abstract', name }); toast(`“${name}” is now in the template list.`); this.hooks.changed(); }
    catch (e) { toast(e.message, 'error'); }
  }

  async importInto() {
    const [file] = await pickFiles('.docx,.html,.htm,.md,.markdown,.txt');
    if (!file) return;
    if (!(await confirmDialog('Replace the abstract', `Replace the text of this abstract with “${file.name}”? Undo (Ctrl+Z) brings the old text back.`, 'Replace'))) return;
    try {
      const made = await api.request('POST', `${B}/import${qs({ name: file.name })}`, file);       // read by the engine into a project of its own …
      const got = await api.get(`${B}/abstract${qs({ project: made.project.id })}`);
      this.record();
      // … its pictures are fetched from there and added to this project, then that project is removed
      const names = [...got.abstract.html.matchAll(/data-media="(media\/[^"]+)"/g)].map((m) => m[1]);
      let html = got.abstract.html;
      for (const src of new Set(names)) {
        const blob = await (await api.request('GET', `${B}/media${qs({ project: made.project.id, file: src })}`, undefined, { raw: true })).blob();
        const added = await api.request('POST', `${B}/media${qs({ project: this.project, name: src.split('/').pop() })}`, blob);
        html = html.replaceAll(`data-media="${src}"`, `data-media="${added.src}"`);
      }
      await api.del(`${B}/project${qs({ project: made.project.id })}`);
      this.doc.page = got.abstract.page;
      this.doc.styles = got.abstract.styles;
      this.setHtml(html);
      await this.restyle();
      this.changed();
    } catch (e) { toast(e.message, 'error'); }
  }

  async pageSetup() {
    const ov = this.overview || {};
    const d = this.doc;
    const base = (d.styles && d.styles.base) || {};
    const size = h('select', {}, Object.keys(ov.pages || { A4: 1 }).map((s) => h('option', { value: s, selected: s === d.page.size }, s)));
    const orient = h('select', {}, [['portrait', 'Portrait'], ['landscape', 'Landscape']].map(([v, l]) => h('option', { value: v, selected: v === d.page.orientation }, l)));
    const m = (d.page.margins_mm || [25, 25, 25, 25]).map((v) => h('input', { type: 'number', min: 0, max: 80, step: 0.5, value: v, class: 'num-box' }));
    const limit = h('input', { type: 'number', min: 0, max: 50, step: 1, value: d.page_limit || 0, class: 'num-box' });
    const font = h('select', {}, (ov.fonts || []).map((f) => h('option', { value: f.name, selected: f.name === (base['font-family'] || 'Times New Roman') }, f.name)));
    const fsize = h('input', { type: 'number', min: 6, max: 36, step: 0.5, value: parseFloat(base['font-size'] || '11'), class: 'num-box' });
    const line = h('select', {}, LINE_SPACINGS.map(([v, l]) => h('option', { value: v, selected: v === String(base['line-height'] || '1.15') }, l)));
    const row = (label, ...els) => h('label', { class: 'field' }, h('span', {}, label), h('div', { class: 'row tight' }, els));
    const ok = await dialog('Page setup', h('div', { class: 'form ab-setup' },
      row('Paper', size, orient),
      row('Margins (mm): top, right, bottom, left', ...m),
      row('Page limit (0 = none)', limit),
      h('h3', {}, 'Text of the whole abstract'),
      row('Font', font), row('Size (pt)', fsize), row('Line spacing', line),
      h('p', { class: 'muted small-text' }, 'The styles (title, authors, caption …) keep their own sizes; a paragraph you formatted yourself keeps its formatting.')),
    [{ label: 'Cancel' }, { label: 'Apply', kind: 'primary', value: () => 'ok' }]);
    if (ok !== 'ok') return;
    this.record();
    d.page = { size: size.value, orientation: orient.value, margins_mm: m.map((el) => Math.max(0, Math.min(80, +el.value || 0))) };
    d.page_limit = Math.max(0, Math.round(+limit.value || 0));
    d.styles = Object.assign({}, d.styles, { base: Object.assign({}, base, { 'font-family': font.value, 'font-size': (+fsize.value || 11) + 'pt', 'line-height': line.value }) });
    await this.restyle();
    this.changed();
  }

  async restyle() {
    try { this.css = (await api.post(`${B}/styles`, { abstract: Object.assign({}, this.doc, { html: '' }) })).css; } catch {}
    this.applyPage();
    this.loadFonts();
  }

  // ------------------------------------------------------------------ abstract → poster
  async posterButton(anchor) {
    await this.flush();
    if (this.info && this.info.poster) {
      menu(anchor, [
        { label: 'Open the poster', icon: 'poster', onclick: () => this.hooks.openPoster(this.project) },
        { label: 'Update the poster from this abstract', icon: 'refresh', onclick: async () => {
          try {
            const r = await api.post(`${B}/sync`, { project: this.project });
            toast(r.changed || r.added ? `Poster updated: ${r.changed} box(es) changed, ${r.added} figure(s) added` : 'The poster is already up to date');
          } catch (e) { toast(e.message, 'error'); }
        } }]);
      return;
    }
    const made = await newPosterDialog(this.overview, true);
    if (!made) return;
    try {
      await api.post(`${B}/poster`, { project: this.project, size: made.size, template: made.template, from_abstract: true });
      this.hooks.openPoster(this.project);
    } catch (e) { toast(e.message, 'error'); }
  }

  // ------------------------------------------------------------------ Mona's pane
  applyChat() {
    this.bodyEl.classList.toggle('no-chat', !this.chatOpen);
    if (this.chatOpen) this.startChat();
    requestAnimationFrame(() => this.applyZoom());
  }

  toggleChat() {
    this.chatOpen = !this.chatOpen;
    store(CHAT, this.chatOpen ? '1' : '');
    this.renderTop();
    this.applyChat();
  }

  async startChat() {
    try { if (!this.chatId) this.chatId = (await api.post('/api/v1/docs/chat', { kind: 'poster', path: this.project })).id; }
    catch (e) { put(this.chatHost, h('p', { class: 'muted pad' }, e.message)); return; }
    if (!this.chatView) {
      this.chatView = new ChatView(this.state, { menuButton: () => h('span'), openChat: (id) => { location.hash = '#/chat/' + id; },
        newChat: () => { location.hash = '#/chat'; }, refreshList: () => {}, context: () => this.contextText(), noAutoFocus: true });
    }
    clear(this.chatHost);
    this.chatView.mount(this.chatHost, this.chatId);
  }

  contextText() {
    const { pages } = this.pages();
    const sel = this.range && !this.range.collapsed ? String(this.range).slice(0, 2000) : '';
    return `The abstract “${this.title()}” is open in the editor (${pages} page(s), limit ${this.doc.page_limit || 'none'}). It is saved in abstract.json of the project.` +
      (sel ? `\nSelected text: ${sel}` : '');
  }

  reportOpen() {
    api.put('/api/v1/docs/open/poster', { path: this.info ? this.info.path : this.project, file: 'abstract.json',
      selection: this.range && !this.range.collapsed ? String(this.range).slice(0, 2000) : '' }).catch(() => {});
  }

  // ------------------------------------------------------------------ saving
  changed() {
    this.dirty = true;
    this.refreshStatus();
    clearTimeout(this.saveTimer);
    this.saveTimer = setTimeout(() => this.save(), 1200);
  }

  async flush() {
    clearTimeout(this.saveTimer);
    if (this.dirty) await this.save();
  }

  async save() {
    if (!this.doc || !this.dirty || this.saving) return;
    this.saving = true;
    const html = this.html();
    try {
      const r = await api.put(`${B}/abstract`, { project: this.project, abstract: Object.assign({}, this.doc, { html }), base_mtime: this.mtime });
      if (r.conflict) {
        const mine = await confirmDialog('The abstract changed elsewhere', 'Mona or another device changed this abstract while you were editing. Keep your version, or load the other one?', 'Keep mine');
        if (mine) {
          const again = await api.put(`${B}/abstract`, { project: this.project, abstract: Object.assign({}, this.doc, { html }) });
          this.mtime = again.mtime;
        } else { this.saving = false; this.dirty = false; await this.open(); return; }
      } else this.mtime = r.mtime;
      this.doc.html = html;
      this.loadFonts();                                     // a font typed or pasted in since the last save
      this.dirty = this.html() !== html;
      if (this.dirty) this.saveTimer = setTimeout(() => this.save(), 1200);
    } catch (e) {
      toast('Not saved: ' + e.message, 'error');
    } finally {
      this.saving = false;
      if (this.page.isConnected) this.refreshStatus();
    }
  }

  onEvent(e) {
    if (this.chatView && this.chatHost && this.chatHost.isConnected) this.chatView.onEvent(e);   // 0.32.2: Mona's panel streams live, as in Chats
    if (e.type !== 'docs.changed' || e.kind !== 'poster' || !this.info || e.path !== this.info.path || e.by === 'you') return;
    if (!this.page || !this.page.isConnected) return;
    clearTimeout(this.reloadTimer);
    this.reloadTimer = setTimeout(async () => {
      if (this.dirty) return;                                // the next save notices the other change and asks
      const top = this.scroller.scrollTop;
      try { await this.open(); this.scroller.scrollTop = top; if (e.by === 'agent') toast('Mona changed the abstract'); } catch {}
    }, 300);
  }

  // ------------------------------------------------------------------ undo
  snapshot() { return { html: this.page.innerHTML, sel: this.selOffsets() }; }

  record() {
    const now = this.page.innerHTML;
    const last = this.undoStack[this.undoStack.length - 1];
    if (last && last.html === now) return;
    this.undoStack.push({ html: now, sel: this.selOffsets(), doc: JSON.stringify({ page: this.doc.page, page_limit: this.doc.page_limit, styles: this.doc.styles }) });
    if (this.undoStack.length > 200) this.undoStack.shift();
    this.redoStack = [];
  }

  async restore(state) {
    this.page.innerHTML = state.html;
    if (state.doc) { Object.assign(this.doc, JSON.parse(state.doc)); await this.restyle(); }
    this.deselectFigure();
    this.setSelOffsets(state.sel);
    this.changed();
  }

  undo() {
    const state = this.undoStack.pop();
    if (!state) return;
    this.redoStack.push(Object.assign(this.snapshot(), { doc: JSON.stringify({ page: this.doc.page, page_limit: this.doc.page_limit, styles: this.doc.styles }) }));
    this.restore(state);
  }

  redo() {
    const state = this.redoStack.pop();
    if (!state) return;
    this.undoStack.push(Object.assign(this.snapshot(), { doc: JSON.stringify({ page: this.doc.page, page_limit: this.doc.page_limit, styles: this.doc.styles }) }));
    this.restore(state);
  }

  // the selection as character offsets in the page's text (it survives replacing the HTML)
  selOffsets() {
    const sel = getSelection();
    if (!sel.rangeCount || !this.page.contains(sel.anchorNode)) return null;
    const r = sel.getRangeAt(0);
    const measure = (node, offset) => { const pre = document.createRange(); pre.selectNodeContents(this.page); pre.setEnd(node, offset); return pre.toString().length; };
    return [measure(r.startContainer, r.startOffset), measure(r.endContainer, r.endOffset)];
  }

  setSelOffsets(offsets) {
    if (!offsets) return;
    const find = (target) => {
      const walker = document.createTreeWalker(this.page, NodeFilter.SHOW_TEXT);
      let seen = 0; let node;
      while ((node = walker.nextNode())) {
        if (seen + node.length >= target) return [node, target - seen];
        seen += node.length;
      }
      return [this.page, this.page.childNodes.length];
    };
    try {
      const r = document.createRange();
      r.setStart(...find(offsets[0]));
      r.setEnd(...find(offsets[1]));
      const sel = getSelection();
      sel.removeAllRanges();
      sel.addRange(r);
    } catch {}
  }

  // ------------------------------------------------------------------ selection helpers
  onSelection() {
    if (!this.page || !this.page.isConnected) return;
    const sel = getSelection();
    if (!sel.rangeCount || !this.page.contains(sel.anchorNode)) return;
    this.range = sel.getRangeAt(0).cloneRange();
    clearTimeout(this.stateTimer);
    this.stateTimer = setTimeout(() => this.reflect(), 60);
  }

  useRange() {
    if (this.page.contains(document.activeElement) || document.activeElement === this.page) return;
    this.page.focus({ preventScroll: true });
    if (this.range) { const sel = getSelection(); sel.removeAllRanges(); sel.addRange(this.range); }
  }

  block(node) {
    let el = node && node.nodeType === 1 ? node : node && node.parentElement;
    while (el && el !== this.page) {
      if (BLOCKS.has(el.tagName) && el.tagName !== 'DIV') return el;
      if (el.tagName === 'DIV' && el.parentElement === this.page) return el;
      el = el.parentElement;
    }
    return null;
  }

  blocks() {
    const r = this.range;
    if (!r) return [];
    const all = [...this.page.querySelectorAll('p, h1, h2, h3, h4, li, figcaption, blockquote')].filter((el) => r.intersectsNode(el) && !el.querySelector('p, li'));
    if (r.collapsed || all.length <= 1) { const one = this.block(r.startContainer); return one ? [one] : all; }
    return all;
  }

  // the top-level element the caret is in (figures, page breaks and tables are put before it)
  topBlock() {
    let el = this.range ? this.range.startContainer : null;
    el = el && el.nodeType === 1 ? el : el && el.parentElement;
    while (el && el.parentElement !== this.page) el = el.parentElement;
    return el && el.parentElement === this.page ? el : this.page.lastElementChild;
  }

  // A selection made with three clicks ends at the start of the next paragraph: typing over it would join the two
  // paragraphs (the title with the authors). The end is put back at the end of the paragraph that was clicked.
  trimSelection() {
    const sel = getSelection();
    if (!sel.rangeCount || sel.isCollapsed) return;
    const r = sel.getRangeAt(0);
    if (!this.page.contains(r.startContainer) || !this.page.contains(r.endContainer)) return;
    let endBlock = this.block(r.endContainer);
    if (r.endContainer === this.page) endBlock = this.page.childNodes[r.endOffset] || null;
    const startBlock = this.block(r.startContainer);
    if (!endBlock || endBlock.nodeType !== 1 || endBlock === startBlock || !startBlock) return;
    const probe = document.createRange();
    probe.selectNodeContents(endBlock);
    try { if (r.endContainer !== this.page) probe.setEnd(r.endContainer, r.endOffset); else probe.collapse(true); } catch { return; }
    if (probe.toString().length) return;
    const all = [...this.page.querySelectorAll('p, h1, h2, h3, h4, li, figcaption, td, th, blockquote')].filter((el) => !el.querySelector('p, li'));
    const at = all.indexOf(endBlock.matches && endBlock.matches('p, h1, h2, h3, h4, li, figcaption, td, th, blockquote') ? endBlock : all.find((el) => endBlock.contains(el)));
    const before = at > 0 ? all[at - 1] : (at < 0 ? all.filter((el) => r.intersectsNode(el)).pop() : null);
    if (!before || !r.intersectsNode(before)) return;
    r.setEnd(before, before.childNodes.length);
    sel.removeAllRanges();
    sel.addRange(r);
    this.range = r.cloneRange();
  }

  exec(command, value = null) {
    this.useRange();
    this.record();
    try { document.execCommand('styleWithCSS', false, true); document.execCommand(command, false, value); } catch {}
    this.changed();
    this.reflect();
  }

  eachBlock(fn) {
    this.useRange();
    const blocks = this.blocks();
    if (!blocks.length) return;
    this.record();
    blocks.forEach(fn);
    this.changed();
    this.reflect();
  }

  // ------------------------------------------------------------------ the tool row
  fillRibbon() {
    const ov = this.overview || {};
    const keep = (el) => { el.addEventListener('mousedown', (e) => e.preventDefault()); return el; };
    const b = (label, ic, title, fn, cmd = '') => { const el = keep(button(label, { icon: ic, iconOnly: true, kind: 'ghost small', title, onclick: fn })); if (cmd) el.dataset.cmd = cmd; return el; };
    const t = (label, ic, title, fn) => keep(button(label, { icon: ic, kind: 'ghost small', title, onclick: fn }));
    const sep = () => h('span', { class: 'sep' });
    this.roleBox = h('select', { class: 'ab-role', title: 'Paragraph style', 'aria-label': 'Paragraph style', onchange: () => this.setRole(this.roleBox.value) },
      (ov.roles || []).map((r) => h('option', { value: r.role }, r.label)));
    this.fontBox = h('select', { class: 'font-box', title: 'Font', 'aria-label': 'Font', onchange: () => this.setFont(this.fontBox.value) },
      h('option', { value: '' }, 'Font'), (ov.fonts || []).map((f) => h('option', { value: f.name }, f.name)));
    const fontBox = this.fontBox;
    fontList().then((list) => {                          // 0.22: every font of the computer where Mona runs
      const known = new Set((ov.fonts || []).map((f) => f.name.toLowerCase()));
      const more = list.filter((f) => !known.has(f.family.toLowerCase()));
      if (more.length && fontBox.isConnected) fontBox.append(h('optgroup', { label: 'Where Mona runs' }, more.map((f) => h('option', { value: f.family }, f.family))));
    });
    this.sizeBox = h('input', { type: 'number', class: 'size-box', min: 5, max: 96, step: 0.5, value: 11, title: 'Font size (pt)', 'aria-label': 'Font size' });
    this.sizeBox.addEventListener('change', () => this.setSize(+this.sizeBox.value));
    this.sizeBox.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); this.setSize(+this.sizeBox.value); this.useRange(); } });
    const swatches = (list, fn, none) => h('div', { class: 'ab-swatches' }, list.map((c) => keep(h('button', { type: 'button', class: 'ab-swatch', title: c, style: { background: c }, onclick: () => fn(c) }))),
      none ? keep(button(none, { kind: 'small', onclick: () => fn('') })) : null);
    // 0.22: the favourites shared with the presentation and poster editors, under the usual colours
    const favourites = (fn) => {
      const box = h('div', { class: 'ab-favourites' });
      const one = (c) => keep(h('button', { type: 'button', class: 'ab-swatch', title: `${c.name}${c.role ? ' · ' + c.role : ''} · ${c.hex}`, 'aria-label': c.name, 'data-colour': c.hex,
        style: { background: c.hex }, onclick: () => fn(c.hex) }));
      library.load().then((data) => {
        const groups = (data.colours || []).filter((g) => g.swatches.length);
        put(box, groups.map((g) => h('div', { class: 'swatch-group' }, h('div', { class: 'swatch-title' }, g.name), h('div', { class: 'ab-swatches' }, g.swatches.map(one)))));
      }).catch(() => {});
      return box;
    };
    put(this.ribbonEl,
      b('Undo', 'undo', 'Undo (Ctrl+Z)', () => this.undo()), b('Redo', 'redo', 'Redo (Ctrl+Y)', () => this.redo()), sep(),
      this.roleBox, this.fontBox,
      keep(button('Smaller', { icon: 'minus', iconOnly: true, kind: 'ghost small', title: 'Smaller text', onclick: () => this.setSize((+this.sizeBox.value || 11) - 1) })),
      this.sizeBox,
      keep(button('Larger', { icon: 'plus', iconOnly: true, kind: 'ghost small', title: 'Larger text', onclick: () => this.setSize((+this.sizeBox.value || 11) + 1) })), sep(),
      b('Bold', 'bold', 'Bold (Ctrl+B)', () => this.exec('bold'), 'bold'), b('Italic', 'italic', 'Italic (Ctrl+I)', () => this.exec('italic'), 'italic'),
      b('Underline', 'underline', 'Underline (Ctrl+U)', () => this.exec('underline'), 'underline'), b('Strike through', 'strike', 'Strike through', () => this.exec('strikeThrough'), 'strikeThrough'),
      b('Subscript', 'subscript', 'Subscript (Ctrl+,)', () => this.exec('subscript'), 'subscript'), b('Superscript', 'superscript', 'Superscript (Ctrl+.)', () => this.exec('superscript'), 'superscript'),
      b('Text colour', 'palette', 'Text colour', (e) => popover(e.currentTarget, h('div', {}, swatches(COLOURS, (c) => this.exec('foreColor', c)), favourites((c) => this.exec('foreColor', c))), { label: 'Text colour' })),
      b('Highlight', 'highlight', 'Highlight colour', (e) => popover(e.currentTarget, swatches(MARKS, (c) => this.highlight(c), 'None'), { label: 'Highlight' })),
      b('Clear formatting', 'clear-format', 'Clear the formatting of the selection', () => this.clearFormat()), sep(),
      b('Align left', 'align-left', 'Align left (Ctrl+Shift+L)', () => this.align('left'), 'left'), b('Centre', 'align-center', 'Centre (Ctrl+Shift+E)', () => this.align('center'), 'center'),
      b('Align right', 'align-right', 'Align right (Ctrl+Shift+R)', () => this.align('right'), 'right'), b('Justify', 'align-justify', 'Justify (Ctrl+Shift+J)', () => this.align('justify'), 'justify'),
      b('Line and paragraph spacing', 'line-spacing', 'Line and paragraph spacing', (e) => this.spacingMenu(e.currentTarget)), sep(),
      b('Bullets', 'list', 'Bulleted list (Ctrl+Shift+8)', () => this.list('ul')), b('Numbering', 'numbered', 'Numbered list (Ctrl+Shift+7)', () => this.list('ol')),
      b('Decrease indent', 'outdent', 'Decrease the indent', () => this.indent(-1)), b('Increase indent', 'indent', 'Increase the indent', () => this.indent(1)), sep(),
      t('Figure', 'image', 'Insert a figure (PNG, JPG, SVG, PDF): the text flows around it', () => this.insertFigure()),
      t('Table', 'table', 'Insert a table', () => this.insertTable()),
      t('Formula', 'sigma', 'Insert a formula written in LaTeX', () => this.formulaDialog()),
      b('Symbol', 'omega', 'Insert a symbol: Greek letters, maths, arrows, units', (e) => this.symbols(e.currentTarget)),
      b('Link', 'link', 'Link (Ctrl+K)', () => this.link()),
      b('More to insert', 'more', 'Line, page break, figure place holder', (e) => menu(e.currentTarget, [
        { label: 'Horizontal line', icon: 'minus', onclick: () => this.insertBlock(h('hr')) },
        { label: 'Page break', icon: 'page-break', onclick: () => this.insertBlock(h('div', { class: 'ab-pagebreak', contenteditable: 'false' })) },
        { label: 'Figure place holder', icon: 'image', onclick: () => this.insertFigure(true) }])), sep(),
      b('Find and replace', 'search', 'Find and replace (Ctrl+F)', () => this.find()));
    this.reflect();
  }

  // what the tool row shows for the place of the caret
  reflect() {
    if (!this.ribbonEl || !this.range || !this.page.isConnected) return;
    const block = this.block(this.range.startContainer);
    const node = this.range.startContainer.nodeType === 1 ? this.range.startContainer : this.range.startContainer.parentElement;
    if (!node || !this.page.contains(node)) return;
    const cs = getComputedStyle(node);
    if (block && this.roleBox) this.roleBox.value = block.getAttribute('data-role') || (block.tagName === 'FIGCAPTION' ? 'caption' : /^H\d$/.test(block.tagName) ? 'heading' : 'body');
    const first = cs.fontFamily.split(',')[0].trim().replace(/^["']|["']$/g, '');
    if (this.fontBox) this.fontBox.value = [...this.fontBox.options].some((o) => o.value === first) ? first : '';
    if (this.sizeBox && document.activeElement !== this.sizeBox) this.sizeBox.value = String(Math.round(parseFloat(cs.fontSize) * 0.75 * 2) / 2);
    for (const el of this.ribbonEl.querySelectorAll('[data-cmd]')) {
      const c = el.dataset.cmd;
      let on = false;
      if (['left', 'center', 'right', 'justify'].includes(c)) on = block ? (getComputedStyle(block).textAlign.replace('start', 'left') === c) : false;
      else { try { on = document.queryCommandState(c); } catch { on = false; } }
      el.classList.toggle('active', !!on);
    }
    this.renderContext();
  }

  // ------------------------------------------------------------------ character and paragraph formatting
  setFont(name) {
    if (!name) return;
    const font = ((this.overview || {}).fonts || []).find((f) => f.name === name);
    this.exec('fontName', font ? font.css : name);
    this.loadFonts();
  }

  setSize(pt) {
    pt = Math.min(96, Math.max(5, Math.round(pt * 2) / 2 || 11));
    this.sizeBox.value = String(pt);
    this.useRange();
    if (!this.range || this.range.collapsed) { this.eachBlock((el) => { el.style.fontSize = pt + 'pt'; }); return; }
    this.record();
    try { document.execCommand('styleWithCSS', false, true); document.execCommand('fontSize', false, '7'); } catch {}
    for (const el of this.page.querySelectorAll('font[size="7"]')) { const span = h('span', { style: { fontSize: pt + 'pt' } }); span.append(...el.childNodes); el.replaceWith(span); }
    for (const el of this.page.querySelectorAll('span, p, li, figcaption, td, th')) if (/xxx-large|-webkit-xxx-large/.test(el.style.fontSize)) el.style.fontSize = pt + 'pt';
    this.changed();
  }

  highlight(color) {
    this.useRange();
    this.record();
    try {
      document.execCommand('styleWithCSS', false, true);
      if (!document.execCommand('hiliteColor', false, color || 'transparent')) document.execCommand('backColor', false, color || 'transparent');
    } catch {}
    this.changed();
  }

  clearFormat() {
    this.useRange();
    this.record();
    try { document.execCommand('removeFormat'); document.execCommand('unlink'); } catch {}
    for (const el of this.blocks()) for (const k of ['fontSize', 'fontFamily', 'fontWeight', 'fontStyle', 'color', 'backgroundColor', 'lineHeight', 'marginTop', 'marginBottom', 'marginLeft', 'textIndent']) el.style[k] = '';
    this.changed();
    this.reflect();
  }

  setRole(role) {
    this.eachBlock((el) => {
      if (el.tagName === 'LI' || el.tagName === 'TD' || el.tagName === 'TH') return;
      el.setAttribute('data-role', role);
      for (const k of ['textAlign', 'fontSize', 'fontWeight', 'fontStyle', 'fontFamily', 'marginTop', 'marginBottom', 'lineHeight']) el.style[k] = '';
      if (!el.getAttribute('style')) el.removeAttribute('style');
    });
  }

  align(value) { this.eachBlock((el) => { el.style.textAlign = value; }); }

  spacingMenu(anchor) {
    const set = (prop, value) => this.eachBlock((el) => { el.style[prop] = value; });
    menu(anchor, [
      ...LINE_SPACINGS.map(([v, l]) => ({ label: 'Line spacing: ' + l, onclick: () => set('lineHeight', v) })),
      '-',
      { label: 'Add space before the paragraph', onclick: () => set('marginTop', '6pt') },
      { label: 'Remove space before the paragraph', onclick: () => set('marginTop', '0pt') },
      { label: 'Add space after the paragraph', onclick: () => set('marginBottom', '6pt') },
      { label: 'Remove space after the paragraph', onclick: () => set('marginBottom', '0pt') },
      '-',
      { label: 'First line indent', onclick: () => set('textIndent', '18pt') },
      { label: 'No first line indent', onclick: () => set('textIndent', '0pt') },
    ]);
  }

  list(kind) {
    this.useRange();
    const caret = this.selOffsets();
    this.exec(kind === 'ol' ? 'insertOrderedList' : 'insertUnorderedList');
    this.tidy();
    this.setSelOffsets(caret);
    this.onSelection();
  }

  // What the browser's own editing leaves behind is put right: a list inside a paragraph, text that is in no
  // paragraph, a paragraph without a style.
  tidy() {
    for (const list of [...this.page.querySelectorAll('p > ul, p > ol')]) {
      const p = list.parentElement;
      p.after(list);
      if (!p.textContent.replace(/\u200b/g, '').trim() && !p.querySelector('img')) p.remove();
    }
    let run = null;
    for (const node of [...this.page.childNodes]) {
      const inline = node.nodeType === 3 ? node.data.trim() !== '' : node.nodeType === 1 && ['SPAN', 'B', 'STRONG', 'I', 'EM', 'U', 'S', 'SUB', 'SUP', 'A', 'BR', 'CODE', 'FONT'].includes(node.tagName);
      if (inline) { if (!run) { run = h('p', { 'data-role': 'body' }); node.before(run); } run.append(node); } else {
        run = null;
        if (node.nodeType === 3) node.remove();
        else if (node.nodeType === 1 && node.tagName === 'DIV' && !node.classList.contains('ab-pagebreak')) { const p = h('p', { 'data-role': 'body' }); if (node.getAttribute('style')) p.setAttribute('style', node.getAttribute('style')); p.append(...node.childNodes); node.replaceWith(p); }
      }
    }
    for (const p of this.page.querySelectorAll(':scope > p:not([data-role])')) p.setAttribute('data-role', 'body');
  }

  caretBlock() {
    const sel = getSelection();
    if (sel.rangeCount && this.page.contains(sel.anchorNode)) return this.block(sel.anchorNode);
    return this.range ? this.block(this.range.startContainer) : null;
  }

  indent(step) {
    const block = this.caretBlock();
    if (block && block.tagName === 'LI') { const caret = this.selOffsets(); this.exec(step > 0 ? 'indent' : 'outdent'); this.tidy(); this.setSelOffsets(caret); return; }
    this.eachBlock((el) => { el.style.marginLeft = Math.max(0, (parseFloat(el.style.marginLeft) || 0) + step * 18) + 'pt'; if (el.style.marginLeft === '0pt') el.style.marginLeft = ''; });
  }

  async link() {
    this.useRange();
    const here = this.range && (this.range.startContainer.nodeType === 1 ? this.range.startContainer : this.range.startContainer.parentElement);
    const old = here ? here.closest('a') : null;
    const url = await promptDialog(old ? 'Edit the link (empty: remove it)' : 'Link', 'Address (https://…)', old ? old.getAttribute('href') : 'https://');
    if (url === null) return;
    const sel = getSelection(); sel.removeAllRanges(); if (this.range) sel.addRange(this.range);
    if (old && !url.trim()) { this.record(); old.replaceWith(...old.childNodes); this.changed(); return; }
    if (!/^(https?:\/\/|mailto:)/i.test(url.trim())) { toast('A link starts with https:// (or mailto:)', 'error'); return; }
    if (old) { this.record(); old.setAttribute('href', url.trim()); this.changed(); return; }
    if (this.range && this.range.collapsed) this.insertHtml(`<a href="${url.trim().replace(/"/g, '%22')}">${url.trim().replace(/[<>&]/g, '')}</a>`);
    else this.exec('createLink', url.trim());
  }

  symbols(anchor) {
    const grid = h('div', { class: 'symbols' }, SYMBOLS.map(([label, chars]) => h('div', {}, h('div', { class: 'home-label' }, label),
      h('div', { class: 'sym-grid' }, [...chars].map((c) => { const el = h('button', { type: 'button', class: 'sym', onclick: () => this.insertText(c) }, c); el.addEventListener('mousedown', (e) => e.preventDefault()); return el; })))));
    popover(anchor, grid, { label: 'Symbols' });
  }

  insertText(text) { this.useRange(); this.record(); try { document.execCommand('insertText', false, text); } catch {} this.changed(); }

  insertHtml(html) { this.useRange(); this.record(); try { document.execCommand('insertHTML', false, html); } catch {} this.tidy(); this.hydrate(); this.changed(); }

  // a block (figure, line, page break, table) goes before the paragraph the caret is in
  insertBlock(el, after = false) {
    this.useRange();
    this.record();
    const at = this.topBlock();
    if (at) at[after ? 'after' : 'before'](el); else this.page.append(el);
    if (el === this.page.lastElementChild) this.page.append(h('p', { 'data-role': 'body' }, h('br')));
    this.hydrate();
    this.changed();
    return el;
  }

  // ------------------------------------------------------------------ figures
  async insertFigure(placeholder = false) {
    const n = this.page.querySelectorAll('figure.ab-fig').length + 1;
    const caption = h('figcaption', { contenteditable: 'true' }, h('b', {}, `Figure ${n}.`), ' Caption of the figure.');
    if (placeholder) { this.insertBlock(h('figure', { class: 'ab-fig placeholder', 'data-wrap': 'left', style: { width: '45%' }, contenteditable: 'false' }, h('div', { class: 'ab-ph' }, 'Figure place holder'), caption)); return; }
    const [file] = await pickFiles('image/*,.pdf');
    if (!file) return;
    const src = await this.upload(file);
    if (!src) return;
    const fig = this.insertBlock(h('figure', { class: 'ab-fig', 'data-wrap': 'left', style: { width: '45%' }, contenteditable: 'false' }, h('img', { 'data-media': src, alt: '' }), caption));
    this.selectFigure(fig);
  }

  async upload(file) {
    const t = toast('Adding the figure…');
    try { return (await api.request('POST', `${B}/media${qs({ project: this.project, name: file.name || 'figure.png' })}`, file)).src; }
    catch (e) { toast(e.message, 'error'); return ''; } finally { t.remove(); }
  }

  async fillFigure(fig) {
    const [file] = await pickFiles('image/*,.pdf');
    if (!file) return;
    const src = await this.upload(file);
    if (!src) return;
    this.record();
    const img = h('img', { 'data-media': src, alt: '' });
    const old = fig.querySelector('img, .ab-ph');
    if (old) old.replaceWith(img); else fig.prepend(img);
    fig.classList.remove('placeholder');
    this.hydrate();
    this.changed();
    this.selectFigure(fig);
  }

  selectFigure(fig) {
    this.deselectFigure();
    this.figure = fig;
    fig.classList.add('selected');
    const handle = h('span', { class: 'ab-handle', contenteditable: 'false', title: 'Drag to resize' });
    handle.addEventListener('pointerdown', (e) => this.resizeFigure(e, fig));
    fig.append(handle);
    this.renderContext();
  }

  deselectFigure() {
    if (!this.page) return;
    for (const el of this.page.querySelectorAll('.ab-handle')) el.remove();
    for (const el of this.page.querySelectorAll('figure.selected')) el.classList.remove('selected');
    this.figure = null;
  }

  resizeFigure(e, fig) {
    e.preventDefault();
    e.stopPropagation();
    this.record();
    const start = e.clientX;
    const page = this.page.getBoundingClientRect().width;
    const from = fig.getBoundingClientRect().width;
    const right = fig.getAttribute('data-wrap') === 'right';
    const move = (ev) => {
      const w = from + (right ? start - ev.clientX : ev.clientX - start);
      fig.style.width = Math.round(Math.min(100, Math.max(10, w / page * 100))) + '%';
      this.renderContext();
    };
    const up = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); this.changed(); };
    addEventListener('pointermove', move);
    addEventListener('pointerup', up);
  }

  figureTools(fig) {
    const keep = (el) => { el.addEventListener('mousedown', (e) => e.preventDefault()); return el; };
    const change = (fn) => { this.record(); fn(); this.changed(); this.renderContext(); };
    const wrap = fig.getAttribute('data-wrap') || 'none';
    const w = (value, label, ic) => keep(button(label, { icon: ic, iconOnly: true, kind: 'ghost small' + (wrap === value ? ' active' : ''), title: label, onclick: () => change(() => fig.setAttribute('data-wrap', value)) }));
    const width = h('input', { type: 'number', class: 'size-box', min: 10, max: 100, step: 5, value: parseInt(fig.style.width, 10) || 45, title: 'Width in % of the text width', 'aria-label': 'Figure width' });
    width.addEventListener('change', () => change(() => { fig.style.width = Math.min(100, Math.max(10, +width.value || 45)) + '%'; }));
    const cap = fig.querySelector('figcaption');
    const move = (dir) => change(() => {
      const other = dir < 0 ? fig.previousElementSibling : fig.nextElementSibling;
      if (other) other[dir < 0 ? 'before' : 'after'](fig);
    });
    return [h('span', { class: 'ab-context-label' }, 'Figure'),
      w('left', 'Text flows on the right (figure on the left)', 'wrap-left'), w('right', 'Text flows on the left (figure on the right)', 'wrap-right'),
      w('center', 'Centred, no text beside it', 'wrap-none'), h('span', { class: 'sep' }),
      h('span', { class: 'muted small-text' }, 'Width'), width, h('span', { class: 'muted small-text' }, '%'), h('span', { class: 'sep' }),
      keep(button('Move up', { icon: 'arrow-up', iconOnly: true, kind: 'ghost small', title: 'Move the figure before the paragraph above', onclick: () => move(-1) })),
      keep(button('Move down', { icon: 'arrow-down', iconOnly: true, kind: 'ghost small', title: 'Move the figure after the paragraph below', onclick: () => move(1) })),
      fig.querySelector('img[data-media]') ? keep(button('Edit the picture', { icon: 'brush', kind: 'ghost small', title: 'Paint, retouch, draw, or sketch for Mona (double-click the figure)', onclick: () => this.editPicture(fig.querySelector('img[data-media]')) })) : null,
      keep(button(fig.querySelector('img') ? 'Replace…' : 'Choose the picture…', { icon: 'image', kind: 'ghost small', onclick: () => this.fillFigure(fig) })),
      keep(button(cap ? 'Remove the caption' : 'Add a caption', { icon: 'text', kind: 'ghost small', onclick: () => change(() => {
        if (cap) cap.remove(); else fig.append(h('figcaption', { contenteditable: 'true' }, h('b', {}, 'Figure.'), ' Caption of the figure.'));
      }) })),
      keep(button('Delete the figure', { icon: 'trash', iconOnly: true, kind: 'ghost small', title: 'Delete the figure', onclick: () => change(() => { fig.remove(); this.figure = null; }) }))];
  }

  // ------------------------------------------------------------------ tables
  async insertTable() {
    const rows = h('input', { type: 'number', min: 1, max: 40, value: 3, class: 'num-box' });
    const cols = h('input', { type: 'number', min: 1, max: 12, value: 3, class: 'num-box' });
    const head = h('input', { type: 'checkbox', checked: true });
    const ok = await dialog('Insert a table', h('div', { class: 'form' }, h('label', { class: 'field' }, h('span', {}, 'Rows'), rows), h('label', { class: 'field' }, h('span', {}, 'Columns'), cols),
      h('label', { class: 'check' }, head, h('span', {}, 'The first row is a header'))), [{ label: 'Cancel' }, { label: 'Insert', kind: 'primary', value: () => 'ok' }]);
    if (ok !== 'ok') return;
    const r = Math.min(40, Math.max(1, +rows.value || 3)); const c = Math.min(12, Math.max(1, +cols.value || 3));
    const table = h('table', { style: { width: '100%' } }, h('tbody', {}, Array.from({ length: r }, (_, i) => h('tr', {}, Array.from({ length: c }, () => h(i === 0 && head.checked ? 'th' : 'td', {}, h('br')))))));
    this.insertBlock(table, true);
    const first = table.querySelector('td, th');
    const range = document.createRange(); range.selectNodeContents(first); range.collapse(true);
    const sel = getSelection(); sel.removeAllRanges(); sel.addRange(range);
  }

  tableTools(cell) {
    const keep = (el) => { el.addEventListener('mousedown', (e) => e.preventDefault()); return el; };
    const row = cell.parentElement;
    const table = cell.closest('table');
    const index = [...row.children].indexOf(cell);
    const change = (fn) => { this.record(); fn(); this.changed(); this.renderContext(); };
    const newRow = () => h('tr', {}, [...row.children].map(() => h('td', {}, h('br'))));
    const each = (fn) => { for (const r of table.querySelectorAll('tr')) fn(r); };
    const t = (label, fn, ic = '') => keep(button(label, { icon: ic, kind: 'ghost small', onclick: () => change(fn) }));
    return [h('span', { class: 'ab-context-label' }, 'Table'),
      t('Row above', () => row.before(newRow())), t('Row below', () => row.after(newRow())),
      t('Column left', () => each((r) => { const c = r.children[Math.min(index, r.children.length - 1)]; if (c) c.before(h(c.tagName.toLowerCase(), {}, h('br'))); })),
      t('Column right', () => each((r) => { const c = r.children[Math.min(index, r.children.length - 1)]; if (c) c.after(h(c.tagName.toLowerCase(), {}, h('br'))); })),
      h('span', { class: 'sep' }),
      t('Delete row', () => { if (table.querySelectorAll('tr').length > 1) row.remove(); else table.remove(); }),
      t('Delete column', () => { if (row.children.length > 1) each((r) => { if (r.children[index]) r.children[index].remove(); }); else table.remove(); }),
      t('Delete table', () => table.remove(), 'trash')];
  }

  renderContext() {
    if (!this.contextEl) return;
    let tools = null;
    if (this.figure && this.figure.isConnected) tools = this.figureTools(this.figure);
    else if (this.range) {
      const node = this.range.startContainer.nodeType === 1 ? this.range.startContainer : this.range.startContainer.parentElement;
      const cell = node && node.closest ? node.closest('td, th') : null;
      if (cell && this.page.contains(cell)) tools = this.tableTools(cell);
    }
    this.contextEl.hidden = !tools;
    if (tools) put(this.contextEl, tools);
    else clear(this.contextEl);
  }

  // ------------------------------------------------------------------ formulas
  async formulaDialog(span = null) {
    this.useRange();
    const source = h('textarea', { class: 'mono', rows: 4, placeholder: 'E = mc^2   or   \\frac{\\partial \\psi}{\\partial t}' }, span ? span.getAttribute('data-latex') : '');
    const preview = h('div', { class: 'ab-formula-preview' });
    let last = null;
    const node = this.range && (this.range.startContainer.nodeType === 1 ? this.range.startContainer : this.range.startContainer.parentElement);
    const sizePt = node && this.page.contains(node) ? parseFloat(getComputedStyle(node).fontSize) * 0.75 : 11;
    const tex = (s) => (/^\s*(\$|\\\(|\\\[|\\begin)/.test(s) ? s : `$${s}$`);
    const draw = async () => {
      const text = source.value.trim();
      if (!text) { clear(preview); last = null; return; }
      let r = await formulaFor(tex(text), '#000000', 400, 'left', '');
      if (r.url) r = await cropFormula(r);
      if (text !== source.value.trim()) return;
      last = r;
      if (r.url) put(preview, h('img', { src: r.url, alt: text, style: { width: (r.w * 1.6) + 'px' } }));
      else if (r.noTex) put(preview, h('span', { html: toHtml(tex(text)) }), h('div', { class: 'muted small-text' }, 'LaTeX is not installed where Mona runs: the formula is shown in a simpler way.'));
      else put(preview, h('div', { class: 'muted small-text' }, 'LaTeX: ' + (r.error || 'error')));
    };
    let timer = 0;
    source.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(draw, 350); });
    draw();
    const ok = await dialog(span ? 'Edit the formula' : 'Insert a formula', h('div', { class: 'form' }, h('label', { class: 'field' }, h('span', {}, 'LaTeX'), source), preview),
      [{ label: 'Cancel' }, { label: span ? 'Apply' : 'Insert', kind: 'primary', value: async () => {
        clearTimeout(timer);
        await draw();
        if (last && !last.url && !last.noTex) { toast('LaTeX could not draw this formula: ' + (last.error || 'error'), 'error'); return false; }
        return 'ok';
      } }]);
    if (ok !== 'ok' || !source.value.trim()) return;
    const text = source.value.trim();
    const made = h('span', { class: 'ab-math', 'data-latex': text, contenteditable: 'false' });
    if (last && last.url) made.append(h('img', { src: last.url, alt: text, style: { width: (Math.round(last.w * sizePt / 10 * 10) / 10) + 'pt' } }));
    else made.innerHTML = toHtml(tex(text));
    this.record();
    if (span) span.replaceWith(made);
    else {
      const sel = getSelection(); sel.removeAllRanges(); if (this.range) sel.addRange(this.range);
      const r = this.range || document.createRange();
      if (!this.range) { r.selectNodeContents(this.page); r.collapse(false); }
      r.deleteContents();
      r.insertNode(made);
      r.setStartAfter(made); r.collapse(true);
      sel.removeAllRanges(); sel.addRange(r);
    }
    this.changed();
  }

  // ------------------------------------------------------------------ find and replace
  find() {
    if (this.findBar && this.findBar.isConnected) { this.findBar.querySelector('input').focus(); return; }
    const what = h('input', { type: 'search', placeholder: 'Find', 'aria-label': 'Find' });
    const by = h('input', { type: 'text', placeholder: 'Replace with', 'aria-label': 'Replace with' });
    const count = h('span', { class: 'muted small-text' });
    const cased = h('input', { type: 'checkbox' });
    const matches = () => {
      const needle = cased.checked ? what.value : what.value.toLowerCase();
      const out = [];
      if (!needle) return out;
      const walker = document.createTreeWalker(this.page, NodeFilter.SHOW_TEXT);
      let node;
      while ((node = walker.nextNode())) {
        const hay = cased.checked ? node.data : node.data.toLowerCase();
        let i = hay.indexOf(needle);
        while (i >= 0) { out.push([node, i]); i = hay.indexOf(needle, i + needle.length); }
      }
      return out;
    };
    let at = -1;
    const show = (step) => {
      const list = matches();
      count.textContent = list.length ? '' : (what.value ? 'Not found' : '');
      if (!list.length) return null;
      at = (at + step + list.length) % list.length;
      const [node, i] = list[at];
      const r = document.createRange(); r.setStart(node, i); r.setEnd(node, i + what.value.length);
      const sel = getSelection(); sel.removeAllRanges(); sel.addRange(r);
      this.range = r.cloneRange();
      const box = r.getBoundingClientRect(); const view = this.scroller.getBoundingClientRect();
      if (box.top < view.top + 20 || box.bottom > view.bottom - 20) this.scroller.scrollTop += box.top - view.top - view.height / 3;
      count.textContent = `${at + 1} of ${list.length}`;
      return r;
    };
    const replaceOne = () => {
      const sel = getSelection();
      const current = sel.rangeCount ? String(sel.getRangeAt(0)) : '';
      if (!what.value || (cased.checked ? current !== what.value : current.toLowerCase() !== what.value.toLowerCase())) { show(1); return; }
      this.record();
      const r = sel.getRangeAt(0); r.deleteContents(); r.insertNode(document.createTextNode(by.value)); this.page.normalize();
      this.changed(); at -= 1; show(1);
    };
    const replaceAll = () => {
      const list = matches();
      if (!list.length) { count.textContent = 'Not found'; return; }
      this.record();
      for (const [node, i] of list.reverse()) node.replaceData(i, what.value.length, by.value);
      this.changed();
      count.textContent = `${list.length} replaced`;
    };
    what.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); show(e.shiftKey ? -1 : 1); what.focus(); } if (e.key === 'Escape') this.findBar.remove(); });
    what.addEventListener('input', () => { at = -1; count.textContent = ''; });
    by.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); replaceOne(); } if (e.key === 'Escape') this.findBar.remove(); });
    this.findBar = h('div', { class: 'ab-find' }, what, button('Previous', { icon: 'chevron-up', iconOnly: true, kind: 'ghost small', onclick: () => show(-1) }),
      button('Next', { icon: 'chevron-down', iconOnly: true, kind: 'ghost small', onclick: () => show(1) }), count, h('span', { class: 'sep' }), by,
      button('Replace', { kind: 'small', onclick: replaceOne }), button('Replace all', { kind: 'small', onclick: replaceAll }),
      h('label', { class: 'check small-text' }, cased, h('span', {}, 'Match case')), h('span', { class: 'grow' }),
      button('Close', { icon: 'close', iconOnly: true, kind: 'ghost small', onclick: () => this.findBar.remove() }));
    this.contextEl.after(this.findBar);
    const selected = this.range && !this.range.collapsed ? String(this.range) : '';
    if (selected && selected.length < 80 && !selected.includes('\n')) what.value = selected;
    what.focus();
    what.select();
  }

  // ------------------------------------------------------------------ typing, pasting, clicking
  bindPage() {
    const page = this.page;
    let lastInput = 0;
    let lastBlock = null;
    let roleBefore = '';
    page.addEventListener('beforeinput', (e) => {
      if (e.inputType === 'historyUndo') { e.preventDefault(); this.undo(); return; }
      if (e.inputType === 'historyRedo') { e.preventDefault(); this.redo(); return; }
      this.trimSelection();
      const now = Date.now();
      const here = this.caretBlock();
      if (now - lastInput > 700 || here !== lastBlock || e.inputType === 'insertParagraph' || (e.inputType.startsWith('delete') && now - lastInput > 300)) this.record();
      lastInput = now;
      lastBlock = here;
      if (e.inputType === 'insertParagraph') roleBefore = here ? (here.getAttribute('data-role') || '') : '';
    });
    page.addEventListener('input', (e) => {
      if (!page.querySelector('p, h1, h2, h3, h4, li, table, figure')) { const p = h('p', { 'data-role': 'body' }, h('br')); clear(page).append(p); const r = document.createRange(); r.selectNodeContents(p); r.collapse(true); const s = getSelection(); s.removeAllRanges(); s.addRange(r); }
      if (e.inputType === 'insertParagraph') {
        // after a title, authors, heading or caption comes normal text (as in any text editor)
        const sel = getSelection();
        const b = sel.rangeCount ? this.block(sel.getRangeAt(0).startContainer) : null;
        if (b && b.tagName !== 'LI' && b.tagName !== 'FIGCAPTION' && !b.textContent.replace(/​/g, '').trim() && ['title', 'authors', 'affiliation', 'heading', 'caption'].includes(roleBefore)) {
          b.setAttribute('data-role', 'body'); b.removeAttribute('style');
          for (const span of b.querySelectorAll('span')) span.replaceWith(...span.childNodes);
        }
        if (b && !b.getAttribute('data-role') && b.tagName === 'P') b.setAttribute('data-role', 'body');
      }
      this.changed();
    });
    page.addEventListener('paste', (e) => {
      const data = e.clipboardData;
      if (!data) return;
      const files = [...(data.files || [])].filter((f) => /^image\//.test(f.type));
      if (files.length) { e.preventDefault(); this.dropFigures(files); return; }
      const html = data.getData('text/html');
      if (!html) return;                                    // plain text: the browser's own paste
      e.preventDefault();
      const box = h('div', {});
      box.append(cleanDoc(html, true));
      const inCaption = this.range && this.block(this.range.startContainer) && ['FIGCAPTION', 'TD', 'TH', 'LI'].includes(this.block(this.range.startContainer).tagName);
      if (inCaption) for (const p of box.querySelectorAll('p')) p.replaceWith(...p.childNodes, document.createTextNode(' '));
      for (const p of box.querySelectorAll('p')) if (!p.getAttribute('data-role')) p.setAttribute('data-role', 'body');
      this.insertHtml(box.innerHTML);
    });
    page.addEventListener('dragover', (e) => { if ([...(e.dataTransfer.types || [])].includes('Files')) e.preventDefault(); });
    page.addEventListener('drop', (e) => {
      const files = [...(e.dataTransfer.files || [])].filter((f) => /^image\//.test(f.type) || /\.pdf$/i.test(f.name));
      if (!files.length) return;
      e.preventDefault();
      this.dropFigures(files);
    });
    page.addEventListener('click', (e) => {
      const fig = e.target.closest('figure.ab-fig');
      if (e.target.closest('.ab-handle')) return;
      if (fig && page.contains(fig)) {
        if (e.target.closest('.ab-ph')) { this.selectFigure(fig); this.fillFigure(fig); return; }
        if (!e.target.closest('figcaption')) { e.preventDefault(); this.selectFigure(fig); return; }
        if (this.figure !== fig) this.selectFigure(fig);
        return;
      }
      if (this.figure) { this.deselectFigure(); this.renderContext(); }
      const link = e.target.closest('a[href]');
      if (link && (e.ctrlKey || e.metaKey)) { e.preventDefault(); window.open(link.href, '_blank', 'noopener'); }
    });
    page.addEventListener('mouseup', (e) => { if (e.detail >= 3) setTimeout(() => this.trimSelection(), 0); });
    page.addEventListener('dblclick', (e) => {
      const math = e.target.closest('.ab-math');
      if (math && page.contains(math)) { e.preventDefault(); this.formulaDialog(math); }
      const img = e.target.closest && e.target.closest('figure.ab-fig img[data-media]');      // 0.32: the picture editor
      if (img && page.contains(img)) { e.preventDefault(); this.editPicture(img); }
    });
    page.addEventListener('keydown', (e) => {
      if (e.key === 'Tab') {
        const b = this.caretBlock();
        if (b && b.tagName === 'LI') { e.preventDefault(); this.indent(e.shiftKey ? -1 : 1); } else if (b && (b.tagName === 'TD' || b.tagName === 'TH')) {
          e.preventDefault();
          const cells = [...b.closest('table').querySelectorAll('td, th')];
          const next = cells[cells.indexOf(b) + (e.shiftKey ? -1 : 1)];
          if (next) { const r = document.createRange(); r.selectNodeContents(next); const s = getSelection(); s.removeAllRanges(); s.addRange(r); }
        } else if (!e.shiftKey) { e.preventDefault(); this.insertText(' '); }
      }
      if ((e.key === 'Backspace' || e.key === 'Delete') && this.figure && !e.target.closest('figcaption')) {
        e.preventDefault(); this.record(); this.figure.remove(); this.figure = null; this.changed(); this.renderContext();
      }
    });
  }

  async dropFigures(files) {
    for (const file of files) {
      const src = await this.upload(file);
      if (!src) continue;
      const n = this.page.querySelectorAll('figure.ab-fig').length + 1;
      this.insertBlock(h('figure', { class: 'ab-fig', 'data-wrap': 'left', style: { width: '45%' }, contenteditable: 'false' }, h('img', { 'data-media': src, alt: '' }),
        h('figcaption', { contenteditable: 'true' }, h('b', {}, `Figure ${n}.`), ' Caption of the figure.')));
    }
  }

  onKey(e) {
    if (!this.page || !this.page.isConnected || !this.doc) return false;
    const mod = e.ctrlKey || e.metaKey;
    const key = e.key.toLowerCase();
    const typing = this.page.contains(document.activeElement) || document.activeElement === this.page;
    if (mod && key === 's') { e.preventDefault(); this.dirty = true; this.save().then(() => toast('Saved')); return true; }
    if (mod && key === 'f') { e.preventDefault(); this.find(); return true; }
    if (mod && key === 'p') { e.preventDefault(); this.print(); return true; }
    if (!typing) return false;
    if (mod && key === 'z') { e.preventDefault(); if (e.shiftKey) this.redo(); else this.undo(); return true; }
    if (mod && key === 'y') { e.preventDefault(); this.redo(); return true; }
    if (mod && key === 'k') { e.preventDefault(); this.link(); return true; }
    if (mod && ['b', 'i', 'u'].includes(key) && !e.shiftKey) { e.preventDefault(); this.exec({ b: 'bold', i: 'italic', u: 'underline' }[key]); return true; }
    if (mod && e.key === ',') { e.preventDefault(); this.exec('subscript'); return true; }
    if (mod && e.key === '.') { e.preventDefault(); this.exec('superscript'); return true; }
    if (mod && e.shiftKey && ['l', 'e', 'r', 'j'].includes(key)) { e.preventDefault(); this.align({ l: 'left', e: 'center', r: 'right', j: 'justify' }[key]); return true; }
    if (mod && e.shiftKey && (e.code === 'Digit8' || e.code === 'Digit7')) { e.preventDefault(); this.list(e.code === 'Digit8' ? 'ul' : 'ol'); return true; }
    if (mod && /^[1-9]$/.test(e.key)) return true;            // the page shortcuts do not fire while typing digits with Ctrl
    return false;
  }
}

// A formula drawn by the engine sits at the left of a wide box: cut the drawing to the formula itself, so it can
// stand in a line of text. Returns {url, w, h} (points at 10 pt) — the same drawing when it cannot be measured.
async function cropFormula(r) {
  try {
    const text = decodeURIComponent(escape(atob(r.url.split(',')[1])));
    const doc = new DOMParser().parseFromString(text, 'image/svg+xml');
    const svg = doc.documentElement;
    const box = (svg.getAttribute('viewBox') || '').split(/[ ,]+/).map(Number);
    if (box.length !== 4 || !box[2] || !box[3]) return r;
    const img = new Image();
    await new Promise((res, rej) => { img.onload = res; img.onerror = rej; img.src = r.url; });
    const scale = 4;
    const canvas = document.createElement('canvas');
    canvas.width = Math.ceil(box[2] * scale); canvas.height = Math.ceil(box[3] * scale);
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    const data = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
    let x0 = canvas.width; let x1 = -1; let y0 = canvas.height; let y1 = -1;
    for (let y = 0; y < canvas.height; y += 1) for (let x = 0; x < canvas.width; x += 1) {
      if (data[(y * canvas.width + x) * 4 + 3] > 8) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
    }
    if (x1 < 0) return r;
    const pad = 0.6;
    const x = box[0] + x0 / scale - pad; const y = box[1] + y0 / scale - pad;
    const w = (x1 - x0 + 1) / scale + 2 * pad; const hh = (y1 - y0 + 1) / scale + 2 * pad;
    svg.setAttribute('viewBox', `${x} ${y} ${w} ${hh}`);
    svg.setAttribute('width', w + 'pt'); svg.setAttribute('height', hh + 'pt');
    const out = new XMLSerializer().serializeToString(svg);
    return { url: 'data:image/svg+xml;base64,' + btoa(unescape(encodeURIComponent(out))), w: w * r.w / box[2], h: hh * r.h / box[3] };
  } catch { return r; }
}

// The dialog "New poster": its template and its paper. Resolves to {template, size} or null.
export async function newPosterDialog(overview, hasAbstract) {
  const ov = overview || {};
  const conf = ov.settings || {};
  const templates = (ov.templates && ov.templates.poster) || [];
  const template = h('select', {}, templates.map((t) => h('option', { value: t.name, selected: t.name.replace(/\.json$/, '') === conf.poster_default_template }, t.label)));
  const size = h('select', {}, (ov.sizes || ['A0 portrait']).map((s) => h('option', { value: s, selected: s === conf.poster_size }, s)));
  const note = h('p', { class: 'muted small-text' });
  const describe = () => { const t = templates.find((x) => x.name === template.value); note.textContent = t ? t.description : ''; };
  template.addEventListener('change', describe);
  describe();
  const ok = await dialog('New poster', h('div', { class: 'form' },
    h('label', { class: 'field' }, h('span', {}, 'Template'), template), note,
    h('label', { class: 'field' }, h('span', {}, 'Paper'), size),
    h('p', { class: 'muted small-text' }, hasAbstract ? 'The title, authors, affiliations, text, figures and references of the abstract are placed on the poster. You can move and change everything afterwards.'
      : 'The poster starts with a header and the sections to fill in.')),
  [{ label: 'Cancel' }, { label: 'Create the poster', kind: 'primary', value: () => 'ok' }]);
  return ok === 'ok' ? { template: template.value, size: size.value } : null;
}
