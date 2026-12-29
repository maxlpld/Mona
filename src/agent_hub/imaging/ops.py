"""What Mona (and the engine) can do to a picture document: pure functions on RGBA pictures (Pillow and numpy) and on
the SVG of the vector layers. The web editor has the same tools and many more; these are the ones that make sense
without a hand on the picture."""
from __future__ import annotations

import re

import numpy as np
from PIL import Image, ImageFilter

BLENDS = ('normal', 'multiply', 'screen', 'overlay', 'darken', 'lighten', 'color-dodge', 'color-burn', 'hard-light',
          'soft-light', 'difference', 'exclusion', 'hue', 'saturation', 'color', 'luminosity')
FILTERS = ('blur', 'sharpen', 'denoise', 'edges', 'emboss', 'pixelate', 'noise', 'vignette')
COLOUR = re.compile(r'^#?([0-9a-fA-F]{6}|[0-9a-fA-F]{8}|[0-9a-fA-F]{3})$')


class OpError(ValueError):
    pass


# ================================================================ SVG of the vector layers
_DANGER_TAGS = re.compile(r'<\s*(script|foreignObject|iframe|object|embed|audio|video|style)\b[^>]*>.*?<\s*/\s*\1\s*>|'
                          r'<\s*(script|foreignObject|iframe|object|embed|audio|video|style)\b[^>]*/?>', re.I | re.S)
_ON_ATTR = re.compile(r'\s+on[a-z]+\s*=\s*("[^"]*"|\'[^\']*\'|[^\s>]+)', re.I)
_HREF = re.compile(r'\s+((?:xlink:)?href)\s*=\s*("([^"]*)"|\'([^\']*)\')', re.I)
_ID = re.compile(r'\bdata-id\s*=\s*"([^"]+)"')


def clean_svg(svg: str) -> str:
    """The inside of an <svg>: no script, no event handler, no link elsewhere (pictures inside stay as data: URLs)."""
    s = str(svg or '')
    s = re.sub(r'<\?xml[^>]*>|<!DOCTYPE[^>]*>|<!--.*?-->', '', s, flags=re.S)
    prev = None
    while prev != s:
        prev = s
        s = _DANGER_TAGS.sub('', s)
    s = _ON_ATTR.sub('', s)

    def href(m):
        v = m.group(3) if m.group(3) is not None else m.group(4)
        return m.group(0) if v.startswith('data:image/') or v.startswith('#') else ''
    s = _HREF.sub(href, s)
    s = re.sub(r'javascript:', '', s, flags=re.I)
    return s.strip()


def inner_svg(document: str) -> tuple[str, float, float]:
    """An SVG file → (what is inside its <svg>, width, height), for a vector layer."""
    s = clean_svg(document)
    m = re.search(r'<svg\b([^>]*)>(.*)</svg\s*>', s, re.S | re.I)
    if not m:
        return s, 0.0, 0.0
    attrs, body = m.group(1), m.group(2)

    def num(name):
        a = re.search(name + r'\s*=\s*"([\d.]+)', attrs)
        return float(a.group(1)) if a else 0.0
    w, hh = num(r'\bwidth'), num(r'\bheight')
    vb = re.search(r'viewBox\s*=\s*"([-\d.eE]+)[ ,]+([-\d.eE]+)[ ,]+([-\d.eE]+)[ ,]+([-\d.eE]+)"', attrs)
    if vb:
        x0, y0, vw, vh = (float(v) for v in vb.groups())
        if not w or not hh:
            w, hh = vw, vh
        if (x0, y0, vw, vh) != (0, 0, w, hh) and vw and vh:
            body = f'<g transform="scale({w / vw:.6g} {hh / vh:.6g}) translate({-x0:.6g} {-y0:.6g})">{body}</g>'
    return body.strip(), w, hh


def svg_ids(svg: str) -> list[str]:
    return _ID.findall(svg or '')


def remove_ids(svg: str, ids) -> str:
    """Take away the elements (top-level of a layer) with these data-id."""
    out = svg or ''
    for i in ids:
        pat = re.compile(r'<(\w+)\b[^>]*\bdata-id\s*=\s*"' + re.escape(str(i)) + r'"[^>]*?(/>|>.*?</\1\s*>)', re.S)
        out = pat.sub('', out, count=1)
    return out


