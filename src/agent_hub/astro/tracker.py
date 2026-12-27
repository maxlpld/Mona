"""Finding and following a planet through a video (0.30.1).

``Reader``  any frame of a SER file, a video or a folder of pictures, one after the other or at once by its number.
``Finder``  the planet in each frame. Without help it compares every bright object of the frame (round, contrasted, not
            stuck to the border) with its own surroundings, so a glow, a bright line or a text at the edge is not taken
            for the planet; then it follows it from frame to frame. ``teach`` tells it what to follow, from a shape drawn
            around it or a box: an object that stands out is followed by its outline, anything else (a crater, a part of
            the Moon) by its look. numpy only.
"""
from __future__ import annotations

import copy
import json
import math
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np

F32 = np.float32


# ================================================================ reading
def _run(cmd, timeout=600) -> str:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout or ''


_passthrough = None


def passthrough() -> list[str]:
    """One picture out for each picture in: a phone's uneven frame rate must not repeat or drop frames."""
    global _passthrough
    if _passthrough is None:
        m = re.search(r'version n?(\d+)\.(\d+)', _run([shutil.which('ffmpeg') or 'ffmpeg', '-version'], 20))
        old = m and (int(m[1]), int(m[2])) < (5, 1)
        _passthrough = ['-vsync', '0'] if old else ['-fps_mode', 'passthrough']
    return _passthrough


