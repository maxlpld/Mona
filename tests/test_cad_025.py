"""0.25: the CAD page — parts kept as recipes of features (model.json) on the engine, rebuilt on every device by the
page's geometry kernel, and built or changed by Mona (a chat bound to the project, a guide in the CAD folder)."""
from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from engine_helpers import Api, install_fake

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src' / 'agent_hub'
WEB = SRC / 'web' / 'src'
CAD_JS = WEB / 'js' / 'cad'
B = '/api/v1/cad'


@pytest.fixture
def hub(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('USERPROFILE', str(tmp_path / 'home'))
    (tmp_path / 'home').mkdir()
    from agent_hub.engine.runner import start
    handle = start(tmp_path / 'data', detect=False, ticker=False)
    install_fake(handle.engine)
    api = Api(handle.url, handle.token())
    yield handle, api
    handle.stop()


def raw(api, path, data, ctype='application/octet-stream', expect=200):
    return api.call('POST', path, raw=data, headers={'Content-Type': ctype}, expect=expect)


MODEL = {
    'format': 'mona-cad', 'version': 1, 'title': 'Tip holder', 'units': 'mm',
    'variables': [{'name': 'w', 'value': 40}, {'name': 'wall', 'value': '3'}],
    'features': [
        {'id': 's1', 'type': 'sketch', 'plane': 'XY', 'entities': [
            {'id': 'r1', 'type': 'rect', 'corner': [0, 0], 'size': ['w', 25], 'radius': 2},
            {'id': 'p1', 'type': 'point', 'at': [5, 12.5]}, {'id': 'p2', 'type': 'point', 'at': ['w - 5', 12.5]}],
         'constraints': []},
        {'id': 'f1', 'type': 'extrude', 'sketch': 's1', 'distance': 'wall * 2', 'operation': 'new'},
        {'id': 'h1', 'type': 'hole', 'sketch': 's1', 'size': 'M3', 'through': True},
        {'id': 'f2', 'type': 'fillet', 'radius': 0.5, 'edges': {'side': '+Z'}},
    ],
    'rollback': None,
}


# ---------------------------------------------------------------- the engine
def test_parts_are_created_listed_saved_and_kept_apart(hub):
    _, api = hub
    r = api.post(B, {'title': 'Tip holder', 'model': MODEL})
    project = r['project']
    assert project == 'Tip holder'
    folder = Path(r['path'])
    assert (folder / 'model.json').is_file() and (folder / 'sketches').is_dir() and (folder / 'build').is_dir()
    assert (folder.parent / 'README.md').is_file()                       # the guide for Mona
    listed = api.get(B)
    assert [p['project'] for p in listed['projects']] == ['Tip holder'] and listed['projects'][0]['features'] == 4
    got = api.get(f'{B}/model?project=Tip%20holder')
    assert got['model']['features'][2]['size'] == 'M3' and got['mtime']
    # a second part with the same name gets its own folder
    assert api.post(B, {'title': 'Tip holder'})['project'] == 'Tip holder (2)'
    # saving: with the time it was read, else the other version comes back
    model = got['model']
    model['variables'][0]['value'] = 50
    saved = api.call('PUT', f'{B}/model', {'project': project, 'model': model, 'base_mtime': got['mtime']})
    assert 'mtime' in saved and 'conflict' not in saved
    stale = dict(model, title='Other')
    r = api.call('PUT', f'{B}/model', {'project': project, 'model': stale, 'base_mtime': got['mtime'] - 10})
    assert r['conflict'] and r['model']['title'] == 'Tip holder'
    assert api.get(f'{B}/stat?project={project.replace(" ", "%20")}')['mtime'] == pytest.approx(saved['mtime'])
    # an invalid model is refused, the file stays as it was
    api.call('PUT', f'{B}/model', {'project': project, 'model': {'features': [{'type': 'extrude'}]}}, expect=400)
    api.call('PUT', f'{B}/model', {'project': project, 'model': {'features': [{'id': 'a', 'type': 'box'}, {'id': 'a', 'type': 'box'}]}}, expect=400)
    assert json.loads((folder / 'model.json').read_text())['variables'][0]['value'] == 50


def test_files_of_a_part_stay_inside_it(hub):
    _, api = hub
    project = api.post(B, {'title': 'Bracket'})['project']
    png = b'\x89PNG\r\n\x1a\n' + b'0' * 32
    assert raw(api, f'{B}/file?project={project}&file=sketches/photo.png', png)['file'] == 'sketches/photo.png'
    assert raw(api, f'{B}/file?project={project}&file=preview.png', png)['file'] == 'preview.png'
    raw(api, f'{B}/file?project={project}&file=build/status.json', b'{"features": [{"id": "f1", "ok": false}]}', 'application/json')
    assert api.get(f'{B}/file?project={project}&file=sketches/photo.png') == png
    assert api.get(B)['projects'][0]['preview'] is True and api.get(B)['projects'][0]['errors'] == 1
    # never outside the project, never over its model
    for bad in ('../x.png', 'model.json', '/etc/passwd', 'sketches/../../x', 'other/x.png'):
        raw(api, f'{B}/file?project={project}&file={bad}', png, expect=400)
    api.call('GET', f'{B}/file?project={project}&file=../../hub/settings.json', expect=400)
    api.call('GET', f'{B}/model?project=../{project}', expect=404)


def test_import_step_stl_model_and_zip(hub):
    _, api = hub
    step = b'ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n'
    p = raw(api, f'{B}/import?name=Clamp.step', step)['project']
    m = api.get(f'{B}/model?project={p}')['model']
    assert m['features'] == [{'id': 'i1', 'type': 'import', 'name': 'Clamp', 'file': 'imports/Clamp.step', 'operation': 'new', 'body': 'Clamp'}]
    assert api.get(f'{B}/file?project={p}&file=imports/Clamp.step') == step
    p2 = raw(api, f'{B}/import?name=holder.json', json.dumps(MODEL).encode(), 'application/json')['project']
    assert api.get(f'{B}/model?project={p2.replace(" ", "%20")}')['model']['title'] == 'Tip holder'
    # the .zip of a project comes back as the same project
    z = api.get(f'{B}/zip?project={p}')
    names = zipfile.ZipFile(io.BytesIO(z)).namelist()
    assert 'Clamp/model.json' in names and 'Clamp/imports/Clamp.step' in names
    p3 = raw(api, f'{B}/import?name=Clamp.zip', z, 'application/zip')['project']
    assert p3 == 'Clamp (2)' and api.get(f'{B}/file?project={p3.replace(" ", "%20").replace("(", "%28").replace(")", "%29")}&file=imports/Clamp.step') == step
    raw(api, f'{B}/import?name=notes.txt', b'hello', expect=400)


def test_rename_copy_delete(hub):
    _, api = hub
    p = api.post(B, {'title': 'Plate', 'model': MODEL})['project']
    raw(api, f'{B}/file?project={p}&file=sketches/s.png', b'png')
    r = api.post(f'{B}/rename', {'project': p, 'title': 'Base plate'})
    assert r['project'] == 'Base plate'
    assert api.get(f'{B}/model?project=Base%20plate')['model']['title'] == 'Base plate'
    c = api.post(f'{B}/copy', {'project': 'Base plate'})['project']
    assert c == 'Base plate copy' and api.get(f'{B}/file?project=Base%20plate%20copy&file=sketches/s.png') == b'png'
    api.call('DELETE', f'{B}/project?project=Base%20plate%20copy')
    assert [x['project'] for x in api.get(B)['projects']] == ['Base plate']
    root = Path(api.get(B)['root'])
    assert any(x.name.endswith('Base plate copy') for x in (root / '.trash').iterdir())


def test_mona_works_on_the_part(hub):
    handle, api = hub
    p = api.post(B, {'title': 'Clip', 'model': MODEL})['project']
    chat = api.post('/api/v1/docs/chat', {'kind': 'cad', 'path': p})
    assert chat['created'] and api.post('/api/v1/docs/chat', {'kind': 'cad', 'path': p})['id'] == chat['id']
    c = handle.engine.store.get_chat(chat['id'])
    assert c['doc_project']['kind'] == 'cad' and c['doc_project']['path'].endswith('/CAD/Clip')
    text = handle.engine.documents.instructions(c)
    assert 'model.json' in text and 'README.md' in text and 'build/status.json' in text and 'sketches/' in text
    api.call('POST', '/api/v1/docs/chat', {'kind': 'cad', 'path': 'nothing here'}, expect=400)
    api.call('PUT', '/api/v1/docs/open/cad', {'path': c['doc_project']['path']})


# ---------------------------------------------------------------- the guide is the format
def test_the_guide_describes_every_feature_the_kernel_builds():
    from agent_hub.documents import cad
    model_js = (CAD_JS / 'model.js').read_text(encoding='utf8')
    kernel_js = (CAD_JS / 'kernel.js').read_text(encoding='utf8')
    types = re.findall(r"^  (\w+): \['", model_js.split('export const FEATURES = {')[1].split('};')[0], re.M)
    built = set(re.findall(r'^  (?:async )?(\w+)\(state, f, vars', kernel_js, re.M))
    assert set(types) == built, (set(types) ^ built)
    for t in types:
        assert f'`{t}`' in cad.GUIDE or f'"type": "{t}"' in cad.GUIDE, t
    for entity in ('point', 'line', 'circle', 'arc', 'rect', 'polygon', 'slot', 'regular', 'spline'):
        assert f'`{entity} ' in cad.GUIDE or f'`{entity}`' in cad.GUIDE, entity
        assert f"case '{entity}'" in model_js, entity
    for key in ('direction', 'facing', 'side', 'at', 'type', 'radius', 'length', 'within', 'near', 'any', 'not'):
        assert f'"{key}"' in cad.GUIDE and f's.{key}' in kernel_js, key
    # the guide is rewritten when Mona's version of it changes
    assert f'<!-- mona-cad guide {cad.GUIDE_VERSION} -->'


def test_the_page_is_in_the_sidebar_and_loads_nothing_from_elsewhere():
    app = (WEB / 'js' / 'app.js').read_text(encoding='utf8')
    assert "item('cad', 'Workshop', '')" in app and "views.cad = new CadView" in app
    for f in [WEB / 'js' / 'cad.js', *CAD_JS.glob('*.js')]:
        text = f.read_text(encoding='utf8')
        assert 'http://' not in text.replace('http://www.w3.org/2000/svg', '') and 'https://' not in text, f
        assert not re.search(r"from '(?!\.)", text), f            # only the page's own modules and the vendored ones
    vendor = (WEB / 'vendor' / 'SHA256SUMS').read_text()
    for f in ('replicad/replicad.js', 'occt/replicad_single.wasm', 'three/three.module.js'):
        assert f in vendor
    sw = (WEB / 'sw.js').read_text(encoding='utf8')
    assert "url.pathname.startsWith('/vendor/')" in sw       # the 23 MB kernel is kept once downloaded


# ---------------------------------------------------------------- the page's own logic (expressions, sketches)
NODE = shutil.which('node')


def node(script: str) -> str:
    out = subprocess.run([NODE, '--input-type=module', '-e', script], capture_output=True, text=True, timeout=60,
                         cwd=str(CAD_JS))
    assert out.returncode == 0, out.stderr
    return out.stdout


@pytest.mark.skipif(not NODE, reason='needs node to run the page modules')
def test_expressions_and_variables():
    got = json.loads(node(f"""
import {{ value, variables }} from '{(CAD_JS / 'expr.js').as_uri()}';
const out = [value('wall * 2 + 1', {{wall: 3}}), value('3 mm + 1 in'), Math.round(value('sin(30)') * 1e9) / 1e9,
  value('-2^2'), value('len / 2', {{len: 40}}), value('max(2, 5) + abs(-1)'), value(12)];
let err = ''; try {{ value('2 +', {{}}); }} catch (e) {{ err = e.message; }}
let unk = ''; try {{ value('foo * 2', {{}}); }} catch (e) {{ unk = e.message; }}
let code = ''; try {{ value('alert(1)', {{}}); }} catch (e) {{ code = e.message; }}
const v = variables([{{name: 'a', value: 'b + 1'}}, {{name: 'b', value: 2}}, {{name: 'c', value: 'c * 2'}}]);
console.log(JSON.stringify({{out, err, unk, code, v}}));
"""))
    assert got['out'] == [7, 28.4, 0.5, -4, 20, 6, 12]
    assert got['err'] and 'foo' in got['unk'] and 'alert' in got['code']
    assert got['v']['values'] == {'b': 2, 'a': 3} and 'c' in got['v']['errors']


@pytest.mark.skipif(not NODE, reason='needs node to run the page modules')
def test_sketch_regions_and_holes():
    got = json.loads(node(f"""
import {{ evalEntities, profiles, holePoints }} from '{(CAD_JS / 'model.js').as_uri()}';
const ents = evalEntities({{entities: [
  {{id: 'r1', type: 'rect', corner: [0, 0], size: [40, 25], radius: 3}},
  {{id: 'c1', type: 'circle', center: [10, 10], radius: 'd / 2'}},
  {{id: 'l1', type: 'line', from: [50, 0], to: [60, 0]}}, {{id: 'l2', type: 'line', from: [60, 10], to: [60, 0]}},
  {{id: 'a1', type: 'arc', center: [55, 10], radius: 5, start: 0, end: 180}}, {{id: 'l3', type: 'line', from: [50, 10], to: [50, 0]}},
  {{id: 's1', type: 'slot', from: [20, 15], to: [30, 15], width: 4}},
  {{id: 'k1', type: 'line', from: [0, -5], to: [0, 50], construction: true}},
  {{id: 'p1', type: 'point', at: [5, 5]}}]}}, {{d: 3.4}});
const ps = profiles(ents);
console.log(JSON.stringify({{ps: ps.map((p) => [p.outer.length, p.holes.length, Math.round(p.area * 100) / 100]), holes: holePoints(ents)}}));
"""))
    # the rounded rectangle with its two holes (circle and slot), then the shape closed by two lines, a line and an arc
    assert got['ps'] == [[8, 2, 930.58], [4, 0, 139.07]]
    assert got['holes'] == [[5, 5]]


@pytest.mark.skipif(not NODE, reason='needs node to run the page modules')
def test_the_sketch_solver_keeps_constraints_and_formulas():
    got = json.loads(node(f"""
import {{ solve, writeBack, formulaLocks }} from '{(CAD_JS / 'solver.js').as_uri()}';
import {{ evalEntities }} from '{(CAD_JS / 'model.js').as_uri()}';
const sketch = {{ entities: [
  {{id: 'l1', type: 'line', from: [0.3, -0.2], to: [38, 1]}}, {{id: 'l2', type: 'line', from: [38.5, 0.5], to: [41, 24]}},
  {{id: 'l3', type: 'line', from: [40, 26], to: [1, 25]}}, {{id: 'l4', type: 'line', from: [0, 24], to: [0.5, 0]}},
  {{id: 'c1', type: 'circle', center: [9, 11], radius: 'd / 2'}}],
  constraints: [
  {{type: 'coincident', a: 'l1.to', b: 'l2.from'}}, {{type: 'coincident', a: 'l2.to', b: 'l3.from'}},
  {{type: 'coincident', a: 'l3.to', b: 'l4.from'}}, {{type: 'coincident', a: 'l4.to', b: 'l1.from'}},
  {{type: 'coincident', a: 'l1.from', b: 'origin'}}, {{type: 'horizontal', a: 'l1'}}, {{type: 'horizontal', a: 'l3'}},
  {{type: 'vertical', a: 'l2'}}, {{type: 'vertical', a: 'l4'}}, {{type: 'length', a: 'l1', value: 'len'}},
  {{type: 'length', a: 'l2', value: 25}}, {{type: 'distance', a: 'origin', b: 'c1.center', axis: 'x', value: 10}},
  {{type: 'distance', a: 'c1.center', b: 'l1', value: 10}}]}};
const vars = {{len: 40, d: 3.4}};
const r = solve(evalEntities(sketch, vars), sketch.constraints, vars, {{locks: formulaLocks(sketch)}});
const r2 = solve(r.entities, sketch.constraints, {{len: 50, d: 3.4}}, {{locks: formulaLocks(sketch), drag: {{ref: 'l2.to', to: [70, 40]}}}});
const back = writeBack(sketch.entities, r.entities);
const round = (v) => Math.round(v * 1e6) / 1e6;
console.log(JSON.stringify({{ok: r.ok, free: r.free, corner: r.entities[1].to.map(round), circle: r.entities[4].center.map(round),
  radius: r.entities[4].radius, ok2: r2.ok, corner2: r2.entities[1].to.map(round), back: back[4]}}));
"""))
    assert got['ok'] and got['free'] == 0
    assert got['corner'] == [40, 25] and got['circle'] == [10, 10] and got['radius'] == 1.7
    assert got['ok2'] and got['corner2'] == [50, 25]          # a dimension changed through its variable; the drag cannot win
    assert got['back']['radius'] == 'd / 2'                    # formulas stay formulas


# ---------------------------------------------------------------- in the browser
import os  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402


def _default_browsers() -> str:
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
        browser = pw.chromium.launch(args=['--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'])
    except Exception as exc:                                  # no Chromium downloaded on this machine
        pw.stop()
        pytest.skip(f'Chromium for Playwright is not available: {str(exc).splitlines()[0]}')
    return pw, browser


def _page(handle, api, browser, width=1300, height=900, errors=None):
    api.call('PUT', '/api/v1/settings', {'first_run_done': True, 'mode': 'local'})
    ctx = browser.new_context(viewport={'width': width, 'height': height})
    ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
    page = ctx.new_page()
    if errors is not None:
        page.on('pageerror', lambda e: errors.append(str(e)))
    return page


def test_the_start_screen_lists_the_parts(hub):
    handle, api = hub
    api.post(B, {'title': 'Tip holder', 'model': MODEL})
    pw, browser = _browser()
    errors = []
    try:
        page = _page(handle, api, browser, errors=errors)
        page.goto(handle.url + '/#/cad')
        page.wait_for_selector('.poster-choices')
        assert page.inner_text('.nav-item.active') == 'Workshop'           # 0.26: models, printers, print files
        assert page.locator('.workshop-tabs a').all_inner_texts() == ['Models', 'Printers', 'Print files']
        assert page.locator('.poster-choice strong').all_inner_texts() == ['Model with Mona', 'New part', 'From a sketch or photo', 'Describe it to Mona', 'Import']
        page.wait_for_selector('.proj-card')
        assert page.inner_text('.proj-card .proj-title') == 'Tip holder' and '4 features' in page.inner_text('.proj-card .proj-meta')
        # on a phone too
        phone = _page(handle, api, browser, 390, 844, errors)
        phone.goto(handle.url + '/#/cad')
        phone.wait_for_selector('.proj-card')
        assert phone.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
    finally:
        browser.close()
        pw.stop()
    assert not errors, errors


# The geometry kernel (OpenCascade in a worker) and the 3D view: every feature type, built in the browser.
KERNEL_CASES = {
    'plate': (MODEL, 5800, 5880, 1),
    'box-cut-chamfer': ({'features': [
        {'id': 'b', 'type': 'box', 'size': [20, 20, 10], 'centered': 'xy'},
        {'id': 'c', 'type': 'cylinder', 'radius': 3, 'height': 30, 'position': [0, 0, -10], 'operation': 'cut'},
        {'id': 'k', 'type': 'chamfer', 'distance': 1, 'edges': {'side': '+Z', 'type': 'line'}}]}, 3600, 3720, 1),
    'revolve': ({'features': [
        {'id': 's', 'type': 'sketch', 'plane': 'XZ', 'entities': [{'id': 'r', 'type': 'rect', 'corner': [5, 0], 'size': [5, 10]}]},
        {'id': 'v', 'type': 'revolve', 'sketch': 's', 'axis': 'y'}]}, 2350, 2365, 1),         # π (10² − 5²) 10 = 2356
    'patterns-mirror': ({'features': [
        {'id': 'b', 'type': 'box', 'size': [60, 60, 5], 'centered': 'xy'},
        {'id': 'c', 'type': 'cylinder', 'radius': 2, 'height': 20, 'position': [20, 0, -5], 'operation': 'cut'},
        {'id': 'p', 'type': 'circular_pattern', 'features': ['c'], 'axis': 'Z', 'count': 4},
        {'id': 'd', 'type': 'cylinder', 'radius': 1, 'height': 20, 'position': [-25, -25, -5], 'operation': 'cut'},
        {'id': 'l', 'type': 'linear_pattern', 'features': ['d'], 'direction': 'X', 'count': 3, 'spacing': 5},
        {'id': 'm', 'type': 'mirror', 'features': ['d', 'l'], 'plane': 'XZ'}]}, 17630, 17680, 1),   # 18000 − 4·π·4·5 − 6·π·5 = 17654
    'shell-on-face-sketch': ({'features': [
        {'id': 'b', 'type': 'box', 'size': [30, 30, 20], 'centered': 'xy'},
        {'id': 'sh', 'type': 'shell', 'thickness': 2, 'faces': {'side': '+Z'}},
        {'id': 's', 'type': 'sketch', 'plane': {'face': {'near': [0, -15, 10]}}, 'entities': [{'id': 'c', 'type': 'circle', 'center': [0, 0], 'radius': 4}]},
        {'id': 'h', 'type': 'extrude', 'sketch': 's', 'distance': 5, 'direction': 'reverse', 'operation': 'cut'}]}, 5700, 5760, 1),   # 18000 − 26·26·18 − π·16·2 = 5731
    'loft-transform-boolean': ({'features': [
        {'id': 's1', 'type': 'sketch', 'plane': 'XY', 'entities': [{'id': 'r', 'type': 'rect', 'center': [0, 0], 'size': [10, 10]}]},
        {'id': 's2', 'type': 'sketch', 'plane': 'XY', 'offset': 10, 'entities': [{'id': 'c', 'type': 'circle', 'center': [0, 0], 'radius': 3}]},
        {'id': 'lo', 'type': 'loft', 'sketches': ['s1', 's2'], 'operation': 'new', 'body': 'A'},
        {'id': 'sp', 'type': 'sphere', 'radius': 4, 'position': [0, 0, 0], 'operation': 'new', 'body': 'B'},
        {'id': 't', 'type': 'transform', 'body': 'B', 'translate': [0, 0, 10]},
        {'id': 'u', 'type': 'boolean', 'body': 'A', 'tools': ['B'], 'operation': 'add'}]}, 600, 900, 1),
    'holes': ({'variables': [{'name': 't', 'value': 8}], 'features': [
        {'id': 'b', 'type': 'box', 'size': [40, 20, 't'], 'centered': 'xy', 'position': [0, 0, '-t']},
        {'id': 's', 'type': 'sketch', 'plane': 'XY', 'entities': [{'id': 'p1', 'type': 'point', 'at': [-10, 0]}, {'id': 'p2', 'type': 'point', 'at': [10, 0]}]},
        {'id': 'h', 'type': 'hole', 'sketch': 's', 'size': 'M4', 'through': True, 'counterbore': {'diameter': 8, 'depth': 4}},
        {'id': 'f', 'type': 'fillet', 'radius': 2, 'edges': {'direction': 'Z', 'not': {'radius': 2.25}}}]}, 5700, 5900, 1),
}


@pytest.mark.parametrize('case', sorted(KERNEL_CASES))
def test_the_kernel_builds_every_feature(hub, case):
    handle, api = hub
    model, lo, hi, parts = KERNEL_CASES[case]
    pw, browser = _browser()
    errors = []
    try:
        page = _page(handle, api, browser, errors=errors)
        page.goto(handle.url + '/#/cad')
        page.wait_for_selector('.poster-choices')
        result = page.evaluate("""async (model) => {
            const w = new Worker('/js/cad/worker.js', { type: 'module' });
            const call = (cmd, data) => new Promise((resolve, reject) => {
              w.onmessage = (e) => (e.data.error ? reject(new Error(e.data.error)) : resolve(e.data.result));
              w.postMessage({ id: 1, cmd, ...data });
            });
            const r = await call('build', { model: { format: 'mona-cad', version: 1, variables: [], ...model } });
            const step = await call('export', { format: 'step' });
            const stl = await call('export', { format: 'stl' });
            return { features: r.features, parts: r.bodies.map((b) => ({ name: b.name, volume: b.volume, tris: b.triangles.length / 3, error: b.error })),
                     step: (await step.blob.text()).slice(0, 13), stl: stl.blob.size };
        }""", model)
    finally:
        browser.close()
        pw.stop()
    assert not errors, errors
    failed = [f for f in result['features'] if not f['ok']]
    assert not failed, failed
    assert len(result['parts']) == parts, result['parts']
    vol = sum(p['volume'] for p in result['parts'])
    assert lo <= vol <= hi, (case, vol)
    assert all(p['tris'] > 10 for p in result['parts'])
    assert result['step'] == 'ISO-10303-21;' and result['stl'] > 84


def test_a_part_opens_builds_and_reports_for_mona(hub):
    handle, api = hub
    project = api.post(B, {'title': 'Tip holder', 'model': MODEL})['project']
    folder = Path(api.get(f'{B}/model?project=Tip%20holder')['path'])
    pw, browser = _browser()
    errors = []
    try:
        page = _page(handle, api, browser, errors=errors)
        page.goto(handle.url + '/#/cad/' + project.replace(' ', '%20'))
        page.wait_for_selector('.cad-feat')
        page.wait_for_function("() => document.querySelector('.cad-page .sub').innerText.includes('1 part')", timeout=120_000)
        assert [t.strip() for t in page.locator('.cad-feat .cad-feat-name').all_inner_texts()][1:] == ['Sketch', 'Extrude', 'Hole', 'Fillet']
        assert page.locator('.cad-feat.failed').count() == 0
        # what Mona reads after a build: the status and the views
        deadline = time.time() + 60
        while time.time() < deadline and not (folder / 'build' / 'status.json').is_file():
            time.sleep(0.3)
        status = json.loads((folder / 'build' / 'status.json').read_text())
        assert [f['ok'] for f in status['features']] == [True] * 4
        assert status['parts'][0]['size'] == [40, 25, 6] and 5800 < status['parts'][0]['volume_mm3'] < 5880
        for v in ('iso', 'front', 'top', 'right'):
            assert (folder / 'build' / f'{v}.png').stat().st_size > 1000
        assert (folder / 'preview.png').is_file()
        # a change in the properties is saved and rebuilt: the hole becomes M4 → less material
        page.click('.cad-feat:has-text("Hole")')
        page.select_option('.cad-props select >> nth=1', 'M4')
        page.wait_for_function("() => !document.querySelector('.cad-page .sub').innerText.includes('Building')", timeout=60_000)
        deadline = time.time() + 10
        while time.time() < deadline and json.loads((folder / 'model.json').read_text())['features'][2]['size'] != 'M4':
            time.sleep(0.2)
        assert json.loads((folder / 'model.json').read_text())['features'][2]['size'] == 'M4'
        # Mona (or another device) changes the model: the page takes it without a reload
        m = json.loads((folder / 'model.json').read_text())
        m['variables'][0]['value'] = 60
        (folder / 'model.json').write_text(json.dumps(m))
        page.wait_for_function("() => document.querySelector('.cad-vars').innerText.includes('60')", timeout=15_000)
        # a sketch drawn with the mouse: a rectangle on the top plane
        page.click('.cad-tools .cad-tool:has-text("Sketch")')
        page.click('.menu .menu-item:has-text("Top")')
        page.wait_for_selector('.cad-sketch-tools')
        page.click('.cad-sketch-tools [aria-label="Rectangle (R)"]')
        box = page.locator('.cad-sketch-layer').bounding_box()
        page.mouse.click(box['x'] + box['width'] * 0.3, box['y'] + box['height'] * 0.3)
        page.mouse.click(box['x'] + box['width'] * 0.5, box['y'] + box['height'] * 0.5)
        page.click('.cad-sketch-tools .btn.primary')
        page.wait_for_function("() => !document.querySelector('.cad-sketch-layer')")
        deadline = time.time() + 10
        while time.time() < deadline and len(json.loads((folder / 'model.json').read_text())['features']) < 5:
            time.sleep(0.2)
        feats = json.loads((folder / 'model.json').read_text())['features']
        new = [f for f in feats if f['type'] == 'sketch' and f['id'] != 's1']     # added after the selected feature
        assert len(new) == 1 and new[0]['entities'][0]['type'] == 'rect'
    finally:
        browser.close()
        pw.stop()
    assert not errors, errors
