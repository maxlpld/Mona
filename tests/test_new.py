"""Agent Hub 0.2 logic (no Qt): host independence, brainstorming enforcement, usage honesty, migration,
routing profiles, connections, monitoring, store additions."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from agent_hub import brainstorm, migrate, monitor, scheduler, settings_store as ss
from agent_hub import settings as hubsettings
from agent_hub.store import Store
from agent_hub.usage import UNAVAILABLE, Ledger, estimate_tokens

SRC = Path(__file__).resolve().parents[1] / 'src'


def conf(**kw):
    return {**hubsettings.DEFAULTS, **kw}


# ------------------------------------------------------------------ independence
def test_engine_never_imports_a_host():
    code = ('import sys; sys.path.insert(0, %r)\n'
            'import agent_hub, agent_hub.store, agent_hub.policy, agent_hub.scheduler, agent_hub.context, '
            'agent_hub.brainstorm, agent_hub.usage, agent_hub.monitor, agent_hub.settings_store, agent_hub.migrate, '
            'agent_hub.github, agent_hub.launcher, agent_hub.host, agent_hub.agents.providers, '
            'agent_hub.agents.ollama, agent_hub.agents.security, agent_hub.agents.platform_util, '
            'agent_hub.agents.cli_events, agent_hub.voice.speech\n'
            'agent_hub.scheduler.detect_backends({}, ollama_timeout=0.1)\n'
            "print('spm_studio' in sys.modules)" % str(SRC))
    out = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == 'False'


def test_host_contract_defaults():
    from agent_hub import host
    h = host.Host()
    assert h.managed_pi() is None and h.app_folders() == [] and h.base_context(Path('.'), True) == ''
    assert host.compatible((1, 0), (2, 0)) and not host.compatible((2, 0), (3, 0))
    assert {p['id'] for p in h.default_projects()} >= {'everyday', 'research', 'programming'}


# ------------------------------------------------------------------ store additions
def test_pin_archive_meta_edit(tmp_path):
    s = Store(tmp_path)
    a, b = s.new_chat(), s.new_chat()
    s.add_message(a['id'], 'user', 'first')
    s.add_message(a['id'], 'assistant', 'reply')
    s.set_flag(b['id'], 'pinned', True)
    assert s.chats()[0]['id'] == b['id']                  # pinned first
    s.set_flag(a['id'], 'archived', True)
    assert [c['id'] for c in s.chats()] == [b['id']]
    assert [c['id'] for c in s.chats(archived=True)] == [a['id']]
    assert len(s.chats(archived=None)) == 2
    assert s.drop_last_reply(a['id']) and s.get_chat(a['id'])['messages'][-1]['role'] == 'user'
    assert s.edit_last_user(a['id']) == 'first' and s.get_chat(a['id'])['messages'] == []
    s.set_meta(a['id'], mode='brainstorm', draft='half a sentence', links={'executions': ['x']})
    again = Store(tmp_path).get_chat(a['id'])
    assert again['mode'] == 'brainstorm' and again['draft'] == 'half a sentence'


# ------------------------------------------------------------------ brainstorming (enforced)
@pytest.mark.parametrize('tool', ['Bash', 'Write', 'Edit', 'MultiEdit', 'NotebookEdit', 'Task', 'mcp__gmail__send',
                                  'bash', 'write', 'edit', 'hub_move'])
def test_brainstorm_blocks_execution(tool):
    assert brainstorm.tool_decision(tool, conf(), 0)[0] == 'deny'
    assert brainstorm.tool_decision(tool, conf(brainstorm_research=True), 0)[0] == 'deny'


def test_brainstorm_research_is_bounded():
    assert brainstorm.tool_decision('Read', conf(), 0)[0] == 'deny'                  # research off by default
    c = conf(brainstorm_research=True, brainstorm_max_tool_calls=2)
    assert brainstorm.tool_decision('Read', c, 0)[0] == 'allow'
    assert brainstorm.tool_decision('WebSearch', c, 1)[0] == 'allow'
    verdict, reason = brainstorm.tool_decision('Grep', c, 2)
    assert verdict == 'deny' and 'budget' in reason
    assert brainstorm.agent_flags('claude-code') == {'permission_mode': 'plan'}
    assert brainstorm.agent_flags('codex') == {'sandbox': 'read-only'}


B = [{'key': 'claude-code', 'kind': 'claude-code', 'label': 'Claude Code', 'group': 'anthropic', 'tools': True},
     {'key': 'api:x', 'kind': 'api', 'label': 'API', 'group': 'api', 'tools': False, 'model': 'cheap'},
     {'key': 'ollama:qwen3.5:9b', 'kind': 'ollama', 'label': 'L9', 'group': 'local', 'tools': False,
      'model': 'qwen3.5:9b', 'size': 9},
     {'key': 'ollama:qwen3.5:0.8b', 'kind': 'ollama', 'label': 'Judge', 'group': 'local', 'tools': False,
      'model': 'qwen3.5:0.8b', 'size': 1}]


def test_spec_and_final_prompt():
    msgs = [{'role': 'assistant', 'content': 'Idea.\n<spec>\nObjective: A\n</spec>'},
            {'role': 'assistant', 'content': 'Better.\n<spec>\nObjective: B\nOpen questions: - C?\n</spec>'}]
    assert brainstorm.latest_spec(msgs).startswith('Objective: B')
    assert brainstorm.strip_spec(msgs[1]['content']) == 'Better.'
    req = brainstorm.final_prompt_request()
    for section in ('Existing functionality to preserve', 'Acceptance criteria', 'Unresolved questions',
                    'rollback'):
        assert section in req


# ------------------------------------------------------------------ 0.24: no routing profiles
def test_a_busy_model_never_switches_without_permission():
    d = scheduler.plan('claude-code', B, {'anthropic': 1}, conf(when_busy='queue'))
    assert d['action'] == 'queue' and d['backend'] == 'claude-code'
    d = scheduler.plan('claude-code', B, {}, conf())
    assert d['action'] == 'run' and d['backend'] == 'claude-code'


# ------------------------------------------------------------------ usage honesty
def test_usage_reported_vs_estimated(tmp_path):
    led = Ledger(tmp_path)
    led.record(chat='c1', project='', backend='claude-code', group='anthropic', account='Claude subscription',
               model='sonnet', usage={'input_tokens': 1000, 'output_tokens': 200, 'cost_usd': 0.01,
                                      'source': 'reported by Claude Code'})
    e = led.record(chat='c2', project='', backend='ollama:x', group='local', account='this computer', model='x',
                   usage=None, prompt_text='a' * 400, reply_text='b' * 800, mode='brainstorm')
    assert e['estimated'] and e['input_tokens'] == 100 and e['output_tokens'] == 200
    rows = {r['group']: r for r in led.summary()}
    claude = rows['anthropic']
    assert claude['tokens_5h'] == 1200 and not claude['estimated'] and claude['cost_usd_week'] == 0.01
    assert claude['quota'] is None and claude['reset'] is None and claude['quota_reason'] == UNAVAILABLE
    assert rows['local']['estimated'] and rows['local']['estimated_share'] == 1.0
    assert led.chat_tokens('c2', mode='brainstorm') == 300 and led.chat_tokens('c2', mode='normal') == 0
    assert estimate_tokens('abcd' * 10) == 10


def test_parsers_report_usage():
    from agent_hub.agents.cli_events import CliEvents
    out = CliEvents('claude-code').interpret({'type': 'result', 'subtype': 'success', 'result': 'x',
                                              'usage': {'input_tokens': 5, 'output_tokens': 7,
                                                        'cache_read_input_tokens': 2}, 'total_cost_usd': 0.003})
    usage = dict(out)['usage']
    assert usage['input_tokens'] == 5 and usage['cached_tokens'] == 2 and usage['source'] == 'reported by Claude Code'
    out = CliEvents('codex').interpret({'type': 'turn.completed', 'usage': {'input_tokens': 9, 'output_tokens': 3,
                                                                           'cached_input_tokens': 4}})
    assert dict(out)['usage']['cached_tokens'] == 4 and ('done', 'turn.completed') in out
    assert 'usage' not in dict(CliEvents('codex').interpret({'type': 'turn.completed'}))


# ------------------------------------------------------------------ migration (copy, never move)
def test_migration_copies_and_never_overwrites(tmp_path):
    legacy = tmp_path / 'legacy'
    old = Store(legacy)
    chat = old.new_chat()
    old.add_message(chat['id'], 'user', 'hello from beta.7')
    shared = tmp_path / 'shared'
    result = migrate.migrate_legacy(shared, [legacy])
    assert result['copied'] == str(legacy)
    assert Store(shared).get_chat(chat['id'])['messages'][0]['content'] == 'hello from beta.7'
    assert (legacy / 'chats' / f"{chat['id']}.json").exists()                         # original untouched
    old.add_message(chat['id'], 'user', 'newer in legacy')
    migrate.migrate_legacy(shared, [legacy])                                           # runs once only
    assert len(Store(shared).get_chat(chat['id'])['messages']) == 1
    fresh = tmp_path / 'fresh'
    Store(fresh).new_chat()
    assert migrate.migrate_legacy(fresh, [legacy])['copied'] == ''                     # newer data wins


# ------------------------------------------------------------------ connections
def test_connections_keep_keys_out_of_files():
    conn = ss.add_connection('openai', label='Work', model='gpt-x', api_key='sk-SECRETSECRETSECRET1234')
    raw = (ss._file()).read_text()
    assert 'SECRET' not in raw and conn['id'] in raw
    assert ss.api_key(conn) == 'sk-SECRETSECRETSECRET1234'               # session store when no keyring
    local = ss.add_connection('lmstudio', model='qwen')
    assert local['base'].startswith('http://127.0.0.1')
    backends = scheduler.detect_backends(ss.load_ai(), ollama_timeout=0.05)
    keys = {b['key']: b for b in backends}
    assert keys[f"api:{conn['id']}"]['group'] == 'api' and keys[f"api:{local['id']}"]['group'] == 'local'
    with pytest.raises(ValueError):
        ss.add_connection('custom', base='http://example.com/v1')          # remote plain HTTP refused
    ss.remove_connection(conn['id'])
    assert ss.api_key(conn) == ''


# ------------------------------------------------------------------ monitoring
def test_monitor_sample_never_invents():
    s = monitor.sample(None)
    assert isinstance(s, dict) and 'ts' in s and s['scope'].startswith('host-wide')
    for gpu in s.get('gpus', []):
        assert set(gpu) >= {'name', 'vendor'}
    if 'cpu' in s:
        assert s['cpu'] is None or 0 <= s['cpu'] <= 100


def test_ollama_suggest_fits_memory():
    from agent_hub.agents import ollama
    gb = 1024 ** 3
    assert ollama.suggest({'gpu_memory_bytes': 12 * gb, 'ram_bytes': 32 * gb})['tag'] == 'qwen3.5:9b'
    assert ollama.suggest({'gpu_memory_bytes': 0, 'ram_bytes': 12 * gb})['runs_on'].startswith('CPU')
    assert ollama.suggest({'gpu_memory_bytes': 0, 'ram_bytes': 4 * gb}) is None


def test_voice_languages():
    from agent_hub.voice import speech
    assert set(speech.MODELS) == {'en', 'fr', 'de'}
    assert speech.model_url('fr').endswith('vosk-model-small-fr-0.22.zip')
    assert not speech.model_available('de')


# ------------------------------------------------------------------ icons: SPM Studio line set, never emoji
def test_no_emoji_in_the_interface_and_icons_exist():
    import ast
    import re
    from agent_hub.ui.svg_icons import ICONS
    banned = re.compile('[\U0001F000-\U0001FFFF☀-➿⬀-⯿■-◿＋⌘⏩-⏺]')
    offenders, unknown = [], []
    for path in (SRC / 'agent_hub').rglob('*.py'):
        tree = ast.parse(path.read_text(encoding='utf8'))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and banned.search(node.value):
                offenders.append(f'{path.name}:{node.lineno}: {node.value[:40]!r}')
        text = path.read_text(encoding='utf8')
        for name in re.findall(r"(?<![a-z_])(?:icon_button|set_icon|icon)\((?:[a-z_.]+, )?'([a-z][a-z0-9-]*)'", text):
            if name not in ICONS and not name.startswith('layout-'):
                unknown.append(f'{path.name}: {name}')
    assert not offenders, offenders
    assert not unknown, unknown
    for mode in ('single', 'columns', 'grid'):
        assert 'layout-' + mode in ICONS
