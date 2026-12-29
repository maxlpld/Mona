"""0.31.7: the desktop app keeps working without the server — an offline copy of the documents on this computer,
synced both ways file by file when the server answers again, with conflicts kept twice and deletions in a trash."""
from __future__ import annotations

import time
from pathlib import Path

from engine_helpers import Api  # noqa: F401
from test_web_ui import served  # noqa: F401


def _docs(handle) -> Path:
    from agent_hub.documents import settings
    return Path(settings.documents_home(settings.load()))


def test_plan_is_three_way():
    from agent_hub.travel.mirror import plan
    base = {'a': '1', 'b': '1', 'c': '1', 'd': '1', 'e': '1'}
    local = {'a': '1', 'b': '2', 'c': '1', 'e': '3', 'new.tex': 'x', 'both': 'p'}
    remote = {'a': [1, 0, '1'], 'b': [1, 0, '1'], 'c': [1, 0, '9'], 'd': [1, 0, '1'], 'e': [1, 0, '4'],
              'srv.tex': [1, 0, 'y'], 'both': [1, 0, 'q'], 'clip.ser': [1, 0, 'v']}
    ops = dict((rel, op) for op, rel in plan(local, remote, base))
    assert ops == {'b': 'push', 'c': 'pull', 'd': 'del_remote', 'e': 'conflict',
                   'new.tex': 'push', 'srv.tex': 'pull', 'both': 'conflict'}
    from agent_hub.travel.mirror import conflict_name
    assert conflict_name('LaTeX/p/main.tex').startswith('LaTeX/p/main (offline copy, ')


def test_offline_copy_both_ways(served, tmp_path):  # noqa: F811
    handle, api = served
    from agent_hub.travel.agent import Travel
    docs = _docs(handle)
    (docs / 'LaTeX' / 'Paper').mkdir(parents=True, exist_ok=True)
    (docs / 'LaTeX' / 'Paper' / 'main.tex').write_text('\\documentclass{article}\\begin{document}A\\end{document}\n')
    (docs / 'LaTeX' / 'Paper' / 'main.aux').write_text('build file')
    (docs / 'Astrophoto' / 'm42').mkdir(parents=True, exist_ok=True)
    (docs / 'Astrophoto' / 'm42' / 'image.tif').write_bytes(b'\x00' * 3_000_000)
    (docs / 'Astrophoto' / 'm42' / 'raw.ser').write_bytes(b'video')
    (docs / 'Presentations' / 'Talk').mkdir(parents=True, exist_ok=True)
    (docs / 'Presentations' / 'Talk' / 'deck.json').write_text('{}')
    linked = tmp_path / 'home' / 'github' / 'Manual'
    linked.mkdir(parents=True)
    (linked / 'main.tex').write_text('\\documentclass{article}\\begin{document}M\\end{document}\n')
    from agent_hub.documents import settings
    settings.add_recent('latex', linked)

    states = []
    laptop = tmp_path / 'laptop'
    t = Travel(api.base, api.token, laptop, on_change=states.append)
    t.sync()
    mirror = laptop / 'offline' / 'Documents'
    assert (mirror / 'LaTeX' / 'Paper' / 'main.tex').read_text().startswith('\\documentclass')
    assert (mirror / 'Astrophoto' / 'm42' / 'image.tif').stat().st_size == 3_000_000
    assert not (mirror / 'Astrophoto' / 'm42' / 'raw.ser').exists()       # raw videos never travel
    assert not (mirror / 'LaTeX' / 'Paper' / 'main.aux').exists()         # nor build files
    roots = t.linked_roots()
    assert len(roots) == 1 and roots[0]['name'] == 'Manual'
    assert (Path(roots[0]['path']) / 'main.tex').is_file()
    assert any(s.get('phase') == 'syncing' and s.get('total') for s in states) and t.snapshot()['phase'] == 'synced'

    # offline: a change here, a new file here, a deletion here; meanwhile the server changes something else
    (mirror / 'LaTeX' / 'Paper' / 'main.tex').write_text('changed on the train\n')
    (mirror / 'LaTeX' / 'Paper' / 'notes.tex').write_text('new on the train\n')
    (mirror / 'Presentations' / 'Talk' / 'deck.json').unlink()
    (Path(roots[0]['path']) / 'main.tex').write_text('linked, changed on the train\n')
    (docs / 'Astrophoto' / 'm42' / 'image.tif').write_bytes(b'\x01' * 1000)
    assert t.pending_count() == 4
    t.sync()
    assert (docs / 'LaTeX' / 'Paper' / 'main.tex').read_text() == 'changed on the train\n'
    assert (docs / 'LaTeX' / 'Paper' / 'notes.tex').is_file()
    assert not (docs / 'Presentations' / 'Talk' / 'deck.json').exists()
    assert list((docs / '.Trash-sync').rglob('deck.json'))                 # in the server's trash, not gone
    assert (linked / 'main.tex').read_text() == 'linked, changed on the train\n'
    assert (mirror / 'Astrophoto' / 'm42' / 'image.tif').read_bytes() == b'\x01' * 1000

    # changed on both sides: both kept
    time.sleep(0.01)
    (mirror / 'LaTeX' / 'Paper' / 'main.tex').write_text('mine\n')
    (docs / 'LaTeX' / 'Paper' / 'main.tex').write_text('theirs\n')
    t.sync()
    assert (mirror / 'LaTeX' / 'Paper' / 'main.tex').read_text() == 'theirs\n'
    kept = [p for p in (docs / 'LaTeX' / 'Paper').iterdir() if 'offline copy' in p.name]
    assert len(kept) == 1 and kept[0].read_text() == 'mine\n'
    assert t.snapshot()['conflicts'][-1]['path'] == 'LaTeX/Paper/main.tex'

    # deleted on the server: into this computer's trash
    (docs / 'LaTeX' / 'Paper' / 'notes.tex').unlink()
    t.sync()
    assert not (mirror / 'LaTeX' / 'Paper' / 'notes.tex').exists()
    assert list((laptop / 'offline' / 'Trash').rglob('notes.tex'))

    # leave Astrophoto out of the copy: nothing of it is fetched or deleted any more
    t.set_areas(['LaTeX', 'Presentations'])
    (docs / 'Astrophoto' / 'm42' / 'new.tif').write_bytes(b'2')
    t.sync()
    assert not (mirror / 'Astrophoto' / 'm42' / 'new.tif').exists()


