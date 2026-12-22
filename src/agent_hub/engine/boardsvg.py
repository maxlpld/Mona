"""0.26.2: Mona draws on the board. What she writes is a small SVG (every model knows it); here it becomes the strokes,
shapes and texts of a board — the same things a pen makes, so they can be moved, recoloured and erased one by one — and a
board becomes a picture without any browser (Pillow), so she sees what is on it at once."""
from __future__ import annotations

import base64
import io
import math
import re
import secrets
import xml.etree.ElementTree as ET

INK = {'auto': '#141414', 'red': '#c8372d', 'orange': '#d9822b', 'green': '#2e8b57', 'blue': '#2b62c4', 'violet': '#7a45b8', 'paper': '#ffffff'}
MAX_ITEMS, MAX_POINTS = 2000, 120_000
NUM = r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?'
INHERIT = ('stroke', 'fill', 'stroke-width', 'font-size', 'text-anchor', 'color')
SKIP = {'defs', 'title', 'desc', 'style', 'script', 'metadata', 'clippath', 'mask', 'marker', 'pattern', 'lineargradient', 'radialgradient', 'filter', 'symbol', 'foreignobject', 'image'}


def _f(v, default=0.0) -> float:
    m = re.match(r'\s*(' + NUM + ')', str(v if v is not None else ''))
    return float(m.group(1)) if m else default


def _mul(a, b):
    return (a[0] * b[0] + a[2] * b[1], a[1] * b[0] + a[3] * b[1], a[0] * b[2] + a[2] * b[3], a[1] * b[2] + a[3] * b[3], a[0] * b[4] + a[2] * b[5] + a[4], a[1] * b[4] + a[3] * b[5] + a[5])


def _transform(s: str):
    m = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    for name, args in re.findall(r'(\w+)\s*\(([^)]*)\)', s or ''):
        v = [float(x) for x in re.findall(NUM, args)]
        if name == 'translate' and v:
            m = _mul(m, (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0))
        elif name == 'scale' and v:
            m = _mul(m, (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0))
        elif name == 'rotate' and v:
            c, s_ = math.cos(math.radians(v[0])), math.sin(math.radians(v[0]))
            r = (c, s_, -s_, c, 0, 0)
            m = _mul(m, _mul(_mul((1, 0, 0, 1, v[1], v[2]), r), (1, 0, 0, 1, -v[1], -v[2])) if len(v) > 2 else r)
        elif name == 'matrix' and len(v) == 6:
            m = _mul(m, tuple(v))
        elif name == 'skewX' and v:
            m = _mul(m, (1, 0, math.tan(math.radians(v[0])), 1, 0, 0))
        elif name == 'skewY' and v:
            m = _mul(m, (1, math.tan(math.radians(v[0])), 0, 1, 0, 0))
    return m


def color(value: str, current: str = 'auto') -> str:
    """'' for none; a colour of the board when it is close to one (it then fits light and dark), else #rrggbb."""
    v = str(value or '').strip().lower()
    if v in ('none', 'transparent'):
        return ''
    if v in INK:
        return v
    if v in ('currentcolor', 'black', 'inherit', '') or v.startswith('url('):
        return current
    try:
        from PIL import ImageColor
        r, g, b = ImageColor.getrgb(v)[:3]
    except (ImportError, ValueError):
        m = re.fullmatch(r'#([0-9a-f]{3}|[0-9a-f]{6})', v)
        if not m:
            return current
        x = m.group(1) if len(m.group(1)) == 6 else ''.join(c * 2 for c in m.group(1))
        r, g, b = (int(x[i:i + 2], 16) for i in (0, 2, 4))
    if max(r, g, b) < 70 and max(r, g, b) - min(r, g, b) < 26:
        return 'auto'
    if min(r, g, b) > 246:
        return 'paper'
    for name, ink in INK.items():
        q = [int(ink[i:i + 2], 16) for i in (1, 3, 5)]
        if math.dist((r, g, b), q) < 45:
            return name
    return f'#{r:02x}{g:02x}{b:02x}'


