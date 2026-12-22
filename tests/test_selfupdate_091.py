"""0.9.1: one Update button that updates the engine where it runs (Docker, server service, desktop), from any paired
device; one-command installers; the side panel can always be brought back."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from agent_hub.engine import selfupdate  # noqa: E402


class FakeEvents:
    def __init__(self):
        self.sent = []

    def publish(self, kind, **data):
        self.sent.append((kind, data))


def fake_engine(runs=None):
    return SimpleNamespace(runs=runs or {}, events=FakeEvents(), handle=None)


RELEASE = {'version': '9.9.9', 'newer': True, 'wheel': 'agent_hub-9.9.9-py3-none-any.whl'}


def test_where_follows_the_environment(monkeypatch):
    monkeypatch.delenv('AGENT_HUB_CONTAINER', raising=False)
    monkeypatch.delenv('AGENT_HUB_HEADLESS', raising=False)
    assert selfupdate.where() == 'desktop'
    monkeypatch.setenv('AGENT_HUB_HEADLESS', '1')
    assert selfupdate.where() == 'server'
    monkeypatch.setenv('AGENT_HUB_CONTAINER', '1')
    assert selfupdate.where() == 'container'


def test_nothing_is_installed_while_agents_work(monkeypatch, tmp_path):
    called = []
    monkeypatch.setattr('agent_hub.updates.download', lambda *a: called.append(a))
    eng = fake_engine({'r': SimpleNamespace(chat_id='c', busy=True, state='running')})
    r = selfupdate.apply(eng, RELEASE, tmp_path)
    assert not r['ok'] and 'working' in r['error'] and not called


def test_container_update_goes_to_the_volume_and_restarts(monkeypatch, tmp_path):
    monkeypatch.setenv('AGENT_HUB_CONTAINER', '1')
    wheel = tmp_path / RELEASE['wheel']
    wheel.write_bytes(b'x')
    monkeypatch.setattr('agent_hub.updates.download', lambda release, folder: wheel)
    got, restarts = [], []
    monkeypatch.setattr(selfupdate, 'install_container', lambda w, v: (got.append((w, v)) or (True, '')))
    monkeypatch.setattr(selfupdate, 'restart_engine', lambda eng: restarts.append(eng))
    eng = fake_engine()
    r = selfupdate.apply(eng, RELEASE, tmp_path)
    assert r == {'ok': True, 'error': '', 'version': '9.9.9', 'where': 'container', 'restarting': True}
    assert got == [(wheel, '9.9.9')] and restarts == [eng]
    assert eng.events.sent and eng.events.sent[0][0] == 'engine.restarting'


def test_desktop_update_installs_here_without_stopping_the_engine(monkeypatch, tmp_path):
    monkeypatch.delenv('AGENT_HUB_CONTAINER', raising=False)
    monkeypatch.delenv('AGENT_HUB_HEADLESS', raising=False)
    monkeypatch.setattr('agent_hub.updates.download', lambda release, folder: tmp_path / 'w.whl')
    monkeypatch.setattr(selfupdate, 'install_here', lambda w: (True, ''))
    monkeypatch.setattr(selfupdate, 'restart_engine', lambda eng: pytest.fail('a desktop engine is not killed'))
    r = selfupdate.apply(fake_engine(), RELEASE, tmp_path)
    assert r == {'ok': True, 'error': '', 'version': '9.9.9'}


def test_failed_install_reports_and_does_not_restart(monkeypatch, tmp_path):
    monkeypatch.setenv('AGENT_HUB_HEADLESS', '1')
    monkeypatch.delenv('AGENT_HUB_CONTAINER', raising=False)
    monkeypatch.setattr('agent_hub.updates.download', lambda release, folder: tmp_path / 'w.whl')
    monkeypatch.setattr(selfupdate, 'install_here', lambda w: (False, 'no permission'))
    monkeypatch.setattr(selfupdate, 'restart_engine', lambda eng: pytest.fail('no restart after a failure'))
    r = selfupdate.apply(fake_engine(), RELEASE, tmp_path)
    assert not r['ok'] and 'no permission' in r['error']


def test_container_runs_a_newer_runtime_but_never_an_older_one(monkeypatch, tmp_path):
    from agent_hub import __version__
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('AGENT_HUB_CONTAINER', '1')
    monkeypatch.delenv('AGENT_HUB_RUNTIME', raising=False)
    rt = selfupdate.runtime_dir()
    (rt / 'venv' / 'bin').mkdir(parents=True)
    (rt / 'venv' / 'bin' / 'python').write_text('')
    import sys
    (rt / 'venv' / 'lib' / f'python{sys.version_info[0]}.{sys.version_info[1]}' / 'site-packages' / 'pip').mkdir(parents=True)      # 0.26.2: made with this Python
    execs = []
    monkeypatch.setattr(os, 'execve', lambda *a: execs.append(a))
    (rt / 'VERSION').write_text('0.0.1\n')                    # older than the image: the image wins
    selfupdate.use_runtime(['serve', '--container'])
    assert execs == []
    (rt / 'VERSION').write_text('99.0.0\n')
    selfupdate.use_runtime(['serve', '--container'])
    assert len(execs) == 1
    path, argv, env = execs[0]
    assert argv[1:] == ['-m', 'agent_hub', 'serve', '--container'] and env['AGENT_HUB_RUNTIME'] == '1'
    execs.clear()
    monkeypatch.setenv('AGENT_HUB_RUNTIME', '1')               # already the runtime: no loop
    selfupdate.use_runtime(['serve', '--container'])
    assert execs == []
    assert __version__


def test_server_install_refuses_a_root_owned_environment(monkeypatch, tmp_path):
    monkeypatch.setattr(os, 'access', lambda p, m: False)
    ok, msg = selfupdate.install_here(tmp_path / 'w.whl')
    assert not ok and 'install.sh --update' in msg


def test_the_install_route_is_open_to_paired_devices():
    text = (ROOT / 'src' / 'agent_hub' / 'engine' / 'api.py').read_text(encoding='utf8')
    line = [l for l in text.splitlines() if "'/api/v1/updates/install'" in l][0]
    assert 'local=True' not in line


def test_web_update_button_for_remote_devices():
    js = (ROOT / 'src' / 'agent_hub' / 'web' / 'src' / 'js' / 'settings.js').read_text(encoding='utf8')
    assert 'Update the server' in js and 'restartApp' in js and 'r.restarting' in js


def _bash() -> str:
    """bash; on Windows Git's bash (the one in System32 only starts WSL, which may have no Linux installed)."""
    import shutil
    if os.name == 'nt' and shutil.which('git'):
        git = Path(shutil.which('git')).resolve()
        for cand in (git.parents[1] / 'bin' / 'bash.exe', git.parents[1] / 'usr' / 'bin' / 'bash.exe',
                     git.parent / 'bash.exe'):
            if cand.is_file():
                return str(cand)
    return 'bash'


