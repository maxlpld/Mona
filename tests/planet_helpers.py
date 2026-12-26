"""A made-up planet video for the stacking tests (0.30): a banded planet with a spot and a moon, drifting across an
untracked field (entering and leaving it), each frame blurred and wobbled by a different "seeing", with noise."""
from __future__ import annotations

import struct

import numpy as np


def planet(size: int = 96) -> np.ndarray:
    """The true picture: a disc with bands, a spot and darker limbs (RGB, 0..1, on black)."""
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    c = (size - 1) / 2
    r = size * 0.42
    d = np.hypot(x - c, (y - c) / 0.94) / r                      # a little flattened
    disc = d < 1
    limb = np.clip(1 - d ** 2, 0, 1) ** 0.35
    bands = 0.75 + 0.18 * np.sin((y - c) / r * 9.0) + 0.07 * np.sin((y - c) / r * 23.0 + x / r * 1.3)
    spot = np.exp(-(((x - c - r * 0.35) / (r * 0.12)) ** 2 + ((y - c - r * 0.3) / (r * 0.07)) ** 2))
    base = np.stack([0.95 * bands - 0.25 * spot * 0 + 0.2 * spot, 0.82 * bands - 0.15 * spot, 0.62 * bands - 0.3 * spot], axis=-1)
    return np.clip(base * (limb * disc)[..., None], 0, 1).astype(np.float32)


def _blur(a, s):
    if s < 0.3:
        return a
    k = np.arange(-int(3 * s) - 1, int(3 * s) + 2)
    g = np.exp(-k ** 2 / (2 * s * s))
    g /= g.sum()
    out = a
    for axis in (0, 1):
        out = np.apply_along_axis(lambda v: np.convolve(v, g, mode='same'), axis, out)
    return out


def frames(n=60, h=180, w=320, size=96, seed=7, drift=True):
    """→ (list of uint8 (h, w, 3) frames, the true planet, list of its true centres (y, x) or None)."""
    rng = np.random.default_rng(seed)
    truth = planet(size)
    out, centres = [], []
    for i in range(n):
        t = i / max(1, n - 1)
        if drift:                                                  # untracked: from left to right, a little down
            cx, cy = -size * 0.2 + t * (w + size * 0.4), h * 0.45 + t * 12
        else:
            cx, cy = w / 2, h / 2
        cx += rng.normal(0, 1.5)
        cy += rng.normal(0, 1.5)
        seeing = rng.uniform(0.6, 2.8)
        p = _blur(truth, seeing)
        # local wobble: a smooth random displacement of up to about 1.5 pixels
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
        ph = rng.uniform(0, 6.3, 4)
        amp = rng.uniform(0, 1.5)
        dy = amp * np.sin(xx / size * 6 + ph[0]) * np.cos(yy / size * 5 + ph[1])
        dx = amp * np.cos(xx / size * 5 + ph[2]) * np.sin(yy / size * 6 + ph[3])
        sy, sx = np.clip(np.round(yy + dy), 0, size - 1).astype(int), np.clip(np.round(xx + dx), 0, size - 1).astype(int)
        p = p[sy, sx]
        img = np.zeros((h, w, 3), np.float32) + 0.02
        y0, x0 = int(round(cy - size / 2)), int(round(cx - size / 2))
        ys, xs = max(0, y0), max(0, x0)
        ye, xe = min(h, y0 + size), min(w, x0 + size)
        if ye > ys and xe > xs:
            img[ys:ye, xs:xe] += p[ys - y0:ye - y0, xs - x0:xe - x0]
        mx, my = int(cx + size * 0.9), int(cy - 6)                 # a moon
        if 1 <= mx < w - 2 and 1 <= my < h - 2:
            img[my - 1:my + 2, mx - 1:mx + 2] += 0.5
        img += rng.normal(0, 0.02, img.shape)
        out.append((np.clip(img, 0, 1) * 255).astype(np.uint8))
        inside = size * 0.6 < cx < w - size * 0.6          # whole, with room for the jitter
        centres.append((cy, cx) if inside else None)
    return out, truth, centres


def ser(frames_, colour=True) -> bytes:
    """A SER file (the planetary cameras' format) of 8-bit frames."""
    h, w = frames_[0].shape[:2]
    head = b'LUCAM-RECORDER' + struct.pack('<iiiiiii', 0, 100 if colour else 0, 0, w, h, 8, len(frames_))
    head += b'mona'.ljust(40, b' ') * 3 + struct.pack('<qq', 0, 0)
    assert len(head) == 178
    body = b''.join((f if colour else f[..., 1]).tobytes() for f in frames_)
    return head + body
