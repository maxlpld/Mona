"""Project files (Qt-free): what a project keeps so the assistant can repeat a task without being told again.

Every project has a folder in the data folder (``library/<project id>/``)::

    instructions.md          how this project works: the steps the assistant follows      (shared)
    playbooks/<task>.md      one repeatable task each: inputs, steps, fields, e-mails      (shared)
    templates/               blank forms and files kept for reuse (a new version replaces
                             the old one, which moves to templates/.archive/)                (shared)
    outputs/                 filled copies the assistant makes                              (private)
    inbox/                   files saved from e-mails (a signed form coming back)           (private)
    profile.private.json     the user's values for this project (supervisor, numbers …)    (private)

and ``library/me.private.json`` holds the user's own details used by every project (name, address, e-mail …).

Playbooks and instructions use placeholders such as ``{{me.name}}`` or ``{{supervisor.email}}`` instead of personal
values, so a project can be **shared**: :meth:`Library.export_zip` packs the shared files plus
``profile.schema.json`` (the names of the values, never the values); whoever imports it is asked for the missing
values the first time (:meth:`Library.missing`).
"""
from __future__ import annotations

import datetime as dt
import io
import json
import re
import shutil
import time
import zipfile
from pathlib import Path

from . import files as filemod

PLACEHOLDER = re.compile(r'\{\{\s*([A-Za-z_][\w.-]{0,60})\s*\}\}')
PRIVATE_NAMES = {'profile.private.json', 'me.private.json'}
PRIVATE_DIRS = {'outputs', 'inbox', 'history', '.archive', '.trash'}
SHARED_TEXT = ('.md', '.txt', '.json', '.yaml', '.yml', '.csv')
MAX_FILE = filemod.MAX_UPLOAD
MAX_CONTEXT = 40_000

STARTER = """# Instructions for this project

Write here how the assistant should work in this project, in your own words. For example:

- What this project is for, and who the usual people are. Use placeholders such as {{supervisor.name}} instead of real names when you want to share the project.
- For each repeatable task, a playbook in `playbooks/`. The assistant writes one the first time it does a task with you, and asks you to confirm it.

Personal values (name, address, numbers, e-mail addresses) belong in "Your details" and "Project values", which are never shared.
"""


def _now() -> str:
    return dt.datetime.now().isoformat(timespec='seconds')


def _clean_rel(rel: str) -> str:
    rel = str(rel or '').replace('\\', '/').strip().lstrip('/')
    parts = [p for p in rel.split('/') if p not in ('', '.')]
    if not parts or any(p == '..' for p in parts):
        raise ValueError(f'Not a file of this project: {rel!r}')
    return '/'.join(parts)


def is_private(rel: str) -> bool:
    parts = _clean_rel(rel).split('/')
    return parts[-1] in PRIVATE_NAMES or parts[-1].endswith('.private.json') or bool(set(parts[:-1]) & PRIVATE_DIRS)


def flatten(values: dict, prefix: str = '') -> dict:
    """``{'supervisor': {'name': 'X'}}`` → ``{'supervisor.name': 'X'}`` (strings only)."""
    out = {}
    for k, v in (values or {}).items():
        key = f'{prefix}{k}'
        if isinstance(v, dict):
            out.update(flatten(v, key + '.'))
        elif v not in (None, ''):
            out[key] = str(v)
    return out


