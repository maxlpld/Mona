"""0.30: planetary stacking — a made-up planet crossing an untracked field, each frame blurred and wobbled by a different
seeing: found in every frame (not the moon), cut frames left out, the sharpest kept, aligned piece by piece and stacked;
from a SER file, a video, a folder of pictures, the command line, the Astrophoto page and Mona's tool."""
from __future__ import annotations

import json
import shutil
import subprocess
import time
import urllib.parse

import numpy as np
import pytest

from engine_helpers import Api, install_fake
from planet_helpers import frames, ser

B = '/api/v1/astro'


def error_to_truth(img, truth):
    """Mean difference to the true planet once both are lined up (and of the same brightness)."""
    from agent_hub.astro import planetary as P
    S = img.shape[0]
    T = np.zeros_like(img)
    o = (S - truth.shape[0]) // 2
    T[o:o + truth.shape[0], o:o + truth.shape[1]] = truth
    win = P.hann(S)
    tf = np.fft.rfft2((P.lum(T) - P.lum(T).mean()) * win)
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    dy, dx = P.align(tf, P.lum(img), win, S / 4, (yy, xx))
    a = P.sample(img, yy - dy, xx - dx)
    a = a * (T.mean() / max(a.mean(), 1e-6))
    inner = slice(o + 6, o + truth.shape[0] - 6)
    return float(np.abs(a - T)[inner, inner].mean())


@pytest.fixture(scope='module')
def video(tmp_path_factory):
    fr, truth, centres = frames(n=120, h=200, w=360, size=110, seed=5)
    d = tmp_path_factory.mktemp('planet')
    (d / 'jupiter.ser').write_bytes(ser(fr))
    return d, fr, truth, centres


def test_the_planet_is_found_in_each_frame_not_the_moon(video):
    from agent_hub.astro import planetary as P
    _, fr, truth, centres = video
    errs = []
    for f, c in zip(fr, centres):
        hit = P.find(P.lum(f.astype(np.float32) / 255), 0.35)
        if c is None:
            continue
        assert hit is not None and not hit['edge']
        errs.append(np.hypot(hit['y'] - c[0], hit['x'] - c[1]))
        assert 0.7 * 46 < hit['r'] < 1.3 * 46                    # the planet's size, not the moon's
    assert len(errs) > 60 and np.median(errs) < 4


def test_a_drifting_untracked_planet_is_stacked_sharper_than_any_frame(video):
    from agent_hub.astro import planetary as P
    d, fr, truth, _ = video
    out, rep = P.stack(d / 'jupiter.ser', {'keep': 30})
    assert rep['frames_read'] == 120 and rep['cut_by_the_edge'] > 10 and rep['stacked'] >= 20
    assert rep['drift_px'] > 200 and rep['alignment_boxes'] > 10
    stacked = error_to_truth(out, truth)
    plain, _ = P.stack(d / 'jupiter.ser', {'keep': 100, 'local': False, 'local_weights': False})
    assert stacked < error_to_truth(plain, truth)                # choosing the sharp frames is better than all of them
    singles = []
    for f in fr[40:80:4]:
        a = f.astype(np.float32) / 255
        hit = P.find(P.lum(a), 0.35)
        singles.append(error_to_truth(P.crop(a, hit['y'], hit['x'], out.shape[0]), truth))
    assert stacked < np.median(singles)                           # less noise than a frame
    sharp = P.sharpen(out, [1.8, 1.45, 1.15, 1.0])
    assert P.sharpness(P.lum(sharp), None, 0) > P.sharpness(P.lum(out), None, 0)


