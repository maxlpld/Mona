"""0.31.3: Astrophoto — the stars taken out (by Mona, or by a star-removal program on this computer), the nebula edited
alone, the stars put back; the same in the preview, a 1:1 view and the export; Mona does it too."""
from __future__ import annotations

import json
import sys
import urllib.parse
from pathlib import Path

import numpy as np

from test_astro_029 import B, hub, send, sky, tiff_bytes, u      # noqa: F401  (hub is a fixture)


def stretched(**on):
    from agent_hub.astro import process as P
    r = P.default_recipe()
    r['stretch']['on'] = True
    for step, values in on.items():
        r[step].update(values)
    return r


# ================================================================ the steps
def test_the_stars_are_taken_out_and_the_nebula_kept():
    from agent_hub.astro import process as P
    a = sky(360, 640)
    base, _ = P.run(a, stretched(), (640, 360))
    out, fitted = P.run(a, stretched(starless={'on': True}), (640, 360))
    assert fitted['starless'] == {'method': 'builtin'}
    L0, L1 = P.lum(base), P.lum(out)
    assert np.percentile(L1, 99.9) < np.percentile(L0, 99.9) - 0.15          # the bright points are gone
    assert abs(float(np.median(L1)) - float(np.median(L0))) < 0.01          # the sky stays as it was
    centre0, centre1 = base[150:210, 280:360].mean(axis=(0, 1)), out[150:210, 280:360].mean(axis=(0, 1))
    assert centre1[0] > centre1[1] + 0.02 and abs(float(centre1[0] - centre0[0])) < 0.06     # the red nebula stays
    assert (out <= base + 1e-5).all()                                        # never brighter than it was


def test_a_long_filament_is_not_taken_for_a_star():
    from agent_hub.astro import process as P
    a = np.full((200, 300, 3), 0.1, np.float32)
    a[98:102, 20:280] = 0.6                                                  # a thin bright line across
    a[50, 150] = 0.9                                                         # and one star
    a[49:52, 149:152] = np.maximum(a[49:52, 149:152], 0.5)
    r = P.default_recipe()
    r['starless'].update(on=True, size=2)
    out, _ = P.run(a, r, (300, 200))
    assert float(out[100, 40:260, 0].mean()) > 0.5                           # the filament is kept
    assert float(out[50, 150, 0]) < 0.25                                     # the star is gone


def test_putting_the_stars_back_gives_the_picture_again():
    from agent_hub.astro import process as P
    a = sky(360, 640)
    base, _ = P.run(a, stretched(), (640, 360))
    back, _ = P.run(a, stretched(starless={'on': True}, recombine={'on': True}), (640, 360))
    assert float(np.abs(back - base).max()) < 1e-4
    # the nebula edited alone: noise reduction does not touch the stars put back
    edited, _ = P.run(a, stretched(starless={'on': True}, noise={'on': True, 'strength': 1.0}, recombine={'on': True}), (640, 360))
    star = np.unravel_index(np.argmax(P.lum(base)), base.shape[:2])
    assert abs(float(P.lum(edited)[star]) - float(P.lum(base)[star])) < 0.03
    # stars alone, smaller, dimmer
    alone, _ = P.run(a, stretched(starless={'on': True}, recombine={'on': True, 'show': 'stars'}), (640, 360))
    assert float(np.median(alone)) < 0.02 and float(alone.max()) > 0.4
    dim, _ = P.run(a, stretched(starless={'on': True}, recombine={'on': True, 'brightness': 0.3, 'reduce': 1.0}), (640, 360))
    assert float(P.lum(dim)[star]) < float(P.lum(base)[star])


def test_put_back_without_taking_out_changes_nothing():
    from agent_hub.astro import process as P
    a = sky(120, 200)
    base, _ = P.run(a, stretched(), (200, 120))
    same, _ = P.run(a, stretched(recombine={'on': True, 'brightness': 2.0}), (200, 120))
    assert float(np.abs(same - base).max()) < 1e-6


