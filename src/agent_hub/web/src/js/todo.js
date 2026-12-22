// To-do: lists, Today / Upcoming / Overdue / Completed, quick add ("call Bob friday 10am #admin !high"),
// priority, deadline, repeat, subtasks, notes, tags, search. A task with a deadline also shows in the calendar.
import { api } from './api.js';
import { h, icon, button, clear, toast, dialog, confirmDialog, promptDialog, put } from './ui.js';
import { openLinkedNote } from './notes.js';
import { photoMenu } from './capture.js';

const PRIO = ['', 'low', 'medium', 'high'];

export class TodoView {
  constructor(state, hooks) {
    this.state = state;
    this.hooks = hooks;
    this.current = 'today';
    this.query = '';
  }

  async mount(container) {
    this.listsEl = h('nav', { class: 'todo-lists', 'aria-label': 'Lists' });
    this.quick = h('input', { type: 'text', placeholder: 'Add a task — e.g. "call Bob friday 10am #admin !high"',
      'aria-label': 'Quick add', onkeydown: (e) => { if (e.key === 'Enter') this.add(); } });
    this.search = h('input', { type: 'search', placeholder: 'Search', 'aria-label': 'Search tasks',
      oninput: (e) => { this.query = e.target.value; this.renderTasks(); } });
    this.tasksEl = h('div', { role: 'list' });
    this.titleEl = h('h1', {});
    container.append(h('div', { class: 'chat' }, h('div', { class: 'topbar' }, this.hooks.menuButton(),
      h('div', { class: 'titles' }, this.titleEl), h('div', { style: { width: '220px' }, class: 'hide-phone' }, this.search)),
    h('div', { class: 'todo', style: { flex: 1, minHeight: 0 } }, this.listsEl,
      h('div', { class: 'todo-main' }, h('div', { class: 'row todo-quick' }, h('div', { style: { flex: 1 } }, this.quick),
        // 0.23: a photo of a handwritten list becomes tasks (the photo is not kept)
        this.scanBtn = button('Photo of a list', { icon: 'camera', iconOnly: true, kind: 'ghost', title: 'Take a photo of a handwritten to-do list: its tasks are added here', onclick: () => this.scan(this.scanBtn) }),
        button('Add', { kind: 'primary', icon: 'plus', onclick: () => this.add() })), this.tasksEl)),
    h('button', { class: 'fab only-phone', type: 'button', 'aria-label': 'New task', onclick: () => { this.quick.focus(); this.quick.scrollIntoView({ block: 'center' }); } }, icon('plus'))));
    await this.refresh();
  }

  onEvent(e) { if (e.type === 'organizer.changed' && this.state.view === 'todo') this.refresh(); }

  onKey(e) {
    if (e.target.matches('input, textarea, select') || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === 'n') { e.preventDefault(); this.quick.focus(); }
  }

  async refresh() {
    if (!this.listsEl) return;
    try { this.meta = await api.get('/api/v1/todo/lists'); } catch (e) { toast(e.message, 'error'); return; }
    this.state.todoCounts = this.meta.counts;
    this.renderLists();
    await this.renderTasks();
  }

  renderLists() {
    const c = this.meta.counts || {};
    const item = (key, label, ic, count, color) => h('button', { class: 'nav-item' + (this.current === key ? ' active' : ''), type: 'button',
      onclick: () => { this.current = key; this.renderLists(); this.renderTasks(); } },
    color ? h('span', { class: 'dot', style: { background: color } }) : icon(ic), h('span', {}, label), count ? h('span', { class: 'count' }, count) : null);
    put(this.listsEl, 
      item('today', 'Today', 'today', c.today), item('upcoming', 'Upcoming', 'upcoming', c.upcoming),
      item('overdue', 'Overdue', 'overdue', c.overdue), item('open', 'All open', 'checklist'), item('completed', 'Completed', 'circle-check'),
      h('div', { class: 'side-section' }, 'Lists', button('New list', { icon: 'plus', iconOnly: true, kind: 'ghost small', onclick: async () => {
        const name = await promptDialog('New list', 'Name');
        if (name) { await api.post('/api/v1/todo/lists', { name }); this.refresh(); }
      } })),
      (this.meta.lists || []).map((l) => item('list:' + l.id, l.name, l.icon || 'list', '', l.color)));
    const names = { today: 'Today', upcoming: 'Upcoming', overdue: 'Overdue', open: 'All open', completed: 'Completed' };
    const list = (this.meta.lists || []).find((l) => 'list:' + l.id === this.current);
    this.titleEl.textContent = names[this.current] || (list ? list.name : 'To-do');
  }

