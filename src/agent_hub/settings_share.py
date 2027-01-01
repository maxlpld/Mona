"""Export and import Mona's settings (0.14), to share them with someone or bring them to another installation.

The file holds the settings and Purrview's settings, never:
* personal data: names, addresses, server names, folders, accounts, the e-mail for paper sources, the library login
  and proxy, Zotero library ids, the printer and devices of this computer;
* secrets: they are in the vault and the keyring, never in the settings;
* permissions: what agents may do without asking (full access, the always-allow rules, the Code page from paired
  devices, listening on the network). An imported file never grants an agent more than it had.
Purrview's interests (keywords, authors, journals, feeds) say what you research: only with ``interests``.
"""
from __future__ import annotations

import datetime as dt

FORMAT = 'mona-settings'

# kept out of every file, and ignored when a file has them (personal, this computer, internal, permissions)
PRIVATE = {
    # personal or this computer
    'extra_folders', 'zotero_library_id', 'zotero_data_dir', 'code_python', 'voice_device',
    'remote_url', 'serve_hosts', 'server_port', 'worktrees_root', 'repos_root', 'ci_command', 'mcp_servers',
    'file_search_roots', 'todo_default_list', 'mode', 'first_run_done', 'keep_running', 'todo_panel_width',
    'recent_models',
    # internal one-time markers
    'code_remote_0132',
    # permissions: decided on each installation, never by a file
    'access_mode', 'full_access', 'always_rules', 'code_remote', 'listen_everywhere', 'listen_everywhere_acknowledged',
}
PAPER_PRIVATE = {'contact_email', 'library_proxy', 'library_username', 'printer', 'suggest_projects', 'seed_dois'}
PAPER_INTERESTS = {'focus', 'keywords', 'interests', 'authors', 'muted', 'arxiv_categories', 'journals', 'rss_feeds'}


def export(conf: dict, paper: dict, interests: bool = False, version: str = '') -> dict:
    from . import settings as main_settings
    from .newspaper import settings as paper_settings
    out_main = {k: v for k, v in (conf or {}).items() if k in main_settings.DEFAULTS and k not in PRIVATE}
    skip = PAPER_PRIVATE | (set() if interests else PAPER_INTERESTS)
    out_paper = {k: v for k, v in (paper or {}).items() if k in paper_settings.DEFAULTS and k not in skip}
    return {'format': FORMAT, 'version': 1, 'mona': version, 'exported': dt.date.today().isoformat(),
            'interests': bool(interests), 'settings': out_main, 'newspaper': out_paper}


def read(data) -> tuple[dict, dict]:
    """The settings of a file that can be applied: (main, newspaper). Anything private or unknown is left out."""
    from . import settings as main_settings
    from .newspaper import settings as paper_settings
    if not isinstance(data, dict) or data.get('format') != FORMAT:
        raise ValueError('this is not a Mona settings file (Settings › General › Export settings makes one)')
    main = data.get('settings') if isinstance(data.get('settings'), dict) else {}
    paper = data.get('newspaper') if isinstance(data.get('newspaper'), dict) else {}
    main = {k: v for k, v in main.items() if k in main_settings.DEFAULTS and k not in PRIVATE}
    paper = {k: v for k, v in paper.items() if k in paper_settings.DEFAULTS and k not in PAPER_PRIVATE}
    return main, paper


def changes(current: dict, incoming: dict) -> list[str]:
    return sorted(k for k, v in incoming.items() if current.get(k) != v)


def labels(keys) -> dict:
    """The names Settings shows for these keys (for the import dialog)."""
    from . import settings_layout
    out = {}
    for k in keys:
        entry = settings_layout.SETTINGS.get(k)
        out[k] = entry[2] if entry else k.replace('_', ' ').capitalize()
    return out
