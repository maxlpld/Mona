// 0.31: Astrophoto › Telescope. Set up (connect, place, align), point (objects, arrows), the camera, mosaics and captures.
// Everything that moves is decided by the engine; this page shows its state and sends what you press, so an iPhone on the
// eyepiece, an iPad in your hands and a laptop on the mount show and do the same. Used on its page and beside a chat.
import { api } from './api.js';
import { h, icon, button, toast, menu, put, confirmDialog, promptDialog, dialog } from './ui.js';
import { saveAs } from './save.js';
import { bridge, call } from './bridge.js';
import { T, CLIENT, PHONE, tel, takes, camera, cameraOn, Camera, Viewer, usb, room } from './telecam.js';

const P = '/api/v1/astro/projects';
const NS = 'http://www.w3.org/2000/svg';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const s = (name, attrs = {}, ...kids) => { const e = document.createElementNS(NS, name); for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) e.setAttribute(k, v); e.append(...kids); return e; };
const hour = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
const size = (b) => (b > 1e9 ? (b / 1e9).toFixed(1) + ' GB' : b > 1e6 ? Math.round(b / 1e6) + ' MB' : Math.max(1, Math.round(b / 1e3)) + ' kB');
const degrees = (d) => (d >= 1 ? d.toFixed(1) + '°' : d * 60 >= 1 ? Math.round(d * 60) + '′' : Math.round(d * 3600) + '″');
const exposure = (v) => (v >= 0.4 ? v.toFixed(1) + ' s' : '1/' + Math.round(1 / v) + ' s');
const COMPASS = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
const compass = (az) => COMPASS[Math.round(az / 45) % 8];
const get = (k, d) => { try { const v = localStorage.getItem('mona-tele-' + k); return v === null ? d : JSON.parse(v); } catch { return d; } };
const set = (k, v) => { try { localStorage.setItem('mona-tele-' + k, JSON.stringify(v)); } catch {} };
const DOING = { idle: 'At rest', moving: 'Moving', slewing: 'On its way', tracking: 'Following' };
const TABS = [['setup', 'Set up'], ['point', 'Point'], ['camera', 'Camera'], ['mosaic', 'Mosaic'], ['takes', 'Captures']];
const GROUPS = [['best', 'Best now'], ['planet', 'Planets'], ['galaxy', 'Galaxies'], ['nebula', 'Nebulae'], ['cluster', 'Clusters'], ['star', 'Stars']];

export class Telescope {
  constructor(o) { this.o = o; this.tab = ''; this.sig = {}; this.view = get('view', 'camera'); this.group = 'best'; this.speed = get('speed', 3); this.seconds = get('seconds', 60); this.quiet = 0; }

  mount(host) {
    this.host = host;
    this.sky = s('svg', { class: 'tele-sky', viewBox: '-108 -108 216 216', role: 'img', 'aria-label': 'The sky above you' });
    this.pic = h('div', { class: 'tele-pic' }, this.far = h('video', { muted: true, playsinline: true, autoplay: true, hidden: true }), this.img = h('img', { alt: 'What the camera sees', hidden: true }));
    this.over = s('svg', { class: 'tele-over', 'aria-hidden': 'true' });
    this.none = h('div', { class: 'tele-none' });
    this.badge = h('div', { class: 'tele-badge' });
    this.said = h('div', { class: 'tele-said', role: 'status', hidden: true });
    this.bar = h('div', { class: 'astro-viewbar tele-bar' });
    this.tabs = h('div', { class: 'row tele-tabs', role: 'tablist' });
    this.body = h('div', { class: 'tele-body' });
    this.tools = h('div', { class: 'astro-tools tele-tools' }, this.tabs, this.body);
    this.frame = h('div', { class: 'tele-frame', tabindex: '0', 'aria-label': 'Live view. The arrow keys move the telescope, the space bar stops it.' }, this.sky, this.pic, this.over, this.none, this.badge, this.said);
    put(host, h('div', { class: 'astro-stage tele-stage' + (this.o.compact ? ' compact' : '') }, h('div', { class: 'astro-view tele-view' }, this.frame, this.bar), this.tools));
    this.viewer = new Viewer(this.far, this.img, () => this.drawView());
    this.cam = camera();
    this.onCam = () => { this.drawView(); this.drawBar(); if (this.tab === 'camera' || this.tab === 'takes') this.draw(); };
    this.onLook = () => { if (this.localView()) this.overlay(this.cam.info && this.cam.info.seen); if (this.live) this.live(); };
    this.onTake = () => this.loadTakes();
    this.cam.addEventListener('change', this.onCam); this.cam.addEventListener('look', this.onLook); this.cam.addEventListener('take', this.onTake);
    this.resize = new ResizeObserver(() => this.overlay(this.seenNow)); this.resize.observe(this.frame);
    this.keys();
    this.poll();
    this.tonight();
    this.tonightTimer = setInterval(() => this.tonight(), 60000);
  }

  destroy() {
    this.gone = true;
    clearInterval(this.tonightTimer); clearInterval(this.holding);
    this.resize.disconnect(); this.viewer.stop();
    this.cam.active = false;
    this.cam.removeEventListener('change', this.onCam); this.cam.removeEventListener('look', this.onLook); this.cam.removeEventListener('take', this.onTake);
    if (this.cam.state !== 'off') this.cam.park();
  }

  // ---------------------------------------------------------------- the engine's state
  async poll() {
    let rev = -1, first = true;
    while (!this.gone) {
      if (document.hidden && this.cam.state === 'off') { await sleep(600); continue; }
      try {
        const st = await tel.get(first ? `?client=${CLIENT}` : `?rev=${rev}&client=${CLIENT}`);
        if (this.gone) return;
        rev = st.rev; this.skew = Date.now() / 1000 - st.time; this.lost = false;
        for (const m of st.mail) this.viewer.mail(m).catch(() => {});
        this.set(st);
        if (first) { first = false; this.go(this.ready() ? 'point' : 'setup'); }
      } catch (e) { if (!this.lost) { this.lost = true; if (this.o.failed && first) this.o.failed(e); this.drawHead(); } await sleep(1500); }
      await sleep(120);
    }
  }

  set(st) {
    const was = this.st;
    this.st = st;
    if (st.said && (!was || !was.said || was.said.n !== st.said.n) && Date.now() / 1000 - this.skew - st.said.at < 12) this.say(st.said.text, st.said.kind);
    if (was && !was.place && st.place) this.tonight();
    if (was && ((was.camera || {}).takes !== (st.camera || {}).takes || (was.camera || {}).client !== (st.camera || {}).client)) this.loadTakes();
    const last = st.camera && st.camera.last && st.camera.last.id;
    if (last && was && was.camera && last !== (was.camera.last && was.camera.last.id) && this.mine) { this.mine = false; this.go('takes'); this.say('Recorded. Stack it in a project, or keep recording.'); }      // asked for here: what to do with it
    this.drawHead(); this.drawBar(); this.drawView(); this.drawSky(); this.draw();
  }

  ready() { const x = this.st; return !!x && x.link.state === 'on' && !!x.place && x.align.quality !== 'none'; }
  localView() { return this.cam.state !== 'off'; }
  moving() { const x = this.st; return !!x && (x.doing !== 'idle' || (x.job && x.job.state === 'running')); }

  async act(what, more = {}) {
    try { const r = await tel.do(what, more); if (r && r.link) this.set({ ...r, mail: [] }); return r; } catch (e) { this.say(e.message, 'warning'); return null; }
  }
  async order(what, more = {}) { try { return await tel.post('/order', { do: what, ...more }); } catch (e) { this.say(e.message, 'warning'); return null; } }
  // the camera of this page is told directly, another one through Mona
  async tell(what, more = {}) { if (this.localView()) { try { await this.cam.handle({ do: what, ...more }); } catch (e) { this.say(e.message, 'warning'); } } else await this.order(what, more); }

  say(text, kind = 'info') {
    this.said.className = 'tele-said ' + kind; put(this.said, icon(kind === 'info' ? 'info' : 'warning'), h('span', {}, text)); this.said.hidden = false;
    clearTimeout(this.saidTimer); this.saidTimer = setTimeout(() => { this.said.hidden = true; }, kind === 'info' ? 6000 : 12000);
  }

  // ---------------------------------------------------------------- the head of the page: what is on, and Stop
  drawHead() {
    if (!this.o.head) return;
    const x = this.st, on = x && x.link.state;
    const chip = (name, text, kind) => h('button', { type: 'button', class: 'tele-chip ' + kind, onclick: () => this.go(name === 'camera' ? 'camera' : 'setup') }, h('i'), text);
    const sig = JSON.stringify([this.lost, on, x && x.align.quality, x && x.camera && [x.camera.name, x.camera.state], this.moving(), x && x.doing]);
    if (sig === this.sig.head) return;
    this.sig.head = sig;
    this.o.head(this.lost ? [h('span', { class: 'tele-chip bad' }, h('i'), 'Mona cannot be reached')] : !x ? [] : [
      chip('mount', on === 'on' ? 'Mount' : on === 'lost' ? 'Mount lost' : on === 'connecting' ? 'Connecting…' : 'No mount', on === 'on' ? 'good' : on === 'lost' ? 'bad' : ''),
      on === 'on' ? chip('align', { none: 'Not aligned', rough: 'Roughly aligned', one: 'Aligned', good: 'Well aligned' }[x.align.quality], { none: '', rough: 'half', one: 'good', good: 'good' }[x.align.quality]) : null,
      chip('camera', x.camera ? x.camera.name : 'No camera', x.camera ? 'good' : '')],
    this.moving() ? button('Stop', { icon: 'stop', kind: 'primary small tele-stop', title: 'Stop the telescope', onclick: () => this.act('stop') }) : null);
  }

