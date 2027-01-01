"""Consensus (consensus.app) for Mona's agents: sign-in and search, Qt-free (0.12).

Mona is itself the client of Consensus' MCP server ``https://mcp.consensus.app/mcp`` (Streamable HTTP, one tool:
``search``):

* **Sign in** (Settings › Research sources › *Sign in to Consensus*) is the standard OAuth 2.0 authorization-code
  flow with PKCE: Mona registers itself (Dynamic Client Registration), the browser opens the Consensus sign-in
  page, and Consensus sends the browser back to Mona's own address (``…/api/v1/research/consensus/callback``), so
  it also works when Mona runs on a server and the browser on a phone or a PC. When that address cannot be reached
  from the browser, the user pastes the address the browser ended on, and Mona finishes the sign-in with it. The
  password is typed on consensus.app only; Mona receives a token limited to the ``search`` scope (keyring or the
  engine vault, see ``secrets``).
* **API key** (optional, for organisations that hand out keys): sent as ``Authorization: Bearer <key>``.
* **Search** is then available to every agent, because Mona (or the helper the agent runs) makes the call.
"""
from __future__ import annotations

import base64
import hashlib
import json
import secrets as secrets_module
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import secrets as lit_store

MCP_URL = 'https://mcp.consensus.app/mcp'
DISCOVERY_URL = 'https://consensus.app/.well-known/oauth-authorization-server'
DEFAULT_ENDPOINTS = {'authorization_endpoint': 'https://consensus.app/oauth/authorize/',
                     'token_endpoint': 'https://consensus.app/oauth/token/',
                     'registration_endpoint': 'https://consensus.app/oauth/register/'}
SCOPE = 'search'
CLIENT_NAME = 'Mona'
TOKEN_NAME = 'consensus_oauth'          # lit_store entries
API_KEY_NAME = 'consensus_api_key'
PROTOCOL_VERSION = '2025-06-18'
USER_AGENT = 'Mona (research helper)'
MAX_TEXT = 24000

CALLBACK_PAGE = ('<!doctype html><html><head><meta charset="utf-8"><title>Mona</title>'
                 '<style>body{{font-family:system-ui,sans-serif;margin:15vh auto;max-width:32em;'
                 'text-align:center;color:#141414}}h1{{font-size:1.4em}}</style></head><body>'
                 '<h1>{title}</h1><p>{text}</p></body></html>')
PENDING_MAX_AGE = 900                     # a sign-in must be finished within 15 minutes


class ConsensusError(RuntimeError):
    """A message meant to be read by the user (or by the agent)."""


# ---------------------------------------------------------------------------- HTTP
def _http(url: str, *, data=None, headers=None, timeout: float = 30):
    """(status, headers, body bytes). HTTP errors are returned, network errors raised as ConsensusError."""
    request = urllib.request.Request(url, data=data, headers={'User-Agent': USER_AGENT, **(headers or {})},
                                     method='POST' if data is not None else 'GET')
    context = None
    try:
        from .. import privacy
        privacy.record_url('Consensus', url, 'search the literature', len(data or b''))
        with urllib.request.urlopen(request, timeout=timeout, context=context) as response:
            return response.status, dict(response.headers.items()), response.read(8_000_000)
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers.items()) if exc.headers else {}, exc.read(200_000)
    except (urllib.error.URLError, OSError) as exc:
        raise ConsensusError(f'Could not reach Consensus ({getattr(exc, "reason", exc)}). '
                             'Check the internet connection.') from exc


def _json_body(body: bytes) -> dict:
    try:
        data = json.loads(body.decode('utf-8', 'replace'))
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def _error_text(body: bytes) -> str:
    data = _json_body(body)
    text = data.get('error_description') or data.get('error') or data.get('message') or ''
    if isinstance(text, dict):
        text = text.get('message', '')
    return str(text or body.decode('utf-8', 'replace'))[:300].strip()


# ------------------------------------------------------------------------- sign-in
def endpoints() -> dict:
    """OAuth endpoints: discovery document first, documented values as fallback."""
    found = dict(DEFAULT_ENDPOINTS)
    try:
        status, _headers, body = _http(DISCOVERY_URL, timeout=10)
        if status == 200:
            for key, value in _json_body(body).items():
                if key in DEFAULT_ENDPOINTS and isinstance(value, str) and value.startswith(('https://', 'http://')):
                    found[key] = value
    except ConsensusError:
        pass
    return found


def _pkce() -> tuple[str, str]:
    verifier = secrets_module.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode('ascii')).digest()).rstrip(b'=').decode()
    return verifier, challenge


