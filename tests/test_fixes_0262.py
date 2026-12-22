"""0.26.2: what did not work in 0.26 in daily use. A new part stays open, also without 3D graphics; Mona draws on the board;
the pencil draws while the hand rests on the glass (board and sketches of parts); the slicer is really installed, and
says why when it cannot be."""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from fake_printer import fake_slicer
from test_desk_026 import hub, said, tool  # noqa: F401
from test_desk_ui_026 import B, desk_chat, page, wait  # noqa: F401
from test_web_ui import _browser, served  # noqa: F401


# ================================================================ a new part
def new_part(page, url, name):  # noqa: F811
    page.goto(url + '/#/cad')
    page.click('.poster-choice >> text=New part')
    page.fill('.overlay input', name)
    page.click('.overlay .btn.primary')
    page.wait_for_selector('.cad-page .cad-tools')
    page.wait_for_timeout(1500)                                # the start screen came back over it after 0.4 s
    assert page.locator('.cad-page').is_visible() and page.locator('.poster-choice').count() == 0
    assert name in page.inner_text('.cad-title')


def test_a_new_part_opens_and_stays_open(page, served):  # noqa: F811
    handle, api = served
    new_part(page, handle.url, 'Bracket')
    page.click('.cad-tools >> text=Sketch')
    page.wait_for_timeout(200)
    page.goto(handle.url + '/#/cad')                           # back, and the start screen is there again
    page.wait_for_selector('.home-page >> text=Bracket')
    api.post(B + '/cad', {'title': 'From another device'})
    page.wait_for_selector('.home-page >> text=From another device')
    assert not page.errors, page.errors


def test_a_part_opens_in_a_window_without_3d_graphics(served):  # noqa: F811
    handle, api = served
    pw, usual = _browser()                                     # (skips when there is no browser here)
    usual.close()
    b = pw.chromium.launch(args=['--disable-gpu', '--disable-3d-apis'])
    try:
        ctx = b.new_context(viewport={'width': 1300, 'height': 850})
        ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
        p = ctx.new_page()
        p.set_default_timeout(20000)
        errors = []
        p.on('pageerror', lambda e: errors.append(str(e)))
        new_part(p, handle.url, 'No graphics')
        assert 'no 3D graphics' in p.inner_text('.cad-flat')
        assert not errors, errors
    finally:
        b.close()
        pw.stop()


# ================================================================ Mona draws
CAT = '''<g stroke="black" stroke-width="4" fill="none"><path d="M60 120 L70 40 L120 80 Q150 70 180 80 L230 40 L240 120 C260 200 200 260 150 260 S40 200 60 120Z" fill="#f4a261"/>
<circle cx="110" cy="140" r="12" fill="black"/><path d="M150 182 q-15 25 -35 10 M150 182 q15 25 35 10"/><line x1="240" y1="170" x2="280" y2="160"/></g>
<text x="150" y="290" text-anchor="middle" font-size="22" fill="blue">A cat</text>'''


