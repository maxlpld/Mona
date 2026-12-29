"""The Qt shell of the web interface: the engine's pages in a QWebEngineView, with a QWebChannel bridge for what a
browser cannot do — docking / detach / re-dock, native file pickers, the active scan as context (host), theme
colours, desktop notifications. Used by the standalone ``agent-hub`` window and by hosts such as SPM Studio
(``HubWebDock``). The engine is started embedded, or an engine already running for this data folder (another
window, the background service) is used, or a remote server (mode 3).
"""
from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

from PySide6.QtCore import QFile, QIODevice, QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QDockWidget, QFileDialog, QMainWindow, QMessageBox, QVBoxLayout, QWidget

from .host import current as current_host

MAX_ATTACH = 5 * 1024 ** 3      # 0.31.4: 5 GB
MAX_SAVE = 200_000_000


_DEFAULT_SAVE_FOLDER = ['']


def save_folder() -> Path:
    """Where the Save dialog opens. 0.24: the default folder of Settings › General (the page tells it, see
    ``Bridge.setSaveFolder``), else the folder of the last file saved, else Downloads, else the home folder."""
    if _DEFAULT_SAVE_FOLDER[0]:
        chosen = Path(_DEFAULT_SAVE_FOLDER[0]).expanduser()
        try:
            chosen.mkdir(parents=True, exist_ok=True)
            return chosen
        except OSError:
            pass
    try:
        remembered = Path((Path(current_host().data_dir()) / 'save-folder.txt').read_text(encoding='utf8').strip())
        if remembered.is_dir():
            return remembered
    except OSError:
        pass
    from PySide6.QtCore import QStandardPaths
    for place in (QStandardPaths.StandardLocation.DownloadLocation, QStandardPaths.StandardLocation.DocumentsLocation):
        found = QStandardPaths.writableLocation(place)
        if found and Path(found).is_dir():
            return Path(found)
    return Path.home()


def safe_file_name(name: str) -> str:
    """A file name every system accepts (no folder, no reserved character), with its extension kept."""
    base = Path(str(name or '').replace('\\', '/')).name
    base = ''.join('_' if c in '<>:"/\\|?*' or ord(c) < 32 else c for c in base).strip(' .')
    return base[:150] or 'file'


def ask_save_path(parent, name: str) -> str:
    """0.21.1: the native Save dialog for a file a page made: the chosen path, or '' when cancelled. The dialog
    asks before replacing a file; the extension is added when the name was typed without one."""
    name = safe_file_name(name)
    suffix = Path(name).suffix
    kind = f'{suffix[1:].upper()} (*{suffix});;All files (*)' if suffix else 'All files (*)'
    path, _ = QFileDialog.getSaveFileName(parent, 'Save as', str(save_folder() / name), kind)
    if not path:
        return ''
    target = Path(path)
    if suffix and not target.suffix:
        target = target.with_name(target.name + suffix)
    try:
        (Path(current_host().data_dir()) / 'save-folder.txt').write_text(str(target.parent), encoding='utf8')
    except OSError:
        pass
    return str(target)


def _known_quick_types() -> None:
    """0.17: a web view holds Qt Quick items. In a host whose application has a Python event filter (SPM Studio has
    several), PySide6 6.12 crashes the process when such an item gets focus and its Python type is unknown.
    Importing QtQuick makes the type known. Harmless everywhere else."""
    try:
        import PySide6.QtQuick  # noqa: F401
    except Exception:
        pass


def webengine_available() -> bool:
    try:
        from PySide6.QtWebEngineWidgets import QWebEngineView  # noqa: F401
        from PySide6.QtWebChannel import QWebChannel  # noqa: F401
        return True
    except ImportError:
        return False


def installed_version() -> str:
    """The Mona version installed on disk now (after an update: newer than the version this process runs)."""
    try:
        import importlib
        from importlib import metadata
        importlib.invalidate_caches()
        return metadata.version('agent-hub')
    except Exception:
        return ''


class _UiDispatcher(QObject):
    """Created on the GUI thread; ``run.emit(fn)`` from the engine thread runs ``fn`` on the GUI thread."""
    run = Signal(object)

    def __init__(self):
        super().__init__()
        self.run.connect(self._call, Qt.ConnectionType.QueuedConnection)

    def _call(self, fn):
        try:
            fn()
        except Exception:
            import traceback
            traceback.print_exc()


SERVER_TOKEN_PREFIX = 'agent-hub-server:'


def _server_key(url: str) -> str:
    from urllib.parse import urlsplit
    parts = urlsplit(url.strip())
    return SERVER_TOKEN_PREFIX + f'{parts.scheme}://{parts.netloc}'.lower()


def server_token(url: str) -> str:
    """This computer's device token for a server, kept in the keyring (never in plain JSON). Every Agent Hub window
    on this computer — the app and the panel inside SPM Studio — reads the same one, so pairing once is enough."""
    if not url:
        return ''
    try:
        from .agents.security import CredentialStore
        return CredentialStore().get(_server_key(url)) or ''
    except Exception:
        return ''


def remember_server_token(url: str, token: str) -> bool:
    if not url:
        return False
    try:
        from .agents.security import CredentialStore
        store = CredentialStore()
        if token:
            store.put(_server_key(url), token)
        else:
            store.clear(_server_key(url))
        return True
    except Exception:
        return False


