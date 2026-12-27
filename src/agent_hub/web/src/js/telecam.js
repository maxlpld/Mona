// 0.31: the camera that looks through the telescope — an iPhone behind an eyepiece, a USB camera on a computer. It shows
// itself, finds the object, sets itself (Automatic), records, and keeps what it records on this device. Mona only gets
// what is needed: how it is doing, and after a capture the sharpest cut-outs, when you ask for them to be stacked.
// The same orders come from this page and from another device (an iPad beside you), so both work the same way.
import { api } from './api.js';
import { sendFile } from './stacking.js';

export const T = '/api/v1/astro/telescope';
export const CLIENT = 'd-' + Math.random().toString(36).slice(2, 12);
const live = { noCache: true, noOffline: true };
export const tel = {
  get: (p = '') => api.request('GET', T + p, undefined, live),
  post: (p, b = {}) => api.request('POST', T + p, b, live),
  del: (p) => api.request('DELETE', T + p, undefined, live),
  do: (what, more = {}) => api.request('POST', T + '/do', { do: what, ...more }, live),
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const uid = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
export const PHONE = /iPhone|iPad|Android/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
export function deviceName() {
  const u = navigator.userAgent;
  if (/iPhone/.test(u)) return 'iPhone';
  if (/iPad/.test(u) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)) return 'iPad';
  if (/Android/.test(u)) return 'Phone';
  return /Mac/.test(u) ? 'Mac' : /Windows/.test(u) ? 'PC' : 'Computer';
}

// ---------------------------------------------------------------- captures kept on this device
let opened = null;
function db() {
  opened = opened || new Promise((ok, no) => {
    const r = indexedDB.open('mona-telescope', 1);
    r.onupgradeneeded = () => { r.result.createObjectStore('takes', { keyPath: 'id' }); r.result.createObjectStore('parts'); };
    r.onsuccess = () => ok(r.result);
    r.onerror = () => { opened = null; no(r.error); };
  });
  return opened;
}
async function store(name, mode, fn) {
  const d = await db();
  return new Promise((ok, no) => {
    const t = d.transaction(name, mode);
    const r = fn(t.objectStore(name));
    t.oncomplete = () => ok(r && r.result);
    t.onerror = t.onabort = () => no(t.error || new Error('This device could not save it'));
  });
}
export const takes = {
  async list() { try { return (await store('takes', 'readonly', (s) => s.getAll())).sort((a, b) => b.taken - a.taken); } catch { return []; } },
  get: (id) => store('takes', 'readonly', (s) => s.get(id)),
  put: (t) => store('takes', 'readwrite', (s) => s.put(t)),
  part: (id, n, blob) => store('parts', 'readwrite', (s) => s.put(blob, `${id}/${String(n).padStart(6, '0')}`)),
  async file(t) {
    const all = await store('parts', 'readonly', (s) => s.getAll(IDBKeyRange.bound(t.id + '/', t.id + '/~')));
    return new Blob(all, { type: t.mime });
  },
  async del(id) {
    await store('parts', 'readwrite', (s) => s.delete(IDBKeyRange.bound(id + '/', id + '/~')));
    await store('takes', 'readwrite', (s) => s.delete(id));
  },
};
export async function room() { try { const e = await navigator.storage.estimate(); return Math.max(0, e.quota - e.usage); } catch { return null; } }

// ---------------------------------------------------------------- SER: every frame as it came, not compressed again
export function serHeader(w, h, n, at) {
  const b = new ArrayBuffer(178), v = new DataView(b), t = (off, s) => [...s].forEach((c, i) => v.setUint8(off + i, c.charCodeAt(0)));
  t(0, 'LUCAM-RECORDER');
  [0, 100, 0, w, h, 8, n].forEach((x, i) => v.setInt32(14 + 4 * i, x, true));            // 100: RGB
  t(82, 'Mona'); t(122, deviceName());
  const ticks = BigInt(Math.round(at)) * 10000n + 621355968000000000n;
  v.setBigInt64(162, ticks, true); v.setBigInt64(170, ticks, true);
  return new Uint8Array(b);
}
function rgb(d) { const n = d.length / 4, o = new Uint8Array(n * 3); for (let i = 0, j = 0, k = 0; i < n; i++, j += 4, k += 3) { o[k] = d[j]; o[k + 1] = d[j + 1]; o[k + 2] = d[j + 2]; } return o; }

// ---------------------------------------------------------------- looking at a small copy of the picture
export function study(d, w, h) {
  const n = w * h, g = new Float32Array(n);
  let sum = 0, max = 0;
  const hist = new Uint32Array(256);
  for (let i = 0, j = 0; i < n; i++, j += 4) {
    const v = 0.3 * d[j] + 0.59 * d[j + 1] + 0.11 * d[j + 2];
    g[i] = v; sum += v; if (v > max) max = v; hist[v | 0] += 1;
  }
  const at = (q) => { let k = n * q; for (let v = 0; v < 256; v++) { k -= hist[v]; if (k <= 0) return v; } return 255; };
  const sky = at(0.3), top = at(0.9995);
  const cut = sky + Math.max(18, (top - sky) * 0.4);
  let m = 0, sx = 0, sy = 0, clip = 0, bright = 0;
  for (let y = 0, i = 0; y < h; y++) for (let x = 0; x < w; x++, i++) if (g[i] > cut) { m++; sx += x; sy += y; bright += g[i]; if (g[i] > 250) clip++; }
  let seen = null;
  if (m > 3 && m < n * 0.75 && top - sky > 22) {
    const cx = sx / m, cy = sy / m;
    let far = 0;
    for (let y = 0, i = 0; y < h; y++) for (let x = 0; x < w; x++, i++) if (g[i] > cut) far += (x - cx) ** 2 + (y - cy) ** 2;
    const r = Math.sqrt((2 * far) / m) || 0.7;
    if (m > 0.25 * Math.PI * r * r) seen = { x: (cx + 0.5) / w, y: (cy + 0.5) / h, r: (r + 0.5) / w };       // one thing, not specks everywhere
  }
  let e = 0, c = 0;
  for (let y = 1; y < h - 1; y++) for (let x = 1, i = y * w + 1; x < w - 1; x++, i++) if (g[i] > cut * 0.6) { const l = 4 * g[i] - g[i - 1] - g[i + 1] - g[i - w] - g[i + w]; e += l * l; c++; }
  const level = m ? bright / m : sum / n;
  return { seen, level: level / 255, clipped: m ? clip / m : 0, sky: sky / 255, sharp: c ? (100 * Math.sqrt(e / c)) / Math.max(8, level) : 0 };
}

