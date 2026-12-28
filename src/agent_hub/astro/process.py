"""The editing steps of Astrophoto (0.29), numpy only.

A picture's settings are a *recipe*: one entry per step, always applied in this order (each can be off):

    frame      turn, mirror, crop
    background remove the gradient of the sky (light pollution, the Moon, vignetting)
    calibrate  neutral grey sky and white balance
    stretch    from the dark linear data to a visible picture
    starless   take the stars out (0.31.3): the next steps work on the nebula alone, the stars are kept aside
    noise      reduce noise in brightness and in colour
    stars      make the stars smaller
    sharpen    bring out fine detail in the bright parts
    detail     detail by size (wavelet layers of 1, 2, 4, 8, 16 pixels): planets, the Moon, the Sun (0.30)
    colour     saturation, vibrance, hue, temperature, tint, green removal
    curves     black and white points, brightness, contrast, shadows, highlights, a curve per channel
    recombine  put the stars kept aside back (0.31.3), with their own brightness, size and colour

Steps that measure the whole picture (background, calibrate, stretch) are *fitted* once on the preview and the numbers
are kept, so the 1:1 view of a corner and the full-size export look exactly like the preview. Sizes (radii) are in
pixels of the full picture: the preview scales them.
"""
from __future__ import annotations

import copy
import math

import numpy as np

F32 = np.float32
ORDER = ('frame', 'background', 'calibrate', 'stretch', 'starless', 'noise', 'stars', 'sharpen', 'detail', 'colour', 'curves', 'recombine')

DEFAULTS = {
    'frame': {'on': True, 'rotate': 0, 'flip_h': False, 'flip_v': False, 'crop': [0.0, 0.0, 1.0, 1.0]},
    'background': {'on': False, 'degree': 2, 'samples': 24, 'tolerance': 1.0, 'strength': 1.0},
    'calibrate': {'on': False, 'neutral': True, 'white': 'stars', 'strength': 1.0},
    'stretch': {'on': False, 'mode': 'auto', 'target': 0.22, 'shadows': -2.8, 'linked': True, 'factor': 40.0, 'black': 0.0},
    'starless': {'on': False, 'method': 'auto', 'size': 3, 'sensitivity': 0.6},
    'noise': {'on': False, 'strength': 0.5, 'colour': 0.5},
    'stars': {'on': False, 'amount': 0.5, 'size': 2},
    'sharpen': {'on': False, 'amount': 0.6, 'radius': 2.0},
    'detail': {'on': False, 'l1': 1.0, 'l2': 1.0, 'l3': 1.0, 'l4': 1.0, 'l5': 1.0, 'noise': 0.0},
    'colour': {'on': False, 'saturation': 1.0, 'vibrance': 0.0, 'hue': 0.0, 'temperature': 0.0, 'tint': 0.0, 'green': 0.0},
    'curves': {'on': False, 'black': 0.0, 'white': 1.0, 'brightness': 0.0, 'contrast': 0.0, 'shadows': 0.0, 'highlights': 0.0,
               'points': {'all': [[0, 0], [1, 1]], 'r': [[0, 0], [1, 1]], 'g': [[0, 0], [1, 1]], 'b': [[0, 0], [1, 1]]}},
    'recombine': {'on': False, 'brightness': 1.0, 'reduce': 0.0, 'saturation': 1.0, 'blend': 'screen', 'show': 'all'},
}
LIMITS = {                                   # number → (low, high)
    ('background', 'degree'): (1, 4), ('background', 'samples'): (8, 48), ('background', 'tolerance'): (0.3, 3.0), ('background', 'strength'): (0.0, 1.0),
    ('calibrate', 'strength'): (0.0, 1.0),
    ('stretch', 'target'): (0.05, 0.5), ('stretch', 'shadows'): (-6.0, 0.0), ('stretch', 'factor'): (1.0, 1000.0), ('stretch', 'black'): (0.0, 0.5),
    ('starless', 'size'): (1, 10), ('starless', 'sensitivity'): (0.0, 1.0),
    ('recombine', 'brightness'): (0.0, 2.0), ('recombine', 'reduce'): (0.0, 1.0), ('recombine', 'saturation'): (0.0, 3.0),
    ('noise', 'strength'): (0.0, 1.0), ('noise', 'colour'): (0.0, 1.0),
    ('stars', 'amount'): (0.0, 1.0), ('stars', 'size'): (1, 6),
    ('sharpen', 'amount'): (0.0, 3.0), ('sharpen', 'radius'): (0.5, 12.0),
    ('detail', 'l1'): (0.0, 5.0), ('detail', 'l2'): (0.0, 5.0), ('detail', 'l3'): (0.0, 5.0), ('detail', 'l4'): (0.0, 5.0), ('detail', 'l5'): (0.0, 5.0),
    ('detail', 'noise'): (0.0, 1.0),
    ('colour', 'saturation'): (0.0, 3.0), ('colour', 'vibrance'): (-1.0, 1.0), ('colour', 'hue'): (-180.0, 180.0), ('colour', 'temperature'): (-1.0, 1.0),
    ('colour', 'tint'): (-1.0, 1.0), ('colour', 'green'): (0.0, 1.0),
    ('curves', 'black'): (0.0, 0.6), ('curves', 'white'): (0.4, 1.0), ('curves', 'brightness'): (-1.0, 1.0), ('curves', 'contrast'): (-1.0, 1.0),
    ('curves', 'shadows'): (-1.0, 1.0), ('curves', 'highlights'): (-1.0, 1.0),
}
CHOICES = {('calibrate', 'white'): ('stars', 'average', 'none'), ('stretch', 'mode'): ('auto', 'asinh'),
           ('starless', 'method'): ('auto', 'builtin', 'program'), ('recombine', 'blend'): ('screen', 'add'), ('recombine', 'show'): ('all', 'stars')}


