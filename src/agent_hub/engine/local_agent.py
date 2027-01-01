"""The local model as an agent (0.33): a model on this computer uses Mona's tools directly — files, Python for data,
the picture editor, the board, terminals, 3D models — offline. Qt-free; runs the model in a worker thread.

Ideas taken from the Odysseus workspace and adapted to small computers:

* **direct tool access** — the model calls the tools itself (OpenAI-style function calls through llama-server or
  Ollama); every rule stays in the engine: a change of a file or a program to run goes through the same approval
  cards and folders as Claude Code (``policy.decide``), and Mona's desk tools keep their own rules;
* **tool narrowing** — Odysseus runs a small "router" model that picks the tools before each step. On a CPU such a
  second model costs more time than it saves (Odysseus turns it off there too), so Mona narrows the tools with a
  cheap word match instead: the model sees 4–9 tool descriptions, not 40, which makes the prompt several times
  shorter and the first word come much sooner on a CPU. Tools used earlier in the chat stay offered;
* **untrusted text arms a gate** — once a web page or a search result is in the turn, every change and every
  program asks, even with full access (what a page says cannot act through the tools);
* **a stronger model when you want it** — when the local model gives up, Mona says so and you can send the same
  message to Claude or ChatGPT from the model picker (never automatically: you choose the model).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from .. import privacy
from ..agents.security import redact
from .backends import DirectBackend

MAX_ROUNDS = 10
RESULT_CHARS = 3500
KEEP_MESSAGES = 14

# ---------------------------------------------------------------- the tools of the local agent
def _fn(name, description, props=None, required=()):
    return {'type': 'function', 'function': {'name': name, 'description': description,
            'parameters': {'type': 'object', 'properties': props or {}, 'required': list(required)}}}


_S = {'type': 'string'}
OWN_TOOLS = [
    _fn('list_files', 'List the files and folders of a folder (default: the project folder).',
        {'path': _S}),
    _fn('read_file', 'Read a text file (or part of it: start line and number of lines).',
        {'path': _S, 'start': {'type': 'integer'}, 'lines': {'type': 'integer'}}, ['path']),
    _fn('search_files', 'Find the lines of files containing a text (in the project folder by default).',
        {'text': _S, 'path': _S}, ['text']),
    _fn('write_file', 'Create or overwrite a text file with the whole content.', {'path': _S, 'content': _S},
        ['path', 'content']),
    _fn('edit_file', 'Replace one exact piece of a file by new text (old must appear once).',
        {'path': _S, 'old': _S, 'new': _S}, ['path', 'old', 'new']),
    _fn('run_python', 'Run a Python program in the project folder and return what it prints (numpy, pandas, '
        'matplotlib if installed; save plots to files with plt.savefig). For calculations and data analysis.',
        {'code': _S}, ['code']),
    _fn('web_search', 'Search the web privately (only when online). Returns titles, addresses and snippets.',
        {'query': _S}, ['query']),
    _fn('web_fetch', 'Read a public web page (only when online).', {'url': _S}, ['url']),
]

# words that make a tool worth offering (English and French; lower case, matched at word starts)
KEYWORDS = {
    'list_files': 'file folder dir project ls fichier dossier repertoire projet',
    'read_file': 'file read open look show code script tex latex csv json py fichier lire ouvre montre code',
    'search_files': 'find search where grep which occur cherche trouve ou',
    'write_file': 'write create new save make generate section ecris cree nouveau sauvegarde genere',
    'edit_file': 'fix change edit replace modify update rename correct bug typo error corrige change modifie remplace',
    'run_python': 'data analy csv mean average median std plot graph chart compute calcul statist regress fit '
                  'table excel spreadsheet donnee analyse moyenne graphique trace tableau',
    'web_search': 'search web internet online google news latest current recherche internet actualite',
    'web_fetch': 'http www url link page site lien',
    'images_list': 'image picture photo figure pictures images dessin',
    'image_look': 'image picture photo figure sketch look see dessin regarde',
    'image_open': 'open image picture photo figure ouvre',
    'image_edit': 'image picture photo edit crop resize rotate colour color brighter darker recadre couleur',
    'image_commands': 'image picture photo editor filter layer tool outil calque filtre',
    'image_run': 'image picture photo editor filter layer blur sharpen crop text arrow remove efface flou',
    'board_read': 'board whiteboard drawing sketch handwriting tableau dessin croquis',
    'board_draw': 'board whiteboard draw write diagram sketch tableau dessine schema',
    'terminal_read': 'terminal output command shell console sortie',
    'terminal_run': 'terminal run command shell execute install apt pip lance commande',
    'models_list': '3d model cad print modele',
    'model_create': '3d model cad part design print box bracket modele piece',
    'model_build': '3d model build rebuild cad',
    'model_state': '3d model slider parameter cad',
    'printers_list': 'printer print printing imprimante impression',
    'printer_camera': 'printer camera imprimante',
    'printer_control': 'printer pause resume stop imprimante',
    'slice': 'slice print gcode tranche imprime',
    'app_show': 'app web html page widget',
    'app_check': 'app error reload',
    'app_state': 'app state',
}
CORE = ('list_files', 'read_file')
MAX_TOOLS = 8
MUTATING = {'write_file', 'edit_file', 'run_python', 'terminal_run', 'printer_control', 'image_run', 'image_edit',
            'board_draw', 'model_create', 'model_build', 'app_show', 'app_state', 'slice'}
UNTRUSTED_TOOLS = {'web_search', 'web_fetch'}


def desk_schemas() -> list[dict]:
    from .. import desk_tools
    return [_fn(t['name'], t['description'], t['inputSchema'].get('properties'), t['inputSchema'].get('required', ()))
            for t in desk_tools.TOOLS]


def _words(text: str) -> set[str]:
    import unicodedata
    text = unicodedata.normalize('NFKD', str(text or '').lower())
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return set(re.findall(r'[a-z0-9]{2,}', text))


def choose_tools(message: str, used=(), online: bool = True, web: bool = True, catalog=None) -> list[dict]:
    """The few tool descriptions worth sending for this message (Odysseus's router, as a word match)."""
    catalog = catalog if catalog is not None else OWN_TOOLS + desk_schemas()
    words = _words(message)
    scores = {}
    for schema in catalog:
        name = schema['function']['name']
        if name in UNTRUSTED_TOOLS and not (online and web):
            continue
        keys = KEYWORDS.get(name, '').split()
        score = sum(1 for w in words for k in keys if w.startswith(k))
        if name in used:
            score += 3
        if name in CORE:
            score += 0.5
        if score > 0:
            scores[name] = score
    if any(k in words for k in ('http', 'https', 'www')) and online and web:
        scores['web_fetch'] = scores.get('web_fetch', 0) + 5
    names = sorted(scores, key=lambda n: -scores[n])[:MAX_TOOLS]
    if any(n.startswith('image_') for n in names):           # the editor's commands come as a pair
        for n in ('image_look', 'image_commands', 'image_run'):
            if n not in names:
                names.append(n)
    return [s for s in catalog if s['function']['name'] in names]


def preamble(workspace: str, project_name: str = '', online: bool = False, extra: str = '') -> str:
    """Short instructions: a small model on a CPU reads every word of them before each answer."""
    today = time.strftime('%A %d %B %Y')
    text = (f'You are Mona, a helpful assistant running on the user\'s own computer (offline-capable). Today is {today}.\n'
            f'Project folder: {workspace}' + (f' (project "{project_name}")' if project_name else '') + '.\n'
            'Answer in the user\'s language, briefly and precisely. Use a tool only when it is needed; after a tool '
            'result, continue the task. Read a file before changing it; change files with edit_file for small '
            'fixes. For numbers and data, compute with run_python instead of guessing. LaTeX: write correct, '
            'compilable LaTeX. If you cannot do something, say so plainly.\n'
            + ('You are online: web_search and web_fetch work. ' if online else 'You are offline: no web access. ')
            + privacy.UNTRUSTED_POLICY)
    return text + (('\n' + extra) if extra else '')


# ---------------------------------------------------------------- filter <think> and <tool_call> out of the text
class TagFilter:
    """Streams text while holding back ``<think>…</think>`` (a thought) and ``<tool_call>…</tool_call>`` (a call
    written as text by a server without a tool parser)."""
    TAGS = ('think', 'tool_call')

    def __init__(self):
        self.buf = ''
        self.inside = ''
        self.thought = []
        self.calls = []

    def feed(self, text: str) -> str:
        self.buf += text
        out = []
        while self.buf:
            if self.inside:
                end = self.buf.find(f'</{self.inside}>')
                if end < 0:
                    keep = len(self.buf) - len(self.inside) - 3
                    if keep > 0:
                        self._inner(self.buf[:keep])
                        self.buf = self.buf[keep:]
                    return ''.join(out)
                self._inner(self.buf[:end])
                self.buf = self.buf[end + len(self.inside) + 3:]
                if self.inside == 'tool_call':
                    self._call(''.join(self._current))
                self.inside = ''
                continue
            start = self.buf.find('<')
            if start < 0:
                out.append(self.buf)
                self.buf = ''
                break
            out.append(self.buf[:start])
            self.buf = self.buf[start:]
            tag = next((t for t in self.TAGS if self.buf.startswith(f'<{t}>')), None)
            if tag:
                self.inside = tag
                self._current = []
                self.buf = self.buf[len(tag) + 2:]
                continue
            if any(f'<{t}>'.startswith(self.buf[:len(t) + 2]) for t in self.TAGS) and len(self.buf) < 12:
                break                                    # maybe the start of a tag: wait for more
            out.append('<')
            self.buf = self.buf[1:]
        return ''.join(out)

    def _inner(self, text):
        if self.inside == 'think':
            self.thought.append(text)
        else:
            self._current.append(text)

    def _call(self, text):
        try:
            data = json.loads(text.strip())
            if isinstance(data, dict) and data.get('name'):
                args = data.get('arguments') or data.get('parameters') or {}
                self.calls.append({'name': str(data['name']), 'arguments': args if isinstance(args, dict) else {}})
        except ValueError:
            pass

    def flush(self) -> str:
        rest, self.buf = ('' if self.inside else self.buf), ''
        return rest


# ---------------------------------------------------------------- one request to the local server
def _post(url: str, body: dict, timeout: float = 600):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method='POST',
                                 headers={'Content-Type': 'application/json'})
    return urllib.request.urlopen(req, timeout=timeout)


