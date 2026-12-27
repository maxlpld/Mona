"""Planetary stacking (0.30): from a video of a planet (or of the Moon, the Sun) to one sharp picture.

Works whether the telescope tracked or not: the planet may drift, jump, or cross the whole field. Steps:

1. **Find the planet in every frame** (``tracker.py``) — the round object that stands out, followed from frame to frame.
   Frames where it is cut by the edge or missing are left out.
2. **Rank the frames** by sharpness (moments of good seeing) and keep the best ones.
3. **Align**: a reference is made from the very best frames; every kept frame is aligned to it as a whole, then —
   *multi-point* — piece by piece on a grid of small boxes, which undoes the local wobble of the air.
4. **Stack**: each part of the picture takes most from the frames that are sharpest *there*.
5. **Colours**: red and blue are aligned on green (the atmosphere spreads colours apart near the horizon).

The result is the stack itself (smooth, not sharpened yet): Astrophoto's *Detail* step sharpens it by scale, with
sliders, without changing it. Reads SER files, videos (AVI, MP4, MOV, MKV … through ffmpeg) and folders of pictures.
numpy only; no compiled library.

    python -m agent_hub.astro.planetary jupiter.ser                 # → jupiter_stack.tif and jupiter_report.json
    python -m agent_hub.astro.planetary night/ --keep 15 --sharpen   # every video of the folder, each on its own
    mona-stack --help
"""
from __future__ import annotations

import argparse
import json
import math
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

import numpy as np

VIDEOS = ('.ser', '.avi', '.mp4', '.mov', '.mkv', '.m4v', '.webm', '.mpg', '.mpeg', '.wmv')
PICTURES = ('.png', '.tif', '.tiff', '.jpg', '.jpeg', '.fits', '.fit', '.fts', '.bmp')
F32 = np.float32


class StackError(ValueError):
    pass


class Cancelled(RuntimeError):
    pass


