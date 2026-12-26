"""0.28: Purrsuit — learning sessions inside Mona. A session is a chat in learn mode: the tutor's method and blocks in
its instructions, a lesson map, quizzes graded on the page, predictions, interactive curves with sliders, Manim
animations rendered by the engine (a failed one sent back to be fixed), a knowledge record kept as plain files, and
"Learn this" from any chat."""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

import pytest

from engine_helpers import Api, FakeAgent
from test_web_ui import served  # noqa: F401
from test_mona_027 import page  # noqa: F401

from agent_hub.learn import anim, blocks, record, tutor

ROOT = Path(__file__).resolve().parents[1]
B = '/api/v1'

MAP = {'goal': 'Understand damped oscillations', 'nodes': [
    {'id': 'n1', 'title': "Hooke's law", 'needs': []},
    {'id': 'n2', 'title': 'Equation of motion', 'needs': ['n1']},
    {'id': 'n3', 'title': 'Damping', 'needs': ['n2']}]}
PLOT = {'title': 'Damping', 'x': {'min': 0, 'max': 20, 'label': 't'}, 'y': {'min': -1.2, 'max': 1.2},
        'params': [{'name': 'g', 'label': 'damping', 'min': 0, 'max': 1, 'step': 0.01, 'value': 0.1}],
        'curves': [{'y': 'exp(-g*x)*cos(x)', 'label': 'x(t)'}, {'y': 'exp(-g*x)', 'label': 'envelope', 'dash': True}]}
SCENE = '''from manim import *
import numpy as np

class Grow(Scene):
    def construct(self):
        c = Circle(radius=0.5, color=YELLOW)
        self.add(c)
        self.play(c.animate.scale(3), run_time=1)
'''
BROKEN = SCENE.replace('Circle(radius=0.5', 'Circel(radius=0.5')


def reply_for(text: str) -> str:
    if 'could not be rendered' in text:
        return 'Corrected.\n<learn-anim>\n' + SCENE + '</learn-anim>'
    if 'I want to learn' in text:
        return ('First, what do you know already?\n<learn-quiz>' + json.dumps(
            {'node': '', 'question': 'What does a spring do when stretched?', 'choices': ['Nothing', 'Pulls back', 'Pushes further'],
             'answer': 1, 'why': 'It pulls against the stretch.'}) + '</learn-quiz>')
    if 'Quiz' in text or 'chose' in text:
        return ('Good. Here is the plan.\n<learn-map>' + json.dumps(MAP) + '</learn-map>\n<learn-step>{"node": "n1", "done": []}</learn-step>\n'
                'Move the slider:\n<learn-plot>' + json.dumps(PLOT) + '</learn-plot>\n'
                '<learn-record>{"ideas": [{"id": "k1", "text": "A spring pulls back against its stretch."}, '
                '{"id": "k2", "text": "The force of a spring is F = -kx."}], "links": [{"from": ["k1"], "to": "k2", "why": "measured proportionality"}]}</learn-record>')
    if 'animate' in text:
        return 'Watch:\n<learn-anim>\n' + BROKEN + '</learn-anim>'
    return 'Next step.\n<learn-step>{"node": "n2", "done": ["n1"]}</learn-step>'


class FakeTutor(FakeAgent):
    def prompt_messages(self, messages):
        self.pending = True
        self.prompts.append(messages)
        text = messages[-1]['content']
        out = reply_for(text)
        self.loop.call_later(20, lambda: self._say(out), owner=self)

    def _say(self, out):
        if not self.pending:
            return
        self.text.emit(out)
        self.usage.emit({'input_tokens': 5, 'output_tokens': 5, 'source': 'fake'})
        self.pending = False
        self.settled.emit()


@pytest.fixture
def tutor_api(served):  # noqa: F811
    handle, api = served
    handle.engine.backend_factories['fake'] = FakeTutor
    return handle, api


def done(api, cid):
    return api.wait(lambda: api.get(f'{B}/chats/{cid}')['run']['state'] in ('done', 'error'), timeout=15)


