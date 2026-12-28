"""The web interface in a headless browser (Playwright + Chromium) and in Qt WebEngine (the app window / SPM
Studio panel). Skipped, with the reason, only when the browser or Qt WebEngine cannot run on this machine."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

from engine_helpers import Api, install_fake

ROOT = Path(__file__).resolve().parents[1]


def _default_browsers() -> str:
    """Playwright's own browser folder for this OS, fixed now — the fixtures change HOME afterwards."""
    if sys.platform == 'win32':
        return str(Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData' / 'Local')) / 'ms-playwright')
    if sys.platform == 'darwin':
        return str(Path.home() / 'Library' / 'Caches' / 'ms-playwright')
    return str(Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache') / 'ms-playwright')


os.environ.setdefault('PLAYWRIGHT_BROWSERS_PATH', _default_browsers())


def _browser():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip('playwright is not installed (pip install playwright && playwright install chromium)')
    pw = sync_playwright().start()
    try:
        browser = pw.chromium.launch()
    except Exception as exc:                                  # no Chromium downloaded on this machine
        pw.stop()
        pytest.skip(f'Chromium for Playwright is not available: {str(exc).splitlines()[0]}')
    return pw, browser


def _wait(page, api, selector, timeout=30000, trace=None):
    """page.wait_for_selector that, on a timeout, says what the page and the engine showed (for CI-only failures)."""
    try:
        return page.wait_for_selector(selector, timeout=timeout)
    except Exception as exc:
        try:
            chats = api.get('/api/v1/chats').get('chats', [])
            cid = chats[0]['id'] if chats else ''
            c = api.get(f'/api/v1/chats/{cid}') if cid else {}
            engine = {'messages': [(m.get('role'), (m.get('content') or '')[:60]) for m in c.get('messages', [])],
                      'run': {k: (c.get('run') or {}).get(k) for k in ('state', 'approvals', 'partial')}}
            shown = page.inner_text('.chat')[:1500]
            composer = page.get_attribute('.send-btn', 'aria-label')
        except Exception as inner:
            engine, shown, composer = repr(inner), '', ''
        raise AssertionError(f'{selector} did not show: {exc}\nengine: {engine}\nsend button: {composer}\n'
                             f'live events and page errors: {(trace or [])[-60:]}\npage:\n{shown}') from None


def _trace(page):
    """What the page received on its event stream (type, chat, seq, resync) and its errors, for _wait's report."""
    import json as _json
    seen = []
    def frame(payload):
        try:
            data = _json.loads(payload)
        except Exception:
            return
        for e in (data if isinstance(data, list) else data.get('events', [data])):
            if isinstance(e, dict):
                seen.append((e.get('type'), str(e.get('chat', ''))[:6], e.get('seq'), e.get('state') or e.get('resync')))
    page.on('websocket', lambda ws: (seen.append(('ws open',)), ws.on('framereceived', frame),
                                     ws.on('close', lambda _ws: seen.append(('ws closed',)))))
    page.on('pageerror', lambda e: seen.append(('page error', str(e)[:200])))
    return seen


@pytest.fixture
def served(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('USERPROFILE', str(tmp_path / 'home'))
    from agent_hub.engine.runner import start
    handle = start(tmp_path / 'data', detect=False, ticker=False)
    install_fake(handle.engine)
    api = Api(handle.url, handle.token())
    api.call('PUT', '/api/v1/settings', {'first_run_done': True, 'mode': 'local'})
    yield handle, api
    handle.stop()


def test_chat_send_reply_and_approval_in_the_browser(served):
    handle, api = served
    pw, browser = _browser()
    try:
        ctx = browser.new_context(viewport={'width': 1280, 'height': 800})
        ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
        page = ctx.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        trace = _trace(page)
        page.goto(handle.url + '/')
        _wait(page, api, '.sidebar .brand', trace=trace)
        page.keyboard.press('Control+n')
        _wait(page, api, '.composer textarea', trace=trace)
        _wait(page, api, '.chat .topbar h1 >> text=New chat', trace=trace)      # the new chat is open (not still loading)
        page.click('.composer .model-pill')                              # 0.5: the model picker is a pill + list
        page.click('.picker-row[data-key="fake"]')
        page.fill('.composer textarea', 'hello from the browser')
        page.keyboard.press('Enter')
        _wait(page, api, '.msg.assistant .body >> text=Part 3 of the answer', trace=trace)
        # the reply is finished (send button back): Enter during a running turn does nothing, by design
        _wait(page, api, '.composer [aria-label="Send"]', trace=trace)
        page.fill('.composer textarea', 'now push it')
        page.keyboard.press('Enter')
        _wait(page, api, '.approval-card', trace=trace)
        assert 'always asks' in page.inner_text('.approval-card')
        assert page.locator('.approval-card button:has-text("Always allow")').count() == 0   # outbound: no "always"
        page.click('.approval-card button:has-text("Allow")')
        _wait(page, api, '.msg.assistant .body >> text=Pushed.', trace=trace)
        page.keyboard.press('Control+2')
        _wait(page, api, '.cal-body > *', trace=trace)
        page.keyboard.press('Control+3')
        page.fill('input[aria-label="Quick add"]', 'Buy sample holders today #lab')
        page.keyboard.press('Enter')
        _wait(page, api, '.task >> text=Buy sample holders', trace=trace)
        page.keyboard.press('Control+,')
        _wait(page, api, '.settings-nav', trace=trace)
        page.click('.settings-nav >> text=Mode & server')                # 0.5: paired devices are in Mode & server
        page.click('text=Pair a device')
        _wait(page, api, '.code-big', trace=trace)
        assert not errors, errors
    finally:
        browser.close()
        pw.stop()


def test_phone_layout_pairing_and_drawer(served):
    handle, api = served
    pw, browser = _browser()
    try:
        code = api.post('/api/v1/devices/pairing', {'name': 'iPhone'})['code']
        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True)
        page = ctx.new_page()
        page.goto(f'{handle.url}/#pair={code}')                 # the QR code's link
        page.wait_for_selector('.sidebar .brand', state='attached', timeout=15000)
        assert page.locator('.sidebar').bounding_box()['x'] < 0          # the drawer is closed on a phone
        page.click('.menu-toggle')
        page.wait_for_timeout(400)
        assert page.locator('.sidebar').bounding_box()['x'] >= 0
        devices = api.get('/api/v1/devices')['devices']
        assert any(d['kind'] == 'paired' for d in devices)                # paired through the QR link
        manifest = page.evaluate("fetch('/manifest.webmanifest').then(r => r.json())")
        assert manifest['display'] == 'standalone' and any(i['sizes'] == '512x512' for i in manifest['icons'])
    finally:
        browser.close()
        pw.stop()


QT_EMBED = r'''
import sys, json
sys.path.insert(0, sys.argv[1])
from PySide6.QtCore import Qt, QCoreApplication, QTimer
QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_UseSoftwareOpenGL)
from PySide6.QtWidgets import QApplication, QMainWindow
app = QApplication(['test'])
from agent_hub import host
class SPMLike(host.Host):
    name, label = 'spm', 'SPM-like host'
    def colors(self):
        return {'window': '#101418', 'surface': '#1b2026', 'text': '#e8eaed', 'accent': '#3b82f6'}
    def scientific_context(self):
        return 'scan: test.sxm 512x512'
host.set_host(SPMLike())
from agent_hub.shell import EngineLink, HubWebDock
main = QMainWindow(); main.resize(1400, 860)
from PySide6.QtWidgets import QLabel
central = QLabel('SPM Studio (scan view)'); central.setAlignment(Qt.AlignmentFlag.AlignCenter); main.setCentralWidget(central)
link = EngineLink().open()
dock = HubWebDock(link, main)
main.show()
out = {}
dock.ask('Explain this scan', send=False)               # asked before the page has loaded: queued, not lost
def probe():
    js = ("JSON.stringify({ui: !!document.querySelector('.sidebar, .panel'), host: document.documentElement.classList.contains('in-host'),"
          "accent: getComputedStyle(document.documentElement).getPropertyValue('--accent').trim(),"
          "asked: (document.querySelector('.composer textarea') || {}).value || ''})")
    dock.web.page.runJavaScript(js, lambda r: out.update(json.loads(r or '{}')))
def finish():
    try:
        out['floating_before'] = dock.isFloating(); dock.detach(show=False); out['floating'] = dock.isFloating()
        dock.redock(); out['docked_again'] = not dock.isFloating()
        dock.toggle(); out['hidden'] = not dock.is_open(); dock.toggle(); out['shown'] = dock.is_open()
        main.screen().grabWindow(main.winId()).save(sys.argv[2])
        print('RESULT', json.dumps(out), flush=True)
    finally:
        link.close(); app.quit()
QTimer.singleShot(9000, probe); QTimer.singleShot(11000, finish)
app.exec()
'''


def test_embedded_in_a_host_window_with_qt_webengine(tmp_path):
    """SPM Studio embedding: the docked panel shows the same interface with the host theme, detach / re-dock."""
    try:
        import PySide6.QtWebEngineWidgets  # noqa: F401
    except ImportError:
        pytest.skip('Qt WebEngine is not installed (PySide6-Addons)')
    import shutil
    script = tmp_path / 'embed.py'
    script.write_text(QT_EMBED)
    hub = tmp_path / 'data' / 'hub'
    hub.mkdir(parents=True)
    (hub / 'settings.json').write_text('{"first_run_done": true, "mode": "local"}')
    from agent_hub.store import Store                      # existing chats: the page first opens one of them
    store = Store(hub)
    for i in range(3):
        c = store.new_chat(title=f'Earlier chat {i}')
        store.add_message(c['id'], 'user', 'hello')
    xvfb = shutil.which('xvfb-run')                     # a virtual X server renders WebEngine like a desktop
    env = dict(os.environ, QT_QPA_PLATFORM='xcb' if xvfb else 'offscreen', AGENT_HUB_DATA=str(tmp_path / 'data'),
               QTWEBENGINE_CHROMIUM_FLAGS='--disable-gpu --no-sandbox', QT_QUICK_BACKEND='software',
               LIBGL_ALWAYS_SOFTWARE='1')
    shot = ROOT / 'docs' / 'screenshots' / 'spm-embedded-panel.png' if os.environ.get('AGENT_HUB_SHOTS') else tmp_path / 'p.png'
    cmd = [sys.executable, str(script), str(ROOT / 'src'), str(shot)]
    if xvfb:
        cmd = [xvfb, '-a', '-s', '-screen 0 1400x900x24'] + cmd
    r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=120)
    line = next((x for x in r.stdout.splitlines() if x.startswith('RESULT ')), '')
    if not line:
        if r.returncode < 0 or r.returncode == 133:
            pytest.skip('Qt WebEngine cannot render on this machine (no usable OpenGL in the offscreen platform): '
                        f'exit {r.returncode}')
        raise AssertionError(r.stdout[-2000:] + r.stderr[-2000:])
    import json
    out = json.loads(line[7:])
    assert out['ui'] and out['host'], out
    assert out['accent'] == '#3b82f6'                       # the host theme reached the page through the bridge
    assert out['floating'] and out['docked_again'] and not out['floating_before']
    assert out['hidden'] and out['shown']                   # the native dock's interface (toggle / is_open)
    assert out['asked'] == 'Explain this scan'               # a host's question reaches a new chat


def test_any_file_shows_a_card_and_project_files_page(served, tmp_path):
    """0.8: a spreadsheet and a PDF dropped on the message box show cards (type, size, ready); after sending, the
    message keeps them; the project files page lists instructions, playbooks, templates and the private values."""
    handle, api = served
    sys.path.insert(0, str(ROOT / 'tests'))
    from test_files_08 import make_ods, make_odt
    ods = make_ods(tmp_path / 'claim.ods')
    project = api.post('/api/v1/projects', {'name': 'Admin'})
    api.call('PUT', f"/api/v1/projects/{project['id']}/library/file",
             {'path': 'playbooks/order.md', 'content': '# Order\nSigned by {{me.name}} for {{supplier.name}}'})
    api.call('POST', f"/api/v1/projects/{project['id']}/library/upload?name=order.odt",
             raw=make_odt(tmp_path / 'order.odt').read_bytes(), headers={'Content-Type': 'application/octet-stream'})
    chat = api.post('/api/v1/chats', {'backend': 'fake-chat', 'project': project['id'], 'title': 'Expenses'})
    pw, browser = _browser()
    try:
        ctx = browser.new_context(viewport={'width': 1280, 'height': 860})
        ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
        page = ctx.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(handle.url + f"/#/chat/{chat['id']}")
        page.wait_for_selector('.composer textarea')
        page.set_input_files('.composer input[type=file]', [str(ods)])
        page.wait_for_selector('.attachments .file-card.ready')
        card = page.inner_text('.attachments .file-card')
        assert 'claim.ods' in card and 'Spreadsheet' in card and '2 sheets' in card
        page.fill('.composer textarea', 'please fill this')
        page.keyboard.press('Enter')
        page.wait_for_selector('.msg.user .msg-files .file-card')
        page.wait_for_selector('.msg.assistant')
        assert page.inner_text('.msg.user .bubble') == 'please fill this'           # not the extracted text
        page.goto(handle.url + f"/#/project/{project['id']}")
        page.wait_for_selector('.project-page .values-table')
        text = page.inner_text('.project-page')
        assert 'order.md' in text and 'order.odt' in text and 'me.name' in text and 'supplier.name' in text
        assert 'never in a shared project' in text
        assert not errors, errors
    finally:
        browser.close()
        pw.stop()


def test_reply_survives_a_refetch_during_the_reply(served):
    """0.11.1: the page fetched the chat while a reply came in; the older copy replaced the reply, which vanished
    until the next reload (macOS CI showed it). The chat GET here is answered late, after the reply."""
    handle, api = served
    pw, browser = _browser()
    try:
        ctx = browser.new_context(viewport={'width': 1280, 'height': 800})
        ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
        page = ctx.new_page()
        armed = {'on': False}
        def slow(route):
            if armed['on'] and route.request.method == 'GET' and re.search(r'/api/v1/chats/[^/?]+$', route.request.url):
                armed['on'] = False
                body = route.fetch().body()           # the chat as it is now, delivered after the reply
                time.sleep(2.5)
                return route.fulfill(status=200, body=body, headers={'Content-Type': 'application/json'})
            route.continue_()
        page.route('**/api/v1/**', slow)
        page.goto(handle.url + '/')
        page.wait_for_selector('.sidebar .brand')
        page.keyboard.press('Control+n')
        page.wait_for_selector('.chat .topbar h1 >> text=New chat')
        page.click('.composer .model-pill'); page.click('.picker-row[data-key="fake"]')
        page.fill('.composer textarea', 'first'); page.keyboard.press('Enter')
        page.wait_for_selector('.msg.assistant .body >> text=Part 3 of the answer')
        page.wait_for_selector('.composer [aria-label="Send"]')
        armed['on'] = True
        page.fill('.composer textarea', 'second'); page.keyboard.press('Enter')
        page.evaluate("window.dispatchEvent(new HashChangeEvent('hashchange'))")   # the page refetches the chat
        page.locator('.msg.assistant').nth(1).wait_for(timeout=20000)
        page.wait_for_selector('.composer [aria-label="Send"]', timeout=20000)
    finally:
        browser.close(); pw.stop()


def test_latex_and_presentations_pages_in_the_browser(served):
    """0.18: LaTeX (compiles once, shows the PDF and the logs, no compile loop) and Presentations (slides, LaTeX box,
    shapes, exports) work in the browser."""
    import shutil
    handle, api = served
    pw, browser = _browser()
    try:
        ctx = browser.new_context(viewport={'width': 1400, 'height': 900}, accept_downloads=True)
        ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
        # 0.21.2: an export asks where first in a browser that has a "Save as" picker (tests/test_save_0211.py);
        # this one has none, as most do: the file goes to its download folder
        ctx.add_init_script("Object.defineProperty(window, 'showSaveFilePicker', { value: undefined });")
        page = ctx.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(handle.url + '/#/latex')                      # 0.24: LaTeX has its own page with every project
        _wait(page, api, '.home-choice:has-text("New project")')
        assert page.locator('.nav-item[data-view="latex"]').count() == 1
        page.click('.home-choice:has-text("New project")')
        page.fill('.overlay input[type=text]', 'Paper')
        page.click('.overlay button:has-text("Create")')
        _wait(page, api, '.ed-ta')
        assert page.locator('.nav-item[data-view="latex"].active').count() == 1
        if shutil.which('latexmk') or shutil.which('pdflatex'):
            _wait(page, api, '.latex-pdf-pages .pdf-page canvas', timeout=120000)     # compiled by itself: the live PDF
            page.wait_for_timeout(1500)
            starts = []
            page.on('request', lambda r: starts.append(r.url) if r.method == 'POST' and r.url.endswith('/latex/compile') else None)
            page.wait_for_timeout(3000)
            assert starts == [], 'the page keeps starting compilations'
            page.click('button:has-text("Logs")')
            _wait(page, api, '.log-head')
        page.click('.topbar .back-btn')                         # the way back to the list
        _wait(page, api, '.proj-card:has-text("Paper")')
        page.goto(handle.url + '/#/slides')
        _wait(page, api, '.home-choice:has-text("New presentation")')
        page.click('.home-choice:has-text("New presentation")')
        page.fill('input[aria-label="Presentation name"]', 'Talk')
        page.click('.overlay button:has-text("Create")')
        _wait(page, api, '.slide-stage .slide-page')
        page.click('.doc-ribbon button:has-text("New slide")')
        page.click('.doc-ribbon button:has-text("Shape")')
        page.click('.menu-item:has-text("Arrow")')
        with page.expect_download(timeout=60000) as d:
            page.click('button:has-text("File")')
            page.click('.menu-item:has-text("Export as .pptx")')
        assert d.value.suggested_filename == 'Talk.pptx'
        decks = api.get('/api/v1/docs/slides')['decks']
        assert [d['title'] for d in decks] == ['Talk'], decks
        assert not errors, errors
    finally:
        browser.close()
        pw.stop()


def test_a_message_typed_while_mona_works_joins_the_task(served):
    """0.20: Enter during a running task adds the message to it (shown as waiting), and it is answered after the
    step; the button is Send while there is text, Stop when the box is empty."""
    handle, api = served
    pw, browser = _browser()
    try:
        ctx = browser.new_context(viewport={'width': 1300, 'height': 850})
        ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
        page = ctx.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(handle.url + '/')
        _wait(page, api, '.composer textarea')
        page.fill('.composer textarea', 'a slow task please')
        page.keyboard.press('Enter')
        _wait(page, api, '.msg.assistant .body.streaming')
        assert page.get_attribute('.send-btn', 'aria-label') == 'Stop'
        page.fill('.composer textarea', 'and keep the old option')
        assert page.get_attribute('.send-btn', 'aria-label') == 'Send'
        page.keyboard.press('Enter')
        _wait(page, api, '.msg.user.added:has-text("and keep the old option")')
        assert page.locator('.msg.user.added button:has-text("Send now")').count() == 1
        chats = api.get('/api/v1/chats')['chats']
        api.wait(lambda: len([m for m in api.get(f"/api/v1/chats/{chats[0]['id']}")['messages']
                              if m['role'] == 'assistant']) == 2, timeout=30)
        page.wait_for_selector('.msg.user.added', state='detached', timeout=15000)
        users = [m for m in api.get(f"/api/v1/chats/{chats[0]['id']}")['messages'] if m['role'] == 'user']
        assert [m.get('display') or m['content'] for m in users] == ['a slow task please', 'and keep the old option']
        assert not errors, errors
    finally:
        browser.close()
        pw.stop()
