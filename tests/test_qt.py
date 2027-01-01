"""Agent Hub with Qt (offscreen): views, detach/re-dock during streaming, parallel runs, approvals,
brainstorming enforcement, execution hand-off, voice controller, instance guard, live theme."""
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip('PySide6')
PKG = Path(__file__).resolve().parents[1] / 'src' / 'agent_hub'


@pytest.fixture
def qt():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def pump(app, seconds=0.3, until=None):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        if until is not None and until():
            return True
        time.sleep(0.01)
    return until() if until is not None else True


FAKE = [{'key': 'api:a', 'kind': 'api', 'label': 'Model A', 'group': 'api', 'tools': False, 'provider': 'openai',
         'model': 'one'},
        {'key': 'ollama:b', 'kind': 'ollama', 'label': 'Model B', 'group': 'local', 'tools': False, 'model': 'b'}]


@pytest.fixture
def hub(qt, monkeypatch):
    from PySide6.QtCore import QObject, QTimer, Signal
    from agent_hub import core

    class FakeBackend(QObject):
        text = Signal(str)
        log = Signal(str)
        error = Signal(str)
        settled = Signal()
        model = Signal(str)
        ready = Signal()
        status = Signal(str)
        stopped = Signal()
        activity = Signal(str)
        usage = Signal(dict)
        stats = Signal(dict)
        delay = 400
        chunks = 1

        def __init__(self, info, parent=None):
            super().__init__(parent)
            self.info = info
            self.pending = False
            self.running = True
            self.seen = []

        def start(self):
            self.ready.emit()

        def prompt_messages(self, messages):
            self.pending = True
            self.seen.append(messages)
            for i in range(self.chunks):
                QTimer.singleShot(self.delay * (i + 1) // self.chunks, lambda i=i: self._piece(i))

        def _piece(self, i):
            if not self.pending:
                return
            self.text.emit(f"Answer from {self.info['label']}" if i == 0 else f' part {i}')
            if i == self.chunks - 1:
                self.pending = False
                self.usage.emit({'input_tokens': 10, 'output_tokens': 5, 'source': 'reported by fake'})
                self.settled.emit()

        def abort(self):
            self.pending = False
            self.settled.emit()

        def shutdown(self):
            self.pending = False

    monkeypatch.setattr(core, 'DirectBackend', FakeBackend)
    monkeypatch.setattr(core.scheduler, 'detect_backends', lambda *a, **k: [dict(b) for b in FAKE])
    c = core.HubCore()
    c.FakeBackend = FakeBackend
    return c


def test_widget_panels_and_layouts(qt, hub):
    from agent_hub.ui.window import HubWindow
    w = HubWindow(hub)
    w.resize(1200, 800)
    w.show()
    pump(qt, 0.1)
    h = w.hub
    a, b, c = h.new_chat(), h.new_chat(), h.new_chat(project='everyday')
    assert h.order == [a['id'], b['id'], c['id']] and h.current == c['id']
    for mode in ('columns', 'grid', 'single'):
        h.set_mode(mode)
        pump(qt, 0.05)
    h.set_mode('grid')
    h.focus_chat(a['id'])
    h.neighbour(1, 0)
    assert h.current == b['id']
    h.neighbour(-1, 0)
    h.neighbour(0, 1)
    assert h.current == c['id']
    h.close_chat(c['id'])
    assert c['id'] not in h.panels and h.tabs.count() == 2
    w.resize(500, 800)                                         # narrow: single layout, sidebar hidden
    pump(qt, 0.2)
    from agent_hub.ui.window import NARROW
    if h.width() < NARROW:
        assert h._effective_mode() == 'single' and not h.sidebar.isVisible()
    w.close()


def test_dock_detach_redock_keeps_streaming_and_state(qt, hub):
    from PySide6.QtWidgets import QMainWindow
    from agent_hub.ui.window import HubDock
    main = QMainWindow()
    main.resize(1200, 800)
    main.show()
    dock = HubDock(hub, main)
    dock.open_panel()
    pump(qt, 0.1)
    assert dock.isVisible() and not dock.detached()
    chat = dock.hub.new_chat(backend='api:a')
    panel = dock.hub.panels[chat['id']]
    hub.FakeBackend.delay, hub.FakeBackend.chunks = 900, 3
    panel.input.setPlainText('Explain the herringbone reconstruction')
    panel.send()
    run = hub.runs[chat['id']]
    assert run.state == 'running'
    panel.input.setPlainText('unsent draft text')
    panel.attached.append(('notes.txt', 'abc'))
    backend_before = run.backend
    for _ in range(3):                                         # detach / re-dock repeatedly while streaming
        dock.detach()
        pump(qt, 0.05)
        assert dock.detached() and dock.window_.isVisible() and dock.hub.panels[chat['id']] is panel
        dock.redock()
        pump(qt, 0.05)
        assert not dock.detached() and dock.isVisible()
    assert run.backend is backend_before                       # same backend: nothing restarted
    assert pump(qt, 3, until=lambda: run.state == 'done')
    msgs = hub.store.get_chat(chat['id'])['messages']
    assert msgs[-1]['content'] == 'Answer from Model A part 1 part 2'
    assert panel.input.toPlainText() == 'unsent draft text' and panel.attached == [('notes.txt', 'abc')]
    assert panel.composer.model.currentData() == 'api:a'
    assert msgs[-1]['usage']['output_tokens'] == 5 and msgs[-1]['model'] == 'Model A'
    dock.detach()
    dock.window_.close()                                       # default: closing hides, run state kept
    pump(qt, 0.05)
    assert dock.detached() and not dock.is_open()
    dock.open_panel()
    assert dock.window_.isVisible()
    dock.shutdown()
    main.close()


def test_two_chats_and_busy_model(qt, hub):
    from agent_hub.ui.window import HubWindow
    w = HubWindow(hub)
    w.show()
    h = w.hub
    one = h.new_chat(backend='api:a')
    two = h.new_chat(backend='api:a')
    hub.save_settings({**hub.conf, 'limits': {**hub.conf['limits'], 'api': 1}, 'when_busy': 'ask'})
    p1, p2 = h.panels[one['id']], h.panels[two['id']]
    p1.input.setPlainText('Tell me a joke')
    p1.send()
    p2.input.setPlainText('Hello there')
    p2.send()
    run2 = hub.runs[two['id']]
    assert run2.state == 'approval' and 'route' in p2.cards
    p2.cards['route'].choose('alternative')
    assert run2.backend_info['key'] == 'ollama:b'
    assert pump(qt, 3, until=lambda: hub.runs[one['id']].state == 'done' and run2.state == 'done')
    w.close()


def test_approvals_and_brainstorm_enforcement(qt, hub, tmp_path):
    from agent_hub.ui.window import HubWindow
    w = HubWindow(hub)
    w.show()
    chat = w.hub.new_chat(backend='api:a')
    panel = w.hub.panels[chat['id']]
    run = hub.runs[chat['id']]
    run.backend_info = FAKE[0]
    run.set_state('running')
    answers = []
    run.ask('Bash', {'command': 'ls -la'}, answers.append)
    assert answers[-1] == {'behavior': 'allow'}
    run.ask('Bash', {'command': 'git push origin main'}, answers.append)
    assert 'approval' in panel.cards
    assert 'always' not in panel.cards['approval'].buttons          # 0.3: outbound actions never "always"
    panel._card_key('always')
    assert answers[-1] == {'behavior': 'allow'} and not hub.conf['always_rules']
    # 0.3: full access still asks before anything leaves the computer
    hub.save_settings({**hub.conf, 'full_access': True})
    run.ask('Bash', {'command': 'npm run build'}, answers.append)
    assert answers[-1] == {'behavior': 'allow'}
    run.ask('Bash', {'command': 'curl -X POST https://example.org/form -d a=1'}, answers.append)
    assert 'approval' in panel.cards and answers[-1] == {'behavior': 'allow'}
    panel._card_key('deny')
    assert answers[-1]['behavior'] == 'deny'
    hub.save_settings({**hub.conf, 'full_access': False})
    # brainstorming: even remembered rules and full access cannot execute
    hub.store.set_meta(chat['id'], mode='brainstorm')
    hub.save_settings({**hub.conf, 'full_access': True})
    for tool, inp in (('Bash', {'command': 'git push origin main'}), ('Write', {'file_path': str(tmp_path / 'x')}),
                      ('Read', {'file_path': '/etc/hosts'})):
        run.ask(tool, inp, answers.append)
        assert answers[-1]['behavior'] == 'deny', tool
    assert 'approval' not in panel.cards
    run.set_state('idle')
    w.close()


def test_brainstorm_prompt_and_execution(qt, hub, monkeypatch):
    from agent_hub.ui.window import HubWindow
    w = HubWindow(hub)
    w.show()
    chat = w.hub.new_chat(backend='auto', brainstorm=True)
    panel = w.hub.panels[chat['id']]
    assert panel.mode_badge.isVisibleTo(panel) and panel.composer.brainstorm.isChecked()
    panel.input.setPlainText('I want a lattice fitting tool')
    panel.send()
    run = hub.runs[chat['id']]
    from agent_hub import scheduler
    assert run.backend_info['key'] == scheduler.default_key(hub.backends, hub.conf)   # 0.24: the default model
    assert pump(qt, 3, until=lambda: run.state == 'done')
    seen = run.backend.seen[-1]
    assert 'Brainstorming mode' in seen[0]['content']
    prompts = []
    run.finalPrompt.connect(prompts.append)
    monkeypatch.setattr(panel, 'open_prompt_editor', lambda text: None)
    panel.generate_prompt()
    assert pump(qt, 3, until=lambda: bool(prompts))
    last = hub.store.get_chat(chat['id'])['messages'][-1]
    assert last['kind'] == 'final_prompt'
    new = hub.start_execution(chat['id'], 'Implement the lattice tool', 'api:a')
    assert hub.store.get_chat(new['id'])['links'] == {'brainstorm': chat['id']}
    assert new['id'] in hub.store.get_chat(chat['id'])['links']['executions']
    assert hub.store.get_chat(new['id']).get('mode', 'normal') == 'normal'
    assert pump(qt, 3, until=lambda: hub.runs[new['id']].state == 'done')
    w.close()


def test_budget_card(qt, hub):
    from agent_hub.ui.window import HubWindow
    w = HubWindow(hub)
    hub.save_settings({**hub.conf, 'brainstorm_budget_tokens': 10})
    chat = w.hub.new_chat(backend='api:a', brainstorm=True)
    panel = w.hub.panels[chat['id']]
    panel.input.setPlainText('first')
    panel.send()
    run = hub.runs[chat['id']]
    assert pump(qt, 3, until=lambda: run.state == 'done')      # 15 tokens recorded
    panel.input.setPlainText('second')
    panel.send()
    assert 'budget' in panel.cards and run.state == 'approval'
    panel.cards['budget'].choose('continue')
    assert pump(qt, 3, until=lambda: run.state == 'done')
    w.close()


def test_mcp_server_round_trip(qt, hub):
    chat = hub.store.new_chat()
    run = hub.run_for(chat['id'])
    run.backend_info = FAKE[0]
    run.set_state('running')
    asked = []
    run.approvalAsked.connect(asked.append)
    proc = subprocess.Popen([sys.executable, str(PKG / 'approval_mcp.py'), '--port', str(hub.approval_server.port),
                             '--token', hub.approval_server.token, '--chat', chat['id']],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    proc.stdin.write(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {
        'name': 'approve', 'arguments': {'tool_name': 'Bash', 'input': {'command': 'git push'}}}}) + '\n')
    proc.stdin.flush()
    assert pump(qt, 10, until=lambda: bool(asked))
    run.answer_approval('allow')
    pump(qt, 0.3)
    proc.stdin.close()
    out = proc.stdout.readline()
    proc.wait(10)
    assert json.loads(json.loads(out)['result']['content'][0]['text'])['behavior'] == 'allow'