class EngineLink:
    """Where the interface comes from: an embedded engine, a running local engine, or a remote server."""

    def __init__(self, remote: str = ''):
        self.handle = None
        self.remote = remote.rstrip('/')
        self.url = ''
        self.token = ''
        self.usb = None

    def open(self) -> 'EngineLink':
        if self.remote:
            self.url = self.remote
            self.token = server_token(self.remote)       # paired once: the app and SPM Studio share it (0.9.2)
            self.mode = 'remote'
            self.make_travel()
            self.lend_usb()
            return self
        from .engine.runner import open_shared, start_embedded
        shared = open_shared()                       # one engine per data folder: connect when one runs
        if shared['mode'] == 'incompatible':
            raise RuntimeError(shared['message'])
        if shared['mode'] == 'connect':
            self.url, self.token = shared['url'], shared['token']
            return self
        from .engine.lock import owner
        from .engine.runner import data_root
        if owner(data_root()):                       # a native window owns the folder: ask it to hand it over
            import time
            from .instance import InstanceGuard
            if InstanceGuard(data_root()).request_handoff():
                end = time.time() + 10
                while owner(data_root()) and time.time() < end:
                    time.sleep(0.1)
        self.handle = start_embedded()
        self.dispatcher = _UiDispatcher()               # host hooks (handle_reply, assistant_state) on the GUI thread
        self.handle.engine.ui = self.dispatcher.run.emit
        self.handle.engine.notifiers.append(self._engine_notify)
        self.url, self.token = self.handle.url, self.handle.token()
        return self

    # ---- 0.31.7: the offline copy (a train, a plane, a hotspot that drops) ----------------------------------
    OFFLINE_PORT = 47817                 # the local Mona of the offline copy keeps one address (its saved settings)

    def offline_root(self) -> Path:
        """0.31.9: this computer's own Mona folder holds the copy of the server's chats, projects, notes, to-do,
        calendar … (unused while the window shows the server), so offline everything is there."""
        from .engine.runner import data_root
        return Path(data_root())

    def make_travel(self):
        from .engine.runner import data_root
        from .travel.agent import Travel
        root = self.offline_root()
        root.mkdir(parents=True, exist_ok=True)
        try:
            from .documents import settings as dsettings
            dsettings.configure(root)                # its LaTeX engine (and the one Mona may install) live there
        except Exception:
            pass
        self.travel = Travel(self.remote, self.token, data_root())

    def prepare_offline(self):
        """The local Mona's settings: its documents folder is the offline copy, the LaTeX projects and decks opened
        from elsewhere on the server are in its recent lists, and it never shows the first-start screens."""
        from . import settings as hubsettings
        from .documents import settings as dsettings
        from .travel.agent import documents_mirror
        from .engine.runner import data_root
        root = self.offline_root()
        mirror = documents_mirror(data_root())
        mirror.mkdir(parents=True, exist_ok=True)
        dsettings.configure(root)
        conf = dsettings.load()
        linked = self.travel.linked_roots() if getattr(self, 'travel', None) else []
        changes = {'documents_root': str(mirror)}
        for kind, key in (('latex', 'recent_latex'), ('slides', 'recent_slides')):
            mine = [r['path'] for r in linked if r['kind'] == kind and Path(r['path']).is_dir()]
            changes[key] = list(dict.fromkeys(mine + [p for p in conf.get(key) or [] if p not in mine]))[:24]
        dsettings.save(changes)
        hconf = hubsettings.load(root)
        if not hconf.get('first_run_done'):             # (its "My server" choice stays: the next start opens it)
            hubsettings.save(root, dict(hconf, first_run_done=True))

    def use_local(self):
        """Show the local Mona of the offline copy (the server cannot be reached)."""
        if getattr(self, 'mode', '') == 'local':
            return self
        self.prepare_offline()
        from .engine.runner import connect_local, start
        if getattr(self, 'travel', None) is not None:
            self.travel.engine_running = True
        found = connect_local(self.offline_root())       # this computer's Mona already runs (a background service)
        if found is not None:
            self.handle, self.url, self.token = None, found['url'], found['token']
            self.mode = 'local'
            return self
        try:
            self.handle = start(self.offline_root(), host='127.0.0.1', port=self.OFFLINE_PORT)
        except OSError:
            self.handle = start(self.offline_root(), host='127.0.0.1', port=0)
        self.dispatcher = _UiDispatcher()
        self.handle.engine.ui = self.dispatcher.run.emit
        self.url, self.token = self.handle.url, self.handle.token()
        self.mode = 'local'
        return self

    def use_remote(self):
        """Back to the server (the local Mona of the offline copy stops: its work is synced)."""
        if getattr(self, 'mode', '') != 'local':
            return self
        handle, self.handle = self.handle, None
        self.url = self.remote
        self.token = server_token(self.remote)
        if getattr(self, 'travel', None):
            self.travel.token = self.token or self.travel.token
        self.mode = 'remote'
        travel = getattr(self, 'travel', None)

        def stop():
            if handle is not None:
                handle.stop()
            if travel is not None:                        # its data can now take the server's version
                travel.engine_running = False
                travel.wake()
        import threading
        threading.Thread(target=stop, daemon=True).start()
        return self

    def lend_usb(self):
        """0.31: a telescope mount plugged into this computer can be used from Mona on the server."""
        if self.usb is not None and (self.usb.token != self.token or self.usb.ended):       # 0.31.1: paired again
            self.usb.stop()
            self.usb = None
        if self.usb is None and self.token and sys.platform.startswith(('linux', 'darwin')):
            import threading
            from .telescope.bridge import Bridge as UsbBridge
            self.usb = UsbBridge(self.url, self.token)
            threading.Thread(target=self.usb.run, daemon=True, name='telescope-usb').start()

    def _engine_notify(self, kind, title, text, data):
        """Engine thread: a meeting reminder becomes the desktop popup (unless a native notifier shows them)."""
        if kind != 'meeting' or not (data or {}).get('reminder'):
            return
        self.dispatcher.run.emit(lambda r=data['reminder']: show_meeting_popup(r))

    @property
    def engine(self):
        return self.handle.engine if self.handle else None

    def active_runs(self) -> int:
        if self.handle is None:
            return 0
        return self.handle.engine.call(lambda: len([r for r in self.handle.engine.runs.values()
                                                    if r.busy or r.state == 'queued']))

    def close(self):
        if getattr(self, 'travel', None) is not None:
            self.travel.stop()
        if self.usb is not None:
            self.usb.stop()
            self.usb = None
        if self.handle is not None:
            self.handle.stop()
            self.handle = None


def show_meeting_popup(reminder: dict):
    from .organizer.reminders import from_json, meeting_settings
    from .ui.organizer import notifier
    if notifier.ACTIVE:
        return                                       # the native notifier of this process shows them
    from .ui.organizer.meeting import show_popup
    try:
        conf = __import__('agent_hub.settings', fromlist=['load']).load(current_host().data_dir())
    except Exception:
        conf = {}
    r = from_json(reminder)

    def snooze(rem, minutes):
        QTimer.singleShot(int(minutes) * 60_000, lambda: show_popup(rem, meeting_settings(conf)['sound'],
                                                                      on_snooze=snooze))
    show_popup(r, meeting_settings(conf)['sound'], on_snooze=snooze)