@pytest.mark.parametrize('name', ['install.sh', 'install-desktop.sh'])
def test_installers_are_valid_shell_and_shipped(name):
    path = ROOT / 'packaging' / name
    text = path.read_text(encoding='utf8').replace('\r\n', '\n')       # fed on stdin: works with any bash
    done = subprocess.run([_bash(), '-n'], input=text, text=True, capture_output=True)
    assert done.returncode == 0, done.stderr
    assert '@VERSION@' in path.read_text(encoding='utf8')
    assert name in (ROOT / 'tools' / 'build_dist.py').read_text(encoding='utf8')
    assert f'dist/{name}' in (ROOT / '.github' / 'workflows' / 'release.yml').read_text(encoding='utf8')


def test_server_installer_keeps_everything_local_and_updatable():
    text = (ROOT / 'packaging' / 'install.sh').read_text(encoding='utf8')
    assert '--host 127.0.0.1' in text and 'funnel' not in text.lower().replace('never funnel', '')
    assert 'chown -R "$SERVICE_USER:$SERVICE_USER" "$PREFIX/venv"' in text
    assert '127.0.0.1:$PORT:8765' in text and '--docker' in text


def test_side_panel_can_always_be_reopened(tmp_path, monkeypatch):
    pytest.importorskip('playwright')
    browsers = os.environ.get('PLAYWRIGHT_BROWSERS_PATH') or str(Path.home() / '.cache' / 'ms-playwright')
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('PLAYWRIGHT_BROWSERS_PATH', browsers)
    (tmp_path / 'home').mkdir()
    sys.path.insert(0, str(ROOT / 'tests'))
    from engine_helpers import Api, install_fake
    from agent_hub.engine.runner import start
    from playwright.sync_api import sync_playwright
    handle = start(tmp_path / 'data', detect=False, ticker=False)
    install_fake(handle.engine)
    api = Api(handle.url, handle.token())
    api.call('PUT', '/api/v1/settings', {'first_run_done': True, 'mode': 'local', 'sidebar': False})
    pw = sync_playwright().start()
    try:
        browser = pw.chromium.launch()
    except Exception as exc:
        pw.stop()
        handle.stop()
        pytest.skip(f'Chromium for Playwright is not installed: {exc}')
    try:
        page = browser.new_page(viewport={'width': 1280, 'height': 800})
        page.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
        page.goto(handle.url + '/')
        page.wait_for_selector('#app.no-sidebar')
        assert not page.is_visible('#app .sidebar')
        assert page.evaluate("document.querySelector('#app > main').getBoundingClientRect().width") > 1200
        toggle = page.locator('.menu-toggle:visible').first
        toggle.click()
        page.wait_for_selector('#app:not(.no-sidebar) .sidebar', state='visible')
        assert api.call('GET', '/api/v1/settings').get('sidebar') is True
    finally:
        browser.close()
        pw.stop()
        handle.stop()
