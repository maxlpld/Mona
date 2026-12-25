"""0.27.2: chats of a project only on its page; several terminals, up to three side by side; each computer reached with
ssh in its own colour; Mona reads and names the terminals and asks before typing in one; ssh in the Docker image."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest

from engine_helpers import Api
from test_web_ui import served  # noqa: F401
from test_mona_027 import page, wait  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
B = '/api/v1'
linux = pytest.mark.skipif(not sys.platform.startswith('linux'), reason='terminals run where Mona runs on Linux')


def test_the_docker_image_has_an_ssh_client():
    text = (ROOT / 'packaging' / 'docker-compose.yml').read_text(encoding='utf8')
    assert 'openssh-client' in text


def test_the_sidebar_lists_only_chats_outside_projects(page, served):  # noqa: F811
    handle, api = served
    pid = api.post(B + '/projects', {'name': 'Mirror'})['id']
    api.post(B + '/chats', {'backend': 'fake', 'project': pid, 'title': 'inside the project'})
    api.post(B + '/chats', {'backend': 'fake', 'title': 'on its own'})
    page.goto(handle.url + '/')
    page.wait_for_selector('.sidebar .chat-item >> text=on its own')
    assert page.locator('.sidebar .chat-item >> text=inside the project').count() == 0
    page.fill('.sidebar input[placeholder="Search chats"]', 'inside')                 # a search still finds it
    page.wait_for_selector('.sidebar .chat-item >> text=inside the project')
    page.fill('.sidebar input[placeholder="Search chats"]', '')
    page.click(f'.project-item[data-project="{pid}"]')
    page.wait_for_selector('.project-chat >> text=inside the project')


def test_prompts_tell_the_computer_and_each_one_keeps_its_colour(page, served):  # noqa: F811
    handle, api = served
    page.goto(handle.url + '/')
    page.wait_for_selector('.sidebar .brand')
    got = page.evaluate("""async () => { const t = await import('/js/terminalpane.js'); localStorage.removeItem('mona-term-hosts');
      const p = (s) => JSON.stringify(t.promptHost(s));
      return { colored: p('\\x1b]0;max@selene: ~\\x07\\x1b[01;32mmax@selene\\x1b[00m:\\x1b[01;34m~\\x1b[00m$ '), bracket: p('ls\\n[max@gaia Downloads]$ '),
        typing: p('max@selene:~$ ls -la'), password: p("max@selene's password: "),
        home: t.hostColor('gaia', ['gaia']), a: t.hostColor('selene', ['gaia']), b: t.hostColor('pi', ['gaia']), again: t.hostColor('selene', ['gaia']) }; }""")
    assert got['colored'] == '{"user":"max","host":"selene"}' and got['bracket'] == '{"user":"max","host":"gaia"}'
    assert got['typing'] == 'null' and got['password'] == 'null'
    assert got['home'] == '' and got['a'] and got['b'] and got['a'] != got['b'] and got['again'] == got['a']


@linux
def test_three_terminals_side_by_side_each_coloured_by_its_computer(page, served):  # noqa: F811
    handle, api = served
    chat = api.post(B + '/chats', {'backend': 'fake'})['id']
    page.set_viewport_size({'width': 1500, 'height': 900})
    page.goto(handle.url + '/#/chat/' + chat)
    page.click('.desk-quick .btn >> text=Terminal')
    page.wait_for_selector('.desk-below .xterm')
    for host in ('selene', 'gaia'):
        page.click('.desk-below .desk-new-term')
        wait(lambda: page.locator('.desk-below .xterm').count() >= 1 and len(api.get(f'{B}/chats/{chat}')['desk']['tabs']) == (2 if host == 'selene' else 3))
        page.wait_for_timeout(700)
        page.keyboard.type(f"export PS1='max@{host}:~$ '")
        page.keyboard.press('Enter')
        page.wait_for_selector(f'.desk-tab >> text=max@{host}')
    page.click('.desk-below .desk-split')
    assert page.locator('.menu-item >> text=4 side by side').count() == 0                     # never more than three
    page.click('.menu-item >> text=3 side by side')
    wait(lambda: page.locator('.desk-below .desk-stage.split > .term-pane:visible').count() == 3)
    remote = page.locator('.desk-below .term-pane.remote')
    assert remote.count() == 2
    colors = remote.evaluate_all("els => els.map((e) => getComputedStyle(e).getPropertyValue('--term-host').trim())")
    assert len(set(colors)) == 2 and all(colors)
    assert page.locator('.desk-below .term-pane:not(.remote)').count() == 1                    # where Mona runs: plain
    assert page.locator('.desk-tab.remote').count() == 2
    titles = [t['title'] for t in api.get(f'{B}/chats/{chat}')['desk']['tabs']]
    assert 'max@selene' in titles and 'max@gaia' in titles
    page.set_viewport_size({'width': 390, 'height': 800})                                      # a phone: one at a time
    wait(lambda: page.locator('.term-pane:visible').count() == 1)
    assert not page.errors, page.errors


@linux
def test_mona_reads_a_terminal_by_its_name_and_asks_before_typing(served, tmp_path):  # noqa: F811
    handle, api = served
    chat = api.post(B + '/chats', {'backend': 'fake'})['id']
    desk = handle.engine.desk
    a = desk.terminals.open(str(tmp_path))
    b = desk.terminals.open(str(tmp_path))
    api.call('PUT', f'{B}/chats/{chat}/desk', {'tabs': [{'id': 'x1', 'kind': 'terminal', 'ref': a.id, 'title': 'agenthub@box'},
                                                          {'id': 'x2', 'kind': 'terminal', 'ref': b.id, 'title': 'max@selene'}], 'active': 'x2', 'open': True})
    b.write('echo from-selene\n')
    time.sleep(0.8)
    c = handle.engine.store.get_chat(chat)
    out = desk.do_terminal_read(c, {'terminal': 'max@selene'})[0]['text']
    assert 'Terminal “max@selene”' in out and 'from-selene' in out and '“agenthub@box”' in out
    asked = []
    desk._ask = lambda chat, key, title, detail, note='', tool_input=None: asked.append(tool_input)
    desk.do_terminal_run(c, {'command': 'echo hi', 'terminal': 'max@selene', 'wait': 2})
    assert asked and asked[0]['command'] == 'echo hi' and '“max@selene”' in asked[0]['description'] and 'another computer' in asked[0]['description']
    from agent_hub import desk_tools
    names = {t['name']: t for t in desk_tools.TOOLS}
    assert 'user@computer' in names['terminal_read']['description'] and 'asked first' in names['terminal_run']['description']
