"""0.31: the telescope — sky, alignment, going to objects and following them, the Sun, limits, a cable that comes loose, centring
with the camera, mosaics — on a simulated mount in simulated time (no telescope, no waiting)."""
from __future__ import annotations

import calendar
import json
import math
import threading
import time as real

import numpy as np
import pytest

from agent_hub.telescope import rig as R
from agent_hub.telescope import sky
from agent_hub.telescope.align import Alignment
from agent_hub.telescope.mount import ALT, AZ, LinkLost, Mount, MountError, Simulator

LAT, LON = 47.5596, 7.5886
NIGHT = calendar.timegm((2026, 12, 27, 20, 0, 0))
NOON = calendar.timegm((2026, 6, 21, 10, 0, 0))


class World:
    """Time that only moves when someone sleeps; the mount, the loop and the camera live in it."""

    def __init__(self, tmp_path, monkeypatch, start=NIGHT, tilt=(3.0, 0.8, -0.5)):
        self.t, self.start, self.tilt = 1000.0, start, tilt
        self.sims, self.view, self.turn, self.records, self.camera = [], 0.5, 20.0, [], False
        monkeypatch.setattr(R, 'time', self)
        monkeypatch.setattr(R, 'Simulator', self.sim)
        world, self.jobs = self, []

        class Threads:
            def __getattr__(self, k):
                return getattr(threading, k)

            class Thread:
                def __init__(self, target=None, args=(), name='', daemon=None):
                    self.go = lambda: target(*args)
                    self.name = name

                def start(self):
                    if self.name != 'telescope':
                        world.jobs.append(self.go)
        monkeypatch.setattr(R, 'threading', Threads())
        self.rig = R.Rig(tmp_path / 'engine', clock=self.time)
        self.rig.put_place(LAT, LON, 'Basel')
        self.busy = False

    def sim(self):
        s = Simulator(clock=self.monotonic)
        self.sims.append(s)
        return s

    # what ``time`` gives the rig
    def monotonic(self):
        return self.t

    def time(self):
        return self.start + self.t - 1000

    def strftime(self, *a):
        return real.strftime(*a)

    def sleep(self, seconds):
        end = self.t + seconds
        while self.t < end - 1e-9:
            self.t += 0.1
            if self.busy:
                continue
            self.busy = True
            try:
                if self.rig.mount and round(self.t * 10) % 2 == 0 and self.rig.link['state'] == 'on':
                    self.rig._step(self.rig.mount)
                if self.camera:
                    self.film()
            finally:
                self.busy = False

    def truth(self):
        """Where the tube really looks: the base is turned and leans."""
        s = self.sims[-1]
        yaw, a, b = self.tilt
        return true_sky(sky.half(s.pos[AZ]), sky.half(s.pos[ALT]), yaw, a, b)

    def film(self):
        o = sky.resolve(self.rig.target or {'id': 'Saturn'}, LAT, LON, self.time())
        az, alt = self.truth()
        x, y = sky.half(o['az'] - az) * sky.cos(alt) / self.view, -(o['alt'] - alt) / self.view
        c, s = sky.cos(self.turn), sky.sin(self.turn)
        x, y = -(c * x - s * y), s * x + c * y                       # a mirror, and a camera put on askew
        d = {'name': 'iPhone', 'width': 1920, 'height': 1080, 'state': 'live', 'settings': {'zoom': 1}}
        d['seen'] = {'x': 0.5 + x, 'y': 0.5 + y / 0.5625, 'r': 0.03} if abs(x) < 0.48 and abs(y) < 0.26 else None
        done = self.records[-1][0] if self.records else 0
        got = self.rig.camera.report('phone', d, done, 0)
        for order in got['orders']:
            self.records.append((order['n'], order, self.t, self.truth()))
            if order['do'] == 'record':
                res = {'n': order['n'], 'sharp': 5.0, 'sent': 3, 'take': {'id': f"t{order['n']}", 'name': 'x', 'seconds': order['seconds']}}
                self.rig.camera.report('phone', {'results': [res]}, order['n'], 0)

    def work(self):
        for go in self.jobs:
            go()
        self.jobs.clear()

    def until(self, test, seconds=300):
        end = self.t + seconds
        while not test():
            assert self.t < end, (self.rig.doing, self.rig.off_by, self.rig.said)
            self.sleep(0.2)

    def miss(self):
        """Arcminutes between the target and where the tube really looks."""
        o = sky.resolve(self.rig.target, LAT, LON, self.time())
        return sky.separation(*self.truth(), o['az'], o['alt']) * 60


