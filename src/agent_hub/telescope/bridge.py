#!/usr/bin/env python3
"""Lends this computer's USB ports to Mona, for a telescope mount plugged in here (0.31).

The Mona app on a computer does this by itself. On another Linux computer (a laptop, a Raspberry Pi) this one file is
enough — Python 3.8 or newer, nothing to install:

    python3 mona-bridge.py https://your-mona-address        # asks once for a pairing code (Settings › Devices)

It only carries bytes between the port Mona opened and the mount. If Mona cannot be reached while the mount moves, it
stops the motors by itself.
"""
from __future__ import annotations

import argparse
import base64
import glob
import http.client
import json
import os
import select
import socket
import sys
import threading
import time
import urllib.parse
import uuid


class PortError(RuntimeError):
    def __init__(self, text, fix=False):
        super().__init__(text)
        self.fix = fix                     # the user can do something about it


def ports() -> list:
    """The USB serial ports of this computer."""
    out, seen = [], set()
    for p in sorted(glob.glob('/dev/serial/by-id/*')):
        real = os.path.realpath(p)
        seen.add(real)
        name = os.path.basename(p).replace('usb-', '').split('-if')[0].replace('_', ' ')
        out.append({'port': p, 'name': name, 'allowed': os.access(p, os.R_OK | os.W_OK)})
    for p in sorted(glob.glob('/dev/ttyUSB*') + glob.glob('/dev/ttyACM*')):
        if p not in seen:
            out.append({'port': p, 'name': os.path.basename(p), 'allowed': os.access(p, os.R_OK | os.W_OK)})
    return out


class SerialPort:
    """9600 baud, 8 bits, no parity (Linux and macOS, standard library)."""

    def __init__(self, port: str):
        import termios
        if not port.startswith('/dev/') or '..' in port:
            raise PortError('this is not a serial port', True)
        try:
            self.fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        except PermissionError as exc:
            raise PortError('this computer does not let Mona use the USB port: run  sudo usermod -aG dialout $USER  there, then log out and in again', True) from exc
        except OSError as exc:
            raise PortError('the USB port is not there any more') from exc
        try:
            a = termios.tcgetattr(self.fd)
            a[0] = a[1] = a[3] = 0
            a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
            a[4] = a[5] = termios.B9600
            a[6][termios.VMIN] = a[6][termios.VTIME] = 0
            termios.tcsetattr(self.fd, termios.TCSANOW, a)
            termios.tcflush(self.fd, termios.TCIOFLUSH)
        except termios.error as exc:
            os.close(self.fd)
            raise PortError('the USB port does not answer') from exc

    def xfer(self, data: bytes, n: int, timeout: float = 3.5) -> bytes:
        try:
            while select.select([self.fd], [], [], 0)[0]:        # what came too late for the command before
                if not os.read(self.fd, 256):
                    raise PortError('the USB cable was unplugged')
            os.write(self.fd, data)
            out, end = b'', time.monotonic() + timeout
            while len(out) < n:
                left = end - time.monotonic()
                if left <= 0:
                    break
                if select.select([self.fd], [], [], left)[0]:
                    got = os.read(self.fd, n - len(out))
                    if not got:
                        raise PortError('the USB cable was unplugged')
                    out += got
            return out
        except OSError as exc:
            raise PortError('the USB cable was unplugged') from exc

    def close(self):
        try:
            os.close(self.fd)
        except OSError:
            pass


