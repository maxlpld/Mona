"""0.27: what the user asked for — the chat stays at its end, drafts stay, fewer notices, Settings closes, projects
first in the sidebar and a project page like Claude's, a folder when a project is made, Chat · Code in a project, the
message box like Claude's (brainstorming in it, the octopus in "+"), how full the context is and compacting, files
beside the chat as tabs, top bars without buttons over each other, deleting a CAD part, GitHub from Settings, and
more than one Claude or ChatGPT account."""
from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import tarfile
import time
from pathlib import Path

import pytest

from engine_helpers import Api, install_fake, FakeAgent
from test_web_ui import _browser, served  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
B = '/api/v1'


def wait(fn, seconds=20.0):
    end = time.time() + seconds
    while time.time() < end:
        got = fn()
        if got:
            return got
        time.sleep(0.1)
    raise AssertionError('timed out')


# ------------------------------------------------------------------ how full the context is
def test_the_agents_report_how_full_their_context_is():
    from agent_hub.agents.cli_events import CliEvents
    claude = CliEvents('claude-code')
    start = {'type': 'stream_event', 'event': {'type': 'message_start', 'message': {'usage': {
        'input_tokens': 10, 'cache_read_input_tokens': 40000, 'cache_creation_input_tokens': 2000, 'output_tokens': 5}}}}
    assert claude.interpret(start) == [('context', {'tokens': 42015})]
    said = claude.interpret({'type': 'assistant', 'message': {'content': [], 'usage': {'input_tokens': 3, 'output_tokens': 7}}})
    assert ('context', {'tokens': 10}) in said
    codex = CliEvents('codex')
    got = codex.interpret({'msg': {'type': 'token_count', 'info': {'last_token_usage': {'input_tokens': 9000, 'output_tokens': 1000},
                                                                     'model_context_window': 272000}, 'rate_limits': {'primary': {}}}})
    assert got[0] == ('context', {'tokens': 10000, 'window': 272000}) and got[1][0] == 'limits'


def test_the_context_is_kept_with_the_reply_not_added_up(served):  # noqa: F811
    handle, api = served

    class Reporting(FakeAgent):
        def _piece(self, i, n):
            if self.pending and i == n - 1:
                self.usage.emit({'context_tokens': 30000})
                self.usage.emit({'context_tokens': 45000, 'context_window': 200000})
            return super()._piece(i, n)
    handle.engine.backend_factories['fake'] = Reporting
    chat = api.post(B + '/chats', {'backend': 'fake'})['id']
    api.post(f'{B}/chats/{chat}/send', {'text': 'hello'})
    msg = wait(lambda: next((m for m in api.get(f'{B}/chats/{chat}')['messages'] if m['role'] == 'assistant'), None))
    assert msg['usage']['context_tokens'] == 45000 and msg['usage']['context_window'] == 200000


def test_compacting_continues_from_the_summary_with_a_fresh_session(served):  # noqa: F811
    handle, api = served
    seen = []

    class Remembering(FakeAgent):
        def prompt_messages(self, messages):
            seen.append([dict(m) for m in messages])
            return super().prompt_messages(messages)
    handle.engine.backend_factories['fake'] = Remembering
    chat = api.post(B + '/chats', {'backend': 'fake'})['id']
    with pytest.raises(AssertionError):                                   # nothing to compact before a reply
        api.post(f'{B}/chats/{chat}/compact', {})
    api.post(f'{B}/chats/{chat}/send', {'text': 'first question'})
    wait(lambda: api.get(f'{B}/chats/{chat}')['run']['state'] == 'done')
    sessions = handle.engine.root / 'sessions'
    sessions.mkdir(exist_ok=True)
    old = sessions / f'claude-code-{chat}.json'
    old.write_text('{"agent": "claude-code", "session": "abc"}')
    api.post(f'{B}/chats/{chat}/compact', {'notes': True})
    c = wait(lambda: (lambda c: c if c.get('compact') else None)(api.get(f'{B}/chats/{chat}')))
    request = [m for m in c['messages'] if m.get('kind') == 'compact_request'][0]
    assert request['display'] == '/compact' and 'Compact this conversation' in request['content']
    summary = [m for m in c['messages'] if m.get('kind') == 'compact_summary']
    assert summary and c['compact']['at'] == c['messages'].index(summary[0])
    assert not old.exists()                                             # the agents start a new session
    api.post(f'{B}/chats/{chat}/send', {'text': 'second question'})
    wait(lambda: api.get(f'{B}/chats/{chat}')['run']['state'] == 'done' and len(seen) == 3)
    last = seen[-1]
    texts = [m['content'] for m in last]
    assert '[Summary of the conversation so far]' in texts and summary[0]['content'] in texts
    assert 'first question' not in texts and texts[-1] == 'second question'   # the old turns are behind the summary