# ---------------------------------------------------------------- paths
def _arc(p0, rx, ry, phi, large, sweep, p1, n=0):
    """An elliptical arc of a path as points (SVG 1.1, F.6)."""
    if not rx or not ry or p0 == p1:
        return [p1]
    rx, ry, phi = abs(rx), abs(ry), math.radians(phi)
    c, s = math.cos(phi), math.sin(phi)
    dx, dy = (p0[0] - p1[0]) / 2, (p0[1] - p1[1]) / 2
    x, y = c * dx + s * dy, -s * dx + c * dy
    k = x * x / (rx * rx) + y * y / (ry * ry)
    if k > 1:
        rx, ry = rx * math.sqrt(k), ry * math.sqrt(k)
    q = rx * rx * y * y + ry * ry * x * x
    f = math.sqrt(max(0.0, (rx * rx * ry * ry - q) / q)) if q else 0.0
    if large == sweep:
        f = -f
    cx_, cy_ = f * rx * y / ry, -f * ry * x / rx
    cx, cy = c * cx_ - s * cy_ + (p0[0] + p1[0]) / 2, s * cx_ + c * cy_ + (p0[1] + p1[1]) / 2
    a = math.atan2((y - cy_) / ry, (x - cx_) / rx)
    d = math.atan2((-y - cy_) / ry, (-x - cx_) / rx) - a
    if sweep and d < 0:
        d += 2 * math.pi
    if not sweep and d > 0:
        d -= 2 * math.pi
    n = n or max(4, min(72, int(abs(d) * max(8.0, math.sqrt(max(rx, ry)) * 2))))
    out = [(cx + c * rx * math.cos(a + d * i / n) - s * ry * math.sin(a + d * i / n), cy + s * rx * math.cos(a + d * i / n) + c * ry * math.sin(a + d * i / n)) for i in range(1, n)]
    return out + [p1]


def _curve(pts):
    n = max(4, min(60, int(sum(math.dist(a, b) for a, b in zip(pts, pts[1:])) / 4)))
    out = []
    for i in range(1, n + 1):
        t, q = i / n, pts
        while len(q) > 1:
            q = [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(q, q[1:])]
        out.append(q[0])
    return out


def path(d: str) -> list[tuple[list, bool]]:
    """[(points, closed)] of a path."""
    subs, pts, cur, start, last, prev = [], [], (0.0, 0.0), (0.0, 0.0), None, ''
    size = {'M': 2, 'L': 2, 'H': 1, 'V': 1, 'C': 6, 'S': 4, 'Q': 4, 'T': 2, 'A': 7, 'Z': 0}
    for cmd, body in re.findall(r'([MmLlHhVvCcSsQqTtAaZz])([^MmLlHhVvCcSsQqTtAaZz]*)', d or ''):
        C, rel = cmd.upper(), cmd.islower()
        if C == 'A':                                             # flags may be written without spaces: a5 5 0 01 10 10
            one = rf'\s*,?\s*({NUM})'
            v = [float(x) for g in re.findall(one * 3 + r'\s*,?\s*([01])\s*,?\s*([01])' + one * 2, body) for x in g]
        else:
            v = [float(x) for x in re.findall(NUM, body)]
        if C == 'Z':
            if pts:
                subs.append((pts, True))
            pts, cur, last, prev = [], start, None, 'Z'
            continue
        for i in range(0, len(v) - size[C] + 1, size[C]):
            a = v[i:i + size[C]]
            ox, oy = cur if rel else (0.0, 0.0)
            if C == 'M' and i == 0:
                if len(pts) > 1:
                    subs.append((pts, False))
                cur = start = (a[0] + ox, a[1] + oy)
                pts, last, prev = [cur], None, 'M'
                continue
            if not pts:
                pts = [cur]
            if C in 'ML':
                new = [(a[0] + ox, a[1] + oy)]
            elif C == 'H':
                new = [(a[0] + ox, cur[1])]
            elif C == 'V':
                new = [(cur[0], a[0] + oy)]
            elif C in 'CSQT':
                p = [(a[j] + ox, a[j + 1] + oy) for j in range(0, len(a), 2)]
                if C in 'ST':
                    p.insert(0, (2 * cur[0] - last[0], 2 * cur[1] - last[1]) if last and prev in ('CS' if C == 'S' else 'QT') else cur)
                last = p[-2]
                new = _curve([cur, *p])
            else:
                new = _arc(cur, a[0], a[1], a[2], a[3] != 0, a[4] != 0, (a[5] + ox, a[6] + oy))
            if C not in 'CSQT':
                last = None
            prev = C
            pts += new
            cur = new[-1]
    if len(pts) > 1:
        subs.append((pts, False))
    return subs


