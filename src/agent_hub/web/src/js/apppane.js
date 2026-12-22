// 0.26: a live app beside the chat (a game, a simulation, a small tool Mona wrote). It runs in a closed frame: it cannot
// reach Mona, your files or your sign-in; its saved state goes through here, and what goes wrong in it is said to Mona.
import { api } from './api.js';
import { h, icon, button, toast, menu, put } from './ui.js';
import { VersionBar } from './versions.js';

export class AppPane {
  constructor(ref, ctx) { this.ref = ref; this.ctx = ctx; this.problems = []; this.pending = []; }

  async mount(host) {
    this.info = await api.get('/api/v1/live/' + this.ref);
    this.versions = new VersionBar({ onView: (n) => { this.at = n; this.load(); }, onRestore: async (n) => { try { this.info = await api.post(`/api/v1/live/${this.ref}/restore`, { n }); toast(`Version ${n} is back`); } catch (e) { toast(e.message, 'error'); } this.at = null; this.versions.set(this.info.versions); this.load(); } });
    this.warnEl = h('div', { class: 'app-problems', hidden: true });
    this.stage = h('div', { class: 'app-stage' });
    host.append(h('div', { class: 'pane-bar' }, this.versions.el, h('span', { class: 'spacer' }),
      button('Reload', { icon: 'refresh', iconOnly: true, kind: 'ghost small', onclick: () => this.load() }),
      button('More', { icon: 'more', iconOnly: true, kind: 'ghost small', onclick: (e) => this.more(e.currentTarget) })), this.warnEl, this.stage);
    this.listen = (e) => this.message(e);
    window.addEventListener('message', this.listen);
    this.at = null;
    this.versions.set(this.info.versions);
    this.load();
  }

  destroy() { window.removeEventListener('message', this.listen); clearTimeout(this.sendTimer); }

  url() { return `${api.base}/preview/${this.ref}/${this.at === null ? 'live' : this.at}/`; }

  load() {
    this.problems = [];
    this.showProblems();
    this.frame = h('iframe', { class: 'app-frame', title: this.info.title, sandbox: 'allow-scripts allow-forms allow-modals allow-popups allow-pointer-lock allow-downloads', allow: 'fullscreen; autoplay', src: this.url() + '?t=' + Date.now() });
    put(this.stage, this.frame);
  }

  message(e) {
    if (!this.frame || e.source !== this.frame.contentWindow || !e.data || e.data.mona !== 1) return;
    if (e.data.type === 'state' && this.at === null) {
      this.info.state = e.data.state;
      clearTimeout(this.stateTimer);
      this.stateTimer = setTimeout(() => api.request('PUT', `/api/v1/live/${this.ref}/state`, { state: this.info.state, client: this.ctx.client }).catch((err) => toast(err.message, 'error')), 120);
    } else if (e.data.type === 'log') {
      const item = { level: String(e.data.level || 'error'), text: String(e.data.text || ''), where: String(e.data.where || '') };
      this.pending.push(item);
      clearTimeout(this.sendTimer);
      this.sendTimer = setTimeout(() => { const items = this.pending.splice(0); api.post(`/api/v1/live/${this.ref}/log`, { items }).catch(() => {}); }, 250);
      if (item.level === 'error') { this.problems.push(item); this.showProblems(); }
    }
  }

  showProblems() {
    const n = this.problems.length;
    this.warnEl.hidden = !n;
    if (n) put(this.warnEl, icon('warning'), h('span', { class: 'grow', title: this.problems.map((p) => p.text).join('\n') }, this.problems[n - 1].text.split('\n')[0].slice(0, 160)), n > 1 ? h('span', { class: 'muted' }, `+${n - 1}`) : null,
      button('Ask Mona to fix it', { kind: 'small', onclick: () => this.ctx.ask(`The app “${this.info.title}” has a problem, please fix it:\n` + this.problems.slice(-5).map((p) => `- ${p.text}${p.where ? ` (${p.where})` : ''}`).join('\n'), true) }));
  }

  more(anchor) {
    menu(anchor, [
      { label: 'Open in its own window', icon: 'app-window', onclick: () => window.open(this.url(), '_blank', 'noopener') },
      { label: 'Clear what it saved', icon: 'eraser', onclick: async () => { await api.request('PUT', `/api/v1/live/${this.ref}/state`, { state: {} }); this.load(); } },
      { label: 'Open its folder in Code', icon: 'code', onclick: async () => { try { await api.post('/api/v1/code/open', { path: this.info.folder }); location.hash = '#/code'; } catch (e) { toast(e.message, 'error'); } } },
    ]);
  }

  async onEvent(e) {
    if (e.app !== this.ref) return;
    if (e.type === 'app.changed') {
      const before = this.info.mark;
      const n = this.asked = (this.asked || 0) + 1;
      let info;
      try { info = await api.get('/api/v1/live/' + this.ref); } catch { return; }
      if (n !== this.asked) return;
      this.info = info;
      if (this.versions) this.versions.set(this.info.versions);
      if ((e.reload || this.info.mark !== before) && this.at === null) this.load();
    } else if (e.type === 'app.state' && e.client !== this.ctx.client && this.frame) {
      this.info.state = e.state;
      this.frame.contentWindow.postMessage({ mona: 1, type: 'state', state: e.state }, '*');
    }
  }
}