def test_compact_request_names_the_project_notes_only_with_a_folder():
    from agent_hub.engine.core import compact_request
    assert 'notes' not in compact_request('').split('[Compact this conversation]')[1].split('Answer with')[0].lower() or \
        'PROJECT_STATE' not in compact_request('')
    with_folder = compact_request('/srv/x')
    assert '/srv/x' in with_folder and 'never contradict' in with_folder and 'Do not create a new notes file' in with_folder


def test_context_and_compact_are_page_commands():
    from agent_hub import commands
    assert commands.parse('/compact')['action'] == 'page' and commands.parse('/context')['action'] == 'page'
    assert {'/compact', '/context'} <= {c['name'] for c in commands.catalog()}


# ------------------------------------------------------------------ more than one account
def test_an_extra_account_is_its_own_model_group_and_sign_in(tmp_path):
    from agent_hub import scheduler, settings
    base = [{'key': 'claude-code', 'kind': 'claude-code', 'label': 'Claude Code', 'group': 'anthropic', 'tools': True,
             'executable': 'claude'}, {'key': 'codex', 'kind': 'codex', 'label': 'Codex', 'group': 'openai', 'tools': True,
                                       'executable': 'codex'}]
    for b in base:
        scheduler.describe(b)
    conf = {'agent_accounts': [{'id': 'work01', 'kind': 'claude-code', 'name': 'Work'},
                               {'id': 'bad id', 'kind': 'claude-code', 'name': 'x'}, {'id': 'priv02', 'kind': 'codex', 'name': 'Home'}]}
    extra = scheduler.account_backends(conf, tmp_path, base)
    assert [b['key'] for b in extra] == ['claude-code@work01', 'codex@priv02']
    work = extra[0]
    assert work['group'] == 'anthropic@work01' and work['label'] == 'Claude Code · Work' and work['short'] == 'Claude Code · Work'
    assert work['env'] == {'CLAUDE_CONFIG_DIR': str(tmp_path / 'accounts' / 'work01')} and not work['ready']
    assert extra[1]['env'] == {'CODEX_HOME': str(tmp_path / 'accounts' / 'priv02')}
    (tmp_path / 'accounts' / 'work01' / '.credentials.json').write_text('{"x": 1}')
    assert scheduler.account_backends(conf, tmp_path, base)[0]['ready']
    assert scheduler.capacity(work, {'anthropic': 1}, {}) == 1            # works while the other account is busy
    clean = settings.load(tmp_path) if not (tmp_path / 'settings.json').exists() else None
    settings.save(tmp_path, {'agent_accounts': conf['agent_accounts'] + [{'id': 'x1y2', 'kind': 'gemini'}]})
    assert [a['id'] for a in settings.load(tmp_path)['agent_accounts']] == ['work01', 'priv02']
    assert clean is not None


def test_each_account_keeps_its_own_session_file():
    from agent_hub.engine.core import session_file
    assert session_file({'key': 'claude-code', 'kind': 'claude-code'}, 'c1') == 'claude-code-c1.json'      # as before 0.27
    assert session_file({'key': 'claude-code@work01', 'kind': 'claude-code'}, 'c1', True) == 'claude-code-work01-c1-brainstorm.json'


