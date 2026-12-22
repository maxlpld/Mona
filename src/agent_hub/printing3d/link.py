"""Files, camera and discovery of printers on the local network."""
from __future__ import annotations

import ftplib
import hashlib
import re
import shutil
import socket
import ssl
import struct
import subprocess
import threading
import time

USER = 'bblp'


def context() -> ssl.SSLContext:
    """Printers use a certificate of their own; it is compared with the one seen at the first connection (``pin``)."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def fingerprint(der: bytes) -> str:
    return hashlib.sha256(der or b'').hexdigest()


# ---------------------------------------------------------------- files (FTPS, implicit TLS on port 990)
class _Ftps(ftplib.FTP_TLS):
    _wrapped = None

    @property
    def sock(self):
        return self._wrapped

    @sock.setter
    def sock(self, value):
        if value is not None and not isinstance(value, ssl.SSLSocket):
            value = self.context.wrap_socket(value, server_hostname=self.host)
        self._wrapped = value

    def ntransfercmd(self, cmd, rest=None):
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p:
            conn = self.context.wrap_socket(conn, server_hostname=self.host, session=self.sock.session)
        return conn, size


def upload(host: str, code: str, name: str, data: bytes, pin: str = '', progress=None, port: int = 990):
    ctx = context()
    ctx.maximum_version = ssl.TLSVersion.TLSv1_2           # the data connection resumes the first one's session
    ftp = _Ftps(context=ctx, timeout=30)
    ftp.connect(host, port)
    try:
        if pin and fingerprint(ftp.sock.getpeercert(True)) != pin:
            raise PermissionError('the printer at this address is not the one you connected before')
        ftp.login(USER, code)
        ftp.prot_p()
        ftp.voidcmd('TYPE I')
        conn = ftp.transfercmd('STOR ' + name)
        try:
            sent = 0
            for i in range(0, len(data), 65536):
                conn.sendall(data[i:i + 65536])
                sent = min(len(data), i + 65536)
                if progress:
                    progress(sent, len(data))
        finally:
            conn.close()                                   # some printers never answer a TLS goodbye
        ftp.voidresp()
        size = None
        try:
            size = ftp.size(name)
        except ftplib.all_errors:
            pass
        if size is not None and size != len(data):
            raise OSError('the file did not arrive whole: is the printer’s storage full?')
    except ftplib.error_perm as exc:
        text = str(exc)
        if text.startswith('530'):
            raise PermissionError('wrong access code') from exc
        raise OSError('the printer did not take the file (' + text[:120] + '). Is there an SD card or USB stick in it?') from exc
    finally:
        try:
            ftp.close()
        except Exception:
            pass


# ---------------------------------------------------------------- camera
class Camera:
    """The latest picture of a printer's camera. It runs while somebody looks (``frame()``), and stops by itself."""
    IDLE = 20

    def __init__(self, host: str, code: str, kind: str, pin: str = '', port: int = 0):
        self.host, self.code, self.kind, self.pin, self.port = host, code, kind, pin, port
        self.data = b''
        self.at = 0.0
        self.error = ''
        self._asked = 0.0
        self._thread = None
        self._lock = threading.Lock()
        self._new = threading.Condition()

    def frame(self, wait: float = 8.0, after: float = 0.0) -> bytes:
        self._asked = time.monotonic()
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self.error = ''
                self._thread = threading.Thread(target=self._run, daemon=True, name='printer-camera')
                self._thread.start()
        end = time.monotonic() + wait
        with self._new:
            while (not self.data or self.at <= after or time.time() - self.at > 15) and not self.error:
                left = end - time.monotonic()
                if left <= 0:
                    break
                self._new.wait(left)
        if self.data and time.time() - self.at < 60:
            return self.data
        raise OSError(self.error or 'no picture from the camera yet')

    def _put(self, jpeg: bytes):
        with self._new:
            self.data, self.at, self.error = jpeg, time.time(), ''
            self._new.notify_all()

    def _wanted(self) -> bool:
        return time.monotonic() - self._asked < self.IDLE

    def _run(self):
        try:
            (self._pictures if self.kind == 'jpeg' else self._stream)()
        except (OSError, ValueError, struct.error) as exc:
            from .mqtt import explain
            with self._new:
                self.error = explain(exc)
                self._new.notify_all()

    def _pictures(self):
        raw = socket.create_connection((self.host, self.port or 6000), timeout=10)
        with context().wrap_socket(raw, server_hostname=self.host) as s:
            if self.pin and fingerprint(s.getpeercert(True)) != self.pin:
                raise PermissionError('the printer at this address is not the one you connected before')
            s.sendall(struct.pack('<IIII', 0x40, 0x3000, 0, 0) + USER.encode().ljust(32, b'\0') + self.code.encode().ljust(32, b'\0'))

            def exact(n):
                buf = bytearray()
                while len(buf) < n:
                    part = s.recv(min(65536, n - len(buf)))
                    if not part:
                        raise OSError('the camera hung up (wrong access code?)' if not self.data else 'the camera stopped')
                    buf += part
                return bytes(buf)
            while self._wanted():
                size = struct.unpack('<I', exact(16)[:4])[0]
                if not 0 < size < 8_000_000:
                    raise OSError('unexpected answer of the camera')
                pic = exact(size)
                if pic[:2] == b'\xff\xd8':
                    self._put(pic)

    def _stream(self):
        ffmpeg = shutil.which('ffmpeg')
        if not ffmpeg:
            raise OSError('ffmpeg is needed for this printer’s camera: sudo apt install ffmpeg on the computer where Mona runs')
        url = f'rtsps://{USER}:{self.code}@{self.host}:{self.port or 322}/streaming/live/1'
        proc = subprocess.Popen([ffmpeg, '-nostdin', '-loglevel', 'error', '-rtsp_transport', 'tcp', '-i', url, '-an', '-vf', 'fps=2,scale=1280:-2',
                                 '-q:v', '6', '-f', 'image2pipe', '-c:v', 'mjpeg', 'pipe:1'], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        watch = threading.Thread(target=self._watch, args=(proc,), daemon=True)
        watch.start()
        try:
            buf = b''
            while self._wanted():
                part = proc.stdout.read1(65536)
                if not part:
                    break
                buf += part
                while True:
                    a = buf.find(b'\xff\xd8')
                    b = buf.find(b'\xff\xd9', a + 2) if a >= 0 else -1
                    if b < 0:
                        break
                    self._put(buf[a:b + 2])
                    buf = buf[b + 2:]
                if len(buf) > 8_000_000:
                    buf = b''
        finally:
            proc.kill()
            err = proc.stderr.read().decode('utf8', 'replace').replace(self.code, '…')
            proc.wait()
        if self._wanted():
            raise OSError('the camera did not open. Turn on “LAN mode liveview” on the printer’s screen'
                          + (f' ({err.strip().splitlines()[-1][:120]})' if err.strip() else ''))

    def _watch(self, proc):                                 # ends ffmpeg when nobody looks or it hangs at the start
        start = time.time()
        while proc.poll() is None:
            time.sleep(1)
            if not self._wanted() or (self.at < start and time.time() - start > 20):
                proc.kill()
                return


# ---------------------------------------------------------------- finding printers
def discover(seconds: float = 6.0, port: int = 2021) -> list[dict]:
    """Printers announce themselves every few seconds; this listens for a moment."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    found = {}
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, 'SO_REUSEPORT'):
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            except OSError:
                pass
        s.bind(('', port))
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            s.settimeout(max(0.1, end - time.monotonic()))
            try:
                data, addr = s.recvfrom(4096)
            except (socket.timeout, TimeoutError):
                break
            p = announcement(data.decode('utf8', 'replace'), addr[0])
            if p:
                found[p['serial']] = p
    finally:
        s.close()
    return list(found.values())


def announcement(text: str, sender: str = '') -> dict | None:
    head = {k.strip().lower(): v.strip() for k, _, v in (line.partition(':') for line in text.splitlines()) if v}
    if not any(k.endswith('.bambu.com') for k in head) or not head.get('usn'):
        return None
    host = re.sub(r'^\w+://', '', head.get('location', '') or sender).split('/')[0]
    if not re.fullmatch(r'\d{1,3}(\.\d{1,3}){3}', host):
        host = sender
    return {'serial': head['usn'], 'host': host, 'name': head.get('devname.bambu.com', '') or 'Printer',
            'model_code': head.get('devmodel.bambu.com', ''), 'mode': head.get('devconnect.bambu.com', '')}
