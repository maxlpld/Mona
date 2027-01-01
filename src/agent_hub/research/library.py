"""The user's Zotero library for Mona's agents: read-only search, items, collections, full text (Qt-free, 0.12).

``zotero_mode`` (Settings › Research sources):

* ``auto``: ask the Zotero app when it answers, otherwise read the database file. Nothing to configure.
* ``database``: read ``zotero.sqlite`` in the Zotero data folder (read-only and immutable, see ``zotero_db``).
* ``local``: the Zotero desktop app (7 or later) through its local API ``http://127.0.0.1:23119/api``.
* ``web``: ``https://api.zotero.org`` with a library ID and a read-only API key (the way to use when Mona runs on
  a server that is not the computer with Zotero).

Nothing here writes to Zotero; nothing is contacted unless the user turned Zotero on.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

CONSENSUS_MCP_URL = 'https://mcp.consensus.app/mcp'
CONSENSUS_SERVER = 'consensus'
ZOTERO_SERVER = 'mona-research'
ZOTERO_LOCAL = 'http://127.0.0.1:23119/api'
ZOTERO_WEB = 'https://api.zotero.org'
# off · auto (app if it answers, else the database file) · local (app) · database (file) · web (zotero.org)
ZOTERO_MODES = ('auto', 'local', 'database', 'web')
ZOTERO_ON = ('auto', 'local', 'database', 'web')
ZOTERO_CONNECTOR = 'http://127.0.0.1:23119/connector/ping'
ZOTERO_KEY_NAME = 'zotero_api_key'    # research.secrets entry
USER_AGENT = 'Mona (research helper)'
MAX_RESULTS = 50


class LiteratureError(RuntimeError):
    """A message meant to be read by the user (or by the agent)."""


# ------------------------------------------------------------------------ settings
def settings() -> dict:
    """Mona's settings, read by the helper process too (``MONA_RESEARCH_ROOT`` is the engine's data folder)."""
    import os
    from pathlib import Path
    from .. import settings as hub_settings
    root = os.environ.get('MONA_RESEARCH_ROOT', '')
    if not root:
        from ..paths import data_dir
        root = str(data_dir())
    return hub_settings.load(Path(root))


def zotero_enabled(conf: dict) -> bool:
    return bool(conf.get('zotero_enabled')) and conf.get('zotero_mode', 'auto') in ZOTERO_ON


def consensus_enabled(conf: dict) -> bool:
    return bool(conf.get('consensus_enabled'))


def zotero_api_key() -> str:
    """zotero.org key: keyring or the engine vault (``research.secrets``), else ``ZOTERO_API_KEY``."""
    try:
        from . import secrets
        value = secrets.get(ZOTERO_KEY_NAME)
        if value:
            return value
    except Exception:
        pass
    return os.environ.get('ZOTERO_API_KEY', '')


def _library_prefix(conf: dict) -> tuple[str, dict]:
    mode = conf.get('zotero_mode', 'auto') if conf.get('zotero_enabled') else 'off'
    if mode in ('local', 'auto'):
        return ZOTERO_LOCAL + '/users/0', {}
    if mode == 'web':
        library = str(conf.get('zotero_library_id', '')).strip()
        if not library.isdigit():
            raise LiteratureError('Zotero web access needs your numeric library ID '
                                  '(Settings › Research sources).')
        key = zotero_api_key()
        if not key:
            raise LiteratureError('No Zotero API key stored (Settings › Research sources).')
        kind = 'groups' if conf.get('zotero_library_type') == 'group' else 'users'
        return f'{ZOTERO_WEB}/{kind}/{library}', {'Zotero-API-Key': key}
    raise LiteratureError('Zotero is not connected. The user can connect it in '
                          'Settings › Research sources.')


def _get(url: str, headers: dict, timeout: float = 20, raw: bool = False):
    request = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Zotero-API-Version': '3',
                                                   'Accept': 'application/json', **headers})
    try:
        if url.startswith('https://'):
            from .. import privacy
            privacy.record_url('Zotero', url, 'read your library')
            response = urllib.request.urlopen(request, timeout=timeout)
        else:
            # Local API: never through a proxy.
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            response = opener.open(request, timeout=timeout)
        with response:
            body = response.read(8_000_000)
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            if url.startswith(ZOTERO_LOCAL):
                raise LiteratureError('Zotero refused the request. In Zotero: Settings › Advanced › tick '
                                      '“Allow other applications on this computer to communicate with Zotero”.') from exc
            raise LiteratureError('Zotero refused the API key (check it and its library access).') from exc
        if exc.code == 404:
            raise LiteratureError('Not found in the Zotero library.') from exc
        raise LiteratureError(f'Zotero answered HTTP {exc.code}.') from exc
    except (urllib.error.URLError, OSError) as exc:
        if url.startswith(ZOTERO_LOCAL):
            raise LiteratureError('Zotero is not reachable on this computer. Start the Zotero app (version 7 or '
                                  'later) and enable Settings › Advanced › “Allow other applications on this '
                                  'computer to communicate with Zotero”.') from exc
        raise LiteratureError(f'Could not reach zotero.org: {getattr(exc, "reason", exc)}') from exc
    if raw:
        return body
    try:
        return json.loads(body.decode('utf-8'))
    except ValueError as exc:
        raise LiteratureError('Unexpected answer from Zotero.') from exc


def _url(prefix: str, path: str, **params) -> str:
    query = urllib.parse.urlencode({k: v for k, v in params.items() if v not in (None, '')})
    return prefix + path + ('?' + query if query else '')


# --------------------------------------------------------------------------- zotero
def _creators(data: dict) -> str:
    names = []
    for c in data.get('creators', []) or []:
        name = c.get('lastName') or c.get('name') or ''
        if name:
            names.append(name)
    if len(names) > 3:
        return ', '.join(names[:3]) + ' et al.'
    return ', '.join(names)


def _year(date) -> str:
    import re
    found = re.search(r'(1[5-9]|20)\d\d', str(date or ''))
    return found.group(0) if found else str(date or '')


def summarize(item: dict, *, abstract: bool = False) -> dict:
    """Compact, model-friendly view of one Zotero item."""
    data = item.get('data', item)
    out = {'key': data.get('key') or item.get('key', ''),
           'type': data.get('itemType', ''),
           'title': data.get('title', ''),
           'creators': _creators(data),
           'year': _year(data.get('date', '')),
           'publication': data.get('publicationTitle') or data.get('bookTitle') or data.get('publisher') or '',
           'doi': data.get('DOI', ''),
           'url': data.get('url', ''),
           'tags': [t.get('tag', '') for t in data.get('tags', []) or [] if t.get('tag')][:12]}
    if abstract:
        out['abstract'] = data.get('abstractNote', '')
        for key in ('volume', 'issue', 'pages', 'journalAbbreviation', 'extra'):
            if data.get(key):
                out[key] = data[key]
    return {k: v for k, v in out.items() if v not in ('', [], None)}


# ---- which way into the library
def _local_api_answers(timeout: float = 1.5) -> bool:
    try:
        _get(_url(ZOTERO_LOCAL + '/users/0', '/items/top', limit=1, format='json'), {}, timeout=timeout)
        return True
    except LiteratureError:
        return False


def zotero_data_dir(conf: dict):
    """Folder of ``zotero.sqlite`` (the configured one, else the usual places), or ``None``."""
    from . import zotero_db
    return zotero_db.find_data_dir(str(conf.get('zotero_data_dir', '') or ''))


def _backend(conf: dict):
    """('api', prefix, headers) or ('db', data_dir) for the configured way of reading Zotero."""
    mode = conf.get('zotero_mode', 'auto') if conf.get('zotero_enabled') else 'off'
    if mode == 'database' or (mode == 'auto' and not _local_api_answers()):
        folder = zotero_data_dir(conf)
        if folder is not None:
            return ('db', folder)
        if mode == 'database':
            raise LiteratureError('No Zotero database (zotero.sqlite) was found. Choose your Zotero data folder in '
                                  'Settings › Research sources (Zotero shows it in Settings › Advanced › '
                                  'Files and Folders).')
        raise LiteratureError('No Zotero library was found on this computer: the Zotero app does not answer and '
                              'there is no Zotero data folder in the usual places. Install or start Zotero, or '
                              'choose the data folder in Settings › Research sources.')
    prefix, headers = _library_prefix(conf)
    return ('api', prefix, headers)


def _db(folder):
    from . import zotero_db
    try:
        return zotero_db.Library(folder)
    except zotero_db.ZoteroDbError as exc:
        raise LiteratureError(str(exc)) from exc


def zotero_search(query: str, limit: int = 10, collection: str = '', conf: dict | None = None) -> list[dict]:
    """Items whose title, creators, year, tags or notes (and, through the app, full text) match ``query``."""
    conf = conf or settings()
    backend = _backend(conf)
    limit = max(1, min(int(limit or 10), MAX_RESULTS))
    if backend[0] == 'db':
        with _db(backend[1]) as library:
            return [summarize({'data': d}) for d in library.search(query, limit, collection)]
    _kind, prefix, headers = backend
    path = f'/collections/{urllib.parse.quote(collection)}/items/top' if collection else '/items/top'
    items = _get(_url(prefix, path, q=query, qmode='everything', limit=limit, sort='date', direction='desc',
                      format='json'), headers)
    if not isinstance(items, list):
        raise LiteratureError('Unexpected answer from Zotero.')
    return [summarize(i) for i in items]


def _with_children(out: dict, children) -> dict:
    notes, attachments = [], []
    for child in children if isinstance(children, list) else []:
        data = child.get('data', {})
        if data.get('itemType') == 'note':
            notes.append(_strip_html(data.get('note', ''))[:4000])
        elif data.get('itemType') == 'attachment':
            attachments.append({'key': data.get('key', ''), 'title': data.get('title', ''),
                                'type': data.get('contentType', '')})
    if notes:
        out['notes'] = notes
    if attachments:
        out['attachments'] = attachments
    return out


def zotero_item(key: str, conf: dict | None = None) -> dict:
    """One item with abstract, notes and attachment names."""
    conf = conf or settings()
    backend = _backend(conf)
    if backend[0] == 'db':
        from . import zotero_db
        with _db(backend[1]) as library:
            try:
                data, children = library.item(key)
            except zotero_db.ZoteroDbError as exc:
                raise LiteratureError(str(exc)) from exc
        return _with_children(summarize({'data': data}, abstract=True), children)
    _kind, prefix, headers = backend
    key = urllib.parse.quote(str(key).strip())
    item = _get(_url(prefix, f'/items/{key}', format='json'), headers)
    try:
        children = _get(_url(prefix, f'/items/{key}/children', format='json'), headers)
    except LiteratureError:
        children = []
    return _with_children(summarize(item, abstract=True), children)


def zotero_collections(conf: dict | None = None) -> list[dict]:
    conf = conf or settings()
    backend = _backend(conf)
    if backend[0] == 'db':
        with _db(backend[1]) as library:
            return library.collections()
    _kind, prefix, headers = backend
    found = _get(_url(prefix, '/collections', limit=100, format='json'), headers)
    return [{'key': c.get('key', ''), 'name': c.get('data', {}).get('name', ''),
             'parent': c.get('data', {}).get('parentCollection') or ''} for c in found if isinstance(c, dict)]


NO_FULLTEXT = ('Zotero has no indexed full text for this item (open the PDF in Zotero once, or check '
               'Zotero › Settings › General › File Handling / Search › PDF indexing).')


def zotero_fulltext(key: str, max_chars: int = 40000, conf: dict | None = None) -> dict:
    """Indexed text of an attachment (a PDF Zotero has indexed), or of an item's first indexed PDF."""
    conf = conf or settings()
    backend = _backend(conf)
    max_chars = max(1000, min(int(max_chars or 40000), 200000))
    key = str(key).strip()
    if backend[0] == 'db':
        from . import zotero_db
        with _db(backend[1]) as library:
            try:
                found = library.fulltext(key)
            except zotero_db.ZoteroDbError as exc:
                raise LiteratureError(str(exc)) from exc
        if found is None:
            raise LiteratureError(NO_FULLTEXT)
        candidate, text = found
        return {'key': candidate, 'characters': len(text), 'truncated': len(text) > max_chars,
                'text': text[:max_chars]}
    _kind, prefix, headers = backend
    candidates = [key]
    try:
        children = _get(_url(prefix, f'/items/{urllib.parse.quote(key)}/children', format='json'), headers)
        candidates += [c.get('data', {}).get('key', '') for c in children if isinstance(c, dict)
                       and c.get('data', {}).get('itemType') == 'attachment']
    except LiteratureError:
        pass
    for candidate in filter(None, candidates):
        try:
            data = _get(_url(prefix, f'/items/{urllib.parse.quote(candidate)}/fulltext'), headers)
        except LiteratureError:
            continue
        text = data.get('content', '') if isinstance(data, dict) else ''
        if text:
            return {'key': candidate, 'characters': len(text), 'truncated': len(text) > max_chars,
                    'text': text[:max_chars]}
    raise LiteratureError(NO_FULLTEXT)