def test_accounts_added_in_settings_appear_as_models(served):  # noqa: F811
    handle, api = served
    handle.engine.call(lambda: setattr(handle.engine, 'backends', handle.engine.backends + [
        {'key': 'codex', 'kind': 'codex', 'label': 'Codex', 'group': 'openai', 'tools': True, 'executable': 'codex',
         'short': 'Codex', 'section': 'agents', 'description': ''}]))
    api.call('PUT', B + '/settings', {'agent_accounts': [{'id': 'home02', 'kind': 'codex', 'name': 'Home'}]})
    keys = wait(lambda: (lambda k: k if 'codex@home02' in k else None)([b['key'] for b in api.get(B + '/backends')['backends']]))
    assert 'codex' in keys
    api.call('PUT', B + '/settings', {'agent_accounts': []})
    wait(lambda: 'codex@home02' not in [b['key'] for b in api.get(B + '/backends')['backends']])


# ------------------------------------------------------------------ GitHub from Settings
def _release(tmp_path, blob=b'#!/bin/sh\necho gh version 2.99.0\n', wrong=False):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode='w:gz') as tar:
        info = tarfile.TarInfo('gh_2.99.0_linux_amd64/bin/gh')
        info.size = len(blob)
        tar.addfile(info, io.BytesIO(blob))
    data = data.getvalue()
    digest = hashlib.sha256(data if not wrong else b'other').hexdigest()
    files = {
        'https://api.github.com/repos/cli/cli/releases/latest': json.dumps({'tag_name': 'v2.99.0', 'assets': [
            {'name': 'gh_2.99.0_linux_amd64.tar.gz', 'browser_download_url': 'u/tar'},
            {'name': 'gh_2.99.0_linux_arm64.tar.gz', 'browser_download_url': 'u/tar'},
            {'name': 'gh_2.99.0_checksums.txt', 'browser_download_url': 'u/sums'}]}).encode(),
        'u/tar': data, 'u/sums': f'{digest}  gh_2.99.0_linux_amd64.tar.gz\n{digest}  gh_2.99.0_linux_arm64.tar.gz\n'.encode()}
    return files.__getitem__


@pytest.mark.skipif(not os.sys.platform.startswith('linux'), reason='the GitHub CLI is installed by Mona on Linux only')
def test_the_github_cli_is_installed_only_when_its_checksum_matches(tmp_path):
    from agent_hub import github
    r = github.install(tmp_path / 'bin', opener=_release(tmp_path))
    gh = tmp_path / 'bin' / 'gh'
    assert r['version'] == '2.99.0' and gh.is_file() and os.access(gh, os.X_OK)
    gh.unlink()
    with pytest.raises(RuntimeError, match='checksum'):
        github.install(tmp_path / 'bin', opener=_release(tmp_path, wrong=True))
    assert not gh.exists()


def test_commit_name_and_address_are_set_and_checked(tmp_path, monkeypatch):
    from agent_hub import github
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('GIT_CONFIG_GLOBAL', str(tmp_path / '.gitconfig'))
    assert github.set_identity('Max', '123+max@users.noreply.github.com') == {
        'name': 'Max', 'email': '123+max@users.noreply.github.com', 'git': True}
    with pytest.raises(ValueError):
        github.set_identity('', 'not an address')
    assert 'Settings › GitHub' in github.agent_context('') if not github.gh_path() else True


def test_agents_find_the_github_cli_in_the_users_own_bin(tmp_path, monkeypatch):
    from agent_hub.agents import platform_util as pu
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    (tmp_path / '.local' / 'bin').mkdir(parents=True)
    assert str(tmp_path / '.local' / 'bin') in pu.command_env()['PATH'].split(os.pathsep)