class SignIn:
    """One browser sign-in: ``start()`` gives the Consensus address to open; ``finish(query)`` takes what Consensus
    sent back (the callback's query, or the parameters of the address the user pasted) and stores the tokens."""

    def __init__(self, redirect_uri: str):
        self.state = secrets_module.token_urlsafe(24)
        self.verifier, self.challenge = _pkce()
        self.redirect_uri = redirect_uri
        self.client = {}
        self.meta = {}
        self.created = time.time()

    def start(self) -> str:
        self.meta = endpoints()
        local = '127.0.0.1' in self.redirect_uri or 'localhost' in self.redirect_uri
        registration = {'client_name': CLIENT_NAME, 'redirect_uris': [self.redirect_uri],
                        'grant_types': ['authorization_code', 'refresh_token'], 'response_types': ['code'],
                        'token_endpoint_auth_method': 'none', 'scope': SCOPE,
                        'application_type': 'native' if local else 'web'}
        status, _headers, body = _http(self.meta['registration_endpoint'], data=json.dumps(registration).encode(),
                                       headers={'Content-Type': 'application/json', 'Accept': 'application/json'})
        self.client = _json_body(body)
        if status not in (200, 201) or not self.client.get('client_id'):
            raise ConsensusError('Consensus did not accept the registration of Mona '
                                 f'(HTTP {status}: {_error_text(body)}).')
        query = {'response_type': 'code', 'client_id': self.client['client_id'], 'redirect_uri': self.redirect_uri,
                 'scope': SCOPE, 'state': self.state, 'code_challenge': self.challenge,
                 'code_challenge_method': 'S256', 'resource': MCP_URL}
        separator = '&' if '?' in self.meta['authorization_endpoint'] else '?'
        return self.meta['authorization_endpoint'] + separator + urllib.parse.urlencode(query)

    def finish(self, query: dict) -> dict:
        if query.get('state') != self.state:
            raise ConsensusError('The answer did not belong to this sign-in. Try again.')
        if 'code' not in query:
            reason = query.get('error_description') or query.get('error') or 'no authorisation code'
            raise ConsensusError('Consensus did not authorise Mona: ' + str(reason)[:200])
        form = {'grant_type': 'authorization_code', 'code': query['code'], 'redirect_uri': self.redirect_uri,
                'client_id': self.client['client_id'], 'code_verifier': self.verifier, 'resource': MCP_URL}
        if self.client.get('client_secret'):
            form['client_secret'] = self.client['client_secret']
        tokens = _token_request(self.meta['token_endpoint'], form)
        record = _token_record(tokens, self.client, self.meta['token_endpoint'])
        where = lit_store.put(TOKEN_NAME, json.dumps(record))
        return {'stored': where, 'expires_at': record.get('expires_at', 0)}


_PENDING: dict = {}
_PENDING_LOCK = threading.Lock()


def begin(redirect_uri: str) -> dict:
    """Start a sign-in that comes back to ``redirect_uri``: {'url', 'state'}."""
    flow = SignIn(redirect_uri)
    url = flow.start()
    with _PENDING_LOCK:
        now = time.time()
        for state in [s for s, f in _PENDING.items() if now - f.created > PENDING_MAX_AGE]:
            _PENDING.pop(state, None)
        _PENDING[flow.state] = flow
    return {'url': url, 'state': flow.state}


def complete(query: dict) -> dict:
    """Finish the sign-in whose ``state`` the query carries (the callback, or a pasted address)."""
    with _PENDING_LOCK:
        flow = _PENDING.pop(str(query.get('state') or ''), None)
    if flow is None or time.time() - flow.created > PENDING_MAX_AGE:
        raise ConsensusError('This sign-in is no longer open. Click “Sign in to Consensus” again.')
    return flow.finish(query)


def complete_from_url(address: str) -> dict:
    """The user pasted the address the browser ended on after signing in."""
    parsed = urllib.parse.urlparse(str(address or '').strip())
    query = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
    if not query.get('state'):
        raise ConsensusError('That address has no sign-in answer in it. Paste the whole address shown after '
                             'signing in to Consensus.')
    return complete(query)


def _token_request(url: str, form: dict) -> dict:
    status, _headers, body = _http(url, data=urllib.parse.urlencode(form).encode(),
                                   headers={'Content-Type': 'application/x-www-form-urlencoded',
                                            'Accept': 'application/json'})
    data = _json_body(body)
    if status != 200 or not data.get('access_token'):
        raise ConsensusError(f'Consensus did not issue a token (HTTP {status}: {_error_text(body)}).')
    return data


