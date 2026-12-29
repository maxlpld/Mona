"""0.31.7: the server's side of the desktop app's offline copy (``agent_hub.travel``).

Routes (any paired device):

* ``GET /api/v1/sync/roots`` — the folders that are copied: the documents folder, and the LaTeX projects and
  presentations opened from elsewhere (a project folder in ~/github …).
* ``GET /api/v1/sync/manifest?root=`` — ``{files: {path: [size, mtime, sha1]}}`` of one of them.
* ``GET /api/v1/sync/file?root=&path=`` — the file, streamed (a picture of several GB never sits in memory).
* ``PUT /api/v1/sync/file?root=&path=&mtime=`` — body: the new content (written to disk as it arrives).
* ``DELETE /api/v1/sync/file?root=&path=`` — the file goes to ``.Trash-sync/<date>/`` of the documents folder."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import shutil
import threading
from pathlib import Path

from ..travel import rules
from .server import FileReply, body_source

_hash_lock = threading.Lock()


def file_hash(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, 'rb') as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


class HashCache:
    """sha1 of files, computed again only when their size or time changed (kept on disk between starts)."""

    def __init__(self, path: Path):
        self.path = path
        self.data: dict[str, list] = {}
        self.dirty = 0
        try:
            self.data = json.loads(path.read_text(encoding='utf8'))
        except (OSError, ValueError):
            self.data = {}

    def get(self, p: Path, st: os.stat_result) -> str:
        key = str(p)
        hit = self.data.get(key)
        if hit and hit[0] == st.st_size and hit[1] == st.st_mtime_ns:
            return hit[2]
        sha = file_hash(p)
        self.data[key] = [st.st_size, st.st_mtime_ns, sha]
        self.dirty += 1
        return sha

    def save(self):
        if not self.dirty:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps(self.data), encoding='utf8')
            tmp.replace(self.path)
            self.dirty = 0
        except OSError:
            pass


def manifest(root: Path, cache: HashCache, root_id: str = 'documents') -> dict:
    files = {}
    if not root.is_dir():
        return files
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = os.path.relpath(dirpath, root)
        rel_dir = '' if rel_dir == '.' else rel_dir.replace(os.sep, '/')
        dirnames[:] = [d for d in dirnames if d not in rules.SKIP_DIRS and not rules.SKIP_DIR_RE.match(d)]
        if root_id == 'data' and not rel_dir:                 # 0.31.9: only Mona's data, never its work folders
            dirnames[:] = [d for d in dirnames if d in rules.DATA_TOP]
        for name in filenames:
            rel = f'{rel_dir}/{name}' if rel_dir else name
            if not rules.wanted(rel, root_id=root_id):
                continue
            p = Path(dirpath) / name
            try:
                st = p.stat()
                if not os.path.isfile(p) or os.path.islink(p):
                    continue
                files[rel] = [st.st_size, st.st_mtime, cache.get(p, st)]
            except OSError:
                continue
    return files


def inside(root: Path, rel: str) -> Path:
    rel = str(rel or '').replace('\\', '/').lstrip('/')
    if not rel or any(part in ('..', '') for part in rel.split('/')):
        raise PermissionError('not a path of this folder')
    target = (root / rel).resolve()
    if root.resolve() not in target.parents:
        raise PermissionError('not a path of this folder')
    return target


class SyncRoutes:
    def __init__(self, api):
        self.api = api
        self.engine = api.engine
        self._cache = None
        self._lock = threading.Lock()

    def register(self, r):
        r('GET', '/api/v1/sync/roots', self.roots)
        r('GET', '/api/v1/sync/manifest', self.manifest)
        r('GET', '/api/v1/sync/file', self.get_file)
        r('PUT', '/api/v1/sync/file', self.put_file)
        r('DELETE', '/api/v1/sync/file', self.delete_file)
        r('POST', '/api/v1/sync/merge', self.merge)              # 0.31.9: notes, to-do, calendar, projects

    # ---------------------------------------------------------------- places
    def cache(self) -> HashCache:
        if self._cache is None:
            self._cache = HashCache(Path(self.engine.root) / 'engine' / 'sync-hashes.json')
        return self._cache

    def documents_home(self) -> Path:
        from ..documents import settings
        return Path(settings.documents_home(settings.load())).expanduser()

    def root_list(self) -> list[dict]:
        from ..documents import settings
        home = self.documents_home()
        out = [{'id': 'documents', 'name': 'Documents', 'path': str(home), 'kind': 'documents'}]
        seen = {str(home.resolve())}
        for kind in ('latex', 'slides'):
            try:
                folders = settings.recent(kind)
            except Exception:
                folders = []
            for p in folders:
                p = Path(p)
                if p.is_file():
                    p = p.parent
                try:
                    res = p.resolve()
                except OSError:
                    continue
                if str(res) in seen or home.resolve() in res.parents or not res.is_dir():
                    continue
                seen.add(str(res))
                rid = 'linked-' + hashlib.sha1(str(res).encode()).hexdigest()[:10]
                out.append({'id': rid, 'name': res.name, 'path': str(res), 'kind': kind})
        return out

    def data_root(self) -> Path:
        return Path(self.engine.root)

    def root(self, rid: str) -> Path:
        if rid == 'data':
            return self.data_root()
        if rid == 'library':
            return self.data_root() / 'library'
        for r in self.root_list():
            if r['id'] == rid:
                return Path(r['path'])
        raise KeyError('no such folder to sync')

    # ---------------------------------------------------------------- routes
    def roots(self, q):
        data = [{'id': 'data', 'name': 'Mona', 'path': str(self.data_root()), 'kind': 'data'},
                {'id': 'library', 'name': 'Project knowledge', 'path': str(self.data_root() / 'library'), 'kind': 'library'}]
        return {'roots': self.root_list() + data, 'areas': rules.AREAS, 'stores': list(rules.RECORD_STORES)}

    # ---------------------------------------------------------------- 0.31.9: records changed offline
    def merge(self, q):
        """Body ``{store, base, mine}`` ({collection: {id: record}} each): what this computer changed since the last
        sync goes into the server's store, record by record. Answers the store as it is now."""
        from ..travel import records
        store = str(q.get('store', ''))
        if store not in records.COLLECTIONS:
            raise ValueError('unknown store')
        base = q.get('base') or {}
        mine = q.get('mine') or {}
        if store == 'projects':
            def go():
                st = self.engine.store
                theirs = {p['id']: p for p in st.projects()}
                merged, _gone = records.merge3(base.get('items') or {}, mine.get('items') or {}, theirs)
                order = [k for k in theirs if k in merged] + [k for k in merged if k not in theirs]
                st._save_projects([merged[k] for k in order])
                return {'items': merged}
            out = self.api.call(go)
            self.engine.chats_changed()
            return {'store': store, 'now': out}

        def go_org(o):
            if store == 'notes':
                n = o.notes
                with n._lock:
                    data = n._load()
                    theirs = {x['id']: x for x in data['notes'] if isinstance(x, dict) and x.get('id')}
                    merged, _gone = records.merge3(base.get('items') or {}, mine.get('items') or {}, theirs)
                    order = [k for k in theirs if k in merged] + [k for k in merged if k not in theirs]
                    data['notes'] = [merged[k] for k in order]
                    n._save(data)
                return {'items': merged}
            f = (o.todo if store == 'todo' else o.calendar).file
            f.reload()
            now = {}
            import time as _time
            for c in records.COLLECTIONS[store]:
                merged, gone = records.merge3(base.get(c) or {}, mine.get(c) or {}, dict(f.data.get(c) or {}))
                f.data[c] = merged
                for key in gone:
                    f.data['deleted'][key] = _time.time()
                now[c] = merged
            f.save()
            return now
        out = self.api.org_call(go_org)
        try:
            o = self.engine.organizer
            if store in ('todo', 'calendar'):
                o.changed(store)
        except Exception:
            pass
        self.engine.events.publish('organizer.changed', kind=store)
        return {'store': store, 'now': out}

    def manifest(self, q):
        rid = q.q('root') or 'documents'
        root = self.root(rid)
        with self._lock:
            files = manifest(root, self.cache(), rid)
            self.cache().save()
        return {'root': rid, 'files': files}

    def get_file(self, q):
        rid = q.q('root') or 'documents'
        root = self.root(rid)
        target = inside(root, q.q('path'))
        if not target.is_file():
            raise FileNotFoundError('no such file')
        if not rules.wanted(q.q('path'), root_id=rid):
            raise PermissionError('this file is not copied')
        st = target.stat()
        return FileReply(target, headers={'X-Mona-Mtime': repr(st.st_mtime), 'X-Mona-Size': str(st.st_size)})

    def put_file(self, q):
        rid = q.q('root') or 'documents'
        if rid == 'data':
            raise PermissionError("Mona's data comes back record by record (/api/v1/sync/merge), never as files")
        root = self.root(rid)
        rel = q.q('path')
        if not rules.wanted(rel, root_id=rid):
            raise PermissionError('this file is not copied (raw videos stay on the device that filmed them)')
        target = inside(root, rel)
        src = body_source(q)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name('.' + target.name + '.mona-sync.part')
        if isinstance(src, Path):
            shutil.move(str(src), str(temp))
        else:
            temp.write_bytes(src or b'')
        try:
            mtime = float(q.q('mtime') or 0)
        except ValueError:
            mtime = 0.0
        if target.is_file():
            self._to_trash(root, rid, rel, target, copy=True)       # the version it replaces can be found again
        temp.replace(target)
        if mtime > 0:
            os.utime(target, (mtime, mtime))
        st = target.stat()
        with self._lock:
            sha = self.cache().get(target, st)
            self.cache().save()
        self.changed(rel)
        return {'path': rel, 'size': st.st_size, 'mtime': st.st_mtime, 'sha1': sha}

    def delete_file(self, q):
        rid = q.q('root') or 'documents'
        if rid == 'data':
            raise PermissionError("Mona's data comes back record by record, never as files")
        root = self.root(rid)
        rel = q.q('path')
        target = inside(root, rel)
        if target.is_file():
            self._to_trash(root, rid, rel, target)
            self.changed(rel)
        return {'path': rel, 'deleted': True}

    def _to_trash(self, root: Path, rid: str, rel: str, target: Path, copy: bool = False):
        day = dt.date.today().isoformat()
        bin_ = self.documents_home() / '.Trash-sync' / day / (rid if rid != 'documents' else '') / rel
        bin_ = Path(str(bin_).replace('//', '/'))
        bin_.parent.mkdir(parents=True, exist_ok=True)
        if bin_.exists():
            bin_ = bin_.with_name(f'{bin_.stem}.{dt.datetime.now().strftime("%H%M%S%f")}{bin_.suffix}')
        if copy:
            if target.stat().st_size <= 200_000_000:          # an old version of a huge file is not kept twice
                shutil.copy2(target, bin_)
        else:
            shutil.move(str(target), str(bin_))
        self._prune_trash()

    def _prune_trash(self):
        """Old trash goes after 30 days."""
        trash = self.documents_home() / '.Trash-sync'
        limit = (dt.date.today() - dt.timedelta(days=30)).isoformat()
        try:
            for day in trash.iterdir():
                if day.is_dir() and day.name < limit:
                    shutil.rmtree(day, ignore_errors=True)
        except OSError:
            pass

    def changed(self, rel: str):
        try:
            top = rel.split('/')[0].lower()
            kind = {'latex': 'latex', 'presentations': 'slides', 'posters': 'poster', 'cad': 'cad',
                    'astrophoto': 'astro'}.get(top, 'latex')
            self.engine.events.publish('docs.changed', kind=kind, path=rel, by='sync')
        except Exception:
            pass
