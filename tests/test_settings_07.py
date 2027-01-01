"""0.7 settings texts: short headers, labels and one-line descriptions; technical options under Advanced; the Mode &
server page (three choices, address beside Test connection, port under Advanced, pairing right there, the redrawn
diagram); every setting still reachable with its stored value."""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from agent_hub import glossary, settings, settings_layout

ROOT = Path(__file__).resolve().parents[1]


def test_registry_texts_follow_the_rules():
    for p in settings_layout.PAGES:
        assert len(p['intro'].split()) <= 12 and p['intro'].count('. ') == 0, p
        assert not glossary.problems(p['intro'], writing=True), p
    for key, spec in settings_layout.SETTINGS.items():
        label, help_ = spec[2], spec[3]
        assert len(label.split()) <= 4, (key, label)
        assert len(help_) <= 140 and '\n' not in help_, (key, help_)
        assert not glossary.problems(label + ' ' + help_, writing=True), (key, glossary.problems(label + help_, True))
        assert not help_.lower().startswith(label.lower()), (key, 'the description repeats the label')
    for page, section, label, help_ in settings_layout.ACTIONS:
        assert len(label.split()) <= 4 and len(help_) <= 140, label
    technical = ('server_port', 'serve_hosts', 'listen_everywhere', 'listen_everywhere_acknowledged',
                 'monitor_interval_ms', 'worktrees_root', 'repos_root', 'ci_command')
    assert all(settings_layout.SETTINGS[k][1] == 'Advanced' for k in technical)


def test_calendar_todo_email_are_separate_pages():
    keys = [p['key'] for p in settings_layout.PAGES]
    # 0.33: + Privacy & offline AI (asked for: privacy settings, and the offline model)
    assert keys == ['general', 'accounts', 'agents', 'routing', 'permissions', 'privacy', 'mode', 'research', 'commands',
                    'code', 'skills', 'calendar', 'todo', 'email', 'voice', 'newspaper', 'personalization', 'devices',
                    'github', 'updates', 'about']   # 0.9: Purrview; 0.10: Personalisation, Devices; 0.12: Research sources,
    #                                       Commands (asked for); 0.13: Code (asked for); 0.27: GitHub (asked for)
    assert settings_layout.page('organizer')['key'] == 'calendar'                 # older page key still opens


@pytest.fixture
def dialog(tmp_path):
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from agent_hub.core import HubCore
    from agent_hub.ui.settings_dialog import SettingsDialog
    root = tmp_path / 'hub'
    root.mkdir()
    (root / 'settings.json').write_text(json.dumps({'first_run_done': True}))
    core = HubCore(root)
    core.backends = []
    d = SettingsDialog(core)
    d.resize(1100, 860)
    d.show()
    yield d
    d.close()
    core.shutdown()


def test_native_descriptions_are_short_and_use_the_glossary(dialog):
    import sys
    sys.path.insert(0, str(ROOT / 'tools'))
    from settings_texts import collect
    long, wrong = [], []
    for entry in collect(dialog):
        for text in (entry['text'], entry['tip']):
            if ' % used' in text or text.startswith('{'):              # live status lines, diagnostics
                continue
            if len(text) > 140:
                long.append((entry['page'], text))
            if glossary.problems(text, writing=True):
                wrong.append((entry['page'], text, glossary.problems(text, writing=True)))
    assert not long, long
    assert not wrong, wrong
    assert dialog.select('organizer') and dialog.page_keys[dialog.nav.currentRow()] == 'calendar'
    assert dialog.select('e-mail') and dialog.page_keys[dialog.nav.currentRow()] == 'email'


def test_mode_page(dialog, qtbot_free=None):
    from PySide6.QtWidgets import QApplication
    from agent_hub.ui.collapsible import Collapsible
    dialog.select('mode')
    QApplication.processEvents()
    combo = dialog.mode_combo
    assert [combo.itemText(i) for i in range(combo.count())] == ['This computer', 'My server',
                                                                  'Cloud only (no agents)'] or \
        [combo.itemText(i) for i in range(combo.count())] == ['Cloud only (no agents)', 'This computer', 'My server']
    # address and Test connection side by side
    field, test = dialog.remote_url, dialog.test_button
    assert test.text() == 'Test connection'
    assert field.parentWidget() is test.parentWidget()
    g1, g2 = field.geometry(), test.geometry()
    assert abs(g1.center().y() - g2.center().y()) <= 4 and g2.left() > g1.right()
    # the port is under a collapsed Advanced
    adv = dialog.findChild(Collapsible, 'hubModeAdvanced')
    assert adv is not None and not adv.isChecked() and adv.isAncestorOf(dialog.server_port)
    assert 'Engine port' not in ' '.join(w.text() for w in dialog.findChildren(__import__(
        'PySide6.QtWidgets', fromlist=['QLabel']).QLabel))
    # first run not done: '' is kept unless another choice is made
    assert dialog.mode_value() == ''
    combo.setCurrentIndex(combo.findData('remote'))
    assert dialog.mode_value() == 'remote'
    # the guide: three short sentences and the link
    texts = [w.text() for w in dialog.findChildren(__import__('PySide6.QtWidgets', fromlist=['QLabel']).QLabel)]
    from agent_hub.ui.settings_sections import GUIDE_SUMMARY
    assert all(any(line in t for t in texts) for line in GUIDE_SUMMARY) and len(GUIDE_SUMMARY) == 3
    assert any('Read the full guide' in t for t in texts)
    guide = json.loads((ROOT / 'src/agent_hub/web/src/guide/server-guide.json').read_text(encoding='utf8'))
    assert guide['summary'] == list(GUIDE_SUMMARY)


