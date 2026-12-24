"""0.13 — the Code page (files, venv, packages, running, the terminal, reviewing what an agent changed, the folder's
chat) and the files an agent makes shown under its reply and previewed in the chat. Also the Windows file-replace
retry that fixes the newspaper settings failure on CI."""
from __future__ import annotations

import os
import sys
import time
import types
from pathlib import Path

import pytest

from engine_helpers import Api, install_fake  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'src' / 'agent_hub' / 'web' / 'src'


@pytest.fixture
def hub(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('USERPROFILE', str(tmp_path / 'home'))
    from agent_hub.engine.runner import start
    handle = start(tmp_path / 'data', detect=False, ticker=False)
    install_fake(handle.engine)
    api = Api(handle.url, handle.token())
    api.call('PUT', '/api/v1/settings', {'first_run_done': True, 'mode': 'local'})
    yield handle, api
    handle.stop()


@pytest.fixture
def folder(tmp_path):
    f = tmp_path / 'demo'
    f.mkdir()
    (f / 'main.py').write_text('print("hi")\nx = 1\n', encoding='utf8')
    (f / 'pkg').mkdir()
    (f / 'pkg' / 'util.py').write_text('def add(a, b):\n    return a + b\n', encoding='utf8')
    return f


def _pair(handle, api, name='Phone'):
    code = api.post('/api/v1/devices/pairing', {'name': name})['code']
    return Api(handle.url, Api(handle.url).post('/api/v1/pair', {'code': code, 'name': name})['token'])


def _done(api, chat_id, timeout=15):
    api.wait(lambda: api.get(f'/api/v1/chats/{chat_id}')['run']['state'] in ('done', 'error', 'idle'), timeout=timeout)
    return api.get(f'/api/v1/chats/{chat_id}')['messages']


def _q(folder, **kw):
    import urllib.parse
    return '?' + urllib.parse.urlencode(dict(folder=str(folder), **kw))


# ------------------------------------------------------------------ files: never outside the opened folder
def test_paths_cannot_leave_the_folder(folder):
    from agent_hub.code import files as cf
    for bad in ('../x', 'pkg/../../x', '/etc/passwd', 'C:/Windows/x', '..'):
        with pytest.raises(PermissionError):
            cf.inside(folder, bad)
    assert cf.inside(folder, 'pkg/util.py') == (folder / 'pkg' / 'util.py').resolve()
    if os.name != 'nt':
        (folder / 'escape').symlink_to(folder.parent)
        with pytest.raises(PermissionError):
            cf.inside(folder, 'escape/other.txt')


def test_read_write_keep_line_endings_and_refuse_a_stale_save(folder):
    from agent_hub.code import files as cf
    (folder / 'win.txt').write_bytes(b'a\r\nb\r\n')
    r = cf.read(folder, 'win.txt')
    assert r['content'] == 'a\nb\n' and r['eol'] == '\r\n' and not r['binary']
    cf.write(folder, 'win.txt', 'a\nb\nc\n', base_mtime=r['mtime'])
    assert (folder / 'win.txt').read_bytes() == b'a\r\nb\r\nc\r\n'
    with pytest.raises(RuntimeError):                       # changed since it was opened: not overwritten
        cf.write(folder, 'win.txt', 'mine\n', base_mtime=r['mtime'] - 100)
    cf.write(folder, 'win.txt', 'mine\n', base_mtime=r['mtime'] - 100, force=True)
    assert (folder / 'win.txt').read_bytes() == b'mine\r\n'
    (folder / 'img.bin').write_bytes(b'\x89PNG\x00\x01\x02')
    assert cf.read(folder, 'img.bin')['binary'] is True
    with pytest.raises(ValueError):
        cf.write(folder, 'img.bin', 'text')


def test_create_rename_delete_and_listing(folder):
    from agent_hub.code import files as cf
    cf.create(folder, 'src/new.py')
    cf.create(folder, 'docs', is_dir=True)
    with pytest.raises(FileExistsError):
        cf.create(folder, 'src/new.py')
    cf.rename(folder, 'src/new.py', 'src/renamed.py')
    assert (folder / 'src' / 'renamed.py').is_file()
    (folder / '.venv').mkdir()
    (folder / '.venv' / 'pyvenv.cfg').write_text('version = 3.12.1\n')
    names = {e['name']: e for e in cf.list_dir(folder)['entries']}
    assert names['.venv']['venv'] and names['.venv']['heavy'] and names['src']['dir']
    assert [e['name'] for e in cf.list_dir(folder)['entries']][:4] == sorted(
        [n for n, e in names.items() if e['dir']], key=str.lower)[:4]           # folders first
    cf.delete(folder, 'src')
    assert not (folder / 'src').exists()
    with pytest.raises(PermissionError):
        cf.delete(folder, '')
    assert any(h['path'] == 'pkg/util.py' and h['line'] == 2 for h in cf.search(folder, 'return a'))


# ------------------------------------------------------------------ Python: the folder's venv, packages
def test_the_folders_venv_is_found_and_used(folder):
    from agent_hub.code import pyenv
    assert pyenv.find_venv(folder) is None
    v = folder / '.venv'
    py = pyenv.venv_python(v)
    py.parent.mkdir(parents=True)
    py.write_text('')
    (v / 'pyvenv.cfg').write_text('home = /usr/bin\nversion = 3.12.4\n')
    assert pyenv.find_venv(folder) == v
    assert pyenv.info(folder)['venv'] == '.venv' and pyenv.info(folder)['version'] == '3.12.4'
    env = pyenv.env_for(folder)
    assert env['VIRTUAL_ENV'] == str(v) and env['PATH'].startswith(str(pyenv.venv_bin(v)))
    assert env['PYTHONUNBUFFERED'] == '1' and 'PYTHONHOME' not in env
    cmd = pyenv.install_command(folder, 'numpy pandas==2.2 "requests>=2"'.replace('"', ''))
    assert cmd[0] == str(py) and cmd[1:4] == ['-m', 'pip', 'install'] and cmd[-3:] == ['numpy', 'pandas==2.2', 'requests>=2']
    with pytest.raises(FileExistsError):
        pyenv.create_command(folder)


@pytest.mark.parametrize('specs', ['numpy; rm -rf /', '--index-url http://evil.example.org numpy', '-r /etc/passwd',
                                   '-r ../outside.txt', '$(whoami)', '', '-U'])
def test_package_names_are_checked(specs):
    from agent_hub.code import pyenv
    with pytest.raises(ValueError):
        pyenv.check_specs(specs)


def test_a_real_venv_is_created_and_lists_its_packages(folder):
    from agent_hub.code import pyenv
    import subprocess
    cmd = pyenv.create_command(folder, {'code_python': sys.executable})
    assert cmd[0] == sys.executable
    subprocess.run(cmd, cwd=folder, check=True, timeout=180)
    assert pyenv.find_venv(folder) == folder / '.venv'
    listed = pyenv.packages(folder)
    assert listed.get('venv') is True and 'error' not in listed
    assert any(p['name'] == 'pip' for p in listed['packages'])


# ------------------------------------------------------------------ running programs
def _jobs():
    from agent_hub.code import jobs as cj
    events = []
    return cj.Jobs(lambda kind, **payload: events.append((kind, payload))), events


def _wait_job(job, timeout=20):
    end = time.time() + timeout
    while time.time() < end and job.state in ('starting', 'running', 'stopping'):
        time.sleep(0.05)
    return job


def test_a_python_file_runs_in_the_folder_and_streams_its_output(folder):
    from agent_hub.code import jobs as cj
    (folder / 'boom.py').write_text('import sys\nprint("out")\nprint("err", file=sys.stderr)\nsys.exit(3)\n')
    jobs, events = _jobs()
    argv, title = cj.run_command(folder, 'boom.py', {'code_python': sys.executable})
    assert title == 'python boom.py'
    job = _wait_job(jobs.start(folder, argv, title))
    assert job.state == 'exited' and job.code == 3
    streams = {}
    for o in job.snapshot(with_output=True)['output']:
        streams[o['stream']] = streams.get(o['stream'], '') + o['text']
    assert 'out' in streams['stdout'] and 'err' in streams['stderr']
    time.sleep(0.2)
    kinds = [k for k, _ in events]
    assert 'code.output' in kinds and kinds[-1] == 'code.job' and events[-1][1]['job']['code'] == 3


def test_input_reaches_the_program_and_stop_ends_it(folder):
    (folder / 'ask.py').write_text('name = input()\nprint("hello " + name)\nimport time\ntime.sleep(60)\n')
    jobs, _ = _jobs()
    job = jobs.start(folder, [sys.executable, '-u', 'ask.py'], 'ask')
    time.sleep(0.3)
    jobs.write(job.id, 'Ada')
    end = time.time() + 10
    while 'hello Ada' not in job.text() and time.time() < end:
        time.sleep(0.05)
    assert 'hello Ada' in job.text()
    jobs.stop(job.id)
    _wait_job(job)
    assert job.state == 'stopped'


def test_a_missing_interpreter_says_so(folder):
    from agent_hub.code import jobs as cj
    jobs, _ = _jobs()
    job = jobs.start(folder, ['mona-no-such-interpreter', 'x'], 'x')
    assert job.state == 'exited' and job.code == 127 and 'not installed' in job.text()
    assert cj.run_command(folder, 'app.js')[0] == ['node', 'app.js']
    assert cj.run_command(folder, 'x.go')[0] == ['go', 'run', 'x.go']
    assert isinstance(cj.run_command(folder, 'a.c')[0], str)                 # compiled, then run, through the shell
    with pytest.raises(ValueError):
        cj.run_command(folder, 'picture.png')


# ------------------------------------------------------------------ review: what the agent changed, per hunk
def test_review_accepts_and_rejects_single_changes(tmp_path, folder):
    from agent_hub.code.review import Review
    rv = Review(tmp_path / 'data')
    assert rv.changes(folder) == []                                      # nothing followed before a turn
    rv.begin(folder)
    (folder / 'main.py').write_text('print("hello")\nx = 1\ny = 2\n')
    (folder / 'new.py').write_text('print("new")\n')
    changes = {c['path']: c for c in rv.changes(folder)}
    assert set(changes) == {'main.py', 'new.py'} and changes['new.py']['status'] == 'added'
    hunks = changes['main.py']['hunks']
    assert len(hunks) == 2 and hunks[0]['old_lines'] == ['print("hi")'] and hunks[0]['new_lines'] == ['print("hello")']
    rv.reject(folder, 'main.py', hunks[0]['id'])                         # the old first line comes back
    assert (folder / 'main.py').read_text() == 'print("hi")\nx = 1\ny = 2\n'
    left = rv.file_changes(folder, 'main.py')
    rv.accept(folder, 'main.py', left['hunks'][0]['id'])                 # y = 2 is kept
    assert rv.file_changes(folder, 'main.py') is None
    rv.reject(folder, 'new.py')                                          # a new file: removed again
    assert not (folder / 'new.py').exists() and rv.changes(folder) == []
    # a second turn keeps the old baseline of a file still waiting, and a stale hunk is refused
    (folder / 'main.py').write_text('changed\n')
    rv.begin(folder)
    assert rv.changes(folder)[0]['path'] == 'main.py'
    with pytest.raises(RuntimeError):
        rv.accept(folder, 'main.py', '0-1-0-1-deadbeef00')


def test_your_own_saves_and_deleted_files(tmp_path, folder):
    from agent_hub.code.review import Review
    rv = Review(tmp_path / 'data')
    rv.begin(folder)
    (folder / 'main.py').write_text('mine\n')
    rv.saved_by_user(folder, 'main.py', 'mine\n')                       # saved in the editor: not an agent change
    assert rv.changes(folder) == []
    (folder / 'pkg' / 'util.py').unlink()
    c = rv.changes(folder)
    assert c[0]['status'] == 'deleted'
    rv.reject(folder, 'pkg/util.py')
    assert (folder / 'pkg' / 'util.py').read_text() == 'def add(a, b):\n    return a + b\n'
    (folder / 'main.py').write_text('agent\n')
    assert Review(tmp_path / 'data').changes(folder)[0]['path'] == 'main.py'   # kept on disk across a restart
    assert rv.accept_all(folder) == 1 and not rv.active(folder)


# ------------------------------------------------------------------ the files an agent made, for the chat cards
def test_produced_files_since_the_turn_and_named_in_the_reply(tmp_path, folder):
    from agent_hub.code.produced import produced, stamps
    since = time.time()
    before = stamps(folder)                                             # taken when the turn starts
    (folder / 'report.md').write_text('# r\n')
    (folder / 'main.py').write_text('print("changed")\n')
    (folder / '.env').write_text('SECRET=1\n')                          # sensitive: never listed
    old = tmp_path / 'elsewhere.txt'
    old.write_text('x')
    outside = tmp_path.parent / 'not-allowed.txt'
    found = produced(folder, since, f'See `pkg/util.py` and {old} and {outside}.', roots=[tmp_path], before=before)
    names = [f['name'] for f in found]
    assert set(names[:2]) == {'report.md', 'main.py'} and 'util.py' in names and 'elsewhere.txt' in names
    assert names.index('util.py') > 1                                   # named in the reply, not changed: after
    quiet = [f['name'] for f in produced(folder, since, 'nothing named', roots=[tmp_path], before=stamps(folder))]
    assert quiet == []                                                  # nothing changed during this "turn"
    assert '.env' not in names and 'not-allowed.txt' not in names
    assert found[names.index('report.md')]['rel'] == 'report.md' and found[0]['kind']


# ------------------------------------------------------------------ the API
def test_code_api_open_edit_run_and_guard(hub, folder):
    handle, api = hub
    assert api.get('/api/v1/code')['allowed'] is True
    api.get('/api/v1/code/tree' + _q(folder), expect=403)                # not opened yet
    assert api.post('/api/v1/code/open', {'path': str(folder)})['name'] == 'demo'
    tree = api.get('/api/v1/code/tree' + _q(folder))
    assert [e['name'] for e in tree['entries']] == ['pkg', 'main.py']
    r = api.get('/api/v1/code/file' + _q(folder, path='main.py'))
    api.call('PUT', '/api/v1/code/file', {'folder': str(folder), 'path': 'main.py', 'content': 'print(6 * 7)\n',
                                          'base_mtime': r['mtime']})
    api.call('GET', '/api/v1/code/file' + _q(folder, path='../secret'), expect=403)
    job = api.post('/api/v1/code/run', {'folder': str(folder), 'path': 'main.py'})
    api.wait(lambda: api.get(f"/api/v1/code/jobs/{job['id']}")['state'] == 'exited', timeout=20)
    out = api.get(f"/api/v1/code/jobs/{job['id']}")['output']
    assert out[0]['text'].strip() == '42'
    cd = api.post('/api/v1/code/terminal', {'folder': str(folder), 'command': 'cd pkg'})
    assert cd['state'] == 'cd' and cd['cwd'] == str((folder / 'pkg').resolve())
    t = api.post('/api/v1/code/terminal', {'folder': str(folder), 'command': 'echo terminal-ok', 'cwd': cd['cwd']})
    api.wait(lambda: api.get(f"/api/v1/code/jobs/{t['id']}")['state'] == 'exited', timeout=20)
    assert 'terminal-ok' in api.get(f"/api/v1/code/jobs/{t['id']}")['output'][0]['text']
    assert 'pkg/util.py' in api.get('/api/v1/code/files' + _q(folder))['files']
    fmt = api.post('/api/v1/code/format', {'folder': str(folder), 'path': 'x.json', 'content': '{"a":1}'})
    assert fmt['content'] == '{\n  "a": 1\n}\n'


def test_paired_devices_use_the_code_page_by_default_and_only_the_engine_turns_it_back_on(hub, folder):
    # 0.13.2 (asked for): on by default, to continue the code from any paired device
    handle, api = hub
    phone = _pair(handle, api)
    assert phone.get('/api/v1/code')['allowed'] is True
    assert phone.post('/api/v1/code/open', {'path': str(folder)})['name'] == 'demo'
    phone.call('PUT', '/api/v1/settings', {'code_python': '/tmp/evil'}, expect=403)   # never from a paired device
    phone.call('PUT', '/api/v1/settings', {'code_remote': False})             # turning it off works from anywhere
    assert phone.get('/api/v1/code')['allowed'] is False
    phone.call('POST', '/api/v1/code/open', {'path': str(folder)}, expect=403)
    phone.call('PUT', '/api/v1/settings', {'code_remote': True}, expect=403)  # on again: not from a paired device
    api.call('PUT', '/api/v1/settings', {'code_remote': True})                # on the engine computer
    assert phone.get('/api/v1/code')['allowed'] is True


def test_the_folders_chat_works_in_the_folder_and_its_changes_wait_for_review(hub, folder):
    handle, api = hub
    api.post('/api/v1/code/open', {'path': str(folder)})
    chat = api.post('/api/v1/code/chat', {'folder': str(folder)})
    assert chat['created'] is True
    assert api.post('/api/v1/code/chat', {'folder': str(folder)})['id'] == chat['id']      # one chat per folder
    api.post(f"/api/v1/chats/{chat['id']}/send", {'text': 'make file helper.py with def two():\\n    return 2\\n',
                                                  'backend': 'fake', 'context': '[Code page] Open file: main.py (line 1)'})
    messages = _done(api, chat['id'])
    assert (folder / 'helper.py').read_text() == 'def two():\n    return 2\n'          # in the folder, no worktree
    assert messages[0]['content'].startswith('make file') and messages[0]['prompt'].startswith('[Code page]')
    agent = handle.engine.runs[chat['id']].backend
    assert agent.prompts[-1].startswith('[Code page] Open file: main.py')            # the context reached the model
    assert [f['name'] for f in messages[-1]['files']] == ['helper.py']
    changes = api.get('/api/v1/code/changes' + _q(folder))['changes']
    assert changes[0]['path'] == 'helper.py' and changes[0]['status'] == 'added'
    api.post('/api/v1/code/changes/reject', {'folder': str(folder), 'path': 'helper.py'})
    assert not (folder / 'helper.py').exists()
    instructions = (handle.engine.root / 'context' / f"{chat['id']}.md").read_text(encoding='utf8')
    assert "## Code page" in instructions and str(folder.resolve()) in instructions


def test_a_chat_shows_and_serves_only_the_files_listed_under_its_replies(hub, tmp_path):
    handle, api = hub
    chat = api.post('/api/v1/chats', {})
    api.post(f"/api/v1/chats/{chat['id']}/send", {'text': 'make file report.md with # Report', 'backend': 'fake'})
    messages = _done(api, chat['id'])
    files = messages[-1]['files']
    assert files[0]['name'] == 'report.md'
    body = api.get(f"/api/v1/chats/{chat['id']}/file?path=" + files[0]['path'])
    assert body == b'# Report'
    secret = tmp_path / 'home' / 'secret.txt'
    secret.parent.mkdir(parents=True, exist_ok=True)
    secret.write_text('no')
    api.call('GET', f"/api/v1/chats/{chat['id']}/file?path={secret}", expect=403)
    text = api.get(f"/api/v1/chats/{chat['id']}/file?path={files[0]['path']}&as=text")
    assert text['name'] == 'report.md'


# ------------------------------------------------------------------ settings and the web page
def test_code_settings_have_defaults_limits_and_a_page():
    from agent_hub import settings as s, settings_layout as layout
    assert s.DEFAULTS['code_remote'] is True and s.DEFAULTS['code_tab_size'] == 4 and s.DEFAULTS['code_wrap'] is True
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        out = s.save(Path(d), {'code_tab_size': 99, 'code_font_size': 2})
        assert out['code_tab_size'] == 8 and out['code_font_size'] == 9
        # 0.13.2: an install that saved the old default (off) is turned on once; turned off later, it stays off
        import json
        (Path(d) / 'settings.json').write_text(json.dumps({'code_remote': False}))
        assert s.load(Path(d))['code_remote'] is True
        out = s.save(Path(d), dict(s.load(Path(d)), code_remote=False))
        assert out['code_remote'] is False and s.load(Path(d))['code_remote'] is False
    assert layout.page('code')['title'] == 'Code'
    assert all(layout.SETTINGS[k][0] == 'code' for k in ('code_tab_size', 'code_wrap', 'code_remote', 'code_python'))


def test_the_web_page_has_the_code_page_and_loads_nothing_from_elsewhere():
    app = (WEB / 'js' / 'app.js').read_text(encoding='utf8')
    assert "views.code = new CodeView" in app and "'code', 'latex', 'slides', 'pdf', 'agents'].includes(parts[0])" in app
    for name in ('code.js', 'editor.js', 'highlight.js', 'preview.js'):
        text = (WEB / 'js' / name).read_text(encoding='utf8')
        assert 'http://' not in text.replace('http://www.w3.org', '') and 'cdn' not in text.lower()
    sys.path.insert(0, str(ROOT / 'tools'))
    import build_web
    assert [p for p in build_web.check_sources(WEB) if any(n in p for n in ('code.js', 'editor.js', 'highlight.js',
                                                                          'preview.js', 'chat.js'))] == []
    chat = (WEB / 'js' / 'chat.js').read_text(encoding='utf8')
    assert 'producedFiles(' in chat and 'openPreview' in chat


def test_pdf_and_blob_frames_are_allowed_but_nothing_else_from_outside():
    server = (ROOT / 'src' / 'agent_hub' / 'engine' / 'server.py').read_text(encoding='utf8')
    assert "frame-src 'self' blob:" in server and "default-src 'self'" in server


# ------------------------------------------------------------------ Windows: a briefly locked file is replaced after a retry
def test_replace_file_waits_for_a_briefly_locked_file_on_windows(tmp_path, monkeypatch):
    from agent_hub.agents import security
    calls = []

    def flaky(src, dst):
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError(5, 'Access is denied')
        os.replace(src, dst)
    fake_os = types.SimpleNamespace(name='nt', replace=flaky)
    monkeypatch.setattr(security, 'os', fake_os)
    monkeypatch.setattr(security.time, 'sleep', lambda s: None)
    (tmp_path / 'a').write_text('new')
    security.replace_file(tmp_path / 'a', tmp_path / 'b')
    assert (tmp_path / 'b').read_text() == 'new' and len(calls) == 3


def test_replace_file_does_not_hide_a_real_error_elsewhere(tmp_path, monkeypatch):
    from agent_hub.agents import security

    def denied(src, dst):
        raise PermissionError(13, 'denied')
    monkeypatch.setattr(security, 'os', types.SimpleNamespace(name='posix', replace=denied))
    with pytest.raises(PermissionError):
        security.replace_file(tmp_path / 'a', tmp_path / 'b')


# ------------------------------------------------------------------ in the browser
def test_code_page_in_the_browser_indent_run_and_review(hub, folder):
    from test_web_ui import _browser
    handle, api = hub
    pw, browser = _browser()
    try:
        ctx = browser.new_context(viewport={'width': 1400, 'height': 860})
        ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
        page = ctx.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(handle.url + '/#/code')
        page.wait_for_selector('.code-welcome', timeout=30000)
        page.fill('input[aria-label="Folder path"]', str(folder))
        page.keyboard.press('Enter')
        page.click('.tree-item >> text=main.py', timeout=30000)
        page.wait_for_selector('.ed-hl .l')
        page.click('.ed-ta')
        page.keyboard.press('Control+End')
        page.keyboard.type('for i in range(2):\nprint(i)\n')          # Enter after ":" indents the next line
        text = page.eval_on_selector('.ed-ta', 'e => e.value')
        assert 'for i in range(2):\n    print(i)\n    ' in text
        page.keyboard.press('F5')                                      # saves, then runs in the folder
        page.wait_for_selector('.out-line.s-ok', timeout=30000)
        out = page.inner_text('.console')
        assert 'hi' in out and '0' in out and '1' in out
        assert (folder / 'main.py').read_text().endswith('print(i)\n    ')
        page.wait_for_selector('.code-chat .composer textarea', timeout=30000)
        page.click('.code-chat .composer .model-pill')
        page.click('.picker-row[data-key="fake"]')
        page.fill('.code-chat .composer textarea', 'make file main.py with print("bye")\\nx = 1\\n')
        page.keyboard.press('Enter')
        page.wait_for_selector('.review .dl.add', timeout=30000)        # green: new, red: old
        assert page.locator('.review .dl.del').count() >= 1
        page.click('.review-head button:has-text("Reject all")')
        page.wait_for_selector('.ed-hl .l', timeout=30000)
        assert 'bye' not in (folder / 'main.py').read_text()
        assert not errors, errors
    finally:
        browser.close()
        pw.stop()


def test_a_file_the_agent_made_is_readable_in_the_chat(hub):
    from test_web_ui import _browser
    handle, api = hub
    pw, browser = _browser()
    try:
        ctx = browser.new_context(viewport={'width': 1280, 'height': 800})
        ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
        page = ctx.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(handle.url + '/')
        page.wait_for_selector('.sidebar .brand', timeout=30000)
        page.keyboard.press('Control+n')
        page.wait_for_selector('.chat .topbar h1 >> text=New chat', timeout=30000)
        page.click('.composer .model-pill')
        page.click('.picker-row[data-key="fake"]')
        page.fill('.composer textarea', 'make file notes.md with # Plan\\n\\n| a | b |\\n|---|---|\\n| 1 | 2 |\\n')
        page.keyboard.press('Enter')
        # 0.27 (asked by the user): a file a reply makes opens beside the chat by itself, as a tab — no copy inside the chat
        page.wait_for_selector('.preview-pane .doc-preview h1 >> text=Plan', timeout=30000)
        assert page.locator('.preview-pane .doc-preview td').count() == 2
        assert page.locator('.produced-preview').count() == 0
        assert page.locator('.preview-tab.on').inner_text().strip() == 'notes.md'
        page.click('.preview-pane button[aria-label="Close the preview"]')
        assert page.locator('.preview-pane').is_hidden()
        page.click('.produced-card')
        page.wait_for_selector('.preview-pane .doc-preview h1 >> text=Plan')                     # the card opens it again
        assert not errors, errors
    finally:
        browser.close()
        pw.stop()


# ------------------------------------------------------------------ 0.13.2: continue from another device
def test_the_server_command_turns_the_code_page_on_and_off(tmp_path, monkeypatch, capsys):
    """With Mona on a server every browser is a paired device: `agent-hub code allow|deny` decides there."""
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('AGENT_HUB_DATA', str(tmp_path / 'data'))
    from agent_hub.engine import runner
    from agent_hub.app import main
    monkeypatch.setattr(runner, 'data_root', lambda: tmp_path / 'data')       # the folder of the running engine
    handle = runner.start(tmp_path / 'data', detect=False, ticker=False)
    try:
        assert main(['code', 'deny']) == 0
        assert handle.engine.conf['code_remote'] is False
        assert 'not allowed' in capsys.readouterr().out
        assert main(['code', 'allow']) == 0
        assert handle.engine.conf['code_remote'] is True
        assert main(['code', 'status', '--python', '/usr/bin/python3']) == 0
        out = capsys.readouterr().out
        assert 'allowed' in out and '/usr/bin/python3' in out and handle.engine.conf['code_python'] == '/usr/bin/python3'
    finally:
        handle.stop()


def test_unsaved_edits_follow_you_to_another_device(hub, folder):
    handle, api = hub
    phone = _pair(handle, api)
    api.post('/api/v1/code/open', {'path': str(folder)})
    r = api.get('/api/v1/code/file' + _q(folder, path='main.py'))
    api.call('PUT', '/api/v1/code/draft', {'folder': str(folder), 'path': 'main.py', 'content': 'print("half done")\n',
                                           'base_mtime': r['mtime']})
    drafts = phone.get('/api/v1/code/drafts' + _q(folder))['drafts']        # at home, on the phone
    assert drafts['main.py']['content'] == 'print("half done")\n'
    assert (folder / 'main.py').read_text() == 'print("hi")\nx = 1\n'       # the file itself is untouched
    phone.call('PUT', '/api/v1/code/file', {'folder': str(folder), 'path': 'main.py', 'content': 'print("done")\n',
                                            'base_mtime': r['mtime']})
    assert api.get('/api/v1/code/drafts' + _q(folder))['drafts'] == {}      # saved: the draft is gone
    api.call('PUT', '/api/v1/code/draft', {'folder': str(folder), 'path': '../outside.py', 'content': 'x'}, expect=403)


def test_another_device_sees_the_last_run_and_the_draft(hub, folder):
    from test_web_ui import _browser
    handle, api = hub
    api.post('/api/v1/code/open', {'path': str(folder)})
    job = api.post('/api/v1/code/run', {'folder': str(folder), 'path': 'main.py'})      # run "at work"
    api.wait(lambda: api.get(f"/api/v1/code/jobs/{job['id']}")['state'] == 'exited', timeout=20)
    r = api.get('/api/v1/code/file' + _q(folder, path='main.py'))
    api.call('PUT', '/api/v1/code/draft', {'folder': str(folder), 'path': 'main.py',
                                           'content': 'print("hi")\nx = 2  # not saved yet\n', 'base_mtime': r['mtime']})
    phone = _pair(handle, api)
    pw, browser = _browser()
    try:
        ctx = browser.new_context(viewport={'width': 1200, 'height': 800})
        ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{phone.token}');"
                            f"localStorage.setItem('mona-code-folder', {str(folder)!r})")
        page = ctx.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(handle.url + '/#/code')                                    # "at home"
        page.wait_for_selector('.out-line.s-ok', timeout=30000)
        assert 'hi' in page.inner_text('.console') and 'Ran python main.py' in page.inner_text('.console')
        page.wait_for_selector('.code-tab .dirty-dot', timeout=30000)
        page.click('.code-tab:has-text("main.py")')
        page.wait_for_selector('.code-bar :text("Unsaved changes from your other device")')
        assert 'not saved yet' in page.eval_on_selector('.ed-ta', 'e => e.value')
        assert not errors, errors
    finally:
        browser.close()
        pw.stop()
