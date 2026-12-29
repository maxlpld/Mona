"""0.31.4: imports and uploads up to 5 GB (big bodies written to disk, never kept in memory), projects imported from
.zip or .tar, work (LaTeX, presentations, posters, CAD parts, folders) linked to a project so its chats know the
whole project, and a project's own icon and colours."""
from __future__ import annotations

import io
import json
import tarfile
import zipfile
from pathlib import Path

from engine_helpers import Api  # noqa: F401
from test_web_ui import served  # noqa: F401

B = '/api/v1'
ROOT = Path(__file__).resolve().parents[1]


def test_the_limit_is_five_gigabytes_everywhere():
    from agent_hub import files, library
    from agent_hub.engine import server
    from agent_hub.organizer import notefiles
    assert server.MAX_BODY == files.MAX_UPLOAD == library.MAX_IMPORT == notefiles.MAX_FILE == 5 * 1024 ** 3
    assert server.SPOOL_AT < 64_000_000
    js = (ROOT / 'src/agent_hub/web/src/js/files.js').read_text(encoding='utf8')
    assert 'MAX_UPLOAD = 5 * 1024 ** 3' in js and '50 MB' not in js


def test_a_big_upload_is_written_to_disk_and_moved_not_copied(served):  # noqa: F811
    handle, api = served
    data = b'0123456789abcdef' * (40_000_000 // 16)            # 40 MB: over the spool size
    got = api.call('POST', B + '/files?name=big.bin', raw=data, headers={'Content-Type': 'application/octet-stream'})
    assert got['size'] == len(data)
    assert Path(got['path']).stat().st_size == len(data)
    incoming = Path(handle.engine.root) / 'engine' / 'incoming'
    assert not list(incoming.glob('*.part'))                    # nothing left behind


def test_an_unpaired_device_cannot_send_a_big_body(served):  # noqa: F811
    handle, api = served
    import urllib.error
    stranger = Api(api.base, '')
    try:                                     # refused before the body is read: 401, or the connection is closed
        stranger.call('POST', B + '/files?name=x.bin', raw=b'x' * 33_000_000,
                      headers={'Content-Type': 'application/octet-stream'}, expect=401)
    except urllib.error.URLError:
        pass
    incoming = Path(handle.engine.root) / 'engine' / 'incoming'
    assert not incoming.exists() or not list(incoming.iterdir())


def _zip(files: dict, header=None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        if header:
            z.writestr('agent-hub-project.json', json.dumps(header))
        for k, v in files.items():
            z.writestr(k, v)
    return buf.getvalue()


def test_a_project_comes_in_from_a_zip_or_a_tar(served):  # noqa: F811
    handle, api = served
    big = _zip({'files/instructions.md': 'Be brief.', 'files/data/big.bin': b'z' * 35_000_000},
               {'format': 'agent-hub-project', 'name': 'Zipped'})
    r = api.call('POST', B + '/projects/import?name=', raw=big, headers={'Content-Type': 'application/zip'})
    assert r['project']['name'] == 'Zipped' and r['files'] == 2
    folder = handle.engine.library.folder(r['project']['id'])
    assert (folder / 'data' / 'big.bin').stat().st_size == 35_000_000
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w:gz') as t:
        for name, text in (('./src/main.py', b'print(1)\n'), ('./.gitignore', b'*.pyc\n'), ('./me.private.json', b'{}')):
            info = tarfile.TarInfo(name)
            info.size = len(text)
            t.addfile(info, io.BytesIO(text))
    r = api.call('POST', B + '/projects/import?name=Tarred', raw=buf.getvalue(), headers={'Content-Type': 'application/gzip'})
    folder = handle.engine.library.folder(r['project']['id'])
    assert (folder / 'src' / 'main.py').is_file() and (folder / '.gitignore').is_file()
    assert not (folder / 'me.private.json').exists()               # private values never come in
    api.call('POST', B + '/projects/import?name=Bad', raw=b'not an archive', headers={'Content-Type': 'application/zip'},
             expect=400)
    assert not any(p['name'] == 'Bad' for p in api.get(B + '/projects')['projects'])


def test_work_linked_to_a_project_brings_its_chat_into_the_project(served, tmp_path):  # noqa: F811
    handle, api = served
    engine = handle.engine
    p = api.post(B + '/projects', {'name': 'Paper', 'instructions': 'The paper about the sensor.'})
    code = tmp_path / 'sensor-code'
    code.mkdir()
    (code / 'fit.py').write_text('print(2)\n')
    latex = api.post(B + '/docs/latex', {'name': 'Sensor paper', 'template': ''})
    latex_path = latex.get('path') or latex.get('project', {}).get('path')
    old_chat = api.post(B + '/docs/chat', {'kind': 'latex', 'path': latex_path})
    assert engine.store.get_chat(old_chat['id']).get('project', '') == ''
    links = api.get(f"{B}/projects/{p['id']}/links")
    assert any(c['kind'] == 'latex' and c['path'] == str(Path(latex_path).resolve()) for c in links['candidates'])
    r = api.post(f"{B}/projects/{p['id']}/links", {'kind': 'latex', 'path': latex_path, 'name': 'Sensor paper'})
    assert r['chats_moved'] == 1 and engine.store.get_chat(old_chat['id'])['project'] == p['id']
    api.post(f"{B}/projects/{p['id']}/links", {'kind': 'folder', 'path': str(code)})
    # a new Code chat of the linked folder is in the project too
    from agent_hub.code.service import CodeService  # noqa: F401
    project = engine.store.project(p['id'])
    from agent_hub import project_links
    assert project_links.owner(engine.store.projects(), str(code / 'fit.py'))['id'] == p['id']
    text = project_links.text(project)
    assert 'Sensor paper' in text and str(code) in text
    assert Path(str(code)).resolve() in project_links.roots(project)
    # linked to one project at a time
    other = api.post(B + '/projects', {'name': 'Other'})
    api.post(f"{B}/projects/{other['id']}/links", {'kind': 'folder', 'path': str(code)})
    assert all(link['path'] != str(code.resolve()) for link in engine.store.project(p['id'])['links'])
    import urllib.parse
    api.call("DELETE", f"{B}/projects/{p['id']}/links?path={urllib.parse.quote(latex_path)}")
    assert engine.store.project(p['id'])['links'] == []


def test_a_project_has_its_own_icon_and_colours(served):  # noqa: F811
    handle, api = served
    p = api.post(B + '/projects', {'name': 'Telescope'})
    got = api.call('PATCH', f"{B}/projects/{p['id']}", {'color': '#0090FF', 'text_color': '#e5484d', 'icon': 'saturn'})
    assert (got['color'], got['text_color'], got['icon']) == ('#0090ff', '#e5484d', 'saturn')
    pic = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
    assert api.call('PATCH', f"{B}/projects/{p['id']}", {'icon': pic})['icon'] == pic
    api.call('PATCH', f"{B}/projects/{p['id']}", {'color': 'red'}, expect=400)
    api.call('PATCH', f"{B}/projects/{p['id']}", {'icon': 'data:text/html;base64,PGI+'}, expect=400)
    js = (ROOT / 'src/agent_hub/web/src/js/app.js').read_text(encoding='utf8')
    assert 'projectIcon(p, here)' in js and "swatches('text_color', 'Name colour')" in js and 'Import a picture' in js


def test_the_project_page_links_work_and_the_dialog_sets_its_look(served, tmp_path):  # noqa: F811
    from test_web_ui import _browser
    handle, api = served
    p = api.post(B + '/projects', {'name': 'Sensor'})
    api.post(B + '/docs/latex', {'name': 'Sensor paper', 'template': ''})
    pw, browser = _browser()
    try:
        ctx = browser.new_context(viewport={'width': 1400, 'height': 860})
        ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}')")
        page = ctx.new_page()
        page.set_default_timeout(20000)
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(handle.url + '/#/project/' + p['id'])
        page.wait_for_selector('.project-links >> text=Linked work')
        page.click('.project-links button:has-text("Link…")')
        page.click('.link-choice:has-text("Sensor paper")')
        page.wait_for_selector('.project-link >> text=Sensor paper')
        assert handle.engine.store.project(p['id'])['links'][0]['kind'] == 'latex'
        page.screenshot(path=str(tmp_path / 'links.png'))
        page.click('.topbar button[aria-label="Edit the project"]')
        page.click('.icon-choice[title="saturn"]')
        page.click('.swatches[aria-label="Icon colour"] .swatch[data-c="#0090ff"]')
        page.click('.swatches[aria-label="Name colour"] .swatch[data-c="#e5484d"]')
        page.screenshot(path=str(tmp_path / 'dialog.png'))
        page.click('.dialog-actions button:has-text("Save")')
        page.wait_for_function("() => [...document.querySelectorAll('.sidebar .project-item .title')].some((t) => t.style.color)")
        got = handle.engine.store.project(p['id'])
        assert (got['icon'], got['color'], got['text_color']) == ('saturn', '#0090ff', '#e5484d')
        page.screenshot(path=str(tmp_path / 'after.png'))
        assert not errors, errors
    finally:
        browser.close()
        pw.stop()


def test_the_latex_pdf_shows_fast_and_can_be_made_wider(served, tmp_path):  # noqa: F811
    import shutil
    import urllib.parse
    import pytest
    if not (shutil.which('pdflatex') or shutil.which('tectonic')):
        pytest.skip('no LaTeX here')
    from test_web_ui import _browser
    handle, api = served
    made = api.post(B + '/docs/latex', {'name': 'Wide', 'template': ''})
    path = made.get('path') or made.get('project', {}).get('path')
    main = Path(path) / 'main.tex'
    main.write_text('\\documentclass{article}\\begin{document}' + '\\newpage '.join(f'Page {i}' for i in range(1, 13)) + '\\end{document}\n')
    api.get(B + '/docs/latex/compile?wait=60&path=' + urllib.parse.quote(path))
    pw, browser = _browser()
    try:
        ctx = browser.new_context(viewport={'width': 1600, 'height': 900})
        ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}'); localStorage.setItem('mona-latex-project', {json.dumps(path)})")
        page = ctx.new_page()
        page.set_default_timeout(30000)
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(handle.url + '/#/latex')
        page.wait_for_selector('.latex-pdf-pages .pdf-page canvas')
        slots = page.locator('.latex-pdf-pages .pdf-page').count()
        page.wait_for_timeout(800)
        drawn = page.locator('.latex-pdf-pages .pdf-page canvas').count()
        page.wait_for_timeout(800)
        assert slots == 12 and drawn < 12                     # only the pages near the view are drawn
        page.eval_on_selector('.latex-pdf-pages', 'e => { e.scrollTop = e.scrollHeight; }')
        page.wait_for_selector('.latex-pdf-pages .pdf-page[data-page="12"] canvas')
        before = page.eval_on_selector('.doc-pdf', 'e => e.getBoundingClientRect().width')
        box = page.locator('.pdf-grip').bounding_box()
        page.mouse.move(box['x'] + 3, box['y'] + 200)
        page.mouse.down()
        page.mouse.move(box['x'] - 250, box['y'] + 200, steps=8)
        page.mouse.up()
        after = page.eval_on_selector('.doc-pdf', 'e => e.getBoundingClientRect().width')
        assert after > before + 200
        page.locator('.pdf-grip').dblclick()
        page.wait_for_timeout(300)
        assert abs(page.eval_on_selector('.doc-pdf', 'e => e.getBoundingClientRect().width') - before) < 2
        assert not errors, errors
    finally:
        browser.close()
        pw.stop()


