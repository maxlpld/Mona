"""The files of the offline copy and the plan between this computer, the server and the last sync.

Three-way, file by file (``base`` is the content both sides had at the last sync):

* same on both sides → nothing to do;
* changed here only → sent; changed there only → fetched;
* deleted here and not changed there → deleted there (into its trash); and the other way round;
* changed on both sides (or new on both, different) → a conflict: the server's version keeps the name, this
  computer's is kept beside it as ``name (offline copy, 2026-12-29 1102).ext`` and sent too. Nothing is lost."""
from __future__ import annotations

import datetime as dt
import hashlib
import os
from pathlib import Path

from . import rules


def file_hash(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, 'rb') as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def scan(root: Path, hashes: dict, root_id: str = 'documents', areas: set[str] | None = None) -> dict[str, str]:
    """{path: sha1} of the files of ``root`` that are copied. ``hashes`` ({abs path: [size, mtime_ns, sha1]}) is
    updated, so unchanged files are not read again."""
    out = {}
    if not root.is_dir():
        return out
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = os.path.relpath(dirpath, root)
        rel_dir = '' if rel_dir == '.' else rel_dir.replace(os.sep, '/')
        dirnames[:] = [d for d in dirnames if d not in rules.SKIP_DIRS and not rules.SKIP_DIR_RE.match(d)]
        if root_id == 'data' and not rel_dir:                 # 0.31.9: only Mona's data, never its work folders
            dirnames[:] = [d for d in dirnames if d in rules.DATA_TOP]
        for name in filenames:
            rel = f'{rel_dir}/{name}' if rel_dir else name
            if not rules.wanted(rel, root_id=root_id, areas=areas):
                continue
            p = Path(dirpath) / name
            try:
                if os.path.islink(p):
                    continue
                st = p.stat()
            except OSError:
                continue
            key = str(p)
            hit = hashes.get(key)
            if hit and hit[0] == st.st_size and hit[1] == st.st_mtime_ns:
                out[rel] = hit[2]
                continue
            try:
                sha = file_hash(p)
            except OSError:
                continue
            hashes[key] = [st.st_size, st.st_mtime_ns, sha]
            out[rel] = sha
    return out


def plan(local: dict[str, str], remote: dict[str, list], base: dict[str, str],
         root_id: str = 'documents', areas: set[str] | None = None) -> list[tuple[str, str]]:
    """``[(op, path)]`` — op: pull, push, del_local, del_remote, conflict, same (both have the same: remember it),
    forget (gone on both sides)."""
    ops = []
    for rel in sorted(set(local) | set(remote) | set(base)):
        if not rules.wanted(rel, root_id=root_id, areas=areas):
            continue
        l = local.get(rel)
        r = remote[rel][2] if rel in remote else None
        b = base.get(rel)
        if l == r:
            if l is None:
                ops.append(('forget', rel))
            elif b != l:
                ops.append(('same', rel))
            continue
        if l == b:                          # changed (or deleted) on the server only
            ops.append(('pull', rel) if r is not None else ('del_local', rel))
        elif r == b:                        # changed (or deleted) here only
            ops.append(('push', rel) if l is not None else ('del_remote', rel))
        elif l is None:                     # deleted here, changed there: the server's version comes back
            ops.append(('pull', rel))
        elif r is None:                     # deleted there, changed here: this one goes back
            ops.append(('push', rel))
        else:
            ops.append(('conflict', rel))
    return ops


def conflict_name(rel: str, label: str = 'offline copy') -> str:
    p = Path(rel)
    stamp = dt.datetime.now().strftime('%Y-%m-%d %H%M')
    return str(p.with_name(f'{p.stem} ({label}, {stamp}){p.suffix}')).replace(os.sep, '/')
