// 0.28: Purrsuit — learn a subject properly, with Mona as a tutor. A lesson is a Mona chat in learn mode (same model,
// effort, agents, sync and phone layout as every chat); this page shows the lesson map beside it, the lessons as
// cards, and the knowledge record: every idea you established, with the reasoning that joins them.
//   #/learn                 start screen: what do you want to understand? · your lessons
//   #/learn/<chat>          one lesson: the map on the left, the lesson on the right
//   #/learn/knowledge       what you know, as a graph and a list
import { api } from './api.js';
import { h, icon, button, toast, menu, put, clear, confirmDialog, promptDialog, dialog, timeAgo } from './ui.js';
import { Home, byChanged, byName } from './home.js';
import { ChatView } from './chat.js';
import { progress, mapView } from './learnblocks.js';
import { toHtml } from './formula.js';

const B = '/api/v1/learn';
const PHASE = { probe: 'Finding where you start', teach: 'Learning', done: 'Map completed', practice: 'Practice' };
const fx = (text, tag = 'span', cls = 'fx') => h(tag, { class: cls, html: toHtml(String(text ?? '')) });
const phone = () => window.matchMedia && window.matchMedia('(max-width: 760px)').matches;
function load(k) { try { return localStorage.getItem(k) || ''; } catch { return ''; } }
function store(k, v) { try { localStorage.setItem(k, v); } catch {} }

export class LearnView {
  constructor(state, hooks) { this.state = state; this.hooks = hooks; }

  async mount(container, page) {
    this.away();
    this.container = container;
    this.page = page || '';
    if (this.page === 'knowledge') return this.knowledge();
    if (this.page) return this.session(this.page);
    return this.home();
  }

  away() {
    if (this.chatView) { this.chatView.away(); this.chatView = null; }
    if (this.starter) { this.starter.away(); this.starter = null; }
    this.sessionId = '';
  }

  goHome() { location.hash = '#/learn'; }

  // ------------------------------------------------------------ start screen
  async home() {
    let ov = { sessions: [], ideas: 0, manim: {} };
    try { ov = await api.get(B); } catch (e) { ov.error = e.message; }
    this.overview = ov;
    // the same message box as a chat: you choose the model, its version and effort; the lesson opens once sent
    this.starter = new ChatView(this.state, { menuButton: () => h('span'), newChat: () => {}, openChat: (id) => { location.hash = '#/learn/' + id; },
      refreshList: this.hooks.refreshList || (() => {}), startedAt: (id) => '#/learn/' + id,
      context: () => 'I want to learn this, with your method (find where I start, then the lesson map):' });
    const slot = h('div', { class: 'learn-ask-box' });
    this.starter.mountStarter(slot, '');
    this.starter.draft = { ...(this.starter.draft || {}), mode: 'learn' };
    this.starter.input.placeholder = 'Fourier transforms, how a transistor works, the Ising model…';
    const hero = h('div', { class: 'learn-hero' }, h('img', { class: 'mona-mascot', src: 'img/mona-mascot.svg', alt: '', width: 56, height: 56 }),
      h('div', { class: 'learn-hero-text' }, h('h2', {}, 'What do you want to understand?'),
        h('p', { class: 'muted' }, 'Mona finds what you already know, draws the way to your goal, then teaches one step at a time — you predict, she explains, you check — with curves you can move and animations.')),
      slot);
    const sessions = (ov.sessions || []).filter((s) => !s.archived);
    const m = ov.manim || {};
    const home = new Home({
      title: 'Purrsuit', sub: 'Learn a subject properly, one step at a time.', menuButton: this.hooks.menuButton,
      before: hero,
      choices: [
        { title: 'Your knowledge', text: ov.ideas ? `${ov.ideas} idea${ov.ideas > 1 ? 's' : ''} you established, and how they connect.` : 'What you establish in lessons is kept here.', icon: 'nodes', plus: false, onclick: () => { location.hash = '#/learn/knowledge'; } },
        { title: 'From a chat', text: 'Learn what you were working on in one of your chats.', icon: 'chat', plus: false, onclick: () => this.fromChat() },
      ],
      heading: 'Your lessons', items: sessions, sortKey: 'mona-learn-sort',
      sorts: [['recent', 'Last studied', byChanged('updated')], ['name', 'Name', byName('title')]], search: (s) => s.title + ' ' + s.goal,
      empty: { icon: 'agent-teacher', title: ov.error || 'No lesson yet.', text: 'Type a subject above, or press “Learn this” in any chat.' },
      card: (s) => ({
        title: s.title, icon: s.phase === 'practice' ? 'checklist' : 'agent-teacher', changed: s.updated,
        meta: (s.phase === 'practice' ? 'Practice' : s.total ? `${s.done} of ${s.total} mastered` : PHASE[s.phase] || '') + (s.answered ? ` · ${s.right}/${s.answered} answers right` : ''),
        thumb: (box) => progressThumb(box, s),
        open: () => { location.hash = '#/learn/' + s.id; },
        menu: (anchor) => menu(anchor, this.sessionMenu(s)),
      }),
      footer: m.available ? h('span', {}, 'Animations are rendered by Manim on the computer where Mona runs' + (m.latex ? '.' : ' (formulas in them as text: LaTeX is not installed).'))
        : h('span', {}, 'Curves with sliders always work. Animations need Manim: ', h('a', { href: '#/settings/general' }, 'Settings › General › Purrsuit'), '.'),
    });
    home.render(this.container);
    const archived = (ov.sessions || []).filter((s) => s.archived);
    if (archived.length) home.gridEl.after(h('p', { class: 'muted small-text home-hint' }, `${archived.length} archived lesson${archived.length > 1 ? 's' : ''} (find them with the chat search).`));
  }