def test_mona_draws_on_the_board(hub):  # noqa: F811
    handle, api = hub
    chat = api.post(B + '/chats', {'title': 'Drawings', 'backend': 'fake'})['id']
    # no board is open: she starts one, beside the chat
    answer = tool(api, 'board_draw', {'svg': CAT}, chat)
    desk = api.get(f'{B}/chats/{chat}')['desk']
    assert desk['open'] and desk['tabs'][0]['kind'] == 'board'
    name = desk['tabs'][0]['ref']
    items = api.get(f'{B}/boards/{name.replace(" ", "%20")}')['data']['items']
    assert [i['type'] for i in items] == ['pen', 'ellipse', 'pen', 'pen', 'line', 'text'] and all(i['by'] == 'mona' and i['id'] for i in items)
    assert items[0]['fill'] == '#f4a261' and items[0]['color'] == 'auto' and items[5]['color'] == 'blue' and items[5]['text'] == 'A cat'
    assert items[0]['pts'][:2] == items[0]['pts'][-3:-1]        # closed
    from PIL import Image
    pic = Image.open(io.BytesIO(__import__('base64').b64decode(answer[1]['data'])))
    assert max(pic.size) <= 1600 and len(pic.convert('RGB').getcolors(1 << 20)) > 3
    # the next drawing goes below; an annotation goes exactly where it is said
    tool(api, 'board_draw', {'svg': '<rect width="50" height="20" stroke="red"/>'}, chat)
    tool(api, 'board_draw', {'svg': '<line x1="5" y1="6" x2="70" y2="80" stroke="green" marker-end="url(#a)"/>', 'exact': True}, chat)
    got = api.get(f'{B}/boards/{name.replace(" ", "%20")}')['data']['items']
    assert got[6]['y1'] > max(items[0]['pts'][1::3]) and (got[7]['type'], got[7]['x1'], got[7]['y2']) == ('arrow', 5, 80)
    read = said(tool(api, 'board_read', {}, chat))
    assert 'x from' in read and got[7]['g'] in read
    # she takes her own away; what the user drew stays
    mine = {'id': 'u1', 'type': 'pen', 'tool': 'pen', 'color': 'auto', 'size': 2, 'pts': [0, 0, .5, 9, 9, .5]}
    api.call('PUT', f'{B}/boards/{name.replace(" ", "%20")}', {'data': {'items': got + [mine]}})
    tool(api, 'board_draw', {'erase': got[7]['g']}, chat)
    tool(api, 'board_draw', {'erase': 'mine'}, chat)
    assert api.get(f'{B}/boards/{name.replace(" ", "%20")}')['data']['items'] == [mine]
    assert 'nothing to draw' in tool(api, 'board_draw', {'svg': '<svg></svg>'}, chat, error=True)
    assert 'cannot be read' in tool(api, 'board_draw', {'svg': '<path d="M0'}, chat, error=True)
    assert 'DOCTYPE' in tool(api, 'board_draw', {'svg': '<!DOCTYPE x [<!ENTITY a "b">]><svg/>'}, chat, error=True)
    other = said(tool(api, 'board_draw', {'svg': '<circle r="5"/>', 'new': 'Plan B'}, chat))
    assert 'Plan B' in other and 'board_draw' in handle.engine.desk.instructions(api.get(f'{B}/chats/{chat}'))


def test_paths_and_transforms_become_strokes():
    from agent_hub.engine import boardsvg as b
    sq = b.items_of('<path d="M0 0h10v10h-10z" stroke="red"/>')[0]
    assert (min(sq['pts'][0::3]), max(sq['pts'][0::3]), max(sq['pts'][1::3])) == (0, 10, 10)
    arc = b.items_of('<path d="M0 0a5 5 0 0110 0" stroke="red"/>')[0]['pts']      # flags without spaces
    assert arc[-3:-1] == [10, 0] and min(arc[1::3]) == pytest.approx(-5, abs=.2)
    turned = b.items_of('<g transform="translate(100 0) rotate(90)"><path d="M0 0L10 0" stroke="red"/></g>')[0]['pts']
    assert turned[:2] == [100, 0] and turned[-3:-1] == [100, 10]
    two = b.items_of('<text x="0" y="20">one<tspan x="0" dy="1.2em">two</tspan></text>')
    assert [t['text'] for t in two] == ['one', 'two'] and two[1]['y'] > two[0]['y']
    assert b.color('white') == 'paper' and b.color('#000') == 'auto' and b.color('none') == '' and b.color('#ff69b4') == '#ff69b4'
    assert b.items_of('<circle r="9"/>')[0].get('fill') is None                      # nothing said: a line, not a black area


def test_her_drawing_appears_live_and_can_be_undone(page, served):  # noqa: F811
    handle, api = served
    name = api.post(B + '/boards', {'title': 'Live'})['board']
    chat = desk_chat(api, ('board', name, name))
    page.goto(f'{handle.url}/#/chat/{chat}')
    page.wait_for_selector('.board-tools')
    dark = "() => { const c = document.querySelector('.board-canvas'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let n = 0; for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 200) n++; return n; }"
    before = page.evaluate(dark)
    api.post(B + '/desk/tool', {'chat': chat, 'tool': 'board_draw', 'args': {'svg': CAT}})
    page.wait_for_function(f'(b) => ({dark})() > b + 4000', arg=before)
    page.wait_for_timeout(1500)
    page.click('.board-tools [aria-label^="Undo"]')
    wait(lambda: api.get(f'{B}/boards/{name}')['data']['items'] == [])
    page.click('.board-tools [aria-label^="Redo"]')
    wait(lambda: len(api.get(f'{B}/boards/{name}')['data']['items']) == 6)
    assert not page.errors, page.errors


