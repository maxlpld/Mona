"""0.6 settings: a host's pages are named by what they contain (never after the host) and appear only inside it; an
``&`` in any label or group title is shown, not eaten as a keyboard mnemonic; the confusing "Connections · From …"
box is gone; the Agents page has one card per agent and every older Agents option is still reachable; the Updates
page inside a host shows both versions and can go back."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

pytest.importorskip('PySide6')

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


class _Host:
    """A host app with a literature page (with an ``&`` in a title), its own Pi setup and the 1.3 versions."""

    def make(self, versions=None):
        from PySide6.QtWidgets import QCheckBox, QGroupBox, QLabel, QVBoxLayout, QWidget
        from agent_hub import host as ah_host

        def literature(parent):
            w = QWidget(parent)
            v = QVBoxLayout(w)
            v.addWidget(QLabel('literature page'))
            box = QGroupBox('Consensus && Zotero')                    # the host escapes its own widgets
            QVBoxLayout(box).addWidget(QCheckBox('Use A && B'))
            v.addWidget(box)
            return w

        class Host(ah_host.Host):
            name = 'hostapp'
            label = 'Host App'
            contract = (1, 3)

            def settings_pages(self):
                return [('Pi setup & router', lambda parent: QLabel('pi setup page'), None, 'agents'),
                        ('Literature & references', literature, None, 'page', 'book', 'Papers and your library.')]

            def update_action(self):
                return {'label': 'Check for Host App updates', 'open': lambda parent=None: None}

            def agent_hub_versions(self):
                return versions
        return Host()


def _mnemonic_free(text: str) -> bool:
    return '&' not in text.replace('&&', '')


def test_host_pages_are_named_by_content_and_ampersands_are_shown(app, tmp_path):
    from PySide6.QtWidgets import QAbstractButton, QGroupBox, QLabel, QTabBar
    from agent_hub import host as ah_host
    from agent_hub.core import HubCore
    from agent_hub.ui.settings_dialog import SettingsDialog
    ah_host.set_host(_Host().make())
    core = HubCore(tmp_path / 'hub')
    try:
        d = SettingsDialog(core)
        assert 'Host App' not in d.pages                              # never a page named after the host
        assert 'Literature & references' in d.pages
        i = d.pages.index('Literature & references')
        assert i == d.pages.index('Updates') - 1 and d.page_keys[i].startswith('host-')
        assert not d.nav.item(i).icon().isNull()
        page = d.stack.widget(i).widget()
        assert 'literature page' in [w.text() for w in page.findChildren(QLabel)]
        assert not page.findChildren(QGroupBox, 'hubSection')         # the host page is not wrapped in another box
        agents = d.stack.widget(d.page_keys.index('agents')).widget()
        assert 'pi setup page' in [w.text() for w in agents.findChildren(QLabel)]   # a host page placed under Agents
        # every button, check box, tab and group title shows its "&" (no eaten mnemonic, no underscore)
        for w in d.findChildren(QGroupBox):
            assert _mnemonic_free(w.title()), w.title()
        for w in d.findChildren(QAbstractButton):
            assert _mnemonic_free(w.text()), w.text()
        for bar in d.findChildren(QTabBar):
            for t in range(bar.count()):
                assert _mnemonic_free(bar.tabText(t)), bar.tabText(t)
        # the old "Connections · From <host> · One source of truth…" box is gone
        texts = ' '.join(w.text() for w in d.findChildren(QLabel))
        assert 'One source of truth' not in texts and 'From Host App' not in texts
        d.close()
    finally:
        core.shutdown()
        ah_host.set_host(ah_host.Host())


def test_standalone_shows_no_host_pages(app, tmp_path):
    from agent_hub import host as ah_host
    from agent_hub.core import HubCore
    from agent_hub.ui.settings_dialog import SettingsDialog
    ah_host.set_host(ah_host.Host())
    core = HubCore(tmp_path / 'hub')
    try:
        d = SettingsDialog(core)
        assert not any(k.startswith('host') for k in d.page_keys) and d.nav.count() == 21     # 0.9: + Purrview; 0.10: + Personalisation, Devices; 0.12: + Research sources, Commands; 0.13: + Code; 0.27: + GitHub; 0.33: + Privacy & offline AI
        d.close()
    finally:
        core.shutdown()


def test_group_titles_of_the_dialog_escape_ampersands():
    from agent_hub.ui.collapsible import mnemonic_safe
    assert mnemonic_safe('Literature (Consensus & Zotero)') == 'Literature (Consensus && Zotero)'
    assert mnemonic_safe('A && B') == 'A && B'                        # already escaped: unchanged


def test_agents_page_cards_and_every_older_option_is_reachable(app, tmp_path, monkeypatch):
    """0.24: the cards of Claude Code and Codex are on the AI accounts page (Pi was removed); the Agents page is
    about the specialist agents; worktrees and GitHub are on the Code page."""
    from PySide6.QtWidgets import QLabel, QPushButton
    from agent_hub import host as ah_host, setup_info
    from agent_hub.core import HubCore
    from agent_hub.ui.settings_dialog import SettingsDialog
    acc = {'claude': {'installed': True, 'signed_in': True, 'method': 'subscription'},
           'codex': {'installed': True, 'signed_in': False}}
    monkeypatch.setattr(setup_info, 'cached', lambda: acc)
    ah_host.set_host(_Host().make())
    core = HubCore(tmp_path / 'hub')
    try:
        d = SettingsDialog(core)
        page = d.stack.widget(d.page_keys.index('agents')).widget()
        texts = [w.text() for w in page.findChildren(QLabel)]
        assert 'Specialist agents you pick in the message box, and your own.' in texts
        cards = d.agent_cards
        assert list(cards) == ['claude', 'codex']
        assert [cards[k]['status'].text() for k in cards] == ['Installed and signed in', 'Installed, not signed in']
        assert [cards[k]['primary'].text() for k in cards] == ['Test', 'Sign in']
        for k in cards:
            assert not cards[k]['advanced'].isChecked() and cards[k]['advanced'].body.isHidden()
        accounts = d.stack.widget(d.page_keys.index('accounts')).widget()
        texts = [w.text() for w in accounts.findChildren(QLabel)]
        assert "Anthropic's coding agent, uses your Claude subscription." in texts
        assert "OpenAI's agent, uses your ChatGPT subscription." in texts
        assert d.worktrees_box is not None and set(d.wt_fields) == {'worktrees_root', 'repos_root', 'ci_command'}
        assert d.gh_in.text() == 'Sign in with GitHub…' and d.gh_out.text() == 'Sign out'
        for key in ('claude', 'codex'):
            adv_buttons = [b.text() for b in cards[key]['advanced'].findChildren(QPushButton)]
            assert 'Sign out' in adv_buttons and 'Look again' in adv_buttons
        before = dict(core.conf)
        d._save()
        assert {k: core.conf[k] for k in ('worktrees', 'worktrees_root', 'repos_root', 'ci_command')} == \
            {k: before[k] for k in ('worktrees', 'worktrees_root', 'repos_root', 'ci_command')}
        d.close()
    finally:
        core.shutdown()
        ah_host.set_host(ah_host.Host())


def test_updates_page_inside_a_host_shows_both_versions_and_goes_back(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QLabel, QPushButton
    from agent_hub import host as ah_host, versions
    from agent_hub.core import HubCore
    from agent_hub.ui.updates_page import UpdatesPage
    monkeypatch.setenv('AGENT_HUB_DATA', str(tmp_path / 'data'))
    info = {'bundled': '0.6.0', 'host_version': '0.0.24', 'active': '0.6.1', 'source': 'user', 'needs': (1, 3),
            'note': 'Agent Hub 0.6.2 could not be loaded (ImportError); using the version that comes with the app.',
            'restart': None}
    ah_host.set_host(_Host().make(info))
    core = HubCore(tmp_path / 'hub')
    try:
        page = UpdatesPage(core, dict(core.conf))
        texts = ' '.join(w.text() for w in page.findChildren(QLabel))
        assert 'Agent Hub 0.6.1' in texts and 'installed from the Updates page' in texts
        assert 'Comes with Host App 0.0.24: Agent Hub 0.6.0' in texts and 'could not be loaded' in texts
        buttons = {b.text(): b for b in page.findChildren(QPushButton)}
        assert 'Check for Agent Hub updates' in buttons and 'Check for Host App updates' in buttons
        assert not buttons['Return to the bundled version'].isHidden()     # a user-installed copy is in use
        buttons['Return to the bundled version'].click()
        assert versions.read_state()['choice'] == 'bundled'
    finally:
        core.shutdown()
        ah_host.set_host(ah_host.Host())


def test_agent_hub_never_names_a_host_in_what_users_see():
    """Agent Hub's own interface never says "SPM Studio": host names come from the host (``Host.label``)."""
    hits = []
    for path in list((ROOT / 'src' / 'agent_hub').rglob('*.py')) + list((ROOT / 'src' / 'agent_hub' / 'web' / 'src')
                                                                         .rglob('*.js')):
        if 'dist' in path.parts:
            continue
        text = path.read_text(encoding='utf8')
        if path.suffix == '.py':
            text = re.sub(r'(?s)("""|\'\'\').*?\1', '', text)        # docstrings
            text = re.sub(r'(?m)#.*$', '', text)                     # comments
        else:
            text = re.sub(r'(?m)^\s*//.*$|\s//\s.*$', '', text)
        for line in text.splitlines():
            # QSettings / organisation names are storage keys, not text: renaming them would lose saved windows
            if 'SPM Studio' in line and 'setOrganizationName' not in line and 'QSettings(' not in line:
                hits.append(f'{path.relative_to(ROOT)}: {line.strip()[:100]}')
    assert not hits, hits