def default_recipe() -> dict:
    return copy.deepcopy(DEFAULTS)


def auto_recipe() -> dict:
    """What a stacked picture from a smart telescope usually needs: a good start the user then adjusts."""
    r = default_recipe()
    r['background'].update(on=True)
    r['calibrate'].update(on=True)
    r['stretch'].update(on=True)
    r['noise'].update(on=True, strength=0.4, colour=0.5)
    r['colour'].update(on=True, saturation=1.25, green=0.5)
    return r


def clean(recipe: dict | None) -> dict:
    """A recipe from a page or from Mona, made safe: unknown keys dropped, numbers kept in their range."""
    out = default_recipe()
    for step, values in (recipe or {}).items():
        if step not in out or not isinstance(values, dict):
            continue
        for k, v in values.items():
            if k not in out[step]:
                continue
            base = out[step][k]
            if k == 'points' and isinstance(v, dict):
                for ch, pts in v.items():
                    if ch in base:
                        base[ch] = _points(pts)
            elif k == 'crop':
                try:
                    x0, y0, x1, y1 = [min(1.0, max(0.0, float(t))) for t in v]
                except (TypeError, ValueError):
                    continue
                if x1 - x0 >= 0.02 and y1 - y0 >= 0.02:
                    out[step][k] = [x0, y0, x1, y1]
            elif isinstance(base, bool):
                out[step][k] = bool(v)
            elif (step, k) in CHOICES:
                if v in CHOICES[(step, k)]:
                    out[step][k] = v
            elif k == 'rotate':
                try:
                    out[step][k] = int(round(float(v) / 90.0)) % 4 * 90
                except (TypeError, ValueError):
                    pass
            elif isinstance(base, (int, float)):
                try:
                    f = float(v)
                except (TypeError, ValueError):
                    continue
                if not math.isfinite(f):
                    continue
                lo, hi = LIMITS.get((step, k), (-1e9, 1e9))
                f = min(hi, max(lo, f))
                out[step][k] = int(round(f)) if isinstance(base, int) else f
    return out


def merge(recipe: dict, change: dict) -> dict:
    """A partial change (only the numbers that move) applied over a recipe."""
    r = copy.deepcopy(recipe)
    for step, values in (change or {}).items():
        if step in r and isinstance(values, dict):
            for k, v in values.items():
                if k == 'points' and isinstance(v, dict):
                    r[step]['points'] = dict(r[step].get('points') or {}, **v)
                else:
                    r[step][k] = v
    return clean(r)


def _points(pts) -> list:
    try:
        p = sorted([[min(1.0, max(0.0, float(x))), min(1.0, max(0.0, float(y)))] for x, y in pts][:16])
    except (TypeError, ValueError):
        return [[0, 0], [1, 1]]
    if len(p) < 2:
        return [[0, 0], [1, 1]]
    return p


# ================================================================ small tools
def lum(a: np.ndarray) -> np.ndarray:
    return (0.2126 * a[..., 0] + 0.7152 * a[..., 1] + 0.0722 * a[..., 2]).astype(F32)


def _slice(axis, start, stop, ndim):
    s = [slice(None)] * ndim
    s[axis] = slice(start, stop)
    return tuple(s)


def box(a: np.ndarray, r: int, axis: int) -> np.ndarray:
    if r < 1:
        return a
    n = a.shape[axis]
    pad = [(0, 0)] * a.ndim
    pad[axis] = (r + 1, r)
    c = np.cumsum(np.pad(a, pad, mode='edge'), axis=axis, dtype=np.float64)
    return ((c[_slice(axis, 2 * r + 1, 2 * r + 1 + n, a.ndim)] - c[_slice(axis, 0, n, a.ndim)]) / (2 * r + 1)).astype(F32)


def blur(a: np.ndarray, sigma: float) -> np.ndarray:
    """A Gaussian blur, as three box blurs (close to the real thing, fast)."""
    if sigma < 0.35:
        return a
    r = max(1, int(round((math.sqrt(12 * sigma * sigma / 3 + 1) - 1) / 2)))
    out = a
    for axis in (0, 1):
        for _ in range(3):
            out = box(out, r, axis)
    return out


