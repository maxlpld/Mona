"""Claude Code and OpenAI Codex CLI as assistant backends — Qt-free part.

Both agents are used through their documented non-interactive modes and their
own sign-in (Claude Pro/Max/Team or Anthropic Console account for Claude Code;
ChatGPT account or API key for Codex). SPM Studio never reads their tokens.

* Claude Code: ``claude -p --output-format stream-json --verbose
  --include-partial-messages [--resume <session_id>] --permission-mode <mode>``;
  the prompt is written to stdin. Events: ``system/init`` (session_id, model),
  ``stream_event`` (text deltas), ``assistant`` (full message), ``result``.
* Codex: ``codex exec --json --skip-git-repo-check --sandbox <mode> -`` and
  ``codex exec resume <thread_id> --json … -`` for follow-ups; the prompt is
  read from stdin (``-``). Events: ``thread.started`` (thread_id),
  ``item.started``/``item.completed`` (agent_message, command_execution, …),
  ``turn.completed``, ``turn.failed``, ``error``.
"""
from __future__ import annotations
import json
import shutil
import subprocess
from pathlib import Path

from . import platform_util as pu

AGENTS = {
    'claude-code': {'label': 'Claude Code', 'exe': 'claude',
                    'login': [], 'login_hint': 'Claude Code opens; follow its sign-in (type /login if asked), then /exit.',
                    'install_unix': 'curl -fsSL https://claude.ai/install.sh | bash',
                    'install_windows': 'irm https://claude.ai/install.ps1 | iex',
                    'docs': 'https://docs.claude.com/en/docs/claude-code/setup'},
    'codex': {'label': 'OpenAI Codex CLI', 'exe': 'codex',
              'login': ['login'], 'login_hint': 'Your browser opens to sign in with ChatGPT (or use an API key).',
              'npm': '@openai/codex',
              'docs': 'https://developers.openai.com/codex/cli'},
}


def detect(agent: str) -> str:
    """Path of the agent CLI if installed (PATH, usual per-user locations, SPM runtime)."""
    meta = AGENTS[agent]
    found = shutil.which(meta['exe'])
    if found:
        return found
    home = Path.home()
    names = [meta['exe'] + ('.exe' if pu.IS_WINDOWS else '')]
    if pu.IS_WINDOWS:
        names.append(meta['exe'] + '.cmd')
    folders = [home / '.local' / 'bin', home / '.claude' / 'local', home / '.npm-global' / 'bin']
    if pu.IS_WINDOWS:
        import os
        folders += [Path(os.environ.get('APPDATA', home)) / 'npm', home / '.local' / 'bin']
    from ..host import current
    folders += [Path(f) for f in current().extra_bin_dirs()]
    for folder in folders:
        for name in names:
            p = folder / name
            if p.is_file():
                return str(p)
    return ''


def version(executable: str) -> str:
    try:
        program, prefix = pu.resolve_command(executable)
        r = subprocess.run([program, *prefix, '--version'], capture_output=True, text=True, timeout=20,
                           env=pu.command_env(), **pu.hidden_window())
        return (r.stdout or r.stderr).strip().splitlines()[0][:80] if (r.stdout or r.stderr).strip() else ''
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return ''


def build_args(agent: str, session: str, tools: bool, system_text: str = '',
               allowed_tools=(), extra_dirs=()) -> list[str]:
    """``extra_dirs`` (v0.0.12): SPM Studio folders the agent may also change when tools are on
    (scripts, customization, documents, the app's own source), besides its working folder."""
    dirs = [str(d) for d in extra_dirs if d] if tools else []
    if agent == 'claude-code':
        args = ['-p', '--output-format', 'stream-json', '--verbose', '--include-partial-messages',
                # plan = read-only analysis; acceptEdits = may write files in its working folder
                '--permission-mode', 'acceptEdits' if tools else 'plan']
        for d in dirs:
            args += ['--add-dir', d]
        if allowed_tools:
            # v0.0.5: the read-only literature servers (Consensus, Zotero) the user connected in
            # Settings › Literature may be called without a prompt; a non-interactive turn cannot ask.
            args += ['--allowedTools', ','.join(allowed_tools)]
        if session:
            args += ['--resume', session]
        if system_text:
            args += ['--append-system-prompt', system_text]
        return args
    if agent == 'codex':
        sandbox = 'workspace-write' if tools else 'read-only'
        roots = []
        if dirs:
            roots = ['-c', 'sandbox_workspace_write.writable_roots=[' +
                     ','.join(json.dumps(d) for d in dirs) + ']']
        if session:
            return ['exec', 'resume', session, '--json', '--skip-git-repo-check',
                    '-c', f'sandbox_mode="{sandbox}"'] + roots + ['-']
        return ['exec', '--json', '--skip-git-repo-check', '--sandbox', sandbox] + roots + ['-']
    raise ValueError('Unknown agent ' + agent)


def context_size(usage) -> int:
    """0.27: the tokens a model call had in its context (everything it read, cached or not, and what it wrote)."""
    if not isinstance(usage, dict):
        return 0
    return sum(int(usage.get(k) or 0) for k in ('input_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens',
                                                'output_tokens'))