def _token_record(tokens: dict, client: dict, token_endpoint: str, previous: dict | None = None) -> dict:
    previous = previous or {}
    record = {'access_token': tokens['access_token'],
              'refresh_token': tokens.get('refresh_token') or previous.get('refresh_token', ''),
              'client_id': client.get('client_id', ''), 'client_secret': client.get('client_secret', ''),
              'token_endpoint': token_endpoint, 'expires_at': 0}
    try:
        if tokens.get('expires_in'):
            record['expires_at'] = int(time.time() + float(tokens['expires_in']))
    except (TypeError, ValueError):
        pass
    return record


def _load_record() -> dict:
    try:
        data = json.loads(lit_store.get(TOKEN_NAME) or '{}')
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def _refresh(record: dict) -> dict:
    if not record.get('refresh_token') or not record.get('token_endpoint'):
        raise ConsensusError('The Consensus sign-in has expired. Open Settings › Research sources and click '
                             '“Sign in to Consensus”.')
    form = {'grant_type': 'refresh_token', 'refresh_token': record['refresh_token'], 'client_id': record['client_id'],
            'resource': MCP_URL}
    if record.get('client_secret'):
        form['client_secret'] = record['client_secret']
    try:
        tokens = _token_request(record['token_endpoint'], form)
    except ConsensusError as exc:
        raise ConsensusError('The Consensus sign-in has expired. Open Settings › Research sources and click '
                             f'“Sign in to Consensus”. ({exc})') from exc
    new = _token_record(tokens, {'client_id': record['client_id'], 'client_secret': record.get('client_secret', '')},
                        record['token_endpoint'], previous=record)
    lit_store.put(TOKEN_NAME, json.dumps(new))
    return new


def api_key() -> str:
    import os
    return lit_store.get(API_KEY_NAME) or os.environ.get('CONSENSUS_API_KEY', '')


def signed_in() -> bool:
    return bool(api_key() or _load_record().get('access_token'))


def sign_out():
    lit_store.clear(TOKEN_NAME)
    lit_store.clear(API_KEY_NAME)


def _bearer(force_refresh: bool = False) -> str:
    key = api_key()
    if key:
        return key
    record = _load_record()
    if not record.get('access_token'):
        raise ConsensusError('Consensus is not signed in. Open Settings › Research sources and click '
                             '“Sign in to Consensus”.')
    expires = record.get('expires_at') or 0
    if force_refresh or (expires and time.time() > expires - 60):
        record = _refresh(record)
    return record['access_token']


# ----------------------------------------------------------------------------- MCP
def _parse_rpc(headers: dict, body: bytes, wanted_id):
    """JSON-RPC answer from a JSON or an SSE (text/event-stream) response."""
    content_type = next((v for k, v in headers.items() if k.lower() == 'content-type'), '')
    text = body.decode('utf-8', 'replace')
    candidates = []
    if 'text/event-stream' in content_type:
        chunk = []
        for line in text.splitlines() + ['']:
            if line.startswith('data:'):
                chunk.append(line[5:].lstrip())
            elif not line.strip() and chunk:
                candidates.append('\n'.join(chunk))
                chunk = []
    else:
        candidates.append(text)
    for raw in candidates:
        try:
            message = json.loads(raw)
        except ValueError:
            continue
        for item in message if isinstance(message, list) else [message]:
            if isinstance(item, dict) and item.get('id') == wanted_id and ('result' in item or 'error' in item):
                return item
    return None


