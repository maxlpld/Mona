"""What the offline copy holds: the same rules on the server and on this computer."""
from __future__ import annotations

import re

# The parts of the documents folder, each can be left out of the offline copy (Settings in the sync pop-up)
AREAS = {'LaTeX': 'LaTeX', 'Presentations': 'Presentations', 'Posters': 'Posters and abstracts', 'CAD': 'CAD parts',
         'Boards': 'Boards', 'Astrophoto': 'Astrophoto', 'Templates': 'Templates', 'Apps': 'Apps'}
SKIP_DIRS = {'.spm_build', '.git', '__pycache__', 'node_modules', '.Trash-sync', '.mona-sync', '.cache', '.venv',
             'venv', '.ipynb_checkpoints', '.idea', '.pytest_cache'}
SKIP_DIR_RE = re.compile(r'^(_minted.*|\.import-.*|\.~.*)$')
SKIP_FILE_RE = re.compile(
    r'(\.part|\.tmp|\.swp|~|\.DS_Store|\.aux|\.log|\.fls|\.fdb_latexmk|\.synctex(\.gz)?|\.xdv|\.out|\.toc|\.lof|'
    r'\.lot|\.nav|\.snm|\.bcf|\.run\.xml|\.blg|\.pyc)$|^\.~lock\.|^\.preview_', re.I)
# 0.27: raw planet videos stay on the device that filmed them — never sent to the server, never fetched from it
VIDEO_RE = re.compile(r'\.(ser|avi|mp4|mov|mkv|m4v|webm|mjpe?g)$', re.I)


# 0.31.9: the rest of Mona's data that the offline copy holds (chats and their files, projects, notes, to-do,
# calendar, Purrview, Purrsuit, agents, skills …) — never the engine's own folder (device tokens), secrets, caches,
# work folders or uploads in progress
DATA_TOP = {'chats', 'projects.json', 'organizer', 'files', 'newspaper', 'learn', 'skills', 'agents', 'crew',
            'profile.json', 'reminders.json', 'suggestions.json', 'themes', 'apps', 'context',
            'images'}          # 0.32.1: the layers and the versions of the pictures edited (the same id on every computer)
DATA_SKIP_RE = re.compile(r'(\.lock|\.json\.tmp|\.bak)$|(^|/)(secrets?|tokens?|vault|oauth)[^/]*$', re.I)
# The record stores merged record by record (never copied over the other side's file)
RECORD_STORES = {'projects': 'projects.json', 'notes': 'organizer/notes.json', 'todo': 'organizer/todo.json',
                 'calendar': 'organizer/calendar.json'}


def wanted(rel: str, *, root_id: str = 'documents', areas: set[str] | None = None) -> bool:
    parts = rel.split('/')
    if root_id == 'data':
        if parts[0] not in DATA_TOP or DATA_SKIP_RE.search(rel):
            return False
    if any(p in SKIP_DIRS or SKIP_DIR_RE.match(p) for p in parts[:-1]):
        return False
    name = parts[-1]
    if SKIP_FILE_RE.search(name) or VIDEO_RE.search(name):
        return False
    if root_id == 'documents' and areas is not None:
        top = parts[0] if len(parts) > 1 else ''
        if top in AREAS and top not in areas:
            return False
    return True