// ---------------------------------------------------------------- the camera
const wake = { lock: null, async on() { try { this.lock = this.lock || await navigator.wakeLock.request('screen'); this.lock.addEventListener('release', () => { this.lock = null; }); } catch {} }, off() { if (this.lock) this.lock.release().catch(() => {}); this.lock = null; } };
const NAMES = { exposure: 'exposureTime', iso: 'iso', gain: 'iso', focus: 'focusDistance', zoom: 'zoom', kelvin: 'colorTemperature', bias: 'exposureCompensation' };

export class Camera extends EventTarget {
  constructor() {
    super();
    this.video = Object.assign(document.createElement('video'), { muted: true, playsInline: true, autoplay: true });
    this.video.setAttribute('playsinline', '');
    this.small = document.createElement('canvas');
    this.big = document.createElement('canvas');
    this.state = 'off';
    this.peers = new Map();
    this.done = 0;
    this.results = [];
    this.extra = {};                                    // settings a camera has no way to report
    let f = 'video', s = 6;
    try { f = localStorage.getItem('mona-tele-format') || 'video'; s = Number(localStorage.getItem('mona-tele-square')) || 0; } catch {}
    this.format = f; this.square = s;
    document.addEventListener('visibilitychange', () => this.onHidden());
  }

  static possible() { return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia); }

  park() { this.video.className = 'tele-parked'; document.body.append(this.video); }          // iOS only plays what is in the page
  async start(device = '', size = 1920) {
    if (!Camera.possible()) throw new Error(window.isSecureContext ? 'This browser has no access to cameras.' : 'Cameras need a secure address (https): open Mona through its https address.');
    this.bye = false;
    if (!this.video.isConnected) this.park();
    this.stopStream();
    const want = { width: { ideal: size }, height: { ideal: Math.round((size * 9) / 16) }, frameRate: { ideal: 60 }, ...(device ? { deviceId: { exact: device } } : { facingMode: { ideal: 'environment' } }) };
    try { this.stream = await navigator.mediaDevices.getUserMedia({ video: want, audio: false }); } catch (e) {
      throw new Error(e.name === 'NotAllowedError' ? 'The camera is not allowed. Allow it for Mona in the settings of the browser (on an iPhone: Settings › Apps › Safari › Camera, or the aA menu).' : e.name === 'NotFoundError' ? 'No camera was found on this device.'
        : e.name === 'NotReadableError' ? 'Another app is using the camera.' : e.message);
    }
    this.track = this.stream.getVideoTracks()[0];
    this.track.contentHint = 'detail';
    this.track.addEventListener('ended', () => { this.note = 'The camera stopped (unplugged, or taken by another app).'; this.stop(); });
    this.video.srcObject = this.stream;
    await this.video.play().catch(() => {});
    for (let i = 0; i < 50 && !this.video.videoWidth; i++) await sleep(60);
    this.devices = (await navigator.mediaDevices.enumerateDevices().catch(() => [])).filter((d) => d.kind === 'videoinput').map((d, i) => ({ id: d.deviceId, name: d.label || `Camera ${i + 1}` }));
    this.device = this.track.getSettings().deviceId || device;
    this.size = size;
    this.state = 'live'; this.note = '';
    for (const p of this.peers.values()) for (const s of p.getSenders()) if (s.track !== undefined) s.replaceTrack(this.track).catch(() => {});
    wake.on();
    if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(() => {});      // captures are not cleared to make room
    this.run = (this.run || 0) + 1;
    this.watch(this.run);
    if (!this.reporting) this.report();
    this.changed();
  }

  stopStream() { if (this.stream) for (const t of this.stream.getTracks()) t.stop(); this.stream = null; this.track = null; }
  stop() {
    if (this.rec) this.finish();
    this.stopStream();
    this.run = (this.run || 0) + 1;
    this.state = 'off'; this.info = null;
    for (const p of this.peers.values()) p.close();
    this.peers.clear();
    wake.off();
    this.bye = true;
    this.changed();
  }
  changed() { this.dispatchEvent(new Event('change')); }

  onHidden() {
    if (this.state === 'off') return;
    if (document.hidden) { if (this.rec) this.note = 'Mona was in the background while recording: this capture may have a gap.'; } else { wake.on(); this.video.play().catch(() => {}); }
  }

  // ---- what it can do: only what the camera says it lets a page set
  can() {
    if (!this.track) return {};
    const c = this.track.getCapabilities ? this.track.getCapabilities() : {}, out = {};
    const range = (k) => (c[k] && c[k].max > c[k].min ? { min: c[k].min, max: c[k].max, step: c[k].step || 0 } : null);
    const exp = range('exposureTime');
    if (exp) out.exposure = { min: exp.min / 10000, max: exp.max / 10000 };                    // seconds (cameras say 0.1 ms)
    for (const [k, n] of [['iso', 'iso'], ['focus', 'focusDistance'], ['zoom', 'zoom'], ['kelvin', 'colorTemperature'], ['bias', 'exposureCompensation']]) { const r = range(n); if (r) out[k] = r; }
    if (Array.isArray(c.whiteBalanceMode) && c.whiteBalanceMode.includes('manual')) out.lock_white = true;
    if (Array.isArray(c.focusMode) && c.focusMode.includes('manual') && !out.focus) out.lock_focus = true;
    if (Array.isArray(c.exposureMode) && c.exposureMode.includes('manual') && !out.exposure) out.lock_exposure = true;
    if (c.torch) out.torch = true;
    if (c.frameRate && c.frameRate.max > 1) out.fps = { min: Math.max(1, Math.ceil(c.frameRate.min || 1)), max: Math.round(c.frameRate.max), step: 1 };
    return out;
  }

  settings() {
    if (!this.track) return {};
    const s = this.track.getSettings(), out = {};
    if (s.exposureTime) out.exposure = s.exposureTime / 10000;
    for (const [k, n] of [['iso', 'iso'], ['focus', 'focusDistance'], ['zoom', 'zoom'], ['kelvin', 'colorTemperature'], ['bias', 'exposureCompensation'], ['fps', 'frameRate']]) if (s[n] !== undefined) out[k] = Math.round(s[n] * 1000) / 1000;
    if (s.torch) out.torch = true;
    out.auto_exposure = s.exposureMode !== 'manual'; out.auto_focus = s.focusMode !== 'manual'; out.auto_white = s.whiteBalanceMode !== 'manual';
    return { ...out, ...this.extra };
  }

  async set(d) {
    if (!this.track) throw new Error('The camera is off');
    const can = this.can(), c = {}, limit = (k, v) => Math.min(can[k].max, Math.max(can[k].min, Number(v)));
    const not = [];
    for (const [k, v] of Object.entries(d)) {
      const key = k === 'gain' ? 'iso' : k;
      if (key === 'exposure' && can.exposure) { c.exposureMode = 'manual'; c.exposureTime = limit('exposure', v) * 10000; }
      else if (key === 'fps' && can.fps) { await this.track.applyConstraints({ ...this.track.getConstraints(), frameRate: { ideal: limit('fps', v) } }); }
      else if (key in NAMES && can[key]) {
        if (key === 'iso') c.exposureMode = 'manual';
        if (key === 'focus') c.focusMode = 'manual';
        if (key === 'kelvin') c.whiteBalanceMode = 'manual';
        c[NAMES[key]] = limit(key, v);
      } else if (key === 'torch' && can.torch) c.torch = !!v;
      else if (key === 'auto_exposure' && (can.exposure || can.lock_exposure)) c.exposureMode = v ? 'continuous' : 'manual';
      else if (key === 'auto_focus' && (can.focus || can.lock_focus)) c.focusMode = v ? 'continuous' : 'manual';
      else if (key === 'auto_white' && (can.kelvin || can.lock_white)) c.whiteBalanceMode = v ? 'continuous' : 'manual';
      else if (!key.startsWith('auto_')) not.push(k);
    }
    if (c.exposureMode === 'manual') { const now = this.track.getSettings(); if (can.exposure && !c.exposureTime && now.exposureTime) c.exposureTime = now.exposureTime; if (can.iso && !c.iso && now.iso) c.iso = now.iso; }
    if (Object.keys(c).length) await this.track.applyConstraints({ ...this.track.getConstraints(), advanced: [c] });
    this.changed();
    if (not.length) throw new Error(`This camera does not let Mona set: ${not.join(', ')}`);
  }

  // Automatic: watch the picture, change exposure and gain until the object is bright but not burnt, then focus
  async auto() {
    const can = this.can();
    this.note = 'Setting itself…'; this.changed();
    const wait = async () => { await sleep(350); return this.look(); };
    try {
      if (can.exposure) {
        let s = this.settings(), exp = s.exposure || 0.01, iso = s.iso || (can.iso && can.iso.min) || 0;
        for (let i = 0; i < 9; i++) {
          const q = await wait();
          if (!q) break;
          const goal = q.clipped > 0.02 ? 0.55 : Math.min(3, Math.max(0.2, 0.66 / Math.max(0.03, q.level)));
          if (q.clipped <= 0.02 && Math.abs(goal - 1) < 0.12) break;
          // a planet boils: short exposures first (1/30 s at most), then gain
          let next = exp * goal; const longest = Math.min(can.exposure.max, q.seen ? 1 / 30 : 0.25);
          if (can.iso) { const spare = next > longest ? next / longest : next < exp && iso > can.iso.min * 1.1 ? goal : 1; iso = Math.min(can.iso.max, Math.max(can.iso.min, iso * spare)); if (spare !== 1 && goal < 1) next = exp; }
          exp = Math.min(longest, Math.max(can.exposure.min, next));
          await this.set({ exposure: exp, ...(can.iso ? { iso } : {}) });
        }
      } else if (can.bias) {
        let b = this.settings().bias || 0;
        for (let i = 0; i < 6; i++) { const q = await wait(); if (!q) break; const step = q.clipped > 0.02 ? -0.7 : q.level < 0.45 ? 0.5 : 0; if (!step) break; b += step; await this.set({ bias: b }); }
      }
      if (can.focus) await this.focus();
      this.note = can.exposure || can.bias || can.focus ? 'Set from the live picture' : 'This camera sets its light and focus by itself: a page cannot. ' + (PHONE ? 'Hold the phone still for a moment on the object; zoom in so it fills more of the picture.' : '');
      setTimeout(() => { if (/^(Set from|This camera sets)/.test(this.note)) { this.note = ''; this.changed(); } }, 9000);
    } catch (e) { this.note = e.message; }
    this.changed();
  }

  // the sharpest place between near and far: a coarse walk, then a fine one
  async focus() {
    const f = this.can().focus;
    if (!f) throw new Error('This camera focuses by itself');
    let lo = f.min, hi = f.max, best = this.settings().focus || lo;
    for (let round = 0; round < 3; round++) {
      let top = -1;
      for (let i = 0; i <= 8; i++) {
        const v = lo + ((hi - lo) * i) / 8;
        await this.set({ focus: v }); await sleep(round || i ? 220 : 500);
        let s = 0; for (let k = 0; k < 3; k++) { const q = this.look(); s += q ? q.sharp : 0; await sleep(50); }
        if (s > top) { top = s; best = v; }
      }
      const w = (hi - lo) / 8; lo = Math.max(f.min, best - w); hi = Math.min(f.max, best + w);
    }
    await this.set({ focus: best });
  }

  look(width = 240) {
    const v = this.video;
    if (!v.videoWidth) return null;
    const c = this.small, w = width, h = Math.max(2, Math.round((w * v.videoHeight) / v.videoWidth));
    if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
    const x = c.getContext('2d', { willReadFrequently: true });
    x.drawImage(v, 0, 0, w, h);
    return study(x.getImageData(0, 0, w, h).data, w, h);
  }

  async watch(run) {
    let frames = 0, since = performance.now(), last = -1;
    const count = () => { if (this.run !== run) return; frames++; if (this.rec) this.onFrame(); this.video.requestVideoFrameCallback(count); };
    if (this.video.requestVideoFrameCallback) this.video.requestVideoFrameCallback(count);
    else { const tick = () => { if (this.run !== run) return; if (this.video.currentTime !== last) { last = this.video.currentTime; frames++; if (this.rec) this.onFrame(); } requestAnimationFrame(tick); }; tick(); }
    this.freeRoom = await room();
    while (this.run === run) {
      const q = this.look();
      if (q) { this.calm = this.calm === undefined ? q.sharp : this.calm + (q.sharp - this.calm) * 0.18; this.info = q; q.steady = this.calm; if (this.rec && this.rec.best) this.keepBest(q); }
      const now = performance.now();
      if (now - since > 1500) {
        this.fps = Math.round((10000 * frames) / (now - since)) / 10; frames = 0; since = now;
        const asked = (this.track && this.track.getSettings().frameRate) || 0;
        this.top = Math.max(this.top || 0, this.fps);
        this.hot = this.state === 'live' && this.top > 20 && this.fps < this.top * 0.55 && !(asked && asked < this.top * 0.7);      // a phone that gets hot gives fewer frames
        this.freeRoom = await room();
        if (navigator.getBattery) navigator.getBattery().then((b) => { this.battery = { level: Math.round(b.level * 100), charging: b.charging }; }).catch(() => {});
      }
      this.dispatchEvent(new Event('look'));
      await sleep(this.rec && this.format === 'frames' ? 250 : 130);
    }
  }

  // ---- recording
  async record(o = {}) {
    if (this.state === 'off') throw new Error('The camera is off');
    if (this.rec || this.state === 'settling') throw new Error('It is already recording');
    const free = await room();
    if (free !== null && free < 200e6) throw new Error('This device has less than 200 MB left for Mona: delete or save captures first');
    const run = this.run;
    this.state = 'settling'; this.cancel = false;
    for (let left = Number(o.settle) || 0; left > 0 && !this.cancel; left -= 0.1) { this.left = Math.ceil(left); if (Math.abs((left * 10) % 10) < 1) this.changed(); await sleep(100); }
    if (this.cancel || this.run !== run) { if (this.run === run) this.state = 'live'; this.left = 0; this.changed(); return null; }
    const v = this.video, id = uid(), at = Date.now();
    const rec = this.rec = { id, at, frames: 0, bytes: 0, part: 1, o, waiting: [], best: o.mosaic !== undefined || o.best ? [] : null, sharp: [] };
    rec.ended = new Promise((ok) => { rec.ok = ok; });
    this.note = ''; this.top = this.fps;
    if (o.mosaic !== undefined && !o.keep) rec.kind = 'none';                                // a panel: only its sharpest pictures
    else if (this.format === 'frames' && o.mosaic === undefined) {
      const s = this.info && this.info.seen;
      const most = Math.min(v.videoWidth, v.videoHeight);
      let side = this.square || (s ? s.r * v.videoWidth * 3.2 : 400);
      side = Math.max(64, Math.min(most, Math.round(side / 16) * 16));
      Object.assign(rec, { kind: 'frames', w: side, h: side, mime: 'application/octet-stream', ext: 'ser', at0: s ? [s.x, s.y] : [0.5, 0.5], buf: [], size: 0 });
      this.big.width = side; this.big.height = side;
    } else {
      const mime = ['video/mp4;codecs=avc1.640033', 'video/mp4', 'video/webm;codecs=vp9', 'video/webm'].find((m) => window.MediaRecorder && MediaRecorder.isTypeSupported(m));
      if (!mime) { this.rec = null; this.state = 'live'; throw new Error('This browser cannot record video: choose Lossless frames'); }
      const px = v.videoWidth * v.videoHeight * Math.max(24, this.fps || 30);
      rec.kind = 'video'; rec.mime = mime.split(';')[0]; rec.ext = /mp4/.test(mime) ? 'mp4' : 'webm'; rec.w = v.videoWidth; rec.h = v.videoHeight;
      rec.mr = new MediaRecorder(this.stream, { mimeType: mime, videoBitsPerSecond: Math.min(120e6, Math.max(12e6, px * 0.45)) });
      rec.mr.ondataavailable = (e) => { if (e.data.size) this.keep(rec, e.data); };
      rec.mr.onstop = () => rec.closed && rec.closed();
      rec.mr.start(1000);
    }
    this.state = 'recording';
    if (o.seconds) rec.timer = setTimeout(() => this.finish(), o.seconds * 1000);
    rec.tick = setInterval(() => this.changed(), 500);
    this.changed();
    return rec.ended;
  }

  keep(rec, blob) {
    rec.bytes += blob.size;
    const n = rec.part++;
    const p = takes.part(rec.id, n, blob).catch((e) => { if (!rec.error) { rec.error = /quota/i.test(String(e && (e.name + e.message))) ? 'This device is full: the capture was ended' : 'This device could not save the capture'; this.finish(); } });
    rec.waiting.push(p); p.then(() => { rec.waiting = rec.waiting.filter((x) => x !== p); });
  }

  onFrame() {
    const rec = this.rec;
    rec.frames++;
    if (rec.kind !== 'frames') return;
    if (rec.waiting.length > 6) { rec.lost = (rec.lost || 0) + 1; rec.frames--; return; }                       // the storage does not keep up
    const v = this.video, side = rec.w, s = this.info && this.info.seen;
    if (s) { rec.at0[0] += (s.x - rec.at0[0]) * 0.35; rec.at0[1] += (s.y - rec.at0[1]) * 0.35; }
    const x = Math.round(Math.max(0, Math.min(v.videoWidth - side, rec.at0[0] * v.videoWidth - side / 2))), y = Math.round(Math.max(0, Math.min(v.videoHeight - side, rec.at0[1] * v.videoHeight - side / 2)));
    const c = this.big.getContext('2d', { willReadFrequently: true });
    c.drawImage(v, x, y, side, side, 0, 0, side, side);
    const px = rgb(c.getImageData(0, 0, side, side).data);
    rec.buf.push(px); rec.size += px.length;
    if (rec.size > 8e6) { this.keep(rec, new Blob(rec.buf)); rec.buf = []; rec.size = 0; }
  }

  // for a mosaic: the sharpest whole pictures while it records
  keepBest(q) {
    const b = this.rec.best, v = this.video;
    if (this.taking || (b.length >= 8 && q.sharp <= b[b.length - 1].sharp)) return;
    this.taking = true;
    const c = document.createElement('canvas'); c.width = v.videoWidth; c.height = v.videoHeight;
    c.getContext('2d').drawImage(v, 0, 0);
    c.toBlob((blob) => { this.taking = false; if (blob) { b.push({ sharp: q.sharp, blob }); b.sort((x, y) => y.sharp - x.sharp); b.length = Math.min(8, b.length); } }, 'image/jpeg', 0.94);
  }

  async finish() {
    const rec = this.rec;
    if (this.state === 'settling') { this.cancel = true; return; }
    if (!rec || rec.finishing) return;
    rec.finishing = true;
    clearTimeout(rec.timer); clearInterval(rec.tick);
    const seconds = (Date.now() - rec.at) / 1000;
    if (rec.kind === 'video') { await new Promise((ok) => { rec.closed = ok; if (rec.mr.state !== 'inactive') rec.mr.stop(); else ok(); }); }
    this.rec = null;
    if (rec.kind === 'none') {
      if (this.state !== 'off') this.state = 'live';
      this.changed();
      rec.ok({ take: null, best: rec.best, error: rec.best.length ? '' : 'the camera gave no picture' });
      return;
    }
    if (rec.kind === 'frames') { if (rec.buf.length) this.keep(rec, new Blob(rec.buf)); await takes.part(rec.id, 0, new Blob([serHeader(rec.w, rec.h, rec.frames, rec.at)])).catch(() => {}); }
    await Promise.all(rec.waiting);
    const target = rec.o.target || '';
    const d = new Date(rec.at), p = (n) => String(n).padStart(2, '0');
    const take = { id: rec.id, taken: rec.at, name: `${target || 'Capture'} ${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}.${p(d.getMinutes())}.${p(d.getSeconds())}.${rec.ext}`, kind: rec.kind, format: rec.ext.toUpperCase(), mime: rec.mime,
      seconds: Math.round(seconds * 10) / 10, frames: rec.frames, lost: rec.lost || 0, fps: Math.round((10 * rec.frames) / Math.max(0.1, seconds)) / 10, bytes: rec.bytes, width: rec.w, height: rec.h, settings: this.settings(), target,
      mosaic: rec.o.mosaic, panel: rec.o.panel, seen: this.info && this.info.seen };
    if (rec.frames || rec.bytes) await takes.put(take).catch((e) => { rec.error = rec.error || e.message; });
    if (this.state !== 'off') this.state = 'live';
    if (rec.error) this.note = rec.error;
    this.last = take;
    this.changed();
    this.dispatchEvent(new CustomEvent('take', { detail: take }));
    rec.ok({ take, best: rec.best, error: rec.bytes || rec.frames ? '' : rec.error || 'nothing was recorded' });
  }

  // ---- orders: from this page, from another device, from Mona
  async handle(o) {
    if (o.do === 'set') { await this.set(o.settings || {}); return {}; }
    if (o.do === 'auto') { await this.auto(); return { note: this.note }; }
    if (o.do === 'focus') { await this.focus(); return {}; }
    if (o.do === 'device') { await this.start(o.device || this.device, o.width || this.size); return {}; }
    if (o.do === 'format') { if (o.format) this.format = o.format === 'frames' ? 'frames' : 'video'; if (o.width !== undefined) this.square = Number(o.width) || 0; try { localStorage.setItem('mona-tele-format', this.format); localStorage.setItem('mona-tele-square', String(this.square)); } catch {} this.changed(); return {}; }
    if (o.do === 'stop') { await this.finish(); return {}; }
    if (o.do === 'delete') { await takes.del(o.take); this.changed(); return {}; }
    if (o.do === 'signal') { await this.signal(o.sender, o.data); return {}; }
    if (o.do === 'stack') return this.sendToProject(o.take, o.project, o.options || {});
    if (o.do === 'record') {
      const r = await this.record(o);
      if (!r) return { error: 'stopped before it started' };
      const out = { take: r.take ? this.public(r.take) : undefined, error: r.error || undefined };
      if (r.best && r.best.length) {
        out.sharp = Math.round(r.best[0].sharp * 10) / 10;
        if (o.send !== false && o.mosaic) {
          for (let k = 0; k < r.best.length; k++) await api.request('POST', `${T}/mosaics/${o.mosaic}/pictures?panel=${o.panel}&n=${k}`, r.best[k].blob, live);
          out.sent = r.best.length;
        }
      }
      return out;
    }
    throw new Error('unknown order');
  }
  public(t) { const { mime, seen, ...x } = t; x.settings = Object.fromEntries(Object.entries(x.settings || {}).slice(0, 12)); return x; }

  // ---- telling Mona how it is, and getting orders
  async report() {
    this.reporting = true;
    let fails = 0, take_over = true;
    this.done = 0; this.bye = false;
    while (!this.bye) {
      const i = this.info, r1 = (x, n = 1000) => Math.round(x * n) / n;
      const v = this.video, results = this.results.splice(0);
      const body = { client: CLIENT, take_over, done: this.done, wait: this.rec || this.state === 'settling' ? 0.4 : this.active ? 0.25 : 0.8, results, name: deviceName(), phone: PHONE, state: this.state === 'live' && this.busy ? this.busy : this.state, left: this.left || 0,
        seconds: this.rec ? Math.round((Date.now() - this.rec.at) / 1000) : 0, fps: this.fps ? Math.round(this.fps) : null, width: v.videoWidth, height: v.videoHeight, settings: this.settings(), can: this.can(), devices: this.devices || [], device: this.device,
        seen: i && i.seen ? { x: r1(i.seen.x), y: r1(i.seen.y), r: r1(i.seen.r) } : null, light: i ? { level: r1(i.level, 100), clipped: r1(i.clipped, 100), sharp: r1(i.steady || i.sharp, 10) } : null,
        free: this.freeRoom === null || this.freeRoom === undefined ? null : Math.round(this.freeRoom / 1e8) / 10, battery: this.battery || null, hidden: document.hidden, format: this.format, note: this.hot ? 'It gives far fewer pictures than before: the phone is probably hot. Take it out of its case, lower the screen brightness, let it cool.' : this.note || '' };
      try {
        const got = await tel.post('/camera', body);
        fails = 0;
        if (take_over) { take_over = false; if (this.done === 0) this.done = Math.max(0, (got.orders[0] || { n: got.n + 1 }).n - 1); }
        for (const o of got.orders) { this.done = Math.max(this.done, o.n); this.follow(o); }
        if (got.relay && this.state !== 'off') this.relay();
        this.lostAt = 0;
      } catch (e) {
        this.results.unshift(...results);
        if (/another device is the camera|is the camera now/i.test(e.message)) { this.note = e.message; this.taken = true; this.stop(); break; }
        this.lostAt = this.lostAt || Date.now();
        await sleep(Math.min(5000, 400 * 2 ** fails++));
        take_over = fails > 2;                                    // Mona may have restarted
      }
    }
    this.reporting = false;
    if (!this.taken) tel.post('/camera', { client: CLIENT, bye: true }).catch(() => {});
    this.taken = false;
  }
  async follow(o) {
    try { this.results.push({ n: o.n, ...(await this.handle(o)) }); } catch (e) { this.results.push({ n: o.n, error: e.message }); if (o.do !== 'signal') { this.note = e.message; this.changed(); } }
  }

  // ---- the live picture on other devices: straight there (WebRTC), or through Mona, a few pictures a second
  async signal(who, d) {
    if (!d || !this.stream) return;
    if (d.want) {
      const old = this.peers.get(who); if (old) old.close();
      const p = new RTCPeerConnection();
      this.peers.set(who, p);
      const s = p.addTrack(this.track, this.stream);
      p.onicecandidate = (e) => { if (e.candidate) tel.post('/signal', { client: CLIENT, to: who, data: { ice: e.candidate.toJSON(), n: d.n } }).catch(() => {}); };
      p.onconnectionstatechange = () => { if (['failed', 'closed', 'disconnected'].includes(p.connectionState) && this.peers.get(who) === p) { p.close(); this.peers.delete(who); } };
      await p.setLocalDescription(await p.createOffer());
      try { const q = s.getParameters(); if (q.encodings && q.encodings[0]) { q.encodings[0].maxBitrate = 12e6; q.degradationPreference = 'maintain-resolution'; await s.setParameters(q); } } catch {}
      await tel.post('/signal', { client: CLIENT, to: who, data: { sdp: p.localDescription.toJSON(), n: d.n } });
    } else { const p = this.peers.get(who); if (!p) return; if (d.sdp) await p.setRemoteDescription(d.sdp); else if (d.ice) await p.addIceCandidate(d.ice).catch(() => {}); }
  }
  relay() {
    if (this.relaying) return;
    this.relaying = true;
    const v = this.video, c = this.frame = this.frame || document.createElement('canvas');
    const w = Math.min(1280, v.videoWidth), h = Math.round((w * v.videoHeight) / v.videoWidth);
    if (!w) { this.relaying = false; return; }
    if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
    c.getContext('2d').drawImage(v, 0, 0, w, h);
    c.toBlob(async (b) => { try { if (b) await api.request('POST', `${T}/frame?client=${CLIENT}`, b, live); } catch {} this.relaying = false; }, 'image/jpeg', 0.72);
  }

  // ---- a capture to a stacking project: the sharpest frames are cut out here, only they are sent
  async sendToProject(id, project, options, said = () => {}) {
    const t = await takes.get(id);
    if (!t) throw new Error('This capture is not on this device any more');
    this.busy = 'choosing'; this.changed();
    try {
      const f = await chooseFrames(t, options.share || 0.5, (p) => { this.note = `Choosing the sharpest frames… ${Math.round(100 * p)} %`; said(this.note); this.changed(); });
      this.note = 'Sending the cut-outs…'; said(this.note);
      const token = await sendFile(new File([f.blob], 'frames.ser'), 'Sending');
      const angle = options.angle, { share, angle: _a, ...opts } = options;
      const r = await api.request('POST', `/api/v1/astro/projects/${project}/runs`, { upload: token, name: t.name.replace(/\.\w+$/, '') + '.ser', options: { keep: 60, ...opts },
        meta: { name: t.name, take: t.id, seconds: t.seconds, fps: t.fps, frames: t.frames, kept: f.kept, bytes: t.bytes, format: t.format, device: deviceName(), settings: t.settings, taken: t.taken / 1000, ...(angle !== undefined ? { angle } : {}) } }, live);
      this.note = '';
      t.project = project; await takes.put(t);
      return { job: r.id, kept: f.kept, sent: f.blob.size };
    } finally { this.busy = ''; if (/^(Choosing|Sending)/.test(this.note)) this.note = ''; this.changed(); }
  }
}

