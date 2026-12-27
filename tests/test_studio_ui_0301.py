"""0.30.1 in the browser: the stacking screen — watch the planet being found, pause, step, resize the square, draw around
the right planet, take frames out and put them back, stack."""
from __future__ import annotations

import math
import time

from planet_helpers import ser
from test_astro_ui_029 import page, wait  # noqa: F401
from test_studio_0301 import decoy, scene
from test_web_ui import served  # noqa: F401

B = '/api/v1/astro'


def on_screen(page, x, y):  # noqa: F811
    return page.evaluate("([x, y]) => { const m = document.querySelector('.stack-svg').getScreenCTM(); return [x * m.a + m.e, y * m.d + m.f]; }", [x, y])


def drag(page, points):  # noqa: F811
    page.mouse.move(*points[0])
    page.mouse.down()
    for p in points[1:]:
        page.mouse.move(*p)
    page.mouse.up()


def test_find_correct_check_and_stack(page, served, tmp_path):  # noqa: F811
    handle, api = served
    f = tmp_path / 'Jupiter.ser'
    f.write_bytes(ser(scene(90, extra=decoy, gain=0.3, step=3)))
    sid = api.post(B + '/sessions', {'paths': [str(f)]})['id']
    state = lambda: api.get(f'{B}/sessions/{sid}')                    # noqa: E731
    page.goto(f'{handle.url}/#/astro/stack:{sid}')
    page.wait_for_selector('.stack-svg image[href^="data:"]')
    assert 'Is this the planet?' in page.inner_text('.stack-said')
    ring = lambda: float(page.get_attribute('.stack-ring', 'cx'))     # noqa: E731
    wait(lambda: abs(ring() - 529) < 6)                               # the brighter thing: wrong
    # play, and pause: it stands still and says where
    page.click('[aria-label="Play: find the planet"]')
    page.wait_for_selector('[aria-label="Pause"]')
    page.wait_for_selector('.stack-tile')                             # the cut-outs come as it plays
    page.click('[aria-label="Pause"]')
    page.wait_for_selector('[aria-label="Play: find the planet"]')
    assert state()['state'] == 'paused' and 0 < state()['head'] < 89
    # back to the first frame, draw around the right planet
    page.locator('.stack-time').click(position={'x': 1, 'y': 10})
    wait(lambda: page.inner_text('.stack-count').startswith('1 /'))
    page.click('button:has-text("Draw around the planet")')
    drag(page, [on_screen(page, 145 + 34 * math.cos(t / 4), 176 + 32 * math.sin(t / 4)) for t in range(26)])
    page.wait_for_selector('text=Mona follows this now.')
    wait(lambda: abs(ring() - 144.5) < 4)
    page.select_option('[aria-label="Speed"]', '0')
    page.click('button:has-text("Find it in the video")')
    done = wait(lambda: state() if state()['state'] == 'done' else None, 60)
    assert all(abs(r[1] - (144.5 + r[0] * 3)) < 5 for r in done['records']) and len(done['records']) == 90
    n = len(done['used'])
    page.wait_for_selector(f'button:has-text("Stack {n} frames")')
    # the square made larger from its corner
    before = done['side']
    box = lambda: page.locator('.stack-handle.se').bounding_box()     # noqa: E731
    wait(lambda: box() and box() == (time.sleep(0.4), box())[1])      # the picture stands still
    c = box()
    drag(page, [(c['x'] + 6, c['y'] + 6), (c['x'] + 20, c['y'] + 20), (c['x'] + 40, c['y'] + 40)])
    wait(lambda: state()['side'] > before)
    # a frame taken out, seen in its place, put back; then one taken out for good
    wait(lambda: page.locator('.stack-tile.in').count() == n)
    wait(lambda: 'data:image' in (page.locator('.stack-tile.in .stack-pic').first.get_attribute('style') or ''))
    page.locator('.stack-tile.in .stack-flip').first.click()
    wait(lambda: len(state()['used']) == n - 1)
    page.wait_for_selector(f'button:has-text("Stack {n - 1} frames")')
    page.locator('.stack-tile:not(.in) .stack-flip').first.click()
    wait(lambda: len(state()['used']) == n)
    page.locator('.stack-tile.in .stack-open').nth(1).click()          # seen large
    wait(lambda: page.locator('.stack-tile.at').count() == 1)
    page.keyboard.press('Delete')
    wait(lambda: len(state()['used']) == n - 1)
    page.click(f'button:has-text("Stack {n - 1} frames")')
    page.wait_for_url('**/#/astro/Jupiter', timeout=90000)
    note = api.get(B + '/Jupiter')['note']
    assert f'Stacked {n - 1} of 90 frames' in note
    # still open on the Astrophoto page, to change and stack again
    page.goto(handle.url + '/#/astro')
    page.click('.astro-session button:has-text("Continue")')
    page.wait_for_selector('.stack-tile.in')
    assert not page.errors


def test_the_box_is_moved_and_the_settings_apply(page, served, tmp_path):  # noqa: F811
    handle, api = served
    f = tmp_path / 'two.ser'
    f.write_bytes(ser(scene(30, extra=decoy, gain=0.3, step=3)))
    s = api.post(B + '/sessions', {'paths': [str(f), str(f)]})
    page.goto(f"{handle.url}/#/astro/stack:{s['id']}")
    page.wait_for_selector('.stack-svg image[href^="data:"]')
    wait(lambda: abs(float(page.get_attribute('.stack-region', 'x')) + float(page.get_attribute('.stack-region', 'width')) / 2 - 529) < 6)
    drag(page, [on_screen(page, 529, 309), on_screen(page, 300, 240), on_screen(page, 146, 176)])
    page.wait_for_selector('text=Mona follows this now.')
    wait(lambda: abs(float(page.get_attribute('.stack-ring', 'cx')) - 144.5) < 5)
    page.click('.stack-tabs >> text=Settings')
    page.locator('input[aria-label="Square cut out"]').evaluate("(el) => { el.value = 160; el.dispatchEvent(new Event('input')); }")
    wait(lambda: api.get(f"{B}/sessions/{s['id']}")['region'] == 160)
    page.click('[aria-label="Zoom on the planet"]')
    wait(lambda: float(page.get_attribute('.stack-svg', 'viewBox').split()[2]) < 640)
    page.locator('.stack-videos .chip').nth(1).click()
    page.click('text=One picture from all')
    wait(lambda: api.get(f"{B}/sessions/{s['id']}")['together'])
    assert not page.errors
