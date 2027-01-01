"""Standalone Agent Hub (no host application): ``agent-hub`` / ``python -m agent_hub``."""
from __future__ import annotations

import argparse
import sys


def main(argv=None) -> int:
    argv = list(argv if argv is not None else sys.argv[1:])
    from .extras import activate
    activate()                                           # 0.14: parts Mona added itself (Purrview PDF …)
    if argv and argv[0] in ('serve', 'pair', 'service', 'code', 'latex', 'slicer'):
        from .engine.cli import main as engine_main      # headless: no Qt needed
        return engine_main(argv)
    if argv and argv[0] == 'link':                        # 0.18: SPM Studio and other linked applications
        from .link import main as link_main
        return link_main(argv[1:])
    if argv and argv[0] == 'install-desktop':
        return install_desktop(argv[1:])
    parser = argparse.ArgumentParser(prog='agent-hub', description='Mona (Agent Hub) — AI assistant')
    parser.add_argument('--data', help='data folder (default: the per-user Agent Hub folder)')
    parser.add_argument('--version', action='store_true')
    parser.add_argument('--native', action='store_true', help='the native Qt interface')
    parser.add_argument('--web', action='store_true', help="the engine's web interface in a window")
    parser.add_argument('--connect', help='address of an Agent Hub server to use instead of a local engine')
    args, qt_args = parser.parse_known_args(argv)
    from . import __version__
    if args.version:
        print('agent-hub', __version__)
        return 0
    import os
    if args.data:
        os.environ['AGENT_HUB_DATA'] = args.data
    from PySide6.QtWidgets import QApplication, QMessageBox
    # 0.26.2: 3D views in the window: the web view shares the graphics of the app, and draws in software where there are none
    from PySide6.QtCore import QCoreApplication, Qt
    if QCoreApplication.instance() is None:
        QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    flags = os.environ.get('QTWEBENGINE_CHROMIUM_FLAGS', '')
    if 'gpu' not in flags:                       # (without this, many PCs are "blocklisted" and show no 3D at all)
        os.environ['QTWEBENGINE_CHROMIUM_FLAGS'] = (flags + ' --ignore-gpu-blocklist --enable-unsafe-swiftshader').strip()
    app = QApplication.instance() or QApplication([sys.argv[0], *qt_args])
    app.setApplicationName('Mona')
    app.setApplicationDisplayName('Mona')
    try:
        refresh_desktop_entry()                  # 0.11: the taskbar shows Mona, not the old name
    except Exception:
        pass
    app.setOrganizationName('SPM Studio')
    app.setDesktopFileName('agent-hub')
    from .host import current
    from . import settings as hubsettings
    conf = remember_server(current().data_dir(), getattr(args, 'connect', None))
    use_web, connect = choose_interface(conf, args)
    if use_web:
        from .shell import run_app
        return run_app(app, connect=connect)
    from .instance import acquire_shared
    mode, guard = acquire_shared(current().data_dir())
    if mode == 'connect':                        # one engine already serves this data folder: use it
        from .shell import run_app, webengine_available
        if webengine_available():
            return run_app(app)
        QMessageBox.information(None, 'Agent Hub', 'Agent Hub is already running on this computer (the background '
                                'service or another app). Its window needs Qt WebEngine (PySide6-Addons).')
        return 1
    if mode == 'incompatible':
        QMessageBox.information(None, 'Agent Hub', guard)
        return 1
    if mode == 'busy':
        QMessageBox.information(None, 'Agent Hub', 'Agent Hub is open in another program on this computer '
                                'and agents are working there, so it keeps the chats until they finish (brought to '
                                'the front). Try again when they are done.')
        return 1
    from .core import HubCore
    from .ui import theme
    from .ui.onboarding import maybe_run
    from .ui.window import HubWindow
    core = HubCore()
    theme.set_standalone(core.conf.get('standalone_theme', 'auto'))
    window = HubWindow(core)
    guard.activateRequested.connect(lambda: (window.showNormal(), window.raise_(), window.activateWindow()))

    def hand_over(reply):
        """Another app on this computer (e.g. SPM Studio) opens Agent Hub: give it the folder when nothing runs."""
        if core.active_runs():
            reply(False)
            return
        window.hide()
        core.shutdown()
        guard.release()
        reply(True)
        app.quit()
    guard.handoffRequested.connect(hand_over)
    window.show()
    from PySide6.QtCore import QTimer
    QTimer.singleShot(300, lambda: maybe_run(core, window.hub))
    if core.conf.get('update_check_at_start', False) and not os.environ.get('AGENT_HUB_NO_AUTO_REFRESH'):
        check_updates_later(window.hub)
    notifier = start_reminders(core, window)
    code = app.exec()
    if notifier is not None:
        notifier.stop()
    guard.release()
    return code


def remember_server(root, address) -> dict:
    """0.10: opened once with a server address (the installer does this): remember it, so the desktop icon opens
    the same server next time instead of an empty engine on this computer. Returns the settings."""
    from . import settings as hubsettings
    conf = hubsettings.load(root)
    address = str(address or '').strip().rstrip('/')
    if address and (conf.get('mode') != 'remote' or conf.get('remote_url') != address):
        conf = hubsettings.save(root, dict(conf, mode='remote', remote_url=address))
    return conf


