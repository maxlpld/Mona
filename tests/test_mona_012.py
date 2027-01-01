"""0.12 — Auto sends short requests to a small model, Pi says why when it has no answer and gets a router setup that
works, Auto can hand everything to Pi, the routing profile sits in the model picker, chat commands, and the
user's Zotero library and Consensus for the research agents."""
from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from engine_helpers import Api, install_fake  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'src' / 'agent_hub' / 'web' / 'src'


@pytest.fixture
def hub(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('USERPROFILE', str(tmp_path / 'home'))
    monkeypatch.delenv('PI_CODING_AGENT_DIR', raising=False)
    from agent_hub.agents.security import CredentialStore
    monkeypatch.setattr(CredentialStore, '_volatile', {})
    monkeypatch.setattr(CredentialStore, 'vault', None)
    monkeypatch.setattr(CredentialStore, '__init__', lambda self: setattr(self, 'keyring', None))
    from agent_hub.engine.runner import start
    handle = start(tmp_path / 'data', detect=False, ticker=False)
    install_fake(handle.engine)
    api = Api(handle.url, handle.token())
    api.call('PUT', '/api/v1/settings', {'first_run_done': True, 'mode': 'local'})
    yield handle, api
    handle.stop()


def _reply(api, chat_id, timeout=10):
    api.wait(lambda: api.get(f'/api/v1/chats/{chat_id}')['run']['state'] in ('done', 'idle', 'error'), timeout=timeout)
    return api.get(f'/api/v1/chats/{chat_id}')['messages']


# ------------------------------------------------------------------ Auto: a short question is a short request
def test_the_router_settings_and_pi_are_gone(hub):
    """0.24: Pi and its router were removed (Settings, API, engine)."""
    handle, api = hub
    api.call('GET', '/api/v1/pi/router', expect=404)
    from agent_hub import settings
    assert 'auto_engine' not in settings.DEFAULTS and 'fast_model_claude' not in settings.DEFAULTS


def test_command_catalogue_and_parsing():
    from agent_hub import commands
    names = [c['name'] for c in commands.catalog()]
    for name in ('/claude', '/codex', '/local', '/research', '/zotero',
                 '/consensus', '/note', '/todo', '/new', '/brainstorm', '/help'):
        assert name in names
    for gone in ('/pi', '/auto', '/quick', '/deep', '/profile'):          # 0.24: no automatic model choice
        assert gone not in names
    assert all(c['description'].endswith('.') for c in commands.catalog())
    assert commands.parse('/claude explain this')['target'] == 'claude'
    assert commands.parse('/quick hi')['action'] == 'unknown'
    assert commands.parse('/research hi')['action'] == 'research' and commands.RESEARCH_AGENTS[0] == 'searcher'
    assert commands.parse('/r sources on sleep')['action'] == 'research'
    assert commands.parse('/what')['action'] == 'unknown'
    assert commands.parse('hello /claude') is None and commands.parse('/path/to/file') is None
    assert commands.wants_research('find me papers on coral reefs') and not commands.wants_research('hello')


def test_commands_through_the_engine(hub):
    handle, api = hub
    assert {c['name'] for c in api.get('/api/v1/commands')['commands']} >= {'/research', '/note'}
    chat = api.post('/api/v1/chats', {'backend': 'fake'})
    cid = chat['id']
    # a note and a task, without a model
    api.post(f'/api/v1/chats/{cid}/send', {'text': '/note Ideas for the poster layout'})
    msgs = api.wait(lambda: [m for m in api.get(f'/api/v1/chats/{cid}')['messages'] if m['role'] == 'note'])
    assert 'Saved as a note' in msgs[-1]['content']
    assert any(n['title'].startswith('Ideas for the poster') for n in api.get('/api/v1/notes')['notes'])
    api.post(f'/api/v1/chats/{cid}/send', {'text': '/todo Order sample holders'})
    api.wait(lambda: any('to-do list' in m['content'] for m in api.get(f'/api/v1/chats/{cid}')['messages']))
    # Zotero is off: the command says where to turn it on
    api.post(f'/api/v1/chats/{cid}/send', {'text': '/zotero coral'})
    api.wait(lambda: any('Research sources' in m['content'] for m in api.get(f'/api/v1/chats/{cid}')['messages']))
    api.post(f'/api/v1/chats/{cid}/send', {'text': '/nothing here'})
    api.wait(lambda: any('is not a command' in m['content'] for m in api.get(f'/api/v1/chats/{cid}')['messages']))
    # the model gets the message without the command; /research adds the crew's instructions
    api.post(f'/api/v1/chats/{cid}/send', {'text': '/claude hello there'})
    msgs = _reply(api, cid)
    user = [m for m in msgs if m['role'] == 'user'][-1]
    assert user['content'] == '/claude hello there' and user['prompt'] == 'hello there'
    api.post(f'/api/v1/chats/{cid}/send', {'text': '/research what is known about coral bleaching?'})
    msgs = _reply(api, cid)
    run = handle.engine.runs[cid]
    assert run.backend.prompts[-1].startswith('[Research request') and 'coral bleaching' in run.backend.prompts[-1]
    user = [m for m in msgs if m['role'] == 'user'][-1]
    assert user['agents'] == ['searcher', 'reader', 'synthesist', 'reviewer']      # 0.24: the research agents


# ------------------------------------------------------------------ research sources: Zotero
SCHEMA = """
CREATE TABLE libraries (libraryID INTEGER PRIMARY KEY, type TEXT);
CREATE TABLE itemTypes (itemTypeID INTEGER PRIMARY KEY, typeName TEXT);
CREATE TABLE items (itemID INTEGER PRIMARY KEY, itemTypeID INT, dateAdded TEXT, dateModified TEXT,
                    libraryID INT, key TEXT);
CREATE TABLE fields (fieldID INTEGER PRIMARY KEY, fieldName TEXT);
CREATE TABLE itemDataValues (valueID INTEGER PRIMARY KEY, value);
CREATE TABLE itemData (itemID INT, fieldID INT, valueID INT);
CREATE TABLE creators (creatorID INTEGER PRIMARY KEY, firstName TEXT, lastName TEXT);
CREATE TABLE itemCreators (itemID INT, creatorID INT, creatorTypeID INT, orderIndex INT);
CREATE TABLE tags (tagID INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE itemTags (itemID INT, tagID INT);
CREATE TABLE deletedItems (itemID INTEGER PRIMARY KEY);
CREATE TABLE itemNotes (itemID INTEGER PRIMARY KEY, parentItemID INT, note TEXT, title TEXT);
CREATE TABLE itemAttachments (itemID INTEGER PRIMARY KEY, parentItemID INT, linkMode INT, contentType TEXT, path TEXT);
CREATE TABLE collections (collectionID INTEGER PRIMARY KEY, collectionName TEXT, parentCollectionID INT,
                          libraryID INT, key TEXT);
CREATE TABLE collectionItems (collectionID INT, itemID INT, orderIndex INT);
"""


def make_zotero(folder: Path) -> Path:
    """A small Zotero database with invented items (no personal data)."""
    folder.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(folder / 'zotero.sqlite')
    db.executescript(SCHEMA)
    db.execute("INSERT INTO libraries VALUES (1,'user')")
    db.executemany('INSERT INTO itemTypes VALUES (?,?)', [(1, 'journalArticle'), (2, 'attachment'), (3, 'note')])
    fields = ['title', 'abstractNote', 'date', 'publicationTitle', 'DOI']
    db.executemany('INSERT INTO fields VALUES (?,?)', list(enumerate(fields, 1)))
    values = []

    def item(item_id, type_id, key, **data):
        db.execute('INSERT INTO items VALUES (?,?,?,?,?,?)', (item_id, type_id, '2024-01-01', '2024-05-0%d' % item_id,
                                                               1, key))
        for name, text in data.items():
            values.append(text)
            db.execute('INSERT INTO itemDataValues VALUES (?,?)', (len(values), text))
            db.execute('INSERT INTO itemData VALUES (?,?,?)', (item_id, fields.index(name) + 1, len(values)))
    item(1, 1, 'AAAA1111', title='Coral reef bleaching under heat stress', abstractNote='Reefs bleach when warm.',
         date='2019-03-01 March 2019', publicationTitle='Example Journal', DOI='10.1000/example')
    item(2, 2, 'PDF00001', title='paper.pdf')
    db.execute("INSERT INTO creators VALUES (1,'Alice','Example')")
    db.execute('INSERT INTO itemCreators VALUES (1,1,1,0)')
    db.execute("INSERT INTO itemAttachments VALUES (2,1,0,'application/pdf','storage:paper.pdf')")
    db.commit()
    db.close()
    (folder / 'storage' / 'PDF00001').mkdir(parents=True)
    (folder / 'storage' / 'PDF00001' / '.zotero-ft-cache').write_text('Full text of the paper. ' * 20)
    return folder


def test_zotero_from_its_database_through_the_mcp_server_and_the_command(hub, tmp_path):
    handle, api = hub
    folder = make_zotero(tmp_path / 'Zotero')
    api.call('PUT', '/api/v1/settings', {'zotero_enabled': True, 'zotero_mode': 'database',
                                          'zotero_data_dir': str(folder)})
    assert api.post('/api/v1/research/zotero/test')['connected']
    found = api.post('/api/v1/research/search', {'source': 'zotero', 'query': 'coral'})['items']
    assert found[0]['key'] == 'AAAA1111' and found[0]['creators'] == 'Example' and found[0]['year'] == '2019'
    # the MCP server the agents get
    from agent_hub.research import library, tools
    conf = dict(handle.engine.conf)
    names = [t['name'] for t in tools.available_tools(conf)]
    assert names == ['zotero_search', 'zotero_item', 'zotero_collections', 'zotero_fulltext']   # Consensus off
    import agent_hub.research.library as lib_mod
    lib_mod_settings = lib_mod.settings
    try:
        lib_mod.settings = lambda: conf
        answer = tools.handle_mcp({'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call',
                                   'params': {'name': 'zotero_fulltext', 'arguments': {'key': 'AAAA1111'}}})
    finally:
        lib_mod.settings = lib_mod_settings
    assert 'Full text of the paper' in answer['result']['content'][0]['text']
    # Claude Code gets the server with each turn, Codex the -c options, every agent the instructions
    setup = handle.engine.research_setup()
    assert setup['mcp']['args'][-2:] == ['agent_hub.research', '--mcp'] and setup['allowed'] == ['mcp__mona-research']
    assert setup['mcp']['env']['MONA_RESEARCH_ROOT'] == str(handle.engine.root)
    assert any('mcp_servers.mona-research.command' in a for a in setup['codex_args'])
    assert 'Research sources the user connected' in setup['text'] and 'Consensus' not in setup['text'].split('Zotero')[0]
    config = json.loads(Path(handle.engine.mcp_config('c1')).read_text())
    assert set(config['mcpServers']) == {'spmhub', 'mona-research', 'mona-notes', 'mona-desk'}    # 0.15: notes for every agent
    # the chat command shows the matches without a model
    chat = api.post('/api/v1/chats', {'backend': 'fake'})
    api.post(f"/api/v1/chats/{chat['id']}/send", {'text': '/zotero coral'})
    msg = api.wait(lambda: [m for m in api.get(f"/api/v1/chats/{chat['id']}")['messages'] if m['role'] == 'assistant'])
    assert 'Coral reef bleaching' in msg[-1]['content'] and 'https://doi.org/10.1000/example' in msg[-1]['content']
    assert library.LiteratureError


def test_zotero_web_key_is_a_secret(hub):
    handle, api = hub
    api.call('POST', '/api/v1/research/zotero/key', {'key': 'not a key!'}, expect=400)
    assert 'stored' in api.post('/api/v1/research/zotero/key', {'key': 'ABCdef123'})
    assert api.get('/api/v1/research')['zotero']['has_key'] is True
    assert 'ABCdef123' not in json.dumps(api.get('/api/v1/research')) and \
        'ABCdef123' not in (handle.engine.root / 'settings.json').read_text()
    api.call('DELETE', '/api/v1/research/zotero/key')
    assert api.get('/api/v1/research')['zotero']['has_key'] is False


# ------------------------------------------------------------------ research sources: Consensus
class _Consensus(BaseHTTPRequestHandler):
    """Stand-in for consensus.app: OAuth discovery, registration, token and the MCP endpoint."""
    state = {}

    def log_message(self, *args):
        pass

    def _json(self, status, body):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        base = f'http://127.0.0.1:{self.server.server_port}'
        if self.path == '/.well-known/oauth-authorization-server':
            return self._json(200, {'authorization_endpoint': base + '/oauth/authorize/',
                                    'token_endpoint': base + '/oauth/token/',
                                    'registration_endpoint': base + '/oauth/register/'})
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        s = type(self).state
        body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
        if self.path == '/oauth/register/':
            s['registration'] = json.loads(body)
            if s.get('loopback_only') and '127.0.0.1' not in s['registration']['redirect_uris'][0]:
                return self._json(400, {'error': 'invalid_redirect_uri'})
            return self._json(201, {'client_id': 'client-123', **s['registration']})
        if self.path == '/oauth/token/':
            form = {k: v[0] for k, v in urllib.parse.parse_qs(body.decode()).items()}
            expected = base64.urlsafe_b64encode(hashlib.sha256(form.get('code_verifier', '').encode()).digest()) \
                .rstrip(b'=').decode()
            if form.get('code') != 'CODE-1' or expected != s.get('challenge'):
                return self._json(400, {'error': 'invalid_grant'})
            return self._json(200, {'access_token': 'ACCESS-1', 'refresh_token': 'REFRESH-1', 'expires_in': 3600})
        if self.path == '/mcp':
            message = json.loads(body)
            if self.headers.get('Authorization') != 'Bearer ACCESS-1':
                return self._json(401, {'error': 'invalid_token'})
            if 'id' not in message:
                self.send_response(202)
                self.end_headers()
                return
            result = {'initialize': {'protocolVersion': '2025-06-18', 'capabilities': {}},
                      'tools/list': {'tools': [{'name': 'search', 'inputSchema': {
                          'type': 'object', 'properties': {'query': {'type': 'string'}}}}]},
                      'tools/call': {'content': [{'type': 'text', 'text': '1. Example et al. (2020) — '
                                                                          'https://consensus.app/papers/x'}]}}
            return self._json(200, {'jsonrpc': '2.0', 'id': message['id'], 'result': result[message['method']]})
        self.send_response(404)
        self.end_headers()


@pytest.fixture
def consensus_site(monkeypatch):
    server = HTTPServer(('127.0.0.1', 0), _Consensus)
    _Consensus.state = {}
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{server.server_port}'
    from agent_hub.research import consensus
    monkeypatch.setattr(consensus, 'MCP_URL', base + '/mcp')
    monkeypatch.setattr(consensus, 'DISCOVERY_URL', base + '/.well-known/oauth-authorization-server')
    yield consensus
    server.shutdown()
    server.server_close()


def test_consensus_sign_in_comes_back_to_mona_and_search_works(hub, consensus_site):
    handle, api = hub
    api.call('PUT', '/api/v1/settings', {'consensus_enabled': True})
    assert api.get('/api/v1/research')['consensus']['signed_in'] is False
    started = api.post('/api/v1/research/consensus/signin', {'origin': handle.url})
    assert started['paste'] is False
    query = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(started['url']).query).items()}
    assert query['redirect_uri'] == handle.url + '/api/v1/research/consensus/callback'
    assert query['code_challenge_method'] == 'S256' and query['scope'] == 'search'
    assert _Consensus.state['registration']['client_name'] == 'Mona'
    _Consensus.state['challenge'] = query['code_challenge']
    # the browser comes back to Mona's own address (no device token needed there)
    callback = query['redirect_uri'] + '?' + urllib.parse.urlencode({'code': 'CODE-1', 'state': query['state']})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(callback, timeout=10) as response:
        page = response.read().decode()
    assert 'Signed in to Consensus' in page
    assert api.get('/api/v1/research')['consensus']['signed_in'] is True
    # used once only
    with opener.open(callback, timeout=10) as response:
        assert 'no longer open' in response.read().decode()
    found = api.post('/api/v1/research/search', {'source': 'consensus', 'query': 'does sleep improve memory?'})
    assert 'Example et al. (2020)' in found['text']
    assert api.post('/api/v1/research/consensus/test')['connected']
    api.call('DELETE', '/api/v1/research/consensus')
    assert api.get('/api/v1/research')['consensus']['signed_in'] is False