class CliEvents:
    """Reduce one agent's JSON lines to (kind, value): text · replace · log · activity ·
    error · done · model · session."""
    def __init__(self, agent: str):
        self.agent = agent
        self.streamed = False
        self.any_text = False

    def interpret(self, event: dict):
        out = self._claude(event) if self.agent == 'claude-code' else self._codex(event)
        if any(k == 'text' and v.strip() for k, v in out):
            self.any_text = True
        return out

    def _claude(self, e):
        typ = e.get('type')
        # 0.26: the thoughts and the tools of the agent, as steps (a helper's own steps are left inside its step)
        inner = bool(e.get('parent_tool_use_id'))
        if typ == 'user' and not inner:
            from .steps import result_text
            parts = (e.get('message') or {}).get('content')
            return [('step', {'id': str(p.get('tool_use_id') or ''), 'end': True, 'ok': not p.get('is_error'), 'result': result_text(p.get('content'))})
                    for p in (parts if isinstance(parts, list) else []) if isinstance(p, dict) and p.get('type') == 'tool_result']
        if inner:
            return []
        if typ == 'rate_limit_event' and isinstance(e.get('rate_limit_info'), dict):
            return [('limits', {'group': 'anthropic', 'info': e['rate_limit_info'],
                                'source': 'reported by Anthropic (Claude Code rate-limit event)'})]
        if typ == 'system' and e.get('subtype') == 'init':
            out = [('session', str(e.get('session_id', '')))]
            if e.get('model'):
                out.append(('model', str(e['model'])))
            return out
        if typ == 'stream_event':
            ev = e.get('event') or {}
            delta = ev.get('delta') or {}
            if ev.get('type') == 'message_start':          # 0.27: how full the context is, at every model call
                n = context_size((ev.get('message') or {}).get('usage'))
                return [('context', {'tokens': n})] if n else []
            if ev.get('type') == 'content_block_delta' and delta.get('type') == 'text_delta':
                self.streamed = True
                return [('text', str(delta.get('text', '')))]
            if ev.get('type') == 'content_block_delta' and delta.get('type') == 'thinking_delta' and delta.get('thinking'):
                return [('thought', str(delta['thinking']))]
            if ev.get('type') == 'content_block_start' and (ev.get('content_block') or {}).get('type') == 'thinking':
                return [('thought', None)]                      # a new thought begins
            return []
        if typ == 'assistant':
            out = []
            n = context_size((e.get('message') or {}).get('usage'))
            if n:
                out.append(('context', {'tokens': n}))
            for part in ((e.get('message') or {}).get('content') or []):
                if part.get('type') == 'tool_use':
                    from .steps import describe
                    out.append(('activity', 'Running tool: ' + str(part.get('name', 'tool'))))
                    out.append(('step', {'id': str(part.get('id') or ''), **describe(part.get('name'), part.get('input'))}))
                elif part.get('type') == 'text' and not self.streamed:
                    out.append(('text', str(part.get('text', ''))))
            if self.streamed:
                out.append(('text', '\n\n'))          # message boundary between tool rounds
            return out
        if typ == 'result':
            out = [('session', str(e.get('session_id', '')))] if e.get('session_id') else []
            # 0.32.2: the real size of the model's context window, as Claude Code reports it (a 1M model was shown
            # as "357,822 of 200,000 — full" after a single question)
            windows = [int((m or {}).get('contextWindow') or 0) for m in (e.get('modelUsage') or {}).values()
                       if isinstance(m, dict)] if isinstance(e.get('modelUsage'), dict) else []
            if windows and max(windows) > 0:
                out.append(('context', {'tokens': 0, 'window': max(windows)}))
            u = e.get('usage') or {}
            if isinstance(u, dict) and u:
                out.append(('usage', {'input_tokens': int(u.get('input_tokens') or 0),
                                      'output_tokens': int(u.get('output_tokens') or 0),
                                      'cached_tokens': int(u.get('cache_read_input_tokens') or 0),
                                      'cache_write_tokens': int(u.get('cache_creation_input_tokens') or 0),
                                      'cost_usd': e.get('total_cost_usd'),
                                      'source': 'reported by Claude Code'}))
            if e.get('is_error') or e.get('subtype') not in (None, 'success'):
                out.append(('error', str(e.get('result') or e.get('subtype') or 'Claude Code error')))
            elif not self.any_text and e.get('result'):
                out.append(('replace', str(e['result'])))
            out.append(('done', 'result'))
            return out
        return []

    def _codex(self, e):
        typ = e.get('type')
        payload = e.get('payload') if isinstance(e.get('payload'), dict) else e.get('msg') if isinstance(e.get('msg'), dict) else e
        if isinstance(payload, dict) and isinstance(payload.get('info'), dict) and \
                isinstance(payload['info'].get('last_token_usage'), dict):
            last = payload['info']['last_token_usage']          # 0.27: the context of the last model call
            ctx = {'tokens': int(last.get('input_tokens') or 0) + int(last.get('output_tokens') or 0)}
            if payload['info'].get('model_context_window'):
                ctx['window'] = int(payload['info']['model_context_window'])
            out = [('context', ctx)] if ctx['tokens'] else []
            if isinstance(payload.get('rate_limits'), dict):
                out.append(('limits', {'group': 'openai', 'codex': payload['rate_limits'],
                                       'source': 'reported by OpenAI (Codex)'}))
            return out
        if isinstance(payload, dict) and isinstance(payload.get('rate_limits'), dict):
            return [('limits', {'group': 'openai', 'codex': payload['rate_limits'],
                                'source': 'reported by OpenAI (Codex)'})]
        if typ == 'thread.started':
            out = [('session', str(e.get('thread_id', '')))]
            model = codex_model()
            return out + ([('model', model)] if model else [])
        if typ in ('item.started', 'item.completed'):
            item = e.get('item') or {}
            kind = item.get('type') or item.get('item_type')
            steps = self._codex_step(kind, item, typ == 'item.completed')
            if steps is not None:
                return steps
            if typ == 'item.completed' and kind in ('agent_message', 'assistant_message'):
                text = str(item.get('text', ''))
                piece = ('\n\n' + text) if self.streamed else text
                self.streamed = True
                return [('text', piece)]
            if typ == 'item.started' and kind == 'command_execution':
                return [('activity', 'Running tool: ' + str(item.get('command', 'command'))[:80])]
            if typ == 'item.completed' and kind == 'file_change':
                return [('log', 'Codex changed files')]
            if typ == 'item.completed' and kind == 'error':
                return [('log', 'Codex: ' + str(item.get('message', '')))]
            return []
        if typ == 'turn.completed':
            u = e.get('usage') or {}
            out = []
            if isinstance(u, dict) and u:
                out.append(('usage', {'input_tokens': int(u.get('input_tokens') or 0),
                                      'output_tokens': int(u.get('output_tokens') or 0),
                                      'cached_tokens': int(u.get('cached_input_tokens') or 0),
                                      'source': 'reported by Codex'}))
            return out + [('done', 'turn.completed')]
        if typ == 'turn.failed':
            err = e.get('error') or {}
            return [('error', str(err.get('message') if isinstance(err, dict) else err) or 'Codex turn failed'),
                    ('done', 'turn.failed')]
        if typ == 'error':
            return [('error', str(e.get('message') or 'Codex error'))]
        return []


