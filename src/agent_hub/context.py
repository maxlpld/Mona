"""Instructions sent with every conversation of the hub (Qt-free).

The host's own context (for SPM Studio: folders, guides, literature, editors) comes first, unchanged;
the hub adds: the project, the access rules of this conversation, how approvals work, GitHub, and how the
agent may propose to move the chat to another project.
"""
from __future__ import annotations

import re
from pathlib import Path

MOVE_TAG = re.compile(r'<spm-hub\s+move\s*=\s*"([^"]{1,80})"\s*/?>', re.I)


# 0.19: how every agent and model works in Mona — the same method whichever one answers
WORKING_METHOD_TOOLS = """
## How to work
1. Understand the request before acting. When it can be read in two ways and a wrong guess would cost the user
   work, ask one short question; otherwise say the assumption you make in one line and go on.
2. Look first: read the files, data, guides (README.md of a folder) and earlier messages the task depends on. Never
   guess a file's content, an option, a function name, a number or a reference.
3. For work of more than a couple of steps, write a short plan (three to six lines), then carry it out to the end.
   A plan is not the result: do not stop after it unless you need the user's decision.
4. Change only what was asked. Keep every existing feature, option, file and behaviour unless the user asks for its
   removal; say so before you would have to break something.
5. Check your work before you answer: run it, run its tests or compile it; read the result again against the
   request. When something could not be checked, say exactly what and why.
6. Answer with the result first, in a few lines: what you did, where it is, what the user should look at or decide.
   No filler, no repetition of the request.
7. Facts: give the source (file and line, paper with DOI, page) for what you state; say "I am not sure" rather than
   fill a gap. Never invent a citation, a measurement or the outcome of a command you did not run.
8. Keep the context small (everything you read stays in it for the rest of the chat): search (grep, rg) and read
   only the lines you need (offset and limit), never a whole long file, log or data file. Do not open a PDF with the
   file reader: take its text with pdftotext (only the pages needed) or render just the pages you must see at low
   resolution (`pdftoppm -r 60 -f N -l N -png`). Look at a picture only when its look matters, one at a time, at a
   reduced size. Ask literature searches for a few results, and hand wide searches over many files to a helper
   agent (its reading does not fill this chat). Do not read again what you already read in this chat."""
WORKING_METHOD_CHAT = """
## How to answer
1. Answer the question that was asked, result first, then the reasoning in as few steps as it needs.
2. When the request can be read in two ways and it matters, ask one short question; otherwise state your
   assumption in one line and answer.
3. Reason step by step for calculations, comparisons and decisions, and check the result (units, orders of
   magnitude, a second way) before you give it.
4. Say "I am not sure" rather than fill a gap: never invent a citation, a number, a quotation or a fact.
5. Keep what the user gave you intact when you rewrite or correct: change only what was asked."""


def app_folders() -> list[Path]:
    from .host import current
    try:
        return [Path(p) for p in current().app_folders()]
    except Exception:
        return []


def workspace_for(project: dict | None, hub_root: Path) -> Path:
    """The project's working folder: a host folder (e.g. SPM Studio scripts), a custom absolute folder, or
    the hub's own ``workspaces/<project>`` folder."""
    from .host import current
    key = (project or {}).get('folder', '') or 'general'
    try:
        folder = current().workspace(key)
        if folder:
            Path(folder).mkdir(parents=True, exist_ok=True)
            return Path(folder)
    except Exception:
        pass
    if key != 'general':
        folder = Path(key).expanduser()
        if folder.is_absolute():
            folder.mkdir(parents=True, exist_ok=True)
            return folder
    slug = re.sub(r'[^a-z0-9]+', '-', (project or {}).get('id', 'general').lower()).strip('-') or 'general'
    folder = Path(hub_root) / 'workspaces' / slug
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _public_context(workspace: Path, tools: bool) -> str:
    from .host import current
    try:
        return current().base_context(workspace, tools) or ''
    except Exception:
        return ''