def test_consensus_sign_in_by_pasting_the_address(hub, consensus_site):
    handle, api = hub
    _Consensus.state['loopback_only'] = True                # Consensus refuses the server's own address
    started = api.post('/api/v1/research/consensus/signin', {'origin': 'https://mona.example.org'})
    assert started['paste'] is True
    query = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(started['url']).query).items()}
    _Consensus.state['challenge'] = query['code_challenge']
    api.call('POST', '/api/v1/research/consensus/finish', {'address': 'https://example.org/nothing'}, expect=400)
    pasted = query['redirect_uri'] + '?' + urllib.parse.urlencode({'code': 'CODE-1', 'state': query['state']})
    assert 'stored' in api.post('/api/v1/research/consensus/finish', {'address': pasted})
    assert api.get('/api/v1/research')['consensus']['signed_in'] is True


def test_research_secrets_never_go_to_a_plain_file(tmp_path, monkeypatch):
    from agent_hub.agents.security import CredentialStore
    from agent_hub.engine.vault import Vault
    from agent_hub.research import secrets
    monkeypatch.setattr(CredentialStore, '_volatile', {})
    monkeypatch.setattr(CredentialStore, '__init__', lambda self: setattr(self, 'keyring', None))
    monkeypatch.setattr(CredentialStore, 'vault', None)
    monkeypatch.delenv('MONA_RESEARCH_VAULT', raising=False)             # 0.13.1: the precondition, stated
    where = secrets.put('zotero_api_key', 'K1')
    assert 'restarts' in where, (where, CredentialStore.vault)           # no keyring, no vault: memory only
    vault = Vault(tmp_path / 'engine')
    monkeypatch.setattr(CredentialStore, 'vault', None)
    monkeypatch.setattr(CredentialStore, '_volatile', {})
    monkeypatch.setenv('MONA_RESEARCH_VAULT', str(vault.folder))         # the helper process finds the vault
    # 0.13.3: a long secret: a two-letter one ("K2") turned up by chance in the encrypted file's random text in
    # about 3 % of the runs (it is base64), which made this test fail now and then although nothing leaked
    secret = 'zotero-key-never-in-plain-text-2'
    where = secrets.put('zotero_api_key', secret)
    assert 'encrypted' in where, (where, CredentialStore.vault, sorted(p.name for p in vault.folder.iterdir()))
    got = secrets.get('zotero_api_key')
    assert got == secret and secret.encode() not in (vault.folder / 'vault.enc').read_bytes(), (got, CredentialStore.vault)