def _codex_step(self, kind, item: dict, ended: bool):
    """0.26: a Codex item as a step (None: not one of these, handled as before)."""
    from .steps import describe, _cut
    if kind == 'reasoning':
        return [('thought', None), ('thought', str(item.get('text') or ''))] if ended and item.get('text') else []
    names = {'command_execution': ('Bash', lambda: {'command': item.get('command')}), 'web_search': ('WebSearch', lambda: {'query': item.get('query')}),
             'todo_list': ('TodoWrite', lambda: {'todos': item.get('items')}),
             'mcp_tool_call': ('mcp__%s__%s' % (item.get('server'), item.get('tool')), lambda: item.get('arguments') if isinstance(item.get('arguments'), dict) else {}),
             'file_change': ('Edit', lambda: {'file_path': ', '.join(str(c.get('path')) for c in item.get('changes') or [] if isinstance(c, dict))})}
    if kind not in names:
        return None
    tool, args = names[kind]
    sid = str(item.get('id') or '')
    out = []
    if not ended or kind in ('file_change', 'todo_list', 'web_search'):
        out.append(('step', {'id': sid, **describe(tool, args())}))
    if not ended and kind == 'command_execution':
        out.insert(0, ('activity', 'Running tool: ' + str(item.get('command', 'command'))[:80]))
    if ended:
        text = item.get('aggregated_output') or item.get('output') or ''
        if kind == 'mcp_tool_call':
            from .steps import result_text
            res = item.get('result') if isinstance(item.get('result'), dict) else {}
            text = result_text(res.get('content')) or str((item.get('error') or {}).get('message') if isinstance(item.get('error'), dict) else item.get('error') or '')
        out.append(('step', {'id': sid, 'end': True, 'ok': item.get('exit_code') in (None, 0) and item.get('status') not in ('failed', 'declined'), 'result': _cut(text)}))
        if kind == 'file_change':
            out.append(('log', 'Codex changed files'))
    return out


CliEvents._codex_step = _codex_step


def codex_model(home=None) -> str:
    """The model Codex uses (its own ``~/.codex/config.toml``; Agent Hub never passes ``-m``), or ''."""
    import re
    from pathlib import Path
    try:
        text = (Path(home or Path.home()) / '.codex' / 'config.toml').read_text(encoding='utf8')
    except OSError:
        return ''
    top = re.split(r'^\s*\[', text, maxsplit=1, flags=re.M)[0]          # top-level keys only
    m = re.search(r'^\s*model\s*=\s*"([^"]{1,80})"', top, re.M)
    return m.group(1) if m else ''