def choose_interface(conf: dict, args) -> tuple[bool, str | None]:
    """(open the web interface?, server address to connect to). The web interface is the default. With "My server"
    chosen (mode remote and an address), the app always opens that server: the native interface only ever works on
    this computer. ``--native`` still opens the native interface, and ``--connect`` a server given by hand."""
    if getattr(args, 'connect', None):
        return True, args.connect
    if getattr(args, 'native', False):
        return False, None
    remote = str(conf.get('remote_url') or '').strip()
    if conf.get('mode') == 'remote' and remote:
        return True, remote
    if getattr(args, 'web', False) or conf.get('interface', 'web') == 'web':
        return True, None
    return False, None


def start_reminders(core, window):
    """Calendar reminders and meeting popups of the standalone app (a host runs its own)."""
    try:
        from .organizer import shared
        from .ui.organizer.notifier import Notifier
        notifier = Notifier(shared(), lambda: core.conf, notify=None, parent=window)
        notifier.start()
        return notifier
    except Exception:
        return None


def check_updates_later(hub):
    """Settings › Updates › Check at start: one look at the GitHub releases, in the background; a newer version is
    announced in the banner (nothing is downloaded without a click)."""
    import threading
    from PySide6.QtCore import QObject, Signal

    class Relay(QObject):
        found = Signal(str)
    relay = Relay(hub)
    relay.found.connect(lambda version: hub.show_banner(f'Mona {version} is available: Settings › Updates '
                                                        'shows what is new and installs it.'))
    hub._update_relay = relay

    def work():
        from . import updates
        try:
            release = updates.check()
        except Exception:
            return
        if release.get('newer'):
            try:
                relay.found.emit(release['version'])
            except RuntimeError:
                pass
    threading.Thread(target=work, name='update-check', daemon=True).start()


ICON_SIZES = (32, 48, 64, 128, 256, 512)


def desktop_dir():
    """The user's desktop folder (XDG ``DESKTOP`` directory, else ~/Desktop), or None when there is none."""
    import shutil
    import subprocess
    from pathlib import Path
    if shutil.which('xdg-user-dir'):
        try:
            found = subprocess.run(['xdg-user-dir', 'DESKTOP'], capture_output=True, text=True, timeout=5).stdout.strip()
            if found and Path(found) != Path.home() and Path(found).is_dir():
                return Path(found)
        except (OSError, subprocess.SubprocessError):
            pass
    fallback = Path.home() / 'Desktop'
    return fallback if fallback.is_dir() else None


def install_desktop(argv=None) -> int:
    """Applications-menu entry, app icons (SVG and PNG sizes) and a desktop shortcut for this user (Linux
    freedesktop; macOS / Windows use the pipx shim). ``--no-desktop-shortcut`` skips the shortcut. The entry starts
    ``agent-hub``, which opens your server when "My server" is chosen and the web interface otherwise."""
    import shutil
    import subprocess
    from pathlib import Path
    argv = list(argv or [])
    here = Path(__file__).resolve().parent / 'resources'
    share = Path.home() / '.local' / 'share'
    apps = share / 'applications'
    hicolor = share / 'icons' / 'hicolor'
    apps.mkdir(parents=True, exist_ok=True)
    exe = shutil.which('agent-hub') or f'{sys.executable} -m agent_hub'
    text = (here / 'agent-hub.desktop').read_text(encoding='utf8').replace('Exec=agent-hub', f'Exec={exe}')
    entry = apps / 'agent-hub.desktop'
    entry.write_text(text, encoding='utf8')
    scalable = hicolor / 'scalable' / 'apps'
    scalable.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(here / 'agent-hub.svg', scalable / 'agent-hub.svg')
    for size in ICON_SIZES:
        png = here / f'agent-hub-{size}.png'
        if png.is_file():
            folder = hicolor / f'{size}x{size}' / 'apps'
            folder.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(png, folder / 'agent-hub.png')
    print('Installed:', entry)
    if '--no-desktop-shortcut' not in argv:
        desk = desktop_dir()
        if desk is not None:
            shortcut = desk / 'agent-hub.desktop'
            shortcut.write_text(text, encoding='utf8')
            shortcut.chmod(0o755)
            if shutil.which('gio'):                       # GNOME: allow launching without asking first
                subprocess.run(['gio', 'set', str(shortcut), 'metadata::trusted', 'true'], capture_output=True,
                               timeout=5, check=False)
            print('Desktop shortcut:', shortcut)
    for tool, args in (('gtk-update-icon-cache', ['-f', '-t', str(hicolor)]),
                       ('update-desktop-database', [str(apps)])):
        if shutil.which(tool):
            subprocess.run([tool, *args], capture_output=True, timeout=30, check=False)
    return 0


def refresh_desktop_entry() -> bool:
    """0.11: an applications-menu entry or desktop shortcut from before Mona (it still says Agent Hub, and the
    taskbar shows that name) is rewritten with the current name and icons. Linux only; quiet; True when done."""
    if not sys.platform.startswith('linux'):
        return False
    from pathlib import Path
    entry = Path.home() / '.local' / 'share' / 'applications' / 'agent-hub.desktop'
    here = Path(__file__).resolve().parent / 'resources' / 'agent-hub.desktop'
    try:
        old = entry.read_text(encoding='utf8')
        want = here.read_text(encoding='utf8')
    except OSError:
        return False
    name = next((l for l in want.splitlines() if l.startswith('Name=')), '')
    if name and name in old.splitlines():
        return False
    desk = desktop_dir()
    keep_shortcut = desk is not None and (desk / 'agent-hub.desktop').is_file()
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        install_desktop([] if keep_shortcut else ['--no-desktop-shortcut'])
    return True


if __name__ == '__main__':
    sys.exit(main())
