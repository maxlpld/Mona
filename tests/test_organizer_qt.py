"""Qt (offscreen): sidebar, full-access button, usage rings, calendar / to-do / mail views and cards, tools
requested in a reply, reminders notifier."""
import datetime as dt
import json
import time

import pytest

pytest.importorskip('PySide6')
from test_qt import FAKE, hub, pump, qt  # noqa: F401,E402  (shared fixtures)


def test_sidebar_sections_and_project_menu(qt, hub):
    from agent_hub.ui.window import HubWindow
    from agent_hub.ui.sidebar import ADD, COLOR, COUNT, WHEN
    w = HubWindow(hub)
    w.resize(1200, 800)
    w.show()
    pid = hub.store.add_project('SPM Studio app (patches & releases) with a long name')['id']
    w.hub.new_chat(project=pid)
    w.hub.new_chat()
    w.hub.fill_list()
    tops = [w.hub.tree.topLevelItem(i) for i in range(w.hub.tree.topLevelItemCount())]
    kinds = [tuple(t.data(0, 0x0100)) for t in tops]
    labels = [t.text(0) for t in tops]
    assert 'Projects' in labels and 'Recent chats' in labels
    proj_header = tops[labels.index('Projects')]
    assert proj_header.data(0, ADD) == 'project'
    long = next(t for t in tops if t.text(0).startswith('SPM Studio app'))
    assert long.data(0, COUNT) == 1 and long.data(0, COLOR) and long.toolTip(0).startswith('SPM Studio app')
    recent = tops[labels.index('Recent chats')]
    assert recent.childCount() >= 1 and recent.child(0).data(0, WHEN) == 'now'
    # colour, rename, archive from the project menu (store level)
    w.hub._project_color(pid, '#3BB273')
    w.hub._project_archive(pid, True)
    pump(qt, 0.2)
    w.hub.fill_list()
    labels = [w.hub.tree.topLevelItem(i).text(0) for i in range(w.hub.tree.topLevelItemCount())]
    assert 'Archived' in labels and not any(l.startswith('SPM Studio app') for l in labels)
    assert hub.store.project(pid)['color'] == '#3BB273'
    # no orphan "New project" button any more: the + of the Projects header creates one
    from PySide6.QtWidgets import QPushButton
    assert not [b for b in w.hub.sidebar.findChildren(QPushButton) if b.text() == 'New project']
    w.close()


def test_full_access_button_is_an_cat_paw(qt, hub, monkeypatch):
    from agent_hub.ui.window import HubWindow
    from agent_hub.ui import svg_icons
    w = HubWindow(hub)
    b = w.hub.full_button
    assert b.text() == '' and b.property('hubIconName') == 'full'
    assert 'cat' in b.toolTip().lower() and 'leaves this computer' in b.toolTip()
    assert 'M13 3.5 5.5 13.5' not in svg_icons.ICONS['full']             # the lightning is gone
    hub.save_settings({**hub.conf, 'full_access': True})
    assert b.isChecked() and b.objectName() == 'hubFullAccess'
    from agent_hub.ui import theme
    assert 'QToolButton#hubFullAccess:checked' in theme.stylesheet()
    w.close()


def test_usage_rings_reported_and_not_available(qt, hub):
    from agent_hub.ui.window import HubWindow
    from agent_hub.ui.usage_rings import accounts
    hub.backends.append({'key': 'claude-code', 'kind': 'claude-code', 'label': 'Claude Code', 'group': 'anthropic',
                         'tools': True})
    hub.backendsChanged.emit()
    w = HubWindow(hub)
    rings = w.hub.usage_rings
    keys = [a['key'] for a in accounts(hub)]
    assert keys == ['anthropic', 'api:openai']                         # subscriptions first, then API keys
    claude = rings.indicators['anthropic']
    assert claude.ring.fraction is None and claude.reset.text() == 'not reported yet'   # nothing reported yet
    hub.record_limits({'group': 'anthropic', 'source': 'reported by Anthropic (Claude Code rate-limit event)',
                       'info': {'status': 'allowed', 'unifiedWindows': {
                           'five_hour': {'utilization': 0.64, 'resetsAt': int(time.time()) + 7200},
                           'seven_day': {'utilization': 0.26, 'resetsAt': int(time.time()) + 3 * 86400}}}})
    pump(qt, 0.05)
    assert abs(claude.ring.fraction - 0.64) < 1e-6 and claude.text.text() == 'Claude 64%' and 'resets in 1h 5' in claude.reset.text()
    from agent_hub.ui.usage_rings import UsagePopover
    pop = UsagePopover(hub, claude.account)
    text = pop.body.text()
    assert '64% used' in text and '26% used' in text and 'Weekly' in text and 'reported by Anthropic' in text
    api = rings.indicators['api:openai']
    pop2 = UsagePopover(hub, api.account)
    assert 'not reported yet' in pop2.body.text() and 'per-minute limits' in pop2.body.text()   # with the reason
    w.close()


