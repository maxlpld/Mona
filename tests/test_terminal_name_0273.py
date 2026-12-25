"""0.27.3: in Docker the terminals show max@mona, and a chat's folder is shown as mona/<chat>."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from agent_hub.engine import terminals as T

ROOT = Path(__file__).resolve().parents[1]


def test_image_user_and_computer_name():
    text = (ROOT / 'packaging' / 'docker-compose.yml').read_text()
    assert 'usermod -l max agenthub && groupmod -n max agenthub' in text
    assert '        USER max\n' in text and 'USER agenthub' not in text
    assert '    hostname: mona' in text
    assert '      - agent-hub-home:/home/agenthub' in text          # the data stays where it was


@pytest.mark.skipif(not shutil.which('bash'), reason='bash')
def test_prompt_shows_short_chat_folder(tmp_path):
    spaces = tmp_path / 'workspaces'
    (spaces / 'general').mkdir(parents=True)
    home = tmp_path / 'home'
    home.mkdir()
    (home / '.bashrc').write_text("PS1='\\u@\\h:\\w\\$ '\n")
    rc = tmp_path / 'rc'
    rc.write_text(T._RC)
    env = dict(os.environ, HOME=str(home), MONA_SPACES=str(spaces))
    out = subprocess.run(['bash', '--rcfile', str(rc), '-i', '-c', 'echo "${PS1@P}"'], cwd=spaces / 'general', env=env,
                         capture_output=True, text=True, timeout=20).stdout.strip().splitlines()[-1]
    assert out.endswith(':mona/general$ ') or out.endswith(':mona/general# ') or ':mona/general' in out
    assert 'workspaces' not in out
    out = subprocess.run(['bash', '--rcfile', str(rc), '-i', '-c', 'echo "${PS1@P}"'], cwd=home, env=env,
                         capture_output=True, text=True, timeout=20).stdout.strip().splitlines()[-1]
    assert ':~' in out


@pytest.mark.skipif(os.name == 'nt' or not shutil.which('bash'), reason='Linux')
def test_terminal_starts_with_mona_prompt(tmp_path, monkeypatch):
    import time
    spaces = tmp_path / 'workspaces'
    (spaces / 'general').mkdir(parents=True)
    monkeypatch.setenv('SHELL', '/bin/bash')
    terms = T.Terminals(lambda *a, **k: None, spaces=spaces, rcdir=tmp_path / 'engine')
    t = terms.open(str(spaces / 'general'))
    try:
        for _ in range(100):
            if 'mona/general' in T.readable(t.buffer):
                break
            time.sleep(0.1)
        assert 'mona/general' in T.readable(t.buffer)
        assert (tmp_path / 'engine' / 'terminal.bashrc').is_file()
    finally:
        terms.stop()