# ================================================================ the pencil (as the browser reports one)
class Glass:
    """A tablet's glass: a pencil and fingers at the same time."""

    def __init__(self, page):  # noqa: F811
        self.cdp = page.context.new_cdp_session(page)
        self.cdp.send('Emulation.setTouchEmulationEnabled', {'enabled': True, 'maxTouchPoints': 5})
        self.page = page

    def pen(self, kind, x, y, force=0.6):
        self.cdp.send('Input.dispatchMouseEvent', {'type': {'down': 'mousePressed', 'move': 'mouseMoved', 'up': 'mouseReleased'}[kind], 'x': x, 'y': y, 'pointerType': 'pen', 'force': force,
                                                   'button': 'left', 'buttons': 0 if kind == 'up' else 1, 'clickCount': 1})

    def stroke(self, *pts, between=None):
        self.pen('down', *pts[0])
        for i, (a, b) in enumerate(zip(pts, pts[1:])):
            for k in range(1, 9):
                self.pen('move', a[0] + (b[0] - a[0]) * k / 8, a[1] + (b[1] - a[1]) * k / 8, 0.2 + 0.08 * k)
            if between and i == 0:
                between()
        self.pen('up', *pts[-1], 0)

    def touch(self, kind, *pts):
        self.cdp.send('Input.dispatchTouchEvent', {'type': {'down': 'touchStart', 'move': 'touchMove', 'up': 'touchEnd'}[kind], 'touchPoints': [{'x': x, 'y': y, 'id': i} for i, (x, y) in enumerate(pts)]})


def test_the_pencil_draws_on_the_board_while_the_hand_rests(page, served):  # noqa: F811
    handle, api = served
    name = api.post(B + '/boards', {'title': 'Pencil'})['board']
    page.goto(f'{handle.url}/#/boards/{name}')
    page.wait_for_selector('.board-tools')
    r = page.locator('.board-canvas').bounding_box()
    x, y, g = r['x'], r['y'], Glass(page)
    items = lambda: api.get(f'{B}/boards/{name}')['data']['items']      # noqa: E731
    # the palm lands first, a second spot of it comes while the pencil draws
    g.touch('down', (x + 500, y + 450))
    g.stroke((x + 200, y + 200), (x + 320, y + 240), (x + 400, y + 200), between=lambda: g.touch('down', (x + 500, y + 450), (x + 540, y + 480)))
    g.touch('up')
    got = wait(items)
    assert len(got) == 1 and got[0]['type'] == 'pen', got
    press = got[0]['pts'][2::3]
    assert max(press) > min(press) + 0.2                                  # the pressure of the pencil
    xs = got[0]['pts'][0::3]
    assert max(xs) - min(xs) > 150                                        # the whole stroke, not cut by the palm
    # from now on a finger moves the sheet and draws nothing
    g.touch('down', (x + 300, y + 400))
    for k in range(1, 8):
        g.touch('move', (x + 300 + 12 * k, y + 400))
    g.touch('up')
    g.stroke((x + 200, y + 350), (x + 260, y + 350))
    assert len(wait(lambda: items() if len(items()) > 1 else None)) == 2
    second = items()[1]['pts']
    assert second[0] < got[0]['pts'][0] - 50                              # (the sheet had moved to the right)
    # the pencil writes a text: the field opens when it is lifted
    page.click('.board-tools [aria-label^="Text"]')
    g.stroke((x + 420, y + 120), (x + 421, y + 120))
    page.wait_for_selector('.board-text:focus')
    page.keyboard.type('M3', delay=5)
    page.keyboard.press('Escape')
    wait(lambda: any(i.get('text') == 'M3' for i in items()))
    assert not page.errors, page.errors