@dataclass
class Options:
    keep: float = 25.0            # % of the frames with the planet that are stacked (the sharpest)
    max_frames: int = 0           # read at most this many frames (0: all)
    step: int = 1                 # read one frame out of this many
    local: bool = True            # multi-point alignment (undo the local wobble of the air)
    box: int = 0                  # size of an alignment box in pixels (0: from the planet's size)
    local_weights: bool = True    # each part of the picture takes most from the frames sharpest there
    weight_power: float = 1.5     # how strongly the sharpest frames win, per part
    rgb_align: bool = True        # align red and blue on green
    threshold: float = 0.35       # where the planet's edge is, between the sky (0) and its brightest part (1)
    margin: float = 1.45          # the picture around the planet, as a multiple of its diameter
    quality_blur: float = 1.0     # smoothing before measuring sharpness (ignore noise)
    debayer: str = 'auto'         # auto (from the file), none, RGGB, BGGR, GRBG, GBRG
    sharpen: list = field(default_factory=lambda: [1.8, 1.45, 1.15, 1.0])    # detail by scale, for --sharpen / the editor

    @classmethod
    def make(cls, d: dict | None) -> 'Options':
        o = cls()
        for f in fields(cls):
            if d and f.name in d and d[f.name] is not None:
                v = d[f.name]
                try:
                    if f.name == 'sharpen':
                        v = [float(x) for x in (v if isinstance(v, (list, tuple)) else str(v).split(','))][:6]
                    elif isinstance(getattr(o, f.name), bool):
                        v = v if isinstance(v, bool) else str(v).lower() in ('1', 'true', 'yes', 'on')
                    elif isinstance(getattr(o, f.name), int):
                        v = int(float(v))
                    elif isinstance(getattr(o, f.name), float):
                        v = float(v)
                    else:
                        v = str(v)
                except (TypeError, ValueError):
                    continue
                setattr(o, f.name, v)
        o.keep = min(100.0, max(0.5, o.keep))
        o.step = max(1, o.step)
        o.box = 0 if o.box <= 0 else int(min(256, max(16, o.box)) // 2 * 2)
        o.threshold = min(0.9, max(0.05, o.threshold))
        o.margin = min(4.0, max(1.1, o.margin))
        o.weight_power = min(6.0, max(0.0, o.weight_power))
        o.quality_blur = min(4.0, max(0.0, o.quality_blur))
        if o.debayer.upper() in ('RGGB', 'BGGR', 'GRBG', 'GBRG'):
            o.debayer = o.debayer.upper()
        elif o.debayer not in ('auto', 'none'):
            o.debayer = 'auto'
        return o


# ================================================================ reading frames
def _ser(path: Path):
    with open(path, 'rb') as f:
        head = f.read(178)
    if len(head) < 178 or not head.startswith(b'LUCAM-RECORDER'):
        raise StackError('this is not a SER file')
    _lu, colour, _le, w, h, depth, count = struct.unpack('<iiiiiii', head[14:42])
    planes = 3 if colour in (100, 101) else 1
    nbytes = 1 if depth <= 8 else 2
    size = w * h * planes * nbytes
    avail = (path.stat().st_size - 178) // max(1, size)
    count = min(count, avail) if count > 0 else avail
    bayer = {8: 'RGGB', 9: 'GRBG', 10: 'GBRG', 11: 'BGGR'}.get(colour, '')
    scale = float((1 << depth) - 1) if depth > 8 else 255.0
    mm = np.memmap(path, dtype=np.uint8 if nbytes == 1 else '<u2', mode='r', offset=178, shape=(count, h, w, planes) if planes == 3 else (count, h, w))

    def frame(i):
        a = np.asarray(mm[i], dtype=F32) / scale
        if planes == 3 and colour == 101:
            a = a[..., ::-1]
        return a
    return {'count': count, 'width': w, 'height': h, 'bayer': bayer, 'frame': frame, 'bits': depth, 'raw': mm, 'scale': scale, 'swap': colour == 101}


def _ffprobe(path: Path) -> dict:
    exe = shutil.which('ffprobe')
    if not exe:
        raise StackError('reading videos needs ffmpeg on the computer that runs Mona (SER files and pictures work without it)')
    r = subprocess.run([exe, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height,pix_fmt,nb_frames,r_frame_rate:stream_side_data=rotation:stream_tags=rotate:format=duration',
                        '-of', 'json', str(path)], capture_output=True, text=True, timeout=60)
    try:
        info = json.loads(r.stdout or '{}')
        s = info['streams'][0]
    except (ValueError, KeyError, IndexError) as exc:
        raise StackError('this video cannot be read: ' + (r.stderr.strip()[-200:] or 'no picture in it')) from exc
    count = int(s.get('nb_frames') or 0)
    if not count:
        try:
            num, den = (s.get('r_frame_rate') or '0/1').split('/')
            count = int(float(info.get('format', {}).get('duration') or 0) * float(num) / max(1.0, float(den)))
        except (ValueError, ZeroDivisionError):
            count = 0
    try:
        num, den = (s.get('r_frame_rate') or '0/1').split('/')
        fps = float(num) / max(1.0, float(den))
    except ValueError:
        fps = 0.0
    # 0.30.1: a phone held upright says so in the file, and ffmpeg turns the pictures: their sides are swapped
    turn = next((d['rotation'] for d in s.get('side_data_list', []) if 'rotation' in d), (s.get('tags') or {}).get('rotate', 0))
    w, h = int(s['width']), int(s['height'])
    if round(float(turn or 0)) % 180:
        w, h = h, w
    return {'width': w, 'height': h, 'pix_fmt': s.get('pix_fmt', ''), 'count': count, 'fps': fps}


def open_source(path, debayer: str = 'auto'):
    """A video, SER file or folder of pictures → its ``Reader`` (0.30.1: agent_hub.astro.tracker)."""
    from .tracker import Reader
    return Reader(path, debayer)


def debayer(raw: np.ndarray, pattern: str) -> np.ndarray:
    """A colour sensor's frame (one value per pixel) → RGB, each missing colour the mean of its neighbours."""
    h, w = raw.shape
    p = np.pad(raw, 1, mode='reflect')
    def at(dy, dx):
        return p[1 + dy:1 + dy + h, 1 + dx:1 + dx + w]
    cross = (at(-1, 0) + at(1, 0) + at(0, -1) + at(0, 1)) / 4
    diag = (at(-1, -1) + at(-1, 1) + at(1, -1) + at(1, 1)) / 4
    horiz, vert = (at(0, -1) + at(0, 1)) / 2, (at(-1, 0) + at(1, 0)) / 2
    yy, xx = np.mgrid[0:h, 0:w]
    place = {c: [] for c in 'RGB'}
    for (py, px), c in zip([(0, 0), (0, 1), (1, 0), (1, 1)], pattern):
        place[c].append((py, px))
    out = np.empty((h, w, 3), F32)
    gmask = np.zeros((h, w), bool)
    for gy, gx in place['G']:
        gmask |= (yy % 2 == gy) & (xx % 2 == gx)
    out[..., 1] = np.where(gmask, raw, cross)
    for ch, idx in (('R', 0), ('B', 2)):
        cy, cx = place[ch][0]
        same = (yy % 2 == cy) & (xx % 2 == cx)
        opp = (yy % 2 != cy) & (xx % 2 != cx)
        row = (yy % 2 == cy) & (xx % 2 != cx)                        # on its row: left and right
        out[..., idx] = np.where(same, raw, np.where(opp, diag, np.where(row, horiz, vert)))
    return out


def as_rgb(a: np.ndarray, bayer: str) -> np.ndarray:
    if a.ndim == 2:
        return debayer(a, bayer) if bayer else np.repeat(a[..., None], 3, axis=2)
    return a


# ================================================================ small tools
def lum(a: np.ndarray) -> np.ndarray:
    return a if a.ndim == 2 else (0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]).astype(F32)