  sessionMenu(s) {
    return [
      { label: 'Practise this', icon: 'checklist', onclick: () => this.practice(s.id) },
      { label: 'Open as a chat', icon: 'chat', onclick: () => { location.hash = '#/chat/' + s.id; } },
      s.from ? { label: 'Open the chat it came from', icon: 'arrow-left', onclick: () => { location.hash = '#/chat/' + s.from; } } : null,
      { label: 'Rename…', icon: 'rename', onclick: async () => { const t = await promptDialog('Rename the lesson', 'Name', s.title); if (t) { await api.patch('/api/v1/chats/' + s.id, { title: t }).catch((e) => toast(e.message, 'error')); this.refresh(); } } },
      '-',
      { label: 'Archive', icon: 'archive', onclick: async () => { await api.patch('/api/v1/chats/' + s.id, { archived: true }).catch((e) => toast(e.message, 'error')); this.refresh(); } },
      { label: 'Delete', icon: 'trash', danger: true, onclick: async () => {
        if (await confirmDialog('Delete this lesson?', `“${s.title}” and its conversation are deleted. The ideas it added to your knowledge stay.`, 'Delete', 'danger')) {
          await api.del('/api/v1/chats/' + s.id).catch((e) => toast(e.message, 'error')); this.refresh();
        } } },
    ].filter(Boolean);
  }

  refresh() { if (this.state.view === 'learn') this.mount(this.container, this.page); }

  async fromChat() {
    const chats = (this.state.chats || []).filter((c) => !c.archived && c.mode !== 'learn' && (c.messages || []).some((m) => m.role === 'assistant')).slice(0, 15);
    if (!chats.length) { toast('No chat with a reply yet: ask Mona something first.'); return; }
    let chosen = '';
    const rows = chats.map((c) => h('button', { type: 'button', class: 'browse-item', onclick: (e) => {
      chosen = c.id;
      rows.forEach((b) => b.classList.toggle('on', b === e.currentTarget));
    } }, icon(c.mode === 'brainstorm' ? 'brainstorm' : 'chat'), h('span', { class: 'grow' }, c.title || 'Chat'), h('span', { class: 'muted small-text' }, timeAgo(c.updated))));
    const pick = await dialog('Learn from a chat', h('div', { class: 'learn-pick' }, rows),
      [{ label: 'Cancel' }, { label: 'Start learning', kind: 'primary', icon: 'agent-teacher', value: () => chosen || false }]);
    if (!pick || pick === 'Cancel') return;
    try { const s = await api.post(B + '/start', { from: pick }); location.hash = '#/learn/' + s.id; }
    catch (e) { toast(e.message, 'error'); }
  }