class Reader:
    """Frames as they are stored (8- or 16-bit, grey, raw sensor or colour); ``rgb`` and ``light`` turn a part of one
    into numbers from 0 to 1."""

    def __init__(self, path, debayer: str = 'auto'):
        from . import planetary as P
        self.path = Path(path)
        self.scale = 255.0
        self.bayer = ''
        self._times = None
        self._near: dict[int, np.ndarray] = {}
        p = self.path
        if p.is_dir():
            self.kind = 'pictures'
            self.files = sorted(f for f in p.iterdir() if f.suffix.lower() in P.PICTURES and not f.name.startswith('.'))
            if not self.files:
                raise P.StackError('this folder holds no video and no pictures')
            first = self._picture(0)
            self.height, self.width = first.shape[:2]
            self.count, self.scale = len(self.files), 1.0
        elif not p.is_file():
            raise P.StackError(f'there is no file {p}')
        elif p.suffix.lower() == '.ser':
            self.kind = 'ser'
            s = P._ser(p)
            self.raw, self.count, self.width, self.height = s['raw'], s['count'], s['width'], s['height']
            self.bayer, self.scale, self.swap = s['bayer'], s['scale'], s['swap']
        elif p.suffix.lower() in P.VIDEOS:
            self.kind = 'video'
            self.info = P._ffprobe(p)
            self.width, self.height, self.count = self.info['width'], self.info['height'], self.info['count']
            fmt = self.info['pix_fmt']
            grey = fmt.startswith('gray') or fmt in ('y8', 'y800')
            deep = bool(re.search(r'(10|12|14|16|48|64)(le|be)?$', fmt)) and fmt not in ('nv12', 'nv16')
            self.pix = ('gray16le' if deep else 'gray') if grey else ('rgb48le' if deep else 'rgb24')
            self.planes, self.dtype = (1 if grey else 3), np.dtype('<u2' if deep else 'u1')
            self.scale = 65535.0 if deep else 255.0
        else:
            raise P.StackError('a video (SER, AVI, MP4, MOV, MKV …) or a folder of pictures')
        if debayer == 'none':
            self.bayer = ''
        elif debayer != 'auto':
            self.bayer = debayer

    def _picture(self, i):
        from . import imageio
        return imageio.read(self.files[i])[0]

    # ---- one after the other
    def frames(self, start: int = 0):
        """(number, frame) from ``start`` to the end."""
        if self.kind == 'ser':
            for i in range(start, self.count):
                yield i, self._ser(i)
        elif self.kind == 'pictures':
            for i in range(start, self.count):
                try:
                    a = self._picture(i)
                except Exception:
                    continue
                if a.shape[:2] == (self.height, self.width):
                    yield i, a
        else:
            yield from self._decode(start)

    def _ser(self, i):
        a = np.asarray(self.raw[i])
        return a[..., ::-1] if self.swap else a

    def _decode(self, start: int):
        cmd = [shutil.which('ffmpeg') or 'ffmpeg', '-v', 'error', '-nostdin']
        if start > 0:
            t = self.times()
            if start >= len(t):
                return
            cmd += ['-ss', f'{max(0.0, (t[start] + t[start - 1]) / 2):.6f}']       # between two frames: exactly this one
        cmd += ['-i', str(self.path), '-map', '0:v:0', *passthrough(), '-f', 'rawvideo', '-pix_fmt', self.pix, '-']
        size = self.width * self.height * self.planes * self.dtype.itemsize
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=size * 2)
        shape = (self.height, self.width, 3) if self.planes == 3 else (self.height, self.width)
        try:
            i = start
            while True:
                buf = proc.stdout.read(size)
                if len(buf) < size:
                    if i and not start:
                        self.count = i                                       # what the file says may be wrong
                    return
                yield i, np.frombuffer(buf, dtype=self.dtype).reshape(shape)
                i += 1
        finally:
            proc.stdout.close()
            proc.kill()
            proc.wait()

    def times(self) -> list[float]:
        """When each frame is shown (seconds from the start of the file)."""
        if self._times is None:
            out = _run([shutil.which('ffprobe') or 'ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                        'packet=pts_time,flags:format=start_time', '-of', 'json', str(self.path)])
            try:
                d = json.loads(out or '{}')
            except ValueError:
                d = {}
            t0 = float((d.get('format') or {}).get('start_time') or 0)
            t = sorted(float(p['pts_time']) - t0 for p in d.get('packets', [])
                       if p.get('pts_time') not in (None, 'N/A') and 'D' not in p.get('flags', ''))
            if len(t) < 2:                                                   # no times in the file: an even rate
                t = [i / (self.info.get('fps') or 25.0) for i in range(self.count)]
            self._times = t
            self.count = len(t)
        return self._times

    # ---- any frame
    def at(self, i: int):
        i = max(0, min(int(i), max(0, self.count - 1)))
        if self.kind == 'ser':
            return self._ser(i)
        if self.kind == 'pictures':
            return self._picture(i)
        if i not in self._near:
            got = {}
            for j, a in self._decode(max(0, i - 2)):                         # its neighbours too: stepping is instant
                got[j] = a
                if j >= i + 5:
                    break
            if i not in got:
                if not got:
                    from .planetary import StackError
                    raise StackError('this frame cannot be read')
                return got[max(got)]
            self._near = got
        return self._near[i]

    # ---- numbers
    def rgb(self, raw, y0=0, y1=None, x0=0, x1=None):
        """(colour as float32, y0, x0): the part asked for (a raw sensor's starts on an even row and column)."""
        from .planetary import debayer
        H, W = raw.shape[:2]
        y0, x0 = max(0, int(y0)), max(0, int(x0))
        y1, x1 = min(H, int(y1 if y1 is not None else H)), min(W, int(x1 if x1 is not None else W))
        if raw.ndim == 2 and self.bayer:
            y0, x0 = y0 // 2 * 2, x0 // 2 * 2
            a = np.asarray(raw[y0:y1, x0:x1], F32) / F32(self.scale)
            return (debayer(a, self.bayer) if min(a.shape) > 2 else np.repeat(a[..., None], 3, 2)), y0, x0
        a = np.asarray(raw[y0:y1, x0:x1], F32) / F32(self.scale)
        return (a if a.ndim == 3 else np.repeat(a[..., None], 3, 2)), y0, x0

    def light(self, raw, y0=0, y1=None, x0=0, x1=None):
        from .planetary import lum
        if raw.ndim == 2 and not self.bayer:
            H, W = raw.shape
            y0, x0 = max(0, int(y0)), max(0, int(x0))
            return np.asarray(raw[y0:min(H, int(y1 if y1 is not None else H)), x0:min(W, int(x1 if x1 is not None else W))], F32) / F32(self.scale), y0, x0
        a, y0, x0 = self.rgb(raw, y0, y1, x0, x1)
        return lum(a), y0, x0

    def small(self, raw, longest=560):
        """The whole frame's brightness, smaller (each value the mean of a block) → (picture, size of a block)."""
        H, W = raw.shape[:2]
        k = max(1, math.ceil(max(H, W) / longest))
        if raw.ndim == 2 and self.bayer:
            k = k + k % 2
        h, w = H // k * k, W // k * k
        parts = []
        for y in range(0, h, k * 32):                                        # in bands: little memory, in the cache
            b = np.asarray(raw[y:min(h, y + k * 32), :w], F32)
            if b.ndim == 3:
                b = b @ np.array([0.299, 0.587, 0.114], F32)
            parts.append(b.reshape(b.shape[0] // k, k, w // k, k).mean(axis=(1, 3)))
        return np.concatenate(parts) / F32(self.scale), k

    def crop(self, raw, cy, cx, size: int):
        """A square of ``size`` around (cy, cx), black outside the frame."""
        y0, x0 = int(round(cy)) - size // 2, int(round(cx)) - size // 2
        out = np.zeros((size, size, 3), F32)
        H, W = raw.shape[:2]
        if y0 + size <= 0 or x0 + size <= 0 or y0 >= H or x0 >= W:
            return out
        a, ay, ax = self.rgb(raw, y0 - 2, y0 + size + 2, x0 - 2, x0 + size + 2)
        ys, xs = max(0, y0), max(0, x0)
        ye, xe = min(H, y0 + size), min(W, x0 + size)
        out[ys - y0:ye - y0, xs - x0:xe - x0] = a[ys - ay:ye - ay, xs - ax:xe - ax]
        return out


# ================================================================ objects in a picture
def label(mask: np.ndarray, most: int = 6000):
    """Connected parts of a mask → (number of each pixel's part, how many), or (None, 0) when it is only specks."""
    h, w = mask.shape
    d = np.diff(np.pad(mask, ((0, 0), (1, 1))).astype(np.int8), axis=1)
    ys, a = np.nonzero(d == 1)
    b = np.nonzero(d == -1)[1]
    n = len(ys)
    if n == 0 or n > most:
        return None, 0
    parent = list(range(n))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    first = np.searchsorted(ys, np.arange(h + 1)).tolist()
    A, E = a.tolist(), b.tolist()
    for y in range(1, h):
        i, j = first[y - 1], first[y]
        ie, je = j, first[y + 1]
        while i < ie and j < je:
            if A[i] <= E[j] and A[j] <= E[i]:
                ri, rj = root(i), root(j)
                if ri != rj:
                    parent[max(ri, rj)] = min(ri, rj)
            if E[i] < E[j]:
                i += 1
            else:
                j += 1
    roots, ids = np.unique([root(i) for i in range(n)], return_inverse=True)
    lab = np.zeros((h, w), np.int32)
    lab[mask] = np.repeat(ids + 1, b - a)                                     # row by row, like the mask itself
    return lab, len(roots)


def objects(mask, val, least=5) -> list[dict]:
    """The parts of a mask with their centre (by brightness), size, how full and how long they are."""
    lab, n = label(mask)
    if not n:
        return []
    h, w = mask.shape
    ys, xs = np.nonzero(mask)
    l = lab[ys, xs]
    v = np.maximum(val[ys, xs], 1e-6).astype(np.float64)
    m = n + 1
    area = np.bincount(l, minlength=m)
    sv = np.bincount(l, v, m)
    cy, cx = np.bincount(l, ys * v, m) / np.maximum(sv, 1e-12), np.bincount(l, xs * v, m) / np.maximum(sv, 1e-12)
    ar = np.maximum(area, 1)
    my, mx = np.bincount(l, ys, m) / ar, np.bincount(l, xs, m) / ar
    vy = np.bincount(l, (ys - my[l]) ** 2, m) / ar + 1 / 12
    vx = np.bincount(l, (xs - mx[l]) ** 2, m) / ar + 1 / 12
    vxy = np.bincount(l, (ys - my[l]) * (xs - mx[l]), m) / ar
    rim = np.bincount(l, (ys == 0) | (xs == 0) | (ys == h - 1) | (xs == w - 1), m)
    out = []
    for i in np.argsort(-sv)[:14]:
        if i == 0 or area[i] < least:
            continue
        det = max(vy[i] * vx[i] - vxy[i] ** 2, 1e-9)
        tr = vy[i] + vx[i]
        root_ = math.sqrt(max(tr * tr / 4 - det, 0))
        out.append({'n': int(i), 'y': float(cy[i]), 'x': float(cx[i]), 'area': int(area[i]), 'r': math.sqrt(area[i] / math.pi),
                    'rim': int(rim[i]), 'fill': min(1.0, area[i] / (4 * math.pi * math.sqrt(det))),
                    'long': math.sqrt((tr / 2 + root_) / max(tr / 2 - root_, 1e-6)), 'mean': float(sv[i] / area[i])})
    for o in out:
        o['lab'] = lab
    return out


def _coarse(b: np.ndarray, block: int) -> np.ndarray:
    """The slow changes of the sky: the median of big blocks, smooth in between."""
    h, w = b.shape
    ny, nx = max(2, round(h / block)), max(2, round(w / block))
    ye, xe = np.linspace(0, h, ny + 1).astype(int), np.linspace(0, w, nx + 1).astype(int)
    g = np.array([[np.median(b[ye[i]:ye[i + 1], xe[j]:xe[j + 1]]) for j in range(nx)] for i in range(ny)], F32)
    yc, xc = (ye[:-1] + ye[1:]) / 2, (xe[:-1] + xe[1:]) / 2
    rows = np.stack([np.interp(np.arange(w), xc, g[i]) for i in range(ny)])
    yy = np.clip(np.interp(np.arange(h), yc, np.arange(ny)), 0, ny - 1)
    y0 = np.minimum(yy.astype(int), ny - 2)
    f = (yy - y0)[:, None]
    return (rows[y0] * (1 - f) + rows[y0 + 1] * f).astype(F32)


def noise_of(b: np.ndarray) -> float:
    d = (b[:, 1:] - b[:, :-1]).reshape(-1)
    d = d[::max(1, d.size // 40000)]
    return float(np.median(np.abs(d))) * 1.05 + 1e-5


def candidates(s: np.ndarray) -> list[dict]:
    """What could be the planet in a small copy of the frame, best first (y, x, r in its pixels)."""
    from .process import blur
    b = blur(s, 1.0)
    h, w = b.shape
    flat = b.reshape(-1)[::max(1, b.size // 20000)]
    grain = noise_of(b) * 2.5
    out = []
    skies = [b - float(np.median(flat)), b - _coarse(b, max(24, max(h, w) / 7))]
    for v in skies:                                     # against the whole sky (the Moon), against the sky around it (a planet)
        top = float(np.partition(v.reshape(-1), -6)[-6])
        for f in (0.75, 0.5, 0.3, 0.15, 0.07):
            t = f * top
            if t < max(0.010, 3 * grain):
                break
            for o in objects(v > t, v)[:8]:
                r = o['r']
                if r > 0.7 * max(h, w):
                    continue
                pad = max(2, int(r * 0.7))
                R = r * math.sqrt(o['long'])
                y0, y1 = max(0, int(o['y'] - R - pad)), min(h, int(o['y'] + R + pad) + 1)
                x0, x1 = max(0, int(o['x'] - R - pad)), min(w, int(o['x'] + R + pad) + 1)
                part, mine = v[y0:y1, x0:x1], o['lab'][y0:y1, x0:x1] == o['n']
                if mine.all() or not mine.any():
                    continue
                contrast = float(part[mine].mean() - np.median(part[~mine]))
                if contrast < max(0.008, 2.5 * grain):
                    continue
                stuck = o['rim'] / (2 * r + 1)
                o['score'] = (contrast ** 2 * math.sqrt(o['area']) * o['fill'] ** 3 / max(1.0, o['long'] / 2.2) ** 2
                              * (1.0 if not o['rim'] else 0.12 if stuck < 0.8 else 0.02))
                o['contrast'] = contrast
                o.pop('lab')
                out.append(o)
    out.sort(key=lambda o: -o['score'])
    return out


# ================================================================ following it
class Finder:
    def __init__(self, reader: Reader, threshold: float = 0.35, quality_blur: float = 1.0):
        self.rd, self.threshold, self.quality_blur = reader, threshold, quality_blur
        self.model: dict | None = None          # {r, contrast, taught, look (its picture), k, kind: 'disc' | 'look'}
        self.pos = None                         # where it was last (y, x)
        self.vel = (0.0, 0.0)
        self.last = -1
        self.sure = 0

    def copy(self) -> 'Finder':
        f = Finder(self.rd, self.threshold, self.quality_blur)
        f.model = copy.copy(self.model)
        f.pos, f.vel, f.last, f.sure = self.pos, self.vel, self.last, self.sure
        return f

    # ---- one frame
    def step(self, i: int, raw) -> dict:
        gap = max(1, i - self.last) if self.last >= 0 else 1
        hit = None
        if self.model and self.pos:
            py, px = self.pos[0] + self.vel[0] * gap, self.pos[1] + self.vel[1] * gap
            reach = self.model['r'] * 0.6 + 6 + 0.6 * math.hypot(*self.vel) * gap + min(gap - 1, 30) * self.model['r'] * 0.15
            hit = self._follow(raw, py, px, reach)
            if hit and not self.model['taught'] and (i % 20 == 0 or self.sure in (1, 4)):       # still the best of the frame?
                kept, self.model = self.model, None
                best = self._search(raw)
                self.model = kept
                if best and not best['edge']:
                    a, b = (x['contrast'] ** 2 * x['r'] * x['fill'] ** 3 if 'fill' in x else 0 for x in (best, hit))
                    other = math.hypot(best['y'] - hit['y'], best['x'] - hit['x']) > hit['r'] or not 0.75 < best['r'] / hit['r'] < 1.33
                    if other and a > 1.3 * b:                                 # something better came into view
                        self.model, hit, self.sure, self.vel = None, best, 0, (0.0, 0.0)
        if hit is None and (self.model is None or gap <= 2 or gap % 3 == 0):
            hit = self._search(raw)
        if hit is None:
            return {'i': i, 'found': False, 'edge': False}
        self._learn(i, gap, hit, raw)
        return self._record(i, raw, hit)

    def _record(self, i, raw, hit, by='auto') -> dict:
        rec = {'i': i, 'found': True, 'y': round(hit['y'], 2), 'x': round(hit['x'], 2), 'r': round(hit['r'], 2), 'edge': bool(hit['edge']), 'by': by}
        if not rec['edge']:
            rec['q'] = self.quality(raw, hit)
        return rec

    def quality(self, raw, hit) -> float:
        from .planetary import crop, sharpness
        r = self.model['r'] if self.model else hit['r']
        size = int(2 * r * 1.15) // 2 * 2 + 6
        L, y0, x0 = self.rd.light(raw, hit['y'] - size, hit['y'] + size, hit['x'] - size, hit['x'] + size)
        c = crop(L, hit['y'] - y0, hit['x'] - x0, size)
        yy, xx = np.mgrid[0:size, 0:size]
        return round(sharpness(c, np.hypot(yy - size / 2, xx - size / 2) < r * 0.85, self.quality_blur), 7)

    def _learn(self, i, gap, hit, raw):
        if self.pos and self.last >= 0 and gap <= 5 and not hit['edge']:
            vy, vx = (hit['y'] - self.pos[0]) / gap, (hit['x'] - self.pos[1]) / gap
            f = 0.4 if self.sure > 2 else 0.8
            self.vel = (self.vel[0] * (1 - f) + vy * f, self.vel[1] * (1 - f) + vx * f)
        elif gap > 5:
            self.vel = (0.0, 0.0)
        self.pos, self.last = (hit['y'], hit['x']), i
        if hit['edge']:
            return
        self.sure += 1
        if self.model is None:
            self.model = {'r': hit['r'], 'contrast': hit['contrast'], 'taught': False, 'kind': 'disc'}
            self._look(raw, hit['y'], hit['x'], hit['r'])
        elif self.model['kind'] == 'disc' and hit.get('how') == 'disc':
            f = 0.03 if self.model['taught'] else 0.1
            self.model['r'] += f * (hit['r'] - self.model['r'])
            self.model['contrast'] += f * (hit['contrast'] - self.model['contrast'])

    # ---- by its outline
    def outline(self, raw, cy, cx, r, reach, loose=False, inside=None) -> dict | None:
        from .process import blur
        H, W = raw.shape[:2]
        half = 1.75 * r + 6 + reach
        if cy < -half or cx < -half or cy > H + half or cx > W + half:
            return None
        L, y0, x0 = self.rd.light(raw, cy - half, cy + half + 1, cx - half, cx + half + 1)
        k = max(1, int(r / 22))
        if min(L.shape) < 6 * k:
            return None
        if k > 1:
            h, w = L.shape[0] // k * k, L.shape[1] // k * k
            L = L[:h, :w].reshape(h // k, k, w // k, k).mean(axis=(1, 3))
        b = blur(L, min(1.3, max(0.7, r / k / 8)))
        rk = r / k
        flat = np.sort(b.reshape(-1))
        n = max(3, min(int(0.35 * math.pi * rk * rk), flat.size // 4))
        level, sky = float(flat[-n:].mean()), float(flat[int(flat.size * 0.38)])
        contrast = level - sky
        low = 0.3 * self.model['contrast'] if self.model and not loose else 0.008
        if contrast < max(0.006, low, 3.0 * noise_of(b)):
            return None
        mask = b > sky + self.threshold * contrast
        if inside is not None:
            mask &= inside(y0, x0, k, mask.shape)
        py, px = (cy - y0) / k, (cx - x0) / k
        best, cost = None, 1e9
        lo, hi = (0.3, 2.6) if loose else (0.55, 1.6)
        fy0, fx0 = y0 <= 1, x0 <= 1
        fy1, fx1 = y0 + b.shape[0] * k >= H - k, x0 + b.shape[1] * k >= W - k
        for o in objects(mask, b - sky, 4):
            q = o['r'] / rk
            m = o['lab'] == o['n']
            cut = (m[0].sum() if fy0 else 0) + (m[-1].sum() if fy1 else 0) + (m[:, 0].sum() if fx0 else 0) + (m[:, -1].sum() if fx1 else 0)
            edge = cut > max(1.0, 0.12 * 2 * o['r'])
            if not (lo if not edge else lo * 0.4) < q < hi:
                continue
            if o['fill'] < 0.45 or o['long'] > 4:
                continue
            c = 2 * abs(math.log(q)) + math.hypot(o['y'] - py, o['x'] - px) / (reach / k + rk) - 0.3 * o['mean'] / contrast
            if c < cost:
                cost, best = c, {'y': y0 + (o['y'] + 0.5) * k - 0.5, 'x': x0 + (o['x'] + 0.5) * k - 0.5, 'r': o['r'] * k, 'edge': edge,
                                 'contrast': contrast, 'how': 'disc', 'fill': o['fill']}
        return best

    # ---- by its look
    def _look(self, raw, cy, cx, r):
        """Remember what it looks like (at most about 48 pixels wide)."""
        k = max(1, int(round(2.6 * r / 48)))
        n = max(8, int(2.6 * r / k) // 2 * 2)
        p = self._patch(raw, cy, cx, n, k)
        self.model.update(look=p, k=k)

    def _patch(self, raw, cy, cx, n, k):
        from .planetary import crop
        size = n * k
        L, y0, x0 = self.rd.light(raw, cy - size, cy + size, cx - size, cx + size)
        c = crop(L, cy - y0, cx - x0, size)
        return c.reshape(n, k, n, k).mean(axis=(1, 3))

    def by_look(self, raw, cy, cx, reach, least) -> dict | None:
        m = self.model
        if not m or m.get('look') is None:
            return None
        t, k = m['look'], m['k']
        n = t.shape[0]
        N = min(int(n + 2 * math.ceil(reach / k)), max(raw.shape[:2]) // k + n)
        N += N % 2
        s = self._patch(raw, cy, cx, N, k)
        t0 = t - t.mean()
        tn = math.sqrt(float((t0 ** 2).sum())) + 1e-9
        fs = np.fft.rfft2(s)
        num = np.fft.irfft2(fs * np.conj(np.fft.rfft2(t0, s=s.shape)), s=s.shape)[:N - n + 1, :N - n + 1]
        def total(a):
            c = np.pad(np.cumsum(np.cumsum(a.astype(np.float64), 0), 1), ((1, 0), (1, 0)))
            return c[n:, n:] - c[:-n, n:] - c[n:, :-n] + c[:-n, :-n]
        sd = np.sqrt(np.maximum(total(s * s) - total(s) ** 2 / (n * n), 1e-10))
        ncc = num / (sd * tn)
        i = int(np.argmax(ncc))
        y, x = divmod(i, ncc.shape[1])
        best = float(ncc[y, x])
        if best < least:
            return None
        def sub(a, c, b):
            d = a - 2 * c + b
            return 0.0 if abs(d) < 1e-9 else max(-0.5, min(0.5, 0.5 * (a - b) / d))
        dy = sub(ncc[y - 1, x], best, ncc[y + 1, x]) if 0 < y < ncc.shape[0] - 1 else 0
        dx = sub(ncc[y, x - 1], best, ncc[y, x + 1]) if 0 < x < ncc.shape[1] - 1 else 0
        oy, ox = int(round(cy)) - N * k // 2, int(round(cx)) - N * k // 2
        fy, fx = oy + (y + dy) * k + n * k / 2, ox + (x + dx) * k + n * k / 2
        r = m['r']
        H, W = raw.shape[:2]
        return {'y': fy, 'x': fx, 'r': r, 'edge': fy - r < -1 or fx - r < -1 or fy + r > H or fx + r > W, 'contrast': m['contrast'], 'how': 'look', 'match': best}

    def _follow(self, raw, py, px, reach):
        m = self.model
        if m['kind'] == 'look':
            return self.by_look(raw, py, px, reach, 0.45)
        return self.outline(raw, py, px, m['r'], reach) or self.by_look(raw, py, px, reach, 0.75)

    # ---- anywhere in the frame
    def _search(self, raw) -> dict | None:
        m = self.model
        H, W = raw.shape[:2]
        if m and m['kind'] == 'look':
            return self.by_look(raw, H / 2, W / 2, max(H, W) / 2, 0.55)
        s, k = self.rd.small(raw)
        tried, seen_at = 0, []
        cut = None
        like, least = None, 1.6
        for c in candidates(s):
            y, x, r = (c['y'] + 0.5) * k - 0.5, (c['x'] + 0.5) * k - 0.5, max(2.0, c['r'] * k)
            if m and not (0.35 if c['rim'] else 0.5) < r / m['r'] < 2.0:
                continue
            if m and any(math.hypot(y - ty, x - tx) < 0.4 * m['r'] for ty, tx in seen_at):
                continue
            seen_at.append((y, x))
            tried += 1
            if tried > (14 if m and m['taught'] else 6):
                break
            if m:
                a = self.outline(raw, y, x, m['r'], max(k, r * 0.25))
            else:                                            # a bright patch of a planet is not the planet: look wider, the
                a = None                                     # right size is the one that stands out from the real sky
                for g in (1.0, 1.7, 2.9, 4.8):
                    if r * g > 0.75 * max(H, W):
                        break
                    b = self.outline(raw, y, x, r * g, max(k, r * 0.25), loose=True)
                    if b and (a is None or b['contrast'] > 1.12 * a['contrast'] and b['r'] > 0.9 * a['r']):
                        a = b
                if a:
                    a = self.outline(raw, a['y'], a['x'], a['r'], 2, loose=True) or a
            if not a:
                continue
            if a['edge']:
                cut = cut or a
                continue
            if m and m['taught']:                            # the one most like what was shown, not the brightest
                n = m['look'].shape[0]
                seen = self._patch(raw, a['y'], a['x'], n, m['k'])
                p, q = seen - seen.mean(), m['look'] - m['look'].mean()
                same = float((p * q).sum() / (math.sqrt(float((p * p).sum() * (q * q).sum())) + 1e-9))
                cost = abs(math.log(a['contrast'] / m['contrast'])) + abs(math.log(a['r'] / m['r'])) + (1 - same)
                if cost < least:
                    like, least = a, cost
                continue
            return a
        return like or cut

    # ---- what the user shows
    def teach(self, i: int, raw, shape: list | None = None, box: dict | None = None) -> dict:
        """What to follow, shown on frame ``i``: ``shape`` [[x, y] …] drawn around it, or ``box`` {x, y, size}."""
        from .planetary import StackError
        H, W = raw.shape[:2]
        if shape:
            pts = np.array(shape, dtype=np.float64)
            if len(pts) < 3:
                raise StackError('draw all the way around the planet')
            x, y = pts[:, 0], pts[:, 1]
            x2, y2 = np.roll(x, -1), np.roll(y, -1)
            cr = x * y2 - x2 * y
            A = cr.sum() / 2
            if abs(A) < 12:
                raise StackError('this shape is too small')
            cx, cy = float(((x + x2) * cr).sum() / (6 * A)), float(((y + y2) * cr).sum() / (6 * A))
            R = math.sqrt(abs(A) / math.pi)

            def inside(y0, x0, k, size):
                yy, xx = np.mgrid[0:size[0], 0:size[1]]
                yy, xx = y0 + (yy + 0.5) * k - 0.5, x0 + (xx + 0.5) * k - 0.5
                m = np.zeros(size, bool)
                for ax, ay, bx, by in zip(x, y, x2, y2):
                    if ay != by:
                        m ^= ((ay > yy) != (by > yy)) & (xx < (bx - ax) * (yy - ay) / (by - ay) + ax)
                return m
        else:
            cx, cy, side = float(box['x']), float(box['y']), max(8.0, float(box['size']))
            R = side / 2 * 0.95

            def inside(y0, x0, k, size):
                yy, xx = np.mgrid[0:size[0], 0:size[1]]
                return (np.abs(y0 + yy * k - cy) < side / 2) & (np.abs(x0 + xx * k - cx) < side / 2)
        if not (0 <= cy < H and 0 <= cx < W):
            raise StackError('this is outside the picture')
        self.model = None
        hit = None
        for g in (0.9, 0.6, 0.4, 0.25, 0.14):                                # the object may be much smaller than the shape
            a = self.outline(raw, cy, cx, max(2.0, R * g), R * (1.05 - g) + 2, loose=True, inside=inside)
            if a and (hit is None or a['fill'] * a['contrast'] > 1.15 * hit['fill'] * hit['contrast']):
                hit = a
        solid = hit is not None and hit['r'] < 0.97 * R and hit['fill'] > 0.6
        if solid:                                                            # on a surface full of detail, a bright spot is no planet
            from .process import blur
            L, y0, x0 = self.rd.light(raw, cy - R, cy + R + 1, cx - R, cx + R + 1)
            yy, xx = np.mgrid[0:L.shape[0], 0:L.shape[1]]
            out = np.hypot(yy + y0 - hit['y'], xx + x0 - hit['x']) > 1.6 * hit['r'] + 2
            if out.sum() > 60:
                rest = blur(L, max(0.7, min(2.5, R / 25)))[out]
                lo, hi = np.percentile(rest, [10, 90])
                solid = (hi - lo) < 0.45 * hit['contrast']
        if not solid:                                                        # nothing stands out: follow the look of it
            r = R if shape else R / 1.4
            hit = {'y': cy, 'x': cx, 'r': r, 'contrast': 0.05, 'edge': cy - r < -1 or cx - r < -1 or cy + r > H or cx + r > W}
        self.model = {'r': hit['r'], 'contrast': hit['contrast'], 'taught': True, 'kind': 'disc' if solid else 'look'}
        self._look(raw, hit['y'], hit['x'], hit['r'])
        self.pos, self.last, self.vel, self.sure = (hit['y'], hit['x']), i, (0.0, 0.0), 1
        return self._record(i, raw, hit, 'you')

    def forget_place(self):
        """Keep what it looks like, not where it was (to search again from the start)."""
        self.pos, self.last, self.vel, self.sure = None, -1, (0.0, 0.0), 0
