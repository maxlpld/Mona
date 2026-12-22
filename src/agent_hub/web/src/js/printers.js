// 0.26: every printer in one place — those on your network and those of your accounts: what each is doing, its camera,
// light, speed, filaments, pause and stop. Used on the Workshop page and beside a chat.
import { api } from './api.js';
import { h, icon, button, toast, put, menu, dialog, confirmDialog, promptDialog, select, field } from './ui.js';
import { swatch, duration } from './slicing.js';

const STATE = { idle: 'Ready', finished: 'Finished', failed: 'Stopped', printing: 'Printing', paused: 'Paused', preparing: 'Preparing', offline: 'Offline', unknown: 'Connecting' };
const ACTIVE = ['printing', 'preparing', 'paused'];
const SPEEDS = [['1', 'Silent'], ['2', 'Standard'], ['3', 'Sport'], ['4', 'Ludicrous']];
const deg = (v) => (v === null || v === undefined ? '–' : Math.round(v) + '°');

/** The live camera: one picture after the other, only while it is on the screen. */
class Camera {
  constructor(pid) { this.pid = pid; this.img = h('img', { alt: 'Camera of the printer', hidden: true }); this.note = h('div', { class: 'cam-note' }, icon('camera'), h('span', {}, 'Connecting to the camera…')); this.el = h('div', { class: 'printer-cam' }, this.img, this.note); this.run(); }
  stop() { this.over = true; if (this.url) URL.revokeObjectURL(this.url); }
  async run() {
    await new Promise((r) => setTimeout(r, 60));
    let fails = 0;
    while (!this.over) {
      if (!this.el.isConnected || document.hidden || !this.el.offsetWidth) { await new Promise((r) => setTimeout(r, 800)); continue; }
      try {
        const r = await api.request('GET', `/api/v1/printers/${this.pid}/camera`, undefined, { raw: true });
        const url = URL.createObjectURL(await r.blob());
        this.img.src = url; this.img.hidden = false; this.note.hidden = true;
        if (this.url) URL.revokeObjectURL(this.url);
        this.url = url; fails = 0;
        await new Promise((x) => setTimeout(x, 700));
      } catch (e) {
        fails += 1;
        this.note.hidden = false; this.img.hidden = true;
        put(this.note, icon('camera'), h('span', {}, e.message));
        await new Promise((r) => setTimeout(r, Math.min(20000, 3000 * fails)));
      }
    }
  }
}

export class PrintersPane {
  // compact: beside a chat
  constructor(ref = '', ctx = null) { this.ctx = ctx; this.cams = new Map(); this.data = { printers: [], accounts: [], models: [], slicer: {} }; this.open = new Set(); }

  async mount(host) {
    this.root = h('div', { class: 'printers' });
    host.append(this.ctx ? h('div', { class: 'pane-bar' }, h('strong', {}, '3D printers'), h('span', { class: 'spacer' }), button('Connect a printer', { icon: 'plus', iconOnly: true, kind: 'ghost small', onclick: (e) => this.connectMenu(e.currentTarget) })) : h('span', { hidden: true }), this.root);
    await this.load();
  }

  destroy() { this.gone = true; for (const c of this.cams.values()) c.stop(); this.cams.clear(); }

  async load() {
    const n = this.asked = (this.asked || 0) + 1;
    const data = await api.get('/api/v1/printers');
    if (n !== this.asked || this.gone) return;                 // a newer answer is on its way
    this.data = data; this.render(); if (this.onload) this.onload(this.data);
  }

  onEvent(e) {
    if (this.gone || !this.root) return;
    if (['printers.changed', 'printer.changed'].includes(e.type)) { clearTimeout(this.timer); this.timer = setTimeout(() => this.load().catch(() => {}), 200); }
  }

  render() {
    if (!this.root) return;
    if (this.root.contains(document.activeElement) && document.activeElement.tagName === 'SELECT') return;      // a list is open
    const { printers, accounts } = this.data;
    for (const [id, c] of [...this.cams]) if (!printers.some((p) => p.id === id && p.camera && p.online)) { c.stop(); this.cams.delete(id); }
    if (!printers.length) {
      put(this.root, h('div', { class: 'desk-empty' }, icon('printer3d'), h('h2', {}, 'Connect your printers'),
        h('p', {}, 'Each printer on your network, or all printers of an account with their maker at once. Several accounts are fine.'),
        h('div', { class: 'row' }, button('Printer on my network', { kind: 'primary', icon: 'plus', onclick: () => this.addLan() }), button('Printer account', { icon: 'user', onclick: () => this.addAccount() }))));
      return;
    }
    const multi = new Set(printers.map((p) => p.account || '')).size > 1 && accounts.length > 0;
    put(this.root, h('div', { class: 'printer-grid' }, printers.map((p) => this.card(p, multi))));
  }

