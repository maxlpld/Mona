"""Chat commands: a message that starts with ``/`` (Qt-free, 0.12).

Typed at the start of a message (the message box suggests them after ``/``), and listed in Settings › Commands.
Commands work the same from every device because the engine reads them:

* **Send to** — ``/claude``, ``/codex``, ``/local``: this message goes to that agent (like ``@claude``). 0.24: the
  Auto commands (``/auto``, ``/quick``, ``/deep``) and ``/pi`` were removed with the automatic model choice.
* **Research** — ``/research``: the Searcher, Reader, Synthesist and Reviewer agents answer, with the user's Zotero library and Consensus first;
  ``/zotero`` and ``/consensus``: Mona runs that search itself and shows the result (no model, no tokens).
* **Organise** — ``/note`` and ``/todo`` file the rest of the message as a note or a task.
* **Chat** — ``/new``, ``/brainstorm``, ``/context``, ``/compact``, ``/help`` are handled by the page (0.27: context
  and compact).

``parse(text)`` returns what the engine does with a message, or None when it is not a command.
"""
from __future__ import annotations

import re

# name, arguments, what it does, group, handled by ('engine' or 'page')
CATALOG = [
    ('claude', '<message>', 'Send this message to Claude Code.', 'Send to', 'engine'),
    ('codex', '<message>', 'Send this message to Codex (ChatGPT).', 'Send to', 'engine'),
    ('local', '<message>', 'Send this message to a local model on this computer.', 'Send to', 'engine'),
    ('research', '<question>', 'The Searcher, Reader, Synthesist and Reviewer agents answer: your Zotero library and Consensus first, then the web, '
     'with exact citations.', 'Research', 'engine'),
    ('zotero', '<words>', 'Search your Zotero library and show the matches (no model, no tokens).', 'Research',
     'engine'),
    ('consensus', '<question>', 'Search peer-reviewed papers with Consensus and show the result (no model).',
     'Research', 'engine'),
    ('note', '<text>', 'Save the text as a new note.', 'Organise', 'engine'),
    ('todo', '<task>', 'Add the task to your to-do list.', 'Organise', 'engine'),
    ('new', '', 'Start a new chat.', 'Chat', 'page'),
    ('brainstorm', '', 'Turn brainstorming (ideas only, nothing is run) on or off for this chat.', 'Chat', 'page'),
    ('context', '', 'Show how full the context of this chat is, and compact it.', 'Chat', 'page'),
    ('compact', '', 'Compact this chat: Mona writes a summary, updates the project notes and continues from it with a '
     'fresh context.', 'Chat', 'page'),
    ('help', '', 'Show every command (Settings › Commands).', 'Chat', 'page'),
]
SEND_TO = {'claude': 'claude', 'codex': 'codex', 'local': 'local'}
RESEARCH_AGENTS = ['searcher', 'reader', 'synthesist', 'reviewer']
ALIASES = {'cc': 'claude', 'chatgpt': 'codex', 'gpt': 'codex', 'r': 'research', 'z': 'zotero', 'task': 'todo', 'notes': 'note'}
_COMMAND = re.compile(r'^\s*/([a-z][a-z-]{0,15})(?=\s|$)\s*(.*)$', re.I | re.S)

RESEARCH_HINT = ('[Research request — Searcher finds sources, Reader reads them faithfully, Synthesist connects them, '
                 'Reviewer checks every claim. {sources}Give exact citations (authors, year, '
                 'title, DOI or link) and never invent one; say "abstract only" when you did not read the full '
                 'text.]\n\n')
_RESEARCH_WORDS = re.compile(r'\b(papers?|literature|references?|citations?|sources?|studies|study|preprints?|'
                             r'arxiv|doi|state of the art|prior work|review article|peer[- ]reviewed|zotero|'
                             r'consensus|bibliograph\w*|état de l\'art|articles? scientifiques?|littérature)\b', re.I)


def catalog() -> list[dict]:
    return [{'name': '/' + name, 'args': args, 'description': text, 'group': group, 'handled_by': by}
            for name, args, text, group, by in CATALOG]


def names() -> list[str]:
    return [c[0] for c in CATALOG]


def research_hint(conf: dict) -> str:
    sources = []
    if conf.get('zotero_enabled'):
        sources.append("the user's Zotero library")
    if conf.get('consensus_enabled'):
        sources.append('Consensus')
    first = ('Search ' + ' and '.join(sources) + ' first (the research tools of this chat). ') if sources else ''
    return RESEARCH_HINT.format(sources=first)


def wants_research(text: str) -> bool:
    """A message that asks for papers or sources (used when Settings › Research sources › automatic is on)."""
    return bool(_RESEARCH_WORDS.search(str(text or '')))


def parse(text: str) -> dict | None:
    """What a command message asks for, or None.

    ``{'command': name, 'rest': text after it, 'action': ...}`` with action:
    ``send`` (``target``), ``research``, ``search`` (``source``),
    ``note``, ``todo``, ``page`` (handled by the page; the engine leaves it alone), ``unknown``.
    """
    m = _COMMAND.match(str(text or ''))
    if not m:
        return None
    name = m.group(1).lower()
    name = ALIASES.get(name, name)
    rest = m.group(2).strip()
    out = {'command': name, 'rest': rest}
    if name in SEND_TO:
        return dict(out, action='send', target=SEND_TO[name])
    if name == 'research':
        return dict(out, action='research')
    if name in ('zotero', 'consensus'):
        return dict(out, action='search', source=name)
    if name in ('note', 'todo'):
        return dict(out, action=name)
    if name in ('new', 'brainstorm', 'help', 'context', 'compact'):
        return dict(out, action='page')
    return dict(out, action='unknown')


def format_zotero(items: list[dict]) -> str:
    if not items:
        return 'Nothing in your Zotero library matches.'
    lines = [f'**Zotero** — {len(items)} match' + ('es' if len(items) != 1 else '') + ':']
    for it in items:
        who = it.get('creators', '')
        year = it.get('year', '')
        link = f"https://doi.org/{it['doi']}" if it.get('doi') else it.get('url', '')
        title = it.get('title') or '(no title)'
        lines.append(f"- {who + ' ' if who else ''}{'(' + year + ') ' if year else ''}*{title}*"
                     f"{', ' + it['publication'] if it.get('publication') else ''}"
                     f"{' — ' + link if link else ''} `{it.get('key', '')}`")
    return '\n'.join(lines)