class Library:
    def __init__(self, hub_root: Path):
        self.base = Path(hub_root) / 'library'

    # ------------------------------------------------------------------------------------ folders
    def folder(self, project_id: str, create: bool = True) -> Path:
        pid = re.sub(r'[^A-Za-z0-9_-]', '', str(project_id or '')) or 'general'
        folder = self.base / pid
        if create and not folder.is_dir():
            for sub in ('playbooks', 'templates', 'outputs', 'inbox'):
                (folder / sub).mkdir(parents=True, exist_ok=True)
            (folder / 'instructions.md').write_text(STARTER, encoding='utf8')
        return folder

    def path(self, project_id: str, rel: str) -> Path:
        folder = self.folder(project_id)
        target = (folder / _clean_rel(rel)).resolve()
        if folder.resolve() not in target.parents and target != folder.resolve():
            raise ValueError(f'Not a file of this project: {rel!r}')
        return target

    # ------------------------------------------------------------------------------------ listing
    def files(self, project_id: str) -> list[dict]:
        folder = self.folder(project_id)
        out = []
        for p in sorted(folder.rglob('*')):
            if not p.is_file():
                continue
            rel = p.relative_to(folder).as_posix()
            if rel.split('/')[0] == '.trash' or '/.archive/' in f'/{rel}' or rel.startswith('.archive/'):
                continue
            st = p.stat()
            out.append({'path': rel, 'name': p.name, 'size': st.st_size, 'modified': st.st_mtime,
                        'kind': filemod.kind_of(p.name), 'private': is_private(rel), 'section': self._section(rel),
                        'full_path': str(p)})
        return out

    @staticmethod
    def _section(rel: str) -> str:
        top = rel.split('/')[0]
        if '/' not in rel:
            return 'instructions' if rel == 'instructions.md' else 'private' if is_private(rel) else 'files'
        return top

    def archived(self, project_id: str) -> list[dict]:
        folder = self.folder(project_id)
        out = []
        for p in sorted(folder.rglob('*')):
            rel = p.relative_to(folder).as_posix()
            if p.is_file() and '.archive/' in f'{rel}':
                out.append({'path': rel, 'name': p.name, 'size': p.stat().st_size, 'modified': p.stat().st_mtime})
        return out

    # ------------------------------------------------------------------------------------ reading / writing
    def read(self, project_id: str, rel: str, limit: int = 200_000) -> str:
        p = self.path(project_id, rel)
        if not p.is_file():
            raise FileNotFoundError(f'No file {rel!r} in this project')
        if p.suffix.lower() in SHARED_TEXT or filemod.kind_of(p.name) in ('text', 'code'):
            return p.read_text(encoding='utf8', errors='replace')[:limit]
        return filemod.extract(p, limit).get('text', '')

    def write(self, project_id: str, rel: str, content: str) -> dict:
        """Write a text file (instructions, a playbook, notes). The previous version is archived."""
        rel = _clean_rel(rel)
        if rel.split('/')[-1] in PRIVATE_NAMES:
            raise ValueError('Use the profile to change private values')
        if not rel.lower().endswith(SHARED_TEXT):
            raise ValueError('Only text files (.md, .txt, .json, .yaml, .csv) can be written this way')
        p = self.path(project_id, rel)
        if p.is_file():
            self._archive(project_id, p)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(str(content), encoding='utf8')
        return self._meta(project_id, p)

    def add(self, project_id: str, name: str, data: bytes, section: str = 'templates', replace: bool = True) -> dict:
        """Keep a file in the project (default: as a template). A file with the same name is replaced and the old
        version archived (``templates/.archive/<date> <name>``); with ``replace=False`` the new one gets a number."""
        if len(data) > MAX_FILE:
            raise ValueError(f'{name} is too large')
        section = _clean_rel(section or 'templates') if section not in ('', '.') else ''
        name = filemod.safe_name(name)
        rel = f'{section}/{name}' if section else name
        if rel.split('/')[-1] in PRIVATE_NAMES:
            raise ValueError('Private values are changed in "Your details" and "Project values"')
        p = self.path(project_id, rel)
        if p.is_file():
            if replace:
                self._archive(project_id, p)
            else:
                stem, suffix, n = p.stem, p.suffix, 2
                while p.is_file():
                    p = p.with_name(f'{stem} ({n}){suffix}')
                    n += 1
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return self._meta(project_id, p)

    def add_path(self, project_id: str, source, section: str = 'templates', name: str = '', replace: bool = True):
        src = Path(str(source)).expanduser()
        if filemod.is_sensitive(src):
            raise PermissionError(f'{src.name}: Agent Hub never reads key or password files')
        if not src.is_file():
            raise FileNotFoundError(f'No file at {src}')
        return self.add(project_id, name or src.name, src.read_bytes(), section, replace)

    def remove(self, project_id: str, rel: str):
        """Move a file to the project's trash (``.trash/``); nothing is deleted for good."""
        p = self.path(project_id, rel)
        if not p.is_file():
            raise FileNotFoundError(rel)
        trash = self.folder(project_id) / '.trash'
        trash.mkdir(exist_ok=True)
        shutil.move(str(p), str(trash / f"{time.strftime('%Y-%m-%d %H%M%S')} {p.name}"))

    def _archive(self, project_id: str, p: Path):
        archive = p.parent / '.archive'
        archive.mkdir(exist_ok=True)
        shutil.copy2(p, archive / f"{time.strftime('%Y-%m-%d %H%M%S')} {p.name}")

    def _meta(self, project_id: str, p: Path) -> dict:
        folder = self.folder(project_id)
        rel = p.relative_to(folder).as_posix()
        return {'path': rel, 'name': p.name, 'size': p.stat().st_size, 'kind': filemod.kind_of(p.name),
                'private': is_private(rel), 'section': self._section(rel), 'full_path': str(p),
                'modified': p.stat().st_mtime}

    def output_path(self, project_id: str, name: str) -> Path:
        """A new file in ``outputs/`` (dated folder), never overwriting an earlier output."""
        folder = self.folder(project_id) / 'outputs' / dt.date.today().isoformat()
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / filemod.safe_name(name)
        n = 2
        while target.exists():
            target = folder / f'{Path(name).stem} ({n}){Path(name).suffix}'
            n += 1
        return target

    # ------------------------------------------------------------------------------------ private values
    def _values_file(self, project_id: str, scope: str) -> Path:
        if scope == 'me':
            self.base.mkdir(parents=True, exist_ok=True)
            return self.base / 'me.private.json'
        return self.folder(project_id) / 'profile.private.json'

    def profile(self, project_id: str, scope: str = 'project') -> dict:
        p = self._values_file(project_id, scope)
        try:
            data = json.loads(p.read_text(encoding='utf8')) if p.is_file() else {}
        except ValueError:
            data = {}
        return flatten(data)

    def set_profile(self, project_id: str, values: dict, scope: str = 'project', replace: bool = False) -> dict:
        """Add / change values (``{'supervisor.email': '…'}``); an empty value removes the key."""
        current = {} if replace else self.profile(project_id, scope)
        for k, v in (values or {}).items():
            key = str(k).strip()
            if scope == 'me' and key.startswith('me.'):
                key = key[3:]
            if not re.fullmatch(r'[A-Za-z_][\w.-]{0,60}', key):
                raise ValueError(f'Not a valid name for a value: {key!r} (letters, digits, dots, e.g. supervisor.email)')
            if v in (None, ''):
                current.pop(key, None)
            else:
                current[key] = str(v)[:4000]
        p = self._values_file(project_id, scope)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix('.tmp')
        tmp.write_text(json.dumps(dict(sorted(current.items())), indent=2, ensure_ascii=False), encoding='utf8')
        tmp.replace(p)
        try:
            p.chmod(0o600)
        except OSError:
            pass
        return current

    def values(self, project_id: str) -> dict:
        """Your details (``me.*``) and the project's values together; the project's win."""
        out = {('me.' + k if not k.startswith('me.') else k): v for k, v in self.profile(project_id, 'me').items()}
        out.update(self.profile(project_id, 'project'))
        return out

    def placeholders(self, project_id: str) -> list[str]:
        folder = self.folder(project_id)
        found = []
        for p in [folder / 'instructions.md', *sorted((folder / 'playbooks').glob('*.md'))]:
            if p.is_file():
                text = p.read_text(encoding='utf8', errors='replace')
                if text.strip() == STARTER.strip():
                    continue                              # the example text of a new project asks for nothing
                for name in PLACEHOLDER.findall(text):
                    if name not in found:
                        found.append(name)
        schema = folder / 'profile.schema.json'
        if schema.is_file():
            try:
                for name in json.loads(schema.read_text(encoding='utf8')).get('values', []):
                    key = name['key'] if isinstance(name, dict) else str(name)
                    if key not in found:
                        found.append(key)
            except (ValueError, KeyError, TypeError):
                pass
        return found

    def missing(self, project_id: str) -> list[str]:
        have = self.values(project_id)
        return [k for k in self.placeholders(project_id) if k not in have]

    # ------------------------------------------------------------------------------------ the model's view
    def context_text(self, project_id: str, tools: bool = True) -> str:
        folder = self.folder(project_id)
        listing = self.files(project_id)
        parts = ['\n## Project files (instructions, playbooks, templates)',
                 f'Folder: `{folder}`' + (' — you may read and write files here.' if tools else '')]
        instr = folder / 'instructions.md'
        text = instr.read_text(encoding='utf8', errors='replace').strip() if instr.is_file() else ''
        if text and text != STARTER.strip():
            parts.append('### instructions.md (follow it)\n' + text[:MAX_CONTEXT])
        playbooks = sorted((folder / 'playbooks').glob('*.md'))
        budget = MAX_CONTEXT - len(text)
        if playbooks:
            parts.append('### Playbooks (repeatable tasks: follow the matching one step by step)')
            for p in playbooks:
                body = p.read_text(encoding='utf8', errors='replace').strip()
                if len(body) <= budget:
                    parts.append(f'#### playbooks/{p.name}\n{body}')
                    budget -= len(body)
                else:
                    first = body.splitlines()[0] if body else ''
                    parts.append(f'- playbooks/{p.name} — {first} (read the file)')
        kept = [f for f in listing if f['section'] not in ('instructions', 'playbooks', 'private')]
        if kept:
            parts.append('### Kept files')
            for f in kept[:200]:
                parts.append(f"- {f['path']} ({filemod.LABELS[f['kind']]}, {filemod.human_size(f['size'])}, "
                             f"{dt.datetime.fromtimestamp(f['modified']):%Y-%m-%d}) — `{f['full_path']}`")
        values = self.values(project_id)
        if values:
            parts.append('### Private values (the user\'s own; use them, never copy them into shared files)\n' +
                         '\n'.join(f'- {k}: {v}' for k, v in values.items()))
        missing = self.missing(project_id)
        if missing:
            parts.append('### Values still missing\n' + ', '.join(missing) +
                         '\nAsk the user for them when a task needs them, then save them with project.profile.')
        parts.append(RULES)
        return '\n'.join(parts)