// ---------------------------------------------------------------- the sharpest cut-outs of a capture
const BUDGET = 140e6;                                    // what is held in memory and sent, at most
export async function chooseFrames(t, share = 0.5, said = () => {}) {
  const file = await takes.file(t);
  const best = [];                                       // sorted by sharpness, sharpest first
  let limit = 1200, side = 0, seen = 0;
  const c = document.createElement('canvas'), small = document.createElement('canvas');
  const x = c.getContext('2d', { willReadFrequently: true }), s = small.getContext('2d', { willReadFrequently: true });
  const consider = (src, w, h, n) => {
    const sw = Math.min(320, w), sh = Math.max(2, Math.round((sw * h) / w));
    if (small.width !== sw || small.height !== sh) { small.width = sw; small.height = sh; }
    s.drawImage(src, 0, 0, sw, sh);
    const q = study(s.getImageData(0, 0, sw, sh).data, sw, sh);
    seen++;
    if (!q.seen) return;
    if (!side) { side = Math.max(48, Math.min(w, h, Math.ceil((q.seen.r * w * 3.2) / 16) * 16)); limit = Math.max(20, Math.min(1200, Math.floor(BUDGET / (side * side * 3)))); c.width = c.height = side; }
    const X = Math.round(Math.max(0, Math.min(w - side, q.seen.x * w - side / 2))), Y = Math.round(Math.max(0, Math.min(h - side, q.seen.y * h - side / 2)));
    x.drawImage(src, X, Y, side, side, 0, 0, side, side);
    const d = x.getImageData(0, 0, side, side).data;
    const sharp = fine(d, side);
    if (best.length >= limit && sharp <= best[best.length - 1].sharp) return;
    let i = best.length; while (i && best[i - 1].sharp < sharp) i--;
    best.splice(i, 0, { sharp, n, px: rgb(d) });
    if (best.length > limit) best.pop();
  };
  if (t.kind === 'frames') {
    const one = t.width * t.height * 3, src = document.createElement('canvas'); src.width = t.width; src.height = t.height;
    const g = src.getContext('2d'), im = g.createImageData(t.width, t.height);
    for (let n = 0; n < t.frames; n++) {
      const b = new Uint8Array(await file.slice(178 + n * one, 178 + (n + 1) * one).arrayBuffer());
      if (b.length < one) break;
      for (let i = 0, j = 0; i < one; i += 3, j += 4) { im.data[j] = b[i]; im.data[j + 1] = b[i + 1]; im.data[j + 2] = b[i + 2]; im.data[j + 3] = 255; }
      g.putImageData(im, 0, 0);
      consider(src, t.width, t.height, n);
      if (n % 10 === 0) { said(n / t.frames); await sleep(0); }
    }
  } else {
    const v = Object.assign(document.createElement('video'), { muted: true, playsInline: true, src: URL.createObjectURL(file) });
    v.setAttribute('playsinline', ''); v.style.cssText = 'position:fixed;width:2px;height:2px;opacity:.01;pointer-events:none'; document.body.append(v);
    try {
      await new Promise((ok, no) => { v.onloadeddata = ok; v.onerror = () => no(new Error('This device cannot play the capture back')); });
      await new Promise((ok, no) => {
        let n = 0, last = -1, idle = setTimeout(() => ok(), 8000);
        const frame = () => { if (v.currentTime !== last) { last = v.currentTime; consider(v, v.videoWidth, v.videoHeight, n++); clearTimeout(idle); idle = setTimeout(() => ok(), 8000); if (n % 10 === 0) said(Math.min(1, v.currentTime / Math.max(0.1, t.seconds))); } if (!v.ended) next(); };
        const next = () => (v.requestVideoFrameCallback ? v.requestVideoFrameCallback(frame) : requestAnimationFrame(frame));
        v.onended = () => { clearTimeout(idle); ok(); };
        next(); v.play().catch((e) => no(new Error('This device did not play the capture back: ' + e.message)));
      });
    } finally { URL.revokeObjectURL(v.src); v.remove(); }
  }
  if (best.length < 3) throw new Error('The object was not found in this capture. Save the file and use “Stack a planet video”, where you can show Mona where it is.');
  const keep = best.slice(0, Math.max(3, Math.min(best.length, Math.ceil(seen * share)))).sort((a, b) => a.n - b.n);
  return { kept: keep.length, seen, blob: new Blob([serHeader(side, side, keep.length, t.taken), ...keep.map((k) => k.px)]) };
}
function fine(d, w) { let e = 0, n = 0, sum = 0; for (let y = 1; y < w - 1; y++) for (let x = 1; x < w - 1; x++) { const i = (y * w + x) * 4 + 1; const l = 4 * d[i] - d[i - 4] - d[i + 4] - d[i - 4 * w] - d[i + 4 * w]; if (d[i] > 40) { e += l * l; sum += d[i]; n++; } } return n ? e / n / Math.max(1, sum / n) : 0; }

