// 0.26: the Boards page: every board as a card with its picture; one opens over the whole page, with Mona a click away.
import { api } from './api.js';
import { h, icon, button, toast, menu, put, confirmDialog, promptDialog } from './ui.js';
import { Home, byChanged, byName, imageThumb } from './home.js';
import { BoardPane } from './boardpane.js';
import { CLIENT } from './desk.js';

const B = '/api/v1/boards';
const url = (b) => `${B}/${encodeURIComponent(b)}`;

export class BoardsView {
  constructor(state, hooks) { this.state = state; this.hooks = hooks; }

  async mount(container, page) {
    this.away();
    this.container = container;
    if (page) { await this.open(decodeURIComponent(page)); return; }
    await this.home();
  }

  away() { if (this.pane) { this.pane.destroy(); this.pane = null; } }
  goHome() { location.hash = '#/boards'; }

  async home() {
    let r;
    try { r = await api.get(B); } catch (e) { r = { boards: [], root: '', error: e.message }; }
    const home = new Home({
      title: 'Boards', sub: 'Sketch, write, plan — then let Mona turn it into notes, to-dos or a 3D model.', menuButton: this.hooks.menuButton,
      choices: [
        { title: 'New board', text: 'An empty sheet without edges.', icon: 'board', onclick: () => this.create() },
        { title: 'Beside a chat', text: 'Draw while you talk with Mona.', icon: 'desk-panel', onclick: async () => { const b = (await api.post(B, { title: '' })).board; this.hooks.deskChat('board', b, b); } },
      ],
      heading: 'Your boards', items: r.boards || [], sortKey: 'mona-board-sort',
      sorts: [['recent', 'Last changed', byChanged()], ['name', 'Name', byName('title')]], search: (b) => b.title,
      empty: { icon: 'board', title: r.error || 'No board yet.', text: 'Start one and write with a pen, a finger or the mouse.' },
      card: (b) => ({
        title: b.title, icon: 'board', changed: b.modified, meta: '',
        thumb: b.preview ? async (box) => { const x = await api.request('GET', url(b.board) + '/picture', undefined, { raw: true }); await imageThumb(box, URL.createObjectURL(await x.blob())); } : null,
        open: () => { location.hash = '#/boards/' + encodeURIComponent(b.board); },
        menu: (anchor) => menu(anchor, [
          { label: 'Open beside a chat', icon: 'desk-panel', onclick: () => this.hooks.deskChat('board', b.board, b.title) },
          { label: 'Rename…', icon: 'rename', onclick: async () => { const t = await promptDialog('Rename the board', 'Name', b.title); if (t) { await api.patch(url(b.board), { title: t }).catch((e) => toast(e.message, 'error')); this.home(); } } },
          { label: 'Delete', icon: 'trash', danger: true, onclick: async () => { if (await confirmDialog('Delete this board?', `${b.title} goes to the trash of the Boards folder.`, 'Delete', 'danger')) { await api.del(url(b.board)); this.home(); } } },
        ]),
      }),
      footer: h('span', {}, 'Your boards are in ', h('code', {}, r.root || ''), '.'),
    });
    home.render(this.container);
  }

  async create() { const r = await api.post(B, { title: '' }); location.hash = '#/boards/' + encodeURIComponent(r.board); }

  async open(board) {
    const host = h('div', { class: 'desk-pane solo' });
    const title = h('h1', {}, board);
    put(this.container, h('div', { class: 'doc-page' }, h('div', { class: 'topbar' }, this.hooks.menuButton(), button('All boards', { icon: 'arrow-left', iconOnly: true, kind: 'ghost back-btn', onclick: () => this.goHome() }),
      h('div', { class: 'titles' }, title), h('div', { class: 'row' }, button('Beside a chat', { icon: 'desk-panel', kind: 'ghost', onclick: () => this.hooks.deskChat('board', this.pane.ref, this.pane.ref) }))), host));
    this.pane = new BoardPane(board, { state: this.state, client: CLIENT, host, chatId: () => '', ask: (text, send) => this.hooks.deskChat('board', this.pane.ref, this.pane.ref, text, send), open: () => {}, close: () => this.goHome(),
      retitle: (t) => { title.textContent = t; history.replaceState(null, '', '#/boards/' + encodeURIComponent(t)); } });
    try { await this.pane.mount(host); } catch (e) { put(host, h('div', { class: 'desk-empty' }, icon('warning'), h('p', {}, e.message))); }
  }

  onEvent(e) { if (this.pane) this.pane.onEvent(e); }
}
