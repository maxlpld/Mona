"""HTTP + WebSocket API of the engine (``/api/v1``) and the web interface (static files).

Security:
* Listens on 127.0.0.1 by default. Remote access goes through Tailscale Serve (tailnet only), which forwards to
  this local port. Binding every interface (0.0.0.0) needs the explicit setting ``listen_everywhere`` *and* its
  acknowledged warning; Tailscale Funnel is never used.
* Every API call needs a device token (``Authorization: Bearer``; the WebSocket sends it in its first message,
  never in a URL). Only ``/api/v1/hello`` and ``/api/v1/pair`` (rate limited) work without one.
* Strict Host check (DNS rebinding) and Origin check (other web pages): only this engine's own addresses and the
  Tailscale names set in ``serve_hosts``.
* Nothing secret is logged: the access log has the method and the path without the query string.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import functools
import json
import mimetypes
import os
import shutil
import re
import socket
import struct
import threading
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .. import __version__
from . import API_VERSION

WEB = Path(__file__).resolve().parents[1] / 'web'
WS_GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
LOCAL_NAMES = {'127.0.0.1', 'localhost', '::1', '[::1]'}
MAX_BODY = 5 * 1024 ** 3                       # 0.31.4 (asked for): any upload or import up to 5 GB
MAX_JSON = 60_000_000                          # a JSON body is read in memory
SPOOL_AT = 32_000_000                          # 0.31.4: a bigger body goes to a file on disk, not into memory
SESSION_COOKIE = 'agent_hub_device'
SESSION_SECONDS = 400 * 86400                 # browsers cap cookies at about 400 days


def web_root() -> Path:
    """The built interface (``web/dist``) when it was built from the current sources, else ``web/src``: a build
    left over from an older version in a source checkout must never be served instead of the new pages."""
    dist = WEB / 'dist'
    return dist if (dist / 'index.html').is_file() and _dist_is_current(str(dist)) else WEB / 'src'


@functools.lru_cache(maxsize=4)
def _dist_is_current(dist: str) -> bool:
    import hashlib
    try:
        built = json.loads((Path(dist) / 'build.json').read_text(encoding='utf8')).get('version', '')
    except (OSError, ValueError):
        return False
    src = WEB / 'src'
    digest = hashlib.sha256()
    for f in sorted(p.relative_to(src).as_posix() for p in src.rglob('*') if p.is_file() and p.name != 'sw.js'):
        digest.update(f.encode() + (src / f).read_bytes())
    return digest.hexdigest()[:12] == built


def _json_default(value):
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, (set, tuple)):
        return list(value)
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, bytes):
        return base64.b64encode(value).decode('ascii')
    return str(value)


def dumps(data) -> bytes:
    return json.dumps(data, default=_json_default, ensure_ascii=False).encode('utf8')


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class SpooledBody(dict):
    """0.31.4: a request body too big to keep in memory, written to a file (``'_path'``, ``'_size'``). Routes that
    read ``'_raw'`` still get the bytes (read from the file only then); those made for big files use the path."""

    def __getitem__(self, key):
        if key == '_raw' and not dict.__contains__(self, '_raw'):
            dict.__setitem__(self, '_raw', Path(dict.__getitem__(self, '_path')).read_bytes())
        return dict.__getitem__(self, key)

    def get(self, key, default=None):
        return self['_raw'] if key == '_raw' else dict.get(self, key, default)

    def __contains__(self, key):
        return key == '_raw' or dict.__contains__(self, key)


class FileReply:
    """0.31.7: a route's answer that is a file on disk, sent in pieces (a file of several GB never in memory)."""

    def __init__(self, path, ctype: str = 'application/octet-stream', headers: dict | None = None):
        self.path = Path(path)
        self.ctype = ctype
        self.headers = dict(headers or {})


def body_source(q):
    """0.31.4: the body of an upload as a file path when it was spooled to disk, else its bytes (``None``: none)."""
    body = getattr(q, 'body', None)
    if isinstance(body, SpooledBody):
        return Path(dict.__getitem__(body, '_path'))
    if isinstance(body, dict) and body.get('_raw') is not None:
        return body['_raw']
    return None


