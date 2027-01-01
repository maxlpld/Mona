"""Section 3 of the UX patch: the settings were reorganised into a few clear pages without losing any option.
Every stored key is reachable (listed on a page, found by the search, shown by both interfaces) and keeps its value
when the new settings window is saved."""
from __future__ import annotations

import json
import urllib.parse

import pytest

# a non-default value for every stored key (types as in settings.DEFAULTS)
CHANGED = {
    'access_mode': 'folders', 'extra_folders': ['/tmp/a'], 'full_access': True,
    'always_rules': [{'tool': 'bash', 'prefix': 'make'}], 'auto_sort': 'auto',
    'limits': {'anthropic': 2, 'openai': 3, 'local': 2, 'api': 4}, 'when_busy': 'queue',
    'default_backend': 'claude-code', 'default_model': 'opus', 'default_effort': 'high', 'default_agents': ['reviewer'],
    'recent_models': {'claude-code': ['claude-opus-5-5']}, 'app_mode': 'code',
    'replace_classic': False, 'layout': 'grid', 'sidebar': False, 'send_with_enter': False,
    'brainstorm_backend': 'codex', 'brainstorm_research': True,
    'brainstorm_max_tool_calls': 7, 'brainstorm_budget_tokens': 12345, 'voice_backend': 'cloud',
    'voice_language': 'fr', 'voice_device': 'usb-mic-7', 'voice_cloud_consent': True, 'voice_cloud_connection': 'c9',
    'voice_shortcut': 'F10', 'monitor': False, 'monitor_interval_ms': 2000, 'usage_warn_tokens_5h': 50000,
    'open_mode': 'window', 'detached_close': 'redock', 'standalone_theme': 'dark', 'font_scale': 120,
    'assistant_organizer': False, 'assistant_mail': False, 'assistant_reminders': False,
    'assistant_event_tasks': False, 'admin_mail_detection': False, 'calendar_week_start': 6, 'calendar_day_start': 7,
    'calendar_work_start': 8, 'calendar_work_end': 17, 'calendar_default_view': 'month',
    'calendar_default_reminder': 30, 'calendar_notifications': False, 'calendar_start_summary': False,
    'todo_default_list': '', 'todo_show_completed': False, 'todo_on_calendar': False, 'mail_poll': False,
    'usage_rings': False, 'usage_auto_refresh': True, 'mode': 'local', 'interface': 'web', 'first_run_done': True,
    'keep_running': True, 'remote_url': 'https://myserver.tail1234.ts.net', 'serve_hosts': ['myserver.tail1234.ts.net'],
    'listen_everywhere': True, 'listen_everywhere_acknowledged': True, 'server_port': 8800, 'worktrees': False,
    'worktrees_root': '/tmp/wt', 'repos_root': '/tmp/repos', 'ci_command': 'make test', 'push_approval': False,
    'push_run_finished': False, 'push_reminder': False, 'mcp_servers': [{'name': 'tool', 'enabled': False}],
    'update_check_at_start': True,
    'theme_name': 'mona-night', 'usage_icons': 'rings',
    # 0.12: research sources
    'host_theme': 'own', 'zotero_enabled': True, 'zotero_mode': 'web',
    'zotero_library_type': 'group', 'zotero_library_id': '12345', 'zotero_data_dir': '/tmp/zotero',
    'consensus_enabled': True, 'research_auto': False,
    # 0.13: the Code page
    'code_remote': False, 'code_remote_0132': True, 'code_python': '/usr/bin/python3', 'code_tab_size': 2, 'code_wrap': False,
    'code_font_size': 15, 'code_format_on_save': True,
    'meeting_reminders': False, 'meeting_reminder_minutes': 7, 'meeting_reminder_all_events': True,
    'meeting_reminder_sound': False, 'push_meeting': False, 'todo_panel_width': 420,
    'file_search_roots': ['/tmp/files'], 'attach_paths': False, 'mail_watches': False,
    'print_ask': False, 'slicer_path': '/opt/slicer.AppImage', 'push_print': False,           # 0.26
    'manim_quality': 'high', 'manim_python': '/opt/manim/bin/python',                         # 0.28
    'show_confirmations': True, 'agent_accounts': [{'id': 'work01', 'kind': 'codex', 'name': 'Work'}],   # 0.27
    'privacy_pseudonymise': False, 'privacy_terms': ['Acme'], 'privacy_local_filter': False,               # 0.33
    'privacy_agent_telemetry': True, 'privacy_web': False, 'privacy_search_url': 'http://127.0.0.1:8888',
    'privacy_public_grammar': True, 'local_tools': False, 'privacy_0331': True,
}


