"""0.29: Astrophoto — sky pictures imported in parts, edited with a recipe (never changing the picture), previews,
1:1 views and exports that look the same, undo and redo, and Mona's tools — on a made-up sky (no telescope)."""
from __future__ import annotations

import io
import json
import urllib.parse

import numpy as np
import pytest

from engine_helpers import Api, install_fake

B = '/api/v1/astro'


def sky(h=360, w=640, seed=3) -> np.ndarray:
    """A dark linear frame: a sky with an orange gradient, a red nebula, stars and noise."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    img = np.zeros((h, w, 3), np.float32) + np.array([0.03, 0.024, 0.018], np.float32)
    img += (x / w * 0.6 + y / h * 0.3)[..., None] * np.array([0.02, 0.012, 0.006], np.float32)
    img += np.exp(-(((x - w / 2) / (w * 0.12)) ** 2 + ((y - h / 2) / (h * 0.18)) ** 2))[..., None] * np.array([0.06, 0.02, 0.035], np.float32)
    for _ in range(150):
        cx, cy, a = rng.uniform(0, w), rng.uniform(0, h), rng.uniform(0.05, 0.9) ** 2
        img += (a * np.exp(-((x - cx) ** 2 + (y - cy) ** 2) / 3.0))[..., None]
    img += rng.normal(0, 0.004, img.shape).astype(np.float32)
    return np.clip(img, 0, 1)


def tiff_bytes(a: np.ndarray) -> bytes:
    import tifffile
    buf = io.BytesIO()
    tifffile.imwrite(buf, (a * 65535).astype(np.uint16), photometric='rgb')
    return buf.getvalue()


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


def send(api, data: bytes, name='M42 stack.tif', chunk=200_000) -> dict:
    token = ''
    for off in range(0, len(data), chunk):
        r = api.call('POST', f'{B}/upload?' + urllib.parse.urlencode({'upload': token, 'offset': off}), raw=data[off:off + chunk],
                     headers={'Content-Type': 'application/octet-stream'})
        token = r['upload']
        assert r['size'] == min(len(data), off + chunk)
    return api.post(B + '/import', {'upload': token, 'name': name})


def u(pid):
    return B + '/' + urllib.parse.quote(pid)


# ================================================================ the steps
def test_the_automatic_start_removes_the_gradient_and_greys_the_sky():
    from agent_hub.astro import process as P
    a = sky()
    out, fitted = P.run(a, P.auto_recipe(), (a.shape[1], a.shape[0]))
    L = out.mean(axis=2)
    corners = [L[:40, :40].mean(), L[:40, -40:].mean(), L[-40:, :40].mean(), L[-40:, -40:].mean()]
    assert max(corners) - min(corners) < 0.03                     # no gradient left
    s = out[:40, :40].reshape(-1, 3).mean(axis=0)
    assert max(s) - min(s) < 0.02                                 # a grey sky
    assert 0.08 < float(np.median(L)) < 0.4                       # visible, not burnt
    centre = out[160:200, 300:340].reshape(-1, 3).mean(axis=0)
    assert centre[0] > centre[1] + 0.03                           # the red nebula stays red
    assert set(fitted) >= {'background', 'calibrate', 'stretch'}


def test_a_one_to_one_region_is_the_same_as_the_whole_picture():
    from agent_hub.astro import process as P
    a = sky()
    r = P.auto_recipe()
    r['noise']['on'] = False                                      # measured where it is computed: compared apart
    for k in ('sharpen', 'curves', 'colour'):
        r[k]['on'] = True
    r['curves']['contrast'] = 0.3
    whole, fitted = P.run(a, r, (a.shape[1], a.shape[0]))
    part, _ = P.run(a, r, (a.shape[1], a.shape[0]), fitted=fitted, region=(200, 100, 400, 260))
    assert part.shape == (160, 200, 3)
    assert float(np.abs(part - whole[100:260, 200:400]).max()) < 1e-5


def test_settings_are_kept_in_their_range_and_unknown_ones_dropped():
    from agent_hub.astro import process as P
    r = P.clean({'stretch': {'on': 1, 'target': 9, 'mode': 'magic', 'evil': 3}, 'nope': {}, 'frame': {'rotate': 95, 'crop': [0.1, 0.1, 0.105, 0.9]},
                 'curves': {'points': {'all': [[1.5, -2], [0, 0], ['x', 1]]}}})
    assert r['stretch']['on'] is True and r['stretch']['target'] == 0.5 and r['stretch']['mode'] == 'auto' and 'evil' not in r['stretch']
    assert 'nope' not in r and r['frame']['rotate'] == 90 and r['frame']['crop'] == [0, 0, 1, 1]
    assert r['curves']['points']['all'] == [[0, 0], [1, 1]]


def test_curves_never_go_backwards_and_framing_turns_the_picture():
    from agent_hub.astro import process as P
    xs = np.linspace(0, 1, 200)
    y = P.monotone([[0, 0], [0.3, 0.5], [0.31, 0.52], [1, 1]], xs)
    assert (np.diff(y) >= -1e-9).all() and y[0] == 0 and y[-1] == 1
    a = np.zeros((10, 20, 3), np.float32)
    a[0, 0] = 1
    f = P.frame(a, {'rotate': 90, 'flip_h': False, 'flip_v': False, 'crop': [0, 0, 1, 1]})
    assert f.shape == (20, 10, 3) and f[0, -1, 0] == 1             # clockwise: the top left goes to the top right
    assert P.framed_size(20, 10, {'rotate': 90, 'crop': [0, 0, 0.5, 1]}) == (5, 20)


def test_formats_read_back():
    from agent_hub.astro import imageio
    a = sky(60, 90)
    for fmt, name in (('tif16', 'x.tif'), ('tif32', 'x.tif'), ('fits', 'x.fits'), ('png', 'x.png'), ('jpg', 'x.jpg')):
        back, info = imageio.read(imageio.write(a, fmt), name)
        assert back.shape == a.shape, fmt
        assert float(np.abs(back - a).max()) < {'tif16': 1e-4, 'tif32': 1e-6, 'fits': 1e-6, 'png': 3e-3, 'jpg': 0.15}[fmt], fmt
    png = imageio.write_png16(a)
    assert png[:8] == b'\x89PNG\r\n\x1a\n' and png[24] == 16          # 16 bits per channel


def test_a_colour_sensor_fits_frame_becomes_colour():
    from agent_hub.astro import imageio
    raw = np.zeros((8, 8), np.float32)
    raw[0::2, 0::2] = 0.8                                          # the red pixels of an RGGB sensor, rows from the top
    cards = ['SIMPLE  =                    T', 'BITPIX  =                  -32', 'NAXIS   =                    2', 'NAXIS1  =                    8',
             'NAXIS2  =                    8', "BAYERPAT= 'RGGB    '", "ROWORDER= 'TOP-DOWN'", "OBJECT  = 'M 42    '", 'END']
    head = ''.join(c.ljust(80) for c in cards).encode('ascii')
    head += b' ' * (-len(head) % 2880)
    body = raw.astype('>f4').tobytes()                             # stored from the top, as the card says
    out, info = imageio.read(head + body + b'\0' * (-len(body) % 2880), 'frame.fits')
    assert out.shape == (4, 4, 3) and info['object'] == 'M 42'
    assert out[..., 0].mean() > 0.7 and out[..., 2].mean() < 0.05  # made red by its pattern
    bottom_up = head.replace(b"ROWORDER= 'TOP-DOWN' ", b"ROWORDER= 'BOTTOM-UP'")
    flipped = np.ascontiguousarray(raw[::-1]).astype('>f4').tobytes()   # the same sky stored from the bottom, the pattern for that order
    out, _ = imageio.read(bottom_up.replace(b"BAYERPAT= 'RGGB    '", b"BAYERPAT= 'GBRG    '") + flipped + b'\0' * (-len(body) % 2880), 'frame.fits')
    assert out[..., 0].mean() > 0.7 and out[..., 2].mean() < 0.05


# ================================================================ the library through the engine
def test_import_edit_undo_preview_region_export(hub):
    _, api = hub
    data = tiff_bytes(sky())
    info = send(api, data)
    pid = info['id']
    assert pid == 'M42 stack' and info['width'] == 640 and info['height'] == 360 and not info['edited']
    lst = api.get(B)
    assert [p['id'] for p in lst['pictures']] == [pid] and lst['root'].endswith('Astrophoto')
    st = api.get(u(pid))
    assert st['recipe']['stretch']['on'] is True and st['recipe']['noise']['on'] is False      # starts visible, nothing else
    assert len(st['histogram']['l']) == 128 and 'tif16' in st['formats']
    r = api.post(u(pid) + '/auto', {})
    assert r['changed'] and r['rev'] == 2
    st = api.get(u(pid))
    assert st['recipe']['stretch']['on'] and st['can_undo'] and st['stats']['sky_rgb'][0] > 0.05
    pic = api.get(u(pid) + '/preview')
    assert pic[:2] == b'\xff\xd8'
    # one slider moved quickly is one step to undo
    for v in (1.1, 1.3, 1.6):
        api.call('PUT', u(pid), {'change': {'colour': {'saturation': v}}, 'group': 'colour.saturation'})
    st = api.get(u(pid))
    assert st['recipe']['colour']['saturation'] == 1.6
    api.post(u(pid) + '/undo', {})
    assert api.get(u(pid))['recipe']['colour']['saturation'] == 1.25
    api.post(u(pid) + '/redo', {})
    assert api.get(u(pid))['recipe']['colour']['saturation'] == 1.6
    region = api.get(u(pid) + '/region?box=0.25,0.25,0.5,0.5')
    from PIL import Image
    assert Image.open(io.BytesIO(region)).size == (160, 90)
    tif = api.get(u(pid) + '/export?format=tif16')
    from agent_hub.astro import imageio
    out, meta = imageio.read(tif, 'x.tif')
    assert out.shape == (360, 640, 3) and meta['bits'] == 16 and float(np.median(out)) > 0.05
    assert api.get(u(pid) + '/before')[:2] == b'\xff\xd8' and api.get(u(pid) + '/thumb')[:2] == b'\xff\xd8'
    # the picture itself is never changed
    from pathlib import Path
    folder = Path(lst['root']) / pid
    assert (folder / 'M42 stack.tif').read_bytes() == data
    assert json.loads((folder / 'astro.json').read_text())['recipe']['colour']['saturation'] == 1.6


def test_rename_duplicate_note_and_trash(hub):
    _, api = hub
    pid = send(api, tiff_bytes(sky(120, 200)), 'Andromeda.tiff')['id']
    api.call('PATCH', u(pid), {'note': '50 mm refractor, 2 h, dark site'})
    new = api.call('PATCH', u(pid), {'title': 'M31'})
    assert new['id'] == 'M31' and new['note'] == '50 mm refractor, 2 h, dark site'
    api.post(u('M31') + '/auto', {})
    copy = api.post(u('M31') + '/duplicate', {})
    assert copy['id'] == 'M31 copy' and copy['edited']
    api.call('DELETE', u('M31'))
    assert [p['id'] for p in api.get(B)['pictures']] == ['M31 copy']
    api.get(u('M31'), expect=404)


def test_wrong_files_are_refused_plainly(hub):
    _, api = hub
    r = api.call('POST', f'{B}/upload?offset=0', raw=b'not a picture', headers={'Content-Type': 'application/octet-stream'})
    err = api.call('POST', B + '/import', {'upload': r['upload'], 'name': 'notes.txt'}, expect=400)
    assert b'TIFF, FITS, PNG or JPEG' in err if isinstance(err, bytes) else 'TIFF' in err['error']
    r = api.call('POST', f'{B}/upload?offset=0', raw=b'II*\x00garbage', headers={'Content-Type': 'application/octet-stream'})
    api.call('POST', B + '/import', {'upload': r['upload'], 'name': 'broken.tif'}, expect=400)
    api.call('POST', f'{B}/upload?offset=5&upload={r["upload"]}', raw=b'x', headers={'Content-Type': 'application/octet-stream'}, expect=400)


def test_mona_looks_edits_and_the_user_can_undo(hub, tmp_path):
    handle, api = hub
    chat = api.post('/api/v1/chats', {'project': '', 'backend': 'fake'})
    folder = handle.engine.call(lambda: handle.engine.run_for(chat['id']).workspace(None))   # where the chat's agent works
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / 'Orion.tif'
    f.write_bytes(tiff_bytes(sky()))

    def tool(name, args=None, error=False):
        r = api.post('/api/v1/desk/tool', {'chat': chat['id'], 'tool': name, 'args': args or {}})
        assert ('error' in r) == error, r
        return r['error'] if error else r['content']

    got = tool('astro_import', {'file': str(f)})
    assert any(c['type'] == 'image' for c in got)
    desk = api.get(f"/api/v1/chats/{chat['id']}")['desk']
    assert [t['kind'] for t in desk['tabs']] == ['astro'] and desk['tabs'][0]['ref'] == 'Orion'
    out = tool('astro_edit', {'start': 'auto', 'change': {'colour': {'saturation': 1.8}, 'stars': {'on': True, 'amount': 0.4}}})
    said = json.loads(out[1]['text'])
    assert 'stars' in said['steps_on'] and said['steps_on']['colour']['saturation'] == 1.8 and out[-1]['type'] == 'image'
    assert 'unknown settings' in tool('astro_edit', {'change': {'stretch': {'boost': 3}}}, error=True)
    assert 'unknown steps' in tool('astro_edit', {'change': {'magic': {}}}, error=True)
    look = tool('astro_look', {'region': [0.4, 0.4, 0.6, 0.6]})
    assert look[-1]['type'] == 'image'
    assert [p['id'] for p in json.loads(tool('astro_list')[0]['text'])] == ['Orion']
    api.post(u('Orion') + '/undo', {})                            # the user takes Mona's change back
    assert api.get(u('Orion'))['recipe']['stars']['on'] is False
    assert 'cannot be read' in tool('astro_import', {'file': '/etc/hostname'}, error=True)


def test_mona_is_told_about_the_pictures(hub):
    handle, api = hub
    chat = api.post('/api/v1/chats', {'project': '', 'backend': 'fake'})
    text = handle.engine.desk.instructions(api.get(f"/api/v1/chats/{chat['id']}"))
    assert 'astro_edit' in text and 'undo' in text
    from agent_hub import desk_tools
    names = [t['name'] for t in desk_tools.TOOLS]
    assert {'astro_list', 'astro_look', 'astro_edit', 'astro_import'} <= set(names)