  async practice(id) {
    try { const s = await api.post(B + '/start', { practice: id }); location.hash = '#/learn/' + s.id; }
    catch (e) { toast(e.message, 'error'); }
  }

  // ------------------------------------------------------------ one lesson
  async session(id) {
    this.sessionId = id;
    this.sideOpen = load('mona-learn-side') !== 'closed' && !phone();
    this.titleEl = h('h1', {}, '');
    this.subEl = h('div', { class: 'sub' });
    this.sideEl = h('aside', { class: 'learn-side', 'aria-label': 'Lesson map' });
    const host = h('div', { class: 'learn-chat' });
    this.mapBtn = button('Lesson map', { icon: 'nodes', iconOnly: true, kind: 'ghost', onclick: () => this.toggleSide() });
    this.splitEl = h('div', { class: 'learn-split' + (this.sideOpen ? ' with-side' : '') }, this.sideEl, host);
    put(this.container, h('div', { class: 'doc-page learn-page' },
      h('div', { class: 'topbar' }, this.hooks.menuButton(), button('All lessons', { icon: 'arrow-left', iconOnly: true, kind: 'ghost back-btn', onclick: () => this.goHome() }),
        h('div', { class: 'titles' }, this.titleEl, this.subEl),
        h('div', { class: 'row' }, this.mapBtn,
          button('Practise', { icon: 'checklist', kind: 'ghost small hide-phone', title: 'A practice session on what you established here', onclick: () => this.practice(id) }),
          button('Knowledge', { icon: 'book', iconOnly: true, kind: 'ghost', title: 'Your knowledge', onclick: () => { location.hash = '#/learn/knowledge'; } }),
          button('More', { icon: 'more', iconOnly: true, kind: 'ghost', onclick: (e) => menu(e.currentTarget, this.sessionMenu({ id, title: this.titleEl.textContent, from: this.from })) }))),
      this.splitEl));
    this.chatView = new ChatView(this.state, { menuButton: () => h('span'), openChat: (cid) => { location.hash = '#/chat/' + cid; },
      newChat: () => this.goHome(), refreshList: this.hooks.refreshList || (() => {}), noAutoFocus: phone() });
    await this.chatView.mount(host, id);
    if (this.sessionId !== id) return;
    const chat = this.chatView.chat;
    if (!chat) return;
    if (chat.mode !== 'learn') {                     // an ordinary chat opened here: offer to learn from it
      put(this.sideEl, h('div', { class: 'learn-side-body' }, h('p', {}, 'This is an ordinary chat.'),
        button('Learn this', { kind: 'primary', icon: 'agent-teacher', onclick: () => this.chatView.learnThis() })));
    }
    this.renderSide();
  }

  toggleSide() {
    this.sideOpen = !this.sideOpen;
    if (!phone()) store('mona-learn-side', this.sideOpen ? 'open' : 'closed');
    this.splitEl.classList.toggle('with-side', this.sideOpen);
    this.mapBtn.classList.toggle('active', this.sideOpen);
  }