class Session:
    """Minimal MCP client over Streamable HTTP (initialize → tools/list → tools/call)."""

    def __init__(self, url: str | None = None):
        self.url = url or MCP_URL
        self.session_id = ''
        self._next = 0
        self._initialized = False

    def _post(self, payload: dict, token: str, timeout: float):
        headers = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream',
                   'Authorization': 'Bearer ' + token, 'MCP-Protocol-Version': PROTOCOL_VERSION}
        if self.session_id:
            headers['Mcp-Session-Id'] = self.session_id
        return _http(self.url, data=json.dumps(payload).encode('utf-8'), headers=headers, timeout=timeout)

    def request(self, method: str, params: dict | None = None, timeout: float = 90):
        self._next += 1
        payload = {'jsonrpc': '2.0', 'id': self._next, 'method': method}
        if params is not None:
            payload['params'] = params
        status, headers, body = self._post(payload, _bearer(), timeout)
        if status in (401, 403):
            # One retry with a refreshed token (an API key cannot be refreshed).
            if not api_key():
                status, headers, body = self._post(payload, _bearer(force_refresh=True), timeout)
            if status in (401, 403):
                raise ConsensusError('Consensus refused the sign-in (HTTP %d). Open Settings › '
                                     'Research sources and sign in again.' % status)
        if status == 429:
            raise ConsensusError('Consensus search limit reached for now; try again later (your plan decides the limit).')
        if status >= 400:
            raise ConsensusError(f'Consensus answered HTTP {status}: {_error_text(body)}')
        session = next((v for k, v in headers.items() if k.lower() == 'mcp-session-id'), '')
        if session:
            self.session_id = session
        answer = _parse_rpc(headers, body, payload['id'])
        if answer is None:
            raise ConsensusError('Unexpected answer from Consensus.')
        if 'error' in answer:
            error = answer['error'] if isinstance(answer['error'], dict) else {'message': str(answer['error'])}
            raise ConsensusError('Consensus: ' + str(error.get('message', 'error'))[:300])
        return answer['result']

    def notify(self, method: str):
        try:
            self._post({'jsonrpc': '2.0', 'method': method}, _bearer(), 20)
        except ConsensusError:
            pass

    def initialize(self):
        if self._initialized:
            return
        self.request('initialize', {'protocolVersion': PROTOCOL_VERSION, 'capabilities': {},
                                    'clientInfo': {'name': CLIENT_NAME, 'version': '1'}}, timeout=30)
        self.notify('notifications/initialized')
        self._initialized = True

    def tools(self) -> list[dict]:
        self.initialize()
        found = self.request('tools/list', {}, timeout=30).get('tools', [])
        return [t for t in found if isinstance(t, dict)]

    def call(self, name: str, arguments: dict) -> str:
        self.initialize()
        result = self.request('tools/call', {'name': name, 'arguments': arguments})
        parts = []
        for block in result.get('content', []) if isinstance(result, dict) else []:
            if isinstance(block, dict) and block.get('type') == 'text' and block.get('text'):
                parts.append(str(block['text']))
        if not parts and isinstance(result, dict) and result.get('structuredContent') is not None:
            parts.append(json.dumps(result['structuredContent'], ensure_ascii=False, indent=1))
        text = '\n'.join(parts).strip()
        if isinstance(result, dict) and result.get('isError'):
            raise ConsensusError('Consensus: ' + (text[:400] or 'the search failed'))
        return text


def _search_tool(tools: list[dict]) -> tuple[str, str]:
    """(tool name, name of its query argument) from the server's own tool list."""
    tool = next((t for t in tools if t.get('name') == 'search'), None) or \
        next((t for t in tools if 'search' in str(t.get('name', '')).lower()), None) or (tools[0] if tools else None)
    if tool is None:
        raise ConsensusError('Consensus offers no search tool to this account.')
    schema = tool.get('inputSchema') if isinstance(tool.get('inputSchema'), dict) else {}
    properties = schema.get('properties') if isinstance(schema.get('properties'), dict) else {}
    if 'query' in properties or not properties:
        return str(tool['name']), 'query'
    required = [k for k in schema.get('required', []) if isinstance(properties.get(k), dict)
                and properties[k].get('type') == 'string']
    strings = [k for k, v in properties.items() if isinstance(v, dict) and v.get('type') == 'string']
    return str(tool['name']), (required or strings or ['query'])[0]


def search(query: str, extra: dict | None = None) -> str:
    """Search peer-reviewed papers; returns Consensus' own text answer (papers with links)."""
    query = str(query or '').strip()
    if not query:
        raise ConsensusError('Give a question or some words to search for.')
    session = Session()
    name, argument = _search_tool(session.tools())
    arguments = {argument: query}
    for key, value in (extra or {}).items():
        if key not in arguments and isinstance(value, (str, int, float, bool)):
            arguments[key] = value
    text = session.call(name, arguments)
    if not text:
        return 'Consensus returned no result for this search.'
    return text[:MAX_TEXT] + ('\n[…truncated]' if len(text) > MAX_TEXT else '')


def status() -> dict:
    """Connection test for the settings page."""
    if not signed_in():
        return {'connected': False, 'message': 'Not signed in.'}
    try:
        tools = Session().tools()
    except ConsensusError as exc:
        return {'connected': False, 'message': str(exc)}
    names = ', '.join(str(t.get('name')) for t in tools) or 'none'
    how = 'API key' if api_key() else 'your Consensus account'
    return {'connected': True, 'message': f'Connected with {how} (tools: {names}).'}
