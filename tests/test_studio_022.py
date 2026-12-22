"""0.22: Scientific Graphics, the asset library, the design studio of Presentations and Posters, one source of fonts
for the editors and their exports (with the export fidelity checks), Notes (dictation, notes → prompt), AI accounts
(Gemini and more), LaTeX out of the box and the one Update button. No network, no real agent."""
from __future__ import annotations

import base64
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from engine_helpers import Api, install_fake

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'src' / 'agent_hub' / 'web' / 'src' / 'js'
KIT = ROOT / 'src' / 'agent_hub' / 'resources' / 'scientific_graphics'
S = '/api/v1/docs/slides'
A = '/api/v1/docs/assets'
P = '/api/v1/docs/poster'
PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAIAAAABCAYAAAD0In+KAAAAEElEQVR42mNk+M/wn4EIAAA8LQH/ASGqLgAAAABJRU5ErkJggg==')


def q(**kw):
    return '?' + urllib.parse.urlencode(kw)


def raw(api, method, path, data: bytes, expect=200):
    return api.call(method, path, raw=data, headers={'Content-Type': 'application/octet-stream'}, expect=expect)


@pytest.fixture
def hub(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('USERPROFILE', str(tmp_path / 'home'))
    (tmp_path / 'home').mkdir()
    from agent_hub.engine.runner import start
    handle = start(tmp_path / 'data', detect=False, ticker=False)
    install_fake(handle.engine)
    api = Api(handle.url, handle.token())
    api.call('PUT', '/api/v1/settings', {'first_run_done': True, 'mode': 'local'})
    yield handle, api
    handle.stop()


def new_deck(api, name='Kit test', size='16:9'):
    return api.post(S, {'name': name, 'template': '(none)', 'size': size})


# ======================================================================= the kit that comes with Mona
def test_the_kit_is_bundled_complete_and_unchanged():
    kit = json.loads((KIT / 'kit.json').read_text(encoding='utf8'))
    palette = json.loads((KIT / 'Palette.json').read_text(encoding='utf8'))
    # the palette's names and hex codes are the package's own; the roles of the methods and preparations kept
    assert [(s['name'], s['hex']) for s in kit['palette']] == [(k, v.upper()) for k, v in palette.items()]
    roles = {s['name']: s['role'] for s in kit['palette']}
    assert roles['Copper'] == 'RT nc-AFM' and roles['Cobalt'] == 'LT nc-AFM' and roles['Tide'] == 'STM'
    assert roles['Fern'] == 'Deposition' and roles['Mulberry'] == 'Heating' and roles['Iris'] == 'Sputtering'
    ids = {s['id'] for s in kit['symbols']}
    assert len(ids) == 103 and {'ag-sputtering', 'sputtering', 'ag-sputtering-line', 'co-tip', 'co-tip-line'} <= ids
    assert next(s for s in kit['symbols'] if s['id'] == 'ag-sputtering')['label'] == 'Ag⁺ sputtering'
    pairs = [s for s in kit['symbols'] if s['pair']]
    assert pairs and all({s['id'], s['pair']} <= ids and s['variant'] in ('filled', 'outline') for s in pairs)
    # every material and face, the alternative (111) salt terminations included, each with its own lattice
    labels = {s['label'] for s in kit['surfaces']}
    assert len(labels) == 48 and {'Ag(111)', 'KCl(001)', 'KCl(111) K⁺', 'KCl(111) Cl⁻', 'LiF(111) F⁻'} <= labels
    for s in kit['surfaces'] + kit['symbols']:
        assert re.fullmatch(r'[a-z0-9/\-]+\.svg', s['file']), s['file']             # plain, safe file names
        assert (KIT / s['file']).read_bytes().lstrip().startswith(b'<svg')
    assert {l['kind'] for l in kit['layouts']} == {'slide', 'poster', 'block'} and kit['frame']['items']
    # the approved files byte for byte (SHA256SUMS written from the kit), nothing personal in the public copy
    import hashlib
    for line in (KIT / 'SHA256SUMS').read_text().splitlines():
        digest, rel = line.split(None, 1)
        assert hashlib.sha256((KIT / rel.strip()).read_bytes()).hexdigest() == digest, rel
    assert not re.search(r'Maxime|Leopold|University of Basel', (KIT / 'kit.json').read_text(encoding='utf8'))


def test_svg_from_a_user_is_cleaned():
    from agent_hub.documents import assets
    bad = (b'<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
           b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 20" onload="alert(1)"><script>alert(1)</script>'
           b'<a href="https://example.org/x"><rect width="5" height="5" style="fill:url(https://example.org/a.png)"/></a>'
           b'<use href="#a"/><image href="data:image/png;base64,AAAA"/><foreignObject><div>hi</div></foreignObject></svg>')
    out = assets.sanitise_svg(bad).decode()
    for gone in ('script', 'onload', 'ENTITY', 'example.org', 'foreignObject'):
        assert gone not in out, gone
    assert 'href="#a"' in out and 'data:image/png' in out and assets.svg_size(bad) == (10.0, 20.0)
    with pytest.raises(assets.AssetError):
        assets.add(b'not a picture', 'x.png')


# ======================================================================= the asset library through the API
def test_place_a_symbol_and_a_surface_frame_and_keep_them_portable(hub):
    handle, api = hub
    d = new_deck(api)
    path = d['path']
    ov = api.get(A)
    assert len(ov['kit']['symbols']) == 103 and ov['colours'][0]['name'] == 'Scientific Graphics'
    assert [s['hex'] for s in ov['colours'][0]['swatches']][:3] == ['#BB5419', '#182E39', '#006D70']
    sym = api.post(A + '/place', {'path': path, 'id': 'symbol:ag-sputtering'})
    assert sym == {'src': 'media/ag-sputtering.svg', 'kind': 'image', 'w': 48.0, 'h': 48.0, 'name': 'Ag⁺ sputtering'}
    assert api.post(A + '/place', {'path': path, 'id': 'symbol:ag-sputtering'})['src'] == sym['src']   # stored once
    frame = api.post(A + '/layout', {'path': path, 'id': 'frame:ag-111'})
    kinds = {i.get('frame'): i for i in frame['items']}
    assert set(kinds) == {'lattice', 'scan', 'label', 'settings'}
    assert len({i['group'] for i in frame['items']}) == 1                            # one group: moved together
    assert kinds['lattice']['src'] == 'media/ag-111.svg' and kinds['lattice']['surface'] == 'ag-111'
    assert kinds['scan']['src'] == '' and kinds['scan']['placeholder'] and kinds['scan']['fit'] == 'contain'
    assert kinds['scan']['w'] / kinds['lattice']['w'] == pytest.approx(428 / 600, rel=1e-3)      # the kit's inset
    assert 'Ag(111)' in kinds['label']['html']
    # on a slide, saved, reopened, copied, exported as .zip and imported again: still a frame, still editable
    deck = api.get(S + '/deck' + q(path=path))['deck']
    deck['slides'][0]['items'] += frame['items']
    api.call('PUT', S + '/deck', {'path': path, 'deck': deck})
    scan = raw(api, 'POST', S + '/media' + q(path=path, name='scan.png'), PNG)
    deck = api.get(S + '/deck' + q(path=path))['deck']
    for it in deck['slides'][0]['items']:
        if it.get('frame') == 'scan':
            it['src'] = scan['src']
            it.pop('placeholder')
    api.call('PUT', S + '/deck', {'path': path, 'deck': deck})
    data = api.call('GET', S + '/zip' + q(path=path), expect=200)
    names = zipfile.ZipFile(io.BytesIO(data)).namelist() if isinstance(data, bytes) else []
    if names:
        assert any(n.endswith('media/ag-111.svg') for n in names) and any(n.endswith('media/scan.png') for n in names)
    copy = api.post(S + '/copy', {'path': path, 'name': 'Kit copy'})
    again = [i for i in copy['deck']['slides'][0]['items'] if i.get('frame')]
    assert {i['frame'] for i in again} == {'lattice', 'scan', 'label', 'settings'}
    assert next(i for i in again if i['frame'] == 'scan')['src'] == 'media/scan.png'
    assert (Path(copy['folder']) / 'media' / 'ag-111.svg').is_file()


def test_older_decks_load_and_save_back_unchanged():
    from agent_hub.documents import deck as model
    old = model.new_deck('Old', '16:9')
    once = model.validate(json.loads(json.dumps(old)))
    assert json.dumps(once, sort_keys=True) == json.dumps(model.validate(once), sort_keys=True)
    assert all(k not in json.dumps(once) for k in ('"group"', '"crop"', '"filters"', 'background_fit'))
    item = model.normalise_item({'type': 'image', 'src': 'media/a.png', 'crop': [0.6, 0, 0.6, 0], 'filters':
                                 {'brightness': 1, 'blur': 99, 'nope': 3}, 'mask': 'star', 'group': 'g1'})
    assert item['crop'][0] + item['crop'][2] <= 0.95 and item['filters'] == {'blur': 40.0} and 'mask' not in item
    shape = model.normalise_item({'type': 'shape', 'shape': 'path', 'points': [[0, 0]]})
    assert shape['shape'] == 'rect'                              # a path needs two points
    studio = model.validate({'format': model.FORMAT, 'size': 'custom', 'width': 300, 'height': 40000, 'slides': []})
    assert (studio['width'], studio['height']) == (300.0, 8000.0)


def test_kit_templates_studio_bundles_and_favourites(hub):
    handle, api = hub
    ov = api.get(S)
    assert 'Scientific Graphics' in [t['label'] for t in ov['templates']]
    assert {'Scientific Graphics: Two studies', 'Scientific Graphics: Three methods'} <= {
        t['label'] for t in api.get(P)['templates']['poster']}
    sg = api.post(S, {'name': 'Talk', 'template': 'Scientific Graphics'})
    assert len(sg['deck']['slides']) == 8 and sg['deck']['theme']['accent_color'] == '#006D70'
    # the studio: edit a copy of a kit symbol; the kit itself can never be replaced
    st = api.post(A + '/studio', {'edit': 'symbol:stm'})
    assert st['editable'] is False and api.get(S + '/deck' + q(path=st['path']))['deck']['size'] == 'custom'
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8"><rect width="8" height="8" fill="#006D70"/></svg>'
    mine = api.post(A + '/studio/save', {'path': st['path'], 'picture': svg, 'edit': 'symbol:stm', 'keep_original': False})
    assert mine['replaced'] is False and mine['name'] == 'STM (edited)'
    # Edit on one's own asset: a duplicate by default, the original replaced only when "Keep original" is off
    st2 = api.post(A + '/studio', {'edit': mine['id']})
    assert st2['editable'] is True
    dup = api.post(A + '/studio/save', {'path': st2['path'], 'picture': svg.replace('8 8', '9 9'), 'edit': mine['id']})
    assert dup['id'] != mine['id'] and not dup['replaced']
    rep = api.post(A + '/studio/save', {'path': st2['path'], 'picture': svg.replace('8 8', '7 7'), 'edit': mine['id'],
                                        'keep_original': False})
    assert rep['id'] == mine['id'] and rep['replaced'] and rep['w'] == 7.0
    # an SVG kept as a template, a page saved as a template, colour favourites, then a bundle into another Mona
    tpl = raw(api, 'POST', A + '/add' + q(name='frame.svg', kind='template'), svg.encode())
    assert tpl['kind'] == 'template'
    d = new_deck(api)
    page = api.post(A + '/page', {'path': d['path'], 'index': 0, 'name': 'Title page'})
    back = api.get(A + '/page' + q(path=d['path'], id=page['id']))
    assert back['slide']['items'] and back['name'] == 'Title page'
    api.call('PUT', A + '/favourites', {'colours': ['#123456', 'red', '#abcdef']})
    assert [c['hex'] for c in api.get(A)['colours'][1]['swatches']] == ['#123456', '#ABCDEF']
    bundle = api.call('POST', A + '/export', {'ids': []})
    from agent_hub.documents import assets, settings
    settings.save({'documents_root': str(Path(handle.engine.root).parent / 'other')})
    got = raw(api, 'POST', A + '/import' + q(name='Mona assets.zip'), bundle)
    assert len(got['added']) == 4 and got['skipped'] == 0 and got['favourites'] == 2
    assert {a['kind'] for a in assets.list_library()} == {'asset', 'template', 'page'}


# ======================================================================= fonts: one source for page and export
def _faces(path):
    from agent_hub.documents import fonts
    return fonts.read_faces(Path(path))


def test_fonts_resolve_to_real_files_and_say_what_is_missing(tmp_path):
    from agent_hub.documents import fonts, settings
    settings.configure(tmp_path / 'data')
    found = [p for p in Path('/usr/share/fonts').rglob('LiberationSerif-*.ttf')] if Path('/usr/share/fonts').is_dir() else []
    if not found:
        pytest.skip('no Liberation fonts on this computer')
    fonts.use_dirs(only=[found[0].parent])
    try:
        times = fonts.resolve('Times New Roman')
        assert times['status'] == 'substitute' and times['family'] == 'Liberation Serif'
        assert set(times['styles']) == {'regular', 'bold', 'italic', 'bolditalic'}
        assert fonts.resolve('Liberation Serif')['status'] == 'exact'
        garamond = fonts.resolve('Garamond')
        assert garamond['status'] == 'fallback' and 'add its font file' in garamond['message']
        data, mime = fonts.face_file('Times New Roman', 'bold')
        assert mime == 'font/ttf' and _faces(found[0])                          # a real font file is served
        css = fonts.face_css(['Times New Roman'], actual=True)
        assert css.count('@font-face') == 4 and 'font-family: "Liberation Serif"' in css
        text = fonts.rename_families("p { font-family: 'Times New Roman', serif; }", fonts.actual_names(['Times New Roman']))
        assert text.startswith("p { font-family: 'Liberation Serif', 'Times New Roman'")
        assert fonts.families_in('<span style="font-family: Inter">a</span><font face="Arial">b</font>') == ['Inter', 'Arial']
    finally:
        fonts.use_dirs()


def _pdffonts(pdf: bytes, tmp_path) -> set[str]:
    out = tmp_path / 'x.pdf'
    out.write_bytes(pdf)
    try:
        text = subprocess.run(['pdffonts', str(out)], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        from pypdf import PdfReader
        names = set()
        for page in PdfReader(io.BytesIO(pdf)).pages:
            for f in (page.get('/Resources') or {}).get('/Font', {}).values():
                names.add(str(f.get_object().get('/BaseFont', '')).lstrip('/'))
        return {re.sub(r'^[A-Z]{6}\+', '', n) for n in names}
    return {re.sub(r'^[A-Z]{6}\+', '', line.split()[0]) for line in text.splitlines()[2:] if line.strip()}


def test_the_abstract_pdf_embeds_the_font_the_editor_shows(hub, tmp_path):
    """The reproduced cause (0.21.3): the editor resolved "Calibri" with the device's fonts and the engine with its
    own, silently — the PDF named fonts it did not contain and broke lines elsewhere. Now both use the engine's
    font files, the PDF names the font really embedded, and the export says what was replaced."""
    from agent_hub.newspaper import render as pdf_render
    if not pdf_render.renderer_name():
        pytest.skip('no PDF renderer on this computer')
    handle, api = hub
    p = api.post(P, {'title': 'Fonts', 'abstract': 'Conference_Abstract'})
    got = api.get(P + '/abstract' + q(project=p['id']))
    doc = dict(got['abstract'], html='<p data-role="title">Δf on NaCl(001)</p><p data-role="body">Regular, '
               '<b>bold</b>, <i>italic</i> and <b><i>bold italic</i></b>: 4.8 K, µ, Å, ±.</p>')
    doc['styles'] = dict(doc.get('styles') or {}, base={'font-family': 'Times New Roman', 'font-size': '11pt'})
    api.call('PUT', P + '/abstract', {'project': p['id'], 'abstract': doc, 'base_mtime': got['mtime']})
    r = api.post(P + '/export', {'project': p['id'], 'format': 'pdf'})
    pdf = base64.b64decode(r['data'])
    report = {f['requested']: f for f in r['fonts']['fonts']}
    actual = report['Times New Roman']['family']
    embedded = _pdffonts(pdf, tmp_path)
    stem = actual.replace(' ', '')
    assert any(stem in name.replace('-', '') for name in embedded), (actual, embedded)
    assert not any('TimesNewRoman' in n.replace('-', '') for n in embedded) or actual == 'Times New Roman'
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(pdf))
    text = reader.pages[0].extract_text()
    assert 'bold italic' in text and 'Å' in text
    box = reader.pages[0].mediabox
    assert (round(float(box.width) * 25.4 / 72), round(float(box.height) * 25.4 / 72)) == (210, 297)   # A4


# ======================================================================= the browser: editor, picker, export
def _default_browsers() -> str:
    if sys.platform == 'win32':
        return str(Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData' / 'Local')) / 'ms-playwright')
    if sys.platform == 'darwin':
        return str(Path.home() / 'Library' / 'Caches' / 'ms-playwright')
    return str(Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache') / 'ms-playwright')


os.environ.setdefault('PLAYWRIGHT_BROWSERS_PATH', _default_browsers())


def _browser(**launch):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip('playwright is not installed (pip install playwright && playwright install chromium)')
    pw = sync_playwright().start()
    try:
        browser = pw.chromium.launch(**launch)
    except Exception as exc:
        pw.stop()
        pytest.skip(f'Chromium for Playwright is not available: {str(exc).splitlines()[0]}')
    return pw, browser


def _open_deck(handle, api, browser, path, errors, **ctx_kw):
    ctx = browser.new_context(viewport={'width': 1400, 'height': 900}, **ctx_kw)
    ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
    ctx.add_init_script(f"localStorage.setItem('mona-slides-deck', {json.dumps(path)})")
    page = ctx.new_page()
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(handle.url + '/#/slides')
    page.wait_for_selector('.slide-stage .slide-page')
    # a notice about a font the runner lacks may sit over the ribbon for a few seconds: out of the clicks' way
    page.add_style_tag(content='#toasts { pointer-events: none !important; } #toasts * { pointer-events: none !important; }')
    return page


def _items(page):
    return page.evaluate("() => document.querySelectorAll('.slide-stage .slide-item').length")


def test_scientific_graphics_in_presentations_and_posters(hub):
    """Open Scientific Graphics, find a symbol or a lattice by name, insert, place, undo; choose Ag(111), add a scan,
    change it, reopen with the frame still editable — from Presentations and from a poster."""
    handle, api = hub
    d = new_deck(api)
    pw, browser = _browser()
    errors = []
    try:
        page = _open_deck(handle, api, browser, d['path'], errors)
        before = _items(page)
        page.click('.doc-ribbon >> text=Scientific Graphics')
        page.wait_for_selector('.asset-sheet .asset-cell')
        page.fill('.asset-search', 'Ag+ sputter')
        assert page.locator('.asset-cell .asset-name').all_inner_texts() == ['Ag⁺ sputtering']
        page.click('.asset-cell[data-symbol="ag-sputtering"]')
        page.wait_for_selector('.slide-item.it-image.selected')
        assert _items(page) == before + 1 and page.locator('.asset-sheet').count() == 0      # selected, placed
        page.keyboard.press('ArrowRight')
        page.keyboard.press('Control+z')
        page.keyboard.press('Control+z')
        page.wait_for_function(f'() => document.querySelectorAll(".slide-stage .slide-item").length === {before}')
        page.keyboard.press('Control+y')
        page.wait_for_function(f'() => document.querySelectorAll(".slide-stage .slide-item").length === {before + 1}')
        # a lattice by name, then Ag(111) by material and face
        page.click('.doc-ribbon >> text=Scientific Graphics')
        page.click('.asset-sheet .seg >> text=Surfaces')
        page.fill('.asset-search', 'KCl(111)')
        assert page.locator('.asset-grid.surfaces .asset-name').all_inner_texts() == ['KCl(111) K⁺', 'KCl(111) Cl⁻']
        page.fill('.asset-search', '')
        page.select_option('[aria-label=Material]', 'Ag')
        page.select_option('[aria-label=Face]', 'ag-111')
        page.click('.asset-sheet >> text=Insert frame')
        page.wait_for_selector('.slide-groupbox')
        assert page.evaluate("() => document.querySelectorAll('.slide-item.selected').length") == 4
        # add the scan, then change it (the lattice stays)
        with page.expect_file_chooser() as fc:
            page.click('.props-body >> text=Add your scan…')
        fc.value.set_files(files=[{'name': 'scan.png', 'mimeType': 'image/png', 'buffer': PNG}])
        page.wait_for_function("() => !document.querySelector('.slide-item.it-empty')")
        page.wait_for_timeout(1700)                                                   # saved by itself
        deck = api.get(S + '/deck' + q(path=d['path']))['deck']
        frame = {i['frame']: i for i in deck['slides'][0]['items'] if i.get('frame')}
        assert frame['scan']['src'] == 'media/scan.png' and frame['lattice']['src'] == 'media/ag-111.svg'
        page.click('.slide-stage .slide-item img[alt=Scan]', modifiers=['Alt'])      # Alt: one item of the group
        with page.expect_file_chooser() as fc:
            page.click('.props-body >> text=Change the scan…')
        fc.value.set_files(files=[{'name': 'scan2.png', 'mimeType': 'image/png', 'buffer': PNG + b'\0'}])
        page.wait_for_timeout(1900)
        deck = api.get(S + '/deck' + q(path=d['path']))['deck']
        frame = {i['frame']: i for i in deck['slides'][0]['items'] if i.get('frame')}
        assert frame['scan']['src'] == 'media/scan2.png' and frame['lattice']['src'] == 'media/ag-111.svg'
        # reopened: still one editable group
        page.reload()
        page.wait_for_selector('.slide-stage .slide-page')
        page.click('.slide-stage .slide-item img[alt=Scan]')
        assert page.evaluate("() => document.querySelectorAll('.slide-item.selected').length") == 4
        assert 'Surface frame'.upper() in page.inner_text('.slide-props')
        # the same picker on a poster
        pid = api.post(P, {'title': 'Poster test', 'poster': True})['id']
        page.goto(handle.url + '/#/poster/' + urllib.parse.quote(pid) + '/poster')
        page.wait_for_selector('.slide-stage .slide-page')
        n = _items(page)
        page.click('.doc-ribbon >> text=Scientific Graphics')
        page.fill('.asset-search', 'STM')
        page.click('.asset-cell[data-symbol="stm"]')
        page.wait_for_function(f'() => document.querySelectorAll(".slide-stage .slide-item").length === {n + 1}')
        page.keyboard.press('Control+z')
        page.wait_for_function(f'() => document.querySelectorAll(".slide-stage .slide-item").length === {n}')
        assert errors == []
    finally:
        browser.close()
        pw.stop()


def test_palette_favourites_without_hex_codes_or_a_theme_change(hub):
    handle, api = hub
    d = new_deck(api)
    pw, browser = _browser()
    errors = []
    try:
        page = _open_deck(handle, api, browser, d['path'], errors)
        theme_before = api.get(S + '/deck' + q(path=d['path']))['deck']['theme']
        page.click('.doc-ribbon >> text=Shape')
        page.click('.menu >> text=Rectangle')
        page.click('.props-body .swatch-btn >> nth=0')                       # Fill › favourites
        assert page.inner_text('.swatch-pop .swatch-title >> nth=0').startswith('Scientific Graphics')
        page.click('.swatch-pop [data-colour="#78499E"]')                    # Iris (sputtering)
        end = time.time() + 20                                                # saved after a pause (slower runners)
        while True:
            deck = api.get(S + '/deck' + q(path=d['path']))['deck']
            if deck['slides'][0]['items'][-1].get('fill_color') == '#78499E' or time.time() > end:
                break
            time.sleep(0.25)
        assert deck['slides'][0]['items'][-1]['fill_color'] == '#78499E'
        assert deck['theme'] == theme_before                                  # no theme was applied
        assert errors == []
    finally:
        browser.close()
        pw.stop()


def test_groups_layers_paths_and_a_studio_asset(hub):
    handle, api = hub
    d = new_deck(api)
    pw, browser = _browser()
    errors = []
    try:
        page = _open_deck(handle, api, browser, d['path'], errors)
        box = page.locator('.slide-stage .slide-page').bounding_box()
        page.click('.doc-ribbon >> text=Shape')
        page.click('.menu >> text=Draw point by point')
        box = box or page.locator('.slide-stage .slide-page').bounding_box()      # (it was being drawn again at that moment)
        for x, y in ((0.1, 0.8), (0.2, 0.6), (0.3, 0.85)):
            page.mouse.click(box['x'] + box['width'] * x, box['y'] + box['height'] * y)
        page.keyboard.press('Enter')
        page.wait_for_selector('.slide-item.it-shape.selected')
        page.click('.slide-stage', position={'x': 4, 'y': 4})
        page.keyboard.press('Control+a')
        page.keyboard.press('Control+g')
        page.wait_for_selector('.slide-groupbox')
        page.click('.slide-props .seg >> text=Layers')
        assert page.locator('.layer-name').first.inner_text() == 'Path'
        page.wait_for_timeout(1900)
        items = api.get(S + '/deck' + q(path=d['path']))['deck']['slides'][0]['items']
        assert len({i.get('group') for i in items}) == 1 and items[-1]['shape'] == 'path' and len(items[-1]['points']) == 3
        # Create asset → the studio → Save → it is in the library and placed back on the page
        page.click('.doc-ribbon >> text=Assets')
        page.click('.asset-sheet >> text=Create asset')
        page.fill('.dialog input[type=text]', 'Marker')
        page.click('.dialog .btn.primary')
        page.wait_for_function("() => document.querySelector('.topbar .sub').textContent.includes('Asset studio')")
        page.click('.doc-ribbon >> text=Shape')
        page.click('.menu >> text=Star')
        page.click('.topbar >> text=Save asset')
        page.click('.dialog .btn.primary')
        page.click('.dialog >> text=Place it on my page')
        page.wait_for_function("() => !document.querySelector('.topbar .sub').textContent.includes('Asset studio')")
        lib = api.get(A)['library']
        assert [a['name'] for a in lib] == ['Marker']
        svg = api.call('GET', A + '/file' + q(id=lib[0]['id']))
        assert b'<polygon' in svg and b'viewBox' in svg
        assert errors == []
    finally:
        browser.close()
        pw.stop()


EXPORT_DECK = [
    {'id': 'a1', 'type': 'text', 'x': 48, 'y': 30, 'w': 864, 'h': 70, 'html':
     "<p style=\"margin:0; font-family:'Fira Sans'; font-size:34pt; font-weight:600; color:#182E39;\">Charge dissipation on NaCl(001)</p>"},
    {'id': 'a2', 'type': 'text', 'x': 48, 'y': 120, 'w': 520, 'h': 300, 'html':
     "<p align=\"justify\" style=\"margin:0; font-family:'Fira Sans'; font-size:18pt; color:#1A1D22;\">Regular text with <b>bold</b>, "
     "<i>italic</i> and <b><i>bold italic</i></b> runs; Δf = −12 Hz at 4.8 K, µ, Å and ± signs. This paragraph is justified "
     "and long enough to wrap several times, so every word has its own place on its line.</p>"
     "<p align=\"right\" style=\"margin:0; font-family:'Fira Sans'; font-size:14pt; color:#526975;\">Right aligned <u>underlined</u> and <s>struck</s></p>"},
    {'id': 'a3', 'type': 'shape', 'x': 600, 'y': 130, 'w': 300, 'h': 120, 'shape': 'rounded', 'fill_color': '#006D70', 'radius': 14,
     'opacity': 0.6, 'html': "<p align=\"center\" style=\"margin:0; font-family:'Fira Sans'; font-size:16pt; color:#FFFFFF;\">60 % opacity</p>"},
    {'id': 'a4', 'type': 'text', 'x': 600, 'y': 280, 'w': 300, 'h': 120, 'rotation': -8, 'html':
     "<ul style=\"margin:0; font-family:'Fira Sans'; font-size:15pt; color:#BB5419;\"><li>first point</li><li>second point wraps onto another line</li></ul>"},
    {'id': 'a5', 'type': 'shape', 'x': 640, 'y': 430, 'w': 120, 'h': 90, 'shape': 'star', 'sides': 5, 'inner': 0.45, 'fill_color': '#78499E'},
]


def test_the_raster_export_draws_what_the_editor_shows(hub):
    """The canonical content-only render of a page (the editor's own layout) against the picture the PDF and PNG
    exports are made of, at the same size. Tolerance (antialiasing): under 1 % of the inked pixels may differ by more
    than 64 grey levels. Before 0.22 this was about 24 % (shifted words, bullets, opacity, missing strike-through)."""
    from PIL import Image, ImageChops
    handle, api = hub
    d = new_deck(api)
    deck = d['deck']
    deck['theme'].update(title_font='Fira Sans', body_font='Fira Sans')
    deck['slides'][0]['items'] = EXPORT_DECK
    api.call('PUT', S + '/deck', {'path': d['path'], 'deck': deck})
    pw, browser = _browser()
    errors = []
    try:
        page = _open_deck(handle, api, browser, d['path'], errors)
        page.set_viewport_size({'width': 2000, 'height': 1200})
        data = page.evaluate("""async (path) => {
          const m = await import('/js/slides.js'); const { api } = await import('/js/api.js');
          const deck = (await api.get('/api/v1/docs/slides/deck?path=' + encodeURIComponent(path))).deck;
          await m.pageReady(Object.assign({}, deck, { _path: path }), [0], null);
          const fit = m.fittedSlide(deck, 0, path, 1920);
          const holder = document.createElement('div'); holder.id = 'canon';
          holder.style.cssText = 'position:fixed;left:0;top:0;z-index:99999;background:#fff';
          holder.append(fit); document.body.append(holder);
          const c = await m.slideCanvas(deck, 0, path, 1920);
          await new Promise((r) => setTimeout(r, 500));
          return c.toDataURL('image/png'); }""", d['path'])
        editor = Image.open(io.BytesIO(page.locator('#canon .slide-fit').screenshot())).convert('L')
        export = Image.open(io.BytesIO(base64.b64decode(data.split(',')[1]))).convert('L')
        assert export.size == (1920, 1080) and editor.size == export.size
        diff = ImageChops.difference(editor, export)
        ink = [i for i, (a, b) in enumerate(zip(editor.getdata(), export.getdata())) if a < 200 or b < 200]
        values = list(diff.getdata())
        over = sum(1 for i in ink if values[i] > 64)
        if not (ink and over / len(ink) < 0.01):                              # say where, to find the cause
            box = Image.frombytes('L', diff.size, bytes(255 if v > 64 else 0 for v in values)).getbbox()
        assert ink and over / len(ink) < 0.01, f'{over} of {len(ink)} inked pixels differ, within {box}'
        # the PDF of the slides: one page per slide, at the slide's size, the same picture
        r = api.call('POST', S + '/pdf', {'path': d['path'], 'pages': [data], 'title': 'Fidelity'})
        from pypdf import PdfReader
        pdf = PdfReader(io.BytesIO(r))
        assert len(pdf.pages) == 1 and (round(float(pdf.pages[0].mediabox.width)), round(float(pdf.pages[0].mediabox.height))) == (960, 540)
        # the vector SVG keeps text as text, in the same font and places
        svg = page.evaluate("""async (path) => { const m = await import('/js/slides.js'); const { api } = await import('/js/api.js');
          const deck = (await api.get('/api/v1/docs/slides/deck?path=' + encodeURIComponent(path))).deck; return m.slideSvg(deck, 0, path); }""", d['path'])
        assert '>Charge<' in svg and 'Fira Sans' in svg and '<polygon' in svg and 'opacity="0.6"' in svg
        assert errors == []
    finally:
        browser.close()
        pw.stop()


def test_an_a0_poster_pdf_has_the_paper_size_and_the_png_export_its_pixels(hub):
    handle, api = hub
    pid = api.post(P, {'title': 'A0 test', 'poster': True, 'size': 'A0 portrait'})['id']
    path = api.get(P + '/project' + q(project=pid))['poster']['path'] if 'poster' in api.get(P + '/project' + q(project=pid)) else ''
    if not path:
        path = str(next((Path(handle.engine.documents.conf().get('documents_root') or '') or Path.home()).glob('**/A0 test/*.spmdeck'), ''))
    deck = api.get(S + '/deck' + q(path=path))['deck']
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (1200, round(1200 * deck['height'] / deck['width'])), 'white').save(buf, 'JPEG')
    page = 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode()
    from pypdf import PdfReader
    pdf = PdfReader(io.BytesIO(api.call('POST', S + '/pdf', {'path': path, 'pages': [page]})))
    box = pdf.pages[0].mediabox
    assert (round(float(box.width) * 25.4 / 72), round(float(box.height) * 25.4 / 72)) == (841, 1189)
    png = io.BytesIO()
    Image.new('RGB', (1920, 1080), 'white').save(png, 'PNG')
    z = zipfile.ZipFile(io.BytesIO(api.call('POST', S + '/png', {'path': path, 'pages': ['data:image/png;base64,' + base64.b64encode(png.getvalue()).decode()]})))
    assert Image.open(z.open(z.namelist()[0])).size == (1920, 1080)


def test_the_pptx_export_keeps_groups_paths_and_empty_picture_boxes(hub, tmp_path):
    pytest.importorskip('pptx')
    handle, api = hub
    d = new_deck(api)
    frame = api.post(A + '/layout', {'path': d['path'], 'id': 'frame:kcl-001'})
    deck = d['deck']
    deck['slides'][0]['items'] = frame['items'] + [
        {'id': 'p1', 'type': 'shape', 'x': 10, 'y': 10, 'w': 100, 'h': 60, 'shape': 'path', 'points': [[0, 0], [1, 0.5], [0, 1]],
         'closed': True, 'fill_color': '#417548', 'name': 'Tip'},
        {'id': 'h1', 'type': 'text', 'x': 10, 'y': 200, 'w': 100, 'h': 40, 'hidden': True, 'html': '<p>secret</p>'}]
    api.call('PUT', S + '/deck', {'path': d['path'], 'deck': deck})
    lattice = next(i for i in frame['items'] if i.get('frame') == 'lattice')       # an SVG goes as the page's picture
    out = api.call('POST', S + '/pptx', {'path': d['path'], 'deck': None,
                                         'rasters': {lattice['id']: 'data:image/png;base64,' + base64.b64encode(PNG).decode()}})
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    prs = Presentation(io.BytesIO(out))
    shapes = list(prs.slides[0].shapes)
    groups = [s for s in shapes if s.shape_type == MSO_SHAPE_TYPE.GROUP]
    assert len(groups) == 1 and len(list(groups[0].shapes)) == 4
    assert 'Scan' in [s.name for s in groups[0].shapes]                          # the empty picture box
    assert any(s.name == 'Tip' and s.shape_type == MSO_SHAPE_TYPE.FREEFORM for s in shapes)
    assert 'secret' not in ''.join(s.text_frame.text for s in shapes if s.has_text_frame)


# ======================================================================= Notes: dictation and notes → prompt
def test_notes_dictation_and_notes_to_prompt(hub, monkeypatch):
    handle, api = hub
    from agent_hub.voice import speech
    monkeypatch.setattr(speech, 'available', lambda lang='en': True)
    monkeypatch.setattr(speech.Transcriber, 'transcribe_pcm16', staticmethod(lambda pcm, rate, lang: 'dictated words'))
    note = api.post('/api/v1/notes', {'title': 'Ideas', 'body': 'compare RT and LT nc-AFM on KCl, deadline Friday'})
    pw, browser = _browser(args=['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'])
    errors = []
    try:
        ctx = browser.new_context(viewport={'width': 1300, 'height': 900}, permissions=['microphone'])
        ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
        page = ctx.new_page()
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(handle.url + '/#/notes/' + note['id'])
        page.wait_for_selector('.note-body')
        # the same button and shortcuts as the message box
        assert page.get_attribute('.note-toolbar .mic', 'aria-label') == 'Voice (hold F11, or Ctrl+Space)'
        page.click('.note-body')
        page.keyboard.press('End')
        page.click('.note-toolbar .mic')
        page.wait_for_selector('.note-toolbar .mic.recording')
        page.wait_for_timeout(400)
        page.click('.note-toolbar .mic')
        page.wait_for_function("() => document.querySelector('.note-body').value.endsWith('Friday dictated words')")
        page.keyboard.press('Control+Space')
        page.wait_for_selector('.note-toolbar .mic.recording')
        page.wait_for_timeout(300)
        page.keyboard.press('Control+Space')
        page.wait_for_function("() => document.querySelector('.note-body').value.split('dictated words').length === 3")
        page.keyboard.down('F11')
        page.wait_for_selector('.note-toolbar .mic.recording')
        page.wait_for_timeout(300)
        page.keyboard.up('F11')
        page.wait_for_function("() => document.querySelector('.note-body').value.split('dictated words').length === 4")
        # to prompt, written by the chosen model, then into a new project with another model
        page.click('.note-toolbar >> text=To prompt')
        page.select_option('.dialog select', 'fake-chat')
        page.click('.dialog .btn.primary')
        page.wait_for_selector('.prompt-text')
        assert page.input_value('.prompt-text').startswith('Part 1 of the answer')
        page.select_option('[aria-label="Send to"]', 'new-project')
        page.fill('[aria-label="Name of the new project"]', 'AFM comparison')
        page.select_option('[aria-label="Model that answers"]', 'fake')
        page.click('.dialog .btn.primary')
        page.wait_for_function("() => location.hash.startsWith('#/chat/')")
        cid = page.evaluate('location.hash').split('/')[-1]
        chat = api.get('/api/v1/chats/' + cid)
        project = next(p for p in api.get('/api/v1/projects')['projects'] if p['name'] == 'AFM comparison')
        assert chat['backend'] == 'fake' and chat['project'] == project['id']
        assert chat['messages'][0]['content'].startswith('Part 1 of the answer')
        assert not [c for c in api.get('/api/v1/chats?archived=all')['chats'] if c.get('helper')]   # no helper left
        assert errors == []
    finally:
        browser.close()
        pw.stop()


def test_notes_to_prompt_into_an_existing_chat_through_the_api(hub):
    handle, api = hub
    note = api.post('/api/v1/notes', {'title': 'Plan', 'body': 'write the methods section'})
    assert 'error' in api.call('POST', f"/api/v1/notes/{note['id']}/prompt", {'backend': 'nope'}, expect=400)
    job = api.post(f"/api/v1/notes/{note['id']}/prompt", {'backend': 'fake-chat'})['job']
    for _ in range(80):
        r = api.get('/api/v1/notes/prompt/' + job)
        if r['state'] != 'running':
            break
        time.sleep(0.05)
    assert r['state'] == 'done' and r['backend'] == 'fake-chat'
    api.call('GET', '/api/v1/notes/prompt/' + job, expect=404)                     # read once, then gone


# ======================================================================= AI accounts: Gemini and more
def test_gemini_and_other_providers_can_be_connected_and_chosen(hub, monkeypatch):
    handle, api = hub
    seen = []

    class Fake(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, obj):
            data = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.headers.get('x-goog-api-key') != 'k':
                return self._send(403, {'error': {'message': 'API key not valid'}})
            self._send(200, {'models': [{'name': 'models/g-pro', 'supportedGenerationMethods': ['generateContent']},
                                        {'name': 'models/g-flash', 'supportedGenerationMethods': ['generateContent']},
                                        {'name': 'models/embed', 'supportedGenerationMethods': ['embedContent']}]})

        def do_POST(self):
            json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            seen.append(self.path)
            name = self.path.split('/models/')[1].split(':')[0]
            self._send(200, {'candidates': [{'content': {'parts': [{'text': 'notes', 'thought': True},
                                                                   {'text': 'Hello from ' + name}]}}],
                             'usageMetadata': {'promptTokenCount': 3, 'candidatesTokenCount': 2}})
    srv = HTTPServer(('127.0.0.1', 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{srv.server_port}/v1beta'
    try:
        catalog = api.get('/api/v1/providers')['catalog']
        assert {'gemini', 'openai', 'anthropic', 'mistral', 'xai', 'groq', 'openrouter', 'deepseek'} <= set(catalog)
        refused = api.call('POST', '/api/v1/providers/models', {'provider': 'gemini', 'base': base, 'api_key': 'x'}, expect=400)
        assert 'refused the key' in refused['error']
        assert api.post('/api/v1/providers/models', {'provider': 'gemini', 'base': base, 'api_key': 'k'})['models'] == ['g-flash', 'g-pro']
        c = api.post('/api/v1/providers', {'provider': 'gemini', 'model': 'models/g-flash', 'base': base, 'api_key': 'k'})
        assert c['model'] == 'g-flash'
        api.call('PATCH', '/api/v1/providers/' + c['id'], {'enabled': ['g-pro']})
        from agent_hub import scheduler, settings_store as ss
        found = [b for b in scheduler.detect_backends(ss.load_ai(), ollama_timeout=0.1) if b['kind'] == 'api']
        handle.engine.call(lambda: setattr(handle.engine, 'backends', handle.engine.backends + found))
        keys = [b['key'] for b in api.get('/api/v1/backends')['backends'] if b.get('provider') == 'gemini']
        assert keys == [f"api:{c['id']}", f"api:{c['id']}:g-pro"]
        for key, model in zip(keys, ('g-flash', 'g-pro')):
            chat = api.post('/api/v1/chats', {'backend': key})
            api.post(f"/api/v1/chats/{chat['id']}/send", {'text': 'hi', 'backend': key})
            for _ in range(80):
                msgs = api.get('/api/v1/chats/' + chat['id'])['messages']
                if msgs[-1]['role'] == 'assistant':
                    break
                time.sleep(0.05)
            assert msgs[-1]['content'] == 'Hello from ' + model                    # the thought part is left out
        assert seen == ['/v1beta/models/g-flash:generateContent', '/v1beta/models/g-pro:generateContent']
    finally:
        srv.shutdown()


# ======================================================================= LaTeX out of the box, one Update button
def test_latex_status_one_install_at_a_time_and_the_installers(hub, monkeypatch):
    handle, api = hub
    st = api.get('/api/v1/docs/latex/status')
    assert set(st) >= {'installed', 'engines', 'job', 'auto', 'hint'}
    from agent_hub.documents import tex_install
    gate = threading.Event()
    monkeypatch.setattr(tex_install, 'install_engine', lambda log: (gate.wait(5), 'tectonic')[1])
    first = api.post('/api/v1/docs/latex/engine', {})
    second = api.post('/api/v1/docs/latex/engine', {})
    assert first['id'] == second['id']                                            # never two installs at once
    gate.set()
    for name in ('install.sh', 'install-desktop.sh'):
        text = (ROOT / 'packaging' / name).read_text(encoding='utf8')
        assert 'agent-hub latex status' in text.replace('/agent-hub" latex', ' agent-hub latex') and 'latex install' in text
    js = (JS / 'settings.js').read_text(encoding='utf8')
    assert "sec_code_latex" in js and "'/api/v1/docs/latex/status'" in js


def test_the_update_button_updates_the_server_and_the_app_window_together(hub):
    """The server's restart used to reload the page while the app window's own update was still running: the
    window stayed the old one. Now the page follows both, a current server is not a failure, and the app restarts."""
    handle, api = hub
    import test_save_0211 as saved
    pw, browser = _browser()
    errors = []
    try:
        ctx = browser.new_context(viewport={'width': 1300, 'height': 900})
        ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
        ctx.add_init_script(saved.HOST)
        page = ctx.new_page()
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.route('**/api/v1/me', lambda route: route.fulfill(json={'kind': 'paired', 'name': 'phone'}))
        page.route('**/api/v1/updates/check', lambda route: route.fulfill(json={'version': '99.0.0', 'current': '0.22.0', 'newer': False, 'wheel': 'x.whl', 'notes': ''}))
        page.route('**/api/v1/updates/install', lambda route: route.fulfill(json={'ok': False, 'error': 'Already up to date.', 'current': True}))
        page.goto(handle.url + '/#/settings/updates')
        page.wait_for_selector('.update-bars, .btn.primary >> text=Update Mona')
        page.click('.btn.primary >> text=Update Mona')
        page.wait_for_function("() => window.__host.calls.includes('restartApp')", timeout=15000)
        calls = page.evaluate('() => window.__host.calls')       # (an update of the app may already run since the start)
        assert calls[-1] == 'restartApp' and calls.count('restartApp') == 1 and 'updateApp' in calls
        assert errors == []
    finally:
        browser.close()
        pw.stop()