def test_a_one_to_one_region_has_the_same_stars_taken_out():
    from agent_hub.astro import process as P
    a = sky(360, 640)
    r = stretched(starless={'on': True}, recombine={'on': True, 'brightness': 0.7})
    whole, fitted = P.run(a, r, (640, 360))
    part, _ = P.run(a, r, (640, 360), fitted=fitted, region=(200, 100, 400, 260))
    assert part.shape == (160, 200, 3)
    assert float(np.abs(part - whole[100:260, 200:400]).mean()) < 2e-3


def test_new_settings_are_kept_in_range():
    from agent_hub.astro import process as P
    r = P.clean({'starless': {'on': 1, 'method': 'magic', 'size': 99, 'sensitivity': -3}, 'recombine': {'blend': 'multiply', 'show': 'stars', 'brightness': 7}})
    assert r['starless'] == {'on': True, 'method': 'auto', 'size': 10, 'sensitivity': 0.0}
    assert r['recombine']['blend'] == 'screen' and r['recombine']['show'] == 'stars' and r['recombine']['brightness'] == 2.0
    assert P.ORDER.index('stretch') < P.ORDER.index('starless') < P.ORDER.index('noise') and P.ORDER[-1] == 'recombine'


# ================================================================ a star-removal program on this computer
FAKE = '''#!{python}
"""Takes the stars out: every pixel becomes the darkest of its 7 x 7 neighbours. Writes what it was called with."""
import sys
from pathlib import Path
import numpy as np, tifffile
args = sys.argv[1:]
Path(__file__).with_name('calls.txt').open('a').write(' '.join(a if not a.endswith('.tif') else Path(a).name for a in args) + chr(10))
if {two} and '-i' in args:
    sys.exit('give the two files')
src, dst = (args[args.index('-i') + 1], args[args.index('-o') + 1]) if '-i' in args else (args[0], args[1])
a = tifffile.imread(src).astype(np.float32)
p = np.pad(a, ((3, 3), (3, 3), (0, 0)), mode='edge')
out = np.min([p[y:y + a.shape[0], x:x + a.shape[1]] for y in range(7) for x in range(7)], axis=0)
tifffile.imwrite(dst, out.astype(np.uint16), photometric='rgb')
'''


def fake_program(folder: Path, two_files_only=False) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / 'starnet++'
    p.write_text(FAKE.replace('{python}', sys.executable).replace('{two}', 'True' if two_files_only else 'False'))
    p.chmod(0o755)
    return p


def test_the_program_is_found_used_kept_and_chosen(hub, tmp_path):
    _, api = hub
    pid = send(api, tiff_bytes(sky(900, 1700)), chunk=4_000_000)['id']            # larger than the preview (1600)
    root = Path(api.get(B)['root'])
    assert api.get(B + '/settings/stars')['found'] is False
    api.call('PUT', u(pid), {'change': {'starless': {'on': True}, 'recombine': {'on': True}}})
    st = api.get(u(pid))
    assert st['stars']['used'] == 'builtin' and not st['stars']['program']        # nothing installed: Mona does it
    prog = fake_program(root / '.tools' / 'Star tool')
    assert api.get(B + '/settings/stars') == {'found': True, 'path': str(prog), 'command': False, 'chosen': ''}
    api.call('PUT', u(pid), {'change': {'starless': {'method': 'program'}}})
    st = api.get(u(pid))
    assert st['stars']['used'] == 'program' and st['stars']['program'] and not st['stars']['note']
    calls = (prog.parent / 'calls.txt').read_text().split('\n')
    assert calls[0] == '-i input.tif -o output.tif'
    # moving a later slider does not run it again; a 1:1 view runs it once at full size, the export uses that
    count = lambda: len((prog.parent / 'calls.txt').read_text().strip().split('\n'))     # noqa: E731
    api.call('PUT', u(pid), {'change': {'noise': {'on': True, 'strength': 0.7}}})
    assert count() == 1
    api.get(u(pid) + '/region?box=0.2,0.2,0.4,0.4')
    assert count() == 2
    from agent_hub.astro import imageio
    out, _ = imageio.read(api.get(u(pid) + '/export?format=tif16'), 'x.tif')
    assert out.shape == (900, 1700, 3) and count() == 2
    assert len(list(tmp_path.rglob('starless-full-*.npy'))) == 1                # kept in the cache, at full size
    # a program that only takes the two files
    other = fake_program(tmp_path / 'elsewhere', two_files_only=True)
    got = api.call('PUT', B + '/settings/stars', {'program': str(other.parent)})
    assert got['found'] and got['path'] == str(other) and got['chosen'] == str(other.parent)
    api.call('PUT', u(pid), {'change': {'starless': {'size': 4}}})
    assert api.get(u(pid))['stars']['used'] == 'program'
    assert (other.parent / 'calls.txt').read_text().split('\n')[:2] == ['-i input.tif -o output.tif', 'input.tif output.tif']
    # a whole command
    cmd = f'{other} {{input}} {{output}}'
    assert api.call('PUT', B + '/settings/stars', {'program': cmd})['command'] is True
    # a place with nothing to run is refused; empty: looked for by itself again
    assert 'nothing that can be run' in api.call('PUT', B + '/settings/stars', {'program': str(tmp_path / 'nothing')}, expect=400)['error']
    assert api.call('PUT', B + '/settings/stars', {'program': ''})['path'] == str(prog)