  renderSide() {
    const chat = this.chatView && this.chatView.chat;
    if (!chat || chat.mode !== 'learn') return;
    const msgs = chat.messages || [];
    const p = progress(msgs);
    const learn = chat.learn || {};
    this.from = learn.from || '';
    this.titleEl.textContent = chat.title || 'Lesson';
    const practice = learn.phase === 'practice';
    const total = p.map ? p.map.nodes.length : 0;
    put(this.subEl, h('span', { class: 'muted' }, practice ? 'Practice' : total ? `${p.done.length} of ${total} mastered` : PHASE[p.phase]),
      p.answered ? h('span', { class: 'muted' }, ` · ${p.right}/${p.answered} answers right`) : null);
    this.mapBtn.classList.toggle('active', this.sideOpen);
    const pct = total ? Math.round(100 * p.done.length / total) : 0;
    put(this.sideEl, h('div', { class: 'learn-side-body' },
      h('div', { class: 'learn-side-head' }, h('strong', {}, practice ? 'Practice' : 'Lesson map'),
        phone() ? button('Close', { icon: 'close', iconOnly: true, kind: 'ghost small', onclick: () => this.toggleSide() }) : null),
      p.map && p.map.goal ? fx(p.map.goal, 'p', 'learn-goal fx') : null,
      total ? h('div', { class: 'learn-bar', role: 'progressbar', 'aria-valuenow': String(pct), 'aria-valuemin': '0', 'aria-valuemax': '100', 'aria-label': 'Mastered' }, h('div', { style: { width: pct + '%' } })) : null,
      practice ? h('p', { class: 'muted small-text' }, 'One problem at a time, a little harder after each success.') : mapView(p.map, p),
      p.phase === 'done' && !practice ? h('div', { class: 'learn-done' }, h('p', {}, 'You mastered the whole map.'),
        button('Practise it', { kind: 'primary', icon: 'checklist', onclick: () => this.practice(chat.id) })) : null,
      learn.from ? h('a', { class: 'small-text learn-from', href: '#/chat/' + learn.from }, icon('arrow-left'), ' The chat this came from') : null,
      learn.of ? h('a', { class: 'small-text learn-from', href: '#/learn/' + learn.of }, icon('arrow-left'), ' The lesson it practises') : null,
      h('div', { class: 'learn-legend-map small-text muted' }, h('span', { class: 'learn-node done' }, h('span', { class: 'learn-dot' }), 'mastered'),
        h('span', { class: 'learn-node current' }, h('span', { class: 'learn-dot' }), 'now'), h('span', { class: 'learn-node ready' }, h('span', { class: 'learn-dot' }), 'ready'))));
  }

  onEvent(e) {
    if (this.state.view !== 'learn') return;
    if (this.chatView) this.chatView.onEvent(e);                   // the lesson's chat lives inside this page
    if (this.sessionId && this.chatView && e.chat === this.sessionId && ['chat.message', 'chats.changed'].includes(e.type)) setTimeout(() => this.renderSide(), 0);
    if (e.type === 'learn.record' && this.page === 'knowledge') this.knowledge();
  }

  onKey(e) {
    if (this.sessionId && e.key === 'm' && (e.ctrlKey || e.metaKey) && e.shiftKey) { e.preventDefault(); this.toggleSide(); return true; }
    return false;
  }

