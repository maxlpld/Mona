"""The structure of Agent Hub's settings, shared by the native window and the web interface (Qt-free).

A few clear pages, each explained by one plain sentence at its top, with the same order, names and icons in both
interfaces. Every stored setting (``settings.DEFAULTS``) is listed here with the page and section where it is
changed, its label and its help text; both interfaces search these texts (help = tooltip), and a test checks that
no stored key is left out, so the reorganisation lost no option.

A host app can add pages through the host contract (``Host.settings_pages()``). Each one is named by what it
contains, with the title, icon and intro the host gives (for example "Literature" with the book icon); it is shown
only while running inside that host, and never named after the host. No host name is written here.
"""
from __future__ import annotations

PAGES = [
    {'key': 'general', 'title': 'General', 'icon': 'settings',
     'intro': 'How Mona looks, starts and notifies you.'},
    {'key': 'accounts', 'title': 'AI accounts', 'icon': 'key',
     'intro': 'Your Claude and ChatGPT subscriptions, API keys and local models.'},
    {'key': 'agents', 'title': 'Agents', 'icon': 'users',
     'intro': 'Specialist agents you pick in the message box, and your own.'},
    {'key': 'routing', 'title': 'Models & usage', 'icon': 'usage',
     'intro': 'Default model, effort and agents, work at once, and usage.'},
    {'key': 'permissions', 'title': 'Permissions', 'icon': 'shield',
     'intro': 'What agents may do without asking for your approval.'},
    {'key': 'privacy', 'title': 'Privacy & offline AI', 'icon': 'eye-off',
     'intro': 'What leaves this computer, and a model that works offline.'},
    {'key': 'mode', 'title': 'Mode & server', 'icon': 'server',
     'intro': 'Where the AI runs, and which devices can reach it.'},
    {'key': 'research', 'title': 'Research sources', 'icon': 'book',
     'intro': 'Your Zotero library and Consensus, searched by the research agents.'},
    {'key': 'commands', 'title': 'Commands', 'icon': 'prompt',
     'intro': 'Type / to send to an agent, research or file a note.'},
    {'key': 'code', 'title': 'Code', 'icon': 'code',
     'intro': 'The editor: indentation, wrapping, Python and who may run programs.'},
    {'key': 'skills', 'title': 'Skills', 'icon': 'skill',
     'intro': 'Extra abilities for every agent, checked before they are installed.'},
    {'key': 'calendar', 'title': 'Calendar', 'icon': 'calendar',
     'intro': 'How your calendar looks, reminds you and syncs.'},
    {'key': 'todo', 'title': 'To-do', 'icon': 'todo',
     'intro': 'How your to-do list files, shows and links tasks.'},
    {'key': 'email', 'title': 'Email', 'icon': 'mail',
     'intro': 'Your mail accounts and what the assistant may do with mail.'},
    {'key': 'voice', 'title': 'Voice', 'icon': 'mic',
     'intro': 'Dictate messages with your microphone, offline by default.'},
    {'key': 'newspaper', 'title': 'Purrview', 'icon': 'newspaper',
     'intro': 'A short daily newspaper of new papers chosen for you.'},
    {'key': 'personalization', 'title': 'Personalisation', 'icon': 'palette',
     'intro': 'Choose the theme and how usage is shown.'},
    {'key': 'devices', 'title': 'Devices', 'icon': 'devices',
     'intro': 'Your paired phones and computers; add another one here.'},
    {'key': 'github', 'title': 'GitHub', 'icon': 'branch',
     'intro': 'Sign in once so agents can push and publish releases.'},
    {'key': 'updates', 'title': 'Updates', 'icon': 'download',
     'intro': 'Your Mona version and new releases.'},
    {'key': 'about', 'title': 'About', 'icon': 'info',
     'intro': 'Version, data folder, diagnostics and licence.'},
]
OLD_PAGE_KEYS = {'organizer': 'calendar'}     # before 0.7 the calendar, to-do and email shared one page
HOST_PAGE_ICON = 'plug'           # a host page without an icon of its own


def host_page_specs(host_pages) -> list[dict]:
    """The host's pages as page specs. ``host_pages``: (title, factory, saver, place, icon, intro) tuples from
    ``Host.settings_pages()`` or dicts with ``title`` / ``icon`` / ``intro`` / ``place``. Pages placed under
    Agents (``place == 'agents'``) are not separate pages."""
    specs = []
    for entry in host_pages or []:
        if isinstance(entry, dict):
            title, place = str(entry.get('title', '')), entry.get('place', 'page')
            icon, intro = entry.get('icon') or '', entry.get('intro') or ''
        else:
            title = str(entry[0])
            place = entry[3] if len(entry) > 3 else 'page'
            icon = entry[4] if len(entry) > 4 else ''
            intro = entry[5] if len(entry) > 5 else ''
        if place == 'agents' or not title:
            continue
        specs.append({'key': f'host-{len(specs) + 1}', 'title': title, 'icon': icon or HOST_PAGE_ICON,
                      'intro': intro or '', 'host': True})
    return specs


