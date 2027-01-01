"""Section 2 of the UX patch: usage rings only for cloud model accounts, refresh on request,
automatic refresh of stale values at start, and never a fabricated value."""
from __future__ import annotations

import json
import subprocess
import time

from engine_helpers import Api


def test_one_ring_per_cloud_account():
    from agent_hub import usage_refresh
    backends = [{'key': 'claude-code', 'kind': 'claude-code', 'group': 'anthropic'},
                {'key': 'codex', 'kind': 'codex', 'group': 'openai'},
                {'key': 'api:m', 'kind': 'api', 'group': 'api', 'provider': 'mistral'},
                {'key': 'ollama:q', 'kind': 'ollama', 'group': 'local'}]
    assert usage_refresh.ring_keys(backends) == ['anthropic', 'openai', 'api:mistral']
    assert usage_refresh.ring_keys(backends[1:]) == ['openai', 'api:mistral']
    assert usage_refresh.account_group({'group': 'anthropic'}, '') == 'anthropic'


def test_native_rings_have_no_local_model(tmp_path):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from agent_hub.core import HubCore
    from agent_hub.ui.usage_rings import accounts
    core = HubCore(tmp_path / 'hub')
    try:
        core.backends = [{'key': 'ollama:q', 'kind': 'ollama', 'label': 'Local', 'group': 'local', 'tools': False},
                         {'key': 'claude-code', 'kind': 'claude-code', 'label': 'Claude Code', 'group': 'anthropic',
                          'tools': True}]
        assert [a['key'] for a in accounts(core)] == ['anthropic']
    finally:
        core.shutdown()


def test_refresh_claude_reads_the_windows_of_one_tiny_request(tmp_path, monkeypatch):
    from agent_hub import usage_refresh
    from agent_hub.limits import Limits
    calls = []
    out = '\n'.join([json.dumps({'type': 'system', 'subtype': 'init'}),
                     json.dumps({'type': 'rate_limit_event', 'rate_limit_info': {
                         'status': 'allowed', 'unifiedWindows': {
                             'five_hour': {'utilization': 0.18, 'resetsAt': int(time.time()) + 3600},
                             'seven_day': {'utilization': 0.3, 'resetsAt': int(time.time()) + 86400 * 4}}}}),
                     json.dumps({'type': 'result', 'subtype': 'success', 'result': 'ok'})])

    def fake_run(args, **kw):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, out, '')
    monkeypatch.setattr(usage_refresh.subprocess, 'run', fake_run)
    monkeypatch.setattr('agent_hub.agents.platform_util.resolve_command', lambda exe: (exe, []))
    limits = Limits(tmp_path)
    result = usage_refresh.refresh('anthropic', limits, [{'key': 'claude-code', 'executable': '/bin/claude'}])
    assert result['ok'] and result['observed']
    args = next(a for a in calls if '-p' in a)          # (other subprocess calls: node version)
    # cheapest model, one-word prompt, no tools, no MCP servers, nothing saved
    assert args[args.index('--model') + 1] == 'haiku' and args[args.index('--tools') + 1] == ''
    assert '--strict-mcp-config' in args and '--no-session-persistence' in args and args[-1] == 'Reply with: ok'
    entry = limits.get('anthropic')
    assert round(entry['windows']['five_hour']['used'], 2) == 0.18 and 'seven_day' in entry['windows']
    assert usage_refresh.human_age(entry['observed']) == 'updated just now'
    assert usage_refresh.human_age(time.time() - 180) == 'updated 3 min ago'
    assert usage_refresh.human_age(time.time() - 7300) == 'updated 2 h ago'
    assert usage_refresh.human_age(None) == 'never updated'


