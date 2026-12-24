// The message box's three choices, each a clean pill that opens a short list (0.24):
//   Model   the AI that answers (Claude Code, Codex, an API account, a local model) and, for the agents, its version
//           (Opus, Sonnet, Haiku … or one typed by hand). Mona never chooses a model by itself.
//   Effort  how hard the model thinks (low … max); "Default" keeps the model's own setting.
//   Agents  the specialists who work on the request (Searcher, Writer, Reviewer …), each with its mark. None picked
//           means all of them: the model decides which ones help, and may combine several.
import { h, icon, popover, toast } from './ui.js';
import { providerIcon } from './usage.js';

const KIND_ICONS = { 'claude-code': 'code', codex: 'code', ollama: 'laptop', api: 'cloud', fake: 'ai' };
const SECTIONS = [['agents', 'Agents with tools'], ['cloud', 'Cloud models'], ['local', 'Local models'], ['other', 'Other']];

// versions an agent offers by name (always current: the agent maps them to its newest model)
export const VERSIONS = {
  'claude-code': [['', 'Default', "Claude Code's own default model"], ['opus', 'Opus', 'Most capable, for hard work'],
    ['sonnet', 'Sonnet', 'Fast and strong, for most work'], ['haiku', 'Haiku', 'Quickest, for simple tasks']],
  codex: [['', 'Default', "Codex's own default model"]],
};
const EFFORTS = {
  'claude-code': ['low', 'medium', 'high', 'xhigh', 'max'],
  codex: ['minimal', 'low', 'medium', 'high', 'xhigh'],
  api: ['minimal', 'low', 'medium', 'high'],
};
export const EFFORT_LABELS = { '': 'Default', minimal: 'Minimal', low: 'Low', medium: 'Medium', high: 'High', xhigh: 'Extra high', max: 'Max' };
const EFFORT_TIPS = { '': "The model's own setting", minimal: 'Answers almost at once', low: 'Quick, few tokens', medium: 'Balanced',
  high: 'Thinks carefully', xhigh: 'Thinks longer', max: 'Everything it has (slowest)' };

function groupOf(b) {
  if (b.kind === 'claude-code') return 'anthropic';
  if (b.kind === 'codex') return 'openai';
  return b.group || '';
}

function describe(b) {
  const section = b.section || (b.tools ? 'agents' : b.group === 'local' ? 'local' : 'cloud');
  const short = b.short || (b.kind === 'ollama' ? String(b.model || b.label).replace(':', ' ') : b.label);
  const local = b.group === 'local' || b.kind === 'ollama';
  return { key: b.key, kind: b.kind, label: b.label, short, section, tip: b.description || b.note || '',
    icon: KIND_ICONS[b.kind] || (b.tools ? 'ai' : local ? 'laptop' : 'cloud'), local, ready: b.ready !== false,
    readyNote: b.ready_note || '', group: groupOf(b), provider: (b.connection && b.connection.provider) || b.provider || '',
    model: b.model || '' };
}

function markOf(it) {
  if (it.local || !it.group) return icon(it.icon);
  return providerIcon(it.group, it.provider, false);
}

export function effortsFor(kind) {
  if (kind === 'claude-code' || kind === 'codex') return EFFORTS[kind];
  if (kind === 'api') return EFFORTS.api;
  return [];
}

function versionLabel(kind, model) {
  const known = (VERSIONS[kind] || []).find(([v]) => v === model);
  return known ? known[1] : model;
}

function keyNav(list, selector) {
  list.addEventListener('keydown', (e) => {
    const all = [...list.querySelectorAll(selector)];
    const i = all.indexOf(document.activeElement);
    if (e.key === 'ArrowDown') { all[(i + 1) % all.length].focus(); e.preventDefault(); }
    if (e.key === 'ArrowUp') { all[(i - 1 + all.length) % all.length].focus(); e.preventDefault(); }
  });
}

