"""0.30.1: the stacking screen's engine — the finder is not fooled by a glow, a bright line or a rotated phone video; a
search watched live, paused, corrected with a shape or a box, continued or started again; frames taken out or put
back; exactly those are stacked."""
from __future__ import annotations

import base64
import io
import math
import shutil
import subprocess
import time

import numpy as np
import pytest

from planet_helpers import frames, planet, ser
from test_planetary_030 import B, hub, wait_job  # noqa: F401

W, H = 640, 360


def scene(n=30, extra=None, gain=0.7, size=50, noise=0.012, step=6, seed=1):
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n):
        a = np.zeros((H, W, 3), np.float32) + 0.03
        x = 120 + i * step
        a[150:150 + size, x:x + size] += planet(size) * gain
        if extra is not None:
            extra(a, i)
        out.append((np.clip(a + rng.normal(0, noise, a.shape), 0, 1) * 255).astype(np.uint8))
    return out


def glow(a, i):
    a += (np.clip((np.arange(W) - 430) / 210, 0, 1) ** 2 * 0.45)[None, :, None]


def line(a, i):
    a[:, -4:] = 0.95


def text(a, i):
    a[4:14, 4:120:8] = 1.0


def eyepiece(a, i):
    y, x = np.mgrid[0:H, 0:W]
    a += (np.hypot(y - H / 2, x - W / 2) < 230)[..., None] * 0.12


def decoy(a, i):                                                  # a much brighter thing, elsewhere
    a[280:340, 500:560] += planet(60) * 1.2


def circle(x, y, r, n=30):
    return [[x + r * math.cos(t), y + r * 0.9 * math.sin(t)] for t in np.linspace(0, 2 * math.pi, n, endpoint=False)]


@pytest.mark.parametrize('extra', [glow, line, text, eyepiece])
def test_things_at_the_edge_are_not_the_planet(tmp_path, extra):
    from agent_hub.astro import planetary as P
    f = tmp_path / 'a.ser'
    f.write_bytes(ser(scene(extra=extra)))
    rec = P.scan(P.open_source(f), P.Options())
    assert all(r['found'] and not r['edge'] for r in rec)
    assert max(math.hypot(r['x'] - (144.5 + r['i'] * 6), r['y'] - 174.5) for r in rec) < 3
    _, rep = P.stack(f, {})
    assert rep['cut_by_the_edge'] == 0 and rep['usable'] == 30


@pytest.mark.skipif(not shutil.which('ffmpeg'), reason='ffmpeg reads the videos')
def test_a_phone_video_held_upright_and_exact_frames(tmp_path):
    from agent_hub.astro.tracker import Reader
    fr = [np.ascontiguousarray(np.rot90(f)) for f in scene(24)]
    raw, mov = tmp_path / 'raw.mov', tmp_path / 'turned.mov'
    p = subprocess.Popen(['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{H}x{W}', '-r', '30', '-i', '-', '-c:v', 'libx264', '-crf', '14',
                          '-pix_fmt', 'yuv420p', str(raw)], stdin=subprocess.PIPE)
    for f in fr:
        p.stdin.write(f.tobytes())
    p.stdin.close()
    p.wait()
    r = subprocess.run(['ffmpeg', '-y', '-v', 'error', '-display_rotation', '90', '-i', str(raw), '-c', 'copy', str(mov)])
    if r.returncode:
        pytest.skip('this ffmpeg cannot write a turned video')
    rd = Reader(mov)
    assert (rd.width, rd.height) == (W, H)
    seq = {i: a.copy() for i, a in rd.frames()}
    assert len(seq) == 24 and seq[0].shape == (H, W, 3)
    for i in (17, 3, 0, 23, 10):                                  # any frame at once is that very frame
        assert np.array_equal(rd.at(i), seq[i]), i
    assert [i for i, _ in rd.frames(20)] == [20, 21, 22, 23]