def test_refresh_never_fabricates(tmp_path, monkeypatch):
    from agent_hub import usage_refresh
    from agent_hub.limits import Limits
    monkeypatch.setattr(usage_refresh.subprocess, 'run', lambda args, **kw: subprocess.CompletedProcess(
        args, 0, json.dumps({'type': 'result', 'subtype': 'success', 'result': 'ok'}), ''))
    monkeypatch.setattr('agent_hub.agents.platform_util.resolve_command', lambda exe: (exe, []))
    limits = Limits(tmp_path)
    result = usage_refresh.refresh('anthropic', limits, [{'key': 'claude-code', 'executable': '/bin/claude'}])
    assert not result['ok'] and result['reason'] and limits.get('anthropic') is None
    monkeypatch.setattr(usage_refresh.shutil, 'which', lambda name: None)
    assert usage_refresh.refresh('anthropic', limits, [])['reason'] == 'Claude Code is not installed.'
    monkeypatch.setenv('HOME', str(tmp_path / 'nohome'))
    monkeypatch.setattr(usage_refresh, 'refresh', usage_refresh.refresh)
    res = usage_refresh.refresh('api:mistral', limits, [])
    assert not res['ok'] and 'per-minute' in res['reason']


def test_stale_values_are_refreshed_at_start_only_when_allowed(tmp_path, monkeypatch):
    from agent_hub import usage_refresh
    from agent_hub.limits import Limits
    limits = Limits(tmp_path)
    limits.record('anthropic', {'five_hour': {'used': 0.5, 'resets_at': time.time() + 600, 'window_s': 18000}}, 'x')
    data = json.loads(limits.path.read_text())
    data['anthropic']['observed'] = time.time() - 4 * 3600                  # four hours old
    limits.path.write_text(json.dumps(data))
    limits.record('openai', {'five_hour': {'used': 0.1, 'resets_at': time.time() + 600, 'window_s': 18000}}, 'x')
    backends = [{'key': 'claude-code', 'kind': 'claude-code', 'group': 'anthropic'},
                {'key': 'codex', 'kind': 'codex', 'group': 'openai'}]
    assert usage_refresh.stale_groups(limits, ['anthropic', 'openai', 'api:x']) == ['anthropic']
    refreshed = []
    monkeypatch.setattr(usage_refresh, 'refresh', lambda g, lim, b: refreshed.append(g) or {'ok': True})
    monkeypatch.delenv('AGENT_HUB_NO_AUTO_REFRESH', raising=False)
    assert usage_refresh.auto_refresh({'usage_auto_refresh': False}, limits, backends) == []
    done = []
    assert usage_refresh.auto_refresh({'usage_auto_refresh': True}, limits, backends,
                                      on_done=lambda: done.append(1)) == ['anthropic']
    end = time.time() + 5
    while not done and time.time() < end:
        time.sleep(0.02)
    assert refreshed == ['anthropic'] and done
    from agent_hub import settings
    # 0.33.1 (asked for: nothing leaves without a reason): off by default, one switch in Settings turns it on
    assert settings.DEFAULTS['usage_auto_refresh'] is False


def test_usage_api_lists_rings_reasons_and_refresh(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    (tmp_path / 'home').mkdir()
    from agent_hub import usage_refresh
    from agent_hub.engine.runner import start
    handle = start(tmp_path / 'data', detect=False, ticker=False)
    try:
        handle.engine.call(lambda: setattr(handle.engine, 'backends', [
            {'key': 'ollama:q', 'kind': 'ollama', 'label': 'Local', 'group': 'local', 'tools': False},
            {'key': 'claude-code', 'kind': 'claude-code', 'label': 'Claude Code', 'group': 'anthropic',
             'tools': True, 'executable': '/bin/claude'}]))
        api = Api(handle.url, handle.token())
        u = api.get('/api/v1/usage')
        assert u['rings'] == ['anthropic'] and u['limits'] == {'anthropic': None}
        assert 'Refresh' in u['reasons']['anthropic'] and u['refreshable'] == ['anthropic']
        monkeypatch.setattr(usage_refresh, 'probe_claude', lambda exe='': (
            {'five_hour': {'used': 0.2, 'resets_at': time.time() + 600, 'window_s': 18000}}, ''))
        res = api.post('/api/v1/usage/refresh', {'group': 'anthropic'})
        assert res['ok'] and res['updated'] == 'updated just now'
        u = api.get('/api/v1/usage')
        assert u['limits']['anthropic']['updated'] == 'updated just now'
    finally:
        handle.stop()
