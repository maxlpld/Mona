"""The background sync of the offline copy (no Qt: the desktop app shows its state, tests drive it directly)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import mirror, records, rules

SYNC_EVERY = 60.0            # seconds between two syncs while the server answers
PROBE_EVERY = 8.0            # seconds between two tries while it does not
PROBE_TIMEOUT = 4.0


class Offline(Exception):
    """The server cannot be reached (no network, Tailscale down, server asleep)."""


def offline_home(data_root) -> Path:
    return Path(data_root) / 'offline'


def documents_mirror(data_root) -> Path:
    """The documents folder of the offline copy (the local Mona uses it as its documents folder)."""
    return offline_home(data_root) / 'Documents'


class Travel:
    def __init__(self, url: str, token: str, data_root, on_change=None, opener=None):
        self.url = url.rstrip('/')
        self.token = token
        self.data_root = Path(data_root)
        self.home = offline_home(data_root)
        self.home.mkdir(parents=True, exist_ok=True)
        self.engine_running = False          # 0.31.9: this computer's Mona runs on the copy: its data is not replaced
        self.state_file = self.home / 'state.json'
        self.on_change = on_change or (lambda state: None)
        self.opener = opener or urllib.request.urlopen
        self.lock = threading.RLock()
        self.wake_event = threading.Event()
        self.stopping = False
        self.thread = None
        self.saved = self._load()
        self.saved.setdefault('since', time.time())        # when this computer's copy began (see _replay)
        self.state = {'online': None, 'phase': 'starting', 'done': 0, 'total': 0, 'bytes_done': 0, 'bytes_total': 0,
                      'last_sync': self.saved.get('last_sync', 0), 'conflicts': self.saved.get('conflicts', [])[-50:],
                      'pending': 0, 'message': '', 'using_local': False, 'areas': sorted(self.areas()),
                      'all_areas': rules.AREAS, 'size': self.saved.get('size', 0)}
        self.offline_since = 0.0
        self.warm_queue: list[Path] = []

    # ---------------------------------------------------------------- saved state
    def _load(self) -> dict:
        try:
            return json.loads(self.state_file.read_text(encoding='utf8'))
        except (OSError, ValueError):
            return {}

    def _save(self):
        with self.lock:
            tmp = self.state_file.with_suffix('.tmp')
            tmp.write_text(json.dumps(self.saved), encoding='utf8')
            tmp.replace(self.state_file)

    def areas(self) -> set[str]:
        chosen = self.saved.get('areas')
        return set(chosen) if isinstance(chosen, list) else set(rules.AREAS)

    def set_areas(self, areas: list[str]):
        self.saved['areas'] = [a for a in areas if a in rules.AREAS]
        self._save()
        self._set(areas=sorted(self.areas()))
        self.wake()

    def local_root(self, rid: str, name: str = '') -> Path:
        if rid == 'documents':
            return self.home / 'Documents'
        if rid == 'data':                                  # 0.31.9: chats, projects, notes … of this computer's Mona
            return self.data_root
        if rid == 'library':
            return self.data_root / 'library'
        safe = ''.join(c if c.isalnum() or c in '-_. ' else '_' for c in (name or rid)).strip() or rid
        return self.home / 'Linked' / rid[-6:] / safe          # the folder keeps its own name in the LaTeX page

    def linked_roots(self) -> list[dict]:
        """The LaTeX projects and presentations opened from elsewhere on the server, as they are here."""
        out = []
        for rid, info in (self.saved.get('roots') or {}).items():
            if rid not in ('documents', 'data', 'library'):
                out.append({'id': rid, 'kind': info.get('kind', 'latex'), 'name': info.get('name', ''),
                            'path': str(self.local_root(rid, info.get('name', ''))), 'server': info.get('path', '')})
        return out

    # ---------------------------------------------------------------- state for the window
    def _set(self, **changes):
        with self.lock:
            self.state.update(changes)
            snapshot = dict(self.state)
        try:
            self.on_change(snapshot)
        except Exception:
            pass

    def snapshot(self) -> dict:
        with self.lock:
            return dict(self.state)

    # ---------------------------------------------------------------- the server
    def _request(self, method: str, path: str, query: dict | None = None, data=None, headers: dict | None = None,
                 timeout: float = 30.0):
        url = self.url + path + ('?' + urllib.parse.urlencode(query) if query else '')
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={'Authorization': 'Bearer ' + self.token, **(headers or {})})
        try:
            return self.opener(req, timeout=timeout)
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
            raise Offline(str(getattr(exc, 'reason', exc))) from None

    def _json(self, method: str, path: str, query: dict | None = None, timeout: float = 60.0):
        with self._request(method, path, query, timeout=timeout) as r:
            return json.loads(r.read().decode('utf8'))

    def probe(self) -> bool:
        try:
            with self._request('GET', '/api/v1/hello', timeout=PROBE_TIMEOUT) as r:
                r.read()
            return True
        except Offline:
            return False
        except urllib.error.HTTPError:
            return True                     # it answered

    # ---------------------------------------------------------------- the loop
    def start(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self.run, daemon=True, name='mona-offline-copy')
            self.thread.start()
        return self

    def stop(self):
        self.stopping = True
        self.wake_event.set()

    def wake(self):
        self.wake_event.set()

    def run(self):
        last = 0.0
        while not self.stopping:
            online = self.probe()
            was = self.state.get('online')
            if not online:
                if was is not False:
                    self.offline_since = time.time()
                self._set(online=False, phase='offline', pending=self.pending_count(), message='')
                wait = PROBE_EVERY
            else:
                self._set(online=True)
                if was is False or time.time() - last >= SYNC_EVERY or self.wake_event.is_set():
                    self.wake_event.clear()
                    try:
                        self.sync()
                        last = time.time()
                    except Offline:
                        self._set(online=False, phase='offline')
                        continue
                    except urllib.error.HTTPError as exc:
                        self._set(phase='error', message=('pair this computer with the server again'
                                                          if exc.code == 401 else f'the server answered {exc.code}'))
                    except Exception as exc:                    # a full disk, a file in use …
                        self._set(phase='error', message=str(exc)[:200])
                    self.warm_up()
                wait = SYNC_EVERY
            self.wake_event.wait(wait)
            if self.stopping:
                return

    def pending_count(self) -> int:
        """Changes made here since the last sync (shown while offline)."""
        n = 0
        hashes = self.saved.setdefault('hashes', {})
        for store, rel in rules.RECORD_STORES.items():
            base = self._record_base(store)
            if base is not None:
                mine = records.read(self.data_root / rel, store)
                n += sum(len({k for k in set(base.get(c, {})) | set(mine.get(c, {}))
                              if base.get(c, {}).get(k) != mine.get(c, {}).get(k)}) for c in records.COLLECTIONS[store])
        for rid, info in (self.saved.get('roots') or {}).items():
            if rid == 'data':
                continue
            root = self.local_root(rid, info.get('name', ''))
            local = mirror.scan(root, hashes, rid, self.areas() if rid == 'documents' else None)
            base = info.get('base') or {}
            n += sum(1 for k, v in local.items() if base.get(k) != v) + sum(1 for k in base if k not in local)
        return n

    # ---------------------------------------------------------------- one sync
    def sync(self) -> dict:
        if not self.token:
            self._set(phase='error', message='pair this computer with the server first')
            return {}
        self._set(phase='syncing', done=0, total=0, bytes_done=0, bytes_total=0, message='')
        roots = self._json('GET', '/api/v1/sync/roots')['roots']
        self._replay()                                      # notes, to-do, calendar, projects changed here first
        if any(r['id'] == 'data' for r in roots) and not self.engine_running:
            self._backup_once()
        known = self.saved.setdefault('roots', {})
        for r in roots:
            info = known.setdefault(r['id'], {'base': {}})
            info.update(name=r['name'], path=r['path'], kind=r.get('kind', 'documents'))
        hashes = self.saved.setdefault('hashes', {})
        work = []
        for r in roots:
            rid = r['id']
            if rid == 'data' and self.engine_running:
                continue                                    # replaced only while this computer's Mona is stopped
            areas = self.areas() if rid == 'documents' else None
            remote = self._json('GET', '/api/v1/sync/manifest', {'root': rid}, timeout=600)['files']
            root = self.local_root(rid, r['name'])
            root.mkdir(parents=True, exist_ok=True)
            local = mirror.scan(root, hashes, rid, areas)
            base = known[rid].setdefault('base', {})
            if rid == 'data':                               # the server's version, always (records were merged)
                for rel in sorted(set(remote) | set(base)):
                    if rel in remote and local.get(rel) != remote[rel][2]:
                        work.append((rid, root, 'pull', rel, remote[rel], local.get(rel)))
                    elif rel not in remote and rel in local and rel in base:   # gone from the server (not made here)
                        work.append((rid, root, 'del_local', rel, None, local.get(rel)))
                    elif rel in remote and base.get(rel) != remote[rel][2]:
                        work.append((rid, root, 'same', rel, remote[rel], local.get(rel)))
                    elif rel not in remote and rel not in local and rel in base:
                        work.append((rid, root, 'forget', rel, None, None))
                continue
            for op, rel in mirror.plan(local, remote, base, rid, areas):
                work.append((rid, root, op, rel, remote.get(rel), local.get(rel)))
        total_bytes = sum((w[4][0] if w[4] else 0) if w[2] in ('pull', 'conflict') else
                          (self._size(w[1] / w[3]) if w[2] == 'push' else 0) for w in work)
        moving = [w for w in work if w[2] not in ('same', 'forget')]
        self._set(total=len(moving), bytes_total=total_bytes)
        done = 0
        changed_latex: set[Path] = set()
        conflicts = self.saved.setdefault('conflicts', [])
        for rid, root, op, rel, rinfo, lsha in work:
            base = known[rid]['base']
            path = root / rel
            if op == 'same':
                base[rel] = rinfo[2] if (rid == 'data' and rinfo) else lsha
            elif op == 'forget':
                base.pop(rel, None)
            elif op == 'pull':
                self._download(rid, rel, path, rinfo)
                base[rel] = rinfo[2]
                changed_latex.add(path)
            elif op == 'push':
                sent = self._upload(rid, rel, path)
                base[rel] = sent.get('sha1') or lsha
            elif op == 'del_local':
                self._local_trash(path, rid, rel)
                base.pop(rel, None)
            elif op == 'del_remote':
                with self._request('DELETE', '/api/v1/sync/file', {'root': rid, 'path': rel}):
                    pass
                base.pop(rel, None)
            elif op == 'conflict':
                mine = mirror.conflict_name(rel)
                keep = root / mine
                keep.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(path), str(keep))
                self._download(rid, rel, path, rinfo)
                base[rel] = rinfo[2]
                sent = self._upload(rid, mine, keep)
                base[mine] = sent.get('sha1') or mirror.file_hash(keep)
                conflicts.append({'path': rel, 'kept': mine, 'root': rid, 'time': time.time()})
                changed_latex.add(path)
            if op not in ('same', 'forget'):
                done += 1
                self._set(done=done)
                if done % 20 == 0:
                    self._save()
        if not self.engine_running:                         # the stores as they are now: the next base
            for store, rel in rules.RECORD_STORES.items():
                self._set_record_base(store, records.read(self.data_root / rel, store))
        self.saved['conflicts'] = conflicts[-50:]
        self.saved['last_sync'] = time.time()
        self.saved['size'] = self._mirror_size()
        self._prune_hashes()
        self._save()
        for p in changed_latex:
            proj = self._latex_project(p)
            if proj and proj not in self.warm_queue:
                self.warm_queue.append(proj)
        self._set(phase='synced', pending=0, last_sync=self.saved['last_sync'], conflicts=self.saved['conflicts'],
                  size=self.saved['size'], done=done, total=len(moving))
        return {'moved': done}

    # ---------------------------------------------------------------- 0.31.9: records changed offline
    def _record_base(self, store: str):
        try:
            return json.loads((self.home / 'base' / f'{store}.json').read_text(encoding='utf8'))
        except (OSError, ValueError):
            return None

    def _set_record_base(self, store: str, data: dict):
        folder = self.home / 'base'
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / f'{store}.json.tmp'
        tmp.write_text(json.dumps(data), encoding='utf8')
        tmp.replace(folder / f'{store}.json')

    def _first_time(self, store: str, mine: dict) -> dict:
        """Before the first copy, this computer's Mona holds only what it made itself: its built-in projects and
        its own Inbox are not sent (the server has its own); what you made offline after the copy began is."""
        since = float(self.saved.get('since') or 0)

        def made_here(rec):
            v = rec.get('created', rec.get('updated'))
            try:
                return float(v) >= since
            except (TypeError, ValueError):
                import datetime as _dt
                try:
                    return _dt.datetime.fromisoformat(str(v).replace('Z', '+00:00')).timestamp() >= since
                except ValueError:
                    return False
        out = {c: {} for c in records.COLLECTIONS[store]}
        try:
            from ..host import GENERAL_PROJECTS
            built_in = {p['id'] for p in GENERAL_PROJECTS}
        except Exception:
            built_in = set()
        inbox_here = {k for k, v in (mine.get('lists') or {}).items() if v.get('kind') == 'inbox'}
        for c, recs in mine.items():
            for k, rec in recs.items():
                if k in built_in or k in inbox_here or not made_here(rec):
                    continue
                out[c][k] = rec
        if store == 'todo' and inbox_here and out.get('tasks'):
            try:                                          # tasks of this computer's Inbox go to the server's Inbox
                with self._request('GET', '/api/v1/sync/file', {'root': 'data', 'path': 'organizer/todo.json'}) as r:
                    theirs = json.loads(r.read().decode('utf8'))
                inbox = next((k for k, v in (theirs.get('lists') or {}).items() if v.get('kind') == 'inbox'), None)
            except Exception:
                inbox = None
            for t in out['tasks'].values():
                if inbox and t.get('list') in inbox_here:
                    t['list'] = inbox
        return out

    def _replay(self):
        for store, rel in rules.RECORD_STORES.items():
            path = self.data_root / rel
            if not path.is_file():
                continue
            mine = records.read(path, store)
            base = self._record_base(store)
            if base is None:
                base = {c: {} for c in records.COLLECTIONS[store]}
                mine = self._first_time(store, mine)
                if not any(mine.values()):
                    continue
            elif not records.changed(base, mine):
                continue
            with self._request('POST', '/api/v1/sync/merge', data=json.dumps({'store': store, 'base': base, 'mine': mine}).encode(),
                               headers={'Content-Type': 'application/json'}, timeout=60) as r:
                json.loads(r.read().decode('utf8'))
            if self.engine_running:                         # what was sent is not sent again
                self._set_record_base(store, records.read(path, store))

    def _backup_once(self):
        """The first time Mona's data arrives on this computer, what this computer's own Mona had is kept aside."""
        if self.saved.get('backed_up'):
            return
        dest = self.home / ('before-copy-' + time.strftime('%Y-%m-%d'))
        for name in ('projects.json', 'organizer', 'chats', 'library', 'files'):
            src = self.data_root / name
            try:
                if src.is_dir():
                    shutil.copytree(src, dest / name, dirs_exist_ok=True)
                elif src.is_file():
                    dest.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dest / name)
            except OSError:
                pass
        self.saved['backed_up'] = True
        self._save()

    @staticmethod
    def _size(p: Path) -> int:
        try:
            return p.stat().st_size
        except OSError:
            return 0

    def _mirror_size(self) -> int:
        total = 0
        for dirpath, _d, files in os.walk(self.home):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(dirpath, f))
                except OSError:
                    pass
        return total

    def _prune_hashes(self):
        hashes = self.saved.get('hashes') or {}
        for key in [k for k in hashes if not os.path.exists(k)]:
            hashes.pop(key, None)

    def _progress(self, n: int):
        with self.lock:
            self.state['bytes_done'] = self.state.get('bytes_done', 0) + n
            now = time.time()
            if now - getattr(self, '_last_emit', 0) < 0.4:
                return
            self._last_emit = now
        self._set()

    def _download(self, rid: str, rel: str, path: Path, rinfo):
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name('.' + path.name + '.mona-sync.part')
        with self._request('GET', '/api/v1/sync/file', {'root': rid, 'path': rel}, timeout=120) as r, open(temp, 'wb') as out:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                out.write(chunk)
                self._progress(len(chunk))
        temp.replace(path)
        mtime = float(rinfo[1]) if rinfo else 0
        if mtime:
            os.utime(path, (mtime, mtime))
        st = path.stat()
        self.saved.setdefault('hashes', {})[str(path)] = [st.st_size, st.st_mtime_ns, rinfo[2]]

    def _upload(self, rid: str, rel: str, path: Path) -> dict:
        st = path.stat()
        travel = self

        class Reader:
            def __init__(self, f):
                self.f = f

            def read(self, n=-1):
                chunk = self.f.read(1 << 20 if n is None or n < 0 else min(n, 1 << 20))
                travel._progress(len(chunk))
                return chunk

        with open(path, 'rb') as f:
            with self._request('PUT', '/api/v1/sync/file', {'root': rid, 'path': rel, 'mtime': repr(st.st_mtime)},
                               data=Reader(f), headers={'Content-Length': str(st.st_size),
                                                        'Content-Type': 'application/octet-stream'}, timeout=300) as r:
                return json.loads(r.read().decode('utf8'))

    def _local_trash(self, path: Path, rid: str, rel: str):
        if not path.exists():
            return
        bin_ = self.home / 'Trash' / time.strftime('%Y-%m-%d') / rid / rel
        bin_.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(path), str(bin_))

    # ---------------------------------------------------------------- LaTeX ready for the train
    def _latex_project(self, path: Path) -> Path | None:
        """The LaTeX project a file belongs to (a folder of Documents/LaTeX, or a linked LaTeX folder)."""
        latex = self.home / 'Documents' / 'LaTeX'
        try:
            rel = path.relative_to(latex)
            return latex / rel.parts[0] if len(rel.parts) > 1 else None
        except ValueError:
            pass
        for r in self.linked_roots():
            root = Path(r['path'])
            if r['kind'] == 'latex' and (root == path or root in path.parents):
                return root
        return None

    def warm_up(self):
        """Compile what changed once here, so its PDF is there and every package it needs is on this computer
        before the network goes (Mona's own LaTeX engine fetches a package the first time a document uses it)."""
        if not self.warm_queue or self.stopping:
            return
        try:
            from ..documents import tex, latex_project
        except Exception:
            return
        engine = tex.best_engine('latexmk')
        if engine is None:
            if self.saved.get('tex_install_tried'):
                return
            self.saved['tex_install_tried'] = True
            self._save()
            try:
                from ..documents import tex_install
                tex_install.install_engine(log=lambda *_: None)
            except Exception:
                return
            engine = tex.best_engine('latexmk')
            if engine is None:
                return
        while self.warm_queue and not self.stopping and self.state.get('online'):
            project = self.warm_queue.pop(0)
            main = latex_project.main_file(project) if project.is_dir() else None
            if main is None:
                continue
            self._set(message=f'Preparing {project.name} for offline …')
            (project / tex.BUILD_DIR).mkdir(exist_ok=True)
            for cmd in tex.compile_steps(engine, main.relative_to(project)):
                try:
                    subprocess.run(cmd, cwd=project, capture_output=True, timeout=600, env=dict(os.environ, PATH=tex.search_path()))
                except Exception:
                    break
        self._set(message='')
