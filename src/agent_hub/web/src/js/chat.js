// The chat view: messages, live streaming, every card the engine can show (approval, model choice, budget,
// calendar / to-do changes, the outbox mail card, skills, worktree review, interrupted runs) and the composer.
import { linkedApps } from './linked.js';
import { api } from './api.js';
import { h, icon, button, clear, toast, menu, markdown, dialog, confirmDialog, promptDialog, put, statusMark, popover } from './ui.js';
import { ModelPicker, EffortPicker, AgentsPicker, mentionMenu, setCommands, commandList, setAgentMentions } from './picker.js';
import { bridge, call } from './bridge.js';
import { Recorder } from './voice.js';
import { providerColor, providerIcon } from './usage.js';
import { fileCard, upload, openFile, openUrl, looksLikePath, kindOf } from './files.js';
import { producedFiles, renderPreview, download, kindIcon, chatSource } from './preview.js';
import { Desk, MODEL_FILES } from './desk.js';
import { LiveSteps, stepsOf } from './steps.js';
import { drawOnPicture, newPicture } from './imageedit.js';
import { renderLearn, hasBlocks, streamingText } from './learnblocks.js';

export class ChatView {
  constructor(state, hooks) {
    this.state = state;
    this.hooks = hooks;
    this.chat = null;
    this.attachments = [];
    this.pendingSkills = {};
    this.reviews = {};
    this.moves = {};
    this.recorder = null;
  }

  // ------------------------------------------------------------ mounting
  async mount(container, chatId) {
    if (this.freePreview) { this.freePreview(); this.freePreview = null; }
    this.away();
    this.container = container;
    this.chatId = chatId;
    this.chat = null;
    this.shownMessages = null;
    this.titleEl = h('h1', {}, '');
    this.subEl = h('div', { class: 'sub' });
    this.actionsEl = h('div', { class: 'row' });
    this.messagesEl = h('div', { class: 'messages', 'aria-live': 'polite' });
    this.liveEl = h('div');
    this.cardsEl = h('div');
    this.watchScroll();
    this.composer = this.buildComposer();
    const top = h('div', { class: 'topbar' }, this.hooks.menuButton(), h('div', { class: 'titles' }, this.titleEl, this.subEl),
      this.actionsEl);
    // 0.13: a file an agent made opens beside the chat to be read there
    this.previewEl = h('aside', { class: 'preview-pane', hidden: true, 'aria-label': 'File preview' });
    this.chatEl = h('div', { class: 'chat' }, top, this.messagesEl, this.composer);
    // 0.26: the desk: models, live apps, boards and printers on the right, terminals below the messages
    this.deskSide = h('aside', { class: 'desk-side', hidden: true, 'aria-label': 'Beside the chat' });
    this.deskBelow = h('aside', { class: 'desk-below', hidden: true, 'aria-label': 'Terminals' });
    container.append(h('div', { class: 'chat-split' }, h('div', { class: 'chat-column' }, this.chatEl, this.deskBelow), this.deskSide, this.previewEl));
    if (this.hooks.desk) this.desk = new Desk(this.state, this, this.deskSide, this.deskBelow, { changed: () => this.renderHeader() });
    // 0.30: an open chat's draft comes back once the chat is loaded (below), so a text already sent is never shown again;
    // until then the box is empty — whatever the browser put back in it
    if (chatId) { if (!this.typed) { this.input.value = ''; this.autosize(); } } else { this.ownDraft(); this.restoreDraft(); }
    if (!chatId) { this.renderEmpty(); this.syncComposer(); return; }
    let chat;
    let seen;
    try {
      [chat, seen] = await steadyChat(this.state, chatId);
    } catch (err) {
      if (this.chatId === chatId) { this.renderEmpty(err.message); this.ownDraft(); this.restoreDraft(); }
      return;
    }
    if (this.chatId !== chatId || this.container !== container) return;      // another chat was opened meanwhile
    this.chat = chat;
    keepRun(this.state, chatId, this.chat.run, seen);
    if (this.desk) this.desk.set(chat.desk);
    this.dropSentDraft();                  // 0.30: the draft is the message sent last: it was sent
    this.ownDraft();
    this.restoreDraft();                   // a draft saved while this chat was loading
    this.renderAll();
    if (!this.hooks.noAutoFocus) this.input.focus();     // 0.13: on the Code page the editor keeps the focus
    if (this.state.pendingAsk && this.state.pendingAsk.chat === chatId) {     // asked by the host application
      const { text, send } = this.state.pendingAsk;
      this.state.pendingAsk = null;
      this.prefill(text, send);
    }
    // 0.9: files waiting in the composer (a Purrview article to discuss: its stored text, no new download)
    const waiting = this.state.pendingAttach && this.state.pendingAttach.chat === chatId ? this.state.pendingAttach.files
      : (!(chat.messages || []).some((m) => m.role === 'user') ? chat.context_files || [] : []);
    if (this.state.pendingAttach && this.state.pendingAttach.chat === chatId) this.state.pendingAttach = null;
    for (const f of waiting || []) {
      if (f && f.id && !this.attachments.some((a) => a.id === f.id)) this.attachments.push({ ...f, status: 'ready' });
    }
    if ((waiting || []).length) this.renderAttachments();
  }

  // 0.26: another page or another chat opens: nothing beside this one keeps running
  away() {
    if (this.input && this.input.isConnected) this.saveDraft();          // 0.27: what was typed, whatever typed it
    if (this.desk) { this.desk.destroy(); this.desk = null; } if (this.live) { this.live.stop(); this.live = null; }
  }

  // a chat to work in: this one, or a new one when none is open yet
  // 0.27.1: a project's page starts its chats with the very same message box as a chat (model, effort, agents, "+",
  // brainstorming, Chat · Code, voice); once sent, the new chat opens
  mountStarter(container, project) {
    this.away();
    this.container = container;
    this.chatId = '';
    this.chat = null;
    this.draft = null;
    this.shownMessages = null;
    this.attachments = [];
    this.starter = project || '';
    this.composer = this.buildComposer();
    this.composer.classList.add('project-composer');
    container.append(this.composer);
    this.restoreDraft();
    this.syncComposer();
    return this.composer;
  }

  async ensureChat() {
    if (this.chatId) return this.chatId;
    const chat = await api.post('/api/v1/chats', { ...this.choices(), ...(this.starter !== undefined ? { project: this.starter } : {}) });
    this.draft = null;
    this.state.chats.unshift(chat);
    if (this.starter !== undefined) {                     // started from a project's page: the chat opens after Send
      this.chatId = chat.id;
      this.chat = await api.get(`/api/v1/chats/${chat.id}`);
      if (this.hooks.refreshList) this.hooks.refreshList();
      return chat.id;
    }
    this.chatId = this.state.chatId = chat.id;
    history.replaceState(null, '', '#/chat/' + chat.id);
    this.chat = await api.get(`/api/v1/chats/${chat.id}`);
    this.renderAll();
    this.hooks.refreshList();
    return chat.id;
  }

  // asked from something beside the chat
  askFrom(text, send = false, files = []) { if (files.length) this.addFiles(files); this.prefill(text, send); if (!send) this.input.setSelectionRange(text.length, text.length); }

  refresh() { if (this.chatId) this.reload(); }

  async reload() {
    if (!this.chatId) return;
    const chatId = this.chatId;
    let chat, seen;
    try { [chat, seen] = await steadyChat(this.state, chatId); } catch { return; }
    if (this.chatId !== chatId) return;
    if (this.chat && this.chat.id === chat.id && runEvents(this.state, chatId) !== seen) {
      // events kept arriving while this copy was fetched: a message they delivered meanwhile is newer than the
      // copy and stays (0.19: a reply could vanish from the page until the next reload)
      const last = Math.max(0, ...(chat.messages || []).map((m) => m.ts || 0));
      for (const m of this.chat.messages || []) {
        if ((m.ts || 0) > last && !(chat.messages || []).some((x) => sameMessage(x, m))) (chat.messages ||= []).push(m);
      }
    }
    this.chat = chat;
    keepRun(this.state, chatId, chat.run, seen);
    if (this.desk && !this.desk.data.tabs.length && ((chat.desk || {}).tabs || []).length) this.desk.set(chat.desk);
    this.renderAll();
  }

  get run() { return this.state.runs[this.chatId] || { state: 'idle', approvals: [], tool_approvals: [], cards: [] }; }

  renderEmpty(error = '') {
    this.shownMessages = null;
    this.titleEl.textContent = 'Mona';
    put(this.messagesEl, h('div', { class: 'empty' }, h('img', { class: 'mona-mascot', src: 'img/mona-mascot.svg', alt: '', width: 72, height: 72 }),
      h('h2', {}, error ? 'Chat not found' : 'What are we working on?'),
      h('p', {}, error || 'Start a chat, or a brainstorming that plans without executing anything.'),
      h('div', { class: 'row', style: { justifyContent: 'center' } },
        button('New chat', { kind: 'primary', icon: 'chat-new', onclick: () => this.hooks.newChat() }),
        button('Brainstorming', { icon: 'brainstorm', onclick: () => this.hooks.newChat('', 'brainstorm') }))));
  }

  renderAll() {
    this.renderHeader();
    this.renderMessages();
    this.renderLive();
    this.syncComposer();
  }

  renderHeader() {
    const c = this.chat;
    if (!c) return;
    const run = this.run;
    this.titleEl.textContent = c.title || 'New chat';
    this.titleEl.title = 'Double-click to rename';
    this.titleEl.ondblclick = async () => {
      const t = await promptDialog('Rename chat', 'Title', c.title || '');
      if (t !== null) await api.patch(`/api/v1/chats/${c.id}`, { title: t });
    };
    const project = this.state.projects.find((p) => p.id === c.project);
    const wt = c.worktree || {};
    put(this.subEl, 
      statusMark(run.state), h('span', {}, stateLabel(run.state)),
      run.model ? h('span', { class: 'model-line', title: run.model }, '· ' + run.model) : null,
      project ? h('a', { class: 'pill', href: '#/project/' + project.id, title: 'Project files: instructions, playbooks, templates' }, icon('folder'), project.name) : null,
      c.mode === 'brainstorm' ? h('span', { class: 'pill' }, icon('brainstorm'), 'Brainstorming') : null,
      c.mode === 'learn' ? h('a', { class: 'pill', href: '#/learn/' + c.id, title: 'Open this lesson in Purrsuit' }, icon('agent-teacher'), 'Purrsuit') : null,
      wt.branch && wt.path ? h('span', { class: 'pill', title: wt.path }, icon('branch'), `${repoName(wt.repo)} · ${wt.branch}`) : null);
    const conf = this.state.settings || {};
    this.syncFull();                     // 0.12.1: full access (0.32.2: the paw, always in the bar) sits in the message box
    put(this.actionsEl,
      wt.branch && wt.path ? button('Review changes', { icon: 'merge', kind: 'small', onclick: () => this.review() }) : null,
      c.mode !== 'learn' && (c.messages || []).some((m) => m.role === 'assistant') ? button('Learn this', { icon: 'agent-teacher', kind: 'ghost small learn-this', title: 'Learn the subject of this chat step by step in Purrsuit', onclick: () => this.learnThis() }) : null,
      this.desk ? button('Terminal', { icon: 'prompt', iconOnly: true, kind: 'ghost' + (this.desk.data.open && this.desk.data.tabs.some((t) => t.kind === 'terminal') ? ' active' : ''), title: 'Terminal', onclick: () => this.toggleTerminal() }) : null,
      this.desk ? button('Beside the chat', { icon: 'desk-panel', iconOnly: true, kind: 'ghost desk-toggle' + (this.desk.data.open ? ' active' : ''), title: '3D models, boards, live apps, printers',
        onclick: (e) => { if (this.desk.data.tabs.length) this.desk.toggle(); else this.desk.addMenu(e.currentTarget); } }) : null,
      button('More', { icon: 'more', iconOnly: true, kind: 'ghost', onclick: (e) => this.chatMenu(e.currentTarget) }));
  }

