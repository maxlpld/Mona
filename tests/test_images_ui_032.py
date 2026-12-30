"""0.32 in the browser: the picture editor opens where pictures are used — a figure in the LaTeX file list, a picture
of the PDF, a picture of a slide (double-click), a photo in a chat (draw on it, it is attached) — paints, draws shapes,
sketches for Mona, writes the file back, and follows what Mona changes. Chromium."""
from __future__ import annotations

import io
import json
import time
import urllib.parse
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from test_latex_0316 import HAS_TEX
from test_web_ui import _browser, served  # noqa: F401

B = '/api/v1/images'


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
    p.set_default_timeout(25000)
    p.errors = []
    p.on('pageerror', lambda e: p.errors.append(str(e)))
    p.ctx = ctx
    yield p
    browser.close()
    pw.stop()


def figure_project(api, compile_=False) -> Path:
    made = api.post('/api/v1/docs/latex', {'name': 'Figures', 'template': ''})
    folder = Path(made.get('path') or made['project']['path'])
    (folder / 'figures').mkdir(exist_ok=True)
    im = Image.new('RGB', (600, 400), (240, 240, 250))
    ImageDraw.Draw(im).ellipse([200, 100, 400, 300], fill=(30, 90, 200))
    im.save(folder / 'figures' / 'plot.png')
    (folder / 'main.tex').write_text('\\documentclass{article}\n\\usepackage{graphicx}\n\\begin{document}\nHello.\n\n'
                                     '\\begin{figure}[h]\n\\centering\n\\includegraphics[width=0.6\\linewidth]{figures/plot}\n'
                                     '\\caption{A plot}\n\\end{figure}\n\\end{document}\n')
    if compile_:
        api.post('/api/v1/docs/latex/compile', {'path': str(folder), 'wait': 90})
    return folder


def drag(page, box, pts):
    page.mouse.move(box['x'] + pts[0][0], box['y'] + pts[0][1])
    page.mouse.down()
    for x, y in pts[1:]:
        page.mouse.move(box['x'] + x, box['y'] + y, steps=4)
    page.mouse.up()


def test_a_figure_of_the_file_list_opens_is_painted_and_written_back(page, served):  # noqa: F811
    handle, api = served
    folder = figure_project(api)
    page.ctx.add_init_script(f"localStorage.setItem('mona-latex-project', {json.dumps(str(folder))})")
    page.goto(handle.url + '/#/latex')
    page.locator('.doc-folder:has-text("figures")').click()
    page.locator('.doc-file:has-text("plot.png")').click()
    page.wait_for_selector('.ie-overlay .ie-world canvas.ie-layer')
    page.wait_for_function("() => document.querySelector('.ie-status') && /Saved/.test(document.querySelector('.ie-status').textContent)")
    before = (folder / 'figures' / 'plot.png').stat().st_mtime
    vp = page.locator('.ie-viewport').bounding_box()
    # a brush stroke across the middle, in red
    page.evaluate("() => { const i = document.querySelector('.ie-fg'); i.value = '#ff0000'; i.dispatchEvent(new Event('input')); }")
    page.click('.ie-tool[data-tool="brush"]')
    cx, cy = vp['width'] / 2, vp['height'] / 2
    drag(page, vp, [(cx - 200, cy), (cx, cy), (cx + 200, cy)])
    # a rectangle (a shape: a layer of its own), a sketch for Mona (never written into the file)
    page.click('.ie-tool[data-tool="shape-rect"]')
    drag(page, vp, [(cx - 100, cy + 60), (cx + 100, cy + 140)])
    page.click('.ie-tool[data-tool="sketch"]')
    drag(page, vp, [(cx - 150, cy - 150), (cx - 100, cy - 100), (cx - 50, cy - 150)])
    rows = page.locator('.ie-layer-row .ie-layer-name').all_inner_texts()
    assert rows == ['Sketch for Mona', 'Shapes', 'Picture'], rows
    wait(lambda: (folder / 'figures' / 'plot.png').stat().st_mtime != before and 'Saved into' in page.inner_text('.ie-status'))
    with Image.open(folder / 'figures' / 'plot.png') as im:
        r, g, b = im.convert('RGB').getpixel((300, 200))
        assert r > 200 and g < 60 and b < 60                     # the stroke is in the file
    doc = api.get(B)['pictures'][0]
    full = api.get(f'{B}/{doc["id"]}')
    assert [la['kind'] for la in full['layers']] == ['raster', 'vector', 'sketch']
    # undo takes the sketch back (Ctrl+Z), then Escape closes and the LaTeX page is there again
    page.keyboard.press('Control+z')
    assert page.locator('.ie-layer-row').count() == 3
    page.keyboard.press('Escape')
    page.wait_for_selector('.ie-overlay', state='detached')
    assert not page.errors