def test_pairing_and_revoking_from_the_settings(dialog, tmp_path):
    from PySide6.QtSvgWidgets import QSvgWidget
    from PySide6.QtWidgets import QLabel
    from agent_hub.engine.devices import Devices
    dialog.select('mode')
    pair_dialog = dialog._pair_device()
    code = dialog.pair_code
    shown = ' '.join(w.text() for w in pair_dialog.findChildren(QLabel))
    assert code[:4] + ' ' + code[4:] in shown and f'#pair={code}' in shown
    pytest.importorskip('segno')
    assert pair_dialog.findChild(QSvgWidget, 'hubPairQr') is not None
    engine_side = Devices(Path(dialog.core.root) / 'engine')                    # the engine, another process
    token = engine_side.pair(code, 'iPhone')
    assert token and engine_side.verify(token)['name'] == 'iPhone'
    assert engine_side.pair(code, 'again') is None                               # once only
    pair_dialog.reject()
    assert len(dialog.device_rows) == 1
    dialog._confirm_revoke = False
    dialog._revoke_device(next(iter(dialog.device_rows)), 'iPhone')
    assert engine_side.verify(token) is None and dialog.device_rows == {}


# ---------------------------------------------------------------------------------------------- the diagram
def _svg_elements():
    path = ROOT / 'src/agent_hub/web/src/img/server-overview.svg'
    tree = ET.parse(path)
    ns = {'s': 'http://www.w3.org/2000/svg'}
    rects, texts, lines = [], [], []
    for r in tree.getroot().iterfind('.//s:rect', ns):
        if r.get('class') in ('ov-box', 'ov-main', 'ov-host', 'ov-net'):
            x, y, w, h = (float(r.get(k)) for k in ('x', 'y', 'width', 'height'))
            rects.append((x, y, x + w, y + h, r.get('class')))
    for t in tree.getroot().iterfind('.//s:text', ns):
        size = float(re.search(r'font-size:\s*([\d.]+)', t.get('style') or '').group(1)) if t.get('style') else \
            {'ov-t': 15, 'ov-s': 12.5, 'ov-a': 12, 'ov-nt': 12}[t.get('class')]
        width = len(t.text) * size * (0.58 if t.get('class') == 'ov-t' else 0.54)
        x, y = float(t.get('x')), float(t.get('y'))
        if t.get('text-anchor') == 'middle':
            x -= width / 2
        texts.append((x, y - size * 0.8, x + width, y + size * 0.25, t.text))
    for pth in tree.getroot().iterfind('.//s:path', ns):
        if pth.get('class') in ('ov-ln', 'ov-no'):
            m = re.match(r'M([\d.]+) ([\d.]+) ([HV])([\d.]+)', pth.get('d').replace('v', 'V'))
            if m:
                x0, y0, kind, to = float(m.group(1)), float(m.group(2)), m.group(3), float(m.group(4))
                lines.append((x0, y0, to, y0) if kind == 'H' else (x0, y0, x0, y0 + to))
    return rects, texts, lines


def test_diagram_has_6_to_8_boxes_and_no_label_overlaps():
    rects, texts, lines = _svg_elements()
    assert 6 <= len(rects) <= 8
    for tx0, ty0, tx1, ty1, label in texts:
        for rx0, ry0, rx1, ry1, _cls in rects:
            inside = rx0 <= tx0 and tx1 <= rx1 and ry0 <= ty0 and ty1 <= ry1
            outside = tx1 <= rx0 or tx0 >= rx1 or ty1 <= ry0 or ty0 >= ry1
            assert inside or outside, f'"{label}" crosses the edge of a box'
        for lx0, ly0, lx1, ly1 in lines:
            hit = min(lx0, lx1) - 1 < tx1 and tx0 < max(lx0, lx1) + 1 and min(ly0, ly1) - 1 < ty1 and \
                ty0 < max(ly0, ly1) + 1
            assert not hit, f'"{label}" touches a line'


@pytest.mark.parametrize('scale', [1, 2])
def test_diagram_renders_at_100_and_200_percent(scale):
    pytest.importorskip('PySide6')
    from PySide6.QtCore import QByteArray, QRectF
    from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    QGuiApplication.instance() or QGuiApplication([])
    from agent_hub.ui.settings_sections import themed_svg
    text = themed_svg((ROOT / 'src/agent_hub/web/src/img/server-overview.svg').read_text(encoding='utf8'))
    r = QSvgRenderer(QByteArray(text.encode('utf8')))
    assert r.isValid()
    size = r.defaultSize() * scale
    img = QImage(size, QImage.Format.Format_ARGB32)
    img.fill(QColor('white'))
    p = QPainter(img)
    r.render(p, QRectF(0, 0, size.width(), size.height()))
    p.end()
    assert img.width() == 920 * scale and img.pixelColor(390 * scale, 64 * scale) != QColor('white')