def test_the_sync_routes_refuse_what_they_must(served):  # noqa: F811
    handle, api = served
    api.call('PUT', '/api/v1/sync/file?root=documents&path=Astrophoto/x/clip.ser', raw=b'v',
             headers={'Content-Type': 'application/octet-stream'}, expect=403)
    api.call('PUT', '/api/v1/sync/file?root=documents&path=../evil.txt', raw=b'v',
             headers={'Content-Type': 'application/octet-stream'}, expect=403)
    api.call('GET', '/api/v1/sync/manifest?root=nope', expect=404)
    stranger = Api(api.base, '')
    stranger.call('GET', '/api/v1/sync/roots', expect=401)


def test_probe_says_offline_when_the_server_is_away(tmp_path):
    from agent_hub.travel.agent import Travel
    t = Travel('http://127.0.0.1:9', 'x', tmp_path)
    assert t.probe() is False


SERVER = r"""
import json, sys, time
from pathlib import Path
from agent_hub.engine.runner import start
h = start(Path(sys.argv[1]), detect=False, ticker=False)
from agent_hub.documents import settings
docs = Path(settings.documents_home(settings.load()))
linked = Path(sys.argv[2])
linked.mkdir(parents=True)
(linked / 'main.tex').write_text('\\documentclass{article}\\begin{document}M\\end{document}\n')
settings.add_recent('latex', linked)
print(json.dumps({'url': h.url, 'token': h.token(), 'docs': str(docs)}), flush=True)
time.sleep(600)
"""