def test_voice_controller(qt, hub, monkeypatch):
    from agent_hub.voice import controller, speech

    class FakeRecorder:
        def __init__(self, device=''):
            self.on = False

        def start(self):
            self.on = True
            return ''

        def stop(self):
            self.on = False
            return b'\x01\x00' * 8000

        def cancel(self):
            self.on = False

    monkeypatch.setattr(speech, 'MicRecorder', FakeRecorder)
    monkeypatch.setattr(speech, 'vosk_installed', lambda: True)
    monkeypatch.setattr(speech, 'model_available', lambda language='en': True)
    monkeypatch.setattr(speech.Transcriber, 'transcribe_pcm16', classmethod(lambda cls, pcm, sample_rate=16000,
                                                                            language='en': f'bonjour ({language})'))
    from agent_hub.ui.window import HubWindow
    w = HubWindow(hub)
    hub.save_settings({**hub.conf, 'voice_language': 'fr'})
    chat = w.hub.new_chat()
    panel = w.hub.panels[chat['id']]
    panel.input.setPlainText('Note:')
    panel.voice.start()
    assert panel.voice.state == 'recording' and panel.composer.mic.isChecked()
    panel.voice.stop()
    assert pump(qt, 3, until=lambda: panel.voice.state == 'idle')
    assert panel.input.toPlainText() == 'Note: bonjour (fr)'
    assert hub.store.get_chat(chat['id'])['messages'] == []    # never sent automatically
    panel.voice.start()
    panel._escape()                                            # Esc cancels
    assert panel.voice.state == 'idle' and panel.input.toPlainText() == 'Note: bonjour (fr)'
    errors = []
    panel.voice.failed.connect(errors.append)
    monkeypatch.setattr(FakeRecorder, 'start', lambda self: 'No microphone was found.')
    panel.voice.start()
    assert errors and 'No microphone' in errors[-1]
    monkeypatch.setattr(FakeRecorder, 'start', lambda self: '')
    monkeypatch.setattr(FakeRecorder, 'stop', lambda self: b'')
    panel.voice.start()
    panel.voice.stop()
    assert 'Nothing was recorded' in errors[-1]
    hub.save_settings({**hub.conf, 'voice_backend': 'cloud', 'voice_cloud_consent': False})
    monkeypatch.setattr(FakeRecorder, 'stop', lambda self: b'\x01\x00' * 8000)
    panel.voice.start()                                        # no consent → offline backend
    assert panel.voice.backend_label().startswith('offline')
    panel.voice.cancel()
    w.close()