def true_sky(maz, malt, yaw, a, b):
    v = np.array([sky.cos(malt) * sky.sin(maz), sky.cos(malt) * sky.cos(maz), sky.sin(malt)])
    ca, sa, cb, sb = sky.cos(a), sky.sin(a), sky.cos(b), sky.sin(b)
    v = np.array([[1, 0, 0], [0, ca, -sa], [0, sa, ca]]) @ np.array([[cb, 0, sb], [0, 1, 0], [-sb, 0, cb]]) @ v
    return (math.degrees(math.atan2(v[0], v[1])) + yaw) % 360, math.degrees(math.asin(v[2]))


@pytest.fixture
def world(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


def ready(w):
    w.rig.connect({'kind': 'try'})
    w.rig.north()
    return w.rig


# ---------------------------------------------------------------- the sky
def test_the_sky_against_known_places():
    sun = sky.resolve({'id': 'Sun'}, LAT, LON, calendar.timegm((2026, 6, 21, 11, 32, 0)))
    assert abs(sun['alt'] - (90 - LAT + 23.44)) < 0.05 and abs(sun['az'] - 180) < 0.6
    star = sky.resolve({'id': 'Polaris'}, LAT, LON, NIGHT)
    assert abs(star['alt'] - LAT) < 0.8 and (star['az'] < 1.5 or star['az'] > 358.5)
    assert sky.lookup('m 42')['id'] == 'M42' and sky.lookup('Andromeda Galaxy')['id'] == 'M31' and sky.lookup('nothing like it') is None
    assert abs(sky.parse_angle('5h35m17s', True) - 83.8208) < 1e-3 and abs(sky.parse_angle("-5°23'28\"") + 5.3911) < 1e-3
    got = sky.tonight(LAT, LON, NIGHT)
    assert got['light'] == 'night' and any(o['id'] == 'M31' and o['up'] for o in got['targets'])


def test_two_objects_correct_a_base_that_leans():
    a = Alignment()
    a.add(0, 0, 0, 0, 'North', rough=True)
    assert a.quality == 'rough'
    for maz, malt in ((40, 30), (200, 55)):
        az, alt = true_sky(maz, malt, 5, 1.0, -0.7)
        a.add(az, alt, maz, malt, 'x')
    assert a.quality == 'good'
    for maz, malt in ((100, 45), (300, 25), (150, 70)):
        az, alt = true_sky(maz, malt, 5, 1.0, -0.7)
        assert sky.separation(*a.sky(maz, malt), az, alt) * 60 < 6
        m = a.motors(*a.sky(maz, malt))
        assert abs(sky.half(m[0] - maz)) < 0.02 and abs(m[1] - malt) < 0.02


# ---------------------------------------------------------------- the mount
def test_the_mounts_language():
    s = Simulator()
    m = Mount(s)
    assert m.hello()['name'] and m.position() == (0.0, 0.0)
    m.turn(AZ, 15.04)
    m.turn(ALT, -1500)
    assert s.log[-2] == bytes([ord('P'), 3, 16, 6, 0, 60, 0, 0]) and s.log[-1] == bytes([ord('P'), 3, 17, 7, 23, 112, 0, 0])
    m.stop()
    assert s.want == {AZ: 0, ALT: 0}
    s.dead = True
    with pytest.raises(LinkLost):
        m.position()
    with pytest.raises(MountError):
        Mount(Simulator(passes=False)).hello() and Mount(Simulator(passes=False)).position()


# ---------------------------------------------------------------- pointing
def test_nothing_moves_before_it_is_aligned(world):
    r = world.rig
    with pytest.raises(R.RigError, match='not connected'):
        r.goto({'id': 'Saturn'})
    r.connect({'kind': 'try'})
    with pytest.raises(R.RigError, match='north and level'):
        r.goto({'id': 'Saturn'})


def test_go_centre_by_hand_follow_and_go_elsewhere(world):
    r = ready(world)
    r.goto({'id': 'Saturn'})
    world.until(lambda: r.doing == 'tracking')
    world.sleep(5)
    assert r.off_by < 0.3 and 60 < world.miss() < 300                      # set down 3° off and leaning: Mona cannot know yet
    # the arrows, while it follows: until it really is in the middle
    for _ in range(4000):
        o = sky.resolve(r.target, LAT, LON, world.time())
        az, alt = world.truth()
        dx, dy = sky.half(o['az'] - az) * sky.cos(alt), o['alt'] - alt
        if math.hypot(dx, dy) < 0.004:
            break
        r.hold(np.clip(dx * 20, -1, 1), np.clip(dy * 20, -1, 1), 3)
        world.sleep(0.2)
    r.hold(0, 0)
    assert r.doing == 'tracking'
    r.sight()
    world.sleep(3)
    assert world.miss() < 0.6 and r.align.quality == 'one'
    world.sleep(600)
    assert world.miss() < 3                                                  # ten minutes later it is still there
    r.goto({'id': 'M45'})
    world.until(lambda: r.doing == 'tracking')
    assert world.miss() < 120


def test_fast_arrows_while_it_follows(world):
    r = ready(world)
    r.goto({'id': 'Saturn'})
    world.until(lambda: r.doing == 'tracking')
    world.sleep(3)
    a = r.looks_at()
    for _ in range(12):
        r.hold(0, 1, 5)
        world.sleep(0.4)
    b = r.looks_at()
    r.hold(0, 0)
    world.sleep(4)
    c = r.looks_at()
    assert b[1] - a[1] > 2.5 and abs(c[1] - b[1]) < 0.35 and r.doing == 'tracking' and r.target      # it stops where the finger left it
    r.sight()                                                               # and still knows what is in the middle
    assert r.align.quality == 'one'
    r.goto({'id': 'M45'})
    world.sleep(1)
    r.hold(1, 0, 3)                                                         # the arrows interrupt a long move
    assert r.doing == 'moving' and r.target is None


def test_it_stops_when_the_button_goes_silent_and_when_told(world):
    r = ready(world)
    r.hold(1, 0, 4)
    world.sleep(0.6)
    assert world.sims[-1].want[AZ] == 3600
    world.sleep(2)
    assert world.sims[-1].want[AZ] == 0 and r.doing == 'idle'
    r.goto({'id': 'Saturn'})
    world.sleep(3)
    assert world.sims[-1].speed[AZ] != 0
    r.stop()
    assert world.sims[-1].want == {AZ: 0, ALT: 0} and r.doing == 'idle' and r.target is None


def test_limits_and_the_cable(world):
    r = ready(world)
    with pytest.raises(R.RigError, match='below the horizon'):
        r.goto({'id': 'Sun'}) if r.confirm_filter(True) else None
    r.configure({'high': 45})
    with pytest.raises(R.RigError, match='too high'):
        r.goto({'id': 'M45'})
    end = world.t + 60
    while world.t < end:
        r.hold(0, 1, 5)
        world.sleep(0.4)
        if r.doing == 'idle':
            break
    assert 44 < r.looks_at()[1] < 46.5 and 'highest' in r.said['text']
    # three times around: the way back is taken instead of winding on
    r.configure({'high': 80})
    r.turned = 290.0
    r.goto({'id': 'Saturn'})
    assert abs(r.path[-2][0]) <= R.WIND + 1


def test_the_sun(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, start=NOON, tilt=(0, 0, 0))
    r = ready(w)
    with pytest.raises(R.RigError, match='solar filter'):
        r.goto({'id': 'Sun'})
    s = r.sun()
    near = {'az': s['az'] + 8, 'alt': s['alt'], 'name': 'Near the Sun'}
    with pytest.raises(R.RigError, match='too close to the Sun'):
        r.goto(near)
    # to the other side of it: never nearer than allowed on the way
    r.goto({'az': (s['az'] + 45) % 360, 'alt': 45, 'name': 'Beyond'})
    closest = 180
    while r.doing == 'slewing':
        w.sleep(0.2)
        closest = min(closest, sky.separation(*w.truth(), s['az'], s['alt']))
    assert r.doing == 'tracking' and closest > R.SUN_KEEP - 0.5, closest
    # with the arrows towards it: stopped before
    r.stop()
    for _ in range(600):
        s, look = r.sun(), r.looks_at()
        dx, dy = sky.half(s['az'] - look[0]), s['alt'] - look[1]
        n = math.hypot(dx, dy)
        r.hold(dx / n, dy / n, 5)
        w.sleep(0.2)
        if r.doing == 'idle':
            break
    assert r.said['kind'] == 'danger' and sky.separation(*w.truth(), s['az'], s['alt']) > R.SUN_KEEP - 2
    r.confirm_filter(True)
    r.goto({'id': 'Sun'})
    w.until(lambda: r.doing == 'tracking')
    assert w.miss() < 2
    r.confirm_filter(False)                                                 # the filter comes off: it stops
    assert r.doing == 'idle'


def test_a_loose_cable_and_a_power_cut(world):
    r = ready(world)
    r.goto({'id': 'Saturn'})
    world.until(lambda: r.doing == 'tracking')
    world.sims[-1].dead = True
    with pytest.raises(LinkLost):
        r._step(r.mount)
    was = r.motors
    r.link.update(state='lost')
    old = world.sims[-1]
    R.Simulator = lambda: setattr(old, 'dead', False) or old                  # plugged in again: it kept its position
    r._again(r.mount, r.run, world.t)
    assert r.link['state'] == 'on' and r.doing == 'tracking' and sky.separation(*was, *r.motors) < 0.5
    old.pos = {AZ: 0.0, ALT: 0.0}                                            # a power cut: it starts from zero
    world.sleep(0.4)
    assert r.doing == 'idle' and not r.align.sights and 'align again' in r.said['text']


# ---------------------------------------------------------------- the camera helps
def test_centring_with_the_camera(world):
    r = ready(world)
    r.goto({'id': 'Saturn'})
    world.until(lambda: r.doing == 'tracking')
    o = sky.resolve(r.target, LAT, LON, world.time())
    az, alt = world.truth()                                                 # roughly found with the arrows: in the picture, not in the middle
    r.offset = [sky.half(o['az'] - az) * sky.cos(alt) + 0.12, o['alt'] - alt - 0.05]
    world.camera = True
    world.sleep(20)
    assert r.camera.sees() and world.miss() > 5
    r.centre()
    world.work()
    assert r.job['state'] == 'done', r.job
    assert world.miss() < 1.2 and r.align.quality == 'one'
    k = r.keep['scale']
    assert abs(k['view'] - 0.5) < 0.02                                       # it learned how much sky the picture shows
    r.configure({'way': 'measured'})
    assert abs(r.view_size()['h'] - 0.28) < 0.02


def test_a_mosaic_covers_the_moon_waits_and_goes_on(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, tilt=(0, 0, 0), start=calendar.timegm((2026, 12, 25, 0, 0, 0)))
    r = ready(w)
    r.goto({'id': 'Moon'})
    w.until(lambda: r.doing == 'tracking')
    r.sight()
    r.configure({'way': 'given', 'view': 0.25, 'shape': 0.5625})
    with pytest.raises(R.RigError, match='no camera'):
        r.start_mosaic({'target': {'id': 'Moon'}})
    w.view, w.camera = 0.25, True
    w.sleep(1)
    p = r.plan({'target': {'id': 'Moon'}, 'overlap': 25})
    moon = sky.resolve({'id': 'Moon'}, LAT, LON, w.time())['size'] / 2
    for a in np.linspace(0, 2 * math.pi, 90):                                   # every place of the disc is in a panel
        for q in (0, 0.5, 0.98):
            x, y = moon * q * math.cos(a), moon * q * math.sin(a)
            assert any(abs(x - k['x']) <= 0.125 and abs(y - k['y']) <= 0.0704 for k in p['panels'])
    r.configure({'view': 0.12})
    fine = r.plan({'target': {'id': 'Moon'}, 'overlap': 25})
    r.configure({'view': 0.25})
    assert len(fine['panels']) < fine['rows'] * fine['cols']                             # corners with only sky are left out
    r.start_mosaic({'target': {'id': 'Moon'}, 'overlap': 25, 'seconds': 5, 'settle': 2})
    run = w.jobs.pop()
    real_film, n = w.film, [0]

    def film():
        real_film()
        if len([x for x in w.records if x[1]['do'] == 'record']) == 3 and not n[0]:
            n[0] = 1
            r.mosaic_do('pause')
    w.film = film
    run()
    assert r.mosaic['state'] == 'paused' and 2 <= sum(p['state'] == 'done' for p in r.mosaic['panels']) <= 3
    r.mosaic_do('resume')
    w.work()
    assert r.mosaic['state'] == 'done' and all(p['state'] == 'done' for p in r.mosaic['panels'])
    # it was where the last panel is
    last = [x for x in w.records if x[1]['do'] == 'record'][-1]
    q = r.mosaic['panels'][last[1]['panel']]
    m = sky.resolve({'id': 'Moon'}, LAT, LON, w.start + last[2] - 1000)
    assert abs(sky.half(last[3][0] - m['az']) * sky.cos(m['alt']) - q['x']) < 0.02 and abs(last[3][1] - m['alt'] - q['y']) < 0.02
    assert last[1]['settle'] == 2 and last[1]['seconds'] == 5


def test_it_remembers_and_a_paused_mosaic_waits(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch)
    r = ready(w)
    r.configure({'settle': 5})
    r.mosaic = {'state': 'running', 'panels': []}
    r.save()
    again = R.Rig(tmp_path / 'engine', clock=w.time)
    assert again.place['name'] == 'Basel' and again.settings['settle'] == 5 and again.align.quality == 'rough' and again.mosaic['state'] == 'paused'


# ---------------------------------------------------------------- the cable to another computer
def test_the_bridge_carries_and_stops_by_itself(tmp_path):
    from agent_hub.telescope.bridge import Bridge
    from agent_hub.telescope.pipe import PipeLink, Pipes
    pipes, sim = Pipes(), Simulator()
    b = Bridge('http://x', 't', 'gaia', open_port=lambda p: sim, list_ports=lambda: [{'port': '/dev/ttyUSB0', 'name': 'Mount', 'allowed': True}])
    on, answers = [True], []

    def carry():
        nonlocal answers
        while on[0]:
            got = pipes.exchange({'pipe': 'pc', 'name': 'gaia', 'ports': b.list_ports(), 'answers': answers}, 0.1)
            b.heard, b.guard = real.monotonic(), got['guard']
            answers = [b._do(q) for q in got['asks']]
    t = threading.Thread(target=carry, daemon=True)
    t.start()
    real.sleep(0.2)
    assert pipes.list()[0]['name'] == 'gaia'
    link = PipeLink(pipes, 'pc', '/dev/ttyUSB0')
    m = Mount(link)
    m.hello()
    link.guard(0.5, R.STOP)
    m.turn(AZ, 3600)
    real.sleep(0.3)
    assert sim.want[AZ] == 3600
    threading.Thread(target=b._watch, daemon=True).start()
    on[0] = False                                                       # Mona is gone
    t.join()
    real.sleep(1.2)
    assert sim.want[AZ] == 0
    b.stop()
    with pytest.raises(LinkLost):
        pipes.ask('pc', {'do': 'send', 'data': '', 'n': 1}, 0.2)


def test_the_bridge_file_stands_alone(tmp_path):
    import subprocess
    import sys
    from pathlib import Path
    src = Path(R.__file__).with_name('bridge.py').read_text(encoding='utf8')
    (tmp_path / 'mona-bridge.py').write_text(src, encoding='utf8')
    out = subprocess.run([sys.executable, '-I', str(tmp_path / 'mona-bridge.py'), '--help'], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0 and 'telescope mount' in out.stdout


# ---------------------------------------------------------------- the engine
from test_astro_029 import hub  # noqa: E402,F401

T = '/api/v1/astro/telescope'


def test_over_the_engine(hub):  # noqa: F811
    handle, api = hub
    assert api.get(T)['link']['state'] == 'off'
    api.post(T + '/do', {'do': 'place', 'lat': LAT, 'lon': LON, 'name': 'Basel'})
    assert api.post(T + '/connect', {'where': {'kind': 'try'}})['link']['state'] == 'on'
    got = api.post(T + '/do', {'do': 'north'})
    assert got['align']['quality'] == 'rough'
    found = api.get(T + '/find?q=M42')['found'][0]
    assert found['id'] == 'M42' and found['visit']['best']
    assert abs(api.get(T + '/find?q=5h35m17s%20-5d23m28s')['found'][0]['ra'] - 83.82) < 0.01
    # a camera reports, is given orders, and sends a picture to who looks
    api.post(T + '/camera', {'client': 'phone', 'name': 'iPhone', 'width': 1920, 'height': 1080, 'wait': 0})
    n = api.post(T + '/order', {'do': 'set', 'settings': {'zoom': 2}})['n']
    orders = api.post(T + '/camera', {'client': 'phone', 'wait': 0, 'done': n - 1})['orders']
    assert orders == [{'settings': {'zoom': 2}, 'n': n, 'do': 'set'}]
    api.post(T + '/signal', {'client': 'ipad', 'to': 'camera', 'data': {'offer': 1}})
    got = api.post(T + '/camera', {'client': 'phone', 'wait': 0, 'done': n})
    assert got['orders'][0]['sender'] == 'ipad'
    api.post(T + '/signal', {'client': 'phone', 'to': 'ipad', 'data': {'answer': 1}})
    assert api.get(T + '?client=ipad')['mail'] == [{'answer': 1}]
    # a mount never goes on turning when Mona stops
    r = handle.engine._telescope
    r.hold(1, 0, 4)
    sim = r.mount.link
    real.sleep(0.5)
    r.shutdown()
    assert sim.want[AZ] == 0


def test_monas_tools(hub):  # noqa: F811
    from agent_hub.engine.desk import DeskError
    handle, api = hub
    api.post(T + '/do', {'do': 'place', 'lat': LAT, 'lon': LON, 'name': 'Basel'})
    desk = handle.engine.desk
    handle.engine._telescope.clock = lambda: NIGHT                          # the same sky at any hour the tests run
    got = json.loads(desk.tool('', 'telescope_targets', {})[0]['text'])
    assert got['targets_up_now']
    assert 'Moon' in desk.tool('', 'telescope_targets', {'object': 'Moon'})[0]['text']
    assert 'no telescope' in desk.instructions({}).lower()
    with pytest.raises((DeskError, ValueError), match='not connected'):
        desk.tool('', 'telescope_point', {'do': 'goto', 'object': 'Moon'})
    api.post(T + '/connect', {'where': {'kind': 'try'}})
    api.post(T + '/do', {'do': 'north'})
    assert '"alignment": "rough"' in desk.instructions({})
    assert json.loads(desk.tool('', 'telescope_look', {})[0]['text'])['mount'] == 'on'


def test_only_the_own_network():
    from agent_hub.engine.telescope_api import address
    ip = lambda *a: '.'.join(map(str, a))                                   # noqa: E731 (no real address in the repository)
    home = ip(192, 168, 1, 40) + ':4030'
    assert address(home) == home and address(ip(100, 80, 1, 2) + ':4030')
    for bad in ('127.0.0.1:80', ip(8, 8, 8, 8) + ':4030', ip(169, 254, 169, 254) + ':80', 'nothing', ip(192, 168, 1, 40)):
        with pytest.raises(ValueError):
            address(bad)


def test_an_address(monkeypatch):
    import io
    from agent_hub.engine import telescope_api as A
    seen = []

    def fake(req, timeout=0):
        seen.append(req)
        return io.BytesIO(json.dumps([{'display_name': 'Basel, Schweiz', 'lat': '47.5581', 'lon': '7.5878'}]).encode())
    monkeypatch.setattr(A.urllib.request, 'urlopen', fake)
    assert A.geocode('Basel') == [{'name': 'Basel, Schweiz', 'lat': 47.5581, 'lon': 7.5878}]
    assert 'Mona' in seen[0].headers['User-agent']


def test_runs_are_added_up_turned_as_the_sky_was(tmp_path):
    from agent_hub.astro import planetary
    from agent_hub.astro.projects import combine
    rng = np.random.default_rng(4)
    yy, xx = np.mgrid[0:120, 0:120].astype(np.float32)
    r = np.hypot(yy - 59.5, xx - 59.5)
    disc = 1 / (1 + np.exp((r - 40) / 1.5))
    clean = (disc * (.55 + .2 * np.sin(yy / 4) + .15 * np.exp(-((xx - 75) ** 2 + (yy - 50) ** 2) / 40)))[..., None].repeat(3, 2).astype(np.float32)
    k, s = math.cos(math.radians(12)), math.sin(math.radians(12))
    turned = planetary.sample(clean, 59.5 + (yy - 59.5) * k - (xx - 59.5) * s, 59.5 + (yy - 59.5) * s + (xx - 59.5) * k)
    noisy = lambda a: np.clip(a + rng.normal(0, .05, a.shape).astype(np.float32), 0, 1)       # noqa: E731
    a, b = {'stacked': 100, 'meta': {'angle': 5}}, {'stacked': 100, 'meta': {'angle': 17}}
    one, two_ = noisy(clean), noisy(turned)
    out, turns = combine([(one, a), (two_, b)], a)
    assert abs(turns[1]) == 12
    inside = r < 34
    err = lambda p: float(np.sqrt(((p - clean)[inside] ** 2).mean()))                      # noqa: E731
    assert err(out) < 0.8 * err(one), (err(out), err(one))


def test_the_app_lends_its_port_again_after_pairing(hub, monkeypatch):  # noqa: F811
    """0.31.1: an old pairing ends the lending; a new one starts it, and the mount answers through it."""
    from agent_hub.telescope import bridge as B
    handle, api = hub
    shell = pytest.importorskip('agent_hub.shell')
    sim = Simulator()
    monkeypatch.setattr(B, 'ports', lambda: [{'port': '/dev/ttyUSB0', 'name': 'Mount', 'allowed': True}])
    monkeypatch.setattr(B.Bridge.__init__, '__defaults__', ('', 'computer', None, lambda p: sim, B.ports))
    link = shell.EngineLink(handle.url)
    link.url, link.token = handle.url, 'an-old-token'
    link.lend_usb()
    end = real.monotonic() + 10
    while not link.usb.ended and real.monotonic() < end:
        real.sleep(0.05)
    assert link.usb.ended and 'pair' in link.usb.trouble
    link.token = api.token
    link.lend_usb()
    ways = []
    while not ways and real.monotonic() < end + 10:
        ways = [w for w in api.get(T + '/ways')['ways'] if w['where'].get('pipe') == link.usb.id]
        real.sleep(0.1)
    assert ways and api.post(T + '/connect', {'where': ways[0]['where']})['link']['state'] == 'on'
    api.post(T + '/do', {'do': 'disconnect'})
    link.close()
