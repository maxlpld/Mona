"""0.29 in the browser: the Astrophoto page — import, the steps and their sliders, undo, crop, the 1:1 view, export —
and the picture beside a chat, which follows what Mona changes. Chromium and a made-up sky."""
from __future__ import annotations

import time
import urllib.parse

import pytest

from test_astro_029 import sky, tiff_bytes
from test_web_ui import _browser, served  # noqa: F401

B = '/api/v1/astro'


def wait(fn, seconds=20.0):
    end = time.time() + seconds
    while time.time() < end:
        got = fn()
        if got:
            return got
        time.sleep(0.1)
    raise AssertionError('timed out')


def add(api, name='Rosette.tif', h=300, w=480):
    data = tiff_bytes(sky(h, w))
    r = api.call('POST', f'{B}/upload?offset=0', raw=data, headers={'Content-Type': 'application/octet-stream'})
    return api.post(B + '/import', {'upload': r['upload'], 'name': name})['id']


def recipe(api, pid):
    return api.get(f'{B}/{urllib.parse.quote(pid)}')['recipe']


@pytest.fixture
def page(served):  # noqa: F811
    handle, api = served
    pw, browser = _browser()
    ctx = browser.new_context(viewport={'width': 1400, 'height': 900}, accept_downloads=True)
    ctx.add_init_script(f"if (location.origin !== 'null') localStorage.setItem('agent-hub-token', '{api.token}')")
    p = ctx.new_page()
    p.set_default_timeout(20000)
    p.errors = []
    p.on('pageerror', lambda e: p.errors.append(str(e)))
    yield p
    browser.close()
    pw.stop()


def test_the_page_lists_pictures_and_imports_more(page, served, tmp_path):  # noqa: F811
    handle, api = served
    add(api, 'Pleiades.tif')
    page.goto(handle.url + '/#/astro')
    page.wait_for_selector('.proj-card:has-text("Pleiades")')
    assert page.locator('.nav-item[data-view="astro"]').count() == 1
    f = tmp_path / 'Veil.tif'
    f.write_bytes(tiff_bytes(sky(120, 200)))
    with page.expect_file_chooser() as fc:
        page.click('text=Import a picture')
    fc.value.set_files(str(f))
    page.wait_for_url('**/#/astro/Veil')
    page.wait_for_selector('.astro-img[src^="blob:"]')
    assert [p['id'] for p in api.get(B)['pictures']] == ['Veil', 'Pleiades']
    assert not page.errors


def test_undo_at_once_takes_back_the_last_change(page, served):  # noqa: F811
    """0.31.2: pressed before the change was saved, and while the picture is made again."""
    handle, api = served
    pid = add(api)
    page.goto(f'{handle.url}/#/astro/{pid}')
    page.wait_for_selector('.astro-img[src^="blob:"]')
    page.click('.astro-group[data-step="colour"] .astro-switch')
    wait(lambda: recipe(api, pid)['colour']['on'])
    wait(lambda: page.locator('.astro-head [aria-label="Undo"]').is_enabled())
    page.evaluate("""() => { const el = document.querySelector('.astro-group[data-step="colour"] input[type="range"]');
      window.undoButton = document.querySelector('.astro-head [aria-label="Undo"]');
      el.value = 2.2; el.dispatchEvent(new Event('input')); el.dispatchEvent(new Event('change')); window.undoButton.click(); }""")
    wait(lambda: api.get(f'{B}/{pid}')['can_redo'])
    got = recipe(api, pid)['colour']
    assert got['on'] and got['saturation'] == 1.0


def test_steps_sliders_undo_and_crop(page, served):  # noqa: F811
    handle, api = served
    pid = add(api)
    page.goto(f'{handle.url}/#/astro/{pid}')
    page.wait_for_selector('.astro-img[src^="blob:"]')
    first = page.get_attribute('.astro-img', 'src')
    # a step switched on
    page.click('.astro-group[data-step="background"] .astro-switch')
    wait(lambda: recipe(api, pid)['background']['on'])
    wait(lambda: page.get_attribute('.astro-img', 'src') != first)
    # a slider moved: its value, and the picture, follow
    page.click('.astro-group[data-step="colour"] .astro-switch')
    slider = page.locator('.astro-group[data-step="colour"] input[type="range"]').first
    slider.evaluate("(el) => { el.value = 2.2; el.dispatchEvent(new Event('input')); el.dispatchEvent(new Event('change')); }")
    wait(lambda: recipe(api, pid)['colour']['saturation'] == 2.2)
    assert '2.20' in page.locator('.astro-group[data-step="colour"] .astro-value').first.inner_text()
    # undo goes back one change
    page.click('.astro-head [aria-label="Undo"]')
    wait(lambda: recipe(api, pid)['colour']['saturation'] == 1.0)
    # the automatic start
    page.click('text=Automatic')
    wait(lambda: recipe(api, pid)['noise']['on'] and recipe(api, pid)['calibrate']['on'])
    # crop: the frame over the picture, made smaller from a corner
    page.click('.astro-group[data-step="frame"] > summary')
    page.click('.astro-frame >> text=Crop')
    page.wait_for_selector('.astro-crop-box')
    box = page.locator('.astro-handle.se').bounding_box()
    page.mouse.move(box['x'] + 5, box['y'] + 5)
    page.mouse.down()
    page.mouse.move(box['x'] - 120, box['y'] - 80, steps=5)
    page.mouse.up()
    page.click('.astro-crop-bar >> text=Crop')
    crop = wait(lambda: recipe(api, pid)['frame']['crop'] if recipe(api, pid)['frame']['crop'] != [0, 0, 1, 1] else None)
    assert crop[0] == 0 and crop[1] == 0 and 0.5 < crop[2] < 0.95 and 0.5 < crop[3] < 0.95
    assert not page.errors


