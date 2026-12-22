// 0.26: a real terminal of the computer where Mona runs, beside the chat. Mona can read it when you ask her about it.
import { api } from './api.js';
import { h, button, put, toast } from './ui.js';

const css = (n, d) => getComputedStyle(document.documentElement).getPropertyValue(n).trim() || d;

export class TerminalPane {
  constructor(ref, ctx) { this.ref = ref; this.ctx = ctx; this.queue = ''; this.end = 0; this.early = []; }

  async mount(host) {
    this.box = h('div', { class: 'term-box' });
    this.keys = h('div', { class: 'term-keys' }, [['Esc', '\x1b'], ['Tab', '\t'], ['Ctrl C', '\x03'], ['Ctrl D', '\x04'], ['Up', '\x1b[A'], ['Down', '\x1b[B'], ['Left', '\x1b[D'], ['Right', '\x1b[C']].map(([n, k]) =>
      h('button', { type: 'button', class: 'term-key', onpointerdown: (e) => { e.preventDefault(); this.type(k); } }, n)));
    this.askBtn = button('Ask Mona about this', { icon: 'ai', kind: 'small ghost term-ask', onclick: () => this.ctx.ask('Look at the terminal: ', false) });
    host.classList.add('term-pane');
    host.append(this.box, this.keys, this.askBtn);
    if (!document.querySelector('link[data-xterm]')) document.head.append(h('link', { rel: 'stylesheet', href: 'vendor/xterm/xterm.css', 'data-xterm': '1' }));
    const [{ Terminal }, { FitAddon }] = await Promise.all([import('../vendor/xterm/xterm.js'), import('../vendor/xterm/addon-fit.js')]);
    const full = await api.get('/api/v1/terminals/' + this.ref);
    this.term = new Terminal({ fontFamily: css('--mono', 'monospace'), fontSize: 13, cursorBlink: true, scrollback: 8000, theme: this.colors(), allowProposedApi: false, macOptionIsMeta: true });
    this.fit = new FitAddon();
    this.term.loadAddon(this.fit);
    this.term.open(this.box);
    this.term.write(full.buffer);
    this.end = full.end;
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
    const base = { background: css('--window', dark ? '#0e0e0e' : '#fff'), foreground: css('--text', dark ? '#eee' : '#111'), cursor: css('--text', '#888'), selectionBackground: dark ? '#4a4a48' : '#d5d3ce' };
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
    this.term.write(fresh < e.data.length ? e.data.slice(-fresh) : e.data);
    this.end = e.end;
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
