"""0.26: the desk beside a chat (3D models with sliders, live apps with versions, terminals, boards), the steps of a
reply, and the Workshop (several printers, slicing, prints) — against a pretend printer and a pretend slicer."""
from __future__ import annotations

import base64
import json
import shutil
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import pytest

from engine_helpers import Api, install_fake
from fake_printer import FakePrinter, JPEG, fake_slicer

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'src' / 'agent_hub' / 'web' / 'src'
NODE = shutil.which('node')
B = '/api/v1'
needs_node = pytest.mark.skipif(NODE is None, reason='Node.js builds models on the engine')

CUBE = '''/* [Size] */
// Edge (mm)
edge = 20; // [5:60]
// Two colours
two = true;
/* [Hidden] */
$fn = 32;
color("black") cube(edge);
if (two) color("white") translate([0, 0, edge]) cube([edge, edge, 2]);
'''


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


def q(**k):
    return '?' + urllib.parse.urlencode(k)


def wait(fn, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.05)
    raise AssertionError('not in time')


def tool(api, name, args=None, chat='', error=False):
    r = api.post(B + '/desk/tool', {'chat': chat, 'tool': name, 'args': args or {}})
    assert ('error' in r) == error, r
    return r['error'] if error else r['content']


def said(content):
    return '\n'.join(c['text'] for c in content if c['type'] == 'text')