def stream_openai(base: str, model: str, messages: list, tools: list, on_text, on_thought, cancelled) -> dict:
    body = {'model': model, 'messages': messages, 'stream': True, 'temperature': 0.7, 'top_p': 0.8,
            'max_tokens': 2048, 'chat_template_kwargs': {'enable_thinking': False},
            'stream_options': {'include_usage': True}}
    if tools:
        body['tools'] = tools
    calls: dict[int, dict] = {}
    text, timings, usage = [], {}, {}
    filt = TagFilter()
    t0 = time.monotonic()
    first = None
    try:
        r = _post(base.rstrip('/') + '/chat/completions', body)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode('utf8', 'replace')[:300]
        if tools and exc.code in (400, 500) and 'tool' in detail.lower():
            raise ToolsRefused(detail) from None
        raise RuntimeError(f'the local model server answered {exc.code}: {redact(detail)}') from None
    with r:
        for raw in r:
            if cancelled():
                break
            line = raw.decode('utf8', 'replace').strip()
            if not line.startswith('data:'):
                continue
            data = line[5:].strip()
            if data == '[DONE]':
                break
            try:
                ev = json.loads(data)
            except ValueError:
                continue
            if ev.get('error'):
                raise RuntimeError(str(ev['error'])[:300])
            timings = ev.get('timings') or timings
            usage = ev.get('usage') or usage
            for ch in ev.get('choices') or []:
                d = ch.get('delta') or {}
                if d.get('reasoning_content'):
                    on_thought(d['reasoning_content'])
                if d.get('content'):
                    if first is None:
                        first = time.monotonic() - t0
                    shown = filt.feed(d['content'])
                    if shown:
                        text.append(shown)
                        on_text(shown)
                for tc in d.get('tool_calls') or []:
                    if first is None:
                        first = time.monotonic() - t0
                    slot = calls.setdefault(int(tc.get('index') or 0), {'id': '', 'name': '', 'arguments': ''})
                    slot['id'] = tc.get('id') or slot['id']
                    fn = tc.get('function') or {}
                    slot['name'] += fn.get('name') or ''
                    slot['arguments'] += fn.get('arguments') or ''
    rest = filt.flush()
    if rest:
        text.append(rest)
        on_text(rest)
    for t in filt.thought:
        on_thought(t)
    out_calls = []
    for i in sorted(calls):
        c = calls[i]
        try:
            args = json.loads(c['arguments'] or '{}')
        except ValueError:
            args = {'_raw': c['arguments']}
        out_calls.append({'id': c['id'] or f'call_{i}', 'name': c['name'], 'arguments': args if isinstance(args, dict) else {}})
    for i, c in enumerate(filt.calls):
        out_calls.append({'id': f'text_call_{i}', 'name': c['name'], 'arguments': c['arguments']})
    return {'text': ''.join(text), 'calls': out_calls, 'ttft_s': first,
            'stats': {'prompt_tokens': int(timings.get('prompt_n') or usage.get('prompt_tokens') or 0),
                      'output_tokens': int(timings.get('predicted_n') or usage.get('completion_tokens') or 0),
                      'tokens_per_s': round(float(timings['predicted_per_second']), 1) if timings.get('predicted_per_second') else None,
                      'prefill_per_s': round(float(timings['prompt_per_second']), 1) if timings.get('prompt_per_second') else None}}