  // ------------------------------------------------------------ knowledge
  async knowledge() {
    let g = { ideas: [], links: [] }, ov = { sessions: [] };
    try { [g, ov] = await Promise.all([api.get(B + '/record'), api.get(B)]); } catch (e) { toast(e.message, 'error'); }
    const titles = Object.fromEntries((ov.sessions || []).map((s) => [s.id, s.title]));
    const detail = h('div', { class: 'learn-detail', 'aria-live': 'polite' }, h('p', { class: 'muted small-text' }, g.ideas.length ? 'Choose an idea to see what it rests on and what it leads to.' : ''));
    const graph = h('div', { class: 'learn-graph' });
    const search = h('input', { type: 'search', placeholder: 'Search your knowledge', 'aria-label': 'Search your knowledge' });
    const list = h('div', { class: 'learn-ideas' });
    const select = (id) => {
      const d = g.ideas.find((x) => x.id === id);
      graph.querySelectorAll('.kn').forEach((n) => n.classList.toggle('on', n.dataset.id === id));
      if (!d) return;
      const from = g.links.filter((l) => l.to === id), to = g.links.filter((l) => l.from.includes(id));
      const name = (x) => (g.ideas.find((i) => i.id === x) || {}).text || x;
      put(detail, fx(d.text, 'p', 'learn-detail-text fx'),
        h('p', { class: 'muted small-text' }, 'From ', d.session ? h('a', { href: '#/learn/' + d.session }, titles[d.session] || d.title || 'a lesson') : 'a lesson', ' · ', timeAgo(d.ts)),
        from.length ? h('div', {}, h('strong', { class: 'small-text' }, 'Rests on'), h('ul', {}, from.map((l) => h('li', {}, l.from.map((x) => fx(name(x))).reduce((a, b) => [a, ' + ', b]), l.why ? h('span', { class: 'muted' }, ' — ' + l.why) : null)))) : null,
        to.length ? h('div', {}, h('strong', { class: 'small-text' }, 'Leads to'), h('ul', {}, to.map((l) => h('li', {}, fx(name(l.to)))))) : null,
        h('div', { class: 'row' },
          button('Correct…', { icon: 'edit', kind: 'small', onclick: async () => { const t = await promptDialog('Correct this idea', 'Sentence', d.text); if (t && t !== d.text) { await api.patch(`${B}/record/${d.id}`, { text: t }).catch((e) => toast(e.message, 'error')); this.knowledge(); } } }),
          button('Forget', { icon: 'trash', kind: 'small', onclick: async () => { if (await confirmDialog('Forget this idea?', 'Later lessons will not build on it any more.', 'Forget', 'danger')) { await api.del(`${B}/record/${d.id}`).catch((e) => toast(e.message, 'error')); this.knowledge(); } } })));
    };
    const fill = () => {
      const q = search.value.toLowerCase();
      const groups = {};
      for (const d of g.ideas) if (!q || d.text.toLowerCase().includes(q)) (groups[d.session] ||= []).push(d);
      put(list, Object.keys(groups).length ? Object.entries(groups).map(([sid, items]) => h('section', {},
        h('h3', {}, h('a', { href: '#/learn/' + sid }, titles[sid] || items[0].title || 'Lesson')),
        h('ul', {}, items.map((d) => h('li', {}, h('button', { type: 'button', class: 'learn-idea', onclick: () => select(d.id) }, fx(d.text)))))))
        : h('p', { class: 'muted' }, g.ideas.length ? 'Nothing matches.' : 'Nothing yet: what you establish in a lesson appears here.'));
    };
    search.addEventListener('input', fill);
    put(this.container, h('div', { class: 'doc-page learn-page' },
      h('div', { class: 'topbar' }, this.hooks.menuButton(), button('All lessons', { icon: 'arrow-left', iconOnly: true, kind: 'ghost back-btn', onclick: () => this.goHome() }),
        h('div', { class: 'titles' }, h('h1', {}, 'Your knowledge'), h('div', { class: 'sub' }, h('span', { class: 'muted' }, `${g.ideas.length} idea${g.ideas.length === 1 ? '' : 's'} · ${g.links.length} link${g.links.length === 1 ? "" : "s"}`)))),
      h('div', { class: 'learn-know' }, h('div', { class: 'learn-know-main' }, graph, detail), h('div', { class: 'learn-know-list' }, search, list))));
    fill();
    drawGraph(graph, g, select);
  }
}

// ---------------------------------------------------------------- pictures
function progressThumb(box, s) {
  const n = Math.max(1, Math.min(24, s.total || 0));
  const dots = [];
  for (let i = 0; i < (s.total ? n : 0); i += 1) dots.push(h('span', { class: 'learn-tdot' + (i < s.done ? ' done' : '') }));
  put(box, h('div', { class: 'learn-thumb' }, s.total ? h('div', { class: 'learn-tdots' }, dots) : icon(s.phase === 'practice' ? 'checklist' : 'agent-teacher'),
    h('span', { class: 'small-text muted' }, s.phase === 'practice' ? 'Practice' : s.total ? `${Math.round(100 * s.done / s.total)} %` : PHASE[s.phase] || '')));
}

