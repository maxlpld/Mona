"""0.26 in the browser: models with live sliders beside the chat, 3D files dropped into it, live apps, the terminal, boards,
printers, slicing and starting a print, and what Mona is doing. Chromium, a pretend printer and a pretend slicer."""
from __future__ import annotations

import json
import shutil
import struct
import time

import pytest

from fake_printer import FakePrinter, fake_slicer
from test_web_ui import _browser, served  # noqa: F401

B = '/api/v1'
KNOB = '''/* [Size] */
// Diameter (mm)
d = 30; // [10:1:80]
/* [Look] */
// Second colour
ring = true;
color("#222222") cylinder(h = 10, d = d, $fn = 48);
if (ring) color("#ff8800") translate([0, 0, 10]) cylinder(h = 3, d = d, $fn = 48);
'''
APP = '''<!doctype html><title>Counter</title><button onclick="n++;show()">+</button><b></b><button id="bad" onclick="nope()">bad</button>
<script>let n = +(localStorage.getItem('n') || 0); function show() { document.querySelector('b').textContent = n; localStorage.setItem('n', n) } show()</script>'''


def wait(fn, seconds=20.0):
    end = time.time() + seconds
    while time.time() < end:
        got = fn()
        if got:
            return got
        time.sleep(0.1)
    raise AssertionError('timed out')


@pytest.fixture
def page(served):  # noqa: F811
    handle, api = served
    pw, browser = _browser()
    ctx = browser.new_context(viewport={'width': 1400, 'height': 900})
    ctx.add_init_script(f"if (location.origin !== 'null') localStorage.setItem('agent-hub-token', '{api.token}')")
    p = ctx.new_page()
    p.set_default_timeout(20000)
    p.errors = []
    p.on('pageerror', lambda e: p.errors.append(str(e)))
    yield p
    browser.close()
    pw.stop()


def desk_chat(api, *tabs):
    chat = api.post(B + '/chats', {'backend': 'fake', 'title': 'Bench'})['id']
    api.call('PUT', f'{B}/chats/{chat}/desk', {'tabs': [{'id': f't{i}', 'kind': k, 'ref': r, 'title': t} for i, (k, r, t) in enumerate(tabs)], 'active': 't0', 'open': True})
    return chat


def values(api, project):
    return api.get(f'{B}/cad/script?project={project}')['values']


def test_sliders_change_the_model_at_once_and_mona_knows(page, served):  # noqa: F811
    handle, api = served
    api.post(B + '/cad', {'title': 'Knob', 'source': KNOB})
    chat = desk_chat(api, ('model', 'Knob', 'Knob'))
    page.goto(f'{handle.url}/#/chat/{chat}')
    page.wait_for_selector('.model-info strong >> text=30 × 30 × 13 mm')
    assert page.locator('.model-info .swatch').count() == 2 and page.locator('.param-group summary').all_inner_texts() == ['Size', 'Look']
    slide = page.locator('.param input[type=range]')
    slide.focus()
    for _ in range(5):
        page.keyboard.press('ArrowRight')
    page.wait_for_selector('.model-info strong >> text=35 × 35 × 13 mm')
    wait(lambda: values(api, 'Knob') == {'d': 35})
    page.click('.param .switch')
    page.wait_for_selector('.model-info strong >> text=35 × 35 × 10 mm')
    # Mona changes the model on the engine: the pane follows by itself, the sliders stay where you put them
    api.call('PUT', B + '/cad/script', {'project': 'Knob', 'source': KNOB.replace('h = 10', 'h = 20')})
    page.wait_for_selector('.model-info strong >> text=35 × 35 × 20 mm')
    page.click('text=Reset all')
    page.wait_for_selector('.model-info strong >> text=30 × 30 × 20 mm')
    wait(lambda: values(api, 'Knob') == {})
    # versions: back and forth, and back for good
    api.post(B + '/cad/versions', {'project': 'Knob'})
    api.call('PUT', B + '/cad/script', {'project': 'Knob', 'source': KNOB})
    api.post(B + '/cad/versions', {'project': 'Knob'})
    page.wait_for_selector('.version-name >> text=Version 2')
    page.click('[aria-label="Older version"]')
    page.wait_for_selector('.model-info strong >> text=30 × 30 × 20 mm')
    page.click('text=Go back to this one')
    wait(lambda: 'h = 20' in api.get(f'{B}/cad/script?project=Knob')['source'])
    page.wait_for_selector('.toast >> text=Version 1 is back')
    # a mistake is said, with Mona one click away
    page.click('.seg-tabs button >> text=Source')
    page.fill('.model-source', 'cube(10')
    page.wait_for_selector('.app-problems >> text=Ask Mona to fix it')
    assert not page.errors, page.errors