RULES = """### How to work with the project files
- Before a task, look for its playbook. Follow it step by step and use the private values and kept templates.
- **First time** (no playbook yet): do the task with the user, asking only for what you cannot find. When it went
  well, propose a playbook with project.write (`playbooks/<short-name>.md`): when it applies, the inputs, the exact
  steps, which form field or cell gets which value, the e-mails (recipient, subject, text) and what to watch for.
  Write placeholders such as {{me.name}} or {{supervisor.email}} instead of personal values, and save the values
  with project.profile, so the project can be shared without them.
- **Next times**: before filling anything, show the values you will use in a short table (value · where it comes
  from: profile, the new file, last time) and ask the user to confirm or correct them.
- Never change a template: write filled copies to outputs/ (project.output gives a path, or the fill tools do it).
- A newer version of a kept file (e.g. a new form) replaces the old one with project.keep; the old one is archived.
- When the user corrects a playbook or a value, update it (project.write / project.profile) so it is right next time.
- E-mails are always drafts the user sends. When the task waits for an answer (a signature, an offer), add a
  mail.watch so the next step starts by itself when the answer arrives."""


# ================================================================================================ sharing
def export_zip(lib: Library, project: dict) -> bytes:
    """The shared part of a project: instructions, playbooks, templates and other shared files, plus
    ``profile.schema.json`` (value names only). Private values, outputs, the inbox and archives are left out."""
    pid = project['id']
    folder = lib.folder(pid)
    buf = io.BytesIO()
    keys = sorted(set(lib.placeholders(pid)) | set(lib.values(pid)))
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('agent-hub-project.json', json.dumps({
            'format': 'agent-hub-project', 'version': 1, 'name': project.get('name', 'Project'),
            'instructions': project.get('instructions', ''), 'exported': _now()}, indent=2))
        for f in lib.files(pid):
            if f['private'] or f['path'] == 'profile.schema.json':
                continue
            z.write(folder / f['path'], 'files/' + f['path'])
        z.writestr('files/profile.schema.json', json.dumps({
            'about': 'Values this project needs. Each user fills in their own; they are never shared.',
            'values': [{'key': k, 'scope': 'me' if k.startswith('me.') else 'project'} for k in keys]}, indent=2))
    return buf.getvalue()


