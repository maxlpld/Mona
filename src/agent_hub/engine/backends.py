"""Agent backends without Qt: Claude Code / Codex (one process per turn) and direct chat (Ollama, LM Studio,
llama.cpp, cloud APIs). Same signal surface and behaviour as the native backends (``agent_hub.agents.cli_agents``,
``agent_hub.core.DirectBackend``). 0.24: the Pi agent was removed."""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..agents import platform_util as pu
from ..agents.cli_events import AGENTS, CliEvents
from ..agents.security import atomic_json, redact
from ..host import current as current_host
from .loop import Owner, Process, Signal, Worker


class _Base(Owner):
    text = Signal(str)
    log = Signal(str)
    error = Signal(str)
    settled = Signal()
    model = Signal(str)
    ready = Signal()
    status = Signal(str)
    stopped = Signal()
    activity = Signal(str)
    usage = Signal(dict)
    stats = Signal(dict)
    limits = Signal(dict)
    retext = Signal(str, str)       # (streamed, final): the end of the shown text is replaced
    approval = Signal(dict)
    route = Signal(str)
    step = Signal(dict)             # 0.26: a tool the agent uses: begins {id, kind, title, detail}, ends {id, end, ok, result}
    thought = Signal(object)        # 0.26: what it thinks, as it comes (None: a new thought begins)