  toggleTerminal() {
    const d = this.desk, t = d.data.tabs.find((x) => x.kind === 'terminal');
    if (!t) d.terminal();
    else if (d.data.open && (d.place(t) === 'below' || d.data.active === t.id)) d.toggle(false);
    else { d.front(t); d.render(); d.save(); this.renderHeader(); }
  }

  chatMenu(anchor) {
    const c = this.chat;
    const b = bridge();
    menu(anchor, [
      { label: 'Copy conversation', icon: 'copy', onclick: () => this.copyConversation() },
      { label: 'Export as Markdown', icon: 'export', onclick: () => this.exportMarkdown() },
      { label: 'Regenerate last reply', icon: 'regenerate', onclick: () => api.post(`/api/v1/chats/${c.id}/regenerate`) },
      { label: 'Edit last message', icon: 'edit', hint: 'Up', onclick: () => this.editLast() },
      c.mode === 'brainstorm' ? { label: 'Generate final prompt', icon: 'prompt', onclick: () => api.post(`/api/v1/chats/${c.id}/final-prompt`) } : null,
      c.mode !== 'learn' ? { label: 'Learn this in Purrsuit', icon: 'agent-teacher', onclick: () => this.learnThis() } : { label: 'Open in Purrsuit', icon: 'agent-teacher', onclick: () => { location.hash = '#/learn/' + c.id; } },
      c.mode === 'learn' ? null : { label: c.mode === 'brainstorm' ? 'Switch to normal mode' : 'Switch to brainstorming', icon: 'brainstorm',
        onclick: () => api.patch(`/api/v1/chats/${c.id}`, { mode: c.mode === 'brainstorm' ? '' : 'brainstorm' }).then(() => this.reload()) },
      b ? '-' : null,
      b ? { label: 'Detach / dock the panel', icon: 'float', onclick: () => call('toggleDock') } : null,
      '-',
      { label: 'Keyboard shortcuts and help', icon: 'help', hint: 'F1', onclick: () => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'F1' })) },
      '-',
      { label: c.pinned ? 'Unpin' : 'Pin', icon: 'pin', onclick: () => api.patch(`/api/v1/chats/${c.id}`, { pinned: !c.pinned }) },
      { label: 'Archive', icon: 'archive', onclick: () => api.patch(`/api/v1/chats/${c.id}`, { archived: true }) },
    ]);
  }

  // ------------------------------------------------------------ messages
  renderMessages() {
    const msgs = this.chat.messages || [];
    // 0.27: only the new messages are added, so the page never jumps back to the top while a reply ends
    const shown = this.shownMessages;
    if (shown && shown.chat === this.chat.id && shown.list.length && shown.list.length <= msgs.length &&
        shown.list.every((m, i) => sameMessage(m, msgs[i])) && this.liveEl.parentElement === this.messagesEl) {
      for (const m of msgs.slice(shown.list.length)) {
        const el = this.messageEl(m);
        this.messagesEl.insertBefore(el, this.liveEl);
        this.observeHeight(el);
      }
      this.shownMessages = { chat: this.chat.id, list: msgs.slice() };
      this.scrollDown();
      return;
    }
    const keep = this.stick === false && shown && shown.chat === this.chat.id ? this.messagesEl.scrollTop : null;
    this.rendering = true;
    const box = clear(this.messagesEl);
    this.shownMessages = { chat: this.chat.id, list: msgs.slice() };
    if (!msgs.length) {
      box.append(h('div', { class: 'empty' }, h('h2', {}, this.chat.mode === 'brainstorm' ? 'Brainstorming' : 'New chat'),
        h('p', {}, this.chat.mode === 'brainstorm' ? 'Plan the work together; nothing is executed until you start it.'
          : 'Ask anything. Agents ask before acting outside the allowed folders, and always before sending anything away.'),
        h('div', { class: 'suggest' }, ['Plan my day from the calendar and to-do', 'Summarise my unread e-mail',
          'Review the changes in this project', 'Find two free hours this week for writing', ...(this.desk ? ['Make a 3D model of a phone stand', 'Build a small timer app'] : [])].map((t) =>
          h('button', { type: 'button', onclick: () => { this.input.value = t; this.input.focus(); this.autosize(); } }, t))),
        this.desk ? h('div', { class: 'desk-quick' }, button('Board', { icon: 'board', kind: 'ghost', onclick: () => this.desk.pickBoard() }), button('Terminal', { icon: 'prompt', kind: 'ghost', onclick: () => this.desk.terminal() }), button('3D file', { icon: 'cube', kind: 'ghost', onclick: () => this.desk.addModelFile() }), button('Printers', { icon: 'printer3d', kind: 'ghost', onclick: () => this.desk.open('printers', '', '3D printers') })) : null));
    }
    for (const m of msgs) { const el = this.messageEl(m); box.append(el); this.observeHeight(el); }
    box.append(this.liveEl, this.cardsEl);
    this.rendering = false;
    if (keep !== null) box.scrollTop = keep;
    else this.scrollDown(true);
  }

  messageEl(m) {
    if (m.role === 'user') {
      if (['tool_result', 'host_result'].includes(m.kind)) return h('div', { class: 'msg note' }, h('div', { class: 'body' }, 'Results sent back to the assistant.'));
      if (m.kind === 'learn_fix') return h('div', { class: 'msg note' }, h('div', { class: 'body' }, icon('refresh'), ' The animation could not be rendered: Mona is correcting it.'));
      if (m.kind === 'watch') {
        const subject = (String(m.content).match(/\nSubject: (.*)/) || [])[1] || '';
        const from = (String(m.content).match(/\nFrom: (.*)/) || [])[1] || '';
        return h('div', { class: 'msg note' }, h('div', { class: 'body' }, icon('inbox'),
          ` The e-mail you were waiting for arrived${from ? ' from ' + from : ''}${subject ? ': “' + subject + '”' : ''}. The assistant continues.`));
      }
      const shown = m.display !== undefined ? m.display : m.content;
      const files = (m.files || []).map((f) => fileCard(f, { compact: true, onOpen: f.id ? () => openFile(f) : null }));
      return h('div', { class: 'msg user' }, files.length ? h('div', { class: 'msg-files' }, files) : null,
        shown ? h('div', { class: 'bubble' }, shown) : null,
        m.kind === 'resume' ? h('div', { class: 'meta' }, 'sent again after the interruption') : null);
    }
    if (m.role === 'assistant' && m.kind === 'compact_summary') {          // 0.27: the chat was compacted here
      return h('div', { class: 'msg note compacted' }, h('details', {}, h('summary', {}, icon('layers'),
        h('span', {}, 'Conversation compacted — Mona continues from this summary with a fresh context'),
        h('span', { class: 'muted small-text' }, m.ts ? ' · ' + new Date(m.ts * 1000).toLocaleString() : '')),
      h('div', { class: 'body', html: markdown(m.content) })));
    }
    if (m.role === 'user' && m.kind === 'compact_request') {
      return h('div', { class: 'msg note compacted' }, h('div', { class: 'body' }, icon('layers'), ' ', m.display || '/compact'));
    }
    if (m.role === 'assistant') {
      // 0.28: a Purrsuit reply holds widgets (quizzes, curves with sliders, animations, the lesson map)
      const body = hasBlocks(m.content) ? renderLearn(m, this.learnCtx(m)) : h('div', { class: 'body', html: markdown(requestNotes(m.content)) });
      body.addEventListener('click', (e) => {
        const b = e.target.closest('.copy-code');
        if (b) { navigator.clipboard.writeText(b.closest('pre').querySelector('code').textContent); toast('Copied'); }
      });
      const u = m.usage || {};
      const tokens = (u.input_tokens || 0) + (u.output_tokens || 0);
      const meta = h('div', { class: 'meta' },
        m.group ? providerIcon(m.group, (m.backend || '').split(':')[1] || '', m.local) : null,
        m.model ? h('span', { class: 'answered-by', title: 'Answered by ' + m.model + (m.actual_model ? ' · ' + m.actual_model : '') },
          m.model + (m.actual_model && !String(m.model).includes(m.actual_model) ? ' · ' + m.actual_model : ''))
          : m.actual_model ? h('span', {}, m.actual_model) : null,
        tokens ? h('span', {}, `${tokens.toLocaleString()} tokens${u.source ? '' : ' (estimated)'}`) : null,
        // 0.11: a subscription (Claude Code, Codex) costs nothing extra: no price. Claude Code reports what the
        // turn would cost on the API; that stays in the tooltip only. A price is shown for API keys, which bill.
        subscription(m) ? h('span', { class: 'plan', title: u.cost_usd ? `Included in your subscription (on the API it would cost $${Number(u.cost_usd).toFixed(4)})` : 'Included in your subscription' }, 'included in your plan')
          : u.cost_usd ? h('span', { title: 'Billed to your API key' }, `$${Number(u.cost_usd).toFixed(4)}`) : null,
        (m.route || []).length ? h('span', { class: 'route', title: m.route.join(' · ') }, m.route[m.route.length - 1]) : null,
        m.duration_s ? h('span', {}, `${m.duration_s} s`) : null,
        h('span', { class: 'msg-actions' },
          button('Copy', { icon: 'copy', iconOnly: true, kind: 'ghost small', onclick: () => { navigator.clipboard.writeText(m.content); toast('Copied'); } }),
          this.chat && this.chat.mode !== 'learn' ? button('Learn this', { icon: 'agent-teacher', iconOnly: true, kind: 'ghost small', title: 'Learn this in Purrsuit, from this reply', onclick: () => this.learnThis((this.chat.messages || []).indexOf(m)) }) : null));
      const extra = m.kind === 'final_prompt' ? h('div', { class: 'card-actions', style: { marginTop: '6px' } },
        button('Start execution…', { kind: 'primary', icon: 'run', onclick: () => this.startExecution(m.content) })) : null;
      // 0.13: the files the agent made or changed in this turn: cards, the first ones readable right here
      // 0.27: as cards only — a card opens the file in the panel on the right, where several files are tabs
      const made = (m.files || []).length ? producedFiles(this.chatId, m.files, {
        inline: 0, onOpen: (f, src) => this.openPreview(f, src) }) : null;
      return h('div', { class: 'msg assistant' }, stepsOf(m), body, made, meta, extra);        // 0.26: what was done, folded, above the reply
    }
    return h('div', { class: 'msg note' }, h('div', { class: 'body' }, m.content));
  }

  // 0.13: a file listed under a reply, read beside the chat (or in the editor, on the Code page)
  // 0.27: the panel on the right keeps every file you opened as a tab, like Claude: switch between them, close one
  // or all. The files a reply makes open there by themselves.
  async openPreview(f, src, front = true) {
    if (this.hooks.openFile) { this.hooks.openFile(f); return; }
    this.previews ||= [];
    const key = f.path || f.rel || f.name;
    let tab = this.previews.find((t) => t.key === key);
    if (!tab) { tab = { key, f, src }; this.previews.push(tab); if (this.previews.length > 12) this.previews.shift(); }
    else { tab.f = f; tab.src = src; }
    if (front || !this.activePreview) this.activePreview = key;
    await this.renderPreviewPane();
  }

  async renderPreviewPane() {
    if (this.freePreview) { this.freePreview(); this.freePreview = null; }
    const tabs = this.previews || [];
    if (!tabs.length) { this.closePreview(); return; }
    const cur = tabs.find((t) => t.key === this.activePreview) || tabs[tabs.length - 1];
    this.activePreview = cur.key;
    const body = h('div', { class: 'preview-body' });
    const tabEls = tabs.map((t) => h('div', { class: 'preview-tab' + (t === cur ? ' on' : ''), role: 'tab', 'aria-selected': String(t === cur), title: t.f.path || t.f.name },
      h('button', { type: 'button', class: 'preview-tab-name', onclick: () => { this.activePreview = t.key; this.renderPreviewPane(); } }, icon(kindIcon(t.f.name)), h('span', {}, t.f.name)),
      h('button', { type: 'button', class: 'preview-tab-close', 'aria-label': 'Close ' + t.f.name, title: 'Close', onclick: () => this.closeTab(t.key) }, icon('close'))));
    put(this.previewEl,
      h('div', { class: 'preview-bar' }, h('div', { class: 'preview-tabs', role: 'tablist', 'aria-label': 'Open files' }, tabEls),
        /\.(png|jpe?g|webp|gif|bmp)$/i.test(cur.f.name || '') ? button('Draw on it (and attach it)', { icon: 'marker', iconOnly: true, kind: 'ghost', onclick: () => this.drawOnFile(cur.f, cur.src) }) : null,
        button('Download ' + cur.f.name, { icon: 'download', iconOnly: true, kind: 'ghost', onclick: () => download(cur.src) }),
        button('Close the preview', { icon: 'close', iconOnly: true, kind: 'ghost', onclick: () => this.closePreview() })),
      body);
    this.previewEl.hidden = false;
    this.chatEl.parentElement.classList.add('with-preview');
    const on = this.previewEl.querySelector('.preview-tab.on');
    if (on && on.scrollIntoView) on.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    this.freePreview = await renderPreview(body, cur.src);
  }

  closeTab(key) {
    this.previews = (this.previews || []).filter((t) => t.key !== key);
    if (this.activePreview === key) this.activePreview = (this.previews[this.previews.length - 1] || {}).key;
    this.renderPreviewPane();
  }

  closePreview() {
    if (this.freePreview) this.freePreview();
    this.freePreview = null;
    this.previews = [];
    this.activePreview = null;
    this.previewEl.hidden = true;
    clear(this.previewEl);
    this.chatEl.parentElement.classList.remove('with-preview');
  }

  // the files of a reply that just arrived open in the panel (the first one in front)
  openMade(files) {
    if (this.hooks.openFile || !(files || []).length || window.matchMedia('(max-width: 760px)').matches) return;
    files.slice(0, 6).reverse().forEach((f, i, all) => this.openPreview(f, chatSource(this.chatId, f), i === all.length - 1));
  }

  // 0.27: the chat follows the newest text while you are at the bottom (also when pictures, previews or formulas grow
  // after they were drawn), and stays where you are once you scroll up to read. Opening a chat starts at its end.
  watchScroll() {
    const box = this.messagesEl;
    this.stick = true;
    const nearEnd = () => box.scrollHeight - box.scrollTop - box.clientHeight < 80;
    box.addEventListener('scroll', () => { if (!this.rendering && !this.autoScrolling) this.stick = nearEnd(); }, { passive: true });
    // a wheel or a finger that moves up means: I am reading, do not pull me down
    box.addEventListener('wheel', (e) => { if (e.deltaY < 0) this.stick = false; }, { passive: true });
    box.addEventListener('touchmove', () => { requestAnimationFrame(() => { this.stick = nearEnd(); }); }, { passive: true });
    if (window.ResizeObserver) {
      this.heights = new ResizeObserver(() => { if (this.stick) this.toEnd(); });
      this.heights.observe(box);
      this.heights.observe(this.liveEl);
      this.heights.observe(this.cardsEl);
    }
  }

  observeHeight(el) { if (this.heights && el) this.heights.observe(el); }

  toEnd() {
    const box = this.messagesEl;
    this.autoScrolling = true;
    box.scrollTop = box.scrollHeight;
    requestAnimationFrame(() => { box.scrollTop = box.scrollHeight; this.autoScrolling = false; });
  }

  scrollDown(force = false) {
    if (force) this.stick = true;
    if (this.stick) this.toEnd();
  }

  // ------------------------------------------------------------ live part and cards
  // 0.28: what the widgets of a Purrsuit reply need: the transcript, sending an answer, filling the message box
  learnCtx(m) {
    const msgs = (this.chat && this.chat.messages) || [];
    const index = msgs.indexOf(m);
    let last = -1;
    for (let i = msgs.length - 1; i >= 0; i -= 1) if (msgs[i].role === 'assistant') { last = i; break; }
    return { chatId: this.chatId, messages: msgs, index, last: index === last,
      send: (text, learn) => api.post(`/api/v1/chats/${this.chatId}/send`, { text, learn, ...this.choices() }),
      prefill: (text) => { if (this.input) this.prefill(text, false); } };
  }

  // 0.28: Learn this — Purrsuit opens on the subject of this chat (up to a reply), with its context
  async learnThis(upto) {
    if (!this.chatId) return;
    try {
      const s = await api.post('/api/v1/learn/start', { from: this.chatId, ...(Number.isInteger(upto) && upto >= 0 ? { upto } : {}), ...this.choices() });
      if (!this.state.chats.some((c) => c.id === s.id)) this.state.chats.unshift(s);
      location.hash = '#/learn/' + s.id;
    } catch (e) { toast(e.message, 'error'); }
  }

  renderLive() {
    const run = this.run;
    clear(this.liveEl);
    if (this.live && !['running', 'approval'].includes(run.state)) { this.live.stop(); this.live = null; }
    if (run.state === 'running' || (run.state === 'approval' && run.partial)) {
      const body = h('div', { class: 'body streaming' });
      body.innerHTML = markdown(requestNotes(this.chat && (this.chat.mode === 'learn' || hasBlocks(run.partial)) ? streamingText(run.partial || '') : run.partial || '')) || '';
      if (run.partial) body.append(h('span', { class: 'cursor' }));
      const act = (run.activity || []).slice(-1)[0];
      // 0.10: Mona thinks (the cat's loop, steps.js) while the reply is prepared and written · 0.26: with what she does right now, for how long, and every step behind the arrow
      if (!this.live) { this.live = new LiveSteps(); this.live.el.addEventListener('click', () => this.scrollDown()); }
      this.live.update(run);
      this.liveEl.append(h('div', { class: 'msg assistant' }, this.live.el, body,
        act && !(run.steps || []).length ? h('div', { class: 'activity' }, icon('run'), act) : null,
        run.info ? h('div', { class: 'meta' }, run.info) : null));
    } else if (run.state === 'queued') {
      this.liveEl.append(h('div', { class: 'msg note' }, h('div', { class: 'body' }, 'Waiting in the queue: ' + (run.info || 'the account is busy.'))));
    } else if (run.info && run.state === 'error') {
      this.liveEl.append(h('div', { class: 'msg note' }, h('div', { class: 'body' }, run.info)));
    }
    // 0.20: what was sent while Mona works joins the task when the current step ends (or now, on request)
    for (const a of run.added || []) {
      const act = (body) => api.post(`/api/v1/chats/${this.chatId}/added`, body).catch((e) => toast(e.message, 'error'));
      this.liveEl.append(h('div', { class: 'msg user added' }, h('div', { class: 'body' }, a.text),
        h('div', { class: 'added-row small-text' }, h('span', { class: 'muted' }, 'Added to the task: Mona takes it into account when the current step ends.'),
          button('Send now', { kind: 'ghost small', title: 'Interrupt the current step and give this to Mona at once', onclick: () => act({ now: true }) }),
          button('Remove', { kind: 'ghost small', onclick: () => act({ drop: a.id }) }))));
    }
    this.renderCards();
  }

  renderCards() {
    const run = this.run;
    const box = clear(this.cardsEl);
    if (run.state === 'interrupted') {
      box.append(card('warn', 'resume', 'Interrupted', h('div', {},
        h('p', { class: 'card-note' }, run.info || 'This reply was cut off when the engine stopped.'),
        h('div', { class: 'card-actions' },
          button('Resume', { kind: 'primary', icon: 'resume', onclick: () => api.post(`/api/v1/chats/${this.chatId}/resume`) }),
          button('Dismiss', { onclick: () => api.post(`/api/v1/chats/${this.chatId}/stop`) })))));
    }
    for (const a of (run.approvals || []).slice(0, 1)) box.append(this.approvalCard(a));
    for (const t of run.tool_approvals || []) box.append(this.toolApprovalCard(t));
    if (run.route) box.append(this.routeCard(run.route));
    if (run.budget) box.append(this.budgetCard(run.budget));
    for (const c of run.cards || []) { const el = this.toolCard(c); if (el) box.append(el); }
    for (const s of Object.values(this.pendingSkills)) if (!s.chat || s.chat === this.chatId) box.append(this.skillCard(s));
    if (this.moves[this.chatId]) box.append(this.moveCard(this.moves[this.chatId]));
    if (this.reviews[this.chatId]) box.append(this.reviewCard(this.reviews[this.chatId]));
    this.scrollDown();
  }

  approvalCard(a) {
    const outbound = !!a.outbound;
    const answer = (choice) => api.post(`/api/v1/chats/${this.chatId}/approval`, { choice, card: a.id })
      .catch((e) => toast(e.message, 'error'));
    return card(outbound ? 'outbound' : 'warn', outbound ? 'export' : 'shield', a.title, h('div', {},
      outbound ? h('p', { class: 'card-note' }, `${a.outbound}: this sends something away on your behalf. It always ` +
        'asks, also with full access, and cannot be stored as “Always allow”.') : null,
      a.note ? h('p', { class: 'card-note' }, a.note) : null,
      h('div', { class: 'card-detail' }, a.detail || a.tool),
      h('div', { class: 'card-actions' },
        button('Allow', { kind: 'primary', icon: 'check', title: 'Alt+Y', onclick: () => answer('allow') }),
        !outbound && a.rule ? button('Always allow', { title: 'Alt+A', onclick: () => answer('always') }) : null,
        button('Deny', { kind: 'danger', icon: 'close', title: 'Alt+N', onclick: () => answer('deny') }),
        a.waiting > 1 ? h('span', { class: 'muted small-text' }, `${a.waiting - 1} more waiting`) : null)), 'approval-card');
  }

  toolApprovalCard(t) {
    const answer = (allow) => api.post(`/api/v1/chats/${this.chatId}/tool`, { card: t.id, allow }).catch((e) => toast(e.message, 'error'));
    const project = t.tool.startsWith('project.');
    return card('warn', project ? 'playbook' : t.tool.startsWith('todo') ? 'todo' : 'calendar', t.title, h('div', {},
      project ? h('p', { class: 'card-note' }, 'The assistant wants to save this so it knows how to do the task next time. ' +
        'Lines with + are added, lines with - removed.') : null,
      project ? diffView(t.detail) : h('div', { class: 'card-detail' }, t.detail),
      h('div', { class: 'card-actions' }, button('Allow', { kind: 'primary', icon: 'check', onclick: () => answer(true) }),
        button('Deny', { kind: 'danger', onclick: () => answer(false) }))));
  }

  routeCard(r) {
    const answer = (choice) => api.post(`/api/v1/chats/${this.chatId}/route`, { choice, card: r.id }).catch((e) => toast(e.message, 'error'));
    return card('warn', 'clock', `${r.label} is busy`, h('div', {}, h('p', { class: 'card-note' }, r.reason || ''),
      h('div', { class: 'card-actions' },
        r.alternative ? button(`Use ${r.alt_label}`, { kind: 'primary', onclick: () => answer('alternative') }) : null,
        button('Wait in the queue', { onclick: () => answer('queue') }),
        button('Run in parallel anyway', { onclick: () => answer('anyway') }))));
  }

  budgetCard(b) {
    const answer = (choice) => api.post(`/api/v1/chats/${this.chatId}/budget`, { choice, card: b.id });
    return card('warn', 'usage', 'Brainstorming budget reached', h('div', {},
      h('p', { class: 'card-note' }, `${b.used.toLocaleString()} of ${b.limit.toLocaleString()} tokens used in this brainstorming.`),
      h('div', { class: 'card-actions' }, button('Continue (+50 %)', { kind: 'primary', onclick: () => answer('continue') }),
        button('Stop here', { onclick: () => answer('stop') }))));
  }

  toolCard(c) {
    if (c.kind === 'mail') return this.mailCard(c);
    if (c.kind === 'reminder') {
      return card('', 'bell', 'Reminder suggested: ' + (c.title || ''), h('div', {}, h('p', { class: 'card-note' }, c.text || ''),
        h('div', { class: 'card-actions' }, button('Open calendar', { onclick: () => { location.hash = '#/calendar'; } }),
          button('Dismiss', { onclick: () => this.dropCard(c) }))));
    }
    if (c.kind === 'admin_form') {
      return card('', 'form', 'Administrative e-mail', h('div', {}, h('p', { class: 'card-note' },
        'A to-do with the deadline was created. Fill in the form in the desktop app (Mona › To-do), or ask here for the ' +
        'missing values to be drafted.'), h('div', { class: 'card-actions' },
        button('Open to-do', { onclick: () => { location.hash = '#/todo'; } }), button('Dismiss', { onclick: () => this.dropCard(c) }))));
    }
    if (c.kind === 'file') {
      const f = { name: c.name, size: c.size, kind: c.file_kind || kindOf(c.name), path: c.path };
      return card('', 'check', c.title || 'File ready', h('div', {},
        fileCard(f, { meta: c.path, onOpen: () => this.openPath(c.path, c.name) }),
        c.more ? h('p', { class: 'card-note' }, `and ${c.more} more file(s)`) : null,
        h('div', { class: 'card-actions' }, button('Dismiss', { onclick: () => this.dropCard(c) }))));
    }
    if (c.kind === 'project_file' || c.kind === 'profile_saved') {
      return card('', c.kind === 'profile_saved' ? 'user' : 'playbook', c.title || 'Saved', h('div', {},
        h('p', { class: 'card-note' }, c.kind === 'profile_saved'
          ? 'Saved privately on this computer (never shared, never pushed anywhere): ' + (c.keys || []).join(', ')
          : `${c.path} is updated. It is used the next time.`),
        h('div', { class: 'card-actions' },
          button('Project files', { icon: 'folder', onclick: () => { location.hash = '#/project/' + (c.project || 'general'); } }),
          button('Dismiss', { onclick: () => this.dropCard(c) }))));
    }
    if (c.kind === 'watch') {
      return card('', 'inbox', c.title || 'Waiting for an e-mail', h('div', {},
        h('p', { class: 'card-note' }, `${c.detail || ''} — until ${c.until || ''}. When it arrives, this chat continues by itself; ` +
          'any e-mail it prepares still waits for your Send.'),
        h('div', { class: 'card-actions' },
          button('Stop waiting', { onclick: async () => { await api.del('/api/v1/watches/' + c.id).catch((e) => toast(e.message, 'error')); this.dropCard(c); } }),
          button('Dismiss', { onclick: () => this.dropCard(c) }))));
    }
    if (['created_task', 'created_tasks', 'planned', 'event'].includes(c.kind) || c.uid) {
      return card('', c.kind && c.kind.includes('task') ? 'todo' : 'calendar', (c.title || 'Done'), h('div', {},
        h('p', { class: 'card-note' }, (c.text || '').slice(0, 300)),
        h('div', { class: 'card-actions' }, button('Open', { onclick: () => { location.hash = c.kind && c.kind.includes('task') ? '#/todo' : '#/calendar'; } }),
          button('Dismiss', { onclick: () => this.dropCard(c) }))));
    }
    return null;
  }

  dropCard(c) { const run = this.run; run.cards = (run.cards || []).filter((x) => x !== c); this.renderCards(); }

  mailCard(c) {
    const box = h('div', {}, h('p', { class: 'muted' }, 'Loading the message…'));
    const el = card('outbound', 'mail-send', 'E-mail waiting for you', box);
    api.get('/api/v1/outbox').then((r) => {
      const item = r.items.find((i) => i.id === c.id);
      clear(box);
      if (!item) { box.append(h('p', { class: 'card-note' }, 'This message is no longer in the outbox (sent or discarded).')); return; }
      box.append(mailPreview(item), h('p', { class: 'card-note' }, 'Nothing has been sent. It leaves only when you press Send, ' +
        'and only this exact message (any change needs a new review).'),
      h('div', { class: 'card-actions' },
        button('Send', { kind: 'primary', icon: 'send', onclick: async () => {
          if (!await confirmDialog('Send this e-mail?', `To: ${(item.draft.to || []).join(', ')}\nSubject: ${item.draft.subject || ''}`, 'Send')) return;
          try { await api.post(`/api/v1/outbox/${item.id}/send`, { digest: item.digest }); toast('Sent'); this.dropCard(c); }
          catch (e) { toast(e.message, 'error'); }
        } }),
        button('Edit', { icon: 'edit', onclick: () => editDraft(item).then(() => this.renderCards()) }),
        button('Discard', { kind: 'danger', onclick: async () => { await api.del(`/api/v1/outbox/${item.id}`); this.dropCard(c); } })));
    }).catch((e) => { put(box, h('p', {}, e.message)); });
    return el;
  }

  // the preview card of a skill source (also used by Settings › Skills): name, description, source, the version it is
  // pinned to, which agents get it, every file with the scripts marked, a checklist for a repository with several skills
  skillCard(s, done) {
    const kind = { skill: 'Skill', mcp: 'Tool server (MCP)', repo: 'Repository' }[s.kind] || s.kind;
    const many = s.kind === 'skill' && s.skills.length > 1;
    const one = s.kind === 'skill' && s.skills.length === 1 ? s.skills[0] : null;
    const checks = many ? s.skills.map((x) => h('input', { type: 'checkbox', checked: x.selected !== false, 'data-name': x.name })) : [];
    const title = one ? one.name : many ? `${s.skills.length} skills` : s.kind === 'mcp' ? ((s.mcp || {}).name || kind) : 'A repository without skills';
    const fact = (k, v) => h('div', { class: 'fact' }, h('strong', {}, k + ': '), v);
    const finish = () => { if (done) done(); };            // in a chat, the skill.answered event removes the card
    const install = button(s.update ? 'Update' : 'Install', { kind: 'primary', icon: 'download', onclick: async () => {
      try {
        const selected = many ? checks.filter((c) => c.checked).map((c) => c.dataset.name) : null;
        await api.post('/api/v1/skills/approve', { id: s.id, hash: s.hash, selected });
        toast('Installed'); finish();
      } catch (e) { toast(e.message, 'error'); }
    } });
    const sync = () => { install.disabled = many && !checks.some((c) => c.checked); };
    checks.forEach((c) => c.addEventListener('change', sync));
    sync();
    return card('outbound', s.kind === 'mcp' ? 'plug' : s.kind === 'repo' ? 'branch' : 'skill', `${s.update ? 'Update' : 'Install'}: ${title}`, h('div', { class: 'skill-card' },
      h('p', {}, one ? (one.description || 'No description in its SKILL.md.') : many ? 'This repository has several skills: tick the ones to install.'
        : s.kind === 'mcp' ? 'A tool server (MCP). It is added switched off; you switch it on yourself.' : 'It is cloned into your repositories folder; nothing is linked into the agents.'),
      fact('Source', s.origin || s.source),
      fact('Pinned to', s.pin || (s.commit ? 'commit ' + s.commit.slice(0, 12) : 'content ' + s.hash.slice(0, 12))),
      fact('Agents that get it', (s.agents || []).join(', ') || 'none found on the engine computer yet'),
      s.command ? fact('From the command', `"${s.command}" was read, not run: Mona installs the same files itself.`) : null,
      (s.requested_missing || []).length ? h('p', { class: 'warn-text' }, 'Not found in this source: ' + s.requested_missing.join(', ') + '. Pick from the list below.') : null,
      many ? h('div', { class: 'skill-choices' }, s.skills.map((x, i) => h('label', { class: 'check' }, checks[i], h('span', {}, x.name + (x.description ? ' — ' + x.description : ''))))) : null,
      h('p', { class: 'card-note' }, `Files (${s.file_count})` + (s.scripts.length ? ` — ${s.scripts.length} script${s.scripts.length > 1 ? 's' : ''}, marked: read them before installing.` : ' — no scripts.')),
      h('div', { class: 'files' }, s.files.map((f) => h('div', { class: f.script ? 'script' : '' }, f.script ? icon('warning') : null,
        h('span', {}, `${f.path}  (${f.size} B)${f.script ? '  script' : ''}`)))),
      h('div', { class: 'card-actions', style: { marginTop: '8px' } },
        button('Cancel', { onclick: async () => { await api.post('/api/v1/skills/reject', { id: s.id }); finish(); } }), install)));
  }

  moveCard(m) {
    const done = () => { delete this.moves[this.chatId]; this.renderCards(); };
    return card('', 'folder', `Move this chat to “${m.name}”?`, h('div', { class: 'card-actions' },
      button('Move', { kind: 'primary', onclick: async () => { await api.post(`/api/v1/chats/${this.chatId}/move`, { project: m.project }); done(); } }),
      button('Keep here', { onclick: done })));
  }

  async review() {
    toast('Reviewing: committing, merging the base branch, running CI…');
    try {
      this.reviews[this.chatId] = await api.post(`/api/v1/chats/${this.chatId}/worktree/review`);
    } catch (e) { toast(e.message, 'error'); return; }
    this.renderCards();
  }

  reviewCard(r) {
    const act = async (action, label) => {
      try {
        const res = await api.post(`/api/v1/chats/${this.chatId}/worktree/${action}`);
        toast(label + (res.url ? ': ' + res.url : ''));
        if (['merge', 'discard', 'keep', 'pr'].includes(action)) delete this.reviews[this.chatId];
        this.reload();
      } catch (e) { toast(e.message, 'error'); }
    };
    const ci = r.ci;
    const green = ci && ci.ok && ci.sha === r.sha;
    return card(green ? '' : 'warn', 'merge', `Review: ${r.repo} · ${r.branch}`, h('div', {},
      r.conflicts && r.conflicts.length ? h('p', { class: 'card-note' }, 'Conflicts with ' + r.base + ': ' + r.conflicts.join(', ') +
        '. The agent was asked to resolve them in the worktree; review again afterwards.') : null,
      r.stat ? h('div', { class: 'card-detail' }, r.stat) : null,
      r.empty ? h('p', { class: 'card-note' }, 'No changes compared with ' + r.base + '.') : diffView(r.diff),
      ci ? h('div', { class: 'row' }, h('span', { class: 'pill ' + (green ? 'ok' : 'bad') }, icon(green ? 'check' : 'warning'),
        green ? 'CI green' : (ci.ran ? 'CI red' : 'CI not run')), h('span', { class: 'muted small-text' }, ci.summary || '')) : null,
      ci && !green && ci.log ? h('details', {}, h('summary', {}, 'CI log'), h('div', { class: 'diff' }, ci.log)) : null,
      h('div', { class: 'card-actions', style: { marginTop: '8px' } },
        button('Merge', { kind: 'primary', icon: 'merge', disabled: !green, title: green ? 'Fast-forward ' + r.base : 'Merge needs a green CI run',
          onclick: () => act('merge', 'Merged into ' + r.base) }),
        button('Open PR', { icon: 'pull-request', onclick: async () => {
          if (await confirmDialog('Open a pull request?', 'This pushes the branch to GitHub and opens a pull request.', 'Push and open PR')) act('pr', 'Pull request opened');
        } }),
        button('Keep working', { onclick: () => act('keep', 'Keep working') }),
        button('Discard', { kind: 'danger', onclick: async () => {
          if (await confirmDialog('Discard the work?', 'The worktree and its branch are deleted.', 'Discard', 'danger solid')) act('discard', 'Discarded');
        } }))));
  }

  // ------------------------------------------------------------ events
  onEvent(e) {
    if (e.type === 'skill.approval') { this.pendingSkills[e.card.id] = e.card; if (this.chatId) this.renderCards(); }
    if (e.type === 'skill.answered') { delete this.pendingSkills[e.id]; if (this.chatId) this.renderCards(); }
    if (this.desk) this.desk.onEvent(e);
    if (!this.chatId || e.chat !== this.chatId || !this.chat) return;
    const run = this.run;
    switch (e.type) {
      case 'run.delta': this.renderLive(); break;
      case 'run.step': if (this.live && this.live.el.isConnected) { this.live.update(run); this.scrollDown(); } else this.renderLive(); break;      // 0.26
      case 'run.state': this.renderHeader(); this.renderLive(); this.syncComposer(); break;
      case 'run.info': case 'run.model': case 'run.activity': case 'run.added': this.renderLive(); this.renderHeader(); break;
      case 'chat.message':
        if (!(this.chat.messages || []).some((m) => sameMessage(m, e.message))) {
          (this.chat.messages ||= []).push(e.message);
          if (e.message.role === 'assistant') run.partial = '';
          this.renderMessages();
          if (e.message.role === 'assistant' && (e.message.files || []).length) this.openMade(e.message.files);
          this.renderLive();
          this.syncContext();
        }
        break;
      case 'approval.asked': run.approvals = [e.card]; this.renderCards(); if (document.hidden) notifyLocal(e.card.title); break;
      case 'approval.answered': run.approvals = (run.approvals || []).filter((a) => a.id !== e.id); this.renderCards();
        if (e.device && e.choice !== 'expired') toast(`${e.choice === 'deny' ? 'Denied' : 'Allowed'} on ${e.device}`); break;
      case 'route.asked': run.route = e.card; this.renderCards(); break;
      case 'route.answered': run.route = null; this.renderCards(); break;
      case 'budget.asked': run.budget = e.card; this.renderCards(); break;
      case 'budget.answered': run.budget = null; this.renderCards(); break;
      case 'tool.approval': (run.tool_approvals ||= []).push(e.card); this.renderCards(); break;
      case 'tool.answered': run.tool_approvals = (run.tool_approvals || []).filter((t) => t.id !== e.id); this.renderCards(); break;
      case 'tool.card': (run.cards ||= []).push(e.card); this.renderCards(); break;
      case 'move.suggested': this.moves[this.chatId] = e.suggestion; this.renderCards(); break;
      case 'worktree.review': this.reviews[this.chatId] = e.card; this.renderCards(); break;
      case 'worktree.changed': this.chat.worktree = e.worktree; this.renderHeader(); break;
      case 'run.final_prompt': this.renderCards(); break;
      case 'chats.changed': this.reload(); break;
      default: break;
    }
  }

  onKey(e) {
    const run = this.run;
    if (e.altKey && run.approvals && run.approvals.length) {
      const a = run.approvals[0];
      const choice = { y: 'allow', n: 'deny', a: a.rule && !a.outbound ? 'always' : null }[e.key.toLowerCase()];
      if (choice) { e.preventDefault(); api.post(`/api/v1/chats/${this.chatId}/approval`, { choice, card: a.id }); }
    }
    if (e.key === 'Escape' && ['running', 'approval', 'queued'].includes(run.state)) { e.preventDefault(); this.stop(); }
    if (e.ctrlKey && e.key === ' ') { e.preventDefault(); this.toggleVoice(); }
    if (e.key === 'F11' && !e.repeat) { e.preventDefault(); this.startVoice(); }
  }

  // ------------------------------------------------------------ composer
  buildComposer() {
    // 0.30: autocomplete off — the browser must not put a message already sent back in the box after a reload (its own
    // form restoring, which depended on how fast the page loaded); the drafts are Mona's (saveDraft)
    this.input = h('textarea', { rows: 1, placeholder: 'Message Mona', 'aria-label': 'Message', autocomplete: 'off' });
    this.input.addEventListener('input', () => { this.typed = true; this.autosize(); this.saveDraft(); });
    this.input.addEventListener('keydown', (e) => this.composerKeys(e));
    this.typed = false;                    // 0.30: until something is typed here, the box shows the saved draft (ownDraft)
    this.input.addEventListener('paste', (e) => this.pasteFiles(e));
    this.attachEl = h('div', { class: 'attachments' });
    // 0.24: the model (and its version), the effort and the agents — chosen by the user, never by Mona
    this.modelSel = new ModelPicker(({ backend, model }) => {
      this.effortSel.set(this.modelSel.kind, this.effortSel.value);
      this.saveChoice({ backend, model, effort: this.effortSel.value });
    }, {
      recent: (kind) => (((this.state.settings || {}).recent_models || {})[kind] || []),
      remember: (kind, model) => {
        const all = { ...((this.state.settings || {}).recent_models || {}) };
        all[kind] = [model].concat((all[kind] || []).filter((m) => m !== model)).slice(0, 6);
        api.put('/api/v1/settings', { recent_models: all }).then((c) => { this.state.settings = c; }).catch(() => {});
      },
      openSettings: () => { location.hash = '#/settings/accounts'; },
    });
    this.effortSel = new EffortPicker((effort) => this.saveChoice({ effort }));
    this.agentSel = new AgentsPicker((agents) => this.saveChoice({ agents }), {
      agents: () => this.state.agents || [],
      openAgents: () => { location.hash = '#/agents'; },
    });
    if (!commandList().length) api.get('/api/v1/commands').then((r) => setCommands(r.commands)).catch(() => {});
    setAgentMentions(this.state.agents || []);
    this.syncChoices();
    this.input.addEventListener('input', () => { this.mention = mentionMenu(this.input); });
    this.fileInput = h('input', { type: 'file', multiple: true, class: 'sr-only', onchange: (e) => this.addFiles(e.target.files) });
    this.micBtn = button('Voice (hold F11, or Ctrl+Space)', { icon: 'mic', iconOnly: true, kind: 'ghost mic', onclick: () => this.toggleVoice() });
    this.fullBtn = button('Full access', { icon: 'full', iconOnly: true, kind: 'ghost full-access', onclick: () => this.toggleFull() });
    this.sendBtn = button('Send', { icon: 'send', iconOnly: true, kind: 'primary send-btn', onclick: () => this.sendOrStop() });
    // 0.27: the message box reads like Claude's: the text, then one quiet row below it — on the left "+" (files and
    // the rarer options), brainstorming and the agents; on the right the model (with its effort), the voice and Send.
    this.plusBtn = button('Add files and more', { icon: 'plus', iconOnly: true, kind: 'ghost composer-plus', onclick: (e) => this.plusMenu(e.currentTarget) });
    this.brainBtn = button('Brainstorming: plan together, nothing is run (Ctrl+Shift+N for a new one)', { icon: 'brainstorm', kind: 'ghost composer-toggle brainstorm-toggle', onclick: () => this.toggleBrainstorm() });
    this.contextEl = h('button', { type: 'button', class: 'context-meter', hidden: true, onclick: () => this.showContext() });
    // Chat · Code: in a chat with a folder (its project's, or its worktree), the same chat beside the folder's editor
    this.modeEl = this.hooks.modeSwitch ? h('div', { class: 'mode-mini', role: 'tablist', 'aria-label': 'Chat or Code', hidden: true },
      h('button', { type: 'button', role: 'tab', class: this.hooks.inCode ? '' : 'on', 'aria-selected': String(!this.hooks.inCode), title: 'Chat: the conversation, full width',
        onclick: () => { if (this.hooks.inCode && this.chatId) location.hash = '#/chat/' + this.chatId; } }, icon('chat'), h('span', {}, 'Chat')),
      h('button', { type: 'button', role: 'tab', class: this.hooks.inCode ? 'on' : '', 'aria-selected': String(!!this.hooks.inCode), title: 'Code: the folder in the editor, with this chat beside it',
        onclick: () => { if (!this.hooks.inCode) this.toCode(); } }, icon('code'), h('span', {}, 'Code'))) : null;
    this.agentSel.el.classList.remove('model-pill');           // the model stays the message box's one pill
    this.agentSel.el.classList.add('composer-agents');
    const wrap = h('div', { class: 'composer-wrap' }, h('div', { class: 'composer' }, this.attachEl, this.input,
      h('div', { class: 'composer-bar' },
        h('div', { class: 'composer-left' }, this.plusBtn, this.brainBtn, this.agentSel.el, this.fullBtn, this.modeEl),
        h('span', { class: 'spacer' }),
        h('div', { class: 'composer-right' }, this.contextEl, h('div', { class: 'choice-pills' }, this.modelSel.el, this.effortSel.el), this.micBtn, this.fileInput, this.sendBtn))));
    wrap.addEventListener('dragover', (e) => { e.preventDefault(); wrap.classList.add('drop-hint'); });
    wrap.addEventListener('dragleave', () => wrap.classList.remove('drop-hint'));
    wrap.addEventListener('drop', (e) => { e.preventDefault(); wrap.classList.remove('drop-hint'); this.addFiles(e.dataTransfer.files); });
    document.addEventListener('keyup', (e) => { if (e.key === 'F11' && this.recorder && this.recorder.hold) this.stopVoice(); });
    return wrap;
  }

  // 0.27: how full the chat's context is (the last reply's own count when the agent reports it, else an estimate)
  contextInfo() {
    const c = this.chat;
    if (!c) return null;
    const msgs = c.messages || [];
    const at = c.compact && Number.isInteger(c.compact.at) ? c.compact.at : -1;
    const since = msgs.slice(at + 1);
    const last = [...msgs].reverse().find((m) => m.role === 'assistant');
    const b = (this.state.backends || []).find((x) => x.key === (c.backend || (last && last.backend) || this.modelSel.value)) || {};
    const kind = b.kind || (last && last.connection) || '';
    const u = (last && last.usage) || {};
    const estimate = (list) => Math.round(list.reduce((n, m) => n + String(m.prompt || m.content || '').length, 0) / 3.6);
    let used = 0, how = 'reported';
    if (last && last.kind === 'compact_summary') { used = estimate([last]) + 12000; how = 'estimated'; }
    else if (u.context_tokens) used = u.context_tokens;
    else if (last && ['api', 'ollama'].includes(last.connection || '') && (u.input_tokens || u.output_tokens)) used = (u.input_tokens || 0) + (u.output_tokens || 0);
    else { used = since.length ? estimate(since) + 12000 : 0; how = 'estimated'; }
    const model = String(c.model || '').toLowerCase();
    let window = u.context_window || b.context_window ||
      (kind === 'claude-code' ? (model.includes('[1m]') ? 1000000 : 200000) : kind === 'codex' ? 272000 : 0);
    // 0.32.2: a reply that held more than the assumed window came from a larger one (1M): never show it as "full"
    if (window && used > window && how === 'reported') window = used <= 1000000 ? 1000000 : used;
    return { used, window, how, kind, last, since: since.filter((m) => ['user', 'assistant'].includes(m.role)).length,
      compacted: c.compact && c.compact.ts ? c.compact.ts : 0, output: u.output_tokens || 0, cached: u.cached_tokens || 0 };
  }

  syncContext() {
    if (!this.contextEl) return;
    const info = this.contextInfo();
    if (!info || !info.used || !info.last) { this.contextEl.hidden = true; return; }
    this.contextEl.hidden = false;
    const pct = info.window ? Math.min(100, Math.round(100 * info.used / info.window)) : null;
    const r = 7, len = 2 * Math.PI * r, done = pct === null ? 0 : len * pct / 100;
    this.contextEl.classList.toggle('high', pct !== null && pct >= 75);
    this.contextEl.innerHTML = `<svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="${r}" fill="none" stroke="currentColor" stroke-opacity=".25" stroke-width="2.2"/>` +
      `<circle cx="10" cy="10" r="${r}" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-dasharray="${done} ${len}" transform="rotate(-90 10 10)"/></svg>`;
    this.contextEl.append(h('span', { class: 'context-pct' }, pct === null ? shortTokens(info.used) : pct + '%'));
    this.contextEl.title = pct === null ? `Context: about ${info.used.toLocaleString()} tokens (click for details)`
      : `Context: ${pct}% used — ${info.used.toLocaleString()} of ${info.window.toLocaleString()} tokens (click for details and to compact)`;
    this.contextEl.setAttribute('aria-label', this.contextEl.title);
  }

  showContext() {
    const info = this.contextInfo();
    const anchor = this.contextEl && !this.contextEl.hidden ? this.contextEl : this.sendBtn;
    if (!info || !info.last) { toast('No context yet: the first reply starts it.', 'info'); return; }
    const pct = info.window ? Math.min(100, Math.round(100 * info.used / info.window)) : null;
    const project = this.state.projects.find((p) => p.id === (this.chat || {}).project);
    const folder = (project && project.folder) || (this.chat || {}).code_folder || '';
    const notes = h('input', { type: 'checkbox', checked: !!folder, disabled: !folder });
    const row = (k, v) => h('div', { class: 'context-row' }, h('span', { class: 'muted' }, k), h('span', {}, v));
    const box = h('div', { class: 'context-pop' },
      h('div', { class: 'context-head' }, h('strong', {}, 'Context'), h('span', { class: 'muted small-text' }, info.how === 'estimated' ? 'estimated' : 'reported by the agent')),
      pct !== null ? h('div', { class: 'context-bar' + (pct >= 75 ? ' high' : '') }, h('div', { style: { width: pct + '%' } })) : null,
      row('Used', pct !== null ? `${info.used.toLocaleString()} of ${info.window.toLocaleString()} tokens (${pct}%)` : `about ${info.used.toLocaleString()} tokens`),
      row('Free', info.window ? `${Math.max(0, info.window - info.used).toLocaleString()} tokens` : 'unknown for this model'),
      row('Messages', `${info.since} since ${info.compacted ? 'the last compacting' : 'the start'}`),
      info.output ? row('Last reply', `${info.output.toLocaleString()} tokens written`) : null,
      info.cached ? row('Read from cache', `${info.cached.toLocaleString()} tokens (cheaper and faster)`) : null,
      info.compacted ? row('Compacted', new Date(info.compacted * 1000).toLocaleString()) : null,
      h('p', { class: 'muted small-text context-note' }, 'Compacting asks Mona for a complete summary of this chat; she then continues from it with a fresh context. ' +
        'Nothing in the chat is deleted.'),
      h('label', { class: 'check' }, notes, h('span', {}, folder ? 'Also update the project notes (.md) without contradicting them' : 'Project notes: this chat has no project folder')),
      h('div', { class: 'row', style: { justifyContent: 'flex-end' } },
        button('Compact now', { kind: 'primary small', icon: 'layers', onclick: () => { pop.close(); this.compact(notes.checked); } })));
    const pop = popover(anchor, box, { label: 'Context', above: true });
    pop.place();
  }

  async compact(notes = true) {
    if (!this.chatId) { toast('Nothing to compact yet.', 'info'); return; }
    try { await api.post(`/api/v1/chats/${this.chatId}/compact`, { notes }); }
    catch (e) { toast(e.message, 'error'); }
  }

  // 0.27: "+" in the message box: files, the active scan, and the agents (full access: the paw, always in the bar)
  plusMenu(anchor) {
    const on = !!(this.state.settings || {}).full_access;
    menu(anchor, [
      { label: 'Attach files', icon: 'attach', hint: 'or drop, or paste', onclick: () => this.pickFiles() },
      { label: 'Draw on a picture…', icon: 'marker', hint: 'show what you mean', onclick: () => this.drawOnNew() },
      { label: 'New drawing', icon: 'brush', onclick: () => newPicture((f, text) => this.drawn(f, text)) },
      bridge() ? { label: 'Attach the active scan', icon: 'scan', onclick: () => this.attachScan() } : null,
      '-',
      { label: this.isBrainstorm() ? 'Brainstorming: on' : 'Brainstorming', icon: 'brainstorm', onclick: () => this.toggleBrainstorm() },
      { label: 'Agents…', icon: 'users', onclick: () => this.agentSel.open() },
      '-',
      { label: 'Context and compacting', icon: 'layers', hint: '/context', onclick: () => this.showContext() },
    ]);
  }

  // the folder this chat works in (its worktree, its Code folder, or its project's folder)
  folderOf() {
    const c = this.chat || {};
    const wt = c.worktree || {};
    const project = this.state.projects.find((p) => p.id === (c.project || this.starter));
    const real = (f) => (/^(\/|~|[A-Za-z]:[\\/])/.test(f || '') ? f : '');       // a project's own folder (not a name)
    return { folder: real(c.code_folder) || real(project && project.folder), worktree: wt.path || '' };
  }

  toCode() {
    const { folder, worktree } = this.folderOf();
    if (!folder && !worktree) return;
    if (this.hooks.openInCode) this.hooks.openInCode(worktree || folder, this.chatId);
  }

  syncMode() {
    if (!this.modeEl) return;
    const f = this.folderOf();
    this.modeEl.hidden = !(this.hooks.inCode || f.folder || f.worktree);
  }

  isBrainstorm() { return this.chat ? this.chat.mode === 'brainstorm' : !!(this.draft && this.draft.mode === 'brainstorm'); }

  async toggleBrainstorm() {
    const on = this.isBrainstorm();
    if (!this.chatId) { this.draft = { ...this.choices(), ...(this.draft || {}), mode: on ? '' : 'brainstorm' }; this.syncBrainstorm(); return; }
    try { await api.patch(`/api/v1/chats/${this.chatId}`, { mode: on ? '' : 'brainstorm' }); await this.reload(); }
    catch (e) { toast(e.message, 'error'); }
  }

  syncBrainstorm() {
    if (!this.brainBtn) return;
    const on = this.isBrainstorm();
    this.brainBtn.classList.toggle('on', on);
    this.brainBtn.setAttribute('aria-pressed', String(on));
    put(this.brainBtn, icon('brainstorm'), h('span', { class: 'toggle-text' }, 'Brainstorm'));
    this.brainBtn.title = on ? 'Brainstorming is on: Mona plans with you and runs nothing (click to turn off)'
      : 'Brainstorming: plan together, nothing is run';
  }

  // the paw: full access on / off (0.12.1: in the message box · 0.27: in its "+" menu, lit up in the bar while on)
  syncFull() {
    if (!this.fullBtn) return;
    const on = !!(this.state.settings || {}).full_access;
    this.fullBtn.classList.toggle('on', on);
    this.fullBtn.hidden = false;                       // 0.32.2: always in the bar (no longer in "+"); filled paw = on
    this.fullBtn.title = on ? 'Full access is on (click to turn off)'
      : 'Full access: like a cat, agents go anywhere without asking; sending anything away still asks';
    this.fullBtn.setAttribute('aria-label', on ? 'Full access is on' : 'Full access');
    this.fullBtn.setAttribute('aria-pressed', String(on));
  }

  async toggleFull() {
    const on = !!(this.state.settings || {}).full_access;
    if (!on && !(await confirmDialog('Full access', 'Agents will run commands and change files anywhere without asking. Anything that leaves this computer (e-mails, pushes, uploads) still asks every time.', 'Turn on'))) return;
    try { this.state.settings = await api.put('/api/v1/settings', { full_access: !on }); } catch (e) { toast(e.message, 'error'); }
    this.syncFull();
  }

  // the three pills show the chat's choices (or, before the chat exists, the defaults of Settings)
  syncChoices() {
    const c = this.chat || {};
    const conf = this.state.settings || {};
    const fresh = !this.chat;
    const backend = fresh ? (this.draft && this.draft.backend) || conf.default_backend || '' : c.backend || '';
    const model = fresh ? (this.draft ? this.draft.model : conf.default_model || '') : c.model || '';
    const effort = fresh ? (this.draft ? this.draft.effort : conf.default_effort || '') : c.effort || '';
    const agents = fresh ? (this.draft ? this.draft.agents : conf.default_agents || []) : c.agents || [];
    this.modelSel.set(this.state.backends, backend === 'auto' || backend === 'pi' ? '' : backend, model);
    this.effortSel.set(this.modelSel.kind, effort);
    this.agentSel.set(agents);
    setAgentMentions(this.state.agents || []);
  }

  choices() {
    const out = { backend: this.modelSel.value, model: this.modelSel.model || '', effort: this.effortSel.value, agents: this.agentSel.value };
    if (!this.chat && this.draft && this.draft.mode) out.mode = this.draft.mode;
    return out;
  }

  async saveChoice(part) {
    const kind = this.modelSel.kind;
    if (!['claude-code', 'codex'].includes(kind)) part.model = '';
    if (!this.chatId) { this.draft = { ...this.choices(), ...part }; return; }
    try {
      this.chat = Object.assign(this.chat || {}, await api.patch(`/api/v1/chats/${this.chatId}`, part));
    } catch (e) { toast(e.message, 'error'); }
  }

  syncComposer() {
    this.syncChoices();
    this.syncBrainstorm();
    this.syncFull();
    this.syncContext();
    this.syncMode();
    const working = ['running', 'approval', 'queued'].includes(this.run.state);
    const busy = working && !this.input.value.trim() && !this.attachments.length;    // 0.20: with text, it sends
    put(this.sendBtn, icon(busy ? 'stop' : 'send'));
    this.sendBtn.title = busy ? 'Stop (Esc)' : working ? 'Add to the running task (Enter)' : 'Send (Enter)';
    this.sendBtn.setAttribute('aria-label', busy ? 'Stop' : 'Send');
    this.input.placeholder = this.chat && this.chat.mode === 'brainstorm' ? 'Brainstorm — nothing is executed'
      : working ? 'Add something to the running task' : 'Message Mona';
  }

  autosize() {
    this.input.style.height = 'auto'; this.input.style.height = Math.min(this.input.scrollHeight, innerHeight * 0.4) + 'px';
    const empty = !this.input.value.trim();
    if (empty !== this._wasEmpty) { this._wasEmpty = empty; this.syncComposer(); }
  }

  composerKeys(e) {
    const pop = this.mention && document.body.contains(this.mention) ? this.mention : null;
    if (pop && ['Enter', 'Tab'].includes(e.key)) { e.preventDefault(); pop.pick(); this.mention = null; return; }
    if (pop && ['ArrowDown', 'ArrowUp'].includes(e.key)) { e.preventDefault(); pop.move(e.key === 'ArrowDown' ? 1 : -1); return; }
    if (pop && e.key === 'Escape') { e.preventDefault(); pop.close(); this.mention = null; return; }
    const enter = this.state.settings.send_with_enter !== false;
    if (e.key === 'Enter' && ((enter && !e.shiftKey) || e.ctrlKey || e.metaKey)) { e.preventDefault(); this.sendOrStop(true); }
    if (e.key === 'ArrowUp' && !this.input.value) { e.preventDefault(); this.editLast(); }
  }

  prefill(text, send) { this.typed = true; this.input.value = text; this.autosize(); this.saveDraft(); if (send) this.send(); else this.input.focus(); }

  // 0.27: the text typed in a message box stays when you go to another page or chat and come back (on this device)
  draftKey() { return 'mona-draft:' + (this.starter !== undefined ? 'project:' + this.starter + ':' : '') + (this.chatId || 'new'); }

  saveDraft() {
    try {
      const v = this.input.value;
      if (v.trim()) localStorage.setItem(this.draftKey(), v); else localStorage.removeItem(this.draftKey());
    } catch {}
    const kept = this.attachments.filter((a) => a.status === 'ready' && (a.id || a.text !== undefined));
    (ChatView.files ||= {})[this.draftKey()] = kept.length ? kept : undefined;
  }

  restoreDraft() {
    let v = '';
    try { v = localStorage.getItem(this.draftKey()) || ''; } catch {}
    if (v && !this.input.value) { this.input.value = v; this.autosize(); }
    const files = (ChatView.files || {})[this.draftKey()];
    if (files && !this.attachments.length) { this.attachments = files.slice(); this.renderAttachments(); }
  }

  dropSentDraft() {
    let v = '';
    try { v = localStorage.getItem(this.draftKey()) || ''; } catch {}
    const mine = ((this.chat && this.chat.messages) || []).filter((m) => m.role === 'user');
    const last = mine.length ? String(mine[mine.length - 1].content || '').trim() : '';
    if (v && last && v.trim() === last) { this.clearDraft(); if (!this.typed) { this.input.value = ''; this.autosize(); } }
  }

  ownDraft() {
    if (this.typed || !this.input || !this.input.isConnected) return;
    let v = '';
    try { v = localStorage.getItem(this.draftKey()) || ''; } catch {}
    if (this.input.value !== v) { this.input.value = v; this.autosize(); }
  }

  clearDraft() {
    try { localStorage.removeItem(this.draftKey()); } catch {}
    if (ChatView.files) delete ChatView.files[this.draftKey()];
  }

  sendOrStop(fromKey = false) {
    const busy = ['running', 'approval', 'queued'].includes(this.run.state);
    const empty = !this.input.value.trim() && !this.attachments.length;
    if (busy && empty) { if (!fromKey) this.stop(); return; }
    this.send();                                         // while Mona works: joins the running task
  }

  async send() {
    const text = this.input.value.trim();
    if (!text && !this.attachments.length) return;
    if (await this.pageCommand(text)) return;
    const pending = this.attachments.filter((a) => a.promise && ['uploading', 'reading'].includes(a.status));
    if (pending.length) {
      this.sendBtn.disabled = true;
      await Promise.all(pending.map((a) => a.promise));
      this.sendBtn.disabled = false;
    }
    const failed = this.attachments.filter((a) => a.status === 'error');
    if (failed.length) { toast(`${failed[0].name}: ${failed[0].error || 'could not be attached'} — remove it or attach it again.`, 'error'); return; }
    if (!this.chatId) this.clearDraft();                    // the text typed before the chat existed
    await this.ensureChat();
    if (this.desk) await this.desk.flush();                 // 0.26: Mona sees the board and the sliders as they are now
    const attachments = this.attachments.map((a) => (a.id ? { id: a.id, name: a.name } : a.text !== undefined ? { name: a.name, text: a.text } : null)).filter(Boolean);
    const body = { text, attachments, ...this.choices() };
    const context = this.hooks.context ? this.hooks.context() : '';      // 0.13: the Code page's open file
    if (context) body.context = context;
    const kept = this.attachments;
    this.clearDraft();
    this.input.value = '';
    this.attachments = [];
    this.renderAttachments();
    this.autosize();
    try {
      await api.post(`/api/v1/chats/${this.chatId}/send`, body);
      if (this.starter !== undefined) location.hash = (this.hooks.startedAt ? this.hooks.startedAt(this.chatId) : '#/chat/' + this.chatId);   // 0.28: a lesson opens in Purrsuit
    }
    catch (e) { toast(e.message, 'error'); this.input.value = text; this.attachments = kept; this.renderAttachments(); this.saveDraft(); }
  }

  // 0.12: the commands the page handles itself (/new, /brainstorm, /help); the others go to the engine
  async pageCommand(text) {
    const m = text.match(/^\/(new|brainstorm|help|context|compact)\b\s*(.*)$/i);
    if (!m) return false;
    const [, name, rest] = [m[0], m[1].toLowerCase(), m[2].trim().toLowerCase()];
    const done = () => { this.input.value = ''; this.autosize(); };
    if (name === 'new') { done(); this.hooks.newChat(); return true; }
    if (name === 'help') { done(); location.hash = '#/settings/commands'; return true; }
    if (name === 'context') { done(); this.showContext(); return true; }                 // 0.27
    if (name === 'compact') { done(); this.compact(); return true; }
    if (!this.chatId) { done(); this.hooks.newChat('', 'brainstorm'); return true; }
    const on = (this.chat && this.chat.mode) === 'brainstorm';
    try { await api.patch(`/api/v1/chats/${this.chatId}`, { mode: on ? '' : 'brainstorm' }); await this.reload(); done();
      toast(on ? 'Brainstorming is off' : 'Brainstorming is on: nothing is executed'); }
    catch (e) { toast(e.message, 'error'); }
    return true;
  }

  stop() { api.post(`/api/v1/chats/${this.chatId}/stop`).catch(() => {}); }

  async editLast() {
    if (!this.chatId) return;
    try {
      const r = await api.post(`/api/v1/chats/${this.chatId}/edit-last`);
      if (r.text) { this.input.value = r.text; this.autosize(); this.input.focus(); }
      await this.reload();
    } catch (e) { toast(e.message, 'error'); }
  }

  async startExecution(prompt) {
    const text = h('textarea', { rows: 10 }, prompt);
    const sel = h('select', {}, this.state.backends.filter((b) => b.tools).map((b) => [b.key, b.label])
      .map(([v, t]) => h('option', { value: v }, t)));
    const r = await dialog('Start execution', h('div', {}, h('p', { class: 'muted' }, 'A new chat runs this prompt. Nothing ran yet.'),
      h('label', { class: 'field' }, h('span', {}, 'Prompt'), text), h('label', { class: 'field' }, h('span', {}, 'Agent'), sel)),
    [{ label: 'Cancel' }, { label: 'Start', kind: 'primary', icon: 'run', value: () => 'go' }]);
    if (r !== 'go') return;
    const chat = await api.post(`/api/v1/chats/${this.chatId}/execute`, { prompt: text.value, backend: sel.value });
    this.hooks.openChat(chat.id);
  }

  // files: any type; each one shows a card (uploading → reading → ready, or why it failed)
  async pickFiles() {
    if (bridge()) {
      let picked = [];
      try { picked = JSON.parse(await call('pickFiles') || '[]'); } catch {}
      for (const f of picked) this.addPath(f.path, f.name, f.size);
      return;
    }
    this.fileInput.click();
  }

  addFiles(list) {
    list = [...(list || [])];
    // 0.26: a 3D file opens beside the chat, to be turned, changed and printed
    const models = this.desk ? list.filter((f) => MODEL_FILES.test(f.name)) : [];
    if (models.length) this.desk.importModels(models);
    for (const file of list.filter((f) => !models.includes(f))) {
      const entry = { name: file.name, size: file.size, kind: kindOf(file.name), status: 'uploading', progress: 0, file };
      this.attachments.push(entry);
      entry.promise = upload(file, (fr) => { entry.progress = fr; this.renderAttachments(); })
        .then((meta) => { Object.assign(entry, meta, { status: meta.error ? 'warn' : 'ready' }); })
        .catch((e) => { entry.status = 'error'; entry.error = e.message; })
        .finally(() => this.renderAttachments());
    }
    this.fileInput.value = '';
    this.renderAttachments();
  }

  // a file on the engine's computer (picked in the app window, or a pasted path)
  addPath(path, name = '', size = 0) {
    if (this.desk && MODEL_FILES.test(path) && bridge()) {          // 0.26
      call('readFile', path).then((b64) => { if (!b64) throw new Error('the file could not be read'); this.desk.importModels([new File([Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))], name || String(path).split(/[\\/]/).pop())]); }).catch((e) => toast(e.message, 'error'));
      return;
    }
    const entry = { name: name || String(path).split(/[\\/]/).pop(), size, kind: kindOf(name || path), status: 'reading', path };
    this.attachments.push(entry);
    entry.promise = api.post('/api/v1/files/from-path', { path })
      .then((meta) => { Object.assign(entry, meta, { status: meta.error ? 'warn' : 'ready' }); })
      .catch(async (e) => {
        if (bridge() && e.status === 404) {         // the engine runs elsewhere (a server): send the bytes instead
          try {
            const b64 = await call('readFile', path);
            if (!b64) throw new Error(e.message);
            const bytes = Uint8Array.from(atob(b64), (ch) => ch.charCodeAt(0));
            const meta = await upload(new File([bytes], entry.name), (fr) => { entry.status = 'uploading'; entry.progress = fr; this.renderAttachments(); });
            Object.assign(entry, meta, { status: meta.error ? 'warn' : 'ready' });
            return;
          } catch (err) { entry.error = err.message; }
        } else entry.error = e.message;
        entry.status = 'error';
      })
      .finally(() => this.renderAttachments());
    this.renderAttachments();
  }

  pasteFiles(e) {
    if (!e.clipboardData) return;
    if (e.clipboardData.files.length) { e.preventDefault(); this.addFiles(e.clipboardData.files); return; }
    const path = looksLikePath(e.clipboardData.getData('text'));
    if (path && this.state.settings.attach_paths !== false) { e.preventDefault(); this.addPath(path); }
  }

  openPath(path, name) {
    const lib = String(path || '').match(/[\\/]library[\\/]([^\\/]+)[\\/](.+)$/);
    if (lib) openUrl(`/api/v1/projects/${lib[1]}/library/file?path=${encodeURIComponent(lib[2].replace(/\\/g, '/'))}`, name);
    else toast(path);
  }

  // 0.32: draw on a picture (like on a whiteboard) to show Mona what you mean; the drawn copy is attached
  async drawOnNew() {
    const { pickFiles } = await import('./latex.js');
    const [f] = await pickFiles('image/*');
    if (f) drawOnPicture(f, f.name, (file, text) => this.drawn(file, text));
  }

  async drawOnAttachment(a) {
    let file = a.file;
    if (!file && a.id) {
      try { file = new File([await (await api.request('GET', `/api/v1/files/${a.id}/content`, undefined, { raw: true })).blob()], a.name); } catch (e) { toast(e.message, 'error'); return; }
    }
    if (!file) return;
    drawOnPicture(file, a.name, (drawn, text) => {
      const i = this.attachments.indexOf(a);
      if (i >= 0) this.attachments.splice(i, 1);
      this.drawn(drawn, text);
    });
  }

  async drawOnFile(f, src) {
    try {
      const blob = src && src.url ? await (await api.request('GET', src.url, undefined, { raw: true })).blob() : await (await api.request('GET', `/api/v1/files/${f.id}/content`, undefined, { raw: true })).blob();
      drawOnPicture(new File([blob], f.name), f.name, (drawn, text) => this.drawn(drawn, text));
    } catch (e) { toast(e.message, 'error'); }
  }

  drawn(file, text) {
    this.addFiles([file]);
    if (text) this.prefill(text, true); else if (this.input) this.input.focus();
  }

  async attachScan() {
    const text = await call('scanContext');
    if (text) { this.attachments.push({ name: 'active scan (metadata)', text }); this.renderAttachments(); }
    else toast('No scan is open in the application.');
  }

  renderAttachments() {
    put(this.attachEl, this.attachments.map((a, i) => fileCard(a.text !== undefined && !a.status ? { ...a, kind: 'text', size: a.text.length } : a, {
      status: a.status || 'ready', progress: a.progress, error: a.error,
      meta: a.status === 'error' ? a.error : undefined,
      onOpen: a.id ? () => openFile(a) : null,
      onDraw: /\.(png|jpe?g|webp|gif|bmp|heic|heif|tiff?)$/i.test(a.name || '') && (a.file || a.id) ? () => this.drawOnAttachment(a) : null,
      onRemove: () => { this.attachments.splice(i, 1); this.renderAttachments(); } })));
    this.saveDraft();
  }

  // voice: browser microphone → 16 kHz PCM → the engine transcribes
  async toggleVoice() { if (this.recorder) this.stopVoice(); else this.startVoice(false); }

  async startVoice(hold = true) {
    if (this.recorder) return;
    this.recorder = new Recorder();
    this.recorder.hold = hold;
    try { await this.recorder.start(); } catch (e) { this.recorder = null; toast(e.message, 'error'); return; }
    this.micBtn.classList.add('recording');
    this.micBtn.setAttribute('aria-pressed', 'true');
  }

  async stopVoice() {
    const rec = this.recorder;
    this.recorder = null;
    this.micBtn.classList.remove('recording');
    this.micBtn.setAttribute('aria-pressed', 'false');
    if (!rec) return;
    const pcm = rec.stop();
    if (!pcm.byteLength) return;
    try {
      const r = await api.request('POST', '/api/v1/voice/transcribe?rate=16000', pcm, { type: 'application/octet-stream' });
      if (r.text) { this.input.value = (this.input.value ? this.input.value + ' ' : '') + r.text; this.autosize(); this.input.focus(); }
      else toast('Nothing was recognised.');
    } catch (e) { toast(e.message, 'error'); }
  }

  copyConversation() {
    navigator.clipboard.writeText(this.asMarkdown());
    toast('Conversation copied');
  }

  asMarkdown() {
    return (this.chat.messages || []).filter((m) => m.role !== 'note').map((m) =>
      `## ${m.role === 'user' ? 'You' : (m.model || 'Assistant')}\n\n${m.content}`).join('\n\n');
  }

  exportMarkdown() {
    const blob = new Blob([`# ${this.chat.title || 'Chat'}\n\n` + this.asMarkdown()], { type: 'text/markdown' });
    const a = h('a', { href: URL.createObjectURL(blob), download: (this.chat.title || 'chat').replace(/[^\w.-]+/g, '_') + '.md' });
    document.body.append(a); a.click(); a.remove();
  }
}