def test_the_pencil_draws_in_a_sketch_of_a_part(page, served):  # noqa: F811
    handle, api = served
    api.post(B + '/cad', {'title': 'Plate'})
    page.goto(f'{handle.url}/#/cad/Plate')
    page.wait_for_selector('.cad-tools')
    page.click('.cad-tools >> text=Sketch')
    if page.locator('.menu button, .overlay button').count():             # on which plane
        page.locator('.menu button, .overlay button').first.click()
    page.wait_for_selector('.cad-sketch-layer')
    page.wait_for_timeout(700)
    r = page.locator('.cad-sketch-layer').bounding_box()
    cx, cy, g = r['x'] + r['width'] / 2, r['y'] + r['height'] / 2, Glass(page)
    model = lambda: next(f for f in api.get(f'{B}/cad/model?project=Plate')['model']['features'] if f['type'] == 'sketch')['entities']      # noqa: E731
    drawn = lambda kind: page.locator('.sk-ent:not(.draft)').count()      # noqa: E731, ARG005
    # a line in one stroke, the hand on the glass
    g.touch('down', (cx + 200, cy + 180))
    g.stroke((cx - 180, cy - 100), (cx - 40, cy - 100), between=lambda: g.touch('down', (cx + 200, cy + 180), (cx + 230, cy + 190)))
    g.touch('up')
    # a second stroke elsewhere is a line of its own, not joined to the first
    g.stroke((cx - 180, cy + 60), (cx - 40, cy + 60))
    page.click('.cad-sketch-status >> text=Stop the line')
    page.click('.cad-sketch-tools [aria-label^="Rectangle"]')
    g.stroke((cx + 40, cy - 100), (cx + 160, cy - 20))
    page.click('.cad-sketch-tools [aria-label^="Circle"]')
    g.stroke((cx + 60, cy + 80), (cx + 100, cy + 80))
    # a finger moves the view: nothing is drawn
    n = drawn('')
    g.touch('down', (cx, cy + 150))
    for k in range(1, 8):
        g.touch('move', (cx + 8 * k, cy + 150))
    g.touch('up')
    assert drawn('') == n
    page.click('.cad-sketch-tools >> text=Done')
    kinds = [e['type'] for e in wait(lambda: model() if len(model()) >= 4 else None)]
    assert kinds == ['line', 'line', 'rect', 'circle'], model()
    a, b = model()[:2]
    assert abs(a['from'][1] - b['from'][1]) > 1 and abs(b['from'][1] - b['to'][1]) < 1e-6
    assert not page.errors, page.errors


# ================================================================ the slicer
def appimage(folder: Path, broken: bool = False) -> Path:
    """A pretend download: it unpacks itself like the real one."""
    tree = fake_slicer(folder / 'tree').parent.parent
    (tree / 'AppRun').write_text('#!/bin/sh\nexec "$(dirname "$0")/bin/orca-slicer" "$@"\n')
    (tree / 'AppRun').chmod(0o755)
    if broken:
        import shutil
        shutil.rmtree(tree / 'resources')
    f = folder / 'OrcaSlicer_x.AppImage'
    f.write_text(f'#!/bin/sh\n[ "$1" = --appimage-extract ] && cp -r "{tree}" squashfs-root\n')
    return f


def test_an_installed_slicer_was_tried_and_a_useless_one_is_said(tmp_path, monkeypatch):
    from agent_hub.printing3d import slicer
    monkeypatch.setattr(slicer, 'cannot_run', lambda: '')
    root = tmp_path / 'root'
    good = slicer.Install(root, str(appimage(tmp_path / 'a')), wait=True)
    assert good.public()['state'] == 'done', good.error
    assert slicer.find(root) and slicer.self_test(slicer.find(root))['layers']
    # a later version that hides its presets: said, and the one that works stays
    bad = slicer.Install(root, str(appimage(tmp_path / 'b', True)), wait=True)
    assert bad.state == 'failed' and 'cannot read' in bad.error and slicer.find(root)
    assert sorted(p.name for p in root.iterdir()) == ['squashfs-root', 'version.txt']
    monkeypatch.setattr(slicer, 'cannot_run', lambda: 'this Linux is too old')
    assert slicer.Install(root, wait=True).error == 'this Linux is too old'