# ---------------------------------------------------------------- the drawing
def _width(line: str, size: float) -> float:
    return sum(0.32 if c in 'iljtfrI.,:;\'| ()' else 0.86 if c in 'mwMW@' else 0.66 if c.isupper() else 0.55 for c in line) * size


def items_of(svg: str) -> list[dict]:
    """The things of a board that an SVG draws, in the coordinates of the SVG."""
    src = re.sub(r'<\?xml.*?\?>', '', str(svg or ''), flags=re.S).strip()
    src = re.sub(r'<!--.*?-->', '', src, flags=re.S)
    if '<!' in src:
        raise ValueError('a plain SVG without a DOCTYPE')
    if not src.startswith('<svg'):
        src = '<svg xmlns="http://www.w3.org/2000/svg">' + src + '</svg>'
    if 'xlink:' in src and 'xmlns:xlink' not in src:
        src = src.replace('<svg', '<svg xmlns:xlink="http://www.w3.org/1999/xlink"', 1)
    try:
        root = ET.fromstring(src)
    except ET.ParseError as exc:
        raise ValueError(f'this SVG cannot be read: {exc}') from exc
    out: list[dict] = []

    def style(el, up):
        st = {k: up[k] for k in INHERIT if k in up}
        own = {k: v for k, v in el.attrib.items() if k in INHERIT}
        own.update({k.strip(): v.strip() for k, v in (p.split(':', 1) for p in (el.get('style') or '').split(';') if ':' in p) if k.strip() in INHERIT})
        st.update(own)
        return st

    def paint(st, m):
        cur = color(st.get('color', ''), 'auto')
        stroke, fill = st.get('stroke'), st.get('fill')
        s = color(stroke, cur) if stroke is not None else ''
        f = color(fill, cur) if fill is not None else ''
        if stroke is None and fill is None:
            s = 'auto'                                           # nothing said: a line, not a black area
        return s, f, max(0.6, _f(st.get('stroke-width'), 2.5) * math.sqrt(abs(m[0] * m[3] - m[1] * m[2])))

    def at(m, p):
        return m[0] * p[0] + m[2] * p[1] + m[4], m[1] * p[0] + m[3] * p[1] + m[5]

    def stroke(points, closed, st, m, arrow=False):
        s, f, w = paint(st, m)
        p = [at(m, q) for q in points]
        if closed and p[0] != p[-1]:
            p.append(p[0])
        if not s and not f:
            return
        long = []                                                # corners stay corners: a curve is drawn through the points
        for a, b in zip(p, p[1:]):
            n = max(1, min(40, int(math.dist(a, b) / 12)))
            long += [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n)]
            if n > 1 or math.dist(a, b) > 6:
                long += [b]
        long.append(p[-1])
        it = {'type': 'pen', 'tool': 'pen', 'color': s or f, 'size': round(max(0.6, (w - 0.5) / 0.825), 2) if s else 0, 'pts': [v for q in long for v in (round(q[0], 1), round(q[1], 1), 0.5)]}
        if f and len(p) > 2:
            it['fill'] = f
        elif not s:
            return
        out.append(it)
        if arrow and s and len(p) > 1:
            tail = next((q for q in reversed(p[:-1]) if math.dist(q, p[-1]) > 6), p[0])
            out.append({'type': 'arrow', 'color': s, 'size': round(w, 2), 'x1': round(tail[0], 1), 'y1': round(tail[1], 1), 'x2': round(p[-1][0], 1), 'y2': round(p[-1][1], 1)})

    def shape(kind, x1, y1, x2, y2, st, m):
        s, f, w = paint(st, m)
        if s or f:
            a, b = at(m, (x1, y1)), at(m, (x2, y2))
            out.append({'type': kind, 'color': s or f, 'size': round(w, 2) if s else 0, 'x1': round(a[0], 1), 'y1': round(a[1], 1), 'x2': round(b[0], 1), 'y2': round(b[1], 1), **({'fill': f} if f else {})})

    def label(line, x, y, st, m):
        if not line.strip():
            return
        k = math.sqrt(abs(m[0] * m[3] - m[1] * m[2])) or 1
        size = max(5.0, min(400.0, _f(st.get('font-size'), 16) * k))
        px, py = at(m, (x, y))
        px -= {'middle': 0.5, 'end': 1.0}.get(st.get('text-anchor', ''), 0) * _width(line, size)
        out.append({'type': 'text', 'color': (color(st['fill'], 'auto') if st.get('fill') else '') or 'auto', 'size': round(size, 1), 'x': round(px, 1), 'y': round(py - size * 0.95, 1), 'text': line.strip()})

    def walk(el, m, up, depth=0):
        tag = str(el.tag).split('}')[-1].lower() if isinstance(el.tag, str) else ''
        if not tag or tag in SKIP or el.get('display') == 'none' or depth > 40:
            return
        if len(out) > MAX_ITEMS or sum(len(i.get('pts', ())) for i in out[-1:]) > MAX_POINTS * 3:
            raise ValueError('too much for one drawing: draw it in parts')
        st = style(el, up)
        if el.get('transform'):
            m = _mul(m, _transform(el.get('transform')))
        straight = abs(m[1]) < 1e-6 and abs(m[2]) < 1e-6
        g = lambda k, d=0.0: _f(el.get(k), d)                     # noqa: E731
        arrow = bool(el.get('marker-end')) or 'marker-end' in (el.get('style') or '')
        if tag == 'path':
            for pts, closed in path(el.get('d') or ''):
                stroke(pts, closed, st, m, arrow and not closed)
        elif tag in ('polyline', 'polygon'):
            v = [float(x) for x in re.findall(NUM, el.get('points') or '')]
            pts = list(zip(v[::2], v[1::2]))
            if len(pts) > 1:
                stroke(pts, tag == 'polygon', st, m, arrow and tag == 'polyline')
        elif tag == 'line':
            shape('arrow' if arrow else 'line', g('x1'), g('y1'), g('x2'), g('y2'), {**st, 'fill': 'none', 'stroke': st.get('stroke') or 'auto'}, m)
        elif tag == 'rect':
            x, y, w, h = g('x'), g('y'), g('width'), g('height')
            r = min(_f(el.get('rx') or el.get('ry')), w / 2, h / 2)
            if straight and r <= 8:
                shape('rect', x, y, x + w, y + h, st, m)
            else:
                stroke(path(f'M{x + r} {y}H{x + w - r}' + (f'A{r} {r} 0 0 1 {x + w} {y + r}' if r else '') + f'V{y + h - r}' + (f'A{r} {r} 0 0 1 {x + w - r} {y + h}' if r else '') + f'H{x + r}'
                            + (f'A{r} {r} 0 0 1 {x} {y + h - r}' if r else '') + f'V{y + r}' + (f'A{r} {r} 0 0 1 {x + r} {y}' if r else '') + 'Z')[0][0], True, st, m)
        elif tag in ('circle', 'ellipse'):
            rx, ry = (g('r'), g('r')) if tag == 'circle' else (g('rx'), g('ry'))
            cx, cy = g('cx'), g('cy')
            if straight:
                shape('ellipse', cx - rx, cy - ry, cx + rx, cy + ry, st, m)
            elif rx and ry:
                stroke([(cx + rx * math.cos(i * math.pi / 24), cy + ry * math.sin(i * math.pi / 24)) for i in range(48)], True, st, m)
        elif tag == 'text':
            x, y = g('x') + g('dx'), g('y') + g('dy')
            size = _f(st.get('font-size'), 16)
            line = re.sub(r'\s+', ' ', el.text or '')
            for t in el:
                if str(t.tag).split('}')[-1].lower() == 'tspan':
                    if t.get('x') is not None or t.get('y') is not None or t.get('dy'):
                        label(line, x, y, st, m)
                        dy = str(t.get('dy') or '0')
                        x, y = _f(t.get('x'), x), _f(t.get('y'), y) + _f(dy) * (size if dy.endswith('em') else 1)
                        line = ''
                    line += re.sub(r'\s+', ' ', ''.join(t.itertext()))
                line += re.sub(r'\s+', ' ', t.tail or '')
            label(line, x, y, st, m)
        else:
            for c in el:
                walk(c, m, st, depth + 1)

    walk(root, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0), {})
    if sum(len(i.get('pts', ())) for i in out) > MAX_POINTS * 3:
        raise ValueError('too much for one drawing: draw it in parts')
    if not out:
        raise ValueError('there is nothing to draw in this SVG (path, line, polyline, polygon, rect, circle, ellipse and text are drawn)')
    return out