  async renderTasks() {
    let tasks = [];
    try { tasks = (await api.get(`/api/v1/todo/tasks?view=${encodeURIComponent(this.current)}&q=${encodeURIComponent(this.query)}`)).tasks; }
    catch (e) { toast(e.message, 'error'); }
    clear(this.tasksEl);
    if (!tasks.length) this.tasksEl.append(h('div', { class: 'todo-empty' }, h('img', { class: 'mona-mascot', src: 'img/mona-mascot.svg', alt: '', width: 56, height: 56 }),
      h('p', { class: 'muted' }, this.current === 'today' ? 'Nothing left for today.' : 'Nothing here.')));
    // 0.11: Upcoming and All open are grouped by day, so a long list reads like a plan
    const grouped = ['upcoming', 'open'].includes(this.current) || this.current.startsWith('list:');
    let last = null;
    for (const t of tasks) {
      if (grouped) {
        const key = t.due ? t.due.slice(0, 10) : '';
        if (key !== last) {
          const label = !key ? 'No date' : new Date(key + 'T12:00:00').toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' });
          this.tasksEl.append(h('div', { class: 'todo-day' }, label));
          last = key;
        }
      }
      this.tasksEl.append(this.taskRow(t));
    }
  }

  taskRow(t) {
    const due = t.due ? new Date(t.due.length <= 10 ? t.due + 'T23:59:00' : t.due) : null;
    const over = due && !t.done && due < new Date();
    const subs = t.subtasks || [];
    return h('div', { class: 'task' + (t.done ? ' done' : ''), role: 'listitem' },
      h('button', { class: 'check', type: 'button', 'aria-label': t.done ? 'Mark as not done' : 'Mark as done',
        onclick: async () => { await api.patch(`/api/v1/todo/tasks/${t.id}`, { done: !t.done }); this.refresh(); } },
      icon(t.done ? 'circle-check' : 'circle')),
      h('div', { class: 'grow', tabindex: 0, role: 'button', onclick: () => this.edit(t), onkeydown: (e) => { if (e.key === 'Enter') this.edit(t); } },
        h('div', { class: 'title' }, t.title),
        h('div', { class: 'info' },
          t.priority ? h('span', { class: 'prio-' + PRIO[t.priority] }, icon('flag'), PRIO[t.priority]) : null,
          due ? h('span', { class: over ? 'over' : '' }, icon('clock'), t.due.length <= 10 ? due.toLocaleDateString() : due.toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })) : null,
          t.rrule ? h('span', {}, icon('repeat'), 'repeats') : null,
          subs.length ? h('span', {}, icon('checklist'), `${subs.filter((s) => s.done).length}/${subs.length}`) : null,
          (t.tags || []).map((g) => h('span', {}, '#' + g)))));
  }

  async add() {
    const text = this.quick.value.trim();
    if (!text) return;
    const list = this.current.startsWith('list:') ? this.current.slice(5) : '';
    try {
      const task = await api.post('/api/v1/todo/quick', { text, list });
      this.quick.value = '';
      toast(`Added “${task.title}”${task.due ? ' · due ' + task.due.replace('T', ' ') : ''}`);
      this.refresh();
    }
    catch (e) { toast(e.message, 'error'); }
  }

  // ------------------------------------------------------------------ 0.23: a photo of a handwritten list
  scan(anchor) {
    photoMenu(anchor, [{ label: 'Photo of a handwritten list', kind: 'todo', icon: 'camera', run: (r) => this.reviewScan(r) }]);
  }

  async reviewScan(r, from = 'photo') {
    const lists = this.meta.lists || [];
    const here = this.current.startsWith('list:') ? this.current.slice(5) : '';
    const target = h('select', { 'aria-label': 'Add to the list' },
      lists.map((l) => h('option', { value: l.id, selected: l.id === here }, l.name)),
      r.list && !lists.some((l) => l.name.toLowerCase() === r.list.toLowerCase()) ? h('option', { value: 'new' }, `New list: ${r.list}`) : null);
    // the heading written on the paper picks the list, unless a list is open here
    if (r.list && !here) { const same = lists.find((l) => l.name.toLowerCase() === r.list.toLowerCase()); target.value = same ? same.id : 'new'; }
    const rows = r.tasks.map((t) => {
      const keep = h('input', { type: 'checkbox', checked: true, 'aria-label': 'Add this task' });
      const title = h('input', { type: 'text', value: t.title, 'aria-label': 'Task' });
      const extra = [t.done ? 'ticked: added as done' : '', t.due ? 'due ' + t.due.replace('T', ' ') : '', t.priority ? '!'.repeat(t.priority) : '',
        t.subtasks.length ? `${t.subtasks.length} subtask${t.subtasks.length > 1 ? 's' : ''}` : ''].filter(Boolean).join(' · ');
      return { t, keep, title, el: h('div', { class: 'scan-task' }, keep, h('div', { class: 'grow' }, title, extra ? h('small', { class: 'muted' }, extra) : null,
        t.subtasks.length ? h('ul', { class: 'small-text' }, t.subtasks.map((s) => h('li', {}, s))) : null)) };
    });
    const answer = await dialog(`${r.tasks.length} task${r.tasks.length > 1 ? 's' : ''} read from the ${from}`, h('div', { class: 'form' },
      h('p', { class: 'muted small-text' }, 'Untick what should not be added and correct the wording; [?] marks a word that could not be read.' + (from === 'photo' ? ' The photo itself was not kept.' : '')),
      h('label', { class: 'field' }, h('span', {}, 'Add to'), target), h('div', { class: 'scan-tasks' }, rows.map((x) => x.el))),
    [{ label: 'Discard' }, { label: 'Add the tasks', kind: 'primary', value: () => 'ok' }]);
    if (answer !== 'ok') return;
    let list = target.value;
    try {
      if (list === 'new') list = (await api.post('/api/v1/todo/lists', { name: r.list })).id;
      let n = 0;
      for (const x of rows) {
        if (!x.keep.checked || !x.title.value.trim()) continue;
        await api.post('/api/v1/todo/tasks', { title: x.title.value.trim(), list, due: x.t.due, priority: x.t.priority, notes: x.t.notes, done: x.t.done,
          subtasks: x.t.subtasks.map((s) => ({ title: s, done: false })) });
        n += 1;
      }
      toast(n ? `${n} task${n > 1 ? 's' : ''} added` : 'Nothing was added');
      this.current = 'list:' + list;
      this.refresh();
    } catch (e) { toast(e.message, 'error'); }
  }

  async edit(t) {
    const title = h('input', { type: 'text', value: t.title, placeholder: 'Task name', 'aria-label': 'Task name' });
    const due = h('input', { type: 'datetime-local', value: t.due ? (t.due.length <= 10 ? t.due + 'T09:00' : t.due.slice(0, 16)) : '' });
    const dateOnly = h('input', { type: 'checkbox', checked: t.due && t.due.length <= 10 });
    const prio = h('select', {}, [['0', 'None'], ['1', 'Low'], ['2', 'Medium'], ['3', 'High']].map(([v, l]) =>
      h('option', { value: v, selected: Number(v) === t.priority }, l)));
    const list = h('select', {}, (this.meta.lists || []).map((l) => h('option', { value: l.id, selected: l.id === t.list }, l.name)));
    const tags = h('input', { type: 'text', value: (t.tags || []).join(', ') });
    const notes = h('textarea', { rows: 4 }, t.notes || '');
    const subs = (t.subtasks || []).map((s) => ({ ...s }));
    const subsEl = h('div', {});
    const renderSubs = () => put(subsEl, subs.map((s, i) => h('div', { class: 'row' },
      h('input', { type: 'checkbox', checked: s.done, 'aria-label': 'Done', onchange: (e) => { s.done = e.target.checked; } }),
      h('input', { type: 'text', value: s.title, style: { flex: 1 }, oninput: (e) => { s.title = e.target.value; } }),
      button('Remove', { icon: 'close', iconOnly: true, kind: 'ghost small', onclick: () => { subs.splice(i, 1); renderSubs(); } }))),
    button('Add a subtask', { icon: 'plus', kind: 'small', onclick: () => { subs.push({ title: '', done: false }); renderSubs(); } }));
    renderSubs();
    const r = await dialog('Task', h('div', {}, h('label', { class: 'field' }, h('span', {}, 'Title'), title),
      h('div', { class: 'row' }, h('label', { class: 'field', style: { flex: 1 } }, h('span', {}, 'Deadline'), due),
        h('label', { class: 'toggle' }, dateOnly, h('span', { class: 'switch' }), h('span', {}, 'Date only'))),
      h('div', { class: 'row' }, h('label', { class: 'field', style: { flex: 1 } }, h('span', {}, 'Priority'), prio),
        h('label', { class: 'field', style: { flex: 1 } }, h('span', {}, 'List'), list)),
      h('label', { class: 'field' }, h('span', {}, 'Tags'), tags), h('div', { class: 'field' }, h('span', {}, 'Subtasks'), subsEl),
      h('label', { class: 'field' }, h('span', {}, 'Notes'), notes)),
    [{ label: 'Delete', kind: 'danger', value: () => 'delete' }, { label: 'Note', value: () => 'note' }, { label: 'Cancel' },
      { label: 'Save', kind: 'primary', value: () => 'save' }]);
    if (r === 'note') { await openLinkedNote('task', t.id, t.title); return; }    // 0.11: a note for this task
    try {
      if (r === 'save') {
        await api.patch(`/api/v1/todo/tasks/${t.id}`, { title: title.value, priority: Number(prio.value), list: list.value,
          due: due.value ? (dateOnly.checked ? due.value.slice(0, 10) : due.value) : '', notes: notes.value,
          tags: tags.value.split(',').map((x) => x.trim()).filter(Boolean), subtasks: subs.filter((s) => s.title.trim()) });
      } else if (r === 'delete') {
        if (!await confirmDialog('Delete task', `Delete “${t.title}”?`, 'Delete', 'danger solid')) return;
        await api.del(`/api/v1/todo/tasks/${t.id}`);
      } else return;
      this.refresh();
    } catch (e) { toast(e.message, 'error'); }
  }
}