def test_what_is_shown_is_followed(tmp_path):
    from agent_hub.astro.process import blur
    from agent_hub.astro.tracker import Finder, Reader
    f = tmp_path / 'a.ser'
    f.write_bytes(ser(scene(extra=decoy, gain=0.15)))
    rd = Reader(f)
    k = Finder(rd)
    assert abs(k.step(0, rd.at(0))['x'] - 529) < 5                  # alone: the bright one
    rec = k.teach(0, rd.at(0), shape=circle(147, 177, 34))
    assert abs(rec['x'] - 144.5) < 3 and rec['by'] == 'you' and k.model['kind'] == 'disc'
    assert all(abs(r['x'] - (144.5 + r['i'] * 6)) < 4 for r in (k.step(i, a) for i, a in rd.frames(1)))
    k.forget_place()                                                # from the start again: still that one
    assert abs(k.step(0, rd.at(0))['x'] - 144.5) < 4
    # a surface full of detail (the Moon close up): followed by its look
    big = blur(np.random.default_rng(0).normal(0, 1, (400, 600)).astype(np.float32), 4)
    big = (big - big.min()) / np.ptp(big)
    move = [(int(15 * np.sin(i / 5)), i) for i in range(40)]
    f.write_bytes(ser([(np.repeat(big[100 + a:300 + a, 100 + b:400 + b, None], 3, 2) * 255).astype(np.uint8) for a, b in move]))
    rd = Reader(f)
    k = Finder(rd)
    first = k.teach(0, rd.at(0), box={'x': 170, 'y': 100, 'size': 90})
    assert k.model['kind'] == 'look'
    for i, a in rd.frames(1):
        r = k.step(i, a)
        assert r['found'] and math.hypot(r['y'] - (first['y'] - move[i][0]), r['x'] - (first['x'] - move[i][1])) < 1.5


