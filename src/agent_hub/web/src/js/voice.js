// Browser microphone → 16 kHz mono 16-bit PCM, sent to the engine for transcription (offline, where
// Mona runs). Works on the iPhone (Safari) as well; nothing is uploaded elsewhere.
export class Recorder {
  async start() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      throw new Error('This browser gives no microphone access here (it needs HTTPS, e.g. through Tailscale Serve).');
    }
    this.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true } })
      .catch(() => { throw new Error('Microphone access was refused.'); });
    const Ctx = window.AudioContext || window.webkitAudioContext;
    this.ctx = new Ctx();
    this.rate = this.ctx.sampleRate;
    this.chunks = [];
    const source = this.ctx.createMediaStreamSource(this.stream);
    this.node = this.ctx.createScriptProcessor(4096, 1, 1);
    this.node.onaudioprocess = (e) => this.chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
    source.connect(this.node);
    this.node.connect(this.ctx.destination);
  }

  stop() {
    try { this.node.disconnect(); } catch {}
    try { this.stream.getTracks().forEach((t) => t.stop()); } catch {}
    try { this.ctx.close(); } catch {}
    return toPcm16(this.chunks || [], this.rate || 16000, 16000);
  }
}

export function toPcm16(chunks, from, to) {
  const total = chunks.reduce((n, c) => n + c.length, 0);
  const input = new Float32Array(total);
  let o = 0;
  for (const c of chunks) { input.set(c, o); o += c.length; }
  const ratio = from / to;
  const n = Math.floor(total / ratio);
  const out = new Int16Array(n);
  for (let i = 0; i < n; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(total, Math.floor((i + 1) * ratio));
    let sum = 0;
    for (let j = start; j < end; j++) sum += input[j];
    const v = Math.max(-1, Math.min(1, sum / Math.max(1, end - start)));
    out[i] = v < 0 ? v * 0x8000 : v * 0x7fff;
  }
  return new Uint8Array(out.buffer);
}

// 0.22: dictation for any text field, the same way as in the message box: the microphone button (pressed while it
// records), Ctrl+Space to start and stop, F11 held while speaking. The words are put at the caret, never sent.
//   new Dictation({ button, target: () => textarea, api, toast, oninsert })
export class Dictation {
  constructor({ button, target, api, toast, oninsert = null }) {
    Object.assign(this, { button, target, api, toast, oninsert });
    this.recorder = null;
    this.keyup = (e) => { if (e.key === 'F11' && this.recorder && this.recorder.hold) this.stop(); };
    document.addEventListener('keyup', this.keyup);
  }

  // the two shortcuts of the message box; returns true when the key was one of them
  key(e) {
    if (e.ctrlKey && e.key === ' ') { e.preventDefault(); this.toggle(); return true; }
    if (e.key === 'F11' && !e.repeat) { e.preventDefault(); this.start(true); return true; }
    return e.key === 'F11';
  }

  toggle() { if (this.recorder) this.stop(); else this.start(false); }

  async start(hold = true) {
    if (this.recorder) return;
    this.recorder = new Recorder();
    this.recorder.hold = hold;
    try { await this.recorder.start(); } catch (e) { this.recorder = null; this.toast(e.message, 'error'); return; }
    this.button.classList.add('recording');
    this.button.setAttribute('aria-pressed', 'true');
  }

  async stop() {
    const rec = this.recorder;
    this.recorder = null;
    this.button.classList.remove('recording');
    this.button.setAttribute('aria-pressed', 'false');
    if (!rec) return;
    const pcm = rec.stop();
    if (!pcm.byteLength) return;
    try {
      const r = await this.api.request('POST', '/api/v1/voice/transcribe?rate=16000', pcm, { type: 'application/octet-stream' });
      if (r.text) this.insert(r.text); else this.toast('Nothing was recognised.');
    } catch (e) { this.toast(e.message, 'error'); }
  }

  // at the caret (or over the selection), with a space where words would touch
  insert(text) {
    const el = this.target();
    if (!el) return;
    const start = el.selectionStart ?? el.value.length; const end = el.selectionEnd ?? el.value.length;
    const before = el.value.slice(0, start); const after = el.value.slice(end);
    const piece = (before && !/\s$/.test(before) ? ' ' : '') + text + (after && !/^[\s.,;:!?)]/.test(after) ? ' ' : '');
    el.setRangeText(piece, start, end, 'end');
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.focus();
    if (this.oninsert) this.oninsert(text);
  }

  destroy() { document.removeEventListener('keyup', this.keyup); if (this.recorder) { try { this.recorder.stop(); } catch {} this.recorder = null; } }
}