class Bridge(QObject):
    """The ``host`` object of the page (qwebchannel)."""
    themeChanged = Signal(str)
    askAssistant = Signal(str, bool)
    updateProgress = Signal(str)          # 0.11: JSON {state, percent, message, version, error} of this app's update
    sliced = Signal(str, str, str)        # 0.26: slice id, the finished file (base64), what went wrong
    windowStateChanged = Signal(str)      # 0.24: normal · maximized · fullscreen · minimized (frameless window)

    # ---- 0.24: the window's own buttons, drawn by the page (the Linux app has no system title bar)
    @Slot(result=bool)
    def windowFrameless(self) -> bool:
        win = self.view.window()
        return bool(win is not None and win.property('monaFrameless'))

    @Slot(str)
    def windowAction(self, action: str):
        win = self.view.window()
        if win is None or not win.property('monaFrameless'):
            return
        if action == 'move':
            handle = win.windowHandle()
            if handle is not None and not win.isMaximized():
                handle.startSystemMove()
        elif action == 'maximize':
            win.showNormal() if (win.isMaximized() or win.isFullScreen()) else win.showMaximized()
        elif action == 'minimize':
            win.showMinimized()
        elif action == 'fullscreen':
            win.showNormal() if win.isFullScreen() else win.showFullScreen()
        elif action == 'close':
            win.close()

    @Slot(str)
    def setFrameColor(self, color: str):
        """The thin border that resizes the window takes the page's background colour."""
        win = self.view.window()
        if win is not None and hasattr(win, 'frame_color'):
            win.frame_color(color)

    @Slot(str)
    def setSaveFolder(self, folder: str):
        """0.24: the default folder (Settings › General): every Save dialog of this window opens there first."""
        _DEFAULT_SAVE_FOLDER[0] = str(folder or '').strip()

    travelChanged = Signal(str)          # 0.31.7: the offline copy's state (JSON) for the indicator

    @Slot(result=str)
    def travelState(self) -> str:
        return json.dumps(self.view.travel_info())

    @Slot()
    def touch(self):
        import time as _time
        self.view.last_activity = _time.time()

    @Slot(str, str, result=bool)
    def travelAction(self, action: str, arg: str) -> bool:
        travel = getattr(self.view.link, 'travel', None)
        if travel is None:
            return False
        if action == 'sync':
            travel.wake()
        elif action == 'server':
            if travel.snapshot().get('online'):
                travel.wake()
                self.view.back_wanted = True
                import time as _time
                self.view.last_activity = 0
                self.view._maybe_back()
        elif action == 'local':
            self.view.switch_engine(local=True)
        elif action == 'areas':
            try:
                travel.set_areas(list(json.loads(arg or '[]')))
            except ValueError:
                return False
        elif action == 'folder':
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(travel.home)))
        else:
            return False
        return True

    def __init__(self, view: 'HubWebView'):
        super().__init__(view)
        self.view = view
        self._updating = False
        self._saved: list[str] = []
        self._chosen: dict[str, str] = {}

    # ---- 0.21.1: a file a page made (an export) is saved where the user says, with this computer's Save dialog
    @Slot(str, str, result=str)
    def saveFile(self, data: str, name: str) -> str:
        """Asks where to save ``data`` (base64) and writes it. Answers JSON: ``{"path"}``, ``{"cancelled": true}``
        or ``{"error"}``."""
        import base64
        if len(data) > MAX_SAVE * 4 // 3:
            return json.dumps({'error': 'This file is too large to save from the app window'})
        try:
            raw = base64.b64decode(data, validate=True)
        except ValueError:
            return json.dumps({'error': 'The file could not be read'})
        path = ask_save_path(self.view, name)
        if not path:
            return json.dumps({'cancelled': True})
        try:
            target = Path(path)
            temp = target.with_name(target.name + '.part')        # never a half-written file under the real name
            temp.write_bytes(raw)
            temp.replace(target)
        except OSError as exc:
            return json.dumps({'error': f'Could not save the file: {exc.strerror or exc}'})
        self._saved.append(path)
        del self._saved[:-20]
        return json.dumps({'path': path})

    # ---- 0.21.2: where first, the file after — the Save dialog opens at once, before the file is made
    @Slot(str, result=str)
    def chooseSave(self, name: str) -> str:
        """Asks where to save a file named ``name``. Answers JSON ``{"ticket", "path", "name"}`` or
        ``{"cancelled": true}``; the ticket is then given to ``saveChosen`` with the file."""
        import secrets
        path = ask_save_path(self.view, name)
        if not path:
            return json.dumps({'cancelled': True})
        ticket = secrets.token_urlsafe(12)
        self._chosen[ticket] = path
        for old in list(self._chosen)[:-8]:
            del self._chosen[old]
        return json.dumps({'ticket': ticket, 'path': path, 'name': Path(path).name})

    @Slot(str, str, result=str)
    def saveChosen(self, ticket: str, data: str) -> str:
        """Writes ``data`` (base64) at the place ``chooseSave`` answered for this ticket (only there: a page
        cannot write anywhere the user did not choose). Answers JSON ``{"path"}`` or ``{"error"}``."""
        import base64
        path = self._chosen.pop(ticket, '')
        if not path:
            return json.dumps({'error': 'Choose where to save the file again'})
        if len(data) > MAX_SAVE * 4 // 3:
            return json.dumps({'error': 'This file is too large to save from the app window'})
        try:
            raw = base64.b64decode(data, validate=True)
        except ValueError:
            return json.dumps({'error': 'The file could not be read'})
        try:
            target = Path(path)
            temp = target.with_name(target.name + '.part')
            temp.write_bytes(raw)
            temp.replace(target)
        except OSError as exc:
            return json.dumps({'error': f'Could not save the file: {exc.strerror or exc}'})
        self._saved.append(path)
        del self._saved[:-20]
        return json.dumps({'path': path})

    @Slot(str, result=bool)
    def showSaved(self, path: str) -> bool:
        """Opens the folder of a file this window just saved (only those: a page cannot open any folder)."""
        if path not in self._saved:
            return False
        return QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))

    # ---- 0.11: one Update button — this desktop app updates itself too (the server through the API)
    @Slot(result=str)
    def appUpdateInfo(self) -> str:
        """This app's own version and whether it can update itself (the standalone app; a host updates Mona its
        own way)."""
        from . import __version__
        # 0.22: "installed" is the version on disk. When it differs from the version this window runs, an update
        # was installed and the window was not restarted yet (restart_needed): the page finishes the job.
        installed = installed_version() or __version__
        return json.dumps({'version': __version__, 'can': current_host().name == 'standalone', 'installed': installed,
                           'restart_needed': installed != __version__, 'updating': bool(self._updating),
                           'last': dict(getattr(self, '_update_state', None) or {})})

    @Slot(result=bool)
    def updateApp(self) -> bool:
        """Download, verify and install the latest release into this app's environment, in the background; the
        page follows ``updateProgress`` and then asks for ``restartApp``."""
        if self._updating or current_host().name != 'standalone':
            return False
        self._updating = True
        dispatcher = _UiDispatcher()
        self._dispatcher = dispatcher

        def emit(**kw):
            self._update_state = dict(kw)                 # a page that was reloaded meanwhile reads it again
            text = json.dumps(kw)
            dispatcher.run.emit(lambda: self.updateProgress.emit(text))

        def go():
            from . import updates
            from .paths import data_dir
            try:
                emit(state='running', percent=3, message='Checking')
                release = updates.check()
                if release.get('error'):
                    raise RuntimeError(release['error'])
                if not release.get('newer'):
                    emit(state='done', percent=100, message='Already up to date', version=release.get('version', ''),
                         restart=False)
                    return
                if installed_version() == release.get('version'):
                    # 0.22: the release is on disk already (an update this window was never restarted after):
                    # nothing to download, only the restart is missing
                    emit(state='done', percent=100, message='Installed', version=release['version'], restart=True)
                    return
                wheel = updates.download(release, data_dir() / 'updates',
                                         progress=lambda pct: emit(state='running', percent=pct,
                                                                   message='Downloading' if pct < 66 else 'Checking',
                                                                   version=release['version']))
                emit(state='running', percent=72, message='Installing', version=release['version'])
                ok, log = updates.install(wheel)
                if not ok:
                    raise RuntimeError(log[-400:] or 'the installation failed')
                emit(state='running', percent=94, message='Menu entry and icons', version=release['version'])
                import subprocess
                import sys
                subprocess.run([sys.executable, '-c', 'from agent_hub.app import refresh_desktop_entry as r; r()'],
                               capture_output=True, timeout=60, check=False)
                emit(state='done', percent=100, message='Installed', version=release['version'], restart=True)
            except Exception as exc:
                emit(state='failed', percent=0, message='Not installed', error=str(exc)[:400])
            finally:
                self._updating = False
        import threading
        threading.Thread(target=go, daemon=True, name='mona-app-update').start()
        return True

    @Slot(result=str)
    def token(self) -> str:
        # only the local engine's pages get this computer's device token
        page = self.view.url().toString()
        return self.view.link.token if self.view.link.token and page.startswith(self.view.link.url) else ''

    @Slot(result=str)
    def usbHere(self) -> str:
        """0.31.1: this computer's USB ports for a telescope mount, and how Mona reaches them (the web view of this app
        has no window to choose a port)."""
        from .telescope.bridge import ports
        link = self.view.link
        if link.remote:
            link.lend_usb()
        usb = link.usb
        return json.dumps({'ports': ports(), 'remote': bool(link.remote), 'pipe': usb.id if usb else '', 'trouble': usb.trouble if usb else 'this app is not paired with Mona'})

    @Slot(str, result=bool)
    def rememberToken(self, token: str) -> bool:
        """The page paired with the server (or found an older pairing): keep the token for every window here."""
        link = self.view.link
        page = self.view.url().toString()
        if not link.remote or not page.startswith(link.url):
            return False
        link.token = token or ''
        link.lend_usb()
        return remember_server_token(link.remote, link.token)

    @Slot(result=str)
    def theme(self) -> str:
        return json.dumps(self.view.theme_tokens())

    @Slot(result=str)
    def pickFiles(self) -> str:
        """Files of any type: their paths (the page asks the engine to read them, or reads them with readFile
        when the engine runs on another computer)."""
        files, _ = QFileDialog.getOpenFileNames(self.view, 'Attach files')
        out = []
        for name in files[:20]:
            p = Path(name)
            try:
                out.append({'name': p.name, 'path': str(p), 'size': p.stat().st_size})
            except OSError:
                continue
        return json.dumps(out)

    @Slot(str, result=str)
    def readFile(self, path: str) -> str:
        """A file the user picked, base64-encoded (for an engine on a server)."""
        import base64
        from .files import is_sensitive
        p = Path(path)
        try:
            if is_sensitive(p) or not p.is_file() or p.stat().st_size > MAX_ATTACH:
                return ''
            return base64.b64encode(p.read_bytes()).decode('ascii')
        except OSError:
            return ''

    @Slot(result=str)
    def scanContext(self) -> str:
        try:
            return current_host().scientific_context() or ''
        except Exception:
            return ''

    @Slot(str, str, result=bool)
    def notify(self, title: str, text: str) -> bool:
        try:
            if current_host().notify(title, text):
                return True
        except Exception:
            pass
        window = self.view.window()
        if window is not None and not window.isActiveWindow():
            QTimer.singleShot(0, window, lambda: None)
        return False

    @Slot(str)
    def assistantState(self, state: str):
        try:
            current_host().assistant_state(state)
        except Exception:
            pass

    @Slot()
    def toggleDock(self):
        self.view.toggleDockRequested.emit()

    @Slot(str, result=bool)
    def connectTo(self, url: str) -> bool:
        self.view.reconnect(url)
        return True

    @Slot()
    def ready(self):
        """The page is laid out and listens: deliver what the host asked before (e.g. an editor's question)."""
        self.view.page_ready = True
        pending, self.view.pending_asks = self.view.pending_asks, []
        for text, send in pending:
            self.askAssistant.emit(text, send)

    # ---- 0.5: the host's own settings page and update action (contract 1.2), shown in the web settings
    @Slot(result=str)
    def hostPages(self) -> str:
        host = current_host()
        if host.name == 'standalone':
            return json.dumps({'label': '', 'pages': []})
        try:
            pages = [{'title': str(e[0]), 'place': e[3] if len(e) > 3 else 'page',
                      'icon': e[4] if len(e) > 4 else '', 'intro': e[5] if len(e) > 5 else ''}
                     for e in host.settings_pages() or []]
        except Exception:
            pages = []
        return json.dumps({'label': host.label, 'pages': pages})

    @Slot(str)
    def openHostPage(self, title: str):
        """Open one of the host's settings pages (a Qt widget) in a dialog; its saver runs on Save."""
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QScrollArea, QVBoxLayout
        try:
            entry = next(e for e in current_host().settings_pages() or [] if e[0] == title)
        except (StopIteration, Exception):
            return
        dialog = QDialog(self.view.window())
        dialog.setWindowTitle(title)
        dialog.resize(760, 620)
        lay = QVBoxLayout(dialog)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        try:
            page = entry[1](dialog)
        except Exception as exc:
            from PySide6.QtWidgets import QLabel
            page = QLabel(f'This page could not be built: {exc}')
        scroll.setWidget(page)
        lay.addWidget(scroll, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Close)
        saver = entry[2] or getattr(page, 'save', None)

        def save():
            if saver is not None:
                try:
                    saver({})
                except Exception:
                    pass
            dialog.accept()
        buttons.accepted.connect(save)
        buttons.rejected.connect(dialog.reject)
        lay.addWidget(buttons)
        dialog.exec()

    @Slot(result=str)
    def hostUpdate(self) -> str:
        host = current_host()
        if host.name == 'standalone':
            return json.dumps({})
        try:
            action = host.update_action() or {}
        except Exception:
            action = {}
        out = {'host': host.label, 'label': host.label, 'action': action.get('label', '')}
        try:
            info = host.agent_hub_versions() or None
        except Exception:
            info = None
        if info:
            from . import versions
            active = str(info.get('active') or '')
            previous = next((i['version'] for i in versions.installed() if i['version'] != active), '')
            out['versions'] = {k: info.get(k) for k in ('bundled', 'host_version', 'active', 'source', 'note')}
            out['versions'].update(needs=list(info.get('needs') or []), previous=previous)
        return json.dumps(out)

    @Slot(str)
    def useAgentHubVersion(self, choice: str):
        """Inside a host: 'bundled' (the version that comes with the host) or a user-installed version; used from
        the host's next start."""
        from . import versions
        if choice == 'bundled' or any(i['version'] == choice for i in versions.installed()):
            versions.set_choice(choice)

    @Slot()
    def openHostUpdate(self):
        try:
            action = current_host().update_action() or {}
            if action.get('open'):
                action['open'](self.view.window())
        except Exception:
            pass

    @Slot(str)
    def openExternal(self, url: str):
        if url.startswith(('https://', 'http://')):
            QDesktopServices.openUrl(QUrl(url))

    @Slot(result=bool)
    def restartApp(self) -> bool:
        """After an update installed on this computer: start the app again once this one has exited."""
        import os
        import subprocess
        import sys
        cmd = [sys.executable, '-m', 'agent_hub.updates', '--wait-pid', str(os.getpid()), '--',
               sys.executable, '-m', 'agent_hub', *sys.argv[1:]]
        try:
            subprocess.Popen(cmd, start_new_session=True) if os.name != 'nt' else subprocess.Popen(cmd)
        except OSError:
            return False
        QTimer.singleShot(300, QApplication.instance().quit)
        return True

    # ---- Purrview (0.9): this desktop opens and prints PDFs, and signs in to the library
    @Slot(str, str, result=bool)
    def openFile(self, data: str, name: str) -> bool:
        """A PDF from the engine (base64), opened with this computer's PDF viewer (from a private temp folder)."""
        import base64
        import tempfile
        safe = ''.join(c for c in str(name) if c.isalnum() or c in '._-')[:60] or 'paper.pdf'
        folder = Path(tempfile.mkdtemp(prefix='agent-hub-paper-'))
        target = folder / safe
        try:
            target.write_bytes(base64.b64decode(data))
        except (ValueError, OSError):
            return False
        return QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    # ---- 0.26: slicing on this computer for the Mona this window is connected to (a server seldom has a slicer)
    def _slicer_root(self):
        from .paths import data_dir
        return data_dir() / 'printing' / 'slicer'

    @Slot(result=str)
    def slicerHere(self) -> str:
        """JSON {name, can_install, installing}: the slicer of this computer (OrcaSlicer, Bambu Studio), '' when none."""
        import sys

        from .printing3d import slicer
        job = getattr(self, '_slicer_install', None)
        busy = bool(job and job.state == 'running')
        found = None if busy else slicer.find(self._slicer_root())
        return json.dumps({'name': found['name'] if found else '', 'can_install': sys.platform.startswith('linux'), 'installing': job.public() if job else None})

    @Slot(result=bool)
    def installSlicerHere(self) -> bool:
        from .printing3d import slicer
        job = getattr(self, '_slicer_install', None)
        if job is None or job.state != 'running':
            self._slicer_install = slicer.Install(self._slicer_root())
        return True

    @Slot(str, str, result=bool)
    def sliceHere(self, sid: str, bundle: str) -> bool:
        """Slice what the server prepared, in the background; ``sliced`` brings the file."""
        import re
        import tempfile
        import threading

        from .printing3d import slicer
        if not re.fullmatch(r's[0-9a-f]{4,20}', sid):
            return False
        dispatcher = _UiDispatcher()
        self._slice_dispatcher = dispatcher

        def go():
            data, error = '', ''
            try:
                b = json.loads(bundle)
                tool = slicer.find(self._slicer_root())
                if tool is None:
                    raise slicer.SliceError('no slicer on this computer')
                with tempfile.TemporaryDirectory(prefix='mona-slice-') as tmp:
                    folder = Path(tmp)
                    for i, (part, blob) in enumerate(zip(b['job']['parts'], b['parts'])):
                        f = folder / f'{i + 1}.stl'
                        f.write_bytes(base64.b64decode(blob))
                        part['file'] = str(f)
                    data = base64.b64encode(Path(slicer.run(tool, b['job'], folder)['file']).read_bytes()).decode()
            except Exception as exc:
                error = str(exc)[:600] or exc.__class__.__name__
            dispatcher.run.emit(lambda: self.sliced.emit(sid, data, error))
        threading.Thread(target=go, daemon=True, name='mona-slice').start()
        return True

    @Slot(result=str)
    def printers(self) -> str:
        from .newspaper.printing import list_printers
        return json.dumps(list_printers().get('printers', []))

    @Slot(str, str, result=bool)
    def printFile(self, data: str, options: str) -> bool:
        """Prints the edition the engine sent (``newspaper.print``) on this computer's printer. The user set this
        up once in Settings › Purrview › Printing; nothing is sent anywhere else."""
        import base64
        import tempfile
        from .newspaper.printing import print_file
        try:
            opts = json.loads(options or '{}')
            with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as f:
                f.write(base64.b64decode(data))
                name = f.name
        except (ValueError, OSError):
            return False
        try:
            return bool(print_file(Path(name), opts).get('ok'))
        finally:
            QTimer.singleShot(120_000, lambda: Path(name).unlink(missing_ok=True))

    @Slot(str, result=str)
    def librarySignIn(self, url: str) -> str:
        """Opens the library's sign-in page in a window (single sign-on and two-factor work there) and returns the
        session cookies of that host when the window is closed; the page sends them to the engine's vault."""
        if not url.startswith('https://'):
            return ''
        from .ui.library_signin import sign_in
        return sign_in(url, self.view.window())


