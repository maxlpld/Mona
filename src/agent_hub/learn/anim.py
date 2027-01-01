"""Manim animations of Purrsuit (0.28): a scene the tutor writes is rendered by the engine, by itself, into a video
shown in the lesson on every device.

* **Where Manim comes from**: Mona's own copy (``<data>/learn/manim``, installed by itself after an update), the
  Docker image's (``/opt/mona-manim``), or the Python environment Mona runs in. Formulas (``MathTex``) need LaTeX and
  ``dvisvgm`` too; without them the tutor is told to write ``Text``.
* **What may run**: only a scene. The code is read first (``check``): imports of ``manim``, ``numpy``, ``math`` and
  ``random`` only, no file, process or network access, no double-underscore tricks. It then runs in its own folder
  with a time limit. This keeps an honest mistake from doing harm; it is not a sandbox against a hostile author,
  which is why only a tutor's reply in your own chat starts it.
* **Cache**: a scene is rendered once (its id is the digest of its code); ``<data>/learn/anims/<id>/`` holds the
  code, the video and its state.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

ALLOWED_IMPORTS = {'manim', 'numpy', 'math', 'random', 'itertools', 'functools', 'colorsys', 'cmath', 'fractions'}
BANNED_NAMES = {'open', 'exec', 'eval', 'compile', '__import__', 'globals', 'locals', 'vars', 'getattr', 'setattr',
                'delattr', 'input', 'breakpoint', 'help', 'exit', 'quit', 'memoryview', 'SVGMobject', 'ImageMobject',
                'Code'}
BANNED_ATTRS = {'system', 'popen', 'remove', 'rmtree', 'unlink', 'load', 'save', 'savez', 'loadtxt', 'savetxt',
                'fromfile', 'tofile', 'genfromtxt', 'memmap', 'ctypeslib', 'f_globals', 'f_locals', 'gi_frame'}
TIMEOUT = 240
MAX_CODE = 30_000
QUALITY = {'low': '-ql', 'medium': '-qm', 'high': '-qh'}


class AnimError(ValueError):
    pass


def digest(code: str) -> str:
    return hashlib.sha256(code.strip().encode('utf8')).hexdigest()[:16]


def check(code: str) -> str:
    """The name of the scene to render, or AnimError saying what is not allowed."""
    if not code.strip():
        raise AnimError('the animation is empty')
    if len(code) > MAX_CODE:
        raise AnimError('the animation is too long (keep a scene under 30 000 characters)')
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise AnimError(f'Python syntax error on line {exc.lineno}: {exc.msg}') from exc
    scenes = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split('.')[0] not in ALLOWED_IMPORTS:
                    raise AnimError(f'import of {a.name} is not allowed (only manim, numpy, math, random)')
        elif isinstance(node, ast.ImportFrom):
            if (node.module or '').split('.')[0] not in ALLOWED_IMPORTS or node.level:
                raise AnimError(f'import from {node.module} is not allowed (only manim, numpy, math, random)')
        elif isinstance(node, ast.Name) and node.id in BANNED_NAMES:
            raise AnimError(f'{node.id} is not allowed in an animation')
        elif isinstance(node, ast.Attribute) and (node.attr.startswith('__') or node.attr in BANNED_ATTRS):
            raise AnimError(f'.{node.attr} is not allowed in an animation')
        elif isinstance(node, ast.Name) and node.id.startswith('__') and node.id != '__name__':
            raise AnimError(f'{node.id} is not allowed in an animation')
        elif isinstance(node, ast.ClassDef) and node.bases:
            base = node.bases[0]
            name = base.id if isinstance(base, ast.Name) else base.attr if isinstance(base, ast.Attribute) else ''
            if name.endswith('Scene'):
                scenes.append(node.name)
    if not scenes:
        raise AnimError('no scene: define one class that inherits from Scene and draws in construct()')
    return scenes[-1]


def _runs(python: str) -> bool:
    try:
        r = subprocess.run([python, '-c', 'import manim'], capture_output=True, timeout=60)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


class Animator:
    def __init__(self, root: Path, publish, conf=lambda: {}):
        self.root = Path(root) / 'learn'
        self.dir = self.root / 'anims'
        self.publish = publish
        self.conf = conf
        self.jobs: queue.Queue = queue.Queue()
        self.lock = threading.RLock()
        self.waiting: dict[str, list] = {}           # id → callbacks (ok, error) for when it is rendered
        self._python: str | None = None
        self._checked = 0.0
        self.install_state = {'running': False, 'log': '', 'error': ''}
        self._thread: threading.Thread | None = None

    # ---------------------------------------------------------------- what is installed
    def own_venv(self) -> Path:
        return self.root / 'manim'

    def python(self, fresh: bool = False) -> str:
        """The Python that has Manim ('' when none has)."""
        with self.lock:
            if self._python is not None and not fresh and time.time() - self._checked < 600:
                return self._python
            found = ''
            for cand in (str(self.conf().get('manim_python') or ''), str(self.own_venv() / 'bin' / 'python'),
                         '/opt/mona-manim/bin/python', sys.executable):
                if cand and Path(cand).exists() and _runs(cand):
                    found = cand
                    break
            self._python, self._checked = found, time.time()
            return found

    @staticmethod
    def has_latex() -> bool:
        return bool(shutil.which('latex') and shutil.which('dvisvgm'))

    def status(self) -> dict:
        py = self.python()
        return {'available': bool(py), 'python': py, 'latex': self.has_latex(), 'ffmpeg': bool(shutil.which('ffmpeg')),
                'install': dict(self.install_state), 'system_libs': self.system_libs()}

    @staticmethod
    def system_libs() -> list[str]:
        """What the computer still needs before Manim can be installed with pip (its text library is compiled)."""
        missing = []
        if not shutil.which('pkg-config'):
            missing.append('pkg-config')
        else:
            r = subprocess.run(['pkg-config', '--exists', 'pangocairo'], capture_output=True)
            if r.returncode:
                missing.append('libpango1.0-dev')
        if not (shutil.which('cc') or shutil.which('gcc')):
            missing.append('build-essential')
        return missing

    # ---------------------------------------------------------------- one scene
    def folder(self, aid: str) -> Path:
        if not re.match(r'^[0-9a-f]{16}$', aid or ''):
            raise KeyError('no such animation')
        return self.dir / aid

    def state(self, aid: str) -> dict:
        try:
            d = json.loads((self.folder(aid) / 'state.json').read_text(encoding='utf8'))
        except (OSError, ValueError):
            return {'id': aid, 'state': 'none'}
        d['id'] = aid
        return d

    def _set(self, aid: str, **fields) -> dict:
        f = self.folder(aid)
        f.mkdir(parents=True, exist_ok=True)
        d = {k: v for k, v in self.state(aid).items() if k != 'id'}
        d.update(fields, at=time.time())
        (f / 'state.json').write_text(json.dumps(d), encoding='utf8')
        d['id'] = aid
        self.publish('learn.anim', **{k: v for k, v in d.items() if k in ('id', 'state', 'error', 'scene')})
        return d

    def video(self, aid: str) -> bytes:
        return (self.folder(aid) / 'out.mp4').read_bytes()

    def request(self, code: str, quality: str = 'medium', done=None) -> dict:
        """Render ``code`` (once): ``{id, state}``, where state is queued, rendering, ready or failed. ``done(state)``
        is called when it is ready or failed (at once when it already is)."""
        aid = digest(code)
        st = self.state(aid)
        if st.get('state') in ('ready', 'failed'):
            if done:
                done(st)
            return st
        if done:
            self.waiting.setdefault(aid, []).append(done)
        if st.get('state') in ('queued', 'rendering') and time.time() - float(st.get('at', 0)) < TIMEOUT * 3:
            return st
        try:
            scene = check(code)
        except AnimError as exc:
            return self._finish(aid, 'failed', error=str(exc), code=code)
        f = self.folder(aid)
        f.mkdir(parents=True, exist_ok=True)
        (f / 'scene.py').write_text(code.strip() + '\n', encoding='utf8')
        st = self._set(aid, state='queued', scene=scene, error='')
        self.jobs.put((aid, scene, QUALITY.get(quality, '-qm')))
        self._start()
        return st

    def _finish(self, aid: str, state: str, error: str = '', code: str = '') -> dict:
        if code:
            f = self.folder(aid)
            f.mkdir(parents=True, exist_ok=True)
            (f / 'scene.py').write_text(code.strip() + '\n', encoding='utf8')
        st = self._set(aid, state=state, error=error)
        for fn in self.waiting.pop(aid, []):
            try:
                fn(st)
            except Exception:
                pass
        return st

    def _start(self):
        with self.lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._work, name='mona-manim', daemon=True)
                self._thread.start()

    def _work(self):
        while True:
            try:
                aid, scene, quality = self.jobs.get(timeout=30)
            except queue.Empty:
                return
            try:
                self._render(aid, scene, quality)
            except Exception as exc:                       # never leaves a scene "rendering" for ever
                self._finish(aid, 'failed', error=f'{type(exc).__name__}: {exc}')

    def _render(self, aid: str, scene: str, quality: str):
        py = self.python()
        if not py and os.environ.get('MONA_NO_MANIM_INSTALL') != '1' and sys.platform.startswith('linux'):
            # 0.33.1: installed when first needed (not at start): the animation waits for it
            self._set(aid, state='rendering')
            self.install(auto=True)
            end = time.time() + 20 * 60
            while self.install_state.get('running') and time.time() < end:
                time.sleep(1)
            py = self.python(fresh=True)
        if not py:
            self._finish(aid, 'failed', error='Manim is not installed on the computer where Mona runs '
                         '(Settings › Purrsuit › Install Manim).')
            return
        f = self.folder(aid)
        self._set(aid, state='rendering')
        media = f / 'media'
        shutil.rmtree(media, ignore_errors=True)
        env = {k: v for k, v in os.environ.items() if k in ('PATH', 'LANG', 'LC_ALL', 'TEXMFHOME', 'TEXMFVAR', 'FONTCONFIG_PATH')}
        env.update(HOME=str(f), PYTHONNOUSERSITE='1', MPLBACKEND='Agg')
        cmd = [py, '-m', 'manim', 'render', quality, '--disable_caching', '--progress_bar', 'none',
               '--media_dir', str(media), '-o', 'out', 'scene.py', scene]
        try:
            r = subprocess.run(cmd, cwd=f, env=env, capture_output=True, text=True, timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            self._finish(aid, 'failed', error=f'the scene took longer than {TIMEOUT // 60} minutes: make it shorter or simpler')
            return
        videos = sorted(media.glob('videos/**/out.mp4'))
        if r.returncode == 0 and videos:
            shutil.move(str(videos[0]), str(f / 'out.mp4'))
            shutil.rmtree(media, ignore_errors=True)
            self._finish(aid, 'ready')
        else:
            shutil.rmtree(media, ignore_errors=True)
            self._finish(aid, 'failed', error=explain(r.stderr + '\n' + r.stdout))

    # ---------------------------------------------------------------- installing Manim, by itself
    # 0.28: Manim's two compiled parts are published with every release, built with their libraries inside, so Mona
    # installs it in her own folder (<data>/learn/manim) with nothing to compile and nothing for you to run. Where no
    # ready-made part fits (another processor, a Python without one), it is compiled, which needs the Pango headers.
    def marker(self) -> Path:
        return self.root / 'manim-install.json'

    def auto_install(self, delay: float = 20.0):
        """Install Manim once per Mona version when it is missing (started when the engine starts)."""
        if os.environ.get('MONA_NO_MANIM_INSTALL') == '1' or not sys.platform.startswith('linux'):
            return
        from .. import __version__

        def later():
            time.sleep(delay)
            if self.python(fresh=True):
                return
            try:
                done = json.loads(self.marker().read_text(encoding='utf8'))
            except (OSError, ValueError):
                done = {}
            if done.get('version') == __version__:
                return                                     # tried for this version already (Settings can retry)
            self.install(auto=True)
        threading.Thread(target=later, name='mona-manim-auto', daemon=True).start()

    def install(self, auto: bool = False) -> dict:
        with self.lock:
            if self.install_state['running']:
                return dict(self.install_state)
            self.install_state = {'running': True, 'log': 'Making Mona’s own Python environment…', 'error': ''}
        threading.Thread(target=self._install, args=(auto,), name='mona-manim-install', daemon=True).start()
        return dict(self.install_state)

    def ready_made(self, folder: Path, base: str = '') -> list[Path]:
        """The release's ready-made parts for this Python and processor, checked against its SHA256SUMS.txt."""
        import platform
        from .. import __version__, updates
        base = base or os.environ.get('MONA_RELEASE_FILES') or f'https://github.com/{updates.REPO}/releases/download/v{__version__}/'
        tag = f'cp{sys.version_info.major}{sys.version_info.minor}'
        machine = platform.machine()
        sums = updates._get(base + 'SHA256SUMS.txt').decode('utf8')
        names = [ln.split()[-1] for ln in sums.splitlines() if len(ln.split()) == 2]
        want = [n for n in names if n.endswith('.whl') and re.match(r'^(pycairo|manimpango)-', n) and f'-{tag}-' in n and machine in n]
        folder.mkdir(parents=True, exist_ok=True)
        got = []
        for name in want:
            path = folder / name
            path.write_bytes(updates._get(base + name, timeout=300))
            if updates.sha256(path) != updates.expected_hash(sums, name):
                path.unlink()
                raise RuntimeError(f'{name} does not match the release checksum')
            got.append(path)
        return got

    def _install(self, auto: bool = False):
        from .. import __version__
        venv = self.own_venv()

        def step(text):
            self.install_state['log'] = text
            self.publish('learn.install', running=True, log=text)
        try:
            if not (venv / 'bin' / 'python').exists():
                subprocess.run([sys.executable, '-m', 'venv', str(venv)], check=True, capture_output=True, timeout=300)
            step('Getting Manim’s ready-made parts…')
            wheels = self.root / 'manim-wheels'
            shutil.rmtree(wheels, ignore_errors=True)
            try:
                parts = self.ready_made(wheels)
            except Exception:
                parts = []
            missing = [] if len(parts) >= 2 else self.system_libs()
            if missing:
                raise RuntimeError('No ready-made Manim fits this computer, and compiling it needs: ' + ' '.join(missing) +
                                   '. On Ubuntu or Debian: sudo apt install ' + ' '.join(missing) + ' python3-dev')
            step('Installing Manim (a few minutes)…')
            py = str(venv / 'bin' / 'python')
            subprocess.run([py, '-m', 'pip', 'install', '-q', '--upgrade', 'pip'], capture_output=True, timeout=600)
            cmd = [py, '-m', 'pip', 'install', '--upgrade']
            if len(parts) >= 2:
                cmd += ['--only-binary', 'pycairo,manimpango', '--find-links', str(wheels)]
            r = subprocess.run(cmd + ['manim'], capture_output=True, text=True, timeout=1800)
            if r.returncode:
                raise RuntimeError(explain(r.stderr or r.stdout, 900))
            if not self.python(fresh=True):
                raise RuntimeError('Manim was installed but does not start.')
            self.install_state = {'running': False, 'log': 'Manim is installed.', 'error': ''}
        except Exception as exc:
            self.install_state = {'running': False, 'log': '', 'error': str(exc)}
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            self.marker().write_text(json.dumps({'version': __version__, 'ok': not self.install_state['error'],
                                                 'error': self.install_state['error'], 'auto': auto, 'at': time.time()}), encoding='utf8')
        except OSError:
            pass
        self.publish('learn.install', **self.install_state)


def explain(output: str, limit: int = 1500) -> str:
    """The useful end of Manim's output: the exception and the lines of the scene around it."""
    text = re.sub(r'\x1b\[[0-9;]*m', '', output or '')
    text = re.sub(r'[╭╮╰╯│─┃━]+', ' ', text)
    lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
    keep = [ln for ln in lines if 'scene.py' in ln or re.search(r'(Error|Exception|error:|not found|No such)', ln)]
    out = '\n'.join((keep or lines)[-14:])
    return out[-limit:] or 'Manim stopped without saying why.'
