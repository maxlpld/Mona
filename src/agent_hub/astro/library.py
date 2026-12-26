"""The user's sky pictures (0.29): ``<default folder>/Astrophoto/<name>/`` holds the picture as it was imported (never
changed) and ``astro.json`` (its title, its settings — the recipe — and the history of the settings, to undo and
redo). Previews, thumbnails and the smaller working copy are kept in Mona's cache (``<data>/cache/astro``): they are
made again whenever they are missing.

Used by the routes of the Astrophoto page (``engine/astro_api.py``) and by Mona's tools (``engine/desk.py``).
"""
from __future__ import annotations

import json
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

import numpy as np

from . import imageio, process

META = 'astro.json'
WORK = 1600                       # longest side of the working copy (the preview)
THUMB = 480
HISTORY = 60
MAX_UPLOAD = 1_500_000_000
CHUNK = 32_000_000


class AstroError(ValueError):
    pass


def safe(name: str) -> str:
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', str(name or '')).strip(' .')
    return base[:80] or 'Picture'


class Library:
    def __init__(self, docs_root, cache_root, publish=None):
        self._docs = docs_root if callable(docs_root) else (lambda: Path(docs_root))
        self.cache_root = Path(cache_root)
        self.publish = publish or (lambda *a, **k: None)
        self.locks: dict[str, threading.RLock] = {}
        self.guard = threading.Lock()
        self.memos: dict[str, dict] = {}          # picture → the result of each step of its last preview
        self.fits: dict[str, dict] = {}           # picture → {rev, fitted}
        self.full: tuple[str, float, np.ndarray, dict] | None = None   # the last full-size picture read
        self.last = ''                            # the picture changed last (Mona's default)

    # ------------------------------------------------------------ places
    def root(self) -> Path:
        r = Path(self._docs()) / 'Astrophoto'
        r.mkdir(parents=True, exist_ok=True)
        return r

    def folder(self, pid: str) -> Path:
        root = self.root().resolve()
        f = (root / safe(pid)).resolve()
        if f.parent != root or not (f / META).is_file():
            raise KeyError('no such picture')
        return f

    def cache(self, pid: str) -> Path:
        c = self.cache_root / safe(pid)
        c.mkdir(parents=True, exist_ok=True)
        return c

    def lock(self, pid: str) -> threading.RLock:
        with self.guard:
            return self.locks.setdefault(pid, threading.RLock())

    # ------------------------------------------------------------ settings
    def meta(self, pid: str) -> dict:
        m = json.loads((self.folder(pid) / META).read_text(encoding='utf8'))
        m['recipe'] = process.clean(m.get('recipe'))
        m.setdefault('history', [])
        m.setdefault('redo', [])
        m.setdefault('rev', 1)
        return m

    def _write(self, pid: str, m: dict):
        f = self.folder(pid) / META
        tmp = f.with_suffix('.part')
        tmp.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding='utf8')
        tmp.replace(f)

    def public(self, pid: str, m: dict | None = None) -> dict:
        m = m or self.meta(pid)
        f = self.folder(pid)
        on = [s for s in process.ORDER[1:] if m['recipe'][s].get('on')]
        return {'id': pid, 'title': m.get('title') or pid, 'source': m.get('source'), 'width': m.get('width'), 'height': m.get('height'),
                'format': m.get('format'), 'bits': m.get('bits'), 'object': m.get('object', ''), 'made': m.get('made'),
                'modified': (f / META).stat().st_mtime, 'rev': m['rev'], 'steps_on': on, 'edited': m['rev'] > 1,
                'can_undo': bool(m['history']), 'can_redo': bool(m['redo']), 'note': m.get('note', '')}

    def list(self) -> list[dict]:
        out = []
        for f in sorted(self.root().iterdir()):
            if f.is_dir() and not f.name.startswith('.') and (f / META).is_file():
                try:
                    out.append(self.public(f.name))
                except (OSError, ValueError, KeyError):
                    continue
        out.sort(key=lambda x: -x['modified'])
        return out

    # ------------------------------------------------------------ bringing pictures in
    def upload(self, token: str, offset: int, data: bytes) -> dict:
        """One piece of a file sent in parts (big pictures, phones): ``token`` names the upload."""
        token = token if re.fullmatch(r'[A-Za-z0-9_-]{8,40}', token or '') else secrets.token_urlsafe(12)
        f = self.cache_root / '.uploads' / token
        f.parent.mkdir(parents=True, exist_ok=True)
        size = f.stat().st_size if f.exists() else 0
        if offset != size:
            raise AstroError(f'this part starts at {offset}, the file has {size} bytes')
        if size + len(data) > MAX_UPLOAD:
            raise AstroError('this file is too large')
        with open(f, 'ab') as out:
            out.write(data)
        return {'upload': token, 'size': size + len(data)}

    def finish(self, token: str, name: str, title: str = '') -> dict:
        f = self.cache_root / '.uploads' / (token if re.fullmatch(r'[A-Za-z0-9_-]{8,40}', token or '') else '-')
        if not f.is_file():
            raise AstroError('nothing was sent for this upload')
        try:
            return self.add(f, name, title, move=True)
        finally:
            f.unlink(missing_ok=True)

    def add(self, path: Path, name: str = '', title: str = '', move: bool = False) -> dict:
        """A picture file (TIFF, FITS, PNG, JPEG) becomes a new picture of the library."""
        path = Path(path)
        name = Path(name or path.name).name
        if Path(name).suffix.lower() not in imageio.READABLE:
            raise AstroError('a TIFF, FITS, PNG or JPEG picture')
        try:
            arr, info = imageio.read(path, name)
        except imageio.PictureError:
            raise
        except Exception as exc:
            raise AstroError('this picture cannot be read: ' + str(exc)) from exc
        stem = title.strip() or info.get('object') or Path(name).stem
        root = self.root()
        pid, n = safe(stem), 2
        while (root / pid).exists():
            pid, n = f'{safe(stem)} {n}', n + 1
        folder = root / pid
        folder.mkdir()
        target = folder / safe(name)
        if move:
            shutil.move(str(path), str(target))
        else:
            shutil.copyfile(path, target)
        start = process.default_recipe()
        start['stretch']['on'] = True                     # telescope data is dark: a new picture starts visible
        m = {'title': pid, 'source': target.name, 'made': time.time(), 'width': info['width'], 'height': info['height'],
             'format': info.get('format'), 'bits': info.get('bits'), 'object': info.get('object', ''),
             'recipe': start, 'history': [], 'redo': [], 'rev': 1}
        (folder / META).write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding='utf8')
        self._work(pid, arr)
        self.render(pid)
        self.last = pid
        self.publish('astro.list')
        return self.public(pid)

    # ------------------------------------------------------------ the picture itself
    def _source(self, pid: str) -> tuple[np.ndarray, dict]:
        m = self.meta(pid)
        f = self.folder(pid) / m['source']
        stamp = f.stat().st_mtime
        if self.full and self.full[0] == pid and self.full[1] == stamp:
            return self.full[2], m
        arr, _ = imageio.read(f)
        self.full = (pid, stamp, arr, m)
        return arr, m

    def _work(self, pid: str, arr: np.ndarray | None = None) -> np.ndarray:
        c = self.cache(pid) / 'work.npy'
        if arr is None and c.is_file():
            try:
                return np.load(c, mmap_mode=None)
            except (OSError, ValueError):
                pass
        if arr is None:
            arr, _ = self._source(pid)
        w = imageio.shrink(arr, WORK)
        np.save(c, w)
        return w

    def render(self, pid: str, recipe: dict | None = None) -> dict:
        """The preview of the picture with its settings (kept in the cache), its histogram and numbers for Mona."""
        with self.lock(pid):
            m = self.meta(pid)
            r = recipe or m['recipe']
            memo = self.memos.setdefault(pid, {})
            out, fitted = process.run(self._work(pid), r, (m['width'], m['height']), memo=memo)
            c = self.cache(pid)
            (c / 'preview.jpg').write_bytes(imageio.jpeg(out, 90))
            (c / 'thumb.jpg').write_bytes(imageio.jpeg(imageio.shrink(out, THUMB), 82))
            hist = process.histogram(out)
            stats = process.describe(out)
            self.fits[pid] = {'rev': m['rev'], 'fitted': fitted, 'size': [int(out.shape[1]), int(out.shape[0])]}
            (c / 'state.json').write_text(json.dumps({'rev': m['rev'], 'histogram': hist, 'stats': stats, 'size': [int(out.shape[1]), int(out.shape[0])]}), encoding='utf8')
            return {'rev': m['rev'], 'histogram': hist, 'stats': stats, 'size': [int(out.shape[1]), int(out.shape[0])]}

    def state(self, pid: str) -> dict:
        m = self.meta(pid)
        try:
            st = json.loads((self.cache(pid) / 'state.json').read_text(encoding='utf8'))
            if st.get('rev') != m['rev'] or not (self.cache(pid) / 'preview.jpg').is_file():
                raise ValueError
        except (OSError, ValueError):
            st = self.render(pid)
        W, H = process.framed_size(m['width'], m['height'], m['recipe']['frame'])
        return dict(self.public(pid, m), recipe=m['recipe'], histogram=st['histogram'], stats=st['stats'], preview_size=st.get('size'),
                    framed_size=[W, H], formats={k: v[2] for k, v in imageio.FORMATS.items()}, defaults=process.DEFAULTS)

    def preview(self, pid: str) -> bytes:
        f = self.cache(pid) / 'preview.jpg'
        if not f.is_file() or json.loads((self.cache(pid) / 'state.json').read_text(encoding='utf8')).get('rev') != self.meta(pid)['rev']:
            self.render(pid)
        return f.read_bytes()

    def thumb(self, pid: str) -> bytes:
        f = self.cache(pid) / 'thumb.jpg'
        if not f.is_file():
            self.render(pid)
        return f.read_bytes()

    def before(self, pid: str, uncropped: bool = False) -> bytes:
        """The picture as it came, only made visible (framed and stretched): to compare. ``uncropped``: turned and
        mirrored but not cropped, with the current settings (to choose a new crop)."""
        with self.lock(pid):
            m = self.meta(pid)
            fr = dict(m['recipe']['frame'], crop=[0.0, 0.0, 1.0, 1.0]) if uncropped else m['recipe']['frame']
            name = 'uncropped' if uncropped else 'before'
            f, k = self.cache(pid) / f'{name}.jpg', self.cache(pid) / f'{name}.key'
            key = json.dumps([fr, m['recipe']] if uncropped else fr, sort_keys=True)
            if f.is_file() and k.is_file() and k.read_text(encoding='utf8') == key:
                return f.read_bytes()
            if uncropped:
                r = dict(m['recipe'], frame=fr)
            else:
                r = process.default_recipe()
                r['frame'] = fr
                r['stretch']['on'] = True
            out, _ = process.run(self._work(pid), r, (m['width'], m['height']))
            f.write_bytes(imageio.jpeg(out, 88))
            k.write_text(key, encoding='utf8')
            return f.read_bytes()

    def _fitted(self, pid: str, m: dict) -> dict:
        got = self.fits.get(pid)
        if not got or got['rev'] != m['rev']:
            self.render(pid)
            got = self.fits[pid]
        return got['fitted']

    def region(self, pid: str, box: list[float], longest: int = 1400) -> bytes:
        """A part of the picture at full size (1:1), exactly as the export will have it. ``box``: fractions of the
        framed picture (x0, y0, x1, y1)."""
        with self.lock(pid):
            m = self.meta(pid)
            fitted = self._fitted(pid, m)
            arr, _ = self._source(pid)
            W, H = process.framed_size(m['width'], m['height'], m['recipe']['frame'])
            x0, y0, x1, y1 = [min(1.0, max(0.0, float(v))) for v in box]
            X0, Y0 = int(x0 * W), int(y0 * H)
            X1, Y1 = max(X0 + 8, int(x1 * W)), max(Y0 + 8, int(y1 * H))
            if X1 - X0 > longest:
                X0 = (X0 + X1 - longest) // 2
                X1 = X0 + longest
            if Y1 - Y0 > longest:
                Y0 = (Y0 + Y1 - longest) // 2
                Y1 = Y0 + longest
            out, _ = process.run(arr, m['recipe'], (m['width'], m['height']), fitted=fitted, region=(X0, Y0, min(X1, W), min(Y1, H)))
            return imageio.jpeg(out, 92)

    def export(self, pid: str, fmt: str) -> tuple[bytes, str, str]:
        if fmt not in imageio.FORMATS:
            raise AstroError('unknown format')
        with self.lock(pid):
            m = self.meta(pid)
            fitted = self._fitted(pid, m)
            arr, _ = self._source(pid)
            out, _ = process.run(arr, m['recipe'], (m['width'], m['height']), fitted=fitted)
            ext, mime, _label = imageio.FORMATS[fmt]
            return imageio.write(out, fmt), safe(m.get('title') or pid) + ext, mime

    # ------------------------------------------------------------ changing the settings
    def set_recipe(self, pid: str, recipe: dict | None = None, change: dict | None = None, by: str = 'you', client: str = '',
                   group: str = '') -> dict:
        """New settings (all of them, or only what changes). The previous ones go to the history — except while one
        slider moves (``group``: several quick changes of one thing are one step to undo)."""
        with self.lock(pid):
            m = self.meta(pid)
            new = process.clean(recipe) if recipe is not None else process.merge(m['recipe'], change or {})
            if new == m['recipe']:
                return {'rev': m['rev'], 'changed': False}
            same_group = group and m.get('group') == group and time.time() - m.get('group_time', 0) < 4
            if not same_group:
                m['history'] = (m['history'] + [m['recipe']])[-HISTORY:]
            m['redo'] = []
            m['recipe'] = new
            m['rev'] += 1
            m['group'], m['group_time'] = group, time.time()
            m['by'] = by
            self._write(pid, m)
            out = self.render(pid)
        self.last = pid
        self.publish('astro.changed', image=pid, rev=out['rev'], by=by, client=client)
        return dict(out, changed=True)

    def undo(self, pid: str, redo: bool = False, client: str = '') -> dict:
        with self.lock(pid):
            m = self.meta(pid)
            src, dst = ('redo', 'history') if redo else ('history', 'redo')
            if not m[src]:
                raise AstroError('nothing to ' + ('redo' if redo else 'undo'))
            m[dst] = (m[dst] + [m['recipe']])[-HISTORY:]
            m['recipe'] = process.clean(m[src].pop())
            m['rev'] += 1
            m['group'] = ''
            self._write(pid, m)
            out = self.render(pid)
        self.publish('astro.changed', image=pid, rev=out['rev'], by='you', client=client)
        return out

    def rename(self, pid: str, title: str) -> dict:
        title = safe(title)
        src = self.folder(pid)
        if title == pid:
            return self.public(pid)
        dst = src.parent / title
        if dst.exists():
            raise AstroError('another picture already has this name')
        src.rename(dst)
        m = self.meta(title)
        m['title'] = title
        self._write(title, m)
        old = self.cache_root / safe(pid)
        if old.is_dir():
            shutil.rmtree(self.cache_root / title, ignore_errors=True)
            old.rename(self.cache_root / title)
        self.memos.pop(pid, None)
        self.fits.pop(pid, None)
        self.full = None
        self.publish('astro.list')
        return self.public(title)

    def duplicate(self, pid: str) -> dict:
        m = self.meta(pid)
        info = self.add(self.folder(pid) / m['source'], m['source'], f"{m.get('title') or pid} copy")
        self.set_recipe(info['id'], m['recipe'])
        return self.public(info['id'])

    def trash(self, pid: str):
        f = self.folder(pid)
        bin_ = f.parent / '.trash'
        bin_.mkdir(exist_ok=True)
        shutil.move(str(f), str(bin_ / (time.strftime('%Y%m%d-%H%M%S ') + f.name)))
        shutil.rmtree(self.cache_root / safe(pid), ignore_errors=True)
        self.memos.pop(pid, None)
        self.fits.pop(pid, None)
        if self.full and self.full[0] == pid:
            self.full = None
        self.publish('astro.list')

    def set_note(self, pid: str, note: str) -> dict:
        with self.lock(pid):
            m = self.meta(pid)
            m['note'] = str(note or '')[:4000]
            self._write(pid, m)
        self.publish('astro.list')
        return self.public(pid)

    # ------------------------------------------------------------ for Mona
    def summary(self, pid: str) -> dict:
        st = self.state(pid)
        on = {s: {k: v for k, v in st['recipe'][s].items() if k != 'on'} for s in process.ORDER if s == 'frame' or st['recipe'][s].get('on')}
        return {'picture': pid, 'title': st['title'], 'size': [st['width'], st['height']], 'source': st['source'], 'format': st['format'],
                'steps_on': on, 'steps_off': [s for s in process.ORDER[1:] if not st['recipe'][s].get('on')],
                'numbers_of_the_result': st['stats'], 'can_undo': st['can_undo']}