def _b3(a: np.ndarray, step: int) -> np.ndarray:
    """One smoothing of the à trous wavelet (B3 spline, holes of ``step`` pixels)."""
    out = a
    for axis in (0, 1):
        n = out.shape[axis]
        d = min(step, max(1, n // 2 - 1))
        pad = [(0, 0)] * out.ndim
        pad[axis] = (2 * d, 2 * d)
        p = np.pad(out, pad, mode='reflect' if n > 4 * d else 'edge')
        s = lambda k: p[_slice(axis, k * d, k * d + n, p.ndim)]          # noqa: E731
        out = ((s(0) + s(4)) * F32(1 / 16) + (s(1) + s(3)) * F32(4 / 16) + s(2) * F32(6 / 16)).astype(F32)
    return out


def wavelets(a: np.ndarray, scales: int) -> tuple[list, np.ndarray]:
    layers, c = [], a
    for j in range(scales):
        nxt = _b3(c, 2 ** j)
        layers.append(c - nxt)
        c = nxt
    return layers, c


def _sliding(a: np.ndarray, r: int, fn) -> np.ndarray:
    out = a
    for axis in (0, 1):
        n = out.shape[axis]
        pad = [(0, 0)] * out.ndim
        pad[axis] = (r, r)
        p = np.pad(out, pad, mode='edge')
        acc = p[_slice(axis, 0, n, p.ndim)].copy()
        for k in range(1, 2 * r + 1):
            fn(acc, p[_slice(axis, k, k + n, p.ndim)], out=acc)
        out = acc
    return out


def mad(x: np.ndarray, centre: float | None = None) -> float:
    m = float(np.median(x)) if centre is None else centre
    return float(np.median(np.abs(x - m)))


def smoothstep(x, lo, hi):
    t = np.clip((x - lo) / max(hi - lo, 1e-6), 0, 1)
    return (t * t * (3 - 2 * t)).astype(F32)


def _sample(a: np.ndarray, limit: int = 400_000) -> np.ndarray:
    """At most ``limit`` pixels (h·w, 3) spread over the picture, for statistics."""
    flat = a.reshape(-1, a.shape[-1]) if a.ndim == 3 else a.reshape(-1)
    step = max(1, flat.shape[0] // limit)
    return flat[::step]


def mtf(m, x):
    """The midtones transfer function: 0 → 0, m → 0.5, 1 → 1."""
    m = np.clip(np.asarray(m, dtype=F32), 1e-5, 1 - 1e-5)
    return (((m - 1) * x) / ((2 * m - 1) * x - m)).astype(F32)


# ================================================================ the steps
def frame(a: np.ndarray, p: dict) -> np.ndarray:
    k = int(p.get('rotate', 0)) // 90 % 4
    if k:
        a = np.rot90(a, -k)                                # clockwise
    if p.get('flip_h'):
        a = a[:, ::-1]
    if p.get('flip_v'):
        a = a[::-1]
    x0, y0, x1, y1 = p.get('crop') or [0, 0, 1, 1]
    h, w = a.shape[:2]
    a = a[int(round(y0 * h)):max(int(round(y0 * h)) + 1, int(round(y1 * h))), int(round(x0 * w)):max(int(round(x0 * w)) + 1, int(round(x1 * w)))]
    return np.ascontiguousarray(a, dtype=F32)


def framed_size(width: int, height: int, p: dict) -> tuple[int, int]:
    w, h = (height, width) if int(p.get('rotate', 0)) // 90 % 2 else (width, height)
    x0, y0, x1, y1 = p.get('crop') or [0, 0, 1, 1]
    return max(1, int(round(x1 * w)) - int(round(x0 * w))), max(1, int(round(y1 * h)) - int(round(y0 * h)))


def _terms(deg):
    return [(i, j) for i in range(deg + 1) for j in range(deg + 1 - i)]


def fit_background(a: np.ndarray, p: dict, ctx: dict) -> dict:
    h, w = a.shape[:2]
    deg, n = int(p['degree']), int(p['samples'])
    gy, gx = (n, max(4, round(n * w / h))) if h >= w else (max(4, round(n * h / w)), n)
    gy, gx = min(gy, h), min(gx, w)
    ch, cw = h // gy, w // gx
    cells = a[:gy * ch, :gx * cw].reshape(gy, ch, gx, cw, 3)
    med = np.median(cells, axis=(1, 3)).reshape(-1, 3)
    ys = ((np.arange(gy) + 0.5) * ch) / h * 2 - 1
    xs = ((np.arange(gx) + 0.5) * cw) / w * 2 - 1
    V, U = np.meshgrid(ys, xs, indexing='ij')
    U, V = U.reshape(-1), V.reshape(-1)
    terms = _terms(deg)
    A = np.stack([U ** i * V ** j for i, j in terms], axis=1)
    L = med.mean(axis=1)
    keep = L <= np.median(L) + 3 * 1.4826 * mad(L) + 1e-6           # the brightest cells hold the object
    coef = np.zeros((3, len(terms)))
    for _ in range(5):
        if keep.sum() < len(terms) + 2:
            keep[:] = True
        for c in range(3):
            coef[c] = np.linalg.lstsq(A[keep], med[keep, c], rcond=None)[0]
        res = (med - A @ coef.T).mean(axis=1)
        s = 1.4826 * mad(res[keep], 0.0) + 1e-7
        new = (res < 2.5 * float(p['tolerance']) * s) & (res > -6 * s)
        if (new == keep).all():
            break
        keep = new
    level = (A @ coef.T)[keep].mean(axis=0) if keep.any() else med.mean(axis=0)
    return {'coef': coef.tolist(), 'degree': deg, 'level': level.tolist(), 'kept': int(keep.sum()), 'cells': int(keep.size)}


def background_model(shape, st: dict, ctx: dict) -> np.ndarray:
    h, w = shape[:2]
    W, H, sc = ctx['W'], ctx['H'], ctx['scale']
    xs = ((ctx['x0'] + (np.arange(w) + 0.5) / sc) / W * 2 - 1)
    ys = ((ctx['y0'] + (np.arange(h) + 0.5) / sc) / H * 2 - 1)
    deg = st['degree']
    out = np.empty((h, w, 3), dtype=F32)
    Up = np.stack([xs ** i for i in range(deg + 1)], axis=1)        # (w, deg+1)
    Vp = np.stack([ys ** j for j in range(deg + 1)], axis=1)        # (h, deg+1)
    for c in range(3):
        C = np.zeros((deg + 1, deg + 1))
        for (i, j), v in zip(_terms(deg), st['coef'][c]):
            C[j, i] = v
        out[..., c] = (Vp @ C @ Up.T).astype(F32)
    return out


def background(a, p, ctx, st):
    model = background_model(a.shape, st, ctx)
    level = np.asarray(st['level'], dtype=F32)
    s = F32(p['strength'])
    return np.maximum(a - s * (model - level), 0).astype(F32)


def fit_calibrate(a, p, ctx):
    s = _sample(a)
    L = s.mean(axis=1)
    b = np.median(s[L <= np.percentile(L, 50)], axis=0)                 # the sky
    gains = np.ones(3)
    if p['white'] == 'stars':                                           # stars are white on average
        Lf = a.mean(axis=2)
        mask = star_mask(Lf, 1.0, 1.0) > 0.5
        sel = mask & (a.max(axis=2) < 0.95)
        ref = a[sel] - b if sel.sum() > 50 else s[L >= np.percentile(L, 99)] - b
        gains = _gains(ref)
    elif p['white'] == 'average':                                       # everything above the sky
        ref = s[L > np.percentile(L, 60)] - b
        gains = _gains(ref)
    return {'sky': b.tolist(), 'gains': gains.tolist()}


def _gains(ref: np.ndarray) -> np.ndarray:
    m = np.maximum(ref.mean(axis=0), 1e-6)
    return np.clip(m[1] / m, 1 / 3, 3)


def calibrate(a, p, ctx, st):
    b = np.asarray(st['sky'], dtype=F32)
    g = np.asarray(st['gains'], dtype=F32)
    k = F32(p['strength'])
    level = F32(b.mean())
    target = (a - b) * g + level if p.get('neutral', True) else (a - b) * g + b
    return np.clip(a + k * (target - a), 0, 1).astype(F32)


def fit_stretch(a, p, ctx):
    s = _sample(a)
    med = np.median(s, axis=0)
    dev = np.array([mad(s[:, c], float(med[c])) for c in range(3)])
    t = float(p['target'])
    if p['mode'] == 'asinh':
        L = s.mean(axis=1)
        m0, d0 = float(np.median(L)), mad(L)
        c0 = max(0.0, m0 + float(p['shadows']) * 1.4826 * d0) + float(p['black'])
        return {'c0': [c0] * 3, 'm': [0.5] * 3}
    if p.get('linked', True):
        c0 = max(0.0, float(np.mean(med + float(p['shadows']) * 1.4826 * dev)))
        x = max(float(np.mean(med)) - c0, 1e-6) / max(1 - c0, 1e-6)
        m = float(mtf(t, np.float32(x)))
        return {'c0': [c0] * 3, 'm': [m] * 3}
    c0 = np.maximum(0.0, med + float(p['shadows']) * 1.4826 * dev)
    x = np.maximum(med - c0, 1e-6) / np.maximum(1 - c0, 1e-6)
    m = [float(mtf(t, np.float32(v))) for v in x]
    return {'c0': c0.tolist(), 'm': m}


def stretch(a, p, ctx, st):
    c0 = np.asarray(st['c0'], dtype=F32)
    x = np.clip((a - c0) / np.maximum(1 - c0, 1e-6), 0, 1).astype(F32)
    if p['mode'] == 'asinh':
        beta = F32(p['factor'])
        L = np.maximum(x.mean(axis=2, keepdims=True), 1e-7)
        y = np.arcsinh(beta * L) / np.arcsinh(beta)
        return np.clip(x * (y / L), 0, 1).astype(F32)                 # colours kept
    m = np.asarray(st['m'], dtype=F32)
    return np.clip(mtf(m, x), 0, 1).astype(F32)


NOISE_SCALE = (0.8908, 0.2007, 0.0856, 0.0413)


def noise(a, p, ctx, st):
    k = float(p['strength'])
    L = lum(a)
    C = a - L[..., None]
    if k > 0:
        layers, rest = wavelets(L, 4)
        sigma = mad(_sample(layers[0], 300_000), 0.0) / 0.6745 / NOISE_SCALE[0]
        dark = (1 + 1.5 * (1 - np.clip(L, 0, 1))).astype(F32)        # more in the dark sky than in the object
        out = rest
        for j, w in enumerate(layers):
            t = F32(k * (3.0 - 0.5 * j) * sigma * NOISE_SCALE[j]) * dark
            out = out + np.sign(w) * np.maximum(np.abs(w) - t, 0)
        L2 = out.astype(F32)
    else:
        L2 = L
    c = float(p['colour'])
    if c > 0:
        C = C + F32(min(1.0, c * 1.2)) * (blur(C, max(0.6, c * 6 * ctx['scale'])) - C)
    return np.clip(L2[..., None] + C, 0, 1).astype(F32)


def star_mask(L: np.ndarray, size: float, scale: float) -> np.ndarray:
    layers, _ = wavelets(L, 3)
    detail = layers[0] + layers[1] + (layers[2] if scale > 0.6 else 0)
    s = 1.4826 * mad(_sample(detail, 300_000), 0.0) + 1e-6
    m = np.clip((detail - 4 * s) / (8 * s), 0, 1).astype(F32)
    r = max(1, int(round(size * scale)))
    m = _sliding(m, r, np.maximum)
    return np.clip(blur(m, max(0.5, r * 0.7)) * 1.4, 0, 1).astype(F32)


def stars(a, p, ctx, st):
    amt = float(p['amount'])
    if amt <= 0:
        return a
    size = float(p['size'])
    mask = star_mask(lum(a), size, ctx['scale'])
    r = max(1, int(round(size * ctx['scale'])))
    keep = (1 - mask)[..., None]
    rad = max(2.0, 3 * r)
    sky = blur(a * keep, rad) / np.maximum(blur(keep, rad), 1e-3)     # the sky around each star, without it
    eroded = np.maximum(_sliding(a, r, np.minimum), np.minimum(sky, a))  # smaller, never darker than its sky (no ring)
    w = (F32(amt) * mask)[..., None]
    return (a * (1 - w) + eroded * w).astype(F32)


def sharpen(a, p, ctx, st):
    amt = float(p['amount'])
    if amt <= 0:
        return a
    L = lum(a)
    soft = blur(L, max(0.5, float(p['radius']) * ctx['scale']))
    bg = st['sky']
    w = smoothstep(L, bg + 0.04, bg + 0.25)
    d = (F32(amt) * (L - soft) * w)[..., None]
    return np.clip(a + d, 0, 1).astype(F32)


def detail(a, p, ctx, st):
    """Each layer's detail times its gain (1 = unchanged); the finest layer's noise taken out first."""
    gains = [float(p[f'l{j}']) for j in range(1, 6)]
    if all(abs(g - 1) < 1e-6 for g in gains) and not p['noise']:
        return a
    layers, rest = wavelets(a, 5)
    out = rest
    for j, (g, w) in enumerate(zip(gains, layers)):
        if j == 0 and p['noise'] > 0:
            sigma = mad(_sample(w, 300_000), 0.0) / 0.6745
            t = F32(3.0 * float(p['noise']) * sigma)
            w = np.sign(w) * np.maximum(np.abs(w) - t, 0)
        out = out + F32(g) * w
    return np.clip(out, 0, 1).astype(F32)


def colour(a, p, ctx, st):
    x = a.copy()
    t, tint = float(p['temperature']), float(p['tint'])
    if t or tint:
        x *= np.array([1 + 0.2 * t, 1 - 0.15 * tint, 1 - 0.2 * t], dtype=F32)
    g = float(p['green'])
    if g > 0:
        neutral = (x[..., 0] + x[..., 2]) / 2
        x[..., 1] -= F32(g) * np.maximum(x[..., 1] - neutral, 0)
    L = x.mean(axis=2, keepdims=True)
    C = x - L
    hue = math.radians(float(p['hue']))
    if hue:
        k = np.full(3, 1 / math.sqrt(3), dtype=F32)
        cos, sin = F32(math.cos(hue)), F32(math.sin(hue))
        C = C * cos + np.cross(k, C) * sin + k * (C @ k)[..., None] * (1 - cos)
    sat, vib = float(p['saturation']), float(p['vibrance'])
    if sat != 1 or vib:
        bg = st['sky']
        protect = smoothstep(L[..., 0], bg, bg + 0.12)[..., None]          # the sky stays grey
        level = np.clip(np.abs(C).max(axis=2, keepdims=True) * 3, 0, 1)
        factor = (sat * (1 + vib * (1 - level))).astype(F32)
        C = C * (1 + (factor - 1) * protect)
    return np.clip(L + C, 0, 1).astype(F32)


def monotone(points: list, xs: np.ndarray) -> np.ndarray:
    """The smooth curve through ``points`` that never goes back (Fritsch–Carlson)."""
    pts = np.array(points, dtype=np.float64)
    x, y = pts[:, 0], pts[:, 1]
    keep = np.concatenate([[True], np.diff(x) > 1e-6])
    x, y = x[keep], y[keep]
    if len(x) < 2:
        return xs.copy()
    d = np.diff(y) / np.diff(x)
    m = np.zeros_like(y)
    m[0], m[-1] = d[0], d[-1]
    for i in range(1, len(x) - 1):
        m[i] = 0 if d[i - 1] * d[i] <= 0 else 2 / (1 / d[i - 1] + 1 / d[i])
    i = np.clip(np.searchsorted(x, xs) - 1, 0, len(x) - 2)
    hgt = x[i + 1] - x[i]
    t = np.clip((xs - x[i]) / hgt, 0, 1)
    h00, h10, h01, h11 = 2 * t ** 3 - 3 * t ** 2 + 1, t ** 3 - 2 * t ** 2 + t, -2 * t ** 3 + 3 * t ** 2, t ** 3 - t ** 2
    out = h00 * y[i] + h10 * hgt * m[i] + h01 * y[i + 1] + h11 * hgt * m[i + 1]
    out = np.where(xs < x[0], y[0], np.where(xs > x[-1], y[-1], out))
    return np.clip(out, 0, 1)


def curve_tables(p: dict, n: int = 4096) -> list[np.ndarray]:
    xs = np.linspace(0, 1, n)
    y = np.clip((xs - p['black']) / max(p['white'] - p['black'], 1e-3), 0, 1)
    b = float(p['brightness'])
    if b:
        y = y ** (2.0 ** (-1.6 * b))
    c = float(p['contrast'])
    if c:
        k = 1 + 9 * abs(c)
        s = 1 / (1 + np.exp(-k * (y - 0.5)))
        s = (s - s.min()) / max(s.max() - s.min(), 1e-9)
        y = y + c * (s - y) if c > 0 else y - c * (_inverse_s(y, k) - y)        # less contrast: the opposite S
    sh, hi = float(p['shadows']), float(p['highlights'])
    if sh:
        y = y + sh * 1.2 * y * (1 - y) ** 3
    if hi:
        y = y + hi * 1.2 * y ** 3 * (1 - y)
    y = monotone(p['points']['all'], np.clip(y, 0, 1))
    return [monotone(p['points'][ch], y).astype(F32) for ch in ('r', 'g', 'b')]


def _inverse_s(y, k):
    lo, hi = 1 / (1 + math.exp(k / 2)), 1 / (1 + math.exp(-k / 2))
    v = np.clip(lo + y * (hi - lo), 1e-6, 1 - 1e-6)
    return np.clip(0.5 - np.log(1 / v - 1) / k, 0, 1)


def curves(a, p, ctx, st):
    tables = curve_tables(p)
    n = len(tables[0]) - 1
    idx = np.clip(a * n + 0.5, 0, n).astype(np.int32)
    out = np.empty_like(a)
    for c in range(3):
        out[..., c] = tables[c][idx[..., c]]
    return out


def fit_sky(a, p, ctx):
    return {'sky': float(np.median(_sample(a).mean(axis=1)))}


# ================================================================ stars out, stars back (0.31.3)
def _grain(shape, x0: int, y0: int) -> np.ndarray:
    """Even noise in -1..1 that depends only on where a pixel is (the same in a 1:1 view and the export)."""
    h, w = shape[:2]
    y, x = np.mgrid[y0:y0 + h, x0:x0 + w].astype(np.float64)
    v = np.sin(x * 12.9898 + y * 78.233) * 43758.5453
    return ((v - np.floor(v)) * 2 - 1).astype(F32)


def star_cores(L: np.ndarray, size: float, sensitivity: float) -> np.ndarray:
    """Where the stars are (0..1): small bright points above what is around them, grown to their whole disc. Long
    filaments of a nebula are bright too, but not points: they are kept."""
    r = max(1, int(round(size)))
    scales = int(min(5, max(2, math.ceil(math.log2(2 * r + 1)) + 1)))
    layers, _ = wavelets(L, scales)
    detail = sum(layers)
    s = 1.4826 * mad(_sample(detail, 300_000), 0.0) + 1e-6
    k = F32(3.0 + 9.0 * (1.0 - float(sensitivity)))                      # high sensitivity: fainter stars too
    high = detail > k * s
    peak = high & (L >= _sliding(L, r, np.maximum) - F32(1e-6))         # the top of each star
    # a point: fainter than its top a little further out in at least 7 of 8 directions (a close pair of stars
    # fails one; a filament fails two, along itself)
    d = 2 * r + 1
    pad = np.pad(L, d, mode='edge')
    h, w = L.shape
    darker = np.zeros(L.shape, np.int8)
    for dy, dx in ((-d, 0), (d, 0), (0, -d), (0, d), (-d, -d), (-d, d), (d, -d), (d, d)):
        darker += (L - pad[d + dy:d + dy + h, d + dx:d + dx + w]) > F32(2.0) * (k * s)
    peak &= darker >= 7
    low = detail > F32(0.35) * k * s
    m = peak
    for _ in range(3 * r + 2):                                          # grown over the star, not over the nebula
        grown = _sliding(m.astype(F32), 1, np.maximum) > 0.5
        grown &= low
        if (grown == m).all():
            break
        m = grown
    halo = max(1, r // 2 + 1)
    soft = _sliding(m.astype(F32), halo, np.maximum)
    return np.clip(blur(soft, max(0.6, halo * 0.6)) * 1.5, 0, 1).astype(F32)


def starless_builtin(a: np.ndarray, p: dict, ctx: dict) -> np.ndarray:
    """The stars taken out by Mona herself: found, then each one filled with the sky and nebula around it."""
    size = max(1.0, float(p['size']) * ctx['scale'])
    mask = star_cores(lum(a), size, float(p['sensitivity']))
    hard = mask > 0.02
    if not hard.any():
        return a
    keep = (~hard).astype(F32)
    est = np.zeros_like(a)
    got = np.zeros(hard.shape, bool)
    rad = max(1.5, size)
    for _ in range(7):                                                 # wider each time, until every star is filled
        den = blur(keep, rad)
        e = blur(a * keep[..., None], rad) / np.maximum(den, 1e-4)[..., None]
        take = hard & ~got & (den > 0.12)
        est[take] = e[take]
        got |= take
        if got[hard].all():
            break
        rad *= 2
    rest = hard & ~got
    if rest.any():
        est[rest] = e[rest]
    layers, _ = wavelets(lum(a), 1)
    sigma = 1.4826 * mad(_sample(layers[0] * keep, 300_000), 0.0) / NOISE_SCALE[0]
    grain = _grain(a.shape, int(ctx.get('x0', 0)), int(ctx.get('y0', 0)))[..., None] * F32(sigma * 1.2)
    filled = np.minimum(est + grain, a)                                 # never brighter than it was
    w = mask[..., None]
    return np.clip(a * (1 - w) + filled * w, 0, 1).astype(F32)


def remove_stars(a: np.ndarray, p: dict, ctx: dict) -> np.ndarray:
    """``ctx['remover']`` (given by the library) runs a star-removal program when there is one; else Mona's own."""
    fn = ctx.get('remover')
    if p['method'] != 'builtin' and fn is not None:
        out = fn(a, p, ctx)
        if out is not None:
            ctx['star_method'] = 'program'
            return np.clip(np.asarray(out, dtype=F32), 0, 1)
    ctx['star_method'] = 'builtin'
    return starless_builtin(a, p, ctx)


def unscreen(a: np.ndarray, starless: np.ndarray) -> np.ndarray:
    """The stars alone, so that ``screen(starless, stars)`` gives the picture again."""
    return np.clip((a - starless) / np.maximum(1 - starless, F32(1e-4)), 0, 1).astype(F32)


def recombine(a, p, ctx, layer):
    """The stars put back over the edited nebula."""
    if layer is None:
        return a
    s = layer
    red = float(p['reduce'])
    if red > 0:
        r = max(1, int(round(1 + 2 * red * ctx['scale'] * 2)))
        small = _sliding(s, r, np.minimum)
        s = s + F32(red) * (small - s)
    sat = float(p['saturation'])
    if sat != 1:
        L = s.mean(axis=2, keepdims=True)
        s = np.clip(L + (s - L) * F32(sat), 0, 1)
    s = np.clip(s * F32(p['brightness']), 0, 1).astype(F32)
    if p.get('show') == 'stars':
        return s
    if p.get('blend') == 'add':
        return np.clip(a + s, 0, 1).astype(F32)
    return (1 - (1 - a) * (1 - s)).astype(F32)


FIT = {'background': fit_background, 'calibrate': fit_calibrate, 'stretch': fit_stretch, 'sharpen': fit_sky, 'colour': fit_sky}
STEP = {'background': background, 'calibrate': calibrate, 'stretch': stretch, 'noise': noise, 'stars': stars, 'sharpen': sharpen, 'detail': detail,
        'colour': colour, 'curves': curves}


def _key(before: str, step: str, p: dict) -> str:
    import hashlib
    import json
    return hashlib.sha1((before + step + json.dumps(p, sort_keys=True)).encode()).hexdigest()[:16]


def run(a: np.ndarray, recipe: dict, full_size: tuple[int, int], fitted: dict | None = None, region: tuple | None = None,
        memo: dict | None = None, extra: dict | None = None) -> tuple[np.ndarray, dict]:
    """Apply a recipe to ``a`` (the whole picture, or a smaller copy of it).

    ``full_size``: (width, height) of the full picture before framing. ``fitted``: the numbers measured on the
    preview (given for a 1:1 region or the export, so they look the same). ``region``: (x0, y0, x1, y1) in pixels of the
    framed full picture — only that part is computed (with a margin), at full size. ``memo``: a dict kept between
    calls on the same preview: the result of each step is kept, so moving a slider recomputes from that step on.
    ``extra``: more for the steps (0.31.3: ``remover``, the star-removal program of the library).
    → (picture, fitted numbers)."""
    r = clean(recipe)
    key = _key('', 'frame', r['frame'])
    if memo is not None and key in memo:
        a = memo[key][0]
    else:
        a = frame(a, r['frame'])
    chain = {key: (a, None, None)}
    W, H = framed_size(full_size[0], full_size[1], r['frame'])
    scale = a.shape[1] / float(W)
    x0 = y0 = 0
    cut = None
    if region is not None:
        memo = None
        rx0, ry0, rx1, ry1 = [int(v) for v in region]
        margin = 48
        if r['starless'].get('on'):                     # a star is filled from further around it
            margin = max(margin, 48 * int(r['starless']['size']))
        X0, Y0 = max(0, rx0 - margin), max(0, ry0 - margin)
        X1, Y1 = min(a.shape[1], rx1 + margin), min(a.shape[0], ry1 + margin)
        a = np.ascontiguousarray(a[Y0:Y1, X0:X1])
        x0, y0 = X0, Y0
        cut = (ry0 - Y0, ry1 - Y0, rx0 - X0, rx1 - X0)
        scale = 1.0
    ctx = {'W': W, 'H': H, 'scale': scale, 'x0': x0, 'y0': y0}
    ctx.update(extra or {})
    fitted = dict(fitted or {})
    layer = None                                        # the stars kept aside by "starless"
    for step in ORDER[1:]:
        p = r[step]
        if not p.get('on'):
            continue
        key = _key(key, step, p)
        if memo is not None and key in memo:
            a, st, layer = memo[key]
            if st is not None:
                fitted[step] = st
            chain[key] = (a, st, layer)
            continue
        st = fitted.get(step)
        if step in FIT and st is None:                 # measured here (preview), or given (1:1 region, export)
            st = FIT[step](a, p, ctx)
            fitted[step] = st
        if step == 'starless':
            clean_ = remove_stars(a, p, ctx)
            layer = unscreen(a, clean_)
            a = clean_
            st = {'method': ctx.get('star_method', 'builtin')}       # which one did it (said to the page and Mona)
            fitted[step] = st
        elif step == 'recombine':
            a = recombine(a, p, ctx, layer)
        else:
            a = STEP[step](a, p, ctx, st)
        chain[key] = (a, st if step in FIT or step == 'starless' else None, layer)
    if memo is not None:                                # only the steps of this recipe are kept
        memo.clear()
        memo.update(chain)
    if cut is not None:
        a = np.ascontiguousarray(a[cut[0]:cut[1], cut[2]:cut[3]])
    return a, fitted


def histogram(a: np.ndarray, bins: int = 128) -> dict:
    s = _sample(a, 250_000)
    out = {}
    for i, ch in enumerate('rgb'):
        out[ch] = np.histogram(s[:, i], bins=bins, range=(0, 1))[0]
    out['l'] = np.histogram(s.mean(axis=1), bins=bins, range=(0, 1))[0]
    top = max(1, max(int(np.sort(v)[-2]) for v in out.values()))        # one full bin (black or white) does not flatten the rest
    return {k: [round(min(1.0, int(x) / top), 4) for x in v] for k, v in out.items()} | {
        'clipped_black': round(float((s.max(axis=1) <= 1 / 255).mean()), 4), 'clipped_white': round(float((s.min(axis=1) >= 254 / 255).mean()), 4)}


def describe(a: np.ndarray) -> dict:
    """Numbers Mona can reason with: sky level, noise, colour of the sky, how much is clipped."""
    s = _sample(a, 200_000)
    L = s.mean(axis=1)
    sky = s[L <= np.percentile(L, 40)]
    return {'sky_rgb': [round(float(v), 4) for v in np.median(sky, axis=0)], 'median_rgb': [round(float(v), 4) for v in np.median(s, axis=0)],
            'brightest_1pc_rgb': [round(float(v), 4) for v in np.percentile(s, 99, axis=0)],
            'sky_noise': round(1.4826 * mad(sky.mean(axis=1)), 5), 'black_clipped': round(float((s.max(axis=1) <= 1 / 255).mean()), 4),
            'white_clipped': round(float((s.min(axis=1) >= 254 / 255).mean()), 4)}
