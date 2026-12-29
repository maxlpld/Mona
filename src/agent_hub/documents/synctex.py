"""0.31.6: SyncTeX for the LaTeX page — from a line of a .tex file to its place in the PDF (forward), and from a
point of the PDF back to the file and line (inverse). Reads the ``.synctex.gz`` (or ``.synctex``) that pdfLaTeX,
XeLaTeX, LuaLaTeX, latexmk and Tectonic write with ``-synctex=1``; no other program is needed.

Positions are in PDF points (1/72 in) from the top-left corner of the page, as pdf.js draws it at scale 1.

The file (one line a record): a preamble (``Input:tag:path``, ``Unit:``, ``Magnification:``, ``X Offset:``,
``Y Offset:``), then ``Content:`` with pages between ``{n`` and ``}n``. Boxes: ``[tag,line:x,y:W,H,D`` (vbox) and
``(tag,line:x,y:W,H,D`` (hbox) closed by ``]`` / ``)``; ``v``/``h`` void boxes with the same fields; points:
``k`` kern, ``g`` glue, ``$`` math, ``x`` current (``tag,line:x,y``, a kern has ``:W`` too)."""
from __future__ import annotations

import gzip
import re
from dataclasses import dataclass, field
from pathlib import Path

SP_PER_BP = 65781.76            # scaled points in a PDF point (big point)

_REC = re.compile(r'^([\[(hvkg$x])(\d+),(-?\d+)(?:,\d+)?:(-?\d+),(-?\d+)(?::(-?\d+)(?:,(-?\d+),(-?\d+))?)?')


@dataclass
class Box:
    kind: str                   # '(' hbox, '[' vbox, 'h'/'v' void box, or a point: 'k', 'g', '$', 'x'
    tag: int
    line: int
    x: float                    # points; the left of the box
    y: float                    # the baseline
    w: float = 0.0
    h: float = 0.0              # above the baseline
    d: float = 0.0              # below it
    parent: int = -1            # the enclosing hbox, by index in the page


@dataclass
class Synctex:
    folder: Path
    inputs: dict[int, str] = field(default_factory=dict)
    pages: dict[int, list[Box]] = field(default_factory=dict)


def find(build: Path, stem: str) -> Path | None:
    for name in (stem + '.synctex.gz', stem + '.synctex'):
        p = build / name
        if p.is_file():
            return p
    return None


_cache: dict[str, tuple[float, Synctex]] = {}


def load(path: Path, folder: Path) -> Synctex:
    """Parsed once for each version of the file (a compile writes a new one)."""
    key = str(path)
    mtime = path.stat().st_mtime
    hit = _cache.get(key)
    if hit and hit[0] == mtime:
        return hit[1]
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt', encoding='utf8', errors='replace') as f:
        data = parse(f, folder)
    _cache.clear()                                   # one project at a time: little memory
    _cache[key] = (mtime, data)
    return data


def parse(lines, folder: Path) -> Synctex:
    out = Synctex(folder=Path(folder))
    unit, mag, xoff, yoff = 1.0, 1000.0, 0.0, 0.0
    page = None
    boxes: list[Box] = []
    stack: list[int] = []
    content = False
    for raw in lines:
        line = raw.rstrip('\n')
        if not line:
            continue
        if line.startswith('Input:'):
            _, tag, name = line.split(':', 2)
            out.inputs[int(tag)] = name
            continue
        if not content:
            if line.startswith('Unit:'):
                unit = float(line[5:] or 1)
            elif line.startswith('Magnification:'):
                mag = float(line[14:] or 1000)
            elif line.startswith('X Offset:'):
                xoff = float(line[9:] or 0)
            elif line.startswith('Y Offset:'):
                yoff = float(line[9:] or 0)
            elif line.startswith('Content:'):
                content = True
            continue
        c = line[0]
        if c == '{':
            page, boxes, stack = int(line[1:] or 0), [], []
            continue
        if c == '}':
            if page is not None:
                out.pages[page] = boxes
            page = None
            continue
        if c in ')]':
            if stack:
                stack.pop()
            continue
        if page is None:
            continue
        m = _REC.match(line)
        if not m:
            continue
        kind, tag, ln, x, y, w, hh, dd = m.groups()
        k = unit * mag / 1000.0 / SP_PER_BP

        def pt(v, off=0.0):
            return (float(v) + off) * k if v is not None else 0.0
        parent = stack[-1] if stack else -1
        box = Box(kind, int(tag), int(ln), pt(x, xoff), pt(y, yoff), pt(w), pt(hh), pt(dd), parent)
        boxes.append(box)
        if kind in '([':
            stack.append(len(boxes) - 1 if kind == '(' else (stack[-1] if stack else -1))
    return out