# key: (page, section, label, help). 'where' (5th, optional): 'toolbar' when it is changed from the main window.
SETTINGS = {
    # ---- General
    'theme_name': ('personalization', 'Theme', 'Theme', 'Mona, Mona Night, Classic or one of the shared themes; kept '
                   'on every device.'),
    'usage_icons': ('personalization', 'Usage', 'Usage icons', 'The fish, the kibble bowl and the yarn empty as a '
                    'limit is used; or rings.'),
    'interface': ('general', 'Interface', 'Interface', 'Native window or web pages; applies the next time Mona '
                                                       'starts.'),
    'standalone_theme': ('general', 'Interface', 'Theme', 'Mona (automatic), Mona, Mona Night, light, dark or a '
                                                          'theme file. Inside a host app, its theme is used.'),
    'font_scale': ('general', 'Interface', 'Text size', 'Size of all text in Mona, in percent.'),
    'send_with_enter': ('general', 'Interface', 'Enter sends', 'Shift+Enter adds a line. When off, Ctrl+Enter sends.'),
    'layout': ('general', 'Interface', 'Chat layout', 'One chat, columns or a grid. Also on the toolbar.', 'toolbar'),
    'sidebar': ('general', 'Interface', 'Chat list', 'Show or hide the chat list. Also Ctrl+B.', 'toolbar'),
    'open_mode': ('general', 'Start', 'Open as', "A panel in the host app's window, or a window of its own."),
    'detached_close': ('general', 'Start', 'Closing the window', 'Hide it (chats keep running) or dock it back.'),
    'keep_running': ('general', 'Start', 'Run in background', 'Chats keep running after you close the window.'),
    'app_mode': ('general', 'Interface', 'Start in', 'Chat or Code, the switch at the top left.'),
    'attach_paths': ('general', 'Files', 'Attach file paths', 'A file path written in a message is attached to it.'),
    'file_search_roots': ('general', 'Files', 'Search folders', 'Where the assistant looks for a file you name. Empty: '
                                                               'Downloads, Desktop, Documents, then your home folder.'),
    'first_run_done': ('general', 'Start', 'First-run setup', 'Walk through mode, accounts and models again.'),
    'replace_classic': ('general', 'Start', 'Replace old assistant',
                        'In a host app with its own assistant panel, Mona takes its place.'),
    'auto_sort': ('general', 'Chats and projects', 'Sort new chats', 'Suggest a project for a new chat, move it there, '
                                                                     'or never.'),
    'monitor': ('general', 'Local monitoring', 'Local model monitor',
                'Speed, GPU, CPU and memory while a local model runs. Nothing leaves this computer.'),
    'monitor_interval_ms': ('general', 'Advanced', 'Monitor refresh', 'How often the monitor updates, in milliseconds.'),
    'push_approval': ('general', 'Notifications', 'Approvals waiting', 'Notify you when an agent waits for your '
                                                                       'approval.'),
    'push_run_finished': ('general', 'Notifications', 'Replies ready', 'Notify you when a reply is finished.'),
    'push_reminder': ('general', 'Notifications', 'Reminders', 'Calendar reminders and to-do deadlines.'),
    'push_print': ('general', 'Notifications', '3D prints', 'A print finished, stopped or paused.'),
    'print_ask': ('general', '3D printing', 'Ask before Mona prints', 'A print Mona starts, continues or stops waits for your tap.'),
    'slicer_path': ('general', '3D printing', 'Slicer', 'Your own slicer on the computer where Mona runs. Empty: found by itself.'),
    'manim_quality': ('general', 'Purrsuit', 'Animation quality', 'Lesson animations: low is fastest, high is sharpest.'),
    'manim_python': ('general', 'Purrsuit', 'Manim Python', 'A Python that has Manim, on the computer where Mona runs. Empty: found by itself.'),
    'push_meeting': ('general', 'Notifications', 'Meetings', 'Phone notification before a meeting, with Join.'),
    # ---- Models & usage (0.24: no Auto; the user picks the model, its version and its effort)
    'default_backend': ('routing', 'New chats', 'Model', 'The model new chats start with; change it in the message '
                        'box at any time.'),
    'default_model': ('routing', 'New chats', 'Version', 'For Claude Code and Codex: a model such as opus, sonnet or '
                      'haiku. Empty: the agent\'s own default.'),
    'default_effort': ('routing', 'New chats', 'Effort', 'How hard the model thinks: low, medium, high, extra high or '
                       'max. Empty: the model\'s default.'),
    'default_agents': ('routing', 'New chats', 'Agents', 'The specialist agents new chats ask. None: all of them, '
                       'the model decides.'),
    'recent_models': ('routing', 'New chats', 'Models typed by hand', 'Remembered in the version list of the message '
                      'box.', 'window'),
    'host_theme': ('personalization', 'Theme', 'Follow the host app', "Inside a host app, Mona uses the app's own theme; "
                   'off: the theme chosen here.'),
    'limits': ('routing', 'At the same time', 'Requests at once',
               'Per account. One long run at a time is safest for a Pro or Plus subscription.'),
    'when_busy': ('routing', 'At the same time', 'Busy model',
                  'Ask which model to use, switch to a free one, or wait. A model named with @ is always waited for.'),
    'brainstorm_backend': ('routing', 'Brainstorming', 'Brainstorming model',
                           'Empty: the chat\'s own model (in read-only mode for agents).'),
    'brainstorm_research': ('routing', 'Brainstorming', 'Web research', 'Let brainstorming search the web, read-only.'),
    'brainstorm_max_tool_calls': ('routing', 'Brainstorming', 'Tool calls per question',
                                  'Read-only tool calls brainstorming may make for one question.'),
    'brainstorm_budget_tokens': ('routing', 'Brainstorming', 'Token budget',
                                 'Per brainstorming chat; you are asked before going over it.'),
    'usage_rings': ('routing', 'Usage rings', 'Usage rings', 'One ring per cloud account in the sidebar, as reported '
                                                             'by the provider.'),
    'usage_auto_refresh': ('routing', 'Usage rings', 'Refresh at start',
                           'Update values older than 3 hours. For Claude this sends one tiny request.'),
    'usage_warn_tokens_5h': ('routing', 'Usage rings', 'Token warning (5 h)',
                             'Warn above this many tokens in 5 hours, per account. 0 turns it off.'),
    # ---- Permissions
    'access_mode': ('permissions', 'Folders', 'Where agents edit freely',
                    "Only the app's folders, or also the folders you add below."),
    'extra_folders': ('permissions', 'Folders', 'Extra folders', 'Agents may create and change files here without '
                                                                 'approval.'),
    'full_access': ('permissions', 'Full access', 'Full access',
                    'Agents run file and shell tools without approval. Sending anything still asks.'),
    'always_rules': ('permissions', 'Approvals', '"Always allow" answers',
                     'Actions you allowed for good. Remove one to be asked again.'),
    # ---- Mode & server
    'mode': ('mode', 'Where the AI runs', 'Where the AI runs', 'Cloud only (no agents), this computer, or your own '
                                                               'server.'),
    'remote_url': ('mode', 'Where the AI runs', 'Server address', 'The https address of your server on Tailscale.'),
    'serve_hosts': ('mode', 'Advanced', 'Tailscale names', "This server's Tailscale names; other names are refused."),
    'server_port': ('mode', 'Advanced', 'Port', 'The engine listens on 127.0.0.1 at this port. Default 8765.'),
    'listen_everywhere': ('mode', 'Advanced', 'Listen on all networks', 'Only after the warning. Tailscale Serve is '
                                                                        'the safe way.'),
    'listen_everywhere_acknowledged': ('mode', 'Advanced', 'Warning accepted', 'Set together with the option above.'),
    # ---- 0.12: Research sources
    'zotero_enabled': ('research', 'Zotero', 'Use my Zotero library', 'The agents can search your library, read '
                       'abstracts, notes and indexed full text. Read-only.'),
    'zotero_mode': ('research', 'Zotero', 'How to reach Zotero', 'Automatic, the database file, the Zotero app, or '
                    'zotero.org with an API key (for a server).'),
    'zotero_library_type': ('research', 'Zotero', 'Library type', 'Your own library or a group library (zotero.org).'),
    'zotero_library_id': ('research', 'Zotero', 'Library ID', 'The number zotero.org shows under Settings › Security.'),
    'zotero_data_dir': ('research', 'Zotero', 'Zotero data folder', 'Empty: found automatically.'),
    'consensus_enabled': ('research', 'Consensus', 'Use Consensus', 'Search peer-reviewed papers with your own '
                          'Consensus account.'),
    'research_auto': ('research', 'Research agents', 'Research automatically', 'A message asking for papers or '
                      'sources gets the Searcher, Reader, Synthesist and Reviewer agents and your sources, without '
                      '/research.'),
    # ---- 0.13: Code
    'code_tab_size': ('code', 'Editor', 'Indent size', 'Spaces added by Tab and by the automatic indentation.'),
    'code_wrap': ('code', 'Editor', 'Wrap long lines', 'A line longer than the window continues on the next line.'),
    'code_font_size': ('code', 'Editor', 'Font size', 'The editor and console text size.'),
    'code_format_on_save': ('code', 'Editor', 'Format on save', 'Python with ruff or black when installed; '
                            'other files get tidy indentation and no trailing spaces.'),
    'code_remote_0132': ('code', 'Access', 'Paired devices turned on', 'Set once when 0.13.2 turned on the Code page '
                         'for paired devices (the new default); your later choice is kept.'),
    'code_python': ('code', 'Python', 'Python interpreter', 'Used to create a .venv and to run code in a folder '
                    'without one. Empty: found automatically.'),
    # ---- 0.33: Privacy & offline AI
    'privacy_pseudonymise': ('privacy', 'Protections', 'Hide personal details',
                             'Addresses, numbers, host names and your words become placeholders before a cloud model '
                             'or a search sees them.'),
    'privacy_terms': ('privacy', 'Protections', 'Private words', 'Names, your employer, code names: always replaced '
                      'before anything leaves this computer.'),
    'privacy_local_filter': ('privacy', 'Protections', 'Local model finds names',
                             'A running local model also looks for names of people and places, on this computer.'),
    'privacy_agent_telemetry': ('privacy', 'Protections', 'Agents\' own statistics',
                                'Off: Claude Code and Codex run with their telemetry and crash reports turned off.'),
    'privacy_web': ('privacy', 'Protections', 'Local model uses web',
                    'When online: a private search and public pages, without cookies or your home network.'),
    'privacy_search_url': ('privacy', 'Protections', 'Own search (SearXNG)',
                           'The address of your SearXNG; empty: DuckDuckGo\'s page without cookies.'),
    'privacy_public_grammar': ('privacy', 'Protections', 'Public grammar server',
                               'The LaTeX editor may send the text it checks to api.languagetool.org.'),
    'privacy_0331': ('privacy', 'Protections', 'Automatic requests off',
                     'Set once in 0.33.1: the usage refresh at start and the update check at start were turned off.'),
    'local_tools': ('privacy', 'Offline AI', 'Local models use tools',
                    'A model on this computer edits files, runs Python and uses the picture editor, with approvals.'),
    'code_remote': ('code', 'Access', 'Use from paired devices', 'Your paired phones, laptops and browsers may '
                    'open folders, edit files and run programs here (on by default).'),
    # ---- Code › Git (0.24: moved from the old Agents page)
    'worktrees': ('code', 'Advanced', 'Worktree per chat',
                  'A chat working in a repository gets its own branch and folder, merged after CI.'),
    'worktrees_root': ('code', 'Advanced', 'Worktrees folder', 'Empty: ~/github/.worktrees.'),
    'repos_root': ('code', 'Advanced', 'Repositories folder', 'Where repositories cloned from GitHub go. Empty: '
                                                         '~/github.'),
    'ci_command': ('code', 'Advanced', 'CI command', 'Runs before a merge. Empty: ~/github/tools/local-ci when '
                                                'present.'),
    # ---- Skills
    'mcp_servers': ('skills', 'Tool servers', 'Tool servers (MCP)', 'Added from a preview card; off until you turn '
                                                                    'them on.'),
    # ---- Calendar
    'assistant_organizer': ('calendar', 'Assistant', 'Assistant uses calendar',
                            'It reads your calendar and to-do list; changing your own items needs approval.'),
    'assistant_reminders': ('calendar', 'Assistant', 'Assistant reminders', 'The assistant may add reminders you can '
                                                                            'dismiss.'),
    'assistant_event_tasks': ('calendar', 'Assistant', 'Prep and follow-up tasks',
                              'The assistant may add to-dos linked to an event.'),
    'calendar_week_start': ('calendar', 'Display', 'Week starts on', 'Monday or Sunday.'),
    'calendar_day_start': ('calendar', 'Display', 'Day view scrolls to', 'The first hour shown in day and week views.'),
    'calendar_work_start': ('calendar', 'Display', 'Working hours start', 'Used to find free time and plan.'),
    'calendar_work_end': ('calendar', 'Display', 'Working hours end', 'Used to find free time and plan.'),
    'calendar_default_view': ('calendar', 'Display', 'Opens in', 'Day, week, month or schedule.'),
    'calendar_default_reminder': ('calendar', 'Reminders', 'Default notification',
                                  'Added to new events; each event can change it.'),
    'calendar_notifications': ('calendar', 'Reminders', 'Desktop notifications', 'Show reminders while Mona '
                                                                                 'runs.'),
    'calendar_start_summary': ('calendar', 'Reminders', 'Summary at start', 'Missed and upcoming reminders when Agent '
                                                                            'Hub opens.'),
    'show_confirmations': ('general', 'Notifications', 'Show confirmations', 'Short notices such as “Saved” or '
                           '“Copied” for what you just did. Off: only errors, warnings and what you could not see.'),
    'agent_accounts': ('accounts', 'Claude Code and Codex', 'More accounts', 'Another Claude or ChatGPT account, '
                       'each with its own sign-in and usage, switched in the message box.'),
    'meeting_reminders': ('calendar', 'Meeting reminders', 'Remind me before meetings',
                          'A small window with Join appears on top before each meeting.'),
    'meeting_reminder_minutes': ('calendar', 'Meeting reminders', 'When', 'Minutes before; each event can set its '
                                                                          'own.'),
    'meeting_reminder_all_events': ('calendar', 'Meeting reminders', 'Also without a link',
                                    'Timed events without a video call get the reminder too.'),
    'meeting_reminder_sound': ('calendar', 'Meeting reminders', 'Play a sound', 'A short sound when the reminder '
                                                                                'appears.'),
    # ---- To-do
    'todo_default_list': ('todo', 'Tasks', 'Default list', 'Where new tasks go when no list is chosen.'),
    'todo_show_completed': ('todo', 'Tasks', 'Show completed tasks', 'Done tasks stay in their list, crossed out.'),
    'todo_on_calendar': ('todo', 'Tasks', 'Tasks on the calendar',
                         'A task with a deadline appears in the calendar, linked both ways.'),
    'todo_panel_width': ('todo', 'Tasks', 'Detail panel width', 'Drag the edge of the detail panel to change it.',
                         'window'),
    # ---- Email
    'assistant_mail': ('email', 'Assistant', 'Assistant drafts mail', 'Drafts wait in the outbox; nothing is sent '
                                                                      'without your click.'),
    'admin_mail_detection': ('email', 'Assistant', 'Spot admin e-mails',
                             'A form or deadline in an e-mail becomes a to-do with a form card.'),
    'mail_poll': ('email', 'Accounts', 'Check in background', 'Look for new mail while an account is connected.'),
    'mail_watches': ('email', 'Assistant', 'Wait for answers',
                     'A chat waiting for an e-mail (a signed form, an offer) goes on by itself when it arrives.'),
    # ---- Voice
    'voice_backend': ('voice', 'Voice', 'Transcription', 'Offline keeps audio on this computer; cloud uses one of '
                                                         'your accounts.'),
    'voice_language': ('voice', 'Voice', 'Language', 'English, French or German.'),
    'voice_device': ('voice', 'Voice', 'Microphone', 'The input used for dictation.'),
    'voice_shortcut': ('voice', 'Voice', 'Push-to-talk key', 'Hold it to talk.'),
    'voice_cloud_connection': ('voice', 'Voice', 'Cloud account', 'The account that transcribes when Transcription is '
                                                                  'cloud.'),
    'voice_cloud_consent': ('voice', 'Voice', 'Allow cloud audio', 'Recordings are sent to that account for '
                                                                   'transcription.'),
    # ---- Updates
    'update_check_at_start': ('updates', 'Updates', 'Check at start', 'Look for a new release once when the app '
                                                                      'opens.'),
}