class HubWebView(QWidget):
    """The web interface in a widget. ``link`` decides where it comes from."""
    toggleDockRequested = Signal()
    handedOff = Signal()                 # our engine gave the data folder to a newer Agent Hub: reconnect to it

    def __init__(self, link: EngineLink, parent=None, theme=None):
        super().__init__(parent)
        _known_quick_types()
        from PySide6.QtWebChannel import QWebChannel
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineScript
        from PySide6.QtWebEngineWidgets import QWebEngineView
        self.link = link
        self.handedOff.connect(self._after_handoff)
        self._watch_handoff()
        self._theme = theme
        self.page_ready = False
        self.pending_asks = []
        try:                                                # 0.14: the system turns light or dark: tell the page
            from PySide6.QtGui import QGuiApplication
            QGuiApplication.styleHints().colorSchemeChanged.connect(lambda *_: self.push_theme())
        except Exception:                                   # Qt before 6.5: the page asks the browser engine
            pass
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        root = Path(current_host().data_dir()) / 'web-profile'
        self.profile = QWebEngineProfile('agent-hub', self)
        self.profile.setPersistentStoragePath(str(root / 'storage'))
        self.profile.setCachePath(str(root / 'cache'))
        self.profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies)
        script = QWebEngineScript()
        source = QFile(':/qtwebchannel/qwebchannel.js')
        if source.open(QIODevice.OpenModeFlag.ReadOnly):
            script.setSourceCode(bytes(source.readAll()).decode('utf8'))
            source.close()
        script.setName('qwebchannel')
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        self.profile.scripts().insert(script)
        # 0.21.1: a page that saves a file through a download link (PDF of a presentation, a note, an archive …):
        # without this the request was dropped and nothing was saved
        self._downloads = []
        self.profile.downloadRequested.connect(self._download)
        view_self = self

        class Page(QWebEnginePage):
            def acceptNavigationRequest(self, url, nav_type, is_main_frame):
                target = url.toString()
                if is_main_frame and not target.startswith(view_self.link.url) and target.startswith(('http', 'mailto')):
                    QDesktopServices.openUrl(url)             # links open in the system browser
                    return False
                return True

            def createWindow(self, _type):
                return None

        self.view = QWebEngineView(self)
        self.page = Page(self.profile, self.view)
        if hasattr(self.page, 'permissionRequested'):            # Qt 6.8+: microphone for voice input
            self.page.permissionRequested.connect(self._permission)
        self.view.setPage(self.page)
        try:                                                      # 0.13: PDFs open in the preview, not as downloads
            from PySide6.QtWebEngineCore import QWebEngineSettings
            attrs = QWebEngineSettings.WebAttribute
            self.page.settings().setAttribute(attrs.PluginsEnabled, True)
            self.page.settings().setAttribute(attrs.PdfViewerEnabled, True)
        except Exception:
            pass
        self.channel = QWebChannel(self.page)
        self.bridge = Bridge(self)
        self.channel.registerObject('host', self.bridge)
        self.page.setWebChannel(self.channel)
        layout.addWidget(self.view)
        self.load()
        self._setup_travel()

    # ---- 0.31.7: the offline copy: switch to the local Mona when the server is gone, back when it returns
    travelState = Signal(str)
    OFFLINE_AFTER = 20.0                 # seconds without the server before the window changes to the offline copy
    IDLE_BEFORE_BACK = 12.0              # seconds without typing before it goes back to the server

    def _setup_travel(self):
        import time as _time
        self.last_activity = _time.time()
        self.back_wanted = False
        travel = getattr(self.link, 'travel', None)
        if travel is None:
            return
        self.travelState.connect(self._travel_changed, Qt.ConnectionType.QueuedConnection)
        travel.on_change = lambda st: self.travelState.emit(json.dumps(st))
        travel.start()
        self._travel_timer = QTimer(self)
        self._travel_timer.timeout.connect(self._travel_tick)
        self._travel_timer.start(2000)

    def travel_info(self) -> dict:
        travel = getattr(self.link, 'travel', None)
        if travel is None:
            return {}
        info = travel.snapshot()
        info['mode'] = getattr(self.link, 'mode', 'remote')
        info['back_wanted'] = self.back_wanted
        return info

    def _travel_changed(self, _text: str):
        info = self.travel_info()
        self.bridge.travelChanged.emit(json.dumps(info))
        if info.get('mode') == 'local' and self.back_wanted and info.get('phase') == 'synced':
            self._maybe_back()

    def _travel_tick(self):
        import time as _time
        travel = getattr(self.link, 'travel', None)
        if travel is None:
            return
        st = travel.snapshot()
        mode = getattr(self.link, 'mode', 'remote')
        if mode == 'remote' and st.get('online') is False and travel.offline_since and \
                _time.time() - travel.offline_since >= self.OFFLINE_AFTER:
            self.switch_engine(local=True)
        elif mode == 'local' and st.get('online') and not self.back_wanted:
            self.back_wanted = True              # first a sync of what was done offline, then back
            travel.wake()
            self._travel_changed('')
        elif mode == 'local' and self.back_wanted and st.get('phase') == 'synced':
            self._maybe_back()

    def _maybe_back(self):
        import time as _time
        if _time.time() - self.last_activity < self.IDLE_BEFORE_BACK:
            return                               # still typing: later (the ring says the server is back)
        travel = self.link.travel
        st = travel.snapshot()
        if st.get('pending'):
            travel.wake()
            return
        if _time.time() - (st.get('last_sync') or 0) > 30:
            travel.wake()                        # a fresh sync first: what was saved meanwhile goes too
            return
        self.switch_engine(local=False)

    def switch_engine(self, local: bool):
        fragment = self.view.url().fragment()
        try:
            if local:
                self.link.use_local()
            else:
                self.link.use_remote()
                self.back_wanted = False
        except Exception as exc:                  # the local Mona could not start: stay on this page
            self.bridge.travelChanged.emit(json.dumps(dict(self.travel_info(), message=f'Offline copy: {exc}')))
            return
        self.page_ready = False
        self.view.setUrl(QUrl(self.link.url + '/' + (('#' + fragment) if fragment else '')))
        self._travel_changed('')

    def _download(self, item):
        """A download a page asked for: the Save dialog, then the page is told where the file went."""
        try:
            path = ask_save_path(self, item.downloadFileName() or item.suggestedFileName() or 'download')
            if not path:
                item.cancel()
                return
            item.setDownloadDirectory(str(Path(path).parent))
            item.setDownloadFileName(Path(path).name)
            self._downloads.append(item)
            item.isFinishedChanged.connect(lambda item=item, path=path: self._downloaded(item, path))
            item.accept()
        except Exception:                                    # a failing save never takes the window down
            try:
                item.cancel()
            except Exception:
                pass

    def _downloaded(self, item, path: str):
        from PySide6.QtWebEngineCore import QWebEngineDownloadRequest
        if not item.isFinished():
            return
        done = item.state() == QWebEngineDownloadRequest.DownloadState.DownloadCompleted
        if item in self._downloads:
            self._downloads.remove(item)
        if done:
            self.bridge._saved.append(path)
            del self.bridge._saved[:-20]
        detail = json.dumps({'path': path, 'ok': bool(done)})
        self.page.runJavaScript(f"window.dispatchEvent(new CustomEvent('mona-saved', {{ detail: {detail} }}));")

    def _permission(self, permission):
        if permission.origin().toString().startswith(self.link.url):
            permission.grant()
        else:
            permission.deny()

    def url(self) -> QUrl:
        return self.view.url()

    def load(self):
        self.page_ready = False
        self.view.setUrl(QUrl(self.link.url + '/'))

    def reconnect(self, remote: str):
        self.link.close()
        self.link = EngineLink(remote).open()
        self._watch_handoff()
        self.load()

    def _watch_handoff(self):
        handle = getattr(self.link, 'handle', None)
        if handle is not None:
            handle.on_handoff.append(self.handedOff.emit)     # from the engine's thread: queued to the GUI

    def _after_handoff(self, tries: int = 0):
        """Find the newer engine that took the data folder and show its pages (same chats, settings, skills)."""
        from .engine.runner import connect_local
        found = connect_local()
        if found is None and tries < 40:
            QTimer.singleShot(250, self, lambda: self._after_handoff(tries + 1))
            return
        self.link.handle = None
        self.link = EngineLink(self.link.remote)
        if found is not None:
            self.link.url, self.link.token = found['url'], found['token']
        else:
            self.link.open()
            self._watch_handoff()
        self.load()

    def theme_tokens(self) -> dict:
        if callable(self._theme):
            try:
                return dict(self._theme())
            except Exception:
                pass
        try:
            tokens = dict(current_host().colors() or {})
        except Exception:
            tokens = {}
        if tokens:
            from PySide6.QtGui import QColor
            tokens['dark'] = QColor(tokens.get('window', '#ffffff')).lightness() < 128
            return tokens
        # 0.14: Mona's own app gives no colours, only whether the system is light or dark, so "Mona (automatic)"
        # shows Mona by day and Mona Night by night even where the browser engine does not report it
        dark = system_is_dark()
        return {'system_dark': dark} if dark is not None else {}

    def push_theme(self):
        self.bridge.themeChanged.emit(json.dumps(self.theme_tokens()))

    def ask(self, text: str, send: bool = True):
        if not self.page_ready:                       # delivered by Bridge.ready() once the page listens
            self.pending_asks.append((text, send))
            return
        self.bridge.askAssistant.emit(text, send)


