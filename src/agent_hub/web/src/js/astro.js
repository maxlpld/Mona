// 0.29: Astrophoto — your sky pictures (a stacked TIFF or FITS from a telescope) and an editor for them: the sky's
// gradient, colour calibration, stretch, noise, stars, sharpening, colour and curves, each step a switch and a few
// sliders. The picture itself never changes: its settings do, so every change can be undone, on every device. Mona can
// do it too (Ask Mona): she looks at the picture, changes the settings, looks again. Used on its page and beside a chat.
import { api } from './api.js';
import { h, icon, button, toast, notice, menu, put, confirmDialog, promptDialog, dialog } from './ui.js';
import { Home, byChanged, byName, imageThumb, chooseFolder } from './home.js';
import { pickFiles } from './latex.js';
import { saveAs } from './save.js';

const B = '/api/v1/astro';
const url = (id) => `${B}/${encodeURIComponent(id)}`;
const ACCEPT = '.tif,.tiff,.fits,.fit,.fts,.png,.jpg,.jpeg';
const CHUNK = 8 * 1024 * 1024;
const CLIENT = Math.random().toString(36).slice(2, 12);       // this page: its own changes are not reloaded when they come back

// The steps, in their order. A slider: [key, label, min, max, step, (format)]; a choice: [key, label, [[value, label]…]];
// a switch: [key, label, 'bool'].
const STEPS = [
  { key: 'frame', title: 'Framing', icon: 'crop' },
  { key: 'background', title: 'Background gradient', icon: 'sun', tip: 'Removes light pollution, moonlight and vignetting',
    params: [['strength', 'Strength', 0, 1, 0.01, 'pct'], ['degree', 'Shape', 1, 4, 1, 'int'], ['samples', 'Samples', 8, 48, 1, 'int'], ['tolerance', 'Tolerance', 0.3, 3, 0.05]] },
  { key: 'calibrate', title: 'Colour calibration', icon: 'compare', tip: 'A neutral grey sky and a white balance',
    params: [['white', 'White reference', [['stars', 'Stars'], ['average', 'Whole picture'], ['none', 'None']]], ['neutral', 'Grey sky', 'bool'], ['strength', 'Strength', 0, 1, 0.01, 'pct']] },
  { key: 'stretch', title: 'Stretch', icon: 'eye', tip: 'From the dark data of the telescope to a visible picture',
    params: [['mode', 'Kind', [['auto', 'Automatic'], ['asinh', 'Arcsinh (keeps star colours)']]], ['target', 'Sky brightness', 0.05, 0.5, 0.005, 'pct'],
      ['shadows', 'Shadows clipping', -6, 0, 0.05], ['factor', 'Strength', 1, 1000, 1, 'int', 'asinh'], ['black', 'Black point', 0, 0.5, 0.002, 'pct', 'asinh'],
      ['linked', 'Same for every colour', 'bool', 'auto']] },
  { key: 'noise', title: 'Noise', icon: 'sparkle', tip: 'Smooths the grain of the sky, keeps the detail',
    params: [['strength', 'Brightness noise', 0, 1, 0.01, 'pct'], ['colour', 'Colour noise', 0, 1, 0.01, 'pct']] },
  { key: 'stars', title: 'Stars', icon: 'star', tip: 'Makes the stars smaller so the object stands out',
    params: [['amount', 'Reduction', 0, 1, 0.01, 'pct'], ['size', 'Size (px)', 1, 6, 1, 'int']] },
  { key: 'sharpen', title: 'Sharpen', icon: 'zoom-in', tip: 'Brings out fine detail in the bright parts only',
    params: [['amount', 'Amount', 0, 3, 0.01], ['radius', 'Radius (px)', 0.5, 12, 0.1]] },
  { key: 'detail', title: 'Detail', icon: 'zoom-in', tip: 'Sharpens by size, like for planets: 1 px is the finest, 16 px the coarsest',
    params: [['l1', 'Finest (1 px)', 0, 5, 0.01], ['l2', '2 px', 0, 5, 0.01], ['l3', '4 px', 0, 5, 0.01], ['l4', '8 px', 0, 5, 0.01], ['l5', '16 px', 0, 5, 0.01],
      ['noise', 'Noise in the finest', 0, 1, 0.01, 'pct']] },
  { key: 'colour', title: 'Colour', icon: 'image', tip: 'The sky stays grey: only the object gets more colour',
    params: [['saturation', 'Saturation', 0, 3, 0.01], ['vibrance', 'Vibrance', -1, 1, 0.01], ['hue', 'Hue', -180, 180, 1, 'deg'], ['temperature', 'Temperature', -1, 1, 0.01],
      ['tint', 'Tint', -1, 1, 0.01], ['green', 'Remove green', 0, 1, 0.01, 'pct']] },
  { key: 'curves', title: 'Curves', icon: 'history', tip: 'Black and white points, brightness and contrast, and a curve per colour',
    params: [['black', 'Black point', 0, 0.6, 0.002, 'pct'], ['white', 'White point', 0.4, 1, 0.002, 'pct'], ['brightness', 'Brightness', -1, 1, 0.01],
      ['contrast', 'Contrast', -1, 1, 0.01], ['shadows', 'Shadows', -1, 1, 0.01], ['highlights', 'Highlights', -1, 1, 0.01]] },
];
const fmt = (v, kind) => (kind === 'pct' ? Math.round(v * 100) + ' %' : kind === 'int' ? String(Math.round(v)) : kind === 'deg' ? Math.round(v) + '°' : (Math.round(v * 100) / 100).toFixed(2));
const clone = (x) => JSON.parse(JSON.stringify(x));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ---------------------------------------------------------------- sending files (big files in parts: phones too)
async function sendFile(f, verb = 'Importing') {
  const t = notice(`${verb} ${f.name}…`, { iconName: 'upload', seconds: 3600 });
  try {
    let token = '';
    for (let off = 0; off < f.size; off += CHUNK) {
      const r = await api.request('POST', `${B}/upload?` + new URLSearchParams({ upload: token, offset: String(off) }), f.slice(off, off + CHUNK));
      token = r.upload;
      if (t && t.querySelector) { const s = t.querySelector('.notice-text'); if (s) s.textContent = `${verb} ${f.name}… ${Math.round(100 * Math.min(f.size, off + CHUNK) / f.size)} %`; }
    }
    return token;
  } finally { if (t && t.remove) t.remove(); }
}

export async function importPictures(files) {
  const done = [];
  for (const f of files) {
    if (!/\.(tiff?|fits?|fts|png|jpe?g)$/i.test(f.name)) { toast(`${f.name}: a TIFF, FITS, PNG or JPEG picture (a video: Stack a planet video)`, 'error'); continue; }
    try { done.push(await api.post(`${B}/import`, { upload: await sendFile(f), name: f.name })); } catch (e) { toast(`${f.name}: ${e.message}`, 'error'); }
  }
  return done;
}

