"""Agent Hub preferences (Qt-free). Stored next to the chats as ``settings.json``."""
from __future__ import annotations

import json
from pathlib import Path

from .store import _atomic

ACCESS_MODES = ('app', 'folders', 'everywhere')
SORT_MODES = ('ask', 'auto', 'off')
BUSY_MODES = ('ask', 'auto', 'queue')
GROUPS = ('anthropic', 'openai', 'local', 'api')

DEFAULTS = {
    # Where the agent may create and change files without asking. The SPM Studio folders (scripts,
    # customization, documents, the app itself) are always included.
    'access_mode': 'app',
    'extra_folders': [],
    # Full access: no approval requests at all (commands, files anywhere, moving chats).
    'full_access': False,
    # "Always allow" answers: [{'tool': 'bash', 'prefix': 'git push'} | {'tool': 'write', 'path': '/x'} | {'tool': 'x'}]
    'always_rules': [],
    # Sorting new chats into projects: ask, move automatically, or never.
    'auto_sort': 'ask',
    # How many requests may run at the same time on one account (a Pro / Plus subscription copes with 1).
    'limits': {'anthropic': 1, 'openai': 1, 'local': 1, 'api': 3},
    # When the chosen model is busy: ask which other model to use, choose automatically, or wait.
    'when_busy': 'ask',
    # Model of new chats: a backend key ('' = the first signed-in agent). 0.24: no Auto any more — the user picks the
    # model, its version and its effort in the message box; new chats start with these.
    'default_backend': '',
    'default_model': '',                   # 0.24: the agent's model ('' = its own default; e.g. opus, sonnet, haiku)
    'default_effort': '',                  # 0.24: '' (the model's default) · low · medium · high · xhigh · max
    'default_agents': [],                  # 0.24: the specialist agents new chats ask ([] = all, the model decides)
    'recent_models': {},                   # 0.24: models typed by hand, per agent ({"codex": ["gpt-…"]})
    # The toolbar's Assistant button opens the hub (the classic panel stays reachable from the hub).
    'replace_classic': True,
    'layout': 'single',
    'sidebar': True,
    'send_with_enter': True,
    # ---- 0.12: research sources (Settings › Research sources); secrets are in the keyring or the engine vault
    'zotero_enabled': False,
    'zotero_mode': 'auto',                 # auto · database · local · web
    'zotero_library_type': 'user',         # user · group (web mode)
    'zotero_library_id': '',
    'zotero_data_dir': '',                 # '' = found automatically
    'consensus_enabled': False,
    'research_auto': True,                 # a message asking for papers or sources gets the research crew
    # ---- 0.13: the Code page
    'code_remote': True,                   # paired devices (phone, laptop, browser) may use the Code page (0.13.2: on)
    'code_remote_0132': False,             # 0.13.2: turned on once for installs that saved the old default (off)
    'code_python': '',                     # Python used to create a venv and to run code without one ('' = found)
    'code_tab_size': 4,                    # spaces per indent level (Tab key, auto-indent)
    'code_wrap': True,                     # long lines wrap at the window's edge
    'code_font_size': 13,
    'code_format_on_save': False,          # ruff/black for Python, tidy spacing for other files
    # ---- 0.26: 3D printing
    'print_ask': True,                     # a print Mona starts, continues or stops waits for a tap on its card
    'slicer_path': '',                     # '' = found, or the one Mona installed
    'push_print': True,                    # web push: a print finished, stopped or paused
    # ---- 0.28: Purrsuit
    'manim_quality': 'medium',             # low (480p, fastest) · medium (720p) · high (1080p) for lesson animations
    'manim_python': '',                    # '' = found by itself (Mona's own copy, the Docker image's, or Mona's Python)
    # ---- brainstorming
    'brainstorm_backend': '',              # '' = the chat's own model
    'brainstorm_research': False,          # bounded read-only research
    'brainstorm_max_tool_calls': 12,
    'brainstorm_budget_tokens': 60000,     # per brainstorming chat (reported, or estimated)
    # ---- voice
    'voice_backend': 'vosk',               # vosk (offline) · cloud (OpenAI-compatible, explicit consent)
    'voice_language': 'en',                # en · fr · de
    'voice_device': '',                    # '' = system default microphone
    'voice_cloud_consent': False,
    'voice_cloud_connection': '',
    'voice_shortcut': 'F11',               # hold to talk
    # ---- local monitoring
    'monitor': True,
    'monitor_interval_ms': 1000,
    # ---- usage
    'usage_warn_tokens_5h': 0,             # 0 = no warning
    # ---- embedding (hosts with a main window)
    'open_mode': 'panel',                  # panel (docked) · window
    'detached_close': 'hide',              # hide · redock
    'standalone_theme': 'auto',            # 0.14: auto (Mona / Mona Night) · mona · mona-night · light · dark · a file
    'font_scale': 100,
    # ---- 0.3: calendar, to-do and e-mail for the assistant
    'assistant_organizer': True,           # the assistant may use the calendar / to-do tools
    'assistant_mail': True,                # … and read e-mail (sending always needs the user's click)
    'assistant_reminders': True,           # it may add reminders on its own initiative (dismissible cards)
    'assistant_event_tasks': True,         # it proposes preparation / follow-up to-dos for events
    'admin_mail_detection': True,          # administrative e-mails become a to-do + form card
    'calendar_week_start': 0,              # 0 Monday · 6 Sunday
    'calendar_day_start': 8,               # first hour shown in day / week views
    'calendar_work_start': 9,
    'calendar_work_end': 18,
    'calendar_default_view': 'week',       # day · week · month · schedule
    'calendar_default_reminder': 10,       # minutes before (-1 = none)
    'calendar_notifications': True,
    'calendar_start_summary': True,        # on start: missed and upcoming reminders
    'todo_default_list': '',
    'todo_show_completed': True,
    'todo_on_calendar': True,
    'mail_poll': True,                     # background checks only when an account is connected
    'usage_rings': True,                   # per-account usage indicators in the sidebar
    'usage_auto_refresh': False,           # at start, refresh rings older than 3 h (one tiny Claude request; 0.33.1: off)
    # ---- 0.4: one engine for every client (app window, SPM Studio panel, browser, iPhone)
    'mode': '',                            # '' (first run not done) · direct · local · remote
    'theme_name': '',                      # 0.10, Settings › Personalisation: '' = Mona (light or dark like the
                                           # system), 'classic' = the look before Mona, or a theme id
    'host_theme': 'follow',                # 0.12.1: inside a host app (SPM Studio): 'follow' its theme, or 'own' (theme_name)
    'usage_icons': 'mona',                 # 0.10: usage as the fish / kibble bowl / yarn, or 'rings'
    'interface': 'web',                    # web (the engine's web interface, the default) · native (Qt widgets)
    'first_run_done': False,
    'keep_running': False,                 # local background service: runs continue after the window closes
    'remote_url': '',                      # mode 3: address of the Agent Hub server (https://….ts.net)
    'serve_hosts': [],                     # Tailscale names this engine answers to (Host / Origin check)
    'listen_everywhere': False,            # bind 0.0.0.0 — only with the acknowledged warning below
    'listen_everywhere_acknowledged': False,
    'server_port': 8765,
    'worktrees': True,                     # one git worktree per chat working in a repository
    'worktrees_root': '',                  # '' = ~/github/.worktrees
    'repos_root': '',                      # '' = ~/github (repositories cloned from a GitHub URL)
    'ci_command': '',                      # '' = ~/github/tools/local-ci when present
    'push_approval': True,                 # web push: approval cards
    'push_run_finished': True,             # … finished runs
    'push_reminder': True,                 # … calendar reminders and to-do deadlines
    'mcp_servers': [],                     # tool servers added from an approval card (disabled until enabled)
    # ---- 0.5
    'update_check_at_start': False,        # standalone app: look at the GitHub releases once at start (0.33.1: off)
    # ---- 0.7: meeting popups
    # ---- 0.27
    'show_confirmations': False,           # notices such as "Saved" or "Copied" for what you just did and can see
    'agent_accounts': [],                  # more Claude Code / Codex accounts: [{id, kind, name}], each its own sign-in
    'meeting_reminders': True,             # a compact popup before meetings (events with a video-call link)
    'meeting_reminder_minutes': 5,         # minutes before (each event can override it)
    'meeting_reminder_all_events': False,  # … also for timed events without a link
    'meeting_reminder_sound': True,
    'push_meeting': True,                  # web push: meeting popups (with a Join action)
    'todo_panel_width': 360,               # the to-do detail panel, when open
    # ---- 0.8: files and project files
    'file_search_roots': [],               # folders the assistant searches for files ([] = Downloads, Desktop,
                                           # Documents, then the home folder)
    'attach_paths': True,                  # a file path written in a message is attached automatically
    # ---- 0.24
    'app_mode': 'chat',                    # the switch at the top left: chat (assistant) · code
    'mail_watches': True,                  # "wait for the answer" watches continue a chat when the e-mail arrives
    # ---- 0.33: privacy and the offline AI (Settings › Privacy & offline AI); strict by default
    'privacy_pseudonymise': True,          # personal details replaced before a cloud model (API key) or a search
    'privacy_terms': [],                   # your own private words (names, employer, code names…)
    'privacy_local_filter': True,          # a running local model also finds names, places, organisations
    'privacy_agent_telemetry': False,      # Claude Code / Codex may send their own statistics and crash reports
    'privacy_web': True,                   # the local agent may search the web and read pages when online
    'privacy_search_url': '',              # your own SearXNG; '' = DuckDuckGo's HTML page
    'privacy_public_grammar': False,       # LaTeX spelling and grammar may use the public LanguageTool server
    'local_tools': True,                   # local models use Mona's tools themselves (files, Python, pictures…)
    'privacy_0331': False,                 # 0.33.1: the automatic requests nobody asked for were turned off once
}
EFFORTS = ('', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max')


def load(root: Path) -> dict:
    path = Path(root) / 'settings.json'
    try:
        found = json.loads(path.read_text(encoding='utf8'))
        if not isinstance(found, dict):
            found = {}
    except (OSError, ValueError):
        found = {}
    out = json.loads(json.dumps(DEFAULTS))
    for key, value in found.items():
        if key in DEFAULTS and isinstance(value, type(DEFAULTS[key])):
            out[key] = value
    if out['access_mode'] not in ACCESS_MODES:
        out['access_mode'] = 'app'
    if out['auto_sort'] not in SORT_MODES:
        out['auto_sort'] = 'ask'
    if out['when_busy'] not in BUSY_MODES:
        out['when_busy'] = 'ask'
    if not found.get('privacy_0331'):                    # 0.33.1: nothing leaves without a reason you gave
        out['usage_auto_refresh'] = False
        out['update_check_at_start'] = False
        out['privacy_0331'] = True
    if not found.get('code_remote_0132'):                # 0.13.2: continue your code from any paired device
        out['code_remote'] = True
        out['code_remote_0132'] = True
    if out['host_theme'] not in ('follow', 'own'):
        out['host_theme'] = 'follow'
    if out['zotero_mode'] not in ('auto', 'database', 'local', 'web'):
        out['zotero_mode'] = 'auto'
    if out['zotero_library_type'] not in ('user', 'group'):
        out['zotero_library_type'] = 'user'
    out['zotero_library_id'] = ''.join(c for c in out['zotero_library_id'] if c.isdigit())[:20]
    if out['default_backend'] in ('auto', 'pi'):           # 0.24: no Auto and no Pi any more
        out['default_backend'] = ''
    if out['brainstorm_backend'] in ('auto', 'pi'):
        out['brainstorm_backend'] = ''
    if out['default_effort'] not in EFFORTS:
        out['default_effort'] = ''
    out['default_model'] = ''.join(c for c in out['default_model'] if c.isalnum() or c in '._-[]:/')[:80]
    out['default_agents'] = [str(a)[:60] for a in out['default_agents'] if str(a).strip()][:20]
    if out['app_mode'] not in ('chat', 'code'):
        out['app_mode'] = 'chat'
    if out['voice_language'] not in ('en', 'fr', 'de'):
        out['voice_language'] = 'en'
    if out['voice_backend'] not in ('vosk', 'cloud'):
        out['voice_backend'] = 'vosk'
    if out['calendar_default_view'] not in ('day', 'week', 'month', 'schedule'):
        out['calendar_default_view'] = 'week'
    out['calendar_week_start'] = 6 if out['calendar_week_start'] == 6 else 0
    out['calendar_day_start'] = max(0, min(12, out['calendar_day_start']))
    if out['open_mode'] not in ('panel', 'window'):
        out['open_mode'] = 'panel'
    if out['detached_close'] not in ('hide', 'redock'):
        out['detached_close'] = 'hide'
    out['monitor_interval_ms'] = max(250, min(10000, out['monitor_interval_ms']))
    out['font_scale'] = max(70, min(200, out['font_scale']))
    out['code_tab_size'] = max(1, min(8, out['code_tab_size']))
    out['code_font_size'] = max(9, min(28, out['code_font_size']))
    limits = dict(DEFAULTS['limits'])
    for key, value in (found.get('limits') or {}).items() if isinstance(found.get('limits'), dict) else []:
        if key in limits and isinstance(value, int):
            limits[key] = max(1, min(8, value))
    out['limits'] = limits
    if out['mode'] not in ('', 'direct', 'local', 'remote'):
        out['mode'] = ''
    if out['interface'] not in ('native', 'web'):
        out['interface'] = 'web'
    out['server_port'] = max(1024, min(65535, out['server_port']))
    out['serve_hosts'] = [str(h).strip().lower() for h in out['serve_hosts'] if str(h).strip()][:20]
    out['mcp_servers'] = [m for m in out['mcp_servers'] if isinstance(m, dict) and m.get('name')][:50]
    out['extra_folders'] = [str(f) for f in out['extra_folders'] if str(f).strip()][:50]
    out['file_search_roots'] = [str(f) for f in out['file_search_roots'] if str(f).strip()][:20]
    out['always_rules'] = [r for r in out['always_rules'] if isinstance(r, dict) and r.get('tool')][:200]
    out['privacy_terms'] = [str(t).strip()[:80] for t in out['privacy_terms'] if str(t).strip()][:300]
    out['privacy_search_url'] = str(out['privacy_search_url']).strip()[:300]
    if out['privacy_search_url'] and not out['privacy_search_url'].startswith(('http://', 'https://')):
        out['privacy_search_url'] = ''
    import re as _re
    out['agent_accounts'] = [{'id': str(a['id']), 'kind': a['kind'], 'name': str(a.get('name') or '')[:40]}
                             for a in out['agent_accounts'] if isinstance(a, dict) and a.get('kind') in ('claude-code', 'codex')
                             and _re.fullmatch(r'[a-z0-9]{4,16}', str(a.get('id') or ''))][:8]
    return out


def save(root: Path, conf: dict) -> dict:
    clean = load(root)
    for key in DEFAULTS:
        if key in conf and isinstance(conf[key], type(DEFAULTS[key])):
            clean[key] = conf[key]
    _atomic(Path(root) / 'settings.json', clean)
    return load(root)


def interface_choice(conf: dict) -> tuple[bool, str]:
    """Which window a host shows (0.9.2, Qt-free; the app's own start follows the same rule): with "My server"
    chosen and an address given, the web interface of that server — ``(True, address)``; otherwise the web
    interface of the engine on this computer — ``(True, '')`` — unless the native interface was chosen —
    ``(False, '')``. A host such as SPM Studio uses it so its panel opens what the Agent Hub app opens."""
    remote = str((conf or {}).get('remote_url') or '').strip()
    if (conf or {}).get('mode') == 'remote' and remote:
        return True, remote
    if (conf or {}).get('interface', 'web') == 'web':
        return True, ''
    return False, ''