def diagnose_local_app() -> str:
    """Why the Zotero app does not answer, in words (used when the local API fails)."""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        request = urllib.request.Request(ZOTERO_CONNECTOR, headers={'User-Agent': USER_AGENT})
        with opener.open(request, timeout=2) as response:
            version = response.headers.get('X-Zotero-Version', '')
    except urllib.error.HTTPError as exc:
        version = exc.headers.get('X-Zotero-Version', '') if exc.headers else ''
    except (urllib.error.URLError, OSError):
        return 'The Zotero app is not running.'
    try:
        major = int(str(version).split('.')[0])
    except ValueError:
        major = 0
    if major and major < 7:
        return (f'Zotero {version} is running, but only Zotero 7 or later can be asked directly. '
                'Use “Zotero database file” instead (works with every version).')
    return ('Zotero' + (f' {version}' if version else '') + ' is running, but it does not accept requests from other '
            'applications. In Zotero: Settings › Advanced › tick “Allow other applications on this computer to '
            'communicate with Zotero” — or use “Zotero database file”, which needs no setting.')


def zotero_status(conf: dict | None = None) -> dict:
    """Connection test used by the settings page and by ``status``."""
    conf = conf or settings()
    mode = conf.get('zotero_mode', 'auto') if conf.get('zotero_enabled') else 'off'
    if mode not in ZOTERO_ON:
        return {'connected': False, 'mode': 'off', 'message': 'Zotero is not connected.'}
    try:
        backend = _backend(conf)
        if backend[0] == 'db':
            with _db(backend[1]) as library:
                count = library.count()
            return {'connected': True, 'mode': mode, 'via': 'database', 'items': count,
                    'message': f'Connected — {count} items read from the Zotero database in {backend[1]}'}
        _kind, prefix, headers = backend
        items = _get(_url(prefix, '/items/top', limit=1, format='json'), headers, timeout=8)
        where = 'zotero.org library' if mode == 'web' else 'Zotero desktop app on this computer'
        return {'connected': True, 'mode': mode, 'via': 'web' if mode == 'web' else 'app',
                'message': where + (' — connected' if isinstance(items, list) else '')}
    except LiteratureError as exc:
        message = str(exc)
        if mode == 'local':
            hint = diagnose_local_app()
            if hint not in message and 'not running' not in hint:
                message = hint
        return {'connected': False, 'mode': mode, 'message': message}


def detect_zotero(conf: dict | None = None) -> dict:
    """What is on this computer, for the one-click “Connect Zotero” of the settings page."""
    conf = dict(conf or settings())
    app = _local_api_answers()
    folder = zotero_data_dir(conf)
    count = None
    if folder is not None:
        try:
            with _db(folder) as library:
                count = library.count()
        except LiteratureError:
            folder = None
    return {'app': app, 'data_dir': str(folder) if folder else '', 'items': count,
            'found': bool(app or folder), 'app_hint': '' if app else diagnose_local_app()}


def _strip_html(text: str) -> str:
    import html
    import re
    return html.unescape(re.sub(r'<[^>]+>', ' ', text or '')).strip()


