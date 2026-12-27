"""One large picture from the panels of a mosaic (0.31). Each panel is a few sharp pictures of the same place, averaged;
where the panels go is known from the telescope's moves, then refined on what they share."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from . import imageio, planetary

F = np.float32
LONGEST = 14000


class MosaicError(ValueError):
    pass


def _phase(a, b, limit) -> tuple[float, float, float]:
    """The move that puts ``b`` on ``a`` (same size), and how clear it is."""
    h, w = a.shape
    win = np.outer(np.hanning(h), np.hanning(w)).astype(F)
    fa = np.fft.rfft2((a - a.mean()) * win)
    return planetary.correlate(fa, b, win, limit)


def panel(files: list[Path]) -> np.ndarray:
    """The pictures of one panel, lined up on the sharpest and averaged."""
    pics = [imageio.read(f)[0] for f in files]
    pics = [p for p in pics if p.shape == pics[0].shape]
    L = [planetary.lum(p) for p in pics]
    q = np.array([planetary.sharpness(x, None, 1.0) for x in L])
    k = int(np.argmax(q))
    if len(pics) == 1:
        return pics[0]
    h, w = L[k].shape
    yy, xx = np.mgrid[0:h, 0:w].astype(F)
    acc, tot = np.zeros_like(pics[0]), 0.0
    for p, x, g in zip(pics, L, q / q.max()):
        dy, dx = (0.0, 0.0) if p is pics[k] else _phase(L[k], x, min(h, w) / 6)[:2]
        acc += planetary.sample(p, yy - dy, xx - dx) * g if dy or dx else p * g
        tot += g
    return (acc / tot).astype(F)


def stitch(panels: list[dict], view: float, matrix=None, say=None) -> tuple[np.ndarray, dict]:
    """``panels``: [{files, x, y}] with their place in degrees across and up; ``view``: degrees across one picture;
    ``matrix``: how the picture moves (in widths of it) for a degree across and a degree up, when it was measured."""
    say = say or (lambda *a: None)
    if not panels:
        raise MosaicError('no panel has pictures yet')
    pics = []
    for i, p in enumerate(panels):
        say('Averaging the panels', i, len(panels))
        pics.append(panel([Path(f) for f in p['files']]))
    H, W = pics[0].shape[:2]
    if any(p.shape != pics[0].shape for p in pics):
        raise MosaicError('the panels do not have the same size: the camera’s settings were changed between them')
    small = max(1, int(max(H, W) / 700))
    grey = [imageio.shrink(p, max(H, W) // small)[..., :3] for p in pics]
    grey = [planetary.lum(g) for g in grey]
    h, w = grey[0].shape
    from .process import blur
    fine = [g - blur(g, max(6.0, w / 25)) for g in grey]                  # detail, not brightness
    d = np.array([[p['x'], p['y']] for p in panels], float)
    n = len(pics)

    def overlap(i, j, pi, pj):
        """The same part of the sky in both, as each has it."""
        oy, ox = pj[0] - pi[0], pj[1] - pi[1]
        oy, ox = int(round(oy)), int(round(ox))
        y0, y1, x0, x1 = max(0, oy), min(h, h + oy), max(0, ox), min(w, w + ox)
        if y1 - y0 < 24 or x1 - x0 < 24:
            return None
        return (slice(y0, y1), slice(x0, x1)), (slice(y0 - oy, y1 - oy), slice(x0 - ox, x1 - ox)), (oy, ox)

    def match(i, j, at, reach):
        o = overlap(i, j, at[i], at[j])
        if not o:
            return None
        a, b, (oy, ox) = o
        A, B = fine[i][a], fine[j][b]
        dy, dx, _ = _phase(A, B, reach)
        o2 = overlap(i, j, (0, 0), (oy + dy, ox + dx))
        if not o2:
            return None
        A, B = fine[i][o2[0]], fine[j][o2[1]]
        s = float((A * B).mean() / (math.sqrt(float((A * A).mean() * (B * B).mean())) + 1e-9))
        return s, oy + dy, ox + dx, A.size
    pairs = sorted(((i, j) for i in range(n) for j in range(i + 1, n)), key=lambda e: np.hypot(*(d[e[0]] - d[e[1]])))
    near = [e for e in pairs if np.hypot(*(d[e[0]] - d[e[1]])) < view * 1.05][:4 * n]
    # which way up the camera is
    ways = []
    if matrix is not None:
        m = np.asarray(matrix, float)
        ways.append(-np.stack([m[1], m[0]]) * w)                          # (rows, columns) for a degree across and up
    s = w / view
    ways += [np.array([[0, sy * s], [sx * s, 0]]) for sx in (1, -1) for sy in (-1, 1)]
    ways += [np.array([[sy * s, 0], [0, sx * s]]) for sx in (1, -1) for sy in (-1, 1)]
    best = None
    for m in ways:
        at = d @ m.T
        got = [match(i, j, at, min(h, w) * 0.22) for i, j in near[:10]]
        score = float(np.mean([g[0] if g else 0 for g in got])) if got else 0
        if best is None or score > best[0] + 1e-6:
            best = (score, m)
    score, m = best
    at = d @ m.T
    # every pair that shares something pulls; the plan holds the rest
    rows, rhs, links = [], [], 0
    for k, (i, j) in enumerate(near):
        say('Lining up the panels', k, len(near))
        g = match(i, j, at, min(h, w) * 0.22)
        if g and g[0] > 0.25:
            row = np.zeros(n)
            row[j], row[i] = g[0], -g[0]
            rows.append(row)
            rhs.append([g[1] * g[0], g[2] * g[0]])
            links += 1
    for i in range(n):
        row = np.zeros(n)
        row[i] = 0.02
        rows.append(row)
        rhs.append(list(at[i] * 0.02))
    place = np.linalg.lstsq(np.array(rows), np.array(rhs), rcond=None)[0] * (W / w)
    place -= place.min(axis=0)
    tall, wide = int(math.ceil(place[:, 0].max() + H)), int(math.ceil(place[:, 1].max() + W))
    k = max(1.0, max(tall, wide) / LONGEST)
    if k > 1:
        pics = [imageio.shrink(p, int(max(H, W) / k)) for p in pics]
        H, W = pics[0].shape[:2]
        place = place / k
        tall, wide = int(place[:, 0].max() + H + 1), int(place[:, 1].max() + W + 1)
    acc, tot = np.zeros((tall + 1, wide + 1, 3), F), np.zeros((tall + 1, wide + 1, 1), F)
    ry, rx = np.minimum(np.arange(H) + 1, H - np.arange(H)), np.minimum(np.arange(W) + 1, W - np.arange(W))
    soft = np.minimum.outer(np.minimum(ry / (H * 0.12), 1), np.ones(W)) * np.minimum(rx / (W * 0.12), 1)[None, :]
    soft = (soft.astype(F) ** 2)[..., None] + F(1e-4)
    for i in np.argsort(np.hypot(*(d - d.mean(axis=0)).T)):                  # from the middle outwards
        say('Blending', int(i), n)
        y, x = place[i]
        y0, x0 = int(y), int(x)
        yy, xx = np.mgrid[0:H, 0:W].astype(F)
        p = planetary.sample(pics[i], yy - F(y - y0), xx - F(x - x0)) if (y - y0) + (x - x0) > 0.05 else pics[i]
        there = tot[y0:y0 + H, x0:x0 + W]
        both = there[..., 0] > 0.05
        gain = 1.0
        if both.sum() > 400:
            old = (acc[y0:y0 + H, x0:x0 + W] / np.maximum(there, 1e-6))[both].mean(axis=1)
            new = p[both].mean(axis=1)
            lit = old > 0.5 * np.percentile(old, 90)
            gain = float(np.clip(np.median(old[lit]) / max(1e-4, float(np.median(new[lit]))), 0.6, 1.7)) if lit.any() else 1.0
        acc[y0:y0 + H, x0:x0 + W] += p * soft * gain
        tot[y0:y0 + H, x0:x0 + W] += soft
    out = acc / np.maximum(tot, 1e-6)
    out[tot[..., 0] == 0] = 0
    return np.clip(out[:tall, :wide], 0, 1), {'panels': n, 'joined': links, 'match': round(score, 2), 'pixels': [wide, tall], 'smaller': round(k, 2)}
