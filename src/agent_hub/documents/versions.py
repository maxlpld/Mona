"""0.26: versions of a small project (a model, a live app): a copy of its files each time Mona or the user finishes a
change, to step back and forth and to restore. Kept in ``.versions/`` inside the project."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import time
from pathlib import Path

FOLDER = '.versions'
KEEP = 60
SKIP = {FOLDER, '.git', 'node_modules', '__pycache__', '.venv', 'venv', 'build', '.trash'}
MAX_TOTAL = 40_000_000
_lock = threading.Lock()


def files_of(folder: Path, only=None) -> list[Path]:
    out, total = [], 0
    for root, dirs, names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d not in SKIP and not d.startswith('.'))
        for n in sorted(names):
            p = Path(root) / n
            rel = p.relative_to(folder).as_posix()
            if n.startswith('.') or n.endswith('.part') or p.is_symlink() or (only and not only(rel)):
                continue
            try:
                total += p.stat().st_size
            except OSError:
                continue
            if total > MAX_TOTAL or len(out) >= 2000:
                return out
            out.append(p)
    return out


def fingerprint(folder: Path, only=None) -> str:
    h = hashlib.sha256()
    for p in files_of(folder, only):
        try:
            h.update(p.relative_to(folder).as_posix().encode() + b'\0' + hashlib.sha256(p.read_bytes()).digest())
        except OSError:
            pass
    return h.hexdigest()[:20]


def listing(folder: Path) -> list[dict]:
    try:
        return json.loads((Path(folder) / FOLDER / 'index.json').read_text(encoding='utf8'))
    except (OSError, ValueError):
        return []


def snapshot(folder: Path, by: str = 'mona', note: str = '', only=None) -> dict | None:
    """Keep the files as they are now as a new version (None when nothing changed since the last one)."""
    folder = Path(folder)
    with _lock:
        have = listing(folder)
        mark = fingerprint(folder, only)
        files = files_of(folder, only)
        if not files or (have and have[-1]['mark'] == mark):
            return None
        n = have[-1]['n'] + 1 if have else 1
        target = folder / FOLDER / str(n)
        shutil.rmtree(target, ignore_errors=True)
        for p in files:
            t = target / p.relative_to(folder)
            t.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, t)
        item = {'n': n, 'at': round(time.time(), 1), 'by': by, 'note': str(note or '')[:200], 'mark': mark}
        have.append(item)
        for old in have[:-KEEP]:
            shutil.rmtree(folder / FOLDER / str(old['n']), ignore_errors=True)
        have = have[-KEEP:]
        tmp = folder / FOLDER / 'index.json.part'
        tmp.write_text(json.dumps(have), encoding='utf8')
        tmp.replace(folder / FOLDER / 'index.json')
        return item


def path_of(folder: Path, n) -> Path:
    n = int(n)
    if not any(v['n'] == n for v in listing(folder)):
        raise KeyError('no such version')
    return Path(folder) / FOLDER / str(n)


def restore(folder: Path, n, only=None) -> dict:
    """Bring the files of version ``n`` back (what is there now is kept as a version first)."""
    folder = Path(folder)
    source = path_of(folder, n)
    snapshot(folder, 'you', 'before going back', only)
    keep = {p.relative_to(source).as_posix() for p in files_of(source)}
    for p in files_of(folder, only):
        if p.relative_to(folder).as_posix() not in keep:
            p.unlink(missing_ok=True)
    for rel in keep:
        t = folder / rel
        t.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / rel, t)
    return snapshot(folder, 'you', f'version {n} again', only) or listing(folder)[-1]