  // ---------------------------------------------------------------- the picture, or the sky
  drawView() {
    if (!this.st) return;
    const cam = this.st.camera, local = this.localView(), has = local || !!cam;
    const show = this.view === 'camera' && has;
    if (local && show && this.cam.video.parentElement !== this.pic) { this.cam.video.className = ''; this.pic.append(this.cam.video); this.cam.video.play().catch(() => {}); }
    if (!show && this.cam.video.parentElement === this.pic) { if (local) this.cam.park(); else this.cam.video.remove(); }
    this.cam.active = !local && show;
    if (!local && cam && show) this.viewer.start(); else if (this.viewer.on) this.viewer.stop();
    this.far.hidden = local || this.viewer.how !== 'direct';
    this.img.hidden = local || this.viewer.how !== 'relay';
    this.pic.hidden = !show; this.over.style.display = show ? '' : 'none';
    this.sky.style.display = this.view === 'sky' && this.st.place ? '' : 'none';
    const empty = this.view === 'camera' ? !has : !this.st.place;
    this.none.hidden = !empty;
    if (empty && this.sig.none !== this.view) {
      this.sig.none = this.view;
      put(this.none, icon(this.view === 'camera' ? 'camera' : 'location'), h('p', {}, this.view === 'camera' ? 'No camera yet. Start the camera of this device, or open this page on the phone that looks through the telescope and start it there.' : 'Say where you are to see the sky above you.'),
        this.view === 'camera' && Camera.possible() ? button(PHONE ? 'Start this camera' : 'Start a camera of this computer', { icon: 'camera', kind: 'primary', onclick: () => this.startCamera() }) : this.view === 'sky' ? button('Set the place', { kind: 'primary', onclick: () => this.go('setup') }) : null);
    }
    if (show && !local) { this.overlay(cam && cam.seen); }
    const x = this.st, d = local ? { state: this.cam.state, left: this.cam.left, seconds: this.cam.rec ? (Date.now() - this.cam.rec.at) / 1000 : 0, note: this.cam.hot ? 'The phone is getting hot: it gives fewer pictures' : this.cam.note, fps: this.cam.fps, battery: this.cam.battery } : cam || {};
    put(this.badge,
      d.state === 'recording' ? h('span', { class: 'rec' }, h('i'), `${Math.floor(d.seconds / 60)}:${String(Math.floor(d.seconds % 60)).padStart(2, '0')}`) : d.state === 'settling' ? h('span', { class: 'rec wait' }, `Hands off: ${d.left} s`) : null,
      x.doing !== 'idle' ? h('span', {}, DOING[x.doing] + (x.target ? (x.doing === 'slewing' ? ' to ' : ' ') + x.target.name.split(' · ').pop() : '')) : null,
      show && d.note ? h('span', { class: 'note' }, d.note) : null,
      show && d.battery && !d.battery.charging && d.battery.level < 20 ? h('span', { class: 'note' }, `Battery ${d.battery.level} %`) : null,
      show && !local && cam && cam.hidden ? h('span', { class: 'note' }, `Mona is in the background on the ${cam.name}`) : null,
      show && !local && this.viewer.how !== 'direct' ? h('span', { class: 'dim' }, this.viewer.how === 'relay' ? 'Picture through Mona' : 'Connecting to the picture…') : null);
  }

  overlay(seen) {
    this.seenNow = seen;
    const f = this.frame.getBoundingClientRect(), c = this.localView() ? { width: this.cam.video.videoWidth, height: this.cam.video.videoHeight } : (this.st && this.st.camera) || {};
    if (!c.width || !f.width) { this.over.replaceChildren(); return; }
    const k = Math.min(f.width / c.width, f.height / c.height), w = c.width * k, H = c.height * k, x0 = (f.width - w) / 2, y0 = (f.height - H) / 2;
    this.over.setAttribute('viewBox', `0 0 ${f.width} ${f.height}`);
    const cx = x0 + w / 2, cy = y0 + H / 2, kids = [];
    if (get('cross', true)) kids.push(s('path', { class: 'cross', d: `M${cx - 26} ${cy}h18M${cx + 8} ${cy}h18M${cx} ${cy - 26}v18M${cx} ${cy + 8}v18` }));
    if (seen) kids.push(s('circle', { class: 'seen', cx: x0 + seen.x * w, cy: y0 + seen.y * H, r: Math.max(9, seen.r * w * 1.25) }));
    this.over.replaceChildren(...kids);
  }

  drawBar() {
    if (!this.st) return;
    const local = this.localView(), cam = local ? { state: this.cam.state } : this.st.camera;
    const busy = cam && ['recording', 'settling'].includes(cam.state), job = this.st.job && this.st.job.kind === 'mosaic' && this.st.job.state === 'running';
    const sig = JSON.stringify([this.view, !!cam, busy, job, this.seconds, get('cross', true), (this.st.camera || {}).n]);
    if (sig === this.sig.bar) return;
    this.sig.bar = sig;
    const seg = (v, label, ic) => { const b = button(label, { icon: ic, kind: 'ghost small' + (this.view === v ? ' active' : ''), onclick: () => { this.view = v; set('view', v); this.sig.none = ''; this.drawBar(); this.drawView(); this.drawSky(); } }); b.setAttribute('aria-pressed', String(this.view === v)); return b; };
    put(this.bar, seg('camera', 'Camera', 'camera'), seg('sky', 'Sky', 'star'),
      this.view === 'camera' && cam ? button('Crosshair', { icon: 'focus', iconOnly: true, kind: 'ghost small' + (get('cross', true) ? ' active' : ''), onclick: () => { set('cross', !get('cross', true)); this.drawBar(); this.overlay(this.seenNow); } }) : null,
      h('span', { class: 'spacer' }),
      cam ? h('select', { 'aria-label': 'How long to record', disabled: busy, onchange: (e) => { this.seconds = Number(e.target.value); set('seconds', this.seconds); } }, [[0, 'Until Stop'], [15, '15 s'], [30, '30 s'], [60, '1 min'], [120, '2 min'], [180, '3 min'], [300, '5 min']].map(([v, t]) => h('option', { value: v, selected: v === this.seconds }, t))) : null,
      cam ? h('button', { type: 'button', class: 'tele-record' + (busy ? ' on' : ''), disabled: job, 'aria-label': busy ? 'Stop recording' : 'Record', title: busy ? 'Stop recording' : `Record after ${this.st.settings.settle} s of rest`,
        onclick: () => (busy ? this.order('stop') : ((this.mine = true), this.order('record', { seconds: this.seconds, settle: this.st.settings.settle }))) }, h('i')) : null);
  }

  // the sky above: the zenith in the middle, north up, east on the left (as when you look up)
  at(az, alt) { const r = 90 - alt; return [-r * Math.sin((az * Math.PI) / 180), -r * Math.cos((az * Math.PI) / 180)]; }
  drawSky() {
    if (this.view !== 'sky' || !this.st || !this.st.place) return;
    const x = this.st, list = (this.night && this.night.targets) || [];
    const sig = JSON.stringify([this.nightAt, x.settings.low, x.settings.high, this.picked && this.picked.name, x.sun && x.sun.az]);
    if (sig !== this.sig.sky) {
      this.sig.sky = sig;
      const kids = [s('circle', { class: 'edge', r: 90 }), s('circle', { class: 'ring', r: 60 }), s('circle', { class: 'ring', r: 30 }), s('path', { class: 'ring', d: 'M-90 0H90M0 -90V90' })];
      if (x.settings.high < 90) kids.push(s('circle', { class: 'limit', r: 90 - x.settings.high }));
      if (x.settings.low > 0) kids.push(s('circle', { class: 'limit', r: 90 - x.settings.low }));
      for (const [i, n] of [[0, 'N'], [90, 'E'], [180, 'S'], [270, 'W']]) { const [a, b] = this.at(i, -8); kids.push(s('text', { x: a, y: b + 3, class: 'dir' }, n)); }
      if (x.sun && x.sun.up) { const [a, b] = this.at(x.sun.az, x.sun.alt); kids.push(s('circle', { class: 'sunzone' + (x.filter ? ' ok' : ''), cx: a, cy: b, r: 15 })); }
      const named = new Set(list.filter((t) => t.up && t.seen).slice(0, 9).map((t) => t.id)), taken = [];
      for (const t of list) {
        if (!t.up || (!t.seen && t.kind !== 'sun')) continue;
        const [a, b] = this.at(t.az, t.alt), big = ['planet', 'moon', 'sun'].includes(t.kind), on = this.picked && this.picked.id === t.id;
        const g = s('g', { class: `obj ${big ? t.kind : t.kind === 'star' ? 'star' : 'deep'}${on ? ' on' : ''}`, tabindex: '0', role: 'button', 'aria-label': t.name });
        g.append(s('circle', { class: 'hit', cx: a, cy: b, r: 5 }), s('circle', { class: 'dot', cx: a, cy: b, r: t.kind === 'sun' || t.kind === 'moon' ? 3.4 : big ? 2.2 : Math.max(0.6, 1.7 - (t.magnitude || 6) * 0.14) }));
        if ((big || named.has(t.id) || on) && !taken.some(([p, q]) => Math.abs(p - a) < 24 && Math.abs(q - b) < 5)) { taken.push([a, b]); g.append(s('text', { x: a + 4.2, y: b + 1.5 }, t.name.split(' · ').pop())); }
        const pick = () => { this.pick(t); this.go('point'); };
        g.addEventListener('click', pick); g.addEventListener('keydown', (e) => { if (e.key === 'Enter') pick(); });
        kids.push(g);
      }
      this.needle = s('g', { class: 'needle' }, s('circle', { r: 4.5 }), s('path', { d: 'M0 -8v3.5M0 8v-3.5M-8 0h3.5M8 0h-3.5' }));
      kids.push(this.needle);
      this.sky.replaceChildren(...kids);
    }
    const l = x.look;
    this.needle.style.display = l && x.link.state === 'on' ? '' : 'none';
    if (l) { const [a, b] = this.at(l.az, Math.max(-6, l.alt)); this.needle.setAttribute('transform', `translate(${a} ${b})`); }
  }

