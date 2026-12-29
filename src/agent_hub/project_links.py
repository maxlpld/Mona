"""0.31.4: work linked to a Mona project — a LaTeX document, a presentation, a poster or abstract, a CAD part, a code
folder or any other folder. The project keeps the list (``project['links']``: ``{kind, path, name}``); a chat about
linked work (its LaTeX, Poster, Presentations, CAD or Code chat) belongs to the project, so it gets the project's
instructions, knowledge and folder, and every chat of the project is told what is linked to it and where.

Qt-free; the engine routes are in ``engine/api.py`` (``/api/v1/projects/{id}/links``)."""
from __future__ import annotations

from pathlib import Path

KINDS = {'latex': 'LaTeX document', 'slides': 'Presentation', 'poster': 'Poster and abstract', 'cad': 'CAD part',
         'folder': 'Folder'}
MAX_LINKS = 200


def _resolved(path: str) -> str:
    try:
        return str(Path(str(path)).expanduser().resolve())
    except (OSError, RuntimeError, ValueError):
        return str(path)


def clean(links) -> list[dict]:
    """The links as stored: known kinds, absolute paths, each path once."""
    out, seen = [], set()
    for item in links or []:
        if not isinstance(item, dict):
            continue
        kind = str(item.get('kind') or 'folder')
        path = str(item.get('path') or '').strip()
        if kind not in KINDS or not path:
            continue
        path = _resolved(path)
        if path in seen:
            continue
        seen.add(path)
        out.append({'kind': kind, 'path': path, 'name': str(item.get('name') or Path(path).name)[:120]})
    return out[:MAX_LINKS]


def _inside(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder.rstrip('/') + '/')


def owner(projects: list[dict], path: str) -> dict | None:
    """The project a document or folder is linked to (the deepest link that holds it), or ``None``."""
    if not path:
        return None
    target = _resolved(path)
    best, depth = None, -1
    for p in projects:
        if p.get('archived'):
            continue
        folders = [str(link.get('path') or '') for link in p.get('links') or []]
        if p.get('folder'):                                # 0.31.4: work inside the project's own folder is its own
            folders.append(_resolved(p['folder']))
        for folder in folders:
            if folder and _inside(target, folder) and len(folder) > depth:
                best, depth = p, len(folder)
    return best


def inside(project: dict, path: str) -> bool:
    """Is this document or folder inside the project's own folder?"""
    folder = str(project.get('folder') or '')
    return bool(folder) and _inside(_resolved(path), _resolved(folder))


def chat_path(chat: dict) -> str:
    """What a chat works on: its document project or its Code folder ('' for an ordinary chat)."""
    return str((chat.get('doc_project') or {}).get('path') or chat.get('code_folder') or '')


def text(project: dict | None) -> str:
    """For the agent: what is linked to this project, where, and that it is all one piece of work."""
    links = [link for link in (project or {}).get('links') or [] if link.get('path')]
    folder = str((project or {}).get('folder') or '')
    if not links:
        return ''
    lines = ['\n## Work linked to this project',
             f"The user linked these to the project “{project.get('name', '')}”: they are parts of the same work. "
             "Read what you need from them for context (the code, the paper, the figures, the notes) and keep them "
             "consistent with each other; change one only when the task is about it."]
    if folder:
        lines.append(f'- Project folder: `{folder}`')
    for link in links:
        here = '' if Path(link['path']).exists() else ' (not found any more)'
        lines.append(f"- {KINDS.get(link.get('kind'), 'Folder')}: {link.get('name') or Path(link['path']).name} — "
                     f"`{link['path']}`{here}")
    return '\n'.join(lines)


def roots(project: dict | None) -> list[Path]:
    """The folders the project's chats may also work in: its own folder and the linked work that exists."""
    out = []
    folder = str((project or {}).get('folder') or '')
    if folder and Path(folder).expanduser().is_dir():
        out.append(Path(folder).expanduser().resolve())
    for link in (project or {}).get('links') or []:
        p = Path(str(link.get('path') or ''))
        if p.is_dir():
            out.append(p.resolve())
    return out


def candidates(engine) -> list[dict]:
    """Everything that can be linked: the LaTeX documents, presentations, posters, CAD parts and Code folders."""
    out = []
    docs = getattr(engine, 'documents', None)

    def add(kind, path, name, modified=0.0):
        if path:
            out.append({'kind': kind, 'path': _resolved(path), 'name': str(name or Path(path).name),
                        'modified': float(modified or 0)})
    errors = []
    if docs is not None:
        try:                       # 0.31.4: the recent ones too (a LaTeX project opened from a Code folder)
            got = docs.latex_overview()
            for p in (got.get('projects') or []) + (got.get('recent') or []):
                add('latex', p['path'], p.get('name'), p.get('modified'))
        except Exception as exc:
            errors.append(f'LaTeX: {exc}')
        try:
            got = docs.slides_overview()
            for d in (got.get('decks') or []) + (got.get('recent') or []):
                if d and d.get('path'):
                    add('slides', str(Path(d['path']).parent), d.get('title'), d.get('modified'))
        except Exception as exc:
            errors.append(f'Presentations: {exc}')
        try:
            from .documents import poster
            for p in poster.list_projects(docs.conf()):
                add('poster', p['path'], p.get('title'), p.get('modified'))
        except Exception as exc:
            errors.append(f'Posters: {exc}')
        try:
            from .documents import cad, settings
            root = cad.root(settings.documents_home(docs.conf()))
            if root.is_dir():
                for p in cad.projects(root):
                    add('cad', str(root / p['project']), p.get('title') or p['project'], p.get('modified'))
        except Exception as exc:
            errors.append(f'CAD: {exc}')
    code = getattr(engine, 'code', None)
    if code is not None:
        try:
            for f in code.state().get('folders') or []:
                add('folder', f.get('path'), f.get('name'))
        except Exception as exc:
            errors.append(f'Code: {exc}')
    if errors:
        import logging
        logging.getLogger(__name__).warning('linkable work not all listed: %s', '; '.join(errors))
    seen, unique = set(), []
    for c in out:
        if c['path'] not in seen:
            seen.add(c['path'])
            unique.append(c)
    return unique
