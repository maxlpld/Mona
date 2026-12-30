"""0.26: what an agent is doing, as short plain steps for the chat: a title ("Reading chat.js"), one line of detail (the
command, the pattern), how long it took and the start of its result. Both agents\' events are reduced to the same form."""
from __future__ import annotations

import json
import re
from pathlib import PurePosixPath

LIMIT = 6000
MCP = {'model_create': 'Making a 3D model', 'model_build': 'Building the 3D model', 'model_state': 'Looking at the 3D model', 'models_list': 'Looking at your models', 'app_show': 'Opening the app',
       'app_check': 'Checking the app', 'app_state': 'Using the app', 'terminal_read': 'Reading the terminal', 'terminal_run': 'Running a command in the terminal', 'board_draw': 'Drawing on the board', 'board_read': 'Reading the board',
       'printers_list': 'Looking at the printers', 'printer_camera': 'Looking through the camera', 'printer_control': 'Talking to the printer', 'slice': 'Slicing the model', 'print_start': 'Starting the print',
       'telescope_look': 'Looking through the telescope', 'telescope_targets': 'Seeing what is up tonight', 'telescope_point': 'Pointing the telescope', 'telescope_camera': 'Adjusting the camera',
       'telescope_mosaic': 'Working on the mosaic', 'telescope_stack': 'Adding the capture to a project',
       'astro_list': 'Looking at your sky pictures', 'astro_look': 'Looking at the picture', 'astro_edit': 'Editing the picture', 'astro_import': 'Bringing in the picture', 'astro_stack': 'Stacking the video',
       'images_list': 'Looking at your pictures', 'image_look': 'Looking at the picture and your sketch', 'image_edit': 'Working on the picture', 'image_open': 'Opening the picture', 'image_commands': 'Looking at the editor\'s tools', 'image_run': 'Using the picture editor',
       'zotero_search': 'Searching your Zotero library', 'zotero_item': 'Reading a Zotero item', 'zotero_fulltext': 'Reading a paper', 'consensus_search': 'Searching Consensus',
       'notes_list': 'Looking at your notes', 'note_read': 'Reading a note', 'note_create': 'Writing a note', 'note_update': 'Changing a note'}
KINDS = {'read': 'file', 'edit': 'edit', 'run': 'script', 'search': 'search', 'web': 'web', 'tool': 'tool', 'agent': 'agent', 'plan': 'plan', 'other': 'tool'}


def _name(path) -> str:
    return PurePosixPath(str(path or '').replace('\\', '/')).name or str(path or '')


def _cut(s, n=LIMIT) -> str:
    s = str(s or '')
    return s if len(s) <= n else s[:n] + '\n…'