@pytest.mark.skipif(not HAS_TEX, reason='no LaTeX here')
def test_a_picture_of_the_pdf_and_the_includegraphics_open_the_editor(page, served):  # noqa: F811
    handle, api = served
    folder = figure_project(api, compile_=True)
    page.ctx.add_init_script(f"localStorage.setItem('mona-latex-project', {json.dumps(str(folder))})")
    page.goto(handle.url + '/#/latex')
    page.wait_for_selector('.latex-pdf-pages .pdf-page canvas')
    c = page.locator('.latex-pdf-pages .pdf-page canvas').first.bounding_box()
    # the pointer over the figure shows it can be edited
    for frac in (0.15, 0.2, 0.25, 0.3):
        page.mouse.move(c['x'] + c['width'] / 2, c['y'] + c['height'] * frac)
        time.sleep(0.4)
        if page.locator('.pdf-picture-mark').count():
            break
    mark = page.locator('.pdf-picture-mark').bounding_box()
    page.mouse.click(mark['x'] + mark['width'] / 2, mark['y'] + mark['height'] / 2)
    page.wait_for_selector('.ie-overlay .ie-titles:has-text("plot.png")')
    page.keyboard.press('Escape')
    page.wait_for_selector('.ie-overlay', state='detached')
    # the cursor on the \includegraphics line: a button in the status bar
    page.evaluate("""() => { const t = document.querySelector('.ed-ta'); const at = t.value.indexOf('figures/plot') + 3; t.focus(); t.setSelectionRange(at, at);
      t.dispatchEvent(new MouseEvent('click', { bubbles: true })); t.dispatchEvent(new KeyboardEvent('keyup', { bubbles: true, key: 'ArrowRight' })); }""")
    page.wait_for_selector('.code-status .status-pic')
    page.click('.code-status .status-pic')
    page.wait_for_selector('.ie-overlay .ie-titles:has-text("plot.png")')
    assert not page.errors


