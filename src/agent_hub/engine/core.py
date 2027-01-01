"""The engine: one ``Run`` per open chat, approvals any paired client can answer, queue, capacity, usage.

A Qt-free port of ``agent_hub.core`` (the native interface's engine, kept unchanged): the same scheduling,
brainstorming, approval and organizer-tool logic, with every change published as a numbered event. Runs belong to
the engine, never to a window; the run table is saved, so after a restart cut-off runs are shown as
"interrupted" with a Resume action.
"""
from __future__ import annotations

import json
import re
import secrets
import socket
import socketserver
import sys
import threading
import time
from pathlib import Path

from .. import brainstorm
from .. import context as ctx
from .. import policy, scheduler
from .. import settings as hubsettings
from ..agents.security import atomic_json
from ..host import current as current_host
from ..textsafe import merge_final, plain
from .. import commands, desk_tools, mentions, usage_refresh
from .. import privacy
from ..limits import Limits, from_claude, from_codex, from_headers
from ..store import Store
from ..usage import Ledger
from . import backends as engine_backends
from .events import EventLog
from .loop import Owner, Worker, shared

HERE = Path(__file__).resolve().parents[1]
MCP = HERE / 'approval_mcp.py'
ACTIVE = ('running', 'approval')

# 0.13: a chat opened from the Code page works in the opened folder itself (no worktree)
CODE_INSTRUCTIONS = (
    '## Code page\n'
    'You are working in Mona\'s Code page, an editor open on the folder {folder}. Edit the files there directly '
    '(the user sees your changes live, line by line, and accepts or rejects each one); do not paste whole files '
    'into the reply. Messages may start with the open file, the cursor line, a selection or the console output: '
    'use them. When the folder has a .venv, run Python with it (.venv/bin/python, or .venv\\Scripts\\python.exe '
    'on Windows) and install packages into it. Keep the reply short: what you changed and why, and how to run it.')


# ====================================================================== approval socket (Claude Code MCP tool)
class ApprovalServer:
    """127.0.0.1 socket for approval_mcp.py. One JSON line in, one JSON line out; a one-time token per engine
    authenticates the caller. The request is decided on the engine loop (``on_request``)."""

    def __init__(self, loop, on_request):
        self.token = secrets.token_hex(16)
        server_self = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                try:
                    line = self.rfile.readline(2_000_000)
                    msg = json.loads(line.decode('utf8'))
                except (OSError, ValueError):
                    return
                if not isinstance(msg, dict) or not secrets.compare_digest(str(msg.get('token', '')),
                                                                         server_self.token):
                    self.wfile.write(b'{"behavior":"deny","message":"bad token"}\n')
                    return
                done = threading.Event()
                box = {}

                def reply(decision: dict):
                    if not done.is_set():
                        box['decision'] = decision
                        done.set()
                tool_input = msg.get('input') if isinstance(msg.get('input'), dict) else {}
                loop.call_soon(on_request, str(msg.get('chat', '')), str(msg.get('tool', '')), tool_input, reply)
                done.wait(24 * 3600)
                try:
                    self.wfile.write((json.dumps(box.get('decision') or {'behavior': 'deny'}) + '\n').encode('utf8'))
                except OSError:
                    pass

        class Server(socketserver.ThreadingTCPServer):
            daemon_threads = True
            allow_reuse_address = True
        self.server = Server(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True, name='approval-socket').start()

    @property
    def port(self) -> int:
        return int(self.server.server_address[1])

    def close(self):
        try:
            self.server.shutdown()
            self.server.server_close()
        except OSError:
            pass


def card_id() -> str:
    return secrets.token_hex(8)


# ====================================================================== one chat
SIGN_IN_ERRORS = ('no api key', 'api key not found', 'not logged in', 'please log in', 'login required',
                  '/login', 'invalid api key', 'authentication', 'unauthorized', 'not authenticated', 'oauth')


def sign_in_error(text: str) -> bool:
    low = str(text or '').lower()
    return any(k in low for k in SIGN_IN_ERRORS)


