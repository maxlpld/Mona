"""Starting the engine in its three run modes.

* **Embedded** — ``start_embedded()``: inside the app or SPM Studio, on a free port of 127.0.0.1.
* **Local background service** — the same as server mode, started by systemd / launchd / a log-on task
  (``engine.service``), so runs continue after every window is closed.
* **Server** — ``agent-hub serve``: headless, for a home server or a VPS (reached through Tailscale Serve).

``connect_local()`` finds an engine already running for this data folder (``engine/server.json``) and returns its
address and this computer's device token, so a second window never opens the store twice.
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path


class Handle:
    def __init__(self, engine, server, lock, ticker):
        self.engine, self.server, self.lock, self.ticker = engine, server, lock, ticker
        self.stopped = False
        self.on_handoff = []                    # callables: this engine handed the data folder to a newer one

    @property
    def url(self) -> str:
        return self.server.url

    def token(self) -> str:
        return self.server.local_token()

    def stop(self):
        if self.stopped:
            return
        self.stopped = True
        if self.ticker is not None:
            self.ticker.close()
        self.server.stop()
        self.engine.shutdown()
        self.lock.release()

    def handoff(self):
        """A newer Agent Hub asked for the data folder (nothing is running here): stop, then tell the windows
        showing this engine to reconnect (they find the newer engine through ``connect_local``)."""
        import threading
        import time

        def go():
            time.sleep(0.3)                     # let the HTTP answer leave first
            self.stop()
            for fn in list(self.on_handoff):
                try:
                    fn()
                except Exception:
                    pass
        threading.Thread(target=go, name='engine-handoff', daemon=True).start()


def data_root() -> Path:
    from ..host import current
    return Path(current().data_dir())


def start(root: Path | None = None, host: str = '127.0.0.1', port: int = 0, ticker: bool = True,
          detect: bool = True, vault: bool = False) -> Handle:
    from ..extras import activate
    activate()                                           # 0.14: parts Mona added itself (Purrview PDF …)
    from .core import Engine
    from .lock import DataLock
    from .server import Server
    root = Path(root) if root else data_root()
    lock = DataLock(root)
    if not lock.acquire():
        raise RuntimeError('Agent Hub is already running for this data folder (another window or the background '
                           'service): connect to it instead.')
    try:
        if vault:
            from .vault import install
            install(root / 'engine')
        engine = Engine(root, detect=detect)
        server = Server(engine, host=host, port=port).start()
        tick = None
        if ticker:
            from .background import Ticker
            tick = Ticker(engine)
            engine.ticker = tick
            engine.loop.call_soon(tick.start)
            # 0.33.1: Mona's own LaTeX engine is no longer downloaded at start: the LaTeX page installs it the first
            # time it is opened on a computer without LaTeX (Documents.latex_overview)
        handle = Handle(engine, server, lock, tick)
        engine.handle = handle
        return handle
    except Exception:
        lock.release()
        raise


def start_embedded(root: Path | None = None, **kwargs) -> Handle:
    return start(root, host='127.0.0.1', port=0, **kwargs)


def connect_local(root: Path | None = None, timeout: float = 2.0) -> dict | None:
    """{'url', 'token'} of a running engine for this data folder, or None."""
    root = Path(root) if root else data_root()
    try:
        info = json.loads((root / 'engine' / 'server.json').read_text(encoding='utf8'))
        token = (root / 'engine' / 'local-token').read_text(encoding='utf8').strip()
    except (OSError, ValueError):
        return None
    from .lock import owner
    if not owner(root):
        return None
    try:
        with urllib.request.urlopen(info['url'] + '/api/v1/hello', timeout=timeout) as resp:
            if resp.status != 200:
                return None
            hello = json.loads(resp.read().decode('utf8') or '{}')
    except (OSError, ValueError, KeyError):
        return None
    return {'url': info['url'], 'token': token, 'version': str(hello.get('version', '')),
            'contract': list(hello.get('contract') or [])}


def _version(text: str) -> tuple:
    import re
    return tuple(int(n) for n in re.findall(r'\d+', str(text or '').split('-')[0])[:4]) or (0,)


def open_shared(root: Path | None = None, wait: float = 15.0) -> dict:
    """How this app should reach the one engine of the shared data folder.

    * ``{'mode': 'connect', 'url', 'token'}`` — an engine already runs (the background service or the other app)
      and is at least as new as this one: use it.
    * ``{'mode': 'start'}`` — none runs (or an older, idle one handed the folder over): start one here.
    * ``{'mode': 'incompatible', 'message'}`` — the running engine speaks another major host contract.
    Never two engines on the same data: the folder's lock decides.
    """
    from .. import __version__
    from ..host import CONTRACT
    import time
    root = Path(root) if root else data_root()
    found = connect_local(root)
    if not found:
        return {'mode': 'start'}
    theirs = tuple(found.get('contract') or ())
    if theirs and theirs[:1] != CONTRACT[:1]:
        return {'mode': 'incompatible', 'message': (
            f"The Agent Hub engine already running on this computer ({found.get('version') or 'unknown version'}) "
            f"uses host contract {'.'.join(map(str, theirs))}; this one needs {'.'.join(map(str, CONTRACT))}. "
            'Update the older app, or close it and start again.')}
    if _version(found.get('version', '')) >= _version(__version__):
        return dict(found, mode='connect')
    # the running engine is older: ask it to hand over when it is idle; otherwise it keeps serving both
    try:
        req = urllib.request.Request(found['url'] + '/api/v1/engine/handoff', data=b'{}', method='POST',
                                     headers={'Authorization': 'Bearer ' + found['token'],
                                              'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=5) as resp:
            answer = json.loads(resp.read().decode('utf8') or '{}')
    except (OSError, ValueError):
        answer = {}
    if not answer.get('ok'):
        return dict(found, mode='connect', note=answer.get('reason', ''))
    from .lock import owner
    end = time.time() + wait
    while time.time() < end and owner(root):
        time.sleep(0.2)
    return {'mode': 'start'} if not owner(root) else dict(found, mode='connect')