class Bridge:
    """Asks Mona what to send, again and again; each answer goes back with the next question."""

    def __init__(self, url: str, token: str, name: str = '', kind: str = 'computer', say=None, open_port=SerialPort, list_ports=ports):
        self.url, self.token = url.rstrip('/'), token
        self.id = 'pc-' + uuid.uuid5(uuid.NAMESPACE_DNS, socket.gethostname() + kind).hex[:12]
        self.name, self.kind = name or socket.gethostname(), kind
        self.say = say or (lambda *a: None)
        self.open_port, self.list_ports = open_port, list_ports
        self.port = None
        self.lock = threading.Lock()
        self.stopped = threading.Event()
        self.heard = time.monotonic()
        self.guard = None
        self.trouble, self.ended = '', False

    def run(self):
        try:
            return self._run()
        finally:
            self.ended = True

    def _run(self):
        threading.Thread(target=self._watch, daemon=True).start()
        conn, answers, wait, told = None, [], 1, []
        while not self.stopped.is_set():
            here = self.list_ports()
            if not here and not told and not self.port:           # nothing is plugged in: nothing to say
                self.stopped.wait(3)
                continue
            try:
                if conn is None:
                    u = urllib.parse.urlsplit(self.url)
                    conn = (http.client.HTTPSConnection if u.scheme == 'https' else http.client.HTTPConnection)(u.netloc, timeout=20)
                body = json.dumps({'pipe': self.id, 'name': self.name, 'kind': self.kind, 'ports': here, 'answers': answers})
                conn.request('POST', '/api/v1/astro/telescope/pipe', body, {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + self.token})
                r = conn.getresponse()
                data = r.read()
                if r.status in (401, 403):
                    self.trouble = 'Mona does not know this computer any more: pair the app again'
                    self.say('Mona does not know this computer any more: pair it again')
                    return 'unpaired'
                if r.status != 200:
                    raise OSError(f'Mona answered {r.status}')
                answers, told, self.trouble = [], here, ''
                got = json.loads(data)
                self.heard, self.guard, wait = time.monotonic(), got.get('guard'), 1
                for q in got.get('asks', []):
                    answers.append(self._do(q))
            except (OSError, ValueError, http.client.HTTPException) as exc:
                if conn is not None:
                    conn.close()
                conn = None
                self.trouble = f'this computer cannot reach Mona ({exc})'
                self.say(f'Mona cannot be reached ({exc}); trying again')
                self.stopped.wait(wait)
                wait = min(20, wait * 2)
        self._halt()
        return 'stopped'

    def _do(self, q: dict) -> dict:
        try:
            with self.lock:
                if q['do'] == 'open':
                    if self.port:
                        self.port.close()
                        self.port = None
                    self.port = self.open_port(q['port'])
                    self.say('The mount’s port is open')
                    return {'id': q['id'], 'ok': True}
                if q['do'] == 'close':
                    if self.port:
                        self.port.close()
                        self.port = None
                    return {'id': q['id'], 'ok': True}
                if not self.port:
                    raise PortError('the USB port was closed')
                got = self.port.xfer(base64.b64decode(q['data']), int(q['n']), min(10.0, float(q.get('timeout') or 3.5)))
                return {'id': q['id'], 'ok': True, 'data': base64.b64encode(got).decode()}
        except PortError as exc:
            if not exc.fix and self.port:
                self.port.close()
                self.port = None
            return {'id': q['id'], 'ok': False, 'error': str(exc), 'fix': exc.fix}

    def _halt(self):
        g, self.guard = self.guard, None
        if g and self.port:
            with self.lock:
                for f in g['frames']:
                    try:
                        self.port.xfer(base64.b64decode(f), 1, 1.0)
                    except PortError:
                        pass

    def _watch(self):
        """Mona went silent while the mount moves: stop it."""
        while not self.stopped.wait(0.25):
            g = self.guard
            if g and time.monotonic() - self.heard > float(g['after']):
                self.say('Mona went silent: the mount is stopped')
                self._halt()

    def stop(self):
        self.stopped.set()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='Lend this computer’s USB port to Mona, for a telescope mount.')
    ap.add_argument('address', help='where Mona is, for example https://server.tailnet.ts.net')
    ap.add_argument('--name', default='', help='how Mona calls this computer')
    a = ap.parse_args(argv)
    url = a.address if '://' in a.address else 'https://' + a.address
    keep = os.path.join(os.environ.get('XDG_CONFIG_HOME') or os.path.expanduser('~/.config'), 'mona-bridge.json')
    try:
        with open(keep, encoding='utf8') as f:
            known = json.load(f)
    except (OSError, ValueError):
        known = {}
    while True:
        token = known.get(url)
        if not token:
            code = input('Pairing code (Mona › Settings › Devices): ').strip()
            u = urllib.parse.urlsplit(url)
            c = (http.client.HTTPSConnection if u.scheme == 'https' else http.client.HTTPConnection)(u.netloc, timeout=20)
            c.request('POST', '/api/v1/pair', json.dumps({'code': code, 'name': a.name or socket.gethostname() + ' (telescope)'}), {'Content-Type': 'application/json'})
            r = c.getresponse()
            d = json.loads(r.read() or b'{}')
            if r.status != 200 or not d.get('token'):
                print(d.get('error') or 'this code was refused')
                return 1
            token = known[url] = d['token']
            os.makedirs(os.path.dirname(keep), exist_ok=True)
            fd = os.open(keep, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'w', encoding='utf8') as f:
                json.dump(known, f)
        b = Bridge(url, token, a.name, say=lambda t: print(time.strftime('%H:%M:%S'), t, flush=True))
        print('Ready. In Mona: Astrophoto › Telescope › Connect. Ctrl+C to stop.')
        try:
            if b.run() != 'unpaired':
                return 0
        except KeyboardInterrupt:
            b.stop()
            b._halt()
            return 0
        known.pop(url, None)


if __name__ == '__main__':
    sys.exit(main())