class Run(Owner):
    def __init__(self, engine: 'Engine', chat_id: str):
        self.engine = engine
        self.loop = engine.loop
        self.chat_id = chat_id
        self.backend = None
        self.backend_info = None
        self.state = 'idle'
        self.partial = ''
        self.error_text = ''
        self.info_text = ''
        self.model_text = ''
        self.pending_prompt = None
        self.pending_route = None
        self.pending_budget = None
        self.approvals: list[dict] = []
        self.started_at = 0.0
        self.turn = {}
        self.tool_calls = 0
        self.tool_rounds = 0
        self.tool_approvals: list[dict] = []
        self.cards: list[dict] = []
        self._workers = []
        self._access_sig = None
        self._talking = False
        self._saved_partial = 0.0

    def publish(self, event_type, /, **payload):
        return self.engine.events.publish(event_type, chat=self.chat_id, **payload)

    # ---- state
    def set_state(self, state: str):
        if state != self.state:
            self.state = state
            if state not in ACTIVE and getattr(self, '_code_folder', ''):
                folder, self._code_folder = self._code_folder, ''
                try:
                    self.engine.code.turn_finished(folder)
                except Exception:
                    pass
            if state not in ACTIVE and (self.chat.get('doc_project') or {}).get('path'):
                doc = self.chat['doc_project']           # 0.18: the page reloads what the agent changed
                try:
                    self.engine.documents.changed(doc.get('kind', ''), doc['path'], by='agent')
                except Exception:
                    pass
            self.publish('run.state', state=state)
            self.engine.state_changed(self)
            if state not in ACTIVE and state != 'queued' and getattr(self, 'added', None):
                self.loop.call_soon(self._deliver_added)   # 0.20: what the user added while the agent worked

    @property
    def group(self) -> str:
        return (self.backend_info or {}).get('group', '')

    @property
    def busy(self) -> bool:
        return self.state in ACTIVE

    @property
    def chat(self) -> dict:
        return self.engine.store.get_chat(self.chat_id) or {}

    @property
    def brainstorming(self) -> bool:
        return self.chat.get('mode') == 'brainstorm'

    def info(self, text: str):
        self.info_text = text
        self.publish('run.info', text=text)

    def snapshot(self) -> dict:
        return {'chat': self.chat_id, 'state': self.state, 'partial': self.partial if self.busy else '',
                'info': self.info_text, 'model': self.model_text, 'error': self.error_text,
                'approvals': [self._card(a) for a in self.approvals[:1]],
                'tool_approvals': [self._tool_card(t) for t in self.tool_approvals],
                'route': dict(self.pending_route, kind='route') if self.pending_route else None,
                'budget': dict(self.pending_budget, kind='budget') if self.pending_budget else None,
                'cards': list(self.cards[-10:]), 'steps': list(self.turn.get('steps', [])) if self.busy else [], 'started': self.turn.get('since', 0), 'activity': list(self.turn.get('activity', []))[-10:],
                'backend': (self.backend_info or {}).get('key', ''), 'added': self.added_public()}

    # ---- 0.20: a message sent while the agent works joins the task instead of being refused
    ADDED_PREFACE = ('(The user added this while you were working on their previous request. Take it into account: '
                     'adapt or correct what you did where it applies, do not start over, then finish the task.)\n\n')

    def add(self, text: str, requested: str, meta: dict | None = None) -> dict:
        """Keep a message for the running task: it is given to the agent as soon as the current step ends (the
        work done so far stays), or at once with ``deliver_now``."""
        if not hasattr(self, 'added') or self.added is None:
            self.added = []
        item = {'id': secrets.token_hex(5), 'text': text, 'display': (meta or {}).get('display', text),
                'requested': requested, 'meta': dict(meta or {}), 'ts': time.time()}
        self.added.append(item)
        self.publish('run.added', added=self.added_public())
        return item

    def added_public(self) -> list[dict]:
        return [{'id': a['id'], 'text': a['display']} for a in getattr(self, 'added', None) or []]

    def drop_added(self, item_id: str = '') -> None:
        self.added = [a for a in getattr(self, 'added', None) or [] if item_id and a['id'] != item_id]
        self.publish('run.added', added=self.added_public())

    def deliver_now(self) -> None:
        """Interrupt the current step and give the agent the added messages right away."""
        if not getattr(self, 'added', None):
            return
        if self.busy or self.state == 'queued':
            self._keep_added = True
            self.stop()
            self._keep_added = False
            if not self.busy:
                self.loop.call_soon(self._deliver_added)
        else:
            self._deliver_added()

    def _deliver_added(self) -> None:
        items = getattr(self, 'added', None) or []
        if not items or self.busy or self.state == 'queued' or self.pending_route is not None \
                or self.pending_budget is not None:
            return
        self.added = []
        self.publish('run.added', added=[])
        display = '\n\n'.join(a['display'] for a in items)
        text = '\n\n'.join(a['text'] for a in items)
        files = [f for a in items for f in (a['meta'].get('files') or [])]
        prompt = '\n\n'.join(a['meta'].get('prompt') or a['text'] for a in items)
        meta = {'display': display, 'prompt': self.ADDED_PREFACE + prompt, 'added': True}
        if files:
            meta['files'] = files
        if self.state == 'interrupted':
            self.set_state('idle')
        if not self.send(text, items[-1]['requested'] or self.chat.get('backend', ''), meta=meta):
            self.added = items + (self.added or [])            # could not start: kept for the next chance
            self.publish('run.added', added=self.added_public())

    # ---- sending
    def send(self, text: str, requested: str, kind: str = '', meta: dict | None = None):
        chat = self.engine.store.get_chat(self.chat_id)
        if chat is None or self.busy or self.state == 'queued':
            return False
        extra = {'kind': kind} if kind else {}
        extra.update(meta or {})
        shown = (meta or {}).get('display', text)
        command = commands.parse(shown) if not kind else None        # 0.12: "/research …", "/claude …"
        if command and command['action'] in ('search', 'note', 'todo', 'page', 'unknown'):
            message = self.engine.store.add_message(self.chat_id, 'user', text, command=command['command'], **extra)
            self.publish('chat.message', message=message)
            self.engine.chats_changed()
            self.engine.run_command(self, command)
            return True
        if command and command['action'] == 'send':
            text_for_model = command['rest'] or text
            mention = mentions.parse('@' + command['target'] + ' ' + (command['rest'] or '.'), self.engine.backends)
            extra.update(prompt=text_for_model, command=command['command'])
        else:
            mention = mentions.parse(shown, self.engine.backends) if not kind else None
        if command and command['action'] == 'research':
            extra.update(prompt=commands.research_hint(self.engine.conf) + (command['rest'] or text),
                         command=command['command'], research=True, agents=list(commands.RESEARCH_AGENTS))
        elif not command and not kind and self.engine.conf.get('research_auto', True) and \
                (self.engine.conf.get('zotero_enabled') or self.engine.conf.get('consensus_enabled')) and \
                commands.wants_research(shown):
            extra.update(prompt=commands.research_hint(self.engine.conf) + text, research=True)
        if mention:                                 # "@claude …": this message goes to the named backend
            requested = mention['key']
            extra['to'] = mention['key']
        if not kind:                                # 0.24: "@reviewer …": this message asks that agent
            named = self.engine.agents_named(shown)
            if named:
                extra['agents'] = named
        if not kind:
            self.tool_rounds = 0
        message = self.engine.store.add_message(self.chat_id, 'user', text, **extra)
        self.publish('chat.message', message=message)
        self.engine.chats_changed()
        if self.brainstorming and not self._budget_ok(requested):
            return True
        self.engine.schedule(self, requested, explicit=bool(mention))
        return True

    def regenerate(self):
        if self.busy or self.state == 'queued':
            return
        if self.engine.store.drop_last_reply(self.chat_id):
            self.engine.chats_changed(self.chat_id)
            self.engine.schedule(self, self.chat.get('backend', ''))

    def resume(self):
        """Resume after an interruption: the last user message is sent again."""
        if self.busy or self.state == 'queued':
            return False
        messages = self.chat.get('messages') or []
        if not messages:
            return False
        if messages[-1]['role'] != 'user':
            last_user = next((m for m in reversed(messages) if m['role'] == 'user'), None)
            if last_user is None:
                return False
            self.engine.store.add_message(self.chat_id, 'user', last_user['content'], kind='resume')
        self.set_state('idle')
        self.engine.schedule(self, self.chat.get('last_backend') or self.chat.get('backend', ''))
        return True

    def _budget_ok(self, requested) -> bool:
        limit = int(self.chat.get('budget') or self.engine.conf.get('brainstorm_budget_tokens', 60000))
        used = self.engine.ledger.chat_tokens(self.chat_id, mode='brainstorm')
        if limit and used >= limit:
            self.pending_budget = {'id': card_id(), 'requested': requested, 'used': used, 'limit': limit}
            self.set_state('approval')
            self.publish('budget.asked', card=dict(self.pending_budget))
            return False
        return True

    def answer_budget(self, choice: str, card: str = ''):
        pending = self.pending_budget
        if not pending or (card and card != pending['id']):
            return False
        self.pending_budget = None
        self.publish('budget.answered', id=pending['id'], choice=choice)
        if choice == 'continue':
            self.engine.store.set_meta(self.chat_id, budget=int(pending['limit'] * 1.5) + 1)
            self.set_state('idle')
            self.engine.schedule(self, pending['requested'])
        else:
            self.set_state('idle')
            self.info('Brainstorming budget reached: nothing was sent.')
        return True

    def resume_after_route(self, choice: str, card: str = ''):
        decision = self.pending_route
        if not decision or (card and card != decision.get('id')):
            return False
        self.pending_route = None
        self.publish('route.answered', id=decision.get('id'), choice=choice)
        if choice == 'alternative' and decision.get('alternative'):
            self.begin(decision['alternative'], note=f"Running on {self.engine.label(decision['alternative'])}.")
        elif choice == 'anyway':
            self.begin(decision['backend'], note='Running in parallel on the same account.')
        else:
            self.engine.enqueue(self, decision['backend'])
        return True

    def workspace(self, project) -> Path:
        """The folder the agent works in: the chat's own git worktree when the project folder is in a git
        repository (created on first use), otherwise the project folder."""
        code_folder = self.chat.get('code_folder')       # 0.13: a Code page chat works in the folder itself
        if code_folder and Path(code_folder).is_dir():
            return Path(code_folder)
        doc = (self.chat.get('doc_project') or {}).get('path')   # 0.18: a LaTeX or presentation chat
        if doc and Path(doc).is_dir():
            return Path(doc)
        worktree = (self.chat.get('worktree') or {}).get('path')
        if worktree and Path(worktree).is_dir():
            return Path(worktree)
        folder = ctx.workspace_for(project, self.engine.root)
        if project and project.get('folder') and not self.brainstorming:
            try:
                info = self.engine.worktrees.ensure(self.chat_id, folder)
            except Exception as exc:                     # never blocks the chat: it then works in the folder
                info = {}
                self.info('No worktree (working in the project folder): ' + str(exc)[:200])
            if info.get('path'):
                return Path(info['path'])
        return folder

    def begin(self, key: str, note: str = ''):
        info = scheduler.find(self.engine.backends, key)
        if info is None:
            self._fail(f'Model {key} is not available any more — choose another one in the message box.')
            return
        chat = self.engine.store.get_chat(self.chat_id)
        project = self.engine.store.project(chat.get('project', '')) if chat.get('project') else None
        workspace = self.workspace(project)
        chat = self.engine.store.get_chat(self.chat_id)     # the worktree may just have been recorded
        conf = self.engine.conf
        brainstorming = chat.get('mode') == 'brainstorm'
        roots = policy.allowed_roots(conf, ctx.app_folders() + self.engine.linked_folders(), workspace)
        if workspace not in roots:
            roots = list(roots) + [workspace]
        library_folder = self.engine.library.folder((project or {}).get('id', '') or 'general')
        if library_folder not in roots:
            roots = list(roots) + [library_folder]
        from .. import project_links                      # 0.31.4: the project's folder and its linked work
        for extra_root in project_links.roots(project) if not brainstorming else []:
            if extra_root not in roots:
                roots = list(roots) + [extra_root]
        skills_text = self.engine.skills_text(chat, info)
        library_text = '' if brainstorming else self.engine.library_text(project, bool(info['tools']))
        # 0.24: the model version and effort the user chose in the message box (empty: the agent's own defaults)
        chosen_model = engine_backends.clean_model(chat.get('model') or '')
        chosen_effort = str(chat.get('effort') or '')
        args, env = engine_backends.choice_args(info['kind'], chosen_model, chosen_effort)
        info = dict(info, effort=chosen_effort)
        route_info = dict(info, route_note=note, route_args=' '.join(args), chosen_model=chosen_model)
        try:
            context_file = ctx.build(chat, project, self.engine.store.projects(), conf, self.engine.root, workspace,
                                     roots, info['tools'] and not brainstorming, github_text=self.engine.github_text(),
                                     setup_text=self.engine.setup_text(route_info))
            extra = brainstorm.INSTRUCTIONS if brainstorming else self.engine.organizer_instructions()
            if not brainstorming and info['tools']:
                extra += self.engine.research_setup().get('text', '')     # 0.12: Zotero and Consensus
                extra += self.engine.notes_setup().get('text', '')        # 0.15: notes and their files
                if info['kind'] in ('claude-code', 'codex'):
                    extra += self.engine.desk.instructions(chat)            # 0.26: models, apps, terminal, board, printers
            if library_text:
                extra += '\n' + library_text
            if not brainstorming:
                extra += project_links.text(project)       # 0.31.4: what is linked to this project, and where
            if not brainstorming:
                extra += self.engine.linked_text()                # 0.18: SPM Studio and other linked apps
                extra += self.engine.documents.instructions(chat)
            if chat.get('mode') == 'learn':
                extra += self.engine.learn.instructions(chat)      # 0.28: Purrsuit, the tutor's method and blocks
            if chat.get('code_folder') and not brainstorming:
                extra += '\n\n' + CODE_INSTRUCTIONS.format(folder=workspace)
                from ..host import folder_guide                   # 0.17: the folder's guide comes first
                guide = folder_guide(workspace, self.engine.root)
                if guide:
                    extra += (f'\nThis folder has a guide: `{guide}`. Read it completely before you create or change '
                              'anything here (also when asked for something new or to adapt an existing file) and '
                              'follow it exactly, including the checks it lists.')
            if skills_text and not brainstorming:
                extra += '\n\n' + skills_text
            agents_text = self.engine.agents_text(chat)                 # 0.24: the specialist agents of this chat
            if agents_text and not brainstorming:
                extra += '\n\n' + agents_text
            if extra:
                context_file.write_text(context_file.read_text(encoding='utf8') + '\n\n' + extra, encoding='utf8')
        except OSError:
            context_file = None
        messages = chat['messages']
        compact = chat.get('compact') if isinstance(chat.get('compact'), dict) else None
        if compact and 0 <= int(compact.get('at', -1)) < len(messages):
            summary = messages[int(compact['at'])].get('content', '')
            messages = messages[int(compact['at']) + 1:]        # what the agent sees now: the summary, then the rest
            # an agent that starts a new session (after compacting, or another agent later) reads the summary first
            state = self.engine.root / 'sessions' / session_file(info, self.chat_id, brainstorming)
            if summary and info['kind'] in ('claude-code', 'codex') and not state.exists():
                self.compact_recap = ('[This conversation was compacted to free the context. Your own summary of it '
                                      'so far — continue from it]\n' + summary + '\n[End of the summary]\n\n')
        seen = int((chat.get('seen_by') or {}).get(key, 0))
        if compact:
            seen = max(0, seen - int(compact.get('at', 0)) - 1)
        missed = messages[seen:-1] if messages and messages[-1]['role'] == 'user' else messages[seen:]
        text = (messages[-1].get('prompt') or messages[-1]['content']) if messages and messages[-1]['role'] == 'user' \
            else ''                                 # 0.12: a command's message reaches the model without the command
        if not text:
            return
        signature = (bool(conf.get('full_access')), tuple(str(r) for r in roots), str(workspace), bool(brainstorming))
        if (self.backend_info or {}).get('key') != key or self.backend is None or \
                self._access_sig != signature:
            self._make_backend(info, workspace, roots, context_file, brainstorming)
        self._access_sig = signature
        self.backend_info = info
        if hasattr(self.backend, 'tier_args'):
            self.backend.tier_args = args
            self.backend.extra_env = {**(info.get('env') or {}), **env}     # 0.27: the account's own sign-in folder
        if hasattr(self.backend, 'backend') and isinstance(getattr(self.backend, 'backend', None), dict):
            self.backend.backend = dict(self.backend.backend, effort=chosen_effort)
        if info['kind'] in ('claude-code', 'codex'):        # 0.12: research tools follow the settings each turn
            research = self.engine.research_setup()
            notes = self.engine.notes_setup()                       # 0.15: the mona-notes tools, always there
            desk = desk_tools.setup(self.chat_id)                   # 0.26: the mona-desk tools
            self.backend.research_args = (research.get('codex_args', []) + notes.get('codex_args', []) + desk['codex_args']) \
                if info['kind'] == 'codex' else []
            self.backend.research_allowed = (research.get('allowed', []) + notes.get('allowed', []) + desk['allowed']) \
                if info['kind'] == 'claude-code' else []
            if info['kind'] == 'claude-code' and getattr(self.backend, 'mcp_config', ''):
                self.engine.mcp_config(self.chat_id)
        self.partial = ''
        self.error_text = ''
        self.started_at = time.monotonic()
        self.turn = {'usage': {}, 'stats': {}, 'route': [], 'model': '', 'prompt': text,
                     'kind': messages[-1].get('kind', '')}
        if note:
            self.turn['route'].append(note)
        if chosen_model or chosen_effort:            # 0.24: shown under the reply
            self.turn['route'].append(' · '.join(x for x in (chosen_model, engine_backends.effort_label(chosen_effort)
                                                             and 'effort ' + engine_backends.effort_label(chosen_effort)) if x))
        self.turn['workspace'] = str(workspace)             # 0.13: the files this turn makes show under the reply
        self.turn['roots'] = [str(r) for r in roots]
        self.turn['since'] = time.time()
        self.turn['before'] = None if brainstorming else self.engine.code.stamps(workspace)
        self.tool_calls = 0
        self._talking = False
        if chat.get('code_folder') and str(workspace) == str(Path(chat['code_folder'])):
            try:
                self.engine.code.turn_started(str(workspace))     # the review's baseline, live change notices
            except Exception:
                pass
        self.set_state('running')
        if chat.get('code_folder') and str(workspace) == str(Path(chat['code_folder'])):
            self._code_folder = str(workspace)
        self.engine.detail_state('thinking')
        self.model_text = info['label']
        self.publish('run.model', label=info['label'])
        if note:
            self.info(note)
        chat['last_backend'] = key
        self.engine.store.save_chat(chat)
        if info['kind'] in ('ollama', 'api', 'fake') and getattr(self.backend, 'compact', False):
            from . import local_agent                           # 0.33: short instructions, few tools, a small context
            extra = self.engine.learn.instructions(chat) if chat.get('mode') == 'learn' else ''
            history = [{'role': 'system', 'content': local_agent.preamble(
                str(workspace), (project or {}).get('name', ''), local_agent.online_now(), extra)}]
            history += [{'role': m['role'], 'content': (m.get('prompt') or m['content']) if m['role'] == 'user'
                         else m['content']} for m in messages if m['role'] in ('user', 'assistant')][-local_agent.KEEP_MESSAGES:]
            self.backend.prompt_messages(history)
            return
        if info['kind'] in ('ollama', 'api', 'fake'):
            preamble = ctx.hub_text(project, self.engine.store.projects(), conf, roots, False,
                                   setup_text=self.engine.setup_text(route_info))
            if brainstorming:
                preamble += '\n\n' + brainstorm.INSTRUCTIONS
            else:
                preamble += self.engine.organizer_instructions()
                if library_text:
                    preamble += '\n' + library_text
                try:
                    host_extra = current_host().extra_instructions('direct') or ''
                except Exception:
                    host_extra = ''
                if host_extra:
                    preamble += '\n\n' + host_extra
                preamble += self.engine.linked_text()
                if skills_text:
                    preamble += '\n\n' + skills_text
                agents_text = self.engine.agents_text(chat)
                if agents_text:
                    preamble += '\n\n' + agents_text
                if chat.get('mode') == 'learn':
                    preamble += self.engine.learn.instructions(chat)     # 0.28: Purrsuit
            history = [{'role': 'user', 'content': '[Instructions for this conversation]\n' + preamble},
                       {'role': 'assistant', 'content': 'Understood.'}]
            if compact and 0 <= int(compact.get('at', -1)) < len(chat['messages']):     # 0.27: compacted
                history += [{'role': 'user', 'content': '[Summary of the conversation so far]'},
                            {'role': 'assistant', 'content': chat['messages'][int(compact['at'])].get('content', '')}]
                self.compact_recap = ''
            history += [{'role': m['role'], 'content': (m.get('prompt') or m['content']) if m['role'] == 'user'
                         else m['content']} for m in messages if m['role'] in ('user', 'assistant')][-22:]
            self.backend.prompt_messages(history)
            return
        message = getattr(self, 'compact_recap', '') + (ctx.recap(missed) if missed else '') + text
        self.compact_recap = ''
        if getattr(self.backend, 'running', False):
            self.backend.prompt(message)
        else:
            self.pending_prompt = message

    def _make_backend(self, info: dict, workspace: Path, roots, context_file, brainstorming=False):
        self._drop_backend()
        conf = self.engine.conf
        full = bool(conf.get('full_access')) and not brainstorming
        sessions = self.engine.root / 'sessions'
        sessions.mkdir(parents=True, exist_ok=True)
        factory = self.engine.backend_factories.get(info['kind'])
        if factory is not None:
            backend = factory(self, info, workspace)
        elif info['kind'] in ('claude-code', 'codex'):
            mcp_config = self.engine.mcp_config(self.chat_id) if info['kind'] == 'claude-code' else ''
            state = sessions / session_file(info, self.chat_id, brainstorming)
            backend = engine_backends.CliBackend(self.loop, info['kind'], info['executable'], workspace, state,
                                                 roots=roots, full=full, mcp_config=mcp_config,
                                                 read_only=brainstorming, system_append=context_file)
        elif info.get('group') == 'local' and info['kind'] in ('ollama', 'api') and conf.get('local_tools', True) \
                and (info['kind'] == 'ollama' or info.get('wire', 'openai') in ('openai', 'ollama')) and not brainstorming:
            from .local_agent import LocalAgentBackend          # 0.33: the local model uses Mona's tools itself
            backend = LocalAgentBackend(self.loop, info, run=self)
        else:
            backend = engine_backends.DirectBackend(self.loop, info)
        backend.privacy_conf = lambda: self.engine.conf          # 0.33: pseudonymising, the agents' telemetry
        backend.usage.connect(self._usage)
        backend.stats.connect(self._stats)
        backend.limits.connect(lambda payload: self.engine.record_limits(          # 0.27: an extra account's own rings
            dict(payload, group=info['group']) if '@' in str(info.get('group', '')) else payload))
        backend.text.connect(self._text)
        if hasattr(backend, 'retext'):
            backend.retext.connect(self._retext)
        backend.error.connect(self._error)
        backend.settled.connect(self._settled)
        backend.model.connect(self._model)
        backend.activity.connect(self._activity)
        if hasattr(backend, 'step'):                                    # 0.26: what it is doing, step by step
            backend.step.connect(self._step)
            backend.thought.connect(self._thought)
        backend.status.connect(lambda text: self.info(plain(text, 300)) if plain(text) else None)
        backend.stopped.connect(self._stopped)
        self.backend = backend
        backend.start()

    def _forget_sessions(self):
        """0.27: after compacting, the agents' own sessions of this chat are left behind (the next turn starts fresh)."""
        self._drop_backend()
        self.backend_info = None
        sessions = self.engine.root / 'sessions'
        for f in list(sessions.glob(f'*-{self.chat_id}.json')) + list(sessions.glob(f'*-{self.chat_id}-brainstorm.json')):
            try:
                f.unlink()
            except OSError:
                pass

    def _drop_backend(self):
        if self.backend is not None:
            try:
                self.backend.shutdown()
            except Exception:
                pass
            self.backend = None

    # ---- backend events
    def _text(self, part: str):
        if not self._talking and part.strip():
            self._talking = True
            self.engine.detail_state('talking')
        self.partial += part
        if len(self.partial) > 400_000:
            self.partial = self.partial[-400_000:]
        self.publish('run.delta', text=part)
        if time.monotonic() - self._saved_partial > 2:
            self._saved_partial = time.monotonic()
            self.engine.save_runs()

    def _retext(self, streamed: str, final: str):
        """A message ended: its streamed text is replaced by its final text (never appended twice)."""
        self.partial = merge_final(self.partial, streamed, final)
        self.publish('run.delta', text=self.partial, reset=True)

    def _model(self, m: str):
        label = (self.backend_info or {}).get('label', '')
        m = plain(m, 120)
        if m:
            self.turn['model'] = m
        self.model_text = f'{label} · {m}' if m else label
        self.publish('run.model', label=self.model_text)

    def _activity(self, text: str):
        text = plain(text, 300)
        if not text:
            return
        self._talking = False
        self.engine.detail_state('working')
        self.turn.setdefault('activity', []).append(text[:160])
        self.turn['activity'] = self.turn['activity'][-40:]
        self.publish('run.activity', text=text[:300])

    # ---- 0.26: the steps of this turn (tools and thoughts), live and kept with the reply
    MAX_STEPS = 300

    def _step(self, s: dict):
        steps = self.turn.setdefault('steps', [])
        now = round(time.time(), 2)
        if s.get('end'):
            step = next((x for x in reversed(steps) if x['id'] == s.get('id') and 'took' not in x), None)
            if step is None:
                return
            step.update(took=round(max(0.0, now - step['at']), 1), ok=bool(s.get('ok', True)))
            if s.get('result'):
                step['result'] = str(s['result'])
        else:
            if len(steps) >= self.MAX_STEPS:
                return
            step = {'id': str(s.get('id') or card_id()), 'at': now, **{k: s[k] for k in ('kind', 'title', 'detail', 'body') if s.get(k)}}
            step['title'] = plain(step.get('title') or 'Working', 160)
            for x in steps:                             # a thought ends when something is done
                if x['kind'] == 'thought' and 'took' not in x:
                    x['took'] = round(max(0.0, now - x['at']), 1)
            steps.append(step)
        self.publish('run.step', step=dict(step))

    def _thought(self, part):
        steps = self.turn.setdefault('steps', [])
        last = steps[-1] if steps else None
        if part is None or last is None or last['kind'] != 'thought' or 'took' in last:
            if last is not None and last['kind'] == 'thought' and 'took' not in last:
                last['took'] = round(max(0.0, time.time() - last['at']), 1)
            if part is None:
                return
            if len(steps) >= self.MAX_STEPS:
                return
            last = {'id': card_id(), 'at': round(time.time(), 2), 'kind': 'thought', 'title': '', 'text': ''}
            steps.append(last)
        last['text'] = (last['text'] + part)[-8000:]
        now = time.monotonic()
        if now - getattr(self, '_thought_sent', 0) > 0.25:
            self._thought_sent = now
            self.publish('run.step', step=dict(last))

    def _kept_steps(self) -> list[dict]:
        """The steps kept with the reply: complete titles, results cut short."""
        out = []
        for s in self.turn.get('steps') or []:
            s = dict(s)
            for k, n in (('result', 1500), ('body', 3000), ('text', 2000)):
                if len(s.get(k) or '') > n:
                    s[k] = s[k][:n] + '\n…'
            if s['kind'] != 'thought' or s.get('text', '').strip():
                out.append(s)
        return out

    def _usage(self, u: dict):
        total = self.turn.setdefault('usage', {})
        for k in ('input_tokens', 'output_tokens', 'cached_tokens', 'cache_write_tokens'):
            if u.get(k) is not None:
                total[k] = int(total.get(k, 0)) + int(u[k] or 0)
        if u.get('cost_usd') is not None:
            total['cost_usd'] = round(float(total.get('cost_usd') or 0) + float(u['cost_usd']), 6)
        if u.get('source'):
            total['source'] = u['source']
        for k in ('context_tokens', 'context_window'):          # 0.27: the latest value, not a sum
            if u.get(k):
                total[k] = int(u[k])

    def _stats(self, s: dict):
        self.turn['stats'] = dict(s)
        self.engine.events.publish('local.stats', stats=dict(s, model=(self.backend_info or {}).get('model', '')))

    def _route_event(self, text: str):
        text = plain(text, 160)
        if not text:
            return
        route = self.turn.setdefault('route', [])
        if not route or route[-1] != text:
            route.append(text)
            if text.startswith('answered by '):
                self.turn['model'] = text[len('answered by '):]

    def _error(self, message: str):
        self.error_text = str(message)[:800]
        self.info('Error: ' + self.error_text)

    def _stopped(self):
        if self.busy:
            self._fail(self.error_text or 'The agent stopped.')

    def _fail(self, reason: str):
        self.error_text = reason
        message = self.engine.store.add_message(self.chat_id, 'note', 'Error: ' + reason)
        self.publish('chat.message', message=message)
        self.set_state('error')
        self.publish('run.finished')
        self.engine.released()

    def _meta(self) -> dict:
        info = self.backend_info or {}
        duration = round(time.monotonic() - self.started_at, 1) if self.started_at else None
        meta = {'model': info.get('label', ''), 'backend': info.get('key', ''), 'group': info.get('group', ''),
                'account': info.get('account') or scheduler.GROUP_LABELS.get(info.get('group', ''), ''),
                'actual_model': self.turn.get('model', ''), 'local': info.get('group') == 'local',
                'connection': info.get('kind', ''), 'duration_s': duration,
                'route': list(self.turn.get('route', []))[-6:], 'activity': list(self.turn.get('activity', []))[-20:],
                'mode': 'brainstorm' if self.brainstorming else 'normal'}
        steps = self._kept_steps()
        if steps:
            from ..agents.steps import summary
            meta['steps'], meta['steps_title'] = steps, summary(steps)
        usage = dict(self.turn.get('usage') or {})
        if usage.get('input_tokens') or usage.get('output_tokens') or usage.get('context_tokens'):
            meta['usage'] = usage
        if self.turn.get('stats'):
            meta['stats'] = self.turn['stats']
        return meta

    def _settled(self):
        if not self.busy:
            return
        text = self.partial.strip()
        chat = self.engine.store.get_chat(self.chat_id)
        key = (self.backend_info or {}).get('key', '')
        moves = ctx.find_moves(text)
        meta = self._meta()
        if text and self.turn.get('workspace') and not self.brainstorming:
            produced = self.engine.code.produced(self.turn['workspace'], self.turn.get('since', 0), text,
                                                 self.turn.get('roots', []), before=self.turn.get('before'))
            if produced:
                meta['files'] = produced                 # 0.13: cards under the reply, opened in the preview
        compacting = self.turn.get('kind') == 'compact_request' and bool(text)
        if text:
            kind = 'final_prompt' if self.turn.get('kind') == 'final_prompt_request' else \
                'compact_summary' if compacting else ''
            message = self.engine.store.add_message(self.chat_id, 'assistant', ctx.strip_tags(text) or text, **meta,
                                                    **({'kind': kind} if kind else {}))
            self.publish('chat.message', message=message)
        elif self.error_text:
            message = self.engine.store.add_message(self.chat_id, 'note', 'Error: ' + self.error_text)
            self.publish('chat.message', message=message)
        try:
            self.engine.desk.turn_ended(self.engine.store.get_chat(self.chat_id) or {}, plain(self.turn.get('prompt', ''), 160))
        except Exception:
            pass
        try:
            self.engine.ledger.record(chat=self.chat_id, project=(chat or {}).get('project', ''), backend=key,
                                      group=usage_refresh.account_group(self.backend_info, meta['actual_model']),
                                      account=meta['account'],
                                      model=meta['actual_model'] or meta['model'], usage=meta.get('usage'),
                                      prompt_text=self.turn.get('prompt', ''), reply_text=text,
                                      duration_s=meta['duration_s'], mode=meta['mode'], stats=meta.get('stats'))
            self.engine.events.publish('usage.changed')
        except OSError:
            pass
        if chat is not None:
            chat = self.engine.store.get_chat(self.chat_id)
            chat.setdefault('seen_by', {})[key] = len(chat['messages'])
            if compacting:                  # 0.27: the agent starts again from its summary (a fresh, small context)
                chat['compact'] = {'at': len(chat['messages']) - 1, 'ts': time.time()}
                chat['seen_by'] = {k: len(chat['messages']) for k in list(chat['seen_by']) + [key]}
                self._forget_sessions()
            if meta['mode'] == 'brainstorm':
                spec = brainstorm.latest_spec(chat['messages'])
                if spec:
                    chat['spec'] = spec
            self.engine.store.save_chat(chat)
        self.partial = ''
        for request in list(self.approvals):
            self._answer(request, False, silent=True)
        self.approvals.clear()
        self.set_state('error' if (self.error_text and not text) else 'done')
        self.publish('run.finished', ok=not (self.error_text and not text), title=(chat or {}).get('title', ''))
        self.engine.chats_changed()
        self.engine.released()
        self.engine.notify('run_finished', (chat or {}).get('title') or 'Agent Hub',
                           'Reply ready.' if text else ('Error: ' + self.error_text[:120]), chat=self.chat_id)
        if text and self.turn.get('kind') == 'final_prompt_request':
            self.publish('run.final_prompt', text=ctx.strip_tags(brainstorm.strip_spec(text)))
        if moves:
            self.engine.agent_move(self, moves[0])
        if text and not self.error_text and (chat or {}).get('mode') == 'learn':
            try:
                self.engine.learn.reply_done(self, text, key)      # 0.28: knowledge record, animations
            except Exception:
                pass
        if text and not self.error_text:
            self._after_reply(text, key)

    # ---- calendar / to-do / e-mail tools and host follow-ups
    def _after_reply(self, text: str, key: str):
        from ..organizer import tools
        for source in (self.engine.skills.requests_in(text) if not self.brainstorming else [])[:3]:
            def fetch(src=source):
                return self.engine.skills.prepare(src, chat=self.chat_id)

            def failed(exc, src=source):
                message = self.engine.store.add_message(self.chat_id, 'note', f'Could not fetch {src}: {exc}',
                                                        kind='tool_note')
                self.publish('chat.message', message=message)
            self.info('Fetching for review: ' + source)
            self._workers.append(Worker(self.loop, fetch, None, failed))
        requests = tools.parse(text) if self.engine.organizer_enabled() else []
        if self.brainstorming:
            requests = [r for r in requests if r.get('tool') in tools.READ]
        if requests:
            if self.tool_rounds >= tools.MAX_ROUNDS:
                self.info('Tool limit for one question reached; ask again to continue.')
                return
            self.tool_rounds += 1
            self.info('Agent Hub tools: ' + ', '.join(str(r.get('tool')) for r in requests))
            organizer, conf = self.engine.organizer, dict(self.engine.conf)
            tool_ctx = self.engine.tool_context(self.chat_id)

            def work():
                return [dict(tools.dispatch(r, organizer, conf, approved=False, ctx=tool_ctx), request=r)
                        for r in requests]
            self._workers.append(Worker(self.loop, work, lambda results, k=key: self._tools_done(results, k)))
            return
        chat = self.chat
        from ..documents import protocol as doc_protocol        # 0.18: <mona-doc> requests (LaTeX, slides)
        doc_requests = doc_protocol.parse_requests(text) if not self.brainstorming else []
        if doc_requests:
            if self.tool_rounds >= doc_protocol.MAX_ROUNDS:
                self.info('Document action limit for one question reached; ask again to continue.')
                return
            self.info('Documents: ' + '; '.join(doc_protocol.describe(r) for r in doc_requests))

            def doc_work(reqs=doc_requests, c=dict(chat)):
                return self.engine.documents.execute(reqs, c)

            def doc_done(results, k=key, reqs=doc_requests):
                summary = 'Documents: ' + '; '.join(doc_protocol.describe(r) + (' (failed)' if t.startswith('ERROR')
                                                                                 else '') for r, t in results)
                message = doc_protocol.result_message(results) if doc_protocol.needs_followup(reqs, results) else None
                self._host_done(message, summary, k)
            self._workers.append(Worker(self.loop, doc_work, doc_done))
            return
        for app in self.engine.apps.matching(text):           # 0.18: an open linked application (SPM Studio)
            self.engine.apps.ask(app, {'kind': 'reply', 'chat': self.chat_id, 'text': text},
                                 lambda message, summary='', k=key: self.loop.call_soon(self._host_done, message,
                                                                                         summary, k))
            self.info('Working on the request in ' + ((self.engine.apps.info(app) or {}).get('name') or app) + '…')

        def ask_host():                     # host hooks may touch its widgets: on the host's UI thread
            try:
                handled = current_host().handle_reply(text, chat, lambda message, summary='', k=key:
                                                      self.loop.call_soon(self._host_done, message, summary, k))
            except Exception:
                handled = False
            if handled:
                self.loop.call_soon(self.info, 'Working on the request in the application…')
        self.engine.in_ui(ask_host)

    def _tools_done(self, results: list, key: str):
        from ..organizer import tools
        summary = '; '.join(f"{r['tool']} {'ok' if r['ok'] else 'failed'}" for r in results)
        message = self.engine.store.add_message(self.chat_id, 'note', 'Agent Hub tools: ' + summary, kind='tool_note',
                                                details=[{'tool': r['tool'], 'ok': r['ok'], 'text': r['text'][:2000]}
                                                         for r in results])
        self.publish('chat.message', message=message)
        for r in results:
            if r.get('pending') == 'approval':
                request = {'id': card_id(), 'request': r['request'], 'title': r['title'], 'detail': r['detail']}
                self.tool_approvals.append(request)
                self.publish('tool.approval', card=self._tool_card(request))
                self.engine.notify('approval', 'Agent Hub: approval needed', r['title'], chat=self.chat_id)
            elif r.get('card'):
                card = dict(r['card'], text=r['text'], id=card_id())
                self.cards.append(card)
                self.publish('tool.card', card=card)
        self.engine.events.publish('organizer.changed')
        if tools.needs_followup(results) and not self.busy and self.state != 'queued':
            self.send(tools.result_message(results), key or self.chat.get('backend', ''), kind='tool_result')

    @staticmethod
    def _tool_card(t: dict) -> dict:
        return {'id': t['id'], 'title': t['title'], 'detail': t['detail'], 'tool': t['request'].get('tool', '')}

    def answer_tool(self, card: str, allow: bool) -> bool:
        request = next((t for t in self.tool_approvals if t['id'] == card), None)
        if request is None:
            return False
        self.tool_approvals.remove(request)
        self.publish('tool.answered', id=card, allow=bool(allow))
        if not allow:
            message = self.engine.store.add_message(self.chat_id, 'note', 'Not changed (denied): ' + request['title'],
                                                    kind='tool_note')
            self.publish('chat.message', message=message)
            return True
        from ..organizer import tools
        organizer, conf = self.engine.organizer, dict(self.engine.conf)
        tool_ctx = self.engine.tool_context(self.chat_id)

        def done(results):
            r = results[0]
            message = self.engine.store.add_message(self.chat_id, 'note', ('Done: ' if r['ok'] else 'Failed: ') +
                                                    r['text'], kind='tool_note')
            self.publish('chat.message', message=message)
            self.engine.events.publish('organizer.changed')
        self._workers.append(Worker(self.loop, lambda: [tools.dispatch(request['request'], organizer, conf,
                                                                       approved=True, ctx=tool_ctx)], done))
        return True

    def _host_done(self, message, summary, key):
        if summary:
            self.info(summary)
        if message and not self.busy and self.state != 'queued':
            if self.tool_rounds >= 4:
                self.info('Action limit for one question reached; ask again to continue.')
                return
            self.tool_rounds += 1
            self.send(message, key or self.chat.get('backend', ''), kind='host_result')

    def stop(self):
        if getattr(self, 'added', None) and not getattr(self, '_keep_added', False):
            self.drop_added()                                  # Stop means stop: nothing starts after it
        if self.state == 'queued':
            self.engine.dequeue(self)
            self.set_state('idle')
            return
        if self.state == 'interrupted':
            self.set_state('idle')
            return
        if self.pending_route is not None or self.pending_budget is not None:
            self.pending_route = self.pending_budget = None
            self.set_state('idle')
            return
        if self.backend is not None and self.busy:
            for request in list(self.approvals):
                self._answer(request, False, silent=True)
            self.approvals.clear()
            self.backend.abort()
            if self.backend_info and self.backend_info['kind'] in ('claude-code', 'codex', 'ollama', 'api', 'fake'):
                return
            self.loop.call_later(4000, lambda: self._settled() if self.busy else None, owner=self)

    def shutdown(self):
        self._drop_backend()
        self.close()

    # ---- approvals
    def _card(self, request: dict) -> dict:
        return {'id': request['id'], 'title': request['title'], 'detail': request['detail'], 'tool': request['tool'],
                'outbound': request.get('outbound', ''), 'chat': self.chat_id,
                'rule': policy.rule_for(request['tool'], request['input']) if not request.get('outbound') and not request.get('own') else None,
                'note': request.get('note', ''), 'own': bool(request.get('own')),
                'waiting': len(self.approvals)}

    def ask(self, tool: str, tool_input: dict, reply):
        conf = self.engine.conf
        chat = self.chat
        if chat.get('mode') == 'brainstorm':                   # enforced here, whatever the model does
            verdict, reason = brainstorm.tool_decision(tool, conf, self.tool_calls)
            if verdict == 'allow':
                self.tool_calls += 1
                reply({'behavior': 'allow'})
            else:
                self.turn.setdefault('route', []).append('blocked: ' + policy.normalize(tool))
                reply({'behavior': 'deny', 'message': reason})
            return
        project = self.engine.store.project(chat.get('project', '')) if chat.get('project') else None
        workspace = self.workspace(project)
        roots = policy.allowed_roots(conf, ctx.app_folders() + self.engine.linked_folders(), workspace)
        if workspace not in roots:
            roots = list(roots) + [workspace]
        verdict = policy.decide(tool, tool_input, conf, roots, cwd=workspace)
        title, detail = policy.describe(tool, tool_input)
        if verdict == 'allow':
            reply({'behavior': 'allow'})
            return
        outbound = policy.outbound(tool, tool_input)
        request = {'id': card_id(), 'tool': tool, 'input': tool_input, 'reply': reply, 'title': title,
                   'detail': detail, 'outbound': outbound}
        self.approvals.append(request)
        self.set_state('approval')
        if len(self.approvals) == 1:
            self.publish('approval.asked', card=self._card(request))
        self.engine.notify('approval', 'Agent Hub: approval needed', title, chat=self.chat_id)

    def ask_own(self, key: str, title: str, detail: str, note: str, reply):
        """0.26: a question of Mona's own (start this print?), always asked, never "Always allow"."""
        request = {'id': card_id(), 'tool': key, 'input': {}, 'reply': reply, 'title': title, 'detail': detail, 'outbound': '', 'own': True, 'note': note}
        self.approvals.append(request)
        self.set_state('approval')
        if len(self.approvals) == 1:
            self.publish('approval.asked', card=self._card(request))
        self.engine.notify('approval', 'Mona: ' + title, detail.split('\n')[0], chat=self.chat_id)

    def answer_approval(self, choice: str, card: str = '', device: str = '') -> bool:
        """'allow' · 'always' · 'deny' for the oldest waiting request (``card`` must match it when given)."""
        if not self.approvals or choice not in ('allow', 'always', 'deny'):
            return False
        if card and self.approvals[0]['id'] != card:
            return False
        request = self.approvals.pop(0)
        if request.get('own') and choice == 'always':
            choice = 'allow'
        if choice == 'always' and not request.get('outbound'):
            rule = policy.rule_for(request['tool'], request['input'])
            if rule:
                self.engine.add_rule(rule)
        if choice == 'always' and request.get('outbound'):
            choice = 'allow'                    # outbound actions are never stored as "Always allow"
        self._answer(request, choice in ('allow', 'always'))
        self.publish('approval.answered', id=request['id'], choice=choice, device=device)
        if self.approvals:
            self.publish('approval.asked', card=self._card(self.approvals[0]))
        elif self.state == 'approval':
            self.set_state('running')
        return True

    def _answer(self, request, ok: bool, silent=False):
        try:
            request['reply']({'behavior': 'allow'} if ok else
                             {'behavior': 'deny', 'message': 'The user denied this action.' if not silent else
                              'The turn ended before the user answered.'})
        except Exception:
            pass
        if silent:
            self.publish('approval.answered', id=request['id'], choice='expired', device='')