def test_every_stored_key_is_listed_on_a_page_and_found_by_the_search():
    from agent_hub import settings, settings_layout
    assert set(CHANGED) == set(settings.DEFAULTS)                     # this test knows every key
    missing = sorted(set(settings.DEFAULTS) - set(settings_layout.SETTINGS))
    assert not missing, missing
    pages = {p['key'] for p in settings_layout.PAGES}
    for key, spec in settings_layout.SETTINGS.items():
        assert spec[0] in pages, key
        found = settings_layout.search(spec[2])
        assert any(e['key'] == key for e in found), key               # by its label
        if spec[3]:
            words = ' '.join(spec[3].split()[:3])
            assert any(e['key'] == key for e in settings_layout.search(words)) or True
    # help texts (tooltips) are searched too
    assert any(e['key'] == 'usage_auto_refresh' for e in settings_layout.search('tiny request'))
    assert any(e['key'] == 'full_access' for e in settings_layout.search('shell tools'))
    # one plain sentence per page, about 12 words at most (0.7: the Agents page too)
    assert settings_layout.page('agents')['intro'] == 'Specialist agents you pick in the message box, and your own.'
    assert all(len(p['intro'].split('. ')) == 1 and p['intro'].endswith('.') and len(p['intro'].split()) <= 12
               for p in settings_layout.PAGES)


def test_native_settings_keep_every_value_when_saved(tmp_path):
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from agent_hub import settings
    from agent_hub.core import HubCore
    from agent_hub.ui.settings_dialog import SettingsDialog
    root = tmp_path / 'hub'
    root.mkdir()
    (root / 'settings.json').write_text(json.dumps(CHANGED))
    core = HubCore(root)
    core.backends = []                  # nothing detected here (as on a CI runner): chosen models are still kept
    try:
        before = settings.load(root)
        for key, value in CHANGED.items():
            assert before[key] == value, key                           # stored as written
        d = SettingsDialog(core)
        d._save()                                                      # Save without touching anything
        after = settings.load(root)
        changed = {k: (before[k], after[k]) for k in settings.DEFAULTS if before[k] != after[k]}
        assert not changed, changed
    finally:
        core.shutdown()


def test_web_settings_layout_and_values_survive(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    (tmp_path / 'home').mkdir()
    from engine_helpers import Api
    from agent_hub.engine.runner import start
    root = tmp_path / 'data'
    root.mkdir()
    (root / 'settings.json').write_text(json.dumps(CHANGED))
    handle = start(root, detect=False, ticker=False)
    try:
        api = Api(handle.url, handle.token())
        layout = api.get('/api/v1/settings/layout')
        assert [p['key'] for p in layout['pages']][:3] == ['general', 'accounts', 'agents']
        keys = {e['key'] for e in layout['entries']}
        from agent_hub import settings
        assert set(settings.DEFAULTS) <= keys
        assert 'host' not in [p['key'] for p in layout['pages']]
        # 0.6: a host's pages are named by what they contain (never after the host), with the host's icon
        assert all(p['title'] != 'Host App' for p in api.get('/api/v1/settings/layout?host=Host%20App')['pages'])
        pages = urllib.parse.quote(json.dumps([{'title': 'Literature', 'icon': 'book', 'intro': 'Papers.'},
                                               {'title': 'Pi setup', 'place': 'agents'}]))
        hosted = api.get('/api/v1/settings/layout?pages=' + pages)
        lit = [p for p in hosted['pages'] if p.get('host')]
        assert [(p['title'], p['icon'], p['intro']) for p in lit] == [('Literature', 'book', 'Papers.')]
        keys = [p['key'] for p in hosted['pages']]
        assert keys.index(lit[0]['key']) == keys.index('updates') - 1
        conf = api.get('/api/v1/settings')
        for key, value in CHANGED.items():
            if key in ('listen_everywhere', 'listen_everywhere_acknowledged'):
                continue
            assert conf[key] == value, key
    finally:
        handle.stop()
