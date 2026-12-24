"""0.10 — Mona: stay signed in (pair once), add a device from any device, Auto routes to agents that can answer and
picks the model's strength by the request, Personalisation with the SPM Studio themes, the Mona look."""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'src' / 'agent_hub' / 'web' / 'src'

from engine_helpers import Api  # noqa: E402


@pytest.fixture
def hub(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    from agent_hub.engine.runner import start
    handle = start(tmp_path / 'data', detect=False, ticker=False)
    yield handle, Api(handle.url, handle.token())
    handle.stop()


def _raw(url, method='GET', headers=None):
    req = urllib.request.Request(url, method=method, headers=headers or {}, data=b'{}' if method == 'POST' else None)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, dict(r.headers), json.loads(r.read() or b'{}')
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), json.loads(e.read() or b'{}')


# ------------------------------------------------------------------ 1. pair once
def test_a_device_gets_its_sign_in_back_from_the_cookie(hub):
    handle, api = hub
    code = api.post('/api/v1/devices/pairing', {'name': 'iPhone'})['code']
    token = Api(handle.url, '').post('/api/v1/pair', {'code': code, 'name': 'iPhone'})['token']
    status, headers, _ = _raw(handle.url + '/api/v1/session', 'POST',
                              {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
    cookie = headers.get('Set-Cookie', '')
    assert status == 200 and cookie.startswith('agent_hub_device=' + token)
    assert 'HttpOnly' in cookie and 'SameSite=Strict' in cookie and 'Max-Age=34560000' in cookie
    assert 'Path=/api/v1/session' in cookie
    # the page lost its storage (iPhone home-screen app, closed browser): the cookie gives the token back
    jar = {'Cookie': 'agent_hub_device=' + token}
    status, headers, body = _raw(handle.url + '/api/v1/session', 'GET', jar)
    assert status == 200 and body['token'] == token and body['device']['name'] == 'iPhone'
    assert 'agent_hub_device=' + token in headers.get('Set-Cookie', '')                  # renewed
    # the cookie is not a way into the API: every other route still needs the header
    assert _raw(handle.url + '/api/v1/state', 'GET', jar)[0] == 401
    # no cookie, a wrong one, or a revoked device: nothing comes back
    assert _raw(handle.url + '/api/v1/session')[0] == 401
    assert _raw(handle.url + '/api/v1/session', 'GET', {'Cookie': 'agent_hub_device=wrong'})[0] == 401
    device = Api(handle.url, token).get('/api/v1/me')
    api.call('DELETE', f"/api/v1/devices/{device['id']}")
    status, headers, _ = _raw(handle.url + '/api/v1/session', 'GET', jar)
    assert status == 401 and 'Max-Age=0' in headers.get('Set-Cookie', '')
    # a POST without a valid token sets nothing; signing out clears it; the connection stays usable after a body
    assert _raw(handle.url + '/api/v1/session', 'POST', {'Content-Type': 'application/json'})[0] == 401
    assert 'Max-Age=0' in _raw(handle.url + '/api/v1/session', 'DELETE')[1].get('Set-Cookie', '')


def test_the_desktop_app_remembers_the_server_it_was_opened_with(tmp_path):
    from agent_hub import settings
    from agent_hub.app import remember_server
    conf = remember_server(tmp_path, 'https://host.example.org/')
    assert conf['mode'] == 'remote' and conf['remote_url'] == 'https://host.example.org'
    assert settings.load(tmp_path)['remote_url'] == 'https://host.example.org'          # kept for the next start
    assert remember_server(tmp_path, None)['mode'] == 'remote'                           # the icon: the same server
    assert settings.interface_choice(settings.load(tmp_path)) == (True, 'https://host.example.org')


def test_web_keeps_and_restores_the_sign_in():
    app = (WEB / 'js' / 'app.js').read_text(encoding='utf8')
    assert "api.get('/api/v1/session')" in app and "api.post('/api/v1/session')" in app
    assert "api.del('/api/v1/session')" in app


# ------------------------------------------------------------------ 2. add a device from any device
def test_any_paired_device_can_add_another(hub):
    handle, api = hub
    code = api.post('/api/v1/devices/pairing')['code']
    phone = Api(handle.url, Api(handle.url, '').post('/api/v1/pair', {'code': code, 'name': 'Phone'})['token'])
    r = phone.post('/api/v1/devices/pairing', {'base': 'https://host.example.org'})
    assert len(r['code']) == 8 and r['link'] == f"https://host.example.org/#pair={r['code']}"
    laptop = Api(handle.url, '').post('/api/v1/pair', {'code': r['code'], 'name': 'Laptop'})
    assert laptop['device']['name'] == 'Laptop'
    settings_js = (WEB / 'js' / 'settings.js').read_text(encoding='utf8')
    assert "button('Pair a device'" in settings_js and "button('New code'" in settings_js
    from agent_hub import settings_layout
    assert [p['key'] for p in settings_layout.PAGES][-5:] == ['personalization', 'devices', 'github', 'updates', 'about']   # 0.27: + GitHub (asked for)


# ------------------------------------------------------------------ 3. Auto mode
def test_signed_in_detection(tmp_path, monkeypatch):
    from agent_hub.scheduler import PROVIDER_KEYS, signed_in
    for k in PROVIDER_KEYS + ('CLAUDE_CODE_OAUTH_TOKEN', 'CODEX_API_KEY'):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(sys, 'platform', 'linux')
    assert signed_in('pi', tmp_path) == (True, '')                 # 0.24: Pi is unknown now (never detected)
    assert not signed_in('codex', tmp_path)[0] and not signed_in('claude-code', tmp_path)[0]
    (tmp_path / '.codex').mkdir()
    (tmp_path / '.codex' / 'auth.json').write_text('{"tokens": {}}')
    (tmp_path / '.claude').mkdir()
    (tmp_path / '.claude' / '.credentials.json').write_text('{"claudeAiOauth": {}}')
    assert signed_in('codex', tmp_path)[0] and signed_in('claude-code', tmp_path)[0]


def _agents(claude_ready=True):
    return [{'key': 'claude-code', 'kind': 'claude-code', 'label': 'Claude Code', 'group': 'anthropic', 'tools': True,
             'ready': claude_ready},
            {'key': 'codex', 'kind': 'codex', 'label': 'Codex', 'group': 'openai', 'tools': True}]


def test_the_default_model_is_the_first_signed_in_agent():
    """0.24: no Auto — a chat without a model uses the default of Settings, else the first signed-in agent."""
    from agent_hub import scheduler
    conf = {'limits': {'anthropic': 1, 'openai': 1}}
    assert scheduler.plan('auto', _agents(False), {}, conf)['backend'] == 'codex'
    assert scheduler.plan('auto', _agents(True), {}, conf)['backend'] == 'claude-code'
    assert scheduler.plan('', _agents(True), {}, dict(conf, default_backend='codex'))['backend'] == 'codex'
    # a model the user picks is never replaced
    assert scheduler.plan('claude-code', _agents(False), {}, conf, explicit=True)['backend'] == 'claude-code'


def test_the_chosen_version_and_effort_become_command_line_options():
    from agent_hub.engine.backends import choice_args
    assert choice_args('claude-code', 'sonnet', '') == (['--model', 'sonnet'], {})
    assert choice_args('claude-code', '', 'max') == ([], {'CLAUDE_CODE_EFFORT_LEVEL': 'max'})
    assert choice_args('codex', '', 'low') == (['-c', 'model_reasoning_effort="low"'], {})
    assert choice_args('claude-code', 'x; rm -rf /', '') == ([], {})
    assert choice_args('codex', '', 'extreme') == ([], {})
    assert choice_args('ollama', 'opus', 'high') == ([], {})


def test_a_sign_in_error_is_recognised_and_shown():
    from agent_hub.engine import core
    assert core.sign_in_error('Error: No API key found for the selected model. Use /login')
    assert core.sign_in_error('Not logged in · Please run /login')
    assert not core.sign_in_error('The file was not found.')
    events = []
    eng = SimpleNamespace(backends=_agents(True), events=SimpleNamespace(publish=lambda *a, **k: events.append(a)))
    assert core.Engine.mark_unready(eng, 'claude-code', 'No API key found') is True
    assert eng.backends[0]['ready'] is False and events == [('backends.changed',)]
    assert core.Engine.mark_unready(eng, 'claude-code', 'again') is False                # already known


# ------------------------------------------------------------------ 4. Personalisation and the Mona look
def test_themes_include_mona_and_every_spm_studio_theme():
    text = (WEB / 'js' / 'themes.js').read_text(encoding='utf8')
    themes = json.loads(text.split('export const THEMES = ', 1)[1].split(';\n', 1)[0])
    names = [t['name'] for t in themes]
    assert names[:2] == ['Mona', 'Mona Night']
    for spm in ('Clean Slate', 'Monolith', 'Porcelain', 'The Grid', 'Apricot', 'Ember', 'Imperial', 'Rebel',
                'Unibasel Light', 'Unibasel Dark'):
        assert spm in names, spm
    keys = set(themes[0]['vars'])
    assert all(set(t['vars']) == keys and all(re.fullmatch(r'#[0-9A-Fa-f]{6}', v) for v in t['vars'].values())
               for t in themes)
    assert themes[0]['vars']['--accent'] == '#141414' and themes[1]['vars']['--window'] == '#0E0E0E'
    from agent_hub import settings
    assert settings.DEFAULTS['theme_name'] == '' and settings.DEFAULTS['usage_icons'] == 'mona'


def test_the_theme_choice_is_kept(tmp_path):
    from agent_hub import settings
    settings.save(tmp_path, {'theme_name': 'ember'})
    assert settings.load(tmp_path)['theme_name'] == 'ember'


def _png(path):
    """(width, height, has_alpha, pixel(x, y) -> tuple): a small PNG reader (8-bit, not interlaced), so the test
    needs no image library."""
    import struct
    import zlib
    data = path.read_bytes()
    assert data[:8] == b'\x89PNG\r\n\x1a\n'
    pos, idat, head = 8, b'', None
    while pos < len(data):
        n, kind = struct.unpack('>I4s', data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + n]
        if kind == b'IHDR':
            head = struct.unpack('>IIBBBBB', chunk)
        elif kind == b'IDAT':
            idat += chunk
        pos += 12 + n
    w, hgt, depth, ctype, _c, _f, interlace = head
    assert depth == 8 and interlace == 0 and ctype in (2, 6)
    bpp = 3 if ctype == 2 else 4
    raw, stride, rows, prev = zlib.decompress(idat), w * bpp, [], bytearray(w * bpp)
    for y in range(hgt):
        f, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b, c = prev[i], prev[i - bpp] if i >= bpp else 0
            if f == 1:
                line[i] = (line[i] + a) & 255
            elif f == 2:
                line[i] = (line[i] + b) & 255
            elif f == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append(line)
        prev = line
    return w, hgt, ctype == 6, lambda x, y: tuple(rows[y][x * bpp:x * bpp + bpp]) + ((255,) if bpp == 3 else ())


def test_home_screen_icons_have_no_transparent_edge():
    for name in ('apple-touch-icon.png', 'icon-192.png', 'icon-512.png', 'icon-maskable-512.png'):
        w, hgt, _alpha, px = _png(WEB / 'img' / name)
        for xy in ((0, 0), (w - 1, 0), (0, hgt - 1), (w - 1, hgt - 1), (w // 2, 0), (0, hgt // 2)):
            assert px(*xy)[3] == 255, (name, xy)                                # opaque: nothing iOS fills with white
            assert max(px(*xy)[:3]) < 40, (name, xy)                            # Mona black to the edges
        assert max(px(w // 2, hgt // 2)[:3]) > 200                              # the white M
    assert _png(WEB / 'img' / 'apple-touch-icon.png')[:2] == (180, 180)
    html = (WEB / 'index.html').read_text(encoding='utf8')
    assert 'apple-mobile-web-app-title" content="Mona"' in html and '<title>Mona</title>' in html
    manifest = json.loads((WEB / 'manifest.webmanifest').read_text(encoding='utf8'))
    assert manifest['name'] == 'Mona' and manifest['background_color'] == '#141414'


def test_mona_assets_and_usage_meters():
    js = (WEB / 'js' / 'mona.js').read_text(encoding='utf8')
    meters = json.loads(js.split('export const METERS = ', 1)[1].split(';\n', 1)[0])
    assert set(meters) == {'fish', 'bowl', 'yarn'} and all(len(v) == 4 for v in meters.values())
    assert all(m.startswith('<svg') and 'currentColor' in m for v in meters.values() for m in v)
    usage = (WEB / 'js' / 'usage.js').read_text(encoding='utf8')
    assert "return 'fish'" in usage and "return 'bowl'" in usage and "return 'yarn'" in usage
    live = (WEB / 'js' / 'steps.js').read_text(encoding='utf8')                 # 0.26: the cat leads the live steps
    assert 'img/mona-thinking.gif' in live and 'Mona is thinking' in live
    assert 'new LiveSteps()' in (WEB / 'js' / 'chat.js').read_text(encoding='utf8')
    assert (WEB / 'img' / 'mona-thinking.gif').read_bytes()[:6] in (b'GIF89a', b'GIF87a')
    desktop = (ROOT / 'src' / 'agent_hub' / 'resources' / 'agent-hub.desktop').read_text(encoding='utf8')
    assert 'Name=Mona' in desktop and 'Icon=agent-hub' in desktop


def _until(check, seconds=8.0):
    import time
    end = time.time() + seconds
    while not check():
        assert time.time() < end, 'timed out'
        time.sleep(0.1)


def test_personalisation_in_the_browser(tmp_path, monkeypatch):
    pytest.importorskip('playwright')
    browsers = os.environ.get('PLAYWRIGHT_BROWSERS_PATH') or str(Path.home() / '.cache' / 'ms-playwright')
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('PLAYWRIGHT_BROWSERS_PATH', browsers)
    (tmp_path / 'home').mkdir()
    from engine_helpers import install_fake
    from agent_hub.engine.runner import start
    from playwright.sync_api import sync_playwright
    handle = start(tmp_path / 'data', detect=False, ticker=False)
    install_fake(handle.engine)
    api = Api(handle.url, handle.token())
    api.call('PUT', '/api/v1/settings', {'first_run_done': True, 'mode': 'local'})
    pw = sync_playwright().start()
    try:
        browser = pw.chromium.launch()
    except Exception as exc:
        pw.stop()
        handle.stop()
        pytest.skip(f'Chromium for Playwright is not installed: {exc}')
    try:
        page = browser.new_page(viewport={'width': 1280, 'height': 800})
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
        page.goto(handle.url + '/#/settings/personalization')
        page.wait_for_selector('.theme-card')
        assert page.locator('.mona-wordmark svg').count() >= 1
        page.locator('.theme-card').filter(has=page.locator('strong', has_text=re.compile('^Mona Night$'))).click()
        api.wait(lambda: api.get('/api/v1/settings')['theme_name'] == 'mona-night', timeout=10)
        css = "getComputedStyle(document.documentElement).getPropertyValue('--window').trim()"
        _until(lambda: page.evaluate(css).upper() == '#0E0E0E')               # applied once saved
        page.reload()                                                     # still chosen when opened again
        page.wait_for_selector('.theme-card.active')
        _until(lambda: page.evaluate(css).upper() == '#0E0E0E')
        assert page.inner_text('.theme-card.active strong') == 'Mona Night'
        # another device: the same choice
        fresh = browser.new_page()
        fresh.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
        fresh.goto(handle.url + '/#/chat')
        fresh.wait_for_selector('.mona-wordmark')
        _until(lambda: fresh.evaluate(css).upper() == '#0E0E0E')
        assert not errors, errors
    finally:
        browser.close()
        pw.stop()
        handle.stop()
