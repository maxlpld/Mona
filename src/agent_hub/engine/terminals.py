"""0.26: real terminals (a shell on a pseudo-terminal of this computer) shown beside a chat, which Mona can read. What is
typed goes to the shell as it is; the output streams to the page as ``term.output`` events."""
from __future__ import annotations

import codecs
import os
import re
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

KEEP = 240_000
_START = 'import fcntl,termios,os,sys;fcntl.ioctl(0,termios.TIOCSCTTY,0);os.execvp(sys.argv[1],sys.argv[1:])'
# 0.27.3: the prompt shows a chat's folder as "mona/<chat>" instead of the long path of Mona's data folder; the
# user's own ~/.bashrc is read first, so everything else in the prompt stays theirs.
_RC = r'''[ -f "$HOME/.bashrc" ] && . "$HOME/.bashrc"
__mona_w() { local p="$PWD"
  case "$p" in "$MONA_SPACES"|"$MONA_SPACES"/*) p="mona${p#"$MONA_SPACES"}";; "$HOME"|"$HOME"/*) p="~${p#"$HOME"}";; esac
  printf '%s' "$p"; }
[ -n "$MONA_SPACES" ] && PS1="${PS1//\\w/\$(__mona_w)}"
'''
_CODES = re.compile(r'\x1b(?:\][^\x07\x1b]*(?:\x07|\x1b\\)|[PX^_][^\x1b]*\x1b\\|\[[0-?]*[ -/]*[@-~]|[ -/]*[0-~])')


def readable(raw: str, lines: int = 200) -> str:
    """The text a person sees: colour codes gone, a line rewritten with a carriage return shown once."""
    out = []
    for line in _CODES.sub('', raw).replace('\r\n', '\n').split('\n'):
        cells: list[str] = []
        at = 0
        for ch in line:
            if ch == '\r':
                at = 0
            elif ch == '\b':
                at = max(0, at - 1)
            elif ch >= ' ' or ch == '\t':
                if at < len(cells):
                    cells[at] = ch
                else:
                    cells.append(ch)
                at += 1
        out.append(''.join(cells).rstrip())
    while out and not out[-1]:
        out.pop()
    return '\n'.join(out[-lines:])