def test_one_to_one_and_before(page, served):  # noqa: F811
    handle, api = served
    pid = add(api, h=900, w=1600)
    page.goto(f'{handle.url}/#/astro/{pid}')
    page.wait_for_selector('.astro-img[src^="blob:"]')
    page.click('.astro-viewbar >> text=1:1')
    page.wait_for_selector('.astro-loupe:not([hidden])')
    natural = page.evaluate("document.querySelector('.astro-loupe').naturalWidth")
    assert natural > 600                                   # pixels of the full picture, not of the preview
    page.click('.astro-viewbar >> text=Before')
    page.wait_for_selector('.astro-label:not([hidden])')
    assert not page.errors


def test_beside_a_chat_the_picture_follows_mona(page, served):  # noqa: F811
    handle, api = served
    pid = add(api)
    chat = api.post('/api/v1/chats', {'backend': 'fake', 'title': 'Sky'})['id']
    api.call('PUT', f'/api/v1/chats/{chat}/desk', {'tabs': [{'id': 't0', 'kind': 'astro', 'ref': pid, 'title': pid}], 'active': 't0', 'open': True})
    page.goto(f'{handle.url}/#/chat/{chat}')
    page.wait_for_selector('.desk-pane .astro-img[src^="blob:"]')
    before = page.get_attribute('.desk-pane .astro-img', 'src')
    r = api.post('/api/v1/desk/tool', {'chat': chat, 'tool': 'astro_edit', 'args': {'change': {'stars': {'on': True, 'amount': 0.8}}}})
    assert 'error' not in r
    page.wait_for_selector('.desk-pane .astro-group[data-step="stars"].on')
    wait(lambda: page.get_attribute('.desk-pane .astro-img', 'src') != before)
    page.wait_for_selector('.toast:has-text("Mona changed the picture")')
    assert not page.errors


def test_stars_out_edit_the_nebula_stars_back(page, served):  # noqa: F811
    """0.31.3: Remove the stars, edit, Put the stars back; which removal is used, and the program to choose."""
    handle, api = served
    pid = add(api)
    page.goto(f'{handle.url}/#/astro/{pid}')
    page.wait_for_selector('.astro-img[src^="blob:"]')
    steps = page.eval_on_selector_all('.astro-group', '(els) => els.map((e) => e.dataset.step)')
    assert steps.index('stretch') < steps.index('starless') < steps.index('noise') and steps[-1] == 'recombine'
    assert 'Remove the stars first' in page.locator('.astro-group[data-step="recombine"]').text_content()
    first = page.get_attribute('.astro-img', 'src')
    page.click('.astro-group[data-step="starless"] .astro-switch')
    wait(lambda: recipe(api, pid)['starless']['on'])
    wait(lambda: page.get_attribute('.astro-img', 'src') != first)
    page.wait_for_selector('.toast:has-text("Stars set aside")')
    assert 'Removed by Mona' in page.locator('.astro-star-line').inner_text()
    assert page.locator('.astro-group[data-step="starless"] >> text=Choose a program').count() == 1
    assert 'Remove the stars first' not in page.locator('.astro-group[data-step="recombine"]').text_content()
    page.click('.astro-group[data-step="noise"] .astro-switch')
    wait(lambda: recipe(api, pid)['noise']['on'])
    page.click('.astro-group[data-step="recombine"] .astro-switch')
    wait(lambda: recipe(api, pid)['recombine']['on'])
    page.locator('.astro-group[data-step="recombine"] select').last.select_option('stars')
    wait(lambda: recipe(api, pid)['recombine']['show'] == 'stars')
    assert api.get(f'{B}/{pid}')['stars']['used'] == 'builtin'
    assert not page.errors