def test_the_github_routes_answer_without_a_token_inside(served):  # noqa: F811
    handle, api = served
    st = api.get(B + '/github')
    assert {'installed', 'login', 'identity', 'git_uses_gh', 'login_flow'} <= set(st)
    import re
    assert not re.search(r'gh[pousr]_[A-Za-z0-9]{10,}|github_pat_', json.dumps(st))      # never a token value
    assert 'gh_token' not in json.dumps(st).lower()                                     # gh's advice is not an error


def test_the_installer_offers_github_now_or_later():
    text = (ROOT / 'packaging' / 'install.sh').read_text(encoding='utf8')
    assert '--github) GITHUB=yes' in text and '--no-github) GITHUB=no' in text and 'agent-hub github setup' in text
    assert subprocess.run(['bash', '-n', str(ROOT / 'packaging' / 'install.sh')]).returncode == 0
    from agent_hub.engine import cli
    with pytest.raises(SystemExit):
        cli.main(['github', 'nope'])


# ------------------------------------------------------------------ in the browser
@pytest.fixture
def page(served):  # noqa: F811
    handle, api = served
    pw, browser = _browser()
    ctx = browser.new_context(viewport={'width': 1400, 'height': 860})
    ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
    p = ctx.new_page()
    p.set_default_timeout(20000)
    p.errors = []
    p.on('pageerror', lambda e: p.errors.append(str(e)))
    yield p
    browser.close()
    pw.stop()


def long_replies(handle):
    class Long(FakeAgent):
        def _piece(self, i, n):
            if self.pending and 'long' in (self.prompts or [''])[-1]:
                self.text.emit(f'## Part {i}\n\n' + 'Words that fill the page. ' * 120 + '\n\n')
                if i == n - 1:
                    self.pending = False
                    self.settled.emit()
                return
            return super()._piece(i, n)
    handle.engine.backend_factories['fake'] = Long


def test_the_chat_stays_at_its_end_when_a_reply_finishes(page, served):  # noqa: F811
    handle, api = served
    long_replies(handle)
    chat = api.post(B + '/chats', {'backend': 'fake'})['id']
    page.goto(handle.url + '/#/chat/' + chat)
    for n in range(3):
        page.fill('.composer textarea', f'long answer {n}')
        page.keyboard.press('Enter')
        wait(lambda: len([m for m in api.get(f'{B}/chats/{chat}')['messages'] if m['role'] == 'assistant']) == n + 1)
        page.wait_for_timeout(600)
        top, height, view = page.evaluate("(() => { const b = document.querySelector('.messages'); return [b.scrollTop, b.scrollHeight, b.clientHeight]; })()")
        assert height > view * 1.5 and height - top - view < 4, (top, height, view)
    page.evaluate("document.querySelector('.messages').dispatchEvent(new WheelEvent('wheel', { deltaY: -200 }))")
    page.evaluate("document.querySelector('.messages').scrollTop = 0")
    page.fill('.composer textarea', 'short one')
    page.keyboard.press('Enter')
    wait(lambda: len([m for m in api.get(f'{B}/chats/{chat}')['messages'] if m['role'] == 'assistant']) == 4)
    page.wait_for_timeout(500)
    assert page.evaluate("document.querySelector('.messages').scrollTop") < 50          # reading up there: left alone
    assert not page.errors, page.errors


def test_a_draft_stays_when_you_go_elsewhere_and_come_back(page, served):  # noqa: F811
    handle, api = served
    chat = api.post(B + '/chats', {'backend': 'fake'})['id']
    page.goto(handle.url + '/#/chat/' + chat)
    page.fill('.composer textarea', 'half written thought')
    page.click('.nav-item[data-view="todo"]')
    page.wait_for_selector('.todo-main')
    page.goto(handle.url + '/#/chat/' + chat)
    page.wait_for_selector('.composer textarea')
    wait(lambda: page.input_value('.composer textarea') == 'half written thought')
    page.press('.composer textarea', 'Enter')
    wait(lambda: any(m['content'] == 'half written thought' for m in api.get(f'{B}/chats/{chat}')['messages']))
    page.reload()
    page.wait_for_selector('.composer textarea')
    assert page.input_value('.composer textarea') == ''                                    # sent: the draft is gone