class Terminal:
    def __init__(self, owner: 'Terminals', cwd: str, cols=100, rows=28):
        import pty                                         # Linux and macOS only
        self.owner, self.id, self.cwd = owner, 't' + uuid.uuid4().hex[:10], cwd
        self.buffer, self.total = '', 0
        self.started, self.used = time.time(), time.time()
        self.code = None
        self._pending = ''
        self._lock = threading.Lock()
        self._timer = None
        master, slave = pty.openpty()
        self.fd = master
        self.resize(cols, rows)
        from ..code.pyenv import env_for
        env = env_for(cwd, {'TERM': 'xterm-256color', 'COLORTERM': 'truecolor'})
        env.pop('PYTHONUNBUFFERED', None)
        shell = os.environ.get('SHELL') or '/bin/bash'
        if not Path(shell).is_file() or 'nologin' in shell or shell.endswith('/false'):
            shell = '/bin/bash' if Path('/bin/bash').is_file() else '/bin/sh'
        self.shell = Path(shell).name
        args = [shell, '-i']
        if self.shell == 'bash' and owner.spaces and owner.rcdir:
            try:
                rc = Path(owner.rcdir) / 'terminal.bashrc'
                rc.parent.mkdir(parents=True, exist_ok=True)
                if not rc.is_file() or rc.read_text(encoding='utf8') != _RC:
                    rc.write_text(_RC, encoding='utf8')
                args = [shell, '--rcfile', str(rc), '-i']
                env['MONA_SPACES'] = str(owner.spaces)
            except OSError:
                pass
        self.proc = subprocess.Popen([sys.executable, '-I', '-c', _START, *args], stdin=slave, stdout=slave, stderr=slave, cwd=cwd, env=env,
                                     start_new_session=True, close_fds=True)
        os.close(slave)
        threading.Thread(target=self._read, daemon=True, name='terminal').start()

    def _read(self):
        dec = codecs.getincrementaldecoder('utf-8')('replace')
        while True:
            try:
                data = os.read(self.fd, 65536)
            except OSError:
                break
            if not data:
                break
            self._add(dec.decode(data))
        self.code = self.proc.wait()
        self._flush()
        try:
            os.close(self.fd)
        except OSError:
            pass
        self.fd = -1
        self.owner.publish('term.closed', term=self.id, code=self.code)

    def _add(self, text: str):
        with self._lock:
            self.buffer = (self.buffer + text)[-KEEP:]
            self.total += len(text)
            self._pending += text
            self.used = time.time()
            if self._timer is None:
                self._timer = threading.Timer(0.025, self._flush)
                self._timer.daemon = True
                self._timer.start()

    def _flush(self):
        with self._lock:
            text, self._pending, self._timer, end = self._pending, '', None, self.total
        if text:
            self.owner.publish('term.output', term=self.id, data=text, end=end)

    def write(self, text: str):
        if self.fd < 0:
            raise RuntimeError('this terminal has ended')
        data = text.encode('utf8')
        while data:
            data = data[os.write(self.fd, data[:4096]):]

    def resize(self, cols, rows):
        import fcntl
        import struct
        import termios
        cols, rows = max(20, min(500, int(cols))), max(4, min(200, int(rows)))
        if self.fd >= 0:
            fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack('HHHH', rows, cols, 0, 0))

    def close(self):
        if self.proc.poll() is None:
            for sig in (signal.SIGHUP, signal.SIGKILL):
                try:
                    os.killpg(self.proc.pid, sig)
                except OSError:
                    break
                try:
                    self.proc.wait(1.5)
                    break
                except subprocess.TimeoutExpired:
                    pass

    def running(self) -> str:
        """The program in the foreground ('' at the prompt)."""
        try:
            group = os.tcgetpgrp(self.fd)
            if group == self.proc.pid:
                return ''
            return Path(f'/proc/{group}/comm').read_text().strip()
        except (OSError, ValueError):
            return ''

    def public(self, full=False) -> dict:
        import socket
        out = {'id': self.id, 'cwd': self.cwd, 'shell': self.shell, 'alive': self.fd >= 0, 'code': self.code, 'running': self.running() if self.fd >= 0 else '',
               'home': socket.gethostname().split('.')[0]}            # 0.27.2: the computer the shell starts on
        if full:
            with self._lock:
                out.update(buffer=self.buffer, end=self.total)
        return out


class Terminals:
    MAX = 12

    def __init__(self, publish, spaces=None, rcdir=None):
        self.publish = publish
        self.spaces, self.rcdir = spaces, rcdir             # 0.27.3: chats' folders, shown short in the prompt
        self.items: dict[str, Terminal] = {}

    def open(self, cwd: str, cols=100, rows=28) -> Terminal:
        if os.name == 'nt':
            raise RuntimeError('terminals work where Mona runs on Linux')
        folder = Path(cwd).expanduser()
        if not folder.is_dir():
            folder = Path.home()
        for t in [t for t in self.items.values() if t.fd < 0]:
            self.items.pop(t.id, None)
        if len(self.items) >= self.MAX:
            raise RuntimeError(f'{self.MAX} terminals are open: close one first')
        t = Terminal(self, str(folder), cols, rows)
        self.items[t.id] = t
        return t

    def get(self, tid: str) -> Terminal:
        t = self.items.get(str(tid))
        if t is None:
            raise KeyError('this terminal is closed')
        return t

    def close(self, tid: str):
        t = self.items.pop(str(tid), None)
        if t:
            t.close()

    def stop(self):
        for t in list(self.items):
            self.close(t)