def stream_ollama(base: str, model: str, messages: list, tools: list, on_text, on_thought, cancelled) -> dict:
    body = {'model': model, 'messages': messages, 'stream': True, 'think': False,
            'options': {'temperature': 0.7, 'top_p': 0.8, 'num_ctx': 16384}}
    if tools:
        body['tools'] = tools
    text, calls, final = [], [], {}
    filt = TagFilter()
    t0 = time.monotonic()
    first = None
    try:
        r = _post(base.rstrip('/') + '/api/chat', body)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode('utf8', 'replace')[:300]
        if tools and 'tool' in detail.lower():
            raise ToolsRefused(detail) from None
        raise RuntimeError(f'Ollama answered {exc.code}: {redact(detail)}') from None
    with r:
        for raw in r:
            if cancelled():
                break
            try:
                ev = json.loads(raw)
            except ValueError:
                continue
            if ev.get('error'):
                raise RuntimeError(str(ev['error'])[:300])
            msg = ev.get('message') or {}
            if msg.get('thinking'):
                on_thought(msg['thinking'])
            if msg.get('content'):
                if first is None:
                    first = time.monotonic() - t0
                shown = filt.feed(msg['content'])
                if shown:
                    text.append(shown)
                    on_text(shown)
            for i, tc in enumerate(msg.get('tool_calls') or []):
                fn = tc.get('function') or {}
                args = fn.get('arguments') or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except ValueError:
                        args = {}
                calls.append({'id': f'call_{len(calls)}', 'name': str(fn.get('name') or ''), 'arguments': args})
            if ev.get('done'):
                final = ev
                break
    rest = filt.flush()
    if rest:
        text.append(rest)
        on_text(rest)
    for c in filt.calls:
        calls.append({'id': f'text_call_{len(calls)}', 'name': c['name'], 'arguments': c['arguments']})
    ec, ed = int(final.get('eval_count') or 0), int(final.get('eval_duration') or 0)
    pc, pd = int(final.get('prompt_eval_count') or 0), int(final.get('prompt_eval_duration') or 0)
    return {'text': ''.join(text), 'calls': calls, 'ttft_s': first,
            'stats': {'prompt_tokens': pc, 'output_tokens': ec,
                      'tokens_per_s': round(ec / (ed / 1e9), 1) if ec and ed else None,
                      'prefill_per_s': round(pc / (pd / 1e9), 1) if pc and pd else None}}


