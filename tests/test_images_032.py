"""0.32: the picture editor's documents on the engine — opened where a picture is used (a LaTeX figure, a picture of a
presentation or a poster, a file, a chat upload), saved as layers, written back into the file in its own format, the
sketches for Mona kept out of the file — and Mona's tools (image_look, image_edit, image_open) with their undo."""
from __future__ import annotations

import base64
import io
import json
import urllib.parse
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from engine_helpers import Api, install_fake

B = '/api/v1/images'


@pytest.fixture
def hub(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    (tmp_path / 'home').mkdir()
    from agent_hub.agents.security import CredentialStore
    monkeypatch.setattr(CredentialStore, '_volatile', {})
    from agent_hub.engine.runner import start
    handle = start(tmp_path / 'data', detect=False, ticker=False)
    install_fake(handle.engine)
    yield handle, Api(handle.url, handle.token())
    handle.stop()


def png(w=120, hh=80, colour=(200, 40, 40), dot=None) -> bytes:
    im = Image.new('RGBA', (w, hh), colour + (255,))
    if dot:
        ImageDraw.Draw(im).ellipse(dot, fill=(20, 20, 220, 255))
    buf = io.BytesIO()
    im.save(buf, 'PNG')
    return buf.getvalue()


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def latex_project(api) -> Path:
    made = api.post('/api/v1/docs/latex', {'name': 'Figures', 'template': ''})
    folder = Path(made.get('path') or made['project']['path'])
    (folder / 'figures').mkdir(exist_ok=True)
    Image.new('RGB', (200, 100), (240, 240, 240)).save(folder / 'figures' / 'plot.jpg', quality=95)
    return folder


def tool(api, name, args=None, chat='', error=False):
    r = api.post('/api/v1/desk/tool', {'chat': chat, 'tool': name, 'args': args or {}})
    assert ('error' in r) == error, r
    return r['error'] if error else r['content']


def said(content):
    return '\n'.join(c['text'] for c in content if c['type'] == 'text')


# ================================================================ the documents
def test_a_latex_figure_is_edited_as_layers_and_written_back_into_its_file(hub):
    handle, api = hub
    folder = latex_project(api)
    doc = api.post(B + '/open', {'source': {'kind': 'latex', 'path': str(folder), 'file': 'figures/plot.jpg'}})
    assert doc['width'] == 200 and doc['height'] == 100 and doc['format'] == 'jpg' and doc['file'] == 'plot.jpg'
    assert [la['kind'] for la in doc['layers']] == ['raster']
    # the same file opens the same document (its layers come back)
    again = api.post(B + '/open', {'source': {'kind': 'latex', 'path': str(folder), 'file': 'figures/plot.jpg'}})
    assert again['id'] == doc['id']
    bg = doc['layers'][0]['id']
    # the page sends the layers, the picture of the file, and the sketch apart
    picture = png(200, 100, (10, 200, 10))
    staged = api.call('PUT', f'{B}/{doc["id"]}/stage/k1', raw=picture, headers={'Content-Type': 'image/png'})
    assert staged == {'staged': 'k1'}
    layers = doc['layers'] + [{'id': 'v1', 'name': 'Shapes', 'kind': 'vector', 'svg': '<rect x="1" y="1" width="5" height="5" onclick="x()"/><script>bad()</script>'},
                              {'id': 's1', 'name': 'Sketch for Mona', 'kind': 'sketch', 'svg': '<path d="M0 0 L50 50" stroke="red"/>'}]
    r = api.call('PUT', f'{B}/{doc["id"]}', {'base_rev': doc['rev'], 'layers': layers, 'rasters': {bg: 'staged:k1'}, 'flat': b64(picture),
                                            'file': b64(picture), 'sketch': b64(png(200, 100, (255, 255, 255))), 'client': 'test'})
    assert r['written'] and r['rev'] == doc['rev'] + 1
    with Image.open(folder / 'figures' / 'plot.jpg') as im:
        assert im.format == 'JPEG' and im.size == (200, 100)
        r_, g_, b_ = im.convert('RGB').getpixel((100, 50))
        assert g_ > 180 and r_ < 40
    got = api.get(f'{B}/{doc["id"]}')
    assert [la['kind'] for la in got['layers']] == ['raster', 'vector', 'sketch']
    assert 'onclick' not in got['layers'][1]['svg'] and 'script' not in got['layers'][1]['svg']
    # an old version is refused (another device or Mona changed it meanwhile)
    stale = api.call('PUT', f'{B}/{doc["id"]}', {'base_rev': doc['rev'], 'layers': layers})
    assert stale == {'conflict': True, 'rev': r['rev']}
    # going back to the original
    back = api.post(f'{B}/{doc["id"]}/revert', {})
    assert [la['kind'] for la in back['layers']] == ['raster']
    with Image.open(folder / 'figures' / 'plot.jpg') as im:
        assert im.convert('RGB').getpixel((100, 50))[0] > 200
    # outside the project: refused
    api.call('POST', B + '/open', {'source': {'kind': 'latex', 'path': str(folder), 'file': '../../etc/passwd'}}, expect=403)


def test_an_svg_figure_stays_shapes_and_the_sketch_never_goes_into_the_file(hub):
    handle, api = hub
    folder = latex_project(api)
    (folder / 'figures' / 'scheme.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="50" viewBox="0 0 200 100">'
                                                   '<circle cx="50" cy="50" r="20" fill="blue"/></svg>')
    doc = api.post(B + '/open', {'source': {'kind': 'latex', 'path': str(folder), 'file': 'figures/scheme.svg'}})
    assert (doc['width'], doc['height']) == (100, 50)
    assert doc['layers'][0]['kind'] == 'vector' and 'circle' in doc['layers'][0]['svg']
    layers = doc['layers'] + [{'id': 's1', 'name': 'Sketch', 'kind': 'sketch', 'svg': '<path d="M0 0 L9 9" stroke="#e03131"/>'}]
    r = api.call('PUT', f'{B}/{doc["id"]}', {'base_rev': doc['rev'], 'layers': layers})
    assert r['written']
    text = (folder / 'figures' / 'scheme.svg').read_text()
    assert '<circle' in text and '#e03131' not in text and 'viewBox="0 0 100 50"' in text


def test_a_chat_picture_is_a_copy_that_keeps_the_sketch(hub):
    handle, api = hub
    doc = api.call('POST', f'{B}/upload?name=photo.png', raw=png(), headers={'Content-Type': 'application/octet-stream'})
    assert doc['sketch_in_file'] is True and doc['source']['kind'] == 'upload'
    assert api.get(B)['pictures'][0]['id'] == doc['id']
    new = api.post(B + '/new', {'width': 300, 'height': 200})
    assert (new['width'], new['height']) == (300, 200)


def test_the_svg_of_shapes_is_cleaned():
    from agent_hub.imaging import ops
    s = ops.clean_svg('<g onmouseover="x()"><script>alert(1)</script><a href="https://evil">x</a><image href="data:image/png;base64,AA"/>'
                      '<foreignObject><div>h</div></foreignObject></g>')
    assert 'script' not in s and 'onmouseover' not in s and 'evil' not in s and 'foreignObject' not in s and 'data:image/png' in s
    tagged = ops.tag_ids('<rect/><g transform="rotate(5)"><circle/></g>', 'a')
    assert ops.svg_ids(tagged) == ['a1', 'a2']
    moved = ops.wrap(tagged, 'translate(3 4)')
    assert moved.count('translate(3 4)') == 2 and 'translate(3 4) rotate(5)' in moved
    assert ops.svg_ids(ops.remove_ids(tagged, ['a2'])) == ['a1']


def test_heal_makes_a_spot_disappear():
    from agent_hub.imaging import ops
    im = Image.new('RGBA', (80, 60), (100, 150, 200, 255))
    ImageDraw.Draw(im).rectangle([30, 20, 45, 35], fill=(0, 0, 0, 255))
    out = ops.heal(im, ops.mask_for(im.size, box=[28, 18, 48, 38]))
    r, g, b, a = out.getpixel((37, 27))
    assert abs(r - 100) < 12 and abs(g - 150) < 12 and abs(b - 200) < 12


# ================================================================ Mona's tools
def test_mona_sees_the_sketch_draws_properly_hides_it_and_the_user_can_undo(hub):
    handle, api = hub
    folder = latex_project(api)
    doc = api.post(B + '/open', {'source': {'kind': 'latex', 'path': str(folder), 'file': 'figures/plot.jpg'}})
    chat = api.post('/api/v1/chats', {'project': '', 'backend': 'fake'})['id']
    api.call('PUT', f'/api/v1/chats/{chat}/desk', {'tabs': [{'id': 't1', 'kind': 'image', 'ref': doc['id'], 'title': 'plot.jpg'}], 'active': 't1', 'open': True})
    layers = doc['layers'] + [{'id': 's1', 'name': 'Sketch for Mona', 'kind': 'sketch', 'svg': '<path d="M20 20 L180 80" stroke="#e03131" stroke-width="5"/>'}]
    sketch = Image.new('RGBA', (200, 100), (0, 0, 0, 0))
    ImageDraw.Draw(sketch).line([20, 20, 180, 80], fill=(224, 49, 49, 255), width=5)
    buf = io.BytesIO()
    sketch.save(buf, 'PNG')
    api.call('PUT', f'{B}/{doc["id"]}', {'base_rev': doc['rev'], 'layers': layers, 'sketch': b64(buf.getvalue()), 'write': False})
    # she looks: the picture, then the sketch over a pale copy, and the strokes
    seen = tool(api, 'image_look', chat=chat)
    assert [c['type'] for c in seen] == ['text', 'image', 'image']
    assert 'sketch' in said(seen) and 'M20 20 L180 80' in said(seen) and '200 × 100' in said(seen)
    # she draws it properly, heals a spot, hides the sketch: one change
    done = tool(api, 'image_edit', {'steps': [
        {'op': 'draw', 'svg': '<line x1="20" y1="20" x2="180" y2="80" stroke="#1971c2" stroke-width="3"/><text x="30" y="90" font-size="14">Flow</text>'},
        {'op': 'heal', 'box': [90, 40, 110, 60]},
        {'op': 'adjust', 'brightness': 0.1},
        {'op': 'hide_sketch'}]}, chat=chat)
    words = said(done)
    assert 'Changed' in words and 'Layers' in words
    got = api.get(f'{B}/{doc["id"]}')
    kinds = {la['name']: la for la in got['layers']}
    assert kinds['Sketch for Mona']['visible'] is False
    assert 'Flow' in kinds['Mona']['svg'] and 'data-id=' in kinds['Mona']['svg']
    assert got['can_undo'] and got['by'] == 'mona'
    # undo: back as it was
    tool(api, 'image_edit', {'undo': True}, chat=chat)
    got = api.get(f'{B}/{doc["id"]}')
    assert 'Mona' not in [la['name'] for la in got['layers']]
    assert [la for la in got['layers'] if la['kind'] == 'sketch'][0]['visible'] is True
    # a wrong step changes nothing and says why
    err = tool(api, 'image_edit', {'steps': [{'op': 'crop', 'box': [0, 0, 50, 50]}, {'op': 'twirl'}]}, chat=chat, error=True)
    assert 'twirl' in err
    assert api.get(f'{B}/{doc["id"]}')['width'] == 200
    # crop, rotate, resize: the size follows, the file too
    tool(api, 'image_edit', {'steps': [{'op': 'crop', 'box': [0, 0, 160, 100]}, {'op': 'rotate', 'angle': 90}, {'op': 'resize', 'width': 50}]}, chat=chat)
    got = api.get(f'{B}/{doc["id"]}')
    assert (got['width'], got['height']) == (50, 80)
    with Image.open(folder / 'figures' / 'plot.jpg') as im:
        assert im.size == (50, 80)


def test_mona_opens_a_file_and_places_a_picture_she_made(hub, tmp_path):
    handle, api = hub
    chat = api.post('/api/v1/chats', {'project': '', 'backend': 'fake'})['id']
    ws = Path(handle.engine.desk._roots({'id': chat})[0])         # a folder Mona may work in
    ws.mkdir(parents=True, exist_ok=True)
    target = ws / 'pic.png'
    target.write_bytes(png(100, 60))
    made = ws / 'arrow.png'
    made.write_bytes(png(20, 20, (0, 0, 0)))
    content = tool(api, 'image_open', {'file': str(target)}, chat=chat)
    assert 'Opened beside the chat' in said(content)
    desk = api.get(f'/api/v1/chats/{chat}')['desk']
    assert desk['tabs'][0]['kind'] == 'image'
    out = tool(api, 'image_edit', {'steps': [{'op': 'place', 'file': str(made), 'x': 10, 'y': 10, 'name': 'Arrow'}]}, chat=chat)
    assert 'placed' in said(out)
    with Image.open(target) as im:
        assert im.convert('RGB').getpixel((15, 15)) == (0, 0, 0)
    names = [p['file'] for p in json.loads(said(tool(api, 'images_list', chat=chat)))]
    assert 'pic.png' in names


# ================================================================ 0.32.1: every save kept, on any device
def test_every_save_is_kept_and_can_be_brought_back_later(hub):
    handle, api = hub
    doc = api.call('POST', f'{B}/upload?name=photo.png', raw=png(), headers={'Content-Type': 'application/octet-stream'})
    layers = doc['layers']
    rev = doc['rev']
    for i, svg in enumerate(['<rect x="1" y="1" width="5" height="5"/>', '<rect x="1" y="1" width="5" height="5"/><circle cx="9" cy="9" r="3"/>']):
        r = api.call('PUT', f'{B}/{doc["id"]}', {'base_rev': rev, 'layers': layers + [{'id': 'v1', 'name': 'Shapes', 'kind': 'vector', 'svg': svg}], 'label': f'step {i}'})
        rev = r['rev']
    versions = api.get(f'{B}/{doc["id"]}/history')['versions']
    assert [v['why'] for v in versions] == ['step 1', 'step 0']
    assert api.call('GET', f'{B}/{doc["id"]}/history/{versions[0]["id"]}')[:4] == b'\x89PNG'      # its picture, for the list
    back = api.post(f'{B}/{doc["id"]}/undo', {})
    assert 'circle' not in ''.join(la.get('svg', '') for la in back['layers']) and back['can_redo']
    again = api.post(f'{B}/{doc["id"]}/redo', {})
    assert 'circle' in ''.join(la.get('svg', '') for la in again['layers'])
    first = [v for v in api.get(f'{B}/{doc["id"]}/history')['versions'] if v['why'] == 'step 0'][0]
    old = api.post(f'{B}/{doc["id"]}/history/{first["id"]}/restore', {})
    assert [la['kind'] for la in old['layers']] == ['raster']
    # the picture as it was is kept too
    assert any('restore' in v['why'] or 'older' in v['why'] for v in api.get(f'{B}/{doc["id"]}/history')['versions'])


def test_a_picture_of_the_documents_folder_keeps_its_layers_on_another_computer(tmp_path):
    from agent_hub.imaging.library import Images
    a, b = tmp_path / 'server', tmp_path / 'laptop'
    for root in (a, b):
        (root / 'docs' / 'LaTeX' / 'P').mkdir(parents=True)
        Image.new('RGB', (20, 10), (1, 2, 3)).save(root / 'docs' / 'LaTeX' / 'P' / 'fig.png')
    one = Images(a / 'images', base=lambda: a / 'docs')
    two = Images(b / 'images', base=lambda: b / 'docs')
    assert one.id_for(a / 'docs' / 'LaTeX' / 'P' / 'fig.png') == two.id_for(b / 'docs' / 'LaTeX' / 'P' / 'fig.png')
    doc = one.open_file(a / 'docs' / 'LaTeX' / 'P' / 'fig.png', {'kind': 'latex'})
    one.save(doc['id'], {'base_rev': doc['rev'], 'layers': doc['layers'] + [{'id': 'v1', 'name': 'Shapes', 'kind': 'vector', 'svg': '<rect width="3" height="3"/>'}]})
    # the offline copy brings the folder and the file over (another path, another time stamp, the same bytes)
    import shutil
    shutil.copytree(a / 'images', b / 'images', dirs_exist_ok=True)
    shutil.copy(a / 'docs' / 'LaTeX' / 'P' / 'fig.png', b / 'docs' / 'LaTeX' / 'P' / 'fig.png')
    import os
    os.utime(b / 'docs' / 'LaTeX' / 'P' / 'fig.png', (1, 1))
    there = two.open_file(b / 'docs' / 'LaTeX' / 'P' / 'fig.png', {'kind': 'latex'})
    assert [la['kind'] for la in there['layers']] == ['raster', 'vector']