def system_is_dark():
    """True / False from Qt (6.5+: the system's colour scheme; else the palette), None when unknown."""
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication
        scheme = QGuiApplication.styleHints().colorScheme()
        if scheme == Qt.ColorScheme.Dark:
            return True
        if scheme == Qt.ColorScheme.Light:
            return False
    except Exception:
        pass
    try:
        from PySide6.QtGui import QGuiApplication, QPalette
        return QGuiApplication.palette().color(QPalette.ColorRole.Window).lightness() < 128
    except Exception:
        return None


class HubWebWindow(QMainWindow):
    """The standalone app window. Closing it while agents still run keeps the engine alive (hidden) until they
    finish, so a run is never cut off by closing a window."""

    def __init__(self, link: EngineLink):
        super().__init__()
        self.setWindowTitle('Mona')
        icon = Path(__file__).resolve().parent / 'resources' / 'agent-hub.svg'
        self.setWindowIcon(QIcon(str(icon)))
        self.web = HubWebView(link, self)
        # 0.24: on Linux the window draws its own title bar (the page's top bars move it, its buttons minimise,
        # maximise and close it); a thin border resizes it. MONA_SYSTEM_FRAMES=1 brings the system frame back.
        self.frameless = frameless_wanted()
        if self.frameless:
            self.setProperty('monaFrameless', True)
            self.setWindowFlags(self.windowFlags() | Qt.WindowType.FramelessWindowHint)
            holder = QWidget()
            holder.setObjectName('MonaFrame')
            holder.setMouseTracking(True)
            box = QVBoxLayout(holder)
            box.setContentsMargins(FRAME, FRAME, FRAME, FRAME)
            box.addWidget(self.web)
            self.setCentralWidget(holder)
            self._holder = holder
            self._grips = _Grips(self)
            holder.installEventFilter(self._grips)
            self.frame_color('#FFFFFF')
        else:
            self.setCentralWidget(self.web)
        self.resize(1280, 820)
        self._waiting = None

    def frame_color(self, color: str):
        if getattr(self, '_holder', None) is not None:
            import re as _re
            color = color if _re.fullmatch(r'#[0-9A-Fa-f]{3,8}|rgba?\([\d\s.,%]+\)', str(color or '').strip()) else '#FFFFFF'
            self._holder.setStyleSheet(f'#MonaFrame {{ background: {color}; }}')

    def changeEvent(self, event):
        from PySide6.QtCore import QEvent
        if event.type() == QEvent.Type.WindowStateChange and self.frameless:
            state = 'fullscreen' if self.isFullScreen() else 'maximized' if self.isMaximized() else \
                'minimized' if self.isMinimized() else 'normal'
            margin = 0 if state in ('maximized', 'fullscreen') else FRAME
            if getattr(self, '_holder', None) is not None:
                self._holder.layout().setContentsMargins(margin, margin, margin, margin)
            try:
                self.web.bridge.windowStateChanged.emit(state)
            except Exception:
                pass
        super().changeEvent(event)

    def closeEvent(self, event):
        link = self.web.link
        try:
            busy = link.active_runs()
        except Exception:
            busy = 0
        if busy:
            self.hide()
            event.ignore()
            self._waiting = QTimer(self)
            self._waiting.timeout.connect(self._quit_when_idle)
            self._waiting.start(2000)
            return
        link.close()
        event.accept()
        from PySide6.QtWidgets import QApplication
        QTimer.singleShot(0, QApplication.quit)

    def _quit_when_idle(self):
        try:
            if self.web.link.active_runs():
                return
        except Exception:
            pass
        self._waiting.stop()
        self.web.link.close()
        from PySide6.QtWidgets import QApplication
        QApplication.quit()