def blur(a: np.ndarray, sigma: float) -> np.ndarray:
    from .process import blur as b
    return b(a.astype(F32), sigma)


def shrink(a: np.ndarray, k: int) -> np.ndarray:
    if k <= 1:
        return a
    h, w = a.shape[0] // k * k, a.shape[1] // k * k
    return a[:h, :w].reshape(h // k, k, w // k, k).mean(axis=(1, 3))


def hann(n: int) -> np.ndarray:
    w = np.hanning(n).astype(F32)
    return np.outer(w, w)


def correlate(ref_f: np.ndarray, img: np.ndarray, win: np.ndarray, limit: float | None = None) -> tuple[float, float, float]:
    """Phase correlation: the shift (dy, dx) that moves ``img`` onto the reference (its spectrum ``ref_f``), to a
    fraction of a pixel, and how clear the match was (0..1)."""
    f = np.fft.rfft2((img - img.mean()) * win)
    cp = ref_f * np.conj(f)
    cp /= np.abs(cp) + 1e-9
    r = np.fft.irfft2(cp, s=img.shape)
    return _peak(r, limit)


def align(ref_f: np.ndarray, L: np.ndarray, win: np.ndarray, limit: float, grid) -> tuple[float, float]:
    """The shift of a whole frame, then once more on the moved frame for the last fraction of a pixel."""
    dy, dx, _ = correlate(ref_f, L, win, limit)
    yy, xx = grid
    ey, ex, _ = correlate(ref_f, sample(L, yy - dy, xx - dx), win, 3)
    return dy + ey, dx + ex


def _peak(r: np.ndarray, limit=None):
    h, w = r.shape
    if limit:
        lim = int(limit)
        mask = np.ones_like(r, bool)
        mask[lim + 1:h - lim, :] = False
        mask[:, lim + 1:w - lim] = False
        r = np.where(mask, r, -1.0)
    i = int(np.argmax(r))
    y, x = divmod(i, w)
    def sub(m1, c0, p1):
        d = m1 - 2 * c0 + p1
        return 0.0 if abs(d) < 1e-12 else 0.5 * (m1 - p1) / d
    dy = y + sub(r[(y - 1) % h, x], r[y, x], r[(y + 1) % h, x])
    dx = x + sub(r[y, (x - 1) % w], r[y, x], r[y, (x + 1) % w])
    if dy > h / 2:
        dy -= h
    if dx > w / 2:
        dx -= w
    return float(dy), float(dx), float(r[y, x])


def sample(a: np.ndarray, yy: np.ndarray, xx: np.ndarray) -> np.ndarray:
    """``a`` read at the (fractional) places yy, xx — bilinear, the edge repeated outside."""
    h, w = a.shape[:2]
    yy = np.clip(yy, 0, h - 1.001)
    xx = np.clip(xx, 0, w - 1.001)
    y0, x0 = yy.astype(np.int32), xx.astype(np.int32)
    fy, fx = (yy - y0).astype(F32), (xx - x0).astype(F32)
    if a.ndim == 3:
        fy, fx = fy[..., None], fx[..., None]
    top = a[y0, x0] * (1 - fx) + a[y0, x0 + 1] * fx
    bot = a[y0 + 1, x0] * (1 - fx) + a[y0 + 1, x0 + 1] * fx
    return (top * (1 - fy) + bot * fy).astype(F32)


def sharpness(L: np.ndarray, mask: np.ndarray | None, sigma: float) -> float:
    """How sharp a frame is: the strength of its fine detail (Laplacian), for its brightness."""
    b = blur(L, sigma) if sigma > 0 else L
    lap = 4 * b[1:-1, 1:-1] - b[:-2, 1:-1] - b[2:, 1:-1] - b[1:-1, :-2] - b[1:-1, 2:]
    m = mask[1:-1, 1:-1] if mask is not None else None
    v = lap[m] if m is not None and m.any() else lap
    level = float(b[1:-1, 1:-1][m].mean()) if m is not None and m.any() else float(b.mean())
    return float(v.var()) / (level * level + 1e-6)


# ================================================================ 1. finding the planet
def find(L: np.ndarray, threshold: float) -> dict | None:
    """The planet in one frame (brightness), without knowing anything of the others: centre (y, x), radius, whether the
    edge of the frame cuts it."""
    from .tracker import Finder, Reader
    rd = Reader.__new__(Reader)
    rd.scale, rd.bayer = 1.0, ''
    return Finder(rd, threshold)._search(L)


def crop(a: np.ndarray, cy: float, cx: float, size: int) -> np.ndarray:
    """A square of ``size`` around (cy, cx) (whole pixels), black outside the frame."""
    H, W = a.shape[:2]
    y0, x0 = int(round(cy)) - size // 2, int(round(cx)) - size // 2
    out = np.zeros((size, size) + a.shape[2:], F32)
    ys, xs, ye, xe = max(0, y0), max(0, x0), min(H, y0 + size), min(W, x0 + size)
    if ye > ys and xe > xs:
        out[ys - y0:ye - y0, xs - x0:xe - x0] = a[ys:ye, xs:xe]
    return out


# ================================================================ the whole stack
def scan(rd, o: Options, say=None, stop=None) -> list[dict]:
    """Where the planet is in every frame, and how sharp each frame is."""
    from .tracker import Finder
    say, stop = say or (lambda *a: None), stop or (lambda: False)
    f = Finder(rd, o.threshold, o.quality_blur)
    out = []
    total = (min(rd.count, o.max_frames * o.step) if o.max_frames else rd.count) // o.step
    for i, raw in rd.frames():
        if o.max_frames and len(out) >= o.max_frames:
            break
        if stop():
            raise Cancelled('stopped')
        if i % o.step:
            continue
        out.append(f.step(i, raw))
        if len(out) % 10 == 0:
            say('Finding the planet', len(out), total or len(out))
    return out


def usable(records: list[dict]) -> list[dict]:
    """The frames where the planet is whole and of the usual size (not a cloud, a reflection)."""
    ok = [r for r in records if r.get('q') is not None]
    if not ok:
        return []
    radius = float(np.median([r['r'] for r in ok]))
    return [r for r in ok if 0.6 * radius < r['r'] < 1.6 * radius]


def choose(records: list[dict], keep: float) -> list[dict]:
    """The sharpest ``keep`` % of the usable frames, sharpest first."""
    ok = sorted(usable(records), key=lambda r: -r['q'])
    return ok[:max(min(3, len(ok)), int(round(len(ok) * keep / 100)))]


def region_size(records: list[dict], o: Options) -> int:
    """The side of the square cut out around the planet."""
    ok = usable(records)
    if not ok:
        return 0
    size = int(math.ceil(float(np.median([r['r'] for r in ok])) * o.margin)) * 2
    size = max(32, size)
    return size + (-size % 8)


def why_nothing(found: list[dict]) -> str:
    n = len(found)
    if not n:
        return 'no frame could be read'
    cut, none = sum(1 for r in found if r.get('edge')), sum(1 for r in found if not r['found'])
    said = f'the planet was not found whole in any of the {n} frames: '
    said += ' and '.join(x for x in (f'nothing stood out in {none}' if none else '', f'it was cut by the edge in {cut}' if cut else '') if x)
    return said + '. Open the video and draw around the planet to show it.'


def stack(source, opts: Options | dict | None = None, progress=None, cancelled=None, work_dir=None, plan: dict | None = None) -> tuple[np.ndarray, dict]:
    """A video, SER file or folder of pictures → (the stacked picture, float32 (h, w, 3) from 0 to 1, a report).

    ``progress(stage, done, total)`` is called often; ``cancelled()`` returning True stops it (``Cancelled``).
    ``plan`` (0.30.1): {records, use, size} — where the planet is, the frames to stack and the side of the square, as
    checked by the user; without it Mona finds and chooses them."""
    o = opts if isinstance(opts, Options) else Options.make(opts)
    say = progress or (lambda *a: None)
    stop = cancelled or (lambda: False)
    rd = open_source(source, o.debayer)
    started = time.time()
    found = plan['records'] if plan else scan(rd, o, say, stop)
    ok = usable(found)
    if plan:
        want = set(plan['use'])
        chosen = sorted((r for r in found if r['i'] in want and r['found']), key=lambda r: -(r.get('q') or 0))
        if not chosen:
            raise StackError('no frame is chosen for the stack')
        ok = ok or chosen
    else:
        if not ok:
            raise StackError(why_nothing(found))
        chosen = choose(found, o.keep)
    radius = float(np.median([r['r'] for r in chosen]))
    size = int((plan or {}).get('size') or 0) or region_size(found, o) or int(radius * o.margin) * 2
    size = max(32, size + (-size % 8))
    inorder = sorted(chosen, key=lambda r: r['i'])
    order = {r['i']: j for j, r in enumerate(inorder)}

    # ---- the chosen frames, cut out around the planet, kept on disk (big videos fit)
    if work_dir:
        Path(work_dir).mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix='mona-stack-', dir=work_dir))
    try:
        store = np.lib.format.open_memmap(tmp / 'frames.npy', mode='w+', dtype=np.float16, shape=(len(chosen), size, size, 3))
        where = {r['i']: r for r in chosen}
        got = []
        for i, raw in rd.frames():
            if stop():
                raise Cancelled('stopped')
            r = where.get(i)
            if r is None:
                continue
            store[order[i]] = rd.crop(raw, r['y'], r['x'], size).astype(np.float16)
            got.append(order[i])
            if len(got) % 5 == 0:
                say('Cutting out the best frames', len(got), len(chosen))
            if len(got) == len(chosen):
                break
        if not got:
            raise StackError('the chosen frames could not be read')
        if len(got) < len(chosen):                                  # the end of the file is damaged
            store, inorder = store[got], [inorder[j] for j in got]
        quality = np.array([r.get('q') or 1e-6 for r in inorder])
        result, detail = _align_and_stack(store, quality, radius, o, say, stop)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    qs = [r.get('q') or 0 for r in chosen]
    report = {'source': str(source), 'name': rd.path.stem if rd.path.is_file() else rd.path.name, 'frames_read': len(found), 'frames_in_file': rd.count,
              'planet_found': sum(1 for r in found if r['found']), 'cut_by_the_edge': sum(1 for r in found if r.get('edge')),
              'usable': len(ok), 'stacked': len(inorder), 'radius_px': round(radius, 1), 'size_px': size, 'checked_by_the_user': bool(plan),
              'drift_px': round(float(np.hypot(np.ptp([r['x'] for r in ok]), np.ptp([r['y'] for r in ok]))), 1),
              'quality_best': round(max(qs), 4), 'quality_worst_kept': round(min(qs), 4),
              'quality_median_all': round(float(np.median([r.get('q') or 0 for r in ok])), 4),
              'options': asdict(o), 'seconds': round(time.time() - started, 1), **detail}
    say('Done', 1, 1)
    return result, report


