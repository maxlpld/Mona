"""USB ports of other devices (0.31): the Mona app on a computer, a browser that may open serial ports, ``bridge.py``.

Such a device asks, over and over, what to do (``exchange``), and brings the answers with its next question. While the
mount moves it is told a *guard*: what to send by itself if Mona goes silent."""
from __future__ import annotations

import base64
import itertools
import threading
import time

from .mount import LinkLost, MountError


class Pipes:
    ALIVE = 15.0

    def __init__(self, changed=None):
        self.cond = threading.Condition()
        self.pipes: dict[str, dict] = {}
        self.ids = itertools.count(1)
        self.guard = None
        self.changed = changed or (lambda: None)

    def exchange(self, d: dict, wait: float = 8.0) -> dict:
        pid = str(d.get('pipe') or '')[:60]
        if not pid:
            raise ValueError('which pipe?')
        with self.cond:
            new = pid not in self.pipes
            p = self.pipes.setdefault(pid, {'asks': [], 'answers': {}, 'waiting': {}})
            ports = [{k: x.get(k) for k in ('port', 'name', 'allowed')} for x in (d.get('ports') or [])[:12] if isinstance(x, dict)]
            news = new or ports != p.get('ports')
            p.update(name=str(d.get('name') or 'A device')[:60], kind=str(d.get('kind') or 'computer')[:20], ports=ports, at=time.monotonic())
            for a in d.get('answers') or []:
                if a.get('id') in p['waiting']:
                    p['answers'][a['id']] = a
            self.cond.notify_all()
            end = time.monotonic() + wait
            while not p['asks'] and time.monotonic() < end and not news:
                self.cond.wait(max(0.01, end - time.monotonic()))
            p['at'] = time.monotonic()
            asks, p['asks'] = p['asks'], []
            guard = self.guard if self.guard and self.guard['pipe'] == pid else None
        if news:
            self.changed()
        return {'asks': asks, 'guard': {k: guard[k] for k in ('after', 'frames')} if guard else None}

    def list(self) -> list[dict]:
        now = time.monotonic()
        with self.cond:
            for k in [k for k, p in self.pipes.items() if now - p['at'] > 60]:
                del self.pipes[k]
            return [{'pipe': k, 'name': p['name'], 'kind': p['kind'], 'ports': p['ports']} for k, p in self.pipes.items() if now - p['at'] < self.ALIVE]

    def ask(self, pid: str, q: dict, timeout: float) -> dict:
        with self.cond:
            p = self.pipes.get(pid)
            if p is None or time.monotonic() - p['at'] > self.ALIVE:
                raise LinkLost('the device that lends its USB port is not there')
            q = dict(q, id=next(self.ids))
            p['asks'].append(q)
            p['waiting'][q['id']] = True
            self.cond.notify_all()
            end = time.monotonic() + timeout
            while q['id'] not in p['answers'] and time.monotonic() < end:
                self.cond.wait(max(0.01, end - time.monotonic()))
            p['waiting'].pop(q['id'], None)
            a = p['answers'].pop(q['id'], None)
            if a is None:
                p['asks'] = [x for x in p['asks'] if x['id'] != q['id']]
                raise LinkLost('the device that lends its USB port does not answer')
        if not a.get('ok'):
            raise (MountError if a.get('fix') else LinkLost)(str(a.get('error') or 'the USB port does not answer')[:300])
        return a

    def watch(self, pid: str, after: float | None, frames=()):
        with self.cond:
            self.guard = {'pipe': pid, 'after': after, 'frames': [base64.b64encode(f).decode() for f in frames]} if after else None


class PipeLink:
    def __init__(self, pipes: Pipes, pid: str, port: str):
        self.pipes, self.pid = pipes, pid
        pipes.ask(pid, {'do': 'open', 'port': port}, 12)

    def xfer(self, data: bytes, n: int, timeout: float = 3.5) -> bytes:
        a = self.pipes.ask(self.pid, {'do': 'send', 'data': base64.b64encode(data).decode(), 'n': n, 'timeout': timeout}, timeout + 5)
        return base64.b64decode(a.get('data') or '')

    def guard(self, after, frames=()):
        self.pipes.watch(self.pid, after, frames)

    def close(self):
        self.pipes.watch(self.pid, None)
        try:
            self.pipes.ask(self.pid, {'do': 'close'}, 3)
        except (LinkLost, MountError):
            pass