// ---------------------------------------------------------------- 0.30: stacking a planet video
const VIDEO = '.ser,.avi,.mp4,.mov,.mkv,.m4v,.webm,.mpg,.mpeg,.wmv';
const STACK_OPTS = [   // [key, label, min, max, step, kind, hint]
  ['keep', 'Sharpest frames kept', 1, 100, 1, 'pctint', 'Fewer is sharper but noisier: 10–30 % is usual, 5 % for long videos in good seeing'],
  ['box', 'Alignment box (px, 0 = automatic)', 0, 128, 2, 'int', 'Smaller boxes follow the wobble of the air more closely, larger ones are steadier'],
  ['weight_power', 'How much the sharpest win', 0, 4, 0.1, '', 'Each part of the picture takes more from the frames that are sharp there'],
];
const ADVANCED = [
  ['threshold', 'Edge of the planet', 0.05, 0.9, 0.01, 'pct', 'Raise it if a bright sky or a moon is taken for the planet'],
  ['margin', 'Space around the planet', 1.1, 3, 0.05, '', 'Times its diameter'],
  ['max_frames', 'Read at most (frames, 0 = all)', 0, 20000, 100, 'int', ''],
  ['step', 'Read one frame out of', 1, 10, 1, 'int', ''],
];
const STACK_DEFAULTS = { keep: 25, box: 0, weight_power: 1.5, threshold: 0.35, margin: 1.45, max_frames: 0, step: 1, local: true, local_weights: true, rgb_align: true, debayer: 'auto' };

function slider(spec, values) {
  const [key, label, min, max, step, kind, hint] = spec;
  const show = (v) => (kind === 'pct' ? Math.round(v * 100) + ' %' : kind === 'pctint' ? v + ' %' : kind === 'int' ? String(Math.round(v)) : Number(v).toFixed(2));
  const val = h('span', { class: 'astro-value' }, show(values[key]));
  const r = h('input', { type: 'range', min, max, step, value: values[key], 'aria-label': label });
  const at = () => r.style.setProperty('--at', `${(100 * (r.value - min)) / (max - min)}%`);
  at();
  r.addEventListener('input', () => { values[key] = Number(r.value); val.textContent = show(values[key]); at(); });
  return h('div', { class: 'param', title: hint || '' }, h('span', { class: 'param-label' }, label), h('span'), val, r);
}

function switchRow(key, label, values, hint = '') {
  return h('label', { class: 'param astro-bool', title: hint }, h('span', { class: 'param-label' }, label), h('span'),
    h('span', { class: 'astro-switch' }, h('input', { type: 'checkbox', checked: !!values[key], onchange: (e) => { values[key] = e.target.checked; } }), h('span', { class: 'switch' })));
}

async function stackDialog() {
  const values = Object.assign({}, STACK_DEFAULTS, JSON.parse(localStorage.getItem('mona-stack-options') || '{}'));
  const chosen = { files: [], paths: [] };
  const list = h('div', { class: 'astro-stack-list' });
  const together = { together: false };
  const togetherRow = h('div');
  const showList = () => {
    const items = [...chosen.files.map((f) => ({ name: f.name, size: f.size, drop: () => { chosen.files = chosen.files.filter((x) => x !== f); showList(); } })),
      ...chosen.paths.map((p) => ({ name: p.name, size: p.size, note: 'on the server', drop: () => { chosen.paths = chosen.paths.filter((x) => x !== p); showList(); } }))];
    put(list, items.length ? items.map((x) => h('div', { class: 'astro-stack-item' }, icon('file-image'), h('span', { class: 'title' }, x.name),
      h('span', { class: 'muted small-text' }, (x.size ? (x.size / 1e6).toFixed(0) + ' MB' : '') + (x.note ? ' · ' + x.note : '')),
      button('Remove', { icon: 'close', iconOnly: true, kind: 'ghost small', onclick: x.drop }))) : h('p', { class: 'muted small-text' }, 'No video chosen yet.'));
    put(togetherRow, items.length > 1 ? switchRow('together', 'Stack them all into one picture', together, 'Only if the planet barely turned between the videos; otherwise each video gives its own picture') : null);
  };
  showList();
  const fromDevice = button('Videos from this device…', { icon: 'upload', kind: 'small', onclick: async () => { chosen.files.push(...(await pickFiles(VIDEO, true))); showList(); } });
  const fromServer = button('A folder on the server…', { icon: 'folder-open', kind: 'small', onclick: async () => {
    const folder = await chooseFolder('The folder with the videos');
    if (!folder) return;
    let r;
    try { r = await api.get(`${B}/videos?path=` + encodeURIComponent(folder)); } catch (e) {
      if (/\.(ser|avi|mp4|mov|mkv|m4v|webm|mpe?g|wmv)$/i.test(folder)) { chosen.paths.push({ name: folder.split('/').pop(), path: folder }); showList(); return; }
      toast(e.message, 'error'); return;
    }
    if (!r.videos.length && r.pictures) { chosen.paths.push({ name: folder.split('/').pop() + ` (${r.pictures} pictures)`, path: r.path }); showList(); return; }
    if (!r.videos.length) { toast('No video in this folder', 'error'); return; }
    const picks = r.videos.map((v) => ({ v, on: true }));
    const body = h('div', { class: 'astro-stack-pick' }, picks.map((p) => h('label', { class: 'row' }, h('input', { type: 'checkbox', checked: true, onchange: (e) => { p.on = e.target.checked; } }),
      h('span', {}, p.v.name), h('span', { class: 'muted small-text' }, (p.v.size / 1e6).toFixed(0) + ' MB'))));
    const ok = await dialog('Which videos?', body, [{ label: 'Cancel' }, { label: 'Add', kind: 'primary', value: () => 'ok' }]);
    if (ok === 'ok') { chosen.paths.push(...picks.filter((p) => p.on).map((p) => p.v)); showList(); }
  } });
  const adv = h('details', { class: 'param-group' }, h('summary', {}, icon('chevron-down'), h('span', {}, 'More settings')),
    ADVANCED.map((s) => slider(s, values)),
    h('div', { class: 'param astro-choice' }, h('span', { class: 'param-label' }, 'Colour sensor saving raw frames'), h('span'),
      h('select', { onchange: (e) => { values.debayer = e.target.value; } }, [['auto', 'From the file'], ['none', 'No (colour or grey video)'], ['RGGB', 'RGGB'], ['BGGR', 'BGGR'], ['GRBG', 'GRBG'], ['GBRG', 'GBRG']]
        .map(([v, l]) => h('option', { value: v, selected: values.debayer === v }, l)))));
  const body = h('div', { class: 'astro-stack' },
    h('p', { class: 'muted small-text' }, 'A video of a planet, the Moon or the Sun — tracked or not: Mona finds it in every frame, even when it crosses the picture, keeps the sharpest moments and stacks them.'),
    h('div', { class: 'row' }, fromDevice, fromServer), list, togetherRow,
    h('div', { class: 'astro-stack-opts' }, STACK_OPTS.map((s) => slider(s, values)),
      switchRow('local', 'Multi-point alignment', values, 'Aligns each part of the planet on its own: undoes the wobble of the air'),
      switchRow('local_weights', 'Each part from its sharpest frames', values),
      switchRow('rgb_align', 'Align red and blue on green', values, 'Fixes the colour fringes of a planet low in the sky'),
      adv));
  const r = await dialog('Stack a planet video', body, [{ label: 'Cancel' }, { label: 'Stack', kind: 'primary', icon: 'saturn', value: () => 'go' }]);
  if (r !== 'go') return null;
  if (!chosen.files.length && !chosen.paths.length) { toast('Choose a video first', 'error'); return null; }
  try { localStorage.setItem('mona-stack-options', JSON.stringify(values)); } catch {}
  const uploads = [];
  for (const f of chosen.files) {
    try { uploads.push({ upload: await sendFile(f, 'Sending'), name: f.name }); } catch (e) { toast(`${f.name}: ${e.message}`, 'error'); return null; }
  }
  try {
    return await api.post(`${B}/stack`, { paths: chosen.paths.map((p) => p.path), uploads, options: values, together: together.together });
  } catch (e) { toast(e.message, 'error'); return null; }
}

