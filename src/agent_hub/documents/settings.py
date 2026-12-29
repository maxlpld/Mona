"""Preferences of Mona's LaTeX and presentation pages (0.18, moved from SPM Studio with the same options).

Stored as JSON in ``<data>/documents/settings.json`` of the engine, so every device (computer, phone) sees the same
ones. Secrets (the Overleaf Git token) go to the keyring or the engine's vault, never to this file.

Projects live in ``<documents>/LaTeX/<Project>/``, ``<documents>/Presentations/<Deck>/`` and (0.21)
``<documents>/Posters/<Project>/``; ``<documents>`` is
``~/Documents/Mona`` on a computer with a Documents folder, else ``<data>/documents`` (the server).
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

ENGINES = ('latexmk', 'pdflatex', 'xelatex', 'lualatex', 'tectonic')
ENGINE_LABELS = {'latexmk': 'latexmk (pdfLaTeX, runs BibTeX/Biber automatically)',
                 'pdflatex': 'pdfLaTeX', 'xelatex': 'XeLaTeX', 'lualatex': 'LuaLaTeX',
                 'tectonic': 'Tectonic'}
SLIDE_SIZES = {'16:9': (960.0, 540.0), '4:3': (960.0, 720.0), '16:10': (960.0, 600.0)}
# 0.21: posters are one-page decks. Their paper (millimetres) decides the page of the PDF; on the page a poster is
# 960 points wide like a slide, so the same editor, items and templates work.
POSTER_PAPER = {'A0 portrait': (841.0, 1189.0), 'A0 landscape': (1189.0, 841.0), 'A1 portrait': (594.0, 841.0),
                'A1 landscape': (841.0, 594.0), '36 x 48 in': (914.4, 1219.2), '48 x 36 in': (1219.2, 914.4)}
POSTER_SIZES = {name: (960.0, round(960.0 * h / w, 2)) for name, (w, h) in POSTER_PAPER.items()}
ALL_SIZES = {**SLIDE_SIZES, **POSTER_SIZES}

DEFAULTS = {
    'documents_root': '',           # '' → ~/Documents/Mona, or <data>/documents without a Documents folder
    'author': '',                   # {{author}} of new LaTeX projects
    'latex_engine': 'latexmk',
    'latex_autocompile': True,
    'latex_autocompile_delay_ms': 1200,
    'latex_autosave': True,
    'latex_figures_folder': 'figures',
    'latex_grammar': True,          # 0.31.6: spelling and grammar underlined in the LaTeX editor
    'latex_grammar_language': 'auto',
    'latex_grammar_server': '',     # '' → the public checking service; your own server's address works too
    'latex_grammar_mother': '',     # your mother tongue (e.g. fr): false friends are flagged too
    'latex_font_size': 11,
    'latex_wrap': True,
    'latex_default_template': 'Article',
    'slides_default_template': 'Clean_Light',
    'slides_size': '16:9',
    'slides_autosave': True,
    'abstract_default_template': 'Conference_Abstract',   # 0.21: the Poster page
    'poster_default_template': 'Clean',
    'poster_size': 'A0 portrait',
    'formula_preamble': '\\usepackage{amsmath,amssymb,bm}\n\\usepackage{siunitx}',
    'formula_autorender': True,
    'latex_auto_install': True,     # 0.22: no LaTeX where Mona runs → its own engine is installed by itself, once
    'latex_auto_tried': False,
    'overleaf_server': 'https://www.overleaf.com',
    'overleaf_git_url': '',         # '' → derived from the server (git.overleaf.com for overleaf.com)
    'overleaf_projects': [],        # [{"name": ..., "id": ..., "url": ...}]
    'overleaf_last_project': '',
    'overleaf_last_folder': 'figures',
    'recent_latex': [],
    'recent_slides': [],
    'migrated_from': [],            # folders of SPM Studio whose projects were copied here
}
MAX_RECENT = 12
TOKEN_NAME = 'documents.overleaf_git_token'

_root: Path | None = None
_lock = threading.Lock()


def configure(data_root) -> None:
    """The engine's data folder (called by the engine before anything else here)."""
    global _root
    _root = Path(data_root)
    from . import tex
    tools = str(_root / 'tools')                           # 0.20: Mona's own LaTeX engine, when it installed one
    if tools not in tex.EXTRA_DIRS:
        tex.EXTRA_DIRS.insert(0, tools)


def data_root() -> Path:
    if _root is not None:
        return _root
    from ..engine.runner import data_root as default_root
    return Path(default_root())


def _config_file() -> Path:
    return data_root() / 'documents' / 'settings.json'


def load() -> dict:
    data = dict(DEFAULTS)
    try:
        stored = json.loads(_config_file().read_text(encoding='utf8'))
        if isinstance(stored, dict):
            for key, value in stored.items():
                if key in DEFAULTS and (type(value) is type(DEFAULTS[key])
                                        or (isinstance(DEFAULTS[key], (int, float)) and isinstance(value, (int, float))
                                            and not isinstance(value, bool))):
                    data[key] = value
    except (OSError, ValueError):
        pass
    if data['latex_engine'] not in ENGINES:
        data['latex_engine'] = 'latexmk'
    if data['slides_size'] not in SLIDE_SIZES:
        data['slides_size'] = '16:9'
    if data['poster_size'] not in POSTER_SIZES:
        data['poster_size'] = 'A0 portrait'
    return data


def save(data: dict) -> dict:
    with _lock:
        merged = load()
        for key, value in data.items():
            if key in DEFAULTS:
                merged[key] = value
        path = _config_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + '.tmp')
        temp.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + '\n', encoding='utf8')
        os.replace(temp, path)
        return merged


def update(**changes) -> dict:
    return save(changes)


def documents_home(conf: dict | None = None) -> Path:
    conf = conf or load()
    if conf.get('documents_root'):
        return Path(conf['documents_root']).expanduser()
    docs = Path.home() / 'Documents'
    if docs.is_dir() and os.access(docs, os.W_OK):
        return docs / 'Mona'
    return data_root() / 'documents'


def latex_root(conf: dict | None = None) -> Path:
    return documents_home(conf) / 'LaTeX'


def slides_root(conf: dict | None = None) -> Path:
    return documents_home(conf) / 'Presentations'


def posters_root(conf: dict | None = None) -> Path:
    return documents_home(conf) / 'Posters'


def templates_root(conf: dict | None = None) -> Path:
    return documents_home(conf) / 'Templates'


def cache_dir() -> Path:
    d = data_root() / 'cache'
    d.mkdir(parents=True, exist_ok=True)
    return d


def add_recent(kind: str, path) -> list:
    key = 'recent_latex' if kind == 'latex' else 'recent_slides'
    path = str(Path(path).expanduser())
    items = [p for p in load()[key] if p != path]
    items.insert(0, path)
    save({key: items[:MAX_RECENT]})
    return items[:MAX_RECENT]


def recent(kind: str) -> list[Path]:
    key = 'recent_latex' if kind == 'latex' else 'recent_slides'
    return [Path(p) for p in load()[key] if Path(p).exists()]


# ---- the Overleaf token: keyring, else the engine's vault (never this file)
def get_token() -> str:
    try:
        from ..agents.security import CredentialStore
        return CredentialStore().get(TOKEN_NAME) or ''
    except Exception:
        return ''


def set_token(token: str) -> str:
    from ..agents.security import CredentialStore
    token = (token or '').strip()
    store = CredentialStore()
    if not token:
        store.clear(TOKEN_NAME)
        return 'removed'
    store.put(TOKEN_NAME, token)
    return 'saved'