function card(kind, ic, title, body, cls = '') {
  return h('div', { class: 'card ' + cls }, h('div', { class: 'card-box ' + kind, role: 'group', 'aria-label': title },
    h('div', { class: 'card-title' }, icon(ic), h('span', {}, title)), body));
}

function stateLabel(s) {
  return { idle: 'Ready', running: 'Working', approval: 'Waiting for you', done: 'Done', error: 'Error', queued: 'Queued',
    interrupted: 'Interrupted' }[s] || s;
}

function sameMessage(a, b) {
  return a.ts === b.ts && a.role === b.role && (a.content || '').length === (b.content || '').length;
}

function repoName(path) { return String(path || '').split(/[\\/]/).pop(); }

function diffView(text) {
  const el = h('div', { class: 'diff' });
  for (const line of String(text || '').split('\n').slice(0, 4000)) {
    const cls = line.startsWith('+') && !line.startsWith('+++') ? 'add' : line.startsWith('-') && !line.startsWith('---') ? 'del'
      : line.startsWith('@@') ? 'hunk' : '';
    el.append(h('div', { class: cls }, line || ' '));
  }
  return el;
}

export function mailPreview(item) {
  const d = item.draft || {};
  return h('div', {}, h('div', { class: 'card-detail' },
    `${item.action}${d.to ? '\nTo: ' + (d.to || []).join(', ') : ''}${d.cc && d.cc.length ? '\nCc: ' + d.cc.join(', ') : ''}` +
    `${d.bcc && d.bcc.length ? '\nBcc: ' + d.bcc.join(', ') : ''}\nSubject: ${d.subject || ''}` +
    `${d.attachments && d.attachments.length ? '\nAttachments: ' + d.attachments.map((a) => a.name || a).join(', ') : ''}` +
    `\n\n${d.body || ''}`));
}