// ---------------------------------------------------------------- the page
export class AstroView {
  constructor(state, hooks) { this.state = state; this.hooks = hooks; }

  async mount(container, page) {
    this.away();
    this.container = container;
    if (page) { await this.open(decodeURIComponent(page)); return; }
    await this.home();
  }

  away() { if (this.editor) { this.editor.destroy(); this.editor = null; } this.homeEl = null; }
  goHome() { location.hash = '#/astro'; }

  async home() {
    let r;
    try { r = await api.get(B); } catch (e) { r = { pictures: [], root: '', error: e.message }; }
    const home = new Home({
      title: 'Astrophoto', sub: 'Your sky pictures, from the telescope to the finished image.', menuButton: this.hooks.menuButton,
      choices: [
        { title: 'Import a picture', text: 'A stacked TIFF or FITS from your telescope, or a PNG or JPEG.', icon: 'import', onclick: () => this.importFiles() },
        { title: 'Stack a planet video', text: 'From a video of a planet, the Moon or the Sun to one sharp picture — tracked or not.', icon: 'saturn', onclick: () => this.stackVideo() },
        { title: 'Ask Mona', text: 'Tell her what you want to see or to do with a picture.', icon: 'ai', onclick: () => this.hooks.newChat('About my astrophotos: ') },
      ],
      afterChoices: this.jobsEl = h('div', { class: 'astro-jobs' }),
      heading: 'Your pictures', items: r.pictures || [], sortKey: 'mona-astro-sort',
      sorts: [['recent', 'Last changed', byChanged()], ['name', 'Name', byName('title')]], search: (p) => `${p.title} ${p.object || ''} ${p.note || ''}`,
      empty: { icon: 'saturn', title: r.error || 'No picture yet.', text: 'Import the stacked TIFF your telescope saved at the end of the night, or drop it here.' },
      card: (p) => ({
        title: p.title, icon: 'saturn', changed: p.modified,
        meta: `${p.width} × ${p.height}${p.format ? ' · ' + p.format + (p.bits ? ' ' + p.bits + '-bit' : '') : ''}${p.edited ? ' · edited' : ''}`,
        thumb: async (box) => { const x = await api.request('GET', `${url(p.id)}/thumb?rev=${p.rev}`, undefined, { raw: true }); await imageThumb(box, URL.createObjectURL(await x.blob())); },
        open: () => { location.hash = '#/astro/' + encodeURIComponent(p.id); },
        menu: (anchor) => this.pictureMenu(anchor, p, () => this.home()),
      }),
      footer: h('span', {}, 'Your pictures are in ', h('code', {}, r.root || ''), '. The originals are never changed.'),
    });
    this.homeEl = home.render(this.container);
    api.get(`${B}/jobs`).then((j) => { this.jobs = j.jobs || []; this.renderJobs(); }).catch(() => {});
    this.homeEl.addEventListener('dragover', (e) => { if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) e.preventDefault(); });
    this.homeEl.addEventListener('drop', (e) => { if (!e.dataTransfer.files.length) return; e.preventDefault(); this.upload([...e.dataTransfer.files]); });
  }

  async stackVideo() {
    const job = await stackDialog();
    if (job) { this.jobs = [job, ...(this.jobs || []).filter((j) => j.id !== job.id)]; this.renderJobs(); }
  }

  renderJobs() {
    if (!this.jobsEl) return;
    const shown = (this.jobs || []).filter((j) => ['queued', 'running'].includes(j.state) || (j.state === 'failed' && Date.now() / 1000 - j.made < 3600));
    put(this.jobsEl, shown.map((j) => {
      const pct = j.total ? Math.round((100 * j.done) / j.total) : 0;
      return h('div', { class: 'astro-job' + (j.state === 'failed' ? ' failed' : '') }, icon(j.state === 'failed' ? 'warning' : 'saturn', j.state === 'running' ? '' : ''),
        h('div', { class: 'astro-job-text' },
          h('strong', {}, j.current || j.names.join(', ')),
          h('span', { class: 'muted small-text' }, j.state === 'failed' ? j.error : j.state === 'queued' ? 'Waiting for the stacking before it' : `${j.stage}${j.total ? ' · ' + pct + ' %' : ''}${j.names.length > 1 ? ` · ${j.names.indexOf(j.current) + 1} of ${j.names.length}` : ''}`),
          j.state === 'running' ? h('div', { class: 'sync-progress' }, h('div', { style: { width: pct + '%' } })) : null),
        ['queued', 'running'].includes(j.state) ? button('Stop', { icon: 'close', iconOnly: true, kind: 'ghost small', onclick: () => api.del(`${B}/jobs/${j.id}`).catch((e) => toast(e.message, 'error')) }) : null);
    }));
  }

  pictureMenu(anchor, p, after) {
    menu(anchor, [
      { label: 'Open beside a chat', icon: 'desk-panel', onclick: () => this.hooks.deskChat('astro', p.id, p.title) },
      { label: 'Rename…', icon: 'rename', onclick: async () => { const t = await promptDialog('Rename the picture', 'Name', p.title); if (t) { try { const n = await api.patch(url(p.id), { title: t }); if (this.editor) location.hash = '#/astro/' + encodeURIComponent(n.id); else after(); } catch (e) { toast(e.message, 'error'); } } } },
      { label: 'Note…', icon: 'notes', onclick: () => this.note(p, after) },
      { label: 'Duplicate', icon: 'copy', onclick: async () => { try { await api.post(url(p.id) + '/duplicate', {}); after(); } catch (e) { toast(e.message, 'error'); } } },
      '-',
      { label: 'Delete', icon: 'trash', danger: true, onclick: async () => { if (await confirmDialog('Delete this picture?', `${p.title} goes to the trash of the Astrophoto folder.`, 'Delete', 'danger')) { await api.del(url(p.id)); if (this.editor) this.goHome(); else after(); } } },
    ]);
  }

  async note(p, after) {
    const area = h('textarea', { rows: 5, placeholder: 'Telescope, date, place, exposure, sky…' }, p.note || '');
    const r = await dialog('Note', area, [{ label: 'Cancel' }, { label: 'Save', kind: 'primary', value: () => area.value }]);
    if (typeof r === 'string') { await api.patch(url(p.id), { note: r }).catch((e) => toast(e.message, 'error')); after(); }
  }

  async importFiles() { this.upload(await pickFiles(ACCEPT, true)); }

  async upload(files) {
    const got = await importPictures(files);
    if (got.length === 1) location.hash = '#/astro/' + encodeURIComponent(got[0].id);
    else if (got.length) this.home();
  }

  async open(id) {
    const host = h('div', { class: 'astro-host' });
    this.titleEl = h('h1', {}, id);
    this.subEl = h('div', { class: 'sub' });
    const exportBtn = button('Export', { icon: 'export', kind: 'primary small', onclick: (e) => this.editor && this.editor.exportMenu(e.currentTarget) });
    put(this.container, h('div', { class: 'doc-page astro-page' },
      h('div', { class: 'topbar' }, this.hooks.menuButton(), button('All pictures', { icon: 'arrow-left', iconOnly: true, kind: 'ghost back-btn', onclick: () => this.goHome() }),
        h('div', { class: 'titles' }, this.titleEl, this.subEl),
        h('div', { class: 'row doc-actions' },
          button('Ask Mona', { icon: 'ai', kind: 'ghost small', onclick: () => this.hooks.deskChat('astro', id, id) }),
          exportBtn,
          button('More', { icon: 'more', iconOnly: true, kind: 'ghost', onclick: (e) => this.editor && this.pictureMenu(e.currentTarget, this.editor.info, () => this.editor.reload()) }))),
      host));
    this.editor = new AstroEditor(id, { host, ask: (text, send) => this.hooks.deskChat('astro', id, id, text, send),
      titled: (info) => { this.titleEl.textContent = info.title; put(this.subEl, h('span', { class: 'muted' }, `${info.width} × ${info.height}${info.format ? ' · ' + info.format + (info.bits ? ' ' + info.bits + '-bit' : '') : ''}`)); } });
    try { await this.editor.mount(); } catch (e) { put(host, h('div', { class: 'desk-empty' }, icon('warning'), h('p', {}, e.message))); }
  }

  onEvent(e) {
    if (e.type === 'astro.job' && e.job) {
      const j = e.job;
      this.jobs = [j, ...(this.jobs || []).filter((x) => x.id !== j.id)];
      this.renderJobs();
      if (j.state === 'done' && j.pictures.length && !(this.announced || (this.announced = new Set())).has(j.id)) {
        this.announced.add(j.id);
        notice(`Stacked: ${j.pictures.join(', ')}`, { iconName: 'saturn', seconds: 12, label: 'Open', onclick: () => { location.hash = '#/astro/' + encodeURIComponent(j.pictures[j.pictures.length - 1]); } });
      }
      if (j.state === 'failed' && !(this.announced || (this.announced = new Set())).has(j.id)) { this.announced.add(j.id); toast(`Stacking failed: ${j.error}`, 'error'); }
    }
    if (this.editor) { this.editor.onEvent(e); return; }
    if (this.homeEl && this.homeEl.isConnected && (e.type === 'astro.list' || e.type === 'astro.changed')) {
      clearTimeout(this.timer); this.timer = setTimeout(() => { if (this.homeEl && this.homeEl.isConnected) this.home(); }, 400);
    }
  }
}