def test_options_cancel_and_plain_errors(video, tmp_path):
    from agent_hub.astro import planetary as P
    d, *_ = video
    o = P.Options.make({'keep': 500, 'box': 7, 'threshold': 'x', 'debayer': 'rggb', 'sharpen': '2,1.5', 'local': 'false'})
    assert o.keep == 100 and o.box == 16 and o.threshold == 0.35 and o.debayer == 'RGGB' and o.sharpen == [2.0, 1.5] and o.local is False
    with pytest.raises(P.Cancelled):
        P.stack(d / 'jupiter.ser', {}, cancelled=lambda: True)
    black = tmp_path / 'black.ser'
    black.write_bytes(ser([np.zeros((60, 80, 3), np.uint8)] * 5))
    with pytest.raises(P.StackError, match='not found'):
        P.stack(black, {})
    with pytest.raises(P.StackError):
        P.open_source(tmp_path / 'nothing.ser')


def test_a_raw_colour_sensor_is_turned_into_colour():
    from agent_hub.astro import planetary as P
    for pat in ('RGGB', 'BGGR', 'GRBG', 'GBRG'):
        raw = np.zeros((8, 8), np.float32)
        for (py, px), c in zip([(0, 0), (0, 1), (1, 0), (1, 1)], pat):
            raw[py::2, px::2] = {'R': 0.9, 'G': 0.5, 'B': 0.1}[c]
        assert np.allclose(P.debayer(raw, pat)[2:6, 2:6].reshape(-1, 3).mean(axis=0), [0.9, 0.5, 0.1], atol=1e-5), pat


@pytest.mark.skipif(not shutil.which('ffmpeg'), reason='ffmpeg reads the videos')
def test_a_video_and_a_folder_of_pictures_and_the_command_line(video, tmp_path):
    from agent_hub.astro import planetary as P
    _, fr, truth, _ = video
    mp4 = tmp_path / 'saturn night' / 'saturn.mp4'
    mp4.parent.mkdir()
    h, w = fr[0].shape[:2]
    p = subprocess.Popen(['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{w}x{h}', '-r', '30', '-i', '-',
                          '-c:v', 'libx264', '-crf', '12', '-pix_fmt', 'yuv444p', str(mp4)], stdin=subprocess.PIPE)
    for f in fr:
        p.stdin.write(f.tobytes())
    p.stdin.close()
    p.wait()
    out, rep = P.stack(mp4, {'keep': 30})
    assert rep['stacked'] >= 20 and error_to_truth(out, truth) < 0.06
    pics = tmp_path / 'frames'
    pics.mkdir()
    from agent_hub.astro import imageio
    for i, f in enumerate(fr[30:70]):
        (pics / f'f{i:03d}.png').write_bytes(imageio.write(f.astype(np.float32) / 255, 'png'))
    _, rep2 = P.stack(pics, {'keep': 50})
    assert rep2['frames_read'] == 40
    assert P.main([str(mp4.parent), '--keep', '20', '--sharpen', '-o', str(tmp_path / 'out')]) == 0
    made = sorted(x.name for x in (tmp_path / 'out').iterdir())
    assert made == ['saturn_report.json', 'saturn_sharpened.png', 'saturn_stack.tif']
    assert json.loads((tmp_path / 'out' / 'saturn_report.json').read_text())['stacked'] > 5


def test_the_detail_step_sharpens_by_size():
    from agent_hub.astro import process as P
    rng = np.random.default_rng(1)
    a = np.clip(0.5 + P.blur(rng.normal(0, 0.2, (80, 80, 3)).astype(np.float32), 1.5), 0, 1)
    r = P.default_recipe()
    r['detail'].update(on=True)
    same, _ = P.run(a, r, (80, 80))
    assert np.abs(same - a).max() < 1e-6                           # every gain at 1: unchanged
    r['detail'].update(l1=2.5, l2=2.0)
    more, _ = P.run(a, r, (80, 80))
    lap = lambda x: np.abs(np.diff(x, axis=0)).mean()                # noqa: E731
    assert lap(more) > 1.3 * lap(a)
    assert P.clean({'detail': {'l1': 99}})['detail']['l1'] == 5.0


# ================================================================ in Mona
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


def wait_job(api, jid, seconds=120):
    end = time.time() + seconds
    while time.time() < end:
        j = next(x for x in api.get(B + '/jobs')['jobs'] if x['id'] == jid)
        if j['state'] in ('done', 'failed', 'cancelled'):
            return j
        time.sleep(0.2)
    raise AssertionError('the stacking did not end')