def read_export(data: bytes) -> tuple[dict, dict[str, bytes]]:
    """``(header, {relative path: bytes})`` from an exported project; private files are dropped if present."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError('Not a project file (expected the .zip exported by Agent Hub)')
    with z:
        names = z.namelist()
        header = {}
        if 'agent-hub-project.json' in names:
            header = json.loads(z.read('agent-hub-project.json').decode('utf8'))
        prefix = 'files/' if any(n.startswith('files/') for n in names) else ''
        out, total = {}, 0
        for info in z.infolist():
            if info.is_dir() or not info.filename.startswith(prefix) or info.filename == 'agent-hub-project.json':
                continue
            rel = info.filename[len(prefix):]
            try:
                rel = _clean_rel(rel)
            except ValueError:
                continue
            if is_private(rel):
                continue
            total += info.file_size
            if total > MAX_IMPORT:
                raise ValueError('The project file is too large')
            out[rel] = z.read(info)
    if not header:
        header = {'name': 'Imported project'}
    return header, out


MAX_IMPORT = filemod.MAX_UPLOAD                  # 0.31.4 (asked for): a project of up to 5 GB


def _archive_members(source):
    """``(opener, [(name, size, open_member)])`` of a .zip or (0.31.4) a .tar / .tar.gz / .tgz / .tar.xz, from bytes
    or from a file on disk. ``ValueError`` when it is neither."""
    import tarfile
    fileobj = None if isinstance(source, Path) else io.BytesIO(source)
    try:
        z = zipfile.ZipFile(source if fileobj is None else fileobj)
    except (zipfile.BadZipFile, OSError):
        z = None
    if z is not None:
        return z, [(i.filename, i.file_size, (lambda i=i: z.open(i))) for i in z.infolist() if not i.is_dir()]
    if fileobj is not None:
        fileobj.seek(0)
    try:
        t = tarfile.open(name=None if fileobj is not None else str(source), fileobj=fileobj, mode='r:*')
    except (tarfile.TarError, OSError):
        raise ValueError('Not a project file (expected a .zip or a .tar archive)')
    return t, [(m.name, m.size, (lambda m=m: t.extractfile(m))) for m in t.getmembers() if m.isfile()]


def read_header(source) -> dict:
    """The header of an exported project (``{}`` for a plain archive of files)."""
    arc, members = _archive_members(source)
    with arc:
        for name, _size, opener in members:
            if (name[2:] if name.startswith('./') else name) == 'agent-hub-project.json':
                try:
                    with opener() as f:
                        return json.loads(f.read().decode('utf8'))
                except ValueError:
                    return {}
    return {}


def import_export(lib: Library, project_id: str, source) -> int:
    """0.31.4: unpack an exported project, or a plain .zip / .tar of files, straight to the project folder one
    file at a time (a project of several GB never passes through memory). Private files are dropped."""
    lib.folder(project_id)
    n = 0
    arc, members = _archive_members(source)
    with arc:
        names = [m[0][2:] if m[0].startswith('./') else m[0] for m in members]
        prefix = 'files/' if any(m.startswith('files/') for m in names) else ''
        wanted = []
        for name, (_raw, size, opener) in zip(names, members):
            if not name.startswith(prefix) or name == 'agent-hub-project.json':
                continue
            try:
                rel = _clean_rel(name[len(prefix):])
            except ValueError:
                continue
            if not is_private(rel):
                wanted.append((rel, size, opener))
        if sum(size for _r, size, _o in wanted) > MAX_IMPORT:
            raise ValueError('The project is too large (5 GB at most once unpacked)')
        for rel, _size, opener in wanted:
            p = lib.path(project_id, rel)
            if p.is_file():
                lib._archive(project_id, p)
            p.parent.mkdir(parents=True, exist_ok=True)
            temp = p.with_name(p.name + '.part')
            with opener() as src, open(temp, 'wb') as out:
                shutil.copyfileobj(src, out, 1 << 20)
            temp.replace(p)
            n += 1
    return n


def import_files(lib: Library, project_id: str, files: dict[str, bytes]) -> int:
    lib.folder(project_id)
    n = 0
    for rel, data in files.items():
        p = lib.path(project_id, rel)
        if p.is_file() and p.read_bytes() != data:
            lib._archive(project_id, p)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        n += 1
    return n