# ====================================================================== Claude Code / Codex
class CliBackend(_Base):
    def __init__(self, loop, agent, executable, workspace, state_file, *, roots, full, mcp_config='',
                 read_only=False, system_append=None):
        self.loop = loop
        self.agent = agent
        self.executable = executable
        self.workspace = Path(workspace).expanduser()
        self.state_file = Path(state_file)
        self.roots = [str(r) for r in roots]
        self.full = full
        self.read_only = read_only
        self.mcp_config = str(mcp_config)
        self.system_text = ''
        self.system_path = Path(system_append) if system_append else None
        if system_append:
            try:
                self.system_text = Path(system_append).read_text(encoding='utf8')
            except OSError:
                pass
        self.process = None
        self.pending = False
        self.current_model = ''
        self._buffer = bytearray()
        self._reducer = None
        self._had_error = False
        self._stderr_tail = ''
        self._aborting = False
        self._session = self._load_session()
        self.tier_args: list[str] = []           # 0.24: the model and effort the user chose (choice_args)
        self.extra_env: dict = {}

    def _load_session(self) -> str:
        try:
            data = json.loads(self.state_file.read_text(encoding='utf8'))
            return str(data.get('session', '')) if data.get('agent') == self.agent else ''
        except (OSError, ValueError):
            return ''

    def _save_session(self, sid: str):
        if sid and sid != self._session:
            self._session = sid
            try:
                atomic_json(self.state_file, {'agent': self.agent, 'session': sid})
            except OSError:
                pass

    @property
    def running(self) -> bool:
        return bool(self.executable)

    def _conf(self) -> dict:
        try:
            return dict(self.privacy_conf() or {})
        except Exception:
            return {}

    def start(self):
        try:
            pu.resolve_command(self.executable)
        except (OSError, ValueError) as exc:
            self.error.emit(f"{AGENTS[self.agent]['label']} not found: {exc}")
            self.stopped.emit()
            return
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.log.emit(f"{AGENTS[self.agent]['label']} ready (uses its own sign-in; one process per message).")
        self.ready.emit()
        if self.agent == 'codex':
            self.model.emit('Codex · model from your Codex settings')

    def build(self) -> list[str]:
        if self.system_path is not None:            # 0.11: the context as it is now (settings may have changed)
            try:
                self.system_text = self.system_path.read_text(encoding='utf8')
            except OSError:
                pass
        if self.agent == 'claude-code':
            args = ['-p', '--output-format', 'stream-json', '--verbose', '--include-partial-messages']
            if self.read_only:
                args += ['--permission-mode', 'plan']
                if self.mcp_config:
                    args += ['--permission-prompt-tool', 'mcp__spmhub__approve', '--mcp-config', self.mcp_config]
            else:
                # full access is decided by the hub's policy on every request (never bypassPermissions)
                args += ['--permission-mode', 'acceptEdits' if self.full else 'default',
                         '--permission-prompt-tool', 'mcp__spmhub__approve', '--mcp-config', self.mcp_config]
            if not self.read_only:
                for d in self.roots:
                    args += ['--add-dir', d]
            allowed = list(current_host().agent_allowed_tools()) + list(getattr(self, 'research_allowed', []))
            if not self.read_only:
                allowed += ['Read', 'Glob', 'Grep', 'LS', 'WebFetch', 'WebSearch', 'TodoWrite']
            if allowed:
                args += ['--allowedTools', ','.join(dict.fromkeys(allowed))]
            if self._session:
                args += ['--resume', self._session]
            if self.system_text:
                args += ['--append-system-prompt', self.system_text]
            return args + list(self.tier_args)
        if self.read_only:
            extra = ['-c', 'sandbox_mode="read-only"', '-c', 'approval_policy="never"']
        else:
            # Codex cannot ask during a run: its sandbox never has network access
            roots = list(self.roots) + ([str(Path.home())] if self.full else [])
            extra = ['-c', 'sandbox_mode="workspace-write"', '-c', 'approval_policy="never"',
                     '-c', 'sandbox_workspace_write.network_access=false',
                     '-c', 'sandbox_workspace_write.writable_roots=[' +
                     ','.join(json.dumps(d) for d in dict.fromkeys(roots)) + ']']
        from .. import privacy                                   # 0.33: Codex's analytics off
        extra = extra + list(self.tier_args) + list(getattr(self, 'research_args', [])) + \
            privacy.agent_args(self.agent, self._conf())
        if self._session:
            return ['exec', 'resume', self._session, '--json', '--skip-git-repo-check'] + extra + ['-']
        return ['exec', '--json', '--skip-git-repo-check'] + extra + ['-']

    def prompt(self, message: str):
        if self.pending:
            self.error.emit('Wait for the current reply or stop it.')
            return
        try:
            program, prefix = pu.resolve_command(self.executable)
        except (OSError, ValueError) as exc:
            self.error.emit(str(exc))
            self.settled.emit()
            return
        if self.agent == 'codex' and self.system_text and not self._session:
            message = '[Context — instructions for the assistant]\n' + self.system_text + '\n\n[User message]\n' + message
        env = pu.command_env()
        env['MCP_TOOL_TIMEOUT'] = str(24 * 3600 * 1000)          # the user may take time to answer
        env.update(self.extra_env or {})                         # 0.24: the effort the user chose
        from .. import privacy                                   # 0.33: the agent's own telemetry off
        env.update(privacy.agent_env(self.agent, self._conf()))
        privacy.record(AGENTS[self.agent]['label'], 'Anthropic' if self.agent == 'claude-code' else 'OpenAI',
                       'a turn of the agent (it also sends the files and outputs it reads)', len(message.encode('utf8')),
                       note='not pseudonymised: the agent works on your real files')
        self._buffer.clear()
        self._reducer = CliEvents(self.agent)
        self._had_error = False
        self._stderr_tail = ''
        self._aborting = False
        self.pending = True
        if self.process is not None:
            self.process.close()
        self.process = Process(self.loop)
        self.process.stdout.connect(self._output)
        self.process.stderr.connect(self._stderr)
        self.process.finished.connect(self._exit)
        self.process.failed.connect(self._failed)
        self.process.start(program, list(prefix) + self.build(), cwd=self.workspace, env=env,
                           stdin_data=message.encode('utf8'))            # never via argv

    def abort(self):
        if self.process is not None and self.process.running:
            self._aborting = True
            self.process.terminate()
            proc = self.process
            self.loop.call_later(2500, lambda: proc.kill(), owner=self)

    def shutdown(self):
        self.abort()
        self.close()

    def _output(self, data: bytes):
        self._buffer.extend(data)
        if len(self._buffer) > 8_000_000:
            self._buffer.clear()
            self.error.emit('Oversized agent output rejected')
            return
        while b'\n' in self._buffer:
            line, _, tail = self._buffer.partition(b'\n')
            self._buffer = bytearray(tail)
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line.decode('utf8'))
            except (UnicodeDecodeError, ValueError):
                self.log.emit(redact(line.decode('utf8', 'replace'))[:300])
                continue
            for kind, value in self._reducer.interpret(event) if isinstance(event, dict) else []:
                self._handle(kind, value)

    def _handle(self, kind, value):
        if kind in ('text', 'replace'):
            if value:
                self.text.emit(value)
        elif kind == 'session':
            self._save_session(value)
        elif kind == 'model':
            self.current_model = value
            self.model.emit(value)
        elif kind == 'activity':
            self.activity.emit(value)
            self.log.emit(value)
        elif kind == 'step':
            self.step.emit({k: redact(v) if isinstance(v, str) else v for k, v in value.items()})
        elif kind == 'thought':
            self.thought.emit(value)
        elif kind == 'log':
            self.log.emit(redact(value))
        elif kind == 'error':
            self._had_error = True
            hint = ''
            if any(w in value.lower() for w in ('authentication', 'not logged in', 'login', 'unauthorized', 'api key')):
                hint = ' — sign in to the agent (it uses its own account), then try again.'
            self.error.emit(redact(value)[:600] + hint)
        elif kind == 'usage':
            self.usage.emit(dict(value))
        elif kind == 'context':                        # 0.27: how full the context is now
            self.usage.emit({'context_tokens': int(value.get('tokens') or 0),
                             **({'context_window': int(value['window'])} if value.get('window') else {})})
        elif kind == 'limits':
            self.limits.emit(dict(value))

    def _stderr(self, data: bytes):
        text = data.decode('utf8', 'replace')
        if text.strip():
            self._stderr_tail = (self._stderr_tail + text)[-3000:]
            self.log.emit(redact(text[-1500:]))

    def _failed(self, message: str):
        if self.pending:
            self.error.emit(f"Could not start {AGENTS[self.agent]['label']}: {message}")
            self.pending = False
            self.settled.emit()

    def _exit(self, code: int):
        if self._buffer.strip():
            self._output(b'\n')
        if not self.pending:
            return
        self.pending = False
        if self._aborting:
            self.log.emit('Stopped.')
        elif code != 0 and not self._had_error:
            tail = self._stderr_tail.strip().splitlines()[-1:] or [f'exit code {code}']
            hint = ''
            if any(w in self._stderr_tail.lower() for w in ('login', 'log in', 'auth', 'unauthorized', 'api key')):
                hint = ' — sign in to the agent first (on the computer where the engine runs)'
            self.error.emit(f"{AGENTS[self.agent]['label']} stopped: {redact(tail[0])[:300]}{hint}")
        self.settled.emit()