# ------------------------------------------------------------------ the page
def test_the_page_has_the_pickers_commands_and_settings_button():
    picker = (WEB / 'js' / 'picker.js').read_text(encoding='utf8')
    chat = (WEB / 'js' / 'chat.js').read_text(encoding='utf8')
    settings = (WEB / 'js' / 'settings.js').read_text(encoding='utf8')
    assert 'providerIcon' in picker and 'marker' not in picker and 'profile-chip' not in picker
    assert 'class EffortPicker' in picker and 'class AgentsPicker' in picker
    app = (WEB / 'js' / 'app.js').read_text(encoding='utf8')
    assert "profile-select" not in chat and 'pageCommand' in chat
    assert 'function settingsButton()' in app and "item('settings'" not in app      # 0.12.1: the gear of every page
    for name in ('sec_zotero', 'sec_consensus', 'page_commands'):
        assert f'async {name}(' in settings
    assert 'sec_pi_router' not in settings


def test_pickers_commands_and_settings_in_the_browser(hub):
    from test_web_ui import _browser
    handle, api = hub
    pw, browser = _browser()
    try:
        ctx = browser.new_context(viewport={'width': 1280, 'height': 800})
        ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
        page = ctx.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(handle.url + '/')
        page.wait_for_selector('.sidebar .brand')
        page.keyboard.press('Control+n')
        page.wait_for_selector('.chat .topbar h1 >> text=New chat')
        assert page.locator('.chat .topbar [aria-label="Settings"]').count() == 1
        # the model picker: no Auto and no profiles, the provider's Mona icon for each entry
        page.click('.composer .model-pill:not(.agents-pill):not(.effort-pill)')
        page.wait_for_selector('.picker-row[data-key="fake"]')
        assert page.locator('.profile-chip').count() == 0 and page.locator('.picker-row[data-key="auto"]').count() == 0
        assert page.locator('.picker-row[data-key="fake"] .picker-mark .prov-icon').count() == 1   # the fish
        page.click('.picker-row[data-key="fake"]')
        # the agents picker: all by default, then one picked
        page.click('.composer .agents-pill')
        page.wait_for_selector('.agents-picker .picker-row[data-agent="reviewer"]')
        page.click('.agents-picker .picker-row[data-agent="reviewer"]')
        page.keyboard.press('Escape')
        assert 'Reviewer' in page.inner_text('.composer .agents-pill')
        # "/" lists the commands, "@" the agents too
        page.click('.composer textarea')
        page.keyboard.type('/re')
        page.wait_for_selector('.command-list .picker-row[data-mention="/research"]')
        page.keyboard.press('Escape')
        page.fill('.composer textarea', '')
        page.keyboard.type('@revi')
        page.wait_for_selector('.mention-pop .picker-row[data-mention="@reviewer"]')
        page.keyboard.press('Escape')
        # Settings › Commands and Settings › Research sources, the Agents page
        page.goto(handle.url + '/#/settings/commands')
        page.wait_for_selector('.commands-table code >> text=/research <question>')
        page.goto(handle.url + '/#/settings/research')
        page.wait_for_selector('text=Use my Zotero library')
        page.wait_for_selector('text=Use Consensus')
        page.goto(handle.url + '/#/agents')
        page.wait_for_selector('.proj-card >> text=Reviewer')
        assert errors == []
    finally:
        browser.close()
        pw.stop()


