"""The one HTTP client of Purrview. Every call the newspaper makes to another computer goes through it.

* a timeout on every request, retries with exponential backoff on network errors, 429 and 5xx (``Retry-After`` is
  honoured, capped);
* a per-host rate limit (a minimum pause between two requests to the same host);
* a polite ``User-Agent``: ``AgentHub/<version> (mailto:<contact e-mail from the settings>)``, or without the
  ``mailto`` part when no contact e-mail is set. No address is ever written in the code.

Tests replace the transport (``Client(transport=...)``) with recorded fixtures: they never touch the network.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import USER_AGENT_NAME

DEFAULT_INTERVALS = {          # seconds between two requests to the same host (polite defaults)
    'export.arxiv.org': 3.0,
    'api.openalex.org': 0.2,
    'api.crossref.org': 0.5,
    'api.unpaywall.org': 0.2,
    'api.semanticscholar.org': 1.1,
}


class HttpError(RuntimeError):
    def __init__(self, status: int, url: str, body: bytes = b''):
        super().__init__(f'HTTP {status} from {urllib.parse.urlsplit(url).netloc}')
        self.status = status
        self.body = body


class Response:
    def __init__(self, status: int, headers: dict, body: bytes, url: str):
        self.status, self.headers, self.body, self.url = status, {k.lower(): v for k, v in headers.items()}, body, url

    def json(self):
        return json.loads(self.body.decode('utf8') or 'null')

    def text(self) -> str:
        return self.body.decode('utf8', 'replace')


def user_agent(contact: str = '') -> str:
    from .. import __version__
    contact = str(contact or '').strip()
    return f'{USER_AGENT_NAME}/{__version__}' + (f' (mailto:{contact})' if contact and '@' in contact else '')


def urllib_transport(method: str, url: str, headers: dict, data: bytes | None, timeout: float):
    """(status, headers, body); HTTP errors are returned, not raised."""
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers.items()), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers.items()) if exc.headers else {}, exc.read() or b''


class Client:
    def __init__(self, contact: str = '', transport=None, timeout: float = 30.0, retries: int = 3,
                 backoff: float = 1.5, intervals: dict | None = None, sleep=time.sleep, clock=time.monotonic):
        self.contact = contact
        self.transport = transport or urllib_transport
        self.timeout = timeout
        self.retries = retries
        self.backoff = backoff
        self.intervals = dict(DEFAULT_INTERVALS, **(intervals or {}))
        self.sleep = sleep
        self.clock = clock
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()
        self.log: list[tuple[str, str]] = []           # (method, url without query) — for tests and diagnostics

    def _wait_turn(self, host: str):
        gap = self.intervals.get(host, 0.5)
        with self._lock:
            now = self.clock()
            last = self._last.get(host)
            wait = (last + gap - now) if last is not None else 0.0
            self._last[host] = now + max(0.0, wait)
        if wait > 0:
            self.sleep(wait)

    def request(self, method: str, url: str, *, params: dict | None = None, headers: dict | None = None,
                data: bytes | None = None, json_body=None, timeout: float | None = None,
                accept_errors: tuple = ()) -> Response:
        if params:
            url += ('&' if '?' in url else '?') + urllib.parse.urlencode(params, doseq=True)
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ('https', 'http'):
            raise ValueError('only http(s) addresses')
        if parts.scheme == 'http' and parts.hostname not in ('127.0.0.1', 'localhost', '::1'):
            raise ValueError('plain HTTP is used only for local services')
        hdrs = {'User-Agent': user_agent(self.contact), 'Accept': '*/*'}
        if json_body is not None:
            data = json.dumps(json_body).encode('utf8')
            hdrs['Content-Type'] = 'application/json'
        hdrs.update(headers or {})
        attempt = 0
        while True:
            self._wait_turn(parts.netloc)
            self.log.append((method, url.split('?', 1)[0]))
            try:
                from .. import privacy
                privacy.record_url('Purrview', url, 'find and read papers', len(data or b''),
                                   note='with your contact e-mail' if 'mailto:' in hdrs.get('User-Agent', '') or 'email=' in url else '')
                status, rheaders, body = self.transport(method, url, hdrs, data, timeout or self.timeout)
            except (OSError, TimeoutError) as exc:
                if attempt >= self.retries:
                    raise ConnectionError(f'{parts.netloc}: {exc}') from None
                self.sleep(self.backoff ** attempt)
                attempt += 1
                continue
            if status == 429 or status >= 500:
                if attempt >= self.retries:
                    raise HttpError(status, url, body)
                retry_after = 0.0
                try:
                    retry_after = float({k.lower(): v for k, v in rheaders.items()}.get('retry-after', 0))
                except (TypeError, ValueError):
                    pass
                self.sleep(min(60.0, max(retry_after, self.backoff ** attempt)))
                attempt += 1
                continue
            if status >= 400 and status not in accept_errors:
                raise HttpError(status, url, body)
            return Response(status, rheaders, body, url)

    def get(self, url: str, **kw) -> Response:
        return self.request('GET', url, **kw)

    def post(self, url: str, **kw) -> Response:
        return self.request('POST', url, **kw)

    def get_json(self, url: str, **kw):
        return self.get(url, **kw).json()