  async tonight() {
    if (!this.st || !this.st.place || this.gone) { if (!this.gone && !this.st) setTimeout(() => this.tonight(), 500); return; }
    try { this.night = await tel.get('/tonight'); this.nightAt = Date.now(); this.sig.point = ''; this.sig.setup = ''; this.drawSky(); this.draw(); } catch {}
  }

  // ---------------------------------------------------------------- the tools
  go(tab) { this.tab = tab; this.sig[tab] = ''; if (tab === 'takes') this.loadTakes(); if (tab === 'mosaic') { this.loadMosaics(); this.planned = null; } this.draw(); this.tools.scrollTop = 0; }

  draw() {
    if (!this.st || !this.tab) return;
    const t = JSON.stringify([this.tab, this.ready()]);
    if (this.sig.tabs !== t) {
      this.sig.tabs = t;
      put(this.tabs, TABS.map(([k, n]) => h('button', { type: 'button', role: 'tab', class: 'chip' + (k === this.tab ? ' on' : ''), 'aria-selected': String(k === this.tab), onclick: () => this.go(k) }, n)));
    }
    const sig = this[this.tab + 'Sig']();
    if (this.sig[this.tab] === sig && this.shown === this.tab) { if (this.live) this.live(); return; }
    // not under a finger, nor while something is being written
    const a = document.activeElement;
    if (this.shown === this.tab && (this.pressed || (a && this.body.contains(a) && /^(INPUT|SELECT|TEXTAREA)$/.test(a.tagName) && a.type !== 'checkbox' && a.type !== 'range'))) return;
    this.sig[this.tab] = sig; this.shown = this.tab; this.live = null;
    put(this.body, this[this.tab + 'Tab']());
    if (this.live) this.live();
  }

  row(label, control, hint = '') { return h('label', { class: 'param tele-row', title: hint }, h('span', { class: 'param-label' }, label), h('span'), control); }
  num(label, key, unit, hint, lo, hi, step = 'any') {
    const v = this.st.settings[key];
    return this.row(label, h('span', { class: 'tele-num' }, h('input', { type: 'number', class: 'param-num', inputmode: 'decimal', min: lo, max: hi, step, value: Math.round(v * 1000) / 1000, 'aria-label': label, onchange: (e) => { e.target.blur(); this.act('settings', { settings: { [key]: Number(e.target.value) } }); this.planned = null; } }), unit), hint);
  }
  slide(label, v, min, max, say, changed, { log = false, step = 0 } = {}) {
    const to = (p) => (log ? min * (max / min) ** p : min + (max - min) * p), from = (x) => (log ? Math.log(Math.max(min, x) / min) / Math.log(max / min) : (x - min) / (max - min));
    const val = h('span', { class: 'astro-value' }, say(v)), r = h('input', { type: 'range', min: 0, max: 1, step: step ? step / (max - min) : 0.002, value: from(v), 'aria-label': label });
    const at = () => r.style.setProperty('--at', `${100 * r.value}%`); at();
    let timer = 0, busy = false, next = null;
    const send = async () => { if (busy) return; while (next !== null) { const x = next; next = null; busy = true; await changed(x); await sleep(60); } busy = false; };
    r.addEventListener('input', () => { const x = to(Number(r.value)); val.textContent = say(x); at(); this.pressed = true; next = x; clearTimeout(timer); timer = setTimeout(send, 60); });
    r.addEventListener('change', () => { setTimeout(() => { this.pressed = false; }, 900); });
    const el = h('div', { class: 'param' }, h('span', { class: 'param-label' }, label), h('span'), val, r);
    el.put = (x) => { if (this.pressed || x === undefined || x === null) return; r.value = from(x); val.textContent = say(x); at(); };
    return el;
  }

