"""Stacking projects (0.31): the runs of one object, one night after the other, added up.

``<Astrophoto>/.projects/<id>/`` holds ``project.json`` and, for each run, its frames when they were sent from the camera's
device (the sharpest cut-outs, small) and its stack. Every time a run is added, taken out or stacked again, the runs in
use are combined into a new version, which is a picture of Astrophoto like any other; earlier versions stay.
"""
from __future__ import annotations

import json
import math
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

import numpy as np

from . import planetary

SPIN = {'Jupiter': 3, 'Saturn': 6, 'Mars': 10}          # minutes before the planet's own rotation blurs the detail
META = ('name', 'seconds', 'fps', 'frames', 'bytes', 'format', 'device', 'settings', 'taken', 'angle', 'sharp', 'take', 'kept')


class Projects:
    def __init__(self, lib):
        self.lib = lib
        self.lock = threading.RLock()

    def root(self) -> Path:
        r = self.lib.root() / '.projects'
        r.mkdir(exist_ok=True)
        return r

    def folder(self, pid: str) -> Path:
        f = self.root() / pid
        if not re.fullmatch(r'[0-9a-f-]{8,40}', pid or '') or not (f / 'project.json').is_file():
            raise KeyError('no such project')
        return f

    def get(self, pid: str) -> dict:
        return json.loads((self.folder(pid) / 'project.json').read_text(encoding='utf8'))

    def _write(self, p: dict):
        f = self.root() / p['id'] / 'project.json'
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix('.part')
        tmp.write_text(json.dumps(p, ensure_ascii=False, indent=1, default=str), encoding='utf8')
        tmp.replace(f)
        self.lib.publish('astro.projects', project=p['id'])

    def list(self) -> list[dict]:
        out = []
        for f in self.root().iterdir():
            if (f / 'project.json').is_file():
                try:
                    p = self.get(f.name)
                except (OSError, ValueError, KeyError):
                    continue
                out.append({k: p[k] for k in ('id', 'title', 'target', 'made', 'changed')} | {
                    'runs': len(p['runs']), 'frames': sum(r.get('stacked') or 0 for r in p['runs'] if r['use']), 'picture': p['versions'][-1]['picture'] if p['versions'] else ''})
        return sorted(out, key=lambda p: -p['changed'])

    def new(self, title: str, target: str = '') -> dict:
        now = time.time()
        p = {'id': time.strftime('%Y%m%d-') + secrets.token_hex(3), 'title': (title or target or 'Planet').strip()[:80], 'target': target[:80], 'made': now, 'changed': now, 'runs': [], 'versions': []}
        with self.lock:
            self._write(p)
        return p

    def change(self, pid: str, d: dict) -> dict:
        with self.lock:
            p = self.get(pid)
            if d.get('title'):
                p['title'] = str(d['title']).strip()[:80]
            again = False
            for rid, use in (d.get('use') or {}).items():
                r = self._run(p, rid)
                again |= r['use'] != bool(use)
                r['use'] = bool(use)
            p['changed'] = time.time()
            self._write(p)
            if again:
                self._version(p)
        return self.get(pid)

    def remove(self, pid: str):
        f = self.folder(pid)
        bin_ = self.lib.root() / '.trash'
        bin_.mkdir(exist_ok=True)
        shutil.move(str(f), str(bin_ / (time.strftime('%Y%m%d-%H%M%S ') + 'project ' + pid)))
        self.lib.publish('astro.projects', project=pid)

    @staticmethod
    def _run(p: dict, rid: str) -> dict:
        r = next((r for r in p['runs'] if r['id'] == rid), None)
        if r is None:
            raise KeyError('no such run')
        return r

    # ------------------------------------------------------------ runs
    def add(self, pid: str, d: dict) -> dict:
        """A new run: {upload, name} (frames sent by the camera's device) or {path}; ``meta`` and ``options``."""
        with self.lock:
            p = self.get(pid)
            rid = secrets.token_hex(3)
            folder = self.folder(pid) / rid
            if d.get('upload'):
                src = self.lib.take_upload(d, folder)
            else:
                src = Path(str(d.get('path') or ''))
                if not src.is_file():
                    raise KeyError('there is no such video')
            meta = {k: v for k, v in (d.get('meta') or {}).items() if k in META}
            p['runs'].append({'id': rid, 'made': meta.get('taken') or time.time(), 'source': str(src), 'use': True, 'state': 'waiting', 'meta': meta, 'options': d.get('options') or {}})
            p['changed'] = time.time()
            self._write(p)
        return self._stack(p, rid, src, d.get('options') or {})

    def again(self, pid: str, rid: str, options: dict) -> dict:
        with self.lock:
            p = self.get(pid)
            r = self._run(p, rid)
            src = Path(r['source'])
            if not src.is_file():
                raise planetary.StackError('the frames of this run were not kept: it cannot be stacked again')
            r.update(options={**r['options'], **options}, state='waiting')
            self._write(p)
        return self._stack(p, rid, src, r['options'])

    def _stack(self, p, rid, src, options):
        return self.lib.stack([str(src)], options, title=p['title'], project={'id': p['id'], 'run': rid})

    def adopt(self, pid: str, name: str, meta: dict | None = None) -> str:
        """A run stacked on the stacking screen: its place in the project."""
        with self.lock:
            p = self.get(pid)
            rid = secrets.token_hex(3)
            p['runs'].append({'id': rid, 'made': time.time(), 'source': '', 'use': True, 'state': 'waiting', 'meta': {'name': name, **(meta or {})}, 'options': {}})
            self._write(p)
        return rid

    def failed(self, where: dict, why: str):
        with self.lock:
            try:
                p = self.get(where['id'])
                self._run(p, where['run']).update(state='failed', error=why)
                self._write(p)
            except KeyError:
                pass

    def finish(self, where: dict, out: np.ndarray, rep: dict) -> str:
        """The stack of a run is ready: kept, and combined with the others. → the picture of the new version."""
        with self.lock:
            p = self.get(where['id'])
            r = self._run(p, where['run'])
            folder = self.folder(p['id']) / r['id']
            folder.mkdir(exist_ok=True)
            np.save(folder / 'stack.npy', out.astype(np.float32))
            from . import imageio
            (folder / 'thumb.jpg').write_bytes(imageio.jpeg(out, 88))
            r.update(state='done', error='', **{k: rep.get(k) for k in ('frames_read', 'usable', 'stacked', 'radius_px', 'quality_best', 'quality_worst_kept', 'quality_median_all', 'cut_by_the_edge',
                                                                       'local_moves_px', 'colour_shift_px')}, options=rep.get('options', r['options']))
            p['changed'] = time.time()
            self._write(p)
            return self._version(p)

    def _version(self, p: dict) -> str:
        runs = [r for r in p['runs'] if r['use'] and r['state'] == 'done']
        if not runs:
            return ''
        base = max(runs, key=lambda r: r['stacked'] or 0)
        parts, used = [], []
        for r in runs:
            r.pop('left_out', None)
            f = self.folder(p['id']) / r['id'] / 'stack.npy'
            if not f.is_file():
                continue
            if r is not base and r.get('radius_px') and base.get('radius_px') and abs(r['radius_px'] / base['radius_px'] - 1) > 0.08:
                r['left_out'] = 'another magnification'
                continue
            parts.append((np.load(f), r))
            used.append(r)
        out, turns = combine(parts, base)
        for r, a in zip(used, turns):
            r['turned'] = a
        n = len(p['versions']) + 1
        frames = sum(r['stacked'] or 0 for r in used)
        times = [(r['made'], (r['meta'].get('seconds') or 0)) for r in used]
        minutes = (max(a + s for a, s in times) - min(a for a, _ in times)) / 60
        limit = SPIN.get(p['target'])
        warn = f"{p['target']} turned between the first and the last run ({minutes:.0f} min): the finest detail may be softer" if limit and minutes > limit and len(used) > 1 else ''
        rep = {'project': p['id'], 'version': n, 'runs': [r['id'] for r in used], 'stacked': frames, 'frames_read': sum(r.get('frames_read') or 0 for r in used), 'warning': warn}
        note = f"{len(used)} run{'s' if len(used) > 1 else ''}, {frames} frames" + (f'. {warn}' if warn else '')
        pic = self.lib.add_stack(out, rep, p['title'] + (f' v{n}' if n > 1 else ''), note)
        p['versions'].append({'n': n, 'made': time.time(), 'picture': pic, 'runs': [r['id'] for r in used], 'stacked': frames, 'gain': round(math.sqrt(frames / max(1, base['stacked'] or 1)), 2), 'warning': warn})
        p['changed'] = time.time()
        self._write(p)
        return pic