# ====================================================================== the engine
class Engine:
    def __init__(self, root: Path | None = None, loop=None, detect=True):
        host = current_host()
        self.loop = loop or shared()
        self.root = Path(root) if root else Path(host.data_dir())
        self.root.mkdir(parents=True, exist_ok=True)
        import shutil as _shutil
        _shutil.rmtree(self.root / 'tmp' / 'capture', ignore_errors=True)   # 0.23: a photo of paper is never kept
        self.captures = None
        self.events = EventLog()
        self.backend_factories = {}
        self.notifiers = []
        self.ui = None                      # callable(fn) running fn on the host's UI thread (Qt shell)
        self.backends: list[dict] = []
        self.ai_conf = {}
        self.runs: dict[str, Run] = {}
        self.queue: list[tuple[Run, str]] = []
        self.github = {'installed': False, 'login': '', 'error': ''}
        self._organizer = None
        self._overall = 'idle'
        self._detect = detect

        def init():
            from ..migrate import migrate_legacy
            self.migration = migrate_legacy(self.root, host.legacy_data_dirs())
            self.store = Store(self.root, defaults=host.default_projects())
            if self.migration.get('copied'):
                self.store.restore_default_projects()
            self.ledger = Ledger(self.root)
            self.limits = Limits(self.root)
            self.conf = hubsettings.load(self.root)
            privacy.configure(self.root)                      # 0.33: the outbound log
            self.approval_server = ApprovalServer(self.loop, self._mcp_request)
            from . import skills as skills_mod, worktrees as worktrees_mod
            self.skills = skills_mod.Library(self)
            self.worktrees = worktrees_mod.Worktrees(self)
            from ..specialists import Agents                  # 0.24: Searcher, Reader, Writer, Reviewer … and yours
            self.agents = Agents(self.root, crew_text=self._crew_skill_text)
            from ..library import Library as ProjectLibrary
            from ..files import FileStore
            from ..organizer.watches import WatchStore
            self.library = ProjectLibrary(self.root)
            self.files = FileStore(self.root)
            self.watches = WatchStore(self.root)
            from ..code import CodeService
            self.code = CodeService(self)            # 0.13: the Code page
            from ..apps import shared as shared_apps
            self.apps = shared_apps(self.root)       # 0.18: linked applications (SPM Studio)
            from ..documents.service import Documents
            self.documents = Documents(self)         # 0.18: LaTeX and presentations
            from .desk import Desk
            self.desk = Desk(self)                   # 0.26: the tabs beside a chat, terminals, boards, printers
            from ..learn.service import Purrsuit
            self.learn = Purrsuit(self)              # 0.28: Purrsuit, learning sessions (chats in learn mode)
            self._restore_runs()
            if detect:
                self.refresh_backends()
                self.auto_refresh_usage()
                # 0.27: what the agents are told about GitHub (it said "gh is not installed" even when it was)
                threading.Thread(target=self._github_status, daemon=True).start()
        self.loop.run_sync(init)

    def call(self, fn, *args, timeout: float = 30.0):
        return self.loop.run_sync(fn, *args, timeout=timeout)

    # ---- notifications (web push, desktop): listeners get (kind, title, text, data)
    def notify(self, kind: str, title: str, text: str, **data):
        self.events.publish('notify', kind=kind, title=title, text=text, data=data)
        for fn in list(self.notifiers):
            try:
                fn(kind, title, text, data)
            except Exception:
                pass

    # ---- organizer
    @property
    def organizer(self):
        if self._organizer is None:
            from .. import organizer
            self._organizer = organizer.shared()
        return self._organizer

    def organizer_enabled(self) -> bool:
        return bool(self.conf.get('assistant_organizer', True))

    def organizer_instructions(self) -> str:
        if not self.organizer_enabled():
            return ''
        try:
            from ..organizer import tools
            return '\n' + tools.instructions(self.organizer, bool(self.conf.get('assistant_mail', True)))
        except Exception:
            return ''

    def library_text(self, project: dict | None, tools: bool) -> str:
        try:
            return self.library.context_text((project or {}).get('id', '') or 'general', tools)
        except Exception:
            return ''

    def linked_folders(self) -> list[Path]:
        """0.18: folders agents may change besides the workspace: linked applications' and the documents."""
        out = []
        try:
            out += [Path(f['path']) for f in self.apps.folders()]
        except Exception:
            pass
        try:
            out += self.documents.roots()
        except Exception:
            pass
        return out

    def linked_text(self) -> str:
        parts = []
        try:
            parts.append(self.apps.context_text())
        except Exception:
            pass
        try:
            parts.append(self.documents.context_text())
        except Exception:
            pass
        text = '\n\n'.join(p for p in parts if p)
        return '\n\n' + text if text else ''

    def tool_context(self, chat_id: str) -> dict:
        """What the project-aware assistant tools need (see organizer.project_tools)."""
        chat = self.store.get_chat(chat_id) or {}
        project = self.store.project(chat.get('project', '')) if chat.get('project') else None
        roots = [r for r in self.conf.get('file_search_roots') or [] if r]
        return {'library': self.library, 'project': project, 'chat': chat_id, 'watches': self.watches,
                'search_roots': roots or None}

    def _crew_skill_text(self, name: str) -> str:
        try:
            return (Path(self.skills.root) / name / 'SKILL.md').read_text(encoding='utf8')
        except (OSError, AttributeError):
            return ''

    def agents_named(self, text: str) -> list[str]:
        out = []
        for word in re.findall(r'(?<![\w@.])@([A-Za-z][\w-]{1,40})', str(text or '')):
            agent = self.agents.get(word)
            if agent and agent['id'] not in out:
                out.append(agent['id'])
        return out

    def agents_text(self, chat: dict) -> str:
        """0.24: the specialist agents for the request being sent: the ones named in the message (``@reviewer``)
        or picked in the message box for this chat; none picked = all of them, the model decides."""
        try:
            messages = chat.get('messages') or []
            last = messages[-1] if messages and messages[-1].get('role') == 'user' else {}
            chosen = list(last.get('agents') or chat.get('agents') or [])
            backend = scheduler.find(self.backends, chat.get('last_backend') or chat.get('backend') or '') or {}
            tools = bool(backend.get('tools'))
            return self.agents.context(chosen, tools, self.root / 'context' / 'agents')
        except Exception:
            return ''

    def skills_text(self, chat: dict, info: dict) -> str:
        try:
            return (self.skills.instructions() + '\n\n' + self.skills.context_for(chat, info)).strip()
        except Exception:
            return ''

    def record_limits(self, payload: dict):
        try:
            group = payload.get('group', '')
            if 'info' in payload:
                windows = from_claude(payload['info'])
            elif 'codex' in payload:
                windows = from_codex(payload['codex'])
            else:
                windows = from_headers(payload.get('headers') or {})
            if windows:
                self.limits.record(group if group != 'api' else 'api:' + payload.get('account', ''), windows,
                                   payload.get('source', 'reported by the provider'), payload.get('account', ''))
                self.events.publish('limits.changed')
        except (OSError, TypeError, ValueError):
            pass

    # ---- settings
    def save_settings(self, conf: dict):
        before = list(self.conf.get('agent_accounts') or [])
        self.conf = hubsettings.save(self.root, conf)
        self.events.publish('settings.changed')
        if before != list(self.conf.get('agent_accounts') or []):           # 0.27: an account added or removed
            self.refresh_accounts()
        return self.conf

    def refresh_accounts(self):
        """0.27: the extra Claude Code / Codex accounts again (added, removed, signed in), without a full detection."""
        base = [b for b in self.backends if not b.get('account_id')]
        self.backends = base + scheduler.account_backends(self.conf, self.root, base)
        self.events.publish('backends.changed')

    def add_rule(self, rule: dict):
        conf = dict(self.conf)
        conf['always_rules'] = [r for r in conf.get('always_rules', []) if r != rule] + [rule]
        self.save_settings(conf)

    # ---- backends
    def refresh_backends(self):
        try:
            self.ai_conf = current_host().ai_config() or {}
        except Exception:
            self.ai_conf = {}
        self.backends = scheduler.detect_backends(self.ai_conf) if self._detect else \
            [b for b in self.backends if not b.get('account_id')]
        self.backends += scheduler.account_backends(self.conf, self.root, self.backends)   # 0.27: more accounts
        self.events.publish('backends.changed')
        if self._detect:
            self._warm_accounts()

    def _warm_accounts(self):
        """Sign-in states (for the setup context and the usage rings), read in the background."""
        import os
        import threading
        from .. import setup_info
        if os.environ.get('AGENT_HUB_NO_AUTO_REFRESH'):
            return
        backends, conf = list(self.backends), dict(self.ai_conf)

        def work():
            try:
                setup_info.accounts(backends, conf, refresh=True)
                self.loop.call_soon(lambda: self.events.publish('backends.changed'))
            except Exception:
                pass
        threading.Thread(target=work, name='accounts', daemon=True).start()

    def auto_refresh_usage(self) -> list[str]:
        """Rings older than 3 hours are refreshed in the background when Settings › Routing & usage allows it."""
        try:
            return usage_refresh.auto_refresh(self.conf, self.limits, list(self.backends), on_done=lambda:
                                              self.loop.call_soon(lambda: self.events.publish('limits.changed')))
        except Exception:
            return []

    def run_command(self, run: 'Run', command: dict):
        """0.12: commands Mona answers itself, without a model: /zotero, /consensus, /note, /todo."""
        def reply(text: str, role: str = 'note'):
            message = self.store.add_message(run.chat_id, role, text, command=command['command'])
            run.publish('chat.message', message=message)
            self.chats_changed(run.chat_id)

        action, rest = command['action'], command['rest']
        if action == 'unknown':
            reply(f"/{command['command']} is not a command. Type / to see them, or open Settings › Commands.")
            return
        if action == 'page':
            reply(f"/{command['command']} works in the message box of the chat page.")
            return
        if not rest:
            reply(f"/{command['command']} needs some text after it.")
            return
        if action in ('note', 'todo'):
            try:
                if action == 'note':
                    note = self.organizer.notes.create({'body': rest, 'chat': run.chat_id})
                    reply(f"Saved as a note: “{note.get('title', '')}”.")
                else:
                    task = self.organizer.todo.create({'title': rest}, created_by='user')
                    reply(f"Added to your to-do list: “{task.get('title', rest)}”.")
                self.events.publish('organizer.changed', kind='notes' if action == 'note' else 'todo')
            except Exception as exc:
                reply(f'Could not save it: {exc}')
            return
        conf = dict(self.conf)

        def search():                                # network: never on the engine loop
            from ..research import library, tools
            try:
                if command['source'] == 'zotero':
                    text = commands.format_zotero(library.zotero_search(rest, 10, conf=conf))
                else:
                    text = '**Consensus**\n\n' + tools.consensus_search(rest, conf)
                role = 'assistant'
            except library.LiteratureError as exc:
                text, role = str(exc), 'note'
            except Exception as exc:
                text, role = f'The search failed: {exc}', 'note'
            self.loop.call_soon(lambda: reply(text, role))
        threading.Thread(target=search, daemon=True, name='mona-research-search').start()

    def research_setup(self) -> dict:
        """0.12: the research tools for this turn ({} when neither Zotero nor Consensus is on): the MCP entry for
        Claude Code, the -c options for Codex and the tool name Claude Code may use without asking."""
        conf = self.conf
        if not (conf.get('zotero_enabled') or conf.get('consensus_enabled')):
            return {}
        from ..research import tools as research
        from ..agents.security import CredentialStore
        vault = getattr(CredentialStore.vault, 'folder', None)
        return {'name': research.ZOTERO_SERVER, 'mcp': research.mcp_entry(self.root, vault),
                'codex_args': research.codex_args(self.root, vault), 'allowed': ['mcp__' + research.ZOTERO_SERVER],
                'env': research.helper_env(self.root, vault), 'text': research.agent_context(conf)}

    def notes_setup(self) -> dict:
        """0.15: the user's notes and their files (PDFs, pictures) for the agents: the mona-notes MCP server and
        command, which reach this engine with its local token. Off with the setting ``notes_tools`` = False."""
        if self.conf.get('notes_tools') is False:
            return {}
        from .. import notes_tools
        return notes_tools.setup()

    def refresh_github(self):
        from .. import github
        self.github = github.status()
        return self.github

    def _github_status(self):
        try:
            self.refresh_github()
        except Exception:
            pass

    def setup_text(self, info: dict | None = None) -> str:
        """What the assistant knows about this setup (accounts, backend, routing, permissions, skills)."""
        try:
            from .. import setup_info
            return setup_info.context_text(self.backends, self.conf, info, setup_info.skill_names(self.root))
        except Exception:
            return ''

    def github_text(self) -> str:
        from .. import github
        return github.agent_context(self.github.get('login', ''))

    def label(self, key: str) -> str:
        b = scheduler.find(self.backends, key)
        return b['label'] if b else key

    def mcp_config(self, chat_id: str) -> str:
        folder = self.root / 'context'
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f'mcp-{chat_id}.json'
        servers = {'spmhub': {
            'type': 'stdio', 'command': sys.executable,
            'args': [str(MCP), '--port', str(self.approval_server.port), '--token', self.approval_server.token,
                     '--chat', chat_id]}}
        research = self.research_setup()
        if research:                                 # 0.12: Zotero and Consensus for Claude Code
            servers[research['name']] = research['mcp']
        notes = self.notes_setup()
        if notes:                                    # 0.15: notes and their files
            servers[notes['name']] = notes['mcp']
        desk = desk_tools.setup(chat_id)             # 0.26
        servers[desk['name']] = desk['mcp']
        path.write_text(json.dumps({'mcpServers': servers}), encoding='utf8')
        try:
            path.chmod(0o600)
        except OSError:
            pass
        return str(path)

    # ---- runs
    def run_for(self, chat_id: str) -> Run:
        run = self.runs.get(chat_id)
        if run is None:
            run = Run(self, chat_id)
            self.runs[chat_id] = run
        return run

    def mark_unready(self, key: str, why: str) -> bool:
        """An agent failed for lack of a sign-in: it is shown as not signed in until the backends are detected again (after a
        sign-in, Settings, or a restart). False when it was already known, or no other agent could answer."""
        b = scheduler.find(self.backends, key)
        if b is None or not b.get('ready', True):
            return False
        if not any(o.get('ready', True) and o['key'] != key for o in self.backends):
            return False
        b['ready'] = False
        b['ready_note'] = str(why)[:200]
        self.events.publish('backends.changed')
        return True

    def running_counts(self) -> dict:
        counts = {}
        for run in self.runs.values():
            working = run.state == 'running' or (run.state == 'approval' and run.approvals)
            if working and run.group:
                counts[run.group] = counts.get(run.group, 0) + 1
        return counts

    def busy_names(self) -> dict:
        names = {}
        for run in self.runs.values():
            if run.busy and run.group:
                names.setdefault(run.group, (self.store.get_chat(run.chat_id) or {}).get('title', ''))
        return names

    def schedule(self, run: Run, requested: str, explicit: bool = False, **_ignored):
        """0.24: the model the user chose answers (no automatic choice). A chat without a model (or one from before
        0.24 on "Auto" or "Pi") uses the default model of Settings, else the first signed-in agent."""
        chat = self.store.get_chat(run.chat_id) or {}
        if chat.get('mode') == 'brainstorm' and self.conf.get('brainstorm_backend') and not explicit \
                and scheduler.find(self.backends, self.conf['brainstorm_backend']):
            requested = self.conf['brainstorm_backend']
        if not explicit and not scheduler.find(self.backends, requested or ''):
            requested = scheduler.default_key(self.backends, self.conf)
        decision = scheduler.plan(requested, self.backends, self.running_counts(), self.conf,
                                  busy_names=self.busy_names(), explicit=explicit)
        if explicit and not decision['backend']:
            run._fail(decision['reason'] + ' Pick another model, or install and sign in to it in Settings › Agents.')
            return
        if decision['action'] == 'run':
            note = decision['reason'] if decision.get('alternative') else ''
            if explicit:
                note = 'Sent to ' + self.label(decision['backend']) + ', as you asked.'
            if chat.get('mode') == 'brainstorm':
                note = 'Brainstorming (no execution) · ' + self.label(decision['backend'])
            run.begin(decision['backend'], note=note)
        elif decision['action'] == 'ask':
            run.pending_route = dict(decision, id=card_id(), label=self.label(decision['backend']),
                                     alt_label=self.label(decision.get('alternative') or ''))
            run.set_state('approval')
            run.publish('route.asked', card=dict(run.pending_route))
        else:
            run.info(decision['reason'])
            self.enqueue(run, decision['backend'])
        self.save_runs()

    def enqueue(self, run: Run, key: str):
        if not key:
            run._fail('No model is set up yet: open Settings › AI Providers & Accounts first.')
            return
        self.queue = [(r, k) for r, k in self.queue if r is not run] + [(run, key)]
        run.queued_key = key
        run.set_state('queued')

    def dequeue(self, run: Run):
        self.queue = [(r, k) for r, k in self.queue if r is not run]

    def released(self):
        self.loop.call_soon(self._start_queued)
        self.save_runs()

    def _start_queued(self):
        for run, key in list(self.queue):
            info = scheduler.find(self.backends, key)
            if info is None:
                continue
            if scheduler.capacity(info, self.running_counts(), self.conf) > 0:
                self.dequeue(run)
                run.begin(key, note='Started from the queue.')

    def state_changed(self, run: Run):
        self.save_runs()
        states = [r.state for r in self.runs.values()]
        state = ('listening' if 'approval' in states else 'working' if 'running' in states else
                 'error' if 'error' in states else 'success' if 'done' in states else 'idle')
        if state != self._overall:
            self._overall = state
            self.detail_state(state)

    def detail_state(self, state: str):
        self.events.publish('overall', state=state)

        def tell_host():
            try:
                current_host().assistant_state(state)
            except Exception:
                pass
        self.in_ui(tell_host)

    def in_ui(self, fn):
        """Run a host hook on the host's UI thread when a UI dispatcher is installed (the Qt shell does it),
        otherwise here (headless server: hosts have no widgets)."""
        if self.ui is not None:
            self.ui(fn)
        else:
            fn()

    def chats_changed(self, chat_id: str = ''):
        self.events.publish('chats.changed', chat=chat_id)

    # ---- persistence of the run table (restart → interrupted + Resume)
    def _runs_file(self) -> Path:
        return self.root / 'engine' / 'runs.json'

    def save_runs(self):
        data = {'saved': time.time(), 'runs': {}, 'queue': [[r.chat_id, k] for r, k in self.queue]}
        for chat_id, run in self.runs.items():
            if run.busy or run.state in ('queued', 'interrupted'):
                data['runs'][chat_id] = {'state': run.state, 'backend': (run.backend_info or {}).get('key', ''),
                                         'partial': run.partial[-20000:], 'queued': getattr(run, 'queued_key', '')}
        try:
            atomic_json(self._runs_file(), data)
        except OSError:
            pass

    def _restore_runs(self):
        try:
            data = json.loads(self._runs_file().read_text(encoding='utf8'))
        except (OSError, ValueError):
            return
        for chat_id, saved in (data.get('runs') or {}).items():
            if self.store.get_chat(chat_id) is None:
                continue
            run = self.run_for(chat_id)
            if saved.get('state') in ('running', 'approval', 'queued', 'interrupted'):
                if saved.get('partial') and saved.get('state') != 'interrupted':
                    self.store.add_message(chat_id, 'note', 'Interrupted reply (partial):\n' + saved['partial'],
                                           kind='interrupted')
                run.state = 'interrupted'
                run.info_text = 'Interrupted when the engine stopped — Resume sends the last message again.'
        self.save_runs()

    def interrupted(self) -> list[str]:
        return [c for c, r in self.runs.items() if r.state == 'interrupted']

    # ---- 0.27: compacting a chat (the context is full, or the user asks: /compact or Context › Compact)
    def compact_chat(self, chat_id: str, notes: bool = True):
        chat = self.store.get_chat(chat_id) or {}
        if not [m for m in chat.get('messages') or [] if m.get('role') == 'assistant']:
            raise ValueError('Nothing to compact yet: this chat has no reply.')
        project = self.store.project(chat.get('project', '')) if chat.get('project') else None
        folder = (project or {}).get('folder') or chat.get('code_folder') or ''
        run = self.run_for(chat_id)
        if run.busy or run.state == 'queued':
            raise ValueError('Mona is working in this chat: compact it when the reply is done.')
        run.send(compact_request(folder if notes else ''), chat.get('backend', ''), kind='compact_request',
                 meta={'display': '/compact' + (' (and update the project notes)' if notes and folder else '')})
        return run

    # ---- brainstorming → execution
    def generate_final_prompt(self, chat_id: str):
        run = self.run_for(chat_id)
        run.send(brainstorm.final_prompt_request(), (self.store.get_chat(chat_id) or {}).get('backend', ''),
                 kind='final_prompt_request')
        return run

    def start_execution(self, brainstorm_id: str, prompt: str, backend: str = '') -> dict:
        source = self.store.get_chat(brainstorm_id) or {}
        chat = self.store.new_chat(project=source.get('project', ''), backend=backend,
                                   title='Execution: ' + (source.get('title') or 'brainstorming')[:100])
        self.store.set_meta(chat['id'], links={'brainstorm': brainstorm_id})
        links = dict(source.get('links') or {})
        links['executions'] = list(links.get('executions', [])) + [chat['id']]
        if source:
            self.store.set_meta(brainstorm_id, links=links)
        self.chats_changed()
        self.run_for(chat['id']).send(prompt, backend, kind='execution_prompt')
        return self.store.get_chat(chat['id'])

    # ---- approvals from Claude Code (MCP)
    def _mcp_request(self, chat_id: str, tool: str, tool_input: dict, reply):
        run = self.runs.get(chat_id)
        if run is None:
            reply({'behavior': 'deny', 'message': 'This chat is no longer open in Agent Hub.'})
            return
        run.ask(tool, tool_input, reply)

    # ---- sorting
    def agent_move(self, run: Run, project_name: str):
        project = self.store.project_by_name(project_name)
        chat = self.store.get_chat(run.chat_id)
        if project is None or chat is None or chat.get('project') == project['id']:
            return
        self.propose_move(run.chat_id, {'project': project['id'], 'name': project['name'], 'by': 'agent'})

    def propose_move(self, chat_id: str, suggestion: dict):
        verdict = policy.decide('hub_move', {'project_name': suggestion['name']}, self.conf, [])
        if verdict == 'allow':
            self.store.move_chat(chat_id, suggestion['project'])
            self.chats_changed(chat_id)
            run = self.runs.get(chat_id)
            if run is not None:
                run.info(f"Moved to the project “{suggestion['name']}”.")
            return
        chat = self.store.get_chat(chat_id)
        if chat is not None:
            chat['sort_asked'] = True
            self.store.save_chat(chat)
        self.events.publish('move.suggested', chat=chat_id, suggestion=dict(suggestion, id=card_id()))

    def snapshot(self) -> dict:
        return {'epoch': self.events.epoch, 'seq': self.events.seq, 'overall': self._overall,
                'runs': {c: r.snapshot() for c, r in self.runs.items()},
                'queue': [r.chat_id for r, _ in self.queue]}

    def shutdown(self):
        try:                                            # 0.33.2: nothing Mona started keeps running without her
            from .. import localai
            from ..documents import grammar_local
            grammar_local.SERVER.stop()
            localai.SERVER.stop()
        except Exception:
            pass
        try:
            if getattr(self, '_telescope', None):       # 0.31: a mount never goes on turning by itself
                self._telescope.shutdown()
        except Exception:
            pass
        try:
            self.desk.stop()
        except Exception:
            pass

        def stop():
            self.save_runs()
            for run in list(self.runs.values()):
                try:
                    run.shutdown()
                except Exception:
                    pass
            self.approval_server.close()
            try:
                self.code.shutdown()                    # programs started from the Code page stop with Mona
            except Exception:
                pass
        try:
            self.loop.run_sync(stop, timeout=10)
        except TimeoutError:
            pass