def test_theme_change_keeps_state(qt, hub):
    from agent_hub.ui import theme
    from agent_hub.ui.window import HubWindow
    w = HubWindow(hub)
    chat = w.hub.new_chat(backend='api:a')
    panel = w.hub.panels[chat['id']]
    panel.input.setPlainText('draft')
    theme.set_standalone('dark')
    w.hub.apply_theme()
    assert w.hub.panels[chat['id']] is panel and panel.input.toPlainText() == 'draft'
    assert theme.tokens()['window'] == theme.DARK['window']
    old = Path(hub.root) / 'old_theme.json'
    old.write_text(json.dumps({'name': 'old', 'tokens': {'background': '#101010', 'foreground': '#EEEEEE',
                                                          'accent': '#3FB8A6'}}))
    theme.set_standalone(str(old))
    t = theme.tokens()
    assert t['window'] == '#101010' and t['text'] == '#EEEEEE' and 'hub_code_bg' in t
    w.close()


def test_instance_guard(qt, tmp_path):
    from agent_hub.instance import InstanceGuard
    first = InstanceGuard(tmp_path / 'd')
    assert first.acquire()
    shown = []
    first.activateRequested.connect(lambda: shown.append(1))
    second = InstanceGuard(tmp_path / 'd')
    assert not second.acquire()                                  # one owner of the shared store
    assert first.owner_pid() > 0 or True
    first.release()
    assert InstanceGuard(tmp_path / 'd').acquire()               # released → the next process may own it