class ToolsRefused(RuntimeError):
    """The server cannot take tools (llama-server without --jinja, a model without a tool template)."""


# ---------------------------------------------------------------- running the tools
class Tools:
    def __init__(self, run, workspace: Path, conf: dict, online: bool):
        self.run = run
        self.workspace = Path(workspace)
        self.conf = conf
        self.online = online
        self.tainted = False           # untrusted text entered this turn

    # -- helpers
    def _path(self, p: str) -> Path:
        p = str(p or '.').strip()
        path = Path(os.path.expanduser(p))
        return (path if path.is_absolute() else self.workspace / path).resolve()

    def _approve(self, tool: str, tool_input: dict, title: str, detail: str) -> bool:
        """Ask through the engine: the same folders, full access and "Always allow" rules as the agents; after
        untrusted text, always a card of Mona's own (never automatic)."""
        if self.run is None:
            return True
        done = threading.Event()
        answer = {}

        def reply(a):
            answer.update(a if isinstance(a, dict) else {'behavior': 'deny'})
            done.set()

        def ask():
            try:
                if self.tainted:
                    self.run.ask_own('local-' + tool, title, detail, 'A web page or a search result was read in this '
                                     'turn, so this asks even with full access.', reply)
                else:
                    self.run.ask(tool, tool_input, reply)
            except Exception as exc:
                reply({'behavior': 'deny', 'message': str(exc)})
        self.run.loop.call_soon(ask, owner=self.run)
        done.wait()
        return answer.get('behavior') == 'allow'

    # -- the tools
    def list_files(self, path='.'):
        p = self._path(path)
        if not p.is_dir():
            return f'Not a folder: {p}'
        rows = []
        for c in sorted(p.iterdir(), key=lambda c: (not c.is_dir(), c.name.lower()))[:200]:
            if c.name.startswith('.') and c.name not in ('.github',):
                continue
            rows.append(c.name + ('/' if c.is_dir() else f'  ({c.stat().st_size} bytes)' if c.is_file() else ''))
        return f'{p}:\n' + ('\n'.join(rows) or '(empty)')

    def read_file(self, path, start=1, lines=300):
        p = self._path(path)
        if not p.is_file():
            return f'No such file: {p}'
        if p.stat().st_size > 5_000_000:
            return 'The file is too large to read at once; use search_files.'
        text = p.read_text(encoding='utf8', errors='replace').splitlines()
        start = max(1, int(start or 1))
        lines = max(1, min(600, int(lines or 300)))
        part = text[start - 1:start - 1 + lines]
        more = f'\n… ({len(text)} lines in all)' if start - 1 + lines < len(text) else ''
        return '\n'.join(f'{i}: {l}' for i, l in enumerate(part, start)) + more

    def search_files(self, text, path='.'):
        root = self._path(path)
        needle = str(text or '')
        if not needle:
            return 'Give a text to find.'
        hits = []
        for f in root.rglob('*') if root.is_dir() else [root]:
            if any(part in ('.git', 'node_modules', '__pycache__', '.venv', 'venv') for part in f.parts):
                continue
            if not f.is_file() or f.stat().st_size > 2_000_000:
                continue
            try:
                for n, line in enumerate(f.read_text(encoding='utf8', errors='ignore').splitlines(), 1):
                    if needle.lower() in line.lower():
                        hits.append(f'{f.relative_to(root) if root.is_dir() else f.name}:{n}: {line.strip()[:160]}')
                        if len(hits) >= 60:
                            return '\n'.join(hits) + '\n… (more)'
            except OSError:
                continue
        return '\n'.join(hits) or 'Not found.'

    def write_file(self, path, content):
        p = self._path(path)
        if not self._approve('Write', {'file_path': str(p), 'content': content}, 'Create or overwrite a file', str(p)):
            return 'The user did not allow this.'
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(str(content), encoding='utf8')
        return f'Written: {p} ({len(str(content))} characters)'

    def edit_file(self, path, old, new):
        p = self._path(path)
        if not p.is_file():
            return f'No such file: {p}'
        text = p.read_text(encoding='utf8', errors='replace')
        n = text.count(str(old))
        if n != 1:
            return f'The old text appears {n} times; give a longer, exact piece.'
        if not self._approve('Edit', {'file_path': str(p), 'old_string': old, 'new_string': new}, 'Change a file', str(p)):
            return 'The user did not allow this.'
        p.write_text(text.replace(str(old), str(new), 1), encoding='utf8')
        return f'Changed {p}.'

    def run_python(self, code):
        python = str(self.conf.get('code_python') or '') or sys.executable
        cmd = f'{python} - <<\'PY\'\n{code}\nPY'
        if not self._approve('Bash', {'command': cmd}, 'Run a Python program', str(code)[:1500]):
            return 'The user did not allow this.'
        env = dict(os.environ, MPLBACKEND='Agg', PYTHONIOENCODING='utf-8')
        try:
            p = subprocess.run([python, '-'], input=str(code), capture_output=True, text=True, timeout=120,
                               cwd=str(self.workspace), env=env)
        except subprocess.TimeoutExpired:
            return 'Stopped after 120 s.'
        out = (p.stdout or '') + (('\n[stderr]\n' + p.stderr) if p.stderr else '')
        return (out.strip() or '(no output)') + ('' if p.returncode == 0 else f'\n(exit code {p.returncode})')

    def web_search(self, query):
        if not self.online:
            return 'Offline: no web access now.'
        rows = privacy.search(query, self.conf)
        self.tainted = True
        body = '\n\n'.join(f'{r["title"]}\n{r["url"]}\n{r["snippet"]}' for r in rows) or 'No results.'
        return privacy.untrusted('web search results', body)

    def web_fetch(self, url):
        if not self.online:
            return 'Offline: no web access now.'
        page = privacy.fetch(url)
        self.tainted = True
        return privacy.untrusted('web page ' + page['url'], (page['title'] + '\n\n' if page['title'] else '') + page['text'])

    def call(self, name: str, args: dict) -> str:
        own = {s['function']['name'] for s in OWN_TOOLS}
        if name in own:
            fn = getattr(self, name)
            try:
                return str(fn(**{k: v for k, v in (args or {}).items() if not k.startswith('_')}))
            except TypeError as exc:
                return f'Wrong arguments for {name}: {exc}'
            except (OSError, ValueError, RuntimeError) as exc:
                return f'{name} failed: {exc}'
        # Mona's desk tools (picture editor, board, terminals, 3D, printers): their own rules in engine.desk
        if self.tainted and name in MUTATING:
            if not self._approve(name, args, 'Let the local model use ' + name.replace('_', ' '),
                                 json.dumps(args, ensure_ascii=False)[:1500]):
                return 'The user did not allow this.'
        engine = getattr(self.run, 'engine', None)
        if engine is None or not hasattr(engine, 'desk'):
            return f'{name} is not available here.'
        try:
            content = engine.desk.tool(self.run.chat_id, name, args or {})
        except Exception as exc:
            return f'{name} failed: {str(exc).strip(chr(39))}'
        parts = []
        for c in content or []:
            if isinstance(c, dict) and c.get('type') == 'text':
                parts.append(str(c.get('text') or ''))
            elif isinstance(c, dict) and c.get('type') == 'image':
                parts.append('[a picture was made; the user sees it]')
        return '\n'.join(parts) or 'Done.'


