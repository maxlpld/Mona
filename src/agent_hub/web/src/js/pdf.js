// 0.24: the PDF page. Your PDFs and pictures in one place, with every tool — merge, split, extract, rotate, delete
// or reorder pages, compress, protect, unlock, title and author, pictures to PDF, pages to pictures, the text —
// without making a note first. The results are new files beside the originals (or the file itself, when you say
// so), saved wherever you want with Download. Works the same on the phone.
import { api } from './api.js';
import { h, icon, button, toast, menu, dialog, confirmDialog, promptDialog, put } from './ui.js';
import { Home, pdfThumb, imageThumb, byChanged, byName } from './home.js';
import { saveAs } from './save.js';
import { pickFiles } from './latex.js';

const B = '/api/v1/pdf';
const qs = (o) => '?' + new URLSearchParams(o).toString();
const fmtSize = (n) => (n > 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB');

// the tools, in the order people look for them: [op, label, icon, what it does, works on]
const TOOLS = [
  ['pdf.merge', 'Merge', 'merge', 'Join this PDF with others, in the order you choose', 'pdf'],
  ['pdf.split', 'Split', 'layout-columns', 'Into several files: by page ranges or every N pages', 'pdf'],
  ['pdf.extract', 'Extract pages', 'copy', 'Some pages as a new PDF', 'pdf'],
  ['pdf.delete', 'Delete pages', 'trash', 'Remove pages', 'pdf'],
  ['pdf.keep', 'Reorder pages', 'sort', 'Keep pages in a new order', 'pdf'],
  ['pdf.rotate', 'Rotate', 'rotate', 'Turn all pages or some', 'pdf'],
  ['pdf.reverse', 'Reverse order', 'repeat', 'Last page first', 'pdf'],
  ['pdf.compress', 'Compress', 'compress', 'A smaller file', 'pdf'],
  ['pdf.protect', 'Protect', 'lock', 'With a password', 'pdf'],
  ['pdf.unlock', 'Unlock', 'unlock', 'Remove the password', 'pdf'],
  ['pdf.metadata', 'Title and author', 'tag', 'What PDF readers show', 'pdf'],
  ['pdf.images', 'Pages to pictures', 'image', 'PNG or JPEG of each page', 'pdf'],
  ['pdf.text', 'Text', 'text', 'The text of the PDF, to copy or save', 'pdf'],
  ['image.pdf', 'Pictures to PDF', 'file-pdf', 'This picture and others, one per page', 'image'],
  ['image.edit', 'Rotate, crop, resize', 'crop', 'Edit the picture', 'image'],
  ['image.compress', 'Compress', 'compress', 'A smaller picture', 'image'],
  ['image.convert', 'Convert', 'export', 'PNG, JPEG, WebP, TIFF …', 'image'],
];

export class PdfView {
  constructor(state, hooks) {
    this.state = state;
    this.hooks = hooks;
    this.list = null;
    this.current = '';
  }

  async mount(container) {
    this.container = container;
    this.current = '';
    await this.home();
  }

  goHome() { this.current = ''; return this.home(); }

  onEvent(e) {
    if (e.type === 'pdf.changed' && !this.current && this.container && this.container.isConnected && this.state.view === 'pdf' && !document.querySelector('.overlay')) {
      clearTimeout(this.timer);
      this.timer = setTimeout(() => { if (!this.current && this.state.view === 'pdf' && !document.querySelector('.overlay')) this.home(); }, 400);
    }
  }

  onKey(e) {
    if (this.current && e.key === 'Escape' && !document.querySelector('.overlay, .popover, .menu')) { e.preventDefault(); this.goHome(); return true; }
    return false;
  }

  async fetch() {
    try { this.list = await api.get(B); } catch (e) { this.list = { files: [], root: '', error: e.message }; }
    return this.list;
  }

  // ------------------------------------------------------------------ all files
  async home() {
    if (this.reader) { this.reader.destroy(); this.reader = null; }
    const ov = await this.fetch();
    const home = new Home({
      title: 'PDF', sub: 'Merge, split, compress, protect … your PDFs and pictures — no note needed.',
      menuButton: this.hooks.menuButton,
      choices: [
        { title: 'Merge PDFs', text: 'Several PDFs into one, in the order you choose.', icon: 'merge', onclick: () => this.mergeDialog() },
        { title: 'Pictures to PDF', text: 'Photos or scans into one PDF, one per page.', icon: 'image', onclick: () => this.picturesDialog() },
        { title: 'Import files', text: 'PDFs, pictures — Office and text files become PDFs.', icon: 'import', onclick: () => this.importFiles() },
      ],
      heading: 'Files', items: ov.files || [], sortKey: 'mona-pdf-sort',
      sorts: [['recent', 'Last changed', byChanged()], ['name', 'Name', byName()], ['size', 'Size', (a, b) => b.size - a.size]],
      search: (f) => f.name + ' ' + (f.title || ''),
      empty: { icon: 'file-pdf', title: ov.error ? ov.error : 'No PDF yet.', text: 'Import PDFs or pictures, or drop them here.' },
      card: (f) => ({
        title: f.name, icon: f.kind === 'pdf' ? 'file-pdf' : 'file-image', changed: f.modified,
        meta: [f.kind === 'pdf' && f.pages ? `${f.pages} page${f.pages > 1 ? 's' : ''}` : '', fmtSize(f.size), f.encrypted ? 'protected' : ''].filter(Boolean).join(' · '),
        thumb: f.encrypted ? null : f.kind === 'pdf' ? (box) => pdfThumb(box, `${B}/file${qs({ name: f.name })}`)
          : async (box) => { const r = await api.request('GET', `${B}/file${qs({ name: f.name })}`, undefined, { raw: true }); await imageThumb(box, URL.createObjectURL(await r.blob())); },
        open: () => this.open(f.name),
        menu: (anchor) => this.fileMenu(anchor, f),
      }),
      footer: h('span', {}, 'Your files are in ', h('code', {}, ov.root || ''), ' (Settings › General › Default folder).'),
    });
    home.render(this.container);
    this.page = home.el;
    this.page.addEventListener('dragover', (e) => { if ([...(e.dataTransfer.types || [])].includes('Files')) { e.preventDefault(); this.page.classList.add('dropping'); } });
    this.page.addEventListener('dragleave', (e) => { if (e.target === this.page) this.page.classList.remove('dropping'); });
    this.page.addEventListener('drop', (e) => { if (!e.dataTransfer.files.length) return; e.preventDefault(); this.page.classList.remove('dropping'); this.upload([...e.dataTransfer.files]); });
  }

  fileMenu(anchor, f) {
    menu(anchor, [
      { label: 'Open', icon: 'eye', onclick: () => this.open(f.name) },
      { label: 'Download…', icon: 'download', onclick: () => this.download(f.name) },
      { label: 'Rename…', icon: 'rename', onclick: () => this.rename(f.name) },
      '-',
      ...TOOLS.filter((t) => t[4] === f.kind).slice(0, 8).map(([op, label, ic]) => ({ label: label + '…', icon: ic, onclick: () => this.tool(op, f.name) })),
      '-',
      { label: 'Delete', icon: 'trash', danger: true, onclick: () => this.remove(f.name) },
    ]);
  }

  async importFiles() {
    const files = await pickFiles('.pdf,image/*,.docx,.doc,.odt,.rtf,.xlsx,.xls,.ods,.pptx,.ppt,.odp,.md,.txt,.html', true);
    if (files.length) await this.upload(files);
  }

  async upload(files) {
    const t = toast(`Importing ${files.length} file${files.length > 1 ? 's' : ''}…`);
    const names = [];
    for (const f of files) {
      try { names.push((await api.request('POST', `${B}/import${qs({ name: f.name })}`, f)).name); }
      catch (e) { toast(`${f.name}: ${e.message}`, 'error'); }
    }
    if (t && t.remove) t.remove();
    if (names.length) toast(`Imported: ${names.join(', ')}`);
    if (!this.current) await this.home();
    return names;
  }

  async download(name) {
    try {
      const type = /\.pdf$/i.test(name) ? 'application/pdf' : '';
      await saveAs(name, type, async () => (await api.request('GET', `${B}/file${qs({ name })}`, undefined, { raw: true })).blob(), { pickFirst: true });
    } catch (e) { toast(e.message, 'error'); }
  }

  async rename(name) {
    const to = await promptDialog('Rename', 'New name', name);
    if (!to || to === name) return;
    try { const r = await api.post(`${B}/rename`, { name, to }); if (this.current === name) { this.current = r.name; this.open(r.name); } else this.home(); }
    catch (e) { toast(e.message, 'error'); }
  }

  async remove(name) {
    if (!(await confirmDialog('Delete', `Delete “${name}”? It is moved to the .trash folder of the PDF folder.`, 'Delete', 'danger solid'))) return;
    try { await api.del(`${B}/file${qs({ name })}`); this.goHome(); } catch (e) { toast(e.message, 'error'); }
  }

  // ------------------------------------------------------------------ one file open
  async open(name) {
    this.current = name;
    if (this.reader) { this.reader.destroy(); this.reader = null; }
    const f = ((this.list && this.list.files) || []).find((x) => x.name === name) || { name, kind: /\.pdf$/i.test(name) ? 'pdf' : 'image' };
    const title = h('h1', { title: 'Double-click to rename', ondblclick: () => this.rename(name) }, name);
    const tools = TOOLS.filter((t) => t[4] === f.kind);
    const main = h('div', { class: 'pdfx-main' });
    const side = h('aside', { class: 'pdfx-tools', 'aria-label': 'Tools' }, h('div', { class: 'pdfx-tools-head small-text muted' }, 'Tools'),
      tools.map(([op, label, ic, tip]) => h('button', { type: 'button', class: 'pdfx-tool', title: tip, onclick: () => this.tool(op, name) }, icon(ic), h('span', {}, label))));
    const top = h('div', { class: 'topbar' }, this.hooks.menuButton(),
      button('All files', { icon: 'arrow-left', iconOnly: true, kind: 'ghost back-btn', onclick: () => this.goHome() }),
      h('div', { class: 'titles' }, title, h('div', { class: 'sub' }, h('span', { class: 'muted small-text' }, [f.pages ? `${f.pages} pages` : '', f.size ? fmtSize(f.size) : ''].filter(Boolean).join(' · ')))),
      h('div', { class: 'row doc-actions' },
        button('Tools', { icon: 'tools', kind: 'tool only-phone', onclick: (e) => menu(e.currentTarget, tools.map(([op, label, ic]) => ({ label, icon: ic, onclick: () => this.tool(op, name) }))) }),
        button('Ask Mona', { icon: 'ai', kind: 'tool', title: 'A new chat about this file', onclick: () => this.ask(name) }),
        button('Download', { icon: 'download', kind: 'tool', onclick: () => this.download(name) }),
        button('More', { icon: 'more', iconOnly: true, kind: 'ghost', onclick: (e) => menu(e.currentTarget, [
          { label: 'Rename…', icon: 'rename', onclick: () => this.rename(name) },
          { label: 'Delete', icon: 'trash', danger: true, onclick: () => this.remove(name) }]) })));
    put(this.container, h('div', { class: 'doc-page pdfx-page' }, top, h('div', { class: 'pdfx-body' }, main, side)));
    try {
      const r = await api.request('GET', `${B}/file${qs({ name })}`, undefined, { raw: true });
      const blob = await r.blob();
      if (this.current !== name) return;
      if (f.kind === 'pdf') {
        const { PdfReader } = await import('./pdfreader.js');
        this.reader = new PdfReader({ data: new Uint8Array(await blob.arrayBuffer()), highlights: [], position: {}, title: name,
          onHighlight: async () => [], onPosition: () => {}, onAsk: (kind, text) => this.askText(name, kind, text) });
        await this.reader.mount(main);
      } else {
        const url = URL.createObjectURL(blob);
        put(main, h('div', { class: 'pdfx-picture' }, h('img', { src: url, alt: name })));
      }
    } catch (e) { put(main, h('div', { class: 'empty' }, h('p', {}, e.message))); }
  }

  ask(name) {
    if (this.hooks.newChat) this.hooks.newChat(`About the file “${name}” of my PDF page (${(this.list && this.list.root) || ''}/${name}): `);
    else toast('Open a chat and attach the file.');
  }

  askText(name, kind, text) {
    const verb = { explain: 'Explain', summarize: 'Summarise', translate: 'Translate' }[kind] || 'About';
    if (this.hooks.newChat) this.hooks.newChat(`${verb} this passage of “${name}”:\n\n${text}`);
  }

  // ------------------------------------------------------------------ tools
  async run(op, files, args, opts = {}) {
    const t = toast('Working…');
    try {
      const r = await api.post(`${B}/run`, { op, files, args, replace: !!opts.replace, name: opts.name || '' });
      if (r.text && op !== 'pdf.text') toast(r.text);
      return r;
    } catch (e) { toast(e.message, 'error'); return null; } finally { if (t && t.remove) t.remove(); }
  }

  async done(r, original) {
    if (!r) return;
    if (r.in_place && r.created.length === 1 && r.created[0] === original) { toast('Done'); if (this.current) this.open(original); return; }
    if (r.created.length === 1) { toast(`Made “${r.created[0]}”`); await this.fetch(); this.open(r.created[0]); return; }
    if (r.created.length) { toast(`Made ${r.created.length} files`); this.goHome(); }
  }

  async tool(op, name) {
    const pages = (label = 'Pages', hint = 'e.g. 1-3, 5, 8-') => { const i = h('input', { type: 'text', placeholder: hint }); return [h('label', { class: 'field' }, h('span', {}, label), i), () => i.value.trim()]; };
    const replaceBox = h('input', { type: 'checkbox' });
    const replace = h('label', { class: 'tick-row' }, replaceBox, h('span', {}, 'Change this file (else a new file beside it)'));
    const ask = async (title, fields, inPlace = false) => {
      const r = await dialog(title, h('div', { class: 'form' }, ...fields, inPlace ? replace : null), [{ label: 'Cancel' }, { label: 'Apply', kind: 'primary', value: () => 'ok' }]);
      return r === 'ok';
    };
    if (op === 'pdf.merge') return this.mergeDialog(name);
    if (op === 'image.pdf') return this.picturesDialog(name);
    if (op === 'pdf.reverse') return this.done(await this.run(op, [name], {}), name);
    if (op === 'pdf.rotate') {
      const angle = h('select', {}, [['90', '90° right'], ['180', '180°'], ['270', '90° left']].map(([v, l]) => h('option', { value: v }, l)));
      const [pf, pv] = pages('Pages (empty: all)');
      if (!(await ask('Rotate', [h('label', { class: 'field' }, h('span', {}, 'Turn'), angle), pf], true))) return;
      return this.done(await this.run(op, [name], { angle: +angle.value, pages: pv() || 'all' }, { replace: replaceBox.checked }), name);
    }
    if (['pdf.extract', 'pdf.delete', 'pdf.keep'].includes(op)) {
      const label = { 'pdf.extract': 'Pages to extract', 'pdf.delete': 'Pages to delete', 'pdf.keep': 'Pages to keep, in this order' }[op];
      const [pf, pv] = pages(label, op === 'pdf.keep' ? 'e.g. 3, 1, 2, 4-' : 'e.g. 1-3, 5, 8-');
      if (!(await ask(TOOLS.find((t) => t[0] === op)[1], [pf], op !== 'pdf.extract'))) return;
      if (!pv()) { toast('Give the pages', 'error'); return; }
      return this.done(await this.run(op, [name], { pages: pv() }, { replace: replaceBox.checked }), name);
    }
    if (op === 'pdf.split') {
      const ranges = h('input', { type: 'text', placeholder: 'e.g. 1-3, 4-6, 7-' });
      const every = h('input', { type: 'number', min: 0, placeholder: 'or every N pages' });
      if (!(await ask('Split', [h('label', { class: 'field' }, h('span', {}, 'Page ranges'), ranges), h('label', { class: 'field' }, h('span', {}, 'Every N pages'), every)]))) return;
      return this.done(await this.run(op, [name], { ranges: ranges.value.trim(), every: +every.value || 0 }), name);
    }
    if (op === 'pdf.compress' || op === 'image.compress') {
      const level = h('select', {}, [['light', 'Light (best quality)'], ['medium', 'Medium'], ['strong', 'Strong (smallest)']].map(([v, l]) => h('option', { value: v, selected: v === 'medium' }, l)));
      if (!(await ask('Compress', [h('label', { class: 'field' }, h('span', {}, 'How much'), level)], true))) return;
      return this.done(await this.run(op, [name], { level: level.value }, { replace: replaceBox.checked }), name);
    }
    if (op === 'pdf.protect' || op === 'pdf.unlock') {
      const pw = h('input', { type: 'password', autocomplete: 'new-password' });
      if (!(await ask(op === 'pdf.protect' ? 'Protect with a password' : 'Remove the password', [h('label', { class: 'field' }, h('span', {}, 'Password'), pw)], true))) return;
      return this.done(await this.run(op, [name], { password: pw.value }, { replace: replaceBox.checked }), name);
    }
    if (op === 'pdf.metadata') {
      const fields = ['title', 'author', 'subject'].map((k) => h('input', { type: 'text', 'data-k': k }));
      if (!(await ask('Title and author', fields.map((i) => h('label', { class: 'field' }, h('span', {}, i.dataset.k[0].toUpperCase() + i.dataset.k.slice(1)), i)), true))) return;
      const args = Object.fromEntries(fields.map((i) => [i.dataset.k, i.value]));
      return this.done(await this.run(op, [name], args, { replace: replaceBox.checked }), name);
    }
    if (op === 'pdf.images') {
      const fmt = h('select', {}, [['png', 'PNG'], ['jpeg', 'JPEG']].map(([v, l]) => h('option', { value: v }, l)));
      const dpi = h('input', { type: 'number', value: 150, min: 50, max: 600 });
      const [pf, pv] = pages('Pages (empty: all)');
      if (!(await ask('Pages to pictures', [h('label', { class: 'field' }, h('span', {}, 'Format'), fmt), h('label', { class: 'field' }, h('span', {}, 'Resolution (dpi)'), dpi), pf]))) return;
      return this.done(await this.run(op, [name], { format: fmt.value, dpi: +dpi.value || 150, pages: pv() || 'all' }), name);
    }
    if (op === 'pdf.text') {
      const r = await this.run(op, [name], {});
      if (!r) return;
      const area = h('textarea', { rows: 16, readonly: true }, r.text || '');
      const choice = await dialog('Text of ' + name, area, [{ label: 'Close' }, { label: 'Copy', value: () => { navigator.clipboard && navigator.clipboard.writeText(r.text || ''); toast('Copied'); return false; } },
        { label: 'Save as .txt…', kind: 'primary', value: () => 'save' }]);
      if (choice === 'save') await saveAs(name.replace(/\.pdf$/i, '') + '.txt', 'text/plain', async () => new Blob([r.text || ''], { type: 'text/plain' }), { pickFirst: true });
      return;
    }
    if (op === 'image.edit') {
      const rot = h('select', {}, [['0', 'No turn'], ['90', '90° right'], ['180', '180°'], ['270', '90° left']].map(([v, l]) => h('option', { value: v }, l)));
      const flip = h('select', {}, [['', 'No flip'], ['h', 'Mirror'], ['v', 'Upside down']].map(([v, l]) => h('option', { value: v }, l)));
      const pct = h('input', { type: 'number', min: 1, max: 400, placeholder: '100' });
      const grey = h('input', { type: 'checkbox' });
      if (!(await ask('Edit the picture', [h('label', { class: 'field' }, h('span', {}, 'Turn'), rot), h('label', { class: 'field' }, h('span', {}, 'Flip'), flip),
        h('label', { class: 'field' }, h('span', {}, 'Size (%)'), pct), h('label', { class: 'tick-row' }, grey, h('span', {}, 'Black and white'))], true))) return;
      return this.done(await this.run(op, [name], { rotate: +rot.value, flip: flip.value, percent: +pct.value || 0, grey: grey.checked }, { replace: replaceBox.checked }), name);
    }
    if (op === 'image.convert') {
      const fmt = h('select', {}, ['png', 'jpeg', 'webp', 'tiff', 'bmp', 'gif', 'pdf'].map((v) => h('option', { value: v }, v.toUpperCase())));
      if (!(await ask('Convert', [h('label', { class: 'field' }, h('span', {}, 'To'), fmt)]))) return;
      return this.done(await this.run(op, [name], { format: fmt.value }), name);
    }
    toast('This tool is not available here', 'error');
  }

  // choose files of the page (and add more), put them in order, name the result
  async orderDialog(title, kind, first = '', verb = 'Merge') {
    const all = ((this.list && this.list.files) || (await this.fetch()).files || []).filter((f) => f.kind === kind);
    let order = first ? [first] : [];
    const listEl = h('div', { class: 'order-list' });
    const pool = h('div', { class: 'order-pool' });
    const nameIn = h('input', { type: 'text', placeholder: kind === 'pdf' ? 'merged.pdf' : 'pictures.pdf' });
    const draw = () => {
      put(listEl, order.length ? order.map((n, i) => h('div', { class: 'order-row' }, h('span', { class: 'order-n' }, String(i + 1)), h('span', { class: 'grow' }, n),
        button('Up', { icon: 'arrow-up', iconOnly: true, kind: 'ghost small', onclick: () => { if (i) { [order[i - 1], order[i]] = [order[i], order[i - 1]]; draw(); } } }),
        button('Down', { icon: 'arrow-down', iconOnly: true, kind: 'ghost small', onclick: () => { if (i < order.length - 1) { [order[i + 1], order[i]] = [order[i], order[i + 1]]; draw(); } } }),
        button('Remove', { icon: 'close', iconOnly: true, kind: 'ghost small', onclick: () => { order.splice(i, 1); draw(); } })))
        : h('p', { class: 'muted small-text' }, 'Pick the files below, in order.'));
      put(pool, all.filter((f) => !order.includes(f.name)).map((f) => h('button', { type: 'button', class: 'chip', onclick: () => { order.push(f.name); draw(); } }, icon('plus'), f.name)),
        button('Add from this device…', { kind: 'small', icon: 'upload', onclick: async () => {
          const files = await pickFiles(kind === 'pdf' ? '.pdf' : 'image/*', true);
          if (!files.length) return;
          const names = await this.upload(files);
          await this.fetch();
          all.splice(0, all.length, ...((this.list.files || []).filter((f) => f.kind === kind)));
          order = order.concat(names);
          draw();
        } }));
    };
    draw();
    const r = await dialog(title, h('div', { class: 'form' }, h('div', { class: 'home-label' }, 'In this order'), listEl, h('div', { class: 'home-label' }, 'Your files'), pool,
      h('label', { class: 'field' }, h('span', {}, 'Name of the result'), nameIn)), [{ label: 'Cancel' }, { label: verb, kind: 'primary', value: () => 'ok' }]);
    if (r !== 'ok') return null;
    if (order.length < (kind === 'pdf' ? 2 : 1)) { toast(kind === 'pdf' ? 'Choose at least two PDFs' : 'Choose at least one picture', 'error'); return null; }
    return { order, name: nameIn.value.trim() };
  }

  async mergeDialog(first = '') {
    const got = await this.orderDialog('Merge PDFs', 'pdf', first, 'Merge');
    if (!got) return;
    this.done(await this.run('pdf.merge', got.order, {}, { name: got.name || 'merged.pdf' }), '');
  }

  async picturesDialog(first = '') {
    const got = await this.orderDialog('Pictures to PDF', 'image', first, 'Make the PDF');
    if (!got) return;
    this.done(await this.run('image.pdf', got.order, {}, { name: got.name || 'pictures.pdf' }), '');
  }
}