def test_the_message_box_reads_like_claudes(page, served):  # noqa: F811
    handle, api = served
    page.goto(handle.url + '/')
    page.wait_for_selector('.sidebar .brand')
    page.keyboard.press('Control+n')
    page.wait_for_selector('.chat .topbar h1 >> text=New chat')
    page.wait_for_selector('.composer-bar .composer-plus')
    left = page.locator('.composer-left > *:visible').evaluate_all('els => els.map(e => e.className)')
    assert 'composer-plus' in left[0] and any('brainstorm-toggle' in c for c in left)
    assert page.locator('.composer-right .model-pill:not(.effort-pill)').count() == 1 and page.locator('.composer-right .send-btn').count() == 1
    assert page.locator('.composer-bar .full-access').is_visible()        # 0.32.2: the paw is always in the bar
    page.click('.brainstorm-toggle')
    page.wait_for_selector('.brainstorm-toggle.on')
    page.fill('.composer textarea', 'plan it')
    page.keyboard.press('Enter')
    chats = wait(lambda: [c for c in api.get(B + '/chats')['chats'] if c.get('title') == 'plan it'])
    assert chats[0]['mode'] == 'brainstorm'
    page.click('.composer-bar .composer-plus')
    assert page.locator('.menu-item >> text=Attach files').count() == 1 and page.locator('.menu-item >> text=Full access').count() == 0   # 0.32.2: in the bar
    page.keyboard.press('Escape')
    assert not page.errors, page.errors


def test_files_open_beside_the_chat_as_tabs(page, served):  # noqa: F811
    handle, api = served
    chat = api.post(B + '/chats', {'backend': 'fake'})['id']
    page.goto(handle.url + '/#/chat/' + chat)
    page.fill('.composer textarea', 'make file a.md with # A')
    page.keyboard.press('Enter')
    page.wait_for_selector('.preview-tab.on >> text=a.md')
    page.fill('.composer textarea', 'make file b.py with print(1)')
    page.keyboard.press('Enter')
    page.wait_for_selector('.preview-tab.on >> text=b.py')
    assert page.locator('.preview-tab').count() == 2 and page.locator('.produced-preview').count() == 0
    page.click('.preview-tab-name >> text=a.md')
    page.wait_for_selector('.preview-tab.on >> text=a.md')
    page.click('.preview-tab.on .preview-tab-close')
    assert page.locator('.preview-tab').count() == 1


def test_quiet_confirmations_and_settings_that_closes(page, served):  # noqa: F811
    handle, api = served
    chat = api.post(B + '/chats', {'backend': 'fake'})['id']
    page.goto(handle.url + '/#/chat/' + chat)
    page.wait_for_selector('.composer textarea')
    shown = page.evaluate("""async () => { const ui = await import('/js/ui.js');
      ui.toast('Saved'); ui.toast('Copied'); ui.toast('New note: Idea'); ui.toast('2 tasks added'); ui.toast('Not saved: disk full', 'error');
      return [...document.querySelectorAll('#toasts .toast')].map((t) => t.textContent); }""")
    assert shown == ['2 tasks added', 'Not saved: disk full'], shown
    page.click('.settings-btn')
    page.wait_for_selector('.settings-nav')
    page.click('.settings-close')
    wait(lambda: page.evaluate('location.hash') == f'#/chat/{chat}')
    page.wait_for_selector('.composer textarea')
    page.keyboard.press('Control+,')
    page.wait_for_selector('.settings-nav')
    page.keyboard.press('Escape')
    wait(lambda: page.evaluate('location.hash') == f'#/chat/{chat}')