// ---------------------------------------------------------------- beside a chat
export class AstroPane {
  constructor(ref, ctx) { this.ref = ref; this.ctx = ctx; }

  async mount(host) {
    const body = h('div', { class: 'astro-host' });
    this.title = h('strong', { class: 'pane-title' }, this.ref);
    host.append(h('div', { class: 'pane-bar' }, icon('saturn'), this.title, h('span', { class: 'spacer' }),
      button('Export', { icon: 'export', iconOnly: true, kind: 'ghost small', onclick: (e) => this.editor.exportMenu(e.currentTarget) }),
      button('Open the Astrophoto page', { icon: 'app-window', iconOnly: true, kind: 'ghost small', onclick: () => { location.hash = '#/astro/' + encodeURIComponent(this.ref); } })), body);
    this.editor = new AstroEditor(this.ref, { host: body, compact: true, ask: (text, send) => this.ctx.ask(text, send),
      titled: (info) => { this.title.textContent = info.title; } });
    await this.editor.mount();
  }

  onEvent(e) { if (this.editor) this.editor.onEvent(e); }
  destroy() { if (this.editor) this.editor.destroy(); }
}

// ---------------------------------------------------------------- the editor
class AstroEditor {
  constructor(id, o) {
    this.id = id; this.o = o;
    this.open = new Set(JSON.parse(localStorage.getItem('mona-astro-open') || '["stretch"]'));
    this.zoom = 'fit';                      // 'fit' | '1:1'
    this.centre = [0.5, 0.5];
    this.showBefore = false;
    this.pending = null;
  }

  async mount() {
    const o = this.o;
    this.img = h('img', { class: 'astro-img', alt: '', draggable: 'false' });
    this.loupe = h('img', { class: 'astro-loupe', alt: '', draggable: 'false', hidden: true });
    this.busy = h('span', { class: 'astro-busy', hidden: true }, icon('refresh', 'spin'));
    this.label = h('span', { class: 'astro-label', hidden: true }, 'Before');
    this.canvas = h('div', { class: 'astro-canvas' }, this.img, this.loupe);
    this.hist = h('canvas', { class: 'astro-hist', width: 256, height: 64, 'aria-label': 'Histogram' });
    this.view = h('div', { class: 'astro-view' }, this.canvas, this.busy, this.label,
      h('div', { class: 'astro-viewbar' },
        this.beforeBtn = button('Before', { icon: 'compare', kind: 'ghost small', onclick: () => this.toggleBefore() }),
        this.zoomBtn = button('1:1', { icon: 'zoom-in', kind: 'ghost small', onclick: () => this.setZoom(this.zoom === 'fit' ? '1:1' : 'fit') }),
        h('span', { class: 'spacer' }), this.hist));
    this.tools = h('div', { class: 'astro-tools' });
    this.stage = h('div', { class: 'astro-stage' + (o.compact ? ' compact' : '') }, this.view, this.tools);
    put(o.host, this.stage);
    this.wireView();
    await this.reload();
  }

  destroy() { this.gone = true; for (const u of [this.imgUrl, this.loupeUrl]) if (u) URL.revokeObjectURL(u); }

  async reload() {
    this.info = await api.get(url(this.id));
    this.recipe = this.info.recipe;
    this.defaults = this.info.defaults;
    if (this.o.titled) this.o.titled(this.info);
    this.renderTools();
    this.drawHist(this.info.histogram);
    await this.loadPicture();
  }