class Request:
    def __init__(self, handler, method, path, query, body, device, params):
        self.handler, self.method, self.path, self.query = handler, method, path, query
        self.body, self.device, self.params = body, device, params

    def q(self, name, default=''):
        return self.query.get(name, [default])[0]

    def get(self, name, default=None):
        return (self.body or {}).get(name, default) if isinstance(self.body, dict) else default

    @property
    def client(self) -> str:
        return self.handler.client_address[0]


class Server:
    """``Server(engine, port=0).start()``; ``url`` and ``local_token`` for clients on this computer."""

    def __init__(self, engine, host: str = '127.0.0.1', port: int = 0, conf_hosts=None):
        from .api import Api
        from .devices import Devices
        from .push import Push, available
        self.engine = engine
        self.host = host
        self.devices = Devices(Path(engine.root) / 'engine')
        self.push = Push(Path(engine.root) / 'engine') if available() else None
        self.api = Api(self)
        self.extra_hosts = set(conf_hosts or [])
        self.httpd = None
        self.thread = None
        self.port = port
        self.started = time.time()
        if self.push is not None:
            engine.notifiers.append(self._push_notify)

    # ---- lifecycle
    def start(self):
        container = os.environ.get('AGENT_HUB_CONTAINER') == '1'      # published on the host's 127.0.0.1 only
        if self.host in ('0.0.0.0', '::') and not container and not (
                self.engine.conf.get('listen_everywhere') and self.engine.conf.get('listen_everywhere_acknowledged')):
            raise PermissionError('Refusing to listen on every network interface: choose it in Settings › Server '
                                  '(after the warning) or use Tailscale Serve.')
        handler = self._handler()
        incoming = Path(self.engine.root) / 'engine' / 'incoming'      # 0.31.4: uploads cut off by a stop
        if incoming.is_dir():
            for left in incoming.glob('*.part'):
                left.unlink(missing_ok=True)

        class Httpd(ThreadingHTTPServer):
            daemon_threads = True
            allow_reuse_address = True
            address_family = socket.AF_INET6 if ':' in self.host else socket.AF_INET
        self.httpd = Httpd((self.host, self.port), handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True, name='agent-hub-http')
        self.thread.start()
        self._write_info()
        return self

    def stop(self):
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()
        try:
            info = self.info_file()
            if info.is_file() and json.loads(info.read_text()).get('pid') == os.getpid():
                info.unlink()
        except (OSError, ValueError):
            pass

    @property
    def url(self) -> str:
        host = '127.0.0.1' if self.host in ('0.0.0.0', '127.0.0.1') else ('[::1]' if self.host == '::' else self.host)
        return f'http://{host}:{self.port}'

    def local_token(self) -> str:
        return self.devices.local_token()

    def info_file(self) -> Path:
        return Path(self.engine.root) / 'engine' / 'server.json'

    def _write_info(self):
        from ..agents.security import atomic_json
        self.devices.local_token()               # created now: other apps on this computer can connect at once
        atomic_json(self.info_file(), {'url': self.url, 'port': self.port, 'pid': os.getpid(), 'version': __version__,
                                       'started': self.started})

    # ---- host / origin checks
    def allowed_hosts(self) -> set[str]:
        hosts = set(LOCAL_NAMES) | self.extra_hosts
        hosts |= {str(h).strip().lower() for h in self.engine.conf.get('serve_hosts', []) if str(h).strip()}
        if self.host not in ('0.0.0.0', '::', '127.0.0.1', '::1'):
            hosts.add(self.host)
        return hosts

    def host_ok(self, host_header: str) -> bool:
        if not host_header:
            return False
        name = host_header.strip().lower()
        if name.startswith('['):
            name = name.split(']')[0] + ']'
        elif name.count(':') == 1:
            name = name.split(':')[0]
        if name in self.allowed_hosts():
            return True
        everywhere = self.host in ('0.0.0.0', '::') and self.engine.conf.get('listen_everywhere_acknowledged')
        return bool(everywhere and re.fullmatch(r'[0-9.]+|\[[0-9a-f:]+\]', name))

    def origin_ok(self, origin: str, host_header: str) -> bool:
        if not origin:
            return True                                   # not a browser (the token is still required)
        try:
            parts = urllib.parse.urlsplit(origin)
        except ValueError:
            return False
        return parts.scheme in ('http', 'https') and parts.netloc.lower() == (host_header or '').strip().lower() \
            and self.host_ok(parts.netloc)

    # ---- push from engine notifications
    def _push_notify(self, kind, title, text, data):
        if not self.engine.conf.get('push_' + kind, True):
            return
        threading.Thread(target=lambda: self.push.send(kind, title, text, data), daemon=True).start()

    # ---- request handling
    def _handler(self):
        server = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'
            server_version = 'AgentHub'
            sys_version = ''

            def log_message(self, fmt, *args):            # method + path only, never query or headers
                if os.environ.get('AGENT_HUB_ACCESS_LOG'):
                    path = self.path.split('?', 1)[0]
                    print(f'{self.command} {path} {args[1] if len(args) > 1 else ""}', flush=True)

            def _send(self, status, body: bytes, ctype='application/json; charset=utf-8', headers=None):
                headers = dict(headers or {})
                self.send_response(status)
                self.send_header('Content-Type', ctype)
                self.send_header('Content-Length', str(len(body)))
                if 'Cache-Control' not in headers:
                    self.send_header('Cache-Control', 'no-store' if ctype.startswith('application/json') else 'no-cache')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.send_header('Referrer-Policy', 'no-referrer')
                if ctype.startswith('text/html') and 'Content-Security-Policy' not in headers:
                    # 0.33.2: the event stream only to this Mona, not to any address
                    host = self.headers.get('Host') or ''
                    ws = f' ws://{host} wss://{host}' if re.fullmatch(r'[A-Za-z0-9.:\[\]-]{1,255}', host) else ''
                    self.send_header('Content-Security-Policy',
                                     "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:;"
                                     " img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; font-src 'self' data:;"
                                     f" connect-src 'self'{ws}; media-src 'self' blob:; frame-src 'self' blob:;"
                                     " object-src 'self' blob:; frame-ancestors 'none'")
                for k, v in headers.items():
                    self.send_header(k, v)
                self.end_headers()
                if self.command != 'HEAD':
                    self.wfile.write(body)

            def _send_file(self, reply):
                try:
                    f = open(reply.path, 'rb')
                except OSError as exc:
                    return self._error(404, str(exc))
                with f:
                    size = os.fstat(f.fileno()).st_size
                    self.send_response(200)
                    self.send_header('Content-Type', reply.ctype)
                    self.send_header('Content-Length', str(size))
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('X-Content-Type-Options', 'nosniff')
                    for k, v in reply.headers.items():
                        self.send_header(k, v)
                    self.end_headers()
                    if self.command == 'HEAD':
                        return
                    try:
                        shutil.copyfileobj(f, self.wfile, 1 << 20)
                    except (BrokenPipeError, ConnectionResetError):
                        self.close_connection = True

            def _error(self, status, message):
                self._send(status, dumps({'error': message}))

            def _guard(self) -> bool:
                if not server.host_ok(self.headers.get('Host', '')):
                    self._error(421, 'unknown host name (add it in Settings › Server › Tailscale name)')
                    return False
                if not server.origin_ok(self.headers.get('Origin', ''), self.headers.get('Host', '')):
                    self._error(403, 'requests from other web pages are refused')
                    return False
                return True

            def do_GET(self):
                self._dispatch('GET')

            def do_HEAD(self):
                self._dispatch('GET')

            def do_POST(self):
                self._dispatch('POST')

            def do_PUT(self):
                self._dispatch('PUT')

            def do_PATCH(self):
                self._dispatch('PATCH')

            def do_DELETE(self):
                self._dispatch('DELETE')

            def _dispatch(self, method):
                try:
                    parts = urllib.parse.urlsplit(self.path)
                    path = parts.path
                    if path.startswith('/preview/') and method == 'GET':       # 0.26: a live app, closed in its frame
                        if not server.host_ok(self.headers.get('Host', '')):
                            return self._error(421, 'unknown host name')
                        try:
                            data, ctype, extra = server.engine.desk.serve(urllib.parse.unquote(path))
                        except (KeyError, OSError, ValueError):
                            return self._error(404, 'not found')
                        return self._send(200, data, ctype, extra)
                    if not self._guard():
                        return
                    if path == '/api/v1/stream' and self.headers.get('Upgrade', '').lower() == 'websocket':
                        return self._websocket()
                    if path == '/api/v1/session':
                        return self._session(method)
                    if path.startswith('/api/'):
                        return self._api(method, path, urllib.parse.parse_qs(parts.query))
                    if method != 'GET':
                        return self._error(405, 'method not allowed')
                    if path == '/feed/daily-paper.rss':          # the Magic Mirror feed: its own token
                        status, data, ctype = server.api.feed(urllib.parse.parse_qs(parts.query))
                        return self._send(status, data, ctype)
                    return self._static(path)
                except (BrokenPipeError, ConnectionResetError):
                    return
                except Exception:
                    traceback.print_exc()
                    try:
                        self._error(500, 'internal error')
                    except OSError:
                        pass

            def _static(self, path):
                root = web_root()
                rel = urllib.parse.unquote(path).lstrip('/') or 'index.html'
                target = (root / rel).resolve()
                if root.resolve() not in target.parents or not target.is_file():
                    if '.' not in rel.rsplit('/', 1)[-1]:
                        target = root / 'index.html'          # client-side routes
                    else:
                        return self._error(404, 'not found')
                ctype = mimetypes.guess_type(target.name)[0] or 'application/octet-stream'
                if target.suffix in ('.js', '.mjs'):
                    ctype = 'text/javascript'
                elif target.suffix == '.wasm':                    # the PDF reader's image decoders (0.15)
                    ctype = 'application/wasm'
                elif target.suffix == '.webmanifest':
                    ctype = 'application/manifest+json'
                if ctype.startswith('text/') or ctype.endswith(('json', 'javascript', 'svg+xml')):
                    ctype += '; charset=utf-8'
                headers = {'Service-Worker-Allowed': '/'} if target.name == 'sw.js' else None
                self._send(200, target.read_bytes(), ctype, headers)

            # ---- staying signed in (0.10): the device token also lives in a cookie of this site only (HttpOnly,
            # SameSite=Strict, about a year). Browsers and home-screen apps may lose their local storage — the iPhone
            # in particular — and the page then gets its token back from the cookie instead of asking for a pairing
            # code again. The cookie is read only here: every other API call still needs the token in its header.
            def _cookie_token(self) -> str:
                from http.cookies import SimpleCookie
                jar = SimpleCookie()
                try:
                    jar.load(self.headers.get('Cookie', ''))
                except Exception:
                    return ''
                item = jar.get(SESSION_COOKIE)
                return item.value if item is not None else ''

            def _session_cookie(self, token: str) -> str:
                secure = '; Secure' if (self.headers.get('X-Forwarded-Proto', '') == 'https'
                                        or self.headers.get('Origin', '').startswith('https://')) else ''
                age = SESSION_SECONDS if token else 0
                return f'{SESSION_COOKIE}={token}; Max-Age={age}; Path=/api/v1/session; HttpOnly; SameSite=Strict{secure}'

            def _session(self, method):
                length = int(self.headers.get('Content-Length') or 0)
                if 0 < length <= MAX_JSON:
                    self.rfile.read(length)              # nothing to read in it, but the connection must stay clean
                elif length:
                    self.close_connection = True
                if method == 'POST':                     # remember this device's token (it sends it in the header)
                    token = self._token()
                    if server.devices.verify(token) is None:
                        return self._error(401, 'pair this device first (a valid device token is required)')
                    return self._send(200, dumps({'ok': True}), headers={'Set-Cookie': self._session_cookie(token)})
                if method == 'GET':                      # the page lost its token: give it back (and renew)
                    token = self._cookie_token()
                    device = server.devices.verify(token) if token else None
                    if device is None:
                        return self._send(401, dumps({'error': 'not signed in on this device'}),
                                          headers={'Set-Cookie': self._session_cookie('')} if token else None)
                    return self._send(200, dumps({'token': token, 'device': device}),
                                      headers={'Set-Cookie': self._session_cookie(token)})
                if method == 'DELETE':
                    return self._send(200, dumps({'ok': True}), headers={'Set-Cookie': self._session_cookie('')})
                return self._error(405, 'method not allowed')

            def _token(self) -> str:
                auth = self.headers.get('Authorization', '')
                return auth[7:].strip() if auth.lower().startswith('bearer ') else ''

            def _spool(self, length: int) -> Path:
                """0.31.4: read a big body into a file of the engine's own folder (not /tmp: a container's /tmp
                can be small or in memory); removed when the request is answered."""
                folder = Path(server.engine.root) / 'engine' / 'incoming'
                folder.mkdir(parents=True, exist_ok=True)
                target = folder / f'{os.getpid()}-{threading.get_ident()}-{time.time_ns()}.part'
                left = length
                with open(target, 'wb') as out:
                    while left > 0:
                        chunk = self.rfile.read(min(left, 1 << 20))
                        if not chunk:
                            break
                        out.write(chunk)
                        left -= len(chunk)
                if left:
                    target.unlink(missing_ok=True)
                    raise ConnectionError('the upload was cut off')
                return target

            def _api(self, method, path, query):
                length = int(self.headers.get('Content-Length') or 0)
                ctype = self.headers.get('Content-Type', '')
                if length > MAX_BODY or (length > MAX_JSON and 'json' in ctype):
                    return self._error(413, 'too large (5 GB at most)' if length > MAX_BODY else 'too large')
                route, params = server.api.match(method, path)
                if route is None:
                    if length > SPOOL_AT:
                        self.close_connection = True       # the body is not read: this connection cannot be reused
                    else:
                        self.rfile.read(length)
                    return self._error(404, 'unknown API path')
                if not route.public and length > SPOOL_AT and server.devices.verify(self._token()) is None:
                    self.close_connection = True           # never write gigabytes for a device that is not paired
                    return self._error(401, 'pair this device first (a valid device token is required)')
                spooled = None
                body = None
                if length > SPOOL_AT:
                    try:
                        spooled = self._spool(length)
                    except (ConnectionError, OSError) as exc:
                        self.close_connection = True
                        return self._error(400, str(exc))
                    body = SpooledBody({'_path': str(spooled), '_size': length, '_type': ctype})
                else:
                    raw = self.rfile.read(length) if length else b''
                    if raw and 'json' in ctype:
                        try:
                            body = json.loads(raw.decode('utf8'))
                        except ValueError:
                            return self._error(400, 'invalid JSON')
                    elif raw:
                        body = {'_raw': raw, '_type': ctype}
                try:
                    return self._route(method, path, query, body, route, params)
                finally:
                    if spooled is not None:
                        spooled.unlink(missing_ok=True)

            def _route(self, method, path, query, body, route, params):
                device = None
                if not route.public:
                    device = server.devices.verify(self._token())
                    if device is None:
                        return self._error(401, 'pair this device first (a valid device token is required)')
                    if route.local and device.get('kind') != 'local':
                        return self._error(403, 'only the engine computer can do this')
                req = Request(self, method, path, query, body, device, params)
                try:
                    result = route.fn(req)
                except ApiError as exc:
                    return self._error(exc.status, str(exc))
                except PermissionError as exc:
                    return self._error(403, str(exc))
                except (KeyError, FileNotFoundError) as exc:
                    return self._error(404, str(exc).strip("'"))
                except (ValueError, TypeError, FileExistsError) as exc:
                    return self._error(400, str(exc))
                except TimeoutError as exc:
                    return self._error(504, str(exc))
                except RuntimeError as exc:
                    return self._error(409, str(exc))
                if isinstance(result, FileReply):
                    return self._send_file(result)
                if isinstance(result, tuple) and len(result) == 3 and isinstance(result[1], bytes):
                    status, data, rtype = result
                    return self._send(status, data, rtype)
                if isinstance(result, tuple) and len(result) == 4 and isinstance(result[1], bytes):      # 0.31: with headers
                    return self._send(result[0], result[1], result[2], result[3])
                self._send(200, dumps(result if result is not None else {'ok': True}))

            # ---- WebSocket (RFC 6455): first message {"type":"auth","token":…,"since":n,"epoch":e}
            def _websocket(self):
                key = self.headers.get('Sec-WebSocket-Key', '')
                if not key:
                    return self._error(400, 'bad websocket request')
                accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()
                self.send_response(101)
                self.send_header('Upgrade', 'websocket')
                self.send_header('Connection', 'Upgrade')
                self.send_header('Sec-WebSocket-Accept', accept)
                self.end_headers()
                self.close_connection = True
                ws = WebSocket(self.connection, self.rfile)
                first = ws.receive(timeout=15)
                try:
                    hello = json.loads(first or '{}')
                except ValueError:
                    hello = {}
                device = server.devices.verify(str(hello.get('token', '')))
                if hello.get('type') != 'auth' or device is None:
                    ws.send(json.dumps({'type': 'error', 'error': 'unauthorized'}))
                    ws.close(4401)
                    return
                server.api.stream(ws, device, int(hello.get('since') or 0), str(hello.get('epoch') or ''))

        return Handler