# ====================================================================== direct chat
def direct_chat(backend: dict, messages: list[dict], on_text, cancelled) -> dict:
    b = backend
    if b['kind'] == 'ollama' or b.get('wire') == 'ollama':
        from ..agents import ollama
        result = ollama.chat(b['model'], messages, b.get('base') or ollama.OLLAMA_URL, on_text=on_text,
                             cancelled=cancelled)
        result['usage'] = {'input_tokens': result['stats']['prompt_tokens'],
                           'output_tokens': result['stats']['output_tokens'], 'source': 'reported by Ollama'}
        return result
    from ..agents.providers import request_chat_full
    from .. import settings_store as ss
    from ..agents.security import CredentialStore
    conn = b.get('connection') or {'provider': b['provider'], 'id': ''}
    key = ss.api_key(conn) if conn.get('id') else CredentialStore().get(b['provider'])
    wire = b.get('wire') or ('openai' if b['provider'] not in ('anthropic', 'gemini') else b['provider'])
    provider = wire if wire in ('anthropic', 'gemini') else (
        b['provider'] if b['provider'] in ('openai', 'openrouter') else 'custom')
    base = b.get('base') or ss.PROVIDERS.get(b['provider'], {}).get('base', '')
    effort = str(b.get('effort') or '') if str(b.get('effort') or '') in API_EFFORTS else ''
    result = request_chat_full(provider, b['model'], messages, key or 'local', base, timeout=300, effort=effort)
    result['stats'] = {}
    return result


def _local_filter_backend() -> dict | None:
    """0.33: a local model already running that can look for names before a message goes to a cloud model (it is
    never started only for this)."""
    try:
        from .. import localai
        if localai.SERVER.healthy(0.3):
            return {'base': localai.SERVER.base, 'model': 'local', 'wire': 'openai'}
        found = localai.detect(0.3)
        if found:
            return {'base': found[0]['base'], 'model': found[0]['model'], 'wire': 'openai'}
    except Exception:
        pass
    return None