def test_the_desktop_app_opens_the_offline_copy_without_the_server(tmp_path, monkeypatch):
    """EngineLink: the server (another process, as selene) → the local Mona of the offline copy (its documents are
    the copy, the linked LaTeX projects in its recent list) → back to the server."""
    import json as _json
    import os
    import subprocess
    import sys
    env = dict(os.environ, HOME=str(tmp_path / 'server-home'))
    (tmp_path / 'server-home').mkdir()
    proc = subprocess.Popen([sys.executable, '-c', SERVER, str(tmp_path / 'server-data'),
                             str(tmp_path / 'server-home' / 'github' / 'Manual')], env=env,
                            stdout=subprocess.PIPE, text=True)
    try:
        info = _json.loads(proc.stdout.readline())
        api = Api(info['url'], info['token'])
        api.call('PUT', '/api/v1/settings', {'first_run_done': True, 'mode': 'local'})
        docs = Path(info['docs'])
        (docs / 'LaTeX' / 'Paper').mkdir(parents=True, exist_ok=True)
        (docs / 'LaTeX' / 'Paper' / 'main.tex').write_text('\\documentclass{article}\\begin{document}A\\end{document}\n')
        from agent_hub import shell
        laptop = tmp_path / 'laptop'
        monkeypatch.setenv('HOME', str(tmp_path / 'laptop-home'))
        monkeypatch.setattr('agent_hub.engine.runner.data_root', lambda: laptop)
        monkeypatch.setattr(shell, 'server_token', lambda url: api.token)
        monkeypatch.setattr(shell.EngineLink, 'lend_usb', lambda self: None)
        link = shell.EngineLink(api.base).open()
        try:
            assert link.mode == 'remote' and link.travel.probe()
            link.travel.sync()
            link.use_local()
            assert link.mode == 'local' and link.url != api.base
            local = Api(link.url, link.token)
            ov = local.get('/api/v1/docs/latex')
            names = {p['name'] for p in ov['projects']} | {p['name'] for p in ov['recent']}
            assert {'Paper', 'Manual'} <= names, ov
            assert ov['root'].startswith(str(laptop / 'offline' / 'Documents'))
            # work offline: the edit lands in the copy, and goes to the server with the next sync
            local.call('PUT', '/api/v1/docs/latex/file', {'path': str(laptop / 'offline' / 'Documents' / 'LaTeX' / 'Paper'),
                                                          'file': 'main.tex', 'content': 'written on the train\n'})
            link.travel.sync()
            assert (docs / 'LaTeX' / 'Paper' / 'main.tex').read_text() == 'written on the train\n'
            link.use_remote()
            assert link.mode == 'remote' and link.url == api.base.rstrip('/')
        finally:
            if link.handle is not None:
                link.handle.stop()
            link.close()
    finally:
        proc.kill()


def test_the_indicator_shows_offline_and_the_sync_ring(served, tmp_path):  # noqa: F811
    from test_web_ui import _browser
    import json as _json
    handle, api = served
    state = {'online': False, 'phase': 'offline', 'mode': 'local', 'pending': 3, 'done': 0, 'total': 0,
             'bytes_done': 0, 'bytes_total': 0, 'last_sync': 0, 'conflicts': [], 'areas': ['LaTeX'],
             'all_areas': {'LaTeX': 'LaTeX', 'Astrophoto': 'Astrophoto'}, 'size': 0}
    stub = """
    window.__travel = %s; window.__actions = []; window.__cbs = [];
    window.qt = { webChannelTransport: {} };
    window.QWebChannel = function (t, ready) {
      const host = {
        token: (cb) => cb('%s'), theme: (cb) => cb(''),
        travelState: (cb) => cb(JSON.stringify(window.__travel)),
        travelAction: (a, b, cb) => { window.__actions.push([a, b]); cb && cb(true); },
        touch: (cb) => cb && cb(),
        travelChanged: { connect: (fn) => window.__cbs.push(fn) },
      };
      setTimeout(() => ready({ objects: { host } }), 0);
    };
    window.__push = (s) => window.__cbs.forEach((fn) => fn(JSON.stringify(s)));
    """ % (_json.dumps(state), api.token)
    pw, browser = _browser()
    try:
        ctx = browser.new_context(viewport={'width': 1280, 'height': 800})
        ctx.add_init_script(stub)
        page = ctx.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(handle.url + '/')
        page.wait_for_selector('.side-bottom .travel.offline >> text=3 changes to sync')
        page.screenshot(path=str(tmp_path / 'offline.png'))
        page.evaluate("() => window.__push(Object.assign({}, window.__travel, {online: true, phase: 'syncing', done: 4, total: 10, bytes_done: 50, bytes_total: 100}))")
        page.wait_for_selector('.side-bottom .travel.syncing >> text=Syncing 4 / 10')
        dash = page.eval_on_selector('.travel-ring-front', 'e => e.getAttribute("stroke-dasharray")')
        assert dash.split()[0].startswith('21.9') or abs(float(dash.split()[0]) - 21.99) < 0.2
        page.screenshot(path=str(tmp_path / 'syncing.png'))
        page.evaluate("() => window.__push(Object.assign({}, window.__travel, {online: true, phase: 'synced', mode: 'local', back_wanted: true}))")
        page.click('.side-bottom .travel')
        page.click('.travel-pop button:has-text("Back to the server")')
        page.click('.travel-pop .check:has-text("Astrophoto") input')
        acts = page.evaluate('() => window.__actions')
        assert ['server', ''] in acts and ['areas', '["LaTeX","Astrophoto"]'] in acts
        page.screenshot(path=str(tmp_path / 'pop.png'))
        assert not errors, errors
    finally:
        browser.close()
        pw.stop()