def until(api, sid, states, seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        s = api.get(f'{B}/sessions/{sid}')
        if s['state'] in states:
            return s
        time.sleep(0.05)
    raise AssertionError(s['state'])


def test_a_session_from_the_first_frame_to_the_stack(hub, tmp_path):  # noqa: F811
    from PIL import Image
    handle, api = hub
    f = tmp_path / 'jupiter.ser'
    f.write_bytes(ser(scene(40, extra=decoy, gain=0.3, step=5)))
    s = api.post(B + '/sessions', {'paths': [str(f)], 'options': {'keep': 50}})
    u = f"{B}/sessions/{s['id']}"
    assert s['state'] == 'ready' and (s['width'], s['height'], s['count']) == (W, H, 40) and s['records'] == []
    # the first frame, with what Mona sees in it; a frame is a picture of the whole field
    first = api.get(u + '/look?frame=0&width=640')
    assert first['guess'] and first['rec'][5] == 1 and Image.open(io.BytesIO(base64.b64decode(first['image']))).size == (W, H)
    assert abs(first['rec'][1] - 529) < 6                           # the wrong one
    shown = api.post(u + '/show', {'frame': 0, 'shape': circle(145, 176, 33)})
    assert abs(shown['rec'][1] - 144.5) < 3 and shown['rec'][5] == 5 and shown['again_from'] == 0
    api.post(u + '/search', {'do': 'play'})
    live = api.get(u + '/live?after=-1&width=320')
    assert live['records'] and live['image'] and live['frame'] >= 0
    done = until(api, s['id'], ('done',))
    assert len(done['records']) == 40 and all(abs(r[1] - (144.5 + r[0] * 5)) < 4 for r in done['records'])
    assert len(done['used']) == 20 and done['side'] >= 50
    # the cut-outs, then frames out and back in
    ids = done['used'][:3]
    cut = api.get(u + '/cutouts?frames=' + ','.join(map(str, ids)))['cutouts']
    assert set(cut) == {str(i) for i in ids} and Image.open(io.BytesIO(base64.b64decode(cut[str(ids[0])][0]))).size[0] > 40
    other = next(i for i in range(40) if i not in done['used'])
    got = api.call('PATCH', u, {'picks': {str(ids[0]): False, str(other): True}})
    assert ids[0] not in got['used'] and other in got['used'] and len(got['used']) == 20
    got = api.call('PATCH', u, {'picks': {str(other): None}, 'region': 120, 'options': {'keep': 25}})
    assert got['side'] == 120 and len(got['used']) in (9, 10) and ids[0] not in got['used'] and got['options']['keep'] == 25
    job = wait_job(api, api.post(u + '/stack', {'title': 'Checked'})['id'])
    assert job['state'] == 'done' and job['pictures'] == ['Checked'], job
    pic = api.get(f'{B}/Checked')
    assert pic['width'] == 120 and f"Stacked {len(got['used'])} of 40" in pic['note']
    assert [x['id'] for x in api.get(B + '/sessions')['sessions']] == [s['id']]          # still open: change and stack again
    api.call('DELETE', u)
    api.get(u, expect=404)
    assert f.exists()                                               # a video of the server is never deleted


def test_pause_correct_and_continue_or_stop(hub, tmp_path):  # noqa: F811
    handle, api = hub
    f = tmp_path / 'long.ser'
    f.write_bytes(ser(scene(150, step=3)))
    s = api.post(B + '/sessions', {'paths': [str(f)]})
    u = f"{B}/sessions/{s['id']}"
    assert s['speed'] == 1                                          # at the speed of the video: watched
    api.post(u + '/search', {'do': 'play'})
    api.get(u + '/live?after=3')
    at = api.post(u + '/search', {'do': 'pause'})
    time.sleep(0.3)
    paused = api.get(u)
    assert paused['state'] == 'paused' and paused['head'] <= at['head'] + 1 < 149
    # corrected on an earlier frame with a box: the search goes on from there, the frames before are kept
    assert api.call('PATCH', u, {'speed': 0})['speed'] == 0
    api.post(u + '/show', {'frame': 2, 'box': {'x': 151, 'y': 175, 'size': 80}})
    api.post(u + '/search', {'do': 'play'})
    done = until(api, s['id'], ('done',))
    assert [r[0] for r in done['records']] == list(range(150)) and done['records'][2][5] == 5 and done['shown'] == [2]
    api.call('PATCH', u, {'speed': 1})
    api.post(u + '/search', {'do': 'play', 'from': 0})
    api.get(u + '/live?after=5')
    stopped = api.post(u + '/search', {'do': 'stop'})
    assert stopped['state'] == 'done' and 0 < stopped['found'] < 150      # what was found is there to stack
    assert api.get(u)['used']
    api.post(u + '/search', {'do': 'dance'}, expect=400)
    api.post(u + '/show', {'frame': 0, 'shape': [[1, 1], [2, 2]]}, expect=400)


def test_two_sent_videos_one_checked_stacked_together_and_cleaned(hub, tmp_path):  # noqa: F811
    from pathlib import Path
    handle, api = hub
    ups = []
    for name, seed in (('a.ser', 1), ('a.ser', 2)):
        r = api.call('POST', f'{B}/upload?offset=0', raw=ser(scene(20, seed=seed)), headers={'Content-Type': 'application/octet-stream'})
        ups.append({'upload': r['upload'], 'name': name})
    s = api.post(B + '/sessions', {'uploads': ups})
    u = f"{B}/sessions/{s['id']}"
    assert [v['name'] for v in s['videos']] == ['a.ser', 'a 2.ser']
    api.post(u + '/search', {'video': 1, 'do': 'play'})
    end = time.time() + 30
    while api.get(u + '?video=1')['state'] != 'done' and time.time() < end:
        time.sleep(0.05)
    api.call('PATCH', u, {'together': True})
    job = wait_job(api, api.post(u + '/stack', {})['id'])            # the one not looked at is searched on the way
    assert job['state'] == 'done' and len(job['pictures']) == 1
    folder = Path(handle.engine.root) / 'cache' / 'astro' / '.studio' / s['id']
    assert folder.is_dir()
    api.call('DELETE', u)
    assert not folder.exists()