def test_the_button_says_what_happened(page, served, monkeypatch, tmp_path):  # noqa: F811
    from agent_hub.printing3d import slicer
    handle, api = served
    real, src = slicer.find, str(appimage(tmp_path))
    monkeypatch.setattr(slicer, 'find', lambda root=None, chosen='': (real(root, chosen) if (root and (Path(root) / 'squashfs-root').is_dir()) or chosen else None))
    monkeypatch.setattr(slicer, 'cannot_run', lambda: '')
    monkeypatch.setattr(slicer.Install, '_download', lambda self, target: (_ for _ in ()).throw(slicer.SliceError('the download did not work')))
    page.goto(handle.url + '/#/workshop/printers')
    page.click('.slicer-box >> text=Install the slicer')
    page.wait_for_selector('.slicer-box [role=alert] >> text=the download did not work')
    monkeypatch.setattr(slicer.Install, '_download', lambda self, target: target.write_bytes(Path(src).read_bytes()))
    page.click('.slicer-box >> text=Try again')
    page.wait_for_selector('.slicer-box >> text=The slicer is ready')
    assert not page.errors, page.errors


def test_the_slicer_from_the_command_line(tmp_path):
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).parent.parent / 'src'), AGENT_HUB_DATA=str(tmp_path), PATH='/usr/bin:/bin', HOME=str(tmp_path))
    r = subprocess.run([sys.executable, '-m', 'agent_hub', 'slicer', 'status', '--to', str(tmp_path / 'x')], capture_output=True, text=True, env=env)
    assert r.returncode in (0, 1) and ('no slicer' in r.stdout or 'Slicer:' in r.stdout), r.stderr


def test_a_part_whose_bytes_look_like_text_is_still_read(tmp_path):
    from agent_hub.printing3d import slicer
    slicer.cube(tmp_path / 'text.stl', 10, 8)
    slicer.cube(tmp_path / 'plain.stl', 20, 4)
    assert slicer.readable(tmp_path / 'plain.stl', tmp_path, 0) == str((tmp_path / 'plain.stl').resolve())
    fixed = Path(slicer.readable(tmp_path / 'text.stl', tmp_path, 1)).read_bytes()
    was = (tmp_path / 'text.stl').read_bytes()
    assert max(was[80:208]) < 128 <= max(fixed[80:208]) and fixed[96:] == was[96:] and len(fixed) == len(was)


def test_monas_own_places_on_the_plate():
    from agent_hub.printing3d import slicer
    bed = {'printable_area': ['0x0', '256x0', '256x256', '0x256'], 'bed_exclude_area': ['0x0', '18x0', '18x28', '0x28']}
    for size, n, tower in (((40, 20), 1, (45, 40)), ((40, 20), 6, (45, 40)), ((200, 120), 1, (45, 60)), ((60, 60), 4, (50, 50))):
        spots, at = slicer.layout(bed, size, n, tower, 7)
        boxes = [(x, y, x + size[0], y + size[1]) for x, y in spots] + [(at[0], at[1], at[0] + tower[0], at[1] + tower[1]), (0, 0, 18, 28)]
        assert len(spots) == n
        for i, a in enumerate(boxes):
            assert a[0] >= 0 and a[1] >= 0 and a[2] <= 256 and a[3] <= 256
            for b in boxes[i + 1:]:
                assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1], (size, n, a, b)
    with pytest.raises(slicer.SliceError, match='do not fit'):
        slicer.layout(bed, (240, 240), 1, (45, 40), 7)


