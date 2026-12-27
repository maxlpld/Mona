"""The stacking screen (0.30.1): a planet's videos opened, searched frame by frame while the user watches, corrected,
checked and stacked.

A *session* has one or more videos. For each: ``records`` (where the planet is in each frame), the cut-outs, ``picks``
(frames the user put in or took out) and what the user showed. Sessions live in the engine, so they can be continued on
another device; the videos sent for them are deleted when they are closed, or after two days.
"""
from __future__ import annotations

import base64
import io
import secrets
import shutil
import threading
import time
from pathlib import Path

import numpy as np

from . import planetary
from .planetary import StackError
from .tracker import Finder, Reader

KEEP_DAYS = 2
THUMB = 112


def _jpeg(a: np.ndarray, quality=82) -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.fromarray(a, 'RGB').save(buf, 'JPEG', quality=quality)
    return buf.getvalue()


class Video:
    def __init__(self, path: Path, options):
        self.path = path
        self.name = path.name
        self.lock = threading.RLock()
        self.go = threading.Condition(self.lock)
        self.rd = Reader(path, options.debayer)
        self.finder = Finder(self.rd, options.threshold, options.quality_blur)
        self.records: dict[int, dict] = {}
        self.thumbs: dict[int, tuple[bytes, int]] = {}
        self.picks: dict[int, bool] = {}
        self.shown: dict[int, dict] = {}                # frame → what the user showed there
        self.state = 'ready'                            # ready, running, paused, done
        self.error = ''
        self.at = 0
        self.head = -1                                  # the last frame searched
        self.now = None                                 # (number, frame) shown live
        self.run = 0                                    # which search is the current one
        self.resume_at = None                           # after a correction: search again from here
        self.rate = 0.0

    # ---- pictures
    def picture(self, raw, longest: int, bright: bool = False) -> bytes:
        from PIL import Image
        if raw.ndim == 2 and self.rd.bayer:             # a raw sensor: each 2 x 2 block is one pixel here
            h, w = raw.shape[0] // 2 * 2, raw.shape[1] // 2 * 2
            cells = {}
            for (y, x), c in zip([(0, 0), (0, 1), (1, 0), (1, 1)], self.rd.bayer):
                cells.setdefault(c, []).append(raw[y:h:2, x:w:2].astype(np.float32))
            a = np.stack([np.mean(cells[c], axis=0) for c in 'RGB'], axis=-1)
        else:
            a = raw
        k = max(1, int(max(a.shape[:2]) / longest))
        if k > 1:
            a = a[::k, ::k] if max(raw.shape[:2]) / longest > 2 and self.state == 'running' else \
                a[:a.shape[0] // k * k, :a.shape[1] // k * k].reshape(a.shape[0] // k, k, a.shape[1] // k, k, -1).mean(axis=(1, 3)).squeeze()
        if a.dtype != np.uint8:
            a = np.clip(np.asarray(a, np.float32) * (255.0 / self.rd.scale) + 0.5, 0, 255).astype(np.uint8)
        if a.ndim == 2:
            a = np.repeat(a[..., None], 3, axis=2)
        if bright:
            lut = (255 * np.clip(np.linspace(0, 1, 256) * 1.6, 0, 1) ** 0.42).astype(np.uint8)
            a = lut[a]
        im = Image.fromarray(np.ascontiguousarray(a), 'RGB')
        if max(im.size) > longest:
            im.thumbnail((longest, longest))
        buf = io.BytesIO()
        im.save(buf, 'JPEG', quality=84)
        return buf.getvalue()

    def cut(self, raw, rec: dict, margin: float):
        """The cut-out of a frame, a little wider than the region (which may still be changed)."""
        r = self.finder.model['r'] if self.finder.model else rec['r']
        side = max(24, int(2 * r * margin * 1.5) // 2 * 2)
        a = self.rd.crop(raw, rec['y'], rec['x'], side)
        k = max(1, side // THUMB)
        if k > 1:
            n = side // k * k
            a = a[:n, :n].reshape(n // k, k, n // k, k, 3).mean(axis=(1, 3))
        self.thumbs[rec['i']] = (_jpeg((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8), 80), side)

    def drop_from(self, i: int):
        for d in (self.records, self.thumbs, self.picks):
            for j in [j for j in d if j >= i]:
                del d[j]


class Session:
    def __init__(self, sid: str, paths: list[Path], options: dict, folder: Path | None, publish):
        self.id, self.folder, self.publish = sid, folder, publish
        self.options = planetary.Options.make(options)
        self.region = 0                                 # side of the square, in pixels (0: from the planet's size)
        self.together = False
        self.speed = 1.0                                # times the video's own speed; 0: as fast as it goes
        self.title = ''
        self.made = self.used_at = time.time()
        self.job = ''
        self.videos = [Video(p, self.options) for p in paths]

    def v(self, n) -> Video:
        try:
            self.used_at = time.time()
            return self.videos[int(n or 0)]
        except (IndexError, ValueError) as exc:
            raise KeyError('no such video') from exc

    # ------------------------------------------------------------ which frames
    def side(self, v: Video) -> int:
        if self.region:
            return self.region
        recs = list(v.records.values())
        size = planetary.region_size(recs, self.options)
        if not size and v.finder.model:
            size = int(v.finder.model['r'] * self.options.margin) * 2
            size = max(32, size + (-size % 8))
        return size

    def used(self, v: Video) -> list[int]:
        with v.lock:
            recs = list(v.records.values())
            picks = dict(v.picks)
        got = {r['i'] for r in planetary.choose(recs, self.options.keep)}
        there = {r['i'] for r in recs if r['found']}
        return sorted((got | {i for i, on in picks.items() if on and i in there}) - {i for i, on in picks.items() if not on})

    # ------------------------------------------------------------ what a page is told
    @staticmethod
    def _short(r: dict) -> list:
        """[frame, x, y, radius, sharpness, marks]: 1 found, 2 cut by the edge, 4 shown by the user"""
        if not r['found']:
            return [r['i'], 0, 0, 0, 0, 0]
        return [r['i'], round(r['x'], 1), round(r['y'], 1), round(r['r'], 1), r.get('q') or 0, 1 + (2 if r['edge'] else 0) + (4 if r.get('by') == 'you' else 0)]

    def status(self, v: Video) -> dict:
        recs = list(v.records.values())
        return {'state': v.state, 'error': v.error, 'at': v.at, 'head': v.head, 'count': v.rd.count, 'side': self.side(v), 'rate': round(v.rate, 1),
                'found': sum(1 for r in recs if r['found'] and not r['edge']), 'cut': sum(1 for r in recs if r.get('edge')),
                'lost': sum(1 for r in recs if not r['found']), 'shown': sorted(v.shown), 'again_from': v.resume_at}

    def full(self, n=0) -> dict:
        v = self.v(n)
        with v.lock:
            recs = [self._short(r) for r in sorted(v.records.values(), key=lambda r: r['i'])]
            picks = {str(k): on for k, on in v.picks.items()}
        return dict(self.brief(), video=int(n or 0), width=v.rd.width, height=v.rd.height, records=recs, picks=picks, used=self.used(v),
                    options={k: x for k, x in vars(self.options).items()}, region=self.region, speed=self.speed, **self.status(v))

    def brief(self) -> dict:
        return {'id': self.id, 'videos': [{'name': v.name, 'state': v.state, 'searched': len(v.records), 'count': v.rd.count} for v in self.videos],
                'together': self.together, 'made': self.made, 'job': self.job}

    # ------------------------------------------------------------ searching
    def play(self, n=0, start=None):
        v = self.v(n)
        with v.lock:
            if start is None and v.resume_at is not None:
                start = v.resume_at
            if start is None and v.state == 'running':
                return self.status(v)
            if start is None and v.state == 'paused':
                v.state = 'running'
                v.go.notify_all()
                return self.status(v)
            if start is None:                           # ready or done: go on after the last frame, or from the start
                start = v.head + 1 if 0 <= v.head < v.rd.count - 1 else 0
            start = max(0, int(start))
            for w in self.videos:                       # one search at a time: the computer may be small
                if w is not v and w.state == 'running':
                    w.state = 'paused'
            v.run += 1
            v.error = ''
            v.drop_from(start)
            v.head = start - 1
            v.resume_at = None
            before = [i for i in v.shown if i <= start]
            if start == 0 and 0 not in v.shown:
                v.finder.forget_place()
                if not (v.finder.model and v.finder.model['taught']):
                    v.finder.model = None
            elif start in v.shown:
                pass                                    # taught again when the search comes to it
            elif not before and v.finder.model is None and v.records:
                last = v.records[max(v.records)]
                if last['found']:
                    v.finder.pos, v.finder.last = (last['y'], last['x']), last['i']
            v.state = 'running'
            v.go.notify_all()
            threading.Thread(target=self._search, args=(v, v.run, start), daemon=True, name='astro-search').start()
            return self.status(v)

    def pause(self, n=0):
        v = self.v(n)
        with v.lock:
            if v.state == 'running':
                v.state = 'paused'
        return self.status(v)

    def stop(self, n=0):
        """Enough: what was found so far is kept, to check and stack."""
        v = self.v(n)
        with v.lock:
            v.run += 1
            v.state = 'done' if v.records else 'ready'
            v.go.notify_all()
        return self.status(v)

    def _search(self, v: Video, run: int, start: int):
        o = self.options
        n, t0, waited = 0, time.time(), 0.0
        gen = v.rd.frames(start)
        fps = min(60.0, max(10.0, (getattr(v.rd, 'info', None) or {}).get('fps') or 25.0))
        due = time.time()
        try:
            for i, raw in gen:
                time.sleep(0.0005)                      # let a pause or a page in, between two frames
                with v.lock:
                    w0 = time.time()
                    due = max(due + (1 / (fps * self.speed) if self.speed else 0), w0 - 0.1)
                    while v.run == run and v.state == 'running' and self.speed and time.time() < due:
                        v.go.wait(max(0.001, due - time.time()))
                    while v.run == run and v.state == 'paused':
                        v.go.wait(1.0)
                    waited += time.time() - w0
                    if v.run != run:
                        return
                if i % o.step and i not in v.shown:
                    continue
                if o.max_frames and i >= o.max_frames * o.step:
                    break
                with v.lock:
                    v.finder.threshold = o.threshold
                    if i in v.shown:
                        rec = v.finder.teach(i, raw, **v.shown[i])
                    else:
                        rec = v.finder.step(i, raw)
                    if v.run != run:
                        return
                    v.records[i] = rec
                    if rec['found']:
                        v.cut(raw, rec, o.margin)
                    v.at = v.head = i
                    v.now = (i, raw)
                    n += 1
                    v.rate = n / max(0.05, time.time() - t0 - waited)
                    v.go.notify_all()
            with v.lock:
                if v.run == run:
                    v.state = 'done'
                    v.go.notify_all()
        except Exception as exc:                        # said on the page
            with v.lock:
                if v.run == run:
                    v.state, v.error = 'done', str(exc) or exc.__class__.__name__
                    v.go.notify_all()
        finally:
            gen.close()
        self.publish('astro.search', session=self.id)

    def live(self, n=0, after=-1, width=960, bright=False) -> dict:
        """The frame being searched and what is new since frame ``after`` (waits a moment for it)."""
        v = self.v(n)
        with v.lock:
            end = time.time() + 1.0
            while v.state == 'running' and v.head <= after and time.time() < end:
                v.go.wait(0.2)
            now, rec = v.now, None
            new = [self._short(v.records[i]) for i in sorted(j for j in v.records if j > after)]
            if now:
                rec = v.records.get(now[0])
            out = dict(self.status(v), records=new, rec=self._short(rec) if rec else None)
        if now:
            out['frame'] = now[0]
            out['image'] = base64.b64encode(v.picture(now[1], min(2560, max(160, width)), bright)).decode()
        return out

    def look(self, i: int, n=0, width=1600, bright=False, fresh=False) -> dict:
        """Any frame, with where the planet is (searched now if it was not yet)."""
        v = self.v(n)
        i = max(0, min(int(i), max(0, v.rd.count - 1)))
        raw = v.now[1] if v.now and v.now[0] == i else v.rd.at(i)
        with v.lock:
            rec = v.records.get(i)
            guess = rec is None
            if rec is None or fresh and i not in v.shown:
                f = v.finder.copy()
                f.threshold = self.options.threshold
                if rec is None or not rec['found']:
                    near = [j for j in v.records if v.records[j]['found'] and abs(j - i) < 4]
                    j = min(near, key=lambda j: abs(j - i)) if near else None
                    f.pos, f.last, f.vel = ((v.records[j]['y'], v.records[j]['x']), i - 1, (0.0, 0.0)) if near else (None, -1, (0.0, 0.0))
                else:
                    f.pos, f.last, f.vel = (rec['y'], rec['x']), i - 1, (0.0, 0.0)
                got = f.step(i, raw)
                if not guess and got['found']:          # a setting was changed: this frame at once, the others when searched again
                    v.records[i] = got
                    v.cut(raw, got, self.options.margin)
                rec = got
            v.at = i
            side = self.side(v) or (int(rec['r'] * self.options.margin) * 2 if rec['found'] else 0)
        return dict(self.status(v), frame=i, rec=self._short(rec), guess=guess, side=side,
                    image=base64.b64encode(v.picture(raw, min(3840, max(160, width)), bright)).decode())

    def teach(self, i: int, n=0, shape=None, box=None) -> dict:
        v = self.v(n)
        if v.state == 'running':
            self.pause(n)
        i = max(0, min(int(i), max(0, v.rd.count - 1)))
        raw = v.now[1] if v.now and v.now[0] == i else v.rd.at(i)
        with v.lock:
            what = {'shape': [[float(p[0]), float(p[1])] for p in shape[:400]]} if shape else \
                {'box': {k: float((box or {})[k]) for k in ('x', 'y', 'size')}}
            kept = v.finder.copy()
            try:
                rec = v.finder.teach(i, raw, **what)
            except StackError:
                v.finder = kept
                raise
            v.shown[i] = what
            v.records[i] = rec
            v.cut(raw, rec, self.options.margin)
            v.resume_at = i
            v.at = i
            if v.state == 'running':
                v.state = 'paused'
        return dict(self.status(v), frame=i, rec=self._short(rec), used=self.used(v))

    def forget(self, n=0) -> dict:
        """Take back everything shown: Mona searches by herself again."""
        v = self.v(n)
        with v.lock:
            v.shown.clear()
            v.finder.model = None
            v.finder.forget_place()
            v.resume_at = 0
            if v.state == 'running':
                v.state = 'paused'
        return self.status(v)

    # ------------------------------------------------------------ settings and frames in or out
    def change(self, d: dict) -> dict:
        n = d.get('video') or 0
        v = self.v(n)
        if isinstance(d.get('options'), dict):
            o = planetary.Options.make({**vars(self.options), **d['options']})
            if o.debayer != self.options.debayer:
                for w in self.videos:
                    self._reopen(w, o)
            self.options = o
        if d.get('region') is not None:
            side = int(float(d['region']))
            self.region = 0 if side <= 0 else min(4096, max(32, side + (-side % 8)))
        if d.get('together') is not None:
            self.together = bool(d['together'])
        if d.get('speed') is not None:
            self.speed = min(100.0, max(0.0, float(d['speed'])))
        if d.get('title') is not None:
            self.title = str(d['title'])[:80]
        if isinstance(d.get('picks'), dict):
            with v.lock:
                for k, on in d['picks'].items():
                    i = int(k)
                    if on is None:
                        v.picks.pop(i, None)
                    elif i in v.records:
                        v.picks[i] = bool(on)
        return {'used': self.used(v), 'picks': {str(k): on for k, on in v.picks.items()}, 'side': self.side(v), 'region': self.region,
                'options': dict(vars(self.options)), 'together': self.together, 'speed': self.speed}

    def _reopen(self, v: Video, o):
        with v.lock:
            v.run += 1
            v.rd = Reader(v.path, o.debayer)
            v.finder = Finder(v.rd, o.threshold, o.quality_blur)
            v.drop_from(0)
            v.shown.clear()
            v.state, v.head, v.at, v.now, v.resume_at = 'ready', -1, 0, None, None
            v.go.notify_all()

    def cutouts(self, n, ids: list[int]) -> dict:
        v = self.v(n)
        with v.lock:
            got = {i: v.thumbs[i] for i in ids[:120] if i in v.thumbs}
        return {'cutouts': {str(i): [base64.b64encode(b).decode(), side] for i, (b, side) in got.items()}}

    def plans(self) -> list[dict | None]:
        """For each video: what to stack (None: not searched yet, Mona does it all)."""
        out = []
        for v in self.videos:
            with v.lock:
                if v.state == 'running':
                    v.state = 'paused'
                recs = [dict(r) for r in sorted(v.records.values(), key=lambda r: r['i'])]
            out.append({'records': recs, 'use': self.used(v), 'size': self.side(v)} if recs else None)
        return out

    def close(self):
        for v in self.videos:
            with v.lock:
                v.run += 1
                v.state = 'done'
                v.now = None
                v.go.notify_all()
        if self.folder:
            shutil.rmtree(self.folder, ignore_errors=True)


class Studio:
    def __init__(self, library):
        self.lib = library
        self.open: dict[str, Session] = {}
        self.lock = threading.Lock()

    def _tidy(self):
        old = time.time() - KEEP_DAYS * 86400
        for s in [s for s in self.open.values() if s.used_at < old]:
            self.close(s.id)
        root = self.lib.cache_root / '.studio'
        if root.is_dir():                               # left by an engine that was stopped
            for d in root.iterdir():
                if d.name not in self.open and d.stat().st_mtime < old:
                    shutil.rmtree(d, ignore_errors=True)

    def start(self, paths: list, uploads: list, options: dict) -> dict:
        self._tidy()
        sid = secrets.token_hex(5)
        folder = self.lib.cache_root / '.studio' / sid
        files, sent = [Path(p) for p in paths or []], False
        try:
            for u in uploads or []:
                files.append(self.lib.take_upload(u, folder))
                sent = True
            items = []
            for f in files:
                if not f.exists():
                    raise KeyError(f'there is no {f}')
                items += planetary.sources_in(f)
            if not items:
                raise StackError('choose a video first')
            s = Session(sid, items, options, folder if sent else None, self.lib.publish)
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        with self.lock:
            self.open[sid] = s
        self.lib.publish('astro.sessions')
        return s.full()

    def get(self, sid: str) -> Session:
        s = self.open.get(sid)
        if not s:
            raise KeyError('this stacking was closed')
        return s

    def list(self) -> list[dict]:
        return [s.brief() for s in sorted(self.open.values(), key=lambda s: -s.made)]

    def stack(self, sid: str, title: str = '', alone: bool = False, project: str = '') -> dict:
        """Stack the frames that are in. ``alone``: Mona finds and chooses them by herself."""
        s = self.get(sid)
        plans = s.plans()
        if alone:
            plans = [None] * len(plans)
        if any(p is not None and not p['use'] for p in plans):
            raise StackError('no frame is chosen' + (' in one of the videos' if len(plans) > 1 else '') + ': put some back, or draw around the planet and search again')
        job = self.lib.stack([str(v.path) for v in s.videos], dict(vars(s.options)), s.together, title or s.title, plans=plans, session=sid,
                             project={'id': project, 'run': self.lib.projects.adopt(project, s.videos[0].name)} if project else None)
        s.job = job['id']
        return job

    def close(self, sid: str):
        with self.lock:
            s = self.open.pop(sid, None)
        if s:
            for j in self.lib.jobs:                     # its videos are being read
                if j.get('session') == sid and j['state'] in ('queued', 'running'):
                    self.lib.job_cancel(j['id'])
                    self.lib.job_wait(j['id'], 20)
            s.close()
            self.lib.publish('astro.sessions')