  async loadPicture() {
    const rev = this.info.rev;
    const path = this.showBefore ? `${url(this.id)}/before?f=${encodeURIComponent(JSON.stringify(this.recipe.frame))}` : `${url(this.id)}/preview?rev=${rev}`;
    try {
      const r = await api.request('GET', path, undefined, { raw: true, noCache: false });
      const u = URL.createObjectURL(await r.blob());
      if (this.gone) return;
      await new Promise((ok) => { this.img.onload = ok; this.img.onerror = ok; this.img.src = u; });
      if (this.imgUrl) URL.revokeObjectURL(this.imgUrl);
      this.imgUrl = u;
      this.label.hidden = !this.showBefore;
      if (this.zoom === '1:1') { this.place(); this.loadLoupe(); }
    } catch (e) { toast(e.message, 'error'); }
  }

  // ---- changing a setting: the page shows it at once in the controls, the engine renders, the picture follows
  change(step, key, value, group = '') {
    this.recipe[step][key] = value;
    const ch = { [step]: { [key]: value } };
    if (this.pending && this.pending.group === group && group) Object.assign(this.pending.change[step] = this.pending.change[step] || {}, ch[step]);
    else { if (this.pending) this.flushNow(); this.pending = { change: ch, group }; }
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.flushNow(), 140);
  }

  async flushNow() {
    clearTimeout(this.timer);
    const p = this.pending;
    if (!p) return;
    this.pending = null;
    this.sending = (this.sending || 0) + 1;
    this.busy.hidden = false;
    try {
      const r = await api.request('PUT', url(this.id), { change: p.change, group: p.group, client: CLIENT });
      if (r.changed !== false) {
        this.info.rev = r.rev;
        if (r.histogram) this.drawHist(r.histogram);
        this.info.can_undo = true; this.info.can_redo = false;
        this.renderHead();
        if (!this.pending) await this.loadPicture();
      }
    } catch (e) { toast(e.message, 'error'); }
    this.sending -= 1;
    if (!this.sending) this.busy.hidden = true;
  }

  async act(path, body = {}) {
    this.busy.hidden = false;
    try { await api.post(url(this.id) + path, Object.assign(body, { client: CLIENT })); await this.reload(); } catch (e) { toast(e.message, 'error'); }
    this.busy.hidden = true;
  }

  onEvent(e) {
    if (this.gone) return;
    if (e.type === 'astro.changed' && e.image === this.id && e.client !== CLIENT) {
      clearTimeout(this.evTimer);
      this.evTimer = setTimeout(() => { if (!this.gone) this.reload().catch(() => {}); }, 150);
      if (e.by === 'mona') notice('Mona changed the picture', { iconName: 'ai', seconds: 4, label: 'Undo', onclick: () => this.act('/undo') });
    }
  }

  // ---- the tools
  renderHead() {
    if (!this.head) return;
    put(this.head,
      button('Automatic', { icon: 'sparkle', kind: 'small', title: 'A good start for a stacked picture: gradient, calibration, stretch, noise and colour', onclick: () => this.act('/auto') }),
      h('span', { class: 'spacer' }),
      button('Undo', { icon: 'undo', iconOnly: true, kind: 'ghost small', disabled: !this.info.can_undo, onclick: () => this.act('/undo') }),
      button('Redo', { icon: 'redo', iconOnly: true, kind: 'ghost small', disabled: !this.info.can_redo, onclick: () => this.act('/redo') }));
  }

  renderTools() {
    this.head = h('div', { class: 'params-head astro-head' });
    this.renderHead();
    const groups = STEPS.map((s) => this.group(s));
    const ask = h('textarea', { rows: 2, class: 'astro-ask-text', placeholder: 'Tell Mona what to do with this picture…' });
    const send = () => { const t = ask.value.trim(); if (!t) return; this.o.ask(`Picture “${this.info.title}” in Astrophoto: ${t}`, true); ask.value = ''; };
    ask.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } });
    put(this.tools, this.head, groups,
      h('div', { class: 'astro-ask' }, ask, button('Ask Mona', { icon: 'arrow-up', iconOnly: true, kind: 'primary small', onclick: send })),
      this.info.note ? h('p', { class: 'muted small-text astro-note' }, this.info.note) : null);
  }

  group(s) {
    const p = this.recipe[s.key];
    const details = h('details', { class: 'param-group astro-group' + (s.key === 'frame' || p.on ? ' on' : ''), open: this.open.has(s.key), 'data-step': s.key });
    details.addEventListener('toggle', () => { if (details.open) this.open.add(s.key); else this.open.delete(s.key); try { localStorage.setItem('mona-astro-open', JSON.stringify([...this.open])); } catch {} });
    const sw = s.key === 'frame' ? null : h('label', { class: 'astro-switch', title: p.on ? 'On' : 'Off', onclick: (e) => e.stopPropagation() },
      h('input', { type: 'checkbox', checked: !!p.on, 'aria-label': s.title, onchange: (e) => { this.change(s.key, 'on', e.target.checked); details.classList.toggle('on', e.target.checked); if (e.target.checked && !details.open) details.open = true; } }),
      h('span', { class: 'switch' }));
    details.append(h('summary', { title: s.tip || '' }, icon('chevron-down'), h('span', { class: 'astro-group-title' }, s.title), h('span', { class: 'spacer' }), sw));
    const body = h('div', { class: 'astro-group-body' });
    if (s.key === 'frame') this.frameTools(body);
    else for (const spec of s.params) { const el = this.param(s.key, spec); if (el) body.append(el); }
    if (s.key === 'curves') body.prepend(this.curveEditor());
    details.append(body);
    return details;
  }

  param(step, spec) {
    const [key, label] = spec;
    const p = this.recipe[step];
    const only = spec.length > 6 ? spec[6] : (spec[2] === 'bool' ? spec[3] : null);
    if (only && p.mode !== only) return null;                    // a setting of the other kind of stretch
    if (Array.isArray(spec[2])) {
      const sel = h('select', { 'aria-label': label, onchange: (e) => { this.change(step, key, e.target.value); if (key === 'mode') this.renderTools(); } },
        spec[2].map(([v, l]) => h('option', { value: v, selected: p[key] === v }, l)));
      return h('div', { class: 'param astro-choice' }, h('span', { class: 'param-label' }, label), h('span'), sel);
    }
    if (spec[2] === 'bool') {
      return h('label', { class: 'param astro-bool' }, h('span', { class: 'param-label' }, label), h('span'),
        h('span', { class: 'astro-switch' }, h('input', { type: 'checkbox', checked: !!p[key], onchange: (e) => this.change(step, key, e.target.checked) }), h('span', { class: 'switch' })));
    }
    const [, , min, max, stepSize, kind] = spec;
    const def = this.defaults[step][key];
    const value = h('span', { class: 'astro-value' }, fmt(p[key], kind));
    const reset = button('Back to the default', { icon: 'undo', iconOnly: true, kind: 'ghost small param-reset', onclick: () => { range.value = def; update(def, true); } });
    const row = h('div', { class: 'param' + (p[key] !== def ? ' changed' : '') });
    const range = h('input', { type: 'range', min, max, step: stepSize, value: p[key], 'aria-label': label });
    const update = (v, now = false) => {
      v = Number(v);
      value.textContent = fmt(v, kind);
      range.style.setProperty('--at', `${(100 * (v - min)) / (max - min)}%`);
      row.classList.toggle('changed', v !== def);
      this.change(step, key, v, `${step}.${key}`);
      if (now) this.flushNow();
    };
    range.style.setProperty('--at', `${(100 * (p[key] - min)) / (max - min)}%`);
    range.addEventListener('input', () => update(range.value));
    range.addEventListener('change', () => this.flushNow());
    range.addEventListener('dblclick', () => { range.value = def; update(def, true); });
    row.append(h('span', { class: 'param-label' }, label), reset, value, range);
    return row;
  }

  frameTools(body) {
    const f = this.recipe.frame;
    const cropped = f.crop.join(',') !== '0,0,1,1';
    body.append(h('div', { class: 'row astro-frame' },
      button('Turn left', { icon: 'rotate', iconOnly: true, kind: 'small flip-x', onclick: () => this.frameChange({ rotate: (f.rotate + 270) % 360, crop: [0, 0, 1, 1] }) }),
      button('Turn right', { icon: 'rotate', iconOnly: true, kind: 'small', onclick: () => this.frameChange({ rotate: (f.rotate + 90) % 360, crop: [0, 0, 1, 1] }) }),
      button('Mirror left to right', { icon: 'flip-h', iconOnly: true, kind: 'small' + (f.flip_h ? ' active' : ''), onclick: () => this.frameChange({ flip_h: !f.flip_h, crop: [0, 0, 1, 1] }) }),
      button('Mirror top to bottom', { icon: 'flip-v', iconOnly: true, kind: 'small' + (f.flip_v ? ' active' : ''), onclick: () => this.frameChange({ flip_v: !f.flip_v, crop: [0, 0, 1, 1] }) }),
      button(cropped ? 'Change the crop' : 'Crop', { icon: 'crop', kind: 'small', onclick: () => this.cropMode() }),
      cropped ? button('No crop', { kind: 'ghost small', onclick: () => this.frameChange({ crop: [0, 0, 1, 1] }) }) : null));
  }

  async frameChange(ch) {
    Object.assign(this.recipe.frame, ch);
    this.pending = { change: { frame: ch }, group: '' };
    await this.flushNow();
    this.renderTools();
  }

  // ---- crop: a frame with handles over the uncropped picture
  async cropMode() {
    if (this.cropping) return;
    this.setZoom('fit');
    this.cropping = true;
    const r = await api.request('GET', `${url(this.id)}/before?crop=0&rev=${this.info.rev}`, undefined, { raw: true });
    const u = URL.createObjectURL(await r.blob());
    const pic = h('img', { class: 'astro-crop-img', alt: '', draggable: 'false', src: u });
    let box = this.recipe.frame.crop.slice();
    const rect = h('div', { class: 'astro-crop-box' }, ...['nw', 'ne', 'sw', 'se'].map((c) => h('span', { class: 'astro-handle ' + c, 'data-h': c })));
    let ratio = 0;
    const ratios = [['Free', 0], ['1:1', 1], ['4:5', 4 / 5], ['3:2', 3 / 2], ['16:9', 16 / 9]];
    const W = () => pic.clientWidth, H = () => pic.clientHeight;
    const draw = () => Object.assign(rect.style, { left: `${box[0] * 100}%`, top: `${box[1] * 100}%`, width: `${(box[2] - box[0]) * 100}%`, height: `${(box[3] - box[1]) * 100}%` });
    const fitRatio = () => {
      if (!ratio) return;
      const w = (box[2] - box[0]) * W(), want = (w / ratio) / H(), cy = (box[1] + box[3]) / 2;
      let hh = Math.min(want, 1), ww = (hh * H() * ratio) / W();
      if (ww > 1) { ww = 1; hh = (W() / ratio) / H(); }
      const cx = (box[0] + box[2]) / 2;
      box = [Math.max(0, Math.min(1 - ww, cx - ww / 2)), Math.max(0, Math.min(1 - hh, cy - hh / 2)), 0, 0];
      box[2] = box[0] + ww; box[3] = box[1] + hh;
    };
    const frameEl = h('div', { class: 'astro-crop-frame' }, pic, rect);
    const wrap = h('div', { class: 'astro-crop' }, frameEl);
    const size = () => {                                          // the frame is exactly the picture, as large as fits
      const nw = pic.naturalWidth || 1, nh = pic.naturalHeight || 1;
      const k = Math.min((wrap.clientWidth - 36) / nw, (wrap.clientHeight - 36) / nh);
      Object.assign(frameEl.style, { width: `${Math.max(40, nw * k)}px`, height: `${Math.max(40, nh * k)}px` });
    };
    const watch = new ResizeObserver(size);
    const bar = h('div', { class: 'astro-crop-bar' },
      h('select', { 'aria-label': 'Proportions', onchange: (e) => { ratio = Number(e.target.value); fitRatio(); draw(); } }, ratios.map(([l, v]) => h('option', { value: v }, l))),
      h('span', { class: 'spacer' }),
      button('Cancel', { kind: 'small', onclick: () => end(false) }),
      button('Crop', { icon: 'check', kind: 'primary small', onclick: () => end(true) }));
    this.view.append(wrap, bar);
    pic.onload = () => { size(); draw(); };
    watch.observe(wrap);
    draw();
    let drag = null;
    rect.addEventListener('pointerdown', (e) => {
      e.preventDefault(); rect.setPointerCapture(e.pointerId);
      drag = { h: e.target.dataset.h || 'move', x: e.clientX, y: e.clientY, start: box.slice() };
    });
    rect.addEventListener('pointermove', (e) => {
      if (!drag) return;
      const dx = (e.clientX - drag.x) / W(), dy = (e.clientY - drag.y) / H();
      const s = drag.start, min = 0.03;
      let [x0, y0, x1, y1] = s;
      if (drag.h === 'move') { const w = x1 - x0, hh = y1 - y0; x0 = Math.max(0, Math.min(1 - w, x0 + dx)); y0 = Math.max(0, Math.min(1 - hh, y0 + dy)); x1 = x0 + w; y1 = y0 + hh; }
      else {
        if (drag.h.includes('w')) x0 = Math.max(0, Math.min(x1 - min, x0 + dx));
        if (drag.h.includes('e')) x1 = Math.min(1, Math.max(x0 + min, x1 + dx));
        if (drag.h.includes('n')) y0 = Math.max(0, Math.min(y1 - min, y0 + dy));
        if (drag.h.includes('s')) y1 = Math.min(1, Math.max(y0 + min, y1 + dy));
        if (ratio) {                                              // keep the proportions: the height follows the width
          const hh = ((x1 - x0) * W()) / ratio / H();
          if (drag.h.includes('n')) y0 = Math.max(0, y1 - hh); else y1 = Math.min(1, y0 + hh);
        }
      }
      box = [x0, y0, x1, y1];
      draw();
    });
    rect.addEventListener('pointerup', () => { drag = null; });
    const end = async (apply) => {
      watch.disconnect(); wrap.remove(); bar.remove(); URL.revokeObjectURL(u); this.cropping = false;
      if (apply) await this.frameChange({ crop: box.map((v) => Math.round(v * 10000) / 10000) });
    };
  }

  // ---- curves: drag the points, tap to add one, drag one out of the box to remove it
  curveEditor() {
    const c = h('canvas', { class: 'astro-curve', width: 280, height: 280, 'aria-label': 'Curve' });
    let ch = 'all';
    const pts = () => this.recipe.curves.points[ch];
    const tabs = h('div', { class: 'astro-curve-tabs', role: 'tablist' }, [['all', 'All'], ['r', 'Red'], ['g', 'Green'], ['b', 'Blue']].map(([k, l]) =>
      h('button', { type: 'button', class: 'chip' + (k === ch ? ' on' : ''), onclick: (e) => { ch = k; tabs.querySelectorAll('.chip').forEach((x) => x.classList.remove('on')); e.currentTarget.classList.add('on'); paint(); } }, l)));
    const colour = () => ({ all: getComputedStyle(c).color, r: '#d9534f', g: '#4caf50', b: '#4f7fd9' }[ch]);
    const paint = () => {
      const g = c.getContext('2d'), w = c.width, hh = c.height;
      g.clearRect(0, 0, w, hh);
      g.strokeStyle = 'rgba(128,128,128,.25)'; g.lineWidth = 1;
      for (let i = 1; i < 4; i++) { g.beginPath(); g.moveTo((w * i) / 4, 0); g.lineTo((w * i) / 4, hh); g.moveTo(0, (hh * i) / 4); g.lineTo(w, (hh * i) / 4); g.stroke(); }
      const hist = this.lastHist && this.lastHist[ch === 'all' ? 'l' : ch];
      if (hist) { g.fillStyle = 'rgba(128,128,128,.18)'; hist.forEach((v, i) => { const x = (i / hist.length) * w; g.fillRect(x, hh - v * hh * 0.9, w / hist.length + 0.5, v * hh * 0.9); }); }
      const p = pts();
      g.strokeStyle = colour(); g.lineWidth = 2; g.beginPath();
      for (let i = 0; i <= 100; i++) { const x = i / 100, y = monotone(p, x); if (i) g.lineTo(x * w, hh - y * hh); else g.moveTo(x * w, hh - y * hh); }
      g.stroke();
      g.fillStyle = getComputedStyle(c).backgroundColor || '#fff';
      for (const [x, y] of p) { g.beginPath(); g.arc(x * w, hh - y * hh, 6, 0, Math.PI * 2); g.fill(); g.stroke(); }
    };
    this.paintCurve = paint;
    let drag = -1;
    const at = (e) => { const r = c.getBoundingClientRect(); return [(e.clientX - r.left) / r.width, 1 - (e.clientY - r.top) / r.height]; };
    c.addEventListener('pointerdown', (e) => {
      const [x, y] = at(e), p = pts();
      drag = p.findIndex(([px, py]) => Math.hypot(px - x, py - y) < 0.06);
      if (drag < 0) { p.push([x, y]); p.sort((a, b) => a[0] - b[0]); drag = p.findIndex(([px, py]) => px === x && py === y); }
      c.setPointerCapture(e.pointerId); paint();
    });
    c.addEventListener('pointermove', (e) => {
      if (drag < 0) return;
      const [x, y] = at(e), p = pts();
      const out = x < -0.08 || x > 1.08 || y < -0.08 || y > 1.08;
      if (out && drag > 0 && drag < p.length - 1) { p.splice(drag, 1); drag = -1; paint(); this.sendCurve(); return; }
      const lo = drag > 0 ? p[drag - 1][0] + 0.01 : 0, hi = drag < p.length - 1 ? p[drag + 1][0] - 0.01 : 1;
      p[drag] = [drag === 0 ? 0 : drag === p.length - 1 ? 1 : Math.max(lo, Math.min(hi, x)), Math.max(0, Math.min(1, y))];
      if (drag === 0 || drag === p.length - 1) p[drag][0] = Math.max(lo, Math.min(hi, x));
      paint(); this.sendCurve();
    });
    c.addEventListener('pointerup', () => { drag = -1; this.flushNow(); });
    c.addEventListener('dblclick', () => { this.recipe.curves.points[ch] = [[0, 0], [1, 1]]; paint(); this.sendCurve(); this.flushNow(); });
    setTimeout(paint, 0);
    return h('div', { class: 'astro-curves' }, tabs, c, h('p', { class: 'muted small-text' }, 'Tap to add a point, drag it out to remove it, double-click to start again.'));
  }

  sendCurve() {
    const pts = clone(this.recipe.curves.points);
    this.change('curves', 'points', pts, 'curves.points');
    if (!this.recipe.curves.on) {                         // drawing a curve turns Curves on
      this.change('curves', 'on', true, 'curves.points');
      const g = this.tools.querySelector('.astro-group[data-step="curves"]');
      if (g) { g.classList.add('on'); const box = g.querySelector('summary input'); if (box) box.checked = true; }
    }
  }

  drawHist(hist) {
    this.lastHist = hist;
    if (this.paintCurve) this.paintCurve();
    const c = this.hist, g = c.getContext('2d');
    g.clearRect(0, 0, c.width, c.height);
    if (!hist) return;
    const n = hist.l.length, w = c.width, hh = c.height;
    g.globalCompositeOperation = 'source-over';
    g.fillStyle = 'rgba(128,128,128,.35)';
    hist.l.forEach((v, i) => g.fillRect((i / n) * w, hh - v * hh, w / n + 0.5, v * hh));
    for (const [k, col] of [['r', '217,83,79'], ['g', '76,175,80'], ['b', '79,127,217']]) {
      g.strokeStyle = `rgba(${col},.9)`; g.lineWidth = 1.2; g.beginPath();
      hist[k].forEach((v, i) => { const x = ((i + 0.5) / n) * w, y = hh - v * hh; if (i) g.lineTo(x, y); else g.moveTo(x, y); });
      g.stroke();
    }
    c.title = `Clipped: ${(hist.clipped_black * 100).toFixed(1)} % black, ${(hist.clipped_white * 100).toFixed(1)} % white`;
  }

  // ---- looking: fit, or 1:1 (drag to move; the full-size part is fetched where you stop)
  toggleBefore() {
    this.showBefore = !this.showBefore;
    this.beforeBtn.classList.toggle('active', this.showBefore);
    this.loadPicture();
  }

  setZoom(z) {
    this.zoom = z;
    this.zoomBtn.classList.toggle('active', z === '1:1');
    this.canvas.classList.toggle('zoomed', z === '1:1');
    this.loupe.hidden = true;
    this.place();
    if (z === '1:1') this.loadLoupe();
  }

  framed() { return this.info.framed_size || [this.info.width, this.info.height]; }

  place() {
    if (this.zoom === 'fit') { this.img.style.transform = ''; this.img.style.width = ''; this.img.style.height = ''; this.loupe.hidden = true; return; }
    const [W, H] = this.framed();
    const vw = this.canvas.clientWidth, vh = this.canvas.clientHeight;
    const k = 1 / (window.devicePixelRatio || 1);             // one picture pixel per screen pixel
    const left = vw / 2 - this.centre[0] * W * k, top = vh / 2 - this.centre[1] * H * k;
    Object.assign(this.img.style, { width: `${W * k}px`, height: `${H * k}px`, transform: `translate(${left}px, ${top}px)` });
  }

  async loadLoupe() {
    if (this.zoom !== '1:1' || this.showBefore) { this.loupe.hidden = true; return; }
    const [W, H] = this.framed();
    const dpr = window.devicePixelRatio || 1;
    const vw = this.canvas.clientWidth * dpr, vh = this.canvas.clientHeight * dpr;
    const bw = Math.min(1, vw / W), bh = Math.min(1, vh / H);
    const x0 = Math.max(0, Math.min(1 - bw, this.centre[0] - bw / 2)), y0 = Math.max(0, Math.min(1 - bh, this.centre[1] - bh / 2));
    const box = [x0, y0, x0 + bw, y0 + bh];
    const n = (this.loupeN = (this.loupeN || 0) + 1);
    this.busy.hidden = false;
    try {
      const r = await api.request('GET', `${url(this.id)}/region?box=${box.map((v) => v.toFixed(5)).join(',')}&rev=${this.info.rev}`, undefined, { raw: true, noCache: true });
      const u = URL.createObjectURL(await r.blob());
      if (n !== this.loupeN || this.gone || this.zoom !== '1:1') { URL.revokeObjectURL(u); return; }
      await new Promise((ok) => { this.loupe.onload = ok; this.loupe.onerror = ok; this.loupe.src = u; });
      if (this.loupeUrl) URL.revokeObjectURL(this.loupeUrl);
      this.loupeUrl = u;
      const k = 1 / dpr, vw2 = this.canvas.clientWidth, vh2 = this.canvas.clientHeight;
      const left = vw2 / 2 - this.centre[0] * W * k + x0 * W * k, top = vh2 / 2 - this.centre[1] * H * k + y0 * H * k;
      Object.assign(this.loupe.style, { width: `${this.loupe.naturalWidth * k}px`, height: `${this.loupe.naturalHeight * k}px`, transform: `translate(${left}px, ${top}px)` });
      this.loupe.hidden = false;
    } catch (e) { toast(e.message, 'error'); }
    if (!this.sending) this.busy.hidden = true;
  }

  wireView() {
    let drag = null;
    const c = this.canvas;
    c.addEventListener('dblclick', (e) => {
      if (this.zoom === 'fit') {
        const r = this.img.getBoundingClientRect();
        this.centre = [Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)), Math.max(0, Math.min(1, (e.clientY - r.top) / r.height))];
        this.setZoom('1:1');
      } else this.setZoom('fit');
    });
    c.addEventListener('pointerdown', (e) => {
      if (this.zoom !== '1:1') return;
      e.preventDefault(); c.setPointerCapture(e.pointerId);
      drag = { x: e.clientX, y: e.clientY, centre: this.centre.slice() };
    });
    c.addEventListener('pointermove', (e) => {
      if (!drag) return;
      const [W, H] = this.framed(), k = 1 / (window.devicePixelRatio || 1);
      this.centre = [Math.max(0, Math.min(1, drag.centre[0] - (e.clientX - drag.x) / (W * k))), Math.max(0, Math.min(1, drag.centre[1] - (e.clientY - drag.y) / (H * k)))];
      this.loupe.hidden = true;
      this.place();
    });
    const up = () => { if (drag) { drag = null; this.loadLoupe(); } };
    c.addEventListener('pointerup', up); c.addEventListener('pointercancel', up);
    this.resize = new ResizeObserver(() => { if (this.zoom === '1:1') { this.place(); clearTimeout(this.rt); this.rt = setTimeout(() => this.loadLoupe(), 250); } });
    this.resize.observe(c);
  }

  // ---- export: Mona saves the file, asking where first
  exportMenu(anchor) {
    const f = this.info.formats || {};
    menu(anchor, Object.entries(f).map(([k, label]) => ({ label, icon: k.startsWith('tif') || k === 'fits' ? 'file-image' : 'image', onclick: () => this.export(k) })));
  }

  async export(fmt_) {
    await this.flushNow();
    const ext = { tif16: '.tif', tif32: '.tif', png16: '.png', png: '.png', jpg: '.jpg', fits: '.fits' }[fmt_];
    const mime = { '.tif': 'image/tiff', '.png': 'image/png', '.jpg': 'image/jpeg', '.fits': 'application/fits' }[ext];
    const t = notice('Preparing the full-size picture…', { iconName: 'export', seconds: 300 });
    try {
      await saveAs(this.info.title + ext, mime, async () => (await api.request('GET', `${url(this.id)}/export?format=${fmt_}`, undefined, { raw: true, noCache: true })).blob(), { pickFirst: true });
    } catch (e) { if (e && e.name !== 'AbortError') toast(e.message, 'error'); }
    if (t && t.remove) t.remove();
  }
}

