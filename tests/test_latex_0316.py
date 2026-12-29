"""0.31.6: the LaTeX page — SyncTeX both ways (double-click), folders that open and close, build files hidden, a
visible selection, LaTeX in colours, completion like the online editors (snippets, \\end and \\item by themselves),
and spelling and grammar underlined with fixes."""
from __future__ import annotations

import io
import json
import shutil
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from engine_helpers import Api  # noqa: F401
from test_web_ui import served, _browser  # noqa: F401

B = '/api/v1/docs/latex'
HAS_TEX = bool(shutil.which('pdflatex') or shutil.which('latexmk'))

MAIN = r"""\documentclass{article}
\begin{document}
\section{Intro}
First paragraph line one.
Second sentence here.

\input{sections/sec}
\end{document}
"""
SEC = "Text from the section file whith a mistake.\n\n\\begin{itemize}\n  \\item An item.\n\\end{itemize}\n"


# ---------------------------------------------------------------- the plain text of LaTeX, and its mapping
def test_latex_becomes_plain_text_with_every_character_traced_back():
    from agent_hub.documents.grammar import plain, map_matches
    tex = (r'\section{Homemade evaporator}\label{sec:x}' '\n'
           r'In this manual, the term \emph{homemade} refers to Figure~\ref{fig:a} % a comment' '\n'
           r'with \$5 and $x^2$ math \cite{a,b}.' '\n'
           r'\begin{equation} E=mc^2 \end{equation}' '\n'
           r'\begin{itemize} \item Reduce the \textbf{temperatur} setpoint. \end{itemize}' '\n'
           r'See \href{http://x}{the site} -- done.')
    text, where = plain(tex)
    assert 'Homemade evaporator' in text and 'the term homemade refers to Figure 1' in text
    assert 'comment' not in text and 'mc^2' not in text and 'sec:x' not in text and 'http' not in text
    assert 'Reduce the temperatur setpoint.' in text and 'the site – done' in text
    o = text.index('temperatur')
    got = map_matches(tex, text, where, [{'offset': o, 'length': 10, 'message': 'Possible spelling mistake',
                                          'replacements': [{'value': 'temperature'}],
                                          'rule': {'id': 'MORFOLOGIK_RULE_EN_GB', 'issueType': 'misspelling'}},
                                         {'offset': text.index('X'), 'length': 1, 'message': 'x',
                                          'rule': {'id': 'SOME', 'issueType': 'grammar'}}])
    assert len(got) == 1                                       # the stand-in of the maths is never flagged
    m = got[0]
    assert tex[m['offset']:m['offset'] + m['length']] == 'temperatur'
    assert (m['kind'], m['replacements']) == ('spelling', ['temperature'])