# Purrview's own settings (stored in newspaper/settings.json, see agent_hub.newspaper.settings), on its page.
# key: (section, label, help). The search finds them like every other option.
NEWSPAPER_SETTINGS = {
    'enabled': ('Schedule', 'Prepare every day', 'An edition of new papers is ready each morning.'),
    'time': ('Schedule', 'Preparation time', "In the server's local time. Default 03:00."),
    'days': ('Schedule', 'Days of the week', 'The days an edition is prepared.'),
    'catch_up': ('Schedule', 'Catch up after downtime', 'If the engine was off at that time, prepare it once when it starts.'),
    'papers': ('Edition', 'Number of papers', 'From 1 to 6 papers per edition.'),
    'reading_minutes': ('Edition', 'Reading time', 'Minutes the edition should take to read; texts are shortened to fit.'),
    'background_slot': ('Edition', 'Background paper', 'An older paper that helps to understand a new one.'),
    'exploration_slot': ('Edition', 'Exploration paper', 'A paper outside your focus but close in method.'),
    'exploration_max': ('Edition', 'Exploration papers', 'At most this many exploration papers per edition.'),
    'language': ('Edition', 'Language', 'The language the papers are presented in.'),
    'retention_days': ('Edition', 'Keep editions', 'Days before old editions and their PDFs are deleted. Starred articles stay.'),
    'focus': ('Interests', 'Current focus', 'What you work on now, in your own words.'),
    'keywords': ('Interests', 'Keywords', 'Words that describe your focus.'),
    'interests': ('Interests', 'Other interests', 'Further subjects, each with a weight.'),
    'seed_dois': ('Interests', 'Seed papers', 'DOIs of papers that describe your interests well.'),
    'authors': ('Interests', 'Followed authors', 'Their new papers rank higher.'),
    'muted': ('Interests', 'Muted topics', 'Papers about these never appear.'),
    'focus_half_life_days': ('Interests', 'Focus fade', 'After a change, the old focus loses half its weight in this many days.'),
    'suggest_from_chats': ('Interests', 'Suggest from chats', 'Propose new keywords from recent chats; you accept or reject each one.'),
    'suggest_projects': ('Interests', 'Projects to read', 'The projects whose chats may suggest keywords.'),
    'arxiv_categories': ('Sources', 'arXiv categories', 'For example physics.gen-ph.'),
    'journals': ('Sources', 'Journals', 'ISSN or name, looked up in OpenAlex.'),
    'rss_feeds': ('Sources', 'Journal feeds', 'RSS addresses of journals you follow.'),
    'contact_email': ('Sources', 'Contact e-mail', 'Sent to the literature services as polite use requires; needed for Unpaywall.'),
    'published_only': ('Sources', 'Published papers only', 'Preprints (arXiv and other servers) are left out; a paper counts once a journal has published it.'),
    'journal_quality': ('Sources', 'Journals', 'Established journals only, or any journal.'),
    'journal_min_h_index': ('Sources', 'Established: h-index', 'A journal counts as established from this h-index (or when you list it).'),
    'journal_min_citedness': ('Sources', 'Established: citedness', 'Or from this mean number of citations per paper in two years (young journals).'),
    'use_consensus': ('Sources', 'Consensus', 'When you are signed in to Consensus: it finds published papers on your focus and gives each article its context.'),
    'use_openalex': ('Sources', 'OpenAlex', 'Search OpenAlex for new papers in your journals and keywords.'),
    'use_crossref': ('Sources', 'Crossref', 'Search Crossref for new papers in your journals.'),
    'use_semantic_scholar': ('Sources', 'Semantic Scholar', 'References and citation counts, used to find background papers.'),
    'shortlist_size': ('Sources', 'Shortlist size', 'How many of the best candidates the local model reads.'),
    'candidates_max': ('Sources', 'Candidates per day', 'At most this many new papers are ranked each day.'),
    'writing_backend': ('Writing model & budget', 'Writing model', 'Writes the articles. Default: your first API key.'),
    'writing_model': ('Writing model & budget', 'Model name', "Empty: the account's own model. A mid-size model is enough."),
    'shortlist_model': ('Writing model & budget', 'Shortlist model', 'A local model that reads the best candidates first.'),
    'embedding_model': ('Writing model & budget', 'Embedding model', 'A local model that compares papers with your interests.'),
    'daily_token_budget': ('Writing model & budget', 'Daily token budget', 'Input and output tokens per edition; over it, fewer papers.'),
    'cost_cap_usd': ('Writing model & budget', 'Cost cap', 'In US dollars per edition. 0 turns it off.'),
    'batch_api': ('Writing model & budget', 'Batch requests', 'Cheaper, slower requests when the account offers them.'),
    'guard_percent': ('Writing model & budget', 'Subscription guard', 'A subscription is used only below this share of its window.'),
    'guard_hours': ('Writing model & budget', 'Guard reset hours', 'Above the guard, it still writes when its window resets within this many hours.'),
    'token_cap': ('Writing model & budget', 'Text per paper', 'Tokens of the paper sent to the model; 24000 holds a whole paper.'),
    'review_pass': ('Writing model & budget', 'Fact-check each article', 'A second call reads the paper again and corrects the article.'),
    'read_figures': ('Writing model & budget', 'Show the figures to the model', 'The model looks at pictures of the paper\'s figures before it explains them.'),
    'require_full_text': ('Writing model & budget', 'Papers read in full', 'A paper whose full text cannot be read gives way to the next best one that can.'),
    'notes_every_days': ('Writing notes', 'Condense every', 'Days between two condensations of your comments.'),
    'notes_after_comments': ('Writing notes', 'Or after comments', 'Condense sooner after this many new comments.'),
    'fallback': ('Writing model & budget', 'When unavailable', 'Try another key, then a local model, or show abstracts only.'),
    'agents_write': ('Writing model & budget', 'Let the agents write', 'Claude Code or Codex write the articles when no API key or local model can, within the subscription guard.'),
    'guard_allow_unknown': ('Writing model & budget', 'Unknown usage is fine', 'An agent whose usage is not reported yet may still write.'),
    'recap': ('Writing model & budget', 'Recap, equations and figures', 'Each article explains the whole paper step by step, with its key equations and figures.'),
    'library_enabled': ('Library access', 'Use my library', "Full texts through your institution's proxy, for chosen papers only."),
    'library_proxy': ('Library access', 'Proxy prefix', 'For example https://library-proxy.example.edu/login?url='),
    'library_username': ('Library access', 'Username', 'Only for the username and password method; the password goes to the keyring.'),
    'library_signin': ('Library access', 'Sign-in method', 'A session from a sign-in window, or a username and password.'),
    'library_daily_max': ('Library access', 'Daily maximum', 'Full texts per day through the library, 10 at most.'),
    'print_enabled': ('Printing', 'Print every day', 'The edition is printed at the time below.'),
    'print_time': ('Printing', 'Print time', 'Default 05:00.'),
    'printer': ('Printing', 'Printer', 'Found through CUPS, or the system on Windows.'),
    'copies': ('Printing', 'Copies', 'How many copies to print.'),
    'duplex': ('Printing', 'Two-sided', 'Print on both sides.'),
    'paper': ('Printing', 'Paper size', 'A4 or Letter.'),
    'max_pages': ('Printing', 'Page limit', 'Texts are shortened to fit; body text stays at 10 pt or more.'),
    'print_where': ('Printing', 'Where it prints', 'On the server, or on a paired desktop at home.'),
    'print_offline': ('Printing', 'No desktop online', 'Print when one comes online later today, or skip.'),
    'feed_enabled': ('Feed & notifications', 'Magic Mirror feed', 'An RSS address with its own token, for a MagicMirror.'),
    'push_ready': ('Feed & notifications', 'Notify when ready', 'A notification when the edition is ready.'),
    'crew_enabled': ('Research crew', 'Practise on each edition', 'The research agents (Searcher, Reader, Writer, '
                     'Synthesist, Reviewer) learn from every edition.'),
    'crew_reflection': ('Research crew', 'Weekly reflection', 'One small request a week writes practice notes from '
                        'the corrections, ratings and comments.'),
    'crew_reflect_days': ('Research crew', 'Reflect every', 'Days between two reflections.'),
    'crew_in_writing': ('Research crew', 'Use in Purrview', "The paper's own writing follows what the crew "
                        'learned.'),
}

