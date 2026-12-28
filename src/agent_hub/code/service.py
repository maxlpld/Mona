"""The Code page's engine service: opened folders, who may use them, live change notices, the folder's chat."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import files as cfiles
from . import jobs as cjobs
from . import produced as cproduced
from . import pyenv
from .review import Review

MAX_RECENT = 15
_NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


class CodeService:
    def __init__(self, engine):
        self.engine = engine
        self.root = Path(engine.root)
        self.dir = self.root / 'code'
        self.review = Review(self.root)
        self.jobs = cjobs.Jobs(lambda kind, **payload: engine.events.publish(kind, **payload))
        self._lock = threading.RLock()
        self._watch: dict[str, dict] = {}        # folder -> {'until': t, 'turns': n, 'thread': ...}

    # ------------------------------------------------------------ state
    def _state_file(self) -> Path:
        return self.dir / 'state.json'

    def state(self) -> dict:
        try:
            data = json.loads(self._state_file().read_text(encoding='utf8'))
        except (OSError, ValueError):
            data = {}
        data.setdefault('folders', [])
        data.setdefault('run', {})
        data.setdefault('tabs', {})
        return data

    def _save_state(self, data: dict):
        from ..agents.security import atomic_json
        atomic_json(self._state_file(), data)

    # ------------------------------------------------------------ who may use the Code page
    def allowed(self, device: dict | None) -> bool:
        """The engine computer always; paired devices (a phone, a browser) only when Settings › Code allows it."""
        return bool(device) and (device.get('kind') == 'local' or bool(self.engine.conf.get('code_remote')))

    def check(self, device):
        if not self.allowed(device):
            raise PermissionError('The Code page works on the engine computer. To use it from this device, turn on '
                                  'Settings › Code › Use from paired devices on the engine computer, or on a '
                                  'server run: agent-hub code allow')

    # ------------------------------------------------------------ folders
    def project_folders(self) -> list[dict]:
        out = []
        for p in self.engine.store.projects():
            folder = str(p.get('folder') or '').strip()
            if folder and Path(folder).expanduser().is_dir():
                out.append({'path': str(Path(folder).expanduser().resolve()), 'name': p.get('name', ''),
                            'project': p.get('id', '')})
        return out

    def known(self, path: str) -> bool:
        target = str(Path(path).expanduser().resolve())
        return any(f['path'] == target for f in self.state()['folders']) or \
            any(f['path'] == target for f in self.project_folders()) or \
            any(f['path'] == target for f in self.host_folders()['folders'])

    def folder(self, path) -> str:
        """An opened folder (or a Mona project's folder), resolved; anything else is refused."""
        path = str(path or '').strip()
        if not path:
            raise ValueError('open a folder first')
        resolved = Path(path).expanduser().resolve()
        if not resolved.is_dir():
            raise FileNotFoundError('this folder does not exist any more')
        if not self.known(str(resolved)):
            raise PermissionError('open this folder from the Code page first')
        return str(resolved)

    def open(self, path: str) -> dict:
        raw = str(path or '').strip()
        if not raw:
            raise ValueError('give a folder')
        p = Path(raw).expanduser()
        if not p.is_absolute():
            raise ValueError('give the full path of the folder')
        p = p.resolve()
        if not p.is_dir():
            raise FileNotFoundError(f'{p} is not a folder')
        if p == Path(p.anchor):
            raise PermissionError('open a project folder, not the whole disk')
        with self._lock:
            data = self.state()
            folders = [f for f in data['folders'] if f.get('path') != str(p)]
            folders.insert(0, {'path': str(p), 'name': p.name, 'opened': round(time.time())})
            data['folders'] = folders[:MAX_RECENT]
            self._save_state(data)
        return self.describe(str(p))

    def forget(self, path: str):
        with self._lock:
            data = self.state()
            data['folders'] = [f for f in data['folders'] if f.get('path') != str(path)]
            self._save_state(data)

    def describe(self, folder: str) -> dict:
        data = self.state()
        return {'path': folder, 'name': Path(folder).name, 'python': pyenv.info(folder, self.engine.conf),
                'run_command': data['run'].get(folder, ''), 'tabs': data['tabs'].get(folder, {}),
                'jobs': self.jobs.list(folder), 'pending': len(self.review.changes(folder))}

    LANGS = {'.py': 'Python', '.js': 'JavaScript', '.ts': 'TypeScript', '.tsx': 'TypeScript', '.jsx': 'JavaScript',
             '.c': 'C', '.h': 'C', '.cpp': 'C++', '.hpp': 'C++', '.rs': 'Rust', '.go': 'Go', '.java': 'Java',
             '.m': 'MATLAB', '.jl': 'Julia', '.r': 'R', '.sh': 'Shell', '.tex': 'LaTeX', '.ipynb': 'Notebook',
             '.html': 'HTML', '.css': 'CSS', '.md': 'Markdown', '.f90': 'Fortran', '.cs': 'C#', '.rb': 'Ruby'}

    def peek(self, folder: str) -> dict:
        """0.24: what a folder's card on the Code page shows: its first files, its languages, its git branch and the
        start of its README (read only, at most a few hundred entries)."""
        root = Path(folder)
        entries, langs, seen = [], {}, 0
        try:
            items = sorted(os.scandir(root), key=lambda e: (not e.is_dir(), e.name.lower()))
        except OSError:
            items = []
        for e in items:
            if e.name.startswith('.') or e.name in ('__pycache__', 'node_modules', '.venv', 'venv'):
                continue
            entries.append({'name': e.name, 'dir': e.is_dir()})
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith('.') and d not in ('__pycache__', 'node_modules',
                                                                                         'venv', '.venv', 'build', 'dist')]
            for f in filenames:
                lang = self.LANGS.get(Path(f).suffix.lower())
                if lang:
                    langs[lang] = langs.get(lang, 0) + 1
                seen += 1
            if seen > 3000:
                break
        branch = ''
        try:
            head = (root / '.git' / 'HEAD').read_text(encoding='utf8').strip()
            branch = head.rsplit('/', 1)[-1] if head.startswith('ref:') else head[:8]
        except OSError:
            pass
        readme = ''
        for name in ('README.md', 'readme.md', 'README.txt', 'README'):
            try:
                readme = (root / name).read_text(encoding='utf8', errors='replace')[:600]
                break
            except OSError:
                continue
        top = sorted(langs.items(), key=lambda x: -x[1])[:4]
        return {'files': entries[:14], 'count': len(entries), 'languages': [l for l, _ in top], 'branch': branch,
                'readme': readme}

    def overview(self, device) -> dict:
        data = self.state()
        host = self.host_folders()
        return {'allowed': self.allowed(device), 'folders': [f for f in data['folders'] if Path(f['path']).is_dir()],
                'projects': self.project_folders(), 'home': str(Path.home()) if self.allowed(device) else '',
                'host': host['host'], 'host_folders': host['folders'] if self.allowed(device) else []}

    def host_folders(self) -> dict:
        """0.16: the folders of the application Mona runs in (SPM Studio: scripts, personalisation, documents …)."""
        from ..host import code_folders_of
        data = code_folders_of(self.engine.root)
        try:                                     # 0.18: Mona's own documents (LaTeX, presentations, templates)
            from ..documents.store import code_folders
            seen = {f['path'] for f in data['folders']}
            data['folders'] += [f for f in code_folders(self.engine.root) if f['path'] not in seen]
        except Exception:
            pass
        return data

    def remember_tabs(self, folder: str, tabs: dict):
        with self._lock:
            data = self.state()
            data['tabs'][folder] = {'open': [str(t) for t in (tabs.get('open') or [])][:30],
                                    'active': str(tabs.get('active') or '')}
            self._save_state(data)

    def set_run_command(self, folder: str, command: str):
        with self._lock:
            data = self.state()
            if command.strip():
                data['run'][folder] = command.strip()[:500]
            else:
                data['run'].pop(folder, None)
            self._save_state(data)

    def browse(self, path: str = '') -> dict:
        """Folders only, to pick one to open."""
        p = Path(path).expanduser() if path else Path.home()
        p = p.resolve()
        if not p.is_dir():
            raise FileNotFoundError('no such folder')
        items = []
        try:
            for e in sorted(os.scandir(p), key=lambda e: e.name.lower()):
                try:
                    if e.is_dir() and not e.name.startswith('.'):
                        items.append({'name': e.name, 'path': str(Path(e.path))})
                except OSError:
                    continue
        except OSError as exc:
            raise PermissionError(f'cannot read this folder: {exc.strerror or exc}')
        parent = str(p.parent) if p.parent != p else ''
        return {'path': str(p), 'parent': parent, 'folders': items[:2000]}

    # ------------------------------------------------------------ drafts: unsaved edits, kept on the engine (0.13.2)
    # so that a file you were editing at work opens with your unsaved changes on your laptop or phone at home
    def _drafts_file(self, folder: str) -> Path:
        import hashlib
        return self.dir / 'drafts' / (hashlib.sha1(folder.encode('utf8')).hexdigest()[:16] + '.json')

    def drafts(self, folder: str) -> dict:
        try:
            data = json.loads(self._drafts_file(folder).read_text(encoding='utf8'))
        except (OSError, ValueError):
            return {}
        return {k: v for k, v in data.items() if isinstance(v, dict) and (Path(folder) / k).is_file()}

    def keep_draft(self, folder: str, rel: str, content: str, base_mtime=None):
        rel = cfiles.rel_of(folder, cfiles.inside(folder, rel))
        if len(content) > cfiles.MAX_EDIT:
            raise ValueError('this file is too large to keep as a draft')
        with self._lock:
            data = self.drafts(folder)
            data[rel] = {'content': content, 'base_mtime': base_mtime, 'at': round(time.time(), 3)}
            from ..agents.security import atomic_json
            atomic_json(self._drafts_file(folder), data)

    def drop_draft(self, folder: str, rel: str):
        with self._lock:
            data = self.drafts(folder)
            if data.pop(rel, None) is not None:
                from ..agents.security import atomic_json
                atomic_json(self._drafts_file(folder), data)

    # ------------------------------------------------------------ files (the review follows your own saves)
    def save(self, folder: str, rel: str, content: str, base_mtime=None, force=False) -> dict:
        meta = cfiles.write(folder, rel, content, base_mtime, force)
        self.drop_draft(folder, meta['path'])                    # saved: the draft has done its job
        self.review.saved_by_user(folder, meta['path'], content)
        self.engine.events.publish('code.changed', folder=folder, paths=[meta['path']], by='you')
        return meta

    def rename(self, folder: str, rel: str, new_rel: str) -> dict:
        out = cfiles.rename(folder, rel, new_rel)
        self.drop_draft(folder, rel)
        self.review.forget_path(folder, rel, out['path'])
        self.engine.events.publish('code.changed', folder=folder, paths=[rel, out['path']], by='you')
        return out

    def delete(self, folder: str, rel: str) -> dict:
        out = cfiles.delete(folder, rel)
        self.drop_draft(folder, rel)
        self.review.forget_path(folder, rel)
        self.engine.events.publish('code.changed', folder=folder, paths=[rel], by='you')
        return out

    # ------------------------------------------------------------ programs
    def run(self, folder: str, rel: str = '', command: str = '') -> dict:
        command = str(command or '').strip() or (self.state()['run'].get(folder, '') if not rel else '')
        if command:
            job = self.jobs.start(folder, command, command, 'run')
        else:
            if not rel:
                raise ValueError('open the file to run, or set a run command for this folder')
            cfiles.inside(folder, rel)
            argv, title = cjobs.run_command(folder, rel, self.engine.conf)
            job = self.jobs.start(folder, argv, title, 'run')
        return job.snapshot()

    def terminal(self, folder: str, command: str, cwd: str = '') -> dict:
        command = str(command or '').strip()
        if not command:
            raise ValueError('type a command')
        where = Path(cwd).expanduser() if cwd else Path(folder)
        if not where.is_dir():
            where = Path(folder)
        cd = re.fullmatch(r'cd(?:\s+(.+?))?\s*', command)
        if cd:                                   # the terminal remembers its folder between commands
            target = (cd.group(1) or '').strip().strip('"\'')
            p = Path(target).expanduser() if target else Path(folder)
            if not p.is_absolute():
                p = where / p
            p = p.resolve()
            if not p.is_dir():
                raise FileNotFoundError(f'cd: no such folder: {target}')
            return {'cwd': str(p), 'state': 'cd'}
        return self.jobs.start(folder, command, command, 'terminal', cwd=where).snapshot()

    def create_venv(self, folder: str) -> dict:
        argv = pyenv.create_command(folder, self.engine.conf)

        def done(job):
            self.engine.events.publish('code.python', folder=folder, python=pyenv.info(folder, self.engine.conf))
        env = pyenv.env_for(folder)
        env.pop('VIRTUAL_ENV', None)
        return self.jobs.start(folder, argv, 'Create the virtual environment (.venv)', 'venv', env=env,
                               on_exit=done).snapshot()

    def install(self, folder: str, specs) -> dict:
        argv = pyenv.install_command(folder, specs, self.engine.conf)
        return self.jobs.start(folder, argv, 'pip install ' + ' '.join(argv[argv.index('install') + 2:]), 'pip',
                               on_exit=lambda j: self.engine.events.publish('code.packages', folder=folder)
                               ).snapshot()

    def uninstall(self, folder: str, name: str) -> dict:
        argv = pyenv.uninstall_command(folder, name, self.engine.conf)
        return self.jobs.start(folder, argv, 'pip uninstall ' + name, 'pip',
                               on_exit=lambda j: self.engine.events.publish('code.packages', folder=folder)
                               ).snapshot()

    # ------------------------------------------------------------ formatting
    def format(self, folder: str, rel: str, content: str) -> dict:
        ext = Path(rel).suffix.lower()
        text = str(content)
        if ext in ('.py', '.pyi'):
            for tool, argv in (('ruff', ['format', '--stdin-filename', rel, '-']), ('black', ['-q', '-'])):
                exe = self._tool(folder, tool)
                if not exe:
                    continue
                try:
                    done = subprocess.run([exe] + argv, input=text, capture_output=True, text=True, timeout=30,
                                          cwd=folder, creationflags=_NO_WINDOW)
                except (OSError, subprocess.TimeoutExpired):
                    continue
                if done.returncode == 0 and done.stdout:
                    return {'content': done.stdout, 'by': tool}
                if done.returncode != 0:
                    raise ValueError((done.stderr or done.stdout or f'{tool} failed').strip()[-400:])
        if ext in ('.json', '.jsonc') or rel.endswith('.ipynb'):
            try:
                return {'content': json.dumps(json.loads(text), indent=1 if rel.endswith('.ipynb') else 2,
                                              ensure_ascii=False) + '\n', 'by': 'json'}
            except ValueError as exc:
                raise ValueError(f'not valid JSON: {exc}')
        return {'content': tidy(text, 4), 'by': 'mona'}

    def _tool(self, folder: str, name: str) -> str:
        venv = pyenv.find_venv(folder)
        if venv:
            exe = pyenv.venv_bin(venv) / (name + ('.exe' if os.name == 'nt' else ''))
            if exe.exists():
                return str(exe)
        return shutil.which(name) or ''

    # ------------------------------------------------------------ the folder's chat
    def chat_for(self, folder: str) -> dict:
        store = self.engine.store
        for chat in store.chats(archived=False):
            if chat.get('code_folder') == folder:
                return {'id': chat['id'], 'created': False}
        project = next((p['project'] for p in self.project_folders() if p['path'] == folder), '')
        if not project:                                     # 0.31.4: a folder linked to a project
            from .. import project_links
            project = (project_links.owner(store.projects(), folder) or {}).get('id', '')
        chat = store.new_chat(project=project, title='Code: ' + Path(folder).name)
        chat['code_folder'] = folder
        store.save_chat(chat)
        self.engine.chats_changed()
        return {'id': chat['id'], 'created': True}

    # ------------------------------------------------------------ live change notices
    def ping(self, folder: str):
        """The Code page shows this folder: notice changes made outside it for the next half minute."""
        self._keep(folder, until=time.time() + 30)

    def turn_started(self, folder: str):
        try:
            self.review.begin(folder)
        except Exception:
            pass
        self._keep(folder, turn=+1)

    def turn_finished(self, folder: str):
        self._keep(folder, turn=-1)
        self.engine.events.publish('code.changed', folder=folder, paths=[], by='agent', final=True)

    def _keep(self, folder: str, until: float = 0, turn: int = 0):
        with self._lock:
            w = self._watch.setdefault(folder, {'until': 0, 'turns': 0, 'thread': None})
            w['until'] = max(w['until'], until)
            w['turns'] = max(0, w['turns'] + turn)
            if w['thread'] is None or not w['thread'].is_alive():
                w['thread'] = threading.Thread(target=self._watch_loop, args=(folder,), daemon=True)
                w['thread'].start()

    def _signature(self, folder: str) -> dict:
        return {rel: (round(st.st_mtime, 4), st.st_size) for rel, st in cfiles.walk(folder, limit=8000,
                                                                                       max_seconds=1.0)}

    def _watch_loop(self, folder: str):
        before = self._signature(folder)
        while True:
            time.sleep(1.0)
            with self._lock:
                w = self._watch.get(folder) or {}
                if not w.get('turns') and time.time() > w.get('until', 0):
                    w['thread'] = None
                    return
                by = 'agent' if w.get('turns') else 'outside'
            now = self._signature(folder)
            if now != before:
                paths = sorted(k for k in set(now) | set(before) if now.get(k) != before.get(k))[:200]
                before = now
                self.engine.events.publish('code.changed', folder=folder, paths=paths, by=by)

    # ------------------------------------------------------------ chat file cards
    def stamps(self, workspace):
        try:
            return cproduced.stamps(workspace)
        except Exception:
            return None

    def produced(self, workspace, since: float, text: str, roots, before=None) -> list[dict]:
        try:
            return cproduced.produced(workspace, since, text, roots, before=before)
        except Exception:
            return []

    def shutdown(self):
        self.jobs.stop_all()


def tidy(text: str, width: int = 4) -> str:
    """The light formatting for any language: tabs in the indentation become spaces, no trailing spaces, one
    newline at the end."""
    out = []
    for line in str(text).replace('\r\n', '\n').split('\n'):
        stripped = line.lstrip(' \t')
        indent = line[:len(line) - len(stripped)].replace('\t', ' ' * width)
        out.append((indent + stripped).rstrip())
    while out and out[-1] == '':
        out.pop()
    return '\n'.join(out) + '\n'