QT_TRAVEL = r'''
import json, os, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
work = Path(sys.argv[2])
PORT = int(sys.argv[3])
SERVER = sys.argv[4]

def server():
    env = dict(os.environ, HOME=str(work / 'server-home'), AGENT_HUB_DATA=str(work / 'server-data'))
    p = subprocess.Popen([sys.executable, '-c', SERVER, str(work / 'server-data'), str(PORT)], env=env, stdout=subprocess.PIPE, text=True)
    return p, json.loads(p.stdout.readline())

srv, info = server()
TOKEN = [info['token']]
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
app = QApplication(sys.argv[:1])
from agent_hub import shell
from agent_hub.travel import agent
agent.PROBE_EVERY = 0.5
agent.SYNC_EVERY = 2.0
agent.PROBE_TIMEOUT = 1.0
shell.server_token = lambda url: TOKEN[0]
shell.EngineLink.lend_usb = lambda self: None
shell.HubWebView.OFFLINE_AFTER = 1.5
shell.HubWebView.IDLE_BEFORE_BACK = 0.5
link = shell.EngineLink(info['url']).open()
win = shell.HubWebWindow(link)
win.show()
out = {}
docs = Path(info['docs'])
start = time.time()
step = ['wait-sync']

def js(code, cb):
    win.web.page.runJavaScript(code, 0, cb)

def tick():
    global srv
    view = win.web
    st = link.travel.snapshot()
    now = time.time() - start
    if now > 90:
        out['timeout_at'] = step[0]
        finish()
        return
    if step[0] == 'wait-sync' and st.get('phase') == 'synced' and (link.travel.home / 'Documents' / 'LaTeX' / 'Paper' / 'main.tex').exists():
        out['first_sync'] = True
        srv.kill(); srv.wait()
        step[0] = 'wait-local'
    elif step[0] == 'wait-local' and link.mode == 'local':
        out['went_local'] = True
        out['local_url'] = view.view.url().toString()
        step[0] = 'look-offline'
        QTimer.singleShot(2500, lambda: js("(() => { const t = document.querySelector('.side-bottom .travel'); return (t ? t.className + '|' + t.textContent : '') + '|' + (document.body.innerText.includes('Train project') ? 'PROJECT' : ''); })()", seen_offline))
    elif step[0] == 'edit':
        f = link.travel.home / 'Documents' / 'LaTeX' / 'Paper' / 'main.tex'
        f.write_text('written on the train\n')
        step[0] = 'restart'
        srv, info2 = server()
        out['same_token'] = info2['token'] == TOKEN[0]
        TOKEN[0] = info2['token']
        link.travel.token = TOKEN[0]
        step[0] = 'wait-back'
    elif step[0] == 'wait-back' and link.mode == 'remote':
        out['back'] = True
        out['server_text'] = (docs / 'LaTeX' / 'Paper' / 'main.tex').read_text()
        out['remote_url'] = view.view.url().toString()
        finish()

def seen_offline(text):
    out['indicator'] = text
    step[0] = 'edit'

def finish():
    global srv
    print('RESULT ' + json.dumps(out), flush=True)
    try:
        srv.kill()
    except Exception:
        pass
    os._exit(0)

timer = QTimer()
timer.timeout.connect(tick)
timer.start(300)
app.exec()
'''