# Actions (not stored settings) that the search also finds.
ACTIONS = [
    ('general', 'Start', 'Add to applications menu', 'A launcher and the agent-hub command.'),
    ('general', 'Start', 'Start with the system', 'Starts the engine when you log in.'),
    ('general', 'Interface', 'Keyboard shortcuts', 'F1 lists every shortcut.'),
    ('general', 'Files', 'Default folder', 'Where new projects (LaTeX, presentations, posters, PDFs) and exports go '
                                           'first; you are still asked each time.'),
    ('mode', 'Working offline', 'Working offline', 'Keep working when the server cannot be reached; changes sync by '
                                                   'themselves when it is back.'),
    ('general', 'Chats and projects', 'Restore built-in projects', 'Brings back the projects Mona starts with.'),
    ('general', 'Chats and projects', 'Export chats', 'All chats and projects as JSON, without keys.'),
    ('general', 'Back up and move', 'Export or import setup', 'Move your settings to another computer, without '
                                                              'secrets.'),
    ('accounts', 'Cloud subscriptions', 'Claude subscription', 'Through Claude Code: install, sign in, sign out, test.'),
    ('accounts', 'Cloud subscriptions', 'ChatGPT subscription', 'Through Codex: install, sign in, sign out, test.'),
    ('accounts', 'API keys', 'API keys', 'Anthropic, OpenAI, Gemini, Mistral, OpenRouter, DeepSeek or any '
                                         'OpenAI-compatible service. Kept in the keyring.'),
    ('accounts', 'Local models', 'Local models', 'Ollama, LM Studio, llama.cpp: add and test.'),
    ('accounts', 'Local models', 'Suggest a local model', "Picked for this computer's memory and graphics card."),
    ('accounts', 'Cloud subscriptions', 'Refresh accounts', 'Look again for agents and models, and refresh usage.'),
    ('accounts', 'Claude Code', 'Claude Code', 'Install and sign in.'),
    ('accounts', 'Codex', 'Codex', 'Install and sign in.'),
    ('github', 'GitHub', 'Install the GitHub CLI', 'One button: no administrator rights, also on a server in Docker.'),
    ('github', 'GitHub', 'Sign in to GitHub', 'With a one-time code typed at github.com/login/device, from any device.'),
    ('github', 'GitHub', 'Commit name and e-mail', 'What git writes in your commits (GitHub\'s private address by '
                                                       'default).'),
    ('agents', 'Agents', 'Add an agent', 'Write one, or import a file, a .zip or a GitHub link.'),
    ('agents', 'Agents', 'Specialist agents', 'Searcher, Reader, Writer, Synthesist, Reviewer, Planner, Coder and '
                                              'yours.'),
    ('mode', 'Server guide', 'Server guide', 'Set up your own server, step by step.'),
    ('mode', 'Devices', 'Pair a device', 'Pair a phone or PC with a code or QR code, or revoke one.'),
    ('mode', 'Where the AI runs', 'Test connection', 'Checks the address, the engine and Tailscale.'),
    ('code', 'Code', 'Open the Code page', 'Edit, run and review code with Mona.'),
    ('skills', 'Skills', 'Add a skill', 'From a link, a folder or a zip; checked first.'),
    ('research', 'Consensus', 'Sign in to Consensus', 'Opens consensus.app in the browser; no password is stored.'),
    ('research', 'Zotero', 'Find Zotero', 'Looks for the Zotero app and its data folder on this computer.'),
    ('commands', 'Commands', 'Chat commands', '/claude, /codex, /research, /zotero, /note, /todo and more.'),
    ('calendar', 'Import and sync', 'Import or subscribe', 'Add an .ics file, subscribe to a link, or sync two ways.'),
    ('email', 'Accounts', 'Add a mail account', 'IMAP with an app password, Gmail or Microsoft 365.'),
    ('updates', 'Updates', 'Check for updates', 'Look for a new release now.'),
    ('about', 'Diagnostics', 'Copy diagnostics', 'No keys, tokens or chat contents.'),
    ('newspaper', 'Edition', 'Prepare an edition now', 'Runs it at once, within the daily budget.'),
    ('newspaper', 'Library access', 'Sign in now', 'Opens the library sign-in in a window.'),
    ('newspaper', 'Library access', 'Test with a DOI', 'Shows whether a full text is found, and how.'),
    ('newspaper', 'Printing', 'Print a test page', 'Checks the printer and its options.'),
    ('newspaper', 'Feed & notifications', 'Regenerate feed address', 'A new token; the old feed address stops working.'),
    ('newspaper', 'Writing notes', 'Writing notes', 'What the writer learned from your comments; you can edit it.'),
    ('newspaper', 'Writing notes', 'Regenerate from comments', 'Condenses every comment again with one small request.'),
    ('newspaper', 'Research crew', 'Research crew', 'Searcher, Reader, Writer, Synthesist and Reviewer: what each has '
                                                    'learned so far.'),
    ('newspaper', 'Research crew', 'Learn from past editions', 'Practice on the editions already stored.'),
    ('newspaper', 'Research crew', 'Research notebook', 'The papers read and the terms met, with their sources.'),
]