let one = null;
export function camera() { one = one || new Camera(); return one; }
export function cameraOn() { return !!one && one.state !== 'off'; }

// ---------------------------------------------------------------- seeing the camera of another device
export class Viewer {
  constructor(video, img, changed) { Object.assign(this, { video, img, changed, how: '', n: 0, after: 0 }); }
  start() { if (this.on) return; this.on = true; this.connect(); this.pull(); }
  stop() { this.on = false; if (this.pc) this.pc.close(); this.pc = null; this.how = ''; if (this.url) URL.revokeObjectURL(this.url); this.url = null; }
  connect() {
    if (!this.on || !window.RTCPeerConnection) return;
    if (this.pc) this.pc.close();
    this.pc = null; this.n = Date.now(); this.early = [];
    tel.post('/signal', { client: CLIENT, to: 'camera', data: { want: true, n: this.n } }).catch(() => {});
    clearTimeout(this.again);
    this.again = setTimeout(() => { if (this.on && this.how !== 'direct') this.connect(); }, 20000);
  }
  async mail(d) {
    if (!this.on || d.n !== this.n) return;
    if (d.sdp) {
      const p = this.pc = new RTCPeerConnection();
      p.ontrack = (e) => { this.video.srcObject = e.streams[0] || new MediaStream([e.track]); this.video.play().catch(() => {}); };
      p.onicecandidate = (e) => { if (e.candidate) tel.post('/signal', { client: CLIENT, to: 'camera', data: { ice: e.candidate.toJSON() } }).catch(() => {}); };
      p.onconnectionstatechange = () => {
        if (this.pc !== p) return;
        const ok = p.connectionState === 'connected';
        this.how = ok ? 'direct' : ''; this.changed();
        if (['failed', 'disconnected'].includes(p.connectionState)) { clearTimeout(this.again); this.again = setTimeout(() => this.connect(), 3000); }
      };
      await p.setRemoteDescription(d.sdp);
      for (const i of this.early) await p.addIceCandidate(i).catch(() => {});
      await p.setLocalDescription(await p.createAnswer());
      await tel.post('/signal', { client: CLIENT, to: 'camera', data: { sdp: p.localDescription.toJSON() } });
    } else if (d.ice) { if (this.pc) await this.pc.addIceCandidate(d.ice).catch(() => {}); else this.early.push(d.ice); }
  }
  // until (or unless) the direct way works: pictures through Mona
  async pull() {
    while (this.on) {
      if (this.how === 'direct' || document.hidden) { await sleep(500); continue; }
      try {
        const r = await api.request('GET', `${T}/frame?client=${CLIENT}&after=${this.after}`, undefined, { ...live, raw: true });
        if (r.status === 200) {
          this.after = Number(r.headers.get('X-Frame')) || this.after;
          const u = URL.createObjectURL(await r.blob());
          await new Promise((ok) => { this.img.onload = this.img.onerror = ok; this.img.src = u; });
          if (this.url) URL.revokeObjectURL(this.url); this.url = u;
          if (this.how !== 'direct') { const was = this.how; this.how = 'relay'; if (was !== 'relay') this.changed(); }
        } else if (this.how === 'relay') { this.how = ''; this.changed(); }
      } catch { await sleep(1500); }
      await sleep(60);
    }
  }
}