def _same(a: str, b: Path, folder: Path) -> bool:
    p = Path(a)
    if not p.is_absolute():
        p = folder / p
    try:
        return p.resolve() == b.resolve()
    except OSError:
        return False


def forward(data: Synctex, file: Path, line: int) -> list[dict]:
    """The places in the PDF made from ``line`` of ``file`` (the nearest line that has any, at most 20 below):
    ``[{page, x, y, w, h}]``, the boxes of the first page that shows it."""
    tags = {t for t, name in data.inputs.items() if _same(name, file, data.folder)}
    if not tags:
        return []
    for wanted in [line] + [line + i for i in range(1, 21)] + [line - i for i in range(1, 6)]:
        for page in sorted(data.pages):
            rects = []
            boxes = data.pages[page]
            for b in boxes:
                if b.tag in tags and b.line == wanted:
                    if b.kind in '(h' and b.w > 0:
                        rects.append({'page': page, 'x': b.x, 'y': b.y - b.h, 'w': b.w, 'h': max(b.h + b.d, 1.0)})
                    elif b.kind in 'kg$x' and b.parent >= 0:
                        p = boxes[b.parent]
                        rects.append({'page': page, 'x': p.x, 'y': p.y - p.h, 'w': max(p.w, 1.0), 'h': max(p.h + p.d, 1.0)})
            if rects:
                return _merge(rects)
    return []


def _merge(rects: list[dict]) -> list[dict]:
    """One rectangle for each line of text (boxes of the same line side by side become one)."""
    rows: list[dict] = []
    for r in sorted(rects, key=lambda r: (round(r['y'], 1), r['x'])):
        for row in rows:
            if abs(row['y'] - r['y']) < 2 and abs(row['h'] - r['h']) < 4:
                right = max(row['x'] + row['w'], r['x'] + r['w'])
                row['x'] = min(row['x'], r['x'])
                row['w'] = right - row['x']
                break
        else:
            rows.append(dict(r))
    return [r for r in rows if r['w'] < 2000][:40]


def inverse(data: Synctex, page: int, x: float, y: float) -> dict | None:
    """The file and line that made the point (``x``, ``y``) of ``page``: ``{file, line}``, ``None`` when none."""
    boxes = data.pages.get(page) or []
    best, area = -1, None
    for i, b in enumerate(boxes):            # the smallest hbox that holds the point
        if b.kind in '(h' and b.x <= x <= b.x + b.w and b.y - b.h - 1 <= y <= b.y + b.d + 1:
            a = max(b.w, 0.1) * max(b.h + b.d, 0.1)
            if area is None or a < area:
                best, area = i, a
    choice = None
    if best >= 0:
        box = boxes[best]
        inside = [b for b in boxes if b.parent == best and b.kind in 'g$xh(' or (b.parent == best and b.kind == 'k' and b.w < 50)]
        # a line of a paragraph carries the paragraph's last line too (where TeX broke it): the words' own lines win
        own = [b for b in inside if b.line != box.line]
        pool = own or inside
        choice = min(pool, key=lambda b: abs(b.x - x)) if pool else box
    else:                                        # nothing holds it: the nearest record on the page
        near = None
        for b in boxes:
            if b.kind in '[v':
                continue
            cy = b.y - b.h / 2
            dist = (b.x + b.w / 2 - x) ** 2 + (cy - y) ** 2 * 4
            if near is None or dist < near:
                near, choice = dist, b
    if choice is None:
        return None
    name = data.inputs.get(choice.tag, '')
    p = Path(name)
    if not p.is_absolute():
        p = data.folder / p
    try:
        p = p.resolve()
    except OSError:
        pass
    return {'file': str(p), 'line': max(1, choice.line)}