def test_tool_blocks_in_a_reply_create_items_and_cards(qt, hub):
    from agent_hub.ui.window import HubWindow
    w = HubWindow(hub)
    w.show()
    chat = w.hub.new_chat(backend='api:a')
    run = hub.runs[chat['id']]
    cards = []
    run.toolCard.connect(cards.append)
    start = (dt.datetime.now() + dt.timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    reply = ('I planned it.\n<hub-tool>' + json.dumps({'tool': 'calendar.create', 'title': 'Report writing',
                                                        'start': start.isoformat(),
                                                        'end': (start + dt.timedelta(hours=3)).isoformat()}) +
             '</hub-tool>\n<hub-tool>{"tool": "todo.create", "title": "Prepare slides", "due": "' +
             start.date().isoformat() + '"}</hub-tool>')
    run._after_reply(reply, 'api:a')
    assert pump(qt, 3, until=lambda: len(cards) == 2)
    org = hub.organizer
    assert [e['title'] for e in org.calendar.events() if e['created_by'] == 'assistant'] == ['Report writing']
    assert any(t['title'] == 'Prepare slides' and t['created_by'] == 'assistant' for t in org.todo.tasks())
    panel = w.hub.panels[chat['id']]
    assert any(k.startswith('tool:') for k in panel.cards)
    # a change to an event the user made asks first (no full access)
    mine = org.create_event({'title': 'My dentist', 'start': start.isoformat()}, created_by='user')
    approvals = []
    run.toolApproval.connect(approvals.append)
    run._after_reply('<hub-tool>{"tool": "calendar.delete", "uid": "%s"}</hub-tool>' % mine['uid'], 'api:a')
    assert pump(qt, 3, until=lambda: approvals)
    assert org.calendar.get(mine['uid']) is not None
    run.answer_tool(approvals[0], True)
    assert pump(qt, 3, until=lambda: org.calendar.get(mine['uid']) is None)
    w.close()


def test_mail_card_sends_only_on_click(qt, tmp_path):
    from agent_hub.organizer.links import Organizer
    from agent_hub.ui.organizer.cards import MailCard
    org = Organizer(tmp_path / 'o')
    org.mail.add_account({'preset': 'custom', 'address': 'me@example.org',
                          'imap': {'host': 'i.example.org', 'port': 993, 'security': 'ssl'},
                          'smtp': {'host': 's.example.org', 'port': 587, 'security': 'starttls'}})
    sent = []
    org.mail.outbox.transport = lambda store, item: sent.append(item['draft']['body']) or 'sent'
    pdf = tmp_path / 'form.pdf'
    pdf.write_bytes(b'%PDF-1.4')
    item = org.mail.outbox.propose('reply', '', {'to': ['hr@x.org'], 'subject': 'Re: Hours', 'body': 'Nine days.',
                                                 'attachments': [str(pdf)]})
    card = MailCard(org, item['id'])
    card.show()
    pump(qt, 0.1)
    assert 'hr@x.org' in card.meta.text() and 'Re: Hours' in card.meta.text()
    assert card.body.toPlainText() == 'Nine days.' and card.files.count() >= 1
    assert [b.text() for b in (card.send_b, card.edit_b, card.discard_b)] == ['&Send', '&Edit', '&Discard']
    pump(qt, 0.3)
    assert sent == []                                           # shown is not sent
    org.mail.outbox.edit(item['id'], body='Changed elsewhere')  # stale card: Send must refuse
    card.send()
    pump(qt, 0.3)
    assert sent == [] and 'changed' in card.status.text().lower()
    card.refresh()
    card.send_b.click()
    assert pump(qt, 3, until=lambda: sent == ['Changed elsewhere'])
    card.close()


def test_calendar_window_views_create_move(qt, tmp_path, monkeypatch):
    from agent_hub.organizer.links import Organizer
    from agent_hub.ui.organizer.calendar_view import CalendarWindow
    org = Organizer(tmp_path / 'o')
    monday = dt.date.today() - dt.timedelta(days=dt.date.today().weekday())
    org.create_event({'title': 'Group meeting', 'start': f'{monday}T10:00:00', 'end': f'{monday}T11:00:00',
                      'rrule': 'FREQ=WEEKLY;BYDAY=MO', 'reminders': [10]})
    org.create_event({'title': 'Conference', 'start': str(monday + dt.timedelta(days=2)), 'all_day': True,
                      'end': str(monday + dt.timedelta(days=4))})
    win = CalendarWindow(org)
    win.resize(1200, 800)
    win.show()
    pump(qt, 0.2)
    for key, view in (('d', 'day'), ('m', 'month'), ('a', 'schedule'), ('w', 'week')):
        win.set_view(view)
        pump(qt, 0.05)
        assert win.view == view
    assert len(win.grid.occ) >= 1 and len(win.grid.allday) == 1
    rects = win.grid.event_rects()
    assert rects and rects[0][1]['title'] == 'Group meeting'
    win.step(1)
    win.set_date(dt.date.today())
    # drag-to-move is a signal with new times: move the single "Conference" all-day event by one day
    occ = win.grid.allday[0]
    win.move_occurrence(occ, occ['start'] + dt.timedelta(days=1), occ['end'] + dt.timedelta(days=1))
    ev = [e for e in org.calendar.events() if e['title'] == 'Conference'][0]
    assert ev['start'] == str(monday + dt.timedelta(days=3))
    win.set_view('month')
    assert win.month.chip_rects()
    win.close()


def test_todo_window_quick_add_and_toggle(qt, tmp_path):
    from agent_hub.organizer.links import Organizer
    from agent_hub.ui.organizer.todo_view import TodoWindow
    org = Organizer(tmp_path / 'o')
    win = TodoWindow(org)
    win.show()
    win.select_view('all')
    win.quick.setText('call Bob friday 10am #admin !high')
    win.quick_add()
    task = next(t for t in org.todo.tasks() if t['title'] == 'call Bob')
    assert task['priority'] == 3 and task['tags'] == ['admin'] and task['due'].endswith('T10:00')
    assert org.calendar.get(task['links']['event']) is not None              # on the calendar, linked
    win.toggle(task['id'])
    assert org.todo.get(task['id'])['done']
    win.select_view('notes')
    win.notes.setPlainText('notes kept')
    win._notes_timer.timeout.emit()
    assert org.todo.notes() == 'notes kept'
    win.close()


def test_notifier_start_summary_and_reminder(qt, tmp_path):
    from agent_hub.organizer.links import Organizer
    from agent_hub.organizer import reminders
    from agent_hub.ui.organizer.notifier import Notifier
    org = Organizer(tmp_path / 'o')
    soon = (dt.datetime.now() + dt.timedelta(minutes=5)).replace(second=0, microsecond=0)
    org.create_event({'title': 'Call', 'start': soon.isoformat(), 'reminders': [10]})
    log = reminders.ReminderLog(org.root)
    log.set_last_run(dt.datetime.now() - dt.timedelta(hours=2))
    shown, summaries = [], []
    n = Notifier(org, lambda: {'calendar_notifications': True, 'calendar_start_summary': True, 'mail_poll': True},
                 notify=lambda title, text: shown.append((title, text)) or True)
    n.summaryReady.connect(summaries.append)
    n.start()
    assert summaries and any(u['title'] == 'Call' for u in summaries[0]['upcoming'])
    assert any(m['title'] == 'Call' for m in summaries[0]['missed'])        # missed while closed: in the summary
    n.tick()
    assert not any('Call' in text for _t, text in shown)                    # … and not notified a second time
    now = dt.datetime.now().replace(second=0, microsecond=0)
    org.create_event({'title': 'Seminar', 'start': (now + dt.timedelta(minutes=15)).isoformat(), 'reminders': [15]})
    n.log.set_last_run(now - dt.timedelta(minutes=1))
    n.tick()
    assert any('Seminar' in text for _t, text in shown)
    before = len(shown)
    n.tick()
    assert len(shown) == before                                  # fires once
    assert n.workers == []                                       # no account: no background mail work
    n.stop()


def test_settings_pages_save(qt, hub):
    from agent_hub.ui.settings_dialog import SettingsDialog
    d = SettingsDialog(hub)
    page = next(p for t, p, _s in d.extra_pages if t == 'Calendar')
    page.week.setCurrentIndex(1)
    page.reminder.setCurrentIndex(page.reminder.findData(30))
    d._save()
    assert hub.conf['calendar_week_start'] == 6 and hub.conf['calendar_default_reminder'] == 30