def test_a_failing_program_falls_back_to_mona(hub):
    _, api = hub
    pid = send(api, tiff_bytes(sky(120, 200)))['id']
    root = Path(api.get(B)['root'])
    bad = root / '.tools' / 'broken' / 'starnet++'
    bad.parent.mkdir(parents=True)
    bad.write_text('#!/bin/sh\necho "this CPU is not supported" >&2\nexit 1\n')
    bad.chmod(0o755)
    api.call('PUT', u(pid), {'change': {'starless': {'on': True, 'method': 'program'}}})
    st = api.get(u(pid))
    assert st['stars']['used'] == 'builtin' and 'not supported' in st['stars']['note'] and 'Mona removed them herself' in st['stars']['note']


# ================================================================ Mona
def test_mona_takes_the_stars_out_edits_and_puts_them_back(hub):
    handle, api = hub
    chat = api.post('/api/v1/chats', {'project': '', 'backend': 'fake'})
    folder = handle.engine.call(lambda: handle.engine.run_for(chat['id']).workspace(None))
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'Rosette.tif').write_bytes(tiff_bytes(sky()))

    def tool(name, args=None, error=False):
        r = api.post('/api/v1/desk/tool', {'chat': chat['id'], 'tool': name, 'args': args or {}})
        assert ('error' in r) == error, r
        return r['error'] if error else r['content']

    tool('astro_import', {'file': str(folder / 'Rosette.tif')})
    out = tool('astro_edit', {'change': {'starless': {'on': True}, 'noise': {'on': True, 'strength': 0.8}}})
    said = json.loads(out[1]['text'])
    assert 'starless' in said['steps_on'] and said['star_removal']['used_now'] == 'builtin' and 'recombine' in said['steps_off']
    out = tool('astro_edit', {'change': {'recombine': {'on': True, 'reduce': 0.4}}})
    said = json.loads(out[1]['text'])
    assert said['steps_on']['recombine']['reduce'] == 0.4 and out[-1]['type'] == 'image'
    assert 'unknown settings' in tool('astro_edit', {'change': {'starless': {'magic': 1}}}, error=True)
    from agent_hub import desk_tools
    edit = next(t for t in desk_tools.TOOLS if t['name'] == 'astro_edit')
    assert 'starless' in edit['description'] and 'recombine' in edit['description']
    assert 'star removal' in handle.engine.desk.instructions(api.get(f"/api/v1/chats/{chat['id']}"))
    assert urllib.parse.quote('Rosette') in u('Rosette')
