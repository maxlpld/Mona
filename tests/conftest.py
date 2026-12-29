import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
# tests never read or write the system keyring (a CI keychain may block, and your secrets stay out of reach)
os.environ['PYTHON_KEYRING_BACKEND'] = 'keyring.backends.fail.Keyring'
# tests never send the automatic usage refresh request with a real Claude Code (tests call it explicitly)
os.environ['AGENT_HUB_NO_AUTO_REFRESH'] = '1'
# 0.28: tests never install Manim by themselves (a test calls the install explicitly)
os.environ['MONA_NO_MANIM_INSTALL'] = '1'
# 0.31.6: tests never send text to the public spelling and grammar server (a test sets its own server)
os.environ['MONA_NO_PUBLIC_GRAMMAR'] = '1'


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Every test gets its own data folder, config and keyring-less credential store."""
    monkeypatch.setenv('AGENT_HUB_DATA', str(tmp_path / 'data'))
    for name in ('XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_CACHE_HOME'):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))
    from agent_hub import host
    host.set_host(host.Host())
    from agent_hub.agents.security import CredentialStore
    CredentialStore._volatile = {}
    from agent_hub import setup_info
    setup_info.reset_cache()                      # sign-in states never leak from one test to the next
    yield
    host.set_host(host.Host())
    setup_info.reset_cache()


def pytest_runtest_logstart(nodeid, location):
    if os.environ.get('CI'):
        sys.stderr.write(f'\n>>> {nodeid}\n')
        sys.stderr.flush()


@pytest.fixture(scope='session', autouse=True)
def _stop_threads_at_exit():
    """Background samplers / workers of windows closed without shutdown are stopped before Python exits
    (otherwise Qt aborts with "QThread: Destroyed while thread is still running")."""
    yield
    import gc
    try:
        from PySide6.QtCore import QThread
    except ImportError:
        return
    for obj in gc.get_objects():
        try:
            if isinstance(obj, QThread) and obj.isRunning():
                for flag, value in (('alive', False), ('cancelled', True)):
                    if hasattr(obj, flag):
                        setattr(obj, flag, value)
                obj.wait(5000)
        except (RuntimeError, ReferenceError):
            continue