def test_a_3d_file_given_to_the_chat_opens_beside_it(page, served):  # noqa: F811
    handle, api = served
    v = [(0, 0, 0), (20, 0, 0), (0, 20, 0), (0, 0, 20)]
    faces = [(0, 2, 1), (0, 1, 3), (1, 2, 3), (0, 3, 2)]
    stl = b'\0' * 80 + struct.pack('<I', 4) + b''.join(struct.pack('<12fH', 0, 0, 0, *v[a], *v[b], *v[c], 0) for a, b, c in faces)
    page.goto(handle.url + '/#/chat')
    page.wait_for_selector('.sidebar .nav-item')
    page.keyboard.press('Control+n')
    page.wait_for_selector('.chat .topbar h1 >> text=New chat')
    page.set_input_files('.composer input[type=file]', {'name': 'corner.stl', 'mimeType': 'model/stl', 'buffer': stl})
    page.wait_for_selector('.desk-tab.on >> text=corner')
    page.wait_for_selector('.model-info strong >> text=20 × 20 × 20 mm')
    assert not page.locator('.composer .file-card').count()                 # it is opened, not attached
    assert not page.errors, page.errors


def test_an_app_runs_keeps_its_state_and_reports_its_errors(page, served):  # noqa: F811
    handle, api = served
    folder = handle.engine.desk.root('app') / 'Counter'
    folder.mkdir(parents=True)
    (folder / 'index.html').write_text(APP)
    token = next(a['app'] for a in api.get(B + '/live')['apps'] if a['title'] == 'Counter')
    chat = desk_chat(api, ('app', token, 'Counter'))
    page.goto(f'{handle.url}/#/chat/{chat}')
    app = page.frame_locator('.app-frame')
    app.locator('button').first.click()
    app.locator('button').first.click()
    assert app.locator('b').inner_text() == '2'
    wait(lambda: (api.get(f'{B}/live/{token}')['state'].get('$localStorage') or {}).get('n') == '2')
    app.locator('#bad').click()
    page.wait_for_selector('.app-problems >> text=nope')
    (folder / 'index.html').write_text(APP.replace('>+<', '>add<'))           # Mona changed it: it reloads, and remembers
    handle.engine.events.publish('app.changed', app=token)
    page.frame_locator('.app-frame').locator('button >> text=add').wait_for()
    assert page.frame_locator('.app-frame').locator('b').inner_text() == '2'
    assert not page.evaluate("() => { try { return !!document.querySelector('.app-frame').contentDocument } catch { return false } }")


@pytest.mark.skipif(shutil.which('bash') is None or __import__('os').name == 'nt', reason='needs a Unix shell')
def test_the_terminal_types_and_shows(page, served):  # noqa: F811
    handle, api = served
    chat = desk_chat(api)
    page.goto(f'{handle.url}/#/chat/{chat}')
    page.click('.chat .topbar [aria-label="Terminal"]')
    page.wait_for_selector('.desk-below .xterm-rows')
    page.click('.desk-below .xterm')
    page.keyboard.type('echo $((6*7))-ok\n', delay=8)
    page.wait_for_function("() => document.querySelector('.desk-below .xterm-rows').innerText.includes('42-ok')")
    term = api.get(B + '/terminals')['terminals'][0]['id']
    page.click('.desk-below .desk-x')
    wait(lambda: all(t['id'] != term or not t['alive'] for t in api.get(B + '/terminals')['terminals']))
    assert not page.errors, page.errors


def test_a_board_is_drawn_saved_merged_and_seen(page, served):  # noqa: F811
    handle, api = served
    name = api.post(B + '/boards', {'title': 'Ideas'})['board']
    page.goto(f'{handle.url}/#/boards/{name}')
    page.wait_for_selector('.board-tools')
    box = page.locator('.board-canvas').bounding_box()
    at = lambda x, y: (box['x'] + x, box['y'] + y)      # noqa: E731

    def stroke(*pts):
        page.mouse.move(*at(*pts[0])); page.mouse.down()
        for p in pts[1:]:
            page.mouse.move(*at(*p), steps=5)
        page.mouse.up()
    stroke((200, 200), (300, 300), (400, 200))
    items = lambda: api.get(f'{B}/boards/{name}')['data']['items']      # noqa: E731
    wait(lambda: len(items()) == 1)
    # another device adds something while this one draws: both stay
    r = api.get(f'{B}/boards/{name}')
    api.call('PUT', f'{B}/boards/{name}', {'data': {'items': r['data']['items'] + [{'id': 'other', 'type': 'rect', 'x1': 500, 'y1': 100, 'x2': 600, 'y2': 180, 'size': 2, 'color': 'blue'}]}, 'base_mtime': r['mtime'], 'client': 'phone'})
    page.keyboard.press('t')
    page.mouse.click(*at(220, 420))
    page.keyboard.type('Area $\\pi r^2$', delay=5)
    page.keyboard.press('Escape')
    wait(lambda: {i['type'] for i in items()} == {'pen', 'rect', 'text'})
    assert '²' in page.inner_text('.board-formula') or page.locator('.board-formula sup').count()
    png = wait(lambda: api.call('GET', f'{B}/boards/{name}/picture', expect=None) if (handle.engine.desk.root('board') / name / 'board.png').is_file() else None)
    assert png[:4] == b'\x89PNG'
    # eraser, undo
    page.keyboard.press('e')
    stroke((300, 290), (300, 310))
    wait(lambda: {i['type'] for i in items()} == {'rect', 'text'})
    page.keyboard.press('Control+z')
    wait(lambda: len(items()) == 3)
    assert not page.errors, page.errors


