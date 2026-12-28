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
MAX_UPLOAD = 20_000_000_000       # 0.30: planet videos (SER files of several GB)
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
        self.jobs: list[dict] = []                # 0.30: stacking planet videos, one at a time
        self.queue: list = []
        self.working = False
        self.job_lock = threading.Lock()
        self._projects = None
        self._studio = None                       # 0.30.1: the videos open on the stacking screen
        self.star_notes: dict[str, str] = {}      # 0.31.3: picture → why the star-removal program was not used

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

    def add(self, path: Path, name: str = '', title: str = '', move: bool = False, recipe: dict | None = None, note: str = '') -> dict:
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
        start = process.clean(recipe) if recipe else process.default_recipe()
        if not recipe:
            start['stretch']['on'] = True                 # telescope data is dark: a new picture starts visible
        m = {'title': pid, 'source': target.name, 'made': time.time(), 'width': info['width'], 'height': info['height'],
             'format': info.get('format'), 'bits': info.get('bits'), 'object': info.get('object', ''),
             'recipe': start, 'history': [], 'redo': [], 'rev': 1, 'note': note}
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
            out, fitted = process.run(self._work(pid), r, (m['width'], m['height']), memo=memo, extra=self._extra(pid, m, r))
            c = self.cache(pid)
            (c / 'preview.jpg').write_bytes(imageio.jpeg(out, 90))
            (c / 'thumb.jpg').write_bytes(imageio.jpeg(imageio.shrink(out, THUMB), 82))
            hist = process.histogram(out)
            stats = process.describe(out)
            self.fits[pid] = {'rev': m['rev'], 'fitted': fitted, 'size': [int(out.shape[1]), int(out.shape[0])]}
            method = (fitted.get('starless') or {}).get('method', '') if r['starless'].get('on') else ''
            (c / 'state.json').write_text(json.dumps({'rev': m['rev'], 'histogram': hist, 'stats': stats, 'size': [int(out.shape[1]), int(out.shape[0])],
                                                      'star_method': method}), encoding='utf8')
            return {'rev': m['rev'], 'histogram': hist, 'stats': stats, 'size': [int(out.shape[1]), int(out.shape[0])], 'star_method': method,
                    'star_note': self.star_notes.get(pid, '') if method else ''}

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
                    framed_size=[W, H], formats={k: v[2] for k, v in imageio.FORMATS.items()}, defaults=process.DEFAULTS,
                    stars=self.star_state(pid, st))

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
            out, _ = process.run(self._work(pid), r, (m['width'], m['height']))      # only to choose a crop: Mona's own star removal is enough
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
            out, _ = process.run(arr, m['recipe'], (m['width'], m['height']), fitted=fitted, region=(X0, Y0, min(X1, W), min(Y1, H)),
                                 extra=self._extra(pid, m, m['recipe'], fitted))
            return imageio.jpeg(out, 92)

    def export(self, pid: str, fmt: str) -> tuple[bytes, str, str]:
        if fmt not in imageio.FORMATS:
            raise AstroError('unknown format')
        with self.lock(pid):
            m = self.meta(pid)
            fitted = self._fitted(pid, m)
            arr, _ = self._source(pid)
            out, _ = process.run(arr, m['recipe'], (m['width'], m['height']), fitted=fitted, extra=self._extra(pid, m, m['recipe'], fitted))
            ext, mime, _label = imageio.FORMATS[fmt]
            return imageio.write(out, fmt), safe(m.get('title') or pid) + ext, mime

    # ------------------------------------------------------------ stars out, stars back (0.31.3)
    def star_program(self) -> dict:
        from . import starless
        return starless.find(self.root())

    def choose_star_program(self, value: str) -> dict:
        """Where the star-removal program is (a file, its folder, or a command with {input} and {output}); '' to look
        for it again by itself."""
        from . import starless
        starless.choose(self.root(), value)
        info = starless.find(self.root())
        if str(value or '').strip() and not info['found']:
            raise AstroError('nothing that can be run was found there')
        self.memos.clear()                          # every picture's stars are taken out again with it
        self.star_notes.clear()
        for f in self.cache_root.glob('*/starless-*.npy'):
            f.unlink(missing_ok=True)
        for f in self.cache_root.glob('*/state.json'):
            f.unlink(missing_ok=True)
        self.publish('astro.list')
        return info

    def star_state(self, pid: str, st: dict | None = None) -> dict:
        info = self.star_program()
        return {'program': bool(info['found']), 'path': info['path'], 'chosen': info['chosen'],
                'used': (st or {}).get('star_method', ''), 'note': self.star_notes.get(pid, '')}

    def _extra(self, pid: str, m: dict, recipe: dict, fitted: dict | None = None) -> dict:
        """What the steps need from the library: the star-removal program, its results kept in the cache (a program
        takes long: it runs once for the preview and once for the full size, until a step before it changes)."""
        r = process.clean(recipe)
        if not r['starless'].get('on') or r['starless']['method'] == 'builtin':
            return {}
        from . import starless
        info = starless.find(self.root())
        if not info['found']:
            if r['starless']['method'] == 'program':
                self.star_notes[pid] = 'no star-removal program was found: Mona removed them herself'
            return {}
        before = process.default_recipe()
        for step in process.ORDER[:process.ORDER.index('starless')]:
            before[step] = r[step]
        try:
            stamp = (self.folder(pid) / m['source']).stat().st_mtime
        except OSError:
            stamp = 0
        base = json.dumps([before, r['starless']['method'], stamp, info['path']], sort_keys=True)

        def key(kind: str, shape) -> str:
            import hashlib
            return hashlib.sha1((base + kind + str(tuple(shape))).encode()).hexdigest()[:16]

        def keep(f: Path, arr: np.ndarray, kind: str, most: int):
            np.save(f, (np.clip(arr, 0, 1) * 65535 + 0.5).astype(np.uint16))
            old = sorted(self.cache(pid).glob(f'starless-{kind}-*.npy'), key=lambda x: x.stat().st_mtime, reverse=True)
            for x in old[most:]:
                x.unlink(missing_ok=True)

        def load(f: Path):
            try:
                return np.load(f).astype(np.float32) / 65535.0
            except (OSError, ValueError):
                return None

        def remover(a, p, ctx):
            try:
                if ctx['scale'] < 0.999:                           # the preview
                    f = self.cache(pid) / f'starless-preview-{key("preview", a.shape)}.npy'
                    got = load(f) if f.is_file() else None
                    if got is None or got.shape != a.shape:
                        got = starless.run(info, a)
                        keep(f, got, 'preview', 2)
                    self.star_notes.pop(pid, None)
                    return got
                W, H = ctx['W'], ctx['H']                             # a 1:1 view or the export: the full size, once
                f = self.cache(pid) / f'starless-full-{key("full", (H, W))}.npy'
                whole = load(f) if f.is_file() else None
                if whole is None or whole.shape[:2] != (H, W):
                    if a.shape[:2] == (H, W) and not ctx['x0'] and not ctx['y0']:
                        src = a
                    else:
                        arr, _ = self._source(pid)
                        src, _ = process.run(arr, before, (m['width'], m['height']), fitted=fitted or self._fitted(pid, m))
                    whole = starless.run(info, src)
                    keep(f, whole, 'full', 1)
                self.star_notes.pop(pid, None)
                x0, y0 = int(ctx['x0']), int(ctx['y0'])
                return whole[y0:y0 + a.shape[0], x0:x0 + a.shape[1]]
            except starless.ProgramError as exc:
                self.star_notes[pid] = f'{exc}: Mona removed them herself'
                return None
        return {'remover': remover}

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

    # ------------------------------------------------------------ planet videos (0.30)
    def videos(self, path: str) -> dict:
        """What can be stacked in a folder: its videos (each one on its own), or the folder itself if it holds pictures."""
        from . import planetary
        p = Path(path).expanduser()
        if not p.is_dir():
            raise KeyError('there is no such folder')
        vids = [{'name': f.name, 'path': str(f), 'size': f.stat().st_size} for f in sorted(p.iterdir())
                if f.is_file() and f.suffix.lower() in planetary.VIDEOS and not f.name.startswith('.')]
        pics = sum(1 for f in p.iterdir() if f.is_file() and f.suffix.lower() in planetary.PICTURES)
        return {'path': str(p), 'videos': vids, 'pictures': pics}

    @property
    def projects(self):                           # 0.31: the runs of one object, added up
        if self._projects is None:
            from .projects import Projects
            self._projects = Projects(self)
        return self._projects

    @property
    def studio(self):
        if self._studio is None:
            from .studio import Studio
            self._studio = Studio(self)
        return self._studio

    def take_upload(self, u: dict, folder: Path) -> Path:
        """A file sent in parts ({upload, name}) is moved into ``folder`` under its name."""
        token = str(u.get('upload') or '')
        f = self.cache_root / '.uploads' / (token if re.fullmatch(r'[A-Za-z0-9_-]{8,40}', token) else '-')
        if not f.is_file():
            raise AstroError('nothing was sent for ' + str(u.get('name') or 'a video'))
        name = Path(safe(Path(str(u.get('name') or 'video.ser')).name))
        dst, n = folder / name, 2
        while dst.exists():
            dst, n = folder / f'{name.stem} {n}{name.suffix}', n + 1
        folder.mkdir(parents=True, exist_ok=True)
        shutil.move(str(f), str(dst))
        return dst

    def stack(self, sources: list, options: dict | None = None, together: bool = False, title: str = '', uploads: list | None = None,
              plans: list | None = None, session: str = '', project: dict | None = None) -> dict:
        """Start stacking (one job at a time, in the background): ``sources`` paths on this computer, ``uploads``
        [{upload, name}] files sent in parts. → the job; ``astro.job`` events say how it goes."""
        from . import planetary
        opts = planetary.Options.make(options or {})
        jid = secrets.token_urlsafe(6)
        files = [Path(s) for s in sources or []]
        temp = []
        for u in uploads or []:
            dst = self.take_upload(u, self.cache_root / '.stack' / jid)
            files.append(dst)
            temp.append(dst)
        items = []
        for f in files:
            if not f.exists():
                raise KeyError(f'there is no {f}')
            items += [f] if plans else planetary.sources_in(f)
        if not items:
            raise AstroError('nothing to stack')
        job = {'id': jid, 'state': 'queued', 'stage': 'Waiting', 'done': 0, 'total': 0, 'names': [i.name for i in items],
               'current': '', 'pictures': [], 'error': '', 'made': time.time(), 'together': bool(together and len(items) > 1),
               'options': {k: v for k, v in vars(opts).items()}, 'title': title.strip(), 'session': session, 'project': project}
        with self.job_lock:
            self.jobs = [j for j in self.jobs if j['state'] in ('queued', 'running') or time.time() - j['made'] < 86400][-30:] + [job]
            self.queue.append((job, items, opts, temp, plans or [None] * len(items)))
            start = not self.working
            self.working = True
        self.publish('astro.job', job=self._job_public(job))
        if start:
            threading.Thread(target=self._worker, daemon=True, name='astro-stack').start()
        return self._job_public(job)

    def _job_public(self, j: dict) -> dict:
        return {k: v for k, v in j.items() if k != 'cancel'}

    def job_list(self) -> list:
        return [self._job_public(j) for j in self.jobs][::-1]

    def job_cancel(self, jid: str) -> dict:
        for j in self.jobs:
            if j['id'] == jid:
                j['cancel'] = True
                if j['state'] == 'queued':
                    j['state'] = 'cancelled'
                    self.publish('astro.job', job=self._job_public(j))
                return self._job_public(j)
        raise KeyError('no such stacking')

    def job_wait(self, jid: str, timeout: float = 6 * 3600) -> dict:
        end = time.time() + timeout
        while time.time() < end:
            j = next((x for x in self.jobs if x['id'] == jid), None)
            if j is None or j['state'] in ('done', 'failed', 'cancelled'):
                return self._job_public(j) if j else {}
            time.sleep(0.5)
        return self._job_public(j)

    def _worker(self):
        from . import planetary
        while True:
            with self.job_lock:
                if not self.queue:
                    self.working = False
                    return
                job, items, opts, temp, plans = self.queue.pop(0)
            if job.get('cancel'):
                continue
            job['state'] = 'running'
            last = [0.0]

            def progress(stage, done, total):
                job.update(stage=stage, done=int(done), total=int(total))
                if time.time() - last[0] > 0.5 or stage == 'Done':
                    last[0] = time.time()
                    self.publish('astro.job', job=self._job_public(job))
            try:
                results = []
                for item, plan in zip(items, plans):
                    job['current'] = item.name
                    out, rep = planetary.stack(item, opts, progress, lambda: job.get('cancel', False), work_dir=self.cache_root, plan=plan)
                    results.append((out, rep, item))
                    if job['project']:
                        pic = self.projects.finish(job['project'] if len(results) == 1 else dict(job['project'], run=self.projects.adopt(job['project']['id'], item.name)), out, rep)
                        job['pictures'] += [pic] if pic else []
                    elif not job['together']:
                        job['pictures'].append(self._add_stack(out, rep, item, opts, job['title'] if len(items) == 1 else ''))
                if job['together'] and not job['project']:
                    out, rep = planetary.combine([(o, r) for o, r, _ in results])
                    job['pictures'].append(self._add_stack(out, rep, items[0], opts, job['title'] or items[0].stem + ' together'))
                job['state'] = 'done'
                job['stage'] = 'Done'
            except planetary.Cancelled:
                job['state'] = 'cancelled'
                if job['project']:
                    self.projects.failed(job['project'], 'stopped')
            except Exception as exc:                    # said on the page and to Mona, plainly
                job['state'] = 'failed'
                job['error'] = str(exc) or exc.__class__.__name__
                if job['project']:
                    self.projects.failed(job['project'], job['error'])
            finally:
                for t in temp:
                    shutil.rmtree(t.parent, ignore_errors=True)
            self.publish('astro.job', job=self._job_public(job))

    def _add_stack(self, out, rep, item: Path, opts, title: str) -> str:
        note = (f"Stacked {rep.get('stacked')} of {rep.get('frames_read')} frames"
                + (f", {rep.get('cut_by_the_edge')} cut by the edge" if rep.get('cut_by_the_edge') else '')
                + (f", planet {2 * rep['radius_px']:.0f} px wide" if rep.get('radius_px') else '') + f" — {item.name}")
        return self.add_stack(out, rep, title or (item.stem if item.is_file() else item.name), note, opts.sharpen)

    def add_stack(self, out, rep: dict, title: str, note: str, sharpen=None, recipe: dict | None = None) -> str:
        """A finished stack becomes a picture, with its report; sharpening is a setting of it, to change later."""
        from . import imageio, planetary
        r = recipe or process.default_recipe()
        if recipe is None:
            gains = list(sharpen or planetary.Options().sharpen) + [1.0] * 5
            r['detail'].update(on=True, **{f'l{j + 1}': gains[j] for j in range(5)})
        tmp = self.cache_root / '.stack' / (secrets.token_urlsafe(6) + '.tif')
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(imageio.write(out, 'tif16'))
        info = self.add(tmp, safe(title) + ' stack.tif', title, move=True, recipe=r, note=note)
        (self.folder(info['id']) / 'stack_report.json').write_text(json.dumps(rep, indent=1, default=str), encoding='utf8')
        return info['id']

    def background(self, name: str, work) -> dict:
        """Another long job (a mosaic), in the same line and list as the stackings: ``work(progress)`` → pictures."""
        job = {'id': secrets.token_urlsafe(6), 'state': 'running', 'stage': 'Starting', 'done': 0, 'total': 0, 'names': [name], 'current': name, 'pictures': [], 'error': '', 'made': time.time(),
               'together': False, 'options': {}, 'title': name, 'session': '', 'project': None}
        with self.job_lock:
            self.jobs.append(job)
        last = [0.0]

        def progress(stage, done, total):
            job.update(stage=stage, done=int(done), total=int(total))
            if time.time() - last[0] > 0.5:
                last[0] = time.time()
                self.publish('astro.job', job=self._job_public(job))

        def run():
            try:
                job['pictures'] = work(progress)
                job.update(state='done', stage='Done')
            except Exception as exc:                    # said on the page
                job.update(state='failed', error=str(exc) or exc.__class__.__name__)
            self.publish('astro.job', job=self._job_public(job))
        threading.Thread(target=run, daemon=True, name='astro-job').start()
        return self._job_public(job)

    # ------------------------------------------------------------ for Mona
    def summary(self, pid: str) -> dict:
        st = self.state(pid)
        on = {s: {k: v for k, v in st['recipe'][s].items() if k != 'on'} for s in process.ORDER if s == 'frame' or st['recipe'][s].get('on')}
        return {'picture': pid, 'title': st['title'], 'size': [st['width'], st['height']], 'source': st['source'], 'format': st['format'],
                'steps_on': on, 'steps_off': [s for s in process.ORDER[1:] if not st['recipe'][s].get('on')],
                'numbers_of_the_result': st['stats'], 'can_undo': st['can_undo'],
                'star_removal': {'program_on_this_computer': st['stars']['program'], 'used_now': st['stars']['used'] or None, 'note': st['stars']['note'] or None}}
