// Agent Hub client: REST calls with the device token, and one WebSocket event stream that resumes after a
// disconnection from the last sequence number it saw (the engine replays what was missed, or asks to resync).

import { Offline } from './offline.js';

const TOKEN_KEY = 'agent-hub-token';
// answers that only make sense live (progress of a job, a compilation, an install, a check for updates)
const NO_CACHE = /\/(jobs|install|progress|compile|updates|session|diagnose|pair|stream|search)\b/;
const ENGINE_KEY = 'agent-hub-engine';

function safeGet(key) { try { return localStorage.getItem(key) || ''; } catch { return ''; } }
function safeSet(key, value) { try { value ? localStorage.setItem(key, value) : localStorage.removeItem(key); } catch {} }

export class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

export class Client extends EventTarget {
  constructor(base = '') {
    super();
    this.base = (base || safeGet(ENGINE_KEY) || '').replace(/\/$/, '');
    this.token = safeGet(TOKEN_KEY);
    this.epoch = '';
    this.seq = 0;
    this.ws = null;
    this.connected = false;
    this.retry = 0;
    this.closedByUs = false;
    this.offline = new Offline(this);           // 0.24: work goes on while the engine cannot be reached
  }

  setToken(token) { this.token = token || ''; safeSet(TOKEN_KEY, this.token); }
  setBase(base) { this.base = (base || '').replace(/\/$/, ''); safeSet(ENGINE_KEY, this.base); }

  // 0.24: every call goes through here. A GET that cannot reach the engine is answered from this device; a change
  // that can wait (a note, a task, a file saved …) goes to the outbox and is sent when the engine is back.
  async request(method, path, body, opts = {}) {
    const offline = this.offline;
    try {
      const result = await this.send(method, path, body, opts);
      if (offline.down) { offline.down = false; offline.emit(); offline.kick(300); }
      if (method === 'GET' && !opts.noCache && !NO_CACHE.test(path)) {
        if (opts.raw) {
          const type = result.headers.get('Content-Type') || '';
          if (/pdf|image|octet/.test(type) && Number(result.headers.get('Content-Length') || 0) < 30_000_000) {
            result.clone().blob().then((b) => offline.remember(path, b)).catch(() => {});
          }
        } else offline.remember(path, result);
      }
      return result;
    } catch (err) {
      if (err.status !== 0 || opts.noOffline) throw err;
      if (!offline.down) { offline.down = true; offline.emit(); }
      if (method === 'GET') {
        const kept = await offline.read(path, !!opts.raw);
        if (kept !== undefined && kept !== null) return kept;
        throw new ApiError(0, 'Offline: this was not opened on this device before.');
      }
      if (offline.canQueue(method, path, body)) return offline.enqueue(method, path, body);
      throw new ApiError(0, 'Offline: this needs the server. Your work here is kept and saved when it is back.');
    }
  }

  async send(method, path, body, opts = {}) {
    const headers = {};
    if (this.token) headers.Authorization = 'Bearer ' + this.token;
    let data;
    if (body instanceof Blob || body instanceof ArrayBuffer || body instanceof Uint8Array) {
      headers['Content-Type'] = opts.type || 'application/octet-stream';
      data = body;
    } else if (body !== undefined) {
      headers['Content-Type'] = 'application/json';
      data = JSON.stringify(body);
    }
    let resp;
    // while the engine is known to be out of reach, a call gives up after a few seconds instead of hanging
    // 0.31.8: and before the engine ever answered (the window opening on a network that does not answer at all),
    // a reading call too: otherwise the window waited for ever instead of opening what this device kept
    const waitShort = (this.offline && this.offline.down) || (!this.answeredOnce && method === 'GET');
    const ctl = waitShort && typeof AbortController !== 'undefined' ? new AbortController() : null;
    const timer = ctl ? setTimeout(() => ctl.abort(), 6000) : null;
    try {
      resp = await fetch(this.base + path, { method, headers, body: data, cache: 'no-store', signal: ctl ? ctl.signal : undefined });
      this.answeredOnce = true;
    } catch (err) {
      throw new ApiError(0, 'The engine cannot be reached.');
    } finally { if (timer) clearTimeout(timer); }
    if (opts.raw) {
      if (!resp.ok) throw new ApiError(resp.status, (await resp.json().catch(() => ({}))).error || resp.statusText);
      return resp;
    }
    const json = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      if (resp.status === 401) this.dispatchEvent(new CustomEvent('unauthorized'));
      throw new ApiError(resp.status, json.error || resp.statusText);
    }
    return json;
  }
  get(p) { return this.request('GET', p); }
  post(p, b = {}) { return this.request('POST', p, b); }
  put(p, b = {}) { return this.request('PUT', p, b); }
  patch(p, b = {}) { return this.request('PATCH', p, b); }
  del(p) { return this.request('DELETE', p); }

  // ---- event stream
  connect() {
    this.closedByUs = false;
    const url = (this.base || location.origin).replace(/^http/, 'ws') + '/api/v1/stream';
    let ws;
    try { ws = new WebSocket(url); } catch { return this._again(); }
    this.ws = ws;
    ws.onopen = () => ws.send(JSON.stringify({ type: 'auth', token: this.token, since: this.seq, epoch: this.epoch }));
    ws.onmessage = (msg) => {
      let e;
      try { e = JSON.parse(msg.data); } catch { return; }
      if (e.type === 'hello') {
        const resync = e.resync || (this.epoch && this.epoch !== e.epoch);
        this.epoch = e.epoch;
        this.retry = 0;
        this.connected = true;
        if (resync) this.seq = e.seq;
        this.dispatchEvent(new CustomEvent('status', { detail: { connected: true, resync, device: e.device } }));
        if (this.offline) { this.offline.down = false; this.offline.emit(); this.offline.kick(300); }
        return;
      }
      if (e.type === 'error') { this.dispatchEvent(new CustomEvent('unauthorized')); return; }
      if (typeof e.seq === 'number') {
        if (e.seq <= this.seq) return;                       // already seen (replayed after a reconnect)
        this.seq = e.seq;
      }
      this.dispatchEvent(new CustomEvent('event', { detail: e }));
    };
    ws.onclose = (ev) => {
      this.connected = false;
      this.dispatchEvent(new CustomEvent('status', { detail: { connected: false } }));
      if (ev.code === 4401) { this.dispatchEvent(new CustomEvent('unauthorized')); return; }
      if (!this.closedByUs) this._again();
    };
    ws.onerror = () => {};
  }
  _again() {
    this.retry = Math.min(this.retry + 1, 8);
    setTimeout(() => this.connect(), Math.min(15000, 400 * 2 ** this.retry));
  }
  close() { this.closedByUs = true; if (this.ws) this.ws.close(); }
}

export const api = new Client();