@pytest.mark.skipif(shutil.which('node') is None, reason='needs Node.js')
def test_from_the_model_to_the_running_print(page, served, tmp_path):  # noqa: F811
    handle, api = served
    printer = FakePrinter()
    svc = handle.engine.desk.printers
    svc.ports = printer.ports
    api.post(B + '/printers', {'host': '127.0.0.1', 'code': printer.code, 'name': 'Bench printer'})
    handle.engine.conf['slicer_path'] = str(fake_slicer(tmp_path))
    api.post(B + '/cad', {'title': 'Knob', 'source': KNOB})
    chat = desk_chat(api, ('model', 'Knob', 'Knob'))
    page.goto(f'{handle.url}/#/chat/{chat}')
    page.wait_for_selector('.model-info strong')
    page.click('.pane-bar >> text=Print…')
    page.wait_for_selector('.print-printer.on >> text=Bench printer')
    assert page.locator('.print-filament').count() == 2                     # one line for each colour of the model
    page.click('.print-foot .btn.primary')
    page.click('.print-foot .btn.primary:has-text("Start on Bench printer")')
    wait(lambda: any(c.get('command') == 'project_file' for c in printer.commands))
    # the Workshop shows it, and stops it after a question
    page.goto(handle.url + '/#/workshop/printers')
    page.wait_for_selector('.printer-state.printing, .printer-state.preparing')
    page.click('.printer-actions >> text=Pause')
    page.wait_for_selector('.printer-state.paused')
    page.click('.printer-actions >> text=Stop')
    page.click('.dialog-actions .btn.danger')
    wait(lambda: any(c.get('command') == 'stop' for c in printer.commands))
    page.click('.workshop-tabs >> text=Print files')
    page.wait_for_selector('.slice-row >> text=printed on Bench printer')
    assert not page.errors, page.errors


def test_what_mona_does_is_shown_live_and_kept_folded(page, served):  # noqa: F811
    handle, api = served
    chat = desk_chat(api)
    page.goto(f'{handle.url}/#/chat/{chat}')
    page.wait_for_selector('.desk-quick')
    api.post(f'{B}/chats/{chat}/send', {'text': 'slow one', 'backend': 'fake'})
    run = handle.engine.runs[chat]
    page.wait_for_selector('.steps-head.live img[src="img/mona-thinking.gif"]')            # the cat leads
    handle.engine.call(lambda: (run._thought('The ring should sit on top.'), run._step({'id': 'a', 'kind': 'run', 'title': 'Building the 3D model', 'detail': 'node cli.js Knob'})))
    page.wait_for_selector('.steps-head.live .steps-title >> text=Building the 3D model')
    assert 'The ring should sit on top.' in page.inner_text('.steps-comment')
    page.wait_for_function("() => /\\d+s/.test(document.querySelector('.steps-head.live .step-time').textContent)")
    page.click('.steps-head.live')
    handle.engine.call(lambda: run._step({'id': 'a', 'end': True, 'ok': True, 'result': 'ok: 2 parts'}))
    page.click('.step:has-text("Building the 3D model")')
    page.wait_for_selector('.step-code >> text=ok: 2 parts')
    wait(lambda: api.get(f'{B}/chats/{chat}')['run']['state'] == 'done', 40)
    page.wait_for_selector('.msg.assistant .steps:not(.live) .steps-head')
    assert page.locator('.msg.assistant .steps-list').is_hidden()
    page.click('.msg.assistant .steps-head')
    assert 'Building the 3D model' in page.inner_text('.msg.assistant .steps-list')
    assert not page.errors, page.errors


def test_the_interface_names_no_other_product():
    """0.26.1: the pages say "printer account" and "the slicer", not whose they are."""
    import re
    from pathlib import Path
    from agent_hub import settings_layout
    web = Path(__file__).resolve().parents[1] / 'src' / 'agent_hub' / 'web' / 'src' / 'js'
    for f in web.glob('*.js'):
        assert not re.search(r'bambu|orca', f.read_text(encoding='utf8'), re.I), f.name
    assert not re.search(r'bambu|orca', json.dumps(settings_layout.SETTINGS), re.I)