def test_a_picture_of_a_slide_opens_with_a_double_click(page, served):  # noqa: F811
    handle, api = served
    d = api.post('/api/v1/docs/slides', {'name': 'Talk', 'template': '(none)'})
    buf = io.BytesIO()
    Image.new('RGB', (300, 200), (20, 160, 60)).save(buf, 'PNG')
    q = urllib.parse.urlencode({'path': d['path'], 'name': 'leaf.png'})
    media = api.call('POST', f'/api/v1/docs/slides/media?{q}', raw=buf.getvalue(), headers={'Content-Type': 'application/octet-stream'})
    deck = d['deck']
    deck['slides'][0]['items'].append({'id': 'pic1', 'type': 'image', 'x': 100, 'y': 100, 'w': 300, 'h': 200, 'src': media['src']})
    api.call('PUT', '/api/v1/docs/slides/deck', {'path': d['path'], 'deck': deck, 'base_mtime': d['mtime']})
    page.ctx.add_init_script(f"localStorage.setItem('mona-slides-deck', {json.dumps(d['path'])})")
    page.goto(handle.url + '/#/slides')
    page.wait_for_selector('.slide-stage .slide-item[data-id="pic1"] img[src^="blob:"]')
    page.dblclick('.slide-stage .slide-item[data-id="pic1"]')
    page.wait_for_selector('.ie-overlay .ie-titles:has-text("Presentation")')
    vp = page.locator('.ie-viewport').bounding_box()
    page.click('.ie-tool[data-tool="bucket"]')
    page.evaluate("() => { const i = document.querySelector('.ie-fg'); i.value = '#0000ff'; i.dispatchEvent(new Event('input')); }")
    page.mouse.click(vp['x'] + vp['width'] / 2, vp['y'] + vp['height'] / 2)
    folder = Path(d['path']).parent if Path(d['path']).is_file() else Path(d['path'])
    target = next(folder.rglob('leaf.png'))
    wait(lambda: Image.open(target).convert('RGB').getpixel((150, 100))[2] > 200)
    page.click('.ie-top button[aria-label="Done"]')
    page.wait_for_selector('.ie-overlay', state='detached')
    assert not page.errors


def test_draw_on_a_photo_in_a_chat_and_it_is_attached(page, served, tmp_path):  # noqa: F811
    handle, api = served
    photo = tmp_path / 'board.png'
    Image.new('RGB', (400, 300), (255, 255, 255)).save(photo)
    page.goto(handle.url + '/#/chat')
    page.wait_for_selector('.composer textarea')
    page.click('.composer .composer-plus')
    with page.expect_file_chooser() as fc:
        page.click('.menu-item:has-text("Draw on a picture")')
    fc.value.set_files(str(photo))
    page.wait_for_selector('.ie-overlay .ie-world canvas.ie-layer')
    vp = page.locator('.ie-viewport').bounding_box()
    page.click('.ie-tool[data-tool="sketch"]')
    drag(page, vp, [(vp['width'] / 2 - 100, vp['height'] / 2), (vp['width'] / 2, vp['height'] / 2 + 60), (vp['width'] / 2 + 100, vp['height'] / 2)])
    page.click('.ie-top button:has-text("Attach to the message")')
    page.wait_for_selector('.ie-overlay', state='detached')
    page.wait_for_selector('.attachments .file-card:has-text("board drawn.png")')
    assert not page.errors


def test_the_open_editor_follows_what_mona_changes(page, served):  # noqa: F811
    handle, api = served
    buf = io.BytesIO()
    Image.new('RGB', (300, 200), (250, 250, 250)).save(buf, 'PNG')
    doc = api.call('POST', f'{B}/upload?name=scheme.png', raw=buf.getvalue(), headers={'Content-Type': 'application/octet-stream'})
    page.goto(handle.url + '/#/chat')
    page.wait_for_selector('.sidebar .brand')
    page.evaluate(f"() => import('./js/imageedit.js').then((m) => {{ m.openImageEditor({{ doc: {json.dumps(doc)} }}); }})")
    page.wait_for_selector('.ie-overlay .ie-world canvas.ie-layer')
    chat = api.post('/api/v1/chats', {'project': '', 'backend': 'fake'})['id']
    api.call('PUT', f'/api/v1/chats/{chat}/desk', {'tabs': [{'id': 't1', 'kind': 'image', 'ref': doc['id'], 'title': 'scheme'}], 'active': 't1', 'open': False})
    r = api.post('/api/v1/desk/tool', {'chat': chat, 'tool': 'image_edit', 'args': {'steps': [
        {'op': 'draw', 'svg': '<rect x="20" y="20" width="100" height="60" fill="none" stroke="#1971c2" stroke-width="4"/>'}]}})
    assert 'error' not in r, r
    page.wait_for_selector('.ie-layer-row:has-text("Mona")')
    page.wait_for_selector('.ie-world svg.ie-layer rect')
    # the page drew Mona's version: its picture is there for her to look at
    wait(lambda: api.get(f'{B}/{doc["id"]}')['flat_rev'] == api.get(f'{B}/{doc["id"]}')['rev'])
    assert not page.errors


