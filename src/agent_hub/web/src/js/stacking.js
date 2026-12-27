// 0.30.1: the stacking screen. A planet's video plays while Mona looks for the planet, and what she follows is drawn on
// it. Pause on any frame to resize the square cut out around the planet, move it, or draw around the planet to show it;
// then look through the cut-outs, take the bad ones out, and stack exactly the ones left.
import { api } from './api.js';
import { h, icon, button, toast, notice, menu, put, confirmDialog, dialog } from './ui.js';
import { chooseFolder } from './home.js';
import { pickFiles } from './latex.js';

const B = '/api/v1/astro';
const CHUNK = 8 * 1024 * 1024;
const VIDEO = '.ser,.avi,.mp4,.mov,.mkv,.m4v,.webm,.mpg,.mpeg,.wmv';
const NS = 'http://www.w3.org/2000/svg';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const live = (path) => api.request('GET', path, undefined, { noCache: true });

// ---------------------------------------------------------------- sending files (big files in parts: phones too)
export async function sendFile(f, verb = 'Importing') {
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

// ---------------------------------------------------------------- the settings
const DEFAULTS = { keep: 25, box: 0, weight_power: 1.5, threshold: 0.35, margin: 1.45, max_frames: 0, step: 1, local: true, local_weights: true, rgb_align: true, debayer: 'auto' };
const KEEP = ['keep', 'Sharpest frames kept', 1, 100, 1, 'pct', 'Fewer is sharper but noisier: 10–30 % is usual, 5 % for long videos in steady air'];
const STACKING = [
  ['box', 'Alignment box', 0, 128, 2, 'auto', 'Smaller boxes follow the wobble of the air more closely, larger ones are steadier'],
  ['weight_power', 'How much the sharpest win', 0, 4, 0.1, '', 'Each part of the picture takes more from the frames that are sharp there'],
];
const FINDING = [
  ['threshold', 'Edge of the planet', 0.05, 0.9, 0.01, 'frac', 'Between the sky and the brightest part of the planet: lower takes in its faint rim'],
  ['max_frames', 'Read at most', 0, 20000, 100, 'all', 'Frames'],
  ['step', 'Read one frame out of', 1, 10, 1, '', ''],
];
const say = { pct: (v) => v + ' %', frac: (v) => Math.round(v * 100) + ' %', auto: (v) => (v ? v + ' px' : 'Automatic'), all: (v) => (v ? String(v) : 'All'), '': (v) => String(Math.round(v * 100) / 100) };

function saved() { try { return Object.assign({}, DEFAULTS, JSON.parse(localStorage.getItem('mona-stack-options') || '{}')); } catch { return { ...DEFAULTS }; } }

function slider([key, label, min, max, step, kind, hint], values, changed) {
  const val = h('span', { class: 'astro-value' }, say[kind](values[key]));
  const r = h('input', { type: 'range', min, max, step, value: values[key], 'aria-label': label });
  const at = () => r.style.setProperty('--at', `${(100 * (r.value - min)) / (max - min)}%`);
  at();
  r.addEventListener('input', () => { val.textContent = say[kind](Number(r.value)); at(); changed(key, Number(r.value)); });
  return h('div', { class: 'param', title: hint || '' }, h('span', { class: 'param-label' }, label), h('span'), val, r);
}

function switchRow(key, label, on, changed, hint = '') {
  return h('label', { class: 'param astro-bool', title: hint }, h('span', { class: 'param-label' }, label), h('span'),
    h('span', { class: 'astro-switch' }, h('input', { type: 'checkbox', checked: !!on, onchange: (e) => changed(key, e.target.checked) }), h('span', { class: 'switch' })));
}

const el = (name, attrs = {}) => { const e = document.createElementNS(NS, name); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };

// ---------------------------------------------------------------- the screen
export class StackStudio {
  constructor(id, container, hooks) {
    this.id = id; this.container = container; this.hooks = hooks;
    this.video = 0; this.recs = new Map(); this.used = new Set(); this.picks = {}; this.cuts = new Map();
    this.zoom = null;                    // null: the whole frame; {x, y, w, follow}
    this.bright = false; this.drawing = false; this.tab = 'frames'; this.filter = 'in'; this.sort = 'sharp';
  }

  destroy() { this.gone = true; this.loopN = 0; if (this.watch) this.watch.disconnect(); if (this.seen) this.seen.disconnect(); document.removeEventListener('keydown', this.onKey); }
  get u() { return `${B}/sessions/${this.id}`; }

  async mount() {
    this.titleEl = h('h1', {}, 'Stack a planet video');
    this.subEl = h('div', { class: 'sub muted' });
    this.actions = h('div', { class: 'row doc-actions' });
    this.host = h('div', { class: 'astro-host' });
    put(this.container, h('div', { class: 'doc-page astro-page stack-page' },
      h('div', { class: 'topbar' }, this.hooks.menuButton(), button('Astrophoto', { icon: 'arrow-left', iconOnly: true, kind: 'ghost back-btn', onclick: () => { location.hash = '#/astro'; } }),
        h('div', { class: 'titles' }, this.titleEl, this.subEl), this.actions), this.host));
    if (this.id === 'new') { this.chooser(); return; }
    let s;
    try { s = await live(this.u + '?video=0'); } catch (e) { put(this.host, h('div', { class: 'desk-empty' }, icon('warning'), h('p', {}, e.message), button('Choose a video', { onclick: () => { location.hash = '#/astro/stack:new'; } }))); return; }
    if (this.gone) return;
    this.build();
    this.take(s);
    if (s.state === 'running') this.loop();
    else await this.go(s.state === 'ready' ? 0 : s.at);
  }

  // ---- which video
  chooser() {
    const start = async (body) => {
      try { const s = await api.post(`${B}/sessions`, { ...body, options: saved() }); if (!this.gone) location.replace('#/astro/stack:' + s.id); } catch (e) { toast(e.message, 'error'); }
    };
    const send = async (files) => {
      files = files.filter((f) => VIDEO.split(',').includes('.' + f.name.split('.').pop().toLowerCase()) || (toast(`${f.name}: a video (SER, AVI, MP4, MOV, MKV …)`, 'error'), false));
      if (!files.length) return;
      box.classList.add('sending');
      const uploads = [];
      try { for (const f of files) uploads.push({ upload: await sendFile(f, 'Sending'), name: f.name }); } catch (e) { toast(e.message, 'error'); box.classList.remove('sending'); return; }
      await start({ uploads });
      box.classList.remove('sending');
    };
    const server = async () => {
      const folder = await chooseFolder('The folder with the videos');
      if (!folder) return;
      if (VIDEO.split(',').some((x) => folder.toLowerCase().endsWith(x))) { await start({ paths: [folder] }); return; }
      let r;
      try { r = await live(`${B}/videos?path=` + encodeURIComponent(folder)); } catch (e) { toast(e.message, 'error'); return; }
      if (!r.videos.length && r.pictures) { await start({ paths: [r.path] }); return; }
      if (!r.videos.length) { toast('No video in this folder', 'error'); return; }
      const picks = r.videos.map((v) => ({ v, on: true }));
      if (picks.length > 1) {
        const ok = await dialog('Which videos?', h('div', { class: 'astro-stack-pick' }, picks.map((p) => h('label', { class: 'row' },
          h('input', { type: 'checkbox', checked: true, onchange: (e) => { p.on = e.target.checked; } }), h('span', {}, p.v.name), h('span', { class: 'muted small-text' }, (p.v.size / 1e6).toFixed(0) + ' MB')))),
        [{ label: 'Cancel' }, { label: 'Open', kind: 'primary', value: () => 'ok' }]);
        if (ok !== 'ok') return;
      }
      const paths = picks.filter((p) => p.on).map((p) => p.v.path);
      if (paths.length) await start({ paths });
    };
    const box = h('div', { class: 'stack-choose' }, icon('saturn'), h('h2', {}, 'Choose the video'),
      h('p', { class: 'muted' }, 'A planet, the Moon or the Sun, tracked or not. You then watch Mona find it, and can correct her.'),
      h('div', { class: 'row' }, button('Videos from this device…', { icon: 'upload', kind: 'primary', onclick: async () => send(await pickFiles(VIDEO, true)) }),
        button('A folder on the server…', { icon: 'folder-open', onclick: server })));
    box.addEventListener('dragover', (e) => e.preventDefault());
    box.addEventListener('drop', (e) => { e.preventDefault(); send([...e.dataTransfer.files]); });
    put(this.host, box);
  }

  // ---- the parts of the screen
  build() {
    this.svg = el('svg', { class: 'stack-svg', preserveAspectRatio: 'xMidYMid meet' });
    this.image = el('image', { x: 0, y: 0 });
    this.trail = el('path', { class: 'stack-trail' });
    this.ring = el('circle', { class: 'stack-ring' });
    this.rect = el('rect', { class: 'stack-region' });
    this.handles = ['nw', 'ne', 'sw', 'se'].map((c) => el('rect', { class: 'stack-handle ' + c, 'data-corner': c }));
    this.shape = el('path', { class: 'stack-shape' });
    this.svg.append(this.image, this.trail, this.ring, this.rect, ...this.handles, this.shape);
    this.said = h('div', { class: 'stack-said', role: 'status' });
    this.after = h('div', { class: 'stack-after', hidden: true });
    this.time = h('canvas', { class: 'stack-time', role: 'slider', 'aria-label': 'Frames', tabindex: 0 });
    this.playBtn = h('span'); this.count = h('span', { class: 'stack-count' });
    this.speedEl = h('select', { 'aria-label': 'Speed', title: 'Speed', onchange: (e) => this.patch({ speed: Number(e.target.value) }) },
      [[0.25, '¼×'], [1, '1×'], [4, '4×'], [0, 'Fastest']].map(([v, l]) => h('option', { value: v }, l)));
    this.drawBtn = button('Draw around the planet', { icon: 'draw-around', kind: 'ghost small', onclick: () => this.draw(!this.drawing) });
    this.zoomBtn = button('Zoom on the planet', { icon: 'zoom-in', iconOnly: true, kind: 'ghost small', onclick: () => this.toggleZoom() });
    this.brightBtn = button('Brighten (only to see better)', { icon: 'sun', iconOnly: true, kind: 'ghost small', onclick: () => { this.bright = !this.bright; this.brightBtn.classList.toggle('active', this.bright); if (this.state !== 'running') this.go(this.at); } });
    this.view = h('div', { class: 'astro-view stack-view' }, h('div', { class: 'stack-canvas' }, this.svg, this.said, this.after), this.time,
      h('div', { class: 'astro-viewbar' },
        button('Frame before', { icon: 'chevron-left', iconOnly: true, kind: 'ghost small', onclick: () => this.step(-1) }), this.playBtn,
        button('Next frame', { icon: 'chevron-right', iconOnly: true, kind: 'ghost small', onclick: () => this.step(1) }),
        this.stopBtn = button('Stop: keep what was found so far', { icon: 'stop', iconOnly: true, kind: 'ghost small', onclick: () => this.stop() }), this.count,
        h('span', { class: 'spacer' }), this.drawBtn, this.zoomBtn, this.brightBtn, this.speedEl));
    this.tools = h('div', { class: 'astro-tools stack-tools' });
    this.chips = h('div', { class: 'stack-videos', role: 'tablist' });
    this.progress = h('div', { class: 'stack-progress', hidden: true });
    put(this.host, this.chips, this.progress, h('div', { class: 'astro-stage' }, this.view, this.tools));
    this.wire();
    this.seen = new IntersectionObserver((list) => { for (const x of list) if (x.isIntersecting) { this.want.add(x.target.frame); this.seen.unobserve(x.target); } this.fetchCuts(); }, { rootMargin: '300px' });
    this.want = new Set();
    this.watch = new ResizeObserver(() => { this.paint(); this.paintTime(); });
    this.watch.observe(this.view);
  }

  take(s) {                                       // everything about one video, from the engine
    this.s = s; this.video = s.video; this.W = s.width; this.H = s.height;
    this.recs = new Map(s.records.map((r) => [r[0], r]));
    this.used = new Set(s.used); this.picks = s.picks; this.options = s.options; this.region = s.region; this.speed = s.speed;
    this.status(s);
    this.titleEl.textContent = s.videos[this.video].name;
    this.speedEl.value = String(s.speed);
    this.image.setAttribute('width', this.W); this.image.setAttribute('height', this.H);
    put(this.chips, s.videos.length > 1 ? [s.videos.map((v, i) => h('button', { type: 'button', role: 'tab', class: 'chip' + (i === this.video ? ' on' : ''), title: v.searched ? '' : 'Not searched yet: Mona does it when stacking', onclick: () => this.other(i) }, v.name, v.searched ? null : h('span', { class: 'muted' }, ' ·'))),
      h('label', { class: 'row stack-together', title: 'Only if the planet barely turned between the videos; otherwise each video gives its own picture' }, h('input', { type: 'checkbox', checked: s.together, onchange: (e) => this.patch({ together: e.target.checked }) }), 'One picture from all')] : []);
    this.renderTools();
    this.renderHead();
  }

  status(s) {
    for (const k of ['state', 'head', 'count', 'found', 'cut', 'lost', 'side', 'error', 'again_from']) if (s[k] !== undefined) this[k === 'count' ? 'total' : k] = s[k];
    this.renderState();
  }

  async reload() {
    for (;;) {
      const n = this.changes, s = await live(`${this.u}?video=${this.video}`);
      if (this.gone) return s;
      if (n !== this.changes) continue;                         // 0.31: something was changed meanwhile: this answer is older
      this.take(s);
      return s;
    }
  }

  async other(i) {
    if (i === this.video) return;
    this.loopN = 0; this.zoom = null; this.cuts.clear(); this.after.hidden = true; this.draw(false);
    const s = await live(`${this.u}?video=${i}`);
    this.take(s);
    if (s.state === 'running') this.loop(); else await this.go(s.state === 'ready' ? 0 : s.at);
  }

  // ---- playing
  async search(body) {
    try { this.status(await api.post(this.u + '/search', { video: this.video, ...body })); return true; } catch (e) { toast(e.message, 'error'); return false; }
  }

  async play(from) {
    this.after.hidden = true; this.draw(false);
    if (await this.search({ do: 'play', ...(from === undefined ? {} : { from }) })) { this.cuts.clear(); await this.reload(); this.loop(); }
  }

  async halt(how) {
    this.loopN = 0;
    const n = this.goN;                           // going to another frame meanwhile wins
    if (!(await this.search({ do: how }))) return;
    await this.reload();
    if (this.goN === n) await this.go(Math.max(0, this.head));
  }

  pause() { return this.halt('pause'); }
  stop() { return this.halt('stop'); }

  async again() {
    if (Object.keys(this.picks).length && !(await confirmDialog('Search again?', 'The frames you took out or put back are forgotten.', 'Search again'))) return;
    await this.play(0);
  }

  async loop() {
    const n = this.loopN = (this.loops = (this.loops || 0) + 1);
    let after = -1, t1 = 0;
    for (const i of this.recs.keys()) after = Math.max(after, i);
    while (this.loopN === n && !this.gone) {
      const t0 = Date.now();
      let r;
      try { r = await live(`${this.u}/live?video=${this.video}&after=${after}&width=${Math.min(1280, Math.round(this.view.clientWidth * (window.devicePixelRatio || 1)))}&bright=${this.bright ? 1 : 0}`); } catch (e) { if (this.loopN === n) toast(e.message, 'error'); return; }
      if (this.loopN !== n || this.gone) return;
      for (const x of r.records) { this.recs.set(x[0], x); after = Math.max(after, x[0]); }
      this.status(r);
      if (r.image) await this.show(r.frame, r.rec, r.image, false);
      this.paintTime();
      if (Date.now() - t1 > 900) { t1 = Date.now(); this.renderFrames(); this.renderHead(); }
      if (r.state !== 'running') {
        this.loopN = 0;
        await this.reload();
        if (r.error) toast(r.error, 'error');
        const best = [...this.recs.values()].reduce((a, b) => (this.used.has(b[0]) && (!a || b[4] > a[4]) ? b : a), null);
        await this.go(r.state === 'done' && best ? best[0] : this.head);      // found: the sharpest frame
        return;
      }
      await sleep(Math.max(0, 55 - (Date.now() - t0)));
    }
  }

  async show(i, rec, b64, guess) {
    const src = 'data:image/jpeg;base64,' + b64;
    const pre = new Image();
    pre.src = src;
    try { await pre.decode(); } catch {}
    if (this.gone) return;
    this.image.setAttribute('href', src);
    this.at = i; this.rec = rec; this.guess = guess;
    if (this.zoom && this.zoom.follow && rec && rec[5] & 1) { this.zoom.x = rec[1]; this.zoom.y = rec[2]; }
    this.paint();
    this.count.textContent = `${i + 1} / ${this.total}`;
  }

  async go(i, fresh = false) {                    // any frame, standing still
    i = Math.max(0, Math.min(i, this.total - 1));
    const n = this.goN = (this.goN || 0) + 1;
    try {
      const r = await live(`${this.u}/look?video=${this.video}&frame=${i}&width=${this.zoom ? 3200 : 1600}&bright=${this.bright ? 1 : 0}&fresh=${fresh ? 1 : 0}`);
      if (n !== this.goN || this.gone || this.loopN) return;
      if (!r.guess) this.recs.set(i, r.rec);
      this.status(r);
      await this.show(r.frame, r.rec, r.image, r.guess);
      this.paintTime(); this.markTile();
    } catch (e) { toast(e.message, 'error'); }
  }

  async step(d) { if (this.state === 'running') await this.pause(); await this.go(this.at + d); }

  // ---- correcting
  draw(on) {
    if (on && this.state === 'running') { this.pause().then(() => this.draw(true)); return; }
    this.drawing = on;
    this.drawBtn.classList.toggle('active', on);
    this.svg.classList.toggle('drawing', on);
    this.shape.setAttribute('d', '');
    this.paint();
  }

  async teach(what) {
    try {
      const r = await api.post(this.u + '/show', { video: this.video, frame: this.at, ...what });
      this.recs.set(r.frame, r.rec); this.rec = r.rec; this.guess = false; this.used = new Set(r.used); this.cuts.delete(r.frame);
      this.status(r);
      this.draw(false);
      this.paintTime(); this.renderFrames(); this.renderHead();
      const more = this.at < this.total - 1;
      this.after.hidden = false;
      put(this.after, h('span', {}, 'Mona follows this now.'),
        more ? button(this.at ? 'Go on from here' : 'Find it in the video', { icon: 'play', kind: 'primary small', onclick: () => this.play(this.at) }) : null,
        this.at ? button('Search the whole video with it', { kind: 'small', onclick: () => this.play(0) }) : null);
    } catch (e) { toast(e.message, 'error'); this.draw(false); }
  }

  // ---- the picture and what is drawn on it
  box() {
    if (!this.zoom) return [0, 0, this.W, this.H];
    const c = this.svg.getBoundingClientRect(), w = this.zoom.w, hh = w * (c.height / Math.max(1, c.width));
    return [this.zoom.x - w / 2, this.zoom.y - hh / 2, w, hh];
  }

  unit() { const m = this.svg.getScreenCTM(); return m ? 1 / m.a : 1; }        // one screen pixel, in pixels of the video

  paint() {
    if (!this.W) return;
    this.svg.setAttribute('viewBox', this.box().join(' '));
    const p = this.unit(), r = this.rec, there = r && r[5] & 1, still = this.state !== 'running';
    const side = this.dragSide || this.side || 0, x = this.dragAt ? this.dragAt[0] : there ? r[1] : 0, y = this.dragAt ? this.dragAt[1] : there ? r[2] : 0;
    const seen = there && side > 0;
    this.rect.style.display = this.ring.style.display = seen ? '' : 'none';
    if (seen) {
      for (const [k, v] of Object.entries({ x: x - side / 2, y: y - side / 2, width: side, height: side })) this.rect.setAttribute(k, v);
      for (const [k, v] of Object.entries({ cx: x, cy: y, r: r[3] })) this.ring.setAttribute(k, v);
    }
    this.svg.classList.toggle('cut', !!(there && r[5] & 2)); this.svg.classList.toggle('mine', !!(there && r[5] & 4)); this.svg.classList.toggle('still', still);
    const hs = matchMedia('(pointer: coarse)').matches ? 20 * p : 13 * p, off = side < 4 * hs ? hs * 0.45 : 0;      // a small square: the corners outside it
    for (const e of this.handles) {
      e.style.display = seen && still && !this.drawing ? '' : 'none';
      const c = e.dataset.corner;
      for (const [k, v] of Object.entries({ x: x + (c.includes('e') ? 1 : -1) * (side / 2 + off) - hs / 2, y: y + (c.includes('s') ? 1 : -1) * (side / 2 + off) - hs / 2, width: hs, height: hs, rx: 2 * p })) e.setAttribute(k, v);
    }
    let path = '', prev = null;                    // where it has been; a jump is not drawn as a line
    for (let i = Math.max(0, this.at - 150); i <= this.at; i++) {
      const q = this.recs.get(i);
      if (!q || !(q[5] & 1) || q[5] & 2) continue;
      path += `${prev && Math.hypot(q[1] - prev[1], q[2] - prev[2]) < 2 * q[3] ? 'L' : 'M'}${q[1]} ${q[2]}`;
      prev = q;
    }
    this.trail.setAttribute('d', path);
    this.renderSaid();
  }

  renderSaid() {
    const r = this.rec;
    let t = '';
    if (this.drawing) t = 'Draw around the planet';
    else if (!r) t = '';
    else if (!(r[5] & 1)) t = this.state === 'running' ? 'Not found' : 'No planet found here. Draw around it to show it.';
    else if (r[5] & 2) t = 'Cut by the edge: not used';
    else if (this.state === 'ready' && this.after.hidden) t = 'Is this the planet? Press play, or draw around the right one.';
    this.said.textContent = t; this.said.hidden = !t;
  }

  renderState() {
    const run = this.state === 'running', all = this.state === 'done' && this.head >= this.total - 1;
    if (this.stateShown !== `${run}${all}`) {
      this.stateShown = `${run}${all}`;
      put(this.playBtn, run ? button('Pause', { icon: 'pause', iconOnly: true, kind: 'ghost small stack-play', onclick: () => this.pause() })
        : all ? button('Search again', { icon: 'refresh', iconOnly: true, kind: 'ghost small stack-play', onclick: () => this.again() })
          : button('Play: find the planet', { icon: 'play', iconOnly: true, kind: 'ghost small stack-play', onclick: () => this.play() }));
    }
    this.stopBtn.disabled = !['running', 'paused'].includes(this.state);
    const n = this.found || 0;
    this.subEl.textContent = [`${this.W || ''} × ${this.H || ''}`, n || this.lost || this.cut ? `found in ${n} frames` : '', this.cut ? `${this.cut} cut by the edge` : '', this.lost ? `${this.lost} without it` : ''].filter(Boolean).join(' · ');
  }

  // the timeline: how sharp each frame is; grey: not in the stack, red: lost or cut
  paintTime() {
    const c = this.time, dpr = window.devicePixelRatio || 1, w = Math.round(c.clientWidth * dpr), hh = Math.round(c.clientHeight * dpr);
    if (!w || !this.total) return;
    if (c.width !== w || c.height !== hh) { c.width = w; c.height = hh; }
    const g = c.getContext('2d'), n = this.total;
    g.clearRect(0, 0, w, hh);
    const qs = [...this.recs.values()].map((r) => r[4]).filter(Boolean).sort((a, b) => a - b), top = qs[Math.floor(qs.length * 0.98)] || 1;
    const bw = Math.max(1, w / n);
    for (const r of this.recs.values()) {
      const ok = r[5] & 1 && !(r[5] & 2), k = ok ? 0.12 + 0.88 * Math.min(1, r[4] / top) : 0.12;
      g.fillStyle = !ok ? '#a8443d' : this.picks[r[0]] === false ? '#5a3a38' : this.used.has(r[0]) ? '#f2efe9' : '#6b6864';
      g.fillRect((r[0] / n) * w, hh - k * hh, bw, k * hh);
    }
    g.fillStyle = '#e0895c';
    g.fillRect(Math.round(((this.at + 0.5) / n) * w - dpr), 0, 2 * dpr, hh);
    c.setAttribute('aria-valuenow', this.at); c.setAttribute('aria-valuemax', n - 1);
  }

  toggleZoom() {
    if (this.zoom) this.zoom = null;
    else {
      const r = this.rec && this.rec[5] & 1 ? this.rec : null;
      this.zoom = { x: r ? r[1] : this.W / 2, y: r ? r[2] : this.H / 2, w: r ? Math.min(this.W, Math.max(60, 2.6 * (this.side || 4 * r[3]))) : this.W / 3, follow: !!r };
    }
    this.zoomBtn.classList.toggle('active', !!this.zoom);
    if (this.state !== 'running') this.go(this.at); else this.paint();
  }

  zoomAt(x, y, f) {
    const b = this.box(), w = Math.max(24, b[2] / f);
    if (w >= this.W) this.zoom = null;
    else { const k = w / b[2]; this.zoom = { x: x + (b[0] + b[2] / 2 - x) * k, y: y + (b[1] + b[3] / 2 - y) * k, w, follow: false }; }
    this.zoomBtn.classList.toggle('active', !!this.zoom);
    this.paint();
    clearTimeout(this.zt); this.zt = setTimeout(() => { if (this.state !== 'running') this.go(this.at); }, 350);
  }

  point(e) { const m = this.svg.getScreenCTM().inverse(); return [e.clientX * m.a + m.e, e.clientY * m.d + m.f]; }

  wire() {
    const s = this.svg, fingers = new Map();
    let d = null, pinch = 0;
    s.addEventListener('wheel', (e) => { e.preventDefault(); this.zoomAt(...this.point(e), Math.exp(-e.deltaY * 0.0016)); }, { passive: false });
    s.addEventListener('pointerdown', (e) => {
      if (e.button) return;
      e.preventDefault(); s.setPointerCapture(e.pointerId);
      fingers.set(e.pointerId, [e.clientX, e.clientY]);
      if (fingers.size === 2) { const [a, b] = [...fingers.values()]; pinch = Math.hypot(a[0] - b[0], a[1] - b[1]); d = null; this.dragAt = this.dragSide = null; this.shape.setAttribute('d', ''); return; }
      const p = this.point(e);
      const r = this.rec, there = r && r[5] & 1, still = this.state !== 'running';
      if (this.drawing) d = { do: 'draw', pts: [p] };
      else if (still && e.target.dataset.corner) d = { do: 'size' };
      else if (still && there && Math.max(Math.abs(p[0] - r[1]), Math.abs(p[1] - r[2])) < this.side / 2) d = { do: 'move', from: p, x: r[1], y: r[2] };
      else if (this.zoom) d = { do: 'pan', cx: e.clientX, cy: e.clientY, x: this.zoom.x, y: this.zoom.y };
    });
    s.addEventListener('pointermove', (e) => {
      if (fingers.has(e.pointerId)) fingers.set(e.pointerId, [e.clientX, e.clientY]);
      if (fingers.size === 2) {
        const [a, b] = [...fingers.values()], now = Math.hypot(a[0] - b[0], a[1] - b[1]);
        if (pinch && Math.abs(now - pinch) > 4) { this.zoomAt(...this.point({ clientX: (a[0] + b[0]) / 2, clientY: (a[1] + b[1]) / 2 }), now / pinch); pinch = now; }
        return;
      }
      if (!d) return;
      const p = this.point(e), r = this.rec;
      if (d.do === 'draw') { d.pts.push(p); this.shape.setAttribute('d', 'M' + d.pts.map((q) => q.map((v) => v.toFixed(1)).join(' ')).join('L') + 'Z'); }
      if (d.do === 'size') { this.dragSide = Math.max(32, Math.round(2 * Math.max(Math.abs(p[0] - r[1]), Math.abs(p[1] - r[2])))); this.paint(); }
      if (d.do === 'move') { this.dragAt = [d.x + p[0] - d.from[0], d.y + p[1] - d.from[1]]; this.paint(); }
      if (d.do === 'pan') { const u = this.unit(); this.zoom.x = d.x - (e.clientX - d.cx) * u; this.zoom.y = d.y - (e.clientY - d.cy) * u; this.zoom.follow = false; this.paint(); }
    });
    const up = async (e) => {
      fingers.delete(e.pointerId); pinch = 0;
      const was = d;
      d = null;
      if (!was) return;
      if (was.do === 'draw') { if (was.pts.length > 6 && e.type === 'pointerup') await this.teach({ shape: was.pts.filter((_, i) => i % Math.ceil(was.pts.length / 200) === 0) }); else this.shape.setAttribute('d', ''); }
      if (was.do === 'size' && this.dragSide) { await this.patch({ region: this.dragSide }); this.dragSide = null; this.paint(); this.renderTools(); }
      if (was.do === 'move' && this.dragAt) {
        const [x, y] = this.dragAt, far = Math.hypot(x - was.x, y - was.y) > 4 * this.unit();
        if (far && e.type === 'pointerup') await this.teach({ box: { x, y, size: this.side } });
        this.dragAt = null; this.paint();
      }
    };
    s.addEventListener('pointerup', up); s.addEventListener('pointercancel', up);
    // the timeline
    let slide = false;
    const to = (e) => { const b = this.time.getBoundingClientRect(); return Math.round(((e.clientX - b.left) / b.width) * this.total - 0.5); };
    const jump = (i) => { this.goN = (this.goN || 0) + 1; this.at = Math.max(0, Math.min(this.total - 1, i)); this.paintTime(); clearTimeout(this.jt); this.jt = setTimeout(() => this.go(this.at), 60); };
    this.time.addEventListener('pointerdown', async (e) => { slide = true; this.time.setPointerCapture(e.pointerId); const i = to(e); if (this.state === 'running') await this.pause(); jump(i); });
    this.time.addEventListener('pointermove', (e) => { if (slide) jump(to(e)); });
    this.time.addEventListener('pointerup', () => { slide = false; });
    this.onKey = (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || document.querySelector('.dialog')) return;
      const k = e.key;
      if (k === 'ArrowLeft' || k === 'ArrowRight') { e.preventDefault(); this.step(k === 'ArrowLeft' ? -1 : 1); }
      else if (k === ' ' && e.target.tagName !== 'BUTTON') { e.preventDefault(); if (this.state === 'running') this.pause(); else if (this.head < this.total - 1 || this.again_from !== null) this.play(); }
      else if (k === 'Delete' || k === 'x') { if (this.state !== 'running' && this.recs.has(this.at)) this.flip([this.at]); }
      else if (k === 'Escape' && this.drawing) this.draw(false);
    };
    document.addEventListener('keydown', this.onKey);
  }

  // ---- settings, and frames in or out
  async patch(d) {
    this.changes = (this.changes || 0) + 1;
    try {
      const r = await api.patch(this.u, { video: this.video, ...d });
      this.changes += 1;
      this.used = new Set(r.used); this.picks = r.picks; this.side = r.side; this.region = r.region; this.options = r.options; this.speed = r.speed;
      try { localStorage.setItem('mona-stack-options', JSON.stringify(Object.fromEntries(Object.keys(DEFAULTS).map((k) => [k, r.options[k]])))); } catch {}
      this.paint(); this.paintTime(); this.renderHead();
      return r;
    } catch (e) { toast(e.message, 'error'); return null; }
  }

  setting(key, value) {
    this.waiting = Object.assign(this.waiting || {}, { [key]: value });
    clearTimeout(this.st);
    this.st = setTimeout(async () => {
      const w = this.waiting; this.waiting = null;
      if (!(await this.patch({ options: w }))) return;
      if ('debayer' in w) { this.cuts.clear(); await this.reload(); await this.go(0); return; }
      if ('threshold' in w && this.state !== 'running') await this.go(this.at, true);
      if ('keep' in w || 'margin' in w) this.renderFrames();
    }, 160);
  }

  async flip(ids, on) {
    const picks = {};
    for (const i of ids) picks[i] = on === undefined ? !this.used.has(i) : on;
    if (await this.patch({ picks })) this.renderFrames(true);
  }

  renderHead() {
    const n = this.used.size, busy = this.job && ['queued', 'running'].includes(this.job.state), others = this.s && this.s.videos.length > 1;
    const go = button(others ? 'Stack' : n ? `Stack ${n} frames` : 'Stack', { icon: 'saturn', kind: 'primary small stack-go', disabled: busy || (!n && !others) || this.state === 'running', onclick: () => this.stack() });
    if (n && !others) put(go.lastChild, `Stack ${n}`, h('span', { class: 'wide' }, ' frames'));
    put(this.actions, go, button('More', { icon: 'more', iconOnly: true, kind: 'ghost', onclick: (e) => menu(e.currentTarget, [
        { label: 'Stack without checking', icon: 'sparkle', onclick: () => this.stackAlone() },
        { label: 'Choose another video', icon: 'folder-open', onclick: () => { location.hash = '#/astro/stack:new'; } },
        '-',
        { label: 'Close this stacking', icon: 'close', onclick: () => this.close() },
      ]) }));
    if (this.inEl) this.inEl.textContent = this.state === 'running' ? `${this.found || 0} frames found` : `${n} of ${this.found || 0} frames in the stack`;
  }

  renderTools() {
    const tab = (k, l) => h('button', { type: 'button', role: 'tab', 'aria-selected': String(this.tab === k), class: 'chip' + (this.tab === k ? ' on' : ''), onclick: () => { this.tab = k; this.renderTools(); } }, l);
    const head = h('div', { class: 'params-head stack-tabs', role: 'tablist' }, tab('frames', 'Frames'), tab('settings', 'Settings'));
    if (this.tab === 'frames') {
      this.inEl = h('strong');
      this.grid = h('div', { class: 'stack-grid' });
      this.sentinel = h('div');
      const sel = (label, key, list) => h('select', { 'aria-label': label, onchange: (e) => { this[key] = e.target.value; this.renderFrames(); } }, list.map(([v, l]) => h('option', { value: v, selected: this[key] === v }, l)));
      put(this.tools, head, h('div', { class: 'stack-in' }, this.inEl), slider(KEEP, this.options, (k, v) => this.setting(k, v)),
        h('div', { class: 'row stack-filter' }, sel('Show', 'filter', [['in', 'In the stack'], ['out', 'Left out'], ['all', 'All']]), sel('Order', 'sort', [['sharp', 'Sharpest first'], ['blur', 'Blurriest first'], ['time', 'In order']])), this.grid);
      this.renderHead(); this.renderFrames();
      return;
    }
    this.grid = this.inEl = null;
    const set = (k, v) => this.setting(k, v), o = this.options, auto = { region: this.region };
    const sizes = ['region', 'Square cut out', 0, Math.max(256, Math.min(1024, Math.ceil((this.side || 128) / 64) * 128)), 8, 'auto', 'Also by dragging its corners on the picture'];
    let rt;
    put(this.tools, head,
      h('h3', {}, 'The planet'), slider(sizes, auto, (k, v) => { clearTimeout(rt); rt = setTimeout(() => this.patch({ region: v }), 120); }),
      FINDING.map((x) => slider(x, o, set)),
      h('div', { class: 'param astro-choice' }, h('span', { class: 'param-label' }, 'Colour sensor saving raw frames'), h('span'),
        h('select', { 'aria-label': 'Colour sensor', onchange: (e) => set('debayer', e.target.value) }, [['auto', 'From the file'], ['none', 'No (colour or grey video)'], ['RGGB', 'RGGB'], ['BGGR', 'BGGR'], ['GRBG', 'GRBG'], ['GBRG', 'GBRG']]
          .map(([v, l]) => h('option', { value: v, selected: o.debayer === v }, l)))),
      h('div', { class: 'row stack-find' }, button('Search again', { icon: 'refresh', kind: 'small', onclick: () => this.again() }),
        button('Forget what I showed', { kind: 'ghost small', onclick: async () => { if (await this.search({ do: 'forget' })) { this.after.hidden = true; toast('Mona searches by herself again'); await this.go(this.at); } } })),
      h('h3', {}, 'The stack'), STACKING.map((x) => slider(x, o, set)),
      switchRow('local', 'Multi-point alignment', o.local, set, 'Aligns each part of the planet on its own: undoes the wobble of the air'),
      switchRow('local_weights', 'Each part from its sharpest frames', o.local_weights, set),
      switchRow('rgb_align', 'Align red and blue on green', o.rgb_align, set, 'Fixes the colour fringes of a planet low in the sky'),
      slider(['margin', 'Space around the planet', 1.1, 3, 0.05, '', 'Times its size, when the square is automatic'], o, set));
  }

  // ---- the cut-outs
  shown() {
    const all = [...this.recs.values()].filter((r) => r[5] & 1);
    if (this.state === 'running') return all.sort((a, b) => b[0] - a[0]).slice(0, 48);      // the latest, as they come
    const some = all.filter((r) => (this.filter === 'all' ? true : this.filter === 'in' ? this.used.has(r[0]) || (this.stay && this.stay.has(r[0])) : !this.used.has(r[0])));
    return some.sort(this.sort === 'time' ? (a, b) => a[0] - b[0] : this.sort === 'blur' ? (a, b) => a[4] - b[4] : (a, b) => b[4] - a[4]);
  }

  renderFrames(stay = false) {                    // stay: a frame just taken out keeps its place, to put it back
    if (!this.grid || this.gone) return;
    if (stay) { this.stay = this.stay || new Set(); for (const t of this.grid.children) if (t.frame !== undefined) this.stay.add(t.frame); } else this.stay = null;
    const list = this.shown(), limit = stay ? Math.max(240, this.grid.children.length) : 240;
    if (!list.length) {
      put(this.grid, h('p', { class: 'muted small-text' }, this.recs.size ? 'No frame here.' : 'The cut-outs appear here as Mona finds the planet.'));
      return;
    }
    const top = this.tools.scrollTop;
    const more = (from) => {
      const part = list.slice(from, from + 240).map((r) => this.tile(r));
      if (list.length > from + 240) part.push(h('button', { type: 'button', class: 'btn small stack-more', onclick: (e) => { e.currentTarget.replaceWith(...more(from + 240)); } }, `${list.length - from - 240} more`));
      return part;
    };
    put(this.grid, more(0));
    if (limit > 240) this.tools.scrollTop = top;
    this.order = list.map((r) => r[0]);
    this.markTile(); this.fetchCuts();
  }

  tile(r) {
    const i = r[0], on = this.used.has(i);
    const pic = h('span', { class: 'stack-pic' });
    const t = h('div', { class: 'stack-tile' + (on ? ' in' : ''), title: `Frame ${i + 1}${r[5] & 2 ? ' · cut by the edge' : ''}` },
      h('button', { type: 'button', class: 'stack-open', 'aria-label': `See frame ${i + 1}`, onclick: async () => { if (this.state === 'running') await this.pause(); this.go(i); } }, pic, h('span', { class: 'stack-no' }, String(i + 1))),
      this.state === 'running' ? null : h('button', { type: 'button', class: 'stack-flip', 'aria-pressed': String(on), 'aria-label': on ? `Take frame ${i + 1} out` : `Put frame ${i + 1} in`,
        onclick: (e) => {
          const from = this.order.indexOf(this.lastFlip), to = this.order.indexOf(i);
          const ids = e.shiftKey && from >= 0 ? this.order.slice(Math.min(from, to), Math.max(from, to) + 1) : [i];
          this.lastFlip = i; this.flip(ids, !on);
        } }, icon(on ? 'close' : 'plus')));
    t.frame = i; t.pic = pic;
    if (this.cuts.has(i)) this.fill(t); else this.seen.observe(t);
    return t;
  }

  fill(t) {
    const c = this.cuts.get(t.frame);
    if (!c) return;
    t.pic.style.backgroundImage = `url(data:image/jpeg;base64,${c[0]})`;
    t.pic.style.backgroundSize = `${(100 * c[1]) / Math.max(16, this.side || c[1])}%`;
  }

  async fetchCuts() {
    if (this.fetching || !this.want.size) return;
    this.fetching = true;
    try {
      while (this.want.size && !this.gone) {
        const ids = [...this.want].slice(0, 80);
        ids.forEach((i) => this.want.delete(i));
        const need = ids.filter((i) => !this.cuts.has(i)), v = this.video;
        if (need.length) { const r = await live(`${this.u}/cutouts?video=${v}&frames=${need.join(',')}`); if (v === this.video) for (const [i, c] of Object.entries(r.cutouts)) this.cuts.set(Number(i), c); }
        if (this.grid) for (const t of this.grid.children) if (t.frame !== undefined && ids.includes(t.frame)) this.fill(t);
      }
    } catch {} finally { this.fetching = false; }
  }

  markTile() { if (this.grid) for (const t of this.grid.children) t.classList.toggle('at', t.frame === this.at && this.state !== 'running'); }

  // ---- stacking
  async stack() {
    try { this.onJob(await api.post(this.u + '/stack', {})); } catch (e) { toast(e.message, 'error'); }
  }

  async stackAlone() {                            // Mona finds, chooses and stacks by herself
    if (Object.keys(this.picks).length && !(await confirmDialog('Stack without checking?', 'Mona searches again by herself; the frames you took out or put back are forgotten.', 'Stack'))) return;
    this.loopN = 0;
    try { this.onJob(await api.post(this.u + '/stack', { alone: true })); await this.reload(); await this.go(this.at || 0); } catch (e) { toast(e.message, 'error'); }
  }

  onJob(j) {
    if (this.gone || j.session !== this.id || this.jobDone === j.id) return false;
    this.job = j;
    const on = ['queued', 'running'].includes(j.state), pct = j.total ? Math.round((100 * j.done) / j.total) : 0;
    this.progress.hidden = !on;
    if (on) put(this.progress, h('span', {}, j.state === 'queued' ? 'Waiting for the stacking before it' : `${j.stage} · ${pct} %`), h('div', { class: 'sync-progress' }, h('div', { style: { width: pct + '%' } })),
      button('Stop', { icon: 'close', iconOnly: true, kind: 'ghost small', onclick: () => api.del(`${B}/jobs/${j.id}`).catch((e) => toast(e.message, 'error')) }));
    else {
      this.jobDone = j.id;
      if (j.state === 'failed') toast(j.error, 'error');
      if (j.state === 'done' && j.pictures.length) {
        const id = this.id;
        notice('Stacked', { iconName: 'saturn', seconds: 10, label: 'Back to the frames', onclick: () => { location.hash = '#/astro/stack:' + id; } });
        location.hash = '#/astro/' + encodeURIComponent(j.pictures[j.pictures.length - 1]);
      }
    }
    this.renderHead();
    return true;
  }

  async close() {
    if (!(await confirmDialog('Close this stacking?', 'Pictures already stacked stay. The video sent for it, and the frames chosen, are deleted.', 'Close'))) return;
    await api.del(this.u).catch((e) => toast(e.message, 'error'));
    location.hash = '#/astro';
  }
}