def hub_text(project: dict | None, projects: list[dict], conf: dict, roots: list[Path], tools: bool,
             github_login: str = '', github_text: str = '', setup_text: str = '') -> str:
    name = (project or {}).get('name', 'No project (unsorted chats)')
    from .host import current
    host_label = current().label
    intro = ('You run in Mona, the user\'s general assistant'
             + (f' (inside {host_label})' if host_label not in ('Agent Hub', 'Mona') else '') +
             '. You help with science, programming, writing and everyday tasks: e-mails and letters (write drafts '
             'the user copies), administrative questions, planning, translations, research. Answer in the '
             'language the user writes in.')
    parts = ['# Mona — this conversation', intro,
             f'\n## Project: {name}']
    if project and project.get('instructions'):
        parts.append(project['instructions'].strip())
    if project and project.get('notes', '').strip():
        parts.append('Project notes from the user (remember them in this project):\n' + project['notes'].strip())
    if tools:
        parts.append('\n## Access in this conversation')
        if conf.get('full_access'):
            parts.append('FULL ACCESS is on: your file and shell tools run without asking the user. Still never '
                         'delete data the user did not ask you to delete, and never touch credentials.')
        else:
            parts.append('You may create and change files without asking in:\n' +
                         '\n'.join(f'- `{r}`' for r in roots) +
                         '\nReading, searching and check commands (ls, git status, py_compile …) never need '
                         'approval. For anything else (other commands, git push, deleting, files elsewhere) '
                         'simply use the tool: Mona shows the request to the user (Allow / Always allow '
                         '/ Deny) and waits for the answer.')
        parts.append('Never tell the user you are "not allowed" to work somewhere before trying the tool. If an '
                     'action is denied, say what you wanted to do and why; the user can widen the access in '
                     'Mona › Settings › Permissions.')
    else:
        parts.append('\n## No file or shell tools in this conversation\nThis model answers in chat only. Give '
                     'complete file contents the user can copy, or suggest switching this chat to an agent '
                     '(Claude Code, Codex) with the model picker of the message box.')
    parts.append(WORKING_METHOD_TOOLS if tools else WORKING_METHOD_CHAT)
    others = [p['name'] for p in projects if not project or p['id'] != project.get('id')]
    if others:
        parts.append('\n## Keeping chats sorted\nIf this conversation clearly belongs to another project, write '
                     'on a line of its own: `<spm-hub move="Project name"/>` (one of: ' +
                     '; '.join(others[:20]) + '). Mona moves the chat (after asking the user unless '
                     'automatic sorting is on). Do it at most once and only when it is obvious.')
    if tools and github_text:
        parts.append('\n' + github_text)
    if setup_text:
        parts.append('\n' + setup_text)
    return '\n'.join(parts)


def build(chat: dict, project: dict | None, projects: list[dict], conf: dict, hub_root: Path,
          workspace: Path, roots: list[Path], tools: bool, github_text: str = '', setup_text: str = '') -> Path:
    base = _public_context(workspace, tools) if tools else ''
    if tools and not base:                          # 0.17: running on its own; a host's folders and guides still known
        try:
            from .host import host_folders_text
            base = host_folders_text(hub_root)
        except Exception:
            base = ''
    text = (base + '\n\n' if base else '') + hub_text(project, projects, conf, roots, tools,
                                                      github_text=github_text, setup_text=setup_text)
    folder = Path(hub_root) / 'context'
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{chat['id']}.md"
    target.write_text(text, encoding='utf8')
    return target


def recap(messages: list[dict], limit_chars: int = 9000) -> str:
    """The conversation so far, for a model that did not see it (switched backend)."""
    kept, size = [], 0
    for m in reversed([m for m in messages if m.get('role') in ('user', 'assistant')]):
        text = m['content'].strip()
        if len(text) > 2500:
            text = text[:2500] + ' […]'
        size += len(text)
        if size > limit_chars and kept:
            break
        kept.append(('User' if m['role'] == 'user' else 'Assistant') + ': ' + text)
    if not kept:
        return ''
    return ('[Conversation so far in this chat, answered by another model — continue from it]\n' +
            '\n\n'.join(reversed(kept)) + '\n[End of the conversation so far]\n\n')


def find_moves(reply: str) -> list[str]:
    return MOVE_TAG.findall(reply or '')


def strip_tags(reply: str) -> str:
    return MOVE_TAG.sub('', reply or '').strip()