def test_projects_first_then_chats_and_a_project_page(page, served, tmp_path):  # noqa: F811
    handle, api = served
    folder = tmp_path / 'repo'
    folder.mkdir()
    page.goto(handle.url + '/')
    page.wait_for_selector('.sidebar .brand')
    page.click('.side-section >> button[aria-label="New project"]')
    page.fill('.dialog input[aria-label="Name"]', 'Mona app')
    page.fill('.dialog input[aria-label="Folder"]', str(folder))
    page.click('.dialog button >> text=Create')
    page.wait_for_selector('.project-composer textarea')
    project = next(p for p in api.get(B + '/projects')['projects'] if p['name'] == 'Mona app')
    assert project['folder'] == str(folder)
    heads = page.locator('.sidebar .side-section').all_inner_texts()
    assert heads.index('Projects') < heads.index('Chats')
    # 0.27.1: the project's message box is the chat's own: "+", brainstorming, agents, Chat · Code, the model, effort, Send
    bar = '.project-composer .composer-bar'
    for part in ('.composer-plus', '.brainstorm-toggle', '.composer-agents', '.mode-mini:not([hidden])',
                 '.model-pill:not(.effort-pill)', '.effort-pill', '.mic', '.send-btn'):
        assert page.locator(f'{bar} {part}').count() == 1, part
    page.click(f'{bar} .model-pill:not(.effort-pill)')
    page.wait_for_selector('.popover .picker-row[data-key="fake"]')
    page.click('.popover .picker-row[data-key="fake"]')
    page.fill('.project-composer textarea', 'hello project')
    page.keyboard.press('Enter')
    page.wait_for_selector('.msg.assistant .meta')
    chat = next(c for c in api.get(B + '/chats')['chats'] if c.get('project') == project['id'])
    assert chat['backend'] == 'fake' and page.evaluate('location.hash') == '#/chat/' + chat['id']
    page.wait_for_selector('.mode-mini:not([hidden])')                         # Chat · Code: the project has a folder
    page.click('.mode-mini button >> nth=1')
    page.wait_for_selector('.code-page .code-chat .composer textarea')
    page.wait_for_selector('.code-chat .msg.user >> text=hello project')       # the same chat beside the editor
    page.goto(handle.url + '/#/project/' + project['id'])
    page.wait_for_selector(f'.project-chat >> text={chat["title"]}')
    assert not page.errors, page.errors


def test_top_bar_buttons_with_names_are_never_squeezed_under_the_next(page, served):  # noqa: F811
    handle, api = served
    project = api.post(B + '/cad', {'title': 'test'})['project']
    page.set_viewport_size({'width': 1180, 'height': 800})
    page.goto(handle.url + '/#/cad/' + project)
    page.wait_for_selector('.doc-actions .btn >> text=Print…')
    boxes = page.locator('.topbar .doc-actions > .btn:visible').evaluate_all(
        'els => els.map((e) => { const r = e.getBoundingClientRect(); return [r.left, r.right, e.scrollWidth <= e.clientWidth + 1]; })')
    for (l1, r1, fits), (l2, _r2, _f) in zip(boxes, boxes[1:]):
        assert fits and r1 <= l2 + 0.5, boxes


def test_a_cad_part_is_deleted_from_its_list_and_from_its_file_menu(page, served):  # noqa: F811
    handle, api = served
    first = api.post(B + '/cad', {'title': 'first'})['project']
    second = api.post(B + '/cad', {'title': 'second'})['project']
    page.goto(handle.url + '/#/cad')
    page.wait_for_selector('.proj-card .proj-title >> text=first')
    page.locator('.proj-card').filter(has_text='first').first.locator('.proj-more').click()
    page.click('.menu-item >> text=Delete')
    page.click('.dialog button.danger')
    wait(lambda: first not in [p['project'] for p in api.get(B + '/cad').get('projects', [])])
    page.goto(handle.url + '/#/cad/' + second)
    page.click('.doc-actions .btn >> text=File')
    page.click('.menu-item >> text=Delete this part…')
    page.click('.dialog button.danger')
    wait(lambda: second not in [p['project'] for p in api.get(B + '/cad').get('projects', [])])
    wait(lambda: page.evaluate('location.hash') == '#/cad')
    assert not [e for e in page.errors if 'call' in e], page.errors