export async function editDraft(item) {
  const d = item.draft || {};
  const to = h('input', { type: 'text', value: (d.to || []).join(', ') });
  const subject = h('input', { type: 'text', value: d.subject || '' });
  const body = h('textarea', { rows: 10 }, d.body || '');
  const r = await dialog('Edit the e-mail', h('div', {}, h('label', { class: 'field' }, h('span', {}, 'To'), to),
    h('label', { class: 'field' }, h('span', {}, 'Subject'), subject), h('label', { class: 'field' }, h('span', {}, 'Text'), body)),
  [{ label: 'Cancel' }, { label: 'Save', kind: 'primary', value: () => 'save' }]);
  if (r === 'save') {
    await api.patch(`/api/v1/outbox/${item.id}`, { to: to.value.split(',').map((s) => s.trim()).filter(Boolean),
      subject: subject.value, body: body.value });
  }
}

function notifyLocal(title) {
  try { if (Notification.permission === 'granted') new Notification('Mona: approval needed', { body: title }); } catch {}
}

// Answered through a subscription (no extra cost): Claude Code, Codex, or any agent
// whose account group is a subscription. API keys bill per token; local models are free.
function subscription(m) {
  const kind = m.connection || '';
  if (kind === 'api' || kind === 'ollama' || m.local) return false;
  return ['claude-code', 'codex'].includes(kind) || ['anthropic', 'openai'].includes(m.group || '');
}

