"""Refresh the usage rings on request, and automatically when the saved values are old (Qt-free).

* **Claude subscription** — one minimal Claude Code request (cheapest model, a one-word prompt, no tools, no MCP
  servers, no session saved), only to read the ``rate_limit_event`` it prints: the 5-hour and weekly windows as
  reported by Anthropic. It uses a tiny amount of the subscription.
* **ChatGPT subscription (Codex)** — Codex's own session logs are read again (no request is made).
* **API keys** — they report per-minute limits with each reply; nothing to refresh separately.

Nothing is ever estimated: when the provider reports nothing, the ring says "not reported yet" with the reason.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import time

STALE_S = 3 * 3600
PROBE_PROMPT = 'Reply with: ok'
REASONS = {
    'anthropic': 'Claude Code reports the 5-hour and weekly windows with each reply. Refresh sends one tiny '
                 'request to read them.',
    'openai': 'Codex writes its limits to its session logs after a reply. Refresh reads them again; send one '
              'Codex message if none is there yet.',
    'api': 'API keys report per-minute limits with each reply; they appear after the next reply.',
}


def human_age(observed: float | None, now: float | None = None) -> str:
    """'updated just now' · 'updated 3 min ago' · 'updated 2 h ago' · 'updated 3 days ago' · 'never updated'."""
    if not observed:
        return 'never updated'
    age = max(0.0, (now or time.time()) - float(observed))
    if age < 60:
        return 'updated just now'
    if age < 3600:
        return f'updated {int(age // 60)} min ago'
    if age < 86400:
        return f'updated {int(age // 3600)} h ago'
    days = int(age // 86400)
    return f"updated {days} day{'s' if days > 1 else ''} ago"


def probe_claude(executable: str = '', timeout: float = 90.0) -> tuple[dict, str]:
    """(windows, reason). Runs the minimal Claude Code request and parses its rate-limit event."""
    from .agents import platform_util as pu
    from .limits import from_claude
    exe = executable or shutil.which('claude') or ''
    if not exe:
        return {}, 'Claude Code is not installed.'
    try:
        program, prefix = pu.resolve_command(exe)
        done = subprocess.run([program, *prefix, '-p', '--model', 'haiku', '--output-format', 'stream-json',
                               '--verbose', '--tools', '', '--strict-mcp-config', '--no-session-persistence',
                               PROBE_PROMPT], capture_output=True, text=True, timeout=timeout,
                              stdin=subprocess.DEVNULL, env=pu.command_env(), **pu.hidden_window())
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return {}, 'Claude Code could not run: ' + str(exc)[:160]
    windows = {}
    for line in (done.stdout or '').splitlines():
        if '"rate_limit_event"' not in line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        info = event.get('rate_limit_info')
        if isinstance(info, dict):
            windows.update(from_claude(info))
    if windows:
        return windows, ''
    low = ((done.stdout or '') + (done.stderr or '')).lower()
    if 'not logged in' in low or 'login' in low and done.returncode:
        return {}, 'Claude Code is not signed in.'
    if 'api key' in low or 'apikey' in low:
        return {}, 'Claude Code uses an API key, which has no subscription windows.'
    return {}, 'Claude Code answered without reporting its windows (signed in with an API key or a cloud provider?).'


def refresh(group: str, limits, backends: list[dict] | None = None) -> dict:
    """Refresh one ring. ``{'ok': bool, 'reason': str, 'observed': epoch|None}``."""
    backends = list(backends or [])
    if group == 'anthropic':
        exe = next((b.get('executable', '') for b in backends if b.get('key') == 'claude-code'), '')
        windows, reason = probe_claude(exe)
        if windows:
            limits.record('anthropic', windows, 'reported by Anthropic (Claude Code, refreshed)')
            return {'ok': True, 'reason': '', 'observed': time.time()}
        return {'ok': False, 'reason': reason, 'observed': None}
    if group == 'openai':
        from .limits import codex_rate_limits
        found = codex_rate_limits()
        if found:
            windows, observed = found
            limits.record('openai', windows, 'reported by OpenAI (Codex session log)')
            return {'ok': True, 'reason': '', 'observed': observed}
        return {'ok': False, 'reason': 'No Codex session log with limits yet: send one message with Codex.',
                'observed': None}
    return {'ok': False, 'reason': REASONS['api'], 'observed': None}


def stale_groups(limits, groups, now: float | None = None, max_age: float = STALE_S) -> list[str]:
    """Rings whose saved values are older than ``max_age`` (or missing), among the refreshable ones."""
    now = now or time.time()
    out = []
    for g in groups:
        if g not in ('anthropic', 'openai'):
            continue
        entry = limits._load().get(g) or {}
        if now - float(entry.get('observed') or 0) > max_age:
            out.append(g)
    return out


def auto_refresh(conf: dict, limits, backends: list[dict], on_done=None) -> list[str]:
    """At start: refresh the stale rings in a background thread when the setting is on. Returns the groups."""
    import os
    if not conf.get('usage_auto_refresh', False) or not conf.get('usage_rings', True) or \
            os.environ.get('AGENT_HUB_NO_AUTO_REFRESH'):
        return []
    groups = sorted({b.get('group') for b in backends if b.get('kind') in ('claude-code', 'codex')})
    todo = stale_groups(limits, groups)
    if not todo:
        return []
    import threading

    def work():
        for g in todo:
            try:
                refresh(g, limits, backends)
            except Exception:
                pass
        if on_done:
            try:
                on_done()
            except Exception:
                pass
    threading.Thread(target=work, name='usage-refresh', daemon=True).start()
    return todo


def ring_keys(backends: list[dict], accounts: dict | None = None) -> list[str]:
    """One ring per cloud model account: the Claude subscription, the ChatGPT / Codex subscription and each API-key
    provider."""
    out = []
    for b in backends:
        group = b.get('group', '')
        if group in ('local', ''):
            continue
        key = 'api:' + str((b.get('connection') or {}).get('provider') or b.get('provider') or 'custom') \
            if group == 'api' else group
        if key not in out:
            out.append(key)
    order = {'anthropic': 0, 'openai': 1}
    return sorted(out, key=lambda k: (order.get(k, 2), k))


def account_group(info: dict, actual_model: str) -> str:
    """The account a reply used (its backend's account group)."""
    return (info or {}).get('group', '')
