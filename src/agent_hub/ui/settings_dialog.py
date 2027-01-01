"""Agent Hub settings (one window, SPM Studio's layout: pages on the left, each with one plain sentence at its top
and titled sections) and the project editor. Pages, order and search texts come from ``settings_layout``."""
from __future__ import annotations

import html
import json
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QFormLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QRadioButton,
                               QScrollArea, QSpinBox, QSplitter, QStackedWidget, QVBoxLayout, QWidget)

from .. import settings_store as ss
from ..host import current as current_host
from ..scheduler import GROUP_LABELS
from .settings_sections import SectionsMixin

FOLDERS = [('general', 'Its own folder (in the Agent Hub data)')]
# Older page names (still accepted by ``select``): where each went in 0.5.
OLD_PAGES = {'general': 'general', 'appearance': 'general', 'ai providers': 'accounts', 'pi agent': 'agents',
             'models & routing': 'routing', 'brainstorming': 'routing', 'voice': 'voice',
             'connections': 'agents', 'projects': 'general', 'permissions': 'permissions', 'usage': 'routing',
             'local hardware': 'general', 'desktop': 'general', 'remote': 'mode', 'updates': 'updates',
             'diagnostics': 'about', 'calendar': 'calendar', 'to-do': 'todo', 'e-mail': 'email', 'mail': 'email',
             'assistant & organizer': 'calendar', 'organizer': 'calendar', 'calendar, to-do': 'calendar'}
LEARN = 'https://github.com/maxlpld/Mona/blob/main/docs/'


def _hint(text):
    label = QLabel(text)
    label.setObjectName('hubHint')
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setOpenExternalLinks(True)
    return label


class _Job(QThread):
    done = Signal(object)
    line = Signal(str)
    progress = Signal(int)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn(self.line.emit, self.progress.emit))
        except Exception as exc:
            self.done.emit(exc)


def _safe(callback):
    def call(*args):
        try:
            callback(*args)
        except RuntimeError:          # the dialog was closed meanwhile
            pass
    return call


# ====================================================================== project
class ProjectDialog(QDialog):
    def __init__(self, core, project=None, parent=None):
        super().__init__(parent)
        self.core = core
        self.project = project
        self.setWindowTitle('Project settings' if project else 'New project')
        self.resize(580, 600)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit((project or {}).get('name', ''))
        self.folder = QComboBox()
        for key, label in FOLDERS + [(k, v) for k, v in getattr(current_host(), 'FOLDERS', [])]:
            self.folder.addItem(label, key)
        self.folder.addItem('Another folder…', '__custom__')
        current = (project or {}).get('folder', 'general') or 'general'
        i = self.folder.findData(current)
        if i < 0:
            self.folder.insertItem(self.folder.count() - 1, current, current)
            i = self.folder.findData(current)
        self.folder.setCurrentIndex(i)
        self.folder.activated.connect(self._folder)
        form.addRow('Name', self.name)
        form.addRow('Works in', self.folder)
        lay.addLayout(form)
        lay.addWidget(QLabel('Instructions for the assistant in this project'))
        self.instructions = QPlainTextEdit((project or {}).get('instructions', ''))
        self.instructions.setPlaceholderText('e.g. “Answer in French. Our lab uses Nanonis .sxm files.”')
        lay.addWidget(self.instructions, 1)
        lay.addWidget(QLabel('Project memory — notes the assistant keeps in every chat of this project'))
        self.notes = QPlainTextEdit((project or {}).get('notes', ''))
        self.notes.setPlaceholderText('Facts, decisions and preferences to remember. You control this text.')
        lay.addWidget(self.notes, 1)
        lay.addWidget(QLabel('Words that suggest this project for a new chat (comma separated)'))
        self.keywords = QLineEdit(', '.join((project or {}).get('keywords', [])))
        lay.addWidget(self.keywords)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _folder(self, _i):
        if self.folder.currentData() == '__custom__':
            chosen = QFileDialog.getExistingDirectory(self, 'Folder of this project', str(Path.home()))
            if chosen:
                self.folder.insertItem(self.folder.count() - 1, chosen, chosen)
                self.folder.setCurrentIndex(self.folder.findData(chosen))
            else:
                self.folder.setCurrentIndex(0)

    def _save(self):
        fields = {'name': self.name.text(), 'instructions': self.instructions.toPlainText(),
                  'notes': self.notes.toPlainText(), 'folder': self.folder.currentData() or 'general',
                  'keywords': [k.strip() for k in self.keywords.text().split(',')]}
        try:
            if self.project:
                self.core.store.update_project(self.project['id'], **fields)
            else:
                p = self.core.store.add_project(fields['name'], fields['instructions'], fields['folder'])
                self.core.store.update_project(p['id'], notes=fields['notes'], keywords=fields['keywords'])
        except (ValueError, KeyError) as exc:
            QMessageBox.warning(self, 'Project', str(exc))
            return
        self.accept()