def test_a_video_sent_from_a_phone_becomes_a_picture(hub, video):
    handle, api = hub
    d, *_ = video
    data = (d / 'jupiter.ser').read_bytes()
    token = ''
    for off in range(0, len(data), 3_000_000):
        token = api.call('POST', f'{B}/upload?' + urllib.parse.urlencode({'upload': token, 'offset': off}), raw=data[off:off + 3_000_000],
                         headers={'Content-Type': 'application/octet-stream'})['upload']
    job = api.post(B + '/stack', {'uploads': [{'upload': token, 'name': 'jupiter.ser'}], 'options': {'keep': 30}})
    assert job['names'] == ['jupiter.ser']
    done = wait_job(api, job['id'])
    assert done['state'] == 'done', done
    pid = done['pictures'][0]
    st = api.get(f'{B}/{urllib.parse.quote(pid)}')
    assert pid == 'jupiter' and st['recipe']['detail']['on'] and st['recipe']['detail']['l1'] == 1.8 and not st['recipe']['stretch']['on']
    assert 'Stacked' in st['note'] and 'cut by the edge' in st['note']
    from pathlib import Path
    assert (Path(api.get(B)['root']) / pid / 'stack_report.json').is_file()
    assert not list((Path(handle.engine.root) / 'cache' / 'astro' / '.stack').glob('*/jupiter.ser'))     # the sent video is not kept
    events = [e for e in handle.engine.events.since(0)[0] if e['type'] == 'astro.job']
    assert len(events) >= 2 and events[-1]['job']['state'] == 'done' and events[-1]['job']['stage'] == 'Done'


def test_a_folder_on_the_server_and_stopping(hub, video, tmp_path):
    handle, api = hub
    d, *_ = video
    folder = tmp_path / 'night'
    folder.mkdir()
    shutil.copy(d / 'jupiter.ser', folder / 'a.ser')
    shutil.copy(d / 'jupiter.ser', folder / 'b.ser')
    (folder / 'notes.txt').write_text('x')
    found = api.get(f'{B}/videos?path=' + urllib.parse.quote(str(folder)))
    assert [v['name'] for v in found['videos']] == ['a.ser', 'b.ser']
    job = api.post(B + '/stack', {'paths': [str(folder)], 'options': {'keep': 30}, 'together': True})
    done = wait_job(api, job['id'])
    assert done['state'] == 'done' and done['pictures'] == ['a together']
    job = api.post(B + '/stack', {'paths': [str(folder / 'a.ser')], 'options': {'keep': 30}})
    api.call('DELETE', f"{B}/jobs/{job['id']}")
    assert wait_job(api, job['id'])['state'] == 'cancelled'
    api.post(B + '/stack', {'paths': [str(tmp_path / 'missing.ser')]}, expect=404)


def test_mona_stacks_a_video_from_the_chat(hub, video):
    handle, api = hub
    d, *_ = video
    chat = api.post('/api/v1/chats', {'project': '', 'backend': 'fake'})
    folder = handle.engine.call(lambda: handle.engine.run_for(chat['id']).workspace(None))
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(d / 'jupiter.ser', folder / 'mars.ser')
    r = api.post('/api/v1/desk/tool', {'chat': chat['id'], 'tool': 'astro_stack', 'args': {'path': str(folder / 'mars.ser'), 'keep': 20}})
    assert 'error' not in r, r
    said = json.loads(r['content'][0]['text'])
    assert said['picture'] == 'mars' and said['stacked'] >= 10 and r['content'][-1]['type'] == 'image'
    assert [t['kind'] for t in api.get(f"/api/v1/chats/{chat['id']}")['desk']['tabs']] == ['astro']
    bad = api.post('/api/v1/desk/tool', {'chat': chat['id'], 'tool': 'astro_stack', 'args': {'path': '/etc'}})
    assert 'cannot be read' in bad['error']