def test_a_latex_document_in_the_project_folder_is_part_of_it(served, tmp_path):  # noqa: F811
    handle, api = served
    engine = handle.engine
    folder = tmp_path / 'github' / 'LThilo-AFM'
    folder.mkdir(parents=True)
    (folder / 'main.tex').write_text('\\documentclass{article}\\begin{document}Hi\\end{document}\n')
    p = api.post(B + '/projects', {'name': 'LThilo-AFM', 'folder': str(folder)})
    from agent_hub.documents import settings
    settings.add_recent('latex', folder)                    # opened in the LaTeX panel from its Code folder
    chat = api.post(B + '/docs/chat', {'kind': 'latex', 'path': str(folder)})
    assert engine.store.get_chat(chat['id'])['project'] == p['id']
    links = api.get(f"{B}/projects/{p['id']}/links")
    own = [l for l in links['links'] if l.get('own')]
    assert own and own[0]['kind'] == 'latex' and own[0]['path'] == str(folder.resolve())
    # a LaTeX project elsewhere that was only opened (recent) can be linked too
    other = tmp_path / 'elsewhere' / 'Thesis'
    other.mkdir(parents=True)
    (other / 'main.tex').write_text('\\documentclass{article}\\begin{document}T\\end{document}\n')
    settings.add_recent('latex', other)
    links = api.get(f"{B}/projects/{p['id']}/links")
    assert any(c['kind'] == 'latex' and c['path'] == str(other.resolve()) for c in links['candidates'])