def wrap(svg: str, transform: str) -> str:
    """Move every top-level shape of a layer by a transform (put before its own), so each stays a shape of its own."""
    return _top_level(svg or '', lambda tag: _prepend_transform(tag, transform))


def _prepend_transform(tag: str, transform: str) -> str:
    m = re.search(r'\stransform\s*=\s*"([^"]*)"', tag)
    if m:
        return tag[:m.start()] + f' transform="{transform} {m.group(1)}"' + tag[m.end():]
    return re.sub(r'^<(\w+)', lambda x: f'<{x.group(1)} transform="{transform}"', tag, count=1)


def _top_level(svg: str, change) -> str:
    depth, out, pos = 0, [], 0
    for m in re.finditer(r'<(/?)(\w+)\b[^>]*?(/?)>', svg):
        out.append(svg[pos:m.start()])
        tag = m.group(0)
        if m.group(1):
            depth -= 1
        else:
            if depth == 0:
                tag = change(tag)
            if not m.group(3):
                depth += 1
        out.append(tag)
        pos = m.end()
    out.append(svg[pos:])
    return ''.join(out)


def tag_ids(svg: str, prefix: str) -> str:
    """Give every top-level element without a data-id one, so the user can pick and move it."""
    n = [0]

    def add(tag):
        if 'data-id' in tag:
            return tag
        n[0] += 1
        return re.sub(r'^<(\w+)', lambda m: f'<{m.group(1)} data-id="{prefix}{n[0]}"', tag, count=1)
    return _top_level(svg, add)


# ================================================================ colours
def colour(value, default=(0, 0, 0, 255)) -> tuple[int, int, int, int]:
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        v = [int(max(0, min(255, round(float(x))))) for x in value[:4]]
        return tuple(v + [255] * (4 - len(v)))  # type: ignore[return-value]
    s = str(value or '').strip()
    named = {'black': '000000', 'white': 'ffffff', 'red': 'e03131', 'green': '2f9e44', 'blue': '1971c2', 'orange': 'f08c00',
             'yellow': 'fab005', 'violet': '7048e8', 'grey': '868e96', 'gray': '868e96', 'transparent': '00000000'}
    s = named.get(s.lower(), s)
    m = COLOUR.match(s)
    if not m:
        return default
    hx = m.group(1)
    if len(hx) == 3:
        hx = ''.join(c * 2 for c in hx)
    vals = [int(hx[i:i + 2], 16) for i in range(0, len(hx), 2)]
    return tuple(vals + [255] * (4 - len(vals)))  # type: ignore[return-value]


# ================================================================ masks
def mask_for(size, box=None, polygon=None, ellipse=None) -> Image.Image:
    from PIL import ImageDraw
    w, hh = size
    m = Image.new('L', (w, hh), 0)
    d = ImageDraw.Draw(m)
    if polygon:
        pts = [(float(p[0]), float(p[1])) for p in polygon if len(p) >= 2]
        if len(pts) >= 3:
            d.polygon(pts, fill=255)
    elif ellipse:
        d.ellipse([float(v) for v in ellipse[:4]], fill=255)
    elif box:
        x0, y0, x1, y1 = (float(v) for v in box[:4])
        d.rectangle([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)], fill=255)
    else:
        m.paste(255, (0, 0, w, hh))
    return m


def _region_args(a: dict) -> dict:
    return {'box': a.get('box'), 'polygon': a.get('polygon'), 'ellipse': a.get('ellipse')}


def _has_region(a: dict) -> bool:
    return any(a.get(k) for k in ('box', 'polygon', 'ellipse'))


def masked(old: Image.Image, new: Image.Image, mask: Image.Image | None) -> Image.Image:
    if mask is None:
        return new
    return Image.composite(new, old, mask)


# ================================================================ adjustments
def _rgb(im: Image.Image) -> tuple[np.ndarray, np.ndarray]:
    a = np.asarray(im.convert('RGBA'), dtype=np.float32) / 255.0
    return a[..., :3], a[..., 3:]