def test_presets_build_on_the_shared_library(tmp_path):
    from agent_hub.printing3d.slicer import Presets
    b, lib = tmp_path / 'BBL' / 'filament', tmp_path / 'OrcaFilamentLibrary' / 'filament' / 'x'
    b.mkdir(parents=True)
    lib.mkdir(parents=True)
    (lib / 'base.json').write_text(json.dumps({'name': 'X @base', 'filament_type': ['PCTG']}))
    (b / 'a.json').write_text(json.dumps({'name': 'X @P', 'inherits': 'X @base', 'instantiation': 'true', 'compatible_printers': ['P']}))
    (b / 'lost.json').write_text(json.dumps({'name': 'Lost', 'inherits': 'nowhere', 'instantiation': 'true', 'compatible_printers': ['P']}))
    p = Presets(tmp_path / 'BBL')
    assert p.full('filament', 'X @P')['filament_type'] == ['PCTG'] and p.filament('P', 'PCTG') == 'X @P'


def test_an_update_after_a_new_image_makes_its_environment_again(tmp_path, monkeypatch):
    from agent_hub.engine import selfupdate as su
    venv = tmp_path / 'venv'
    (venv / 'bin').mkdir(parents=True)
    (venv / 'bin' / 'python').symlink_to(sys.executable)
    (venv / 'lib' / 'python3.1' / 'site-packages' / 'pip').mkdir(parents=True)
    assert not su.runtime_fits(venv)
    (venv / 'lib' / f'python{sys.version_info[0]}.{sys.version_info[1]}' / 'site-packages' / 'pip').mkdir(parents=True)
    assert su.runtime_fits(venv)


# ================================================================ what happened before a page was opened
def test_a_page_that_opens_does_not_repeat_old_events(page, served):  # noqa: F811
    handle, api = served
    page.goto(handle.url + '/#/cad')
    page.wait_for_selector('.poster-choice')
    handle.engine.notify('print', 'P1S is paused', 'Cable clip')
    page.wait_for_selector('.toast >> text=P1S is paused')
    page.goto('about:blank')
    page.goto(handle.url + '/#/cad')
    page.wait_for_selector('.poster-choice')
    page.wait_for_timeout(1200)
    assert page.locator('.toast').count() == 0
    handle.engine.notify('print', 'Now', 'new')                   # and what comes later still arrives
    page.wait_for_selector('.toast >> text=Now')


def test_the_installer_run_again_keeps_port_and_address(tmp_path):
    root = Path(__file__).parent.parent
    text = (root / 'packaging' / 'install.sh').read_text()
    assert 'docker-compose.yml.before' in text and 'slicer install' in text
    assert subprocess.run(['bash', '-n', str(root / 'packaging' / 'install.sh')]).returncode == 0
    b = tmp_path / 'bin'
    srv = tmp_path / 'srv'
    b.mkdir(), srv.mkdir()
    (b / 'docker').write_text(f'#!/bin/bash\ncase "$*" in "ps -a"*) echo {srv};; "compose ps"*) echo abc;; esac\n')
    (b / 'curl').write_text(f'''#!/bin/bash
while [ $# -gt 0 ]; do [ "$1" = -o ] && o=$2; shift; done
if [ "$o" = docker-compose.yml ]; then cp "{root}/packaging/docker-compose.yml" "$o"; elif [ -n "$o" ]; then sha256sum docker-compose.yml > "$o"; fi
''')
    (b / 'id').write_text('#!/bin/bash\necho 0\n')
    (b / 'tailscale').write_text('#!/bin/bash\nexit 1\n')
    for f in b.iterdir():
        f.chmod(0o755)
    if not all(__import__('shutil').which(x) for x in ('git', 'python3', 'ss')):
        pytest.skip('the installer would install packages here')
    (srv / 'docker-compose.yml').write_text('      AGENT_HUB_SERVE_HOSTS: "server.example"   # mine\n      - "127.0.0.1:8770:8765"   # mine\n')
    r = subprocess.run(['bash', str(root / 'packaging' / 'install.sh'), '--docker', '--no-pair', '--no-serve'], capture_output=True, text=True, env=dict(os.environ, PATH=f'{b}:{os.environ["PATH"]}'), timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    new = (srv / 'docker-compose.yml').read_text()
    assert '"127.0.0.1:8770:8765"' in new and 'AGENT_HUB_SERVE_HOSTS: "server.example"' in new and not (srv / 'compose.override.yaml').exists()
