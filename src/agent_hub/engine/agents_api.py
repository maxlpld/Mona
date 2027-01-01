"""Routes of the specialist agents (0.24), mixed into ``engine.api.Api``. Documented in docs/API.md.

GET    /api/v1/agents                     every agent (built in first), without their instructions
GET    /api/v1/agents/{id}                one agent with its instructions
POST   /api/v1/agents                     {name, mark, description, instructions} → a new agent
PUT    /api/v1/agents/{id}                change an agent (a built-in one keeps the original for Reset)
DELETE /api/v1/agents/{id}                delete yours, or reset a built-in one
POST   /api/v1/agents/import?name=…       a file as the body (.md, .txt, .json, .zip)
POST   /api/v1/agents/import              {url} a GitHub link to one file or a folder, or {text, name} pasted text
GET    /api/v1/agents/{id}/file           the agent as a Markdown file (to share)
"""
from __future__ import annotations

import json
import re
from urllib.parse import quote
from urllib.request import Request, urlopen

GITHUB = re.compile(r'^https://github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:/(blob|tree)/([^/]+)(?:/(.*?))?)?/?$')
RAW = re.compile(r'^https://raw\.githubusercontent\.com/')
GIST = re.compile(r'^https://gist\.github(?:usercontent)?\.com/')
MAX_FILES = 60
MAX_BYTES = 400_000


def _get(url: str, accept: str = '') -> bytes:
    req = Request(url, headers={'User-Agent': 'Mona (agent import)', **({'Accept': accept} if accept else {})})
    from .. import privacy
    privacy.record_url('Agent import', url, 'read the agent you linked')
    with urlopen(req, timeout=20) as r:                      # noqa: S310 (https only, checked by the caller)
        return r.read(MAX_BYTES + 1)[:MAX_BYTES + 1]


def fetch_agent_files(url: str) -> list[tuple[str, str]]:
    """The agent files behind a link: one Markdown/text/JSON file, or every such file of a GitHub folder (an
    ``agents`` or ``.claude/agents`` folder of a repository is found by itself)."""
    url = str(url or '').strip()
    if not url.startswith('https://'):
        raise ValueError('give an https:// link (a GitHub file or folder)')
    if RAW.match(url) or GIST.match(url) or re.search(r'\.(md|markdown|txt|json)(\?.*)?$', url, re.I) and 'github.com' not in url:
        data = _get(url)
        if len(data) > MAX_BYTES:
            raise ValueError('this file is too large for an agent')
        return [(url.rsplit('/', 1)[-1].split('?')[0] or 'agent.md', data.decode('utf8', 'replace'))]
    m = GITHUB.match(url)
    if not m:
        raise ValueError('this link is not a GitHub file or folder')
    owner, repo, kind, ref, path = m.groups()
    if kind == 'blob':
        raw = f'https://raw.githubusercontent.com/{owner}/{repo}/{quote(ref)}/{quote(path or "")}'
        return [(path.rsplit('/', 1)[-1], _get(raw).decode('utf8', 'replace'))]

    def listing(folder: str) -> list[dict]:
        api = f'https://api.github.com/repos/{owner}/{repo}/contents/{quote(folder)}' + (f'?ref={quote(ref)}' if ref else '')
        data = json.loads(_get(api, 'application/vnd.github+json').decode('utf8'))
        return data if isinstance(data, list) else []

    folder = path or ''
    entries = listing(folder)
    if not path:                                  # a whole repository: its agents folder, when there is one
        names = {e.get('name'): e for e in entries}
        for candidate in ('agents', '.claude'):
            if candidate in names and names[candidate].get('type') == 'dir':
                sub = listing(candidate)
                if candidate == '.claude':
                    if any(e.get('name') == 'agents' for e in sub):
                        sub = listing('.claude/agents')
                    else:
                        continue
                entries = sub
                break
    files = []
    for e in entries:
        name = str(e.get('name') or '')
        if e.get('type') != 'file' or not re.search(r'\.(md|markdown|txt|json)$', name, re.I):
            continue
        if name.lower() in ('readme.md', 'license.md', 'changelog.md', 'contributing.md', 'code_of_conduct.md'):
            continue
        if int(e.get('size') or 0) > MAX_BYTES or not e.get('download_url'):
            continue
        files.append((name, _get(e['download_url']).decode('utf8', 'replace')))
        if len(files) >= MAX_FILES:
            break
    if not files:
        raise ValueError('no agent file (.md) was found at this link')
    return files


class AgentsRoutes:
    def agents_routes(self, r):
        b = '/api/v1/agents'
        a = lambda: self.engine.agents             # noqa: E731
        r('GET', b, lambda q: {'agents': self.call(lambda: a().all()),
                               'marks': list(__import__('agent_hub.specialists', fromlist=['MARKS']).MARKS)})
        r('POST', b + '/import', self.agents_import)
        r('POST', b, lambda q: self._agents_changed(self.call(lambda: a().save('', q.body or {}))))
        r('GET', b + '/{id}/file', self.agents_file)
        r('GET', b + '/{id}', self.agents_get)
        r('PUT', b + '/{id}', lambda q: self._agents_changed(self.call(lambda: a().save(q.params['id'], q.body or {}))))
        r('DELETE', b + '/{id}', lambda q: self._agents_changed(self.call(lambda: a().remove(q.params['id']))))

    def _agents_changed(self, result):
        try:
            self.engine.events.publish('agents.changed')
        except Exception:
            pass
        return result

    def agents_get(self, q):
        agent = self.call(lambda: self.engine.agents.get(q.params['id']))
        if agent is None:
            raise KeyError('no such agent')
        return agent

    def agents_file(self, q):
        from ..specialists import render
        agent = self.agents_get(q)
        return 200, render(agent).encode('utf8'), 'text/markdown; charset=utf-8'

    def agents_import(self, q):
        body = q.body if isinstance(q.body, dict) else {}
        if body.get('_raw') is not None:
            data = body['_raw']
            name = q.q('name', 'agent.md')
            result = self.call(lambda: self.engine.agents.import_bytes(data, name))
        elif str(body.get('url') or '').strip():
            files = fetch_agent_files(str(body['url']))           # outside the engine loop: network
            result = self.call(lambda: self.engine.agents.import_texts(files))
        elif str(body.get('text') or '').strip():
            text, name = str(body['text']), str(body.get('name') or 'agent.md')
            if not name.lower().endswith(('.md', '.txt', '.json')):
                name += '.md'
            result = self.call(lambda: self.engine.agents.import_texts([(name, text)]))
        else:
            raise ValueError('choose a file, paste a GitHub link or paste the instructions')
        result['imported'] = [{k: v for k, v in x.items() if k != 'instructions'} for x in result['imported']]
        return self._agents_changed(result)