def bounds(it: dict) -> tuple[float, float, float, float]:
    if it.get('type') == 'pen' and it.get('pts'):
        w = it.get('size', 1) * (2.6 if it.get('tool') == 'marker' else 1)
        return min(it['pts'][0::3]) - w, min(it['pts'][1::3]) - w, max(it['pts'][0::3]) + w, max(it['pts'][1::3]) + w
    if it.get('type') == 'text':
        lines, s = str(it.get('text') or '').split('\n'), it.get('size', 16)
        return it['x'], it['y'], it['x'] + max(20.0, *(_width(x, s) for x in lines)) + 4, it['y'] + len(lines) * s * 1.35 + 4
    if it.get('type') == 'image':
        return it['x'], it['y'], it['x'] + it['w'], it['y'] + it['h']
    s = it.get('size', 1) + (8 if it.get('type') == 'arrow' else 0)
    return min(it['x1'], it['x2']) - s, min(it['y1'], it['y2']) - s, max(it['x1'], it['x2']) + s, max(it['y1'], it['y2']) + s


def around(items) -> tuple[float, float, float, float]:
    b = [bounds(i) for i in items]
    return min(x[0] for x in b), min(x[1] for x in b), max(x[2] for x in b), max(x[3] for x in b)


def placed(items: list[dict], there: list[dict], x=None, y=None, width=None, exact=False) -> list[dict]:
    """The drawing on the board: where it was asked for, or in the free space below what is there."""
    group = 'm' + secrets.token_hex(3)
    k, dx, dy = 1.0, 0.0, 0.0
    if not exact:
        b = around(items)
        if width:
            k = max(0.02, min(50.0, float(width) / max(1.0, b[2] - b[0])))
        if x is None or y is None:
            old = around(there) if there else None
            x = (old[0] if old else 0.0) if x is None else x
            y = (old[3] + 40 if old else 0.0) if y is None else y
        dx, dy = float(x) - b[0] * k, float(y) - b[1] * k
    out = []
    for it in items:
        n = dict(it, id=secrets.token_hex(5), by='mona', g=group)
        for key in ('x', 'x1', 'x2'):
            if key in n:
                n[key] = round(n[key] * k + dx, 1)
        for key in ('y', 'y1', 'y2'):
            if key in n:
                n[key] = round(n[key] * k + dy, 1)
        if 'pts' in n:
            n['pts'] = [v if i % 3 == 2 else round(v * k + (dx if i % 3 == 0 else dy), 1) for i, v in enumerate(n['pts'])]
        n['size'] = round(n['size'] * k, 2) if n['type'] == 'text' or k < 1 else n['size']
        out.append(n)
    return out