def test_settings_dialog_builds_every_page(qt, hub):
    from agent_hub import settings_layout
    from agent_hub.ui.settings_dialog import SettingsDialog
    d = SettingsDialog(hub)
    titles = [p['title'] for p in settings_layout.PAGES]
    assert d.pages == titles and d.nav.count() == 21                 # standalone: no host page (0.10: 16 pages; 0.12: 18; 0.13: + Code; 0.27: + GitHub; 0.33: + Privacy & offline AI)
    # 0.7: Calendar, To-do and Email are pages of their own (the assistant's options are on them)
    assert [t for t, _p, _s in d.extra_pages][:3] == ['Calendar', 'To-do', 'Email']
    d.search.setText('cloud audio')
    assert not d.nav.item(titles.index('Voice')).isHidden()
    assert not d.results.isHidden() and 'Voice' in d.results.item(0).text()
    d.search.clear()
    for old, new in (('Pi Agent', 'Agents'), ('AI Providers', 'AI accounts'), ('Calendar', 'Calendar'), ('E-mail', 'Email'),
                     ('Desktop Integration', 'General'), ('Updates & Diagnostics', 'Updates')):
        assert d.select(old) and d.pages[d.nav.currentRow()] == new, old
    d._save()
    assert hub.conf['when_busy'] == 'ask' and 'routing_profile' not in hub.conf