FRAME = 4                    # px of border that resizes a frameless window


def frameless_wanted() -> bool:
    """0.24: the Linux app draws its own title bar (like SPM Studio); MONA_SYSTEM_FRAMES=1 keeps the system's."""
    import os
    import sys
    if os.environ.get('MONA_SYSTEM_FRAMES', '') in ('1', 'true', 'yes'):
        return False
    return sys.platform.startswith('linux')


class _Grips(QObject):
    """Resizing a frameless window by its thin border."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window

    def _edges(self, pos):
        w = self.window
        if w.isMaximized() or w.isFullScreen():
            return Qt.Edge(0)
        r = w.centralWidget().rect()
        e = Qt.Edge(0)
        grip = FRAME + 2
        if pos.x() <= grip:
            e |= Qt.Edge.LeftEdge
        if pos.x() >= r.width() - grip:
            e |= Qt.Edge.RightEdge
        if pos.y() <= grip:
            e |= Qt.Edge.TopEdge
        if pos.y() >= r.height() - grip:
            e |= Qt.Edge.BottomEdge
        return e

    def eventFilter(self, obj, event):
        from PySide6.QtCore import QEvent
        kind = event.type()
        if kind == QEvent.Type.MouseMove and not event.buttons():
            e = self._edges(event.position().toPoint())
            L, R, T, B = Qt.Edge.LeftEdge, Qt.Edge.RightEdge, Qt.Edge.TopEdge, Qt.Edge.BottomEdge
            if (e & L and e & T) or (e & R and e & B):
                obj.setCursor(Qt.CursorShape.SizeFDiagCursor)
            elif (e & R and e & T) or (e & L and e & B):
                obj.setCursor(Qt.CursorShape.SizeBDiagCursor)
            elif e & (L | R):
                obj.setCursor(Qt.CursorShape.SizeHorCursor)
            elif e & (T | B):
                obj.setCursor(Qt.CursorShape.SizeVerCursor)
            else:
                obj.unsetCursor()
        elif kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            e = self._edges(event.position().toPoint())
            handle = self.window.windowHandle()
            if e != Qt.Edge(0) and handle is not None:
                handle.startSystemResize(e)
                return True
        elif kind == QEvent.Type.Leave:
            obj.unsetCursor()
        return False


class HubWebDock(QDockWidget):
    """For a host main window (SPM Studio): docked by default, detach / re-dock with the same page and state.
    Offers the methods of the native ``HubDock`` that hosts call (open / close / toggle / detach / redock …)."""
    shownChanged = Signal(bool)

    def __init__(self, link: EngineLink, main_window, theme=None, shortcut: str = 'Ctrl+Alt+A'):
        super().__init__('Mona', main_window)
        self.setObjectName('AgentHubWebDock')
        self.web = HubWebView(link, self, theme=theme)
        self.setWidget(self.web)
        self.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable |
                         QDockWidget.DockWidgetFeature.DockWidgetMovable |
                         QDockWidget.DockWidgetFeature.DockWidgetFloatable)
        main_window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self)
        self.setMinimumWidth(340)
        main_window.resizeDocks([self], [460], Qt.Orientation.Horizontal)      # a usable width on first show
        self.web.toggleDockRequested.connect(self.toggle_floating)
        if shortcut:
            self.shortcut = QShortcut(QKeySequence(shortcut), main_window)
            self.shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
            self.shortcut.activated.connect(self.toggle_visible)
        self.resize(460, 700)

        self.visibilityChanged.connect(self.shownChanged.emit)

    # ---- the native HubDock's interface
    def open_panel(self):
        self.setFloating(False)
        self.show()
        self.raise_()
        self.web.view.setFocus()

    def close_panel(self):
        self.hide()

    def toggle(self):
        self.close_panel() if self.is_open() else self.open_panel()

    def is_open(self) -> bool:
        return self.isVisible()

    def detached(self) -> bool:
        return self.isFloating()

    def detach(self, show: bool = True):
        self.setFloating(True)
        if self.width() < 700:
            self.resize(980, 760)
        if show:
            self.show()
            self.raise_()
        return self

    def panel_window(self):
        return self if self.isFloating() else None

    def restore_saved(self):
        pass

    def ask(self, text: str, send: bool = False):
        self.open_panel()
        self.web.ask(text, send)

    def open_settings(self, page: str = ''):
        self.open_panel()
        self.web.page.runJavaScript(f"location.hash = '#/settings/{page}'")

    PAGES = ('chat', 'calendar', 'todo', 'notes', 'mail', 'paper', 'settings')

    def open_page(self, page: str, detach: bool = False):
        """Show one page of the web interface (0.9.2): the calendar, the to-do list, the notes, the mail, the Daily
        Paper … — the same pages as on the phone, from the same engine."""
        name = page if page in self.PAGES else 'chat'
        self.detach() if detach else self.open_panel()
        if self.web.page_ready:
            self.web.page.runJavaScript(f"location.hash = '#/{name}'")
        else:
            self.web.view.setUrl(QUrl(self.web.link.url + '/#/' + name))

    def shutdown(self):
        self.web.link.close()

    def toggle_floating(self):
        self.setFloating(not self.isFloating())
        if self.isFloating():
            self.resize(max(self.width(), 900), max(self.height(), 700))

    def redock(self):
        self.setFloating(False)

    def toggle_visible(self):
        if self.isVisible() and self.web.view.hasFocus():
            self.hide()
        else:
            self.show()
            self.raise_()
            self.web.view.setFocus()


def run_app(app, connect: str | None = None) -> int:
    if not webengine_available():
        QMessageBox.information(None, 'Agent Hub', 'The web interface needs Qt WebEngine (PySide6-Addons). '
                                'Starting the native interface instead.')
        return -1
    from . import settings as hubsettings
    remote = connect or hubsettings.load(current_host().data_dir()).get('remote_url', '') or ''
    try:
        link = EngineLink(remote).open()
        if link.remote and getattr(link, 'travel', None) is not None and not link.travel.probe():
            link.use_local()                     # 0.31.7: no server (a train …): the offline copy opens
    except RuntimeError as exc:
        QMessageBox.warning(None, 'Agent Hub', str(exc))
        return 1
    app.setQuitOnLastWindowClosed(False)
    window = HubWebWindow(link)
    window.show()
    code = app.exec()
    link.close()
    return code