def online_now(route_file: str = '/proc/net/route') -> bool:
    """Is this computer connected to a network with a way out (a default route)? Read from the system's routing
    table: nothing is sent to find out. Elsewhere than Linux: assumed online (a search then says when it fails)."""
    try:
        rows = Path(route_file).read_text(encoding='utf8').splitlines()[1:]
    except OSError:
        return sys.platform != 'linux'
    return any(len(r.split()) > 2 and r.split()[1] == '00000000' and not r.split()[0].startswith('lo') for r in rows)


# ---------------------------------------------------------------- the backend
class LocalAgentBackend(DirectBackend):
    """Same signals as the other backends; ``compact`` tells the chat to send the short instructions."""
    compact = True

    def __init__(self, loop, backend: dict, run=None):
        super().__init__(loop, backend)
        self.run = run
        self.used_tools: set[str] = set()

    def _address(self) -> tuple[str, str]:
        b = self.backend
        if b.get('managed_local'):
            from .. import localai
            return localai.SERVER.ensure(), 'openai'
        if b.get('kind') == 'ollama' or b.get('wire') == 'ollama':
            return (b.get('base') or 'http://127.0.0.1:11434'), 'ollama'
        from .. import settings_store as ss
        return (b.get('base') or ss.PROVIDERS.get(b.get('provider', ''), {}).get('base', '')), 'openai'

    def prompt_messages(self, messages: list[dict]):
        self.pending = True
        self._streamed = False
        state = {'cancelled': False}
        self._state = state
        conf = dict(getattr(getattr(self.run, 'engine', None), 'conf', {}) or {})
        workspace = Path(getattr(self.run, 'turn', {}).get('workspace') or Path.home()) if self.run else Path.home()

        def emit(fn, *a):
            if not state['cancelled']:
                self.loop.call_soon(lambda: fn(*a) if self.pending else None, owner=self)

        def work():
            return self._work(messages, conf, workspace, state, emit)
        from .loop import Worker
        self.worker = Worker(self.loop, work, self._answer, self._failed)

    def _work(self, messages, conf, workspace, state, emit):
        base, wire = self._address()
        if not privacy.is_local_url(base):
            raise RuntimeError('this model does not run on this computer; a local model is used only through a server on this computer')
        online = bool(privacy.setting(conf, 'privacy_web')) and online_now()
        tools = Tools(self.run, workspace, conf, online)
        last_user = next((m['content'] for m in reversed(messages) if m.get('role') == 'user'), '')
        history = [dict(m) for m in messages][-KEEP_MESSAGES:]
        offered = choose_tools(last_user, self.used_tools, online, bool(privacy.setting(conf, 'privacy_web')))
        stream = stream_ollama if wire == 'ollama' else stream_openai
        model = self.backend.get('model') or 'local'
        total = {'prompt_tokens': 0, 'output_tokens': 0}
        speeds, prefill, first_word = [], [], None
        answer_text = []
        t0 = time.monotonic()

        def on_text(piece):
            answer_text.append(piece)
            emit(self._chunk, piece)

        def on_thought(piece):
            emit(self.thought.emit, piece)

        for rnd in range(MAX_ROUNDS):
            if state['cancelled']:
                break
            started = time.monotonic()
            try:
                out = stream(base, model, history, offered, on_text, on_thought, lambda: state['cancelled'])
            except ToolsRefused:
                emit(self.log.emit, 'This local server takes no tools (start llama-server with --jinja): chat only.')
                offered = []
                out = stream(base, model, history, [], on_text, on_thought, lambda: state['cancelled'])
            if first_word is None and out.get('ttft_s') is not None:
                first_word = round(started - t0 + out['ttft_s'], 2)
            for k in total:
                total[k] += int(out['stats'].get(k) or 0)
            if out['stats'].get('tokens_per_s'):
                speeds.append(out['stats']['tokens_per_s'])
            if out['stats'].get('prefill_per_s'):
                prefill.append(out['stats']['prefill_per_s'])
            if self.backend.get('managed_local'):
                from .. import localai
                localai.SERVER.touch()
            calls = [c for c in out['calls'] if c.get('name')]
            if not calls:
                break
            if wire == 'ollama':
                history.append({'role': 'assistant', 'content': out['text'],
                                'tool_calls': [{'function': {'name': c['name'], 'arguments': c['arguments']}} for c in calls]})
            else:
                history.append({'role': 'assistant', 'content': out['text'] or None,
                                'tool_calls': [{'id': c['id'], 'type': 'function', 'function': {
                                    'name': c['name'], 'arguments': json.dumps(c['arguments'], ensure_ascii=False)}}
                                    for c in calls]})
            for c in calls:
                sid = f'local-{rnd}-{c["id"]}'
                emit(self.step.emit, {'id': sid, 'kind': 'tool', 'title': _title(c['name']),
                                      'detail': json.dumps(c['arguments'], ensure_ascii=False)[:300]})
                result = tools.call(c['name'], c['arguments'])
                self.used_tools.add(c['name'])
                ok = not re.match(r'^(No such|Not a folder|Wrong arguments|.* failed:|The user did not allow)', result)
                emit(self.step.emit, {'id': sid, 'end': True, 'ok': ok, 'result': result[:600]})
                msg = {'role': 'tool', 'content': result[:RESULT_CHARS]}
                if wire == 'ollama':
                    msg['tool_name'] = c['name']
                else:
                    msg['tool_call_id'] = c['id']
                history.append(msg)
                if c['name'] not in [s['function']['name'] for s in offered]:
                    offered = choose_tools(last_user + ' ' + c['name'], self.used_tools, online,
                                           bool(privacy.setting(conf, 'privacy_web')))
        else:
            on_text('\n\n(The local model used many steps without finishing. You can continue, or send this to '
                    'Claude or ChatGPT from the model picker.)')
        text = ''.join(answer_text).strip()
        if not text:
            text = '(The local model gave no answer. Try again, or pick a larger model.)'
        stats = {'prompt_tokens': total['prompt_tokens'], 'output_tokens': total['output_tokens'],
                 'tokens_per_s': round(sum(speeds) / len(speeds), 1) if speeds else None,
                 'prefill_per_s': round(sum(prefill) / len(prefill), 1) if prefill else None,
                 'ttft_s': first_word, 'total_s': round(time.monotonic() - t0, 2),
                 'tools_offered': len(offered), 'source': 'measured here (the local server\'s own timings)'}
        return {'text': text, 'model': model,
                'usage': {'input_tokens': total['prompt_tokens'], 'output_tokens': total['output_tokens'],
                          'source': 'reported by the local model server'},
                'stats': stats}


def _title(name: str) -> str:
    try:
        from ..agents.steps import MCP
        if name in MCP:
            return MCP[name]
    except Exception:
        pass
    return {'list_files': 'Looking at the folder', 'read_file': 'Reading a file', 'search_files': 'Searching the files',
            'write_file': 'Writing a file', 'edit_file': 'Changing a file', 'run_python': 'Running Python',
            'web_search': 'Searching the web privately', 'web_fetch': 'Reading a web page'}.get(name, name.replace('_', ' ').capitalize())