def page(key: str) -> dict | None:
    key = OLD_PAGE_KEYS.get(key, key)
    return next((p for p in PAGES if p['key'] == key), None)


def entries(host_label: str = '') -> list[dict]:
    """Everything the settings search can find: stored settings and actions, with page, section, label and help."""
    out = []
    for key, spec in SETTINGS.items():
        out.append({'key': key, 'page': spec[0], 'section': spec[1], 'label': spec[2], 'help': spec[3],
                    'where': spec[4] if len(spec) > 4 else 'settings'})
    for key, (section, label, help_) in NEWSPAPER_SETTINGS.items():
        out.append({'key': 'newspaper.' + key, 'page': 'newspaper', 'section': section, 'label': label,
                    'help': help_, 'where': 'settings'})
    for page_key, section, label, help_ in ACTIONS:
        out.append({'key': '', 'page': page_key, 'section': section, 'label': label, 'help': help_,
                    'where': 'settings'})
    return out


def search(text: str, host_label: str = '') -> list[dict]:
    """Entries whose label, help text (tooltip), section or page title contain every word of ``text``."""
    words = [w for w in str(text or '').lower().split() if w]
    titles = {p['key']: p['title'] for p in PAGES}
    found = []
    for e in entries(host_label):
        hay = ' '.join((e['label'], e['help'], e['section'], titles.get(e['page'], ''), e['key'])).lower()
        if all(w in hay for w in words):
            found.append(e)
    return found


def layout(host_label: str = '', host_page: bool = False, host_pages=None) -> dict:
    """The structure for an interface: Mona's pages, plus the host's own pages (``host_pages``, see
    ``host_page_specs``) before Updates when running inside a host. ``host_label`` / ``host_page`` are accepted for
    older callers; a page is never named after the host."""
    pages = [dict(p) for p in PAGES]
    extra = host_page_specs(host_pages)
    at = next(i for i, p in enumerate(pages) if p['key'] == 'updates')
    pages[at:at] = extra
    return {'pages': pages, 'entries': entries(host_label)}