// a small force layout: ideas are dots, a reasoning step joins its premises to its conclusion
function drawGraph(box, g, select) {
  const ideas = g.ideas.slice(-300);
  if (!ideas.length) { put(box, h('div', { class: 'learn-graph-empty muted' }, icon('nodes'), h('span', {}, 'Your ideas will appear here, joined by your reasoning.'))); return; }
  const W = 640, H = 420;
  const idx = Object.fromEntries(ideas.map((d, i) => [d.id, i]));
  const sessions = [...new Set(ideas.map((d) => d.session))];
  const nodes = ideas.map((d, i) => { const a = (sessions.indexOf(d.session) / Math.max(1, sessions.length)) * 2 * Math.PI + i * 0.01;
    return { d, x: W / 2 + Math.cos(a) * 150 + (i % 7) * 3, y: H / 2 + Math.sin(a) * 110 + (i % 5) * 3, vx: 0, vy: 0 }; });
  const edges = [];
  for (const l of g.links) for (const f of l.from) if (idx[f] !== undefined && idx[l.to] !== undefined) edges.push([idx[f], idx[l.to]]);
  for (let it = 0; it < 260; it += 1) {
    const k = 1 - it / 260;
    for (let i = 0; i < nodes.length; i += 1) for (let j = i + 1; j < nodes.length; j += 1) {
      const a = nodes[i], b = nodes[j];
      let dx = a.x - b.x, dy = a.y - b.y; const d2 = Math.max(30, dx * dx + dy * dy);
      const f = 900 / d2; dx *= f; dy *= f; a.vx += dx; a.vy += dy; b.vx -= dx; b.vy -= dy;
    }
    for (const [i, j] of edges) { const a = nodes[i], b = nodes[j]; const dx = b.x - a.x, dy = b.y - a.y; a.vx += dx * 0.02; a.vy += dy * 0.02; b.vx -= dx * 0.02; b.vy -= dy * 0.02; }
    for (const n of nodes) {
      n.vx += (W / 2 - n.x) * 0.004; n.vy += (H / 2 - n.y) * 0.004;
      n.x += Math.max(-12, Math.min(12, n.vx)) * k; n.y += Math.max(-12, Math.min(12, n.vy)) * k; n.vx *= 0.5; n.vy *= 0.5;
      n.x = Math.max(14, Math.min(W - 14, n.x)); n.y = Math.max(14, Math.min(H - 14, n.y));
    }
  }
  const NS = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', `Your knowledge: ${ideas.length} ideas`);
  const el = (tag, attrs) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };
  const defs = el('defs', {});
  const marker = el('marker', { id: 'kn-arrow', viewBox: '0 0 10 10', refX: '16', refY: '5', markerWidth: '6', markerHeight: '6', orient: 'auto-start-reverse' });
  marker.append(el('path', { d: 'M0 0L10 5L0 10z', class: 'kn-head' }));
  defs.append(marker);
  svg.append(defs);
  for (const [i, j] of edges) svg.append(el('line', { x1: nodes[i].x, y1: nodes[i].y, x2: nodes[j].x, y2: nodes[j].y, class: 'kn-edge', 'marker-end': 'url(#kn-arrow)' }));
  const tip = h('div', { class: 'learn-graph-tip', hidden: true });
  nodes.forEach((n, i) => {
    const deg = edges.filter(([a, b]) => a === i || b === i).length;
    const c = el('circle', { cx: n.x, cy: n.y, r: String(5 + Math.min(5, deg)), class: 'kn', 'data-id': n.d.id, tabindex: '0', role: 'button', 'aria-label': n.d.text });
    c.addEventListener('click', () => select(n.d.id));
    c.addEventListener('keydown', (e) => { if (e.key === 'Enter') select(n.d.id); });
    c.addEventListener('pointerenter', () => { tip.textContent = n.d.text; tip.hidden = false; tip.style.left = (n.x / W * 100) + '%'; tip.style.top = (n.y / H * 100) + '%'; });
    c.addEventListener('pointerleave', () => { tip.hidden = true; });
    svg.append(c);
    if (nodes.length <= 30) {                        // few ideas: each one says what it is
      const right = n.x > W * 0.62;
      const t = el('text', { x: right ? n.x - 10 : n.x + 10, y: n.y + 4, class: 'kn-label', 'text-anchor': right ? 'end' : 'start' });
      t.textContent = n.d.text.length > 34 ? n.d.text.slice(0, 32) + '…' : n.d.text;
      svg.append(t);
    }
  });
  put(box, svg, tip);
}
