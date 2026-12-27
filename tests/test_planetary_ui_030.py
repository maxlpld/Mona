"""0.30 in the browser: Stack a planet video — choose a video on this device, the settings, the progress, the picture."""
from __future__ import annotations

import pytest

from planet_helpers import frames, ser
from test_astro_ui_029 import page, wait  # noqa: F401
from test_web_ui import served  # noqa: F401


def test_a_video_from_this_device_is_stacked_and_opened(page, served, tmp_path):  # noqa: F811
    """0.30.1: on the stacking screen; without checking, Mona does it all as before."""
    handle, api = served
    fr, _, _ = frames(n=80, h=180, w=320, size=96, seed=9)
    video = tmp_path / 'Mars opposition.ser'
    video.write_bytes(ser(fr))
    page.goto(handle.url + '/#/astro')
    page.click('text=Stack a planet video')
    with page.expect_file_chooser() as fc:
        page.click('text=Videos from this device…')
    fc.value.set_files(str(video))
    page.wait_for_selector('.stack-page h1:has-text("Mars opposition.ser")')
    page.wait_for_selector('.stack-svg image[href^="data:"]')
    keep = page.locator('.stack-tools input[aria-label="Sharpest frames kept"]')
    keep.evaluate("(el) => { el.value = 40; el.dispatchEvent(new Event('input')); }")
    wait(lambda: api.get('/api/v1/astro/sessions/' + api.get('/api/v1/astro/sessions')['sessions'][0]['id'])['options']['keep'] == 40)
    page.click('.stack-page [aria-label="More"]')
    page.click('text=Stack without checking')
    page.wait_for_url('**/#/astro/Mars%20opposition', timeout=90000)
    page.wait_for_selector('.astro-group[data-step="detail"].on')
    job = api.get('/api/v1/astro/jobs')['jobs'][0]
    assert job['state'] == 'done' and job['options']['keep'] == 40
    assert not page.errors