# ================================================================ shape models
def run_node(code: str) -> dict:
    r = subprocess.run([NODE, '--input-type=module', '-e', code], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@needs_node
def test_the_model_language_builds_the_right_solids():
    """Volumes and sizes that can be checked by hand."""
    cases = {
        'cube([10,20,30]);': 6000, 'difference(){cube(10);translate([2,2,-1])cube([6,6,12]);}': 640, 'cylinder(h=10,r=5,$fn=4);': 500,
        'cylinder(h=9,r1=0,r2=5,$fn=4);': 150, 'linear_extrude(5)polygon([[0,0],[10,0],[0,10]]);': 250, 'hull(){cube(1);translate([9,0,0])cube(1);}': 10,
        'module a(n){for(i=[0:n-1])translate([i*3,0,0])children();} a(4)cube(2);': 32, 'function f(n)=n<=1?1:n*f(n-1); cube([f(4),1,1]);': 24, 'x=1; x=5; cube(x);': 125,
        'module b(){children(1);} b(){cube(1);cube(5);}': 125, 'mirror([1,0,0])cube(5);': 125, 'resize([20,0,0],auto=true)cube(10);': 8000, 'intersection(){cube(4);translate([2,2,2])cube(4);}': 8,
        'polyhedron(points=[[0,0,0],[6,0,0],[0,6,0],[0,0,6]],faces=[[0,1,2],[0,3,1],[0,2,3],[1,3,2]]);': 36, 'for(i=[0:2:6],j=[0,3])translate([i,j,0])cube(1);': 8,
        'v=[for(i=[1:4])if(i%2==0)i]; cube([v[0],v[1],len(v)]);': 16, 'rotate([90,0,0])cube([1,2,3]);': 6, 'multmatrix([[2,0,0,0],[0,1,0,0],[0,0,1,0]])cube(2);': 16,
        'linear_extrude(1)difference(){square(10);square(5);}': 75, 'color("red")cube(2); color("blue")translate([1,0,0])cube(2);': 12, 'if(false)cube(1);else cube(2);': 8, '*cube(9); cube(1);': 1}
    code = f'''import Module from {json.dumps((WEB / "vendor/manifold/manifold.js").as_uri())};
import {{ build }} from {json.dumps((WEB / "js/scad/eval.js").as_uri())};
const K = await Module(); K.setup(); const out = {{}};
for (const s of {json.dumps(list(cases))}) out[s] = build(s, K).bodies.reduce((v, b) => v + b.volume, 0);
const bad = {{}};
for (const s of ['cube(10', 'foo();', 'assert(false, "no");', 'module m(){{m();}} m();', 'function g(x)=g(x)+1; echo(g(1));', 'import("a.stl");']) {{ try {{ const r = build(s, K); bad[s] = r.warnings.join(' '); }} catch (e) {{ bad[s] = e.message; }} }}
console.log(JSON.stringify({{ out, bad }}));'''
    r = run_node(code)
    for s, v in cases.items():
        assert r['out'][s] == pytest.approx(v, rel=1e-4), s
    assert 'line 1' in r['bad']['cube(10'] and 'no shape or module “foo”' in r['bad']['foo();'] and 'no' in r['bad']['assert(false, "no");']
    assert 'without end' in r['bad']['module m(){m();} m();'] and 'deeply' in r['bad']['function g(x)=g(x)+1; echo(g(1));'] and 'not in this model' in r['bad']['import("a.stl");']


@needs_node
def test_sliders_come_from_the_top_of_the_file():
    src = CUBE.replace('/* [Hidden] */', 'style = "a"; // [a:First, b:Second]\nname = "Bob";\n/* [Hidden] */') + 'module later() {}\nafter = 3;'
    p = run_node(f'import {{ parameters }} from {json.dumps((WEB / "js/scad/lang.js").as_uri())}; console.log(JSON.stringify(parameters({json.dumps(src)})));')
    assert [x['name'] for x in p] == ['edge', 'two', 'style', 'name']
    assert p[0] == {'name': 'edge', 'value': 20, 'group': 'Size', 'label': 'Edge (mm)', 'min': 5, 'max': 60, 'type': 'number', 'step': 1}
    assert p[1]['type'] == 'boolean' and p[2]['options'][1] == {'value': 'b', 'label': 'Second'} and p[3]['type'] == 'string'


@needs_node
def test_a_model_is_made_built_changed_and_versioned(hub):
    handle, api = hub
    chat = api.post(B + '/chats', {'backend': 'fake'})['id']
    got = tool(api, 'model_create', {'title': 'Block', 'source': CUBE}, chat)
    assert '"size_mm": [\n  20,\n  20,\n  22' in said(got) and sum(c['type'] == 'image' for c in got) == 3
    assert base64.b64decode(next(c for c in got if c['type'] == 'image')['data'])[:4] == b'\x89PNG'
    desk = api.get(f'{B}/chats/{chat}')['desk']
    assert desk['open'] and desk['tabs'][0]['kind'] == 'model' and desk['tabs'][0]['ref'] == 'Block'
    s = api.get(B + '/cad/script' + q(project='Block'))
    assert s['source'] == CUBE and s['values'] == {} and s['node']
    # the user moves a slider: the next build uses it, and Mona learns what changed
    handle.engine.desk.turn_ended(handle.engine.store.get_chat(chat))
    api.call('PUT', B + '/cad/script', {'project': 'Block', 'values': {'edge': 30}})
    assert api.post(B + '/cad/build', {'project': 'Block'})['size'] == [30, 30, 32]
    assert 'edge (default) → 30' in handle.engine.desk.instructions(handle.engine.store.get_chat(chat))
    assert '"now": 30' in said(tool(api, 'model_state', {}, chat))
    # a mistake is said with its line, and the answer comes back to the agent
    folder = Path(s['path'])
    (folder / 'model.scad').write_text(CUBE + 'cube(;\n')
    wrong = said(tool(api, 'model_build', {}, chat))
    assert 'does not build' in wrong and f"line {len(CUBE.splitlines()) + 1}" in wrong
    # versions: back to the first one
    versions = api.post(B + '/cad/versions', {'project': 'Block'})['versions']
    assert [v['n'] for v in versions] == [1, 2]
    api.post(B + '/cad/versions', {'project': 'Block', 'restore': 1})
    assert api.get(B + '/cad/script' + q(project='Block'))['source'] == CUBE and api.get(B + '/cad/script' + q(project='Block'))['values'] == {}
    api.post(B + '/cad/build', {'project': 'Block'})
    listed = api.get(B + '/cad')['projects']
    assert listed[0]['kind'] == 'script' and listed[0]['colors'] == ['#000000', '#ffffff']


def cube_stl(size=10.0) -> bytes:
    c = [(x, y, z) for x in (0, size) for y in (0, size) for z in (0, size)]
    faces = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
    return b'\0' * 80 + struct.pack('<I', 12) + b''.join(struct.pack('<12fH', 0, 0, 0, *c[a], *c[b], *c[d], 0) for a, b, d in faces)


@needs_node
def test_meshes_are_imported_and_can_be_cut(hub):
    _, api = hub
    r = api.call('POST', B + '/cad/import' + q(name='Clip v2.stl', **{'as': 'script'}), raw=cube_stl(), headers={'Content-Type': 'application/octet-stream'})
    st = api.post(B + '/cad/build', {'project': r['project']})
    assert st['ok'] and st['size'] == [10, 10, 10] and st['parts'][0]['volume_mm3'] == pytest.approx(1000)
    src = api.get(B + '/cad/script' + q(project=r['project']))['source']
    api.call('PUT', B + '/cad/script', {'project': r['project'], 'source': src + 'module hole() {}\ndifference() { original(); }\n'.replace('original();', 'original(); cube([4, 4, 20], center = true);').replace('module hole() {}\n', '')
                                       .replace('difference', '!difference')})
    assert api.post(B + '/cad/build', {'project': r['project']})['parts'][0]['volume_mm3'] == pytest.approx(1000 - 160)
    # the coloured .3mf Mona exports comes back in with the same shape
    folder = Path(api.get(B + '/cad/script' + q(project=r['project']))['path'])
    again = api.call('POST', B + '/cad/import' + q(name='again.3mf'), raw=(folder / 'build' / 'model.3mf').read_bytes(), headers={'Content-Type': 'application/octet-stream'})
    assert api.post(B + '/cad/build', {'project': again['project']})['parts'][0]['volume_mm3'] == pytest.approx(840)


# ================================================================ live apps
def test_a_live_app_runs_closed_in_and_keeps_versions(hub):
    handle, api = hub
    chat = api.post(B + '/chats', {'backend': 'fake'})['id']
    folder = handle.engine.desk.root('app') / 'Game'
    folder.mkdir()
    (folder / 'index.html').write_text('<!doctype html><html><head><title>x</title></head><body>v1</body></html>')
    (folder / 'game.js').write_text('let a = 1;')
    (folder / '.secret').write_text('no')
    content = said(tool(api, 'app_show', {'path': str(folder), 'title': 'Tic Tac Toe'}, chat))
    assert '"opened_on_a_device": false' in content
    token = api.get(f'{B}/chats/{chat}')['desk']['tabs'][0]['ref']

    def get(path, **headers):
        try:
            with urllib.request.urlopen(urllib.request.Request(handle.url + path, headers=headers)) as r:
                return r.status, r.read().decode(), r.headers
        except urllib.error.HTTPError as exc:
            return exc.code, '', exc.headers
    status, body, head = get(f'/preview/{token}/live/')
    assert status == 200 and 'window.mona' in body and body.index('window.mona') < body.index('<title>') and 'v1' in body
    assert head['Content-Security-Policy'].startswith('sandbox allow-scripts') and 'allow-same-origin' not in head['Content-Security-Policy']
    assert get(f'/preview/{token}/live/game.js', Origin='null')[0] == 200                # a closed frame asks without an origin
    for bad in ('/preview/' + 'x' * 32 + '/live/', f'/preview/{token}/live/.secret', f'/preview/{token}/live/../../x', f'/preview/{token}/live/%2e%2e/%2e%2e/etc/passwd', f'/preview/{token}/7/'):
        assert get(bad)[0] == 404, bad
    assert get(B + '/apps', Origin='null')[0] in (401, 403)                                # and cannot reach Mona itself
    # Mona finishes a turn: a version; another change: a second one; the first can be seen and restored
    c = handle.engine.store.get_chat(chat)
    handle.engine.desk.turn_ended(c, 'make a game')
    (folder / 'index.html').write_text('<body>v2</body>')
    handle.engine.desk.turn_ended(c, 'make it blue')
    info = api.get(f'{B}/live/{token}')
    assert [(v['n'], v['note']) for v in info['versions']] == [(1, 'make a game'), (2, 'make it blue')]
    assert 'v1' in get(f'/preview/{token}/1/')[1] and 'v2' in get(f'/preview/{token}/2/')[1]
    api.post(f'{B}/live/{token}/restore', {'n': 1})
    assert 'v1' in get(f'/preview/{token}/live/')[1]
    # its state is shared: the user plays, Mona plays
    api.call('PUT', f'{B}/live/{token}/state', {'state': {'board': ['X']}})
    assert '"X"' in said(tool(api, 'app_state', {}, chat))
    tool(api, 'app_state', {'set': {'board': ['X', 'O']}}, chat)
    assert api.get(f'{B}/live/{token}')['state'] == {'board': ['X', 'O']}
    assert 'O' in get(f'/preview/{token}/live/')[1]
    api.post(f'{B}/live/{token}/log', {'items': [{'level': 'ready'}, {'level': 'error', 'text': 'boom', 'where': 'game.js:1'}]})
    assert handle.engine.desk.reports[token][-1]['text'] == 'boom'
    # never a folder outside what the assistant may use
    assert 'outside' in tool(api, 'app_show', {'path': '/etc'}, chat, error=True)


# ================================================================ terminals
@pytest.mark.skipif(sys.platform == 'win32', reason='Linux only')
def test_a_terminal_is_real_shared_and_read_by_mona(hub, tmp_path):
    handle, api = hub
    chat = api.post(B + '/chats', {'backend': 'fake'})['id']
    t = api.post(B + '/terminals', {'cwd': str(tmp_path), 'cols': 90, 'rows': 20})
    api.call('PUT', f'{B}/chats/{chat}/desk', {'tabs': [{'id': 'a', 'kind': 'terminal', 'ref': t['id'], 'title': 'Terminal'}], 'open': True})
    api.post(f"{B}/terminals/{t['id']}/input", {'data': 'cd "$PWD" && stty size && test -t 0 && echo is-a-tty; false; echo code=$?\n'})
    text = wait(lambda: (lambda x: x if 'code=1' in x.split('echo code')[-1] else '')(said(tool(api, 'terminal_read', {}, chat))))
    assert '20 90' in text and 'is-a-tty' in text and '\x1b' not in text
    api.post(f"{B}/terminals/{t['id']}/size", {'cols': 70, 'rows': 15})
    api.post(f"{B}/terminals/{t['id']}/input", {'data': 'stty size\n'})
    wait(lambda: '15 70' in said(tool(api, 'terminal_read', {}, chat)))
    full = api.get(f"{B}/terminals/{t['id']}")
    assert full['alive'] and full['end'] >= len(full['buffer']) > 0
    api.call('DELETE', f"{B}/terminals/{t['id']}")
    assert api.get(B + '/terminals')['terminals'] == []
    assert 'closed' in tool(api, 'terminal_read', {}, chat, error=True)


def test_terminal_text_is_what_a_person_sees():
    from agent_hub.engine.terminals import readable
    assert readable('\x1b[31mred\x1b[0m\r\n\x1b]0;title\x07 10%\r 99%\r\nab\b\bxy\r\n\r\n') == 'red\n 99%\nxy'


# ================================================================ boards
def test_boards_are_kept_and_shown_to_mona(hub):
    _, api = hub
    chat = api.post(B + '/chats', {'backend': 'fake'})['id']
    name = api.post(B + '/boards', {'title': 'Ideas / 1'})['board']
    path = f'{B}/boards/{urllib.parse.quote(name)}'
    got = api.get(path)
    assert got['data']['items'] == []
    saved = api.call('PUT', path, {'data': {'format': 'mona-board', 'items': [{'type': 'text', 'text': 'buy PLA', 'x': 1, 'y': 2}]}, 'base_mtime': got['mtime']})
    stale = api.call('PUT', path, {'data': {'items': []}, 'base_mtime': saved['mtime'] - 5})
    assert stale['conflict'] and stale['data']['items'][0]['text'] == 'buy PLA'
    api.call('PUT', path, {'data': 'x'}, expect=400)
    api.call('PUT', f'{B}/chats/{chat}/desk', {'tabs': [{'id': 'b', 'kind': 'board', 'ref': name, 'title': name}], 'open': True})
    seen = tool(api, 'board_read', {}, chat)                              # 0.26.2: a picture is made here when the page made none yet
    assert 'buy PLA' in said(seen) and seen[1]['type'] == 'image'
    api.call('PUT', path + '/picture', raw=b'\x89PNG\r\n\x1a\n123', headers={'Content-Type': 'image/png'})
    content = tool(api, 'board_read', {}, chat)
    assert 'buy PLA' in said(content) and content[1]['type'] == 'image'
    new = api.call('PATCH', path, {'title': 'Plans'})['board']
    assert api.get(f'{B}/chats/{chat}')['desk']['tabs'][0]['ref'] == new == 'Plans'
    api.call('DELETE', f'{B}/boards/Plans')
    assert api.get(B + '/boards')['boards'] == []


# ================================================================ printers
@pytest.fixture
def workshop(hub, tmp_path):
    handle, api = hub
    printers = [FakePrinter(), FakePrinter('03919A000000002', '87654321')]
    svc = handle.engine.desk.printers
    added = []
    for p, name in zip(printers, ('Big Toasty', 'Tiny')):
        svc.ports = p.ports
        added.append(svc.add_lan('127.0.0.1', p.code, p.serial if name == 'Tiny' else '', name))
    svc.ports = printers[0].ports
    handle.engine.conf['slicer_path'] = str(fake_slicer(tmp_path))
    yield handle, api, printers, added


def test_several_printers_are_connected_watched_and_controlled(workshop):
    handle, api, (one, two), (a, b) = workshop
    listed = api.get(B + '/printers')['printers']
    assert [(p['name'], p['model'], p['online'], p['control']) for p in listed] == [('Big Toasty', 'P1S', True, True), ('Tiny', 'A1', True, True)]
    f = listed[0]['status']['filaments']
    assert [(x['label'], x['type'], x['color'], x['left'], x['empty']) for x in f][:3] == [('A1', 'PLA', '#1c1c1e', 97, False), ('A2', 'PLA', '#ffffff', 89, False), ('A3', 'PETG', '#ff0000', None, False)] and f[3]['empty']
    assert a['serial'] == one.serial                                                      # read from its certificate
    assert api.post(f"{B}/printers/{b['id']}/act", {'action': 'light', 'value': True})['confirmed']
    wait(lambda: api.get(B + '/printers')['printers'][1]['status']['light'] == 'on')
    assert not one.commands and two.commands[0]['command'] == 'ledctrl'
    assert api.get(f"{B}/printers/{a['id']}/camera") == JPEG
    # a print runs, is paused, finishes: said on the phone too
    heard = []
    handle.engine.notifiers.append(lambda kind, title, text, data: heard.append((kind, title)))
    api.post(f"{B}/printers/{a['id']}/act", {'action': 'pause'}, expect=409)
    one.push(gcode_state='RUNNING', mc_percent=42, layer_num=9, total_layer_num=20, mc_remaining_time=77, subtask_name='Koala.gcode.3mf')
    s = wait(lambda: (lambda x: x if x['state'] == 'printing' else None)(api.get(B + '/printers')['printers'][0]['status']))
    assert (s['job'], s['percent'], s['layer'], s['layers'], s['minutes_left']) == ('Koala', 42, 9, 20, 77)
    api.post(f"{B}/printers/{a['id']}/act", {'action': 'pause'})
    wait(lambda: ('print', 'Big Toasty is paused') in heard)
    one.push(gcode_state='RUNNING')
    one.push(gcode_state='FINISH')
    wait(lambda: ('print', 'Big Toasty: print finished') in heard)
    # the codes are never sent to a page nor written in the list of printers
    assert one.code not in json.dumps(api.get(B + '/printers')) and one.code not in handle.engine.desk.printers.file.read_text()


def test_wrong_codes_and_locked_printers_are_explained(workshop):
    handle, api, (one, two), (a, b) = workshop
    r = api.post(B + '/printers', {'host': '127.0.0.1', 'code': 'wrong123'}, expect=409)
    assert 'access code' in r['error']
    api.post(B + '/printers', {'host': 'bad host!', 'code': 'wrong123'}, expect=400)
    # current firmware only obeys its maker's apps: watching works, and Mona says what to switch on
    one.secured = True
    r = api.post(f"{B}/printers/{a['id']}/act", {'action': 'speed', 'value': 3}, expect=409)
    assert 'Developer mode' in r['error']
    p = api.get(B + '/printers')['printers'][0]
    assert p['online'] and not p['control'] and 'Developer mode' in p['help']
    api.call('DELETE', f"{B}/printers/{b['id']}")
    assert [p['name'] for p in api.get(B + '/printers')['printers']] == ['Big Toasty']


@needs_node
def test_a_model_is_sliced_and_printed_in_the_right_colours(workshop, tmp_path):
    handle, api, (one, two), (a, b) = workshop
    api.post(B + '/cad', {'title': 'Block', 'source': CUBE.replace('cube(edge)', 'translate([0,0,-3]) cube(edge + 3)')})
    s = api.post(B + '/slices', {'project': 'Block', 'printer': a['id'], 'options': {'quality': 'fine', 'supports': True, 'infill': 20, 'copies': 2}})
    s = wait(lambda: (lambda x: x if x['state'] != 'running' else None)(api.get(f"{B}/slices/{s['id']}")))
    assert s['state'] == 'done', s
    assert s['result']['seconds'] == 9540 and s['result']['layers'] == 224 and s['result']['presets']['process'] == '0.12mm Fine @BBL X1C'
    assert [(f['wanted'], f['label'], f['close']) for f in s['filaments']] == [('#000000', 'A1', True), ('#ffffff', 'A2', True)]
    seen = json.loads((handle.engine.desk.printers.root / 'jobs' / s['id'] / 'seen.json').read_text())
    assert seen['process']['enable_support'] == '1' and seen['process']['sparse_infill_density'] == '20%' and seen['process']['wall_loops'] == '2'          # own settings over the inherited ones
    assert seen['machine']['machine_start_gcode'] == 'G28 ; start' and seen['machine']['printable_area'][1] == '256x0' and seen['machine']['inherits'] == ''
    assert [f['name'] for f in seen['filaments']] == ['Matte PLA @P1S', 'Generic PLA'] and seen['filaments'][0]['filament_colour'] == ['#1C1C1E']
    objects = seen['assemble']['plates'][0]['objects']
    assert [(o['filaments'], o['count'], o['assemble_index'], o['pos_z']) for o in objects] == [([1], 2, [1, 2], [3.0, 0.0]), ([2], 2, [1, 2], [3.0, 0.0])]            # lifted onto the plate (a copy starts where the first one stands), colours together
    # started: the file is on the printer, each colour comes from its slot
    r = api.post(f"{B}/printers/{a['id']}/print", {'slice': s['id']})
    assert r['started'] and r['mapping'] == [0, 1]
    start = one.commands[-1]
    assert start['command'] == 'project_file' and start['ams_mapping'] == [0, 1, -1, -1, -1] and start['use_ams'] and start['url'].startswith('file:///sdcard/mona_Block')
    name = start['url'].rsplit('/', 1)[-1]
    with zipfile.ZipFile(__import__('io').BytesIO(one.files[name])) as z:
        assert 'Metadata/plate_1.gcode' in z.namelist() and z.read('Metadata/plate_1.png')[:4] == b'\x89PNG'                                                  # a picture for its screen
    # busy, another model, the wrong material: refused before anything is sent
    n = len(one.commands)
    assert 'busy' in api.post(f"{B}/printers/{a['id']}/print", {'slice': s['id']}, expect=409)['error']
    assert 'sliced for the P1S' in api.post(f"{B}/printers/{b['id']}/print", {'slice': s['id']}, expect=409)['error']
    one.push(gcode_state='FINISH')
    wait(lambda: api.get(B + '/printers')['printers'][0]['status']['state'] == 'finished')
    assert 'PETG' in api.post(f"{B}/printers/{a['id']}/print", {'slice': s['id'], 'mapping': [2, 1]}, expect=409)['error']
    assert 'empty' in api.post(f"{B}/printers/{a['id']}/print", {'slice': s['id'], 'mapping': [3, 1]}, expect=409)['error']
    assert len(one.commands) == n
    # a firmware that looks for the file elsewhere
    one.commands.clear()
    one.missing_first = True
    assert api.post(f"{B}/printers/{a['id']}/print", {'slice': s['id']})['started']
    assert [c['url'][:7] for c in one.commands] == ['file://', 'ftp:///']
    # what the slicer complains about is said as it is
    bad = api.post(B + '/slices', {'project': 'Block', 'printer': a['id'], 'options': {'infill': 99}})
    bad = wait(lambda: (lambda x: x if x['state'] != 'running' else None)(api.get(f"{B}/slices/{bad['id']}")))
    assert bad['state'] == 'failed' and 'boundary' in bad['error']
    # a file sliced elsewhere can be sent too; one that is not sliced cannot
    data = api.get(f"{B}/slices/{s['id']}/file")
    assert api.call('POST', B + '/slices/file' + q(name='Vase.gcode.3mf'), raw=data, headers={'Content-Type': 'model/3mf'})['model_name'] == 'P1S'
    assert 'not sliced' in api.call('POST', B + '/slices/file' + q(name='x.3mf'), raw=(Path(api.get(B + '/cad/script' + q(project='Block'))['path']) / 'build' / 'model.3mf').read_bytes(),
                                    headers={'Content-Type': 'model/3mf'}, expect=409)['error']


@needs_node
def test_mona_slices_and_the_user_confirms_the_start(workshop):
    handle, api, (one, two), (a, b) = workshop
    chat = api.post(B + '/chats', {'backend': 'fake'})['id']
    tool(api, 'model_create', {'title': 'Block', 'source': CUBE}, chat)
    assert 'which one' in tool(api, 'slice', {}, chat, error=True)                             # two printers: she asks
    out = said(tool(api, 'slice', {'printer': 'big toasty'}, chat))
    assert '2 h 39 min' in out and '"slot": "A1"' in out
    assert not [c for c in one.commands if c['command'] == 'project_file']
    assert 'nobody is asking' in tool(api, 'print_start', {}, chat, error=True)                # never outside a running request
    for answer, started in (('deny', False), ('allow', True)):
        api.post(f'{B}/chats/{chat}/send', {'text': 'slow print it', 'backend': 'fake'})
        wait(lambda: handle.engine.runs[chat].state == 'running')
        box = {}
        th = threading.Thread(target=lambda: box.update(api.post(B + '/desk/tool', {'chat': chat, 'tool': 'print_start', 'args': {}})))
        th.start()
        card = wait(lambda: (api.get(f'{B}/chats/{chat}')['run']['approvals'] or [None])[0])
        assert card['title'] == 'Start printing on Big Toasty?' and card['rule'] is None and 'A1' in card['detail'] and 'plate is empty' in card['note']
        assert not [c for c in one.commands if c['command'] == 'project_file']
        api.post(f'{B}/chats/{chat}/approval', {'choice': answer, 'card': card['id']})
        th.join(30)
        assert ('error' not in box) == started, box
        wait(lambda: handle.engine.runs[chat].state == 'done')
    assert len([c for c in one.commands if c['command'] == 'project_file']) == 1
    assert 'light' in said(tool(api, 'printers_list', {}, chat)) and one.code not in said(tool(api, 'printers_list', {}, chat))
    assert tool(api, 'printer_camera', {'printer': 'Big Toasty'}, chat)[1]['mimeType'] == 'image/jpeg'


def test_the_desktop_app_can_slice_for_the_server(workshop):
    handle, api, (one, two), (a, b) = workshop
    handle.engine.conf['slicer_path'] = '/nowhere'
    svc = handle.engine.desk.printers
    svc._slicer = None
    if svc.find_slicer():
        pytest.skip('this computer has a slicer')
    part = handle.engine.root / 'p.stl'
    part.write_bytes(cube_stl())
    with pytest.raises(RuntimeError, match='no slicer'):
        svc.slice('Cube', [{'file': str(part), 'filament': 1}], svc.printer(a['id']), {}, [{'type': 'PLA', 'color': '#ffffff', 'slot': 1}])
    api.post(B + '/slicer/helper', {'slicer': 'OrcaSlicer', 'name': 'gaia'})
    assert api.get(B + '/slices')['slicer']['where'] == 'gaia'
    d = svc.slice('Cube', [{'file': str(part), 'filament': 1}], svc.printer(a['id']), {}, [{'type': 'PLA', 'color': '#ffffff', 'slot': 1}])
    assert d['state'] == 'waiting'
    job = api.get(f"{B}/slices/{d['id']}/job")
    assert base64.b64decode(job['parts'][0]) == cube_stl() and job['job']['printer'] == 'P1S'
    api.post(f"{B}/slices/{d['id']}/result", {'error': 'no space'})
    assert api.get(f"{B}/slices/{d['id']}")['error'] == 'no space'


def test_accounts_bring_their_printers(hub, monkeypatch):
    handle, api = hub
    from agent_hub.printing3d import cloud
    from agent_hub.printing3d import service as service_mod
    asked, links = [], []

    def call(region, method, path, body=None, token='', timeout=20):
        asked.append((path, body, token))
        if path.endswith('sendemail/code'):
            return {}
        if path.endswith('/login'):
            return {'accessToken': 'tok-' + body['account']} if body['code'] == '123456' else {}
        if path.endswith('preference'):
            return {'uid': {'tok-me@example.org': 11, 'tok-lab@example.org': 22}[token]}
        return {'devices': [{'dev_id': '01P0' + token[4:6].upper(), 'name': 'P of ' + token[4:7], 'dev_model_name': 'C12', 'dev_product_name': 'P1S', 'online': True, 'dev_access_code': 'secret99'}]}

    class Quiet:
        connected, reason = False, 'offline here'

        def __init__(self, host, port, user, password, topics, *a, **k):
            links.append((host, user, password, topics))

        def start(self):
            return self

        def stop(self):
            pass
    monkeypatch.setattr(cloud, 'call', call)
    monkeypatch.setattr(service_mod, 'Client', Quiet)
    api.post(B + '/printers/accounts/code', {'email': 'me@example.org'})
    assert 'wrong or expired' in api.post(B + '/printers/accounts', {'email': 'me@example.org', 'code': '000000'}, expect=409)['error']
    for mail in ('me@example.org', 'lab@example.org'):
        assert api.post(B + '/printers/accounts', {'email': mail, 'code': '123456'})['added'] == 1
    r = api.get(B + '/printers')
    assert [(p['name'], p['via'], p['account'], p['camera'], p['can_start']) for p in r['printers']] == [('P of me@', 'cloud', 'me@example.org', False, False), ('P of lab', 'cloud', 'lab@example.org', False, False)]
    assert ('us.mqtt.bambulab.com', 'u_22', 'tok-lab@example.org', ['device/01P0LA/report']) in links
    text = json.dumps(r) + handle.engine.desk.printers.file.read_text()
    assert 'tok-' not in text and 'secret99' not in text and 'password' not in json.dumps(asked)
    api.call('DELETE', f"{B}/printers/accounts/{r['accounts'][0]['id']}")
    assert [p['name'] for p in api.get(B + '/printers')['printers']] == ['P of lab']


# ================================================================ protocol details
def test_status_of_the_newer_printers_and_partial_updates():
    from agent_hub.printing3d import link, protocol
    p = protocol.merge({'ams': {'ams': [{'id': '0', 'tray': [{'id': '0', 'tray_type': 'PLA', 'tray_color': 'FF0000FF'}, {'id': '1', 'tray_type': 'PLA'}]}]}, 'mc_percent': 3}, {'ams': {'ams': [{'id': '0', 'tray': [{'id': '0', 'remain': 50}, {'id': '1'}]}]}})
    assert p['mc_percent'] == 3 and protocol.filaments(p)[0]['left'] == 50 and protocol.filaments(p)[0]['color'] == '#ff0000'
    s = protocol.status({'gcode_state': 'RUNNING', 'fun': '3EC1AFFF9CFF', 'device': {'extruder': {'info': [{'temp': (220 << 16) | 215}, {'temp': 30}]}, 'bed': {'info': {'temp': (60 << 16) | 58}}}, 'print_error': 0x0300400C})
    assert (s['nozzle'], s['nozzle_target'], s['bed'], s['bed_target'], s['needs_developer_mode'], s['error']) == (215, 220, 58, 60, True, '0300_400C') and len(s['nozzles']) == 2
    c = protocol.start_command('N7', 'a.gcode.3mf', 'A', 'ftp:///a.gcode.3mf', [5, -1, 128])['print']
    assert c['ams_mapping'] == [5, -1, 128] and c['ams_mapping2'] == [{'ams_id': 1, 'slot_id': 1}, {'ams_id': 255, 'slot_id': 255}, {'ams_id': 128, 'slot_id': 0}]
    assert protocol.start_command('C12', 'a', 'A', 'u', [254])['print']['use_ams'] is False
    assert protocol.model_of('', 'Bambu Lab A1 mini') == 'N1' and protocol.model_of('', '', '01P00A') == 'C12' and protocol.file_urls('C12', 'x')[0] == 'file:///sdcard/x'
    a = link.announcement('NOTIFY * HTTP/1.1\r\nLocation: 192.0.2.66\r\nUSN: 01P00A1\r\nDevModel.bambu.com: C12\r\nDevName.bambu.com: Toasty\r\n\r\n', '192.0.2.1')
    assert a == {'serial': '01P00A1', 'host': '192.0.2.66', 'name': 'Toasty', 'model_code': 'C12', 'mode': ''} and link.announcement('NOTIFY * HTTP/1.1\r\nUSN: tv\r\n') is None
    for bad in (('bed', 200), ('nozzle', 400), ('speed', 9), ('explode', None)):
        with pytest.raises(ValueError):
            protocol.command(*bad)


def test_the_slicer_download_fits_the_computer(monkeypatch):
    from agent_hub.printing3d import slicer
    from agent_hub.printing3d.slicer import download_for, packages_for
    assert download_for('x86_64')[0].endswith('Ubuntu2404_V2.4.2.AppImage') and 'aarch64' in download_for('arm64')[0] and download_for('riscv64') is None
    assert all(len(f[2]) == 64 for f in slicer.FILES.values())
    monkeypatch.setattr(slicer.platform, 'system', lambda: 'Linux')
    monkeypatch.setattr(slicer.platform, 'machine', lambda: 'x86_64')
    monkeypatch.setattr(slicer, 'glibc', lambda: (2, 39))
    assert slicer.cannot_run() == ''
    monkeypatch.setattr(slicer, 'glibc', lambda: (2, 36))
    assert 'too old' in slicer.cannot_run() and 'install.sh' not in slicer.cannot_run()
    monkeypatch.setenv('AGENT_HUB_CONTAINER', '1')
    assert 'install.sh --docker' in slicer.cannot_run()
    assert packages_for(['libwebkit2gtk-4.1.so.0', 'libEGL.so.1', 'libodd.so']) == ['libwebkit2gtk-4.1-0', 'libegl1']


# ================================================================ what Mona is doing
def test_agent_events_become_steps():
    from agent_hub.agents.cli_events import CliEvents
    from agent_hub.agents.steps import summary
    c = CliEvents('claude-code')

    def feed(e):
        return [x for x in c.interpret(e) if x[0] in ('step', 'thought')]
    assert feed({'type': 'stream_event', 'event': {'type': 'content_block_start', 'content_block': {'type': 'thinking'}}}) == [('thought', None)]
    assert feed({'type': 'stream_event', 'event': {'type': 'content_block_delta', 'delta': {'type': 'thinking_delta', 'thinking': 'A robot.'}}}) == [('thought', 'A robot.')]
    use = lambda i, n, a: {'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'id': i, 'name': n, 'input': a}]}}      # noqa: E731
    s = feed(use('1', 'Bash', {'command': 'python x.py\nls', 'description': 'Run the tests'}))[0][1]
    assert (s['kind'], s['title'], s['detail']) == ('run', 'Run the tests', 'python x.py')
    assert feed(use('2', 'Edit', {'file_path': '/a/b.js', 'old_string': 'x', 'new_string': 'y'}))[0][1]['body'] == '- x\n+ y\n'
    assert feed(use('3', 'mcp__mona-desk__slice', {'project': 'Penguin'}))[0][1]['title'] == 'Slicing the model'
    r = feed({'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': '1', 'is_error': True, 'content': [{'type': 'text', 'text': 'boom'}, {'type': 'image'}]}]}})
    assert r == [('step', {'id': '1', 'end': True, 'ok': False, 'result': 'boom\n[picture]'})]
    assert feed({**use('9', 'Read', {}), 'parent_tool_use_id': '3'}) == []                         # a helper's own steps
    x = CliEvents('codex')
    out = x.interpret({'type': 'item.started', 'item': {'id': 'i', 'type': 'command_execution', 'command': 'ls'}}) + x.interpret({'type': 'item.completed', 'item': {'id': 'i', 'type': 'command_execution', 'exit_code': 1, 'aggregated_output': 'no'}})
    assert [k for k, _ in out] == ['activity', 'step', 'step'] and out[-1][1]['ok'] is False and out[-1][1]['result'] == 'no'
    assert x.interpret({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': 'hi'}}) == [('text', 'hi')]
    assert summary([{'kind': 'thought'}, {'kind': 'run', 'title': 'a'}, {'kind': 'run', 'title': 'b'}, {'kind': 'edit', 'title': 'c', 'detail': '/x'}]) == 'Ran 2 scripts, changed a file · 3 steps'


def test_steps_are_live_and_kept_with_the_reply(hub):
    handle, api = hub
    chat = api.post(B + '/chats', {'backend': 'fake'})['id']
    api.post(f'{B}/chats/{chat}/send', {'text': 'slow one', 'backend': 'fake'})
    run = wait(lambda: handle.engine.runs.get(chat) if handle.engine.runs.get(chat) and handle.engine.runs[chat].state == 'running' else None)

    def work():
        b = run.backend
        b.thought.emit('Weighing ')
        b.thought.emit('two ideas.')
        b.step.emit({'id': 's1', 'kind': 'run', 'title': 'Running a script', 'detail': 'python a.py'})
        b.step.emit({'id': 's1', 'end': True, 'ok': True, 'result': 'fine'})
    handle.engine.call(work)
    snap = api.get(f'{B}/chats/{chat}')['run']
    assert [s['kind'] for s in snap['steps']] == ['thought', 'run'] and snap['steps'][0]['text'] == 'Weighing two ideas.' and snap['started'] > 0
    wait(lambda: run.state == 'done')
    m = api.get(f'{B}/chats/{chat}')['messages'][-1]
    assert m['steps_title'] == 'Ran a script · 1 step' and m['steps'][1]['result'] == 'fine' and m['steps'][1]['took'] >= 0
    events = [e for e in handle.engine.events.since(0)[0] if e['type'] == 'run.step']
    assert events and events[-1]['step']['id'] == 's1'


def test_the_tool_server_speaks_mcp(hub):
    handle, api = hub
    from agent_hub import desk_tools
    names = {t['name'] for t in desk_tools.TOOLS}
    from agent_hub.engine.desk import Desk
    assert names == {n[3:] for n in dir(Desk) if n.startswith('do_')} and Desk.READS <= names
    from agent_hub.agents.steps import MCP
    assert names <= set(MCP)
    setup = desk_tools.setup('c1')
    assert setup['mcp']['args'][-2:] == ['--chat', 'c1'] and any('tool_timeout_sec' in x for x in setup['codex_args'])
    assert desk_tools.handle({'id': 1, 'method': 'tools/list'}, '')['result']['tools'] and desk_tools.handle({'method': 'notifications/initialized'}, '') is None
    chat = api.post(B + '/chats', {'backend': 'fake', 'mode': 'brainstorm'})['id']
    assert 'brainstorming' in tool(api, 'model_create', {'title': 'x', 'source': 'cube(1);'}, chat, error=True)
    assert 'unknown tool' in tool(api, 'nope', {}, chat, error=True)


@needs_node
def test_the_desktop_app_slices_for_a_server(workshop, tmp_path, monkeypatch):
    """The window of another computer: it takes the job, slices it there, and the server has the finished file."""
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication
    from agent_hub import shell
    from agent_hub.printing3d import slicer
    app = QApplication.instance() or QApplication([])
    handle, api, (one, two), (a, b) = workshop
    exe = handle.engine.conf['slicer_path']
    handle.engine.conf['slicer_path'] = ''
    real = slicer.find
    monkeypatch.setattr(slicer, 'find', lambda root=None, chosen='': None)
    api.post(B + '/slicer/helper', {'slicer': 'OrcaSlicer', 'name': 'the desktop app'})
    handle.engine.desk.printers._slicer = None
    api.post(B + '/cad', {'title': 'Block', 'source': CUBE})
    made = api.post(B + '/slices', {'project': 'Block', 'printer': a['id'], 'options': {}})
    assert made['state'] == 'waiting'
    monkeypatch.setattr(slicer, 'find', lambda root=None, chosen='': real(None, exe))
    bridge = shell.Bridge(None)
    assert json.loads(bridge.slicerHere())['name']
    got = []
    bridge.sliced.connect(lambda *x: got.append(x))
    assert not bridge.sliceHere('../x', '{}')
    assert bridge.sliceHere(made['id'], json.dumps(api.get(f"{B}/slices/{made['id']}/job")))
    end = time.time() + 30
    while not got and time.time() < end:
        app.processEvents()
        time.sleep(0.02)
    sid, data, error = got[0]
    assert (sid, error) == (made['id'], '')
    api.post(f'{B}/slices/{sid}/result', {'data': data, 'error': ''})
    s = api.get(f'{B}/slices/{sid}')
    assert s['state'] == 'done' and s['result']['seconds']