QT_SERVER = r"""
import json, sys, time
from pathlib import Path
from agent_hub.engine.runner import start
from agent_hub import settings as hubsettings
root = Path(sys.argv[1])
root.mkdir(parents=True, exist_ok=True)
h = start(root, host='127.0.0.1', port=int(sys.argv[2]), detect=False, ticker=False)
hubsettings.save(root, dict(hubsettings.load(root), first_run_done=True, mode='local'))
from agent_hub.documents import settings
docs = Path(settings.documents_home(settings.load()))
(docs / 'LaTeX' / 'Paper').mkdir(parents=True, exist_ok=True)
f = docs / 'LaTeX' / 'Paper' / 'main.tex'
if not f.exists():
    f.write_text('\\documentclass{article}\\begin{document}A\\end{document}\n')
if not any(p['name'] == 'Train project' for p in h.engine.store.projects()):
    h.engine.call(lambda: h.engine.store.add_project('Train project'))
print(json.dumps({'url': h.url, 'token': h.token(), 'docs': str(docs)}), flush=True)
time.sleep(600)
"""


def test_the_desktop_window_goes_offline_and_comes_back(tmp_path):
    import json as _json
    import os
    import shutil
    import socket
    import subprocess
    import sys
    import pytest
    try:
        import PySide6.QtWebEngineWidgets  # noqa: F401
    except ImportError:
        pytest.skip('Qt WebEngine is not installed (PySide6-Addons)')
    root = Path(__file__).resolve().parents[1]
    script = tmp_path / 'travel.py'
    script.write_text(QT_TRAVEL)
    (tmp_path / 'server-home').mkdir()
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    xvfb = shutil.which('xvfb-run')
    env = dict(os.environ, QT_QPA_PLATFORM='xcb' if xvfb else 'offscreen', AGENT_HUB_DATA=str(tmp_path / 'laptop'),
               HOME=str(tmp_path / 'laptop-home'), QTWEBENGINE_CHROMIUM_FLAGS='--disable-gpu --no-sandbox',
               QT_QUICK_BACKEND='software', LIBGL_ALWAYS_SOFTWARE='1', PYTHONPATH=str(root / 'src'))
    cmd = [sys.executable, str(script), str(root / 'src'), str(tmp_path), str(port), QT_SERVER]
    if xvfb:
        cmd = [xvfb, '-a', '-s', '-screen 0 1400x900x24'] + cmd
    r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=150)
    line = next((x for x in r.stdout.splitlines() if x.startswith('RESULT ')), '')
    if not line:
        if r.returncode < 0 or r.returncode == 133:
            pytest.skip(f'Qt WebEngine cannot render on this machine: exit {r.returncode}')
        raise AssertionError(r.stdout[-3000:] + r.stderr[-3000:])
    out = _json.loads(line[7:])
    assert 'timeout_at' not in out, out
    assert out['first_sync'] and out['went_local'] and '127.0.0.1' in out['local_url'], out
    assert 'offline' in out['indicator'] and 'Offline' in out['indicator'], out
    assert 'PROJECT' in out['indicator'], out                 # the server's projects are there offline
    assert out['back'] and out['server_text'] == 'written on the train\n', out
    assert str(port) in out['remote_url'], out


DATA_SERVER = r"""
import json, sys, time
from pathlib import Path
from agent_hub.engine.runner import start, data_root
from agent_hub import settings as hubsettings
h = start(None, detect=False, ticker=False)
root = Path(data_root())
hubsettings.save(root, dict(hubsettings.load(root), first_run_done=True, mode='local'))
from agent_hub.documents import settings
print(json.dumps({'url': h.url, 'token': h.token(), 'root': str(root)}), flush=True)
time.sleep(600)
"""