# ---------------------------------------------------------------- blocks and the record (no engine)
def test_blocks_are_read_from_a_reply_and_progress_comes_from_the_transcript():
    text = ('Plan:\n<learn-map>' + json.dumps(MAP) + '</learn-map>\nNow:\n<learn-step>{"node":"n2","done":["n1"]}</learn-step>'
            '\n<learn-plot>' + json.dumps(PLOT) + '</learn-plot>\n<learn-quiz>{bad json}</learn-quiz>\n<learn-anim>\n  from manim import *\n'
            '  class A(Scene):\n      def construct(self):\n          pass\n</learn-anim>')
    found = blocks.parse(text)
    assert [b['kind'] for b in found] == ['map', 'step', 'plot', 'quiz', 'anim']
    assert found[3]['error'].startswith('not valid JSON')
    assert found[4]['code'].startswith('from manim import *')            # indentation of the example is removed
    assert anim.check(found[4]['code']) == 'A'
    assert blocks.check_plot(PLOT) == [] and blocks.check_plot({'curves': []})
    assert 'learn-map' not in blocks.strip_for_summary(text)
    msgs = [{'role': 'assistant', 'content': text},
            {'role': 'user', 'content': 'B', 'learn': {'node': 'n2', 'correct': True}}]
    p = blocks.progress(msgs)
    assert p['map']['goal'] == MAP['goal'] and p['current'] == 'n2' and p['done'] == ['n1', 'n2'] and p['phase'] == 'teach'
    assert blocks.progress([])['phase'] == 'probe'


def test_the_knowledge_record_keeps_ideas_and_reasoning_as_plain_files(tmp_path):
    r = record.Record(tmp_path)
    got = r.add({'ideas': [{'id': 'k1', 'text': 'Energy is conserved without friction.'}, {'id': 'k2', 'text': 'Kinetic energy is mv^2/2.'}],
                 'links': [{'from': ['k1', 'k2'], 'to': 'k2'}, {'from': ['k1'], 'to': 'k2', 'why': 'w'}]}, 's1', 'Energy')
    assert got == {'ideas': 2, 'links': 1}
    again = r.add({'ideas': [{'id': 'x', 'text': 'energy is conserved without friction'}]}, 's2')       # same sentence
    assert again['ideas'] == 0 and r.count() == 2
    lines = (tmp_path / 'learn' / 'ideas.jsonl').read_text().splitlines()
    assert all(json.loads(x)['session'] == 's1' for x in lines)
    k2 = record.Record.global_id('s1', 'k2')
    r.add({'ideas': [{'id': 'k3', 'text': 'Potential energy of a spring is kx^2/2.'}], 'links': [{'from': ['k2'], 'to': 'k3'}]}, 's1')
    assert any(ln['from'] == [k2] for ln in r.graph()['links'])          # an idea of an earlier turn, by its own id
    assert [d['text'] for d in r.relevant('spring potential energy', 'other')][0].startswith('Potential')
    new = r.edit(k2, 'Kinetic energy is m v^2 / 2.')
    assert any(ln['to'] == new['id'] or new['id'] in ln['from'] for ln in r.graph()['links'])
    assert r.forget(new['id']) and r.count() == 2
    assert not any(new['id'] in ln['from'] or ln['to'] == new['id'] for ln in r.graph()['links'])


def test_only_a_scene_may_run():
    assert anim.check(SCENE) == 'Grow'
    for bad, why in (('import os\n' + SCENE, 'import of os'), (SCENE + '\nopen("/etc/passwd")', 'open'),
                     (SCENE + '\nx = ().__class__', '__class__'), ('from subprocess import run\n' + SCENE, 'subprocess'),
                     ('x = 1', 'no scene'), (SCENE + '\nnp.load("a")', '.load'), ('def (', 'syntax')):
        with pytest.raises(anim.AnimError) as e:
            anim.check(bad)
        assert why in str(e.value), bad
    assert 'scene.py' in anim.explain('Traceback\n  File "scene.py", line 6\nNameError: name \'Circel\' is not defined')