class _Grammar(BaseHTTPRequestHandler):
    seen: list = []

    def do_POST(self):  # noqa: N802
        body = urllib.parse.parse_qs(self.rfile.read(int(self.headers['Content-Length'])).decode())
        text = body['text'][0]
        type(self).seen.append(text)
        matches = []
        if 'whith' in text:
            matches.append({'offset': text.index('whith'), 'length': 5, 'message': 'Possible spelling mistake found.',
                            'replacements': [{'value': 'with'}], 'rule': {'id': 'MORFOLOGIK_RULE_EN_GB', 'issueType': 'misspelling'}})
        if 'He go' in text:
            matches.append({'offset': text.index('He go'), 'length': 5, 'message': 'The verb does not agree.',
                            'replacements': [{'value': 'He goes'}], 'rule': {'id': 'HE_VERB_AGR', 'issueType': 'grammar'}})
        data = json.dumps({'language': {'code': 'en-GB', 'detectedLanguage': {'code': 'en-GB'}}, 'matches': matches}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


@pytest.fixture
def grammar_server():
    srv = ThreadingHTTPServer(('127.0.0.1', 0), _Grammar)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    _Grammar.seen = []
    yield f'http://127.0.0.1:{srv.server_address[1]}'
    srv.shutdown()


def test_the_check_route_maps_mistakes_to_the_latex(served, grammar_server):  # noqa: F811
    handle, api = served
    api.call('PATCH', '/api/v1/docs/settings', {'latex_grammar_server': grammar_server})
    tex = r'\section{Intro} He go home \textbf{whith} us.'
    r = api.post(B + '/check', {'text': tex})
    got = {tex[m['offset']:m['offset'] + m['length']]: m['kind'] for m in r['matches']}
    assert got == {'He go': 'grammar', 'whith': 'spelling'}
    assert '\\textbf' not in _Grammar.seen[-1]
    api.call('PATCH', '/api/v1/docs/settings', {'latex_grammar': False})
    assert api.post(B + '/check', {'text': tex}) == {'matches': [], 'off': True}


# ---------------------------------------------------------------- SyncTeX
def _project(api, tmp_path):
    made = api.post(B, {'name': 'Sync', 'template': ''})
    folder = Path(made.get('path') or made['project']['path'])
    (folder / 'main.tex').write_text(MAIN)
    (folder / 'sections').mkdir(exist_ok=True)
    (folder / 'sections' / 'sec.tex').write_text(SEC)
    (folder / 'figures').mkdir(exist_ok=True)
    (folder / 'figures' / 'a.txt').write_text('x')
    r = api.post(B + '/compile', {'path': str(folder), 'wait': 90})
    assert r.get('ok', True) is not False, r
    return folder


@pytest.mark.skipif(not HAS_TEX, reason='no LaTeX here')
def test_synctex_both_ways(served, tmp_path):  # noqa: F811
    handle, api = served
    folder = _project(api, tmp_path)
    q = urllib.parse.urlencode({'path': str(folder), 'file': 'sections/sec.tex', 'line': 4})
    boxes = api.get(f'{B}/synctex/forward?{q}')['boxes']
    assert boxes and boxes[0]['page'] == 1 and boxes[0]['w'] > 10
    b = boxes[0]
    q = urllib.parse.urlencode({'path': str(folder), 'page': 1, 'x': b['x'] + 30, 'y': b['y'] + b['h'] / 2})
    assert api.get(f'{B}/synctex/inverse?{q}') == {'file': 'sections/sec.tex', 'line': 4}
    from agent_hub.documents import synctex
    data = synctex.load(folder / '.spm_build' / 'main.synctex.gz', folder)
    line4 = synctex.forward(data, folder / 'main.tex', 4)[0]
    assert synctex.inverse(data, 1, line4['x'] + 15, line4['y'] + line4['h'] / 2)['line'] == 4
    q = urllib.parse.urlencode({'path': str(folder), 'file': '../../etc/passwd', 'line': 1})
    api.call('GET', f'{B}/synctex/forward?{q}', expect=400)


# ---------------------------------------------------------------- the page in a browser
@pytest.mark.skipif(not HAS_TEX, reason='no LaTeX here')
def test_the_latex_page_works_like_an_online_editor(served, tmp_path, grammar_server):  # noqa: F811
    handle, api = served
    api.call('PATCH', '/api/v1/docs/settings', {'latex_grammar_server': grammar_server})
    folder = _project(api, tmp_path)
    (folder / '.spm_build' / 'x.aux').write_text('')
    (folder / 'main.aux').write_text('')
    pw, browser = _browser()
    shots = tmp_path / 'shots'
    shots.mkdir()
    try:
        ctx = browser.new_context(viewport={'width': 1600, 'height': 900})
        ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}'); localStorage.setItem('mona-latex-project', {json.dumps(str(folder))})")
        page = ctx.new_page()
        page.set_default_timeout(30000)
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(handle.url + '/#/latex')
        page.wait_for_selector('.latex-pdf-pages .pdf-page canvas')
        # folders closed, build files hidden
        tree = page.locator('.doc-files')
        assert tree.locator('.doc-folder:has-text("sections")').count() == 1
        assert tree.locator('.doc-file:has-text("sec.tex")').count() == 0
        assert tree.locator('.doc-file:has-text("main.aux")').count() == 0
        tree.locator('.doc-folder:has-text("sections")').click()
        tree.locator('.doc-file:has-text("sec.tex")').click()
        page.screenshot(path=str(shots / 'tree.png'))
        page.wait_for_selector('.code-tab.active:has-text("sec.tex")')
        # colours
        assert page.locator('.ed-hl .t-tex-env-cmd').count() >= 2 and page.locator('.ed-hl .t-tex-env:has-text("itemize")').count() >= 1
        assert page.locator('.ed-hl .t-tex-item').count() >= 1
        # the selection lets the word show through
        bg = page.evaluate("() => getComputedStyle(document.querySelector('.ed-ta'), '::selection').backgroundColor")
        assert '/ 0.32' in bg or 'rgba' in bg, bg                # see-through
        # spelling: underlined, with the fix
        page.wait_for_selector('.ed-hl .gm-spelling', timeout=15000)
        assert page.locator('.ed-hl .gm-spelling').first.inner_text() == 'whith'
        page.screenshot(path=str(shots / 'grammar.png'))
        off = page.evaluate("() => document.querySelector('.ed-ta').value.indexOf('whith') + 2")
        page.evaluate(f"() => {{ const t = document.querySelector('.ed-ta'); t.focus(); t.setSelectionRange({off}, {off}); t.dispatchEvent(new MouseEvent('click', {{bubbles: true}})); }}")
        page.wait_for_selector('.gm-pop .gm-fix:has-text("with")')
        page.screenshot(path=str(shots / 'grammar-pop.png'))
        page.locator('.gm-pop .gm-fix:has-text("with")').dispatch_event('mousedown')
        assert 'whith' not in page.evaluate("() => document.querySelector('.ed-ta').value")
        # double-click a word: the PDF shows where it is
        line = page.locator('.ed-hl .l').nth(3)
        box = line.bounding_box()
        page.mouse.dblclick(box['x'] + 120, box['y'] + box['height'] / 2)
        page.wait_for_selector('.latex-pdf-pages .sync-mark')
        page.screenshot(path=str(shots / 'forward.png'))
        # double-click the PDF: the line in the .tex
        page.locator('.code-tab:has-text("main.tex")').click() if page.locator('.code-tab:has-text("main.tex")').count() else None
        mark = page.locator('.latex-pdf-pages .sync-mark').first.bounding_box()
        page.mouse.dblclick(mark['x'] + 30, mark['y'] + mark['height'] / 2)
        page.wait_for_selector('.code-tab.active:has-text("sec.tex")')
        page.wait_for_selector('.ed-hl .l.flash')
        assert page.evaluate("() => { const t = document.querySelector('.ed-ta'); return t.value.slice(0, t.selectionStart).split('\\n').length; }") == 4
        # completion: \beg → the whole itemize with its \end
        page.evaluate("() => { const t = document.querySelector('.ed-ta'); t.focus(); t.setSelectionRange(t.value.length, t.value.length); }")
        page.keyboard.press('Enter')
        page.keyboard.type('\\begi')
        try:
            page.wait_for_selector('.completions:not([hidden]) .completion', timeout=8000)
        except Exception:
            page.screenshot(path=str(shots / 'nocomplete.png'))
            print('STATE', page.evaluate("() => [document.activeElement && document.activeElement.className, document.querySelector('.ed-ta').value.slice(-40), !!document.querySelector('.completions')]"))
            raise
        page.screenshot(path=str(shots / 'complete.png'))
        assert 'begin{itemize}' in page.locator('.completions .completion').first.inner_text()
        page.keyboard.press('Tab')
        val = page.evaluate("() => document.querySelector('.ed-ta').value")
        assert val.rstrip().endswith('\\begin{itemize}\n  \\item \n\\end{itemize}'), val[-80:]
        page.keyboard.type('One')
        page.keyboard.press('Enter')
        page.keyboard.type('Two')
        val = page.evaluate("() => document.querySelector('.ed-ta').value")
        assert '\\item One\n  \\item Two\n\\end{itemize}' in val, val[-80:]
        # Enter after a \begin{…} typed by hand: its \end comes
        page.keyboard.press('End')
        page.evaluate("() => { const t = document.querySelector('.ed-ta'); t.setSelectionRange(t.value.length, t.value.length); }")
        page.keyboard.press('Enter')
        page.keyboard.type('\\begin{center')
        page.keyboard.press('Escape')
        page.evaluate("() => { const t = document.querySelector('.ed-ta'); const i = t.value.lastIndexOf('center') + 7; t.setSelectionRange(i, i); }")
        page.keyboard.press('Enter')
        val = page.evaluate("() => document.querySelector('.ed-ta').value")
        assert val.rstrip().endswith('\\begin{center}\n  \n\\end{center}'), val[-60:]
        assert not errors, errors
    finally:
        browser.close()
        pw.stop()