def describe(tool: str, a: dict) -> dict:
    """{kind, title, detail} of a tool call (Claude Code names; Codex items are translated to them)."""
    a = a if isinstance(a, dict) else {}
    t = str(tool or '')
    low = t.lower()
    path = a.get('file_path') or a.get('path') or a.get('notebook_path') or ''
    if low.startswith('mcp__') or a.get('_mcp'):
        name = t.split('__')[-1]
        title = MCP.get(name) or name.replace('_', ' ').capitalize()
        for k in ('title', 'project', 'printer', 'query', 'command', 'path', 'action'):
            if a.get(k):
                return {'kind': 'tool', 'title': title, 'detail': str(a[k])[:300]}
        return {'kind': 'tool', 'title': title, 'detail': ''}
    if low in ('read', 'notebookread'):
        return {'kind': 'read', 'title': 'Reading ' + _name(path), 'detail': str(path)}
    if low == 'write':
        return {'kind': 'edit', 'title': 'Writing ' + _name(path), 'detail': str(path), 'body': _cut(a.get('content'))}
    if low in ('edit', 'multiedit', 'notebookedit'):
        body = ''
        for e in a.get('edits') or [a]:
            old, new = str(e.get('old_string') or ''), str(e.get('new_string') or e.get('new_source') or '')
            body += '\n'.join(['- ' + x for x in old.splitlines()] + ['+ ' + x for x in new.splitlines()]) + '\n'
        return {'kind': 'edit', 'title': 'Changing ' + _name(path), 'detail': str(path), 'body': _cut(body)}
    if low in ('bash', 'shell', 'bashoutput'):
        cmd = str(a.get('command') or '')
        first = re.split(r'[\s;|&]+', cmd.strip())[0].rsplit('/', 1)[-1] if cmd.strip() else ''
        script = first in ('python', 'python3', 'node', 'bash', 'sh', 'uv', 'npx', 'deno', 'ruby', 'perl') or '\n' in cmd
        return {'kind': 'run', 'title': str(a.get('description') or ('Running a script' if script else 'Running a command'))[:120], 'detail': cmd.split('\n')[0][:300], 'body': _cut(cmd) if '\n' in cmd or len(cmd) > 300 else ''}
    if low in ('grep', 'glob', 'ls'):
        return {'kind': 'search', 'title': 'Looking through the files', 'detail': str(a.get('pattern') or path or '')[:300]}
    if low == 'websearch':
        return {'kind': 'web', 'title': 'Searching the web', 'detail': str(a.get('query') or '')[:300]}
    if low == 'webfetch':
        return {'kind': 'web', 'title': 'Reading a web page', 'detail': str(a.get('url') or '')[:300]}
    if low in ('todowrite', 'taskcreate', 'taskupdate', 'update_plan'):
        todos = a.get('todos') or a.get('items') or []
        now = next((str(x.get('activeForm') or x.get('content') or x.get('text')) for x in todos if isinstance(x, dict) and x.get('status') == 'in_progress'), '')
        body = '\n'.join(('[x] ' if x.get('status') == 'completed' or x.get('completed') else '[ ] ') + str(x.get('content') or x.get('text') or '') for x in todos if isinstance(x, dict))
        return {'kind': 'plan', 'title': 'Planning', 'detail': now or str(a.get('subject') or ''), 'body': _cut(body)}
    if low in ('task', 'agent'):
        return {'kind': 'agent', 'title': 'Asking a helper', 'detail': str(a.get('description') or a.get('subagent_type') or '')[:300], 'body': _cut(a.get('prompt'), 2000)}
    if low == 'skill':
        return {'kind': 'tool', 'title': 'Using a skill', 'detail': str(a.get('skill') or a.get('command') or '')}
    if low == 'toolsearch':
        return {'kind': 'tool', 'title': 'Choosing a tool', 'detail': str(a.get('query') or '')[:200]}
    return {'kind': 'other', 'title': t or 'Working', 'detail': (json.dumps(a, ensure_ascii=False)[:300] if a else '')}


def result_text(content) -> str:
    """The readable part of a tool result (pictures are named, not copied)."""
    if isinstance(content, str):
        return _cut(content)
    out = []
    for c in content if isinstance(content, list) else []:
        if isinstance(c, dict):
            out.append(str(c.get('text') or '') if c.get('type') == 'text' else '[picture]' if c.get('type') == 'image' else '')
    return _cut('\n'.join(x for x in out if x))


def summary(steps: list[dict]) -> str:
    """"Ran 2 scripts · 5 steps" """
    n = [s for s in steps if s.get('kind') != 'thought']
    runs, edits, web = (sum(1 for s in n if s['kind'] == k) for k in ('run', 'edit', 'web'))
    files = len({s.get('detail') for s in n if s['kind'] == 'edit'})
    parts = []
    if runs:
        parts.append('Ran a script' if runs == 1 else f'Ran {runs} scripts')
    if edits:
        parts.append(('changed ' if parts else 'Changed ') + ('a file' if files == 1 else f'{files} files'))
    if web and len(parts) < 2:
        parts.append(('searched' if parts else 'Searched') + ' the web')
    if not parts:
        first = next((s['title'] for s in n if s['kind'] == 'tool'), '')
        parts.append(first or ('Looked at the files' if n else 'Thought about it'))
    return ', '.join(parts) + (f" · {len(n)} step{'s' if len(n) != 1 else ''}" if n else '')