class DirectBackend(_Base):
    """Local model or direct API: chat only, same signals as the agents."""
    chat_function = staticmethod(direct_chat)

    def __init__(self, loop, backend: dict):
        self.loop = loop
        self.backend = backend
        self.worker = None
        self.pending = False
        self.running = True
        self._streamed = False

    def start(self):
        self.ready.emit()
        self.model.emit(self.backend.get('model', ''))

    def _cloud(self) -> bool:
        """0.33: does this model run somewhere else than this computer?"""
        from .. import privacy, settings_store as ss
        b = self.backend
        base = b.get('base') or ss.PROVIDERS.get(b.get('provider', ''), {}).get('base', '') or \
            ('http://127.0.0.1:11434' if b.get('kind') == 'ollama' else '')
        return b.get('kind') != 'fake' and not privacy.is_local_url(base)

    def prompt_messages(self, messages: list[dict]):
        self.pending = True
        self._streamed = False
        state = {'cancelled': False}
        self._state = state
        from .. import privacy
        try:
            conf = dict(self.privacy_conf() or {}) if hasattr(self, 'privacy_conf') else {}
        except Exception:
            conf = {}
        pseudo = None
        if self._cloud() and privacy.setting(conf, 'privacy_pseudonymise'):
            pseudo = privacy.for_conf(conf)            # 0.33: personal details stay here (turned back in the answer)

        def chunk(piece, st=state):
            if not st['cancelled'] and pseudo is None:   # a pseudonymised answer is shown whole, turned back
                self.loop.call_soon(self._chunk, piece, owner=self)

        def work(st=state):
            sent = list(messages)
            if pseudo is not None:
                if privacy.setting(conf, 'privacy_local_filter'):
                    local = _local_filter_backend()
                    if local:
                        privacy.apply_found(pseudo, privacy.find_terms(
                            '\n'.join(m.get('content', '') for m in sent if m.get('role') == 'user'), local))
                sent = privacy.scrub_messages(sent, pseudo)
            result = self.chat_function(self.backend, sent, chunk, lambda: st['cancelled'])
            if self._cloud():
                from urllib.parse import urlsplit
                from .. import settings_store as ss
                base = self.backend.get('base') or ss.PROVIDERS.get(self.backend.get('provider', ''), {}).get('base', '')
                privacy.record('Cloud model (API key)', urlsplit(base).hostname or self.backend.get('provider', ''),
                               'chat with ' + str(self.backend.get('model', ''))[:60],
                               sum(len(m.get('content', '')) for m in sent), pseudo.summary() if pseudo else {},
                               '' if pseudo else 'pseudonymising off')
            if pseudo is not None:
                result = dict(result, text=pseudo.restore(result.get('text', '')))
            return result
        self.worker = Worker(self.loop, work, self._answer, self._failed)

    def _chunk(self, piece):
        if self.pending:
            self._streamed = True
            self.text.emit(piece)

    def _answer(self, result):
        if not self.pending:
            return
        self.pending = False
        if not self._streamed:
            self.text.emit(result.get('text', ''))
        if result.get('model'):
            self.model.emit(result['model'])
        if result.get('usage'):
            self.usage.emit(result['usage'])
        if result.get('stats'):
            self.stats.emit(result['stats'])
        if result.get('ratelimit'):
            self.limits.emit({'group': 'api', 'headers': result['ratelimit'], 'account': self.backend.get('provider', ''),
                              'source': 'reported by the provider API (rate-limit headers)'})
        self.settled.emit()

    def _failed(self, exc):
        if not self.pending:
            return
        self.pending = False
        self.error.emit(redact(str(exc))[:600])
        self.settled.emit()

    def abort(self):
        if getattr(self, '_state', None):
            self._state['cancelled'] = True
        if self.pending:
            self.pending = False
            self.log.emit('Stopped.')
            self.settled.emit()

    def shutdown(self):
        self.abort()
        self.close()


CLAUDE_EFFORTS = ('low', 'medium', 'high', 'xhigh', 'max')
CODEX_EFFORTS = ('minimal', 'low', 'medium', 'high', 'xhigh')
API_EFFORTS = ('minimal', 'low', 'medium', 'high', 'xhigh', 'max')
_MODEL_ID = re.compile(r'[A-Za-z0-9._\-\[\]:/]{1,80}')


def clean_model(model) -> str:
    model = str(model or '').strip()
    return model if _MODEL_ID.fullmatch(model) else ''


def choice_args(kind: str, model: str = '', effort: str = '') -> tuple[list[str], dict]:
    """0.24: the model and the effort the user chose in the message box, as command-line options and environment of
    the agent's process. Empty choices keep the agent's own defaults (its settings file)."""
    model, effort = clean_model(model), str(effort or '').strip().lower()
    if kind == 'claude-code':
        args = ['--model', model] if model else []
        env = {'CLAUDE_CODE_EFFORT_LEVEL': effort} if effort in CLAUDE_EFFORTS else {}
        return args, env
    if kind == 'codex':
        args = ['-m', model] if model else []
        if effort in CODEX_EFFORTS:
            args += ['-c', f'model_reasoning_effort="{effort}"']
        return args, {}
    return [], {}


def effort_label(effort: str) -> str:
    return {'minimal': 'minimal', 'low': 'low', 'medium': 'medium', 'high': 'high', 'xhigh': 'extra high',
            'max': 'max'}.get(str(effort or ''), '')
