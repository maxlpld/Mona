"""One skill library for every backend (open Agent Skills format: a folder with ``SKILL.md`` plus optional
scripts and resources).

* Sources: a folder, a ``.zip`` / ``.skill`` file (or its bytes from an upload), a GitHub URL (repository or
  ``/tree/<ref>/<subfolder>``), any git URL or local repository path.
* ``prepare`` fetches into a staging folder and returns an approval card: what it is (skill, MCP tool server or
  plain repository), every file with its size, the scripts, the commit and the content hash. Nothing is installed
  until ``approve`` is called with that exact hash (a changed source needs a new approval; updates ask again).
* Enabled skills are linked into each tool's own skill folder (Claude Code ``~/.claude/skills``, Codex
  ``~/.codex/skills``); only links pointing into this library are ever removed. For chat
  models without skill support, the instructions of a matching skill are added to the context.
* Lives in the engine: on a server, skills are installed on the server.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path

from ..agents.security import atomic_json

SKILL_DIRS = {'claude-code': ('.claude', 'skills'), 'codex': ('.codex', 'skills')}
NATIVE = {'claude-code', 'codex'}
MAX_FILES = 2000
MAX_BYTES = 5 * 1024 ** 3       # 0.31.4: 5 GB
COPY_MARK = '.agent-hub-copy'           # a skill copied (not linked) into a tool folder: ours to remove
TAG = re.compile(r'<hub-skill\s+install\s*=\s*"([^"]{3,400})"\s*/?>', re.I)
GITHUB = re.compile(r'^https://github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:/tree/([^/]+)(?:/(.+?))?)?/?$')
SCRIPT_SUFFIXES = {'.sh', '.py', '.js', '.ts', '.mjs', '.cjs', '.ps1', '.bat', '.cmd', '.rb', '.pl'}
AGENT_LABELS = {'claude-code': 'Claude Code', 'codex': 'Codex'}


def is_script(path: Path) -> bool:
    """A file that can run: a script suffix, or (POSIX) the executable bit. Windows reports every file as
    executable, so only the suffix counts there."""
    if path.suffix.lower() in SCRIPT_SUFFIXES:
        return True
    return os.name != 'nt' and os.access(path, os.X_OK)


def tree_hash(folder: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(folder.rglob('*')):
        if p.is_file() and '.git' not in p.relative_to(folder).parts:
            h.update(p.relative_to(folder).as_posix().encode() + b'\0')
            h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def front_matter(text: str) -> dict:
    """``name`` and ``description`` from the YAML front matter of SKILL.md (simple ``key: value`` lines)."""
    out = {}
    m = re.match(r'^---\s*\n(.*?)\n---\s*\n', text, re.S)
    if m:
        for line in m.group(1).splitlines():
            k, sep, v = line.partition(':')
            if sep and k.strip() in ('name', 'description', 'license', 'version'):
                out[k.strip()] = v.strip().strip('"\'')
    return out


def safe_name(name: str) -> str:
    return re.sub(r'[^a-z0-9._-]+', '-', name.lower()).strip('-.')[:64] or 'skill'


def detect(folder: Path) -> dict:
    """What a fetched folder is: {'kind': 'skill'|'mcp'|'repo', 'skills': [relative folders]}."""
    skills = []
    if (folder / 'SKILL.md').is_file():
        skills = ['.']
    else:
        for p in sorted(folder.rglob('SKILL.md')):
            rel = p.parent.relative_to(folder)
            if '.git' not in rel.parts and 'node_modules' not in rel.parts:
                skills.append(rel.as_posix())
    if skills:
        return {'kind': 'skill', 'skills': skills[:50]}
    pkg = folder / 'package.json'
    if pkg.is_file():
        try:
            data = json.loads(pkg.read_text(encoding='utf8'))
        except ValueError:
            data = {}
        deps = {**(data.get('dependencies') or {}), **(data.get('devDependencies') or {})}
        if '@modelcontextprotocol/sdk' in deps or 'mcp' in str(data.get('name', '')).lower():
            return {'kind': 'mcp', 'runtime': 'node', 'name': data.get('name', folder.name), 'skills': []}
    for name in ('pyproject.toml', 'requirements.txt', 'setup.py'):
        f = folder / name
        if f.is_file() and re.search(r'(?im)^\s*["\']?(mcp|fastmcp)\b', f.read_text(encoding='utf8', errors='ignore')):
            return {'kind': 'mcp', 'runtime': 'python', 'name': folder.name, 'skills': []}
    if re.search(r'(?i)mcp[-_]?server|server[-_]mcp', folder.name):
        return {'kind': 'mcp', 'runtime': '', 'name': folder.name, 'skills': []}
    return {'kind': 'repo', 'skills': []}


class Library:
    def __init__(self, engine):
        self.engine = engine
        self.root = Path(engine.root) / 'skills'
        self.staging = Path(engine.root) / 'skills-staging'
        self.index_file = self.root / 'skills.json'
        self.pending: dict[str, dict] = {}

    # ---- index
    def index(self) -> dict:
        try:
            return json.loads(self.index_file.read_text(encoding='utf8'))
        except (OSError, ValueError):
            return {}

    def _save_index(self, data: dict):
        atomic_json(self.index_file, data)
        self.engine.events.publish('skills.changed')

    def list(self) -> list[dict]:
        out = []
        for name, meta in sorted(self.index().items()):
            out.append(dict(meta, name=name, path=str(self.root / name)))
        return out

    # ---- fetch
    def _fetch(self, source, data: bytes | None, into: Path) -> dict:
        """Copy the source into ``into``; returns {'commit', 'origin', 'subdir'}."""
        if data is not None:                                   # an uploaded .zip / .skill
            self._unzip(io.BytesIO(data), into)
            return {'origin': str(source or 'upload'), 'commit': ''}
        source = str(source).strip()
        m = GITHUB.match(source)
        local = Path(source).expanduser()
        if m:
            owner, repo, ref, sub = m.groups()
            return self._clone(f'https://github.com/{owner}/{repo}.git', ref, sub, into, source)
        if source.startswith(('git@', 'ssh://', 'git://', 'file://')) or source.endswith('.git') or \
                (source.startswith('https://') and not source.endswith(('.zip', '.skill'))):
            return self._clone(source, None, None, into, source)
        if local.is_dir():
            if (local / '.git').exists():
                return self._clone(str(local), None, None, into, source)
            shutil.copytree(local, into, ignore=shutil.ignore_patterns('.git', 'node_modules', '__pycache__'))
            return {'origin': source, 'commit': ''}
        if local.is_file() and local.suffix in ('.zip', '.skill'):
            with local.open('rb') as f:
                self._unzip(f, into)
            return {'origin': source, 'commit': ''}
        raise ValueError('Not a folder, .zip / .skill file or git URL: ' + source)

    @staticmethod
    def _unzip(stream, into: Path):
        with zipfile.ZipFile(stream) as z:
            names = z.namelist()
            if len(names) > MAX_FILES or sum(i.file_size for i in z.infolist()) > MAX_BYTES:
                raise ValueError('archive too large')
            into.mkdir(parents=True, exist_ok=True)
            for info in z.infolist():
                target = (into / info.filename).resolve()
                if into.resolve() not in target.parents and target != into.resolve():
                    raise ValueError('unsafe path in archive: ' + info.filename)
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(z.read(info))
        entries = [p for p in into.iterdir()]
        if len(entries) == 1 and entries[0].is_dir() and not (into / 'SKILL.md').exists():
            inner = entries[0]                                 # archive with one top folder
            for p in list(inner.iterdir()):
                shutil.move(str(p), str(into / p.name))
            inner.rmdir()

    @staticmethod
    def _clone(url, ref, sub, into: Path, origin: str) -> dict:
        tmp = Path(tempfile.mkdtemp(prefix='hub-skill-'))
        try:
            env = dict(os.environ, GIT_TERMINAL_PROMPT='0')
            args = ['git', 'clone', '-q', '--depth', '1'] + (['--branch', ref] if ref else []) + [url, str(tmp / 'r')]
            r = subprocess.run(args, capture_output=True, text=True, timeout=300, env=env)
            if r.returncode != 0 and ref:                      # a commit id, not a branch / tag
                r = subprocess.run(['git', 'clone', '-q', url, str(tmp / 'r')], capture_output=True, text=True,
                                   timeout=600, env=env)
                if r.returncode == 0:
                    subprocess.run(['git', '-C', str(tmp / 'r'), 'checkout', '-q', ref], capture_output=True,
                                   timeout=60)
            if r.returncode != 0:
                raise ValueError('git clone failed: ' + r.stderr.strip()[:300])
            commit = subprocess.run(['git', '-C', str(tmp / 'r'), 'rev-parse', 'HEAD'], capture_output=True,
                                    text=True).stdout.strip()
            src = tmp / 'r' / sub if sub else tmp / 'r'
            if not src.is_dir():
                raise ValueError(f'{sub} not found in the repository')
            shutil.copytree(src, into, ignore=shutil.ignore_patterns('.git'))
            return {'origin': origin, 'commit': commit, 'url': url, 'subdir': sub or ''}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    # ---- approval
    def prepare(self, source, data: bytes | None = None, chat: str = '', select: list[str] | None = None,
                command: str = '') -> dict:
        """Fetch and inspect; returns the approval card (nothing installed yet). ``select``: the skills a pasted
        command asked for (``--skill``); the others of a multi-skill repository are listed, unticked."""
        card_id = os.urandom(8).hex()
        into = self.staging / card_id
        shutil.rmtree(into, ignore_errors=True)
        self.staging.mkdir(parents=True, exist_ok=True)
        try:
            fetched = self._fetch(source, data, into)
        except Exception:
            shutil.rmtree(into, ignore_errors=True)
            raise
        found = detect(into)
        files = []
        for p in sorted(into.rglob('*')):
            if p.is_file():
                rel = p.relative_to(into).as_posix()
                files.append({'path': rel, 'size': p.stat().st_size, 'script': is_script(p)})
        if len(files) > MAX_FILES:
            shutil.rmtree(into, ignore_errors=True)
            raise ValueError('too many files')
        names = []
        for rel in found.get('skills', []):
            folder = into / rel
            meta = front_matter((folder / 'SKILL.md').read_text(encoding='utf8', errors='replace'))
            names.append({'folder': rel, 'name': safe_name(meta.get('name') or (folder.name if rel != '.' else
                                                                               Path(str(source)).stem)),
                          'description': meta.get('description', '')[:400]})
        installed = self.index()
        wanted = [w.lower() for w in (select or [])]
        for n in names:
            n['selected'] = not wanted or n['name'] in wanted or Path(n['folder']).name.lower() in wanted
        commit = fetched.get('commit', '')
        card = {'id': card_id, 'kind': found['kind'], 'source': str(source or 'upload'), 'origin': fetched['origin'],
                'commit': fetched.get('commit', ''), 'hash': tree_hash(into), 'files': files[:400],
                'file_count': len(files), 'scripts': [f['path'] for f in files if f['script']][:100],
                'skills': names, 'mcp': {k: v for k, v in found.items() if k in ('runtime', 'name')},
                'update': any(n['name'] in installed for n in names), 'chat': chat, 'created': time.time(),
                'pin': (f'commit {commit[:12]}' if commit else f'content {tree_hash(into)[:12]}'),
                'agents': [AGENT_LABELS[a] for a in self.targets()], 'command': command,
                'requested': list(select or []),
                'requested_missing': [w for w in wanted if all(w not in (n['name'], Path(n['folder']).name.lower())
                                                               for n in names)]}
        self.pending[card_id] = dict(card, folder=str(into))
        self.engine.events.publish('skill.approval', chat=chat, card=card)
        return card

    def prepare_input(self, text: str, chat: str = '') -> dict:
        """Whatever was pasted into "Add a skill" (see ``skill_input``): the same card as ``prepare``. A pasted
        command is only read, never run."""
        from ..skill_input import parse
        found = parse(text)
        if found['kind'] == 'text':
            meta = front_matter(found['text'] + ('\n' if not found['text'].endswith('\n') else ''))
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, 'w') as z:
                z.writestr('SKILL.md', found['text'])
            return self.prepare(safe_name(meta.get('name') or 'pasted-skill'), buf.getvalue(), chat=chat)
        return self.prepare(found['source'], chat=chat, select=found['skills'], command=found['command'])

    def reject(self, card_id: str) -> bool:
        card = self.pending.pop(card_id, None)
        if card:
            shutil.rmtree(card['folder'], ignore_errors=True)
            self.engine.events.publish('skill.answered', id=card_id, approved=False, chat=card.get('chat', ''))
        return bool(card)

    def approve(self, card_id: str, digest: str, selected: list[str] | None = None) -> dict:
        """Install what the card showed. ``selected``: the skill names ticked in the card (default: the ones the
        card ticked); the card's commit or content hash is recorded as the pinned version."""
        card = self.pending.get(card_id)
        if card is None:
            raise KeyError('no such approval card')
        folder = Path(card['folder'])
        if not digest or digest != card['hash'] or tree_hash(folder) != card['hash']:
            raise PermissionError('the content changed since it was shown: fetch it again')
        self.pending.pop(card_id)
        result = {'kind': card['kind']}
        if card['kind'] == 'skill':
            index = self.index()
            installed = []
            chosen = [s for s in card['skills'] if (s['name'] in selected if selected is not None
                                                    else s.get('selected', True))]
            if not chosen:
                raise ValueError('no skill selected')
            for s in chosen:
                target = self.root / s['name']
                shutil.rmtree(target, ignore_errors=True)
                shutil.copytree(folder / s['folder'], target)
                index[s['name']] = {'description': s['description'], 'source': card['source'],
                                    'origin': card['origin'], 'commit': card['commit'], 'subfolder': s['folder'],
                                    'pin': card.get('pin', ''), 'hash': tree_hash(target), 'enabled': index.get(s['name'], {}).get('enabled', True),
                                    'installed': time.time()}
                installed.append(s['name'])
            self._save_index(index)
            self.sync()
            result['installed'] = installed
        elif card['kind'] == 'mcp':
            target = Path(self.engine.root) / 'mcp' / safe_name(card['mcp'].get('name') or 'server')
            shutil.rmtree(target, ignore_errors=True)
            shutil.copytree(folder, target)
            conf = dict(self.engine.conf)
            servers = [s for s in conf.get('mcp_servers', []) if s.get('name') != target.name]
            servers.append({'name': target.name, 'path': str(target), 'runtime': card['mcp'].get('runtime', ''),
                            'source': card['source'], 'commit': card['commit'], 'hash': card['hash'],
                            'enabled': False, 'note': 'added from an approval card; enable it in Settings › Tools'})
            conf['mcp_servers'] = servers
            self.engine.save_settings(conf)
            result['mcp'] = target.name
        else:
            base = Path(self.engine.conf.get('repos_root') or Path.home() / 'github').expanduser()
            name = safe_name(Path(card['origin'].rstrip('/')).name.removesuffix('.git'))
            target = base / name
            if target.exists():
                raise FileExistsError(f'{target} already exists')
            url = card['origin']
            m = GITHUB.match(url)
            if m:
                url = f'https://github.com/{m.group(1)}/{m.group(2)}.git'
            base.mkdir(parents=True, exist_ok=True)
            r = subprocess.run(['git', 'clone', '-q', url, str(target)], capture_output=True, text=True, timeout=900)
            if r.returncode != 0:
                raise RuntimeError('git clone failed: ' + r.stderr.strip()[:300])
            if card['commit']:
                subprocess.run(['git', '-C', str(target), 'checkout', '-q', card['commit']], capture_output=True)
            result['repo'] = str(target)
        shutil.rmtree(folder, ignore_errors=True)
        self.engine.events.publish('skill.answered', id=card_id, approved=True, chat=card.get('chat', ''),
                                   result=result)
        return result

    # ---- built-in skills (written by Agent Hub itself, such as the research crew of Purrview)
    BUILTIN = 'built-in'

    def install_builtin(self, skills: dict, source: str = 'Agent Hub') -> list[str]:
        """Write Agent Hub's own skills into the library: ``{name: {'description', 'files': {path: text}}}``.

        Their text comes from Agent Hub and from the user's own data, so there is no approval card; a skill of the
        same name installed from elsewhere is never replaced, and a built-in skill the user disabled stays disabled
        (its files are still kept current). Returns the names written."""
        index = self.index()
        written = []
        for name, spec in (skills or {}).items():
            name = safe_name(name)
            meta = index.get(name)
            if meta is not None and meta.get('origin') != self.BUILTIN:
                continue
            target = self.root / name
            staging = self.root / f'.{name}.new'
            shutil.rmtree(staging, ignore_errors=True)
            for rel, text in (spec.get('files') or {}).items():
                rel_path = Path(rel)
                if rel_path.is_absolute() or '..' in rel_path.parts:
                    continue
                path = staging / rel_path
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(str(text), encoding='utf8')
            if not (staging / 'SKILL.md').is_file():
                shutil.rmtree(staging, ignore_errors=True)
                continue
            digest = tree_hash(staging)
            if meta is not None and target.is_dir() and meta.get('hash') == digest:
                shutil.rmtree(staging, ignore_errors=True)
                continue
            shutil.rmtree(target, ignore_errors=True)
            staging.rename(target)
            index[name] = {'description': str(spec.get('description', ''))[:600], 'source': source,
                           'origin': self.BUILTIN, 'commit': '', 'subfolder': '', 'pin': '', 'hash': digest,
                           'enabled': (meta or {}).get('enabled', True), 'installed': time.time(), 'builtin': True}
            written.append(name)
        if written:
            self._save_index(index)
            self.sync()
        return written

    # ---- manage
    def set_enabled(self, name: str, enabled: bool):
        index = self.index()
        if name not in index:
            raise KeyError(name)
        index[name]['enabled'] = bool(enabled)
        self._save_index(index)
        self.sync()

    def uninstall(self, name: str):
        index = self.index()
        if name not in index:
            raise KeyError(name)
        index.pop(name)
        self._save_index(index)
        self.sync()
        shutil.rmtree(self.root / name, ignore_errors=True)

    def check_update(self, name: str) -> dict | None:
        """Fetch the source again; a different content gives a new approval card (never installed silently)."""
        meta = self.index().get(name)
        if not meta:
            raise KeyError(name)
        card = self.prepare(meta['source'], select=[name])
        mine = next((s for s in card['skills'] if s['name'] == name), None)
        staged = Path(self.pending[card['id']]['folder'])
        same = mine is None or tree_hash(staged / mine['folder']) == meta.get('hash')   # this skill's own files
        if card['hash'] == meta.get('hash') or same:
            folder = self.root / name
            unchanged = tree_hash(folder) == meta.get('hash')
            self.reject(card['id'])
            return None if unchanged else {'changed_locally': True}
        return card

    # ---- links into each tool
    def targets(self) -> dict[str, Path]:
        home = Path.home()
        return {agent: home.joinpath(*parts) for agent, parts in SKILL_DIRS.items()
                if home.joinpath(parts[0]).is_dir()}

    def sync(self) -> dict:
        """Link enabled skills into each tool folder; remove only our own links of disabled / removed skills."""
        index = self.index()
        report = {}
        for agent, folder in self.targets().items():
            done = []
            folder.mkdir(parents=True, exist_ok=True)
            for entry in folder.iterdir():
                wanted = index.get(entry.name, {}).get('enabled')
                if entry.is_symlink():
                    # realpath also normalises Windows' \\?\ prefix of link targets
                    target = Path(os.path.realpath(entry))
                    if self.root.resolve() in target.parents and not wanted:
                        try:
                            entry.unlink()
                        except (IsADirectoryError, PermissionError):
                            os.rmdir(entry)                    # a directory symlink on Windows
                elif entry.is_dir() and (entry / COPY_MARK).is_file() and not wanted:
                    shutil.rmtree(entry, ignore_errors=True)
            for name, meta in index.items():
                if not meta.get('enabled'):
                    continue
                link = folder / name
                if link.is_symlink() or link.exists():
                    continue                                   # never replace the user's own skill folder
                try:
                    link.symlink_to(self.root / name, target_is_directory=True)
                except OSError:                                # no symlinks (Windows without developer mode)
                    shutil.copytree(self.root / name, link)
                    (link / COPY_MARK).write_text('installed by Agent Hub; removed when the skill is disabled\n')
                done.append(name)
            report[agent] = done
        return report

    # ---- context for chat models without skill support
    def context_for(self, chat: dict, info: dict) -> str:
        if info.get('kind') in NATIVE:
            return ''
        index = {n: m for n, m in self.index().items() if m.get('enabled')}
        if not index:
            return ''
        last = next((m['content'] for m in reversed(chat.get('messages') or []) if m['role'] == 'user'), '')
        def words_of(text):                          # simple stems: "formats" matches "format"
            return {w[:-1] if len(w) > 4 and w.endswith('s') else w for w in re.findall(r'[a-z0-9]{4,}', text.lower())}
        words = words_of(last)
        parts = []
        for name, meta in index.items():
            keys = words_of(name.replace('-', ' ') + ' ' + meta.get('description', ''))
            if len(words & keys) >= 2 or name.lower() in last.lower():
                try:
                    body = (self.root / name / 'SKILL.md').read_text(encoding='utf8')[:6000]
                except OSError:
                    continue
                parts.append(f'### Skill: {name}\n{body}')
        return ('## Skills relevant to this message\n' + '\n\n'.join(parts[:2])) if parts else ''

    def instructions(self) -> str:
        return ('To install a skill, a tool server or a repository the user asks for, reply with '
                '<hub-skill install="URL or path"/>; Mona fetches it and shows the user an approval card '
                'with the files before anything is installed.')

    def requests_in(self, text: str) -> list[str]:
        return TAG.findall(text or '')