// ---------------------------------------------------------------- a mount plugged into this computer, through the browser
export const usb = {
  possible: () => 'serial' in navigator && !PHONE,
  port: null, on: false,
  id: (() => { try { const k = localStorage.getItem('mona-usb') || 'web-' + uid(); localStorage.setItem('mona-usb', k); return k; } catch { return 'web-' + uid(); } })(),
  async choose() {
    this.port = await navigator.serial.requestPort();
    if (!this.on) this.carry();
    for (let i = 0; i < 20; i++) { const w = (await tel.get('/ways')).ways.find((x) => x.where.pipe === this.id); if (w) return w.where; await sleep(150); }
    throw new Error('Mona did not hear from this browser');
  },
  async open() { await this.close(); await this.port.open({ baudRate: 9600 }); this.w = this.port.writable.getWriter(); this.r = this.port.readable.getReader(); this.buf = []; this.isOpen = true; this.listen(this.r); },
  async listen(r) { try { for (;;) { const { value, done } = await r.read(); if (done) break; this.buf.push(...value); if (this.woken) this.woken(); } } catch {} if (this.r === r) this.isOpen = false; },
  async close() { if (!this.r) return; const { r, w } = this; this.r = null; this.isOpen = false; try { await r.cancel(); r.releaseLock(); } catch {} try { w.releaseLock(); } catch {} await this.port.close().catch(() => {}); },
  async xfer(bytes, n, seconds) {
    if (!this.isOpen) throw new Error('the USB cable was unplugged');
    this.buf = [];
    await this.w.write(bytes);
    const end = Date.now() + seconds * 1000;
    while (this.buf.length < n && Date.now() < end && this.isOpen) await Promise.race([sleep(Math.max(1, end - Date.now())), new Promise((ok) => { this.woken = ok; setTimeout(ok, 200); })]);
    return this.buf.splice(0, n);
  },
  async carry() {
    this.on = true;
    const b64 = (a) => btoa(String.fromCharCode(...a)), un = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
    let answers = [], guard = null, heard = Date.now();
    const halt = async () => { const g = guard; guard = null; for (const f of (g ? g.frames : [])) await this.xfer(un(f), 1, 1).catch(() => {}); };
    const watch = setInterval(() => { if (guard && Date.now() - heard > guard.after * 1000) halt(); }, 250);
    addEventListener('beforeunload', halt);
    while (this.on) {
      try {
        const got = await tel.post('/pipe', { pipe: this.id, name: 'This browser, on ' + deviceName(), kind: 'browser', ports: this.port ? [{ port: 'serial', name: 'USB cable', allowed: true }] : [], answers });
        heard = Date.now(); guard = got.guard; answers = [];
        for (const q of got.asks) {
          try {
            if (q.do === 'open') { await this.open(); answers.push({ id: q.id, ok: true }); }
            else if (q.do === 'close') { await this.close(); answers.push({ id: q.id, ok: true }); }
            else answers.push({ id: q.id, ok: true, data: b64(await this.xfer(un(q.data), q.n, q.timeout || 3.5)) });
          } catch (e) { answers.push({ id: q.id, ok: false, error: String(e.message || e), fix: /failed to open/i.test(e.message || '') }); }
        }
      } catch { await sleep(1000); }
    }
    clearInterval(watch);
  },
};
