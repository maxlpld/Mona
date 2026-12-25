// 0.26: a real terminal of the computer where Mona runs, beside the chat. Mona can read it when you ask her about it.
import { api } from './api.js';
import { h, button, put, toast } from './ui.js';

const css = (n, d) => getComputedStyle(document.documentElement).getPropertyValue(n).trim() || d;

// 0.27.2: which computer a terminal is on, told by its colour. The computer where Mona runs keeps the normal colours;
// every other one you reach (ssh) gets its own colour, the same one in every terminal and every time.
const HOST_COLORS = ['#e3a33b', '#4fa8d8', '#b77ed8', '#5fb873', '#e0706a', '#3fb8a8', '#d98c4a', '#8a9cf0'];
const CODES = /\x1b(?:\][^\x07\x1b]*(?:\x07|\x1b\\)|[PX^_][^\x1b]*\x1b\\|\[[0-?]*[ -\/]*[@-~]|[ -\/]*[0-~])/g;
const PROMPT = /(?:^|[\s(\[])([A-Za-z_][A-Za-z0-9._-]*)@([A-Za-z0-9][A-Za-z0-9._-]*)(?:[:\s][^\n]{0,160})?[$#%>\u276f]\s*$/;
function hostBook() { try { return JSON.parse(localStorage.getItem('mona-term-hosts') || '{}') || {}; } catch { return {}; } }
export function hostColor(host, home) {
  if (!host || (home || []).includes(host)) return '';
  const book = hostBook();
  if (!(host in book)) { book[host] = Object.keys(book).length % HOST_COLORS.length; try { localStorage.setItem('mona-term-hosts', JSON.stringify(book)); } catch {} }
  return HOST_COLORS[book[host]];
}
export function promptHost(text) {
  const line = String(text || '').replace(CODES, '').replace(/\r/g, '').split('\n').filter((l) => l.trim()).pop() || '';
  const m = line.match(PROMPT);
  return m ? { user: m[1], host: m[2].replace(/\.$/, '') } : null;
}

export class TerminalPane {
  constructor(ref, ctx) { this.ref = ref; this.ctx = ctx; this.queue = ''; this.end = 0; this.early = []; }

  async mount(host) {
    this.box = h('div', { class: 'term-box' });
    this.keys = h('div', { class: 'term-keys' }, [['Esc', '\x1b'], ['Tab', '\t'], ['Ctrl C', '\x03'], ['Ctrl D', '\x04'], ['Up', '\x1b[A'], ['Down', '\x1b[B'], ['Left', '\x1b[D'], ['Right', '\x1b[C']].map(([n, k]) =>
      h('button', { type: 'button', class: 'term-key', onpointerdown: (e) => { e.preventDefault(); this.type(k); } }, n)));
    this.askBtn = button('Ask Mona about this', { icon: 'ai', kind: 'small ghost term-ask', onclick: () => this.ctx.ask('Look at the terminal: ', false) });
    host.classList.add('term-pane');
    this.badge = h('span', { class: 'term-host', hidden: true });
    host.append(this.badge, this.box, this.keys, this.askBtn);
    if (!document.querySelector('link[data-xterm]')) document.head.append(h('link', { rel: 'stylesheet', href: 'vendor/xterm/xterm.css', 'data-xterm': '1' }));
    const [{ Terminal }, { FitAddon }] = await Promise.all([import('../vendor/xterm/xterm.js'), import('../vendor/xterm/addon-fit.js')]);
    const full = await api.get('/api/v1/terminals/' + this.ref);
    this.term = new Terminal({ fontFamily: css('--mono', 'monospace'), fontSize: 13, cursorBlink: true, scrollback: 8000, theme: this.colors(), allowProposedApi: false, macOptionIsMeta: true, allowTransparency: true });
    this.fit = new FitAddon();
    this.term.loadAddon(this.fit);
    this.term.open(this.box);
    this.term.write(full.buffer);
    this.end = full.end;
    this.home = full.home ? [full.home] : [];               // the computer where Mona (and this shell) runs
    this.tail = '';
    this.watchHost(full.buffer);
    this.term.onTitleChange((title) => { const m = String(title).match(/^([A-Za-z_][\w.-]*)@([A-Za-z0-9][\w.-]*)/); if (m) this.setHost(m[1], m[2]); });
    for (const e of this.early.splice(0)) this.output(e);
    this.term.onData((d) => this.type(d));
    this.term.onResize(({ cols, rows }) => { clearTimeout(this.sizeTimer); this.sizeTimer = setTimeout(() => api.post(`/api/v1/terminals/${this.ref}/size`, { cols, rows }).catch(() => {}), 120); });
    this.term.attachCustomKeyEventHandler((e) => {
      if (e.type === 'keydown' && e.ctrlKey && e.shiftKey && e.code === 'KeyC') { const s = this.term.getSelection(); if (s) navigator.clipboard.writeText(s); e.preventDefault(); return false; }
      if (e.type === 'keydown' && e.ctrlKey && e.shiftKey && e.code === 'KeyV') return false;             // the browser pastes
      return true;
    });
    this.obs = new ResizeObserver(() => this.refit());
    this.obs.observe(this.box);
    this.themeObs = new MutationObserver(() => { this.term.options.theme = this.colors(); });
    this.themeObs.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'data-tone', 'style'] });
    this.refit();
    if (!full.alive) this.ended(full.code);
    else if (!window.matchMedia('(pointer: coarse)').matches) this.term.focus();
  }

  colors() {
    const dark = document.documentElement.dataset.tone === 'dark' || document.documentElement.dataset.theme === 'dark';
    const base = { background: 'rgba(0,0,0,0)', /* 0.27.2: the pane's colour shows through */ foreground: css('--text', dark ? '#eee' : '#111'), cursor: css('--text', '#888'), selectionBackground: dark ? '#4a4a48' : '#d5d3ce' };
    return dark ? { ...base, black: '#2a2a28', red: '#f08a80', green: '#7cc7a0', yellow: '#e3be6b', blue: '#8fb4f0', magenta: '#d3a2e0', cyan: '#7cc7cf', white: '#d8d6d1', brightBlack: '#74726e' }
      : { ...base, black: '#141414', red: '#b3261e', green: '#2e6b4a', yellow: '#8a6a1f', blue: '#2b5cad', magenta: '#8a3d9c', cyan: '#1f6f7a', white: '#5f5e5a', brightBlack: '#77756f', brightWhite: '#141414' };
  }

  refit() { if (!this.term || !this.box.offsetWidth || !this.box.offsetHeight) return; try { this.fit.fit(); } catch {} }
  show() { this.refit(); }

  // keys are sent in order, those typed meanwhile together
  type(d) { this.queue += d; if (!this.sending) this.flush(); }
  async flush() {
    this.sending = true;
    while (this.queue) {
      const data = this.queue; this.queue = '';
      try { await api.post(`/api/v1/terminals/${this.ref}/input`, { data }); } catch (e) { if (!this.over) toast(e.message, 'error'); this.queue = ''; }
    }
    this.sending = false;
  }

  output(e) {
    if (e.end <= this.end) return;
    const fresh = e.end - this.end;
    const data = fresh < e.data.length ? e.data.slice(-fresh) : e.data;
    this.term.write(data);
    this.end = e.end;
    this.watchHost(data);
  }

  // the prompt (user@computer) says where the next command runs
  watchHost(data) {
    this.tail = (this.tail + data).slice(-600);
    const at = promptHost(this.tail);
    if (at) this.setHost(at.user, at.host);
  }

  setHost(user, host) {
    if (!this.home.length) this.home = [host];              // the first prompt is the computer where Mona runs
    const label = `${user}@${host}`;
    if (label === this.where) return;
    this.where = label;
    const color = hostColor(host, this.home);
    this.hostColor = color;
    this.ctx.host.classList.toggle('remote', !!color);
    this.ctx.host.style.setProperty('--term-host', color || 'transparent');
    put(this.badge, color ? label : '');
    this.badge.hidden = !color;
    if (this.ctx.retitle) this.ctx.retitle(label);
    else if (this.ctx.recolor) this.ctx.recolor();
  }

  ended(code) { this.over = true; this.term.write(`\r\n\x1b[2m[ended${code ? ' with code ' + code : ''}]\x1b[0m\r\n`); put(this.askBtn, h('span', {}, 'Close')); this.askBtn.onclick = null; this.askBtn.addEventListener('click', (e) => { e.stopImmediatePropagation(); this.ctx.close(); }, true); }

  onEvent(e) {
    if (e.term !== this.ref) return;
    if (e.type === 'term.output') { if (this.term) this.output(e); else this.early.push(e); }
    else if (e.type === 'term.closed' && this.term) this.ended(e.code);
  }

  closed() { api.del('/api/v1/terminals/' + this.ref).catch(() => {}); }          // the tab was closed: its shell ends
  destroy() { if (this.obs) this.obs.disconnect(); if (this.themeObs) this.themeObs.disconnect(); if (this.term) this.term.dispose(); }
}
