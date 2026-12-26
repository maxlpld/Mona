"""One "Update" button for every installation (Qt-free): the engine updates itself where it runs.

The button can be pressed on any paired device — the iPhone, a PC connected to a server — and the update happens on
the computer that runs the engine. The release's wheel is downloaded and checked against its SHA256SUMS.txt
(``updates.download``), then installed according to where the engine runs:

* ``container`` (the Docker image): into a runtime environment on the container's volume
  (``~/.local/share/agent-hub-runtime``), because the image itself is read-only for the engine's user. The engine
  then exits; Docker's restart policy starts the container again, and ``use_runtime()`` (called by ``agent-hub
  serve --container``) runs the newer version from the volume. A newer *image* wins over an older runtime.
* ``server`` (``agent-hub serve``: install.sh's system service, or the background service on a PC): into the
  running environment (``pip --no-deps`` when it has no desktop dependency), then the engine restarts — by exiting
  when systemd or launchd supervises it, or through a helper that starts it again otherwise.
* ``desktop`` (the engine inside the app window): into the app's environment (pipx or pip); the app restarts itself
  (the window's ``restartApp``), or says to restart it.

Nothing is installed while agents are working, and only the official release with a matching checksum.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

RESTART_EXIT = 75                     # "restart me": systemd (Restart=on-failure) and Docker start the engine again


def runtime_dir() -> Path:
    return Path.home() / '.local' / 'share' / 'agent-hub-runtime'


def where() -> str:
    if os.environ.get('AGENT_HUB_CONTAINER') == '1':
        return 'container'
    if os.environ.get('AGENT_HUB_HEADLESS') == '1':
        return 'server'
    return 'desktop'


def _run(cmd: list[str], timeout: int = 900) -> tuple[bool, str]:
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    return done.returncode == 0, ((done.stdout or '') + (done.stderr or '')).strip()[-1500:]


QT_PACKAGE = 'Py' + 'Side6'           # looked up, never imported: the engine stays Qt-free


def has_desktop_parts() -> bool:
    try:
        import importlib.util
        return importlib.util.find_spec(QT_PACKAGE) is not None
    except (ImportError, ValueError):
        return False


SERVER_DEPS = ['cryptography>=41', 'segno>=1.5', 'keyring>=24', 'pypdf>=4', 'pillow>=10',
               'python-pptx>=0.6.21']   # 0.15: Notes' PDF tools; 0.18: PowerPoint export of the Presentations page
# 0.14: Purrview's PDF and its source PDFs, kept by every update (they were missing after an in-app update)
NEWSPAPER_DEPS = ['weasyprint>=60', 'pymupdf>=1.23', 'pypdf>=4', 'pillow>=10']
# 0.29: Astrophoto (reading and editing sky pictures), installed by the Update button itself
ASTRO_DEPS = ['numpy>=1.24', 'tifffile>=2023.1']


def runtime_fits(venv: Path) -> bool:
    """Was this environment made with the Python of this image? After a new image with a newer Python it is an empty
    shell: its packages belong to the old one."""
    v = sys.version_info
    return (venv / 'bin' / 'python').exists() and (venv / 'lib' / f'python{v[0]}.{v[1]}' / 'site-packages' / 'pip').is_dir()


def install_container(wheel: Path, version: str) -> tuple[bool, str]:
    rt = runtime_dir()
    venv = rt / 'venv'
    py = venv / 'bin' / 'python'
    if not runtime_fits(venv):
        import shutil
        shutil.rmtree(venv, ignore_errors=True)
        ok, log = _run([sys.executable, '-m', 'venv', str(venv)])
        if not ok:
            return False, 'could not create the update environment: ' + log
    ok, log = _run([str(py), '-m', 'pip', 'install', '-q', '--no-deps', '--force-reinstall', str(wheel)])
    if ok:
        ok, log = _run([str(py), '-m', 'pip', 'install', '-q', *SERVER_DEPS])
    if ok:
        _newspaper_deps(py)
        (rt / 'VERSION').write_text(version + '\n', encoding='utf8')
    return ok, log


def _newspaper_deps(py) -> None:
    """Best effort: a missing wheel for one platform must not stop the update itself."""
    _run([str(py), '-m', 'pip', 'install', '-q', *NEWSPAPER_DEPS])
    _run([str(py), '-m', 'pip', 'install', '-q', *ASTRO_DEPS])           # 0.29: Astrophoto


def install_here(wheel: Path) -> tuple[bool, str]:
    """Into the running environment (server service or desktop app)."""
    from .. import updates
    if not os.access(sys.prefix, os.W_OK):
        return False, ('this installation belongs to another user (for example root): update it once with '
                       '"sudo bash install.sh --update"; later updates then work from the button')
    if where() == 'desktop' or has_desktop_parts():
        return updates.install(wheel)
    ok, log = _run([sys.executable, '-m', 'pip', 'install', '-q', '--no-deps', '--force-reinstall', str(wheel)])
    if ok:
        ok, log = _run([sys.executable, '-m', 'pip', 'install', '-q', *SERVER_DEPS])
    if ok:
        _newspaper_deps(sys.executable)
    return ok, log


def _version_tuple(text: str) -> tuple:
    from ..updates import parse_version
    return parse_version(text)


def use_runtime(argv: list[str]) -> None:
    """In the container: run the newer version installed by the Update button, if there is one (never returns
    then). A newer image than the runtime keeps the image."""
    if os.environ.get('AGENT_HUB_CONTAINER') != '1' or os.environ.get('AGENT_HUB_RUNTIME') == '1':
        return
    from .. import __version__
    rt = runtime_dir()
    py = rt / 'venv' / 'bin' / 'python'
    try:
        installed = (rt / 'VERSION').read_text(encoding='utf8').strip()
    except OSError:
        return
    if not runtime_fits(rt / 'venv') or _version_tuple(installed) <= _version_tuple(__version__):
        return
    env = dict(os.environ, AGENT_HUB_RUNTIME='1', PATH=f'{py.parent}:{os.environ.get("PATH", "")}')
    os.execve(str(py), [str(py), '-m', 'agent_hub', *argv], env)


def supervised() -> bool:
    """Does something start the engine again when it exits? (Docker, systemd, launchd)"""
    return any(os.environ.get(k) for k in ('AGENT_HUB_CONTAINER', 'INVOCATION_ID', 'XPC_SERVICE_NAME'))


def restart_engine(engine, delay: float = 1.5) -> None:
    """After the answer has gone out: stop the engine and exit so it starts again with the new version."""
    def go():
        time.sleep(delay)
        handle = getattr(engine, 'handle', None)
        try:
            if handle is not None:
                handle.stop()
        except Exception:
            pass
        if not supervised():
            cmd = [sys.executable, '-m', 'agent_hub.updates', '--wait-pid', str(os.getpid()), '--',
                   sys.executable, '-m', 'agent_hub', *sys.argv[1:]]
            try:
                subprocess.Popen(cmd, start_new_session=True) if os.name != 'nt' else subprocess.Popen(cmd)
            except OSError:
                pass
        os._exit(RESTART_EXIT)
    threading.Thread(target=go, daemon=True, name='agent-hub-restart').start()


# 0.11: the progress of an update, for the progress bar on every device: state idle · running · restarting · done ·
# failed, a percentage and a sentence. One update at a time.
PROGRESS: dict = {'state': 'idle', 'percent': 0, 'message': '', 'version': '', 'error': ''}
_PLOCK = threading.Lock()


def progress() -> dict:
    with _PLOCK:
        return dict(PROGRESS)


def _set(**kw):
    with _PLOCK:
        PROGRESS.update(kw)


def start(engine, release: dict, folder: Path) -> dict:
    """Start the update in the background (the page follows ``progress()``). Refused while one runs."""
    with _PLOCK:
        if PROGRESS['state'] in ('running', 'restarting'):
            return {'ok': False, 'error': 'An update is already running.', 'version': PROGRESS['version']}
        PROGRESS.update(state='running', percent=2, message='Starting', version=release['version'], error='')

    def go():
        try:
            out = apply(engine, release, folder, report=lambda pct, msg: _set(percent=pct, message=msg))
        except Exception as exc:                         # never leave the bar running
            out = {'ok': False, 'error': str(exc)}
        if not out.get('ok'):
            _set(state='failed', error=out.get('error', ''), message='Not installed')
        elif out.get('restarting'):
            _set(state='restarting', percent=95, message='Restarting')
        else:
            _set(state='done', percent=100, message='Installed')
    threading.Thread(target=go, daemon=True, name='agent-hub-update').start()
    return {'ok': True, 'started': True, 'version': release['version'], 'where': where()}


def apply(engine, release: dict, folder: Path, report=None) -> dict:
    """Download, verify, install and (for a server or the container) restart. The answer for the web page.
    ``report(percent, message)`` follows the steps (0.11)."""
    from .. import updates
    following = report is not None
    report = report or (lambda pct, msg: None)
    busy = [r.chat_id for r in list(engine.runs.values()) if getattr(r, 'busy', False) or getattr(r, 'state', '') == 'queued']
    if busy:
        return {'ok': False, 'error': 'Agents are working: update when they have finished.', 'version': release['version']}
    report(5, 'Downloading')
    try:
        if following:                                  # the progress bar follows the download
            wheel = updates.download(release, folder,
                                     progress=lambda pct: report(pct, 'Downloading' if pct < 66 else 'Checking'))
        else:
            wheel = updates.download(release, folder)
    except Exception as exc:
        return {'ok': False, 'error': str(exc), 'version': release['version']}
    report(70, 'Installing')
    kind = where()
    if kind == 'container':
        ok, log = install_container(wheel, release['version'])
    else:
        ok, log = install_here(wheel)
    if not ok:
        return {'ok': False, 'error': log[-600:], 'version': release['version'], 'where': kind}
    report(92, 'Installed')
    if kind == 'desktop':                  # the app restarts itself (the page asks it to)
        return {'ok': True, 'error': '', 'version': release['version']}
    engine.events.publish('engine.restarting', version=release['version'])
    restart_engine(engine)
    return {'ok': True, 'error': '', 'version': release['version'], 'where': kind, 'restarting': True}