def test_the_tutor_is_told_the_method_the_blocks_and_what_is_known():
    text = tutor.instructions({'learn': {}}, [{'id': 'iabc', 'text': 'F = -kx'}], {'available': True, 'latex': False})
    for word in ('<learn-map>', '<learn-quiz>', '<learn-predict>', '<learn-plot>', '<learn-anim>', '<learn-record>',
                 'smallest hint', 'one step', '[iabc] F = -kx', 'never MathTex'):
        assert word in text, word
    assert 'This session is practice' in tutor.instructions({'learn': {'phase': 'practice'}}, [], {'available': False})
    assert 'Manim is not installed' in tutor.instructions({}, [], {'available': False})


# ---------------------------------------------------------------- sessions in the engine
def test_a_session_runs_with_the_method_keeps_the_record_and_learn_this_starts_from_a_chat(tutor_api):
    handle, api = tutor_api
    s = api.post(f'{B}/learn/start', {'topic': 'damped oscillators', 'backend': 'fake'})
    assert s['mode'] == 'learn'
    done(api, s['id'])
    chat = api.get(f"{B}/chats/{s['id']}")
    assert chat['messages'][0]['display'] == 'damped oscillators'
    assert '<learn-quiz>' in chat['messages'][-1]['content']
    first = handle.engine.runs[s['id']].backend.prompts[0][0]['content']
    assert 'Purrsuit: you are a tutor' in first                          # the method, for this model too
    # a quiz answer: kept with the message, so the lesson map knows what was mastered
    api.post(f"{B}/chats/{s['id']}/send", {'text': 'Quiz: I chose “Pulls back” (right).', 'learn': {'node': 'n1', 'correct': True}})
    done(api, s['id'])
    chat = api.get(f"{B}/chats/{s['id']}")
    assert chat['messages'][-2]['learn'] == {'node': 'n1', 'correct': True, 'kind': 'quiz'}
    g = api.get(f'{B}/learn/record')
    assert {d['text'] for d in g['ideas']} == {'A spring pulls back against its stretch.', 'The force of a spring is F = -kx.'}
    ov = api.get(f'{B}/learn')
    row = next(x for x in ov['sessions'] if x['id'] == s['id'])
    assert row['goal'] == MAP['goal'] and row['total'] == 3 and row['done'] == 1 and ov['ideas'] == 2
    # the next turn is told what is already established
    api.post(f"{B}/chats/{s['id']}/send", {'text': 'go on'})
    done(api, s['id'])
    last = handle.engine.runs[s['id']].backend.prompts[-1][0]['content']
    assert 'Already established' in last and 'F = -kx' in last
    # Learn this: from a normal chat, with its context
    c = api.post(f'{B}/chats', {'backend': 'fake', 'title': 'Spring question'})
    handle.engine.backend_factories['fake'] = FakeAgent
    api.post(f"{B}/chats/{c['id']}/send", {'text': 'Why does a spring oscillate?'})
    done(api, c['id'])
    handle.engine.backend_factories['fake'] = FakeTutor
    learn = api.post(f'{B}/learn/start', {'from': c['id']})
    done(api, learn['id'])
    got = api.get(f"{B}/chats/{learn['id']}")
    assert got['mode'] == 'learn' and got['learn']['from'] == c['id'] and got['title'].startswith('Learn: ')
    assert 'Why does a spring oscillate?' in got['messages'][0]['content']
    assert learn['id'] in api.get(f"{B}/chats/{c['id']}")['links']['learn']
    # practice: a new session on what was established
    pr = api.post(f'{B}/learn/start', {'practice': s['id']})
    assert pr['learn'] == {'phase': 'practice', 'of': s['id']}
    assert 'F = -kx' in api.get(f"{B}/chats/{pr['id']}")['messages'][0]['content']


