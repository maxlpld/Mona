"""0.14 — every switch and every choice of the app, turned on and off again, never leaves the app blank.

Turning on "Suggest from chats" (Settings › Purrview) scrolled the whole window to the switch's hidden checkbox:
the app moved out of sight and stayed blank until a restart. This test goes through every settings page and the
other pages, flips every switch on and back off, changes every choice and back, and after each one checks that the
window has not moved, that the page is still drawn and that nothing failed."""
from __future__ import annotations

import os

import pytest

from engine_helpers import Api, install_fake
from test_web_ui import _browser

PAGES = ['general', 'accounts', 'agents', 'routing', 'permissions', 'privacy', 'mode', 'research', 'commands', 'code', 'skills',
         'calendar', 'todo', 'email', 'voice', 'newspaper', 'personalization', 'devices', 'updates', 'about']
# switches that would leave the test's engine unusable (not broken: they do what they say)
SKIP_LABELS = ('Listen on every network interface', 'Use from paired devices')

STATE = '''() => {
  const root = document.scrollingElement;
  const main = document.querySelector('main.main');
  const r = main ? main.getBoundingClientRect() : { top: -1, height: 0 };
  return { scroll: (root.scrollTop || 0) + (root.scrollLeft || 0) + window.scrollX + window.scrollY,
           top: Math.round(r.top), height: Math.round(r.height), text: main ? main.innerText.length : 0 };
}'''


@pytest.fixture
def hub(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    from agent_hub.engine.runner import start
    handle = start(tmp_path / 'data', detect=False, ticker=False)
    install_fake(handle.engine)
    api = Api(handle.url, handle.token())
    api.call('PUT', '/api/v1/settings', {'first_run_done': True, 'mode': 'local'})
    yield handle, api
    handle.stop()


def _check(page, where, errors):
    s = page.evaluate(STATE)
    assert s['scroll'] == 0, f'{where}: the window scrolled by {s["scroll"]} px (the app would look blank)'
    assert s['top'] == 0 and s['height'] > 200, f'{where}: the page moved out of sight ({s})'
    assert s['text'] > 20, f'{where}: the page is empty'
    assert not errors, f'{where}: {errors}'


def _close_dialogs(page):
    for _ in range(3):
        if not page.locator('.overlay').count():
            return
        page.keyboard.press('Escape')
        page.wait_for_timeout(150)


def test_every_switch_on_and_off_keeps_the_app_on_screen(hub):
    handle, api = hub
    pw, browser = _browser()
    try:
        page = browser.new_context(viewport={'width': 1280, 'height': 800}).new_page()
        page.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        flipped = 0
        for key in PAGES:
            page.goto(f'{handle.url}/#/settings/{key}')
            page.wait_for_selector('.settings-page .settings-section', timeout=30000)
            page.wait_for_timeout(600)                                  # the sections that load their content
            page.evaluate("() => document.querySelectorAll('.settings-page details').forEach((d) => { d.open = true; })")
            _check(page, key, errors)
            n = page.locator('.settings-page label.toggle').count()
            for i in range(n):
                toggles = page.locator('.settings-page label.toggle')
                if i >= toggles.count():
                    break
                t = toggles.nth(i)
                label = t.inner_text().split('\n')[0]
                if any(s in label for s in SKIP_LABELS) or t.locator('input').is_disabled() or not t.is_visible():
                    continue
                for turn in ('on/off', 'back'):
                    t.scroll_into_view_if_needed()
                    t.locator('.switch').click()
                    page.wait_for_timeout(250)
                    _close_dialogs(page)
                    _check(page, f'{key} › "{label}" ({turn})', errors)
                    page.evaluate("() => document.querySelectorAll('.settings-page details').forEach((d) => { d.open = true; })")
                    toggles = page.locator('.settings-page label.toggle')
                    if i >= toggles.count():
                        break
                    t = toggles.nth(i)
                    if not t.is_visible() or t.locator('input').is_disabled():
                        break
                flipped += 1
            for i in range(page.locator('.settings-page select').count()):
                sel = page.locator('.settings-page select').nth(i)
                if sel.is_disabled() or not sel.is_visible():
                    continue
                values = sel.evaluate('s => [...s.options].map(o => o.value)')
                first = sel.input_value()
                other = next((v for v in values if v != first), None)
                if other is None:
                    continue
                for v in (other, first):
                    sel = page.locator('.settings-page select').nth(i)
                    if not sel.count():
                        break
                    sel.select_option(v)
                    page.wait_for_timeout(200)
                    _close_dialogs(page)
                    _check(page, f'{key} › choice {i} = {v}', errors)
        assert flipped > 40, flipped                                   # the test really went through them
        for view in ('chat', 'calendar', 'todo', 'notes', 'mail', 'paper', 'code'):
            page.goto(f'{handle.url}/#/{view}')
            page.wait_for_timeout(800)
            _check(page, view, errors)
            for i in range(min(page.locator('main input[type=checkbox]').count(), 12)):
                box = page.locator('main input[type=checkbox]').nth(i)
                if not box.is_visible() and not box.evaluate('b => !!b.closest("label")'):
                    continue
                box.evaluate('b => b.closest("label") ? b.closest("label").click() : b.click()')
                page.wait_for_timeout(200)
                _close_dialogs(page)
                _check(page, f'{view} › checkbox {i}', errors)
    finally:
        browser.close()
        pw.stop()


def test_the_window_comes_back_even_when_something_scrolls_it(hub):
    """The guard: whatever scrolls the app's window (a browser, an extension), it goes back at once."""
    handle, api = hub
    pw, browser = _browser()
    try:
        page = browser.new_context(viewport={'width': 1200, 'height': 700}).new_page()
        page.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
        page.goto(f'{handle.url}/#/settings/newspaper')
        page.wait_for_selector('.settings-page .settings-section', timeout=30000)
        page.evaluate('''() => { const tall = document.createElement('div'); tall.style.height = '5000px';
                                 document.body.append(tall); document.scrollingElement.scrollTop = 1500; }''')
        page.wait_for_timeout(200)
        assert page.evaluate(STATE)['scroll'] == 0
    finally:
        browser.close()
        pw.stop()


@pytest.mark.skipif(os.name == 'nt', reason='same page on every system; one run is enough')
def test_the_hidden_controls_cannot_leave_their_box():
    from pathlib import Path
    css = (Path(__file__).resolve().parents[1] / 'src' / 'agent_hub' / 'web' / 'src' / 'css' / 'app.css').read_text()
    assert '.toggle { display: flex; align-items: flex-start; gap: 10px; margin: 10px 0; cursor: pointer; position: relative; }' in css
    assert '.sr-only { position: fixed;' in css