def combine(parts: list, base: dict) -> tuple[np.ndarray, list]:
    """Stacks of the same planet → one, each lined up on the largest and counted by its frames. A mount that turns in
    azimuth and altitude lets the picture turn slowly: by how much is known from the hour (``angle``), but not which way
    (mirrors), so both are tried."""
    S = max(a.shape[0] for a, _ in parts)
    F = np.float32

    def pad(a):
        q = np.zeros((S, S, 3), F)
        o = (S - a.shape[0]) // 2
        q[o:o + a.shape[0], o:o + a.shape[1]] = a
        return q
    win = planetary.hann(S)
    ref = pad(next(a for a, r in parts if r is base))
    L = planetary.lum(ref)
    rf = np.fft.rfft2((L - L.mean()) * win)
    yy, xx = np.mgrid[0:S, 0:S].astype(F)
    c = (S - 1) / 2
    acc, total, turns = np.zeros_like(ref), 0.0, []
    for a, r in parts:
        q, best = pad(a), None
        if r is base:
            best = (1.0, ref, 0.0)
        else:
            d = (r['meta'].get('angle') or 0) - (base['meta'].get('angle') or 0) if r['meta'].get('angle') is not None and base['meta'].get('angle') is not None else 0
            d = (d + 180) % 360 - 180
            for t in {0.0, round(d, 2), round(-d, 2)}:
                k, s = math.cos(math.radians(t)), math.sin(math.radians(t))
                u = q if not t else planetary.sample(q, c + (yy - c) * k - (xx - c) * s, c + (yy - c) * s + (xx - c) * k)
                dy, dx = planetary.align(rf, planetary.lum(u), win, S / 4, (yy, xx))
                u = planetary.sample(u, yy - dy, xx - dx)
                v = planetary.lum(u)
                m = float(np.corrcoef(((v - v.mean()) * win).reshape(-1), ((L - L.mean()) * win).reshape(-1))[0, 1])
                if best is None or m > best[0]:
                    best = (m, u, t)
        level = float(np.percentile(planetary.lum(best[1]), 99)) or 1.0
        w = float(r.get('stacked') or 1)
        acc += best[1] * (float(np.percentile(L, 99)) / level) * w                 # the same brightness
        total += w
        turns.append(best[2])
    return np.clip(acc / total, 0, 1), turns