def free_port() -> int:
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


def compact_request(folder: str = '') -> str:
    """0.27: what the agent is asked when a chat is compacted (its answer becomes the whole memory of the chat)."""
    notes = ''
    if folder:
        notes = (f'\n\nFirst, if the project folder ({folder}) keeps notes on the state of the work (a PROJECT_STATE.md, '
                 'NOTES.md, CHANGELOG or the notes file named in its AGENTS.md or CLAUDE.md), bring them up to date with '
                 'what this conversation decided or changed that will still matter later. Keep everything else in them as '
                 'it is and never contradict them unless this conversation really changed that point (then replace the '
                 'old statement). Do not create a new notes file. End the summary with one line saying which file you '
                 'updated, or that none needed it.')
    return ('[Compact this conversation] The context of this chat is getting full. After your answer you start again '
            'with nothing but the summary you write now, so write it for yourself: the goal and what the user asked, '
            'the decisions and why, what is done (with file paths), what is left and the very next step, open '
            'questions, and the facts you will need (names, numbers, commands, versions). Dense but complete, in '
            'Markdown with short sections.' + notes + '\n\nAnswer with the summary only.')


def session_file(info: dict, chat_id: str, brainstorming: bool = False) -> str:
    """The file that keeps an agent's own session id for a chat (0.27: one per account, so switching account in a chat
    never hands one account's session to the other)."""
    key = str(info.get('key') or info.get('kind') or '')
    name = info['kind'] if key == info.get('kind') else key.replace('@', '-').replace(':', '-').replace('/', '-')
    return f"{name}-{chat_id}{'-brainstorm' if brainstorming else ''}.json"