# ---------------------------------------------------------------- a picture of a board
def render(items: list[dict], side: int = 1600) -> tuple[bytes, tuple]:
    """(PNG, the part of the board it shows). Like the picture the board page makes, without a browser."""
    from PIL import Image, ImageDraw, ImageFont
    items = [i for i in items if isinstance(i, dict) and i.get('type')]
    b = around(items)
    b = (b[0] - 24, b[1] - 24, b[2] + 24, b[3] + 24)
    w, h = b[2] - b[0], b[3] - b[1]
    k = min(2.0, side / max(w, h)) * 2                            # drawn twice as large, then made smaller: smooth lines
    img = Image.new('RGB', (max(2, round(w * k)), max(2, round(h * k))), '#ffffff')
    d = ImageDraw.Draw(img)

    def X(x, y):
        return (x - b[0]) * k, (y - b[1]) * k

    def ink(c):
        return INK.get(c or 'auto', c)

    def line(pts, width, c):
        if len(pts) > 1:
            d.line(pts, fill=c, width=max(1, round(width)), joint='curve')
        r = width / 2
        for p in (pts[0], pts[-1]):
            d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=c)

    for it in items:
        c, t = ink(it.get('color')), it['type']
        try:
            if t == 'pen':
                pts = [X(it['pts'][i], it['pts'][i + 1]) for i in range(0, len(it['pts']) - 2, 3)]
                if it.get('tool') == 'marker':
                    over = Image.new('L', img.size, 0)
                    ImageDraw.Draw(over).line(pts if len(pts) > 1 else pts * 2, fill=82, width=round(it['size'] * 5.2 * k), joint='curve')
                    img.paste(Image.new('RGB', img.size, c), (0, 0), over)
                    continue
                if it.get('fill') and len(pts) > 2:
                    d.polygon(pts, fill=ink(it['fill']))
                if it.get('size', 0) > 0:
                    press = it['pts'][2::3]
                    line(pts, (it['size'] * (0.35 + 0.95 * sum(press) / len(press)) + 0.5) * k, c)
            elif t == 'text':
                font = ImageFont.load_default(max(6, it['size'] * k))
                for i, row in enumerate(str(it.get('text') or '').split('\n')):
                    d.text(X(it['x'], it['y'] + 2 + i * it['size'] * 1.35), row, fill=c, font=font)
            elif t == 'image':
                raw = base64.b64decode(str(it.get('src') or '').split(',', 1)[1])
                pic = Image.open(io.BytesIO(raw)).convert('RGBA').resize((max(1, round(it['w'] * k)), max(1, round(it['h'] * k))))
                img.paste(pic, tuple(round(v) for v in X(it['x'], it['y'])), pic)
            else:
                p, q = X(it['x1'], it['y1']), X(it['x2'], it['y2'])
                box = (min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1]))
                wide = max(1, round(it.get('size', 1) * k)) if it.get('size', 1) > 0 else 0
                fill = ink(it['fill']) if it.get('fill') else None
                if t == 'rect':
                    d.rounded_rectangle(box, radius=min(6 * k, (box[2] - box[0]) / 4, (box[3] - box[1]) / 4), fill=fill, outline=c if wide else None, width=wide)
                elif t == 'ellipse':
                    d.ellipse(box, fill=fill, outline=c if wide else None, width=wide)
                else:
                    line([p, q], wide or 1, c)
                    if t == 'arrow':
                        a, n = math.atan2(q[1] - p[1], q[0] - p[0]), (8 + it['size'] * 2.5) * k
                        for s in (-0.45, 0.45):
                            line([q, (q[0] - n * math.cos(a + s), q[1] - n * math.sin(a + s))], wide or 1, c)
        except (KeyError, ValueError, IndexError, OSError, TypeError):
            continue                                              # one odd thing does not hide the others
    img = img.resize((max(1, img.width // 2), max(1, img.height // 2)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, 'PNG')
    return buf.getvalue(), b