# ================================================================ 0.32.1
def open_upload(page, api, handle, w=800, hh=500):
    buf = io.BytesIO()
    im = Image.new('RGB', (w, hh), (250, 250, 250))
    ImageDraw.Draw(im).rectangle([100, 100, 300, 300], fill=(200, 40, 40))
    im.save(buf, 'PNG')
    doc = api.call('POST', f'{B}/upload?name=scheme.png', raw=buf.getvalue(), headers={'Content-Type': 'application/octet-stream'})
    if not page.url.startswith(handle.url):
        page.goto(handle.url + '/#/chat')
        page.wait_for_selector('.sidebar .brand')
    page.evaluate(f"() => import('./js/imageedit.js').then((m) => {{ m.openImageEditor({{ doc: {json.dumps(doc)} }}); }})")
    page.wait_for_selector('.ie-overlay .ie-world canvas.ie-layer')
    page.wait_for_function("() => /Saved/.test((document.querySelector('.ie-status') || {}).textContent || '')")
    return doc, page.locator('.ie-viewport').bounding_box()


def svg_of(api, doc):
    return ''.join(la.get('svg') or '' for la in api.get(f'{B}/{doc["id"]}')['layers'])


def test_old_shapes_can_be_picked_changed_and_undone_after_coming_back(page, served):  # noqa: F811
    handle, api = served
    doc, vp = open_upload(page, api, handle)
    page.click('.ie-tool[data-tool="arrow"]')
    drag(page, vp, [(400, 300), (500, 250), (600, 200)])
    wait(lambda: 'data-kind="arrow"' in svg_of(api, doc))
    page.click('.ie-top button[aria-label="Done"]')
    page.wait_for_selector('.ie-overlay', state='detached')
    # days later: opened again
    page.evaluate(f"() => import('./js/imageedit.js').then((m) => {{ m.openImageEditor({{ doc: {json.dumps(api.get(f'{B}/{doc['id']}'))} }}); }})")
    page.wait_for_selector('.ie-overlay .ie-world svg.ie-layer g[data-kind="arrow"]')
    vp = page.locator('.ie-viewport').bounding_box()
    # the shapes of the layer are listed, the arrow is picked on its thin line and deleted
    page.wait_for_selector('.ie-obj-row:has-text("Arrow")')
    page.click('.ie-tool[data-tool="objects"]')
    page.mouse.click(vp['x'] + 500, vp['y'] + 250)
    page.wait_for_selector('.ie-ui .ie-handle')
    page.keyboard.press('Delete')
    wait(lambda: 'arrow' not in svg_of(api, doc))
    assert page.locator('.ie-obj-row:has-text("Arrow")').count() == 0
    # Ctrl+Z, then again after closing and coming back: the versions kept on the engine
    page.keyboard.press('Control+z')
    wait(lambda: 'arrow' in svg_of(api, doc))
    page.keyboard.press('Control+Shift+z')
    wait(lambda: 'arrow' not in svg_of(api, doc))
    page.click('.ie-top button[aria-label="Done"]')
    page.wait_for_selector('.ie-overlay', state='detached')
    page.evaluate(f"() => import('./js/imageedit.js').then((m) => {{ m.openImageEditor({{ doc: {json.dumps(api.get(f'{B}/{doc['id']}'))} }}); }})")
    page.wait_for_selector('.ie-overlay .ie-world canvas.ie-layer')
    page.click('.ie-top button[aria-label="Undo"]')
    wait(lambda: 'arrow' in svg_of(api, doc))
    page.wait_for_selector('.ie-world svg.ie-layer g[data-kind="arrow"]')
    # the history panel lists the versions, any of them can be brought back
    page.click('.ie-top button[aria-label="Version history"]')
    page.wait_for_selector('.ie-hist-row .ie-hist-thumb')
    assert not page.errors


