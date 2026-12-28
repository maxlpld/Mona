"""0.23.2: the workspace (a hidden panel never squeezes the page to nothing, headers never draw buttons over each
other, the LaTeX live PDF), phones and tablets in both orientations and when turned, the document fonts that come
with Mona, and LaTeX compilations that always end."""
from __future__ import annotations

import itertools
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

from engine_helpers import Api, install_fake

ROOT = Path(__file__).resolve().parents[1]
BUNDLED = ROOT / 'src' / 'agent_hub' / 'resources' / 'fonts'
PHONE_LAND = '(max-height: 500px) and (orientation: landscape) and (max-width: 1000px)'


@pytest.fixture
def hub(tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    (tmp_path / 'home').mkdir()
    from agent_hub.engine.runner import start
    handle = start(tmp_path / 'data', detect=False, ticker=False)
    install_fake(handle.engine)
    api = Api(handle.url, handle.token())
    api.call('PUT', '/api/v1/settings', {'first_run_done': True, 'mode': 'local'})
    yield handle, api
    handle.stop()


def _browser():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip('playwright is not installed')
    pw = sync_playwright().start()
    try:
        browser = pw.chromium.launch()
    except Exception as exc:
        pw.stop()
        pytest.skip(f'Chromium for Playwright is not available: {str(exc).splitlines()[0]}')
    return pw, browser


def _context(browser, api, deck=None, **kw):
    ctx = browser.new_context(**kw)
    ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
    if deck:
        ctx.add_init_script(f"localStorage.setItem('mona-slides-deck', {json.dumps(deck)})")
    return ctx


def _width(page, sel):
    box = page.locator(sel).first.bounding_box()
    return box['width'] if box else 0


def _overlaps(page, bar):
    return page.evaluate("""(sel) => {
      const out = [];
      for (const b of document.querySelectorAll(sel)) {
        const bs = [...b.querySelectorAll('.btn')].filter((e) => { const r = e.getBoundingClientRect(); return r.width > 2 && getComputedStyle(e).display !== 'none'; });
        for (let i = 0; i < bs.length; i++) for (let j = i + 1; j < bs.length; j++) {
          if (bs[i].contains(bs[j]) || bs[j].contains(bs[i])) continue;
          const a = bs[i].getBoundingClientRect(), c = bs[j].getBoundingClientRect();
          if (Math.min(a.right, c.right) - Math.max(a.left, c.left) > 3 && Math.min(a.bottom, c.bottom) - Math.max(a.top, c.top) > 3)
            out.push((bs[i].title || bs[i].innerText) + ' × ' + (bs[j].title || bs[j].innerText)); } }
      return out; }""", bar)


def _new_latex(page, url):
    page.goto(url + '/#/latex')                       # 0.24: LaTeX has its own page again
    page.click('.home-choice:has-text("New project")')
    page.fill('.overlay input[type=text]', 'Paper')
    page.click('.overlay button:has-text("Create")')
    page.wait_for_selector('.ed-ta')


# ======================================================================= the workspace
def test_a_hidden_panel_never_squeezes_the_page_to_nothing(hub):
    """The window of the bug report (about 1290 × 720): with the slide list, the files or the PDF hidden, the page in
    the middle kept a width of 0 (it fell into the hidden panel's column)."""
    handle, api = hub
    deck = api.post('/api/v1/docs/slides', {'name': 'Talk', 'template': '(none)', 'size': '16:9'})
    pw, browser = _browser()
    errors = []
    try:
        ctx = _context(browser, api, deck['path'], viewport={'width': 1288, 'height': 724})
        page = ctx.new_page()
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(handle.url + '/#/slides')
        page.wait_for_selector('.slide-stage .slide-page')
        for thumbs, props in itertools.product([True, False], repeat=2):
            for name, want in (('Slides', thumbs), ('Properties', props)):
                btn = page.locator(f'.doc-actions button[aria-label="{name}"]').first
                if ('active' in (btn.get_attribute('class') or '')) != want:
                    btn.click()
            page.wait_for_timeout(300)
            assert _width(page, '.slide-center') > 400, (thumbs, props)
            assert _width(page, '.slide-stage .slide-page') > 300, (thumbs, props)
            assert _overlaps(page, '.topbar, .doc-ribbon') == []
        _new_latex(page, handle.url)
        for side, pdf in itertools.product([True, False], repeat=2):
            for name, want in (('Files', side), ('PDF', pdf)):
                btn = page.locator(f'.latex-page .topbar button[aria-label="{name}"]').first
                if ('active' in (btn.get_attribute('class') or '')) != want:
                    btn.click()
            page.wait_for_timeout(300)
            assert _width(page, '.doc-main > .code-center') > 300, (side, pdf)
            assert (_width(page, '.doc-pdf') > 300) == pdf, (side, pdf)
            assert _overlaps(page, '.topbar') == [], (side, pdf)
        assert errors == []
    finally:
        browser.close()
        pw.stop()


def test_the_live_pdf_is_shown_again_after_the_update(hub):
    """A stored layout from before 0.23.2 with the files and the PDF hidden: both come back once."""
    handle, api = hub
    import shutil
    pw, browser = _browser()
    try:
        ctx = _context(browser, api, viewport={'width': 1288, 'height': 724})
        ctx.add_init_script("""if (!sessionStorage.getItem('seeded')) { sessionStorage.setItem('seeded', '1');
          localStorage.setItem('mona-latex-sizes', JSON.stringify({side: 230, pdf: 560, chat: 360, sideOpen: false, pdfOpen: false, chatOpen: false}));
          localStorage.setItem('mona-slides-sizes', JSON.stringify({thumbsOpen: false, propsOpen: false, chatOpen: false})); }""")
        page = ctx.new_page()
        _new_latex(page, handle.url)
        assert page.locator('.doc-main.no-side, .doc-main.no-pdf').count() == 0
        assert _width(page, '.doc-pdf') > 300
        if shutil.which('latexmk') or shutil.which('pdflatex'):
            page.wait_for_selector('.latex-pdf-pages .pdf-page canvas', timeout=120000)          # compiled by itself: the live PDF
        sizes = json.loads(page.evaluate("localStorage.getItem('mona-latex-sizes')"))
        assert sizes['layout'] == 2 and sizes['pdfOpen'] is True
        page.click('.latex-page .topbar button[aria-label="PDF"]')                  # hidden by choice: it stays hidden
        page.reload()
        page.wait_for_selector('.ed-ta')
        assert page.locator('.doc-main.no-pdf').count() == 1
    finally:
        browser.close()
        pw.stop()


# ======================================================================= phones and tablets
DEVICES = {'iPhone upright': (390, 844), 'iPhone sideways': (844, 390), 'iPad upright': (820, 1180),
           'iPad sideways': (1180, 820)}


def test_every_page_fits_phones_and_tablets_in_both_orientations(hub):
    handle, api = hub
    deck = api.post('/api/v1/docs/slides', {'name': 'Talk', 'template': '(none)', 'size': '16:9'})
    api.post('/api/v1/notes', {'title': 'A note', 'body': 'word ' * 200, 'kind': 'md'})
    pw, browser = _browser()
    problems, errors = [], []
    try:
        for device, (w, h) in DEVICES.items():
            ctx = _context(browser, api, deck['path'], viewport={'width': w, 'height': h}, is_mobile=True, has_touch=True)
            page = ctx.new_page()
            page.on('pageerror', lambda e, d=device: errors.append(f'{d}: {e}'))
            for route in ('chat', 'calendar', 'todo', 'notes', 'mail', 'paper', 'code', 'slides', 'poster', 'settings'):
                page.goto(handle.url + '/#/' + route)
                page.wait_for_load_state('networkidle')
                if route == 'slides':
                    page.wait_for_selector('.slide-stage .slide-page')
                for size in ((w, h), (h, w), (w, h)):                      # turned while open, and back
                    page.set_viewport_size({'width': size[0], 'height': size[1]})
                    page.wait_for_timeout(250)
                    extra = page.evaluate('document.documentElement.scrollWidth - innerWidth')
                    if extra > 1:
                        problems.append(f'{device} {route} {size}: {extra}px wider than the screen')
                    if _overlaps(page, '.topbar, .doc-ribbon, .code-actions, .doc-actions'):
                        problems.append(f'{device} {route} {size}: buttons drawn over each other')
            # the app menu: a drawer on phones (both ways) and on an upright tablet; open beside the page on a wide one
            drawer = page.evaluate("getComputedStyle(document.querySelector('.sidebar')).position") == 'fixed'
            assert drawer == (device != 'iPad sideways'), device
            ctx.close()
        assert problems == []
        assert errors == []
    finally:
        browser.close()
        pw.stop()


def test_turning_the_device_closes_or_restores_the_editor_panels(hub):
    handle, api = hub
    deck = api.post('/api/v1/docs/slides', {'name': 'Talk', 'template': '(none)', 'size': '16:9'})
    pw, browser = _browser()
    try:
        ctx = _context(browser, api, deck['path'], viewport={'width': 1180, 'height': 820}, is_mobile=True, has_touch=True)
        page = ctx.new_page()
        page.goto(handle.url + '/#/slides')
        page.wait_for_selector('.slide-stage .slide-page')
        assert page.locator('.slides-main.no-thumbs').count() == 0                # an iPad sideways: the slide list
        page.set_viewport_size({'width': 390, 'height': 844})                    # a phone: the slide gets the screen
        page.wait_for_timeout(400)
        assert page.locator('.slides-main.no-thumbs.no-props').count() == 1
        assert _width(page, '.slide-stage .slide-page') > 300
        page.set_viewport_size({'width': 1180, 'height': 820})                   # back: the panels as they were
        page.wait_for_timeout(400)
        assert page.locator('.slides-main.no-thumbs, .slides-main.no-props').count() == 0
        # the main action stays in reach on a phone: first in its header
        page.set_viewport_size({'width': 390, 'height': 844})
        page.wait_for_timeout(300)
        box = page.locator('.doc-actions .split-btn').bounding_box()
        assert box and box['x'] + box['width'] <= 390
    finally:
        browser.close()
        pw.stop()


# ======================================================================= the fonts that come with Mona
def test_the_font_list_is_pinned_and_free():
    spec = json.loads((ROOT / 'tools' / 'font_pack.json').read_text(encoding='utf8'))
    assert len(spec['npm']) + len(spec['tex']) >= 55
    for fam in spec['npm']:
        assert fam['version'] and fam['faces'].get('regular') and fam['license_file']
        assert all(len(f['sha256']) == 64 for f in fam['faces'].values())
    slugs = {f['slug'] for f in spec['npm']} | {f['slug'] for f in spec['tex']}
    # the stand-ins of the same widths, the fonts journals and theses use
    assert {'tinos', 'arimo', 'cousine', 'carlito', 'caladea', 'gelasio', 'tex-gyre-termes', 'tex-gyre-heros',
            'tex-gyre-pagella', 'latin-modern-roman', 'stix-two-text', 'eb-garamond', 'charis-sil', 'inter',
            'source-serif-4', 'noto-serif', 'libre-baskerville', 'ibm-plex-serif'} <= slugs


@pytest.mark.skipif(not (BUNDLED / 'index.json').is_file(), reason='the document fonts are not built here (tools/fetch_fonts.py)')
def test_common_fonts_resolve_with_nothing_installed(tmp_path):
    """A server with only DejaVu (the report's Docker image): Times New Roman, Arial, Calibri … all resolve to a font
    of the same widths that comes with Mona; no font is reported missing."""
    from agent_hub.documents import fonts, settings
    settings.configure(tmp_path)
    assert subprocess.run([sys.executable, str(ROOT / 'tools' / 'fetch_fonts.py'), '--check']).returncode == 0
    fonts.use_dirs(only=[Path('/usr/share/fonts/truetype/dejavu'), fonts.bundled_dir()])
    try:
        want = {'Times New Roman': 'Tinos', 'Arial': 'Arimo', 'Calibri': 'Carlito', 'Cambria': 'Caladea',
                'Georgia': 'Gelasio', 'Courier New': 'Cousine', 'Palatino': 'TeX Gyre Pagella',
                'Book Antiqua': 'TeX Gyre Pagella', 'Computer Modern': 'Latin Modern Roman',
                'Century Schoolbook': 'TeX Gyre Schola', 'Bookman': 'TeX Gyre Bonum'}
        for name, family in want.items():
            r = fonts.resolve(name)
            assert (r['family'], r['status']) == (family, 'substitute'), name
            assert set(r['styles']) == set(fonts.STYLES), name
        for name in ('Inter', 'Roboto', 'Open Sans', 'Lato', 'EB Garamond', 'STIX Two Text', 'Source Serif 4',
                     'Noto Serif', 'IBM Plex Sans', 'Fira Sans', 'Merriweather', 'Libre Baskerville'):
            assert fonts.resolve(name)['status'] == 'exact', name
        assert fonts.resolve('Garamond')['status'] == 'similar'
        assert fonts.resolve('Minion Pro')['family'] == 'Crimson Pro'
        listing = {f['family']: f['source'] for f in fonts.listing()}
        assert listing['Tinos'] == 'mona' and sum(1 for s in listing.values() if s == 'mona') >= 55
        data, _ = fonts.face_file('Times New Roman', 'bolditalic')
        assert len(data) > 50_000
    finally:
        fonts.use_dirs()


def test_the_wheel_carries_the_fonts_and_the_vendored_tree_does_not():
    text = (ROOT / 'pyproject.toml').read_text(encoding='utf8')
    assert '"resources/fonts/*", "resources/fonts/*/*"' in text
    sys.path.insert(0, str(ROOT / 'tools'))
    import build_dist
    assert 'resources/fonts' in build_dist.BUILT
    assert 'src/agent_hub/resources/fonts/' in (ROOT / '.gitignore').read_text()
    for wf in ('ci.yml', 'release.yml'):
        flow = (ROOT / '.github' / 'workflows' / wf).read_text()
        assert 'fetch_fonts.py' in flow and 'fonts-texgyre fonts-lmodern' in flow


# ======================================================================= LaTeX: a compilation always ends
def test_a_compilation_that_breaks_or_hangs_is_reported(tmp_path, monkeypatch):
    from agent_hub.documents import service, tex
    (tmp_path / 'main.tex').write_text('\\documentclass{article}\\begin{document}x\\end{document}')
    monkeypatch.setattr(tex, 'best_engine', lambda wanted: (_ for _ in ()).throw(PermissionError('no access')))
    got, done = [], threading.Event()
    service._Compile(tmp_path, tmp_path / 'main.tex', '', False,
                     lambda job, ok, log, pdf, seconds: (got.append((ok, log)), done.set()))
    assert done.wait(10) and got[0][0] is False and 'PermissionError: no access' in got[0][1]
    job = service._Compile.__new__(service._Compile)
    job.project, job.started, job.output, job.stopped, job.process = tmp_path, time.time(), [], False, None
    job.QUIET = 1
    job._env = lambda: None
    t = time.time()
    assert job._step([sys.executable, '-c', 'import time; time.sleep(30)']) != 0
    assert time.time() - t < 10 and 'no output' in job.timed_out


def test_readme_says_which_platforms_this_release_supports():
    head = (ROOT / 'README.md').read_text(encoding='utf8')[:900]
    assert '[!WARNING]' in head and 'Linux only' in head and 'iPhone or iPad' in head
    assert 'Windows and macOS are not supported' in head
    ci = (ROOT / '.github' / 'workflows' / 'ci.yml').read_text()
    assert 'os: [ubuntu-latest]' in ci