  // ---- 1. set up
  setupSig() { const x = this.st; return JSON.stringify([x.link.state, x.link.error, x.link.name, x.place, x.align.quality, x.align.sights.length, this.ways, x.camera && x.camera.name, this.found, this.asking, x.target && x.target.name, x.doing, x.filter, !!(x.sun && x.sun.up)]); }
  setupTab() {
    const x = this.st, on = x.link.state === 'on', lost = x.link.state === 'lost', al = x.align.quality;
    if (!on && !this.waysTimer) { const look = async () => { if (this.gone || (this.st.link.state === 'on')) { clearInterval(this.waysTimer); this.waysTimer = 0; return; } try { this.ways = (await tel.get('/ways')).ways; if (this.tab === 'setup') this.draw(); } catch {} }; look(); this.waysTimer = setInterval(look, 4000); }
    const step = (n, title, done, ...body) => h('section', { class: 'tele-step' + (done ? ' done' : '') }, h('h3', {}, h('i', {}, done ? icon('check') : n), title), h('div', {}, ...body));
    return [
      step(1, 'Connect the mount', on, on || lost ? h('div', { class: 'row tele-line' }, h('span', { class: 'grow' }, on ? x.link.name : x.link.error), button('Disconnect', { kind: 'small', onclick: () => this.act('disconnect') })) : x.link.state === 'connecting' ? h('p', { class: 'muted' }, 'Connecting…') : this.connectBody()),
      step(2, 'Where you are', !!x.place, this.placeBody()),
      step(3, 'Point it north and level', on && al !== 'none', !on ? h('p', { class: 'muted' }, 'After the mount is connected.') : !x.place ? h('p', { class: 'muted' }, 'After the place.') : this.alignBody()),
      step(4, 'Start the camera', !!x.camera, x.camera ? h('p', {}, `${x.camera.name}, ${x.camera.width} × ${x.camera.height}`) : [h('p', { class: 'muted' }, PHONE ? 'Put this phone on the eyepiece and start its camera, or do it on another device: this page then controls it from here.' : 'A USB camera on this computer; or open this page on the phone that is on the eyepiece, start its camera there, and control it from here.'),
        Camera.possible() ? button('Start the camera', { icon: 'camera', kind: 'small', onclick: () => this.startCamera() }) : h('p', { class: 'muted' }, 'Cameras need Mona’s https address.')]),
      on && x.place && al !== 'none' ? this.sunRow() : null,
      h('details', { class: 'param-group tele-more' }, h('summary', {}, icon('chevron-down'), 'Limits'),
        this.num('Never lower than', 'low', '°', 'Trees, houses, the horizon', -5, 60), this.num('Never higher than', 'high', '°', 'With a phone or a camera behind the telescope, the tube can hit the base when it looks straight up', 20, 90),
        this.num('Slack in the gears', 'backlash', '°', 'It goes past the object by this much and comes back, always from the same side', 0, 2), this.num('Rest before recording', 'settle', 's', 'After a move, and after you touch Record', 0, 60)),
    ];
  }
  connectBody() {
    const list = (this.ways || []).map((w) => h('div', { class: 'row tele-line' }, h('span', { class: 'grow' }, h('strong', {}, w.on), h('small', { class: 'muted' }, w.allowed ? w.name : 'This computer does not let Mona use its USB ports yet')),
      w.allowed ? button('Connect', { kind: 'primary small', onclick: () => this.connect(w.where) }) : button('How?', { kind: 'small', onclick: () => this.dialout(w.on) })));
    return [this.st.link.error ? h('p', { class: 'tele-error' }, this.st.link.error) : null,
      h('p', { class: 'muted' }, 'Plug the USB cable into the bottom of the hand controller and into a computer, and switch the mount on. Computers where Mona is open show up here.'), ...list,
      h('div', { class: 'row tele-actions' },
        usb.possible() || bridge() ? button('This computer’s USB', { icon: 'plug', kind: 'small', onclick: () => this.usbHere() }) : null,
        button('Another computer…', { icon: 'laptop', kind: 'small', onclick: () => this.bridgeHelp() }), button('More', { icon: 'more', iconOnly: true, kind: 'ghost small', onclick: (e) => menu(e.currentTarget, [
          { label: 'Network adapter…', icon: 'wifi-off', onclick: async () => { const a = await promptDialog('Network adapter', 'Address and port of the serial adapter', get('net', '')); if (a) { set('net', a); this.connect({ kind: 'net', address: a }); } } },
          { label: 'Try it without a telescope', icon: 'play', onclick: () => this.connect({ kind: 'try' }) }]) }))];
  }
  // the button: in a browser it asks which port; in the Mona app the app itself lends the port (0.31.1)
  async usbHere() {
    const no = (t) => { this.st.link.error = t; this.sig.setup = ''; this.draw(); this.say(t, 'warning'); };
    if (!bridge()) {
      try { await this.connect(await usb.choose()); } catch (e) { no(e.name === 'NotFoundError' ? 'No port was chosen. If the list was empty, the cable is not plugged into this computer.' : e.message); }
      return;
    }
    if (typeof bridge().usbHere !== 'function') { no('The Mona app on this computer is older than 0.31.1: update it in Settings, restart it, and press again.'); return; }
    this.say('Looking for the mount…');
    let got = {}; try { got = JSON.parse(await call('usbHere')); } catch {}
    const all = got.ports || [], p = all.find((x) => x.allowed);
    if (!all.length) { no('No USB serial port on this computer: check that the cable goes into the bottom of the hand controller, and that it is not a charge-only cable.'); return; }
    if (!p) { no('This computer does not let Mona use its USB port yet.'); this.dialout('this computer'); return; }
    for (let i = 0; i < 40 && !this.gone; i++) {
      const ways = (await tel.get('/ways').catch(() => ({ ways: [] }))).ways;
      const mine = ways.filter((w) => w.allowed && w.where.port && (got.remote ? w.where.pipe === got.pipe : w.where.kind === 'usb'));
      if (mine.length > 1) { this.ways = ways; no('Several USB ports were found: choose the one of the mount below.'); return; }
      if (mine.length) { await this.connect(mine[0].where); return; }
      await sleep(250);
    }
    let why = ''; try { why = JSON.parse(await call('usbHere')).trouble; } catch {}
    no(`Mona does not get this computer’s USB port${why ? ': ' + why : ''}. Restart the Mona app and try again.`);
  }
  async connect(where) { try { this.set({ ...(await tel.post('/connect', { where })), mail: [] }); } catch (e) { this.say(e.message, 'warning'); } }
  dialout(on) { dialog('Allow the USB port', h('div', { class: 'tele-help' }, h('p', {}, `On ${on}, open a terminal and run:`), h('pre', {}, 'sudo usermod -aG dialout $USER'), h('p', {}, 'Then log out and in again. When Mona runs in Docker on that computer, the port must also be given to it: see docs/TELESCOPE.md.')), [{ label: 'Close' }]); }
  bridgeHelp() {
    dialog('A computer next to the telescope', h('div', { class: 'tele-help' },
      h('p', {}, 'A phone or a tablet cannot use the USB cable itself. A computer near the mount lends its USB port, and you control everything from here.'),
      h('p', {}, h('strong', {}, 'With the Mona app: '), 'open it on that computer. Its USB port shows up here by itself.'),
      h('p', {}, h('strong', {}, 'Without it '), '(a small Linux computer, for example): save this file there and run it. It needs only Python, and asks once for a pairing code from Settings › Devices.'),
      h('pre', {}, `python3 mona-bridge.py ${location.origin}`)),
    [{ label: 'Close' }, { label: 'Save the file', kind: 'primary', icon: 'download', value: () => 'save' }]).then(async (r) => { if (r === 'save') { const f = await api.request('GET', T + '/bridge', undefined, { raw: true, noCache: true }); saveAs('mona-bridge.py', 'text/x-python', () => f.blob()); } });
  }
  placeBody() {
    const p = this.st.place;
    if (p && !this.asking) return h('div', { class: 'row tele-line' }, h('span', { class: 'grow' }, p.name ? p.name.split(',').slice(0, 3).join(',') : `${p.lat.toFixed(3)}, ${p.lon.toFixed(3)}`), button('Change', { kind: 'small', onclick: () => { this.asking = true; this.draw(); } }));
    const q = h('input', { type: 'search', placeholder: 'Town or address, or 47.56, 7.59', 'aria-label': 'Town or address', enterkeyhint: 'search', onkeydown: (e) => { if (e.key === 'Enter') { e.preventDefault(); find(); } } });
    const use = async (lat, lon, name, how) => { q.blur(); this.asking = false; this.found = null; await this.act('place', { lat, lon, name, how }); this.sig.setup = ''; this.draw(); };
    const find = async () => {
      const m = q.value.trim().match(/^(-?\d+(?:\.\d+)?)[\s,;]+(-?\d+(?:\.\d+)?)$/);
      if (m) return use(Number(m[1]), Number(m[2]), '', 'coordinates');
      try { this.found = (await tel.get('/places?q=' + encodeURIComponent(q.value))).places; if (!this.found.length) this.say('This place was not found', 'warning'); } catch (e) { this.say(e.message, 'warning'); }
      q.blur(); this.sig.setup = ''; return this.draw();
    };
    return [h('div', { class: 'row tele-actions' }, button('Use this device’s location', { icon: 'location', kind: 'small', onclick: () => this.locate(use) })),
      h('div', { class: 'row tele-find' }, q, button('Search', { kind: 'small', onclick: find })),
      (this.found || []).map((f) => h('button', { type: 'button', class: 'tele-pick', onclick: () => use(f.lat, f.lon, f.name, 'address') }, h('span', {}, f.name))),
      this.found && this.found.length ? h('small', { class: 'muted' }, 'Places © OpenStreetMap contributors') : null];
  }
  locate(use) {
    if (!navigator.geolocation) { this.say('This device does not give its location: search for your town instead', 'warning'); return; }
    navigator.geolocation.getCurrentPosition((p) => use(p.coords.latitude, p.coords.longitude, '', 'device'),
      (e) => this.say(e.code === 1 ? 'The location is not allowed for Mona: allow it in the settings of the browser, or search for your town' : 'The location was not found: search for your town instead', 'warning'), { enableHighAccuracy: false, timeout: 15000, maximumAge: 600000 });
  }
  alignBody() {
    const x = this.st, q = x.align.quality;
    if (q === 'none') return [x.sun && x.sun.up ? h('p', { class: 'tele-error' }, 'The Sun is up, and Mona cannot know where the telescope looks until this step is done: keep the cap on its front.') : null, h('p', {}, 'Turn and tilt the telescope with the arrows until the tube is level and points to true north. A few degrees off is fine.'), this.pad(), button('Done', { icon: 'check', kind: 'primary', onclick: async () => { if (await this.act('north')) { this.sig.setup = ''; this.draw(); } } })];
    const bright = ((this.night && this.night.targets) || []).filter((t) => t.up && t.seen && t.alt > 18 && t.alt < 70 && (t.kind === 'star' && t.magnitude < 1.8 || ['planet', 'moon'].includes(t.kind) && t.magnitude < 2)).filter((t) => !x.align.sights.some((a) => a.name === t.name)).slice(0, 5);
    return [h('p', {}, { rough: 'It can now go to objects, a few degrees off. To make it exact, go to a bright one, bring it to the middle with the arrows and press “It is centred”.', one: 'Exact around ' + x.align.sights.filter((a) => !a.rough).map((a) => a.name).join(', ') + '. A second object in another part of the sky makes it exact everywhere.', good: `Exact over the whole sky${x.align.error ? ` (about ${Math.max(1, Math.round(x.align.error))}′)` : ''}.` }[q]),
      q !== 'good' ? h('div', { class: 'row tele-actions' }, bright.map((t) => button(t.name, { kind: 'small', onclick: () => { this.pick(t); this.act('goto', { target: { id: t.id } }).then((r) => r && this.go('point')); } }))) : null,
      button('Align again', { kind: 'ghost small', onclick: async () => { if (await confirmDialog('Align again?', 'What it learned is forgotten: point it north and level once more.', 'Align again')) this.act('unalign'); } })];
  }
  sunRow() {
    const x = this.st;
    if (!x.sun || (!x.sun.up && !x.filter)) return null;
    return h('div', { class: 'tele-sunbox' }, icon('sun'), h('div', {}, h('strong', {}, x.filter ? 'Solar filter on' : 'The Sun is up'), h('p', {}, x.filter ? 'The telescope may point at the Sun. Say so before you take the filter off.' : 'Without a filter over the front of the telescope, sunlight blinds you and burns the camera at once. Mona keeps 15° away from it.'),
      button(x.filter ? 'The filter is off again' : 'A solar filter is on the front…', { kind: 'small', onclick: async () => { if (x.filter) this.act('filter', { on: false }); else if (await confirmDialog('Is the solar filter on?', 'A certified solar filter must cover the whole front opening of the telescope, firmly fixed, and the finder must be covered too. A filter at the eyepiece is not enough: it can crack.', 'It is on, over the front')) this.act('filter', { on: true }); } })));
  }