def test_a_failed_animation_goes_back_to_the_tutor_who_fixes_it(tutor_api, monkeypatch):
    handle, api = tutor_api
    rendered = []

    def fake_render(self, aid, scene, quality):                       # no Manim needed for this test
        code = (self.folder(aid) / 'scene.py').read_text()
        rendered.append(scene)
        if 'Circel' in code:
            self._finish(aid, 'failed', error="File \"scene.py\", line 6\nNameError: name 'Circel' is not defined")
        else:
            (self.folder(aid) / 'out.mp4').write_bytes(b'\0\0\0\x18ftypmp42')
            self._finish(aid, 'ready')
    monkeypatch.setattr(anim.Animator, '_render', fake_render)
    monkeypatch.setattr(anim.Animator, 'python', lambda self, fresh=False: sys.executable)
    s = api.post(f'{B}/learn/start', {'topic': 'circles', 'backend': 'fake'})
    done(api, s['id'])
    api.post(f"{B}/chats/{s['id']}/send", {'text': 'animate it'})
    api.wait(lambda: len(api.get(f"{B}/chats/{s['id']}")['messages']) >= 6 and
             api.get(f"{B}/chats/{s['id']}")['run']['state'] == 'done', timeout=15)
    msgs = api.get(f"{B}/chats/{s['id']}")['messages']
    fix = next(m for m in msgs if m.get('kind') == 'learn_fix')
    assert 'Circel' in fix['content']
    good = blocks.parse(msgs[-1]['content'])[0]['code']
    st = api.wait(lambda: (lambda x: x if x['state'] == 'ready' else None)(api.post(f'{B}/learn/anim', {'code': good})))
    assert api.get(f"{B}/learn/anim/{st['id']}/video").startswith(b'\0\0\0\x18ftyp')
    assert sum(1 for m in msgs if m.get('kind') == 'learn_fix') == 1


def _conf():
    import os
    return {'manim_python': os.environ.get('MANIM_PYTHON', '')}


@pytest.mark.skipif(not anim.Animator(Path('/tmp/none'), lambda *a, **k: None, _conf).python(), reason='Manim is not installed here')
def test_manim_renders_a_real_scene(tmp_path):
    events = []
    a = anim.Animator(tmp_path, lambda kind, **d: events.append((kind, d)), _conf)
    got = []
    a.request(SCENE, 'low', got.append)
    end = time.time() + 180
    while not got and time.time() < end:
        time.sleep(0.2)
    assert got and got[0]['state'] == 'ready', got
    assert a.video(got[0]['id'])[4:8] == b'ftyp'
    assert ('learn.anim', {'id': got[0]['id'], 'state': 'rendering', 'error': '', 'scene': 'Grow'}) in events


def test_the_docker_image_can_render_animations():
    text = (ROOT / 'packaging' / 'docker-compose.yml').read_text(encoding='utf8')
    assert '/opt/mona-manim' in text and 'libpango1.0-dev' in text and 'dvisvgm' in text


# ---------------------------------------------------------------- the page
def test_formulas_of_the_curves_are_read_by_our_own_parser(page, served):  # noqa: F811
    handle, api = served
    page.goto(handle.url + '/')
    page.wait_for_selector('.sidebar .brand')
    got = page.evaluate("""async () => { const m = await import('/js/mathexpr.js');
      const f = (s, v, names = ['x', 'a']) => { try { return m.compile(s, names)(v); } catch (e) { return 'E: ' + e.message; } };
      return { pow: f('-x^2', { x: 3 }), implicit: f('2x + 3(x+1)', { x: 1 }), fn: f('a*sin(pi/2*x)', { x: 1, a: 2 }), right: f('2^3^2', {}),
        unknown: f('y*2', { x: 1 }), js: f('alert(1)', {}), dot: f('x.constructor', { x: 1 }), bare: f('sin*x', { x: 1 }),
        log: f('log(e) + log10(100) + sqrt(16) + abs(-1) + mod(-1, 3)', {}) }; }""")
    assert got['pow'] == -9 and got['implicit'] == 8 and abs(got['fn'] - 2) < 1e-12 and got['right'] == 512
    assert got['log'] == 1 + 2 + 4 + 1 + 2
    assert got['unknown'].startswith('E: unknown name') and got['js'].startswith('E:') and got['dot'].startswith('E:') and got['bare'].startswith('E:')