# ====================================================================== settings
class SettingsDialog(SectionsMixin, QDialog):
    def __init__(self, core, parent=None):
        super().__init__(parent)
        from .. import settings_layout
        from .svg_icons import icon as line_icon
        self.core = core
        self.host = current_host()
        self.conf = dict(core.conf)
        self.jobs = []
        self.extra_pages = []                    # (title, widget, save(conf) | None)
        self.setWindowTitle('Agent Hub settings')
        self.setObjectName('hubSettings')
        from . import theme
        self.setStyleSheet(theme.stylesheet() + theme.settings_stylesheet())
        self.setPalette(theme.palette())
        self.resize(980, 700)
        root = QHBoxLayout(self)
        root.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(8)
        self.search = QLineEdit()
        self.search.setObjectName('hubSearch')
        self.search.setPlaceholderText('Search settings')
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        left.addWidget(self.search)
        self.nav = QListWidget()
        self.nav.setObjectName('hubSettingsNav')
        self.nav.setIconSize(QSize(18, 18))
        left.addWidget(self.nav, 1)
        root.addLayout(left)
        right = QVBoxLayout()
        self.stack = QStackedWidget()
        right.addWidget(self.stack, 1)
        self.results = QListWidget()             # search results: option, page › section
        self.results.setObjectName('hubSearchResults')
        self.results.hide()
        self.results.itemActivated.connect(self._open_result)
        self.results.itemClicked.connect(self._open_result)
        right.addWidget(self.results, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        right.addWidget(buttons)
        root.addLayout(right, 1)
        # host pages (host contract): each is a page named by what it contains, with the host's title, icon and
        # intro (e.g. "Literature"); a page placed under Agents goes to the Agents page. Only inside a host.
        try:
            host_pages = list(self.host.settings_pages() or []) if self.host.name != 'standalone' else []
        except Exception:
            host_pages = []
        self.host_agent_pages = []
        host_built = {}
        for spec in settings_layout.host_page_specs(host_pages):
            entry = next(e for e in host_pages if str(e[0]) == spec['title'])
            host_built[spec['key']] = [('', lambda t=spec['title'], f=entry[1], sv=entry[2]: self._sec_host(t, f, sv))]
        for entry in host_pages:
            if len(entry) > 3 and entry[3] == 'agents':
                self.host_agent_pages.append((str(entry[0]), self._sec_host(str(entry[0]), entry[1], entry[2])))
        sections = {
            'general': [('Interface', self._sec_interface), ('Start', self._sec_start),
                        ('Chats and projects', self._projects), ('Notifications', self._sec_notifications),
                        ('Local monitoring', self._monitor)],
            'accounts': [('Cloud subscriptions', self._sec_subscriptions), ('API keys and local servers',
                                                                           self._sec_api_keys),
                         ('Local models', self._sec_local_models), ('Claude Code and Codex', self._sec_agents)],
            # 0.24: the specialist agents (Searcher, Writer, Reviewer …) are made and chosen in the web pages
            'agents': [('', lambda: self._note_label('The specialist agents (Searcher, Reader, Writer, Reviewer …) '
                                                     'are added and changed in the web pages, under Agents.'))] + [(t, lambda w=w: w) for t, w in self.host_agent_pages],
            'routing': [('New chats and limits', self._routing), ('Brainstorming', self._brainstorm),
                        ('Usage rings', self._sec_usage)],
            'permissions': [('', self._permissions)],
            'mode': [('', self._sec_mode), ('Server guide', self._sec_guide),
                     ('Devices', self._sec_devices)],
            'skills': [('', self._sec_skills)],
            'calendar': [('', lambda: self._sec_organizer_page('calendar'))],
            'todo': [('', lambda: self._sec_organizer_page('todo'))],
            'email': [('', lambda: self._sec_organizer_page('email'))],
            'voice': [('', self._voice)],
            'newspaper': [('', self._sec_newspaper)],
            # 0.10: themes and adding a device live in the web interface (the default window); here a pointer
            'personalization': [('', lambda: self._note_label('Themes are chosen in the web pages, under '
                                                              'Personalisation.'))],
            'devices': [('', lambda: self._note_label('Your devices and pairing codes are under Mode & server.'))],
            # 0.12: Zotero, Consensus and the chat commands are set up in the web pages (the default window)
            'research': [('', lambda: self._note_label('Zotero and Consensus are connected in the web pages, under '
                                                       'Research sources.'))],
            'commands': [('', lambda: self._note_label('Type / in the message box to see the commands; the web '
                                                       'pages list them all under Commands.'))],
            # 0.13: the Code page (and its settings) is part of the web pages
            'code': [('', lambda: self._note_label('The Code page and its settings (indentation, wrapping, Python, '
                                                   'access from paired devices) are in the web pages, under Code.')),
                     ('GitHub', self._sec_github), ('', self._sec_worktrees_advanced)],
            'updates': [('', self._sec_updates)],
            'about': [('', self._sec_about), ('Diagnostics', self._diagnostics)],
            **host_built,
        }
        layout = settings_layout.layout(host_pages=host_pages)
        self.page_keys, self.page_text, self.pages = [], {}, []
        for spec in layout['pages']:
            built = self._build_page(spec, sections.get(spec['key'], []))
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QScrollArea.Shape.NoFrame)
            scroll.setWidget(built)
            self.stack.addWidget(scroll)
            item = QListWidgetItem(line_icon(spec['icon']), spec['title'])
            item.setToolTip(spec['intro'] or spec['title'])
            self.nav.addItem(item)
            self.page_keys.append(spec['key'])
            self.pages.append(spec['title'])
            words = [spec['title'], spec['intro']]
            for kind in (QLabel, QCheckBox, QRadioButton, QPushButton, QGroupBox):
                for w in built.findChildren(kind):
                    words.append((w.title() if isinstance(w, QGroupBox) else w.text()) + ' ' + w.toolTip())
            for combo in built.findChildren(QComboBox):
                words += [combo.itemText(i) for i in range(combo.count())] + [combo.toolTip()]
            for e in layout['entries']:
                if e['page'] == spec['key']:
                    words += [e['label'], e['help'], e['section']]
            self.page_text[spec['key']] = ' '.join(words).lower()
        self.entries = layout['entries']
        self._fit_nav()
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)

    @staticmethod
    def _note_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        return label

    def _fit_nav(self):
        """The page list is as wide as its longest entry (never cut), like SPM Studio's."""
        from PySide6.QtGui import QFont, QFontMetrics
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav.setTextElideMode(Qt.TextElideMode.ElideNone)
        bold = QFont(self.nav.font())
        bold.setBold(True)
        metrics = QFontMetrics(bold)
        longest = max((metrics.horizontalAdvance(self.nav.item(i).text()) for i in range(self.nav.count())),
                      default=80)
        width = max(190, longest + self.nav.iconSize().width() + 48)
        self.nav.setFixedWidth(width)
        self.search.setFixedWidth(width)
        for i in range(self.nav.count()):
            self.nav.item(i).setSizeHint(QSize(0, max(32, metrics.height() + 14)))

    def _build_page(self, spec, sections):
        """One page, SPM Studio's flat style: the page title, one sentence, then titled sections (a section title
        and its content; no box inside a box)."""
        from .collapsible import mnemonic_safe
        page = QWidget()
        page.setObjectName('hubSettingsPage')
        v = QVBoxLayout(page)
        v.setContentsMargins(4, 0, 12, 8)
        v.setSpacing(10)
        heading = QLabel(spec['title'])
        heading.setObjectName('hubHeading')
        heading.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(heading)
        if spec.get('intro'):
            v.addWidget(_hint(html.escape(spec['intro'])))
        for title, build in sections:
            try:
                widget = build()
            except Exception as exc:                 # a broken section never breaks the settings
                widget = _hint(f'This part could not be built: {html.escape(str(exc))}')
            if title:
                box = QGroupBox(mnemonic_safe(title))
                box.setObjectName('hubSection')
                box.setFlat(True)
                lay = QVBoxLayout(box)
                lay.setContentsMargins(0, 6, 0, 4)
                lay.addWidget(widget)
                v.addWidget(box)
            else:
                v.addWidget(widget)
        v.addStretch(1)
        return page

    def select(self, name: str):
        """Show a page by its key, its title or an older page name (e.g. 'Pi Agent' → Agents)."""
        low = name.lower().strip()
        key = low if low in self.page_keys else next((k for i, k in enumerate(self.page_keys)
                                                       if self.pages[i].lower().startswith(low)), '')
        if not key:
            key = next((v for k, v in OLD_PAGES.items() if low.startswith(k)), '')
        if key in self.page_keys:
            self.nav.setCurrentRow(self.page_keys.index(key))
            return True
        return False

    def _filter(self, text):
        """Search every option (labels, help texts and tooltips): pages without a match are hidden, and the
        matching options are listed (activate one to open its page)."""
        from .. import settings_layout
        text = text.lower().strip()
        first = None
        for i, key in enumerate(self.page_keys):
            match = not text or all(w in self.page_text.get(key, '') for w in text.split())
            self.nav.item(i).setHidden(not match)
            if match and first is None:
                first = i
        self.results.clear()
        if text:
            titles = dict(zip(self.page_keys, self.pages))
            for e in settings_layout.search(text, self.host.label):
                if e['page'] not in titles:
                    continue
                item = QListWidgetItem(f"{e['label']}  ·  {titles[e['page']]} › {e['section']}")
                item.setToolTip(e['help'])
                item.setData(Qt.ItemDataRole.UserRole, e['page'])
                self.results.addItem(item)
        showing = bool(text) and self.results.count() > 0
        self.results.setHidden(not showing)
        self.stack.setHidden(showing)
        if first is not None and not showing:
            self.nav.setCurrentRow(first)

    def _open_result(self, item):
        key = item.data(Qt.ItemDataRole.UserRole)
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self._filter('')
        self.select(key)

    def _job(self, fn, done, status_label=None, bar=None):
        job = _Job(fn, self.core)              # parented to the engine: survives this dialog
        if status_label is not None:
            job.line.connect(_safe(status_label.setText))
        if bar is not None:
            job.progress.connect(_safe(bar.setValue))
        job.done.connect(_safe(done))
        job.finished.connect(job.deleteLater)
        self.jobs.append(job)
        job.start()

    def _extra(self, title, factory, saver=None):
        """A page made by a factory (organizer pages, host pages); ``save(conf)`` runs on Save."""
        try:
            page = factory(self)
        except Exception as exc:                 # a broken page never breaks the settings
            page = QWidget()
            QVBoxLayout(page).addWidget(_hint(f'This page could not be built: {html.escape(str(exc))}'))
        self.extra_pages.append((title, page, saver or getattr(page, 'save', None)))
        return page

    @staticmethod
    def _radios(parent_layout, options, current, group_parent):
        group = QButtonGroup(group_parent)
        for i, (key, text) in enumerate(options):
            b = QRadioButton(text)
            b.setProperty('key', key)
            b.setChecked(current == key)
            group.addButton(b, i)
            parent_layout.addWidget(b)
        return group

    # ---------------------------------------------------------------- general
    def _general(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.addWidget(_hint('Agent Hub is one assistant shown in several places: the panel inside '
                          f'{html.escape(self.host.label)}, a detached window and the standalone app. They share '
                          'chats, projects and settings on this computer.'))
        if self.host.name != 'standalone':
            box = QGroupBox(f'Inside {self.host.label}')
            b = QVBoxLayout(box)
            self.open_group = self._radios(b, [('panel', 'Open as a panel in the main window (default)'),
                                               ('window', 'Open in its own window')],
                                           self.conf['open_mode'], self)
            self.close_group = self._radios(b, [('hide', 'Closing the detached window hides it (chats keep running)'),
                                                ('redock', 'Closing the detached window docks it back')],
                                            self.conf['detached_close'], self)
            v.addWidget(box)
        self.enter = QCheckBox('Enter sends the message (Shift+Enter: new line). Off: Ctrl+Enter sends.')
        self.enter.setChecked(self.conf['send_with_enter'])
        v.addWidget(self.enter)
        v.addStretch(1)
        return page

    # ---------------------------------------------------------------- appearance
    def _appearance(self):
        from .settings_sections import action_row
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        self.theme = QComboBox()
        self.theme.addItem('Mona (automatic)', 'auto')      # 0.14: Mona by day, Mona Night by night
        self.theme.addItem('Mona', 'mona')
        self.theme.addItem('Mona Night', 'mona-night')
        self.theme.addItem('Classic light', 'light')
        self.theme.addItem('Classic dark', 'dark')
        cur = self.conf['standalone_theme']
        if cur not in ('auto', 'mona', 'mona-night', 'light', 'dark'):
            self.theme.addItem(Path(cur).name, cur)
        self.theme.setCurrentIndex(max(0, self.theme.findData(cur)))
        action_row(v, 'Theme', 'Follows the host app\'s theme here; this one is for the Agent Hub window.'
                   if self.host.name != 'standalone' else 'Light, dark or a theme file.', self.theme)
        files = QWidget()
        fl = QHBoxLayout(files)
        fl.setContentsMargins(0, 0, 0, 0)
        imp = QPushButton('Import…')
        imp.setToolTip('Import a Theme Studio file (JSON). Missing colours get defaults.')
        imp.clicked.connect(self._import_theme)
        exp = QPushButton('Export…')
        exp.setToolTip('Save the current theme as a file.')
        exp.clicked.connect(self._export_theme)
        fl.addWidget(imp)
        fl.addWidget(exp)
        action_row(v, 'Theme files', 'Import or export a Theme Studio file.', files)
        self.scale = QSpinBox()
        self.scale.setRange(70, 200)
        self.scale.setSuffix(' %')
        self.scale.setValue(self.conf['font_scale'])
        action_row(v, 'Text size', 'Size of all text in Agent Hub, in percent.', self.scale)
        return page

    def _import_theme(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Theme file', str(Path.home()), 'Theme (*.json)')
        if not path:
            return
        from . import theme
        try:
            theme.load_theme_file(Path(path))
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Theme', f'Not a readable theme: {exc}')
            return
        target = Path(self.core.root) / 'themes' / Path(path).name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(Path(path).read_text(encoding='utf8'), encoding='utf8')
        self.theme.addItem(target.name, str(target))
        self.theme.setCurrentIndex(self.theme.count() - 1)

    def _export_theme(self):
        from . import theme
        path, _ = QFileDialog.getSaveFileName(self, 'Export theme', str(Path.home() / 'agent-hub-theme.json'),
                                              'Theme (*.json)')
        if path:
            Path(path).write_text(json.dumps({'name': 'Agent Hub theme', 'tokens': theme.tokens()}, indent=1),
                                  encoding='utf8')

    # ---------------------------------------------------------------- providers
    def _providers(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.addWidget(_hint('Anthropic, OpenAI, Gemini, Mistral, OpenRouter, DeepSeek and more. Keys stay in the '
                          f'system keyring. <a href="{LEARN}PROVIDERS.md">Learn more</a>'))
        self.agents_label = QLabel('')           # the agents themselves are on the Agents page
        box2 = QWidget()
        b2 = QVBoxLayout(box2)
        b2.setContentsMargins(0, 0, 0, 0)
        self.conn_list = QListWidget()
        b2.addWidget(self.conn_list)
        row = QHBoxLayout()
        for text, slot in (('Add account…', self._add_connection), ('Test', self._test_connection),
                           ('Choose model…', self._set_model), ('Remove', self._remove_connection)):
            btn = QPushButton(text)
            btn.clicked.connect(slot)
            row.addWidget(btn)
        row.addStretch(1)
        b2.addLayout(row)
        self.conn_status = _hint('')
        b2.addWidget(self.conn_status)
        v.addWidget(box2)
        v.addWidget(_hint('These accounts chat only; agents with file tools are on the Agents page.'))
        v.addStretch(1)
        self._fill_connections()
        return page

    def _fill_connections(self):
        agents = [b for b in self.core.backends if b['tools']]
        self.agents_label.setText('<br>'.join(f"<b>{html.escape(b['label'])}</b> — {html.escape(b.get('note', ''))}"
                                              for b in agents) or 'None found (Claude Code, Codex).')
        self.conn_list.clear()
        for c in ss.load_ai()['connections']:
            meta = ss.PROVIDERS.get(c['provider'], {})
            key = ' · key stored' if meta.get('kind') == 'api' and ss.api_key(c) else (
                ' · NO KEY' if meta.get('kind') == 'api' else '')
            item = QListWidgetItem(f"{c['label']} — {c.get('model') or 'no model chosen'} · {c.get('base')}{key}")
            item.setData(Qt.ItemDataRole.UserRole, c['id'])
            self.conn_list.addItem(item)

    def _selected_conn(self):
        item = self.conn_list.currentItem()
        if item is None:
            return None
        return next((c for c in ss.load_ai()['connections'] if c['id'] == item.data(Qt.ItemDataRole.UserRole)), None)

    def _add_connection(self):
        names = [f"{meta['label']}" for meta in ss.PROVIDERS.values()]
        keys = list(ss.PROVIDERS)
        choice, ok = QInputDialog.getItem(self, 'Add an account', 'Service', names, 0, False)
        if not ok:
            return
        provider = keys[names.index(choice)]
        meta = ss.PROVIDERS[provider]
        base = meta['base']
        if meta['kind'] in ('custom', 'local'):
            base, ok = QInputDialog.getText(self, 'Address', 'Address (http://127.0.0.1:… or https://…)',
                                            text=base)
            if not ok:
                return
        key = ''
        if meta['kind'] in ('api', 'custom'):
            key, ok = QInputDialog.getText(self, 'API key', f'{meta["label"]}: API key (stored in the system '
                                           'keyring; leave empty for none)', QLineEdit.EchoMode.Password)
            if not ok:
                return
        label, ok = QInputDialog.getText(self, 'Name', 'Name of this account (e.g. “Work”)', text=meta['label'])
        if not ok:
            return
        try:
            conn = ss.add_connection(provider, label=label, base=base, api_key=key)
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, 'Account', str(exc))
            return
        self._fill_connections()
        self.conn_status.setText(f"Added {html.escape(conn['label'])}. Press Test, then Choose model.")

    def _test_connection(self):
        conn = self._selected_conn()
        if conn is None:
            return
        self.conn_status.setText('Testing…')

        def work(log, progress):
            return ss.list_models(conn)

        def done(result):
            if isinstance(result, Exception):
                self.conn_status.setText('Test failed: ' + html.escape(str(result)[:300]))
                return
            ss.update_connection(conn['id'], models=result[:400])
            self.conn_status.setText(f'Works: {len(result)} models.' + (' Pick one with Choose model.' if
                                                                         not conn.get('model') else ''))
        self._job(work, done)

    def _set_model(self):
        conn = self._selected_conn()
        if conn is None:
            return
        models = conn.get('models') or []
        if models:
            model, ok = QInputDialog.getItem(self, 'Choose model', conn['label'], models,
                                             max(0, models.index(conn['model'])) if conn.get('model') in models else 0,
                                             True)
        else:
            model, ok = QInputDialog.getText(self, 'Choose model', 'Model id', text=conn.get('model', ''))
        if ok and model.strip():
            ss.update_connection(conn['id'], model=model.strip())
            self._fill_connections()
            self.core.refresh_backends()

    def _remove_connection(self):
        conn = self._selected_conn()
        if conn and QMessageBox.question(self, 'Remove', f"Remove {conn['label']} and its stored key?") == \
                QMessageBox.StandardButton.Yes:
            ss.remove_connection(conn['id'])
            self._fill_connections()
            self.core.refresh_backends()

    # ---------------------------------------------------------------- routing
    def _routing(self):
        page = QWidget()
        v = QVBoxLayout(page)
        form = QFormLayout()
        self.default_backend = QComboBox()
        form.addRow('New chats use', self.default_backend)
        v.addLayout(form)
        box = QGroupBox('Requests at once, per account')
        bf = QFormLayout(box)
        self.limits = {}
        for group in ('anthropic', 'openai', 'local', 'api'):
            spin = QSpinBox()
            spin.setRange(1, 8)
            spin.setValue(int(self.conf['limits'].get(group, 1)))
            self.limits[group] = spin
            bf.addRow(GROUP_LABELS[group].capitalize(), spin)
        bf.addRow(_hint('One long run at a time is safest for a Pro or Plus subscription.'))
        v.addWidget(box)
        box2 = QGroupBox('Busy model')
        b2 = QVBoxLayout(box2)
        self.busy_group = self._radios(b2, [('ask', 'Ask me which model to use'),
                                            ('auto', 'Switch to a free model'),
                                            ('queue', 'Wait until it is free')], self.conf['when_busy'], self)
        v.addWidget(box2)
        v.addStretch(1)
        self._fill_defaults()
        return page

    def _fill_defaults(self):
        current = self.conf['default_backend']
        self.default_backend.clear()
        self.default_backend.addItem('The first signed-in agent', '')
        for b in self.core.backends:
            self.default_backend.addItem(b['label'], b['key'])
        if current and self.default_backend.findData(current) < 0:   # kept even when that model is not found now
            self.default_backend.addItem(f'{current} (not available now)', current)
        self.default_backend.setCurrentIndex(max(0, self.default_backend.findData(current)))

    def _suggest_local(self):
        def work(log, progress):
            from ..agents import ollama
            from ..agents import platform_util as pu
            hw = pu.hardware()
            names = [m.get('name', '') for m in ollama.installed()]
            return hw, ollama.suggest(hw, names), bool(ollama.running()), bool(ollama.executable()), names
        self.local_status.setText('Checking RAM, GPU and Ollama…')
        self._job(work, self._suggested)

    def _suggested(self, result):
        if isinstance(result, Exception):
            self.local_status.setText('Could not check this computer: ' + html.escape(str(result)))
            return
        hw, best, running, installed, names = result
        gb = 1024 ** 3
        text = (f"{hw.get('gpu', 'no GPU')}" + (f" ({hw['gpu_memory_bytes'] / gb:.0f} GB)" if hw.get('gpu_memory_bytes')
                                                else '') + f", RAM {(hw.get('ram_bytes') or 0) / gb:.0f} GB.")
        if names:
            text += '<br>Installed: ' + html.escape(', '.join(names[:8])) + '.'
        if not best:
            self.local_status.setText(text + '<br>No conversational local model fits well; cloud models are used.')
            return
        if not installed:
            self.local_status.setText(text + f"<br>Suggested: <b>{best['tag']}</b>. Install Ollama first "
                                             '(ollama.com, or the host app\'s setup wizard), then try again.')
            return
        if best['installed']:
            self.local_status.setText(text + f"<br><b>{best['tag']}</b> is installed and used for small requests.")
            return
        if QMessageBox.question(self, 'Download a local model?',
                                f"{best['tag']} ({best['params']}, about {best['gb']} GB, runs on {best['runs_on']}) "
                                f"fits this computer — {best['note']}. Download it with Ollama now?") != \
                QMessageBox.StandardButton.Yes:
            self.local_status.setText(text + f"<br>Suggested: <b>{best['tag']}</b>.")
            return
        tag = best['tag']

        def pull(log, progress):
            from ..agents import ollama
            if not ollama.running() and not ollama.start():
                raise RuntimeError('Ollama is installed but does not start')
            ollama.pull(tag, log, progress)
            return tag

        def pulled(r):
            self.local_bar.hide()
            if isinstance(r, Exception):
                self.local_status.setText('Download failed: ' + html.escape(str(r)))
            else:
                self.local_status.setText(f'<b>{r}</b> downloaded; it now appears in the model list.')
                self.core.refresh_backends()
                self._fill_defaults()
        self.local_bar.setRange(0, 100)
        self.local_bar.show()
        self._job(pull, pulled, self.local_status, self.local_bar)

    # ---------------------------------------------------------------- brainstorming
    def _brainstorm(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.addWidget(_hint('Refine an idea with a low-cost model first; nothing changes until you approve. '
                          f'<a href="{LEARN}FEATURES.md">Learn more</a>'))
        form = QFormLayout()
        self.bs_backend = QComboBox()
        self.bs_backend.addItem("The chat's own model", '')
        for b in self.core.backends:
            self.bs_backend.addItem(b['label'], b['key'])
        if self.conf['brainstorm_backend'] and self.bs_backend.findData(self.conf['brainstorm_backend']) < 0:
            self.bs_backend.addItem(f"{self.conf['brainstorm_backend']} (not available now)", self.conf['brainstorm_backend'])
        self.bs_backend.setCurrentIndex(max(0, self.bs_backend.findData(self.conf['brainstorm_backend'])))
        form.addRow('Brainstorming model', self.bs_backend)
        self.bs_research = QCheckBox('Web research (read-only)')
        self.bs_research.setChecked(self.conf['brainstorm_research'])
        form.addRow('', self.bs_research)
        self.bs_calls = QSpinBox()
        self.bs_calls.setRange(1, 200)
        self.bs_calls.setValue(self.conf['brainstorm_max_tool_calls'])
        form.addRow('Tool calls per question', self.bs_calls)
        self.bs_budget = QSpinBox()
        self.bs_budget.setRange(0, 5_000_000)
        self.bs_budget.setSingleStep(10000)
        self.bs_budget.setSuffix(' tokens')
        self.bs_budget.setSpecialValueText('No limit')
        self.bs_budget.setValue(self.conf['brainstorm_budget_tokens'])
        form.addRow('Token budget', self.bs_budget)
        v.addLayout(form)
        v.addStretch(1)
        return page

    # ---------------------------------------------------------------- voice
    def _sec_newspaper(self):
        """Settings › Purrview (saved with the dialog, into the data folder's newspaper settings)."""
        from .newspaper_settings import NewspaperSettings
        page = NewspaperSettings(self.core.root, list(getattr(self.core, 'backends', []) or []))
        self.extra_pages.append(('Purrview', page, page.save))
        return page

    def _voice(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.addWidget(_hint('Click the microphone or hold the push-to-talk key; your voice stays on this computer.'))
        form = QFormLayout()
        self.voice_lang = QComboBox()
        for code, name in (('en', 'English'), ('fr', 'Français'), ('de', 'Deutsch')):
            self.voice_lang.addItem(name, code)
        self.voice_lang.setCurrentIndex(max(0, self.voice_lang.findData(self.conf['voice_language'])))
        form.addRow('Language', self.voice_lang)
        self.voice_dev = QComboBox()
        self.voice_dev.addItem('System default', '')
        from ..voice import speech
        for dev_id, desc in speech.input_devices():
            self.voice_dev.addItem(desc, dev_id)
        if self.conf['voice_device'] and self.voice_dev.findData(self.conf['voice_device']) < 0:
            self.voice_dev.addItem(f"{self.conf['voice_device']} (not connected now)", self.conf['voice_device'])
        self.voice_dev.setCurrentIndex(max(0, self.voice_dev.findData(self.conf['voice_device'])))
        form.addRow('Microphone', self.voice_dev)
        self.voice_key = QLineEdit(self.conf['voice_shortcut'])
        form.addRow('Push-to-talk key', self.voice_key)
        v.addLayout(form)
        status = []
        status.append('Vosk: ' + ('installed' if speech.vosk_installed() else 'missing (pip install vosk)'))
        have = [code for code in ('en', 'fr', 'de') if speech.model_available(code)]
        status.append('Language models: ' + (', '.join(have) if have else 'downloaded on first use'))
        v.addWidget(_hint(' · '.join(status)))
        v.addStretch(1)
        return page

    # ---------------------------------------------------------------- connections
    def _connections(self, github_only=False):
        page = QWidget()
        v = QVBoxLayout(page)
        gh = QWidget()
        g = QVBoxLayout(gh)
        g.setContentsMargins(0, 0, 0, 0)
        g.addWidget(_hint('Sign in with your own GitHub account. Pushes and releases ask first unless Full access '
                          'is on.'))
        self.gh_state = QLabel('…')
        self.gh_state.setWordWrap(True)
        g.addWidget(self.gh_state)
        row = QHBoxLayout()
        self.gh_in = QPushButton('Sign in with GitHub…')
        self.gh_in.clicked.connect(lambda: self._gh_terminal(False))
        self.gh_out = QPushButton('Sign out')
        self.gh_out.clicked.connect(lambda: self._gh_terminal(True))
        check = QPushButton('Check again')
        check.clicked.connect(self._gh_check)
        for w in (self.gh_in, self.gh_out, check):
            row.addWidget(w)
        row.addStretch(1)
        g.addLayout(row)
        v.addWidget(gh)
        v.addWidget(_hint('Tools that send or publish always ask, also Claude Code\'s own MCP tools.'))
        v.addStretch(1)
        self._gh_check()
        return page

    def _gh_check(self):
        self.gh_state.setText('Checking…')
        self._job(lambda log, progress: self.core.refresh_github(), self._gh_show)

    def _gh_show(self, status):
        from .. import github
        if isinstance(status, Exception):
            self.gh_state.setText(html.escape(str(status)))
            return
        if not status.get('installed'):
            self.gh_state.setText('The GitHub CLI (gh) is not installed. Install it with: <code>' +
                                  html.escape(github.install_hint()) + '</code>, then press Check again.')
        elif status.get('login'):
            self.gh_state.setText(f"Signed in as <b>{html.escape(status['login'])}</b>.")
        else:
            self.gh_state.setText('Not signed in.' + (f" ({html.escape(status['error'])})" if status.get('error') else ''))
        self.gh_in.setEnabled(bool(status.get('installed')))
        self.gh_out.setEnabled(bool(status.get('login')))

    def _gh_terminal(self, sign_out):
        from .. import github
        from ..agents import platform_util as pu
        script = github.sign_in_script(Path(self.core.root) / 'launchers', sign_out=sign_out)
        manual = pu.open_terminal(script)
        if manual:
            QMessageBox.information(self, 'GitHub', 'Run this in a terminal:\n\n' + manual)

    # ---------------------------------------------------------------- projects
    def _projects(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.addWidget(QLabel('Sort new chats'))
        v.addWidget(_hint('When a new chat clearly fits a project:'))
        self.sort_group = self._radios(v, [('ask', 'Suggest the project (Enter accepts)'),
                                           ('auto', 'Move it there'), ('off', 'Never')],
                                       self.conf['auto_sort'], self)
        restore = QPushButton('Restore built-in projects')
        restore.clicked.connect(self._restore)
        v.addWidget(restore, 0, Qt.AlignmentFlag.AlignLeft)
        exp = QPushButton('Export chats…')
        exp.setToolTip('All chats and projects as JSON, without keys.')
        exp.clicked.connect(self._export_all)
        v.addWidget(exp, 0, Qt.AlignmentFlag.AlignLeft)
        if hasattr(self.host, 'classic_histories'):
            imp = QPushButton('Import old assistant chats')
            imp.setToolTip(f'The conversations of the earlier {self.host.label} assistant panel.')
            imp.clicked.connect(self._import_classic)
            v.addWidget(imp, 0, Qt.AlignmentFlag.AlignLeft)
        v.addStretch(1)
        return page

    def _restore(self):
        n = self.core.store.restore_default_projects()
        self.core.chatsChanged.emit()
        QMessageBox.information(self, 'Projects', f'{n} built-in project(s) added back.' if n else
                                'All built-in projects are already there.')

    def _export_all(self):
        path, _ = QFileDialog.getSaveFileName(self, 'Export', str(Path.home() / 'agent-hub-export.json'), 'JSON (*.json)')
        if not path:
            return
        data = {'projects': self.core.store.projects(), 'chats': self.core.store.chats(archived=None)}
        Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf8')

    def _import_classic(self):
        try:
            histories = self.host.classic_histories()
        except Exception as exc:
            QMessageBox.warning(self, 'Import', str(exc))
            return
        n = self.core.store.import_classic(histories)
        self.core.chatsChanged.emit()
        QMessageBox.information(self, 'Import', f'{n} conversation(s) imported into “Chats”.' if n else
                                'Nothing new to import (already imported, or no conversation).')

    # ---------------------------------------------------------------- permissions
    def _permissions(self):
        page = QWidget()
        v = QVBoxLayout(page)
        folders = ', '.join(str(p) for p in self.host.app_folders()) or 'none'
        v.addWidget(QLabel('Where agents edit freely'))
        v.addWidget(_hint('Always: the project folder and the app folders (' + html.escape(folders) + '). '
                          'Elsewhere they ask for approval.'))
        self.mode_group = self._radios(v, [('app', 'App folders only'),
                                           ('folders', 'App folders and the folders below'),
                                           ('everywhere', 'Anywhere in my home folder')],
                                       self.conf['access_mode'], self)
        self.folders = QListWidget()
        for f in self.conf['extra_folders']:
            self.folders.addItem(f)
        row = QHBoxLayout()
        add = QPushButton('Add folder…')
        add.clicked.connect(self._add_folder)
        rem = QPushButton('Remove')
        rem.clicked.connect(lambda: [self.folders.takeItem(self.folders.row(i)) for i in self.folders.selectedItems()])
        row.addWidget(add)
        row.addWidget(rem)
        row.addStretch(1)
        v.addWidget(self.folders)
        v.addLayout(row)
        self.full = QCheckBox('Full access')
        self.full.setToolTip('Agents run file and shell tools without approval. Sending anything still asks.')
        self.full.setChecked(self.conf['full_access'])
        v.addWidget(self.full)
        v.addWidget(_hint('Agents run file and shell tools without approval. Sending anything still asks. '
                          f'<a href="{LEARN}FEATURES.md">Learn more</a>'))
        box = QGroupBox('“Always allow” answers')
        bl = QVBoxLayout(box)
        self.rules = QListWidget()
        for r in self.conf['always_rules']:
            text = {'bash': f"Command: {r.get('prefix', '')} …", 'write': f"Files in: {r.get('path', '')}"}.get(
                r.get('tool'), f"Tool: {r.get('tool')}")
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, r)
            self.rules.addItem(item)
        bl.addWidget(self.rules)
        forget = QPushButton('Forget selected')
        forget.clicked.connect(lambda: [self.rules.takeItem(self.rules.row(i)) for i in self.rules.selectedItems()])
        bl.addWidget(forget, 0, Qt.AlignmentFlag.AlignLeft)
        v.addWidget(box, 1)
        return page

    def _add_folder(self):
        chosen = QFileDialog.getExistingDirectory(self, 'Folder the assistant may change', str(Path.home()))
        if chosen and not self.folders.findItems(chosen, Qt.MatchFlag.MatchExactly):
            self.folders.addItem(chosen)
            if self.mode_group.checkedButton() is not None and \
                    self.mode_group.checkedButton().property('key') == 'app':
                self.mode_group.button(1).setChecked(True)

    # ---------------------------------------------------------------- usage
    def _usage(self):
        from ..usage import UNAVAILABLE, human
        page = QWidget()
        v = QVBoxLayout(page)
        v.addWidget(_hint('Limits as each provider reports them; nothing is guessed. '
                          f'<a href="{LEARN}FEATURES.md">Learn more</a>'))
        self.rings = QCheckBox('Usage rings')
        self.rings.setToolTip('One ring per cloud account in the sidebar, as reported by the provider.')
        self.rings.setChecked(bool(self.conf.get('usage_rings', True)))
        v.addWidget(self.rings)
        from ..limits import human_reset
        from .usage_rings import accounts as ring_accounts
        for acc in ring_accounts(self.core):
            lim = self.core.limits.get(acc['key'])
            if lim and lim.get('windows'):
                parts = [f"{html.escape(w['label'])}: {round(100 * float(w['used']))} % used, "
                         f"{human_reset(w.get('resets_at'))}" for w in lim['windows'].values() if w.get('used') is not None]
                v.addWidget(_hint(f"<b>{html.escape(acc['long'])}</b> — " + ' · '.join(parts) +
                                  f" <i>({html.escape(lim.get('source', ''))})</i>"))
            else:
                v.addWidget(_hint(f"<b>{html.escape(acc['long'])}</b> — limits {UNAVAILABLE.lower()}"))
        rows = self.core.ledger.summary()
        if not rows:
            v.addWidget(QLabel('No usage recorded yet.'))
        for r in rows:
            text = (f"<b>{html.escape(GROUP_LABELS.get(r['group'], r['group']))}</b> · {html.escape(str(r['account']))}"
                    f"<br>models: {html.escape(', '.join(r['models']))}"
                    f"<br>last 5 h: {human(r['tokens_5h'])} tokens in {r['turns_5h']} replies · last 7 days: "
                    f"{human(r['tokens_week'])} tokens in {r['turns_week']} replies"
                    + (f" ({int(r['estimated_share'] * 100)} % estimated)" if r['estimated'] else ' (reported)')
                    + (f"<br>cost reported by the agent/API (7 days): ${r['cost_usd_week']:.2f}" if r['cost_usd_week']
                       else '')
                    + (f" — <a href=\"{r['official_page']}\">official usage page</a>" if r['official_page'] else ''))
            v.addWidget(_hint(text))
        form = QFormLayout()
        self.warn = QSpinBox()
        self.warn.setRange(0, 100_000_000)
        self.warn.setSingleStep(50000)
        self.warn.setSuffix(' tokens')
        self.warn.setSpecialValueText('Off')
        self.warn.setValue(self.conf['usage_warn_tokens_5h'])
        self.warn.setToolTip('Warn above this many tokens in 5 hours, per account.')
        form.addRow('Token warning (5 h)', self.warn)
        v.addLayout(form)
        v.addStretch(1)
        return page

    # ---------------------------------------------------------------- monitoring
    def _monitor(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.addWidget(_hint('Speed, GPU, CPU and memory while a local model runs. Nothing leaves this computer.'))
        self.mon = QCheckBox('Local model monitor')
        self.mon.setChecked(self.conf['monitor'])
        v.addWidget(self.mon)
        from .collapsible import Collapsible
        adv = Collapsible('Advanced')
        adv.setObjectName('hubMonitorAdvanced')
        form = QFormLayout()
        self.mon_ms = QSpinBox()
        self.mon_ms.setRange(250, 10000)
        self.mon_ms.setSingleStep(250)
        self.mon_ms.setSuffix(' ms')
        self.mon_ms.setValue(self.conf['monitor_interval_ms'])
        self.mon_ms.setToolTip('How often the monitor updates.')
        form.addRow('Monitor refresh', self.mon_ms)
        adv.addLayout(form)
        v.addWidget(adv)
        self.mon_now = _hint('')
        test = QPushButton('Test now')
        test.clicked.connect(self._monitor_once)
        v.addWidget(test, 0, Qt.AlignmentFlag.AlignLeft)
        v.addWidget(self.mon_now)
        v.addStretch(1)
        return page

    def _monitor_once(self):
        def work(log, progress):
            from .. import monitor
            monitor.sample(None)
            import time as _t
            _t.sleep(0.5)
            return monitor.sample((self.core.ai_conf or {}).get('judge_url') or 'http://127.0.0.1:11434')
        self._job(work, lambda s: self.mon_now.setText('<pre>' + html.escape(json.dumps(
            {k: v for k, v in s.items() if k != 'ts'}, indent=1, default=str)) + '</pre>' if isinstance(s, dict)
            else html.escape(str(s))))

    # ---------------------------------------------------------------- desktop
    def _desktop(self):
        page = QWidget()
        v = QVBoxLayout(page)
        launcher = QPushButton('Create a launcher (application menu, terminal command agent-hub)…')
        launcher.clicked.connect(self._launcher)
        v.addWidget(launcher, 0, Qt.AlignmentFlag.AlignLeft)
        v.addWidget(_hint('Adds “Agent Hub” to your applications menu (Linux), a script on Windows / macOS, and the '
                          'command <code>agent-hub</code>. Bind it to a keyboard shortcut in your desktop settings. '
                          'Only one Agent Hub process owns the chats at a time; opening it again brings the running '
                          'one to the front.'))
        v.addStretch(1)
        return page

    def _launcher(self):
        from ..launcher import create
        try:
            created = create()
        except OSError as exc:
            QMessageBox.warning(self, 'Launcher', str(exc))
            return
        QMessageBox.information(self, 'Launcher', 'Created:\n' + '\n'.join(str(p) for p in created))

    # ---------------------------------------------------------------- remote
    def _remote(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.addWidget(_hint('<b>Not available in this build.</b> Planned: run the engine on one of your computers and '
                          'reach it from a browser or iPhone over your private network (e.g. Tailscale), with '
                          'application sign-in, device approval and the same approval cards. No server is started '
                          'and nothing listens on the network today (the approval channel listens on 127.0.0.1 '
                          'only, with a one-time token). See docs/SERVER_MODE.md.'))
        v.addStretch(1)
        return page

    # ---------------------------------------------------------------- diagnostics
    def _diagnostics(self):
        from .. import __version__
        from ..host import CONTRACT
        page = QWidget()
        v = QVBoxLayout(page)
        info = {'agent_hub': __version__, 'host_contract': '.'.join(map(str, CONTRACT)), 'host': self.host.name,
                'data folder': str(self.core.root), 'models': [b['key'] for b in self.core.backends],
                'migration': self.core.migration}
        self.diag = QPlainTextEdit(json.dumps(info, indent=1, default=str))
        self.diag.setReadOnly(True)
        v.addWidget(_hint('No keys, tokens or chat contents.'))
        v.addWidget(self.diag, 1)
        row = QHBoxLayout()
        copy = QPushButton('Copy diagnostics')
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.diag.toPlainText()))
        row.addWidget(copy)
        row.addStretch(1)
        v.addLayout(row)
        return page

    # ---------------------------------------------------------------- save
    def _save(self):
        c = dict(self.conf)

        def picked(group, default):
            b = group.checkedButton()
            return b.property('key') if b is not None else default
        if self.host.name != 'standalone':
            c['open_mode'] = picked(self.open_group, 'panel')
            c['detached_close'] = picked(self.close_group, 'hide')
        c['send_with_enter'] = self.enter.isChecked()
        c['standalone_theme'] = self.theme.currentData() or 'auto'
        c['font_scale'] = self.scale.value()
        c['default_backend'] = self.default_backend.currentData() or ''
        c['limits'] = {g: s.value() for g, s in self.limits.items()}
        c['when_busy'] = picked(self.busy_group, 'ask')
        c['brainstorm_backend'] = self.bs_backend.currentData() or ''
        c['brainstorm_research'] = self.bs_research.isChecked()
        c['brainstorm_max_tool_calls'] = self.bs_calls.value()
        c['brainstorm_budget_tokens'] = self.bs_budget.value()
        c['voice_language'] = self.voice_lang.currentData() or 'en'
        c['voice_device'] = self.voice_dev.currentData() or ''
        c['voice_shortcut'] = self.voice_key.text().strip() or 'F11'
        c['auto_sort'] = picked(self.sort_group, 'ask')
        c['access_mode'] = picked(self.mode_group, 'app')
        c['extra_folders'] = [self.folders.item(i).text() for i in range(self.folders.count())]
        if self.full.isChecked() and not self.conf['full_access']:
            if QMessageBox.question(self, 'Full access', 'Turn on Full access? Agents will run commands and change '
                                    'files without approval. Sending still asks.') != QMessageBox.StandardButton.Yes:
                return
        c['full_access'] = self.full.isChecked()
        c['always_rules'] = [self.rules.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.rules.count())]
        c['usage_warn_tokens_5h'] = self.warn.value()
        c['usage_rings'] = self.rings.isChecked()
        for _title, _page, saver in self.extra_pages:
            if saver is not None:
                try:
                    saver(c)
                except Exception as exc:
                    QMessageBox.warning(self, 'Settings', f'{_title}: {exc}')
        c['monitor'] = self.mon.isChecked()
        c['monitor_interval_ms'] = self.mon_ms.value()
        c['interface'] = self.interface_combo.currentData() or 'web'
        c['keep_running'] = self.keep_running.isChecked()
        for key, box in self.push_boxes.items():
            c[key] = box.isChecked()
        c['usage_auto_refresh'] = self.auto_refresh.isChecked()
        c['worktrees'] = self.worktrees_box.isChecked()
        for key, edit in self.wt_fields.items():
            c[key] = edit.text().strip()
        c['mode'] = self.mode_value()
        c['remote_url'] = self.remote_url.text().strip()
        c['server_port'] = int(self.server_port.value())
        if hasattr(self, 'updates_page'):
            c['update_check_at_start'] = self.updates_page.auto.isChecked()
        self._save_skills()
        self.core.save_settings(c)
        if self.host.name == 'standalone':
            from . import theme
            theme.set_standalone(c['standalone_theme'])
        self.core.refresh_backends()
        self.accept()