  async act(p, action, value) {
    try { await api.post(`/api/v1/printers/${p.id}/act`, { action, value }); } catch (e) { if (/Developer mode/i.test(e.message)) dialog('The printer did not accept this', h('p', {}, e.message), [{ label: 'OK', kind: 'primary' }]); else toast(e.message, 'error'); }
    setTimeout(() => this.load().catch(() => {}), 700);
  }

  card(p, multi) {
    const s = p.status;
    const busy = ACTIVE.includes(s.state);
    let cam = this.cams.get(p.id);
    if (p.online && p.camera && !cam) { cam = new Camera(p.id); this.cams.set(p.id, cam); }
    const facts = [['nozzle', 'Nozzle', deg(s.nozzle), s.nozzle_target], ['layers', 'Bed', deg(s.bed), s.bed_target], s.chamber ? ['box', 'Chamber', deg(s.chamber), 0] : null].filter(Boolean);
    const ctl = p.control;
    return h('section', { class: 'printer' + (p.online ? '' : ' off'), 'aria-label': p.name, 'data-printer': p.id },
      h('header', { class: 'printer-head' }, h('div', { class: 'grow' }, h('h3', {}, p.name), h('div', { class: 'muted small-text' }, [p.model, multi && p.account ? p.account : '', p.via === 'cloud' ? 'through the account' : ''].filter(Boolean).join(' · '))),
        h('span', { class: 'printer-state ' + (p.online ? s.state : 'offline') }, p.online ? STATE[s.state] || s.state : 'Offline'),
        p.online ? button('Refresh', { icon: 'refresh', iconOnly: true, kind: 'ghost small', onclick: async () => { await this.act(p, 'refresh'); toast(`${p.name}: asked for its state`); } }) : null,
        button('Set up ' + p.name, { icon: 'more', iconOnly: true, kind: 'ghost small', onclick: (e) => this.setup(p, e.currentTarget) })),
      cam ? cam.el : null,
      !p.online ? h('p', { class: 'muted small-text printer-why' }, p.why) : null,
      p.online && busy ? h('div', { class: 'printer-job' }, h('div', { class: 'printer-job-name', title: s.job }, s.job || 'Print'),
        h('div', { class: 'printer-bar', role: 'progressbar', 'aria-valuenow': s.percent || 0, 'aria-valuemin': 0, 'aria-valuemax': 100 }, h('div', { style: { width: (s.percent || 0) + '%' } })),
        h('div', { class: 'printer-job-facts' }, h('strong', {}, `${s.percent || 0} %`), s.minutes_left ? h('span', {}, duration(s.minutes_left * 60) + ' left') : null, s.layers ? h('span', {}, `layer ${s.layer || 0} of ${s.layers}`) : null),
        s.stage && s.stage !== 'printing' ? h('div', { class: 'muted small-text' }, s.stage) : null) : null,
      p.online && !busy && s.job && ['finished', 'failed'].includes(s.state) ? h('p', { class: 'muted small-text' }, `Last: ${s.job}`) : null,
      s.error || s.alerts.length ? h('div', { class: 'print-note bad' }, icon('warning'), h('span', {}, `The printer reports ${s.error ? 'error ' + s.error : 'an alert: ' + s.alerts[0]}. Its screen says what to do.`)) : null,
      p.online ? h('div', { class: 'printer-facts' }, facts.map(([ic, label, v, target]) => h('div', { class: 'printer-fact', title: label }, icon(ic), h('span', {}, h('strong', {}, v), target ? h('small', {}, ` / ${Math.round(target)}°`) : null, h('small', { class: 'muted' }, label))))) : null,
      s.filaments.length ? h('div', { class: 'printer-filaments' }, s.filaments.map((f) => h('div', { class: 'spool' + (f.active ? ' active' : '') + (f.empty ? ' void' : ''), title: f.empty ? `${f.label}: empty` : `${f.label}: ${f.name || f.type}${f.left !== null ? `, ${f.left} % left` : ''}${f.active ? ' (in use)' : ''}` }, swatch(f.empty ? '' : f.color), h('span', {}, f.empty ? 'empty' : f.type), h('small', { class: 'muted' }, f.label)))) : null,
      p.online ? h('div', { class: 'printer-actions' },
        busy ? (s.state === 'paused' ? button('Resume', { icon: 'play', kind: 'small primary', disabled: !ctl, onclick: () => this.act(p, 'resume') }) : button('Pause', { icon: 'pause', kind: 'small', disabled: !ctl, onclick: () => this.act(p, 'pause') })) : null,
        busy ? button('Stop', { icon: 'stop', kind: 'small danger', disabled: !ctl, onclick: async () => { if (await confirmDialog(`Stop the print on ${p.name}?`, `“${s.job || 'The print'}” cannot be continued afterwards.`, 'Stop the print', 'danger solid')) this.act(p, 'stop'); } }) : null,
        h('span', { class: 'spacer' }),
        busy ? h('select', { class: 'printer-speed', 'aria-label': 'Speed', disabled: !ctl, onchange: (e) => { this.act(p, 'speed', +e.target.value); e.target.blur(); } }, SPEEDS.map(([v, l]) => h('option', { value: v, selected: String(s.speed) === v }, l))) : null,
        s.light ? button(s.light === 'on' ? 'Light off' : 'Light on', { icon: 'light', iconOnly: true, kind: 'ghost small' + (s.light === 'on' ? ' active' : ''), disabled: !ctl, onclick: () => this.act(p, 'light', s.light !== 'on') }) : null) : null,
      p.online && !ctl && p.help ? h('details', { class: 'printer-help' }, h('summary', {}, icon('info'), 'Mona can watch this printer, not control it yet'), h('p', { class: 'small-text' }, p.via === 'cloud' ? 'Its account only lets other apps watch. To pause, light or start prints from Mona, connect it with its address and access code while you are on its network.' : p.help), p.via === 'cloud' ? button('Connect on the network…', { kind: 'small', onclick: () => this.addLan(p) }) : null) : null);
  }