def test_a_lesson_from_the_purrsuit_page_with_quiz_map_and_sliders(page, tutor_api):  # noqa: F811
    handle, api = tutor_api
    page.set_viewport_size({'width': 1400, 'height': 900})
    page.goto(handle.url + '/#/learn')
    page.wait_for_selector('.learn-hero >> text=What do you want to understand?')
    page.fill('.learn-ask-box textarea', 'damped oscillators')
    page.keyboard.press('Enter')
    page.wait_for_selector('.learn-quiz >> text=What does a spring do when stretched?')
    assert '#/learn/' in page.url
    sid = page.url.split('#/learn/')[1]
    chat = api.get(f'{B}/chats/{sid}')
    assert chat['mode'] == 'learn' and 'with your method' in chat['messages'][0]['prompt']
    page.click('.learn-choice >> text=Pulls back')
    page.wait_for_selector('.learn-why >> text=Right.')
    page.wait_for_selector('.learn-side .learn-map .learn-node.current >> text=Hooke')          # the map arrived beside the lesson
    assert page.locator('.learn-side .learn-map .learn-node').count() == 3
    page.wait_for_selector('.learn-plot canvas')
    page.wait_for_selector('.learn-record >> text=Kept in your knowledge: 2 ideas')
    msgs = api.get(f'{B}/chats/{sid}')['messages']
    assert msgs[2]['learn'] == {'node': '', 'correct': True, 'kind': 'quiz', 'block': 0, 'choice': 1}
    # the slider changes the curve; the value shows; Ask Mona puts the values in the message box
    before = page.evaluate("document.querySelector('.learn-plot canvas').toDataURL()")
    page.locator('.learn-slider input[type=range]').first.fill('0.8')
    assert page.locator('.learn-val').first.inner_text() == '0.8'
    assert page.evaluate("document.querySelector('.learn-plot canvas').toDataURL()") != before
    page.click('button:has-text("Ask Mona about this")')
    assert 'damping = 0.8' in page.input_value('.learn-chat .composer textarea')
    # an answered quiz stays answered after reloading
    page.reload()
    page.wait_for_selector('.learn-choice.right.chosen')
    assert page.locator('.learn-choice:not([disabled])').count() == 0
    # the lesson is on the start screen, not in the sidebar's chats
    page.goto(handle.url + '/#/learn')
    page.wait_for_selector('.proj-card >> text=damped oscillators')
    page.wait_for_selector('.proj-card >> text=0 of 3 mastered')
    assert page.locator('.sidebar .chat-item >> text=damped oscillators').count() == 0
    page.click('.poster-choice >> text=Your knowledge')
    page.wait_for_selector('.learn-idea >> text=The force of a spring is F')
    page.click('.learn-idea >> text=The force of a spring is F')
    page.wait_for_selector('.learn-detail >> text=Rests on')
    assert page.locator('.learn-graph circle.kn').count() == 2
    assert not page.errors, page.errors


def test_learn_this_in_a_chat_opens_purrsuit_on_its_subject(page, tutor_api):  # noqa: F811
    handle, api = tutor_api
    handle.engine.backend_factories['fake'] = FakeAgent
    c = api.post(f'{B}/chats', {'backend': 'fake', 'title': 'Fourier question'})
    api.post(f"{B}/chats/{c['id']}/send", {'text': 'What is a Fourier series?'})
    done(api, c['id'])
    handle.engine.backend_factories['fake'] = FakeTutor
    page.goto(handle.url + f"/#/chat/{c['id']}")
    page.wait_for_selector('.topbar .learn-this')
    page.click('.topbar .learn-this')
    page.wait_for_selector('.learn-quiz')
    sid = page.url.split('#/learn/')[1]
    got = api.get(f'{B}/chats/{sid}')
    assert got['learn']['from'] == c['id'] and 'What is a Fourier series?' in got['messages'][0]['content']
    page.wait_for_selector('.learn-side >> text=The chat this came from')
    assert not page.errors, page.errors