def _align_and_stack(store, quality, radius, o: Options, say, stop):
    n, S = store.shape[0], store.shape[1]
    win = hann(S)
    frames = lambda i: np.asarray(store[i], dtype=F32)                # noqa: E731
    # the reference: the sharpest frames, aligned on the sharpest one, averaged
    best = np.argsort(-quality)
    k = int(min(len(best), max(3, min(50, len(best) // 5))))
    base = frames(best[0])
    base_f = np.fft.rfft2((lum(base) - lum(base).mean()) * win)
    yy, xx = np.mgrid[0:S, 0:S].astype(F32)
    acc = np.zeros((S, S, 3), F32)
    for j in best[:k]:
        f = frames(j)
        dy, dx = align(base_f, lum(f), win, S / 4, (yy, xx))
        acc += sample(f, yy - dy, xx - dx)
    ref = acc / k
    Lr = lum(ref)
    ref_f = np.fft.rfft2((Lr - Lr.mean()) * win)

    # the alignment boxes: on the planet, where there is something to see
    box = o.box or int(min(128, max(24, round(radius / 3.5))) // 2 * 2)
    aps = []
    if o.local and radius >= 14 and box < S // 2:
        bg = float(np.percentile(Lr, 5))
        top = float(np.percentile(Lr, 99.5))
        stepp = box // 2
        for cy in range(box // 2, S - box // 2 + 1, stepp):
            for cx in range(box // 2, S - box // 2 + 1, stepp):
                p = Lr[cy - box // 2:cy + box // 2, cx - box // 2:cx + box // 2]
                if p.mean() > bg + 0.2 * (top - bg) and p.std() > 0.01 * (top - bg) + 1e-4:
                    aps.append((cy, cx))
    na = len(aps)
    say('Aligning', 0, n)
    shifts = np.zeros((n, 2), F32)
    local = np.zeros((n, max(1, na), 2), F32)
    lq = np.ones((n, max(1, na)), F32)
    ok = np.zeros((n, max(1, na)), bool)
    if na:
        bw = hann(box)
        py = np.array([c[0] for c in aps])[:, None, None] + np.arange(-box // 2, box // 2)[None, :, None]
        px = np.array([c[1] for c in aps])[:, None, None] + np.arange(-box // 2, box // 2)[None, None, :]
        rp = Lr[py, px]
        rp_f = np.fft.rfft2((rp - rp.mean(axis=(1, 2), keepdims=True)) * bw)
    for i in range(n):
        if stop():
            raise Cancelled('stopped')
        f = frames(i)
        dy, dx = align(ref_f, lum(f), win, S / 4, (yy, xx))
        shifts[i] = (dy, dx)
        if na:
            Lf = lum(sample(f, yy - dy, xx - dx))
            pp = Lf[py, px]
            pf = np.fft.rfft2((pp - pp.mean(axis=(1, 2), keepdims=True)) * bw)
            cp = rp_f * np.conj(pf)
            cp /= np.abs(cp) + 1e-9
            r = np.fft.irfft2(cp, s=(box, box))
            for a in range(na):
                ly, lx, strength = _peak(r[a], box / 4)
                if strength > 0.08:
                    local[i, a] = (ly, lx)
                    ok[i, a] = True
            b = pp
            lap = 4 * b[:, 1:-1, 1:-1] - b[:, :-2, 1:-1] - b[:, 2:, 1:-1] - b[:, 1:-1, :-2] - b[:, 1:-1, 2:]
            lq[i] = lap.var(axis=(1, 2)) / (b.mean(axis=(1, 2)) ** 2 + 1e-6)
        if i % 5 == 0:
            say('Aligning', i, n)

    # ---- stacking: each frame bent onto the reference, weighted by how sharp it is in each part
    say('Stacking', 0, n)
    g = 8
    cys, cxs = np.arange(0, S + g, g, dtype=F32), np.arange(0, S + g, g, dtype=F32)
    if na:
        spread = box * 0.6
        CY, CX = np.meshgrid(cys, cxs, indexing='ij')
        apy, apx = np.array([c[0] for c in aps], F32), np.array([c[1] for c in aps], F32)
        Wt = np.exp(-(((CY.reshape(-1, 1) - apy) ** 2 + (CX.reshape(-1, 1) - apx) ** 2) / (2 * spread * spread))).astype(F32)
        far = Wt.sum(axis=1) < 1e-3                                  # outside the planet: whole-frame alignment only
        if o.local_weights:
            norm = np.percentile(lq, 90, axis=0) + 1e-9
            wq = np.clip(lq / norm, 0.02, 2.0) ** o.weight_power
        else:
            wq = np.ones_like(lq)
    acc = np.zeros((S, S, 3), np.float64)
    wsum = np.zeros((S, S, 1), np.float64)
    gq = quality / (quality.max() + 1e-12)
    for i in range(n):
        if stop():
            raise Cancelled('stopped')
        f = frames(i)
        dy, dx = shifts[i]
        if na:
            v = ok[i].astype(F32)
            den = Wt @ v + 1e-6
            fy = (Wt @ (local[i, :, 0] * v)) / den
            fx = (Wt @ (local[i, :, 1] * v)) / den
            fy[far], fx[far] = 0, 0
            fy = _up(fy.reshape(len(cys), len(cxs)), S, g)
            fx = _up(fx.reshape(len(cys), len(cxs)), S, g)
            wmap = (Wt @ wq[i]) / (Wt.sum(axis=1) + 1e-6)
            wmap[far] = float(gq[i] ** o.weight_power) if o.local_weights else 1.0
            wmap = _up(wmap.reshape(len(cys), len(cxs)), S, g)[..., None]
        else:
            fy = fx = 0
            wmap = np.full((S, S, 1), float(gq[i] ** o.weight_power) if o.local_weights else 1.0, F32)
        warped = sample(f, yy - dy - fy, xx - dx - fx)
        acc += warped * wmap
        wsum += wmap
        if i % 5 == 0:
            say('Stacking', i, n)
    out = (acc / np.maximum(wsum, 1e-9)).astype(F32)
    detail = {'alignment_boxes': na, 'box_px': box if na else 0,
              'local_moves_px': round(float(np.abs(local[ok]).mean()), 2) if na and ok.any() else 0.0}
    if o.rgb_align:
        out, rgb = align_colours(out)
        detail['colour_shift_px'] = rgb
    return np.clip(out, 0, 1), detail


def _up(c: np.ndarray, S: int, g: int) -> np.ndarray:
    ys = np.arange(S, dtype=F32) / g
    y0 = np.clip(ys.astype(int), 0, c.shape[0] - 2)
    fy = (ys - y0)[:, None]
    rows = c[y0] * (1 - fy) + c[y0 + 1] * fy
    x0 = np.clip(ys.astype(int), 0, c.shape[1] - 2)
    fx = (ys - x0)[None, :]
    return (rows[:, x0] * (1 - fx) + rows[:, x0 + 1] * fx).astype(F32)


def align_colours(a: np.ndarray) -> tuple[np.ndarray, dict]:
    """Red and blue moved onto green, to a fraction of a pixel."""
    S0, S1 = a.shape[:2]
    win = np.outer(np.hanning(S0), np.hanning(S1)).astype(F32)
    g = a[..., 1]
    g_f = np.fft.rfft2((g - g.mean()) * win)
    yy, xx = np.mgrid[0:S0, 0:S1].astype(F32)
    out = a.copy()
    moved = {}
    for c, name in ((0, 'red'), (2, 'blue')):
        dy, dx, _ = correlate(g_f, a[..., c], win, 6)
        if abs(dy) > 5 or abs(dx) > 5:
            dy = dx = 0.0
        out[..., c] = sample(a[..., c], yy - dy, xx - dx)
        moved[name] = [round(dy, 2), round(dx, 2)]
    return out, moved


def sharpen(a: np.ndarray, gains: list[float]) -> np.ndarray:
    """Detail by scale (the à trous wavelets): each gain multiplies the detail of one size (1, 2, 4, 8 … pixels)."""
    from .process import wavelets
    layers, rest = wavelets(a.astype(F32), len(gains))
    out = rest
    for g, w in zip(gains, layers):
        out = out + F32(g) * w
    return np.clip(out, 0, 1).astype(F32)


# ================================================================ several videos
def sources_in(path) -> list[Path]:
    """The videos of a folder (each stacked on its own), or the folder itself when it holds pictures."""
    p = Path(path)
    if p.is_file():
        return [p]
    vids = sorted(f for f in p.iterdir() if f.is_file() and f.suffix.lower() in VIDEOS and not f.name.startswith('.'))
    if vids:
        return vids
    if any(f.suffix.lower() in PICTURES for f in p.iterdir()):
        return [p]
    raise StackError('this folder holds no video and no pictures')


def save(result: np.ndarray, report: dict, out_dir: Path, name: str, gains: list[float] | None = None) -> list[Path]:
    from . import imageio
    out_dir.mkdir(parents=True, exist_ok=True)
    made = [out_dir / f'{name}_stack.tif']
    made[0].write_bytes(imageio.write(result, 'tif16'))
    if gains:
        made.append(out_dir / f'{name}_sharpened.png')
        made[-1].write_bytes(imageio.write(sharpen(result, gains), 'png16'))
    made.append(out_dir / f'{name}_report.json')
    made[-1].write_text(json.dumps(report, indent=1), encoding='utf8')
    return made


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog='mona-stack', description='Stack a planet video (tracked or not) into one sharp picture.')
    ap.add_argument('input', nargs='+', help='video(s), SER file(s), or folder(s): each video of a folder is stacked on its own')
    ap.add_argument('-o', '--out', help='folder for the results (default: beside each video)')
    d = Options()
    ap.add_argument('--keep', type=float, default=d.keep, help='percent of the sharpest frames to stack (default %(default)s)')
    ap.add_argument('--max-frames', type=int, default=0, help='read at most this many frames')
    ap.add_argument('--step', type=int, default=1, help='read one frame out of this many')
    ap.add_argument('--no-local', action='store_true', help='align whole frames only (no multi-point)')
    ap.add_argument('--box', type=int, default=0, help='size of the alignment boxes in pixels (default: from the planet)')
    ap.add_argument('--no-local-weights', action='store_true', help='every part of a frame counts the same')
    ap.add_argument('--weight-power', type=float, default=d.weight_power, help='how strongly the sharpest frames win (default %(default)s)')
    ap.add_argument('--no-rgb-align', action='store_true', help='do not align red and blue on green')
    ap.add_argument('--threshold', type=float, default=d.threshold, help='edge of the planet between sky (0) and its brightest part (1)')
    ap.add_argument('--margin', type=float, default=d.margin, help='picture around the planet, times its diameter (default %(default)s)')
    ap.add_argument('--debayer', default='auto', help='auto, none, RGGB, BGGR, GRBG or GBRG (a colour camera saving raw frames)')
    ap.add_argument('--together', action='store_true', help='stack every video given into one picture (only if the planet barely turned)')
    ap.add_argument('--sharpen', nargs='?', const=','.join(str(x) for x in d.sharpen), default='',
                    help='also save a sharpened PNG; gains of detail by size, e.g. 1.8,1.45,1.15,1')
    a = ap.parse_args(argv)
    opts = Options.make({'keep': a.keep, 'max_frames': a.max_frames, 'step': a.step, 'local': not a.no_local, 'box': a.box,
                         'local_weights': not a.no_local_weights, 'weight_power': a.weight_power, 'rgb_align': not a.no_rgb_align,
                         'threshold': a.threshold, 'margin': a.margin, 'debayer': a.debayer})
    gains = [float(x) for x in a.sharpen.split(',')] if a.sharpen else None

    def show(stage, done, total):
        pct = f' {100 * done // max(1, total):3d} %' if total else ''
        sys.stderr.write(f'\r  {stage:<30}{pct}')
        sys.stderr.flush()
    try:
        items = [s for i in a.input for s in sources_in(i)]
        if a.together and len(items) > 1:
            results = []
            for s in items:
                sys.stderr.write(f'{s}\n')
                results.append(stack(s, opts, show))
            out, report = combine(results)
            name = Path(items[0]).stem + '_together'
            made = save(out, report, Path(a.out or Path(items[0]).parent), name, gains)
            sys.stderr.write('\n' + '\n'.join(str(m) for m in made) + '\n')
            return 0
        for s in items:
            sys.stderr.write(f'{s}\n')
            out, report = stack(s, opts, show)
            made = save(out, report, Path(a.out or (s.parent if s.is_file() else s)), s.stem if s.is_file() else s.name, gains)
            sys.stderr.write(f"\n  {report['stacked']} of {report['frames_read']} frames stacked ({report['cut_by_the_edge']} cut by the edge), "
                             f"planet {2 * report['radius_px']:.0f} px wide, {report['seconds']} s\n")
            for m in made:
                sys.stderr.write(f'  {m}\n')
    except (StackError, Cancelled) as exc:
        sys.stderr.write(f'\n{exc}\n')
        return 1
    return 0


def combine(results: list[tuple[np.ndarray, dict]]) -> tuple[np.ndarray, dict]:
    """Several stacks of the same planet → one, aligned on the first and weighted by their number of frames."""
    S = max(r[0].shape[0] for r in results)
    padded = []
    for a, rep in results:
        p = np.zeros((S, S, 3), F32)
        o = (S - a.shape[0]) // 2
        p[o:o + a.shape[0], o:o + a.shape[1]] = a
        padded.append((p, rep))
    win = hann(S)
    base = padded[0][0]
    bf = np.fft.rfft2((lum(base) - lum(base).mean()) * win)
    yy, xx = np.mgrid[0:S, 0:S].astype(F32)
    acc, wsum = np.zeros_like(base), 0.0
    for a, rep in padded:
        dy, dx, _ = correlate(bf, lum(a), win, S / 4)
        acc += sample(a, yy - dy, xx - dx) * rep['stacked']
        wsum += rep['stacked']
    return acc / wsum, {'together': [r[1] for r in results], 'stacked': int(sum(r[1]['stacked'] for r in results)),
                        'frames_read': int(sum(r[1]['frames_read'] for r in results))}


if __name__ == '__main__':
    raise SystemExit(main())