  // ------------------------------------------------------------ setting up
  connectMenu(anchor) {
    menu(anchor, [{ label: 'Printer on my network…', icon: 'printer3d', onclick: () => this.addLan() }, { label: 'Printer account…', icon: 'user', onclick: () => this.addAccount() },
      ...(this.data.accounts.length ? ['-', ...this.data.accounts.map((a) => ({ label: `${a.email}: look for new printers`, icon: 'refresh', onclick: async () => { try { const r = await api.post(`/api/v1/printers/accounts/${a.id}/refresh`); toast(r.added ? `${r.added} new printer${r.added > 1 ? 's' : ''}` : 'No new printer'); } catch (e) { toast(e.message, 'error'); } } })),
        ...this.data.accounts.map((a) => ({ label: `Sign out ${a.email}`, icon: 'trash', danger: true, onclick: async () => { if (await confirmDialog('Sign out this account?', `The printers that Mona only knows through ${a.email} leave the list.`, 'Sign out', 'danger')) await api.del(`/api/v1/printers/accounts/${a.id}`); } }))] : [])]);
  }

  setup(p, anchor) {
    const patch = (b) => api.patch(`/api/v1/printers/${p.id}`, b).catch((e) => toast(e.message, 'error'));
    menu(anchor, [
      { label: 'Rename…', icon: 'rename', onclick: async () => { const n = await promptDialog('Rename the printer', 'Name', p.name); if (n) patch({ name: n }); } },
      { label: `Model and nozzle… (${p.nozzle} mm)`, icon: 'nozzle', onclick: async () => {
        const m = select(this.data.models.map((x) => [x.code, x.name]), p.model_code, () => {}, 'Model'), n = select(['0.2', '0.4', '0.6', '0.8'].map((x) => [x, x + ' mm']), p.nozzle, () => {}, 'Nozzle');
        const r = await dialog(p.name, h('div', { class: 'form' }, field('Model', m), field('Nozzle', n)), [{ label: 'Cancel' }, { label: 'Save', kind: 'primary', value: () => 'ok' }]);
        if (r === 'ok') patch({ model: m.value, nozzle: n.value });
      } },
      { label: p.via === 'lan' ? 'Address and access code…' : 'Connect on the network…', icon: 'link', onclick: () => this.addLan(p) },
      '-',
      { label: 'Remove', icon: 'trash', danger: true, onclick: async () => { if (await confirmDialog('Remove this printer?', `Mona forgets ${p.name} and its access code. The printer itself does not change.`, 'Remove', 'danger')) await api.del(`/api/v1/printers/${p.id}`).catch((e) => toast(e.message, 'error')); } },
    ]);
  }

