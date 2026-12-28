"""A star-removal program on this computer (0.31.3), for the "Remove the stars" step of Astrophoto.

Mona removes stars herself (``process.starless_builtin``). A dedicated program, when the user has one, does it better:
a command-line tool that reads a 16-bit TIFF and writes the same picture without its stars. It is looked for:

* at the place the user chose (Astrophoto › Remove the stars › Program), kept in ``<Astrophoto>/.settings.json``;
* in ``<Astrophoto>/.tools/`` (the documents folder is kept by the server's updates), the home folder and ``/opt``;
* on the PATH.

The chosen place may also be a whole command with ``{input}`` and ``{output}`` in it. Otherwise the program is called as
``program -i input.tif -o output.tif``, then as ``program input.tif output.tif`` if that gave nothing, from its own
folder (where its model files are).
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np

NAMES = ('starnet++', 'starnet2', 'starnet', 'run_starnet.sh', 'starnet++.exe')
TIMEOUT = 45 * 60


class ProgramError(RuntimeError):
    pass


def _settings(root: Path) -> Path:
    return Path(root) / '.settings.json'


def chosen(root: Path) -> str:
    try:
        return str(json.loads(_settings(root).read_text(encoding='utf8')).get('star_program') or '')
    except (OSError, ValueError, AttributeError):
        return ''


def choose(root: Path, value: str) -> None:
    f = _settings(root)
    try:
        data = json.loads(f.read_text(encoding='utf8'))
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    data['star_program'] = str(value or '').strip()
    tmp = f.with_suffix('.part')
    tmp.write_text(json.dumps(data, indent=1), encoding='utf8')
    tmp.replace(f)


def _runnable(p: Path) -> bool:
    return p.is_file() and os.access(p, os.X_OK)


def _search(folder: Path, depth: int = 3) -> Path | None:
    if not folder.is_dir():
        return None
    try:
        items = sorted(folder.iterdir())
    except OSError:
        return None
    for name in NAMES:
        for f in items:
            if f.name.lower() == name and _runnable(f):
                return f
    if depth <= 0:
        return None
    for f in items:
        if f.is_dir() and not f.is_symlink() and (depth > 1 or 'star' in f.name.lower()):
            got = _search(f, depth - 1)
            if got:
                return got
    return None


def find(root: Path) -> dict:
    """{'found', 'path', 'command', 'chosen'}: what would be run, and what the user chose (may be wrong)."""
    want = chosen(root)
    if want:
        if '{input}' in want and '{output}' in want:
            return {'found': True, 'path': want, 'command': True, 'chosen': want}
        p = Path(want).expanduser()
        got = p if _runnable(p) else (_search(p, 2) if p.is_dir() else None)
        return {'found': bool(got), 'path': str(got or ''), 'command': False, 'chosen': want}
    for name in NAMES:
        w = shutil.which(name)
        if w:
            return {'found': True, 'path': w, 'command': False, 'chosen': ''}
    home = Path.home()
    places = [Path(root) / '.tools']
    if home.is_dir():
        places += [d for d in sorted(home.iterdir()) if d.is_dir() and 'star' in d.name.lower()]
    if Path('/opt').is_dir():
        places += [d for d in sorted(Path('/opt').iterdir()) if d.is_dir() and 'star' in d.name.lower()]
    for d in places:
        got = _search(d, 3)
        if got:
            return {'found': True, 'path': str(got), 'command': False, 'chosen': ''}
    return {'found': False, 'path': '', 'command': False, 'chosen': ''}


def run(info: dict, a: np.ndarray, timeout: float = TIMEOUT) -> np.ndarray:
    """``a`` (h, w, 3), 0..1 → the same picture without its stars, 0..1."""
    import tifffile
    if not info.get('found'):
        raise ProgramError('no star-removal program was found')
    with tempfile.TemporaryDirectory(prefix='mona-stars-') as tmp:
        src, dst = Path(tmp) / 'input.tif', Path(tmp) / 'output.tif'
        tifffile.imwrite(src, (np.clip(a, 0, 1) * 65535 + 0.5).astype(np.uint16), photometric='rgb')
        env = dict(os.environ)
        if info.get('command'):
            tries = [(shlex.split(info['path'].replace('{input}', str(src)).replace('{output}', str(dst))), None)]
        else:
            prog = Path(info['path'])
            env['LD_LIBRARY_PATH'] = str(prog.parent) + (os.pathsep + env['LD_LIBRARY_PATH'] if env.get('LD_LIBRARY_PATH') else '')
            tries = [([str(prog), '-i', str(src), '-o', str(dst)], str(prog.parent)), ([str(prog), str(src), str(dst)], str(prog.parent))]
        said = ''
        for cmd, cwd in tries:
            dst.unlink(missing_ok=True)
            try:
                done = subprocess.run(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
            except subprocess.TimeoutExpired as exc:
                raise ProgramError('the star-removal program took too long') from exc
            except OSError as exc:
                raise ProgramError(f'the star-removal program cannot be started: {exc}') from exc
            if dst.is_file() and dst.stat().st_size > 0:
                return _read(dst, a.shape)
            said = (done.stderr or done.stdout or b'').decode('utf8', 'replace').strip().splitlines()[-1:] or ['']
            said = said[0][:300]
        raise ProgramError('the star-removal program gave no picture' + (f': {said}' if said else ''))


def _read(path: Path, shape) -> np.ndarray:
    import tifffile
    b = tifffile.imread(path)
    if b.ndim == 3 and b.shape[0] in (1, 3, 4) and b.shape[-1] not in (1, 3, 4):
        b = np.moveaxis(b, 0, -1)
    if b.ndim == 2:
        b = np.repeat(b[..., None], 3, axis=2)
    b = b[..., :3]
    if np.issubdtype(b.dtype, np.integer):
        out = b.astype(np.float32) / float(np.iinfo(b.dtype).max)
    else:
        out = np.clip(b.astype(np.float32), 0, 1)
    if out.shape[:2] != tuple(shape[:2]):                       # some programs pad the picture to their tile size
        from PIL import Image
        h, w = shape[:2]
        if out.shape[0] >= h and out.shape[1] >= w:
            out = out[:h, :w]
        else:
            out = np.stack([np.asarray(Image.fromarray(out[..., c]).resize((w, h), Image.BILINEAR)) for c in range(3)], axis=-1)
    return np.ascontiguousarray(out, dtype=np.float32)