def _image(rgb: np.ndarray, alpha: np.ndarray) -> Image.Image:
    out = np.concatenate([np.clip(rgb, 0, 1), alpha], axis=-1)
    return Image.fromarray((out * 255 + 0.5).astype(np.uint8), 'RGBA')


def _hsv_shift(rgb: np.ndarray, hue_deg: float, sat: float) -> np.ndarray:
    # through the YIQ-like rotation: cheap and smooth
    if hue_deg:
        t = np.deg2rad(hue_deg)
        c, s = np.cos(t), np.sin(t)
        m = np.array([[0.299 + 0.701 * c + 0.168 * s, 0.587 - 0.587 * c + 0.330 * s, 0.114 - 0.114 * c - 0.497 * s],
                      [0.299 - 0.299 * c - 0.328 * s, 0.587 + 0.413 * c + 0.035 * s, 0.114 - 0.114 * c + 0.292 * s],
                      [0.299 - 0.300 * c + 1.250 * s, 0.587 - 0.588 * c - 1.050 * s, 0.114 + 0.886 * c - 0.203 * s]], dtype=np.float32)
        rgb = rgb @ m.T
    if sat != 1:
        grey = (rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32))[..., None]
        rgb = grey + (rgb - grey) * sat
    return rgb


ADJUST_KEYS = ('brightness', 'contrast', 'saturation', 'hue', 'gamma', 'exposure', 'temperature', 'tint', 'invert',
               'grayscale', 'threshold', 'posterize', 'auto', 'sepia')


def adjust(im: Image.Image, a: dict) -> Image.Image:
    unknown = [k for k in a if k not in ADJUST_KEYS + ('op', 'layer', 'box', 'polygon', 'ellipse')]
    if unknown:
        raise OpError(f'unknown adjustments {unknown}; there are {list(ADJUST_KEYS)}')
    rgb, alpha = _rgb(im)
    if a.get('auto'):
        lo = np.percentile(rgb, 0.5, axis=(0, 1))
        hi = np.percentile(rgb, 99.5, axis=(0, 1))
        rgb = (rgb - lo) / np.maximum(hi - lo, 1e-3)
    if a.get('exposure'):
        rgb = rgb * (2.0 ** float(a['exposure']))
    if a.get('brightness'):
        rgb = rgb + float(a['brightness']) * 0.5
    if a.get('contrast'):
        c = float(a['contrast'])
        f = (1 + c) / (1 - min(c, 0.99)) if c > 0 else 1 + c
        rgb = (rgb - 0.5) * f + 0.5
    if a.get('gamma') and float(a['gamma']) > 0:
        rgb = np.clip(rgb, 0, 1) ** (1.0 / float(a['gamma']))
    if a.get('temperature') or a.get('tint'):
        t, ti = float(a.get('temperature') or 0), float(a.get('tint') or 0)
        rgb = rgb * np.array([1 + 0.2 * t, 1 - 0.15 * ti, 1 - 0.2 * t], dtype=np.float32)
    if a.get('hue') or a.get('saturation') not in (None, 1, 1.0):
        rgb = _hsv_shift(np.clip(rgb, 0, 1), float(a.get('hue') or 0), float(a.get('saturation', 1)))
    if a.get('sepia'):
        s = float(a['sepia'])
        m = np.array([[0.393, 0.769, 0.189], [0.349, 0.686, 0.168], [0.272, 0.534, 0.131]], dtype=np.float32)
        rgb = rgb * (1 - s) + (np.clip(rgb, 0, 1) @ m.T) * s
    if a.get('grayscale'):
        g = (np.clip(rgb, 0, 1) @ np.array([0.299, 0.587, 0.114], dtype=np.float32))[..., None]
        rgb = np.repeat(g, 3, axis=-1)
    if a.get('invert'):
        rgb = 1 - np.clip(rgb, 0, 1)
    if a.get('threshold') not in (None, False, ''):
        g = (np.clip(rgb, 0, 1) @ np.array([0.299, 0.587, 0.114], dtype=np.float32))[..., None]
        rgb = np.repeat((g >= float(a['threshold'])).astype(np.float32), 3, axis=-1)
    if a.get('posterize'):
        n = max(2, int(a['posterize']))
        rgb = np.round(np.clip(rgb, 0, 1) * (n - 1)) / (n - 1)
    return _image(rgb, alpha)


