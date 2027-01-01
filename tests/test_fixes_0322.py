"""0.32.2: the picture editor by hand (a text picked again takes a colour, the move tool picks shapes, layers and shapes
are dragged in the Layers panel), Mona's panel beside LaTeX streams live, and the context meter uses the real window."""
from __future__ import annotations

from agent_hub.agents.cli_events import CliEvents
from test_images_ui_032 import drag, open_upload, page, svg_of, wait  # noqa: F401
from test_web_ui import served  # noqa: F401


def test_the_context_window_comes_from_claude_code():
    ev = CliEvents('claude-code')
    out = ev.interpret({'type': 'result', 'subtype': 'success', 'result': 'ok', 'usage': {'input_tokens': 5},
                        'modelUsage': {'claude-opus': {'inputTokens': 5, 'contextWindow': 1000000}}})
    assert ('context', {'tokens': 0, 'window': 1000000}) in out


def test_the_instructions_keep_the_context_small():
    from agent_hub import context as ctx
    assert 'Keep the context small' in ctx.WORKING_METHOD_TOOLS and 'pdftoppm' in ctx.WORKING_METHOD_TOOLS


def test_every_embedded_mona_panel_gets_the_live_events():
    from pathlib import Path
    js = Path(__file__).resolve().parents[1] / 'src' / 'agent_hub' / 'web' / 'src' / 'js'
    for name in ('latex.js', 'slides.js', 'abstract.js', 'cad.js', 'code.js', 'learn.js', 'imageedit.js'):
        assert 'this.chatView.onEvent(e)' in (js / name).read_text(encoding='utf8'), name
    app = (js / 'app.js').read_text(encoding='utf8')
    assert 'Full access is on: agents act' not in app          # no banner any more


def test_text_colour_layers_and_shapes_by_hand(page, served):  # noqa: F811
    handle, api = served
    doc, vp = open_upload(page, api, handle)
    text = "() => document.querySelector('.ie-world svg.ie-layer text').getAttribute('fill')"
    page.click('.ie-tool[data-tool="text"]')
    page.mouse.click(vp['x'] + 450, vp['y'] + 200)
    page.wait_for_selector('.ie-textedit')
    page.keyboard.type('Hello')
    page.keyboard.press('Escape')
    wait(lambda: '<text' in svg_of(api, doc))
    page.locator('.ie-swatch').nth(2).click()                  # the text just written stays picked: a swatch colours it
    wait(lambda: page.evaluate(text) == '#e03131')
    # later: picked again with the shapes tool, its Text colour changed
    page.click('.ie-tool[data-tool="objects"]')
    page.mouse.click(vp['x'] + 700, vp['y'] + 450)
    c = page.evaluate("() => { const r = document.querySelector('.ie-world svg.ie-layer text').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }")
    page.mouse.click(*c)
    page.wait_for_selector('.ie-opt input[aria-label="Text colour"]')
    page.evaluate("() => { const i = document.querySelector('.ie-opt input[aria-label=\"Text colour\"]'); i.value = '#00aa00'; i.dispatchEvent(new Event('input')); }")
    wait(lambda: '#00aa00' in svg_of(api, doc))
    # the move tool picks the text although the Picture layer is the active one
    page.locator('.ie-layer-row:has-text("Picture")').click()
    page.click('.ie-tool[data-tool="move"]')
    page.mouse.click(*c)
    page.wait_for_selector('.ie-ui .ie-handle')
    # a rectangle, a second shapes layer; the rectangle is dragged into it, then that layer to the bottom
    page.click('.ie-tool[data-tool="shape-rect"]')
    drag(page, vp, [(150, 350), (250, 420)])
    page.click('.ie-layer-add button:has-text("Shapes")')
    page.locator('.ie-obj-toggle').first.click()
    src = page.locator('.ie-obj-row:has-text("Rectangle")').bounding_box()
    dst = page.locator('.ie-layer-row').nth(0).bounding_box()
    page.mouse.move(src['x'] + 60, src['y'] + src['height'] / 2)
    page.mouse.down()
    page.mouse.move(dst['x'] + 80, dst['y'] + dst['height'] / 2, steps=10)
    page.mouse.up()
    per = "() => [...document.querySelectorAll('.ie-world svg.ie-layer')].map((s) => [...s.children].map((c) => c.tagName).join(','))"
    wait(lambda: page.evaluate(per) == ['text', 'rect'])
    a = page.locator('.ie-layer-row').nth(0).bounding_box()
    z = page.locator('.ie-layer-row').last.bounding_box()
    page.mouse.move(a['x'] + 80, a['y'] + 10)
    page.mouse.down()
    page.mouse.move(z['x'] + 80, z['y'] + z['height'] - 3, steps=10)
    page.mouse.up()
    wait(lambda: page.locator('.ie-layer-row .ie-layer-name').all_inner_texts() == ['Shapes', 'Picture', 'Shapes'])
    page.keyboard.press('Control+z')                           # a drag is one step
    wait(lambda: page.locator('.ie-layer-row .ie-layer-name').all_inner_texts() == ['Shapes', 'Shapes', 'Picture'])
    assert not page.errors