def test_the_menus_and_the_search_reach_every_tool(page, served):  # noqa: F811
    handle, api = served
    doc, vp = open_upload(page, api, handle)
    names = page.locator('.ie-menubar .ie-menu').all_inner_texts()
    assert names[:4] == ['Picture', 'Edit', 'Select', 'View'] and 'Path' in names and 'Filters' in names
    page.click('.ie-menu:has-text("Filters")')
    assert page.locator('.ie-menupanel .ie-mp-item').count() > 40
    page.keyboard.press('Escape')
    page.wait_for_selector('.ie-menupanel', state='detached')
    assert page.locator('.ie-overlay').count() == 1                   # Escape closed the menu, not the editor
    # two shapes, united from the Path menu
    page.click('.ie-tool[data-tool="shape-ellipse"]')
    drag(page, vp, [(500, 350), (650, 450)])
    page.click('.ie-tool[data-tool="shape-rect"]')
    drag(page, vp, [(560, 380), (700, 480)])
    page.click('.ie-tool[data-tool="objects"]')
    drag(page, vp, [(470, 320), (730, 500)])
    page.click('.ie-menu:has-text("Path")')
    page.click('.ie-mp-item:has-text("Union")')
    wait(lambda: '<path' in svg_of(api, doc) and '<ellipse' not in svg_of(api, doc))
    # the search finds a filter and opens it
    page.keyboard.press('/')
    page.fill('.ie-pal-input', 'motion blur')
    page.keyboard.press('Enter')
    page.wait_for_selector('.ie-live:has-text("Motion blur")')
    page.click('.ie-live button:has-text("Apply")')
    # a mask on the picture: painted black, it hides
    page.locator('.ie-side-tab').first.click()                      # the Layers panel
    page.click('.ie-layer-row:has-text("Picture")')
    page.click('.ie-menu:has-text("Layer")')
    page.click('.ie-mp-item:has-text("Add a mask (all visible)")')
    wait(lambda: any(la.get('mask') for la in api.get(f'{B}/{doc["id"]}')['layers']))
    assert not page.errors


def test_mona_runs_the_commands_of_the_open_editor(page, served):  # noqa: F811
    handle, api = served
    doc, vp = open_upload(page, api, handle)
    wait(lambda: len(api.get(B + '/catalog')['commands']) > 150)
    chat = api.post('/api/v1/chats', {'project': '', 'backend': 'fake'})['id']
    api.call('PUT', f'/api/v1/chats/{chat}/desk', {'tabs': [{'id': 't1', 'kind': 'image', 'ref': doc['id'], 'title': 'scheme'}], 'active': 't1', 'open': False})
    listed = api.post('/api/v1/desk/tool', {'chat': chat, 'tool': 'image_commands', 'args': {'search': 'kaleidoscope'}})
    assert 'filter-kaleidoscope' in listed['content'][0]['text']
    r = api.post('/api/v1/desk/tool', {'chat': chat, 'tool': 'image_run', 'args': {'commands': [
        {'command': 'colour-invert', 'params': {'select': {'box': [100, 100, 300, 300]}}},
        {'command': 'layer-new-shapes', 'params': {'name': 'Notes'}},
        {'command': 'text-add', 'params': {'text': 'Peak A', 'x': 420, 'y': 120, 'size': 30}}]}})
    assert 'error' not in r, r
    assert 'Done in the editor' in r['content'][0]['text']
    got = api.get(f'{B}/{doc["id"]}')
    assert 'Peak A' in svg_of(api, doc) and any(la['name'] == 'Notes' for la in got['layers'])
    bad = api.post('/api/v1/desk/tool', {'chat': chat, 'tool': 'image_run', 'args': {'command': 'no-such-thing'}})
    assert 'no-such-thing' in bad['error']
    assert not page.errors
