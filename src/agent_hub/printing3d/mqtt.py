"""A small MQTT 3.1.1 client over TLS: subscribe, publish (QoS 0), keep-alive, reconnect. Standard library only."""
from __future__ import annotations

import collections
import os
import select
import socket
import ssl
import struct
import threading
import time


class MqttError(OSError):
    pass


REFUSED = {1: 'the printer speaks another protocol version', 2: 'the printer refused Mona’s name',
           3: 'the server is not available', 4: 'wrong user name or access code', 5: 'not allowed (wrong access code, or signed out)'}


def _len(n: int) -> bytes:
    out = bytearray()
    while True:
        n, b = divmod(n, 128)
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _str(s) -> bytes:
    data = s.encode('utf8') if isinstance(s, str) else bytes(s)
    return struct.pack('!H', len(data)) + data


class Client:
    """``Client(host, user, password, topics, on_message).start()``. ``on_state(connected, reason)`` after each change.
    ``check(der)`` may refuse the certificate of the other side (a printer's is self-signed)."""

    def __init__(self, host, port, user, password, topics, on_message, on_state=None, context=None, server_name='',
                 check=None, keepalive=30):
        self.host, self.port, self.user, self.password = host, int(port), user, password
        self.topics, self.on_message, self.on_state = list(topics), on_message, on_state or (lambda *a: None)
        self.context, self.server_name, self.check, self.keepalive = context, server_name, check, keepalive
        self.sock = None
        self.connected = False
        self.reason = ''
        self.fatal = False                      # wrong code: retried slowly, never hammering the printer
        self._stop = threading.Event()
        self._thread = None
        self._heard = 0.0
        # One thread reads and writes: a TLS connection used by two threads at once breaks. Others put their messages
        # in the queue and wake it up.
        self._queue = collections.deque()
        self._wake_r, self._wake_w = socket.socketpair()
        self._wake_r.setblocking(False)
        self._buf = bytearray()

    # ---- life
    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True, name=f'mqtt-{self.host}')
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()
        self._wake()

    def _wake(self):
        try:
            self._wake_w.send(b'x')
        except OSError:
            pass

    def _close(self):
        sock, self.sock = self.sock, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def _run(self):
        wait = 2
        while not self._stop.is_set():
            try:
                self._connect()
                wait = 2
                self._loop()
                reason = 'the printer hung up'
            except (OSError, ValueError, struct.error) as exc:
                reason = explain(exc)
            self._close()
            if self._stop.is_set():
                break
            was, self.connected, self.reason = self.connected, False, reason
            if was or reason:
                self.on_state(False, reason)
            self._stop.wait(120 if self.fatal else wait)
            wait = min(60, wait * 2)
        self.connected = False
        self._wake_r.close()
        self._wake_w.close()

    def _connect(self):
        self.fatal = False
        self._buf.clear()
        self._queue.clear()
        raw = socket.create_connection((self.host, self.port), timeout=10)
        try:
            sock = self.context.wrap_socket(raw, server_hostname=self.server_name or self.host) if self.context else raw
        except Exception:
            raw.close()
            raise
        self.sock = sock
        if self.check is not None and self.context is not None:
            self.check(sock.getpeercert(True))
        name = 'mona-' + os.urandom(6).hex()
        body = _str('MQTT') + bytes([4, 0xC2]) + struct.pack('!H', self.keepalive) + _str(name) + _str(self.user) + _str(self.password)
        sock.sendall(b'\x10' + _len(len(body)) + body)
        kind, data = self._packet()
        if kind >> 4 != 2 or len(data) < 2:
            raise MqttError('this is not a printer (no MQTT answer)')
        if data[1]:
            self.fatal = data[1] in (4, 5)
            raise MqttError(REFUSED.get(data[1], f'refused ({data[1]})'))
        body = struct.pack('!H', 1) + b''.join(_str(t) + b'\x00' for t in self.topics)
        sock.sendall(b'\x82' + _len(len(body)) + body)
        self._heard = time.monotonic()
        self.connected, self.reason = True, ''
        self.on_state(True, '')

    def _exact(self, n: int) -> bytes:
        data = bytearray()
        while len(data) < n:
            chunk = self.sock.recv(min(65536, n - len(data)))
            if not chunk:
                raise MqttError('the printer hung up')
            data += chunk
        return bytes(data)

    def _packet(self):
        head = self._exact(1)[0]
        n, shift = 0, 0
        while True:
            b = self._exact(1)[0]
            n |= (b & 127) << shift
            shift += 7
            if not b & 128:
                break
            if shift > 21:
                raise MqttError('bad packet')
        if n > 16_000_000:
            raise MqttError('packet too large')
        return head, self._exact(n) if n else b''

    def _packets(self):
        """The complete packets received so far."""
        buf = self._buf
        while len(buf) >= 2:
            n = shift = 0
            i = 1
            while True:
                if i >= len(buf):
                    return
                b = buf[i]
                i += 1
                n |= (b & 127) << shift
                shift += 7
                if not b & 128:
                    break
                if shift > 21:
                    raise MqttError('bad packet')
            if n > 16_000_000:
                raise MqttError('packet too large')
            if len(buf) < i + n:
                return
            head, data = buf[0], bytes(buf[i:i + n])
            del buf[:i + n]
            yield head, data

    def _loop(self):
        sock = self.sock
        sock.settimeout(0)
        ping = time.monotonic()
        while not self._stop.is_set():
            now = time.monotonic()
            if now - ping >= self.keepalive / 2:
                ping = now
                self._queue.append(b'\xc0\x00')
            if now - self._heard > self.keepalive * 2.5:
                raise MqttError('no answer any more')
            while self._queue:
                sock.settimeout(15)
                sock.sendall(self._queue.popleft())
                sock.settimeout(0)
            if not (hasattr(sock, 'pending') and sock.pending()):
                ready, _, _ = select.select([sock, self._wake_r], [], [], 1.0)
                if self._wake_r in ready:
                    try:
                        self._wake_r.recv(4096)
                    except OSError:
                        pass
                if sock not in ready:
                    continue
            try:
                chunk = sock.recv(65536)
            except (ssl.SSLWantReadError, ssl.SSLWantWriteError, BlockingIOError):
                continue
            if not chunk:
                raise MqttError('the printer hung up')
            self._buf += chunk
            for kind, data in self._packets():
                self._heard = time.monotonic()
                if kind >> 4 == 3:
                    n = struct.unpack('!H', data[:2])[0]
                    topic, rest = data[2:2 + n].decode('utf8', 'replace'), data[2 + n:]
                    qos = (kind >> 1) & 3
                    if qos:
                        if qos == 1:
                            self._queue.append(b'\x40\x02' + rest[:2])
                        rest = rest[2:]
                    try:
                        self.on_message(topic, rest)
                    except Exception:                      # one odd message never ends the connection
                        pass

    def publish(self, topic: str, payload: bytes | str):
        payload = payload.encode('utf8') if isinstance(payload, str) else payload
        if not self.connected:
            raise MqttError(self.reason or 'not connected')
        body = _str(topic) + payload
        self._queue.append(b'\x30' + _len(len(body)) + body)
        self._wake()


def explain(exc: BaseException) -> str:
    text = str(exc)
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return 'no answer: is it switched on and on the same network?'
    if isinstance(exc, ConnectionRefusedError):
        return 'nothing answers at this address'
    if isinstance(exc, socket.gaierror):
        return 'this address is not known'
    if isinstance(exc, ssl.SSLError):
        return 'no secure link: ' + (getattr(exc, 'reason', '') or text)
    if 'No route' in text or 'unreachable' in text:
        return 'not reachable from the computer where Mona runs'
    return text or exc.__class__.__name__