  // ---- the arrows: they move while they are held
  pad() {
    const hold = (dx, dy) => (e) => {
      e.preventDefault(); this.pressed = true;
      const el = e.currentTarget; if (e.pointerId !== undefined) el.setPointerCapture(e.pointerId);
      el.classList.add('down');
      this.move(dx, dy);
      const up = () => { el.classList.remove('down'); this.pressed = false; this.move(0, 0); };
      el.addEventListener('pointerup', up, { once: true }); el.addEventListener('pointercancel', up, { once: true }); el.addEventListener('lostpointercapture', up, { once: true });
    };
    const b = (n, label, ic, dx, dy) => { const x = button(label, { icon: ic, iconOnly: true, kind: 'pad-' + n }); x.addEventListener('pointerdown', hold(dx, dy)); x.addEventListener('contextmenu', (e) => e.preventDefault());
      x.addEventListener('keydown', (e) => { if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) { e.preventDefault(); this.move(dx, dy); } }); x.addEventListener('keyup', () => this.move(0, 0)); return x; };
    return h('div', { class: 'tele-pad' }, b('u', 'Up', 'arrow-up', 0, 1), b('l', 'Left', 'arrow-left', -1, 0),
      button('Stop', { icon: 'stop', iconOnly: true, kind: 'pad-c', onclick: () => this.act('stop') }), b('r', 'Right', 'arrow-right', 1, 0), b('d', 'Down', 'arrow-down', 0, -1),
      h('div', { class: 'tele-speed' }, h('span', { class: 'muted' }, 'Speed'), h('div', { class: 'row', role: 'radiogroup', 'aria-label': 'Speed' }, [1, 2, 3, 4, 5].map((n) => h('button', { type: 'button', role: 'radio', 'aria-checked': String(n === this.speed), 'aria-label': ['Finest', 'Fine', 'Medium', 'Fast', 'Fastest'][n - 1], class: n <= this.speed ? 'on' : '', style: { height: 6 + n * 4 + 'px' }, onclick: (e) => { this.speed = n; set('speed', n); for (const [i, x] of [...e.currentTarget.parentElement.children].entries()) { x.classList.toggle('on', i < n); x.setAttribute('aria-checked', String(i + 1 === n)); } } })))));
  }
  move(x, y) {
    clearInterval(this.holding); this.holding = 0;
    const go = () => tel.do('hold', { x, y, speed: this.speed }).catch((e) => { clearInterval(this.holding); this.holding = 0; this.say(e.message, 'warning'); });
    go();
    if (x || y) this.holding = setInterval(go, 400);
  }
  keys() {
    const K = { ArrowUp: [0, 1], ArrowDown: [0, -1], ArrowLeft: [-1, 0], ArrowRight: [1, 0] };
    this.frame.addEventListener('keydown', (e) => { if (e.target !== this.frame) return; if (K[e.key]) { e.preventDefault(); if (!e.repeat) this.move(...K[e.key]); } else if (e.key === ' ') { e.preventDefault(); this.act('stop'); } });
    this.frame.addEventListener('keyup', (e) => { if (K[e.key]) this.move(0, 0); });
    this.frame.addEventListener('blur', () => { if (this.holding) this.move(0, 0); });
  }

  // ---- 2. point
  pick(t) { this.picked = t; this.sig.sky = ''; this.sig.point = ''; this.drawSky(); if (t.id && !t.visit) tel.get('/tonight?id=' + encodeURIComponent(t.id)).then((v) => { if (this.picked === t) { t.visit = v; this.sig.point = ''; this.draw(); } }).catch(() => {}); this.draw(); }
  pointSig() { const x = this.st; return JSON.stringify([this.ready(), x.doing, x.target && x.target.name, this.group, this.nightAt, this.picked && [this.picked.name, !!this.picked.visit], x.job && [x.job.kind, x.job.state, x.job.step], !!(x.camera && x.camera.seen), x.filter, x.link.state, this.results && this.results.length]); }
  pointTab() {
    const x = this.st;
    if (!x.place || x.link.state !== 'on' && !this.night) return [h('p', { class: 'muted' }, 'Set up the telescope first: connect it, say where you are, point it north and level.'), button('Set up', { kind: 'primary', onclick: () => this.go('setup') })];
    const t = x.target, p = this.picked, following = x.doing === 'tracking', job = x.job && x.job.kind === 'centre' && x.job.state === 'running';
    const out = [];
    if (!this.ready()) out.push(h('div', { class: 'row tele-line' }, h('span', { class: 'grow muted' }, 'The telescope is not ready to go to objects.'), button('Set up', { kind: 'small', onclick: () => this.go('setup') })));
    if (t && x.doing !== 'idle') {
      const line = h('span', { class: 'muted' });
      this.live = () => { const y = this.st.target; if (y) line.textContent = `${Math.round(y.alt)}° high, ${compass(y.az)}` + (this.st.doing === 'tracking' && this.st.off_by !== null && this.st.off_by !== undefined ? (this.st.off_by < 0.5 ? ' · on it' : ` · ${this.st.off_by.toFixed(1)}′ to go`) : ''); };
      out.push(h('section', { class: 'tele-target' }, h('div', { class: 'row' }, h('div', { class: 'grow' }, h('h3', {}, t.name), line), h('span', { class: 'tele-state ' + x.doing }, DOING[x.doing])),
        following ? h('div', { class: 'row tele-actions' },
          x.camera && x.camera.seen && !job ? button('Centre it', { icon: 'focus', kind: 'small', title: 'Small moves, watched by the camera, until it is in the middle', onclick: () => this.act('centre') }) : null,
          job ? h('span', { class: 'muted' }, x.job.step + '…') : button('It is centred', { icon: 'check', kind: 'small', title: 'Improves the alignment', onclick: async () => { const r = await this.act('sight'); if (r) this.say(r.corrected > 0.02 ? `Corrected by ${degrees(r.corrected)}` : 'Good: it was already exact here'); } })) : null));
    }
    if (p && !(t && t.name === p.name && x.doing !== 'idle')) {
      const v = p.visit;
      out.push(h('section', { class: 'tele-target' }, h('div', { class: 'row' }, h('div', { class: 'grow' }, h('h3', {}, p.name), h('span', { class: 'muted' }, [p.kind, p.alt > 0 ? `${Math.round(p.alt)}° high, ${compass(p.az)}` : 'below the horizon', p.size ? degrees(p.size) + ' wide' : '', p.magnitude !== undefined && p.magnitude !== null && p.kind !== 'sun' ? `mag ${Number(p.magnitude).toFixed(1)}` : ''].filter(Boolean).join(' · '))),
        button('Close', { icon: 'close', iconOnly: true, kind: 'ghost small', onclick: () => { this.picked = null; this.sig.sky = ''; this.sig.point = ''; this.drawSky(); this.draw(); } })),
      v && v.best ? h('p', { class: 'muted' }, v.up_minutes ? `Highest at ${hour(v.best)} (${Math.round(v.best_alt)}°)` + (v.sets ? `, low after ${hour(v.sets)}` : '') : 'Not above 10° in the next 24 hours') : null,
      p.kind === 'sun' && !x.filter ? this.sunRow() : button('Go there', { icon: 'saturn', kind: 'primary', disabled: !this.ready() || p.alt < x.settings.low, onclick: () => this.act('goto', { target: p.id ? { id: p.id } : { ra: p.ra, dec: p.dec, name: p.name } }) })));
    }
    out.push(x.link.state === 'on' ? this.pad() : null);
    const q = h('input', { type: 'search', placeholder: 'Saturn, M42, 5h35m17s −5°23′', 'aria-label': 'Find an object', enterkeyhint: 'search', onkeydown: (e) => { if (e.key === 'Enter') { e.preventDefault(); find(); } } });
    const find = async () => { try { const f = (await tel.get('/find?q=' + encodeURIComponent(q.value))).found; q.blur(); if (f.length) this.pick(f[0]); else this.say(`“${q.value}” was not found. Coordinates work too: 5h35m17s −5°23′28″`, 'warning'); } catch (e) { this.say(e.message, 'warning'); } };
    out.push(h('div', { class: 'row tele-find' }, q, button('Find', { kind: 'small', onclick: find })));
    out.push(h('div', { class: 'row tele-groups' }, GROUPS.map(([k, n]) => h('button', { type: 'button', class: 'chip small' + (k === this.group ? ' on' : ''), 'aria-pressed': String(k === this.group), onclick: () => { this.group = k; this.draw(); } }, n))));
    const g = this.group, list = ((this.night && this.night.targets) || []).filter((o) => o.up && o.alt <= x.settings.high && (o.seen || o.kind === 'sun') && (g === 'best' ? o.kind !== 'star' : g === 'planet' ? ['planet', 'moon', 'sun'].includes(o.kind) : o.kind.includes(g))).slice(0, g === 'best' ? 14 : 40);
    out.push(this.night && this.night.light !== 'night' ? h('p', { class: 'muted small-text' }, this.night.light === 'day' ? 'It is day: only the Moon, bright planets and, with a filter, the Sun.' : 'It is not fully dark yet.') : null);
    out.push(h('div', { class: 'tele-list' }, list.length ? list.map((o) => h('button', { type: 'button', class: 'tele-pick' + (p && p.id === o.id ? ' on' : ''), onclick: () => { this.pick(o); this.tools.scrollTop = 0; } }, h('span', {}, o.name), h('small', { class: 'muted' }, `${Math.round(o.alt)}° ${compass(o.az)}`))) : h('p', { class: 'muted' }, 'Nothing of this kind is up now.')));
    return out;
  }

  // ---- 3. the camera
  async startCamera(device = '') {
    try { await this.cam.start(device); this.view = 'camera'; set('view', 'camera'); this.sig.none = ''; this.go('camera'); this.drawBar(); } catch (e) { this.say(e.message, 'warning'); toast(e.message, 'error'); }
  }
  camNow() { return this.localView() ? { name: 'This device', local: true, state: this.cam.state, settings: this.cam.settings(), can: this.cam.can(), devices: this.cam.devices, device: this.cam.device, format: this.cam.format, width: this.cam.video.videoWidth, height: this.cam.video.videoHeight, fps: this.cam.fps, free: this.cam.freeRoom ? this.cam.freeRoom / 1e9 : null, battery: this.cam.battery, phone: PHONE,
    light: this.cam.info && { level: this.cam.info.level, clipped: this.cam.info.clipped, sharp: this.cam.info.steady || this.cam.info.sharp } } : this.st.camera; }
  cameraSig() { const c = this.camNow(), x = this.st.settings; return JSON.stringify(c ? [c.name, c.can, c.devices, c.device, c.format, c.settings.auto_exposure, c.settings.auto_focus, c.settings.auto_white, !!c.settings.torch, c.state === 'recording', x, this.st.view, this.st.scale] : [0, x]); }
  cameraTab() {
    const c = this.camNow();
    if (!c) return [h('p', {}, 'The camera that looks through the telescope can be a phone behind the eyepiece or a USB camera on a computer. Start it on the device it belongs to; every other device then sees and controls it.'),
      Camera.possible() ? button('Start the camera of this device', { icon: 'camera', kind: 'primary', onclick: () => this.startCamera() }) : h('p', { class: 'muted' }, 'Cameras need Mona’s https address.'), this.optics()];
    const can = c.can || {}, st = c.settings || {}, sl = {}, out = [];
    const auto = (k, label, has) => (has ? h('label', { class: 'param astro-bool' }, h('span', { class: 'param-label' }, label), h('span'), h('span', { class: 'astro-switch' }, h('input', { type: 'checkbox', checked: st[k] !== false, onchange: (e) => this.tell('set', { settings: { [k]: e.target.checked } }) }), h('span', { class: 'switch' }))) : null);
    const add = (k, label, say, o) => { if (can[k]) { sl[k] = this.slide(label, st[k] === undefined ? can[k].min : st[k], can[k].min, can[k].max, say, (v) => this.tell('set', { settings: { [k]: v } }), { step: can[k].step, ...o }); out.push(sl[k]); } };
    const sharp = h('div', { class: 'tele-meter' }, h('i')), light = h('div', { class: 'tele-meter light' }, h('i')), numbers = h('div', { class: 'muted small-text' }), sharpV = h('span', { class: 'astro-value' }), lightV = h('span', { class: 'astro-value' });
    this.bestSharp = 0;
    this.live = () => {
      const n = this.camNow(); if (!n) return;
      if (n.light) {
        this.bestSharp = Math.max(this.bestSharp * 0.9995, n.light.sharp, 1);
        sharp.firstChild.style.width = Math.min(100, (100 * n.light.sharp) / this.bestSharp) + '%'; sharpV.textContent = n.light.sharp >= this.bestSharp * 0.94 ? 'at its best' : Math.round((100 * n.light.sharp) / this.bestSharp) + ' % of the best';
        light.firstChild.style.width = Math.min(100, 100 * n.light.level) + '%'; light.classList.toggle('burnt', n.light.clipped > 0.02); lightV.textContent = n.light.clipped > 0.02 ? `${Math.round(100 * n.light.clipped)} % burnt out` : Math.round(100 * n.light.level) + ' %';
      }
      put(numbers, [`${n.width} × ${n.height}`, n.fps ? Math.round(n.fps) + ' pictures/s' : '', n.free !== null && n.free !== undefined ? `room for ${n.free >= 1 ? n.free.toFixed(0) + ' GB' : Math.round(n.free * 1000) + ' MB'}` : '', n.battery ? `battery ${n.battery.level} %` : ''].filter(Boolean).join(' · '));
      for (const [k, e] of Object.entries(sl)) e.put((n.settings || {})[k]);
    };
    out.push(h('div', { class: 'row tele-line' }, h('strong', { class: 'grow' }, c.name), button('Automatic', { icon: 'sparkle', kind: 'primary small', title: 'Sets light and focus from the live picture', onclick: () => this.tell('auto') }), c.local ? button('Off', { kind: 'small', onclick: () => { this.cam.stop(); this.draw(); } }) : null));
    if ((c.devices || []).length > 1) out.push(this.row('Lens or camera', h('select', { onchange: (e) => { e.target.blur(); this.tell('device', { device: e.target.value }); } }, c.devices.map((d) => h('option', { value: d.id, selected: d.id === c.device }, d.name)))));
    out.push(h('div', { class: 'param' }, h('span', { class: 'param-label' }, 'Focus'), h('span'), sharpV, sharp), h('div', { class: 'param' }, h('span', { class: 'param-label' }, 'Brightness of the object'), h('span'), lightV, light), numbers);
    out.push(auto('auto_exposure', 'Light set by the camera', can.exposure || can.lock_exposure));
    add('exposure', 'Exposure', exposure, { log: true, step: 0 }); add('iso', 'Gain (ISO)', (v) => String(Math.round(v)), { log: can.iso && can.iso.min > 0, step: 0 }); add('bias', 'Lighter or darker', (v) => (v > 0 ? '+' : '') + v.toFixed(1), {});
    add('zoom', 'Zoom', (v) => v.toFixed(1) + '×', { log: true, step: 0 });
    out.push(auto('auto_focus', 'Focus set by the camera', can.focus || can.lock_focus)); add('focus', 'Focus', (v) => v.toFixed(2), {});
    if (can.focus) out.push(button('Find the sharpest focus', { kind: 'small', onclick: () => this.tell('focus') }));
    out.push(auto('auto_white', 'White balance set by the camera', can.kelvin || can.lock_white)); add('kelvin', 'White balance', (v) => Math.round(v) + ' K', { step: 100 });
    add('fps', 'Pictures a second', (v) => String(Math.round(v)), { step: 1 });
    if (can.torch) out.push(h('label', { class: 'param astro-bool' }, h('span', { class: 'param-label' }, 'Torch'), h('span'), h('span', { class: 'astro-switch' }, h('input', { type: 'checkbox', checked: !!st.torch, onchange: (e) => this.tell('set', { settings: { torch: e.target.checked } }) }), h('span', { class: 'switch' }))));
    const missing = [['exposure', 'exposure'], ['iso', 'gain'], ['focus', 'focus'], ['kelvin', 'white balance']].filter(([k]) => !can[k]).map(([, n]) => n);
    if (missing.length) out.push(h('p', { class: 'muted small-text' }, `Set by the ${c.phone ? 'phone' : 'camera'} itself: ${missing.join(', ')}. ${c.phone ? 'Phones do not let web pages set these. For full control, record with your usual camera app and use Stack a planet video.' : 'This camera does not offer them.'}`));
    out.push(h('details', { class: 'param-group tele-more', open: get('open-rec', false), ontoggle: (e) => set('open-rec', e.target.open) }, h('summary', {}, icon('chevron-down'), 'Recording'),
      this.row('Kind', h('select', { onchange: (e) => { e.target.blur(); this.tell('format', { format: e.target.value }); } }, h('option', { value: 'video', selected: c.format !== 'frames' }, 'Video, the whole picture'), h('option', { value: 'frames', selected: c.format === 'frames' }, 'Lossless, a square around the planet'))),
      this.num('Rest before recording', 'settle', 's', 'So the shake of your finger or of a move has died away', 0, 60),
      h('p', { class: 'muted small-text' }, c.format === 'frames' ? 'Every frame as the camera gave it: best for planets. About 1 GB a minute for a large square; it stays on the device with the camera.' : 'Good quality and small. It stays on the device with the camera.')), this.optics());
    return out;
  }
  optics() {
    const x = this.st, w = x.settings.way;
    return h('details', { class: 'param-group tele-more', open: get('open-opt', false), ontoggle: (e) => set('open-opt', e.target.open) }, h('summary', {}, icon('chevron-down'), 'How much sky it shows', h('span', { class: 'spacer' }), h('span', { class: 'muted' }, `${degrees(x.view.w)} × ${degrees(x.view.h)}`)),
      this.row('From', h('select', { onchange: (e) => { e.target.blur(); this.planned = null; this.act('settings', { settings: { way: e.target.value } }); } }, [['eyepiece', 'Phone behind an eyepiece'], ['camera', 'Camera instead of an eyepiece'], ['given', 'I know it'], ...(x.scale ? [['measured', 'Measured while centring']] : [])].map(([v, n]) => h('option', { value: v, selected: v === w }, n)))),
      w !== 'given' && w !== 'measured' ? this.num('Focal length of the telescope', 'focal', 'mm', 'With a reducer or a Barlow lens, the resulting one', 50, 20000) : null,
      w === 'eyepiece' ? [this.num('Eyepiece', 'eyepiece', 'mm', '', 1, 100), this.num('View of the phone’s lens', 'phone_view', '°', 'About 65° for the main camera of a phone', 10, 130)] : null,
      w === 'camera' ? this.num('Width of the sensor', 'sensor', 'mm', 'On the data sheet of the camera', 0, 100) : null,
      w === 'given' ? this.num('Width of the picture', 'view', '°', '', 0, 60) : null,
      h('p', { class: 'muted small-text' }, w === 'measured' ? 'Learned from how the object moved in the picture.' : 'Press “Centre it” once on an object: Mona then measures it exactly.'));
  }

  // ---- 4. mosaic
  async loadMosaics() { try { this.mosaics = (await tel.get('/mosaics')).mosaics; this.sig.mosaic = ''; this.draw(); } catch {} }
  mosaicSig() { const m = this.st.mosaic; return JSON.stringify([m && [m.id, m.state, m.step, m.at, m.panels.map((p) => p.state), m.picture], this.planned && this.planned.at, !!this.planning, this.mosaics, this.st.view, !!this.st.camera, this.ready(), this.st.align.quality, this.job && [this.job.stage, this.job.done, this.job.state]]); }
  grid(m, on) {
    const v = m.view, xs = m.panels.map((p) => p.x), ys = m.panels.map((p) => -p.y), pad = Math.hypot(v.w, v.h) / 2 * 1.05;
    const x0 = Math.min(...xs) - pad, y0 = Math.min(...ys) - pad, w = Math.max(...xs) - x0 + pad, H = Math.max(...ys) - y0 + pad;
    const g = s('svg', { class: 'tele-grid', viewBox: `${x0} ${y0} ${w} ${H}`, role: 'img', 'aria-label': `${m.panels.length} panels` });
    const round = ['Moon', 'Sun'].includes(m.name); if (round) g.append(s('circle', { class: 'disc', r: m.width / 2.16 }));
    for (const p of m.panels) {
      const r = s('rect', { class: 'tile ' + p.state + (on && m.at === p.i && m.state === 'running' ? ' now' : ''), x: p.x - v.w / 2, y: -p.y - v.h / 2, width: v.w, height: v.h, transform: m.turn ? `rotate(${m.turn} ${p.x} ${-p.y})` : null });
      if (on && p.state === 'done' && m.state !== 'running') { r.classList.add('can'); r.append(s('title', {}, `Panel ${p.i + 1}: take it again`)); r.addEventListener('click', async () => { if (await confirmDialog(`Take panel ${p.i + 1} again?`, 'Its pictures are replaced.', 'Take again')) this.act('redo', { panel: p.i }); }); }
      g.append(r);
    }
    return g;
  }
  async replan() {
    if (this.planning) return;
    this.planning = true;
    const f = this.form = this.form || get('mosaic', { overlap: 25, seconds: 8, what: 'target', width: 1, height: 1, keep: false });
    try { const p = await tel.post('/mosaics', { only_plan: true, ...this.planBody(f) }); this.planned = { ...p, at: Date.now() }; } catch (e) { this.planned = { error: e.message, at: Date.now() }; }
    this.planning = false; this.sig.mosaic = ''; this.draw();
  }
  planBody(f) { const t = this.st.target || (this.picked && this.picked.id ? { id: this.picked.id } : { id: 'Moon' }); const target = t.id ? { id: t.id } : { ra: t.ra, dec: t.dec, name: t.name }; return { target, overlap: f.overlap, seconds: f.seconds, keep: f.keep, ...(f.what === 'field' ? { width: f.width, height: f.height } : {}) }; }
  mosaicTab() {
    const m = this.st.mosaic, out = [];
    if (m) {
      const n = m.panels.filter((p) => p.state === 'done').length, run = m.state === 'running';
      out.push(h('section', { class: 'tele-target' }, h('div', { class: 'row' }, h('div', { class: 'grow' }, h('h3', {}, `${m.name}: ${n} of ${m.panels.length} panels`), h('span', { class: 'muted' }, run ? `Panel ${m.at + 1}: ${m.step.toLowerCase()}` : m.state === 'done' ? 'Complete' : m.step || 'Paused')), run ? button('Pause', { icon: 'pause', kind: 'small', onclick: () => this.act('pause') }) : null),
        this.grid(m, true),
        run ? null : h('div', { class: 'row tele-actions' }, m.state !== 'done' ? button('Continue', { icon: 'play', kind: 'primary small', onclick: () => this.act('resume') }) : null,
          n ? button(m.picture ? 'Join again' : 'Join into one picture', { kind: (m.state === 'done' ? 'primary ' : '') + 'small', onclick: () => this.stitch(m.id) }) : null, m.picture ? button('Open the picture', { kind: 'small', onclick: () => { location.hash = '#/astro/' + encodeURIComponent(m.picture); } }) : null,
          n ? button('Save the panels', { icon: 'download', iconOnly: true, kind: 'ghost small', title: 'The sharpest pictures of every panel, for other software', onclick: () => this.zip(m.id, m.name) }) : null, button('New mosaic', { kind: 'ghost small', onclick: () => { this.act('close'); this.planned = null; } })),
        m.state === 'done' ? h('p', { class: 'muted small-text' }, 'Touch a panel to take it again.') : null, this.jobLine()));
    } else {
      if (!this.planned && !this.planning && this.st.place) this.replan();
      const f = this.form = this.form || get('mosaic', { overlap: 25, seconds: 8, what: 'target', width: 1, height: 1, keep: false }), p = this.planned;
      const change = (k, v) => { f[k] = v; set('mosaic', f); this.planned = null; this.sig.mosaic = ''; this.replan(); };
      const number = (label, k, unit, lo, hi) => this.row(label, h('span', { class: 'tele-num' }, h('input', { type: 'number', class: 'param-num', inputmode: 'decimal', min: lo, max: hi, value: f[k], 'aria-label': label, onchange: (e) => { e.target.blur(); change(k, Number(e.target.value)); } }), unit));
      const ok = p && !p.error && this.ready() && this.st.align.quality !== 'rough' && this.st.camera;
      out.push(h('p', { class: 'muted' }, 'For what is larger than the picture: the telescope goes from panel to panel, waits until it is still, and takes the sharpest pictures of each.'),
        this.row('Cover', h('select', { onchange: (e) => { e.target.blur(); change('what', e.target.value); } }, h('option', { value: 'target', selected: f.what !== 'field' }, `All of ${p && p.name ? p.name.split(' · ').pop() : 'the Moon'}`), h('option', { value: 'field', selected: f.what === 'field' }, 'A field of the sky'))),
        f.what === 'field' ? [number('Width', 'width', '°', 0.05, 20), number('Height', 'height', '°', 0.05, 20)] : null,
        this.slide('Overlap', f.overlap, 10, 50, (v) => Math.round(v) + ' %', async (v) => { f.overlap = Math.round(v); set('mosaic', f); await this.replan(); }, { step: 1 }), number('Record each panel for', 'seconds', 's', 1, 300), this.num('Rest after each move', 'settle', 's', '', 0, 60),
        h('label', { class: 'param astro-bool', title: 'They need much more room on the device with the camera' }, h('span', { class: 'param-label' }, 'Keep the videos of the panels too'), h('span'), h('span', { class: 'astro-switch' }, h('input', { type: 'checkbox', checked: !!f.keep, onchange: (e) => change('keep', e.target.checked) }), h('span', { class: 'switch' }))),
        this.optics(), p && p.error ? h('p', { class: 'tele-error' }, p.error) : p ? [this.grid(p), h('p', { class: 'muted' }, p.panels.length === 1 ? 'It fits in one picture: no mosaic needed.' : `${p.panels.length} panels, about ${Math.max(2, Math.round(p.minutes))} minutes`)] : null,
        !ok && p && !p.error ? h('p', { class: 'muted' }, !this.ready() ? 'Set up the telescope first.' : !this.st.camera ? 'Start the camera first.' : 'First centre the object once and press “It is centred”, so the panels fall where they should.') : null,
        button('Start the mosaic', { icon: 'play', kind: 'primary', disabled: !ok, onclick: async () => { try { this.set({ ...(await tel.post('/mosaics', this.planBody(f))), mail: [] }); } catch (e) { this.say(e.message, 'warning'); } } }), this.jobLine());
    }
    const old = (this.mosaics || []).filter((x) => !m || x.id !== m.id);
    if (old.length) out.push(h('h3', { class: 'tele-h' }, 'Earlier mosaics'), old.map((x) => h('div', { class: 'row tele-line' }, h('span', { class: 'grow' }, x.name, h('small', { class: 'muted' }, `${new Date(x.made * 1000).toLocaleDateString()} · ${x.have.length} of ${x.panels} panels`)),
      button('More', { icon: 'more', iconOnly: true, kind: 'ghost small', onclick: (e) => menu(e.currentTarget, [{ label: 'Join into one picture', icon: 'image', onclick: () => this.stitch(x.id) }, x.picture ? { label: 'Open the picture', icon: 'eye', onclick: () => { location.hash = '#/astro/' + encodeURIComponent(x.picture); } } : null, { label: 'Save the panels', icon: 'download', onclick: () => this.zip(x.id, x.name) }, '-',
        { label: 'Delete', icon: 'trash', danger: true, onclick: async () => { if (await confirmDialog('Delete the panels?', 'The joined picture stays in Astrophoto.', 'Delete', 'danger')) { await tel.del('/mosaics/' + x.id).catch((er) => this.say(er.message, 'warning')); this.loadMosaics(); } } }].filter(Boolean)) }))));
    return out;
  }
  async stitch(id) { try { this.job = await tel.post(`/mosaics/${id}/stitch`); this.sig.mosaic = ''; this.draw(); } catch (e) { this.say(e.message, 'warning'); } }
  async zip(id, name) { try { await saveAs(`${name} panels.zip`, 'application/zip', async () => (await api.request('GET', `${T}/mosaics/${id}/zip`, undefined, { raw: true, noCache: true })).blob()); } catch (e) { this.say(e.message, 'warning'); } }
  jobLine() {
    const j = this.job; if (!j || j.state === 'done') return null;
    return j.state === 'failed' ? h('p', { class: 'tele-error' }, j.error) : h('div', { class: 'tele-job' }, h('span', { class: 'muted' }, j.stage + (j.total ? ` · ${Math.round((100 * j.done) / j.total)} %` : '')), h('div', { class: 'sync-progress' }, h('div', { style: { width: (j.total ? (100 * j.done) / j.total : 4) + '%' } })));
  }
  onEvent(e) {
    if (e.type === 'astro.job' && e.job && (e.job.project || (this.job && this.job.id === e.job.id))) { this.job = e.job; this.sig.mosaic = this.sig.takes = ''; if (e.job.state === 'done') { this.loadMosaics(); this.loadTakes(); } this.draw(); }
    if (e.type === 'astro.projects') this.loadTakes();
  }

  // ---- 5. captures and projects
  async loadTakes() {
    clearTimeout(this.takesTimer);
    this.takesTimer = setTimeout(async () => {
      try { const [here, all, pr] = await Promise.all([takes.list(), tel.get('/takes'), api.request('GET', P, undefined, { noCache: true })]); this.here = here; this.all = all.takes; this.projects = pr.projects; this.space = await room(); if (this.project) this.project = await api.request('GET', `${P}/${this.project.id}`, undefined, { noCache: true }).catch(() => null); this.sig.takes = ''; this.draw(); } catch {}
    }, 80);
  }
  takesSig() { return JSON.stringify([(this.here || []).map((t) => [t.id, t.project]), (this.all || []).length, this.projects, this.project && this.project.changed, this.job && [this.job.id, this.job.state, this.job.stage, this.job.done], this.cam.busy, this.cam.busy ? this.cam.note : '', this.st.camera && [this.st.camera.client, this.st.camera.state, this.st.camera.note]]); }
  takesTab() {
    if (this.project) return this.projectBody(this.project);
    const here = new Map((this.here || []).map((t) => [t.id, t])), far = (this.all || []).filter((t) => !here.has(t.id));
    const line = (t, local) => {
      const there = local || (this.st.camera && this.st.camera.client === t.client);
      return h('div', { class: 'row tele-line' }, h('span', { class: 'grow' }, t.target || t.name.replace(/\.\w+$/, ''), h('small', { class: 'muted' }, `${new Date(t.taken || t.at * 1000).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })} · ${Math.round(t.seconds)} s · ${t.frames} frames · ${size(t.bytes)}${local ? '' : ` · on ${t.device || 'another device'}`}`)),
        there && t.mosaic === undefined ? button(t.project ? 'Stack again…' : 'Stack…', { kind: 'small' + (t.project ? '' : ' primary'), onclick: () => this.stackDialog(t) }) : null,
        button('More', { icon: 'more', iconOnly: true, kind: 'ghost small', onclick: (e) => menu(e.currentTarget, [
          local ? { label: 'Save the file', icon: 'download', onclick: () => saveAs(t.name, t.mime, () => takes.file(t)) } : null,
          there ? { label: 'Delete', icon: 'trash', danger: true, onclick: async () => { if (!await confirmDialog('Delete this capture?', 'The recording is removed from the device. Stacks made from it stay.', 'Delete', 'danger')) return; if (local) await takes.del(t.id); else await this.order('delete', { take: t.id }); await tel.del('/takes/' + t.id).catch(() => {}); this.loadTakes(); } }
            : { label: 'Remove from the list', icon: 'close', onclick: async () => { await tel.del('/takes/' + t.id).catch(() => {}); this.loadTakes(); } }].filter(Boolean)) }));
    };
    const busy = this.cam.busy ? this.cam.note : this.st.camera && this.st.camera.state === 'choosing' ? this.st.camera.note : '';
    return [busy ? h('p', { class: 'muted' }, busy) : null, this.jobLine(),
      h('h3', { class: 'tele-h' }, 'Projects'), h('p', { class: 'muted small-text' }, 'The runs of one planet, added up: every run makes the picture less noisy.'),
      (this.projects || []).length ? this.projects.map((p) => h('button', { type: 'button', class: 'tele-pick', onclick: () => this.openProject(p.id) }, h('span', {}, p.title), h('small', { class: 'muted' }, `${p.runs} run${p.runs === 1 ? '' : 's'} · ${p.frames} frames`))) : h('p', { class: 'muted' }, 'None yet. Record a planet, then press Stack.'),
      h('h3', { class: 'tele-h' }, 'On this device'), here.size ? [...here.values()].map((t) => line(t, true)) : h('p', { class: 'muted' }, 'No capture on this device.'),
      here.size ? h('p', { class: 'muted small-text' }, `Recordings stay here and are never sent to Mona: only the sharpest cut-outs when you stack.${this.space ? ` Room left: ${size(this.space)}.` : ''} Save the ones you want to keep for good.`) : null,
      far.length ? [h('h3', { class: 'tele-h' }, 'On other devices'), far.map((t) => line(t, false))] : null];
  }
  async openProject(id) { try { this.project = await api.request('GET', `${P}/${id}`, undefined, { noCache: true }); this.sig.takes = ''; this.draw(); this.tools.scrollTop = 0; } catch (e) { this.say(e.message, 'warning'); } }
  async stackDialog(t) {
    const target = t.target || '', same = (this.projects || []).filter((p) => p.target === target), others = (this.projects || []).filter((p) => p.target !== target);
    const sel = h('select', { 'aria-label': 'Project' }, h('option', { value: '' }, 'A new project'), [...same, ...others].map((p) => h('option', { value: p.id, selected: same[0] === p }, `Add to ${p.title} (${p.runs} run${p.runs === 1 ? '' : 's'})`)));
    const name = h('input', { type: 'text', value: `${target || 'Planet'} ${new Date(t.taken || t.at * 1000).toISOString().slice(0, 10)}`, 'aria-label': 'Name' }), row = h('label', { class: 'field' }, 'Name', name);
    const share = h('input', { type: 'range', min: 5, max: 100, step: 5, value: 50, 'aria-label': 'Frames sent' }), val = h('span', {}, '50 %');
    const upd = () => { row.hidden = !!sel.value; val.textContent = share.value + ' %'; share.style.setProperty('--at', share.value + '%'); }; sel.addEventListener('change', upd); share.addEventListener('input', upd); upd();
    const r = await dialog('Stack this capture', h('div', { class: 'tele-form' }, h('label', { class: 'field' }, 'Project', sel), row, h('div', { class: 'param' }, h('span', { class: 'param-label' }, 'Sharpest frames sent to Mona'), h('span'), val, share), h('p', { class: 'muted small-text' }, 'The device chooses them and cuts out the planet; the recording itself stays there.')), [{ label: 'Not now' }, { label: 'Stack', kind: 'primary', value: () => 'ok' }]);
    if (r !== 'ok') return;
    let id = sel.value;
    try { if (!id) id = (await api.post(P, { title: name.value, target })).id; } catch (e) { this.say(e.message, 'warning'); return; }
    const o = { take: t.id, project: id, options: { share: Number(share.value) / 100 } };
    if (this.st.camera && (this.localView() || this.st.camera.client === t.client)) await this.order('stack', o);
    else this.cam.sendToProject(t.id, id, { ...o.options, angle: ((this.all || []).find((x) => x.id === t.id) || {}).angle }).catch((e) => this.say(e.message, 'warning'));     // from this device, its camera off
    this.loadTakes();
  }
  projectBody(p) {
    const v = p.versions[p.versions.length - 1], change = (d) => api.patch(`${P}/${p.id}`, d).then((x) => { this.project = x; this.sig.takes = ''; this.draw(); }).catch((e) => this.say(e.message, 'warning'));
    const thumb = h('div', { class: 'tele-thumb' });
    if (v) api.request('GET', `/api/v1/astro/${encodeURIComponent(v.picture)}/thumb`, undefined, { raw: true }).then(async (r) => thumb.replaceChildren(h('img', { alt: '', src: URL.createObjectURL(await r.blob()) }))).catch(() => {});
    return [h('div', { class: 'row tele-line' }, button('All captures', { icon: 'arrow-left', iconOnly: true, kind: 'ghost small', onclick: () => { this.project = null; this.sig.takes = ''; this.draw(); } }), h('h3', { class: 'grow' }, p.title),
      button('More', { icon: 'more', iconOnly: true, kind: 'ghost small', onclick: (e) => menu(e.currentTarget, [{ label: 'Rename…', icon: 'rename', onclick: async () => { const t = await promptDialog('Rename the project', 'Name', p.title); if (t) change({ title: t }); } }, '-',
        { label: 'Delete', icon: 'trash', danger: true, onclick: async () => { if (await confirmDialog('Delete this project?', 'It goes to the trash of the Astrophoto folder. Its pictures stay.', 'Delete', 'danger')) { await api.del(`${P}/${p.id}`); this.project = null; this.loadTakes(); } } }]) })),
    this.jobLine(), v ? [thumb, h('div', { class: 'row tele-actions' }, button('Open the picture', { kind: 'primary small', onclick: () => { location.hash = '#/astro/' + encodeURIComponent(v.picture); } }), h('span', { class: 'muted' }, `Version ${v.n} · ${v.stacked} frames`)), v.gain > 1.05 ? h('p', { class: 'muted small-text' }, `About ${v.gain.toFixed(1)} times less noise than the best run alone.`) : null, v.warning ? h('p', { class: 'tele-error' }, v.warning) : null] : null,
    h('h3', { class: 'tele-h' }, 'Runs'), p.runs.map((r) => {
      const ok = r.state === 'done', pic = h('i', { class: 'tele-mini' });
      if (ok) api.request('GET', `${P}/${p.id}/runs/${r.id}/thumb`, undefined, { raw: true, noCache: true }).then(async (x) => { pic.style.backgroundImage = `url(${URL.createObjectURL(await x.blob())})`; }).catch(() => {});
      return h('div', { class: 'row tele-line' }, h('input', { type: 'checkbox', checked: r.use, disabled: !ok, 'aria-label': 'Use this run', onchange: (e) => change({ use: { [r.id]: e.target.checked } }) }), pic, h('span', { class: 'grow' }, new Date(r.made * 1000).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }),
        h('small', { class: 'muted' }, r.state === 'failed' ? r.error : ok ? [`${r.stacked} of ${r.frames_read} frames`, r.radius_px ? `${Math.round(2 * r.radius_px)} px wide` : '', r.left_out ? 'left out: ' + r.left_out : ''].filter(Boolean).join(' · ') : 'Being stacked…')),
      r.source ? button('Stack this run again', { icon: 'refresh', iconOnly: true, kind: 'ghost small', onclick: async () => { const k = await promptDialog('Stack this run again', 'Sharpest frames kept, in % of those sent', String((r.options && r.options.keep) || 60)); if (k && Number(k) > 0) api.post(`${P}/${p.id}/runs/${r.id}/stack`, { options: { keep: Math.min(100, Number(k)) } }).then(() => this.loadTakes()).catch((e) => this.say(e.message, 'warning')); } }) : null);
    }),
    p.versions.length > 1 ? [h('h3', { class: 'tele-h' }, 'Earlier versions'), p.versions.slice(0, -1).reverse().map((x) => h('button', { type: 'button', class: 'tele-pick', onclick: () => { location.hash = '#/astro/' + encodeURIComponent(x.picture); } }, h('span', {}, `Version ${x.n}`), h('small', { class: 'muted' }, `${x.runs.length} runs · ${x.stacked} frames`)))] : null];
  }
}