// the same curve as the engine's (monotone cubic), to draw it
function monotone(pts, x) {
  const n = pts.length;
  if (x <= pts[0][0]) return pts[0][1];
  if (x >= pts[n - 1][0]) return pts[n - 1][1];
  const d = [], m = [];
  for (let i = 0; i < n - 1; i++) d.push((pts[i + 1][1] - pts[i][1]) / Math.max(1e-6, pts[i + 1][0] - pts[i][0]));
  m[0] = d[0]; m[n - 1] = d[n - 2];
  for (let i = 1; i < n - 1; i++) m[i] = d[i - 1] * d[i] <= 0 ? 0 : 2 / (1 / d[i - 1] + 1 / d[i]);
  let i = 0;
  while (i < n - 2 && x > pts[i + 1][0]) i++;
  const hgt = pts[i + 1][0] - pts[i][0], t = (x - pts[i][0]) / hgt;
  const h00 = 2 * t ** 3 - 3 * t ** 2 + 1, h10 = t ** 3 - 2 * t ** 2 + t, h01 = -2 * t ** 3 + 3 * t ** 2, h11 = t ** 3 - t ** 2;
  return Math.max(0, Math.min(1, h00 * pts[i][1] + h10 * hgt * m[i] + h01 * pts[i + 1][1] + h11 * hgt * m[i + 1]));
}

export { AstroEditor };