// ---------------------------------------------------------------- model (+ version)
export class ModelPicker {
  // onchange({backend, model}); options: { recent(kind) → [models typed by hand], remember(kind, model),
  // openSettings() }
  constructor(onchange, options = {}) {
    this.onchange = onchange;
    this.options = options;
    this.items = [];
    this.current = '';
    this.model = '';
    this.el = h('button', { class: 'model-pill', type: 'button', 'aria-haspopup': 'listbox', 'aria-label': 'Model for this chat' });
    this.el.addEventListener('click', () => this.open());
    this.el.addEventListener('keydown', (e) => { if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); this.open(); } });
  }

  get value() { return this.current; }
  set value(v) { this.current = v || ''; this.render(); }
  get kind() { const it = this.items.find((i) => i.key === this.current); return it ? it.kind : ''; }

  set(backends, current, model = '') {
    this.items = backends.map(describe);
    const order = { agents: 1, cloud: 2, local: 3, other: 4 };
    this.items.sort((a, b) => order[a.section] - order[b.section]);
    this.current = current || '';
    this.model = model || '';
    if (!this.current || !this.items.some((i) => i.key === this.current)) {
      if (this.current) {
        this.items.push({ key: this.current, kind: '', label: this.current + ' (not available)', short: this.current, section: 'other',
          icon: 'warning', tip: 'Not available on this computer now: pick another model', model: '', ready: false });
      } else {
        // a chat without a model: the first signed-in agent (what the engine uses too)
        const first = this.items.find((i) => i.section === 'agents' && i.ready) || this.items.find((i) => i.ready) || this.items[0];
        this.current = first ? first.key : '';
      }
    }
    this.render();
  }

  render() {
    const it = this.items.find((i) => i.key === this.current);
    if (!it) { this.el.replaceChildren(icon('warning'), h('span', { class: 'pill-text' }, 'No model')); this.el.title = 'No model is set up yet: Settings › AI accounts'; return; }
    const version = this.model && VERSIONS[it.kind] !== undefined ? versionLabel(it.kind, this.model) : '';
    this.el.replaceChildren(markOf(it), h('span', { class: 'pill-text' }, it.short + (version ? ' · ' + version : '')), icon('chevron-down', 'pill-caret'));
    this.el.title = `${it.label}${version ? ' · ' + version : ''}${it.model && !it.label.includes(it.model) ? ' · ' + it.model : ''}\n${it.tip}\nModel (Ctrl+Shift+M)`;
  }

  open() {
    const rows = [];
    if (!this.items.length) {
      rows.push(h('p', { class: 'picker-empty muted' }, 'No model is set up yet.'));
    }
    for (const [sec, title] of SECTIONS) {
      const items = this.items.filter((i) => i.section === sec);
      if (!items.length) continue;
      rows.push(h('div', { class: 'picker-section', role: 'presentation' }, title));
      for (const it of items) {
        const here = it.key === this.current;
        const versions = VERSIONS[it.kind];
        const row = h('button', { class: 'picker-row' + (here ? ' current' : '') + (it.ready ? '' : ' not-ready'), type: 'button', role: 'option',
          'aria-selected': String(here), 'data-key': it.key, title: it.ready ? it.label : (it.readyNote || 'Not signed in') },
        h('span', { class: 'picker-mark' }, markOf(it)),
        h('span', { class: 'picker-text' }, h('span', { class: 'picker-name' }, it.label),
          h('small', {}, it.ready ? it.tip : (it.readyNote || 'Not signed in: Settings › AI accounts'))),
        here && !versions ? icon('check', 'check') : h('span', { class: 'check-space' }));
        row.addEventListener('click', () => { pop.close(); this.choose(it.key, here ? this.model : ''); });
        rows.push(row);
        if (versions) {
          // the agent's versions, right under it
          const recent = (this.options.recent ? this.options.recent(it.kind) : []).filter((m) => !versions.some(([v]) => v === m));
          const chips = versions.concat(recent.map((m) => [m, m, 'A model you typed'])).map(([v, label, tip]) => {
            const on = here && (this.model || '') === v;
            const c = h('button', { class: 'version-chip' + (on ? ' on' : ''), type: 'button', role: 'option', 'aria-selected': String(on),
              'data-version': v, title: tip }, label);
            c.addEventListener('click', (e) => { e.stopPropagation(); pop.close(); this.choose(it.key, v); });
            return c;
          });
          const other = h('button', { class: 'version-chip other', type: 'button', title: 'Type the name of a model this agent offers' }, icon('plus'), 'Other');
          other.addEventListener('click', (e) => {
            e.stopPropagation();
            const input = h('input', { type: 'text', class: 'version-input', placeholder: it.kind === 'codex' ? 'e.g. gpt-5-codex' : 'e.g. claude-opus-4-1',
              'aria-label': 'Model name', value: here && this.model && !versions.some(([v]) => v === this.model) ? this.model : '' });
            input.addEventListener('keydown', (ev) => {
              if (ev.key === 'Enter') {
                const name = input.value.trim();
                if (!/^[A-Za-z0-9._\-[\]:/]{1,80}$/.test(name)) { toast('Letters, digits, dots, dashes and slashes only', 'error'); return; }
                if (this.options.remember) this.options.remember(it.kind, name);
                pop.close(); this.choose(it.key, name);
              }
              ev.stopPropagation();
            });
            other.replaceWith(input);
            input.focus();
          });
          rows.push(h('div', { class: 'version-row', role: 'group', 'aria-label': `${it.label} version` }, chips, other));
        }
      }
    }
    if (this.options.openSettings) {
      const more = h('button', { class: 'picker-link', type: 'button' }, icon('settings'), h('span', {}, 'Accounts and models'));
      more.addEventListener('click', () => { pop.close(); this.options.openSettings(); });
      rows.push(more);
    }
    const list = h('div', { class: 'picker', role: 'listbox', 'aria-label': 'Models' }, rows);
    const pop = popover(this.el, list, { label: 'Model for this chat', above: true, role: 'presentation' });
    pop.classList.add('picker-pop');
    keyNav(list, '.picker-row, .version-chip');
    const first = list.querySelector('.version-chip.on') || list.querySelector('.picker-row.current') || list.querySelector('.picker-row');
    if (first) first.focus();
    pop.place();
  }

  choose(key, model = '') {
    this.current = key;
    this.model = model || '';
    this.render();
    if (this.onchange) this.onchange({ backend: key, model: this.model });
    this.el.focus();
  }
}