// ---------------------------------------------------------------- the page, and beside a chat
export class TelescopePage {
  constructor(container, hooks) { this.container = container; this.hooks = hooks; }
  mount() {
    const host = h('div', { class: 'astro-host' }), sub = h('div', { class: 'sub tele-chips' }), stop = h('span', { class: 'tele-stopbox' });
    put(this.container, h('div', { class: 'doc-page astro-page tele-page' }, h('div', { class: 'topbar' }, this.hooks.menuButton(), button('Astrophoto', { icon: 'arrow-left', iconOnly: true, kind: 'ghost back-btn', onclick: () => { location.hash = '#/astro'; } }),
      h('div', { class: 'titles' }, h('h1', {}, 'Telescope'), sub), h('div', { class: 'row doc-actions' }, stop, button('Ask Mona', { icon: 'ai', kind: 'ghost small', onclick: () => this.hooks.deskChat('telescope', '', 'Telescope') }))), host));
    this.t = new Telescope({ head: (chips, btn) => { put(sub, chips); put(stop, btn); } });
    this.t.mount(host);
  }
  onEvent(e) { this.t.onEvent(e); }
  destroy() { this.t.destroy(); }
}
export class TelescopePane {
  constructor(ref, ctx) { this.ctx = ctx; }
  mount(host) {
    const chips = h('div', { class: 'tele-chips' }), stop = h('span', { class: 'tele-stopbox' }), body = h('div', { class: 'astro-host' });
    host.append(h('div', { class: 'pane-bar' }, chips, h('span', { class: 'spacer' }), stop, button('Open the Telescope page', { icon: 'app-window', iconOnly: true, kind: 'ghost small', onclick: () => { location.hash = '#/astro/sky:'; } })), body);
    this.t = new Telescope({ compact: true, head: (c, b) => { put(chips, c); put(stop, b); } });
    this.t.mount(body);
  }
  onEvent(e) { this.t.onEvent(e); }
  destroy() { this.t.destroy(); }
}
export { cameraOn };