// 0.11: a chat fetched while its run was changing must not overwrite the newer state the live events brought
// (a reply that finished during the fetch stayed "running" and the composer kept its Stop button).
function runEvents(state, chatId) { return (state.runSeq || {})[chatId] || 0; }
// 0.11.1: the chat as it is once no live event came in during the fetch: a reply that arrived meanwhile is in the
// fetched copy, not lost (it vanished until the next reload). Returns [chat, the event count it was fetched at].
async function steadyChat(state, chatId) {
  let chat, seen;
  for (let i = 0; i < 4; i++) {
    seen = runEvents(state, chatId);
    chat = await api.get(`/api/v1/chats/${chatId}`);
    if (runEvents(state, chatId) === seen) break;
  }
  return [chat, seen];
}
export function keepRun(state, chatId, run, seen) {
  if (!run) return;
  const now = state.runs[chatId];
  if (now && runEvents(state, chatId) !== seen) {
    // events arrived meanwhile: everything they keep up to date (state, text, approval and other cards) stays;
    // the fetched copy only fills in what the live state does not have (0.12: an approval card was lost here)
    state.runs[chatId] = { ...run, ...now };
    return;
  }
  state.runs[chatId] = run;
}

// 0.18: requests to Mona's documents and to linked applications (SPM Studio) show as a short note, not as JSON
const REQUEST_BLOCK = /<(mona-doc|spm-doc|spm-app)>\s*(\{[\s\S]*?\})\s*<\/\1>/g;
export function requestNotes(text) {
  return String(text || '').replace(REQUEST_BLOCK, (all, tag, json) => {
    let d = {};
    try { d = JSON.parse(json); } catch { return all; }
    const linked = linkedApps().find((a) => a.id === tag.replace(/-app$/, '') + '-studio') || linkedApps()[0];
    const app = tag.endsWith('-app') ? ((linked && linked.name) || 'Linked application') : ({ latex: 'LaTeX', slides: 'Slides' }[d.app] || 'Documents');
    const what = String(d.action || d.request || '').replace(/_/g, ' ');
    const detail = d.path || d.title || d.name || d.script || '';
    return `\n*${app}: ${what}${detail ? ' ' + String(detail).replace(/[*_`]/g, '') : ''}*\n`;
  });
}

function shortTokens(n) { return n >= 1000000 ? (n / 1000000).toFixed(1) + 'M' : n >= 1000 ? Math.round(n / 1000) + 'k' : String(n); }