// ---------------------------------------------------------------- effort
export class EffortPicker {
  constructor(onchange) {
    this.onchange = onchange;
    this.kind = '';
    this.current = '';
    this.el = h('button', { class: 'model-pill effort-pill', type: 'button', 'aria-haspopup': 'listbox', 'aria-label': 'Effort' });
    this.el.addEventListener('click', () => this.open());
  }

  set(kind, current) {
    this.kind = kind || '';
    const options = effortsFor(this.kind);
    this.current = options.includes(current) ? current : '';
    this.el.hidden = !options.length;
    this.render();
  }

  get value() { return this.current; }

  render() {
    const level = ['', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'].indexOf(this.current);
    this.el.replaceChildren(effortMeter(level), h('span', { class: 'pill-text' }, EFFORT_LABELS[this.current] || 'Default'));
    this.el.classList.toggle('chosen', !!this.current);
    this.el.title = `Effort: ${EFFORT_LABELS[this.current] || 'Default'} — ${EFFORT_TIPS[this.current] || ''}`;
  }

  open() {
    const options = [''].concat(effortsFor(this.kind));
    const rows = [h('div', { class: 'picker-section' }, 'Effort')].concat(options.map((e) => {
      const here = e === this.current;
      const row = h('button', { class: 'picker-row' + (here ? ' current' : ''), type: 'button', role: 'option', 'aria-selected': String(here) },
        h('span', { class: 'picker-mark' }, effortMeter(['', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'].indexOf(e))),
        h('span', { class: 'picker-text' }, h('span', { class: 'picker-name' }, EFFORT_LABELS[e]), h('small', {}, EFFORT_TIPS[e])),
        here ? icon('check', 'check') : h('span', { class: 'check-space' }));
      row.addEventListener('click', () => { pop.close(); this.current = e; this.render(); if (this.onchange) this.onchange(e); this.el.focus(); });
      return row;
    }));
    const list = h('div', { class: 'picker', role: 'listbox', 'aria-label': 'Effort' }, rows);
    const pop = popover(this.el, list, { label: 'Effort', above: true, role: 'presentation' });
    pop.classList.add('picker-pop');
    keyNav(list, '.picker-row');
    const first = list.querySelector('.picker-row.current');
    if (first) first.focus();
    pop.place();
  }
}

// four little bars, filled up to the level (0 = default: outlined)
function effortMeter(level) {
  const bars = [0, 1, 2, 3].map((i) => {
    const on = level > 0 && (level >= 6 ? 4 : Math.ceil(level * 4 / 6)) > i;
    return `<rect x="${3 + i * 5}" y="${16 - i * 3.5}" width="3" height="${4 + i * 3.5}" rx="1" ${on ? 'fill="currentColor"' : 'fill="none" stroke="currentColor" stroke-width="1.2"'}/>`;
  }).join('');
  return h('span', { class: 'icon effort-meter', 'aria-hidden': 'true', html: `<svg viewBox="0 0 24 24">${bars}</svg>` });
}

// ---------------------------------------------------------------- agents
export function agentMark(a, cls = '') {
  return h('span', { class: 'agent-mark ' + cls, title: a ? a.name : 'All agents', 'aria-hidden': 'true' },
    icon(a ? 'agent-' + (a.mark || 'custom') : 'users'));
}

export class AgentsPicker {
  // agents() → the list; onchange([ids]); openAgents() → the Agents page
  constructor(onchange, options = {}) {
    this.onchange = onchange;
    this.options = options;
    this.current = [];
    this.el = h('button', { class: 'model-pill agents-pill', type: 'button', 'aria-haspopup': 'listbox', 'aria-label': 'Agents' });
    this.el.addEventListener('click', () => this.open());
  }

  get value() { return this.current.slice(); }
  agents() { return (this.options.agents && this.options.agents()) || []; }

  set(ids) {
    const known = new Set(this.agents().map((a) => a.id));
    this.current = (ids || []).filter((i) => known.has(i));
    this.render();
  }

  render() {
    const all = this.agents();
    const picked = this.current.map((id) => all.find((a) => a.id === id)).filter(Boolean);
    if (!picked.length) {
      this.el.replaceChildren(agentMark(null), h('span', { class: 'pill-text' }, 'Agents'));
      this.el.title = 'Agents: all — the model decides which ones help (click to choose)';
      this.el.classList.remove('picked');
      return;
    }
    const marks = h('span', { class: 'agent-stack' }, picked.slice(0, 3).map((a) => agentMark(a)));
    this.el.replaceChildren(marks, h('span', { class: 'pill-text' }, picked.length === 1 ? picked[0].name : `${picked.length} agents`));
    this.el.title = 'Agents for this chat: ' + picked.map((a) => a.name).join(', ');
    this.el.classList.add('picked');
  }

  open() {
    const all = this.agents();
    const rows = [];
    const allRow = h('button', { class: 'picker-row' + (this.current.length ? '' : ' current'), type: 'button', role: 'option', 'aria-selected': String(!this.current.length) },
      h('span', { class: 'picker-mark' }, agentMark(null)),
      h('span', { class: 'picker-text' }, h('span', { class: 'picker-name' }, 'All agents'),
        h('small', {}, 'The model decides which ones help — one, several, or none for a simple answer')),
      !this.current.length ? icon('check', 'check') : h('span', { class: 'check-space' }));
    allRow.addEventListener('click', () => { this.current = []; this.changed(); refresh(); });
    rows.push(allRow, h('div', { class: 'picker-section' }, 'Or pick the ones that work on it'));
    const agentRows = all.map((a) => {
      const row = h('button', { class: 'picker-row agent-row', type: 'button', role: 'option', 'data-agent': a.id },
        h('span', { class: 'picker-mark' }, agentMark(a)),
        h('span', { class: 'picker-text' }, h('span', { class: 'picker-name' }, a.name), h('small', {}, a.description || '')),
        h('span', { class: 'agent-tick' }));
      row.addEventListener('click', () => {
        this.current = this.current.includes(a.id) ? this.current.filter((x) => x !== a.id) : this.current.concat(a.id);
        this.changed(); refresh();
      });
      return row;
    });
    rows.push(...agentRows);
    if (!all.length) rows.push(h('p', { class: 'picker-empty muted' }, 'No agent yet.'));
    const manage = h('button', { class: 'picker-link', type: 'button' }, icon('users'), h('span', {}, 'Manage and add agents'));
    manage.addEventListener('click', () => { pop.close(); if (this.options.openAgents) this.options.openAgents(); });
    rows.push(h('p', { class: 'picker-hint muted' }, 'Tip: write @reviewer, @searcher … in a message to ask one agent for that message only.'), manage);
    const list = h('div', { class: 'picker agents-picker', role: 'listbox', 'aria-multiselectable': 'true', 'aria-label': 'Agents' }, rows);
    const pop = popover(this.el, list, { label: 'Agents', above: true, role: 'presentation' });
    pop.classList.add('picker-pop');
    keyNav(list, '.picker-row');
    const refresh = () => {
      allRow.classList.toggle('current', !this.current.length);
      allRow.setAttribute('aria-selected', String(!this.current.length));
      allRow.lastChild.replaceWith(!this.current.length ? icon('check', 'check') : h('span', { class: 'check-space' }));
      agentRows.forEach((row) => {
        const on = this.current.includes(row.dataset.agent);
        row.classList.toggle('current', on);
        row.setAttribute('aria-selected', String(on));
        row.querySelector('.agent-tick').replaceChildren(on ? icon('check', 'check') : '');
      });
    };
    refresh();
    (list.querySelector('.picker-row.current') || allRow).focus();
    pop.place();
  }

  changed() { this.render(); if (this.onchange) this.onchange(this.value); }
}

// "@claude", "@codex", "@local": hand this message to another AI; "@reviewer" … ask one agent (autocomplete).
// 0.12: "/" commands too (the list comes from the engine: GET /api/v1/commands).
export const MENTIONS = [['@claude', 'Send this message to Claude Code'], ['@codex', 'Send this message to Codex'],
  ['@local', 'Send this message to a local model']];
let AGENT_MENTIONS = [];
export function setAgentMentions(agents) {
  AGENT_MENTIONS = (agents || []).map((a) => ['@' + a.id, `Ask the ${a.name} agent for this message`]);
}

let COMMANDS = [];
export function setCommands(list) { COMMANDS = (list || []).map((c) => [c.name, c.description, c.args || '', c.group || '']); }
export function commandList() { return COMMANDS; }

export function mentionPrefix(textarea) {
  const before = textarea.value.slice(0, textarea.selectionStart);
  const c = before.match(/^\s*(\/[\w-]{0,15})$/);               // a command: only at the start of the message
  if (c) return c[1];
  const m = before.match(/(?:^|\s)(@[\w-]{0,40})$/);
  return m ? m[1] : '';
}

export function mentionMenu(textarea, onpick) {
  const prefix = mentionPrefix(textarea).toLowerCase();
  document.querySelectorAll('.mention-pop').forEach((p) => p.close ? p.close() : p.remove());
  if (!prefix) return null;
  const isCommand = prefix.startsWith('/');
  const found = isCommand ? COMMANDS.filter(([m]) => m.startsWith(prefix)).slice(0, 12)
    : AGENT_MENTIONS.concat(MENTIONS).filter(([m]) => m.startsWith(prefix)).slice(0, 12);
  if (!found.length) return null;
  const label = isCommand ? 'Commands' : 'Ask an agent or another AI';
  const list = h('div', { class: 'picker' + (isCommand ? ' command-list' : ''), role: 'listbox', 'aria-label': label },
    found.map(([m, d, args], i) => {
      const agent = !isCommand && AGENT_MENTIONS.some(([x]) => x === m);
      const row = h('button', { class: 'picker-row' + (i === 0 ? ' current' : ''), type: 'button', role: 'option', 'data-mention': m },
        isCommand ? icon('prompt') : agent ? icon('users') : icon('chat'), h('span', { class: 'picker-text' },
          h('span', { class: 'picker-name' }, m, args ? h('span', { class: 'cmd-args' }, ' ' + args) : null), h('small', {}, d)));
      row.addEventListener('mousedown', (e) => { e.preventDefault(); insert(m); });
      return row;
    }));
  const pop = popover(textarea, list, { label, above: true, role: 'presentation' });
  pop.classList.add('mention-pop');
  textarea.focus();
  function insert(m) {
    const start = textarea.selectionStart - prefix.length;
    textarea.value = textarea.value.slice(0, start) + m + ' ' + textarea.value.slice(textarea.selectionStart);
    textarea.selectionStart = textarea.selectionEnd = start + m.length + 1;
    pop.close();
    textarea.focus();
    if (onpick) onpick(m);
  }
  pop.pick = () => { const cur = list.querySelector('.picker-row.current'); if (cur) insert(cur.dataset.mention); };
  pop.move = (step) => {
    const rows = [...list.querySelectorAll('.picker-row')];
    const i = rows.findIndex((r) => r.classList.contains('current'));
    rows.forEach((r) => r.classList.remove('current'));
    rows[(i + step + rows.length) % rows.length].classList.add('current');
  };
  return pop;
}