def filter_(im: Image.Image, a: dict) -> Image.Image:
    name = str(a.get('name') or '')
    if name not in FILTERS:
        raise OpError(f'unknown filter “{name}”; there are {list(FILTERS)}')
    r = float(a.get('radius') or a.get('amount') or 2)
    rgba = im.convert('RGBA')
    if name == 'blur':
        return rgba.filter(ImageFilter.GaussianBlur(max(0.1, r)))
    if name == 'sharpen':
        return rgba.filter(ImageFilter.UnsharpMask(radius=max(0.5, r), percent=int(float(a.get('percent') or 120)), threshold=2))
    if name == 'denoise':
        size = max(3, int(r) // 2 * 2 + 1)
        return rgba.filter(ImageFilter.MedianFilter(min(size, 9)))
    if name == 'edges':
        rgb = rgba.convert('RGB').filter(ImageFilter.FIND_EDGES)
        out = rgb.convert('RGBA')
        out.putalpha(rgba.getchannel('A'))
        return out
    if name == 'emboss':
        out = rgba.convert('RGB').filter(ImageFilter.EMBOSS).convert('RGBA')
        out.putalpha(rgba.getchannel('A'))
        return out
    if name == 'pixelate':
        n = max(2, int(r))
        w, hh = rgba.size
        return rgba.resize((max(1, w // n), max(1, hh // n)), Image.BILINEAR).resize((w, hh), Image.NEAREST)
    if name == 'noise':
        rgb, alpha = _rgb(rgba)
        rng = np.random.default_rng(int(a.get('seed') or 1))
        rgb = rgb + rng.normal(0, min(1.0, r / 40.0), rgb.shape).astype(np.float32)
        return _image(rgb, alpha)
    # vignette
    rgb, alpha = _rgb(rgba)
    hh, w = rgb.shape[:2]
    yy, xx = np.mgrid[0:hh, 0:w].astype(np.float32)
    d = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - hh / 2) / (hh / 2)) ** 2) / np.sqrt(2)
    strength = min(1.0, float(a.get('amount') or 0.5))
    rgb = rgb * (1 - strength * np.clip(d, 0, 1) ** 2)[..., None]
    return _image(rgb, alpha)


# ================================================================ healing: fill a region from what is around it
def heal(im: Image.Image, mask: Image.Image) -> Image.Image:
    """Fill the masked pixels smoothly from their surroundings (a pyramid of averages, then a little noise-free
    blending), so an object, a word or a stain disappears. OpenCV's inpainting is used when it is there."""
    rgba = np.asarray(im.convert('RGBA'), dtype=np.float32) / 255.0
    m = np.asarray(mask.convert('L'), dtype=np.float32) / 255.0 > 0.5
    if not m.any():
        return im
    try:
        import cv2  # type: ignore
        src = (rgba[..., :3] * 255).astype(np.uint8)[..., ::-1].copy()
        r = cv2.inpaint(src, m.astype(np.uint8) * 255, 5, cv2.INPAINT_TELEA)[..., ::-1].astype(np.float32) / 255.0
        out = rgba.copy()
        out[..., :3][m] = r[m]
        return Image.fromarray((np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8), 'RGBA')
    except Exception:
        pass
    known = (~m).astype(np.float32)
    levels = []
    img, wts = rgba * known[..., None], known
    while min(img.shape[:2]) > 4 and len(levels) < 12:
        levels.append((img, wts))
        hh, w = img.shape[:2]
        h2, w2 = hh // 2 * 2, w // 2 * 2
        a = img[:h2, :w2]
        b = wts[:h2, :w2]
        img = (a[0::2, 0::2] + a[1::2, 0::2] + a[0::2, 1::2] + a[1::2, 1::2])
        wts = (b[0::2, 0::2] + b[1::2, 0::2] + b[0::2, 1::2] + b[1::2, 1::2])
    filled = img / np.maximum(wts, 1e-6)[..., None]
    if (wts <= 0).any():
        mean = (img.sum(axis=(0, 1)) / max(wts.sum(), 1e-6))
        filled[wts <= 0] = mean
    for img_l, w_l in reversed(levels):
        hh, w = img_l.shape[:2]
        up = np.repeat(np.repeat(filled, 2, axis=0), 2, axis=1)
        up = np.pad(up, ((0, max(0, hh - up.shape[0])), (0, max(0, w - up.shape[1])), (0, 0)), mode='edge')[:hh, :w]
        here = img_l / np.maximum(w_l, 1e-6)[..., None]
        k = np.clip(w_l, 0, 1)[..., None]
        filled = here * k + up * (1 - k)
        # smooth the filled part with its neighbours so no blocks show
        sm = filled.copy()
        for _ in range(2):
            sm = (np.roll(sm, 1, 0) + np.roll(sm, -1, 0) + np.roll(sm, 1, 1) + np.roll(sm, -1, 1) + sm * 4) / 8
        filled = filled * k + sm * (1 - k)
    out = rgba.copy()
    out[m] = filled[m]
    out[..., 3][m] = np.maximum(out[..., 3][m], rgba[..., 3][~m].mean() if (~m).any() else 1)
    return Image.fromarray((np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8), 'RGBA')


# ================================================================ compositing (the picture without the browser)
def _blend(base: np.ndarray, top: np.ndarray, mode: str) -> np.ndarray:
    if mode == 'multiply':
        return base * top
    if mode == 'screen':
        return 1 - (1 - base) * (1 - top)
    if mode == 'overlay':
        return np.where(base < 0.5, 2 * base * top, 1 - 2 * (1 - base) * (1 - top))
    if mode == 'hard-light':
        return np.where(top < 0.5, 2 * base * top, 1 - 2 * (1 - base) * (1 - top))
    if mode == 'soft-light':
        return (1 - 2 * top) * base * base + 2 * top * base
    if mode == 'darken':
        return np.minimum(base, top)
    if mode == 'lighten':
        return np.maximum(base, top)
    if mode == 'difference':
        return np.abs(base - top)
    if mode == 'exclusion':
        return base + top - 2 * base * top
    if mode == 'color-dodge':
        return np.clip(base / np.maximum(1 - top, 1e-3), 0, 1)
    if mode == 'color-burn':
        return 1 - np.clip((1 - base) / np.maximum(top, 1e-3), 0, 1)
    return top


def composite(size, layers) -> Image.Image:
    """layers: [(RGBA picture, opacity, blend)] bottom first → one RGBA picture."""
    w, hh = size
    out = np.zeros((hh, w, 4), dtype=np.float32)
    for im, opacity, mode in layers:
        if im.size != (w, hh):
            im = im.resize((w, hh))
        top = np.asarray(im.convert('RGBA'), dtype=np.float32) / 255.0
        a = top[..., 3:] * float(opacity)
        base_rgb, base_a = out[..., :3], out[..., 3:]
        mixed = _blend(base_rgb, top[..., :3], mode) if mode in BLENDS[1:] else top[..., :3]
        mixed = mixed * base_a + top[..., :3] * (1 - base_a)          # over nothing: the colour itself
        out_a = a + base_a * (1 - a)
        out_rgb = (mixed * a + base_rgb * base_a * (1 - a)) / np.maximum(out_a, 1e-6)
        out = np.concatenate([out_rgb, out_a], axis=-1)
    return Image.fromarray((np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8), 'RGBA')


def render_svg(svg_inner: str, size) -> Image.Image | None:
    """A vector layer as pixels, when this computer can (cairosvg, or rsvg-convert); else None."""
    w, hh = size
    doc = f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{w}" height="{hh}" viewBox="0 0 {w} {hh}">{svg_inner}</svg>'
    try:
        import cairosvg  # type: ignore
        import io
        return Image.open(io.BytesIO(cairosvg.svg2png(bytestring=doc.encode('utf8')))).convert('RGBA')
    except Exception:
        pass
    import shutil
    import subprocess
    exe = shutil.which('rsvg-convert')
    if exe:
        try:
            import io
            r = subprocess.run([exe, '-w', str(w), '-h', str(hh)], input=doc.encode('utf8'), capture_output=True, timeout=30)
            if r.returncode == 0:
                return Image.open(io.BytesIO(r.stdout)).convert('RGBA')
        except Exception:
            pass
    return None