class WebSocket:
    def __init__(self, sock, rfile):
        self.sock = sock
        self.rfile = rfile
        self.lock = threading.Lock()
        self.closed = False

    def _read_exact(self, n: int) -> bytes:
        data = b''
        while len(data) < n:
            chunk = self.rfile.read(n - len(data))
            if not chunk:
                raise ConnectionError('closed')
            data += chunk
        return data

    def receive(self, timeout: float | None = None) -> str | None:
        """The next text message (None when the connection closes)."""
        self.sock.settimeout(timeout)
        try:
            message = b''
            while True:
                b1, b2 = self._read_exact(2)
                opcode, masked, length = b1 & 0x0F, b2 & 0x80, b2 & 0x7F
                if length == 126:
                    length = struct.unpack('!H', self._read_exact(2))[0]
                elif length == 127:
                    length = struct.unpack('!Q', self._read_exact(8))[0]
                if length > 8_000_000:
                    raise ConnectionError('frame too large')
                mask = self._read_exact(4) if masked else b''
                payload = self._read_exact(length)
                if mask:
                    payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
                if opcode == 8:
                    self.close()
                    return None
                if opcode == 9:
                    self._frame(10, payload)
                    continue
                if opcode == 10:
                    continue
                message += payload
                if b1 & 0x80:
                    return message.decode('utf8', 'replace')
        except (OSError, ConnectionError, ValueError):
            self.closed = True
            return None
        finally:
            try:
                self.sock.settimeout(None)
            except OSError:
                pass

    def _frame(self, opcode: int, payload: bytes):
        header = bytes([0x80 | opcode])
        n = len(payload)
        if n < 126:
            header += bytes([n])
        elif n < 65536:
            header += bytes([126]) + struct.pack('!H', n)
        else:
            header += bytes([127]) + struct.pack('!Q', n)
        with self.lock:
            self.sock.sendall(header + payload)

    def send(self, text: str) -> bool:
        if self.closed:
            return False
        try:
            self._frame(1, text.encode('utf8'))
            return True
        except OSError:
            self.closed = True
            return False

    def ping(self) -> bool:
        try:
            self._frame(9, b'hub')
            return True
        except OSError:
            self.closed = True
            return False

    def close(self, code: int = 1000):
        if not self.closed:
            self.closed = True
            try:
                self._frame(8, struct.pack('!H', code))
            except OSError:
                pass