def test_a_fetch_that_ends_late_keeps_the_live_approval_card(hub):
    """0.12: a chat fetch that started during the first reply ended during the next turn; its older copy replaced
    the approval card that had just arrived (the header said "Waiting for you", no card). Seen on CI."""
    from test_web_ui import _browser
    handle, api = hub
    pw, browser = _browser()
    try:
        ctx = browser.new_context()
        ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
        page = ctx.new_page()
        page.goto(handle.url + '/')
        page.wait_for_selector('.sidebar .brand')
        kept = page.evaluate("""() => import('./js/chat.js').then(({ keepRun }) => {
          const card = { id: 'a1', title: 'Push to GitHub' };
          const state = { runs: { c: { state: 'approval', approvals: [card], partial: '' } }, runSeq: { c: 9 } };
          keepRun(state, 'c', { state: 'running', approvals: [], partial: '', backend: 'fake' }, 5);  // events came in
          const merged = state.runs.c;
          const quiet = { runs: { c: { state: 'running', approvals: [] } }, runSeq: { c: 5 } };
          keepRun(quiet, 'c', { state: 'approval', approvals: [card] }, 5);                           // nothing came in
          return [merged.state, merged.approvals.length, merged.backend, quiet.runs.c.approvals.length];
        })""")
        assert kept == ['approval', 1, 'fake', 1]
    finally:
        browser.close()
        pw.stop()