def test_the_lesson_fits_a_phone(page, tutor_api):  # noqa: F811
    handle, api = tutor_api
    s = api.post(f'{B}/learn/start', {'topic': 'springs', 'backend': 'fake'})
    done(api, s['id'])
    api.post(f"{B}/chats/{s['id']}/send", {'text': 'Quiz: I chose B', 'learn': {'node': '', 'correct': True, 'block': 0, 'choice': 1}})
    done(api, s['id'])
    page.set_viewport_size({'width': 390, 'height': 844})
    page.goto(handle.url + f"/#/learn/{s['id']}")
    page.wait_for_selector('.learn-plot canvas')
    assert page.locator('.learn-side').is_hidden()                       # the map is one tap away
    page.click('.learn-page .topbar button[title="Lesson map"]')
    page.wait_for_selector('.learn-side .learn-map .learn-node')
    page.click('.learn-side button[title="Close"]')
    width = page.evaluate("document.querySelector('.learn-plot').getBoundingClientRect().width")
    assert width <= 390
    assert page.evaluate('document.scrollingElement.scrollWidth') <= 391
    assert not page.errors, page.errors


def test_manim_is_installed_by_itself_from_the_release_parts(tmp_path, monkeypatch):
    """After an Update, Mona gets the release's ready-made pycairo and manimpango for her Python (checked against
    SHA256SUMS.txt) so that nothing is compiled and nothing has to be run by hand."""
    import hashlib
    import platform
    tag = f'cp{sys.version_info.major}{sys.version_info.minor}'
    m = platform.machine()
    files = {f'pycairo-1.29.2-{tag}-{tag}-manylinux_2_35_{m}.whl': b'cairo', f'manimpango-0.7.1-{tag}-{tag}-manylinux_2_35_{m}.whl': b'pango',
             f'pycairo-1.29.2-cp39-cp39-manylinux_2_35_{m}.whl': b'other', 'agent_hub-0.28.0-py3-none-any.whl': b'mona'}
    sums = ''.join(f'{hashlib.sha256(v).hexdigest()}  {k}\n' for k, v in files.items())
    served = dict(files, **{'SHA256SUMS.txt': sums.encode()})
    from agent_hub import updates
    monkeypatch.setattr(updates, '_get', lambda url, timeout=20.0: served[url.rsplit('/', 1)[-1]])
    a = anim.Animator(tmp_path, lambda *a, **k: None)
    got = sorted(p.name for p in a.ready_made(tmp_path / 'w', 'https://example.invalid/'))
    assert got == sorted(n for n in files if f'-{tag}-' in n and n[:3] in ('pyc', 'man'))
    served[got[0]] = b'tampered'
    with pytest.raises(RuntimeError, match='checksum'):
        a.ready_made(tmp_path / 'w2', 'https://example.invalid/')
    # once per version: an engine start does not try again after a failed try (Settings can)
    from agent_hub import __version__
    monkeypatch.delenv('MONA_NO_MANIM_INSTALL', raising=False)
    (tmp_path / 'learn').mkdir(exist_ok=True)
    (tmp_path / 'learn' / 'manim-install.json').write_text(json.dumps({'version': __version__, 'ok': False}))
    monkeypatch.setattr(anim.Animator, 'python', lambda self, fresh=False: '')
    tried = []
    monkeypatch.setattr(anim.Animator, 'install', lambda self, auto=False: tried.append(auto))
    a.auto_install(delay=0)
    time.sleep(0.3)
    assert tried == []
    (tmp_path / 'learn' / 'manim-install.json').unlink()
    a.auto_install(delay=0)
    end = time.time() + 5
    while not tried and time.time() < end:
        time.sleep(0.05)
    assert tried == [True]


def test_the_release_builds_manims_parts_and_ships_them():
    text = (ROOT / '.github' / 'workflows' / 'release.yml').read_text(encoding='utf8')
    assert 'manim-wheels:' in text and 'auditwheel repair' in text and "needs: [decide, manim-wheels]" in text
    assert 'cp manim-wheels/*.whl dist/' in text and 'privacy_scan.py dist/agent_hub-*.whl' in text