def test_everything_is_there_offline_and_offline_edits_go_back(tmp_path, monkeypatch):
    """0.31.9: chats with their history, projects, notes, to-do and calendar are on this computer; offline this
    computer's Mona shows them all; notes, tasks, events and projects changed offline are merged into the server."""
    import json as _json
    import os
    import subprocess
    import sys
    import time as _time
    env = dict(os.environ, HOME=str(tmp_path / 'server-home'), AGENT_HUB_DATA=str(tmp_path / 'server-data'))
    (tmp_path / 'server-home').mkdir()
    proc = subprocess.Popen([sys.executable, '-c', DATA_SERVER], env=env, stdout=subprocess.PIPE, text=True)
    try:
        info = _json.loads(proc.stdout.readline())
        api = Api(info['url'], info['token'])
        proj = api.post('/api/v1/projects', {'name': 'LThilo-AFM', 'instructions': 'The microscope manual.'})
        chat = api.post('/api/v1/chats', {'title': 'Helium refill', 'project': proj['id']})
        server_root = Path(info['root'])
        c = _json.loads((server_root / 'chats' / f"{chat['id']}.json").read_text())
        c['messages'] = [{'role': 'user', 'content': 'How long does the helium last?', 'id': 'm1'},
                         {'role': 'assistant', 'content': 'About ten days.', 'id': 'm2'}]
        (server_root / 'chats' / f"{chat['id']}.json").write_text(_json.dumps(c))
        note = api.post('/api/v1/notes', {'title': 'Cryostat', 'body': 'Check the level on Monday'})
        task = api.post('/api/v1/todo/tasks', {'title': 'Order helium'})
        api.post('/api/v1/calendar/events', {'title': 'Beamtime', 'start': '2027-01-05T09:00:00', 'end': '2027-01-05T17:00:00'})

        from agent_hub import shell
        laptop = tmp_path / 'laptop'
        laptop.mkdir()
        monkeypatch.setenv('HOME', str(tmp_path / 'laptop-home'))
        monkeypatch.setattr('agent_hub.engine.runner.data_root', lambda: laptop)
        import agent_hub.organizer as org_mod
        monkeypatch.setattr(org_mod, 'default_root', lambda: laptop / 'organizer')
        monkeypatch.setattr(shell, 'server_token', lambda url: api.token)
        monkeypatch.setattr(shell.EngineLink, 'lend_usb', lambda self: None)
        link = shell.EngineLink(api.base).open()
        try:
            link.travel.sync()
            assert (laptop / 'chats' / f"{chat['id']}.json").is_file()
            assert not (laptop / 'engine' / 'devices.json').exists() or 'Helium' not in (laptop / 'engine' / 'devices.json').read_text()
            link.use_local()                                 # the train
            local = Api(link.url, link.token)
            assert any(p['name'] == 'LThilo-AFM' for p in local.get('/api/v1/projects')['projects'])
            chats = local.get('/api/v1/chats')
            listed = chats['chats'] if isinstance(chats, dict) else chats
            assert any(x['id'] == chat['id'] for x in listed)
            full = local.get(f"/api/v1/chats/{chat['id']}")
            assert 'About ten days.' in _json.dumps(full)
            assert any(n['title'] == 'Cryostat' for n in local.get('/api/v1/notes')['notes'])
            tasks = local.get('/api/v1/todo/tasks')
            tasks = tasks['tasks'] if isinstance(tasks, dict) else tasks
            assert any(t['title'] == 'Order helium' for t in tasks)
            # offline: a new note, a task done, a project renamed; the server meanwhile gets a note of its own
            local.post('/api/v1/notes', {'title': 'Written on the train', 'body': 'idea'})
            local.call('PATCH', f"/api/v1/todo/tasks/{task['id']}", {'done': True})
            local.call('PATCH', f"/api/v1/projects/{proj['id']}", {'name': 'LThilo AFM manual'})
            _time.sleep(0.05)
            api.post('/api/v1/notes', {'title': 'Written on the phone', 'body': 'other'})
            link.travel.sync()                               # back online while still working here: records go
            titles = {n['title'] for n in api.get('/api/v1/notes')['notes']}
            assert {'Cryostat', 'Written on the train', 'Written on the phone'} <= titles
            stodo = _json.loads((server_root / 'organizer' / 'todo.json').read_text())
            assert stodo['tasks'][task['id']].get('done')
            assert any(p['name'] == 'LThilo AFM manual' for p in api.get('/api/v1/projects')['projects'])
            assert len([p for p in api.get('/api/v1/projects')['projects'] if p['id'] == 'everyday']) <= 1
            link.use_remote()
            for _ in range(100):
                if not link.travel.engine_running:
                    break
                _time.sleep(0.1)
            link.travel.sync()                               # this computer now holds the server's version
            mine = _json.loads((laptop / 'organizer' / 'notes.json').read_text())
            assert {'Written on the train', 'Written on the phone'} <= {n['title'] for n in mine['notes']}
            link.travel.sync()                               # nothing sent twice
            assert len([n for n in api.get('/api/v1/notes')['notes'] if n['title'] == 'Written on the train']) == 1
        finally:
            if link.handle is not None:
                link.handle.stop()
            link.close()
    finally:
        proc.kill()