def test_settings_is_the_gear_of_every_page_and_the_octopus_sits_by_the_microphone(hub):
    """0.12.1: Settings only in the top-right corner (no second entry in the sidebar); full access in the message box."""
    from test_web_ui import _browser
    handle, api = hub
    pw, browser = _browser()
    try:
        ctx = browser.new_context(viewport={'width': 1280, 'height': 800})
        ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
        page = ctx.new_page()
        page.goto(handle.url + '/')
        page.wait_for_selector('.sidebar .brand')
        assert page.locator('.sidebar .nav-item >> text=Settings').count() == 0
        for view in ('chat', 'calendar', 'todo', 'notes', 'mail', 'paper'):
            page.goto(handle.url + '/#/' + view)
            page.wait_for_selector('.settings-btn')
            assert page.locator('.settings-btn').count() == 1, view
        page.click('.settings-btn')
        page.wait_for_selector('.settings-nav')
        assert page.locator('.settings-btn').count() == 0                  # not on the settings page itself
        page.goto(handle.url + '/#/chat')
        page.keyboard.press('Control+n')
        # 0.32.2 (asked by the user): the paw is always in the message bar (no longer in "+"), no banner when it is on
        page.wait_for_selector('.chat .topbar h1 >> text=New chat')
        page.wait_for_selector('.composer-bar .composer-plus')
        assert page.locator('.chat .topbar .full-access').count() == 0
        assert page.locator('.composer-bar .full-access').is_visible()
        page.click('.composer-bar .composer-plus')
        assert page.locator('.menu-item >> text=Full access').count() == 0
        page.keyboard.press('Escape')
        page.click('.composer-bar .full-access')
        page.click('.dialog button >> text=Turn on')
        api.wait(lambda: api.get('/api/v1/settings')['full_access'] is True)
        page.wait_for_selector('.composer-bar .full-access.on')
        assert page.locator('.banner').count() == 0
        bg = page.eval_on_selector('.composer-bar .full-access.on', 'e => getComputedStyle(e).backgroundColor')
        assert bg in ('rgba(0, 0, 0, 0)', 'transparent'), bg           # only the paw itself is filled
        fill = page.eval_on_selector('.composer-bar .full-access.on svg path', 'e => getComputedStyle(e).fill')
        assert fill not in ('none', ''), fill
    finally:
        browser.close()
        pw.stop()


def test_inside_a_host_mona_follows_the_host_theme_unless_told_otherwise(hub):
    """0.12.1: the app and the host share one settings file: a theme picked in the app must not override the host."""
    from test_web_ui import _browser
    handle, api = hub
    pw, browser = _browser()
    try:
        ctx = browser.new_context()
        ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
        page = ctx.new_page()
        page.goto(handle.url + '/')
        page.wait_for_selector('.sidebar .brand')
        got = page.evaluate("""() => import('./js/themes.js').then(({ themeChoice }) => [
          themeChoice({ theme_name: 'mona-night' }, false),
          themeChoice({ theme_name: 'mona-night' }, true),
          themeChoice({ theme_name: 'mona-night', host_theme: 'follow' }, true),
          themeChoice({ theme_name: 'mona-night', host_theme: 'own' }, true)])""")
        assert got == ['mona-night', '', '', 'mona-night']
    finally:
        browser.close()
        pw.stop()
    from agent_hub import settings
    assert settings.DEFAULTS['host_theme'] == 'follow'