  async addLan(p = null) {
    const host = h('input', { type: 'text', value: p ? p.host || '' : '', placeholder: '192.168.x.x', inputmode: 'decimal', autocomplete: 'off' });
    const code = h('input', { type: 'text', value: '', placeholder: '8 characters', autocomplete: 'off', autocapitalize: 'off', spellcheck: 'false' });
    const serial = h('input', { type: 'text', value: p ? p.serial : '', placeholder: 'read from the printer when left empty', autocomplete: 'off' });
    const name = h('input', { type: 'text', value: p ? p.name : '', placeholder: 'My printer' });
    const found = h('div', { class: 'desk-choose' });
    const status = h('p', { class: 'cad-warn', role: 'status' });
    const look = button('Find printers on my network', { icon: 'search', onclick: async () => {
      look.disabled = true; put(found, h('p', { class: 'muted' }, 'Listening for printers…'));
      try {
        const r = await api.post('/api/v1/printers/find', { seconds: 6 });
        put(found, r.found.length ? r.found.map((d) => h('button', { type: 'button', class: 'desk-choice', onclick: () => { host.value = d.host; serial.value = d.serial; if (!name.value) name.value = d.name || d.model; code.focus(); } }, icon('printer3d'), h('span', {}, d.name || d.model), h('small', { class: 'muted' }, `${d.model} · ${d.host}${d.connected ? ' · connected' : ''}`)))
          : h('p', { class: 'muted small-text' }, 'None heard. That is normal when Mona runs on another network or in a container: type the address below.'));
      } catch (e) { put(found, h('p', { class: 'cad-warn' }, e.message)); }
      look.disabled = false;
    } });
    const connect = button('Connect', { kind: 'primary', onclick: async () => {
      connect.disabled = true; status.className = 'muted'; status.textContent = 'Connecting…';
      try { const r = await api.post('/api/v1/printers', { host: host.value, code: code.value, serial: serial.value, name: name.value, model: p ? p.model_code : '' }); toast(`${r.name} is connected`); box.closest('.overlay').querySelector('.dialog-head .btn').click(); this.load(); } catch (e) { status.className = 'cad-warn'; status.textContent = e.message; }
      connect.disabled = false;
    } });
    const box = h('div', { class: 'form' }, p ? null : look, found, field('Address', host, 'On the printer: Settings › Network (WLAN).'), field('Access code', code, 'On the same page. It stays on the computer where Mona runs.'), field('Serial number', serial), field('Name', name),
      h('details', { class: 'printer-help' }, h('summary', {}, icon('info'), 'To control it, and not only watch'), h('p', { class: 'small-text' }, 'With current firmware the printer takes commands from other apps only when “LAN only mode” and then “Developer mode” are on (same page of its screen). While LAN only is on, the maker’s phone app and cloud do not reach that printer.')),
      status, h('div', { class: 'print-foot' }, h('span', { class: 'grow' }), connect));
    dialog(p ? `Connect ${p.name} on the network` : 'Printer on my network', box, []);
  }

  async addAccount() {
    const email = h('input', { type: 'email', placeholder: 'you@example.com', autocomplete: 'off' });
    const region = select([['global', 'Europe, America, rest of the world'], ['china', 'China']], 'global', () => {}, 'Region');
    const code = h('input', { type: 'text', inputmode: 'numeric', autocomplete: 'one-time-code', placeholder: '6 digits' });
    const token = h('input', { type: 'password', autocomplete: 'off', placeholder: 'Access token' });
    const status = h('p', { role: 'status' });
    const say = (t, bad) => { status.className = bad ? 'cad-warn' : 'muted'; status.textContent = t; };
    const second = h('div', { class: 'form', hidden: true }, field('Code from the e-mail', code));
    const add = async (body) => {
      say('Signing in…');
      try { const r = await api.post('/api/v1/printers/accounts', { email: email.value, region: region.value, ...body }); toast(r.added ? `${r.added} printer${r.added > 1 ? 's' : ''} added` : 'Signed in: no new printer'); box.closest('.overlay').querySelector('.dialog-head .btn').click(); this.load(); } catch (e) { say(e.message, true); }
    };
    let sent = false;
    const go = button('Send me a code', { kind: 'primary', onclick: async () => {
      if (sent) { await add({ code: code.value }); return; }
      say('Asking for a code…');
      try { await api.post('/api/v1/printers/accounts/code', { email: email.value, region: region.value }); sent = true; second.hidden = false; go.querySelector('span:last-child').textContent = 'Sign in'; say('The code is in your e-mail.'); code.focus(); } catch (e) { say(e.message, true); }
    } });
    const box = h('div', { class: 'form' }, h('p', { class: 'muted small-text' }, 'Mona never asks for the password: the maker of your printers sends a code to the e-mail address of the account. Add as many accounts as you like, one after the other.'), field('E-mail of the account', email), field('Region', region), second,
      h('details', { class: 'printer-help' }, h('summary', {}, icon('key'), 'Use an access token instead'), field('Token', token), button('Sign in with the token', { kind: 'small', onclick: () => add({ token: token.value }) })),
      h('p', { class: 'muted small-text' }, 'Through an account, Mona can watch the printers from anywhere. Their camera and controls need the address and the access code.'), status, h('div', { class: 'print-foot' }, h('span', { class: 'grow' }), go));
    dialog('Printer account', box, []);
  }
}
