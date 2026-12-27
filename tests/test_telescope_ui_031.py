"""0.31 in the browser: a phone looks through the telescope, a laptop controls it — connect, place, align, point, record on
the phone, stack in a project, a second run added, a mosaic — on a simulated mount and a filmed planet."""
from __future__ import annotations

import calendar
import time

import numpy as np
import pytest

from test_astro_ui_029 import wait
from test_web_ui import _browser, served  # noqa: F401

T = '/api/v1/astro/telescope'
P = '/api/v1/astro/projects'
IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1'


def film(path, w=640, h=360, n=40, r=30):
    rng = np.random.default_rng(1)
    yy, xx = np.mgrid[0:h, 0:w].astype('float32')
    with open(path, 'wb') as f:
        f.write(f'YUV4MPEG2 W{w} H{h} F20:1 Ip A1:1 C420jpeg\n'.encode())
        for i in range(n):
            cx, cy = w * .56 + 5 * np.sin(i / 4), h * .45 + 4 * np.cos(i / 5)
            disc = 1 / (1 + np.exp((np.hypot(xx - cx, yy - cy) - r) / (1.2 + i % 3)))
            y = disc * (150 + 26 * np.sin((yy - cy) / 3.4) + 10 * np.sin((xx - cx) / 5)) + 12 + rng.normal(0, 2, (h, w))
            f.write(b'FRAME\n' + np.clip(y, 0, 255).astype('uint8').tobytes() + bytes([118]) * (w * h // 4) + bytes([138]) * (w * h // 4))


@pytest.fixture
def two(served, tmp_path, monkeypatch):  # noqa: F811
    handle, api = served
    film(tmp_path / 'planet.y4m')
    from agent_hub.engine.telescope_api import rig
    r = rig(handle.engine)
    start, t0 = calendar.timegm((2026, 12, 27, 20, 0, 0)), time.time()
    r.clock = lambda: start + time.time() - t0
    from playwright.sync_api import sync_playwright
    pw, plain = _browser()                                         # skips where there is no browser
    plain.close()
    browser = pw.chromium.launch(args=['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', f"--use-file-for-fake-video-capture={tmp_path / 'planet.y4m'}"])
    errors = []

    def page(w, h, script='', **k):
        ctx = browser.new_context(viewport={'width': w, 'height': h}, permissions=['camera', 'geolocation'], geolocation={'latitude': 47.56, 'longitude': 7.59}, **k)
        ctx.add_init_script(f"localStorage.setItem('agent-hub-token', '{api.token}');" + script)
        p = ctx.new_page()
        p.set_default_timeout(20000)
        p.on('pageerror', lambda e: errors.append(str(e)))
        p.goto(handle.url + '/#/astro/sky:')
        p.wait_for_selector('.tele-tabs .on')
        return p
    assert sync_playwright
    yield api, r, page
    browser.close()
    pw.stop()
    assert not errors, errors


def test_a_night_with_a_phone_and_a_laptop(two):
    api, r, page = two
    pc = page(1280, 820)
    # set up, in three steps
    pc.click('.tele-step [aria-label="More"]')
    pc.click('text=Try it without a telescope')
    pc.wait_for_selector('.tele-chip.good:has-text("Mount")')
    pc.click('text=Use this device’s location')
    pc.wait_for_selector('text=47.560, 7.590')
    # the arrows move while they are held, and stop when let go
    up = pc.locator('.tele-pad [aria-label="Up"]')
    pad = lambda: up.evaluate_all("(e) => { if (!e[0]) return null; const r = e[0].getBoundingClientRect(); return [r.x + 20, r.y + 20]; }")     # noqa: E731
    wait(lambda: pc.locator('.tele-tabs').count() and r.place)
    wait(lambda: pad() and pad() == (time.sleep(0.5), pad())[1])                # the page is redrawn once the sky is known
    pc.mouse.move(*pad())
    pc.mouse.down()
    wait(lambda: r.motors[1] > 0.1)
    pc.mouse.up()
    wait(lambda: r.doing == 'idle')
    pc.click('.tele-step button:has-text("Done")')
    pc.wait_for_selector('.tele-chip:has-text("Roughly aligned")')
    pc.click('.tele-tabs >> text=Point')
    pc.click('.tele-bar >> text=Sky')
    pc.wait_for_selector('.tele-sky .planet')
    pc.fill('[aria-label="Find an object"]', 'capella')
    pc.press('[aria-label="Find an object"]', 'Enter')
    pc.click('button:has-text("Go there")')
    pc.wait_for_selector('.tele-state.tracking', timeout=90000)
    pc.click('button:has-text("It is centred")')
    pc.wait_for_selector('.tele-chip.good:has-text("Aligned")')
    # the phone lends its camera; the laptop sees it
    phone = page(390, 844, user_agent=IPHONE, is_mobile=True, has_touch=True)
    phone.click('.tele-tabs >> text=Camera')
    phone.click('button:has-text("Start the camera of this device")')
    phone.wait_for_selector('text=Phones do not let web pages set these')
    pc.wait_for_selector('.tele-chip:has-text("iPhone")')
    pc.click('.tele-bar >> text=Camera')
    wait(lambda: pc.evaluate("(() => { const v = document.querySelector('.tele-pic video:not([hidden])'); return !!v && v.videoWidth > 300; })()"))        # straight from the phone
    pc.wait_for_selector('.tele-over .seen')
    # recorded on the phone, from the laptop, after a rest
    r.configure({'settle': 1})
    for n in (1, 2):
        if n == 1:                                                              # until Stop
            pc.select_option('.tele-bar select', '0')
            pc.click('[aria-label="Record"]')
            wait(lambda: (r.state()['camera'] or {}).get('seconds', 0) >= 3)
            pc.click('.tele-record.on')
        else:
            api.post(T + '/order', {'do': 'record', 'seconds': 3, 'settle': 1})
            pc.wait_for_selector('.tele-badge .rec')
        wait(lambda: len(r.camera.takes) == n, 30)
        if n == 1:
            pc.wait_for_selector('.tele-tabs .on:has-text("Captures")')           # it asks what to do with it
    take = r.camera.takes[-1]
    assert take['device'] == 'iPhone' and take['target'] == 'Capella' and take['frames'] > 20 and 'angle' in take
    # only cut-outs reach Mona: far less than what was filmed
    pc.click('.tele-tabs >> text=Captures')
    pc.click('.tele-line >> nth=0 >> text=Stack…')
    pc.fill('.tele-form [aria-label="Name"]', 'Test planet')
    pc.click('.dialog button:has-text("Stack") >> nth=-1')
    proj = lambda: (api.get(P)['projects'] or [{}])[0]                       # noqa: E731
    wait(lambda: proj().get('picture'), 90)
    pid = proj()['id']
    api.post(T + '/order', {'do': 'stack', 'take': r.camera.takes[0]['id'], 'project': pid, 'options': {'share': 0.6}})
    wait(lambda: proj()['runs'] == 2 and len(api.get(f'{P}/{pid}')['versions']) == 2, 90)
    got = api.get(f'{P}/{pid}')
    assert got['versions'][1]['stacked'] == sum(x['stacked'] for x in got['runs']) and got['versions'][1]['picture'] != got['versions'][0]['picture']
    pc.click('.tele-pick:has-text("Test planet")')
    pc.wait_for_selector('text=Version 2')
    pc.locator('[aria-label="Use this run"]').first.uncheck()                   # taken out: a new version without it
    wait(lambda: len(api.get(f'{P}/{pid}')['versions']) == 3)
    assert len(api.get(f'{P}/{pid}')['versions'][2]['runs']) == 1
    # a mosaic, panel after panel, joined
    r.configure({'way': 'given', 'view': .2, 'shape': .5625})
    api.post(T + '/mosaics', {'target': {'id': 'Capella'}, 'width': .33, 'height': .15, 'seconds': 1, 'settle': .3})
    pc.click('.tele-tabs >> text=Mosaic')
    pc.wait_for_selector('.tele-grid .tile.done', timeout=60000)
    wait(lambda: r.mosaic['state'] == 'done', 90)
    pc.click('text=Join into one picture')
    pc.wait_for_selector('button:has-text("Open the picture")', timeout=60000)
    assert r.mosaic['picture'] in [p['id'] for p in api.get('/api/v1/astro')['pictures']]
    # Stop is always there while it follows
    pc.click('.tele-stop')
    wait(lambda: r.doing == 'idle')
    pc.wait_for_selector('.tele-stop', state='detached')
    # leaving the page leaves the phone's camera on, coming back shows it again
    phone.evaluate("location.hash = '#/astro'")
    phone.wait_for_selector('text=Your pictures')
    time.sleep(1)
    assert r.camera.there()
    phone.evaluate("location.hash = '#/astro/sky:'")
    phone.wait_for_selector('.tele-pic video:not([hidden])')


def test_lossless_frames_and_the_picture_through_mona(two):
    api, r, page = two
    r.put_place(47.56, 7.59, 'Basel')
    phone = page(390, 844, user_agent=IPHONE, is_mobile=True, has_touch=True)
    phone.click('.tele-tabs >> text=Camera')
    phone.click('button:has-text("Start the camera of this device")')
    phone.wait_for_selector('.tele-meter')
    pc = page(1280, 820, 'delete window.RTCPeerConnection;')                 # a network where the devices cannot reach each other
    pc.wait_for_selector('.tele-pic img:not([hidden])')
    pc.wait_for_selector('text=Picture through Mona')
    pc.click('.tele-tabs >> text=Camera')
    pc.click('summary:has-text("Recording")')
    pc.locator('.tele-more select').first.select_option('frames')                # set on the phone, from here
    wait(lambda: (r.state()['camera'] or {}).get('format') == 'frames')
    api.post(T + '/order', {'do': 'record', 'seconds': 2, 'settle': 0})
    wait(lambda: r.camera.takes, 20)
    t = r.camera.takes[-1]
    assert t['format'] == 'SER' and t['bytes'] == t['width'] * t['height'] * 3 * t['frames'] and t['width'] < 200
    # Mona looks through the same camera, and changes it
    pic = r.camera.get_frame('mona', r.camera.frame[0], 6)
    assert pic and pic[1].startswith(b'\xff\xd8')
    phone.click('.tele-tabs >> text=Camera')
    phone.click('button:has-text("Off")')
    wait(lambda: not r.camera.there())
    pc.wait_for_selector('.tele-chip:has-text("No camera")')


def test_the_usb_button_in_the_app(two):
    """0.31.1: in the app's window it goes through the app, and never stays silent."""
    api, r, page = two
    from agent_hub.telescope.mount import Simulator
    host = """window.qt = { webChannelTransport: {} };
      window.QWebChannel = function (t, ready) { ready({ objects: { host: window.HOST } }); };
      Object.defineProperty(window, 'QWebChannel', { writable: false });"""
    old = page(1280, 820, 'window.HOST = {};' + host)
    old.click('text=This computer’s USB')
    old.wait_for_selector('.tele-error:has-text("older than 0.31.1")')
    none = page(1280, 820, "window.HOST = { usbHere: (cb) => cb(JSON.stringify({ ports: [], remote: false })) };" + host)
    none.click('text=This computer’s USB')
    none.wait_for_selector('.tele-error:has-text("No USB serial port")')
    r.own_ports = lambda: [{'port': '/dev/ttyUSB0', 'name': 'Mount', 'allowed': True}]
    r.usb = lambda p: Simulator()
    good = page(1280, 820, "window.HOST = { usbHere: (cb) => cb(JSON.stringify({ ports: [{ port: '/dev/ttyUSB0', allowed: true }], remote: false })) };" + host)
    good.click('text=This computer’s USB')
    good.wait_for_selector('.tele-chip.good:has-text("Mount")')
